"""Tablet remote (alpha100): RemoteGuard rules, the HTTP layer, and the level raise cap."""
import json
import socket
import threading
import time
import urllib.error
import urllib.request

import pytest

from vector1a.app import VectorApp
from vector1a.director import (DirectorBridge, DirectorServer, RemoteGuard, is_loopback_address,
                               new_remote_pin)

LAN = "192.168.1.50"


def _guard(**kw):
    g = RemoteGuard()
    g.configure(lan_enabled=kw.get("lan", True), pin=kw.get("pin", "4821"),
                lock_during_session=kw.get("lock", True))
    return g


def test_loopback_detection():
    assert is_loopback_address("127.0.0.1")
    assert is_loopback_address("::1")
    assert is_loopback_address("::ffff:127.0.0.1")
    assert not is_loopback_address("192.168.1.2")
    assert not is_loopback_address("not-an-ip")


def test_pin_is_four_digits():
    for _ in range(50):
        pin = new_remote_pin()
        assert len(pin) == 4 and pin.isdigit()


def test_loopback_keeps_existing_behaviour_without_pin():
    g = _guard(lan=False)
    assert g.authorize(address="127.0.0.1", method="POST", path="/v1/passage/plan", pin=None, now=1) is None


def test_lan_requests_refused_while_remote_off():
    g = _guard(lan=False)
    assert g.authorize(address=LAN, method="POST", path="/v1/stop", pin="4821", now=1)[0] == 403


def test_lan_only_reaches_allowlisted_paths():
    g = _guard()
    for path in ("/v1/passage/plan", "/v1/event/trigger", "/v1/vacuglide", "/v1/director/level"):
        assert g.authorize(address=LAN, method="POST", path=path, pin="4821", now=1)[0] == 404
    assert g.authorize(address=LAN, method="GET", path="/v1/state", pin="4821", now=1)[0] == 404
    assert g.authorize(address=LAN, method="POST", path="/v1/resume", pin="4821", now=1) is None
    assert g.authorize(address=LAN, method="GET", path="/v1/remote/state", pin="4821", now=1) is None


def test_wrong_pin_locks_out_that_device_for_a_minute():
    g = _guard()
    for i in range(4):
        assert g.authorize(address=LAN, method="POST", path="/v1/stop", pin="0000", now=10 + i)[0] == 401
    assert g.authorize(address=LAN, method="POST", path="/v1/stop", pin="0000", now=15)[0] == 401
    # Fifth miss locks the address: even the right PIN waits.
    assert g.authorize(address=LAN, method="POST", path="/v1/stop", pin="4821", now=16)[0] == 429
    assert g.authorize(address="192.168.1.51", method="POST", path="/v1/stop", pin="4821", now=16) is None
    assert g.authorize(address=LAN, method="POST", path="/v1/stop", pin="4821", now=80) is None


def test_many_wrong_pins_pause_the_remote_for_everyone():
    g = _guard()
    for i in range(RemoteGuard.GLOBAL_FAILURES):
        g.authorize(address=f"10.0.{i // 200}.{i % 200}", method="POST", path="/v1/stop", pin="0000", now=100 + i)
    assert g.authorize(address="10.9.9.9", method="POST", path="/v1/stop", pin="4821", now=140)[0] == 429
    assert g.authorize(address="10.9.9.9", method="POST", path="/v1/stop", pin="4821", now=500) is None


def test_session_lock_leaves_only_stop():
    g = _guard()
    g.authorize(address="127.0.0.1", method="GET", path="/v1/state", pin=None, now=50)  # Gwendolyn polls
    assert g.authorize(address=LAN, method="POST", path="/v1/resume", pin="4821", now=55)[0] == 423
    assert g.authorize(address=LAN, method="POST", path="/v1/remote/levels", pin="4821", now=55)[0] == 423
    assert g.authorize(address=LAN, method="POST", path="/v1/stop", pin="4821", now=55) is None
    assert g.authorize(address=LAN, method="GET", path="/v1/remote/state", pin="4821", now=55) is None
    assert g.status(now=55)["locked"] is True
    # The session goes quiet: the remote unlocks by itself.
    assert g.authorize(address=LAN, method="POST", path="/v1/resume", pin="4821", now=50 + 21) is None


def test_session_lock_can_be_turned_off_and_ignores_the_remote_page_itself():
    g = _guard(lock=False)
    g.note_local_activity(now=50)
    assert g.authorize(address=LAN, method="POST", path="/v1/resume", pin="4821", now=51) is None
    g = _guard()
    g.authorize(address="127.0.0.1", method="GET", path="/v1/remote/state", pin="4821", remote_client=True, now=50)
    assert not g.session_active(now=51)


def test_new_pin_clears_lockouts():
    g = _guard()
    for i in range(5):
        g.authorize(address=LAN, method="POST", path="/v1/stop", pin="0000", now=10 + i)
    g.configure(lan_enabled=True, pin="1111", lock_during_session=True)
    assert g.authorize(address=LAN, method="POST", path="/v1/stop", pin="1111", now=16) is None


# ----- HTTP layer -------------------------------------------------------------------------------

def _responder(bridge, stop_event, reply=None):
    def run():
        while not stop_event.is_set():
            try:
                req = bridge.get_nowait()
            except Exception:
                time.sleep(0.005)
                continue
            req.status, req.response = 200, dict(reply or {"ok": True, "path": req.path})
            req.completed.set()
    t = threading.Thread(target=run, daemon=True)
    t.start()
    return t


def _call(url, method="GET", headers=None, body=None):
    data = None if body is None else json.dumps(body).encode()
    req = urllib.request.Request(url, data=data, method=method, headers=dict(headers or {}))
    if data is not None:
        req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=3) as r:
            return r.status, r.read(), dict(r.headers)
    except urllib.error.HTTPError as e:
        return e.code, e.read(), dict(e.headers)


@pytest.fixture
def server():
    bridge = DirectorBridge()
    srv = DirectorServer(bridge)
    srv.guard.configure(lan_enabled=False, pin="4821", lock_during_session=True)
    stop = threading.Event()
    _responder(bridge, stop)
    yield srv
    stop.set()
    srv.stop()


def test_remote_page_served_on_loopback(server):
    host, port = server.start("127.0.0.1", 0)
    status, body, headers = _call(f"http://{host}:{port}/remote")
    assert status == 200 and b"STOP ALL" in body
    assert headers["Content-Type"].startswith("text/html")
    assert "default-src 'none'" in headers["Content-Security-Policy"]
    status, body, _ = _call(f"http://{host}:{port}/remote/manifest.webmanifest")
    assert status == 200 and json.loads(body)["start_url"] == "/remote"


def test_remote_state_adds_lock_status(server):
    host, port = server.start("127.0.0.1", 0)
    status, body, _ = _call(f"http://{host}:{port}/v1/remote/state", headers={"X-Vector-Remote": "1"})
    payload = json.loads(body)
    assert status == 200 and payload["path"] == "/v1/remote/state"
    assert payload["remote"]["lan_enabled"] is False


def test_cross_site_and_rebinding_requests_refused(server):
    host, port = server.start("127.0.0.1", 0)
    url = f"http://{host}:{port}/v1/remote/levels"
    status, _, _ = _call(url, "POST", {"Origin": "http://evil.example"}, {"base_volume": 0.5})
    assert status == 403
    status, _, _ = _call(url, "POST", {"Host": f"evil.example:{port}"}, {"base_volume": 0.5})
    assert status == 403
    status, _, _ = _call(f"http://{host}:{port}/remote", headers={"Host": f"evil.example:{port}"})
    assert status == 403
    # The page itself (same origin) still needs the PIN even on this PC.
    same = {"Origin": f"http://{host}:{port}"}
    assert _call(url, "POST", same, {"base_volume": 0.5})[0] == 401
    assert _call(url, "POST", {**same, "X-Vector-Pin": "0000"}, {"base_volume": 0.5})[0] == 401
    assert _call(url, "POST", {**same, "X-Vector-Pin": "4821"}, {"base_volume": 0.5})[0] == 200


def test_plain_loopback_bind_still_refuses_lan_host(server):
    with pytest.raises(ValueError, match="loopback-only"):
        server.start("0.0.0.0", 0)


def _lan_ip():
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("10.255.255.255", 1))
            ip = s.getsockname()[0]
    except OSError:
        return None
    return None if ip.startswith("127.") or ip == "0.0.0.0" else ip


def test_lan_bind_requires_pin_from_other_addresses(server):
    ip = _lan_ip()
    if ip is None:
        pytest.skip("no LAN interface")
    server.guard.configure(lan_enabled=True, pin="4821", lock_during_session=False)
    _, port = server.start("127.0.0.1", 0, lan_remote=True)
    assert server.address[0] == "0.0.0.0"
    base = f"http://{ip}:{port}"
    assert _call(base + "/remote")[0] == 200
    assert _call(base + "/v1/remote/state")[0] == 401
    assert _call(base + "/v1/remote/state", headers={"X-Vector-Pin": "4821"})[0] == 200
    assert _call(base + "/v1/state", headers={"X-Vector-Pin": "4821"})[0] == 404
    assert _call(base + "/v1/stop", "POST", {"X-Vector-Pin": "4821"}, {})[0] == 200


# ----- Level raise cap ---------------------------------------------------------------------------

class _Var:
    def __init__(self, v):
        self.v = v

    def get(self):
        return self.v

    def set(self, v):
        self.v = v


class _Applier:
    def __init__(self, ok=True):
        self.ok = ok
        self.calls = 0

    def commit(self, save=True):
        self.calls += 1
        return self.ok


class _App:
    REMOTE_MAX_RAISE = VectorApp.REMOTE_MAX_RAISE

    def __init__(self, ok=True):
        self.four_phase_volume_ceiling = _Var(0.30)
        self.volume = _Var(0.70)
        self.applier = _Applier(ok)


def test_levels_lower_freely_and_raise_at_most_ten_percent():
    app = _App()
    status, payload = VectorApp._remote_levels(app, {"primary_ceiling": 1.0, "base_volume": 0.10})
    assert status == 200 and payload["clamped"] is True
    assert app.four_phase_volume_ceiling.get() == pytest.approx(0.40)
    assert app.volume.get() == pytest.approx(0.10)
    status, payload = VectorApp._remote_levels(app, {"primary_ceiling": 0.45})
    assert payload["clamped"] is False and app.four_phase_volume_ceiling.get() == pytest.approx(0.45)


@pytest.mark.parametrize("body", [{}, {"volume": 0.5}, {"base_volume": "0.5"}, {"base_volume": True},
                                  {"base_volume": float("nan")}, None])
def test_levels_reject_bad_bodies(body):
    app = _App()
    status, _ = VectorApp._remote_levels(app, body)
    assert status == 400 and app.volume.get() == 0.70 and app.applier.calls == 0


def test_levels_roll_back_when_vector_refuses():
    app = _App(ok=False)
    status, _ = VectorApp._remote_levels(app, {"base_volume": 0.6})
    assert status == 409 and app.volume.get() == 0.70


def test_texture_and_variation_reachable_from_tablet_but_lockable():
    g = _guard()
    for path in ("/v1/semantic/texture", "/v1/semantic/variation"):
        assert g.authorize(address=LAN, method="POST", path=path, pin="4821", now=1) is None
    g.note_local_activity(now=100)
    for path in ("/v1/semantic/texture", "/v1/semantic/variation"):
        assert g.authorize(address=LAN, method="POST", path=path, pin="4821", now=101)[0] == 423


def test_page_uses_buttons_and_flags_four_phase_controls():
    from vector1a.remote_page import REMOTE_PAGE_HTML as html
    assert "<select" not in html
    for chip_id, path in (("texture", "/v1/semantic/texture"), ("variation", "/v1/semantic/variation"),
                          ("symphony", "/v1/semantic/symphony-mix"), ("primarySpatial", "/v1/semantic/primary-spatial"),
                          ("topFocus", "/v1/semantic/top-focus"), ("bottomFocus", "/v1/semantic/bottom-focus")):
        assert f'id="{chip_id}"' in html and f'"{path}"' in html
    assert "4-phase only" in html and "On 3-phase they have no effect" in html
    assert "not captured in Vector yet" in html


def test_primary_spatial_reachable_from_tablet():
    g = _guard()
    assert g.authorize(address=LAN, method="POST", path="/v1/semantic/primary-spatial", pin="4821", now=1) is None


def test_remote_page_includes_live_cockpit_and_conductor_ribbon():
    from vector1a.remote_page import REMOTE_PAGE_HTML as html
    for elem_id in ("modeBtn", "conductorCard", "condStage", "condRule", "condNext",
                    "condCanvas", "cockpitSofter", "cockpitStronger", "cockpitSkip"):
        assert f'id="{elem_id}"' in html


def test_conductor_remote_state_reports_stage_segments_and_events():
    from vector1a.event_planner import ArcSegment, EventPlan, PlannedEvent

    class _StubTimeline:
        loaded = True
        def position_seconds(self):
            return 195.0

    class _StubRules:
        def status_dict(self):
            return {"active_rule": "Deep Thrust"}

    class _StubApp:
        def __init__(self):
            self.timeline = _StubTimeline()
            self.activity_rules_engine = _StubRules()
            self.activity_rules_enabled = _Var(True)
            self._event_plan = EventPlan(
                duration_s=300.0,
                density="Balanced",
                segments=[
                    ArcSegment(0.0, 120.0, "calm", "slow", "upper tease", 0.2),
                    ArcSegment(120.0, 240.0, "peak", "fast", "full depth", 0.9),
                    ArcSegment(240.0, 300.0, "rest", "resting", "mid rhythm", 0.1),
                ],
                events=[
                    PlannedEvent(190_000, "mcb_throb", 14_000, "peak", "Peak swell"),
                ],
                arc_summary="calm -> peak -> rest",
            )

    payload = VectorApp._conductor_remote_state(_StubApp())
    assert payload["stage"] == "peak_swell"
    assert payload["active_rule"] == "Deep Thrust"
    assert payload["activity_rules_enabled"] is True
    assert payload["position_seconds"] == 195.0
    assert payload["duration_seconds"] == 300.0
    assert len(payload["segments"]) == 3
    assert payload["planned_events"] == [{"t": 190.0, "d": 14.0, "n": "mcb_throb", "p": "peak"}]
