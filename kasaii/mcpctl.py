"""Servidores MCP de ~/IA/MCP/<carpeta>/: descubrirlos, arrancarlos y pararlos.

Los servidores se instalan aparte y escriben su propio mcp.json al arrancar (con el
puerto que hayan elegido), así que la forma de lanzarlos NO puede vivir en mcp.json.
Se busca por convención, en este orden:

  1. <carpeta>/kasaii-launch.json  {"command": [...], "env": {...}}   (opcional)
  2. <carpeta>/start-*.sh  (Linux/macOS)  ·  <carpeta>/start-*.bat  (Windows)
  3. <carpeta>/.venv/…/python  <carpeta>/src/server.py

Sin nada de eso el servidor se trata como externo: se usa si responde, pero no se toca.
"""
from __future__ import annotations

import json
import os
import socket
import subprocess
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional
from urllib.parse import urlparse

from .i18n import _
from .config import IS_WINDOWS, Paths
from .util import KasaiiError, Reporter, kill_pid, pid_alive

LAUNCH_FILE = "kasaii-launch.json"


@dataclass
class McpServer:
    key: str                     # nombre de la carpeta
    folder: Path
    name: str
    display_name: str
    url: str
    enabled: bool
    launcher: Optional[list[str]]
    env: dict = field(default_factory=dict)

    @property
    def host_port(self) -> Optional[tuple[str, int]]:
        u = urlparse(self.url)
        if not u.port:
            return None
        return (u.hostname or "127.0.0.1", u.port)


def _root(paths: Paths) -> Path:
    return paths.base / "MCP"


def _read_json(p: Path) -> dict:
    try:
        d = json.loads(p.read_text(encoding="utf-8-sig"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _launcher(folder: Path) -> tuple[Optional[list[str]], dict]:
    lf = folder / LAUNCH_FILE
    if lf.is_file():
        d = _read_json(lf)
        cmd = d.get("command_windows" if IS_WINDOWS else "command") or d.get("command")
        if isinstance(cmd, list) and cmd:
            return [str(c) for c in cmd], {str(k): str(v) for k, v in (d.get("env") or {}).items()}
    if IS_WINDOWS:
        bats = sorted(folder.glob("start-*.bat"))
        if bats:
            return ["cmd", "/c", str(bats[0])], {}
        py = folder / ".venv" / "Scripts" / "python.exe"
    else:
        shs = sorted(folder.glob("start-*.sh"))
        if shs:
            return ["/bin/sh", str(shs[0])], {}
        py = folder / ".venv" / "bin" / "python"
    if py.is_file() and (folder / "src" / "server.py").is_file():
        return [str(py), "-X", "utf8", str(folder / "src" / "server.py")], {}
    return None, {}


def _loc(value) -> str:
    from . import i18n
    return i18n.localized(value)


def discover(paths: Paths) -> list[McpServer]:
    out: list[McpServer] = []
    root = _root(paths)
    if not root.is_dir():
        return out
    for folder in sorted(p for p in root.iterdir() if p.is_dir() and not p.name.startswith(".")):
        cfg = _read_json(folder / "mcp.json")
        launcher, env = _launcher(folder)
        if not cfg and not launcher:
            continue
        url = cfg.get("url") or ""
        if not url and cfg.get("port"):
            url = f"http://{cfg.get('host') or '127.0.0.1'}:{cfg['port']}{cfg.get('path') or '/mcp'}"
        out.append(McpServer(key=folder.name, folder=folder, name=cfg.get("name") or folder.name,
                             display_name=_loc(cfg.get("display_name")) or cfg.get("name") or folder.name,
                             url=url, enabled=cfg.get("enabled") is not False, launcher=launcher, env=env))
    return out


def get(paths: Paths, key: str) -> McpServer:
    for s in discover(paths):
        if s.key == key:
            return s
    raise KasaiiError(_('No hay ningún servidor MCP en {v}', v=_root(paths) / key))


def is_up(srv: McpServer, timeout: float = 0.5) -> bool:
    hp = srv.host_port
    if not hp:
        return False
    try:
        with socket.create_connection(hp, timeout=timeout):
            return True
    except OSError:
        return False


def _pidfile(paths: Paths, key: str) -> Path:
    return paths.run / f"mcp-{key}.pid"


def _log(paths: Paths, key: str) -> Path:
    return paths.logs / f"mcp-{key}.log"


def our_pid(paths: Paths, key: str) -> Optional[int]:
    """PID del servidor si lo arrancó KASAII y sigue vivo."""
    try:
        pid = int(_pidfile(paths, key).read_text().strip())
    except (OSError, ValueError):
        return None
    return pid if pid_alive(pid) else None


def status(paths: Paths) -> list[dict]:
    rows = []
    for s in discover(paths):
        pid = our_pid(paths, s.key)
        up = is_up(s)
        setup = bool(_read_json(s.folder / "mcp.json").get("setup_url"))
        rows.append({"key": s.key, "name": s.name, "display_name": s.display_name, "url": s.url, "setup": setup,
                     "enabled": s.enabled, "managed": s.launcher is not None, "up": up, "pid": pid,
                     "owner": "kasaii" if pid else ("externo" if up else None),
                     "log": str(_log(paths, s.key))})
    return rows


def start(paths: Paths, key: str, rep: Reporter, wait: float = 25.0) -> None:
    srv = get(paths, key)
    if is_up(srv):
        rep.log(_('MCP {display_name}: ya responde en {url}', display_name=srv.display_name, url=srv.url))
        return
    if not srv.launcher:
        raise KasaiiError(_('MCP {display_name}: no sé cómo arrancarlo (no hay start-*.{v} ni {launch_file} en {folder}).', display_name=srv.display_name, v='bat' if IS_WINDOWS else 'sh', launch_file=LAUNCH_FILE, folder=srv.folder))
    paths.ensure()
    before = (srv.folder / "mcp.json").stat().st_mtime if (srv.folder / "mcp.json").exists() else 0
    log = open(_log(paths, key), "ab")
    from . import i18n
    # KASAII_LANG: idioma de KASAII (es|en|fr|it); el servidor lo usa en sus mensajes y su interfaz
    from . import engine
    from .config import load_config
    from . import webui
    # KASAII_WEBUI_URL: dirección de la WebUI (API local de chat). Si la WebUI se reinicia en otro puerto mientras el
    # servidor sigue vivo, la actual está en IA_DIR/run/webui.json.
    env = {**os.environ, "PYTHONUNBUFFERED": "1", "IA_DIR": str(paths.base), **i18n.env_for_mcp(),
           **engine.env_for_mcp(paths, load_config(paths)), "KASAII_WEBUI_URL": webui.url(paths), **srv.env}
    kw: dict = {"creationflags": 0x08000000 | 0x00000200} if IS_WINDOWS else {"start_new_session": True}
    p = subprocess.Popen(srv.launcher, cwd=str(srv.folder), env=env, stdin=subprocess.DEVNULL,
                         stdout=log, stderr=subprocess.STDOUT, close_fds=True, **kw)
    log.close()
    _pidfile(paths, key).write_text(str(p.pid))
    rep.log(_('MCP {display_name}: arrancando (PID {pid})…', display_name=srv.display_name, pid=p.pid))
    t0 = time.monotonic()
    while time.monotonic() - t0 < wait:
        time.sleep(0.4)
        if p.poll() is not None:
            _pidfile(paths, key).unlink(missing_ok=True)
            tail = _tail(_log(paths, key))
            raise KasaiiError(_('MCP {display_name} se cerró al arrancar. Registro:\n{tail}', display_name=srv.display_name, tail=tail))
        cfg = srv.folder / "mcp.json"
        if cfg.exists() and cfg.stat().st_mtime >= before:  # el servidor reescribe mcp.json con su puerto
            cur = get(paths, key)
            if is_up(cur):
                # un servidor puede abrir el puerto y caerse justo después: comprobar que sigue vivo
                time.sleep(1.5)
                if p.poll() is not None:
                    _pidfile(paths, key).unlink(missing_ok=True)
                    tail = _tail(_log(paths, key))
                    raise KasaiiError(_('MCP {display_name} se cerró al arrancar. Registro:\n{tail}', display_name=srv.display_name, tail=tail))
                rep.log(_('✅ MCP {display_name} en {url}', display_name=cur.display_name, url=cur.url))
                return
    rep.warn(_('MCP {display_name}: sigue arrancando tras {wait} s (registro: {log})', display_name=srv.display_name, wait=format(wait, '.0f'), log=_log(paths, key)))


def stop(paths: Paths, key: str, rep: Reporter) -> bool:
    pid = our_pid(paths, key)
    _pidfile(paths, key).unlink(missing_ok=True)
    if not pid:
        return False
    rep.log(_('Deteniendo MCP {key} (PID {pid})', key=key, pid=pid))
    kill_pid(pid, tree=True)
    return True


def start_all(paths: Paths, rep: Reporter) -> list[str]:
    """Arranca todos los MCP activados que no respondan. Devuelve los errores (no interrumpe)."""
    errors = []
    for s in discover(paths):
        if not s.enabled or not s.launcher or is_up(s):
            continue
        try:
            start(paths, s.key, rep)
        except KasaiiError as e:
            rep.warn(str(e).splitlines()[0])
            errors.append(s.key)
    return errors


def stop_all(paths: Paths, rep: Reporter) -> None:
    for s in discover(paths):
        stop(paths, s.key, rep)


def _tail(p: Path, n: int = 15) -> str:
    try:
        return "\n".join(p.read_text(encoding="utf-8", errors="replace").splitlines()[-n:])
    except OSError:
        return _("(sin registro)")
