"""Utilidades de lanzamiento: copia estable del programa y orden para ejecutarlo desde fuera.

KASAII ya no deja servicios en segundo plano (systemd, launchd, tareas programadas):
se abre desde su icono, arranca motor y MCP, y lo para todo al apagarse.
Los servicios de versiones anteriores se detectan y desactivan en legacy.py.
"""
from __future__ import annotations

import shutil
import sys
from pathlib import Path

from .i18n import _
from .config import IS_LINUX, IS_WINDOWS, PKG_DIR, Paths, running_from_appimage
from .util import Reporter, check_run, privileged

LEGACY_UNIT = Path("/etc/systemd/system/maple-server.service")
_copied: set[str] = set()   # una copia por proceso basta


# ----------------------------------------------------------------------------- copia estable del programa

def install_app_copy(paths: Paths, rep: Reporter, source: Path | None = None, force: bool = False) -> None:
    """Copia el paquete a IA_DIR/app (lo usan los iconos), sin cambiar una versión más nueva por otra más vieja."""
    from . import versioning
    src_pkg = Path(source) if source else PKG_DIR
    if running_from_appimage() or (str(paths.app) in _copied and not force):
        return
    dest = paths.app / "maple_ai"
    if src_pkg.resolve() == dest.resolve():
        return
    have, mine = versioning.of_package(dest), versioning.of_package(src_pkg)
    if not force and have and versioning.newer(have, mine):
        rep.log(_('En {app} ya hay KASAII {have}, más nuevo que este ({mine}): no se toca.', app=paths.app, have=have, mine=mine))
        _copied.add(str(paths.app))
        return
    PKG = src_pkg
    tmp = paths.app / ".maple_ai.tmp"
    shutil.rmtree(tmp, ignore_errors=True)
    shutil.copytree(PKG, tmp, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    shutil.rmtree(dest, ignore_errors=True)
    tmp.rename(dest)
    launcher = paths.app / "maple_launch.py"
    launcher.write_text(
        "# Generado por KASAII: lanzador estable (lo usan los iconos de escritorio y menú)\n"
        "import os, sys\n"
        "sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))\n"
        f"os.environ.setdefault('IA_DIR', {str(paths.base)!r})\n"
        "from maple_ai.cli import main\n"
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


def launch_command(paths: Paths, *args: str, windowless: bool = False) -> list[str]:
    """Orden para ejecutar este programa desde fuera (servicio, acceso directo...)."""
    appimage = running_from_appimage()
    if appimage:
        return [appimage, *args]
    return [_python(windowless), str(paths.app / "maple_launch.py"), *args]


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
