"""Utilidades de lanzamiento: copia estable del programa y orden para ejecutarlo desde fuera.

KASAII ya no deja servicios en segundo plano (systemd, launchd, tareas programadas):
se abre desde su icono, arranca motor y MCP, y lo para todo al apagarse.
Los servicios de versiones anteriores se detectan y desactivan en legacy.py.
"""
from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path

from .i18n import _
from .config import IS_LINUX, IS_WINDOWS, PKG_DIR, Paths, packaged_launcher, running_from_appimage
from .util import Reporter, check_run, privileged

LEGACY_UNIT = Path("/etc/systemd/system/maple-server.service")
_copied: set[str] = set()   # una copia por proceso basta


# ----------------------------------------------------------------------------- copia estable del programa

def install_app_copy(paths: Paths, rep: Reporter, source: Path | None = None, force: bool = False) -> None:
    """Copia el paquete a IA_DIR/app (lo usan los iconos), sin cambiar una versión más nueva por otra más vieja."""
    from . import versioning
    src_pkg = Path(source) if source else PKG_DIR
    # el AppImage instala su propio Python y su código en IA_DIR/app/runtime: no hace falta otra copia
    if packaged_launcher() or running_from_appimage() or (str(paths.app) in _copied and not force):
        return
    dest = paths.app / "kasaii"
    if src_pkg.resolve() == dest.resolve():
        return
    have, mine = versioning.of_package(dest), versioning.of_package(src_pkg)
    if not force and have and versioning.newer(have, mine):
        rep.log(_('En {app} ya hay KASAII {have}, más nuevo que este ({mine}): no se toca.', app=paths.app, have=have, mine=mine))
        _copied.add(str(paths.app))
        return
    PKG = src_pkg
    tmp = paths.app / ".kasaii.tmp"
    shutil.rmtree(tmp, ignore_errors=True)
    shutil.copytree(PKG, tmp, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    shutil.rmtree(dest, ignore_errors=True)
    tmp.rename(dest)
    # hasta 2.7.0 el paquete se llamaba maple_ai y el lanzador maple_launch.py
    shutil.rmtree(paths.app / "maple_ai", ignore_errors=True)
    (paths.app / "maple_launch.py").unlink(missing_ok=True)
    launcher = paths.app / "kasaii_launch.py"
    launcher.write_text(
        "# Generado por KASAII: lanzador estable (lo usan los iconos de escritorio y menú)\n"
        "import os, sys\n"
        "sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))\n"
        f"os.environ.setdefault('IA_DIR', {str(paths.base)!r})\n"
        "from kasaii.cli import main\n"
        "sys.exit(main())\n", encoding="utf-8")
    _copied.add(str(paths.app))
    rep.log(_('Programa copiado a {app}', app=paths.app))


def _python(windowless: bool = False) -> str:
    exe = Path(sys.executable)
    if IS_WINDOWS:
        if windowless:
            w = exe.with_name("pythonw.exe")
            if w.exists():
                return str(w)
        elif exe.name.lower() == "pythonw.exe" and exe.with_name("python.exe").exists():
            return str(exe.with_name("python.exe"))
    return str(exe)


# programas del usuario que pueden estar «dentro» de una carpeta de IA/MCP sin ser de KASAII: nunca se cierran
_INTERACTIVE = {"bash", "sh", "zsh", "fish", "dash", "ksh", "tcsh", "csh", "nano", "vim", "vi", "nvim", "emacs",
                "less", "more", "mc", "tmux", "screen", "ssh", "su", "sudo", "login", "code", "gedit", "kate", "nautilus",
                "dolphin", "thunar", "nemo", "git", "top", "htop"}


# programas que ejecutan servidores MCP y la WebUI (el script va como primer argumento)
_INTERPRETERS = ("python", "pythonw", "node", "deno", "bun", "java", "ruby", "perl", "php", "uv", "uvx",
                 "bash", "sh", "dash", "zsh", "powershell", "pwsh")


def stale_processes(paths: Paths) -> list[tuple[int, str]]:
    """Procesos de KASAII de esta carpeta IA: la WebUI, los llama-server y los servidores MCP (por su línea de
    órdenes o, en Linux, por su carpeta de trabajo). Nunca el proceso actual ni sus padres."""
    from .util import list_processes
    norm = lambda s: s.replace("\\", "/").lower() if IS_WINDOWS else s
    base = norm(str(paths.base)).rstrip("/") + "/"
    webui_app = base + "webui/app.py"
    mcp = base + "mcp/" if IS_WINDOWS else base + "MCP/"
    mine = {os.getpid()}
    try:
        mine.add(os.getppid())
    except OSError:
        pass
    found = []
    for pid, cmd, cwd, argv in list_processes():
        if pid in mine or not argv:
            continue
        a0 = norm(argv[0])
        exe = os.path.basename(a0).lower()
        script = norm(next((a for a in argv[1:] if not a.startswith("-")), ""))   # primer argumento que no es opción
        interp = exe.startswith(_INTERPRETERS)
        w = norm(cwd).rstrip("/") + "/"
        # solo por el programa y su script, nunca por cualquier texto de la línea de órdenes: un «nano ~/IA/MCP/…»
        # o un «tail -f ~/IA/webui/…» del usuario no son de KASAII
        if ((interp and script == webui_app)                                                    # la WebUI
                or (exe.startswith("llama-server") and (a0.startswith(base) or base in norm(cmd)))  # motores
                or (interp and os.path.basename(script).lower().startswith("llama-server") and script.startswith(base))
                or a0.startswith(mcp)                                                           # python de su venv…
                or (interp and script.startswith(mcp))                                          # …o su script
                or (cwd and w.startswith(mcp) and w != mcp and exe.lstrip("-") not in _INTERACTIVE
                    and (interp or a0.startswith(mcp)))):                                       # Linux: su carpeta
            found.append((pid, cmd))
    return found


def stop_stale(paths: Paths, rep: Reporter) -> int:
    """Para todo lo que quede en marcha de KASAII en esta carpeta IA (de una versión anterior, de una carpeta IA
    borrada o de una ventana cerrada sin «Apagar»). Primero se lo pide a la WebUI; lo que quede, se termina."""
    from . import webui
    from .util import kill_pid, pid_alive
    import time
    if webui.health(paths):
        webui._ask_shutdown(paths)
        time.sleep(1.5)
    procs = stale_processes(paths)
    for pid, cmd in procs:
        rep.log(_("Se cierra un proceso de KASAII que seguía en marcha (PID {pid}): {cmd}", pid=pid, cmd=cmd[:120]))
        try:
            kill_pid(pid, timeout=8, tree=True)
        except Exception:  # noqa: BLE001
            pass
    for pid, _cmd in procs:
        for _i in range(20):
            if not pid_alive(pid):
                break
            time.sleep(0.25)
    for f in (paths.webui_pid, paths.pidfile, paths.run / "aux.pid"):
        try:
            f.unlink()
        except OSError:
            pass
    return len(procs)


def launch_command(paths: Paths, *args: str, windowless: bool = False) -> list[str]:
    """Orden para ejecutar este programa desde fuera (servicio, acceso directo...)."""
    launcher = packaged_launcher()
    if launcher and launcher.lower().endswith((".pyw", ".py")):     # instalador de Windows
        return [_python(windowless), launcher, *args]
    if launcher:
        return [launcher, *args]
    appimage = running_from_appimage()
    if appimage:
        return [appimage, *args]
    return [_python(windowless), str(paths.app / "kasaii_launch.py"), *args]


# ----------------------------------------------------------------------------- instalación antigua (bash)

def legacy_service_present() -> bool:
    return IS_LINUX and LEGACY_UNIT.exists()


def remove_legacy_service(rep: Reporter, gui: bool) -> None:
    """Quita el servicio de sistema 'maple-server' creado por install_maple_ai.sh (versión bash)."""
    if not legacy_service_present():
        return
    rep.step(_("Quitando el servicio antiguo maple-server.service (necesita permisos de administrador)"))
    script = (f"systemctl disable --now maple-server.service 2>/dev/null; rm -f {LEGACY_UNIT}; "
              "systemctl daemon-reload")
    check_run(privileged(["sh", "-c", script], gui), rep)
