"""Servicios en segundo plano que apuntan a ~/IA (de versiones anteriores o de los instaladores MCP).

KASAII ya no los necesita: arranca motor y MCP al abrirse y los para al apagarse.
Aquí se detectan y se desactivan, de forma reversible:

  Linux   → unidades systemd de usuario  (systemctl --user disable --now)
  macOS   → LaunchAgents                 (bootout + el .plist pasa a .plist.disabled)
  Windows → tareas programadas           (schtasks /Change /DISABLE)
            y lanzadores de la carpeta Inicio (se mueven a IA_DIR/run/inicio-desactivado/)
"""
from __future__ import annotations

import csv
import io
import os
import shutil
from dataclasses import dataclass
from pathlib import Path

from .config import IS_LINUX, IS_MAC, IS_WINDOWS, Paths
from .util import Reporter, capture

OWN = {"maple-ai.service", "maple-webui.service", "com.maple-ai.server", "com.maple.webui",
       "Maple AI.lnk", "Maple WebUI.lnk"}


@dataclass
class BgService:
    kind: str        # systemd | launchd | schtasks | startup
    name: str
    path: str        # fichero o nombre de la tarea
    active: bool
    own: bool        # creado por versiones anteriores de este programa

    def as_dict(self) -> dict:
        return {"kind": self.kind, "name": self.name, "path": self.path, "active": self.active, "own": self.own}


def _mentions(text: str, needles: list[str]) -> bool:
    low = text.lower()
    return any(n.lower() in low for n in needles)


def _needles(paths: Paths) -> list[str]:
    base = str(paths.base)
    out = [base]
    if IS_WINDOWS:
        out.append(base.replace("\\", "/"))
    return out


def find(paths: Paths) -> list[BgService]:
    from .autostart import NAMES as AUTOSTART       # «abrir al iniciar sesión» de esta versión: no es antiguo
    found: list[BgService] = []
    needles = _needles(paths)
    if IS_LINUX:
        d = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "systemd" / "user"
        for unit in sorted(d.glob("*.service")) if d.is_dir() else []:
            try:
                txt = unit.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            if unit.name in OWN or _mentions(txt, needles):
                enabled = capture(["systemctl", "--user", "is-enabled", unit.name])[1].strip()
                active = capture(["systemctl", "--user", "is-active", unit.name])[1].strip() == "active"
                if enabled in ("enabled", "linked") or active:
                    found.append(BgService("systemd", unit.name, str(unit), active, unit.name in OWN))
    elif IS_MAC:
        d = Path.home() / "Library" / "LaunchAgents"
        for pl in sorted(d.glob("*.plist")) if d.is_dir() else []:
            try:
                txt = pl.read_bytes().decode("utf-8", errors="replace")
            except OSError:
                continue
            label = pl.stem
            if label in AUTOSTART:
                continue
            if label in OWN or _mentions(txt, needles):
                rc, out = capture(["launchctl", "print", f"gui/{os.getuid()}/{label}"])
                found.append(BgService("launchd", label, str(pl), rc == 0 and "state = running" in out, label in OWN))
    elif IS_WINDOWS:
        rc, out = capture(["schtasks", "/Query", "/FO", "CSV", "/V", "/NH"], timeout=60)
        if rc == 0:
            for row in csv.reader(io.StringIO(out)):
                if len(row) < 9:
                    continue
                name = row[1].lstrip("\\")
                if any(_mentions(c, needles) for c in row) and "disabled" not in " ".join(row).lower() \
                        and "deshabilitad" not in " ".join(row).lower():
                    if not any(s.name == name for s in found):
                        found.append(BgService("schtasks", name, name, "running" in row[3].lower()
                                               or "ejecut" in row[3].lower(), False))
        startup = Path(os.environ.get("APPDATA", Path.home())) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup"
        for f in sorted(startup.glob("*")) if startup.is_dir() else []:
            if f.suffix.lower() not in (".lnk", ".vbs", ".cmd", ".bat") or f.name in AUTOSTART:
                continue
            try:
                raw = f.read_bytes()
            except OSError:
                continue
            hit = f.name in OWN or any(n.encode("utf-16-le").lower() in raw.lower() or n.encode().lower() in raw.lower()
                                       for n in needles)
            if hit:
                found.append(BgService("startup", f.name, str(f), False, f.name in OWN))
    return found


def disable(paths: Paths, svc: BgService, rep: Reporter) -> None:
    if svc.kind == "systemd":
        capture(["systemctl", "--user", "disable", "--now", svc.name])
        if svc.own:
            Path(svc.path).unlink(missing_ok=True)
        capture(["systemctl", "--user", "daemon-reload"])
    elif svc.kind == "launchd":
        capture(["launchctl", "bootout", f"gui/{os.getuid()}/{svc.name}"])
        p = Path(svc.path)
        if svc.own:
            p.unlink(missing_ok=True)
        elif p.exists():
            p.rename(p.with_name(p.name + ".disabled"))
    elif svc.kind == "schtasks":
        capture(["schtasks", "/End", "/TN", svc.name])
        capture(["schtasks", "/Change", "/TN", svc.name, "/DISABLE"])
    elif svc.kind == "startup":
        p = Path(svc.path)
        if svc.own:
            p.unlink(missing_ok=True)
        else:
            dest = paths.run / "inicio-desactivado"
            dest.mkdir(parents=True, exist_ok=True)
            shutil.move(str(p), str(dest / p.name))
    rep.log(f"Desactivado: {svc.name} ({svc.kind})"
            + ("" if svc.own else "  — reversible"))


def disable_all(paths: Paths, rep: Reporter, only_own: bool = False) -> int:
    n = 0
    for s in find(paths):
        if only_own and not s.own:
            continue
        disable(paths, s, rep)
        n += 1
    return n


def how_to_restore(svc: dict) -> str:
    k, name = svc["kind"], svc["name"]
    if k == "systemd":
        return f"systemctl --user enable --now {name}"
    if k == "launchd":
        return f"mv ~/Library/LaunchAgents/{name}.plist.disabled ~/Library/LaunchAgents/{name}.plist"
    if k == "schtasks":
        return f'schtasks /Change /TN "{name}" /ENABLE'
    return "mueve el fichero de IA\\run\\inicio-desactivado\\ a la carpeta Inicio"

