"""VacuGlide Funscript "full speed at" setting (2026-12-04; offline, no device).

Funscript speed is L0 velocity: a full 0-100 stroke in `full_speed_seconds` counts as 100%.
The default 1/6 s keeps the old behaviour; a slower setting lets ordinary scripts reach 100%."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from vector1a.vacuglide_control import VacuGlideControl
from vector1a.vacuglide_mfp import TimedL0
from tests.test_output_desk import VacuumOutput


def stroke_level(motion, seconds, distance=1.0):
    """Level after one timed move of `distance` (0..1) taking `seconds`."""
    motion.accept(True)
    motion.receive(0.0, 100, 10.0)
    motion.receive(distance, seconds * 1000, 10.0)
    return motion.level(10.0 + seconds / 2)


class FollowerTests(unittest.TestCase):
    def test_default_keeps_the_old_scale(self):
        self.assertAlmostEqual(TimedL0().full_speed_seconds, 1 / 6)
        self.assertAlmostEqual(stroke_level(TimedL0(), 1 / 6), 1.0)
        self.assertAlmostEqual(stroke_level(TimedL0(), 1 / 3), .5)

    def test_slower_full_speed_lets_an_ordinary_script_reach_full(self):
        motion = TimedL0()
        motion.set_full_speed(.3)
        self.assertAlmostEqual(stroke_level(motion, .3), 1.0)
        motion = TimedL0()
        motion.set_full_speed(.3)
        self.assertAlmostEqual(stroke_level(motion, .6), .5)
        motion = TimedL0()
        motion.set_full_speed(.3)
        self.assertAlmostEqual(stroke_level(motion, .15, distance=.5), 1.0)

    def test_full_speed_range_is_checked(self):
        motion = TimedL0()
        for bad in (.05, 1.5, float('nan')):
            with self.assertRaises(ValueError):
                motion.set_full_speed(bad)
        motion.set_full_speed(.1)
        motion.set_full_speed(1.0)


class FollowSettingsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / 'vacuglide-follow.json'

    def control(self):
        return VacuGlideControl(VacuumOutput(), lambda: None, clock=lambda: 10.0)

    def test_settings_are_saved_and_loaded(self):
        first = self.control()
        first.motion.set_full_speed(.35)
        first.motion.set_speed_window(.4)
        first.save_follow_settings(self.path)
        second = self.control()
        second.load_follow_settings(self.path)
        self.assertAlmostEqual(second.motion.full_speed_seconds, .35)
        self.assertAlmostEqual(second.motion.speed_window, .4)

    def test_missing_or_bad_file_keeps_defaults(self):
        control = self.control()
        control.load_follow_settings(self.path)
        self.assertAlmostEqual(control.motion.full_speed_seconds, 1 / 6)
        self.path.write_text(json.dumps({'full_speed_seconds': 9, 'averaging_seconds': 'x'}), encoding='utf-8')
        control.load_follow_settings(self.path)
        self.assertAlmostEqual(control.motion.full_speed_seconds, 1 / 6)
        self.assertAlmostEqual(control.motion.speed_window, TimedL0.DEFAULT_SPEED_WINDOW)

    def test_director_state_reports_full_speed(self):
        control = self.control()
        control.motion.set_full_speed(.3)
        self.assertAlmostEqual(control.director_state()['mfp_full_speed_seconds'], .3)



class EditorTests(unittest.TestCase):
    def test_slider_sets_saves_and_shows_full_speed(self):
        import tkinter as tk
        from unittest.mock import patch
        from vector1a.vacuglide_editor import Editor
        try:
            root = tk.Tk()
        except tk.TclError as exc:
            self.skipTest(f'no display: {exc}')
        root.withdraw()
        self.addCleanup(root.destroy)
        with TemporaryDirectory() as folder:
            path = Path(folder) / 'vacuglide-follow.json'
            with patch.object(VacuGlideControl, 'follow_settings_path', lambda self: path):
                editor = Editor(root, VacuumOutput())
                self.assertEqual(editor.full_speed_label.get(), '0.17 s')
                editor.full_speed_changed('0.3')
                self.assertAlmostEqual(editor.control.motion.full_speed_seconds, .3)
                self.assertEqual(editor.full_speed_label.get(), '0.30 s')
                self.assertAlmostEqual(json.loads(path.read_text(encoding='utf-8'))['full_speed_seconds'], .3)
                editor.averaging_changed('0.4')
                self.assertAlmostEqual(json.loads(path.read_text(encoding='utf-8'))['averaging_seconds'], .4)
                editor.window.destroy()


if __name__ == '__main__':
    unittest.main()
