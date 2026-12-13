"""Catálogo de modelos: Maple (por defecto) y modelos ternarios añadidos por URL o fichero."""
from __future__ import annotations

import re
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Optional
from urllib.parse import unquote, urlparse

from .i18n import _


def N_(text: str) -> str:
    """Marca un texto para traducir sin traducirlo aquí (se traduce al mostrarlo)."""
    return text


# notas de las variantes de Maple (default_config.json): se traducen al mostrarlas
_DEFAULT_NOTES = (
    N_("Recomendada. TQ2_0 + cabeza Q4_K. Buen equilibrio velocidad/calidad."),
    N_("TQ2_0 + cabeza FP16. Más calidad en la cabeza, más RAM."),
    N_("Más compacta. Algo más lenta según DeepGrove."),
    N_("TQ1_0 + cabeza FP16."),
)
_AUTO_NOTE = re.compile(r"^(?P<arch>[\w.-]+), (?P<p>[\d.]+) B parámetros, (?P<t>\d+)% ternario$")


def display_notes(notes: str) -> str:
    """Nota de un modelo en el idioma de la interfaz (las guardadas en maple_config.json están en español)."""
    m = _AUTO_NOTE.match(notes or "")
    if m:
        return _("{arch}, {p} B parámetros, {t}% ternario", arch=m["arch"], p=m["p"], t=m["t"])
    return _(notes) if notes else ""
from . import download, gguf
from .config import Paths, Settings, save_config
from .util import MapleError, Reporter

MAPLE_ID = "maple"


@dataclass
class ModelRef:
    id: str              # "maple:tq2" o el id del modelo propio
    kind: str            # "maple" | "custom"
    label: str
    alias: str
    path: Path
    url: Optional[str]
    min_bytes: int = 0
    notes: str = ""
    size_hint: str = ""

    @property
    def present(self) -> bool:
        return is_valid(self)


def is_valid(ref: ModelRef) -> bool:
    p = ref.path
    try:
        return p.is_file() and p.stat().st_size >= max(1, ref.min_bytes) and gguf.is_gguf(p)
    except OSError:
        return False


# ----------------------------------------------------------------------------- catálogo

def maple_ref(cfg: dict, paths: Paths, variant: Optional[str] = None) -> ModelRef:
    m = cfg["models"][MAPLE_ID]
    variant = variant or m.get("variant", "tq2")
    v = m.get("variants", {}).get(variant)
    if not v:
        raise MapleError(_("Variante de Maple '{variant}' no válida. Opciones: {join}", variant=variant, join=', '.join(m.get('variants', {}))))
    return ModelRef(
        id=f"{MAPLE_ID}:{variant}", kind="maple", label=f"{m.get('label', 'Maple')} · {variant}",
        alias=m.get("alias", "maple-preview"), path=paths.models / m.get("dir", "maple") / v["file"],
        url=f"{m['download_base_url'].rstrip('/')}/{v['file']}", min_bytes=int(v.get("min_bytes", 0)),
        notes=v.get("notes", ""), size_hint=v.get("approx_size", ""))


def custom_ref(cfg: dict, paths: Paths, model_id: str) -> ModelRef:
    c = cfg.get("custom_models", {}).get(model_id)
    if not c:
        raise MapleError(_("No hay ningún modelo llamado '{model_id}'.", model_id=model_id))
    path = Path(c["path"]).expanduser() if c.get("path") else paths.models / c.get("dir", model_id) / c["file"]
    return ModelRef(id=model_id, kind="custom", label=c.get("label", model_id), alias=c.get("alias", model_id),
                    path=path, url=c.get("url"), min_bytes=int(c.get("min_bytes", 0)), notes=c.get("notes", ""),
                    size_hint=c.get("size", ""))


def list_models(cfg: dict, paths: Paths) -> list[ModelRef]:
    out = [maple_ref(cfg, paths, v) for v in cfg["models"][MAPLE_ID].get("variants", {})]
    out += [custom_ref(cfg, paths, k) for k in cfg.get("custom_models", {})]
    return out


def ref_by_id(cfg: dict, paths: Paths, model_id: str) -> ModelRef:
    if model_id == MAPLE_ID:
        return maple_ref(cfg, paths)
    if model_id.startswith(MAPLE_ID + ":"):
        return maple_ref(cfg, paths, model_id.split(":", 1)[1])
    return custom_ref(cfg, paths, model_id)


def active_ref(cfg: dict, paths: Paths, s: Settings) -> ModelRef:
    if s.model_id in (MAPLE_ID, "") or s.model_id.startswith(MAPLE_ID + ":"):
        return maple_ref(cfg, paths, s.model_id.split(":", 1)[1] if ":" in s.model_id else s.variant)
    return custom_ref(cfg, paths, s.model_id)


def active_id(cfg: dict) -> str:
    a = cfg.get("active_model", MAPLE_ID)
    if a == MAPLE_ID:
        return f"{MAPLE_ID}:{cfg['models'][MAPLE_ID].get('variant', 'tq2')}"
    return a


def set_active(cfg: dict, paths: Paths, model_id: str) -> ModelRef:
    ref = ref_by_id(cfg, paths, model_id)
    if ref.kind == "maple":
        cfg["active_model"] = MAPLE_ID
        cfg["models"][MAPLE_ID]["variant"] = ref.id.split(":", 1)[1]
    else:
        cfg["active_model"] = ref.id
    save_config(paths, cfg)
    return ref


# ----------------------------------------------------------------------------- descargas

def ensure_model(ref: ModelRef, paths: Paths, rep: Reporter) -> Path:
    """Descarga el modelo si no está (o lo recupera de una instalación antigua)."""
    if is_valid(ref):
        rep.log(_('Ya está descargado y parece válido: {path}', path=ref.path))
        return ref.path
    if ref.kind == "maple":
        for legacy_dir in (Path.home() / "maple" / "models",):
            legacy = legacy_dir / ref.path.name
            if legacy.is_file() and legacy != ref.path and is_valid(ModelRef(**{**ref.__dict__, "path": legacy})):
                rep.step(_('Encontrado en una instalación anterior: {legacy} (se copia, el original no se borra)', legacy=legacy))
                ref.path.parent.mkdir(parents=True, exist_ok=True)
                tmp = ref.path.with_name(ref.path.name + ".part")
                shutil.copyfile(legacy, tmp)
                tmp.replace(ref.path)
                return ref.path
    if not ref.url:
        raise MapleError(_('No encuentro {path} y no tiene URL de descarga.', path=ref.path))
    rep.step(_('Descargando {name} (reanudable si se corta)', name=ref.path.name))
    rep.log(_('URL: {url}', url=ref.url))
    download.download(ref.url, ref.path, rep, label=ref.path.name)
    if not is_valid(ref):
        raise MapleError(_("El fichero descargado no es válido (tamaño o cabecera GGUF). Bórralo y reintenta."))
    rep.log(_('✅ Listo: {path}', path=ref.path))
    return ref.path


def delete_file(ref: ModelRef, paths: Paths) -> None:
    """Borra el .gguf si está dentro de IA_DIR/Modelos (nunca ficheros externos del usuario)."""
    for p in (ref.path, ref.path.with_name(ref.path.name + ".part")):
        if p.exists() and paths.models.resolve() in p.resolve().parents:
            p.unlink()
    d = ref.path.parent
    if d.exists() and d != paths.models and paths.models.resolve() in d.resolve().parents and not any(d.iterdir()):
        d.rmdir()


# ----------------------------------------------------------------------------- modelos propios

def normalize_url(url: str) -> str:
    url = url.strip()
    # https://huggingface.co/org/repo/blob/main/f.gguf → .../resolve/main/f.gguf
    url = re.sub(r"^(https?://huggingface\.co/[^/]+/[^/]+)/blob/", r"\1/resolve/", url)
    # atajo hf://org/repo/fichero.gguf
    m = re.match(r"^hf://([^/]+/[^/]+)/(.+)$", url)
    if m:
        url = f"https://huggingface.co/{m.group(1)}/resolve/main/{m.group(2)}"
    return url


def _slug(text: str) -> str:
    s = re.sub(r"[^a-z0-9._-]+", "-", text.lower()).strip("-.")
    return s[:60] or "modelo"


def add_custom(cfg: dict, paths: Paths, source: str, rep: Reporter, alias: Optional[str] = None,
               model_id: Optional[str] = None, activate: bool = False, require_ternary: bool = True) -> ModelRef:
    """Registra (y descarga si es URL) un modelo GGUF ternario."""
    source = source.strip().strip('"').strip("'")
    if not source:
        raise MapleError(_("Indica una URL o la ruta de un fichero .gguf"))
    local = Path(source).expanduser()
    is_url = bool(re.match(r"^(https?|hf)://", source))
    if not is_url and not local.is_file():
        raise MapleError(_('No es una URL http(s) ni un fichero existente: {source}', source=source))

    if is_url:
        url = normalize_url(source)
        fname = unquote(Path(urlparse(url).path).name)
        if not fname.lower().endswith(".gguf"):
            raise MapleError(_("La URL debe apuntar directamente a un fichero .gguf "
                             "(en Hugging Face: botón ⬇ del fichero, o la página /blob/main/...gguf)."))
        if re.search(r"-\d{5}-of-\d{5}\.gguf$", fname):
            raise MapleError(_("Modelos partidos en varios .gguf todavía no están soportados."))
    else:
        url, fname = None, local.name

    stem = re.sub(r"\.gguf$", "", fname, flags=re.I)
    mid = _slug(model_id or stem)
    if mid == MAPLE_ID or mid.startswith(MAPLE_ID + ":"):
        mid = f"{mid}-custom"
    customs = cfg.setdefault("custom_models", {})
    base, n = mid, 2
    while mid in customs and customs[mid].get("url") != url:
        mid, n = f"{base}-{n}", n + 1

    entry: dict = {"label": stem, "alias": alias or _slug(stem), "file": fname, "url": url, "dir": mid}
    if not is_url:
        entry["path"] = str(local.resolve())
    ref = ModelRef(id=mid, kind="custom", label=stem, alias=entry["alias"],
                   path=Path(entry["path"]) if not is_url else paths.models / mid / fname, url=url)

    if is_url and not is_valid(ref):
        rep.step(_('Descargando modelo propio: {fname}', fname=fname))
        rep.log(_('URL: {url}', url=url))
        download.download(url, ref.path, rep, label=fname)

    rep.step(_("Comprobando el fichero GGUF"))
    try:
        info = gguf.read_info(ref.path)
    except gguf.GGUFError as e:
        if is_url:
            delete_file(ref, paths)
        raise MapleError(_('El fichero no es un GGUF válido: {e}', e=e))
    rep.log(info.summary())
    if require_ternary and not info.is_ternary:
        if not rep.confirm(_("'{fname}' no parece un modelo ternario (no tiene tensores TQ1_0/TQ2_0).\n¿Quieres registrarlo igualmente?", fname=fname), default=False):
            if is_url and rep.confirm(_("¿Borrar el fichero descargado?"), default=True):
                delete_file(ref, paths)
            raise MapleError(_("Modelo no añadido."))

    entry.update(arch=info.arch, ternary=info.is_ternary, size=f"{ref.path.stat().st_size / 2**30:.1f} GiB",
                 params_b=round(info.total_params / 1e9, 1), ternary_pct=round(info.ternary_fraction * 100),
                 notes=f"{info.arch}, {info.total_params / 1e9:.1f} B parámetros, "
                       f"{info.ternary_fraction:.0%} ternario")
    customs[mid] = entry
    if activate:
        cfg["active_model"] = mid
    save_config(paths, cfg)
    rep.log(_("✅ Modelo añadido como '{mid}' (alias en la API: {alias})", mid=mid, alias=entry['alias'])
            + (" y marcado como activo" if activate else ""))
    return custom_ref(cfg, paths, mid)


def remove_custom(cfg: dict, paths: Paths, model_id: str, delete: bool = True) -> None:
    ref = custom_ref(cfg, paths, model_id)
    if delete:
        delete_file(ref, paths)
    cfg["custom_models"].pop(model_id, None)
    if cfg.get("active_model") == model_id:
        cfg["active_model"] = MAPLE_ID
    save_config(paths, cfg)
