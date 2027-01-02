"""Sesión de KASAII dentro del proceso de la WebUI.

- Al abrirse: arranca el motor (si está instalado) y los servidores MCP con lanzador.
- Vigila: motor sin uso N minutos → se para (y se despierta con la siguiente pregunta).
          ninguna pestaña abierta N minutos → se apaga todo: motor, MCP y WebUI.
- Apagar: para lo que arrancó KASAII y cierra la WebUI.

Lo arrancado por otros (un servicio antiguo, otro programa) nunca se para.
"""
from __future__ import annotations

import os
import re
import threading
import time
import urllib.request
from contextlib import contextmanager
from typing import Callable, Iterator, Optional

from .i18n import _
from . import engine, mcpctl, models, server
from .config import Paths, load_config, settings
from .util import KasaiiError, Reporter

_lock = threading.Lock()
_wake_lock = threading.Lock()
_state = {
    "booted": False, "started": time.time(),
    "last_engine": time.time(), "last_heartbeat": time.time(),
    "active_chats": 0, "metrics": None,
    "slept_at": None,            # cuándo se durmió el motor por inactividad
    "shutting_down": False,
    "events": [],                # últimos avisos de la sesión (para la topbar)
    "known_mcp": None,           # carpetas MCP vistas (las nuevas se arrancan solas)
    "pending_mcp": {},           # carpeta nueva → (primera vez vista, firma) mientras se instala
    "next_net": 0.0,             # próxima consulta de catálogo y versiones
    "keep_alive": [],            # servidores MCP que piden mantener KASAII encendido («keep_alive» en mcp.json)
    "keep_alive_extra": [],      # otros motivos de la propia WebUI (p. ej. el modelo ofrecido en la red de casa)
}


def set_keep_alive_extra(names: list[str]) -> None:
    """La WebUI avisa de que algo suyo necesita KASAII encendido sin pestañas (acceso desde la red)."""
    with _lock:
        _state["keep_alive_extra"] = [str(n) for n in names][:5]
_shutdown_cb: Optional[Callable[[], None]] = None
_job_running: Callable[[], bool] = lambda: False


def _event(text: str) -> None:
    with _lock:
        _state["events"] = (_state["events"] + [f"{time.strftime('%H:%M')} {text}"])[-20:]


def cfg_session(cfg: dict) -> dict:
    s = cfg.get("session") or {}
    return {"engine_idle_minutes": int(s.get("engine_idle_minutes") or 0),
            "shutdown_minutes": int(s.get("shutdown_minutes") or 0),
            "start_engine": s.get("start_engine", True) is not False,
            "start_mcp": s.get("start_mcp", True) is not False}


# ----------------------------------------------------------------------------- actividad

def touch_engine() -> None:
    _state["last_engine"] = time.time()


def clear_sleep() -> None:
    _state["slept_at"] = None


def heartbeat() -> dict:
    _state["last_heartbeat"] = time.time()
    return snapshot()


@contextmanager
def chat_active() -> Iterator[None]:
    with _lock:
        _state["active_chats"] += 1
    touch_engine()
    try:
        yield
    finally:
        with _lock:
            _state["active_chats"] -= 1
        touch_engine()


def snapshot() -> dict:
    paths = Paths()
    cfg = load_config(paths)
    sc = cfg_session(cfg)
    now = time.time()
    idle = now - _state["last_engine"]
    return {"session": sc, "engine_idle_s": round(idle), "slept_at": _state["slept_at"],
            "sleeps_in_s": max(0, round(sc["engine_idle_minutes"] * 60 - idle)) if sc["engine_idle_minutes"] else None,
            "events": list(_state["events"]), "shutting_down": _state["shutting_down"],
            "keep_alive": list(_state["keep_alive"])}


def keep_alive_servers(paths: Paths) -> list[str]:
    """Servidores activados y en marcha con «"keep_alive": true» en su mcp.json (p. ej. Delta Chat, que espera
    mensajes del móvil): mientras haya alguno, KASAII no se apaga por falta de pestañas. El motor sí duerme."""
    out = []
    for m in mcpctl.discover(paths):
        if m.enabled and mcpctl._read_json(m.folder / "mcp.json").get("keep_alive") is True and mcpctl.is_up(m):
            out.append(m.display_name)
    return out


def _engine_activity(s) -> bool:
    """¿Ha trabajado el motor desde la última mirada? (también para clientes externos: Page Assist…)"""
    host = "127.0.0.1" if s.host in ("0.0.0.0", "::") else s.host
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(f"http://{host}:{s.port}/metrics", timeout=2) as r:
            txt = r.read().decode("utf-8", "replace")
        vals = {}
        for k in ("prompt_tokens_total", "tokens_predicted_total", "requests_processing"):
            m = re.search(rf"^llamacpp:{k}\s+([0-9.e+]+)", txt, re.M)
            vals[k] = float(m.group(1)) if m else 0.0
        prev, _state["metrics"] = _state["metrics"], vals
        if vals["requests_processing"] > 0:
            return True
        return prev is not None and (vals["prompt_tokens_total"] != prev["prompt_tokens_total"]
                                     or vals["tokens_predicted_total"] != prev["tokens_predicted_total"])
    except Exception:
        pass
    try:  # sin --metrics: al menos, ¿hay alguna petición en curso?
        with opener.open(f"http://{host}:{s.port}/slots", timeout=2) as r:
            return b'"is_processing":true' in r.read().replace(b" ", b"")
    except Exception:
        return False


# ----------------------------------------------------------------------------- arranque y vigilancia

class _LogRep(Reporter):
    def log(self, msg: str = "") -> None:
        for line in str(msg).splitlines():
            if line.strip():
                print(f"[sesión] {line}", flush=True)


def boot_job(rep: Reporter) -> None:
    """Lo que hace KASAII al abrirse (tarea visible en la topbar, con barra de progreso real:
    un paso por el motor —hasta que el modelo está cargado— y otro por cada servidor MCP)."""
    paths = Paths()
    cfg = load_config(paths)
    sc = cfg_session(cfg)
    s = settings(cfg)
    servers = [m for m in mcpctl.discover(paths) if m.enabled and m.launcher] if sc["start_mcp"] else []
    engine_step = False
    if os.environ.get("KASAII_NO_ENGINE") == "1":   # arranque al iniciar sesión: el motor despierta con la 1.ª pregunta
        rep.log(_("Motor: se cargará con la primera pregunta (arranque al iniciar sesión)."))
    elif sc["start_engine"]:
        st = server.status(paths, cfg)
        ref = models.active_ref(cfg, paths, s)
        if st["running"]:
            rep.log(_("Motor: ya está en marcha."))
            engine_step = st["health"] != "ok"      # aún cargando: se espera como un paso más
        elif not engine.engine_info(paths, cfg)["installed"]:
            rep.log(_("Motor: no instalado (usa «Instalar Maple»)."))
        elif not ref.present:
            rep.log(_('Motor: falta descargar {label}.', label=ref.label))
        else:
            rep.steps(0, 1 + len(servers), _("Motor: arrancando"))
            server.start(paths, cfg, rep, wait=1.0)
            touch_engine()
            engine_step = True
    total = len(servers) + (1 if engine_step else 0)
    done = 0
    _state["known_mcp"] = {m.key for m in mcpctl.discover(paths)}
    errs = []
    for i, m in enumerate(servers):
        rep.steps(done, total, _("Servidor MCP {i} de {n}: {name}", i=i + 1,
                                 n=len(servers), name=m.display_name))
        if not mcpctl.is_up(m):
            try:
                mcpctl.start(paths, m.key, rep)
            except KasaiiError as e:
                rep.warn(str(e).splitlines()[0])
                errs.append(m.key)
        done += 1
    if errs:
        rep.warn(_('No arrancaron: {join} (mira su registro en la sección Servidores MCP).', join=', '.join(errs)))
    if engine_step:
        # esperar a que el modelo termine de cargarse (como mucho 2 min: la tarea no debe bloquear otras)
        t0 = time.monotonic()
        while time.monotonic() - t0 < 120:
            h = server.health(s, timeout=1.0)
            if h == "ok":
                break
            if h is None and not server.read_pid(paths):
                rep.warn(_("El motor se ha parado mientras cargaba el modelo. Mira su registro."))
                break
            rep.steps(done, total, _("Motor: cargando el modelo en memoria… {s} s", s=f"{time.monotonic() - t0:.0f}"))
            time.sleep(1.0)
        else:
            rep.log(_("El motor sigue cargando el modelo; estará listo en un momento."))
        done += 1
    if total:
        rep.steps(total, total, _("Listo"))
    _event(_("KASAII abierto"))


def start_watchdog(shutdown_cb: Callable[[], None], job_running: Callable[[], bool]) -> None:
    global _shutdown_cb, _job_running
    if _state["booted"]:
        return
    _state["booted"] = True
    _shutdown_cb, _job_running = shutdown_cb, job_running
    threading.Thread(target=_watch, daemon=True, name="kasaii-watchdog").start()


def _watch() -> None:
    rep = _LogRep()
    while not _state["shutting_down"]:
        time.sleep(15)
        try:
            paths = Paths()
            cfg = load_config(paths)
            sc = cfg_session(cfg)
            s = settings(cfg)
            now = time.time()
            busy = _job_running() or _state["active_chats"] > 0
            ours = server.read_pid(paths)
            if ours and _engine_activity(s):
                touch_engine()
            if busy:
                touch_engine()
                continue
            if sc["start_mcp"]:
                _new_mcp(paths, rep)
            if now >= _state["next_net"]:
                _state["next_net"] = now + 3600
                _refresh_remote(paths, cfg)
            idle_min = sc["engine_idle_minutes"]
            if ours and idle_min > 0 and now - _state["last_engine"] > idle_min * 60:
                rep.log(_('Motor sin uso durante {idle_min} min: se para (se despertará con la siguiente pregunta).', idle_min=idle_min))
                server.stop(paths, cfg, rep)
                _state["slept_at"] = now
                _event(_('Motor dormido tras {idle_min} min sin uso', idle_min=idle_min))
            off_min = sc["shutdown_minutes"]
            if off_min > 0:
                # los minutos cuentan desde que desaparece el último keep_alive, no desde la última pestaña
                _state["keep_alive"] = keep_alive_servers(paths) + list(_state["keep_alive_extra"])
                if _state["keep_alive"]:
                    _state["last_heartbeat"] = now
            if off_min > 0 and now - _state["last_heartbeat"] > off_min * 60:
                rep.log(_('{off_min} min sin ninguna pestaña de KASAII abierta: se apaga todo.', off_min=off_min))
                shutdown_all(rep)
                return
        except Exception as e:  # noqa: BLE001 — el vigilante no debe morir
            print(f"[sesión] error del vigilante: {e}", flush=True)


def _signature(folder) -> tuple:
    """Cambia mientras un instalador sigue escribiendo en la carpeta."""
    files = [f for f in folder.glob("*") if f.is_file()] + [f for f in folder.glob("start-*")]
    return (len(files), max((f.stat().st_mtime for f in files), default=0.0))


def _new_mcp(paths: Paths, rep: Reporter) -> None:
    """Carpeta MCP nueva (instalada mientras KASAII está abierto): se arranca sola cuando el instalador termina."""
    known = _state["known_mcp"]
    if known is None:
        _state["known_mcp"] = {s.key for s in mcpctl.discover(paths)}
        return
    now = time.time()
    for s in mcpctl.discover(paths):
        if s.key in known:
            continue
        sig = _signature(s.folder)
        first, prev = _state["pending_mcp"].get(s.key, (now, None))
        if sig != prev:   # aún cambia: esperar a que se quede quieta 30 s
            _state["pending_mcp"][s.key] = (now, sig)
            continue
        if now - first < 30:
            continue
        known.add(s.key)
        _state["pending_mcp"].pop(s.key, None)
        if s.enabled and s.launcher and not mcpctl.is_up(s):
            try:
                mcpctl.start(paths, s.key, rep)
                _event(_('Servidor MCP nuevo: {display_name} (arrancado)', display_name=s.display_name))
            except KasaiiError as e:
                _event(_('Servidor MCP nuevo: {display_name} — no arrancó', display_name=s.display_name))
                rep.warn(str(e).splitlines()[0])
        else:
            _event(_('Servidor MCP nuevo: {display_name}', display_name=s.display_name))


def _refresh_remote(paths: Paths, cfg: dict) -> None:
    """Catálogo y aviso de versión nueva (como mucho una vez por hora; errores de red, en silencio)."""
    from . import catalog, updates
    try:
        if catalog.is_stale(paths):
            catalog.load(paths, cfg, refresh=True)
        updates.check(paths, cfg)
    except Exception as e:  # noqa: BLE001
        print(f"[sesión] catálogo/versiones: {e}", flush=True)


def shutdown_all(rep: Optional[Reporter] = None) -> None:
    """Para lo que arrancó KASAII (MCP y motor) y cierra la WebUI."""
    rep = rep or _LogRep()
    if _state["shutting_down"]:
        return
    _state["shutting_down"] = True
    paths = Paths()
    cfg = load_config(paths)
    try:
        mcpctl.stop_all(paths, rep)
        server.stop(paths, cfg, rep)
        server.stop(paths, cfg, rep, pidfile=paths.run / "aux.pid")   # segundo motor de los debates
    finally:
        rep.log(_("KASAII apagado."))
        if _shutdown_cb:
            _shutdown_cb()


# ----------------------------------------------------------------------------- despertar el motor

def wake_events(timeout: float = 300) -> Iterator[dict]:
    """Eventos para el chat mientras el motor arranca. Si no hace falta, no emite nada."""
    paths = Paths()
    cfg = load_config(paths)
    s = settings(cfg)
    h = server.health(s)
    if h == "ok":
        touch_engine()
        clear_sleep()
        return
    if not engine.engine_info(paths, cfg)["installed"] or not models.active_ref(cfg, paths, s).present:
        return  # sin motor o sin modelo: el chat dará su error de siempre
    slept = _state["slept_at"] is not None
    yield {"type": "wake", "text": _("El motor está despertando…") if slept else _("El motor está arrancando…")}
    t0 = time.monotonic()
    with _wake_lock:  # dos preguntas a la vez: un solo arranque
        if server.health(s) is None and not server.read_pid(paths):
            try:
                server.start(paths, cfg, _LogRep(), wait=0.5)
            except KasaiiError as e:
                yield {"type": "error", "message": _("No se pudo arrancar el motor: {e}", e=e)}
                return
    last = 0.0
    while time.monotonic() - t0 < timeout:
        h = server.health(s, timeout=1.0)
        el = time.monotonic() - t0
        if h == "ok":
            touch_engine()
            clear_sleep()
            _event(_('Motor despierto en {el} s', el=format(el, '.0f')))
            yield {"type": "wake_done", "seconds": round(el, 1)}
            return
        if el - last >= 2:
            last = el
            if h == "loading":
                msg = (_("El motor está despertando: cargando el modelo en memoria… {s} s", s=f"{el:.0f}") if slept
                       else _("El motor está arrancando: cargando el modelo en memoria… {s} s", s=f"{el:.0f}"))
            else:
                msg = (_("El motor está despertando… {s} s", s=f"{el:.0f}") if slept
                       else _("El motor está arrancando… {s} s", s=f"{el:.0f}"))
            yield {"type": "wake", "text": msg}
        time.sleep(0.5)
    yield {"type": "error", "message": _("El motor no respondió en {s} s. Mira el registro del servidor.", s=f"{timeout:.0f}")}
