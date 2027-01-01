"""Catálogo de servidores MCP instalables desde KASAII («como plugins»).

El catálogo es un catalog.json en el repositorio de KASAII (rama main). KASAII lo descarga,
guarda una copia en IA_DIR/run/ y, sin conexión, usa la copia o el que trae incluido.
Así un servidor nuevo aparece en todos los KASAII instalados sin actualizar el programa.

Cada entrada:
  {
    "id": "office", "name": "Office", "icon": "📄", "description": "…",
    "repo": "https://github.com/usuario/mcp-office", "ref": "v1.4.0",
    "folder": "office",                       # → IA_DIR/MCP/office
    "min_kasaii": "2.5.0",                    # opcional
    "install": {"default": ["{python}", "install.py", "--home", "{target}", "--no-service", "-y"],
                "windows": [...]},            # opcional por sistema: linux | macos | windows | posix
    "uninstall": {...},                       # opcional; si no, la carpeta va a MCP/.papelera/
    "zip": "https://…/fuente.zip",            # opcional: si el código no está en GitHub
    "system_deps": "LibreOffice (opcional)", "homepage": "…", "size": "40 MB"
  }
Marcadores en la orden: {python} {target} {ia_dir} {src} {folder}
"""
from __future__ import annotations

import json
import shutil
import sys
import time
from pathlib import Path
from typing import Optional

from .i18n import _
from . import download, engine, i18n, mcpctl, versioning
from .config import IS_LINUX, IS_MAC, IS_WINDOWS, PKG_DIR, Paths, load_config
from .util import KasaiiError, Reporter, check_run

SCHEMA = 1
BUNDLED = PKG_DIR / "catalog.json"
MARKER = ".kasaii-installed.json"
MAX_AGE = 6 * 3600


def catalog_url(cfg: dict) -> Optional[str]:
    import os
    url = os.environ.get("KASAII_CATALOG_URL") or (cfg.get("kasaii") or {}).get("catalog_url")
    if url:
        return url
    repo = versioning.github_repo(cfg)
    return f"https://raw.githubusercontent.com/{repo}/main/catalog.json" if repo else None


def _cache(paths: Paths) -> Path:
    return paths.run / "catalog.json"


def _seen_file(paths: Paths) -> Path:
    return paths.run / "catalog-seen.json"


def _valid(d) -> bool:
    return isinstance(d, dict) and isinstance(d.get("servers"), list) and int(d.get("schema", 1)) <= SCHEMA


def load(paths: Paths, cfg: dict, refresh: bool = False) -> dict:
    """Catálogo con su procedencia. Solo va a la red con refresh=True (o si no hay copia)."""
    url = catalog_url(cfg)
    cached = None
    try:
        cached = json.loads(_cache(paths).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        pass
    error = None
    if url and (refresh or cached is None):
        try:
            data = download.fetch_json(url, timeout=20)
            if not _valid(data):
                raise KasaiiError(_("el catálogo no tiene el formato esperado"))
            paths.run.mkdir(parents=True, exist_ok=True)
            cached = {"fetched_at": time.time(), "url": url, "data": data}
            _cache(paths).write_text(json.dumps(cached, ensure_ascii=False), encoding="utf-8")
        except KasaiiError as e:
            error = str(e)
    try:
        bundled = json.loads(BUNDLED.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        bundled = {"servers": []}
    if cached and _valid(cached.get("data")):
        data = cached["data"]
        # un catálogo remoto sin sección «models» (anterior a 2.7) no oculta los modelos incluidos
        mods = data["models"] if isinstance(data.get("models"), list) else bundled.get("models", [])
        return {"servers": data["servers"], "models": mods, "source": "remoto", "url": cached.get("url"),
                "fetched_at": cached.get("fetched_at"), "updated": data.get("updated"),
                "error": error, "configured": bool(url)}
    return {"servers": bundled.get("servers", []), "models": bundled.get("models", []), "source": "incluido",
            "url": url, "fetched_at": None, "updated": bundled.get("updated"), "error": error, "configured": bool(url)}


def is_stale(paths: Paths) -> bool:
    try:
        return time.time() - json.loads(_cache(paths).read_text(encoding="utf-8")).get("fetched_at", 0) > MAX_AGE
    except (OSError, ValueError):
        return True


def _entry(cat: dict, sid: str) -> dict:
    for e in cat["servers"]:
        if e.get("id") == sid:
            return e
    raise KasaiiError(_('El catálogo no tiene ningún servidor «{sid}».', sid=sid))


def _target(paths: Paths, e: dict) -> Path:
    folder = str(e.get("folder") or e.get("id"))
    if not folder.replace("-", "").replace("_", "").isalnum():
        raise KasaiiError(_('Carpeta no válida en el catálogo: {folder}', folder=folder))
    return paths.base / "MCP" / folder


def installed_info(paths: Paths, e: dict) -> Optional[dict]:
    t = _target(paths, e)
    try:
        return json.loads((t / MARKER).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"ref": None} if t.is_dir() else None   # instalado a mano, versión desconocida


def status(paths: Paths, cfg: dict, cat: Optional[dict] = None) -> dict:
    cat = cat or load(paths, cfg)
    try:
        seen = set(json.loads(_seen_file(paths).read_text(encoding="utf-8")))
    except (OSError, ValueError):
        seen = set()
    mcp = {m["key"]: m for m in mcpctl.status(paths)}
    rows = []
    for e in cat["servers"]:
        if not isinstance(e, dict) or not e.get("id"):
            continue
        try:
            folder = _target(paths, e).name
        except KasaiiError:
            continue
        inst = installed_info(paths, e)
        m = mcp.get(folder) or {}
        rows.append({
            "id": e["id"], "name": i18n.localized(e.get("name")) or e["id"], "icon": e.get("icon") or "🧩",
            "description": i18n.localized(e.get("description")), "ref": e.get("ref"), "repo": e.get("repo"),
            "homepage": e.get("homepage") or e.get("repo"), "system_deps": i18n.localized(e.get("system_deps")),
            "size": i18n.localized(e.get("size")), "folder": folder, "min_kasaii": e.get("min_kasaii"),
            "compatible": not versioning.newer(e.get("min_kasaii"), versioning.current()),
            "installed": inst is not None, "installed_ref": (inst or {}).get("ref"),
            "update": bool(inst and inst.get("ref") and e.get("ref") and inst["ref"] != e["ref"]),
            "new": e["id"] not in seen and inst is None,
            "up": bool(m.get("up")), "setup": bool(m.get("setup")),
        })
    return {"rows": rows, "source": cat["source"], "fetched_at": cat["fetched_at"], "updated": cat.get("updated"),
            "error": cat.get("error"), "configured": cat["configured"]}


def mark_seen(paths: Paths, cfg: dict) -> None:
    ids = [e.get("id") for e in load(paths, cfg)["servers"] if isinstance(e, dict)]
    paths.run.mkdir(parents=True, exist_ok=True)
    _seen_file(paths).write_text(json.dumps(ids), encoding="utf-8")


def _command(e: dict, key: str, subst: dict) -> Optional[list[str]]:
    spec = e.get(key)
    if isinstance(spec, list):
        cmd = spec
    elif isinstance(spec, dict):
        osk = "windows" if IS_WINDOWS else "macos" if IS_MAC else "linux" if IS_LINUX else "other"
        cmd = spec.get(osk) or (spec.get("posix") if not IS_WINDOWS else None) or spec.get("default")
    else:
        cmd = None
    if not cmd:
        return None
    out = []
    for c in cmd:
        c = str(c)
        for k, v in subst.items():
            c = c.replace("{" + k + "}", v)
        out.append(c)
    return out


def _source_zip(e: dict) -> str:
    if e.get("zip"):
        return e["zip"]
    gh = versioning.parse_github(e.get("repo") or "")
    if not gh:
        raise KasaiiError(_('{get}: el repositorio no es de GitHub y no hay «zip» en el catálogo.', get=e.get('name')))
    if not e.get("ref"):
        raise KasaiiError(_('{get}: el catálogo no fija la versión («ref»).', get=e.get('name')))
    return f"https://api.github.com/repos/{gh[0]}/{gh[1]}/zipball/{e['ref']}"


def install(paths: Paths, cfg: dict, sid: str, rep: Reporter, optional: Optional[set] = None) -> None:
    """Instala o actualiza un servidor del catálogo con su propio instalador.
    optional: ids de las descargas opcionales («optional» en su kasaii.json) que el usuario ha marcado."""
    cat = load(paths, cfg)
    e = _entry(cat, sid)
    name = i18n.localized(e.get("name")) or sid
    if versioning.newer(e.get("min_kasaii"), versioning.current()):
        raise KasaiiError(_('{name} necesita KASAII {min_kasaii} o superior (tienes {current}). Actualiza KASAII primero.', name=name, min_kasaii=e['min_kasaii'], current=versioning.current()))
    target = _target(paths, e)
    folder = target.name
    rep.step(_('{name} {v}: descargando el código', name=name, v=e.get('ref') or ''))
    src_url = _source_zip(e)
    rep.log(_('Origen: {v}', v=e.get('repo') or src_url))
    work = paths.downloads / "mcp" / f"{folder}-{e.get('ref') or 'x'}"
    shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True)
    zpath = work.with_suffix(".zip")
    download.download(src_url, zpath, rep, label=f"{name}.zip")
    engine._extract(zpath, work)
    tops = [p for p in work.iterdir() if not p.name.startswith(".")]
    src = tops[0] if len(tops) == 1 and tops[0].is_dir() else work

    was_running = mcpctl.our_pid(paths, folder) is not None
    if was_running:
        mcpctl.stop(paths, folder, rep)

    subst = {"python": sys.executable, "target": str(target), "ia_dir": str(paths.base),
             "src": str(src), "folder": folder}
    cmd = _command(e, "install", subst)
    if not cmd:
        raise KasaiiError(_('{name}: el catálogo no dice cómo instalarlo en este sistema.', name=name))
    import os
    env = {**os.environ, "IA_DIR": str(paths.base), "KASAII": "1", "KASAII_TARGET": str(target),
           "KASAII_VERSION": versioning.current(), "PYTHONUNBUFFERED": "1", **i18n.env_for_mcp(),
           **engine.env_for_mcp(paths, cfg)}
    rep.step(_('{name}: ejecutando su instalador', name=name))
    target.parent.mkdir(parents=True, exist_ok=True)
    check_run(cmd, rep, cwd=src, env=env)

    launcher, _env = mcpctl._launcher(target)
    if not target.is_dir() or not launcher:
        raise KasaiiError(_('El instalador de {name} terminó, pero en {target} no hay lanzador (start-*.sh / start-*.bat / kasaii-launch.json). Revisa el registro.', name=name, target=target))
    man = None
    try:   # copia de su ficha de la tienda (requisitos, programas externos…), para no depender de la red
        man = json.loads((src / "kasaii.json").read_text(encoding="utf-8-sig"))
        if isinstance(man, dict):
            (target / ".kasaii-manifest.json").write_text(json.dumps(man, ensure_ascii=False, indent=1), encoding="utf-8")
    except (OSError, ValueError):
        man = None
    if isinstance(man, dict):      # descargas grandes que declara (modelos…): antes de arrancarlo, con barra
        from . import srvdownloads
        srvdownloads.fetch_all(paths, man, target, rep, optional=optional)
    (target / MARKER).write_text(json.dumps({"id": sid, "ref": e.get("ref"), "repo": e.get("repo"),
                                             "installed_at": time.strftime("%Y-%m-%d %H:%M"),
                                             "kasaii": versioning.current()}, indent=1), encoding="utf-8")
    shutil.rmtree(work, ignore_errors=True)
    zpath.unlink(missing_ok=True)
    rep.log(_('✅ {name} {v} instalado en {target}', name=name, v=e.get('ref') or '', target=target))

    from .session import cfg_session
    if was_running or cfg_session(load_config(paths))["start_mcp"]:
        try:
            mcpctl.start(paths, folder, rep)
        except KasaiiError as err:
            rep.warn(str(err).splitlines()[0])
    if (target / "mcp.json").exists():
        try:
            if json.loads((target / "mcp.json").read_text(encoding="utf-8-sig")).get("setup_url"):
                rep.log(_('⚙ {name} necesita configurarse: ábrelo en el panel izquierdo (pestaña «{name}»).', name=name))
        except (OSError, ValueError):
            pass


def uninstall(paths: Paths, cfg: dict, sid: str, rep: Reporter, delete_data: bool = False) -> None:
    cat = load(paths, cfg)
    e = _entry(cat, sid)
    target = _target(paths, e)
    if not target.exists():
        raise KasaiiError(_('{v} no está instalado.', v=e.get('name') or sid))
    if delete_data:   # aviso propio del servidor («uninstall_warning» en su kasaii.json): p. ej. claves o copias
        try:
            w = i18n.localized(json.loads((target / ".kasaii-manifest.json").read_text(encoding="utf-8")).get("uninstall_warning"))
            if w:
                rep.warn(str(w)[:600])
        except (OSError, ValueError, AttributeError):
            pass
    mcpctl.stop(paths, target.name, rep)
    import os
    cmd = _command(e, "uninstall", {"python": sys.executable, "target": str(target), "ia_dir": str(paths.base),
                                    "src": str(target), "folder": target.name})
    if cmd:
        rep.step(_("Ejecutando su desinstalador"))
        check_run(cmd, rep, cwd=target, env={**os.environ, "IA_DIR": str(paths.base), "KASAII": "1", **i18n.env_for_mcp(),
                                             **engine.env_for_mcp(paths, cfg)})
    if not target.exists():
        rep.log(_("✅ Desinstalado."))
        return
    if delete_data:
        shutil.rmtree(target)
        rep.log(_('✅ Desinstalado y borrado: {target}', target=target))
    else:
        trash = paths.base / "MCP" / ".papelera"
        trash.mkdir(parents=True, exist_ok=True)
        dest = trash / f"{target.name}-{time.strftime('%Y%m%d-%H%M%S')}"
        shutil.move(str(target), str(dest))
        rep.log(_('✅ Desinstalado. Sus datos se guardan en {dest} (bórralo cuando quieras).', dest=dest))
