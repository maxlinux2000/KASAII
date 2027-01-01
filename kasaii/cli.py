"""Línea de órdenes. Sin argumentos abre la interfaz gráfica (si hay pantalla)."""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Optional

from .i18n import _
from . import __version__, catalog, engine, gguf, installer, legacy, mcpctl, models, server, service, shortcuts, updates, webui
from .config import Paths, load_config, os_name, cpu_arch, save_config, settings
from .util import Cancelled, KasaiiError, Rate, Reporter, human_eta, human_size

# Windows: que los acentos y emojis no rompan la consola
for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(errors="replace")  # type: ignore[union-attr]
    except Exception:
        pass


class CliReporter(Reporter):
    def __init__(self, assume_yes: bool = False):
        super().__init__()
        self.assume_yes = assume_yes
        self._bar = False

    def _clear(self):
        if self._bar:
            sys.stderr.write("\r\033[K")
            self._bar = False

    def log(self, msg: str = "") -> None:
        self._clear()
        print(msg, flush=True)

    def progress(self, done, total, label=""):
        if not sys.stderr.isatty():
            return
        if not hasattr(self, "_rate"):
            self._rate = Rate()
        speed, eta = self._rate.update(done, total, label)
        extra = (f" {human_size(speed)}/s" if speed else "") + (f" {human_eta(eta)}" if eta is not None else "")
        if total:
            pct = done / total
            bar = "#" * int(pct * 30)
            txt = f"\r{label[:32]:32} [{bar:30}] {pct:6.1%} {human_size(done)}/{human_size(total)}{extra}\033[K"
        else:
            txt = f"\r{label[:32]:32} {human_size(done)}{extra}\033[K"
        sys.stderr.write(txt)
        sys.stderr.flush()
        self._bar = True

    def progress_done(self):
        if self._bar:
            sys.stderr.write("\n")
            self._bar = False

    def confirm(self, question, default=False):
        if self.assume_yes:
            return True
        if not sys.stdin or not sys.stdin.isatty():
            self.log(_('{question}  → {v} (sin terminal; usa -y para aceptar)', question=question, v='sí' if default else 'no'))
            return default
        self._clear()
        a = input(f"{question} [{'S/n' if default else 's/N'}] ").strip().lower()
        return default if not a else a[0] in "sy"


def _open_webui(paths: Paths, rep: Reporter, browser: bool = True) -> int:
    """Interfaz principal: deja la WebUI en marcha y la abre en el navegador."""
    import webbrowser
    paths.ensure()
    first = not paths.marker.exists()
    paths.marker.touch()
    if first:                                    # instalación nueva (o carpeta IA borrada): nada viejo en marcha
        service.stop_stale(paths, rep)
    if webui.health(paths):                      # ya abierto: solo el navegador…
        src = webui.source_dir()
        same = src is None or webui.older_than_installed(paths) \
            or webui.same_files(paths, src)
        if same:
            if browser:
                webbrowser.open(webui.url(paths))
            return 0
        rep.log(_("Hay una versión nueva de la WebUI: se reinicia."))   # …salvo que se haya actualizado
        webui.stop(paths, rep)
        service.stop_stale(paths, rep)           # y lo que dejó en marcha la versión anterior
    # una WebUI o un motor de versiones anteriores lanzados como servicio se quitan antes de seguir
    legacy.disable_all(paths, rep, only_own=True)
    if webui.source_dir() is not None or not webui.installed(paths):
        webui.install(paths, rep)
    cfg = load_config(paths)
    if (first or not cfg.get("shortcuts_offered")) and not shortcuts.installed():
        try:
            shortcuts.install(paths, rep)
        except KasaiiError as e:
            rep.warn(_('No se pudieron crear los iconos: {e}', e=e))
        cfg = load_config(paths)
        cfg["shortcuts_offered"] = True
        save_config(paths, cfg)
    elif shortcuts.installed() and cfg.get("shortcuts_cmd") != service.launch_command(paths, "open"):
        # el lanzador cambió (versión nueva, AppImage…): los iconos viejos ya no abrirían nada
        try:
            shortcuts.install(paths, rep, desktop=shortcuts.on_desktop())
        except KasaiiError as e:
            rep.warn(_('No se pudieron crear los iconos: {e}', e=e))
    webui.start(paths, rep)                      # la WebUI arranca el motor y los MCP
    if browser:
        webbrowser.open(webui.url(paths))
    rep.log(_('WebUI: {url}  (la gestión de modelos y motor está en el panel superior 🧠)', url=webui.url(paths)))
    return 0


def _print_status(paths: Paths, cfg: dict) -> None:
    s = settings(cfg)
    e = engine.engine_info(paths, cfg)
    st = server.status(paths, cfg)
    ref = models.active_ref(cfg, paths, s)
    rows: list[tuple[str, str]] = []
    row = lambda label, value: rows.append((label, value))  # noqa: E731
    row(_("Sistema"), f"{os_name()} {cpu_arch()}   IA_DIR: {paths.base}")
    row(_("Motor"), f"{e.get('method')} {e.get('version')}  ({e['server'].parent})" if e["installed"] else _("no instalado"))
    row(_("Modelo"), f"{ref.label}  [{ref.id}]  " + ("✅" if ref.present else "❌ " + _("falta descargar")))
    row("", str(ref.path))
    srv = {"ok": _("en marcha"), "loading": _("cargando el modelo..."), "error": _("responde con error")}.get(
        st["health"] or "", _("detenido"))
    if st["port_busy"]:
        srv = _("detenido (¡el puerto {port} lo usa otro programa!)", port=s.port)
    row(_("Servidor"), srv + (f"  PID {st['pid']}" if st["pid"] else ""))
    row("API", f"{s.api_url}    alias: {s.alias_override or ref.alias}")
    w = webui.status(paths)
    if w["installed"]:
        wst = _("en marcha") if w["health"] else (_("arrancando...") if w["pid"] else _("detenida"))
        row("WebUI", f"{wst}  {w['url']}" + (f"  PID {w['pid']}" if w["pid"] else ""))
    else:
        row("WebUI", _("no instalada  (kasaii webui install)"))
    width = max(len(r[0]) for r in rows) + 2
    for label, value in rows:
        print(((label + ":") if label else "").ljust(width) + value)
    for m in mcpctl.status(paths):
        est = (_("en marcha (KASAII)") if m["pid"] else _("en marcha (externo)")) if m["up"] else _("parado")
        print(f"MCP {m['key']:9} {est:20} {m['url']}" + ("" if m["managed"] else "  [" + _("sin lanzador") + "]"))
    bg = legacy.find(paths)
    if bg:
        print("⚠️  " + _("{n} servicio(s) en segundo plano apuntan a {base}:", n=len(bg), base=paths.base) + " "
              + ", ".join(s.name for s in bg) + "  →  kasaii services disable")
    print((_("Configuración") + ": ").ljust(width) + str(paths.config))
    if st["legacy_service"]:
        print(_("⚠️  Existe el servicio antiguo /etc/systemd/system/maple-server.service (versión bash)."))


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="kasaii", description=_("KASAII: tu IA en casa (motor llama.cpp, modelos ternarios, servidores MCP)."))
    p.add_argument("--version", action="version", version=f"kasaii {__version__}")
    p.add_argument("--ia-dir", help=_("carpeta base de datos (por defecto ~/IA o $IA_DIR)"))
    p.add_argument("-y", "--yes", action="store_true", help=_("no preguntar"))
    sub = p.add_subparsers(dest="cmd")

    op = sub.add_parser("open", aliases=["gui"], help=_("arrancar la WebUI y abrirla en el navegador (por defecto)"))
    op.add_argument("--no-browser", action="store_true", help=_("no abrir el navegador"))

    i = sub.add_parser("install", help=_("instalación completa: motor + Maple + WebUI (+ autoarranque)"))
    i.add_argument("--no-webui", action="store_true", help=_("no instalar la interfaz web de chat"))
    i.add_argument("--method", choices=["auto", "prebuilt", "source"], help=_("cómo obtener llama.cpp"))
    i.add_argument("--no-model", "--no-downloads", dest="no_model", action="store_true", help=_("no descargar el modelo"))
    i.add_argument("--no-shortcuts", action="store_true", help=_("no crear iconos en el escritorio y el menú"))
    # opciones de versiones anteriores (ya no hay servicios en segundo plano): se aceptan y no hacen nada
    i.add_argument("--autostart", "--no-autostart", "--no-services", dest="old_autostart", action="store_true",
                   help=argparse.SUPPRESS)
    i.add_argument("--update-engine", action="store_true", help=_("reinstalar/actualizar el motor aunque exista"))
    i.add_argument("--dry-run", action="store_true", help=_("solo mostrar el plan"))

    e = sub.add_parser("engine", help=_("motor llama.cpp"))
    e.add_argument("action", choices=["install", "update", "info"])
    e.add_argument("--method", choices=["auto", "prebuilt", "source"])

    m = sub.add_parser("model", help=_("modelos"))
    msub = m.add_subparsers(dest="action", required=True)
    msub.add_parser("list", help=_("listar modelos"))
    d = msub.add_parser("download", help=_("descargar un modelo del catálogo (por defecto el activo)"))
    d.add_argument("id", nargs="?", help=_("maple:tq2, maple:tq1, ... o un modelo propio"))
    a = msub.add_parser("add", help=_("añadir un modelo ternario por URL (o fichero .gguf local)"))
    a.add_argument("source", help=_("URL https://..., hf://org/repo/fichero.gguf o ruta local"))
    a.add_argument("--alias", help=_("nombre del modelo en la API"))
    a.add_argument("--id", help=_("identificador interno"))
    a.add_argument("--use", action="store_true", help=_("dejarlo como modelo activo"))
    a.add_argument("--allow-non-ternary", action="store_true")
    u = msub.add_parser("use", help=_("elegir el modelo activo"))
    u.add_argument("id")
    r = msub.add_parser("remove", help=_("quitar un modelo propio"))
    r.add_argument("id")
    r.add_argument("--keep-file", action="store_true")
    inf = msub.add_parser("info", help=_("analizar un GGUF (arquitectura, ¿es ternario?)"))
    inf.add_argument("id_or_path")

    sv = sub.add_parser("serve", help=_("arrancar el servidor (en segundo plano)"))
    sv.add_argument("--foreground", action="store_true", help=_("en primer plano (lo usan los servicios)"))
    sv.add_argument("--log", help=_("fichero de registro (modo primer plano)"))
    sv.add_argument("extra", nargs=argparse.REMAINDER, help=_("argumentos extra para llama-server (tras --)"))
    sub.add_parser("start", help=_("arrancar motor + WebUI"))
    sub.add_parser("stop", help=_("detener motor + WebUI"))
    sub.add_parser("restart", help=_("reiniciar motor + WebUI"))
    wb = sub.add_parser("webui", help=_("interfaz web de chat (IA_DIR/webui)"))
    wb.add_argument("action", choices=["install", "start", "stop", "restart", "status", "open", "run", "uninstall"])
    wb.add_argument("--purge", action="store_true", help=_("con uninstall: borrar app.py (y con --chats, conversaciones)"))
    wb.add_argument("--chats", action="store_true", help=_("con uninstall --purge: borrar también chats/ y ajustes"))
    wb.add_argument("--log", help=_("fichero de registro (modo run)"))
    wb.add_argument("--delay", type=float, default=0, help=argparse.SUPPRESS)
    wb.add_argument("--no-engine", action="store_true", help=_("con start: no cargar el modelo (se carga con la primera pregunta)"))
    ct = sub.add_parser("catalog", help=_("catálogo de servidores MCP instalables"))
    ct.add_argument("action", choices=["list", "refresh", "install", "uninstall"])
    ct.add_argument("id", nargs="?", help=_("servidor del catálogo"))
    ct.add_argument("--delete-data", action="store_true", help=_("con uninstall: borrar también sus datos"))
    up = sub.add_parser("update", help=_("comprobar o instalar una versión nueva de KASAII"))
    up.add_argument("--check", action="store_true", help=_("solo comprobar"))
    sub.add_parser("status", help=_("estado"))
    c = sub.add_parser("chat", help=_("chat en la terminal (llama-cli)"))
    c.add_argument("extra", nargs=argparse.REMAINDER)
    mc = sub.add_parser("mcp", help=_("servidores MCP de IA_DIR/MCP (se arrancan solos al abrir KASAII)"))
    mc.add_argument("action", choices=["list", "start", "stop"])
    mc.add_argument("name", nargs="?", help=_("carpeta del servidor (por defecto, todos)"))
    sv2 = sub.add_parser("services", help=_("servicios en segundo plano antiguos (systemd/launchd/tareas) que apuntan a IA_DIR"))
    sv2.add_argument("action", choices=["list", "disable"])
    sc = sub.add_parser("shortcuts", help=_("iconos de KASAII en el escritorio y el menú"))
    sc.add_argument("action", choices=["install", "remove"])
    sc.add_argument("--no-desktop", action="store_true", help=_("solo en el menú"))
    sub.add_parser("shutdown", help=_("apagar KASAII: motor, MCP y WebUI"))
    un = sub.add_parser("uninstall", help=_("quitar los servicios (y con --purge, motor, modelos y WebUI)"))
    un.add_argument("--purge", action="store_true")
    cf = sub.add_parser("config", help=_("ver la configuración"))
    cf.add_argument("action", choices=["path", "show", "edit"], nargs="?", default="show")
    return p


def main(argv: Optional[list[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    if args.ia_dir:
        os.environ["IA_DIR"] = os.path.abspath(os.path.expanduser(args.ia_dir))
    paths = Paths()
    cfg = load_config(paths)
    if not paths.config.exists() and paths.base.exists():
        save_config(paths, cfg)  # crea la copia editable (o migra la antigua)

    rep = CliReporter(assume_yes=args.yes)
    try:
        if args.cmd in (None, "open", "gui"):
            return _open_webui(paths, rep, browser=not getattr(args, "no_browser", False))
        return _dispatch(args, paths, cfg, rep)
    except Cancelled:
        rep.log(_("Cancelado."))
        return 130
    except KeyboardInterrupt:
        rep.progress_done()
        rep.log(_("\nInterrumpido (las descargas se reanudan al volver a ejecutar)."))
        return 130
    except KasaiiError as e:
        rep.progress_done()
        print(f"❌ {e}", file=sys.stderr)
        return 1


def _dispatch(args, paths: Paths, cfg: dict, rep: CliReporter) -> int:
    cmd = args.cmd
    if cmd == "install":
        s = settings(cfg)
        meth = engine.resolve_method(cfg, args.method)
        ref = models.active_ref(cfg, paths, s)
        plan = [
            (_("Carpeta base"), str(paths.base)),
            (_("Motor"), f"{meth} " + (_("(compilar llama.cpp)") if meth == "source" else _("(binarios oficiales)"))),
            (_("Modelo"), ref.label + ("" if not args.no_model else " " + _("(sin descargar)"))),
            ("API", s.api_url),
            ("WebUI", _("no") if args.no_webui else f"{webui.url(paths)}  ({paths.webui})"),
            (_("Iconos"), _("no") if args.no_shortcuts else _("escritorio y menú")),
            (_("Servicios"), _("ninguno (KASAII arranca y para motor y MCP él mismo)")),
        ]
        width = max(len(k) for k, _v in plan) + 3
        print("=" * 56)
        print(" " + _("KASAII — instalación ({os_name} {cpu_arch})", os_name=os_name(), cpu_arch=cpu_arch()))
        print("=" * 56)
        for k, v in plan:
            print(" " + (k + ":").ljust(width) + v)
        print("=" * 56)
        if args.dry_run:
            print(_("(--dry-run: no se ha hecho ningún cambio)"))
            return 0
        if not rep.confirm(_("¿Instalar KASAII?"), True):
            return 0
        installer.full_install(paths, cfg, rep, method=args.method, download_model=not args.no_model,
                               update_engine=args.update_engine, with_webui=not args.no_webui,
                               with_shortcuts=not args.no_shortcuts)
        rep.log(_("Ábrelo con el icono de KASAII, o:  kasaii open"))
        print()
        _print_status(paths, cfg)
        if not args.no_webui:
            print(_('\nChat en el navegador:  {url}', url=webui.url(paths)))
        print("Otros clientes (Page Assist, Open WebUI, Continue):  Base URL " + s.api_url + "   API key: cualquiera")
        return 0

    if cmd == "engine":
        if args.action == "info":
            e = engine.engine_info(paths, cfg)
            print(json.dumps({k: str(v) for k, v in e.items()}, indent=2, ensure_ascii=False))
            return 0
        engine.install_engine(paths, cfg, rep, method=args.method)
        return 0

    if cmd == "model":
        return _model_cmd(args, paths, cfg, rep)

    if cmd == "serve":
        extra = [x for x in getattr(args, "extra", []) or [] if x != "--"]
        if getattr(args, "foreground", False):
            return server.run_foreground(paths, cfg, extra, log=Path(args.log) if args.log else None)
        server.start(paths, cfg, rep, extra)
        return 0
    if cmd == "start":
        installer.start_all(paths, cfg, rep)
        return 0
    if cmd == "stop":
        rep.log(_("Detenido.") if installer.stop_all(paths, cfg, rep) else _("No había nada en marcha."))
        return 0
    if cmd == "restart":
        installer.stop_all(paths, cfg, rep)
        installer.start_all(paths, cfg, rep)
        return 0
    if cmd == "webui":
        return _webui_cmd(args, paths, rep)
    if cmd == "status":
        _print_status(paths, cfg)
        return 0
    if cmd == "chat":
        return server.run_chat(paths, cfg, [x for x in args.extra if x != "--"])
    if cmd == "mcp":
        if args.action == "list":
            for m in mcpctl.status(paths):
                print(json.dumps(m, ensure_ascii=False))
        elif args.name:
            (mcpctl.start if args.action == "start" else mcpctl.stop)(paths, args.name, rep)
        else:
            mcpctl.start_all(paths, rep) if args.action == "start" else mcpctl.stop_all(paths, rep)
        return 0
    if cmd == "services":
        found = legacy.find(paths)
        if not found:
            rep.log(_("No hay servicios en segundo plano que apunten a {base}", base=paths.base))
        for s in found:
            if args.action == "list":
                print(f"{s.kind:9} {s.name:32} {_('activo') if s.active else '':7} {s.path}")
            else:
                legacy.disable(paths, s, rep)
                if not s.own:
                    rep.log("   " + _("para volver a activarlo:") + " " + legacy.how_to_restore(s.as_dict()))
        return 0
    if cmd == "shortcuts":
        if args.action == "install":
            shortcuts.install(paths, rep, desktop=not args.no_desktop)
        else:
            shortcuts.remove(rep)
        return 0
    if cmd == "catalog":
        if args.action in ("list", "refresh"):
            st = catalog.status(paths, cfg, catalog.load(paths, cfg, refresh=args.action == "refresh"))
            print(_("Catálogo: {source}", source="GitHub" if st['source'] == "remoto" else _("incluido en KASAII")) + (" " + _("(actualizado {d})", d=st['updated']) if st.get("updated") else "")
                  + ("" if st["configured"] else "  — " + _("falta el repositorio de KASAII (kasaii.github_repo)"))
                  + (f"  ⚠ {st['error']}" if st.get("error") else ""))
            for r in st["rows"]:
                est = (_("instalado {v}", v=r['installed_ref'] or '') + (" " + _("→ {v} disponible", v=r['ref']) if r["update"] else "")) \
                    if r["installed"] else (_("nuevo") if r["new"] else _("no instalado"))
                print(f"  {r['icon']} {r['id']:14} {r['ref'] or '':10} {est}"
                      + ("" if r["compatible"] else "  [" + _("requiere KASAII {v}", v=r['min_kasaii']) + "]"))
            if not st["rows"]:
                print(_("  (vacío)"))
        elif not args.id:
            raise KasaiiError(_("Indica el servidor: kasaii catalog install <id>"))
        elif args.action == "install":
            catalog.install(paths, cfg, args.id, rep)
        else:
            catalog.uninstall(paths, cfg, args.id, rep, delete_data=args.delete_data)
        return 0
    if cmd == "update":
        info = updates.check(paths, cfg, force=True)
        if not info.get("configured"):
            raise KasaiiError(_("Falta el repositorio de KASAII en GitHub (ajuste kasaii.github_repo o KASAII_REPO)."))
        if info.get("error"):
            rep.warn(info["error"])
        if not info["available"]:
            rep.log(_('KASAII {current} es la última versión.', current=info['current']))
            return 0
        rep.log(_('Hay una versión nueva: {latest} (tienes {current}).  {v}', latest=info['latest'], current=info['current'], v=info.get('url') or ''))
        if not args.check and rep.confirm(_('¿Instalar KASAII {latest}?', latest=info['latest']), True):
            updates.apply(paths, cfg, rep)
        return 0
    if cmd == "shutdown":
        try:
            installer.stop_all(paths, cfg, rep)
        except KasaiiError as e:
            rep.warn(str(e).splitlines()[0])
        service.stop_stale(paths, rep)          # y lo que quedara suelto (sin PID, de otra versión…)
        rep.log(_("KASAII apagado."))
        return 0
    if cmd == "uninstall":
        installer.uninstall(paths, cfg, rep, purge=args.purge)
        return 0
    if cmd == "config":
        if args.action == "path":
            print(paths.config)
        elif args.action == "edit":
            if not paths.config.exists():
                save_config(paths, cfg)
            from .util import open_path
            open_path(paths.config)
        else:
            print(json.dumps(cfg, indent=2, ensure_ascii=False))
        return 0
    return 1


def _webui_cmd(args, paths: Paths, rep: CliReporter) -> int:
    act = args.action
    if act == "install":
        webui.install(paths, rep)
    elif act == "start":
        webui.start(paths, rep, no_engine=bool(getattr(args, "no_engine", False)))
    elif act == "stop":
        rep.log("WebUI detenida." if webui.stop(paths, rep) else _("La WebUI no estaba en marcha."))
    elif act == "restart":
        if args.delay:
            import time
            time.sleep(args.delay)
        webui.stop(paths, rep)
        webui.start(paths, rep)
    elif act == "status":
        w = webui.status(paths)
        print(json.dumps({k: str(v) for k, v in w.items()}, indent=2, ensure_ascii=False))
    elif act == "open":
        if not webui.health(paths):
            webui.start(paths, rep)
        import webbrowser
        webbrowser.open(webui.url(paths))
    elif act == "run":
        return webui.run_foreground(paths, log=Path(args.log) if args.log else None)
    elif act == "uninstall":
        webui.uninstall(paths, rep, purge=args.purge, delete_chats=args.chats)
    return 0


def _model_cmd(args, paths: Paths, cfg: dict, rep: CliReporter) -> int:
    act = args.action
    if act == "list":
        active = models.active_id(cfg)
        for r in models.list_models(cfg, paths):
            mark = "*" if r.id == active else " "
            state = "✅" if r.present else "··"
            print(f"{mark} {state} {r.id:24} {r.size_hint:>9}  {r.label}")
            if r.notes:
                print(f"         {r.notes}")
        print(_("\n* = activo   ✅ = descargado"))
        return 0
    if act == "download":
        ref = models.ref_by_id(cfg, paths, args.id) if args.id else models.active_ref(cfg, paths, settings(cfg))
        models.ensure_model(ref, paths, rep)
        return 0
    if act == "add":
        models.add_custom(cfg, paths, args.source, rep, alias=args.alias, model_id=args.id, activate=args.use,
                          require_ternary=not args.allow_non_ternary)
        if args.use:
            rep.log(_("Reinicia el servidor para usarlo:  kasaii restart"))
        return 0
    if act == "use":
        ref = models.set_active(cfg, paths, args.id)
        rep.log(_("Modelo activo: {label}", label=ref.label) + ("" if ref.present else "  " + _("(falta descargarlo: kasaii model download)")))
        rep.log(_("Reinicia el servidor para aplicarlo:  kasaii restart"))
        return 0
    if act == "remove":
        models.remove_custom(cfg, paths, args.id, delete=not args.keep_file)
        rep.log(_("Modelo '{id}' eliminado.", id=args.id))
        return 0
    if act == "info":
        p = Path(args.id_or_path).expanduser()
        if not p.is_file():
            p = models.ref_by_id(cfg, paths, args.id_or_path).path
        try:
            print(gguf.read_info(p).summary())
        except (gguf.GGUFError, OSError) as e:
            raise KasaiiError(f"{p}: {e}")
        return 0
    return 1


if __name__ == "__main__":
    sys.exit(main())
