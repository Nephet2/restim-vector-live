"""Tests specific to the simplified tabbed UI behaviors."""
import tkinter as tk
import unittest
from test_navigation import NavigationTests


class SimplifiedUITests(unittest.TestCase):
    destroy_root = NavigationTests.destroy_root
    setUp = NavigationTests.setUp
    tearDown = NavigationTests.tearDown
    descendants = NavigationTests.descendants

    def test_advanced_mode_hides_and_shows_advanced_frame(self):
        app = self.app
        app.select_area("Frequency")
        self.root.update()
        self.assertFalse(app.advanced_mode.get())
        self.assertFalse(app._advanced_frame.winfo_ismapped())
        self.assertTrue(app._advanced_notice.winfo_ismapped())

        app.advanced_mode.set(True)
        app._on_advanced_mode_changed()
        self.root.update()
        self.assertTrue(app._advanced_frame.winfo_ismapped())
        self.assertFalse(app._advanced_notice.winfo_ismapped())

    def test_non_blocking_validation_banner_on_live_edit(self):
        app = self.app
        app.root.setvar(app.rate._name, "")  # incomplete input while typing
        ok = app.applier.commit(save=False)
        self.root.update()
        self.assertFalse(ok)
        self.assertIn("Check setting:", app.validation_status.get())
        self.assertTrue(app._validation_banner.winfo_ismapped())

        app.rate.set(50)
        ok = app.applier.commit(save=False)
        self.root.update()
        self.assertTrue(ok)
        self.assertEqual(app.validation_status.get(), "")
        self.assertFalse(app._validation_banner.winfo_ismapped())

    def test_non_blocking_help_window_opens_and_switches_tabs(self):
        app = self.app
        app.show_setup_guide()
        self.root.update()
        self.assertIsNotNone(app._help_window)
        self.assertTrue(app._help_window.window.winfo_exists())
        self.assertEqual(app._help_window.notebook.index("current"), 0)

        app.show_volume_guide()
        self.root.update()
        self.assertEqual(app._help_window.notebook.index("current"), 1)
        app._help_window.window.destroy()

    def test_window_title_has_no_commissioning_suffix_and_no_dead_sections(self):
        self.assertNotIn("Commissioning", self.root.title())
        self.assertNotIn("Commissioning controls", self.app.sections)
        # Variety is a single unified panel, not a duplicate popup
        self.app.show_variety_window()
        self.root.update()
        self.assertTrue(self.app.advanced_mode.get())
        self.assertEqual(self.app.main_notebook.index("current"), 2)

    def test_selected_tab_is_visually_highlighted_and_clickable(self):
        app = self.app
        keys = list(app.tab_buttons)
        self.assertEqual(len(keys), 5)
        for idx, key in enumerate(keys):
            app.tab_buttons[key].invoke()
            self.root.update()
            self.assertEqual(app.main_notebook.index("current"), idx)
            for other_key, btn in app.tab_buttons.items():
                if other_key == key:
                    self.assertEqual(btn.cget("background"), "#1d4ed8")
                    self.assertEqual(btn.cget("foreground"), "#ffffff")
                else:
                    self.assertEqual(btn.cget("background"), "#e2e8f0")
                    self.assertEqual(btn.cget("foreground"), "#1e293b")
            self.assertLessEqual(
                app.tab_buttons[key].winfo_x() + app.tab_buttons[key].winfo_width(),
                app.tab_buttons[key].master.winfo_width() + 2,
            )

    def test_pulse_ratio_labels_lag_controls_and_help_tab(self):
        app = self.app
        app.select_area("Frequency")
        self.root.update()
        # Default Ratio=2 on C0 -> 50% Ramp / 50% Speed
        self.assertEqual(app._pulse_blend_labels[0].get(), "50% Ramp / 50% Speed")
        app.frequency_ratio.set(5)
        app.frequency_blend_source.set("Volume")
        self.root.update()
        self.assertEqual(app._pulse_blend_labels[0].get(), "80% Ramp / 20% Volume")

        # Lag (ms) spinboxes are directly present in the Pulse Channels card
        pulse_card = app.area_targets["Frequency"][1]
        spin_vars = {
            str(w.cget("textvariable"))
            for w in self.descendants(pulse_card)
            if w.winfo_class() == "TSpinbox"
        }
        for axis in ("frequency", "pulse_frequency", "pulse_rise", "pulse_width"):
            self.assertIn(str(getattr(app, f"{axis}_offset_ms")), spin_vars)

        # Pulse guide opens the dedicated Ratio & Lag help tab
        app.show_pulse_guide()
        self.root.update()
        self.assertEqual(app._help_window.notebook.index("current"), 4)
        app._help_window.window.destroy()

    def test_engine_custom_blend_sources_couple_parameters(self):
        from vector1a.engine import VectorEngine
        from vector1a.motion import MotionMode, MotionParameters

        samples = []
        engine = VectorEngine(samples.append, rate_hz=50, lookahead_seconds=0.1, clock=lambda: 0.0)
        engine.configure(
            rate_hz=50, lookahead_seconds=0.1, volume=0.8,
            mode=MotionMode.CIRCULAR, params=MotionParameters(),
            pulse_frequency_ratio=1.0,  # Ratio 1 -> 100% secondary driver
            pulse_frequency_min=0.0, pulse_frequency_max=1.0,
            pulse_frequency_blend_source="Inv L0",
            pulse_width_ratio=1.0,
            pulse_width_min=0.0, pulse_width_max=1.0,
            pulse_width_blend_source="Carrier (C0)",
            frequency_min=0.72, frequency_max=0.72,
        )
        engine.resume()
        engine.receive_l0(0.25, received_at=0.0)
        engine.step(0.0, 0.1)
        self.assertEqual(len(samples), 1)
        # Pulse width couples to Carrier (0.72); Pulse freq couples to Inv L0 (0.75) gated by ramp/rest
        self.assertAlmostEqual(samples[0].pulse_width, 0.72 * engine.volume_rest_level, places=4)
        self.assertAlmostEqual(samples[0].pulse_frequency, 0.75 * engine.volume_rest_level, places=4)

        with self.assertRaises(ValueError):
            engine.configure(
                rate_hz=50, lookahead_seconds=0.1, volume=0.8,
                mode=MotionMode.CIRCULAR, params=MotionParameters(),
                frequency_blend_source="InvalidDriver",
            )


if __name__ == "__main__":
    unittest.main()
