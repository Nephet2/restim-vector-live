"""Compact live session overview built from local playback and output state."""
import time
import tkinter as tk
from tkinter import ttk

from .direct_player import DEOVR, HERESPHERE, MFP, MPC
from .handy_control import MODES as HANDY_MODES
from .timeline import FunscriptTimeline
from .ui_helpers import StatusBadge


def mfp_session_status(feed, timeline):
    if not feed["running"]:
        clock = "Listener stopped"
    elif feed["last_l0_age"] is None:
        clock = "Listening for L0"
    elif feed["last_l0_age"] >= 2.0:
        clock = f"L0 quiet ({feed['last_l0_age']:.0f}s)"
    else:
        clock = f"Receiving L0 ({feed['last_transport']})"
    mode = timeline["clock_source"]
    if mode in (FunscriptTimeline.CLOCK_AUTO, FunscriptTimeline.CLOCK_MPC, FunscriptTimeline.CLOCK_VLC):
        health = timeline["media_clock_health"]
        player = timeline["media_player"] or "Player"
        if player == "MPC":
            player = MPC
        elif not timeline["media_connected"]:
            player = "Player"
        age = timeline["media_sample_age_seconds"]
        if timeline["media_connected"] and (health == "stale" or (age is not None and age >= 3.0)):
            clock += f" / {player} stale"
        elif timeline["media_connected"] and health in ("live", "checking", "paused", "idle"):
            clock += f" / {player} {health}"
    elif mode == FunscriptTimeline.CLOCK_MANUAL:
        clock += " / Manual clock"
    elif timeline["loaded"]:
        clock += " / Estimated clock"
    return clock, timeline["file"] or "No script loaded"


def restim_session_status(health, engine_state, input_ready, generated):
    if not health["connected"]:
        return "Disconnected"
    if not input_ready and engine_state in ("Running", "Buffering"):
        state = "Waiting for input"
    else:
        state = engine_state
    if generated and engine_state in ("Running", "Buffering"):
        state += " (generated)"
    age = health["tx_age"]
    write = f" · {age:.1f}s ago" if age is not None else ""
    return f"Connected · {state}{write}"


def handy_session_status(control):
    output = control.output
    source = HANDY_MODES[control.mode]
    pending = output.pending[0] if output.pending else None
    if pending == "stop":
        state = "Stopping…"
    elif pending == "connect":
        state = "Connecting…"
    elif output.error:
        state = "Error (see Handy)"
    elif control.previewing:
        state = "Preview"
    elif not output.connected:
        state = "Disconnected"
    elif control.playing:
        if control._waiting:
            state = "Waiting for clock"
        elif pending == "prepare" or (not control.native_manual and not output.stream_started):
            state = "Preparing…"
        elif pending == "motion":
            state = "Command pending"
        else:
            state = "Playing"
    else:
        state = "Stopped" if output.detail == "Stop confirmed" else "Idle"
    return f"{source} · {state}"


def vacu_session_status(control, state):
    source = control.source_name
    phase = state["state"]
    speed = state["confirmed_speed_percent"]
    if phase == "stopping" or control.stopping:
        detail = "Stopping…"
    elif phase == "unknown" or control.error or state["error"]:
        detail = "Unconfirmed (see VacuGlide)"
    elif phase == "connecting":
        detail = "Connecting…"
    elif state["ownership"] != "vector":
        detail = "Disconnected"
    elif control.playing:
        detail = f"{control.target:.0f}%"
        if speed is not None:
            detail += f" ({speed:g}%)"
    elif state["stop_verified"]:
        detail = "Paused"
    elif phase == "running":
        detail = f"Running ({speed:g}%)" if speed is not None else "Running"
    else:
        detail = "Idle"
    return f"{source} · {detail}"


def _tone_from_text(text: str) -> str:
    low = text.lower()
    if any(word in low for word in ("error", "unconfirmed", "fault", "stale")):
        return "error"
    if any(word in low for word in ("waiting", "connecting", "stopping", "preparing", "pending", "paused")):
        return "warn"
    if any(word in low for word in ("connected", "playing", "running", "receiving", "fresh")):
        return "ok"
    return "idle"


class SessionHeader:
    def __init__(self, parent, app, outputs):
        self.app = app
        body = ttk.Frame(parent)
        body.grid(row=1, column=0, sticky="ew", pady=(4, 0))
        body.columnconfigure(0, weight=1)

        # Row 0: Compact playback source selector
        source = ttk.Frame(body)
        source.grid(row=0, column=0, sticky="ew")
        ttk.Label(source, text="Input:").pack(side="left")
        input_box = ttk.Combobox(
            source, textvariable=app.playback_input,
            values=(MFP, MPC, HERESPHERE, DEOVR), state="readonly", width=15,
        )
        input_box.pack(side="left", padx=(4, 4))
        input_box.bind("<<ComboboxSelected>>", app._show_playback_endpoint)
        ttk.Button(source, text="Apply", command=app._apply_playback_input).pack(side="left", padx=(0, 8))
        ttk.Label(source, text="Host:").pack(side="left")
        app._playback_host = ttk.Entry(source, width=14)
        app._playback_host.pack(side="left", padx=(3, 6))
        ttk.Label(source, text="Port:").pack(side="left")
        app._playback_port = ttk.Spinbox(source, from_=1, to=65535, width=6)
        app._playback_port.pack(side="left", padx=(3, 6))
        app._show_playback_endpoint()
        ttk.Button(source, text="Load funscript…", command=app._load_playback_script).pack(side="left", padx=(2, 8))
        self.playback = tk.StringVar(master=parent)
        ttk.Label(source, textvariable=self.playback, width=1, anchor="w", foreground="#4b5563").pack(
            side="left", fill="x", expand=True
        )

        # Row 1: Compact clickable status badges (2x2 or 1x4 responsive grid)
        strip = ttk.Frame(body)
        strip.grid(row=1, column=0, sticky="ew", pady=(4, 0))
        for col in range(len(outputs)):
            strip.columnconfigure(col, weight=1, uniform="status_badges")
        self.badges: dict[str, StatusBadge] = {}
        self.outputs: dict[str, tk.StringVar] = {}
        for col, (name, open_settings) in enumerate(outputs):
            badge = StatusBadge(strip, name, command=open_settings, label_width=18)
            badge.grid(row=0, column=col, sticky="ew", padx=(0, 4) if col < len(outputs) - 1 else 0)
            self.badges[name] = badge
            self.outputs[name] = badge.status_var
        self.refresh(app.engine.diagnostics().state)

    def refresh(self, engine_state):
        app = self.app
        direct = app._direct_input
        if direct is None:
            source = MFP
            clock, script = mfp_session_status(app.listener.health(), app.timeline.metadata())
        else:
            source = direct.source
            clock, script = direct.session_status(time.monotonic())
        self._set(self.playback, f"{source} · {clock} · {script}")
        generated = direct is None and app.generated_motion.active
        for name, client in (("ReStim Primary", app.restim), ("ReStim Prostate", app.prostate_restim)):
            value = restim_session_status(client.health(), engine_state, app._input_ready, generated)
            self._set_badge(name, value)
        self._set_badge("Handy", handy_session_status(app.handy_control))
        self._set_badge("VacuGlide", vacu_session_status(app.vacuglide_control, app.vacuglide.state()))

    def _set_badge(self, name: str, value: str) -> None:
        badge = self.badges.get(name)
        if badge is not None:
            badge.set_status(value, _tone_from_text(value))

    @staticmethod
    def _set(variable, value):
        if variable.get() != value:
            variable.set(value)
