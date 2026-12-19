"""Arranque/parada de llama-server y estado del servicio."""
from __future__ import annotations

import dataclasses
import json
import os
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from functools import lru_cache
from pathlib import Path
from typing import Optional

from .i18n import _
from . import engine, models, service
from .config import IS_WINDOWS, Paths, Settings, settings
from .util import KasaiiError, Reporter, capture, kill_pid, pid_alive, port_owner, process_cmdline, process_cmdline_full


@lru_cache(maxsize=8)
def _help_text(binary: str, mtime: float) -> str:
    return capture([binary, "--help"], timeout=60)[1]


def _has_flag(binary: Path, flag: str) -> bool:
    try:
        txt = _help_text(str(binary), binary.stat().st_mtime)
    except OSError:
        return False
    return flag in txt


def _sampling_args(s: Settings) -> list[str]:
    a = ["--temp", str(s.temp), "--top-p", str(s.top_p)]
    if s.top_k is not None:
        a += ["--top-k", str(s.top_k)]
    if s.min_p is not None:
        a += ["--min-p", str(s.min_p)]
    return a


def effective_device(s: Settings, ref: models.ModelRef) -> str:
    dev = s.effective_device()
    # Metal (macOS) no acelera TQ1_0: con "auto" esas variantes van mejor en CPU
    if s.device == "auto" and dev == "gpu" and "tq1_0" in ref.path.name.lower():
        return "cpu"
    return dev


def _device_args(binary: Path, s: Settings, ref: models.ModelRef) -> list[str]:
    if effective_device(s, ref) == "gpu":
        a = ["-ngl", str(s.ngl)]
        if s.n_cpu_moe is not None and _has_flag(binary, "--n-cpu-moe"):
            a += ["--n-cpu-moe", str(s.n_cpu_moe)]
        return a
    a = ["-ngl", "0"]
    if _has_flag(binary, "--device"):
        a = ["-dev", "none"] + a
    return a


def resolve(paths: Paths, cfg: dict, ref: Optional[models.ModelRef] = None) -> tuple[Path, models.ModelRef, Settings]:
    s = settings(cfg)
    binary = engine.find_binary(paths, cfg, "llama-server")
    if not binary:
        raise KasaiiError(_("No encuentro llama-server: instala el motor primero."))
    ref = ref or models.active_ref(cfg, paths, s)
    if not ref.path.is_file():
        raise KasaiiError(_('No encuentro el modelo {path}: descárgalo primero.', path=ref.path))
    return binary, ref, models.apply_model_settings(s, cfg, ref)


def build_args(binary: Path, ref: models.ModelRef, s: Settings, extra: Optional[list[str]] = None) -> list[str]:
    alias = s.alias_override or ref.alias
    a = ["-m", str(ref.path), "-t", str(s.threads), "-c", str(s.ctx),
         "--host", s.host, "--port", str(s.port), "--alias", alias,
         "-np", str(s.np), "-n", str(s.maxtok), *_sampling_args(s)]
    if s.jinja and _has_flag(binary, "--jinja"):
        a.append("--jinja")
    if s.cache_reuse is not None and _has_flag(binary, "--cache-reuse"):
        a += ["--cache-reuse", str(s.cache_reuse)]
    if _has_flag(binary, "--metrics"):
        a.append("--metrics")   # la sesión de KASAII mide la actividad para dormir el motor sin uso
    if s.reasoning_format and _has_flag(binary, "--reasoning-format"):
        a += ["--reasoning-format", s.reasoning_format]
    if s.chat_template_kwargs and _has_flag(binary, "--chat-template-kwargs"):
        a += ["--chat-template-kwargs", json.dumps(s.chat_template_kwargs, ensure_ascii=False)]
    a += [x for x in s.extra_args if not x.startswith("-") or _has_flag(binary, x)] if s.extra_args else []
    a += _device_args(binary, s, ref)
    return a + list(extra or [])


def build_cli_args(binary: Path, ref: models.ModelRef, s: Settings, extra: Optional[list[str]] = None) -> list[str]:
    a = ["-m", str(ref.path), "-t", str(s.threads), "-c", str(s.ctx), "-n", str(s.maxtok), *_sampling_args(s)]
    if _has_flag(binary, "--jinja"):
        a.append("--jinja")
    if _has_flag(binary, "-cnv"):
        a.append("-cnv")
    a += _device_args(binary, s, ref)
    return a + list(extra or [])


# ----------------------------------------------------------------------------- estado

def port_in_use(host: str, port: int) -> bool:
    try:
        with socket.create_connection((host if host not in ("0.0.0.0", "::") else "127.0.0.1", port), timeout=0.5):
            return True
    except OSError:
        return False


def health(s: Settings, timeout: float = 1.5) -> Optional[str]:
    """'ok', 'loading' (modelo cargando) o None (no responde)."""
    host = "127.0.0.1" if s.host in ("0.0.0.0", "::") else s.host
    try:
        with urllib.request.urlopen(f"http://{host}:{s.port}/health", timeout=timeout) as r:
            return "ok" if r.status == 200 else "loading"
    except urllib.error.HTTPError as e:
        return "loading" if e.code == 503 else "error"
    except Exception:
        return None


def read_pid(paths: Paths, pidfile: Optional[Path] = None) -> Optional[int]:
    try:
        pid = int((pidfile or paths.pidfile).read_text().strip())
    except (OSError, ValueError):
        return None
    if pid_alive(pid) and "llama-server" in process_cmdline(pid):
        return pid
    return None


def status(paths: Paths, cfg: dict) -> dict:
    s = settings(cfg)
    h = health(s)
    pid = read_pid(paths)
    return {
        "health": h, "pid": pid, "running": h is not None or pid is not None,
        "port_busy": h is None and port_in_use(s.host, s.port),
        "api_url": s.api_url, "web_url": s.web_url,
        "legacy_service": service.legacy_service_present(),
    }


# ----------------------------------------------------------------------------- arranque/parada

def _is_ours(paths: Paths, cmd: str) -> bool:
    """¿Es un llama-server lanzado por KASAII? (su ejecutable o su modelo están dentro de IA_DIR)."""
    low = cmd.lower()
    if "llama-server" not in low:
        return False
    base = str(paths.base).lower()
    return base + os.sep in low or base + "/" in low


def _check_free(paths: Paths, s: Settings, rep: Reporter) -> None:
    """El puerto del motor tiene que estar libre. Si lo ocupa un motor de KASAII que quedó suelto (versión anterior,
    actualización, PID perdido), se cierra; si es otro programa, se dice cuál."""
    if health(s) is None and not port_in_use(s.host, s.port):
        return
    pid = port_owner(s.port)
    cmd = process_cmdline_full(pid) if pid else ""
    if pid and _is_ours(paths, cmd):
        rep.log(_("En el puerto {port} quedaba un motor de KASAII suelto (PID {pid}): se cierra.", port=s.port, pid=pid))
        kill_pid(pid)
        for _i in range(40):
            if not port_in_use(s.host, s.port):
                return
            time.sleep(0.25)
    if pid:
        names = [os.path.basename(t.strip('"')) for t in cmd.split()[:3]]
        exe = next((n for n in names if "llama-server" in n.lower()), names[0] if names else "?")
        raise KasaiiError(_("El puerto {port} del motor lo usa otro programa: {exe} (PID {pid}). Ciérralo o cambia "
                            "el puerto del motor en ⚙️ Configuración.", port=s.port, exe=exe, pid=pid))
    if health(s) is not None:
        raise KasaiiError(_('Ya hay un servidor respondiendo en {web_url}.', web_url=s.web_url))
    raise KasaiiError(_('El puerto {port} ya está en uso por otro programa. Cambia el puerto en Ajustes.', port=s.port))


def start(paths: Paths, cfg: dict, rep: Reporter, extra: Optional[list[str]] = None, wait: float = 3.0,
          ref: Optional[models.ModelRef] = None, port: Optional[int] = None, pidfile: Optional[Path] = None,
          log_path: Optional[Path] = None) -> None:
    """Arranca llama-server en segundo plano (PID en run/server.pid, registro en logs/server.log).
    Con ref/port/pidfile/log_path arranca un segundo motor (el revisor de los debates)."""
    binary, ref, s = resolve(paths, cfg, ref)
    models.check_engine(ref, paths, cfg, rep)
    if port:
        s = dataclasses.replace(s, port=port, alias_override=None)
    _check_free(paths, s, rep)
    paths.ensure()
    args = build_args(binary, ref, s, extra)
    rep.log(f"$ {binary.name} " + " ".join(args))
    log_path = log_path or paths.server_log
    pidfile = pidfile or paths.pidfile
    rotate_log(log_path)
    log = open(log_path, "ab")
    kw: dict = {}
    if IS_WINDOWS:
        kw["creationflags"] = 0x08000000 | 0x00000200  # CREATE_NO_WINDOW | CREATE_NEW_PROCESS_GROUP
    else:
        kw["start_new_session"] = True
    p = subprocess.Popen([str(binary), *args], stdout=log, stderr=subprocess.STDOUT,
                         stdin=subprocess.DEVNULL, cwd=str(paths.base), close_fds=True, **kw)
    log.close()
    pidfile.write_text(str(p.pid))
    time.sleep(wait)
    if p.poll() is not None:
        raise KasaiiError(_("llama-server se cerró al arrancar. Últimas líneas del registro:") + "\n" + tail_log(paths, log=log_path))
    rep.log(_('✅ Servidor en {api_url}  (modelo: {v})', api_url=s.api_url, v=s.alias_override or ref.alias))
    rep.log(_('   Registro: {server_log}', server_log=paths.server_log))


def stop(paths: Paths, cfg: dict, rep: Reporter, pidfile: Optional[Path] = None) -> bool:
    stopped = False
    pid = read_pid(paths, pidfile)
    if pid:
        rep.log(_('Deteniendo llama-server (PID {pid})', pid=pid))
        kill_pid(pid)
        stopped = True
    (pidfile or paths.pidfile).unlink(missing_ok=True)
    return stopped


def run_foreground(paths: Paths, cfg: dict, extra: Optional[list[str]] = None, log: Optional[Path] = None) -> int:
    """Modo servicio: el proceso vive mientras vive llama-server."""
    binary, ref, s = resolve(paths, cfg)
    paths.ensure()
    args = build_args(binary, ref, s, extra)
    banner = (f"Servidor en {s.api_url}  (modelo: {s.alias_override or ref.alias})\n"
              f"$ {binary} " + " ".join(args) + "\n")
    if log:
        rotate_log(log)
        with open(log, "a", encoding="utf-8") as f:
            f.write(banner)
    else:
        print(banner, end="", flush=True)
    if not IS_WINDOWS:
        if log:
            fd = os.open(str(log), os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o644)
            os.dup2(fd, 1)
            os.dup2(fd, 2)
        paths.pidfile.write_text(str(os.getpid()))  # exec conserva el PID
        os.execv(str(binary), [str(binary), *args])
    out = open(log, "ab") if log else None
    p = subprocess.Popen([str(binary), *args], stdout=out or sys.stdout, stderr=subprocess.STDOUT,
                         stdin=subprocess.DEVNULL, creationflags=0x08000000 if out else 0)
    paths.pidfile.write_text(str(p.pid))
    try:
        return p.wait()
    except KeyboardInterrupt:
        kill_pid(p.pid)
        return 130
    finally:
        paths.pidfile.unlink(missing_ok=True)


def run_chat(paths: Paths, cfg: dict, extra: Optional[list[str]] = None) -> int:
    s = settings(cfg)
    binary = engine.find_binary(paths, cfg, "llama-cli")
    if not binary:
        raise KasaiiError(_("No encuentro llama-cli: instala el motor primero."))
    ref = models.active_ref(cfg, paths, s)
    if not ref.path.is_file():
        raise KasaiiError(_('No encuentro el modelo {path}: descárgalo primero.', path=ref.path))
    print(f"==> {ref.label} (modo interactivo). Para salir: Ctrl+C.\n" + "-" * 66, flush=True)
    args = build_cli_args(binary, ref, s, extra)
    if not IS_WINDOWS:
        os.execv(str(binary), [str(binary), *args])
    return subprocess.call([str(binary), *args])


def rotate_log(path: Path, max_bytes: int = 20 * 2**20) -> None:
    try:
        if path.stat().st_size > max_bytes:
            os.replace(path, path.with_suffix(".log.old"))
    except OSError:
        pass


def tail_log(paths: Paths, n: int = 25, log: Optional[Path] = None) -> str:
    try:
        lines = (log or paths.server_log).read_text(encoding="utf-8", errors="replace").splitlines()
        return "\n".join(lines[-n:])
    except OSError:
        return _("(sin registro)")
