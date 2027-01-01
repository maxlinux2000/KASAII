"""Abrir KASAII al iniciar sesión (opcional, apagado por defecto).

Arranca la WebUI y los servidores MCP sin abrir el navegador y sin cargar el modelo: el motor se despierta con la
primera pregunta. Es un arranque de sesión normal, sin administrador ni demonios:

  Linux   → ~/.config/autostart/kasaii.desktop
  macOS   → ~/Library/LaunchAgents/org.kasaii.webui.plist  (RunAtLoad, sin KeepAlive)
  Windows → acceso directo KASAII.lnk en la carpeta Inicio

`legacy` reconoce estos nombres (NAMES) y no los trata como servicios antiguos.
"""
from __future__ import annotations

import os
import plistlib
from pathlib import Path

from .config import IS_LINUX, IS_MAC, IS_WINDOWS, Paths
from .util import Reporter, check_run

LABEL = "org.kasaii.webui"
LINUX_FILE = "kasaii.desktop"
WIN_FILE = "KASAII.lnk"
NAMES = {LABEL, LABEL + ".plist", LINUX_FILE, WIN_FILE}
ARGS = ("webui", "start", "--no-engine")


def supported() -> bool:
    return IS_LINUX or IS_MAC or IS_WINDOWS


def _path() -> Path:
    if IS_MAC:
        return Path.home() / "Library" / "LaunchAgents" / f"{LABEL}.plist"
    if IS_WINDOWS:
        return (Path(os.environ.get("APPDATA", Path.home())) / "Microsoft" / "Windows" / "Start Menu" / "Programs"
                / "Startup" / WIN_FILE)
    return Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "autostart" / LINUX_FILE


def enabled() -> bool:
    return supported() and _path().exists()


def enable(paths: Paths, rep: Reporter) -> Path:
    from . import service
    cmd = service.launch_command(paths, *ARGS, windowless=True)
    f = _path()
    f.parent.mkdir(parents=True, exist_ok=True)
    if IS_MAC:
        with open(f, "wb") as fh:
            plistlib.dump({"Label": LABEL, "ProgramArguments": cmd, "RunAtLoad": True,
                           "WorkingDirectory": str(paths.base), "ProcessType": "Interactive"}, fh)
    elif IS_WINDOWS:
        ps = ("$s=(New-Object -ComObject WScript.Shell).CreateShortcut($env:KASAII_LNK);"
              "$s.TargetPath=$env:KASAII_TARGET;$s.Arguments=$env:KASAII_ARGS;$s.WorkingDirectory=$env:KASAII_WD;"
              "$s.WindowStyle=7;$s.Description='KASAII';$s.Save()")
        env = {**os.environ, "KASAII_LNK": str(f), "KASAII_TARGET": cmd[0],
               "KASAII_ARGS": " ".join(f'"{a}"' for a in cmd[1:]), "KASAII_WD": str(paths.base)}
        check_run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps], rep, env=env)
    else:
        exec_line = " ".join(f'"{c}"' if " " in c else c for c in cmd)
        f.write_text("[Desktop Entry]\nType=Application\nName=KASAII\nComment=KASAII (al iniciar sesión)\n"
                     f"Exec={exec_line}\nTerminal=false\nNoDisplay=true\nX-GNOME-Autostart-enabled=true\n",
                     encoding="utf-8")
    rep.log(f"✅ {f}")
    return f


def disable(rep: Reporter) -> None:
    f = _path()
    if f.exists():
        f.unlink()
        rep.log(f"🗑 {f}")
