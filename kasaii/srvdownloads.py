"""Descargas grandes que declara un servidor MCP en su kasaii.json («downloads»).

KASAII las hace en la misma cola que la instalación del servidor, con su barra de progreso (velocidad, tiempo
restante, reanudación) y comprobando tamaño y sha256. Así «instalado» quiere decir «funciona del todo», y el
servidor no necesita una página de configuración solo para bajar un modelo.

    "downloads": [{
      "id": "bge-m3",
      "label": {"es": "Modelo de búsqueda semántica (bge-m3)", "en": "…"},
      "urls": ["https://huggingface.co/…/bge-m3-Q8_0.gguf"],      # varias = espejos, en orden
      "size": 634553856,                                           # bytes (recomendado)
      "sha256": "…",                                               # recomendado
      "dest": "{models}/bge-m3/bge-m3-Q8_0.gguf"                   # {models} = IA_DIR/Modelos · {target} = su carpeta
    }]

Claves opcionales:
    "optional": true      no se descarga sin que el usuario lo marque en la Tienda (casilla apagada, con el tamaño)
    "ram_gb": 4           si el equipo tiene menos RAM, la Tienda avisa antes (pero deja hacerlo)
    "extract": "{models}/voz"   en lugar de «dest»: el fichero (.tar.gz, .tar.bz2, .tar.xz, .zip) se comprueba
                          (exige «size» y «sha256»), se descomprime dentro de esa carpeta (solo ficheros normales,
                          sin rutas que salgan de ella ni enlaces) y se borra. La marca .kasaii-extracted.json de la
                          carpeta guarda, por «id», el sha256 y la lista de ficheros: así se sabe que ya está.
                          KASAII 2.7.5 ignora las entradas sin «dest».

Un fallo no rompe la instalación: queda el aviso y el servidor puede ofrecer la descarga en su propia página.
"""
from __future__ import annotations

import json
import re
import shutil
import tarfile
import zipfile
from pathlib import Path
from typing import Optional

from . import download, i18n
from .config import Paths
from .i18n import _
from .util import KasaiiError, Reporter, human_size, ram_total_bytes

MAX_ITEMS = 16
MAX_SIZE = 64 * 2**30
MAX_EXTRACTED = 64 * 2**30          # tope de lo descomprimido (bombas de descompresión)
MARK = ".kasaii-extracted.json"
_SHA = re.compile(r"^[0-9a-fA-F]{64}$")
_ARCH = (".tar.gz", ".tgz", ".tar.bz2", ".tbz2", ".tar.xz", ".txz", ".zip")


def _roots(paths: Paths, target: Path) -> dict[str, Path]:
    return {"{models}": paths.models, "{target}": target}


def _dest(paths: Paths, target: Path, raw: str) -> Optional[Path]:
    """Ruta de destino segura: empieza por {models}/ o {target}/, sin «..», y queda dentro de esa carpeta."""
    if not isinstance(raw, str) or "\\" in raw or "\x00" in raw:
        return None
    for key, root in _roots(paths, target).items():
        if raw.startswith(key + "/"):
            rel = raw[len(key) + 1:]
            parts = rel.split("/")
            if not rel or any(p in ("", ".", "..") for p in parts):
                return None
            root = root.resolve()
            p = (root / rel).resolve()
            return p if root in p.parents else None
    return None


def _marks(folder: Path) -> dict:
    try:
        d = json.loads((folder / MARK).read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _extracted(folder: Path, did: str, sha: Optional[str]) -> bool:
    m = _marks(folder).get(did)
    if not isinstance(m, dict) or m.get("sha256") != sha or not isinstance(m.get("files"), list):
        return False
    return all((folder / f).is_file() for f in m["files"] if isinstance(f, str))


def declared(paths: Paths, man: Optional[dict], target: Path) -> list[dict]:
    """Descargas válidas de una ficha. Las que no cumplen se ignoran (la ficha viene de fuera)."""
    out = []
    items = (man or {}).get("downloads")
    if not isinstance(items, list):
        return out
    for d in items[:MAX_ITEMS]:
        if not isinstance(d, dict):
            continue
        urls = d.get("urls") or ([d["url"]] if isinstance(d.get("url"), str) else [])
        urls = [u for u in urls if isinstance(u, str) and u.startswith("https://") and len(u) < 2000][:4]
        size = d.get("size")
        size = size if isinstance(size, int) and 0 < size <= MAX_SIZE else None
        sha = d.get("sha256") if isinstance(d.get("sha256"), str) and _SHA.match(d["sha256"]) else None
        sha = sha.lower() if sha else None
        extract = _dest(paths, target, d.get("extract")) if d.get("extract") and not d.get("dest") else None
        if extract is not None:
            name = urls[0].rsplit("/", 1)[-1].split("?")[0].lower() if urls else ""
            if not (size and sha and name.endswith(_ARCH)):
                continue                     # descomprimir exige tamaño, sha256 y un formato conocido
            did = re.sub(r"[^A-Za-z0-9._-]", "_", str(d.get("id") or name))[:60]
            dest = paths.downloads / "srv" / f"{did}-{sha[:12]}{next(x for x in _ARCH if name.endswith(x))}"
            present = _extracted(extract, did, sha)
        else:
            dest = _dest(paths, target, d.get("dest"))
            did = str(d.get("id") or (dest.name if dest else ""))[:60]
            present = bool(dest) and dest.is_file() and (size is None or dest.stat().st_size == size)
        if not urls or not dest:
            continue
        ram = d.get("ram_gb")
        label = i18n.localized(d.get("label")) or did
        out.append({"id": did, "label": label[:120], "urls": urls, "size": size, "sha256": sha, "dest": dest,
                    "extract": extract, "optional": d.get("optional") is True,
                    "ram_gb": float(ram) if isinstance(ram, (int, float)) and 0 < ram < 1024 else None,
                    "present": present})
    return out


def summary(paths: Paths, man: Optional[dict], target: Path) -> list[dict]:
    """Para la tienda y el asistente: qué se descargará y cuánto ocupa."""
    total = ram_total_bytes()
    return [{"id": d["id"], "label": d["label"], "size": d["size"], "size_text": human_size(d["size"]) if d["size"] else "",
             "present": d["present"], "optional": d["optional"], "ram_gb": d["ram_gb"],
             "ram_ok": None if not (d["ram_gb"] and total) else total / 2**30 >= d["ram_gb"],
             "ram_total_gb": round(total / 2**30, 1) if total else None}
            for d in declared(paths, man, target)]


def _safe_extract(archive: Path, folder: Path) -> list[str]:
    """Descomprime solo ficheros normales dentro de «folder» (sin rutas absolutas, «..», enlaces ni dispositivos)
    y devuelve sus rutas relativas."""
    folder.mkdir(parents=True, exist_ok=True)
    root = folder.resolve()
    files: list[str] = []
    total = 0

    def target_of(name: str) -> Optional[Path]:
        name = name.replace("\\", "/")
        if name.startswith("/") or any(p == ".." for p in name.split("/")):
            return None
        p = (root / name).resolve()
        return p if root in p.parents else None

    if archive.name.endswith(".zip"):
        with zipfile.ZipFile(archive) as z:
            for info in z.infolist():
                if info.is_dir():
                    continue
                mode = (info.external_attr >> 16) & 0o170000
                if mode and mode != 0o100000:          # enlaces y otros: fuera
                    continue
                p = target_of(info.filename)
                total += info.file_size
                if p is None or total > MAX_EXTRACTED:
                    continue
                p.parent.mkdir(parents=True, exist_ok=True)
                with z.open(info) as src, open(p, "wb") as dst:
                    shutil.copyfileobj(src, dst)
                files.append(p.relative_to(root).as_posix())
    else:
        with tarfile.open(archive) as tf:
            for m in tf:
                if not m.isfile():
                    continue
                p = target_of(m.name)
                total += m.size
                if p is None or total > MAX_EXTRACTED:
                    continue
                p.parent.mkdir(parents=True, exist_ok=True)
                src = tf.extractfile(m)
                if src is None:
                    continue
                with src, open(p, "wb") as dst:
                    shutil.copyfileobj(src, dst)
                files.append(p.relative_to(root).as_posix())
    return files


def _mark(folder: Path, did: str, sha: str, files: list[str]) -> None:
    marks = _marks(folder)
    marks[did] = {"sha256": sha, "files": files}
    tmp = folder / (MARK + ".tmp")
    tmp.write_text(json.dumps(marks, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(folder / MARK)


def fetch_all(paths: Paths, man: Optional[dict], target: Path, rep: Reporter,
              optional: Optional[set] = None) -> None:
    """optional: ids de las descargas opcionales que el usuario ha marcado en la Tienda (las demás no se bajan)."""
    from .models import file_sha256
    for d in declared(paths, man, target):
        if d["present"]:
            rep.log(_("{label}: ya estaba descargado.", label=d["label"]))
            continue
        if d["optional"] and d["id"] not in (optional or set()):
            continue
        rep.step(_("Descargando {label}", label=d["label"]) + (f" ({human_size(d['size'])})" if d["size"] else ""))
        last: Optional[Exception] = None
        for url in d["urls"]:
            try:
                download.download(url, d["dest"], rep, label=d["label"], expected_size=d["size"])
                if d["sha256"]:
                    rep.step(_("Comprobando {label}", label=d["label"]))
                    if file_sha256(d["dest"], rep) != d["sha256"]:
                        d["dest"].unlink(missing_ok=True)
                        raise KasaiiError(_("La suma sha256 de {label} no coincide: fichero borrado.", label=d["label"]))
                if d["extract"] is not None:
                    rep.step(_("Descomprimiendo {label}", label=d["label"]))
                    try:
                        files = _safe_extract(d["dest"], d["extract"])
                    except (OSError, tarfile.TarError, zipfile.BadZipFile, EOFError) as err:
                        raise KasaiiError(_("No se pudo descomprimir {label}: {e}", label=d["label"], e=err))
                    finally:
                        d["dest"].unlink(missing_ok=True)
                    if not files:
                        raise KasaiiError(_("{label}: el archivo no contenía ficheros válidos.", label=d["label"]))
                    _mark(d["extract"], d["id"], d["sha256"], files)
                rep.log(_("✅ {label} descargado.", label=d["label"]))
                last = None
                break
            except KasaiiError as err:
                last = err
                rep.log(f"  {url}: {str(err).splitlines()[0]}")
        if last:
            rep.warn(_("{label} no se pudo descargar ({e}). El servidor funciona igual; puedes reintentarlo "
                       "reinstalándolo desde la Tienda.", label=d["label"], e=str(last).splitlines()[0]))
