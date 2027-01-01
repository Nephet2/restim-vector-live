"""Tests for Vector 1A Phase 1 /stage spiral & synced caption visualizer."""
import unittest

from vector1a import stage_page


class StagePageTests(unittest.TestCase):
    def setUp(self):
        stage_page.set_stage_control({"act": "auto", "spiral_style": "hypno", "speed_mult": 1.0})

    def test_auto_act_infers_from_civet_and_orchestra(self):
        denial_state = stage_page.format_stage_state({
            "running": True,
            "volume": 0.72,
            "pressure_control": {"civet_mode": "denial", "sensor": {"fresh": True, "pressure_kpa": 12.4}},
        })
        self.assertEqual(denial_state["effective_act"], "act3")
        self.assertEqual(denial_state["civet_mode"], "denial")
        self.assertAlmostEqual(denial_state["energy"], 0.72)

        afterglow_state = stage_page.format_stage_state({
            "running": True,
            "pressure_control": {"civet_mode": "deescalate"},
        })
        self.assertEqual(afterglow_state["effective_act"], "act4")

    def test_set_stage_control_updates_act_style_and_flash(self):
        res = stage_page.set_stage_control({
            "act": "act2",
            "spiral_style": "vortex",
            "text": "CAUGHT YOU",
            "category": "civet_denial",
            "duration_s": 9.0,
        })
        self.assertTrue(res["ok"])
        st = stage_page.format_stage_state({})
        self.assertEqual(st["act_setting"], "act2")
        self.assertEqual(st["effective_act"], "act2")
        self.assertEqual(st["spiral_style"], "vortex")
        self.assertEqual(st["flash"]["text"], "CAUGHT YOU")
        self.assertEqual(st["flash"]["color"], "#fb7185")
        self.assertEqual(st["flash"]["duration_s"], 9.0)

    def test_stage_html_contains_canvas_and_controls(self):
        html = stage_page.STAGE_PAGE_HTML
        self.assertIn('<canvas id="spiral">', html)
        self.assertIn('/stage/state', html)
        self.assertIn('/stage/control', html)


if __name__ == "__main__":
    unittest.main()
