"""Bottom Focus as a rim arc for Prostate modes 1-4, and Prostate L0 reversal."""
import math
import tkinter as tk
import unittest
from contextlib import ExitStack
from unittest.mock import patch

from vector1a.engine import VectorEngine
from vector1a.focus import BottomFocusTransition, apply_bottom_focus_arc, bottom_focus_arc
from vector1a.motion import MotionMode, MotionParameters

DT = 0.02
PARAMS = MotionParameters(0.15, 90.0, 0.0)


def clock_angle(alpha, beta):
    """Screen angle in degrees (0 = 3 o'clock, 90 = 12 o'clock) as ReStim draws it."""
    return math.degrees(math.atan2(alpha - .5, -(beta - .5))) % 360


def drive(primary_mode, prostate_mode=None, reverse=False, mirror_input=False, seconds=8.0):
    now, released = [0.0], []
    engine = VectorEngine(released.append, rate_hz=50, lookahead_seconds=1.0,
                          clock=lambda: now[0])
    engine.configure(rate_hz=50, lookahead_seconds=1.0, volume=0.7, mode=primary_mode,
                     params=PARAMS, prostate_mode=prostate_mode, prostate_reverse=reverse)
    engine.resume()
    phase = 0.0
    for index in range(int(round(seconds / DT))):
        t = index * DT
        now[0] = t
        phase += 2.0 * math.pi * 0.8 * DT
        position = 0.1 + 0.8 * (0.5 - 0.5 * math.cos(phase))
        if mirror_input:
            position = 1.0 - position
        if index == 0:
            engine.rebase_input(position, t)
        engine.receive_l0(position, 0, t)
        engine.step(t, t)
    return [s for s in released if s.calculated_at >= 3.0]


class FocusArcMathTests(unittest.TestCase):
    def test_arcs_match_agreed_clock_positions(self):
        # (centre degrees, half width degrees, amount)
        self.assertEqual(bottom_focus_arc("Perineum Focus"), (315.0, 45.0, 1.0))
        self.assertEqual(bottom_focus_arc("Anal Focus"), (225.0, 45.0, 1.0))
        self.assertEqual(bottom_focus_arc("Prostate Focus"), (90.0, 45.0, 1.0))
        self.assertEqual(bottom_focus_arc("Bottom Sweep")[2], 0.0)
        self.assertEqual(bottom_focus_arc("Bottom Full")[2], 0.0)

    def test_perineum_runs_six_to_three_oclock(self):
        arc = bottom_focus_arc("Perineum Focus")
        a, b = apply_bottom_focus_arc(.5, .5, (0.0, 0.4), arc, strength=1.0)
        self.assertAlmostEqual(clock_angle(a, b), 270.0, places=6)
        self.assertAlmostEqual(math.hypot(a - .5, b - .5), 0.4, places=6)
        a, b = apply_bottom_focus_arc(.5, .5, (1.0, 0.4), arc, strength=1.0)
        self.assertAlmostEqual(clock_angle(a, b) % 360, 0.0, places=6)

    def test_zero_strength_or_full_keeps_mode_path(self):
        arc = bottom_focus_arc("Perineum Focus")
        self.assertEqual(apply_bottom_focus_arc(.8, .3, (.5, .4), arc, strength=0.0), (.8, .3))
        full = bottom_focus_arc("Bottom Full")
        self.assertEqual(apply_bottom_focus_arc(.8, .3, (.5, .4), full, strength=1.0), (.8, .3))

    def test_focus_change_fades_arc(self):
        transition = BottomFocusTransition("Bottom Full", now=0.0)
        transition.select("Perineum Focus", duration=1.0, now=0.0)
        self.assertEqual(transition.arc(now=0.0)[2], 0.0)
        self.assertAlmostEqual(transition.arc(now=0.5)[2], 0.5)
        self.assertEqual(transition.arc(now=1.0), (315.0, 45.0, 1.0))


class EngineSweepTests(unittest.TestCase):
    def test_classic_has_no_sweep(self):
        self.assertTrue(all(s.prostate_sweep is None for s in drive(MotionMode.CIRCULAR)))

    def test_modes_report_sweep_and_radius(self):
        for mode in MotionMode:
            with self.subTest(mode=mode.value):
                samples = drive(MotionMode.CIRCULAR, mode)
                sweeps = [s.prostate_sweep for s in samples]
                self.assertTrue(all(sw is not None for sw in sweeps))
                positions = [sw[0] for sw in sweeps]
                self.assertLess(min(positions), 0.15)
                self.assertGreater(max(positions), 0.85)
                if mode is MotionMode.RESTIM_ORIGINAL:
                    # Full 0.1-0.9 strokes reach radius 0.4, as Primary Mode 4 does.
                    self.assertAlmostEqual(max(sw[1] for sw in sweeps), 0.4, places=2)


class ProstateReverseTests(unittest.TestCase):
    def assert_same(self, left, right):
        self.assertEqual(len(left), len(right))
        for index, (l, r) in enumerate(zip(left, right)):
            self.assertAlmostEqual(l.alpha_prostate, r.alpha_prostate, places=9, msg=f"alpha {index}")
            self.assertAlmostEqual(l.beta_prostate, r.beta_prostate, places=9, msg=f"beta {index}")

    def test_reverse_equals_mirrored_input(self):
        for mode in (None, *MotionMode):
            with self.subTest(mode=getattr(mode, "value", "Classic")):
                reversed_ = drive(MotionMode.CIRCULAR, mode, reverse=True)
                mirrored = drive(MotionMode.CIRCULAR, mode, mirror_input=True)
                self.assert_same(reversed_, mirrored)

    def test_reverse_leaves_primary_alone(self):
        plain = drive(MotionMode.CIRCULAR, MotionMode.CIRCULAR)
        reversed_ = drive(MotionMode.CIRCULAR, MotionMode.CIRCULAR, reverse=True)
        for p, r in zip(plain, reversed_):
            self.assertEqual((p.alpha, p.beta), (r.alpha, r.beta))


class ProstateArcAppTests(unittest.TestCase):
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
        self.prostate = self.guards.enter_context(
            patch.object(self.app.prostate_restim, "send_prostate"))
        self.guards.enter_context(patch.object(self.app.restim, "send_primary"))
        for sender in (self.app.restim_sender, self.app.prostate_sender):
            self.guards.enter_context(patch.object(sender, "submit",
                                                   side_effect=lambda fn, **kw: fn()))

    def test_reverse_setting_saved_and_applied(self):
        self.assertIn("prostate_reverse", self.app.SETTINGS_FIELDS)
        self.assertFalse(self.app.prostate_reverse.get())
        self.app.prostate_reverse.set(True)
        self.assertTrue(self.app.apply_config())
        self.assertTrue(self.app.engine.prostate_reverse)

    def test_mode_2_perineum_stays_in_lower_right_arc(self):
        import time
        app = self.app
        app.director_bottom_focus.set("Perineum Focus")
        app.bottom_focus_strength.set(1.0)
        app.prostate_mode.set(MotionMode.TOP_LEFT_BOTTOM_RIGHT.value)
        app.lookahead.set(0.5)
        self.assertTrue(app.apply_config())
        app.resume()
        t = time.monotonic() + 5.0   # past the 1 s focus fade
        app.engine.rebase_input(0.1, t)
        phase = 0.0
        for _ in range(300):
            position = 0.1 + 0.8 * (0.5 - 0.5 * math.cos(phase))
            app.engine.receive_l0(position, 0, t)
            app.engine.step(t, t)
            phase += 2 * math.pi * 0.8 * DT
            t += DT
        sent = [(c.args[0], c.args[1]) for c in self.prostate.call_args_list[-150:]]
        angles = [clock_angle(a, b) for a, b in sent if math.hypot(a - .5, b - .5) > 0.05]
        self.assertTrue(angles)
        self.assertTrue(all(angle >= 269.0 or angle <= 1.0 for angle in angles),
                        f"outside 6-3 o'clock: {[round(x) for x in angles if 1 < x < 269][:8]}")


if __name__ == "__main__":
    unittest.main()
