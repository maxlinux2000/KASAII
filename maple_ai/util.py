"""Utilidades comunes: informes de progreso, subprocesos y procesos por PID."""
from __future__ import annotations

import os
import shutil
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Optional, Sequence

from .i18n import _
from .config import IS_LINUX, IS_MAC, IS_WINDOWS

# En Windows, que los subprocesos lanzados desde la GUI no abran ventanas de consola
NO_WINDOW = 0x08000000 if IS_WINDOWS else 0


class MapleError(Exception):
    """Error esperado que se muestra al usuario sin traza."""


class Cancelled(MapleError):
    pass


class Reporter:
    """Canal de salida para las operaciones largas. La CLI y la GUI lo especializan."""

    def __init__(self) -> None:
        self.cancel_event = threading.Event()

    def log(self, msg: str = "") -> None:
        print(msg, flush=True)

    def warn(self, msg: str) -> None:
        self.log(f"⚠️  {msg}")

    def step(self, msg: str) -> None:
        self.log(f"==> {msg}")

    def progress(self, done: int, total: Optional[int], label: str = "") -> None:
        pass

    def progress_done(self) -> None:
        pass

    def steps(self, done: int, total: int, label: str = "") -> None:
        """Avance por pasos («3 de 5»), p. ej. al arrancar KASAII."""
        pass

    def confirm(self, question: str, default: bool = False) -> bool:
        return default

    def check_cancel(self) -> None:
        if self.cancel_event.is_set():
            raise Cancelled(_("Cancelado por el usuario."))


def ram_total_bytes() -> Optional[int]:
    """Memoria RAM total del equipo (None si no se puede saber)."""
    try:
        if IS_LINUX:
            with open("/proc/meminfo", encoding="ascii") as f:
                for line in f:
                    if line.startswith("MemTotal:"):
                        return int(line.split()[1]) * 1024
        elif IS_MAC:
            rc, out = capture(["sysctl", "-n", "hw.memsize"], timeout=10)
            return int(out.strip()) if rc == 0 else None
        elif IS_WINDOWS:
            import ctypes

            class MS(ctypes.Structure):
                _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                            ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                            ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                            ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                            ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]
            ms = MS()
            ms.dwLength = ctypes.sizeof(MS)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(ms)):
                return int(ms.ullTotalPhys)
    except (OSError, ValueError, AttributeError):
        pass
    return None


def human_size(n: Optional[float]) -> str:
    if n is None:
        return "?"
    for unit in ("B", "KiB", "MiB", "GiB", "TiB"):
        if abs(n) < 1024 or unit == "TiB":
            return f"{n:.1f} {unit}" if unit != "B" else f"{int(n)} B"
        n /= 1024
    return f"{n:.1f} TiB"


def run(cmd: Sequence, rep: Reporter, cwd: Optional[Path] = None, env: Optional[dict] = None,
        quiet: bool = False) -> int:
    """Ejecuta un comando enviando su salida, línea a línea, al Reporter."""
    cmd = [str(c) for c in cmd]
    if not quiet:
        rep.log("$ " + " ".join(cmd))
    try:
        p = subprocess.Popen(cmd, cwd=cwd, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                             stdin=subprocess.DEVNULL, text=True, errors="replace", bufsize=1,
                             creationflags=NO_WINDOW)
    except FileNotFoundError:
        raise MapleError(_("No se encuentra el programa '{v}'.", v=cmd[0]))
    assert p.stdout is not None
    try:
        for line in p.stdout:
            if not quiet:
                rep.log(line.rstrip("\r\n"))
            if rep.cancel_event.is_set():
                p.terminate()
                break
    finally:
        rc = p.wait()
    rep.check_cancel()
    return rc


def check_run(cmd: Sequence, rep: Reporter, **kw) -> None:
    rc = run(cmd, rep, **kw)
    if rc != 0:
        raise MapleError(_("Falló '{name}' (código {rc}). Revisa el registro.", name=Path(str(cmd[0])).name, rc=rc))


def capture(cmd: Sequence, timeout: float = 30) -> tuple[int, str]:
    try:
        p = subprocess.run([str(c) for c in cmd], capture_output=True, text=True, errors="replace",
                           timeout=timeout, creationflags=NO_WINDOW, stdin=subprocess.DEVNULL)
        return p.returncode, (p.stdout or "") + (p.stderr or "")
    except (FileNotFoundError, subprocess.TimeoutExpired) as e:
        return 127, str(e)


def which(name: str) -> Optional[str]:
    return shutil.which(name)


# ----------------------------------------------------------------------------- privilegios (Linux)

def is_root() -> bool:
    return hasattr(os, "geteuid") and os.geteuid() == 0


def privileged(cmd: Sequence[str], gui: bool) -> list[str]:
    """Antepone sudo/pkexec según el contexto. Lanza MapleError si no es posible."""
    if is_root():
        return list(cmd)
    if gui and which("pkexec"):
        return ["pkexec", *cmd]
    if which("sudo") and sys.stdin and sys.stdin.isatty():
        return ["sudo", *cmd]
    raise MapleError("Hacen falta permisos de administrador y no hay pkexec ni terminal para sudo.\n"
                     "Ejecuta en una terminal:  sudo " + " ".join(cmd))


# ----------------------------------------------------------------------------- procesos

def pid_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    if IS_WINDOWS:
        import ctypes
        k32 = ctypes.windll.kernel32  # type: ignore[attr-defined]
        h = k32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
        if not h:
            return False
        code = ctypes.c_ulong()
        ok = k32.GetExitCodeProcess(h, ctypes.byref(code))
        k32.CloseHandle(h)
        return bool(ok) and code.value == 259  # STILL_ACTIVE
    try:  # si es hijo nuestro (p. ej. llama-server lanzado por la WebUI), recogerlo para que no quede zombi
        if os.waitpid(pid, os.WNOHANG)[0] == pid:
            return False
    except (ChildProcessError, OSError):
        pass
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def process_cmdline(pid: int) -> str:
    """Nombre/línea de órdenes del proceso (para no matar un PID reutilizado)."""
    if IS_LINUX:
        try:
            return Path(f"/proc/{pid}/cmdline").read_bytes().replace(b"\0", b" ").decode(errors="replace")
        except OSError:
            return ""
    if IS_MAC:
        return capture(["ps", "-p", str(pid), "-o", "command="])[1]
    if IS_WINDOWS:
        return capture(["tasklist", "/FI", f"PID eq {pid}", "/FO", "CSV", "/NH"])[1]
    return ""


def kill_pid(pid: int, timeout: float = 15, tree: bool = False) -> None:
    """Termina un proceso (con tree=True, también sus hijos: grupo de procesos / taskkill /T)."""
    if not pid_alive(pid):
        return
    if IS_WINDOWS:
        capture(["taskkill", "/PID", str(pid), "/T", "/F"])
        return
    group = False
    if tree:
        try:
            group = os.getpgid(pid) == pid   # lo lanzamos con start_new_session: es jefe de su grupo
        except OSError:
            group = False

    def send(sig):
        try:
            os.killpg(pid, sig) if group else os.kill(pid, sig)
        except (ProcessLookupError, PermissionError):
            pass
    send(signal.SIGTERM)
    t0 = time.time()
    while time.time() - t0 < timeout:
        if not pid_alive(pid):
            return
        time.sleep(0.2)
    send(signal.SIGKILL)


def open_path(path: Path | str) -> None:
    """Abre una carpeta/fichero con la aplicación del sistema."""
    p = str(path)
    if IS_WINDOWS:
        os.startfile(p)  # type: ignore[attr-defined]
    elif IS_MAC:
        subprocess.Popen(["open", p])
    else:
        subprocess.Popen(["xdg-open", p], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
