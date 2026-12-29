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

from .pressure_control import CurveLoop, DEFAULTS, PressureControl, _is_positive_curve, loop_settings

MOTION_MODE_PRESETS = {
    'thrust_reward': {
        'label': 'Green Light — Thrust Reward (80% → 100%)',
        'vol_curve': {'points': [[0, 80], [50, 90], [100, 100]], 'interpolation': 'smooth'},
        'narration_cue': (
            "GREEN LIGHT — THRUST REWARD (80% baseline, surging to 100% as he matches the L0 rhythm). "
            "Egg him on to stay locked onto the beat and earn the full surge."
        ),
    },
    'punish_motion': {
        'label': 'Red Light — Hold Still (80% → 60%)',
        'vol_curve': {'points': [[0, 80], [12, 80], [20, 60], [100, 60]], 'interpolation': 'smooth'},
        'narration_cue': (
            "RED LIGHT — HOLD STILL (80% with a heartbeat-forgiving shelf, dropping sharply to 60% on any real fidget). "
            "Warn him coolly that any voluntary movement is counterproductive."
        ),
    },
    'neutral': {
        'label': 'Amber — Flat (80% → 80%)',
        'vol_curve': {'points': [[0, 80], [100, 80]], 'interpolation': 'linear'},
        'narration_cue': (
            "AMBER — STEADY BASELINE (80% flat regardless of movement — let him breathe and settle)."
        ),
    },
}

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
        self.drive_mode = 'movement'  # 'movement' or 'inclination'

    @property
    def thread(self):
        return getattr(self.pawprints.sensor, 'thread', None)

    def zero_inclination(self):
        if hasattr(self.pawprints, 'zero_inclination'):
            return self.pawprints.zero_inclination()
        return False

    def set_up_sign(self, sign):
        if hasattr(self.pawprints, 'set_up_sign'):
            self.pawprints.set_up_sign(sign)

    def calibrate_up_direction(self):
        if hasattr(self.pawprints, 'calibrate_up_direction'):
            return self.pawprints.calibrate_up_direction()
        return False

    def snapshot(self):
        snap = self.pawprints.snapshot()
        fresh = bool(snap.get('fresh'))
        motion = snap.get('motion') or {}
        sensor = snap.get('sensor') or {}
        if self.drive_mode == 'inclination':
            val = motion.get('inclination_delta_deg') if fresh else None
        else:
            val = motion.get('score') if fresh else None
        return {'fresh': fresh, 'pressure_kpa': val, 'state': motion.get('state') if fresh else None,
                'status': sensor.get('status'), 'battery': sensor.get('battery'),
                'inclination_deg': motion.get('inclination_deg') if fresh else None,
                'inclination_delta_deg': motion.get('inclination_delta_deg') if fresh else None,
                'drive_mode': self.drive_mode}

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
        self.motion_mode = str(self.settings.get('motion_mode') or 'neutral')
        self.conductor = None
        self._sync_drive_mode()

    def set_motion_mode(self, mode):
        """Apply one of the 3 semantic Movement modes: 'reward_motion', 'punish_motion', or 'neutral'."""
        key = str(mode or '').strip().lower()
        aliases = {
            'green': 'thrust_reward', 'green_light': 'thrust_reward', 'thrust': 'thrust_reward',
            'thrust_reward': 'thrust_reward', 'reward': 'thrust_reward', 'reward_motion': 'thrust_reward', 'surge': 'thrust_reward',
            'red': 'punish_motion', 'red_light': 'punish_motion', 'punish': 'punish_motion',
            'still': 'punish_motion', 'hold_still': 'punish_motion', 'freeze': 'punish_motion',
            'amber': 'neutral', 'yellow': 'neutral', 'flat': 'neutral', 'normal': 'neutral', 'off': 'neutral',
        }
        key = aliases.get(key, key)
        preset = MOTION_MODE_PRESETS.get(key)
        if not preset:
            raise ValueError(f"Unknown motion mode: {mode!r} (expected thrust_reward, punish_motion, or neutral)")
        with self.lock:
            self.settings['drive_mode'] = 'movement'
            self.settings['vol_min'] = 0.0
            self.settings['vol_curve'] = {
                'points': [list(pt) for pt in preset['vol_curve']['points']],
                'interpolation': preset['vol_curve']['interpolation'],
            }
            self.settings['motion_mode'] = key
            self.settings = self.validate(self.settings)
            self.motion_mode = key
            self._sync_drive_mode()
            now = self.clock()
            if self.enabled:
                pos_pri = _is_positive_curve(self.settings['vol_curve'])
                self.volume_loop.reset(now, reference=0.0 if pos_pri else 1.0)
                self.volume_loop.value = CurveLoop.curve_value(loop_settings(self.settings, 'vol'), 0.0)
                self.current = self.volume_loop.value
            self.save()
        return {
            'motion_mode': key,
            'label': preset['label'],
            'narration_cue': preset['narration_cue'],
        }

    def snapshot(self):
        snap = super().snapshot()
        snap['drive_mode'] = str(self.settings.get('drive_mode') or 'movement')
        snap['motion_mode'] = str(getattr(self, 'motion_mode', 'neutral'))
        snap['motion_mode_cue'] = (MOTION_MODE_PRESETS.get(snap['motion_mode']) or {}).get('narration_cue', '')
        return snap

    def _sync_drive_mode(self):
        mode = str(self.settings.get('drive_mode') or 'movement').strip().lower()
        if mode not in ('movement', 'inclination'):
            mode = 'movement'
        self.settings['drive_mode'] = mode
        if hasattr(self.sensor, 'drive_mode'):
            self.sensor.drive_mode = mode
        if hasattr(self.sensor, 'set_up_sign'):
            self.sensor.set_up_sign(-1.0 if bool(self.settings.get('invert_up', False)) else 1.0)

    @staticmethod
    def validate(data):
        merged = dict(MOTION_DEFAULTS)
        merged.update(data or {})
        merged['stroke_mode'] = merged['volume_mode'] = 'curve'
        mode = str(merged.get('drive_mode') or 'movement').strip().lower()
        inv = bool(merged.get('invert_up', False))
        z1 = float(merged.get('inc_zone_neutral', 20.0))
        z2 = float(merged.get('inc_zone_deescalate', 40.0))
        z3 = float(merged.get('inc_zone_denial', 60.0))
        if not (-90.0 <= z1 < z2 < z3 <= 180.0):
            z1, z2, z3 = 20.0, 40.0, 60.0
        out = PressureControl.validate(merged)
        out['drive_mode'] = mode if mode in ('movement', 'inclination') else 'movement'
        out['invert_up'] = inv
        out['inc_zone_neutral'] = z1
        out['inc_zone_deescalate'] = z2
        out['inc_zone_denial'] = z3
        return out

    def _auto_mode_tick(self, now, pressure):
        """In Inclination mode, switch biofeedback presets by user-settable degree zones;
        in Movement mode, fall back to PressureControl's 20 s trend state machine."""
        if str(self.settings.get('drive_mode') or 'movement') != 'inclination':
            return super()._auto_mode_tick(now, pressure)
        if not self.auto_civet_mode or not (self.enabled or self.prostate_vol_enabled):
            return
        z1 = float(self.settings.get('inc_zone_neutral', 20.0))
        z2 = float(self.settings.get('inc_zone_deescalate', 40.0))
        z3 = float(self.settings.get('inc_zone_denial', 60.0))
        val = (pressure if self.settings['vol_average'] <= 0 or self.volume_loop.average is None
               else self.volume_loop.average)
        if not self.auto_civet_denial_arc:
            target = 'escalate'
        elif val < z1:
            target = 'escalate'
        elif val < z2:
            target = 'neutral'
        elif val < z3:
            target = 'deescalate'
        else:
            target = 'denial'
        cur = self.civet_mode
        dwell = now - self._last_mode_switch_at
        if target != cur and dwell >= 1.5:
            # Map active zone bounds to vol_civ_low..vol_civ_high so the curve spans the zone cleanly
            span_map = {
                'escalate': (max(0.0, z1 - 20.0), z1),
                'neutral': (z1, z2),
                'deescalate': (z2, z3),
                'denial': (z3, z3 + max(10.0, z3 - z2)),
            }
            lo, hi = span_map[target]
            self.set_volume_preset(target, reanchor=False)
            self.settings['vol_civ_low'] = lo
            self.settings['vol_civ_high'] = hi
            self._last_mode_switch_at = now
            self._last_auto_transition = {
                'from': cur, 'to': target, 'reason': f'inclination zone ({val:.1f}°)',
                'at': now, 'civ_low': lo,
            }
        self.trend_20s = f'{val:+.1f}°'

    def configure(self, settings, enabled, stroke_enabled=None, glide_enabled=None):
        try:
            res = super().configure(settings, enabled, stroke_enabled, glide_enabled)
            self._sync_drive_mode()
            return res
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
        """Stale-reading fault latch + Auto Biofeedback tick (curves only)."""
        if not self.active:
            return
        snap = self.sensor.snapshot()
        if not snap['fresh']:
            self.fault = STALE_FAULT
            return
        if not self.fault and snap.get('pressure_kpa') is not None:
            self._auto_mode_tick(self.clock(), float(snap['pressure_kpa']))
        if self.conductor is not None:
            self.conductor.tick(self.clock())

    def target(self):
        base = super().target()
        if (
            self.enabled
            and not self.fault
            and str(self.settings.get('drive_mode') or 'movement') == 'movement'
            and self.motion_mode == 'thrust_reward'
            and self.conductor is not None
        ):
            # Synchronize Thrust Reward's 85%->100% surge to L0 rhythm sync!
            sync_factor = self.conductor.thrust_reward_volume_factor()
            if sync_factor < 1.0:
                return min(base, sync_factor)
        return base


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
