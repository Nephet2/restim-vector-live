"""Main-window compact persistent transport bar, status strip, and help menu."""
import tkinter as tk
from tkinter import ttk

from .output_panel import show_outputs
from .session_header import SessionHeader


def jump_to_section(app, title):
    """Switch to the tab containing the named area and scroll to it."""
    if hasattr(app, "select_area"):
        app.select_area(title)
        return
    section = app.sections[title]
    if section.collapsed:
        section.collapsed = False
        section._render()
    app.root.update_idletasks()
    bounds = app.main_canvas.bbox("all")
    if bounds:
        app.main_canvas.yview_moveto(max(0.0, (section.winfo_y() - 6) / max(1, bounds[3] - bounds[1])))
    section.button.focus_set()


def build_navigation(app):
    header = ttk.Frame(app.root, padding=(12, 8, 12, 6))
    header.grid(row=0, column=0, sticky="ew")
    header.columnconfigure(0, weight=1)

    # Row 0: Persistent Transport + Presets + Advanced Toggle + Help
    controls = ttk.Frame(header)
    controls.grid(row=0, column=0, sticky="ew")
    ttk.Label(controls, text="Vector 1A", font=("TkDefaultFont", 12, "bold")).pack(side="left", padx=(0, 12))

    ttk.Button(controls, text="Resume", command=app.resume).pack(side="left", padx=(0, 4))
    ttk.Button(controls, text="Neutral", command=app.neutral).pack(side="left", padx=(0, 4))
    stop_btn = tk.Button(
        controls, text="STOP ALL", command=app.stop,
        background="#b91c1c", foreground="#ffffff", activebackground="#991b1b",
        activeforeground="#ffffff", relief="flat", padx=10, pady=2,
        font=("TkDefaultFont", 9, "bold"), cursor="hand2",
    )
    stop_btn.pack(side="left", padx=(0, 12))

    ttk.Separator(controls, orient="vertical").pack(side="left", fill="y", padx=6)
    ttk.Label(controls, text="Preset:", foreground="#4b5563").pack(side="left", padx=(2, 4))
    ttk.Button(controls, text="Baseline", command=lambda: app._apply_preset("Baseline")).pack(side="left", padx=(0, 3))
    ttk.Button(controls, text="A", width=3, command=lambda: app._apply_preset("A")).pack(side="left", padx=(0, 3))
    ttk.Button(controls, text="B", width=3, command=lambda: app._apply_preset("B")).pack(side="left", padx=(0, 8))

    ttk.Separator(controls, orient="vertical").pack(side="left", fill="y", padx=6)
    ttk.Checkbutton(
        controls, text="Easy Mode", variable=app.simple_mode,
        command=app._on_simple_mode_changed,
    ).pack(side="left", padx=(4, 6))
    ttk.Checkbutton(
        controls, text="Advanced tuning", variable=app.advanced_mode,
        command=app._on_advanced_mode_changed,
    ).pack(side="left", padx=(0, 6))
    ttk.Checkbutton(
        controls, text="Dark Mode", variable=app.dark_mode,
        command=app._on_dark_mode_changed,
    ).pack(side="left", padx=(0, 8))

    # Right side: Help menu + Tools quick menu + Director status
    ttk.Label(controls, textvariable=app.director_status, width=20, anchor="e", foreground="#4b5563").pack(
        side="right", padx=(6, 0)
    )

    help_btn = ttk.Menubutton(controls, text="Help")
    help_menu = tk.Menu(help_btn, tearoff=False)
    help_menu.add_command(label="Quick Setup Guide", command=app.show_setup_guide)
    help_menu.add_command(label="Copy AI Setup Guide (for Claude / ChatGPT)", command=app.copy_ai_setup_guide)
    help_menu.add_separator()
    help_menu.add_command(label="Volume & Response", command=app.show_volume_guide)
    help_menu.add_command(label="Pulse Ratios & Lag", command=app.show_pulse_guide)
    help_menu.add_command(label="Motion Controls", command=app.show_motion_guide)
    help_menu.add_command(label="Spatial & Four-Phase", command=app.show_four_phase_guide)
    help_btn.configure(menu=help_menu)
    help_btn.pack(side="right", padx=(4, 0))

    tools_btn = ttk.Menubutton(controls, text="Devices & Editors")
    tools_menu = tk.Menu(tools_btn, tearoff=False)
    tools_menu.add_command(label="Handy & VacuGlide (Motion + Intensity)", command=lambda: show_outputs(app))
    tools_menu.add_command(label="Pressure Sensor (Civet)", command=lambda: app.pressure_control.show(app.root, app.stop))
    tools_menu.add_command(label="Pawprints Curves (Move / Angle)", command=lambda: app.motion_control.show(app.root, app.stop))
    tools_menu.add_command(label="ReStim IMU Curves (Hip Thrust)", command=lambda: app.restim_sensors.imu_control.show(app.root, app.stop))
    tools_menu.add_separator()
    tools_menu.add_command(label="Response Curve Editor", command=app.show_parameter_curves)
    tools_menu.add_command(label="Spatial Curve Editor", command=app.show_custom_curves)
    tools_menu.add_command(label="Passages & Generated Motion", command=lambda: app.open_passages_workbench())
    tools_menu.add_command(label="Ceiling-Relative Sequencer", command=lambda: app.open_sequence_workbench())
    tools_btn.configure(menu=tools_menu)
    tools_btn.pack(side="right", padx=(4, 0))

    app.navigation_menus = {"Devices & Editors": tools_menu, "Help": help_menu}

    # Row 1: Compact Playback Input + Clickable Status Badges
    app.session_header = SessionHeader(header, app, (
        ("ReStim Primary", lambda: app.select_area("ReStim output")),
        ("ReStim Prostate", lambda: app.select_area("ReStim output")),
        ("Handy", lambda: show_outputs(app)),
        ("VacuGlide", lambda: show_outputs(app)),
    ))

    # Row 2: Non-blocking inline validation / notice bar (hidden when empty)
    banner = tk.Frame(header, background="#fef3c7", padx=8, pady=4)
    banner.grid(row=2, column=0, sticky="ew", pady=(4, 0))
    tk.Label(
        banner, textvariable=app.validation_status,
        background="#fef3c7", foreground="#92400e", anchor="w",
        font=("TkDefaultFont", 9),
    ).pack(side="left", fill="x", expand=True)
    banner.grid_remove()
    app._validation_banner = banner

    ttk.Separator(header, orient="horizontal").grid(row=3, column=0, sticky="ew", pady=(6, 0))
    app.navigation_header = header
