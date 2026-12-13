"""Versiones: comparar, leer la de un paquete instalado y consultar el repositorio de KASAII."""
from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Optional

from . import __version__


def parse(v: Optional[str]) -> tuple:
    """'v2.5.0' / '2.5' / '2.5.0-beta1' → (2, 5, 0). Lo que no sea número cuenta como 0."""
    if not v:
        return (0,)
    nums = re.findall(r"\d+", str(v).split("-")[0].split("+")[0])
    return tuple(int(n) for n in nums[:4]) or (0,)


def newer(a: Optional[str], b: Optional[str]) -> bool:
    """¿a es más nueva que b?"""
    return parse(a) > parse(b)


def current() -> str:
    return __version__


def of_package(pkg_dir: Path) -> Optional[str]:
    """Versión de un maple_ai/ en disco (leída de su __init__.py, sin importarlo)."""
    try:
        m = re.search(r'__version__\s*=\s*["\']([^"\']+)', (pkg_dir / "__init__.py").read_text(encoding="utf-8"))
        return m.group(1) if m else None
    except OSError:
        return None


def github_repo(cfg: dict) -> Optional[str]:
    """«usuario/repositorio» de KASAII, desde KASAII_REPO o el ajuste kasaii.github_repo."""
    raw = (os.environ.get("KASAII_REPO") or (cfg.get("kasaii") or {}).get("github_repo") or "").strip()
    raw = re.sub(r"^https?://github\.com/", "", raw).strip("/").removesuffix(".git")
    return raw if re.fullmatch(r"[\w.-]+/[\w.-]+", raw) else None


def parse_github(url: str) -> Optional[tuple[str, str]]:
    m = re.match(r"^(?:https?://github\.com/)?([\w.-]+)/([\w.-]+?)(?:\.git)?/?$", (url or "").strip())
    return (m.group(1), m.group(2)) if m else None
