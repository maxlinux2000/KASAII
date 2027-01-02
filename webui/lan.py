"""Ofrecer el modelo en uso a otros equipos de la red de casa (KASAII 2.8.0).

Solo escucha en la IP de la tarjeta de red elegida, en el mismo puerto que la WebUI, y solo responde a la API de
llama.cpp compatible con OpenAI (/v1/…), con una clave (Authorization: Bearer). La WebUI, los servidores MCP y el
motor siguen en 127.0.0.1: KASAII reenvía las peticiones al motor, lo despierta si está dormido y lo mantiene
encendido mientras el acceso esté activado.

Estado en IA/webui/lan.json (solo lo lee el usuario): {"enabled": bool, "iface": "wlan0", "key": "…"}.
"""
from __future__ import annotations

import hmac
import http.client
import json
import os
import platform
import re
import secrets
import socket
import subprocess
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Callable, Optional

ROUTES = {("GET", "/v1/models"), ("POST", "/v1/chat/completions"), ("POST", "/v1/completions"),
          ("POST", "/v1/embeddings"), ("GET", "/health")}
MAX_BODY = 32 * 2**20
KEEP_ALIVE_NAME = "la red de casa"        # aviso de la barra superior: «KASAII sigue encendido por …»

_lock = threading.Lock()
_state: dict = {"httpd": None, "ip": None, "port": None, "error": None, "since": None, "requests": 0, "last": None}
_hooks: dict = {}                         # engine_url, admin_api, log: los pone app.py con setup()


def _t(s: str, **kw) -> str:
    return _hooks["t"](s, **kw) if "t" in _hooks else s.format(**kw)


def setup(data_dir: Path, port: int, engine_url: Callable[[], str], admin_api: Callable, log: Callable[[str], None],
          translate: Callable[..., str]) -> None:
    _hooks.update(file=data_dir / "lan.json", port=port, engine_url=engine_url, admin_api=admin_api, log=log, t=translate)


# ---------------------------------------------------------------------------------------------- configuración

def load() -> dict:
    try:
        d = json.loads(_hooks["file"].read_text(encoding="utf-8"))
        d = d if isinstance(d, dict) else {}
    except (OSError, ValueError, KeyError):
        d = {}
    return {"enabled": d.get("enabled") is True, "iface": str(d.get("iface") or ""), "key": str(d.get("key") or "")}


def save(cfg: dict) -> None:
    f = _hooks["file"]
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_suffix(".tmp")
    tmp.write_text(json.dumps(cfg), encoding="utf-8")
    try:
        os.chmod(tmp, 0o600)
    except OSError:
        pass
    os.replace(tmp, f)


def new_key() -> str:
    return "kasaii-" + secrets.token_urlsafe(24)


# ---------------------------------------------------------------------------------------------- tarjetas de red

def _primary_ip() -> Optional[str]:
    """IP de la tarjeta por la que sale el tráfico (no envía nada: solo pregunta la ruta)."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("192.0.2.1", 9))
            return s.getsockname()[0]
    except OSError:
        return None


def _usable(ip: str) -> bool:
    return bool(re.fullmatch(r"\d{1,3}(\.\d{1,3}){3}", ip)) and not ip.startswith(("127.", "169.254.", "0."))


def interfaces() -> list[dict]:
    """Tarjetas con IPv4 usable: [{"name", "ip", "primary"}]. Sin dependencias: ip / ifconfig / PowerShell."""
    found: list[tuple[str, str]] = []
    system = platform.system()
    try:
        if system == "Linux":
            out = subprocess.run(["ip", "-j", "-4", "addr", "show", "up"], capture_output=True, text=True, timeout=5).stdout
            for it in json.loads(out or "[]"):
                for a in it.get("addr_info") or []:
                    found.append((it.get("ifname") or "?", a.get("local") or ""))
        elif system == "Windows":
            ps = ("Get-NetIPAddress -AddressFamily IPv4 | Where-Object {$_.AddressState -eq 'Preferred'} | "
                  "Select-Object InterfaceAlias,IPAddress | ConvertTo-Json -Compress")
            out = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, text=True, timeout=15,
                                 creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout
            d = json.loads(out or "[]")
            for it in d if isinstance(d, list) else [d]:
                found.append((it.get("InterfaceAlias") or "?", it.get("IPAddress") or ""))
        else:   # macOS y otros
            out = subprocess.run(["ifconfig"], capture_output=True, text=True, timeout=5).stdout
            name = "?"
            for line in out.splitlines():
                m = re.match(r"^([\w.:-]+): flags", line)
                if m:
                    name = m.group(1)
                m = re.search(r"\binet (\d+\.\d+\.\d+\.\d+)", line)
                if m:
                    found.append((name, m.group(1)))
    except (OSError, ValueError, subprocess.SubprocessError):
        pass
    primary = _primary_ip()
    if primary and _usable(primary) and primary not in {ip for _, ip in found}:
        found.append(("?", primary))
    out, seen = [], set()
    for name, ip in found:
        if _usable(ip) and ip not in seen:
            seen.add(ip)
            out.append({"name": name, "ip": ip, "primary": ip == primary})
    out.sort(key=lambda x: (not x["primary"], x["name"]))
    return out


def _ip_for(iface: str) -> Optional[str]:
    its = interfaces()
    for it in its:
        if it["name"] == iface or it["ip"] == iface:
            return it["ip"]
    return None


# ---------------------------------------------------------------------------------------------- servidor de la red

class Handler(BaseHTTPRequestHandler):
    server_version = "KASAII-LAN"
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):   # noqa: D401 — registro propio, breve
        pass

    def _cors(self) -> None:
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Headers", "Authorization, Content-Type")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")

    def _json(self, code: int, obj: dict) -> None:
        data = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self._cors()
        self.end_headers()
        self.wfile.write(data)

    def do_OPTIONS(self):   # noqa: N802 — preflight de clientes en el navegador (sin clave)
        self.send_response(204)
        self._cors()
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_GET(self):   # noqa: N802
        self._proxy("GET")

    def do_POST(self):   # noqa: N802
        self._proxy("POST")

    def _proxy(self, method: str) -> None:
        path = urllib.parse.urlsplit(self.path).path
        if (method, path) not in ROUTES:
            self._json(404, {"error": {"message": "Not found. KASAII only offers the model API (/v1/…) on the network."}})
            return
        key = load()["key"]
        got = (self.headers.get("Authorization") or "").removeprefix("Bearer ").strip()
        if not key or not hmac.compare_digest(got.encode(), key.encode()):
            time.sleep(0.5)              # frena a quien pruebe claves
            self._json(401, {"error": {"message": "Invalid or missing API key (Authorization: Bearer …)."}})
            return
        n = int(self.headers.get("Content-Length") or 0)
        if n > MAX_BODY:
            self._json(413, {"error": {"message": "Request too large."}})
            return
        body = self.rfile.read(n) if n else None
        with _lock:
            _state["requests"] += 1
            _state["last"] = {"ip": self.client_address[0], "path": path, "at": time.time()}
        mod = _hooks["admin_api"]()
        try:
            ctx = mod.chat_active() if mod else _Null()
            with ctx:
                if mod and path != "/health":   # motor dormido: se despierta (puede tardar)
                    for ev in mod.wake_events():
                        if ev.get("type") == "error":
                            self._json(503, {"error": {"message": str(ev.get("message") or "engine unavailable")}})
                            return
                self._forward(method, path, body)
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Exception as e:   # noqa: BLE001
            try:
                self._json(502, {"error": {"message": f"KASAII: {type(e).__name__}: {e}"}})
            except OSError:
                pass

    def _forward(self, method: str, path: str, body: Optional[bytes]) -> None:
        u = urllib.parse.urlsplit(_hooks["engine_url"]())
        conn = http.client.HTTPConnection(u.hostname or "127.0.0.1", u.port or 80, timeout=900)
        try:
            conn.request(method, path, body=body, headers={"Content-Type": self.headers.get("Content-Type") or "application/json",
                                                             "Accept": self.headers.get("Accept") or "*/*"})
            r = conn.getresponse()
            self.send_response(r.status)
            ctype = r.getheader("Content-Type") or "application/json"
            self.send_header("Content-Type", ctype)
            self._cors()
            length = r.getheader("Content-Length")
            if length and "event-stream" not in ctype:
                self.send_header("Content-Length", length)
                self.end_headers()
                while True:
                    chunk = r.read(65536)
                    if not chunk:
                        break
                    self.wfile.write(chunk)
                return
            # respuesta por partes (streaming): trozo a trozo, sin esperar al final
            self.send_header("Transfer-Encoding", "chunked")
            self.send_header("Cache-Control", "no-cache")
            self.end_headers()
            while True:
                chunk = r.read1(65536)
                if not chunk:
                    break
                self.wfile.write(b"%x\r\n%s\r\n" % (len(chunk), chunk))
                self.wfile.flush()
            self.wfile.write(b"0\r\n\r\n")
            self.wfile.flush()
        finally:
            conn.close()


class _Null:
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


# ---------------------------------------------------------------------------------------------- arrancar / parar

def _stop() -> None:
    h = _state.get("httpd")
    if h:
        try:
            h.shutdown()
            h.server_close()
        except OSError:
            pass
    _state.update(httpd=None, ip=None, since=None)


def apply() -> dict:
    """Arranca, cambia o para el servidor de la red según lan.json. Devuelve el estado."""
    cfg = load()
    with _lock:
        want_ip = _ip_for(cfg["iface"]) if cfg["enabled"] and cfg["iface"] else None
        if _state["httpd"] and _state["ip"] == want_ip:
            return status()
        _stop()
        _state["error"] = None
        if cfg["enabled"]:
            if not want_ip:
                _state["error"] = _t("La tarjeta de red «{i}» no está conectada o no tiene IP.", i=cfg["iface"] or "?")
            elif not cfg["key"]:
                _state["error"] = _t("Falta la clave.")
            else:
                try:
                    httpd = ThreadingHTTPServer((want_ip, _hooks["port"]), Handler)
                    httpd.daemon_threads = True
                    threading.Thread(target=httpd.serve_forever, daemon=True, name="kasaii-lan").start()
                    _state.update(httpd=httpd, ip=want_ip, port=_hooks["port"], since=time.time())
                    _hooks["log"](f"  Red de casa: modelo ofrecido en http://{want_ip}:{_hooks['port']}/v1")
                except OSError as e:
                    _state["error"] = _t("No se pudo abrir {a}: {e}", a=f"{want_ip}:{_hooks['port']}", e=e)
        _keep_alive(bool(_state["httpd"]))
    return status()


def _keep_alive(on: bool) -> None:
    mod = _hooks["admin_api"]()
    if mod and hasattr(mod, "set_keep_alive_extra"):
        mod.set_keep_alive_extra([KEEP_ALIVE_NAME] if on else [])


def status() -> dict:
    cfg = load()
    running = bool(_state["httpd"])
    url = f"http://{_state['ip']}:{_state['port']}/v1" if running else None
    return {"enabled": cfg["enabled"], "iface": cfg["iface"], "key": cfg["key"], "running": running, "url": url,
            "error": _state["error"], "requests": _state["requests"], "last": _state["last"],
            "interfaces": interfaces()}


def watch(interval: float = 60) -> None:
    """Cada minuto: si la IP de la tarjeta cambia (DHCP) o vuelve la conexión, se vuelve a abrir."""
    def loop():
        while True:
            time.sleep(interval)
            try:
                if load()["enabled"]:
                    apply()
            except Exception:   # noqa: BLE001
                pass
    threading.Thread(target=loop, daemon=True, name="kasaii-lan-watch").start()
