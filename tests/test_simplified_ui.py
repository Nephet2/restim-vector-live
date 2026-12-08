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

    def test_pulse_symphony_mixer_labels_acyclic_sources_and_layout(self):
        from vector1a.engine import PRIMARY_PULSE_AXES, PULSE_CHANNEL_SOURCES

        app = self.app
        app.select_area("Frequency")
        self.root.update()

        # Default C0: 50% Ramp level / 50% Speed
        self.assertEqual(app._pulse_blend_labels[0].get(), "50% Ramp level / 50% Speed")
        app.frequency_primary_source.set("Volume")
        app.frequency_primary_invert.set(True)
        app.frequency_secondary_source.set("Alpha")
        app.frequency_secondary_invert.set(True)
        app.frequency_mix_percent.set(20)
        app.frequency_offset_ms.set(80)
        self.root.update()
        self.assertEqual(app._pulse_blend_labels[0].get(), "80% Inv Volume / 20% Inv Alpha (+80 ms)")

        # Combobox source lists are strictly downstream-only (no self-reference or cycles)
        pulse_card = app.area_targets["Frequency"][1]
        combos = [w for w in self.descendants(pulse_card) if w.winfo_class() == "TCombobox"]
        for axis in PRIMARY_PULSE_AXES:
            allowed = set(PULSE_CHANNEL_SOURCES[axis])
            matching = [
                set(cb.cget("values"))
                for cb in combos
                if str(cb.cget("textvariable")) in (
                    str(getattr(app, f"{axis}_primary_source")),
                    str(getattr(app, f"{axis}_secondary_source")),
                )
            ]
            self.assertEqual(len(matching), 2)
            for values in matching:
                self.assertEqual(values, allowed)

        self.assertNotIn("Carrier (C0)", PULSE_CHANNEL_SOURCES["frequency"])
        self.assertNotIn("Pulse freq (P0)", PULSE_CHANNEL_SOURCES["pulse_frequency"])
        self.assertNotIn("Pulse rise (P3)", PULSE_CHANNEL_SOURCES["pulse_rise"])

        # Lag (ms) and Sec Mix % spinboxes exist inside the Pulse Channels card
        spin_vars = {
            str(w.cget("textvariable"))
            for w in self.descendants(pulse_card)
            if w.winfo_class() == "TSpinbox"
        }
        for axis in PRIMARY_PULSE_AXES:
            self.assertIn(str(getattr(app, f"{axis}_offset_ms")), spin_vars)
            self.assertIn(str(getattr(app, f"{axis}_mix_percent")), spin_vars)

        # Symphony preset applies roles, inversions, mix %, and staggered lags
        app.apply_pulse_symphony_preset("Contrary Motion")
        self.root.update()
        self.assertEqual(app.pulse_rise_primary_source.get(), "Speed")
        self.assertTrue(app.pulse_rise_primary_invert.get())
        self.assertEqual(app.pulse_rise_secondary_source.get(), "Volume")
        self.assertTrue(app.pulse_rise_secondary_invert.get())
        self.assertEqual(app.pulse_rise_mix_percent.get(), 35.0)
        self.assertEqual(app.pulse_rise_offset_ms.get(), 60.0)

        # Fits cleanly at both 980x720 and 1360x900
        for size in ("980x720", "1360x900"):
            self.root.geometry(size)
            app.select_area("Frequency")
            self.root.update_idletasks()
            self.root.update()
            for widget in pulse_card.winfo_children():
                with self.subTest(size=size, widget=widget.winfo_class()):
                    self.assertLessEqual(widget.winfo_x() + widget.winfo_width(), pulse_card.winfo_width() + 2)

        # Guide opens the Symphony Mix & Lag help tab
        app.show_pulse_guide()
        self.root.update()
        self.assertEqual(app._help_window.notebook.index("current"), 4)
        app._help_window.window.destroy()

    def test_engine_symphony_mixer_full_range_invert_and_acyclic_validation(self):
        from vector1a.engine import VectorEngine
        from vector1a.motion import MotionMode, MotionParameters

        samples = []
        engine = VectorEngine(samples.append, rate_hz=50, lookahead_seconds=0.1, clock=lambda: 0.0)
        engine.configure(
            rate_hz=50, lookahead_seconds=0.1, volume=0.8,
            mode=MotionMode.CIRCULAR, params=MotionParameters(),
            frequency_min=0.72, frequency_max=0.72,
            # 0% mix -> 100% Primary (inverted L0 position = 0.75)
            pulse_frequency_primary_source="L0 position",
            pulse_frequency_primary_invert=True,
            pulse_frequency_secondary_source="Carrier (C0)",
            pulse_frequency_mix_percent=0.0,
            pulse_frequency_min=0.0, pulse_frequency_max=1.0,
            # 20% mix -> 80% Primary (Inv Speed: 1.0 - 1.0 = 0.0) / 20% Secondary (Carrier C0 = 0.72)
            pulse_width_primary_source="Speed",
            pulse_width_primary_invert=True,
            pulse_width_secondary_source="Carrier (C0)",
            pulse_width_secondary_invert=False,
            pulse_width_mix_percent=20.0,
            pulse_width_min=0.0, pulse_width_max=1.0,
        )
        engine.resume()
        engine.receive_l0(0.25, received_at=0.0)
        engine.step(0.0, 0.1)
        self.assertEqual(len(samples), 1)
        self.assertAlmostEqual(samples[0].pulse_frequency, 0.75 * engine.volume_rest_level, places=4)
        self.assertAlmostEqual(samples[0].pulse_width, (0.20 * 0.72) * engine.volume_rest_level, places=4)

        # Reject self-reference and downstream cycles on both Primary and Secondary
        for bad_kwargs in (
            {"frequency_blend_source": "InvalidDriver"},
            {"frequency_secondary_source": "Carrier (C0)"},
            {"pulse_frequency_primary_source": "Pulse freq (P0)"},
            {"pulse_frequency_secondary_source": "Pulse rise (P3)"},
            {"pulse_rise_secondary_source": "Pulse rise (P3)"},
        ):
            with self.subTest(bad_kwargs=bad_kwargs):
                with self.assertRaises(ValueError):
                    engine.configure(
                        rate_hz=50, lookahead_seconds=0.1, volume=0.8,
                        mode=MotionMode.CIRCULAR, params=MotionParameters(),
                        **bad_kwargs,
                    )

    def test_director_semantic_includes_symphony_mix_and_spatial_profiles(self):
        from vector1a.director import DirectorBridge, DirectorRequest

        app = self.app
        app.select_area("Semantic profiles")
        self.root.update()

        sem_card = app.area_targets["Semantic profiles"][1]
        frame_titles = [
            str(w.cget("text"))
            for w in self.descendants(sem_card)
            if w.winfo_class() == "TLabelframe"
        ]
        self.assertIn("Symphony Mix Profiles", frame_titles)
        self.assertIn("Primary, Top & Bottom Spatial (Director)", frame_titles)
        for name in app.SYMPHONY_MIX_PROFILE_NAMES:
            self.assertEqual(app._director_symphony_mix_status_vars[name].get(), "Saved")

        # Capabilities & /v1/semantic/symphony-mix endpoint expose and switch presets cleanly
        caps = app._director_capabilities()["commands"]["semantic"]
        self.assertEqual(caps["symphony_mix"]["endpoint"], "/v1/semantic/symphony-mix")
        self.assertEqual(caps["symphony_mix"]["all_labels"], list(app.SYMPHONY_MIX_PROFILE_NAMES))

        app.director_bridge = DirectorBridge()
        req = DirectorRequest("POST", "/v1/semantic/symphony-mix", {"symphony_mix": "Contrary Motion"})
        app.director_bridge._requests.put(req)
        app._drain_director_requests()
        self.assertEqual(req.status, 200)
        self.assertEqual(req.response, {"ok": True, "symphony_mix": "Contrary Motion"})
        self.assertEqual(app._director_state()["semantic"]["symphony_mix"], "Contrary Motion")
        self.assertEqual(app.pulse_rise_offset_ms.get(), 60.0)

        # Unknown symphony mix returns 400
        bad = DirectorRequest("POST", "/v1/semantic/symphony-mix", {"symphony_mix": "NonExistent"})
        app.director_bridge._requests.put(bad)
        app._drain_director_requests()
        self.assertEqual(bad.status, 400)

        # Capture customizes a symphony profile slot without breaking matching
        app.pulse_rise_offset_ms.set(140.0)
        app.apply_config(interactive=False)
        self.assertEqual(app._director_state()["semantic"]["symphony_mix"], "Custom")
        # Editing away from preset clears active Apply button highlight
        self.assertEqual(app._director_apply_buttons[("symphony_mix", "Contrary Motion")].cget("relief"), "raised")
        app._capture_director_profile("symphony_mix", "Contrary Motion")
        self.assertEqual(app._director_state()["semantic"]["symphony_mix"], "Contrary Motion")
        self.assertEqual(app._director_apply_buttons[("symphony_mix", "Contrary Motion")].cget("relief"), "sunken")
        self.assertEqual(app._director_apply_buttons[("symphony_mix", "Balanced Classic")].cget("relief"), "raised")

        # Switching Symphony Mix presets must keep pulse card block size stable
        app.root.geometry("1360x1000")
        app.select_area("Frequency")
        app.root.update_idletasks()
        pulse_card = app.frequency_bar.master
        sizes = []
        for preset in app.SYMPHONY_MIX_PROFILE_NAMES:
            app.apply_pulse_symphony_preset(preset)
            app.root.update_idletasks()
            sizes.append((pulse_card.winfo_reqwidth(), pulse_card.winfo_reqheight()))
        self.assertEqual(len(set(sizes)), 1, f"Pulse card size changed across presets: {sizes}")


if __name__ == "__main__":
    unittest.main()
