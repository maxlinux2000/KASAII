"""Icono de KASAII en el escritorio y en el menú de aplicaciones.

  Linux   → ~/.local/share/applications/kasaii.desktop  + copia en el Escritorio
  macOS   → ~/Applications/KASAII.app                   + alias en el Escritorio
  Windows → menú Inicio\\Programas\\KASAII.lnk          + Escritorio\\KASAII.lnk

Al pulsarlo se ejecuta «open»: si KASAII ya está abierto, solo abre el navegador; si no,
arranca la WebUI, que a su vez arranca el motor y los servidores MCP.
"""
from __future__ import annotations

import os
import plistlib
import shutil
import tempfile
from pathlib import Path

from .i18n import _
from . import service
from .config import IS_LINUX, IS_MAC, IS_WINDOWS, PKG_DIR, Paths
from .util import KasaiiError, Reporter, capture, check_run, which

APP_NAME = "KASAII"
COMMENT = "Tu IA en casa: chat local con modelos ternarios"
ASSETS = PKG_DIR / "assets"


def _icon_src(paths: Paths, name: str) -> Path:
    """Icono dentro de la copia estable del programa (IA_DIR/app), para que no dependa de la descarga."""
    p = paths.app / "kasaii" / "assets" / name
    return p if p.exists() else ASSETS / name


def _desktop_dir() -> Path:
    if IS_LINUX and which("xdg-user-dir"):
        rc, out = capture(["xdg-user-dir", "DESKTOP"])
        if rc == 0 and out.strip() and Path(out.strip()) != Path.home():
            return Path(out.strip())
    for name in ("Desktop", "Escritorio", "Bureau", "Schreibtisch", "Scrivania"):
        if (Path.home() / name).is_dir():
            return Path.home() / name
    return Path.home() / "Desktop"


def _targets() -> list[Path]:
    if IS_LINUX:
        apps = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share") / "applications"
        return [apps / "kasaii.desktop", _desktop_dir() / "kasaii.desktop"]
    if IS_MAC:
        return [Path.home() / "Applications" / f"{APP_NAME}.app", _desktop_dir() / APP_NAME]
    if IS_WINDOWS:
        return [_win_folder("Programs") / f"{APP_NAME}.lnk", _win_folder("Desktop") / f"{APP_NAME}.lnk"]
    return []


def _win_folder(name: str) -> Path:
    rc, out = capture(["powershell", "-NoProfile", "-Command", f"[Environment]::GetFolderPath('{name}')"])
    if rc == 0 and out.strip():
        return Path(out.strip().splitlines()[-1])
    base = Path(os.environ.get("APPDATA", Path.home()))
    return base / "Microsoft" / "Windows" / "Start Menu" / "Programs" if name == "Programs" else Path.home() / "Desktop"


def on_desktop() -> bool:
    t = _targets()
    return len(t) > 1 and t[1].exists()


def installed() -> bool:
    t = _targets()
    return bool(t) and t[0].exists()


def install(paths: Paths, rep: Reporter, desktop: bool = True) -> list[Path]:
    service.install_app_copy(paths, rep)
    made: list[Path] = []
    if IS_LINUX:
        made = _linux(paths, desktop)
    elif IS_MAC:
        made = _mac(paths, desktop)
    elif IS_WINDOWS:
        made = _windows(paths, desktop, rep)
    else:
        raise KasaiiError(_("Sistema no soportado para crear accesos directos."))
    for m in made:
        rep.log(_('Icono creado: {m}', m=m))
    from .config import load_config, save_config
    cfg = load_config(paths)                     # para rehacerlos solos si un día cambia el lanzador
    cfg["shortcuts_cmd"] = service.launch_command(paths, "open")
    save_config(paths, cfg)
    return made


def remove(rep: Reporter) -> None:
    for t in _targets():
        if t.is_symlink() or t.is_file():
            t.unlink()
        elif t.is_dir() and t.suffix == ".app":
            shutil.rmtree(t)
        else:
            continue
        rep.log(_('Quitado: {t}', t=t))
    if IS_LINUX and which("update-desktop-database"):
        capture(["update-desktop-database", str(_targets()[0].parent)])


# ----------------------------------------------------------------------------- Linux

def _linux(paths: Paths, desktop: bool) -> list[Path]:
    cmd = service.launch_command(paths, "open")
    exec_line = " ".join(f'"{c}"' if " " in c else c for c in cmd)
    entry = f"""[Desktop Entry]
Type=Application
Version=1.0
Name={APP_NAME}
GenericName=Asistente de IA local
Comment={COMMENT}
Exec={exec_line}
Icon={_icon_src(paths, "icon-512.png")}
Terminal=false
Categories=Utility;Office;Education;
Keywords=IA;AI;chat;LLM;Maple;
StartupNotify=false
"""
    menu, desk = _targets()
    menu.parent.mkdir(parents=True, exist_ok=True)
    menu.write_text(entry, encoding="utf-8")
    menu.chmod(0o755)
    made = [menu]
    if which("update-desktop-database"):
        capture(["update-desktop-database", str(menu.parent)])
    if desktop and desk.parent.is_dir():
        desk.write_text(entry, encoding="utf-8")
        desk.chmod(0o755)
        if which("gio"):  # GNOME: sin esto pregunta «¿Confiar y lanzar?»
            capture(["gio", "set", str(desk), "metadata::trusted", "true"])
        made.append(desk)
    return made


# ----------------------------------------------------------------------------- macOS

def _mac(paths: Paths, desktop: bool) -> list[Path]:
    app, alias = _targets()
    contents = app / "Contents"
    if app.exists():
        shutil.rmtree(app)
    (contents / "MacOS").mkdir(parents=True)
    (contents / "Resources").mkdir()
    cmd = service.launch_command(paths, "open")
    q = " ".join("'" + c.replace("'", "'\\''") + "'" for c in cmd)
    runner = contents / "MacOS" / APP_NAME
    runner.write_text(f"#!/bin/sh\n# Lanzador de KASAII\nexec {q} >/dev/null 2>&1\n", encoding="utf-8")
    runner.chmod(0o755)
    info = {"CFBundleName": APP_NAME, "CFBundleDisplayName": APP_NAME, "CFBundleIdentifier": "org.kasaii.launcher",
            "CFBundleExecutable": APP_NAME, "CFBundlePackageType": "APPL", "CFBundleShortVersionString": "1.0",
            "CFBundleVersion": "1", "LSMinimumSystemVersion": "10.13", "NSHighResolutionCapable": True}
    if _mac_icns(paths, contents / "Resources" / "kasaii.icns"):
        info["CFBundleIconFile"] = "kasaii"
    with open(contents / "Info.plist", "wb") as f:
        plistlib.dump(info, f)
    made = [app]
    if desktop and alias.parent.is_dir():
        if alias.is_symlink() or alias.exists():
            alias.unlink()
        alias.symlink_to(app)
        made.append(alias)
    capture(["touch", str(app)])  # que el Finder refresque el icono
    return made


def _mac_icns(paths: Paths, dest: Path) -> bool:
    src = _icon_src(paths, "icon-512.png")
    if not (which("sips") and which("iconutil") and src.exists()):
        return False
    with tempfile.TemporaryDirectory() as tmp:
        iconset = Path(tmp) / "kasaii.iconset"
        iconset.mkdir()
        for size in (16, 32, 128, 256, 512):
            for scale in (1, 2):
                px = size * scale
                if px > 512:
                    continue
                name = f"icon_{size}x{size}{'@2x' if scale == 2 else ''}.png"
                capture(["sips", "-z", str(px), str(px), str(src), "--out", str(iconset / name)])
        rc, _out = capture(["iconutil", "-c", "icns", str(iconset), "-o", str(dest)])
        return rc == 0 and dest.exists()


# ----------------------------------------------------------------------------- Windows

def _windows(paths: Paths, desktop: bool, rep: Reporter) -> list[Path]:
    cmd = service.launch_command(paths, "open", windowless=True)
    ico = _icon_src(paths, "favicon.ico")
    targets = _targets() if desktop else _targets()[:1]
    ps = ("foreach($p in $env:KASAII_LNKS.Split('|')){"
          "$s=(New-Object -ComObject WScript.Shell).CreateShortcut($p);"
          "$s.TargetPath=$env:KASAII_TARGET;$s.Arguments=$env:KASAII_ARGS;$s.WorkingDirectory=$env:KASAII_WD;"
          "$s.IconLocation=$env:KASAII_ICO;$s.Description=$env:KASAII_DESC;$s.Save()}")
    for t in targets:
        t.parent.mkdir(parents=True, exist_ok=True)
    env = {**os.environ, "KASAII_LNKS": "|".join(str(t) for t in targets), "KASAII_TARGET": cmd[0],
           "KASAII_ARGS": " ".join(f'"{a}"' for a in cmd[1:]), "KASAII_WD": str(paths.base),
           "KASAII_ICO": f"{ico},0", "KASAII_DESC": COMMENT}
    check_run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps], rep, env=env)
    return targets
