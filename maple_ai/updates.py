"""Aviso y aplicación de versiones nuevas de KASAII (releases de su repositorio en GitHub).

- check(): como mucho una consulta al día (o al pulsar «Comprobar»); el resultado se guarda.
- apply(): descarga la release, instala su programa (IA_DIR/app) y su WebUI (IA_DIR/webui)
  y reinicia la WebUI. Motor y servidores MCP siguen en marcha: la WebUI nueva los adopta.
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import time
from pathlib import Path

from .i18n import _
from . import download, engine, service, versioning, webui
from .config import IS_WINDOWS, Paths, running_from_appimage
from .util import MapleError, Reporter

DAY = 24 * 3600


def _cache(paths: Paths) -> Path:
    return paths.run / "update.json"


def _api(repo: str) -> str:
    return f"https://api.github.com/repos/{repo}/releases/latest"


def check(paths: Paths, cfg: dict, force: bool = False, network: bool = True) -> dict:
    repo = versioning.github_repo(cfg)
    cur = versioning.current()
    if not repo:
        return {"configured": False, "current": cur, "available": False}
    cached: dict = {}
    try:
        cached = json.loads(_cache(paths).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        pass
    stale = cached.get("repo") != repo or time.time() - cached.get("checked_at", 0) > DAY
    if network and (force or stale) and (cfg.get("kasaii") or {}).get("check_updates", True) is not False:
        try:
            rel = download.fetch_json(_api(repo), timeout=15)
            assets = [a for a in rel.get("assets", []) if re.search(r"kasaii.*\.zip$", a.get("name", ""), re.I)]
            cached = {"repo": repo, "checked_at": time.time(), "latest": rel.get("tag_name"),
                      "name": rel.get("name") or rel.get("tag_name"), "url": rel.get("html_url"),
                      "notes": (rel.get("body") or "")[:4000], "published": rel.get("published_at"),
                      "zip": assets[0]["browser_download_url"] if assets else rel.get("zipball_url"),
                      "error": None}
        except MapleError as e:
            msg = str(e)
            if "404" in msg:   # repositorio sin releases todavía
                cached = {"repo": repo, "checked_at": time.time(), "latest": None, "error": None}
            else:
                cached = {**cached, "repo": repo, "checked_at": time.time(), "error": msg}
        paths.run.mkdir(parents=True, exist_ok=True)
        _cache(paths).write_text(json.dumps(cached, ensure_ascii=False), encoding="utf-8")
    latest = cached.get("latest")
    return {"configured": True, "repo": repo, "current": cur, "latest": latest,
            "available": bool(latest) and versioning.newer(latest, cur),
            "name": cached.get("name"), "url": cached.get("url"), "notes": cached.get("notes") or "",
            "published": cached.get("published"), "checked_at": cached.get("checked_at"),
            "error": cached.get("error"), "appimage": bool(running_from_appimage())}


def _find_root(base: Path) -> Path:
    for init in base.rglob("maple_ai/__init__.py"):
        root = init.parent.parent
        if (root / "webui" / "app.py").is_file():
            return root
    raise MapleError(_("La release descargada no contiene maple_ai/ y webui/app.py."))


def apply(paths: Paths, cfg: dict, rep: Reporter) -> str:
    info = check(paths, cfg, force=True)
    if not info.get("configured"):
        raise MapleError(_("No está configurado el repositorio de KASAII en GitHub."))
    if not info["available"]:
        raise MapleError(_('Ya tienes la última versión ({current}).', current=info['current']))
    if info.get("appimage"):
        raise MapleError(_('Este KASAII es un AppImage: descarga la versión {latest} desde {url}.', latest=info['latest'], url=info['url']))
    cached = json.loads(_cache(paths).read_text(encoding="utf-8"))
    url = cached.get("zip")
    if not url:
        raise MapleError(_("La release no tiene paquete descargable."))
    tag = info["latest"]
    rep.step(_('Descargando KASAII {tag}', tag=tag))
    work = paths.downloads / f"kasaii-{tag}"
    shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True)
    zpath = work.with_suffix(".zip")
    download.download(url, zpath, rep, label=f"kasaii-{tag}.zip")
    engine._extract(zpath, work)
    root = _find_root(work)
    got = versioning.of_package(root / "maple_ai")
    if versioning.newer(versioning.current(), got):
        raise MapleError(_('La release {tag} contiene KASAII {got}, más viejo que el instalado.', tag=tag, got=got))
    rep.step(_('Instalando KASAII {got}', got=got))
    service.install_app_copy(paths, rep, source=root / "maple_ai", force=True)
    webui.install(paths, rep, src=root / "webui", force=True)
    zpath.unlink(missing_ok=True)
    shutil.rmtree(work, ignore_errors=True)
    rep.log(_('✅ KASAII {got} instalado. La WebUI se reinicia en unos segundos; la página se recargará sola.', got=got))
    restart_webui_soon(paths)
    return got


def restart_webui_soon(paths: Paths, delay: float = 2.0) -> None:
    """Un proceso aparte (que sobrevive a esta WebUI) la para y la vuelve a arrancar con el código nuevo."""
    cmd = service.launch_command(paths, "webui", "restart", "--delay", str(delay))
    kw: dict = {"creationflags": 0x08000000 | 0x00000200} if IS_WINDOWS else {"start_new_session": True}
    subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                     close_fds=True, **kw)

