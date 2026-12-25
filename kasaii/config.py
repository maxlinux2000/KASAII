"""Rutas, configuración (JSON) y overrides por variables de entorno.

Prioridad: variables de entorno > $IA_DIR/kasaii_config.json > default_config.json
Todo el estado vive en IA_DIR, así el código puede estar en un sitio de solo
lectura (por ejemplo, dentro de un AppImage).
"""
from __future__ import annotations

from .i18n import _
import copy
import json
import os
import platform
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

PKG_DIR = Path(__file__).resolve().parent
DEFAULT_CONFIG_FILE = PKG_DIR / "default_config.json"

IS_WINDOWS = os.name == "nt"
IS_MAC = sys.platform == "darwin"
IS_LINUX = sys.platform.startswith("linux")
EXE = ".exe" if IS_WINDOWS else ""

APP_NAME = "KASAII"


def os_name() -> str:
    return "windows" if IS_WINDOWS else "macos" if IS_MAC else "linux" if IS_LINUX else sys.platform


def cpu_arch() -> Optional[str]:
    m = platform.machine().lower()
    if m in ("x86_64", "amd64", "x64"):
        return "x64"
    if m in ("arm64", "aarch64"):
        return "arm64"
    return None


def default_ia_dir() -> Path:
    env = os.environ.get("IA_DIR")
    if env:
        return Path(env).expanduser().resolve()
    return Path.home() / "IA"


class Paths:
    """Todas las rutas de datos, derivadas de IA_DIR."""

    def __init__(self, base: Optional[Path] = None):
        self.base = Path(base).expanduser().resolve() if base else default_ia_dir()
        self.config = self.base / "kasaii_config.json"
        self.models = self.base / "Modelos"
        self.engine = self.base / "engine"          # binarios precompilados
        self.src = self.base / "llama.cpp"          # compilación desde código (compatible con la versión anterior)
        self.app = self.base / "app"                # copia estable del programa (para el autoarranque)
        self.logs = self.base / "logs"
        self.run = self.base / "run"
        self.downloads = self.base / "downloads"
        self.marker = self.base / ".installed-by-kasaii"
        self.pidfile = self.run / "server.pid"
        self.server_log = self.logs / "server.log"
        self.engine_commit = self.base / "engine-commit.txt"
        self.webui = self.base / "webui"            # app.py, style.css, webui.env, chats/
        self.webui_app = self.webui / "app.py"
        self.webui_env = self.webui / "webui.env"
        self.webui_pid = self.run / "webui.pid"
        self.webui_log = self.logs / "webui.log"

    def ensure(self) -> None:
        for d in (self.base, self.models, self.logs, self.run):
            d.mkdir(parents=True, exist_ok=True)
        old = self.base / ".installed-by-maple-ai"          # nombre del marcador hasta 2.7.0
        if old.exists() and not self.marker.exists():
            try:
                old.rename(self.marker)
            except OSError:
                pass


# ----------------------------------------------------------------------------- JSON

def _deep_merge(base: dict, over: dict) -> dict:
    out = copy.deepcopy(base)
    for k, v in over.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _deep_merge(out[k], v)
        else:
            out[k] = copy.deepcopy(v)
    return out


def _from_legacy(old: dict) -> dict:
    """Convierte el kasaii_config.json de los scripts bash al formato nuevo."""
    new: dict[str, Any] = {}
    m = old.get("model", {})
    maple: dict[str, Any] = {}
    for k in ("alias", "variant", "variants", "repo", "download_base_url"):
        if k in m:
            maple[k] = m[k]
    if maple:
        new["models"] = {"maple": maple}
    for sec in ("server", "runtime", "sampling"):
        if isinstance(old.get(sec), dict):
            new[sec] = old[sec]
    # el script viejo forzaba CPU; respetamos "device" solo si alguien lo cambió
    if new.get("runtime", {}).get("device") == "cpu":
        new["runtime"]["device"] = "auto"
    return new


def env_compat(name: str) -> Optional[str]:
    """Variable KASAII_<NAME>, o la antigua MAPLE_<NAME> si solo está esa."""
    return os.environ.get(f"KASAII_{name}") or os.environ.get(f"MAPLE_{name}") or None


def _migrate_config_name(paths: Paths) -> None:
    """maple_config.json (hasta 2.7.0) → kasaii_config.json."""
    old = paths.base / "maple_config.json"
    if old.exists() and not paths.config.exists():
        try:
            old.rename(paths.config)
        except OSError:
            pass


def load_config(paths: Paths) -> dict:
    _migrate_config_name(paths)
    default = json.loads(DEFAULT_CONFIG_FILE.read_text(encoding="utf-8"))
    user: dict = {}
    if paths.config.exists():
        try:
            user = json.loads(paths.config.read_text(encoding="utf-8"))
        except json.JSONDecodeError as e:
            raise SystemExit(_('❌ {config} no es JSON válido: {e}', config=paths.config, e=e))
    else:
        legacy = paths.base / "scripts" / "maple_config.json"
        if legacy.exists():
            try:
                user = _from_legacy(json.loads(legacy.read_text(encoding="utf-8")))
            except Exception:
                user = {}
    return _deep_merge(default, user)


def save_config(paths: Paths, cfg: dict) -> None:
    paths.base.mkdir(parents=True, exist_ok=True)
    tmp = paths.config.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(cfg, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    os.replace(tmp, paths.config)


# ----------------------------------------------------------------------------- ajustes efectivos

# Nombres antiguos (sin prefijo) que aceptaban los scripts bash. Se ignoran en Windows y si no
# son convertibles, porque TEMP, HOST o MODEL suelen existir con otro significado.
_LEGACY_ENV = {"PORT", "THREADS", "CTX", "MAXTOK", "VARIANT", "TEMP", "TOP_P", "TOP_K", "MIN_P",
               "REASONING_FORMAT", "DEVICE", "NGL", "N_CPU_MOE"}


def _env(name: str, conv=str) -> Any:
    """KASAII_<NAME> (recomendado) o, por compatibilidad, MAPLE_<NAME> y <NAME>. None si no hay valor válido."""
    candidates = [f"KASAII_{name}", f"MAPLE_{name}"]
    if name in _LEGACY_ENV and not IS_WINDOWS:
        candidates.append(name)
    for i, key in enumerate(candidates):
        v = os.environ.get(key)
        if v in (None, ""):
            continue
        try:
            return conv(v)
        except (TypeError, ValueError):
            if i <= 1:
                raise SystemExit(_('❌ Valor no válido en {key}={v}', key=key, v=repr(v)))
    return None


def _opt(v: Any) -> Any:
    """null / "null" / "" → None"""
    if v is None or (isinstance(v, str) and v.strip().lower() in ("", "null", "none")):
        return None
    return v


def _first(v: Any, default: Any) -> Any:
    return default if v is None else v


def auto_threads() -> int:
    n = os.cpu_count() or 2
    return max(1, min(8, n // 2 or 1))


@dataclass
class Settings:
    host: str
    port: int
    threads: int
    ctx: int
    maxtok: int
    temp: float
    top_p: float
    top_k: Optional[int]
    min_p: Optional[float]
    reasoning_format: Optional[str]
    np: int
    jinja: bool
    cache_reuse: Optional[int]
    device: str
    ngl: int
    n_cpu_moe: Optional[int]
    model_id: str
    variant: str
    alias_override: Optional[str]
    chat_template_kwargs: Optional[dict] = None     # ajustes propios del modelo (models.apply_model_settings)
    extra_args: list = field(default_factory=list)

    @property
    def api_url(self) -> str:
        return f"http://{self.host}:{self.port}/v1"

    @property
    def web_url(self) -> str:
        return f"http://{self.host}:{self.port}"

    def effective_device(self) -> str:
        if self.device in ("cpu", "gpu"):
            return self.device
        return "gpu" if (IS_MAC and cpu_arch() == "arm64") else "cpu"


def settings(cfg: dict) -> Settings:
    srv, rt, smp = cfg.get("server", {}), cfg.get("runtime", {}), cfg.get("sampling", {})

    def pick(env: str, val: Any, conv=str):
        e = _env(env, conv)
        if e is not None:
            return e
        v = _opt(val)
        return None if v is None else conv(v)

    threads = pick("THREADS", rt.get("threads"), int) or auto_threads()
    model_id = pick("ACTIVE_MODEL", cfg.get("active_model"), str) or "maple"
    variant = pick("VARIANT", cfg.get("models", {}).get("maple", {}).get("variant"), str) or "tq2"
    jinja_raw = pick("JINJA", srv.get("jinja", True), str)

    return Settings(
        host=pick("HOST", srv.get("host"), str) or "127.0.0.1",
        port=pick("PORT", srv.get("port"), int) or 10000,
        threads=threads,
        ctx=pick("CTX", rt.get("context_size"), int) or 32768,
        maxtok=pick("MAXTOK", rt.get("max_tokens"), int) or 8192,
        temp=_first(pick("TEMP", smp.get("temperature"), float), 0.6),
        top_p=_first(pick("TOP_P", smp.get("top_p"), float), 0.95),
        top_k=pick("TOP_K", smp.get("top_k"), int),
        min_p=pick("MIN_P", smp.get("min_p"), float),
        reasoning_format=pick("REASONING_FORMAT", srv.get("reasoning_format"), str),
        np=pick("NP", srv.get("parallel_slots"), int) or 1,
        jinja=str(jinja_raw).lower() not in ("false", "0", "no") if jinja_raw is not None else True,
        cache_reuse=pick("CACHE_REUSE", srv.get("cache_reuse"), int),
        device=(pick("DEVICE", rt.get("device"), str) or "auto").lower(),
        ngl=pick("NGL", rt.get("ngl"), int) or 99,
        n_cpu_moe=pick("N_CPU_MOE", rt.get("n_cpu_moe"), int),
        model_id=model_id,
        variant=variant,
        alias_override=pick("ALIAS", None, str),
    )


def running_from_appimage() -> Optional[str]:
    """Ruta del AppImage si este proceso se lanzó desde uno (sin instalar en IA_DIR/app/runtime)."""
    return os.environ.get("APPIMAGE") or None


def packaged() -> bool:
    """KASAII empaquetado (AppImage, KASAII.app o instalador de Windows): se actualiza descargando
    el paquete nuevo desde la página de la release, no sustituyendo su código."""
    return bool(os.environ.get("KASAII_PACKAGED") or os.environ.get("APPIMAGE"))


def packaged_launcher() -> Optional[str]:
    """Lanzador estable de KASAII empaquetado (lo usan los iconos y los reinicios):
    · AppImage: IA_DIR/app/kasaii-launcher (ejecutable);
    · instalador de Windows: <carpeta del programa>/KASAII.pyw (se ejecuta con el pythonw incluido)."""
    p = os.environ.get("KASAII_LAUNCHER")
    if not p or not os.path.isfile(p):
        return None
    return p if p.lower().endswith((".pyw", ".py")) or os.access(p, os.X_OK) else None
