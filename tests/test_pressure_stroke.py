"""Civet pressure narrowing of the Handy stroke (offline; device output mocked)."""
from math import exp
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from vector1a.handy_control import HandyControl
from vector1a.handy_script import MotionScript
from vector1a.pressure_control import PressureControl
from tests.test_handy import output_fixture


class FakeCivet:
    def __init__(self):
        self.pressure, self.fresh, self.thread = 20.0, True, None

    def snapshot(self):
        return dict(fresh=self.fresh, pressure_kpa=self.pressure, status='Connected')

    def disconnect(self):
        pass


SETTINGS = dict(lower=21.2, upper=22.0, reduction=20, response=.25, recovery=2,
                stroke_reduction=50, stroke_response=.5, stroke_recovery=2)


class Rig:
    def __init__(self, output, volume=False, stroke=True, settings=SETTINGS):
        self.now = [10.]
        self.civet = FakeCivet()
        self.tmp = TemporaryDirectory()
        self.pressure = PressureControl(self.civet, clock=lambda: self.now[0],
                                        path=Path(self.tmp.name) / 'civet.json')
        self.pressure.configure(settings, volume, stroke)
        self.control = HandyControl(output, lambda: None, clock=lambda: self.now[0])
        self.control.stroke_control = self.pressure
        self.control.load(MotionScript("line", ((0., 0.), (10., 1.))))
        self.control.configure(low=28, high=65, gradient=False)

    def step(self, seconds, dt=.1):
        for _ in range(round(seconds / dt)):
            self.now[0] += dt
            self.control.tick()

    def close(self):
        self.tmp.cleanup()


def plays(output):
    return [body for path, body in output.api.calls if path == "hsp/play"]


class PressureStrokeTests(unittest.TestCase):
    def setUp(self):
        self.fixture = output_fixture()
        self.output = self.fixture.__enter__()
        self.rig = Rig(self.output)
        self.addCleanup(self.rig.close)
        self.addCleanup(self.fixture.__exit__, None, None, None)

    def test_reduction_is_centred_and_held_until_A(self):
        rig, control = self.rig, self.rig.control
        self.assertEqual(control.effective_range(), (28, 65))
        rig.civet.pressure = 22.1
        rig.step(10)
        low, high = control.effective_range()
        self.assertAlmostEqual(low, 37.25, places=2)
        self.assertAlmostEqual(high, 55.75, places=2)
        rig.civet.pressure = 21.5  # between A and B: hold
        rig.step(2)
        self.assertAlmostEqual(control.effective_range()[0], 37.25, places=2)
        rig.civet.pressure = 21.2
        rig.step(30)
        self.assertEqual(control.effective_range(), (28, 65))
        self.assertEqual((control.low, control.high), (28, 65))  # operator range untouched

    def test_response_and_recovery_follow_their_own_time_constants(self):
        rig, pressure = self.rig, self.rig.pressure
        rig.civet.pressure = 22.5
        rig.step(.5)
        self.assertAlmostEqual(pressure.stroke_current, .5 + .5 * exp(-1), places=3)
        rig.step(5)
        rig.civet.pressure = 20
        rig.step(2)
        self.assertAlmostEqual(pressure.stroke_current, 1 - .5 * exp(-1), places=2)
        self.assertEqual(pressure.current, 1.0)  # volume control was not enabled

    def test_prediction_matches_later_advance(self):
        rig, pressure = self.rig, self.rig.pressure
        rig.civet.pressure = 23
        rig.step(.1)
        predicted = pressure.stroke_factor(.7)
        rig.step(.7)
        self.assertAlmostEqual(pressure.stroke_current, predicted, places=6)

    def test_buffered_stream_replaced_once_per_crossing(self):
        rig, control = self.rig, self.rig.control
        control.start()
        rig.step(3)
        before = len(plays(self.output))
        rig.civet.pressure = 22.5
        rig.step(6)  # whole response ramp, including reaching the target
        self.assertEqual(len(plays(self.output)), before + 1)
        rig.civet.pressure = 21
        rig.step(15)
        self.assertEqual(len(plays(self.output)), before + 2)
        # The single edit already contains the ramp, not a jump to the end.
        points = [p["x"] for path, body in self.output.api.calls if path == "hsp/add" for p in body["points"]]
        self.assertTrue(points)

    def test_native_manual_sends_whole_percent_steps(self):
        rig, control = self.rig, self.rig.control
        control.select("manual")
        control.start()
        rig.step(1)
        rig.civet.pressure = 22.5
        rig.step(6)
        sent = [body[:2] for path, body in self.output.api.calls if path == "native manual"]
        self.assertEqual(sent[0], (28, 65))
        self.assertEqual(sent[-1], (37, 56))
        for low, high in sent[1:]:
            self.assertEqual((low, high), (round(low), round(high)))
        self.assertLess(len(sent), 15)

    def test_stale_reading_stops_handy_and_blocks_restart(self):
        rig, control = self.rig, self.rig.control
        control.start()
        rig.step(1)
        rig.civet.fresh = False
        rig.step(.1)
        self.assertFalse(control.playing)
        with self.assertRaises(ValueError):
            control.start()
        rig.civet.fresh = True
        with self.assertRaises(ValueError):
            rig.pressure.configure(SETTINGS, False, True)
        rig.pressure.configure(SETTINGS, False, False)
        rig.pressure.configure(SETTINGS, False, True)
        control.start()
        self.assertTrue(control.playing)

    def test_disabled_stroke_control_changes_nothing(self):
        rig, control = self.rig, self.rig.control
        rig.pressure.configure(SETTINGS, False, False)
        rig.civet.pressure = 30
        rig.step(2)
        self.assertEqual(control.effective_range(), (28, 65))
        revision = rig.pressure.stroke_revision()
        rig.step(1)
        self.assertEqual(rig.pressure.stroke_revision(), revision)
        rig.civet.fresh = False
        rig.step(.1)
        self.assertEqual(rig.pressure.fault, '')  # inactive control never latches

    def test_disabling_while_reduced_eases_back(self):
        rig, pressure = self.rig, self.rig.pressure
        rig.civet.pressure = 23
        rig.step(5)
        pressure.configure(SETTINGS, False, False)
        rig.step(.1)
        self.assertLess(pressure.stroke_current, .6)
        rig.step(20)
        self.assertEqual(pressure.stroke_current, 1.0)

    def test_volume_and_stroke_share_hysteresis_but_not_smoothing(self):
        rig, pressure = self.rig, self.rig.pressure
        pressure.configure(SETTINGS, True, True)
        rig.civet.pressure = 23
        self.assertAlmostEqual(pressure.target(), .8)
        self.assertAlmostEqual(pressure.stroke_target(), .5)

    def test_old_settings_file_loads_stroke_defaults(self):
        values = PressureControl.validate(dict(lower=21, upper=22, reduction=20, response=.25, recovery=2))
        self.assertEqual(values['stroke_reduction'], 50)
        for bad in (dict(stroke_reduction=101), dict(stroke_response=0), dict(stroke_recovery=float('nan'))):
            with self.assertRaises(ValueError):
                PressureControl.validate({**SETTINGS, **bad})


if __name__ == "__main__":
    unittest.main()
