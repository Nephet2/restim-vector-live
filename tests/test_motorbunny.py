from __future__ import annotations

import base64
import hashlib
import json
import socket
import struct
import threading
import time
import tkinter as tk
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import patch

import pytest

from vector1a.app import VectorApp
from vector1a.engine import OutputSample, VectorEngine
from vector1a.motion import MotionMode
from vector1a.motorbunny import (
    BACKEND_INTIFACE,
    MotorbunnyOutput,
    _IntifaceConnection,
    decode_ws_server_frame,
    encode_ws_client_frame,
    is_lovense_ble_name,
    is_motorbunny_ble_name,
    lovense_vibrate_command,
    motorbunny_rotate_packet,
    motorbunny_vibrate_packet,
    parse_buttplug_device,
    pick_buttplug_device,
)
from vector1a.motorbunny_control import MOTOR_CHANNEL_DEFAULTS, MotorbunnyControl
from vector1a.motorbunny_panel import show_motorbunny_panel
from vector1a.pressure_control import PressureControl
from vector1a.pressure_loop import CurveLoop


class _Clock:
    def __init__(self, start: float = 100.0):
        self.t = float(start)

    def __call__(self) -> float:
        return self.t


class _RecordingOutput:
    def __init__(self):
        self.calls: list[tuple[float, float, bool]] = []
        self.stopped = 0

    def set_targets(self, speed: float, twirl: float, clockwise: bool = True) -> None:
        self.calls.append((speed, twirl, clockwise))

    def stop(self) -> None:
        self.stopped += 1

    def snapshot(self) -> dict:
        return {"connected": False, "status": "Mock", "error": ""}


def _server_ws_frame(payload: bytes, opcode: int = 0x1) -> bytes:
    header = bytearray([0x80 | (opcode & 0x0F)])
    length = len(payload)
    if length < 126:
        header.append(length)
    elif length < 65536:
        header.append(126)
        header.extend(struct.pack("!H", length))
    else:
        header.append(127)
        header.extend(struct.pack("!Q", length))
    return bytes(header) + payload


def test_motorbunny_and_lovense_packets_match_spec():
    # Stop packets
    assert motorbunny_vibrate_packet(0.0) == bytes([0xF0, 0x00, 0x00, 0x00, 0x00, 0xEC])
    assert motorbunny_rotate_packet(0.0) == bytes([0xA0, 0x00, 0x00, 0x00, 0x00, 0xEC])

    # Exact 17-byte CRC frame vectors
    vib = motorbunny_vibrate_packet(161 / 255)
    assert len(vib) == 17
    assert vib[0] == 0xFF and vib[-1] == 0xEC
    assert vib[1:15] == bytes([0xA1, 0x14] * 7)
    assert vib[15] == 0xF3

    rot_cw = motorbunny_rotate_packet(62 / 255, clockwise=True)
    assert len(rot_cw) == 17
    assert rot_cw[0] == 0xAF and rot_cw[-1] == 0xEC
    assert rot_cw[1:15] == bytes([0x2A, 0x3E] * 7)
    assert rot_cw[15] == 0xD8

    rot_ccw = motorbunny_rotate_packet(62 / 255, clockwise=False)
    assert rot_ccw[1:15] == bytes([0x29, 0x3E] * 7)

    # Lovense UART vibration scale 0..20
    assert lovense_vibrate_command(0.0) == b"Vibrate:0;"
    assert lovense_vibrate_command(0.5) == b"Vibrate:10;"
    assert lovense_vibrate_command(1.0) == b"Vibrate:20;"

    assert is_motorbunny_ble_name("MB LINK 201")
    assert is_motorbunny_ble_name("MB Controller")
    assert is_lovense_ble_name("LVS-Domi-1234")
    assert not is_motorbunny_ble_name("LVS-Domi-1234")


def test_buttplug_device_parsing_and_preference():
    bunny = parse_buttplug_device({
        "DeviceIndex": 1,
        "DeviceName": "Motorbunny",
        "DeviceMessages": {
            "ScalarCmd": [{"FeatureIndex": 0, "ActuatorType": "Vibrate"}],
            "RotateCmd": [{"FeatureIndex": 0}],
        },
    })
    domi = parse_buttplug_device({
        "DeviceIndex": 2,
        "DeviceName": "Lovense Domi 2",
        "DeviceMessages": {
            "ScalarCmd": [{"FeatureIndex": 0, "ActuatorType": "Vibrate"}],
        },
    })
    assert bunny is not None and bunny["has_vibrate"] and bunny["has_rotate"]
    assert domi is not None and domi["has_vibrate"] and not domi["has_rotate"]

    devices = {1: bunny, 2: domi}
    assert pick_buttplug_device(devices, "")["index"] == 1
    assert pick_buttplug_device(devices, "domi")["index"] == 2


class _MemSock:
    def __init__(self, data: bytes):
        self._buf = memoryview(data)
        self._pos = 0

    def recv(self, size: int) -> bytes:
        chunk = bytes(self._buf[self._pos:self._pos + size])
        self._pos += len(chunk)
        return chunk


def test_websocket_frame_roundtrip_and_intiface_command_routing():
    payload = json.dumps([{"ScalarCmd": {"Id": 7, "DeviceIndex": 2, "Scalars": [{"Index": 0, "Scalar": 0.5, "ActuatorType": "Vibrate"}]}}]).encode()
    encoded = encode_ws_client_frame(payload)
    opcode, decoded = decode_ws_server_frame(_MemSock(encoded))
    assert opcode == 0x1
    assert json.loads(decoded.decode()) == json.loads(payload.decode())

    # Extended 16-bit payload length (>125 bytes)
    long_payload = b"x" * 300
    opcode2, decoded2 = decode_ws_server_frame(_MemSock(encode_ws_client_frame(long_payload)))
    assert opcode2 == 0x1
    assert decoded2 == long_payload


def test_intiface_server_roundtrip_motorbunny_and_domi():
    received: list[dict] = []
    ready = threading.Event()
    # Set once the server has read everything a client sent and the connection is closed.
    # The first client's stop (a zero ScalarCmd) can still be in flight after disconnect()
    # returns; without waiting, it lands in `received` after the Domi check clears it.
    conn_done = threading.Event()
    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server.bind(("127.0.0.1", 0))
    server.listen(1)
    port = server.getsockname()[1]

    def _serve():
        while True:
            try:
                conn, _ = server.accept()
            except OSError:
                break
            with conn:
                req = conn.recv(4096).decode("ascii", errors="replace")
                key_line = [ln for ln in req.splitlines() if ln.lower().startswith("sec-websocket-key:")][0]
                key = key_line.split(":", 1)[1].strip()
                accept = base64.b64encode(hashlib.sha1((key + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").encode()).digest()).decode("ascii")
                conn.sendall((
                    "HTTP/1.1 101 Switching Protocols\r\n"
                    "Upgrade: websocket\r\n"
                    "Connection: Upgrade\r\n"
                    f"Sec-WebSocket-Accept: {accept}\r\n\r\n"
                ).encode("ascii"))
                while True:
                    try:
                        op, body = decode_ws_server_frame(conn)
                    except Exception:
                        break
                    if op == 0x8:
                        break
                    for msg in json.loads(body.decode("utf-8")):
                        received.append(msg)
                        if "RequestServerInfo" in msg:
                            mid = msg["RequestServerInfo"]["Id"]
                            conn.sendall(_server_ws_frame(json.dumps([{"ServerInfo": {"Id": mid, "ServerName": "MockIntiface"}}]).encode()))
                        elif "RequestDeviceList" in msg:
                            mid = msg["RequestDeviceList"]["Id"]
                            conn.sendall(_server_ws_frame(json.dumps([{
                                "DeviceList": {
                                    "Id": mid,
                                    "Devices": [
                                        {
                                            "DeviceIndex": 0,
                                            "DeviceName": "Motorbunny",
                                            "DeviceMessages": {
                                                "ScalarCmd": [{"FeatureIndex": 0, "ActuatorType": "Vibrate"}],
                                                "RotateCmd": [{"FeatureIndex": 0}],
                                            },
                                        },
                                        {
                                            "DeviceIndex": 1,
                                            "DeviceName": "Lovense Domi 2",
                                            "DeviceMessages": {
                                                "ScalarCmd": [{"FeatureIndex": 0, "ActuatorType": "Vibrate"}],
                                            },
                                        },
                                    ],
                                }
                            }]).encode()))
                            ready.set()
            conn_done.set()

    thread = threading.Thread(target=_serve, daemon=True)
    thread.start()
    try:
        out = MotorbunnyOutput()
        out.configure(backend=BACKEND_INTIFACE, intiface_url=f"ws://127.0.0.1:{port}", preferred_device="motorbunny")
        out.set_targets(0.65, 0.40, clockwise=False)
        out.connect()
        assert ready.wait(timeout=2.0)
        deadline = time.monotonic() + 2.0
        while time.monotonic() < deadline:
            if any("ScalarCmd" in m for m in received) and any("RotateCmd" in m for m in received):
                break
            time.sleep(0.02)
        out.disconnect()
        scalars = [m["ScalarCmd"] for m in received if "ScalarCmd" in m]
        rotates = [m["RotateCmd"] for m in received if "RotateCmd" in m]
        assert scalars and rotates
        assert scalars[0]["DeviceIndex"] == 0
        assert rotates[0]["DeviceIndex"] == 0
        assert rotates[0]["Rotations"][0]["Clockwise"] is False

        # Domi 2 (ScalarCmd only): sends vibration without sending RotateCmd
        assert conn_done.wait(timeout=3.0)  # first connection fully drained
        conn_done.clear()
        received.clear()
        ready.clear()
        out2 = MotorbunnyOutput()
        out2.configure(backend=BACKEND_INTIFACE, intiface_url=f"ws://127.0.0.1:{port}", preferred_device="domi")
        out2.set_targets(0.50, 0.80, clockwise=True)
        out2.connect()
        assert ready.wait(timeout=2.0)
        deadline = time.monotonic() + 2.0
        while time.monotonic() < deadline:
            if any("ScalarCmd" in m for m in received):
                break
            time.sleep(0.02)
        out2.disconnect()
        domi_scalars = [m["ScalarCmd"] for m in received if "ScalarCmd" in m]
        domi_rotates = [m["RotateCmd"] for m in received if "RotateCmd" in m]
        assert domi_scalars and domi_scalars[0]["DeviceIndex"] == 1
        assert not domi_rotates
    finally:
        server.close()


def test_motorbunny_control_mix_lag_forecast_damping_and_twirl_direction():
    assert MOTOR_CHANNEL_DEFAULTS["speed"][:5] == ("Ramp level", False, "Speed", False, 50.0)
    assert MOTOR_CHANNEL_DEFAULTS["twirl"][:5] == ("L0 position", False, "Speed", False, 0.0)

    clk = _Clock(10.0)
    out = _RecordingOutput()
    forecasted_calls: list[float] = []

    def _forecast(t: float) -> dict[str, float]:
        forecasted_calls.append(t)
        return {"Ramp level": 0.9, "Speed": 0.9, "L0 position": 0.25}

    ctrl = MotorbunnyControl(out, None, clock=clk, forecast_provider=_forecast)
    ctrl.set_engine_active(True)

    # Zero damping for exact math verification first
    ctrl.configure_channel("speed", damping_seconds=0.0)
    ctrl.configure_channel("twirl", damping_seconds=0.0)

    ctrl.observe_drivers(9.7, {"Ramp level": 0.2, "Speed": 0.4, "L0 position": 0.1})
    ctrl.observe_drivers(10.0, {"Ramp level": 0.8, "Speed": 0.6, "L0 position": 0.9})

    # Default speed mix: 50% Ramp level (0.8) + 50% Speed (0.6) = 0.7
    # Default twirl mix: 100% L0 position = 0.9
    spd, twl, cw = ctrl.tick()
    assert spd == pytest.approx(0.7, abs=1e-4)
    assert twl == pytest.approx(0.9, abs=1e-4)
    assert cw is True

    # Positive lag (+300 ms -> looks at 9.7 s history!)
    ctrl.configure_channel("speed", offset_ms=300.0)
    spd, _, _ = ctrl.tick()
    assert spd == pytest.approx(0.3, abs=1e-4)  # 0.5*0.2 + 0.5*0.4

    # Negative lag (-200 ms -> calls forecast_provider at 10.2 s)
    ctrl.configure_channel("speed", offset_ms=-200.0)
    spd, _, _ = ctrl.tick()
    assert forecasted_calls and forecasted_calls[-1] == pytest.approx(10.2)
    assert spd == pytest.approx(0.9, abs=1e-4)

    # Alternate direction flips clockwise when L0 descends
    ctrl.configure(twirl_direction="alternate")
    ctrl.observe_drivers(10.05, {"Ramp level": 0.8, "Speed": 0.6, "L0 position": 0.7})
    clk.t = 10.05
    _, _, cw = ctrl.tick()
    assert cw is False

    # Damping smooths step changes instead of jumping instantaneously
    ctrl.observe_drivers(10.06, {"Ramp level": 0.2, "Speed": 0.2, "L0 position": 0.7})
    ctrl.configure_channel("speed", offset_ms=0.0, damping_seconds=0.5, primary_invert=False)
    clk.t = 10.06
    spd_damped, _, _ = ctrl.tick()
    assert 0.2 < spd_damped < 0.9

    # Manual test mode overrides Vector drivers even when engine is idle
    ctrl.set_engine_active(False)
    ctrl.configure(source_mode="manual", manual_speed=0.45, manual_twirl=0.25)
    ctrl.configure_channel("speed", damping_seconds=0.0)
    ctrl.configure_channel("twirl", damping_seconds=0.0)
    clk.t = 10.20
    spd_m, twl_m, _ = ctrl.tick()
    assert spd_m == pytest.approx(0.45, abs=1e-4)
    assert twl_m == pytest.approx(0.25, abs=1e-4)

    # Vector idle forces zero output
    ctrl.configure(source_mode="vector")
    clk.t = 10.25
    spd_idle, twl_idle, _ = ctrl.tick()
    assert spd_idle == 0.0 and twl_idle == 0.0


def test_curve_loop_positive_gain_rises_immediately_and_decays_slowly():
    loop = CurveLoop(0.0)
    loop.reset(0.0, reference=0.0)
    settings = {
        "civ_low": 20.0,
        "civ_high": 30.0,
        "average": 0.0,
        "hold": 0.2,
        "recovery": 1.0,
        "deadband": 2.0,
        "min": 0.0,
        "curve": {"points": [[0, 0], [100, 100]], "interpolation": "linear"},
    }

    # Pressure climbs -> immediate rise (28 kPa = 80% of 20..30)
    val1 = loop.advance(0.1, 28.0, settings, enabled=True, fault=False, positive=True)
    assert val1 == pytest.approx(0.8, abs=1e-6)

    # Small dip inside deadband (2% of 10 kPa span = 0.2 kPa -> 27.9) stays latched at peak
    val2 = loop.advance(0.2, 27.9, settings, enabled=True, fault=False, positive=True)
    assert val2 == pytest.approx(0.8, abs=1e-6)

    # Large drop outside deadband holds during hold (0.2s)
    val3 = loop.advance(0.35, 22.0, settings, enabled=True, fault=False, positive=True)
    assert val3 == pytest.approx(0.8, abs=1e-6)

    # Past hold -> slow exponential decay toward 0.2
    val4 = loop.advance(0.75, 22.0, settings, enabled=True, fault=False, positive=True)
    assert 0.2 < val4 < 0.8


def test_pressure_control_mb_speed_and_twirl_modulation_and_fault(tmp_path):
    from tests.test_pressure_stroke import FakeCivet, SETTINGS

    clk = _Clock(10.0)
    civet = FakeCivet()
    pc = PressureControl(civet, clock=clk, path=tmp_path / "civet.json")
    try:
        cfg = dict(
            SETTINGS,
            mb_speed_civ_low=20,
            mb_speed_civ_high=30,
            mb_speed_average=0,
            mb_speed_hold=0.2,
            mb_speed_recovery=1.5,
            mb_speed_deadband=2,
            mb_speed_min=0,
            mb_speed_curve={"points": [[0, 0], [100, 100]], "interpolation": "linear"},
            mb_twirl_civ_low=20,
            mb_twirl_civ_high=30,
            mb_twirl_average=0,
            mb_twirl_hold=0.2,
            mb_twirl_recovery=1.5,
            mb_twirl_deadband=2,
            mb_twirl_min=0,
            mb_twirl_curve={"points": [[0, 0], [100, 100]], "interpolation": "linear"},
        )
        pc.configure(cfg, False, False, mb_speed_enabled=True, mb_twirl_enabled=True)

        # Positive gain: higher pressure -> higher factor immediately
        civet.pressure = 26.0
        civet.sample_time = clk.t
        sf_up = pc.mb_speed_factor()
        tf_up = pc.mb_twirl_factor()
        assert sf_up == pytest.approx(0.6, abs=0.05)
        assert tf_up == pytest.approx(0.6, abs=0.05)

        # Drop pressure: holds for 0.2s, then decays slowly
        clk.t = 10.1
        civet.pressure = 20.0
        civet.sample_time = clk.t
        assert pc.mb_speed_factor() == pytest.approx(0.6, abs=0.05)

        clk.t = 10.8
        civet.sample_time = clk.t
        decayed = pc.mb_speed_factor()
        assert 0.0 < decayed < 0.6

        # Disabled axis returns unmodulated 1.0
        pc.configure(cfg, False, False, mb_speed_enabled=True, mb_twirl_enabled=False)
        assert pc.mb_twirl_factor() == 1.0

        # Faulty/stale sensor resets active modulation to 0.0
        civet.fresh = False
        clk.t = 15.0
        assert pc.mb_speed_factor() == 0.0
    finally:
        pc.close()


def test_engine_drivers_at_forecast_reads_queued_samples():
    sent: list[OutputSample] = []
    clk = _Clock(50.0)
    eng = VectorEngine(sent.append, rate_hz=50, lookahead_seconds=2.0, volume=0.8, clock=clk)
    eng.mode = MotionMode.CIRCULAR
    eng.frequency_ramp_level = 0.6
    eng.resume()
    eng.rebase_input(0.2, 50.0)
    eng.receive_l0(0.8, 0, 50.0)
    eng.step(50.0, 50.0)
    eng.step(50.1, 50.1)
    ahead = eng.drivers_at(52.05)
    assert ahead is not None
    assert set(MOTOR_CHANNEL_DEFAULTS["speed"][:1]) <= set(ahead.keys())
    assert ahead["Ramp level"] == pytest.approx(0.6)
    assert 0.0 <= ahead["Speed"] <= 1.0
    assert 0.0 <= ahead["L0 position"] <= 1.0


def test_app_motorbunny_panel_civet_sync_and_settings_roundtrip(tmp_path):
    settings_box: dict = {}

    def _load():
        return dict(settings_box)

    def _save(doc):
        settings_box.clear()
        settings_box.update(doc)

    root = tk.Tk()
    app = None
    with ExitStack() as guards:
        guards.enter_context(patch.object(root, "after", return_value="disabled"))
        guards.enter_context(patch("vector1a.app.load_settings", side_effect=_load))
        guards.enter_context(patch("vector1a.app.save_settings", side_effect=_save))
        guards.enter_context(patch("vector1a.app.XInputController.start"))
        guards.enter_context(patch("vector1a.app.VectorEngine.start"))
        guards.enter_context(patch("vector1a.app.FunscriptTimeline.request_media_poll"))
        guards.enter_context(patch("vector1a.pressure_control.PressureControl.save"))
        try:
            app = VectorApp(root)
            assert app.pressure_control.motorbunny_control is app.motorbunny_control
            assert app.motorbunny_control.channels["speed"].primary_source == "Ramp level"
            assert app.motorbunny_control.channels["speed"].secondary_source == "Speed"
            assert app.motorbunny_control.channels["speed"].mix_percent == pytest.approx(50.0)
            assert app.motorbunny_control.channels["twirl"].primary_source == "L0 position"
            assert app.motorbunny_control.channels["twirl"].mix_percent == pytest.approx(0.0)

            # Open Motorbunny workbench window
            show_motorbunny_panel(app)
            assert app._motorbunny_panel is not None
            root.update()
            app._motorbunny_panel._refresh()

            # Sync Civet range sliders -> Motorbunny control -> app vars -> settings
            app.motorbunny_control.set_range_bounds("speed", 20.0, 85.0)
            app.motorbunny_control.set_range_bounds("twirl", 10.0, 75.0)
            app._pull_motorbunny_ranges_to_vars()
            assert app.mb_speed_min.get() == pytest.approx(0.20, abs=1e-4)
            assert app.mb_speed_max.get() == pytest.approx(0.85, abs=1e-4)
            assert app.mb_twirl_min.get() == pytest.approx(0.10, abs=1e-4)
            assert app.mb_twirl_max.get() == pytest.approx(0.75, abs=1e-4)

            app.mb_backend.set("intiface")
            app.mb_twirl_direction.set("alternate")
            app._save_settings()
            assert "motorbunny" in settings_box
            assert settings_box["motorbunny"]["mb_backend"] == "intiface"
            assert settings_box["motorbunny"]["mb_twirl_direction"] == "alternate"
            assert settings_box["motorbunny"]["mb_speed_min"] == pytest.approx(0.20, abs=1e-4)

            # Reset and reload settings from persisted dict
            app.mb_backend.set("auto")
            app.mb_twirl_direction.set("cw")
            app._load_settings()
            assert app.mb_backend.get() == "intiface"
            assert app.mb_twirl_direction.get() == "alternate"
            assert app.motorbunny_control.channels["speed"].minimum == pytest.approx(0.20, abs=1e-4)

            # Open Civet window with Bunny Speed & Bunny Twirl tabs
            app.pressure_control.show(root, app.stop)
            root.update()
            app.pressure_control.close()
            app._motorbunny_panel.close()
        finally:
            if app is not None:
                app.motorbunny.close(stop=True)
                app.pressure_control.close()
                app.pawprints.close()
                app.listener.stop()
                app.restim.close()
                app.prostate_restim.close()
                app.handy.close(stop=False)
                app.vacuglide.close()
            root.destroy()
