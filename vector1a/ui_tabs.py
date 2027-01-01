"""Tabbed workspace builders for Vector 1A's simplified interface."""
from __future__ import annotations

import time
import tkinter as tk
from tkinter import ttk

from .diagnostics_panel import DiagnosticsPanel
from .mfp_lookahead import AXIS_CHOICES as MFP_LOOKAHEAD_AXES
from .engine import (
    ENVELOPE_MAX_TAU,
    PRIMARY_PULSE_AXES,
    PROSTATE_STROKE_AXES,
    PULSE_CHANNEL_SOURCES,
    PULSE_SYMPHONY_PRESETS,
)
from .envelope import COMPENSATION_MODES
from .fourphase import ELECTRODE_ORDERS, SPATIAL_MODELS
from .l0_shaping import BIAS_MODES, SHAPING_MODES
from .motion import numbered_mode_box, prostate_mode_box
from .motorbunny_panel import show_motorbunny_panel
from .output_panel import show_outputs
from .passage_ui import show_passages
from .prostate_harmony import DEFAULT_HARMONY_LABEL, HARMONY_LABELS, guide_text as harmony_guide_text, resolve_harmony
from .range_bar import RangeBar
from .response_panel import build_volume_response
from .sequence_ui import show_sequences
from .timeline import FunscriptTimeline
from .conductor_ui import ConductorScoreRibbon
from .event_planner import DENSITY_CHOICES as EVENT_PLAN_DENSITIES
from .timing_variation import STYLES as TIMING_STYLES
from .ui_helpers import ScrollableTab, add_help_badge


def build_tabs(app) -> None:
    """Create a high-contrast segmented tab bar + 5-tab workspace inside app.root row 1."""
    style = ttk.Style(app.root)
    style.layout("Flat.TNotebook.Tab", [])
    style.configure("Flat.TNotebook", borderwidth=0, tabmargins=0)

    workspace = ttk.Frame(app.root)
    workspace.grid(row=1, column=0, sticky="nsew", padx=8, pady=(0, 8))
    workspace.columnconfigure(0, weight=1)
    workspace.rowconfigure(1, weight=1)

    tab_bar = tk.Frame(workspace, background="#cbd5e1", padx=3, pady=3)
    tab_bar.grid(row=0, column=0, sticky="ew", pady=(0, 4))
    app._tab_bar = tab_bar

    notebook = ttk.Notebook(workspace, style="Flat.TNotebook")
    notebook.grid(row=1, column=0, sticky="nsew")
    app.main_notebook = notebook
    app.content = notebook
    app._workspace_frame = workspace
    app.tabs = {}
    app.tab_scrolls = {}
    app.area_targets = {}
    app.tab_buttons = {}

    specs = (
        ("session", "Session & Connections", True, build_session_tab),
        ("live", "Live Feel", True, build_live_feel_tab),
        ("signal", "Signal & Spatial", True, build_signal_spatial_tab),
        ("automation", "Automation & Input", True, build_automation_tab),
        ("diagnostics", "Diagnostics & Logs", False, build_diagnostics_tab),
    )

    def sync_tab_styles(_event=None) -> None:
        try:
            current = notebook.index("current")
        except tk.TclError:
            return
        for idx, btn in enumerate(app.tab_buttons.values()):
            if idx == current:
                btn.configure(
                    background="#1d4ed8", foreground="#ffffff",
                    activebackground="#1e40af", activeforeground="#ffffff",
                    font=("TkDefaultFont", 9, "bold"), relief="sunken",
                )
            else:
                btn.configure(
                    background="#e2e8f0", foreground="#1e293b",
                    activebackground="#cbd5e1", activeforeground="#0f172a",
                    font=("TkDefaultFont", 9, "normal"), relief="raised",
                )

    for idx, (key, title, scrollable, builder) in enumerate(specs):
        tab_bar.columnconfigure(idx, weight=1, uniform="workspace_tabs")
        btn = tk.Button(
            tab_bar, text=title, command=lambda i=idx: notebook.select(i),
            borderwidth=1, padx=10, pady=5, cursor="hand2",
        )
        btn.grid(row=0, column=idx, sticky="ew", padx=(0, 3) if idx < len(specs) - 1 else 0)
        app.tab_buttons[key] = btn

        if scrollable:
            container = ScrollableTab(notebook, padding=12)
            notebook.add(container, text=title)
            builder(app, container.body)
            container.bind_wheel_recursive()
            app.tabs[key] = container.body
            app.tab_scrolls[key] = container
        else:
            container = ttk.Frame(notebook, padding=10)
            notebook.add(container, text=title)
            builder(app, container)
            app.tabs[key] = container

    notebook.bind("<<NotebookTabChanged>>", sync_tab_styles, add="+")
    app._sync_tab_styles = sync_tab_styles
    notebook.select(0)
    sync_tab_styles()

    app._simple_view = build_simple_view(app, workspace)
    app._simple_view.grid(row=0, column=0, rowspan=2, sticky="nsew")
    app._simple_view.grid_remove()


def build_simple_view(app, parent: tk.Widget) -> ttk.Frame:
    """Clean, cockpit-free Easy Mode view with a 3-step checklist and 4 essential controls."""
    outer = ttk.Frame(parent, padding=14)
    outer.columnconfigure(0, weight=1)

    banner = tk.Frame(outer, background="#eff6ff", padx=12, pady=10, highlightthickness=1, highlightbackground="#bfdbfe")
    banner.grid(row=0, column=0, sticky="ew", pady=(0, 12))
    tk.Label(
        banner,
        text="Vector 1A — Easy Mode",
        background="#eff6ff", foreground="#1e3a8a",
        font=("TkDefaultFont", 12, "bold"),
    ).pack(anchor="w")
    tk.Label(
        banner,
        text="Just the essentials to get running in under 2 minutes. All advanced tuning tabs stay one click away.",
        background="#eff6ff", foreground="#1e40af",
        font=("TkDefaultFont", 9),
    ).pack(anchor="w", pady=(2, 0))

    # Card 1: 3-Step Quick Start
    steps = ttk.LabelFrame(outer, text="3-Step Quick Start", padding=12)
    steps.grid(row=1, column=0, sticky="ew", pady=(0, 12))
    steps.columnconfigure(2, weight=1)

    # Step 1: Connect ReStim
    tk.Label(steps, text=" 1 ", background="#1d4ed8", foreground="#ffffff", font=("TkDefaultFont", 9, "bold")).grid(row=0, column=0, padx=(0, 8), pady=5)
    ttk.Label(steps, text="Connect ReStim:", font=("TkDefaultFont", 9, "bold")).grid(row=0, column=1, sticky="w", padx=(0, 8))
    s1 = ttk.Frame(steps)
    s1.grid(row=0, column=2, sticky="ew", pady=5)
    ttk.Button(s1, text="Connect Primary ReStim", command=app.connect_restim).pack(side="left", padx=(0, 6))
    ttk.Button(s1, text="Connect Prostate (optional)", command=app.connect_prostate).pack(side="left", padx=(0, 10))
    ttk.Label(s1, textvariable=app.restim_status, foreground="#334155").pack(side="left")

    # Step 2: Motion Source
    tk.Label(steps, text=" 2 ", background="#0f766e", foreground="#ffffff", font=("TkDefaultFont", 9, "bold")).grid(row=1, column=0, padx=(0, 8), pady=5)
    ttk.Label(steps, text="Choose Motion:", font=("TkDefaultFont", 9, "bold")).grid(row=1, column=1, sticky="w", padx=(0, 8))
    s2 = ttk.Frame(steps)
    s2.grid(row=1, column=2, sticky="ew", pady=5)
    ttk.Button(s2, text="Load Funscript…", command=app._timeline_browse).pack(side="left", padx=(0, 6))
    ttk.Button(s2, text="Start MFP Input", command=app.start_listener).pack(side="left", padx=(0, 10))
    ttk.Label(s2, textvariable=app.timeline_file_display, foreground="#334155").pack(side="left")

    # Step 3: Start / Stop
    tk.Label(steps, text=" 3 ", background="#15803d", foreground="#ffffff", font=("TkDefaultFont", 9, "bold")).grid(row=2, column=0, padx=(0, 8), pady=5)
    ttk.Label(steps, text="Session Control:", font=("TkDefaultFont", 9, "bold")).grid(row=2, column=1, sticky="w", padx=(0, 8))
    s3 = ttk.Frame(steps)
    s3.grid(row=2, column=2, sticky="ew", pady=5)
    ttk.Button(s3, text="Start / Resume", command=app.resume).pack(side="left", padx=(0, 6))
    ttk.Button(s3, text="Neutral (Pause Feel)", command=app.neutral).pack(side="left", padx=(0, 6))
    tk.Button(
        s3, text="STOP ALL", command=app.stop,
        background="#b91c1c", foreground="#ffffff", activebackground="#991b1b",
        activeforeground="#ffffff", relief="flat", padx=12, pady=3,
        font=("TkDefaultFont", 9, "bold"), cursor="hand2",
    ).pack(side="left", padx=(0, 10))

    # Card 2: Essential Feel Controls (just 4 clean controls)
    feel = ttk.LabelFrame(outer, text="Essential Feel Controls", padding=12)
    feel.grid(row=2, column=0, sticky="ew", pady=(0, 12))
    feel.columnconfigure(1, weight=1)

    ttk.Label(feel, text="Base Volume (0–100%):").grid(row=0, column=0, sticky="w", padx=(0, 10), pady=6)
    vol_row = ttk.Frame(feel)
    vol_row.grid(row=0, column=1, sticky="ew", pady=6)
    vol_scale = ttk.Scale(
        vol_row, from_=0.0, to=1.0, variable=app.volume,
        command=lambda _v: app.applier.schedule(),
    )
    vol_scale.pack(side="left", fill="x", expand=True, padx=(0, 8))
    vol_spin = ttk.Spinbox(vol_row, from_=0.0, to=1.0, increment=0.05, textvariable=app.volume, width=6)
    vol_spin.pack(side="left")
    app.applier.bind_spinbox(vol_spin)

    ttk.Label(feel, text="Top Focus (4-phase):").grid(row=1, column=0, sticky="w", padx=(0, 10), pady=6)
    top_box = ttk.Combobox(
        feel, textvariable=app.director_top_focus,
        values=app.TOP_FOCUS_PROFILE_NAMES, state="readonly", width=26,
    )
    top_box.grid(row=1, column=1, sticky="w", pady=6)
    app.applier.bind_combobox(top_box)

    ttk.Label(feel, text="Feel / Symphony Mix:").grid(row=2, column=0, sticky="w", padx=(0, 10), pady=6)
    mix_box = ttk.Combobox(
        feel, textvariable=app.pulse_symphony_preset,
        values=tuple(PULSE_SYMPHONY_PRESETS.keys()), state="readonly", width=26,
    )
    mix_box.grid(row=2, column=1, sticky="w", pady=6)
    mix_box.bind("<<ComboboxSelected>>", lambda _e: app._apply_pulse_symphony_preset())

    ttk.Label(feel, text="Stroke Bias:").grid(row=3, column=0, sticky="w", padx=(0, 10), pady=6)
    bias_box = ttk.Combobox(
        feel, textvariable=app.l0_bias_mode,
        values=BIAS_MODES, state="readonly", width=26,
    )
    bias_box.grid(row=3, column=1, sticky="w", pady=6)
    app.applier.bind_combobox(bias_box)

    # Card 3: Optional AI Director & Help
    footer = ttk.Frame(outer)
    footer.grid(row=3, column=0, sticky="ew")
    ttk.Button(
        footer,
        text="Copy AI Setup Guide (for Claude / ChatGPT)",
        command=app.copy_ai_setup_guide,
    ).pack(side="left", padx=(0, 8))
    ttk.Button(
        footer,
        text="Quick Setup Guide",
        command=app.show_setup_guide,
    ).pack(side="left")
    ttk.Button(
        footer,
        text="Open Full Cockpit (All 5 Tabs) →",
        command=lambda: (app.simple_mode.set(False), app._on_simple_mode_changed()),
    ).pack(side="right")

    return outer


# Primary Spatial and Top Focus shape the E1-E4 electrodes, so they only exist on 4-phase output.
FOUR_PHASE_ONLY_NOTE = "Primary spatial and Top focus only affect a 4-phase (E1–E4) primary output."
FOUR_PHASE_NOTE_COLOUR = "#92400e"


def _card(parent: tk.Widget, title: str, row: int, col: int = 0, *, columnspan: int = 1, pady=(0, 10), padx=0) -> ttk.LabelFrame:
    frame = ttk.LabelFrame(parent, text=title, padding=10)
    frame.grid(row=row, column=col, columnspan=columnspan, sticky="nsew", pady=pady, padx=padx)
    return frame


def build_session_tab(app, body: ttk.Frame) -> None:
    """Tab 1: Consolidated connections, MFP input, funscript timeline, startup & peripherals."""
    body.columnconfigure(0, weight=1, uniform="session_cols")
    body.columnconfigure(1, weight=1, uniform="session_cols")

    # Card 1: MultiFunPlayer Input
    mfp = _card(body, "MultiFunPlayer Input", 0, 0, padx=(0, 6))
    app.area_targets["MultiFunPlayer input"] = ("session", mfp)
    ttk.Label(mfp, text="Bind address").grid(row=0, column=0, sticky="w")
    ttk.Entry(mfp, textvariable=app.mfp_host, width=16).grid(row=0, column=1, padx=5, sticky="w")
    ttk.Label(mfp, text="Port").grid(row=0, column=2, sticky="e")
    ttk.Spinbox(mfp, from_=1, to=65535, textvariable=app.mfp_port, width=7).grid(row=0, column=3, padx=5, sticky="w")
    btns = ttk.Frame(mfp)
    btns.grid(row=1, column=0, columnspan=4, sticky="w", pady=(8, 4))
    ttk.Button(btns, text="Start listener", command=app.start_listener).pack(side="left", padx=(0, 6))
    ttk.Button(btns, text="Stop listener", command=app.listener.stop).pack(side="left")
    ttk.Label(mfp, textvariable=app.mfp_status, width=1, anchor="w").grid(
        row=2, column=0, columnspan=4, sticky="ew", pady=(2, 0)
    )
    ttk.Label(mfp, textvariable=app.authored_axes_status, foreground="#4b5563", width=1, anchor="w").grid(
        row=3, column=0, columnspan=4, sticky="ew", pady=(2, 0)
    )
    ttk.Label(mfp, text="TCP / UDP / WebSocket (/ws) on this port.", foreground="#6b7280").grid(
        row=4, column=0, columnspan=4, sticky="w", pady=(4, 0)
    )
    # v107: an MFP axis linked to L0 with a negative offset (e.g. A1 at -60 s) gives Vector a lookahead.
    ttk.Label(mfp, text="Lookahead axis").grid(row=5, column=0, sticky="w", pady=(8, 0))
    lookahead_box = ttk.Combobox(mfp, textvariable=app.mfp_lookahead_axis, values=list(MFP_LOOKAHEAD_AXES),
                                 state="readonly", width=6)
    lookahead_box.grid(row=5, column=1, padx=5, sticky="w", pady=(8, 0))
    ttk.Label(mfp, textvariable=app.mfp_lookahead_status, foreground="#4b5563", width=1, anchor="w").grid(
        row=6, column=0, columnspan=4, sticky="ew", pady=(2, 0)
    )
    ttk.Label(mfp, text="In MultiFunPlayer: add the axis to the output, link it to L0 and give it a "
                        "negative offset (e.g. -60 s). Vector finds the exact offset itself.",
              foreground="#6b7280", wraplength=420, justify="left").grid(
        row=7, column=0, columnspan=4, sticky="w", pady=(2, 0)
    )
    ttk.Separator(mfp, orient="horizontal").grid(row=8, column=0, columnspan=4, sticky="ew", pady=(10, 8))
    bp_row = ttk.Frame(mfp)
    bp_row.grid(row=9, column=0, columnspan=4, sticky="w")
    ttk.Label(bp_row, text="Direct Web / FapTap (Intiface / OSR WS)", font=("TkDefaultFont", 9, "bold")).pack(side="left", padx=(0, 8))
    ttk.Label(bp_row, text="Port:").pack(side="left")
    ttk.Spinbox(bp_row, from_=1, to=65535, textvariable=app.buttplug_port, width=6).pack(side="left", padx=(3, 8))
    ttk.Button(bp_row, text="Start Web Input", command=app.start_buttplug_server).pack(side="left", padx=(0, 5))
    ttk.Button(bp_row, text="Stop", command=app.stop_buttplug_server).pack(side="left")
    ttk.Label(mfp, textvariable=app.buttplug_status, foreground="#0f766e", width=1, anchor="w").grid(
        row=10, column=0, columnspan=4, sticky="ew", pady=(4, 0)
    )
    ttk.Label(
        mfp,
        text="No MFP needed: click Start Web Input, then on FapTap pick Connect → Intiface (ws://127.0.0.1:12345) "
             "and select 'Vector 1A'. Tip: set Lookahead to 0–0.2 s and turn off Stroke phase texture for smooth browser sync.",
        foreground="#6b7280", wraplength=420, justify="left",
    ).grid(row=11, column=0, columnspan=4, sticky="w", pady=(2, 0))
    mfp.columnconfigure(1, weight=1)

    # Card 2: ReStim Outputs
    restim = _card(body, "ReStim Outputs", 0, 1, padx=(6, 0))
    app.area_targets["ReStim output"] = ("session", restim)
    ttk.Label(restim, text="Primary WS").grid(row=0, column=0, sticky="w")
    ttk.Entry(restim, textvariable=app.restim_host, width=15).grid(row=0, column=1, padx=5, sticky="w")
    ttk.Label(restim, text="Port").grid(row=0, column=2, sticky="e")
    ttk.Spinbox(restim, from_=1, to=65535, textvariable=app.restim_port, width=7).grid(row=0, column=3, padx=5, sticky="w")
    p_btns = ttk.Frame(restim)
    p_btns.grid(row=1, column=0, columnspan=4, sticky="w", pady=(6, 2))
    ttk.Button(p_btns, text="Connect Primary", command=app.connect_restim).pack(side="left", padx=(0, 6))
    ttk.Button(p_btns, text="Disconnect", command=app.disconnect_restim).pack(side="left")
    ttk.Label(restim, textvariable=app.restim_status, width=1, anchor="w").grid(
        row=2, column=0, columnspan=4, sticky="ew", pady=(0, 6)
    )

    ttk.Label(restim, text="Prostate WS").grid(row=3, column=0, sticky="w")
    ttk.Entry(restim, textvariable=app.prostate_host, width=15).grid(row=3, column=1, padx=5, sticky="w")
    ttk.Label(restim, text="Port").grid(row=3, column=2, sticky="e")
    ttk.Spinbox(restim, from_=1, to=65535, textvariable=app.prostate_port, width=7).grid(row=3, column=3, padx=5, sticky="w")
    s_btns = ttk.Frame(restim)
    s_btns.grid(row=4, column=0, columnspan=4, sticky="w", pady=(6, 2))
    ttk.Button(s_btns, text="Connect Prostate", command=app.connect_prostate).pack(side="left", padx=(0, 6))
    ttk.Button(s_btns, text="Disconnect", command=app.disconnect_prostate).pack(side="left")
    ttk.Label(restim, textvariable=app.prostate_status, width=1, anchor="w").grid(
        row=5, column=0, columnspan=4, sticky="ew"
    )
    restim.columnconfigure(1, weight=1)

    # Card 3: Funscript & Media Player Timeline (promoted out of Director popup!)
    tl = _card(body, "Funscript & Media Player Sync", 1, 0, columnspan=2)
    app.area_targets["Funscript Timeline"] = ("session", tl)
    tl.columnconfigure(1, weight=1)
    tl.columnconfigure(3, weight=1)
    ttk.Label(tl, text="Loaded funscript").grid(row=0, column=0, sticky="w")
    ttk.Label(tl, textvariable=app.timeline_file_display, anchor="w", foreground="#1f2937").grid(
        row=0, column=1, columnspan=4, sticky="ew", padx=6
    )
    ttk.Button(tl, text="Load funscript…", command=app._timeline_browse).grid(row=0, column=5, sticky="e")

    ttk.Label(tl, text="Clock source").grid(row=1, column=0, sticky="w", pady=(8, 2))
    clock = ttk.Combobox(
        tl, textvariable=app.timeline_clock_source, state="readonly", width=22,
        values=(
            FunscriptTimeline.CLOCK_AUTO, FunscriptTimeline.CLOCK_VLC,
            FunscriptTimeline.CLOCK_MPC, FunscriptTimeline.CLOCK_MPV,
            FunscriptTimeline.CLOCK_MFP, FunscriptTimeline.CLOCK_MANUAL,
        ),
    )
    clock.grid(row=1, column=1, sticky="w", padx=6, pady=(8, 2))
    clock.bind("<<ComboboxSelected>>", lambda _e: app._timeline_clock_changed())

    ttk.Label(tl, text="Interpolation").grid(row=1, column=2, sticky="e", pady=(8, 2))
    interp = ttk.Combobox(
        tl, textvariable=app.timeline_interpolation, state="readonly", width=12,
        values=FunscriptTimeline.INTERPOLATIONS,
    )
    interp.grid(row=1, column=3, sticky="w", padx=6, pady=(8, 2))
    interp.bind("<<ComboboxSelected>>", app._timeline_interpolation_changed)
    ttk.Checkbutton(tl, text="Auto-load matching funscript", variable=app.timeline_auto_load_script).grid(
        row=1, column=4, columnspan=2, sticky="w", pady=(8, 2)
    )
    smooth_row = ttk.Frame(tl)
    smooth_row.grid(row=1, column=6, columnspan=2, sticky="w", padx=(8, 0), pady=(8, 2))
    ttk.Label(smooth_row, text="Smooth jitter %").pack(side="left")
    smooth_spin = ttk.Spinbox(smooth_row, from_=0, to=100, increment=10,
                              textvariable=app.timeline_script_smoothing_percent, width=5)
    smooth_spin.pack(side="left", padx=(4, 0))
    app.applier.bind_spinbox(smooth_spin)
    add_help_badge(smooth_row, "Loaded funscripts only. Smooths AI-tracking jitter and staircasing "
                               "between strokes; real reversals keep their exact position and time. "
                               "0 = as written.").pack(side="left")

    ttk.Label(tl, text="Player host").grid(row=2, column=0, sticky="w", pady=4)
    ttk.Entry(tl, textvariable=app.timeline_media_host, width=16).grid(row=2, column=1, sticky="w", padx=6)
    ports = ttk.Frame(tl)
    ports.grid(row=2, column=2, columnspan=3, sticky="w")
    ttk.Label(ports, text="VLC port").pack(side="left")
    ttk.Entry(ports, textvariable=app.timeline_vlc_port, width=7).pack(side="left", padx=(4, 10))
    ttk.Label(ports, text="VLC password").pack(side="left")
    ttk.Entry(ports, textvariable=app.timeline_vlc_password, show="*", width=12).pack(side="left", padx=(4, 10))
    ttk.Label(ports, text="MPC port").pack(side="left")
    ttk.Entry(ports, textvariable=app.timeline_mpc_port, width=7).pack(side="left", padx=(4, 0))
    ttk.Button(tl, text="Apply player settings", command=app._apply_timeline_media_settings).grid(row=2, column=5, sticky="e")

    ttk.Label(tl, text="Script libraries (;)").grid(row=3, column=0, sticky="w", pady=4)
    ttk.Entry(tl, textvariable=app.timeline_script_libraries).grid(row=3, column=1, columnspan=5, sticky="ew", padx=6)

    preview = ttk.Frame(tl)
    preview.grid(row=4, column=0, columnspan=6, sticky="ew", pady=(6, 2))
    ttk.Label(preview, text="Manual preview (s):").pack(side="left")
    ttk.Spinbox(preview, from_=0, to=99999, increment=1, textvariable=app.timeline_manual_position, width=9).pack(
        side="left", padx=6
    )
    ttk.Button(preview, text="Seek", command=app._timeline_seek).pack(side="left", padx=(0, 4))
    ttk.Button(preview, text="Play preview", command=app._timeline_play).pack(side="left", padx=(0, 4))
    ttk.Button(preview, text="Pause", command=app._timeline_pause).pack(side="left")
    ttk.Label(tl, textvariable=app.timeline_status_display, foreground="#4b5563", wraplength=820, justify="left").grid(
        row=5, column=0, columnspan=6, sticky="ew", pady=(6, 0)
    )

    ev_row = ttk.Frame(tl)
    ev_row.grid(row=6, column=0, columnspan=8, sticky="ew", pady=(8, 2))
    ttk.Label(ev_row, text="Events overlay (.yml)").pack(side="left")
    ttk.Label(ev_row, textvariable=app.timeline_events_file_display, foreground="#1f2937").pack(side="left", padx=(6, 10))
    ttk.Button(ev_row, text="Load events…", command=app._timeline_events_browse).pack(side="left", padx=(0, 4))
    ttk.Button(ev_row, text="Clear", command=app._timeline_events_clear).pack(side="left", padx=(0, 12))
    ttk.Checkbutton(
        ev_row, text="Enable timeline events", variable=app.timeline_events_enabled,
        command=app._timeline_events_enabled_changed,
    ).pack(side="left", padx=(0, 10))
    ttk.Checkbutton(
        ev_row, text="Auto-load matching .events.yml", variable=app.timeline_auto_load_events,
        command=app._save_settings,
    ).pack(side="left")
    ttk.Label(tl, textvariable=app.timeline_events_status_display, foreground="#4b5563", wraplength=820, justify="left").grid(
        row=7, column=0, columnspan=8, sticky="ew", pady=(2, 0)
    )
    plan_row = ttk.Frame(tl)
    plan_row.grid(row=8, column=0, columnspan=8, sticky="ew", pady=(4, 0))
    ttk.Label(plan_row, text="Auto-plan density").pack(side="left")
    dens_cb = ttk.Combobox(
        plan_row, textvariable=app.timeline_auto_plan_density,
        values=EVENT_PLAN_DENSITIES, state="readonly", width=10,
    )
    dens_cb.pack(side="left", padx=(6, 8))
    dens_cb.bind("<<ComboboxSelected>>", lambda _e: app._save_settings(), add="+")
    ttk.Button(plan_row, text="Auto-plan events", command=app._auto_plan_timeline_events).pack(side="left", padx=(0, 4))
    ttk.Button(plan_row, text="Save .events.yml…", command=app._save_planned_events_yaml).pack(side="left", padx=(0, 12))
    ttk.Checkbutton(
        plan_row, text="Auto-plan when no .events.yml found",
        variable=app.timeline_auto_plan_events, command=app._save_settings,
    ).pack(side="left")
    ttk.Button(plan_row, text="Conductor guide…", command=app.show_conductor_guide).pack(side="right")

    app.conductor_ribbon = ConductorScoreRibbon(
        tl,
        on_seek=app._conductor_ribbon_seek,
        on_review=app._open_event_plan_review,
    )
    app.conductor_ribbon.grid(row=9, column=0, columnspan=8, sticky="ew", pady=(8, 2))

    # Card 4: Session Auto-Start & Connected Peripherals
    startup = _card(body, "Session Auto-Start & Ready", 2, 0, columnspan=2)
    app.area_targets["Session startup"] = ("session", startup)
    startup.columnconfigure(1, weight=1)
    ttk.Checkbutton(
        startup,
        text="Automatically start listener, connect Primary ReStim, and resume output on launch",
        variable=app.automatic_ready, command=app._save_settings,
    ).grid(row=0, column=0, columnspan=4, sticky="w", pady=(0, 6))
    for row, (label, enabled, target) in enumerate((
        ("MultiFunPlayer", app.auto_start_mfp, app.mfp_launch_target),
        ("Primary ReStim", app.auto_start_restim, app.restim_launch_target),
        ("Prostate ReStim", app.auto_start_prostate, app.prostate_launch_target),
    ), start=1):
        ttk.Checkbutton(startup, text=f"Auto-start {label}", variable=enabled).grid(row=row, column=0, sticky="w", pady=3)
        ttk.Entry(startup, textvariable=target).grid(row=row, column=1, columnspan=2, sticky="ew", padx=8)
        ttk.Button(startup, text="Browse…", command=lambda v=target: app._browse_launch_target(v)).grid(
            row=row, column=3, sticky="e"
        )
    s_footer = ttk.Frame(startup)
    s_footer.grid(row=4, column=0, columnspan=4, sticky="ew", pady=(8, 0))
    ttk.Button(s_footer, text="Start selected session", command=app._launch_session_apps).pack(side="left")
    ttk.Label(s_footer, textvariable=app.session_ready_status, font=("TkDefaultFont", 9, "bold")).pack(side="left", padx=12)
    ttk.Label(s_footer, textvariable=app.startup_status, foreground="#4b5563").pack(side="left")

    # Card 5: Peripherals
    periph = _card(body, "Connected Hardware & Sensors", 3, 0, columnspan=2, pady=(0, 0))
    ttk.Button(periph, text="Handy & VacuGlide (Motion + Intensity)…", command=lambda: show_outputs(app)).pack(
        side="left", padx=(0, 8)
    )
    ttk.Button(periph, text="Motorbunny / Wand (Intiface & BLE)…", command=lambda: show_motorbunny_panel(app)).pack(
        side="left", padx=(0, 8)
    )
    ttk.Button(periph, text="Pressure Sensor (Civet)…", command=lambda: app.pressure_control.show(app.root, app.stop)).pack(
        side="left", padx=(0, 8)
    )
    ttk.Button(periph, text="Pawprints Curves…", command=lambda: app.motion_control.show(app.root, app.stop)).pack(side="left", padx=(0, 6))
    ttk.Button(periph, text="ReStim IMU Curves…", command=lambda: app.restim_sensors.imu_control.show(app.root, app.stop)).pack(side="left")


def build_live_feel_tab(app, body: ttk.Frame) -> None:
    """Tab 2: Clean everyday controls (Motion mode, Volume response, Spatial Focus & Presets)."""
    body.columnconfigure(0, weight=1)

    # 1. Core Motion
    core = _card(body, "Core Motion", 0, 0)
    app.area_targets["Motion"] = ("live", core)
    ttk.Label(core, text="Motion mode").grid(row=0, column=0, sticky="w")
    mode_box = numbered_mode_box(core, app.mode, width=42)
    mode_box.grid(row=0, column=1, columnspan=3, sticky="w", padx=6)
    app.applier.bind_combobox(mode_box)

    ttk.Label(core, text="Points per second (Hz)").grid(row=1, column=0, sticky="w", pady=(8, 0))
    rate_spin = ttk.Spinbox(core, from_=1, to=200, increment=1, textvariable=app.rate, width=8)
    rate_spin.grid(row=1, column=1, sticky="w", padx=6, pady=(8, 0))
    app.applier.bind_spinbox(rate_spin)

    delay_lbl = ttk.Frame(core)
    delay_lbl.grid(row=1, column=2, sticky="e", padx=(14, 0), pady=(8, 0))
    ttk.Label(delay_lbl, text="Look-ahead delay (s)").pack(side="left")
    add_help_badge(delay_lbl, "Matches MultiFunPlayer's negative script offset (default 2.00 s).").pack(side="left")
    delay_spin = ttk.Spinbox(core, from_=0.05, to=10, increment=0.05, textvariable=app.lookahead, width=8)
    delay_spin.grid(row=1, column=3, sticky="w", padx=6, pady=(8, 0))
    app.applier.bind_spinbox(delay_spin)

    ttk.Button(core, text="Motion guide…", command=app.show_motion_guide).grid(row=0, column=4, sticky="e", padx=(12, 0))

    # Sync trim (alpha103): fine timing of the incoming L0 against the video, on top of the delay.
    trim_row = ttk.Frame(core)
    trim_row.grid(row=1, column=4, sticky="w", padx=(14, 0), pady=(8, 0))
    trim_lbl = ttk.Frame(trim_row)
    trim_lbl.pack(side="left")
    ttk.Label(trim_lbl, text="Sync trim ms").pack(side="left")
    add_help_badge(trim_lbl, "Fine timing against the video, added to the look-ahead delay (−500 to +500 ms).\n"
                             "+ makes the strokes happen later, − earlier. Also on the tablet remote.").pack(side="left")
    trim_spin = ttk.Spinbox(trim_row, from_=-500, to=500, increment=10, textvariable=app.l0_sync_trim_ms, width=6)
    trim_spin.pack(side="left", padx=(6, 0))
    app.applier.bind_spinbox(trim_spin)
    ttk.Label(core, textvariable=app.l0_sync_status, foreground="#4b5563").grid(
        row=5, column=1, columnspan=4, sticky="w", padx=6, pady=(4, 0))
    core.columnconfigure(4, weight=1)

    # Incoming L0 shaping (alpha100): tames harsh/prickly scripts on the live MFP path.
    shape_lbl = ttk.Frame(core)
    shape_lbl.grid(row=2, column=0, sticky="w", pady=(8, 0))
    ttk.Label(shape_lbl, text="Incoming L0 shaping").pack(side="left")
    add_help_badge(
        shape_lbl,
        "Applied to MFP's live L0 before Vector measures speed, reversals and rest.\n"
        "As written: unchanged.\n"
        "Soft reversals: rounds sharp triangle tips into S-shaped turnarounds; small steady delay.\n"
        "Virtual inertia: caps speed and acceleration like a physical stroker; kills sudden "
        "spikes, keeps full stroke length, no delay on normal strokes.\n"
        "Adaptive (One-Euro): strongly smooths slow jitter, opens up on fast strokes.\n"
        "For loaded funscripts, use Gradient interpolation and Smooth jitter in the Timeline card.",
    ).pack(side="left")
    shape_row = ttk.Frame(core)
    shape_row.grid(row=2, column=1, columnspan=4, sticky="w", padx=6, pady=(8, 0))
    shape_box = ttk.Combobox(shape_row, textvariable=app.l0_shaping_mode, values=SHAPING_MODES,
                             state="readonly", width=20)
    shape_box.pack(side="left")
    app.applier.bind_combobox(shape_box)
    ttk.Label(shape_row, text="Strength %").pack(side="left", padx=(12, 4))
    shape_strength = ttk.Spinbox(shape_row, from_=0, to=100, increment=5,
                                 textvariable=app.l0_shaping_strength_percent, width=5)
    shape_strength.pack(side="left")
    app.applier.bind_spinbox(shape_strength)
    for label, value in (("Gentle", 25), ("Medium", 50), ("Strong", 85)):
        ttk.Button(shape_row, text=label, width=7,
                   command=lambda v=value: (app.l0_shaping_strength_percent.set(v), app.applier.commit())
                   ).pack(side="left", padx=(4 if label == "Gentle" else 2, 0))
    ttk.Label(shape_row, textvariable=app.l0_shaping_status, foreground="#4b5563").pack(side="left", padx=10)

    bias_label_row = ttk.Frame(core)
    bias_label_row.grid(row=3, column=0, sticky="w", pady=(6, 0))
    ttk.Label(bias_label_row, text="Stroke bias").pack(side="left")
    add_help_badge(
        bias_label_row,
        "Shifts partial-amplitude strokes toward Top (100%) or Bottom (0%) while keeping each "
        "cycle's original stroke amplitude intact. Full-amplitude strokes (0–100) stay untouched.\n\n"
        "Example: a 35–65 partial stroke (amplitude 30) becomes 70–100 in Top bias or 0–30 in Bottom bias.",
    ).pack(side="left")
    bias_row = ttk.Frame(core)
    bias_row.grid(row=3, column=1, columnspan=4, sticky="w", padx=6, pady=(6, 0))
    bias_box = ttk.Combobox(bias_row, textvariable=app.l0_bias_mode, values=BIAS_MODES,
                            state="readonly", width=22)
    bias_box.pack(side="left")
    app.applier.bind_combobox(bias_box)
    ttk.Label(bias_row, text="Strength %").pack(side="left", padx=(12, 4))
    bias_strength = ttk.Spinbox(bias_row, from_=0, to=100, increment=10,
                                textvariable=app.l0_bias_strength_percent, width=5)
    bias_strength.pack(side="left")
    app.applier.bind_spinbox(bias_strength)
    ttk.Label(bias_row, text="Shifts partial strokes to top or bottom while preserving per-cycle amplitude.",
              foreground="#4b5563").pack(side="left", padx=10)

    # 4-phase primary L0 direction (same setting as the Four-Phase Spatial Output card).
    reverse_row = ttk.Frame(core)
    reverse_row.grid(row=4, column=1, columnspan=4, sticky="w", padx=6, pady=(6, 0))
    ttk.Checkbutton(reverse_row, text="Reverse L0 direction (3-phase primary)", variable=app.three_phase_invert,
                    command=lambda: app.applier.commit()).pack(side="left")
    ttk.Checkbutton(reverse_row, text="Reverse L0 direction (4-phase primary)", variable=app.four_phase_invert,
                    command=lambda: app.applier.commit()).pack(side="left", padx=(14, 0))
    ttk.Label(reverse_row, text="3-phase = ABCBA · 4-phase = E1–E4 (independent).",
              foreground=FOUR_PHASE_NOTE_COLOUR).pack(side="left", padx=(10, 0))

    # 2. Volume & Response
    vol = _card(body, "Volume & Response", 1, 0)
    app.area_targets["Volume response"] = ("live", vol)
    app.sections["Volume response"] = _TabSectionProxy(vol)
    build_volume_response(app, vol)

    # 3. Spatial Focus & Quick Presets
    focus_card = _card(body, "Spatial Model, Focus & Presets", 2, 0, pady=(0, 0))
    app.area_targets["Presets A/B"] = ("live", focus_card)
    focus_card.columnconfigure(1, weight=1)
    focus_card.columnconfigure(3, weight=1)

    ttk.Label(focus_card, text="Primary spatial model").grid(row=0, column=0, sticky="w")
    model_row = ttk.Frame(focus_card)
    model_row.grid(row=0, column=1, columnspan=3, sticky="w", padx=6)
    model_box = ttk.Combobox(
        model_row, textvariable=app.four_phase_spatial_model,
        values=SPATIAL_MODELS, state="readonly", width=20,
    )
    model_box.pack(side="left")
    app.applier.bind_combobox(model_box)
    ttk.Button(model_row, text="Edit Custom curves…", command=app.show_custom_curves).pack(side="left", padx=(8, 0))
    ttk.Button(model_row, text="Spatial guide…", command=app.show_four_phase_guide).pack(side="left", padx=(6, 0))
    ttk.Label(model_row, text=FOUR_PHASE_ONLY_NOTE, foreground=FOUR_PHASE_NOTE_COLOUR).pack(side="left", padx=(12, 0))

    ttk.Label(focus_card, text="Top focus (E1–E4) · 4-phase").grid(row=1, column=0, sticky="w", pady=(8, 2))
    top_box = ttk.Combobox(
        focus_card, textvariable=app.director_top_focus,
        values=app.TOP_FOCUS_PROFILE_NAMES, state="readonly", width=20,
    )
    top_box.grid(row=1, column=1, sticky="w", padx=6, pady=(8, 2))
    app.applier.bind_combobox(top_box)

    ttk.Label(focus_card, text="Bottom focus").grid(row=1, column=2, sticky="e", pady=(8, 2))
    bot_box = ttk.Combobox(
        focus_card, textvariable=app.director_bottom_focus,
        values=app.BOTTOM_FOCUS_PROFILE_NAMES, state="readonly", width=20,
    )
    bot_box.grid(row=1, column=3, sticky="w", padx=6, pady=(8, 2))
    app.applier.bind_combobox(bot_box)

    ttk.Label(focus_card, text="Top focus strength").grid(row=2, column=0, sticky="w", pady=2)
    ttk.Scale(focus_card, from_=0.0, to=1.75, variable=app.top_focus_strength, orient="horizontal", length=180).grid(
        row=2, column=1, sticky="w", padx=6
    )
    ttk.Label(focus_card, text="Bottom focus strength").grid(row=2, column=2, sticky="e", pady=2)
    ttk.Scale(focus_card, from_=0.0, to=1.0, variable=app.bottom_focus_strength, orient="horizontal", length=180).grid(
        row=2, column=3, sticky="w", padx=6
    )

    band_row = ttk.Frame(focus_card)
    band_row.grid(row=3, column=0, columnspan=4, sticky="w", pady=(4, 6))
    ttk.Checkbutton(
        band_row, text="Auto-level intensity (±15% Gwendolyn band)",
        variable=app.gwendolyn_level_band, command=app._gwendolyn_level_band_changed,
    ).pack(side="left")
    ttk.Label(band_row, textvariable=app.gwendolyn_band_status, foreground="#4b5563").pack(side="left", padx=10)

    ttk.Separator(focus_card, orient="horizontal").grid(row=4, column=0, columnspan=4, sticky="ew", pady=8)

    # Inline Presets A / B
    for row, (slot, name_var) in enumerate((("A", app.preset_a_name), ("B", app.preset_b_name)), start=5):
        ttk.Label(focus_card, text=f"Preset {slot}").grid(row=row, column=0, sticky="w", pady=3)
        ttk.Entry(focus_card, textvariable=name_var, width=22).grid(row=row, column=1, sticky="w", padx=6)
        p_btns = ttk.Frame(focus_card)
        p_btns.grid(row=row, column=2, columnspan=2, sticky="w")
        ttk.Button(p_btns, text="Capture current", command=lambda s=slot: app._capture_preset(s)).pack(side="left", padx=(0, 6))
        ttk.Button(p_btns, text=f"Apply {slot}", command=lambda s=slot: app._apply_preset(s)).pack(side="left")

    p_foot = ttk.Frame(focus_card)
    p_foot.grid(row=7, column=0, columnspan=4, sticky="ew", pady=(6, 0))
    ttk.Button(p_foot, text="Apply spatial baseline", command=lambda: app._apply_preset("Baseline")).pack(side="left")
    ttk.Label(p_foot, text="Transition (s):").pack(side="left", padx=(14, 4))
    trans_spin = ttk.Spinbox(p_foot, from_=0.1, to=10, increment=0.1, textvariable=app.preset_transition_seconds, width=6)
    trans_spin.pack(side="left")
    app.applier.bind_spinbox(trans_spin)
    ttk.Label(p_foot, textvariable=app.preset_status, foreground="#4b5563").pack(side="left", padx=12)


def build_signal_spatial_tab(app, body: ttk.Frame) -> None:
    """Tab 3: Pulse channels table, Spatial model settings, Prostate, and Advanced DSP panels."""
    body.columnconfigure(0, weight=1)

    # 1. Unified 4-Channel Symphony Pulse Table (Primary/Secondary + Inv, Sec Mix %, Lag ms)
    pulse_card = _card(body, "Pulse Channels — Symphony Mixer (Carrier & Pulse Shaping)", 0, 0)
    app.area_targets["Frequency"] = ("signal", pulse_card)
    pulse_card.columnconfigure(0, minsize=152)
    pulse_card.columnconfigure(2, weight=1)

    header_specs = (
        ("Channel", "Shows each channel's musical role and live Primary / Secondary split."),
        ("Send", None),
        ("Range", None),
        ("Min", None),
        ("Max", None),
        ("Primary", "Foundation driver for this channel. Tick Inv to invert (1 − x) for contrary motion."),
        ("Secondary", "Accent/variety driver. Upstream channels only (no self-feedback or cycles). Tick Inv to invert."),
        ("Mix %", "Secondary Mix %: 0% = 100% Primary; 20% = 80% Primary / 20% Secondary; 100% = 100% Secondary."),
        ("Lag", "Lag in milliseconds: time shift (−500 to +500 ms). + delays channel entry; − anticipates ahead."),
        ("Live", None),
    )
    for col, (title, tip) in enumerate(header_specs):
        hdr = ttk.Frame(pulse_card)
        hdr.grid(row=0, column=col, sticky="w", padx=(0, 3), pady=(0, 4))
        ttk.Label(hdr, text=title, font=("TkDefaultFont", 9, "bold")).pack(side="left")
        if tip:
            add_help_badge(hdr, tip).pack(side="left")

    channel_specs = (
        ("frequency", "Carrier (C0) · Pitch", app.send_frequency, app.frequency_min, app.frequency_max, "frequency_bar", "frequency_value"),
        ("pulse_frequency", "Pulse freq (P0) · Rhythm", app.send_pulse_frequency, app.pulse_frequency_min, app.pulse_frequency_max, "pulse_frequency_bar", "pulse_frequency_value"),
        ("pulse_rise", "Pulse rise (P3) · Attack", app.send_pulse_rise, app.pulse_rise_min, app.pulse_rise_max, "pulse_rise_bar", "pulse_rise_value"),
        ("pulse_width", "Pulse width (P1) · Sustain", app.send_pulse_width, app.pulse_width_min, app.pulse_width_max, "pulse_width_bar", "pulse_width_value"),
    )

    def _add_driver_cell(col: int, row: int, src_var, inv_var, allowed_sources: tuple[str, ...]) -> None:
        cell = ttk.Frame(pulse_card)
        cell.grid(row=row, column=col, sticky="w", padx=(0, 3), pady=2)
        cb = ttk.Combobox(cell, textvariable=src_var, values=allowed_sources, state="readonly", width=13)
        cb.pack(anchor="w")
        app.applier.bind_combobox(cb)
        inv_chk = ttk.Checkbutton(cell, text="Invert", variable=inv_var, command=lambda: app.applier.commit())
        inv_chk.pack(anchor="w", pady=(1, 0))

    app._pulse_blend_labels = []
    for row_idx, (axis, label, send_var, min_var, max_var, bar_attr, val_attr) in enumerate(channel_specs, start=1):
        p_src_var = getattr(app, f"{axis}_primary_source")
        p_inv_var = getattr(app, f"{axis}_primary_invert")
        s_src_var = getattr(app, f"{axis}_secondary_source")
        s_inv_var = getattr(app, f"{axis}_secondary_invert")
        mix_var = getattr(app, f"{axis}_mix_percent")
        lag_var = getattr(app, f"{axis}_offset_ms")
        allowed_sources = PULSE_CHANNEL_SOURCES[axis]

        name_box = ttk.Frame(pulse_card, width=136, height=58)
        name_box.pack_propagate(False)
        name_box.grid(row=row_idx, column=0, sticky="w", padx=(0, 4), pady=4)
        ttk.Label(name_box, text=label).pack(anchor="w")
        blend_text = tk.StringVar()
        ttk.Label(
            name_box,
            textvariable=blend_text,
            foreground="#4b5563",
            font=("TkDefaultFont", 8),
            wraplength=132,
            justify="left",
        ).pack(anchor="w")
        app._pulse_blend_labels.append(blend_text)

        def update_blend_note(
            *_args,
            ps=p_src_var,
            pi=p_inv_var,
            ss=s_src_var,
            si=s_inv_var,
            mv=mix_var,
            lv=lag_var,
            out=blend_text,
        ):
            try:
                sec_pct = round(min(100.0, max(0.0, float(mv.get()))))
            except (tk.TclError, ValueError):
                sec_pct = 0
            pri_pct = 100 - sec_pct
            p_label = f"Inv {ps.get()}" if pi.get() else ps.get()
            s_label = f"Inv {ss.get()}" if si.get() else ss.get()
            try:
                lag_val = round(float(lv.get()))
            except (tk.TclError, ValueError):
                lag_val = 0
            lag_suffix = f" ({lag_val:+d} ms)" if lag_val else ""
            out.set(f"{pri_pct}% {p_label} / {sec_pct}% {s_label}{lag_suffix}")

        for var in (p_src_var, p_inv_var, s_src_var, s_inv_var, mix_var, lag_var):
            var.trace_add("write", update_blend_note)
        update_blend_note()

        ttk.Checkbutton(
            pulse_card, variable=send_var,
            command=lambda: (app._save_settings(), app._update_output_axes()),
        ).grid(row=row_idx, column=1, sticky="w", padx=(0, 3))

        bar = RangeBar(pulse_card, width=85, minimum_var=min_var, maximum_var=max_var, command=lambda: app.applier.commit())
        bar.grid(row=row_idx, column=2, sticky="ew", padx=(0, 4), pady=4)
        setattr(app, bar_attr, bar)

        min_sp = ttk.Spinbox(pulse_card, from_=0, to=1, increment=0.01, textvariable=min_var, width=5)
        min_sp.grid(row=row_idx, column=3, padx=(0, 2))
        app.applier.bind_spinbox(min_sp)

        max_sp = ttk.Spinbox(pulse_card, from_=0, to=1, increment=0.01, textvariable=max_var, width=5)
        max_sp.grid(row=row_idx, column=4, padx=(0, 3))
        app.applier.bind_spinbox(max_sp)

        _add_driver_cell(5, row_idx, p_src_var, p_inv_var, allowed_sources)
        _add_driver_cell(6, row_idx, s_src_var, s_inv_var, allowed_sources)

        mix_sp = ttk.Spinbox(pulse_card, from_=0, to=100, increment=5, textvariable=mix_var, width=4)
        mix_sp.grid(row=row_idx, column=7, padx=(0, 3))
        app.applier.bind_spinbox(mix_sp)

        lag_sp = ttk.Spinbox(pulse_card, from_=-500, to=500, increment=10, textvariable=lag_var, width=5)
        lag_sp.grid(row=row_idx, column=8, padx=(0, 3))
        app.applier.bind_spinbox(lag_sp)

        val_var = tk.StringVar(value="0.0000")
        setattr(app, val_attr, val_var)
        ttk.Label(pulse_card, textvariable=val_var, width=6, font=("TkDefaultFont", 9, "bold")).grid(
            row=row_idx, column=9, sticky="e"
        )

    ramp_row = ttk.Frame(pulse_card)
    ramp_row.grid(row=5, column=0, columnspan=10, sticky="ew", pady=(6, 0))
    ttk.Label(ramp_row, text="Carrier ramp level:").pack(side="left")
    ramp_sp = ttk.Spinbox(ramp_row, from_=0, to=1, increment=0.05, textvariable=app.frequency_ramp_level, width=6)
    ramp_sp.pack(side="left", padx=(4, 14))
    app.applier.bind_spinbox(ramp_sp)
    ttk.Label(ramp_row, text="Symphony mix:").pack(side="left")
    symphony_cb = ttk.Combobox(
        ramp_row, textvariable=app.pulse_symphony_preset,
        values=tuple(PULSE_SYMPHONY_PRESETS), state="readonly", width=16,
    )
    symphony_cb.pack(side="left", padx=(4, 4))
    symphony_cb.bind("<<ComboboxSelected>>", lambda _e: app.apply_pulse_symphony_preset(), add="+")
    ttk.Button(ramp_row, text="Apply mix", command=app.apply_pulse_symphony_preset).pack(side="left", padx=(0, 8))
    ttk.Button(ramp_row, text="Symphony guide…", command=app.show_pulse_guide).pack(side="right")

    speed_row = ttk.Frame(pulse_card)
    speed_row.grid(row=6, column=0, columnspan=10, sticky="ew", pady=(6, 0))
    ttk.Checkbutton(speed_row, text="Pulse speed curve (P0 as 0–1 speed)", variable=app.pulse_speed_curve,
                    command=lambda: app.applier.commit()).pack(side="left")
    add_help_badge(speed_row, (
        "Reads Vector's P0 (and a funscript pulse track) as a 0–1 speed instead of a straight "
        "line of Hz, so every step from slow to fast feels about equally different: "
        "0 = 0.5 s between bursts, 0.5 = 50 ms, 1 = 5 ms (as in the edger477 ReStim fork). "
        "Tick ReStim's Volume → 'Use burst gap instead of pulse frequency' for exactly those gaps. "
        "The same P0 settings feel slower with this on. Applies to Primary and Prostate; "
        "Howl pulse keeps its own Hz.")).pack(side="left", padx=(2, 14))
    ttk.Label(speed_row, text="ReStim P0 limit max (Hz):").pack(side="left")
    p0_sp = ttk.Spinbox(speed_row, from_=20, to=1000, increment=10, textvariable=app.restim_p0_max_hz, width=6)
    p0_sp.pack(side="left", padx=(4, 2))
    app.applier.bind_spinbox(p0_sp)
    add_help_badge(speed_row, (
        "Match ReStim → Preferences → Funscript / T-Code → pulse frequency → Limit max "
        "(Limit min 0). ReStim's default is 100; many setups use 200. Used by the pulse speed "
        "curve and Howl pulse to send the right Hz.")).pack(side="left")

    texture_row = ttk.Frame(pulse_card)
    texture_row.grid(row=7, column=0, columnspan=10, sticky="ew", pady=(6, 0))
    ttk.Checkbutton(texture_row, text="Pulse width as duty cycle", variable=app.pulse_duty_cycle,
                    command=lambda: app.applier.commit()).pack(side="left")
    add_help_badge(texture_row, (
        "Reads Vector's pulse width (P1) as the share of time the pulse is on (0.3 = on 30%), and "
        "sends the width in carrier cycles that gives it at the carrier and pulse rate being sent, "
        "so the pulse keeps its shape as the pulse rate changes (after edger477's ReStim fork). "
        "Set the C0 and P1 limits below to match ReStim → Preferences → Funscript / T-Code. "
        "Applies to Primary and Prostate; Howl pulse keeps its own width.")).pack(side="left", padx=(2, 10))
    for label, var, low, high, step in (("C0 Hz", app.restim_c0_min_hz, 100, 4000, 50),
                                        ("–", app.restim_c0_max_hz, 100, 4000, 50),
                                        ("P1 cycles", app.restim_p1_min_cycles, 1, 100, 1),
                                        ("–", app.restim_p1_max_cycles, 1, 100, 1)):
        ttk.Label(texture_row, text=label).pack(side="left", padx=(4, 2))
        sp = ttk.Spinbox(texture_row, from_=low, to=high, increment=step, textvariable=var, width=5)
        sp.pack(side="left")
        app.applier.bind_spinbox(sp)
    ttk.Checkbutton(texture_row, text="ReStim burst gap", variable=app.restim_burst_gap,
                    command=lambda: app.applier.commit()).pack(side="left", padx=(8, 0))
    add_help_badge(texture_row, (
        "Tick when ReStim's Volume → 'Use burst gap instead of pulse frequency' is ticked "
        "(ReStim's default). Duty cycle then counts the gap between bursts, not the pulse period, "
        "and an event's pulse rate is sent as the pause that repeats pulses at that rate "
        "(after edger477's FOC remixes). A funscript's own pulse tracks are always sent as written.")).pack(
        side="left", padx=(2, 14))
    ttk.Label(texture_row, text="Restless %:").pack(side="left")
    restless_sp = ttk.Spinbox(texture_row, from_=0, to=100, increment=5, textvariable=app.pulse_restless, width=4)
    restless_sp.pack(side="left", padx=(4, 2))
    app.applier.bind_spinbox(restless_sp)
    add_help_badge(texture_row, (
        "Makes a steady pulse less mechanical: a slow wobble of the pulse rate that averages out "
        "(it never drifts faster or slower overall), plus ReStim's own per-pulse randomness (P2). "
        "0 = off; 25 low, 50 medium, 80 high (after voltmouse69's ReStim fork). "
        "Primary and Prostate.")).pack(side="left")

    # 2. Four-Phase Spatial Details & Live Potentials
    spatial_card = _card(body, "Four-Phase Spatial Output", 1, 0)
    app.area_targets["Four-phase primary motion"] = ("signal", spatial_card)
    app.sections["Four-phase primary motion"] = _TabSectionProxy(spatial_card)
    spatial_card.columnconfigure(1, weight=1)

    top_row = ttk.Frame(spatial_card)
    top_row.grid(row=0, column=0, columnspan=4, sticky="ew", pady=(0, 4))
    ttk.Label(top_row, text="Spatial model:").pack(side="left")
    sp_box = ttk.Combobox(top_row, textvariable=app.four_phase_spatial_model, values=SPATIAL_MODELS, state="readonly", width=19)
    sp_box.pack(side="left", padx=6)
    app.applier.bind_combobox(sp_box)
    custom_btn = ttk.Button(spatial_card, text="Edit Custom curves…", command=app.show_custom_curves)
    custom_btn.grid(row=0, column=2, sticky="w", padx=6)

    ttk.Label(top_row, text="Electrode order:").pack(side="left", padx=(14, 4))
    ord_box = ttk.Combobox(top_row, textvariable=app.electrode_order, values=ELECTRODE_ORDERS, state="readonly", width=7)
    ord_box.pack(side="left")
    ord_box.bind("<<ComboboxSelected>>", lambda _e: (app._electrode_order_changed(), app.applier.commit()))

    ttk.Label(top_row, text="Sequence blend:").pack(side="left", padx=(14, 4))
    app.electrode_morph_bar = ttk.Progressbar(top_row, orient="horizontal", mode="determinate", maximum=1.0, length=110)
    app.electrode_morph_bar.pack(side="left")
    ttk.Checkbutton(top_row, text="Reverse L0 direction", variable=app.four_phase_invert,
                    command=lambda: app.applier.commit()).pack(side="left", padx=(14, 0))

    spatial_note = ttk.Label(spatial_card, wraplength=820, justify="left", foreground="#4b5563")
    spatial_note.grid(row=1, column=0, columnspan=4, sticky="ew", pady=(2, 8))

    # Dedicated subframes (cleanly shown/hidden by SpatialVisibility)
    moving_frame = ttk.LabelFrame(spatial_card, text="Moving focus parameters", padding=8)
    moving_frame.grid(row=2, column=0, columnspan=4, sticky="ew", pady=(0, 8))
    _build_moving_focus_frame(app, moving_frame)

    depth_frame = ttk.LabelFrame(spatial_card, text="Depth spread parameters", padding=8)
    depth_frame.grid(row=3, column=0, columnspan=4, sticky="ew", pady=(0, 8))
    _build_depth_spread_frame(app, depth_frame)

    howl_frame = ttk.LabelFrame(spatial_card, text="Howl conversion", padding=8)
    howl_frame.grid(row=4, column=0, columnspan=4, sticky="ew", pady=(0, 8))
    howl_widgets = _build_howl_frame(app, howl_frame)

    # Live Electrode Potentials (E1-E4 only; hidden commissioning rows removed!)
    pot_frame = ttk.LabelFrame(spatial_card, text="Live electrode potentials (E1–E4)", padding=8)
    pot_frame.grid(row=5, column=0, columnspan=4, sticky="ew")
    pot_frame.columnconfigure(1, weight=1)
    app.four_phase_bars = []
    app.four_phase_values = []
    app.four_phase_signed_values = []
    app.four_phase_potential_bars = []
    app.four_phase_potential_values = []
    for idx, label in enumerate(("E1 / A (glans)", "E2 / B (shaft)", "E3 / C (lower)", "E4 / D (root)")):
        ttk.Label(pot_frame, text=label, width=16).grid(row=idx, column=0, sticky="w", pady=2)
        bar = ttk.Progressbar(pot_frame, orient="horizontal", mode="determinate", maximum=1.0, length=320)
        bar.grid(row=idx, column=1, sticky="ew", padx=8, pady=2)
        val = tk.StringVar(value="0.0000")
        ttk.Label(pot_frame, textvariable=val, width=8, font=("TkDefaultFont", 9, "bold")).grid(row=idx, column=2, sticky="e")
        app.four_phase_potential_bars.append(bar)
        app.four_phase_potential_values.append(val)
        # Keep compatibility lists populated cleanly without creating dead hidden rows
        app.four_phase_bars.append(bar)
        app.four_phase_values.append(val)
        app.four_phase_signed_values.append(tk.StringVar(value="+0.0000"))

    app.four_phase_roles = tk.StringVar(value="Current sequence ABCD")
    ttk.Label(pot_frame, textvariable=app.four_phase_roles, foreground="#92400e").grid(
        row=4, column=0, columnspan=3, sticky="w", pady=(4, 0)
    )

    app.spatial_visibility = _init_spatial_visibility(
        app, spatial_card, moving_frame, depth_frame, howl_frame, custom_btn, howl_widgets, spatial_note
    )

    # 3. Prostate Controls
    prostate = _card(body, "Prostate Controls", 2, 0)
    app.area_targets["Prostate controls"] = ("signal", prostate)
    prostate.columnconfigure(1, weight=1)
    prostate.columnconfigure(3, weight=1)

    ttk.Label(prostate, text="Prostate mode").grid(row=0, column=0, sticky="w")
    p_box = prostate_mode_box(prostate, app.prostate_mode, width=36)
    p_box.grid(row=0, column=1, columnspan=2, sticky="w", padx=6)
    app.applier.bind_combobox(p_box)
    ttk.Checkbutton(
        prostate, text="Reverse L0 direction (Prostate only)",
        variable=app.prostate_reverse, command=lambda: app.applier.commit(),
    ).grid(row=0, column=3, columnspan=3, sticky="w", padx=8)
    ttk.Label(prostate, textvariable=app.prostate_mode_status, foreground="#4b5563").grid(
        row=1, column=0, columnspan=6, sticky="w", pady=(2, 6)
    )

    app.prostate_bars = {}
    app.prostate_values = {}
    for row_i, (label, key) in enumerate((("Alpha-prostate", "alpha_prostate"),
                                          ("Beta-prostate", "beta_prostate"),
                                          ("Prostate volume", "volume_prostate")), start=2):
        ttk.Label(prostate, text=label, width=16).grid(row=row_i, column=0, sticky="w", pady=2)
        bar = ttk.Progressbar(prostate, orient="horizontal", mode="determinate", maximum=1.0, length=240)
        bar.grid(row=row_i, column=1, sticky="ew", padx=6)
        val = tk.StringVar(value="0.0000")
        ttk.Label(prostate, textvariable=val, width=7, font=("TkDefaultFont", 9, "bold")).grid(row=row_i, column=2, sticky="w")
        app.prostate_bars[key] = bar
        app.prostate_values[key] = val

    p_fields = (
        ("Return arc scale", app.prostate_narrow_ratio, 0, 1, 0.05),
        ("Stroke threshold", app.prostate_threshold, 0, 1, 0.05),
        ("Side arc depth", app.prostate_arc_depth, 0, 1, 0.05),
        ("Volume multiplier", app.prostate_volume_multiplier, 1, 3, 0.1),
        ("Volume rest level", app.prostate_rest_level, 0, 1, 0.05),
        ("Timing phase (°)", app.prostate_phase_degrees, -90, 90, 5),
    )
    for idx, (label, var, lo, hi, step) in enumerate(p_fields):
        r = 2 + (idx % 3)
        c = 3 + (idx // 3) * 2
        ttk.Label(prostate, text=label).grid(row=r, column=c, sticky="e", padx=(10, 4))
        sp = ttk.Spinbox(prostate, from_=lo, to=hi, increment=step, textvariable=var, width=7)
        sp.grid(row=r, column=c + 1, sticky="w")
        app.applier.bind_spinbox(sp)

    # Prostate Harmony Style: Prostate's pulse follows Primary's in a relationship.
    # Published live through OutputConfig (no Apply needed); Unison = unchanged.
    if app.prostate_harmony_style.get() not in HARMONY_LABELS:
        app.prostate_harmony_style.set(DEFAULT_HARMONY_LABEL)
    h_row = ttk.Frame(prostate)
    h_row.grid(row=5, column=0, columnspan=7, sticky="w", pady=(8, 0))
    ttk.Label(h_row, text="Prostate harmony style").pack(side="left")
    h_box = ttk.Combobox(h_row, textvariable=app.prostate_harmony_style,
                         values=HARMONY_LABELS, state="readonly", width=28)
    h_box.pack(side="left", padx=6)
    add_help_badge(h_row, harmony_guide_text()).pack(side="left")
    h_desc = tk.StringVar()

    def _show_harmony(*_args):
        h_desc.set(resolve_harmony(app.prostate_harmony_style.get()).description)

    app.prostate_harmony_style.trace_add("write", _show_harmony)
    _show_harmony()
    ttk.Label(prostate, textvariable=h_desc, foreground="#4b5563", wraplength=620,
              justify="left").grid(row=6, column=0, columnspan=7, sticky="w", pady=(2, 0))

    axis_row = ttk.Frame(prostate)
    axis_row.grid(row=7, column=0, columnspan=7, sticky="w", pady=(8, 0))
    ttk.Label(axis_row, text="Prostate stroke axis").pack(side="left")
    axis_box = ttk.Combobox(
        axis_row, textvariable=app.prostate_stroke_axis,
        values=PROSTATE_STROKE_AXES, state="readonly", width=6,
    )
    axis_box.pack(side="left", padx=(6, 10))
    app.applier.bind_combobox(axis_box)
    ttk.Checkbutton(
        axis_row, text="Fallback to L0 if axis silent",
        variable=app.prostate_axis_fallback_to_l0,
        command=lambda: app.applier.commit(),
    ).pack(side="left", padx=(0, 12))
    ttk.Label(axis_row, textvariable=app.prostate_axis_status, foreground="#4b5563").pack(side="left")

    # Dual-Box Split-Stroke Cascade (0-50% Primary <-> 50-100% Prostate with smooth crossfade)
    split_row = ttk.Frame(prostate)
    split_row.grid(row=8, column=0, columnspan=7, sticky="w", pady=(8, 0))
    ttk.Checkbutton(
        split_row,
        text="Split-Stroke Cascade (50–100% Primary ↔ 0–50% Prostate)",
        variable=app.split_stroke_enabled,
        command=lambda: app._publish_output_config(),
    ).pack(side="left", padx=(0, 8))
    add_help_badge(
        split_row,
        "Splits one funscript L0 stroke across two electrically isolated ReStim boxes without hardware "
        "clock sync (idea: edger477). Upper half (50-100%) drives Primary A->B->C; lower half (0-50%) "
        "drives Prostate A->B->C->B->A; return drives Primary C->B->A. Idle floor=1.00 keeps both "
        "volumes steady with zero snapping (lower Idle floor gently ducks the waiting box).",
    ).pack(side="left", padx=(0, 10))
    ttk.Label(split_row, text="Split:").pack(side="left")
    sp_pt = ttk.Spinbox(split_row, from_=0.20, to=0.80, increment=0.05, textvariable=app.split_stroke_point, width=5)
    sp_pt.pack(side="left", padx=(3, 8))
    ttk.Label(split_row, text="Crossfade:").pack(side="left")
    sp_cf = ttk.Spinbox(split_row, from_=0.00, to=0.40, increment=0.02, textvariable=app.split_stroke_crossfade, width=5)
    sp_cf.pack(side="left", padx=(3, 8))
    ttk.Label(split_row, text="Idle floor:").pack(side="left")
    sp_fl = ttk.Spinbox(split_row, from_=0.00, to=1.00, increment=0.05, textvariable=app.split_stroke_idle_floor, width=5)
    sp_fl.pack(side="left", padx=(3, 8))
    ttk.Checkbutton(
        split_row,
        text="Swap halves (Primary 0–50%)",
        variable=app.split_stroke_invert,
        command=lambda: app._publish_output_config(),
    ).pack(side="left")
    for w in (sp_pt, sp_cf, sp_fl):
        w.bind("<FocusOut>", lambda _e: app._publish_output_config(), add="+")
        w.bind("<Return>", lambda _e: app._publish_output_config(), add="+")

    # 4. Advanced Tuning Section (toggled by top-bar "Advanced tuning" checkbox!)
    adv_notice = ttk.Label(
        body,
        text="Advanced DSP options (Timing/Envelopes, Stroke Kinematics, Rolling Variety, Script Modifiers) are hidden. Enable 'Advanced tuning' in the top bar to show them.",
        foreground="#6b7280", wraplength=820, justify="left",
    )
    adv_notice.grid(row=3, column=0, sticky="w", pady=(2, 4))
    app._advanced_notice = adv_notice

    adv = ttk.Frame(body)
    adv.grid(row=4, column=0, sticky="nsew")
    adv.columnconfigure(0, weight=1)
    app._advanced_frame = adv

    _build_timing_envelopes_card(app, adv, row=0)
    _build_motion_details_card(app, adv, row=1)
    _build_rolling_variety_card(app, adv, row=2)
    _build_script_modifiers_card(app, adv, row=3)


def _init_spatial_visibility(app, panel, moving_frame, depth_frame, howl_frame, custom_btn, howl_widgets, note_label):
    from .spatial_visibility import SpatialVisibility
    return SpatialVisibility(
        app, panel,
        moving_frame=moving_frame,
        depth_frame=depth_frame,
        howl_frame=howl_frame,
        custom_button=custom_btn,
        howl_widgets=howl_widgets,
        note_label=note_label,
    )


def _build_moving_focus_frame(app, frame: ttk.LabelFrame) -> None:
    ttk.Label(frame, text="Return depth").grid(row=0, column=0, sticky="w")
    sp = ttk.Spinbox(frame, from_=0, to=1, increment=0.05, textvariable=app.four_phase_return_depth, width=7)
    sp.grid(row=0, column=1, sticky="w", padx=6)
    app.applier.bind_spinbox(sp)
    ttk.Label(frame, text="Crossover width").grid(row=1, column=0, sticky="w", pady=3)
    app.applier.bind_spinbox(ttk.Spinbox(frame, from_=0.05, to=1, increment=0.05, textvariable=app.four_phase_crossover_width, width=7)).grid(
        row=1, column=1, sticky="w", padx=6
    )
    ttk.Label(frame, text="Curve").grid(row=1, column=2, sticky="e")
    cb = ttk.Combobox(frame, textvariable=app.four_phase_crossover_curve, values=("Cosine", "Linear", "Ease In", "Ease Out", "S-curve"), state="readonly", width=10)
    cb.grid(row=1, column=3, sticky="w", padx=6)
    app.applier.bind_combobox(cb)
    ttk.Label(frame, text="Sharpness").grid(row=1, column=4, sticky="e")
    app.applier.bind_spinbox(ttk.Spinbox(frame, from_=0.2, to=5, increment=0.1, textvariable=app.four_phase_crossover_sharpness, width=6)).grid(
        row=1, column=5, sticky="w", padx=6
    )

    ttk.Checkbutton(frame, text="Speed-linked crossover", variable=app.four_phase_adaptive_crossover, command=lambda: app.applier.commit()).grid(
        row=2, column=0, sticky="w", pady=3
    )
    ttk.Label(frame, text="Low-speed").grid(row=2, column=1, sticky="e")
    app.applier.bind_spinbox(ttk.Spinbox(frame, from_=0.05, to=1, increment=0.05, textvariable=app.four_phase_slow_crossover_width, width=7)).grid(
        row=2, column=2, sticky="w", padx=6
    )
    ttk.Label(frame, text="High-speed").grid(row=2, column=3, sticky="e")
    app.applier.bind_spinbox(ttk.Spinbox(frame, from_=0.05, to=1, increment=0.05, textvariable=app.four_phase_fast_crossover_width, width=7)).grid(
        row=2, column=4, sticky="w", padx=6
    )
    ttk.Label(frame, textvariable=app.four_phase_effective_crossover_width, foreground="#4b5563").grid(row=2, column=5, sticky="w")

    ttk.Checkbutton(frame, text="Return-stroke crossover", variable=app.four_phase_directional_trajectory, command=lambda: app.applier.commit()).grid(
        row=3, column=0, sticky="w", pady=3
    )
    ttk.Label(frame, text="Return width ×").grid(row=3, column=1, sticky="e")
    app.applier.bind_spinbox(ttk.Spinbox(frame, from_=0.2, to=3, increment=0.05, textvariable=app.four_phase_reverse_width_scale, width=7)).grid(
        row=3, column=2, sticky="w", padx=6
    )
    ttk.Label(frame, text="Return curve").grid(row=3, column=3, sticky="e")
    rcb = ttk.Combobox(frame, textvariable=app.four_phase_reverse_curve, values=("Cosine", "Linear", "Ease In", "Ease Out", "S-curve"), state="readonly", width=10)
    rcb.grid(row=3, column=4, sticky="w", padx=6)
    app.applier.bind_combobox(rcb)
    app.applier.bind_spinbox(ttk.Spinbox(frame, from_=0.2, to=5, increment=0.1, textvariable=app.four_phase_reverse_sharpness, width=6)).grid(
        row=3, column=5, sticky="w", padx=6
    )

    ttk.Label(frame, text="Spatial response curve").grid(row=4, column=0, sticky="w", pady=3)
    scb = ttk.Combobox(frame, textvariable=app.four_phase_spatial_curve, values=("Linear", "S-curve", "Endpoint emphasis", "Centre emphasis"), state="readonly", width=18)
    scb.grid(row=4, column=1, columnspan=2, sticky="w", padx=6)
    app.applier.bind_combobox(scb)
    ttk.Label(frame, text="Blend (0–1)").grid(row=4, column=3, sticky="e")
    app.applier.bind_spinbox(ttk.Spinbox(frame, from_=0, to=1, increment=0.05, textvariable=app.four_phase_spatial_blend, width=7)).grid(
        row=4, column=4, sticky="w", padx=6
    )
    ttk.Label(frame, textvariable=app.four_phase_spatial_live, foreground="#4b5563").grid(row=4, column=5, sticky="w")

    ttk.Checkbutton(frame, text="Slow volume variation", variable=app.four_phase_volume_modulation, command=lambda: app.applier.commit()).grid(
        row=5, column=0, sticky="w", pady=3
    )
    ttk.Label(frame, text="Max addition").grid(row=5, column=1, sticky="e")
    app.applier.bind_spinbox(ttk.Spinbox(frame, from_=0, to=1, increment=0.05, textvariable=app.four_phase_volume_headroom, width=7)).grid(
        row=5, column=2, sticky="w", padx=6
    )
    ttk.Label(frame, text="Cycle (min)").grid(row=5, column=3, sticky="e")
    app.applier.bind_spinbox(ttk.Spinbox(frame, from_=0.5, to=30, increment=0.5, textvariable=app.four_phase_volume_cycle, width=7)).grid(
        row=5, column=4, sticky="w", padx=6
    )

    ttk.Checkbutton(frame, text="A/B vs C/D timing offset", variable=app.four_phase_group_delay, command=lambda: app.applier.commit()).grid(
        row=6, column=0, sticky="w", pady=3
    )
    ttk.Label(frame, text="Delay (ms)").grid(row=6, column=1, sticky="e")
    app.applier.bind_spinbox(ttk.Spinbox(frame, from_=-300, to=300, increment=10, textvariable=app.four_phase_group_delay_ms, width=7)).grid(
        row=6, column=2, sticky="w", padx=6
    )
    ttk.Label(frame, text="Transition (s)").grid(row=6, column=3, sticky="e")
    app.applier.bind_spinbox(ttk.Spinbox(frame, from_=0.1, to=5, increment=0.1, textvariable=app.four_phase_group_delay_transition, width=7)).grid(
        row=6, column=4, sticky="w", padx=6
    )
    ttk.Label(frame, textvariable=app.four_phase_group_delay_live, foreground="#4b5563").grid(row=6, column=5, sticky="w")

    ttk.Checkbutton(frame, text="Stroke sequence bias", variable=app.four_phase_moving_sequence, command=lambda: app.applier.commit()).grid(
        row=7, column=0, sticky="w", pady=3
    )
    ttk.Label(frame, text="Max blend").grid(row=7, column=1, sticky="e")
    app.applier.bind_spinbox(ttk.Spinbox(frame, from_=0, to=1, increment=0.05, textvariable=app.four_phase_moving_sequence_depth, width=7)).grid(
        row=7, column=2, sticky="w", padx=6
    )
    ttk.Label(frame, text="Stroke portion").grid(row=7, column=3, sticky="e")
    app.applier.bind_spinbox(ttk.Spinbox(frame, from_=0.1, to=1, increment=0.05, textvariable=app.four_phase_moving_sequence_width, width=7)).grid(
        row=7, column=4, sticky="w", padx=6
    )
    ttk.Label(frame, textvariable=app.four_phase_moving_sequence_live, foreground="#4b5563").grid(row=7, column=5, sticky="w")


def _build_depth_spread_frame(app, frame: ttk.LabelFrame) -> None:
    for col, (label, var, lo, hi, step) in enumerate((
        ("Tip retention at full depth", app.four_phase_tip_retention, 0, 1, 0.05),
        ("Spread softness", app.four_phase_spread_softness, 0, 1, 0.05),
        ("Full-depth capture", app.four_phase_full_depth_capture, 0, 0.20, 0.01),
    )):
        ttk.Label(frame, text=label).grid(row=0, column=col * 2, sticky="w", padx=(0, 4))
        sp = ttk.Spinbox(frame, from_=lo, to=hi, increment=step, textvariable=var, width=7)
        sp.grid(row=0, column=col * 2 + 1, sticky="w", padx=(0, 14))
        app.applier.bind_spinbox(sp)


def _build_howl_frame(app, frame: ttk.LabelFrame) -> dict[str, list]:
    groups: dict[str, list] = {"positional": [], "dynamic": [], "howl": [], "pulse": []}

    def track(kind: str, *widgets):
        groups[kind].extend(widgets)

    w0_lbl = ttk.Label(frame, text="Sensation width")
    w0_lbl.grid(row=0, column=0, sticky="w")
    w0_sp = app.applier.bind_spinbox(ttk.Spinbox(frame, from_=0, to=1, increment=0.05, textvariable=app.howl_width, width=8))
    w0_sp.grid(row=1, column=0, sticky="w", padx=(0, 10))
    track("positional", w0_lbl, w0_sp)

    p_lbl = ttk.Label(frame, text="Dynamic panning")
    p_lbl.grid(row=0, column=1, sticky="w")
    p_sp = app.applier.bind_spinbox(ttk.Spinbox(frame, from_=0, to=1, increment=0.05, textvariable=app.howl_pan, width=8))
    p_sp.grid(row=1, column=1, sticky="w", padx=(0, 10))
    track("dynamic", p_lbl, p_sp)

    b_lbl = ttk.Label(frame, text="Slow-motion boost")
    b_lbl.grid(row=0, column=2, sticky="w")
    b_sp = app.applier.bind_spinbox(ttk.Spinbox(frame, from_=0, to=0.99, increment=0.05, textvariable=app.howl_boost, width=8))
    b_sp.grid(row=1, column=2, sticky="w", padx=(0, 10))

    s_lbl = ttk.Label(frame, text="Smoothing (s)")
    s_lbl.grid(row=0, column=3, sticky="w")
    s_sp = app.applier.bind_spinbox(ttk.Spinbox(frame, from_=0.01, to=1, increment=0.05, textvariable=app.howl_sigma, width=8))
    s_sp.grid(row=1, column=3, sticky="w", padx=(0, 10))

    t_lbl = ttk.Label(frame, text="Thump strength")
    t_lbl.grid(row=0, column=4, sticky="w")
    t_sp = app.applier.bind_spinbox(ttk.Spinbox(frame, from_=0, to=1, increment=0.05, textvariable=app.howl_thump, width=8))
    t_sp.grid(row=1, column=4, sticky="w")
    track("pulse", t_lbl, t_sp)

    pulse_chk = ttk.Checkbutton(
        frame, text="Howl pulse frequency and low-frequency thump",
        variable=app.howl_pulse, command=lambda: app.applier.commit(),
    )
    pulse_chk.grid(row=2, column=0, columnspan=4, sticky="w", pady=(6, 2))
    track("howl", pulse_chk)

    pulse_note = ttk.Label(
        frame, text="Requires ReStim P0 1–100 Hz, P1 3–20 cycles. Carrier and rise remain Vector controls.",
        foreground="#6b7280", wraplength=740,
    )
    pulse_note.grid(row=3, column=0, columnspan=5, sticky="w")
    track("pulse", pulse_note)

    for idx, (label, var, lo, hi, step) in enumerate((
        ("Pulse min (Hz)", app.howl_freq_min, 1, 100, 1),
        ("Pulse max (Hz)", app.howl_freq_max, 1, 100, 1),
        ("Freq balance A", app.howl_balance_a, 0, 1, 0.05),
        ("Freq balance B", app.howl_balance_b, 0, 1, 0.05),
        ("Amplitude scaling", app.howl_scaling, 0, 1, 0.05),
        ("Positional effect", app.howl_position_strength, 0, 1, 0.05),
    )):
        r = 4 + (idx // 3) * 2
        c = idx % 3
        lbl = ttk.Label(frame, text=label)
        lbl.grid(row=r, column=c, sticky="w", padx=(0, 10), pady=(4, 0))
        sp = app.applier.bind_spinbox(ttk.Spinbox(frame, from_=lo, to=hi, increment=step, textvariable=var, width=8))
        sp.grid(row=r + 1, column=c, sticky="w", padx=(0, 10))
        if idx < 2:
            track("pulse", lbl, sp)
    return groups


def _build_timing_envelopes_card(app, parent: ttk.Frame, row: int) -> None:
    from .app import ENVELOPE_SETTING_AXES
    card = _card(parent, "Timing, Damping & Envelopes (Per-Axis)", row, 0)
    top = ttk.Frame(card)
    top.grid(row=0, column=0, columnspan=4, sticky="w", pady=(0, 6))
    ttk.Label(top, text="Global pulse smoothing window (s):").pack(side="left")
    app.applier.bind_spinbox(ttk.Spinbox(top, from_=0, to=20, increment=0.5, textvariable=app.pulse_smoothing_seconds, width=7)).pack(
        side="left", padx=6
    )
    ttk.Label(top, text="0 uses per-axis damping alone.", foreground="#6b7280").pack(side="left", padx=6)

    app._pulse_command_readouts = []
    # Build Volume (V0) envelope + 4 primary pulse axes in a clean compact grid
    for idx, (env_name, axis_code) in enumerate(ENVELOPE_SETTING_AXES):
        base_r = idx * 3 + 1
        nice = {
            "volume": "Primary Volume (V0)",
            "frequency": "Carrier Frequency (C0)",
            "pulse_frequency": "Pulse Frequency (P0)",
            "pulse_rise": "Pulse Rise Time (P3)",
            "pulse_width": "Pulse Width (P1)",
        }[env_name]
        ttk.Label(card, text=nice, font=("TkDefaultFont", 9, "bold")).grid(row=base_r, column=0, sticky="w", pady=(6, 0))
        if env_name != "volume":
            axis_key = PRIMARY_PULSE_AXES[idx - 1]
            ctrl = ttk.Frame(card)
            ctrl.grid(row=base_r, column=1, columnspan=3, sticky="w", pady=(6, 0))
            ttk.Label(ctrl, text="Damp (s)").pack(side="left")
            app.applier.bind_spinbox(ttk.Spinbox(ctrl, from_=0, to={"frequency": 10, "pulse_frequency": 30, "pulse_rise": 10, "pulse_width": 30}[axis_key], increment=0.05, textvariable=getattr(app, f"{axis_key}_damping"), width=6)).pack(side="left", padx=(3, 10))
            ttk.Label(ctrl, text="Timing (ms)").pack(side="left")
            app.applier.bind_spinbox(ttk.Spinbox(ctrl, from_=-500, to=500, increment=10, textvariable=getattr(app, f"{axis_key}_offset_ms"), width=6)).pack(side="left", padx=(3, 10))
            ttk.Label(ctrl, text="Phase (°)").pack(side="left")
            app.applier.bind_spinbox(ttk.Spinbox(ctrl, from_=-180, to=180, increment=5, textvariable=getattr(app, f"{axis_key}_phase_degrees"), width=6)).pack(side="left", padx=(3, 8))
            ttk.Button(ctrl, text="Zero", command=lambda k=axis_key: (
                getattr(app, f"{k}_offset_ms").set(0),
                getattr(app, f"{k}_phase_degrees").set(0),
                app.applier.commit(),
            )).pack(side="left", padx=(0, 10))
            readout = tk.StringVar(value="Composed command: --")
            ttk.Label(ctrl, textvariable=readout, foreground="#4b5563").pack(side="left")
            app._pulse_command_readouts.append(readout)

        env_box = ttk.Frame(card)
        env_box.grid(row=base_r + 1, column=1, columnspan=3, sticky="w", pady=(2, 0))
        ttk.Checkbutton(env_box, text="Envelope", variable=getattr(app, f"{env_name}_envelope_enabled"), command=lambda: app.applier.commit()).pack(side="left", padx=(0, 8))
        cap = ENVELOPE_MAX_TAU[axis_code]
        for lbl, suffix, hi, step in (("Attack (s)", "attack", cap, 0.01), ("Release (s)", "release", cap, 0.05), ("Jerk /s³", "jerk", 100000, 10)):
            ttk.Label(env_box, text=lbl).pack(side="left", padx=(0, 3))
            app.applier.bind_spinbox(ttk.Spinbox(env_box, from_=0, to=hi, increment=step, width=6, textvariable=getattr(app, f"{env_name}_envelope_{suffix}"))).pack(side="left", padx=(0, 8))
        ttk.Label(env_box, text="Advance").pack(side="left", padx=(0, 3))
        adv_cb = ttk.Combobox(env_box, values=COMPENSATION_MODES, state="readonly", width=10, textvariable=getattr(app, f"{env_name}_envelope_advance"))
        adv_cb.pack(side="left", padx=(0, 8))
        app.applier.bind_combobox(adv_cb)

        env_status = tk.StringVar(value="Envelope off")
        ttk.Label(card, textvariable=env_status, foreground="#6b7280").grid(row=base_r + 2, column=1, columnspan=3, sticky="w")
        app._envelope_status_vars[env_name] = env_status


def _build_motion_details_card(app, parent: ttk.Frame, row: int) -> None:
    card = _card(parent, "Kinematics, Stroke Shaping & Experimental", row, 0)
    r0 = ttk.Frame(card)
    r0.grid(row=0, column=0, columnspan=4, sticky="w", pady=2)
    for label, var, lo, hi, step in (
        ("Min radius", app.minimum_radius, 0, 0.9, 0.05),
        ("Speed threshold (%)", app.speed_threshold, 0, 100, 1),
        ("Direction change prob.", app.direction_probability, 0, 1, 0.05),
    ):
        ttk.Label(r0, text=label).pack(side="left")
        app.applier.bind_spinbox(ttk.Spinbox(r0, from_=lo, to=hi, increment=step, textvariable=var, width=7)).pack(side="left", padx=(4, 14))

    r1 = ttk.Frame(card)
    r1.grid(row=1, column=0, columnspan=4, sticky="w", pady=3)
    ttk.Checkbutton(r1, text="Smooth L0 variation", variable=app.jitter_enabled, command=lambda: app.applier.commit()).pack(side="left", padx=(0, 8))
    ttk.Label(r1, text="Max shift (±L0)").pack(side="left")
    app.applier.bind_spinbox(ttk.Spinbox(r1, from_=0, to=0.20, increment=0.005, textvariable=app.jitter_amplitude, width=7)).pack(side="left", padx=(4, 10))
    ttk.Label(r1, text="Cycle (s)").pack(side="left")
    app.applier.bind_spinbox(ttk.Spinbox(r1, from_=0.05, to=30, increment=0.05, textvariable=app.jitter_cycle_seconds, width=7)).pack(side="left", padx=4)

    r2 = ttk.Frame(card)
    r2.grid(row=2, column=0, columnspan=4, sticky="w", pady=3)
    ttk.Checkbutton(r2, text="Scale optional effects with speed", variable=app.speed_linked_variation, command=lambda: app.applier.commit()).pack(side="left", padx=(0, 8))
    ttk.Label(r2, text="Full at speed (%)").pack(side="left")
    app.applier.bind_spinbox(ttk.Spinbox(r2, from_=1, to=100, increment=1, textvariable=app.variation_full_speed_percent, width=6)).pack(side="left", padx=(4, 10))
    ttk.Label(r2, text="Response (s)").pack(side="left")
    app.applier.bind_spinbox(ttk.Spinbox(r2, from_=0.05, to=10, increment=0.05, textvariable=app.variation_fade_seconds, width=6)).pack(side="left", padx=(4, 10))
    ttk.Label(r2, textvariable=app.variation_depth_live, foreground="#4b5563").pack(side="left")

    r3 = ttk.Frame(card)
    r3.grid(row=3, column=0, columnspan=4, sticky="w", pady=3)
    ttk.Checkbutton(r3, text="Boost volume near stroke reversal", variable=app.four_phase_reversal_emphasis, command=lambda: app.applier.commit()).pack(side="left", padx=(0, 8))
    ttk.Label(r3, text="Window (s)").pack(side="left")
    app.applier.bind_spinbox(ttk.Spinbox(r3, from_=0.05, to=1.5, increment=0.05, textvariable=app.four_phase_reversal_window, width=6)).pack(side="left", padx=(4, 10))
    ttk.Label(r3, text="Boost (+×)").pack(side="left")
    app.applier.bind_spinbox(ttk.Spinbox(r3, from_=0, to=1, increment=0.05, textvariable=app.four_phase_reversal_strength, width=6)).pack(side="left", padx=(4, 10))
    ttk.Label(r3, textvariable=app.four_phase_reversal_live, foreground="#4b5563").pack(side="left")

    r4 = ttk.Frame(card)
    r4.grid(row=4, column=0, columnspan=4, sticky="w", pady=3)
    ttk.Checkbutton(r4, text="Stroke-phase texture", variable=app.four_phase_stroke_phase_texture, command=lambda: app.applier.commit()).pack(side="left", padx=(0, 8))
    ttk.Label(r4, text="Rising vol ×").pack(side="left")
    app.applier.bind_spinbox(ttk.Spinbox(r4, from_=0.8, to=1, increment=0.01, textvariable=app.motion_rising_volume_multiplier, width=6)).pack(side="left", padx=(4, 10))
    ttk.Label(r4, text="Falling vol ×").pack(side="left")
    app.applier.bind_spinbox(ttk.Spinbox(r4, from_=0.8, to=1, increment=0.01, textvariable=app.motion_falling_volume_multiplier, width=6)).pack(side="left", padx=(4, 10))
    ttk.Label(r4, text="Accelerating width ×").pack(side="left")
    app.applier.bind_spinbox(ttk.Spinbox(r4, from_=0.2, to=3, increment=0.05, textvariable=app.four_phase_acceleration_width_scale, width=6)).pack(side="left", padx=(4, 10))
    ttk.Label(r4, text="Decelerating width ×").pack(side="left")
    app.applier.bind_spinbox(ttk.Spinbox(r4, from_=0.2, to=3, increment=0.05, textvariable=app.four_phase_deceleration_width_scale, width=6)).pack(side="left", padx=4)

    r5 = ttk.Frame(card)
    r5.grid(row=5, column=0, columnspan=4, sticky="w", pady=3)
    ttk.Checkbutton(r5, text="Preserve stroke range (experimental; Modes 1–3)", variable=app.preserve_stroke_range, command=lambda: app.applier.commit()).pack(side="left", padx=(0, 8))
    ttk.Checkbutton(r5, text="Magik keyframe arcs (ReStim Original)", variable=app.magik_keyframe_arcs, command=lambda: app.applier.commit()).pack(side="left")
    app.range_preservation_live = tk.StringVar(value="Stroke range: OFF")
    ttk.Label(card, textvariable=app.range_preservation_live, foreground="#6b7280").grid(row=6, column=0, columnspan=4, sticky="w")

    r7 = ttk.Frame(card)
    r7.grid(row=7, column=0, columnspan=4, sticky="w", pady=3)
    ttk.Checkbutton(r7, text="Primary timing variation (experimental)", variable=app.timing_variation_enabled, command=lambda: app.applier.commit()).pack(side="left", padx=(0, 6))
    t_cb = ttk.Combobox(r7, textvariable=app.timing_variation_style, values=TIMING_STYLES, state="readonly", width=18)
    t_cb.pack(side="left", padx=(0, 8))
    app.applier.bind_combobox(t_cb)
    ttk.Label(r7, text="Amount").pack(side="left")
    app.applier.bind_spinbox(ttk.Spinbox(r7, from_=0, to=1, increment=0.05, width=6, textvariable=app.timing_variation_amount)).pack(side="left", padx=(4, 8))
    ttk.Label(r7, text="Groups ×").pack(side="left")
    app.applier.bind_spinbox(ttk.Spinbox(r7, from_=1, to=32, increment=1, width=5, textvariable=app.timing_variation_group_multiplier)).pack(side="left", padx=4)
    app.timing_variation_live = tk.StringVar(value="Timing: OFF")
    ttk.Label(card, textvariable=app.timing_variation_live, foreground="#6b7280").grid(row=8, column=0, columnspan=4, sticky="w")


def _build_rolling_variety_card(app, parent: ttk.Frame, row: int) -> None:
    card = _card(parent, "Rolling Variety", row, 0)
    app.area_targets["Rolling Variety"] = ("signal", card)
    top = ttk.Frame(card)
    top.grid(row=0, column=0, columnspan=6, sticky="ew", pady=(0, 6))
    ttk.Checkbutton(top, text="Enable rolling variety", variable=app.variety_enabled, command=app._variety_toggle).pack(side="left")
    ttk.Button(top, text="Restart cycle from current settings", command=app._variety_toggle).pack(side="left", padx=12)
    ttk.Label(top, textvariable=app.variety_status, font=("TkDefaultFont", 9, "bold"), foreground="#4b5563").pack(side="left", padx=8)

    items = (
        ("Frequency 1.0–0.5", app.variety_frequency, app.variety_frequency_cycle),
        ("Pulse freq ±0.20", app.variety_pulse_frequency, app.variety_pulse_frequency_cycle),
        ("Rise ±0.20", app.variety_pulse_rise, app.variety_pulse_rise_cycle),
        ("Width ±0.20", app.variety_pulse_width, app.variety_pulse_width_cycle),
        ("Phase ±45°", app.variety_phase, app.variety_phase_cycle),
        ("Sequence carousel", app.variety_electrode_morph, app.variety_electrode_morph_cycle),
    )
    for col, (label, var, cycle_var) in enumerate(items):
        ttk.Checkbutton(card, text=label, variable=var, command=app._variety_toggle).grid(row=1, column=col, sticky="w", padx=(0, 10))
        sp = ttk.Spinbox(card, from_=0.5, to=30, increment=0.5, textvariable=cycle_var, width=6)
        sp.grid(row=2, column=col, sticky="w", pady=(2, 0))
        app.applier.bind_spinbox(sp)
    ttk.Label(card, text="Cycle (min) above · Carousel transition (s):").grid(row=3, column=0, columnspan=3, sticky="w", pady=(6, 0))
    app.applier.bind_spinbox(ttk.Spinbox(card, from_=1, to=15, increment=0.5, textvariable=app.variety_electrode_morph_transition_seconds, width=6)).grid(
        row=3, column=3, sticky="w", pady=(6, 0)
    )


def _build_script_modifiers_card(app, parent: ttk.Frame, row: int) -> None:
    card = _card(parent, "Script Modifiers & Authored Tempo", row, 0, pady=(0, 0))
    app.area_targets["Script modifiers"] = ("signal", card)
    top = ttk.Frame(card)
    top.grid(row=0, column=0, columnspan=4, sticky="ew", pady=(0, 6))
    ttk.Checkbutton(top, text="Enable L0 modifier layer", variable=app.modifier_enabled, command=lambda: app.applier.commit()).pack(side="left")
    ttk.Button(top, text="Reset to authored", command=app.reset_modifiers).pack(side="left", padx=10)
    ttk.Label(top, textvariable=app.modifier_status, font=("TkDefaultFont", 9, "bold"), foreground="#4b5563").pack(side="left")

    row1 = ttk.Frame(card)
    row1.grid(row=1, column=0, columnspan=4, sticky="w", pady=3)
    for label, var, lo, hi, step in (
        ("Stroke range", app.modifier_stroke_range, 0.30, 1.50, 0.05),
        ("Position bias", app.modifier_position_bias, -0.35, 0.35, 0.01),
        ("Curve smoothing", app.modifier_smoothing, 0.0, 1.0, 0.05),
        ("Transition (s)", app.modifier_transition_seconds, 0.0, 5.0, 0.05),
    ):
        ttk.Label(row1, text=label).pack(side="left")
        app.applier.bind_spinbox(ttk.Spinbox(row1, from_=lo, to=hi, increment=step, textvariable=var, width=6)).pack(side="left", padx=(4, 12))

    tempo_row = ttk.Frame(card)
    tempo_row.grid(row=2, column=0, columnspan=4, sticky="w", pady=(8, 0))
    ttk.Label(tempo_row, text="Authored tempo:").pack(side="left", padx=(0, 6))
    for label, scale in (("0.5× · slower", 0.5), ("1× · authored", 1.0), ("2× · faster", 2.0)):
        ttk.Button(tempo_row, text=label, command=lambda s=scale: app._apply_semantic_tempo(s)).pack(side="left", padx=(0, 4))
    ttk.Label(tempo_row, text="Duration (s):").pack(side="left", padx=(10, 4))
    ttk.Combobox(tempo_row, textvariable=app.modifier_tempo_duration_seconds, values=(10, 15, 30, 60, 90, 120), state="readonly", width=6).pack(side="left")
    ttk.Label(tempo_row, textvariable=app.modifier_tempo_status, foreground="#4b5563").pack(side="left", padx=10)


def build_automation_tab(app, body: ttk.Frame) -> None:
    """Tab 4: Director API, Semantic Profiles, Passages, MFP Axis Routing, and Controller."""
    body.columnconfigure(0, weight=1)

    # 1. Director API
    dir_card = _card(body, "Director API (Optional Loopback Control)", 0, 0)
    app.area_targets["Director"] = ("automation", dir_card)
    ttk.Checkbutton(dir_card, text="Enable local Director API", variable=app.director_enabled, command=app._director_enabled_changed).grid(row=0, column=0, sticky="w")
    ttk.Label(dir_card, text="Host").grid(row=0, column=1, sticky="e", padx=(12, 4))
    ttk.Entry(dir_card, textvariable=app.director_host, width=16).grid(row=0, column=2, sticky="w")
    ttk.Label(dir_card, text="Port").grid(row=0, column=3, sticky="e", padx=(12, 4))
    ttk.Spinbox(dir_card, from_=1024, to=65535, textvariable=app.director_port, width=7).grid(row=0, column=4, sticky="w")
    ttk.Checkbutton(dir_card, text="Allow curated Director custom events", variable=app.director_events_enabled, command=app._director_events_enabled_changed).grid(
        row=1, column=0, columnspan=2, sticky="w", pady=(6, 0)
    )
    ttk.Checkbutton(
        dir_card, text="Auto reserve event volume headroom",
        variable=app.event_volume_headroom_auto,
        command=lambda: (app._publish_output_config(), app._save_settings()),
    ).grid(row=1, column=2, columnspan=2, sticky="w", padx=(8, 0), pady=(6, 0))
    ttk.Button(dir_card, text="Save Director settings", command=app._save_settings).grid(row=1, column=4, sticky="e", pady=(6, 0))

    # Tablet remote (alpha100): same server, PIN required from anything that isn't this PC.
    remote_row = ttk.Frame(dir_card)
    remote_row.grid(row=2, column=0, columnspan=5, sticky="w", pady=(8, 0))
    ttk.Checkbutton(remote_row, text="Allow LAN tablet remote", variable=app.director_lan_remote,
                    command=app._director_lan_remote_changed).pack(side="left")
    ttk.Checkbutton(remote_row, text="Lock remote during Gwendolyn/Director session (STOP stays live)",
                    variable=app.director_remote_lock_session,
                    command=app._director_remote_lock_changed).pack(side="left", padx=(12, 0))
    ttk.Button(remote_row, text="New PIN", command=app._new_remote_pin).pack(side="left", padx=(12, 0))
    ttk.Label(dir_card, textvariable=app.director_remote_status, foreground="#4b5563",
              font=("TkDefaultFont", 9, "bold")).grid(row=3, column=0, columnspan=5, sticky="w", pady=(4, 0))
    app._refresh_remote_status()

    # 2. Passages & Generated Motion
    pass_card = _card(body, "Passages & Generated Motion", 1, 0)
    ttk.Button(pass_card, text="Open Passage & Motion Workbench…", command=lambda: show_passages(app)).pack(side="left", padx=(0, 8))
    ttk.Button(pass_card, text="Open Ceiling-Relative Sequencer…", command=lambda: show_sequences(app)).pack(side="left")

    # 3. Semantic Profiles & Spatial Gain
    sem_card = _card(body, "Semantic Profiles & Spatial Gain", 2, 0)
    app.area_targets["Semantic profiles"] = ("automation", sem_card)
    sem_card.columnconfigure(0, weight=1, uniform="sem_cols")
    sem_card.columnconfigure(1, weight=1, uniform="sem_cols")

    app._director_apply_buttons = {}

    def _make_apply_button(parent: tk.Widget, kind: str, label: str) -> tk.Button:
        btn = tk.Button(
            parent, text="Apply", padx=10, pady=2, borderwidth=1, cursor="hand2",
            command=lambda k=kind, x=label: app._apply_director_profile(k, x),
        )
        app._director_apply_buttons[(kind, label)] = btn
        return btn

    for col, (title, kind, names, profiles_dict, status_dict) in enumerate((
        ("Texture Profiles", "texture", app.TEXTURE_PROFILE_NAMES, app._director_texture_profiles, app._director_texture_status_vars),
        ("Variation Profiles", "variation", app.VARIATION_PROFILE_NAMES, app._director_variation_profiles, app._director_variation_status_vars),
    )):
        sub = ttk.LabelFrame(sem_card, text=title, padding=8)
        sub.grid(row=0, column=col, sticky="nsew", padx=(0, 6) if col == 0 else (6, 0))
        for r, label in enumerate(names):
            ttk.Label(sub, text=label, width=15).grid(row=r, column=0, sticky="w", pady=2)
            st = tk.StringVar(value="Saved" if label in profiles_dict else "—")
            status_dict[label] = st
            ttk.Label(sub, textvariable=st, width=6, foreground="#4b5563").grid(row=r, column=1, sticky="w", padx=4)
            ttk.Button(sub, text="Capture", command=lambda k=kind, x=label: app._capture_director_profile(k, x)).grid(row=r, column=2, padx=2)
            _make_apply_button(sub, kind, label).grid(row=r, column=3, padx=2, pady=1)

    sym_sub = ttk.LabelFrame(sem_card, text="Symphony Mix Profiles", padding=8)
    sym_sub.grid(row=1, column=0, sticky="nsew", padx=(0, 6), pady=(8, 0))
    for r, label in enumerate(app.SYMPHONY_MIX_PROFILE_NAMES):
        ttk.Label(sym_sub, text=label, width=15).grid(row=r, column=0, sticky="w", pady=2)
        st = tk.StringVar(value="Saved" if label in app._director_symphony_mix_profiles else "—")
        app._director_symphony_mix_status_vars[label] = st
        ttk.Label(sym_sub, textvariable=st, width=6, foreground="#4b5563").grid(row=r, column=1, sticky="w", padx=4)
        ttk.Button(sym_sub, text="Capture", command=lambda x=label: app._capture_director_profile("symphony_mix", x)).grid(row=r, column=2, padx=2)
        _make_apply_button(sym_sub, "symphony_mix", label).grid(row=r, column=3, padx=2, pady=1)

    spatial_sub = ttk.LabelFrame(sem_card, text="Primary, Top & Bottom Spatial (Director)", padding=8)
    spatial_sub.grid(row=1, column=1, sticky="nsew", padx=(6, 0), pady=(8, 0))
    spatial_sub.columnconfigure(1, weight=1)

    ttk.Label(spatial_sub, text="Primary Spatial:", width=14).grid(row=0, column=0, sticky="w", pady=3)
    primary_labels = list(app.PRIMARY_SPATIAL_NAMES.items())
    primary_label_by_key = dict(primary_labels)
    primary_key_by_label = {v: k for k, v in primary_labels}
    primary_disp = tk.StringVar(value=primary_label_by_key.get(app.director_primary_spatial.get(), primary_labels[0][1]))
    primary_cb = ttk.Combobox(spatial_sub, textvariable=primary_disp, values=[v for _k, v in primary_labels], state="readonly", width=22)
    primary_cb.grid(row=0, column=1, sticky="ew", padx=(4, 4), pady=3)

    def _on_primary_selected(_e=None):
        key = primary_key_by_label.get(primary_disp.get())
        if key:
            app._set_director_primary_spatial(key)
            app.director_semantic_status.set(f"Primary spatial set to {primary_disp.get()}")

    primary_cb.bind("<<ComboboxSelected>>", _on_primary_selected, add="+")
    app.director_primary_spatial.trace_add(
        "write",
        lambda *_a: primary_disp.set(primary_label_by_key.get(app.director_primary_spatial.get(), primary_labels[0][1])),
    )

    ttk.Label(spatial_sub, text="Top Focus:", width=14).grid(row=1, column=0, sticky="w", pady=3)
    top_cb = ttk.Combobox(spatial_sub, textvariable=app.director_top_focus, values=app.TOP_FOCUS_PROFILE_NAMES, state="readonly", width=22)
    top_cb.grid(row=1, column=1, sticky="ew", padx=(4, 4), pady=3)
    top_cb.bind(
        "<<ComboboxSelected>>",
        lambda _e: (app.apply_config(), app._save_settings(), app.director_semantic_status.set(f"Top focus set to {app.director_top_focus.get()}")),
        add="+",
    )

    ttk.Label(spatial_sub, text="Bottom Focus:", width=14).grid(row=2, column=0, sticky="w", pady=3)
    bot_cb = ttk.Combobox(spatial_sub, textvariable=app.director_bottom_focus, values=app.BOTTOM_FOCUS_PROFILE_NAMES, state="readonly", width=22)
    bot_cb.grid(row=2, column=1, sticky="ew", padx=(4, 4), pady=3)
    bot_cb.bind(
        "<<ComboboxSelected>>",
        lambda _e: (app.apply_config(), app._save_settings(), app.director_semantic_status.set(f"Bottom focus set to {app.director_bottom_focus.get()}")),
        add="+",
    )

    # Prostate Harmony (same setting as the Prostate Controls dropdown; live, saved).
    ttk.Label(spatial_sub, text="Prostate Harmony:", width=17).grid(row=3, column=0, sticky="w", pady=3)
    harm_cb = ttk.Combobox(spatial_sub, textvariable=app.prostate_harmony_style, values=HARMONY_LABELS,
                           state="readonly", width=22)
    harm_cb.grid(row=3, column=1, sticky="ew", padx=(4, 4), pady=3)
    harm_cb.bind(
        "<<ComboboxSelected>>",
        lambda _e: (app._save_settings(),
                    app.director_semantic_status.set(f"Prostate harmony set to {app.prostate_harmony_style.get()}")),
        add="+",
    )

    ttk.Label(
        spatial_sub,
        text="Secondary spatial: Bottom Focus and Prostate Harmony (secondary/prostate path)",
        foreground="#4b5563",
        font=("TkDefaultFont", 8),
    ).grid(row=4, column=0, columnspan=2, sticky="w", pady=(6, 0))
    ttk.Label(spatial_sub, text=FOUR_PHASE_ONLY_NOTE, foreground=FOUR_PHASE_NOTE_COLOUR,
              font=("TkDefaultFont", 8)).grid(row=5, column=0, columnspan=2, sticky="w", pady=(2, 0))

    gain_frame = ttk.LabelFrame(sem_card, text="Spatial Gain Overlay", padding=8)
    gain_frame.grid(row=2, column=0, columnspan=2, sticky="ew", pady=(8, 0))
    for r, (region, label, step_var, min_var, max_var, disp_var) in enumerate((
        ("top", "Top Gain", app.top_spatial_gain_step_percent, app.top_spatial_gain_min_percent, app.top_spatial_gain_max_percent, app.top_spatial_gain_display),
        ("bottom", "Bottom Gain", app.bottom_spatial_gain_step_percent, app.bottom_spatial_gain_min_percent, app.bottom_spatial_gain_max_percent, app.bottom_spatial_gain_display),
    )):
        ttk.Label(gain_frame, text=label, width=12).grid(row=r, column=0, sticky="w", pady=3)
        ttk.Button(gain_frame, text="−", width=3, command=lambda reg=region: app._change_spatial_gain(reg, "decrease")).grid(row=r, column=1, padx=2)
        ttk.Button(gain_frame, text="+", width=3, command=lambda reg=region: app._change_spatial_gain(reg, "increase")).grid(row=r, column=2, padx=2)
        ttk.Button(gain_frame, text="Restore", command=lambda reg=region: app._change_spatial_gain(reg, "restore")).grid(row=r, column=3, padx=(2, 10))
        ttk.Label(gain_frame, text="Step%").grid(row=r, column=4)
        ttk.Spinbox(gain_frame, from_=1, to=25, increment=1, width=5, textvariable=step_var).grid(row=r, column=5, padx=4)
        ttk.Label(gain_frame, text="Min/Max%").grid(row=r, column=6)
        ttk.Spinbox(gain_frame, from_=10, to=100, increment=5, width=5, textvariable=min_var).grid(row=r, column=7, padx=2)
        ttk.Spinbox(gain_frame, from_=100, to=200, increment=5, width=5, textvariable=max_var).grid(row=r, column=8, padx=(2, 8))
        ttk.Label(gain_frame, textvariable=disp_var, foreground="#4b5563").grid(row=r, column=9, sticky="w")
    ttk.Label(sem_card, textvariable=app.director_semantic_status, foreground="#15803d").grid(row=3, column=0, columnspan=2, sticky="w", pady=(6, 0))

    # 4. MFP Authored-Axis Routing
    route_card = _card(body, "MFP Authored-Axis Routing", 3, 0)
    app.area_targets["MFP axes"] = ("automation", route_card)
    pol = ttk.Frame(route_card)
    pol.pack(fill="x", pady=(0, 6))
    ttk.Label(pol, text="Routing policy:", font=("TkDefaultFont", 9, "bold")).pack(side="left")
    ttk.Radiobutton(pol, text="Manual selected axes", variable=app.authored_routing_mode, value="Manual selected axes", command=app._save_settings).pack(side="left", padx=(10, 6))
    ttk.Radiobutton(pol, text="Auto authored ReStim set", variable=app.authored_routing_mode, value="Auto authored ReStim set", command=app._save_settings).pack(side="left")
    app._routing_summary_var = tk.StringVar(value="Routing mode: VECTOR GENERATION")
    ttk.Label(route_card, textvariable=app._routing_summary_var, foreground="#4b5563").pack(anchor="w")
    app._routing_axes_frame = ttk.Frame(route_card)
    app._routing_axes_frame.pack(fill="x", pady=(4, 0))
    app._routing_controls = {}

    # 5. Xbox Controller & Shortcuts
    ctrl = _card(body, "Xbox Controller & Keyboard Shortcuts", 4, 0, pady=(0, 0))
    app.area_targets["Xbox controller"] = ("automation", ctrl)
    row0 = ttk.Frame(ctrl)
    row0.pack(fill="x")
    ttk.Checkbutton(row0, text="Enable controller / shortcuts", variable=app.controller_enabled, command=app._controller_enabled_changed).pack(side="left")
    ttk.Label(row0, textvariable=app.controller_status, font=("TkDefaultFont", 9, "bold")).pack(side="left", padx=10)
    ttk.Checkbutton(row0, text="Direct Xbox input (works without focus)", variable=app.direct_controller_enabled).pack(side="left", padx=8)
    ttk.Label(row0, text="Step").pack(side="left", padx=(8, 4))
    ttk.Spinbox(row0, from_=0.005, to=0.25, increment=0.005, textvariable=app.controller_fine_step, width=6).pack(side="left")
    ttk.Label(row0, text="Phase step (°)").pack(side="left", padx=(8, 4))
    ttk.Spinbox(row0, from_=1, to=45, increment=1, textvariable=app.prostate_phase_step, width=5).pack(side="left")
    ttk.Label(
        ctrl,
        text="Keyboard: W/S Freq ramp · A/D Pulse freq · I/K Rise · J/L Width · O Sequence · [ / ] Preset A/B · PgUp/PgDn Phase · Enter Resume · Space Neutral · Esc Stop",
        foreground="#4b5563", wraplength=820, justify="left",
    ).pack(anchor="w", pady=(6, 0))
    ttk.Label(
        ctrl,
        text="Xbox: D-pad Freq/Pulse freq · LB+D-pad Rise/Width · RB Sequence (LB+RB Preset A/B) · X/Y Phase · A Resume · B Neutral · Menu Stop",
        foreground="#6b7280", wraplength=820, justify="left",
    ).pack(anchor="w", pady=(2, 0))

    # 6. Activity Auto-Switch (Funscript Pattern Rules)
    act_card = _card(body, "Activity Auto-Switch (Funscript Pattern Rules)", 5, 0, pady=(8, 0))
    app.area_targets["Activity rules"] = ("automation", act_card)
    act_top = ttk.Frame(act_card)
    act_top.pack(fill="x")
    ttk.Checkbutton(
        act_top,
        text="Enable automatic Semantic Profile switching",
        variable=app.activity_rules_enabled,
        command=app._activity_rules_changed,
    ).pack(side="left")
    ttk.Checkbutton(
        act_top,
        text="Allow with Gwendolyn (co-pilot)",
        variable=app.activity_rules_allow_with_director,
        command=app._activity_rules_changed,
    ).pack(side="left", padx=(12, 0))
    ttk.Label(act_top, text="Min hold (s):").pack(side="left", padx=(14, 4))
    hold_sp = ttk.Spinbox(
        act_top, from_=3, to=120, increment=1,
        textvariable=app.activity_rules_min_hold, width=5,
        command=app._activity_rules_changed,
    )
    hold_sp.pack(side="left")
    ttk.Button(act_top, text="Edit rules…", command=app._open_activity_rules_editor).pack(side="left", padx=(12, 4))
    ttk.Button(act_top, text="Reset defaults", command=app._reset_activity_rules).pack(side="left")
    ttk.Button(act_top, text="Conductor guide…", command=app.show_conductor_guide).pack(side="right")
    act_stale = ttk.Frame(act_card)
    act_stale.pack(fill="x", pady=(6, 0))
    ttk.Checkbutton(
        act_stale,
        text="Auto switch to next preset if no sustained scene change for",
        variable=app.activity_rules_stale_rotate_enabled,
        command=app._activity_rules_changed,
    ).pack(side="left")
    stale_sp = ttk.Spinbox(
        act_stale, from_=15, to=900, increment=15,
        textvariable=app.activity_rules_stale_rotate_seconds, width=6,
        command=app._activity_rules_changed,
    )
    stale_sp.pack(side="left", padx=(6, 4))
    ttk.Label(act_stale, text="seconds").pack(side="left")
    ttk.Label(
        act_card, textvariable=app.activity_rules_status,
        font=("TkDefaultFont", 9, "bold"), foreground="#1f2937",
    ).pack(anchor="w", pady=(6, 0))
    ttk.Label(
        act_card, textvariable=app.activity_rules_metrics,
        foreground="#4b5563", wraplength=820, justify="left",
    ).pack(anchor="w", pady=(2, 0))


def build_diagnostics_tab(app, container: ttk.Frame) -> None:
    """Tab 5: DiagnosticsPanel (Signal path, Samples, Signal Quality) + Connection Log."""
    container.columnconfigure(0, weight=1)
    container.rowconfigure(0, weight=3)
    container.rowconfigure(1, weight=1)

    diag_frame = ttk.Frame(container)
    diag_frame.grid(row=0, column=0, sticky="nsew", pady=(0, 8))
    app.area_targets["Live diagnostics"] = ("diagnostics", diag_frame)
    app.sections["Live diagnostics"] = _TabSectionProxy(diag_frame)
    app.diagnostics_panel = DiagnosticsPanel(app, diag_frame)

    log_card = ttk.LabelFrame(container, text="Connection & Recovery Log", padding=6)
    log_card.grid(row=1, column=0, sticky="nsew")
    log_card.columnconfigure(0, weight=1)
    log_card.rowconfigure(0, weight=1)
    app.area_targets["Connection log"] = ("diagnostics", log_card)

    log_box = tk.Text(log_card, height=6, wrap="word", state="disabled")
    log_scroll = ttk.Scrollbar(log_card, orient="vertical", command=log_box.yview)
    log_box.configure(yscrollcommand=log_scroll.set)
    log_box.grid(row=0, column=0, sticky="nsew")
    log_scroll.grid(row=0, column=1, sticky="ns")
    app._log_text_box = log_box
    app._log_rendered_count = 0

    btns = ttk.Frame(log_card)
    btns.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(4, 0))
    ttk.Button(btns, text="Copy log", command=lambda: (app.root.clipboard_clear(), app.root.clipboard_append("\n".join(app._connection_events)))).pack(side="left")
    ttk.Button(btns, text="Clear log", command=app._clear_connection_log).pack(side="left", padx=6)
    ttk.Checkbutton(
        btns, text="Record send capture (async)", variable=app.send_capture_enabled,
        command=app._toggle_send_capture,
    ).pack(side="left", padx=(14, 6))
    ttk.Label(btns, textvariable=app.send_capture_status, foreground="#4b5563").pack(side="left")


class _TabSectionProxy:
    """Lightweight compatibility wrapper exposing .body for existing callers/tests."""
    def __init__(self, body):
        self.body = body
        self.collapsed = False
        self.summary = tk.StringVar(value="")

    def _render(self):
        pass
