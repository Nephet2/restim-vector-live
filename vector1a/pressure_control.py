"""Independent Civet attenuation for Signal Lab and Vector output layers.

Restim volume and the Handy stroke each have two modes:
- "ab": the shared A/B hysteresis (reduce at B, restore at A) with response and
  recovery time constants;
- "curve": a drawn response curve maps averaged pressure between CivLOW and
  CivHIGH to the output factor: instant on rising pressure, then a hold and a
  recovery ramp once pressure decays past a small dead band (pressure_loop.py).
  Optional baseline tracking lets CivLOW follow a slow pressure average."""
from array import array
import json
import math
from pathlib import Path
import re
import threading
import time
from .civet import Civet
from .pressure_loop import CurveLoop
from .spatial_curves_math import validate_curve

DEFAULTS = dict(lower=21.0, upper=22.0, reduction=20.0, response=.25, recovery=2.0,
                stroke_reduction=50.0, stroke_response=.5, stroke_recovery=2.0,
                stroke_mode='ab', civ_low=21.0, civ_high=23.0, stroke_average=.5, stroke_hold=10.0,
                stroke_deadband=3.0, stroke_min=0.0, stroke_track=0.0,
                stroke_curve=dict(points=[[0, 100], [100, 0]], interpolation='smooth'),
                volume_mode='ab', vol_civ_low=21.0, vol_civ_high=23.0, vol_average=.5, vol_hold=5.0,
                vol_recovery=2.0, vol_deadband=3.0, vol_min=40.0, vol_track=0.0,
                vol_curve=dict(points=[[0, 100], [100, 0]], interpolation='smooth'),
                glide_civ_low=21.0, glide_civ_high=23.0, glide_average=.5, glide_hold=5.0,
                glide_recovery=2.0, glide_deadband=3.0, glide_min=0.0, glide_track=0.0,
                glide_curve=dict(points=[[0, 100], [100, 0]], interpolation='smooth'),
                mb_speed_civ_low=21.0, mb_speed_civ_high=23.0, mb_speed_average=.5, mb_speed_hold=3.0,
                mb_speed_recovery=5.0, mb_speed_deadband=3.0, mb_speed_min=0.0, mb_speed_track=0.0,
                mb_speed_curve=dict(points=[[0, 0], [100, 100]], interpolation='smooth'),
                mb_twirl_civ_low=21.0, mb_twirl_civ_high=23.0, mb_twirl_average=.5, mb_twirl_hold=3.0,
                mb_twirl_recovery=5.0, mb_twirl_deadband=3.0, mb_twirl_min=0.0, mb_twirl_track=0.0,
                mb_twirl_curve=dict(points=[[0, 0], [100, 100]], interpolation='smooth'))
NUMBERS = [('lower',-100,500), ('upper',-100,500), ('reduction',0,100), ('response',.02,10),
           ('recovery',.02,30), ('stroke_reduction',0,100), ('stroke_response',.02,10),
           ('stroke_recovery',.02,30), ('civ_low',-100,500), ('civ_high',-100,500),
           ('stroke_average',0,10), ('stroke_hold',0,90), ('stroke_deadband',0,25), ('stroke_min',0,100),
           ('vol_civ_low',-100,500), ('vol_civ_high',-100,500), ('vol_average',0,10), ('vol_hold',0,90),
           ('vol_recovery',.02,30), ('vol_deadband',0,25), ('vol_min',0,100),
           ('stroke_track',0,600), ('vol_track',0,600),
           ('glide_civ_low',-100,500), ('glide_civ_high',-100,500), ('glide_average',0,10),
           ('glide_hold',0,90), ('glide_recovery',.02,30), ('glide_deadband',0,25), ('glide_min',0,100),
           ('glide_track',0,600),
           ('mb_speed_civ_low',-100,500), ('mb_speed_civ_high',-100,500), ('mb_speed_average',0,10),
           ('mb_speed_hold',0,90), ('mb_speed_recovery',.02,30), ('mb_speed_deadband',0,25),
           ('mb_speed_min',0,100), ('mb_speed_track',0,600),
           ('mb_twirl_civ_low',-100,500), ('mb_twirl_civ_high',-100,500), ('mb_twirl_average',0,10),
           ('mb_twirl_hold',0,90), ('mb_twirl_recovery',.02,30), ('mb_twirl_deadband',0,25),
           ('mb_twirl_min',0,100), ('mb_twirl_track',0,600)]
CURVE_KEYS = ('stroke_curve', 'vol_curve', 'glide_curve', 'mb_speed_curve', 'mb_twirl_curve')
MODES = ('ab', 'curve')
REVISION_STEP = .02     # replan the Handy only when the plan is off by >= 2% of stroke
REVISION_SECONDS = .5   # and at most twice a second


def loop_settings(settings, which):
    """The CurveLoop view of the stroke ('stroke'), volume ('vol') or VacuGlide ('glide') settings."""
    if which == 'stroke':
        keys = dict(civ_low='civ_low', civ_high='civ_high', average='stroke_average', hold='stroke_hold',
                    deadband='stroke_deadband', min='stroke_min', curve='stroke_curve',
                    recovery='stroke_recovery', track='stroke_track')
    else:
        keys = {name: f'{which}_{name}' for name in
                ('civ_low', 'civ_high', 'average', 'hold', 'deadband', 'min', 'curve', 'recovery', 'track')}
    return {name: settings[key] for name, key in keys.items()}


class PressureControl:
    def __init__(self, sensor=None, clock=time.monotonic, path=None):
        self.sensor = sensor or Civet()
        self.clock = clock
        self.path = Path(path) if path else Path(__file__).with_name('civet-pressure.json')
        self.lock = threading.RLock()
        self.settings = dict(DEFAULTS)
        self.enabled = False
        self.stroke_enabled = False
        self.reduced = False
        self.fault = ''
        self.current = 1.0
        self.last = clock()
        self.window = None
        self.handy_control = None  # set by the app: the Civet window mirrors its stroke range
        self.motorbunny_control = None  # set by the app: Civet window mirrors Speed & Twirl ranges
        # Stroke width factor (1 = the operator's full range), smoothed independently
        # of volume so each output keeps its own response and recovery times.
        self.stroke_current = 1.0
        self.stroke_last = clock()
        self.stroke_loop = CurveLoop(clock())
        self.volume_loop = CurveLoop(clock())
        # VacuGlide speed factor (2026-12-04): curve only; 1 = whatever VacuGlide would run anyway.
        self.glide_enabled = False
        self.glide_current = 1.0
        self.glide_loop = CurveLoop(clock())
        # Motorbunny / wand positive-gain curves (increase pressure -> immediate rise, slow decay).
        self.mb_speed_enabled = False
        self.mb_speed_current = 1.0
        self.mb_speed_loop = CurveLoop(clock())
        self.mb_twirl_enabled = False
        self.mb_twirl_current = 1.0
        self.mb_twirl_loop = CurveLoop(clock())
        self._revision_plan = None
        self._revision_id = 0
        self._revision_time = -1e9
        try:
            if self.path.exists(): self.settings = self.validate(json.loads(self.path.read_text()))
        except (ValueError, OSError, TypeError):
            pass

    # Stroke loop state under its earlier names (window, tests, diagnostics).
    average = property(lambda self: self.stroke_loop.average)
    drive = property(lambda self: self.stroke_loop.drive)
    curve_target = property(lambda self: self.stroke_loop.target)
    decaying = property(lambda self: self.stroke_loop.decaying)

    @staticmethod
    def validate(data):
        result = dict(DEFAULTS)
        for key, lo, hi in NUMBERS:
            value = float(data.get(key, result[key]))
            if not math.isfinite(value) or not lo <= value <= hi:
                raise ValueError(f'{key} must be from {lo} to {hi}')
            result[key] = value
        if result['upper'] <= result['lower']: raise ValueError('B must be greater than A')
        if result['civ_high'] <= result['civ_low']: raise ValueError('Stroke CivHIGH must be greater than CivLOW')
        if result['vol_civ_high'] <= result['vol_civ_low']:
            raise ValueError('Volume CivHIGH must be greater than CivLOW')
        if result['glide_civ_high'] <= result['glide_civ_low']:
            raise ValueError('VacuGlide CivHIGH must be greater than CivLOW')
        if result['mb_speed_civ_high'] <= result['mb_speed_civ_low']:
            raise ValueError('Motorbunny Speed CivHIGH must be greater than CivLOW')
        if result['mb_twirl_civ_high'] <= result['mb_twirl_civ_low']:
            raise ValueError('Motorbunny Twirl CivHIGH must be greater than CivLOW')
        for key, name in (('stroke_mode', 'Stroke'), ('volume_mode', 'Volume')):
            result[key] = data.get(key, DEFAULTS[key])
            if result[key] not in MODES: raise ValueError(f'{name} mode must be ab or curve')
        for key in CURVE_KEYS:
            result[key] = validate_curve(json.loads(json.dumps(data.get(key, DEFAULTS[key]))))
        return result

    @property
    def active(self):
        """True while any output watches the Civet pressure sensor."""
        return (self.enabled or self.stroke_enabled or self.glide_enabled
                or self.mb_speed_enabled or self.mb_twirl_enabled)

    @property
    def curve_mode(self):
        return self.settings['stroke_mode'] == 'curve'

    @property
    def volume_curve_mode(self):
        return self.settings['volume_mode'] == 'curve'

    def configure(self, settings, enabled, stroke_enabled=None, glide_enabled=None,
                  mb_speed_enabled=None, mb_twirl_enabled=None):
        settings = self.validate(settings)
        with self.lock:
            stroke_enabled = self.stroke_enabled if stroke_enabled is None else bool(stroke_enabled)
            glide_enabled = self.glide_enabled if glide_enabled is None else bool(glide_enabled)
            mb_speed_enabled = self.mb_speed_enabled if mb_speed_enabled is None else bool(mb_speed_enabled)
            mb_twirl_enabled = self.mb_twirl_enabled if mb_twirl_enabled is None else bool(mb_twirl_enabled)
            enabled = bool(enabled)
            anything = enabled or stroke_enabled or glide_enabled or mb_speed_enabled or mb_twirl_enabled
            if anything and not self.sensor.snapshot()['fresh']:
                raise ValueError('Connect the Civet and wait for a fresh reading first')
            if self.fault and anything:
                raise ValueError('Switch pressure control off and Apply before enabling it again')
            if not self.active or not (enabled or stroke_enabled):
                self.reduced = False
            if not self.enabled or not enabled:
                self.current = 1.0
            self.stroke_advance()  # settle the old curve before its settings change
            now = self.clock()
            if settings['stroke_mode'] == 'curve' and stroke_enabled and not (self.curve_mode and self.stroke_enabled):
                self.stroke_loop.reset(now)
            if settings['volume_mode'] == 'curve' and enabled and not (self.volume_curve_mode and self.enabled):
                self.volume_loop.reset(now)
                self.volume_loop.value = self.current
            if glide_enabled and not self.glide_enabled:
                self.glide_loop.reset(now)
                self.glide_current = 1.0
            if not glide_enabled:
                self.glide_current = 1.0
            if mb_speed_enabled and not self.mb_speed_enabled:
                self.mb_speed_loop.reset(now, reference=0.0)
                self.mb_speed_loop.value = CurveLoop.curve_value(loop_settings(settings, 'mb_speed'), 0.0)
                self.mb_speed_current = self.mb_speed_loop.value
            if not mb_speed_enabled:
                self.mb_speed_current = 1.0
            if mb_twirl_enabled and not self.mb_twirl_enabled:
                self.mb_twirl_loop.reset(now, reference=0.0)
                self.mb_twirl_loop.value = CurveLoop.curve_value(loop_settings(settings, 'mb_twirl'), 0.0)
                self.mb_twirl_current = self.mb_twirl_loop.value
            if not mb_twirl_enabled:
                self.mb_twirl_current = 1.0
            self.settings = settings
            self.enabled = enabled
            self.stroke_enabled = stroke_enabled
            self.glide_enabled = glide_enabled
            self.mb_speed_enabled = mb_speed_enabled
            self.mb_twirl_enabled = mb_twirl_enabled
            if not anything: self.fault = ''
            self.last = now

    def _update(self):
        """Shared A/B hysteresis and stale-reading fault latch."""
        if not self.active: return
        state = self.sensor.snapshot()
        if not state['fresh']:
            self.fault = 'Civet disconnected or readings stale. Output is held at zero.'
        if self.fault: return
        pressure = state['pressure_kpa']
        if pressure >= self.settings['upper']: self.reduced = True
        elif pressure <= self.settings['lower']: self.reduced = False

    # --- Restim volume ------------------------------------------------------------
    def _volume_advance(self, now=None):
        """Curve mode: advance the volume loop to now and return its factor."""
        now = self.clock() if now is None else now
        pressure = self.sensor.snapshot()['pressure_kpa']
        return self.volume_loop.advance(now, pressure, loop_settings(self.settings, 'vol'))

    def target(self):
        with self.lock:
            self._update()
            if not self.enabled: return 1.0
            if self.fault:
                self.current = 0.0
                self.volume_loop.value = 0.0
                return 0.0
            if self.volume_curve_mode:
                return self._volume_advance()
            return 1-self.settings['reduction']/100 if self.reduced else 1.0

    def gain(self):
        with self.lock:
            target = self.target()
            now = self.clock()
            dt = min(.1, max(0, now-self.last))
            self.last = now
            if self.volume_curve_mode and self.enabled:
                # The loop already holds and ramps; its value is the gain.
                self.current = target
                return self.current
            tau = self.settings['response' if target < self.current else 'recovery']
            self.current = target + (self.current-target)*math.exp(-dt/tau)
            return self.current

    def pcm16(self, frames, rate=44100, channels=2):
        with self.lock:
            if not self.enabled: return frames
            target = self.target()
            if self.fault: raise RuntimeError(self.fault)
            samples = array('h', frames)
            current = self.current
            if self.volume_curve_mode:
                # Linear ramp across the block from the last gain: no clicks on a cut.
                count = max(1, len(samples)//channels)
                for frame, i in enumerate(range(0, len(samples), channels), 1):
                    gain = target if frame >= count else current + (target-current)*frame/count
                    for lane in range(channels): samples[i+lane] = int(samples[i+lane]*gain)
                self.current = target
                self.last = self.clock()
                return samples.tobytes()
            tau = self.settings['response' if target < self.current else 'recovery']
            decay = math.exp(-1/(rate*tau))
            for i in range(0, len(samples), channels):
                current = target + (current-target)*decay
                for lane in range(channels): samples[i+lane] = int(samples[i+lane]*current)
            self.current = current
            return samples.tobytes()

    def tcode(self, message):
        """Called at the final socket send; authored V0 and all output paths are covered."""
        with self.lock:
            if not self.enabled: return message
            gain = self.gain()
            def scale(match):
                digits = match.group(1)
                return 'V0' + str(int(int(digits)*gain)).zfill(len(digits))
            # Existing sender emits whitespace-separated tokens. Strip any interval
            # on V0: smoothing is already applied here, not deferred at the receiver.
            result = re.sub(r'\bV0(\d+)(?:I\d+)?(?=\s|$)', scale, message, flags=re.I)
            if self.fault and not re.search(r'\bV0\d', result, re.I): result += ' V00000'
            return result

    # --- Handy stroke -----------------------------------------------------------
    def stroke_target(self):
        """Width factor the Handy stroke is heading towards. A fault stops the Handy
        elsewhere; here it simply holds the curve where it is."""
        with self.lock:
            self._update()
            if self.curve_mode:
                if not self.stroke_enabled: return 1.0
                return self.stroke_current if self.fault else self.stroke_loop.target
            if not self.stroke_enabled or not self.reduced: return 1.0
            if self.fault: return self.stroke_current
            return 1-self.settings['stroke_reduction']/100

    def _stroke_tau(self, target):
        return self.settings['stroke_response' if target < self.stroke_current else 'stroke_recovery']

    def curve_value(self, drive):
        """Stroke factor the drawn curve gives for a 0..1 pressure drive."""
        return CurveLoop.curve_value(loop_settings(self.settings, 'stroke'), drive)

    def _plan_value(self, plan, at):
        return CurveLoop.plan_value(plan, at, self.settings['stroke_recovery'])

    def _curve_revise(self, now):
        plan, old = self.stroke_loop.plan, self._revision_plan
        if plan is None: return
        if old is not None:
            error = max(abs(self._plan_value(plan, now+d)-self._plan_value(old, now+d))
                        for d in (0, .5, 1, 2, 4, 8, 16, 32))
            if error < REVISION_STEP or now-self._revision_time < REVISION_SECONDS: return
        self._revision_plan, self._revision_time = plan, now
        self._revision_id += 1

    def stroke_advance(self, now=None):
        """Advance the stroke curve to now. Call once per control tick."""
        with self.lock:
            now = self.clock() if now is None else now
            if self.curve_mode:
                self._update()
                loop = self.stroke_loop
                loop.value, loop.last = self.stroke_current, self.stroke_last
                pressure = self.sensor.snapshot()['pressure_kpa']
                value = loop.advance(now, pressure, loop_settings(self.settings, 'stroke'),
                                     enabled=self.stroke_enabled, fault=bool(self.fault))
                self.stroke_current, self.stroke_last = value, now
                self._curve_revise(now)
                return value
            target = self.stroke_target()
            dt = max(0., now-self.stroke_last)
            self.stroke_last = now
            # No dt cap: the Handy plan is extrapolated from this curve, so a
            # late UI tick must land where the extrapolation already put it.
            self.stroke_current = target + (self.stroke_current-target)*math.exp(-dt/self._stroke_tau(target))
            if abs(self.stroke_current-target) < 5e-4: self.stroke_current = target
            return self.stroke_current

    def stroke_factor(self, delta=0.):
        """Predicted width factor delta seconds after the last advance, so a
        buffered Handy plan already contains the whole response/recovery ramp."""
        with self.lock:
            if self.curve_mode:
                plan = self.stroke_loop.plan
                if plan is None: return self.stroke_current
                return self._plan_value(plan, self.stroke_last+max(0., delta))
            target = self.stroke_target()
            current = self.stroke_current
            if current == target: return target
            value = target + (current-target)*math.exp(-max(0., delta)/self._stroke_tau(target))
            return target if abs(value-target) < 5e-4 else value

    def stroke_revision(self):
        """Changes only when the stroke curve's destination or speed changes, so
        a buffered Handy stream is replaced once per A/B crossing, not per tick."""
        with self.lock:
            if self.curve_mode:
                # Bumped only when the plan already sent would be >= 2% wrong,
                # at most twice a second; a recovery ramp is in the plan itself.
                return 'curve', self._revision_id
            # Not keyed on the moving value or the enabled flag: reaching the end
            # of a ramp, or finishing an eased disable, must not flush again.
            return self.stroke_target(), self.settings['stroke_response'], self.settings['stroke_recovery']

    # --- VacuGlide speed --------------------------------------------------------------
    def glide_factor(self, now=None):
        """Advance the VacuGlide curve to now; the factor its speed is multiplied by.
        A Civet fault rests VacuGlide (0) until pressure control is switched off."""
        with self.lock:
            self._update()
            if not self.glide_enabled:
                self.glide_current = 1.0
                return 1.0
            now = self.clock() if now is None else now
            if self.fault:
                self.glide_current = self.glide_loop.value = 0.0
                self.glide_loop.last = now
                return 0.0
            pressure = self.sensor.snapshot()['pressure_kpa']
            self.glide_current = self.glide_loop.advance(now, pressure, loop_settings(self.settings, 'glide'))
            return self.glide_current

    def mb_speed_factor(self, now=None):
        """Advance Motorbunny Speed positive-gain curve; 1.0 leaves output unscaled when off."""
        with self.lock:
            self._update()
            if not self.mb_speed_enabled:
                self.mb_speed_current = 1.0
                return 1.0
            now = self.clock() if now is None else now
            if self.fault:
                self.mb_speed_current = self.mb_speed_loop.value = 0.0
                self.mb_speed_loop.last = now
                return 0.0
            pressure = self.sensor.snapshot()['pressure_kpa']
            self.mb_speed_current = self.mb_speed_loop.advance(
                now, pressure, loop_settings(self.settings, 'mb_speed'), positive=True)
            return self.mb_speed_current

    def mb_twirl_factor(self, now=None):
        """Advance Motorbunny Twirl positive-gain curve; 1.0 leaves output unscaled when off."""
        with self.lock:
            self._update()
            if not self.mb_twirl_enabled:
                self.mb_twirl_current = 1.0
                return 1.0
            now = self.clock() if now is None else now
            if self.fault:
                self.mb_twirl_current = self.mb_twirl_loop.value = 0.0
                self.mb_twirl_loop.last = now
                return 0.0
            pressure = self.sensor.snapshot()['pressure_kpa']
            self.mb_twirl_current = self.mb_twirl_loop.advance(
                now, pressure, loop_settings(self.settings, 'mb_twirl'), positive=True)
            return self.mb_twirl_current

    def snapshot(self):
        with self.lock:
            stroke = self.stroke_loop.snapshot(self.settings['stroke_hold'])
            volume = self.volume_loop.snapshot(self.settings['vol_hold'])
            glide = self.glide_loop.snapshot(self.settings['glide_hold'])
            mb_speed = self.mb_speed_loop.snapshot(self.settings['mb_speed_hold'])
            mb_twirl = self.mb_twirl_loop.snapshot(self.settings['mb_twirl_hold'])
            return dict(enabled=self.enabled, stroke_enabled=self.stroke_enabled, reduced=self.reduced,
                        fault=self.fault, volume_factor=self.current, stroke_factor=self.stroke_current,
                        settings=dict(self.settings), sensor=self.sensor.snapshot(),
                        average_kpa=stroke['average_kpa'], drive=stroke['drive'],
                        curve_target=stroke['curve_target'], decaying=stroke['decaying'],
                        hold_left=stroke['hold_left'], stroke_loop=stroke, volume_loop=volume,
                        glide_enabled=self.glide_enabled, glide_factor=self.glide_current, glide_loop=glide,
                        mb_speed_enabled=self.mb_speed_enabled, mb_speed_factor=self.mb_speed_current, mb_speed_loop=mb_speed,
                        mb_twirl_enabled=self.mb_twirl_enabled, mb_twirl_factor=self.mb_twirl_current, mb_twirl_loop=mb_twirl)

    def set_curve(self, key, curve):
        """Live curve edit from the editor ('stroke_curve', 'vol_curve' or 'glide_curve'); saved."""
        if key not in CURVE_KEYS: raise ValueError(key)
        curve = validate_curve(json.loads(json.dumps(curve)))
        with self.lock:
            self.stroke_advance()
            self.settings = dict(self.settings, **{key: curve})
        self.save()

    def set_stroke_curve(self, curve):
        self.set_curve('stroke_curve', curve)

    def save(self):
        with self.lock:
            data = json.dumps(self.settings, indent=2)
        self.path.write_text(data, encoding='utf-8')

    def show(self, parent, stop_output):
        if self.window is not None and self.window.winfo_exists():
            self.window.lift()
            return
        from .pressure_window import show
        show(self, parent, stop_output)

    def close(self):
        self.sensor.disconnect()
        if self.sensor.thread: self.sensor.thread.join(timeout=3)
