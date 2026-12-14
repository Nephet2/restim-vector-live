"""4-phase primary L0 direction: Vector checkboxes, Director API and tablet remote (alpha102)."""
import tkinter as tk
from contextlib import ExitStack
from unittest.mock import patch

import pytest

from vector1a.director import DirectorRequest, RemoteGuard


def test_tablet_may_set_direction_but_not_during_a_session():
    g = RemoteGuard()
    g.configure(lan_enabled=True, pin="4821", lock_during_session=True)
    assert g.authorize(address="192.168.1.50", method="POST", path="/v1/primary/l0-direction",
                       pin="4821", now=1) is None
    g.note_local_activity(now=10)
    assert g.authorize(address="192.168.1.50", method="POST", path="/v1/primary/l0-direction",
                       pin="4821", now=11)[0] == 423


def test_page_has_direction_in_both_cards():
    from vector1a.remote_page import REMOTE_PAGE_HTML as html
    assert 'id="primaryReverseMix"' in html and 'id="primaryReverseTop"' in html
    assert html.count('"/v1/primary/l0-direction", "reverse_l0"') == 2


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


def _checkbuttons_for(widget, variable):
    found = []
    for child in widget.winfo_children():
        if child.winfo_class() == "TCheckbutton" and str(child.cget("variable")) == str(variable):
            found.append(child)
        found.extend(_checkbuttons_for(child, variable))
    return found


def _card_of(widget):
    while widget is not None:
        if widget.winfo_class() == "TLabelframe":
            text = str(widget.cget("text"))
            if text in ("Core Motion", "Four-Phase Spatial Output"):
                return text
        widget = widget.master
    return None


def test_checkbox_in_core_motion_and_spatial_output(app):
    boxes = _checkbuttons_for(app.root, app.four_phase_invert)
    assert sorted(_card_of(b) for b in boxes) == ["Core Motion", "Four-Phase Spatial Output"]
    for box in boxes:   # not inside the Moving focus panel (hidden for other spatial models)
        parent = box.master
        while parent is not None:
            assert "Moving focus" not in str(parent.cget("text") if parent.winfo_class() == "TLabelframe" else "")
            parent = parent.master


def test_set_direction_reaches_output_config(app):
    status, reply = call(app, "POST", "/v1/primary/l0-direction", {"reverse_l0": True})
    assert status == 200 and reply["primary_l0_direction"]["reverse_l0"] is True
    assert app.four_phase_invert.get() is True
    status, reply = call(app, "POST", "/v1/primary/l0-direction", {"reverse_l0": "normal"})
    assert status == 200 and app.four_phase_invert.get() is False
    _, state = call(app, "GET", "/v1/state")
    assert state["primary_l0_direction"] == {"reverse_l0": False, "four_phase_only": True}


@pytest.mark.parametrize("body", [{}, {"reverse_l0": "maybe"}, {"reverse_l0": 3}])
def test_bad_bodies_change_nothing(app, body):
    before = app.four_phase_invert.get()
    status, reply = call(app, "POST", "/v1/primary/l0-direction", body)
    assert status == 400 and app.four_phase_invert.get() == before


def test_capabilities_and_remote_state(app):
    _, caps = call(app, "GET", "/v1/capabilities")
    assert caps["commands"]["primary_l0_direction"]["endpoint"] == "/v1/primary/l0-direction"
    _, remote = call(app, "GET", "/v1/remote/state")
    assert remote["primary_l0_direction"]["four_phase_only"] is True
