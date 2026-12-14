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
    assert 'id="effects"' in html and "<h2>Effects</h2>" in html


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
        self.assertEqual(self.call("POST", "/v1/effect", {"effect": "breath"})[0], 409)
