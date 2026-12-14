"""Sync trim for incoming L0 (alpha103) and the swapped L0 direction labels."""
import dataclasses
import heapq
import tkinter as tk
from contextlib import ExitStack
from unittest.mock import patch

import pytest

from vector1a.director import DirectorRequest, RemoteGuard


def test_tablet_may_trim_but_not_during_a_session():
    g = RemoteGuard()
    g.configure(lan_enabled=True, pin="4821", lock_during_session=True)
    assert g.authorize(address="192.168.1.50", method="POST", path="/v1/l0/sync-trim", pin="4821", now=1) is None
    g.note_local_activity(now=10)
    assert g.authorize(address="192.168.1.50", method="POST", path="/v1/l0/sync-trim",
                       pin="4821", now=11)[0] == 423


def test_page_has_trim_buttons_and_swapped_labels():
    from vector1a.remote_page import REMOTE_PAGE_HTML as html
    for step in ("-100", "-20", "0", "20", "100"):
        assert f'data-sync="{step}"' in html
    assert '<div class="name">L0 direction</div><div class="chips" id="primaryReverseMix">' in html
    assert ('<div class="name">L0 direction &middot; 4-phase primary</div>'
            '<div class="chips" id="primaryReverseTop">') in html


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


def test_trim_shifts_the_engine_delay(app):
    app.lookahead.set(2.0)
    status, reply = call(app, "POST", "/v1/l0/sync-trim", {"trim_ms": 120})
    assert status == 200 and reply["l0_sync"] == {"trim_ms": 120, "lookahead_ms": 2000, "effective_ms": 2120,
                                                  "range_ms": [-500, 500]}
    assert app.engine.lookahead_seconds == pytest.approx(2.12)
    status, reply = call(app, "POST", "/v1/l0/sync-trim", {"delta_ms": -20})
    assert reply["l0_sync"]["trim_ms"] == 100 and app.engine.lookahead_seconds == pytest.approx(2.10)
    assert "100 ms later" in app.l0_sync_status.get()
    call(app, "POST", "/v1/l0/sync-trim", {"trim_ms": 0})
    assert app.engine.lookahead_seconds == pytest.approx(2.0)


def test_trim_is_clamped_to_500(app):
    status, reply = call(app, "POST", "/v1/l0/sync-trim", {"trim_ms": 450})
    status, reply = call(app, "POST", "/v1/l0/sync-trim", {"delta_ms": 100})
    assert reply["clamped"] is True and reply["l0_sync"]["trim_ms"] == 500
    status, reply = call(app, "POST", "/v1/l0/sync-trim", {"trim_ms": -900})
    assert reply["clamped"] is True and reply["l0_sync"]["trim_ms"] == -500
    call(app, "POST", "/v1/l0/sync-trim", {"trim_ms": 0})


def test_effective_delay_never_below_engine_minimum(app):
    app.lookahead.set(0.2)
    call(app, "POST", "/v1/l0/sync-trim", {"trim_ms": -500})
    assert app.engine.lookahead_seconds == pytest.approx(0.05)
    app.lookahead.set(2.0)
    call(app, "POST", "/v1/l0/sync-trim", {"trim_ms": 0})


@pytest.mark.parametrize("body", [{}, {"trim_ms": "50"}, {"delta_ms": True}, {"trim_ms": float("inf")}])
def test_bad_bodies_change_nothing(app, body):
    before = app.l0_sync_trim_ms.get()
    status, reply = call(app, "POST", "/v1/l0/sync-trim", body)
    assert status == 400 and app.l0_sync_trim_ms.get() == before


def test_queued_samples_move_with_the_delay(app):
    Fake = dataclasses.make_dataclass("Fake", [("due_at", float)])
    engine = app.engine
    with engine._lock:
        engine._queue = [(10.0, 1, Fake(10.0)), (10.02, 2, Fake(10.02))]
        heapq.heapify(engine._queue)
    call(app, "POST", "/v1/l0/sync-trim", {"trim_ms": -100})
    with engine._lock:
        items = sorted(engine._queue)
        engine._queue.clear()
    assert [round(d, 3) for d, _s, _x in items] == [9.9, 9.92]
    assert [round(x.due_at, 3) for _d, _s, x in items] == [9.9, 9.92]
    call(app, "POST", "/v1/l0/sync-trim", {"trim_ms": 0})


def test_vector_has_a_trim_spinbox(app):
    def spins(widget):
        for child in widget.winfo_children():
            if child.winfo_class() == "TSpinbox" and str(child.cget("textvariable")) == str(app.l0_sync_trim_ms):
                yield child
            yield from spins(child)
    assert len(list(spins(app.root))) == 1


def test_state_and_capabilities(app):
    _, state = call(app, "GET", "/v1/state")
    assert state["semantic"]["l0_sync"]["range_ms"] == [-500, 500]
    _, remote = call(app, "GET", "/v1/remote/state")
    assert "trim_ms" in remote["l0_sync"]
    _, caps = call(app, "GET", "/v1/capabilities")
    assert caps["commands"]["l0_sync"]["endpoint"] == "/v1/l0/sync-trim"
