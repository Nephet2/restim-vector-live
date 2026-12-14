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
