"""Live Conductor Score Ribbon and Auto-Plan Event Review dialog for Vector 1A.

Pure geometry and plan-mutation helpers are kept separate from Tkinter widgets
so they can be unit-tested deterministically without a display.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
import math
import tkinter as tk
from tkinter import ttk
from typing import Any, Callable, Sequence

from .event_planner import (
    BUILD_RECIPES,
    CALM_RECIPES,
    EventPlan,
    PEAK_RECIPES,
    PlannedEvent,
    RESUME_RECIPES,
)

# ---------------------------------------------------------------------------
# Color palette & display labels
# ---------------------------------------------------------------------------

PHASE_COLORS: dict[str, str] = {
    "rest": "#334155",
    "calm": "#0d9488",
    "steady": "#3b82f6",
    "build": "#f59e0b",
    "peak": "#ef4444",
    "resume": "#a855f7",
}

STAGE_STYLE: dict[str, tuple[str, str, str]] = {
    # stage_id -> (display label, badge bg, badge fg)
    "overture": ("Overture", "#0f766e", "#f0fdfa"),
    "pre_peak_dip": ("Pre-Peak Dip", "#b45309", "#fffbeb"),
    "peak_swell": ("Peak Swell", "#dc2626", "#fef2f2"),
    "final_peak": ("Final Peak", "#991b1b", "#fef2f2"),
    "calm_breather": ("Calm Breather", "#0369a1", "#f0f9ff"),
    "steady": ("Steady", "#334155", "#f8fafc"),
    "idle": ("Idle", "#475569", "#f8fafc"),
}

DEFAULT_EVENT_CHOICES: tuple[str, ...] = tuple(
    dict.fromkeys(CALM_RECIPES + BUILD_RECIPES + PEAK_RECIPES + RESUME_RECIPES)
)


def format_mmss(seconds: float | None) -> str:
    """Format seconds as ``M:SS`` or ``H:MM:SS``."""
    if seconds is None or not math.isfinite(seconds) or seconds < 0.0:
        return "--:--"
    total = int(round(seconds))
    hrs, rem = divmod(total, 3600)
    mins, secs = divmod(rem, 60)
    if hrs > 0:
        return f"{hrs}:{mins:02d}:{secs:02d}"
    return f"{mins}:{secs:02d}"


# ---------------------------------------------------------------------------
# Pure ribbon geometry & plan mutation helpers
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class RibbonBand:
    x0: float
    x1: float
    phase: str
    color: str
    energy: float


@dataclass(frozen=True)
class RibbonEventPin:
    index: int
    x: float
    x_end: float
    time_s: float
    duration_s: float
    name: str
    phase: str
    reason: str
    color: str


@dataclass(frozen=True)
class RibbonGeometry:
    width: float
    height: float
    duration_s: float
    bands: tuple[RibbonBand, ...]
    curve_points: tuple[tuple[float, float], ...]
    event_pins: tuple[RibbonEventPin, ...]
    playhead_x: float | None


def build_ribbon_geometry(
    plan: EventPlan | None,
    *,
    width: float,
    height: float,
    position_s: float | None = None,
    pad_x: float = 6.0,
    pad_top: float = 10.0,
    pad_bottom: float = 14.0,
) -> RibbonGeometry:
    """Compute canvas coordinates for segments, energy curve, event pins, and playhead."""
    w = max(40.0, float(width))
    h = max(32.0, float(height))
    usable_w = max(10.0, w - 2.0 * pad_x)
    usable_h = max(10.0, h - pad_top - pad_bottom)

    if plan is None or plan.duration_s <= 0.0 or not plan.segments:
        return RibbonGeometry(
            width=w,
            height=h,
            duration_s=0.0,
            bands=(),
            curve_points=(),
            event_pins=(),
            playhead_x=None,
        )

    dur = float(plan.duration_s)

    def _tx(sec: float) -> float:
        frac = min(1.0, max(0.0, sec / dur))
        return pad_x + frac * usable_w

    max_energy = max((max(0.0, float(seg.energy_score)) for seg in plan.segments), default=1.0)
    if max_energy <= 1e-6:
        max_energy = 1.0

    bands: list[RibbonBand] = []
    curve: list[tuple[float, float]] = []
    for seg in plan.segments:
        x0 = _tx(seg.start_s)
        x1 = _tx(seg.end_s)
        norm_e = min(1.0, max(0.0, float(seg.energy_score) / max_energy))
        color = PHASE_COLORS.get(seg.phase, "#475569")
        bands.append(RibbonBand(x0=x0, x1=x1, phase=seg.phase, color=color, energy=norm_e))
        y = pad_top + usable_h * (1.0 - (0.08 + 0.88 * norm_e))
        mid_x = 0.5 * (x0 + x1)
        if not curve:
            curve.append((x0, y))
        curve.append((mid_x, y))
    if bands and curve:
        curve.append((bands[-1].x1, curve[-1][1]))

    pins: list[RibbonEventPin] = []
    for idx, ev in enumerate(plan.events):
        t_s = max(0.0, ev.time_ms / 1000.0)
        d_s = max(1.0, ev.duration_ms / 1000.0)
        x = _tx(t_s)
        x_end = max(x + 3.0, _tx(min(dur, t_s + d_s)))
        pins.append(
            RibbonEventPin(
                index=idx,
                x=x,
                x_end=x_end,
                time_s=t_s,
                duration_s=d_s,
                name=ev.name,
                phase=ev.phase,
                reason=ev.reason,
                color=PHASE_COLORS.get(ev.phase, "#e2e8f0"),
            )
        )

    playhead_x: float | None = None
    if position_s is not None and math.isfinite(position_s):
        playhead_x = _tx(float(position_s))

    return RibbonGeometry(
        width=w,
        height=h,
        duration_s=dur,
        bands=tuple(bands),
        curve_points=tuple(curve),
        event_pins=tuple(pins),
        playhead_x=playhead_x,
    )


def x_to_seconds(x: float, *, width: float, duration_s: float, pad_x: float = 6.0) -> float:
    """Map a canvas x coordinate back to a clamped timestamp in seconds."""
    if duration_s <= 0.0:
        return 0.0
    usable_w = max(10.0, float(width) - 2.0 * pad_x)
    frac = min(1.0, max(0.0, (float(x) - pad_x) / usable_w))
    return frac * float(duration_s)


def find_nearest_pin(
    pins: Sequence[RibbonEventPin],
    x: float,
    *,
    max_distance_px: float = 10.0,
) -> RibbonEventPin | None:
    """Return the event pin closest to *x* within *max_distance_px*, if any."""
    best: RibbonEventPin | None = None
    best_dist = float(max_distance_px) + 1e-6
    for pin in pins:
        if pin.x - 3.0 <= x <= pin.x_end + 3.0:
            dist = abs(x - pin.x)
        else:
            dist = min(abs(x - pin.x), abs(x - pin.x_end))
        if dist <= best_dist:
            best_dist = dist
            best = pin
    return best


def replace_planned_event(
    plan: EventPlan,
    index: int,
    *,
    name: str | None = None,
    duration_s: float | None = None,
    param_overrides: dict[str, dict[str, Any]] | None = None,
) -> PlannedEvent:
    """Update a planned event's recipe name and/or duration in place on *plan*."""
    if not (0 <= index < len(plan.events)):
        raise IndexError(f"Event index {index} out of range (0..{len(plan.events) - 1})")
    old = plan.events[index]
    new_name = (str(name).strip() if name is not None else old.name) or old.name
    if duration_s is not None:
        dur_ms = int(round(max(2.0, min(90.0, float(duration_s))) * 1000.0))
    else:
        dur_ms = old.duration_ms
    if new_name != old.name:
        new_params = dict((param_overrides or {}).get(new_name, {}))
    else:
        new_params = dict(old.params)
    updated = replace(old, name=new_name, duration_ms=dur_ms, params=new_params)
    plan.events[index] = updated
    return updated


def delete_planned_event(plan: EventPlan, index: int) -> PlannedEvent:
    """Remove and return the planned event at *index* from *plan*."""
    if not (0 <= index < len(plan.events)):
        raise IndexError(f"Event index {index} out of range (0..{len(plan.events) - 1})")
    return plan.events.pop(index)


# ---------------------------------------------------------------------------
# Live Conductor Score Ribbon widget
# ---------------------------------------------------------------------------

class ConductorScoreRibbon(ttk.Frame):
    """Compact live timeline ribbon showing energy arc, planned events, and playhead."""

    def __init__(
        self,
        parent: tk.Widget,
        *,
        on_seek: Callable[[float], None] | None = None,
        on_review: Callable[[], None] | None = None,
    ) -> None:
        super().__init__(parent)
        self._on_seek = on_seek
        self._on_review = on_review
        self._plan: EventPlan | None = None
        self._position_s: float | None = None
        self._script_name: str | None = None
        self._hovering: bool = False
        self._geometry = build_ribbon_geometry(None, width=600, height=58)
        self._last_render_key: tuple[Any, ...] | None = None
        self._last_plan_sig: tuple[Any, ...] | None = None

        # Top badge / status strip
        top = ttk.Frame(self)
        top.pack(fill="x", pady=(0, 3))

        ttk.Label(top, text="Conductor Score").pack(side="left", padx=(0, 6))
        self._stage_badge = tk.Label(
            top,
            text="Idle",
            bg="#475569",
            fg="#f8fafc",
            font=("Segoe UI", 8, "bold"),
            padx=7,
            pady=1,
        )
        self._stage_badge.pack(side="left", padx=(0, 8))

        self._rule_var = tk.StringVar(value="Rule: —")
        ttk.Label(top, textvariable=self._rule_var, foreground="#334155").pack(side="left", padx=(0, 10))

        self._next_var = tk.StringVar(value="Next event: —")
        ttk.Label(top, textvariable=self._next_var, foreground="#475569").pack(side="left", padx=(0, 8))

        if on_review is not None:
            self._review_btn = ttk.Button(top, text="Review events…", command=on_review)
            self._review_btn.pack(side="right")

        # Canvas strip
        self._canvas = tk.Canvas(
            self,
            height=58,
            bg="#0f172a",
            highlightthickness=1,
            highlightbackground="#334155",
            cursor="hand2",
        )
        self._canvas.pack(fill="x", expand=True)

        # Hover / hint line below canvas
        self._hover_var = tk.StringVar(
            value="Load a .funscript to see the energy arc and event markers (double-click to seek preview)"
        )
        ttk.Label(self, textvariable=self._hover_var, foreground="#64748b", font=("Segoe UI", 8)).pack(
            anchor="w", pady=(2, 0)
        )

        self._canvas.bind("<Configure>", lambda _e: self._redraw(force=True))
        self._canvas.bind("<Motion>", self._on_motion)
        self._canvas.bind("<Leave>", self._on_leave)
        self._canvas.bind("<Double-Button-1>", self._on_double_click)

    def _default_caption(self) -> str:
        if self._plan is not None and self._plan.events:
            prefix = f"{self._script_name} · " if self._script_name else ""
            return prefix + self._plan.summary_line() + "  (hover pins for details, double-click to seek)"
        if self._script_name:
            return f"{self._script_name} · Load or auto-plan events to see markers (double-click to seek preview)"
        return "Load a .funscript to see the energy arc and event markers (double-click to seek preview)"

    def update_state(
        self,
        *,
        plan: EventPlan | None,
        position_s: float | None,
        stage: str | None = None,
        active_rule: str | None = None,
        next_event_name: str | None = None,
        next_event_in_s: float | None = None,
        active_event_name: str | None = None,
        script_name: str | None = None,
    ) -> None:
        """Refresh badges and redraw canvas if state changed."""
        self._plan = plan
        self._position_s = position_s
        self._script_name = script_name

        stage_key = stage if stage in STAGE_STYLE else ("idle" if plan is None else "steady")
        label, bg, fg = STAGE_STYLE[stage_key]
        self._stage_badge.configure(text=label, bg=bg, fg=fg)

        self._rule_var.set(f"Rule: {active_rule}" if active_rule else "Rule: —")

        if active_event_name:
            self._next_var.set(f"Active: {active_event_name}")
        elif next_event_name and next_event_in_s is not None and math.isfinite(next_event_in_s):
            self._next_var.set(f"Next: {next_event_name} in {int(round(max(0.0, next_event_in_s)))}s")
        elif plan is not None and plan.events:
            self._next_var.set(f"{len(plan.events)} planned events")
        else:
            self._next_var.set("Next event: —")

        pos_bucket = None if position_s is None else round(float(position_s), 1)
        events_sig = (
            tuple((e.time_ms, e.name, e.duration_ms) for e in plan.events)
            if plan is not None
            else ()
        )
        plan_sig = (id(plan), len(plan.segments) if plan else 0, events_sig, script_name)
        if plan_sig != self._last_plan_sig:
            self._last_plan_sig = plan_sig
            if not self._hovering:
                self._hover_var.set(self._default_caption())
        render_key = (id(plan), len(plan.segments) if plan else 0, events_sig, pos_bucket)
        if render_key != self._last_render_key:
            self._last_render_key = render_key
            self._redraw(force=False)

    def _redraw(self, *, force: bool = False) -> None:
        del force
        c = self._canvas
        w = max(120, c.winfo_width())
        h = max(48, c.winfo_height())
        c.delete("all")

        geom = build_ribbon_geometry(self._plan, width=w, height=h, position_s=self._position_s)
        self._geometry = geom

        if not geom.bands:
            c.create_text(
                w * 0.5,
                h * 0.5,
                text="No funscript loaded — energy arc & planned events will appear here",
                fill="#64748b",
                font=("Segoe UI", 8),
            )
            return

        # 1. Phase bands along bottom 8px strip
        band_y0 = h - 10
        band_y1 = h - 2
        for band in geom.bands:
            c.create_rectangle(
                band.x0, band_y0, band.x1, band_y1,
                fill=band.color, outline="",
            )

        # 2. Filled energy polygon + crisp top stroke
        if len(geom.curve_points) >= 2:
            poly: list[float] = [geom.curve_points[0][0], band_y0]
            line_pts: list[float] = []
            for px, py in geom.curve_points:
                poly.extend((px, py))
                line_pts.extend((px, py))
            poly.extend((geom.curve_points[-1][0], band_y0))
            c.create_polygon(*poly, fill="#1e293b", outline="")
            c.create_line(*line_pts, fill="#38bdf8", width=1.6, smooth=True)

        # 3. Event duration bars + pins
        for pin in geom.event_pins:
            c.create_rectangle(
                pin.x, 4, pin.x_end, 10,
                fill=pin.color, outline="",
            )
            c.create_line(pin.x, 4, pin.x, band_y0, fill=pin.color, width=1.5, dash=(2, 2))
            c.create_oval(
                pin.x - 3, 4, pin.x + 3, 10,
                fill=pin.color, outline="#f8fafc", width=1,
            )

        # 4. Playhead cursor
        if geom.playhead_x is not None:
            px = geom.playhead_x
            c.create_line(px, 2, px, h - 2, fill="#f8fafc", width=2)
            ts = format_mmss(self._position_s)
            anchor = "w" if px < w - 48 else "e"
            tx = px + 4 if anchor == "w" else px - 4
            c.create_text(tx, 16, text=ts, fill="#f8fafc", anchor=anchor, font=("Segoe UI", 8, "bold"))

    def _on_motion(self, event: tk.Event) -> None:
        self._hovering = True
        geom = self._geometry
        if geom.duration_s <= 0.0:
            return
        pin = find_nearest_pin(geom.event_pins, event.x, max_distance_px=10.0)
        if pin is not None:
            self._hover_var.set(
                f"{format_mmss(pin.time_s)} · {pin.name} ({int(round(pin.duration_s))}s, {pin.phase}) — {pin.reason}  [double-click to seek]"
            )
        else:
            sec = x_to_seconds(event.x, width=geom.width, duration_s=geom.duration_s)
            self._hover_var.set(f"{format_mmss(sec)} / {format_mmss(geom.duration_s)}  (double-click to seek preview)")

    def _on_leave(self, _event: tk.Event) -> None:
        self._hovering = False
        self._hover_var.set(self._default_caption())

    def _on_double_click(self, event: tk.Event) -> None:
        geom = self._geometry
        if geom.duration_s <= 0.0 or self._on_seek is None:
            return
        pin = find_nearest_pin(geom.event_pins, event.x, max_distance_px=10.0)
        sec = pin.time_s if pin is not None else x_to_seconds(event.x, width=geom.width, duration_s=geom.duration_s)
        self._on_seek(sec)


# ---------------------------------------------------------------------------
# Auto-Plan Event Review dialog
# ---------------------------------------------------------------------------

class EventPlanReviewDialog(tk.Toplevel):
    """Inspect, swap, resize, delete, seek, and export auto-planned Custom Events."""

    def __init__(
        self,
        parent: tk.Misc,
        *,
        get_plan: Callable[[], EventPlan | None],
        event_choices: Sequence[str],
        param_overrides: dict[str, dict[str, Any]] | None,
        on_plan_changed: Callable[[EventPlan], None],
        on_seek: Callable[[float], None],
        on_replan: Callable[[], None],
        on_save_yaml: Callable[[], None],
    ) -> None:
        super().__init__(parent)
        self.title("Auto-Plan Event Review")
        self.geometry("760x440")
        self.minsize(640, 340)

        self._get_plan = get_plan
        self._param_overrides = param_overrides or {}
        self._on_plan_changed = on_plan_changed
        self._on_seek = on_seek
        self._on_replan = on_replan
        self._on_save_yaml = on_save_yaml

        choices = tuple(dict.fromkeys((*DEFAULT_EVENT_CHOICES, *event_choices)))
        self._event_choices = choices

        root = ttk.Frame(self, padding=10)
        root.pack(fill="both", expand=True)

        # Header summary + actions
        hdr = ttk.Frame(root)
        hdr.pack(fill="x", pady=(0, 8))
        self._summary_var = tk.StringVar(value="")
        ttk.Label(hdr, textvariable=self._summary_var, font=("Segoe UI", 9, "bold")).pack(side="left")
        ttk.Button(hdr, text="Save .events.yml…", command=self._handle_save).pack(side="right")
        ttk.Button(hdr, text="Re-plan", command=self._handle_replan).pack(side="right", padx=(0, 6))

        # Treeview table
        table_wrap = ttk.Frame(root)
        table_wrap.pack(fill="both", expand=True)
        cols = ("time", "phase", "event", "duration", "reason")
        self._tree = ttk.Treeview(table_wrap, columns=cols, show="headings", selectmode="browse")
        self._tree.heading("time", text="Time")
        self._tree.heading("phase", text="Phase")
        self._tree.heading("event", text="Event")
        self._tree.heading("duration", text="Duration")
        self._tree.heading("reason", text="Reason")
        self._tree.column("time", width=70, anchor="center", stretch=False)
        self._tree.column("phase", width=75, anchor="center", stretch=False)
        self._tree.column("event", width=165, anchor="w", stretch=False)
        self._tree.column("duration", width=70, anchor="center", stretch=False)
        self._tree.column("reason", width=330, anchor="w", stretch=True)

        ybar = ttk.Scrollbar(table_wrap, orient="vertical", command=self._tree.yview)
        self._tree.configure(yscrollcommand=ybar.set)
        self._tree.pack(side="left", fill="both", expand=True)
        ybar.pack(side="right", fill="y")

        self._tree.bind("<<TreeviewSelect>>", self._on_select)
        self._tree.bind("<Double-1>", lambda _e: self._handle_seek())

        # Edit controls bar
        edit = ttk.LabelFrame(root, text="Selected event", padding=8)
        edit.pack(fill="x", pady=(8, 0))

        ttk.Label(edit, text="Event").pack(side="left")
        self._edit_event_var = tk.StringVar(value="")
        self._edit_event_cb = ttk.Combobox(
            edit, textvariable=self._edit_event_var, values=choices, state="readonly", width=22
        )
        self._edit_event_cb.pack(side="left", padx=(6, 12))

        ttk.Label(edit, text="Duration (s)").pack(side="left")
        self._edit_dur_var = tk.DoubleVar(value=12.0)
        ttk.Spinbox(edit, from_=2, to=90, increment=1, textvariable=self._edit_dur_var, width=6).pack(
            side="left", padx=(6, 12)
        )

        ttk.Button(edit, text="Apply change", command=self._handle_apply).pack(side="left", padx=(0, 6))
        ttk.Button(edit, text="Seek preview", command=self._handle_seek).pack(side="left", padx=(0, 6))
        ttk.Button(edit, text="Delete event", command=self._handle_delete).pack(side="right")

        self.refresh()

    def refresh(self, select_index: int | None = None) -> None:
        self._tree.delete(*self._tree.get_children())
        plan = self._get_plan()
        if plan is None:
            self._summary_var.set("No auto-planned events — load a .funscript and run Auto-plan events.")
            return
        self._summary_var.set(plan.summary_line())
        for idx, ev in enumerate(plan.events):
            self._tree.insert(
                "",
                "end",
                iid=str(idx),
                values=(
                    format_mmss(ev.time_ms / 1000.0),
                    ev.phase,
                    ev.name,
                    f"{int(round(ev.duration_ms / 1000.0))}s",
                    ev.reason,
                ),
            )
        if plan.events:
            target = 0 if select_index is None else max(0, min(len(plan.events) - 1, select_index))
            iid = str(target)
            self._tree.selection_set(iid)
            self._tree.focus(iid)
            self._sync_editor_from_index(target)

    def _selected_index(self) -> int | None:
        sel = self._tree.selection()
        if not sel:
            return None
        try:
            return int(sel[0])
        except ValueError:
            return None

    def _sync_editor_from_index(self, idx: int) -> None:
        plan = self._get_plan()
        if plan is None or not (0 <= idx < len(plan.events)):
            return
        ev = plan.events[idx]
        if ev.name not in self._event_choices:
            self._event_choices = (*self._event_choices, ev.name)
            self._edit_event_cb.configure(values=self._event_choices)
        self._edit_event_var.set(ev.name)
        self._edit_dur_var.set(round(ev.duration_ms / 1000.0, 1))

    def _on_select(self, _event: tk.Event) -> None:
        idx = self._selected_index()
        if idx is not None:
            self._sync_editor_from_index(idx)

    def _handle_apply(self) -> None:
        plan = self._get_plan()
        idx = self._selected_index()
        if plan is None or idx is None:
            return
        try:
            dur = float(self._edit_dur_var.get())
        except (tk.TclError, ValueError):
            dur = 12.0
        replace_planned_event(
            plan,
            idx,
            name=self._edit_event_var.get(),
            duration_s=dur,
            param_overrides=self._param_overrides,
        )
        self._on_plan_changed(plan)
        self.refresh(select_index=idx)

    def _handle_delete(self) -> None:
        plan = self._get_plan()
        idx = self._selected_index()
        if plan is None or idx is None:
            return
        delete_planned_event(plan, idx)
        self._on_plan_changed(plan)
        self.refresh(select_index=idx)

    def _handle_seek(self) -> None:
        plan = self._get_plan()
        idx = self._selected_index()
        if plan is None or idx is None or not (0 <= idx < len(plan.events)):
            return
        self._on_seek(plan.events[idx].time_ms / 1000.0)

    def _handle_replan(self) -> None:
        self._on_replan()
        self.refresh(select_index=0)

    def _handle_save(self) -> None:
        self._on_save_yaml()
