"""Civet response-curve control of the Handy stroke (offline; device output mocked)."""
from math import exp
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from vector1a.pressure_control import PressureControl
from tests.test_handy import output_fixture
from tests.test_pressure_stroke import SETTINGS, Rig, plays

# CivLOW 20 -> 100% stroke, CivHIGH 30 -> 0%, straight falling line.
CURVE = dict(SETTINGS, stroke_mode='curve', civ_low=20, civ_high=30, stroke_average=0,
             stroke_hold=5, stroke_recovery=2, stroke_deadband=3, stroke_min=0,
             stroke_curve=dict(points=[[0, 100], [100, 0]], interpolation='linear'))


class CurveTests(unittest.TestCase):
    def rig(self, **changes):
        self.fixture = output_fixture()
        self.output = self.fixture.__enter__()
        self.addCleanup(self.fixture.__exit__, None, None, None)
        rig = Rig(self.output, settings=dict(CURVE, **changes))
        self.addCleanup(rig.close)
        rig.civet.pressure = 20
        rig.step(.2)
        return rig

    def test_low_pressure_is_full_range_and_curve_sets_width(self):
        rig = self.rig()
        self.assertEqual(rig.control.effective_range(), (28, 65))
        rig.civet.pressure = 25          # half way: 50% stroke
        rig.step(.1)
        low, high = rig.control.effective_range()
        self.assertAlmostEqual(low, 37.25, places=2)
        self.assertAlmostEqual(high, 55.75, places=2)
        rig.civet.pressure = 31          # above CivHIGH: clamp to 0% (still at centre)
        rig.step(.1)
        low, high = rig.control.effective_range()
        self.assertAlmostEqual(low, 46.5, places=2)
        self.assertAlmostEqual(high, 46.5, places=2)

    def test_rising_is_instant_without_averaging(self):
        rig = self.rig()
        rig.civet.pressure = 28
        rig.step(.1)                     # one tick
        self.assertAlmostEqual(rig.pressure.stroke_current, .2, places=6)

    def test_decay_holds_then_recovers(self):
        rig = self.rig()
        pressure = rig.pressure
        rig.civet.pressure = 28
        rig.step(1)
        rig.civet.pressure = 22          # curve now says 80%
        rig.step(4.9)                    # inside the 5 s hold
        self.assertAlmostEqual(pressure.stroke_current, .2, places=6)
        self.assertTrue(pressure.decaying)
        rig.step(.1 + 2)                 # hold over, one recovery time constant
        self.assertAlmostEqual(pressure.stroke_current, .8 - .6 * exp(-1), places=2)
        rig.step(30)
        self.assertAlmostEqual(pressure.stroke_current, .8, places=6)

    def test_rise_during_hold_or_recovery_cuts_at_once_and_restarts_hold(self):
        rig = self.rig()
        pressure = rig.pressure
        rig.civet.pressure = 25
        rig.step(.5)
        rig.civet.pressure = 20
        rig.step(6)                      # recovering now
        self.assertGreater(pressure.stroke_current, .5)
        rig.civet.pressure = 27
        rig.step(.1)
        self.assertAlmostEqual(pressure.stroke_current, .3, places=6)
        rig.civet.pressure = 20
        rig.step(4)
        self.assertAlmostEqual(pressure.stroke_current, .3, places=6)

    def test_wobble_inside_dead_band_never_starts_the_hold_timer(self):
        rig = self.rig(stroke_hold=0)
        pressure = rig.pressure
        rig.civet.pressure = 25
        rig.step(.5)
        for _ in range(50):              # 0.2 kPa = 2% of the span, inside a 3% band
            rig.civet.pressure = 24.8
            rig.step(.1)
            rig.civet.pressure = 25
            rig.step(.1)
        self.assertAlmostEqual(pressure.stroke_current, .5, places=6)
        self.assertFalse(pressure.decaying)
        rig.civet.pressure = 24.5        # 5% drop: beyond the band, recovers at once (hold 0)
        rig.step(10)
        self.assertAlmostEqual(pressure.stroke_current, .55, places=3)

    def test_zero_hold_and_ninety_second_hold(self):
        rig = self.rig(stroke_hold=90)
        rig.civet.pressure = 30
        rig.step(.2)
        rig.civet.pressure = 20
        rig.step(89)
        self.assertEqual(rig.pressure.stroke_current, 0.)
        rig.step(20)
        self.assertGreater(rig.pressure.stroke_current, .99)

    def test_averaging_smooths_the_rise(self):
        rig = self.rig(stroke_average=1)
        rig.civet.pressure = 30
        rig.step(1)
        self.assertAlmostEqual(rig.pressure.average, 30 - 10 * exp(-1), places=1)
        self.assertAlmostEqual(rig.pressure.stroke_current, exp(-1), places=2)

    def test_minimum_stroke_floor(self):
        rig = self.rig(stroke_min=20)
        rig.civet.pressure = 40
        rig.step(.2)
        self.assertAlmostEqual(rig.pressure.stroke_current, .2, places=6)

    def test_prediction_contains_hold_and_ramp(self):
        rig = self.rig()
        pressure = rig.pressure
        rig.civet.pressure = 30
        rig.step(.5)
        rig.civet.pressure = 20
        rig.step(.1)
        predicted = [pressure.stroke_factor(d) for d in (3, 6, 9)]
        rig.step(3); self.assertAlmostEqual(pressure.stroke_current, predicted[0], places=3)
        rig.step(3); self.assertAlmostEqual(pressure.stroke_current, predicted[1], places=3)
        rig.step(3); self.assertAlmostEqual(pressure.stroke_current, predicted[2], places=3)

    def test_handy_replans_once_per_step_change_and_not_for_the_ramp(self):
        rig = self.rig()
        rig.control.start()
        rig.step(3)
        before = len(plays(self.output))
        rig.civet.pressure = 27          # one instant cut
        rig.step(3)
        self.assertEqual(len(plays(self.output)), before + 1)
        rig.civet.pressure = 20          # decay: one replan (hold + ramp), then nothing
        rig.step(30)
        self.assertEqual(len(plays(self.output)), before + 2)

    def test_slow_rise_replans_at_most_twice_a_second(self):
        rig = self.rig()
        rig.control.start()
        rig.step(3)
        before = len(plays(self.output))
        for i in range(100):             # 0.1 kPa every 0.1 s for 10 s
            rig.civet.pressure = 20 + i * .1
            rig.step(.1)
        replans = len(plays(self.output)) - before
        self.assertGreater(replans, 5)
        self.assertLessEqual(replans, 21)

    def test_settings_validation_and_round_trip(self):
        values = PressureControl.validate(dict(lower=21, upper=22))
        self.assertEqual(values['stroke_mode'], 'ab')
        for bad in (dict(civ_high=19), dict(stroke_hold=91), dict(stroke_mode='x'),
                    dict(stroke_curve=dict(points=[[0, 100]], interpolation='linear'))):
            with self.assertRaises(ValueError):
                PressureControl.validate({**CURVE, **bad})
        with TemporaryDirectory() as folder:
            path = Path(folder) / 'civet.json'
            path.write_text(json.dumps(PressureControl.validate(CURVE)))
            loaded = PressureControl(path=path, sensor=object())
            self.assertEqual(loaded.settings['stroke_curve'], CURVE['stroke_curve'])
            self.assertEqual(loaded.settings['stroke_mode'], 'curve')


if __name__ == '__main__':
    unittest.main()


class WindowHelperTests(unittest.TestCase):
    def test_step_buttons_snap_and_clamp(self):
        from vector1a.pressure_window import step_value
        self.assertEqual(step_value('21', .05, -100, 500), '21.05')
        self.assertEqual(step_value('21.53', -.05, -100, 500), '21.50')
        self.assertEqual(step_value('89.5', 1, 0, 90), '90')
        self.assertEqual(step_value('90', 1, 0, 90), '90')
        self.assertEqual(step_value('0', -5, 0, 100), '0')
        self.assertEqual(step_value('junk', .5, .02, 30), '0.5')  # starts from the minimum

    def test_pressure_axis_uses_round_kpa(self):
        from vector1a.pressure_window import nice_ticks
        self.assertEqual(nice_ticks(21, 22.5), [21, 21.5, 22, 22.5])
        self.assertEqual(nice_ticks(21.03, 21.8), [21.2, 21.4, 21.6, 21.8])
