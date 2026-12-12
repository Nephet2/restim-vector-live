"""Velvet Drift and Kinetic Pulse (ported from Signal Lab) are valid, offered and apply."""
import unittest

from vector1a.engine import PRIMARY_PULSE_AXES, PULSE_CHANNEL_SOURCES, PULSE_SYMPHONY_PRESETS

NEW_MIXES = ("Velvet Drift", "Kinetic Pulse")


class SignalLabMixTests(unittest.TestCase):
    def test_every_mix_uses_allowed_downstream_sources(self):
        for name, spec in PULSE_SYMPHONY_PRESETS.items():
            self.assertEqual(set(spec), set(PRIMARY_PULSE_AXES), name)
            for axis, (p_src, p_inv, s_src, s_inv, mix, lag) in spec.items():
                self.assertIn(p_src, PULSE_CHANNEL_SOURCES[axis], (name, axis))
                self.assertIn(s_src, PULSE_CHANNEL_SOURCES[axis], (name, axis))
                self.assertIsInstance(p_inv, bool)
                self.assertIsInstance(s_inv, bool)
                self.assertTrue(0.0 <= mix <= 100.0)
                self.assertTrue(-500.0 <= lag <= 500.0)

    def test_new_mixes_are_present(self):
        for name in NEW_MIXES:
            self.assertIn(name, PULSE_SYMPHONY_PRESETS)


class SignalLabMixAppTests(unittest.TestCase):
    from test_prostate_pulse_smoothing import ProstatePulseSmoothingTests as _Base
    setUp = _Base.setUp

    def test_new_mixes_apply_to_the_channel_settings(self):
        for name in NEW_MIXES:
            self.app.apply_pulse_symphony_preset(name)
            self.assertEqual(self.app.pulse_symphony_preset.get(), name)
            for axis, (p_src, p_inv, s_src, s_inv, mix, lag) in PULSE_SYMPHONY_PRESETS[name].items():
                self.assertEqual(getattr(self.app, f"{axis}_primary_source").get(), p_src)
                self.assertEqual(bool(getattr(self.app, f"{axis}_primary_invert").get()), p_inv)
                self.assertEqual(getattr(self.app, f"{axis}_secondary_source").get(), s_src)
                self.assertEqual(bool(getattr(self.app, f"{axis}_secondary_invert").get()), s_inv)
                self.assertAlmostEqual(float(getattr(self.app, f"{axis}_mix_percent").get()), mix)
                self.assertAlmostEqual(float(getattr(self.app, f"{axis}_offset_ms").get()), lag)
            self.assertTrue(self.app.apply_config(), name)

    def test_new_mixes_are_director_profiles(self):
        for name in NEW_MIXES:
            self.assertIn(name, self.app._director_symphony_mix_profiles)


if __name__ == "__main__":
    unittest.main()
