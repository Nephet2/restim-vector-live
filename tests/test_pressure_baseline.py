"""Civet CivLOW baseline tracking (offline): CivLOW starts at its set point, then
follows a slow pressure average; CivHIGH stays the same kPa above it."""
from math import exp
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from vector1a.pressure_control import PressureControl
from vector1a.pressure_loop import CurveLoop
from tests.test_pressure_stroke import FakeCivet, SETTINGS

# Volume curve: CivLOW 20, CivHIGH 2 kPa above it, straight line to 0% (no floor).
TRACKED = dict(SETTINGS, volume_mode='curve', vol_civ_low=20, vol_civ_high=22, vol_average=0,
               vol_hold=0, vol_recovery=.05, vol_deadband=0, vol_min=0, vol_track=120,
               vol_curve=dict(points=[[0, 100], [100, 0]], interpolation='linear'))


class BaselineTrackingTests(unittest.TestCase):
    def setUp(self):
        self.now = [10.]
        self.civet = FakeCivet()
        self.civet.pressure = 20
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.pressure = PressureControl(self.civet, clock=lambda: self.now[0], path=Path(tmp.name) / 'c.json')

    def run_for(self, seconds, dt=.5):
        for _ in range(round(seconds / dt)):
            self.now[0] += dt
            self.pressure.target()
        return self.pressure.snapshot()['volume_loop']

    def test_starts_at_the_set_point_then_follows_a_slow_average(self):
        self.pressure.configure(TRACKED, True, False)
        self.civet.pressure = 21                       # half way up the 2 kPa span
        loop = self.run_for(.5)
        self.assertAlmostEqual(loop['low_kpa'], 20, delta=.01)
        self.assertAlmostEqual(loop['value'], .5, delta=.01)   # a press is not masked at first
        loop = self.run_for(119.5)                     # one time constant
        self.assertAlmostEqual(loop['low_kpa'], 21 - exp(-1), delta=.01)
        self.assertAlmostEqual(loop['high_kpa'] - loop['low_kpa'], 2, places=6)
        self.assertTrue(loop['tracking'])
        loop = self.run_for(600)                       # drift fully compensated
        self.assertAlmostEqual(loop['low_kpa'], 21, delta=.01)
        self.assertAlmostEqual(loop['value'], 1., delta=.01)

    def test_a_quick_press_still_cuts_against_a_tracked_baseline(self):
        self.pressure.configure(TRACKED, True, False)
        self.civet.pressure = 20.5                     # drifted baseline
        self.run_for(900)
        self.civet.pressure = 22.5                     # a firm squeeze: 2 kPa over the baseline
        loop = self.run_for(1)
        self.assertLess(loop['value'], .02)

    def test_fixed_when_tracking_is_zero(self):
        self.pressure.configure(dict(TRACKED, vol_track=0), True, False)
        self.civet.pressure = 21
        loop = self.run_for(600)
        self.assertEqual(loop['low_kpa'], 20)
        self.assertFalse(loop['tracking'])
        self.assertAlmostEqual(loop['value'], .5, delta=.01)

    def test_new_set_point_restarts_the_baseline(self):
        self.pressure.configure(TRACKED, True, False)
        self.civet.pressure = 21
        self.run_for(300)
        self.pressure.configure(dict(TRACKED, vol_civ_low=19, vol_civ_high=21), True, False)
        loop = self.run_for(.5)
        self.assertAlmostEqual(loop['low_kpa'], 19, delta=.01)
        self.assertAlmostEqual(loop['high_kpa'], 21, delta=.01)

    def test_switching_off_and_on_starts_from_the_set_point_again(self):
        self.pressure.configure(TRACKED, True, False)
        self.civet.pressure = 21
        self.run_for(300)
        self.pressure.configure(TRACKED, False, False)
        self.pressure.configure(TRACKED, True, False)
        self.assertAlmostEqual(self.run_for(.5)['low_kpa'], 20, delta=.01)

    def test_stroke_loop_tracks_with_its_own_setting(self):
        settings = dict(TRACKED, stroke_mode='curve', civ_low=20, civ_high=21, stroke_average=0, stroke_track=60)
        self.pressure.configure(settings, False, True)
        self.civet.pressure = 21
        for _ in range(120):
            self.now[0] += .5
            self.pressure.stroke_advance()
        loop = self.pressure.snapshot()['stroke_loop']
        self.assertAlmostEqual(loop['low_kpa'], 21 - exp(-1), delta=.01)
        self.assertAlmostEqual(loop['high_kpa'] - loop['low_kpa'], 1, places=6)

    def test_tracking_range_is_validated(self):
        for bad in (dict(vol_track=-1), dict(stroke_track=601)):
            with self.assertRaises(ValueError):
                PressureControl.validate({**TRACKED, **bad})

    def test_loop_without_track_key_stays_fixed(self):
        loop = CurveLoop(0.)
        settings = dict(civ_low=20, civ_high=22, average=0, hold=0, deadband=0, min=0, recovery=1,
                        curve=dict(points=[[0, 100], [100, 0]], interpolation='linear'))
        loop.advance(1., 21., settings)
        self.assertEqual((loop.low, loop.high), (20, 22))


if __name__ == '__main__':
    unittest.main()
