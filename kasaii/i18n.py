"""Localización de KASAII: español (idioma del código), inglés, francés, italiano y alemán.

- El idioma se elige en «kasaii.language» de kasaii_config.json: "auto" (por defecto) o es | en | fr | it | de.
- "auto" = idioma del sistema; si no es uno de los cuatro (alemán, sueco…), inglés.
- Los textos se escriben en español en el código y se traducen con _(): el texto español es la clave
  de los diccionarios kasaii/i18n/<idioma>.json. Si falta una traducción, sale en español.
- KASAII pasa el idioma a los servidores MCP en la variable KASAII_LANG (ver docs/localizacion.md).

Solo biblioteca estándar; el diccionario de un idioma se carga una vez y ocupa unas decenas de KB.
"""
from __future__ import annotations

import json
import locale
import os
import subprocess
import sys
import threading
from pathlib import Path
from typing import Optional

SUPPORTED = ("es", "en", "fr", "it", "de")
SOURCE = "es"        # idioma en el que está escrito el código
FALLBACK = "en"      # para cualquier idioma del sistema que no esté en SUPPORTED
NAMES = {"es": "Español", "en": "English", "fr": "Français", "it": "Italiano", "de": "Deutsch"}
FLAGS = {"es": "🇪🇸", "en": "🇬🇧", "fr": "🇫🇷", "it": "🇮🇹", "de": "🇩🇪"}

_DIR = Path(__file__).resolve().parent / "i18n"
_dicts: dict[str, dict] = {}
_local = threading.local()     # idioma de la petición o tarea en curso (hilos de la WebUI)
_default: Optional[str] = None
_system: Optional[str] = None


def normalize(code: Optional[str]) -> Optional[str]:
    """'fr_FR.UTF-8' / 'it-IT' / 'English_United States' → 'fr' / 'it' / 'en'. None si no se reconoce."""
    if not code:
        return None
    c = str(code).strip().lower().replace("-", "_")
    if c in ("c", "posix", "c.utf-8", "c.utf8"):
        return None
    words = {"spanish": "es", "español": "es", "english": "en", "french": "fr", "français": "fr",
             "italian": "it", "italiano": "it", "german": "de", "deutsch": "de", "swedish": "sv"}
    for w, v in words.items():           # Windows a veces da «Spanish_Spain.1252»
        if c.startswith(w):
            return v
    c = c.split(".")[0].split("@")[0].split("_")[0]
    return c if len(c) in (2, 3) and c.isalpha() else None


def pick(code: Optional[str]) -> str:
    """Idioma de interfaz para un idioma cualquiera: uno de los cuatro, o inglés."""
    n = normalize(code)
    return n if n in SUPPORTED else FALLBACK


def _windows_ui_language() -> Optional[str]:
    try:
        import ctypes
        lcid = ctypes.windll.kernel32.GetUserDefaultUILanguage()  # type: ignore[attr-defined]
        return locale.windows_locale.get(lcid)
    except Exception:  # noqa: BLE001
        return None


def _mac_language() -> Optional[str]:
    try:
        out = subprocess.run(["defaults", "read", "-g", "AppleLanguages"], capture_output=True, text=True,
                             timeout=3).stdout
        for tok in out.replace("(", " ").replace(")", " ").replace(",", " ").split():
            tok = tok.strip('"')
            if normalize(tok):
                return tok
    except Exception:  # noqa: BLE001
        pass
    return None


def system_language() -> Optional[str]:
    """Idioma del sistema tal cual (p. ej. 'de', 'it'), o None si no se sabe."""
    global _system
    if _system is not None:
        return _system or None
    found = None
    # LANGUAGE puede ser una lista («it:en»); manda sobre LC_ALL/LC_MESSAGES/LANG, como en gettext
    for var in ("LANGUAGE", "LC_ALL", "LC_MESSAGES", "LANG"):
        for part in (os.environ.get(var) or "").split(":"):
            found = normalize(part)
            if found:
                break
        if found:
            break
    if not found and sys.platform == "win32":
        found = normalize(_windows_ui_language())
    if not found and sys.platform == "darwin":
        found = normalize(_mac_language())
    if not found:
        try:
            found = normalize(locale.getlocale()[0])
        except Exception:  # noqa: BLE001
            found = None
    _system = found or ""
    return found


def setting(cfg: Optional[dict]) -> str:
    """Valor del ajuste: 'auto' o un idioma de SUPPORTED. KASAII_LANGUAGE en el entorno manda (pruebas)."""
    env = (os.environ.get("KASAII_LANGUAGE") or "").strip().lower()
    if env in SUPPORTED:
        return env
    v = str(((cfg or {}).get("kasaii") or {}).get("language") or "auto").lower()
    return v if v in SUPPORTED else "auto"


def resolve(cfg: Optional[dict]) -> str:
    """Idioma efectivo de KASAII con esta configuración."""
    s = setting(cfg)
    return s if s != "auto" else pick(system_language())


def set_default(lang: str) -> None:
    global _default
    _default = lang if lang in SUPPORTED else FALLBACK


def init(cfg: Optional[dict]) -> str:
    lang = resolve(cfg)
    set_default(lang)
    return lang


def current() -> str:
    lang = getattr(_local, "lang", None) or _default
    if lang is None:
        try:
            from .config import Paths, load_config
            lang = init(load_config(Paths()))
        except Exception:  # noqa: BLE001
            lang = pick(system_language())
            set_default(lang)
    return lang


class using:
    """with i18n.using('fr'): … — idioma de una petición o de una tarea (por hilo)."""

    def __init__(self, lang: Optional[str]):
        self.lang = lang if lang in SUPPORTED else None

    def __enter__(self):
        self.prev = getattr(_local, "lang", None)
        if self.lang:
            _local.lang = self.lang
        return self

    def __exit__(self, *exc):
        _local.lang = self.prev
        return False


def set_thread_language(lang: Optional[str]) -> None:
    _local.lang = lang if lang in SUPPORTED else None


def dictionary(lang: str) -> dict:
    if lang == SOURCE:
        return {}
    d = _dicts.get(lang)
    if d is None:
        try:
            d = json.loads((_DIR / f"{lang}.json").read_text(encoding="utf-8"))
            d = {k: v for k, v in d.items() if not k.startswith("_") and isinstance(v, str) and v}
        except (OSError, ValueError):
            d = {}
        _dicts[lang] = d
    return d


def _(text: str, **kw) -> str:
    """Traduce un texto escrito en español. Los {nombres} se rellenan con kw."""
    lang = current()
    out = dictionary(lang).get(text, text) if lang != SOURCE else text
    if kw:
        try:
            out = out.format(**kw)
        except (KeyError, IndexError, ValueError):
            out = text.format(**kw)
    return out


def localized(value, lang: Optional[str] = None) -> str:
    """Campo de texto que puede venir traducido: «texto» o {"es": "…", "en": "…"} (catálogo, mcp.json)."""
    if isinstance(value, dict):
        lang = lang or current()
        for k in (lang, FALLBACK, SOURCE):
            if value.get(k):
                return str(value[k])
        return next((str(v) for v in value.values() if v), "")
    return "" if value is None else str(value)


def env_for_mcp(lang: Optional[str] = None) -> dict:
    """Variables que reciben los servidores MCP y sus instaladores."""
    lang = lang or current()
    return {"KASAII_LANG": lang}
