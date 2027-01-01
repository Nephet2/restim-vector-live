"""Independent Civet attenuation for Signal Lab and Vector output layers.

Restim volume and the Handy stroke each have two modes:
- "ab": the shared A/B hysteresis (reduce at B, restore at A) with response and
  recovery time constants;
- "curve": a drawn response curve maps averaged pressure between CivLOW and
  CivHIGH to the output factor: instant on rising pressure, then a hold and a
  recovery ramp once pressure decays past a small dead band (pressure_loop.py).
  Optional baseline tracking lets CivLOW follow a slow pressure average."""
from array import array
from collections import deque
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
                prostate_vol_curve=dict(points=[[0, 75], [50, 92], [100, 98]], interpolation='smooth'),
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
CURVE_KEYS = ('stroke_curve', 'vol_curve', 'prostate_vol_curve', 'glide_curve', 'mb_speed_curve', 'mb_twirl_curve')
MODES = ('ab', 'curve')
CIVET_VOLUME_PRESETS = {
    'escalate': {
        'label': 'Escalate',
        'vol_min': 0.0,
        'vol_curve': {'points': [[0, 90], [100, 100]], 'interpolation': 'smooth'},
        'prostate_vol_curve': {'points': [[0, 90], [100, 100]], 'interpolation': 'smooth'},
        'narration_cue': 'Civet is in Escalate mode: clenching rewards him by raising both primary and prostate intensity together (90% to 100%).',
    },
    'neutral': {
        'label': 'Neutral',
        'vol_min': 0.0,
        'vol_curve': {'points': [[0, 90], [100, 90]], 'interpolation': 'linear'},
        'prostate_vol_curve': {'points': [[0, 90], [100, 90]], 'interpolation': 'linear'},
        'narration_cue': 'Civet is in Neutral mode: steady 90% baseline on both channels while Civet observes quietly.',
    },
    'deescalate': {
        'label': 'De-escalate',
        'vol_min': 0.0,
        'vol_curve': {'points': [[0, 90], [100, 80]], 'interpolation': 'smooth'},
        'prostate_vol_curve': {'points': [[0, 90], [100, 80]], 'interpolation': 'smooth'},
        'narration_cue': 'Civet is in De-escalate mode: clenching gently eases both primary and prostate down (90% to 80%) to calm and ground him.',
    },
    'denial': {
        'label': 'Denial',
        'vol_min': 0.0,
        'vol_curve': {'points': [[0, 80], [100, 40]], 'interpolation': 'smooth'},
        'prostate_vol_curve': {'points': [[0, 80], [50, 92], [100, 98]], 'interpolation': 'smooth'},
        'narration_cue': 'Civet is in Denial mode: clenching pulls primary away (80% down to 40%) while driving prostate up (80% to 98%), triggering teasing, ineffectual clenches without any jump from De-escalate.',
    },
}
REVISION_STEP = .02     # replan the Handy only when the plan is off by >= 2% of stroke
REVISION_SECONDS = .5   # and at most twice a second


def loop_settings(settings, which):
    """The CurveLoop view of the stroke ('stroke'), volume ('vol'), prostate volume ('prostate_vol') or VacuGlide ('glide') settings."""
    if which == 'stroke':
        keys = dict(civ_low='civ_low', civ_high='civ_high', average='stroke_average', hold='stroke_hold',
                    deadband='stroke_deadband', min='stroke_min', curve='stroke_curve',
                    recovery='stroke_recovery', track='stroke_track')
    elif which == 'prostate_vol':
        return dict(
            civ_low=settings['vol_civ_low'],
            civ_high=settings['vol_civ_high'],
            average=settings['vol_average'],
            hold=settings['vol_hold'],
            deadband=settings['vol_deadband'],
            min=0.0,
            curve=settings['prostate_vol_curve'],
            recovery=settings['vol_recovery'],
            track=settings['vol_track'],
        )
    else:
        keys = {name: f'{which}_{name}' for name in
                ('civ_low', 'civ_high', 'average', 'hold', 'deadband', 'min', 'curve', 'recovery', 'track')}
    return {name: settings[key] for name, key in keys.items()}


def _is_positive_curve(curve):
    pts = (curve or {}).get('points') or []
    return len(pts) >= 2 and float(pts[-1][1]) > float(pts[0][1])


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
        # Independent Prostate Restim volume curve (shares CivLOW–CivHIGH with Primary).
        self.prostate_vol_enabled = False
        self.prostate_vol_current = 1.0
        self.prostate_vol_loop = CurveLoop(clock())
        self.civet_mode = 'custom'
        # Adaptive Civet Auto-Mode (20 s pressure trend state machine).
        self.auto_civet_mode = False
        self.auto_civet_denial_arc = True
        self.last_tab = 0
        self._trend_samples = deque()  # (monotonic_t, pressure_kpa)
        self._last_mode_switch_at = -1e9
        self._last_auto_transition = None  # dict(from, to, reason, at)
        self.trend_20s = 'stable'
        self.avg_20s = None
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
            if self.path.exists():
                raw = json.loads(self.path.read_text())
                self.settings = self.validate(raw)
                if 'auto_civet_mode' in raw:
                    self.auto_civet_mode = bool(raw['auto_civet_mode'])
                if 'auto_civet_denial_arc' in raw:
                    self.auto_civet_denial_arc = bool(raw['auto_civet_denial_arc'])
                if 'last_tab' in raw:
                    self.last_tab = int(raw['last_tab'])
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
        return (self.enabled or self.prostate_vol_enabled or self.stroke_enabled
                or self.glide_enabled or self.mb_speed_enabled or self.mb_twirl_enabled)

    @property
    def curve_mode(self):
        return self.settings['stroke_mode'] == 'curve'

    @property
    def volume_curve_mode(self):
        return self.settings['volume_mode'] == 'curve'

    def configure(self, settings, enabled, stroke_enabled=None, glide_enabled=None,
                  mb_speed_enabled=None, mb_twirl_enabled=None, prostate_vol_enabled=None):
        settings = self.validate(settings)
        with self.lock:
            stroke_enabled = self.stroke_enabled if stroke_enabled is None else bool(stroke_enabled)
            glide_enabled = self.glide_enabled if glide_enabled is None else bool(glide_enabled)
            mb_speed_enabled = self.mb_speed_enabled if mb_speed_enabled is None else bool(mb_speed_enabled)
            mb_twirl_enabled = self.mb_twirl_enabled if mb_twirl_enabled is None else bool(mb_twirl_enabled)
            prostate_vol_enabled = self.prostate_vol_enabled if prostate_vol_enabled is None else bool(prostate_vol_enabled)
            enabled = bool(enabled)
            anything = (enabled or prostate_vol_enabled or stroke_enabled
                        or glide_enabled or mb_speed_enabled or mb_twirl_enabled)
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
            if prostate_vol_enabled and not self.prostate_vol_enabled:
                pos = _is_positive_curve(settings['prostate_vol_curve'])
                self.prostate_vol_loop.reset(now, reference=0.0 if pos else 1.0)
                self.prostate_vol_loop.value = CurveLoop.curve_value(loop_settings(settings, 'prostate_vol'), 0.0)
                self.prostate_vol_current = self.prostate_vol_loop.value
            if not prostate_vol_enabled:
                self.prostate_vol_current = 1.0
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
            self.prostate_vol_enabled = prostate_vol_enabled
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
        if pressure is not None:
            self._auto_mode_tick(self.clock(), float(pressure))

    def _auto_mode_tick(self, now, pressure):
        """20-second rolling trend detector & Adaptive Civet Auto-Mode state machine."""
        self._trend_samples.append((now, pressure))
        cutoff = now - 20.0
        while self._trend_samples and self._trend_samples[0][0] < cutoff:
            self._trend_samples.popleft()
        if not self._trend_samples:
            return
        self.avg_20s = sum(p for _, p in self._trend_samples) / len(self._trend_samples)
        span = self._trend_samples[-1][0] - self._trend_samples[0][0]
        if span >= 8.0:
            mid = now - (span / 2.0)
            older = [p for t, p in self._trend_samples if t < mid]
            newer = [p for t, p in self._trend_samples if t >= mid]
            if older and newer:
                diff = (sum(newer) / len(newer)) - (sum(older) / len(older))
                if diff >= 0.10:
                    self.trend_20s = 'increasing'
                elif diff <= -0.10:
                    self.trend_20s = 'decreasing'
                else:
                    self.trend_20s = 'stable'
        if not self.auto_civet_mode or not (self.enabled or self.prostate_vol_enabled):
            return
        cur = self.civet_mode if self.civet_mode in CIVET_VOLUME_PRESETS else 'neutral'
        dwell = now - self._last_mode_switch_at

        # Non-denial narrative arc: stay in Escalate
        if not self.auto_civet_denial_arc:
            if cur != 'escalate' and dwell >= 5.0:
                self._apply_auto_switch('escalate', 'non-denial arc', now, pressure)
            return

        # Fast-path: averaged value reaching CivHIGH/Peak High in Escalate/Neutral/De-escalate -> Denial
        avg_now = (pressure if self.settings['vol_average'] <= 0 or self.volume_loop.average is None
                   else self.volume_loop.average)
        if cur in ('escalate', 'neutral', 'deescalate') and avg_now >= self.settings['vol_civ_high'] and dwell >= 5.0:
            self._apply_auto_switch('denial', 'reached Peak High', now, avg_now)
            return

        # Trend-based transitions (20 s dwell guard to prevent chatter)
        if span < 12.0 or dwell < 20.0:
            return
        nxt = None
        reason = ''
        if self.trend_20s == 'increasing':
            if cur == 'escalate':
                nxt, reason = 'neutral', '20s average increasing'
            elif cur == 'neutral':
                nxt, reason = 'deescalate', '20s average increasing in denial arc'
            elif cur == 'deescalate':
                nxt, reason = 'denial', '20s average still increasing in de-escalate'
        elif self.trend_20s == 'stable':
            if cur == 'escalate':
                nxt, reason = 'neutral', '20s average stabilized'
        elif self.trend_20s == 'decreasing':
            if cur in ('denial', 'deescalate'):
                nxt, reason = 'neutral', '20s average decreasing'
            elif cur == 'neutral':
                nxt, reason = 'escalate', '20s average decreasing'
        if nxt and nxt != cur:
            self._apply_auto_switch(nxt, reason, now, avg_now)

    def _apply_auto_switch(self, target_mode, reason, now, anchor_kpa):
        prev = self.civet_mode
        self.set_volume_preset(target_mode, reanchor_kpa=anchor_kpa)
        self._last_mode_switch_at = now
        self._last_auto_transition = {
            'from': prev,
            'to': target_mode,
            'reason': reason,
            'at': now,
            'civ_low': round(self.settings['vol_civ_low'], 2),
        }

    # --- Restim volume ------------------------------------------------------------
    def _volume_advance(self, now=None):
        """Curve mode: advance the volume loop to now and return its factor."""
        now = self.clock() if now is None else now
        pressure = self.sensor.snapshot()['pressure_kpa']
        pos = _is_positive_curve(self.settings['vol_curve'])
        return self.volume_loop.advance(now, pressure, loop_settings(self.settings, 'vol'), positive=pos)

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

    def prostate_factor(self, now=None):
        """Advance the independent Prostate volume curve (shared CivLOW–CivHIGH)."""
        with self.lock:
            self._update()
            if not self.prostate_vol_enabled:
                self.prostate_vol_current = 1.0
                return 1.0
            now = self.clock() if now is None else now
            if self.fault:
                self.prostate_vol_current = self.prostate_vol_loop.value = 0.0
                self.prostate_vol_loop.last = now
                return 0.0
            pressure = self.sensor.snapshot()['pressure_kpa']
            pos = _is_positive_curve(self.settings['prostate_vol_curve'])
            self.prostate_vol_current = self.prostate_vol_loop.advance(
                now, pressure, loop_settings(self.settings, 'prostate_vol'), positive=pos)
            return self.prostate_vol_current

    def prostate_tcode(self, message):
        """Scale V0 on the Prostate socket using the independent Prostate volume curve."""
        with self.lock:
            if not self.prostate_vol_enabled: return message
            gain = self.prostate_factor()
            def scale(match):
                digits = match.group(1)
                cap = int('9' * len(digits))
                return 'V0' + str(min(cap, max(0, int(int(digits)*gain)))).zfill(len(digits))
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
            prostate_vol = self.prostate_vol_loop.snapshot(self.settings['vol_hold'])
            glide = self.glide_loop.snapshot(self.settings['glide_hold'])
            mb_speed = self.mb_speed_loop.snapshot(self.settings['mb_speed_hold'])
            mb_twirl = self.mb_twirl_loop.snapshot(self.settings['mb_twirl_hold'])
            return dict(enabled=self.enabled, stroke_enabled=self.stroke_enabled, reduced=self.reduced,
                        fault=self.fault, volume_factor=self.current, stroke_factor=self.stroke_current,
                        prostate_vol_enabled=self.prostate_vol_enabled,
                        prostate_vol_factor=self.prostate_vol_current,
                        prostate_vol_loop=prostate_vol,
                        civet_mode=self.civet_mode,
                        civet_mode_cue=(CIVET_VOLUME_PRESETS.get(self.civet_mode) or {}).get('narration_cue', ''),
                        auto_civet_mode=self.auto_civet_mode,
                        auto_civet_denial_arc=self.auto_civet_denial_arc,
                        trend_20s=self.trend_20s,
                        avg_20s=round(self.avg_20s, 3) if self.avg_20s is not None else None,
                        last_auto_transition=dict(self._last_auto_transition) if self._last_auto_transition else None,
                        settings=dict(self.settings), sensor=self.sensor.snapshot(),
                        average_kpa=stroke['average_kpa'], drive=stroke['drive'],
                        curve_target=stroke['curve_target'], decaying=stroke['decaying'],
                        hold_left=stroke['hold_left'], stroke_loop=stroke, volume_loop=volume,
                        glide_enabled=self.glide_enabled, glide_factor=self.glide_current, glide_loop=glide,
                        mb_speed_enabled=self.mb_speed_enabled, mb_speed_factor=self.mb_speed_current, mb_speed_loop=mb_speed,
                        mb_twirl_enabled=self.mb_twirl_enabled, mb_twirl_factor=self.mb_twirl_current, mb_twirl_loop=mb_twirl)

    def set_auto_mode(self, *, enabled=None, denial_arc=None):
        with self.lock:
            if enabled is not None:
                self.auto_civet_mode = bool(enabled)
            if denial_arc is not None:
                self.auto_civet_denial_arc = bool(denial_arc)
            res = {'auto_civet_mode': self.auto_civet_mode, 'auto_civet_denial_arc': self.auto_civet_denial_arc}
        try:
            self.save()
        except OSError:
            pass
        return res

    def set_volume_preset(self, mode, *, reanchor=True, reanchor_kpa=None):
        """Apply a named Civet biofeedback curve preset ('escalate', 'neutral', 'deescalate', 'denial').
        When reanchor=True and a live reading is available, resets CivLOW to the current averaged
        pressure (preserving the existing CivHIGH delta) so the new curve starts cleanly at 0% drive."""
        key = str(mode or '').strip().lower().replace('-', '').replace(' ', '').replace('_', '')
        aliases = {'escalate': 'escalate', 'neutral': 'neutral', 'flat': 'neutral',
                   'deescalate': 'deescalate', 'calm': 'deescalate', 'denial': 'denial', 'tease': 'denial'}
        canonical = aliases.get(key)
        if canonical not in CIVET_VOLUME_PRESETS:
            raise ValueError(f'Unknown Civet mode: {mode!r} (expected escalate, neutral, deescalate, or denial)')
        spec = CIVET_VOLUME_PRESETS[canonical]
        with self.lock:
            new_settings = dict(self.settings)
            new_settings['volume_mode'] = 'curve'
            new_settings['vol_min'] = float(spec['vol_min'])
            new_settings['vol_curve'] = validate_curve(json.loads(json.dumps(spec['vol_curve'])))
            new_settings['prostate_vol_curve'] = validate_curve(json.loads(json.dumps(spec['prostate_vol_curve'])))
            if reanchor:
                anchor = reanchor_kpa
                if anchor is None:
                    if self.volume_loop.average is not None:
                        anchor = self.volume_loop.average
                    else:
                        snap = self.sensor.snapshot()
                        if snap.get('fresh') and snap.get('pressure_kpa') is not None:
                            anchor = float(snap['pressure_kpa'])
                if anchor is not None and math.isfinite(float(anchor)):
                    delta = max(0.05, round(new_settings['vol_civ_high'] - new_settings['vol_civ_low'], 4))
                    lo_val = round(float(anchor), 3)
                    new_settings['vol_civ_low'] = lo_val
                    new_settings['vol_civ_high'] = round(lo_val + delta, 4)
            self.settings = self.validate(new_settings)
            self.civet_mode = canonical
            now = self.clock()
            self._last_mode_switch_at = now
            if self.enabled:
                pos_pri = _is_positive_curve(self.settings['vol_curve'])
                self.volume_loop.reset(now, reference=0.0 if pos_pri else 1.0)
                self.volume_loop.value = CurveLoop.curve_value(loop_settings(self.settings, 'vol'), 0.0)
                self.current = self.volume_loop.value
            if self.prostate_vol_enabled:
                pos_pro = _is_positive_curve(self.settings['prostate_vol_curve'])
                self.prostate_vol_loop.reset(now, reference=0.0 if pos_pro else 1.0)
                self.prostate_vol_loop.value = CurveLoop.curve_value(loop_settings(self.settings, 'prostate_vol'), 0.0)
                self.prostate_vol_current = self.prostate_vol_loop.value
        self.save()
        return canonical

    def set_curve(self, key, curve):
        """Live curve edit from the editor ('stroke_curve', 'vol_curve' or 'glide_curve'); saved."""
        if key not in CURVE_KEYS: raise ValueError(key)
        curve = validate_curve(json.loads(json.dumps(curve)))
        with self.lock:
            self.stroke_advance()
            self.settings = dict(self.settings, **{key: curve})
            if key in ('vol_curve', 'prostate_vol_curve'):
                self.civet_mode = 'custom'
        self.save()

    def set_stroke_curve(self, curve):
        self.set_curve('stroke_curve', curve)

    def save(self):
        with self.lock:
            payload = dict(self.settings, auto_civet_mode=self.auto_civet_mode,
                           auto_civet_denial_arc=self.auto_civet_denial_arc,
                           last_tab=int(getattr(self, 'last_tab', 0)))
            data = json.dumps(payload, indent=2)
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
