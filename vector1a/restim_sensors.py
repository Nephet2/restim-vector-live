"""ReStim built-in Sensor WebSocket client (IMU + AS5311) and optional Volume Curves for Vector 1A.

Connects with zero external dependencies (pure Python stdlib RFC 6455 WebSocket) to:
  - ws://127.0.0.1:12355/sensors/imu     (104 Hz 6-axis acc_x/y/z m/s^2, gyr_x/y/z rad/s)
  - ws://127.0.0.1:12355/sensors/as5311  (FOC-Stim V4 AS5311 position/diameter readings)

Computes drift-free hip-thrust velocity (mm/s), displacement (mm), tilt angle (deg), and
motion score from the 104 Hz IMU stream, exposes snapshots for Vector's /v1/state & Gwendolyn,
and provides optional PressureControl-compatible volume curves that combine into CombinedControl.
"""
from __future__ import annotations

import base64
import collections
import json
import math
import os
from pathlib import Path
import socket
import struct
import threading
import time
from typing import Any

from .pressure_control import CurveLoop, DEFAULTS, PressureControl, _is_positive_curve, loop_settings

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 12355
STALE_SECONDS = 1.5
HISTORY_LEN = 240  # ~24 s at 10 Hz summary cadence

IMU_DEFAULTS = dict(
    DEFAULTS,
    volume_mode="curve",
    stroke_mode="curve",
    vol_civ_low=10.0,
    vol_civ_high=120.0,
    vol_average=0.5,
    vol_hold=2.0,
    vol_recovery=2.0,
    vol_deadband=3.0,
    vol_min=40.0,
    vol_track=0.0,
)

AS5311_DEFAULTS = dict(
    DEFAULTS,
    volume_mode="curve",
    stroke_mode="curve",
    vol_civ_low=0.0,
    vol_civ_high=100.0,
    vol_average=0.5,
    vol_hold=3.0,
    vol_recovery=2.0,
    vol_deadband=2.0,
    vol_min=40.0,
    vol_track=0.0,
)


def _ws_read_frames(host: str, port: int, path: str, stop_event: threading.Event, on_message, on_status) -> None:
    """Minimal stdlib RFC 6455 WebSocket reader with clean auto-reconnect."""
    while not stop_event.is_set():
        sock = None
        try:
            on_status("Connecting…", False)
            sock = socket.create_connection((host, port), timeout=2.0)
            key = base64.b64encode(os.urandom(16)).decode("ascii")
            req = (
                f"GET {path} HTTP/1.1\r\n"
                f"Host: {host}:{port}\r\n"
                f"Upgrade: websocket\r\n"
                f"Connection: Upgrade\r\n"
                f"Sec-WebSocket-Key: {key}\r\n"
                f"Sec-WebSocket-Version: 13\r\n\r\n"
            )
            sock.sendall(req.encode("ascii"))
            sock.settimeout(1.0)
            resp = b""
            while b"\r\n\r\n" not in resp and not stop_event.is_set():
                chunk = sock.recv(4096)
                if not chunk:
                    raise ConnectionError("EOF during WS handshake")
                resp += chunk
            head, rest = resp.split(b"\r\n\r\n", 1)
            status_line = head.decode("utf-8", errors="replace").splitlines()[0]
            if "101" not in status_line:
                raise ConnectionError(f"WS handshake rejected: {status_line}")
            on_status("Connected (waiting for data)", True)
            buf = bytearray(rest)
            while not stop_event.is_set():
                try:
                    if len(buf) < 2:
                        chunk = sock.recv(4096)
                        if not chunk:
                            break
                        buf.extend(chunk)
                    if len(buf) < 2:
                        continue
                    b1, b2 = buf[0], buf[1]
                    masked = bool(b2 & 0x80)
                    length = b2 & 0x7F
                    idx = 2
                    if length == 126:
                        while len(buf) < 4:
                            chunk = sock.recv(4096)
                            if not chunk:
                                raise ConnectionError("EOF")
                            buf.extend(chunk)
                        length = struct.unpack("!H", buf[2:4])[0]
                        idx = 4
                    elif length == 127:
                        while len(buf) < 10:
                            chunk = sock.recv(4096)
                            if not chunk:
                                raise ConnectionError("EOF")
                            buf.extend(chunk)
                        length = struct.unpack("!Q", buf[2:10])[0]
                        idx = 10
                    mask = b""
                    if masked:
                        while len(buf) < idx + 4:
                            chunk = sock.recv(4096)
                            if not chunk:
                                raise ConnectionError("EOF")
                            buf.extend(chunk)
                        mask = bytes(buf[idx : idx + 4])
                        idx += 4
                    while len(buf) < idx + length:
                        chunk = sock.recv(4096)
                        if not chunk:
                            raise ConnectionError("EOF")
                        buf.extend(chunk)
                    payload = bytes(buf[idx : idx + length])
                    del buf[: idx + length]
                    if masked:
                        payload = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
                    opcode = b1 & 0x0F
                    if opcode == 8:  # Close
                        break
                    if opcode == 9:  # Ping -> Pong
                        sock.sendall(bytes([0x8A, 0x80, 0, 0, 0, 0]))
                        continue
                    if opcode in (1, 2):
                        on_message(payload)
                except socket.timeout:
                    continue
        except Exception as exc:
            on_status(f"Offline ({type(exc).__name__})", False)
        finally:
            if sock is not None:
                try:
                    sock.close()
                except Exception:
                    pass
        if not stop_event.is_set():
            stop_event.wait(2.5)


class RestimImuSensor:
    """104 Hz 6-axis IMU reader from ws://127.0.0.1:12355/sensors/imu."""

    def __init__(self, host: str = DEFAULT_HOST, port: int = DEFAULT_PORT, clock=time.monotonic) -> None:
        self.host = host
        self.port = int(port)
        self.clock = clock
        self.lock = threading.Lock()
        self.stop_event = threading.Event()
        self.thread: threading.Thread | None = None
        self.status = "Disconnected"
        self.connected = False
        self.last_reading: float | None = None
        self.count = 0
        # Gravity-estimation & leaky velocity/position filters (m/s^2 -> mm/s -> mm)
        self._gx = self._gy = self._gz = 0.0
        self._gravity_init = False
        self._vel_mm_s = 0.0
        self._pos_mm = 0.0
        self._speed_ema = 0.0
        self._tilt_deg = 0.0
        self._raw_acc = (0.0, 0.0, 0.0)
        self._raw_gyr = (0.0, 0.0, 0.0)
        self.history: collections.deque = collections.deque(maxlen=HISTORY_LEN)
        self._last_hist_t = 0.0

    def connect(self) -> None:
        if self.thread is not None and self.thread.is_alive():
            return
        self.stop_event.clear()
        self.thread = threading.Thread(
            target=_ws_read_frames,
            args=(self.host, self.port, "/sensors/imu", self.stop_event, self._on_payload, self._on_status),
            daemon=True,
            name="RestimImuWS",
        )
        self.thread.start()

    def disconnect(self) -> None:
        self.stop_event.set()
        with self.lock:
            self.connected = False
            self.status = "Disconnected"

    def _on_status(self, msg: str, ok: bool) -> None:
        with self.lock:
            self.status = msg
            self.connected = ok

    def ingest(self, data: dict[str, Any], now: float | None = None) -> None:
        """Process one decoded IMU JSON packet (public for unit tests)."""
        t = self.clock() if now is None else float(now)
        sr = max(10.0, float(data.get("samplerate") or 104.0))
        dt = 1.0 / sr
        ax = float(data.get("acc_x", 0.0))
        ay = float(data.get("acc_y", 0.0))
        az = float(data.get("acc_z", 0.0))
        gx = float(data.get("gyr_x", 0.0))
        gy = float(data.get("gyr_y", 0.0))
        gz = float(data.get("gyr_z", 0.0))

        with self.lock:
            if not self._gravity_init:
                self._gx, self._gy, self._gz = ax, ay, az
                self._gravity_init = True
            else:
                alpha_g = min(0.25, dt / 0.35)
                self._gx += alpha_g * (ax - self._gx)
                self._gy += alpha_g * (ay - self._gy)
                self._gz += alpha_g * (az - self._gz)

            # Linear acceleration (m/s^2) with gravity removed
            lx = ax - self._gx
            ly = ay - self._gy
            lz = az - self._gz
            # Project onto Z (hip-thrust axis) and compute total linear magnitude
            lin_z_mm_s2 = lz * 1000.0
            lin_mag_mm_s2 = math.sqrt(lx * lx + ly * ly + lz * lz) * 1000.0
            # Leaky integration -> drift-free velocity (mm/s) and position (mm)
            decay = math.exp(-dt / 0.45)
            self._vel_mm_s = self._vel_mm_s * decay + lin_z_mm_s2 * dt
            self._pos_mm = self._pos_mm * decay + self._vel_mm_s * dt
            # Smoothed speed magnitude (mm/s) combining linear + gyro motion
            gyr_mag = math.sqrt(gx * gx + gy * gy + gz * gz)
            inst_speed = abs(self._vel_mm_s) + min(120.0, lin_mag_mm_s2 * 0.015) + gyr_mag * 25.0
            self._speed_ema = self._speed_ema * 0.90 + inst_speed * 0.10

            gmag = math.sqrt(self._gx * self._gx + self._gy * self._gy + self._gz * self._gz)
            if gmag > 1e-3:
                self._tilt_deg = math.degrees(math.acos(max(-1.0, min(1.0, -self._gz / gmag))))

            self._raw_acc = (ax, ay, az)
            self._raw_gyr = (gx, gy, gz)
            self.last_reading = t
            self.count += 1
            self.connected = True
            self.status = "Streaming"
            if t - self._last_hist_t >= 0.1:
                self._last_hist_t = t
                self.history.append((t, round(self._pos_mm, 2), round(self._speed_ema, 1), round(self._tilt_deg, 1)))

    def _on_payload(self, raw: bytes) -> None:
        try:
            data = json.loads(raw.decode("utf-8", errors="ignore"))
            if isinstance(data, dict) and ("acc_x" in data or "acc_z" in data):
                self.ingest(data)
        except Exception:
            pass

    def snapshot(self) -> dict[str, Any]:
        with self.lock:
            age = None if self.last_reading is None else max(0.0, self.clock() - self.last_reading)
            fresh = self.connected and age is not None and age <= STALE_SECONDS
            return {
                "status": self.status,
                "connected": self.connected,
                "fresh": fresh,
                "readings": self.count,
                "position_mm": round(self._pos_mm, 1) if fresh else None,
                "velocity_mm_s": round(self._speed_ema, 1) if fresh else None,
                "tilt_deg": round(self._tilt_deg, 1) if fresh else None,
                "pressure_kpa": round(self._speed_ema, 1) if fresh else None,  # PressureControl drive value
            }


class RestimAs5311Sensor:
    """AS5311 magnetic position/diameter sensor reader from ws://127.0.0.1:12355/sensors/as5311."""

    def __init__(self, host: str = DEFAULT_HOST, port: int = DEFAULT_PORT, clock=time.monotonic) -> None:
        self.host = host
        self.port = int(port)
        self.clock = clock
        self.lock = threading.Lock()
        self.stop_event = threading.Event()
        self.thread: threading.Thread | None = None
        self.status = "Disconnected"
        self.connected = False
        self.last_reading: float | None = None
        self.count = 0
        self._value: float | None = None
        self.history: collections.deque = collections.deque(maxlen=HISTORY_LEN)
        self._last_hist_t = 0.0

    def connect(self) -> None:
        if self.thread is not None and self.thread.is_alive():
            return
        self.stop_event.clear()
        self.thread = threading.Thread(
            target=_ws_read_frames,
            args=(self.host, self.port, "/sensors/as5311", self.stop_event, self._on_payload, self._on_status),
            daemon=True,
            name="RestimAs5311WS",
        )
        self.thread.start()

    def disconnect(self) -> None:
        self.stop_event.set()
        with self.lock:
            self.connected = False
            self.status = "Disconnected"

    def _on_status(self, msg: str, ok: bool) -> None:
        with self.lock:
            self.status = msg
            self.connected = ok

    def ingest(self, data: dict[str, Any], now: float | None = None) -> None:
        t = self.clock() if now is None else float(now)
        val = None
        for key in ("position", "value", "as5311", "diameter", "reading", "distance"):
            if key in data and isinstance(data[key], (int, float)):
                val = float(data[key])
                break
        if val is None:
            for k, v in data.items():
                if k != "samplerate" and isinstance(v, (int, float)):
                    val = float(v)
                    break
        if val is None:
            return
        with self.lock:
            self._value = val
            self.last_reading = t
            self.count += 1
            self.connected = True
            self.status = "Streaming"
            if t - self._last_hist_t >= 0.1:
                self._last_hist_t = t
                self.history.append((t, round(val, 2)))

    def _on_payload(self, raw: bytes) -> None:
        try:
            data = json.loads(raw.decode("utf-8", errors="ignore"))
            if isinstance(data, dict):
                self.ingest(data)
        except Exception:
            pass

    def snapshot(self) -> dict[str, Any]:
        with self.lock:
            age = None if self.last_reading is None else max(0.0, self.clock() - self.last_reading)
            fresh = self.connected and age is not None and age <= STALE_SECONDS
            v = round(self._value, 2) if (fresh and self._value is not None) else None
            return {
                "status": self.status,
                "connected": self.connected,
                "fresh": fresh,
                "readings": self.count,
                "value": v,
                "pressure_kpa": v,  # PressureControl drive value
            }


class RestimSensorVolumeControl(PressureControl):
    """Optional PressureControl curve driven by ReStim IMU speed (mm/s) or AS5311 reading."""

    def __init__(self, sensor, defaults: dict[str, Any], path: Path, label: str, clock=None) -> None:
        self._defaults = dict(defaults)
        self._label = label
        self.conductor = None
        if clock is None:
            super().__init__(sensor, path=path)
        else:
            super().__init__(sensor, clock=clock, path=path)
        if self.settings.get("volume_mode") != "curve":
            self.settings = self.validate({})
        self.motion_mode = str(self.settings.get("motion_mode") or "neutral")

    def validate(self, data):
        merged = dict(self._defaults)
        merged.update(data or {})
        merged["stroke_mode"] = merged["volume_mode"] = "curve"
        mm = str(merged.get("motion_mode") or "neutral")
        out = PressureControl.validate(merged)
        out["motion_mode"] = mm
        return out

    def set_motion_mode(self, mode):
        from .motion_control import MOTION_MODE_PRESETS
        key = str(mode or "").strip().lower()
        aliases = {
            "green": "thrust_reward", "green_light": "thrust_reward", "thrust": "thrust_reward",
            "thrust_reward": "thrust_reward", "reward": "thrust_reward",
            "red": "punish_motion", "red_light": "punish_motion", "punish": "punish_motion",
            "still": "punish_motion", "hold_still": "punish_motion", "freeze": "punish_motion",
            "amber": "neutral", "yellow": "neutral", "flat": "neutral", "normal": "neutral",
        }
        key = aliases.get(key, key)
        preset = MOTION_MODE_PRESETS.get(key)
        if not preset:
            raise ValueError(f"Unknown motion mode: {mode!r}")
        with self.lock:
            self.settings["vol_min"] = 0.0
            self.settings["vol_curve"] = {
                "points": [list(pt) for pt in preset["vol_curve"]["points"]],
                "interpolation": preset["vol_curve"]["interpolation"],
            }
            self.settings["motion_mode"] = key
            self.settings = self.validate(self.settings)
            self.motion_mode = key
            now = self.clock()
            if self.enabled:
                pos_pri = _is_positive_curve(self.settings["vol_curve"])
                self.volume_loop.reset(now, reference=0.0 if pos_pri else 1.0)
                self.volume_loop.value = CurveLoop.curve_value(loop_settings(self.settings, "vol"), 0.0)
                self.current = self.volume_loop.value
            self.save()
        return {"motion_mode": key, "label": preset["label"], "narration_cue": preset["narration_cue"]}

    def snapshot(self):
        snap = super().snapshot()
        snap["device_label"] = self._label
        snap["motion_mode"] = str(getattr(self, "motion_mode", "neutral"))
        return snap

    def show(self, parent, stop_output):
        if self.window is not None and self.window.winfo_exists():
            self.window.lift()
            return
        from .motion_window import show
        show(self, parent, stop_output, device_kind="imu")

    def _update(self):
        if not self.active:
            return
        snap = self.sensor.snapshot()
        if not snap.get("fresh"):
            self.fault = f"{self._label} disconnected or readings stale. Output is held at zero."
            return
        if self.conductor is not None:
            self.conductor.tick(self.clock())

    def target(self):
        base = super().target()
        if self.enabled and not self.fault and self.motion_mode == "thrust_reward" and self.conductor is not None:
            sync_factor = self.conductor.thrust_reward_volume_factor()
            if sync_factor < 1.0:
                return min(base, sync_factor)
        return base


class RestimSensorsHub:
    """Owns ReStim IMU + AS5311 WebSocket clients and their optional Volume Curves."""

    def __init__(self, host: str = DEFAULT_HOST, port: int = DEFAULT_PORT, base_dir: Path | None = None) -> None:
        bdir = Path(base_dir) if base_dir else Path(__file__).resolve().parent
        self.imu = RestimImuSensor(host=host, port=port)
        self.as5311 = RestimAs5311Sensor(host=host, port=port)
        self.imu_control = RestimSensorVolumeControl(self.imu, IMU_DEFAULTS, bdir / "restim-imu-curves.json", "ReStim IMU")
        self.as5311_control = RestimSensorVolumeControl(self.as5311, AS5311_DEFAULTS, bdir / "restim-as5311-curves.json", "ReStim AS5311")

    def connect_all(self) -> None:
        self.imu.connect()
        self.as5311.connect()

    def close(self) -> None:
        self.imu.disconnect()
        self.as5311.disconnect()

    def snapshot(self) -> dict[str, Any]:
        return {
            "imu": self.imu.snapshot(),
            "as5311": self.as5311.snapshot(),
            "imu_vol_enabled": bool(self.imu_control.enabled),
            "as5311_vol_enabled": bool(self.as5311_control.enabled),
        }
