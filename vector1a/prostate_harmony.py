"""Prostate Harmony Style: Prostate's pulse follows Primary in a musical relationship.

Adapted from Signal Lab's Channel B harmony (Funscript Orchestra).  ReStim takes
normalized 0..1 pulse axes, so the relationships are expressed on that scale:

- C0 carrier: a fixed step above/below Primary (an "interval"), or contrary motion
  (Prostate's carrier mirrors Primary's inside the range).
- P0 pulse frequency: a ratio measured from the bottom of the range.  ReStim pulse
  rates are felt as texture, not rhythm, so <1 reads deeper/thumpier and >1 brighter.
- P1 pulse width / P3 rise time: small offsets (softer or sharper than Primary).
- lag_seconds: extra smoothing on Prostate only, so it swells behind Primary.

Everything stays inside the operator's pulse ranges.  When a step or ratio would
leave the range it folds the other way (like Signal Lab's sub-harmonic fold), so
the relationship is kept instead of pinning at a limit.  "Unison" returns the
values untouched, so Vector behaves exactly as before until a style is picked.
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class HarmonyStyle:
    key: str
    label: str
    carrier_step: float = 0.0     # C0 offset on the 0..1 scale (+ above Primary)
    carrier_contrary: bool = False  # C0 mirrors Primary inside the range
    pulse_ratio: float = 1.0      # P0 = low + (Primary - low) * ratio
    width_offset: float = 0.0     # P1 offset on the 0..1 scale
    rise_offset: float = 0.0      # P3 offset on the 0..1 scale
    lag_seconds: float = 0.0      # extra Prostate-only damping on all four axes
    description: str = ""


UNISON_KEY = "unison"

HARMONY_STYLES: tuple[HarmonyStyle, ...] = (
    HarmonyStyle(UNISON_KEY, "Unison (same as Primary)",
                 description="Prostate gets Primary's pulse exactly (how Vector has always behaved)."),
    HarmonyStyle("warm_interval", "Warm Interval", carrier_step=0.06, width_offset=-0.03,
                 description="Carrier a small step above Primary; slightly narrower pulse. Resonant, close."),
    HarmonyStyle("deep_undertow", "Deep Undertow", carrier_step=-0.10, pulse_ratio=0.6,
                 width_offset=0.08, rise_offset=0.05, lag_seconds=0.3,
                 description="Lower carrier, slower thumpier pulses, wider and softer. A deep bed under Primary."),
    HarmonyStyle("bright_counterpoint", "Bright Counterpoint", carrier_step=0.10, pulse_ratio=1.25,
                 width_offset=-0.06, rise_offset=-0.04,
                 description="Higher carrier, quicker crisper pulses. Prostate sings above Primary."),
    HarmonyStyle("contrary_motion", "Contrary Motion", carrier_contrary=True, pulse_ratio=0.85,
                 width_offset=0.03,
                 description="Prostate's carrier moves the opposite way to Primary's: one rises as the other falls."),
    HarmonyStyle("tidal_swell", "Tidal Swell (lagging)", carrier_step=-0.04, pulse_ratio=0.75,
                 width_offset=0.04, lag_seconds=0.8,
                 description="Slightly lower and slower, and it swells in behind Primary's changes."),
)

STYLE_BY_KEY = {s.key: s for s in HARMONY_STYLES}
STYLE_BY_LABEL = {s.label: s for s in HARMONY_STYLES}
HARMONY_LABELS = tuple(s.label for s in HARMONY_STYLES)
DEFAULT_HARMONY_LABEL = STYLE_BY_KEY[UNISON_KEY].label


def resolve_harmony(name: str | None) -> HarmonyStyle:
    """Style by label or key (case-insensitive); anything unknown is Unison."""
    raw = str(name or "").strip()
    if raw in STYLE_BY_LABEL:
        return STYLE_BY_LABEL[raw]
    if raw in STYLE_BY_KEY:
        return STYLE_BY_KEY[raw]
    low = raw.lower()
    for style in HARMONY_STYLES:
        if low in (style.key, style.label.lower()):
            return style
    return STYLE_BY_KEY[UNISON_KEY]


def _clamp(value: float, low: float, high: float) -> float:
    return low if value < low else high if value > high else value


def _step(value: float, step: float, low: float, high: float) -> float:
    """Offset by step; if that leaves the range, step the other way instead."""
    if step == 0.0:
        return _clamp(value, low, high)
    moved = value + step
    if moved > high or moved < low:
        moved = value - step
    return _clamp(moved, low, high)


def _ratio(value: float, ratio: float, low: float, high: float) -> float:
    """Scale the distance above low; fold to 1/ratio if it would pass high."""
    if ratio == 1.0:
        return _clamp(value, low, high)
    span = value - low
    moved = low + span * ratio
    if moved > high and ratio > 1.0:
        moved = low + span / ratio
    return _clamp(moved, low, high)


def apply_harmony(values, style: HarmonyStyle, ranges):
    """Return Prostate (C0, P0, P3, P1) from Primary's, inside `ranges`.

    `values` and `ranges` are in Vector's pulse axis order: frequency (C0),
    pulse_frequency (P0), pulse_rise (P3), pulse_width (P1).
    """
    if style.key == UNISON_KEY:
        return tuple(values)
    (c0, p0, p3, p1) = values
    (c_lo, c_hi), (f_lo, f_hi), (r_lo, r_hi), (w_lo, w_hi) = ranges
    if style.carrier_contrary:
        c0 = _clamp(c_lo + c_hi - c0, c_lo, c_hi)
    c0 = _step(c0, style.carrier_step, c_lo, c_hi)
    p0 = _ratio(p0, style.pulse_ratio, f_lo, f_hi)
    p3 = _step(p3, style.rise_offset, r_lo, r_hi)
    p1 = _step(p1, style.width_offset, w_lo, w_hi)
    return (c0, p0, p3, p1)


def guide_text() -> str:
    lines = ["Prostate Harmony Style links Prostate's pulse to Primary's.",
             "ReStim pulse axes are 0-1 inside each instance's own ranges, so steps are",
             "approximate intervals, and P0 ratios change texture rather than rhythm.", ""]
    lines += [f"• {s.label}: {s.description}" for s in HARMONY_STYLES]
    return "\n".join(lines)
