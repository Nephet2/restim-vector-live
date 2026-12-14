"""Reverse L0 fades over 0.5 s instead of jumping; Prostate reverse no longer rebuffers (alpha103 local)."""
import dataclasses
import heapq
import tkinter as tk
from contextlib import ExitStack
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from vector1a.director import DirectorRequest
from vector1a.motion import REVERSE_FADE_SECONDS, mirrored, reverse_fade_weight


def test_helpers():
    assert REVERSE_FADE_SECONDS == 0.5
    assert reverse_fade_weight(0.0, 1.0, 10.0, 10.0) == 0.0
    assert reverse_fade_weight(0.0, 1.0, 10.0, 10.25) == pytest.approx(0.5)
    assert reverse_fade_weight(0.0, 1.0, 10.0, 10.5) == 1.0
    assert reverse_fade_weight(0.0, 1.0, 10.0, 99.0) == 1.0
    assert mirrored(0.2, 0.0) == pytest.approx(0.2)
    assert mirrored(0.2, 1.0) == pytest.approx(0.8)
    assert mirrored(0.2, 0.5) == pytest.approx(0.5)


def test_four_phase_invert_fades_in_the_composer():
    from vector1a.output_composer import OutputComposer
    comp = object.__new__(OutputComposer)
    comp._invert_target, comp._invert_from = None, 0.0
    comp._invert_started, comp._invert_weight = float("-inf"), 0.0
    off, on = SimpleNamespace(four_phase_invert=False), SimpleNamespace(four_phase_invert=True)
    comp._update_invert(off, 100.0)
    assert comp._spatial_path(0.1, config=off) == pytest.approx(0.1)
    comp._update_invert(on, 101.0)            # tapped Reverse
    assert comp._spatial_path(0.1, config=on) == pytest.approx(0.1)        # no jump
    comp._update_invert(on, 101.25)
    assert comp._spatial_path(0.1, config=on) == pytest.approx(0.5)        # half-way
    comp._update_invert(on, 101.6)
    assert comp._spatial_path(0.1, config=on) == pytest.approx(0.9)        # fully mirrored
    comp._update_invert(off, 102.0)           # back, mid-way reversal is smooth too
    comp._update_invert(off, 102.1)
    assert 0.5 < comp._spatial_path(0.1, config=off) < 0.9


def test_first_sample_uses_the_saved_setting_without_a_fade():
    from vector1a.output_composer import OutputComposer
    comp = object.__new__(OutputComposer)
    comp._invert_target, comp._invert_from = None, 0.0
    comp._invert_started, comp._invert_weight = float("-inf"), 0.0
    on = SimpleNamespace(four_phase_invert=True)
    comp._update_invert(on, 5.0)
    assert comp._spatial_path(0.1, config=on) == pytest.approx(0.9)


@pytest.fixture(scope="module")
def app(tk_host):
    from vector1a.app import VectorApp
    root = tk.Toplevel(tk_host)  # one shared Tcl interpreter per test run (see conftest.py)
    root.withdraw()
    with ExitStack() as guards:
        guards.enter_context(patch.object(root, "after", return_value="disabled"))
        guards.enter_context(patch("vector1a.app.load_settings", return_value={}))
        guards.enter_context(patch("vector1a.app.save_settings"))
        guards.enter_context(patch("vector1a.app.XInputController.start"))
        guards.enter_context(patch("vector1a.app.VectorEngine.start"))
        guards.enter_context(patch("vector1a.app.FunscriptTimeline.request_media_poll"))
        instance = VectorApp(root)
        yield instance
        try:
            instance.close()
        except Exception:
            root.destroy()


def call(app, method, path, body=None):
    request = DirectorRequest(method=method, path=path, body=body or {})
    with patch.object(app.director_bridge, "get_nowait", side_effect=[request, __import__("queue").Empty()]):
        app._drain_director_requests()
    return request.status, request.response


def test_prostate_reverse_fades_and_does_not_rebuffer(app):
    engine = app.engine
    now = [1000.0]
    Fake = dataclasses.make_dataclass("Fake", [("due_at", float)])
    with patch.object(engine, "clock", lambda: now[0]):
        app.prostate_reverse.set(False); app.applier.commit()
        with engine._lock:
            engine._state = "Running"
            engine._queue = [(1001.0, 1, Fake(1001.0))]
            heapq.heapify(engine._queue)
        app.prostate_reverse.set(True); app.applier.commit()
        with engine._lock:
            kept, state = len(engine._queue), engine._state
            engine._queue.clear(); engine._state = "Stopped"
    assert kept == 1 and state == "Running"            # no queue clear, no 3 s rebuffer
    assert engine._prostate_reverse_weight(1000.0) == pytest.approx(0.0)
    assert engine._prostate_reverse_weight(1000.25) == pytest.approx(0.5)
    assert engine._prostate_reverse_weight(1000.5) == pytest.approx(1.0)


def test_prostate_reverse_applies_at_once_when_stopped(app):
    engine = app.engine
    with engine._lock:
        engine._state = "Stopped"
    app.prostate_reverse.set(False); app.applier.commit()
    app.prostate_reverse.set(True); app.applier.commit()
    assert engine._prostate_reverse_weight(engine.clock()) == pytest.approx(1.0)
    app.prostate_reverse.set(False); app.applier.commit()
    assert engine._prostate_reverse_weight(engine.clock()) == pytest.approx(0.0)
