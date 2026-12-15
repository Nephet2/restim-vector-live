"""Tests for funscript waveform shape metrics and Activity Auto-Switch rule engine."""
from __future__ import annotations

import json
import math

from vector1a.activity_rules import (
    ActivityRule,
    ActivityRuleEngine,
    LiveL0Analyzer,
    default_activity_rules,
    rules_from_list,
    rules_to_list,
)
from vector1a.timeline import FunscriptTimeline


def _write_funscript(tmp_path, name: str, actions: list[dict]) -> str:
    p = tmp_path / name
    p.write_text(json.dumps({"actions": actions}), encoding="utf-8")
    return str(p)


def test_timeline_window_reports_waveform_shape_metrics(tmp_path):
    # Steady full-range 1 Hz strokes (2 reversals/s) for 20 seconds
    actions = []
    for i in range(41):
        actions.append({"at": i * 500, "pos": 95 if i % 2 == 0 else 5})
    path = _write_funscript(tmp_path, "steady.funscript", actions)
    tl = FunscriptTimeline()
    tl.load(path)
    tl.set_clock_mode(FunscriptTimeline.CLOCK_MANUAL)
    tl.manual_seek(2.0)
    snap = tl.snapshot()
    now_w = snap["now"]
    assert now_w["amplitude_percent"] >= 85.0
    assert now_w["position_zone"] == "mid"
    assert now_w["regularity"] == "steady"
    assert now_w["period_cv"] <= 0.15


def test_activity_rule_engine_lookahead_persistence_and_hysteresis():
    now = [100.0]
    engine = ActivityRuleEngine(
        confirm_seconds=4.0,
        lookahead_confirm_seconds=1.5,
        min_hold_seconds=10.0,
        manual_hold_seconds=30.0,
        clock=lambda: now[0],
    )
    tip_window = {
        "activity": "active",
        "amplitude_percent": 30.0,
        "mean_position": 0.82,
        "position_zone": "top",
        "mean_speed_per_second": 0.9,
        "reversals_per_second": 1.4,
        "period_cv": 0.4,
        "regularity": "moderate",
        "dwell_ratio": 0.1,
    }
    full_window = {
        "activity": "active",
        "amplitude_percent": 88.0,
        "mean_position": 0.50,
        "position_zone": "mid",
        "mean_speed_per_second": 1.6,
        "reversals_per_second": 1.8,
        "period_cv": 0.05,
        "regularity": "steady",
        "dwell_ratio": 0.02,
    }

    # Brief tip tease that does NOT persist into next_10_seconds -> ignored
    brief_snap = {
        "synced": True,
        "source": "mfp_lookahead_axis",
        "now": tip_window,
        "next_10_seconds": full_window,
        "next_30_seconds": {"energy_trend": "steady/mixed"},
    }
    assert engine.evaluate(brief_snap, enabled=True) is None
    assert "brief in lookahead" in engine.last_status

    # Persistent tip tease -> confirms after lookahead_confirm_seconds (1.5 s)
    steady_tip_snap = {
        "synced": True,
        "source": "mfp_lookahead_axis",
        "now": tip_window,
        "next_10_seconds": tip_window,
        "next_30_seconds": {"energy_trend": "steady/mixed"},
    }
    assert engine.evaluate(steady_tip_snap, enabled=True) is None
    now[0] += 1.6
    triggered = engine.evaluate(steady_tip_snap, enabled=True)
    assert triggered is not None
    assert triggered.name == "Tip / Shallow Tease"
    assert triggered.primary_spatial == "Moving focus"

    # During min_hold_seconds (10 s), switching to Full Stroke is held
    steady_full_snap = {
        "synced": True,
        "source": "mfp_lookahead_axis",
        "now": full_window,
        "next_10_seconds": full_window,
        "next_30_seconds": {"energy_trend": "steady/mixed"},
    }
    now[0] += 3.0
    assert engine.evaluate(steady_full_snap, enabled=True) is None
    assert "Holding" in engine.last_status

    # After min_hold_seconds + confirm_seconds, switches to Steady Full Stroke
    now[0] += 8.0
    assert engine.evaluate(steady_full_snap, enabled=True) is None
    now[0] += 1.6
    triggered2 = engine.evaluate(steady_full_snap, enabled=True)
    assert triggered2 is not None
    assert triggered2.name == "Steady Full Stroke"
    assert triggered2.primary_spatial == "Depth spread"

    # Manual override pauses switching for manual_hold_seconds
    engine.notify_manual_override()
    now[0] += 5.0
    assert engine.evaluate(steady_tip_snap, enabled=True) is None
    assert "Manual hold" in engine.last_status

    # Director/Gwendolyn lock pauses switching
    now[0] += 30.0
    assert engine.evaluate(steady_tip_snap, enabled=True, director_locked=True) is None
    assert "Director/Gwendolyn" in engine.last_status


def test_live_l0_fallback_analyzer_and_serialization():
    analyzer = LiveL0Analyzer(window_seconds=10.0)
    t = 0.0
    for i in range(60):
        t = i * 0.1
        # Fast full-range sine wave (~1.25 Hz -> ~2.5 reversals/s)
        val = 0.5 + 0.45 * math.sin(2.0 * math.pi * 1.25 * t)
        analyzer.observe(val, t)
    feat = analyzer.features(t)
    assert feat is not None
    assert feat.activity == "active"
    assert feat.amplitude_percent >= 80.0
    assert feat.position_zone == "mid"
    assert feat.source == "live_l0"

    raw = rules_to_list(default_activity_rules())
    restored = rules_from_list(raw)
    assert [r.name for r in restored] == [r.name for r in default_activity_rules()]
