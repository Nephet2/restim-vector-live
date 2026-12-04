"""Civet response curve on Restim volume (offline; no audio or socket output)."""
from array import array
from math import exp
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from vector1a.pressure_control import PressureControl
from tests.test_pressure_stroke import FakeCivet, SETTINGS

# Volume: CivLOW 20 -> 100%, CivHIGH 30 -> floor 40%, straight line.
VOLUME = dict(SETTINGS, volume_mode='curve', vol_civ_low=20, vol_civ_high=30, vol_average=0,
              vol_hold=5, vol_recovery=2, vol_deadband=3, vol_min=40,
              vol_curve=dict(points=[[0, 100], [100, 0]], interpolation='linear'))


class VolumeCurveTests(unittest.TestCase):
    def setUp(self, **changes):
        self.now = [10.]
        self.civet = FakeCivet()
        self.civet.pressure = 20
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.pressure = PressureControl(self.civet, clock=lambda: self.now[0],
                                        path=Path(self.tmp.name) / 'civet.json')

    def start(self, **changes):
        self.pressure.configure(dict(VOLUME, **changes), True, False)

    def send(self, seconds=0., dt=.05):
        """Advance time, sending V0 at 20 Hz like the Restim socket; returns the last gain."""
        message = ''
        for _ in range(round(seconds / dt)):
            self.now[0] += dt
            message = self.pressure.tcode('L05000 V09999')
        if not message:
            message = self.pressure.tcode('L05000 V09999')
        return int(message.split()[1][2:]) / 9999

    def test_low_pressure_full_volume_and_curve_with_floor(self):
        self.start()
        self.assertAlmostEqual(self.send(.1), 1.0, places=3)
        self.civet.pressure = 25         # half way: 100% -> 40% floor, so 70%
        self.assertAlmostEqual(self.send(.05), .70, places=3)
        self.civet.pressure = 35         # past CivHIGH: the floor
        self.assertAlmostEqual(self.send(.05), .40, places=3)

    def test_cut_is_instant_then_hold_then_recovery(self):
        self.start()
        self.civet.pressure = 30
        self.assertAlmostEqual(self.send(.05), .4, places=3)
        self.civet.pressure = 20
        self.assertAlmostEqual(self.send(4.9), .4, places=3)   # still holding
        self.assertAlmostEqual(self.send(.1 + 2), 1 - .6 * exp(-1), places=2)
        self.assertAlmostEqual(self.send(30), 1.0, places=3)

    def test_rise_during_recovery_cuts_again(self):
        self.start()
        self.civet.pressure = 30
        self.send(.1)
        self.civet.pressure = 20
        self.send(6)
        self.civet.pressure = 28
        self.assertAlmostEqual(self.send(.05), .52, places=3)

    def test_stale_reading_still_latches_volume_at_zero(self):
        self.start()
        self.send(.5)
        self.civet.fresh = False
        self.assertEqual(self.send(.05), 0)
        self.civet.fresh = True
        self.assertEqual(self.send(1), 0)            # latched until switched off and back on

    def test_audio_block_ramps_on_a_cut_and_then_stays_flat(self):
        self.start()
        self.civet.pressure = 30
        block = array('h', [10000] * 200).tobytes()  # 100 stereo frames
        self.now[0] += .01
        first = array('h', self.pressure.pcm16(block, channels=2))
        self.assertLess(abs(first[0] - 10000), 100)  # starts near full volume
        self.assertEqual(first[-1], 4000)            # ends on the curve
        self.assertTrue(all(a >= b for a, b in zip(first[::2], first[2::2])))
        self.now[0] += .01
        second = array('h', self.pressure.pcm16(block, channels=2))
        self.assertEqual(set(second), {4000})

    def test_switching_from_reduced_ab_to_curve_recovers_at_low_pressure(self):
        self.pressure.configure(dict(VOLUME, volume_mode='ab'), True, False)
        self.civet.pressure = 23                      # A/B reduced: heads to 80%
        self.send(3)
        seeded = self.send()
        self.assertLess(seeded, .9)
        self.start()                                  # curve at low pressure wants 100%
        self.civet.pressure = 20
        self.assertAlmostEqual(self.send(4.9), seeded, places=2)   # holds first
        self.assertAlmostEqual(self.send(30), 1.0, places=3)       # then recovers

    def test_volume_and_stroke_curves_are_independent(self):
        self.pressure.configure(dict(VOLUME, stroke_mode='curve', civ_low=25, civ_high=35, stroke_average=0,
                                     stroke_curve=dict(points=[[0, 100], [100, 0]], interpolation='linear')),
                                True, True)
        self.civet.pressure = 30
        self.now[0] += .05
        self.pressure.stroke_advance()
        self.assertAlmostEqual(self.send(.05), .4, places=3)
        self.assertAlmostEqual(self.pressure.stroke_current, .5, places=3)
        snap = self.pressure.snapshot()
        self.assertAlmostEqual(snap['volume_loop']['value'], .4, places=3)
        self.assertAlmostEqual(snap['stroke_loop']['value'], .5, places=3)

    def test_ab_volume_is_unchanged_by_the_new_settings(self):
        self.pressure.configure(SETTINGS, True, False)
        self.civet.pressure = 23
        self.assertAlmostEqual(self.pressure.target(), .8)

    def test_settings_validate_and_live_curve_edit_saves(self):
        for bad in (dict(vol_civ_high=10), dict(volume_mode='x'), dict(vol_hold=91), dict(vol_recovery=0)):
            with self.assertRaises(ValueError):
                PressureControl.validate({**VOLUME, **bad})
        self.start()
        self.pressure.set_curve('vol_curve', dict(points=[[0, 100], [50, 0], [100, 0]], interpolation='linear'))
        self.civet.pressure = 25
        self.assertAlmostEqual(self.send(.05), .4, places=3)
        loaded = PressureControl(FakeCivet(), path=self.pressure.path)
        self.assertEqual(loaded.settings['vol_curve']['points'], [[0, 100], [50, 0], [100, 0]])

    # Hump: 40% at CivLOW, 100% at half way (25 kPa), 0% at CivHIGH (floor 0).
    HUMP = dict(vol_min=0, vol_curve=dict(points=[[0, 40], [50, 100], [100, 0]], interpolation='linear'))

    def test_rising_pressure_raises_volume_at_once_on_a_rising_curve(self):
        self.start(**self.HUMP)
        self.assertAlmostEqual(self.send(.1), .4, places=3)
        self.civet.pressure = 22.5       # quarter way: 70%
        self.assertAlmostEqual(self.send(.05), .7, places=3)
        self.civet.pressure = 25         # the peak
        self.assertAlmostEqual(self.send(.05), 1.0, places=3)

    def test_rising_pressure_follows_over_the_peak_both_ways(self):
        self.start(**self.HUMP)
        self.send(.1)
        self.civet.pressure = 25
        self.assertAlmostEqual(self.send(.05), 1.0, places=3)
        self.civet.pressure = 27.5       # past the peak: 50%
        self.assertAlmostEqual(self.send(.05), .5, places=3)

    def test_falling_pressure_on_a_rising_curve_lowers_volume_at_once(self):
        self.start(**self.HUMP)
        self.send(.1)
        self.civet.pressure = 25
        self.send(.05)
        self.civet.pressure = 22.5
        self.assertAlmostEqual(self.send(.05), .7, places=3)

    def test_falling_pressure_back_over_the_peak_still_holds_then_ramps(self):
        self.start(**self.HUMP)
        self.send(.1)
        self.civet.pressure = 30         # past the peak to 0%
        self.assertAlmostEqual(self.send(.05), 0., places=3)
        self.civet.pressure = 25         # volume would rise to 100%: hold first
        self.assertAlmostEqual(self.send(4.9), 0., places=3)
        self.assertAlmostEqual(self.send(.1 + 2), 1 - exp(-1), places=2)

    def test_pressure_rising_again_during_the_hold_stays_held_below_its_peak(self):
        self.start()                     # falling line 100% -> 40%
        self.civet.pressure = 30
        self.send(.05)
        self.civet.pressure = 20
        self.send(1)
        self.civet.pressure = 25         # rising, but still below the 30 kPa peak
        self.assertAlmostEqual(self.send(.05), .4, places=3)


if __name__ == '__main__':
    unittest.main()
