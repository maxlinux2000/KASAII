"""Agente revisor: recetas de debate y los motores de cada papel.

Una receta (kasaii/debates/*.json o IA_DIR/debates/*.json) dice qué modelo hace cada papel, sus
instrucciones, qué herramientas puede usar, cuántas rondas hay y qué palabra cierra el bucle.
La conversación (turnos, herramientas MCP, burbujas) la lleva la WebUI; aquí se decide qué motor
habla en cada turno:

  · el papel que usa el modelo activo habla con el motor de siempre (puerto del motor, run/server.pid);
  · el otro modelo va en un segundo motor (puerto siguiente, run/aux.pid, logs/aux.log);
  · si la RAM no da para los dos, se turnan: se para uno antes de cargar el otro («swap»).

El modelo del revisor no se descarga hasta que se usa el agente por primera vez.
"""
from __future__ import annotations

import json
import re
import time
from pathlib import Path
from typing import Iterator, Optional

from .i18n import _
from . import i18n, models, server
from .config import PKG_DIR, Paths, load_config, settings
from .util import KasaiiError, Reporter, ram_total_bytes

BUNDLED_DIR = PKG_DIR / "debates"
_ID = re.compile(r"^[a-z0-9][a-z0-9_-]{0,40}$")
_COLOR = re.compile(r"^#[0-9A-Fa-f]{6}$")
APPROVE_WORDS = ("APROBADO", "APPROVED", "APPROUVÉ", "APPROUVE", "APPROVATO", "GENEHMIGT")
CHANGE_WORDS = ("CAMBIOS", "CHANGES", "MODIFICATIONS", "MODIFICHE", "ÄNDERUNGEN", "AENDERUNGEN")
RAM_MARGIN_GB = 2.0


class _Quiet(Reporter):
    def log(self, msg: str = "") -> None:
        for line in str(msg).splitlines():
            if line.strip():
                print(f"[debate] {line}", flush=True)


# ----------------------------------------------------------------------------- recetas

def _user_dir(paths: Paths) -> Path:
    return paths.base / "debates"


def _clean_role(r: dict) -> Optional[dict]:
    if not isinstance(r, dict):
        return None
    color = r.get("color") if isinstance(r.get("color"), dict) else {}
    tools = r.get("tools")
    if tools != "all":
        tools = [str(t) for t in tools if re.fullmatch(r"[\w.-]{1,40}", str(t))] if isinstance(tools, list) else []
    ctk = r.get("chat_template_kwargs") if isinstance(r.get("chat_template_kwargs"), dict) else {}
    return {"model": str(r.get("model") or "active"), "name": r.get("name") or "", "emoji": str(r.get("emoji") or "💬")[:4],
            "color": {k: v for k, v in color.items() if k in ("light", "dark") and _COLOR.match(str(v))},
            "tools": tools, "system": r.get("system") or "",
            "chat_template_kwargs": {k: v for k, v in ctk.items() if re.fullmatch(r"[a-z_]{1,40}", str(k))
                                     and isinstance(v, (str, int, float, bool))}}


def _load(path: Path) -> Optional[dict]:
    try:
        d = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return None
    if not isinstance(d, dict) or not _ID.match(str(d.get("id") or "")):
        return None
    roles = {k: _clean_role((d.get("roles") or {}).get(k)) for k in ("author", "reviewer")}
    if not all(roles.values()):
        return None
    try:
        rounds = max(1, min(int(d.get("rounds") or 3), 8))
    except (TypeError, ValueError):
        rounds = 3
    return {"id": d["id"], "name": d.get("name") or d["id"], "description": d.get("description") or "",
            "rounds": rounds, "order": int(d.get("order") or 50), "roles": roles, "source": str(path)}


def recipes(paths: Paths) -> list[dict]:
    """Recetas incluidas y las del usuario (IA_DIR/debates/*.json, que pueden sustituir a una incluida)."""
    out: dict[str, dict] = {}
    for d in (BUNDLED_DIR, _user_dir(paths)):
        if d.is_dir():
            for f in sorted(d.glob("*.json")):
                r = _load(f)
                if r:
                    out[r["id"]] = r
    return sorted(out.values(), key=lambda r: (r["order"], r["id"]))


def recipe(paths: Paths, rid: str) -> dict:
    for r in recipes(paths):
        if r["id"] == rid:
            return r
    raise KasaiiError(_("No hay ninguna receta de debate «{rid}».", rid=rid))


def localized(r: dict) -> dict:
    """Receta con los textos en el idioma de la interfaz (para la WebUI)."""
    out = {**r, "name": i18n.localized(r["name"]) or r["id"], "description": i18n.localized(r["description"])}
    out["roles"] = {k: {**v, "name": i18n.localized(v["name"]) or k, "system": i18n.localized(v["system"])}
                    for k, v in r["roles"].items()}
    return out


# ----------------------------------------------------------------------------- modelos y memoria

def reviewer_choice(paths: Paths, cfg: dict) -> Optional[str]:
    """Modelo elegido como revisor («debate_reviewer» en la configuración), si existe y no es el modelo en uso."""
    mid = cfg.get("debate_reviewer")
    if not isinstance(mid, str) or not mid:
        return None
    try:
        ref = models.ref_by_id(cfg, paths, mid)
    except KasaiiError:
        return None
    if ref.id == models.active_ref(cfg, paths, settings(cfg)).id:
        return None
    return ref.id


def role_ref(paths: Paths, cfg: dict, role: dict) -> models.ModelRef:
    if role["model"] in ("active", ""):
        return models.active_ref(cfg, paths, settings(cfg))
    return models.ref_by_id(cfg, paths, role["model"])


def _ram_need_gb(ref: models.ModelRef) -> float:
    need = float(ref.meta.get("ram_gb") or 0)
    if need:
        return need
    try:
        size = ref.path.stat().st_size
    except OSError:
        size = int(ref.meta.get("size_bytes") or ref.min_bytes or 0)
    return round(size / 2**30 * 1.15 + 0.5, 1)


def plan(paths: Paths, cfg: dict, rid: str) -> dict:
    """¿Se puede debatir ya? Modelos de cada papel, qué falta y si caben los dos en RAM."""
    r = localized(recipe(paths, rid))
    active = models.active_ref(cfg, paths, settings(cfg))
    roles, missing = {}, []
    refs = {}
    chosen = reviewer_choice(paths, cfg)          # revisor elegido en la lista de modelos («🦅 Revisor»)
    for k, role in r["roles"].items():
        if k == "reviewer" and chosen:
            role = {**role, "model": chosen}
        try:
            ref = role_ref(paths, cfg, role)
        except KasaiiError as e:
            roles[k] = {**role, "model_id": role["model"], "model_label": role["model"], "present": False, "error": str(e)}
            missing.append({"role": k, "model_id": role["model"], "error": str(e)})
            continue
        refs[k] = ref
        req = models.requirements(ref, paths, cfg)
        # razonamiento: el de la receta por defecto; encima, el del propio modelo (catálogo y lo que elija el usuario)
        ctk = {**(role.get("chat_template_kwargs") or {}),
               **(models.model_settings(cfg, ref).get("chat_template_kwargs") or {})}
        row = {**role, "chat_template_kwargs": ctk, "chosen": k == "reviewer" and bool(chosen),
               "model_id": ref.id, "model_label": ref.label, "present": ref.present, "kind": ref.kind,
               "size_hint": ref.size_hint, "ram_gb": _ram_need_gb(ref), "requirements": req,
               "experimental": bool(ref.meta.get("experimental")), "same_as_active": ref.id == active.id}
        roles[k] = row
        if not ref.present or req["engine_ok"] is False:
            missing.append({"role": k, "model_id": ref.id, "label": ref.label, "present": ref.present,
                            "size": ref.size_hint, "engine_ok": req["engine_ok"], "min_engine": req["min_engine"],
                            "engine_build": req["engine_build"], "ram_gb": req["ram_gb"],
                            "ram_total_gb": req["ram_total_gb"], "ram_ok": req["ram_ok"]})
    total = ram_total_bytes()
    both_ram = sum(_ram_need_gb(x) for x in {v.id: v for v in refs.values()}.values())
    same = len({v.id for v in refs.values()}) == 1
    mode = "same" if same else ("both" if total and total / 2**30 >= both_ram + RAM_MARGIN_GB else "swap")
    return {"recipe": r, "roles": roles, "missing": missing, "ready": not missing, "mode": mode,
            "ram_total_gb": round(total / 2**30, 1) if total else None, "ram_both_gb": round(both_ram, 1)}


# ----------------------------------------------------------------------------- motores

def _aux_pid(paths: Paths) -> Path:
    return paths.run / "aux.pid"


def _aux_info(paths: Paths) -> Path:
    return paths.run / "aux.json"


def aux_status(paths: Paths, cfg: dict) -> Optional[dict]:
    pid = server.read_pid(paths, _aux_pid(paths))
    if not pid:
        return None
    try:
        info = json.loads(_aux_info(paths).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        info = {}
    return {"pid": pid, **info}


def stop_aux(paths: Paths, cfg: dict, rep: Optional[Reporter] = None) -> bool:
    ok = server.stop(paths, cfg, rep or _Quiet(), pidfile=_aux_pid(paths))
    _aux_info(paths).unlink(missing_ok=True)
    return ok


def _free_port(host: str, start: int) -> int:
    for p in range(start, start + 20):
        if not server.port_in_use(host, p):
            return p
    raise KasaiiError(_("No hay ningún puerto libre para el segundo motor."))


def _wait(s, port: int, label: str, t0: float, timeout: float = 600) -> Iterator[dict]:
    import dataclasses
    s2 = dataclasses.replace(s, port=port)
    last = -9.0
    while time.monotonic() - t0 < timeout:
        h = server.health(s2, timeout=1.0)
        if h == "ok":
            return
        el = time.monotonic() - t0
        if el - last >= 2:
            last = el
            yield {"type": "loading", "text": _("Cargando {label} en memoria… {s} s", label=label, s=f"{el:.0f}")}
        time.sleep(0.5)
    raise KasaiiError(_("{label} no respondió en {s} s. Mira su registro.", label=label, s=f"{timeout:.0f}"))


def ensure(paths: Paths, model_id: str, mode: str) -> Iterator[dict]:
    """Deja en marcha el motor de ese modelo y termina con {"type": "engine", "url", "model"}.
    En modo «swap» para antes el otro motor para liberar memoria."""
    cfg = load_config(paths)
    s = settings(cfg)
    ref = models.ref_by_id(cfg, paths, model_id)
    active = models.active_ref(cfg, paths, s)
    host = "127.0.0.1" if s.host in ("0.0.0.0", "::") else s.host
    rep = _Quiet()
    t0 = time.monotonic()
    if ref.id == active.id:
        if mode == "swap" and aux_status(paths, cfg):
            yield {"type": "loading", "text": _("Liberando memoria: se para el otro modelo…")}
            stop_aux(paths, cfg, rep)
        if server.health(s) != "ok":
            if not server.read_pid(paths) and server.health(s) is None:
                yield {"type": "loading", "text": _("Arrancando {label}…", label=ref.label)}
                server.start(paths, cfg, rep, wait=0.5)
            yield from _wait(s, s.port, ref.label, t0)
        alias = s.alias_override or ref.alias
        yield {"type": "engine", "url": f"http://{host}:{s.port}/v1", "model": alias, "label": ref.label}
        return
    aux = aux_status(paths, cfg)
    if aux and aux.get("model") != ref.id:
        stop_aux(paths, cfg, rep)
        aux = None
    if mode == "swap" and server.read_pid(paths):
        yield {"type": "loading", "text": _("Liberando memoria: se para {label}…", label=active.label)}
        server.stop(paths, cfg, rep)
        from . import session
        session._state["slept_at"] = time.time()    # se despierta solo con la siguiente pregunta normal
    if aux:
        port = int(aux.get("port") or 0)
    else:
        port = _free_port(host, s.port + 1)
        yield {"type": "loading", "text": _("Arrancando {label}…", label=ref.label)}
        server.start(paths, cfg, rep, wait=0.5, ref=ref, port=port, pidfile=_aux_pid(paths),
                     log_path=paths.logs / "aux.log")
        _aux_info(paths).write_text(json.dumps({"model": ref.id, "port": port, "started": time.time()}), encoding="utf-8")
    yield from _wait(s, port, ref.label, t0)
    yield {"type": "engine", "url": f"http://{host}:{port}/v1", "model": ref.alias, "label": ref.label}


def finish(paths: Paths) -> None:
    """Al acabar un debate se para el segundo motor (libera su memoria)."""
    cfg = load_config(paths)
    stop_aux(paths, cfg)


# ----------------------------------------------------------------------------- veredicto

def verdict(text: str) -> str:
    """'approved' | 'changes' según la última línea con veredicto del revisor; 'empty' si no escribió nada
    (p. ej. se le acabaron los tokens pensando)."""
    if not (text or "").strip():
        return "empty"
    for line in reversed([x.strip() for x in (text or "").splitlines() if x.strip()][-6:]):
        up = line.upper().strip("*_#>`: ")
        if any(up.startswith(w) or w in up.split() for w in APPROVE_WORDS):
            return "approved"
        if any(up.startswith(w) for w in CHANGE_WORDS):
            return "changes"
    return "changes"
