"""Instalación del motor llama.cpp: binarios oficiales o compilación desde código."""
from __future__ import annotations

import json
import os
import re
import shutil
import stat
import tarfile
import zipfile
from functools import lru_cache
from pathlib import Path
from typing import Optional

from .i18n import _
from . import download
from .config import EXE, IS_LINUX, IS_MAC, IS_WINDOWS, Paths, cpu_arch, os_name
from .util import MapleError, Reporter, capture, check_run, privileged, which

UPSTREAM = "https://github.com/ggml-org/llama.cpp.git"
DEEPGROVE = "https://github.com/deepgrove-ai/llama.cpp.git"
RELEASES_API = "https://api.github.com/repos/ggml-org/llama.cpp/releases"

BINARIES = ("llama-server", "llama-cli", "llama-bench")


# ----------------------------------------------------------------------------- localizar binarios

def _candidate_dirs(paths: Paths, cfg: dict) -> list[Path]:
    dirs: list[Path] = []
    for v in (os.environ.get("MAPLE_ENGINE_DIR"), cfg.get("engine", {}).get("bin_dir")):
        if v:
            dirs.append(Path(v).expanduser())
    cur = _read_current(paths)
    if cur.get("bin_dir"):
        dirs.append(Path(cur["bin_dir"]))
    dirs += [paths.src / "build" / "bin", paths.src / "build" / "bin" / "Release"]
    return dirs


def find_binary(paths: Paths, cfg: dict, name: str = "llama-server") -> Optional[Path]:
    for d in _candidate_dirs(paths, cfg):
        p = d / f"{name}{EXE}"
        if p.is_file() and os.access(p, os.X_OK):
            return p
    return None


def env_for_mcp(paths: Paths, cfg: dict) -> dict:
    """KASAII_LLAMA_SERVER: ruta absoluta del llama-server del motor de KASAII, para los servidores MCP que lo
    necesiten (embeddings, reranking…). Cambia al actualizar el motor: los servidores deben leerla en cada arranque."""
    import sys
    env = {"KASAII_PYTHON": sys.executable}   # Python con el que los servidores crean su .venv
    srv = find_binary(paths, cfg)
    if srv:
        env["KASAII_LLAMA_SERVER"] = str(srv)
    return env


def _read_current(paths: Paths) -> dict:
    try:
        return json.loads((paths.engine / "current.json").read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}


# ----------------------------------------------------------------------------- número de compilación

@lru_cache(maxsize=8)
def _build_from_binary(binary: str, mtime: float) -> Optional[int]:
    """«version: 13335 (372ff2a6)» de llama-server --version. Una compilación desde un clon superficial
    (git --depth 1) dice «version: 1»: en ese caso no sirve y se usa build.txt."""
    rc, out = capture([binary, "--version"], timeout=60)
    m = re.search(r"version:\s*(\d+)", out or "")
    n = int(m.group(1)) if m else 0
    return n if n >= 100 else None


def _build_file(paths: Paths) -> Path:
    return paths.engine / "build.txt"


def build_number(paths: Paths, cfg: dict) -> Optional[int]:
    """Número de compilación de llama.cpp (el de las etiquetas bNNNN) o None si no se sabe.
    Sirve para «min_engine» de los modelos: Q2_0 necesita b11556 o posterior."""
    srv = find_binary(paths, cfg, "llama-server")
    if not srv:
        return None
    cur = _read_current(paths)
    if cur.get("bin_dir") and Path(cur["bin_dir"]) == srv.parent:
        m = re.fullmatch(r"b(\d+)", str(cur.get("tag") or ""))
        if m:
            return int(m.group(1))
    try:
        n = _build_from_binary(str(srv), srv.stat().st_mtime)
    except OSError:
        n = None
    if n:
        return n
    if paths.src in srv.parents:
        try:
            return int(_build_file(paths).read_text().strip())
        except (OSError, ValueError):
            return None
    return None


def _source_build(src: Path, ref: str, commit: str) -> Optional[int]:
    """Número bNNNN de un commit de llama.cpp oficial, con las etiquetas del repositorio."""
    m = re.fullmatch(r"b(\d+)", ref or "")
    if m:
        return int(m.group(1))
    rc, out = capture(["git", "-C", src, "ls-remote", "--tags", "origin", "refs/tags/b*"], timeout=120)
    if rc != 0:
        return None
    tags = []
    for line in out.splitlines():
        parts = line.split()
        if len(parts) == 2:
            mm = re.fullmatch(r"refs/tags/b(\d+)(\^\{\})?", parts[1])
            if mm:
                if parts[0] == commit:
                    return int(mm.group(1))
                tags.append(int(mm.group(1)))
    # HEAD de la rama principal: es igual o más nuevo que todas las etiquetas que ya existían
    if ref in ("HEAD", "master", "main") and tags:
        return max(tags)
    return None


def engine_info(paths: Paths, cfg: dict) -> dict:
    srv = find_binary(paths, cfg, "llama-server")
    info: dict = {"installed": srv is not None, "server": srv, "cli": find_binary(paths, cfg, "llama-cli")}
    if not srv:
        return info
    info["build"] = build_number(paths, cfg)
    cur = _read_current(paths)
    if cur.get("bin_dir") and Path(cur["bin_dir"]) == srv.parent:
        info.update(method="prebuilt", version=cur.get("tag", "?"))
    elif paths.src in srv.parents:
        commit = paths.engine_commit.read_text().strip() if paths.engine_commit.exists() else "?"
        info.update(method="source", version=commit[:12])
    else:
        info.update(method="externo", version=str(srv.parent))
    return info


def default_method() -> str:
    # En Linux compilar da binarios -march=native (más rápidos) y es lo ya probado.
    # En Windows/macOS compilar exige Visual Studio / Xcode: mejor los binarios oficiales.
    return "source" if IS_LINUX else "prebuilt"


def resolve_method(cfg: dict, method: Optional[str] = None) -> str:
    m = (method or cfg.get("engine", {}).get("method") or "auto").lower()
    if m == "auto":
        m = default_method()
    if m not in ("prebuilt", "source"):
        raise MapleError(_('Método de motor desconocido: {m} (usa auto, prebuilt o source)', m=m))
    return m


def install_engine(paths: Paths, cfg: dict, rep: Reporter, method: Optional[str] = None, gui: bool = False) -> Path:
    m = resolve_method(cfg, method)
    paths.base.mkdir(parents=True, exist_ok=True)
    if m == "prebuilt":
        return install_prebuilt(paths, cfg, rep)
    return install_source(paths, cfg, rep, gui=gui)


# ----------------------------------------------------------------------------- binarios oficiales

def _asset_regex() -> re.Pattern:
    arch = cpu_arch()
    if arch is None:
        raise MapleError(_("Arquitectura de CPU no soportada por los binarios oficiales; usa method=source."))
    if IS_WINDOWS:
        rx = rf"-bin-win-cpu-{arch}\.zip$"
    elif IS_MAC:
        rx = rf"-bin-macos-{arch}\.(tar\.gz|zip)$"
    elif IS_LINUX:
        rx = rf"-bin-ubuntu-{arch}\.(tar\.gz|zip)$"
    else:
        raise MapleError(_('Sistema no soportado: {os_name}', os_name=os_name()))
    return re.compile(rx)


def install_prebuilt(paths: Paths, cfg: dict, rep: Reporter) -> Path:
    tag = cfg.get("engine", {}).get("release_tag") or os.environ.get("LLAMA_TAG")
    rep.step(_("Buscando binarios oficiales de llama.cpp") + (f" ({tag})" if tag else " " + _("(última versión)")))
    rel = download.fetch_json(f"{RELEASES_API}/tags/{tag}" if tag else f"{RELEASES_API}/latest")
    tag = rel.get("tag_name", tag or "?")
    rx = _asset_regex()
    assets = [a for a in rel.get("assets", []) if rx.search(a["name"]) and not a["name"].startswith("cudart")]
    if not assets:
        raise MapleError(_('La versión {tag} no tiene binarios para {os_name}-{cpu_arch}.', tag=tag, os_name=os_name(), cpu_arch=cpu_arch()))
    asset = assets[0]
    rep.log(_('Versión: {tag}   Paquete: {name} ({v} MiB)', tag=tag, name=asset['name'], v=format(asset.get('size', 0) / 2**20, '.0f')))

    archive = paths.downloads / asset["name"]
    download.download(asset["browser_download_url"], archive, rep, label=asset["name"],
                      expected_size=asset.get("size"))

    dest = paths.engine / tag
    tmp = paths.engine / f".{tag}.tmp"
    shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir(parents=True)
    rep.step(_("Descomprimiendo"))
    _extract(archive, tmp)

    found = next((p for p in tmp.rglob(f"llama-server{EXE}") if p.is_file()), None)
    if not found:
        shutil.rmtree(tmp, ignore_errors=True)
        raise MapleError(_("El paquete descargado no contiene llama-server."))
    rel_bin = found.parent.relative_to(tmp)
    shutil.rmtree(dest, ignore_errors=True)
    tmp.rename(dest)
    bin_dir = dest / rel_bin

    if not IS_WINDOWS:
        for f in bin_dir.iterdir():
            if f.is_file() and (f.name.startswith("llama-") or f.suffix in ("", ".so", ".dylib")):
                f.chmod(f.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    if IS_MAC and which("xattr"):
        capture(["xattr", "-dr", "com.apple.quarantine", str(dest)])

    srv = bin_dir / f"llama-server{EXE}"
    rc, out = capture([srv, "--version"], timeout=60)
    if rc != 0:
        hint = ("\n" + _("En Windows puede faltar el 'Microsoft Visual C++ Redistributable' (x64).") if IS_WINDOWS else "")
        raise MapleError(_('llama-server no arranca:\n{v}{hint}', v=out.strip()[-800:], hint=hint))
    rep.log(out.strip().splitlines()[-1] if out.strip() else "")

    (paths.engine / "current.json").write_text(
        json.dumps({"tag": tag, "bin_dir": str(bin_dir), "asset": asset["name"]}, indent=2), encoding="utf-8")
    paths.engine_commit.write_text(f"{tag}\n", encoding="utf-8")
    # limpiar versiones anteriores y el paquete descargado
    for old in paths.engine.iterdir():
        if old.is_dir() and old != dest:
            shutil.rmtree(old, ignore_errors=True)
    archive.unlink(missing_ok=True)
    rep.log(_('✅ Motor listo en {bin_dir}', bin_dir=bin_dir))
    return srv


def _extract(archive: Path, dest: Path) -> None:
    root = dest.resolve()
    if archive.name.endswith(".zip"):
        with zipfile.ZipFile(archive) as z:
            for n in z.namelist():
                if not (root / n).resolve().is_relative_to(root):
                    raise MapleError(_('Ruta peligrosa en el zip: {n}', n=n))
            z.extractall(dest)
    else:
        with tarfile.open(archive, "r:*") as t:
            if hasattr(tarfile, "data_filter"):
                t.extractall(dest, filter="data")
            else:
                for m in t.getmembers():
                    if not (root / m.name).resolve().is_relative_to(root) or m.isdev():
                        raise MapleError(_('Ruta peligrosa en el tar: {name}', name=m.name))
                t.extractall(dest)


# ----------------------------------------------------------------------------- compilación

def _build_deps_missing() -> list[str]:
    need = ["git", "cmake"]
    missing = [c for c in need if not which(c)]
    if not IS_WINDOWS and not (which("c++") or which("g++") or which("clang++")):
        missing.append("compilador C++")
    return missing


def ensure_build_deps(rep: Reporter, gui: bool) -> None:
    missing = _build_deps_missing()
    if not missing:
        return
    if IS_LINUX and which("apt-get"):
        rep.step(_('Instalando dependencias de compilación con apt ({join})', join=', '.join(missing)))
        pkgs = "git cmake make build-essential ca-certificates"
        cmd = privileged(["sh", "-c", f"apt-get update && DEBIAN_FRONTEND=noninteractive apt-get install -y {pkgs}"], gui)
        check_run(cmd, rep)
    elif IS_LINUX:
        for mgr, line in (("dnf", "dnf install -y git cmake gcc-c++ make"),
                          ("pacman", "pacman -S --needed --noconfirm git cmake base-devel"),
                          ("zypper", "zypper install -y git cmake gcc-c++ make")):
            if which(mgr):
                rep.step(_('Instalando dependencias con {mgr}', mgr=mgr))
                check_run(privileged(["sh", "-c", line], gui), rep)
                break
    missing = _build_deps_missing()
    if missing:
        if IS_MAC:
            hint = _("Instala las Command Line Tools (xcode-select --install) y cmake (brew install cmake).")
        elif IS_WINDOWS:
            hint = _("Instala Git, CMake y Visual Studio Build Tools (C++), o usa el método 'prebuilt'.")
        else:
            hint = _("Instala git, cmake y un compilador C++ (gcc/g++).")
        raise MapleError(_('Faltan herramientas para compilar: {join}.\n{hint}', join=', '.join(missing), hint=hint))


def install_source(paths: Paths, cfg: dict, rep: Reporter, gui: bool = False) -> Path:
    ecfg = cfg.get("engine", {})
    src_kind = (os.environ.get("ENGINE") or ecfg.get("source_repo") or "upstream").lower()
    repo = os.environ.get("LLAMA_REPO") or ecfg.get("repo_url") or (DEEPGROVE if src_kind == "deepgrove" else UPSTREAM)
    ref = os.environ.get("LLAMA_REF") or ecfg.get("ref") or "HEAD"
    jobs = os.environ.get("JOBS") or str(os.cpu_count() or 2)

    ensure_build_deps(rep, gui)
    src = paths.src
    if (src / ".git").is_dir():
        rc, cur = capture(["git", "-C", src, "remote", "get-url", "origin"])
        if cur.strip() != repo:
            raise MapleError(_('{src} ya existe con otro origen ({strip}).\nBórralo o usa otro IA_DIR para cambiar a {repo}.', src=src, strip=cur.strip(), repo=repo))
        rep.step(_('Actualizando el código en {src}', src=src))
    else:
        rep.step(_('Descargando {repo}', repo=repo))
        check_run(["git", "init", "-q", src], rep)
        check_run(["git", "-C", src, "remote", "add", "origin", repo], rep)
    check_run(["git", "-C", src, "fetch", "--depth", "1", "origin", ref], rep)
    check_run(["git", "-C", src, "checkout", "-q", "-f", "--detach", "FETCH_HEAD"], rep)
    commit = capture(["git", "-C", src, "rev-parse", "HEAD"])[1].strip()
    rep.log(_('Commit: {commit}', commit=commit))

    arch_file = src / "src" / "llama-arch.cpp"
    if "maple" not in arch_file.read_text(encoding="utf-8", errors="replace").lower():
        msg = ("Este código de llama.cpp no incluye la arquitectura 'maple'. Usa una versión más "
               "reciente o el fork de DeepGrove (source_repo=deepgrove).")
        if os.environ.get("MAPLE_SKIP_ARCH_CHECK"):
            rep.warn(msg)
        else:
            raise MapleError(msg + "\n(Para otros modelos puedes saltar esta comprobación con MAPLE_SKIP_ARCH_CHECK=1)")

    opts = ["-DCMAKE_BUILD_TYPE=Release", "-DGGML_NATIVE=ON", "-DLLAMA_OPENSSL=OFF",
            "-DLLAMA_BUILD_TESTS=OFF", "-DLLAMA_BUILD_EXAMPLES=OFF"]
    if repo != UPSTREAM:
        opts.append("-DLLAMA_CURL=OFF")  # versiones antiguas/fork usan libcurl
    rep.step(_("Configurando (Release, optimizado para esta CPU)"))
    check_run(["cmake", "-S", src, "-B", src / "build", *opts], rep)
    rep.step(_('Compilando con {jobs} procesos (puede tardar 5-15 min)', jobs=jobs))
    check_run(["cmake", "--build", src / "build", "--config", "Release", "-j", jobs], rep)

    paths.engine_commit.write_text(commit + "\n", encoding="utf-8")
    (paths.engine / "current.json").unlink(missing_ok=True)  # que gane la compilación
    build = _source_build(src, ref, commit) if repo == UPSTREAM else None
    paths.engine.mkdir(parents=True, exist_ok=True)
    if build:
        _build_file(paths).write_text(f"{build}\n", encoding="utf-8")
        rep.log(_('Versión de llama.cpp: b{n}', n=build))
    else:
        _build_file(paths).unlink(missing_ok=True)
    srv = find_binary(paths, {"engine": {}}, "llama-server")
    if not srv:
        raise MapleError(_("La compilación terminó pero no aparece llama-server."))
    for b in BINARIES:
        if not find_binary(paths, {"engine": {}}, b):
            rep.warn(_('No se ha generado {b}', b=b))
    rep.log(_('✅ Motor compilado: {parent}  (commit {v})', parent=srv.parent, v=commit[:12]))
    return srv
