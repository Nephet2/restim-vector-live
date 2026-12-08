from collections import deque

from vector1a.app import VectorApp


class _Flag:
    def __init__(self, value):
        self.value = value

    def get(self):
        return self.value


class _Events:
    def __init__(self, accepted=True):
        self.accepted = accepted
        self.calls = []

    def schedule_trigger(self, event, params, activate_at):
        self.calls.append((event, params, activate_at))
        return self.accepted


def _app(enabled=True):
    app = object.__new__(VectorApp)
    app.director_events_enabled = _Flag(enabled)
    app.event_engine = _Events()
    app._director_event_history = deque(maxlen=12)
    return app


def test_director_event_requires_operator_opt_in():
    status, response = _app(False)._trigger_director_event({"event": "mcb_tease"})
    assert status == 409
    assert response["ok"] is False


def test_director_event_rejects_unknown_recipe_and_unbounded_duration():
    app = _app()
    assert app._trigger_director_event({"event": "mcb_extract"})[0] == 400
    assert app._trigger_director_event({"event": "mcb_tease", "duration_seconds": 61})[0] == 400


def test_director_event_accepts_up_to_sixty_seconds():
    # 2026-12-05: the user asked for events up to 60 s (was 30 s).
    app = _app()
    status, _response = app._trigger_director_event({"event": "mcb_tease", "duration_seconds": 60})
    assert status == 202
    assert app.event_engine.calls[0][1]["duration_ms"] == 60000


def test_director_event_uses_curated_params_and_records_acceptance():
    app = _app()
    status, response = app._trigger_director_event(
        {"event": "mcb_tease", "duration_seconds": 8})
    assert status == 202
    assert response["accepted"] is True
    event, params, _activate_at = app.event_engine.calls[0]
    assert event == "mcb_tease"
    assert params == {"tease_amplitude": 0.15, "duration_ms": 8000}
    assert app._director_event_history[-1]["event"] == "mcb_tease"


def test_director_event_strengths_doubled_2026_12_06():
    # The user could barely feel events at the alpha77 strengths; about double (still below the raw recipes).
    o = VectorApp.DIRECTOR_EVENT_PARAM_OVERRIDES
    assert o["mcb_throb"] == {"throb_amplitude": 0.20}
    assert o["mcb_tease"] == {"tease_amplitude": 0.15}
    assert o["clutch_tranquil"] == {"calm_amplitude": 0.15}
    assert o["mcb_intensity_build"] == {"end_boost": 0.15}
    assert o["mcb_calm"] == {"calm_amplitude": 0.12}
    assert o["mcb_release"] == {"volume_drop": -0.15}
    assert o["clutch_pulse_wobble"] == {"wobble_amplitude": 10}
    assert o["pulse_width_shift"] == {"shift_start": 15, "shift_end": 15}
