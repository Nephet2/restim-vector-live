"""MultiFunPlayer live L0 as a Handy Follow source.

MFP is run with a negative video offset (for example -3 s) so its L0 arrives
early, and Vector delays Restim by the same look-ahead. Motion that Restim plays
at time T therefore arrived at T - look-ahead. The Handy gets the same mapping:
its "script clock" is arrival time, and its playback position is now - look-ahead.
Only arrived data is known, so planning is limited to the look-ahead horizon.
"""
from bisect import bisect_left, bisect_right
import json
from collections import deque
from math import isfinite
from threading import Lock
from time import monotonic

LABEL = "MFP live L0 + look-ahead"
VIDEO_CLOCK = "Video clock (MPC / direct player)"
STALE_SECONDS = 1.5
KEEP_SECONDS = 20.


class LiveLookahead:
    def __init__(self, clock=monotonic):
        self.clock = clock
        self._lock = Lock()
        self._times = deque()
        self._values = deque()
        self.last_received = None

    def clear(self):
        with self._lock:
            self._times.clear()
            self._values.clear()
            self.last_received = None

    def receive(self, value, interval_ms=0, now=None):
        now = self.clock() if now is None else float(now)
        value = float(value)
        if not isfinite(value) or not isfinite(now):
            return
        # A T-code interval means "reach this value interval ms from now".
        at = now + max(0., float(interval_ms or 0)) / 1000
        with self._lock:
            if self.last_received is not None and now - self.last_received > STALE_SECONDS:
                # A pause/seek gap: never interpolate across it.
                self._times.clear()
                self._values.clear()
            # A newer command supersedes any later-dated target still queued.
            while self._times and self._times[-1] >= at:
                self._times.pop()
                self._values.pop()
            self._times.append(at)
            self._values.append(max(0., min(1., value)))
            self.last_received = now
            while len(self._times) > 2 and self._times[1] < now - KEEP_SECONDS:
                self._times.popleft()
                self._values.popleft()

    def value_at(self, at):
        with self._lock:
            times, values = self._times, self._values
            if not times:
                return None
            if at <= times[0]:
                return values[0]
            if at >= times[-1]:
                return values[-1]
            i = bisect_right(times, at)
            t0, t1 = times[i - 1], times[i]
            v0, v1 = values[i - 1], values[i]
            return v0 + (v1 - v0) * (at - t0) / (t1 - t0) if t1 > t0 else v1

    def reversals(self, start, end):
        """Arrival times of direction changes in [start, end]: knots for the planner."""
        with self._lock:
            times, values = list(self._times), list(self._values)
        if len(times) < 3:
            return []
        first = max(1, bisect_left(times, start))
        last = min(len(times) - 1, bisect_right(times, end))
        knots = []
        for i in range(first, last):
            before, after = values[i] - values[i - 1], values[i + 1] - values[i]
            if before * after < 0 or (before != 0 and after == 0) or (before == 0 and after != 0):
                knots.append(times[i])
        return knots

    def frame(self, now, lookahead):
        with self._lock:
            if self.last_received is None or not self._times:
                return None
            known_until = self._times[-1]
            fresh = now - self.last_received < STALE_SECONDS
        if not fresh or not isfinite(lookahead) or lookahead <= 0:
            return None
        return {"playing": True, "position": now - lookahead, "received_at": now,
                "source": LABEL, "label": f"MFP live L0 + {lookahead:g} s look-ahead",
                "precise": True, "rate": 1., "live": True, "known_until": known_until,
                "sample": self._sample, "action_times": self.reversals}

    def _sample(self, at):
        value = self.value_at(at)
        return 0.5 if value is None else value


def _follow_path():
    from .settings import settings_path
    return settings_path().with_name("handy-follow.json")


def load_follow_source(path=None):
    try:
        value = json.loads((path or _follow_path()).read_text(encoding="utf-8")).get("source")
    except (OSError, ValueError, AttributeError):
        value = None
    return value if value in (LABEL, VIDEO_CLOCK) else VIDEO_CLOCK


def save_follow_source(value, path=None):
    if value not in (LABEL, VIDEO_CLOCK):
        return
    try:
        (path or _follow_path()).write_text(json.dumps({"source": value}), encoding="utf-8")
    except OSError:
        pass
