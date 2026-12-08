"""Motorbunny (Speed + Twirl) & Lovense wand (Speed) output transports.

Supports:
1. Intiface Central / Buttplug WebSocket Protocol v3 (ScalarCmd vibrate + RotateCmd twirl)
   using standard library sockets only (no external websocket dependency).
2. Direct Bluetooth LE via ``bleak``:
   - Motorbunny Classic / MB Link (``MB Controller``, ``MB LINK 201``; service ``0xfff0``,
     char ``0xfff6``; 17-byte ``0xff`` vibrate and ``0xaf`` rotate frames + additive CRC + ``0xec``).
   - Lovense Domi 2 / BLE wands (``LVS-*`` advertising name; UART TX ``Vibrate:0..20;``).
"""
from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import os
import re
import socket
import struct
import threading
import time
from urllib.parse import urlsplit


BACKEND_AUTO = "auto"
BACKEND_INTIFACE = "intiface"
BACKEND_BLE = "ble"
BACKENDS = (BACKEND_AUTO, BACKEND_INTIFACE, BACKEND_BLE)

BLE_FILTER_AUTO = "auto"
BLE_FILTER_MOTORBUNNY = "motorbunny"
BLE_FILTER_LOVENSE = "lovense"
BLE_FILTERS = (BLE_FILTER_AUTO, BLE_FILTER_MOTORBUNNY, BLE_FILTER_LOVENSE)

MOTORBUNNY_NAMES = ("MB Controller", "MB LINK 201", "MB LINK")
MOTORBUNNY_SERVICE = "0000fff0-0000-1000-8000-00805f9b34fb"
MOTORBUNNY_CHAR = "0000fff6-0000-1000-8000-00805f9b34fb"

LOVENSE_UART_RE = re.compile(r"^5[0-9a-f]300001-0023-4bd4-bbd5-a6920e4c5653$", re.I)
LOVENSE_TX_RE = re.compile(r"^5[0-9a-f]300002-0023-4bd4-bbd5-a6920e4c5653$", re.I)

_WS_GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"
MIN_SEND_INTERVAL = 0.04   # ~25 Hz max hardware cadence


def motorbunny_vibrate_packet(speed: float) -> bytes:
    """Build a 6-byte stop or 17-byte constant-speed Motorbunny vibration packet."""
    val = min(1.0, max(0.0, float(speed)))
    if val <= 0.004:
        return bytes([0xF0, 0x00, 0x00, 0x00, 0x00, 0xEC])
    byte = max(1, min(255, int(round(val * 255))))
    body = [byte, 0x14] * 7
    crc = sum(body) & 0xFF
    return bytes([0xFF, *body, crc, 0xEC])


def motorbunny_rotate_packet(speed: float, clockwise: bool = True) -> bytes:
    """Build a 6-byte stop or 17-byte constant-speed Motorbunny rotation (twirl) packet."""
    val = min(1.0, max(0.0, float(speed)))
    if val <= 0.004:
        return bytes([0xA0, 0x00, 0x00, 0x00, 0x00, 0xEC])
    direction = 0x2A if clockwise else 0x29
    byte = max(1, min(255, int(round(val * 255))))
    body = [direction, byte] * 7
    crc = sum(body) & 0xFF
    return bytes([0xAF, *body, crc, 0xEC])


def lovense_vibrate_command(speed: float) -> bytes:
    """Build an ASCII UART vibration command (Vibrate:0..20;) for Lovense Domi 2 / wands."""
    val = min(1.0, max(0.0, float(speed)))
    level = max(0, min(20, int(round(val * 20))))
    return f"Vibrate:{level};".encode("ascii")


def encode_ws_client_frame(payload: bytes, opcode: int = 0x1) -> bytes:
    """Encode a masked RFC 6455 client frame."""
    header = bytearray([0x80 | (opcode & 0x0F)])
    length = len(payload)
    if length < 126:
        header.append(0x80 | length)
    elif length < 65536:
        header.append(0x80 | 126)
        header.extend(struct.pack("!H", length))
    else:
        header.append(0x80 | 127)
        header.extend(struct.pack("!Q", length))
    mask = os.urandom(4)
    header.extend(mask)
    masked = bytes(b ^ mask[i & 3] for i, b in enumerate(payload))
    return bytes(header) + masked


def _recv_exact(sock: socket.socket, size: int) -> bytes:
    chunks = bytearray()
    while len(chunks) < size:
        chunk = sock.recv(size - len(chunks))
        if not chunk:
            raise EOFError("WebSocket connection closed")
        chunks.extend(chunk)
    return bytes(chunks)


def decode_ws_server_frame(sock: socket.socket) -> tuple[int, bytes]:
    """Decode one unmasked (or masked) RFC 6455 frame from a connected socket."""
    b0, b1 = _recv_exact(sock, 2)
    opcode = b0 & 0x0F
    masked = bool(b1 & 0x80)
    length = b1 & 0x7F
    if length == 126:
        length = struct.unpack("!H", _recv_exact(sock, 2))[0]
    elif length == 127:
        length = struct.unpack("!Q", _recv_exact(sock, 8))[0]
    if length > 1_048_576:
        raise ValueError("WebSocket frame too large")
    mask = _recv_exact(sock, 4) if masked else None
    data = _recv_exact(sock, length) if length else b""
    if mask is not None and data:
        data = bytes(b ^ mask[i & 3] for i, b in enumerate(data))
    return opcode, data


def parse_buttplug_device(entry: dict) -> dict | None:
    """Extract Buttplug v3 vibrate & rotate capabilities from one device descriptor."""
    if not isinstance(entry, dict):
        return None
    index = entry.get("DeviceIndex")
    if index is None:
        return None
    name = str(entry.get("DeviceName") or f"Device {index}")
    msgs = entry.get("DeviceMessages") or {}
    vibrate_indices: list[int] = []
    for scalar in msgs.get("ScalarCmd") or ():
        if not isinstance(scalar, dict):
            continue
        act_type = str(scalar.get("ActuatorType") or "Vibrate")
        if act_type.lower() in ("vibrate", "constrict", "oscillate", ""):
            vibrate_indices.append(int(scalar.get("FeatureIndex", len(vibrate_indices))))
    rotate_indices: list[int] = []
    for idx, rot in enumerate(msgs.get("RotateCmd") or ()):
        if isinstance(rot, dict):
            rotate_indices.append(int(rot.get("FeatureIndex", idx)))
    if not vibrate_indices and not rotate_indices:
        return None
    return {
        "index": int(index),
        "name": name,
        "vibrate_indices": vibrate_indices,
        "rotate_indices": rotate_indices,
        "has_vibrate": bool(vibrate_indices),
        "has_rotate": bool(rotate_indices),
    }


def pick_buttplug_device(devices: dict[int, dict], preferred_name: str = "") -> dict | None:
    """Choose the best matching Buttplug device (preferred name -> dual Vibrate+Rotate -> first)."""
    if not devices:
        return None
    items = list(devices.values())
    pref = preferred_name.strip().lower()
    if pref:
        for dev in items:
            if pref in dev["name"].lower():
                return dev
    for dev in items:
        if "motorbunny" in dev["name"].lower():
            return dev
    for dev in items:
        if dev["has_vibrate"] and dev["has_rotate"]:
            return dev
    return items[0]


def is_motorbunny_ble_name(name: str | None) -> bool:
    n = (name or "").strip().lower()
    return n.startswith("mb ") or "motorbunny" in n


def is_lovense_ble_name(name: str | None) -> bool:
    n = (name or "").strip().lower()
    return n.startswith("lvs-") or "domi" in n or "lovense" in n


class _IntifaceConnection:
    """Minimal synchronous Buttplug v3 WebSocket transport for Intiface Central."""

    def __init__(self, url: str = "ws://127.0.0.1:12345"):
        self.url = url
        self.sock: socket.socket | None = None
        self._lock = threading.Lock()
        self._next_id = 1
        self.devices: dict[int, dict] = {}
        self.server_name = ""

    def _next_msg_id(self) -> int:
        mid = self._next_id
        self._next_id += 1
        return mid

    def connect(self, timeout: float = 2.0) -> None:
        parsed = urlsplit(self.url)
        host = parsed.hostname or "127.0.0.1"
        port = parsed.port or (443 if parsed.scheme == "wss" else 12345)
        path = parsed.path or "/"
        sock = socket.create_connection((host, port), timeout=timeout)
        sock.settimeout(timeout)
        key = base64.b64encode(os.urandom(16)).decode("ascii")
        handshake = (
            f"GET {path} HTTP/1.1\r\n"
            f"Host: {host}:{port}\r\n"
            f"Upgrade: websocket\r\n"
            f"Connection: Upgrade\r\n"
            f"Sec-WebSocket-Key: {key}\r\n"
            f"Sec-WebSocket-Version: 13\r\n\r\n"
        ).encode("ascii")
        sock.sendall(handshake)
        buf = bytearray()
        deadline = time.monotonic() + timeout
        while b"\r\n\r\n" not in buf:
            if time.monotonic() > deadline:
                sock.close()
                raise TimeoutError("Intiface WebSocket handshake timed out")
            chunk = sock.recv(4096)
            if not chunk:
                sock.close()
                raise ConnectionError("Intiface closed connection during handshake")
            buf.extend(chunk)
        header_end = buf.index(b"\r\n\r\n") + 4
        headers_raw = buf[:header_end].decode("ascii", errors="replace")
        status_line = headers_raw.splitlines()[0] if headers_raw else ""
        if "101" not in status_line:
            sock.close()
            raise ConnectionError(f"Unexpected Intiface HTTP response: {status_line}")
        expected_accept = base64.b64encode(hashlib.sha1((key + _WS_GUID).encode("ascii")).digest()).decode("ascii")
        if expected_accept not in headers_raw:
            sock.close()
            raise ConnectionError("Invalid Intiface WebSocket accept key")
        self.sock = sock
        self.sock.settimeout(0.15)
        self.send_json([
            {"RequestServerInfo": {"Id": self._next_msg_id(), "ClientName": "Vector 1A", "MessageVersion": 3}},
        ])
        self.drain_events(wait_seconds=0.35)
        self.send_json([
            {"RequestDeviceList": {"Id": self._next_msg_id()}},
            {"StartScanning": {"Id": self._next_msg_id()}},
        ])
        self.drain_events(wait_seconds=0.35)

    def send_json(self, messages: list[dict]) -> None:
        raw = json.dumps(messages, separators=(",", ":")).encode("utf-8")
        frame = encode_ws_client_frame(raw, opcode=0x1)
        with self._lock:
            if self.sock is None:
                raise ConnectionError("Intiface socket not connected")
            self.sock.sendall(frame)

    def drain_events(self, wait_seconds: float = 0.0) -> None:
        deadline = time.monotonic() + max(0.0, wait_seconds)
        while True:
            if self.sock is None:
                return
            try:
                opcode, payload = decode_ws_server_frame(self.sock)
            except socket.timeout:
                if time.monotonic() >= deadline:
                    return
                continue
            except OSError:
                raise
            if opcode == 0x8:  # Close
                raise ConnectionError("Intiface server closed session")
            if opcode == 0x9:  # Ping
                with self._lock:
                    if self.sock is not None:
                        self.sock.sendall(encode_ws_client_frame(payload, opcode=0xA))
                continue
            if opcode != 0x1:
                continue
            try:
                items = json.loads(payload.decode("utf-8"))
            except ValueError:
                continue
            if not isinstance(items, list):
                continue
            for item in items:
                if not isinstance(item, dict):
                    continue
                if "ServerInfo" in item:
                    self.server_name = str(item["ServerInfo"].get("ServerName") or "Intiface")
                elif "DeviceList" in item:
                    self.devices.clear()
                    for d in item["DeviceList"].get("Devices") or ():
                        parsed = parse_buttplug_device(d)
                        if parsed is not None:
                            self.devices[parsed["index"]] = parsed
                elif "DeviceAdded" in item:
                    parsed = parse_buttplug_device(item["DeviceAdded"])
                    if parsed is not None:
                        self.devices[parsed["index"]] = parsed
                elif "DeviceRemoved" in item:
                    idx = item["DeviceRemoved"].get("DeviceIndex")
                    if idx is not None:
                        self.devices.pop(int(idx), None)
            if time.monotonic() >= deadline:
                return

    def send_output(self, dev: dict, speed: float, twirl: float, clockwise: bool) -> None:
        msgs = []
        if dev["has_vibrate"]:
            msgs.append({
                "ScalarCmd": {
                    "Id": self._next_msg_id(),
                    "DeviceIndex": dev["index"],
                    "Scalars": [
                        {"Index": idx, "Scalar": round(speed, 4), "ActuatorType": "Vibrate"}
                        for idx in dev["vibrate_indices"]
                    ],
                }
            })
        if dev["has_rotate"]:
            msgs.append({
                "RotateCmd": {
                    "Id": self._next_msg_id(),
                    "DeviceIndex": dev["index"],
                    "Rotations": [
                        {"Index": idx, "Speed": round(twirl, 4), "Clockwise": bool(clockwise)}
                        for idx in dev["rotate_indices"]
                    ],
                }
            })
        if msgs:
            self.send_json(msgs)

    def stop_device(self, dev: dict | None) -> None:
        if dev is None:
            self.send_json([{"StopAllDevices": {"Id": self._next_msg_id()}}])
        else:
            self.send_output(dev, 0.0, 0.0, True)
            self.send_json([{"StopDeviceCmd": {"Id": self._next_msg_id(), "DeviceIndex": dev["index"]}}])

    def close(self, stop_dev: dict | None = None) -> None:
        sock = self.sock
        if sock is not None:
            if stop_dev is not None:
                try:
                    self.stop_device(stop_dev)
                except Exception:
                    pass
            try:
                sock.sendall(encode_ws_client_frame(b"", opcode=0x8))
            except Exception:
                pass
            try:
                sock.close()
            except Exception:
                pass
        self.sock = None


class MotorbunnyOutput:
    """Thread-safe Motorbunny (Speed+Twirl) and Lovense Wand (Speed) output driver."""

    def __init__(self, clock=time.monotonic):
        self.clock = clock
        self._lock = threading.RLock()
        self._thread: threading.Thread | None = None
        self._stop_event = threading.Event()
        self._backend = BACKEND_AUTO
        self._ble_filter = BLE_FILTER_AUTO
        self._intiface_url = "ws://127.0.0.1:12345"
        self._preferred_device = ""

        self._connected = False
        self._active_backend = ""
        self._device_name = ""
        self._has_vibrate = False
        self._has_rotate = False
        self._status = "Disconnected"
        self._error = ""
        self._devices: list[str] = []

        self._target_speed = 0.0
        self._target_twirl = 0.0
        self._target_clockwise = True
        self._last_sent = (-1.0, -1.0, None)
        self._last_send_time = -1e9
        self._zero_requested = False

    def configure(
        self,
        *,
        backend: str | None = None,
        intiface_url: str | None = None,
        ble_filter: str | None = None,
        preferred_device: str | None = None,
    ) -> None:
        with self._lock:
            if backend is not None:
                if backend not in BACKENDS:
                    raise ValueError(f"backend must be one of {BACKENDS}")
                self._backend = backend
            if intiface_url is not None:
                url = str(intiface_url).strip() or "ws://127.0.0.1:12345"
                if not (url.startswith("ws://") or url.startswith("wss://")):
                    url = "ws://" + url
                self._intiface_url = url
            if ble_filter is not None:
                if ble_filter not in BLE_FILTERS:
                    raise ValueError(f"ble_filter must be one of {BLE_FILTERS}")
                self._ble_filter = ble_filter
            if preferred_device is not None:
                self._preferred_device = str(preferred_device).strip()

    def set_targets(self, speed: float, twirl: float, clockwise: bool = True) -> None:
        s = min(1.0, max(0.0, float(speed)))
        t = min(1.0, max(0.0, float(twirl)))
        cw = bool(clockwise)
        with self._lock:
            self._target_speed = s
            self._target_twirl = t
            self._target_clockwise = cw
            if s <= 0.004 and t <= 0.004:
                self._zero_requested = True

    def stop(self) -> None:
        with self._lock:
            self._target_speed = 0.0
            self._target_twirl = 0.0
            self._zero_requested = True

    def connect(self) -> None:
        with self._lock:
            if self._thread is not None and self._thread.is_alive():
                return
            self._stop_event.clear()
            self._error = ""
            self._status = "Connecting…"
            self._last_sent = (-1.0, -1.0, None)
            self._thread = threading.Thread(target=self._run, name="motorbunny-io", daemon=True)
            self._thread.start()

    def disconnect(self) -> None:
        self.stop()
        self._stop_event.set()
        thread = self._thread
        if thread is not None and thread.is_alive() and thread is not threading.current_thread():
            thread.join(timeout=2.5)
        with self._lock:
            self._connected = False
            self._active_backend = ""
            self._device_name = ""
            self._has_vibrate = False
            self._has_rotate = False
            self._status = "Disconnected"

    def close(self, stop: bool = True) -> None:
        if stop:
            self.stop()
        self.disconnect()

    def snapshot(self) -> dict:
        with self._lock:
            caps = (
                "Speed + Twirl" if (self._has_vibrate and self._has_rotate) else
                "Speed only" if self._has_vibrate else
                "Twirl only" if self._has_rotate else "—"
            )
            return {
                "connected": self._connected,
                "busy": self._thread is not None and self._thread.is_alive(),
                "backend": self._backend,
                "active_backend": self._active_backend,
                "intiface_url": self._intiface_url,
                "ble_filter": self._ble_filter,
                "preferred_device": self._preferred_device,
                "device_name": self._device_name,
                "has_vibrate": self._has_vibrate,
                "has_rotate": self._has_rotate,
                "capabilities": caps,
                "status": self._status,
                "error": self._error,
                "devices": list(self._devices),
                "last_speed": self._target_speed,
                "last_twirl": self._target_twirl,
                "last_clockwise": self._target_clockwise,
            }

    def _run(self) -> None:
        try:
            with self._lock:
                mode = self._backend
                url = self._intiface_url
                ble_filter = self._ble_filter
            if mode in (BACKEND_INTIFACE, BACKEND_AUTO):
                if self._run_intiface(url):
                    return
                if mode == BACKEND_INTIFACE:
                    return
            if self._stop_event.is_set():
                return
            self._run_ble(ble_filter)
        finally:
            with self._lock:
                self._connected = False
                if not self._error and not self._stop_event.is_set():
                    self._status = "Disconnected"

    def _run_intiface(self, url: str) -> bool:
        with self._lock:
            self._status = f"Connecting to Intiface ({url})…"
        client = _IntifaceConnection(url)
        try:
            client.connect(timeout=1.5)
        except Exception as exc:
            with self._lock:
                if self._backend == BACKEND_INTIFACE:
                    self._error = f"Intiface connection failed: {exc}"
                    self._status = "Disconnected"
                else:
                    self._status = "Intiface unavailable; trying direct BLE…"
            return False

        dev: dict | None = None
        try:
            with self._lock:
                self._active_backend = BACKEND_INTIFACE
                self._status = "Waiting for device in Intiface Central…"
            while not self._stop_event.is_set():
                client.drain_events(wait_seconds=0.0)
                with self._lock:
                    pref = self._preferred_device
                    self._devices = [d["name"] for d in client.devices.values()]
                chosen = pick_buttplug_device(client.devices, pref)
                if chosen is not None and chosen != dev:
                    dev = chosen
                    with self._lock:
                        self._connected = True
                        self._device_name = dev["name"]
                        self._has_vibrate = dev["has_vibrate"]
                        self._has_rotate = dev["has_rotate"]
                        caps = "Speed + Twirl" if (dev["has_vibrate"] and dev["has_rotate"]) else "Speed only"
                        self._status = f"Intiface: {dev['name']} ({caps})"
                        self._error = ""
                        self._last_sent = (-1.0, -1.0, None)
                elif chosen is None and dev is not None:
                    dev = None
                    with self._lock:
                        self._connected = False
                        self._device_name = ""
                        self._has_vibrate = False
                        self._has_rotate = False
                        self._status = "Waiting for device in Intiface Central…"
                if dev is not None:
                    now = self.clock()
                    with self._lock:
                        speed = self._target_speed
                        twirl = self._target_twirl
                        cw = self._target_clockwise
                        zero_req = self._zero_requested
                        last = self._last_sent
                        dt = now - self._last_send_time
                    changed = (
                        abs(speed - last[0]) >= 0.004
                        or abs(twirl - last[1]) >= 0.004
                        or cw != last[2]
                        or zero_req
                    )
                    if changed and (zero_req or dt >= MIN_SEND_INTERVAL):
                        if zero_req and speed <= 0.004 and twirl <= 0.004:
                            client.stop_device(dev)
                        else:
                            client.send_output(dev, speed, twirl, cw)
                        with self._lock:
                            self._last_sent = (speed, twirl, cw)
                            self._last_send_time = now
                            self._zero_requested = False
                time.sleep(0.02)
            return True
        except Exception as exc:
            with self._lock:
                self._error = f"Intiface error: {exc}"
                self._status = "Disconnected"
            return True
        finally:
            client.close(stop_dev=dev)

    def _run_ble(self, ble_filter: str) -> None:
        try:
            from bleak import BleakClient, BleakScanner
        except ImportError as exc:
            with self._lock:
                self._error = f"Bluetooth library unavailable: {exc}"
                self._status = "Disconnected"
            return

        async def session() -> None:
            with self._lock:
                self._status = "Scanning Bluetooth LE for Motorbunny / Lovense…"
            devices = await BleakScanner.discover(timeout=5.0, return_adv=True)
            match_kind = None
            target_dev = None
            target_name = ""
            for device, adv in devices.values():
                name = (adv.local_name or device.name or "").strip()
                uuids = {u.lower() for u in (getattr(adv, "service_uuids", None) or ())}
                is_mb = is_motorbunny_ble_name(name) or MOTORBUNNY_SERVICE in uuids
                is_lvs = is_lovense_ble_name(name) or any(LOVENSE_UART_RE.match(u) for u in uuids)
                if ble_filter == BLE_FILTER_MOTORBUNNY and not is_mb:
                    continue
                if ble_filter == BLE_FILTER_LOVENSE and not is_lvs:
                    continue
                if is_mb:
                    match_kind = "motorbunny"
                    target_dev = device
                    target_name = name or "Motorbunny"
                    break
                if is_lvs and target_dev is None:
                    match_kind = "lovense"
                    target_dev = device
                    target_name = name or "Lovense Wand"
            if target_dev is None:
                with self._lock:
                    self._error = "No Motorbunny or Lovense BLE device found."
                    self._status = "Disconnected"
                return

            with self._lock:
                self._status = f"Connecting BLE to {target_name}…"

            async with BleakClient(target_dev, timeout=10.0) as client:
                write_char = None
                if match_kind == "motorbunny":
                    for svc in client.services:
                        for ch in svc.characteristics:
                            if ch.uuid.lower() == MOTORBUNNY_CHAR:
                                write_char = ch.uuid
                                break
                        if write_char is not None:
                            break
                    if write_char is None:
                        write_char = MOTORBUNNY_CHAR
                else:
                    for svc in client.services:
                        for ch in svc.characteristics:
                            u = ch.uuid.lower()
                            if LOVENSE_TX_RE.match(u) or ("write" in (ch.properties or ()) or "write-without-response" in (ch.properties or ())):
                                if LOVENSE_TX_RE.match(u):
                                    write_char = ch.uuid
                                    break
                        if write_char is not None:
                            break
                    if write_char is None:
                        for svc in client.services:
                            if LOVENSE_UART_RE.match(svc.uuid.lower()):
                                for ch in svc.characteristics:
                                    props = set(ch.properties or ())
                                    if "write" in props or "write-without-response" in props:
                                        write_char = ch.uuid
                                        break
                if write_char is None:
                    raise RuntimeError(f"TX characteristic missing on {target_name}")

                has_rotate = match_kind == "motorbunny"
                with self._lock:
                    self._connected = True
                    self._active_backend = BACKEND_BLE
                    self._device_name = target_name
                    self._has_vibrate = True
                    self._has_rotate = has_rotate
                    self._devices = [target_name]
                    self._status = f"BLE: {target_name} ({'Speed + Twirl' if has_rotate else 'Speed only'})"
                    self._error = ""
                    self._last_sent = (-1.0, -1.0, None)

                try:
                    while not self._stop_event.is_set() and client.is_connected:
                        now = self.clock()
                        with self._lock:
                            speed = self._target_speed
                            twirl = self._target_twirl
                            cw = self._target_clockwise
                            zero_req = self._zero_requested
                            last = self._last_sent
                            dt = now - self._last_send_time
                        if zero_req or dt >= MIN_SEND_INTERVAL:
                            if match_kind == "motorbunny":
                                if zero_req or abs(speed - last[0]) >= 0.004:
                                    await client.write_gatt_char(write_char, motorbunny_vibrate_packet(speed), response=False)
                                if zero_req or abs(twirl - last[1]) >= 0.004 or cw != last[2]:
                                    await client.write_gatt_char(write_char, motorbunny_rotate_packet(twirl, cw), response=False)
                            else:
                                cmd = lovense_vibrate_command(speed)
                                prev_cmd = lovense_vibrate_command(max(0.0, last[0])) if last[0] >= 0 else b""
                                if zero_req or cmd != prev_cmd:
                                    await client.write_gatt_char(write_char, cmd, response=False)
                            with self._lock:
                                self._last_sent = (speed, twirl, cw)
                                self._last_send_time = now
                                self._zero_requested = False
                        await asyncio.sleep(0.02)
                finally:
                    try:
                        if match_kind == "motorbunny":
                            await client.write_gatt_char(write_char, motorbunny_vibrate_packet(0.0), response=False)
                            await client.write_gatt_char(write_char, motorbunny_rotate_packet(0.0, True), response=False)
                        else:
                            await client.write_gatt_char(write_char, lovense_vibrate_command(0.0), response=False)
                    except Exception:
                        pass

        try:
            asyncio.run(session())
        except Exception as exc:
            with self._lock:
                self._error = f"Bluetooth error: {exc}"
                self._status = "Disconnected"
