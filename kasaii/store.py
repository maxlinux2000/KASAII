"""Tienda de KASAII: fichas de los servidores MCP (su kasaii.json), imágenes, cartel de bienvenida
y programas externos que necesitan permisos de administrador.

Las fichas se leen del kasaii.json de cada repositorio, en la versión que fija el catálogo
(raw.githubusercontent.com/<usuario>/<repo>/<ref>/kasaii.json), y se guardan en IA_DIR/run/store/.
Las imágenes (icono y capturas) pasan por KASAII y se guardan también: la tienda funciona sin conexión
con lo que ya se vio una vez.

Programas externos (apartado «Programas externos y permisos» del contrato):
  · KASAII nunca instala nada con permisos de administrador durante una instalación: solo cuando el
    usuario pulsa «Instalar» en el aviso.
  · Linux: la orden se construye aquí, con nombres de paquete validados (nunca texto del servidor):
    pkexec (ventana del sistema que pide la contraseña) o, si no hay, una terminal con whiptail + sudo.
  · macOS / Windows: se ofrece el enlace oficial de descarga del programa.
"""
from __future__ import annotations

import json
import os
import re
import shlex
import subprocess
import threading
import time
from pathlib import Path
from typing import Optional

from .i18n import _
from . import catalog, download, i18n, mcpctl, versioning, srvdownloads
from .config import IS_LINUX, IS_MAC, IS_WINDOWS, Paths
from .util import KasaiiError, Reporter, capture, which

RAW = "https://raw.githubusercontent.com/{owner}/{repo}/{ref}/{path}"
MANIFEST_COPY = ".kasaii-manifest.json"         # copia de la ficha que KASAII deja al instalar
_ASSET_PATH = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9_./-]{0,200}\.(png|jpe?g|webp|gif|svg)$", re.I)
_PKG = re.compile(r"^[a-z0-9][a-z0-9+.:_-]{0,80}$")
_CMD0 = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._+-]{0,63}$")
_TYPES = {"png": "image/png", "jpg": "image/jpeg", "jpeg": "image/jpeg", "webp": "image/webp",
          "gif": "image/gif", "svg": "image/svg+xml"}
TIERS = ("recommended", "optional", "extra")

_fetching: set[str] = set()
_fetch_lock = threading.Lock()
_check_cache: dict = {}


# ----------------------------------------------------------------------------- fichas (kasaii.json)

def _dir(paths: Paths) -> Path:
    return paths.run / "store"


def _key(e: dict) -> str:
    return f"{e['id']}@{e.get('ref') or 'main'}"


def _gh(e: dict) -> Optional[tuple[str, str]]:
    return versioning.parse_github(e.get("repo") or "")


def _manifest_file(paths: Paths, e: dict) -> Path:
    return _dir(paths) / (re.sub(r"[^A-Za-z0-9_.@-]", "_", _key(e)) + ".json")


def cached_manifest(paths: Paths, e: dict) -> Optional[dict]:
    try:
        d = json.loads(_manifest_file(paths, e).read_text(encoding="utf-8"))
        return d.get("manifest") if isinstance(d, dict) else None
    except (OSError, ValueError):
        return None


def installed_manifest(paths: Paths, e: dict) -> Optional[dict]:
    """Ficha del servidor instalado (la copia que dejó KASAII o la de su carpeta) o la de la tienda."""
    try:
        target = catalog._target(paths, e)
    except KasaiiError:
        return None
    for f in (target / MANIFEST_COPY, target / "kasaii.json"):
        try:
            d = json.loads(f.read_text(encoding="utf-8-sig"))
            if isinstance(d, dict):
                return d
        except (OSError, ValueError):
            continue
    return cached_manifest(paths, e)


def fetch_manifest(paths: Paths, e: dict) -> Optional[dict]:
    gh = _gh(e)
    if not gh or not e.get("ref"):
        return None
    url = RAW.format(owner=gh[0], repo=gh[1], ref=e["ref"], path="kasaii.json")
    out = {"fetched_at": time.time(), "url": url, "manifest": None, "error": None}
    try:
        data, _ct = download.fetch_bytes(url, timeout=20, max_bytes=512 << 10)
        m = json.loads(data.decode("utf-8-sig"))
        out["manifest"] = m if isinstance(m, dict) else None
    except (KasaiiError, ValueError) as err:
        out["error"] = str(err)
    _dir(paths).mkdir(parents=True, exist_ok=True)
    _manifest_file(paths, e).write_text(json.dumps(out, ensure_ascii=False), encoding="utf-8")
    return out["manifest"]


def _needs_fetch(paths: Paths, e: dict) -> bool:
    try:
        d = json.loads(_manifest_file(paths, e).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return True
    # una ficha que no se pudo descargar se reintenta al cabo de una hora
    return d.get("manifest") is None and time.time() - d.get("fetched_at", 0) > 3600


def refresh_async(paths: Paths, entries: list[dict]) -> bool:
    """Descarga en segundo plano las fichas que faltan. Devuelve True si queda alguna pendiente."""
    todo = [e for e in entries if _gh(e) and e.get("ref") and _needs_fetch(paths, e)]
    if not todo:
        return False
    with _fetch_lock:
        todo = [e for e in todo if _key(e) not in _fetching]
        for e in todo:
            _fetching.add(_key(e))

    def run(e=None):
        for x in todo:
            try:
                fetch_manifest(paths, x)
            finally:
                with _fetch_lock:
                    _fetching.discard(_key(x))
    if todo:
        threading.Thread(target=run, daemon=True, name="kasaii-store").start()
    return True


# ----------------------------------------------------------------------------- imágenes

def asset(paths: Paths, cfg: dict, sid: str, rel: str) -> tuple[bytes, str]:
    """Icono o captura de un servidor del catálogo (relativa a su repositorio), con caché en disco."""
    rel = (rel or "").strip()
    if not _ASSET_PATH.match(rel) or ".." in rel.split("/"):
        raise KasaiiError(_("Imagen no válida."))
    e = catalog._entry(catalog.load(paths, cfg), sid)
    ext = rel.rsplit(".", 1)[1].lower()
    ctype = _TYPES[ext]
    cache = _dir(paths) / "assets" / re.sub(r"[^A-Za-z0-9_.@-]", "_", _key(e)) / rel
    if cache.is_file():
        return cache.read_bytes(), ctype
    gh = _gh(e)
    if not gh or not e.get("ref"):
        raise KasaiiError(_("Sin repositorio de GitHub."))
    data, _ct = download.fetch_bytes(RAW.format(owner=gh[0], repo=gh[1], ref=e["ref"], path=rel),
                                     timeout=20, max_bytes=4 << 20)
    cache.parent.mkdir(parents=True, exist_ok=True)
    cache.write_bytes(data)
    return data, ctype


# ----------------------------------------------------------------------------- programas externos

def _pm() -> Optional[tuple[str, str]]:
    """(clave en kasaii.json, programa) del gestor de paquetes de este Linux."""
    for key, exe in (("apt", "apt-get"), ("dnf", "dnf"), ("pacman", "pacman")):
        if which(exe):
            return key, exe
    return None


def _check(prog: dict) -> Optional[bool]:
    """¿Está instalado? True / False / None (no se sabe comprobar)."""
    name = str(prog.get("name") or "")
    if re.match(r"(?i)^python\b", name):
        return True                                  # KASAII ya da su Python (KASAII_PYTHON)
    chk = prog.get("check")
    key = json.dumps([name, chk])
    hit = _check_cache.get(key)
    if hit and time.time() - hit[0] < 60:
        return hit[1]
    res: Optional[bool] = None
    if isinstance(chk, list) and chk and _CMD0.match(str(chk[0])):
        exe = which(str(chk[0]))
        if not exe:
            res = False
        else:
            rc, _out = capture([exe, *[str(a) for a in chk[1:8]]], timeout=15)
            res = rc == 0
    elif re.fullmatch(r"[a-z0-9][a-z0-9._+-]{0,40}", name):
        res = which(name) is not None
    _check_cache[key] = (time.time(), res)
    return res


def _how(prog: dict) -> dict:
    """Cómo se instalaría en este sistema: admin (Linux, paquetes validados) · download · manual."""
    dl = prog.get("download") if isinstance(prog.get("download"), dict) else {}
    osk = "windows" if IS_WINDOWS else "macos" if IS_MAC else "linux"
    url = str(dl.get(osk) or "")
    url = url if url.startswith("https://") else ""
    if IS_LINUX:
        pm = _pm()
        pkgs = [str(p) for p in (prog.get(pm[0]) or [])] if pm else []
        if pm and pkgs and all(_PKG.match(p) for p in pkgs):
            verb = {"apt": "apt-get install -y", "dnf": "dnf install -y", "pacman": "pacman -S --needed --noconfirm"}[pm[0]]
            return {"method": "admin", "packages": pkgs, "manager": pm[1], "command": f"sudo {verb} " + " ".join(pkgs),
                    "url": url}
    if url:
        return {"method": "download", "url": url}
    return {"method": "manual"}


def programs(paths: Paths, cfg: dict) -> list[dict]:
    """Programas externos que faltan en los servidores instalados (los incluidos no cuentan)."""
    out = []
    for e in catalog.load(paths, cfg)["servers"]:
        if not isinstance(e, dict) or not e.get("id"):
            continue
        try:
            if not catalog._target(paths, e).is_dir():
                continue
        except KasaiiError:
            continue
        m = installed_manifest(paths, e) or {}
        for prog in ((m.get("requirements") or {}).get("programs") or []):
            if not isinstance(prog, dict) or prog.get("bundled") is not False or not prog.get("name"):
                continue
            ok = _check(prog)
            if ok:
                continue
            out.append({"server": e["id"], "server_name": i18n.localized(e.get("name")) or e["id"],
                        "name": str(prog["name"])[:80], "why": i18n.localized(prog.get("why"))[:300],
                        "optional": bool(prog.get("optional")), "installed": ok,
                        "post": i18n.localized(prog.get("post"))[:500], **_how(prog)})
    return out


def _find_program(paths: Paths, cfg: dict, sid: str, name: str) -> dict:
    e = catalog._entry(catalog.load(paths, cfg), sid)
    for prog in (((installed_manifest(paths, e) or {}).get("requirements") or {}).get("programs") or []):
        if isinstance(prog, dict) and prog.get("name") == name:
            return prog
    raise KasaiiError(_("{sid} no declara el programa «{name}».", sid=sid, name=name))


_TERMINALS = (("x-terminal-emulator", ["-e"]), ("gnome-terminal", ["--wait", "--"]), ("konsole", ["-e"]),
              ("xfce4-terminal", ["-x"]), ("mate-terminal", ["-x"]), ("lxterminal", ["-e"]),
              ("tilix", ["-e"]), ("kitty", []), ("alacritty", ["-e"]), ("xterm", ["-e"]))


def install_program(paths: Paths, cfg: dict, sid: str, name: str, rep: Reporter) -> None:
    """Instala un programa externo con permisos de administrador (solo Linux; lo pide el usuario)."""
    prog = _find_program(paths, cfg, sid, name)
    how = _how(prog)
    if how["method"] != "admin":
        raise KasaiiError(_("En este sistema «{name}» se instala a mano (enlace de descarga en el aviso).", name=name))
    pkgs, mgr = how["packages"], how["manager"]
    cmd = {"apt-get": ["apt-get", "install", "-y"], "dnf": ["dnf", "install", "-y"],
           "pacman": ["pacman", "-S", "--needed", "--noconfirm"]}[mgr] + pkgs
    graphic = bool(os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"))
    if which("pkexec") and graphic:
        rep.step(_("Se abre una ventana del sistema que pide la contraseña de administrador…"))
        env = {**os.environ, "DEBIAN_FRONTEND": "noninteractive"}
        from .util import run
        rc = run(["pkexec", "env", "DEBIAN_FRONTEND=noninteractive", *cmd], rep, env=env)
        if rc == 0:
            _check_cache.clear()
            rep.log(_("✅ {name} instalado.", name=name))
            return
        if rc == 126:
            raise KasaiiError(_("Cancelado: no se escribió la contraseña."))
        if rc != 127:   # 127 = no hay agente de contraseñas: se prueba con una terminal
            raise KasaiiError(_("La instalación de {name} falló (código {rc}). Revisa el registro.", name=name, rc=rc))
        rep.log(_("No hay ventana de contraseña disponible: se abre una terminal."))
    _install_in_terminal(paths, sid, name, prog, cmd, rep)


def _install_in_terminal(paths: Paths, sid: str, name: str, prog: dict, cmd: list[str], rep: Reporter) -> None:
    term = next(((t, a) for t, a in _TERMINALS if which(t)), None)
    if not term:
        raise KasaiiError(_("No encuentro ninguna terminal. Abre una y escribe: {cmd}",
                           cmd="sudo " + " ".join(cmd)))
    paths.run.mkdir(parents=True, exist_ok=True)
    tag = re.sub(r"[^a-z0-9]+", "-", f"{sid}-{name}".lower())[:60]
    rcfile = paths.run / f"admin-{tag}.rc"
    rcfile.unlink(missing_ok=True)
    why = i18n.localized(prog.get("why"))
    msg = _("KASAII necesita instalar «{name}»{why}.\n\nSe pedirá tu contraseña de administrador.",
            name=name, why=f" ({why})" if why else "")
    script = paths.run / f"admin-{tag}.sh"
    script.write_text("#!/bin/sh\n"
                      f"if command -v whiptail >/dev/null 2>&1; then whiptail --title KASAII --yesno {shlex.quote(msg)} 14 70"
                      f" || {{ echo 1 > {shlex.quote(str(rcfile))}; exit 1; }}; else echo {shlex.quote(msg)}; fi\n"
                      f"sudo {' '.join(shlex.quote(c) for c in cmd)}\n"
                      "rc=$?\n"
                      f"echo $rc > {shlex.quote(str(rcfile))}\n"
                      f"echo; echo {shlex.quote(_('Pulsa Intro para cerrar esta ventana.'))}; read x\n"
                      "exit $rc\n", encoding="utf-8")
    script.chmod(0o700)
    rep.step(_("Se ha abierto una terminal: escribe allí tu contraseña de administrador."))
    subprocess.Popen([which(term[0]), *term[1], "/bin/sh", str(script)], stdin=subprocess.DEVNULL,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    t0 = time.monotonic()
    while time.monotonic() - t0 < 1800:
        rep.check_cancel()
        if rcfile.exists():
            try:
                rc = int(rcfile.read_text().strip() or "1")
            except ValueError:
                rc = 1
            rcfile.unlink(missing_ok=True)
            script.unlink(missing_ok=True)
            _check_cache.clear()
            if rc != 0:
                raise KasaiiError(_("La instalación de {name} no terminó bien (código {rc}).", name=name, rc=rc))
            rep.log(_("✅ {name} instalado.", name=name))
            return
        time.sleep(1.0)
    raise KasaiiError(_("La terminal sigue abierta tras 30 minutos: comprueba allí el resultado."))


# ----------------------------------------------------------------------------- filas de la tienda

def _tier(e: dict, m: Optional[dict]) -> str:
    t = str(e.get("tier") or "").lower()
    if t in TIERS:
        return t
    for prog in (((m or {}).get("requirements") or {}).get("programs") or []):
        if isinstance(prog, dict) and prog.get("bundled") is False and not prog.get("optional") \
                and not re.match(r"(?i)^python\b", str(prog.get("name") or "")):
            return "extra"
    return "optional"


def _loc_list(v) -> list[str]:
    if isinstance(v, dict):
        v = v.get(i18n.current()) or v.get("en") or v.get("es") or []
    return [str(x) for x in v][:6] if isinstance(v, list) else []


def rows(paths: Paths, cfg: dict) -> dict:
    """Todo lo que pinta la tienda. Las fichas que faltan se descargan en segundo plano («pending»)."""
    cat = catalog.load(paths, cfg)
    st = catalog.status(paths, cfg, cat)
    by_id = {e.get("id"): e for e in cat["servers"] if isinstance(e, dict)}
    pending = refresh_async(paths, list(by_id.values()))
    out = []
    for r in st["rows"]:
        e = by_id.get(r["id"]) or {}
        m = installed_manifest(paths, e) if r["installed"] else cached_manifest(paths, e)
        m = m or {}
        req = m.get("requirements") if isinstance(m.get("requirements"), dict) else {}
        perms = m.get("permissions") if isinstance(m.get("permissions"), dict) else {}
        icon = m.get("icon") if isinstance(m.get("icon"), str) and _ASSET_PATH.match(m.get("icon") or "") else None
        shots = [s for s in (m.get("screenshots") or []) if isinstance(s, str) and _ASSET_PATH.match(s)][:8]
        tools = []
        for t in (m.get("tools") or [])[:30]:
            if isinstance(t, dict) and t.get("name"):
                tools.append({"name": str(t["name"])[:60], "description": i18n.localized(t.get("description"))[:300],
                              "examples": _loc_list(t.get("examples"))})
        progs = []
        for p in (req.get("programs") or [])[:12]:
            if isinstance(p, dict) and p.get("name") and not re.match(r"(?i)^python\b", str(p["name"])):
                progs.append({"name": str(p["name"])[:80], "bundled": p.get("bundled") is not False,
                              "optional": bool(p.get("optional")), "why": i18n.localized(p.get("why"))[:200]})
        out.append({**r, "needs_setup": needs_setup(e, m),
                    "downloads": srvdownloads.summary(paths, m, catalog._target(paths, e)),
                    "tier": _tier(e, m), "category": str(m.get("category") or e.get("category") or "utilities")[:30],
                    "summary": i18n.localized(m.get("summary")) or r["description"],
                    "uninstall_warning": i18n.localized(m.get("uninstall_warning"))[:600],
                    "long": i18n.localized(m.get("description"))[:4000],
                    "emoji": m.get("emoji") or r["icon"], "icon_path": icon, "screenshots": shots,
                    "version": m.get("version"), "license": m.get("license"),
                    "tags": _loc_list(m.get("tags")),
                    "ram_gb": req.get("ram_gb"), "disk_gb": req.get("disk_gb"),
                    "disk_after_setup_gb": req.get("disk_after_setup_gb"), "os": req.get("os") or [],
                    "programs": progs, "tools": tools,
                    "permissions": {str(k)[:20]: i18n.localized(v)[:400] for k, v in list(perms.items())[:8]},
                    "manifest": bool(m)})
    return {"rows": out, "pending": pending, "catalog": {k: st[k] for k in ("source", "fetched_at", "updated",
                                                                               "error", "configured")}}


# ----------------------------------------------------------------------------- cartel de bienvenida

def _welcome_file(paths: Paths) -> Path:
    return paths.run / "welcome.json"


def needs_setup(e: dict, m: Optional[dict] = None) -> bool:
    """¿Pide una configuración inicial tras instalarse (elegir mapa, Wikipedia…)? Lo dice el catálogo
    («needs_setup») o la ficha kasaii.json («setup»)."""
    s = (m or {}).get("setup")
    if isinstance(s, dict):              # formato de las fichas: "setup": {"needed": true|false, "summary": {…}}
        s = s.get("needed")
    return bool(e.get("needs_setup") or s is True)


def _welcome_done(paths: Paths) -> bool:
    try:
        return bool(json.loads(_welcome_file(paths).read_text(encoding="utf-8")).get("done"))
    except (OSError, ValueError):
        return False


def wizard(paths: Paths, cfg: dict, model_ready: bool) -> dict:
    """Asistente de primera puesta en marcha (idioma → modelo → herramientas → listo).
    Sale mientras no se termine, salvo que KASAII ya funcione y tenga servidores MCP (instalaciones viejas)."""
    if _welcome_done(paths):
        return {"show": False}
    show = not (model_ready and any(mcpctl.discover(paths)))     # los datos van igual: el asistente abierto los usa
    st = catalog.status(paths, cfg)
    by_id = {e.get("id"): e for e in catalog.load(paths, cfg)["servers"] if isinstance(e, dict)}
    try:   # el catálogo incluido también vale para «needs_setup» (por si el remoto aún no lo trae)
        bundled = {e.get("id"): e for e in json.loads(catalog.BUNDLED.read_text(encoding="utf-8"))["servers"]
                   if isinstance(e, dict)}
    except (OSError, ValueError, KeyError):
        bundled = {}
    items = []
    for r in st["rows"]:
        e = by_id.get(r["id"]) or {}
        m = installed_manifest(paths, e) if r["installed"] else cached_manifest(paths, e)
        if not r["compatible"] or needs_setup(e, m) or needs_setup(bundled.get(r["id"]) or {}):
            continue
        tier = _tier(e, m)
        if tier not in ("recommended", "optional"):      # las «extra» se quedan en la Tienda
            continue
        progs = [str(p.get("name"))[:80] for p in (((m or {}).get("requirements") or {}).get("programs") or [])
                 if isinstance(p, dict) and p.get("bundled") is False and not p.get("optional") and p.get("name")
                 and not _check(p)]
        items.append({"id": r["id"], "name": r["name"], "icon": r["icon"], "description": r["description"],
                      "size": r["size"], "installed": r["installed"], "tier": tier,
                      "downloads": srvdownloads.summary(paths, m, catalog._target(paths, e)),
                      "checked": tier in ("recommended", "optional"), "programs": progs})
    order = {t: i for i, t in enumerate(TIERS)}
    items.sort(key=lambda x: order.get(x["tier"], 9))
    return {"show": show, "servers": items}


def welcome_done(paths: Paths) -> None:
    paths.run.mkdir(parents=True, exist_ok=True)
    _welcome_file(paths).write_text(json.dumps({"done": True, "at": time.time()}), encoding="utf-8")


def _install_programs_of(paths: Paths, cfg: dict, sid: str, rep: Reporter) -> None:
    """Programas del sistema que le faltan a un servidor recién instalado: van en la misma cola.
    Un fallo (contraseña cancelada, sin terminal…) no para la cola: queda el aviso en el panel superior."""
    for p in programs(paths, cfg):
        if p["server"] != sid or p["optional"] or p["method"] != "admin":
            continue
        rep.step(_("{server} necesita «{name}»: se instala ahora.", server=p["server_name"], name=p["name"]))
        try:
            install_program(paths, cfg, sid, p["name"], rep)
        except KasaiiError as err:
            rep.warn(_("«{name}» no se instaló: {e}", name=p["name"], e=str(err).splitlines()[0]))


def install_many(paths: Paths, cfg: dict, ids: list[str], rep: Reporter, optional: Optional[dict] = None) -> None:
    """Cola de instalación: uno detrás de otro; un fallo no para los siguientes.
    optional: {id del servidor: [ids de descargas opcionales marcadas]}."""
    optional = optional if isinstance(optional, dict) else {}
    ids = [i for i in dict.fromkeys(str(x) for x in ids) if i][:20]
    if not ids:
        raise KasaiiError(_("No has elegido ningún servidor."))
    errors = []
    for n, sid in enumerate(ids):
        rep.steps(n, len(ids), _("Instalando {i} de {n}: {sid}", i=n + 1, n=len(ids), sid=sid))
        try:
            opt = optional.get(sid)
            catalog.install(paths, cfg, sid, rep,
                            optional={str(x) for x in opt} if isinstance(opt, list) else None)
        except KasaiiError as err:
            rep.warn(f"{sid}: {str(err).splitlines()[0]}")
            errors.append(sid)
            continue
        _install_programs_of(paths, cfg, sid, rep)
    rep.steps(len(ids), len(ids), _("Listo"))
    if errors:
        raise KasaiiError(_("No se pudieron instalar: {list}", list=", ".join(errors)))
