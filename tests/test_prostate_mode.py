"""Prostate controls can use Primary motion modes 1-4 or the classic prostate path."""
import math
import tkinter as tk
import unittest
from contextlib import ExitStack
from unittest.mock import patch

from vector1a.engine import VectorEngine
from vector1a.motion import MotionMode, MotionParameters

DT = 0.02
PARAMS = MotionParameters(0.15, 90.0, 0.0)


def drive(primary_mode, prostate_mode=None, seconds=8.0):
    now, released = [0.0], []
    engine = VectorEngine(released.append, rate_hz=50, lookahead_seconds=1.0,
                          clock=lambda: now[0])
    kwargs = {} if prostate_mode is None else {"prostate_mode": prostate_mode}
    engine.configure(rate_hz=50, lookahead_seconds=1.0, volume=0.7,
                     mode=primary_mode, params=PARAMS, **kwargs)
    engine.resume()
    phase = 0.0
    for index in range(int(round(seconds / DT))):
        t = index * DT
        now[0] = t
        phase += 2.0 * math.pi * 0.8 * DT
        position = 0.1 + 0.8 * (0.5 - 0.5 * math.cos(phase))
        if index == 0:
            engine.rebase_input(position, t)
        engine.receive_l0(position, 0, t)
        engine.step(t, t)
    return [s for s in released if s.calculated_at >= 3.0]


class ProstateModeEngineTests(unittest.TestCase):
    def assert_paths_equal(self, expected, actual):
        self.assertEqual(len(expected), len(actual))
        for index, (e, a) in enumerate(zip(expected, actual)):
            self.assertAlmostEqual(e[0], a[0], places=9, msg=f"alpha frame {index}")
            self.assertAlmostEqual(e[1], a[1], places=9, msg=f"beta frame {index}")

    def test_classic_is_default_and_unchanged(self):
        default = drive(MotionMode.RESTIM_ORIGINAL)
        classic = drive(MotionMode.RESTIM_ORIGINAL, None)
        self.assert_paths_equal([(s.alpha_prostate, s.beta_prostate) for s in default],
                                [(s.alpha_prostate, s.beta_prostate) for s in classic])
        # The classic tear stays narrow: side arc depth 0.25 x half-stroke 0.4.
        self.assertLess(max(abs(s.beta_prostate - .5) for s in default), 0.11)

    def test_each_mode_matches_primary_in_that_mode(self):
        for mode in MotionMode:
            with self.subTest(mode=mode.value):
                reference = drive(mode)
                other = (MotionMode.CIRCULAR if mode is not MotionMode.CIRCULAR
                         else MotionMode.RESTIM_ORIGINAL)
                prostate = drive(other, mode)
                self.assert_paths_equal([(s.alpha, s.beta) for s in reference],
                                        [(s.alpha_prostate, s.beta_prostate) for s in prostate])

    def test_mode_4_prostate_draws_full_arcs(self):
        samples = drive(MotionMode.CIRCULAR, MotionMode.RESTIM_ORIGINAL)
        self.assertGreater(max(abs(s.beta_prostate - .5) for s in samples), 0.35)


class ProstateModeAppTests(unittest.TestCase):
    def setUp(self):
        from vector1a.app import VectorApp
        self.root = tk.Tk()
        self.guards = ExitStack()
        self.addCleanup(self.guards.close)
        for target in ("vector1a.app.XInputController.start",
                       "vector1a.app.VectorEngine.start",
                       "vector1a.app.FunscriptTimeline.request_media_poll",
                       "vector1a.app.save_settings"):
            self.guards.enter_context(patch(target))
        self.guards.enter_context(patch.object(self.root, "after", return_value="disabled"))
        self.guards.enter_context(patch("vector1a.app.load_settings", return_value={}))
        self.guards.enter_context(patch("vector1a.app.messagebox.showerror"))
        self.app = VectorApp(self.root)
        self.addCleanup(self.app.close)

    def test_default_is_classic(self):
        self.assertEqual(self.app.prostate_mode.get(), "Classic prostate")
        self.assertTrue(self.app.apply_config())
        self.assertIsNone(self.app.engine.prostate_mode)

    def test_selected_mode_reaches_engine_and_is_saved(self):
        self.app.prostate_mode.set(MotionMode.CIRCULAR.value)
        self.assertTrue(self.app.apply_config())
        self.assertIs(self.app.engine.prostate_mode, MotionMode.CIRCULAR)
        self.assertIn("prostate_mode", self.app.SETTINGS_FIELDS)

    def test_status_reports_prostate_mode(self):
        self.app.prostate_mode.set(MotionMode.RESTIM_ORIGINAL.value)
        self.assertTrue(self.app.apply_config())
        self.assertIn("ReStim Original", self.app.prostate_mode_status.get())


if __name__ == "__main__":
    unittest.main()
