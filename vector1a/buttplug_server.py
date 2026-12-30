"""Zero-dependency Buttplug/Intiface (v1-v3) + OSR TCode WebSocket Input Server for Vector 1A.

Lets web players like FapTap (Connect -> Intiface -> ws://127.0.0.1:12345) or OSR WebSocket
apps drive Vector 1A's live L0 input directly from Chrome/Edge without needing MultiFunPlayer
or Intiface Central installed.
"""
from __future__ import annotations

import base64
import hashlib
import json
import re
import socket
import struct
import threading
import time
from typing import Any, Callable

_WS_GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"
_TCODE_L0_RE = re.compile(r"L0(\d{1,4})(?:I(\d+))?", re.I)


def _ws_accept_key(sec_key: str) -> str:
    raw = (sec_key.strip() + _WS_GUID).encode("ascii")
    return base64.b64encode(hashlib.sha1(raw).digest()).decode("ascii")


def _encode_ws_frame(payload: bytes, opcode: int = 0x1) -> bytes:
    header = bytearray([0x80 | (opcode & 0x0F)])
    n = len(payload)
    if n < 126:
        header.append(n)
    elif n < 65536:
        header.append(126)
        header.extend(struct.pack("!H", n))
    else:
        header.append(127)
        header.extend(struct.pack("!Q", n))
    return bytes(header) + payload


def _recv_exact(sock: socket.socket, n: int) -> bytes | None:
    buf = bytearray()
    while len(buf) < n:
        try:
            chunk = sock.recv(n - len(buf))
        except socket.timeout:
            continue
        except OSError:
            return None
        if not chunk:
            return None
        buf.extend(chunk)
    return bytes(buf)


def _read_ws_frame(sock: socket.socket) -> tuple[int, bytes] | None:
    head = _recv_exact(sock, 2)
    if not head:
        return None
    b0, b1 = head[0], head[1]
    opcode = b0 & 0x0F
    masked = bool(b1 & 0x80)
    length = b1 & 0x7F
    if length == 126:
        ext = _recv_exact(sock, 2)
        if not ext:
            return None
        length = struct.unpack("!H", ext)[0]
    elif length == 127:
        ext = _recv_exact(sock, 8)
        if not ext:
            return None
        length = struct.unpack("!Q", ext)[0]
    mask_key = _recv_exact(sock, 4) if masked else b""
    if masked and not mask_key:
        return None
    payload = _recv_exact(sock, length) if length else b""
    if payload is None:
        return None
    if masked and payload:
        payload = bytes(b ^ mask_key[i & 3] for i, b in enumerate(payload))
    return opcode, payload


def _device_descriptor(protocol_version: int) -> dict[str, Any]:
    """Return a Buttplug v1/v2/v3-compatible virtual Linear device entry for Vector 1A."""
    if protocol_version >= 3:
        return {
            "DeviceName": "Vector 1A (Linear / TCode)",
            "DeviceIndex": 0,
            "DeviceMessageTimingGap": 0,
            "DeviceDisplayName": "Vector 1A",
            "DeviceMessages": {
                "LinearCmd": [
                    {
                        "StepCount": 100,
                        "FeatureDescriptor": "Vector 1A Primary L0",
                        "ActuatorType": "Position",
                    }
                ],
                "StopDeviceCmd": {},
            },
        }
    return {
        "DeviceName": "Vector 1A (Linear / TCode)",
        "DeviceIndex": 0,
        "DeviceMessages": {
            "LinearCmd": {"FeatureCount": 1, "StepCount": [100]},
            "StopDeviceCmd": {},
        },
    }


def parse_tcode_l0(line: str) -> tuple[float, int] | None:
    """Parse an OSR/TCode L0 command (e.g. 'L0500I250' or 'L09999I120') into (0..1, interval_ms)."""
    m = _TCODE_L0_RE.search(str(line or ""))
    if not m:
        return None
    digits = m.group(1)
    denom = float(10 ** len(digits) - 1) if len(digits) > 0 else 999.0
    pos = max(0.0, min(1.0, int(digits) / max(1.0, denom)))
    dur = int(m.group(2)) if m.group(2) else 0
    return pos, dur


def handle_buttplug_messages(
    messages: list[dict[str, Any]],
    protocol_version: int,
    on_l0: Callable[[float, int], None],
) -> tuple[list[dict[str, Any]], int]:
    """Process one Buttplug JSON message array and return (responses, updated_protocol_version)."""
    responses: list[dict[str, Any]] = []
    ver = protocol_version
    for msg in messages:
        if not isinstance(msg, dict) or not msg:
            continue
        mtype, body = next(iter(msg.items()))
        mid = int((body or {}).get("Id", 1)) if isinstance(body, dict) else 1

        if mtype == "RequestServerInfo":
            req_ver = int((body or {}).get("MessageVersion", 3))
            ver = max(1, min(3, req_ver))
            responses.append({
                "ServerInfo": {
                    "Id": mid,
                    "ServerName": "Vector 1A (Intiface Bridge)",
                    "MessageVersion": ver,
                    "MaxPingTime": 0,
                }
            })
        elif mtype == "StartScanning":
            responses.append({"Ok": {"Id": mid}})
            dev = _device_descriptor(ver)
            dev["Id"] = 0
            responses.append({"DeviceAdded": dev})
        elif mtype == "StopScanning":
            responses.append({"Ok": {"Id": mid}})
            responses.append({"ScanningFinished": {"Id": 0}})
        elif mtype == "RequestDeviceList":
            responses.append({
                "DeviceList": {
                    "Id": mid,
                    "Devices": [_device_descriptor(ver)],
                }
            })
        elif mtype == "LinearCmd":
            vectors = (body or {}).get("Vectors") or []
            for vec in vectors:
                if not isinstance(vec, dict):
                    continue
                if "Position" in vec:
                    pos = max(0.0, min(1.0, float(vec["Position"])))
                    dur = max(0, int(round(float(vec.get("Duration") or 0))))
                    on_l0(pos, dur)
            responses.append({"Ok": {"Id": mid}})
        elif mtype in ("StopDeviceCmd", "StopAllDevices", "Ping", "ScalarCmd", "VibrateCmd"):
            responses.append({"Ok": {"Id": mid}})
        else:
            responses.append({"Ok": {"Id": mid}})
    return responses, ver


class ButtplugWebSocketServer:
    """Lightweight local WebSocket server speaking Buttplug/Intiface (v1-v3) + OSR TCode."""

    def __init__(
        self,
        on_l0: Callable[[float, int], None],
        on_status: Callable[[str], None] | None = None,
    ) -> None:
        self._on_l0 = on_l0
        self._on_status = on_status
        self._lock = threading.RLock()
        self._sock: socket.socket | None = None
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._clients = 0
        self._packets = 0
        self._last_rx: float | None = None
        self.host = "127.0.0.1"
        self.port = 12345
        self.status = "Stopped"

    @property
    def running(self) -> bool:
        return self._thread is not None and self._thread.is_alive() and not self._stop.is_set()

    def _emit_status(self, text: str) -> None:
        with self._lock:
            self.status = text
        if self._on_status is not None:
            try:
                self._on_status(text)
            except Exception:
                pass

    def start(self, host: str = "127.0.0.1", port: int = 12345) -> None:
        self.stop()
        self.host = str(host or "127.0.0.1").strip()
        self.port = int(port)
        srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        srv.bind((self.host, self.port))
        srv.listen(4)
        srv.settimeout(0.5)
        self._sock = srv
        self._stop.clear()
        self._thread = threading.Thread(target=self._accept_loop, daemon=True, name="VectorIntifaceWS")
        self._thread.start()
        self._emit_status(f"Listening on ws://{self.host}:{self.port} (ready for FapTap / Intiface)")

    def stop(self) -> None:
        self._stop.set()
        sock = self._sock
        self._sock = None
        if sock is not None:
            try:
                sock.close()
            except OSError:
                pass
        if self._thread is not None and self._thread.is_alive():
            self._thread.join(timeout=1.0)
        self._thread = None
        with self._lock:
            self._clients = 0
        self._emit_status("Stopped")

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            age = None if self._last_rx is None else round(max(0.0, time.monotonic() - self._last_rx), 2)
            return {
                "running": self.running,
                "host": self.host,
                "port": self.port,
                "clients": self._clients,
                "packets": self._packets,
                "last_rx_age_s": age,
                "status": self.status,
            }

    def _accept_loop(self) -> None:
        while not self._stop.is_set() and self._sock is not None:
            try:
                conn, addr = self._sock.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            threading.Thread(
                target=self._handle_client,
                args=(conn, addr),
                daemon=True,
                name="VectorIntifaceClient",
            ).start()

    def _handle_client(self, conn: socket.socket, _addr: Any) -> None:
        conn.settimeout(1.0)
        try:
            # Read HTTP WebSocket upgrade request
            raw = bytearray()
            while b"\r\n\r\n" not in raw and len(raw) < 8192:
                try:
                    chunk = conn.recv(4096)
                except socket.timeout:
                    if self._stop.is_set():
                        return
                    continue
                if not chunk:
                    return
                raw.extend(chunk)
            headers_text = raw.decode("iso-8859-1", errors="ignore")
            m = re.search(r"Sec-WebSocket-Key:\s*([^\r\n]+)", headers_text, re.I)
            if not m:
                return
            accept = _ws_accept_key(m.group(1))
            handshake = (
                "HTTP/1.1 101 Switching Protocols\r\n"
                "Upgrade: websocket\r\n"
                "Connection: Upgrade\r\n"
                f"Sec-WebSocket-Accept: {accept}\r\n\r\n"
            ).encode("ascii")
            conn.sendall(handshake)

            with self._lock:
                self._clients += 1
                c_count = self._clients
            self._emit_status(f"Connected ({c_count} web client) on ws://{self.host}:{self.port}")

            proto_ver = 3
            while not self._stop.is_set():
                frame = _read_ws_frame(conn)
                if frame is None:
                    break
                opcode, payload = frame
                if opcode == 0x8:  # Close
                    break
                if opcode == 0x9:  # Ping -> Pong
                    conn.sendall(_encode_ws_frame(payload, opcode=0xA))
                    continue
                if opcode not in (0x1, 0x2):
                    continue
                text = payload.decode("utf-8", errors="ignore").strip()
                if not text:
                    continue

                # 1. Buttplug/Intiface JSON array
                if text.startswith("["):
                    try:
                        msgs = json.loads(text)
                    except ValueError:
                        continue
                    if isinstance(msgs, list):
                        def _cb(pos: float, dur: int) -> None:
                            with self._lock:
                                self._packets += 1
                                self._last_rx = time.monotonic()
                            self._on_l0(pos, dur)

                        replies, proto_ver = handle_buttplug_messages(msgs, proto_ver, _cb)
                        if replies:
                            conn.sendall(_encode_ws_frame(json.dumps(replies).encode("utf-8"), opcode=0x1))
                else:
                    # 2. OSR / TCode plain text frame (e.g. "L0500I200")
                    for line in text.splitlines():
                        parsed = parse_tcode_l0(line)
                        if parsed is not None:
                            with self._lock:
                                self._packets += 1
                                self._last_rx = time.monotonic()
                            self._on_l0(parsed[0], parsed[1])
        except OSError:
            pass
        finally:
            try:
                conn.close()
            except OSError:
                pass
            with self._lock:
                self._clients = max(0, self._clients - 1)
                c_count = self._clients
            if self.running:
                if c_count > 0:
                    self._emit_status(f"Connected ({c_count} web client) on ws://{self.host}:{self.port}")
                else:
                    self._emit_status(f"Listening on ws://{self.host}:{self.port} (ready for FapTap / Intiface)")
