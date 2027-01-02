"""WebUI de chat (webui/app.py): instalación en IA_DIR/webui, arranque/parada y estado.

La WebUI solo usa la biblioteca estándar (Python 3.10+), así que se ejecuta con el
mismo Python que KASAII: no hace falta venv. Lee la URL y el modelo del motor
directamente de IA_DIR/kasaii_config.json; webui.env solo guarda lo propio de la WebUI.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Optional

from .i18n import _
from . import service
from .config import IS_WINDOWS, PKG_DIR, Paths
from .util import KasaiiError, Reporter, kill_pid, pid_alive, port_owner, process_cmdline, process_cmdline_full

DEFAULT_PORT = 9999
HOST = "127.0.0.1"
MIN_PY = (3, 10)
# Lo que el instalador antiguo escribía por defecto en webui.env: ahora sale de kasaii_config.json
_OLD_DEFAULTS = {"MAPLE_URL": "http://127.0.0.1:10000/v1", "MAPLE_MODEL": "maple-preview"}


def source_dir() -> Optional[Path]:
    """Carpeta webui/ que acompaña a este programa (junto a kasaii/, o dentro del AppImage)."""
    for d in (PKG_DIR.parent / "webui", Path(os.environ.get("APPDIR", "/nonexistent")) / "webui"):
        if (d / "app.py").is_file():
            return d
    return None


# ----------------------------------------------------------------------------- webui.env

def read_env(paths: Paths) -> dict[str, str]:
    out: dict[str, str] = {}
    try:
        text = paths.webui_env.read_text(encoding="utf-8-sig", errors="replace")
    except OSError:
        return out
    for line in text.splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            out[k.strip()] = v.strip().strip('"').strip("'")
    return out


def set_env(paths: Paths, key: str, value: Optional[str]) -> None:
    """Cambia (o comenta, si value es None) una clave de webui.env conservando el resto del fichero."""
    lines = paths.webui_env.read_text(encoding="utf-8-sig").splitlines() if paths.webui_env.exists() else []
    rx = re.compile(rf"^\s*{re.escape(key)}\s*=")
    out, done = [], False
    for line in lines:
        if rx.match(line):
            if value is not None and not done:
                out.append(f"{key}={value}")
            done = True
        else:
            out.append(line)
    if value is not None and not done:
        out.append(f"{key}={value}")
    paths.webui.mkdir(parents=True, exist_ok=True)
    paths.webui_env.write_text("\n".join(out) + "\n", encoding="utf-8")


def port(paths: Paths) -> int:
    v = os.environ.get("WEBUI_PORT") or read_env(paths).get("WEBUI_PORT")
    try:
        return int(v) if v else DEFAULT_PORT
    except ValueError:
        return DEFAULT_PORT


def url(paths: Paths) -> str:
    return f"http://{HOST}:{port(paths)}"


def _write_default_env(paths: Paths) -> None:
    paths.webui_env.write_text(f"""# KASAII WebUI — configuración (CLAVE=valor). Las variables de entorno reales tienen prioridad.
# Tras editar, reinicia la WebUI (kasaii webui restart, o desde la ventana de KASAII).
#
# La URL de la API y el modelo se toman solos de {paths.config.name}
# (puerto del motor y modelo activo). Descomenta solo para forzar otro servidor:
# KASAII_URL=http://127.0.0.1:10000/v1
# KASAII_MODEL=maple-preview
IA_DIR={paths.base}
WEBUI_PORT={DEFAULT_PORT}
# WEBUI_ALLOWED_HOSTS=mi-equipo.local
# WEBUI_DATA=
""", encoding="utf-8")


def _migrate_env(paths: Paths, rep: Reporter) -> None:
    """webui.env del instalador antiguo: deja de fijar URL/modelo si eran los valores por defecto."""
    env = read_env(paths)
    for k, default in _OLD_DEFAULTS.items():
        if env.get(k) == default:
            lines = paths.webui_env.read_text(encoding="utf-8-sig").splitlines()
            rx = re.compile(rf"^\s*{k}\s*=")
            lines = [f"# {ln.strip()}   (ya no hace falta: se toma de kasaii_config.json)" if rx.match(ln) else ln
                     for ln in lines]
            paths.webui_env.write_text("\n".join(lines) + "\n", encoding="utf-8")
            rep.log(_('webui.env: {k} ahora sigue al motor (antes fijo a {default})', k=k, default=default))


# ----------------------------------------------------------------------------- instalación

def older_than_installed(paths: Paths) -> bool:
    """¿Este programa es más viejo que el KASAII instalado en IA_DIR/app? (p. ej. tras actualizar desde la WebUI)."""
    from . import versioning
    return versioning.newer(versioning.of_package(paths.app / "kasaii"), versioning.current())


def installed(paths: Paths) -> bool:
    return paths.webui_app.is_file()


def check_python() -> None:
    if sys.version_info < MIN_PY:
        raise KasaiiError(_('La WebUI necesita Python {v}.{v2} o superior (este es {v3}).', v=MIN_PY[0], v2=MIN_PY[1], v3=sys.version.split()[0]))


MODULES = ("lan.py",)        # módulos de la WebUI además de app.py (se copian con ella a IA_DIR/webui)


def same_files(paths: Paths, src: Path) -> bool:
    """¿La WebUI instalada (app.py, sus módulos y traducciones) es idéntica a la de src?"""
    try:
        if (src / "app.py").read_bytes() != paths.webui_app.read_bytes():
            return False
        for name in MODULES:
            if (src / name).is_file() and (src / name).read_bytes() != (paths.webui / name).read_bytes():
                return False
        for f in (src / "i18n").glob("*.json"):
            if f.read_bytes() != (paths.webui / "i18n" / f.name).read_bytes():
                return False
        return True
    except OSError:
        return False


def install(paths: Paths, rep: Reporter, src: Optional[Path] = None, force: bool = False) -> None:
    """Copia app.py; style.css y webui.env son del usuario y no se pisan.
    src: carpeta webui/ de otra versión (al actualizar KASAII); por defecto, la que acompaña a este programa."""
    check_python()
    if src is None:
        service.install_app_copy(paths, rep)   # la WebUI carga la gestión (kasaii) desde IA_DIR/app
        if not force and older_than_installed(paths):
            if installed(paths):
                rep.log(_('La WebUI de {webui} es de un KASAII más nuevo: no se toca.', webui=paths.webui))
                return
        src = source_dir()
    if src is None:
        if installed(paths):
            rep.log(_('WebUI ya instalada en {webui} (no hay versión nueva junto al programa).', webui=paths.webui))
            return
        raise KasaiiError(_("No encuentro la carpeta webui/ junto al programa."))
    rep.step(_('Instalando la WebUI en {webui}', webui=paths.webui))
    paths.webui.mkdir(parents=True, exist_ok=True)
    if not (src / "app.py").resolve() == paths.webui_app.resolve():
        tmp = paths.webui / ".app.py.tmp"
        for name in MODULES:               # antes que app.py: app.py los importa
            if (src / name).is_file():
                t2 = paths.webui / f".{name}.tmp"
                shutil.copyfile(src / name, t2)
                os.replace(t2, paths.webui / name)
        shutil.copyfile(src / "app.py", tmp)
        os.replace(tmp, paths.webui_app)
        if (src / "style.css").is_file() and not (paths.webui / "style.css").exists():
            shutil.copyfile(src / "style.css", paths.webui / "style.css")
        if (src / "i18n").is_dir():          # traducciones de la interfaz: se actualizan siempre
            dst = paths.webui / "i18n"
            dst.mkdir(exist_ok=True)
            for f in (src / "i18n").glob("*.json"):
                shutil.copyfile(f, dst / f.name)
    if paths.webui_env.exists():
        _migrate_env(paths, rep)
    else:
        _write_default_env(paths)
        rep.log(_('Creado {webui_env}', webui_env=paths.webui_env))
    if (paths.webui / "venv").is_dir():
        rep.log(_('(La carpeta {v} del instalador antiguo ya no se usa; puedes borrarla.)', v=paths.webui / 'venv'))
    rep.log(_('✅ WebUI lista: {url}', url=url(paths)))


# ----------------------------------------------------------------------------- estado

def health(paths: Paths, timeout: float = 1.5) -> bool:
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(f"{url(paths)}/api/meta", timeout=timeout) as r:
            return r.status == 200
    except Exception:
        return False


def read_pid(paths: Paths) -> Optional[int]:
    try:
        pid = int(paths.webui_pid.read_text().strip())
    except (OSError, ValueError):
        return None
    # en Windows tasklist no muestra la línea de órdenes: basta con que el PID siga vivo
    if pid_alive(pid) and (IS_WINDOWS or "app.py" in process_cmdline(pid)):
        return pid
    return None


def status(paths: Paths) -> dict:
    ok = health(paths) if installed(paths) else False
    pid = read_pid(paths)
    return {"installed": installed(paths), "running": ok or pid is not None, "health": ok, "pid": pid,
            "url": url(paths)}


# ----------------------------------------------------------------------------- arranque / parada

def _env(paths: Paths, log: Optional[Path]) -> dict:
    env = {**os.environ, "IA_DIR": str(paths.base)}
    if log:
        env["WEBUI_LOG"] = str(log)
    return env


def _port_busy(p: int) -> bool:
    import socket
    try:
        with socket.create_connection((HOST, p), timeout=0.5):
            return True
    except OSError:
        return False


def start(paths: Paths, rep: Reporter, no_engine: bool = False) -> None:
    """no_engine: arranque al iniciar sesión; la WebUI y los MCP arrancan, el modelo se carga con la 1.ª pregunta."""
    check_python()
    if not installed(paths):
        install(paths, rep)
    if health(paths):
        rep.log(_('La WebUI ya está en marcha: {url}', url=url(paths)))
        return
    if _port_busy(port(paths)):
        raise KasaiiError(_('El puerto {port} lo usa otro programa. Cambia WEBUI_PORT en {webui_env}.', port=port(paths), webui_env=paths.webui_env))
    paths.ensure()
    kw: dict = {"creationflags": 0x08000000 | 0x00000200} if IS_WINDOWS else {"start_new_session": True}
    env = _env(paths, paths.webui_log)
    if no_engine:
        env["KASAII_NO_ENGINE"] = "1"
    p = subprocess.Popen([sys.executable, str(paths.webui_app)], cwd=str(paths.webui),
                         env=env, stdin=subprocess.DEVNULL,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, close_fds=True, **kw)
    paths.webui_pid.write_text(str(p.pid))
    for _i in range(20):
        time.sleep(0.25)
        if p.poll() is not None:
            raise KasaiiError(_("La WebUI se cerró al arrancar. Registro:") + "\n" + tail_log(paths))
        if health(paths, timeout=0.5):
            break
    rep.log(_('✅ WebUI en {url}', url=url(paths)))


def _orphan_pid(paths: Paths) -> Optional[int]:
    """WebUI de KASAII para esta carpeta IA que sigue abierta sin su PID (se borró IA_DIR/run, o la arrancó otra
    versión): la que escucha en el puerto, si su línea de órdenes o su /api/meta apuntan a este IA_DIR."""
    if not health(paths):
        return None
    pid = port_owner(port(paths))
    if not pid:
        return None
    cmd = process_cmdline_full(pid)
    if "app.py" not in cmd:
        return None
    if str(paths.base) in cmd:
        return pid
    try:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(f"{url(paths)}/api/meta", timeout=2) as r:
            if json.loads(r.read().decode("utf-8")).get("ia_dir") == str(paths.base):
                return pid
    except Exception:  # noqa: BLE001
        pass
    return None


def _ask_shutdown(paths: Paths) -> None:
    """Pide a la WebUI que lo pare todo (motor, revisor, servidores MCP) antes de cerrarla."""
    req = urllib.request.Request(f"{url(paths)}/api/admin/shutdown", data=b"{}", method="POST", headers={
        "Content-Type": "application/json", "Origin": url(paths),
        "X-Kasaii-Admin": "1", "X-Maple-Admin": "1"})            # X-Maple-Admin: versiones hasta 2.7.0
    try:
        urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req, timeout=20).read()
    except Exception:  # noqa: BLE001
        pass


def stop(paths: Paths, rep: Reporter) -> bool:
    stopped = False
    pid = read_pid(paths)
    if pid:
        rep.log(_('Deteniendo la WebUI (PID {pid})', pid=pid))
        kill_pid(pid)
        stopped = True
    else:
        orphan = _orphan_pid(paths)
        if orphan:
            rep.log(_("Se cierra una WebUI de KASAII que seguía abierta sin registro (PID {pid}).", pid=orphan))
            _ask_shutdown(paths)
            for _i in range(20):
                if not pid_alive(orphan):
                    break
                time.sleep(0.25)
            kill_pid(orphan)
            stopped = True
    paths.webui_pid.unlink(missing_ok=True)
    if stopped:
        for _i in range(40):                     # espera a que el puerto quede libre para la nueva
            if not _port_busy(port(paths)):
                break
            time.sleep(0.25)
    return stopped


def run_foreground(paths: Paths, log: Optional[Path] = None) -> int:
    """Modo servicio: el proceso es la propia WebUI."""
    check_python()
    if not installed(paths):
        raise KasaiiError(_('La WebUI no está instalada en {webui}.', webui=paths.webui))
    paths.ensure()
    env = _env(paths, log)
    args = [sys.executable, str(paths.webui_app)]
    if not IS_WINDOWS:
        os.chdir(paths.webui)
        paths.webui_pid.write_text(str(os.getpid()))
        os.execve(sys.executable, args, env)
    p = subprocess.Popen(args, cwd=str(paths.webui), env=env, stdin=subprocess.DEVNULL,
                         creationflags=0x08000000 if log else 0)
    paths.webui_pid.write_text(str(p.pid))
    try:
        return p.wait()
    except KeyboardInterrupt:
        kill_pid(p.pid)
        return 130
    finally:
        paths.webui_pid.unlink(missing_ok=True)


def tail_log(paths: Paths, n: int = 20) -> str:
    try:
        return "\n".join(paths.webui_log.read_text(encoding="utf-8", errors="replace").splitlines()[-n:])
    except OSError:
        return _("(sin registro)")


def uninstall(paths: Paths, rep: Reporter, purge: bool = False, delete_chats: bool = False) -> None:
    stop(paths, rep)
    if not purge:
        return
    keep = set() if delete_chats else {"chats", "style.css", "webui.env"}
    if not paths.webui.is_dir():
        return
    for item in paths.webui.iterdir():
        if item.name in keep:
            continue
        shutil.rmtree(item, ignore_errors=True) if item.is_dir() else item.unlink(missing_ok=True)
    try:
        paths.webui.rmdir()
    except OSError:
        rep.log(_('Se conservan tus conversaciones y ajustes en {webui}', webui=paths.webui))
