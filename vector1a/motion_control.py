"""Pawprints movement response curves, and the Civet + Pawprints combination the outputs see (2026-12-04).

MotionControl is the Civet's PressureControl driven by the Pawprints movement score instead of kPa
(pawprints_motion: user-set levels, by default still < 2, shifting < 6, moving < 10, vigorous above;
curves default to cutting from 2 to 10). Curve mode only, for
Restim volume, Handy stroke and VacuGlide speed, with the same loop: rising movement cuts at once,
falling movement holds, then recovers. A stale Pawprints with a curve on latches exactly like a stale
Civet (user's decision): volume held at zero, the Handy stopped, VacuGlide rested, until the curves are
switched off and applied. Settings: pawprints-curves.json beside this file.

CombinedControl is what Restim, the Handy and VacuGlide are given: the factors of every sensor multiply
(user's decision), so neither can raise an output above normal, and a fault from either stops output."""
import math
from pathlib import Path

from .pressure_control import DEFAULTS, PressureControl

MOTION_DEFAULTS = dict(DEFAULTS, stroke_mode='curve', volume_mode='curve',
                       civ_low=2.0, civ_high=10.0, stroke_average=0.0, stroke_hold=5.0, stroke_recovery=2.0,
                       stroke_deadband=3.0, stroke_min=0.0, stroke_track=0.0,
                       vol_civ_low=2.0, vol_civ_high=10.0, vol_average=0.0, vol_hold=5.0, vol_recovery=2.0,
                       vol_deadband=3.0, vol_min=40.0, vol_track=0.0,
                       glide_civ_low=2.0, glide_civ_high=10.0, glide_average=0.0, glide_hold=5.0,
                       glide_recovery=2.0, glide_deadband=3.0, glide_min=0.0, glide_track=0.0)
STALE_FAULT = 'Pawprints disconnected or readings stale. Output is held at zero.'


class PawprintsDrive:
    """The Pawprints as a 'sensor' for PressureControl: its movement score stands in for kPa."""

    def __init__(self, pawprints):
        self.pawprints = pawprints

    @property
    def thread(self):
        return getattr(self.pawprints.sensor, 'thread', None)

    def snapshot(self):
        snap = self.pawprints.snapshot()
        fresh = bool(snap.get('fresh'))
        motion = snap.get('motion') or {}
        sensor = snap.get('sensor') or {}
        score = motion.get('score') if fresh else None
        return {'fresh': fresh, 'pressure_kpa': score, 'state': motion.get('state') if fresh else None,
                'status': sensor.get('status'), 'battery': sensor.get('battery')}

    def connect(self):
        self.pawprints.sensor.connect()

    def disconnect(self):
        self.pawprints.sensor.disconnect()


class MotionControl(PressureControl):
    def __init__(self, sensor, clock=None, path=None):
        path = Path(path) if path else Path(__file__).with_name('pawprints-curves.json')
        if clock is None:
            super().__init__(sensor, path=path)
        else:
            super().__init__(sensor, clock=clock, path=path)
        # PressureControl loads a saved file through self.validate (MOTION_DEFAULTS); otherwise start from them.
        if self.settings.get('volume_mode') != 'curve':
            self.settings = self.validate({})

    @staticmethod
    def validate(data):
        merged = dict(MOTION_DEFAULTS)
        merged.update(data or {})
        merged['stroke_mode'] = merged['volume_mode'] = 'curve'
        return PressureControl.validate(merged)

    def configure(self, settings, enabled, stroke_enabled=None, glide_enabled=None):
        try:
            return super().configure(settings, enabled, stroke_enabled, glide_enabled)
        except ValueError as exc:
            text = (str(exc).replace('Connect the Civet', 'Connect the Pawprints')
                    .replace('Switch pressure control off', 'Switch the Pawprints curves off'))
            raise ValueError(text) from None

    def show(self, parent, stop_output):
        if self.window is not None and self.window.winfo_exists():
            self.window.lift()
            return
        from .motion_window import show
        show(self, parent, stop_output)

    def close(self):
        """The Pawprints sensor belongs to PawprintsControl, which closes it."""

    def _update(self):
        """Stale-reading fault latch (the A/B hysteresis is not used: curves only)."""
        if not self.active:
            return
        if not self.sensor.snapshot()['fresh']:
            self.fault = STALE_FAULT


def _product(values):
    result = 1.0
    for value in values:
        value = float(value)
        result *= value if math.isfinite(value) else 1.0
    return result


class CombinedControl:
    """Civet and Pawprints together, for Restim (tcode), the Handy (stroke) and VacuGlide (glide)."""

    def __init__(self, *parts):
        self.parts = parts

    enabled = property(lambda self: any(p.enabled for p in self.parts))
    stroke_enabled = property(lambda self: any(p.stroke_enabled for p in self.parts))
    glide_enabled = property(lambda self: any(p.glide_enabled for p in self.parts))
    active = property(lambda self: any(p.active for p in self.parts))
    fault = property(lambda self: ' '.join(p.fault for p in self.parts if p.fault))

    def target(self):
        return _product(p.target() for p in self.parts)

    def gain(self):
        return _product(p.gain() for p in self.parts)

    def tcode(self, message):
        for part in self.parts:
            if part.enabled:
                message = part.tcode(message)
        return message

    def pcm16(self, frames, rate=44100, channels=2):
        for part in self.parts:
            frames = part.pcm16(frames, rate, channels)
        return frames

    def stroke_advance(self, now=None):
        return _product(p.stroke_advance(now) for p in self.parts)

    def stroke_factor(self, delta=0.):
        return _product(p.stroke_factor(delta) for p in self.parts)

    def stroke_revision(self):
        return tuple(p.stroke_revision() for p in self.parts)

    def glide_factor(self, now=None):
        return _product(p.glide_factor(now) for p in self.parts)
