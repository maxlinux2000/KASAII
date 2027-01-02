#!/usr/bin/env python3
"""KASAII WebUI — http://127.0.0.1:9999 — chat + MCP (con sus interfaces web incrustadas) + gestión de modelos."""
from __future__ import annotations

import sys

if sys.version_info < (3, 10):
    sys.exit("KASAII WebUI necesita Python 3.10 o superior (tienes %d.%d)." % sys.version_info[:2])

import html
import itertools
import base64
import contextlib
import datetime
import json
import os
import difflib
import re
import unicodedata
import socket
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

import lan   # noqa: E402 — webui/lan.py: el modelo en uso ofrecido en la red de casa

APP_DIR = Path(__file__).resolve().parent


def _read_env_file(path: Path) -> dict[str, str]:
    """CLAVE=valor por línea. utf-8-sig: tolera el BOM que añade el Bloc de notas de Windows."""
    out: dict[str, str] = {}
    if not path.is_file():
        return out
    for line in path.read_text(encoding="utf-8-sig", errors="replace").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        k = k.strip()
        v = v.strip().strip('"').strip("'")
        out[k] = v
    return out


def _load_webui_env() -> None:
    """webui.env (junto a app.py) da los ajustes en cualquier SO; las variables de entorno reales tienen prioridad."""
    for k, v in _read_env_file(APP_DIR / "webui.env").items():
        if k and v and k not in os.environ:
            os.environ[k] = v


_load_webui_env()

HOST = "127.0.0.1"
PORT = int(os.environ.get("WEBUI_PORT", "9999"))
IA_DIR = Path(os.environ.get("IA_DIR", Path.home() / "IA"))
MCP_ROOT = IA_DIR / "MCP"
_URL_FIXED = os.environ.get("KASAII_URL") or os.environ.get("MAPLE_URL") or None        # MAPLE_*: nombres antiguos
_MODEL_FIXED = os.environ.get("KASAII_MODEL") or os.environ.get("MAPLE_MODEL") or None
_kasaii_cfg_cache: tuple = (None, None)


def _kasaii_config() -> dict:
    """$IA_DIR/kasaii_config.json (lo escribe KASAII); se relee solo si cambia."""
    global _kasaii_cfg_cache
    path = IA_DIR / "kasaii_config.json"
    if not path.exists() and (IA_DIR / "maple_config.json").exists():
        path = IA_DIR / "maple_config.json"                 # hasta 2.7.0 se llamaba así
    try:
        mtime = path.stat().st_mtime
    except OSError:
        return {}
    if _kasaii_cfg_cache[0] != mtime:
        try:
            _kasaii_cfg_cache = (mtime, json.loads(path.read_text(encoding="utf-8-sig")))
        except (OSError, ValueError):
            return _kasaii_cfg_cache[1] or {}
    return _kasaii_cfg_cache[1] or {}


def engine_url() -> str:
    """URL de la API: KASAII_URL (entorno/webui.env) o el host/puerto del motor en kasaii_config.json."""
    if _URL_FIXED:
        return _URL_FIXED
    srv = _kasaii_config().get("server", {})
    host = srv.get("host") or "127.0.0.1"
    if host in ("0.0.0.0", "::"):
        host = "127.0.0.1"
    return f"http://{host}:{srv.get('port') or 10000}/v1"


def engine_model() -> str:
    """Nombre del modelo: KASAII_MODEL o el alias del modelo activo del motor (Maple u otro ternario)."""
    if _MODEL_FIXED:
        return _MODEL_FIXED
    cfg = _kasaii_config()
    active = cfg.get("active_model") or "maple"
    entry = (cfg.get("custom_models") or {}).get(active) or (cfg.get("models") or {}).get(active) or {}
    return entry.get("alias") or ("maple-preview" if active == "maple" else active)

_admin_mod = None
_admin_err = ""


def admin_api():
    """Módulo de gestión de KASAII (motor, modelos, ajustes) o None si no está instalado."""
    global _admin_mod, _admin_err
    if _admin_mod is not None:
        return _admin_mod
    os.environ.setdefault("IA_DIR", str(IA_DIR))
    cands = [os.environ.get("KASAII_HOME"), str(APP_DIR.parent), str(IA_DIR / "app"), os.environ.get("APPDIR")]
    for c in cands:
        if c and (Path(c) / "kasaii" / "webapi.py").is_file():
            if c not in sys.path:
                sys.path.insert(0, c)
            try:
                import importlib
                _admin_mod = importlib.import_module("kasaii.webapi")
                return _admin_mod
            except Exception as e:  # noqa: BLE001
                _admin_err = f"{type(e).__name__}: {e}"
                return None
    _admin_err = "No se encuentra KASAII (kasaii) junto a la WebUI ni en IA_DIR/app."
    return None


# --------------------------------------------------------------------------- idioma
# Español (el del código), inglés, francés, italiano y alemán. Ajuste «kasaii.language» de kasaii_config.json:
# "auto" = idioma del sistema, y si no es uno de los cinco (sueco, portugués…), inglés.
UI_LANGS = ("es", "en", "fr", "it", "de")
I18N_DIR = APP_DIR / "i18n"
_i18n_cache: dict = {}


def _norm_lang(code) -> str:
    c = str(code or "").strip().lower().replace("-", "_").split(".")[0].split("@")[0].split("_")[0]
    return c if c.isalpha() and len(c) in (2, 3) else ""


def _lang_file() -> Path:
    return DATA_DIR / "language.txt"     # solo si la WebUI funciona sin KASAII (sin kasaii_config.json)


def ui_lang_setting() -> str:
    env = (os.environ.get("KASAII_LANGUAGE") or "").lower()
    if env in UI_LANGS:
        return env
    cfg = _kasaii_config()
    v = str((cfg.get("kasaii") or {}).get("language") or "").lower() if cfg else ""
    if not cfg:
        try:
            v = _lang_file().read_text(encoding="utf-8").strip().lower()
        except OSError:
            v = ""
    return v if v in UI_LANGS else "auto"


def system_lang() -> str:
    mod = admin_api()
    if mod is not None:
        try:
            return mod.i18n.system_language() or ""
        except Exception:  # noqa: BLE001
            pass
    for var in ("LANGUAGE", "LC_ALL", "LC_MESSAGES", "LANG"):
        for part in (os.environ.get(var) or "").split(":"):
            if _norm_lang(part) and part.upper() not in ("C", "POSIX"):
                return _norm_lang(part)
    try:
        import locale
        return _norm_lang(locale.getlocale()[0])
    except Exception:  # noqa: BLE001
        return ""


def ui_lang() -> str:
    s = ui_lang_setting()
    if s != "auto":
        return s
    sl = system_lang()
    return sl if sl in UI_LANGS else "en"


def ui_dict(lang: str) -> dict:
    """Diccionario de la WebUI (webui/i18n/<idioma>.json); el español no lo necesita."""
    if lang == "es":
        return {}
    f = I18N_DIR / f"{lang}.json"
    try:
        mtime = f.stat().st_mtime
    except OSError:
        return {}
    hit = _i18n_cache.get(lang)
    if not hit or hit[0] != mtime:
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
            d = {k: v for k, v in d.items() if not k.startswith("_") and isinstance(v, str) and v}
        except (OSError, ValueError):
            d = {}
        hit = _i18n_cache[lang] = (mtime, d)
    return hit[1]


def _t(text: str, **kw) -> str:
    """Traduce un texto de la WebUI escrito en español (mensajes que genera el servidor)."""
    out = ui_dict(ui_lang()).get(text, text)
    if kw:
        try:
            out = out.format(**kw)
        except (KeyError, IndexError, ValueError):
            out = text.format(**kw)
    return out


def lang_info() -> dict:
    s = ui_lang_setting()
    return {"setting": s, "effective": ui_lang(), "system": system_lang(),
            "choices": [{"code": "es", "name": "Español", "flag": "🇪🇸"}, {"code": "en", "name": "English", "flag": "🇬🇧"},
                        {"code": "fr", "name": "Français", "flag": "🇫🇷"}, {"code": "it", "name": "Italiano", "flag": "🇮🇹"},
                        {"code": "de", "name": "Deutsch", "flag": "🇩🇪"}]}


def _loc(value) -> str:
    """Campo de mcp.json o del catálogo: «texto» o {"es": "…", "en": "…"}."""
    if isinstance(value, dict):
        for k in (ui_lang(), "en", "es"):
            if value.get(k):
                return str(value[k])
        return next((str(v) for v in value.values() if v), "")
    return "" if value is None else str(value)


def page_html() -> bytes:
    """La página con el idioma activo y SOLO su diccionario incrustado (sin peticiones extra ni parpadeo)."""
    lang = ui_lang()
    d = json.dumps(ui_dict(lang), ensure_ascii=False).replace("</", "<\\/")
    return HTML.replace('<html lang="es">', f'<html lang="{lang}">', 1).replace("/*I18N_DICT*/{}", d, 1).encode()


_NO_PROXY = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def _urlopen(req, timeout=None):
    """urlopen que NO usa el proxy del sistema para destinos locales (Windows y macOS lo leen del sistema)."""
    url = req.full_url if isinstance(req, urllib.request.Request) else str(req)
    host = (urlparse(url).hostname or "").lower()
    kw = {} if timeout is None else {"timeout": timeout}
    if host in ("localhost", "::1") or host.startswith("127.") or host.endswith(".localhost"):
        return _NO_PROXY.open(req, **kw)
    return urllib.request.urlopen(req, **kw)


def _setup_console() -> None:
    """Consola de Windows (cp1252/cp850) o pythonw.exe (sin stdout): evita que print() con tildes o «→» falle."""
    if sys.stdout is None or sys.stderr is None or os.environ.get("WEBUI_LOG"):
        path = Path(os.environ.get("WEBUI_LOG") or APP_DIR / "webui.log")
        try:
            if path.exists() and path.stat().st_size > 1_000_000:
                path.replace(path.with_suffix(".log.old"))
            log = open(path, "a", encoding="utf-8", buffering=1)
        except OSError:
            log = open(os.devnull, "w", encoding="utf-8")
        sys.stdout = sys.stderr = log
        return
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass


# Cambia en cada arranque de la WebUI (y si se actualiza app.py): las pestañas viejas lo detectan y se recargan
BOOT_ID = f"{int(time.time())}-{os.getpid()}-{int(Path(__file__).stat().st_mtime)}"


def mcp_apps(probe: bool = True) -> list[dict[str, Any]]:
    """Interfaces web propias de los servidores MCP («web_url» en su mcp.json), para incrustarlas.

    Así cada servidor (p. ej. el RAG) trae su propia interfaz y la WebUI no tiene que copiarla:
    lo que cambie en el servidor se ve aquí sin tocar app.py. El mapa no sale aquí porque tiene
    su propio panel junto al chat. Solo se aceptan direcciones de este equipo.
    """
    apps: list[dict[str, Any]] = []
    if not MCP_ROOT.is_dir():
        return apps
    maps_id = maps_config(False)["id"]
    for cfg_path in sorted(MCP_ROOT.glob("*/mcp.json")):
        try:
            data = json.loads(cfg_path.read_text(encoding="utf-8-sig"))
        except Exception:
            continue
        if not isinstance(data, dict) or data.get("enabled") is False:
            continue
        name = data.get("name") or cfg_path.parent.name
        setup = data.get("setup_url") or ""   # interfaz provisional de primera configuración
        # el mapa tiene su propio panel junto al chat; solo sale aquí mientras le falte la configuración inicial
        if (name == maps_id or cfg_path.parent.name == "maps") and not setup:
            continue
        url = setup or data.get("web_url") or data.get("webui_url") or ""
        if not url and cfg_path.parent.name == "rag":   # RAG antiguo: el puerto web solo está en config.env
            env = _read_env_file(cfg_path.parent / "config.env")
            if env.get("RAG_WEB_PORT"):
                url = f"http://127.0.0.1:{env['RAG_WEB_PORT']}/"
        if not url:
            continue
        u = urllib.parse.urlsplit(url)
        if u.scheme not in ("http", "https") or (u.hostname or "") not in ("127.0.0.1", "localhost", "::1"):
            continue
        up = False
        if probe:
            try:
                with socket.create_connection((u.hostname, u.port or 80), timeout=0.6):
                    up = True
            except OSError:
                up = False
        try:
            rev = int(cfg_path.stat().st_mtime)   # el servidor reescribe mcp.json al arrancar
        except OSError:
            rev = 0
        apps.append({"key": cfg_path.parent.name, "name": name, "rev": rev,
                     "display_name": _loc(data.get("display_name")) or name,
                     "description": _loc(data.get("description")),
                     "icon": data.get("icon") or "", "web_url": url, "up": up, "setup": bool(setup)})
    # primero lo que falta configurar, luego el RAG
    apps.sort(key=lambda a: (not a["setup"], a["key"] != "rag", a["display_name"].lower()))
    return apps


def discover_mcp_servers() -> list[dict[str, Any]]:
    servers: list[dict[str, Any]] = []
    if not MCP_ROOT.is_dir():
        return servers
    for path in sorted(MCP_ROOT.iterdir()):
        cfg_path = path / "mcp.json"
        if not cfg_path.is_file():
            continue
        try:
            data = json.loads(cfg_path.read_text(encoding="utf-8-sig"))
        except Exception:
            continue
        if data.get("enabled") is False:
            continue
        name = data.get("name") or path.name
        url = data.get("url") or ""
        if not url and data.get("port"):
            url = f"http://127.0.0.1:{data['port']}{data.get('path') or '/mcp'}"
        if not url:
            continue
        servers.append({
            "id": name, "name": name,
            "display_name": _loc(data.get("display_name")) or name,
            "description": _loc(data.get("description")),
            "url": url, "transport": data.get("transport") or "streamable-http",
            "auth": data.get("auth") or {"type": "none"}, "path": str(cfg_path),
            "services": data.get("services") if isinstance(data.get("services"), dict) else {},
        })
    return servers


# ---- servicios que un servidor MCP ofrece a KASAII («services» en su mcp.json), p. ej. mcp-translate:
#   "services": {"translate": {"version": 1, "url": "http://127.0.0.1:10030/v1"}}
# Reglas: el primer servidor activo que lo anuncie (sin depender de su carpeta); la URL se lee en cada uso (el puerto
# puede cambiar); se llama desde este proceso (el token de «auth» nunca llega a la página); si falla, se sigue sin él.
_LOCAL_URL = re.compile(r"^http://(127\.0\.0\.1|localhost|\[::1\])(:\d{1,5})?(/[^\s]*)?$")


def find_service(name: str, version: int = 1) -> dict | None:
    """{"url", "headers", "server"} del primer servidor activo que ofrezca el servicio en esa versión, o None."""
    off = set(mcp_off_get())
    for s in discover_mcp_servers():
        sv = (s.get("services") or {}).get(name)
        if s["id"] in off or not isinstance(sv, dict) or sv.get("version") != version:
            continue
        url = str(sv.get("url") or "")
        if not _LOCAL_URL.match(url):
            continue
        return {"url": url.rstrip("/"), "headers": _mcp_auth(s), "server": s["id"]}
    return None


def call_service(name: str, route: str, body: dict, timeout: float = 10.0, version: int = 1) -> dict | None:
    """POST JSON a un servicio local; None si no hay servicio o falla (nunca lanza: quien llama sigue sin él)."""
    sv = find_service(name, version)
    if not sv:
        return None
    try:
        req = urllib.request.Request(sv["url"] + "/" + route.lstrip("/"), data=json.dumps(body).encode(),
                                     method="POST", headers={"Content-Type": "application/json", **sv["headers"]})
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(req, timeout=timeout) as r:
            d = json.loads(r.read().decode("utf-8"))
            return d if isinstance(d, dict) else None
    except Exception:   # noqa: BLE001
        return None


MAP_VIEW_TOOLS = {"show_on_map", "set_map_view", "add_map_markers"}


def maps_config(probe: bool = True) -> dict[str, Any]:
    """WebUI del servidor MCP de mapas: lee webui_url de ~/IA/MCP/maps/mcp.json."""
    path = MCP_ROOT / "maps" / "mcp.json"
    cfg: dict[str, Any] = {"configured": path.is_file(), "id": "maps", "path": str(path),
                           "webui_url": "", "reachable": False}
    if not path.is_file():
        return cfg
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except Exception as e:
        cfg["error"] = f"mcp.json ilegible: {e}"
        return cfg
    cfg["id"] = data.get("name") or "maps"
    url = str(data.get("webui_url") or "").rstrip("/")
    if not url:   # sin webui_url: convención «MCP en N, WebUI en N+1»
        mp = urlparse(data.get("url") or "")
        url = f"http://{mp.hostname or '127.0.0.1'}:{(mp.port + 1) if mp.port else 10009}"
        cfg["derived"] = True
    cfg.update(webui_url=url, embed_url=url + "/?embed=1", cors_origins=data.get("cors_origins") or [])
    if probe:
        try:
            req = urllib.request.Request(cfg["embed_url"], headers={"User-Agent": "KASAII-WebUI"})
            with _urlopen(req, timeout=1.5) as r:
                cfg["reachable"] = r.status < 500
                xfo = (r.headers.get("X-Frame-Options") or "").upper()
                csp = r.headers.get("Content-Security-Policy") or ""
                if xfo in ("DENY", "SAMEORIGIN") or "frame-ancestors" in csp:
                    cfg["frame_warning"] = _t("La WebUI del mapa envía X-Frame-Options/frame-ancestors ({h}) y el navegador puede negarse a incrustarla.",
                                             h=xfo or csp[:80])
        except Exception as e:
            cfg["error"] = str(e)
    return cfg


# ── Datos de la WebUI: conversaciones y style.css ───────────────────────────
DATA_DIR = Path(os.environ.get("WEBUI_DATA") or APP_DIR)
CHATS_DIR = DATA_DIR / "chats"
# API local para clientes (servidores MCP como mcp-deltachat): ver «API local de chat» en docs/contrato-mcp.md.
# «api» solo sube si un cambio rompe lo anterior; «features» dice qué hay disponible. Los clientes ignoran lo que
# no conocen y no comparan versiones.
API_VERSION = 1
API_FEATURES = ["keep_alive", "webui_url_env", "webui_json", "chat_settings", "downloads_optional",
                "downloads_extract", "uninstall_warning", "services"]


def api_meta() -> dict:
    out = {"api": API_VERSION, "features": list(API_FEATURES), "vision": False}
    try:
        from kasaii import __version__, autostart
        out["version"] = __version__
        if autostart.supported():
            out["features"].append("autostart")
            out["autostart"] = autostart.enabled()
    except Exception:   # noqa: BLE001 — sin el paquete kasaii (WebUI suelta)
        pass
    return out


def write_run_info() -> None:
    """IA/run/webui.json: dirección actual de la WebUI, para los servidores MCP que siguen vivos tras un cierre de la
    WebUI (sus variables de entorno se quedaron con los valores de entonces). Solo lo lee el usuario."""
    try:
        d = IA_DIR / "run"
        d.mkdir(parents=True, exist_ok=True)
        f, tmp = d / "webui.json", d / "webui.json.tmp"
        tmp.write_text(json.dumps({"url": f"http://{HOST}:{PORT}", "pid": os.getpid(), "api": API_VERSION}), encoding="utf-8")
        try:
            os.chmod(tmp, 0o600)
        except OSError:
            pass
        os.replace(tmp, f)
    except OSError as e:
        print(f"  Aviso: no se pudo escribir run/webui.json ({e})")


def clear_run_info() -> None:
    try:
        f = IA_DIR / "run" / "webui.json"
        if f.exists() and json.loads(f.read_text(encoding="utf-8")).get("pid") == os.getpid():
            f.unlink()
    except (OSError, ValueError):
        pass


def content_text(c) -> tuple[str, bool]:
    """Texto de un mensaje. «content» puede llegar como lista (formato OpenAI: partes «text» e «image_url»):
    se juntan las partes de texto; las imágenes no se pueden usar todavía (se avisa)."""
    if isinstance(c, str):
        return c, False
    if isinstance(c, list):
        texts, image = [], False
        for part in c:
            if isinstance(part, str):
                texts.append(part)
            elif isinstance(part, dict):
                if part.get("type") == "text" and isinstance(part.get("text"), str):
                    texts.append(part["text"])
                elif part.get("type") in ("image_url", "image", "input_image"):
                    image = True
        return "\n".join(texts), image
    return ("" if c is None else str(c)), False


def system_user() -> str:
    """Nombre de la cuenta del sistema ($USER / %USERNAME%) para el icono de las preguntas."""
    for k in ("USER", "USERNAME", "LOGNAME"):
        v = (os.environ.get(k) or "").strip()
        if v:
            return v[:40]
    try:
        import getpass
        return getpass.getuser()[:40]
    except Exception:
        return ""


MCP_OFF_PATH = DATA_DIR / "mcp_off.json"     # servidores MCP que el usuario ha desactivado en ⚙️
_MCP_ID = re.compile(r"^[A-Za-z0-9._-]{1,80}$")


# ---- ajustes del chat compartidos (para clientes como mcp-deltachat, que no ven el localStorage del navegador)
CHAT_SETTINGS_FILE = DATA_DIR / "chat_settings.json"
# lo que «use_settings» puede rellenar; «web» y «tool_mode» los decide siempre el cliente (privacidad: el móvil no
# debe salir a internet porque alguien activó la búsqueda en el navegador)
FILLABLE = ("temperature", "num_ctx", "max_tokens", "think")


def chat_settings_get() -> dict:
    try:
        d = json.loads(CHAT_SETTINGS_FILE.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def chat_settings_set(body: dict) -> dict:
    """Valida y guarda lo que manda la WebUI cada vez que cambia un ajuste (gana el último cambio)."""
    cur = chat_settings_get()
    if "temperature" in body:
        cur["temperature"] = max(0.0, min(float(body["temperature"]), 2.0))
    for k, lo, hi in (("num_ctx", 1000, 10_000_000), ("max_tokens", 16, 131072)):
        if k in body:
            cur[k] = max(lo, min(int(body[k]), hi))
    if body.get("think") in ("auto", "short", "medium", "unlimited"):
        cur["think"] = body["think"]
    if body.get("tool_mode") in ("demand", "all"):
        cur["tool_mode"] = body["tool_mode"]
    if isinstance(body.get("web"), dict):
        cur["web"] = {"enabled": bool(body["web"].get("enabled"))}
    tmp = CHAT_SETTINGS_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(cur, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, CHAT_SETTINGS_FILE)
    return cur


_ctx_cache = {"t": 0.0, "url": "", "n": 0}


def engine_context() -> int:
    """Contexto real del motor en marcha (n_ctx de /props), con caché de 30 s; 0 si no se sabe."""
    url = engine_url()
    if url == _ctx_cache["url"] and time.time() - _ctx_cache["t"] < 30:
        return _ctx_cache["n"]
    n = 0
    try:
        base = url[:-3] if url.endswith("/v1") else url
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(base + "/props", timeout=2) as r:
            d = json.loads(r.read().decode("utf-8"))
        n = int((d.get("default_generation_settings") or {}).get("n_ctx") or d.get("n_ctx") or 0)
    except Exception:   # noqa: BLE001
        n = 0
    _ctx_cache.update(t=time.time(), url=url, n=n)
    return n


def mcp_off_get() -> list[str]:
    try:
        v = json.loads(MCP_OFF_PATH.read_text(encoding="utf-8"))
        return [x for x in v if isinstance(x, str) and _MCP_ID.match(x)] if isinstance(v, list) else []
    except (OSError, ValueError):
        return []


def mcp_off_set(sid: str, on: bool) -> list[str]:
    if not _MCP_ID.match(sid or ""):
        raise ValueError("id no válido")
    off = [x for x in mcp_off_get() if x != sid] + ([] if on else [sid])
    MCP_OFF_PATH.parent.mkdir(parents=True, exist_ok=True)
    tmp = MCP_OFF_PATH.with_name(".mcp_off.tmp")
    tmp.write_text(json.dumps(sorted(set(off))), encoding="utf-8")
    os.replace(tmp, MCP_OFF_PATH)
    return sorted(set(off))
STYLE_PATH = DATA_DIR / "style.css"
STYLE_VERSION = 4
_CHAT_ID = re.compile(r"[a-z0-9]{6,40}")
_chat_meta: dict[str, tuple[int, int, dict]] = {}
_chat_lock = threading.Lock()
_SEND_NUM_CTX = True


def ensure_style_css() -> None:
    """Exporta el CSS por defecto a style.css (solo si no existe; nunca pisa tus cambios)."""
    try:
        if not STYLE_PATH.exists():
            STYLE_PATH.write_text(DEFAULT_CSS, encoding="utf-8")
            print(f"  style.css: creado en {STYLE_PATH} (edítalo y recarga la página)")
        elif not any(f"{k}-webui-style: {STYLE_VERSION}" in STYLE_PATH.read_text(encoding="utf-8-sig", errors="replace")
                     for k in ("kasaii", "maple")):          # «maple-»: nombre de la marca hasta 2.7.0
            ref = STYLE_PATH.with_name("style.default.css")
            ref.write_text(DEFAULT_CSS, encoding="utf-8")
            print(f"  style.css: tu versión es antigua; CSS actual de referencia en {ref}")
    except OSError as e:
        print(f"  style.css: no se pudo escribir ({e}); se usa el CSS integrado")


def chat_list() -> list[dict]:
    out = []
    if CHATS_DIR.is_dir():
        for p in CHATS_DIR.glob("*.json"):
            if not _CHAT_ID.fullmatch(p.stem):
                continue
            try:
                st = p.stat()
                c = _chat_meta.get(p.stem)
                if not c or c[0] != st.st_mtime_ns or c[1] != st.st_size:
                    d = json.loads(p.read_text(encoding="utf-8-sig"))
                    meta = {"id": p.stem, "title": str(d.get("title") or "Chat")[:80],
                            "updated": d.get("updated") or st.st_mtime, "n": len(d.get("messages") or [])}
                    c = _chat_meta[p.stem] = (st.st_mtime_ns, st.st_size, meta)
                out.append(c[2])
            except (OSError, ValueError):
                continue
    return sorted(out, key=lambda x: x["updated"], reverse=True)


def chat_get(cid: str):
    if not _CHAT_ID.fullmatch(cid):
        return None
    try:
        return json.loads((CHATS_DIR / f"{cid}.json").read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return None


def chat_put(cid: str, data: dict) -> None:
    if not _CHAT_ID.fullmatch(cid) or not isinstance(data.get("messages"), list):
        raise ValueError("chat inválido")
    obj = {"id": cid, "title": str(data.get("title") or "Chat")[:80], "created": data.get("created") or time.time(),
           "updated": time.time(), "messages": data["messages"]}
    with _chat_lock:
        CHATS_DIR.mkdir(parents=True, exist_ok=True)
        tmp = CHATS_DIR / f".{cid}.tmp"
        tmp.write_text(json.dumps(obj, ensure_ascii=False), encoding="utf-8")
        for i in range(5):
            try:
                os.replace(tmp, CHATS_DIR / f"{cid}.json")
                break
            except PermissionError:
                if i == 4:
                    raise
                time.sleep(0.05 * (i + 1))


def chat_delete(cid: str) -> bool:
    if not _CHAT_ID.fullmatch(cid):
        return False
    with _chat_lock:
        try:
            (CHATS_DIR / f"{cid}.json").unlink()
            _chat_meta.pop(cid, None)
            return True
        except OSError:
            return False


def _est_tokens(msgs, tools=None) -> int:
    n = sum(len(str(m.get("content") or "")) // 3 + 8 + len(json.dumps(m.get("tool_calls") or "")) // 3 for m in msgs)
    return n + (len(json.dumps(tools)) // 3 if tools else 0)


def fit_context(messages, tools, num_ctx: int, max_tokens: int):
    """Recorta los mensajes más antiguos (nunca el último turno de usuario) para que quepan en num_ctx."""
    msgs, dropped = list(messages), 0
    budget = num_ctx - max_tokens
    users = [k for k, m in enumerate(msgs) if m["role"] == "user"]
    if not users:
        return msgs, 0
    while _est_tokens(msgs, tools) > budget:
        last_user = max(k for k, m in enumerate(msgs) if m["role"] == "user")
        i = next((k for k, m in enumerate(msgs) if m["role"] != "system"), None)
        if i is None or i >= last_user:
            break
        del msgs[i]
        dropped += 1
        last_user -= 1
        while i < last_user and msgs[i]["role"] != "user":   # que el historial empiece por un turno de usuario
            del msgs[i]
            dropped += 1
            last_user -= 1
    return msgs, dropped


# ── HTTP / MCP ──────────────────────────────────────────────────────────────
MAX_TOOL_CHARS = 12000
_rpc_id = itertools.count(1)
_mcp_sessions: dict[str, str | None] = {}
_tools_cache: dict[str, tuple[float, list]] = {}
_lock = threading.Lock()
UA = "Mozilla/5.0 (X11; Linux x86_64) KASAII-WebUI/0.3"


def _parse_rpc(raw: str):
    """Acepta JSON plano o SSE (cualquier orden de líneas event:/data:)."""
    raw = raw.strip()
    if not raw:
        return None
    if raw.startswith(("event:", "data:", "id:", ":")):
        msgs = []
        for line in raw.splitlines():
            if line.startswith("data:"):
                try:
                    msgs.append(json.loads(line[5:].strip()))
                except json.JSONDecodeError:
                    pass
        for m in msgs:
            if isinstance(m, dict) and ("result" in m or "error" in m):
                return m
        return msgs[0] if msgs else None
    return json.loads(raw)


def _http_json(url, payload=None, method="POST", timeout=60.0, headers=None, want_headers=False):
    body = None if payload is None else json.dumps(payload).encode()
    # el idioma de KASAII viaja en cada llamada: el servidor puede responder en él sin reiniciarse
    lang = ui_lang()
    h = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream",
         "Accept-Language": lang, "X-Kasaii-Lang": lang}
    h.update(headers or {})
    req = urllib.request.Request(url, data=body, method=method, headers=h)
    with _urlopen(req, timeout=timeout) as resp:
        data = _parse_rpc(resp.read().decode("utf-8", "replace"))
        return (data, resp.headers) if want_headers else data


def _mcp_auth(server) -> dict:
    """Cabecera Authorization para servidores con auth bearer (mcp.json: {"type":"bearer","token_env":...}).
    El token se toma del entorno o, si no, de los .env de la carpeta del servidor (p. ej. mcp-office.env)."""
    auth = server.get("auth") or {}
    if (auth.get("type") or "").lower() != "bearer":
        return {}
    key = auth.get("token_env") or ""
    token = os.environ.get(key) if key else None
    if not token and key and server.get("path"):
        for envf in sorted(Path(server["path"]).parent.glob("*.env")):
            try:
                for line in envf.read_text(encoding="utf-8-sig").splitlines():
                    k, _, v = line.strip().partition("=")
                    if k.strip() == key and v.strip():
                        token = v.strip().strip('"').strip("'")
                        break
            except OSError:
                continue
            if token:
                break
    return {"Authorization": f"Bearer {token}"} if token else {}


def _mcp_init(server) -> str | None:
    """Handshake MCP (initialize + initialized); devuelve Mcp-Session-Id si el servidor lo usa."""
    url = server["url"]
    with _lock:
        if url in _mcp_sessions:
            return _mcp_sessions[url]
    try:
        _, h = _http_json(url, {"jsonrpc": "2.0", "id": next(_rpc_id), "method": "initialize",
                                "params": {"protocolVersion": "2025-03-26", "capabilities": {},
                                           "clientInfo": {"name": "kasaii-webui", "version": "0.4"}}},
                          timeout=8, want_headers=True, headers=_mcp_auth(server))
    except urllib.error.HTTPError:
        h = None                      # servidor sin handshake: se usa sin sesión
    except Exception:
        return None                   # caído: no cachear
    sid = h.get("Mcp-Session-Id") if h else None
    if sid:
        try:
            _http_json(url, {"jsonrpc": "2.0", "method": "notifications/initialized"},
                       timeout=8, headers={"Mcp-Session-Id": sid, **_mcp_auth(server)})
        except Exception:
            pass
    with _lock:
        _mcp_sessions[url] = sid
    return sid


def _mcp_rpc(server, method, params=None, timeout=30.0):
    for attempt in (0, 1):
        sid = _mcp_init(server)
        hdr = {**({"Mcp-Session-Id": sid} if sid else {}), **_mcp_auth(server)}
        try:
            return _http_json(server["url"], {"jsonrpc": "2.0", "id": next(_rpc_id), "method": method,
                                              "params": params or {}}, timeout=timeout, headers=hdr)
        except urllib.error.HTTPError as e:
            if attempt == 0 and sid and e.code in (400, 404):   # sesión caducada
                with _lock:
                    _mcp_sessions.pop(server["url"], None)
                continue
            raise


def mcp_list_tools(server):
    c = _tools_cache.get(server["url"])
    if c and time.time() - c[0] < 30:
        return c[1]
    try:
        data = _mcp_rpc(server, "tools/list", timeout=8)
    except Exception as e:
        return [{"_error": str(e)}]
    tools = ((data or {}).get("result") or {}).get("tools") or []
    _tools_cache[server["url"]] = (time.time(), tools)
    return tools


def mcp_call(server, name, arguments) -> dict:
    """Llamada a una herramienta: {"text": …, "ok": bool}. ok=False si el servidor marca isError, si responde con un
    error JSON-RPC o si no se pudo llamar (antes solo se sabía por cómo empezaba el texto)."""
    text = mcp_call_tool(server, name, arguments)
    return {"text": text, "ok": not text.startswith(("[tool error]", "MCP error:", "MCP call failed:"))}


def mcp_call_tool(server, name, arguments):
    try:
        data = _mcp_rpc(server, "tools/call", {"name": name, "arguments": arguments or {}}, timeout=90)
        if not isinstance(data, dict):
            return str(data)
        if "error" in data:
            return f"MCP error: {data['error']}"
        result = data.get("result") or {}
        parts = []
        for c in result.get("content") or []:
            if isinstance(c, dict):
                parts.append(c.get("text") if c.get("type", "text") == "text" else f"[{c.get('type')}]")
            else:
                parts.append(str(c))
        text = "\n".join(p for p in parts if p).strip()
        if not text and result.get("structuredContent") is not None:
            text = json.dumps(result["structuredContent"], ensure_ascii=False)
        return (f"[tool error] {text}" if result.get("isError") else text) or json.dumps(result, ensure_ascii=False)
    except Exception as e:
        return f"MCP call failed: {e}"


# ── Búsqueda web ────────────────────────────────────────────────────────────
WEB_TOOL = {"type": "function", "function": {
    "name": "web_search",
    "description": "Busca en internet. Úsala para información reciente o que no conozcas con certeza.",
    "parameters": {"type": "object", "properties": {"query": {"type": "string", "description": "Consulta de búsqueda"}},
                   "required": ["query"]}}}


# ── Fecha y hora: herramienta integrada, siempre disponible ─────────────────
# El modelo la pide solo cuando le hace falta (meterla en cada mensaje despistaba a los modelos pequeños:
# con Julio César se ponían a calcular los años transcurridos). En inglés y con fecha ISO: lo entiende cualquier
# modelo y no hay dudas entre 26/12 y 12/26; el modelo contesta en el idioma del usuario.
CLOCK_TOOL = {"type": "function", "function": {
    "name": "get_datetime",
    "description": "Returns the current local date and time of the user's computer. Call it only when the answer "
                   "depends on today's date or the current time (today, tomorrow, tonight, how long until or since "
                   "a date). Not needed for history or general knowledge.",
    "parameters": {"type": "object", "properties": {}}}}
_EN_DAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")


def _utc_offset(d) -> str:
    off = d.strftime("%z")                     # +0100
    return f"UTC{off[:3]}:{off[3:]}" if len(off) == 5 else "UTC"


def clock_text() -> str:
    """«Saturday 2026-12-26 15:20:17 CET (UTC+01:00)», hora local del equipo."""
    d = datetime.datetime.now().astimezone()
    tz = d.tzname() or ""
    tz = tz if tz and len(tz) <= 6 else ""     # en Windows el nombre es largo («Romance Standard Time»)
    return f"{_EN_DAYS[d.weekday()]} {d:%Y-%m-%d %H:%M:%S}{' ' + tz if tz else ''} ({_utc_offset(d)})"


def _fetch(url, timeout=15.0, headers=None):
    if not url.lower().startswith(("http://", "https://")):
        raise ValueError("Solo http/https")
    req = urllib.request.Request(url, headers={"User-Agent": UA, **(headers or {})})
    with _urlopen(req, timeout=timeout) as r:
        return r.read().decode("utf-8", "replace")


def _strip(s: str) -> str:
    return html.unescape(re.sub(r"<[^>]+>", "", s)).strip()


DDG_UA = "Mozilla/5.0 (X11; Linux x86_64; rv:128.0) Gecko/20100101 Firefox/128.0"
_DDG_BLOCK = ("anomaly-modal", "challenge-form", "bots use duckduckgo", "unfortunately, bots")


class SearchBlocked(Exception):
    pass


def _ddg_post(url: str, q: str, lang: str = "") -> str:
    """DuckDuckGo responde mejor a un formulario POST con cabeceras de navegador que a un GET de script."""
    data = urllib.parse.urlencode({"q": q, "b": "", "kl": ""}).encode()
    al = {"es": "es-ES,es;q=0.9", "en": "en-US,en;q=0.9", "fr": "fr-FR,fr;q=0.9", "it": "it-IT,it;q=0.9", "de": "de-DE,de;q=0.9"}
    req = urllib.request.Request(url, data=data, method="POST", headers={
        "User-Agent": DDG_UA, "Content-Type": "application/x-www-form-urlencoded",
        "Accept": "text/html,application/xhtml+xml", "Accept-Language": al.get(lang, "en-US,en;q=0.9"),
        "Referer": url, "Origin": url.split("/", 3)[0] + "//" + url.split("/", 3)[2]})
    with _urlopen(req, timeout=15.0) as r:
        page = r.read().decode("utf-8", "replace")
    low = page.lower()
    if any(k in low for k in _DDG_BLOCK):
        raise SearchBlocked(url)
    return page


def _ddg_url(href: str) -> str:
    href = html.unescape(href)
    if href.startswith("//"):
        href = "https:" + href
    u = parse_qs(urlparse(href).query).get("uddg")
    return u[0] if u else href


def _ddg_lite(q: str, n: int, lang: str = "") -> list[dict]:
    """Versión «lite» de DuckDuckGo (otra plantilla, menos bloqueos)."""
    page = _ddg_post("https://lite.duckduckgo.com/lite/", q, lang)
    out = []
    for m in re.finditer(r"<a[^>]+class=['\"]result-link['\"][^>]*>(.*?)</a>(.*?)(?=<a[^>]+class=['\"]result-link|$)", page, re.S):
        h = re.search(r"href=['\"]([^'\"]+)['\"]", m.group(0))
        if not h:
            continue
        url = _ddg_url(h.group(1))
        if "duckduckgo.com/y.js" in url:      # anuncios
            continue
        s = re.search(r"class=['\"]result-snippet['\"][^>]*>(.*?)</td>", m.group(2), re.S)
        out.append({"title": _strip(m.group(1)), "url": url, "snippet": _strip(s.group(1)) if s else ""})
        if len(out) >= n:
            break
    return out


def _ddg(q: str, n: int, lang: str = "") -> list[dict]:
    """DuckDuckGo sin clave: versión HTML y, si no da nada o pide verificar que no eres un robot, la versión lite."""
    blocked = False
    try:
        res = _ddg_html(q, n, lang)
    except SearchBlocked:
        res, blocked = [], True
    if res:
        return res
    try:
        res = _ddg_lite(q, n, lang)
    except SearchBlocked:
        blocked = True
        res = []
    if not res and blocked:
        raise SearchBlocked("DuckDuckGo ha bloqueado la búsqueda automática (pide comprobar que no eres un robot). "
                            "Suele pasar unos minutos o unas horas. Mientras tanto puedes usar SearXNG.")
    return res


def _ddg_html(q: str, n: int, lang: str = "") -> list[dict]:
    page = _ddg_post("https://html.duckduckgo.com/html/", q, lang)
    out = []
    for b in re.split(r'(?=<a[^>]*class="result__a")', page)[1:]:
        m = re.search(r'href="([^"]+)"[^>]*>(.*?)</a>', b, re.S)
        if not m:
            continue
        url = _ddg_url(m.group(1))
        if "duckduckgo.com/y.js" in url:      # anuncios
            continue
        s = re.search(r'class="result__snippet"[^>]*>(.*?)</a>', b, re.S)
        out.append({"title": _strip(m.group(2)), "url": url, "snippet": _strip(s.group(1)) if s else ""})
        if len(out) >= n:
            break
    return out


def _json_results(data, n: int) -> list[dict]:
    items = data if isinstance(data, list) else None
    if items is None and isinstance(data, dict):
        for k in ("results", "items", "organic", "organic_results"):
            if isinstance(data.get(k), list):
                items = data[k]
                break
        if items is None and isinstance(data.get("web"), dict):
            items = data["web"].get("results")
    out = []
    for it in (items or [])[:n]:
        if isinstance(it, dict):
            out.append({"title": str(it.get("title") or it.get("name") or ""),
                        "url": str(it.get("url") or it.get("link") or it.get("href") or ""),
                        "snippet": str(it.get("content") or it.get("snippet") or it.get("description") or "")})
    return out


def web_search(query: str, engine: str | None, n: Any) -> str:
    """engine: 'duckduckgo' (defecto) | URL de SearXNG | plantilla con {q} (y opcional {n}) que devuelva JSON."""
    engine = (engine or "").strip()
    try:
        n = max(1, min(int(n or 3), 20))
    except (TypeError, ValueError):
        n = 3
    jh = {"Accept": "application/json"}
    if engine.lower() in ("", "duckduckgo", "ddg") or "duckduckgo.com" in engine.lower():   # sin URL: basta «duckduckgo»
        res = _ddg(query, n)
    elif "{q}" in engine:
        url = engine.replace("{q}", urllib.parse.quote(query)).replace("{n}", str(n))
        res = _json_results(json.loads(_fetch(url, headers=jh)), n)
    elif engine.lower().startswith(("http://", "https://")):
        base = engine.rstrip("/")
        if not base.endswith("/search"):
            base += "/search"
        url = base + "?" + urllib.parse.urlencode({"q": query, "format": "json"})
        res = _json_results(json.loads(_fetch(url, headers=jh)), n)
    else:
        raise ValueError(f"Motor no válido: {engine!r}")
    if not res:
        return "Sin resultados."
    return "\n\n".join(f"{i}. {r['title']}\n{r['url']}\n{r['snippet']}".strip() for i, r in enumerate(res, 1))


# ── Maple (streaming) ───────────────────────────────────────────────────────
class ThinkSplitter:
    """Separa <think>…</think> del contenido en streaming (tolera etiquetas partidas entre chunks)."""
    OPEN = re.compile(r"<think(?:ing)?\b[^>]*>", re.I)
    CLOSE = re.compile(r"</think(?:ing)?\s*>", re.I)

    def __init__(self):
        self.buf, self.in_think = "", False

    def feed(self, text: str, final: bool = False) -> list[tuple[str, str]]:
        self.buf += text
        out: list[tuple[str, str]] = []
        while True:
            m = (self.CLOSE if self.in_think else self.OPEN).search(self.buf)
            kind = "thinking" if self.in_think else "content"
            if m:
                if self.buf[:m.start()]:
                    out.append((kind, self.buf[:m.start()]))
                self.buf = self.buf[m.end():]
                self.in_think = not self.in_think
                continue
            keep = 0
            if not final:
                i = self.buf.rfind("<")
                if i != -1 and len(self.buf) - i <= 16 and ">" not in self.buf[i:]:
                    keep = len(self.buf) - i
            emit = self.buf[:len(self.buf) - keep]
            if emit:
                out.append((kind, emit))
            self.buf = self.buf[len(self.buf) - keep:]
            return out


# Límite de razonamiento por pregunta (llama-server b9982+: reasoning_budget_tokens / reasoning_budget_message).
# «auto» no manda nada: vale el del modelo (p. ej. --reasoning-budget en los ajustes del catálogo) o ninguno.
THINK_BUDGETS = {"short": 1024, "medium": 4096, "unlimited": -1}
THINK_MESSAGE = ("Thinking budget reached. Stop planning now and write the final answer, "
                 "following every constraint of the request.")


def think_cap(extra, max_tokens: int) -> dict:
    """El razonamiento nunca se come toda la respuesta: deja al menos 1024 tokens para contestar.
    Sin tope, un modelo que piensa mucho llega a max_tokens pensando y no contesta nada."""
    cap = max(512, int(max_tokens) - 1024)
    extra = dict(extra or {})
    n = extra.get("reasoning_budget_tokens")
    if n is None or n < 0 or n > cap:
        extra["reasoning_budget_tokens"] = cap
        extra.setdefault("reasoning_budget_message", THINK_MESSAGE)
    return extra


def think_extra(v) -> dict | None:
    n = THINK_BUDGETS.get(str(v or ""))
    if n is None:
        return None
    return {"reasoning_budget_tokens": n, **({"reasoning_budget_message": THINK_MESSAGE} if n > 0 else {})}


def engine_stream(messages, tools=None, temperature=0.6, max_tokens=4096, num_ctx=None, url=None, model=None, extra=None):
    """Genera eventos {'type': 'thinking'|'content', 'text'} y al final {'type': 'end', ...}.
    url/model: otro motor (el revisor de los debates); extra: campos añadidos a la petición."""
    global _SEND_NUM_CTX
    base_url = url or engine_url()
    payload = {"model": model or engine_model(), "messages": messages, "temperature": temperature,
               "max_tokens": max_tokens, "stream": True, "stream_options": {"include_usage": True},
               "return_progress": True}    # llama-server: avanza la lectura del prompt («Leyendo… 45 %»)
    if extra:
        payload.update(extra)
    if tools:
        payload["tools"], payload["tool_choice"] = tools, "auto"
    if num_ctx and _SEND_NUM_CTX:
        payload["num_ctx"] = num_ctx   # pista para servidores que la admiten (Ollama…); si la rechazan, se reintenta sin ella

    def mk_req():
        return urllib.request.Request(base_url.rstrip("/") + "/chat/completions", data=json.dumps(payload).encode(),
                                      headers={"Content-Type": "application/json", "Accept": "text/event-stream"}, method="POST")
    split, content, calls, usage = ThinkSplitter(), [], {}, {}
    chunks, t_first, t_req = 0, None, time.perf_counter()

    def consume(delta: dict) -> list[dict]:
        nonlocal chunks, t_first
        evs = []
        r = delta.get("reasoning_content") or delta.get("reasoning")
        if r:
            evs.append({"type": "thinking", "text": r})
        if delta.get("content"):
            for kind, t in split.feed(delta["content"]):
                evs.append({"type": kind, "text": t})
        for ev in evs:
            if ev["type"] == "content":
                content.append(ev["text"])
        if evs:
            chunks += 1
            t_first = t_first or time.perf_counter()
        for pos, tc in enumerate(delta.get("tool_calls") or []):
            a = calls.setdefault(tc.get("index", pos), {"id": "", "name": "", "arguments": ""})
            fn = tc.get("function") or {}
            a["id"] = tc.get("id") or a["id"]
            a["name"] += fn.get("name") or ""
            if isinstance(fn.get("arguments"), str):
                a["arguments"] += fn["arguments"]
            elif fn.get("arguments") is not None:
                a["arguments"] = json.dumps(fn["arguments"])
        return evs

    try:
        resp = _urlopen(mk_req(), timeout=600)
    except urllib.error.HTTPError as e:
        if e.code in (400, 422) and "num_ctx" in payload:
            _SEND_NUM_CTX = False
            payload.pop("num_ctx")
            resp = _urlopen(mk_req(), timeout=600)
        else:
            raise
    try:
        seen_sse, fallback = False, []
        for raw in resp:
            line = raw.decode("utf-8", "replace").strip()
            if not line:
                continue
            if not line.startswith("data:"):
                if not seen_sse and len(fallback) < 5000:
                    fallback.append(line)
                continue
            seen_sse = True
            data = line[5:].strip()
            if data == "[DONE]":
                break
            try:
                obj = json.loads(data)
            except json.JSONDecodeError:
                continue
            usage = obj.get("usage") or usage
            pp = obj.get("prompt_progress")
            if isinstance(pp, dict) and pp.get("total"):
                yield {"type": "progress", "total": pp.get("total"), "cache": pp.get("cache") or 0,
                       "processed": pp.get("processed") or 0}
            ch = obj.get("choices") or []
            if ch:
                yield from consume(ch[0].get("delta") or {})
        if not seen_sse and fallback:       # el servidor ignoró stream=true
            try:
                obj = json.loads("".join(fallback))
                usage = obj.get("usage") or usage
                yield from consume(((obj.get("choices") or [{}])[0]).get("message") or {})
            except (json.JSONDecodeError, AttributeError):
                pass
    finally:
        resp.close()
    for kind, t in split.feed("", final=True):
        if kind == "content":
            content.append(t)
        yield {"type": kind, "text": t}
    tcs = []
    for i in sorted(calls):
        c = calls[i]
        if c["name"]:
            tcs.append({"id": c["id"] or f"call_{int(time.time() * 1000)}_{i}", "name": c["name"], "arguments": c["arguments"]})
    now = time.perf_counter()
    yield {"type": "end", "content": "".join(content), "tool_calls": tcs, "usage": usage,
           "completion_tokens": usage.get("completion_tokens") or chunks,
           "gen_s": (now - t_first) if t_first else 0.0, "ttft": (t_first - t_req) if t_first else None}


def _safe(s: str) -> str:
    return re.sub(r"[^a-zA-Z0-9_-]", "_", s)[:64]


def build_openai_tools(servers, with_web=False):
    tools, routing = [CLOCK_TOOL], {"get_datetime": {"clock": True, "schema": CLOCK_TOOL["function"]["parameters"],
                                                     "tool": "get_datetime"}}
    if with_web:
        tools.append(WEB_TOOL)
        routing["web_search"] = {"web": True, "schema": WEB_TOOL["function"]["parameters"], "tool": "web_search"}
    for srv in servers:
        for t in mcp_list_tools(srv):
            if not isinstance(t, dict) or t.get("_error") or not t.get("name"):
                continue
            name = t["name"]
            full = _safe(name if len(servers) == 1 else f"{srv['id']}__{name}")
            if full in routing:
                full = _safe(f"{srv['id']}__{name}")
            if full in routing:
                continue
            schema = t.get("inputSchema") or t.get("input_schema") or {"type": "object", "properties": {}}
            tools.append({"type": "function", "function": {
                "name": full, "description": (t.get("description") or name)[:500], "parameters": schema}})
            routing[full] = {"server": srv, "tool": name, "schema": schema, "desc": t.get("description") or ""}
    return tools, routing


# ── Herramientas bajo demanda ──
# El modelo ve siempre las mismas pocas herramientas (la lista no cambia nunca, así llama.cpp reutiliza lo ya leído):
# list_tools / describe_tool / use_tool. Las de los servidores MCP se describen y se ejecutan a través de ellas.
DEMAND_TOOLS = [
    {"type": "function", "function": {
        "name": "list_tools",
        "description": "Lists the extra tools installed (from the user's tool servers): name and a one-line summary. "
                       "Call it when you need a tool you don't know yet.",
        "parameters": {"type": "object", "properties": {}}}},
    {"type": "function", "function": {
        "name": "describe_tool",
        "description": "Returns how to call one or more extra tools: what they do, their parameters and an example. "
                       "Call it before using a tool for the first time.",
        "parameters": {"type": "object", "properties": {
            "name": {"type": "string", "description": "Exact tool name as listed in your instructions (or several, separated by commas). A server name also works: you get all its tools"}},
            "required": ["name"]}}},
    {"type": "function", "function": {
        "name": "use_tool",
        "description": "Runs an extra tool. Use describe_tool first to know its parameters.",
        "parameters": {"type": "object", "properties": {
            "name": {"type": "string", "description": "Tool name, as given by list_tools or describe_tool"},
            "arguments": {"type": "object", "description": "The tool's parameters"}},
            "required": ["name"]}}},
]
DEMAND_NAMES = {t["function"]["name"] for t in DEMAND_TOOLS}
_DEMAND_SCHEMA = {t["function"]["name"]: t["function"]["parameters"] for t in DEMAND_TOOLS}


def _first_sentence(s: str, n: int = 110) -> str:
    s = re.sub(r"\s+", " ", str(s or "")).strip()
    m = re.match(r"(.+?[.!?])(\s|$)", s)
    s = m.group(1) if m and len(m.group(1)) <= n else s
    return s if len(s) <= n else s[:n - 1].rstrip() + "…"


def demand_setup(tools: list, routing: dict) -> tuple[list, str]:
    """(herramientas que ve el modelo, línea para las instrucciones). Sin herramientas de servidores → nada cambia."""
    srv = {}
    for r in routing.values():
        if r.get("server"):
            s = r["server"]
            srv.setdefault(s["id"], [s, 0])[1] += 1
    if not srv:
        return tools, ""
    base = [x for x in tools if x["function"]["name"] in ("get_datetime", "web_search")]
    lines = []
    for s, n in srv.values():
        names = [k for k, r in routing.items() if r.get("server") is s]
        more = f", … (+{len(names) - 8})" if len(names) > 8 else ""
        lines.append(f'{s.get("display_name") or s["id"]} ({_first_sentence(s.get("description") or "", 70) or n}): '
                     + ", ".join(names[:8]) + more)
    return base + DEMAND_TOOLS, _t("Tienes más herramientas bajo demanda. Servidor (para qué sirve): nombres de sus "
                                   "herramientas → {l}. Usa siempre el nombre exacto de una herramienta, no el del "
                                   "servidor: describe_tool(name) te da sus parámetros y use_tool(name, arguments) "
                                   "la ejecuta. Úsalas solo si la pregunta lo necesita.",
                                   l="; ".join(lines))


def demand_list(routing: dict) -> str:
    out, cur = [], None
    for name, r in routing.items():
        s = r.get("server")
        if not s:
            continue
        if s["id"] != cur:
            cur = s["id"]
            out.append(f'# {s.get("display_name") or s["id"]}')
        out.append(f"- {name}: {_first_sentence(r.get('desc') or r.get('tool') or '')}")
    return "\n".join(out) or _t("No hay herramientas adicionales activas.")


def _norm(s) -> str:
    """«Wikipédia Search» → «wikipediasearch»: sin tildes, mayúsculas, espacios ni signos."""
    s = unicodedata.normalize("NFKD", str(s or "")).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]", "", s)


def demand_resolve(routing: dict, name) -> str | None:
    """Nombre real de una herramienta de servidor: exacto, sin el prefijo del servidor, sin mayúsculas ni tildes."""
    name = str(name or "").strip().strip("`\"'")
    if not name:
        return None
    if name in routing and routing[name].get("server"):
        return name
    low, n = name.lower(), _norm(name)
    hits = [k for k, r in routing.items() if r.get("server") and (k.lower() == low or r["tool"].lower() == low
                                                                    or k.lower().endswith("__" + low))]
    if not hits and n:
        hits = [k for k, r in routing.items() if r.get("server") and n in (_norm(k), _norm(r["tool"]))]
    return hits[0] if len(hits) == 1 else None


def demand_server_tools(routing: dict, name) -> list[str]:
    """Si «name» es el nombre de un servidor (id o nombre visible), sus herramientas; si no, []."""
    n = _norm(name)
    if not n:
        return []
    return [k for k, r in routing.items() if r.get("server")
            and n in (_norm(r["server"].get("id")), _norm(r["server"].get("display_name")))]


def demand_usage(routing: dict, real: str, long: bool = False) -> str:
    """Forma corta para las pistas: solo los parámetros obligatorios (los opcionales se nombran aparte: un modelo
    pequeño los rellena todos, con lo que sea). long: descripción más larga (avisos como «escribe en inglés»)."""
    r = routing[real]
    sch = r.get("schema") or {}
    props = sch.get("properties") if isinstance(sch.get("properties"), dict) else {}
    req = [k for k in (sch.get("required") or []) if k in props]
    opt = [k for k in props if k not in req]
    u = tool_usage({"type": "object", "properties": {k: props[k] for k in req}, "required": req})
    desc = re.sub(r"\s+", " ", r.get("desc") or r["tool"]).strip()
    desc = (desc[:240].rstrip() + ("…" if len(desc) > 240 else "")) if long else _first_sentence(desc, 140)
    more = " (" + _t("opcionales: {l}", l=", ".join(opt)) + ")" if opt else ""
    return f'- use_tool(name="{real}", arguments={u}){more}: {desc}'


def demand_unknown(routing: dict, name) -> str:
    """Mensaje para un nombre que no es de ninguna herramienta. Si empieza por el nombre de un servidor
    («wikipedia__search…»), las herramientas de ese servidor con su forma de uso; si no, las más parecidas."""
    name = str(name or "?").strip()
    group = demand_server_tools(routing, name.split("__")[0]) if "__" in name else []
    if group:
        return _t("{name} no existe. Las herramientas de ese servidor son:", name=name) + "\n" + \
            "\n".join(demand_usage(routing, k) for k in group[:8])
    names = [k for k, r in routing.items() if r.get("server")]
    near = difflib.get_close_matches(name.lower(), [k.lower() for k in names], n=5, cutoff=0.4)
    near = [k for k in names if k.lower() in near]
    if near:
        return _t("{name} no existe. Las más parecidas:", name=name) + "\n" + "\n".join(demand_usage(routing, k) for k in near)
    servers = list(dict.fromkeys((r["server"].get("display_name") or r["server"]["id"]) for r in routing.values() if r.get("server")))
    return _t("{name} no existe. Pide describe_tool con el nombre de un servidor ({l}) para ver sus herramientas.",
              name=name, l=", ".join(servers))


def demand_hint(routing: dict, text: str) -> str:
    """Si la pregunta nombra un servidor («busca en la Wikipedia…»), su forma de uso va con ella: el modelo
    no tiene que adivinar nombres ni pedir describe_tool. Va al final del último mensaje (no rompe la caché)."""
    words = set(re.findall(r"[a-z0-9]+", unicodedata.normalize("NFKD", str(text or "")).encode("ascii", "ignore").decode().lower()))
    out, seen = [], set()
    for k, r in routing.items():
        s = r.get("server")
        if not s or s["id"] in seen:
            continue
        keys = {_norm(s.get("id")), _norm(s.get("display_name"))} - {""}
        keys |= {k[:-1] for k in keys if k.endswith("s") and len(k) > 4}
        if keys & (words | {w[:-1] for w in words if w.endswith("s") and len(w) > 4}):
            seen.add(s["id"])
            group = demand_server_tools(routing, s["id"])
            out += [demand_usage(routing, x, long=len(group) <= 3) for x in group[:8]]
    return ("[" + _t("Nota de KASAII, no forma parte de la pregunta y no la copies en tu respuesta. Herramientas para esta pregunta (llámalas con use_tool tal cual):") + "\n"
            + "\n".join(out) + "]") if out else ""


def demand_describe(routing: dict, names) -> tuple[str, bool]:
    asked = [x.strip() for x in (names if isinstance(names, list) else str(names or "").split(",")) if str(x).strip()]
    out, ok = [], bool(asked)
    reals = []
    for a in asked[:6]:
        real = demand_resolve(routing, a)
        if real:
            reals.append(real)
            continue
        group = demand_server_tools(routing, a)
        if group:
            out.append(_t("{name} es un servidor, no una herramienta. Sus herramientas son:", name=a))
            reals += group[:8]
            continue
        ok = False
        out.append(demand_unknown(routing, a))
    for real in dict.fromkeys(reals):
        r = routing[real]
        out.append(f"{real}: {(r.get('desc') or r['tool'])[:400]}\n"
                   + _t("Uso: {u}", u=f'use_tool(name="{real}", arguments={tool_usage(r.get("schema") or {})})'))
    return ("\n\n".join(out) or _t("Indica el nombre de la herramienta.")), ok


def _run_tool(route, name, args, web) -> dict:
    """{"text": …, "ok": bool}"""
    if not route:
        return {"text": _t("La herramienta {name} no existe.", name=name), "ok": False}
    if route.get("clock"):
        return {"text": clock_text(), "ok": True}
    if route.get("web"):
        try:
            return {"text": web_search(str(args.get("query") or "").strip(), web.get("engine"), web.get("n")), "ok": True}
        except Exception as e:
            return {"text": f"web_search error: {e}", "ok": False}
    return mcp_call(route["server"], route["tool"], args)


# ── Parámetros de las herramientas: se comprueban con su inputSchema antes de llamarlas ──
TOOL_ARG_TRIES = 2          # intentos con parámetros mal escritos por herramienta y respuesta
USAGE_MAX = 380             # el aviso de uso no debe comerse el contexto
def _ph(t: str) -> str:
    """Marcador de un tipo, en el idioma de la interfaz."""
    return {"string": _t("<texto>"), "integer": _t("<número entero>"), "number": _t("<número>"),
            "boolean": _t("<true|false>"), "array": _t("[…]"), "object": _t("{…}")}.get(t, _t("<texto>"))


def _ptype(p: dict) -> str:
    t = p.get("type")
    if isinstance(t, list):
        t = next((x for x in t if x != "null"), "string")
    return t if isinstance(t, str) else "string"


def tool_usage(schema: dict) -> str:
    """Forma de llamar a la herramienta, con marcadores y nunca con valores de verdad (un modelo pequeño copiaría
    el ejemplo tal cual): {"query": "<texto>", "limit": <número entero, opcional>}."""
    props = schema.get("properties") if isinstance(schema.get("properties"), dict) else {}
    req = [k for k in (schema.get("required") or []) if k in props]
    parts = []
    for k in req + [k for k in props if k not in req]:
        p = props[k] if isinstance(props[k], dict) else {}
        if isinstance(p.get("enum"), list) and p["enum"]:
            ph = "<" + _t("uno de: {v}", v=", ".join(str(x) for x in p["enum"][:8])) + ">"
        else:
            ph = _ph(_ptype(p))
        if k not in req:
            enum = isinstance(p.get("enum"), list) and p["enum"]
            ph = ph[:-1] + ", " + _t("opcional") + ">" if ph.endswith(">") and not enum else ph + " (" + _t("opcional") + ")"
        parts.append(f'"{k}": ' + (f'"{ph}"' if _ptype(p) == "string" and not p.get("enum") else ph))
    return "{" + ", ".join(parts) + "}"


def _coerce(v, t):
    """Arreglos inofensivos de lo que suelen mandar los modelos pequeños: «5» por 5, «true» por true."""
    if t == "integer" and isinstance(v, str) and re.fullmatch(r"\s*-?\d+\s*", v):
        return int(v)
    if t == "number" and isinstance(v, str) and re.fullmatch(r"\s*-?\d+(\.\d+)?\s*", v):
        return float(v)
    if t == "boolean" and isinstance(v, str) and v.strip().lower() in ("true", "false"):
        return v.strip().lower() == "true"
    if t == "string" and isinstance(v, (int, float)) and not isinstance(v, bool):
        return str(v)
    return v


def drop_junk_args(args, schema, routing) -> dict:
    """Quita parámetros OPCIONALES que un modelo pequeño rellena con basura: el nombre de una herramienta
    («path": "wikipedia__get_article»), un marcador copiado del ejemplo («<texto, opcional>») o un texto vacío."""
    if not isinstance(args, dict) or not isinstance(schema, dict):
        return args
    req = set(schema.get("required") or [])
    names = set(routing) | {r.get("tool") for r in routing.values() if r.get("tool")}
    out = {}
    for k, v in args.items():
        if k not in req and isinstance(v, str):
            s = v.strip()
            if not s or s in names or re.fullmatch(r"<[^<>]{1,40}>", s):
                continue
        out[k] = v
    return out


def check_args(schema, raw):
    """(args, problema). problema=None si se puede llamar a la herramienta."""
    if isinstance(raw, dict):
        args = raw
    else:
        try:
            args = json.loads(raw or "{}")
        except (json.JSONDecodeError, TypeError):
            return {}, _t("los parámetros no son un JSON válido")
    if not isinstance(args, dict):
        return {}, _t("los parámetros tienen que ser un objeto JSON")
    schema = schema if isinstance(schema, dict) else {}
    props = schema.get("properties") if isinstance(schema.get("properties"), dict) else {}
    ok_types = {"string": str, "integer": int, "number": (int, float), "boolean": bool, "array": list, "object": dict}
    args = dict(args)
    for k, v in list(args.items()):
        p = props.get(k)
        if not isinstance(p, dict):
            if schema.get("additionalProperties") is False:
                return args, _t("no existe el parámetro «{k}»", k=k)
            continue
        t = _ptype(p)
        if v is None and "null" in (p.get("type") if isinstance(p.get("type"), list) else []):
            continue
        v = args[k] = _coerce(v, t)
        want = ok_types.get(t)
        if want and (not isinstance(v, want) or (t in ("integer", "number") and isinstance(v, bool))):
            return args, _t("«{k}» tiene que ser {t}", k=k, t=_ph(t))
        if isinstance(p.get("enum"), list) and p["enum"] and v not in p["enum"]:
            return args, _t("«{k}» tiene que ser uno de: {v}", k=k, v=", ".join(str(x) for x in p["enum"][:8]))
    missing = [k for k in (schema.get("required") or []) if k not in args or args[k] in (None, "")]
    if missing:
        return args, _t("falta «{k}»", k="», «".join(missing))
    return args, None


def short_usage(schema) -> str:
    """Solo los parámetros obligatorios, con los opcionales nombrados aparte (si se enseñan con su marcador,
    un modelo pequeño los rellena todos): {"query": "<texto>"} (opcionales: path, max_words)."""
    schema = schema if isinstance(schema, dict) else {}
    props = schema.get("properties") if isinstance(schema.get("properties"), dict) else {}
    req = [k for k in (schema.get("required") or []) if k in props]
    opt = [k for k in props if k not in req]
    u = tool_usage({"type": "object", "properties": {k: props[k] for k in req}, "required": req})
    return u + (" (" + _t("opcionales: {l}", l=", ".join(opt)) + ")" if opt else "")


def args_notice(name, schema, problem, tries_left: int, via=None) -> str:
    u = short_usage(schema)
    if via == "use_tool":                     # herramientas bajo demanda: el ejemplo, con la forma de use_tool
        u = f'use_tool(name="{name}", arguments={u.split(" (")[0]})' + (u[len(u.split(" (")[0]):])
    msg = _t("{tool}: {p}. No se ha ejecutado. Uso: {u}", tool=name, p=problem, u=u)
    if len(msg) > USAGE_MAX:
        msg = msg[:USAGE_MAX - 1] + "…"
    if tries_left <= 0:
        msg += " " + _t("No vuelvas a usar esta herramienta en esta respuesta: contesta al usuario con lo que tengas.")
    return msg


def agent_stream(messages, enabled_ids, web, temperature=0.6, max_tokens=4096, max_rounds=5, num_ctx=16384,
                 url=None, model=None, extra=None, system_extra=None, ids=None, tool_mode="all"):
    """Bucle agente con eventos en directo (thinking/content/tool_start/tool_result/stats/error/done).
    url/model/extra/system_extra: para los turnos del debate (otro motor e instrucciones de su papel).
    ids: {"chat_id", "turn_id"} de este turno (para la memoria de herramientas, fase 2)."""
    t_start = time.perf_counter()
    web = web or {}
    ids = ids or {}
    bad_args: dict[str, int] = {}      # parámetros mal escritos, por herramienta, en esta respuesta
    try:
        by_id = {s["id"]: s for s in discover_mcp_servers()}
        tools, routing = build_openai_tools([by_id[i] for i in enabled_ids if i in by_id], bool(web.get("enabled")))
        demand, demand_note = False, ""
        if tool_mode == "demand":
            tools, demand_note = demand_setup(tools, routing)
            demand = bool(demand_note)
        messages = list(messages)
        if demand:
            for i in range(len(messages) - 1, -1, -1):
                if messages[i].get("role") == "user":
                    hint = demand_hint(routing, messages[i].get("content") if isinstance(messages[i].get("content"), str) else "")
                    if hint:
                        messages[i] = {**messages[i], "content": messages[i]["content"] + "\n\n" + hint}
                    break
        maps_id = maps_config(False)["id"]
        notes = ([system_extra] if system_extra else []) + [_t("Responde en el idioma en que escribe el usuario.")]
        if demand_note:
            notes.append(demand_note)
        if web.get("enabled"):
            notes.append(_t("Tienes acceso a internet con la herramienta web_search. Úsala cuando la pregunta requiera "
                            "información actual o que no conozcas con certeza, y cita las URLs."))
        if notes:
            note = "\n".join(notes)
            if messages and messages[0]["role"] == "system":
                messages[0] = {"role": "system", "content": messages[0]["content"] + "\n\n" + note}
            else:
                messages.insert(0, {"role": "system", "content": note})
        max_tokens = min(max_tokens, max(256, num_ctx // 2))
        extra = think_cap(extra, max_tokens)
        notified = False
        comp = prompt = 0
        gen = 0.0
        for rnd in range(max_rounds + 1):
            yield {"type": "round", "n": rnd}
            use_tools = tools if rnd < max_rounds else None
            fitted, dropped = fit_context(messages, use_tools, num_ctx, max_tokens)
            if dropped and not notified:
                notified = True
                yield {"type": "notice", "text": _t("Contexto de {c} tokens: se omitieron {n} mensajes antiguos.", c=num_ctx, n=dropped)}
            inner, end = engine_stream(fitted, use_tools, temperature, max_tokens, num_ctx, url=url, model=model, extra=extra), None
            try:
                for ev in inner:
                    if ev["type"] == "end":
                        end = ev
                    else:
                        yield ev
            finally:
                inner.close()
            comp += end["completion_tokens"] or 0
            prompt += end["usage"].get("prompt_tokens") or 0
            gen += end["gen_s"]
            if not end["tool_calls"]:
                break
            messages.append({"role": "assistant", "content": end["content"] or "", "tool_calls": [
                {"id": c["id"], "type": "function", "function": {"name": c["name"], "arguments": c["arguments"] or "{}"}}
                for c in end["tool_calls"]]})
            for c in end["tool_calls"]:
                cname, craw, via = c["name"], c["arguments"], None
                if demand and cname in ("list_tools", "describe_tool"):
                    a, _p = check_args(_DEMAND_SCHEMA[cname], craw)
                    text, ok = (demand_list(routing), True) if cname == "list_tools" else demand_describe(routing, a.get("name"))
                    yield {"type": "tool_start", "id": c["id"], "name": cname, "arguments": a, "map_tool": False,
                           "server": "kasaii", "tool": cname}
                    yield {"type": "tool_result", "id": c["id"], "result": text, "ok": ok}
                    messages.append({"role": "tool", "tool_call_id": c["id"], "content": text[:MAX_TOOL_CHARS]})
                    continue
                if demand and cname == "use_tool":
                    a, _p = check_args(_DEMAND_SCHEMA[cname], craw)
                    real = demand_resolve(routing, a.get("name"))
                    group = [] if real else demand_server_tools(routing, a.get("name"))
                    if len(group) == 1:
                        real = group[0]
                    if not real:
                        text = (_t("{name} es un servidor, no una herramienta. Usa una de estas:", name=a.get("name"))
                                + "\n" + "\n".join(demand_usage(routing, k) for k in group[:8]) if group
                                else demand_unknown(routing, a.get("name")))
                        yield {"type": "tool_start", "id": c["id"], "name": "use_tool", "arguments": a, "map_tool": False,
                               "server": "kasaii", "tool": "use_tool"}
                        yield {"type": "tool_result", "id": c["id"], "result": text, "ok": False}
                        messages.append({"role": "tool", "tool_call_id": c["id"], "content": text})
                        continue
                    inner = a.get("arguments")
                    # use_tool(name=…, arguments={"arguments": {…}}): parámetros metidos dos veces; se desenvuelven
                    props = (routing[real].get("schema") or {}).get("properties") or {}
                    for _ in range(2):
                        if isinstance(inner, str):
                            try:
                                inner = json.loads(inner)
                            except (json.JSONDecodeError, TypeError):
                                break
                        if (isinstance(inner, dict) and "arguments" not in props and isinstance(inner.get("arguments"), (dict, str))
                                and set(inner) <= {"arguments", "name"}):
                            inner = inner["arguments"]
                        else:
                            break
                    cname, via = real, "use_tool"
                    craw = inner if isinstance(inner, dict) else (inner if isinstance(inner, str) and inner.strip() else "{}")
                route = routing.get(cname) or {}
                args, problem = check_args(route.get("schema"), craw)
                if route.get("server"):
                    args = drop_junk_args(args, route.get("schema"), routing)
                is_map = (not problem and bool(route.get("server")) and route["server"]["id"] == maps_id
                          and route["tool"] in MAP_VIEW_TOOLS)
                yield {"type": "tool_start", "id": c["id"], "name": cname, "arguments": args, "map_tool": is_map,
                       "server": (route.get("server") or {}).get("id") or ("web" if route.get("web") else
                                                                   "kasaii" if route.get("clock") else None),
                       "tool": route.get("tool") or cname,
                       **({"usage": tool_usage(route.get("schema") or {})} if demand and route.get("server") else {})}
                if not route:
                    res = _run_tool(None, cname, args, web)
                elif problem:
                    # parámetros mal escritos: no se ejecuta; el modelo recibe la forma correcta (2 intentos)
                    bad_args[cname] = bad_args.get(cname, 0) + 1
                    res = {"text": args_notice(cname, route.get("schema"), problem,
                                               TOOL_ARG_TRIES - bad_args[cname], via=via), "ok": False, "args_error": True}
                elif bad_args.get(cname, 0) > TOOL_ARG_TRIES:
                    res = {"text": _t("{tool}: ya no se ejecuta en esta respuesta. Contesta al usuario con lo que tengas.",
                                      tool=cname), "ok": False, "args_error": True}
                else:
                    res = _run_tool(route, cname, args, web)
                yield {"type": "tool_result", "id": c["id"], "result": res["text"], "ok": res["ok"],
                       **({"args_error": True} if res.get("args_error") else {})}
                messages.append({"role": "tool", "tool_call_id": c["id"], "content": res["text"][:MAX_TOOL_CHARS]})
        el = time.perf_counter() - t_start
        yield {"type": "stats", "stats": {"elapsed_s": round(el, 3), "completion_tokens": comp, "prompt_tokens": prompt, "ctx": num_ctx,
                                          "tokens_per_second": round(comp / gen, 2) if gen > 0 else 0}}
        yield {"type": "done"}
    except urllib.error.HTTPError as e:
        body = (e.read() or b"")[:300].decode("utf-8", "replace") if e.fp else ""
        yield {"type": "error", "message": _t("El motor respondió HTTP {c}: {b}", c=e.code, b=body)}
    except urllib.error.URLError as e:
        yield {"type": "error", "message": _t("El motor no responde ({u}): {e}", u=url or engine_url(), e=e)}
    except Exception as e:
        yield {"type": "error", "message": str(e)}


# ── Agente revisor: debate por turnos entre dos modelos (receta en kasaii/debates/) ──
DEBATE_CRITIQUE_CHARS = 1500


def _debate_tools(role, enabled_ids):
    """Herramientas de un papel: «all» = las que el usuario tiene activadas; si no, la lista de la receta."""
    avail = {s["id"] for s in discover_mcp_servers()}
    if role.get("tools") == "all":
        return [i for i in enabled_ids if i in avail]
    want = set(role.get("tools") or [])
    return [i for i in avail if i in want or i.split("-")[-1] in want]


def debate_stream(task, rid, enabled_ids, web, temperature=0.6, max_tokens=4096, num_ctx=16384, context=None, ids=None,
                  tool_mode="all", think=None):
    """Debate por turnos: el autor responde (con herramientas), el revisor critica, el autor corrige…
    hasta el veredicto «aprobado» o el número de rondas de la receta. Solo pasan de uno a otro las
    respuestas finales (nunca el razonamiento interno). Con poca RAM los modelos se turnan en memoria."""
    mod = admin_api()
    if mod is None:
        yield {"type": "error", "message": _t("El agente revisor necesita la gestión de KASAII ({e}).", e=_admin_err)}
        yield {"type": "done"}
        return
    try:
        plan = mod.debate_plan(rid)
    except Exception as e:
        yield {"type": "error", "message": str(e)}
        yield {"type": "done"}
        return
    if not plan["ready"]:
        yield {"type": "debate_missing", "plan": plan}
        yield {"type": "done"}
        return
    rec, roles, mode = plan["recipe"], plan["roles"], plan["mode"]
    rounds = rec["rounds"]
    yield {"type": "debate_start", "recipe": {"id": rec["id"], "name": rec["name"], "rounds": rounds}, "mode": mode,
           "roles": {k: {"name": v["name"], "emoji": v["emoji"], "color": v["color"], "model": v["model_label"]}
                     for k, v in roles.items()}}
    a_role, r_role = roles["author"], roles["reviewer"]
    a_tools, r_tools = _debate_tools(a_role, enabled_ids), _debate_tools(r_role, enabled_ids)
    author_msgs = list(context or []) + [{"role": "user", "content": task}]
    critiques, approved, rnd = [], False, 0

    # Un revisor que solo piensa (Nemotron con razonamiento «medium» llegó a gastar los 4096 tokens sin escribir
    # nada) se corta antes de agotar la respuesta: el tope de razonamiento de llama.cpp solo actúa si reconoce las
    # marcas de razonamiento de la plantilla, y con algunos modelos no lo hace. ~3,5 caracteres por token.
    think_chars_max = max(4000, int((max_tokens - 1024) * 3.5))

    def turn(role_key, role, msgs, tools, use_web, quick=False):
        """Un turno: arranca (o cambia) el motor de ese papel y ejecuta el agente. Devuelve el texto final.
        quick: reintento del revisor que no escribió nada (razonamiento corto y, si el modelo lo admite, «low»)."""
        eng = None
        for ev in mod.debate_engine(role["model_id"], mode):
            if ev["type"] == "engine":
                eng = ev
            else:
                yield {**ev, "role": role_key}
        if not eng:
            raise RuntimeError(_t("No se pudo arrancar el motor de {r}.", r=role["name"]))
        out = []
        extra = dict(think or {})
        ctk = dict(role.get("chat_template_kwargs") or {})
        if quick:
            extra.update(think_extra("short") or {})
            if "reasoning_effort" in ctk:
                ctk["reasoning_effort"] = "low"
        if ctk:
            extra["chat_template_kwargs"] = ctk
        limit = (think_chars_max // 2 if quick else think_chars_max) if role_key == "reviewer" else None
        think_chars = 0
        gen = agent_stream(msgs, tools, use_web, temperature, max_tokens, num_ctx=num_ctx,
                           url=eng["url"], model=eng["model"], extra=extra or None, system_extra=role.get("system"),
                           ids=ids if role_key == "author" else None,     # el revisor no cuenta para la memoria
                           tool_mode=tool_mode)
        try:
            for ev in gen:
                t = ev.get("type")
                if t == "done":
                    continue
                if t == "content":
                    out.append(ev["text"])
                if t == "thinking" and limit:
                    think_chars += len(ev.get("text") or "")
                    if think_chars > limit and not "".join(out).strip():
                        yield {**ev, "role": role_key}
                        yield {"type": "notice", "role": role_key,
                               "text": _t("El revisor lleva demasiado tiempo pensando sin escribir la revisión: se corta.")}
                        break
                if t == "round" and ev.get("n", 0) > 0 and out:
                    out.append("\n\n")
                if t == "error":
                    raise RuntimeError(ev.get("message") or "error")
                yield {**ev, "role": role_key}
        finally:
            gen.close()
        return "".join(out).strip()

    try:
        for rnd in range(1, rounds + 1):
            yield {"type": "turn", "role": "author", "round": rnd, "rounds": rounds}
            answer = yield from turn("author", a_role, author_msgs, a_tools, web)
            if not answer:
                raise RuntimeError(_t("El autor no ha dado ninguna respuesta."))
            author_msgs.append({"role": "assistant", "content": answer})
            yield {"type": "turn", "role": "reviewer", "round": rnd, "rounds": rounds}
            prev = "".join(f"\n- {_t('Ronda {n}', n=i + 1)}: {c}" for i, c in enumerate(critiques))
            review_req = (_t("Tarea original del usuario:") + f"\n{task}\n\n"
                          + _t("Respuesta del autor (ronda {n} de {t}):", n=rnd, t=rounds) + f"\n{answer}\n"
                          + (("\n" + _t("Tus críticas anteriores (resumidas):") + prev + "\n") if critiques else ""))
            critique = yield from turn("reviewer", r_role, [{"role": "user", "content": review_req}], r_tools, None)
            if not critique:   # solo pensó: otra vez, con poco razonamiento y pidiendo la revisión ya
                yield {"type": "notice", "role": "reviewer",
                       "text": _t("El revisor no ha escrito ninguna revisión; se le pide otra vez, más breve.")}
                critique = yield from turn("reviewer", r_role, [{"role": "user", "content": review_req + "\n\n" + _t(
                    "No pienses más: escribe ya tu revisión, en pocas líneas, y termina con el veredicto.")}],
                    r_tools, None, quick=True)
            v = mod.debate_verdict(critique)
            yield {"type": "verdict", "round": rnd, "value": v}
            if v == "empty":   # nunca se pasa al autor una revisión vacía: queda su última respuesta
                yield {"type": "notice", "role": "reviewer",
                       "text": _t("El revisor no ha llegado a responder: el debate termina con la última respuesta del autor.")}
                break
            if v == "approved":
                approved = True
                break
            critiques.append(critique[-DEBATE_CRITIQUE_CHARS:])
            if rnd < rounds:
                author_msgs.append({"role": "user", "content": _t("Revisión recibida:") + f"\n{critique}\n\n"
                                    + _t("Corrige tu respuesta teniendo en cuenta la revisión y devuelve la respuesta completa. Recuerda la tarea original:")
                                    + f"\n{task}"})
        yield {"type": "debate_end", "approved": approved, "rounds": rnd}
    except Exception as e:
        yield {"type": "error", "message": str(e)}
    finally:
        try:
            mod.debate_finish()
        except Exception:
            pass
    yield {"type": "done"}


# Icono de la pestaña: el ronin con sombrero kasa y el tajo bermellón (concepto A, «El corte»)
FAVICON_SVG = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64">
<rect width="64" height="64" rx="14" fill="#141416"/>
<g transform="translate(-5 -4.5) scale(0.172)" fill="#F1EBDD"><path d="M70,392 C92,300 112,236 140,196 L236,196 C262,236 290,300 318,392 Z"/><path d="M152,196 L224,196 L214,176 L162,176 Z"/><path d="M40,170 L188,92 L336,170 Q188,196 40,170 Z"/><path d="M188,92 L198,97 L188,74 L178,97 Z"/></g>
<path d="M33,63 Q44,30 63,1 Q53,38 33,63 Z" fill="#C4322A"/>
</svg>"""
FAVICON_ICO = base64.b64decode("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")
APPLE_TOUCH_ICON = base64.b64decode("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")

HTML = r"""<!DOCTYPE html>
<html lang="es"><head>
<meta charset="utf-8"/><meta name="viewport" content="width=device-width, initial-scale=1"/>
<title>KASAII</title>
<link rel="icon" href="/favicon.svg" type="image/svg+xml"/>
<link rel="alternate icon" href="/favicon.ico" sizes="16x16 32x32 48x48"/>
<link rel="apple-touch-icon" href="/apple-touch-icon.png"/>
<meta name="theme-color" content="#141416"/>
<script>try{document.documentElement.dataset.theme=(localStorage.getItem("kasaii-theme")||localStorage.getItem("maple-theme"))||"dark"}catch(e){document.documentElement.dataset.theme="dark"}</script>
<style>
/* Marca KASAII: logo de la barra y pantalla de inicio (concepto A, «El corte») */
.k-logo{display:inline-flex;align-items:center;gap:7px;font-weight:900;letter-spacing:.14em;font-size:14px}
.k-logo svg{width:22px;height:22px;flex-shrink:0}
.k-ai{color:#C4322A}
.k-shu{fill:#C4322A}
.k-ink{fill:var(--text)}.k-arm{stroke:var(--text)}
.k-line{stroke:var(--text);stroke-width:2;opacity:.6}
.k-tower{fill:#2B2B33}
.k-win rect{width:6px;height:4px}.k-win .n{fill:#E9E4D8}.k-win .f{fill:#3A3B40}
.k-blade{fill:#DADDE2}
:root[data-theme=light] .k-tower{fill:var(--text)}
:root[data-theme=light] .k-win .n{fill:var(--bg2)}
:root[data-theme=light] .k-blade{fill:#B3BAC3}
.apps-wrap{display:flex;flex-direction:column;height:100%;min-height:0}
#left .panel-body{padding:0;overflow:hidden}
.apps-tabs{display:flex;gap:6px;flex-wrap:wrap;padding:8px 10px;border-bottom:1px solid var(--border)}
.apps-tab{display:inline-flex;align-items:center;gap:6px;background:transparent;border:1px solid var(--border);color:var(--text);border-radius:999px;padding:4px 12px;font:inherit;font-size:13px;cursor:pointer}
.apps-tab.on{background:var(--bg3);border-color:#C4322A}
.apps-msg{padding:28px;text-align:center;color:var(--text)}
#apps-frame{flex:1;width:100%;border:0;background:var(--bg);min-height:0}
.k-wake{display:flex;align-items:center;gap:10px;color:var(--muted);font-style:italic;margin:4px 0}
.k-spin{width:14px;height:14px;border:2px solid var(--border);border-top-color:#C4322A;border-radius:50%;animation:kspin 1s linear infinite;flex-shrink:0}
@keyframes kspin{to{transform:rotate(360deg)}}
#k-off{position:fixed;inset:0;z-index:999;display:none;align-items:center;justify-content:center;background:rgba(10,10,12,.82);backdrop-filter:blur(3px)}
#k-off .box{background:var(--bg2);border:1px solid var(--border);border-radius:14px;padding:28px 34px;text-align:center;max-width:420px;color:var(--text)}
#k-off h2{margin:10px 0 6px}#k-off p{color:var(--muted);margin:0}
.empty.k-empty{margin-top:4vh;display:flex;flex-direction:column;align-items:center;gap:6px;padding:0 12px}
.k-hero{width:min(560px,92%);height:auto}
.k-word{margin:6px 0 0;font-size:clamp(34px,6vw,56px);font-weight:900;letter-spacing:.12em;color:var(--text);line-height:1}
.k-tag{margin:0;font-size:15px;color:var(--muted)}
/* Chat en bocadillos: KASAII a la izquierda, el usuario a la derecha, cada uno con su icono redondo */
#messages>.msg{position:relative}
#messages>.msg.user{width:fit-content;max-width:min(78%,640px);margin:0 max(46px,calc((100% - 820px)/2 + 46px)) 0 auto;border-radius:16px 16px 4px 16px}
#messages>.msg.assistant{width:auto;max-width:774px;margin:0 auto 0 max(46px,calc((100% - 820px)/2 + 46px));border-radius:16px 16px 16px 4px}
#messages>.msg.context{margin-left:auto}
#messages>.msg .av{position:absolute;top:2px;width:34px;height:34px;border-radius:50%;display:flex;align-items:center;justify-content:center;
  font:600 13px/1 system-ui,sans-serif;color:#fff;letter-spacing:.3px;user-select:none}
#messages>.msg.user .av{right:-44px}
#messages>.msg.assistant .av{left:-44px;background:var(--bg2);border:1px solid var(--border);padding:4px;box-sizing:border-box}
#messages>.msg.waiting .av{animation:k-pulse 1.4s ease-in-out infinite}
@keyframes k-pulse{0%,100%{transform:scale(1)}50%{transform:scale(1.18)}}
@media (prefers-reduced-motion:reduce){#messages>.msg.waiting .av{animation:none;outline:2px solid var(--accent)}}
#messages>.msg.waiting .msg-actions{display:none}
.k-wait{color:var(--muted);margin:0}.k-secs{font-variant-numeric:tabular-nums;opacity:.8}
@media (max-width:640px){#messages>.msg.user,#messages>.msg.assistant{margin:0;max-width:100%;width:auto}#messages>.msg .av{display:none}}
/* Menú ☰ de las conversaciones */
.chat-menu-btn{font-size:15px;line-height:1;padding:4px 9px}
.chat-menu{position:fixed;z-index:9999;min-width:230px;background:var(--bg2);border:1px solid var(--border);border-radius:10px;
  box-shadow:0 8px 24px rgba(0,0,0,.25);padding:4px;display:flex;flex-direction:column}
.chat-menu button{all:unset;cursor:pointer;padding:8px 12px;border-radius:7px;font-size:13px;color:var(--text)}
.chat-menu button:hover:not([disabled]){background:var(--bg3)}
.chat-menu button[disabled]{opacity:.45;cursor:default}
.chat-menu button.danger{color:var(--danger)}
/* Panel superior «Modelos y motor». Se puede sobrescribir desde style.css */
#top .panel-body{padding:14px 16px}
.tb-pill{display:inline-flex;align-items:center;gap:6px;font-weight:500;font-size:12px;color:var(--muted);
background:var(--bg);border:1px solid var(--border);border-radius:999px;padding:1px 10px;max-width:46vw;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.dot{width:8px;height:8px;border-radius:50%;background:var(--muted);flex-shrink:0}
.dot.ok{background:var(--good)}.dot.warn{background:var(--warn)}.dot.bad{background:var(--danger)}
.tb-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(260px,1fr));gap:12px;margin-bottom:14px}
.tb-card{background:var(--bg3);border:1px solid var(--border);border-radius:var(--radius);padding:12px 14px;min-width:0}
.tb-card h4{margin:0 0 8px}
.tb-big{font-size:15px;font-weight:600;margin-bottom:4px;display:flex;align-items:center;gap:8px;word-break:break-word}
.tb-sub{font-size:12px;color:var(--muted);margin-bottom:10px;word-break:break-all}
.tb-actions{display:flex;gap:6px;flex-wrap:wrap;align-items:center}
.tb-table{width:100%;border-collapse:collapse;font-size:13px}
.tb-table th{text-align:left;color:var(--muted);font-weight:600;font-size:12px;padding:6px 8px;border-bottom:1px solid var(--border)}
.tb-table td{padding:7px 8px;border-bottom:1px solid var(--border);vertical-align:middle}
.tb-table tr.active td{background:#C4322A;color:#fff;font-weight:600}
.tb-table tr.active td code,.tb-table tr.active td .tb-hint,.tb-table tr.active td a{color:#fff}
:root[data-theme=light] .tb-table tr.active td{background:#FFD84D;color:#141416}
:root[data-theme=light] .tb-table tr.active td code,:root[data-theme=light] .tb-table tr.active td .tb-hint,:root[data-theme=light] .tb-table tr.active td a{color:#141416}
.tb-table tr.reviewer td{background:rgba(205,120,40,.22)}
.tb-table tr.reviewer td:first-child{box-shadow:inset 4px 0 0 #D9822B}
.rv-badge{display:inline-block;font-size:11px;font-weight:600;padding:1px 7px;border-radius:999px;background:#D9822B;color:#fff;margin-left:6px;vertical-align:1px}
.btn.rv-on{background:#D9822B;border-color:#D9822B;color:#fff}
.st-card.active{background:#C4322A;border-color:#C4322A;color:#fff}
.st-card.active .st-meta,.st-card.active .st-sum,.st-card.active .tb-hint,.st-card.active a{color:#fff}
:root[data-theme=light] .st-card.active{background:#FFD84D;border-color:#E0B400;color:#141416}
:root[data-theme=light] .st-card.active .st-meta,:root[data-theme=light] .st-card.active .st-sum,:root[data-theme=light] .st-card.active .tb-hint,:root[data-theme=light] .st-card.active a{color:#141416}
.tb-table .nt{font-size:12px;color:var(--muted)}
.tb-table td.act{text-align:right;white-space:nowrap}
.tb-form{display:grid;grid-template-columns:repeat(auto-fill,minmax(190px,1fr));gap:8px 14px}
.tb-form label{display:flex;flex-direction:column;gap:3px;font-size:12px;color:var(--muted)}
.tb-form input,.tb-form select,.tb-row input,.tb-row select{background:var(--bg);border:1px solid var(--border);color:var(--text);border-radius:6px;padding:5px 8px;font:inherit;font-size:13px;min-width:0}
.tb-row{display:flex;gap:8px;flex-wrap:wrap;align-items:center;margin-bottom:8px;font-size:13px}
.tb-row input[type=text],.tb-row input[type=url]{flex:1;min-width:220px}
.tb-radio{display:flex;flex-direction:column;gap:4px;font-size:13px;margin-bottom:8px}
.tb-job{border:1px solid var(--border);border-radius:var(--radius);background:var(--bg3);padding:10px 12px;margin-bottom:14px}
.tb-job progress{width:100%;height:10px;accent-color:var(--accent2)}
.tb-log{max-height:220px;overflow:auto;background:var(--code-bg);border:1px solid var(--border);border-radius:8px;padding:8px 10px;
font:11.5px/1.45 ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;white-space:pre-wrap;margin:8px 0 0;color:var(--soft)}
.tb-hint{font-size:11px;color:var(--muted)}
.tb-warn{border-color:var(--warn)}
#top .btn:disabled{opacity:.4;cursor:default;border-color:var(--border)}
</style>
<link rel="stylesheet" href="/style.css"/>
<style>
/* Estructura con panel superior (va tras style.css para funcionar también con un style.css antiguo) */
#app,#app.bottom-open{grid-template-rows:var(--strip) minmax(0,1fr)}
#app.top-open{grid-template-rows:minmax(0,1fr) var(--strip)}
#bottom{display:none}
#top{grid-row:1;grid-column:1/-1;border-bottom:1px solid var(--border)}
#hist,#left,#center,#right{grid-row:2}
#app.top-open #top .panel-body{display:block}
#model-pill{cursor:pointer}
.cat-grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(250px,1fr));gap:10px}
.cat-item{border:1px solid var(--border);border-radius:10px;padding:10px 12px;background:var(--bg);display:flex;flex-direction:column;gap:6px;min-width:0}
.cat-item .ct{display:flex;align-items:center;gap:8px;font-weight:600}
.cat-item .ci{font-size:22px;line-height:1}
.cat-item .cd{font-size:12.5px;color:var(--muted);flex:1}
.cat-item .cm{font-size:11.5px;color:var(--muted)}
.cat-item .cb{display:flex;gap:6px;flex-wrap:wrap;align-items:center}
.badge{font-size:10.5px;font-weight:700;border-radius:999px;padding:1px 7px;border:1px solid var(--border);white-space:nowrap}
.badge.new{background:#C4322A;color:#F1EBDD;border-color:#C4322A}
.badge.upd{background:var(--accent2);color:#fff;border-color:var(--accent2)}
.badge.ok{color:var(--good)}.badge.setup{color:var(--warn)}
.tb-pill.new{background:#C4322A;color:#F1EBDD}
.apps-tab .setup{color:var(--warn)}
.ico-store{display:inline-block;width:1.3em;height:1.3em;vertical-align:-.3em;background:url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 64 64' role='img' aria-label='Tienda'%3E %3Crect x='10' y='22' width='44' height='34' rx='3' fill='%23F1EBDD' stroke='%232A2522' stroke-width='2.5'/%3E %3Crect x='14' y='32' width='25' height='19' rx='2' fill='%232E3440' stroke='%232A2522' stroke-width='2'/%3E %3Crect x='17' y='35' width='5' height='4.5' rx='1.2' fill='%235DBB7A'/%3E %3Crect x='24' y='35' width='5' height='4.5' rx='1.2' fill='%23C4322A'/%3E %3Crect x='31' y='35' width='5' height='4.5' rx='1.2' fill='%239B7FD1'/%3E %3Cpath d='M17 42h2.6a1.7 1.7 0 1 1 3.4 0H25.5v2.6a1.7 1.7 0 1 1 0 3.4V49H17z' fill='%23E8B33C'/%3E %3Crect x='28' y='42' width='8' height='7' rx='1.5' fill='%234FA3D9'/%3E %3Cpath d='M30.8 43.8l-1.5 1.7 1.5 1.7M33.2 43.8l1.5 1.7-1.5 1.7' fill='none' stroke='%23fff' stroke-width='1.1' stroke-linecap='round' stroke-linejoin='round'/%3E %3Crect x='42' y='32' width='8.5' height='24' rx='1.5' fill='%23C4322A' stroke='%232A2522' stroke-width='2'/%3E %3Ccircle cx='48' cy='44.5' r='1.1' fill='%23F1EBDD'/%3E %3Crect x='8' y='14' width='8' height='9' fill='%23C4322A'/%3E%3Crect x='16' y='14' width='8' height='9' fill='%23F1EBDD'/%3E%3Crect x='24' y='14' width='8' height='9' fill='%23C4322A'/%3E%3Crect x='32' y='14' width='8' height='9' fill='%23F1EBDD'/%3E%3Crect x='40' y='14' width='8' height='9' fill='%23C4322A'/%3E%3Crect x='48' y='14' width='8' height='9' fill='%23F1EBDD'/%3E %3Crect x='8' y='14' width='48' height='9' fill='none' stroke='%232A2522' stroke-width='2.5' stroke-linejoin='round'/%3E %3Cpath d='M8 23a4 4 0 0 0 8 0z' fill='%23C4322A' stroke='%232A2522' stroke-width='2' stroke-linejoin='round'/%3E%3Cpath d='M16 23a4 4 0 0 0 8 0z' fill='%23F1EBDD' stroke='%232A2522' stroke-width='2' stroke-linejoin='round'/%3E%3Cpath d='M24 23a4 4 0 0 0 8 0z' fill='%23C4322A' stroke='%232A2522' stroke-width='2' stroke-linejoin='round'/%3E%3Cpath d='M32 23a4 4 0 0 0 8 0z' fill='%23F1EBDD' stroke='%232A2522' stroke-width='2' stroke-linejoin='round'/%3E%3Cpath d='M40 23a4 4 0 0 0 8 0z' fill='%23C4322A' stroke='%232A2522' stroke-width='2' stroke-linejoin='round'/%3E%3Cpath d='M48 23a4 4 0 0 0 8 0z' fill='%23F1EBDD' stroke='%232A2522' stroke-width='2' stroke-linejoin='round'/%3E %3Crect x='5' y='9' width='54' height='6' rx='3' fill='%238E2620' stroke='%232A2522' stroke-width='1'/%3E %3C/svg%3E") center/contain no-repeat;flex-shrink:0}
.ico-store.big{width:1.6em;height:1.6em;vertical-align:-.35em}
#tb-head-bar{display:none;width:110px;height:6px;accent-color:#C4322A;flex-shrink:0}
#top .panel-head>span:first-child,#tb-store-btn,#tb-off-btn,#tb-update-btn{white-space:nowrap;flex-shrink:0}
#tb-head-job{flex-shrink:1;min-width:60px}
.k-modal{position:fixed;inset:0;z-index:900;display:none;align-items:flex-start;justify-content:center;background:rgba(10,10,12,.62);backdrop-filter:blur(2px);padding:4vh 12px;overflow:auto}
.k-modal.open{display:flex}
.k-sheet{background:var(--bg2);border:1px solid var(--border);border-radius:14px;width:min(1000px,100%);padding:18px 20px;color:var(--text);box-shadow:0 10px 40px rgba(0,0,0,.35);position:relative}
.k-sheet h2{margin:0 0 4px;font-size:20px}.k-sheet .sub{color:var(--muted);font-size:13px;margin-bottom:12px}
.k-x{position:absolute;top:12px;right:12px}
.st-bar{display:flex;gap:8px;flex-wrap:wrap;align-items:center;margin-bottom:10px}
.st-bar input{flex:1;min-width:200px;background:var(--bg);border:1px solid var(--border);color:var(--text);border-radius:8px;padding:7px 10px;font:inherit}
.chip{border:1px solid var(--border);background:transparent;color:var(--text);border-radius:999px;padding:3px 11px;font:inherit;font-size:12.5px;cursor:pointer}
.chip.on{background:var(--bg3);border-color:#C4322A}
.st-sec{margin:16px 0 8px;font-size:12px;color:var(--muted);font-weight:700;text-transform:uppercase;letter-spacing:.06em}
.st-grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(235px,1fr));gap:10px}
.st-card{border:1px solid var(--border);border-radius:12px;background:var(--bg);padding:12px;display:flex;flex-direction:column;gap:6px;cursor:pointer;min-width:0}
.st-card:hover{border-color:var(--accent)}
.st-top{display:flex;gap:10px;align-items:center;min-width:0}
.st-ico{width:46px;height:46px;border-radius:11px;background:var(--bg3);display:flex;align-items:center;justify-content:center;font-size:26px;flex-shrink:0;overflow:hidden}
.st-ico img{width:100%;height:100%;object-fit:contain}
.st-ico.big{width:72px;height:72px;font-size:42px;border-radius:16px}
.st-name{font-weight:700;overflow:hidden;text-overflow:ellipsis}.st-meta{font-size:11.5px;color:var(--muted)}
.st-sum{font-size:12.5px;color:var(--soft);flex:1}
.st-acts{display:flex;gap:6px;flex-wrap:wrap;align-items:center}
.st-foot{position:sticky;bottom:-18px;margin:14px -20px -18px;padding:10px 20px;background:var(--bg3);border-top:1px solid var(--border);border-radius:0 0 14px 14px;display:flex;gap:10px;align-items:center}
.st-shots{display:flex;gap:10px;overflow-x:auto;padding:4px 0 10px}
.st-shots img{height:230px;border-radius:8px;border:1px solid var(--border);background:var(--bg3);flex-shrink:0;cursor:zoom-in}
.st-cols{display:grid;grid-template-columns:minmax(0,3fr) minmax(220px,2fr);gap:18px}
@media (max-width:760px){.st-cols{grid-template-columns:1fr}}
.st-dl{display:grid;grid-template-columns:max-content 1fr;gap:4px 12px;font-size:13px;margin:0}
.st-dl dt{color:var(--muted)}.st-dl dd{margin:0;word-break:break-word}
.st-tool{border:1px solid var(--border);border-radius:8px;padding:6px 10px;margin-bottom:6px;font-size:13px}
.st-tool .ex{color:var(--muted);font-style:italic;font-size:12px}
/* asistente de primera puesta en marcha: tarjetas que se deslizan */
.wz{max-width:720px;padding:0;overflow:hidden}
.wz-head{display:flex;gap:6px;padding:16px 20px 12px;border-bottom:1px solid var(--border)}
.wz-dot{flex:1;font-size:12px;color:var(--muted);display:flex;flex-direction:column;gap:6px}
.wz-dot i{display:block;height:4px;border-radius:2px;background:var(--border)}
.wz-dot.on{color:var(--text);font-weight:600}.wz-dot.on i,.wz-dot.done i{background:var(--accent)}
.wz-view{overflow:hidden}
.wz-track{display:flex;transition:transform .35s ease}
.wz-card{flex:0 0 100%;min-width:0;padding:18px 22px;box-sizing:border-box;min-height:340px}
.wz-card h2{margin:0 0 6px;font-size:21px}.wz-card .sub{color:var(--muted);font-size:13.5px;margin-bottom:14px}
.wz-foot{display:flex;gap:8px;align-items:center;padding:12px 20px;border-top:1px solid var(--border);background:var(--bg)}
.wz-foot .sp{flex:1}
.wz-langs{display:grid;grid-template-columns:repeat(2,1fr);gap:12px}
.wz-lang{display:flex;align-items:center;gap:14px;padding:14px 16px;border:2px solid var(--border);border-radius:12px;background:var(--bg);color:var(--text);font:inherit;font-size:16px;cursor:pointer;text-align:left}
.wz-lang:hover{border-color:var(--accent)}.wz-lang.on{border-color:var(--accent);background:color-mix(in srgb,var(--accent) 12%,var(--bg))}
.wz-lang svg{width:54px;height:36px;border-radius:4px;flex:none;box-shadow:0 0 0 1px rgba(0,0,0,.25)}
.wz-opt{display:flex;gap:12px;align-items:flex-start;padding:11px 12px;border:2px solid var(--border);border-radius:11px;margin-bottom:8px;background:var(--bg);cursor:pointer}
.wz-opt.on{border-color:var(--accent)}.wz-opt.off{opacity:.55;cursor:not-allowed}
.wz-opt input{margin-top:4px}.wz-opt .ci{font-size:24px;line-height:1}
.wz-prog{margin-top:12px;padding:10px 12px;border:1px solid var(--border);border-radius:10px;background:var(--bg)}
.wz-prog progress{width:100%;height:12px;accent-color:var(--accent2)}
.wz-prog .t{font-size:12.5px;color:var(--muted);margin-top:4px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;font-variant-numeric:tabular-nums}
#apps-pill.two{display:inline-grid;grid-template-rows:auto auto;grid-auto-flow:column;column-gap:10px;row-gap:1px;font-size:12px;line-height:1.25;padding-top:2px;padding-bottom:2px;vertical-align:middle;text-align:left}
#apps-pill .ap-item{padding:0 2px;border-radius:4px}#apps-pill .ap-item:hover{text-decoration:underline}
.wz-log{margin-top:8px}.wz-log summary{cursor:pointer;font-size:12.5px;color:var(--muted)}
.wz-log pre{max-height:220px;overflow:auto;font-size:11.5px;line-height:1.4;background:var(--bg2,#111);color:var(--text);padding:8px;border-radius:8px;white-space:pre-wrap;word-break:break-all;margin:6px 0 0}
.wz-prog .l{font-size:13.5px;font-weight:600;margin-bottom:6px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.wz-end{text-align:center;padding-top:10px}.wz-end .ico-store{width:96px;height:96px;margin:10px auto}
.wz-end p{max-width:520px;margin:10px auto;line-height:1.5}
/* ventana de instalación de un servidor de la tienda (con su configuración incrustada) */
.in-sheet{max-width:640px}.in-sheet.wide{max-width:1100px}
.in-frame{width:100%;height:68vh;border:1px solid var(--border);border-radius:10px;background:#fff}
.in-list{margin:10px 0;padding-left:20px;line-height:1.55}
.wl-item{display:flex;gap:10px;align-items:flex-start;padding:8px 10px;border:1px solid var(--border);border-radius:10px;margin-bottom:6px;background:var(--bg);cursor:pointer}
.wl-item .ci{font-size:22px;line-height:1}
.prog-card{border:1px solid var(--warn);border-radius:var(--radius);background:var(--bg3);padding:10px 12px;margin-bottom:14px}
.prog-row{display:flex;gap:10px;align-items:center;flex-wrap:wrap;font-size:13px;padding:6px 0;border-top:1px solid var(--border)}
.prog-row:first-of-type{border-top:0}
.dbt-tools{display:inline-flex;align-items:center;gap:8px;margin-left:14px}
.dbt-tools select{background:var(--bg2);border:1px solid var(--border);color:var(--text);border-radius:6px;padding:2px 6px;font:inherit;font-size:12px;max-width:200px}
.agent-row{max-width:820px;width:100%;margin:0 auto;display:flex;flex-direction:column;gap:6px}
.agent-row .msg{max-width:88%;width:auto;margin:0;border-color:transparent;background:var(--ab-d,var(--bg3));border-radius:16px 16px 16px 4px}
:root[data-theme=light] .agent-row .msg{background:var(--ab-l,var(--bg3))}
.agent-row.reviewer .msg{align-self:flex-end;border-radius:16px 16px 4px 16px}
.agent-h{display:flex;gap:8px;align-items:center;font-size:12px;font-weight:700;margin-bottom:4px;white-space:normal}
.agent-h .am{font-weight:400;color:var(--muted)}
.round-sep{display:flex;align-items:center;gap:10px;font-size:11.5px;color:var(--muted);margin:4px 0}
.round-sep:before,.round-sep:after{content:"";flex:1;border-top:1px dashed var(--border)}
.vbadge{font-size:10.5px;font-weight:800;border-radius:999px;padding:1px 8px;margin-left:auto;white-space:nowrap}
.vbadge.ok{background:var(--good);color:#fff}.vbadge.ch{background:var(--warn);color:#111}
.dbt-end{text-align:center;font-size:12.5px;color:var(--soft);margin:2px 0 6px}
.dbt-line{display:flex;gap:8px;align-items:flex-start;font-size:13px;margin:6px 0}
</style>
</head><body>
<div id="k-off" role="alertdialog" aria-labelledby="k-off-t"><div class="box">
  <svg viewBox="0 0 64 64" width="56" height="56" aria-hidden="true"><rect width="64" height="64" rx="14" fill="#141416"/><g transform="translate(-5 -4.5) scale(0.172)" fill="#F1EBDD"><path d="M70,392 C92,300 112,236 140,196 L236,196 C262,236 290,300 318,392 Z"/><path d="M152,196 L224,196 L214,176 L162,176 Z"/><path d="M40,170 L188,92 L336,170 Q188,196 40,170 Z"/></g><path d="M33,63 Q44,30 63,1 Q53,38 33,63 Z" fill="#C4322A"/></svg>
  <h2 id="k-off-t">KASAII está apagado</h2><p id="k-off-p">Motor, servidores MCP y WebUI se han parado. Vuelve a abrirlo con su icono.</p></div></div>
<div id="k-store" class="k-modal" role="dialog" aria-modal="true" aria-label="Tienda" onclick="if(event.target===this)storeClose()"><div class="k-sheet" id="k-store-sheet"></div></div>
<div id="k-wizard" class="k-modal" role="dialog" aria-modal="true" aria-label="Primeros pasos"><div class="k-sheet wz" id="k-wizard-sheet"></div></div>
<div id="k-notice" class="k-modal" role="dialog" aria-modal="true"><div class="k-sheet" id="k-notice-sheet" style="max-width:480px"></div></div>
<div id="k-inst" class="k-modal" role="dialog" aria-modal="true" aria-label="Instalar"><div class="k-sheet in-sheet" id="k-inst-sheet"></div></div>
<div id="k-debate" class="k-modal" role="dialog" aria-modal="true" aria-label="Agente revisor" onclick="if(event.target===this)dbtClose()"><div class="k-sheet" id="k-debate-sheet" style="max-width:640px"></div></div>
<div id="app">
  <div id="top" class="panel">
    <div class="panel-head" onclick="togglePanel('top')" title="Gestión de modelos, motor y servidor">
      <span>🧠 Modelos y motor</span>
      <span class="tb-pill" id="tb-head-srv"><span class="dot" id="tb-head-dot"></span><span id="tb-head-srv-t">…</span></span>
      <span class="tb-pill" id="tb-head-model">—</span>
      <span class="tb-pill" id="tb-head-job" style="display:none"></span>
      <progress id="tb-head-bar" max="1000" aria-label="Progreso"></progress>
      <button type="button" class="btn sm" id="tb-store-btn" title="Servidores MCP y modelos para instalar" onclick="event.stopPropagation();storeOpen()"><span class="ico-store" aria-hidden="true"></span> Tienda</button>
      <span class="tb-pill new" id="tb-head-cat" style="display:none;cursor:pointer" role="button" tabindex="0" title="Abrir la Tienda" onclick="event.stopPropagation();storeOpen()" onkeydown="if(event.key==='Enter'){event.stopPropagation();storeOpen()}"></span>
      <span class="tb-pill" id="tb-head-keep" style="display:none" title="Mientras este servidor lo pida, KASAII no se apaga aunque cierres las pestañas (el motor sí se duerme). ⏻ Apagar lo apaga todo igualmente."></span>
      <button type="button" class="btn sm primary" id="tb-update-btn" style="display:none;margin-left:auto" onclick="event.stopPropagation();admUpdate()"></button>
      <button type="button" class="btn sm danger" id="tb-off-btn" style="margin-left:auto" title="Apagar KASAII: motor, servidores MCP y WebUI" onclick="event.stopPropagation();admShutdown()">⏻ Apagar</button>
      <span class="chev" id="chev-top">▾</span>
    </div>
    <div class="panel-body">
      <div id="tb-unavailable" class="tb-card tb-warn" style="display:none"></div>
      <div id="tb-main">
        <div id="tb-job" class="tb-job" style="display:none">
          <div class="tb-row" style="margin:0 0 6px"><strong id="tb-job-title"></strong><span class="tb-hint" id="tb-job-state"></span>
            <span style="margin-left:auto" class="tb-hint" id="tb-job-prog-t"></span>
            <button type="button" class="btn danger sm" id="tb-job-cancel" onclick="admCancel()">Cancelar</button>
            <button type="button" class="btn sm" id="tb-job-close" onclick="admHideJob()">Ocultar</button></div>
          <progress id="tb-job-prog" max="1000"></progress>
          <details id="tb-log-wrap"><summary class="tb-hint" style="cursor:pointer">Registro</summary><pre class="tb-log" id="tb-log"></pre></details>
        </div>

        <div id="tb-progs" class="prog-card" style="display:none"></div>
        <div class="tb-grid">
          <div class="tb-card">
            <h4>Servidor (llama-server)</h4>
            <div class="tb-big"><span class="dot" id="tb-srv-dot"></span><span id="tb-srv-t">—</span></div>
            <div class="tb-sub" id="tb-srv-sub"></div>
            <div class="tb-actions">
              <button type="button" class="btn primary" id="tb-srv-start" onclick="admSrv('start')">▶ Iniciar</button>
              <button type="button" class="btn" id="tb-srv-restart" onclick="admSrv('restart')">↻ Reiniciar</button>
              <button type="button" class="btn danger" id="tb-srv-stop" onclick="admSrv('stop')">■ Detener</button>
            </div>
          </div>
          <div class="tb-card">
            <h4>Modelo activo</h4>
            <div class="tb-big" id="tb-act-t">—</div>
            <div class="tb-sub" id="tb-act-sub"></div>
            <div class="tb-actions" id="tb-act-actions"></div>
          </div>
          <div class="tb-card">
            <h4>Motor llama.cpp</h4>
            <div class="tb-big" id="tb-eng-t">—</div>
            <div class="tb-sub" id="tb-eng-sub"></div>
            <div class="tb-actions" id="tb-eng-actions"></div>
          </div>
        </div>

        <div class="tb-card" style="margin-bottom:14px">
          <h4>Modelos</h4>
          <div style="overflow-x:auto"><table class="tb-table">
            <thead><tr><th></th><th>Modelo</th><th>Alias API</th><th>Tamaño</th><th>Estado</th><th>Notas</th><th></th></tr></thead>
            <tbody id="tb-models"></tbody></table></div>
          <h4 style="margin-top:14px">Añadir modelo ternario (GGUF TQ1_0 / TQ2_0 / Q2_0)</h4>
          <div class="tb-row">
            <input type="text" id="tb-add-src" placeholder="https://huggingface.co/org/repo/blob/main/modelo-TQ2_0.gguf · hf://org/repo/f.gguf · /ruta/local.gguf"/>
            <input type="text" id="tb-add-alias" placeholder="alias en la API (opcional)" style="flex:0 1 200px;min-width:140px"/>
          </div>
          <div class="tb-row">
            <label><input type="checkbox" id="tb-add-use" checked/> usarlo como activo</label>
            <label title="Registrar aunque no tenga tensores TQ1_0/TQ2_0/Q2_0"><input type="checkbox" id="tb-add-any"/> permitir no ternario</label>
            <button type="button" class="btn primary" onclick="admAdd()">＋ Añadir</button>
            <span class="tb-hint">Se descarga en IA/Modelos y se analiza la cabecera GGUF. Repos privados: variable HF_TOKEN.</span>
          </div>
        </div>

        <div class="tb-grid">
          <div class="tb-card" style="grid-column:span 2;min-width:0">
            <h4>Parámetros del servidor</h4>
            <div class="tb-form" id="tb-set"></div>
            <div class="tb-row" style="margin-top:10px">
              <button type="button" class="btn primary" onclick="admSave(true)">Guardar y reiniciar</button>
              <button type="button" class="btn" onclick="admSave(false)">Guardar</button>
              <button type="button" class="btn" onclick="admLoad(true)">Descartar cambios</button>
              <span class="tb-hint" id="tb-set-msg">Los cambios se aplican al reiniciar el motor. Temp y contexto del chat están en ⚙️ (derecha).</span>
            </div>
          </div>
          <div class="tb-card">
            <h4>Instalación del motor</h4>
            <div class="tb-radio" id="tb-eng-method"></div>
            <div class="tb-row"><span class="tb-hint">Código (compilar)</span>
              <select id="tb-eng-repo"><option value="upstream">upstream (ggml-org)</option><option value="deepgrove">deepgrove (fork)</option></select></div>
            <div class="tb-row"><input type="text" id="tb-eng-ver" placeholder="versión fija (opcional): b7400 · SHA · rama"/></div>
            <div class="tb-row"><button type="button" class="btn" onclick="admEngine()">⬇ Instalar / actualizar motor</button></div>
            <div class="tb-hint" id="tb-sys" style="margin-top:12px"></div>
          </div>
        </div>

        <div id="tb-bg" class="tb-card tb-warn" style="display:none;margin-bottom:14px"></div>

        <div class="tb-grid">
          <div class="tb-card" style="grid-column:span 2;min-width:0">
            <h4>Servidores MCP <span class="tb-hint" id="tb-mcp-root"></span></h4>
            <div style="overflow-x:auto"><table class="tb-table">
              <thead><tr><th>Servidor</th><th>Estado</th><th>URL</th><th></th></tr></thead>
              <tbody id="tb-mcp"></tbody></table></div>
            <div class="tb-row" style="margin-top:8px">
              <button type="button" class="btn sm" onclick="admMcp('start')">▶ Arrancar todos</button>
              <button type="button" class="btn sm" onclick="admMcp('stop')">■ Parar los de KASAII</button>
              <span class="tb-hint" data-i18n-html>Se arrancan solos al abrir KASAII con su <code>start-*.sh</code> / <code>.bat</code> y se paran al apagarlo.</span>
            </div>
          </div>
          <div class="tb-card" style="grid-column:1/-1;min-width:0" id="tb-cat-card">
            <h4>🧩 Servidores MCP para instalar <span class="tb-hint" id="tb-cat-src"></span>
              <button type="button" class="btn sm primary" style="margin-left:auto" onclick="storeOpen()"><span class="ico-store" aria-hidden="true"></span> Abrir la tienda</button>
              <button type="button" class="btn sm" onclick="admCatRefresh()" id="tb-cat-refresh">↻ Comprobar novedades</button></h4>
            <div class="tb-sub" id="tb-cat-msg"></div>
            <div class="tb-sub" id="tb-upd" style="margin-top:10px"></div>
          </div>
          <div class="tb-card">
            <h4>Sesión</h4>
            <div class="tb-form" id="tb-ses-form" style="grid-template-columns:1fr"></div>
            <div class="tb-sub" id="tb-ses-t" style="margin:8px 0"></div>
            <div class="tb-actions">
              <button type="button" class="btn primary sm" onclick="admSave(false)">Guardar</button>
              <button type="button" class="btn sm" id="tb-shortcuts" onclick="admShortcuts()">Crear iconos</button>
              <label class="tb-hint" id="tb-autostart-l" style="display:none;align-items:center;gap:6px;cursor:pointer" title="Arranca KASAII y sus servidores MCP sin abrir el navegador; el modelo se carga con la primera pregunta. Útil para preguntar desde el móvil (Delta Chat)."><input type="checkbox" id="tb-autostart" onchange="admAutostart(this.checked)"> <span data-i18n>Abrir KASAII al iniciar sesión</span></label>
              <button type="button" class="btn danger sm" onclick="admShutdown()">⏻ Apagar KASAII</button>
            </div>
          </div>
          <div class="tb-card" id="tb-lan-card">
            <h4>🌐 Modelo en la red de casa</h4>
            <div class="tb-sub" style="margin-bottom:8px">Otros equipos de tu casa pueden usar el modelo en uso con cualquier programa compatible con la API de OpenAI (por ejemplo Open WebUI o un editor de código), con una clave. La WebUI y los servidores MCP siguen solo en este equipo.</div>
            <label style="display:flex;align-items:center;gap:8px;cursor:pointer;margin-bottom:8px"><input type="checkbox" id="tb-lan-on" onchange="lanToggle(this.checked)"> <strong>Ofrecer el modelo en la red</strong></label>
            <div id="tb-lan-body"></div>
          </div>
        </div>
      </div>
    </div>
  </div>
  <div id="hist" class="panel">
    <div class="panel-head" onclick="togglePanel('hist')" title="Conversaciones"><span>🗂️</span><span class="hname">Conversaciones</span><span class="chev" id="chev-hist">◂</span></div>
    <div class="panel-body"><div id="hist-list" class="muted">—</div></div>
  </div>
  <div id="left" class="panel">
    <div class="panel-head" onclick="togglePanel('left')"><span id="apps-head" title="Interfaces de los servidores MCP" aria-label="Interfaces de los servidores MCP">🧩</span><span class="chev" id="chev-left">▸</span></div>
    <div class="panel-body"><div class="apps-wrap">
      <div class="apps-tabs" id="apps-tabs" role="tablist" aria-label="Interfaces de los servidores MCP"></div>
      <div id="apps-msg" class="apps-msg" style="display:none"></div>
      <iframe id="apps-frame" title="Interfaz del servidor MCP" referrerpolicy="no-referrer"></iframe>
    </div></div>
  </div>
  <section id="center">
    <div style="display:flex;align-items:center;gap:8px;padding:8px 14px;border-bottom:1px solid var(--border);background:var(--bg2);font-size:13px">
      <span class="k-logo" title="KASAII — Casa · IA · Interfaz"><svg viewBox="0 0 64 64" aria-hidden="true"><g transform="translate(-5 -4.5) scale(0.172)" class="k-ink"><path d="M70,392 C92,300 112,236 140,196 L236,196 C262,236 290,300 318,392 Z"/><path d="M152,196 L224,196 L214,176 L162,176 Z"/><path d="M40,170 L188,92 L336,170 Q188,196 40,170 Z"/><path d="M188,92 L198,97 L188,74 L178,97 Z"/></g><path class="k-shu" d="M33,63 Q44,30 63,1 Q53,38 33,63 Z"/></svg><span>KAS<span class="k-ai">AI</span>I</span></span>
      <span class="pill" id="model-pill" onclick="togglePanel('top')" title="Modelos y motor">maple-preview</span>
      <span class="pill" id="mcp-count">0 MCP</span>
      <span class="pill" id="apps-pill" style="cursor:pointer" onclick="appsPillClick(event)" title="Biblioteca RAG y otras interfaces de los servidores MCP">📚 RAG</span>
      <button type="button" class="btn" id="map-btn" onclick="toggleMapPane()" title="Mostrar/ocultar el mapa">🗺️ Mapa</button>
      <span style="margin-left:auto;color:var(--muted)" id="stats-live">—</span>
      <button type="button" class="btn" id="chat-menu-top" onclick="event.stopPropagation();chatMenu(this,null)" title="Copiar, exportar o borrar esta conversación">☰</button>
      <button type="button" class="btn" id="new-chat" onclick="newChat()" title="Empezar una conversación nueva">＋ Nuevo chat</button>
    </div>
    <div id="cbody"><div id="chatcol">
    <template id="empty-tpl"><div class="empty k-empty"><svg class="k-hero" viewBox="0 0 800 400" role="img" aria-label="Un ronin con sombrero kasa parte en dos las torres de un centro de datos">
<path class="k-line" d="M0,384 L800,384"/>
<g class="k-tower"><polygon points="420,380 476,380 476,166 420,186"/><polygon points="488,380 558,380 558,136 488,162"/><polygon points="570,380 626,380 626,111 570,132"/><polygon points="638,380 716,380 716,79 638,107"/><polygon points="728,380 780,380 780,55 728,74"/><g transform="translate(16,-15)"><polygon points="420,150 476,150 476,166 420,186"/><polygon points="488,112 558,112 558,136 488,162"/><polygon points="570,96 626,96 626,111 570,132"/><polygon points="638,52 716,52 716,79 638,107"/><polygon points="728,20 780,20 780,55 728,74"/></g></g>
<g class="k-win"><rect class="n" x="442" y="182"/><rect class="n" x="455" y="182"/><rect class="n" x="429" y="200"/><rect class="n" x="442" y="200"/><rect class="n" x="455" y="200"/><rect class="n" x="429" y="218"/><rect class="n" x="442" y="218"/><rect class="n" x="455" y="218"/><rect class="n" x="429" y="236"/><rect class="f" x="442" y="236"/><rect class="n" x="455" y="236"/><rect class="n" x="429" y="254"/><rect class="f" x="442" y="254"/><rect class="f" x="455" y="254"/><rect class="f" x="429" y="272"/><rect class="n" x="442" y="272"/><rect class="f" x="455" y="272"/><rect class="n" x="429" y="290"/><rect class="f" x="442" y="290"/><rect class="n" x="455" y="290"/><rect class="n" x="429" y="308"/><rect class="n" x="442" y="308"/><rect class="n" x="455" y="308"/><rect class="f" x="429" y="326"/><rect class="n" x="442" y="326"/><rect class="f" x="455" y="326"/><rect class="f" x="429" y="344"/><rect class="n" x="442" y="344"/><rect class="n" x="455" y="344"/><rect class="n" x="429" y="362"/><rect class="n" x="442" y="362"/><rect class="n" x="455" y="362"/><rect class="f" x="549" y="144"/><rect class="n" x="497" y="162"/><rect class="f" x="510" y="162"/><rect class="f" x="523" y="162"/><rect class="n" x="536" y="162"/><rect class="f" x="549" y="162"/><rect class="n" x="497" y="180"/><rect class="n" x="510" y="180"/><rect class="f" x="523" y="180"/><rect class="n" x="536" y="180"/><rect class="n" x="549" y="180"/><rect class="n" x="497" y="198"/><rect class="f" x="510" y="198"/><rect class="f" x="523" y="198"/><rect class="f" x="536" y="198"/><rect class="f" x="549" y="198"/><rect class="n" x="497" y="216"/><rect class="f" x="510" y="216"/><rect class="f" x="523" y="216"/><rect class="f" x="536" y="216"/><rect class="n" x="549" y="216"/><rect class="f" x="497" y="234"/><rect class="f" x="510" y="234"/><rect class="n" x="523" y="234"/><rect class="f" x="536" y="234"/><rect class="n" x="549" y="234"/><rect class="f" x="497" y="252"/><rect class="f" x="510" y="252"/><rect class="f" x="523" y="252"/><rect class="f" x="536" y="252"/><rect class="n" x="549" y="252"/><rect class="n" x="497" y="270"/><rect class="f" x="510" y="270"/><rect class="n" x="523" y="270"/><rect class="n" x="536" y="270"/><rect class="n" x="549" y="270"/><rect class="n" x="497" y="288"/><rect class="n" x="510" y="288"/><rect class="f" x="523" y="288"/><rect class="n" x="536" y="288"/><rect class="n" x="549" y="288"/><rect class="n" x="497" y="306"/><rect class="f" x="510" y="306"/><rect class="n" x="523" y="306"/><rect class="n" x="536" y="306"/><rect class="n" x="549" y="306"/><rect class="f" x="497" y="324"/><rect class="f" x="510" y="324"/><rect class="f" x="523" y="324"/><rect class="n" x="536" y="324"/><rect class="n" x="549" y="324"/><rect class="n" x="497" y="342"/><rect class="f" x="510" y="342"/><rect class="f" x="523" y="342"/><rect class="n" x="536" y="342"/><rect class="n" x="549" y="342"/><rect class="n" x="497" y="360"/><rect class="n" x="510" y="360"/><rect class="n" x="523" y="360"/><rect class="f" x="536" y="360"/><rect class="n" x="549" y="360"/><rect class="f" x="592" y="128"/><rect class="f" x="605" y="128"/><rect class="n" x="579" y="146"/><rect class="f" x="592" y="146"/><rect class="f" x="605" y="146"/><rect class="n" x="579" y="164"/><rect class="f" x="592" y="164"/><rect class="f" x="605" y="164"/><rect class="f" x="579" y="182"/><rect class="f" x="592" y="182"/><rect class="n" x="605" y="182"/><rect class="n" x="579" y="200"/><rect class="n" x="592" y="200"/><rect class="f" x="605" y="200"/><rect class="n" x="579" y="218"/><rect class="n" x="592" y="218"/><rect class="n" x="605" y="218"/><rect class="n" x="579" y="236"/><rect class="n" x="592" y="236"/><rect class="n" x="605" y="236"/><rect class="n" x="579" y="254"/><rect class="n" x="592" y="254"/><rect class="n" x="605" y="254"/><rect class="n" x="579" y="272"/><rect class="n" x="592" y="272"/><rect class="f" x="605" y="272"/><rect class="f" x="579" y="290"/><rect class="n" x="592" y="290"/><rect class="n" x="605" y="290"/><rect class="n" x="579" y="308"/><rect class="n" x="592" y="308"/><rect class="n" x="605" y="308"/><rect class="f" x="579" y="326"/><rect class="f" x="592" y="326"/><rect class="n" x="605" y="326"/><rect class="n" x="579" y="344"/><rect class="n" x="592" y="344"/><rect class="n" x="605" y="344"/><rect class="n" x="579" y="362"/><rect class="n" x="592" y="362"/><rect class="f" x="605" y="362"/><rect class="n" x="660" y="102"/><rect class="n" x="673" y="102"/><rect class="n" x="686" y="102"/><rect class="f" x="699" y="102"/><rect class="n" x="647" y="120"/><rect class="f" x="660" y="120"/><rect class="n" x="673" y="120"/><rect class="n" x="686" y="120"/><rect class="f" x="699" y="120"/><rect class="f" x="647" y="138"/><rect class="f" x="660" y="138"/><rect class="f" x="673" y="138"/><rect class="f" x="686" y="138"/><rect class="f" x="699" y="138"/><rect class="n" x="647" y="156"/><rect class="n" x="660" y="156"/><rect class="n" x="673" y="156"/><rect class="n" x="686" y="156"/><rect class="n" x="699" y="156"/><rect class="n" x="647" y="174"/><rect class="n" x="660" y="174"/><rect class="f" x="673" y="174"/><rect class="f" x="686" y="174"/><rect class="n" x="699" y="174"/><rect class="f" x="647" y="192"/><rect class="f" x="660" y="192"/><rect class="f" x="673" y="192"/><rect class="n" x="686" y="192"/><rect class="n" x="699" y="192"/><rect class="n" x="647" y="210"/><rect class="n" x="660" y="210"/><rect class="n" x="673" y="210"/><rect class="f" x="686" y="210"/><rect class="f" x="699" y="210"/><rect class="f" x="647" y="228"/><rect class="n" x="660" y="228"/><rect class="f" x="673" y="228"/><rect class="f" x="686" y="228"/><rect class="n" x="699" y="228"/><rect class="f" x="647" y="246"/><rect class="f" x="660" y="246"/><rect class="f" x="673" y="246"/><rect class="f" x="686" y="246"/><rect class="n" x="699" y="246"/><rect class="n" x="647" y="264"/><rect class="f" x="660" y="264"/><rect class="n" x="673" y="264"/><rect class="f" x="686" y="264"/><rect class="f" x="699" y="264"/><rect class="n" x="647" y="282"/><rect class="n" x="660" y="282"/><rect class="f" x="673" y="282"/><rect class="f" x="686" y="282"/><rect class="n" x="699" y="282"/><rect class="n" x="647" y="300"/><rect class="n" x="660" y="300"/><rect class="f" x="673" y="300"/><rect class="f" x="686" y="300"/><rect class="n" x="699" y="300"/><rect class="f" x="647" y="318"/><rect class="f" x="660" y="318"/><rect class="f" x="673" y="318"/><rect class="n" x="686" y="318"/><rect class="n" x="699" y="318"/><rect class="n" x="647" y="336"/><rect class="n" x="660" y="336"/><rect class="f" x="673" y="336"/><rect class="f" x="686" y="336"/><rect class="n" x="699" y="336"/><rect class="f" x="647" y="354"/><rect class="n" x="660" y="354"/><rect class="f" x="673" y="354"/><rect class="f" x="686" y="354"/><rect class="n" x="699" y="354"/><rect class="f" x="750" y="70"/><rect class="n" x="763" y="70"/><rect class="n" x="737" y="88"/><rect class="f" x="750" y="88"/><rect class="f" x="763" y="88"/><rect class="n" x="737" y="106"/><rect class="f" x="750" y="106"/><rect class="n" x="763" y="106"/><rect class="n" x="737" y="124"/><rect class="n" x="750" y="124"/><rect class="n" x="763" y="124"/><rect class="n" x="737" y="142"/><rect class="n" x="750" y="142"/><rect class="n" x="763" y="142"/><rect class="f" x="737" y="160"/><rect class="n" x="750" y="160"/><rect class="n" x="763" y="160"/><rect class="f" x="737" y="178"/><rect class="f" x="750" y="178"/><rect class="n" x="763" y="178"/><rect class="n" x="737" y="196"/><rect class="f" x="750" y="196"/><rect class="f" x="763" y="196"/><rect class="n" x="737" y="214"/><rect class="f" x="750" y="214"/><rect class="n" x="763" y="214"/><rect class="n" x="737" y="232"/><rect class="f" x="750" y="232"/><rect class="n" x="763" y="232"/><rect class="f" x="737" y="250"/><rect class="f" x="750" y="250"/><rect class="f" x="763" y="250"/><rect class="n" x="737" y="268"/><rect class="f" x="750" y="268"/><rect class="n" x="763" y="268"/><rect class="n" x="737" y="286"/><rect class="f" x="750" y="286"/><rect class="n" x="763" y="286"/><rect class="n" x="737" y="304"/><rect class="n" x="750" y="304"/><rect class="f" x="763" y="304"/><rect class="f" x="737" y="322"/><rect class="f" x="750" y="322"/><rect class="f" x="763" y="322"/><rect class="n" x="737" y="340"/><rect class="f" x="750" y="340"/><rect class="f" x="763" y="340"/><rect class="f" x="737" y="358"/><rect class="n" x="750" y="358"/><rect class="n" x="763" y="358"/><g transform="translate(16,-15)"><rect class="n" x="429" y="164"/><rect class="n" x="442" y="164"/><rect class="f" x="455" y="164"/><rect class="f" x="497" y="126"/><rect class="n" x="510" y="126"/><rect class="n" x="523" y="126"/><rect class="f" x="536" y="126"/><rect class="n" x="549" y="126"/><rect class="n" x="497" y="144"/><rect class="f" x="510" y="144"/><rect class="n" x="579" y="110"/><rect class="n" x="592" y="110"/><rect class="n" x="605" y="110"/><rect class="n" x="647" y="66"/><rect class="n" x="660" y="66"/><rect class="f" x="673" y="66"/><rect class="n" x="686" y="66"/><rect class="n" x="699" y="66"/><rect class="n" x="647" y="84"/><rect class="n" x="660" y="84"/><rect class="n" x="673" y="84"/><rect class="n" x="737" y="34"/><rect class="n" x="750" y="34"/><rect class="n" x="763" y="34"/><rect class="f" x="737" y="52"/><rect class="n" x="750" y="52"/><rect class="n" x="763" y="52"/></g></g>
<g transform="translate(10,0)">
<g class="k-ink"><path d="M70,392 C92,300 112,236 140,196 L236,196 C262,236 290,300 318,392 Z"/><path d="M152,196 L224,196 L214,176 L162,176 Z"/><path d="M40,170 L188,92 L336,170 Q188,196 40,170 Z"/><path d="M188,92 L196,96 L188,80 L180,96 Z"/>
<path d="M232,252 C258,246 280,238 298,228" fill="none" stroke-width="22" stroke-linecap="round" class="k-arm"/></g>
<g transform="rotate(-20 300 224)"><rect class="k-ink" x="268" y="219" width="40" height="10" rx="3"/><ellipse class="k-ink" cx="310" cy="224" rx="4" ry="12"/><path class="k-blade" d="M314,220 L400,218 Q414,222 400,229 L314,228 Z"/></g>
</g>
<path class="k-shu" d="M408,198 Q596,96 800,38 Q622,140 408,198 Z"/>
</svg><p class="k-word">KAS<span class="k-ai">AI</span>I</p><p class="k-tag">Tu IA en casa. Ligera, rápida y tuya.</p></div></template>
    <div id="messages"><div class="empty k-empty"><svg class="k-hero" viewBox="0 0 800 400" role="img" aria-label="Un ronin con sombrero kasa parte en dos las torres de un centro de datos">
<path class="k-line" d="M0,384 L800,384"/>
<g class="k-tower"><polygon points="420,380 476,380 476,166 420,186"/><polygon points="488,380 558,380 558,136 488,162"/><polygon points="570,380 626,380 626,111 570,132"/><polygon points="638,380 716,380 716,79 638,107"/><polygon points="728,380 780,380 780,55 728,74"/><g transform="translate(16,-15)"><polygon points="420,150 476,150 476,166 420,186"/><polygon points="488,112 558,112 558,136 488,162"/><polygon points="570,96 626,96 626,111 570,132"/><polygon points="638,52 716,52 716,79 638,107"/><polygon points="728,20 780,20 780,55 728,74"/></g></g>
<g class="k-win"><rect class="n" x="442" y="182"/><rect class="n" x="455" y="182"/><rect class="n" x="429" y="200"/><rect class="n" x="442" y="200"/><rect class="n" x="455" y="200"/><rect class="n" x="429" y="218"/><rect class="n" x="442" y="218"/><rect class="n" x="455" y="218"/><rect class="n" x="429" y="236"/><rect class="f" x="442" y="236"/><rect class="n" x="455" y="236"/><rect class="n" x="429" y="254"/><rect class="f" x="442" y="254"/><rect class="f" x="455" y="254"/><rect class="f" x="429" y="272"/><rect class="n" x="442" y="272"/><rect class="f" x="455" y="272"/><rect class="n" x="429" y="290"/><rect class="f" x="442" y="290"/><rect class="n" x="455" y="290"/><rect class="n" x="429" y="308"/><rect class="n" x="442" y="308"/><rect class="n" x="455" y="308"/><rect class="f" x="429" y="326"/><rect class="n" x="442" y="326"/><rect class="f" x="455" y="326"/><rect class="f" x="429" y="344"/><rect class="n" x="442" y="344"/><rect class="n" x="455" y="344"/><rect class="n" x="429" y="362"/><rect class="n" x="442" y="362"/><rect class="n" x="455" y="362"/><rect class="f" x="549" y="144"/><rect class="n" x="497" y="162"/><rect class="f" x="510" y="162"/><rect class="f" x="523" y="162"/><rect class="n" x="536" y="162"/><rect class="f" x="549" y="162"/><rect class="n" x="497" y="180"/><rect class="n" x="510" y="180"/><rect class="f" x="523" y="180"/><rect class="n" x="536" y="180"/><rect class="n" x="549" y="180"/><rect class="n" x="497" y="198"/><rect class="f" x="510" y="198"/><rect class="f" x="523" y="198"/><rect class="f" x="536" y="198"/><rect class="f" x="549" y="198"/><rect class="n" x="497" y="216"/><rect class="f" x="510" y="216"/><rect class="f" x="523" y="216"/><rect class="f" x="536" y="216"/><rect class="n" x="549" y="216"/><rect class="f" x="497" y="234"/><rect class="f" x="510" y="234"/><rect class="n" x="523" y="234"/><rect class="f" x="536" y="234"/><rect class="n" x="549" y="234"/><rect class="f" x="497" y="252"/><rect class="f" x="510" y="252"/><rect class="f" x="523" y="252"/><rect class="f" x="536" y="252"/><rect class="n" x="549" y="252"/><rect class="n" x="497" y="270"/><rect class="f" x="510" y="270"/><rect class="n" x="523" y="270"/><rect class="n" x="536" y="270"/><rect class="n" x="549" y="270"/><rect class="n" x="497" y="288"/><rect class="n" x="510" y="288"/><rect class="f" x="523" y="288"/><rect class="n" x="536" y="288"/><rect class="n" x="549" y="288"/><rect class="n" x="497" y="306"/><rect class="f" x="510" y="306"/><rect class="n" x="523" y="306"/><rect class="n" x="536" y="306"/><rect class="n" x="549" y="306"/><rect class="f" x="497" y="324"/><rect class="f" x="510" y="324"/><rect class="f" x="523" y="324"/><rect class="n" x="536" y="324"/><rect class="n" x="549" y="324"/><rect class="n" x="497" y="342"/><rect class="f" x="510" y="342"/><rect class="f" x="523" y="342"/><rect class="n" x="536" y="342"/><rect class="n" x="549" y="342"/><rect class="n" x="497" y="360"/><rect class="n" x="510" y="360"/><rect class="n" x="523" y="360"/><rect class="f" x="536" y="360"/><rect class="n" x="549" y="360"/><rect class="f" x="592" y="128"/><rect class="f" x="605" y="128"/><rect class="n" x="579" y="146"/><rect class="f" x="592" y="146"/><rect class="f" x="605" y="146"/><rect class="n" x="579" y="164"/><rect class="f" x="592" y="164"/><rect class="f" x="605" y="164"/><rect class="f" x="579" y="182"/><rect class="f" x="592" y="182"/><rect class="n" x="605" y="182"/><rect class="n" x="579" y="200"/><rect class="n" x="592" y="200"/><rect class="f" x="605" y="200"/><rect class="n" x="579" y="218"/><rect class="n" x="592" y="218"/><rect class="n" x="605" y="218"/><rect class="n" x="579" y="236"/><rect class="n" x="592" y="236"/><rect class="n" x="605" y="236"/><rect class="n" x="579" y="254"/><rect class="n" x="592" y="254"/><rect class="n" x="605" y="254"/><rect class="n" x="579" y="272"/><rect class="n" x="592" y="272"/><rect class="f" x="605" y="272"/><rect class="f" x="579" y="290"/><rect class="n" x="592" y="290"/><rect class="n" x="605" y="290"/><rect class="n" x="579" y="308"/><rect class="n" x="592" y="308"/><rect class="n" x="605" y="308"/><rect class="f" x="579" y="326"/><rect class="f" x="592" y="326"/><rect class="n" x="605" y="326"/><rect class="n" x="579" y="344"/><rect class="n" x="592" y="344"/><rect class="n" x="605" y="344"/><rect class="n" x="579" y="362"/><rect class="n" x="592" y="362"/><rect class="f" x="605" y="362"/><rect class="n" x="660" y="102"/><rect class="n" x="673" y="102"/><rect class="n" x="686" y="102"/><rect class="f" x="699" y="102"/><rect class="n" x="647" y="120"/><rect class="f" x="660" y="120"/><rect class="n" x="673" y="120"/><rect class="n" x="686" y="120"/><rect class="f" x="699" y="120"/><rect class="f" x="647" y="138"/><rect class="f" x="660" y="138"/><rect class="f" x="673" y="138"/><rect class="f" x="686" y="138"/><rect class="f" x="699" y="138"/><rect class="n" x="647" y="156"/><rect class="n" x="660" y="156"/><rect class="n" x="673" y="156"/><rect class="n" x="686" y="156"/><rect class="n" x="699" y="156"/><rect class="n" x="647" y="174"/><rect class="n" x="660" y="174"/><rect class="f" x="673" y="174"/><rect class="f" x="686" y="174"/><rect class="n" x="699" y="174"/><rect class="f" x="647" y="192"/><rect class="f" x="660" y="192"/><rect class="f" x="673" y="192"/><rect class="n" x="686" y="192"/><rect class="n" x="699" y="192"/><rect class="n" x="647" y="210"/><rect class="n" x="660" y="210"/><rect class="n" x="673" y="210"/><rect class="f" x="686" y="210"/><rect class="f" x="699" y="210"/><rect class="f" x="647" y="228"/><rect class="n" x="660" y="228"/><rect class="f" x="673" y="228"/><rect class="f" x="686" y="228"/><rect class="n" x="699" y="228"/><rect class="f" x="647" y="246"/><rect class="f" x="660" y="246"/><rect class="f" x="673" y="246"/><rect class="f" x="686" y="246"/><rect class="n" x="699" y="246"/><rect class="n" x="647" y="264"/><rect class="f" x="660" y="264"/><rect class="n" x="673" y="264"/><rect class="f" x="686" y="264"/><rect class="f" x="699" y="264"/><rect class="n" x="647" y="282"/><rect class="n" x="660" y="282"/><rect class="f" x="673" y="282"/><rect class="f" x="686" y="282"/><rect class="n" x="699" y="282"/><rect class="n" x="647" y="300"/><rect class="n" x="660" y="300"/><rect class="f" x="673" y="300"/><rect class="f" x="686" y="300"/><rect class="n" x="699" y="300"/><rect class="f" x="647" y="318"/><rect class="f" x="660" y="318"/><rect class="f" x="673" y="318"/><rect class="n" x="686" y="318"/><rect class="n" x="699" y="318"/><rect class="n" x="647" y="336"/><rect class="n" x="660" y="336"/><rect class="f" x="673" y="336"/><rect class="f" x="686" y="336"/><rect class="n" x="699" y="336"/><rect class="f" x="647" y="354"/><rect class="n" x="660" y="354"/><rect class="f" x="673" y="354"/><rect class="f" x="686" y="354"/><rect class="n" x="699" y="354"/><rect class="f" x="750" y="70"/><rect class="n" x="763" y="70"/><rect class="n" x="737" y="88"/><rect class="f" x="750" y="88"/><rect class="f" x="763" y="88"/><rect class="n" x="737" y="106"/><rect class="f" x="750" y="106"/><rect class="n" x="763" y="106"/><rect class="n" x="737" y="124"/><rect class="n" x="750" y="124"/><rect class="n" x="763" y="124"/><rect class="n" x="737" y="142"/><rect class="n" x="750" y="142"/><rect class="n" x="763" y="142"/><rect class="f" x="737" y="160"/><rect class="n" x="750" y="160"/><rect class="n" x="763" y="160"/><rect class="f" x="737" y="178"/><rect class="f" x="750" y="178"/><rect class="n" x="763" y="178"/><rect class="n" x="737" y="196"/><rect class="f" x="750" y="196"/><rect class="f" x="763" y="196"/><rect class="n" x="737" y="214"/><rect class="f" x="750" y="214"/><rect class="n" x="763" y="214"/><rect class="n" x="737" y="232"/><rect class="f" x="750" y="232"/><rect class="n" x="763" y="232"/><rect class="f" x="737" y="250"/><rect class="f" x="750" y="250"/><rect class="f" x="763" y="250"/><rect class="n" x="737" y="268"/><rect class="f" x="750" y="268"/><rect class="n" x="763" y="268"/><rect class="n" x="737" y="286"/><rect class="f" x="750" y="286"/><rect class="n" x="763" y="286"/><rect class="n" x="737" y="304"/><rect class="n" x="750" y="304"/><rect class="f" x="763" y="304"/><rect class="f" x="737" y="322"/><rect class="f" x="750" y="322"/><rect class="f" x="763" y="322"/><rect class="n" x="737" y="340"/><rect class="f" x="750" y="340"/><rect class="f" x="763" y="340"/><rect class="f" x="737" y="358"/><rect class="n" x="750" y="358"/><rect class="n" x="763" y="358"/><g transform="translate(16,-15)"><rect class="n" x="429" y="164"/><rect class="n" x="442" y="164"/><rect class="f" x="455" y="164"/><rect class="f" x="497" y="126"/><rect class="n" x="510" y="126"/><rect class="n" x="523" y="126"/><rect class="f" x="536" y="126"/><rect class="n" x="549" y="126"/><rect class="n" x="497" y="144"/><rect class="f" x="510" y="144"/><rect class="n" x="579" y="110"/><rect class="n" x="592" y="110"/><rect class="n" x="605" y="110"/><rect class="n" x="647" y="66"/><rect class="n" x="660" y="66"/><rect class="f" x="673" y="66"/><rect class="n" x="686" y="66"/><rect class="n" x="699" y="66"/><rect class="n" x="647" y="84"/><rect class="n" x="660" y="84"/><rect class="n" x="673" y="84"/><rect class="n" x="737" y="34"/><rect class="n" x="750" y="34"/><rect class="n" x="763" y="34"/><rect class="f" x="737" y="52"/><rect class="n" x="750" y="52"/><rect class="n" x="763" y="52"/></g></g>
<g transform="translate(10,0)">
<g class="k-ink"><path d="M70,392 C92,300 112,236 140,196 L236,196 C262,236 290,300 318,392 Z"/><path d="M152,196 L224,196 L214,176 L162,176 Z"/><path d="M40,170 L188,92 L336,170 Q188,196 40,170 Z"/><path d="M188,92 L196,96 L188,80 L180,96 Z"/>
<path d="M232,252 C258,246 280,238 298,228" fill="none" stroke-width="22" stroke-linecap="round" class="k-arm"/></g>
<g transform="rotate(-20 300 224)"><rect class="k-ink" x="268" y="219" width="40" height="10" rx="3"/><ellipse class="k-ink" cx="310" cy="224" rx="4" ry="12"/><path class="k-blade" d="M314,220 L400,218 Q414,222 400,229 L314,228 Z"/></g>
</g>
<path class="k-shu" d="M408,198 Q596,96 800,38 Q622,140 408,198 Z"/>
</svg><p class="k-word">KAS<span class="k-ai">AI</span>I</p><p class="k-tag">Tu IA en casa. Ligera, rápida y tuya.</p></div></div>
    <div id="composer">
      <div class="crow">
        <textarea id="input" rows="1" placeholder="Ingrese un mensaje…" onkeydown="onKey(event)"></textarea>
        <button class="send" id="send-btn" onclick="onSendClick()" title="Enviar">↑</button>
      </div>
      <div class="ctools">
        <label class="switch sm" title="Permitir al modelo buscar en internet"><input type="checkbox" id="web-toggle" onchange="updateWebHint();saveCfg()"/><span class="slider"></span></label>
        <span>🌐 Acceso a internet</span><span id="web-hint">desactivado</span>
        <span class="dbt-tools"><label class="switch sm" title="Agente revisor: un segundo modelo revisa las respuestas"><input type="checkbox" id="dbt-toggle" onchange="dbtToggle()"/><span class="slider"></span></label>
          <span>🥊 Agente revisor</span><select id="dbt-recipe" style="display:none" onchange="dbtSave();dbtCheck()" aria-label="Receta de debate"></select></span>
      </div>
    </div></div>
    <aside id="mappane">
      <div id="mp-msg" class="muted"></div>
      <div id="mp-wrap"><button type="button" id="mp-full" class="mp-full" onclick="mapFull()"></button><iframe id="mp-frame" title="Mapa" referrerpolicy="no-referrer"></iframe></div>
    </aside></div>
  </section>
  <div id="right" class="panel">
    <div class="panel-head" onclick="togglePanel('right')"><span>⚙️</span><span class="chev" id="chev-right">◂</span></div>
    <div class="panel-body">
      <h4>Configuración</h4>
      <div class="cfg-row"><span>API <code id="api-url"></code></span></div>
      <div class="cfg-row"><span>IA_DIR <code id="ia-dir"></code></span></div>
      <div class="cfg-row"><label>Temp <input id="temp" onchange="saveCfg()" type="number" min="0" max="2" step="0.1" value="0.6"/></label></div>
      <div class="cfg-row" title="Tamaño de contexto en tokens (K = 1024). Recorta el historial que se envía y se manda a Maple como num_ctx.">
        <span>Contexto</span>
        <button type="button" class="btn" onclick="ctxStep(-1)" title="Reducir a la mitad">½</button>
        <input id="ctx" type="number" min="1000" max="10000000" step="1" value="16384" style="width:92px" onchange="ctxChange()"/>
        <button type="button" class="btn" onclick="ctxStep(1)" title="Doblar">×2</button>
        <span class="pill" id="ctx-k">16K</span></div>
      <div class="cfg-row" title="Límite de lo que piensa el modelo antes de responder. «Según el modelo»: el de su ficha (los modelos ligeros tienen uno), o sin límite.">
        <span>Pensar</span>
        <select id="think" onchange="saveCfg()" style="flex:1;min-width:0">
          <option value="auto">Según el modelo</option>
          <option value="short">Poco (rápido)</option>
          <option value="medium">Normal</option>
          <option value="unlimited">Sin límite (problemas difíciles)</option>
        </select></div>
      <div class="cfg-row" title="Bajo demanda: el modelo solo ve una lista corta y pide la herramienta que necesita. Va más rápido y razona mejor con muchos servidores activos.">
        <span>Herramientas</span>
        <select id="tool-mode" onchange="saveCfg()" style="flex:1;min-width:0">
          <option value="demand">Bajo demanda (recomendado)</option>
          <option value="all">Todas siempre</option>
        </select></div>
      <div class="cfg-row" title="Nombre del icono redondo de tus preguntas. Vacío = el de tu cuenta del sistema.">
        <span>Tu nombre</span>
        <input id="user-name" maxlength="40" style="flex:1;min-width:0" onchange="saveCfg();userNameChanged()"/></div>
      <div class="cfg-row"><span id="status-text">Listo</span> · <span id="last-stats"></span></div>
      <h4>Idioma</h4>
      <div class="cfg-row"><select id="lang-sel" onchange="setLang(this.value)" aria-label="Idioma de la interfaz" style="flex:1;min-width:0"></select></div>
      <div class="muted" id="lang-hint" style="margin:-4px 0 12px;font-size:11px"></div>
      <h4>Tema</h4>
      <div class="cfg-row"><button type="button" class="btn" id="theme-light" onclick="setTheme('light')">☀️ Tema claro</button>
        <button type="button" class="btn primary" id="theme-dark" onclick="setTheme('dark')">🌙 Tema oscuro</button></div>
      <h4>Búsqueda web</h4>
      <div class="cfg-row" style="flex-wrap:nowrap;margin-bottom:4px">
        <input id="web-engine" list="engines" placeholder="duckduckgo" style="flex:1;min-width:0" title="Motor de búsqueda" onchange="saveCfg();updateWebHint()"/>
        <input id="web-n" type="number" min="1" max="20" value="3" style="width:60px" title="Nº de respuestas a considerar" onchange="saveCfg();updateWebHint()"/>
        <datalist id="engines"><option value="duckduckgo"><option value="http://127.0.0.1:8080"><option value="http://127.0.0.1:8080/search?q={q}&format=json"></datalist>
      </div>
      <div class="muted" style="margin-bottom:14px;font-size:11px" data-i18n-html>Motor: escribe solo <code>duckduckgo</code> (sin URL ni clave). Para SearXNG, su URL: <code>http://127.0.0.1:8080</code>. Para otra API JSON: <code>https://host/api?q={q}</code> · Nº de respuestas</div>
      <h4>Servidores MCP</h4>
      <div id="mcp-list"><p class="muted">Cargando…</p></div>
    </div>
  </div>
</div>
<script>
/* ── Localización: el texto en español es la clave; el diccionario del idioma activo viene incrustado ── */
const I18N=/*I18N_DICT*/{}, LANG=document.documentElement.lang||'es';
function tr(s,v){let o=Object.prototype.hasOwnProperty.call(I18N,s)?I18N[s]:s;
  if(v)o=o.replace(/\{(\w+)\}/g,(m,k)=>v[k]!==undefined?v[k]:m);return o}
function tn(n,one,many,v){return tr(new Intl.PluralRules(LANG).select(n)==='one'?one:many,Object.assign({n},v||{}))}
const fmtDT=(d,o)=>{try{return new Date(d).toLocaleString(LANG,o||{dateStyle:'short',timeStyle:'short'})}catch(e){return ''}};
/* Textos fijos del HTML: nodos de texto y atributos cuyo contenido sea una clave; data-i18n-html = el bloque entero */
function i18nDom(root){
  if(LANG==='es')return;
  const norm=s=>s.replace(/\s+/g,' ').trim();
  root.querySelectorAll('[data-i18n-html]').forEach(el=>{const k=norm(el.innerHTML);if(I18N[k])el.innerHTML=I18N[k]});
  const w=document.createTreeWalker(root,NodeFilter.SHOW_TEXT,{acceptNode:n=>n.parentElement&&n.parentElement.closest('script,style,code,pre,[data-i18n-html],#messages .msg')?NodeFilter.FILTER_REJECT:NodeFilter.FILTER_ACCEPT});
  const nodes=[];while(w.nextNode())nodes.push(w.currentNode);
  for(const n of nodes){const k=norm(n.nodeValue);if(k&&I18N[k]){const m=n.nodeValue.match(/^(\s*)[\s\S]*?(\s*)$/);n.nodeValue=m[1]+I18N[k]+m[2]}}
  root.querySelectorAll('[title],[placeholder],[aria-label],[alt]').forEach(el=>{for(const a of ['title','placeholder','aria-label','alt']){const v=el.getAttribute(a);if(v&&I18N[norm(v)])el.setAttribute(a,I18N[norm(v)])}});
  root.querySelectorAll('template').forEach(tp=>i18nDom(tp.content));
}
i18nDom(document);
const state={messages:[],mcp:[],enabled:{},busy:false,open:null,rag:null,hits:[],chatId:null,chatTitle:null,chatCreated:null,chats:[]};
function closeAllPanels(){
  document.getElementById('app').classList.remove('bottom-open','left-open','right-open','hist-open','top-open');
  state.open=null;
  const c={bottom:'▴',left:'▸',right:'◂',hist:'▸',top:'▾'};
  Object.keys(c).forEach(n=>{const e=document.getElementById('chev-'+n);if(e)e.textContent=c[n]});
}
function togglePanel(name){
  if(state.open===name){closeAllPanels();return}
  closeAllPanels();
  document.getElementById('app').classList.add(name+'-open');
  state.open=name;
  document.getElementById('chev-'+name).textContent={bottom:'▾',left:'◂',right:'▸',hist:'◂',top:'▴'}[name];
  if(name==='top') admLoad();
  if(name==='left') appsLoad();
  if(name==='hist') refreshHist();
}
async function api(path,opts){const r=await fetch(path,opts);const ct=r.headers.get('content-type')||'';
  if(ct.includes('json')){const data=await r.json().catch(()=>({}));if(!r.ok)throw new Error(data.error||r.statusText);return data}
  if(!r.ok)throw new Error(r.statusText);return r}
async function loadMeta(){
  const m=await api('/api/meta');
  state.user=m.user||'';if($('user-name'))$('user-name').placeholder=m.user||'';if(m.user&&state.messages.length)renderMessages();
  if(m.lang)renderLang(m.lang);
  document.getElementById('api-url').textContent=m.engine_url;
  document.getElementById('ia-dir').textContent=m.ia_dir;
  document.getElementById('model-pill').textContent=m.model;
}
async function loadMcp(){
  const data=await api('/api/mcp');
  if(data.boot){if(state.boot&&state.boot!==data.boot){location.reload();return}state.boot=data.boot}
  const sig=JSON.stringify((data.servers||[]).map(s=>[s.id,s.url,s.display_name]));
  if(state.mcpSig===sig)return;   // sin cambios: no se repinta (no se pierden las casillas marcadas)
  state.mcpSig=sig;
  state.mcp=data.servers||[];
  const off=new Set(data.off||[]);   // los desactivados se recuerdan (IA/webui/mcp_off.json); uno nuevo empieza activado
  state.mcp.forEach(s=>{if(state.enabled[s.id]===undefined)state.enabled[s.id]=!off.has(s.id)});
  mcpCount();
  renderMcp();
}
function renderMcp(){
  const el=document.getElementById('mcp-list');
  if(!state.mcp.length){el.innerHTML='<p class="muted">'+tr('No hay MCP en {p}',{p:'~/IA/MCP/*/mcp.json'})+'</p>';return}
  el.innerHTML=state.mcp.map(s=>`<div class="mcp-item"><label class="switch"><input type="checkbox" ${state.enabled[s.id]?'checked':''} onchange="toggleMcp(${ja(s.id)},this.checked)"/><span class="slider"></span></label>
    <div><div class="name">${esc(s.display_name||s.name)}</div><div class="desc">${esc(s.description||'')}</div><div class="url">${esc(s.url)}</div></div></div>`).join('');
}
function mcpCount(){document.getElementById('mcp-count').textContent=state.mcp.filter(s=>state.enabled[s.id]).length+'/'+state.mcp.length+' MCP'}
function toggleMcp(id,on){state.enabled[id]=on;mcpCount();
  fetch('/api/mcp/enabled',{method:'POST',headers:{'Content-Type':'application/json','X-Kasaii-Admin':'1'},body:JSON.stringify({id,on})}).catch(()=>{})}
function esc(s){return String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]))}

/* ── Idioma: «Automático» = el del sistema (inglés si no es español, inglés, francés, italiano o alemán) ── */
function renderLang(L){
  const sel=$('lang-sel'),name=c=>(L.choices.find(x=>x.code===c)||{}).name||c;
  const sysName=L.system?(L.choices.some(x=>x.code===L.system)?name(L.system):L.system.toUpperCase()):'?';
  const auto=tr('Automático (sistema: {s} → {u})',{s:sysName,u:name(L.system&&L.choices.some(x=>x.code===L.system)?L.system:'en')});
  sel.innerHTML=`<option value="auto">🌐 ${esc(auto)}</option>`+L.choices.map(c=>`<option value="${c.code}">${c.flag} ${esc(c.name)}</option>`).join('');
  sel.value=L.setting||'auto';
  $('lang-hint').textContent=tr('Se aplica a toda la interfaz y se pasa a los servidores MCP.');
}
async function setLang(v){
  const sel=$('lang-sel');sel.disabled=true;
  try{const r=await fetch('/api/lang',{method:'POST',headers:{'Content-Type':'application/json','X-Kasaii-Admin':'1'},body:JSON.stringify({language:v})});
    const d=await r.json().catch(()=>({}));if(!r.ok)throw new Error(d.error||r.statusText);
    location.reload()}catch(e){sel.disabled=false;alert(e.message||e)}}
/* ── Interfaces propias de los servidores MCP (panel izquierdo: 📚 RAG y los demás) ──
   Cada servidor con «web_url» en su mcp.json trae su interfaz; aquí solo se incrusta.
   Protocolo opcional con la página incrustada (postMessage):
     servidor → KASAII  {type:'kasaii:add-to-chat', cite:'[RAG] informe.pdf · p. 4', text:'…'}
     KASAII → servidor  {type:'kasaii:theme', theme:'dark'|'light'}   (y ?embed=kasaii&theme=… en la URL) */
state.apps=[];state.appSel=null;
async function appsLoad(){
  let d;try{d=await api('/api/apps')}catch(e){return}
  state.apps=d.apps||[];
  if(d.boot){if(state.boot&&state.boot!==d.boot){location.reload();return}state.boot=d.boot}
  const icon=a=>a.icon||(a.key==='rag'?'📚':'🧩');
  // cada nombre abre su propia pestaña del panel (antes todo el botón abría la primera)
  const two=state.apps.length>3;   // muchos servidores: en dos líneas para que se vean todos
  $('apps-pill').classList.toggle('two',two);
  $('apps-pill').innerHTML=state.apps.length?state.apps.map(a=>`<span class="ap-item" data-app="${esc(a.key)}">${a.up?'':'○ '}${esc(icon(a))} ${esc(a.display_name)}</span>`).join(two?'':' · '):'📚 RAG';
  if(!state.apps.some(a=>a.key===state.appSel))state.appSel=state.apps.length?state.apps[0].key:null;
  const sel=state.apps.find(a=>a.key===state.appSel);
  $('apps-head').textContent='🧩';
  $('apps-tabs').innerHTML=state.apps.map(a=>`<button type="button" role="tab" class="apps-tab${a.key===state.appSel?' on':''}" aria-selected="${a.key===state.appSel}" onclick="appsPick(${ja(a.key)})" title="${esc(a.description||a.web_url)}"><span class="dot ${a.up?'ok':''}"></span>${esc(icon(a))} ${esc(a.display_name)}${a.setup?' <span class="setup" title="'+esc(tr('Pendiente de configurar'))+'">⚙</span>':''}</button>`).join('');
  $('apps-tabs').style.display=state.apps.length>1?'':'none';
  appsShow();
}
function appsPick(k){state.appSel=k;appsLoad()}
function appsPillClick(ev){
  const it=ev.target.closest&&ev.target.closest('[data-app]'),k=it&&it.dataset.app;
  if(!k){togglePanel('left');return}
  if(state.open==='left'&&state.appSel===k){togglePanel('left');return}   // la misma pestaña: se cierra
  state.appSel=k;if(state.open!=='left')togglePanel('left');else appsLoad()}
function appUrl(a){const u=new URL(a.web_url);u.searchParams.set('embed','kasaii');if(a.rev)u.searchParams.set('v',a.rev);u.searchParams.set('theme',document.documentElement.dataset.theme||'dark');u.searchParams.set('lang',LANG);return u.href}
function appsShow(){
  const a=state.apps.find(x=>x.key===state.appSel),fr=$('apps-frame'),msg=$('apps-msg');
  const say=h=>{msg.innerHTML=h;msg.style.display='';fr.style.display='none'};
  if(!a)return say(tr('Ningún servidor MCP ofrece interfaz web.')+'<br><span class="muted">'+tr('Un servidor la anuncia con la clave {k} en su {f}.',{k:'<code>web_url</code>',f:'<code>mcp.json</code>'})+'</span>');
  if(!a.up)return say(tr('{name} no está en marcha.',{name:`<strong>${esc(a.display_name)}</strong>`})+`<br><br><button type="button" class="btn primary" onclick="appsStart(${ja(a.key)})">${tr('▶ Arrancar')}</button>`);
  msg.style.display='none';fr.style.display='';
  const href=appUrl(a);
  // la URL incluye el tema: al cambiarlo solo se avisa (postMessage), sin recargar la página incrustada
  const base=href.replace(/([?&])theme=[^&]*/,'$1');
  if((fr.dataset.base||'')!==base){fr.src=href;fr.dataset.src=href;fr.dataset.base=base}
}
async function appsStart(key){
  $('apps-msg').innerHTML='<span class="k-wake"><span class="k-spin"></span>'+tr('Arrancando…')+'</span>';
  try{await admPost('mcp/start',{key})}catch(e){$('apps-msg').innerHTML='<span class="err">'+esc(e.message)+'</span>';return}
  for(let i=0;i<30;i++){await new Promise(r=>setTimeout(r,1000));await appsLoad();const a=state.apps.find(x=>x.key===key);if(a&&a.up)return}
}
function appsTheme(theme){const fr=document.getElementById('apps-frame');try{if(fr&&fr.dataset.src)fr.contentWindow.postMessage({type:'kasaii:theme',theme},new URL(fr.dataset.src).origin)}catch(e){}}
// al cargar cada interfaz incrustada se le recuerda el idioma (además de ?lang= en la URL)
document.getElementById('apps-frame').addEventListener('load',()=>{const fr=$('apps-frame');try{if(fr.dataset.src)fr.contentWindow.postMessage({type:'kasaii:lang',lang:LANG},new URL(fr.dataset.src).origin)}catch(e){}});
function addContextToChat(cite,text){
  state.messages.push({role:'user',content:cite+'\n\n'+text,_context:true});
  renderMessages();
  $('status-text').textContent=tr('Contexto añadido al chat');
}
window.addEventListener('message',e=>{
  const fr=$('apps-frame');if(!fr||e.source!==fr.contentWindow)return;
  let origin='';try{origin=new URL(fr.dataset.src).origin}catch(_){return}
  if(e.origin!==origin)return;
  const d=e.data||{};
  if(d.type==='kasaii:add-to-chat'&&typeof d.text==='string'){
    const a=state.apps.find(x=>x.key===state.appSel)||{display_name:'MCP'};
    addContextToChat(String(d.cite||'['+a.display_name+']').slice(0,300),d.text.slice(0,20000));
  }
});


const $=id=>document.getElementById(id),val=id=>$(id).value;
function ja(s){return esc(JSON.stringify(String(s??'')))}   // literal JS seguro dentro de atributos HTML
const LS_KEY='kasaii-webui-cfg';
function saveCfg(){try{localStorage.setItem(LS_KEY,JSON.stringify({engine:val('web-engine'),n:val('web-n'),temp:val('temp'),ctx:val('ctx'),
  think:val('think'),tools:val('tool-mode'),user:val('user-name').trim()}))}catch(e){}
  clearTimeout(saveCfg.t);saveCfg.t=setTimeout(syncChatSettings,800)}
/* Los mismos ajustes, guardados también en KASAII: así los usan otros clientes (Delta Chat) con «use_settings» */
function syncChatSettings(){const tv=parseFloat(val('temp'));
  fetch('/api/chat/settings',{method:'POST',headers:{'Content-Type':'application/json','X-Kasaii-Admin':'1'},
    body:JSON.stringify({num_ctx:ctxValue(),...(Number.isNaN(tv)?{}:{temperature:tv}),...chatOpts(),web:{enabled:$('web-toggle').checked}})}).catch(()=>{})}
function loadCfg(){try{const c=JSON.parse(localStorage.getItem(LS_KEY)||localStorage.getItem('maple-webui-cfg')||'{}');if(c.engine!=null)$('web-engine').value=c.engine;if(c.n)$('web-n').value=c.n;if(c.temp!=null&&c.temp!=='')$('temp').value=c.temp;if(c.ctx)$('ctx').value=c.ctx;
  if(c.think)$('think').value=c.think;if(c.tools)$('tool-mode').value=c.tools;if(c.user)$('user-name').value=c.user}catch(e){}ctxShow();updateWebHint()}
function userNameChanged(){if(state.messages.length)renderMessages()}
function chatOpts(){return {think:val('think')||'auto',tool_mode:val('tool-mode')||'demand'}}
function updateWebHint(){$('web-hint').textContent=$('web-toggle').checked?(val('web-engine').trim()||'duckduckgo')+' · '+tn(parseInt(val('web-n'))||3,'{n} resultado','{n} resultados'):tr('desactivado')}
async function copyText(t){
  try{await navigator.clipboard.writeText(t);return true}catch(e){
    const ta=document.createElement('textarea');ta.value=t;ta.style.cssText='position:fixed;opacity:0';document.body.appendChild(ta);ta.select();
    let ok=false;try{ok=document.execCommand('copy')}catch(_){}ta.remove();return ok}
}
function metaHtml(m){const s=m.stats,x=(m.stopped?'<span>'+tr('⏹ detenido')+'</span>':'')+(m.notice?'<span title="'+esc(m.notice)+'">⚠️ '+esc(m.notice)+'</span>':'')+(m.woke!=null?'<span title="'+esc(tr('El motor estaba parado y se ha arrancado para esta pregunta'))+'">'+tr('⏰ motor despierto en {s} s',{s:m.woke})+'</span>':'');
  return s?`<span>${s.tokens_per_second??'—'} t/s</span><span>${s.completion_tokens??'—'} tokens</span><span>${s.elapsed_s??'—'} s</span>`+x:x}
function toolsHtml(m){
  const tt=m.tool_trace||[];if(!tt.length)return '';
  const items=tt.map(t=>`<details class="acc nested"><summary>${t.ok===false?'❌':'🔧'} ${esc(t.tool)}${t.result==null?' ⏳':''}${t.args_error?' <span class="tb-hint">'+tr('parámetros mal escritos: no se ejecutó')+'</span>':''}</summary><div class="acc-body"><div class="acc-label">${tr('Argumentos')}</div><pre>${esc(JSON.stringify(t.arguments||{},null,2))}</pre><div class="acc-label">${tr('Resultado')}</div><pre>${esc(t.result??'…')}</pre></div></details>`).join('');
  return `<details class="acc"${m._toolsOpen?' open':''}><summary>🛠️ Tools (${tt.length})${tt.some(t=>t.result==null)?' ⏳':''}</summary><div class="acc-body">${items}</div></details>`}
function paintAssistant(d,m){
  d.querySelector('.meta').innerHTML=metaHtml(m);
  const st=d.querySelector('.slot-think');
  if(m.thinking&&m.thinking.trim()){
    let det=st.firstElementChild;
    if(!det){
      st.innerHTML='<details class="acc"><summary>'+tr('💭 Pensamientos')+'</summary><div class="acc-body"></div></details>';
      det=st.firstElementChild;det.open=m._thinkOpen!==false;
      det.querySelector('summary').addEventListener('click',()=>{m._userToggled=true});
      det.addEventListener('toggle',()=>{m._thinkOpen=det.open});
    }
    const b=det.querySelector('.acc-body');b.textContent=m.thinking;if(m._live)b.scrollTop=b.scrollHeight;
    if(m._live&&m.content&&!m._userToggled&&det.open)det.open=false;   // al empezar la respuesta se pliega
  }
  const tt=m.tool_trace||[],sig=tt.map(t=>t.id+(t.result==null?0:1)).join();
  if(d._sig!==sig){d._sig=sig;const sl=d.querySelector('.slot-tools');sl.innerHTML=toolsHtml(m);
    const o=sl.firstElementChild;if(o)o.addEventListener('toggle',ev=>{if(ev.target===o)m._toolsOpen=o.open})}
  const wait=waitingFirst(m),mb=d.classList.contains('msg')?d:d.querySelector('.msg');if(mb)mb.classList.toggle('waiting',wait);
  if(wait&&!m._t0)m._t0=Date.now();
  d.querySelector('.answer').innerHTML=(m.wake&&!m.content)?'<p class="k-wake"><span class="k-spin" aria-hidden="true"></span>'+esc(m.wake)+'</p>':
    wait?'<p class="k-wait">'+esc(tr('Leyendo tu pregunta y las herramientas…'))+' <span class="k-secs">'+(m._pp!=null&&m._pp<100?m._pp+' % · ':'')+Math.round((Date.now()-m._t0)/1000)+' s</span></p>':md(m.content||'');const ca=d.querySelector('[data-a=copyall]');if(ca)ca.hidden=!(m.thinking&&m.thinking.trim());
  d.querySelector('.slot-err').innerHTML=m.error?'<span class="err">'+esc(m.error)+'</span>':'';
  const vs=d.querySelector('.vslot');if(vs)vs.innerHTML=m.verdict?(m.verdict==='approved'?'<span class="vbadge ok">'+tr('✔ APROBADO')+'</span>':m.verdict==='empty'?'<span class="vbadge">'+tr('∅ SIN RESPUESTA')+'</span>':'<span class="vbadge ch">'+tr('✎ CAMBIOS')+'</span>'):'';
  const se=d.querySelector('.slot-end');if(se)se.innerHTML=m.debateEnd?'<div class="dbt-end">'+(m.debateEnd.approved?tr('✔ El revisor aprueba la respuesta (ronda {n}).',{n:m.debateEnd.rounds}):tr('Sin acuerdo tras {n} rondas: la última respuesta del autor queda con los cambios pendientes que señala el revisor.',{n:m.debateEnd.rounds}))+'</div>':'';
}
const ASSIST_SLOTS=()=>'<div class="meta"></div><div class="slot-think"></div><div class="slot-tools"></div><div class="answer md"></div><div class="slot-err"></div><div class="msg-actions"><button class="ibtn" data-a="copymd" title="'+esc(tr('Copia el texto tal cual, con su código markdown'))+'">'+tr('📋 Copiar Respuesta MD')+'</button><button class="ibtn" data-a="copytxt" title="'+esc(tr('Copia el texto sin sintaxis markdown'))+'">'+tr('📋 Copiar Respuesta')+'</button><button class="ibtn" data-a="copyall" title="'+esc(tr('Razonamiento + respuesta'))+'">'+tr('📋 Copiar Respuesta + Razonamiento')+'</button></div>';
function agentEl(m,i){   // burbuja del debate: el autor a un lado, el revisor al otro, cada uno con su color
  const a=m.ainfo||{},w=document.createElement('div');w.className='agent-row '+m.agent;
  if(m.agent==='author'&&m.round)w.innerHTML='<div class="round-sep">'+tr('Ronda {n} de {t}',{n:m.round,t:m.rounds||m.round})+'</div>';
  const d=document.createElement('div');d.className='msg assistant agent '+m.agent;d.dataset.i=i;
  if(a.color){if(a.color.dark)d.style.setProperty('--ab-d',a.color.dark);if(a.color.light)d.style.setProperty('--ab-l',a.color.light)}
  d.innerHTML=`<div class="agent-h"><span>${esc(a.emoji||'')} ${esc(a.name||'')}</span><span class="am">${esc(a.model||'')}</span><span class="vslot" style="margin-left:auto"></span></div>`+ASSIST_SLOTS();
  w.appendChild(d);w.insertAdjacentHTML('beforeend','<div class="slot-end"></div>');paintAssistant(w,m);return w}
/* Iconos redondos: KASAII a la izquierda de sus respuestas (late mientras trabaja) y el usuario a la derecha de sus
   preguntas, con las iniciales del nombre de su cuenta ($USER) y un color fijo sacado del nombre */
const KAV='<img class="av" src="/favicon.svg" alt="" aria-hidden="true"/>';
function userAv(){const u=(($('user-name')||{}).value||'').trim()||state.user||'';if(!u)return '';
  const ini=(u.replace(/[^\p{L}\p{N}]+/gu,' ').trim().split(' ').length>1?u.replace(/[^\p{L}\p{N}]+/gu,' ').trim().split(' ').slice(0,2).map(w=>w[0]).join(''):u.replace(/[^\p{L}\p{N}]/gu,'').slice(0,2))||'?';
  let h=0;for(const c of u)h=(h*31+c.codePointAt(0))%360;
  return `<span class="av u" style="background:hsl(${h},50%,42%)" title="${esc(u)}" aria-hidden="true">${esc(ini.toUpperCase())}</span>`}
function progressPct(ev){   // llama-server: total, cache (ya leído antes) y processed; % de lo que había que leer
  const tot=+ev.total||0,c=+ev.cache||0,p=+ev.processed||0;if(tot<=0)return null;
  const pct=tot>c?(Math.max(0,p-c)/(tot-c)):(p/tot);return Math.max(0,Math.min(100,Math.round(pct*100)))}
function waitingFirst(m){return m&&m._live&&!m.content&&!(m.thinking||'').trim()&&!(m.tool_trace||[]).length&&!m.wake&&!m.error}
function msgEl(m,i){
  if(m.agent)return agentEl(m,i);
  const d=document.createElement('div');d.className='msg '+m.role+(m._context?' context':'');d.dataset.i=i;
  if(m.role==='user')d.innerHTML=userAv()+`<div class="txt">${esc(m.content)}</div><div class="msg-actions"><button class="ibtn" data-a="edit" title="${esc(tr('Corregir la pregunta y reenviarla'))}">${tr('✏️ Editar')}</button><button class="ibtn" data-a="copy">${tr('📋 Copiar pregunta')}</button></div>`;
  else{d.innerHTML=KAV+'<div class="meta"></div><div class="slot-think"></div><div class="slot-tools"></div><div class="answer md"></div><div class="slot-err"></div><div class="msg-actions"><button class="ibtn" data-a="copymd" title="'+esc(tr('Copia el texto tal cual, con su código markdown'))+'">'+tr('📋 Copiar Respuesta MD')+'</button><button class="ibtn" data-a="copytxt" title="'+esc(tr('Copia el texto sin sintaxis markdown'))+'">'+tr('📋 Copiar Respuesta')+'</button><button class="ibtn" data-a="copyall" title="'+esc(tr('Razonamiento + respuesta'))+'">'+tr('📋 Copiar Respuesta + Razonamiento')+'</button></div>';paintAssistant(d,m)}
  return d}
setInterval(()=>{   // cuenta los segundos mientras el modelo lee la pregunta (antes del primer texto)
  if(!state.busy)return;const els=$('messages').querySelectorAll('.msg[data-i]'),d=els[els.length-1];if(!d)return;
  const m=state.messages[+d.dataset.i];if(waitingFirst(m))paintAssistant(d.closest('.agent-row')||d,m)},1000);
function renderMessages(){
  const box=$('messages');
  if(!state.messages.length){box.innerHTML=$('empty-tpl').innerHTML;return}
  box.replaceChildren(...state.messages.map((m,i)=>msgEl(m,i)));box.scrollTop=box.scrollHeight}
$('messages').addEventListener('click',async e=>{
  const b=e.target.closest('[data-a]');if(!b)return;
  const el=b.closest('.msg'),i=+el.dataset.i,m=state.messages[i],a=b.dataset.a;
  if(COPY[a]){const ok=await copyText(COPY[a](m));const o=b.textContent;b.textContent=ok?tr('✓ Copiado'):tr('✗ Error');setTimeout(()=>{b.textContent=o},1200)}
  else if(a==='edit'&&!state.busy)startEdit(el,i);
  else if(a==='cancel')renderMessages();
  else if(a==='resend')resend(el,i);
});
function startEdit(el,i){
  el.innerHTML='<textarea class="edit-ta"></textarea><div class="muted">'+tr('Al reenviar se descartan las respuestas posteriores · Ctrl+Enter envía · Esc cancela')+'</div><div class="msg-actions" style="opacity:1"><button class="ibtn" data-a="resend">'+tr('↑ Reenviar')+'</button><button class="ibtn" data-a="cancel">'+tr('Cancelar')+'</button></div>';
  const ta=el.querySelector('textarea');ta.value=state.messages[i].content;
  const fit=()=>{ta.style.height='auto';ta.style.height=Math.min(ta.scrollHeight+2,320)+'px'};ta.addEventListener('input',fit);fit();
  ta.addEventListener('keydown',ev=>{if(ev.key==='Escape')renderMessages();else if(ev.key==='Enter'&&(ev.ctrlKey||ev.metaKey)){ev.preventDefault();resend(el,i)}});
  ta.focus();ta.setSelectionRange(ta.value.length,ta.value.length)}
function resend(el,i){
  if(state.busy)return;const t=el.querySelector('textarea').value.trim();if(!t)return;
  const old=state.messages[i];state.messages.splice(i);state.messages.push({role:'user',content:t,_context:old._context});runSend()}
function autosize(){const t=$('input');t.style.height='auto';t.style.height=Math.min(t.scrollHeight,160)+'px'}
$('input').addEventListener('input',autosize);
function onKey(e){if(e.key==='Enter'&&!e.shiftKey&&!e.isComposing){e.preventDefault();sendMessage()}}
function setSendMode(b){const s=$('send-btn');s.textContent=b?'■':'↑';s.title=b?tr('Detener'):tr('Enviar');s.classList.toggle('stop',b)}
function onSendClick(){if(state.busy){state.abort&&state.abort.abort()}else sendMessage()}
function sendMessage(){
  if(state.busy)return;const t=$('input').value.trim();if(!t)return;
  $('input').value='';autosize();state.messages.push({role:'user',content:t});runSend()}
function runSend(){if(dbtOn())runDebate();else runChat()}
/* historial que se envía al modelo: sin las críticas del revisor ni las versiones superadas del autor */
function chatHist(){return state.messages.filter(m=>!(m.role==='assistant'&&!(m.content||'').trim())&&m.agent!=='reviewer'&&!m.superseded)
  .map(m=>({role:m.role,content:m.role==='user'&&m.tools_note?(m.content||'')+'\n\n'+m.tools_note:m.content}))}
/* el chat tiene identificador desde el primer envío (antes nacía al guardarlo) */
function ensureChatId(){if(state.chatId)return state.chatId;
  const u=state.messages.find(m=>m.role==='user');
  state.chatId=Date.now().toString(36)+Math.random().toString(36).slice(2,8);
  state.chatTitle=((u&&u.content)||'').replace(/\s+/g,' ').trim().slice(0,60)||'Chat';state.chatCreated=Date.now()/1000;return state.chatId}
const newTurnId=()=>'t'+Date.now().toString(36)+Math.random().toString(36).slice(2,5);
const TOOL_FAIL=/^(\[tool error\]|MCP error:|MCP call failed:)/;
/* resumen de las 5 últimas llamadas a herramientas de este chat, para el mensaje del usuario que se va a enviar.
   Va con la pregunta (no dentro de respuestas anteriores) y se guarda con ella: así no cambia de un turno a otro. */
function toolsNote(){
  const last=[...state.messages].reverse().find(m=>m.role==='user');if(!last||last.tools_note!==undefined)return;
  const calls=[];
  for(const m of state.messages){if(m===last)break;
    if(m.role!=='assistant'||m.agent==='reviewer'||m.superseded)continue;
    for(const t of m.tool_trace||[])if(t.result!=null)calls.push(t)}
  const lines=calls.slice(-5).map(t=>{
    let a='';try{a=JSON.stringify(t.arguments||{})}catch(e){}
    if(a.length>80)a=a.slice(0,79)+'…';
    const ok=t.ok!==undefined?t.ok:!TOOL_FAIL.test(String(t.result||''));
    const why=ok?'':' — '+String(t.result||'').replace(/\s+/g,' ').slice(0,90);
    return `- ${t.tool} ${a} → ${ok?tr('bien'):tr('error')}${why}`});
  // herramientas bajo demanda ya usadas en este chat: su forma corta, para llamarlas directamente con use_tool
  const sig=new Map();for(const t of calls)if(t.usage&&!sig.has(t.tool))sig.set(t.tool,t.usage);
  const sl=[...sig].slice(-8).map(([n,u])=>`- use_tool(name="${n}", arguments=${u})`);
  const parts=[];
  if(lines.length)parts.push(tr('KASAII · herramientas usadas antes en este chat:')+'\n'+lines.join('\n'));
  if(sl.length)parts.push(tr('Herramientas ya presentadas en este chat (puedes llamarlas directamente):')+'\n'+sl.join('\n'));
  last.tools_note=parts.length?'['+parts.join('\n')+']':''}
async function runChat(){
  state.busy=true;document.body.classList.add('busy');setSendMode(true);
  ensureChatId();toolsNote();
  const hist=chatHist(),turnId=newTurnId();
  const m={role:'assistant',content:'',thinking:'',tool_trace:[],_live:true,turn_id:turnId};
  state.messages.push(m);renderMessages();scheduleSave();
  const box=$('messages'),el=box.lastElementChild;$('status-text').textContent=tr('Generando…');
  const ctrl=new AbortController();state.abort=ctrl;
  let sched=false,ntok=0,t0=0,mapOpened=false;
  const paint=()=>{if(sched)return;sched=true;requestAnimationFrame(()=>{sched=false;
    const nb=box.scrollHeight-box.scrollTop-box.clientHeight<80;paintAssistant(el,m);
    if(t0&&m._live){const dt=(performance.now()-t0)/1000;$('stats-live').textContent=`${dt>0?(ntok/dt).toFixed(1):'—'} t/s · ${ntok} tok · ${dt.toFixed(1)}s`}
    if(nb)box.scrollTop=box.scrollHeight})};
  const tick=()=>{if(!t0)t0=performance.now();ntok++};
  const onEv=ev=>{switch(ev.type){
    case 'round':if(ev.n>0){if(m.content)m.content+='\n\n';if(m.thinking)m.thinking+='\n\n'}break;
    case 'thinking':tick();m.thinking+=ev.text;break;
    case 'content':tick();m.content+=ev.text;break;
    case 'tool_start':m.tool_trace.push({id:ev.id,tool:ev.name,arguments:ev.arguments,result:null,server:ev.server,tname:ev.tool,...(ev.usage?{usage:ev.usage}:{})});if(ev.map_tool&&!mapOpened){mapOpened=true;toggleMapPane(true)}break;
    case 'progress':m._pp=progressPct(ev);break;
    case 'tool_result':{const t=m.tool_trace.find(x=>x.id===ev.id);if(t){t.result=ev.result;t.ok=ev.ok!==false;if(ev.args_error)t.args_error=true}break}
    case 'stats':{const s=ev.stats;m.stats=s;m._live=false;
      $('stats-live').textContent=`${s.tokens_per_second??'—'} t/s · ${s.completion_tokens??'—'} tok · ${s.elapsed_s??'—'}s`;
      $('last-stats').textContent=`prompt ${s.prompt_tokens??'—'} / ctx ${fmtCtx(s.ctx||ctxValue())} · completion ${s.completion_tokens??'—'}`;break}
    case 'notice':m.notice=ev.text;break;
    case 'wake':m.wake=ev.text;break;
    case 'wake_done':m.wake=null;m.woke=ev.seconds;admLoad().catch(()=>{});break;
    case 'error':m.error=ev.message;break}
    paint()};
  try{
    const tv=parseFloat(val('temp'));
    const res=await fetch('/api/chat',{method:'POST',headers:{'Content-Type':'application/json'},signal:ctrl.signal,
      body:JSON.stringify({messages:hist,num_ctx:ctxValue(),chat_id:state.chatId,turn_id:turnId,
        enabled_mcp:Object.entries(state.enabled).filter(([,v])=>v).map(([k])=>k),
        temperature:Number.isNaN(tv)?0.6:tv,...chatOpts(),
        web:{enabled:$('web-toggle').checked,engine:val('web-engine').trim(),n:parseInt(val('web-n'))||3}})});
    if(!res.ok){const d=await res.json().catch(()=>({}));throw new Error(d.error||res.statusText)}
    const rd=res.body.getReader(),dec=new TextDecoder();let buf='';
    for(;;){const {done,value}=await rd.read();if(done)break;
      buf+=dec.decode(value,{stream:true});let i;
      while((i=buf.indexOf('\n'))>=0){const line=buf.slice(0,i).trim();buf=buf.slice(i+1);
        if(line){try{onEv(JSON.parse(line))}catch(e){console.error(e)}}}}
  }catch(err){
    if(err.name==='AbortError')m.stopped=true;else m.error=err.message}
  m._live=false;state.busy=false;state.abort=null;
  document.body.classList.remove('busy');setSendMode(false);
  if(!m.content&&!m.thinking&&!m.tool_trace.length&&!m.error){const k=state.messages.indexOf(m);if(k>=0)state.messages.splice(k,1)}
  $('status-text').innerHTML=m.error?'<span class="err">'+esc(m.error)+'</span>':(m.stopped?tr('Detenido'):tr('Listo'));
  renderMessages();saveChatNow()}
state.maps=null;state.mapClick=null;state.mapReady=false;
function mapOrigin(){try{return new URL(state.maps.webui_url).origin}catch(e){return null}}
/* aviso sencillo con botones: kNotice('título','texto',[[etiqueta,función],…]) */
function kNotice(title,text,actions){
  const sh=$('k-notice-sheet');window._kna=actions||[];
  sh.innerHTML=`<h2 style="margin-top:0">${esc(title)}</h2><p>${esc(text)}</p><div class="tb-row" style="justify-content:flex-end;margin-top:14px">`+
    (actions||[]).map(([l],i)=>`<button type="button" class="btn${i===0?' primary':''}" onclick="kNoticeDo(${i})">${esc(l)}</button>`).join('')+
    `<button type="button" class="btn" onclick="kNoticeDo(-1)">${tr('Cerrar')}</button></div>`;
  $('k-notice').classList.add('open')}
function kNoticeDo(i){$('k-notice').classList.remove('open');const a=(window._kna||[])[i];if(a&&a[1])a[1]()}
async function toggleMapPane(on){
  const b=$('cbody');on=on===undefined?!b.classList.contains('map-open'):on;
  if(on&&!$('mp-frame').getAttribute('src')){   // sin el servidor de mapas instalado: aviso y a la Tienda, sin abrir el panel
    let c=null;try{c=await api('/api/maps')}catch(e){}
    if(c&&!c.configured)return kNotice('🗺️ '+tr('El mapa aún no está instalado'),
      tr('Instala «Mapas» desde la Tienda: allí eliges qué zona del mundo descargar.'),
      [[tr('Abrir la Tienda'),async()=>{await storeOpen();if(sto.rows.some(r=>r.id==='maps'))instOpen('maps')}]])}
  if(!on)mapFull(false);b.classList.toggle('map-open',on);$('map-btn').classList.toggle('primary',on);
  if(on)await loadMapFrame()}
function reloadMap(){$('mp-frame').removeAttribute('src');state.mapReady=false;loadMapFrame()}
async function loadMapFrame(){
  const fr=$('mp-frame'),msg=$('mp-msg');if(fr.getAttribute('src'))return;   // se carga una sola vez: conserva vista y marcadores
  let c;try{c=await api('/api/maps')}catch(e){msg.textContent=tr('No se pudo leer la configuración del mapa: {e}',{e:e.message});return}
  state.maps=c;const w=[];
  if(!c.configured){msg.innerHTML=tr('No existe {p}: instala el MCP de mapas.',{p:'<code>'+esc(c.path)+'</code>'});return}
  if(c.error&&!c.webui_url){w.push(c.error)}
  if(!c.reachable)w.push(tr('La WebUI del mapa no responde en {u} (¿servidor de mapas parado?). Pulsa ↻ para reintentar.',{u:c.webui_url}));
  if(c.derived)w.push(tr('mcp.json no define webui_url; se ha supuesto {u}.',{u:c.webui_url}));
  if(c.frame_warning)w.push(c.frame_warning);
  if(location.protocol==='https:'&&c.webui_url.startsWith('http:'))w.push(tr('Contenido mixto: la WebUI va por HTTPS y el mapa por HTTP; el navegador puede bloquearlo.'));
  if(!['127.0.0.1','localhost'].includes(location.hostname)&&!(c.cors_origins||[]).includes(location.origin))
    w.push(tr('El origen {o} no está en cors_origins de {p}; añádelo si el visor no carga datos.',{o:location.origin,p:c.path}));
  msg.innerHTML=w.map(esc).join('<br>');
  if(c.reachable)fr.src=c.embed_url}
function mapPost(m){const fr=$('mp-frame'),o=mapOrigin();if(fr.contentWindow&&o)fr.contentWindow.postMessage(m,o)}
window.addEventListener('message',e=>{
  if(!state.maps||e.source!==$('mp-frame').contentWindow||e.origin!==mapOrigin())return;
  const d=e.data;if(!d||d.source!=='mcp-maps')return;
  if(d.type==='ready')state.mapReady=true;
  else if(d.type==='click'&&Number.isFinite(d.lat)&&Number.isFinite(d.lon)){
    state.mapClick={lat:d.lat,lon:d.lon,zoom:d.zoom}}});
/* ── Markdown (renderizador propio, seguro: todo se escapa antes) ── */
const MD_LI=/^(\s*)([-*+]|\d+[.)])\s+(.*)$/,MD_HR=/^\s*([-*_])(\s*\1){2,}\s*$/,MD_TS=/^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?\s*$/;
function mdInline(t){
  const keep=[],hold=h=>'\u0001'+(keep.push(h)-1)+'\u0002';
  t=t.replace(/`([^`\n]+)`/g,(_,c)=>hold('<code>'+c+'</code>'));
  t=t.replace(/\[([^\]\n]+)\]\((https?:\/\/[^\s)]+|mailto:[^\s)]+)\)/g,(_,x,u)=>hold('<a href="'+u+'" target="_blank" rel="noopener noreferrer">'+x+'</a>'));
  t=t.replace(/(^|[\s(])(https?:\/\/[^\s<]*[^\s<.,;:!?)])/g,(_,p,u)=>p+hold('<a href="'+u+'" target="_blank" rel="noopener noreferrer">'+u+'</a>'));
  t=t.replace(/\*\*\*(?=\S)(.+?)\*\*\*/g,'<strong><em>$1</em></strong>')
     .replace(/\*\*(?=\S)(.+?)\*\*/g,'<strong>$1</strong>')
     .replace(/(^|\W)__(?=\S)(.+?)__(?!\w)/g,'$1<strong>$2</strong>')
     .replace(/(^|[^\w*])\*([^\s*](?:[^*]*[^\s*])?)\*(?![\w*])/g,'$1<em>$2</em>')
     .replace(/(^|[^\w_])_([^\s_](?:[^_]*[^\s_])?)_(?![\w_])/g,'$1<em>$2</em>')
     .replace(/~~(?=\S)(.+?)~~/g,'<del>$1</del>');
  for(let k=0;k<4&&t.includes('\u0001');k++)t=t.replace(/\u0001(\d+)\u0002/g,(_,i)=>keep[+i]);
  return t}
function md(src){
  const L=String(src).replace(/\r\n?/g,'\n').split('\n'),out=[],ind=x=>x.match(/^\s*/)[0].length,kind=x=>/\d/.test(x)?'ol':'ul';
  const isTbl=i=>i+1<L.length&&L[i].includes('|')&&L[i+1].includes('|')&&MD_TS.test(L[i+1]);
  const isBlock=(l,i)=>/^\s*(```|~~~)/.test(l)||/^#{1,6}\s/.test(l)||/^\s*>/.test(l)||MD_HR.test(l)||MD_LI.test(l)||isTbl(i);
  let i=0;
  while(i<L.length){
    const l=L[i];let m;
    if(/^\s*$/.test(l)){i++;continue}
    if(/^\s*(```|~~~)/.test(l)){const f=l.trim().slice(0,3),buf=[];i++;while(i<L.length&&!L[i].trim().startsWith(f))buf.push(L[i++]);i++;
      out.push('<pre class="code"><code>'+esc(buf.join('\n'))+'</code></pre>');continue}
    if((m=l.match(/^(#{1,6})\s+(.*)$/))){const n=m[1].length;out.push('<h'+n+'>'+mdInline(esc(m[2].trim()))+'</h'+n+'>');i++;continue}
    if(MD_HR.test(l)){out.push('<hr>');i++;continue}
    if(/^\s*>/.test(l)){const buf=[];while(i<L.length&&/^\s*>/.test(L[i]))buf.push(L[i++].replace(/^\s*>\s?/,''));out.push('<blockquote>'+md(buf.join('\n'))+'</blockquote>');continue}
    if(isTbl(i)){
      const cells=r=>r.trim().replace(/^\||\|$/g,'').split('|').map(c=>mdInline(esc(c.trim())));
      const head=cells(l);i+=2;const rows=[];while(i<L.length&&L[i].includes('|')&&!/^\s*$/.test(L[i]))rows.push(cells(L[i++]));
      out.push('<div class="tbl"><table><thead><tr>'+head.map(c=>'<th>'+c+'</th>').join('')+'</tr></thead><tbody>'+rows.map(r=>'<tr>'+r.map(c=>'<td>'+c+'</td>').join('')+'</tr>').join('')+'</tbody></table></div>');continue}
    if(MD_LI.test(l)){
      const base=ind(l),tag=kind(l.match(MD_LI)[2]),items=[];
      while(i<L.length){
        const mm=L[i].match(MD_LI);
        if(mm&&!MD_HR.test(L[i])&&mm[1].length===base&&kind(mm[2])===tag){items.push([mm[3]]);i++}
        else if(items.length&&L[i].trim()!==''&&ind(L[i])>base){items[items.length-1].push(L[i]);i++}
        else if(items.length&&L[i].trim()===''&&i+1<L.length&&L[i+1].trim()!==''&&(ind(L[i+1])>base||(MD_LI.test(L[i+1])&&ind(L[i+1])===base&&kind(L[i+1].match(MD_LI)[2])===tag)))i++;
        else break}
      out.push('<'+tag+'>'+items.map(it=>{const rest=it.slice(1);let sub='';
        if(rest.length){const d=Math.min(...rest.map(ind));sub=md(rest.map(x=>x.slice(d)).join('\n'))}
        return '<li>'+mdInline(esc(it[0]))+sub+'</li>'}).join('')+'</'+tag+'>');continue}
    const buf=[l];i++;
    while(i<L.length&&!/^\s*$/.test(L[i])&&!isBlock(L[i],i))buf.push(L[i++]);
    out.push('<p>'+buf.map(x=>mdInline(esc(x.trim()))).join('<br>')+'</p>')}
  return out.join('')}
function mdToText(s){
  const out=[];let fence=false;
  for(let l of String(s).replace(/\r\n?/g,'\n').split('\n')){
    if(/^\s*(```|~~~)/.test(l)){fence=!fence;continue}
    if(fence){out.push(l);continue}
    if(l.includes('|')&&l.includes('-')&&MD_TS.test(l))continue;
    if(MD_HR.test(l)){out.push('');continue}
    l=l.replace(/^\s{0,3}#{1,6}\s+/,'').replace(/^(\s*)>\s?/,'$1').replace(/^(\s*)[-*+]\s+/,'$1• ');
    if(/^\s*\|.*\|\s*$/.test(l))l=l.trim().replace(/^\||\|$/g,'').split('|').map(c=>c.trim()).join('\t');
    l=l.replace(/!\[([^\]]*)\]\([^)]*\)/g,'$1').replace(/\[([^\]]+)\]\(([^)\s]+)[^)]*\)/g,(_,t,u)=>t===u?t:t+' ('+u+')')
       .replace(/\*\*\*(.+?)\*\*\*/g,'$1').replace(/\*\*(.+?)\*\*/g,'$1').replace(/(^|\W)__(.+?)__(?!\w)/g,'$1$2')
       .replace(/(^|[^\w*])\*([^\s*](?:[^*]*[^\s*])?)\*(?![\w*])/g,'$1$2').replace(/(^|[^\w_])_([^\s_](?:[^_]*[^\s_])?)_(?![\w_])/g,'$1$2')
       .replace(/~~(.+?)~~/g,'$1').replace(/`([^`]+)`/g,'$1');
    out.push(l)}
  return out.join('\n').replace(/\n{3,}/g,'\n\n').trim()}
/* ── Botones de copia ── */
const COPY={copy:m=>m.content||'',copymd:m=>m.content||'',copytxt:m=>mdToText(m.content||''),
  copyall:m=>(m.thinking&&m.thinking.trim()?tr('Razonamiento:')+'\n'+m.thinking.trim()+'\n\n':'')+tr('Respuesta:')+'\n'+(m.content||'')};
/* ── Contexto (4K-256K o número libre ≥1000) ── */
const CTX_PRESETS=[4096,8192,16384,32768,65536,131072,262144];
function ctxValue(){const v=parseInt(val('ctx'));return Number.isFinite(v)?Math.min(Math.max(v,1000),10000000):16384}
function fmtCtx(v){return v%1024===0?(v/1024)+'K':String(v)}
function ctxShow(){const v=ctxValue();$('ctx').value=v;$('ctx-k').textContent=fmtCtx(v)}
function ctxChange(){ctxShow();saveCfg()}
function ctxStep(d){const v=ctxValue();
  let n=d>0?CTX_PRESETS.find(p=>p>v):[...CTX_PRESETS].reverse().find(p=>p<v);
  if(n===undefined)n=v;   // en los extremos (4K / 256K) se queda donde está
  $('ctx').value=n;ctxChange()}
/* ── Tema claro / oscuro ── */
function setTheme(t){try{appsTheme(t)}catch(e){}document.documentElement.dataset.theme=t;try{localStorage.setItem('kasaii-theme',t)}catch(e){}
  $('theme-light').classList.toggle('primary',t==='light');$('theme-dark').classList.toggle('primary',t==='dark')}
/* ── Mapa a pantalla completa ── */
const SVG_EXPAND='<svg width="16" height="16" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round"><path d="M2 6V2h4M10 2h4v4M14 10v4h-4M6 14H2v-4"/></svg>';
const SVG_COMPRESS='<svg width="16" height="16" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round"><path d="M6 2v4H2M14 6h-4V2M10 14v-4h4M2 10h4v4"/></svg>';
function isMapFull(){const p=$('mappane');return document.fullscreenElement===p||p.classList.contains('pseudo-full')}
function mapFullIcon(){const f=isMapFull(),b=$('mp-full');b.innerHTML=f?SVG_COMPRESS:SVG_EXPAND;b.title=f?tr('Salir de pantalla completa (Esc)'):tr('Pantalla completa (Esc para salir)')}
function mapFull(on){
  const p=$('mappane');on=on===undefined?!isMapFull():on;
  if(on){if(p.requestFullscreen)p.requestFullscreen().catch(()=>{p.classList.add('pseudo-full');mapFullIcon()});else p.classList.add('pseudo-full')}
  else{p.classList.remove('pseudo-full');if(document.fullscreenElement)document.exitFullscreen().catch(()=>{})}
  mapFullIcon()}
document.addEventListener('fullscreenchange',mapFullIcon);
document.addEventListener('keydown',e=>{if(e.key==='Escape'&&$('mappane').classList.contains('pseudo-full'))mapFull(false)});
mapFullIcon();
/* ── Conversaciones guardadas (en ~/IA/webui/chats/) ── */
let saveT=null;
function chatPayload(){
  return state.messages.filter(m=>!(m.role==='assistant'&&!m.content&&!m.thinking&&!(m.tool_trace||[]).length&&!m.error)).map(m=>{
    const o={role:m.role,content:m.content||''};
    for(const k of ['thinking','tool_trace','stats','error','stopped','notice','agent','round','rounds','debate','verdict','ainfo','superseded','debateEnd','turn_id'])if(m[k]&&(!Array.isArray(m[k])||m[k].length))o[k]=m[k];
    if(m.role==='user'&&typeof m.tools_note==='string')o.tools_note=m.tools_note;
    if(m._context)o._context=true;return o})}
function scheduleSave(){clearTimeout(saveT);saveT=setTimeout(saveChatNow,500)}
async function saveChatNow(){
  clearTimeout(saveT);const msgs=chatPayload();if(!msgs.some(m=>m.role==='user'))return;
  ensureChatId();
  try{await api('/api/chats/'+state.chatId,{method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify({title:state.chatTitle,created:state.chatCreated,messages:msgs})});
    if(state.open==='hist')refreshHist()}catch(e){console.error('guardar chat:',e)}}
function fmtDate(s){return fmtDT(s*1000)}
async function refreshHist(){
  const box=$('hist-list');
  try{state.chats=(await api('/api/chats')).chats||[]}catch(e){box.innerHTML='<span class="err">'+esc(e.message)+'</span>';return}
  box.innerHTML=state.chats.length?state.chats.map(c=>`<div class="chat-row${c.id===state.chatId?' active':''}" data-id="${esc(c.id)}"><div class="chat-main" data-a="open" title="${esc(c.title)}"><div class="chat-title">${esc(c.title)}</div><div class="chat-date">${esc(fmtDate(c.updated))} · ${tn(c.n,'{n} mensaje','{n} mensajes')}</div></div><button type="button" class="btn sm chat-menu-btn" data-a="menu" title="${esc(tr('Copiar, exportar o borrar esta conversación'))}">☰</button></div>`).join(''):'<span class="muted">'+tr('Aún no hay conversaciones guardadas.')+'</span>'}
$('hist-list').addEventListener('click',e=>{const b=e.target.closest('[data-a]');if(!b)return;const id=b.closest('.chat-row').dataset.id;
  if(b.dataset.a==='menu'){e.stopPropagation();chatMenu(b,id)}else if(b.dataset.a==='del')deleteChat(id);else openChat(id)});
/* ── Menú ☰ de una conversación: copiar, exportar (.txt) o borrar ── */
function chatMenuClose(){const m=document.getElementById('chat-menu');if(m)m.remove()}
document.addEventListener('click',e=>{if(!e.target.closest('#chat-menu'))chatMenuClose()});
document.addEventListener('keydown',e=>{if(e.key==='Escape')chatMenuClose()});
function chatMenu(btn,id){   // id null = la conversación abierta
  const was=document.getElementById('chat-menu'),same=was&&was.dataset.for===String(id);chatMenuClose();if(same)return;
  const cur=!id||id===state.chatId,empty=cur&&!state.messages.some(m=>m.role==='user');
  const m=document.createElement('div');m.id='chat-menu';m.className='chat-menu';m.dataset.for=String(id);
  m.innerHTML=`<button type="button" data-k="copy"${empty?' disabled':''}>📋 ${tr('Copiar la conversación')}</button>`+
    `<button type="button" data-k="export"${empty?' disabled':''}>⬇ ${tr('Exportar a un fichero .txt')}</button>`+
    `<button type="button" data-k="del" class="danger"${cur&&!state.chatId?' disabled':''}>🗑 ${tr('Borrar')}</button>`;
  document.body.appendChild(m);
  const r=btn.getBoundingClientRect(),w=m.offsetWidth,h=m.offsetHeight;
  m.style.left=Math.max(6,Math.min(r.right-w,innerWidth-w-6))+'px';
  m.style.top=(r.bottom+4+h>innerHeight?Math.max(6,r.top-h-4):r.bottom+4)+'px';
  m.addEventListener('click',async e=>{const b=e.target.closest('button[data-k]');if(!b||b.disabled)return;e.stopPropagation();chatMenuClose();
    const k=b.dataset.k;
    if(k==='del'){deleteChat(id||state.chatId);return}
    try{const c=await chatForExport(id);const txt=chatToText(c);
      if(k==='copy'){const ok=await copyText(txt);$('status-text').textContent=ok?tr('✓ Copiado'):tr('No se pudo copiar')}
      else downloadText(chatFileName(c),txt)}
    catch(err){$('status-text').innerHTML='<span class="err">'+esc(err.message||err)+'</span>'}})}
async function chatForExport(id){
  if(!id||id===state.chatId)return {title:state.chatTitle,created:state.chatCreated,messages:chatPayload()};
  const d=await api('/api/chats/'+id);return {title:d.title,created:d.created,messages:d.messages||[]}}
function chatFileName(c){
  const d=new Date((c.created||Date.now()/1000)*1000),pad=n=>String(n).padStart(2,'0');
  const t=String(c.title||'').normalize('NFKD').replace(/[\u0300-\u036f]/g,'').replace(/[^A-Za-z0-9 _-]+/g,' ').replace(/\s+/g,' ').trim().slice(0,60);
  return `KASAII ${d.getFullYear()}-${pad(d.getMonth()+1)}-${pad(d.getDate())}${t?' '+t:''}.txt`}
function downloadText(name,txt){
  const a=document.createElement('a');a.href=URL.createObjectURL(new Blob([txt],{type:'text/plain;charset=utf-8'}));
  a.download=name;document.body.appendChild(a);a.click();setTimeout(()=>{URL.revokeObjectURL(a.href);a.remove()},1000)}
function chatToText(c){
  const L=[],HR='─'.repeat(64),ind=(s,p)=>String(s??'').split('\n').map(l=>p+l).join('\n');
  const on=(state.mcp||[]).filter(s=>state.enabled[s.id]).map(s=>s.display_name||s.id);
  L.push('KASAII — '+(c.title||tr('Conversación')));
  L.push(tr('Fecha: {d}',{d:fmtDT(c.created?c.created*1000:Date.now())})+' · '+tr('Exportada: {d}',{d:fmtDT(Date.now())}));
  L.push(tr('Modelo: {m}',{m:$('model-pill').textContent||'—'}));
  L.push(tr('Herramientas activas: {l}',{l:on.join(', ')||'—'}));
  for(const m of c.messages||[]){
    L.push('',HR);
    if(m.role==='user'){L.push((m._context?'📎 '+tr('Contexto añadido'):'🧑 '+tr('Pregunta'))+':',m.content||'');continue}
    if(m.role!=='assistant')continue;
    if(m.agent){const a=m.ainfo||{};L.push(`${a.emoji||'🥊'} ${a.name||m.agent}${a.model?' ('+a.model+')':''}${m.round?' · '+tr('Ronda {n} de {t}',{n:m.round,t:m.rounds||m.round}):''}${m.superseded?' · '+tr('(sustituida)'):''}`)}
    if((m.thinking||'').trim())L.push('💭 '+tr('Razonamiento')+':',ind(m.thinking.trim(),'  '),'');
    for(const tt of m.tool_trace||[]){
      L.push(`🔧 ${tr('Herramienta')}: ${tt.server?tt.server+' · ':''}${tt.tname||tt.tool}${tt.ok===false?' ❌ '+tr('falló'):''}${tt.args_error?' — '+tr('parámetros mal escritos: no se ejecutó'):''}`);
      L.push('  '+tr('Parámetros')+': '+JSON.stringify(tt.arguments||{}));
      L.push('  '+tr('Resultado')+':',ind(tt.result??'—','    '),'')}
    if((m.content||'').trim())L.push('💬 '+tr('Respuesta')+':',m.content.trim());
    if(m.verdict)L.push(tr('Veredicto: {v}',{v:m.verdict}));
    if(m.error)L.push('⚠ '+tr('Error')+': '+m.error);
    if(m.stopped)L.push(tr('⏹ detenido'));
    const s=m.stats;if(s)L.push(`(${s.tokens_per_second??'—'} t/s · ${s.completion_tokens??'—'} tokens · ${s.elapsed_s??'—'} s)`)}
  return L.join('\n')+'\n'}
async function openChat(id){
  if(state.busy){$('status-text').textContent=tr('Espera a que termine la respuesta');return}
  try{const d=await api('/api/chats/'+id);
    state.messages=(d.messages||[]).map(m=>({...m,tool_trace:m.tool_trace||[],thinking:m.thinking||'',_thinkOpen:false}));
    state.chatId=d.id;state.chatTitle=d.title;state.chatCreated=d.created;renderMessages();refreshHist();$('stats-live').textContent='—'}
  catch(e){$('status-text').innerHTML='<span class="err">'+esc(e.message)+'</span>'}}
async function deleteChat(id){
  if(!confirm(tr('¿Borrar esta conversación? No se puede deshacer.')))return;
  try{await api('/api/chats/'+id,{method:'DELETE'})}catch(e){$('status-text').innerHTML='<span class="err">'+esc(e.message)+'</span>';return}
  if(id===state.chatId){if(state.busy&&state.abort)state.abort.abort();resetChat()}
  refreshHist()}
function resetChat(){state.messages=[];state.chatId=null;state.chatTitle=null;renderMessages();$('stats-live').textContent='—'}
function newChat(){if(state.busy&&state.abort)state.abort.abort();saveChatNow();resetChat();if(state.open==='hist')refreshHist();$('input').focus()}

/* ───────── Panel superior: modelos, motor y servidor (/api/admin) ───────── */
const adm={st:null,dirty:false,jobSince:0,jobId:null,jobTimer:null,hideJob:false,autoOpened:false};
const SET_FIELDS=[
 ['server','port',tr('Puerto del motor'),'number',''],
 ['runtime','threads',tr('Hilos de CPU'),'number','auto'],
 ['runtime','context_size',tr('Contexto (tokens)'),'number',''],
 ['runtime','max_tokens',tr('Máx. tokens por respuesta'),'number',''],
 ['sampling','temperature',tr('Temperatura por defecto'),'number',''],
 ['sampling','top_p','top_p','number',''],
 ['sampling','top_k','top_k','number',tr('no se pasa')],
 ['sampling','min_p','min_p','number',tr('no se pasa')],
 ['runtime','device',tr('Dispositivo'),'select','auto,cpu,gpu'],
 ['runtime','ngl',tr('Capas en GPU (ngl)'),'number',''],
 ['server','reasoning_format','reasoning_format','select',',none,auto,deepseek'],
 ['server','parallel_slots',tr('Peticiones en paralelo'),'number',''],
 ['server','cache_reuse','cache_reuse','number',tr('no se pasa')],
 ['server','host',tr('Escuchar en'),'select','127.0.0.1,0.0.0.0'],
];
async function admPost(path,body){
  const r=await fetch('/api/admin/'+path,{method:'POST',headers:{'Content-Type':'application/json','X-Kasaii-Admin':'1'},body:JSON.stringify(body||{})});
  const d=await r.json().catch(()=>({}));if(!r.ok)throw new Error(d.error||r.statusText);
  if(d.job)admWatch(d.job);return d}
function admErr(e){alert(e.message||e)}
async function admLoad(force){
  let st;
  try{st=await api('/api/admin/state')}catch(e){
    $('tb-unavailable').style.display='';$('tb-main').style.display='none';
    $('tb-unavailable').innerHTML='<strong>'+tr('Gestión no disponible.')+'</strong> '+esc(e.message)+'<br><span class="tb-hint">'+tr('Instala con {a} (o {b}) para gestionar modelos y motor desde aquí.',{a:'<code>kasaii install</code>',b:'<code>./kasaii.sh</code>'})+'</span>';
    $('tb-head-srv-t').textContent=tr('sin gestión');return}
  $('tb-unavailable').style.display='none';$('tb-main').style.display='';
  adm.st=st;if(force)adm.dirty=false;admRender();
  if(st.job&&st.job.state==='running'&&adm.jobId!==st.job.id)admWatch(st.job);
  const wz=st.wizard&&st.wizard.show;
  if(wz&&!wiz.open)wizShow();else if(wiz.open)wizRender();
  if(!adm.autoOpened){adm.autoOpened=true;
    if(!wz&&(!st.engine.installed||!st.active.present)&&state.open===null)togglePanel('top')}
}
function srvText(s,ses){return s.health==='ok'?['ok',tr('En marcha')]:s.health==='loading'?['warn',tr('Cargando el modelo…')]:
  s.port_busy?['bad',tr('Puerto ocupado por otro programa')]:s.pid?['warn',tr('Arrancando…')]:
  (ses&&ses.slept_at)?['',tr('Dormido · despierta con tu próxima pregunta')]:['',tr('Detenido')]}
function admRender(){
  const st=adm.st;if(!st)return;const s=st.server,e=st.engine;
  const [cls,txt]=srvText(s,st.session);
  for(const id of ['tb-head-dot','tb-srv-dot'])$(id).className='dot '+cls;
  $('tb-head-srv-t').textContent=e.installed?tr('Motor: {s}',{s:txt.toLowerCase()}):tr('Motor no instalado');
  $('tb-head-model').textContent=st.active.label+(st.active.present?'':' '+tr('(sin descargar)'));
  $('tb-srv-t').textContent=txt;
  $('tb-srv-sub').innerHTML=`API <code>${esc(s.api_url)}</code> · alias <code>${esc(s.alias)}</code><br>${esc(s.device.toUpperCase())} · ${tn(s.threads,'{n} hilo','{n} hilos')}`+(s.pid?` · PID ${s.pid}`:'');
  const running=s.running,busy=st.job&&st.job.state==='running'||adm.jobId&&adm.jobRunning;
  $('tb-srv-start').disabled=running||!e.installed||!st.active.present;$('tb-srv-stop').disabled=!running;$('tb-srv-restart').disabled=!running;
  // modelo activo
  $('tb-act-t').textContent=st.active.label;
  const act=st.models.find(m=>m.active)||{};
  $('tb-act-sub').innerHTML=act.present?`<code>${esc(act.path)}</code>`:tr('Falta descargarlo')+(act.partial?' '+tr('(descargado {p}, se reanuda)',{p:esc(act.partial)}):'');
  $('tb-act-actions').innerHTML=act.present?`<button type="button" class="btn sm" onclick="admInfo(${ja(act.id)})">${tr('ℹ Analizar GGUF')}</button>`:
    `<button type="button" class="btn primary sm" onclick="admDownload(${ja(act.id)})">${tr('⬇ Descargar')}</button>`;
  // motor
  if(e.installed){$('tb-eng-t').innerHTML='<span class="dot ok"></span>'+esc((e.method==='prebuilt'?tr('Binarios oficiales')+' ':e.method==='source'?tr('Compilado')+' ':'')+(e.version||''));
    $('tb-eng-sub').innerHTML=`<code>${esc(e.bin_dir)}</code>`;$('tb-eng-actions').innerHTML='';}
  else{$('tb-eng-t').innerHTML='<span class="dot bad"></span>'+tr('No instalado');
    $('tb-eng-sub').textContent=tr('Se instala el motor y se descarga el modelo activo ({m}).',{m:st.active.label});
    $('tb-eng-actions').innerHTML=`<button type="button" class="btn primary" onclick="admInstall()">${tr('⬇ Instalar Maple')}</button>`;}
  // tabla de modelos
  $('tb-models').innerHTML=st.models.map(m=>{
    const estado=m.present?(m.external?tr('✔ fichero local'):tr('✔ descargado')):m.partial?tr('parcial ({p})',{p:esc(m.partial)}):(m.kind==='catalog'?tr('se descarga al usarlo'):'—');
    const b=[];
    if(!m.present&&m.url)b.push(`<button type="button" class="btn sm" onclick="${m.kind==='catalog'?'admPrepare':'admDownload'}(${ja(m.id)})">${tr('⬇ Descargar')}</button>`);
    if(!m.active)b.push(`<button type="button" class="btn sm${m.present?' primary':''}" onclick="admUse(${ja(m.id)})">${tr('★ Usar')}</button>`);
    b.push(rvButton(m));
    if(m.present)b.push(`<button type="button" class="ibtn" title="${esc(tr('Analizar GGUF'))}" onclick="admInfo(${ja(m.id)})">ℹ</button>`);
    if(m.kind==='custom'||m.present||m.partial)b.push(`<button type="button" class="ibtn" title="${esc(m.kind==='custom'?tr('Quitar de la lista'):tr('Borrar el fichero'))}" onclick="admRemove(${ja(m.id)})">🗑</button>`);
    const extra=m.kind==='catalog'?modelExtra(m):'';
    return `<tr class="${m.active?'active':m.reviewer?'reviewer':''}"><td>${m.active?'★':m.reviewer?'🦅':''}</td><td>${m.icon?esc(m.icon)+' ':''}${esc(m.label)}${m.experimental?' <span class="badge setup">'+tr('🧪 experimental')+'</span>':''}${m.reviewer?'<span class="rv-badge">'+tr('🦅 Revisor')+'</span>':''}</td><td><code>${esc(m.alias)}</code></td>
      <td>${esc(m.size_hint)}</td><td>${estado}</td><td class="nt">${esc(m.notes)}${extra}</td><td class="act">${b.join(' ')}</td></tr>`}).join('');
  // ajustes (no pisar lo que se está editando)
  if(!adm.dirty)admRenderSettings();
  // instalación del motor
  const ec=e.cfg,dm=e.default_method==='source'?tr('compilar'):tr('binarios oficiales');
  $('tb-eng-method').innerHTML=[['auto',tr('Automático (aquí: {m})',{m:dm})],['prebuilt',tr('Binarios oficiales de GitHub (rápido, sin compilador)')],['source',tr('Compilar desde código (más rápido; requiere compilador)')]]
    .map(([v,l])=>`<label><input type="radio" name="tb-meth" value="${v}" ${ec.method===v?'checked':''}/> ${esc(l)}</label>`).join('');
  if(document.activeElement!==$('tb-eng-ver'))$('tb-eng-ver').value=ec.version||'';
  $('tb-eng-repo').value=ec.source_repo||'upstream';
  // servidores MCP
  $('tb-mcp-root').innerHTML='· <code>'+esc(st.mcp_root)+'</code>';
  $('tb-mcp').innerHTML=st.mcp.length?st.mcp.map(m=>{
    const est=(m.up?(m.pid?'<span class="dot ok"></span> '+tr('en marcha'):'<span class="dot ok"></span> '+tr('en marcha (externo)')):(m.managed?'<span class="dot"></span> '+tr('parado'):'<span class="dot"></span> '+tr('sin lanzador')))
      +(m.setup?' <span class="badge setup" title="'+esc(tr('Ábrelo en el panel 📚 de la izquierda para terminar'))+'">'+tr('⚙ pendiente de configurar')+'</span>':'');
    const b=[];if(m.managed&&!m.up)b.push(`<button type="button" class="btn sm" onclick="admMcp('start',${ja(m.key)})">▶</button>`);
    if(m.pid)b.push(`<button type="button" class="btn sm" onclick="admMcp('stop',${ja(m.key)})">■</button>`);
    return `<tr><td><strong>${esc(m.display_name)}</strong> <span class="tb-hint">${esc(m.key)}${m.enabled?'':' · '+tr('desactivado')}</span></td><td style="white-space:nowrap">${est}</td><td><code>${esc(m.url||'—')}</code></td><td class="act" title="${esc(m.log)}">${b.join(' ')}</td></tr>`}).join('')
    :'<tr><td colspan="4" class="tb-hint">'+tr('No hay servidores en la carpeta MCP.')+'</td></tr>';
  // servicios antiguos en segundo plano
  const bg=st.background_services||[];$('tb-bg').style.display=bg.length?'':'none';
  if(bg.length)$('tb-bg').innerHTML=`<h4>${tr('⚠ Servicios en segundo plano ({n})',{n:bg.length})}</h4><div class="tb-sub">${tr('Arrancan programas de {d} por su cuenta y se quedan activos aunque no uses KASAII. Ya no hacen falta: KASAII los arranca al abrirse y los para al apagarse.',{d:'<code>'+esc(st.ia_dir)+'</code>'})}</div>`+
    '<ul style="margin:0 0 10px;padding-left:18px;font-size:13px">'+bg.map(s=>`<li><code>${esc(s.name)}</code> · ${esc(s.kind)}${s.active?' · '+tr('activo'):''}<span class="tb-hint"> — ${tr('para volver a activarlo:')} <code>${esc(s.restore)}</code></span></li>`).join('')+'</ul>'+
    '<button type="button" class="btn primary sm" onclick="admServices()">'+tr('Desactivarlos (reversible)')+'</button>';
  admRenderCatalog(st);
  renderPrograms(st.programs||[]);
  // sesión
  if(!lanSt)lanLoad();
  const as=st.autostart||{};$('tb-autostart-l').style.display=as.supported?'inline-flex':'none';$('tb-autostart').checked=!!as.enabled;
  const se=st.session;$('tb-shortcuts').textContent=st.shortcuts?tr('Rehacer iconos'):tr('Crear iconos de escritorio y menú');
  $('tb-ses-t').innerHTML=(se.shutting_down?tr('Apagando…'):
    (s.running&&se.session.engine_idle_minutes?tr('El motor se dormirá en {n} min si no se usa.',{n:Math.ceil(se.sleeps_in_s/60)}):'')+
    (se.events.length?'<br>'+tr('Último:')+' '+esc(se.events[se.events.length-1]):''));
  $('tb-sys').innerHTML=`${esc(st.os)} ${esc(st.arch||'')} · IA_DIR <code>${esc(st.ia_dir)}</code> · KASAII ${esc(st.version)}`+
    (st.legacy_service?'<br>'+tr('⚠ Hay un servicio antiguo «maple-server» (de sistema). «Instalar Maple» se ofrece a quitarlo.'):'');
}
function reqText(r){   // requisitos de un modelo del catálogo: motor y memoria
  const o=[];if(!r)return o;
  if(r.engine_ok===false)o.push('⚠ '+tr('motor b{need} o posterior (tienes b{have})',{need:r.min_engine,have:r.engine_build}));
  else if(r.engine_ok===null&&r.min_engine)o.push(tr('motor b{need} o posterior',{need:r.min_engine}));
  if(r.ram_gb)o.push((r.ram_ok===false?'⚠ ':'')+tr('~{g} GB de RAM',{g:r.ram_gb})+(r.ram_total_gb?' '+tr('(tienes {t} GB)',{t:r.ram_total_gb}):''));
  return o}
function modelExtra(m){
  const o=reqText(m.requirements).map(esc);
  if(m.license)o.push(esc(tr('Licencia {l}',{l:m.license}))+(m.attribution?' · '+esc(m.attribution):''));
  if(m.homepage)o.push(`<a href="${esc(m.homepage)}" target="_blank" rel="noopener">${tr('ficha ↗')}</a>`);
  let sel='';const ef=m.reasoning_efforts||[];
  if(ef.length)sel=`<label class="tb-hint" style="display:inline-flex;gap:4px;align-items:center;margin-top:4px">${tr('Razonamiento')} <select onchange="admModelSet(${ja(m.id)},'reasoning_effort',this.value)">`+
    ef.map(x=>`<option value="${esc(x)}" ${((m.settings||{}).reasoning_effort||'')===x?'selected':''}>${esc(x)}</option>`).join('')+'</select></label>';
  return (o.length?'<br>'+o.join(' · '):'')+(sel?'<br>'+sel:'')}
async function admModelSet(id,key,value){try{await admPost('model/setting',{id,key,value});admLoad()}catch(e){admErr(e)}}
async function admPrepare(id,silent){
  const m=(adm.st.models||[]).find(x=>x.id===id);if(!m)return;
  const r=m.requirements||{},w=[tr('¿Descargar {m} ({s})?',{m:m.label,s:m.size_hint})];
  if(r.ram_ok===false)w.push(tr('⚠ Este equipo tiene {t} GB de RAM y el modelo necesita unos {g} GB: irá muy lento o no funcionará.',{t:r.ram_total_gb,g:r.ram_gb}));
  if(r.engine_ok===false)w.push(tr('Antes se actualizará el motor llama.cpp (necesita b{need} o posterior).',{need:r.min_engine}));
  if(m.license)w.push(tr('Licencia {l}',{l:m.license})+(m.attribution?' · '+m.attribution:''));
  if(!silent&&!confirm(w.join('\n\n')))return false;
  try{await admPost('model/prepare',{id});return true}catch(e){admErr(e);return false}}
function admRenderCatalog(st){
  const c=st.catalog||{rows:[]},u=st.update||{};
  // botón «Actualizar»: solo existe si hay una release más nueva
  const ub=$('tb-update-btn');ub.style.display=u.available?'':'none';$('tb-off-btn').style.marginLeft=u.available?'0':'auto';
  if(u.available){ub.textContent=tr('⬆ Actualizar a {v}',{v:u.latest});ub.title=tr('KASAII {v} disponible (tienes {c})',{v:u.latest,c:u.current})+(u.notes?'\n\n'+u.notes.slice(0,600):'')}
  const nNew=c.rows.filter(r=>r.new).length,nUpd=c.rows.filter(r=>r.update).length;
  const hc=$('tb-head-cat');hc.style.display=(nNew||nUpd)?'':'none';
  hc.innerHTML='<span class="ico-store"></span> '+esc([nNew?tn(nNew,'{n} nuevo','{n} nuevos'):'',nUpd?tn(nUpd,'{n} por actualizar','{n} por actualizar'):''].filter(Boolean).join(' · '));
  $('tb-cat-src').textContent=c.configured?('· '+(c.source==='remoto'?'GitHub':tr('incluido en KASAII'))+(c.updated?' · '+c.updated:'')+(c.fetched_at?' · '+tr('comprobado {d}',{d:fmtDT(c.fetched_at*1000)}):'')):'';
  $('tb-cat-msg').innerHTML=!c.configured?tr('Aún no está configurado el repositorio de KASAII en GitHub (ajuste {k} en {f}). Cuando lo esté, aquí aparecerán los servidores que se pueden instalar.',{k:'<code>kasaii.github_repo</code>',f:'<code>kasaii_config.json</code>'}):
    c.error?tr('⚠ No se pudo descargar el catálogo: {e} · se muestra la última copia.',{e:esc(c.error)}):
    c.rows.length?tr('Cada servidor se descarga de su repositorio, en la versión fijada por el catálogo, y se instala en la carpeta MCP. KASAII lo arranca solo al terminar.'):tr('El catálogo está vacío por ahora.');
  if(c.configured&&!c.error&&c.rows.length){const nIns=c.rows.filter(r=>r.installed).length;
    $('tb-cat-msg').innerHTML=esc(tr('{n} servidores en el catálogo · {i} instalados',{n:c.rows.length,i:nIns}))+
      (nUpd?' · <strong>'+esc(tn(nUpd,'{n} por actualizar','{n} por actualizar'))+'</strong>':'')+(nNew?' · '+esc(tn(nNew,'{n} nuevo','{n} nuevos')):'')+
      ' — '+esc(tr('se instalan, actualizan y desinstalan desde la Tienda.'))}
  $('tb-upd').innerHTML=!u.configured?'':u.available?tr('⬆ Hay una versión nueva de KASAII: {v} (tienes {c})',{v:`<strong>${esc(u.latest)}</strong>`,c:esc(u.current)})+(u.url?` · <a href="${esc(u.url)}" target="_blank" rel="noopener">${tr('novedades ↗')}</a>`:'')+(u.appimage?' · '+tr('descarga el paquete nuevo desde la página'):''):
    `KASAII ${esc(u.current)} · ${u.latest?tr('es la última versión'):tr('sin releases publicadas todavía')}`+(u.checked_at?' · '+tr('comprobado {d}',{d:fmtDT(u.checked_at*1000)}):'')+(u.error?' · ⚠ '+esc(u.error):'');
  // al abrir el panel, los «nuevos» dejan de serlo
  if(nNew&&state.open==='top'&&!adm.seenSent){adm.seenSent=true;setTimeout(()=>admPost('catalog/seen').catch(()=>{}),4000)}
}
/* 🌐 Modelo en la red de casa (webui/lan.py) */
let lanSt=null;
async function lanLoad(){try{lanSt=await api('/api/lan');lanRender()}catch(e){}}
async function lanPost(b){try{const r=await fetch('/api/lan',{method:'POST',headers:{'Content-Type':'application/json','X-Kasaii-Admin':'1'},body:JSON.stringify(b)});
  lanSt=await r.json();if(!r.ok)throw new Error(lanSt.error||r.status);lanRender()}catch(e){admErr(e);lanLoad()}}
function lanToggle(on){
  if(on&&!confirm(tr('Cualquier equipo de tu red que tenga la clave podrá usar el modelo. Es peligroso si tu red no es de confianza: una wifi compartida o sin contraseña, o un router con puertos abiertos a internet. La conexión no va cifrada. ¿Ofrecer el modelo en la red?'))){$('tb-lan-on').checked=false;return}
  lanPost({enabled:on})}
function lanRender(){const s=lanSt;if(!s)return;$('tb-lan-on').checked=!!s.enabled;
  const its=s.interfaces||[];let h='';
  if(!its.length)h+=`<div class="tb-sub">⚠ ${tr('No hay ninguna tarjeta de red conectada.')}</div>`;
  else h+=`<div class="tb-sub" style="display:flex;gap:8px;align-items:center;flex-wrap:wrap">${tr('Tarjeta de red:')} <select onchange="lanPost({iface:this.value})">`+
    its.map(i=>`<option value="${esc(i.name==='?'?i.ip:i.name)}"${(s.iface===i.name||s.iface===i.ip)?' selected':''}>${esc(i.name==='?'?tr('principal'):i.name)} · ${esc(i.ip)}${i.primary?' ★':''}</option>`).join('')+'</select></div>';
  if(s.enabled){
    if(s.error)h+=`<div class="tb-sub" style="color:var(--bad,#c33);margin-top:6px">⚠ ${esc(s.error)}</div>`;
    if(s.running)h+=`<div class="tb-sub" style="margin-top:8px">${tr('Dirección (base URL):')} <code>${esc(s.url)}</code> <button type="button" class="btn sm" onclick="navigator.clipboard.writeText(${ja(s.url)})">${tr('Copiar')}</button></div>`;
    h+=`<div class="tb-sub" style="margin-top:6px">${tr('Clave (API key):')} <code id="tb-lan-key">${esc(s.key?'••••••••'+s.key.slice(-4):'—')}</code>
      <button type="button" class="btn sm" onclick="const k=$('tb-lan-key');k.textContent=k.textContent.startsWith('•')?${ja(s.key)}:'••••••••'+${ja(s.key.slice(-4))}">${tr('Ver')}</button>
      <button type="button" class="btn sm" onclick="navigator.clipboard.writeText(${ja(s.key)})">${tr('Copiar')}</button>
      <button type="button" class="btn sm" onclick="if(confirm(tr('Los programas que usen la clave actual dejarán de funcionar hasta que pongas la nueva. ¿Cambiarla?')))lanPost({regenerate:true})">${tr('Cambiar clave')}</button></div>`;
    h+=`<div class="tb-hint" style="margin-top:6px">${tr('Nombre del modelo: cualquiera (se usa siempre el modelo en uso). Si el motor está dormido, la primera petición lo despierta. Mientras esté activado, KASAII no se apaga al cerrar las pestañas.')}</div>`;
    if(s.last)h+=`<div class="tb-hint">${tr('Última petición: {ip} · {n} en total',{ip:s.last.ip,n:s.requests})}</div>`;}
  $('tb-lan-body').innerHTML=h}
async function admAutostart(on){try{await admPost('autostart',{on})}catch(e){admErr(e)}admLoad()}
async function admCatRefresh(){const b=$('tb-cat-refresh');b.disabled=true;b.textContent=tr('Comprobando…');
  try{await admPost('catalog/refresh');adm.seenSent=false}catch(e){admErr(e)}finally{b.disabled=false;b.textContent=tr('↻ Comprobar novedades');admLoad()}}
async function admCatInstall(id,upd){const r=adm.st.catalog.rows.find(x=>x.id===id);if(!r)return;
  if(!confirm((upd?tr('¿Actualizar {name} {ref}?',{name:r.name,ref:r.ref||''}):tr('¿Instalar {name} {ref}?',{name:r.name,ref:r.ref||''}))+'\n\n'+tr('Se descargará de:')+'\n'+(r.repo||r.homepage||'')+'\n\n'+tr('y se ejecutará su instalador en este equipo.')+(r.system_deps?'\n\n'+tr('Necesita: {d}',{d:r.system_deps}):'')+(upd?'\n\n'+tr('Sus datos y su configuración se conservan.'):'')))return;
  try{await admPost('catalog/install',{id})}catch(e){admErr(e)}}
async function admCatRemove(id){const r=adm.st.catalog.rows.find(x=>x.id===id);if(!r)return;
  const sw=((typeof sto!=='undefined'&&sto.rows||[]).find(x=>x.id===id)||{}).uninstall_warning;   // aviso del propio servidor
  if(!confirm(tr('¿Desinstalar {name}?',{name:r.name})+'\n\n'+tr('Se para y su carpeta se mueve a MCP/.papelera (sus datos no se pierden; puedes borrarla después).')+(sw?'\n\n⚠ '+sw:'')))return;
  try{await admPost('catalog/uninstall',{id})}catch(e){admErr(e)}}
async function admUpdate(){const u=(adm.st||{}).update||{};if(!u.available)return;
  if(u.appimage){window.open(u.url,'_blank','noopener');return}
  if(!confirm(tr('¿Actualizar KASAII de {c} a {v}?',{c:u.current,v:u.latest})+'\n\n'+tr('Se descarga desde GitHub y la WebUI se reinicia; esta página se recargará sola. Los chats, modelos y servidores MCP no se tocan.')))return;
  try{await admPost('update')}catch(e){admErr(e)}}
function admRenderSettings(){
  const st=adm.st,v=st.settings;
  $('tb-set').innerHTML=SET_FIELDS.map(([sec,key,label,type,extra])=>{
    const val=v[sec][key],id=`tb-s-${sec}-${key}`;
    if(type==='select')return `<label>${esc(label)}<select id="${id}" data-sec="${sec}" data-key="${key}" onchange="adm.dirty=true">`+
      extra.split(',').map(o=>`<option value="${esc(o)}" ${String(val??'')===o?'selected':''}>${esc(o||tr('(por defecto)'))}</option>`).join('')+'</select></label>';
    return `<label>${esc(label)}<input id="${id}" type="number" step="any" data-sec="${sec}" data-key="${key}" value="${val??''}" placeholder="${esc(extra)}" oninput="adm.dirty=true"/></label>`}).join('')+
     `<label>${tr('Puerto de la WebUI')}<input id="tb-s-webui" type="number" value="${st.webui_port}" oninput="adm.dirty=true"/></label>`;
  const ss=v.session||{};
  $('tb-ses-form').innerHTML=
    `<label>${tr('Dormir el motor tras (min sin uso · 0 = nunca)')}<input type="number" min="0" data-sec="session" data-key="engine_idle_minutes" value="${ss.engine_idle_minutes??10}" oninput="adm.dirty=true"/></label>`+
    `<label>${tr('Apagar KASAII sin pestañas abiertas tras (min · 0 = nunca)')}<input type="number" min="0" data-sec="session" data-key="shutdown_minutes" value="${ss.shutdown_minutes??10}" oninput="adm.dirty=true"/></label>`+
    `<label style="flex-direction:row;align-items:center;gap:6px"><input type="checkbox" data-sec="session" data-key="start_engine" ${ss.start_engine!==false?'checked':''} onchange="adm.dirty=true"/> ${tr('Arrancar el motor al abrir KASAII')}</label>`+
    `<label style="flex-direction:row;align-items:center;gap:6px"><input type="checkbox" data-sec="session" data-key="start_mcp" ${ss.start_mcp!==false?'checked':''} onchange="adm.dirty=true"/> ${tr('Arrancar los servidores MCP al abrir')}</label>`;
}
async function admSave(restart){
  const body={restart};
  document.querySelectorAll('#top [data-sec]').forEach(el=>{(body[el.dataset.sec]=body[el.dataset.sec]||{})[el.dataset.key]=el.type==='checkbox'?el.checked:el.value});
  const oldWeb=adm.st.webui_port;body.webui_port=$('tb-s-webui').value;
  try{const d=await admPost('settings',body);adm.dirty=false;
    $('tb-set-msg').textContent=restart&&!d.job?tr('Guardado (el motor no estaba en marcha).'):tr('Guardado.');
    if(String(oldWeb)!==String(body.webui_port))alert(tr('Puerto de la WebUI cambiado. Se aplicará al reiniciar la WebUI (kasaii webui restart) en {u}',{u:'http://127.0.0.1:'+body.webui_port}));
    await admLoad();loadMeta().catch(()=>{})}catch(e){admErr(e)}
}
async function admSrv(a){
  try{if(a==='stop'&&!confirm(tr('¿Detener el motor? El chat dejará de responder.')))return;
    $('tb-srv-t').textContent=a==='start'?tr('Arrancando…'):a==='stop'?tr('Deteniendo…'):tr('Reiniciando…');
    await admPost('server/'+a);setTimeout(admLoad,400)}catch(e){admErr(e);admLoad()}}
async function admDownload(id){try{await admPost('model/download',{id})}catch(e){admErr(e)}}
async function admUse(id){const m=(adm.st&&adm.st.models||[]).find(x=>x.id===id);
  if(m&&m.reviewer)alert(tr('{m} era el revisor de los debates. Como pasa a ser el modelo en uso, el revisor vuelve a ser el de cada receta.',{m:m.label}));
  try{await admPost('model/use',{id});await admLoad();loadMeta().catch(()=>{})}catch(e){admErr(e)}}
/* 🦅 Revisor: el modelo que revisa en los debates (uno solo; nunca el modelo en uso) */
function rvButton(m){
  if(m.active)return `<button type="button" class="btn sm" disabled title="${esc(tr('Es el modelo en uso: el revisor tiene que ser otro.'))}">${tr('🦅 Revisor')}</button>`;
  if(m.reviewer)return `<button type="button" class="btn sm rv-on" title="${esc(tr('Pulsa para volver al revisor de cada receta.'))}" onclick="admReviewer(null)">${tr('🦅 Quitar revisor')}</button>`;
  return `<button type="button" class="btn sm" title="${esc(tr('Usar este modelo como revisor en los debates (agente revisor).'))}" onclick="admReviewer(${ja(m.id)})">${tr('🦅 Revisor')}</button>`}
async function admReviewer(id){
  if(id){const ms=adm.st&&adm.st.models||[],m=ms.find(x=>x.id===id),act=ms.find(x=>x.active);
    if(m&&act&&m.family&&m.family===act.family&&!confirm(tr('{m} es de la misma familia que el modelo en uso ({a}): suelen compartir los mismos fallos, y un revisor de otra familia los detecta mejor. ¿Usarlo igualmente?',{m:m.label,a:act.label})))return;}
  try{await admPost('reviewer',{id});await admLoad();if($('k-store').classList.contains('open'))storeRender()}catch(e){admErr(e)}}
async function admInfo(id){try{const d=await api('/api/admin/model/info?id='+encodeURIComponent(id));alert(d.path+'\n\n'+d.summary)}catch(e){admErr(e)}}
async function admRemove(id){
  const m=adm.st.models.find(x=>x.id===id);if(!m)return;
  const q=m.kind==='custom'?(m.external?tr('¿Quitar «{m}» de la lista? (tu fichero no se borra)',{m:m.label}):tr('¿Quitar «{m}» y borrar su fichero descargado?',{m:m.label}))
    :tr('¿Borrar el fichero de {m}?',{m:m.label});
  if(!confirm(q))return;try{await admPost('model/remove',{id});await admLoad();loadMeta().catch(()=>{})}catch(e){admErr(e)}}
async function admAdd(){
  const source=$('tb-add-src').value.trim();if(!source){$('tb-add-src').focus();return}
  try{await admPost('model/add',{source,alias:$('tb-add-alias').value.trim(),use:$('tb-add-use').checked,allow_non_ternary:$('tb-add-any').checked});
    $('tb-add-src').value='';$('tb-add-alias').value=''}catch(e){admErr(e)}}
function engChoice(){const r=document.querySelector('input[name=tb-meth]:checked');
  return {method:r?r.value:'auto',source_repo:$('tb-eng-repo').value,version:$('tb-eng-ver').value.trim()}}
async function admEngine(){if(!confirm(tr('¿Instalar o actualizar el motor llama.cpp? Si compila, puede tardar 5-15 min.')))return;
  try{await admPost('engine/install',engChoice())}catch(e){admErr(e)}}
async function admInstall(){
  try{await admPost('install',{method:engChoice().method})}catch(e){admErr(e)}}
async function admMcp(a,key){try{const d=await admPost('mcp/'+a,key?{key}:{});if(!d.job)setTimeout(admLoad,300)}catch(e){admErr(e)}}
async function admServices(){if(!confirm(tr('¿Desactivar estos servicios en segundo plano? Se puede deshacer (se muestra cómo).')))return;try{await admPost('services/disable')}catch(e){admErr(e)}}
async function admShortcuts(){try{await admPost('shortcuts')}catch(e){admErr(e)}}
function kOff(msg){if(msg)$('k-off-p').textContent=msg;$('k-off').style.display='flex';adm.off=true;
  // cuando KASAII se vuelva a abrir (desde su icono), esta pestaña se recarga sola
  clearInterval(adm.backTimer);adm.backTimer=setInterval(async()=>{try{const r=await fetch('/api/apps',{cache:'no-store'});if(r.ok)location.reload()}catch(e){}},3000)}
async function admShutdown(){
  if(!confirm(tr('¿Apagar KASAII? Se paran el motor, los servidores MCP que arrancó y esta WebUI.')))return;
  try{await admPost('shutdown')}catch(e){}kOff()}
async function kBeat(){
  if(adm.off)return;
  try{const r=await fetch('/api/admin/heartbeat');if(!r.ok)throw 0;adm.beatFail=0;
    try{const j=await r.json(),k=(j&&j.keep_alive)||[],e=$('tb-head-keep');e.style.display=k.length?'':'none';
      if(k.length)e.textContent='🔌 '+tr('KASAII sigue encendido por {s}',{s:k.map(x=>x==='la red de casa'?tr('la red de casa'):x).join(', ')})}catch(e){}}
  catch(e){if(++adm.beatFail>=2)kOff(tr('KASAII no responde: se ha apagado o se ha cerrado. Vuelve a abrirlo con su icono.'))}}
adm.beatFail=0;setInterval(kBeat,30000);kBeat();
async function admCancel(){try{await admPost('job/cancel')}catch(e){admErr(e)}}
function admHideJob(){adm.hideJob=true;$('tb-job').style.display='none'}
function admWatch(job){
  if(adm.jobId!==job.id){adm.jobId=job.id;adm.jobSince=0;$('tb-log').textContent='';adm.hideJob=false}
  adm.jobRunning=true;admJobRender(job);clearTimeout(adm.jobTimer);adm.jobTimer=setTimeout(admPoll,500)}
async function admPoll(){
  let d;try{d=await api('/api/admin/job?since='+adm.jobSince)}catch(e){adm.jobTimer=setTimeout(admPoll,2000);return}
  const j=d.job;if(!j)return;admJobRender(j);
  if(j.state==='running')adm.jobTimer=setTimeout(admPoll,700);
  else{adm.jobRunning=false;admLoad();loadMeta().catch(()=>{});loadMcp().catch(()=>{});appsLoad().catch(()=>{});
    if($('k-store').classList.contains('open'))storeLoad();
    if(j.state==='error'){$('tb-log-wrap').open=true}}}
function admJobRender(j){
  if(j.lines&&j.lines.length){const lg=$('tb-log');const atEnd=lg.scrollTop+lg.clientHeight>=lg.scrollHeight-20;
    lg.textContent+=j.lines.join('\n')+'\n';if(lg.textContent.length>200000)lg.textContent=lg.textContent.slice(-150000);
    if(atEnd)lg.scrollTop=lg.scrollHeight}
  adm.jobSince=j.next;
  wizJob(j);instJob(j);
  const run=j.state==='running';
  if(!adm.hideJob)$('tb-job').style.display='';
  $('tb-job-title').textContent=j.title;
  $('tb-job-state').textContent=run?tr('en curso · {s} s',{s:Math.round(j.elapsed)}):j.state==='done'?tr('✔ terminado'):j.state==='cancelled'?tr('cancelado'):'❌ '+(j.error||tr('error'));
  $('tb-job-state').className=j.state==='error'?'err':'tb-hint';
  $('tb-job-cancel').style.display=run?'':'none';$('tb-job-close').style.display=run?'none':'';
  const pr=$('tb-job-prog');
  if(run&&j.progress&&j.progress.steps){pr.value=1000*j.progress.done/Math.max(1,j.progress.total);$('tb-job-prog-t').textContent=`${j.progress.text} · ${j.progress.label}`}
  else if(run&&j.progress&&j.progress.total){pr.value=1000*j.progress.done/j.progress.total;$('tb-job-prog-t').textContent=`${j.progress.label} · ${Math.round(100*j.progress.done/j.progress.total)} % · ${j.progress.text}`}
  else if(run){pr.removeAttribute('value');$('tb-job-prog-t').textContent=j.progress?`${j.progress.label} · ${j.progress.text}`:''}
  else{pr.value=j.state==='done'?1000:0;$('tb-job-prog-t').textContent=''}
  const hj=$('tb-head-job'),hb=$('tb-head-bar');hj.style.display=run?'':'none';hb.style.display=run?'block':'none';
  if(run){const p=j.progress;
    hj.textContent='⏳ '+j.title+(p?(p.steps?' · '+p.text+(p.label?' · '+p.label:''):(p.total?` ${Math.round(100*p.done/p.total)} %`:'')):'');
    hj.title=hj.textContent;
    if(p&&p.total)hb.value=Math.max(20,1000*p.done/p.total);else hb.removeAttribute('value')}
}

/* ───────── Programas externos que necesitan permisos de administrador ───────── */
function renderPrograms(list){
  const box=$('tb-progs');box.style.display=list.length?'':'none';if(!list.length){box.innerHTML='';return}
  box.innerHTML='<h4 style="margin:0 0 4px">'+tr('🔑 Programas que faltan')+'</h4><div class="tb-hint" style="margin-bottom:4px">'+tr('Algunos servidores MCP necesitan programas del sistema. KASAII no instala nada con permisos de administrador sin que pulses el botón.')+'</div>'+
    list.map(p=>{const why=p.why?' — '+esc(p.why):'',opt=p.optional?' <span class="badge">'+tr('opcional')+'</span>':'';
      let act='';
      if(p.method==='admin')act=`<button type="button" class="btn primary sm" onclick="progInstall(${ja(p.server)},${ja(p.name)})">${tr('🔑 Instalar (pide la contraseña)')}</button><code class="tb-hint">${esc(p.command)}</code>`;
      else if(p.method==='download')act=`<a class="btn primary sm" href="${esc(p.url)}" target="_blank" rel="noopener">${tr('⬇ Descargar el instalador')}</a>`+(p.post?'<span class="tb-hint">'+esc(p.post)+'</span>':'');
      else act='<span class="tb-hint">'+tr('Instálalo con el gestor de programas de tu sistema y pulsa «Comprobar de nuevo».')+'</span>';
      return `<div class="prog-row"><span><strong>${esc(p.server_name)}</strong> ${tr('necesita')} «${esc(p.name)}»${why}${opt}</span>${act}</div>`}).join('')+
    `<div class="tb-row" style="margin:6px 0 0"><button type="button" class="btn sm" onclick="progRecheck()">${tr('↻ Comprobar de nuevo')}</button></div>`}
async function progInstall(server,name){
  if(!confirm(tr('KASAII va a instalar «{n}». El sistema te pedirá la contraseña de administrador.',{n:name})))return;
  try{await admPost('program/install',{server,name});if(state.open!=='top')togglePanel('top')}catch(e){admErr(e)}}
async function progRecheck(){try{const d=await admPost('program/recheck');renderPrograms(d.programs||[])}catch(e){admErr(e)}}

/* ───────── Asistente de primera puesta en marcha: idioma → modelo → herramientas → listo ───────── */
const TIER_NAME={recommended:tr('Recomendadas'),optional:tr('Opcionales'),extra:tr('Extra')};
const WZ_FLAGS={
  es:'<svg viewBox="0 0 3 2" preserveAspectRatio="none"><rect width="3" height="2" fill="#AA151B"/><rect y=".5" width="3" height="1" fill="#F1BF00"/></svg>',
  en:'<svg viewBox="0 0 60 30" preserveAspectRatio="xMidYMid slice"><clipPath id="wz-uk-t"><path d="M30,15h30v15zv15h-30zh-30v-15zv-15h30z"/></clipPath><rect width="60" height="30" fill="#012169"/><path d="M0,0L60,30M60,0L0,30" stroke="#fff" stroke-width="6"/><path d="M0,0L60,30M60,0L0,30" clip-path="url(#wz-uk-t)" stroke="#C8102E" stroke-width="4"/><path d="M30,0v30M0,15h60" stroke="#fff" stroke-width="10"/><path d="M30,0v30M0,15h60" stroke="#C8102E" stroke-width="6"/></svg>',
  fr:'<svg viewBox="0 0 3 2" preserveAspectRatio="none"><rect width="1" height="2" fill="#002395"/><rect x="1" width="1" height="2" fill="#fff"/><rect x="2" width="1" height="2" fill="#ED2939"/></svg>',
  it:'<svg viewBox="0 0 3 2" preserveAspectRatio="none"><rect width="1" height="2" fill="#009246"/><rect x="1" width="1" height="2" fill="#fff"/><rect x="2" width="1" height="2" fill="#CE2B37"/></svg>',
  de:'<svg viewBox="0 0 5 3" preserveAspectRatio="none"><rect width="5" height="3" fill="#000"/><rect y="1" width="5" height="2" fill="#DD0000"/><rect y="2" width="5" height="1" fill="#FFCE00"/></svg>'};
const WZ_LANGS=[['es','Español'],['en','English'],['fr','Français'],['it','Italiano'],['de','Deutsch']];
const wiz={open:false,step:0,lang:null,model:null,checked:null,busy:null,err:null,lines:[],imp:{open:false,path:'',move:true,picking:false,avail:true}};
/* últimas líneas del registro de la tarea (desplegable) cuando algo falla; el registro completo está en logs/tareas.log */
function logTail(lines){if(!lines||!lines.length)return '';
  return `<details class="wz-log"><summary>${tr('Ver el registro')}</summary><pre>${esc(lines.slice(-30).join('\n'))}</pre></details>`}
function wizData(){return (adm.st&&adm.st.wizard)||{}}
function wizShow(){
  if(wiz.open)return;wiz.open=true;
  let s=0;try{s=parseInt(localStorage.getItem('kasaii-wizard')||'0',10)||0}catch(e){}
  wiz.step=Math.max(0,Math.min(3,s));wiz.lang=LANG;
  const job=adm.st&&adm.st.job;if(job&&job.state==='running')wiz.busy=wiz.step===2?'servers':'model';
  const sh=$('k-wizard-sheet');
  sh.innerHTML=`<div class="wz-head" id="wz-head"></div><div class="wz-view"><div class="wz-track" id="wz-track">${[0,1,2,3].map(i=>`<section class="wz-card" id="wz-c${i}"></section>`).join('')}</div></div><div class="wz-foot" id="wz-foot"></div>`;
  $('k-wizard').classList.add('open');wizRender()}
function wizGo(n){wiz.step=Math.max(0,Math.min(3,n));wiz.err=null;try{localStorage.setItem('kasaii-wizard',String(wiz.step))}catch(e){}wizRender()}
function wizRender(){
  if(!wiz.open)return;const w=wizData(),names=[tr('Idioma'),tr('Modelo de IA'),tr('Herramientas'),tr('¡Listo!')];
  $('wz-head').innerHTML=names.map((n,i)=>`<div class="wz-dot${i===wiz.step?' on':i<wiz.step?' done':''}"><i></i>${i+1}. ${esc(n)}</div>`).join('');
  $('wz-track').style.transform=`translateX(-${wiz.step*100}%)`;
  wizCard0();wizCard1(w);wizCard2(w);wizCard3();
  // solo la tarjeta visible se puede usar con el teclado
  [0,1,2,3].forEach(i=>{const c=$('wz-c'+i);c.inert=i!==wiz.step;c.setAttribute('aria-hidden',String(i!==wiz.step))});
  const run=!!wiz.busy,b=[];
  b.push(`<button type="button" class="btn" ${wiz.step===0||run?'disabled':''} onclick="wizGo(wiz.step-1)">‹ ${tr('Atrás')}</button><span class="sp"></span>`);
  if(wiz.step===0)b.push(`<button type="button" class="btn primary" onclick="wizNext0()">${tr('Siguiente')} ›</button>`);
  if(wiz.step===1){const m=wizModelRow(w);
    if(run)b.push(`<button type="button" class="btn primary" disabled>${tr('Descargando…')}</button>`);
    else if(m&&m.present)b.push(`<button type="button" class="btn primary" onclick="wizGo(2)">${tr('Siguiente')} ›</button>`);
    else b.push(`<button type="button" class="btn primary" ${m?'':'disabled'} onclick="wizModel()">⬇ ${tr('Descargar')}</button>`)}
  if(wiz.step===2){const todo=wizTodo(w);
    b.push(`<button type="button" class="btn primary" ${run?'disabled':''} onclick="wizNext2()">${run?tr('Instalando…'):todo.length?'⬇ '+tr('Instalar y seguir'):tr('Siguiente')+' ›'}</button>`)}
  if(wiz.step===3)b.push(`<button type="button" class="btn primary" onclick="wizFinish()">${tr('Empezar a usar KASAII')}</button>`);
  $('wz-foot').innerHTML=b.join('')}
function wizCard0(){
  $('wz-c0').innerHTML=`<h2>${tr('¡Hola! Te damos la bienvenida a KASAII')}</h2><div class="sub">${tr('Tu inteligencia artificial en casa, en tu ordenador. Primero, elige el idioma.')}</div>
    <div class="wz-langs" role="radiogroup">`+WZ_LANGS.map(([c,n])=>`<button type="button" role="radio" aria-checked="${wiz.lang===c}" class="wz-lang${wiz.lang===c?' on':''}" onclick="wiz.lang='${c}';wizRender()">${WZ_FLAGS[c]}<span>${n}</span></button>`).join('')+
    `</div><p class="tb-hint" style="margin-top:16px">${tr('Puedes cambiarlo cuando quieras en el panel ⚙️ Configuración, a la derecha.')}</p>`}
async function wizNext0(){
  if(wiz.lang===LANG)return wizGo(1);
  try{localStorage.setItem('kasaii-wizard','1')}catch(e){}
  try{const r=await fetch('/api/lang',{method:'POST',headers:{'Content-Type':'application/json','X-Kasaii-Admin':'1'},body:JSON.stringify({language:wiz.lang})});
    const d=await r.json().catch(()=>({}));if(!r.ok)throw new Error(d.error||r.statusText);location.reload()}catch(e){alert(e.message||e)}}
function wizModelRow(w){const ms=w.models||[];
  if(!wiz.model){const act=ms.find(m=>m.active&&m.present);wiz.model=(act||ms.find(m=>m.id===w.default)||ms[0]||{}).id||null}
  return ms.find(m=>m.id===wiz.model)}
function wizCard1(w){
  const ms=w.models||[],sel=wizModelRow(w),run=wiz.busy==='model';
  const opt=m=>{const r=m.requirements||{},low=r.ram_ok===false&&!m.allow_low,on=m.id===wiz.model;
    const tags=[m.recommended?'<span class="badge ok">'+tr('Recomendado')+'</span>':'',m.experimental?'<span class="badge setup">'+tr('🧪 experimental')+'</span>':'',m.present?'<span class="badge ok">'+tr('✔ descargado')+'</span>':''].join(' ');
    return `<label class="wz-opt${on?' on':''}${low?' off':''}"><input type="radio" name="wz-model" value="${esc(m.id)}" ${on?'checked':''} ${low||run?'disabled':''} onchange="wiz.model=this.value;wizRender()"/>
      <span class="ci">${esc(m.icon||'🍁')}</span><span style="flex:1"><strong>${esc(m.label)}</strong> <span class="tb-hint">📦 ${esc(m.size_hint||'')}</span> ${tags}<br><span class="tb-hint">${esc(m.notes||'')}</span>
      ${r.ram_gb?'<br><span class="tb-hint">'+(r.ram_ok===false?'⚠ ':'')+tr('Necesita unos {g} GB de RAM; este equipo tiene {t} GB.',{g:r.ram_gb,t:r.ram_total_gb??'?'})+'</span>':''}</span></label>`};
  let extra='';
  if(run)extra=`<div class="wz-prog"><div class="l" id="wz-prog-l">${tr('Empezando…')}</div><progress id="wz-prog" max="1000"></progress><div class="t" id="wz-prog-t"></div></div>`;
  else if(wiz.err)extra=`<div class="wz-prog err">❌ ${esc(wiz.err)}<br><span class="tb-hint">${tr('Pulsa «Descargar» para reintentar: lo que ya se descargó no se pierde.')}</span>${logTail(wiz.lines)}</div>`;
  else if(sel&&!sel.present)extra=`<p class="tb-hint">${w.engine_installed?'':tr('También se instalará el motor que hace funcionar el modelo (llama.cpp).')+(w.engine_method==='source'?' '+tr('Se compila en tu equipo: puede tardar entre 5 y 15 minutos.'):'')+' '}${tr('No se puede seguir hasta que termine la descarga.')}</p>`;
  $('wz-c1').innerHTML=`<h2>${tr('Elige el cerebro de tu IA')}</h2><div class="sub">${tr('Son modelos ternarios: funcionan bien sin tarjeta gráfica. Se descargan una sola vez y todo queda en tu ordenador.')}</div>`+
    (ms.length?ms.map(opt).join(''):'<p class="muted">'+tr('No hay modelos disponibles.')+'</p>')+extra+
    wizImportBox(run)}
/* «Ya tengo un modelo»: se elige el .gguf con el diálogo del sistema (o se pega la ruta) y se mueve o copia a su sitio */
function wizImportBox(run){const im=wiz.imp;
  if(!im.open)return `<p style="margin-top:12px"><a href="#" class="tb-hint" onclick="event.preventDefault();${run?'':'wiz.imp.open=true;wizRender()'}">${tr('Ya tengo un modelo: elegir el fichero .gguf')}</a></p>`;
  return `<div class="wz-prog" style="margin-top:12px"><div class="l">${tr('Usar un modelo que ya tienes')}</div>
    ${im.avail?`<div class="tb-row"><button type="button" class="btn" ${im.picking||run?'disabled':''} onclick="wizPick()">📂 ${tr('Elegir el fichero .gguf…')}</button>
      <span class="tb-hint">${im.picking?tr('Se ha abierto una ventana para elegirlo (puede quedar detrás del navegador).'):''}</span></div>`
    :`<p class="tb-hint">${tr('Escribe o pega la ruta completa del fichero:')}</p><input type="text" style="width:100%" placeholder="/home/…/modelo.gguf" value="${esc(im.path)}" oninput="wiz.imp.path=this.value">`}
    ${im.avail&&im.path?`<p style="margin:8px 0;word-break:break-all"><code>${esc(im.path)}</code></p>`:''}
    <label style="display:flex;gap:8px;align-items:center;margin-top:8px;font-size:13px"><input type="checkbox" ${im.move?'checked':''} onchange="wiz.imp.move=this.checked">
      <span>${tr('Moverlo a la carpeta de KASAII (si lo desmarcas, se copia y el original se queda donde está)')}</span></label>
    <div class="tb-row" style="margin-top:10px"><button type="button" class="btn primary" ${im.path.trim()&&!run?'':'disabled'} onclick="wizImport()">${tr('Usar este fichero')}</button>
      <button type="button" class="btn" onclick="wiz.imp.open=false;wizRender()">${tr('Cancelar')}</button></div></div>`}
async function wizPick(){const im=wiz.imp;im.picking=true;wizRender();
  try{const r=await admPost('pick_file',{title:tr('Elige el fichero .gguf del modelo')});
    if(!r.available)im.avail=false;else if(r.path)im.path=r.path}catch(e){im.avail=false}
  im.picking=false;wizRender()}
async function wizImport(){const path=wiz.imp.path.trim();if(!path)return;
  try{wiz.err=null;wiz.lines=[];wiz.busy='model';wiz.model=null;wiz.imp.open=false;wizRender();
    await admPost('wizard/import',{path,move:wiz.imp.move})}catch(e){wiz.busy=null;wiz.err=e.message;wiz.imp.open=true;wizRender()}}
async function wizModel(){const id=wiz.model;if(!id)return;
  try{wiz.err=null;wiz.lines=[];wiz.busy='model';wizRender();await admPost('wizard/model',{id})}catch(e){wiz.busy=null;wiz.err=e.message;wizRender()}}
function wizTodo(w){if(!wiz.checked)wiz.checked=new Set((w.servers||[]).filter(x=>x.checked&&!x.installed).map(x=>x.id));
  return (w.servers||[]).filter(x=>!x.installed&&wiz.checked.has(x.id)).map(x=>x.id)}
/* «Descarga también: bge-m3 (610 MiB)», solo lo que aún no está */
function dlText(ds){const p=(ds||[]).filter(d=>!d.present&&!d.optional);if(!p.length)return '';
  return tr('Descarga también: {l}',{l:p.map(d=>d.label+(d.size_text?' ('+d.size_text+')':'')).join(', ')})}
function wizCard2(w){
  const ss=w.servers||[],run=wiz.busy==='servers';wizTodo(w);
  const item=x=>`<label class="wz-opt${x.installed||wiz.checked.has(x.id)?' on':''}"><input type="checkbox" ${x.installed||wiz.checked.has(x.id)?'checked':''} ${x.installed||run?'disabled':''} onchange="this.checked?wiz.checked.add('${esc(x.id)}'):wiz.checked.delete('${esc(x.id)}');wizRender()"/>
    <span class="ci">${esc(x.icon)}</span><span style="flex:1"><strong>${esc(x.name)}</strong> <span class="tb-hint">${x.size?'📦 '+esc(x.size):''}</span> ${x.installed?'<span class="badge ok">'+tr('✔ instalado')+'</span>':''}<br><span class="tb-hint">${esc(x.description||'')}</span>
    ${x.programs&&x.programs.length&&!x.installed?'<br><span class="tb-hint">🔑 '+tr('Instala también {p}: el sistema te pedirá la contraseña.',{p:esc(x.programs.join(', '))})+'</span>':''}
    ${dlText(x.downloads)?'<br><span class="tb-hint">⬇ '+esc(dlText(x.downloads))+'</span>':''}</span></label>`;
  $('wz-c2').innerHTML=`<h2>${tr('Herramientas para tu IA')}</h2><div class="sub">${tr('Estas funcionan nada más instalarlas, sin configurar nada. Te recomendamos las que ya están marcadas.')}</div>`+
    (ss.length?ss.map(item).join(''):'<p class="muted">'+tr('No hay herramientas disponibles ahora mismo (¿sin conexión?). Las encontrarás en la Tienda.')+'</p>')+
    (run?`<div class="wz-prog"><div class="l" id="wz-prog-l">${tr('Empezando…')}</div><progress id="wz-prog" max="1000"></progress><div class="t" id="wz-prog-t"></div></div>`:wiz.err?`<div class="wz-prog err">⚠ ${esc(wiz.err)}${logTail(wiz.lines)}</div>`:'')}
async function wizNext2(){const todo=wizTodo(wizData());if(!todo.length)return wizGo(3);
  try{wiz.err=null;wiz.lines=[];wiz.busy='servers';wizRender();await admPost('catalog/install_many',{ids:todo})}catch(e){wiz.busy=null;wiz.err=e.message;wizRender()}}
function wizCard3(){
  $('wz-c3').innerHTML=`<div class="wz-end"><h2>${tr('¡Todo listo! 🎉')}</h2><span class="ico-store" aria-hidden="true" style="display:block"></span>
    <p>${tr('KASAII ya funciona. Escribe tu pregunta abajo, en el chat, y la IA te responderá desde tu propio ordenador.')}</p>
    <p>${tr('¿Quieres más herramientas, como los mapas, la Wikipedia sin conexión o las transcripciones de YouTube? Las tienes en la Tienda: el botón de la tiendecita, arriba.')}</p></div>`}
async function wizFinish(){$('k-wizard').classList.remove('open');wiz.open=false;try{localStorage.removeItem('kasaii-wizard')}catch(e){}
  try{await admPost('wizard/done')}catch(e){}admLoad();setTimeout(()=>{const i=$('input');if(i)i.focus()},100)}
/* barra de progreso compartida: título arriba; abajo tamaño, %, velocidad y tiempo restante */
function progPaint(j,pr,l,t,line){
  const p=j.progress;if(!pr||!l||!t)return;
  if(p&&p.steps){pr.value=1000*p.done/Math.max(1,p.total);l.textContent=p.label||j.title;t.textContent=p.text}
  else if(p&&p.total){pr.value=1000*p.done/p.total;l.textContent=p.label||j.title;
    const r=p.text.split(' · ');r.splice(1,0,Math.floor(100*p.done/p.total)+' %');t.textContent=r.join(' · ')}
  else{pr.removeAttribute('value');l.textContent=p?(p.label||j.title):(line||j.title||'');t.textContent=p?p.text:''}}
function wizJob(j){
  if(!wiz.open||!wiz.busy)return;
  if(j.lines&&j.lines.length){wiz.line=j.lines[j.lines.length-1];wiz.lines.push(...j.lines);if(wiz.lines.length>400)wiz.lines.splice(0,wiz.lines.length-400)}
  if(j.state==='running')progPaint(j,$('wz-prog'),$('wz-prog-l'),$('wz-prog-t'),wiz.line);
  if(j.state!=='running'){const was=wiz.busy;wiz.busy=null;
    if(j.state==='done'){wiz.err=null;if(was==='servers'){wiz.step=3;try{localStorage.setItem('kasaii-wizard','3')}catch(e){}}}
    else wiz.err=j.error||tr('cancelado');
    wizRender()}}

/* ───────── Tienda: servidores MCP (fichas de su kasaii.json) y modelos del catálogo ───────── */
const CAT_NAME={utilities:tr('Utilidades'),knowledge:tr('Conocimiento'),productivity:tr('Productividad'),media:tr('Multimedia'),development:tr('Desarrollo'),home:tr('Hogar'),communication:tr('Comunicación'),education:tr('Educación'),science:tr('Ciencia'),games:tr('Juegos')};
const OS_NAME={linux:'Linux',macos:'macOS',windows:'Windows'};
const PERM_NAME={network:tr('Red'),files:tr('Ficheros'),devices:tr('Dispositivos'),code:tr('Código')};
const sto={rows:[],cat:'all',q:'',sel:null,queue:new Set(),timer:null};
function stAsset(r,p){return '/api/admin/store/asset?id='+encodeURIComponent(r.id)+'&path='+encodeURIComponent(p)}
function stIcon(r,big){const e=esc(r.emoji||r.icon||'🧩');
  return `<span class="st-ico${big?' big':''}">`+(r.icon_path?`<img src="${stAsset(r,r.icon_path)}" alt="" onerror="this.parentNode.textContent=this.dataset.e" data-e="${e}">`:e)+'</span>'}
function stBadges(r){const t=[];
  if(r.new)t.push('<span class="badge new">'+tr('NUEVO')+'</span>');
  if(r.update)t.push(`<span class="badge upd">${esc(r.installed_ref||'?')} → ${esc(r.ref)}</span>`);
  else if(r.installed)t.push('<span class="badge ok">'+tr('✔ instalado')+'</span>');
  if(r.setup)t.push('<span class="badge setup">'+tr('⚙ pendiente de configurar')+'</span>');
  if(r.programs&&r.programs.some(p=>!p.bundled&&!p.optional))t.push('<span class="badge" title="'+esc(tr('Necesita instalar programas del sistema (pide la contraseña de administrador)'))+'">🔑</span>');
  if(!r.compatible)t.push(`<span class="badge">${tr('requiere KASAII {v}',{v:esc(r.min_kasaii)})}</span>`);
  return t.join(' ')}
function stActs(r,detail){const busy=adm.jobRunning,dis=busy||!r.compatible?' disabled':'',b=[];
  if(!r.installed){b.push(`<button type="button" class="btn primary sm"${dis} onclick="event.stopPropagation();storeInstall([${ja(r.id)}])">${tr('⬇ Instalar')}</button>`);
    if(!detail)b.push(`<label class="tb-hint" onclick="event.stopPropagation()"><input type="checkbox" ${sto.queue.has(r.id)?'checked':''} onchange="stQueue(${ja(r.id)},this.checked)"/> ${tr('a la cola')}</label>`)}
  else{if(r.update)b.push(`<button type="button" class="btn primary sm"${dis} onclick="event.stopPropagation();storeInstall([${ja(r.id)}])">${tr('⬆ Actualizar')}</button>`);
    if(r.setup||r.up)b.push(`<button type="button" class="btn sm" onclick="event.stopPropagation();storeClose();state.appSel=${ja(r.folder)};if(state.open!=='left')togglePanel('left');else appsLoad()">${tr('Abrir')}</button>`);
    if(detail)b.push(`<button type="button" class="btn sm"${busy?' disabled':''} onclick="admCatRemove(${ja(r.id)})">${tr('🗑 Desinstalar')}</button>`)}
  return b.join(' ')}
function stQueue(id,on){on?sto.queue.add(id):sto.queue.delete(id);storeRender()}
async function storeOpen(){$('k-store').classList.add('open');sto.sel=null;await storeLoad()}
function storeClose(){$('k-store').classList.remove('open');clearTimeout(sto.timer)}
async function storeLoad(){
  try{const d=await api('/api/admin/store');sto.rows=d.rows||[];sto.pending=d.pending;sto.cat_info=d.catalog}catch(e){$('k-store-sheet').innerHTML='<span class="err">'+esc(e.message)+'</span>';return}
  if(!adm.st)await admLoad().catch(()=>{});
  storeRender();clearTimeout(sto.timer);
  if(sto.pending&&$('k-store').classList.contains('open'))sto.timer=setTimeout(storeLoad,2500)}
function storeRender(){
  const sh=$('k-store-sheet');if(sto.sel)return storeDetail(sto.sel);
  const cats=[...new Set(sto.rows.map(r=>r.category))];
  const q=sto.q.toLowerCase(),match=r=>(sto.cat==='all'||r.category===sto.cat)&&(!q||[r.name,r.summary,r.long,(r.tags||[]).join(' ')].join(' ').toLowerCase().includes(q));
  const models=((adm.st||{}).models||[]).filter(m=>m.kind==='catalog');
  let body='';
  if(sto.cat==='models')body=models.length?'<div class="st-grid">'+models.map(modelCard).join('')+'</div>':'<p class="muted">'+tr('El catálogo no tiene modelos por ahora.')+'</p>';
  else{const rows=sto.rows.filter(match);
    body=['recommended','optional','extra'].map(t=>{const rs=rows.filter(r=>r.tier===t);if(!rs.length)return '';
      return `<div class="st-sec">${esc(tr(TIER_NAME[t]))}</div><div class="st-grid">`+rs.map(r=>`<div class="st-card" onclick="sto.sel=${ja(r.id)};storeRender()">
        <div class="st-top">${stIcon(r)}<div style="min-width:0"><div class="st-name">${esc(r.name)}</div><div class="st-meta">${esc(tr(CAT_NAME[r.category]||r.category))}${r.size?' · '+esc(r.size):''}</div></div></div>
        <div>${stBadges(r)}</div><div class="st-sum">${esc(r.summary||'')}</div><div class="st-acts">${stActs(r)}</div></div>`).join('')+'</div>'}).join('')||'<p class="muted">'+tr('No hay nada que coincida con la búsqueda.')+'</p>'}
  const ci=sto.cat_info||{};
  sh.innerHTML=`<button type="button" class="btn sm k-x" onclick="storeClose()">✕</button><h2><span class="ico-store big" aria-hidden="true"></span> ${tr('Tienda de KASAII')}</h2>
    <div class="sub">${tr('Herramientas (servidores MCP) y modelos para tu KASAII. Todo se instala en tu carpeta IA y funciona en este equipo.')}${ci.error?' · ⚠ '+esc(ci.error):''}${sto.pending?' · '+tr('cargando fichas…'):''}</div>
    <div class="st-bar"><input type="search" placeholder="${esc(tr('Buscar…'))}" value="${esc(sto.q)}" oninput="sto.q=this.value;storeRender();const i=document.querySelector('.st-bar input');i.focus();i.setSelectionRange(i.value.length,i.value.length)"/>
      <button type="button" class="chip${sto.cat==='all'?' on':''}" onclick="sto.cat='all';storeRender()">${tr('Todo')}</button>`+
      cats.map(c=>`<button type="button" class="chip${sto.cat===c?' on':''}" onclick="sto.cat=${ja(c)};storeRender()">${esc(tr(CAT_NAME[c]||c))}</button>`).join('')+
      `<button type="button" class="chip${sto.cat==='models'?' on':''}" onclick="sto.cat='models';storeRender()">${tr('🧠 Modelos')}</button></div>`+body+
    (sto.queue.size?`<div class="st-foot"><strong>${tn(sto.queue.size,'{n} en la cola','{n} en la cola')}</strong><button type="button" class="btn primary" ${adm.jobRunning?'disabled':''} onclick="storeInstall([...sto.queue])">${tr('⬇ Instalar la cola')}</button><button type="button" class="btn sm" onclick="sto.queue.clear();storeRender()">${tr('Vaciar')}</button></div>`:'')}
function modelCard(m){const r=reqText(m.requirements).map(esc).join('<br>');
  const b=[];if(!m.present)b.push(`<button type="button" class="btn primary sm" ${adm.jobRunning?'disabled':''} onclick="admPrepare(${ja(m.id)})">${tr('⬇ Descargar')}</button>`);
  else if(!m.active)b.push(`<button type="button" class="btn sm" onclick="admUse(${ja(m.id)})">${tr('★ Usar como principal')}</button>`);
  b.push(rvButton(m));
  if(m.present)b.push(`<button type="button" class="btn sm" onclick="admRemove(${ja(m.id)})">${tr('🗑 Borrar el fichero')}</button>`);
  return `<div class="st-card${m.active?' active':''}" style="cursor:default"><div class="st-top"><span class="st-ico">${esc(m.icon||'🧠')}</span><div style="min-width:0"><div class="st-name">${m.active?'★ ':''}${esc(m.label)}</div><div class="st-meta">${esc(m.size_hint)}${m.quant?' · '+esc(m.quant):''}</div></div></div>
    <div>${m.experimental?'<span class="badge setup">'+tr('🧪 experimental')+'</span> ':''}${m.present?'<span class="badge ok">'+tr('✔ descargado')+'</span>':''}${(m.roles||[]).includes('reviewer')?' <span class="badge">'+tr('🥊 revisor')+'</span>':''}</div>
    <div class="st-sum">${esc(m.notes||'')}</div><div class="st-meta">${r}${m.license?'<br>'+esc(tr('Licencia {l}',{l:m.license}))+(m.attribution?' · '+esc(m.attribution):''):''}</div>
    <div class="st-acts">${b.join(' ')}${m.homepage?` <a class="tb-hint" href="${esc(m.homepage)}" target="_blank" rel="noopener">${tr('ficha ↗')}</a>`:''}</div></div>`}
function storeDetail(id){
  const r=sto.rows.find(x=>x.id===id);if(!r){sto.sel=null;return storeRender()}
  const sh=$('k-store-sheet'),gb=v=>v==null?'—':(v<1?Math.round(v*1024)+' MB':v+' GB');
  const shots=r.screenshots.length?'<div class="st-shots">'+r.screenshots.map(p=>`<img src="${stAsset(r,p)}" alt="" loading="lazy" onclick="window.open(this.src,'_blank','noopener')">`).join('')+'</div>':'';
  const tools=r.tools.length?`<h4>${tr('Lo que puede hacer')}</h4>`+r.tools.map(t=>`<div class="st-tool"><code>${esc(t.name)}</code> — ${esc(t.description)}${t.examples.length?'<div class="ex">'+t.examples.map(x=>'«'+esc(x)+'»').join('<br>')+'</div>':''}</div>`).join(''):'';
  const progs=r.programs.length?r.programs.map(p=>esc(p.name)+(p.bundled?' ✔ '+tr('incluido'):p.optional?' ('+tr('opcional')+')':' 🔑 '+tr('hay que instalarlo'))).join('<br>'):'—';
  const perms=Object.entries(r.permissions||{}).map(([k,v])=>`<dt>${esc(tr(PERM_NAME[k]||k))}</dt><dd>${esc(v)}</dd>`).join('');
  sh.innerHTML=`<button type="button" class="btn sm k-x" onclick="storeClose()">✕</button><button type="button" class="btn sm" onclick="sto.sel=null;storeRender()">${tr('← Volver')}</button>
    <div class="st-top" style="margin:14px 0 8px">${stIcon(r,true)}<div><h2>${esc(r.name)}</h2><div class="st-meta">${esc(tr(CAT_NAME[r.category]||r.category))} · ${esc(r.ref||r.version||'')}${r.license?' · '+esc(r.license):''}</div><div style="margin-top:4px">${stBadges(r)}</div></div>
    <div class="st-acts" style="margin-left:auto">${stActs(r,true)}</div></div>${shots}
    <div class="st-cols"><div><p>${esc(r.summary||'')}</p>${r.long?'<div class="md">'+md(r.long)+'</div>':''}${tools}</div>
    <div><h4>${tr('Requisitos')}</h4><dl class="st-dl"><dt>${tr('Sistemas')}</dt><dd>${(r.os||[]).map(o=>OS_NAME[o]||esc(o)).join(', ')||'—'}</dd><dt>${tr('Memoria')}</dt><dd>${gb(r.ram_gb)}</dd>
      <dt>${tr('Disco')}</dt><dd>${gb(r.disk_gb)}${r.disk_after_setup_gb?' → '+gb(r.disk_after_setup_gb)+' '+tr('tras configurarlo'):''}</dd><dt>${tr('Programas')}</dt><dd>${progs}</dd></dl>
      ${perms?`<h4>${tr('Qué hace en tu equipo')}</h4><dl class="st-dl">${perms}</dl>`:''}
      <h4>${tr('Origen')}</h4><div class="tb-hint">${r.homepage?`<a href="${esc(r.homepage)}" target="_blank" rel="noopener">${esc(r.homepage)}</a>`:'—'}${r.manifest?'':'<br>'+tr('Sin ficha kasaii.json: se muestran solo los datos del catálogo.')}</div></div></div>`}
/* ───────── Ventana de instalación de un servidor: resumen → instalación (con sus programas) → su configuración ───────── */
const ins={id:null,phase:null,err:null,app:null,line:'',lines:[]};
function instRow(){return sto.rows.find(x=>x.id===ins.id)||{}}
function instOpen(id){if(!sto.rows.some(x=>x.id===id))return;Object.assign(ins,{id,phase:'ask',err:null,app:null,line:''});$('k-inst').classList.add('open');instRender()}
function instClose(){$('k-inst').classList.remove('open');ins.phase=null;const f=document.getElementById('in-frame');if(f)f.src='about:blank';
  storeLoad();appsLoad().catch(()=>{});loadMcp().catch(()=>{})}
function instRender(){
  const r=instRow(),sh=$('k-inst-sheet'),progs=(r.programs||[]).filter(p=>!p.bundled&&!p.optional).map(p=>p.name);
  sh.classList.toggle('wide',ins.phase==='setup');
  const head=`<button type="button" class="btn sm k-x" onclick="instClose()" title="${esc(tr('Cerrar'))}">✕</button><div class="st-top" style="margin-bottom:10px">${stIcon(r,true)}<div><h2>${esc(r.name||'')}</h2><div class="st-meta">${esc(r.ref||r.version||'')}${r.size?' · '+esc(r.size):''}</div></div></div>`;
  let body='';
  if(ins.phase==='ask'){const upd=r.installed&&r.update;
    body=`<p>${esc(r.summary||'')}</p><ul class="in-list"><li>${tr('Se descarga de su repositorio y se instala en tu carpeta IA.')}</li>`+
      (progs.length?`<li>🔑 ${tr('También instala {p}: el sistema te pedirá la contraseña de administrador.',{p:'<strong>'+esc(progs.join(', '))+'</strong>'})}</li>`:'')+
      (dlText(r.downloads)?`<li>⬇ ${esc(dlText(r.downloads))}</li>`:'')+
      (r.needs_setup?`<li>⚙ ${tr('Después se abre aquí mismo su configuración (por ejemplo, para elegir qué descargar).')}</li>`:'')+
      `</ul>`+instOptional(r)+`<div class="tb-row" style="margin-top:14px"><button type="button" class="btn primary" ${adm.jobRunning||!r.compatible?'disabled':''} onclick="instGo()">${upd?'⬆ '+tr('Actualizar'):'⬇ '+tr('Instalar')}</button><button type="button" class="btn" onclick="instClose()">${tr('Cancelar')}</button>`+
      (adm.jobRunning?`<span class="tb-hint">${tr('Espera a que termine la tarea en curso.')}</span>`:'')+'</div>'}
  else if(ins.phase==='run')body=`<div class="wz-prog"><div class="l" id="in-prog-l">${esc(ins.line||tr('Empezando…'))}</div><progress id="in-prog" max="1000"></progress><div class="t" id="in-prog-t"></div></div>`+
    (progs.length?`<p class="tb-hint">🔑 ${tr('Si aparece una ventana pidiendo la contraseña, es para instalar {p}.',{p:esc(progs.join(', '))})}</p>`:'');
  else if(ins.phase==='wait')body=`<p><span class="k-wake"><span class="k-spin"></span>${tr('Abriendo la configuración de {n}…',{n:esc(r.name||'')})}</span></p>`;
  else if(ins.phase==='setup')body=`<iframe id="in-frame" class="in-frame" src="${esc(appUrl(ins.app))}" title="${esc(r.name||'')}"></iframe>
    <div class="tb-row" style="margin-top:10px"><span class="tb-hint">${tr('Cuando termines, cierra esta ventana. Las descargas siguen aunque la cierres.')}</span><span style="flex:1"></span><button type="button" class="btn primary" onclick="instClose()">${tr('Cerrar')}</button></div>`;
  else if(ins.phase==='done')body=`<p>✅ ${tr('{n} está instalado. Ya puedes pedírselo a la IA en el chat.',{n:'<strong>'+esc(r.name||'')+'</strong>'})}</p>`+
    (r.needs_setup?`<p class="tb-hint">${tr('Si necesita configurarse, lo encontrarás en el panel 🧩 de la izquierda.')}</p>`:'')+
    `<div class="tb-row"><button type="button" class="btn primary" onclick="instClose()">${tr('Cerrar')}</button></div>`;
  else if(ins.phase==='error')body=`<p class="err">❌ ${esc(ins.err||tr('error'))}</p>${logTail(ins.lines)}<div class="tb-row"><button type="button" class="btn primary" onclick="ins.phase='ask';instRender()">${tr('Reintentar')}</button><button type="button" class="btn" onclick="instClose()">${tr('Cerrar')}</button></div>`;
  sh.innerHTML=head+body}
/* Descargas opcionales del servidor («optional» en su kasaii.json): casillas sin marcar, con tamaño y aviso de RAM */
function instOptional(r){const o=(r.downloads||[]).filter(d=>d.optional&&!d.present);if(!o.length)return '';
  return `<div class="tb-sub" style="margin-top:8px">${tr('Descargas opcionales:')}</div>`+o.map(d=>`<label style="display:flex;gap:8px;align-items:flex-start;margin:6px 0;cursor:pointer"><input type="checkbox" class="in-opt" value="${esc(d.id)}"><span>${esc(d.label)}${d.size_text?' <span class="tb-hint">('+esc(d.size_text)+')</span>':''}`+
    (d.ram_ok===false?`<br><span class="tb-hint">⚠ ${tr('Necesita unos {g} GB de RAM y este equipo tiene {t} GB: puede ir muy lento.',{g:d.ram_gb,t:d.ram_total_gb})}</span>`:'')+'</span></label>').join('')}
async function instGo(){const opt=[...document.querySelectorAll('#k-inst .in-opt:checked')].map(x=>x.value);
  try{ins.phase='run';ins.lines=[];instRender();await admPost('catalog/install_many',{ids:[ins.id],optional:opt.length?{[ins.id]:opt}:{}})}catch(e){ins.phase='error';ins.err=e.message;instRender()}}
function instJob(j){
  if(ins.phase!=='run')return;
  if(j.lines&&j.lines.length){ins.line=j.lines[j.lines.length-1];ins.lines.push(...j.lines);if(ins.lines.length>400)ins.lines.splice(0,ins.lines.length-400)}
  if(j.state==='running')progPaint(j,$('in-prog'),$('in-prog-l'),$('in-prog-t'),ins.line);
  if(j.state==='done')instAfter();
  else if(j.state!=='running'){ins.phase='error';ins.err=j.error||tr('cancelado');instRender()}}
async function instAfter(){
  const r=instRow(),key=r.folder;ins.phase='wait';instRender();
  // el servidor arranca solo tras instalarse; si pide configuración, anuncia su interfaz (setup_url) en mcp.json
  for(let i=0;i<(r.needs_setup?45:4);i++){
    if(ins.phase!=='wait')return;
    let d;try{d=await api('/api/apps')}catch(e){d={}}
    const a=(d.apps||[]).find(x=>x.key===key);
    if(a&&a.setup&&a.up){ins.app=a;ins.phase='setup';instRender();return}
    if(a&&a.setup&&!a.up&&i===3){try{await admPost('mcp/start',{key})}catch(e){}}
    await new Promise(res=>setTimeout(res,1000))}
  if(ins.phase==='wait'){ins.phase='done';instRender()}}
async function storeInstall(ids){
  if(ids.length===1)return instOpen(ids[0]);
  const rows=ids.map(id=>sto.rows.find(r=>r.id===id)).filter(Boolean);if(!rows.length)return;
  const lines=rows.map(r=>'• '+r.name+' '+(r.ref||'')+(r.size?' ('+r.size+')':''));
  const keys=rows.filter(r=>(r.programs||[]).some(p=>!p.bundled&&!p.optional)).map(r=>r.name);
  if(!confirm(tr('¿Instalar?')+'\n\n'+lines.join('\n')+'\n\n'+tr('Cada servidor se descarga de su repositorio y se ejecuta su instalador en este equipo.')+(keys.length?'\n\n🔑 '+tr('{l} necesita además programas del sistema; KASAII te avisará para instalarlos.',{l:keys.join(', ')}):'')))return;
  try{await admPost('catalog/install_many',{ids:rows.map(r=>r.id)});sto.queue.clear();storeRender()}catch(e){admErr(e)}}

/* ───────── Agente revisor: debate por turnos con burbujas ───────── */
const dbt={recipes:[],plan:null};
function dbtOn(){return $('dbt-toggle').checked&&!!val('dbt-recipe')}
function dbtSave(){try{localStorage.setItem('kasaii-debate',JSON.stringify({on:$('dbt-toggle').checked,recipe:val('dbt-recipe')}))}catch(e){}}
async function dbtInit(){
  try{dbt.recipes=(await api('/api/admin/debate/recipes')).recipes||[]}catch(e){$('dbt-toggle').closest('.dbt-tools').style.display='none';return}
  if(!dbt.recipes.length){$('dbt-toggle').closest('.dbt-tools').style.display='none';return}
  $('dbt-recipe').innerHTML=dbt.recipes.map(r=>`<option value="${esc(r.id)}" title="${esc(r.description)}">${esc(r.name)}</option>`).join('');
  let c={};try{c=JSON.parse(localStorage.getItem('kasaii-debate')||'{}')}catch(e){}
  if(c.recipe&&dbt.recipes.some(r=>r.id===c.recipe))$('dbt-recipe').value=c.recipe;
  $('dbt-toggle').checked=!!c.on;$('dbt-recipe').style.display=c.on?'':'none'}
function dbtToggle(){const on=$('dbt-toggle').checked;$('dbt-recipe').style.display=on?'':'none';dbtSave();if(on)dbtCheck()}
async function dbtCheck(){let p;try{p=await api('/api/admin/debate/plan?id='+encodeURIComponent(val('dbt-recipe')))}catch(e){admErr(e);return}
  dbt.plan=p;if(!p.ready)dbtModal(p);else $('status-text').textContent=p.mode==='swap'?tr('Agente revisor listo: los modelos se turnarán en memoria (cada cambio tarda unos segundos).'):tr('Agente revisor listo.')}
function dbtClose(){$('k-debate').classList.remove('open')}
function dbtModal(p){
  const a=p.roles.author||{},r=p.roles.reviewer||{},rec=p.recipe;
  const miss=p.missing.map(m=>{const o=[];
    if(m.error)return `<div class="dbt-line">⚠ ${esc(m.error)}</div>`;
    if(!m.present)o.push(tr('{m} aún no está descargado ({s}).',{m:esc(m.label),s:esc(m.size||'')}));
    if(m.engine_ok===false)o.push(tr('El motor es antiguo (b{have}): se actualizará antes a la última versión (necesita b{need} o posterior).',{have:m.engine_build,need:m.min_engine}));
    if(m.ram_gb)o.push((m.ram_ok===false?'⚠ ':'')+tr('Necesita unos {g} GB de RAM; este equipo tiene {t} GB.',{g:m.ram_gb,t:m.ram_total_gb??'?'})+(m.ram_ok===false?' '+tr('Irá muy lento o no funcionará.'):''));
    return o.map(x=>`<div class="dbt-line">${x}</div>`).join('')}).join('');
  const dl=p.missing.filter(m=>m.model_id&&!m.error);
  $('k-debate-sheet').innerHTML=`<button type="button" class="btn sm k-x" onclick="dbtClose()">✕</button><h2>🥊 ${esc(rec.name)}</h2><div class="sub">${esc(rec.description)}</div>
    <div class="dbt-line">${esc(a.emoji||'')} <span><strong>${esc(a.name||'')}</strong>: ${esc(a.model_label||'')}</span></div>
    <div class="dbt-line">${esc(r.emoji||'')} <span><strong>${esc(r.name||'')}</strong>: ${esc(r.model_label||'')}${r.experimental?' <span class="badge setup">'+tr('🧪 experimental')+'</span>':''}</span></div>
    <h4>${tr('Antes de empezar')}</h4>${miss}
    <div class="dbt-line tb-hint">${p.mode==='both'?tr('Los dos modelos caben a la vez en la memoria de este equipo.'):tr('Los dos modelos no caben a la vez: se turnarán en memoria (cada cambio tarda unos segundos).')}</div>
    <div class="tb-row" style="margin-top:12px">${dl.length?`<button type="button" class="btn primary" onclick="dbtPrepare(${ja(dl[0].model_id)})">${tr('⬇ Preparar el agente')}</button>`:''}
      <button type="button" class="btn" onclick="dbtClose();$('dbt-toggle').checked=false;dbtToggle()">${tr('Ahora no')}</button></div>`;
  $('k-debate').classList.add('open')}
async function dbtPrepare(id){
  try{await admPost('model/prepare',{id});dbtClose();$('status-text').textContent=tr('Preparando el agente revisor: mira el progreso arriba.')}catch(e){admErr(e)}}
async function runDebate(){
  state.busy=true;document.body.classList.add('busy');setSendMode(true);
  ensureChatId();toolsNote();
  const hist=chatHist(),box=$('messages'),did=Date.now().toString(36),turnId=newTurnId();
  let roles={},cur=null,rounds=0,el=null,sched=false;
  const ctrl=new AbortController();state.abort=ctrl;$('status-text').textContent=tr('Debatiendo…');
  const paint=()=>{if(sched||!cur)return;sched=true;requestAnimationFrame(()=>{sched=false;if(!el)return;
    const nb=box.scrollHeight-box.scrollTop-box.clientHeight<80;paintAssistant(el,cur);if(nb)box.scrollTop=box.scrollHeight})};
  const newTurn=(role,round)=>{if(cur)cur._live=false;
    cur={role:'assistant',agent:role,round,rounds,debate:did,content:'',thinking:'',tool_trace:[],_live:true,ainfo:roles[role]||{}};
    state.messages.push(cur);renderMessages();el=box.lastElementChild;scheduleSave()};
  const onEv=ev=>{
    if(ev.type==='debate_start'){roles=ev.roles||{};rounds=ev.recipe.rounds;return}
    if(ev.type==='debate_missing'){dbtModal(ev.plan);return}
    if(ev.type==='turn'){newTurn(ev.role,ev.round);return}
    if(ev.type==='debate_end'){if(cur){cur.debateEnd={approved:ev.approved,rounds:ev.rounds};paint()}return}
    if(!cur){if(ev.type==='error'){newTurn('author',0);cur.error=ev.message;paint()}return}
    switch(ev.type){
      case 'loading':cur.wake=ev.text;break;
      case 'round':if(ev.n>0){if(cur.content)cur.content+='\n\n';if(cur.thinking)cur.thinking+='\n\n'}break;
      case 'thinking':cur.wake=null;cur.thinking+=ev.text;break;
      case 'content':cur.wake=null;cur.content+=ev.text;break;
      case 'tool_start':cur.wake=null;cur.tool_trace.push({id:ev.id,tool:ev.name,arguments:ev.arguments,result:null,server:ev.server,tname:ev.tool,...(ev.usage?{usage:ev.usage}:{})});break;
      case 'progress':cur._pp=progressPct(ev);break;
      case 'tool_result':{const t=cur.tool_trace.find(x=>x.id===ev.id);if(t){t.result=ev.result;t.ok=ev.ok!==false;if(ev.args_error)t.args_error=true}break}
      case 'stats':cur.stats=ev.stats;break;
      case 'notice':cur.notice=ev.text;break;
      case 'verdict':cur.verdict=ev.value;break;
      case 'error':cur.error=ev.message;break}
    paint()};
  try{
    const tv=parseFloat(val('temp'));
    const res=await fetch('/api/debate',{method:'POST',headers:{'Content-Type':'application/json'},signal:ctrl.signal,
      body:JSON.stringify({messages:hist,num_ctx:ctxValue(),recipe:val('dbt-recipe'),chat_id:state.chatId,turn_id:turnId,
        enabled_mcp:Object.entries(state.enabled).filter(([,v])=>v).map(([k])=>k),temperature:Number.isNaN(tv)?0.6:tv,...chatOpts(),
        web:{enabled:$('web-toggle').checked,engine:val('web-engine').trim(),n:parseInt(val('web-n'))||3}})});
    if(!res.ok){const d=await res.json().catch(()=>({}));throw new Error(d.error||res.statusText)}
    const rd=res.body.getReader(),dec=new TextDecoder();let buf='';
    for(;;){const {done,value}=await rd.read();if(done)break;buf+=dec.decode(value,{stream:true});let i;
      while((i=buf.indexOf('\n'))>=0){const line=buf.slice(0,i).trim();buf=buf.slice(i+1);if(line){try{onEv(JSON.parse(line))}catch(e){console.error(e)}}}}
  }catch(err){if(cur){if(err.name==='AbortError')cur.stopped=true;else cur.error=err.message}else if(err.name!=='AbortError')$('status-text').innerHTML='<span class="err">'+esc(err.message)+'</span>'}
  if(cur){cur._live=false;cur.wake=null}
  // solo la última respuesta del autor sigue en el historial que se manda al modelo
  const authors=state.messages.filter(m=>m.debate===did&&m.agent==='author');authors.slice(0,-1).forEach(m=>m.superseded=true);
  state.messages=state.messages.filter(m=>!(m.debate===did&&!m.content&&!m.thinking&&!(m.tool_trace||[]).length&&!m.error&&!m.debateEnd));
  state.busy=false;state.abort=null;document.body.classList.remove('busy');setSendMode(false);
  if(!cur||!cur.error)$('status-text').textContent=cur&&cur.stopped?tr('Detenido'):tr('Listo');
  renderMessages();saveChatNow();admLoad().catch(()=>{})}
loadCfg();setTheme(document.documentElement.dataset.theme||'dark');dbtInit();
loadMeta().catch(console.error);loadMcp().catch(console.error);appsLoad().catch(()=>{});
setInterval(()=>{if(!document.hidden){appsLoad().catch(()=>{});loadMcp().catch(()=>{})}},10000);
document.addEventListener('visibilitychange',()=>{if(!document.hidden){appsLoad().catch(()=>{});loadMcp().catch(()=>{})}});
admLoad().catch(()=>{});
setInterval(()=>{if(!adm.jobRunning&&(state.open==='top'||!adm.tick||Date.now()-adm.tick>10000)){adm.tick=Date.now();admLoad().catch(()=>{})}},3000);
</script></body></html>
"""


DEFAULT_CSS = r"""/* kasaii-webui-style: 4 — Edita este fichero y recarga la página. Bórralo para regenerarlo con los valores por defecto. */
:root{--bg:#0f0f10;--bg2:#17171a;--bg3:#1e1e22;--border:#2a2a30;--text:#e8e8ed;--muted:#9a9aa3;
--accent:#6c8cff;--accent2:#3d5afe;--danger:#ff6b6b;--good:#3dd68c;--warn:#f0b429;--radius:12px;--strip:36px;--hist-w:280px;
--user-bg:#1a2238;--user-bd:#2a3a60;--ctx-bg:#1a2a1a;--ctx-bd:#2a4a2a;--acc-bg:#141418;--soft:#c8c8d0;--slider-off:#3a3a44;
--link-soft:#6a7aaa;--drag-bg:#1a2030;--frame-bg:#1a1a1e;--code-bg:#0c0c0e;color-scheme:dark}
:root[data-theme=light]{--bg:#f4f5f8;--bg2:#ffffff;--bg3:#eceef3;--border:#d3d7df;--text:#1b1d22;--muted:#5d6471;
--accent:#3d5afe;--accent2:#3d5afe;--danger:#d63a3a;--good:#168a52;--warn:#a96a08;
--user-bg:#e4ebff;--user-bd:#b9c8f4;--ctx-bg:#e6f4e6;--ctx-bd:#b4d9b4;--acc-bg:#f1f3f7;--soft:#3a404d;--slider-off:#b7bcc7;
--link-soft:#5266a3;--drag-bg:#e8eeff;--frame-bg:#e9ecf1;--code-bg:#e9ebf0;color-scheme:light}
*{box-sizing:border-box}html,body{height:100%;margin:0;background:var(--bg);color:var(--text);
font-family:ui-sans-serif,system-ui,sans-serif}
#app{display:grid;height:100%;position:relative;overflow:hidden;
grid-template-rows:minmax(0,1fr) var(--strip);grid-template-columns:var(--strip) var(--strip) minmax(0,1fr) var(--strip);
transition:grid-template-rows .28s ease,grid-template-columns .28s ease}
#app.hist-open{grid-template-columns:var(--hist-w) var(--strip) minmax(0,1fr) var(--strip)}
#app.left-open{grid-template-columns:var(--strip) minmax(0,1fr) 0 var(--strip)}
#app.right-open{grid-template-columns:var(--strip) var(--strip) 0 minmax(0,1fr)}
#app.bottom-open{grid-template-rows:var(--strip) minmax(0,1fr)}
.panel{background:var(--bg2);border:1px solid var(--border);min-height:0;min-width:0;overflow:hidden;display:flex;flex-direction:column}
.panel .panel-head{flex:0 0 var(--strip);display:flex;align-items:center;gap:8px;padding:0 10px;cursor:pointer;user-select:none;
background:var(--bg3);border-bottom:1px solid var(--border);font-size:13px;font-weight:600;min-height:var(--strip)}
.panel .panel-head .chev{margin-left:auto;color:var(--muted);font-size:12px}
.panel .panel-body{flex:1;min-height:0;overflow:auto;padding:12px;display:none}
#app.bottom-open #bottom .panel-body,#app.left-open #left .panel-body,#app.right-open #right .panel-body,#app.hist-open #hist .panel-body{display:block}
#hist{grid-row:1;grid-column:1}#left{grid-row:1;grid-column:2}#right{grid-row:1;grid-column:4}#bottom{grid-row:2;grid-column:1/-1}
#app:not(.hist-open) #hist .hname,#app:not(.hist-open) #hist .chev{display:none}
#app:not(.hist-open) #hist .panel-head{justify-content:center;padding:0}
#center{grid-row:1;grid-column:3;overflow:hidden;background:var(--bg);display:flex;flex-direction:column;min-width:0;min-height:0;border-left:1px solid var(--border);border-right:1px solid var(--border)}
.muted{color:var(--muted);font-size:13px}.pill{background:var(--bg);border:1px solid var(--border);border-radius:999px;padding:2px 10px;font-size:12px}
#messages{flex:1;overflow:auto;padding:20px 16px 12px;display:flex;flex-direction:column;gap:14px}
.msg{max-width:820px;width:100%;margin:0 auto;padding:12px 14px;border-radius:var(--radius);border:1px solid var(--border);background:var(--bg2);line-height:1.5;white-space:pre-wrap;word-break:break-word}
.msg.user{background:var(--user-bg);border-color:var(--user-bd)}.msg.assistant{background:var(--bg3)}
.msg .meta{font-size:11px;color:var(--muted);margin-bottom:6px;display:flex;gap:10px;flex-wrap:wrap}
.msg.context{background:var(--ctx-bg);border-color:var(--ctx-bd);font-size:13px}
#composer{max-width:820px;width:100%;margin:0 auto 12px;padding:0 16px;display:flex;gap:8px;align-items:flex-end}
#composer textarea{flex:1;resize:none;min-height:48px;max-height:160px;background:var(--bg2);color:var(--text);border:1px solid var(--border);border-radius:var(--radius);padding:12px 14px;font:inherit;outline:none}
#composer button.send{background:var(--accent2);color:#fff;border:none;border-radius:var(--radius);padding:0 18px;min-height:48px;font-weight:600;cursor:pointer}
#composer button.send:disabled{opacity:.5}
.empty{text-align:center;color:var(--muted);margin-top:18vh;font-size:14px}.err{color:var(--danger)}
details.acc{margin:8px 0;border:1px solid var(--border);border-radius:10px;background:var(--acc-bg);overflow:hidden}
details.acc>summary{cursor:pointer;padding:8px 12px;font-size:12px;color:var(--muted);font-weight:600;list-style:none;user-select:none}
details.acc>summary::-webkit-details-marker{display:none}
details.acc>summary::before{content:"▸ ";color:var(--accent)}
details.acc[open]>summary::before{content:"▾ "}
.acc-body{padding:10px 12px;border-top:1px solid var(--border);font-size:12px;color:var(--soft);white-space:pre-wrap;max-height:320px;overflow:auto}
.acc-body pre{margin:6px 0 12px;padding:8px;background:var(--bg);border-radius:8px;overflow:auto;font-size:11px}
.acc-label{font-size:11px;color:var(--muted);text-transform:uppercase}
details.acc.nested{margin:8px 0;background:var(--bg2)}
.mcp-item{display:flex;gap:10px;padding:10px;border:1px solid var(--border);border-radius:10px;margin-bottom:8px;background:var(--bg3)}
.mcp-item .name{font-weight:600;font-size:14px}.mcp-item .desc{font-size:12px;color:var(--muted)}.mcp-item .url{font-size:11px;color:var(--link-soft);word-break:break-all}
.switch{position:relative;width:42px;height:24px;flex-shrink:0}
.switch input{opacity:0;width:0;height:0}
.slider{position:absolute;inset:0;background:var(--slider-off);border-radius:999px;cursor:pointer}
.slider:before{content:"";position:absolute;width:18px;height:18px;left:3px;top:3px;background:#fff;border-radius:50%;transition:.2s}
.switch input:checked+.slider{background:var(--accent2)}
.switch input:checked+.slider:before{transform:translateX(18px)}
.cfg-row{display:flex;flex-wrap:wrap;gap:12px;align-items:center;margin-bottom:14px;font-size:13px;color:var(--muted)}
.cfg-row input{background:var(--bg);border:1px solid var(--border);color:var(--text);border-radius:6px;padding:4px 8px;font:inherit}
.btn{background:var(--bg3);border:1px solid var(--border);color:var(--text);border-radius:8px;padding:6px 12px;cursor:pointer;font-size:12px}
.btn:hover{border-color:var(--accent)}.btn.primary{background:var(--accent2);border-color:var(--accent2);color:#fff}
.btn.danger{border-color:var(--danger);color:var(--danger)}
h4{margin:12px 0 8px;font-size:12px;color:var(--muted);text-transform:uppercase;letter-spacing:.05em}
.rag-info{display:grid;grid-template-columns:repeat(auto-fit,minmax(140px,1fr));gap:8px;margin-bottom:12px}
.rag-stat{background:var(--bg3);border:1px solid var(--border);border-radius:10px;padding:10px}
.rag-stat .n{font-size:18px;font-weight:700}.rag-stat .l{font-size:11px;color:var(--muted)}
.search-row{display:flex;gap:8px;margin-bottom:12px}
.search-row input{flex:1;background:var(--bg);border:1px solid var(--border);color:var(--text);border-radius:8px;padding:10px 12px;font:inherit}
.hit{border:1px solid var(--border);border-radius:10px;padding:10px 12px;margin-bottom:8px;background:var(--bg3);cursor:default}
.hit:hover{border-color:var(--accent)}
.hit .title{font-weight:600;font-size:13px}
.hit .meta{font-size:11px;color:var(--muted);margin:4px 0}
.hit .preview{font-size:12px;color:var(--soft);margin:6px 0;white-space:pre-wrap}
.hit .actions{display:flex;gap:8px;margin-top:8px}
.badge{display:inline-block;padding:1px 8px;border-radius:999px;font-size:10px;border:1px solid var(--border)}
.badge.alta{color:var(--good);border-color:var(--good)}.badge.media{color:var(--warn);border-color:var(--warn)}.badge.baja{color:var(--danger);border-color:var(--danger)}
.file-row{display:flex;justify-content:space-between;gap:8px;align-items:center;padding:8px 10px;border:1px solid var(--border);border-radius:8px;margin-bottom:6px;background:var(--bg3);font-size:12px}
.file-row .nm{word-break:break-all}.file-row .st{color:var(--muted);flex-shrink:0}
.drop{border:2px dashed var(--border);border-radius:12px;padding:20px;text-align:center;color:var(--muted);margin-bottom:12px;cursor:pointer}
.drop.drag{border-color:var(--accent);color:var(--accent);background:var(--drag-bg)}

.proc-table{width:100%;border-collapse:collapse;font-size:12px}
.proc-table th{text-align:left;color:var(--muted);font-weight:600;padding:6px 8px;border-bottom:1px solid var(--border)}
.proc-table td{padding:8px;border-bottom:1px solid var(--border);vertical-align:middle}
.proc-table tr:hover td{background:var(--bg3)}
.proc-table a{color:var(--accent);text-decoration:none}
.proc-table a:hover{text-decoration:underline}
.proc-actions{display:flex;gap:6px;flex-wrap:wrap;justify-content:flex-end}

.section{margin-bottom:16px}
#composer{flex-direction:column;align-items:stretch;gap:6px}
#composer .crow{display:flex;gap:8px;align-items:flex-end}
#composer .ctools{display:flex;align-items:center;gap:8px;font-size:12px;color:var(--muted)}
#composer button.send.stop{background:var(--danger)}
.switch.sm{width:34px;height:20px}.switch.sm .slider:before{width:14px;height:14px}.switch.sm input:checked+.slider:before{transform:translateX(14px)}
.msg-actions{display:flex;gap:6px;margin-top:8px;opacity:.55;transition:opacity .15s}.msg:hover .msg-actions{opacity:1}
.ibtn{background:transparent;border:1px solid var(--border);color:var(--muted);border-radius:6px;padding:2px 8px;font-size:11px;cursor:pointer}
.ibtn:hover{color:var(--text);border-color:var(--accent)}
body.busy .ibtn[data-a=edit]{display:none}
.edit-ta{width:100%;min-height:60px;resize:vertical;background:var(--bg);color:var(--text);border:1px solid var(--accent);border-radius:8px;padding:8px;font:inherit;outline:none}
#cbody{flex:1;display:flex;min-height:0}
#chatcol{flex:1;display:flex;flex-direction:column;min-width:0;min-height:0}
#mappane{display:none;flex:0 0 45%;min-width:0;flex-direction:column;border-left:1px solid var(--border);background:var(--bg2)}
#cbody.map-open #mappane{display:flex}
#mp-msg:not(:empty){padding:8px 12px;border-bottom:1px solid var(--border)}
#mp-frame{flex:1;border:0;width:100%;background:var(--frame-bg)}
@media(max-width:900px){#cbody{flex-direction:column}#mappane{flex:0 0 45%;border-left:0;border-top:1px solid var(--border)}}
/* ── Markdown en las respuestas ── */
.msg .answer.md{white-space:normal}
.md>:first-child{margin-top:0}.md>:last-child{margin-bottom:0}
.md p{margin:.55em 0}
.md h1,.md h2,.md h3,.md h4,.md h5,.md h6{margin:.9em 0 .4em;line-height:1.25;text-transform:none;letter-spacing:0;color:var(--text)}
.md h1{font-size:1.4em}.md h2{font-size:1.25em}.md h3{font-size:1.12em}.md h4,.md h5,.md h6{font-size:1em}
.md ul,.md ol{margin:.4em 0;padding-left:1.5em}.md li{margin:.15em 0}.md li>p{margin:.2em 0}
.md a{color:var(--accent)}
.md code{background:var(--code-bg);padding:1px 5px;border-radius:5px;font-size:.92em;font-family:ui-monospace,SFMono-Regular,Menlo,monospace}
.md pre.code{background:var(--code-bg);border:1px solid var(--border);padding:10px 12px;border-radius:8px;overflow:auto;white-space:pre;margin:.6em 0}
.md pre.code code{background:none;padding:0;font-size:12.5px}
.md blockquote{margin:.6em 0;padding:2px 12px;border-left:3px solid var(--accent);color:var(--soft)}
.md hr{border:0;border-top:1px solid var(--border);margin:.9em 0}
.md .tbl{overflow-x:auto;margin:.6em 0}
.md table{border-collapse:collapse;font-size:.95em}
.md th,.md td{border:1px solid var(--border);padding:4px 10px;text-align:left}.md th{background:var(--bg3)}
.msg-actions{flex-wrap:wrap}
.btn.sm{padding:2px 10px;font-size:11px}
/* ── Historial de conversaciones ── */
.chat-row{display:flex;align-items:center;gap:8px;padding:8px 10px;border:1px solid var(--border);border-radius:10px;margin-bottom:6px;background:var(--bg3)}
.chat-row.active{border-color:var(--accent)}
.chat-main{flex:1;min-width:0;cursor:pointer}
.chat-title{font-size:13px;font-weight:600;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.chat-date{font-size:11px;color:var(--muted)}
/* ── Mapa: contenedor y pantalla completa ── */
#mp-wrap{position:relative;flex:1;min-height:0;display:flex}
.mp-full{position:absolute;top:10px;left:10px;z-index:5;width:32px;height:32px;display:flex;align-items:center;justify-content:center;
border:1px solid var(--border);border-radius:8px;background:var(--bg2);color:var(--text);opacity:.88;cursor:pointer;padding:0}
.mp-full:hover{opacity:1;border-color:var(--accent)}
#mappane.pseudo-full{position:fixed;inset:0;z-index:1000;flex:none;width:100vw;height:100vh;border:0}
#mappane:fullscreen{width:100vw;height:100vh;border:0;background:var(--bg2)}
"""


class Handler(BaseHTTPRequestHandler):
    server_version = "KASAII-WebUI/0.5"
    def log_message(self, fmt, *args):
        print("[%s] %s" % (self.log_date_time_string(), fmt % args))
    def _send(self, code, body, content_type="text/html; charset=utf-8"):
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)
    def _json(self, code, obj):
        self._send(code, json.dumps(obj, ensure_ascii=False).encode(), "application/json; charset=utf-8")

    def _guard(self) -> bool:
        """Anti DNS-rebinding / CSRF: solo Host y Origin locales."""
        allowed = {"127.0.0.1", "localhost", "::1"} | {h for h in os.environ.get("WEBUI_ALLOWED_HOSTS", "").split(",") if h}
        host = urlparse("//" + (self.headers.get("Host") or "")).hostname
        origin = self.headers.get("Origin")
        if host not in allowed or (origin and urlparse(origin).hostname not in allowed):
            self._json(403, {"error": "forbidden"})
            return False
        return True

    def _emit(self, ev):
        self.wfile.write((json.dumps(ev, ensure_ascii=False) + "\n").encode())
        self.wfile.flush()

    def do_GET(self):
        if not self._guard():
            return
        parsed = urlparse(self.path)
        path = parsed.path
        if path in ("/", "/index.html"):
            self._send(200, page_html()); return
        if path == "/favicon.svg":
            self._send(200, FAVICON_SVG.encode(), "image/svg+xml"); return
        if path == "/favicon.ico":
            self._send(200, FAVICON_ICO, "image/x-icon"); return
        if path == "/apple-touch-icon.png":
            self._send(200, APPLE_TOUCH_ICON, "image/png"); return
        if path == "/style.css":
            try:
                css = STYLE_PATH.read_text(encoding="utf-8-sig")
            except OSError:
                css = DEFAULT_CSS
            self._send(200, css.encode(), "text/css; charset=utf-8"); return
        if path == "/api/chats":
            self._json(200, {"chats": chat_list()}); return
        if path.startswith("/api/chats/"):
            data = chat_get(path[len("/api/chats/"):])
            self._json(200 if data else 404, data or {"error": "not found"}); return
        if path == "/api/meta":
            self._json(200, {"engine_url": engine_url(), "model": engine_model(), "admin": admin_api() is not None,
                "ia_dir": str(IA_DIR), "mcp_root": str(MCP_ROOT), "host": HOST, "port": PORT,
                "lang": lang_info(), "user": system_user(), **api_meta()}); return
        if path == "/api/apps":
            self._json(200, {"apps": mcp_apps(), "boot": BOOT_ID}); return
        if path == "/api/admin/store/asset":
            mod = admin_api()
            if mod is None:
                self._json(503, {"error": _admin_err}); return
            try:
                data, ctype = mod.store_asset(parse_qs(parsed.query))
            except Exception as e:
                self._json(404, {"error": str(e)}); return
            self.send_response(200)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "max-age=86400")
            # una imagen SVG de internet no debe poder ejecutar nada si se abre directamente
            self.send_header("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'; sandbox")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(data); return
        if path.startswith("/api/admin"):
            mod = admin_api()
            if mod is None:
                self._json(503, {"error": _admin_err}); return
            code, obj = mod.handle("GET", path, parse_qs(parsed.query), {})
            self._json(code, obj); return
        if path == "/api/maps":
            self._json(200, maps_config(parse_qs(parsed.query).get("probe", ["1"])[0] != "0")); return
        if path == "/api/mcp":
            self._json(200, {"servers": discover_mcp_servers(), "boot": BOOT_ID, "off": mcp_off_get()}); return
        if path == "/api/chat/settings":
            self._json(200, chat_settings_get()); return
        if path == "/api/lan":
            self._json(200, lan.status()); return
        self._json(404, {"error": "not found"})

    def do_PUT(self):
        if not self._guard():
            return
        parsed = urlparse(self.path)
        path = parsed.path
        length = int(self.headers.get("Content-Length") or 0)
        if length > 64 << 20:
            self._json(413, {"error": "demasiado grande"}); return
        body = self.rfile.read(length) if length else b""
        if path.startswith("/api/chats/"):
            try:
                chat_put(path[len("/api/chats/"):], json.loads(body or b"{}"))
            except (ValueError, OSError) as e:
                self._json(400, {"error": str(e)}); return
            self._json(200, {"ok": True}); return
        self._json(404, {"error": "not found"})

    def do_DELETE(self):
        if not self._guard():
            return
        parsed = urlparse(self.path)
        path = parsed.path
        if path.startswith("/api/chats/"):
            ok = chat_delete(path[len("/api/chats/"):])
            self._json(200 if ok else 404, {"ok": ok}); return
        self._json(404, {"error": "not found"})

    def do_POST(self):
        if not self._guard():
            return
        parsed = urlparse(self.path)
        path = parsed.path
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length) if length else b"{}"
        if path.startswith("/api/admin/"):
            # Cabecera propia: obliga a una comprobación CORS previa que esta WebUI nunca concede,
            # así otra web abierta en el navegador no puede lanzar instalaciones ni descargas.
            if "1" not in (self.headers.get("X-Kasaii-Admin"), self.headers.get("X-Maple-Admin")):
                self._json(403, {"error": "forbidden"}); return
            mod = admin_api()
            if mod is None:
                self._json(503, {"error": _admin_err}); return
            try:
                body = json.loads(raw.decode() or "{}")
            except json.JSONDecodeError:
                self._json(400, {"error": "invalid json"}); return
            code, obj = mod.handle("POST", path, parse_qs(parsed.query), body if isinstance(body, dict) else {})
            self._json(code, obj); return
        if path == "/api/lan":   # ofrecer el modelo en uso en la red de casa (solo desde este equipo)
            if "1" not in (self.headers.get("X-Kasaii-Admin"), self.headers.get("X-Maple-Admin")):
                self._json(403, {"error": "forbidden"}); return
            try:
                body = json.loads(raw.decode() or "{}")
                cur = lan.load()
                if isinstance(body.get("iface"), str):
                    cur["iface"] = body["iface"][:80]
                if "enabled" in body:
                    cur["enabled"] = bool(body["enabled"])
                if body.get("regenerate") or (cur["enabled"] and not cur["key"]):
                    cur["key"] = lan.new_key()
                if cur["enabled"] and not cur["iface"]:
                    its = lan.interfaces()
                    cur["iface"] = its[0]["name"] if its else ""
                lan.save(cur)
                self._json(200, lan.apply()); return
            except (ValueError, TypeError, OSError) as e:
                self._json(400, {"error": str(e)}); return
        if path == "/api/chat/settings":
            if "1" not in (self.headers.get("X-Kasaii-Admin"), self.headers.get("X-Maple-Admin")):
                self._json(403, {"error": "forbidden"}); return
            try:
                body = json.loads(raw.decode() or "{}")
                self._json(200, chat_settings_set(body if isinstance(body, dict) else {})); return
            except (ValueError, TypeError, OSError) as e:
                self._json(400, {"error": str(e)}); return
        if path == "/api/mcp/enabled":
            if "1" not in (self.headers.get("X-Kasaii-Admin"), self.headers.get("X-Maple-Admin")):
                self._json(403, {"error": "forbidden"}); return
            try:
                body = json.loads(raw.decode() or "{}")
                off = mcp_off_set(str(body.get("id") or ""), bool(body.get("on")))
            except (ValueError, AttributeError, OSError) as e:
                self._json(400, {"error": str(e)}); return
            self._json(200, {"ok": True, "off": off}); return
        if path == "/api/lang":
            if "1" not in (self.headers.get("X-Kasaii-Admin"), self.headers.get("X-Maple-Admin")):
                self._json(403, {"error": "forbidden"}); return
            try:
                body = json.loads(raw.decode() or "{}")
            except json.JSONDecodeError:
                body = {}
            value = str((body or {}).get("language") or "auto").lower()
            if value != "auto" and value not in UI_LANGS:
                self._json(400, {"error": "invalid language"}); return
            mod = admin_api()
            if mod is not None and (IA_DIR / "kasaii_config.json").exists():
                code, obj = mod.handle("POST", "/api/admin/language", {}, {"language": value})
                self._json(code, obj); return
            try:
                _lang_file().write_text(value, encoding="utf-8")
            except OSError as e:
                self._json(500, {"error": str(e)}); return
            self._json(200, {"ok": True, "language": lang_info()}); return
        if path not in ("/api/chat", "/api/debate"):
            self._json(404, {"error": "not found"}); return
        try:
            payload = json.loads(raw.decode() or "{}")
        except json.JSONDecodeError:
            self._json(400, {"error": "invalid json"}); return
        messages = payload.get("messages") or []
        if not isinstance(messages, list) or not messages:
            self._json(400, {"error": "messages required"}); return
        clean: list[dict] = []
        had_image = False
        for m in messages:
            if isinstance(m, dict) and m.get("role") in ("user", "assistant", "system"):
                c, img = content_text(m.get("content"))
                had_image = had_image or img
                if clean and clean[-1]["role"] == m["role"] and m["role"] != "system":
                    clean[-1]["content"] += "\n\n" + c   # plantillas de chat exigen roles alternos
                else:
                    clean.append({"role": m["role"], "content": c})
        if not clean:
            self._json(400, {"error": "messages required"}); return
        enabled = payload.get("enabled_mcp")
        enabled = [str(x) for x in enabled] if isinstance(enabled, list) else []
        ids = {k: str(payload[k]) for k in ("chat_id", "turn_id")      # identifican el chat y el turno
               if isinstance(payload.get(k), str) and re.fullmatch(r"[A-Za-z0-9_-]{1,64}", payload[k])}
        if payload.get("use_settings") is True:   # rellena solo los campos que faltan (un 0 o false presentes cuentan)
            saved = chat_settings_get()
            payload = {**{k: saved[k] for k in FILLABLE if k in saved and k not in payload}, **payload}
        web = payload.get("web") if isinstance(payload.get("web"), dict) else {}
        tool_mode = "demand" if payload.get("tool_mode") == "demand" else "all"
        think = think_extra(payload.get("think"))
        try:
            t = payload.get("temperature")
            temperature = 0.6 if t is None else float(t)
            max_tokens = int(payload.get("max_tokens") or 4096)
            num_ctx = max(1000, min(int(payload.get("num_ctx") or 16384), 10_000_000))
        except (TypeError, ValueError):
            self._json(400, {"error": "temperature/max_tokens inválidos"}); return
        self.send_response(200)
        self.send_header("Content-Type", "application/x-ndjson; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Accel-Buffering", "no")
        self.end_headers()
        self.close_connection = True
        if had_image:
            self._emit({"type": "notice", "text": _t("Este modelo no puede ver imágenes: se han quitado de la pregunta.")})
        mod = admin_api()
        with (mod.chat_active() if mod else contextlib.nullcontext()):
            if mod:   # motor dormido o parado: se despierta y se avisa en el chat
                try:
                    for ev in mod.wake_events():
                        self._emit(ev)
                        if ev.get("type") == "error":
                            self._emit({"type": "done"}); return
                except ConnectionError:
                    return
            real = engine_context()   # tras despertar: nunca más contexto del que tiene el motor
            if real and num_ctx > real:
                num_ctx = real
            if path == "/api/debate":
                task = clean[-1]["content"] if clean[-1]["role"] == "user" else ""
                if not task:
                    self._emit({"type": "error", "message": "task required"}); self._emit({"type": "done"}); return
                gen = debate_stream(task, str(payload.get("recipe") or "autor-revisor"), enabled, web, temperature,
                                    max_tokens, num_ctx=num_ctx, context=clean[:-1][-6:], ids=ids,
                                    tool_mode=tool_mode, think=think)
            else:
                gen = agent_stream(clean, enabled, web, temperature, max_tokens, num_ctx=num_ctx, ids=ids,
                                   tool_mode=tool_mode, extra=think)
            try:
                for ev in gen:
                    self._emit(ev)
            except ConnectionError:
                pass   # el cliente pulsó «detener»: se cierra también la conexión con Maple
            finally:
                gen.close()


class Server(ThreadingHTTPServer):
    allow_reuse_address = os.name != "nt"   # en Windows SO_REUSEADDR permitiría dos instancias en el mismo puerto

    def server_bind(self):
        if os.name == "nt" and hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()

    def handle_error(self, request, client_address):
        if isinstance(sys.exc_info()[1], ConnectionError):
            return   # el navegador cerró la conexión: normal, sin traza
        super().handle_error(request, client_address)


def main():
    _setup_console()
    ensure_style_css()
    try:
        httpd = Server((HOST, PORT), Handler)
    except OSError as e:
        sys.exit(f"No se pudo abrir {HOST}:{PORT} ({e}). ¿Ya está en marcha? Cambia el puerto con WEBUI_PORT en webui.env.")
    if "--open" in sys.argv[1:] or os.environ.get("WEBUI_OPEN") == "1":
        import webbrowser
        threading.Timer(0.8, lambda: webbrowser.open(f"http://{HOST}:{PORT}")).start()
    print(f"KASAII WebUI → http://{HOST}:{PORT}")
    print(f"  Maple API: {engine_url()}  (modelo: {engine_model()})")
    print(f"  MCP root:  {MCP_ROOT}")
    print(f"  Datos:     {DATA_DIR}  (chats/, style.css)")
    for a in mcp_apps(probe=False):
        print(f"  App MCP:   {a['display_name']} → {a['web_url']}")
    write_run_info()
    lan.setup(DATA_DIR, PORT, engine_url, admin_api, print, _t)
    if lan.load()["enabled"]:
        threading.Thread(target=lan.apply, daemon=True).start()
    lan.watch()
    mod = admin_api()
    if mod:   # sesión: arranca motor y MCP, vigila la inactividad y sabe apagarlo todo
        mod.session_boot(lambda: threading.Thread(target=httpd.shutdown, daemon=True).start())
    else:
        print(f"  Gestión:   no disponible ({_admin_err})")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nParado.")
    httpd.server_close()
    clear_run_info()
    print("KASAII WebUI cerrada.")

if __name__ == "__main__":
    main()
