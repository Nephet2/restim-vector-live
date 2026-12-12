"""Prostate Harmony Style: Unison leaves Prostate = Primary; styles stay in range."""
import itertools
import unittest.mock
import unittest

from vector1a.prostate_harmony import (
    DEFAULT_HARMONY_LABEL, HARMONY_STYLES, UNISON_KEY, apply_harmony, resolve_harmony)

RANGES = ((0.0, 1.0), (0.40, 0.95), (0.0, 1.0), (0.10, 1.0))


class HarmonyMathTests(unittest.TestCase):
    def test_default_is_unison_and_unknown_names_fall_back(self):
        self.assertEqual(resolve_harmony(DEFAULT_HARMONY_LABEL).key, UNISON_KEY)
        self.assertEqual(resolve_harmony("no such style").key, UNISON_KEY)
        self.assertEqual(resolve_harmony(None).key, UNISON_KEY)
        self.assertEqual(resolve_harmony("deep_undertow").key, "deep_undertow")

    def test_unison_returns_values_untouched(self):
        values = (0.3, 0.7, 0.2, 0.5)
        self.assertEqual(apply_harmony(values, resolve_harmony("unison"), RANGES), values)

    def test_every_style_stays_inside_the_ranges(self):
        grid = (0.0, 0.05, 0.4, 0.5, 0.9, 0.95, 1.0)
        for style in HARMONY_STYLES:
            for combo in itertools.product(grid, repeat=4):
                values = tuple(min(hi, max(lo, v)) for v, (lo, hi) in zip(combo, RANGES))
                out = apply_harmony(values, style, RANGES)
                for v, (lo, hi) in zip(out, RANGES):
                    self.assertTrue(lo <= v <= hi, (style.key, values, out))

    def test_interval_folds_down_at_the_top(self):
        bright = resolve_harmony("bright_counterpoint")
        c0 = apply_harmony((0.95, 0.6, 0.5, 0.5), bright, RANGES)[0]
        self.assertAlmostEqual(c0, 0.85)
        c0 = apply_harmony((0.5, 0.6, 0.5, 0.5), bright, RANGES)[0]
        self.assertAlmostEqual(c0, 0.60)

    def test_pulse_ratio_measured_from_range_floor_and_folds(self):
        deep = resolve_harmony("deep_undertow")
        p0 = apply_harmony((0.5, 0.90, 0.5, 0.5), deep, RANGES)[1]
        self.assertAlmostEqual(p0, 0.40 + 0.50 * 0.6)
        bright = resolve_harmony("bright_counterpoint")
        p0 = apply_harmony((0.5, 0.90, 0.5, 0.5), bright, RANGES)[1]
        self.assertAlmostEqual(p0, 0.40 + 0.50 / 1.25)

    def test_contrary_motion_moves_against_primary(self):
        contrary = resolve_harmony("contrary_motion")
        low = apply_harmony((0.2, 0.6, 0.5, 0.5), contrary, RANGES)[0]
        high = apply_harmony((0.8, 0.6, 0.5, 0.5), contrary, RANGES)[0]
        self.assertGreater(low, high)


class HarmonyOutputTests(unittest.TestCase):
    """Through the real app: Unison keeps the existing Prostate = Primary contract."""

    from test_prostate_pulse_smoothing import ProstatePulseSmoothingTests as _Base
    setUp = _Base.setUp
    drive = _Base.drive
    pulse_pairs = _Base.pulse_pairs

    @property
    def case(self):
        return self

    def test_unison_is_the_default_and_matches_primary(self):
        self.assertEqual(self.app.prostate_harmony_style.get(), DEFAULT_HARMONY_LABEL)
        self.assertEqual(self.app._output_config.prostate_harmony_style, DEFAULT_HARMONY_LABEL)
        primary, prostate = self.case.pulse_pairs()
        for p, q in zip(primary, prostate):
            for a, b in zip(p, q):
                self.assertAlmostEqual(a, b, places=6)

    def test_a_style_changes_prostate_but_not_primary(self):
        self.app.prostate_harmony_style.set(resolve_harmony("bright_counterpoint").label)
        self.assertEqual(self.app._output_config.prostate_harmony_style,
                         resolve_harmony("bright_counterpoint").label)
        primary, prostate = self.case.pulse_pairs()
        self.assertTrue(any(abs(p[0] - q[0]) > 0.05 for p, q in zip(primary, prostate)))
        ranges = self.app.engine.pulse_command_ranges()
        for q in prostate:
            for v, (lo, hi) in zip(q, ranges):
                self.assertTrue(lo - 1e-9 <= v <= hi + 1e-9)


if __name__ == "__main__":
    unittest.main()


class HarmonyDirectorTests(unittest.TestCase):
    """Gwendolyn/automation path: capabilities, state and POST /v1/semantic/prostate-harmony."""

    from test_prostate_pulse_smoothing import ProstatePulseSmoothingTests as _Base
    setUp = _Base.setUp

    def post(self, body):
        from vector1a.director import DirectorBridge, DirectorRequest
        if not isinstance(getattr(self.app, "director_bridge", None), DirectorBridge):
            self.app.director_bridge = DirectorBridge()
        req = DirectorRequest("POST", "/v1/semantic/prostate-harmony", body)
        self.app.director_bridge._requests.put(req)
        self.app._drain_director_requests()
        return req

    def test_capabilities_and_state_report_harmony(self):
        from vector1a.prostate_harmony import HARMONY_LABELS
        caps = self.app._director_capabilities()["commands"]["semantic"]["prostate_harmony"]
        self.assertEqual(caps["endpoint"], "/v1/semantic/prostate-harmony")
        self.assertEqual(caps["all_labels"], list(HARMONY_LABELS))
        self.assertEqual(self.app._director_state()["semantic"]["prostate_harmony"], DEFAULT_HARMONY_LABEL)

    def test_post_sets_style_by_label_or_key(self):
        with unittest.mock.patch.object(self.app, "_save_settings") as save:
            req = self.post({"prostate_harmony": "Deep Undertow"})
            self.assertEqual((req.status, req.response), (200, {"ok": True, "prostate_harmony": "Deep Undertow"}))
            self.assertEqual(self.app._output_config.prostate_harmony_style, "Deep Undertow")
            req = self.post({"prostate_harmony": "contrary_motion"})
            self.assertEqual(req.status, 200)
            self.assertEqual(self.app._director_state()["semantic"]["prostate_harmony"], "Contrary Motion")
            req = self.post({"prostate_harmony": "unison"})
            self.assertEqual(self.app.prostate_harmony_style.get(), DEFAULT_HARMONY_LABEL)
            self.assertEqual(save.call_count, 3)

    def test_unknown_label_is_refused_and_changes_nothing(self):
        self.app.prostate_harmony_style.set("Warm Interval")
        for body in ({"prostate_harmony": "Loud"}, {}):
            req = self.post(body)
            self.assertEqual(req.status, 400)
        self.assertEqual(self.app.prostate_harmony_style.get(), "Warm Interval")

    def test_director_server_allows_the_path(self):
        import inspect
        from vector1a import director
        self.assertIn("/v1/semantic/prostate-harmony", inspect.getsource(director))

    def test_automation_tab_has_harmony_dropdown(self):
        from tkinter import ttk
        sem_card = self.app.area_targets["Semantic profiles"][1]

        def walk(w):
            yield w
            for c in w.winfo_children():
                yield from walk(c)
        boxes = [w for w in walk(sem_card) if isinstance(w, ttk.Combobox)
                 and str(w.cget("textvariable")) == str(self.app.prostate_harmony_style)]
        self.assertEqual(len(boxes), 1)
