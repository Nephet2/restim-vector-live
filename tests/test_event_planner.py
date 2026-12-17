"""Tests for whole-script EventPlanner, EventEngine.load_events_data, and Gwendolyn arc map."""
from __future__ import annotations

import math
import re

from vector1a.event_planner import plan_funscript_events
from vector1a.events import EventEngine
from vector1a.timeline import FunscriptAction


def _build_multi_act_script() -> list[FunscriptAction]:
    """Synthetic 6-minute script: calm warm-up -> build -> pause -> intense peak."""
    actions: list[FunscriptAction] = []
    # Act 1 (0-90s): gentle slow upper teasing
    t = 0.0
    while t < 90.0:
        pos = 0.72 + 0.10 * math.sin(2.0 * math.pi * 0.25 * t)
        actions.append(FunscriptAction(t, pos))
        t += 0.5
    # Act 2 (90-180s): building speed and amplitude
    while t < 180.0:
        frac = (t - 90.0) / 90.0
        amp = 0.15 + 0.30 * frac
        freq = 0.4 + 0.9 * frac
        pos = 0.50 + amp * math.sin(2.0 * math.pi * freq * (t - 90.0))
        actions.append(FunscriptAction(t, min(1.0, max(0.0, pos))))
        t += 0.25
    # Act 3 (180-200s): quiet pause / hold
    actions.append(FunscriptAction(180.0, 0.5))
    actions.append(FunscriptAction(200.0, 0.5))
    # Act 4 (200-360s): fast full-depth peak
    t = 200.5
    while t <= 360.0:
        pos = 0.48 + 0.46 * math.sin(2.0 * math.pi * 1.4 * (t - 200.0))
        actions.append(FunscriptAction(t, min(1.0, max(0.0, pos))))
        t += 0.2
    return actions


def test_event_planner_segments_multi_act_script_and_roundtrips_yaml(tmp_path):
    actions = _build_multi_act_script()
    plan = plan_funscript_events(actions, density="Balanced")
    assert plan.duration_s >= 355.0
    assert len(plan.segments) >= 3
    assert len(plan.events) >= 2
    assert "→" in plan.arc_summary

    # Verify non-overlapping and respected minimum gap (75 s for Balanced)
    for a, b in zip(plan.events, plan.events[1:]):
        a_end_s = (a.time_ms + a.duration_ms) / 1000.0
        b_start_s = b.time_ms / 1000.0
        assert b_start_s >= a_end_s + 74.5

    # Load directly into EventEngine in memory
    engine = EventEngine()
    loaded = engine.load_events_data(plan.to_events_data(), source_label="Auto-planned")
    assert loaded.event_count == len(plan.events)
    assert engine.step_count >= len(plan.events)

    # Export to Edger-compatible YAML and reload via load_events_file
    yml_path = tmp_path / "demo.events.yml"
    yml_path.write_text(plan.to_yaml(), encoding="utf-8")
    loaded2 = engine.load_events_file(yml_path)
    assert loaded2.event_count == len(plan.events)


def test_event_planner_gwendolyn_script_analysis_and_arc_cue():
    actions = _build_multi_act_script()
    plan = plan_funscript_events(actions, density="Active")

    early = plan.script_analysis(30.0)
    assert early["available"] is True
    assert early["position_valid"] is True
    assert early["current"] is not None
    assert early["planned_events_count"] == len(plan.events)

    cue_early = plan.narration_arc_cue(30.0)
    cue_late = plan.narration_arc_cue(300.0)
    assert cue_early and cue_late
    assert cue_early != cue_late
    # Plain English only: no numbers or Vector setting names
    assert not re.search(r"\d", cue_early)
    assert not re.search(r"\d", cue_late)

    # Orchestra conductor cue: overture, pre-peak dip, counterpoint, final peak callback, lead-in
    ov = plan.orchestra_cue(20.0)
    assert ov["available"] is True
    assert ov["stage"] == "overture"
    assert ov["overture_hint"]
    assert not re.search(r"\d", ov["overture_hint"])

    peak_seg = next(s for s in plan.segments if s.phase == "peak")
    dip = plan.orchestra_cue(max(0.0, peak_seg.start_s - 20.0))
    assert dip["stage"] == "pre_peak_dip"
    assert "contrast" in dip["contrast_hint"].lower()

    at_peak = plan.orchestra_cue(peak_seg.start_s + 5.0)
    assert at_peak["stage"] in ("peak_swell", "final_peak")
    assert at_peak["counterpoint_hint"]
    assert not re.search(r"\d", at_peak["counterpoint_hint"])

    # Lead-in fires 7-14 s before a planned peak/build event
    target_ev = next(ev for ev in plan.events if ev.phase in ("peak", "build"))
    lead = plan.orchestra_cue((target_ev.time_ms / 1000.0) - 10.0)
    assert lead["lead_in"] is not None
    assert "prompt_hint" in lead["lead_in"]
    assert not re.search(r"\d", lead["lead_in"]["prompt_hint"])

