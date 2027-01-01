from __future__ import annotations

import tkinter as tk
import time
import queue
import math
import os
import socket
import threading
from collections import deque
from tkinter import filedialog, messagebox, ttk

from .engine import (
    ENVELOPE_MAX_TAU,
    PRIMARY_PULSE_AXES,
    PROSTATE_STROKE_AXES,
    PULSE_BLEND_SOURCES,
    PULSE_CHANNEL_DEFAULTS,
    PULSE_CHANNEL_SOURCES,
    PULSE_SYMPHONY_PRESETS,
    OutputSample,
    VectorEngine,
    normalize_pulse_source,
)
from .envelope import COMPENSATION_MODES
from .range_bar import RangeBar
from .parameter_curves import (default_curves, validate_parameter_curves,
                               validate_parameter_profile, validated_parameter_profiles)
from .parameter_curve_editor import ParameterCurveEditor
from .output_ranges import match_volume_response
from .pressure_control import PressureControl
from .pawprints_motion import PawprintsControl
from .motion_control import CombinedControl, MotionControl, PawprintsDrive
from .restim_sensors import RestimSensorsHub
from .movement_conductor import MovementConductor
from .buttplug_server import ButtplugWebSocketServer
from .custom_spatial import CurveEditor, make_preset, validate_curves, evaluate_curves, validate_profile, validated_profiles
from .howl_conversion import LiveConversion, positional as howl_positional
from .events import AXIS_AUTHORED, EventEngine, EventError, load_director_event_policy
from .motion import (MotionMode, MotionParameters, PROSTATE_CLASSIC,
                     prostate_mode_box, prostate_mode_from_setting)
from .network import LatestFrameDispatcher, MFPListener, ReStimWebSocketClient
from .connection_actions import ConnectionActions
from .endpoints import validate_output_endpoints
from dataclasses import fields as dataclass_fields
from .output_config import OutputConfig, freeze_curves
from .prostate_harmony import DEFAULT_HARMONY_LABEL, HARMONY_LABELS, resolve_harmony
from .pulse_speed import (DEFAULT_P0_MAX_HZ, P0_RANGE_MAX_HZ, P0_RANGE_MIN_HZ, RESTLESS_PRESETS,
                          clamp_p0_max, resolve_restless)
from .input_pipeline import InputPipeline, TempoController
from .output_composer import OutputComposer
from .gwendolyn_band import BandRefused, GwendolynBand
from .settings_codec import SettingsCodec, STATE_KEYS
from .navigation import build_navigation
from .spatial_visibility import SpatialVisibility
from .response_panel import build_volume_response
from .diagnostics_panel import DiagnosticsPanel
from .semantic_tempo import build_scrollable_semantics, add_tempo_controls
from .ui_helpers import DebouncedApplier, HelpWindow
from .ui_tabs import build_tabs
from .routing import AuthoredAxisRouter
from .orchestration import SessionOrchestrator, port_is_open, wait_for_port
from .settings import load_settings, save_settings, settings_path
from .controller import (A, B, X, Y, START, LEFT_SHOULDER, RIGHT_SHOULDER, DPAD_UP, DPAD_DOWN,
                         DPAD_LEFT, DPAD_RIGHT, XInputController, controller_snapshot)
from .variety import fit_range_for_travel, rolling_offset, rolling_value
from .l0_shaping import (AS_WRITTEN, BIAS_AUTO, BIAS_MODES, BIAS_OFF, KEY_BY_BIAS, KEY_BY_MODE as SHAPING_KEY_BY_MODE,
                         MODE_DESCRIPTIONS as SHAPING_DESCRIPTIONS, SHAPING_MODES,
                         STRENGTH_PRESETS as SHAPING_STRENGTH_PRESETS,
                         effective_bias_for_focus, normalize_bias_mode, normalize_mode as normalize_shaping_mode,
                         resolve_bias_name, resolve_mode_name as resolve_shaping_mode)
from .director import DirectorBridge, DirectorServer, new_remote_pin
from .vacuglide import VacuGlideOutput
from .handy import HandyOutput
from .handy_control import HandyControl
from .handy_live import LiveLookahead, LABEL as HANDY_LIVE_SOURCE, load_follow_source, save_follow_source
from .vacuglide_control import VacuGlideControl
from .vacuglide_panel import show_vacuglide_panel
from .motorbunny import BACKEND_AUTO, BACKENDS, BLE_FILTER_AUTO, BLE_FILTERS, MotorbunnyOutput
from .motorbunny_control import (
    MOTOR_AXES, MOTOR_CHANNEL_DEFAULTS, MOTOR_DRIVER_SOURCES, MotorbunnyControl,
)
from .generated_motion import GeneratedMotionSource, MotionPlan, PATTERNS
from .mfp_lookahead import AXIS_CHOICES as MFP_LOOKAHEAD_AXES, DEFAULT_AXIS as MFP_LOOKAHEAD_DEFAULT_AXIS, MfpLookahead
from .activity_rules import (
    ActivityRuleEngine,
    default_activity_rules,
    open_activity_rules_editor,
    rules_from_list,
    rules_to_list,
)
from .timeline import FunscriptTimeline
from .media_clock import find_matching_events_file
from .conductor_ui import EventPlanReviewDialog
from .event_planner import DENSITY_CHOICES as EVENT_PLAN_DENSITIES, EventPlan, plan_funscript_events
from .direct_player import DEOVR, DirectPlayerInput, HERESPHERE, MFP
from .passage import PassageController, PassagePlan
from .passage_ui import add_passage_controls
from .passage_sequence import SequencePlan
from .send_capture import SendCaptureLog, session_log_path
from .fourphase import (ELECTRODE_ORDERS, SPATIAL_MODELS, adaptive_crossover_width,
                        apply_group_delay, depth_spread, directed_signed,
                        directional_crossover_profile, map_electrode_order,
                        morph_electrode_order, moving_sequence_window, potential_roles, sequence_cycle_stage,
                        proportional_reversal_boost, reversal_emphasis_envelope,
                        stroke_phase_crossover, restim_crossfade, vertical_crossfade)
from .spatial_gain import SpatialGainController, apply_gain
from .focus import (TOP_FOCUS_LABELS, BOTTOM_FOCUS_LABELS, apply_top_focus,
                    apply_bottom_focus_window, top_focus_weights, bottom_focus_window,
                    BottomFocusTransition, FocusHistory)
from . import __version__


MAX_PULSE_DAMPING_SECONDS = {
    "frequency": 10.0,
    "pulse_frequency": 30.0,
    "pulse_rise": 10.0,
    "pulse_width": 30.0,
}

# OutputConfig fields read from the Tk setting of the same name; a write to any
# of them republishes the config.  The other fields are set in
# _publish_output_config.  Built from the dataclass so a new field cannot be
# left out of either place.
OUTPUT_CONFIG_SETTINGS = tuple(
    field.name for field in dataclass_fields(OutputConfig)
    if field.name not in {"custom_curves", "variety_started"})

# Output envelopes (engine.configure_envelopes): app setting prefix -> engine axis.
ENVELOPE_SETTING_AXES = (
    ("volume", "V0"), ("frequency", "C0"), ("pulse_frequency", "P0"),
    ("pulse_rise", "P3"), ("pulse_width", "P1"),
)
# Starting values from tools/envelope_eval.py (attack s, release s, jerk limit,
# 0 = off).  Every axis is disabled until the user enables it.
ENVELOPE_DEFAULTS = {
    "volume": (0.10, 0.50, 100.0),
    "frequency": (0.05, 0.25, 100.0),
    "pulse_frequency": (0.01, 0.02, 0.0),
    "pulse_rise": (0.10, 0.50, 100.0),
    "pulse_width": (0.01, 0.02, 0.0),
}
ENVELOPE_DEFAULT_ADVANCE = "ma+attack"


def envelope_status_text(enabled: bool, status: dict | None, *,
                         replaces_pulse_timing: bool = False,
                         howl_supplies_axis: bool = False) -> str:
    """One-line readout for an axis envelope (status from engine.envelope_status())."""
    if not enabled or status is None:
        return "Envelope off"
    if howl_supplies_axis:
        # The composer replaces P0/P1 with Howl pulse after the envelope stage.
        return "Envelope has no effect: Howl pulse supplies this axis"
    window = status["window_samples"]
    text = (f"Envelope on · advance {status['advance_seconds']:.2f} s · "
            + (f"jerk window {window} samples" if window > 1 else "jerk limit off"))
    if status["buffer_limited"]:
        text += " · buffer limited: raise look-ahead"
    if replaces_pulse_timing:
        text += " · replaces pulse smoothing and timing for this axis"
    return text


class CollapsibleSection(ttk.Frame):
    def __init__(self, parent, title: str, collapsed: bool = False):
        super().__init__(parent, padding=(2, 2))
        self.title = title
        self.collapsed = collapsed
        self.summary = tk.StringVar(value="")
        self.button = ttk.Button(self, width=3, command=self.toggle)
        self.button.grid(row=0, column=0, padx=(2, 5))
        ttk.Label(self, text=title, font=("TkDefaultFont", 10, "bold")) \
            .grid(row=0, column=1, sticky="w")
        ttk.Label(self, textvariable=self.summary, foreground="#555", width=1, anchor="w") \
            .grid(row=0, column=2, sticky="ew", padx=12)
        self.columnconfigure(2, weight=1)
        self.body = ttk.Frame(self, padding=(10, 6))
        self.body.grid(row=1, column=0, columnspan=3, sticky="nsew")
        ttk.Separator(self, orient="horizontal").grid(row=2, column=0, columnspan=3, sticky="ew")
        self._render()

    def toggle(self) -> None:
        self.collapsed = not self.collapsed
        self._render()

    def _render(self) -> None:
        self.button.configure(text="+" if self.collapsed else "-")
        if self.collapsed:
            self.body.grid_remove()
        else:
            self.body.grid()


class VectorApp:
    DIRECTOR_EVENT_CATALOG = {
        "mcb_tease": ("Tease", "Slow volume modulation with a moderate pulse rate", 12.0),
        "mcb_throb": ("Throb", "Pronounced low-rate volume modulation", 10.0),
        "mcb_calm": ("Calm", "Gentle modulation with a lower pulse rate", 15.0),
        "mcb_intensity_build": ("Intensity build", "Gradual temporary increase", 10.0),
        "mcb_release": ("Release", "Gradual temporary reduction", 8.0),
        "clutch_tranquil": ("Tranquil", "Slow, smooth volume modulation", 20.0),
        "clutch_pulse_wobble": ("Pulse wobble", "Temporary pulse-width movement", 10.0),
        "pulse_freq_shift": ("Pulse-frequency shift", "Temporary pulse-frequency offset", 5.0),
        "pulse_width_shift": ("Pulse-width shift", "Temporary pulse-width offset", 5.0),
        "volume_shift": ("Volume shift", "Small temporary volume offset", 5.0),
    }
    DIRECTOR_EVENT_MIN_SECONDS = 2.0
    DIRECTOR_EVENT_MAX_SECONDS = 60.0  # 2026-12-05: the user asked for events up to 60 s (was 30 s)
    EFFECT_HOLD_SECONDS = 10.0  # 2026-12-15: an effect asked for in a rest period waits this long for movement
    # 2026-12-06: about double the alpha77 strengths (the user could barely feel them); still below the
    # raw recipes. Base volume 80% + band 15% + Throb 0.20 can briefly touch 100%, where Vector caps it.
    DIRECTOR_EVENT_PARAM_OVERRIDES = {
        "mcb_tease": {"tease_amplitude": 0.15},
        "mcb_throb": {"throb_amplitude": 0.20},
        "mcb_calm": {"calm_amplitude": 0.12},
        "mcb_intensity_build": {"end_boost": 0.15},
        "mcb_release": {"volume_drop": -0.15},
        "clutch_tranquil": {"calm_amplitude": 0.15},
        "clutch_pulse_wobble": {"wobble_amplitude": 10},
        "pulse_width_shift": {"shift_start": 15, "shift_end": 15},
        "volume_shift": {"shift_start": 0.05, "shift_end": 0.05},
    }
    FOUR_PHASE_PRESET_FIELDS = (
        "howl_width", "howl_pan", "howl_boost", "howl_sigma", "howl_pulse", "howl_thump", "howl_freq_min", "howl_freq_max", "howl_balance_a", "howl_balance_b", "howl_scaling", "howl_position_strength", "match_spatial_intensity",
        "four_phase_return_depth", "four_phase_invert", "four_phase_volume_ceiling",
        "four_phase_volume_modulation", "four_phase_volume_headroom",
        "four_phase_volume_cycle", "four_phase_crossover_width",
        "four_phase_crossover_curve", "four_phase_crossover_sharpness",
        "four_phase_adaptive_crossover", "four_phase_slow_crossover_width",
        "four_phase_fast_crossover_width", "four_phase_directional_trajectory",
        "four_phase_reverse_width_scale", "four_phase_reverse_curve",
        "four_phase_reverse_sharpness", "four_phase_spatial_curve",
        "four_phase_spatial_blend", "four_phase_reversal_emphasis",
        "four_phase_reversal_window", "four_phase_reversal_strength",
        "four_phase_stroke_phase_texture", "four_phase_acceleration_width_scale",
        "four_phase_deceleration_width_scale", "motion_rising_volume_multiplier",
        "motion_falling_volume_multiplier", "four_phase_group_delay",
        "four_phase_group_delay_ms", "four_phase_group_delay_transition", "electrode_order",
        "four_phase_moving_sequence", "four_phase_moving_sequence_depth",
        "four_phase_moving_sequence_width",
        "four_phase_spatial_model", "four_phase_tip_retention",
        "four_phase_spread_softness", "four_phase_full_depth_capture",
    )
    TEXTURE_PROFILE_NAMES = ("Smoothest", "Smooth", "Normal", "Rough", "Roughest")
    VARIATION_PROFILE_NAMES = ("Still", "Subtle", "Normal", "Lively", "Wild")
    TOP_FOCUS_PROFILE_NAMES = TOP_FOCUS_LABELS
    BOTTOM_FOCUS_PROFILE_NAMES = BOTTOM_FOCUS_LABELS
    PRIMARY_SPATIAL_NAMES = {
        "top_moving_focus": "Top — Moving Focus",
        "top_depth_spread": "Top — Depth Spread",
        "top_split_stroke_cascade": "Top — Split-Stroke Cascade",
        "top_howl_positional": "Top — Howl Positional",
        "top_howl_dynamic": "Top — Howl Dynamic",
        "top_custom": "Top - Custom curves",
    }
    SECONDARY_SPATIAL_NAMES = {
        "bottom_focus": "Bottom Focus",
    }
    TEXTURE_PROFILE_FIELDS = (
        "frequency_min", "frequency_max", "frequency_ramp_level",
        "pulse_frequency_min", "pulse_frequency_max",
        "pulse_rise_min", "pulse_rise_max",
        "pulse_width_min", "pulse_width_max",
        "four_phase_crossover_width", "four_phase_crossover_curve",
        "four_phase_crossover_sharpness", "four_phase_adaptive_crossover",
        "four_phase_slow_crossover_width", "four_phase_fast_crossover_width",
        "four_phase_directional_trajectory", "four_phase_reverse_width_scale",
        "four_phase_reverse_curve", "four_phase_reverse_sharpness",
        # Boost near stroke reversal and Stroke-phase texture moved to Variation (2026-12-01).
        "motion_rising_volume_multiplier", "motion_falling_volume_multiplier",
        "four_phase_acceleration_width_scale", "four_phase_deceleration_width_scale",
        "four_phase_group_delay", "four_phase_group_delay_ms",
        "four_phase_group_delay_transition",
    )
    VARIATION_PROFILE_FIELDS = (
        "variety_enabled", "variety_frequency", "variety_pulse_frequency",
        "variety_pulse_rise", "variety_pulse_width", "variety_phase",
        "variety_electrode_morph",
        "variety_frequency_cycle", "variety_pulse_frequency_cycle",
        "variety_pulse_rise_cycle", "variety_pulse_width_cycle",
        "variety_phase_cycle", "variety_electrode_morph_cycle",
        "variety_electrode_morph_transition_seconds",
        "jitter_enabled", "jitter_amplitude", "jitter_cycle_seconds",
        "speed_linked_variation", "variation_full_speed_percent",
        "variation_fade_seconds", "four_phase_moving_sequence",
        "four_phase_moving_sequence_depth", "four_phase_moving_sequence_width",
        # 2026-12-01: these shape how still or wild the signal feels, so a Variation preset
        # keeps them. Damping and Envelope were added after Variation presets existed.
        "four_phase_reversal_emphasis", "four_phase_reversal_window",
        "four_phase_reversal_strength", "four_phase_stroke_phase_texture",
        "frequency_damping", "pulse_frequency_damping", "pulse_rise_damping", "pulse_width_damping",
        *(f"{name}_envelope_{suffix}" for name, _ in ENVELOPE_SETTING_AXES
          for suffix in ("enabled", "attack", "release", "jerk", "advance")),
    )
    TOP_FOCUS_PROFILE_FIELDS = (
        "electrode_order",
        "four_phase_crossover_width", "four_phase_slow_crossover_width",
        "four_phase_fast_crossover_width", "four_phase_spatial_curve",
        "four_phase_spatial_blend", "four_phase_directional_trajectory",
        "four_phase_moving_sequence", "four_phase_moving_sequence_depth",
        "four_phase_moving_sequence_width", "four_phase_spatial_model",
        "four_phase_tip_retention", "four_phase_spread_softness",
        "four_phase_full_depth_capture", "motion_rising_volume_multiplier",
        "motion_falling_volume_multiplier",
    )
    BOTTOM_FOCUS_PROFILE_FIELDS = (
        "prostate_narrow_ratio", "prostate_arc_depth", "prostate_threshold",
        "prostate_volume_multiplier", "prostate_rest_level", "prostate_phase_degrees",
    )
    SYMPHONY_MIX_PROFILE_NAMES = tuple(PULSE_SYMPHONY_PRESETS.keys())
    SYMPHONY_MIX_PROFILE_FIELDS = tuple(
        f"{axis}_{suffix}"
        for axis in PRIMARY_PULSE_AXES
        for suffix in (
            "primary_source", "primary_invert", "secondary_source", "secondary_invert",
            "mix_percent", "offset_ms",
        )
    )

    @staticmethod
    def _default_symphony_mix_profiles() -> dict[str, dict]:
        profiles: dict[str, dict] = {}
        for name, spec in PULSE_SYMPHONY_PRESETS.items():
            entry: dict[str, object] = {}
            for axis, (p_src, p_inv, s_src, s_inv, mix_pct, lag_ms) in spec.items():
                entry[f"{axis}_primary_source"] = p_src
                entry[f"{axis}_primary_invert"] = p_inv
                entry[f"{axis}_secondary_source"] = s_src
                entry[f"{axis}_secondary_invert"] = s_inv
                entry[f"{axis}_mix_percent"] = mix_pct
                entry[f"{axis}_offset_ms"] = lag_ms
            profiles[name] = entry
        return profiles

    SETTINGS_FIELDS = (
        "automatic_ready",
        "frequency_damping", "pulse_frequency_damping", "pulse_rise_damping", "pulse_width_damping",
        "pulse_smoothing_seconds",
        *(f"{axis}_{suffix}" for axis in PRIMARY_PULSE_AXES
          for suffix in ("offset_ms", "phase_degrees")),
        *(f"{name}_envelope_{suffix}" for name, _ in ENVELOPE_SETTING_AXES
          for suffix in ("enabled", "attack", "release", "jerk", "advance")),
        "volume_response_min", "volume_response_max", "frequency_min", "frequency_max",
        "send_frequency", "send_pulse_frequency", "send_pulse_rise", "send_pulse_width",
        "howl_width", "howl_pan", "howl_boost", "howl_sigma", "howl_pulse", "howl_thump", "howl_freq_min", "howl_freq_max", "howl_balance_a", "howl_balance_b", "howl_scaling", "howl_position_strength", "match_spatial_intensity",
        "mfp_host", "mfp_port", "restim_host", "restim_port", "prostate_host", "prostate_port",
        "prostate_harmony_style",
        "split_stroke_enabled", "split_stroke_point", "split_stroke_crossfade", "split_stroke_invert", "split_stroke_idle_floor",
        "timeline_media_host", "timeline_vlc_port", "timeline_vlc_password", "timeline_mpc_port",
        "direct_mpc_host", "direct_mpc_port", "direct_here_host", "direct_here_port",
        "direct_deovr_host", "direct_deovr_port",
        "timeline_script_libraries", "timeline_auto_load_script", "timeline_clock_source", "timeline_interpolation",
        "timeline_events_enabled", "timeline_auto_load_events", "mfp_lookahead_axis",
        "timeline_auto_plan_events", "timeline_auto_plan_density",
        "activity_rules_enabled", "activity_rules_min_hold", "activity_rules_allow_with_director",
        "activity_rules_stale_rotate_enabled", "activity_rules_stale_rotate_seconds",
        "simple_mode",
        "dark_mode",
        "timeline_script_smoothing_percent", "l0_shaping_mode", "l0_shaping_strength_percent",
        "l0_bias_mode", "l0_bias_strength_percent", "l0_sync_trim_ms",
        "four_phase_host", "four_phase_port",
        "auto_start_mfp", "auto_start_restim", "auto_start_prostate",
        "director_enabled", "director_host", "director_port", "director_events_enabled",
        "event_volume_headroom_auto", "pulse_speed_curve", "restim_p0_max_hz",
        "pulse_duty_cycle", "restim_c0_min_hz", "restim_c0_max_hz",
        "restim_p1_min_cycles", "restim_p1_max_cycles", "restim_burst_gap", "pulse_restless",
        "director_lan_remote", "director_remote_pin", "director_remote_lock_session",
        "top_focus_nominal_ceiling", "top_focus_strength", "bottom_focus_strength",
        "top_spatial_gain_step_percent", "bottom_spatial_gain_step_percent",
        "top_spatial_gain_min_percent", "top_spatial_gain_max_percent",
        "bottom_spatial_gain_min_percent", "bottom_spatial_gain_max_percent",
        "spatial_gain_ramp_percent_per_second",
        "director_top_focus", "director_bottom_focus",
        "mfp_launch_target", "restim_launch_target", "prostate_launch_target",
        "rate", "lookahead", "volume", "dynamic_volume", "volume_rest_level", "volume_ratio",
        "volume_idle_seconds", "stroke_reversal_window", "volume_fall_seconds",
        "volume_ramp_up", "frequency_ramp_level", "frequency_ratio", "send_frequency",
        "pulse_frequency_ratio", "pulse_frequency_min", "pulse_frequency_max", "send_pulse_frequency",
        "pulse_rise_ratio", "pulse_rise_min", "pulse_rise_max", "send_pulse_rise",
        "pulse_width_ratio", "pulse_width_min", "pulse_width_max", "send_pulse_width",
        "prostate_narrow_ratio", "prostate_arc_depth", "prostate_threshold",
        "prostate_volume_multiplier", "prostate_rest_level", "prostate_phase_degrees",
        "four_phase_return_depth",
        "four_phase_invert", "four_phase_volume_ceiling", "four_phase_volume_modulation",
        "four_phase_volume_headroom", "four_phase_volume_cycle",
        "four_phase_crossover_width", "four_phase_crossover_curve",
        "four_phase_crossover_sharpness", "four_phase_adaptive_crossover",
        "four_phase_slow_crossover_width", "four_phase_fast_crossover_width",
        "four_phase_directional_trajectory", "four_phase_reverse_width_scale",
        "four_phase_reverse_curve", "four_phase_reverse_sharpness",
        "four_phase_spatial_curve", "four_phase_spatial_blend",
        "four_phase_reversal_emphasis", "four_phase_reversal_window",
        "four_phase_reversal_strength",
        "four_phase_stroke_phase_texture", "four_phase_acceleration_width_scale",
        "four_phase_deceleration_width_scale", "motion_rising_volume_multiplier",
        "motion_falling_volume_multiplier", "four_phase_group_delay",
        "four_phase_group_delay_ms", "four_phase_group_delay_transition",
        "four_phase_moving_sequence", "four_phase_moving_sequence_depth",
        "four_phase_moving_sequence_width",
        "four_phase_spatial_model", "four_phase_tip_retention",
        "four_phase_spread_softness", "four_phase_full_depth_capture",
        "preset_a_name", "preset_b_name", "preset_transition_seconds",
        "electrode_order", "variety_electrode_morph", "variety_electrode_morph_cycle",
        "variety_electrode_morph_transition_seconds",
        "jitter_enabled", "jitter_amplitude", "jitter_cycle_seconds",
        "speed_linked_variation", "variation_full_speed_percent", "variation_fade_seconds",
        "prostate_phase_step", "controller_enabled", "controller_fine_step", "minimum_radius",
        "speed_threshold", "direction_probability", "mode", "prostate_mode", "prostate_reverse",
        "three_phase_invert", "prostate_stroke_axis", "prostate_axis_fallback_to_l0", "direct_controller_enabled", "preserve_stroke_range",
        "timing_variation_enabled", "timing_variation_style", "timing_variation_amount",
        "timing_variation_group_multiplier",
        "variety_enabled", "variety_frequency_cycle", "variety_pulse_frequency_cycle",
        "variety_pulse_rise_cycle", "variety_pulse_width_cycle", "variety_phase_cycle",
        "variety_frequency", "variety_pulse_frequency",
        "variety_pulse_rise", "variety_pulse_width", "variety_phase",
        "modifier_enabled", "modifier_stroke_range",
        "modifier_position_bias", "modifier_smoothing", "modifier_transition_seconds",
        "modifier_tempo_scale", "modifier_tempo_duration_seconds",
    )

    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        root.title(f"Vector 1A {__version__}")
        root.geometry("1220x840")
        root.minsize(980, 720)
        self.simple_mode = tk.BooleanVar(value=False)
        self.dark_mode = tk.BooleanVar(value=False)
        self.advanced_mode = tk.BooleanVar(value=False)
        self.validation_status = tk.StringVar(value="")
        self._help_window = None
        self.applier = DebouncedApplier(self.root, self.apply_config, self._save_settings)

        self.mfp_status = tk.StringVar(value="Disconnected")
        self.restim_status = tk.StringVar(value="Disconnected")
        self.prostate_status = tk.StringVar(value="Disconnected")
        self.mfp_host = tk.StringVar(value="127.0.0.1")
        self.mfp_port = tk.IntVar(value=12345)
        self.buttplug_port = tk.IntVar(value=12345)
        self.buttplug_status = tk.StringVar(value="Stopped (ready for FapTap / Intiface / OSR WS)")
        self.restim_host = tk.StringVar(value="127.0.0.1")
        self.restim_port = tk.IntVar(value=12346)
        self.prostate_host = tk.StringVar(value="127.0.0.1")
        self.prostate_port = tk.IntVar(value=12350)
        self.four_phase_host = tk.StringVar(value="127.0.0.1")
        self.four_phase_port = tk.IntVar(value=12351)
        self.automatic_ready = tk.BooleanVar(value=True)
        self._automatic_ready_stop = threading.Event()
        self.auto_start_mfp = tk.BooleanVar(value=False)
        self.auto_start_restim = tk.BooleanVar(value=False)
        self.auto_start_prostate = tk.BooleanVar(value=False)
        self.mfp_launch_target = tk.StringVar(value="")
        self.restim_launch_target = tk.StringVar(value="")
        self.prostate_launch_target = tk.StringVar(value="")
        self.startup_status = tk.StringVar(value="Manual startup")
        self.director_enabled = tk.BooleanVar(value=False)
        self.director_host = tk.StringVar(value="127.0.0.1")
        self.director_port = tk.IntVar(value=11436)
        self.director_status = tk.StringVar(value="DIRECTOR: OFF")
        self.director_events_enabled = tk.BooleanVar(value=False)
        self.event_volume_headroom_auto = tk.BooleanVar(value=False)
        self.pulse_speed_curve = tk.BooleanVar(value=False)
        self.restim_p0_max_hz = tk.DoubleVar(value=DEFAULT_P0_MAX_HZ)
        self.pulse_duty_cycle = tk.BooleanVar(value=False)
        self.restim_c0_min_hz = tk.DoubleVar(value=500.0)
        self.restim_c0_max_hz = tk.DoubleVar(value=1000.0)
        self.restim_p1_min_cycles = tk.DoubleVar(value=4.0)
        self.restim_p1_max_cycles = tk.DoubleVar(value=10.0)
        self.restim_burst_gap = tk.BooleanVar(value=True)
        self.pulse_restless = tk.DoubleVar(value=0.0)
        # Tablet remote (alpha100): off by default; the PIN is made the first time it is needed.
        self.director_lan_remote = tk.BooleanVar(value=False)
        self.director_remote_pin = tk.StringVar(value="")
        self.director_remote_lock_session = tk.BooleanVar(value=True)
        self.director_remote_status = tk.StringVar(value="Tablet remote off")
        self._director_window = None
        self.session_ready_status = tk.StringVar(value="SESSION: MANUAL")
        self._startup_in_progress = False
        self.authored_axes_status = tk.StringVar(value="No authored axes detected")
        self.authored_routing_mode = tk.StringVar(value="Manual selected axes")
        self.rate = tk.IntVar(value=50)
        self.lookahead = tk.DoubleVar(value=2.0)
        self.volume = tk.DoubleVar(value=0.70)
        self.volume_response_min = tk.DoubleVar(value=0.0)
        self.volume_response_max = tk.DoubleVar(value=1.0)
        self.frequency_min = tk.DoubleVar(value=0.0)
        self.frequency_max = tk.DoubleVar(value=1.0)
        self.frequency_damping = tk.DoubleVar(value=0.0)
        self.pulse_frequency_damping = tk.DoubleVar(value=0.0)
        self.pulse_rise_damping = tk.DoubleVar(value=0.0)
        self.pulse_width_damping = tk.DoubleVar(value=0.0)
        self.pulse_smoothing_seconds = tk.DoubleVar(value=5.0)
        for axis in PRIMARY_PULSE_AXES:
            setattr(self, f"{axis}_offset_ms", tk.DoubleVar(value=0.0))
            setattr(self, f"{axis}_phase_degrees", tk.DoubleVar(value=0.0))
        for name, _ in ENVELOPE_SETTING_AXES:
            attack, release, jerk = ENVELOPE_DEFAULTS[name]
            setattr(self, f"{name}_envelope_enabled", tk.BooleanVar(value=False))
            setattr(self, f"{name}_envelope_attack", tk.DoubleVar(value=attack))
            setattr(self, f"{name}_envelope_release", tk.DoubleVar(value=release))
            setattr(self, f"{name}_envelope_jerk", tk.DoubleVar(value=jerk))
            setattr(self, f"{name}_envelope_advance",
                    tk.StringVar(value=ENVELOPE_DEFAULT_ADVANCE))
        self._envelope_status_vars: dict[str, tk.StringVar] = {}
        self.dynamic_volume = tk.BooleanVar(value=True)
        self.volume_rest_level = tk.DoubleVar(value=0.40)
        self.volume_idle_seconds = tk.DoubleVar(value=0.25)
        self.stroke_reversal_window = tk.DoubleVar(value=0.0)   # 0 = off
        self.volume_fall_seconds = tk.DoubleVar(value=0.0)      # 0 = instant step
        self.volume_ratio = tk.DoubleVar(value=20.0)
        self.volume_ramp_up = tk.DoubleVar(value=1.0)
        self.frequency_ramp_level = tk.DoubleVar(value=1.0)
        self.frequency_ratio = tk.DoubleVar(value=2.0)
        self.frequency_blend_source = tk.StringVar(value="Default")
        self.send_frequency = tk.BooleanVar(value=True)
        self.pulse_frequency_ratio = tk.DoubleVar(value=3.0)
        self.pulse_frequency_blend_source = tk.StringVar(value="Default")
        self.pulse_frequency_min = tk.DoubleVar(value=0.40)
        self.pulse_frequency_max = tk.DoubleVar(value=0.95)
        self.send_pulse_frequency = tk.BooleanVar(value=True)
        self.pulse_rise_ratio = tk.DoubleVar(value=2.0)
        self.pulse_rise_blend_source = tk.StringVar(value="Default")
        self.pulse_rise_min = tk.DoubleVar(value=0.0)
        self.pulse_rise_max = tk.DoubleVar(value=0.80)
        self.send_pulse_rise = tk.BooleanVar(value=True)
        self.pulse_width_ratio = tk.DoubleVar(value=3.0)
        self.pulse_width_blend_source = tk.StringVar(value="Default")
        self.pulse_width_min = tk.DoubleVar(value=0.10)
        self.pulse_width_max = tk.DoubleVar(value=0.45)
        self.send_pulse_width = tk.BooleanVar(value=True)
        self.pulse_symphony_preset = tk.StringVar(value="Balanced Classic")
        for axis in PRIMARY_PULSE_AXES:
            def_p_src, def_p_inv, def_s_src, def_s_inv, def_mix = PULSE_CHANNEL_DEFAULTS[axis]
            setattr(self, f"{axis}_primary_source", tk.StringVar(value=def_p_src))
            setattr(self, f"{axis}_primary_invert", tk.BooleanVar(value=def_p_inv))
            setattr(self, f"{axis}_secondary_source", tk.StringVar(value=def_s_src))
            setattr(self, f"{axis}_secondary_invert", tk.BooleanVar(value=def_s_inv))
            setattr(self, f"{axis}_mix_percent", tk.DoubleVar(value=def_mix))
        self.mb_backend = tk.StringVar(value=BACKEND_AUTO)
        self.mb_intiface_url = tk.StringVar(value="ws://127.0.0.1:12345")
        self.mb_ble_filter = tk.StringVar(value=BLE_FILTER_AUTO)
        self.mb_preferred_device = tk.StringVar(value="")
        self.mb_source_mode = tk.StringVar(value="vector")
        self.mb_twirl_direction = tk.StringVar(value="cw")
        self.mb_manual_speed = tk.DoubleVar(value=0.0)
        self.mb_manual_twirl = tk.DoubleVar(value=0.0)
        for axis in MOTOR_AXES:
            p_src, p_inv, s_src, s_inv, mix, lag, damp = MOTOR_CHANNEL_DEFAULTS[axis]
            setattr(self, f"mb_{axis}_enabled", tk.BooleanVar(value=True))
            setattr(self, f"mb_{axis}_min", tk.DoubleVar(value=0.0))
            setattr(self, f"mb_{axis}_max", tk.DoubleVar(value=1.0))
            setattr(self, f"mb_{axis}_primary_source", tk.StringVar(value=p_src))
            setattr(self, f"mb_{axis}_primary_invert", tk.BooleanVar(value=p_inv))
            setattr(self, f"mb_{axis}_secondary_source", tk.StringVar(value=s_src))
            setattr(self, f"mb_{axis}_secondary_invert", tk.BooleanVar(value=s_inv))
            setattr(self, f"mb_{axis}_mix_percent", tk.DoubleVar(value=mix))
            setattr(self, f"mb_{axis}_offset_ms", tk.DoubleVar(value=lag))
            setattr(self, f"mb_{axis}_damping", tk.DoubleVar(value=damp))
        self.prostate_narrow_ratio = tk.DoubleVar(value=1.0)
        self.prostate_arc_depth = tk.DoubleVar(value=0.25)
        self.prostate_threshold = tk.DoubleVar(value=0.25)
        self.prostate_volume_multiplier = tk.DoubleVar(value=1.5)
        self.prostate_rest_level = tk.DoubleVar(value=0.7)
        self.prostate_phase_degrees = tk.DoubleVar(value=0.0)
        self.prostate_phase_step = tk.DoubleVar(value=15.0)
        self.prostate_mode = tk.StringVar(value=PROSTATE_CLASSIC)
        self.prostate_mode_status = tk.StringVar(value="")
        self.prostate_reverse = tk.BooleanVar(value=False)
        self.three_phase_invert = tk.BooleanVar(value=False)
        self.prostate_stroke_axis = tk.StringVar(value="L0")
        self.prostate_axis_fallback_to_l0 = tk.BooleanVar(value=True)
        self.prostate_axis_status = tk.StringVar(value="Shared L0")
        self.prostate_harmony_style = tk.StringVar(value=DEFAULT_HARMONY_LABEL)
        self.split_stroke_enabled = tk.BooleanVar(value=False)
        self.split_stroke_point = tk.DoubleVar(value=0.50)
        self.split_stroke_crossfade = tk.DoubleVar(value=0.16)
        self.split_stroke_invert = tk.BooleanVar(value=False)
        self.split_stroke_idle_floor = tk.DoubleVar(value=1.00)
        self.four_phase_return_depth = tk.DoubleVar(value=0.30)
        self.four_phase_invert = tk.BooleanVar(value=False)
        self.four_phase_volume_ceiling = tk.DoubleVar(value=0.85)
        self.four_phase_volume_modulation = tk.BooleanVar(value=False)
        self.four_phase_volume_headroom = tk.DoubleVar(value=0.15)
        self.four_phase_volume_cycle = tk.DoubleVar(value=4.0)
        self.four_phase_crossover_width = tk.DoubleVar(value=1.0)
        self.four_phase_crossover_curve = tk.StringVar(value="Cosine")
        self.four_phase_crossover_sharpness = tk.DoubleVar(value=1.0)
        self.four_phase_adaptive_crossover = tk.BooleanVar(value=False)
        self.four_phase_slow_crossover_width = tk.DoubleVar(value=.90)
        self.four_phase_fast_crossover_width = tk.DoubleVar(value=.35)
        self.four_phase_effective_crossover_width = tk.StringVar(value="1.000")
        self.four_phase_directional_trajectory = tk.BooleanVar(value=False)
        self.four_phase_reverse_width_scale = tk.DoubleVar(value=.75)
        self.four_phase_reverse_curve = tk.StringVar(value="Ease Out")
        self.four_phase_reverse_sharpness = tk.DoubleVar(value=.6)
        self.four_phase_spatial_curve = tk.StringVar(value="Linear")
        self.four_phase_spatial_blend = tk.DoubleVar(value=.5)
        self.four_phase_spatial_live = tk.StringVar(value="live 0.500")
        self.four_phase_reversal_emphasis = tk.BooleanVar(value=False)
        self.four_phase_reversal_window = tk.DoubleVar(value=.35)
        self.four_phase_reversal_strength = tk.DoubleVar(value=.20)
        self.four_phase_reversal_live = tk.StringVar(value="live 0.000")
        self.four_phase_stroke_phase_texture = tk.BooleanVar(value=False)
        self.four_phase_acceleration_width_scale = tk.DoubleVar(value=.70)
        self.four_phase_deceleration_width_scale = tk.DoubleVar(value=1.20)
        self.motion_rising_volume_multiplier = tk.DoubleVar(value=1.0)
        self.motion_falling_volume_multiplier = tk.DoubleVar(value=1.0)
        self.four_phase_stroke_phase_live = tk.StringVar(value="off")
        self.four_phase_group_delay = tk.BooleanVar(value=False)
        self.four_phase_group_delay_ms = tk.DoubleVar(value=0.0)
        self.four_phase_group_delay_transition = tk.DoubleVar(value=1.0)
        self.four_phase_group_delay_live = tk.StringVar(value="live 0 ms")
        self.four_phase_moving_sequence = tk.BooleanVar(value=False)
        self.four_phase_moving_sequence_depth = tk.DoubleVar(value=.50)
        self.four_phase_moving_sequence_width = tk.DoubleVar(value=1.0)
        self.four_phase_moving_sequence_live = tk.StringVar(value="off")
        self.send_frequency = tk.BooleanVar(value=True)
        self.send_pulse_frequency = tk.BooleanVar(value=True)
        self.send_pulse_rise = tk.BooleanVar(value=True)
        self.send_pulse_width = tk.BooleanVar(value=True)
        self.howl_width = tk.DoubleVar(value=.35)
        self.howl_pan = tk.DoubleVar(value=.8)
        self.howl_boost = tk.DoubleVar(value=.8)
        self.howl_sigma = tk.DoubleVar(value=.2)
        self.howl_pulse = tk.BooleanVar(value=False)
        self.howl_thump = tk.DoubleVar(value=.5)
        self.howl_freq_min = tk.DoubleVar(value=1)
        self.howl_freq_max = tk.DoubleVar(value=100)
        self.howl_balance_a = tk.DoubleVar(value=.5)
        self.howl_balance_b = tk.DoubleVar(value=.5)
        self.howl_scaling = tk.DoubleVar(value=1)
        self.howl_position_strength = tk.DoubleVar(value=1)
        self.match_spatial_intensity = tk.BooleanVar(value=False)
        self.four_phase_spatial_model = tk.StringVar(value="Moving focus")
        self.four_phase_tip_retention = tk.DoubleVar(value=.80)
        self.four_phase_spread_softness = tk.DoubleVar(value=.20)
        self.four_phase_full_depth_capture = tk.DoubleVar(value=.05)
        self.four_phase_model_live = tk.StringVar(value="Moving focus")
        self.preset_a_name = tk.StringVar(value="A")
        self.preset_b_name = tk.StringVar(value="B")
        self.preset_transition_seconds = tk.DoubleVar(value=2.5)
        self.preset_status = tk.StringVar(value="No preset active")
        self._preset_slots: dict[str, dict] = {}
        self._preset_active: str | None = None
        self._preset_transition = None
        self._preset_window = None
        self.director_texture = tk.StringVar(value="Unassigned")
        self.director_primary_spatial = tk.StringVar(value="top_moving_focus")
        self.director_secondary_spatial = tk.StringVar(value="bottom_focus")
        self.director_variation = tk.StringVar(value="Unassigned")
        self.director_top_focus = tk.StringVar(value="Top Full")
        self.director_bottom_focus = tk.StringVar(value="Bottom Full")
        self.director_symphony_mix = tk.StringVar(value="Balanced Classic")
        self.top_focus_nominal_ceiling = tk.DoubleVar(value=0.65)
        self.top_focus_strength = tk.DoubleVar(value=1.0)
        self.bottom_focus_strength = tk.DoubleVar(value=1.0)
        self.top_spatial_gain_step_percent = tk.DoubleVar(value=10.0)
        self.bottom_spatial_gain_step_percent = tk.DoubleVar(value=10.0)
        self.top_spatial_gain_min_percent = tk.DoubleVar(value=50.0)
        self.top_spatial_gain_max_percent = tk.DoubleVar(value=150.0)
        self.bottom_spatial_gain_min_percent = tk.DoubleVar(value=50.0)
        self.bottom_spatial_gain_max_percent = tk.DoubleVar(value=150.0)
        self.spatial_gain_ramp_percent_per_second = tk.DoubleVar(value=20.0)
        # Gwendolyn level band (alpha95): ticked at every launch (user's choice, 2026-12-01; not a saved setting).
        self.gwendolyn_level_band = tk.BooleanVar(value=True)
        self.gwendolyn_band_status = tk.StringVar(value="Off")
        self.top_spatial_gain_display = tk.StringVar(value="100%")
        self.bottom_spatial_gain_display = tk.StringVar(value="100%")
        self._director_texture_profiles: dict[str, dict] = {}
        self._director_variation_profiles: dict[str, dict] = {}
        self._director_top_focus_profiles: dict[str, dict] = {}
        self._director_bottom_focus_profiles: dict[str, dict] = {}
        self._director_symphony_mix_profiles: dict[str, dict] = self._default_symphony_mix_profiles()
        self._director_texture_status_vars: dict[str, tk.StringVar] = {}
        self._director_variation_status_vars: dict[str, tk.StringVar] = {}
        self._director_top_focus_status_vars: dict[str, tk.StringVar] = {}
        self._director_bottom_focus_status_vars: dict[str, tk.StringVar] = {}
        self._director_symphony_mix_status_vars: dict[str, tk.StringVar] = {}
        self._director_apply_buttons: dict[tuple[str, str], tk.Button] = {}
        self.director_semantic_status = tk.StringVar(value="")
        self._director_semantic_window = None
        self.electrode_order = tk.StringVar(value="ABCD")
        self.variety_electrode_morph = tk.BooleanVar(value=False)
        self.variety_electrode_morph_cycle = tk.DoubleVar(value=6.0)
        self.variety_electrode_morph_transition_seconds = tk.DoubleVar(value=3.0)
        self.jitter_enabled = tk.BooleanVar(value=False)
        self.jitter_amplitude = tk.DoubleVar(value=0.02)
        self.jitter_cycle_seconds = tk.DoubleVar(value=1.0)
        self.speed_linked_variation = tk.BooleanVar(value=False)
        self.variation_full_speed_percent = tk.DoubleVar(value=35.0)
        self.variation_fade_seconds = tk.DoubleVar(value=.75)
        self.variation_depth_live = tk.StringVar(value="Effect depth 0%")
        self.modifier_enabled = tk.BooleanVar(value=False)
        self.modifier_stroke_range = tk.DoubleVar(value=1.0)
        self.modifier_position_bias = tk.DoubleVar(value=0.0)
        self.modifier_smoothing = tk.DoubleVar(value=0.0)
        self.modifier_transition_seconds = tk.DoubleVar(value=0.2)
        self.modifier_tempo_scale = tk.DoubleVar(value=2.0)
        self.modifier_tempo_duration_seconds = tk.DoubleVar(value=30.0)
        self.modifier_status = tk.StringVar(value="Authored L0 unchanged")
        self.modifier_tempo_status = tk.StringVar(value="Tempo authored ×1.0")
        self._modifier_window = None
        self.controller_enabled = tk.BooleanVar(value=True)
        self.controller_target = tk.IntVar(value=0)
        self.controller_fine_step = tk.DoubleVar(value=0.05)
        self.controller_status = tk.StringVar(value="Disabled")
        self.direct_controller_enabled = tk.BooleanVar(value=True)
        self.variety_enabled = tk.BooleanVar(value=False)
        self.variety_frequency_cycle = tk.DoubleVar(value=4.0)
        self.variety_pulse_frequency_cycle = tk.DoubleVar(value=3.0)
        self.variety_pulse_rise_cycle = tk.DoubleVar(value=2.0)
        self.variety_pulse_width_cycle = tk.DoubleVar(value=1.0)
        self.variety_phase_cycle = tk.DoubleVar(value=5.0)
        self.variety_frequency = tk.BooleanVar(value=True)
        self.variety_pulse_frequency = tk.BooleanVar(value=False)
        self.variety_pulse_rise = tk.BooleanVar(value=False)
        self.variety_pulse_width = tk.BooleanVar(value=False)
        self.variety_phase = tk.BooleanVar(value=False)
        self.variety_status = tk.StringVar(value="Off")
        self._variety_started = time.monotonic()
        self._variety_baseline = {}
        self._controller_events: queue.SimpleQueue[tuple[str, object]] = queue.SimpleQueue()
        self.minimum_radius = tk.DoubleVar(value=0.10)
        self.preserve_stroke_range = tk.BooleanVar(value=False)
        self.magik_keyframe_arcs = tk.BooleanVar(value=False)
        self.timing_variation_enabled=tk.BooleanVar(value=False)
        self.timing_variation_style=tk.StringVar(value='Stroke groups')
        self.timing_variation_amount=tk.DoubleVar(value=.65)
        self.timing_variation_group_multiplier=tk.IntVar(value=1)
        self.speed_threshold = tk.DoubleVar(value=50.0)
        self.direction_probability = tk.DoubleVar(value=0.10)
        self.mode = tk.StringVar(value=MotionMode.TOP_LEFT_BOTTOM_RIGHT.value)
        self.diag_vars = {name: tk.StringVar(value="--") for name in (
            "raw_l0", "output_l0", "speed", "alpha", "beta", "buffer",
            "lookahead", "actual_delay", "input_count", "output_count", "state",
            "active_mode",
            "output_mode",
            "output_volume",
            "frequency",
            "pulse_frequency",
            "pulse_rise_time",
            "pulse_width",
            "alpha_prostate", "beta_prostate", "volume_prostate",
            "variation_depth",
        )}

        self._status_updates = queue.SimpleQueue()
        self._connection_events: deque[str] = deque(maxlen=200)
        self._last_connection_event: dict[str, str] = {}
        self._last_health_log_at = 0.0
        self._source_was_stale = False
        self._last_health_output_count = 0

        self.axis_router = AuthoredAxisRouter()
        self.event_engine = EventEngine()
        try:
            catalog, overrides, min_s, max_s = load_director_event_policy()
            if catalog:
                self.DIRECTOR_EVENT_CATALOG = catalog
                self.DIRECTOR_EVENT_PARAM_OVERRIDES = overrides
                self.DIRECTOR_EVENT_MIN_SECONDS = min_s
                self.DIRECTOR_EVENT_MAX_SECONDS = max_s
        except EventError as exc:
            self._record_connection_event("DIRECTOR", f"Event allowlist YAML fallback: {exc}")
        self._director_event_history: deque[dict] = deque(maxlen=12)
        self._held_effects: list[dict] = []
        self._send_capture_log: SendCaptureLog | None = None
        self.send_capture_enabled = tk.BooleanVar(value=False)
        self.send_capture_status = tk.StringVar(value="Capture off")
        self.vacuglide = VacuGlideOutput()
        self.handy = HandyOutput()
        self.handy_control = HandyControl(self.handy, self._handy_transport)
        self._handy_l0_seen = -1e9
        # Handy Follow source: the video clock (MPC / direct player) or MFP's
        # live L0 played with the same look-ahead delay Restim uses.
        self.handy_live = LiveLookahead()
        self.handy_follow_source = tk.StringVar(value=load_follow_source())
        self.handy_follow_source.trace_add("write", lambda *_: save_follow_source(self.handy_follow_source.get()))
        self.director_bridge = DirectorBridge()
        self.director_server = DirectorServer(self.director_bridge)
        self.orchestrator = SessionOrchestrator(self._set_startup_status)
        self.restim = ReStimWebSocketClient(self._set_restim_status)
        self.prostate_restim = ReStimWebSocketClient(self._set_prostate_status)
        self._connection_actions = {
            "primary": ConnectionActions(self.restim, self._set_restim_status, "primary"),
            "secondary": ConnectionActions(self.prostate_restim, self._set_prostate_status, "secondary"),
        }
        self.restim_sender = LatestFrameDispatcher("Primary", self._set_restim_status)
        self.prostate_sender = LatestFrameDispatcher("Prostate", self._set_prostate_status)
        self.pressure_control = PressureControl()
        self.pawprints = PawprintsControl()  # 2026-12-04: movement feed for Gwendolyn
        # 2026-12-04: Pawprints movement curves; outputs get Civet x Pawprints (factors multiply).
        self.motion_control = MotionControl(PawprintsDrive(self.pawprints))
        self.pawprints.open_curves = lambda: self.motion_control.show(self.root, self.stop)
        self.restim_sensors = RestimSensorsHub()
        self.restim_sensors.connect_all()
        self.movement_conductor = MovementConductor(self.motion_control, self.pressure_control, self.restim_sensors)
        self.motion_control.conductor = self.movement_conductor
        self.restim_sensors.imu_control.conductor = self.movement_conductor
        self.buttplug_server = ButtplugWebSocketServer(
            on_l0=lambda pos, dur: self._receive_l0(pos, interval_ms=dur),
            on_status=lambda msg: self._status_updates.put((self.buttplug_status, msg)),
        )
        self.output_control = CombinedControl(
            self.pressure_control,
            self.motion_control,
            self.restim_sensors.imu_control,
            self.restim_sensors.as5311_control,
        )
        self._pressure_fault_seen = False
        self.restim.pressure_control = self.output_control
        self.prostate_restim.pressure_control = self.output_control
        self.handy_control.stroke_control = self.output_control
        self.pressure_control.handy_control = self.handy_control  # stroke range mirror in the Civet window
        self._input_lock = threading.RLock()
        self._direct_input = None
        self._input_ready = True
        self._input_epoch = float("-inf")
        self._direct_revision = None
        self.playback_input = tk.StringVar(value=MFP)
        self.direct_mpc_host = tk.StringVar(value="127.0.0.1")
        self.direct_mpc_port = tk.StringVar(value="13579")
        self.direct_here_host = tk.StringVar(value="127.0.0.1")
        self.direct_here_port = tk.StringVar(value="23554")
        self.direct_deovr_host = tk.StringVar(value="127.0.0.1")
        self.direct_deovr_port = tk.StringVar(value="23554")
        self.engine = VectorEngine(self._send_sample)
        self.engine.input_tick = self._tick_direct_input
        self.generated_motion = GeneratedMotionSource(self._receive_generated_l0)
        self.timeline = FunscriptTimeline()
        # v107: MultiFunPlayer lookahead axis (A1 linked to L0 with a negative offset).
        self.mfp_lookahead = MfpLookahead()
        self.mfp_lookahead_axis = tk.StringVar(value=MFP_LOOKAHEAD_DEFAULT_AXIS)
        self.mfp_lookahead_status = tk.StringVar(value="")
        self.activity_rules_engine = ActivityRuleEngine()
        self.activity_rules_enabled = tk.BooleanVar(value=False)
        self.activity_rules_min_hold = tk.DoubleVar(value=12.0)
        self.activity_rules_allow_with_director = tk.BooleanVar(value=True)
        self.activity_rules_stale_rotate_enabled = tk.BooleanVar(value=False)
        self.activity_rules_stale_rotate_seconds = tk.DoubleVar(value=120.0)
        self.activity_rules_status = tk.StringVar(value="Auto-switch off")
        self.activity_rules_metrics = tk.StringVar(value="Waiting for motion…")
        self._applying_activity_rule = False
        self.vacuglide_control = VacuGlideControl(self.vacuglide, self._vacuglide_transport)
        self.vacuglide_control.pressure_control = self.output_control  # Civet x Pawprints VacuGlide speed
        self.vacuglide_control.load_follow_settings()  # Funscript averaging and full speed (2026-12-04)
        self.motorbunny = MotorbunnyOutput()
        self.motorbunny_control = MotorbunnyControl(
            self.motorbunny, self.pressure_control, forecast_provider=self._motorbunny_forecast,
        )
        self.pressure_control.motorbunny_control = self.motorbunny_control
        self.passage = PassageController(transport=self.timeline.passage_transport)
        self.tempo = TempoController(self.timeline)
        self.input_pipeline = InputPipeline(self.engine, self.timeline, self.generated_motion, self.tempo)
        self._timeline_window = None
        self.timeline_file_display = tk.StringVar(value="No funscript loaded")
        self.timeline_status_display = tk.StringVar(value="Timeline idle")
        self.timeline_clock_source = tk.StringVar(value=FunscriptTimeline.CLOCK_AUTO)
        self.timeline_interpolation = tk.StringVar(value="Linear")
        # Incoming L0 shaping (alpha100): "As written" and 0% are strict passthroughs.
        self.timeline_script_smoothing_percent = tk.IntVar(value=0)
        self.l0_shaping_mode = tk.StringVar(value=AS_WRITTEN)
        self.l0_shaping_strength_percent = tk.IntVar(value=50)
        self.l0_bias_mode = tk.StringVar(value=BIAS_OFF)
        self.l0_bias_strength_percent = tk.IntVar(value=100)
        # Sync trim (alpha103): added to the look-ahead delay; + = strokes later vs the video.
        self.l0_sync_trim_ms = tk.IntVar(value=0)
        self.l0_sync_status = tk.StringVar(value="")
        self.l0_shaping_status = tk.StringVar(value="As written: no shaping")
        self.timeline_manual_position = tk.DoubleVar(value=0.0)
        self.timeline_media_host = tk.StringVar(value="127.0.0.1")
        self.timeline_vlc_port = tk.IntVar(value=8080)
        self.timeline_vlc_password = tk.StringVar(value="")
        self.timeline_mpc_port = tk.IntVar(value=13579)
        self.timeline_script_libraries = tk.StringVar(value="")
        self.timeline_auto_load_script = tk.BooleanVar(value=True)
        self.timeline_events_enabled = tk.BooleanVar(value=True)
        self.timeline_auto_load_events = tk.BooleanVar(value=True)
        self.timeline_auto_plan_events = tk.BooleanVar(value=False)
        self.timeline_auto_plan_density = tk.StringVar(value="Balanced")
        self.timeline_events_file_display = tk.StringVar(value="None loaded")
        self.timeline_events_status_display = tk.StringVar(value="Events: no file loaded")
        self._last_auto_events_media: str | None = None
        self._last_auto_events_key: tuple[str, str] | None = None
        self._event_plan: EventPlan | None = None
        self._last_arc_script_file: str | None = None
        self.conductor_ribbon = None
        self._event_review_dialog: EventPlanReviewDialog | None = None
        self._four_phase_last_l0 = 0.5
        self._four_phase_direction = 1
        self._outgoing_volume_lock = threading.Lock()
        self._outgoing_volumes = None
        self._outgoing_pulse = None
        self._four_phase_live_lock = threading.Lock()
        self._four_phase_live_output = (
            (0.5, 0.5, 0.5, 0.5), "ABCD", "ABCD", 0.0, "stable")
        self.listener = MFPListener(self._receive_l0, self._set_mfp_status, self._on_mfp_command)
        self._controller_snapshot = controller_snapshot(0, False)
        self._controller_state_sequence = 0
        self.xinput = XInputController(self._xinput_buttons_threaded, self._xinput_status_threaded,
                                       self._xinput_state_threaded)
        self.sections = {}
        self._parameter_profiles = {}
        self._parameter_curves = default_curves()
        self._parameter_curve_editor = None
        self._custom_curves = make_preset("Moving focus")
        self._custom_profiles = {}
        self._active_custom_profile_name = None
        self._custom_curve_editor = None
        self._first_run = self._load_settings()
        self._sync_primary_spatial()
        self.four_phase_spatial_model.trace_add("write", self._sync_primary_spatial)
        self._update_output_axes()
        for variable in (self.send_frequency, self.send_pulse_frequency,
                         self.send_pulse_rise, self.send_pulse_width):
            variable.trace_add("write", self._update_output_axes)
        self._apply_timeline_media_settings()
        # Focus dwell/history begins after saved settings are restored, so startup
        # loading is not mistaken for an intentional Director transition.
        self._top_focus_history = FocusHistory(self.director_top_focus.get())
        self._bottom_focus_history = FocusHistory(self.director_bottom_focus.get())
        self._bottom_focus_transition = BottomFocusTransition(self.director_bottom_focus.get())
        self._top_spatial_gain = SpatialGainController()
        self._bottom_spatial_gain = SpatialGainController()
        self.gwendolyn_band = GwendolynBand()
        self.gwendolyn_band.set_enabled(bool(self.gwendolyn_level_band.get()))
        self.gwendolyn_level_band.trace_add("write", lambda *_: self._sync_gwendolyn_band())
        self.output_composer = OutputComposer(
            self.engine, self.axis_router, self.event_engine,
            self._top_spatial_gain, self._bottom_spatial_gain, self._bottom_focus_transition,
            band=self.gwendolyn_band)
        self.output_composer.passage = self.passage
        self.output_composer.timeline = self.timeline
        self.director_top_focus.trace_add("write", self._on_top_focus_changed)
        self.director_bottom_focus.trace_add("write", self._on_bottom_focus_changed)
        if self.mfp_lookahead_axis.get() not in MFP_LOOKAHEAD_AXES:
            self.mfp_lookahead_axis.set(MFP_LOOKAHEAD_DEFAULT_AXIS)
        self.mfp_lookahead.set_axis(self.mfp_lookahead_axis.get())
        self.mfp_lookahead_axis.trace_add("write", self._mfp_lookahead_axis_changed)
        self._build()
        self._refresh_director_profile_status()
        self._bind_controller_keys()
        self._controller_enabled_changed()
        self._publish_output_config()
        for name in OUTPUT_CONFIG_SETTINGS:
            getattr(self, name).trace_add("write", self._publish_output_config)
        self.xinput.start()
        self.engine.start()
        self.timeline.request_media_poll()
        if self._timeline_window is not None and self._timeline_window.winfo_exists():
            self._refresh_timeline_window()
        self.root.after(100, self._refresh)
        self.root.after(350, self._auto_start_session)
        self.root.after(450, self._auto_start_director)
        if self._first_run:
            self.simple_mode.set(True)
            self._on_simple_mode_changed(save=False)
            self.root.after(500, self.show_setup_guide)
        self.root.protocol("WM_DELETE_WINDOW", self.close)

    @property
    def _four_phase_send_last_l0(self):
        return self.output_composer.last_path_position

    @property
    def _howl_converter(self):
        return self.output_composer._howl_converter

    def _publish_output_config(self, *_args) -> None:
        # Tk thread only. Invalid intermediate entry text keeps the last valid snapshot.
        try:
            values = {name: getattr(self, name).get() for name in OUTPUT_CONFIG_SETTINGS}
            for axis, limit in MAX_PULSE_DAMPING_SECONDS.items():
                name = f"{axis}_damping"
                values[name] = min(limit, max(0.0, values[name]))
            snapshot = OutputConfig(**values, custom_curves=freeze_curves(self._custom_curves),
                                    variety_started=self._variety_started)
        except tk.TclError:
            return
        self._output_config = snapshot
        if hasattr(self, "input_pipeline") and hasattr(self, "l0_bias_mode"):
            if self.l0_bias_mode.get() == BIAS_AUTO:
                self._apply_l0_shaping()

    def _update_output_axes(self, *_args) -> None:
        disabled = {axis for axis, variable in (
            ("C0", self.send_frequency), ("P0", self.send_pulse_frequency),
            ("P3", self.send_pulse_rise), ("P1", self.send_pulse_width)) if not variable.get()}
        self.restim.suppressed_axes = frozenset(disabled)
        self.prostate_restim.suppressed_axes = frozenset(disabled)

    def _set_validation_error(self, message: str) -> None:
        self.validation_status.set(f"Check setting: {message}")
        banner = getattr(self, "_validation_banner", None)
        if banner is not None and not banner.winfo_ismapped():
            banner.grid()

    def _clear_validation_error(self) -> None:
        if self.validation_status.get():
            self.validation_status.set("")
        banner = getattr(self, "_validation_banner", None)
        if banner is not None and banner.winfo_ismapped():
            banner.grid_remove()

    def _on_simple_mode_changed(self, *, save: bool = True) -> None:
        simple = getattr(self, "_simple_view", None)
        tab_bar = getattr(self, "_tab_bar", None)
        nb = getattr(self, "main_notebook", None)
        if simple is None or tab_bar is None or nb is None:
            return
        if self.simple_mode.get():
            tab_bar.grid_remove()
            nb.grid_remove()
            simple.grid()
        else:
            simple.grid_remove()
            tab_bar.grid()
            nb.grid()
        if save:
            self._save_settings()

    def _on_dark_mode_changed(self, *, save: bool = True) -> None:
        from .dark_mode import apply_theme
        apply_theme(self.root, bool(self.dark_mode.get()))
        if save:
            self._save_settings()

    def copy_ai_setup_guide(self) -> None:
        guide = (
            "I am setting up Vector 1A (a real-time motion-to-ReStim engine) and optionally "
            "Gwendolyn Direct (a local AI Director). Please walk me through setup step by step.\n\n"
            "Architecture & Default Ports:\n"
            "1. ReStim (Primary output): WebSocket on ws://127.0.0.1:12346 (enable T-Code / WebSocket in ReStim).\n"
            "   Optional Prostate/Secondary ReStim: ws://127.0.0.1:12347.\n"
            "2. Motion Input (pick ONE):\n"
            "   - Direct Funscript: Click 'Load Funscript...' in Vector 1A (syncs automatically with VLC/MPC-HC/MPV).\n"
            "   - OR MultiFunPlayer (MFP): Send L0 over UDP to 127.0.0.1:12345 (Vector's 'Start MFP Input').\n"
            "3. Vector 1A Director API (for Gwendolyn Direct): http://127.0.0.1:11436 (enabled by default).\n"
            "4. Optional Gwendolyn Direct: Connects to Vector at http://127.0.0.1:11436 and a local OpenAI-compatible "
            "LLM (Ollama / LM Studio / llama.cpp). Start with Easy Mode in Vector 1A.\n\n"
            "Ask me what hardware I have (ReStim box, video player, GPU/VRAM) and guide me one step at a time."
        )
        try:
            self.root.clipboard_clear()
            self.root.clipboard_append(guide)
            self.root.update_idletasks()
            messagebox.showinfo(
                "AI Setup Guide Copied",
                "Copied the Vector 1A + Gwendolyn setup context to your clipboard.\n\n"
                "Paste it into Claude, ChatGPT, or Gemini and ask it to walk you through setup step by step!",
            )
        except Exception:
            pass

    def _on_advanced_mode_changed(self) -> None:
        adv = getattr(self, "_advanced_frame", None)
        notice = getattr(self, "_advanced_notice", None)
        if adv is None or notice is None:
            return
        if self.advanced_mode.get():
            notice.grid_remove()
            adv.grid()
        else:
            adv.grid_remove()
            notice.grid()

    def select_area(self, title: str) -> None:
        """Switch to the tab containing `title` and scroll it into view."""
        target = getattr(self, "area_targets", {}).get(title)
        if target is None:
            return
        if self.simple_mode.get():
            self.simple_mode.set(False)
            self._on_simple_mode_changed(save=False)
        tab_key, widget = target
        if tab_key == "signal" and title in ("Rolling Variety", "Script modifiers") and not self.advanced_mode.get():
            self.advanced_mode.set(True)
            self._on_advanced_mode_changed()
        tab_index = {"session": 0, "live": 1, "signal": 2, "automation": 3, "diagnostics": 4}.get(tab_key, 0)
        self.main_notebook.select(tab_index)
        scroller = self.tab_scrolls.get(tab_key)
        if scroller is not None:
            scroller.scroll_to(widget)
        self.root.deiconify()
        self.root.lift()

    def open_passages_workbench(self) -> None:
        from .passage_ui import show_passages
        show_passages(self)

    def open_sequence_workbench(self) -> None:
        from .sequence_ui import show_sequences
        show_sequences(self)

    def _clear_connection_log(self) -> None:
        self._connection_events.clear()
        self._last_connection_event.clear()
        box = getattr(self, "_log_text_box", None)
        if box is not None and box.winfo_exists():
            box.configure(state="normal")
            box.delete("1.0", "end")
            box.insert("1.0", "Connection log cleared.")
            box.configure(state="disabled")
        self._log_rendered_count = 0

    def _refresh_embedded_routing_and_log(self) -> None:
        # Update embedded connection log when new events arrive
        box = getattr(self, "_log_text_box", None)
        if box is not None and box.winfo_exists():
            count = len(self._connection_events)
            if count != getattr(self, "_log_rendered_count", -1):
                self._log_rendered_count = count
                box.configure(state="normal")
                box.delete("1.0", "end")
                box.insert("1.0", "\n".join(self._connection_events) or "No connection events yet.")
                box.see("end")
                box.configure(state="disabled")

        # Update embedded MFP authored-axis routing panel
        frame = getattr(self, "_routing_axes_frame", None)
        summary_var = getattr(self, "_routing_summary_var", None)
        if frame is None or summary_var is None or not frame.winfo_exists():
            return
        now = time.monotonic()
        status = self.axis_router.axis_status(now)
        axes = sorted(set(status) | self.axis_router.enabled_axes())
        live_axes = sorted(self.axis_router.live_axes(now))
        if not axes:
            self.authored_axes_status.set("No authored axes detected")
            summary_var.set("Routing mode: VECTOR GENERATION")
        else:
            enabled = sorted(self.axis_router.enabled_axes())
            if self.authored_routing_mode.get() == "Auto authored ReStim set":
                auto_active = self.axis_router.auto_authored_active(now)
                suffix = " | AUTO full authored set" if auto_active else " | AUTO waiting; Vector generation"
                summary_var.set("Routing mode: AUTO AUTHORED RESTIM" if auto_active else "Routing mode: VECTOR GENERATION (auto waiting)")
            else:
                suffix = (" | routed: " + ", ".join(enabled) if enabled else " | Vector generation active")
                summary_var.set("Routing mode: MANUAL PASSTHROUGH" if enabled else "Routing mode: VECTOR GENERATION")
            self.authored_axes_status.set("Authored axes: " + ", ".join(axes) + suffix)

        axis_names = {
            "L0": "Alpha / primary position", "L1": "Beta",
            "V0": "Primary volume", "C0": "Frequency",
            "P0": "Pulse frequency", "P1": "Pulse width", "P3": "Pulse rise time",
            "E1": "Electrode A", "E2": "Electrode B", "E3": "Electrode C", "E4": "Electrode D",
            "V1": "Additional volume axis",
        }
        generated = {"L0", "L1", "E1", "E2", "E3", "E4", "V0", "C0", "P0", "P1", "P3"}
        controls = self._routing_controls

        def toggle_axis(axis: str, variable: tk.BooleanVar) -> None:
            self.axis_router.set_enabled(axis, variable.get())
            self._save_settings()

        for axis in axes:
            if axis not in controls:
                row = len(controls)
                var = tk.BooleanVar(value=axis in self.axis_router.enabled_axes())
                ttk.Checkbutton(
                    frame, text=f"{axis}  {axis_names.get(axis, axis)}", variable=var,
                    command=lambda a=axis, v=var: toggle_axis(a, v),
                ).grid(row=row, column=0, sticky="w", pady=2)
                owner = ttk.Label(frame, text="Vector candidate" if axis in generated else "additional axis")
                owner.grid(row=row, column=1, sticky="w", padx=12)
                live = ttk.Label(frame, text="waiting", foreground="#4b5563")
                live.grid(row=row, column=2, sticky="w", padx=12)
                controls[axis] = (var, live, owner)
            _, live, owner = controls[axis]
            is_live = axis in live_axes
            if self.authored_routing_mode.get() == "Auto authored ReStim set":
                authored = self.axis_router.auto_authored_active(now) and is_live
            else:
                authored = axis in self.axis_router.enabled_axes() and is_live
            if authored:
                owner.configure(text="AUTHORED")
            elif axis in generated:
                owner.configure(text="VECTOR")
            elif is_live:
                owner.configure(text="MFP (not routed)")
            else:
                owner.configure(text="inactive")
            info = status.get(axis)
            if info is None:
                live.configure(text="configured; not seen")
            else:
                val = info.get("value")
                age = float(info.get("last_seen_age", 0.0))
                live.configure(text=f"{val:.3f} | {age:.1f}s ago" if val is not None else f"{age:.1f}s ago")

    def _open_help_tab(self, tab_index: int) -> None:
        sections = [
            ("Quick Setup", (
                "Safe visual commissioning\n\n"
                "1. Leave stimulation hardware disconnected.\n"
                "2. In MultiFunPlayer (MFP), send L0 by UDP/TCP to 127.0.0.1:12345, or WebSocket ws://127.0.0.1:12345/ws.\n"
                "3. Set the MFP script offset to -2.00 seconds.\n"
                "4. Enable the primary ReStim WebSocket server (normally port 12346; do not use TCP port 12347).\n"
                "5. For prostate output, run a second ReStim WebSocket server on port 12350.\n"
                "6. In Session & Connections, start the listener, connect outputs, then press Resume.\n\n"
                f"Settings file:\n{settings_path()}"
            )),
            ("Volume & Response", (
                "The Volume response bar shows generated response BEFORE Primary ceiling and spatial gain.\n"
                "Primary V0 = response × Primary ceiling (before matching and other modifiers). "
                "Prostate uses Base volume instead of Primary ceiling.\n\n"
                "Match intensity across spatial modes affects Primary volume in Moving Focus, Depth Spread, and Howl modes.\n\n"
                "Composed V0 values include spatial gains, events, and authored overrides (before optional pressure attenuation). "
                "Drag the upper bar handle for Min and lower handle for Max; Up/Down selects a handle and arrows adjust it."
            )),
            ("Motion Controls", (
                "Motion modes:\n"
                "• Circular 0-180 follows a semicircle.\n"
                "• Top-Left -> Bottom-Right / Top-Right -> Bottom-Left follow a 240-degree arc.\n"
                "• ReStim Original builds one arc per detected stroke (or per keyframe interval with Magik keyframe arcs).\n\n"
                "Smooth L0 variation shifts the motion coordinate within ±L0 bounds without changing volume.\n"
                "Scale optional effects with speed fades variation out at rest and ramps it in as motion accelerates.\n"
                "Boost volume near stroke reversal applies a short proportional boost around endpoints.\n"
                "Stroke-phase texture scales volume based on rising vs falling motion."
            )),
            ("Spatial & Four-Phase", (
                "Four-phase electrodes (E1–E4) map the logical path onto physical electrodes:\n"
                "• Moving focus transitions smoothly between adjacent electrodes.\n"
                "• Depth spread progressively retains A, B, and C as D joins.\n"
                "• Howl Positional / Dynamic convert raw L0 via Howl models.\n"
                "• Custom lets you draw per-electrode curves.\n\n"
                "Top Focus weights E1–E4 (glans/shaft/lower/root); Bottom Focus remaps secondary Alpha excursion."
            )),
            ("Symphony Mix & Lag", (
                "Each pulse channel plays a musical role in the mix:\n"
                "• Carrier (C0) — Pitch / Tone (long emotional arc & brightness)\n"
                "• Pulse freq (P0) — Rhythm / Subdivision (pulse tempo)\n"
                "• Pulse rise (P3) — Attack / Articulation (low = crisp pluck, high = soft swell)\n"
                "• Pulse width (P1) — Body / Sustain (narrow = tight, wide = warm & full)\n\n"
                "Primary & Secondary (+ Inv):\n"
                "• Primary sets the channel's foundation role; Secondary adds variety or accent.\n"
                "• Tick Inv on either side to invert (1 − x) for contrary motion / ducking\n"
                "  (e.g., tightening Attack or Width as Speed rises so climaxes stay crisp).\n"
                "• Cross-channel links only flow downstream (C0 → P0 → P3 → P1) so a channel\n"
                "  never blends into itself or creates feedback loops.\n\n"
                "Sec Mix % (0–100%):\n"
                "• 0% = 100% Primary (pure foundation)\n"
                "• 20% = 80% Primary / 20% Secondary\n"
                "• 50% = equal 50 / 50 duet\n"
                "• 100% = 100% Secondary\n\n"
                "Lag (ms):\n"
                "Shifts the whole channel in time (−500 to +500 ms within look-ahead).\n"
                "Positive (+ ms) delays a section's entrance; negative (− ms) anticipates ahead."
            )),
            ("Unified Conductor", (
                "UNIFIED CONDUCTOR — PLAY YOUR FUNSCRIPT WITH AN ORCHESTRATED TWIST\n\n"
                "The Unified Conductor coordinates two standalone Vector features (no AI Director\n"
                "required!) so your usual funscripts automatically evolve in feel, spatial focus,\n"
                "and accent events across the whole video:\n\n"
                "1. Whole-Script Event Auto-Planner (Session & Connections → Funscript & Media Player Sync)\n"
                "• Load a .funscript (or let Auto-load matching funscript load it from VLC/MPC/MPV).\n"
                "• Pick a density (Sparse / Balanced / Active) and click 'Auto-plan events' — or tick\n"
                "  'Auto-plan when no .events.yml found' to plan automatically on every new video.\n"
                "• Tick 'Enable timeline events' so the planned events play live on the media clock.\n"
                "• Vector analyzes the full script in <0.5 s and places well-spaced Custom Events\n"
                "  (breath, heartbeat, caress, mcb_intensity_build, mcb_throb, shiver, tap_tap) at\n"
                "  calm stretches, builds, post-pause resumptions, and peaks.\n"
                "• Hand-authored .events.yml files are never overwritten. Click 'Save .events.yml…'\n"
                "  to export an auto-plan if you want to edit it in Edger's Event Builder.\n\n"
                "2. Activity Auto-Switch (Automation & Input → Activity Auto-Switch)\n"
                "• Tick 'Enable automatic Semantic Profile switching'.\n"
                "• Vector tracks p10–p90 Amplitude %, Center %, Travel Speed (/s), Dwell %, and\n"
                "  script-normalized Energy band to switch Primary Spatial (Moving focus ↔ Depth\n"
                "  spread), Secondary Spatial (Bottom Sweep ↔ Prostate Focus), Texture (Smooth ↔\n"
                "  Rough), Symphony Mix, Prostate Harmony, and optional one-shot Entry Effects.\n"
                "• With a loaded funscript or v107's 60 s SLR lookahead (A1), switches are confirmed\n"
                "  ahead in the future buffer and land right on the scene boundary.\n"
                "• Click 'Edit rules…' to customize thresholds, reorder rules, or add your own.\n"
                "  Any manual profile change pauses auto-switching for 120 s.\n\n"
                "3. Optional AI Director / Gwendolyn Co-Pilot\n"
                "• Standalone users need nothing else. If you also run an AI Director (e.g. Gwendolyn),\n"
                "  leave 'Allow with Gwendolyn (co-pilot)' ticked: Vector exposes plain-English cues\n"
                "  and conductor timing on /v1/state (orchestra, timeline_events, activity_rules)\n"
                "  so narration and ±15% level moves harmonize with your funscript instead of clashing."
            )),
        ]
        if self._help_window is not None and self._help_window.window.winfo_exists():
            self._help_window.focus_tab(tab_index)
            return
        self._help_window = HelpWindow(self.root, sections, initial_tab=tab_index)

    def show_setup_guide(self) -> None:
        self._open_help_tab(0)

    def show_volume_guide(self) -> None:
        self._open_help_tab(1)

    def show_motion_guide(self) -> None:
        self._open_help_tab(2)

    def show_four_phase_guide(self) -> None:
        self._open_help_tab(3)

    def show_pulse_guide(self) -> None:
        self._open_help_tab(4)

    def show_conductor_guide(self) -> None:
        self._open_help_tab(5)

    def _build(self) -> None:
        self.root.columnconfigure(0, weight=1)
        self.root.rowconfigure(1, weight=1)
        build_navigation(self)
        build_tabs(self)
        self._on_advanced_mode_changed()
        self._on_simple_mode_changed(save=False)
        if self.dark_mode.get():
            self._on_dark_mode_changed(save=False)

    def _set_mfp_status(self, text: str) -> None:
        self._record_connection_event("MFP", text)
        self._status_updates.put((self.mfp_status, text))

    def _set_restim_status(self, text: str) -> None:
        self._record_connection_event("Primary", text)
        self._status_updates.put((self.restim_status, text))

    def _set_prostate_status(self, text: str) -> None:
        self._record_connection_event("Prostate", text)
        self._status_updates.put((self.prostate_status, text))

    def _record_connection_event(self, source: str, text: str) -> None:
        if self._last_connection_event.get(source) == text:
            return
        self._last_connection_event[source] = text
        stamp = time.strftime("%H:%M:%S")
        self._connection_events.append(f"{stamp}  {source}: {text}")

    def show_connection_log(self) -> None:
        self.select_area("Connection log")

    def _on_mfp_command(self, command, received_at: float) -> None:
        """Capture all MFP axes; L0 still enters the proven engine separately."""
        with self._input_lock:
            if self._direct_input is None:
                self.mfp_lookahead.observe(command.axis, command.value, received_at)
                self.axis_router.receive(command, received_at)
                self.engine.receive_prostate_axis(
                    command.axis, command.value, command.interval_ms, received_at
                )

    def _set_startup_status(self, text: str) -> None:
        self._record_connection_event("Startup", text)
        self._status_updates.put((self.startup_status, text))

    def _browse_launch_target(self, variable: tk.StringVar) -> None:
        selected = filedialog.askopenfilename(
            title="Select application or shortcut",
            filetypes=(("Applications and shortcuts", "*.exe *.lnk *.bat *.cmd"),
                       ("All files", "*.*")))
        if selected:
            variable.set(selected)

    def show_session_startup(self) -> None:
        self.select_area("Session startup")

    def _launch_session_apps(self) -> None:
        if self._startup_in_progress:
            self._set_startup_status("Session startup already in progress")
            return
        if not self._validate_output_destinations(interactive=False):
            return

        selected = {
            "mfp": bool(self.auto_start_mfp.get()),
            "restim": bool(self.auto_start_restim.get()),
            "prostate": bool(self.auto_start_prostate.get()),
        }
        targets = {
            "mfp": self.mfp_launch_target.get(),
            "restim": self.restim_launch_target.get(),
            "prostate": self.prostate_launch_target.get(),
        }
        hosts = {
            "restim": self.restim_host.get().strip(),
            "prostate": self.prostate_host.get().strip(),
        }
        ports = {
            "restim": int(self.restim_port.get()),
            "prostate": int(self.prostate_port.get()),
        }
        if not any(selected.values()):
            self.session_ready_status.set("SESSION: MANUAL")
            self._set_startup_status("No auto-start applications selected")
            self._save_settings()
            return

        self._startup_in_progress = True
        self.session_ready_status.set("SESSION: STARTING")
        self._set_startup_status("Starting selected session components…")
        self._save_settings()

        # MFP sends into Vector, so Vector can prepare the listener immediately.
        if selected["mfp"]:
            self.start_listener()

        def worker() -> None:
            messages: list[str] = []
            failed: list[str] = []
            if selected["mfp"]:
                result = self.orchestrator.launch("MultiFunPlayer", targets["mfp"])
                messages.append(result.message)
                if targets["mfp"].strip() and not result.launched and "already launched" not in result.message:
                    failed.append("MultiFunPlayer")

            for key, label in (("restim", "Primary ReStim"), ("prostate", "Prostate ReStim")):
                if not selected[key]:
                    continue
                host, port = hosts[key], ports[key]
                if port_is_open(host, port):
                    messages.append(f"{label}: already listening on {host}:{port}")
                else:
                    result = self.orchestrator.launch(label, targets[key])
                    messages.append(result.message)
                    if not wait_for_port(host, port, timeout=12.0):
                        failed.append(label)
                        messages.append(f"{label}: port {host}:{port} not ready after 12 s")

            # TCP readiness does not guarantee a successful WebSocket handshake.
            # Complete handshakes on this worker, before reporting READY in Tk.
            for key, label, client in (("restim", "Primary ReStim", self.restim),
                                       ("prostate", "Prostate ReStim", self.prostate_restim)):
                if selected[key] and label not in failed and not client.connected:
                    try:
                        client.connect(hosts[key], ports[key])
                    except OSError as exc:
                        failed.append(label)
                        messages.append(f"{label}: handshake failed: {exc}")

            def finish() -> None:
                self._startup_in_progress = False
                if failed:
                    self.session_ready_status.set("SESSION: ATTENTION")
                    messages.append("Attention: " + ", ".join(failed))
                else:
                    self.session_ready_status.set("SESSION: READY")
                    messages.append("READY")
                self._set_startup_status(" | ".join(messages))

            self.root.after(0, finish)

        threading.Thread(target=worker, name="vector-session-startup", daemon=True).start()

    def _auto_start_session(self) -> None:
        if not self._validate_output_destinations(interactive=False):
            return
        if self.automatic_ready.get():
            self.start_listener()
            self.resume()
            host, port = self.restim_host.get().strip(), int(self.restim_port.get())
            self._automatic_ready_stop.clear()
            def connect_when_ready():
                # The client owns ongoing retries. Reissuing connect() here
                # would repeatedly tear down attempts and restore an old port.
                if self._automatic_ready_stop.is_set():
                    return
                try:
                    self.restim.connect(host, port)
                except OSError as exc:
                    self._set_restim_status(f"Waiting for ReStim: {exc}")
            threading.Thread(target=connect_when_ready, name="vector-auto-connect", daemon=True).start()
        if self.auto_start_mfp.get() or self.auto_start_restim.get() or self.auto_start_prostate.get():
            self._launch_session_apps()

    def show_axis_routing(self) -> None:
        self.select_area("MFP axes")

    def _playback_endpoint(self, source):
        if source == HERESPHERE:
            return self.direct_here_host, self.direct_here_port
        if source == DEOVR:
            return self.direct_deovr_host, self.direct_deovr_port
        return self.direct_mpc_host, self.direct_mpc_port

    def _show_playback_endpoint(self, _event=None) -> None:
        source = self.playback_input.get()
        host, port = self._playback_endpoint(source)
        state = "disabled" if source == MFP else "normal"
        self._playback_host.configure(textvariable=host, state=state)
        self._playback_port.configure(textvariable=port, state=state)

    def _apply_playback_input(self) -> None:
        source = self.playback_input.get()
        direct = None
        if source != MFP:
            host_var, port_var = self._playback_endpoint(source)
            try:
                host, port = host_var.get().strip(), int(port_var.get())
                if not host or not 1 <= port <= 65535:
                    raise ValueError
            except (ValueError, tk.TclError):
                messagebox.showerror("Playback input", "Enter a player address and a valid port.", parent=self.root)
                return
            libraries = tuple(part.strip() for part in self.timeline_script_libraries.get().split(";")
                              if part.strip())
            direct = DirectPlayerInput(source, host, port, libraries)

        with self._input_lock:
            previous = self._direct_input
            if previous is not None:
                previous.close()
            self._direct_input = direct
            self._direct_revision = None
            if previous is not None or direct is not None:
                self._input_ready = False
                self.generated_motion.authored()
                self.passage.reset()
                self.axis_router.clear_history()
                self._reset_four_phase_group_delay()
                self.output_composer.reset_motion_direction()
                self.engine.rebase_input(.5, time.monotonic())
                self._mute_output()
        if direct is not None:
            direct.start()
            self._save_settings()
        elif not self.listener.health()["running"]:
            self.start_listener()

    def _load_playback_script(self) -> None:
        direct = self._direct_input
        if direct is None:
            self._timeline_browse()
            return
        frame = direct.frame
        if frame is None:
            messagebox.showinfo("Load funscript", "Open a video and connect its playback input first.",
                                parent=self.root)
            return
        path = filedialog.askopenfilename(parent=self.root, title="Open the current video's funscript",
                                          filetypes=(("Funscript", "*.funscript"), ("All files", "*.*")))
        if not path or self._direct_input is not direct:
            return
        try:
            direct.load_manual(path, frame.snapshot.media_path)
        except (OSError, ValueError, OverflowError) as error:
            messagebox.showerror("Could not load funscript", str(error), parent=self.root)

    def _vacuglide_transport(self):
        direct = self._direct_input
        if direct is not None:
            return direct.follow_transport(time.monotonic(), self.timeline.interpolation)
        return self.timeline.mfp_transport()

    def _handy_transport(self):
        now = time.monotonic()
        source = getattr(self, "handy_follow_source", None)
        if source is not None and source.get() == HANDY_LIVE_SOURCE:
            if self._direct_input is not None:
                return None  # MFP L0 is ignored while a direct player drives Vector.
            return self.handy_live.frame(now, float(self.engine.lookahead_seconds))
        if self._direct_input is not None:
            return self._direct_input.handy_transport(now, self.timeline.interpolation)
        frame = self.timeline.mfp_transport()
        if frame is None:
            # Pattern matching cannot distinguish repeated script passages.
            # Never use its estimated clock for physical timed playback.
            return None
        else:
            frame = dict(frame)
            frame["position"] += max(0, now - frame["received_at"]) * frame["rate"] if frame["playing"] else 0
            frame["label"] = "MFP / MPC timeline"
        if not self.timeline.loaded:
            return None
        frame["source"] = (frame["source"], self.timeline.metadata().get("path"))
        frame["sample"] = lambda seconds: self.timeline.sample_position(seconds, self.timeline.interpolation)
        frame["sample_gradient"] = lambda seconds: self.timeline.sample_position(seconds, "Gradient")
        frame["action_times"] = self.timeline.action_times
        return frame

    def _tick_direct_input(self, now) -> None:
        with self._input_lock:
            direct = self._direct_input
            if direct is None:
                return
            interpolation = self.timeline.interpolation
            value, revision, _, arc = direct.sample_frame(
                now, interpolation, self.engine.lookahead_seconds, include_keyframe_arc=True)
            if value is None:
                if self._input_ready:
                    self._input_ready = False
                    self._reset_four_phase_group_delay()
                    self._mute_output()
                return

            if not self._input_ready or self._direct_revision != revision:
                if self._input_ready:
                    self._mute_output()
                self.engine.rebase_input(value, now)
                self._reset_four_phase_group_delay()
                self.output_composer.reset_motion_direction()
                self._input_epoch = now
                self._direct_revision = revision
                self._input_ready = True
            self.engine.receive_l0(value, received_at=now, keyframe_arc=arc)

    def start_listener(self) -> None:
        try:
            port = int(self.mfp_port.get())
            if hasattr(self, "buttplug_server") and self.buttplug_server.running and self.buttplug_server.port == port:
                self.buttplug_server.stop()
            self.listener.start(self.mfp_host.get().strip(), port)
        except Exception as exc:
            messagebox.showerror("MFP listener", str(exc))

    def start_buttplug_server(self) -> None:
        try:
            port = int(self.buttplug_port.get())
            if port == int(self.mfp_port.get()):
                self.listener.stop()
            self.buttplug_server.start(self.mfp_host.get().strip() or "127.0.0.1", port)
        except Exception as exc:
            messagebox.showerror("FapTap / Intiface WS", str(exc))

    def stop_buttplug_server(self) -> None:
        if hasattr(self, "buttplug_server"):
            self.buttplug_server.stop()

    def _validate_output_destinations(self, *, interactive: bool = True) -> bool:
        # Snapshot UI values on the caller/Tk thread; validation does no I/O.
        try:
            validate_output_endpoints(
                self.restim_host.get(), self.restim_port.get(),
                self.prostate_host.get(), self.prostate_port.get())
        except (ValueError, tk.TclError) as exc:
            self.session_ready_status.set("SESSION: CHECK OUTPUT DESTINATIONS")
            self._set_startup_status(str(exc))
            if interactive:
                messagebox.showerror("Separate ReStim destinations required", str(exc))
            return False
        return True

    def connect_restim(self) -> None:
        if not self._validate_output_destinations():
            return
        # Read Tk variables here, then hand only plain values to the worker.
        self._connection_actions["primary"].submit(
            "connect", self.restim_host.get().strip(), self.restim_port.get())

    def disconnect_restim(self) -> None:
        self._automatic_ready_stop.set()
        self._connection_actions["primary"].submit("disconnect")

    def connect_prostate(self) -> None:
        if not self._validate_output_destinations():
            return
        self._connection_actions["secondary"].submit(
            "connect", self.prostate_host.get().strip(), self.prostate_port.get())

    def disconnect_prostate(self) -> None:
        self._connection_actions["secondary"].submit("disconnect")

    def _bind_controller_keys(self) -> None:
        for key, action in (("<w>", lambda: self._adjust_frequency_ramp(1)),
                            ("<s>", lambda: self._adjust_frequency_ramp(-1)),
                            ("<a>", lambda: self._shift_control_range("pulse_frequency", -1)),
                            ("<d>", lambda: self._shift_control_range("pulse_frequency", 1)),
                            ("<i>", lambda: self._shift_control_range("pulse_rise", 1)),
                            ("<k>", lambda: self._shift_control_range("pulse_rise", -1)),
                            ("<j>", lambda: self._shift_control_range("pulse_width", -1)),
                            ("<l>", lambda: self._shift_control_range("pulse_width", 1)),
                            ("<o>", self._cycle_electrode_order),
                            ("<bracketleft>", lambda: self._apply_preset("A")),
                            ("<bracketright>", lambda: self._apply_preset("B")),
                            ("<Prior>", lambda: self._adjust_prostate_phase(1)),
                            ("<Next>", lambda: self._adjust_prostate_phase(-1)),
                            ("<Return>", self.resume), ("<space>", self.neutral),
                            ("<Escape>", self.stop)):
            self.root.bind(key, lambda event, fn=action: self._controller_key(event, fn))

    def _controller_key(self, event, action):
        if not self.controller_enabled.get():
            return None
        if self.direct_controller_enabled.get() and self.xinput.connected:
            return "break"
        # Numeric/text editing retains ordinary keyboard behaviour.
        if isinstance(event.widget, (tk.Entry, ttk.Entry, ttk.Spinbox, ttk.Combobox)):
            return None
        action()
        return "break"

    def _controller_enabled_changed(self) -> None:
        if self.controller_enabled.get():
            self.controller_status.set("Controller enabled; detecting Xbox input")
        else:
            self.controller_status.set("Disabled")
        self.apply_config()

    def _adjust_frequency_ramp(self, direction: int) -> None:
        self.variety_frequency.set(False)
        step = self.controller_fine_step.get()
        self.frequency_ramp_level.set(round(min(1.0, max(0.0,
            self.frequency_ramp_level.get() + direction * step)), 4))
        self.apply_config()

    def _shift_control_range(self, target: str, direction: int) -> None:
        {"pulse_frequency": self.variety_pulse_frequency,
         "pulse_rise": self.variety_pulse_rise,
         "pulse_width": self.variety_pulse_width}[target].set(False)
        pairs = {
            "pulse_frequency": (self.pulse_frequency_min, self.pulse_frequency_max),
            "pulse_rise": (self.pulse_rise_min, self.pulse_rise_max),
            "pulse_width": (self.pulse_width_min, self.pulse_width_max),
        }
        minimum, maximum = pairs[target]
        low, high = minimum.get(), maximum.get()
        delta = direction * self.controller_fine_step.get()
        if low + delta < 0.0:
            delta = -low
        if high + delta > 1.0:
            delta = 1.0 - high
        minimum.set(round(low + delta, 4))
        maximum.set(round(high + delta, 4))
        self.apply_config()

    def _adjust_prostate_phase(self, direction: int) -> None:
        self.variety_phase.set(False)
        phase = self.prostate_phase_degrees.get() + direction * self.prostate_phase_step.get()
        self.prostate_phase_degrees.set(round(min(90.0, max(-90.0, phase)), 1))
        self.apply_config()

    def _electrode_order_changed(self) -> None:
        self.variety_electrode_morph.set(False)

    def _cycle_electrode_order(self) -> None:
        self.variety_electrode_morph.set(False)
        try:
            index = ELECTRODE_ORDERS.index(self.electrode_order.get())
        except ValueError:
            index = -1
        self.electrode_order.set(ELECTRODE_ORDERS[(index + 1) % len(ELECTRODE_ORDERS)])

    def _xinput_status_threaded(self, status: str) -> None:
        self._controller_events.put(("status", status))

    def _set_xinput_status(self, status: str) -> None:
        if self.controller_enabled.get() and self.direct_controller_enabled.get():
            self.controller_status.set(status)

    def _xinput_buttons_threaded(self, buttons: int) -> None:
        self._controller_events.put(("buttons", buttons))

    def _xinput_state_threaded(self, buttons: int, connected: bool) -> None:
        self._controller_events.put(("state", (int(buttons), bool(connected))))

    def _drain_controller_events(self) -> None:
        while True:
            try:
                kind, value = self._controller_events.get_nowait()
            except queue.Empty:
                return
            if kind == "status":
                self._set_xinput_status(str(value))
            elif kind == "state":
                buttons, connected = value
                self._controller_snapshot = controller_snapshot(int(buttons), bool(connected))
                self._controller_state_sequence += 1
            else:
                self._handle_xinput_buttons(int(value))

    def _handle_xinput_buttons(self, buttons: int) -> None:
        if not self.controller_enabled.get() or not self.direct_controller_enabled.get():
            return
        modified = bool(buttons & LEFT_SHOULDER)
        if buttons & A: self.resume()
        if buttons & B: self.neutral()
        if buttons & START: self.stop()
        if buttons & X: self._adjust_prostate_phase(1)
        if buttons & Y: self._adjust_prostate_phase(-1)
        if buttons & RIGHT_SHOULDER:
            if modified:
                self._toggle_ab_preset()
            else:
                self._cycle_electrode_order()
        if modified:
            if buttons & DPAD_UP: self._shift_control_range("pulse_rise", 1)
            if buttons & DPAD_DOWN: self._shift_control_range("pulse_rise", -1)
            if buttons & DPAD_LEFT: self._shift_control_range("pulse_width", -1)
            if buttons & DPAD_RIGHT: self._shift_control_range("pulse_width", 1)
        else:
            if buttons & DPAD_UP: self._adjust_frequency_ramp(1)
            if buttons & DPAD_DOWN: self._adjust_frequency_ramp(-1)
            if buttons & DPAD_LEFT: self._shift_control_range("pulse_frequency", -1)
            if buttons & DPAD_RIGHT: self._shift_control_range("pulse_frequency", 1)

    def _variety_toggle(self) -> None:
        self._variety_started = time.monotonic()
        for enabled, variables in (
                (self.variety_pulse_frequency, (self.pulse_frequency_min, self.pulse_frequency_max)),
                (self.variety_pulse_rise, (self.pulse_rise_min, self.pulse_rise_max)),
                (self.variety_pulse_width, (self.pulse_width_min, self.pulse_width_max))):
            if enabled.get() and self.variety_enabled.get():
                low, high = fit_range_for_travel(variables[0].get(), variables[1].get())
                variables[0].set(low); variables[1].set(high)
        self._variety_baseline = {
            "frequency": self.frequency_ramp_level.get(),
            "pf": (self.pulse_frequency_min.get(), self.pulse_frequency_max.get()),
            "rise": (self.pulse_rise_min.get(), self.pulse_rise_max.get()),
            "width": (self.pulse_width_min.get(), self.pulse_width_max.get()),
            "phase": self.prostate_phase_degrees.get(),
        }
        self.variety_status.set("Running" if self.variety_enabled.get() else "Off")
        self._publish_output_config()

    def show_variety_window(self) -> None:
        self.select_area("Rolling Variety")

    @staticmethod
    def _bounded_shift(pair: tuple[float, float], offset: float) -> tuple[float, float]:
        low, high = pair
        offset = max(-low, min(1.0 - high, offset))
        return round(low + offset, 4), round(high + offset, 4)

    def _update_variety(self) -> None:
        if not self.variety_enabled.get():
            return
        if not self._variety_baseline:
            self._variety_toggle()
        elapsed = time.monotonic() - self._variety_started
        depth = (self.engine.diagnostics().variation_depth
                 if self.speed_linked_variation.get() else 1.0)
        if self.variety_frequency.get():
            baseline = self._variety_baseline.get("frequency", 1.0)
            target = rolling_value(elapsed, self.variety_frequency_cycle.get(), .5, 1.0)
            self.frequency_ramp_level.set(round(baseline + (target - baseline) * depth, 4))
        for enabled, key, variables, travel, cycle in (
                (self.variety_pulse_frequency, "pf", (self.pulse_frequency_min, self.pulse_frequency_max), .20, self.variety_pulse_frequency_cycle),
                (self.variety_pulse_rise, "rise", (self.pulse_rise_min, self.pulse_rise_max), .20, self.variety_pulse_rise_cycle),
                (self.variety_pulse_width, "width", (self.pulse_width_min, self.pulse_width_max), .20, self.variety_pulse_width_cycle)):
            if enabled.get():
                offset = rolling_offset(elapsed, cycle.get())
                low, high = self._bounded_shift(
                    self._variety_baseline[key], offset * depth * travel)
                variables[0].set(low); variables[1].set(high)
        if self.variety_phase.get():
            baseline = self._variety_baseline["phase"]
            offset = rolling_offset(elapsed, self.variety_phase_cycle.get())
            self.prostate_phase_degrees.set(round(
                max(-90, min(90, baseline + offset * 45 * depth)), 1))
        self.variety_status.set(
            f"Running | {elapsed / 60:.1f} min | depth {depth * 100:.0f}% | independent cycles")
        self.apply_config()

    def _electrode_morph_state(self, at_time: float | None = None
                               , config=None) -> tuple[str, str, float]:
        return self.output_composer._electrode_morph_state(at_time, config=self._output_config if config is None else config)

    def _sequence_morph_state(self, direction: int, stroke_progress: float,
                              variation_depth: float, at_time: float | None = None
                              , config=None) -> tuple[str, str, float, str]:
        return self.output_composer._sequence_morph_state(direction, stroke_progress, variation_depth, at_time, config=self._output_config if config is None else config)

    def _effective_crossover_width(self, speed_percent: float, config=None) -> float:
        return self.output_composer._effective_crossover_width(speed_percent, config=self._output_config if config is None else config)

    def _crossover_profile(self, speed_percent: float, direction: int,
                           stroke_progress: float = .5, variation_depth: float = 1.0
                           , config=None) -> tuple[float, str, float, str]:
        return self.output_composer._crossover_profile(speed_percent, direction, stroke_progress, variation_depth, config=self._output_config if config is None else config)

    def save_custom_profile(self, name: str, description: str) -> str:
        name, profile = validate_profile(name, description, self._custom_curves)
        if name not in self._custom_profiles and len(self._custom_profiles) >= 100:
            raise ValueError("A maximum of 100 Custom profiles can be saved")
        self._custom_profiles = {**self._custom_profiles, name: profile}
        self._active_custom_profile_name = name
        self._save_settings()
        return name

    def update_custom_profile_description(self, name: str, description: str) -> None:
        if name not in self._custom_profiles:
            raise ValueError("Select a saved Custom profile first")
        _, profile = validate_profile(name, description, self._custom_profiles[name]["curves"])
        self._custom_profiles = {**self._custom_profiles, name: profile}
        self._save_settings()

    def active_custom_profile(self):
        if self.four_phase_spatial_model.get() != "Custom":
            return None
        name = getattr(self, "_active_custom_profile_name", None)
        profile = self._custom_profiles.get(name)
        if profile and profile["curves"] == self._custom_curves:
            return {"name": name, "description": profile["description"]}
        return None

    def apply_custom_profile(self, name: str) -> None:
        if name not in self._custom_profiles:
            raise ValueError("Unknown Custom profile: " + str(name))
        curves = validate_curves(self._custom_profiles[name]["curves"])
        self._custom_curves = curves
        self._active_custom_profile_name = name
        self.four_phase_spatial_model.set("Custom")
        self.apply_config()
        self._save_settings()
        editor = self._custom_curve_editor
        if editor and editor.window.winfo_exists():
            editor.sync_loaded_profile(name)

    def save_parameter_profile(self, name, description):
        name, profile = validate_parameter_profile(name, description, self._parameter_curves)
        if name not in self._parameter_profiles and len(self._parameter_profiles) >= 100:
            raise ValueError("At most 100 parameter profiles can be saved")
        self._parameter_profiles[name] = profile
        self._save_settings()
        return name

    def apply_parameter_profile(self, name):
        if name not in self._parameter_profiles:
            raise ValueError("Select a saved parameter profile")
        curves = validate_parameter_curves(self._parameter_profiles[name]['curves'])
        self.engine.set_parameter_curves(curves)
        self._parameter_curves = curves
        self._save_settings()

    def update_parameter_profile_description(self, name, description):
        if name not in self._parameter_profiles:
            raise ValueError("Select a saved parameter profile")
        _, profile = validate_parameter_profile(name, description, self._parameter_profiles[name]['curves'])
        self._parameter_profiles[name] = profile
        self._save_settings()

    def show_parameter_curves(self, parameter=None) -> None:
        if self._parameter_curve_editor and self._parameter_curve_editor.window.winfo_exists():
            self._parameter_curve_editor.window.lift()
            if parameter:
                self._parameter_curve_editor.focus_parameter(parameter)
            return
        self._parameter_curve_editor = ParameterCurveEditor(self)
        if parameter:
            self._parameter_curve_editor.window.after_idle(
                lambda: self._parameter_curve_editor.focus_parameter(parameter)
                if self._parameter_curve_editor else None)

    def show_custom_curves(self) -> None:
        if self._custom_curve_editor and self._custom_curve_editor.window.winfo_exists():
            self._custom_curve_editor.window.lift()
            return
        self._custom_curve_editor = CurveEditor(self)

    def _spatial_path(self, output_l0: float, variation_depth: float = 1.0, config=None) -> float:
        return self.output_composer._spatial_path(output_l0, variation_depth, config=self._output_config if config is None else config)

    def _four_phase_profile(
            self, path_l0: float, direction: int, speed_percent: float,
            stroke_progress: float, variation_depth: float,
            at_time: float | None = None
            , config=None) -> tuple[tuple[float, float, float, float], str, str, float, str]:
        return self.output_composer._four_phase_profile(path_l0, direction, speed_percent, stroke_progress, variation_depth, at_time, config=self._output_config if config is None else config)

    def _update_modifier_status(self) -> None:
        if not self.modifier_enabled.get():
            self.modifier_status.set("Authored L0 unchanged")
            return
        self.modifier_status.set(
            f"ON  range ×{self.modifier_stroke_range.get():.2f} | "
            f"bias {self.modifier_position_bias.get():+.2f} | "
            f"smooth {self.modifier_smoothing.get():.2f}")

    def reset_modifiers(self) -> None:
        self.modifier_enabled.set(False)
        self.modifier_stroke_range.set(1.0)
        self.modifier_position_bias.set(0.0)
        self.modifier_smoothing.set(0.0)
        self.apply_config()
        self._save_settings()

    def show_modifier_window(self) -> None:
        self.select_area("Script modifiers")

    def start_tempo_window(self) -> None:
        try:
            scale = float(self.modifier_tempo_scale.get())
            if scale not in (0.5, 1.0, 2.0):
                raise ValueError("Tempo scale must be 0.5, 1.0 or 2.0")
            duration = min(600.0, max(1.0, float(self.modifier_tempo_duration_seconds.get())))
            if abs(scale - 1.0) < 1e-9:
                self.restore_tempo()
                return
            media_pos = self.timeline.position_seconds()
            if media_pos is None or not self.timeline.loaded:
                raise ValueError("Load and synchronize a funscript timeline before starting a tempo window")
            now = time.monotonic()
            self.tempo.start(scale, media_pos, now, duration,
                             self.modifier_transition_seconds.get())
            self.modifier_tempo_status.set(f"Tempo ×{scale:.1f} active for {duration:.0f} s")
        except (tk.TclError, ValueError) as exc:
            messagebox.showerror("Tempo modifier", str(exc))

    def restore_tempo(self) -> None:
        self.tempo.restore(time.monotonic())
        self.modifier_tempo_status.set("Tempo authored ×1.0")

    def _tempo_l0(self, raw_value: float, now: float) -> float:
        return self.tempo.transform(raw_value, now)

    def _refresh_envelope_status(self) -> None:
        statuses = self.engine.envelope_status()
        smoothing = self.engine.pulse_smoothing_seconds > 0
        config = self._output_config
        # Same condition OutputComposer.compose uses to substitute Howl pulse.
        howl_pulse = config.howl_pulse and config.four_phase_spatial_model.startswith("Howl ")
        for name, axis in ENVELOPE_SETTING_AXES:
            readout = self._envelope_status_vars.get(name)
            if readout is None:
                continue
            replaces = False
            if axis != "V0" and axis in statuses:
                offset = getattr(self, f"{name}_offset_ms").get()
                phase = getattr(self, f"{name}_phase_degrees").get()
                replaces = smoothing or bool(offset) or bool(phase)
            readout.set(envelope_status_text(
                getattr(self, f"{name}_envelope_enabled").get(), statuses.get(axis),
                replaces_pulse_timing=replaces,
                howl_supplies_axis=howl_pulse and axis in ("P0", "P1")))

    def _apply_primary_pulse_timing(self) -> None:
        try:
            settings = tuple((getattr(self, f"{axis}_offset_ms").get(),
                              getattr(self, f"{axis}_phase_degrees").get())
                             for axis in PRIMARY_PULSE_AXES)
        except tk.TclError:
            return  # A spinbox may temporarily contain incomplete text.
        self.engine.configure_primary_pulse_timing(settings)

    def _envelope_settings(self) -> dict:
        """Engine envelope settings from the Tk variables; None = axis off."""
        settings = {}
        for name, axis in ENVELOPE_SETTING_AXES:
            if not getattr(self, f"{name}_envelope_enabled").get():
                settings[axis] = None
                continue
            jerk = getattr(self, f"{name}_envelope_jerk").get()
            settings[axis] = {
                "tau_attack": getattr(self, f"{name}_envelope_attack").get(),
                "tau_release": getattr(self, f"{name}_envelope_release").get(),
                "jerk_limit": jerk if jerk else None,
                "compensation": getattr(self, f"{name}_envelope_advance").get(),
            }
        return settings

    def apply_config(self, *, interactive: bool = True) -> bool:
        """Push settings to the engine; return False if validation failed."""
        self._publish_output_config()
        try:
            self._apply_primary_pulse_timing()
            self.engine.set_range_preservation(self.preserve_stroke_range.get())
            self._apply_l0_shaping()
            self.engine.configure_timing_variation(self.timing_variation_enabled.get(),
                self.timing_variation_style.get(),self.timing_variation_amount.get(),
                self.timing_variation_group_multiplier.get())
            selected = MotionMode(self.mode.get())
            prostate_mode = prostate_mode_from_setting(self.prostate_mode.get())
            if prostate_mode is None:
                self.prostate_mode.set(PROSTATE_CLASSIC)
                self.prostate_mode_status.set(
                    "Classic prostate path: arc, threshold and phase settings apply")
            else:
                self.prostate_mode_status.set(
                    f"Primary-style {prostate_mode.value}: return arc, side arc, "
                    "threshold and phase are not used")
            params = MotionParameters(self.minimum_radius.get(), self.speed_threshold.get(),
                                      self.direction_probability.get())
            pf_min, pf_max = self.pulse_frequency_min.get(), self.pulse_frequency_max.get()
            rise_min, rise_max = self.pulse_rise_min.get(), self.pulse_rise_max.get()
            width_min, width_max = self.pulse_width_min.get(), self.pulse_width_max.get()
            pulse_mixer_kwargs = {}
            for axis in PRIMARY_PULSE_AXES:
                mix_pct = min(100.0, max(0.0, float(getattr(self, f"{axis}_mix_percent").get())))
                ratio_var = getattr(self, f"{axis}_ratio")
                ratio_var.set(round(100.0 / max(10.0, mix_pct), 2) if mix_pct > 0 else 10.0)
                pulse_mixer_kwargs[f"{axis}_primary_source"] = getattr(self, f"{axis}_primary_source").get()
                pulse_mixer_kwargs[f"{axis}_primary_invert"] = bool(getattr(self, f"{axis}_primary_invert").get())
                pulse_mixer_kwargs[f"{axis}_secondary_source"] = getattr(self, f"{axis}_secondary_source").get()
                pulse_mixer_kwargs[f"{axis}_secondary_invert"] = bool(getattr(self, f"{axis}_secondary_invert").get())
                pulse_mixer_kwargs[f"{axis}_mix_percent"] = mix_pct

            self.engine.configure(rate_hz=self.rate.get(), lookahead_seconds=self._effective_lookahead(),
                                  volume=self.volume.get(), mode=selected, params=params,
                                  dynamic_volume=self.dynamic_volume.get(),
                                  volume_response_min=self.volume_response_min.get(),
                                  volume_response_max=self.volume_response_max.get(),
                                  frequency_min=self.frequency_min.get(),
                                  frequency_max=self.frequency_max.get(),
                                  volume_rest_level=self.volume_rest_level.get(),
                                  volume_ramp_speed_ratio=self.volume_ratio.get(),
                                  volume_ramp_up_seconds=self.volume_ramp_up.get(),
                                  frequency_ramp_level=self.frequency_ramp_level.get(),
                                  frequency_ramp_speed_ratio=self.frequency_ratio.get(),
                                  pulse_frequency_ratio=self.pulse_frequency_ratio.get(),
                                  pulse_frequency_min=pf_min,
                                  pulse_frequency_max=pf_max,
                                  pulse_rise_ratio=self.pulse_rise_ratio.get(),
                                  pulse_rise_min=rise_min,
                                  pulse_rise_max=rise_max,
                                  pulse_width_ratio=self.pulse_width_ratio.get(),
                                  pulse_width_min=width_min,
                                  pulse_width_max=width_max,
                                  prostate_narrow_ratio=self.prostate_narrow_ratio.get(),
                                  prostate_arc_depth=self.prostate_arc_depth.get(),
                                  prostate_stroke_threshold=self.prostate_threshold.get(),
                                  prostate_volume_multiplier=self.prostate_volume_multiplier.get(),
                                  prostate_rest_level=self.prostate_rest_level.get(),
                                  prostate_phase_degrees=self.prostate_phase_degrees.get(),
                                  prostate_mode=prostate_mode,
                                  prostate_reverse=self.prostate_reverse.get(),
                                  three_phase_invert=self.three_phase_invert.get(),
                                  prostate_stroke_axis=self.prostate_stroke_axis.get(),
                                  prostate_axis_fallback_to_l0=self.prostate_axis_fallback_to_l0.get(),
                                  jitter_enabled=self.jitter_enabled.get(),
                                  jitter_amplitude=self.jitter_amplitude.get(),
                                  jitter_cycle_seconds=self.jitter_cycle_seconds.get(),
                                  speed_linked_variation=self.speed_linked_variation.get(),
                                  variation_full_speed_percent=self.variation_full_speed_percent.get(),
                                  variation_fade_seconds=self.variation_fade_seconds.get(),
                                  spatial_curve=self.four_phase_spatial_curve.get(),
                                  spatial_blend=self.four_phase_spatial_blend.get(),
                                  parameter_curves=self._parameter_curves,
                                  pulse_smoothing_seconds=self.pulse_smoothing_seconds.get(),
                                  volume_idle_seconds=self.volume_idle_seconds.get(),
                                  stroke_reversal_window=self.stroke_reversal_window.get(),
                                  volume_fall_seconds=self.volume_fall_seconds.get(),
                                  frequency_blend_source=self.frequency_blend_source.get(),
                                  pulse_frequency_blend_source=self.pulse_frequency_blend_source.get(),
                                  pulse_rise_blend_source=self.pulse_rise_blend_source.get(),
                                  pulse_width_blend_source=self.pulse_width_blend_source.get(),
                                  **pulse_mixer_kwargs)
            self.engine.configure_envelopes(self._envelope_settings())
            self.engine.configure_modifier(
                enabled=self.modifier_enabled.get(),
                stroke_range=self.modifier_stroke_range.get(),
                position_bias=self.modifier_position_bias.get(),
                smoothing=self.modifier_smoothing.get(),
                transition_seconds=self.modifier_transition_seconds.get())
            self._update_modifier_status()
            self._clear_validation_error()
            self._refresh_director_profile_status()
        except (tk.TclError, ValueError) as exc:
            self._set_validation_error(str(exc))
            if interactive:
                messagebox.showerror("Invalid settings", str(exc))
            return False
        return True

    def _on_top_focus_changed(self, *_args) -> None:
        if hasattr(self, "_top_focus_history"):
            self._top_focus_history.select(self.director_top_focus.get())

    def _on_bottom_focus_changed(self, *_args) -> None:
        if hasattr(self, "_bottom_focus_history"):
            self._bottom_focus_history.select(self.director_bottom_focus.get())
        if hasattr(self, "_bottom_focus_transition"):
            self._bottom_focus_transition.select(
                self.director_bottom_focus.get(), duration=1.0)

    def _focus_history_state(self) -> dict:
        top = self._top_focus_history.snapshot()
        bottom = self._bottom_focus_history.snapshot()
        bottom["strength"] = round(float(self.bottom_focus_strength.get()), 3)
        bottom["alpha_window"] = [round(x, 3) for x in bottom_focus_window(
            self.director_bottom_focus.get())]
        if hasattr(self, "_bottom_focus_transition"):
            bottom["transition"] = self._bottom_focus_transition.snapshot()
        top["strength"] = round(float(self.top_focus_strength.get()), 3)
        top["nominal_ceiling"] = round(float(self.top_focus_nominal_ceiling.get()), 3)
        return {"top": top, "bottom": bottom}

    def _spatial_gain_parameters(self, region: str, config=None) -> tuple[float, float, float, float]:
        if region == "top":
            return ((config.top_spatial_gain_step_percent if config is not None else self.top_spatial_gain_step_percent.get()) / 100.0,
                    (config.top_spatial_gain_min_percent if config is not None else self.top_spatial_gain_min_percent.get()) / 100.0,
                    (config.top_spatial_gain_max_percent if config is not None else self.top_spatial_gain_max_percent.get()) / 100.0,
                    (config.spatial_gain_ramp_percent_per_second if config is not None else self.spatial_gain_ramp_percent_per_second.get()) / 100.0)
        if region == "bottom":
            return ((config.bottom_spatial_gain_step_percent if config is not None else self.bottom_spatial_gain_step_percent.get()) / 100.0,
                    (config.bottom_spatial_gain_min_percent if config is not None else self.bottom_spatial_gain_min_percent.get()) / 100.0,
                    (config.bottom_spatial_gain_max_percent if config is not None else self.bottom_spatial_gain_max_percent.get()) / 100.0,
                    (config.spatial_gain_ramp_percent_per_second if config is not None else self.spatial_gain_ramp_percent_per_second.get()) / 100.0)
        raise ValueError("region must be top or bottom")

    def _change_spatial_gain(self, region: str, action: str) -> dict:
        step, minimum, maximum, ramp = self._spatial_gain_parameters(region)
        ctl = self._top_spatial_gain if region == "top" else self._bottom_spatial_gain
        display = self.top_spatial_gain_display if region == "top" else self.bottom_spatial_gain_display
        if action == "increase":
            ctl.step(+1, step=step, minimum=minimum, maximum=maximum)
        elif action == "decrease":
            ctl.step(-1, step=step, minimum=minimum, maximum=maximum)
        elif action == "restore":
            ctl.restore(minimum=minimum, maximum=maximum)
        else:
            raise ValueError("action must be increase, decrease, or restore")
        display.set(f"{ctl.target * 100:.0f}% target")
        self._save_settings()
        return ctl.snapshot(step=step, minimum=minimum, maximum=maximum,
                            ramp_per_second=ramp)

    TARGETING_PRESETS = {
        "authored": (1.0, 0.0),
        "base_prostate_broad": (0.70, -0.15),
        "base_prostate_focused": (0.50, -0.25),
        "base_prostate_tight": (0.30, -0.35),
        "glans_perineum_broad": (0.70, 0.15),
        "glans_perineum_focused": (0.50, 0.25),
        "glans_perineum_tight": (0.30, 0.35),
    }

    def _apply_targeting_preset(self, preset: str) -> dict:
        if preset not in self.TARGETING_PRESETS:
            raise ValueError("unknown targeting preset")
        stroke_range, bias = self.TARGETING_PRESETS[preset]
        if preset == "authored":
            self.modifier_enabled.set(False)
        else:
            self.modifier_enabled.set(True)
        self.modifier_stroke_range.set(stroke_range)
        self.modifier_position_bias.set(bias)
        if preset != "authored":
            self.modifier_smoothing.set(0.0)
        self.apply_config()
        self._save_settings()
        return {
            "preset": preset,
            "enabled": bool(self.modifier_enabled.get()),
            "stroke_range": round(float(self.modifier_stroke_range.get()), 3),
            "position_bias": round(float(self.modifier_position_bias.get()), 3),
            "transition_seconds": round(float(self.modifier_transition_seconds.get()), 3),
        }

    def _adjust_director_stroke_range(self, action: str) -> dict:
        action = str(action or "").strip().lower()
        current = float(self.modifier_stroke_range.get())
        if action == "narrower":
            target = max(0.30, current - 0.10)
        elif action == "wider":
            target = min(1.50, current + 0.10)
        elif action == "restore":
            target = 1.0
        else:
            raise ValueError("action must be narrower, wider, or restore")
        # Stroke-range changes are intentionally independent of position bias.
        # If another modifier is active, preserve it; otherwise enable only when
        # the requested range differs from authored 1.0.
        self.modifier_stroke_range.set(target)
        if abs(target - 1.0) > 1e-9 or abs(float(self.modifier_position_bias.get())) > 1e-9 or abs(float(self.modifier_smoothing.get())) > 1e-9:
            self.modifier_enabled.set(True)
        elif action == "restore":
            self.modifier_enabled.set(False)
        self.apply_config()
        self._save_settings()
        return {
            "action": action,
            "enabled": bool(self.modifier_enabled.get()),
            "stroke_range": round(float(self.modifier_stroke_range.get()), 3),
            "position_bias": round(float(self.modifier_position_bias.get()), 3),
            "transition_seconds": round(float(self.modifier_transition_seconds.get()), 3),
        }

    def _tempo_energy_band(self) -> str | None:
        snap = self.timeline.snapshot()
        now = snap.get("now") if isinstance(snap, dict) else None
        if isinstance(now, dict):
            band = str(now.get("energy_band") or "").strip().lower()
            return band or None
        return None

    def _start_director_tempo_window(self, scale: float, duration: float) -> dict:
        if scale not in (0.5, 1.0, 2.0):
            raise ValueError("tempo scale must be 0.5, 1.0 or 2.0")
        if scale == 1.0:
            self.modifier_tempo_scale.set(1.0)
            self.restore_tempo()
            return {"scale": 1.0, "duration_seconds": 0.0, "restored_authored_tempo": True,
                    "transition_seconds": round(float(self.modifier_transition_seconds.get()), 3)}
        allowed = (10.0, 15.0, 30.0, 60.0, 90.0, 120.0)
        if duration not in allowed:
            raise ValueError("duration must be one of 10, 15, 30, 60, 90 or 120 seconds")
        media_pos = self.timeline.position_seconds()
        if media_pos is None or not self.timeline.loaded:
            raise ValueError("load and synchronize a funscript timeline before starting a tempo window")
        band = self._tempo_energy_band()
        # Commissioning guard: doubled tempo over an already challenging/testing
        # authored section is intentionally a short challenge.
        if scale == 2.0 and band in ("challenging", "testing") and duration > 15.0:
            raise ValueError(f"2x tempo is limited to 10 or 15 seconds while authored energy is {band}")
        self.modifier_tempo_scale.set(scale)
        self.modifier_tempo_duration_seconds.set(duration)
        self.start_tempo_window()
        return {
            "scale": scale,
            "duration_seconds": duration,
            "energy_band_at_start": band,
            "transition_seconds": round(float(self.modifier_transition_seconds.get()), 3),
        }

    def _director_capabilities(self) -> dict:
        return {
            "api_version": "0.9",
            "commands": {
                "vacuglide": {"endpoint": "/v1/vacuglide", "actions": ["start", "speed", "stop", "script_trial", "timed_pause", "trim", "trim_delta", "follow_script", "follow_mfp", "follow_blend", "follow_manual", "catalog", "load_script", "conducted_manual", "conducted_trim"]},
                "preset": ["Baseline", "A", "B"],
                "rolling_variety": ["on", "off"],
                "neutral": True,
                "stop": {"enabled": True, "effect": "zero output and stop engine until Resume"},
                "motion_mode": {"enabled": True, "modes": [m.value for m in MotionMode], "endpoint": "/v1/motion-mode", "transition_seconds": 2},
                "l0_sync": {"enabled": True, "endpoint": "/v1/l0/sync-trim", "range_ms": [-500, 500],
                            "body": {"trim_ms": "absolute ms", "delta_ms": "relative ms"},
                            "note": "Added to the look-ahead delay: + makes strokes later against the video."},
                "pulse_speed_curve": {"enabled": True, "endpoint": "/v1/pulse/speed-curve",
                                      "body": {"enabled": "bool", "p0_max_hz": "ReStim P0 limit max"},
                                      "note": "Reads P0 as a 0-1 speed: 0 = 0.5 s burst gap, 1 = 5 ms. "
                                              "Best with ReStim 'Use burst gap' ticked."},
                "effects": {"enabled": True, "endpoint": "/v1/effect",
                            "body": {"effect": "heartbeat|breath|caress|tap_tap|shiver",
                                     "duration_seconds": "optional", "bpm": "heartbeat only, 40-120"},
                            "note": "Named body-like gestures played through Director events "
                                    "(Director events must be enabled)."},
                "pulse_texture": {"enabled": True, "endpoint": "/v1/pulse/texture",
                                  "body": {"duty_cycle": "bool", "restless": "off|low|medium|high or 0-100",
                                           "shiver": "true = play the shiver event now"},
                                  "note": "Duty cycle keeps the pulse's on/off proportions at every pulse "
                                          "rate; Restless adds a slow zero-mean pulse-rate wobble and "
                                          "ReStim's per-pulse randomness (P2)."},
                "primary_l0_direction": {"enabled": True, "endpoint": "/v1/primary/l0-direction",
                                         "body": {"reverse_l0": "bool"}, "four_phase_only": True,
                                         "note": "Reverses the 4-phase (E1-E4) primary spatial path for every "
                                                 "spatial model; no effect on a 3-phase primary."},
                "prostate_control": {"enabled": True, "endpoint": "/v1/prostate/control",
                                     "modes": ["classic"] + [f"mode_{i}" for i in range(1, len(MotionMode) + 1)],
                                     "labels": [PROSTATE_CLASSIC] + [m.value for m in MotionMode],
                                     "body": {"prostate_mode": "classic | mode_1-4 | label", "reverse_l0": "bool"},
                                     "note": "Classic = the prostate arc path; Mode 1-4 = Primary-style paths on the "
                                             "Prostate output. reverse_l0 mirrors L0 for the Prostate path only."},
                "passage": {"enabled": True, "endpoint": "/v1/passage/plan",
                            "factor_range": [0, 1], "targets": ["primary", "both"],
                            "clocks": ["elapsed", "media"], "total_seconds": [5, 1200],
                            "ceiling_sequences": True, "sequence_endpoint": "/v1/passage/sequence",
                            "sequence_presets": ["build_release", "tease_return"],
                            "sequence_baseline": self.four_phase_volume_ceiling.get(),
                            "completion": "sequence returns to primary ceiling; legacy plan retains terminal factor", "preview": "/v1/passage/preview"},
                "generated_motion": {
                    "enabled": True,
                    "patterns": list(PATTERNS),
                    "variation": [0, 1],
                    "minimum": [0.0, 0.90],
                    "maximum": [0.10, 1.0],
                    "minimum_travel": 0.10,
                    "stroke_duration_ms": [125, 3000],
                    "transition_seconds": [1, 15],
                    "duration_seconds": [30, 600],
                    "default_source": "authored_tcode",
                    "status": "Vector validates plans and deterministically generates fixed-cadence L0; raw samples are never accepted from Director.",
                },
                "modifier": {
                    "targeting_presets": list(self.TARGETING_PRESETS.keys()),
                    "stroke_range_actions": ["narrower", "wider", "restore"],
                    "stroke_range_step": 0.10,
                    "tempo_scales": [0.5, 1.0, 2.0],
                    "tempo_durations_seconds": [10, 15, 30, 60, 90, 120],
                    "high_energy_2x_limit_seconds": 15,
                    "transition_seconds": round(float(self.modifier_transition_seconds.get()), 3),
                    "note": "Vector owns bounded deterministic maths; Director chooses semantic preset and time window.",
                },
                "semantic": {
                    "tempo": {"scales": [0.5, 1.0, 2.0],
                              "endpoint": "/v1/semantic/tempo",
                              "duration_seconds": [10, 15, 30, 60, 90, 120],
                              "restore_scale": 1.0,
                              "note": "1x restores tempo only; other modifiers are retained. Temporary changes require a synchronized timeline."},
                    "texture": {
                        "all_labels": list(self.TEXTURE_PROFILE_NAMES),
                        "available": [name for name in self.TEXTURE_PROFILE_NAMES
                                      if name in self._director_texture_profiles],
                        "conducted_available": [name for name, profile in self._director_texture_profiles.items()
                                                if all(key not in profile or profile[key] == getattr(self, key).get()
                                                       for key in ("motion_rising_volume_multiplier",
                                                                   "motion_falling_volume_multiplier"))],
                    },
                    "primary_spatial": list(self.PRIMARY_SPATIAL_NAMES.keys()),
                    "custom_spatial_profiles": [
                        {"name": name, "description": profile["description"]}
                        for name, profile in sorted(self._custom_profiles.items())],
                    "secondary_spatial": list(self.SECONDARY_SPATIAL_NAMES.keys()),
                    "variation": {
                        "all_labels": list(self.VARIATION_PROFILE_NAMES),
                        "available": [name for name in self.VARIATION_PROFILE_NAMES
                                      if name in self._director_variation_profiles],
                    },
                    "top_focus": {
                        "all_labels": list(self.TOP_FOCUS_PROFILE_NAMES),
                        "available": list(self.TOP_FOCUS_PROFILE_NAMES),
                        "implementation": "E1-E4 neutral-centred weighting with nominal headroom",
                        "anatomy": {
                            "E1": "glans",
                            "E2": "shaft",
                            "E3": "lower shaft",
                            "E4": "root",
                        },
                    },
                    "bottom_focus": {
                        "all_labels": list(self.BOTTOM_FOCUS_PROFILE_NAMES),
                        "available": list(self.BOTTOM_FOCUS_PROFILE_NAMES),
                        "implementation": "secondary Alpha excursion window / dwell bias",
                        "anatomy": {
                            "A": "prostate",
                            "B": "anus",
                            "C": "testicles/perineum",
                        },
                    },
                    "symphony_mix": {
                        "all_labels": list(self.SYMPHONY_MIX_PROFILE_NAMES),
                        "available": [name for name in self.SYMPHONY_MIX_PROFILE_NAMES
                                      if name in self._director_symphony_mix_profiles],
                        "endpoint": "/v1/semantic/symphony-mix",
                    },
                    "l0_shaping": {
                        "endpoint": "/v1/semantic/l0-shaping",
                        "modes": [{"key": SHAPING_KEY_BY_MODE[m], "label": m,
                                   "description": SHAPING_DESCRIPTIONS[m]} for m in SHAPING_MODES],
                        "strength_percent": [0, 100],
                        "strength_presets": dict(SHAPING_STRENGTH_PRESETS),
                        "body": {"l0_shaping": "mode key or label", "strength_percent": "0-100",
                                 "strength": "gentle | medium | strong"},
                        "implementation": "Smooths the live MFP L0 stream before speed, reversal and rest "
                                          "detection; never changes levels. as_written = off.",
                    },
                    "prostate_harmony": {
                        "all_labels": list(HARMONY_LABELS),
                        "available": list(HARMONY_LABELS),
                        "endpoint": "/v1/semantic/prostate-harmony",
                        "implementation": "Prostate C0/P0/P3/P1 follow Primary's in a set relationship; "
                                          "Unison = same as Primary",
                    },
                },
            },
            "timeline": {
                "enabled": True,
                "read_only": True,
                "clock_sources": [FunscriptTimeline.CLOCK_MFP, FunscriptTimeline.CLOCK_MANUAL],
                "horizons_seconds": [1, 10, 30],
                "status": "full-funscript lookahead; MFP pattern-sync or internal manual preview clock",
            },
            "custom_events": {
                "enabled": bool(self.director_events_enabled.get()),
                "endpoint": "/v1/event/trigger",
                "cancel_endpoint": "/v1/event/cancel",
                "duration_seconds": {
                    "minimum": self.DIRECTOR_EVENT_MIN_SECONDS,
                    "maximum": self.DIRECTOR_EVENT_MAX_SECONDS,
                },
                "available": [
                    {
                        "id": event_id,
                        "label": details[0],
                        "description": details[1],
                        "default_duration_seconds": details[2],
                    }
                    for event_id, details in self.DIRECTOR_EVENT_CATALOG.items()
                ],
                "status": "operator opt-in; named recipes and duration bounds are enforced by Vector",
            },
            "spatial_focus_note": "For best effect, ensure electrode strength is properly calibrated in ReStim for the active electrode configuration.",
            "signal_authority": {
                "axis_control": {
                    "enabled": True,
                    "status": "bounded generated-motion plans only; direct raw-axis authority remains unavailable",
                },
                "spatial_gain": {
                    "enabled": True,
                    "top": {
                        "actions": ["increase", "decrease", "restore"],
                        "step_percent": round(self.top_spatial_gain_step_percent.get(), 1),
                        "minimum_percent": round(self.top_spatial_gain_min_percent.get(), 1),
                        "maximum_percent": round(self.top_spatial_gain_max_percent.get(), 1),
                    },
                    "bottom": {
                        "actions": ["increase", "decrease", "restore"],
                        "step_percent": round(self.bottom_spatial_gain_step_percent.get(), 1),
                        "minimum_percent": round(self.bottom_spatial_gain_min_percent.get(), 1),
                        "maximum_percent": round(self.bottom_spatial_gain_max_percent.get(), 1),
                    },
                    "ramp_percent_per_second": round(self.spatial_gain_ramp_percent_per_second.get(), 1),
                    "status": "bounded Vector-owned final V0 overlay; anatomical focus location is preserved",
                },
            },
        }

    def _director_controller_state(self) -> dict:
        snapshot = dict(self._controller_snapshot)
        snapshot.update({
            "ok": True,
            "sequence": self._controller_state_sequence,
            "source": "windows_xinput",
            "ptt_policy": "LB alone; LB+D-pad remains a Vector control gesture",
        })
        return snapshot

    def _held_state(self, now: float) -> list:
        return [{"event": h["event"], "waited_seconds": round(now - h["held_at"], 1),
                 "gives_up_in_seconds": round(max(0.0, h["deadline"] - now), 1)}
                for h in getattr(self, "_held_effects", [])]

    def _director_event_state(self) -> dict:
        now = time.monotonic()
        active = self.event_engine.active_trigger_names(now)
        recent = []
        for entry in reversed(self._director_event_history):
            age = max(0.0, now - float(entry["started_at"]))
            recent.append({
                "event": entry["event"],
                "duration_seconds": entry["duration_seconds"],
                "age_seconds": round(age, 3),
                "active": (entry["event"] in active and age < float(entry["duration_seconds"])
                           and not entry.get("dropped")),
                **({"dropped": entry["dropped"]} if entry.get("dropped") else {}),
            })
        return {
            "enabled": bool(self.director_events_enabled.get()),
            "active": active,
            "pending_count": self.event_engine.pending_trigger_count,
            "held": self._held_state(now),
            "recent": recent[:6],
        }

    def _director_state(self) -> dict:
        diag = self.engine.diagnostics()
        live_axes = sorted(self.axis_router.live_axes())
        routing = ("AUTO AUTHORED RESTIM"
                   if self.authored_routing_mode.get() == "Auto authored ReStim set"
                   and self.axis_router.auto_authored_active(time.monotonic())
                   else "VECTOR GENERATION")
        preset_label = None
        if self._preset_active in ("A", "B"):
            preset_label = self.preset_a_name.get() if self._preset_active == "A" else self.preset_b_name.get()
        elif self._preset_active == "Baseline":
            preset_label = "Baseline"
        control = self.engine.control_state()
        mfp_receiving = self.mfp_status.get().startswith(("Receiving", "MFP Receiving"))
        return {
            "ok": True,
            "vector_version": __version__,
            "pressure_control": self.pressure_control.snapshot(),
            "pawprints": self.pawprints.snapshot() if hasattr(self, "pawprints") else None,
            "motion_control": self.motion_control.snapshot() if hasattr(self, "motion_control") else None,
            "restim_sensors": self.restim_sensors.snapshot() if hasattr(self, "restim_sensors") else None,
            "movement_conductor": self.movement_conductor.tick() if hasattr(self, "movement_conductor") else None,
            "vacuglide": self.vacuglide_control.director_state(),
            "running": control["engine_state"] == "Running" and control["output_enabled"],
            "engine_state": control["engine_state"],
            "input_state": "Receiving" if mfp_receiving else "Idle",
            "output_enabled": control["output_enabled"],
            "mfp": {
                "receiving": mfp_receiving,
                "routing_mode": routing,
                "live_axes": live_axes,
            },
            "motion_mode": {"requested": self.engine.mode.value,
                            "prostate": (self.engine.prostate_mode.value
                                         if self.engine.prostate_mode is not None
                                         else PROSTATE_CLASSIC), "applied": self.output_composer.applied_motion_mode,
                            "stroke_range":self.engine.range_preservation_snapshot(),
                            "timing_variation":self.engine.timing_variation_snapshot()},
            "prostate_control": self._prostate_control_state(),
            "primary_l0_direction": self._primary_l0_direction_state(),
            "pulse_speed_curve": self._pulse_speed_curve_state(),
            "pulse_texture": self._pulse_texture_state(),
            "effects": self._effects_state(),
            "passage": self.passage.snapshot(),
            "motion_source": self.generated_motion.snapshot(),
            "restim": {
                "primary_connected": self.restim.connected,
                "prostate_connected": self.prostate_restim.connected,
            },
            "preset": {
                "active": self._preset_active,
                "name": preset_label,
                "status": self.preset_status.get(),
            },
            "rolling_variety": {
                "enabled": self.variety_enabled.get(),
                "status": self.variety_status.get(),
                "depth": round(float(diag.variation_depth), 4),
            },
            "signal": self.engine.director_signal_snapshot(),
            "motion": {
                "l0": round(float(diag.output_l0), 4),
                "speed_percent": round(float(diag.speed_percent), 2),
                "alpha": round(float(diag.alpha), 4),
                "beta": round(float(diag.beta), 4),
                "stroke_progress": round(float(diag.stroke_progress), 4),
                "reversal_distance_seconds": (None if not math.isfinite(diag.reversal_distance_seconds)
                                                else round(float(diag.reversal_distance_seconds), 3)),
            },
            "future": self.engine.director_forecast(),
            "timeline": self._timeline_or_lookahead_snapshot(),
            "timeline_events": self._timeline_events_state(),
            "activity_rules": self._activity_rules_state_for_director(),
            "orchestra": (
                self._event_plan.orchestra_cue(self.timeline.position_seconds())
                if getattr(self, "_event_plan", None) is not None
                else {"available": False}
            ),
            "custom_events": self._director_event_state(),
            "semantic": {
                "texture": self._active_director_profile("texture"),
                "primary_spatial": {
                    "id": self._primary_spatial_choice(),
                    "label": self.PRIMARY_SPATIAL_NAMES[self._primary_spatial_choice()],
                    "custom_profile": self.active_custom_profile(),
                },
                "secondary_spatial": {
                    "id": "bottom_focus",
                    "label": self.SECONDARY_SPATIAL_NAMES["bottom_focus"],
                },
                "variation": self._active_director_profile("variation"),
                "top_focus": self.director_top_focus.get(),
                "bottom_focus": self.director_bottom_focus.get(),
                "symphony_mix": self._active_director_profile("symphony_mix"),
                "prostate_harmony": resolve_harmony(self.prostate_harmony_style.get()).label,
                "split_stroke": {
                    "enabled": bool(self.split_stroke_enabled.get()),
                    "split": round(float(self.split_stroke_point.get()), 2),
                    "crossfade": round(float(self.split_stroke_crossfade.get()), 2),
                    "invert_boxes": bool(self.split_stroke_invert.get()),
                    "idle_floor": round(float(self.split_stroke_idle_floor.get()), 2),
                },
                "l0_shaping": self._l0_shaping_state(),
                "l0_sync": self._l0_sync_state(),
                "anatomy_map": {
                    "top": {"E1": "glans", "E2": "shaft", "E3": "lower shaft", "E4": "root"},
                    "bottom": {"A": "prostate", "B": "anus", "C": "testicles/perineum"},
                },
                "focus_engine": {
                    "top_nominal_ceiling": round(float(self.top_focus_nominal_ceiling.get()), 3),
                    "top_strength": round(float(self.top_focus_strength.get()), 3),
                    "top_weights": [round(x, 3) for x in top_focus_weights(
                        self.director_top_focus.get(), diag.output_l0, self.top_focus_strength.get())],
                    "bottom_strength": round(float(self.bottom_focus_strength.get()), 3),
                    "bottom_alpha_window": [round(x, 3) for x in bottom_focus_window(
                        self.director_bottom_focus.get())],
                },
            },
            "modifier": {
                "enabled": bool(self.modifier_enabled.get()),
                "stroke_range": round(float(self.modifier_stroke_range.get()), 3),
                "position_bias": round(float(self.modifier_position_bias.get()), 3),
                "smoothing": round(float(self.modifier_smoothing.get()), 3),
                "transition_seconds": round(float(self.modifier_transition_seconds.get()), 3),
                "tempo_scale": round(float(self.tempo.scale), 3),
                "tempo_status": self.modifier_tempo_status.get(),
            },
            "focus_history": self._focus_history_state(),
            "level_band": self.gwendolyn_band.state(),
            "spatial_gain": {
                "top": self._top_spatial_gain.snapshot(
                    step=self._spatial_gain_parameters("top")[0],
                    minimum=self._spatial_gain_parameters("top")[1],
                    maximum=self._spatial_gain_parameters("top")[2],
                    ramp_per_second=self._spatial_gain_parameters("top")[3]),
                "bottom": self._bottom_spatial_gain.snapshot(
                    step=self._spatial_gain_parameters("bottom")[0],
                    minimum=self._spatial_gain_parameters("bottom")[1],
                    maximum=self._spatial_gain_parameters("bottom")[2],
                    ramp_per_second=self._spatial_gain_parameters("bottom")[3]),
            },
            "controller": self._director_controller_state(),
            "capabilities": self._director_capabilities(),
        }

    EFFECTS = ("heartbeat", "breath", "caress", "tap_tap", "shiver")
    HEARTBEAT_BPM_RANGE = (40.0, 120.0)
    # 2026-12-15: the rest of event_definitions.yml, for the tablet's "More library events" drawer only. The
    # curated DIRECTOR_EVENT_CATALOG (Director, Gwendolyn, /v1/event/trigger) is unchanged. Library recipes
    # play at their own strengths (no curated overrides), capped to the Director 2-60 s window.
    LIBRARY_EVENT_EXCLUDED = frozenset({"test_slaps"})
    LIBRARY_EVENT_GROUPS = ("MCB", "Clutch", "CH", "4-Phase / Extract", "Classic")

    @staticmethod
    def _library_event_group(name: str) -> tuple[str, str]:
        """(family, button label) for a library recipe name."""
        def human(text: str) -> str:
            text = text.replace("_", " ").replace("-", " ").strip()
            return text[:1].upper() + text[1:]
        if name.startswith("mcb_extract") or name == "corrupt_4p":
            label = name[4:] if name.startswith("mcb_") else name
            return "4-Phase / Extract", human(label.replace("4p", "4-phase"))
        for prefix, family in (("mcb_", "MCB"), ("clutch_", "Clutch"), ("CH_", "CH")):
            if name.startswith(prefix):
                return family, human(name[len(prefix):])
        return "Classic", human(name)

    def _library_events_catalog(self) -> dict:
        """{name: (family, label, default_seconds)} for every playable recipe outside the curated sets."""
        definitions = self.event_engine.definitions
        if not definitions:
            try:
                self.event_engine.reload_definitions()
            except EventError:
                return {}
            definitions = self.event_engine.definitions
        curated = set(self.EFFECTS) | set(self.DIRECTOR_EVENT_CATALOG)
        low, high = self.DIRECTOR_EVENT_MIN_SECONDS, self.DIRECTOR_EVENT_MAX_SECONDS
        out = {}
        for name, definition in definitions.items():
            if name in curated or name in self.LIBRARY_EVENT_EXCLUDED or not isinstance(definition, dict):
                continue
            steps = definition.get("steps")
            if not isinstance(steps, list) or not steps:   # placeholders such as CH_normal
                continue
            try:
                seconds = float((definition.get("default_params") or {}).get("duration_ms", 15000)) / 1000.0
            except (TypeError, ValueError):
                seconds = 15.0
            family, label = self._library_event_group(name)
            out[name] = (family, label, round(min(high, max(low, seconds)), 1))
        return out

    def _library_groups_state(self) -> list:
        catalog = self._library_events_catalog()
        groups = []
        for family in self.LIBRARY_EVENT_GROUPS:
            items = [{"effect": name, "label": label, "default_seconds": seconds}
                     for name, (fam, label, seconds) in catalog.items() if fam == family]
            if items:
                groups.append({"group": family, "items": sorted(items, key=lambda item: item["label"].lower())})
        return groups

    def _effects_state(self) -> dict:
        catalog = self.DIRECTOR_EVENT_CATALOG
        effect_set = set(self.EFFECTS)
        return {
            "enabled": True,      # v107: tablet effects work without the Director checkbox
            "director_enabled": bool(self.director_events_enabled.get()),
            "options": [
                {"effect": name, "label": catalog[name][0], "default_seconds": catalog[name][2]}
                for name in self.EFFECTS if name in catalog
            ],
            "events": [
                {"effect": name, "label": details[0], "default_seconds": details[2]}
                for name, details in catalog.items() if name not in effect_set
            ],
            "active": self.event_engine.active_trigger_names(time.monotonic()),
            "held": [h["event"] for h in getattr(self, "_held_effects", [])],
            "heartbeat_bpm_range": list(self.HEARTBEAT_BPM_RANGE),
            "library_groups": self._library_groups_state(),
        }

    def _timeline_events_state(self) -> dict:
        pos_s = self.timeline.position_seconds()
        media_ms = None if pos_s is None else int(round(pos_s * 1000.0))
        source = self.event_engine.loaded.source_path or ""
        next_s, next_name = self.event_engine.next_event_in_seconds(media_ms)
        return {
            "enabled": bool(self.timeline_events_enabled.get()),
            "loaded": bool(source),
            "file": os.path.basename(source) if source else "",
            "event_count": self.event_engine.event_count,
            "step_count": self.event_engine.step_count,
            "active": self.event_engine.active_event_names(media_ms),
            "next_event_in_seconds": next_s,
            "next_event_name": next_name,
        }

    def _set_timeline_events(self, body: dict) -> tuple[int, dict]:
        body = body if isinstance(body, dict) else {}
        raw = body.get("enabled")
        if isinstance(raw, bool):
            val = raw
        elif isinstance(raw, str) and raw.strip().lower() in ("on", "true", "1", "off", "false", "0"):
            val = raw.strip().lower() in ("on", "true", "1")
        else:
            return 400, {"ok": False, "error": "enabled must be a boolean or on/off"}
        self.timeline_events_enabled.set(val)
        self._publish_output_config()
        self._save_settings()
        return 200, {"ok": True, "timeline_events": self._timeline_events_state()}

    def _play_effect(self, body: dict) -> tuple[int, dict]:
        """POST /v1/effect {"effect": name, "duration_seconds": n (optional), "bpm": n (heartbeat)}."""
        body = body if isinstance(body, dict) else {}
        raw = str(body.get("effect", "")).strip()
        effect = raw.lower().replace("-", "_")
        library = self._library_events_catalog()
        if effect not in self.EFFECTS and effect not in self.DIRECTOR_EVENT_CATALOG:
            if raw in library:            # library names keep their own case and dashes (CH_edge, slow-stroke)
                effect = raw
            else:
                effect = next((name for name in library if name.lower() == raw.lower()), "")
            if not effect:
                return 400, {"ok": False, "error": "effect must be one of " + ", ".join(self.EFFECTS)
                             + " or a library event"}
        request = {"event": effect}
        if body.get("when_resting") == "play":
            request["when_resting"] = "play"
        if "duration_seconds" in body:
            request["duration_seconds"] = body["duration_seconds"]
        extra = {}
        if "bpm" in body:
            if effect != "heartbeat":
                return 400, {"ok": False, "error": "bpm is only for heartbeat"}
            try:
                bpm = float(body["bpm"])
            except (TypeError, ValueError):
                return 400, {"ok": False, "error": "bpm must be a number"}
            if bpm != bpm:
                return 400, {"ok": False, "error": "bpm must be a number"}
            low, high = self.HEARTBEAT_BPM_RANGE
            extra["beat_hz"] = min(high, max(low, bpm)) / 60.0
        return self._trigger_director_event(request, extra_params=extra, manual=True,
                                            library=effect if effect in library else None)

    def _trigger_director_event(self, body: dict, extra_params: dict | None = None,
                                library: str | None = None, manual: bool = False) -> tuple[int, dict]:
        """Curated events only, unless _play_effect names one library recipe (the tablet's drawer).

        manual: a person pressed it (tablet /v1/effect).  v107: manual effects work without the Director
        checkbox, and in a rest with no movement coming (or nothing known) they play at once on a raised
        floor instead of waiting or being declined."""
        if not manual and not self.director_events_enabled.get():
            return 409, {"ok": False, "error": "Director custom events are disabled in Vector"}
        event_id = str(body.get("event", "")).strip()
        if event_id in self.DIRECTOR_EVENT_CATALOG:
            default_duration = self.DIRECTOR_EVENT_CATALOG[event_id][2]
        elif library is not None and event_id == library:
            entry = self._library_events_catalog().get(event_id)
            if entry is None:
                return 400, {"ok": False, "error": "event is not in the library"}
            default_duration = entry[2]
        else:
            return 400, {"ok": False, "error": "event is not in the curated catalogue"}
        try:
            duration = float(body.get("duration_seconds", default_duration))
        except (TypeError, ValueError):
            return 400, {"ok": False, "error": "duration_seconds must be a number"}
        if not self.DIRECTOR_EVENT_MIN_SECONDS <= duration <= self.DIRECTOR_EVENT_MAX_SECONDS:
            return 400, {
                "ok": False,
                "error": (f"duration_seconds must be between {self.DIRECTOR_EVENT_MIN_SECONDS:g} "
                          f"and {self.DIRECTOR_EVENT_MAX_SECONDS:g}"),
            }
        now = time.monotonic()
        params = dict(self.DIRECTOR_EVENT_PARAM_OVERRIDES.get(event_id, {}))
        params.update(extra_params or {})
        params["duration_ms"] = int(round(duration * 1000.0))
        if self._effect_resting():
            # 2026-12-15: during a rest period the volume sits at its rest floor and an effect is
            # hardly felt.  Hold it for the script's next movement, or decline if the lookahead
            # (locked timeline or MFP lookahead axis) shows none coming soon.  v107: a person's press,
            # or when_resting=play, plays now with the rest floor lifted for the effect's length.
            if body.get("when_resting") == "play":
                return self._start_director_event(event_id, params, duration, now, lift=True)
            source = self._lookahead_source()
            starts_in = None if source is None else source.seconds_until_active(self.EFFECT_HOLD_SECONDS)
            if starts_in is None and manual:
                return self._start_director_event(event_id, params, duration, now, lift=True)
            if starts_in is None and source is not None:
                return 409, {"ok": False, "resting": True, "event": event_id,
                             "error": (f"rest period: the script stays resting for at least "
                                       f"{self.EFFECT_HOLD_SECONDS:g} s, so the effect would hardly be felt")}
            self._held_effects = [h for h in getattr(self, "_held_effects", []) if h["event"] != event_id]
            self._held_effects.append({"event": event_id, "params": params, "duration_seconds": round(duration, 3),
                                       "held_at": now, "deadline": now + self.EFFECT_HOLD_SECONDS})
            return 202, {"ok": True, "accepted": True, "held": True, "event": event_id,
                         "duration_seconds": round(duration, 3), "reason": "rest period",
                         "starts_in_seconds": starts_in, "max_wait_seconds": self.EFFECT_HOLD_SECONDS}
        return self._start_director_event(event_id, params, duration, now)

    def _start_director_event(self, event_id: str, params: dict, duration: float, now: float,
                              lift: bool = False) -> tuple[int, dict]:
        start_at = now
        if lift:
            # v107: lift the rest floor for the effect's length.  Output leaves the engine its look-ahead
            # later than it is calculated, so the effect starts that much later to land on the lifted level.
            delay = float(getattr(self.engine, "lookahead_seconds", 0.0) or 0.0)
            start_at = now + delay
            self.engine.lift_rest_volume(now + duration)
        if not self.event_engine.schedule_trigger(event_id, params, start_at):
            return 500, {"ok": False, "error": "event recipe could not be expanded"}
        entry = {"event": event_id, "started_at": start_at,
                 "duration_seconds": round(duration, 3)}
        if lift:
            entry["lifted"] = True
        self._director_event_history.append(entry)
        return 202, {"ok": True, "accepted": True, **entry}

    def _release_held_effects(self) -> None:
        """Start a held effect once the script moves again; drop it after EFFECT_HOLD_SECONDS."""
        if not getattr(self, "_held_effects", None):
            return
        now = time.monotonic()
        resting = self._effect_resting()
        keep = []
        for held in self._held_effects:
            if not resting:
                self._start_director_event(held["event"], held["params"], held["duration_seconds"], now)
            elif now >= held["deadline"]:
                self._director_event_history.append({
                    "event": held["event"], "started_at": held["held_at"],
                    "duration_seconds": held["duration_seconds"], "dropped": "still resting"})
            else:
                keep.append(held)
        self._held_effects = keep

    def _activity_rules_state_for_director(self) -> dict:
        state = self.activity_rules_engine.status_dict()
        state["enabled"] = bool(self.activity_rules_enabled.get())
        plan = getattr(self, "_event_plan", None)
        if plan is not None:
            arc_cue = plan.narration_arc_cue(self.timeline.position_seconds())
            if arc_cue:
                base = str(state.get("narration_cue") or "").strip()
                state["narration_cue"] = f"{base} {arc_cue}".strip() if base else arc_cue
        return state

    def _timeline_or_lookahead_snapshot(self) -> dict:
        """A locked funscript wins; otherwise a verified MFP lookahead axis stands in (v107)."""
        snap = self.timeline.snapshot()
        plan = getattr(self, "_event_plan", None)
        if snap.get("loaded") and plan is not None:
            snap = {
                **snap,
                "script_analysis": plan.script_analysis(
                    snap.get("position_seconds"),
                    clock_basis=str(snap.get("clock_source") or "timeline"),
                ),
            }
        if snap.get("synced"):
            return snap
        lookahead = getattr(self, "mfp_lookahead", None)
        ahead = lookahead.snapshot() if lookahead is not None else None
        return ahead if ahead is not None else snap

    def _mfp_lookahead_axis_changed(self, *_args) -> None:
        self.mfp_lookahead.set_axis(self.mfp_lookahead_axis.get())
        self._save_settings()

    def _lookahead_source(self):
        """What can see ahead: a locked funscript timeline, else a verified MFP lookahead axis, else None."""
        timeline = getattr(self, "timeline", None)
        if timeline is not None and timeline.position_seconds() is not None:
            return timeline
        lookahead = getattr(self, "mfp_lookahead", None)
        if lookahead is not None and lookahead.verified():
            return lookahead
        return None

    def _effect_resting(self) -> bool:
        engine = getattr(self, "engine", None)
        return bool(engine is not None and getattr(self, "timeline", None) is not None
                    and engine.volume_resting())

    def _clear_effects(self) -> None:
        self._held_effects = []
        self.event_engine.clear_triggers()
        engine = getattr(self, "engine", None)
        if engine is not None and hasattr(engine, "cancel_rest_lift"):
            engine.cancel_rest_lift()

    def _drain_director_requests(self) -> None:
        while True:
            try:
                request = self.director_bridge.get_nowait()
            except queue.Empty:
                return
            if request.method == "POST" and request.expired.is_set():
                continue
            if request.path == "/v1/vacuglide":
                if request.method == "GET":
                    request.status, request.response = 200, {"ok": True, **self.vacuglide_control.director_state()}
                    request.completed.set()
                elif not request.expired.is_set():
                    try:
                        future = self.vacuglide_control.director_command(request.body.get("action"),
                                                        request.body.get("speed_percent"),
                                                        script_id=request.body.get("script_id"),
                                                        expected_revision=request.body.get("expected_revision"))
                    except ValueError as exc:
                        request.status, request.response = 409, {"ok": False, "error": str(exc)}
                        request.completed.set()
                    else:
                        future.add_done_callback(lambda job, req=request: self._complete_vacuglide(req, job))
                continue
            try:
                if request.method == "GET" and request.path == "/v1/state":
                    request.status, request.response = 200, self._director_state()
                elif request.method == "GET" and request.path == "/v1/remote/state":
                    request.status, request.response = 200, self._remote_state()
                elif request.method == "POST" and request.path == "/v1/remote/levels":
                    request.status, request.response = self._remote_levels(request.body)
                elif request.method == "GET" and request.path == "/v1/controller":
                    request.status, request.response = 200, self._director_controller_state()
                elif request.method == "GET" and request.path == "/v1/capabilities":
                    request.status, request.response = 200, {"ok": True, **self._director_capabilities()}
                elif request.method == "GET" and request.path.startswith("/v1/signal-quality"):
                    request.status, request.response = 200, self._signal_quality_snapshot(request.path)
                elif request.method == "POST" and request.path == "/v1/pressure/config":
                    request.status, request.response = self._pressure_config_update(request.body)
                elif request.method == "POST" and request.path == "/v1/pressure/connect":
                    try:
                        self.pressure_control.sensor.connect()
                        request.status, request.response = 200, {"ok": True, "sensor": self.pressure_control.sensor.snapshot()}
                    except Exception as exc:
                        request.status, request.response = 500, {"ok": False, "error": str(exc)}
                elif request.method == "POST" and request.path == "/v1/semantic/civet-mode":
                    try:
                        body = request.body or {}
                        if "auto_mode" in body or "denial_arc" in body:
                            self.pressure_control.set_auto_mode(
                                enabled=body.get("auto_mode"),
                                denial_arc=body.get("denial_arc"),
                            )
                        mode = str(body.get("mode") or body.get("civet_mode") or "").strip()
                        chosen = self.pressure_control.civet_mode
                        if mode:
                            chosen = self.pressure_control.set_volume_preset(
                                mode, reanchor=bool(body.get("reanchor", True))
                            )
                        request.status, request.response = 200, {
                            "ok": True,
                            "civet_mode": chosen,
                            "pressure_control": self.pressure_control.snapshot(),
                        }
                    except Exception as exc:
                        request.status, request.response = 400, {"ok": False, "error": str(exc)}
                elif request.method == "POST" and request.path == "/v1/semantic/pawprints-mode":
                    try:
                        body = request.body or {}
                        mode = str(body.get("mode") or body.get("motion_mode") or "").strip()
                        if not mode:
                            raise ValueError("Missing 'mode' (reward_motion, punish_motion, or neutral)")
                        res = self.motion_control.set_motion_mode(mode)
                        if body.get("enable") is True and not self.motion_control.enabled:
                            self.motion_control.configure(
                                self.motion_control.settings,
                                True,
                                self.motion_control.stroke_enabled,
                                self.motion_control.glide_enabled,
                            )
                            self.motion_control.save()
                        request.status, request.response = 200, {
                            "ok": True,
                            **res,
                            "motion_control": self.motion_control.snapshot(),
                        }
                    except Exception as exc:
                        request.status, request.response = 400, {"ok": False, "error": str(exc)}
                elif request.method == "POST" and request.path == "/v1/pawprints/connect":
                    try:
                        self.pawprints.sensor.connect()
                        request.status, request.response = 200, {"ok": True, "pawprints": self.pawprints.snapshot()}
                    except Exception as exc:
                        request.status, request.response = 500, {"ok": False, "error": str(exc)}
                elif request.method == "POST" and request.path == "/v1/pawprints/arm":
                    try:
                        mc = self.motion_control
                        mc.configure(mc.settings, True, mc.stroke_enabled, mc.glide_enabled)
                        mc.save()
                        request.status, request.response = 200, {
                            "ok": True,
                            "drive_mode": mc.settings.get("drive_mode", "movement"),
                            "motion_mode": getattr(mc, "motion_mode", "neutral"),
                            "motion_control": mc.snapshot(),
                        }
                    except Exception as exc:
                        request.status, request.response = 400, {"ok": False, "error": str(exc)}
                elif request.method == "POST" and request.path == "/v1/preset":
                    preset = str(request.body.get("preset", "")).strip()
                    if preset not in ("Baseline", "A", "B"):
                        request.status = 400
                        request.response = {"ok": False, "error": "preset must be Baseline, A, or B"}
                    elif preset in ("A", "B") and preset not in self._preset_slots:
                        request.status = 409
                        request.response = {"ok": False, "error": f"Preset {preset} is empty"}
                    else:
                        self._apply_preset(preset)
                        request.status = 202
                        request.response = {"ok": True, "accepted": True, "preset": preset,
                                            "state": "transitioning"}
                elif request.method == "POST" and request.path == "/v1/rolling-variety":
                    enabled = request.body.get("enabled")
                    if not isinstance(enabled, bool):
                        request.status = 400
                        request.response = {"ok": False, "error": "enabled must be true or false"}
                    else:
                        self.variety_enabled.set(enabled)
                        self._variety_toggle()
                        self.apply_config()
                        request.status = 200
                        request.response = {"ok": True, "enabled": enabled}
                elif request.method == "POST" and request.path == "/v1/primary/l0-direction":
                    request.status, request.response = self._set_primary_l0_direction(request.body)
                elif request.method == "POST" and request.path == "/v1/pulse/speed-curve":
                    request.status, request.response = self._set_pulse_speed_curve(request.body)
                elif request.method == "POST" and request.path == "/v1/effect":
                    request.status, request.response = self._play_effect(request.body)
                elif request.method == "POST" and request.path == "/v1/effect/cancel":
                    self._clear_effects()
                    request.status = 200
                    request.response = {"ok": True, "state": "effects cancelled"}
                elif request.method == "POST" and request.path == "/v1/timeline-events":
                    request.status, request.response = self._set_timeline_events(request.body)
                elif request.method == "POST" and request.path == "/v1/pulse/texture":
                    request.status, request.response = self._set_pulse_texture(request.body)
                elif request.method == "POST" and request.path == "/v1/prostate/control":
                    request.status, request.response = self._set_prostate_control(request.body)
                elif request.method == "POST" and request.path == "/v1/motion-mode":
                    selected = MotionMode(request.body.get("mode"))
                    self.engine.set_motion_mode(selected)
                    self.mode.set(selected.value)
                    self.apply_config()
                    request.status, request.response = 200, {"ok": True, "requested_mode": selected.value,
                        "note": "Queued samples finish first; then spatial position blends over two seconds. Volume settings retained."}
                elif request.method == "POST" and request.path.startswith("/v1/passage/"):
                    action = request.path.rsplit("/", 1)[-1]
                    if action in ("sequence", "sequence-preview"):
                        plan = SequencePlan.validated(request.body, self.four_phase_volume_ceiling.get())
                        if action == "sequence-preview":
                            state = {"preview": plan.preview(), "baseline": plan.baseline, "duration_seconds": plan.duration}
                        else:
                            control = self.engine.control_state()
                            if control["engine_state"] != "Running" or not control["output_enabled"]:
                                raise ValueError("Start Vector manually before applying a sequence")
                            state = {"passage": self.passage.apply(plan)}
                    elif action in ("plan", "preview"):
                        plan = PassagePlan.validated(request.body)
                        if action == "preview":
                            state = {"preview": plan.preview(), "duration_seconds": plan.duration}
                        else:
                            control = self.engine.control_state()
                            if control["engine_state"] != "Running" or not control["output_enabled"]:
                                raise ValueError("Start Vector manually before applying a passage")
                            state = {"passage": self.passage.apply(plan)}
                    elif action == "hold":
                        state = {"passage": self.passage.hold()}
                    elif action == "resume":
                        state = {"passage": self.passage.resume()}
                    elif action == "restore":
                        state = {"passage": self.passage.restore(request.body.get("transition_seconds", 5))}
                    else:
                        raise ValueError("Unknown passage action")
                    request.status, request.response = 200, {"ok": True, **state}
                elif request.method == "POST" and request.path == "/v1/generated-motion/plan":
                    plan = MotionPlan.validated(request.body)
                    state = self.generated_motion.apply(plan, self.engine.diagnostics().output_l0)
                    request.status = 202
                    request.response = {"ok": True, "accepted": True, "motion_source": state}
                elif request.method == "POST" and request.path == "/v1/generated-motion/hold":
                    request.status = 200
                    request.response = {"ok": True, "motion_source": self.generated_motion.hold()}
                elif request.method == "POST" and request.path == "/v1/generated-motion/resume":
                    request.status = 200
                    request.response = {"ok": True, "motion_source": self.generated_motion.resume()}
                elif request.method == "POST" and request.path == "/v1/generated-motion/authored":
                    request.status = 200
                    request.response = {"ok": True, "motion_source": self.generated_motion.authored()}
                elif request.method == "POST" and request.path == "/v1/event/trigger":
                    request.status, request.response = self._trigger_director_event(request.body)
                elif request.method == "POST" and request.path == "/v1/event/cancel":
                    self._clear_effects()
                    request.status = 200
                    request.response = {"ok": True, "state": "custom events cancelled"}
                elif request.method == "POST" and request.path == "/v1/semantic/texture":
                    label = str(request.body.get("texture", "")).strip()
                    if label not in self.TEXTURE_PROFILE_NAMES:
                        request.status = 400
                        request.response = {"ok": False, "error": "unknown texture label"}
                    elif label not in self._director_texture_profiles:
                        request.status = 409
                        request.response = {"ok": False, "error": f"Texture {label} is not captured"}
                    else:
                        self._apply_director_profile("texture", label)
                        request.status = 200
                        request.response = {"ok": True, "texture": label}
                elif request.method == "POST" and request.path == "/v1/semantic/primary-spatial":
                    choice = str(request.body.get("primary_spatial", "")).strip()
                    if choice not in self.PRIMARY_SPATIAL_NAMES:
                        request.status = 400
                        request.response = {"ok": False, "error": "unknown primary spatial choice"}
                    elif request.body.get("custom_profile") is not None and choice != "top_custom":
                        request.status = 400
                        request.response = {"ok": False, "error": "custom_profile requires top_custom"}
                    elif request.body.get("custom_profile") is not None:
                        name = request.body.get("custom_profile")
                        if not isinstance(name, str) or name not in self._custom_profiles:
                            request.status = 404
                            request.response = {"ok": False, "error": "unknown Custom profile"}
                        else:
                            self.apply_custom_profile(name)
                            request.status = 200
                            request.response = {"ok": True, "primary_spatial": choice, "custom_profile": name}
                    else:
                        self._set_director_primary_spatial(choice)
                        request.status = 200
                        request.response = {"ok": True, "primary_spatial": choice}
                elif request.method == "POST" and request.path == "/v1/semantic/secondary-spatial":
                    choice = str(request.body.get("secondary_spatial", "")).strip()
                    if choice not in self.SECONDARY_SPATIAL_NAMES:
                        request.status = 400
                        request.response = {"ok": False, "error": "unknown secondary spatial choice"}
                    else:
                        self.director_secondary_spatial.set(choice)
                        self._save_settings()
                        request.status = 200
                        request.response = {"ok": True, "secondary_spatial": choice}
                elif request.method == "POST" and request.path == "/v1/semantic/variation":
                    label = str(request.body.get("variation", "")).strip()
                    if label not in self.VARIATION_PROFILE_NAMES:
                        request.status = 400
                        request.response = {"ok": False, "error": "unknown variation label"}
                    elif label not in self._director_variation_profiles:
                        request.status = 409
                        request.response = {"ok": False, "error": f"Variation {label} is not captured"}
                    else:
                        self._apply_director_profile("variation", label)
                        request.status = 200
                        request.response = {"ok": True, "variation": label}
                elif request.method == "POST" and request.path == "/v1/semantic/top-focus":
                    label = str(request.body.get("top_focus", "")).strip()
                    if label not in self.TOP_FOCUS_PROFILE_NAMES:
                        request.status = 400
                        request.response = {"ok": False, "error": "unknown top-focus label"}
                    else:
                        self.director_top_focus.set(label)
                        self._save_settings()
                        request.status = 200
                        request.response = {"ok": True, "top_focus": label,
                                            "weights": [round(x, 3) for x in top_focus_weights(
                                                label, self.engine.diagnostics().output_l0, self.top_focus_strength.get())]}
                elif request.method == "POST" and request.path == "/v1/semantic/bottom-focus":
                    label = str(request.body.get("bottom_focus", "")).strip()
                    if label not in self.BOTTOM_FOCUS_PROFILE_NAMES:
                        request.status = 400
                        request.response = {"ok": False, "error": "unknown bottom-focus label"}
                    else:
                        self.director_bottom_focus.set(label)
                        self._save_settings()
                        request.status = 200
                        request.response = {"ok": True, "bottom_focus": label,
                                            "alpha_window": list(bottom_focus_window(label))}
                elif request.method == "POST" and request.path == "/v1/semantic/prostate-harmony":
                    raw = str(request.body.get("prostate_harmony", "")).strip()
                    style = resolve_harmony(raw)
                    if raw.lower() not in (style.key, style.label.lower(), "unison"):
                        request.status = 400
                        request.response = {"ok": False, "error": "unknown prostate harmony label",
                                            "labels": list(HARMONY_LABELS)}
                    else:
                        self.prostate_harmony_style.set(style.label)
                        self._save_settings()
                        self.director_semantic_status.set(f"Prostate harmony set to {style.label}")
                        request.status = 200
                        request.response = {"ok": True, "prostate_harmony": style.label}
                elif request.method == "POST" and request.path == "/v1/l0/sync-trim":
                    request.status, request.response = self._set_l0_sync(request.body)
                elif request.method == "POST" and request.path == "/v1/semantic/l0-shaping":
                    request.status, request.response = self._set_l0_shaping(request.body)
                elif request.method == "POST" and request.path == "/v1/semantic/symphony-mix":
                    label = str(request.body.get("symphony_mix", "")).strip()
                    if label not in self.SYMPHONY_MIX_PROFILE_NAMES:
                        request.status = 400
                        request.response = {"ok": False, "error": "unknown symphony mix label"}
                    elif label not in self._director_symphony_mix_profiles:
                        request.status = 409
                        request.response = {"ok": False, "error": f"Symphony mix {label} is not captured"}
                    else:
                        self._apply_director_profile("symphony_mix", label)
                        request.status = 200
                        request.response = {"ok": True, "symphony_mix": label}
                elif request.method == "POST" and request.path == "/v1/modifier/stroke-range":
                    action = str(request.body.get("action", "")).strip().lower()
                    try:
                        state = self._adjust_director_stroke_range(action)
                    except ValueError as exc:
                        request.status = 400
                        request.response = {"ok": False, "error": str(exc)}
                    else:
                        request.status = 200
                        request.response = {"ok": True, "stroke_range": state}
                elif request.method == "POST" and request.path == "/v1/modifier/target":
                    preset = str(request.body.get("preset", "")).strip().lower()
                    try:
                        state = self._apply_targeting_preset(preset)
                    except ValueError as exc:
                        request.status = 400
                        request.response = {"ok": False, "error": str(exc)}
                    else:
                        request.status = 200
                        request.response = {"ok": True, "targeting": state}
                elif request.method == "POST" and request.path in ("/v1/modifier/tempo", "/v1/semantic/tempo"):
                    try:
                        scale = float(request.body.get("scale"))
                        duration = float(request.body.get("duration_seconds", 0.0 if scale == 1.0 else None))
                        state = self._start_director_tempo_window(scale, duration)
                    except (TypeError, ValueError) as exc:
                        request.status = 400
                        request.response = {"ok": False, "error": str(exc)}
                    else:
                        request.status = 200
                        request.response = {"ok": True, "tempo": state}
                elif request.method == "POST" and request.path == "/v1/modifier/restore":
                    self.reset_modifiers()
                    self.restore_tempo()
                    request.status = 200
                    request.response = {"ok": True, "modifier": "authored", "tempo_scale": 1.0}
                elif request.method == "POST" and request.path == "/v1/director/level":
                    request.status, request.response = self._director_level(request.body)
                elif request.method == "POST" and request.path in ("/v1/spatial-gain/top", "/v1/spatial-gain/bottom"):
                    region = request.path.rsplit("/", 1)[-1]
                    action = str(request.body.get("action", "")).strip().lower()
                    if action not in ("increase", "decrease", "restore"):
                        request.status = 400
                        request.response = {"ok": False, "error": "action must be increase, decrease, or restore"}
                    else:
                        state = self._change_spatial_gain(region, action)
                        request.status = 200
                        request.response = {"ok": True, "region": region, "action": action,
                                            "spatial_gain": state}
                elif request.method == "POST" and request.path == "/v1/neutral":
                    self.neutral()
                    request.status = 200
                    request.response = {"ok": True, "state": "neutral"}
                elif request.method == "POST" and request.path == "/v1/stop":
                    self.stop()
                    request.status = 200
                    request.response = {"ok": True, "state": "stopped", "output_volume": 0.0}
                elif request.method == "POST" and request.path == "/v1/resume":
                    self.resume()
                    request.status = 200
                    request.response = {"ok": True, "state": "buffering", "resumed": True}
                else:
                    request.status = 404
                    request.response = {"ok": False, "error": "not found"}
            except ValueError as exc:
                request.status = 400
                request.response = {"ok": False, "error": str(exc)}
            except Exception as exc:
                request.status = 500
                request.response = {"ok": False, "error": str(exc)}
            finally:
                request.completed.set()

    @staticmethod
    def _complete_vacuglide(request, future) -> None:
        try:
            request.status, request.response = future.result()
        except Exception:
            request.status, request.response = 500, {"ok": False, "error": "Device command failed"}
        finally:
            request.completed.set()

    def _start_director(self) -> None:
        self._configure_remote_guard()
        if self.director_server.running:
            self.director_status.set(f"DIRECTOR: {self.director_host.get()}:{self.director_port.get()}")
            self._refresh_remote_status()
            return
        lan = bool(self.director_lan_remote.get())
        try:
            host, port = self.director_server.start(self.director_host.get().strip(), self.director_port.get(),
                                                    lan_remote=lan)
        except (OSError, ValueError) as exc:
            self.director_status.set("DIRECTOR: ERROR")
            self._refresh_remote_status()
            messagebox.showerror("Director API", str(exc))
            return
        self.director_status.set(f"DIRECTOR: {'LAN' if lan else host}:{port}")
        self._refresh_remote_status()

    def _stop_director(self) -> None:
        self.vacuglide.stop()
        self.director_server.stop()
        self.director_status.set("DIRECTOR: OFF")
        self._refresh_remote_status()

    # ----- Tablet remote (alpha100) -----------------------------------------------------------
    REMOTE_MAX_RAISE = 0.10  # a tablet may raise a level by at most this much per request

    def _ensure_remote_pin(self) -> str:
        pin = self.director_remote_pin.get().strip()
        if not (len(pin) == 4 and pin.isdigit()):
            pin = new_remote_pin()
            self.director_remote_pin.set(pin)
        return pin

    def _configure_remote_guard(self) -> None:
        self.director_server.guard.configure(
            lan_enabled=bool(self.director_lan_remote.get()),
            pin=self._ensure_remote_pin(),
            lock_during_session=bool(self.director_remote_lock_session.get()))

    @staticmethod
    def _lan_address() -> str:
        """This PC's LAN address. A UDP connect sends nothing; it only picks the outgoing interface."""
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
                probe.connect(("10.255.255.255", 1))
                return probe.getsockname()[0]
        except OSError:
            return "this-PC-IP"

    def _refresh_remote_status(self) -> None:
        status = getattr(self, "director_remote_status", None)
        if status is None:
            return
        if not self.director_lan_remote.get():
            status.set("Tablet remote off (this PC only: http://127.0.0.1:%d/remote)" % self.director_port.get())
        elif not self.director_server.running:
            status.set("Turn on the Director API to start the tablet remote")
        else:
            address = self.director_server.address
            port = address[1] if address else self.director_port.get()
            status.set(f"Tablet: http://{self._lan_address()}:{port}/remote  |  VR HUD: http://{self._lan_address()}:{port}/hud   PIN {self.director_remote_pin.get()}")

    def _director_lan_remote_changed(self) -> None:
        """Rebind the listener: 0.0.0.0 with the remote on, loopback with it off."""
        self._configure_remote_guard()
        if self.director_server.running:
            self.director_server.stop()  # not _stop_director: a rebind must not stop VacuGlide
            self.director_status.set("DIRECTOR: OFF")
            self._start_director()
        self._refresh_remote_status()
        self._save_settings()

    def _director_remote_lock_changed(self) -> None:
        self._configure_remote_guard()
        self._save_settings()

    def _new_remote_pin(self) -> None:
        self.director_remote_pin.set(new_remote_pin())
        self._configure_remote_guard()
        self._refresh_remote_status()
        self._save_settings()

    def _signal_quality_snapshot(self, path: str = "/v1/signal-quality") -> dict:
        """GET /v1/signal-quality[?output=prostate]: last 10 s of V0/C0/P0/P3/P1 for the VR HUD."""
        import re as _re
        want_prostate = "prostate" in str(path or "").lower()
        client = self.prostate_restim if want_prostate else self.restim
        history = list(client.tcode_history()) if hasattr(client, "tcode_history") else []
        now = time.monotonic()
        window_s = 10.0
        axes = ("V0", "C0", "P0", "P3", "P1")
        raw_series: dict[str, list[tuple[float, float]]] = {ax: [] for ax in axes}
        token_re = _re.compile(r"\b(V0|C0|P0|P1|P3)(\d+)")
        for ts, msg in history:
            dt = ts - now
            if dt < -window_s:
                continue
            for m in token_re.finditer(msg):
                ax, digits = m.group(1), m.group(2)
                if ax in raw_series and digits:
                    val = int(digits) / (10 ** len(digits)) * 100.0
                    raw_series[ax].append((round(dt, 3), round(val, 2)))
        series = {}
        stats = {}
        for ax in axes:
            pts = raw_series[ax]
            if len(pts) > 180:
                step = len(pts) / 180.0
                pts = [pts[int(i * step)] for i in range(180)]
            series[ax] = pts
            if pts:
                vals = [p[1] for p in pts]
                stats[ax] = {"latest": vals[-1], "min": min(vals), "max": max(vals), "count": len(raw_series[ax])}
            else:
                stats[ax] = {"latest": None, "min": None, "max": None, "count": 0}
        return {
            "ok": True,
            "output": "prostate" if want_prostate else "primary",
            "connected": bool(getattr(client, "connected", False)),
            "window_s": window_s,
            "series": series,
            "stats": stats,
        }

    def _pressure_config_update(self, body: dict) -> tuple[int, dict]:
        """POST /v1/pressure/config: live Civet Primary/Prostate curve & toggle control for VR HUD."""
        pc = self.pressure_control
        try:
            settings = dict(pc.settings)
            for key in ("vol_civ_low", "vol_civ_high", "vol_min", "vol_hold", "vol_recovery", "vol_average", "vol_deadband", "vol_track"):
                if key in body and body[key] is not None:
                    settings[key] = float(body[key])
            if "volume_mode" in body and body["volume_mode"] in ("ab", "curve"):
                settings["volume_mode"] = body["volume_mode"]
            for ckey in ("vol_curve", "prostate_vol_curve"):
                if isinstance(body.get(ckey), dict):
                    settings[ckey] = body[ckey]
            enabled = pc.enabled if "enabled" not in body else bool(body["enabled"])
            prostate_enabled = pc.prostate_vol_enabled if "prostate_vol_enabled" not in body else bool(body["prostate_vol_enabled"])
            pc.configure(settings, enabled, prostate_vol_enabled=prostate_enabled)
            pc.save()
            return 200, {"ok": True, "pressure_control": pc.snapshot()}
        except Exception as exc:
            return 400, {"ok": False, "error": str(exc)}

    def _remote_state(self) -> dict:
        """GET /v1/remote/state: the small slice of state the tablet page polls once a second."""
        control = self.engine.control_state()
        gains = {}
        for region, ctl in (("top", self._top_spatial_gain), ("bottom", self._bottom_spatial_gain)):
            step, minimum, maximum, ramp = self._spatial_gain_parameters(region)
            gains[region] = ctl.snapshot(step=step, minimum=minimum, maximum=maximum, ramp_per_second=ramp)
        return {
            "ok": True,
            "vector_version": __version__,
            "engine_state": control["engine_state"],
            "running": control["engine_state"] == "Running" and control["output_enabled"],
            "output_enabled": control["output_enabled"],
            "mfp_receiving": self.mfp_status.get().startswith(("Receiving", "MFP Receiving")),
            "presets": {
                "active": self._preset_active,
                "status": self.preset_status.get(),
                "A": {"name": self.preset_a_name.get(), "saved": "A" in self._preset_slots},
                "B": {"name": self.preset_b_name.get(), "saved": "B" in self._preset_slots},
            },
            "levels": {
                "primary_ceiling": round(float(self.four_phase_volume_ceiling.get()), 3),
                "base_volume": round(float(self.volume.get()), 3),
                "max_raise_per_request": self.REMOTE_MAX_RAISE,
            },
            "motion_mode": {"value": self.engine.mode.value, "options": [m.value for m in MotionMode]},
            "prostate_control": self._prostate_control_state(),
            "primary_l0_direction": self._primary_l0_direction_state(),
            "pulse_speed_curve": self._pulse_speed_curve_state(),
            "pulse_texture": self._pulse_texture_state(),
            "effects": self._effects_state(),
            "texture": {
                "active": self._active_director_profile("texture"),
                "options": [{"label": label, "saved": label in self._director_texture_profiles}
                            for label in self.TEXTURE_PROFILE_NAMES],
            },
            "variation": {
                "active": self._active_director_profile("variation"),
                "options": [{"label": label, "saved": label in self._director_variation_profiles}
                            for label in self.VARIATION_PROFILE_NAMES],
            },
            "symphony_mix": {
                "active": self._active_director_profile("symphony_mix"),
                "options": [{"label": label, "saved": label in self._director_symphony_mix_profiles}
                            for label in self.SYMPHONY_MIX_PROFILE_NAMES],
            },
            "prostate_harmony": {"active": resolve_harmony(self.prostate_harmony_style.get()).label,
                                 "options": list(HARMONY_LABELS)},
            "l0_shaping": self._l0_shaping_state(),
            "l0_sync": self._l0_sync_state(),
            "primary_spatial": {"value": self._primary_spatial_choice(), "four_phase_only": True,
                                "options": [{"value": key, "label": label}
                                            for key, label in self.PRIMARY_SPATIAL_MODELS.items()]},
            "top_focus": {"value": self.director_top_focus.get(), "four_phase_only": True,
                          "options": list(self.TOP_FOCUS_PROFILE_NAMES)},
            "bottom_focus": {"value": self.director_bottom_focus.get(),
                             "options": list(self.BOTTOM_FOCUS_PROFILE_NAMES)},
            "spatial_gain": gains,
            "timeline_events": self._timeline_events_state(),
            "conductor": self._conductor_remote_state(),
        }

    def _conductor_remote_state(self) -> dict:
        """Compact live Conductor score slice for the Phone/Tablet Live Cockpit."""
        plan = getattr(self, "_event_plan", None)
        if plan is None and self.timeline.loaded:
            plan = self._ensure_script_arc_plan()
        pos_s = self.timeline.position_seconds()
        stage = "idle"
        if plan is not None:
            stage = "steady"
            if pos_s is not None:
                cue = plan.orchestra_cue(pos_s)
                if cue.get("available"):
                    stage = str(cue.get("stage") or "steady")
        rule_status = self.activity_rules_engine.status_dict()
        segments = []
        planned_events = []
        duration_s = 0.0
        if plan is not None and plan.duration_s > 0.0:
            duration_s = round(float(plan.duration_s), 1)
            max_e = max((max(0.0, float(seg.energy_score)) for seg in plan.segments), default=1.0)
            if max_e <= 1e-6:
                max_e = 1.0
            segments = [
                {
                    "s": round(float(seg.start_s), 1),
                    "e": round(float(seg.end_s), 1),
                    "p": seg.phase,
                    "n": round(min(1.0, max(0.0, float(seg.energy_score) / max_e)), 3),
                }
                for seg in plan.segments
            ]
            planned_events = [
                {
                    "t": round(ev.time_ms / 1000.0, 1),
                    "d": round(ev.duration_ms / 1000.0, 1),
                    "n": ev.name,
                    "p": ev.phase,
                }
                for ev in plan.events
            ]
        return {
            "stage": stage,
            "active_rule": rule_status.get("active_rule") or None,
            "activity_rules_enabled": bool(self.activity_rules_enabled.get()),
            "position_seconds": None if pos_s is None else round(float(pos_s), 1),
            "duration_seconds": duration_s,
            "segments": segments,
            "planned_events": planned_events,
        }

    def _remote_levels(self, body: dict) -> tuple[int, dict]:
        """POST /v1/remote/levels {primary_ceiling?, base_volume?}: absolute 0-1 values.

        Lowering is always honoured in full.  Raising is capped at REMOTE_MAX_RAISE per request,
        so a slipped finger on a tablet slider can't jump a level from 30% to 100%.
        """
        body = body if isinstance(body, dict) else {}
        targets = {"primary_ceiling": self.four_phase_volume_ceiling, "base_volume": self.volume}
        unknown = set(body) - set(targets)
        if unknown or not body:
            return 400, {"ok": False, "error": "send primary_ceiling and/or base_volume (0 to 1)"}
        planned = {}
        clamped = False
        for key, value in body.items():
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
                return 400, {"ok": False, "error": f"{key} must be a number from 0 to 1"}
            wanted = min(1.0, max(0.0, float(value)))
            current = float(targets[key].get())
            if wanted > current + self.REMOTE_MAX_RAISE + 1e-9:
                wanted = current + self.REMOTE_MAX_RAISE
                clamped = True
            planned[key] = round(wanted, 3)
        previous = {key: targets[key].get() for key in planned}
        for key, value in planned.items():
            targets[key].set(value)
        if not self.applier.commit():
            for key, value in previous.items():
                targets[key].set(value)
            self.applier.commit()
            return 409, {"ok": False, "error": "Vector refused that level"}
        return 200, {"ok": True, "clamped": clamped, "levels": {
            "primary_ceiling": round(float(self.four_phase_volume_ceiling.get()), 3),
            "base_volume": round(float(self.volume.get()), 3)}}

    def _director_enabled_changed(self) -> None:
        if self.director_enabled.get():
            self._start_director()
        else:
            self._stop_director()
        self._save_settings()

    def _director_level(self, body: dict) -> tuple[int, dict]:
        """POST /v1/director/level: Gwendolyn's per-output level within the band (alpha95)."""
        body = body if isinstance(body, dict) else {}
        if body.get("epoch") is None or isinstance(body.get("epoch"), bool) \
                or not isinstance(body.get("epoch"), (int, float)):
            return 400, {"ok": False, "error": "epoch is required: read it from /v1/state level_band"}
        ceiling = body.get("ceiling_seconds", GwendolynBand.MAX_CEILING)
        if isinstance(ceiling, bool) or not isinstance(ceiling, (int, float)):
            return 400, {"ok": False, "error": "ceiling_seconds must be a number"}
        try:
            result = self.gwendolyn_band.command(
                body.get("primary"), body.get("prostate"), both=body.get("both"), hold=body.get("hold"),
                request_id=body.get("request_id") or "", epoch=int(body["epoch"]), ceiling_seconds=float(ceiling))
        except BandRefused as refused:
            return refused.status, {"ok": False, "error": refused.message}
        refresh = getattr(self, "_refresh_gwendolyn_band_status", None)
        if callable(refresh):
            refresh()
        return 200, {**result, "level_band": self.gwendolyn_band.state()}

    def _reset_gwendolyn_band(self, reason: str) -> None:
        """Stop and Neutral: both outputs straight back to the baseline; earlier commands are stale."""
        band = getattr(self, "gwendolyn_band", None)
        if band is None:
            return
        band.reset(reason=reason)
        VectorApp._refresh_gwendolyn_band_status(self)

    def _sync_gwendolyn_band(self) -> None:
        self.gwendolyn_band.set_enabled(bool(self.gwendolyn_level_band.get()))
        self._refresh_gwendolyn_band_status()

    def _gwendolyn_level_band_changed(self) -> None:
        """The box: unticking puts both outputs back at the baseline at once (a lowered one rises)."""
        self.gwendolyn_band.set_enabled(bool(self.gwendolyn_level_band.get()))
        VectorApp._refresh_gwendolyn_band_status(self)
        self._save_settings()

    def _refresh_gwendolyn_band_status(self) -> None:
        status = getattr(self, "gwendolyn_band_status", None)
        if status is None:
            return
        state = self.gwendolyn_band.state()
        if not state["enabled"]:
            status.set("Off")
            return

        def percent(value):
            value = round(float(value))
            return "baseline" if value == 0 else f"{value:+d}%".replace("-", "−")
        status.set(f"Primary {percent(state['primary_offset_percent'])} · "
                   f"Prostate {percent(state['prostate_offset_percent'])}")

    def _director_events_enabled_changed(self) -> None:
        if not self.director_events_enabled.get():
            self._clear_effects()
        self._save_settings()

    def _auto_start_director(self) -> None:
        if self.director_enabled.get():
            self._start_director()

    def show_director_window(self) -> None:
        self.select_area("Director")

    def show_timeline_window(self) -> None:
        self.select_area("Funscript Timeline")

    def _timeline_interpolation_changed(self, _event=None) -> None:
        self.timeline.set_interpolation(self.timeline_interpolation.get())
        self._refresh_timeline_window()

    def _timeline_browse(self) -> None:
        path = filedialog.askopenfilename(title="Load funscript", filetypes=[("Funscript", "*.funscript"), ("JSON", "*.json"), ("All files", "*.*")])
        if not path:
            return
        try:
            meta = self.timeline.load(path)
            self.timeline_file_display.set(meta.get("file") or path)
            self.timeline_status_display.set(f"Loaded {meta['actions']} actions, {meta['duration_seconds']:.1f} s")
            self._auto_load_events_for_media(path, force=True)
            self._timeline_clock_changed()
        except Exception as exc:
            messagebox.showerror("Funscript Timeline", str(exc))

    def _apply_timeline_media_settings(self) -> None:
        libraries = [x.strip() for x in self.timeline_script_libraries.get().split(";") if x.strip()]
        try:
            self.timeline.configure_media(
                host=self.timeline_media_host.get(),
                vlc_port=self.timeline_vlc_port.get(),
                vlc_password=self.timeline_vlc_password.get(),
                mpc_port=self.timeline_mpc_port.get(),
                library_dirs=libraries,
                auto_load_script=self.timeline_auto_load_script.get(),
            )
            self.timeline.set_clock_mode(self.timeline_clock_source.get())
            self.timeline.set_interpolation(self.timeline_interpolation.get())
            self.timeline.request_media_poll()
            if self._timeline_window is not None and self._timeline_window.winfo_exists():
                self._refresh_timeline_window()
        except Exception as exc:
            if self._timeline_window is not None and self._timeline_window.winfo_exists():
                messagebox.showerror("Funscript Timeline", str(exc))

    def _timeline_clock_changed(self) -> None:
        try:
            self.timeline.set_clock_mode(self.timeline_clock_source.get())
            self._refresh_timeline_window()
        except Exception as exc:
            messagebox.showerror("Funscript Timeline", str(exc))

    def _timeline_seek(self) -> None:
        self.timeline.set_clock_mode(FunscriptTimeline.CLOCK_MANUAL)
        self.timeline_clock_source.set(FunscriptTimeline.CLOCK_MANUAL)
        self.timeline.manual_seek(self.timeline_manual_position.get())
        self._refresh_timeline_window()

    def _timeline_play(self) -> None:
        self.timeline.set_clock_mode(FunscriptTimeline.CLOCK_MANUAL)
        self.timeline_clock_source.set(FunscriptTimeline.CLOCK_MANUAL)
        self.timeline.manual_seek(self.timeline_manual_position.get())
        self.timeline.manual_play()
        self._refresh_timeline_window()

    def _timeline_pause(self) -> None:
        self.timeline.manual_pause()
        pos = self.timeline.position_seconds()
        if pos is not None:
            self.timeline_manual_position.set(round(pos, 2))
        self._refresh_timeline_window()

    def _load_timeline_events_path(self, path: str) -> None:
        loaded = self.event_engine.load_events_file(path)
        self.timeline_events_file_display.set(os.path.basename(path) or path)
        self.timeline_events_status_display.set(
            f"Events: {loaded.event_count} loaded, {len(loaded.steps)} steps"
        )
        self._publish_output_config()

    def _timeline_events_browse(self) -> None:
        path = filedialog.askopenfilename(
            title="Load events YAML",
            filetypes=[("Events YAML", "*.events.yml *.events.yaml *.yml *.yaml"), ("All files", "*.*")],
        )
        if not path:
            return
        try:
            self._load_timeline_events_path(path)
        except Exception as exc:
            messagebox.showerror("Events Overlay", str(exc))

    def _timeline_events_clear(self) -> None:
        self.event_engine.clear()
        self.timeline_events_file_display.set("None loaded")
        self.timeline_events_status_display.set("Events: no file loaded")
        self._publish_output_config()
        self._refresh_conductor_ribbon()

    def _timeline_events_enabled_changed(self) -> None:
        self._publish_output_config()
        self._save_settings()

    def _ensure_script_arc_plan(self) -> EventPlan | None:
        if not self.timeline.loaded:
            self._event_plan = None
            self._last_arc_script_file = None
            return None
        meta = self.timeline.metadata()
        script_file = str(meta.get("file") or "")
        density = self.timeline_auto_plan_density.get()
        if self._event_plan is not None and self._last_arc_script_file == f"{script_file}|{density}":
            return self._event_plan
        actions = self.timeline.actions_copy()
        plan = plan_funscript_events(
            actions,
            density=density,
            param_overrides=self.DIRECTOR_EVENT_PARAM_OVERRIDES,
        )
        self._event_plan = plan
        self._last_arc_script_file = f"{script_file}|{density}"
        return plan

    def _auto_plan_timeline_events(self, *, manual: bool = True) -> None:
        if not self.timeline.loaded:
            if manual:
                messagebox.showinfo("Auto-Plan Events", "Load a .funscript first to auto-plan Custom Events.")
            return
        self._last_arc_script_file = None
        plan = self._ensure_script_arc_plan()
        if plan is None:
            return
        try:
            self.event_engine.load_events_data(
                plan.to_events_data(),
                source_label=f"Auto-planned ({plan.density})",
            )
            script_name = str(self.timeline.metadata().get("file") or "")
            label = f"Auto-planned ({plan.density}, {len(plan.events)} events)"
            if script_name:
                label = f"{label} — {script_name}"
            self.timeline_events_file_display.set(label)
            self.timeline_events_status_display.set(plan.summary_line())
            self._publish_output_config()
            self._refresh_conductor_ribbon()
            dlg = getattr(self, "_event_review_dialog", None)
            if dlg is not None and dlg.winfo_exists():
                dlg.refresh()
        except Exception as exc:
            if manual:
                messagebox.showerror("Auto-Plan Events", str(exc))
            else:
                self.timeline_events_status_display.set(f"Auto-plan error: {exc}")

    def _save_planned_events_yaml(self) -> None:
        plan = self._event_plan or self._ensure_script_arc_plan()
        if plan is None or not plan.events:
            messagebox.showinfo("Save Events YAML", "Load a .funscript and run Auto-plan events first.")
            return
        meta = self.timeline.metadata()
        stem = os.path.splitext(str(meta.get("file") or "session"))[0]
        path = filedialog.asksaveasfilename(
            title="Save auto-planned events YAML",
            initialfile=f"{stem}.events.yml",
            defaultextension=".events.yml",
            filetypes=[("Events YAML", "*.events.yml *.yml"), ("All files", "*.*")],
        )
        if not path:
            return
        try:
            with open(path, "w", encoding="utf-8", newline="\n") as fh:
                fh.write(plan.to_yaml())
            self.timeline_events_status_display.set(f"Saved {os.path.basename(path)} ({len(plan.events)} events)")
        except OSError as exc:
            messagebox.showerror("Save Events YAML", str(exc))

    def _auto_load_events_for_media(self, media_path: str | None, *, force: bool = False) -> None:
        if not media_path:
            return
        script_path = str(self.timeline.metadata().get("path") or "")
        key = (media_path, script_path)
        if not force and key == getattr(self, "_last_auto_events_key", None):
            return
        self._last_auto_events_media = media_path
        self._last_auto_events_key = key

        # Reset any previous video's loaded events and cached arc plan before loading/planning the new one.
        self.event_engine.clear()
        self._event_plan = None
        self._last_arc_script_file = None
        self.timeline_events_file_display.set("None loaded")
        self.timeline_events_status_display.set("Events: no file loaded")
        self._publish_output_config()

        if self.timeline_auto_load_events.get():
            libraries = [x.strip() for x in self.timeline_script_libraries.get().split(";") if x.strip()]
            match = find_matching_events_file(media_path, libraries)
            if match:
                try:
                    self._load_timeline_events_path(match)
                    self._ensure_script_arc_plan()
                    self._refresh_conductor_ribbon()
                    dlg = getattr(self, "_event_review_dialog", None)
                    if dlg is not None and dlg.winfo_exists():
                        dlg.refresh()
                    return
                except Exception as exc:
                    self.timeline_events_status_display.set(f"Events auto-load error: {exc}")
                    self._refresh_conductor_ribbon()
                    return
        # No hand-authored .events.yml found: build arc map and optionally auto-plan events
        self._ensure_script_arc_plan()
        if self.timeline_auto_plan_events.get() and self.timeline.loaded:
            self._auto_plan_timeline_events(manual=False)
        else:
            self._refresh_conductor_ribbon()
            dlg = getattr(self, "_event_review_dialog", None)
            if dlg is not None and dlg.winfo_exists():
                dlg.refresh()

    def _conductor_ribbon_seek(self, seconds: float) -> None:
        self.timeline_manual_position.set(round(max(0.0, float(seconds)), 2))
        self._timeline_seek()

    def _apply_edited_event_plan(self, plan: EventPlan) -> None:
        try:
            self.event_engine.load_events_data(
                plan.to_events_data(),
                source_label=f"Auto-planned ({plan.density}, edited)",
            )
            script_name = str(self.timeline.metadata().get("file") or "")
            label = f"Auto-planned ({plan.density}, {len(plan.events)} events, edited)"
            if script_name:
                label = f"{label} — {script_name}"
            self.timeline_events_file_display.set(label)
            self.timeline_events_status_display.set(plan.summary_line())
            self._publish_output_config()
            self._refresh_conductor_ribbon()
        except Exception as exc:
            messagebox.showerror("Event Review", str(exc))

    def _open_event_plan_review(self) -> None:
        if not self.timeline.loaded:
            messagebox.showinfo("Auto-Plan Event Review", "Load a .funscript first to review auto-planned events.")
            return
        if self._event_plan is None:
            self._auto_plan_timeline_events(manual=False)
        dlg = getattr(self, "_event_review_dialog", None)
        if dlg is not None and dlg.winfo_exists():
            dlg.refresh()
            dlg.lift()
            dlg.focus_force()
            return
        catalog_names = sorted(self.DIRECTOR_EVENT_CATALOG.keys())
        self._event_review_dialog = EventPlanReviewDialog(
            self.root,
            get_plan=lambda: self._event_plan,
            event_choices=catalog_names,
            param_overrides=self.DIRECTOR_EVENT_PARAM_OVERRIDES,
            on_plan_changed=self._apply_edited_event_plan,
            on_seek=self._conductor_ribbon_seek,
            on_replan=lambda: self._auto_plan_timeline_events(manual=False),
            on_save_yaml=self._save_planned_events_yaml,
        )

    def _refresh_conductor_ribbon(self) -> None:
        ribbon = getattr(self, "conductor_ribbon", None)
        if ribbon is None:
            return
        script_name = str(self.timeline.metadata().get("file") or "") if self.timeline.loaded else ""
        plan = getattr(self, "_event_plan", None)
        last_arc_file = (getattr(self, "_last_arc_script_file", None) or "").split("|", 1)[0]
        if self.timeline.loaded and (plan is None or last_arc_file != script_name):
            plan = self._ensure_script_arc_plan()
        pos_s = self.timeline.position_seconds()
        media_ms = None if pos_s is None else int(round(pos_s * 1000.0))
        stage = None
        if plan is not None and pos_s is not None:
            cue = plan.orchestra_cue(pos_s)
            if cue.get("available"):
                stage = str(cue.get("stage") or "steady")
        rule_status = self.activity_rules_engine.status_dict()
        active_rule = rule_status.get("active_rule") or None
        active_events = self.event_engine.active_event_names(media_ms)
        next_s, next_name = self.event_engine.next_event_in_seconds(media_ms)
        ribbon.update_state(
            plan=plan,
            position_s=pos_s,
            stage=stage,
            active_rule=str(active_rule) if active_rule else None,
            next_event_name=next_name,
            next_event_in_s=next_s,
            active_event_name=(active_events[0] if active_events else None),
            script_name=(script_name or None),
        )

    def _refresh_timeline_window(self) -> None:
        snap = self.timeline.snapshot()
        media_path = snap.get("media_path")
        if media_path:
            self._auto_load_events_for_media(str(media_path))
        pos_s = self.timeline.position_seconds()
        media_ms = None if pos_s is None else int(round(pos_s * 1000.0))
        self.timeline_events_status_display.set(
            self.event_engine.status_line(
                media_ms,
                enabled=bool(self.timeline_events_enabled.get()),
                due_at=time.monotonic(),
            )
        )
        if snap.get("loaded"):
            self.timeline_file_display.set(str(snap.get("file") or "Loaded funscript"))
        self._tick_activity_rules()
        self._refresh_conductor_ribbon()
        if not snap.get("loaded"):
            self.timeline_status_display.set("Timeline idle — load a .funscript to enable authored lookahead")
            return
        if not snap.get("synced"):
            conf = snap.get("sync_confidence")
            suffix = "" if conf is None else f" (match confidence {conf:.0%})"
            age = snap.get("live_l0_age_seconds")
            if snap.get("clock_mode") == FunscriptTimeline.CLOCK_MFP and (age is None or age > 5.0):
                # 2026-12-15: with MPC-HC as the input, MFP pattern sync waited forever: no L0 to match.
                suffix += (" — MFP pattern sync needs strokes from MultiFunPlayer and none are arriving; "
                           "with a direct player choose MPC/VLC/MPV direct or Auto media player")
            self.timeline_status_display.set("Loaded; waiting for timeline lock" + suffix)
            return
        pos = float(snap.get("position_seconds") or 0.0)
        self.timeline_manual_position.set(round(pos, 2))
        near = snap.get("next_10_seconds") or {}
        ahead = snap.get("next_30_seconds") or {}
        conf = snap.get("sync_confidence")
        conf_text = "" if conf is None else f" | sync {float(conf):.0%}"
        player = snap.get("media_player")
        media_text = f" | {player} {snap.get('media_state') or ''}" if player else ""
        health = snap.get("media_clock_health")
        health_text = f" | clock {health}" if player and health else ""
        raw = snap.get("media_raw_position")
        source = snap.get("media_position_source")
        raw_text = f" | raw {raw} ({source})" if player and raw is not None else ""
        auto_note = f" | {snap.get('auto_load_note')}" if snap.get("auto_load_note") else ""
        self.timeline_status_display.set(
            f"Position {pos:.2f}s{conf_text}{media_text}{health_text}{raw_text} | next 10s: {near.get('energy_band','?')} / {near.get('focus_region','?')} "
            f"| next 30s trend: {ahead.get('energy_trend','?')}{auto_note}")

    @classmethod
    def _settings_codec(cls) -> SettingsCodec:
        profiles = {"texture": cls.TEXTURE_PROFILE_NAMES,
                    "variation": cls.VARIATION_PROFILE_NAMES,
                    "top_focus": cls.TOP_FOCUS_PROFILE_NAMES,
                    "bottom_focus": cls.BOTTOM_FOCUS_PROFILE_NAMES}
        selections = {"director_"+kind: names for kind, names in profiles.items()}
        selections.update(director_primary_spatial=cls.PRIMARY_SPATIAL_NAMES,
                          director_secondary_spatial=cls.SECONDARY_SPATIAL_NAMES)
        return SettingsCodec(cls.SETTINGS_FIELDS, profiles, selections)

    OPTIONAL_BLEND_FIELDS = (
        "frequency_blend_source",
        "pulse_frequency_blend_source",
        "pulse_rise_blend_source",
        "pulse_width_blend_source",
    )

    def apply_pulse_symphony_preset(self, preset_name: str | None = None) -> None:
        """Populate pulse channel Primary/Secondary/Inv/Mix/Lag from a Symphony preset or captured profile."""
        name = preset_name or self.pulse_symphony_preset.get()
        profiles = getattr(self, "_director_symphony_mix_profiles", None)
        if isinstance(profiles, dict) and name in profiles:
            self._apply_director_profile("symphony_mix", name)
            return
        spec = PULSE_SYMPHONY_PRESETS.get(name)
        if spec is None:
            return
        self.pulse_symphony_preset.set(name)
        if hasattr(self, "director_symphony_mix"):
            self.director_symphony_mix.set(name)
        for axis, (p_src, p_inv, s_src, s_inv, mix_pct, lag_ms) in spec.items():
            getattr(self, f"{axis}_primary_source").set(p_src)
            getattr(self, f"{axis}_primary_invert").set(p_inv)
            getattr(self, f"{axis}_secondary_source").set(s_src)
            getattr(self, f"{axis}_secondary_invert").set(s_inv)
            getattr(self, f"{axis}_mix_percent").set(mix_pct)
            getattr(self, f"{axis}_offset_ms").set(lag_ms)
        self.applier.commit()

    def _load_settings(self) -> bool:
        raw = load_settings()
        decoded = self._settings_codec().decode(raw)
        for name, value in decoded.scalars.items():
            try:
                getattr(self, name).set(value)
            except tk.TclError:
                pass
        for name, value in decoded.state.items():
            setattr(self, name, value)
        self._preset_slots.update(decoded.presets)
        if decoded.routes is not None:
            self.axis_router.set_enabled_axes(decoded.routes)
        if decoded.routing_mode is not None:
            self.authored_routing_mode.set(decoded.routing_mode)
        for name, value in decoded.selections.items():
            getattr(self, name).set(value)
        act_engine = getattr(self, "activity_rules_engine", None)
        if act_engine is not None:
            if "activity_rules" in raw:
                act_engine.rules = rules_from_list(raw.get("activity_rules"))
            try:
                act_engine.min_hold_seconds = max(1.0, float(self.activity_rules_min_hold.get()))
            except (tk.TclError, ValueError, TypeError):
                pass
        for axis in PRIMARY_PULSE_AXES:
            mix_var = getattr(self, f"{axis}_mix_percent", None)
            if mix_var is None:
                continue
            def_p_src, def_p_inv, def_s_src, def_s_inv, def_mix = PULSE_CHANNEL_DEFAULTS[axis]
            allowed = PULSE_CHANNEL_SOURCES[axis]
            try:
                ratio_val = max(1.0, float(getattr(self, f"{axis}_ratio").get()))
                mix_pct = float(round(100.0 / ratio_val))
            except (TypeError, ValueError, tk.TclError):
                mix_pct = def_mix
            if isinstance(raw, dict):
                saved_mix = raw.get(f"{axis}_mix_percent")
                if isinstance(saved_mix, (int, float)) and 0.0 <= float(saved_mix) <= 100.0:
                    mix_pct = float(saved_mix)
                p_src = raw.get(f"{axis}_primary_source")
                if p_src in allowed:
                    getattr(self, f"{axis}_primary_source").set(p_src)
                if isinstance(raw.get(f"{axis}_primary_invert"), bool):
                    getattr(self, f"{axis}_primary_invert").set(raw[f"{axis}_primary_invert"])
                s_src = raw.get(f"{axis}_secondary_source")
                if s_src in allowed:
                    getattr(self, f"{axis}_secondary_source").set(s_src)
                    if isinstance(raw.get(f"{axis}_secondary_invert"), bool):
                        getattr(self, f"{axis}_secondary_invert").set(raw[f"{axis}_secondary_invert"])
                else:
                    legacy_val = raw.get(f"{axis}_blend_source")
                    if legacy_val in PULSE_BLEND_SOURCES:
                        try:
                            norm_s, norm_inv = normalize_pulse_source(
                                axis, legacy_val, default_source=def_s_src, default_invert=def_s_inv,
                            )
                            getattr(self, f"{axis}_secondary_source").set(norm_s)
                            getattr(self, f"{axis}_secondary_invert").set(norm_inv)
                        except ValueError:
                            pass
                if getattr(self, f"{axis}_primary_source").get() not in allowed:
                    getattr(self, f"{axis}_primary_source").set(def_p_src)
                    getattr(self, f"{axis}_primary_invert").set(def_p_inv)
            mix_var.set(mix_pct)
        if isinstance(raw, dict) and hasattr(self, "_director_symphony_mix_profiles"):
            self._director_symphony_mix_profiles = self._default_symphony_mix_profiles()
            saved_symphony = raw.get("director_symphony_mix_profiles")
            if isinstance(saved_symphony, dict):
                for label, entry in saved_symphony.items():
                    if label in self.SYMPHONY_MIX_PROFILE_NAMES and isinstance(entry, dict):
                        self._director_symphony_mix_profiles[label] = {
                            k: v for k, v in entry.items() if k in self.SYMPHONY_MIX_PROFILE_FIELDS
                        }
            sel_mix = raw.get("director_symphony_mix")
            if isinstance(sel_mix, str) and sel_mix in self.SYMPHONY_MIX_PROFILE_NAMES:
                self.director_symphony_mix.set(sel_mix)
                self.pulse_symphony_preset.set(sel_mix)
        if isinstance(raw, dict) and hasattr(self, "mb_backend"):
            mb_doc = raw.get("motorbunny") if isinstance(raw.get("motorbunny"), dict) else raw
            for key, default, valid in (
                ("mb_backend", BACKEND_AUTO, BACKENDS),
                ("mb_ble_filter", BLE_FILTER_AUTO, BLE_FILTERS),
                ("mb_source_mode", "vector", ("vector", "manual")),
                ("mb_twirl_direction", "cw", ("cw", "ccw", "alternate")),
            ):
                val = mb_doc.get(key, default)
                getattr(self, key).set(val if val in valid else default)
            url = mb_doc.get("mb_intiface_url")
            if isinstance(url, str) and url.strip():
                self.mb_intiface_url.set(url.strip())
            pref = mb_doc.get("mb_preferred_device")
            if isinstance(pref, str):
                self.mb_preferred_device.set(pref.strip())
            for axis in MOTOR_AXES:
                p_def, pi_def, s_def, si_def, mix_def, lag_def, damp_def = MOTOR_CHANNEL_DEFAULTS[axis]
                if isinstance(mb_doc.get(f"mb_{axis}_enabled"), bool):
                    getattr(self, f"mb_{axis}_enabled").set(mb_doc[f"mb_{axis}_enabled"])
                for key, fallback in ((f"mb_{axis}_min", 0.0), (f"mb_{axis}_max", 1.0),
                                      (f"mb_{axis}_mix_percent", mix_def),
                                      (f"mb_{axis}_offset_ms", lag_def),
                                      (f"mb_{axis}_damping", damp_def)):
                    raw_val = mb_doc.get(key)
                    if isinstance(raw_val, (int, float)) and not isinstance(raw_val, bool):
                        getattr(self, key).set(float(raw_val))
                for key, valid, fallback in (
                    (f"mb_{axis}_primary_source", MOTOR_DRIVER_SOURCES, p_def),
                    (f"mb_{axis}_secondary_source", MOTOR_DRIVER_SOURCES, s_def),
                ):
                    raw_src = mb_doc.get(key)
                    if raw_src in valid:
                        getattr(self, key).set(raw_src)
                if isinstance(mb_doc.get(f"mb_{axis}_primary_invert"), bool):
                    getattr(self, f"mb_{axis}_primary_invert").set(mb_doc[f"mb_{axis}_primary_invert"])
                if isinstance(mb_doc.get(f"mb_{axis}_secondary_invert"), bool):
                    getattr(self, f"mb_{axis}_secondary_invert").set(mb_doc[f"mb_{axis}_secondary_invert"])
        self._sync_motorbunny_from_vars()
        return decoded.first_run

    def _motorbunny_forecast(self, target_time: float) -> dict[str, float] | None:
        return self.engine.drivers_at(target_time)

    def _sync_motorbunny_from_vars(self) -> None:
        if getattr(self, "motorbunny", None) is None or getattr(self, "motorbunny_control", None) is None:
            return
        backend = self.mb_backend.get()
        if backend not in BACKENDS:
            backend = BACKEND_AUTO
            self.mb_backend.set(backend)
        ble_filter = self.mb_ble_filter.get()
        if ble_filter not in BLE_FILTERS:
            ble_filter = BLE_FILTER_AUTO
            self.mb_ble_filter.set(ble_filter)
        self.motorbunny.configure(
            backend=backend,
            intiface_url=self.mb_intiface_url.get(),
            ble_filter=ble_filter,
            preferred_device=self.mb_preferred_device.get(),
        )
        src_mode = self.mb_source_mode.get()
        if src_mode not in ("vector", "manual"):
            src_mode = "vector"
            self.mb_source_mode.set(src_mode)
        twirl_dir = self.mb_twirl_direction.get()
        if twirl_dir not in ("cw", "ccw", "alternate"):
            twirl_dir = "cw"
            self.mb_twirl_direction.set(twirl_dir)
        try:
            man_spd = float(self.mb_manual_speed.get())
        except (tk.TclError, ValueError):
            man_spd = 0.0
        try:
            man_twl = float(self.mb_manual_twirl.get())
        except (tk.TclError, ValueError):
            man_twl = 0.0
        self.motorbunny_control.configure(
            source_mode=src_mode,
            twirl_direction=twirl_dir,
            manual_speed=man_spd,
            manual_twirl=man_twl,
        )
        for axis in MOTOR_AXES:
            p_def, _, s_def, _, mix_def, lag_def, damp_def = MOTOR_CHANNEL_DEFAULTS[axis]
            try:
                lo = float(getattr(self, f"mb_{axis}_min").get())
            except (tk.TclError, ValueError):
                lo = 0.0
            try:
                hi = float(getattr(self, f"mb_{axis}_max").get())
            except (tk.TclError, ValueError):
                hi = 1.0
            p_src = getattr(self, f"mb_{axis}_primary_source").get()
            if p_src not in MOTOR_DRIVER_SOURCES:
                p_src = p_def
            s_src = getattr(self, f"mb_{axis}_secondary_source").get()
            if s_src not in MOTOR_DRIVER_SOURCES:
                s_src = s_def
            try:
                mix = float(getattr(self, f"mb_{axis}_mix_percent").get())
            except (tk.TclError, ValueError):
                mix = mix_def
            try:
                lag = float(getattr(self, f"mb_{axis}_offset_ms").get())
            except (tk.TclError, ValueError):
                lag = lag_def
            try:
                damp = float(getattr(self, f"mb_{axis}_damping").get())
            except (tk.TclError, ValueError):
                damp = damp_def
            self.motorbunny_control.configure_channel(
                axis,
                enabled=bool(getattr(self, f"mb_{axis}_enabled").get()),
                minimum=lo,
                maximum=hi,
                primary_source=p_src,
                primary_invert=bool(getattr(self, f"mb_{axis}_primary_invert").get()),
                secondary_source=s_src,
                secondary_invert=bool(getattr(self, f"mb_{axis}_secondary_invert").get()),
                mix_percent=mix,
                offset_ms=lag,
                damping_seconds=damp,
            )

    def _pull_motorbunny_ranges_to_vars(self) -> None:
        ctrl = getattr(self, "motorbunny_control", None)
        if ctrl is None:
            return
        for axis in MOTOR_AXES:
            lo_pct, hi_pct = ctrl.range_bounds(axis)
            lo = round(lo_pct / 100.0, 4)
            hi = round(hi_pct / 100.0, 4)
            min_var = getattr(self, f"mb_{axis}_min", None)
            max_var = getattr(self, f"mb_{axis}_max", None)
            if min_var is not None:
                try:
                    if abs(float(min_var.get()) - lo) > 1e-4:
                        min_var.set(lo)
                except (tk.TclError, ValueError):
                    min_var.set(lo)
            if max_var is not None:
                try:
                    if abs(float(max_var.get()) - hi) > 1e-4:
                        max_var.set(hi)
                except (tk.TclError, ValueError):
                    max_var.set(hi)

    def _save_settings(self) -> None:
        self._pull_motorbunny_ranges_to_vars()
        codec = self._settings_codec()
        for axis in PRIMARY_PULSE_AXES:
            mix_var = getattr(self, f"{axis}_mix_percent", None)
            if mix_var is None:
                continue
            try:
                mix_pct = min(100.0, max(0.0, float(mix_var.get())))
                ratio_var = getattr(self, f"{axis}_ratio")
                float(ratio_var.get())
            except (TypeError, ValueError, tk.TclError):
                continue
            ratio_var.set(round(100.0 / max(10.0, mix_pct), 2) if mix_pct > 0 else 10.0)
        selections = {name: getattr(self, name).get() for name in codec.selection_names}
        values = codec.encode(
            {name: getattr(self, name).get() for name in codec.fields},
            {attr: getattr(self, attr) for attr in STATE_KEYS.values()},
            self.axis_router.enabled_axes(), self.authored_routing_mode.get(), selections)
        for axis in PRIMARY_PULSE_AXES:
            if getattr(self, f"{axis}_mix_percent", None) is None:
                continue
            def_p_src, def_p_inv, def_s_src, def_s_inv, def_mix = PULSE_CHANNEL_DEFAULTS[axis]
            p_src = getattr(self, f"{axis}_primary_source").get()
            p_inv = bool(getattr(self, f"{axis}_primary_invert").get())
            s_src = getattr(self, f"{axis}_secondary_source").get()
            s_inv = bool(getattr(self, f"{axis}_secondary_invert").get())
            mix_pct = float(getattr(self, f"{axis}_mix_percent").get())
            if p_src != def_p_src:
                values[f"{axis}_primary_source"] = p_src
            if p_inv != def_p_inv:
                values[f"{axis}_primary_invert"] = p_inv
            if s_src != def_s_src:
                values[f"{axis}_secondary_source"] = s_src
            if s_inv != def_s_inv:
                values[f"{axis}_secondary_invert"] = s_inv
            if abs(mix_pct - def_mix) > 1e-6:
                values[f"{axis}_mix_percent"] = mix_pct
        sym_profiles = getattr(self, "_director_symphony_mix_profiles", None)
        if isinstance(sym_profiles, dict) and sym_profiles != self._default_symphony_mix_profiles():
            values["director_symphony_mix_profiles"] = sym_profiles
        if hasattr(self, "director_symphony_mix") and self.director_symphony_mix.get() != "Balanced Classic":
            values["director_symphony_mix"] = self.director_symphony_mix.get()
        act_engine = getattr(self, "activity_rules_engine", None)
        if act_engine is not None:
            serialized = rules_to_list(act_engine.rules)
            if serialized != rules_to_list(default_activity_rules()):
                values["activity_rules"] = serialized
        if hasattr(self, "motorbunny_control"):
            mb_values: dict[str, object] = {}
            for key, default in (
                ("mb_backend", BACKEND_AUTO),
                ("mb_intiface_url", "ws://127.0.0.1:12345"),
                ("mb_ble_filter", BLE_FILTER_AUTO),
                ("mb_preferred_device", ""),
                ("mb_source_mode", "vector"),
                ("mb_twirl_direction", "cw"),
            ):
                val = getattr(self, key).get()
                if val != default:
                    mb_values[key] = val
            for axis in MOTOR_AXES:
                p_def, pi_def, s_def, si_def, mix_def, lag_def, damp_def = MOTOR_CHANNEL_DEFAULTS[axis]
                if not bool(getattr(self, f"mb_{axis}_enabled").get()):
                    mb_values[f"mb_{axis}_enabled"] = False
                for key, default in ((f"mb_{axis}_min", 0.0), (f"mb_{axis}_max", 1.0),
                                     (f"mb_{axis}_mix_percent", mix_def),
                                     (f"mb_{axis}_offset_ms", lag_def),
                                     (f"mb_{axis}_damping", damp_def)):
                    try:
                        val = float(getattr(self, key).get())
                    except (tk.TclError, ValueError):
                        val = default
                    if abs(val - default) > 1e-6:
                        mb_values[key] = val
                for key, default in ((f"mb_{axis}_primary_source", p_def), (f"mb_{axis}_secondary_source", s_def)):
                    val = getattr(self, key).get()
                    if val != default:
                        mb_values[key] = val
                if bool(getattr(self, f"mb_{axis}_primary_invert").get()) != pi_def:
                    mb_values[f"mb_{axis}_primary_invert"] = bool(getattr(self, f"mb_{axis}_primary_invert").get())
                if bool(getattr(self, f"mb_{axis}_secondary_invert").get()) != si_def:
                    mb_values[f"mb_{axis}_secondary_invert"] = bool(getattr(self, f"mb_{axis}_secondary_invert").get())
            if mb_values:
                values["motorbunny"] = mb_values
        save_settings(values)

    def _director_profile_fields(self, kind: str) -> tuple:
        if kind == "texture":
            return self.TEXTURE_PROFILE_FIELDS
        if kind == "variation":
            return self.VARIATION_PROFILE_FIELDS
        if kind == "top_focus":
            return self.TOP_FOCUS_PROFILE_FIELDS
        if kind == "bottom_focus":
            return self.BOTTOM_FOCUS_PROFILE_FIELDS
        if kind == "symphony_mix":
            return self.SYMPHONY_MIX_PROFILE_FIELDS
        raise ValueError("unknown Director profile kind")

    def _director_profile_snapshot(self, kind: str) -> dict:
        return {name: getattr(self, name).get() for name in self._director_profile_fields(kind)}

    def _director_profile_matches(self, kind: str, profile: dict) -> bool:
        current = self._director_profile_snapshot(kind)
        for name, expected in profile.items():
            if name not in current:
                continue  # saved by an older build under another kind (e.g. reversal in Texture)
            actual = current.get(name)
            if isinstance(actual, (int, float)) and not isinstance(actual, bool):
                try:
                    if abs(float(actual) - float(expected)) > 1e-4:
                        return False
                except (TypeError, ValueError):
                    return False
            elif actual != expected:
                return False
        return True

    def _active_director_profile(self, kind: str) -> str:
        if kind == "texture":
            profiles, names = self._director_texture_profiles, self.TEXTURE_PROFILE_NAMES
        elif kind == "variation":
            profiles, names = self._director_variation_profiles, self.VARIATION_PROFILE_NAMES
        elif kind == "top_focus":
            profiles, names = self._director_top_focus_profiles, self.TOP_FOCUS_PROFILE_NAMES
        elif kind == "bottom_focus":
            profiles, names = self._director_bottom_focus_profiles, self.BOTTOM_FOCUS_PROFILE_NAMES
        elif kind == "symphony_mix":
            profiles, names = self._director_symphony_mix_profiles, self.SYMPHONY_MIX_PROFILE_NAMES
        else:
            return "Custom"
        # The label last applied or captured wins while it still matches: two saved presets can
        # be identical, and the first match (Still before Wild) is not what was asked for.
        selected = getattr(self, f"director_{kind}").get()
        profile = profiles.get(selected)
        if profile and self._director_profile_matches(kind, profile):
            return selected
        for label in names:
            profile = profiles.get(label)
            if profile and self._director_profile_matches(kind, profile):
                return label
        return "Custom"

    def _refresh_director_profile_status(self) -> None:
        for label, var in self._director_texture_status_vars.items():
            var.set("Saved" if label in self._director_texture_profiles else "—")
        for label, var in self._director_variation_status_vars.items():
            var.set("Saved" if label in self._director_variation_profiles else "—")
        for label, var in self._director_top_focus_status_vars.items():
            var.set("Saved" if label in self._director_top_focus_profiles else "—")
        for label, var in self._director_bottom_focus_status_vars.items():
            var.set("Saved" if label in self._director_bottom_focus_profiles else "—")
        for label, var in self._director_symphony_mix_status_vars.items():
            var.set("Saved" if label in self._director_symphony_mix_profiles else "—")
        self._refresh_active_preset_highlights()

    def _refresh_active_preset_highlights(self) -> None:
        buttons = getattr(self, "_director_apply_buttons", None)
        if not buttons:
            return
        active: dict[str, str] = {}
        for kind in ("texture", "variation", "symphony_mix"):
            try:
                active[kind] = self._active_director_profile(kind)
            except tk.TclError:
                active[kind] = "Custom"
        for (kind, label), btn in buttons.items():
            try:
                if not btn.winfo_exists():
                    continue
                if active.get(kind) == label:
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
            except tk.TclError:
                continue

    def _capture_director_profile(self, kind: str, label: str) -> None:
        if kind == "texture":
            self._director_texture_profiles[label] = self._director_profile_snapshot(kind)
            self.director_texture.set(label)
        elif kind == "variation":
            self._director_variation_profiles[label] = self._director_profile_snapshot(kind)
            self.director_variation.set(label)
        elif kind == "top_focus":
            self._director_top_focus_profiles[label] = self._director_profile_snapshot(kind)
            self.director_top_focus.set(label)
        elif kind == "bottom_focus":
            self._director_bottom_focus_profiles[label] = self._director_profile_snapshot(kind)
            self.director_bottom_focus.set(label)
        elif kind == "symphony_mix":
            self._director_symphony_mix_profiles[label] = self._director_profile_snapshot(kind)
            self.director_symphony_mix.set(label)
            self.pulse_symphony_preset.set(label)
        else:
            raise ValueError("unknown Director profile kind")
        self._save_settings()
        self._refresh_director_profile_status()
        self.director_semantic_status.set(f"{label} {kind} profile captured and saved")

    def _apply_director_profile(self, kind: str, label: str) -> None:
        if kind == "texture":
            profiles = self._director_texture_profiles
        elif kind == "variation":
            profiles = self._director_variation_profiles
        elif kind == "top_focus":
            profiles = self._director_top_focus_profiles
        elif kind == "bottom_focus":
            profiles = self._director_bottom_focus_profiles
        elif kind == "symphony_mix":
            profiles = self._director_symphony_mix_profiles
        else:
            raise ValueError("unknown Director profile kind")
        profile = profiles.get(label)
        if not profile:
            return
        if not getattr(self, "_applying_activity_rule", False):
            self.activity_rules_engine.notify_manual_override()
        owned = set(self._director_profile_fields(kind))
        for name, value in profile.items():
            if name in owned:  # an older preset may hold another kind's fields
                getattr(self, name).set(value)
        if kind == "texture":
            self.director_texture.set(label)
            self.apply_config()
        elif kind == "variation":
            self.director_variation.set(label)
            self._variety_toggle()
            self.apply_config()
        elif kind == "top_focus":
            self.director_top_focus.set(label)
            self.apply_config()
        elif kind == "symphony_mix":
            self.director_symphony_mix.set(label)
            self.pulse_symphony_preset.set(label)
            self.apply_config()
        else:
            self.director_bottom_focus.set(label)
            self.apply_config()
        self._save_settings()
        self._refresh_director_profile_status()

    PRIMARY_SPATIAL_MODELS = {
        "top_moving_focus": "Moving focus",
        "top_depth_spread": "Depth spread",
        "top_split_stroke_cascade": "Split-Stroke Cascade",
        "top_howl_positional": "Howl Positional",
        "top_howl_dynamic": "Howl Dynamic",
        "top_custom": "Custom",
    }

    def _primary_spatial_choice(self) -> str:
        model = self.four_phase_spatial_model.get()
        return next((key for key, value in self.PRIMARY_SPATIAL_MODELS.items()
                     if value == model), "top_moving_focus")

    def _sync_primary_spatial(self, *_args) -> None:
        choice = self._primary_spatial_choice()
        self.director_primary_spatial.set(choice)
        if hasattr(self, "split_stroke_enabled"):
            if choice == "top_split_stroke_cascade" and not self.split_stroke_enabled.get():
                self.split_stroke_enabled.set(True)
            elif choice != "top_split_stroke_cascade" and self.split_stroke_enabled.get():
                self.split_stroke_enabled.set(False)

    def _set_director_primary_spatial(self, choice: str) -> None:
        if choice not in self.PRIMARY_SPATIAL_MODELS:
            raise ValueError("unknown primary spatial choice")
        self.four_phase_spatial_model.set(self.PRIMARY_SPATIAL_MODELS[choice])
        self.director_primary_spatial.set(choice)
        self.apply_config()
        self._save_settings()

    def _apply_semantic_tempo(self, scale: float) -> None:
        try:
            duration = 0.0 if scale == 1.0 else float(self.modifier_tempo_duration_seconds.get())
            self._start_director_tempo_window(scale, duration)
        except (ValueError, tk.TclError) as exc:
            self.director_semantic_status.set(str(exc))
            messagebox.showerror("Authored tempo", str(exc), parent=self._director_semantic_window)
        else:
            self.director_semantic_status.set("Authored tempo restored to 1×" if scale == 1.0
                                            else f"Temporary authored tempo {scale:g}× for {duration:g} s")

    def show_director_semantic_window(self) -> None:
        self.select_area("Semantic profiles")

    def _preset_snapshot(self) -> dict:
        return {name: getattr(self, name).get()
                for name in self.FOUR_PHASE_PRESET_FIELDS}

    def _baseline_preset(self) -> dict:
        baseline = self._preset_snapshot()
        baseline.update({
            "four_phase_spatial_model": "Moving focus",
            "four_phase_tip_retention": .80,
            "four_phase_spread_softness": .20,
            "four_phase_full_depth_capture": .05,
            "four_phase_return_depth": .30,
            "four_phase_invert": False,
            "four_phase_volume_ceiling": .85,
            "four_phase_volume_modulation": False,
            "four_phase_crossover_width": .50,
            "four_phase_crossover_curve": "Linear",
            "four_phase_crossover_sharpness": 1.0,
            "four_phase_adaptive_crossover": False,
            "four_phase_directional_trajectory": False,
            "four_phase_spatial_curve": "Linear",
            "four_phase_spatial_blend": 0.0,
            "four_phase_reversal_emphasis": False,
            "four_phase_stroke_phase_texture": False,
            "electrode_order": "ABCD",
        })
        return baseline

    def _capture_preset(self, slot: str) -> None:
        self._preset_slots[slot] = self._preset_snapshot()
        self._preset_active = slot
        name = self.preset_a_name.get() if slot == "A" else self.preset_b_name.get()
        self.preset_status.set(f"Captured and active: {slot} — {name}")
        self._save_settings()

    def _apply_preset(self, slot: str) -> None:
        target = self._baseline_preset() if slot == "Baseline" else self._preset_slots.get(slot)
        if not target:
            self.preset_status.set(f"Preset {slot} is empty; capture it first")
            return
        duration = max(.1, min(10.0, self.preset_transition_seconds.get()))
        self._preset_transition = (self._preset_snapshot(), target.copy(),
                                   time.monotonic(), duration, slot)
        self._preset_active = slot
        self.preset_status.set(f"Transitioning to {slot}")
        self._preset_transition_tick()

    def _preset_transition_tick(self) -> None:
        if self._preset_transition is None:
            return
        start, target, started, duration, slot = self._preset_transition
        progress = min(1.0, max(0.0, (time.monotonic() - started) / duration))
        eased = progress * progress * (3.0 - 2.0 * progress)
        for name in self.FOUR_PHASE_PRESET_FIELDS:
            old, new = start.get(name), target.get(name)
            if old is None or new is None:
                continue
            if isinstance(old, bool) or isinstance(new, bool) or isinstance(old, str):
                value = new if progress >= .5 else old
            else:
                value = old + (new - old) * eased
            getattr(self, name).set(value)
        self.preset_status.set(f"Transitioning to {slot}: {progress * 100:.0f}%")
        if progress < 1.0:
            self.root.after(20, self._preset_transition_tick)
        else:
            self._preset_transition = None
            label = ("Baseline" if slot == "Baseline" else
                     (self.preset_a_name.get() if slot == "A" else self.preset_b_name.get()))
            self.preset_status.set(f"Active: {slot} — {label}")

    def _toggle_ab_preset(self) -> None:
        self._apply_preset("B" if self._preset_active == "A" else "A")

    def _preset_matches(self, target: dict) -> bool:
        current = self._preset_snapshot()
        for name in self.FOUR_PHASE_PRESET_FIELDS:
            left, right = current.get(name), target.get(name)
            if isinstance(left, (int, float)) and not isinstance(left, bool):
                if abs(float(left) - float(right)) > 1e-4:
                    return False
            elif left != right:
                return False
        return True

    def show_preset_window(self) -> None:
        self.select_area("Presets A/B")

    def _send_sample(self, sample: OutputSample) -> None:
        with self._input_lock:
            if not self._input_ready or sample.calculated_at < self._input_epoch:
                return
            self._submit_sample(sample)

    def _submit_sample(self, sample: OutputSample) -> None:
        result = self.output_composer.compose(sample, self._output_config)
        with self._four_phase_live_lock:
            self._four_phase_live_output = result.spatial_output
        with self._outgoing_volume_lock:
            self._outgoing_volumes = result.outgoing_volumes
            overrides = result.primary_overrides or {}
            self._outgoing_pulse = tuple(overrides.get(axis, value) for axis, value in
                                         zip(("C0", "P0", "P3", "P1"), result.primary_args[4:]))
        vol_scale = float(self.engine.volume)
        vol_norm = (result.outgoing_volumes[0] / vol_scale) if vol_scale > 1e-9 else 0.0
        c0, p0, p3, p1 = self._outgoing_pulse
        self.motorbunny_control.observe_drivers(time.monotonic(), {
            "Ramp level": min(1.0, max(0.0, float(self.engine.frequency_ramp_level))),
            "Speed": min(1.0, max(0.0, sample.speed_percent / 100.0)),
            "L0 position": min(1.0, max(0.0, sample.output_l0)),
            "Alpha": min(1.0, max(0.0, result.primary_args[0])),
            "Beta": min(1.0, max(0.0, result.primary_args[1])),
            "Volume": min(1.0, max(0.0, vol_norm)),
            "Carrier (C0)": min(1.0, max(0.0, c0)),
            "Pulse freq (P0)": min(1.0, max(0.0, p0)),
            "Pulse rise (P3)": min(1.0, max(0.0, p3)),
            "Pulse width (P1)": min(1.0, max(0.0, p1)),
        })
        self._status_updates.put((self.top_spatial_gain_display, result.gain_displays[0]))
        self._status_updates.put((self.bottom_spatial_gain_display, result.gain_displays[1]))
        if hasattr(self, "movement_conductor"):
            self.movement_conductor.ingest_l0(sample.output_l0)
        self.restim_sender.submit(
            lambda args=result.primary_args, overrides=result.primary_overrides:
                self.restim.send_primary(*args, overrides=overrides))
        self.prostate_sender.submit(
            lambda args=result.prostate_args: self.prostate_restim.send_prostate(*args))
        capture = self._send_capture_log
        if capture is not None:
            pos_s = self.timeline.position_seconds()
            media_ms = None if pos_s is None else int(round(pos_s * 1000.0))
            active = (
                self.event_engine.active_event_names(media_ms)
                + self.event_engine.active_trigger_names(sample.due_at)
            )
            capture.write_sample(
                media_ms=media_ms,
                events_on=bool(self._output_config.director_events_enabled),
                active=active,
                V0=result.outgoing_volumes[0],
                C0=c0,
                P0=p0,
                P3=p3,
                P1=p1,
                S1=overrides.get("S1"),
                Vp=result.outgoing_volumes[1],
            )

    def _receive_l0(self, value: float, interval_ms: int = 0, received_at: float | None = None) -> None:
        now = time.monotonic() if received_at is None else float(received_at)
        with self._input_lock:
            if self._direct_input is None:
                self._prepare_local_input(value, now)
                self.input_pipeline.receive_authored(value, interval_ms, now)
                self.vacuglide_control.motion.receive(value, interval_ms, now)
                self._handy_l0_seen = now
                self.handy_live.receive(value, interval_ms, now)
                self.activity_rules_engine.observe_l0(value, now)

    def _activity_rules_changed(self) -> None:
        try:
            self.activity_rules_engine.min_hold_seconds = max(1.0, float(self.activity_rules_min_hold.get()))
        except (tk.TclError, ValueError):
            pass
        try:
            self.activity_rules_engine.stale_rotate_enabled = bool(self.activity_rules_stale_rotate_enabled.get())
            self.activity_rules_engine.stale_rotate_seconds = max(10.0, float(self.activity_rules_stale_rotate_seconds.get()))
        except (tk.TclError, ValueError):
            pass
        if not self.activity_rules_enabled.get():
            self.activity_rules_engine.reset_state()
            self.activity_rules_status.set("Auto-switch off")
        self._save_settings()

    def _reset_activity_rules(self) -> None:
        self.activity_rules_engine.rules = default_activity_rules()
        self.activity_rules_engine.reset_state()
        self.activity_rules_status.set("Rules reset to defaults")
        self._save_settings()

    def _open_activity_rules_editor(self) -> None:
        def _on_save(updated):
            self.activity_rules_engine.rules = updated
            self.activity_rules_engine.reset_state()
            self._save_settings()

        prostate_modes = (PROSTATE_CLASSIC,) + tuple(m.value for m in MotionMode)
        effect_names = tuple(dict.fromkeys(list(self.EFFECTS) + list(self.DIRECTOR_EVENT_CATALOG.keys())))
        open_activity_rules_editor(
            self.root,
            self.activity_rules_engine.rules,
            spatial_options=tuple(self.PRIMARY_SPATIAL_MODELS.values()),
            secondary_spatial_options=tuple(self.BOTTOM_FOCUS_PROFILE_NAMES),
            top_focus_options=tuple(self.TOP_FOCUS_PROFILE_NAMES),
            prostate_mode_options=prostate_modes,
            texture_options=tuple(self.TEXTURE_PROFILE_NAMES),
            variation_options=tuple(self.VARIATION_PROFILE_NAMES),
            symphony_options=tuple(self.SYMPHONY_MIX_PROFILE_NAMES),
            harmony_options=tuple(HARMONY_LABELS),
            effect_options=effect_names,
            on_save=_on_save,
        )

    def _apply_activity_rule(self, rule) -> None:
        self._applying_activity_rule = True
        try:
            if rule.primary_spatial and rule.primary_spatial in SPATIAL_MODELS:
                self.four_phase_spatial_model.set(rule.primary_spatial)
            if rule.secondary_spatial and rule.secondary_spatial in self.BOTTOM_FOCUS_PROFILE_NAMES:
                self.director_bottom_focus.set(rule.secondary_spatial)
            if rule.top_focus and rule.top_focus in self.TOP_FOCUS_PROFILE_NAMES:
                self.director_top_focus.set(rule.top_focus)
            if rule.prostate_mode:
                valid_pm = {PROSTATE_CLASSIC} | {m.value for m in MotionMode}
                if rule.prostate_mode in valid_pm:
                    self.prostate_mode.set(rule.prostate_mode)
            if rule.texture and rule.texture in self._director_texture_profiles:
                self._apply_director_profile("texture", rule.texture)
            if rule.variation and rule.variation in self._director_variation_profiles:
                self._apply_director_profile("variation", rule.variation)
            if rule.symphony_mix:
                if rule.symphony_mix in self._director_symphony_mix_profiles:
                    self._apply_director_profile("symphony_mix", rule.symphony_mix)
                elif rule.symphony_mix in PULSE_SYMPHONY_PRESETS:
                    self.apply_pulse_symphony_preset(rule.symphony_mix)
            if rule.prostate_harmony and rule.prostate_harmony in HARMONY_LABELS:
                self.prostate_harmony_style.set(rule.prostate_harmony)
            self.applier.commit()
            if rule.entry_effect:
                try:
                    self._play_effect({"effect": rule.entry_effect})
                except Exception:
                    pass
        finally:
            self._applying_activity_rule = False

    def _lookahead_windows_for_rules(self) -> list[tuple[float, dict]]:
        if self.timeline.snapshot().get("synced"):
            return self.timeline.lookahead_windows(horizon=24.0, window_s=8.0, step_s=1.0)
        if self.mfp_lookahead.verified():
            return self.mfp_lookahead.lookahead_windows(horizon=24.0, window_s=8.0, step_s=1.0)
        return []

    def _tick_activity_rules(self) -> None:
        try:
            self.activity_rules_engine.min_hold_seconds = max(1.0, float(self.activity_rules_min_hold.get()))
        except (tk.TclError, ValueError):
            pass
        try:
            self.activity_rules_engine.stale_rotate_enabled = bool(self.activity_rules_stale_rotate_enabled.get())
            self.activity_rules_engine.stale_rotate_seconds = max(10.0, float(self.activity_rules_stale_rotate_seconds.get()))
        except (tk.TclError, ValueError):
            pass
        timeline_snap = self._timeline_or_lookahead_snapshot()
        director_locked = bool(
            not self.activity_rules_allow_with_director.get()
            and getattr(self, "director_server", None)
            and self.director_server.guard.status().get("locked")
        )
        lookahead_wins = self._lookahead_windows_for_rules() if self.activity_rules_enabled.get() else None
        triggered = self.activity_rules_engine.evaluate(
            timeline_snap,
            enabled=bool(self.activity_rules_enabled.get()),
            director_locked=director_locked,
            lookahead_windows=lookahead_wins,
        )
        feat = self.activity_rules_engine.last_features
        self.activity_rules_metrics.set(feat.summary() if feat else "Waiting for motion…")
        self.activity_rules_status.set(self.activity_rules_engine.last_status)
        if triggered is not None:
            self._apply_activity_rule(triggered)

    def _receive_generated_l0(self, value: float, interval_ms: int = 0,
                              received_at: float | None = None) -> None:
        now = time.monotonic() if received_at is None else float(received_at)
        with self._input_lock:
            if self._direct_input is None:
                self._prepare_local_input(value, now)
                self.input_pipeline.receive_generated(value, interval_ms, now)

    @staticmethod
    def _parse_reverse(value):
        """True/False from a bool or 'reversed'/'normal' (and on/off, true/false); None if not understood."""
        if isinstance(value, bool):
            return value
        text = str(value).strip().lower()
        if text in ("reversed", "reverse", "on", "true"):
            return True
        if text in ("normal", "off", "false"):
            return False
        return None

    def _primary_l0_direction_state(self) -> dict:
        return {"reverse_l0": bool(self.four_phase_invert.get()), "four_phase_only": True}

    def _set_primary_l0_direction(self, body: dict) -> tuple[int, dict]:
        """POST /v1/primary/l0-direction {"reverse_l0": bool}: the 4-phase primary spatial path direction."""
        body = body if isinstance(body, dict) else {}
        reverse = self._parse_reverse(body.get("reverse_l0")) if "reverse_l0" in body else None
        if reverse is None:
            return 400, {"ok": False, "error": "reverse_l0 must be true or false"}
        self.four_phase_invert.set(reverse)
        self.applier.commit()
        return 200, {"ok": True, "primary_l0_direction": self._primary_l0_direction_state()}

    def _pulse_speed_curve_state(self) -> dict:
        try:
            p0_max = clamp_p0_max(self.restim_p0_max_hz.get())
        except tk.TclError:
            p0_max = DEFAULT_P0_MAX_HZ
        return {"enabled": bool(self.pulse_speed_curve.get()), "p0_max_hz": p0_max,
                "range_hz": [P0_RANGE_MIN_HZ, P0_RANGE_MAX_HZ]}

    def _set_pulse_speed_curve(self, body: dict) -> tuple[int, dict]:
        """POST /v1/pulse/speed-curve {"enabled": bool, "p0_max_hz": number (optional)}."""
        body = body if isinstance(body, dict) else {}
        if "enabled" not in body and "p0_max_hz" not in body:
            return 400, {"ok": False, "error": "send enabled and/or p0_max_hz"}
        enabled = None
        if "enabled" in body:
            enabled = self._parse_reverse(body.get("enabled"))
            if enabled is None:
                return 400, {"ok": False, "error": "enabled must be true or false"}
        p0_max = None
        if "p0_max_hz" in body:
            try:
                wanted = float(body.get("p0_max_hz"))
            except (TypeError, ValueError):
                return 400, {"ok": False, "error": "p0_max_hz must be a number"}
            if wanted != wanted:
                return 400, {"ok": False, "error": "p0_max_hz must be a number"}
            p0_max = clamp_p0_max(wanted)
        if enabled is not None:
            self.pulse_speed_curve.set(enabled)
        if p0_max is not None:
            self.restim_p0_max_hz.set(p0_max)
        self.applier.commit()
        return 200, {"ok": True, "pulse_speed_curve": self._pulse_speed_curve_state()}

    def _pulse_texture_state(self) -> dict:
        try:
            restless = int(round(min(100.0, max(0.0, float(self.pulse_restless.get())))))
        except (tk.TclError, ValueError):
            restless = 0
        label = next((name for name, pct in RESTLESS_PRESETS.items() if pct == restless), "custom")
        return {"duty_cycle": bool(self.pulse_duty_cycle.get()), "restless": restless,
                "restless_label": label, "restless_presets": dict(RESTLESS_PRESETS),
                "shiver_available": "shiver" in self.DIRECTOR_EVENT_CATALOG}

    def _set_pulse_texture(self, body: dict) -> tuple[int, dict]:
        """POST /v1/pulse/texture {"duty_cycle": bool, "restless": preset|0-100, "shiver": true}."""
        body = body if isinstance(body, dict) else {}
        if not any(key in body for key in ("duty_cycle", "restless", "shiver")):
            return 400, {"ok": False, "error": "send duty_cycle, restless and/or shiver"}
        duty = None
        if "duty_cycle" in body:
            duty = self._parse_reverse(body.get("duty_cycle"))
            if duty is None:
                return 400, {"ok": False, "error": "duty_cycle must be true or false"}
        restless = None
        if "restless" in body:
            restless = resolve_restless(body.get("restless"))
            if restless is None:
                return 400, {"ok": False, "error": "restless must be off, low, medium, high or 0-100"}
        shiver = None
        if "shiver" in body:
            shiver = self._parse_reverse(body.get("shiver"))
            if shiver is None:
                return 400, {"ok": False, "error": "shiver must be true"}
        if duty is not None:
            self.pulse_duty_cycle.set(duty)
        if restless is not None:
            self.pulse_restless.set(float(restless))
        if duty is not None or restless is not None:
            self.applier.commit()
        response = {"ok": True}
        if shiver:
            status, event = self._trigger_director_event({"event": "shiver"})
            response["shiver"] = event
            if status >= 400:
                response["ok"] = duty is not None or restless is not None
                response["error"] = event.get("error", "shiver could not start")
                if not response["ok"]:
                    response["pulse_texture"] = self._pulse_texture_state()
                    return status, response
        response["pulse_texture"] = self._pulse_texture_state()
        return 200, response

    def _prostate_control_state(self) -> dict:
        """Prostate control mode (Classic or Mode 1-4) and the Prostate-only L0 reverse."""
        mode = prostate_mode_from_setting(self.prostate_mode.get())
        modes = list(MotionMode)
        options = [{"key": "classic", "value": PROSTATE_CLASSIC, "label": "Classic"}]
        options += [{"key": f"mode_{i}", "value": m.value, "label": f"{i} \u00b7 {m.value}"}
                    for i, m in enumerate(modes, 1)]
        return {
            "mode": mode.value if mode is not None else PROSTATE_CLASSIC,
            "key": f"mode_{modes.index(mode) + 1}" if mode is not None else "classic",
            "reverse_l0": bool(self.prostate_reverse.get()),
            "status": self.prostate_mode_status.get(),
            "options": options,
        }

    @staticmethod
    def _resolve_prostate_mode(raw):
        """'classic', 'mode_1'..'mode_4', 1-4, a MotionMode value or 'Classic prostate' -> saved value or None."""
        modes = list(MotionMode)
        if isinstance(raw, int) and not isinstance(raw, bool) and 1 <= raw <= len(modes):
            return modes[raw - 1].value
        text = str(raw or "").strip()
        low = text.lower().replace("-", " ").replace("_", " ")
        if low in ("classic", "classic prostate", "prostate classic"):
            return PROSTATE_CLASSIC
        for i, m in enumerate(modes, 1):
            if low in (f"mode {i}", str(i), m.value.lower().replace("-", " ").replace("_", " ")) or text == m.value:
                return m.value
        return None

    def _set_prostate_control(self, body: dict) -> tuple[int, dict]:
        """POST /v1/prostate/control {"prostate_mode": ..., "reverse_l0": bool}; either field may be sent alone."""
        body = body if isinstance(body, dict) else {}
        mode = None
        if "prostate_mode" in body:
            mode = self._resolve_prostate_mode(body.get("prostate_mode"))
            if mode is None:
                return 400, {"ok": False, "error": "unknown prostate_mode",
                             "modes": ["classic"] + [f"mode_{i}" for i in range(1, len(MotionMode) + 1)]}
        reverse = None
        if "reverse_l0" in body:
            reverse = self._parse_reverse(body.get("reverse_l0"))
            if reverse is None:
                return 400, {"ok": False, "error": "reverse_l0 must be true or false"}
        if mode is None and reverse is None:
            return 400, {"ok": False, "error": "send prostate_mode and/or reverse_l0"}
        if mode is not None:
            self.prostate_mode.set(mode)
        if reverse is not None:
            self.prostate_reverse.set(reverse)
        self.applier.commit()
        return 200, {"ok": True, "prostate_control": self._prostate_control_state()}

    SYNC_TRIM_LIMIT_MS = 500

    def _sync_trim_ms(self) -> int:
        try:
            trim = int(self.l0_sync_trim_ms.get())
        except (tk.TclError, ValueError):
            trim = 0
        return max(-self.SYNC_TRIM_LIMIT_MS, min(self.SYNC_TRIM_LIMIT_MS, trim))

    def _effective_lookahead(self) -> float:
        """Look-ahead delay plus the sync trim (never below the engine's 0.05 s minimum)."""
        try:
            base = float(self.lookahead.get())
        except (tk.TclError, ValueError):
            base = 2.0
        trim = self._sync_trim_ms()
        effective = max(0.05, base + trim / 1000.0)
        if trim == 0:
            self.l0_sync_status.set("in sync with the look-ahead delay")
        else:
            self.l0_sync_status.set(f"{abs(trim)} ms {'later' if trim > 0 else 'earlier'} · "
                                    f"effective delay {effective:.3f} s")
        return effective

    def _l0_sync_state(self) -> dict:
        try:
            base = float(self.lookahead.get())
        except (tk.TclError, ValueError):
            base = 2.0
        trim = self._sync_trim_ms()
        return {"trim_ms": trim, "lookahead_ms": round(base * 1000),
                "effective_ms": round(max(0.05, base + trim / 1000.0) * 1000),
                "range_ms": [-self.SYNC_TRIM_LIMIT_MS, self.SYNC_TRIM_LIMIT_MS]}

    def _set_l0_sync(self, body: dict) -> tuple[int, dict]:
        """POST /v1/l0/sync-trim {"trim_ms": n} (absolute) or {"delta_ms": n}; + = strokes later vs the video."""
        body = body if isinstance(body, dict) else {}
        key = "trim_ms" if "trim_ms" in body else "delta_ms" if "delta_ms" in body else None
        value = body.get(key) if key else None
        if key is None or isinstance(value, bool) or not isinstance(value, (int, float)) \
                or not math.isfinite(value):
            return 400, {"ok": False, "error": "send trim_ms or delta_ms as a number of milliseconds"}
        wanted = int(round(value)) + (self._sync_trim_ms() if key == "delta_ms" else 0)
        trim = max(-self.SYNC_TRIM_LIMIT_MS, min(self.SYNC_TRIM_LIMIT_MS, wanted))
        self.l0_sync_trim_ms.set(trim)
        self.applier.commit()
        return 200, {"ok": True, "clamped": trim != wanted, "l0_sync": self._l0_sync_state()}

    def _l0_shaping_state(self) -> dict:
        """Current incoming L0 shaping, as reported by /v1/state and /v1/remote/state."""
        mode = normalize_shaping_mode(self.l0_shaping_mode.get())
        try:
            strength = min(100, max(0, int(self.l0_shaping_strength_percent.get())))
        except (tk.TclError, ValueError):
            strength = 50
        bias_mode = normalize_bias_mode(self.l0_bias_mode.get())
        effective_bias = effective_bias_for_focus(bias_mode, self.director_top_focus.get())
        try:
            bias_strength = min(100, max(0, int(self.l0_bias_strength_percent.get())))
        except (tk.TclError, ValueError):
            bias_strength = 100
        shaper = self.input_pipeline.shaper
        return {
            "mode": mode,
            "key": SHAPING_KEY_BY_MODE[mode],
            "strength_percent": strength,
            "bias_mode": bias_mode,
            "bias_key": KEY_BY_BIAS[bias_mode],
            "effective_bias_mode": effective_bias,
            "effective_bias_key": KEY_BY_BIAS[effective_bias],
            "bias_strength_percent": bias_strength,
            "active": bool(shaper.active),
            "added_delay_ms": round(shaper.nominal_lag_ms()),
            "status": self.l0_shaping_status.get(),
            "options": [{"key": SHAPING_KEY_BY_MODE[m], "label": m} for m in SHAPING_MODES],
            "bias_options": [{"key": KEY_BY_BIAS[b], "label": b} for b in BIAS_MODES],
            "strength_presets": dict(SHAPING_STRENGTH_PRESETS),
        }

    def _set_l0_shaping(self, body: dict) -> tuple[int, dict]:
        """POST /v1/semantic/l0-shaping {"l0_shaping": key or label, "strength_percent": 0-100 | "strength": preset}.

        Either field may be sent alone. Only smooths the incoming stroke signal; it can never raise
        a level, so it needs no epoch or band check.
        """
        body = body if isinstance(body, dict) else {}
        mode = None
        if "l0_shaping" in body:
            mode = resolve_shaping_mode(body.get("l0_shaping"))
            if mode is None:
                return 400, {"ok": False, "error": "unknown l0_shaping mode",
                             "modes": [SHAPING_KEY_BY_MODE[m] for m in SHAPING_MODES]}
        strength = None
        if "strength" in body:
            preset = str(body.get("strength") or "").strip().lower()
            if preset not in SHAPING_STRENGTH_PRESETS:
                return 400, {"ok": False, "error": "strength must be gentle, medium or strong"}
            strength = SHAPING_STRENGTH_PRESETS[preset]
        if "strength_percent" in body:
            value = body.get("strength_percent")
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) \
                    or not 0 <= value <= 100:
                return 400, {"ok": False, "error": "strength_percent must be a number from 0 to 100"}
            strength = int(round(value))
        bias_mode = None
        if "bias" in body or "bias_mode" in body:
            raw_b = body.get("bias") if "bias" in body else body.get("bias_mode")
            bias_mode = resolve_bias_name(raw_b)
            if bias_mode is None:
                return 400, {"ok": False, "error": "unknown bias mode",
                             "bias_modes": [KEY_BY_BIAS[b] for b in BIAS_MODES]}
        bias_strength = None
        if "bias_strength_percent" in body:
            bv = body.get("bias_strength_percent")
            if isinstance(bv, bool) or not isinstance(bv, (int, float)) or not math.isfinite(bv) or not 0 <= bv <= 100:
                return 400, {"ok": False, "error": "bias_strength_percent must be a number from 0 to 100"}
            bias_strength = int(round(bv))
        if mode is None and strength is None and bias_mode is None and bias_strength is None:
            return 400, {"ok": False, "error": "send l0_shaping, strength_percent, bias, and/or bias_strength_percent"}
        if mode is not None:
            self.l0_shaping_mode.set(mode)
        if strength is not None:
            self.l0_shaping_strength_percent.set(strength)
        if bias_mode is not None:
            self.l0_bias_mode.set(bias_mode)
        if bias_strength is not None:
            self.l0_bias_strength_percent.set(bias_strength)
        self.applier.commit()
        state = self._l0_shaping_state()
        self.director_semantic_status.set(f"L0 shaping: {state['status']}")
        return 200, {"ok": True, "l0_shaping": state}

    def _apply_l0_shaping(self) -> None:
        mode = normalize_shaping_mode(self.l0_shaping_mode.get())
        if mode != self.l0_shaping_mode.get():
            self.l0_shaping_mode.set(mode)
        try:
            strength = min(100, max(0, int(self.l0_shaping_strength_percent.get())))
        except (tk.TclError, ValueError):
            strength = 50
        bias_mode = normalize_bias_mode(self.l0_bias_mode.get())
        if bias_mode != self.l0_bias_mode.get():
            self.l0_bias_mode.set(bias_mode)
        effective_bias = effective_bias_for_focus(bias_mode, self.director_top_focus.get())
        try:
            bias_strength = min(100, max(0, int(self.l0_bias_strength_percent.get())))
        except (tk.TclError, ValueError):
            bias_strength = 100
        shaper = self.input_pipeline.shaper
        with self._input_lock:
            shaper.configure(mode, strength / 100.0, bias_mode=effective_bias, bias_strength=bias_strength / 100.0)
        parts = []
        if mode != AS_WRITTEN and strength > 0:
            lag = shaper.nominal_lag_ms()
            extra = (f" (~{lag:.0f} ms)" if lag >= 1 else "")
            parts.append(f"{mode} {strength}%{extra}")
        if bias_mode == BIAS_AUTO:
            parts.append(f"Auto bias -> {effective_bias}" + (f" {bias_strength}%" if effective_bias != BIAS_OFF else ""))
        elif effective_bias != BIAS_OFF and bias_strength > 0:
            parts.append(f"{effective_bias} {bias_strength}%")
        self.l0_shaping_status.set(" · ".join(parts) if parts else "As written: no shaping")
        try:
            smoothing = min(100, max(0, int(self.timeline_script_smoothing_percent.get())))
        except (tk.TclError, ValueError):
            smoothing = 0
        self.timeline.set_script_smoothing(smoothing / 100.0)
        self.timeline.set_script_bias(effective_bias, bias_strength / 100.0)

    def _prepare_local_input(self, value: float, now: float) -> None:
        if not self._input_ready:
            self.input_pipeline.reset_shaping(value, now)
            self.engine.rebase_input(value, now)
            self._input_epoch = now
            self._input_ready = True

    def neutral(self) -> None:
        VectorApp._reset_gwendolyn_band(self, "neutral")
        self.passage.reset()
        self._held_effects = []
        self.event_engine.clear_triggers()
        self.apply_config()
        self._reset_four_phase_group_delay()
        self.output_composer.reset_motion_direction()
        with self._input_lock:
            self.engine.neutral()
            # Reject live frames calculated before Neutral, as stop() does.
            self._input_epoch = time.monotonic()
            self.output_composer.reset_pulse_damping()
        neutral_volume = self.volume.get()
        with self._outgoing_volume_lock:
            self._outgoing_volumes = (neutral_volume, neutral_volume)
            self._outgoing_pulse = (0.5,) * 4
        self.restim_sender.submit(
            lambda: self.restim.send_primary(
                0.5, 0.5, (0.5, 0.5, 0.5, 0.5), neutral_volume, 0.5, 0.5, 0.5, 0.5),
            max_age_seconds=2.0)
        with self._four_phase_live_lock:
            order = self.electrode_order.get()
            self._four_phase_live_output = (
                (0.5, 0.5, 0.5, 0.5), order, order, 0.0, "neutral")
        self.prostate_sender.submit(
            lambda: self.prostate_restim.send_prostate(
                0.5, 0.5, neutral_volume, 0.5, 0.5, 0.5, 0.5),
            max_age_seconds=2.0)

    def resume(self) -> None:
        self.output_control.target()
        if self.output_control.fault:
            return
        if not self.apply_config():
            return  # Never start output on settings the user was told are invalid.
        self._reset_four_phase_group_delay()
        with self._input_lock:
            self.output_composer.reset_pulse_damping()
            self.engine.resume()

    def stop(self) -> None:
        VectorApp._reset_gwendolyn_band(self, "stop")
        desk = getattr(self, "output_desk", None)
        if desk is not None:
            desk.cancel_pending()
        self.handy_control.stop()
        self.vacuglide.stop()
        mb_ctrl = getattr(self, "motorbunny_control", None)
        if mb_ctrl is not None:
            mb_ctrl.stop()
        self.passage.reset()
        self._held_effects = []
        self.event_engine.clear_triggers()
        self.generated_motion.authored()
        self._reset_four_phase_group_delay()
        self.output_composer.reset_motion_direction()
        with self._input_lock:
            self.engine.stop()
            self._input_epoch = time.monotonic()
            self._mute_output()
        with self._four_phase_live_lock:
            order = self.electrode_order.get()
            self._four_phase_live_output = (
                (0.5, 0.5, 0.5, 0.5), order, order, 0.0, "stopped")

    def _mute_output(self) -> None:
        self.output_composer.reset_pulse_damping()
        with self._outgoing_volume_lock:
            self._outgoing_volumes = (0.0, 0.0)
            self._outgoing_pulse = None
        self.restim_sender.submit(
            lambda: self.restim.send_primary(
                0.5, 0.5, (0.5, 0.5, 0.5, 0.5), 0.0, 0.5, 0.5, 0.5, 0.5),
            max_age_seconds=2.0)
        self.prostate_sender.submit(
            lambda: self.prostate_restim.send_prostate(
                0.5, 0.5, 0.0, 0.5, 0.5, 0.5, 0.5),
            max_age_seconds=2.0)

    def _reset_four_phase_group_delay(self) -> None:
        self.output_composer.reset_group_delay()

    def _refresh_mfp_status(self) -> None:
        # Current listener health owns the banner; historical errors stay in
        # Connection log and cannot pin a recovered input to an old warning.
        self.mfp_status.set(self.listener.connection_label())

    def _refresh(self) -> None:
        # Always schedule the next pass: an error in one display step must not
        # stop the live display (or the pressure-fault check) for the session.
        try:
            self._refresh_once()
        finally:
            self.root.after(100, self._refresh)

    def _refresh_once(self) -> None:
        self.output_control.target()
        if self.output_control.fault and not self._pressure_fault_seen:
            self._pressure_fault_seen = True
            self.stop()
        elif not self.output_control.fault:
            self._pressure_fault_seen = False
        # Worker status callbacks must never wait for Tk while holding a socket lock.
        while True:
            try:
                variable, text = self._status_updates.get_nowait()
            except queue.Empty:
                break
            variable.set(text)
        self._drain_controller_events()
        self._drain_director_requests()
        self._release_held_effects()
        lookahead = getattr(self, "mfp_lookahead", None)
        if lookahead is not None:
            lookahead.tick()
            self.mfp_lookahead_status.set(lookahead.status()["text"])
        desk = getattr(self, "output_desk", None)
        if desk is not None:
            desk.tick()
        self.vacuglide_control.tick()
        self.handy_control.tick()
        self.motorbunny_control.set_engine_active(self.engine.diagnostics().state == "Running")
        self.motorbunny_control.tick()
        # Keep direct VLC/MPC timeline clocks live even when the timeline window
        # is closed. request_media_poll() is internally rate-limited and async.
        self.timeline.request_media_poll()
        if not self._startup_in_progress and self.session_ready_status.get() == "SESSION: READY":
            missing = []
            if self.auto_start_restim.get() and not self.restim.connected:
                missing.append("Primary")
            if self.auto_start_prostate.get() and not self.prostate_restim.connected:
                missing.append("Prostate")
            if missing:
                self.session_ready_status.set("SESSION: ATTENTION")
                self._set_startup_status("Connection lost after READY: " + ", ".join(missing))
        self._update_variety()
        if self._preset_transition is None and self._preset_active:
            target = (self._baseline_preset() if self._preset_active == "Baseline"
                      else self._preset_slots.get(self._preset_active))
            if target:
                label = ("Baseline" if self._preset_active == "Baseline" else
                         (self.preset_a_name.get() if self._preset_active == "A"
                          else self.preset_b_name.get()))
                suffix = "" if self._preset_matches(target) else " (modified)"
                self.preset_status.set(
                    f"Active: {self._preset_active} — {label}{suffix}")
        diag = self.engine.diagnostics()
        self._emit_runtime_health(diag)
        values = {
            "raw_l0": f"{diag.raw_l0:.4f}", "output_l0": f"{diag.output_l0:.4f}",
            "speed": f"{diag.speed_percent:.2f}%", "alpha": f"{diag.alpha:.4f}",
            "beta": f"{diag.beta:.4f}", "buffer": f"{diag.buffer_fill} samples",
            "lookahead": f"{diag.lookahead_seconds:.3f} s",
            "actual_delay": f"{diag.actual_queue_delay:.4f} s" if diag.output_samples else "--",
            "input_count": str(diag.input_samples), "output_count": str(diag.output_samples),
            "state": diag.state,
            "active_mode": self.engine.mode.value,
            "output_mode": diag.output_mode,
            "output_volume": f"{diag.output_volume * 100:.1f}%",
            "frequency": f"{diag.frequency:.4f}",
            "pulse_frequency": f"{diag.pulse_frequency:.4f}",
            "pulse_rise_time": f"{diag.pulse_rise_time:.4f}",
            "pulse_width": f"{diag.pulse_width:.4f}",
            "alpha_prostate": f"{diag.alpha_prostate:.4f}",
            "beta_prostate": f"{diag.beta_prostate:.4f}",
            "volume_prostate": f"{diag.volume_prostate * 100:.1f}%",
            "variation_depth": f"{diag.variation_depth * 100:.1f}%",
        }
        for key, value in values.items():
            self.diag_vars[key].set(value)
        self.variation_depth_live.set(f"Effect depth {diag.variation_depth * 100:.0f}%")
        volume_response = diag.output_volume / max(self.volume.get(), 1e-9)
        self.volume_response_bar.set_live_value(volume_response)
        self.volume_response_value.set(f"{volume_response:.4f}")
        with self._outgoing_volume_lock:
            outgoing = self._outgoing_volumes
            pulse = self._outgoing_pulse
        config = self._output_config
        timing_statuses = self.engine.primary_pulse_timing_status()
        howl_pulse = config.howl_pulse and config.four_phase_spatial_model.startswith("Howl ")
        axes = (
            (self.frequency_bar, self.frequency_value, diag.frequency,
             self.send_frequency, config.frequency_damping),
            (self.pulse_frequency_bar, self.pulse_frequency_value, diag.pulse_frequency,
             self.send_pulse_frequency, config.pulse_frequency_damping),
            (self.pulse_rise_bar, self.pulse_rise_value, diag.pulse_rise_time,
             self.send_pulse_rise, config.pulse_rise_damping),
            (self.pulse_width_bar, self.pulse_width_value, diag.pulse_width,
             self.send_pulse_width, config.pulse_width_damping),
        )
        smoothing = self.engine.pulse_smoothing_seconds > 0
        envelopes = self.engine.envelope_status()
        for index, (bar, target_readout, target, enabled_var, damping) in enumerate(axes):
            enabled = enabled_var.get()
            command = pulse[index] if enabled and pulse is not None else None
            show_composed = (damping > 0 or smoothing
                             or ENVELOPE_SETTING_AXES[index + 1][1] in envelopes)
            bar.set_live_value(target, command if show_composed else None)
            target_readout.set(f"{target:.4f}")
            readout = self._pulse_command_readouts[index]
            if command is None:
                text = "Composed command: --" if enabled else "Send TCode off"
            else:
                label = "Composed command (orange)" if show_composed else "Composed command"
                text = f"{label}: {command:.4f}"
            status = timing_statuses[index]
            if status != "Off":
                if howl_pulse and PRIMARY_PULSE_AXES[index] in ("pulse_frequency", "pulse_width"):
                    status = "Howl pulse supplies this axis"
                text += f"   |   {status}"
            readout.set(text)
        self._refresh_envelope_status()
        if outgoing is not None:
            self.outgoing_volume_value.set(
                f"Composed V0 (before pressure): Primary {outgoing[0]:.4f} ({outgoing[0]*100:.1f}%)   |   "
                f"Prostate {outgoing[1]:.4f} ({outgoing[1]*100:.1f}%)")
        for key, value in (("alpha_prostate", diag.alpha_prostate),
                           ("beta_prostate", diag.beta_prostate),
                           ("volume_prostate", diag.volume_prostate)):
            self.prostate_bars[key]["value"] = value
            self.prostate_values[key].set(f"{value:.4f}")
        self.prostate_axis_status.set(self.engine.prostate_axis_status())
        variation_depth = (diag.variation_depth
                           if self.speed_linked_variation.get() else 1.0)
        path_l0 = self._spatial_path(diag.output_l0, variation_depth)
        self.four_phase_spatial_live.set(f"live {path_l0:.3f}")
        reversal = (reversal_emphasis_envelope(
            diag.reversal_distance_seconds, self.four_phase_reversal_window.get())
            * variation_depth
            if self.four_phase_reversal_emphasis.get() else 0.0)
        self.four_phase_reversal_live.set(f"live {reversal:.3f}")
        delay_ms = self.output_composer.effective_group_delay * 1000.0
        delayed_group = "A/B later" if delay_ms > .5 else ("C/D later" if delay_ms < -.5 else "aligned")
        self.four_phase_group_delay_live.set(f"live {delay_ms:+.0f} ms | {delayed_group}")
        four_phase = vertical_crossfade(path_l0)
        for bar, variable, value in zip(self.four_phase_bars, self.four_phase_values,
                                        four_phase):
            bar["value"] = value
            variable.set(f"{value:.4f}")
        delta = path_l0 - self._four_phase_last_l0
        if abs(delta) > 0.0005:
            self._four_phase_direction = 1 if delta > 0 else -1
        self._four_phase_last_l0 = path_l0
        depth_mode = self.four_phase_spatial_model.get() == "Depth spread"
        if self.four_phase_spatial_model.get() == "Custom":
            with self._four_phase_live_lock:
                signed = self._four_phase_live_output[0]
            self.four_phase_effective_crossover_width.set("Custom")
            self.four_phase_stroke_phase_live.set("Custom curves")
            self.four_phase_model_live.set("Custom curves: sequence mapping and focus apply; crossover and group delay bypassed")
        elif self.four_phase_spatial_model.get().startswith("Howl "):
            with self._four_phase_live_lock:
                signed = self._four_phase_live_output[0]
            self.four_phase_effective_crossover_width.set("Howl")
            self.four_phase_stroke_phase_live.set("Howl conversion")
            self.four_phase_model_live.set(self.four_phase_spatial_model.get() +
                ": raw L0 conversion; static electrode sequence; crossover and delay bypassed")
        elif depth_mode:
            signed = depth_spread(
                path_l0, self.four_phase_tip_retention.get(),
                self.four_phase_spread_softness.get(),
                self.four_phase_full_depth_capture.get())
            self.four_phase_effective_crossover_width.set("bypassed")
            self.four_phase_stroke_phase_live.set("bypassed by Depth spread")
            self.four_phase_model_live.set(
                "Depth spread: static sequence only; sequence bias, crossover, "
                "direction, width texture and AB/CD delay are bypassed")
        else:
            signed = directed_signed(
                path_l0, self._four_phase_direction,
                self.four_phase_return_depth.get())[0]
            effective_crossover, _, _, direction_name = self._crossover_profile(
                diag.speed_percent, self._four_phase_direction,
                diag.stroke_progress, variation_depth)
            self.four_phase_effective_crossover_width.set(
                f"{direction_name} {effective_crossover:.3f}")
            if self.four_phase_stroke_phase_texture.get():
                phase_name = "accelerating" if diag.stroke_progress < .5 else "decelerating"
                self.four_phase_stroke_phase_live.set(
                    f"{phase_name} {diag.stroke_progress:.2f} | live {effective_crossover:.3f}")
            else:
                self.four_phase_stroke_phase_live.set("off")
            self.four_phase_model_live.set("Moving focus: crossover and sequence textures available")
        with self._four_phase_live_lock:
            (potentials, morph_source, morph_target,
             morph_amount, morph_kind) = self._four_phase_live_output
        self.electrode_morph_bar["value"] = morph_amount
        if morph_kind == "window":
            self.four_phase_moving_sequence_live.set(
                f"{morph_source}→{morph_target} | {morph_amount * 100:.0f}%")
        elif morph_kind == "carousel" and self.four_phase_moving_sequence.get():
            self.four_phase_moving_sequence_live.set("carousel priority")
        elif morph_kind == "depth spread":
            self.four_phase_moving_sequence_live.set("bypassed by Depth spread")
        else:
            self.four_phase_moving_sequence_live.set("off")
        for variable, value in zip(self.four_phase_signed_values, signed):
            variable.set(f"{value:+.4f}")
        for bar, variable, value in zip(self.four_phase_potential_bars,
                                        self.four_phase_potential_values, potentials):
            bar["value"] = value
            variable.set(f"{value:.4f}")
        primary, preferred_return = potential_roles(potentials)
        if morph_kind == "depth spread":
            sequence_status = f"Depth spread | static sequence {morph_source}"
        elif morph_source == morph_target:
            sequence_status = f"Current sequence {morph_source}"
        elif morph_amount <= .001:
            sequence_status = (f"Current sequence {morph_source} | next "
                               f"{morph_target}")
        elif morph_amount >= .999:
            sequence_status = (f"Current sequence {morph_target} | next stage pending")
        else:
            sequence_status = (f"{morph_source} morphing toward {morph_target} | "
                               f"{morph_amount * 100:.0f}%")
        self.four_phase_roles.set(sequence_status)
        self._refresh_mfp_status()
        self.session_header.refresh(diag.state)
        range_state = self.engine.range_preservation_snapshot()
        if hasattr(self, "range_preservation_live"):
            r_status = "ON" if range_state["enabled"] else "OFF"
            self.range_preservation_live.set(
                f"Stroke range: {r_status} | spatial scale {range_state['scale']:.0%} | {range_state['source']}"
            )
        if hasattr(self, "timing_variation_live"):
            t_state = self.engine.timing_variation_snapshot()
            t_msg = f"Timing: {t_state['status']} | groups x{t_state['group_multiplier']} | blend {t_state['applied_strength']:.0%}"
            if "output_pulse_frequency" in t_state:
                t_msg += (
                    f" | pulse freq {t_state['baseline_pulse_frequency']:.3f} -> {t_state['output_pulse_frequency']:.3f}"
                    f" | width {t_state['baseline_pulse_width']:.3f} -> {t_state['output_pulse_width']:.3f}"
                )
            self.timing_variation_live.set(t_msg)
        self._refresh_timeline_window()
        self._refresh_embedded_routing_and_log()
        self.diagnostics_panel.refresh()

    @staticmethod
    def _health_age(value: object) -> str:
        return "never" if value is None else f"{float(value):.2f}s"

    def _emit_runtime_health(self, diag) -> None:
        now = time.monotonic()
        source = self.listener.health()
        source_age = source.get("last_l0_age")
        stale = source_age is not None and float(source_age) > 2.0
        if stale != self._source_was_stale:
            event = ("STALE INPUT WATCHDOG source=MFP entered stale state"
                     if stale else "STALE INPUT WATCHDOG source=MFP recovered")
            print(event, flush=True)
            self._record_connection_event("MFP", event)
            self._source_was_stale = stale
        if now - self._last_health_log_at < 2.0:
            return
        output_progress = diag.output_samples > self._last_health_output_count
        self._last_health_output_count = diag.output_samples
        clock = self.timeline.snapshot()
        media_state = clock.get("media_clock_health") or clock.get("clock_source") or "unknown"
        for label, client, sender in (
                ("A", self.restim, self.restim_sender),
                ("B", self.prostate_restim, self.prostate_sender)):
            socket_health = client.health()
            lane = sender.health()
            print(
                f"RESTIM {label} connected={socket_health['connected']} "
                f"socket={socket_health['socket_state']} "
                f"tx_age={self._health_age(socket_health['tx_age'])} "
                f"cadence={self._health_age(socket_health['send_cadence'])} "
                f"source_age={self._health_age(source_age)} media_clock={media_state} "
                f"engine={diag.state} loop_alive={self.engine.loop_alive()} "
                f"output_progress={output_progress} sender_alive={lane['alive']} "
                f"queue_pending={lane['pending']} dropped={lane['dropped']} stale={lane['stale']} "
                f"send_duration={self._health_age(lane['send_duration'])} "
                f"reconnects={socket_health['reconnect_successes']}/{socket_health['reconnect_attempts']} "
                f"failures={socket_health['send_failures'] + lane['failures']}", flush=True)
        self._last_health_log_at = now

    def _toggle_send_capture(self) -> None:
        if self.send_capture_enabled.get():
            if self._send_capture_log is None:
                path = session_log_path()
                try:
                    self._send_capture_log = SendCaptureLog(path)
                except OSError as exc:
                    self.send_capture_enabled.set(False)
                    self.send_capture_status.set(f"Capture error: {exc}")
                    return
                self.send_capture_status.set(f"Recording → {path.name}")
        else:
            log = self._send_capture_log
            self._send_capture_log = None
            if log is not None:
                log.close()
                suffix = f" (dropped {log.dropped})" if log.dropped else ""
                self.send_capture_status.set(f"Saved {log.path.name}{suffix}")
            else:
                self.send_capture_status.set("Capture off")

    def close(self) -> None:
        capture = getattr(self, "_send_capture_log", None)
        if capture is not None:
            self._send_capture_log = None
            capture.close()
        desk = getattr(self, "output_desk", None)
        if desk is not None:
            desk.cancel_pending()
        self.handy_control._resume_pending = False
        if not getattr(self, "_handy_closed", False):
            self._handy_closed = True
            self.handy_control.playing = self.handy_control.previewing = False
            self._handy_close_future = self.handy.stop()
        if getattr(self, "_vacuglide_close_pending", False):
            return
        self._vacuglide_close_pending = True
        future = self.vacuglide.stop(release=True)

        def finish():
            handy_future = getattr(self, "_handy_close_future", None)
            if handy_future is not None and not handy_future.done():
                self.root.after(100, finish)
                return
            if handy_future is not None:
                try:
                    handy_future.result()
                except Exception:
                    if not messagebox.askyesno("Handy stop unconfirmed",
                            "Handy did not confirm its stop. Use its physical stop control. Close Vector anyway?",
                            parent=self.root):
                        self._vacuglide_close_pending = False
                        self._handy_closed = False
                        return
                self._handy_close_future = None
            if not future.done():
                self.root.after(100, finish)
                return
            try:
                _, receipt = future.result()
            except Exception:
                receipt = {}
            if not receipt.get("ok") and not messagebox.askyesno(
                    "VacuGlide stop unconfirmed",
                    "Use the VacuGlide power control now. Close Vector anyway?",
                    parent=self.root):
                self._vacuglide_close_pending = False
                self._handy_closed = False
                return
            self.vacuglide.close()
            self._close_app()

        finish()

    def _close_app(self) -> None:
        self.handy.close(stop=False)
        self._automatic_ready_stop.set()
        if self._direct_input is not None:
            self._direct_input.close()
        self.generated_motion.close()
        self._save_settings()
        self.xinput.close()
        self.engine.close()
        self.motorbunny.close(stop=True)
        self.pressure_control.close()
        self.pawprints.close()
        if hasattr(self, "buttplug_server"):
            self.buttplug_server.stop()
        if hasattr(self, "restim_sensors"):
            self.restim_sensors.close()
        self.listener.stop()
        self.restim_sender.close()
        self.prostate_sender.close()
        for actions in self._connection_actions.values():
            actions.close()
        self.restim.close()
        self.prostate_restim.close()
        self.director_server.stop()
        self.root.destroy()


def main() -> None:
    root = tk.Tk()
    VectorApp(root)
    root.mainloop()
