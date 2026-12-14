"""Heartbeat, Breath, Caress and Tap-tap effects: recipes, Director catalog, /v1/effect and tablet."""
import queue
import tkinter as tk
import unittest
from contextlib import ExitStack
from unittest.mock import patch

import pytest

from vector1a import events
from vector1a.app import VectorApp
from vector1a.director import DirectorRequest, RemoteGuard

BASE = {"volume": 0.5, "volume-prostate": 0.5, "alpha": 0.5,
        "e1": 0.5, "e2": 0.5, "e3": 0.5, "e4": 0.5}


def _engine(name, params=None):
    engine = events.EventEngine()
    assert engine.schedule_trigger(name, params or {}, activate_at=100.0)
    return engine


def _at(engine, t):
    return engine.apply_triggers(100.0 + t, dict(BASE))


def test_heartbeat_is_lub_dub_that_only_adds():
    e = _engine("heartbeat")
    period = 1 / 0.92
    lub = _at(e, 4 * period + 0.05)["volume"]
    dub = _at(e, 4 * period + 0.36)["volume"]
    gap = _at(e, 4 * period + 0.7)["volume"]
    assert lub == pytest.approx(0.62) and dub == pytest.approx(0.58) and gap == pytest.approx(0.5)
    samples = [_at(e, 3.0 + i * 0.01)["volume"] for i in range(400)]
    assert min(samples) >= 0.5 - 1e-9                            # never dips below the level
    assert e.event_volume_headroom()[0] == pytest.approx(0.12)


def test_heartbeat_follows_bpm():
    e = _engine("heartbeat", {"beat_hz": 1.0})                   # 60 bpm
    assert _at(e, 5.05)["volume"] == pytest.approx(0.62)
    assert _at(e, 5.5)["volume"] == pytest.approx(0.5)


def test_breath_swells_and_fades():
    e = _engine("breath")
    assert _at(e, 5.0)["volume"] == pytest.approx(0.6)          # in
    assert _at(e, 10.0)["volume"] == pytest.approx(0.4)         # out
    assert _at(e, 15.0)["volume-prostate"] == pytest.approx(0.6)


def test_caress_travels_across_the_electrodes():
    e = _engine("caress")
    peaks = []
    for i in range(80):                                          # one 5 s pass after the fade-in
        values = _at(e, 5.0 + i * 0.0625)
        peaks.append(max(("e1", "e2", "e3", "e4"), key=values.get))
    order = [p for i, p in enumerate(peaks) if i == 0 or p != peaks[i - 1]]
    assert order[:4] in (["e1", "e2", "e3", "e4"], ["e2", "e3", "e4", "e1"],
                         ["e3", "e4", "e1", "e2"], ["e4", "e1", "e2", "e3"])
    assert _at(e, 6.0)["volume"] == 0.5                          # touch, not loudness


def test_tap_tap_is_pairs_of_taps():
    e = _engine("tap_tap")
    assert _at(e, 0.03)["volume"] == pytest.approx(0.65)
    assert _at(e, 0.13)["volume"] == pytest.approx(0.5)
    assert _at(e, 0.28)["volume"] == pytest.approx(0.65)
    assert _at(e, 1.0)["volume"] == pytest.approx(0.5)
    assert _at(e, 2.03)["volume"] == pytest.approx(0.65)
    assert _at(e, 10.28)["volume"] == pytest.approx(0.65)        # sixth pair


def test_catalog_has_the_effects_with_long_enough_defaults():
    catalog, _overrides, _lo, hi = events.load_director_event_policy()
    for name, seconds in (("heartbeat", 40), ("breath", 60), ("caress", 40),
                          ("tap_tap", 12), ("shiver", 10)):
        assert name in catalog and catalog[name][2] == seconds and seconds <= hi
        assert catalog[name][1]


def test_tablet_may_play_effects_and_page_has_card():
    g = RemoteGuard()
    g.configure(lan_enabled=True, pin="4821", lock_during_session=True)
    assert g.authorize(address="192.168.1.50", method="POST", path="/v1/effect",
                       pin="4821", now=1) is None
    from vector1a.remote_page import REMOTE_PAGE_HTML as html
    assert 'id="effects"' in html and "<h2>Events &amp; Effects</h2>" in html


class EffectApiTests(unittest.TestCase):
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

    def call(self, method, path, body=None):
        request = DirectorRequest(method=method, path=path, body=body or {})
        with patch.object(self.app.director_bridge, "get_nowait", side_effect=[request, queue.Empty()]):
            self.app._drain_director_requests()
        return request.status, request.response

    def test_effects_play_and_are_listed(self):
        self.app.director_events_enabled.set(True)
        state = self.call("GET", "/v1/remote/state")[1]["effects"]
        self.assertTrue(state["enabled"])
        self.assertEqual([o["effect"] for o in state["options"]],
                         ["heartbeat", "breath", "caress", "tap_tap", "shiver"])
        for name in ("heartbeat", "breath", "caress", "tap-tap", "shiver"):
            status, body = self.call("POST", "/v1/effect", {"effect": name})
            self.assertEqual(status, 202, body)
        self.assertEqual(body["duration_seconds"], 10.0)
        caps = self.call("GET", "/v1/capabilities")[1]
        self.assertEqual(caps["commands"]["effects"]["endpoint"], "/v1/effect")

    def test_library_events_play_only_through_effect(self):
        """2026-12-15: the tablet drawer plays library recipes via /v1/effect; /v1/event/trigger stays curated."""
        self.app.director_events_enabled.set(True)
        fx = self.call("GET", "/v1/remote/state")[1]["effects"]
        names = [item["effect"] for g in fx["library_groups"] for item in g["items"]]
        self.assertIn("mcb_obey", names)
        self.assertIn("CH_edge", names)
        for name in ("mcb_obey", "CH_edge", "slow-stroke", "ch_edge"):
            status, body = self.call("POST", "/v1/effect", {"effect": name})
            self.assertEqual(status, 202, (name, body))
        self.assertEqual(body["event"], "CH_edge")
        status, body = self.call("POST", "/v1/effect", {"effect": "mcb_extract"})
        self.assertEqual((status, body["duration_seconds"]), (202, 60.0))
        self.assertEqual(self.call("POST", "/v1/effect", {"effect": "mcb_obey", "duration_seconds": 90})[0], 400)
        self.assertEqual(self.call("POST", "/v1/effect", {"effect": "test_slaps"})[0], 400)
        self.assertEqual(self.call("POST", "/v1/effect", {"effect": "CH_normal"})[0], 400)
        self.assertEqual(self.call("POST", "/v1/event/trigger", {"event": "mcb_obey"})[0], 400)
        caps = self.call("GET", "/v1/capabilities")[1]
        self.assertNotIn("mcb_obey", [e["id"] for e in caps["custom_events"]["available"]])
        self.app.director_events_enabled.set(False)    # v107: the tablet still plays; the Director API does not
        self.assertEqual(self.call("POST", "/v1/effect", {"effect": "mcb_obey"})[0], 202)
        self.assertEqual(self.call("POST", "/v1/event/trigger", {"event": "breath"})[0], 409)

    def test_heartbeat_bpm_and_errors(self):
        self.app.director_events_enabled.set(True)
        with patch.object(self.app.event_engine, "schedule_trigger", return_value=True) as sched:
            status, _ = self.call("POST", "/v1/effect", {"effect": "heartbeat", "bpm": 48})
            self.assertEqual(status, 202)
            self.assertAlmostEqual(sched.call_args.args[1]["beat_hz"], 0.8)
            self.call("POST", "/v1/effect", {"effect": "heartbeat", "bpm": 300})
            self.assertAlmostEqual(sched.call_args.args[1]["beat_hz"], 2.0)   # capped at 120 bpm
        for bad in ({}, {"effect": "spank"}, {"effect": "breath", "bpm": 50},
                    {"effect": "heartbeat", "bpm": "fast"}):
            self.assertEqual(self.call("POST", "/v1/effect", bad)[0], 400, bad)
        self.app.director_events_enabled.set(False)
        self.assertEqual(self.call("POST", "/v1/effect", {"effect": "breath"})[0], 202)


class EffectRestHoldTests(EffectApiTests):
    """2026-12-15: an effect asked for in a rest period waits for the script to move (or is declined)."""

    def rest(self, resting=True, starts_in=None, locked=False):
        self.guards.enter_context(patch.object(self.app.engine, "volume_resting", return_value=resting))
        self.guards.enter_context(patch.object(self.app.timeline, "seconds_until_active", return_value=starts_in))
        self.guards.enter_context(patch.object(self.app.timeline, "position_seconds",
                                               return_value=12.0 if locked else None))

    def test_held_until_motion_then_starts(self):
        self.app.director_events_enabled.set(True)
        with patch.object(self.app.engine, "volume_resting", return_value=True), \
             patch.object(self.app.timeline, "seconds_until_active", return_value=3.5), \
             patch.object(self.app.timeline, "position_seconds", return_value=12.0):
            status, body = self.call("POST", "/v1/event/trigger", {"event": "mcb_edge"})
            self.assertEqual(status, 202, body)
            self.assertTrue(body["held"])
            self.assertEqual(body["starts_in_seconds"], 3.5)
            self.assertEqual(self.app._effects_state()["held"], ["mcb_edge"])
            self.app._release_held_effects()                      # still resting: keeps waiting
            self.assertEqual(self.app.event_engine.active_trigger_names(__import__("time").monotonic()), [])
        with patch.object(self.app.engine, "volume_resting", return_value=False):
            self.app._release_held_effects()
        self.assertEqual(self.app._effects_state()["held"], [])
        self.assertEqual(self.app._director_event_history[-1]["event"], "mcb_edge")
        self.assertFalse(self.app._director_event_history[-1].get("dropped"))

    def test_declined_when_locked_script_stays_resting(self):
        """Director/Gwendolyn requests are declined; a person's press plays now on a lifted floor (v107)."""
        self.app.director_events_enabled.set(True)
        self.rest(resting=True, starts_in=None, locked=True)
        status, body = self.call("POST", "/v1/event/trigger", {"event": "breath"})
        self.assertEqual(status, 409)
        self.assertTrue(body["resting"])
        self.assertIn("rest period", body["error"])
        self.assertEqual(self.app._held_effects, [])
        with patch.object(self.app.engine, "lift_rest_volume") as lift:
            status, body = self.call("POST", "/v1/effect", {"effect": "breath"})
        self.assertEqual(status, 202)
        self.assertTrue(body["lifted"])
        lift.assert_called_once()

    def test_unlocked_hold_gives_up_after_the_wait(self):
        self.app.director_events_enabled.set(True)
        self.rest(resting=True, starts_in=None, locked=False)
        status, body = self.call("POST", "/v1/event/trigger", {"event": "heartbeat"})
        self.assertEqual((status, body["held"], body["starts_in_seconds"]), (202, True, None))
        self.app._held_effects[0]["deadline"] = 0.0
        self.app._release_held_effects()
        self.assertEqual(self.app._held_effects, [])
        self.assertEqual(self.app._director_event_history[-1]["dropped"], "still resting")
        recent = self.call("GET", "/v1/capabilities")[1]
        self.assertIsNotNone(recent)

    def test_play_anyway_cancel_and_moving(self):
        self.app.director_events_enabled.set(True)
        self.rest(resting=True, starts_in=2.0, locked=True)
        with patch.object(self.app.engine, "lift_rest_volume"):
            status, body = self.call("POST", "/v1/effect", {"effect": "shiver", "when_resting": "play"})
        self.assertEqual(status, 202)
        self.assertNotIn("held", body)
        self.assertTrue(body["lifted"])
        self.call("POST", "/v1/effect", {"effect": "caress"})
        self.call("POST", "/v1/effect", {"effect": "caress"})       # asking twice holds it once
        self.assertEqual(len(self.app._held_effects), 1)
        self.call("POST", "/v1/effect/cancel")
        self.assertEqual(self.app._held_effects, [])

    def test_not_resting_plays_at_once(self):
        self.app.director_events_enabled.set(True)
        self.rest(resting=False)
        status, body = self.call("POST", "/v1/event/trigger", {"event": "clutch_spike"})
        self.assertEqual(status, 202)
        self.assertNotIn("held", body)


def test_seconds_until_active_reads_the_locked_script(tmp_path):
    import json
    from vector1a.timeline import FunscriptTimeline
    actions = [{"at": 0, "pos": 50}, {"at": 6000, "pos": 50}]          # 6 s of stillness, then strokes
    actions += [{"at": 6000 + i * 400, "pos": 10 if i % 2 else 90} for i in range(1, 40)]
    path = tmp_path / "r.funscript"
    path.write_text(json.dumps({"actions": actions}))
    clock = [100.0]
    t = FunscriptTimeline(clock=lambda: clock[0])
    t.load(str(path))
    assert t.seconds_until_active(10.0) is None                      # no lock yet
    t.set_clock_mode(FunscriptTimeline.CLOCK_MANUAL)
    t.manual_seek(1.0)
    wait = t.seconds_until_active(10.0)
    assert wait is not None and 3.5 <= wait <= 5.0
    assert t.seconds_until_active(2.0) is None                       # nothing within 2 s
    t.manual_seek(8.0)
    assert t.seconds_until_active(10.0) == 0.0


def test_engine_volume_resting_needs_running_and_rest_gate():
    from vector1a.engine import VectorEngine
    eng = VectorEngine.__new__(VectorEngine)
    import threading
    eng._lock = threading.RLock()
    eng.dynamic_volume, eng._state, eng._volume_was_active = True, "Running", False
    assert eng.volume_resting() is True
    eng._volume_was_active = True
    assert eng.volume_resting() is False
    eng._volume_was_active, eng._state = False, "Stopped"
    assert eng.volume_resting() is False
    eng._state, eng.dynamic_volume = "Running", False
    assert eng.volume_resting() is False


class ManualModeTests(EffectApiTests):
    """v107: no Director, no funscript in Vector (SLR via MultiFunPlayer)."""

    def test_unlocked_manual_press_in_a_pause_plays_lifted(self):
        self.app.director_events_enabled.set(False)
        with patch.object(self.app.engine, "volume_resting", return_value=True), \
             patch.object(self.app.engine, "lift_rest_volume") as lift:
            status, body = self.call("POST", "/v1/effect", {"effect": "breath", "duration_seconds": 20})
        self.assertEqual(status, 202, body)
        self.assertTrue(body["lifted"])
        self.assertNotIn("held", body)
        lift.assert_called_once()
        self.assertGreater(body["started_at"], __import__("time").monotonic())     # starts after the engine delay

    def test_verified_mfp_lookahead_holds_a_press_when_movement_is_near(self):
        self.app.director_events_enabled.set(False)
        with patch.object(self.app.engine, "volume_resting", return_value=True), \
             patch.object(self.app.mfp_lookahead, "verified", return_value=True), \
             patch.object(self.app.mfp_lookahead, "seconds_until_active", return_value=4.0):
            status, body = self.call("POST", "/v1/effect", {"effect": "caress"})
        self.assertEqual((status, body.get("held"), body.get("starts_in_seconds")), (202, True, 4.0))

    def test_state_uses_the_lookahead_when_no_funscript_is_locked(self):
        fake = {"synced": True, "source": "mfp_lookahead_axis", "lookahead_seconds": 57.0}
        with patch.object(self.app.mfp_lookahead, "snapshot", return_value=fake):
            self.assertEqual(self.app._timeline_or_lookahead_snapshot(), fake)
        self.assertFalse(self.app._timeline_or_lookahead_snapshot().get("synced"))

    def test_lookahead_axis_setting_and_observe(self):
        self.assertEqual(self.app.mfp_lookahead_axis.get(), "A1")
        self.app.mfp_lookahead_axis.set("A2")
        self.assertEqual(self.app.mfp_lookahead.axis, "A2")
        self.assertIn("mfp_lookahead_axis", VectorApp.SETTINGS_FIELDS)

    def test_tablet_effects_state_enabled_without_director(self):
        self.app.director_events_enabled.set(False)
        fx = self.app._effects_state()
        self.assertTrue(fx["enabled"])
        self.assertFalse(fx["director_enabled"])


def test_engine_rest_lift_reads_as_active():
    import threading
    from vector1a.engine import VectorEngine
    eng = VectorEngine.__new__(VectorEngine)
    eng._lock = threading.RLock()
    eng.lift_rest_volume(150.0)
    assert eng._volume_lift_until == 150.0
    eng.lift_rest_volume(120.0)                       # never shortens a running lift
    assert eng._volume_lift_until == 150.0
    eng.cancel_rest_lift()
    assert eng._volume_lift_until == 0.0


def test_rest_lift_raises_the_sent_level_then_falls_back():
    from vector1a.engine import VectorEngine
    e = VectorEngine(lambda sample: None)
    e.dynamic_volume, e.volume, e.volume_fall_seconds, e.volume_rest_level = True, 0.67, 2.0, 0.4
    t = 100.0

    def run(seconds):
        nonlocal t
        value = None
        for _ in range(int(seconds / 0.02)):
            value = e._calculate_volume(t, 0.0)
            t += 0.02
        return value
    assert run(4.0) == pytest.approx(0.255, abs=0.005)            # a pause: rest floor
    e.lift_rest_volume(t + 5.0)
    assert run(3.0) == pytest.approx(0.6365, abs=0.005)           # an effect pressed: moving level
    assert run(5.0) == pytest.approx(0.255, abs=0.005)            # eases back once it ends


class SlrEndToEndTests(EffectApiTests):
    """v107: MFP packets (L0 + A1 57 s ahead) through the app's own listener hook, then tablet presses."""

    def test_packets_to_lookahead_to_rest_decisions(self):
        import sys
        sys.path.insert(0, "tests")
        from test_mfp_lookahead import Clock, script
        from vector1a.mfp_lookahead import MfpLookahead
        from vector1a.tcode import parse_message
        clock = Clock()
        self.app.mfp_lookahead = MfpLookahead(clock=clock)
        t = 0.0
        while t < 205.0:                                   # media now 205 s; rest 200-220 s
            for command in parse_message(f"L0{int(script(t) * 9999):04d} A1{int(script(t + 57.0) * 9999):04d}"):
                self.app._on_mfp_command(command, clock.now)
            clock.now += 0.05
            t += 0.05
            self.app.mfp_lookahead.tick(clock.now)
        self.assertTrue(self.app.mfp_lookahead.verified(), self.app.mfp_lookahead.status())
        self.assertAlmostEqual(self.app.mfp_lookahead.status()["offset_seconds"], 57.0, delta=0.2)
        state = self.app._timeline_or_lookahead_snapshot()
        self.assertEqual(state["source"], "mfp_lookahead_axis")
        self.app.director_events_enabled.set(True)
        with patch.object(self.app.engine, "volume_resting", return_value=True), \
             patch.object(self.app.engine, "lift_rest_volume"):
            status, body = self.call("POST", "/v1/event/trigger", {"event": "breath"})
            self.assertEqual(status, 409, body)            # Gwendolyn: 15 s of rest ahead -> declined
            status, body = self.call("POST", "/v1/effect", {"effect": "breath"})
            self.assertTrue(body.get("lifted"), body)      # a person: plays now, floor lifted
