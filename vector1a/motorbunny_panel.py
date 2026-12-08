"""Motorbunny (Speed + Twirl) & Lovense Wand (Speed) workbench window."""
from __future__ import annotations

import time
import tkinter as tk
from tkinter import ttk

from .motorbunny import (
    BACKEND_AUTO,
    BACKEND_BLE,
    BACKEND_INTIFACE,
    BLE_FILTER_AUTO,
    BLE_FILTER_LOVENSE,
    BLE_FILTER_MOTORBUNNY,
)
from .motorbunny_control import MOTOR_DRIVER_SOURCES
from .range_bar import RangeBar
from .ui_helpers import add_help_badge


_BACKEND_LABELS = (
    (BACKEND_AUTO, "Auto (Intiface + BLE)"),
    (BACKEND_INTIFACE, "Intiface Central (WS)"),
    (BACKEND_BLE, "Direct BLE (Motorbunny / Domi 2)"),
)
_BLE_LABELS = (
    (BLE_FILTER_AUTO, "Auto (Motorbunny / Domi 2)"),
    (BLE_FILTER_MOTORBUNNY, "Motorbunny BLE only"),
    (BLE_FILTER_LOVENSE, "Lovense Domi 2 / Wand only"),
)
_DIRECTION_LABELS = (
    ("cw", "Clockwise"),
    ("ccw", "Counter-clockwise"),
    ("alternate", "Alternate on L0 reversal"),
)


def show_motorbunny_panel(app) -> None:
    panel = getattr(app, "_motorbunny_panel", None)
    if panel is not None and panel.window.winfo_exists():
        panel.window.lift()
        return
    app._motorbunny_panel = MotorbunnyPanel(app)


class MotorbunnyPanel:
    """Mixer, connection & live waveform UI for Motorbunny Speed/Twirl and Lovense wands."""

    def __init__(self, app):
        self.app = app
        self.control = app.motorbunny_control
        self.output = app.motorbunny
        self.window = tk.Toplevel(app.root)
        self.window.title("Vector · Motorbunny & Wand (Intiface / BLE)")
        self.window.geometry("1120x720")
        self.window.minsize(1000, 640)
        self.window.protocol("WM_DELETE_WINDOW", self.close)
        self._job = None

        body = ttk.Frame(self.window, padding=12)
        body.pack(fill="both", expand=True)
        body.columnconfigure(0, weight=1)

        # 1. Connection & Device Card
        conn = ttk.LabelFrame(body, text="Hardware Connection (Intiface Central WebSocket & Direct Bluetooth LE)", padding=10)
        conn.pack(fill="x", pady=(0, 8))

        row1 = ttk.Frame(conn)
        row1.pack(fill="x", pady=(0, 6))
        ttk.Label(row1, text="Backend:").pack(side="left")
        backend_map = dict(_BACKEND_LABELS)
        backend_rev = {v: k for k, v in _BACKEND_LABELS}
        self._backend_disp = tk.StringVar(value=backend_map.get(app.mb_backend.get(), _BACKEND_LABELS[0][1]))
        b_cb = ttk.Combobox(row1, textvariable=self._backend_disp, values=[v for _k, v in _BACKEND_LABELS],
                            state="readonly", width=26)
        b_cb.pack(side="left", padx=(4, 12))
        b_cb.bind("<<ComboboxSelected>>", lambda _e: (
            app.mb_backend.set(backend_rev.get(self._backend_disp.get(), BACKEND_AUTO)),
            self._push_and_save(),
        ))

        ttk.Label(row1, text="Intiface WS:").pack(side="left")
        ws_entry = ttk.Entry(row1, textvariable=app.mb_intiface_url, width=22)
        ws_entry.pack(side="left", padx=(4, 12))
        ws_entry.bind("<FocusOut>", lambda _e: self._push_and_save())
        ws_entry.bind("<Return>", lambda _e: self._push_and_save())

        ttk.Label(row1, text="BLE filter:").pack(side="left")
        ble_map = dict(_BLE_LABELS)
        ble_rev = {v: k for k, v in _BLE_LABELS}
        self._ble_disp = tk.StringVar(value=ble_map.get(app.mb_ble_filter.get(), _BLE_LABELS[0][1]))
        f_cb = ttk.Combobox(row1, textvariable=self._ble_disp, values=[v for _k, v in _BLE_LABELS],
                            state="readonly", width=24)
        f_cb.pack(side="left", padx=(4, 0))
        f_cb.bind("<<ComboboxSelected>>", lambda _e: (
            app.mb_ble_filter.set(ble_rev.get(self._ble_disp.get(), BLE_FILTER_AUTO)),
            self._push_and_save(),
        ))

        row2 = ttk.Frame(conn)
        row2.pack(fill="x")
        ttk.Button(row2, text="Connect", command=self._connect).pack(side="left", padx=(0, 6))
        ttk.Button(row2, text="Disconnect", command=self.output.disconnect).pack(side="left", padx=(0, 12))
        ttk.Label(row2, text="Device filter:").pack(side="left")
        dev_entry = ttk.Entry(row2, textvariable=app.mb_preferred_device, width=18)
        dev_entry.pack(side="left", padx=(4, 12))
        dev_entry.bind("<FocusOut>", lambda _e: self._push_and_save())
        dev_entry.bind("<Return>", lambda _e: self._push_and_save())

        self._status_lbl = ttk.Label(row2, text="Disconnected", foreground="#1f2937", font=("TkDefaultFont", 9, "bold"))
        self._status_lbl.pack(side="left", padx=(4, 0))

        # 2. Source & Safety Transport Bar
        trans = ttk.LabelFrame(body, text="Source, Transport & Civet Modulation", padding=10)
        trans.pack(fill="x", pady=(0, 8))
        t_row = ttk.Frame(trans)
        t_row.pack(fill="x")

        ttk.Label(t_row, text="Source:").pack(side="left", padx=(0, 6))
        for key, label in (("vector", "Follow Vector"), ("manual", "Manual test")):
            ttk.Radiobutton(
                t_row, text=label, value=key, variable=app.mb_source_mode,
                command=self._push_and_save,
            ).pack(side="left", padx=(0, 8))

        ttk.Button(t_row, text="Pause", command=self.control.pause).pack(side="left", padx=(12, 4))
        ttk.Button(t_row, text="Resume", command=self.control.resume).pack(side="left", padx=(0, 4))
        ttk.Button(t_row, text="Zero Output", command=self.control.stop).pack(side="left", padx=(0, 12))

        ttk.Label(t_row, text="Twirl direction:").pack(side="left")
        dir_map = dict(_DIRECTION_LABELS)
        dir_rev = {v: k for k, v in _DIRECTION_LABELS}
        self._dir_disp = tk.StringVar(value=dir_map.get(app.mb_twirl_direction.get(), _DIRECTION_LABELS[0][1]))
        d_cb = ttk.Combobox(t_row, textvariable=self._dir_disp, values=[v for _k, v in _DIRECTION_LABELS],
                            state="readonly", width=22)
        d_cb.pack(side="left", padx=(4, 10))
        d_cb.bind("<<ComboboxSelected>>", lambda _e: (
            app.mb_twirl_direction.set(dir_rev.get(self._dir_disp.get(), "cw")),
            self._push_and_save(),
        ))

        ttk.Button(
            t_row, text="Civet Speed & Twirl Curves…",
            command=lambda: app.pressure_control.show(app.root, app.stop),
        ).pack(side="right")

        self._manual_frame = ttk.Frame(trans)
        self._manual_frame.pack(fill="x", pady=(8, 0))
        ttk.Label(self._manual_frame, text="Manual Speed:").pack(side="left")
        spd_sc = ttk.Scale(
            self._manual_frame, from_=0.0, to=1.0, variable=app.mb_manual_speed,
            command=lambda _v: self._push_only(),
        )
        spd_sc.pack(side="left", fill="x", expand=True, padx=(4, 12))
        ttk.Label(self._manual_frame, text="Manual Twirl:").pack(side="left")
        twl_sc = ttk.Scale(
            self._manual_frame, from_=0.0, to=1.0, variable=app.mb_manual_twirl,
            command=lambda _v: self._push_only(),
        )
        twl_sc.pack(side="left", fill="x", expand=True, padx=(4, 0))

        # 3. Symphony-style 2-Channel Mixer (Speed + Twirl)
        mixer = ttk.LabelFrame(body, text="Speed & Twirl Channels (Primary / Secondary Drivers, Mix %, Lag, Damping)", padding=10)
        mixer.pack(fill="x", pady=(0, 8))
        mixer.columnconfigure(0, minsize=168)
        mixer.columnconfigure(2, weight=1)

        headers = (
            ("Channel", "Shows live Primary / Secondary split and Civet factor."),
            ("Send", None),
            ("Range", "Output bounds (synced with Civet window Speed/Twirl ranges)."),
            ("Min", None),
            ("Max", None),
            ("Primary", "Primary driver (default: Ramp level for Speed, L0 position for Twirl). Tick Invert for (1 - x)."),
            ("Secondary", "Secondary variety driver (default: Speed). Tick Invert for (1 - x)."),
            ("Mix %", "0% = 100% Primary; 50% = 50/50; 100% = 100% Secondary."),
            ("Lag ms", "Time shift (-500 to +500 ms). + delays output; - anticipates ahead."),
            ("Damp s", "First-order smoothing time constant (0 = instant, up to 10 s)."),
            ("Live", None),
        )
        for col, (title, tip) in enumerate(headers):
            hdr = ttk.Frame(mixer)
            hdr.grid(row=0, column=col, sticky="w", padx=(0, 4), pady=(0, 4))
            ttk.Label(hdr, text=title, font=("TkDefaultFont", 9, "bold")).pack(side="left")
            if tip:
                add_help_badge(hdr, tip).pack(side="left")

        self._live_vars: dict[str, tk.StringVar] = {}
        self._civet_notes: dict[str, tk.StringVar] = {}
        self._bars: dict[str, RangeBar] = {}

        for row_idx, (axis, title) in enumerate((
            ("speed", "Speed · Vibration"),
            ("twirl", "Twirl · Rotation"),
        ), start=1):
            en_var = getattr(app, f"mb_{axis}_enabled")
            min_var = getattr(app, f"mb_{axis}_min")
            max_var = getattr(app, f"mb_{axis}_max")
            p_src_var = getattr(app, f"mb_{axis}_primary_source")
            p_inv_var = getattr(app, f"mb_{axis}_primary_invert")
            s_src_var = getattr(app, f"mb_{axis}_secondary_source")
            s_inv_var = getattr(app, f"mb_{axis}_secondary_invert")
            mix_var = getattr(app, f"mb_{axis}_mix_percent")
            lag_var = getattr(app, f"mb_{axis}_offset_ms")
            damp_var = getattr(app, f"mb_{axis}_damping")

            name_box = ttk.Frame(mixer, width=164, height=58)
            name_box.pack_propagate(False)
            name_box.grid(row=row_idx, column=0, sticky="w", padx=(0, 4), pady=4)
            ttk.Label(name_box, text=title).pack(anchor="w")
            split_var = tk.StringVar()
            ttk.Label(name_box, textvariable=split_var, foreground="#4b5563",
                      font=("TkDefaultFont", 8), wraplength=158, justify="left").pack(anchor="w")
            civet_var = tk.StringVar(value="Civet: Off")
            ttk.Label(name_box, textvariable=civet_var, foreground="#0f766e",
                      font=("TkDefaultFont", 8)).pack(anchor="w")
            self._civet_notes[axis] = civet_var

            def _update_note(*_a, ps=p_src_var, pi=p_inv_var, ss=s_src_var, si=s_inv_var,
                             mv=mix_var, lv=lag_var, out=split_var):
                try:
                    sec = round(min(100.0, max(0.0, float(mv.get()))))
                except (tk.TclError, ValueError):
                    sec = 0
                pri = 100 - sec
                pl = f"Inv {ps.get()}" if pi.get() else ps.get()
                sl = f"Inv {ss.get()}" if si.get() else ss.get()
                try:
                    lag = round(float(lv.get()))
                except (tk.TclError, ValueError):
                    lag = 0
                lag_s = f" ({lag:+d} ms)" if lag else ""
                out.set(f"{pri}% {pl} / {sec}% {sl}{lag_s}")

            for v in (p_src_var, p_inv_var, s_src_var, s_inv_var, mix_var, lag_var):
                v.trace_add("write", _update_note)
            _update_note()

            ttk.Checkbutton(mixer, variable=en_var, command=self._push_and_save).grid(
                row=row_idx, column=1, sticky="w", padx=(0, 4)
            )
            bar = RangeBar(mixer, width=180, minimum_var=min_var, maximum_var=max_var, command=self._push_and_save)
            bar.grid(row=row_idx, column=2, sticky="ew", padx=(0, 6), pady=4)
            self._bars[axis] = bar

            for col_i, (var, frm, to, inc, width) in (
                (3, (min_var, 0.0, 1.0, 0.01, 5)),
                (4, (max_var, 0.0, 1.0, 0.01, 5)),
            ):
                sp = ttk.Spinbox(mixer, from_=frm, to=to, increment=inc, textvariable=var, width=width,
                                 command=self._push_and_save)
                sp.grid(row=row_idx, column=col_i, padx=(0, 3))
                sp.bind("<Return>", lambda _e: self._push_and_save())
                sp.bind("<FocusOut>", lambda _e: self._push_and_save())

            for col_i, (s_var, inv_var) in ((5, (p_src_var, p_inv_var)), (6, (s_src_var, s_inv_var))):
                cell = ttk.Frame(mixer)
                cell.grid(row=row_idx, column=col_i, sticky="w", padx=(0, 4), pady=2)
                cb = ttk.Combobox(cell, textvariable=s_var, values=MOTOR_DRIVER_SOURCES, state="readonly", width=13)
                cb.pack(anchor="w")
                cb.bind("<<ComboboxSelected>>", lambda _e: self._push_and_save())
                ttk.Checkbutton(cell, text="Invert", variable=inv_var, command=self._push_and_save).pack(
                    anchor="w", pady=(1, 0)
                )

            for col_i, (var, lo, hi, inc, width) in (
                (7, (mix_var, 0, 100, 5, 4)),
                (8, (lag_var, -500, 500, 10, 5)),
                (9, (damp_var, 0.0, 10.0, 0.05, 5)),
            ):
                sp = ttk.Spinbox(mixer, from_=lo, to=hi, increment=inc, textvariable=var, width=width,
                                 command=self._push_and_save)
                sp.grid(row=row_idx, column=col_i, padx=(0, 3))
                sp.bind("<Return>", lambda _e: self._push_and_save())
                sp.bind("<FocusOut>", lambda _e: self._push_and_save())

            live_var = tk.StringVar(value="0.0000")
            self._live_vars[axis] = live_var
            ttk.Label(mixer, textvariable=live_var, width=6, font=("TkDefaultFont", 9, "bold")).grid(
                row=row_idx, column=10, sticky="e"
            )

        # 4. Live Trace Canvas
        graph = ttk.LabelFrame(body, text="Live Output Trace (Cyan = Speed / Vibration · Amber = Twirl / Rotation)", padding=8)
        graph.pack(fill="both", expand=True)
        self._canvas = tk.Canvas(graph, height=160, background="#101e28", highlightthickness=0)
        self._canvas.pack(fill="both", expand=True)

        self._push_only()
        self._refresh()

    def _push_only(self) -> None:
        self.app._sync_motorbunny_from_vars()

    def _push_and_save(self) -> None:
        self.app._sync_motorbunny_from_vars()
        self.app._save_settings()

    def _connect(self) -> None:
        self._push_and_save()
        self.output.connect()

    def _draw_graph(self) -> None:
        c = self._canvas
        if not c.winfo_exists():
            return
        c.delete("all")
        w, h = max(120, c.winfo_width()), max(90, c.winfo_height())
        for lvl in (0.0, 0.5, 1.0):
            y = h - 18 - lvl * (h - 36)
            c.create_line(30, y, w - 10, y, fill="#29414f")
            c.create_text(26, y, text=f"{lvl * 100:g}", anchor="e", fill="#9db1bc", font=("TkDefaultFont", 8))
        now = time.monotonic()
        hist = list(self.control.output_history)
        if len(hist) >= 2:
            spd_pts = []
            twl_pts = []
            for t, spd, twl in hist:
                if now - 10.0 <= t <= now + 0.05:
                    x = w - 10 - (now - t) / 10.0 * (w - 40)
                    ys = h - 18 - min(1.0, max(0.0, spd)) * (h - 36)
                    yt = h - 18 - min(1.0, max(0.0, twl)) * (h - 36)
                    spd_pts.extend((x, ys))
                    twl_pts.extend((x, yt))
            if len(spd_pts) >= 4:
                c.create_line(*spd_pts, fill="#38bdf8", width=2)
            if len(twl_pts) >= 4:
                c.create_line(*twl_pts, fill="#f59e0b", width=2)
        c.create_text(36, 10, text="Speed (cyan)  ·  Twirl (amber)", anchor="w", fill="#cbd5e1", font=("TkDefaultFont", 8, "bold"))

    def _refresh(self) -> None:
        if not self.window.winfo_exists():
            return
        snap = self.control.snapshot()
        out = snap.get("output") or {}
        err = out.get("error")
        status_text = out.get("status") or "Disconnected"
        if err:
            status_text = f"{status_text} — {err}"
        self._status_lbl.configure(text=status_text, foreground="#b91c1c" if err else ("#0f766e" if out.get("connected") else "#1f2937"))
        self._live_vars["speed"].set(f"{snap['speed']:.4f}")
        self._live_vars["twirl"].set(f"{snap['twirl']:.4f}")
        self._bars["speed"].set_live_value(snap["speed"])
        self._bars["twirl"].set_live_value(snap["twirl"])

        civet = self.app.pressure_control
        self._civet_notes["speed"].set(f"Civet: {snap['speed_civet_factor'] * 100:.0f}%" if civet.mb_speed_enabled else "Civet: Off")
        self._civet_notes["twirl"].set(f"Civet: {snap['twirl_civet_factor'] * 100:.0f}%" if civet.mb_twirl_enabled else "Civet: Off")

        # Keep mirrored Speed & Twirl ranges synchronized cleanly if edited inside Civet window
        self.app._pull_motorbunny_ranges_to_vars()
        self._draw_graph()
        self._job = self.window.after(100, self._refresh)

    def close(self) -> None:
        if self._job is not None:
            self.window.after_cancel(self._job)
            self._job = None
        self.window.destroy()
