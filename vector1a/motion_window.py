"""Unified Pawprints Sensor & Biofeedback Curves Window (Movement Score OR Inclination Δ°).

Combines connection, battery, live movement/angle readout, baseline tracking (CivLow equivalent),
Up-direction calibration, and Civet-style 4-mode Biofeedback Presets (Escalate / Neutral /
De-escalate / Denial + Auto 20 s trend) into one direct window — no intermediate screen needed.
"""
from __future__ import annotations

import tkinter as tk
from tkinter import messagebox, ttk

from .pawprints_motion import DEFAULT_THRESHOLDS
from .pressure_control import CIVET_VOLUME_PRESETS, NUMBERS
from .pressure_window import BUTTON, CurveEditor, step_value


class MotionCurveEditor(CurveEditor):
    AXIS_TEXT, LOW_NAME, DRIVE_NAME, UNIT, DIGITS = "averaged movement score", "Low", "Movement", "", 1

    def sync_mode_labels(self, inclination: bool, unit_override: str | None = None) -> None:
        if unit_override == "mm/s":
            self.AXIS_TEXT = "averaged IMU speed (mm/s)"
            self.LOW_NAME = "Base Low"
            self.DRIVE_NAME = "IMU Speed"
            self.UNIT = " mm/s"
        elif inclination:
            self.AXIS_TEXT = "averaged inclination change (°)"
            self.LOW_NAME = "Base Low"
            self.DRIVE_NAME = "Inclination"
            self.UNIT = "°"
        else:
            self.AXIS_TEXT = "averaged movement score"
            self.LOW_NAME = "Low"
            self.DRIVE_NAME = "Movement"
            self.UNIT = ""


STEPS = dict(
    civ_low=0.5, civ_high=0.5, stroke_average=0.5, stroke_hold=1, stroke_recovery=1, stroke_deadband=1,
    stroke_min=5, stroke_track=10,
    vol_civ_low=0.5, vol_civ_high=0.5, vol_average=0.5, vol_hold=1, vol_recovery=0.5,
    vol_deadband=1, vol_min=5, vol_track=10,
    glide_civ_low=0.5, glide_civ_high=0.5, glide_average=0.5, glide_hold=1,
    glide_recovery=0.5, glide_deadband=1, glide_min=5, glide_track=10,
)
SCORE_RANGE = (-90, 500)


def rows(prefix: str, noun: str, inclination: bool = False, unit_override: str | None = None):
    low, high = (f"{prefix}civ_low", f"{prefix}civ_high") if prefix else ("civ_low", "civ_high")
    p = prefix or "stroke_"
    unit = f" ({unit_override})" if unit_override else (" (°)" if inclination else " (score)")
    return [
        (low, f"Base Low{unit}"),
        (high, f"Peak High{unit}"),
        (f"{p}track", "Base tracking seconds (0 = off)"),
        (f"{p}average", "Averaging seconds"),
        (f"{p}hold", "Hold before recovery seconds"),
        (f"{p}recovery", "Recovery seconds"),
        (f"{p}deadband", "Dead band % of the range"),
        (f"{p}min", f"Minimum {noun.lower()} %"),
    ]


def show(control, parent, stop_output, device_kind: str = "pawprints"):
    is_imu = (device_kind == "imu")
    unit_ov = "mm/s" if is_imu else None
    window = control.window = tk.Toplevel(parent)
    window.title(
        "ReStim IMU — Movement & Rhythm Biofeedback Curves"
        if is_imu
        else "Pawprints — Movement & Inclination Biofeedback Curves"
    )
    box = ttk.Frame(window, padding=14)
    box.pack(fill="both", expand=True)

    paw = getattr(control.sensor, "pawprints", None)
    levels = tuple(getattr(paw, "thresholds", DEFAULT_THRESHOLDS))
    conductor = getattr(control, "conductor", None)
    restim_sensors = getattr(conductor, "restim_sensors", None) if conductor is not None else None

    # ---- Top bar: Device Connect + Status + Live Readout ----
    conn_row = ttk.Frame(box)
    conn_row.pack(fill="x", pady=(0, 4))
    if not is_imu:
        ttk.Button(conn_row, text="Connect Pawprints", command=control.sensor.connect).pack(side="left", padx=(0, 4))
        ttk.Button(conn_row, text="Disconnect", command=control.sensor.disconnect).pack(side="left", padx=(0, 8))

    def _connect_imu() -> None:
        if restim_sensors is not None:
            restim_sensors.imu.connect()
            note.set("Reconnecting ReStim IMU (ws://localhost:12355/sensors/imu)…")
        elif is_imu and hasattr(control.sensor, "connect"):
            control.sensor.connect()
            note.set("Reconnecting ReStim IMU…")

    imu_btn = tk.Button(conn_row, text="ReStim IMU: Off", bg="#e2e8f0", fg="#0f172a", relief="groove", padx=8, pady=2, command=_connect_imu)
    imu_btn.pack(side="left", padx=(0, 8))

    if not is_imu and paw is not None and hasattr(paw, "show"):
        ttk.Button(conn_row, text="Movement Levels…", command=lambda: paw.show(window)).pack(side="left", padx=(0, 10))
    status = ttk.Label(conn_row, font=("Segoe UI", 9, "bold"), foreground="#0f766e")
    status.pack(side="left", fill="x", expand=True)

    routing_var = tk.StringVar(value="")
    ttk.Label(box, textvariable=routing_var, foreground="#334155", font=("Segoe UI", 8, "italic")).pack(anchor="w", pady=(0, 5))

    # ---- Drive Mode & Inclination Calibration Bar (Pawprints only) ----
    drive_row = ttk.Frame(box)
    if not is_imu:
        drive_row.pack(fill="x", pady=(0, 6))
    ttk.Label(drive_row, text="Drive input:", font=("Segoe UI", 9, "bold")).pack(side="left", padx=(0, 6))
    drive_var = tk.StringVar(value=str(control.settings.get("drive_mode") or "movement"))
    invert_var = tk.BooleanVar(value=bool(control.settings.get("invert_up", False)))

    entries: dict[str, tk.StringVar] = {}
    label_widgets: dict[str, ttk.Label] = {}
    editors: dict[str, MotionCurveEditor] = {}
    note = tk.StringVar()
    pending = {"after": None}
    hint_var = tk.StringVar()

    limits = {key: (lo, hi) for key, lo, hi in NUMBERS}
    for key in ("civ_low", "civ_high", "vol_civ_low", "vol_civ_high", "glide_civ_low", "glide_civ_high"):
        limits[key] = SCORE_RANGE

    def _is_inc() -> bool:
        return drive_var.get() == "inclination"

    def _refresh_mode_ui(apply_defaults: bool = False) -> None:
        inc = _is_inc()
        if inc:
            hint_var.set(
                "Inclination mode (°): 0° = zeroed baseline, positive (+Δ°) = moving in your Up direction "
                "(e.g. 0° → 20°). Set Base tracking (e.g. 60–120 s) so slow posture shifts track automatically."
            )
            if apply_defaults:
                # Switch to intuitive degree defaults when toggling into Inclination if still on score defaults
                try:
                    if float(entries["vol_civ_low"].get()) == 2.0 and float(entries["vol_civ_high"].get()) == 10.0:
                        entries["vol_civ_low"].set("0")
                        entries["vol_civ_high"].set("20")
                    if float(entries["vol_track"].get()) == 0.0:
                        entries["vol_track"].set("60")
                except Exception:
                    pass
        else:
            hint_var.set(
                f"Movement score mode: 0–{levels[0]:g} still, {levels[0]:g}–{levels[1]:g} shifting, "
                f"{levels[1]:g}–{levels[2]:g} moving, over {levels[2]:g} vigorous. With Civet on, both cuts multiply."
            )
        for prefix, noun in (("vol_", "Volume"), ("", "Stroke"), ("glide_", "Speed")):
            for rkey, rlbl in rows(prefix, noun, inclination=inc, unit_override=unit_ov):
                if rkey in label_widgets:
                    label_widgets[rkey].configure(text=rlbl)
        for ed in editors.values():
            ed.sync_mode_labels(inc, unit_override=unit_ov)
            ed.draw()

    def current_values():
        values = {k: v.get() for k, v in entries.items()}
        for key, (lo, hi) in limits.items():
            if key in values and not lo <= float(values[key]) <= hi:
                raise ValueError(f"{key} must be from {lo} to {hi}")
        return control.validate({
            **control.settings,
            **values,
            "drive_mode": drive_var.get(),
            "invert_up": bool(invert_var.get()),
            "inc_zone_neutral": float(zone_vars["inc_zone_neutral"].get()),
            "inc_zone_deescalate": float(zone_vars["inc_zone_deescalate"].get()),
            "inc_zone_denial": float(zone_vars["inc_zone_denial"].get()),
            **{key: editor.curve for key, editor in editors.items()},
        })

    def live_apply():
        pending["after"] = None
        try:
            control.configure(
                current_values(),
                control.enabled,
                control.stroke_enabled,
                control.glide_enabled,
            )
            control.save()
            note.set("Applied")
        except Exception as exc:
            note.set(f"Not applied: {exc}")

    def schedule_apply():
        note.set("Applying…")
        if pending["after"]:
            window.after_cancel(pending["after"])
        pending["after"] = window.after(450, live_apply)

    def _on_drive_change():
        control.settings["drive_mode"] = drive_var.get()
        control.settings["invert_up"] = bool(invert_var.get())
        if hasattr(control, "_sync_drive_mode"):
            control._sync_drive_mode()
        _refresh_mode_ui(apply_defaults=True)
        schedule_apply()

    ttk.Radiobutton(drive_row, text="Movement score", value="movement", variable=drive_var, command=_on_drive_change).pack(side="left", padx=(0, 8))
    ttk.Radiobutton(drive_row, text="Inclination change (Δ°)", value="inclination", variable=drive_var, command=_on_drive_change).pack(side="left", padx=(0, 10))

    def _zero_angle():
        if hasattr(control.sensor, "zero_inclination") and control.sensor.zero_inclination():
            note.set("Inclination zeroed (0.0°)")
        else:
            note.set("Connect Pawprints first to zero inclination")

    def _set_up_dir():
        if hasattr(control.sensor, "calibrate_up_direction") and control.sensor.calibrate_up_direction():
            inv = getattr(getattr(paw, "tracker", None), "up_sign", 1.0) < 0
            invert_var.set(inv)
            control.settings["invert_up"] = inv
            control.save()
            note.set(f"Up direction calibrated ({'inverted' if inv else 'normal'} — Up is now +Δ°)")
        else:
            note.set("Tilt at least 2° in your 'Up' direction from Zero, then click Set Up Direction")

    ttk.Button(drive_row, text="Zero Angle (0°)", command=_zero_angle).pack(side="left", padx=(0, 4))
    ttk.Button(drive_row, text="Set Up Direction", command=_set_up_dir).pack(side="left", padx=(0, 6))
    ttk.Checkbutton(drive_row, text="Invert Up", variable=invert_var, command=_on_drive_change).pack(side="left")

    ttk.Label(box, textvariable=hint_var, wraplength=980, foreground="#444").pack(anchor="w", pady=(0, 6))

    # ---- Movement Game Presets (Green Light 80->100%, Hold Still 80->60%, Amber Flat 80%) ----
    mm_row = ttk.Frame(box)
    mm_row.pack(fill="x", pady=(0, 6))
    ttk.Label(mm_row, text="Movement Mode (Semantic):", font=("Segoe UI", 9, "bold")).pack(side="left", padx=(0, 6))
    mm_btns: dict[str, tk.Button] = {}

    def _apply_motion_mode(mkey: str) -> None:
        if hasattr(control, "set_motion_mode"):
            res = control.set_motion_mode(mkey)
            drive_var.set("movement")
            _refresh_mode_ui(apply_defaults=False)
            if "vol_curve" in editors:
                editors["vol_curve"].draw()
            note.set(f"Movement Mode: {res['label']}")
            _refresh_mm_highlights()

    for mkey, mlabel in (
        ("punish_motion", "🔴 Red Light (Hold Still)"),
        ("neutral", "🟡 Amber (Flat 80%)"),
        ("thrust_reward", "🟢 Green Light (Thrust Sync)"),
    ):
        b = tk.Button(mm_row, text=mlabel, relief="groove", padx=8, pady=2, command=lambda k=mkey: _apply_motion_mode(k))
        b.pack(side="left", padx=(0, 5))
        mm_btns[mkey] = b

    auto_plan_var = tk.BooleanVar(value=bool(getattr(conductor, "auto_plan_enabled", False)))
    hold_s_var = tk.StringVar(value=f"{float(getattr(conductor, 'min_dwell_seconds', 60.0)):g}")

    def _on_auto_plan_toggle(_e=None) -> None:
        if conductor is not None:
            try:
                hs = max(10.0, min(600.0, float(hold_s_var.get())))
            except ValueError:
                hs = 60.0
                hold_s_var.set("60")
            conductor.set_auto_plan(bool(auto_plan_var.get()), hold_seconds=hs)
            note.set(f"Funscript Auto-Plan ON (min {int(hs)}s)" if auto_plan_var.get() else "Funscript Auto-Plan OFF")

    ttk.Checkbutton(mm_row, text="Auto-Plan (Funscript)", variable=auto_plan_var, command=_on_auto_plan_toggle).pack(side="left", padx=(8, 4))
    ttk.Label(mm_row, text="Hold(s):").pack(side="left")
    hold_entry = ttk.Entry(mm_row, textvariable=hold_s_var, width=4, justify="center")
    hold_entry.pack(side="left", padx=(2, 6))
    hold_entry.bind("<Return>", _on_auto_plan_toggle)
    hold_entry.bind("<FocusOut>", _on_auto_plan_toggle)

    def _open_overlay() -> None:
        from .traffic_light_overlay import open_overlay
        open_overlay(window, control)

    ttk.Button(mm_row, text="Rhythm Bar Overlay", command=_open_overlay).pack(side="left")

    def _refresh_mm_highlights() -> None:
        cur = str(getattr(control, "motion_mode", "neutral") or "neutral").lower()
        for k, b in mm_btns.items():
            if k == cur and not _is_inc():
                b.configure(bg="#0284c7", fg="white")
            else:
                b.configure(bg="#e2e8f0", fg="#0f172a")

    # ---- Biofeedback Curve Presets (same 4 graphs + Auto 20 s state machine as Civet!) ----
    preset_row = ttk.Frame(box)
    preset_row.pack(fill="x", pady=(0, 6))
    ttk.Label(preset_row, text="Biofeedback Preset:", font=("Segoe UI", 9, "bold")).pack(side="left", padx=(0, 6))
    preset_btns: dict[str, tk.Button] = {}

    def _apply_preset(mode_key: str) -> None:
        if hasattr(control, "set_volume_preset"):
            control.set_volume_preset(mode_key)
            control.save()
            entries["vol_civ_low"].set(f"{control.settings['vol_civ_low']:g}")
            entries["vol_civ_high"].set(f"{control.settings['vol_civ_high']:g}")
            if "vol_curve" in editors:
                editors["vol_curve"].draw()
            note.set(f"Preset: {mode_key.title()}")
            _refresh_preset_highlights()

    for mkey, mlabel in (("escalate", "Escalate"), ("neutral", "Neutral"), ("deescalate", "De-escalate"), ("denial", "Denial")):
        if mkey in CIVET_VOLUME_PRESETS:
            b = tk.Button(preset_row, text=mlabel, relief="groove", padx=8, pady=2, command=lambda k=mkey: _apply_preset(k))
            b.pack(side="left", padx=(0, 4))
            preset_btns[mkey] = b

    auto_var = tk.BooleanVar(value=bool(getattr(control, "auto_civet_mode", False)))
    denial_var = tk.BooleanVar(value=bool(getattr(control, "auto_civet_denial_arc", False)))

    def _on_auto_toggle() -> None:
        if hasattr(control, "set_auto_mode"):
            control.set_auto_mode(enabled=bool(auto_var.get()), denial_arc=bool(denial_var.get()))
            control.save()
            note.set("Auto 20 s Biofeedback ON" if auto_var.get() else "Auto Biofeedback OFF")

    ttk.Checkbutton(preset_row, text="Auto Mode (Zones / 20s)", variable=auto_var, command=_on_auto_toggle).pack(side="left", padx=(10, 6))
    ttk.Checkbutton(preset_row, text="Denial Arc", variable=denial_var, command=_on_auto_toggle).pack(side="left")

    # ---- Settable Inclination Degree Zones (Pawprints only) ----
    zone_row = ttk.Frame(box)
    if not is_imu:
        zone_row.pack(fill="x", pady=(0, 6))
    ttk.Label(zone_row, text="Inclination Zones (°):", font=("Segoe UI", 9, "bold")).pack(side="left", padx=(0, 6))
    zone_vars = {
        "inc_zone_neutral": tk.StringVar(value=f"{control.settings.get('inc_zone_neutral', 20.0):g}"),
        "inc_zone_deescalate": tk.StringVar(value=f"{control.settings.get('inc_zone_deescalate', 40.0):g}"),
        "inc_zone_denial": tk.StringVar(value=f"{control.settings.get('inc_zone_denial', 60.0):g}"),
    }
    ttk.Label(zone_row, text="Escalate <").pack(side="left")
    e_z1 = ttk.Entry(zone_row, textvariable=zone_vars["inc_zone_neutral"], width=5, justify="center")
    e_z1.pack(side="left", padx=3)
    ttk.Label(zone_row, text="° < Neutral <").pack(side="left")
    e_z2 = ttk.Entry(zone_row, textvariable=zone_vars["inc_zone_deescalate"], width=5, justify="center")
    e_z2.pack(side="left", padx=3)
    ttk.Label(zone_row, text="° < De-escalate <").pack(side="left")
    e_z3 = ttk.Entry(zone_row, textvariable=zone_vars["inc_zone_denial"], width=5, justify="center")
    e_z3.pack(side="left", padx=3)
    ttk.Label(zone_row, text="° ≤ Denial").pack(side="left", padx=(0, 8))
    for ez in (e_z1, e_z2, e_z3):
        ez.bind("<Return>", lambda _e: schedule_apply())
    ttk.Button(zone_row, text="Apply Zones", command=schedule_apply).pack(side="left")

    def _refresh_preset_highlights() -> None:
        cur = str(getattr(control, "civet_mode", "") or "").lower()
        for k, b in preset_btns.items():
            if k == cur:
                b.configure(bg="#0d9488", fg="white")
            else:
                b.configure(bg="#e2e8f0", fg="#0f172a")

    def step(key, direction):
        lo, hi = limits[key]
        entries[key].set(step_value(entries[key].get(), direction * STEPS[key], lo, hi))
        schedule_apply()

    def field(parent_frame, key, label):
        line = ttk.Frame(parent_frame)
        line.pack(fill="x", pady=1)
        lbl = ttk.Label(line, text=label, width=30)
        lbl.pack(side="left", padx=(0, 4))
        label_widgets[key] = lbl
        entries[key] = tk.StringVar(value=f"{control.settings[key]:g}")
        tk.Button(line, text="−", command=lambda: step(key, -1), **BUTTON).pack(side="left")
        entry = ttk.Entry(line, textvariable=entries[key], width=8, justify="center")
        entry.pack(side="left", padx=3)
        entry.bind("<Return>", lambda e: schedule_apply())
        tk.Button(line, text="+", command=lambda: step(key, 1), **BUTTON).pack(side="left", padx=(0, 14))

    tabs = ttk.Notebook(box)
    tabs.pack(fill="both", expand=True)
    flags: dict[str, tk.BooleanVar] = {}

    def tab(title, flag, enabled, prefix, key, noun, note_text, extra_prostate: bool = False):
        frame = ttk.Frame(tabs, padding=(10, 8))
        tabs.add(frame, text=title)
        left = ttk.Frame(frame)
        left.pack(side="left", fill="y", anchor="n")
        right = ttk.Frame(frame)
        right.pack(side="left", fill="both", expand=True, padx=(20, 0))
        flags[flag] = tk.BooleanVar(value=enabled)
        dev_lbl = "ReStim IMU" if is_imu else "Pawprints"
        ttk.Checkbutton(left, text=f"Enable {title} from {dev_lbl}", variable=flags[flag]).pack(anchor="w", pady=(0, 2))
        if extra_prostate:
            flags["prostate_vol"] = tk.BooleanVar(value=bool(getattr(control, "prostate_vol_enabled", False)))
            ttk.Checkbutton(left, text="Enable Prostate Volume Curve (opposing in Denial)", variable=flags["prostate_vol"]).pack(anchor="w", pady=(0, 4))
        for row_key, label in rows(prefix, noun, inclination=_is_inc(), unit_override=unit_ov):
            field(left, row_key, label)
        editors[key] = MotionCurveEditor(right, control, window, key, prefix, f"{title} curve", noun)
        editors[key].sync_mode_labels(_is_inc(), unit_override=unit_ov)
        ttk.Label(right, text=note_text, wraplength=620, foreground="#444").pack(anchor="w", pady=(6, 0))

    tab(
        "Restim volume", "volume", control.enabled, "vol_", "vol_curve", "Volume",
        "Scales Restim volume at the final send, after Gwendolyn's level band and together with the Civet. "
        "In Inclination mode with Auto 20 s + Denial Arc, falling angle escalates, steady holds neutral, "
        "rising angle de-escalates, and sustained rise enters Denial.",
        extra_prostate=True,
    )
    tab(
        "Handy stroke", "stroke", control.stroke_enabled, "", "stroke_curve", "Stroke",
        "Scales Handy stroke from movement or inclination change.",
    )
    tab(
        "VacuGlide speed", "glide", control.glide_enabled, "glide_", "glide_curve", "Speed",
        "Scales whatever VacuGlide runs; 0% rests the motor.",
    )

    def apply():
        try:
            values = current_values()
            if control.enabled and not flags["volume"].get():
                stop_output()
            if "prostate_vol" in flags and hasattr(control, "prostate_vol_enabled"):
                control.prostate_vol_enabled = bool(flags["prostate_vol"].get())
            control.configure(values, flags["volume"].get(), flags["stroke"].get(), flags["glide"].get())
            control.save()
            note.set("Applied")
        except Exception as exc:
            messagebox.showerror("Pawprints curves", str(exc), parent=window)

    bottom = ttk.Frame(box)
    bottom.pack(fill="x", pady=(8, 0))
    ttk.Button(bottom, text="Apply settings", command=apply).pack(side="left")
    ttk.Label(bottom, textvariable=note, foreground="#0f766e").pack(side="left", padx=8)
    ttk.Label(
        bottom,
        text="Hold Pawprints button until lights alternate white/blue, then click Connect. Curve edits apply immediately; Enable boxes need Apply.",
        wraplength=640,
        foreground="#444",
    ).pack(side="left", padx=(12, 0))

    _refresh_mode_ui(apply_defaults=False)
    _refresh_preset_highlights()

    def refresh():
        if not window.winfo_exists():
            return
        control.stroke_advance()
        if control.enabled or getattr(control, "prostate_vol_enabled", False):
            control.target()
        elif conductor is not None:
            conductor.tick()
        if control.glide_enabled:
            control.glide_factor()
        state = control.snapshot()
        sensor = state["sensor"]
        paw_fresh = bool(sensor.get("fresh"))
        imu_snap = restim_sensors.imu.snapshot() if restim_sensors is not None else {}
        imu_fresh = bool(imu_snap.get("fresh"))
        if imu_fresh:
            imu_v = float(imu_snap.get("velocity_mm_s") or 0.0)
            imu_btn.configure(text=f"ReStim IMU: Live ({imu_v:.0f} mm/s)", bg="#16a34a", fg="white")
        else:
            imu_btn.configure(text="ReStim IMU: Off", bg="#e2e8f0", fg="#0f172a")

        if paw_fresh and imu_fresh:
            routing_var.set("Active routing: ReStim IMU (hip thrust pos/vel) → Green Light Sync  ·  Pawprints (accel + 3-axis angle) → Volume Curves & Inclination")
        elif imu_fresh:
            routing_var.set("Active routing: ReStim IMU (hip thrust pos/vel) → Green Light Sync  (Connect Pawprints for volume curves / inclination)")
        elif paw_fresh:
            routing_var.set("Active routing: Pawprints (accel + 3-axis angle) → Volume Curves, Inclination & Green Light Sync")
        else:
            routing_var.set("Sensors: Pawprints gives acceleration + 3-axis inclination angle; ReStim IMU gives belt hip-thrust position (mm) & velocity (mm/s).")

        bat = f" · Battery {sensor['battery']}%" if sensor.get("battery") is not None else ""
        if paw_fresh:
            st_lbl = str(sensor.get("state") or "Active").title()
            inc_d = sensor.get("inclination_delta_deg")
            inc_txt = f" · Hinge Δ{inc_d:+.1f}°" if inc_d is not None else ""
            sc_txt = f" · Drive {sensor['pressure_kpa']:.1f}{'°' if _is_inc() else ''}" if sensor.get("pressure_kpa") is not None else ""
            auto_txt = ""
            if getattr(control, "auto_civet_mode", False):
                tr = getattr(control, "trend_20s", "stable")
                cm = getattr(control, "civet_mode", "neutral")
                auto_txt = f" · Auto: {cm} ({tr})"
            sync_txt = ""
            if conductor is not None:
                cs = conductor.snapshot()
                ts = cs.get("thrust_sync") or {}
                if cs.get("l0_hz", 0.0) > 0:
                    sync_txt = f" · L0 {cs['l0_hz']:.1f}Hz · Sync: {ts.get('status')} ({int(float(ts.get('score', 0))*100)}%)"
            status.configure(text=f"Connected{bat} · {st_lbl}{sc_txt}{inc_txt}{auto_txt}{sync_txt}")
        else:
            status.configure(text=f"{sensor.get('status') or 'Disconnected'}{bat}")
        _refresh_preset_highlights()
        _refresh_mm_highlights()
        for ed in editors.values():
            ed.draw()
        window.after(200, refresh)

    refresh()
