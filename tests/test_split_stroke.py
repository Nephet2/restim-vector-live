"""Unit tests for Dual-Box Split-Stroke Cascade (0-50% Primary <-> 50-100% Prostate)."""
import math
import pytest

from vector1a.motion import MotionMode
from vector1a.split_stroke import split_prostate_arc, split_stroke


def test_split_prostate_arc_hugs_outer_circle():
    for orig_beta, expected_side in ((0.2, -1), (0.8, 1)):
        for i in range(101):
            a, b = split_prostate_arc(i / 100.0, orig_beta=orig_beta)
            radius = math.hypot(a - 0.5, b - 0.5)
            assert radius == pytest.approx(0.5, abs=1e-6)
            if 0 < i < 100:
                assert (b - 0.5) * expected_side > 0.0


def test_split_prostate_arc_mode2_full_240_abc_sweep():
    # Mode 2 (TOP_LEFT_BOTTOM_RIGHT): 240 deg sweep from A -> B -> C on radius 0.5
    pts = [split_prostate_arc(i / 100.0, prostate_mode=MotionMode.TOP_LEFT_BOTTOM_RIGHT) for i in range(101)]
    for a, b in pts:
        assert math.hypot(a - 0.5, b - 0.5) == pytest.approx(0.5, abs=1e-6)
    # Must span both left (B, beta < 0.1) and right (C, beta > 0.9) — not stuck at 6 o'clock!
    assert min(b for _, b in pts) < 0.1
    assert max(b for _, b in pts) > 0.9


def test_split_stroke_default_steady_volume_no_snap():
    # Default idle_floor=1.0 keeps both volumes steady (no painful 0% -> max% snap)
    for i in range(101):
        r = split_stroke(i / 100.0, split=0.50, crossfade=0.16)
        assert r.primary_weight == pytest.approx(1.0)
        assert r.prostate_weight == pytest.approx(1.0)


def test_split_stroke_endpoints_and_midpoint():
    # Default top-down funscript orientation:
    #   Upper half (0.50..1.00) -> Primary; Lower half (0.00..0.50) -> Prostate.
    r0 = split_stroke(0.0, split=0.50, crossfade=0.16, idle_floor=0.0)
    assert r0.prostate_l0 == pytest.approx(0.0)
    assert r0.primary_l0 == pytest.approx(0.0)
    assert r0.prostate_weight == pytest.approx(1.0)
    assert r0.primary_weight == pytest.approx(0.0)

    # Quarter stroke (0.25): Prostate at 50% of its span, full weight; Primary muted
    r25 = split_stroke(0.25, split=0.50, crossfade=0.16, idle_floor=0.0)
    assert r25.prostate_l0 == pytest.approx(0.5)
    assert r25.prostate_weight == pytest.approx(1.0)
    assert r25.primary_weight == pytest.approx(0.0)

    # Exact midpoint (0.50): 50/50 cosine crossfade, sum == 1.0
    r50 = split_stroke(0.50, split=0.50, crossfade=0.16, idle_floor=0.0)
    assert r50.prostate_l0 == pytest.approx(1.0)
    assert r50.primary_l0 == pytest.approx(0.0)
    assert r50.primary_weight == pytest.approx(0.5)
    assert r50.prostate_weight == pytest.approx(0.5)

    # Three-quarter stroke (0.75): Primary at 50% of its span, full weight; Prostate muted
    r75 = split_stroke(0.75, split=0.50, crossfade=0.16, idle_floor=0.0)
    assert r75.primary_l0 == pytest.approx(0.5)
    assert r75.primary_weight == pytest.approx(1.0)
    assert r75.prostate_weight == pytest.approx(0.0)

    # Top of stroke (1.0): Primary at 1.0, full weight; Prostate muted
    r100 = split_stroke(1.0, split=0.50, crossfade=0.16, idle_floor=0.0)
    assert r100.primary_l0 == pytest.approx(1.0)
    assert r100.primary_weight == pytest.approx(1.0)
    assert r100.prostate_weight == pytest.approx(0.0)


def test_split_stroke_crossfade_conservation_and_monotonicity():
    prev_p = 0.0
    prev_s = 1.0
    for i in range(101):
        res = split_stroke(i / 100.0, split=0.50, crossfade=0.20, idle_floor=0.0)
        assert res.primary_weight + res.prostate_weight == pytest.approx(1.0, abs=1e-9)
        assert res.primary_weight >= prev_p - 1e-12
        assert res.prostate_weight <= prev_s + 1e-12
        prev_p, prev_s = res.primary_weight, res.prostate_weight


def test_split_stroke_hard_cut_and_invert():
    r_lo = split_stroke(0.49, split=0.50, crossfade=0.0, idle_floor=0.0)
    assert r_lo.prostate_weight == 1.0 and r_lo.primary_weight == 0.0
    r_hi = split_stroke(0.50, split=0.50, crossfade=0.0, idle_floor=0.0)
    assert r_hi.prostate_weight == 0.0 and r_hi.primary_weight == 1.0

    # Swapped halves: Primary takes 0-50%, Prostate takes 50-100%
    inv = split_stroke(0.25, split=0.50, crossfade=0.16, invert_boxes=True, idle_floor=0.0)
    assert inv.primary_l0 == pytest.approx(0.5)
    assert inv.primary_weight == pytest.approx(1.0)
    assert inv.prostate_weight == pytest.approx(0.0)
