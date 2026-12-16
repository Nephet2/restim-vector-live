"""MultiFunPlayer lookahead axis (v107).

Players without a public API (SexLikeReal, for one) keep the funscript inside MultiFunPlayer, so Vector
only ever sees the live L0.  MultiFunPlayer can play a second axis linked to L0 with its own time offset:
with A1 linked to L0 and offset by -60 s, every A1 value that arrives now is the L0 position about a
minute from now.  This module turns that stream back into a lookahead:

- it keeps the recent L0 and lookahead-axis values on a "play clock" that stops while nothing arrives
  (a paused player), so a pause does not tear the two streams apart;
- it works out the offset itself by matching the axis against L0 as it arrives later (a full search
  from 5 to 120 s, then a narrow follow), and only calls the lookahead verified when the match is close;
  a seek, a wrong offset or an unrelated A1 (a real suction script) leaves it unverified;
- once verified it rebuilds a FunscriptTimeline from the axis history, so the rest-hold and /v1/state
  use the same windows (activity, energy band, trend) as a locked funscript.
"""
from __future__ import annotations

import threading
import time
from bisect import bisect_right
from collections import deque
from typing import Callable

from .timeline import FunscriptAction, FunscriptTimeline

AXIS_CHOICES = ("Off", "A1", "A2", "A3", "L1", "L2", "R0", "R1", "R2")
DEFAULT_AXIS = "A1"


class MfpLookahead:
    MIN_LAG = 5.0
    MAX_LAG = 120.0
    WINDOW = 30.0            # seconds of L0 matched against the axis
    PAUSE_GAP = 2.0          # no packet on either axis for this long: the player is paused
    ESTIMATE_EVERY = 2.0
    REBUILD_EVERY = 1.0
    GOOD_ERROR = 0.06        # mean |L0 - axis| at the best offset (0-1 positions)
    LOST_ERROR = 0.10
    MIN_SPREAD = 0.08        # L0 must move this much (std) for a match to mean anything

    def __init__(self, clock: Callable[[], float] = time.monotonic, axis: str = DEFAULT_AXIS) -> None:
        self.clock = clock
        self._lock = threading.RLock()
        self._axis = "Off"
        self.set_axis(axis)

    # ---- input -------------------------------------------------------------------------------------
    def set_axis(self, axis: str) -> None:
        axis = str(axis or "Off").strip().upper()
        axis = "Off" if axis in ("", "OFF", "L0") else axis
        with self._lock:
            if axis == self._axis and hasattr(self, "_l0"):
                return
            self._axis = axis
            self._reset_locked()

    @property
    def axis(self) -> str:
        return self._axis

    def _reset_locked(self) -> None:
        self._l0: deque[tuple[float, float]] = deque()
        self._ax: deque[tuple[float, float]] = deque()
        self._paused_total = 0.0
        self._last_packet: float | None = None
        self._last_play = 0.0
        self._lag: float | None = None
        self._error: float | None = None
        self._state = "off" if self._axis == "Off" else "waiting"
        self._misses = 0
        self._next_estimate = 0.0
        self._timeline: FunscriptTimeline | None = None
        self._timeline_built_at = -1e9
        self._origin = 0.0

    def observe(self, axis: str, value: float, received_at: float | None = None) -> None:
        code = str(axis or "").strip().upper()
        with self._lock:
            if self._axis == "Off" or code not in ("L0", self._axis):
                return
            at = self.clock() if received_at is None else float(received_at)
            if self._last_packet is not None and at - self._last_packet > self.PAUSE_GAP:
                self._paused_total += at - self._last_packet - 0.02
            self._last_packet = at
            play = at - self._paused_total
            self._last_play = play
            value = min(1.0, max(0.0, float(value)))
            (self._l0 if code == "L0" else self._ax).append((play, value))
            keep = play - (self.MAX_LAG + self.WINDOW + 30.0)
            for series in (self._l0, self._ax):
                while series and series[0][0] < keep:
                    series.popleft()

    # ---- clock -------------------------------------------------------------------------------------
    def _play_now_locked(self, now: float) -> float | None:
        if self._last_packet is None:
            return None
        if now - self._last_packet > self.PAUSE_GAP:
            return self._last_play
        return now - self._paused_total

    def _paused_locked(self, now: float) -> bool:
        return self._last_packet is None or now - self._last_packet > self.PAUSE_GAP

    # ---- offset ------------------------------------------------------------------------------------
    @staticmethod
    def _sampler(series):
        times = [t for t, _ in series]
        values = [v for _, v in series]

        def at(t: float) -> float | None:
            i = bisect_right(times, t) - 1
            return None if i < 0 else values[i]
        return at, (times[0] if times else None)

    def _match(self, l0_at, ax_at, grid, lag) -> float | None:
        total, n = 0.0, 0
        for t in grid:
            a, b = l0_at(t), ax_at(t - lag)
            if a is None or b is None:
                return None
            total += abs(a - b)
            n += 1
        return total / n if n else None

    def tick(self, now: float | None = None) -> None:
        """Re-check the offset now and then (cheap: a coarse search, then a narrow one)."""
        now = self.clock() if now is None else float(now)
        with self._lock:
            if self._axis == "Off" or now < self._next_estimate:
                return
            self._next_estimate = now + self.ESTIMATE_EVERY
            play = self._play_now_locked(now)
            if play is None or self._paused_locked(now) or len(self._l0) < 20 or len(self._ax) < 20:
                if self._state not in ("verified",):
                    self._state = "waiting"
                return
            l0_at, _ = self._sampler(self._l0)
            ax_at, ax_first = self._sampler(self._ax)
            fine = [play - self.WINDOW + i * 0.1 for i in range(int(self.WINDOW * 10))]
            values = [l0_at(t) for t in fine]
            if any(v is None for v in values):
                self._state = "waiting" if self._state != "verified" else self._state
                return
            mean = sum(values) / len(values)
            spread = (sum((v - mean) ** 2 for v in values) / len(values)) ** 0.5
            if spread < self.MIN_SPREAD:
                return                                   # a rest: nothing to match, keep what we had
            longest = min(self.MAX_LAG, play - self.WINDOW - ax_first)
            if longest < self.MIN_LAG:
                self._state = "waiting"
                return
            if self._state == "verified" and self._lag is not None:
                lags = [self._lag + (i - 20) * 0.1 for i in range(41)]
                scored = [(e, lag) for lag in lags if self.MIN_LAG <= lag <= longest
                          for e in [self._match(l0_at, ax_at, fine, lag)] if e is not None]
                if scored:
                    err, lag = min(scored)
                    if err <= self.LOST_ERROR:
                        self._lag, self._error, self._misses = round(lag, 1), round(err, 3), 0
                        self._timeline_built_at = -1e9
                        return
                self._misses += 1
                if self._misses < 2:
                    return
                self._state, self._lag, self._error = "searching", None, None
                return
            coarse_grid = fine[::5]
            coarse = []
            lag = self.MIN_LAG
            while lag <= longest + 1e-9:
                err = self._match(l0_at, ax_at, coarse_grid, lag)
                if err is not None:
                    coarse.append((err, lag))
                lag += 0.5
            if not coarse:
                self._state = "waiting"
                return
            _err, best = min(coarse)
            refined = [(e, lag) for lag in (best + (i - 6) * 0.1 for i in range(13))
                       if self.MIN_LAG <= lag <= longest
                       for e in [self._match(l0_at, ax_at, fine, lag)] if e is not None]
            err, lag = min(refined) if refined else min(coarse)
            median = sorted(e for e, _ in coarse)[len(coarse) // 2]
            if err <= self.GOOD_ERROR and err <= 0.4 * median:
                self._state, self._lag, self._error, self._misses = "verified", round(lag, 1), round(err, 3), 0
                self._timeline_built_at = -1e9
            else:
                self._state, self._lag, self._error = "searching", None, round(err, 3)

    # ---- lookahead ---------------------------------------------------------------------------------
    def verified(self, now: float | None = None) -> bool:
        now = self.clock() if now is None else float(now)
        with self._lock:
            return self._state == "verified" and self._lag is not None and not self._paused_locked(now)

    def _timeline_locked(self, now: float) -> tuple[FunscriptTimeline, float] | None:
        play = self._play_now_locked(now)
        if play is None or self._lag is None or len(self._ax) < 2:
            return None
        if self._timeline is None or now - self._timeline_built_at >= self.REBUILD_EVERY:
            ax_at, first = self._sampler(self._ax)
            last = self._ax[-1][0]
            origin = first + self._lag
            actions = []
            t = first
            while t <= last + 1e-9:
                actions.append(FunscriptAction(round(t + self._lag - origin, 3), ax_at(t)))
                t += 0.1
            if len(actions) < 2:
                return None
            timeline = FunscriptTimeline(clock=self.clock)
            timeline.load_actions(actions, f"MFP {self._axis} lookahead")
            timeline.set_clock_mode(FunscriptTimeline.CLOCK_MANUAL)
            self._timeline, self._origin, self._timeline_built_at = timeline, origin, now
        position = play - self._origin
        if position < 0.0:
            return None
        self._timeline.manual_seek(position)
        return self._timeline, position

    def seconds_until_active(self, horizon: float, now: float | None = None) -> float | None:
        """Like FunscriptTimeline.seconds_until_active, within what the axis can see."""
        now = self.clock() if now is None else float(now)
        with self._lock:
            if not self.verified(now):
                return None
            built = self._timeline_locked(now)
            if built is None:
                return None
            return built[0].seconds_until_active(min(float(horizon), max(0.0, self._lag - 1.0)))

    def position_seconds(self) -> float | None:
        return None        # never claims a script position: it is a lookahead, not a loaded file

    def lookahead_windows(
        self,
        horizon: float = 24.0,
        window_s: float = 8.0,
        step_s: float = 1.0,
        now: float | None = None,
    ) -> list[tuple[float, dict]]:
        """Sample future windows from the verified MFP lookahead axis."""
        now = self.clock() if now is None else float(now)
        with self._lock:
            if not self.verified(now):
                return []
            built = self._timeline_locked(now)
            if built is None or self._lag is None:
                return []
            usable = min(float(horizon), max(0.0, self._lag - window_s))
            if usable <= 0.0:
                return []
            return built[0].lookahead_windows(horizon=usable, window_s=window_s, step_s=step_s)

    def snapshot(self, now: float | None = None) -> dict | None:
        """The /v1/state timeline shape (synced, now, next_10_seconds, next_30_seconds) or None."""
        now = self.clock() if now is None else float(now)
        with self._lock:
            if not self.verified(now):
                return None
            built = self._timeline_locked(now)
            if built is None:
                return None
            snap = built[0].snapshot()
            if not snap.get("synced"):
                return None
            return {
                "synced": True,
                "source": "mfp_lookahead_axis",
                "axis": self._axis,
                "lookahead_seconds": self._lag,
                "now": snap.get("now"),
                "next_10_seconds": snap.get("next_10_seconds"),
                "next_30_seconds": snap.get("next_30_seconds"),
                "remaining_seconds": None,
                "clock_authoritative": False,
                "energy_note": ("from MultiFunPlayer's time-shifted lookahead axis: relative script energy "
                                "ahead, not physical output intensity"),
            }

    def status(self, now: float | None = None) -> dict:
        now = self.clock() if now is None else float(now)
        with self._lock:
            state = self._state
            if state == "verified" and self._paused_locked(now):
                state = "paused"
            text = {
                "off": "Lookahead axis off",
                "waiting": f"Lookahead: waiting for {self._axis} and L0 from MultiFunPlayer",
                "searching": f"Lookahead: {self._axis} does not match L0 yet (searching 5-120 s)",
                "paused": f"Lookahead: {self._axis} {self._lag:g} s ahead (player paused)" if self._lag else "",
                "verified": f"Lookahead: {self._axis} verified, {self._lag:g} s ahead of L0" if self._lag else "",
            }.get(state, state)
            return {"axis": self._axis, "state": state, "offset_seconds": self._lag,
                    "match_error": self._error, "text": text}
