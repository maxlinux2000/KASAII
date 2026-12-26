"""Catálogo de modelos: Maple (por defecto), modelos del catálogo de KASAII (catalog.json → «models»)
y modelos ternarios añadidos por URL o fichero.

Los modelos del catálogo NO se descargan solos: aparecen en la lista y se descargan cuando el usuario
lo pide o cuando una receta de debate los necesita por primera vez."""
from __future__ import annotations

import dataclasses
import hashlib
import json
import os
import re
import shutil
from dataclasses import dataclass, field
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
    """Nota de un modelo en el idioma de la interfaz (las guardadas en kasaii_config.json están en español)."""
    m = _AUTO_NOTE.match(notes or "")
    if m:
        return _("{arch}, {p} B parámetros, {t}% ternario", arch=m["arch"], p=m["p"], t=m["t"])
    return _(notes) if notes else ""
from . import download, gguf
from .config import Paths, Settings, _env, save_config
from .util import Cancelled, KasaiiError, Reporter, human_size, ram_total_bytes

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
    meta: dict = field(default_factory=dict)   # solo modelos del catálogo: ficha completa

    @property
    def present(self) -> bool:
        return is_valid(self)


def is_valid(ref: ModelRef) -> bool:
    p = ref.path
    try:
        size = p.stat().st_size if p.is_file() else -1
        exact = int(ref.meta.get("size_bytes") or 0)
        if exact and size != exact:
            return False
        return size >= max(1, ref.min_bytes) and gguf.is_gguf(p)
    except OSError:
        return False


# ----------------------------------------------------------------------------- catálogo

# RAM aproximada para usar Maple (fichero de ~5,3 GB + contexto): por debajo, el asistente propone un modelo ligero
MAPLE_RAM_GB = 6


def maple_ref(cfg: dict, paths: Paths, variant: Optional[str] = None) -> ModelRef:
    m = cfg["models"][MAPLE_ID]
    variant = variant or m.get("variant", "tq2")
    v = m.get("variants", {}).get(variant)
    if not v:
        raise KasaiiError(_("Variante de Maple '{variant}' no válida. Opciones: {join}", variant=variant, join=', '.join(m.get('variants', {}))))
    return ModelRef(
        id=f"{MAPLE_ID}:{variant}", kind="maple", label=f"{m.get('label', 'Maple')} · {variant}",
        alias=m.get("alias", "maple-preview"), path=paths.models / m.get("dir", "maple") / v["file"],
        url=f"{m['download_base_url'].rstrip('/')}/{v['file']}", min_bytes=int(v.get("min_bytes", 0)),
        notes=v.get("notes", ""), size_hint=v.get("approx_size", ""),
        meta={"ram_gb": v.get("ram_gb") or (MAPLE_RAM_GB + 1 if variant.endswith("_f16") else MAPLE_RAM_GB)})


def custom_ref(cfg: dict, paths: Paths, model_id: str) -> ModelRef:
    c = cfg.get("custom_models", {}).get(model_id)
    if not c:
        raise KasaiiError(_("No hay ningún modelo llamado '{model_id}'.", model_id=model_id))
    path = Path(c["path"]).expanduser() if c.get("path") else paths.models / c.get("dir", model_id) / c["file"]
    return ModelRef(id=model_id, kind="custom", label=c.get("label", model_id), alias=c.get("alias", model_id),
                    path=path, url=c.get("url"), min_bytes=int(c.get("min_bytes", 0)), notes=c.get("notes", ""),
                    size_hint=c.get("size", ""))


_SAFE_ID = re.compile(r"^[a-z0-9][a-z0-9._-]{0,63}$")
_SAFE_FILE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._+-]{0,200}\.gguf$")


def catalog_entries(paths: Paths, cfg: dict) -> list[dict]:
    """Modelos válidos de la sección «models» del catálogo (remoto, copia local o incluido)."""
    from . import catalog
    out = []
    for e in catalog.load(paths, cfg).get("models") or []:
        if not isinstance(e, dict) or not _SAFE_ID.match(str(e.get("id") or "")):
            continue
        if e["id"] == MAPLE_ID or e["id"].startswith(MAPLE_ID + ":") or e["id"] in cfg.get("custom_models", {}):
            continue
        if not _SAFE_FILE.match(str(e.get("file") or "")) or not str(e.get("url") or "").startswith("https://"):
            continue
        out.append(e)
    return out


def catalog_ref(paths: Paths, e: dict) -> ModelRef:
    from . import i18n
    size = int(e.get("size_bytes") or 0)
    return ModelRef(id=e["id"], kind="catalog", label=i18n.localized(e.get("name")) or e["id"],
                    alias=str(e.get("alias") or e["id"]), path=paths.models / e["id"] / e["file"], url=e["url"],
                    min_bytes=size, notes=i18n.localized(e.get("summary") or e.get("description")),
                    size_hint=e.get("size") or (human_size(size) if size else ""), meta=e)


def list_models(cfg: dict, paths: Paths) -> list[ModelRef]:
    out = [maple_ref(cfg, paths, v) for v in cfg["models"][MAPLE_ID].get("variants", {})]
    out += [custom_ref(cfg, paths, k) for k in cfg.get("custom_models", {})]
    out += [catalog_ref(paths, e) for e in catalog_entries(paths, cfg)]
    return out


def ref_by_id(cfg: dict, paths: Paths, model_id: str) -> ModelRef:
    if model_id == MAPLE_ID:
        return maple_ref(cfg, paths)
    if model_id.startswith(MAPLE_ID + ":"):
        return maple_ref(cfg, paths, model_id.split(":", 1)[1])
    if model_id in cfg.get("custom_models", {}):
        return custom_ref(cfg, paths, model_id)
    for e in catalog_entries(paths, cfg):
        if e["id"] == model_id:
            return catalog_ref(paths, e)
    raise KasaiiError(_("No hay ningún modelo llamado '{model_id}'.", model_id=model_id))


def active_ref(cfg: dict, paths: Paths, s: Settings) -> ModelRef:
    if s.model_id in (MAPLE_ID, "") or s.model_id.startswith(MAPLE_ID + ":"):
        return maple_ref(cfg, paths, s.model_id.split(":", 1)[1] if ":" in s.model_id else s.variant)
    try:
        return ref_by_id(cfg, paths, s.model_id)
    except KasaiiError:
        return maple_ref(cfg, paths, s.variant)   # el modelo activo desapareció del catálogo: se vuelve a Maple


# ----------------------------------------------------------------------------- requisitos y ajustes por modelo

def requirements(ref: ModelRef, paths: Paths, cfg: dict) -> dict:
    """¿Puede este equipo usar el modelo? Versión del motor (min_engine) y memoria RAM."""
    from . import engine
    need_eng = int(ref.meta.get("min_engine") or 0) or None
    build = engine.build_number(paths, cfg) if need_eng else None
    total = ram_total_bytes()
    need_ram = float(ref.meta.get("ram_gb") or 0) or None
    return {"min_engine": need_eng, "engine_build": build,
            "engine_ok": None if not need_eng else (None if build is None else build >= need_eng),
            "ram_gb": need_ram, "ram_total_gb": round(total / 2**30, 1) if total else None,
            "ram_ok": None if not (need_ram and total) else total / 2**30 >= need_ram}


def check_engine(ref: ModelRef, paths: Paths, cfg: dict, rep: Optional[Reporter] = None) -> None:
    """Error si el motor es demasiado antiguo para el modelo; aviso si no se sabe su versión."""
    r = requirements(ref, paths, cfg)
    if r["engine_ok"] is False:
        raise KasaiiError(_("{label} necesita el motor llama.cpp b{need} o posterior y tienes b{have}. "
                           "Actualiza el motor («⬇ Instalar / actualizar motor») y vuelve a intentarlo.",
                           label=ref.label, need=r["min_engine"], have=r["engine_build"]))
    if r["engine_ok"] is None and r["min_engine"] and rep:
        rep.warn(_("No sé qué versión tiene el motor; {label} necesita b{need} o posterior. "
                   "Si responde sin sentido, actualiza el motor.", label=ref.label, need=r["min_engine"]))


# llama-server: opciones que un modelo del catálogo puede pedir (el resto se ignora: el catálogo viene de internet)
_EXTRA_FLAGS = {"-fa": r"on|off|auto", "--flash-attn": r"on|off|auto", "--cache-type-k": r"[a-z0-9_]{2,8}",
                "--cache-type-v": r"[a-z0-9_]{2,8}", "-ub": r"\d{1,5}", "--ubatch-size": r"\d{1,5}",
                "-b": r"\d{1,5}", "--batch-size": r"\d{1,5}", "--swa-full": None, "--no-context-shift": None}
_SETTING_ENV = {"context_size": "CTX", "max_tokens": "MAXTOK", "temperature": "TEMP", "top_p": "TOP_P",
                "top_k": "TOP_K", "min_p": "MIN_P"}


def model_settings(cfg: dict, ref: ModelRef) -> dict:
    """Ajustes propios del modelo: los del catálogo y, encima, los que haya cambiado el usuario."""
    base = dict(ref.meta.get("settings") or {}) if ref.kind == "catalog" else {}
    user = (cfg.get("model_settings") or {}).get(ref.id) or {}
    out = {**base, **{k: v for k, v in user.items() if v is not None}}
    if isinstance(base.get("chat_template_kwargs"), dict) or isinstance(user.get("chat_template_kwargs"), dict):
        out["chat_template_kwargs"] = {**(base.get("chat_template_kwargs") or {}), **(user.get("chat_template_kwargs") or {})}
    return out


def safe_extra_args(args) -> list[str]:
    out, it = [], iter(args if isinstance(args, list) else [])
    for a in it:
        a = str(a)
        if a not in _EXTRA_FLAGS:
            continue
        rx = _EXTRA_FLAGS[a]
        if rx is None:
            out.append(a)
            continue
        v = str(next(it, ""))
        if re.fullmatch(rx, v):
            out += [a, v]
    return out


def apply_model_settings(s: Settings, cfg: dict, ref: ModelRef) -> Settings:
    """Settings del motor para este modelo. Las variables de entorno (KASAII_CTX…) siguen mandando."""
    ms = model_settings(cfg, ref)
    if not ms:
        return s
    conv = {"context_size": ("ctx", int), "max_tokens": ("maxtok", int), "temperature": ("temp", float),
            "top_p": ("top_p", float), "top_k": ("top_k", int), "min_p": ("min_p", float)}
    upd: dict = {}
    for key, (attr, fn) in conv.items():
        if key in ms and _env(_SETTING_ENV[key], fn) is None:
            try:
                upd[attr] = None if ms[key] is None else fn(ms[key])
            except (TypeError, ValueError):
                pass
    ctk = ms.get("chat_template_kwargs")
    if isinstance(ctk, dict) and all(re.fullmatch(r"[a-z_]{1,40}", str(k)) for k in ctk):
        upd["chat_template_kwargs"] = {str(k): v for k, v in ctk.items() if isinstance(v, (str, int, float, bool))}
    upd["extra_args"] = safe_extra_args(ms.get("extra_args"))
    return dataclasses.replace(s, **upd)


def save_model_setting(cfg: dict, paths: Paths, model_id: str, key: str, value) -> None:
    if key not in ("context_size", "temperature", "reasoning_effort"):
        raise KasaiiError(_("Ajuste no válido: {k}", k=key))
    ms = cfg.setdefault("model_settings", {}).setdefault(model_id, {})
    if key == "reasoning_effort":
        ctk = ms.setdefault("chat_template_kwargs", {})
        if value in (None, ""):
            ctk.pop("reasoning_effort", None)
        else:
            ctk["reasoning_effort"] = str(value)
    elif value in (None, ""):
        ms.pop(key, None)
    else:
        ms[key] = int(value) if key == "context_size" else float(value)
    save_config(paths, cfg)


def active_id(cfg: dict) -> str:
    a = cfg.get("active_model", MAPLE_ID)
    if a == MAPLE_ID:
        return f"{MAPLE_ID}:{cfg['models'][MAPLE_ID].get('variant', 'tq2')}"
    return a


def set_active(cfg: dict, paths: Paths, model_id: str) -> ModelRef:
    ref = ref_by_id(cfg, paths, model_id)
    if ref.kind == "catalog":
        check_engine(ref, paths, cfg)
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
        raise KasaiiError(_('No encuentro {path} y no tiene URL de descarga.', path=ref.path))
    if ref.kind == "catalog":
        from . import installer
        need = int(ref.meta.get("size_bytes") or 0)
        free = installer.disk_free_gib(paths.models if paths.models.exists() else paths.base)
        if need and free * 2**30 < need * 1.05:
            raise KasaiiError(_("No hay sitio: {label} necesita {need} y quedan {free} GiB libres.",
                               label=ref.label, need=human_size(need), free=f"{free:.1f}"))
    rep.step(_('Descargando {name} (reanudable si se corta)', name=ref.path.name))
    rep.log(_('URL: {url}', url=ref.url))
    download.download(ref.url, ref.path, rep, label=ref.label,
                      expected_size=int(ref.meta.get("size_bytes") or 0) or None)
    if not is_valid(ref):
        raise KasaiiError(_("El fichero descargado no es válido (tamaño o cabecera GGUF). Bórralo y reintenta."))
    sha = str(ref.meta.get("sha256") or "").lower()
    if sha:
        rep.step(_("Comprobando la suma sha256 (puede tardar un minuto)"))
        if file_sha256(ref.path, rep) != sha:
            bad = ref.path.with_name(ref.path.name + ".corrupto")
            ref.path.replace(bad)
            bad.unlink(missing_ok=True)
            raise KasaiiError(_("La suma sha256 de {name} no coincide con la del catálogo: se ha borrado. Vuelve a descargarlo.",
                               name=ref.path.name))
        rep.log(_("sha256 correcto."))
    rep.log(_('✅ Listo: {path}', path=ref.path))
    return ref.path


def file_sha256(path: Path, rep: Optional[Reporter] = None) -> str:
    h = hashlib.sha256()
    total = path.stat().st_size
    done = 0
    with open(path, "rb") as f:
        while True:
            b = f.read(8 << 20)
            if not b:
                break
            h.update(b)
            done += len(b)
            if rep:
                rep.progress(done, total, "sha256")
                rep.check_cancel()
    if rep:
        rep.progress_done()
    return h.hexdigest()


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
        raise KasaiiError(_("Indica una URL o la ruta de un fichero .gguf"))
    local = Path(source).expanduser()
    is_url = bool(re.match(r"^(https?|hf)://", source))
    if not is_url and not local.is_file():
        raise KasaiiError(_('No es una URL http(s) ni un fichero existente: {source}', source=source))

    if is_url:
        url = normalize_url(source)
        fname = unquote(Path(urlparse(url).path).name)
        if not fname.lower().endswith(".gguf"):
            raise KasaiiError(_("La URL debe apuntar directamente a un fichero .gguf "
                             "(en Hugging Face: botón ⬇ del fichero, o la página /blob/main/...gguf)."))
        if re.search(r"-\d{5}-of-\d{5}\.gguf$", fname):
            raise KasaiiError(_("Modelos partidos en varios .gguf todavía no están soportados."))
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
        raise KasaiiError(_('El fichero no es un GGUF válido: {e}', e=e))
    rep.log(info.summary())
    if require_ternary and not info.is_ternary:
        if not rep.confirm(_("'{fname}' no parece un modelo ternario (no tiene tensores TQ1_0/TQ2_0/Q2_0).\n¿Quieres registrarlo igualmente?", fname=fname), default=False):
            if is_url and rep.confirm(_("¿Borrar el fichero descargado?"), default=True):
                delete_file(ref, paths)
            raise KasaiiError(_("Modelo no añadido."))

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


def _place(src: Path, dest: Path, move: bool, rep: Reporter, label: str) -> None:
    """Pone src en dest: renombrar si es el mismo disco (instantáneo); si no, copia con barra de progreso y, al mover,
    borra el original solo cuando la copia está completa."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    if move:
        try:
            os.replace(src, dest)
            rep.log(_("Movido a {dest}", dest=dest))
            return
        except OSError:
            pass                                    # otro disco: se copia
    total = src.stat().st_size
    tmp = dest.with_name(dest.name + ".part")
    done = 0
    with open(src, "rb") as fi, open(tmp, "wb") as fo:
        while True:
            buf = fi.read(8 * 2**20)
            if not buf:
                break
            fo.write(buf)
            done += len(buf)
            rep.progress(done, total, label)
            try:
                rep.check_cancel()
            except Cancelled:
                fo.close()
                tmp.unlink(missing_ok=True)
                raise
    os.replace(tmp, dest)
    rep.log(_("Copiado a {dest}", dest=dest))
    if move:
        try:
            src.unlink()
        except OSError as e:
            rep.warn(_("No se pudo borrar el original ({e}): queda también en {src}", e=e, src=src))


def import_local(cfg: dict, paths: Paths, source: str, rep: Reporter, move: bool = True) -> ModelRef:
    """Usa un .gguf que ya está en el equipo en vez de descargarlo. Si es un modelo conocido (variante de Maple o del
    catálogo), va a su sitio y cuenta como descargado; si no, se registra como modelo propio en Modelos/<id>/."""
    src = Path(source.strip().strip('"').strip("'")).expanduser()
    if not src.is_file():
        raise KasaiiError(_("No existe el fichero: {path}", path=src))
    if not src.name.lower().endswith(".gguf"):
        raise KasaiiError(_("El fichero tiene que ser un .gguf"))
    if re.search(r"-\d{5}-of-\d{5}\.gguf$", src.name, re.I):
        raise KasaiiError(_("Modelos partidos en varios .gguf todavía no están soportados."))
    rep.step(_("Comprobando el fichero GGUF"))
    try:
        info = gguf.read_info(src)
    except gguf.GGUFError as e:
        raise KasaiiError(_('El fichero no es un GGUF válido: {e}', e=e))
    rep.log(info.summary())
    if not info.is_ternary:
        rep.warn(_("'{fname}' no parece un modelo ternario: funcionará, pero puede ir lento sin tarjeta gráfica.",
                   fname=src.name))
    size = src.stat().st_size
    known = None
    for r in list_models(cfg, paths):
        if r.kind == "custom" or r.path.name != src.name:
            continue
        exact = (r.meta or {}).get("size_bytes")
        if (exact and size != exact) or (r.min_bytes and size < r.min_bytes):
            rep.warn(_("Se llama como {label} pero su tamaño no coincide: se registra como modelo propio.", label=r.label))
            continue
        known = r
        break
    if known:
        if src.resolve() == known.path.resolve():
            return known
        if is_valid(known):
            rep.log(_("{label} ya estaba en su sitio: no se toca el fichero elegido.", label=known.label))
            return known
        rep.step(_("Colocando {label}", label=known.label))
        _place(src, known.path, move, rep, known.label)
        sha = (known.meta or {}).get("sha256")
        if sha:
            rep.step(_("Comprobando {label}", label=known.label))
            if file_sha256(known.path, rep) != sha:
                rep.warn(_("La suma sha256 no coincide con la del catálogo: el fichero puede estar dañado."))
        return known
    stem = re.sub(r"\.gguf$", "", src.name, flags=re.I)
    mid = _slug(stem)
    dest = paths.models / mid / src.name
    if src.resolve() != dest.resolve():
        rep.step(_("Colocando {fname}", fname=src.name))
        if dest.exists() and dest.stat().st_size == size:
            rep.log(_("Ya estaba en {dest}", dest=dest))
        else:
            _place(src, dest, move, rep, src.name)
    return add_custom(cfg, paths, str(dest), rep, model_id=mid, require_ternary=False)
