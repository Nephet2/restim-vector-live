"""Selectable shaping for incoming L0 (alpha100).

Two places, because the two inputs differ:

* Live MFP stream (``L0Shaper``): MFP normally sends densely sampled positions
  (every 16-50 ms, no interval field), so each engine segment is a single tick.
  Easing a tick does nothing; what helps is a small time-based filter on the
  stream.  Applied before the engine sees the value, so stroke speed, reversal
  and rest detection all work on the shaped signal.
* Loaded funscripts (``smooth_script_positions``): a pass over the keyframes
  that removes AI-tracking jitter and staircasing while leaving real stroke
  reversals at their exact authored position and time.

Every mode keeps "As written" as the default and is a strict passthrough there.
"""
from __future__ import annotations

import math

AS_WRITTEN = "As written"
SOFT_REVERSALS = "Soft reversals"
VIRTUAL_INERTIA = "Virtual inertia"
ADAPTIVE = "Adaptive (One-Euro)"
SHAPING_MODES = (AS_WRITTEN, SOFT_REVERSALS, VIRTUAL_INERTIA, ADAPTIVE)

# Stable API keys (Director / tablet / Gwendolyn) for the labels above.
MODE_KEYS = {
    "as_written": AS_WRITTEN,
    "soft_reversals": SOFT_REVERSALS,
    "virtual_inertia": VIRTUAL_INERTIA,
    "adaptive": ADAPTIVE,
}
KEY_BY_MODE = {label: key for key, label in MODE_KEYS.items()}
MODE_DESCRIPTIONS = {
    AS_WRITTEN: "Script exactly as written: no shaping.",
    SOFT_REVERSALS: "Rounds sharp turnarounds into smooth S-curves; adds about 12-50 ms of delay.",
    VIRTUAL_INERTIA: "Limits speed and acceleration like a physical stroker: removes sudden spikes, "
                     "keeps full stroke length, no delay on normal strokes.",
    ADAPTIVE: "One-Euro filter: strongly smooths slow jitter, opens up on fast strokes (about 10 ms).",
}
STRENGTH_PRESETS = {"gentle": 25, "medium": 50, "strong": 85}

BIAS_OFF = "Off"
BIAS_AUTO = "Auto (follow Top Focus)"
BIAS_TOP = "Top bias"
BIAS_BOTTOM = "Bottom bias"
BIAS_MODES = (BIAS_OFF, BIAS_AUTO, BIAS_TOP, BIAS_BOTTOM)
BIAS_KEYS = {
    "off": BIAS_OFF,
    "auto": BIAS_AUTO,
    "top": BIAS_TOP,
    "bottom": BIAS_BOTTOM,
}
KEY_BY_BIAS = {label: key for key, label in BIAS_KEYS.items()}


def normalize_bias_mode(mode: str | None) -> str:
    return mode if mode in BIAS_MODES else BIAS_OFF


def resolve_bias_name(raw) -> str | None:
    text = str(raw or "").strip().lower()
    for key, label in BIAS_KEYS.items():
        if text in (key, label.lower(), f"{key}_bias", f"{key} bias"):
            return label
    if text in ("auto_focus", "follow_top_focus", "follow focus"):
        return BIAS_AUTO
    if text in ("none", "neutral", "center", "centre", "as_written"):
        return BIAS_OFF
    return None


def effective_bias_for_focus(bias_mode: str | None, top_focus: str | None) -> str:
    """Resolve `Auto (follow Top Focus)` to an effective concrete bias (`Off`, `Top bias`, or `Bottom bias`)."""
    mode = normalize_bias_mode(bias_mode)
    if mode != BIAS_AUTO:
        return mode
    focus = str(top_focus or "").strip().lower()
    if "glans" in focus:
        return BIAS_TOP
    if "root" in focus or "lower shaft" in focus:
        return BIAS_BOTTOM
    return BIAS_OFF


def resolve_mode_name(raw) -> str | None:
    """Accept an API key ("virtual_inertia") or a label ("Virtual inertia"), any case."""
    text = str(raw or "").strip().lower()
    for key, label in MODE_KEYS.items():
        if text in (key, label.lower(), key.replace("_", " ")):
            return label
    if text in ("one-euro", "one euro", "one_euro", "adaptive one-euro"):
        return ADAPTIVE
    if text in ("off", "none", "raw"):
        return AS_WRITTEN
    return None

# A gap this long between samples is a pause or a seek: snap instead of gliding.
RESET_GAP_SECONDS = 0.25
_MAX_SUBSTEP = 0.002


def _lerp(a: float, b: float, t: float) -> float:
    return a + (b - a) * t


def soft_reversal_tau(strength: float) -> float:
    """Spring time constant. Lag on a steady ramp is 2*tau: 12-50 ms."""
    return _lerp(0.006, 0.025, strength)


def inertia_limits(strength: float) -> tuple[float, float]:
    """(max speed in full-strokes/s, max acceleration in full-strokes/s^2).

    A fast real stroke (full range at 4 Hz) is ~8/s; an 80 ms 0-100 jump is 12.5/s.
    """
    return _lerp(20.0, 7.0, strength), _lerp(900.0, 180.0, strength)


def one_euro_params(strength: float) -> tuple[float, float]:
    """(min_cutoff Hz, beta). Lower cutoff smooths slow jitter; beta opens it up on fast strokes."""
    return _lerp(12.0, 1.2, strength), _lerp(1.5, 3.0, strength)


def normalize_mode(mode: str | None) -> str:
    return mode if mode in SHAPING_MODES else AS_WRITTEN


class L0Shaper:
    """Stateful filter for one live L0 stream. Not thread-safe: call under the input lock."""

    def __init__(self) -> None:
        self.mode = AS_WRITTEN
        self.strength = 0.5
        self.bias_mode = BIAS_OFF
        self.bias_strength = 1.0
        self._t: float | None = None
        self._x = 0.5
        self._v = 0.0
        self._dx_hat = 0.0
        # Live sliding peak/valley envelope for amplitude-preserving Top/Bottom Bias
        self._env_hi = 0.5
        self._env_lo = 0.5
        self._bias_shift = 0.0

    def configure(self, mode: str, strength: float,
                  bias_mode: str | None = None, bias_strength: float | None = None) -> None:
        mode = normalize_mode(mode)
        strength = min(1.0, max(0.0, float(strength)))
        if mode != self.mode:
            self._t = None  # start the new filter from the next real sample, no glide
        self.mode, self.strength = mode, strength
        if bias_mode is not None:
            new_bias = normalize_bias_mode(bias_mode)
            if new_bias != self.bias_mode:
                self._bias_shift = 0.0
            self.bias_mode = new_bias
        if bias_strength is not None:
            self.bias_strength = min(1.0, max(0.0, float(bias_strength)))

    @property
    def active(self) -> bool:
        return (self.mode != AS_WRITTEN and self.strength > 0.0) or self.bias_active

    @property
    def bias_active(self) -> bool:
        return self.bias_mode != BIAS_OFF and self.bias_strength > 0.0

    def reset(self, value: float | None = None, now: float | None = None) -> None:
        if value is None or now is None:
            self._t = None
            return
        v = float(value)
        self._t, self._x, self._v, self._dx_hat = float(now), v, 0.0, 0.0
        self._env_hi, self._env_lo, self._bias_shift = v, v, 0.0

    def nominal_lag_ms(self) -> float:
        """Rough added delay on a steady stroke, for the UI."""
        if not self.active:
            return 0.0
        if self.mode == SOFT_REVERSALS:
            return 2000.0 * soft_reversal_tau(self.strength)
        if self.mode == ADAPTIVE:
            min_cutoff, beta = one_euro_params(self.strength)
            return 1000.0 / (2.0 * math.pi * (min_cutoff + beta * 4.0))
        return 0.0  # inertia only lags while a limit is actually reached

    def process(self, value: float, now: float) -> float:
        value = min(1.0, max(0.0, float(value)))
        now = float(now)
        if not self.active:
            self._t, self._x, self._v = now, value, 0.0
            self._env_hi, self._env_lo, self._bias_shift = value, value, 0.0
            return value
        if self._t is None or now - self._t > RESET_GAP_SECONDS or now < self._t:
            self.reset(value, now)
            return value
        dt = now - self._t
        self._t = now
        if dt <= 0.0:
            return min(1.0, max(0.0, self._x + self._bias_shift))
        if self.mode == SOFT_REVERSALS and self.strength > 0.0:
            self._spring(value, dt)
        elif self.mode == VIRTUAL_INERTIA and self.strength > 0.0:
            self._inertia(value, dt)
        elif self.mode == ADAPTIVE and self.strength > 0.0:
            self._one_euro(value, dt)
        else:
            self._x, self._v = value, 0.0
        self._x = min(1.0, max(0.0, self._x))
        if not self.bias_active:
            self._bias_shift = 0.0
            return self._x
        return self._apply_live_bias(self._x, dt)

    def _apply_live_bias(self, value: float, dt: float) -> float:
        """Shift partial-amplitude cycles toward top (1.0) or bottom (0.0) while preserving cycle amplitude."""
        # Fast attack tracks new stroke peaks/valleys immediately so full strokes never clip;
        # gentle release (~1.6 s) lets the envelope shrink smoothly onto smaller partial strokes.
        release = 1.0 - math.exp(-dt / 1.6)
        if value >= self._env_hi:
            self._env_hi = value
        else:
            self._env_hi += (value - self._env_hi) * release
        if value <= self._env_lo:
            self._env_lo = value
        else:
            self._env_lo += (value - self._env_lo) * release
        amp = max(0.0, self._env_hi - self._env_lo)
        # Smooth rest guard: don't snap flat idle holds to 0 or 1
        rest_w = min(1.0, max(0.0, (amp - 0.03) / 0.06))
        if self.bias_mode == BIAS_TOP:
            target_shift = (1.0 - self._env_hi) * self.bias_strength * rest_w
        else:
            target_shift = (0.0 - self._env_lo) * self.bias_strength * rest_w
        # Smooth shift transitions (~0.25 s) while guaranteeing no clipping on sudden full strokes
        shift_alpha = 1.0 - math.exp(-dt / 0.25)
        self._bias_shift += (target_shift - self._bias_shift) * shift_alpha
        out = value + self._bias_shift
        if out > 1.0:
            self._bias_shift = 1.0 - value
            out = 1.0
        elif out < 0.0:
            self._bias_shift = -value
            out = 0.0
        return out

    def _spring(self, target: float, dt: float) -> None:
        """Critically damped follower: rounds a sharp triangle tip into an S-shaped turnaround."""
        omega = 1.0 / soft_reversal_tau(self.strength)
        steps = max(1, math.ceil(dt / _MAX_SUBSTEP))
        h = dt / steps
        x, v = self._x, self._v
        for _ in range(steps):
            v += (omega * omega * (target - x) - 2.0 * omega * v) * h
            x += v * h
        self._x, self._v = x, v

    def _inertia(self, target: float, dt: float) -> None:
        """Speed and acceleration limiter that brakes in time, so it never overshoots."""
        v_max, a_max = inertia_limits(self.strength)
        steps = max(1, math.ceil(dt / _MAX_SUBSTEP))
        h = dt / steps
        x, v = self._x, self._v
        for _ in range(steps):
            error = target - x
            if abs(error) <= 1e-9:
                x = target
                v = 0.0 if abs(v) <= a_max * h else v - math.copysign(a_max * h, v)
                continue
            # Fastest speed from which we can still stop exactly at the target.
            wanted = math.copysign(min(v_max, math.sqrt(2.0 * a_max * abs(error))), error)
            v += max(-a_max * h, min(a_max * h, wanted - v))
            moved = x + v * h
            if (target - x) * (target - moved) <= 0.0:
                x = target  # arrived this substep: don't step past it, keep momentum for the next sample
            else:
                x = moved
        self._x, self._v = x, v

    def _one_euro(self, value: float, dt: float) -> None:
        """Casiez et al. 2012: low cutoff when slow (kills jitter), high when fast (little lag)."""
        min_cutoff, beta = one_euro_params(self.strength)

        def alpha(cutoff: float) -> float:
            tau = 1.0 / (2.0 * math.pi * cutoff)
            return 1.0 / (1.0 + tau / dt)

        dx = (value - self._x) / dt
        self._dx_hat += alpha(1.0) * (dx - self._dx_hat)
        cutoff = min_cutoff + beta * abs(self._dx_hat)
        self._x += alpha(cutoff) * (value - self._x)


# ----- Loaded funscripts ---------------------------------------------------------------------

def script_smoothing_window(strength: float) -> float:
    """Half-window in seconds for the local fit: 60-220 ms."""
    return _lerp(0.060, 0.220, strength)


def significant_reversals(times: list[float], positions: list[float], min_swing: float) -> set[int]:
    """Indices of turning points whose swing on both sides is at least ``min_swing``.

    Tiny wiggles from AI tracking are not reversals; real strokes are. Plateaus count once.
    """
    n = len(positions)
    if n < 3:
        return set(range(n))
    # Collapse to direction changes first.
    turns = [0]
    direction = 0
    for i in range(1, n):
        d = positions[i] - positions[i - 1]
        step = 1 if d > 1e-9 else (-1 if d < -1e-9 else 0)
        if step == 0:
            continue
        if direction and step != direction:
            turns.append(i - 1)
        direction = step
    turns.append(n - 1)
    # Keep only turns separated by real swings (zig-zag filter, like a ZigZag indicator).
    kept = [turns[0]]
    for index in turns[1:]:
        if abs(positions[index] - positions[kept[-1]]) >= min_swing:
            if len(kept) >= 2 and (positions[index] - positions[kept[-1]]) * \
                    (positions[kept[-1]] - positions[kept[-2]]) > 0:
                kept[-1] = index  # same direction: extend to the further point
            else:
                kept.append(index)
        elif len(kept) >= 2 and (positions[index] - positions[kept[-2]]) * \
                (positions[kept[-1]] - positions[kept[-2]]) > 0 and \
                abs(positions[index] - positions[kept[-2]]) > abs(positions[kept[-1]] - positions[kept[-2]]):
            kept[-1] = index  # a further extreme in the same swing
    kept_set = set(kept)
    kept_set.update((0, n - 1))
    return kept_set


def smooth_script_positions(times: list[float], positions: list[float], strength: float) -> list[float]:
    """Savitzky-Golay-style local fit over a time window (handles uneven keyframe spacing).

    Real reversals keep their exact authored position and time, so peak amplitude and stroke
    length stay whole.  Each fit stays inside its own stroke (never reaches across a reversal),
    so only the in-between keyframes - AI-tracking jitter and staircases - are smoothed, and the
    result is clamped to that stroke's range so it can't overshoot a peak.
    """
    n = len(positions)
    if strength <= 0.0 or n < 5:
        return list(positions)
    half = script_smoothing_window(strength)
    anchors = sorted(significant_reversals(times, positions, min_swing=_lerp(0.04, 0.12, strength)))
    result = list(positions)
    for a, b in zip(anchors, anchors[1:]):
        low, high = sorted((positions[a], positions[b]))
        for i in range(a + 1, b):
            t0 = times[i]
            left, right = i, i
            while left > a and times[left - 1] >= t0 - half:
                left -= 1
            while right < b and times[right + 1] <= t0 + half:
                right += 1
            fitted = _local_linear_at(times, positions, left, right, t0, half)
            result[i] = min(high, max(low, fitted))
    return result


def _local_linear_at(times, positions, left, right, t0, half) -> float:
    """Tricube-weighted least-squares line in (t - t0); returns its value at t0."""
    sw = swu = swuu = swy = swuy = 0.0
    for k in range(left, right + 1):
        u = (times[k] - t0) / (half * 1.0001)
        w = (1.0 - min(1.0, abs(u)) ** 3) ** 3
        if w <= 0.0:
            continue
        y = positions[k]
        sw += w
        swu += w * u
        swuu += w * u * u
        swy += w * y
        swuy += w * u * y
    if sw <= 0.0:
        return positions[min(range(left, right + 1), key=lambda k: abs(times[k] - t0))]
    det = sw * swuu - swu * swu
    if abs(det) < 1e-12:
        return swy / sw
    return (swy * swuu - swu * swuy) / det


def _interp_envelope(times: list[float], knots: list[tuple[float, float]]) -> list[float]:
    """Piecewise-linear interpolation of `(time, value)` envelope knots onto `times`."""
    if not knots:
        return [0.5] * len(times)
    out: list[float] = []
    k = 0
    m = len(knots)
    for t in times:
        while k + 1 < m and knots[k + 1][0] <= t:
            k += 1
        if t <= knots[0][0] or m == 1:
            out.append(knots[0][1])
        elif k >= m - 1:
            out.append(knots[-1][1])
        else:
            t0, y0 = knots[k]
            t1, y1 = knots[k + 1]
            frac = (t - t0) / (t1 - t0) if t1 > t0 else 0.0
            out.append(y0 + (y1 - y0) * frac)
    return out


def bias_script_positions(
    times: list[float],
    positions: list[float],
    bias_mode: str,
    strength: float = 1.0,
) -> list[float]:
    """Shift partial-amplitude strokes to Top (1.0) or Bottom (0.0) while preserving per-cycle amplitude.

    Full-amplitude strokes (0 <-> 1) remain untouched; partial strokes (e.g. 0.35 <-> 0.65,
    amplitude 0.30) shift smoothly to 0.70 <-> 1.00 (Top bias) or 0.00 <-> 0.30 (Bottom bias).
    """
    mode = normalize_bias_mode(bias_mode)
    strength = min(1.0, max(0.0, float(strength)))
    n = len(positions)
    if mode == BIAS_OFF or strength <= 0.0 or n < 3:
        return list(positions)

    anchors = sorted(significant_reversals(times, positions, min_swing=0.04))
    if len(anchors) < 3:
        return list(positions)

    peaks: list[tuple[float, float]] = []
    valleys: list[tuple[float, float]] = []
    for idx_pos, a in enumerate(anchors):
        y = positions[a]
        left_y = positions[anchors[idx_pos - 1]] if idx_pos > 0 else None
        right_y = positions[anchors[idx_pos + 1]] if idx_pos + 1 < len(anchors) else None
        is_peak = (left_y is None or y >= left_y) and (right_y is None or y >= right_y)
        is_valley = (left_y is None or y <= left_y) and (right_y is None or y <= right_y)
        if is_peak and not is_valley:
            peaks.append((times[a], y))
        elif is_valley and not is_peak:
            valleys.append((times[a], y))

    if not peaks or not valleys:
        return list(positions)

    upper = _interp_envelope(times, peaks)
    lower = _interp_envelope(times, valleys)

    out: list[float] = []
    for y, u, lo in zip(positions, upper, lower):
        # Ensure envelope encloses the point locally
        u_eff = max(u, y)
        l_eff = min(lo, y)
        amp = max(0.0, u_eff - l_eff)
        rest_w = min(1.0, max(0.0, (amp - 0.03) / 0.06))
        if mode == BIAS_TOP:
            shift = (1.0 - u_eff) * strength * rest_w
        else:
            shift = (0.0 - l_eff) * strength * rest_w
        out.append(min(1.0, max(0.0, y + shift)))
    return out
