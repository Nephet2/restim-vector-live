"""Prostate control mode and Prostate-only L0 reverse over the Director API and tablet remote (alpha101)."""
import tkinter as tk
from contextlib import ExitStack
from unittest.mock import patch

import pytest

from vector1a.director import DirectorRequest, RemoteGuard
from vector1a.motion import MotionMode, PROSTATE_CLASSIC


def test_tablet_may_set_prostate_control_but_not_during_a_session():
    g = RemoteGuard()
    g.configure(lan_enabled=True, pin="4821", lock_during_session=True)
    assert g.authorize(address="192.168.1.50", method="POST", path="/v1/prostate/control",
                       pin="4821", now=1) is None
    g.note_local_activity(now=10)
    assert g.authorize(address="192.168.1.50", method="POST", path="/v1/prostate/control",
                       pin="4821", now=11)[0] == 423


def test_page_has_prostate_card():
    from vector1a.remote_page import REMOTE_PAGE_HTML as html
    assert 'id="prostateMode"' in html and 'id="prostateReverse"' in html
    assert '"/v1/prostate/control", "reverse_l0"' in html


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


def test_default_is_classic_not_reversed(app):
    status, state = call(app, "GET", "/v1/state")
    pc = state["prostate_control"]
    assert status == 200
    assert pc["key"] == "classic" and pc["mode"] == PROSTATE_CLASSIC and pc["reverse_l0"] is False
    assert [o["key"] for o in pc["options"]] == ["classic", "mode_1", "mode_2", "mode_3", "mode_4"]


@pytest.mark.parametrize("raw,index", [("mode_1", 0), ("Mode 2", 1), (3, 2), ("4", 3),
                                       (MotionMode.TOP_LEFT_BOTTOM_RIGHT.value, 1)])
def test_set_mode_reaches_engine(app, raw, index):
    status, reply = call(app, "POST", "/v1/prostate/control", {"prostate_mode": raw})
    assert status == 200 and reply["ok"]
    expected = list(MotionMode)[index]
    assert app.engine.prostate_mode == expected
    assert reply["prostate_control"]["key"] == f"mode_{index + 1}"
    assert app.prostate_mode.get() == expected.value   # the Signal tab box follows


def test_back_to_classic_and_reverse(app):
    call(app, "POST", "/v1/prostate/control", {"prostate_mode": "mode_2"})
    status, reply = call(app, "POST", "/v1/prostate/control", {"prostate_mode": "classic", "reverse_l0": True})
    assert status == 200
    assert app.engine.prostate_mode is None and app.engine.prostate_reverse is True
    assert reply["prostate_control"]["reverse_l0"] is True
    status, reply = call(app, "POST", "/v1/prostate/control", {"reverse_l0": "normal"})
    assert app.engine.prostate_reverse is False
    assert reply["prostate_control"]["key"] == "classic"   # mode kept when only reverse is sent


@pytest.mark.parametrize("body", [{}, {"prostate_mode": "mode_9"}, {"prostate_mode": 0}, {"prostate_mode": True},
                                  {"reverse_l0": "maybe"}, {"reverse_l0": 2}])
def test_bad_bodies_change_nothing(app, body):
    before = (app.prostate_mode.get(), app.prostate_reverse.get())
    status, reply = call(app, "POST", "/v1/prostate/control", body)
    assert status == 400 and reply["ok"] is False
    assert (app.prostate_mode.get(), app.prostate_reverse.get()) == before


def test_capabilities_and_remote_state(app):
    _, caps = call(app, "GET", "/v1/capabilities")
    entry = caps["commands"]["prostate_control"]
    assert entry["endpoint"] == "/v1/prostate/control"
    assert entry["modes"] == ["classic", "mode_1", "mode_2", "mode_3", "mode_4"]
    _, remote = call(app, "GET", "/v1/remote/state")
    assert "reverse_l0" in remote["prostate_control"]
