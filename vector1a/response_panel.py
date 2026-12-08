"""Volume response layout with unified auto-apply and non-blocking tooltips."""
import tkinter as tk
from tkinter import ttk
from .range_bar import RangeBar
from .ui_helpers import add_help_badge


def build_volume_response(app, panel):
    panel.columnconfigure(1, weight=1)

    def heading(text, row):
        ttk.Label(panel, text=text, font=("TkDefaultFont", 10, "bold")).grid(
            row=row, column=0, columnspan=6, sticky="w", pady=(6, 4)
        )

    def spin(variable, row, column, low, high, step):
        widget = ttk.Spinbox(panel, from_=low, to=high, increment=step, textvariable=variable, width=8)
        widget.grid(row=row, column=column, sticky="w", padx=(4, 10), pady=3)
        app.applier.bind_spinbox(widget)
        return widget

    heading("1 · Generated response", 0)
    rest_chk = ttk.Checkbutton(
        panel, text="Reduce volume at rest", variable=app.dynamic_volume,
        command=lambda: app.applier.commit(),
    )
    rest_chk.grid(row=1, column=0, columnspan=2, sticky="w")
    ttk.Label(panel, text="Rest level").grid(row=1, column=2, sticky="e")
    spin(app.volume_rest_level, 1, 3, 0, 1, 0.05)
    ttk.Label(panel, text="Return ramp (s)").grid(row=1, column=4, sticky="e")
    spin(app.volume_ramp_up, 1, 5, 0, 10, 0.1)

    ttk.Label(panel, text="Ramp / speed ratio").grid(row=2, column=0, sticky="w")
    spin(app.volume_ratio, 2, 1, 10, 40, 1)
    rest_lbl = ttk.Frame(panel)
    rest_lbl.grid(row=2, column=2, sticky="e")
    ttk.Label(rest_lbl, text="Rest after (s)").pack(side="left")
    add_help_badge(rest_lbl, "Silence duration before volume and pulse axes drop to rest.").pack(side="left")
    spin(app.volume_idle_seconds, 2, 3, 0.05, 5, 0.05)

    match_row = ttk.Frame(panel)
    match_row.grid(row=2, column=4, columnspan=2, sticky="w", padx=8)
    ttk.Checkbutton(
        match_row, text="Match intensity across spatial modes",
        variable=app.match_spatial_intensity, command=lambda: app.applier.commit(),
    ).pack(side="left")
    add_help_badge(
        match_row,
        "Keeps Primary volume perceived intensity consistent across Moving Focus, Depth Spread, and Howl modes.",
    ).pack(side="left")

    ttk.Label(panel, text="Fall time (s)").grid(row=3, column=0, sticky="w")
    spin(app.volume_fall_seconds, 3, 1, 0, 5, 0.1)
    rev_lbl = ttk.Frame(panel)
    rev_lbl.grid(row=3, column=2, sticky="e")
    ttk.Label(rev_lbl, text="Reversal window (s)").pack(side="left")
    add_help_badge(rev_lbl, "Stroke reversal required for input to count as active (0 = off).").pack(side="left")
    spin(app.stroke_reversal_window, 3, 3, 0, 10, 0.5)
    ttk.Label(panel, text="0 = off for both", foreground="#6b7280").grid(
        row=3, column=4, columnspan=2, sticky="w", padx=8
    )

    app.response_curves_button = ttk.Button(
        panel, text="Edit response curves…", command=app.show_parameter_curves
    )
    app.response_curves_button.grid(row=4, column=0, sticky="w", pady=5)
    app.volume_response_bar = RangeBar(
        panel, width=420, minimum_var=app.volume_response_min,
        maximum_var=app.volume_response_max, command=lambda: app.applier.commit(),
    )
    app.volume_response_bar.grid(row=4, column=1, columnspan=3, sticky="w", padx=8, pady=5)

    app.volume_response_value = tk.StringVar(value="0.0000")
    value = ttk.Frame(panel)
    value.grid(row=4, column=4, sticky="w", padx=8)
    ttk.Label(value, text="Primary").pack()
    ttk.Label(value, textvariable=app.volume_response_value, font=("TkDefaultFont", 10, "bold")).pack()

    ranges = ttk.Frame(panel)
    ranges.grid(row=4, column=5, sticky="w")
    for col, (label, variable) in enumerate((("Min", app.volume_response_min), ("Max", app.volume_response_max))):
        ttk.Label(ranges, text=label).grid(row=0, column=col * 2, padx=(0, 4))
        sp = ttk.Spinbox(ranges, from_=0, to=1, increment=0.01, width=5, textvariable=variable)
        sp.grid(row=0, column=col * 2 + 1, padx=(0, 6))
        app.applier.bind_spinbox(sp)

    heading("2 · Output levels", 5)
    ttk.Label(panel, text="Primary ceiling").grid(row=6, column=0, sticky="w")
    spin(app.four_phase_volume_ceiling, 6, 1, 0, 1, 0.05)
    ttk.Label(panel, text="Base volume (Prostate / Neutral)").grid(row=6, column=2, sticky="e")
    spin(app.volume, 6, 3, 0, 1, 0.01)
    ttk.Button(panel, text="Volume guide…", command=app.show_volume_guide).grid(
        row=6, column=4, columnspan=2, sticky="w", padx=8
    )

    heading("3 · Live outgoing command", 7)
    app.outgoing_volume_value = tk.StringVar(value="Composed V0: no sample yet (before pressure attenuation)")
    ttk.Label(
        panel, textvariable=app.outgoing_volume_value,
        font=("TkDefaultFont", 10, "bold"), wraplength=780, justify="left",
    ).grid(row=8, column=0, columnspan=6, sticky="w", pady=3)
    ttk.Label(
        panel,
        text="Includes spatial gains, events, and authored overrides (before pressure attenuation).",
        wraplength=780, justify="left", foreground="#6b7280",
    ).grid(row=9, column=0, columnspan=6, sticky="w")
