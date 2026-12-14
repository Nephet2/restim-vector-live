"""Pulse speed curve (P0 as a 0-1 speed), the ReStim P0 range setting, the Howl pulse
range fix, the Director/tablet endpoint and the desktop controls (alpha103 local)."""
import math
import queue
import time
import tkinter as tk
import unittest
from contextlib import ExitStack
from unittest.mock import patch

import pytest

from vector1a.app import VectorApp
from vector1a.director import DirectorRequest, RemoteGuard
from vector1a.pulse_speed import clamp_p0_max, hz_to_p0, speed_curve_hz, speed_to_p0

DT = 0.02


def test_curve_matches_the_fork_gaps():
    # Burst gap = 1 / Hz: 0.5 s, 50 ms, 5 ms.
    assert 1 / speed_curve_hz(0.0) == pytest.approx(0.5)
    assert 1 / speed_curve_hz(0.5) == pytest.approx(0.05)
    assert 1 / speed_curve_hz(1.0) == pytest.approx(0.005)
    assert speed_curve_hz(-1) == speed_curve_hz(0) and speed_curve_hz(2) == speed_curve_hz(1)


def test_p0_mapping_uses_the_restim_range():
    assert speed_to_p0(0.0, 200) == pytest.approx(0.01)
    assert speed_to_p0(0.5, 200) == pytest.approx(0.10)
    assert speed_to_p0(1.0, 200) == pytest.approx(1.0)
    assert speed_to_p0(1.0, 100) == 1.0               # 200 Hz capped at ReStim's 100 Hz max
    assert hz_to_p0(50, 100) == pytest.approx(0.5)
    assert hz_to_p0(50, 200) == pytest.approx(0.25)
    assert clamp_p0_max(5) == 20 and clamp_p0_max(5000) == 1000 and clamp_p0_max("x") == 100


def test_curve_is_monotonic():
    values = [speed_to_p0(i / 50, 200) for i in range(51)]
    assert all(b > a for a, b in zip(values, values[1:]))


def test_tablet_may_toggle_it():
    g = RemoteGuard()
    g.configure(lan_enabled=True, pin="4821", lock_during_session=True)
    assert g.authorize(address="192.168.1.50", method="POST", path="/v1/pulse/speed-curve",
                       pin="4821", now=1) is None


def test_page_has_the_toggle():
    from vector1a.remote_page import REMOTE_PAGE_HTML as html
    assert 'id="speedCurve"' in html
    assert '"/v1/pulse/speed-curve", "enabled"' in html


class PulseSpeedAppTests(unittest.TestCase):
    def setUp(self):
        self.root = tk.Tk()
        self.guards = ExitStack()
        self.addCleanup(self.guards.close)
        for target in ("vector1a.app.XInputController.start",
                       "vector1a.app.VectorEngine.start",
                       "vector1a.app.FunscriptTimeline.request_media_poll",
                       "vector1a.app.save_settings"):
            self.guards.enter_context(patch(target))
        self.guards.enter_context(patch.object(self.root, "after", return_value="disabled"))
        self.guards.enter_context(patch("vector1a.app.load_settings", return_value={}))
        self.guards.enter_context(patch("vector1a.app.messagebox.showerror"))
        self.app = VectorApp(self.root)
        self.addCleanup(self.app.close)
        self.primary = self.guards.enter_context(patch.object(self.app.restim, "send_primary"))
        self.prostate = self.guards.enter_context(
            patch.object(self.app.prostate_restim, "send_prostate"))
        for sender in (self.app.restim_sender, self.app.prostate_sender):
            self.guards.enter_context(patch.object(sender, "submit",
                                                   side_effect=lambda fn, **kw: fn()))
        self.t = time.monotonic()
        self.phase = 0.0

    def call(self, method, path, body=None):
        request = DirectorRequest(method=method, path=path, body=body or {})
        with patch.object(self.app.director_bridge, "get_nowait", side_effect=[request, queue.Empty()]):
            self.app._drain_director_requests()
        return request.status, request.response

    def drive(self, seconds):
        engine = self.app.engine
        for _ in range(int(round(seconds / DT))):
            position = 0.1 + 0.8 * (0.5 - 0.5 * math.cos(self.phase))
            engine.receive_l0(position, 0, self.t)
            engine.step(self.t, self.t)
            self.phase += 2 * math.pi * DT
            self.t += DT

    def run_session(self):
        app = self.app
        app.lookahead.set(0.5)
        self.assertTrue(app.apply_config())
        app.resume()
        app.engine.rebase_input(0.1, self.t)
        self.drive(4.0)
        primary = [c.args[5] for c in self.primary.call_args_list[-60:]]
        prostate = [c.args[4] for c in self.prostate.call_args_list[-60:]]
        return primary, prostate

    def test_defaults_off(self):
        self.assertFalse(self.app.pulse_speed_curve.get())
        self.assertEqual(self.app.restim_p0_max_hz.get(), 100.0)
        self.assertFalse(self.app._output_config.pulse_speed_curve)

    def test_api_toggles_and_sets_range(self):
        status, body = self.call("POST", "/v1/pulse/speed-curve", {"enabled": "on", "p0_max_hz": 200})
        self.assertEqual(status, 200)
        self.assertEqual(body["pulse_speed_curve"], {"enabled": True, "p0_max_hz": 200.0,
                                                     "range_hz": [20.0, 1000.0]})
        self.assertTrue(self.app._output_config.pulse_speed_curve)
        self.assertEqual(self.app._output_config.restim_p0_max_hz, 200.0)
        status, body = self.call("POST", "/v1/pulse/speed-curve", {"enabled": False})
        self.assertEqual(status, 200)
        self.assertFalse(body["pulse_speed_curve"]["enabled"])
        self.assertEqual(self.call("POST", "/v1/pulse/speed-curve", {"enabled": "maybe"})[0], 400)
        self.assertEqual(self.call("POST", "/v1/pulse/speed-curve", {})[0], 400)
        self.assertEqual(self.call("POST", "/v1/pulse/speed-curve", {"p0_max_hz": "lots"})[0], 400)
        self.assertEqual(self.call("POST", "/v1/pulse/speed-curve", {"p0_max_hz": 5})[1]
                         ["pulse_speed_curve"]["p0_max_hz"], 20.0)

    def test_state_and_capabilities(self):
        self.assertIn("pulse_speed_curve", self.call("GET", "/v1/remote/state")[1])
        self.assertIn("pulse_speed_curve", self.call("GET", "/v1/state")[1])
        caps = self.call("GET", "/v1/capabilities")[1]
        self.assertEqual(caps["commands"]["pulse_speed_curve"]["endpoint"], "/v1/pulse/speed-curve")

    def test_curve_reshapes_primary_and_prostate_p0(self):
        off_primary, off_prostate = self.run_session()
        self.primary.reset_mock()
        self.prostate.reset_mock()
        self.app.restim_p0_max_hz.set(200)
        self.app.pulse_speed_curve.set(True)
        self.phase = 0.0
        on_primary, on_prostate = self.run_session()
        self.assertTrue(on_primary and on_prostate)
        # Each sent P0 is the curve applied to the straight-line value Vector would send.
        for value in on_primary + on_prostate:
            self.assertGreaterEqual(value, 0.01 - 1e-9)
            self.assertLessEqual(value, 1.0)
        straight = sorted(set(round(v, 6) for v in off_primary))
        curved = sorted(set(round(speed_to_p0(v, 200), 6) for v in off_primary))
        self.assertNotEqual(straight, curved)
        for value in on_primary:
            self.assertTrue(any(abs(value - c) < 2e-3 for c in curved),
                            f"P0 {value:.5f} is not a curved value")

    def test_desktop_controls_exist(self):
        found = {"check": False, "spin": False}

        def walk(widget):
            for child in widget.winfo_children():
                cls = child.winfo_class()
                if cls == "TCheckbutton" and str(child.cget("variable")) == str(self.app.pulse_speed_curve):
                    found["check"] = True
                if cls == "TSpinbox" and str(child.cget("textvariable")) == str(self.app.restim_p0_max_hz):
                    found["spin"] = True
                walk(child)
        walk(self.app.root)
        self.assertEqual(found, {"check": True, "spin": True})


class HowlRangeTests(unittest.TestCase):
    def test_howl_uses_restim_range(self):
        from vector1a import output_composer
        source = open(output_composer.__file__, encoding="utf-8").read()
        self.assertNotIn("(hz-1)/99", source)
        self.assertIn("hz_to_p0(hz, config.restim_p0_max_hz)", source)
