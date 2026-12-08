"""Motorbunny Speed/Twirl & Lovense Wand channel mixer with Civet modulation."""
from __future__ import annotations

from bisect import bisect_left
from collections import deque
from dataclasses import dataclass
import math
import threading
import time
from typing import Callable

from .output_ranges import scale_response, unit_range


MOTOR_AXES = ("speed", "twirl")
MOTOR_DRIVER_SOURCES = (
    "Ramp level",
    "Speed",
    "L0 position",
    "Alpha",
    "Beta",
    "Volume",
    "Carrier (C0)",
    "Pulse freq (P0)",
    "Pulse rise (P3)",
    "Pulse width (P1)",
)
# (primary_source, primary_invert, secondary_source, secondary_invert, mix_percent, offset_ms, damping_seconds)
MOTOR_CHANNEL_DEFAULTS = {
    "speed": ("Ramp level", False, "Speed", False, 50.0, 0.0, 0.15),
    "twirl": ("L0 position", False, "Speed", False, 0.0, 0.0, 0.15),
}
TWIRL_DIRECTIONS = ("cw", "ccw", "alternate")
SOURCE_MODES = ("vector", "manual")
MAX_HISTORY_SECONDS = 2.5


@dataclass
class MotorChannelState:
    enabled: bool
    minimum: float
    maximum: float
    primary_source: str
    primary_invert: bool
    secondary_source: str
    secondary_invert: bool
    mix_percent: float
    offset_ms: float
    damping_seconds: float
    filtered: float = 0.0
    last_time: float | None = None
    live_output: float = 0.0
    civet_factor: float = 1.0


class MotorbunnyControl:
    """Computes Speed (vibration) & Twirl (rotation) targets from Vector drivers + Civet."""

    def __init__(
        self,
        output,
        pressure_control=None,
        *,
        clock: Callable[[], float] = time.monotonic,
        forecast_provider: Callable[[float], dict[str, float] | None] | None = None,
    ):
        self.output = output
        self.pressure_control = pressure_control
        self.clock = clock
        self.forecast_provider = forecast_provider
        self._lock = threading.RLock()

        self.source_mode = "vector"
        self.playing = True
        self.twirl_direction = "cw"
        self.manual_speed = 0.0
        self.manual_twirl = 0.0
        self._last_l0_dir = 1
        self._last_l0_val: float | None = None

        self.channels: dict[str, MotorChannelState] = {}
        for axis in MOTOR_AXES:
            p_src, p_inv, s_src, s_inv, mix, lag, damp = MOTOR_CHANNEL_DEFAULTS[axis]
            self.channels[axis] = MotorChannelState(
                enabled=True,
                minimum=0.0,
                maximum=1.0,
                primary_source=p_src,
                primary_invert=p_inv,
                secondary_source=s_src,
                secondary_invert=s_inv,
                mix_percent=mix,
                offset_ms=lag,
                damping_seconds=damp,
            )

        self._driver_history: deque[tuple[float, dict[str, float], int]] = deque()
        self.output_history: deque[tuple[float, float, float]] = deque(maxlen=240)
        self._engine_active = False

    def configure_channel(self, axis: str, **kwargs) -> None:
        if axis not in self.channels:
            raise ValueError(f"Unknown channel: {axis!r}")
        with self._lock:
            ch = self.channels[axis]
            if "enabled" in kwargs:
                ch.enabled = bool(kwargs["enabled"])
            lo = ch.minimum if "minimum" not in kwargs else float(kwargs["minimum"])
            hi = ch.maximum if "maximum" not in kwargs else float(kwargs["maximum"])
            ch.minimum, ch.maximum = unit_range(lo, hi)
            if "primary_source" in kwargs:
                src = str(kwargs["primary_source"])
                if src not in MOTOR_DRIVER_SOURCES:
                    raise ValueError(f"Invalid primary_source: {src!r}")
                ch.primary_source = src
            if "primary_invert" in kwargs:
                ch.primary_invert = bool(kwargs["primary_invert"])
            if "secondary_source" in kwargs:
                src = str(kwargs["secondary_source"])
                if src not in MOTOR_DRIVER_SOURCES:
                    raise ValueError(f"Invalid secondary_source: {src!r}")
                ch.secondary_source = src
            if "secondary_invert" in kwargs:
                ch.secondary_invert = bool(kwargs["secondary_invert"])
            if "mix_percent" in kwargs:
                ch.mix_percent = min(100.0, max(0.0, float(kwargs["mix_percent"])))
            if "offset_ms" in kwargs:
                ch.offset_ms = min(500.0, max(-500.0, float(kwargs["offset_ms"])))
            if "damping_seconds" in kwargs:
                ch.damping_seconds = min(10.0, max(0.0, float(kwargs["damping_seconds"])))

    def configure(
        self,
        *,
        source_mode: str | None = None,
        twirl_direction: str | None = None,
        manual_speed: float | None = None,
        manual_twirl: float | None = None,
        playing: bool | None = None,
    ) -> None:
        with self._lock:
            if source_mode is not None:
                if source_mode not in SOURCE_MODES:
                    raise ValueError(f"source_mode must be one of {SOURCE_MODES}")
                self.source_mode = source_mode
            if twirl_direction is not None:
                if twirl_direction not in TWIRL_DIRECTIONS:
                    raise ValueError(f"twirl_direction must be one of {TWIRL_DIRECTIONS}")
                self.twirl_direction = twirl_direction
            if manual_speed is not None:
                self.manual_speed = min(1.0, max(0.0, float(manual_speed)))
            if manual_twirl is not None:
                self.manual_twirl = min(1.0, max(0.0, float(manual_twirl)))
            if playing is not None:
                self.playing = bool(playing)

    def set_engine_active(self, active: bool) -> None:
        with self._lock:
            self._engine_active = bool(active)

    def observe_drivers(self, at_time: float, drivers: dict[str, float]) -> None:
        """Record one live Vector driver frame cleanly."""
        l0 = min(1.0, max(0.0, float(drivers.get("L0 position", 0.5))))
        with self._lock:
            if self._last_l0_val is not None:
                delta = l0 - self._last_l0_val
                if delta > 0.002:
                    self._last_l0_dir = 1
                elif delta < -0.002:
                    self._last_l0_dir = -1
            self._last_l0_val = l0
            clean = {k: min(1.0, max(0.0, float(v))) for k, v in drivers.items()}
            self._driver_history.append((float(at_time), clean, self._last_l0_dir))
            cutoff = float(at_time) - MAX_HISTORY_SECONDS
            while len(self._driver_history) > 1 and self._driver_history[0][0] < cutoff:
                self._driver_history.popleft()

    def _lookup_drivers(self, target_time: float) -> tuple[dict[str, float], int]:
        hist = self._driver_history
        if not hist:
            return {}, self._last_l0_dir
        if target_time > hist[-1][0] + 1e-4 and self.forecast_provider is not None:
            ahead = self.forecast_provider(target_time)
            if ahead:
                return ahead, self._last_l0_dir
        if target_time <= hist[0][0]:
            return hist[0][1], hist[0][2]
        if target_time >= hist[-1][0]:
            return hist[-1][1], hist[-1][2]
        times = [item[0] for item in hist]
        idx = bisect_left(times, target_time)
        t1, d1, dir1 = hist[idx]
        if idx == 0 or abs(t1 - target_time) <= 1e-9:
            return d1, dir1
        t0, d0, _ = hist[idx - 1]
        frac = (target_time - t0) / max(1e-9, t1 - t0)
        interp = {
            k: d0.get(k, 0.0) + (d1.get(k, 0.0) - d0.get(k, 0.0)) * frac
            for k in d1
        }
        return interp, dir1

    def _evaluate_channel(self, axis: str, now: float, civet_factor: float) -> tuple[float, int]:
        ch = self.channels[axis]
        if not self.playing or not ch.enabled:
            ch.filtered = 0.0
            ch.last_time = now
            ch.civet_factor = civet_factor
            ch.live_output = 0.0
            return 0.0, self._last_l0_dir

        l0_dir = self._last_l0_dir
        if self.source_mode == "manual":
            raw_mix = self.manual_speed if axis == "speed" else self.manual_twirl
        else:
            if not self._engine_active or not self._driver_history:
                raw_mix = 0.0
            else:
                target_t = now - (ch.offset_ms / 1000.0)
                drivers, l0_dir = self._lookup_drivers(target_t)
                p_val = min(1.0, max(0.0, float(drivers.get(ch.primary_source, 0.0))))
                if ch.primary_invert:
                    p_val = 1.0 - p_val
                s_val = min(1.0, max(0.0, float(drivers.get(ch.secondary_source, 0.0))))
                if ch.secondary_invert:
                    s_val = 1.0 - s_val
                mix = min(1.0, max(0.0, ch.mix_percent / 100.0))
                raw_mix = p_val * (1.0 - mix) + s_val * mix

        if ch.last_time is None or ch.damping_seconds <= 1e-6:
            ch.filtered = raw_mix
        else:
            dt = max(0.0, min(0.5, now - ch.last_time))
            alpha = 1.0 - math.exp(-dt / ch.damping_seconds)
            ch.filtered += (raw_mix - ch.filtered) * alpha
        ch.last_time = now
        ch.civet_factor = min(1.0, max(0.0, float(civet_factor)))

        # When idle/stopped in Vector mode without a manual target, hold zero.
        if self.source_mode == "vector" and not self._engine_active:
            out = 0.0
        elif self.source_mode == "manual" and raw_mix <= 0.001 and ch.filtered <= 0.001:
            out = 0.0
        else:
            out = scale_response(ch.filtered * ch.civet_factor, ch.minimum, ch.maximum)
        ch.live_output = out
        return out, l0_dir

    def tick(self, now: float | None = None) -> tuple[float, float, bool]:
        now = self.clock() if now is None else float(now)
        civet = self.pressure_control
        speed_factor = civet.mb_speed_factor(now) if civet is not None else 1.0
        twirl_factor = civet.mb_twirl_factor(now) if civet is not None else 1.0
        with self._lock:
            speed_out, _ = self._evaluate_channel("speed", now, speed_factor)
            twirl_out, l0_dir = self._evaluate_channel("twirl", now, twirl_factor)
            if self.twirl_direction == "ccw":
                clockwise = False
            elif self.twirl_direction == "alternate":
                clockwise = l0_dir >= 0
            else:
                clockwise = True
            self.output_history.append((now, speed_out, twirl_out))
        if self.output is not None:
            self.output.set_targets(speed_out, twirl_out, clockwise)
        return speed_out, twirl_out, clockwise

    def stop(self) -> None:
        with self._lock:
            self._engine_active = False
            for ch in self.channels.values():
                ch.filtered = 0.0
                ch.live_output = 0.0
        if self.output is not None:
            self.output.stop()

    def pause(self) -> None:
        with self._lock:
            self.playing = False
            for ch in self.channels.values():
                ch.filtered = 0.0
                ch.live_output = 0.0
        if self.output is not None:
            self.output.stop()

    def resume(self) -> None:
        with self._lock:
            self.playing = True

    def range_bounds(self, axis: str) -> tuple[float, float]:
        with self._lock:
            ch = self.channels[axis]
            return ch.minimum * 100.0, ch.maximum * 100.0

    def set_range_bounds(self, axis: str, low_percent: float, high_percent: float) -> None:
        self.configure_channel(axis, minimum=float(low_percent) / 100.0, maximum=float(high_percent) / 100.0)

    def snapshot(self) -> dict:
        with self._lock:
            spd = self.channels["speed"]
            twl = self.channels["twirl"]
            return {
                "source_mode": self.source_mode,
                "playing": self.playing,
                "engine_active": self._engine_active,
                "twirl_direction": self.twirl_direction,
                "speed": spd.live_output,
                "twirl": twl.live_output,
                "speed_civet_factor": spd.civet_factor,
                "twirl_civet_factor": twl.civet_factor,
                "output": self.output.snapshot() if self.output is not None else {},
            }
