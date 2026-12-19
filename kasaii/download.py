"""Descargas reanudables solo con la biblioteca estándar (curl como respaldo)."""
from __future__ import annotations

import os
import re
import ssl
import subprocess
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Optional
from urllib.parse import urlparse

from . import __version__
from .i18n import _
from .util import NO_WINDOW, Cancelled, KasaiiError, Reporter, which

USER_AGENT = f"KASAII/{__version__} (+llama.cpp launcher)"
CHUNK = 1024 * 1024


def _ssl_context() -> ssl.SSLContext:
    try:  # el Python de python.org en macOS no trae certificados del sistema
        import certifi  # type: ignore
        return ssl.create_default_context(cafile=certifi.where())
    except Exception:
        return ssl.create_default_context()


_GH_HOSTS = ("api.github.com", "codeload.github.com", "github.com", "raw.githubusercontent.com")
_gh_token_off = False   # el token de GitHub del entorno no sirve (401/403/404): se sigue sin él


def _uses_gh_token(url: str) -> bool:
    return (not _gh_token_off and bool(os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN"))
            and (urlparse(url).hostname or "") in _GH_HOSTS)


def _drop_gh_token() -> None:
    """Un GITHUB_TOKEN de otra cuenta o con permisos limitados hace que GitHub responda 404 incluso en
    repositorios públicos: se reintenta sin él."""
    global _gh_token_off
    _gh_token_off = True


def _headers(url: str, extra: Optional[dict] = None) -> dict:
    h = {"User-Agent": USER_AGENT}
    host = urlparse(url).hostname or ""
    token = os.environ.get("HF_TOKEN") or os.environ.get("HUGGING_FACE_HUB_TOKEN")
    if token and host.endswith("huggingface.co"):
        h["Authorization"] = f"Bearer {token}"
    gh = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    if gh and not _gh_token_off and host in _GH_HOSTS:
        h["Authorization"] = f"Bearer {gh}"   # repositorios privados del catálogo
    if host == "api.github.com":
        h.setdefault("Accept", "application/vnd.github+json")
    if extra:
        h.update(extra)
    return h


def fetch_json(url: str, timeout: float = 30):
    import json
    req = urllib.request.Request(url, headers=_headers(url, {"Accept": "application/json"}))
    try:
        with urllib.request.urlopen(req, timeout=timeout, context=_ssl_context()) as r:
            return json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        if e.code in (401, 403, 404) and _uses_gh_token(url):
            _drop_gh_token()
            return fetch_json(url, timeout)
        raise KasaiiError(_('HTTP {code} al consultar {url}', code=e.code, url=url))
    except urllib.error.URLError as e:
        raise KasaiiError(_('No se pudo conectar con {hostname}: {reason}', hostname=urlparse(url).hostname, reason=e.reason))


def fetch_bytes(url: str, timeout: float = 30, max_bytes: int = 5 << 20) -> tuple[bytes, str]:
    """Descarga pequeña en memoria (ficha o imagen de la tienda). Devuelve (contenido, content-type)."""
    req = urllib.request.Request(url, headers=_headers(url))
    try:
        with urllib.request.urlopen(req, timeout=timeout, context=_ssl_context()) as r:
            data = r.read(max_bytes + 1)
            if len(data) > max_bytes:
                raise KasaiiError(_("Demasiado grande: {url}", url=url))
            return data, r.headers.get("Content-Type") or ""
    except urllib.error.HTTPError as e:
        if e.code in (401, 403, 404) and _uses_gh_token(url):
            _drop_gh_token()
            return fetch_bytes(url, timeout, max_bytes)
        raise KasaiiError(_('HTTP {code} al consultar {url}', code=e.code, url=url))
    except urllib.error.URLError as e:
        raise KasaiiError(_('No se pudo conectar con {hostname}: {reason}', hostname=urlparse(url).hostname, reason=e.reason))


def _is_ssl_problem(e: BaseException) -> bool:
    reason = getattr(e, "reason", e)
    return isinstance(reason, ssl.SSLError) or "CERTIFICATE_VERIFY_FAILED" in str(e)


def download(url: str, dest: Path, rep: Reporter, label: str = "", expected_size: Optional[int] = None,
             retries: int = 4) -> Path:
    """Descarga url → dest a través de dest.part, reanudando si ya existe una parte."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_name(dest.name + ".part")
    label = label or dest.name
    last: Optional[BaseException] = None
    for attempt in range(1, retries + 1):
        try:
            _download_urllib(url, part, rep, label)
            break
        except Cancelled:
            raise
        except urllib.error.HTTPError as e:
            if e.code in (401, 403, 404) and _uses_gh_token(url):
                _drop_gh_token()
                continue
            if e.code in (401, 403):
                raise KasaiiError(_('Acceso denegado (HTTP {code}). Si es un repositorio privado o con licencia que aceptar, exporta HF_TOKEN=<tu token> y reintenta.', code=e.code))
            if e.code == 404:
                raise KasaiiError(_('No existe (HTTP 404): {url}', url=url))
            last = e
        except Exception as e:  # red cortada, SSL, timeouts...
            if _is_ssl_problem(e) and which("curl"):
                rep.warn(_("Python no puede verificar el certificado TLS; uso curl en su lugar."))
                _download_curl(url, part, rep, label, expected_size)
                break
            last = e
        rep.warn(_('Descarga interrumpida ({last}). Reintento {attempt}/{retries}...', last=last, attempt=attempt, retries=retries))
        time.sleep(min(30, 2 ** attempt))
    else:
        raise KasaiiError(_('No se pudo descargar {url}: {last}', url=url, last=last))
    rep.progress_done()
    os.replace(part, dest)
    return dest


def _download_urllib(url: str, part: Path, rep: Reporter, label: str) -> None:
    done = part.stat().st_size if part.exists() else 0
    extra = {"Range": f"bytes={done}-"} if done else {}
    req = urllib.request.Request(url, headers=_headers(url, extra))
    try:
        r = urllib.request.urlopen(req, timeout=60, context=_ssl_context())
    except urllib.error.HTTPError as e:
        if e.code == 416 and done:  # ya estaba completo
            return
        raise
    with r:
        total: Optional[int] = None
        if r.status == 206:
            m = re.search(r"/(\d+)$", r.headers.get("Content-Range", ""))
            total = int(m.group(1)) if m else None
            mode = "ab"
        else:  # el servidor ignoró el Range: empezar de cero
            done = 0
            mode = "wb"
            cl = r.headers.get("Content-Length")
            total = int(cl) if cl and cl.isdigit() else None
        if done:
            rep.log(_('Reanudando {label} desde {v} GiB', label=label, v=format(done / 2**30, '.2f')))
        last_t = 0.0
        with open(part, mode) as f:
            while True:
                rep.check_cancel()
                chunk = r.read(CHUNK)
                if not chunk:
                    break
                f.write(chunk)
                done += len(chunk)
                now = time.monotonic()
                if now - last_t > 0.25:
                    rep.progress(done, total, label)
                    last_t = now
        if total and done < total:
            raise ConnectionError(f"incompleto: {done}/{total} bytes")
        rep.progress(done, total, label)


def _download_curl(url: str, part: Path, rep: Reporter, label: str, expected: Optional[int]) -> None:
    cmd = ["curl", "-L", "--fail", "-sS", "-C", "-", "-A", USER_AGENT, "-o", str(part), url]
    auth = _headers(url).get("Authorization")
    if auth:
        cmd[1:1] = ["-H", f"Authorization: {auth}"]
    p = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True,
                         creationflags=NO_WINDOW)
    while p.poll() is None:
        if rep.cancel_event.is_set():
            p.terminate()
            p.wait()
            rep.check_cancel()
        size = part.stat().st_size if part.exists() else 0
        rep.progress(size, expected, label)
        time.sleep(0.5)
    if p.returncode != 0:
        err = p.stderr.read() if p.stderr else ""
        raise KasaiiError(_('curl falló ({returncode}): {strip}', returncode=p.returncode, strip=err.strip()))
