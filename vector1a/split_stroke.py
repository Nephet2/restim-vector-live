"""Dual-Box Split-Stroke Cascade (0-50% Primary <-> 50-100% Prostate with smooth crossfade).

Splits a single funscript L0 stroke (0..1) across two electrically isolated ReStim boxes
without requiring hardware clock synchronization:
  - Lower half  (0 .. split) : drives Box A across its full 0..1 electrode span.
  - Upper half  (split .. 1) : drives Box B across its full 0..1 electrode span.
  - Crossfade band (split +/- crossfade/2) : cosine power-preserving handoff so there is
    no abrupt step at the midpoint (set crossfade=0.0 for a crisp hard split).
"""
from __future__ import annotations

from dataclasses import dataclass
import math


@dataclass(frozen=True)
class SplitStrokeResult:
    primary_l0: float
    prostate_l0: float
    primary_weight: float
    prostate_weight: float


def clamp01(value: float) -> float:
    return 0.0 if value <= 0.0 else (1.0 if value >= 1.0 else float(value))


def _rotate_about_center(alpha: float, beta: float, degrees: float) -> tuple[float, float]:
    angle = math.radians(degrees)
    x, y = alpha - 0.5, beta - 0.5
    return (
        0.5 + x * math.cos(angle) - y * math.sin(angle),
        0.5 + x * math.sin(angle) + y * math.cos(angle),
    )


def split_prostate_arc(
    prostate_l0: float,
    orig_beta: float = 0.5,
    prostate_mode: object = None,
) -> tuple[float, float]:
    """Map remapped prostate_l0 (0..1) onto the active Prostate Mode's exact circular arc.

    - Mode 2 / Mode 3 (A->B->C->B->A): exact 240 deg electrode-aligned rim arc from motion.py.
    - Classic / Mode 1 / Mode 4: smooth 180 deg rim arc with stable side (no 6-o'clock side flip).
    """
    pos = clamp01(float(prostate_l0))
    mode_name = getattr(prostate_mode, "name", None) or str(prostate_mode or "")
    if mode_name in ("TOP_LEFT_BOTTOM_RIGHT", "TOP_RIGHT_BOTTOM_LEFT"):
        theta = (3.0 * math.pi / 2.0) - pos * (4.0 * math.pi / 3.0)
        alpha = 0.5 + 0.5 * math.cos(theta)
        beta = 0.5 + 0.5 * math.sin(theta)
        if mode_name == "TOP_RIGHT_BOTTOM_LEFT":
            beta = 1.0 - beta
            alpha, beta = _rotate_about_center(alpha, beta, 30.0)
        else:
            alpha, beta = _rotate_about_center(alpha, beta, -30.0)
        return clamp01(alpha), clamp01(beta)

    theta = (1.0 - pos) * math.pi  # pos=1 -> top (A, alpha=1.0), pos=0 -> bottom (alpha=0.0)
    # Keep a consistent rim side unless orig_beta is clearly on the opposite side (avoids 6-o'clock flip)
    side = -1.0 if float(orig_beta) < 0.48 else 1.0
    alpha = 0.5 + 0.5 * math.cos(theta)
    beta = 0.5 + side * 0.5 * math.sin(theta)
    return clamp01(alpha), clamp01(beta)


def split_stroke(
    l0: float,
    *,
    split: float = 0.50,
    crossfade: float = 0.16,
    invert_boxes: bool = False,
    idle_floor: float = 1.0,
) -> SplitStrokeResult:
    """Compute remapped local positions (0..1) and gentle crossfade volume weights.

    `idle_floor` (0.0..1.0, default 1.0 = steady volume with zero snapping):
      - 1.0 : both boxes keep their normal volume (no painful 0% -> max% snaps),
              while motion cascades Primary A->B->C -> Prostate A->B->C->B->A -> Primary C->B->A.
      - <1.0: smoothly ducks the waiting box down to `idle_floor` across the cosine crossfade.
    """
    pos = clamp01(float(l0))
    sp = min(0.80, max(0.20, float(split)))
    cf = min(0.40, max(0.0, float(crossfade)))
    floor = clamp01(float(idle_floor))

    # Remap each half to a full 0..1 sweep on its respective box
    low_l0 = clamp01(pos / sp)
    high_l0 = clamp01((pos - sp) / (1.0 - sp))

    # Smooth cosine crossfade centered at `sp` (w_low + w_high == 1.0 before floor)
    if cf <= 1e-6:
        if pos < sp:
            w_low, w_high = 1.0, 0.0
        else:
            w_low, w_high = 0.0, 1.0
    else:
        half = cf * 0.5
        lo = max(0.0, sp - half)
        hi = min(1.0, sp + half)
        if pos <= lo:
            w_low, w_high = 1.0, 0.0
        elif pos >= hi:
            w_low, w_high = 0.0, 1.0
        else:
            t = (pos - lo) / max(1e-9, hi - lo)
            w_low = 0.5 * (1.0 + math.cos(math.pi * t))
            w_high = 1.0 - w_low

    # Apply idle_floor so volume never snaps painfully to 0% unless explicitly requested
    w_low = floor + (1.0 - floor) * w_low
    w_high = floor + (1.0 - floor) * w_high

    # Default (invert_boxes=False): natural top-down funscript orientation
    #   Upper half (split..1.0) -> Primary (Restim 1 A->B->C down to split, then C->B->A back up)
    #   Lower half (0.0..split) -> Prostate (Restim 2 A->B->C->B->A across bottom half)
    if invert_boxes:
        return SplitStrokeResult(
            primary_l0=low_l0,
            prostate_l0=high_l0,
            primary_weight=w_low,
            prostate_weight=w_high,
        )
    return SplitStrokeResult(
        primary_l0=high_l0,
        prostate_l0=low_l0,
        primary_weight=w_high,
        prostate_weight=w_low,
    )
