from __future__ import annotations

import ipaddress
import json
import secrets
import threading
import time
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from queue import Empty, Queue
from typing import Any
from urllib.parse import urlparse


@dataclass
class DirectorRequest:
    method: str
    path: str
    body: dict[str, Any]
    completed: threading.Event = field(default_factory=threading.Event)
    expired: threading.Event = field(default_factory=threading.Event)
    status: int = 500
    response: dict[str, Any] = field(default_factory=lambda: {"ok": False, "error": "not processed"})


class DirectorBridge:
    """Thread-safe handoff between the HTTP listener and Vector's Tk/UI thread."""

    def __init__(self) -> None:
        self._requests: Queue[DirectorRequest] = Queue()

    def submit(self, method: str, path: str, body: dict[str, Any], timeout: float = 2.0
               ) -> tuple[int, dict[str, Any]]:
        request = DirectorRequest(method=method, path=path, body=body)
        self._requests.put(request)
        if not request.completed.wait(timeout):
            request.expired.set()
            return 503, {"ok": False, "error": "Vector UI did not answer in time"}
        return request.status, request.response

    def get_nowait(self) -> DirectorRequest:
        return self._requests.get_nowait()


REMOTE_HEADER = "X-Vector-Pin"
REMOTE_CLIENT_HEADER = "X-Vector-Remote"
REMOTE_PAGE_PATHS = ("/remote", "/remote/", "/remote/manifest.webmanifest")
# The tablet may only reach these.  Passages, events, VacuGlide, the Gwendolyn level band and
# everything else stay loopback-only.
REMOTE_GET_PATHS = frozenset({"/v1/remote/state"})
REMOTE_POST_PATHS = frozenset({
    "/v1/stop", "/v1/neutral", "/v1/resume", "/v1/preset", "/v1/remote/levels",
    "/v1/semantic/symphony-mix", "/v1/semantic/prostate-harmony", "/v1/motion-mode",
    "/v1/semantic/texture", "/v1/semantic/variation", "/v1/semantic/primary-spatial",
    "/v1/semantic/l0-shaping", "/v1/prostate/control", "/v1/primary/l0-direction", "/v1/l0/sync-trim", "/v1/pulse/speed-curve", "/v1/pulse/texture", "/v1/effect", "/v1/effect/cancel", "/v1/timeline-events",
    "/v1/semantic/top-focus", "/v1/semantic/bottom-focus",
    "/v1/spatial-gain/top", "/v1/spatial-gain/bottom",
})
# Always allowed, even while a Gwendolyn/Director session holds the remote lock.
REMOTE_LOCK_EXEMPT = frozenset({"/v1/stop"})


def is_loopback_address(host: str) -> bool:
    try:
        address = ipaddress.ip_address(str(host).split("%", 1)[0])
    except ValueError:
        return False
    mapped = getattr(address, "ipv4_mapped", None)
    return bool((mapped or address).is_loopback)


def new_remote_pin() -> str:
    return f"{secrets.randbelow(10000):04d}"


class RemoteGuard:
    """Decides what a tablet on the LAN may do.  Pure logic, so it is tested without sockets.

    * Requests from this PC (loopback) keep the existing Director behaviour.
    * Requests from anywhere else need the LAN remote enabled, the PIN, and an allowlisted path.
    * Wrong PINs lock that address out for a minute after five tries, and everyone out for
      five minutes after thirty tries in ten minutes, so a four-digit PIN can't be walked.
    * While a local Director client (Gwendolyn) has been active recently and the session lock is
      on, a tablet may only press STOP.
    """

    PER_ADDRESS_FAILURES = 5
    PER_ADDRESS_LOCKOUT_SECONDS = 60.0
    GLOBAL_FAILURES = 30
    GLOBAL_WINDOW_SECONDS = 600.0
    GLOBAL_LOCKOUT_SECONDS = 300.0
    SESSION_IDLE_SECONDS = 20.0

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.lan_enabled = False
        self.pin = ""
        self.lock_during_session = True
        self._failures: dict[str, list[float]] = {}
        self._locked_until: dict[str, float] = {}
        self._global_failures: list[float] = []
        self._global_locked_until = 0.0
        self._last_local_activity: float | None = None

    def configure(self, *, lan_enabled: bool, pin: str, lock_during_session: bool) -> None:
        with self._lock:
            if pin != self.pin:
                self._failures.clear()
                self._locked_until.clear()
                self._global_failures.clear()
                self._global_locked_until = 0.0
            self.lan_enabled = bool(lan_enabled)
            self.pin = str(pin or "")
            self.lock_during_session = bool(lock_during_session)

    def note_local_activity(self, now: float | None = None) -> None:
        with self._lock:
            self._last_local_activity = time.monotonic() if now is None else float(now)

    def session_active(self, now: float | None = None) -> bool:
        now = time.monotonic() if now is None else float(now)
        with self._lock:
            last = self._last_local_activity
        return last is not None and now - last < self.SESSION_IDLE_SECONDS

    def locked(self, now: float | None = None) -> bool:
        return self.lock_during_session and self.session_active(now)

    def _pin_ok(self, address: str, supplied: str, now: float) -> tuple[int, str] | None:
        with self._lock:
            if now < self._global_locked_until:
                return 429, "Too many wrong PINs. Remote paused for a few minutes."
            if now < self._locked_until.get(address, 0.0):
                return 429, "Too many wrong PINs from this device. Wait a minute."
            if self.pin and secrets.compare_digest(str(supplied or ""), self.pin):
                self._failures.pop(address, None)
                return None
            tries = [t for t in self._failures.get(address, []) if now - t < self.PER_ADDRESS_LOCKOUT_SECONDS]
            tries.append(now)
            self._failures[address] = tries
            if len(tries) >= self.PER_ADDRESS_FAILURES:
                self._locked_until[address] = now + self.PER_ADDRESS_LOCKOUT_SECONDS
                self._failures.pop(address, None)
            self._global_failures = [t for t in self._global_failures if now - t < self.GLOBAL_WINDOW_SECONDS]
            self._global_failures.append(now)
            if len(self._global_failures) >= self.GLOBAL_FAILURES:
                self._global_locked_until = now + self.GLOBAL_LOCKOUT_SECONDS
                self._global_failures.clear()
            return 401, "Wrong PIN"

    def authorize(self, *, address: str, method: str, path: str, pin: str | None,
                  remote_client: bool = False, observer: bool = False, now: float | None = None) -> tuple[int, str] | None:
        """None means go ahead; otherwise (status, error)."""
        now = time.monotonic() if now is None else float(now)
        if is_loopback_address(address):
            if path.startswith("/v1/") and not remote_client and not observer:
                self.note_local_activity(now)
            return None
        if not self.lan_enabled:
            return 403, "LAN remote is off in Vector"
        allowed = REMOTE_GET_PATHS if method == "GET" else REMOTE_POST_PATHS if method == "POST" else frozenset()
        if path not in allowed:
            return 404, "not found"
        refused = self._pin_ok(address, pin or "", now)
        if refused is not None:
            return refused
        if method == "POST" and path not in REMOTE_LOCK_EXEMPT and self.locked(now):
            return 423, "Locked: a Gwendolyn/Director session is active. STOP still works."
        return None

    def status(self, now: float | None = None) -> dict[str, Any]:
        return {"lan_enabled": self.lan_enabled, "locked": self.locked(now),
                "session_active": self.session_active(now),
                "lock_during_session": self.lock_during_session}


class _DirectorHTTPServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, address, handler, bridge: DirectorBridge, guard: RemoteGuard):
        super().__init__(address, handler)
        self.bridge = bridge
        self.guard = guard


class _Handler(BaseHTTPRequestHandler):
    server_version = "VectorDirector/0.9"

    def log_message(self, _format: str, *_args) -> None:
        return

    def _send_page(self, body: bytes, content_type: str) -> None:
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "SAMEORIGIN")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy",
                         "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; "
                         "connect-src 'self'; img-src data:; manifest-src 'self'; frame-src 'self'")
        self.end_headers()
        self.wfile.write(body)

    def _serve_remote_page(self, path: str) -> None:
        from .remote_page import REMOTE_MANIFEST, REMOTE_PAGE_HTML
        if path.endswith(".webmanifest"):
            self._send_page(REMOTE_MANIFEST.encode("utf-8"), "application/manifest+json")
        else:
            self._send_page(REMOTE_PAGE_HTML.encode("utf-8"), "text/html; charset=utf-8")

    def _host_is_literal(self) -> bool:
        """Defeat DNS rebinding: the remote endpoints only answer to an IP or localhost Host."""
        host = (self.headers.get("Host") or "").strip()
        if host.startswith("["):
            host = host[1:].split("]", 1)[0]
        else:
            host = host.rsplit(":", 1)[0] if host.count(":") == 1 else host
        if host.lower() == "localhost":
            return True
        try:
            ipaddress.ip_address(host)
        except ValueError:
            return False
        return True

    def _authorized(self, method: str, path: str) -> bool:
        remote_endpoint = path.startswith("/v1/remote/") or path.startswith("/remote")
        local = is_loopback_address(self.client_address[0])
        if (remote_endpoint or not local) and not self._host_is_literal():
            self._refuse(403, "Use the PC's IP address to reach the remote")
            return False
        origin = self.headers.get("Origin")
        if (remote_endpoint or not local) and origin and origin != f"http://{self.headers.get('Host', '')}":
            self._refuse(403, "cross-site request refused")
            return False
        guard: RemoteGuard = self.server.guard  # type: ignore[attr-defined]
        refused = guard.authorize(
            address=self.client_address[0], method=method, path=path,
            pin=self.headers.get(REMOTE_HEADER),
            remote_client=bool(self.headers.get(REMOTE_CLIENT_HEADER)),
            observer=bool(self.headers.get("X-Vector-Observer")))
        if refused is None and local and path.startswith("/v1/remote/") and not self.headers.get(REMOTE_HEADER) \
                and origin:
            # A browser page on this PC still needs the PIN for the remote endpoints.
            refused = (401, "PIN required")
        if refused is None and local and origin and self.headers.get(REMOTE_HEADER) and guard.pin:
            if not secrets.compare_digest(self.headers.get(REMOTE_HEADER, ""), guard.pin):
                refused = (401, "Wrong PIN")
        if refused is not None:
            self._refuse(refused[0], refused[1])
            return False
        return True

    def _refuse(self, status: int, error: str) -> None:
        """Answer a refused request. Its body is read (up to 64 KiB) and discarded first: closing a Windows
        socket with unread data resets the connection, and the client would see that instead of the reply."""
        try:
            length = int(self.headers.get("Content-Length", "0") or 0)
        except ValueError:
            length = 0
        if 0 < length <= 65536:
            try:
                self.rfile.read(length)
            except OSError:
                pass
        self.close_connection = True
        self._send(status, {"ok": False, "error": error})

    def _send(self, status: int, payload: dict[str, Any]) -> None:
        encoded = json.dumps(payload, separators=(",", ":")).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(encoded)))
        self.send_header("Cache-Control", "no-store")
        origin = self.headers.get("Origin", "")
        if origin in ("http://127.0.0.1:8000", "http://localhost:8000"):
            self.send_header("Access-Control-Allow-Origin", origin)
            self.send_header("Vary", "Origin")
        self.end_headers()
        self.wfile.write(encoded)

    def _body(self) -> dict[str, Any]:
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            length = 0
        if length <= 0:
            return {}
        if length > 65536:
            raise ValueError("request body too large")
        raw = self.rfile.read(length)
        parsed = json.loads(raw.decode("utf-8"))
        if not isinstance(parsed, dict):
            raise ValueError("JSON body must be an object")
        return parsed

    def do_OPTIONS(self) -> None:
        origin = self.headers.get("Origin", "")
        self.send_response(204)
        if origin in ("http://127.0.0.1:8000", "http://localhost:8000"):
            self.send_header("Access-Control-Allow-Origin", origin)
            self.send_header("Vary", "Origin")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.send_header("Access-Control-Max-Age", "600")
        self.end_headers()

    def do_GET(self) -> None:
        path = urlparse(self.path).path
        if path in ("/hud", "/hud/"):
            if not is_loopback_address(self.client_address[0]) and not self.server.guard.lan_enabled:  # type: ignore[attr-defined]
                self._send(403, {"ok": False, "error": "LAN remote is off in Vector"})
                return
            from .vr_hud import HUD_PAGE_HTML
            self._send_page(HUD_PAGE_HTML.encode("utf-8"), "text/html; charset=utf-8")
            return
        if path in ("/stage", "/stage/"):
            if not is_loopback_address(self.client_address[0]) and not self.server.guard.lan_enabled:  # type: ignore[attr-defined]
                self._send(403, {"ok": False, "error": "LAN remote is off in Vector"})
                return
            from .stage_page import STAGE_PAGE_HTML
            self._send_page(STAGE_PAGE_HTML.encode("utf-8"), "text/html; charset=utf-8")
            return
        if path == "/stage/state":
            if not is_loopback_address(self.client_address[0]) and not self.server.guard.lan_enabled:  # type: ignore[attr-defined]
                self._send(403, {"ok": False, "error": "LAN remote is off in Vector"})
                return
            from .stage_page import format_stage_state
            _st, vs = self.server.bridge.submit("GET", "/v1/state", {})  # type: ignore[attr-defined]
            self._send(200, format_stage_state(vs if isinstance(vs, dict) else {}))
            return
        if path == "/hud/state":
            if not is_loopback_address(self.client_address[0]) and not self.server.guard.lan_enabled:  # type: ignore[attr-defined]
                self._send(403, {"ok": False, "error": "LAN remote is off in Vector"})
                return
            from .vr_hud import format_hud_state
            _st, vs = self.server.bridge.submit("GET", "/v1/state", {})  # type: ignore[attr-defined]
            self._send(200, format_hud_state(vs if isinstance(vs, dict) else {}))
            return
        if path == "/hud/signal-quality":
            if not is_loopback_address(self.client_address[0]) and not self.server.guard.lan_enabled:  # type: ignore[attr-defined]
                self._send(403, {"ok": False, "error": "LAN remote is off in Vector"})
                return
            qs = self.path.split("?", 1)[1] if "?" in self.path else ""
            sub_path = "/v1/signal-quality" + (f"?{qs}" if qs else "")
            status, payload = self.server.bridge.submit("GET", sub_path, {})  # type: ignore[attr-defined]
            self._send(status, payload)
            return
        if path in REMOTE_PAGE_PATHS:
            guard: RemoteGuard = self.server.guard  # type: ignore[attr-defined]
            if not is_loopback_address(self.client_address[0]) and not guard.lan_enabled:
                self._send(403, {"ok": False, "error": "LAN remote is off in Vector"})
                return
            if not self._host_is_literal():
                self._send(403, {"ok": False, "error": "Use the PC's IP address to reach the remote"})
                return
            self._serve_remote_page(path)
            return
        if path not in ("/v1/state", "/v1/capabilities", "/v1/controller", "/v1/vacuglide", "/v1/remote/state", "/v1/signal-quality"):
            self._send(404, {"ok": False, "error": "not found"})
            return
        if not self._authorized("GET", path):
            return
        submit_path = self.path if path == "/v1/signal-quality" else path
        status, payload = self.server.bridge.submit("GET", submit_path, {})  # type: ignore[attr-defined]
        if path == "/v1/remote/state" and isinstance(payload, dict):
            payload = {**payload, "remote": self.server.guard.status()}  # type: ignore[attr-defined]
        self._send(status, payload)

    def do_POST(self) -> None:
        path = urlparse(self.path).path
        if path in ("/stage/control", "/v1/stage/flash"):
            if not is_loopback_address(self.client_address[0]) and not self.server.guard.lan_enabled:  # type: ignore[attr-defined]
                self._send(403, {"ok": False, "error": "LAN remote is off in Vector"})
                return
            try:
                body = self._body()
            except (UnicodeDecodeError, json.JSONDecodeError, ValueError) as exc:
                self._send(400, {"ok": False, "error": f"invalid json: {exc}"})
                return
            from .stage_page import set_stage_control
            self._send(200, set_stage_control(body if isinstance(body, dict) else {}))
            return
        if path in ("/hud/mfp", "/hud/gwen", "/hud/vector"):
            if not is_loopback_address(self.client_address[0]) and not self.server.guard.lan_enabled:  # type: ignore[attr-defined]
                self._send(403, {"ok": False, "error": "LAN remote is off in Vector"})
                return
            try:
                body = self._body()
            except (UnicodeDecodeError, json.JSONDecodeError, ValueError) as exc:
                self._send(400, {"ok": False, "error": f"invalid json: {exc}"})
                return
            from .vr_hud import gwen_action, mfp_connect
            if path == "/hud/mfp":
                self._send(200, mfp_connect(str(body.get("target") or "")))
                return
            if path == "/hud/gwen":
                self._send(200, gwen_action(body))
                return
            target = str(body.get("path") or "")
            if not target.startswith("/v1/"):
                self._send(400, {"ok": False, "error": "invalid vector path"})
                return
            inner = body.get("body") if isinstance(body.get("body"), dict) else {}
            status, payload = self.server.bridge.submit("POST", target, inner)  # type: ignore[attr-defined]
            self._send(status, payload)
            return
        if path not in (
                "/v1/vacuglide", "/v1/preset", "/v1/rolling-variety", "/v1/neutral", "/v1/stop", "/v1/resume",
                "/v1/semantic/texture", "/v1/semantic/primary-spatial",
                "/v1/semantic/secondary-spatial", "/v1/semantic/variation",
                "/v1/semantic/top-focus", "/v1/semantic/bottom-focus", "/v1/semantic/tempo",
                "/v1/semantic/symphony-mix", "/v1/semantic/prostate-harmony", "/v1/semantic/l0-shaping",
                "/v1/spatial-gain/top", "/v1/spatial-gain/bottom", "/v1/director/level",
                "/v1/motion-mode", "/v1/prostate/control", "/v1/primary/l0-direction", "/v1/l0/sync-trim", "/v1/pulse/speed-curve", "/v1/pulse/texture", "/v1/effect", "/v1/effect/cancel", "/v1/timeline-events",
                "/v1/passage/sequence", "/v1/passage/sequence-preview",
                "/v1/passage/plan", "/v1/passage/preview", "/v1/passage/hold",
                "/v1/passage/resume", "/v1/passage/restore",
                "/v1/generated-motion/plan", "/v1/generated-motion/hold",
                "/v1/generated-motion/resume", "/v1/generated-motion/authored",
                "/v1/event/trigger", "/v1/event/cancel",
                "/v1/modifier/target", "/v1/modifier/stroke-range", "/v1/modifier/tempo", "/v1/modifier/restore",
                "/v1/remote/levels", "/v1/pressure/config", "/v1/pressure/connect", "/v1/semantic/civet-mode", "/v1/semantic/pawprints-mode", "/v1/pawprints/connect", "/v1/pawprints/arm"):
            self._send(404, {"ok": False, "error": "not found"})
            return
        if not self._authorized("POST", path):
            return
        if path == "/v1/vacuglide" and (
                self.headers.get_content_type() != "application/json" or self.headers.get("Origin")):
            self._send(403, {"ok": False, "error": "VacuGlide requires a native local JSON client"})
            return
        try:
            body = self._body()
        except (ValueError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            self._send(400, {"ok": False, "error": str(exc)})
            return
        status, payload = self.server.bridge.submit("POST", path, body, timeout=22 if path == "/v1/vacuglide" else 2)  # type: ignore[attr-defined]
        self._send(status, payload)


class DirectorServer:
    """Small loopback HTTP server. Vector itself remains AI-independent.

    With ``lan_remote=True`` it listens on every interface so a tablet can open ``/remote``;
    the RemoteGuard then requires the PIN from anything that is not this PC.
    """

    LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "::1"}

    def __init__(self, bridge: DirectorBridge):
        self.bridge = bridge
        self.guard = RemoteGuard()
        self._server: _DirectorHTTPServer | None = None
        self._thread: threading.Thread | None = None

    @property
    def running(self) -> bool:
        return self._server is not None and self._thread is not None and self._thread.is_alive()

    @property
    def address(self) -> tuple[str, int] | None:
        if self._server is None:
            return None
        host, port = self._server.server_address[:2]
        return str(host), int(port)

    def start(self, host: str = "127.0.0.1", port: int = 11436, *, lan_remote: bool = False) -> tuple[str, int]:
        if lan_remote:
            host = "0.0.0.0"
        elif host not in self.LOOPBACK_HOSTS:
            raise ValueError("Director API is loopback-only unless the LAN tablet remote is enabled")
        if self.running:
            assert self.address is not None
            return self.address
        server = _DirectorHTTPServer((host, int(port)), _Handler, self.bridge, self.guard)
        thread = threading.Thread(target=server.serve_forever, name="vector-director-http", daemon=True)
        self._server, self._thread = server, thread
        thread.start()
        assert self.address is not None
        return self.address

    def stop(self) -> None:
        server, thread = self._server, self._thread
        self._server = None
        self._thread = None
        if server is not None:
            server.shutdown()
            server.server_close()
        if thread is not None and thread.is_alive():
            thread.join(timeout=1.0)
