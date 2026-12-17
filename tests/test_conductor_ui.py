"""Unit tests for Live Conductor Score Ribbon and Auto-Plan Event Review helpers."""
from __future__ import annotations

import tkinter as tk
import unittest

from vector1a.conductor_ui import (
    ConductorScoreRibbon,
    EventPlanReviewDialog,
    build_ribbon_geometry,
    delete_planned_event,
    find_nearest_pin,
    format_mmss,
    replace_planned_event,
    x_to_seconds,
)
from vector1a.event_planner import ArcSegment, EventPlan, PlannedEvent


def _sample_plan() -> EventPlan:
    return EventPlan(
        duration_s=300.0,
        density="Balanced",
        segments=[
            ArcSegment(0.0, 90.0, "calm", "slow", "upper tease", 0.2),
            ArcSegment(90.0, 180.0, "build", "moderate", "mid rhythm", 0.55),
            ArcSegment(180.0, 240.0, "peak", "fast", "full depth", 0.95),
            ArcSegment(240.0, 300.0, "rest", "resting", "mid rhythm", 0.05),
        ],
        events=[
            PlannedEvent(30_000, "breath", 12_000, "calm", "Gentle opening wave"),
            PlannedEvent(120_000, "mcb_intensity_build", 15_000, "build", "Rising build section"),
            PlannedEvent(195_000, "mcb_throb", 14_000, "peak", "Main peak swell"),
        ],
        arc_summary="calm -> build -> peak -> rest",
    )


class ConductorUIGeometryTests(unittest.TestCase):
    def test_format_mmss(self) -> None:
        self.assertEqual(format_mmss(0.0), "0:00")
        self.assertEqual(format_mmss(65.2), "1:05")
        self.assertEqual(format_mmss(3661.0), "1:01:01")
        self.assertEqual(format_mmss(-1.0), "--:--")
        self.assertEqual(format_mmss(None), "--:--")

    def test_build_ribbon_geometry_empty_and_populated(self) -> None:
        empty = build_ribbon_geometry(None, width=600, height=60)
        self.assertEqual(empty.duration_s, 0.0)
        self.assertEqual(empty.bands, ())
        self.assertIsNone(empty.playhead_x)

        plan = _sample_plan()
        geom = build_ribbon_geometry(plan, width=612, height=60, position_s=150.0, pad_x=6.0)
        self.assertEqual(len(geom.bands), 4)
        self.assertEqual(len(geom.event_pins), 3)
        self.assertGreaterEqual(len(geom.curve_points), 5)
        self.assertIsNotNone(geom.playhead_x)
        # Halfway through 300s on usable width 600 + pad 6 -> 306.0
        self.assertAlmostEqual(geom.playhead_x, 306.0, places=2)

    def test_x_to_seconds_and_nearest_pin(self) -> None:
        plan = _sample_plan()
        geom = build_ribbon_geometry(plan, width=612, height=60, pad_x=6.0)
        self.assertAlmostEqual(x_to_seconds(306.0, width=612, duration_s=300.0, pad_x=6.0), 150.0, places=2)
        self.assertEqual(x_to_seconds(-50.0, width=612, duration_s=300.0, pad_x=6.0), 0.0)
        self.assertEqual(x_to_seconds(999.0, width=612, duration_s=300.0, pad_x=6.0), 300.0)

        pin0 = geom.event_pins[0]
        hit = find_nearest_pin(geom.event_pins, pin0.x + 2.0, max_distance_px=10.0)
        self.assertIsNotNone(hit)
        self.assertEqual(hit.name, "breath")
        self.assertIsNone(find_nearest_pin(geom.event_pins, 580.0, max_distance_px=8.0))

    def test_replace_and_delete_planned_event(self) -> None:
        plan = _sample_plan()
        updated = replace_planned_event(
            plan,
            1,
            name="heartbeat",
            duration_s=24.0,
            param_overrides={"heartbeat": {"depth": 0.4}},
        )
        self.assertEqual(updated.name, "heartbeat")
        self.assertEqual(updated.duration_ms, 24_000)
        self.assertEqual(updated.params, {"depth": 0.4})
        self.assertEqual(plan.events[1].name, "heartbeat")

        # Duration clamping
        clamped = replace_planned_event(plan, 1, duration_s=500.0)
        self.assertEqual(clamped.duration_ms, 90_000)

        removed = delete_planned_event(plan, 0)
        self.assertEqual(removed.name, "breath")
        self.assertEqual(len(plan.events), 2)
        self.assertEqual(len(plan.to_events_data()["events"]), 2)
        self.assertIn("heartbeat", plan.to_yaml())

        with self.assertRaises(IndexError):
            delete_planned_event(plan, 99)


class ConductorUIWidgetTests(unittest.TestCase):
    def test_ribbon_and_review_dialog_smoke(self) -> None:
        try:
            root = tk.Tk()
            root.withdraw()
        except tk.TclError as exc:
            self.skipTest(f"no display: {exc}")
        try:
            plan = _sample_plan()
            ribbon = ConductorScoreRibbon(root)
            ribbon.pack(fill="x")
            ribbon.update_state(
                plan=plan,
                position_s=195.0,
                stage="peak_swell",
                active_rule="Deep Thrust",
                next_event_name="mcb_throb",
                next_event_in_s=12.4,
            )
            root.update_idletasks()
            self.assertEqual(ribbon._stage_badge.cget("text"), "Peak Swell")
            self.assertIn("Deep Thrust", ribbon._rule_var.get())
            self.assertIn("mcb_throb", ribbon._next_var.get())

            changed: list[EventPlan] = []
            seeks: list[float] = []
            dlg = EventPlanReviewDialog(
                root,
                get_plan=lambda: plan,
                event_choices=("breath", "heartbeat", "mcb_throb"),
                param_overrides={},
                on_plan_changed=changed.append,
                on_seek=seeks.append,
                on_replan=lambda: None,
                on_save_yaml=lambda: None,
            )
            root.update_idletasks()
            self.assertEqual(len(dlg._tree.get_children()), 3)
            dlg._edit_event_var.set("heartbeat")
            dlg._edit_dur_var.set(18.0)
            dlg._handle_apply()
            self.assertEqual(len(changed), 1)
            self.assertEqual(plan.events[0].name, "heartbeat")
            self.assertEqual(plan.events[0].duration_ms, 18_000)

            dlg._handle_seek()
            self.assertEqual(seeks, [30.0])

            dlg._handle_delete()
            self.assertEqual(len(plan.events), 2)
            dlg.destroy()
        finally:
            root.destroy()


if __name__ == "__main__":
    unittest.main()
