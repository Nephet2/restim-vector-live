"""Pulse speed curve (P0) and ReStim P0 range helpers.

Vector sends P0 as 0-1; ReStim turns it into Hz with its own Funscript / T-Code
limits (P0 "Limit min" 0, "Limit max" 100 by default, often raised to 200).

The pulse speed curve reads Vector's P0 value as a 0-1 *speed* and sends the
pulse frequency that gives an even, ratio-spaced spread of burst gaps (as in the
edger477 ReStim v1.65 fork): speed 0 -> 2 Hz (0.5 s gap), 0.5 -> 20 Hz (50 ms),
1 -> 200 Hz (5 ms).  With ReStim's "Use burst gap instead of pulse frequency"
ticked, P0 is 1 / gap, so these are exactly the fork's gaps.
"""
from __future__ import annotations

P0_RANGE_MIN_HZ = 20.0
P0_RANGE_MAX_HZ = 1000.0
DEFAULT_P0_MAX_HZ = 100.0
SPEED_CURVE_SLOW_HZ = 2.0     # speed 0: 0.5 s gap
SPEED_CURVE_RATIO = 100.0     # speed 1: 200 Hz, 5 ms gap


def clamp_p0_max(p0_max_hz: float) -> float:
    try:
        value = float(p0_max_hz)
    except (TypeError, ValueError):
        return DEFAULT_P0_MAX_HZ
    return min(P0_RANGE_MAX_HZ, max(P0_RANGE_MIN_HZ, value))


def hz_to_p0(hz: float, p0_max_hz: float) -> float:
    """0-1 P0 for a pulse frequency in Hz, for ReStim limits 0..p0_max_hz."""
    return min(1.0, max(0.0, float(hz) / clamp_p0_max(p0_max_hz)))


def speed_curve_hz(speed: float) -> float:
    speed = min(1.0, max(0.0, float(speed)))
    return SPEED_CURVE_SLOW_HZ * SPEED_CURVE_RATIO ** speed


def speed_to_p0(speed: float, p0_max_hz: float) -> float:
    """Read a 0-1 P0 value as speed and return the 0-1 P0 to send."""
    return hz_to_p0(speed_curve_hz(speed), p0_max_hz)


# --- Pulse width as duty cycle (after edger477's ReStim fork v1.65) ---------------------------
#
# Reads Vector's P1 value (0-1) as the wanted fraction of time the pulse is on, and sends the
# pulse width (in carrier cycles) that gives it at the carrier and pulse rate being sent now, so
# the pulse keeps its proportions as the pulse rate changes.  ReStim turns 0-1 axes into units
# with its own Funscript / T-Code limits, so the C0 and P1 ranges must match ReStim's.

DEFAULT_C0_MIN_HZ, DEFAULT_C0_MAX_HZ = 500.0, 1000.0     # ReStim defaults
DEFAULT_P1_MIN_CYCLES, DEFAULT_P1_MAX_CYCLES = 4.0, 10.0  # ReStim defaults
DUTY_MIN, DUTY_MAX = 0.01, 0.95
MIN_GAP_S, MAX_GAP_S = 0.005, 1.0                         # ReStim's inter-pulse limits


def _span(low: float, high: float, fallback: tuple[float, float]) -> tuple[float, float]:
    try:
        low, high = float(low), float(high)
    except (TypeError, ValueError):
        return fallback
    if not (high > low >= 0):
        return fallback
    return low, high


def duty_to_p1(duty: float, c0: float, p0: float, *, c0_range=(DEFAULT_C0_MIN_HZ, DEFAULT_C0_MAX_HZ),
               p1_range=(DEFAULT_P1_MIN_CYCLES, DEFAULT_P1_MAX_CYCLES),
               p0_max_hz: float = DEFAULT_P0_MAX_HZ, burst_gap: bool = True) -> float:
    """0-1 P1 to send so the pulse is on for `duty` of the time.

    c0 and p0 are the 0-1 values being sent.  With ReStim's burst gap on, P0 is 1 / gap and the
    pulse is added on top of the gap: duty = width / (width + gap).  Without it, P0 is the pulse
    rate: duty = width x rate."""
    duty = min(DUTY_MAX, max(DUTY_MIN, float(duty)))
    c0_min, c0_max = _span(*c0_range, fallback=(DEFAULT_C0_MIN_HZ, DEFAULT_C0_MAX_HZ))
    p1_min, p1_max = _span(*p1_range, fallback=(DEFAULT_P1_MIN_CYCLES, DEFAULT_P1_MAX_CYCLES))
    carrier = c0_min + min(1.0, max(0.0, float(c0))) * (c0_max - c0_min)
    pulse_hz = max(0.1, min(1.0, max(0.0, float(p0))) * clamp_p0_max(p0_max_hz))
    if burst_gap:
        gap = min(MAX_GAP_S, max(MIN_GAP_S, 1.0 / pulse_hz))
        width_s = duty * gap / (1.0 - duty)
    else:
        width_s = duty / pulse_hz
    cycles = width_s * carrier
    return min(1.0, max(0.0, (cycles - p1_min) / (p1_max - p1_min)))


# --- Restless texture (after voltmouse69's Coyote fork of ReStim) -----------------------------
#
# A slow, zero-mean wobble of the pulse rate plus ReStim's own per-pulse interval randomness
# (P2), so a steady pulse feels less mechanical without drifting faster or slower on average.

RESTLESS_PRESETS = {"off": 0, "low": 25, "medium": 50, "high": 80}
RESTLESS_WOBBLE_DEPTH = 0.08     # P0 swing (0-1 units) at 100%
RESTLESS_P2_AT_FULL = 0.5        # P2 sent at 100% (ReStim P2 limits 0-1: up to +/-50%)


def restless_wobble(at_time: float, amount: float, phase: float = 0.0) -> float:
    """Zero-mean P0 offset; three incommensurate slow sines (about 0.4, 1.4 and 2.9 Hz)."""
    import math
    amount = min(1.0, max(0.0, float(amount)))
    t = float(at_time) + phase
    wave = (math.sin(2 * math.pi * 0.43 * t)
            + 0.6 * math.sin(2 * math.pi * 1.37 * t + 1.3)
            + 0.4 * math.sin(2 * math.pi * 2.9 * t + 0.4)) / 2.0
    return RESTLESS_WOBBLE_DEPTH * amount * wave


def restless_p2(amount: float) -> float:
    return RESTLESS_P2_AT_FULL * min(1.0, max(0.0, float(amount)))


def resolve_restless(value) -> int | None:
    """Percent from a preset name, a bool or a number; None if not understood."""
    if isinstance(value, bool):
        return RESTLESS_PRESETS["medium"] if value else 0
    text = str(value).strip().lower()
    if text in RESTLESS_PRESETS:
        return RESTLESS_PRESETS[text]
    if text in ("on", "true"):
        return RESTLESS_PRESETS["medium"]
    try:
        number = float(text)
    except ValueError:
        return None
    if number != number:
        return None
    return int(round(min(100.0, max(0.0, number))))


# --- Event pulse rates in ReStim's burst-gap mode (after edger477's FOC remixes) ---------------
#
# With burst gap on, ReStim reads P0 as 1 / pause and the pulse repeats every width + pause.  An
# event written as "55 Hz" means a pulse every 1/55 s, so the pause to send is that period minus
# the pulse width; where that is under the box's 5 ms minimum the pause stays at 5 ms and the
# pulse is shortened to keep the rate.

def rate_to_burst_gap(p0: float, c0: float, p1: float, *, c0_range=(DEFAULT_C0_MIN_HZ, DEFAULT_C0_MAX_HZ),
                      p1_range=(DEFAULT_P1_MIN_CYCLES, DEFAULT_P1_MAX_CYCLES),
                      p0_max_hz: float = DEFAULT_P0_MAX_HZ) -> tuple[float, float]:
    """(P0, P1) to send so ReStim in burst-gap mode repeats pulses at the rate p0 names."""
    p0_max = clamp_p0_max(p0_max_hz)
    rate = min(1.0, max(0.0, float(p0))) * p0_max
    p1 = min(1.0, max(0.0, float(p1)))
    if rate <= 0.0:
        return 0.0, p1
    c0_min, c0_max = _span(*c0_range, fallback=(DEFAULT_C0_MIN_HZ, DEFAULT_C0_MAX_HZ))
    p1_min, p1_max = _span(*p1_range, fallback=(DEFAULT_P1_MIN_CYCLES, DEFAULT_P1_MAX_CYCLES))
    carrier = c0_min + min(1.0, max(0.0, float(c0))) * (c0_max - c0_min)
    width_s = (p1_min + p1 * (p1_max - p1_min)) / carrier
    period = 1.0 / rate
    pause = period - width_s
    if pause < MIN_GAP_S:
        pause = MIN_GAP_S
        cycles = max(0.0, period - MIN_GAP_S) * carrier
        p1 = min(1.0, max(0.0, (cycles - p1_min) / (p1_max - p1_min)))
    pause = min(MAX_GAP_S, pause)
    return min(1.0, max(0.0, (1.0 / pause) / p0_max)), p1
