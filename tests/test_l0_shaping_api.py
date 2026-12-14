"""L0 shaping over the Director API and tablet remote (alpha101)."""
import tkinter as tk
from contextlib import ExitStack
from unittest.mock import patch

import pytest

from vector1a.director import DirectorRequest, RemoteGuard
from vector1a.l0_shaping import (ADAPTIVE, AS_WRITTEN, MODE_KEYS, SOFT_REVERSALS, VIRTUAL_INERTIA,
                                 resolve_mode_name)


@pytest.mark.parametrize("raw,label", [
    ("virtual_inertia", VIRTUAL_INERTIA), ("Virtual inertia", VIRTUAL_INERTIA), ("VIRTUAL INERTIA", VIRTUAL_INERTIA),
    ("soft_reversals", SOFT_REVERSALS), ("adaptive", ADAPTIVE), ("One-Euro", ADAPTIVE),
    ("Adaptive (One-Euro)", ADAPTIVE), ("as_written", AS_WRITTEN), ("off", AS_WRITTEN),
])
def test_mode_names_resolve(raw, label):
    assert resolve_mode_name(raw) == label


@pytest.mark.parametrize("raw", ["", None, "turbo", 3])
def test_unknown_mode_names_are_rejected(raw):
    assert resolve_mode_name(raw) is None


def test_tablet_may_set_shaping_but_not_during_a_session():
    g = RemoteGuard()
    g.configure(lan_enabled=True, pin="4821", lock_during_session=True)
    assert g.authorize(address="192.168.1.50", method="POST", path="/v1/semantic/l0-shaping",
                       pin="4821", now=1) is None
    g.note_local_activity(now=10)
    assert g.authorize(address="192.168.1.50", method="POST", path="/v1/semantic/l0-shaping",
                       pin="4821", now=11)[0] == 423


def test_page_has_shaping_card():
    from vector1a.remote_page import REMOTE_PAGE_HTML as html
    assert 'id="shaping"' in html and 'id="shapingStrength"' in html
    assert '"/v1/semantic/l0-shaping", "l0_shaping"' in html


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


def test_default_is_as_written(app):
    status, state = call(app, "GET", "/v1/state")
    shaping = state["semantic"]["l0_shaping"]
    assert status == 200
    assert shaping["key"] == "as_written" and shaping["active"] is False
    assert [o["key"] for o in shaping["options"]] == list(MODE_KEYS)


def test_set_mode_and_strength_reaches_the_engine_shaper(app):
    status, reply = call(app, "POST", "/v1/semantic/l0-shaping",
                         {"l0_shaping": "virtual_inertia", "strength": "strong"})
    assert status == 200 and reply["ok"]
    assert reply["l0_shaping"]["key"] == "virtual_inertia"
    assert reply["l0_shaping"]["strength_percent"] == 85
    shaper = app.input_pipeline.shaper
    assert shaper.mode == VIRTUAL_INERTIA and shaper.strength == pytest.approx(0.85) and shaper.active
    assert app.l0_shaping_mode.get() == VIRTUAL_INERTIA  # the Live Feel box follows

    status, reply = call(app, "POST", "/v1/semantic/l0-shaping", {"strength_percent": 40})
    assert status == 200 and reply["l0_shaping"]["strength_percent"] == 40
    assert reply["l0_shaping"]["key"] == "virtual_inertia"  # mode kept when only strength is sent

    status, reply = call(app, "POST", "/v1/semantic/l0-shaping", {"l0_shaping": "Soft reversals"})
    assert reply["l0_shaping"]["added_delay_ms"] > 0

    status, reply = call(app, "POST", "/v1/semantic/l0-shaping", {"l0_shaping": "as_written"})
    assert status == 200 and app.input_pipeline.shaper.active is False


@pytest.mark.parametrize("body", [{}, {"l0_shaping": "turbo"}, {"strength": "max"},
                                  {"strength_percent": 101}, {"strength_percent": "50"},
                                  {"strength_percent": True}, {"strength_percent": float("nan")}])
def test_bad_bodies_change_nothing(app, body):
    before = (app.l0_shaping_mode.get(), app.l0_shaping_strength_percent.get())
    status, reply = call(app, "POST", "/v1/semantic/l0-shaping", body)
    assert status == 400 and reply["ok"] is False
    assert (app.l0_shaping_mode.get(), app.l0_shaping_strength_percent.get()) == before


def test_capabilities_and_remote_state_list_shaping(app):
    _, caps = call(app, "GET", "/v1/capabilities")
    entry = caps["commands"]["semantic_profiles"]["l0_shaping"] if "semantic_profiles" in caps["commands"] \
        else next(v["l0_shaping"] for v in caps["commands"].values() if isinstance(v, dict) and "l0_shaping" in v)
    assert entry["endpoint"] == "/v1/semantic/l0-shaping"
    assert {m["key"] for m in entry["modes"]} == set(MODE_KEYS)
    _, remote = call(app, "GET", "/v1/remote/state")
    assert remote["l0_shaping"]["strength_presets"] == {"gentle": 25, "medium": 50, "strong": 85}
