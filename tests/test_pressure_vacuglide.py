"""Civet response curve on VacuGlide speed (2026-12-04; offline, VacuGlide output faked).

The curve scales whatever VacuGlide would otherwise run (script, Funscript, blend or the speed
slider, all under the trim): 100% leaves it alone, 0% rests the motor. Rising pressure cuts at
once; falling pressure holds and then recovers (pressure_loop.CurveLoop). A Civet fault rests it."""
from math import exp
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from vector1a.pressure_control import PressureControl
from vector1a.vacuglide_control import VacuGlideControl
from tests.test_pressure_stroke import FakeCivet, SETTINGS
from tests.test_output_desk import VacuumOutput

# CivLOW 20 -> 100%, CivHIGH 30 -> 0%, straight line, no floor.
GLIDE = dict(SETTINGS, glide_civ_low=20, glide_civ_high=30, glide_average=0, glide_hold=5,
             glide_recovery=2, glide_deadband=3, glide_min=0,
             glide_curve=dict(points=[[0, 100], [100, 0]], interpolation='linear'))


class Base(unittest.TestCase):
    def setUp(self):
        self.now = [10.]
        self.civet = FakeCivet()
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.pressure = PressureControl(self.civet, clock=lambda: self.now[0],
                                        path=Path(self.tmp.name) / 'civet.json')

    def start(self, **changes):
        self.pressure.configure(dict(GLIDE, **changes), False, False, glide_enabled=True)

    def factor(self, seconds=0., dt=.1):
        for _ in range(round(seconds / dt)):
            self.now[0] += dt
            self.pressure.glide_factor()
        return self.pressure.glide_factor()


class GlideCurveTests(Base):
    def test_off_leaves_vacuglide_alone(self):
        self.pressure.configure(GLIDE, False, False)
        self.civet.pressure = 35
        self.assertEqual(self.factor(.5), 1.0)

    def test_curve_maps_pressure_to_speed_factor(self):
        self.start()
        self.assertAlmostEqual(self.factor(.1), 1.0, places=3)
        self.civet.pressure = 25
        self.assertAlmostEqual(self.factor(.1), .5, places=3)
        self.civet.pressure = 35
        self.assertAlmostEqual(self.factor(.1), 0.0, places=3)

    def test_cut_is_instant_then_hold_then_recovery(self):
        self.start()
        self.civet.pressure = 30
        self.assertAlmostEqual(self.factor(.1), 0.0, places=3)
        self.civet.pressure = 20
        self.assertAlmostEqual(self.factor(4.8), 0.0, places=3)     # still holding
        self.assertAlmostEqual(self.factor(.2 + 2), 1 - exp(-1), places=2)
        self.assertAlmostEqual(self.factor(30), 1.0, places=3)

    def test_fault_rests_vacuglide(self):
        self.start()
        self.factor(.1)
        self.civet.fresh = False
        self.assertEqual(self.factor(.1), 0.0)
        self.assertTrue(self.pressure.fault)

    def test_enabling_needs_a_fresh_reading(self):
        self.civet.fresh = False
        with self.assertRaises(ValueError):
            self.start()

    def test_glide_alone_keeps_the_sensor_watched_but_not_volume_or_handy(self):
        self.start()
        self.assertTrue(self.pressure.active)
        self.civet.pressure = 35
        self.factor(.1)
        self.assertEqual(self.pressure.target(), 1.0)
        self.assertEqual(self.pressure.stroke_target(), 1.0)

    def test_settings_are_validated_saved_and_editable(self):
        with self.assertRaises(ValueError):
            self.pressure.validate(dict(GLIDE, glide_civ_high=20))
        self.start()
        curve = dict(points=[[0, 100], [50, 100], [100, 20]], interpolation='linear')
        self.pressure.set_curve('glide_curve', curve)
        again = PressureControl(self.civet, clock=lambda: self.now[0], path=self.pressure.path)
        self.assertEqual(again.settings['glide_curve']['points'], curve['points'])
        self.assertEqual(again.settings['glide_civ_low'], 20)

    def test_snapshot_reports_glide(self):
        self.start()
        self.civet.pressure = 25
        self.factor(.1)
        snap = self.pressure.snapshot()
        self.assertTrue(snap['glide_enabled'])
        self.assertAlmostEqual(snap['glide_factor'], .5, places=3)
        self.assertIn('drive', snap['glide_loop'])


class VacuGlideSpeedTests(Base):
    def setUp(self):
        super().setUp()
        self.out = VacuumOutput()
        self.vacu = VacuGlideControl(self.out, lambda: None, clock=lambda: self.now[0])
        self.vacu.pressure_control = self.pressure

    def run_manual(self, speed=50):
        self.vacu._reserve()
        self.vacu.select('manual', None)
        self.vacu.manual_speed = speed
        self.vacu.start(None)
        self.tick()

    def tick(self, seconds=0., dt=.1):
        for _ in range(max(1, round(seconds / dt))):
            self.now[0] += dt
            self.vacu.tick()

    def speeds(self):
        return [speed for action, speed in self.out.calls if action in ('start', 'speed')]

    def test_without_civet_the_speed_is_unchanged(self):
        self.vacu.pressure_control = None
        self.run_manual(50)
        self.assertEqual(self.speeds()[-1], 50)

    def test_curve_scales_the_speed(self):
        self.start()
        self.civet.pressure = 25
        self.run_manual(50)
        self.assertEqual(self.speeds()[-1], 25)

    def test_full_pressure_rests_the_motor(self):
        self.start()
        self.run_manual(50)
        self.tick(1)
        self.civet.pressure = 35
        self.tick(1)
        self.assertEqual(self.out.values['state'], 'stopped')
        self.assertEqual(self.vacu.target, 0)

    # 2026-12-04 hardware test: Civet window said VacuGlide speed 0%, but the Target speed bars still
    # showed Script 32% and Funscript 53% (paused). The bars, and Gwendolyn's view, must include the cut.
    def test_target_speeds_shown_include_the_civet_cut(self):
        self.start()
        self.vacu.manual_speed = 50
        self.civet.pressure = 35
        state = self.vacu.director_state()
        self.assertEqual(state['targets_percent']['manual'], 0)
        self.assertEqual(state['civet_factor'], 0)
        self.civet.pressure = 20
        self.now[0] += 3
        self.assertEqual(self.vacu.director_state()['targets_percent']['manual'], 0)   # still holding
        self.now[0] += 60
        self.assertEqual(self.vacu.director_state()['targets_percent']['manual'], 50)

    def test_status_shows_the_civet_factor_when_it_cuts(self):
        self.start()
        self.civet.pressure = 25
        self.run_manual(50)
        self.assertIn('Civet 50%', self.vacu.status(self.out.state()))


if __name__ == '__main__':
    unittest.main()


class WindowTests(Base):
    def setUp(self):
        super().setUp()
        import tkinter as tk
        try:
            self.root = tk.Tk()
        except tk.TclError as exc:
            self.skipTest(f'no display: {exc}')
        self.root.withdraw()
        self.addCleanup(self.root.destroy)
        self.pressure.handy_control = None
        self.civet.connect = lambda: None
        self.pressure.show(self.root, lambda: None)
        self.root.update()

    def widgets(self, kind, parent=None):
        found = []
        for child in (parent or self.pressure.window).winfo_children():
            if child.winfo_class() == kind: found.append(child)
            found += self.widgets(kind, child)
        return found

    def test_vacuglide_tab_enables_the_curve(self):
        tabs = self.widgets('TNotebook')[0]
        titles = [tabs.tab(t, 'text') for t in tabs.tabs()]
        self.assertIn('VacuGlide speed', titles)
        frame = self.root.nametowidget(tabs.tabs()[titles.index('VacuGlide speed')])
        box = [c for c in self.widgets('TCheckbutton', frame) if 'VacuGlide' in c.cget('text')][0]
        box.invoke()
        [b for b in self.widgets('TButton') if b.cget('text') == 'Apply settings'][0].invoke()
        self.assertTrue(self.pressure.glide_enabled)
        self.assertFalse(self.pressure.enabled or self.pressure.stroke_enabled)
        self.civet.pressure = 35
        self.root.after(250, self.root.quit); self.root.mainloop()
        status = ' '.join(l.cget('text') for l in self.widgets('TLabel') if 'VacuGlide speed' in str(l.cget('text')))
        self.assertIn('VacuGlide speed', status)
