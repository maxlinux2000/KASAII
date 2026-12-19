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

Un fallo no rompe la instalación: queda el aviso y el servidor puede ofrecer la descarga en su propia página.
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Optional

from . import download, i18n
from .config import Paths
from .i18n import _
from .util import KasaiiError, Reporter, human_size

MAX_ITEMS = 8
MAX_SIZE = 64 * 2**30
_SHA = re.compile(r"^[0-9a-fA-F]{64}$")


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
        dest = _dest(paths, target, d.get("dest"))
        size = d.get("size")
        size = size if isinstance(size, int) and 0 < size <= MAX_SIZE else None
        sha = d.get("sha256") if isinstance(d.get("sha256"), str) and _SHA.match(d["sha256"]) else None
        if not urls or not dest:
            continue
        label = i18n.localized(d.get("label")) or str(d.get("id") or dest.name)
        out.append({"id": str(d.get("id") or dest.name)[:60], "label": label[:120], "urls": urls,
                    "size": size, "sha256": sha.lower() if sha else None, "dest": dest,
                    "present": dest.is_file() and (size is None or dest.stat().st_size == size)})
    return out


def summary(paths: Paths, man: Optional[dict], target: Path) -> list[dict]:
    """Para la tienda y el asistente: qué se descargará y cuánto ocupa."""
    return [{"label": d["label"], "size": d["size"], "size_text": human_size(d["size"]) if d["size"] else "",
             "present": d["present"]} for d in declared(paths, man, target)]


def fetch_all(paths: Paths, man: Optional[dict], target: Path, rep: Reporter) -> None:
    from .models import file_sha256
    for d in declared(paths, man, target):
        if d["present"]:
            rep.log(_("{label}: ya estaba descargado.", label=d["label"]))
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
                rep.log(_("✅ {label} descargado.", label=d["label"]))
                last = None
                break
            except KasaiiError as err:
                last = err
                rep.log(f"  {url}: {str(err).splitlines()[0]}")
        if last:
            rep.warn(_("{label} no se pudo descargar ({e}). El servidor funciona igual; puedes reintentarlo "
                       "reinstalándolo desde la Tienda.", label=d["label"], e=str(last).splitlines()[0]))
