"""Gwendolyn level band: an opt-in +/-15% multiplier per output, Primary and Prostate.

Gwendolyn (the companion app) may set each output's level within 15% of what Vector would
otherwise send. The band is separate from spatial gain, so the operator's sliders and her
moves never compete. It is off by default; with it off the gains are exactly 1.0.

Safety rules (alpha95 review by Vector's builder):
- Stop, Neutral, unticking and the ceiling expiry bump an epoch. A command carrying an older
  epoch (a cue that finished, or an HTTP retry, after Stop) is refused and changes nothing.
- Reset snaps the effective gains straight to 1.0, with no ramp.
- Vector enforces the ceiling itself: the first raise starts a deadline (at most 300 s); a
  re-adjust keeps it; on expiry positive offsets clear to 0 and reductions stay.
- Readback separates the accepted target from what was delivered: clipped (already at 100%)
  and muted (nothing to scale) describe a sample processed after the request (delivered_seq).
"""
from __future__ import annotations

import threading
import time

from .spatial_gain import SpatialGainController

OUTPUTS = ('primary', 'prostate')
OFF_MESSAGE = 'Gwendolyn level control is off in Vector'
STALE_MESSAGE = 'stale command'


class BandRefused(Exception):
    """A level command Vector will not apply; status is the HTTP status to return."""

    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.status = int(status)
        self.message = str(message)


class GwendolynBand:
    PERCENT = 15.0
    MAX_CEILING = 300.0

    def __init__(self, *, now: float | None = None) -> None:
        t = time.monotonic() if now is None else float(now)
        self._lock = threading.RLock()
        self._gain = {name: SpatialGainController(now=t) for name in OUTPUTS}
        self._target = {name: 0.0 for name in OUTPUTS}
        self._enabled = False
        self.hold = False
        self.request_id = ''
        self.request_seq = 0
        self.epoch = 0
        self.delivered_seq = 0
        self._flags = {'primary_clipped': None, 'prostate_clipped': None,
                       'primary_muted': None, 'prostate_muted': None}
        self._deadline: float | None = None
        self._ceiling = self.MAX_CEILING

    # ---- control ------------------------------------------------------------------------------
    @property
    def enabled(self) -> bool:
        return self._enabled

    def set_enabled(self, flag: bool, *, now: float | None = None) -> None:
        with self._lock:
            if not flag and self._enabled:
                self.reset(now=now, reason='untick')
            self._enabled = bool(flag)

    def command(self, primary=None, prostate=None, *, both=None, hold=None, request_id='', epoch,
                ceiling_seconds: float = MAX_CEILING, now: float | None = None) -> dict:
        t = time.monotonic() if now is None else float(now)
        if both is not None:
            primary = prostate = both
        with self._lock:
            if not self._enabled:
                raise BandRefused(409, OFF_MESSAGE)
            if int(epoch) != self.epoch:
                raise BandRefused(409, STALE_MESSAGE)
            values = {}
            for name, raw in zip(OUTPUTS, (primary, prostate)):
                if raw is None:
                    values[name] = self._target[name]
                    continue
                if isinstance(raw, bool) or not isinstance(raw, (int, float)):
                    raise BandRefused(400, f'{name} must be a level offset in percent')
                if not -self.PERCENT <= float(raw) <= self.PERCENT:
                    raise BandRefused(400, f'{name} must be within {self.PERCENT:g}% of the baseline')
                values[name] = round(float(raw), 3)
            if primary is None and prostate is None:
                raise BandRefused(400, 'give primary, prostate or both')
            if hold is not None and not isinstance(hold, bool):
                raise BandRefused(400, 'hold must be true or false')
            was_raised = self._raised()
            for name in OUTPUTS:
                self._target[name] = values[name]
                self._gain[name].set_target(1.0 + values[name] / 100.0, minimum=0.85, maximum=1.15, now=t)
            if self._raised():
                if not was_raised:
                    self._ceiling = max(0.0, min(self.MAX_CEILING, float(ceiling_seconds)))
                    self._deadline = t + self._ceiling
            else:
                self._deadline = None
            if hold is not None:
                self.hold = hold
            self.request_id = str(request_id or '')[:100]
            self.request_seq += 1
            return {'ok': True, 'request_seq': self.request_seq, 'epoch': self.epoch}

    def reset(self, *, now: float | None = None, reason: str = '') -> None:
        """Stop, Neutral, untick: both outputs straight back to the baseline, no ramp."""
        t = time.monotonic() if now is None else float(now)
        with self._lock:
            for name in OUTPUTS:
                self._target[name] = 0.0
                gain = self._gain[name]
                gain.set_target(1.0, minimum=0.85, maximum=1.15, now=t)
                gain.effective = 1.0
            self.hold = False
            self._deadline = None
            self.epoch += 1

    def tick(self, *, now: float | None = None) -> bool:
        """Clear positive offsets when the ceiling passes; reductions stay. True when it expired."""
        t = time.monotonic() if now is None else float(now)
        with self._lock:
            if self._deadline is None or t < self._deadline:
                return False
            for name in OUTPUTS:
                if self._target[name] > 0.0:
                    self._target[name] = 0.0
                    self._gain[name].set_target(1.0, minimum=0.85, maximum=1.15, now=t)
            self._deadline = None
            self.epoch += 1
            return True

    # ---- output -------------------------------------------------------------------------------
    def gains(self, *, now: float | None = None, ramp_per_second: float) -> tuple[float, float]:
        with self._lock:
            if not self._enabled:
                return 1.0, 1.0
            return tuple(self._gain[name].update(ramp_per_second=ramp_per_second, now=now) for name in OUTPUTS)

    def note_delivered(self, seq: int, *, primary_clipped: bool, prostate_clipped: bool,
                       primary_muted: bool, prostate_muted: bool) -> None:
        with self._lock:
            self.delivered_seq = int(seq)
            self._flags = {'primary_clipped': bool(primary_clipped), 'prostate_clipped': bool(prostate_clipped),
                           'primary_muted': bool(primary_muted), 'prostate_muted': bool(prostate_muted)}

    def state(self, *, now: float | None = None) -> dict:
        t = time.monotonic() if now is None else float(now)
        with self._lock:
            state = {'enabled': self._enabled, 'hold': self.hold, 'request_id': self.request_id,
                     'request_seq': self.request_seq, 'epoch': self.epoch, 'percent': self.PERCENT,
                     'delivered_seq': self.delivered_seq,
                     'positive_deadline_in_seconds': (None if self._deadline is None
                                                      else round(max(0.0, self._deadline - t), 3))}
            for name in OUTPUTS:
                state[f'{name}_offset_percent'] = self._target[name]
                state[f'{name}_effective_percent'] = round((self._gain[name].effective - 1.0) * 100.0, 3)
            state.update(self._flags)
            return state

    def _raised(self) -> bool:
        return any(value > 0.0 for value in self._target.values())


def apply_band(band: GwendolynBand | None, primary_volume: float, prostate_volume: float,
               authored_v0: float | None, *, now: float | None = None, ramp_per_second: float,
               base_muted: bool) -> tuple[float, float, float | None]:
    """The composition step: scale what Vector would otherwise send on each output (an authored V0
    owns Primary when present), cap at 100%, and record the delivered flags for this sample.
    Off (or no band): the volumes come back untouched."""
    if band is None or not band.enabled:
        return primary_volume, prostate_volume, authored_v0
    band.tick(now=now)  # the ceiling runs on the output clock, whatever Gwendolyn is doing
    primary_gain, prostate_gain = band.gains(now=now, ramp_per_second=ramp_per_second)
    sent_primary = authored_v0 if authored_v0 is not None else primary_volume

    def scale(volume, gain):
        return min(1.0, max(0.0, volume * gain))
    band.note_delivered(band.request_seq,
                        primary_clipped=sent_primary * primary_gain > 1.0 + 1e-9,
                        prostate_clipped=prostate_volume * prostate_gain > 1.0 + 1e-9,
                        primary_muted=bool(base_muted or sent_primary <= 0.0),
                        prostate_muted=bool(base_muted or prostate_volume <= 0.0))
    return (scale(primary_volume, primary_gain), scale(prostate_volume, prostate_gain),
            None if authored_v0 is None else scale(authored_v0, primary_gain))
