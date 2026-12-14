"""Pulse width as duty cycle (after edger477), Restless texture with P2 (after voltmouse69)
and the shiver event (after smokethis): helpers, output, API, tablet and desktop controls."""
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
from vector1a.pulse_speed import (duty_to_p1, resolve_restless, restless_p2, restless_wobble,
                                  speed_to_p0)

DT = 0.02


def _cycles(p1, low=4.0, high=10.0):
    return low + p1 * (high - low)


def test_duty_without_burst_gap_is_width_times_rate():
    # 750 Hz carrier (C0 0.5 of 500-1000), 75 Hz pulses (P0 0.75 of 100): 10% duty = 1.33 ms = 1 cycle... too
    # small for 4-10, so use 50%: 6.67 ms = 5 cycles.
    p1 = duty_to_p1(0.5, 0.5, 0.75, p0_max_hz=100, burst_gap=False)
    assert _cycles(p1) == pytest.approx(5.0)


def test_duty_with_burst_gap_counts_the_gap():
    # P0 0.5 of 200 Hz = 100 -> gap 10 ms; 30% duty -> width = 0.3*10/0.7 = 4.29 ms at 1000 Hz = 4.29 cycles.
    p1 = duty_to_p1(0.3, 1.0, 0.5, p0_max_hz=200, burst_gap=True)
    assert _cycles(p1) == pytest.approx(4.2857, abs=1e-3)


def test_duty_keeps_proportion_as_rate_changes():
    ranges = dict(c0_range=(500, 2000), p1_range=(2, 40), p0_max_hz=200, burst_gap=False)
    slow = _cycles(duty_to_p1(0.4, 0.5, 0.2, **ranges), 2, 40)
    fast = _cycles(duty_to_p1(0.4, 0.5, 0.4, **ranges), 2, 40)
    assert slow == pytest.approx(2 * fast)          # twice the pulse rate -> half the width


def test_duty_is_clamped_and_safe():
    for args in ((5, 2, 2), (-1, -1, -1), (0.5, 0.5, 0.0)):
        assert 0.0 <= duty_to_p1(*args) <= 1.0
    assert duty_to_p1(0.5, 0.5, 0.5, c0_range=(900, 100), p1_range=("x", 3)) == \
        duty_to_p1(0.5, 0.5, 0.5)                   # bad ranges fall back to ReStim defaults


def test_restless_wobble_is_zero_mean_and_bounded():
    samples = [restless_wobble(i * 0.02, 1.0) for i in range(50 * 600)]
    assert abs(sum(samples) / len(samples)) < 0.002
    assert max(abs(v) for v in samples) <= 0.08 + 1e-9
    assert all(restless_wobble(t, 0.0) == 0.0 for t in (0, 1.3, 7))


def test_restless_presets():
    assert [resolve_restless(v) for v in ("off", "low", "medium", "high", True, False, "on", 33.4, "250")] == \
        [0, 25, 50, 80, 50, 0, 50, 33, 100]
    assert resolve_restless("lots") is None and resolve_restless(float("nan")) is None
    assert restless_p2(0.5) == pytest.approx(0.25) and restless_p2(3) == pytest.approx(0.5)


def test_shiver_event_expands():
    from vector1a import events
    loaded = events.load_definitions()
    defs = loaded.definitions if hasattr(loaded, "definitions") else loaded[0]
    steps, warnings = events.expand_named_event("shiver", {}, defs, event_time_ms=0)
    assert not warnings
    assert sorted({s.start_time_ms for s in steps}) == [0, 4000, 8000]
    engine = events.EventEngine()
    engine.reload_definitions()
    assert engine.schedule_trigger("shiver", {}, activate_at=100.0)
    base = {"alpha": 0.5, "e1": 0.5, "e2": 0.5, "e3": 0.5, "e4": 0.5, "volume": 0.4}
    peak = engine.apply_triggers(100.0 + 5 / 24, dict(base))      # a peak at 6 Hz, after the fade-in
    assert peak["e1"] > 0.8 and peak["e2"] > 0.8 and peak["e3"] < 0.2 and peak["e4"] < 0.2
    loud = engine.apply_triggers(100.0 + 1 / 6, dict(base))       # volume flutter is 90 deg ahead
    assert loud["volume"] == pytest.approx(0.48, abs=1e-3)
    rest = engine.apply_triggers(103.0, dict(base))               # stillness between bursts
    assert rest == pytest.approx(base)
    assert engine.event_volume_headroom()[0] == pytest.approx(0.08)


def test_tablet_may_post_texture_and_page_has_controls():
    g = RemoteGuard()
    g.configure(lan_enabled=True, pin="4821", lock_during_session=True)
    assert g.authorize(address="192.168.1.50", method="POST", path="/v1/pulse/texture",
                       pin="4821", now=1) is None
    from vector1a.remote_page import REMOTE_PAGE_HTML as html
    for needle in ('id="dutyCycle"', 'id="restless"', 'id="effects"',
                   '"/v1/pulse/texture", "duty_cycle"', '"/v1/pulse/texture", "restless"',
                   '"/v1/effect", { effect: o.effect }'):
        assert needle in html


class PulseTextureAppTests(unittest.TestCase):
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

    def run_session(self, seconds=4.0):
        app = self.app
        app.lookahead.set(0.5)
        self.assertTrue(app.apply_config())
        app.resume()
        app.engine.rebase_input(0.1, self.t)
        engine = app.engine
        for _ in range(int(round(seconds / DT))):
            position = 0.1 + 0.8 * (0.5 - 0.5 * math.cos(self.phase))
            engine.receive_l0(position, 0, self.t)
            engine.step(self.t, self.t)
            self.phase += 2 * math.pi * DT
            self.t += DT
        return self.primary.call_args_list[-60:], self.prostate.call_args_list[-60:]

    def test_defaults_off_and_no_p2_sent(self):
        self.assertFalse(self.app.pulse_duty_cycle.get())
        self.assertEqual(self.app.pulse_restless.get(), 0.0)
        self.assertTrue(self.app.restim_burst_gap.get())
        primary, prostate = self.run_session(2.0)
        self.assertTrue(primary and prostate)
        for call in primary:
            self.assertNotIn("P2", call.kwargs.get("overrides") or {})
        for call in prostate:
            self.assertEqual(len(call.args), 7)

    def test_api(self):
        status, body = self.call("POST", "/v1/pulse/texture", {"duty_cycle": True, "restless": "medium"})
        self.assertEqual(status, 200)
        tx = body["pulse_texture"]
        self.assertEqual((tx["duty_cycle"], tx["restless"], tx["restless_label"]), (True, 50, "medium"))
        self.assertTrue(self.app._output_config.pulse_duty_cycle)
        self.assertEqual(self.app._output_config.pulse_restless, 50.0)
        self.assertEqual(self.call("POST", "/v1/pulse/texture", {"restless": 33})[1]
                         ["pulse_texture"]["restless_label"], "custom")
        for bad in ({}, {"duty_cycle": "maybe"}, {"restless": "lots"}):
            self.assertEqual(self.call("POST", "/v1/pulse/texture", bad)[0], 400)
        self.assertIn("pulse_texture", self.call("GET", "/v1/remote/state")[1])
        self.assertIn("pulse_texture", self.call("GET", "/v1/state")[1])
        caps = self.call("GET", "/v1/capabilities")[1]
        self.assertEqual(caps["commands"]["pulse_texture"]["endpoint"], "/v1/pulse/texture")

    def test_shiver_via_api(self):
        self.app.director_events_enabled.set(True)
        self.app.apply_config()
        status, body = self.call("POST", "/v1/pulse/texture", {"shiver": True})
        self.assertEqual(status, 200)
        self.assertTrue(body["shiver"]["accepted"])
        self.assertEqual(body["shiver"]["event"], "shiver")
        self.app.director_events_enabled.set(False)
        self.app.apply_config()
        self.assertEqual(self.call("POST", "/v1/pulse/texture", {"shiver": True})[0], 409)

    def test_restless_sends_p2_and_wobbles_p0(self):
        off_primary, _ = self.run_session()
        self.primary.reset_mock(); self.prostate.reset_mock()
        self.app.pulse_restless.set(80)
        self.phase = 0.0
        primary, prostate = self.run_session()
        for call in primary:
            self.assertAlmostEqual(call.kwargs["overrides"]["P2"], 0.4)
        for call in prostate:
            self.assertAlmostEqual(call.args[7], 0.4)
        off = [c.args[5] for c in off_primary]
        on = [c.args[5] for c in primary]
        self.assertNotEqual([round(v, 4) for v in off], [round(v, 4) for v in on])
        self.assertLess(max(abs(a - b) for a, b in zip(on, off)), 0.08 + 1e-6)
        # Turned off: P2 = 0 for a short while so ReStim's randomness is put back, then left alone.
        self.primary.reset_mock(); self.prostate.reset_mock()
        self.app.pulse_restless.set(0)
        self.run_session(1.0)
        self.assertEqual(self.primary.call_args_list[0].kwargs["overrides"]["P2"], 0.0)

    def test_duty_cycle_sets_p1_from_sent_c0_and_p0(self):
        self.app.restim_burst_gap.set(False)
        off_primary, _ = self.run_session()
        self.primary.reset_mock(); self.prostate.reset_mock()
        self.app.pulse_duty_cycle.set(True)
        self.phase = 0.0
        primary, prostate = self.run_session()
        self.assertTrue(primary and prostate)
        cfg = self.app._output_config
        ranges = dict(c0_range=(cfg.restim_c0_min_hz, cfg.restim_c0_max_hz),
                      p1_range=(cfg.restim_p1_min_cycles, cfg.restim_p1_max_cycles),
                      p0_max_hz=cfg.restim_p0_max_hz, burst_gap=False)
        before = {(round(c.args[4], 6), round(c.args[5], 6)): c.args[7] for c in off_primary}
        matched = 0
        for call in primary:
            c0, p0, p1 = call.args[4], call.args[5], call.args[7]
            self.assertGreaterEqual(p1, 0.0); self.assertLessEqual(p1, 1.0)
            duty = before.get((round(c0, 6), round(p0, 6)))
            if duty is not None:
                matched += 1
                self.assertAlmostEqual(p1, duty_to_p1(duty, c0, p0, **ranges), places=6)
        self.assertGreater(matched, 10)
        self.assertNotEqual([round(c.args[7], 5) for c in off_primary], [round(c.args[7], 5) for c in primary])

    def test_funscript_pulse_tracks_pass_through(self):
        """Authored P0/P1 (a funscript's own pulse tracks) are sent as written."""
        self.app.pulse_speed_curve.set(True)
        self.app.pulse_duty_cycle.set(True)
        self.app.pulse_restless.set(80)
        authored = {"P0": 0.3, "P1": 0.6}
        with patch.object(self.app.axis_router, "snapshot", return_value=dict(authored)), \
             patch.object(self.app.axis_router, "snapshot_auto", return_value=dict(authored)):
            primary, prostate = self.run_session(2.0)
        self.assertTrue(primary and prostate)
        for call in primary:
            overrides = call.kwargs["overrides"]
            self.assertEqual((overrides["P0"], overrides["P1"]), (0.3, 0.6))
            self.assertNotIn("P2", overrides)
        for call in prostate:          # Prostate is Vector-generated: Restless still applies
            self.assertAlmostEqual(call.args[7], 0.4)

    def test_event_rate_is_converted_for_burst_gap(self):
        app = self.app
        app.director_events_enabled.set(True)
        app.restim_p0_max_hz.set(200)
        app.restim_c0_min_hz.set(500); app.restim_c0_max_hz.set(2000)
        app.restim_p1_min_cycles.set(3); app.restim_p1_max_cycles.set(10)
        app.restim_burst_gap.set(True)
        self.run_session(1.0)
        self.primary.reset_mock()
        status, _ = self.call("POST", "/v1/event/trigger", {"event": "mcb_throb", "duration_seconds": 10})
        self.assertEqual(status, 202)
        primary, _ = self.run_session(3.0)
        periods = []
        for call in primary[-40:]:
            c0, p0, p1 = call.args[4], call.args[5], call.args[7]
            carrier = 500 + c0 * 1500
            width = (3 + p1 * 7) / carrier
            pause = 1.0 / (p0 * 200)
            periods.append(pause + width)
        for period in periods:      # pulses repeat at the event's 55 Hz
            self.assertAlmostEqual(1.0 / period, 55.0, delta=0.5)
        # With burst gap off, the event's 55 Hz is sent as P0 directly.
        app.restim_burst_gap.set(False)
        self.primary.reset_mock()
        primary, _ = self.run_session(1.0)
        for call in primary[-20:]:
            self.assertAlmostEqual(call.args[5] * 200, 55.0, places=3)

    def test_desktop_controls_exist(self):
        wanted = {str(v): False for v in (self.app.pulse_duty_cycle, self.app.restim_burst_gap,
                                          self.app.pulse_restless, self.app.restim_c0_min_hz,
                                          self.app.restim_c0_max_hz, self.app.restim_p1_min_cycles,
                                          self.app.restim_p1_max_cycles)}

        def walk(widget):
            for child in widget.winfo_children():
                cls = child.winfo_class()
                key = "variable" if cls == "TCheckbutton" else "textvariable" if cls == "TSpinbox" else None
                if key and str(child.cget(key)) in wanted:
                    wanted[str(child.cget(key))] = True
                walk(child)
        walk(self.app.root)
        self.assertTrue(all(wanted.values()), wanted)


def test_speed_curve_is_applied_before_events():
    """An event's pulse rate (in Hz) is not re-read as a speed when the curve is on."""
    import inspect
    from vector1a import output_composer
    src = inspect.getsource(output_composer.OutputComposer.compose)
    assert src.index("speed_to_p0(primary_pulse_frequency") < src.index("apply_triggers(")


def test_event_pulse_rates_follow_restim_p0_max():
    """An event's pulse rate in Hz reaches ReStim as that Hz, whatever ReStim's P0 limit max."""
    from vector1a import events
    for p0_max in (100.0, 200.0):
        engine = events.EventEngine()
        engine.set_pulse_frequency_max(p0_max)
        assert engine.schedule_trigger("mcb_throb", {}, activate_at=10.0)
        sent = engine.apply_triggers(13.0, {"pulse_frequency": 0.3, "volume": 0.5,
                                            "volume-prostate": 0.5})["pulse_frequency"]
        assert sent * p0_max == pytest.approx(55.0)          # mcb_throb pulse_rate 55 Hz
    engine.set_pulse_frequency_max(None)
    assert engine.normalization["pulse_frequency"]["max"] == 120.0   # file value back
    engine.set_pulse_frequency_max(200)
    engine.reload_definitions()
    assert engine.normalization["pulse_frequency"]["max"] == 200.0   # survives a reload
    assert list(engine.normalization)[0] == "pulse_frequency"


def test_composer_hands_the_p0_max_to_events():
    import inspect
    from vector1a import output_composer
    src = inspect.getsource(output_composer.OutputComposer.compose)
    assert src.index("set_pulse_frequency_max(") < src.index("apply_triggers(")


def test_rate_to_burst_gap_matches_edgers_rules():
    from vector1a.pulse_speed import rate_to_burst_gap
    kw = dict(c0_range=(500, 2000), p1_range=(3, 10), p0_max_hz=200)
    # 55 Hz at 800 Hz carrier and 6 cycles: period 18.18 ms - 7.5 ms pulse = 10.68 ms pause.
    p0, p1 = rate_to_burst_gap(55 / 200, 0.2, 3 / 7, **kw)
    assert 1 / (p0 * 200) == pytest.approx(0.010682, abs=1e-5) and p1 == pytest.approx(3 / 7)
    # Too fast for the pulse: pause held at 5 ms, pulse shortened (never below P1 min).
    p0, p1 = rate_to_burst_gap(150 / 200, 0.2, 1.0, **kw)
    assert 1 / (p0 * 200) == pytest.approx(0.005) and p1 == 0.0
    period = 0.005 + 3 / 800
    assert 1 / period == pytest.approx(114.3, abs=0.1)        # edger's "about 114 Hz" cap
    assert rate_to_burst_gap(0.0, 0.5, 0.5, **kw) == (0.0, 0.5)
