"""Diálogo nativo «Abrir fichero» del sistema, para elegir un fichero del propio equipo.

El navegador no da la ruta real de un fichero elegido en la página (solo podría subir una copia). Como la WebUI corre
en el mismo equipo, es KASAII quien abre el diálogo y recibe la ruta:
  · Linux: zenity (GNOME y la mayoría) o kdialog (KDE);
  · macOS: osascript «choose file»;
  · Windows: OpenFileDialog de .NET, vía PowerShell.
Sin ninguno de ellos, devuelve available=False y la WebUI pide la ruta en un campo de texto.
"""
from __future__ import annotations

import os
import subprocess
from pathlib import Path
from typing import Optional

from .config import IS_LINUX, IS_MAC, IS_WINDOWS
from .util import which

TIMEOUT = 15 * 60


def _run(cmd: list[str]) -> tuple[int, str]:
    try:
        kw = {"creationflags": 0x08000000} if IS_WINDOWS else {}          # CREATE_NO_WINDOW
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=TIMEOUT, **kw)
        return r.returncode, (r.stdout or "").strip()
    except (OSError, subprocess.TimeoutExpired):
        return 1, ""


def available() -> bool:
    if IS_LINUX:
        return bool((os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"))
                    and (which("zenity") or which("kdialog")))
    return IS_MAC or IS_WINDOWS


def pick_file(title: str, ext: str = "gguf", start: Optional[Path] = None) -> dict:
    """{"available": bool, "path": str|None}. path None = el usuario canceló."""
    start = start or Path.home()
    if not available():
        return {"available": False, "path": None}
    if IS_LINUX and which("zenity"):
        rc, out = _run(["zenity", "--file-selection", f"--title={title}", f"--filename={start}/",
                        f"--file-filter=*.{ext} *.{ext.upper()}", "--file-filter=*"])
    elif IS_LINUX:
        rc, out = _run(["kdialog", "--title", title, "--getopenfilename", str(start), f"*.{ext} *.{ext.upper()}"])
    elif IS_MAC:
        t = title.replace('"', "'")
        rc, out = _run(["osascript", "-e",
                        f'POSIX path of (choose file with prompt "{t}" default location (POSIX file "{start}"))'])
    else:
        t = title.replace("'", "''")
        ps = ("Add-Type -AssemblyName System.Windows.Forms; $d = New-Object System.Windows.Forms.OpenFileDialog; "
              f"$d.Title = '{t}'; $d.Filter = '*.{ext}|*.{ext}|*.*|*.*'; $d.InitialDirectory = '{start}'; "
              "if ($d.ShowDialog() -eq 'OK') { $d.FileName }")
        rc, out = _run(["powershell", "-NoProfile", "-STA", "-Command", ps])
    path = out.splitlines()[-1].strip() if rc == 0 and out else ""
    return {"available": True, "path": path or None}
