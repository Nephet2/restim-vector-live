"""Variation presets: what they save, and what /v1/state reports after one is applied (2026-12-01).

Live faults in alpha95:
  * Boost near stroke reversal and Stroke-phase texture were saved in Texture presets only, and
    Damping / Envelope (added later) in no preset, so five Variation presets set up with those
    controls were saved identical.
  * /v1/state reported the first saved preset that matched (Still before Wild), so applying an
    identical later preset read back as a different label and Gwendolyn could not confirm it.
"""
import copy
import unittest
from unittest.mock import patch
from test_navigation import NavigationTests
from vector1a.app import ENVELOPE_SETTING_AXES, VectorApp

SAVE_SETTINGS = VectorApp._save_settings

REVERSAL = {"four_phase_reversal_emphasis": True, "four_phase_reversal_window": .55,
            "four_phase_reversal_strength": .35, "four_phase_stroke_phase_texture": True}
DAMPING = {"frequency_damping": 1.2, "pulse_frequency_damping": 3.5,
           "pulse_rise_damping": .8, "pulse_width_damping": 2.25}
ENVELOPE = {"pulse_width_envelope_enabled": True, "pulse_width_envelope_attack": .26,
            "pulse_width_envelope_release": .95, "pulse_width_envelope_jerk": 40.0,
            "pulse_width_envelope_advance": "none",
            "volume_envelope_enabled": True, "volume_envelope_attack": .2}


class VariationPresetTests(unittest.TestCase):
    setUp = NavigationTests.setUp
    tearDown = NavigationTests.tearDown
    descendants = NavigationTests.descendants

    def set_all(self, values):
        for name, value in values.items():
            getattr(self.app, name).set(value)

    def test_variation_fields_cover_reversal_stroke_phase_damping_and_envelope(self):
        fields = set(VectorApp.VARIATION_PROFILE_FIELDS)
        for name in (*REVERSAL, *DAMPING):
            self.assertIn(name, fields)
        for name, _axis in ENVELOPE_SETTING_AXES:
            for suffix in ("enabled", "attack", "release", "jerk", "advance"):
                self.assertIn(f"{name}_envelope_{suffix}", fields)

    def test_no_field_is_owned_by_both_texture_and_variation(self):
        # A shared field lets one kind's preset silently rewrite the other's, and then the other's
        # readback becomes Custom (Gwendolyn reports it as unconfirmed).
        self.assertFalse(set(VectorApp.VARIATION_PROFILE_FIELDS) & set(VectorApp.TEXTURE_PROFILE_FIELDS))

    def test_capture_save_reload_apply_restores_new_fields(self):
        app = self.app
        expected = {**REVERSAL, **DAMPING, **ENVELOPE}
        self.set_all(expected)
        app._capture_director_profile("variation", "Wild")
        captured = app._director_variation_profiles["Wild"]
        for name, value in expected.items():
            self.assertEqual(captured[name], value, name)
        with patch("vector1a.app.save_settings") as save:
            SAVE_SETTINGS(app)
        document = copy.deepcopy(save.call_args.args[0])
        app._director_variation_profiles.clear()
        with patch("vector1a.app.load_settings", return_value=document):
            app._load_settings()
        for name, value in expected.items():
            getattr(app, name).set(False if isinstance(value, bool) else
                                   ("ma+attack" if isinstance(value, str) else 0.0))
        app._apply_director_profile("variation", "Wild")
        for name, value in expected.items():
            self.assertEqual(getattr(app, name).get(), value, name)
        self.assertEqual(app._active_director_profile("variation"), "Wild")

    def test_presets_differing_only_in_damping_and_envelope_read_back_correctly(self):
        app = self.app
        self.set_all({"frequency_damping": 2.8, "pulse_width_envelope_enabled": False})
        app._capture_director_profile("variation", "Still")
        self.set_all({"frequency_damping": .1, "pulse_width_envelope_enabled": True})
        app._capture_director_profile("variation", "Wild")
        app._apply_director_profile("variation", "Still")
        self.assertEqual(app._active_director_profile("variation"), "Still")
        app._apply_director_profile("variation", "Wild")
        self.assertEqual(app._active_director_profile("variation"), "Wild")

    def test_identical_presets_read_back_as_the_one_applied(self):
        # The user's alpha95 presets (2026-12-01) are five identical copies: the applied label must
        # still be reported, not the first match in Still..Wild order.
        app = self.app
        for label in ("Still", "Normal", "Wild"):
            app._capture_director_profile("variation", label)
        for label in ("Wild", "Normal", "Still"):
            app._apply_director_profile("variation", label)
            self.assertEqual(app._active_director_profile("variation"), label)

    def test_manual_edit_after_apply_reads_back_as_custom_or_true_match(self):
        app = self.app
        self.set_all({"frequency_damping": 2.8})
        app._capture_director_profile("variation", "Still")
        self.set_all({"frequency_damping": .1})
        app._capture_director_profile("variation", "Wild")
        app._apply_director_profile("variation", "Wild")
        app.frequency_damping.set(2.8)  # hand-edited back to Still's value
        self.assertEqual(app._active_director_profile("variation"), "Still")
        app.frequency_damping.set(1.0)
        self.assertEqual(app._active_director_profile("variation"), "Custom")

    def test_old_texture_preset_no_longer_rewrites_variation_owned_controls(self):
        app = self.app
        app._director_texture_profiles["Normal"] = {"pulse_width_min": .32,
            "four_phase_reversal_emphasis": False, "four_phase_stroke_phase_texture": False}
        self.set_all(REVERSAL)
        app._capture_director_profile("variation", "Lively")
        app._apply_director_profile("texture", "Normal")
        self.assertEqual(app.pulse_width_min.get(), .32)
        self.assertTrue(app.four_phase_reversal_emphasis.get())
        self.assertTrue(app.four_phase_stroke_phase_texture.get())
        self.assertEqual(app._active_director_profile("variation"), "Lively")
        self.assertEqual(app._active_director_profile("texture"), "Normal")

    def test_old_variation_preset_without_new_fields_leaves_them_alone(self):
        app = self.app
        app._director_variation_profiles["Subtle"] = {"jitter_enabled": True}
        self.set_all(DAMPING)
        app._apply_director_profile("variation", "Subtle")
        for name, value in DAMPING.items():
            self.assertEqual(getattr(app, name).get(), value, name)
        self.assertTrue(app.jitter_enabled.get())


if __name__ == "__main__":
    unittest.main()
