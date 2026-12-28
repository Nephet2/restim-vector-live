"""Always-on-top floating Vertical Rhythm Guide Bar Overlay for Vector 1A / MPC-HC.

Sits cleanly over/beside video playback:
  - RED LIGHT   (punish_motion) : Solid red bar + 'RED LIGHT / HOLD STILL'
  - AMBER       (neutral)       : Steady amber bar + 'AMBER / STEADY'
  - GREEN LIGHT (thrust_reward) : Smooth vertical target bar that rises & falls in real time
                                  with the smoothed funscript L0, deepening from light green
                                  to rich emerald green as your IMU thrusts lock onto the beat!
"""
from __future__ import annotations

import tkinter as tk
from typing import Any


def _lerp(a: float, b: float, t: float) -> float:
    return a + (b - a) * max(0.0, min(1.0, t))


def _rgb_hex(r: float, g: float, b: float) -> str:
    return f"#{int(max(0, min(255, round(r)))):02x}{int(max(0, min(255, round(g)))):02x}{int(max(0, min(255, round(b)))):02x}"


def green_sync_color(l0_val: float, sync_score: float) -> tuple[str, str]:
    """Return (bar_hex, cap_hex): light green -> deep emerald as sync_score climbs, brightening with L0."""
    s = max(0.0, min(1.0, float(sync_score)))
    r0 = _lerp(134, 21, s)
    g0 = _lerp(239, 128, s)
    b0 = _lerp(172, 61, s)
    pulse = 0.80 + 0.35 * max(0.0, min(1.0, float(l0_val)))
    bar = _rgb_hex(r0 * pulse, g0 * pulse, b0 * pulse)
    cap = _rgb_hex(min(255, r0 * 1.25 + 40), min(255, g0 * 1.25 + 40), min(255, b0 * 1.25 + 40))
    return bar, cap


class TrafficLightOverlay:
    def __init__(self, parent: tk.Misc, motion_control: Any) -> None:
        self.mc = motion_control
        self.win = tk.Toplevel(parent)
        self.win.title("Rhythm Bar")
        self.win.overrideredirect(True)
        self.win.attributes("-topmost", True)
        try:
            self.win.attributes("-alpha", 0.90)
        except Exception:
            pass
        self.win.geometry("116x270+40+40")
        self.win.configure(bg="#0b1220")

        self._drag_x = 0
        self._drag_y = 0
        self._disp_l0 = 0.5

        frame = tk.Frame(self.win, bg="#0b1220", highlightbackground="#334155", highlightthickness=1)
        frame.pack(fill="both", expand=True)

        top = tk.Frame(frame, bg="#0b1220")
        top.pack(fill="x", padx=6, pady=(4, 0))
        self.title_var = tk.StringVar(value="AMBER")
        self.title_lbl = tk.Label(top, textvariable=self.title_var, bg="#0b1220", fg="#fbbf24", font=("Segoe UI", 10, "bold"))
        self.title_lbl.pack(side="left")
        close_btn = tk.Label(top, text="×", bg="#0b1220", fg="#64748b", font=("Segoe UI", 11, "bold"), cursor="hand2")
        close_btn.pack(side="right")
        close_btn.bind("<Button-1>", lambda _e: self.win.destroy())

        # Tall vertical guide bar canvas
        self.bar_h = 185
        self.bar_w = 56
        self.canvas = tk.Canvas(frame, width=self.bar_w, height=self.bar_h, bg="#111827", highlightthickness=1, highlightbackground="#1e293b")
        self.canvas.pack(pady=(6, 4))

        # Subtle quarter grid lines inside the bar track
        for frac in (0.25, 0.50, 0.75):
            y = int(self.bar_h * frac)
            self.canvas.create_line(2, y, self.bar_w - 2, y, fill="#1e293b", dash=(2, 3))

        self.fill_id = self.canvas.create_rectangle(6, self.bar_h - 40, self.bar_w - 6, self.bar_h - 4, fill="#f59e0b", outline="")
        self.cap_id = self.canvas.create_rectangle(4, self.bar_h - 44, self.bar_w - 4, self.bar_h - 36, fill="#fde68a", outline="")

        self.sub_var = tk.StringVar(value="STEADY")
        self.sub_lbl = tk.Label(frame, textvariable=self.sub_var, bg="#0b1220", fg="#94a3b8", font=("Segoe UI", 8, "bold"))
        self.sub_lbl.pack(pady=(0, 2))
        self.hz_var = tk.StringVar(value="85% flat")
        self.hz_lbl = tk.Label(frame, textvariable=self.hz_var, bg="#0b1220", fg="#64748b", font=("Segoe UI", 8))
        self.hz_lbl.pack(pady=(0, 6))

        for w in (frame, top, self.title_lbl, self.canvas, self.sub_lbl, self.hz_lbl):
            w.bind("<ButtonPress-1>", self._start_drag)
            w.bind("<B1-Motion>", self._on_drag)

        self._tick()

    def _start_drag(self, event) -> None:
        self._drag_x = event.x
        self._drag_y = event.y

    def _on_drag(self, event) -> None:
        x = self.win.winfo_x() + (event.x - self._drag_x)
        y = self.win.winfo_y() + (event.y - self._drag_y)
        self.win.geometry(f"+{x}+{y}")

    def _tick(self) -> None:
        if not self.win.winfo_exists():
            return
        mode = str(getattr(self.mc, "motion_mode", "neutral") or "neutral").lower()
        cond = getattr(self.mc, "conductor", None)
        cs = cond.snapshot() if cond is not None else {}
        target_l0 = float(cs.get("l0_current", 0.5))
        # Visual smoothing at 25 Hz so the vertical bar glides like butter
        self._disp_l0 = self._disp_l0 * 0.55 + target_l0 * 0.45
        ts = cs.get("thrust_sync") or {}
        sync_score = float(ts.get("score", 0.0))
        l0_hz = float(cs.get("l0_hz", 0.0))

        top_pad = 8
        bot = self.bar_h - 4
        span = bot - top_pad

        if mode == "punish_motion":
            y_top = top_pad
            self.canvas.coords(self.fill_id, 6, y_top, self.bar_w - 6, bot)
            self.canvas.coords(self.cap_id, 4, y_top, self.bar_w - 4, y_top + 6)
            self.canvas.itemconfigure(self.fill_id, fill="#dc2626")
            self.canvas.itemconfigure(self.cap_id, fill="#fca5a5")
            self.title_var.set("RED LIGHT")
            self.title_lbl.configure(fg="#f87171")
            self.sub_var.set("HOLD STILL")
            self.hz_var.set("do not move")
        elif mode == "thrust_reward":
            y_top = bot - int(round(span * max(0.04, min(1.0, self._disp_l0))))
            bar_col, cap_col = green_sync_color(self._disp_l0, sync_score)
            self.canvas.coords(self.fill_id, 6, y_top, self.bar_w - 6, bot)
            self.canvas.coords(self.cap_id, 4, max(top_pad, y_top - 4), self.bar_w - 4, min(bot, y_top + 4))
            self.canvas.itemconfigure(self.fill_id, fill=bar_col)
            self.canvas.itemconfigure(self.cap_id, fill=cap_col)
            self.title_var.set("GREEN")
            self.title_lbl.configure(fg=bar_col)
            self.sub_var.set(f"SYNC {int(round(sync_score * 100))}%")
            self.hz_var.set(f"{l0_hz:.1f} Hz" if l0_hz > 0 else "match bar")
        else:
            y_top = bot - int(round(span * 0.50))
            self.canvas.coords(self.fill_id, 6, y_top, self.bar_w - 6, bot)
            self.canvas.coords(self.cap_id, 4, y_top - 3, self.bar_w - 4, y_top + 3)
            self.canvas.itemconfigure(self.fill_id, fill="#d97706")
            self.canvas.itemconfigure(self.cap_id, fill="#fde68a")
            self.title_var.set("AMBER")
            self.title_lbl.configure(fg="#fbbf24")
            self.sub_var.set("STEADY")
            self.hz_var.set("85% flat")

        self.win.after(40, self._tick)


def open_overlay(parent: tk.Misc, motion_control: Any) -> TrafficLightOverlay:
    return TrafficLightOverlay(parent, motion_control)
