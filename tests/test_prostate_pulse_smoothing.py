"""Prostate ReStim must receive the same damped/enveloped C0, P0, P3 and P1
as Primary (timing variation and Howl pulse stay primary-only)."""
import math
import time
import tkinter as tk
import unittest
from contextlib import ExitStack
from unittest.mock import patch

from vector1a.app import VectorApp

DT = 0.02


class ProstatePulseSmoothingTests(unittest.TestCase):
    def setUp(self):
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
        self.primary = self.guards.enter_context(patch.object(self.app.restim, "send_primary"))
        self.prostate = self.guards.enter_context(
            patch.object(self.app.prostate_restim, "send_prostate"))
        for sender in (self.app.restim_sender, self.app.prostate_sender):
            self.guards.enter_context(patch.object(sender, "submit",
                                                   side_effect=lambda fn, **kw: fn()))
        self.t = time.monotonic()
        self.phase = 0.0

    def drive(self, seconds):
        engine = self.app.engine
        for _ in range(int(round(seconds / DT))):
            position = 0.1 + 0.8 * (0.5 - 0.5 * math.cos(self.phase))
            engine.receive_l0(position, 0, self.t)
            engine.step(self.t, self.t)
            self.phase += 2 * math.pi * DT
            self.t += DT

    def pulse_pairs(self):
        app = self.app
        app.lookahead.set(0.5)
        self.assertTrue(app.apply_config())
        app.resume()
        app.engine.rebase_input(0.1, self.t)
        self.drive(6.0)
        # Primary args[4:] = C0, P0, P3, P1; prostate args[3:] = C0, P0, P1, P3.
        primary = [tuple(c.args[4:8]) for c in self.primary.call_args_list[-100:]]
        prostate = [(c.args[3], c.args[4], c.args[6], c.args[5])
                    for c in self.prostate.call_args_list[-100:]]
        self.assertEqual(len(primary), len(prostate))
        return primary, prostate

    def assert_same(self, primary, prostate):
        for index, (p, q) in enumerate(zip(primary, prostate)):
            for axis, name in enumerate(("C0", "P0", "P3", "P1")):
                self.assertAlmostEqual(p[axis], q[axis], places=6,
                                       msg=f"{name} frame {index}: primary {p[axis]:.5f} "
                                           f"prostate {q[axis]:.5f}")

    def test_damping_reaches_prostate(self):
        for name in ("frequency", "pulse_frequency", "pulse_rise", "pulse_width"):
            getattr(self.app, f"{name}_damping").set(0.5)
        self.assert_same(*self.pulse_pairs())

    def test_envelopes_reach_prostate(self):
        for name in ("frequency", "pulse_frequency", "pulse_rise", "pulse_width"):
            getattr(self.app, f"{name}_envelope_enabled").set(True)
            getattr(self.app, f"{name}_envelope_attack").set(0.3)
            getattr(self.app, f"{name}_envelope_release").set(0.6)
        self.assert_same(*self.pulse_pairs())

    def test_plain_output_unchanged(self):
        self.assert_same(*self.pulse_pairs())


if __name__ == "__main__":
    unittest.main()
