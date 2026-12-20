"""Tests for p10/p90 waveform metrics, Thorndahl lookahead scheduling, and 3-phase L0 invert."""
from __future__ import annotations

import json
import math

from vector1a.activity_rules import (
    ActivityRuleEngine,
    LiveL0Analyzer,
    default_activity_rules,
    rules_from_list,
    rules_to_list,
)
from vector1a.engine import VectorEngine
from vector1a.motion import MotionMode, MotionParameters
from vector1a.timeline import FunscriptTimeline


def _write_funscript(tmp_path, name: str, actions: list[dict]) -> str:
    p = tmp_path / name
    p.write_text(json.dumps({"actions": actions}), encoding="utf-8")
    return str(p)


def test_timeline_p10_p90_ignores_single_outlier_and_reports_travel_speed(tmp_path):
    # High tip teasing (70-95) with ONE brief outlier drop to 0
    actions = []
    for i in range(41):
        pos = 0 if i == 10 else (95 if i % 2 == 0 else 70)
        actions.append({"at": i * 250, "pos": pos})
    path = _write_funscript(tmp_path, "tease_outlier.funscript", actions)
    tl = FunscriptTimeline()
    tl.load(path)
    tl.set_clock_mode(FunscriptTimeline.CLOCK_MANUAL)
    tl.manual_seek(0.5)
    snap = tl.snapshot()
    now_w = snap["now"]
    # p10-p90 center stays well above 55% despite the single drop to 0
    assert now_w["center_percent"] >= 70.0
    assert now_w["amplitude_percent"] <= 40.0
    assert now_w["travel_speed_per_second"] > 0.5


def test_thorndahl_deadband_and_lookahead_scene_boundary_scheduling():
    now = [100.0]
    engine = ActivityRuleEngine(
        confirm_seconds=4.0,
        lookahead_confirm_seconds=10.0,
        min_hold_seconds=10.0,
        manual_hold_seconds=120.0,
        clock=lambda: now[0],
    )
    hj_win = {
        "activity": "active",
        "amplitude_percent": 35.0,
        "center_percent": 68.0,
        "travel_speed_per_second": 0.6,
        "mean_speed_per_second": 0.6,
        "reversals_per_second": 1.2,
        "period_cv": 0.4,
        "regularity": "moderate",
        "dwell_ratio": 0.1,
    }
    deadband_win = {
        "activity": "active",
        "amplitude_percent": 70.0,
        "center_percent": 51.0,   # inside 48-55% deadband
        "travel_speed_per_second": 1.5,
        "mean_speed_per_second": 1.5,
        "reversals_per_second": 1.6,
        "period_cv": 0.1,
        "regularity": "steady",
        "dwell_ratio": 0.02,
    }
    piv_win = {
        "activity": "active",
        "amplitude_percent": 82.0,
        "center_percent": 44.0,   # < 48% and speed >= 0.8 -> Full Stroke (PIV)
        "travel_speed_per_second": 1.9,
        "mean_speed_per_second": 1.9,
        "reversals_per_second": 2.0,
        "period_cv": 0.06,
        "regularity": "steady",
        "dwell_ratio": 0.02,
    }

    snap_hj = {
        "synced": True,
        "source": "mfp_lookahead_axis",
        "now": hj_win,
        "next_10_seconds": hj_win,
        "next_30_seconds": {"energy_trend": "steady/mixed"},
    }
    # Lookahead shows HJ right now (offset 0..12s) -> switches immediately on boundary
    wins_hj_now = [(float(i), hj_win) for i in range(13)]
    r1 = engine.evaluate(snap_hj, enabled=True, lookahead_windows=wins_hj_now)
    assert r1 is not None
    assert r1.primary_spatial == "Moving focus"

    # Deadband window (51% center, 1.5/s) -> does not trigger a switch
    now[0] += 15.0
    wins_dead = [(float(i), deadband_win) for i in range(13)]
    assert engine.evaluate(snap_hj, enabled=True, lookahead_windows=wins_dead) is None

    # PIV starts 5 s ahead and persists 10 s (offsets 5..16) -> scheduled, not switched yet
    wins_piv_ahead = [(float(i), hj_win) for i in range(5)] + [(float(i), piv_win) for i in range(5, 17)]
    assert engine.evaluate(snap_hj, enabled=True, lookahead_windows=wins_piv_ahead) is None
    assert "Scheduled" in engine.last_status

    # 5 s later, PIV arrives at offset 0 -> fires right on the scene boundary!
    now[0] += 5.0
    wins_piv_now = [(float(i), piv_win) for i in range(12)]
    r2 = engine.evaluate(snap_hj, enabled=True, lookahead_windows=wins_piv_now)
    assert r2 is not None
    assert r2.name == "Full Stroke (PIV)"
    assert r2.primary_spatial == "Depth spread"

    # Manual override holds for 120 s
    engine.notify_manual_override()
    now[0] += 60.0
    assert engine.evaluate(snap_hj, enabled=True, lookahead_windows=wins_hj_now) is None
    assert "Manual hold" in engine.last_status


def test_live_l0_fallback_p10_p90_and_serialization():
    analyzer = LiveL0Analyzer(window_seconds=8.0)
    t = 0.0
    for i in range(60):
        t = i * 0.1
        val = 0.45 + 0.40 * math.sin(2.0 * math.pi * 1.2 * t)
        analyzer.observe(val, t)
    feat = analyzer.features(t)
    assert feat is not None
    assert feat.activity == "active"
    assert feat.amplitude_percent >= 65.0
    assert 40.0 <= feat.center_percent <= 50.0
    assert feat.travel_speed >= 0.8

    raw = rules_to_list(default_activity_rules())
    restored = rules_from_list(raw)
    assert [r.name for r in restored] == [r.name for r in default_activity_rules()]


def test_three_phase_invert_mirrors_alpha_beta_without_inverting_output_l0():
    now = [10.0]
    samples_normal = []
    samples_inverted = []

    def _run(invert: bool, bucket: list):
        eng = VectorEngine(bucket.append, clock=lambda: now[0])
        eng.configure(
            rate_hz=50, lookahead_seconds=0.1, volume=0.7,
            mode=MotionMode.CIRCULAR, params=MotionParameters(),
            three_phase_invert=invert,
        )
        eng.resume()
        eng.receive_l0(0.85, 0, received_at=10.0)
        eng.step(10.0)
        return eng._queue[0][2]

    s_norm = _run(False, samples_normal)
    s_inv = _run(True, samples_inverted)
    # output_l0 stays un-inverted so 4-phase (E1-E4) is completely unaffected!
    assert abs(s_norm.output_l0 - s_inv.output_l0) < 1e-6
    # 3-phase alpha is mirrored around 0.5!
    assert abs((s_norm.alpha - 0.5) + (s_inv.alpha - 0.5)) < 1e-5


def test_energy_band_dwell_filter_and_secondary_spatial_actions():
    from vector1a.activity_rules import ActivityRule, features_from_window

    now = [200.0]
    rules = [
        ActivityRule(
            name="Edge Hold",
            min_dwell=35.0,
            max_dwell=100.0,
            secondary_spatial="Anal Focus",
            top_focus="Tip Focus",
            entry_effect="shiver",
        ),
        ActivityRule(
            name="Peak PIV",
            min_center=0.0,
            max_center=48.0,
            min_travel_speed=0.8,
            energy_band="challenging+",
            primary_spatial="Depth spread",
            secondary_spatial="Prostate Focus",
            prostate_mode="Classic prostate",
        ),
    ]
    eng = ActivityRuleEngine(
        rules=rules,
        lookahead_confirm_seconds=5.0,
        min_hold_seconds=5.0,
        clock=lambda: now[0],
    )

    hold_win = {
        "activity": "active",
        "amplitude_percent": 40.0,
        "center_percent": 50.0,
        "travel_speed_per_second": 0.9,
        "dwell_ratio": 0.45,
        "energy_score": 30.0,
        "energy_band": "moderate",
    }
    peak_piv_win = {
        "activity": "active",
        "amplitude_percent": 85.0,
        "center_percent": 42.0,
        "travel_speed_per_second": 2.1,
        "dwell_ratio": 0.05,
        "energy_score": 82.0,
        "energy_band": "testing",
    }

    f_peak = features_from_window(peak_piv_win)
    assert f_peak is not None
    assert f_peak.energy_band == "testing"
    assert f_peak.dwell_percent == 5.0
    assert "Energy testing" in f_peak.summary()

    snap = {"synced": True, "source": "timeline", "now": hold_win, "next_10_seconds": hold_win}
    r1 = eng.evaluate(snap, enabled=True, lookahead_windows=[(float(i), hold_win) for i in range(8)])
    assert r1 is not None
    assert r1.name == "Edge Hold"
    assert r1.secondary_spatial == "Anal Focus"
    assert r1.top_focus == "Tip Focus"
    assert r1.entry_effect == "shiver"

    # Staying in Edge Hold does NOT re-trigger the rule (entry_effect fires only once)
    now[0] += 10.0
    assert eng.evaluate(snap, enabled=True, lookahead_windows=[(float(i), hold_win) for i in range(8)]) is None

    # Switching into Peak PIV matches challenging+ and sets Prostate Focus
    r2 = eng.evaluate(
        {"synced": True, "source": "timeline", "now": peak_piv_win, "next_10_seconds": peak_piv_win},
        enabled=True,
        lookahead_windows=[(float(i), peak_piv_win) for i in range(8)],
    )
    assert r2 is not None
    assert r2.name == "Peak PIV"
    assert r2.secondary_spatial == "Prostate Focus"
    assert r2.prostate_mode == "Classic prostate"


def test_narration_cue_is_plain_english_without_settings_or_numbers():
    import re
    now = [300.0]
    eng = ActivityRuleEngine(
        lookahead_confirm_seconds=5.0,
        min_hold_seconds=5.0,
        clock=lambda: now[0],
    )
    hj_win = {
        "activity": "active",
        "amplitude_percent": 35.0,
        "center_percent": 68.0,
        "travel_speed_per_second": 0.6,
        "dwell_ratio": 0.40,
        "energy_score": 40.0,
        "energy_band": "moderate",
    }
    piv_win = {
        "activity": "active",
        "amplitude_percent": 85.0,
        "center_percent": 42.0,
        "travel_speed_per_second": 2.2,
        "dwell_ratio": 0.05,
        "energy_score": 82.0,
        "energy_band": "testing",
    }
    snap = {"synced": True, "source": "mfp_lookahead_axis", "now": hj_win,
            "next_10_seconds": hj_win, "next_30_seconds": {"energy_trend": "building"}}
    # Activate HJ first
    eng.evaluate(snap, enabled=True, lookahead_windows=[(float(i), hj_win) for i in range(8)])
    # Now Peak PIV is coming up 6 s ahead
    now[0] += 8.0
    wins_ahead = [(float(i), hj_win) for i in range(6)] + [(float(i), piv_win) for i in range(6, 14)]
    eng.evaluate(snap, enabled=True, lookahead_windows=wins_ahead)
    st = eng.status_dict()
    cue = st["narration_cue"]
    assert "Current feel:" in cue
    assert "Shifting soon into" in cue
    assert st["scheduled_in_seconds"] is not None
    # Must not contain numbers or Vector setting names that would trip Gwendolyn's narration filter
    assert not re.search(r"\d", cue)
    for forbidden in ("texture", "symphony", "velvet drift", "kinetic pulse", "vector", "prostate focus"):
        assert forbidden not in cue.lower()

    # Arbitrarily named custom rule MUST still produce an upcoming cue for Gwendolyn!
    from vector1a.activity_rules import ActivityRule
    custom_eng = ActivityRuleEngine(
        rules=[
            ActivityRule(name="Rule A", min_center=55.0, primary_spatial="Moving focus"),
            ActivityRule(name="My Custom Rule 5", max_center=35.0, primary_spatial="Depth spread"),
        ],
        lookahead_confirm_seconds=5.0,
        min_hold_seconds=5.0,
        clock=lambda: now[0],
    )
    low_grind = {
        "activity": "active",
        "amplitude_percent": 30.0,
        "center_percent": 22.0,
        "travel_speed_per_second": 1.1,
        "dwell_ratio": 0.10,
        "energy_score": 55.0,
        "energy_band": "challenging",
    }
    custom_eng.evaluate(snap, enabled=True, lookahead_windows=[(float(i), hj_win) for i in range(8)])
    now[0] += 8.0
    wins_custom = [(float(i), hj_win) for i in range(5)] + [(float(i), low_grind) for i in range(5, 13)]
    custom_eng.evaluate(snap, enabled=True, lookahead_windows=wins_custom)
    custom_cue = custom_eng.status_dict()["narration_cue"]
    assert "Shifting soon into" in custom_cue
    assert "deep, low grinding rhythm" in custom_cue
    assert not re.search(r"\d", custom_cue)


def test_stale_scene_auto_rotates_to_next_enabled_rule():
    from vector1a.activity_rules import ActivityRule

    now = [100.0]
    eng = ActivityRuleEngine(
        rules=[
            ActivityRule(name="Rule A", min_center=40.0, primary_spatial="Moving focus"),
            ActivityRule(name="Rule B (disabled)", enabled=False, primary_spatial="Depth spread"),
            ActivityRule(name="Rule C", max_center=20.0, primary_spatial="Depth spread"),
        ],
        lookahead_confirm_seconds=5.0,
        min_hold_seconds=10.0,
        stale_rotate_enabled=True,
        stale_rotate_seconds=30.0,
        clock=lambda: now[0],
    )
    steady_win = {
        "activity": "active",
        "amplitude_percent": 40.0,
        "center_percent": 60.0,
        "travel_speed_per_second": 0.9,
        "dwell_ratio": 0.15,
        "energy_score": 45.0,
        "energy_band": "moderate",
    }
    snap = {"synced": True, "source": "timeline", "now": steady_win, "next_10_seconds": steady_win}
    wins = [(float(i), steady_win) for i in range(8)]

    # First evaluation matches Rule A
    r1 = eng.evaluate(snap, enabled=True, lookahead_windows=wins)
    assert r1 is not None and r1.name == "Rule A"

    # 20s later: still holding Rule A, countdown shown
    now[0] += 20.0
    assert eng.evaluate(snap, enabled=True, lookahead_windows=wins) is None
    assert "next preset in" in eng.last_status

    # 11s later (31s total without sustained scene change): rotates to Rule C (skipping disabled Rule B)
    now[0] += 11.0
    r2 = eng.evaluate(snap, enabled=True, lookahead_windows=wins)
    assert r2 is not None and r2.name == "Rule C"
    assert "Auto-rotated" in eng.last_status



