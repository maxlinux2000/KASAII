"""API de gestión para la WebUI (/api/admin/*): motor, servidor, modelos y ajustes.

app.py llama a handle(method, path, query, body) y envía la respuesta como JSON.
Las operaciones largas (compilar, descargar) se ejecutan como una única tarea en
segundo plano cuyo progreso y registro consulta el navegador.
"""
from __future__ import annotations

import copy
import json
import re
import threading
import time
import traceback
from collections import deque
from typing import Any, Callable, Optional

from .i18n import _
from . import __version__, autostart, catalog, debate, i18n, engine, gguf, installer, legacy, mcpctl, models, server, session, shortcuts, store, updates, webui
from .config import (DEFAULT_CONFIG_FILE, Paths, cpu_arch, load_config, os_name, save_config, settings)
from .util import Cancelled, KasaiiError, Rate, Reporter, human_size, progress_text, ram_total_bytes

# --------------------------------------------------------------------------- tareas

class Job:
    def __init__(self, title: str):
        self.id = int(time.time() * 1000)
        self.title = title
        self.state = "running"        # running | done | error | cancelled
        self.error: Optional[str] = None
        self.lines: deque[str] = deque(maxlen=3000)
        self.first = 0                # nº de la primera línea que sigue en el búfer
        self.progress: Optional[dict] = None
        self.started = time.time()
        self.ended: Optional[float] = None
        self.lock = threading.Lock()
        self.logfile: Optional[Path] = None   # logs/tareas.log: el registro queda aunque se cierre la WebUI

    def add(self, line: str) -> None:
        with self.lock:
            if len(self.lines) == self.lines.maxlen:
                self.first += 1
            self.lines.append(line)
            if self.logfile:
                try:
                    with open(self.logfile, "a", encoding="utf-8") as f:
                        f.write(line.rstrip("\n") + "\n")
                except OSError:
                    self.logfile = None

    def snapshot(self, since: int = 0) -> dict:
        with self.lock:
            total = self.first + len(self.lines)
            start = max(since, self.first) - self.first
            return {"id": self.id, "title": self.title, "state": self.state, "error": self.error,
                    "progress": self.progress, "lines": list(self.lines)[start:], "next": total,
                    "elapsed": round((self.ended or time.time()) - self.started, 1)}


class JobReporter(Reporter):
    def __init__(self, job: Job, answers: Optional[dict] = None):
        super().__init__()
        self.job = job
        self.answers = answers or {}
        self._rate = Rate()

    def log(self, msg: str = "") -> None:
        for line in str(msg).splitlines() or [""]:
            self.job.add(line)

    def progress(self, done, total, label=""):
        speed, eta = self._rate.update(done, total, label)
        self.job.progress = {"done": done, "total": total, "label": label, "speed": speed, "eta": eta,
                             "text": progress_text(done, total, speed, eta)}

    def progress_done(self):
        self.job.progress = None

    def steps(self, done, total, label=""):
        self.job.progress = {"done": done, "total": total, "label": label, "steps": True,
                             "text": _("{d} de {t}", d=done, t=total)}

    def confirm(self, question: str, default: bool = False) -> bool:
        # En la web no se puede preguntar a mitad de tarea: las respuestas llegan con la petición
        for key, ans in self.answers.items():
            if key in question:
                self.log(f"{question.splitlines()[0]} → {_('sí') if ans else _('no')}")
                return ans
        self.log(f"{question.splitlines()[0]} → {_('sí') if default else _('no')}")
        return default


_job: Optional[Job] = None
_reporter: Optional[JobReporter] = None
_job_lock = threading.Lock()


def _start_job(title: str, fn: Callable[[JobReporter], None], answers: Optional[dict] = None) -> dict:
    global _job, _reporter
    with _job_lock:
        if _job and _job.state == "running":
            raise KasaiiError(_('Ya hay una tarea en curso: {title}', title=_job.title))
        job = Job(title)
        try:
            p, _c = _paths_cfg()
            p.logs.mkdir(parents=True, exist_ok=True)
            job.logfile = p.logs / "tareas.log"
            if job.logfile.exists() and job.logfile.stat().st_size > 4 * 2**20:   # rota a partir de 4 MiB
                job.logfile.replace(p.logs / "tareas.log.1")
        except (OSError, KasaiiError, SystemExit):
            job.logfile = None
        rep = JobReporter(job, answers)
        _job, _reporter = job, rep

    def run():
        rep.log(f"━━━ {time.strftime('%Y-%m-%d %H:%M:%S')} · {title} ━━━")
        try:
            fn(rep)
            job.state = "done"
            rep.log(_("✔ Terminado"))
        except Cancelled:
            job.state = "cancelled"
            rep.log(_("Cancelado."))
        except KasaiiError as e:
            job.state, job.error = "error", str(e)
            rep.log(f"❌ {e}")
            if job.logfile:
                rep.log(_("Registro completo: {path}", path=job.logfile))
        except Exception as e:  # noqa: BLE001
            job.state, job.error = "error", f"{type(e).__name__}: {e}"
            rep.log(traceback.format_exc())
        finally:
            job.progress = None
            job.ended = time.time()

    threading.Thread(target=run, daemon=True, name="kasaii-job").start()
    return {"job": job.snapshot()}


# --------------------------------------------------------------------------- estado

def _paths_cfg() -> tuple[Paths, dict]:
    paths = Paths()
    cfg = load_config(paths)
    i18n.init(cfg)          # sigue al ajuste aunque se edite kasaii_config.json a mano
    return paths, cfg


def _model_row(ref: models.ModelRef, active_id: str, paths: Paths, cfg: Optional[dict] = None) -> dict:
    part = ref.path.with_name(ref.path.name + ".part")
    size = ref.path.stat().st_size if ref.path.is_file() else None
    row = {"id": ref.id, "kind": ref.kind, "label": ref.label, "alias": ref.alias, "notes": models.display_notes(ref.notes),
           "size_hint": ref.size_hint or (human_size(size) if size else ""), "present": ref.present,
           "partial": human_size(part.stat().st_size) if part.exists() else None,
           "external": ref.url is None, "url": ref.url, "path": str(ref.path), "active": ref.id == active_id,
           "family": _family(ref),
           "reviewer": cfg is not None and cfg.get("debate_reviewer") == ref.id and ref.id != active_id}
    if ref.kind == "maple" and cfg is not None:
        row["requirements"] = models.requirements(ref, paths, cfg)
    if ref.kind == "catalog" and cfg is not None:
        m = ref.meta
        ms = models.model_settings(cfg, ref)
        row.update(icon=str(m.get("icon") or "🧠")[:4], experimental=bool(m.get("experimental")),
                   license=m.get("license"), attribution=m.get("attribution"), homepage=m.get("homepage"),
                   roles=m.get("roles") or [], tools=m.get("tools"), quant=m.get("quant"),
                   requirements=models.requirements(ref, paths, cfg),
                   reasoning_efforts=[str(x) for x in (m.get("settings") or {}).get("reasoning_efforts") or []][:6],
                   settings={"context_size": ms.get("context_size"), "temperature": ms.get("temperature"),
                             "reasoning_effort": (ms.get("chat_template_kwargs") or {}).get("reasoning_effort")})
    return row


def _family(ref) -> str:
    """Familia del modelo, para avisar si autor y revisor son de la misma (comparten fallos)."""
    if ref.kind == "maple":
        return "maple"
    fam = str(ref.meta.get("family") or "") if ref.kind == "catalog" else ""
    return fam or ("maple" if ref.id.startswith("maple") else ref.id)


_EDITABLE = {
    "server": ("host", "port", "parallel_slots", "jinja", "cache_reuse", "reasoning_format"),
    "runtime": ("threads", "context_size", "max_tokens", "device", "ngl", "n_cpu_moe"),
    "sampling": ("temperature", "top_p", "top_k", "min_p"),
    "session": ("engine_idle_minutes", "shutdown_minutes", "start_engine", "start_mcp"),
}


def state() -> dict:
    paths, cfg = _paths_cfg()
    s = settings(cfg)
    e = engine.engine_info(paths, cfg)
    st = server.status(paths, cfg)
    ref = models.active_ref(cfg, paths, s)
    active_id = ref.id
    ecfg = cfg.get("engine", {})
    return {
        "version": __version__, "os": os_name(), "arch": cpu_arch(), "ia_dir": str(paths.base),
        "engine": {"installed": e["installed"], "method": e.get("method"), "version": e.get("version"),
                   "build": e.get("build"),
                   "bin_dir": str(e["server"].parent) if e["installed"] else None,
                   "default_method": engine.default_method(),
                   "cfg": {"method": ecfg.get("method", "auto"), "source_repo": ecfg.get("source_repo", "upstream"),
                           "version": ecfg.get("release_tag") or ecfg.get("ref") or ""}},
        "server": {**{k: st[k] for k in ("health", "pid", "running", "port_busy", "api_url", "web_url")},
                   "alias": s.alias_override or ref.alias, "device": server.effective_device(s, ref),
                   "threads": s.threads},
        "mcp": mcpctl.status(paths),
        "mcp_root": str(paths.base / "MCP"),
        "background_services": [s.as_dict() | {"restore": legacy.how_to_restore(s.as_dict())} for s in legacy.find(paths)],
        "shortcuts": shortcuts.installed(),
        "autostart": {"supported": autostart.supported(), "enabled": autostart.enabled()},
        "session": session.snapshot(),
        "catalog": catalog.status(paths, cfg),
        "update": updates.check(paths, cfg, network=False),
        "legacy_service": st["legacy_service"],
        "active": {"id": active_id, "label": ref.label, "present": ref.present},
        "models": [_model_row(r, active_id, paths, cfg) for r in models.list_models(cfg, paths)],
        "ram_total_gb": round((ram_total_bytes() or 0) / 2**30, 1) or None,
        "wizard": _wizard(paths, cfg, ref, e["installed"], active_id),
        "programs": store.programs(paths, cfg),
        "aux": debate.aux_status(paths, cfg),
        "settings": {sec: {k: cfg.get(sec, {}).get(k) for k in keys} for sec, keys in _EDITABLE.items()},
        "webui_port": webui.port(paths),
        "language": language_state(cfg),
        "job": _job.snapshot(since=1 << 60) if _job else None,
    }


def _wizard_prepare(rep, mid: str) -> None:
    """Asistente: instala el motor si falta (o si es viejo para el modelo), activa el modelo, lo descarga si no está
    y arranca el motor."""
    p, c = _paths_cfg()
    r = models.ref_by_id(c, p, mid)
    installer.full_install(p, c, rep, download_model=False, gui=True, with_webui=False,
                           with_shortcuts=not shortcuts.installed())
    p, c = _paths_cfg()
    if models.requirements(r, p, c)["engine_ok"] is False:
        rep.step(_("El motor es demasiado antiguo para {label}: se actualiza primero.", label=r.label))
        engine.install_engine(p, c, rep, gui=True)
        p, c = _paths_cfg()
    r = models.set_active(c, p, mid)        # comprueba también la versión del motor
    models.ensure_model(r, p, rep)
    p, c = _paths_cfg()
    if server.status(p, c)["running"]:
        _restart(rep)
    else:
        server.start(p, c, rep)
        session.touch_engine()


_TERNARY_QUANT = re.compile(r"\b(TQ1_0|TQ2_0|Q2_0)\b")


def _is_light(paths: Paths, cfg: dict, mid: str) -> bool:
    return any(e.get("id") == mid and e.get("light") for e in models.catalog_entries(paths, cfg))


def _wizard(paths: Paths, cfg: dict, ref, engine_ready: bool, active_id: str) -> dict:
    w = store.wizard(paths, cfg, engine_ready and ref.present)
    if "servers" not in w:
        return w
    default = f"{models.MAPLE_ID}:{cfg['models'][models.MAPLE_ID].get('variant', 'tq2')}"
    rows = []
    for r in models.list_models(cfg, paths):
        if r.kind == "maple" and not r.id.endswith("_f16"):
            pass
        elif (r.kind == "catalog" and _TERNARY_QUANT.search(str(r.meta.get("quant") or ""))
              and not r.meta.get("experimental")):   # los experimentales (Nemotron, Maple Pro) solo en la Tienda
            pass
        elif r.kind == "custom" and r.present:   # un .gguf propio que ya está (importado)
            pass
        else:
            continue
        row = _model_row(r, active_id, paths, cfg)
        row["recommended"] = r.id == default
        rows.append(row)
    # equipo con poca memoria: se recomienda el modelo ligero más capaz que quepa (Bonsai 4B, 1.7B…)
    by_id = {r["id"]: r for r in rows}
    if (by_id.get(default, {}).get("requirements") or {}).get("ram_ok") is False:
        light = [r for r in rows if r["kind"] == "catalog" and (r.get("requirements") or {}).get("ram_ok") is not False
                 and _is_light(paths, cfg, r["id"])]
        if not light:   # no cabe ninguno: se deja elegir el más pequeño (irá lento, pero es lo único posible)
            light = [r for r in rows if r["kind"] == "catalog" and _is_light(paths, cfg, r["id"])]
            light = sorted(light, key=lambda r: float((r.get("requirements") or {}).get("ram_gb") or 0))[:1]
            for r in light:
                r["allow_low"] = True
        if light:
            best = max(light, key=lambda r: float((r.get("requirements") or {}).get("ram_gb") or 0))
            for r in rows:
                r["recommended"] = r is best
            default = best["id"]
    rows.sort(key=lambda x: (not x["recommended"], x["kind"] != "maple", x["label"]))
    w.update(models=rows, engine_installed=engine_ready, default=default,
             engine_method=engine.default_method())
    return w


def language_state(cfg: dict) -> dict:
    sysl = i18n.system_language()
    return {"setting": i18n.setting(cfg), "effective": i18n.resolve(cfg), "system": sysl,
            "system_supported": sysl in i18n.SUPPORTED,
            "choices": [{"code": c, "name": i18n.NAMES[c], "flag": i18n.FLAGS[c]} for c in i18n.SUPPORTED]}


def save_language(body: dict) -> dict:
    """Cambia el idioma de KASAII y reinicia los servidores MCP que arrancó KASAII, para que reciban el nuevo KASAII_LANG."""
    value = str(body.get("language") or "auto").lower()
    if value != "auto" and value not in i18n.SUPPORTED:
        raise KasaiiError(i18n._("Idioma no válido: {v}", v=value))
    paths, cfg = _paths_cfg()
    old = i18n.resolve(cfg)
    cfg.setdefault("kasaii", {})["language"] = value
    save_config(paths, cfg)
    new = i18n.init(cfg)
    out: dict = {"ok": True, "language": language_state(cfg)}
    running = [m["key"] for m in mcpctl.status(paths) if m.get("pid")]
    if new != old and running and body.get("restart_mcp", True):
        def job(rep):
            for key in running:
                mcpctl.stop(paths, key, rep)
                try:
                    mcpctl.start(paths, key, rep)
                except KasaiiError as e:
                    rep.warn(str(e).splitlines()[0])
        out.update(_start_job(i18n._("Reiniciar los servidores MCP en el nuevo idioma"), job))
    return out


# --------------------------------------------------------------------------- ajustes

def _defaults() -> dict:
    return json.loads(DEFAULT_CONFIG_FILE.read_text(encoding="utf-8"))


def _coerce(sec: str, key: str, v: Any) -> Any:
    if v is None or (isinstance(v, str) and v.strip() == ""):
        if (sec, key) in {("runtime", "threads"), ("runtime", "n_cpu_moe"), ("sampling", "top_k"),
                          ("sampling", "min_p"), ("server", "cache_reuse"), ("server", "reasoning_format")}:
            return None
        return _defaults()[sec][key]
    ints = {"port", "parallel_slots", "cache_reuse", "threads", "context_size", "max_tokens", "ngl", "n_cpu_moe",
            "top_k", "engine_idle_minutes", "shutdown_minutes"}
    floats = {"temperature", "top_p", "min_p"}
    try:
        if key in ints:
            return int(v)
        if key in floats:
            return float(v)
    except (TypeError, ValueError):
        raise KasaiiError(_('Valor no válido para {key}: {v}', key=key, v=repr(v)))
    if key in ("start_engine", "start_mcp"):
        return v if isinstance(v, bool) else str(v).lower() in ("1", "true", "sí", "si", "yes", "on")
    if key == "jinja":
        return bool(v) if not isinstance(v, str) else v.lower() in ("1", "true", "sí", "si", "yes")
    if key == "device":
        if v not in ("auto", "cpu", "gpu"):
            raise KasaiiError(_("device debe ser auto, cpu o gpu"))
    if key == "reasoning_format" and v not in ("none", "auto", "deepseek", "deepseek-legacy"):
        raise KasaiiError(_("reasoning_format: vacío, none, auto o deepseek"))
    if key == "host" and v not in ("127.0.0.1", "0.0.0.0", "localhost", "::1"):
        raise KasaiiError(_("host: 127.0.0.1 (solo este equipo) o 0.0.0.0 (toda la red)"))
    return str(v)


def save_settings(body: dict) -> dict:
    paths, cfg = _paths_cfg()
    new = copy.deepcopy(cfg)
    for sec, keys in _EDITABLE.items():
        for k, v in (body.get(sec) or {}).items():
            if k in keys:
                new.setdefault(sec, {})[k] = _coerce(sec, k, v)
    port = new["server"]["port"]
    if not 1024 <= port <= 65535:
        raise KasaiiError(_("El puerto del motor debe estar entre 1024 y 65535."))
    wport = body.get("webui_port")
    if wport not in (None, ""):
        wport = int(wport)
        if not 1024 <= wport <= 65535 or wport == port:
            raise KasaiiError(_("El puerto de la WebUI debe estar entre 1024 y 65535 y ser distinto del del motor."))
        if wport != webui.port(paths):
            webui.set_env(paths, "WEBUI_PORT", str(wport))
    se = new.get("session", {})
    if not 0 <= (se.get("engine_idle_minutes") or 0) <= 1440:
        raise KasaiiError(_("Minutos de inactividad del motor: de 0 (nunca) a 1440."))
    if se.get("shutdown_minutes") and not 2 <= se["shutdown_minutes"] <= 1440:
        raise KasaiiError(_("Apagado sin pestañas abiertas: 0 (nunca) o de 2 a 1440 minutos."))
    for k, rng in (("context_size", (512, 10_000_000)), ("max_tokens", (16, 1_000_000))):
        if not rng[0] <= new["runtime"][k] <= rng[1]:
            raise KasaiiError(_('{k} fuera de rango {rng}', k=k, rng=rng))
    save_config(paths, new)
    out: dict = {"ok": True, "webui_port_changed": wport not in (None, "") and wport != webui.port(paths)}
    if body.get("restart") and server.status(paths, new)["running"]:
        out.update(_start_job(_("Reiniciar el motor con los nuevos ajustes"), lambda rep: _restart(rep)))
    return out


def _restart(rep: Reporter) -> None:
    paths, cfg = _paths_cfg()
    server.stop(paths, cfg, rep)
    time.sleep(1)
    server.start(paths, cfg, rep)


def save_engine_choice(body: dict) -> None:
    paths, cfg = _paths_cfg()
    e = cfg.setdefault("engine", {})
    if body.get("method"):
        e["method"] = body["method"]
    if body.get("source_repo"):
        e["source_repo"] = body["source_repo"]
    if "version" in body:
        v = (body.get("version") or "").strip() or None
        meth = engine.resolve_method(cfg)
        e["release_tag"] = v if meth == "prebuilt" else None
        e["ref"] = v if meth == "source" else None
    engine.resolve_method(cfg)  # valida
    save_config(paths, cfg)


# --------------------------------------------------------------------------- acciones

def _sync(fn: Callable[[Reporter], Any]) -> dict:
    """Acción corta: se ejecuta en el momento y devuelve su registro."""
    lines: list[str] = []

    class R(Reporter):
        def log(self, msg=""):
            lines.append(str(msg))
    fn(R())
    return {"ok": True, "log": lines}


def handle(method: str, path: str, query: dict, body: dict) -> tuple[int, dict]:
    try:
        return 200, _route(method, path, query, body)
    except KasaiiError as e:
        return 400, {"error": str(e)}
    except Exception as e:  # noqa: BLE001
        return 500, {"error": f"{type(e).__name__}: {e}", "trace": traceback.format_exc()[-2000:]}


def _route(method: str, path: str, query: dict, body: dict) -> dict:
    sub = path[len("/api/admin"):] or "/"
    if method == "GET":
        if sub in ("/", "/state"):
            return state()
        if sub == "/heartbeat":
            return session.heartbeat()
        if sub == "/job":
            since = int((query.get("since") or ["0"])[0])
            return {"job": _job.snapshot(since) if _job else None}
        if sub == "/store":
            paths, cfg = _paths_cfg()
            return store.rows(paths, cfg)
        if sub == "/debate/recipes":
            paths, cfg = _paths_cfg()
            return {"recipes": [debate.localized(r) for r in debate.recipes(paths)]}
        if sub == "/debate/plan":
            paths, cfg = _paths_cfg()
            return debate.plan(paths, cfg, (query.get("id") or [""])[0])
        if sub == "/model/info":
            paths, cfg = _paths_cfg()
            ref = models.ref_by_id(cfg, paths, (query.get("id") or [""])[0])
            if not ref.path.is_file():
                raise KasaiiError(_("El modelo no está descargado."))
            try:
                return {"summary": gguf.read_info(ref.path).summary(), "path": str(ref.path)}
            except (gguf.GGUFError, OSError) as e:
                raise KasaiiError(_('No se pudo leer: {e}', e=e))
        raise KasaiiError(_('Ruta desconocida: {path}', path=path))

    paths, cfg = _paths_cfg()
    if sub == "/job/cancel":
        if _reporter and _job and _job.state == "running":
            _reporter.cancel_event.set()
        return {"ok": True}

    if sub == "/install":   # motor + modelo activo (la WebUI ya está instalada: es esta)
        if body.get("method"):
            save_engine_choice({"method": body["method"]})

        def job(rep):
            p, c = _paths_cfg()
            installer.full_install(p, c, rep, download_model=True, gui=True, with_webui=False,
                                   with_shortcuts=not shortcuts.installed())
            if not server.status(p, c)["running"]:
                server.start(p, c, rep)
                session.touch_engine()
        return _start_job(_("Instalar Maple (motor + modelo)"), job, {"servicio antiguo": True})

    if sub == "/engine/install":
        save_engine_choice(body)
        return _start_job(_("Instalar / actualizar el motor llama.cpp"),
                          lambda rep: engine.install_engine(*_paths_cfg(), rep, gui=True))

    if sub == "/server/start":
        session.clear_sleep()
        session.touch_engine()
        return _sync(lambda rep: server.start(paths, cfg, rep, wait=2.0))
    if sub == "/server/stop":
        session.clear_sleep()
        return _sync(lambda rep: server.stop(paths, cfg, rep))
    if sub == "/server/restart":
        return _start_job(_("Reiniciar el motor"), _restart)

    if sub == "/model/download":
        ref = models.ref_by_id(cfg, paths, body.get("id") or "")
        return _start_job(_('Descargar {label}', label=ref.label), lambda rep: models.ensure_model(ref, paths, rep))

    if sub == "/reviewer":   # modelo revisor de los debates («🦅 Revisor»); id vacío = el de la receta
        mid = body.get("id") or None
        if mid:
            ref = models.ref_by_id(cfg, paths, mid)
            if ref.id == models.active_ref(cfg, paths, settings(cfg)).id:
                raise KasaiiError(_("{m} es el modelo en uso: no puede ser también el revisor.", m=ref.label))
            cfg["debate_reviewer"] = ref.id
        else:
            cfg.pop("debate_reviewer", None)
        save_config(paths, cfg)
        return {"ok": True, "reviewer": cfg.get("debate_reviewer")}

    if sub == "/model/use":
        if cfg.get("debate_reviewer") and cfg["debate_reviewer"] == (body.get("id") or ""):
            cfg.pop("debate_reviewer", None)   # el revisor pasa a ser el modelo en uso: vuelve el de la receta
            save_config(paths, cfg)
        ref = models.set_active(cfg, paths, body.get("id") or "")
        running = server.status(paths, cfg)["running"]
        if ref.present and not running:
            return {"ok": True}

        def job(rep):
            if not ref.present:
                models.ensure_model(ref, paths, rep)
            p, c = _paths_cfg()
            if server.status(p, c)["running"]:
                rep.log(_("Reiniciando el motor con el nuevo modelo…"))
                _restart(rep)
        return _start_job(_('Activar {label}', label=ref.label), job)

    if sub == "/model/prepare":   # para el agente: actualizar el motor si hace falta y descargar el modelo
        ref = models.ref_by_id(cfg, paths, body.get("id") or "")

        def prep(rep):
            p, c = _paths_cfg()
            r = models.ref_by_id(c, p, ref.id)
            if models.requirements(r, p, c)["engine_ok"] is False:
                rep.step(_("El motor es demasiado antiguo para {label}: se actualiza primero.", label=r.label))
                engine.install_engine(p, c, rep, gui=True)
                p, c = _paths_cfg()
                if server.status(p, c)["running"]:
                    _restart(rep)
            models.check_engine(r, p, c, rep)
            models.ensure_model(r, p, rep)
        return _start_job(_('Preparar {label}', label=ref.label), prep)

    if sub == "/model/setting":
        models.ref_by_id(cfg, paths, body.get("id") or "")
        models.save_model_setting(cfg, paths, body.get("id"), str(body.get("key") or ""), body.get("value"))
        return {"ok": True}

    if sub == "/model/add":
        source = (body.get("source") or "").strip()
        alias = (body.get("alias") or "").strip() or None
        use = bool(body.get("use"))
        allow = bool(body.get("allow_non_ternary"))

        def job(rep):
            p, c = _paths_cfg()
            models.add_custom(c, p, source, rep, alias=alias, activate=use)
            p, c = _paths_cfg()
            if use and server.status(p, c)["running"]:
                rep.log(_("Reiniciando el motor con el nuevo modelo…"))
                _restart(rep)
        return _start_job(_("Añadir modelo ternario"), job, {"no parece un modelo ternario": allow,
                                                         "Borrar el fichero descargado": True})

    if sub == "/model/remove":
        ref = models.ref_by_id(cfg, paths, body.get("id") or "")
        if ref.kind == "catalog":   # del catálogo: solo el fichero; sigue en la lista para volver a bajarlo
            if cfg.get("active_model") == ref.id:
                raise KasaiiError(_("{m} es el modelo en uso: elige otro antes de borrarlo.", m=ref.label))
            debate.stop_aux(paths, cfg)      # por si lo tenía cargado el revisor (en Windows el fichero quedaría bloqueado)
            models.delete_file(ref, paths)
        elif ref.kind == "maple":
            models.delete_file(ref, paths)
        else:
            models.remove_custom(cfg, paths, ref.id, delete=bool(body.get("delete_file", True)) and ref.url is not None)
        return {"ok": True}

    if sub == "/settings":
        return save_settings(body)
    if sub == "/language":
        return save_language(body)

    if sub == "/mcp/start":
        key = body.get("key")
        return _start_job(_("Arrancar MCP {key}", key=key) if key else _("Arrancar los servidores MCP"),
                          lambda rep: mcpctl.start(paths, key, rep) if key else mcpctl.start_all(paths, rep))
    if sub == "/mcp/stop":
        key = body.get("key")
        if key:
            return _sync(lambda rep: mcpctl.stop(paths, key, rep))
        return _sync(lambda rep: mcpctl.stop_all(paths, rep))

    if sub == "/services/disable":
        names = set(body.get("names") or [])

        def svc_job(rep):
            p, _cfg = _paths_cfg()
            for s in legacy.find(p):
                if not names or s.name in names:
                    legacy.disable(p, s, rep)
                    if not s.own:
                        rep.log("   " + _("para volver a activarlo:") + " " + legacy.how_to_restore(s.as_dict()))
        return _start_job(_("Desactivar servicios en segundo plano"), svc_job)

    if sub == "/autostart":
        if body.get("on"):
            return _sync(lambda rep: autostart.enable(paths, rep))
        return _sync(lambda rep: autostart.disable(rep))
    if sub == "/shortcuts":
        if body.get("remove"):
            return _sync(lambda rep: shortcuts.remove(rep))
        return _start_job(_("Crear iconos de escritorio y menú"), lambda rep: shortcuts.install(paths, rep))

    if sub == "/catalog/refresh":
        cat = catalog.load(paths, cfg, refresh=True)
        updates.check(paths, cfg, force=True)
        st = catalog.status(paths, cfg, cat)
        if st.get("error"):
            raise KasaiiError(_('No se pudo descargar el catálogo: {error}', error=st['error']))
        return {"ok": True, "catalog": st}
    if sub == "/catalog/seen":
        catalog.mark_seen(paths, cfg)
        return {"ok": True}
    if sub == "/catalog/install":
        sid = body.get("id") or ""
        return _start_job(_('Instalar {sid} desde el catálogo', sid=sid),
                          lambda rep: catalog.install(*_paths_cfg(), sid, rep))
    if sub == "/catalog/uninstall":
        sid = body.get("id") or ""
        delete = bool(body.get("delete_data"))
        return _start_job(_('Desinstalar {sid}', sid=sid), lambda rep: catalog.uninstall(*_paths_cfg(), sid, rep, delete_data=delete))
    if sub == "/catalog/install_many":
        ids = body.get("ids") if isinstance(body.get("ids"), list) else []
        opt = body.get("optional") if isinstance(body.get("optional"), dict) else {}
        return _start_job(_("Instalar servidores MCP"), lambda rep: store.install_many(*_paths_cfg(), ids, rep, optional=opt))
    if sub == "/wizard/model":   # asistente: elegir el modelo, instalar el motor si falta y descargarlo
        mid = str(body.get("id") or "")
        models.ref_by_id(cfg, paths, mid)          # error claro si no existe

        return _start_job(_("Preparar KASAII"), lambda rep: _wizard_prepare(rep, mid), {"servicio antiguo": True})

    if sub == "/pick_file":      # diálogo nativo «Abrir fichero» (la WebUI corre en este mismo equipo)
        from . import filepick
        return filepick.pick_file(str(body.get("title") or _("Elige el fichero .gguf del modelo")), "gguf",
                                  paths.base.parent if paths.base.parent.is_dir() else None)

    if sub == "/wizard/import":  # asistente: usar un .gguf que ya está en el equipo (moverlo o copiarlo a su sitio)
        src, move = str(body.get("path") or ""), bool(body.get("move", True))
        if not src:
            raise KasaiiError(_("Elige un fichero .gguf"))

        def imp(rep):
            p, c = _paths_cfg()
            r = models.import_local(c, p, src, rep, move=move)
            _wizard_prepare(rep, r.id)
        return _start_job(_("Preparar KASAII"), imp, {"servicio antiguo": True})

    if sub == "/wizard/done" or sub == "/welcome/dismiss":
        store.welcome_done(paths)
        return {"ok": True}
    if sub == "/program/install":
        sid, name = str(body.get("server") or ""), str(body.get("name") or "")
        return _start_job(_("Instalar {name}", name=name), lambda rep: store.install_program(*_paths_cfg(), sid, name, rep))
    if sub == "/program/recheck":
        store._check_cache.clear()
        return {"ok": True, "programs": store.programs(paths, cfg)}

    if sub == "/update":
        return _start_job(_("Actualizar KASAII"), lambda rep: updates.apply(*_paths_cfg(), rep))

    if sub == "/shutdown":
        # se responde antes de apagar, para que la página pueda mostrar el aviso
        threading.Timer(0.5, session.shutdown_all).start()
        return {"ok": True}

    raise KasaiiError(_('Ruta desconocida: {path}', path=path))


# --------------------------------------------------------------------------- sesión (lo llama app.py)

def session_boot(shutdown_cb: Callable[[], None]) -> None:
    """Al abrirse la WebUI: arranca motor y MCP (tarea visible en la topbar) y el vigilante."""
    session.start_watchdog(shutdown_cb, lambda: bool(_job and _job.state == "running"))
    try:
        _start_job(_("Arrancar KASAII"), session.boot_job)
    except KasaiiError:
        pass


def wake_events():
    """Para /api/chat: avisos mientras el motor se despierta."""
    return session.wake_events()


def store_asset(query: dict) -> tuple[bytes, str]:
    """Imagen de la tienda (icono o captura de un servidor), con caché. La sirve app.py tal cual."""
    paths, cfg = _paths_cfg()
    return store.asset(paths, cfg, (query.get("id") or [""])[0], (query.get("path") or [""])[0])


# --------------------------------------------------------------------------- agente revisor (lo llama app.py)

def debate_plan(rid: str) -> dict:
    paths, cfg = _paths_cfg()
    return debate.plan(paths, cfg, rid)


def debate_engine(model_id: str, mode: str):
    return debate.ensure(Paths(), model_id, mode)


def debate_finish() -> None:
    debate.finish(Paths())


def debate_verdict(text: str) -> str:
    return debate.verdict(text)


def chat_active():
    return session.chat_active()


def set_keep_alive_extra(names: list) -> None:
    session.set_keep_alive_extra(names)

