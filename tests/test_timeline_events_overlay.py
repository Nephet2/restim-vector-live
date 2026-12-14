"""Tests for timeline .events.yml overlay and expanded tablet Events & Effects UI."""
from __future__ import annotations

from vector1a.director import REMOTE_POST_PATHS
from vector1a.events import EventEngine
from vector1a.remote_page import REMOTE_PAGE_HTML


def test_event_engine_loads_and_applies_edger_events_yml(tmp_path):
    events_yml = tmp_path / "clip.events.yml"
    events_yml.write_text(
        "events:\n"
        "  - time: 1000\n"
        "    name: volume_shift\n"
        "    params:\n"
        "      duration_ms: 4000\n"
        "      shift_start: 0.15\n"
        "      shift_end: 0.15\n",
        encoding="utf-8",
    )
    engine = EventEngine()
    loaded = engine.load_events_file(events_yml)
    assert loaded.event_count == 1
    assert engine.step_count >= 1

    # Outside window: unchanged
    before = engine.apply(500, {"volume": 0.50})
    assert abs(before["volume"] - 0.50) < 1e-9
    assert engine.active_event_names(500) == []

    # Inside window: +0.15 additive shift
    during = engine.apply(2000, {"volume": 0.50})
    assert abs(during["volume"] - 0.65) < 1e-6
    assert engine.active_event_names(2000) == ["volume_shift"]


def test_remote_paths_and_expanded_events_card():
    assert "/v1/timeline-events" in REMOTE_POST_PATHS
    assert "/v1/effect/cancel" in REMOTE_POST_PATHS
    assert "/v1/effect" in REMOTE_POST_PATHS
    # Security invariant: raw /v1/event/trigger remains loopback-only
    assert "/v1/event/trigger" not in REMOTE_POST_PATHS

    for marker in ("events-card", "Events &amp; Effects", "tlEventsToggle", "customEvents", "cancelEventsBtn"):
        assert marker in REMOTE_PAGE_HTML


# ---- "More library events" drawer (2026-12-15) ------------------------------------------------------
from vector1a.app import VectorApp  # noqa: E402
from vector1a.events import load_director_event_policy  # noqa: E402


def _bare_app():
    """A VectorApp shell with just the event engine and the curated policy (no Tk)."""
    app = object.__new__(VectorApp)
    app.event_engine = EventEngine()
    catalog, _overrides, low, high = load_director_event_policy()
    app.DIRECTOR_EVENT_CATALOG = catalog
    app.DIRECTOR_EVENT_MIN_SECONDS, app.DIRECTOR_EVENT_MAX_SECONDS = low, high
    return app


def test_library_catalog_excludes_curated_placeholders_and_test_items():
    app = _bare_app()
    library = app._library_events_catalog()
    curated = set(VectorApp.EFFECTS) | set(app.DIRECTOR_EVENT_CATALOG)
    assert not curated & set(library)
    assert "test_slaps" not in library
    assert "CH_normal" not in library                      # no steps: a placeholder
    for name in library:
        assert app.event_engine.definitions[name]["steps"]
    # every recipe in the file is curated, in the drawer, or deliberately left out
    left_out = set(app.event_engine.definitions) - curated - set(library)
    assert left_out == {"test_slaps", "CH_normal"}
    # the stroke-section recipes have real steps, so they are playable library events
    for name in ("lube", "stay", "slow-stroke", "medium-stroke", "fast-stroke", "rest-stroke", "tranquil"):
        assert name in library


def test_library_families_and_durations():
    app = _bare_app()
    library = app._library_events_catalog()
    assert library["mcb_obey"][0] == "MCB"
    assert library["clutch_reward"][0] == "Clutch"
    assert library["CH_edge"][0] == "CH"
    for name in ("mcb_extract", "mcb_extract_4p", "mcb_extract_beat", "mcb_extract_4p_beat"):
        assert library[name][0] == "4-Phase / Extract", name
    for name in ("edge", "slow", "fast", "stop", "rest"):
        assert library[name][0] == "Classic", name
    assert library["CH_slow-tease"][1] == "Slow tease"
    assert library["mcb_extract"][2] == 60.0               # 265 s recipe, capped to the Director window
    assert all(2.0 <= seconds <= 60.0 for _f, _l, seconds in library.values())
    groups = app._library_groups_state()
    assert [g["group"] for g in groups] == ["MCB", "Clutch", "CH", "4-Phase / Extract", "Classic"]
    assert sum(len(g["items"]) for g in groups) == len(library)
    for g in groups:
        for item in g["items"]:
            assert set(item) == {"effect", "label", "default_seconds"}


def test_every_library_event_expands_in_the_director_window():
    app = _bare_app()
    for name, (_family, _label, seconds) in app._library_events_catalog().items():
        assert app.event_engine.schedule_trigger(name, {"duration_ms": int(seconds * 1000)}, 0.0), name
        app.event_engine.clear_triggers()


def test_director_catalog_stays_curated_and_trigger_stays_loopback():
    catalog, _o, _l, _h = load_director_event_policy()
    assert len(catalog) == 24
    assert "mcb_obey" not in catalog and "stop" not in catalog and "mcb_extract" not in catalog
    assert "/v1/event/trigger" not in REMOTE_POST_PATHS
    assert "/v1/effect" in REMOTE_POST_PATHS


def test_page_has_library_drawer():
    for marker in ('<details id="libraryDrawer">', "More library events", "libraryGroups", "library_groups"):
        assert marker in REMOTE_PAGE_HTML


# ---- calibrated library events (2026-12-15) ----------------------------------------------------------
CALIBRATED = ("mcb_edge", "clutch_spike", "clutch_tantalize", "CH_cum_tease", "cum", "mcb_orgasm_countdown",
              "corrupt_4p", "mcb_denial", "ruin")
_BASE = {"volume": 0.67, "volume-prostate": 0.67, "pulse_frequency": 0.5, "pulse_width": 0.5, "alpha": 0.5,
         "e1": 0.5, "e2": 0.5, "e3": 0.5, "e4": 0.5}


def _swing(name, overrides, seconds):
    engine = EventEngine()
    assert engine.schedule_trigger(name, dict(overrides, duration_ms=int(seconds * 1000)), 0.0), name
    low = high = 0.0
    spread = 0.0
    t = 0.0
    while t <= seconds:
        out = engine.apply_triggers(t, dict(_BASE))
        low = min(low, out["volume"] - 0.67)
        high = max(high, out["volume"] - 0.67)
        spread = max(spread, max(abs(out[k] - 0.5) for k in ("e1", "e2", "e3", "e4")))
        t += 0.02
    return low, high, spread


def test_calibrated_events_are_curated_and_out_of_the_drawer():
    catalog, overrides, _l, _h = load_director_event_policy()
    library = _bare_app()._library_events_catalog()
    for name in CALIBRATED:
        assert name in catalog, name
        assert name not in library, name


def test_calibrated_strengths_match_the_curated_range():
    """Volume swings like Throb (0.20) without the raw +/-0.33 or +0.30 peaks; no modulation above 10 Hz."""
    catalog, overrides, _l, _h = load_director_event_policy()
    for name in ("mcb_edge", "clutch_spike", "clutch_tantalize", "CH_cum_tease", "cum", "mcb_orgasm_countdown"):
        low, high, _spread = _swing(name, overrides.get(name, {}), catalog[name][2])
        assert 0.15 <= max(high, -low) <= 0.21, (name, low, high)
    assert _swing("mcb_denial", overrides["mcb_denial"], 8.0)[0] <= -0.24
    assert _swing("corrupt_4p", overrides["corrupt_4p"], 30.0)[2] >= 0.3
    assert overrides["clutch_spike"]["spike_freq"] <= 10
    assert overrides["clutch_tantalize"]["tease_freq"] <= 10


def test_active_line_uses_button_labels():
    """2026-12-15: Scramble showed as "Active: corrupt_4p"."""
    assert "fxLabels[id] || id" in REMOTE_PAGE_HTML
    assert "Waiting for the script to move" in REMOTE_PAGE_HTML and "j.held" in REMOTE_PAGE_HTML
