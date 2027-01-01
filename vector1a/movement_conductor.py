"""Vector Funscript Movement Conductor & L0 Rhythm-Sync Scorer.

Moves deterministic timing, funscript stroke analysis, and thrust-to-L0 rhythm
synchronization into Vector 1A so Gwendolyn (or any local LLM, regardless of size)
only has to act and narrate the drama in character.

Capabilities:
  1. Live L0 funscript analyzer: tracks rolling 4 s stroke amplitude (0..1) and
     cycle frequency (Hz) to detect calm pauses, build-ups, 0.5-2.0 Hz full-stroke
     windows, and fast >2.0 Hz peaks.
  2. L0 Rhythm-Sync scorer (`thrust_sync`): compares live ReStim belt IMU velocity
     (or Pawprints movement oscillation) against L0's cycle frequency to compute
     `sync_score` (0..1) and `sync_status` ('in_sync', 'falling_behind', 'too_fast',
     'not_moving') — scaling Thrust Reward's 85%->100% bonus to reward staying on beat.
  3. Funscript Auto-Planner: deterministically schedules the 4 Pawprints Movement Modes
     ('neutral', 'reward_motion', 'thrust_reward', 'punish_motion') with Civet Denial
     priority and 15 s anti-chatter dwell.
"""
from __future__ import annotations

import collections
import threading
import time
from typing import Any

WINDOW_SECONDS = 4.0
DEFAULT_HOLD_SECONDS = 60.0


class MovementConductor:
    def __init__(self, motion_control, pressure_control=None, restim_sensors=None, clock=time.monotonic) -> None:
        self.motion_control = motion_control
        self.pressure_control = pressure_control
        self.restim_sensors = restim_sensors
        self.clock = clock
        self.lock = threading.RLock()

        self.auto_plan_enabled = False
        self.min_dwell_seconds = DEFAULT_HOLD_SECONDS
        self._l0_samples: collections.deque = collections.deque(maxlen=400)
        self._imu_samples: collections.deque = collections.deque(maxlen=400)
        self._paw_samples: collections.deque = collections.deque(maxlen=120)

        self.l0_current = 0.5
        self.l0_smooth = 0.5
        self.l0_amplitude = 0.0
        self.l0_hz = 0.0
        self._l0_hz_ema = 0.0
        self._imu_pos_smooth = 0.0
        self.user_hz = 0.0
        self.sync_score = 0.0
        self.sync_status = "idle"
        self.sync_source = "none"
        self.recommended_mode = "neutral"
        self._last_switch_at = 0.0
        self._last_tick_at = 0.0
        self.last_transition: dict[str, Any] | None = None

    def set_auto_plan(self, enabled: bool, hold_seconds: float | None = None) -> None:
        with self.lock:
            self.auto_plan_enabled = bool(enabled)
            if hold_seconds is not None:
                self.min_dwell_seconds = max(10.0, min(600.0, float(hold_seconds)))

    def ingest_l0(self, value: float, now: float | None = None) -> None:
        """Record an incoming funscript/generated L0 value (0..1) and advance conductor at ~5 Hz."""
        t = self.clock() if now is None else float(now)
        v = max(0.0, min(1.0, float(value)))
        should_tick = False
        with self.lock:
            self.l0_current = v
            self.l0_smooth = self.l0_smooth * 0.75 + v * 0.25
            self._l0_samples.append((t, self.l0_smooth))
            cutoff = t - WINDOW_SECONDS
            while self._l0_samples and self._l0_samples[0][0] < cutoff:
                self._l0_samples.popleft()
            if self.auto_plan_enabled and (t - self._last_tick_at >= 0.2):
                self._last_tick_at = t
                should_tick = True
        if should_tick:
            self.tick(t)

    @staticmethod
    def _estimate_cycle_hz(samples: list[tuple[float, float]], min_amp: float = 0.15) -> tuple[float, float]:
        """Return (amplitude, cycle_hz) from midpoint crossings over a rolling window."""
        if len(samples) < 6:
            return 0.0, 0.0
        span = samples[-1][0] - samples[0][0]
        if span < 0.8:
            return 0.0, 0.0
        vals = [v for _, v in samples]
        lo, hi = min(vals), max(vals)
        amp = hi - lo
        if amp < min_amp:
            return amp, 0.0
        mid = 0.5 * (lo + hi)
        hyst = amp * 0.25
        state = 0
        crossings = 0
        for v in vals:
            if state <= 0 and v >= mid + hyst:
                if state == -1:
                    crossings += 1
                state = 1
            elif state >= 0 and v <= mid - hyst:
                if state == 1:
                    crossings += 1
                state = -1
        # Two half-cycle crossings = one full cycle
        hz = (crossings / 2.0) / span
        return amp, hz

    def _sample_user_sensors(self, t: float) -> None:
        """Sample live ReStim IMU (preferred) and Pawprints into rolling sync buffers."""
        if self.restim_sensors is not None:
            imu = self.restim_sensors.imu.snapshot()
            if imu.get("fresh") and imu.get("position_mm") is not None:
                raw_pos = float(imu["position_mm"])
                # Low-pass filter IMU position to reject high-frequency acceleration jitter
                self._imu_pos_smooth = self._imu_pos_smooth * 0.65 + raw_pos * 0.35
                self._imu_samples.append((t, self._imu_pos_smooth, float(imu.get("velocity_mm_s") or 0.0)))
        cutoff = t - WINDOW_SECONDS
        while self._imu_samples and self._imu_samples[0][0] < cutoff:
            self._imu_samples.popleft()

        paw = self.motion_control.sensor.snapshot() if self.motion_control is not None else {}
        if paw.get("fresh") and paw.get("pressure_kpa") is not None:
            self._paw_samples.append((t, float(paw["pressure_kpa"])))
        while self._paw_samples and self._paw_samples[0][0] < cutoff:
            self._paw_samples.popleft()

    def _compute_sync(self) -> None:
        """Compute forgiving Green Light movement/rhythm sync score (0..1) and status.

        Uses a reliable moderate-movement latch (works cleanly on noisy real-world IMU
        and Pawprints signals) plus a smooth cadence bonus when matching L0 Hz.
        """
        imu_fresh = False
        imu_vel = 0.0
        if self.restim_sensors is not None:
            imu = self.restim_sensors.imu.snapshot()
            if imu.get("fresh") and imu.get("velocity_mm_s") is not None:
                imu_fresh = True
                imu_vel = abs(float(imu["velocity_mm_s"]))

        paw_fresh = False
        paw_score = 0.0
        if self.motion_control is not None:
            paw = self.motion_control.sensor.snapshot()
            if paw.get("fresh") and paw.get("pressure_kpa") is not None:
                paw_fresh = True
                paw_score = float(paw["pressure_kpa"])

        if not imu_fresh and not paw_fresh:
            self.user_hz = 0.0
            self.sync_score = 0.0
            self.sync_status = "idle"
            self.sync_source = "none"
            return

        # 1. Moderate-movement energy latch (0.0 -> 1.0): reliable even on non-sinusoidal human thrusting!
        if imu_fresh:
            self.sync_source = "restim_imu"
            # 12 mm/s = threshold of real hip movement; 55+ mm/s = full moderate-to-energetic thrusting
            energy = max(0.0, min(1.0, (imu_vel - 10.0) / 45.0))
            pos_pts = [(t, pos) for t, pos, _ in self._imu_samples]
            _, u_hz = self._estimate_cycle_hz(pos_pts, min_amp=2.5)
            self.user_hz = u_hz
        else:
            self.sync_source = "pawprints"
            # Pawprints movement score: 3.0 = threshold; 12.0+ = full moderate movement
            energy = max(0.0, min(1.0, (paw_score - 2.5) / 9.5))
            _, u_hz = self._estimate_cycle_hz(list(self._paw_samples), min_amp=2.0)
            self.user_hz = u_hz

        if energy < 0.12:
            self.sync_score = max(0.0, self.sync_score * 0.84)
            self.sync_status = "not_moving"
            return

        # 2. Blend reliable moderate-movement latch (75%) + gentle L0 cadence bonus (25%)
        cadence_bonus = 1.0
        if self.l0_hz >= 0.35 and self.user_hz >= 0.25:
            ratio = self.user_hz / max(0.25, self.l0_hz)
            if 0.60 <= ratio <= 1.50:
                cadence_bonus = 1.0
            elif ratio < 0.60:
                cadence_bonus = max(0.35, ratio / 0.60)
            else:
                cadence_bonus = max(0.45, 1.0 - (ratio - 1.50) * 0.4)

        target_score = max(0.0, min(1.0, energy * (0.75 + 0.25 * cadence_bonus)))
        self.sync_score = max(0.0, min(1.0, self.sync_score * 0.72 + target_score * 0.28))

        if self.sync_score >= 0.55:
            self.sync_status = "in_sync"
        elif self.l0_hz >= 0.4 and self.user_hz > 0.2 and (self.user_hz / self.l0_hz) > 1.55:
            self.sync_status = "too_fast"
        else:
            self.sync_status = "falling_behind"

    def _choose_recommended_mode(self, civet_mode: str) -> tuple[str, str]:
        cm = str(civet_mode or "neutral").lower()
        if cm == "denial":
            return "punish_motion", "Civet Denial active"
        if self.l0_hz > 2.2 and self.l0_amplitude >= 0.45:
            return "punish_motion", f"fast funscript peak ({self.l0_hz:.1f} Hz)"
        if 0.5 <= self.l0_hz <= 2.0 and self.l0_amplitude >= 0.50 and cm in ("escalate", "neutral", "custom", ""):
            return "thrust_reward", f"full-stroke rhythm window ({self.l0_hz:.1f} Hz, {int(self.l0_amplitude * 100)}% stroke)"
        return "neutral", "steady / calm section"

    def tick(self, now: float | None = None) -> dict[str, Any]:
        """Advance L0 analysis, rhythm-sync scoring, and (if enabled) Funscript Auto-Planning."""
        t = self.clock() if now is None else float(now)
        with self.lock:
            self._sample_user_sensors(t)
            amp, raw_hz = self._estimate_cycle_hz(list(self._l0_samples), min_amp=0.12)
            self.l0_amplitude = round(amp, 3)
            # Rolling average on L0 Hz (~1.5 s smoothing) so target cadence matches human response time
            if raw_hz <= 0.05:
                self._l0_hz_ema = self._l0_hz_ema * 0.85
            elif self._l0_hz_ema <= 0.05:
                self._l0_hz_ema = raw_hz
            else:
                self._l0_hz_ema = self._l0_hz_ema * 0.85 + raw_hz * 0.15
            self.l0_hz = round(self._l0_hz_ema, 2)
            self._compute_sync()

            civet_mode = str(getattr(self.pressure_control, "civet_mode", "neutral") or "neutral").lower()
            rec, reason = self._choose_recommended_mode(civet_mode)
            self.recommended_mode = rec

            mc = self.motion_control
            if (
                self.auto_plan_enabled
                and mc is not None
                and str(mc.settings.get("drive_mode") or "movement") == "movement"
            ):
                cur = str(getattr(mc, "motion_mode", "neutral") or "neutral")
                dwell = t - self._last_switch_at
                urgent_denial = (civet_mode == "denial" and cur == "thrust_reward")
                if rec != cur and (urgent_denial or self._last_switch_at == 0.0 or dwell >= self.min_dwell_seconds):
                    try:
                        mc.set_motion_mode(rec)
                        if self.restim_sensors is not None and hasattr(self.restim_sensors, "imu_control"):
                            try:
                                self.restim_sensors.imu_control.set_motion_mode(rec)
                            except Exception:
                                pass
                        self._last_switch_at = t
                        self.last_transition = {
                            "from": cur,
                            "to": rec,
                            "reason": reason,
                            "at": t,
                            "l0_hz": self.l0_hz,
                            "l0_amp": self.l0_amplitude,
                        }
                    except Exception:
                        pass
            return self.snapshot()

    def thrust_reward_volume_factor(self) -> float:
        """When Thrust Reward is active and L0 rhythm is 0.5-2.0 Hz, returns 0.80..1.00 scaled by sync_score."""
        with self.lock:
            if self.sync_source == "none" or self.sync_status == "idle":
                return 1.0
            return round(0.80 + 0.20 * self.sync_score, 4)

    def snapshot(self) -> dict[str, Any]:
        with self.lock:
            return {
                "auto_plan_enabled": self.auto_plan_enabled,
                "min_dwell_seconds": round(self.min_dwell_seconds, 1),
                "l0_current": round(self.l0_smooth, 3),
                "l0_raw": round(self.l0_current, 3),
                "l0_hz": self.l0_hz,
                "l0_amplitude": self.l0_amplitude,
                "recommended_mode": self.recommended_mode,
                "thrust_sync": {
                    "score": round(self.sync_score, 2),
                    "status": self.sync_status,
                    "source": self.sync_source,
                    "target_hz": self.l0_hz,
                    "user_hz": round(self.user_hz, 2),
                },
                "last_transition": dict(self.last_transition) if self.last_transition else None,
            }
