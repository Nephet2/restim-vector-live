from __future__ import annotations

from typing import Iterable
import math
import time


TOP_FOCUS_LABELS = (
    "Glans Focus", "Shaft Focus", "Lower Shaft Focus", "Root Focus",
    "Top Sweep", "Top Full",
)
BOTTOM_FOCUS_LABELS = (
    "Prostate Focus", "Anal Focus", "Perineum Focus", "Bottom Sweep", "Bottom Full",
)

_TOP_STATIC_WEIGHTS = {
    # Stronger commissioning envelope. The focused region receives a real
    # local increase while distant regions are deliberately attenuated.
    "Glans Focus": (1.30, 1.05, 0.80, 0.60),
    "Shaft Focus": (1.05, 1.30, 0.80, 0.60),
    "Lower Shaft Focus": (0.60, 0.80, 1.30, 1.05),
    "Root Focus": (0.60, 0.80, 1.05, 1.30),
    "Top Full": (1.00, 1.00, 1.00, 1.00),
}

_BOTTOM_WINDOWS = {
    "Prostate Focus": (0.50, 1.00),
    "Anal Focus": (0.25, 0.75),
    "Perineum Focus": (0.00, 0.50),
    "Bottom Sweep": (0.00, 1.00),
    "Bottom Full": (0.00, 1.00),
}


# Prostate modes 1-4: each focus is a rim arc (centre, half width, amount) in
# screen degrees as ReStim draws the circle: 0 = 3 o'clock, 90 = 12 o'clock (A).
# Amount 0 (Sweep, Full) keeps the mode's own path.
_BOTTOM_ARCS = {
    "Prostate Focus": (90.0, 45.0, 1.0),    # 10:30 to 1:30, around A
    "Anal Focus": (225.0, 45.0, 1.0),       # 9 to 6 o'clock, around B
    "Perineum Focus": (315.0, 45.0, 1.0),   # 6 to 3 o'clock, towards C
}
_NO_ARC = (0.0, 45.0, 0.0)


def clamp01(value: float) -> float:
    return min(1.0, max(0.0, float(value)))


def top_focus_weights(label: str, path_position: float = 0.5,
                      strength: float = 1.0) -> tuple[float, float, float, float]:
    """Return E1-E4 multipliers for a semantic anatomical focus.

    Top Sweep moves a 1.10 peak continuously E1 -> E4 using the current path.
    Strength blends all weights back toward 1.0 when reduced.
    """
    strength = min(1.75, max(0.0, float(strength)))
    if label == "Top Sweep":
        p = clamp01(path_position) * 3.0
        centres = (0.0, 1.0, 2.0, 3.0)
        # Match the stronger static envelope while allowing the peak to travel
        # continuously E1 -> E4. Values are linearly interpolated by distance.
        distance_profile = (1.30, 1.05, 0.80, 0.60)
        def weight_at_distance(d: float) -> float:
            d = min(3.0, max(0.0, d))
            i = min(2, int(d))
            frac = d - i
            return distance_profile[i] + (distance_profile[i + 1] - distance_profile[i]) * frac
        raw = tuple(weight_at_distance(abs(p - c)) for c in centres)
    else:
        raw = _TOP_STATIC_WEIGHTS.get(label, _TOP_STATIC_WEIGHTS["Top Full"])
    return tuple(1.0 + (w - 1.0) * strength for w in raw)  # type: ignore[return-value]


def apply_top_focus(values: Iterable[float], label: str, *, nominal_ceiling: float = 0.65,
                    strength: float = 1.0, path_position: float = 0.5
                    ) -> tuple[float, float, float, float]:
    """Apply top focus around the neutral E-axis centre (0.5).

    nominal_ceiling scales available excursion, leaving T-code headroom before
    the selected anatomical multiplier is applied. Neutral 0.5 remains neutral.
    """
    ceiling = min(1.0, max(0.0, float(nominal_ceiling)))
    weights = top_focus_weights(label, path_position, strength)
    src = tuple(float(v) for v in values)
    if len(src) != 4:
        raise ValueError("top focus requires exactly four E-axis values")
    return tuple(clamp01(0.5 + (v - 0.5) * ceiling * w)
                 for v, w in zip(src, weights))  # type: ignore[return-value]


def bottom_focus_window(label: str) -> tuple[float, float]:
    return _BOTTOM_WINDOWS.get(label, _BOTTOM_WINDOWS["Bottom Full"])


def bottom_focus_arc(label: str) -> tuple[float, float, float]:
    return _BOTTOM_ARCS.get(label, _NO_ARC)


def apply_bottom_focus_arc(alpha: float, beta: float, sweep: tuple[float, float],
                           arc: tuple[float, float, float], *,
                           strength: float = 1.0) -> tuple[float, float]:
    """Move a Prostate-mode point onto the focus arc.

    sweep is (position 0-1 along the arc, radius 0-0.5) from the engine. At
    position 0 the point is at the clockwise end (Perineum: 6 o'clock), at 1
    the anticlockwise end (3 o'clock). Amount x strength blends from the mode's
    own point to the arc point.
    """
    centre, half, amount = arc
    amount = clamp01(amount) * clamp01(strength)
    if amount <= 0.0:
        return alpha, beta
    position = clamp01(sweep[0])
    radius = min(0.5, max(0.0, float(sweep[1])))
    angle = math.radians(centre - half + 2.0 * half * position)
    target_alpha = 0.5 + radius * math.sin(angle)   # up = A
    target_beta = 0.5 - radius * math.cos(angle)    # higher beta = left (B)
    return (clamp01(alpha + (target_alpha - alpha) * amount),
            clamp01(beta + (target_beta - beta) * amount))


def apply_bottom_focus_window(alpha: float, window: tuple[float, float], *,
                              strength: float = 1.0) -> float:
    """Remap secondary Alpha through an explicit, potentially interpolated window."""
    alpha = clamp01(alpha)
    strength = clamp01(strength)
    low, high = (clamp01(window[0]), clamp01(window[1]))
    if high < low:
        low, high = high, low
    low *= strength
    high = 1.0 + (high - 1.0) * strength
    return clamp01(low + alpha * (high - low))


def apply_bottom_focus(alpha: float, label: str, *, strength: float = 1.0) -> float:
    """Remap secondary Alpha into a focus window.

    At strength 1, Prostate Focus maps ordinary 0..1 Alpha into 0.5..1.0.
    At strength 0, the original 0..1 excursion is retained.
    """
    return apply_bottom_focus_window(alpha, bottom_focus_window(label), strength=strength)


class BottomFocusTransition:
    """Continuously interpolate the secondary Alpha window when focus changes."""

    def __init__(self, label: str, *, now: float | None = None) -> None:
        t = time.monotonic() if now is None else float(now)
        window = bottom_focus_window(label)
        self.label = str(label)
        self._start = window
        self._target = window
        self._arc_start = self._arc_target = bottom_focus_arc(label)
        self._started_at = t
        self._duration = 0.0

    def _progress(self, now: float | None) -> float:
        t = time.monotonic() if now is None else float(now)
        if self._duration <= 1e-9:
            return 1.0
        progress = clamp01((t - self._started_at) / self._duration)
        return progress * progress * (3.0 - 2.0 * progress)

    def arc(self, *, now: float | None = None) -> tuple[float, float, float]:
        """Focus arc for Prostate modes 1-4, faded like the Alpha window."""
        eased = self._progress(now)
        if eased >= 1.0:
            return self._arc_target
        (c0, h0, a0), (c1, h1, a1) = self._arc_start, self._arc_target
        turn = (c1 - c0 + 180.0) % 360.0 - 180.0   # shortest way round
        return ((c0 + turn * eased) % 360.0, h0 + (h1 - h0) * eased, a0 + (a1 - a0) * eased)

    def window(self, *, now: float | None = None) -> tuple[float, float]:
        t = time.monotonic() if now is None else float(now)
        if self._duration <= 1e-9:
            return self._target
        progress = clamp01((t - self._started_at) / self._duration)
        eased = progress * progress * (3.0 - 2.0 * progress)
        return (
            self._start[0] + (self._target[0] - self._start[0]) * eased,
            self._start[1] + (self._target[1] - self._start[1]) * eased,
        )

    def select(self, label: str, *, duration: float = 1.0,
               now: float | None = None) -> None:
        label = str(label)
        t = time.monotonic() if now is None else float(now)
        target = bottom_focus_window(label)
        if label == self.label and target == self._target:
            return
        self._start = self.window(now=t)
        self._target = target
        arc_start, arc_target = self.arc(now=t), bottom_focus_arc(label)
        # Fading from or to Sweep/Full: keep the arc in place, fade its amount.
        if arc_start[2] <= 1e-9:
            arc_start = (arc_target[0], arc_target[1], arc_start[2])
        if arc_target[2] <= 1e-9:
            arc_target = (arc_start[0], arc_start[1], arc_target[2])
        self._arc_start, self._arc_target = arc_start, arc_target
        self._started_at = t
        self._duration = max(0.0, float(duration))
        self.label = label

    def snapshot(self, *, now: float | None = None) -> dict:
        effective = self.window(now=now)
        return {
            "target": [round(value, 4) for value in self._target],
            "effective": [round(value, 4) for value in effective],
            "transitioning": any(abs(a - b) > 1e-4 for a, b in zip(effective, self._target)),
            "duration_seconds": round(self._duration, 3),
        }


class FocusHistory:
    """Track semantic focus dwell and the immediately preceding focus.

    Timing is monotonic wall-clock time from selection changes. Vector's engine
    state is reported separately, so the Director can distinguish selected dwell
    from whether playback is currently running.
    """
    def __init__(self, initial_label: str, now: float | None = None) -> None:
        t = time.monotonic() if now is None else float(now)
        self.current_label = str(initial_label)
        self.current_since = t
        self.previous_label: str | None = None
        self.previous_duration = 0.0

    def select(self, label: str, now: float | None = None) -> None:
        label = str(label)
        if label == self.current_label:
            return
        t = time.monotonic() if now is None else float(now)
        self.previous_label = self.current_label
        self.previous_duration = max(0.0, t - self.current_since)
        self.current_label = label
        self.current_since = t

    def snapshot(self, now: float | None = None) -> dict:
        t = time.monotonic() if now is None else float(now)
        return {
            "current": self.current_label,
            "selected_for_seconds": round(max(0.0, t - self.current_since), 2),
            "previous": self.previous_label,
            "previous_duration_seconds": round(self.previous_duration, 2),
        }
