"""Pawprints movement response curves and their combination with the Civet (offline; no devices).

Decisions (user, 2026-12-04): a stale Pawprints with a curve on behaves like a stale Civet (volume held at
zero, Handy stopped, VacuGlide rested, until switched off and re-enabled); Civet and Pawprints factors on the
same output multiply."""
import re
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from vector1a.motion_control import MotionControl, CombinedControl, PawprintsDrive, MOTION_DEFAULTS
from vector1a.pressure_control import PressureControl
from tests.test_pressure_stroke import FakeCivet

LINEAR = dict(points=[[0, 100], [100, 0]], interpolation='linear')


class FakePaw:
    """Stands in for PawprintsControl: snapshot() as Vector's /v1/state 'pawprints'."""
    def __init__(self):
        self.fresh, self.score, self.state, self.connects = True, 0.0, 'still', 0
        self.sensor = self

    def snapshot(self):
        motion = {'state': self.state, 'score': self.score, 'state_seconds': 5.0, 'still_seconds': 0.0}
        return {'fresh': self.fresh, 'motion': motion if self.fresh else None,
                'sensor': {'status': 'Connected' if self.fresh else 'Stale', 'battery': 70}}

    thread = None

    def connect(self): self.connects += 1
    def disconnect(self): self.fresh = False


class Clock:
    def __init__(self): self.t = 100.0
    def __call__(self): return self.t


def curve_settings(**changes):
    base = dict(MOTION_DEFAULTS, vol_civ_low=10, vol_civ_high=60, vol_average=0, vol_hold=5, vol_recovery=2,
                vol_deadband=3, vol_min=0, vol_curve=LINEAR,
                glide_civ_low=10, glide_civ_high=60, glide_average=0, glide_min=0, glide_curve=LINEAR,
                civ_low=10, civ_high=60, stroke_average=0, stroke_min=0, stroke_curve=LINEAR)
    base.update(changes)
    return base


class DriveTests(unittest.TestCase):
    def test_score_becomes_the_drive(self):
        paw = FakePaw()
        paw.score = 42.0
        snap = PawprintsDrive(paw).snapshot()
        self.assertTrue(snap['fresh'])
        self.assertEqual(snap['pressure_kpa'], 42.0)

    def test_stale_or_no_score(self):
        paw = FakePaw()
        paw.fresh = False
        snap = PawprintsDrive(paw).snapshot()
        self.assertFalse(snap['fresh'])
        self.assertIsNone(snap['pressure_kpa'])

    def test_connect_forwards(self):
        paw = FakePaw()
        PawprintsDrive(paw).connect()
        self.assertEqual(paw.connects, 1)


class MotionControlTests(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.clock = Clock()
        self.paw = FakePaw()
        self.mc = MotionControl(PawprintsDrive(self.paw), clock=self.clock,
                                path=Path(self.tmp.name) / 'pawprints-curves.json')

    def test_defaults_are_curves_in_score_units(self):
        s = self.mc.settings
        self.assertEqual((s['volume_mode'], s['stroke_mode']), ('curve', 'curve'))
        self.assertEqual((s['vol_civ_low'], s['vol_civ_high']), (2.0, 10.0))   # his scale (2026-12-04)
        self.assertEqual(s['vol_track'], 0.0)
        self.assertFalse(self.mc.active)

    def test_modes_are_always_curve(self):
        self.mc.configure(dict(curve_settings(), volume_mode='ab', stroke_mode='ab'), True)
        self.assertEqual(self.mc.settings['volume_mode'], 'curve')

    def test_saves_and_loads_its_own_file(self):
        self.mc.configure(curve_settings(vol_min=25), False)
        self.mc.save()
        again = MotionControl(PawprintsDrive(self.paw), clock=self.clock,
                              path=Path(self.tmp.name) / 'pawprints-curves.json')
        self.assertEqual(again.settings['vol_min'], 25.0)

    def test_enable_needs_fresh_pawprints(self):
        self.paw.fresh = False
        with self.assertRaisesRegex(ValueError, 'Pawprints'):
            self.mc.configure(curve_settings(), True)

    def test_movement_cuts_volume_then_holds_then_recovers(self):
        self.mc.configure(curve_settings(), True)
        self.paw.score = 10.0
        self.assertAlmostEqual(self.mc.gain(), 1.0)
        self.paw.score = 35.0                         # half way: linear curve gives 50 %
        self.clock.t += .1
        self.assertAlmostEqual(self.mc.gain(), 0.5, places=3)
        self.paw.score = 5.0                          # still again: holds first
        self.clock.t += 1
        self.assertAlmostEqual(self.mc.gain(), 0.5, places=3)
        self.clock.t += 30
        self.assertGreater(self.mc.gain(), 0.95)

    def test_stale_pawprints_latches_like_civet(self):
        self.mc.configure(curve_settings(), True, glide_enabled=True)
        self.paw.fresh = False
        self.clock.t += .1
        self.assertEqual(self.mc.gain(), 0.0)
        self.assertIn('Pawprints', self.mc.fault)
        self.assertEqual(self.mc.glide_factor(), 0.0)
        self.assertIn('V00000', self.mc.tcode('L05000 V09999'))
        self.paw.fresh = True                         # coming back does not clear the latch
        self.assertEqual(self.mc.gain(), 0.0)
        with self.assertRaisesRegex(ValueError, 'off'):
            self.mc.configure(curve_settings(), True)
        self.mc.configure(curve_settings(), False, False, False)
        self.assertEqual(self.mc.fault, '')


class CombinedTests(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.clock = Clock()
        self.civet = FakeCivet()
        self.paw = FakePaw()
        self.pc = PressureControl(self.civet, clock=self.clock, path=Path(self.tmp.name) / 'civet.json')
        self.mc = MotionControl(PawprintsDrive(self.paw), clock=self.clock,
                                path=Path(self.tmp.name) / 'paw.json')
        self.both = CombinedControl(self.pc, self.mc)

    def civet_volume(self, factor):
        """Civet A/B volume settled at `factor`."""
        self.pc.configure(dict(lower=21, upper=22, reduction=round((1 - factor) * 100), response=.02,
                               recovery=2), True)
        self.civet.pressure = 23
        for _ in range(60):
            self.clock.t += .1
            self.pc.gain()

    def test_nothing_enabled_leaves_everything_alone(self):
        self.assertFalse(self.both.enabled)
        self.assertEqual(self.both.glide_factor(), 1.0)
        self.assertEqual(self.both.stroke_factor(), 1.0)
        self.assertEqual(self.both.fault, '')

    def test_volume_factors_multiply(self):
        self.civet_volume(0.8)
        self.mc.configure(curve_settings(), True)
        self.paw.score = 35.0
        self.clock.t += .1
        message = self.both.tcode('L05000 V09000')
        value = int(re.search(r'V0(\d+)', message).group(1))
        self.assertAlmostEqual(value / 9000, 0.4, delta=0.01)
        self.assertTrue(self.both.enabled)

    def test_only_pawprints(self):
        self.mc.configure(curve_settings(), True)
        self.paw.score = 35.0
        self.clock.t += .1
        value = int(re.search(r'V0(\d+)', self.both.tcode('V09000')).group(1))
        self.assertAlmostEqual(value / 9000, 0.5, delta=0.01)

    def test_glide_and_stroke_multiply(self):
        self.pc.configure(dict(lower=21, upper=22, glide_civ_low=20, glide_civ_high=30, glide_average=0,
                               glide_min=0, glide_curve=LINEAR), False, False, glide_enabled=True)
        self.civet.pressure = 25                      # Civet glide 50 %
        self.mc.configure(curve_settings(), False, True, glide_enabled=True)
        self.paw.score = 35.0                         # Pawprints glide and stroke 50 %
        self.clock.t += .1
        self.assertAlmostEqual(self.both.glide_factor(), 0.25, places=3)
        self.both.stroke_advance(self.clock.t)
        self.assertAlmostEqual(self.both.stroke_factor(), 0.5, places=3)
        self.assertTrue(self.both.stroke_enabled)

    def test_fault_from_either(self):
        self.mc.configure(curve_settings(), False, True)
        self.paw.fresh = False
        self.both.target()
        self.assertIn('Pawprints', self.both.fault)
        self.assertTrue(self.both.stroke_enabled)

    def test_revision_changes_with_either(self):
        self.mc.configure(curve_settings(), False, True)
        first = self.both.stroke_revision()
        self.paw.score = 60.0
        self.clock.t += 1
        self.both.stroke_advance(self.clock.t)
        self.assertNotEqual(self.both.stroke_revision(), first)


if __name__ == '__main__':
    unittest.main()
