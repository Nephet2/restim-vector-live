"""One Civet response-curve control loop (used for Handy stroke and Restim volume).

Averaged pressure between CivLOW and CivHIGH drives a drawn curve. The output
follows the curve down at once when pressure rises; when pressure falls past a
dead band it holds for the hold time, then recovers exponentially. Any rise during
the hold or recovery cuts at once and restarts the hold.

With baseline tracking (settings 'track' > 0 seconds) CivLOW starts at its set
point and then follows a slow exponential average of pressure, so slow sensor or
body drift is compensated; CivHIGH stays the same kPa above it. A change of the
CivLOW set point starts the baseline again from the new set point."""
import math

from .spatial_curves_math import evaluate

SNAP = 5e-4


class CurveLoop:
    def __init__(self, now):
        self.value = 1.0
        self.last = now
        self.average = None
        self.drive = 0.
        self.target = 1.0
        self.reference = 0.
        self.hold_since = now
        self.decaying = False
        self.plan = None          # (base, value, target, ramp begin or None)
        self.baseline = None      # tracked CivLOW in kPa (None: fixed set point)
        self.set_point = None
        self.low = self.high = None

    def reset(self, now, reference=1.):
        """Seed the average from the next reading; hold from the current value.
        Reference 1 means a value seeded below the curve recovers after the hold.
        The tracked baseline starts again from the CivLOW set point."""
        self.average, self.reference, self.hold_since, self.decaying = None, float(reference), now, False
        self.baseline = None
        self.last = now

    def _bounds(self, settings, pressure, dt):
        """CivLOW and CivHIGH in kPa for this tick, moving the tracked baseline."""
        point, span, track = settings['civ_low'], settings['civ_high']-settings['civ_low'], settings.get('track', 0)
        if track <= 0:
            self.baseline = None
        elif self.baseline is None or point != self.set_point:
            self.baseline = point
        elif pressure is not None and math.isfinite(pressure):
            self.baseline += (pressure-self.baseline)*(1-math.exp(-dt/track))
        self.set_point = point
        low = point if self.baseline is None else self.baseline
        self.low, self.high = low, low+span
        return low, low+span

    @staticmethod
    def curve_value(settings, drive):
        floor = settings['min']/100
        return floor + (1-floor)*evaluate(settings['curve'], drive)

    def advance(self, now, pressure, settings, enabled=True, fault=False, positive=False):
        """settings: civ_low, civ_high, average, hold, deadband, min, curve, recovery."""
        dt = max(0., now-self.last)
        self.last = now
        s, tau = self.value, settings['recovery']
        if fault:
            self.decaying = False
            self.plan = (now, s, s, None)
            return s
        if not enabled:
            # Switched off: ease back to full, no hold.
            self.decaying, self.target = False, 1.0
            s = 1.0 + (s-1.0)*math.exp(-dt/tau)
            s = self.value = 1.0 if abs(s-1.0) < SNAP else s
            self.plan = (now, s, 1.0, now if s < 1 else None)
            return s
        if pressure is not None and math.isfinite(pressure):
            averaging = settings['average']
            if self.average is None or averaging <= 0: self.average = pressure
            else: self.average += (pressure-self.average)*(1-math.exp(-dt/averaging))
        low, high = self._bounds(settings, pressure, dt)
        if self.average is not None:
            self.drive = min(1., max(0., (self.average-low)/(high-low)))
        target = self.target = self.curve_value(settings, self.drive)
        band = settings['deadband']/100
        if positive:
            if target > s + 1e-9 or s <= target + SNAP or self.drive > self.reference:
                # Rising pressure or rising part of a positive-gain curve: climb at once.
                s, self.reference, self.hold_since, self.decaying = target, self.drive, now, False
            elif self.drive >= self.reference - band:
                # Steady or within the dead band: hold peak output.
                self.reference = max(self.reference, self.drive)
                self.hold_since, self.decaying = now, False
            else:
                self.decaying = True
                begin = self.hold_since + settings['hold']
                if now > begin:
                    s = target + (s-target)*math.exp(-(now-max(begin, now-dt))/tau)
                    if abs(s-target) < SNAP:
                        s, self.reference, self.hold_since, self.decaying = target, self.drive, now, False
        elif target < s - 1e-9:
            # Rising pressure: follow the curve down at once, restart the hold.
            s, self.reference, self.hold_since, self.decaying = target, self.drive, now, False
        elif s >= target - SNAP or self.drive > self.reference:
            # On the curve, or pressure rising past where this value was set (a rising
            # part of the curve): follow at once. Only falling pressure holds and ramps.
            s, self.reference, self.hold_since, self.decaying = target, self.drive, now, False
        elif self.drive >= self.reference - band:
            # Steady or within the dead band: keep holding.
            self.reference = max(self.reference, self.drive)
            self.hold_since, self.decaying = now, False
        else:
            self.decaying = True
            begin = self.hold_since + settings['hold']
            if now > begin:
                s = target + (s-target)*math.exp(-(now-max(begin, now-dt))/tau)
                if abs(s-target) < SNAP:
                    s, self.reference, self.hold_since, self.decaying = target, self.drive, now, False
        self.value = s
        self.plan = (now, s, target, self.hold_since + settings['hold'] if self.decaying else None)
        return s

    @staticmethod
    def plan_value(plan, at, recovery):
        base, s, target, begin = plan
        if begin is None or s == target: return s
        begin = max(begin, base)
        if at <= begin: return s
        value = target + (s-target)*math.exp(-(at-begin)/recovery)
        return target if abs(value-target) < SNAP else value

    def hold_left(self, hold):
        return max(0., self.hold_since+hold-self.last) if self.decaying else None

    def snapshot(self, hold):
        return dict(average_kpa=self.average, drive=self.drive, curve_target=self.target,
                    low_kpa=self.low, high_kpa=self.high, tracking=self.baseline is not None,
                    value=self.value, decaying=self.decaying, hold_left=self.hold_left(hold))
