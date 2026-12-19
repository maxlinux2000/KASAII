"""Instalación completa y desinstalación."""
from __future__ import annotations

import shutil
from pathlib import Path
from typing import Optional

from .i18n import _
from . import engine, legacy, mcpctl, models, server, service, shortcuts, webui
from .config import Paths, settings
from .util import KasaiiError, Reporter


def disk_free_gib(path: Path) -> float:
    p = path
    while not p.exists():
        p = p.parent
    return shutil.disk_usage(p).free / 2**30


def full_install(paths: Paths, cfg: dict, rep: Reporter, method: Optional[str] = None,
                 download_model: bool = True, update_engine: bool = False,
                 gui: bool = False, with_webui: bool = True, with_shortcuts: bool = True) -> None:
    paths.ensure()
    paths.marker.touch()
    free = disk_free_gib(paths.base)
    if free < 8:
        rep.warn(_('Hay ~{free} GiB libres en {base} y se necesitan ~8 GiB.', free=format(free, '.0f'), base=paths.base))

    if service.legacy_service_present():
        rep.warn(_("Hay un servicio de la versión anterior (maple-server.service, de sistema)."))
        if rep.confirm(_("Existe el servicio antiguo 'maple-server' (versión bash). "
                       "¿Quitarlo para que no choque con el nuevo?"), default=True):
            server.stop(paths, cfg, rep)
            service.remove_legacy_service(rep, gui)

    service.install_app_copy(paths, rep)
    cleanup_background_services(paths, rep)

    info = engine.engine_info(paths, cfg)
    if info["installed"] and not update_engine:
        rep.log(_('Motor ya instalado ({get} {get2}): {parent}', get=info.get('method'), get2=info.get('version'), parent=info['server'].parent))
    else:
        rep.step(_("Instalando el motor llama.cpp"))
        engine.install_engine(paths, cfg, rep, method=method, gui=gui)

    if with_webui:  # antes que el modelo: es rápido y no depende de la descarga
        webui.install(paths, rep)

    if download_model:
        ref = models.active_ref(cfg, paths, settings(cfg))
        models.ensure_model(ref, paths, rep)

    if with_shortcuts:
        try:
            shortcuts.install(paths, rep)
        except KasaiiError as e:
            rep.warn(_('No se pudieron crear los iconos: {e}', e=e))


def cleanup_background_services(paths: Paths, rep: Reporter) -> None:
    """Los servicios de versiones anteriores de este programa se quitan; los de otros (MCP) se preguntan."""
    found = legacy.find(paths)
    for s in [s for s in found if s.own]:
        legacy.disable(paths, s, rep)
    others = [s for s in found if not s.own]
    if others and rep.confirm(
            _("Hay servicios en segundo plano que lanzan programas de") + " " + str(paths.base) + ":\n  "
            + "\n  ".join(f"{s.name} ({s.kind})" for s in others)
            + "\n" + _("KASAII ya los arranca al abrirse y los para al apagarse. ¿Desactivarlos? (reversible)"), True):
        for s in others:
            legacy.disable(paths, s, rep)


def start_all(paths: Paths, cfg: dict, rep: Reporter) -> None:
    """Motor + WebUI (si está instalada)."""
    error = None
    if server.status(paths, cfg)["running"]:
        rep.log(_("El motor ya está en marcha."))
    else:
        try:
            server.start(paths, cfg, rep)
        except KasaiiError as e:  # la WebUI arranca igualmente (puede apuntar a otro servidor)
            error = e
    if webui.installed(paths):
        webui.start(paths, rep)
    if error:
        raise error


def stop_all(paths: Paths, cfg: dict, rep: Reporter) -> bool:
    a = webui.stop(paths, rep)
    b = server.stop(paths, cfg, rep)
    mcpctl.stop_all(paths, rep)
    return a or b


def uninstall(paths: Paths, cfg: dict, rep: Reporter, purge: bool = False, gui: bool = False,
              delete_chats: Optional[bool] = None) -> None:
    webui.uninstall(paths, rep, purge=False)          # parar la WebUI
    server.stop(paths, cfg, rep)
    mcpctl.stop_all(paths, rep)
    shortcuts.remove(rep)
    legacy.disable_all(paths, rep, only_own=True)
    if service.legacy_service_present() and rep.confirm(_("¿Quitar también el servicio antiguo maple-server?"), True):
        service.remove_legacy_service(rep, gui)
    if not purge:
        rep.log(_("✅ KASAII parado y sin iconos. Los datos siguen en") + " " + str(paths.base))
        return

    base = paths.base.resolve()
    if base in (Path("/"), Path.home().resolve()) or len(base.parts) < 2:
        raise KasaiiError(_('IA_DIR no es seguro para borrar: {base}', base=base))
    if not (paths.marker.exists() or (paths.base / ".installed-by-maple-ai").exists() or paths.src.exists() or paths.engine.exists() or paths.webui.exists()):
        raise KasaiiError(_('{base} no parece una instalación de KASAII; no lo borro.', base=base))

    targets = [paths.engine, paths.src, paths.app, paths.logs, paths.run, paths.downloads,
               paths.models / cfg["models"]["maple"].get("dir", "maple"),
               paths.engine_commit, paths.marker, paths.config,
               paths.base / ".installed-by-maple-ai", paths.base / "maple_config.json"]
    for mid, c in cfg.get("custom_models", {}).items():
        if not c.get("path"):
            targets.append(paths.models / c.get("dir", mid))
    targets = [t for t in targets if t.exists()]
    has_webui = paths.webui.is_dir()
    if not targets and not has_webui:
        rep.log(_("No hay nada de KASAII que borrar."))
        return
    if has_webui and delete_chats is None and (paths.webui / "chats").is_dir():
        delete_chats = rep.confirm(_('¿Borrar también tus conversaciones de la WebUI ({v})?', v=paths.webui / 'chats'),
                                   default=False)
    shown = targets + ([paths.webui] if has_webui else [])
    rep.log(_("Se borrará:") + "\n" + "\n".join(f"  {t}" for t in shown)
            + ("" if not has_webui or delete_chats else "\n  " + _("(de la WebUI se conservan chats/, style.css y webui.env)")))
    if not rep.confirm(_('¿Borrar permanentemente? El resto de {base} no se toca.', base=base), default=False):
        rep.log(_("Cancelado (solo se quitaron los servicios)."))
        return
    for t in targets:
        if t.is_dir():
            shutil.rmtree(t, ignore_errors=True)
        else:
            t.unlink(missing_ok=True)
    if has_webui:
        webui.uninstall(paths, rep, purge=True, delete_chats=bool(delete_chats))
    try:
        paths.models.rmdir()
    except OSError:
        pass
    rep.log(_("✅ Datos de KASAII eliminados."))
