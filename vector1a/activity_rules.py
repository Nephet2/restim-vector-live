"""Funscript waveform-pattern activity detection and Semantic Profile rule engine.

Uses the verified 60 s lookahead (loaded funscript or v107 MFP lookahead axis)
when available, and falls back smoothly to a 10 s trailing live L0 window while
unverified or after a seek.
"""
from __future__ import annotations

from collections import deque
from dataclasses import asdict, dataclass
import math
import time
from typing import Any, Callable

POSITION_ZONES = ("any", "top", "mid", "base")
REGULARITIES = ("any", "steady", "moderate", "irregular")
TRENDS = ("any", "building", "steady", "easing")


@dataclass(frozen=True)
class WaveformFeatures:
    amplitude_percent: float
    mean_speed: float
    reversal_rate: float
    mean_position: float
    position_zone: str
    period_cv: float
    regularity: str
    dwell_ratio: float
    trend: str
    activity: str
    source: str  # "timeline", "lookahead", or "live_l0"

    def summary(self) -> str:
        if self.activity != "active":
            return f"{self.activity.capitalize()} ({self.source})"
        return (
            f"Amp {self.amplitude_percent:.0f}% · {self.reversal_rate:.1f}/s · "
            f"{self.position_zone.capitalize()} · {self.regularity.capitalize()} · "
            f"{self.trend} ({self.source})"
        )

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class ActivityRule:
    name: str
    enabled: bool = True
    min_amplitude: float = 0.0
    max_amplitude: float = 100.0
    min_speed: float = 0.0
    max_speed: float = 10.0
    position_zone: str = "any"
    regularity: str = "any"
    trend: str = "any"
    primary_spatial: str = ""
    texture: str = ""
    variation: str = ""
    symphony_mix: str = ""
    prostate_harmony: str = ""

    def matches(self, f: WaveformFeatures) -> bool:
        if not self.enabled or f.activity != "active":
            return False
        if not (self.min_amplitude - 1e-6 <= f.amplitude_percent <= self.max_amplitude + 1e-6):
            return False
        if not (self.min_speed - 1e-6 <= f.reversal_rate <= self.max_speed + 1e-6):
            return False
        if self.position_zone != "any" and f.position_zone != self.position_zone:
            return False
        if self.regularity != "any" and f.regularity != self.regularity:
            return False
        if self.trend != "any":
            norm_trend = "steady" if f.trend.startswith("steady") else f.trend
            if norm_trend != self.trend:
                return False
        return True

    def has_actions(self) -> bool:
        return any((
            self.primary_spatial,
            self.texture,
            self.variation,
            self.symphony_mix,
            self.prostate_harmony,
        ))

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "ActivityRule":
        def _flt(key: str, default: float, lo: float, hi: float) -> float:
            try:
                v = float(raw.get(key, default))
                return min(hi, max(lo, v)) if math.isfinite(v) else default
            except (TypeError, ValueError):
                return default

        zone = str(raw.get("position_zone", "any")).strip().lower()
        if zone not in POSITION_ZONES:
            zone = "any"
        reg = str(raw.get("regularity", "any")).strip().lower()
        if reg not in REGULARITIES:
            reg = "any"
        trend = str(raw.get("trend", "any")).strip().lower()
        if trend not in TRENDS:
            trend = "any"
        min_amp = _flt("min_amplitude", 0.0, 0.0, 100.0)
        max_amp = max(min_amp, _flt("max_amplitude", 100.0, 0.0, 100.0))
        min_spd = _flt("min_speed", 0.0, 0.0, 20.0)
        max_spd = max(min_spd, _flt("max_speed", 10.0, 0.0, 20.0))
        return cls(
            name=str(raw.get("name", "Rule")).strip() or "Rule",
            enabled=bool(raw.get("enabled", True)),
            min_amplitude=min_amp,
            max_amplitude=max_amp,
            min_speed=min_spd,
            max_speed=max_spd,
            position_zone=zone,
            regularity=reg,
            trend=trend,
            primary_spatial=str(raw.get("primary_spatial", "") or "").strip(),
            texture=str(raw.get("texture", "") or "").strip(),
            variation=str(raw.get("variation", "") or "").strip(),
            symphony_mix=str(raw.get("symphony_mix", "") or "").strip(),
            prostate_harmony=str(raw.get("prostate_harmony", "") or "").strip(),
        )


def default_activity_rules() -> list[ActivityRule]:
    """Sensible starter rules users can customize in Automation & Input."""
    return [
        ActivityRule(
            name="Tip / Shallow Tease",
            enabled=True,
            min_amplitude=5.0,
            max_amplitude=55.0,
            min_speed=0.0,
            max_speed=10.0,
            position_zone="top",
            regularity="any",
            trend="any",
            primary_spatial="Moving focus",
            texture="Smooth",
            symphony_mix="Velvet Drift",
        ),
        ActivityRule(
            name="Fast Build / Climax",
            enabled=True,
            min_amplitude=50.0,
            max_amplitude=100.0,
            min_speed=2.2,
            max_speed=10.0,
            position_zone="any",
            regularity="any",
            trend="any",
            primary_spatial="Depth spread",
            texture="Rough",
            symphony_mix="Kinetic Pulse",
        ),
        ActivityRule(
            name="Steady Full Stroke",
            enabled=True,
            min_amplitude=55.0,
            max_amplitude=100.0,
            min_speed=0.4,
            max_speed=2.5,
            position_zone="mid",
            regularity="steady",
            trend="any",
            primary_spatial="Depth spread",
            texture="Smooth",
            symphony_mix="Balanced Classic",
        ),
    ]


def rules_to_list(rules: list[ActivityRule]) -> list[dict[str, Any]]:
    return [r.to_dict() for r in rules]


def rules_from_list(raw: Any) -> list[ActivityRule]:
    if not isinstance(raw, list):
        return default_activity_rules()
    parsed = [ActivityRule.from_dict(item) for item in raw if isinstance(item, dict)]
    return parsed if parsed else default_activity_rules()


def features_from_window(
    window: dict[str, Any] | None,
    *,
    trend: str = "steady/mixed",
    source: str = "timeline",
) -> WaveformFeatures | None:
    if not isinstance(window, dict) or not window:
        return None
    activity = str(window.get("activity") or "lull").strip().lower()
    amp_pct = float(window.get("amplitude_percent", float(window.get("amplitude", 0.0)) * 100.0))
    mean_pos = float(window.get("mean_position", 0.5))
    zone = str(window.get("position_zone") or (
        "top" if mean_pos >= 0.65 else ("base" if mean_pos <= 0.35 else "mid")
    ))
    period_cv = float(window.get("period_cv", 0.0))
    regularity = str(window.get("regularity") or (
        "steady" if period_cv <= 0.28 else ("moderate" if period_cv <= 0.55 else "irregular")
    ))
    dwell = float(window.get("dwell_ratio", 0.0))
    return WaveformFeatures(
        amplitude_percent=round(amp_pct, 1),
        mean_speed=float(window.get("mean_speed_per_second", 0.0)),
        reversal_rate=float(window.get("reversals_per_second", 0.0)),
        mean_position=round(mean_pos, 4),
        position_zone=zone,
        period_cv=round(period_cv, 3),
        regularity=regularity,
        dwell_ratio=round(dwell, 3),
        trend=str(trend or "steady/mixed"),
        activity=activity,
        source=source,
    )


class LiveL0Analyzer:
    """10-second trailing live L0 waveform analyzer (fallback when lookahead isn't locked)."""

    def __init__(self, window_seconds: float = 10.0) -> None:
        self._window_seconds = max(3.0, float(window_seconds))
        self._samples: deque[tuple[float, float]] = deque()

    def observe(self, value: float, now: float) -> None:
        v = min(1.0, max(0.0, float(value)))
        self._samples.append((now, v))
        cutoff = now - (self._window_seconds * 2.0)
        while self._samples and self._samples[0][0] < cutoff:
            self._samples.popleft()

    def clear(self) -> None:
        self._samples.clear()

    def features(self, now: float) -> WaveformFeatures | None:
        start = now - self._window_seconds
        pts = [(t, v) for t, v in self._samples if t >= start]
        if len(pts) < 4:
            return None
        span = max(0.2, pts[-1][0] - pts[0][0])
        if now - pts[-1][0] > 2.0:
            return WaveformFeatures(
                0.0, 0.0, 0.0, pts[-1][1], "mid", 0.0, "steady", 1.0,
                "steady/mixed", "lull", "live_l0",
            )
        positions = [v for _, v in pts]
        speeds: list[float] = []
        reversal_times: list[float] = []
        dwell_time = 0.0
        prev_dir = 0
        for (ta, pa), (tb, pb) in zip(pts, pts[1:]):
            dt = max(1e-4, tb - ta)
            vel = (pb - pa) / dt
            abs_v = abs(vel)
            speeds.append(abs_v)
            if abs_v < 0.15:
                dwell_time += dt
            direction = 1 if vel > 0.03 else (-1 if vel < -0.03 else 0)
            if direction and prev_dir and direction != prev_dir:
                reversal_times.append(tb)
            if direction:
                prev_dir = direction
        amplitude = max(positions) - min(positions)
        mean_pos = sum(positions) / len(positions)
        zone = "top" if mean_pos >= 0.65 else ("base" if mean_pos <= 0.35 else "mid")
        intervals = [b - a for a, b in zip(reversal_times, reversal_times[1:]) if b > a]
        if len(intervals) >= 2:
            mean_iv = sum(intervals) / len(intervals)
            var_iv = sum((x - mean_iv) ** 2 for x in intervals) / len(intervals)
            period_cv = (math.sqrt(var_iv) / mean_iv) if mean_iv > 1e-6 else 0.0
        else:
            period_cv = 0.0
        regularity = "steady" if period_cv <= 0.28 else ("moderate" if period_cv <= 0.55 else "irregular")
        mean_speed = sum(speeds) / len(speeds) if speeds else 0.0
        rev_rate = len(reversal_times) / span
        dwell_ratio = min(1.0, max(0.0, dwell_time / span))
        activity = "lull" if (mean_speed < 0.02 and amplitude < 0.04) else (
            "hold" if (mean_speed < 0.05 and amplitude < 0.10) else "active"
        )
        # Estimate trend by comparing first half vs second half speed
        mid_i = len(speeds) // 2
        if mid_i >= 2:
            first_spd = sum(speeds[:mid_i]) / mid_i
            second_spd = sum(speeds[mid_i:]) / max(1, len(speeds) - mid_i)
            ratio = (second_spd - first_spd) / max(0.15, first_spd)
            trend = "building" if ratio > 0.25 else ("easing" if ratio < -0.25 else "steady/mixed")
        else:
            trend = "steady/mixed"
        return WaveformFeatures(
            amplitude_percent=round(amplitude * 100.0, 1),
            mean_speed=round(mean_speed, 3),
            reversal_rate=round(rev_rate, 3),
            mean_position=round(mean_pos, 4),
            position_zone=zone,
            period_cv=round(period_cv, 3),
            regularity=regularity,
            dwell_ratio=round(dwell_ratio, 3),
            trend=trend,
            activity=activity,
            source="live_l0",
        )


class ActivityRuleEngine:
    """Evaluates ordered ActivityRules with hysteresis, dwell, and manual-override guardrails."""

    def __init__(
        self,
        rules: list[ActivityRule] | None = None,
        *,
        confirm_seconds: float = 4.0,
        lookahead_confirm_seconds: float = 1.5,
        min_hold_seconds: float = 12.0,
        manual_hold_seconds: float = 45.0,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.rules: list[ActivityRule] = list(rules) if rules is not None else default_activity_rules()
        self.confirm_seconds = max(0.5, float(confirm_seconds))
        self.lookahead_confirm_seconds = max(0.2, float(lookahead_confirm_seconds))
        self.min_hold_seconds = max(1.0, float(min_hold_seconds))
        self.manual_hold_seconds = max(0.0, float(manual_hold_seconds))
        self.clock = clock
        self.live_l0 = LiveL0Analyzer()

        self.active_rule_name: str | None = None
        self._last_switch_at: float = -1e9
        self._candidate_name: str | None = None
        self._candidate_since: float = 0.0
        self._manual_hold_until: float = -1e9
        self.last_features: WaveformFeatures | None = None
        self.last_status: str = "Auto-switch off"

    def observe_l0(self, value: float, now: float | None = None) -> None:
        self.live_l0.observe(value, self.clock() if now is None else float(now))

    def notify_manual_override(self, now: float | None = None) -> None:
        t = self.clock() if now is None else float(now)
        self._manual_hold_until = t + self.manual_hold_seconds
        self._candidate_name = None

    def reset_state(self) -> None:
        self.active_rule_name = None
        self._last_switch_at = -1e9
        self._candidate_name = None
        self._candidate_since = 0.0
        self._manual_hold_until = -1e9

    def extract_features(
        self,
        timeline_snap: dict[str, Any] | None,
        now: float | None = None,
    ) -> tuple[WaveformFeatures | None, WaveformFeatures | None]:
        """Return ``(current_features, ahead_10s_features)`` from timeline/lookahead or live L0."""
        t = self.clock() if now is None else float(now)
        if isinstance(timeline_snap, dict) and timeline_snap.get("synced"):
            src = "lookahead" if timeline_snap.get("source") == "mfp_lookahead_axis" else "timeline"
            next_30 = timeline_snap.get("next_30_seconds") or {}
            trend = str(next_30.get("energy_trend") or "steady/mixed")
            cur = features_from_window(timeline_snap.get("now"), trend=trend, source=src)
            ahead = features_from_window(timeline_snap.get("next_10_seconds"), trend=trend, source=src)
            if cur is not None:
                return cur, ahead
        return self.live_l0.features(t), None

    def evaluate(
        self,
        timeline_snap: dict[str, Any] | None,
        *,
        enabled: bool,
        director_locked: bool = False,
        now: float | None = None,
    ) -> ActivityRule | None:
        """Evaluate rules and return the newly triggered ``ActivityRule`` (or ``None``)."""
        t = self.clock() if now is None else float(now)
        cur, ahead = self.extract_features(timeline_snap, now=t)
        self.last_features = cur
        if not enabled:
            self.last_status = "Auto-switch off"
            self._candidate_name = None
            return None
        if director_locked:
            self.last_status = "Paused (Director/Gwendolyn active)"
            self._candidate_name = None
            return None
        if t < self._manual_hold_until:
            rem = int(math.ceil(self._manual_hold_until - t))
            self.last_status = f"Manual hold ({rem}s remaining)"
            self._candidate_name = None
            return None
        if cur is None:
            self.last_status = "Waiting for motion…"
            self._candidate_name = None
            return None
        if cur.activity != "active":
            self.last_status = f"Idle ({cur.activity})"
            self._candidate_name = None
            return None

        matched: ActivityRule | None = None
        for rule in self.rules:
            if rule.has_actions() and rule.matches(cur):
                matched = rule
                break

        if matched is None:
            self._candidate_name = None
            self.last_status = (
                f"Active: {self.active_rule_name}" if self.active_rule_name else "No rule matched"
            )
            return None

        if matched.name == self.active_rule_name:
            self._candidate_name = None
            self.last_status = f"Active: {matched.name}"
            return None

        # Lookahead persistence check: if we have a 10 s ahead window and the candidate
        # does not persist into it, don't flicker on a brief transition.
        persists_ahead = ahead is not None and matched.matches(ahead)
        if ahead is not None and not persists_ahead:
            self._candidate_name = None
            self.last_status = f"Holding ({matched.name} brief in lookahead)"
            return None

        # Respect minimum hold time between switches
        hold_rem = (self._last_switch_at + self.min_hold_seconds) - t
        if hold_rem > 0.0:
            self.last_status = f"Holding {self.active_rule_name or 'current'} ({int(math.ceil(hold_rem))}s)"
            return None

        # Confirm candidate across hysteresis window
        if self._candidate_name != matched.name:
            self._candidate_name = matched.name
            self._candidate_since = t
        needed = self.lookahead_confirm_seconds if persists_ahead else self.confirm_seconds
        elapsed = t - self._candidate_since
        if elapsed < needed:
            self.last_status = f"Confirming {matched.name} ({elapsed:.1f}/{needed:.1f}s)"
            return None

        self.active_rule_name = matched.name
        self._last_switch_at = t
        self._candidate_name = None
        self.last_status = f"Switched → {matched.name}"
        return matched

    def status_dict(self) -> dict[str, Any]:
        return {
            "active_rule": self.active_rule_name,
            "status": self.last_status,
            "min_hold_seconds": self.min_hold_seconds,
            "features": (self.last_features.to_dict() if self.last_features else None),
            "rules": rules_to_list(self.rules),
        }


def open_activity_rules_editor(
    parent,
    rules: list[ActivityRule],
    *,
    spatial_options: tuple[str, ...],
    texture_options: tuple[str, ...],
    variation_options: tuple[str, ...],
    symphony_options: tuple[str, ...],
    harmony_options: tuple[str, ...],
    on_save: Callable[[list[ActivityRule]], None],
) -> None:
    """Open a clean Tk dialog for editing ordered Activity Auto-Switch rules."""
    import tkinter as tk
    from tkinter import ttk

    win = tk.Toplevel(parent)
    win.title("Activity Auto-Switch Rules")
    win.geometry("1040x480")
    win.minsize(900, 360)
    win.transient(parent)

    working: list[ActivityRule] = [ActivityRule(**r.to_dict()) for r in rules]

    ttk.Label(
        win,
        text=(
            "Rules are checked top-to-bottom. First matching rule switches the selected "
            "Semantic Profiles (blank = leave unchanged)."
        ),
        foreground="#4b5563",
    ).pack(anchor="w", padx=12, pady=(10, 6))

    canvas = tk.Canvas(win, highlightthickness=0)
    scroll = ttk.Scrollbar(win, orient="vertical", command=canvas.yview)
    rows_frame = ttk.Frame(canvas)
    rows_frame.bind("<Configure>", lambda _e: canvas.configure(scrollregion=canvas.bbox("all")))
    canvas.create_window((0, 0), window=rows_frame, anchor="nw")
    canvas.configure(yscrollcommand=scroll.set)
    canvas.pack(side="top", fill="both", expand=True, padx=12)
    scroll.place(in_=canvas, relx=1.0, rely=0.0, relheight=1.0, anchor="ne")

    row_vars: list[dict[str, Any]] = []

    def _collect() -> list[ActivityRule]:
        out: list[ActivityRule] = []
        for rv in row_vars:
            out.append(ActivityRule.from_dict({
                "name": rv["name"].get(),
                "enabled": rv["enabled"].get(),
                "min_amplitude": rv["min_amp"].get(),
                "max_amplitude": rv["max_amp"].get(),
                "min_speed": rv["min_spd"].get(),
                "max_speed": rv["max_spd"].get(),
                "position_zone": rv["zone"].get(),
                "regularity": rv["reg"].get(),
                "trend": rv["trend"].get(),
                "primary_spatial": rv["spatial"].get(),
                "texture": rv["texture"].get(),
                "variation": rv["variation"].get(),
                "symphony_mix": rv["symphony"].get(),
                "prostate_harmony": rv["harmony"].get(),
            }))
        return out

    headers = (
        "On", "Rule name", "Amp % (min–max)", "Speed /s (min–max)",
        "Zone", "Rhythm", "Trend",
        "Primary Spatial", "Texture", "Variation", "Symphony Mix", "Prostate Harmony", "",
    )

    def _rebuild() -> None:
        for child in rows_frame.winfo_children():
            child.destroy()
        row_vars.clear()
        for c, title in enumerate(headers):
            ttk.Label(rows_frame, text=title, font=("TkDefaultFont", 8, "bold")).grid(
                row=0, column=c, sticky="w", padx=3, pady=(0, 4)
            )
        sp_vals = ("",) + tuple(spatial_options)
        tx_vals = ("",) + tuple(texture_options)
        va_vals = ("",) + tuple(variation_options)
        sy_vals = ("",) + tuple(symphony_options)
        ha_vals = ("",) + tuple(harmony_options)

        for idx, rule in enumerate(working, start=1):
            rv = {
                "enabled": tk.BooleanVar(value=rule.enabled),
                "name": tk.StringVar(value=rule.name),
                "min_amp": tk.StringVar(value=f"{rule.min_amplitude:g}"),
                "max_amp": tk.StringVar(value=f"{rule.max_amplitude:g}"),
                "min_spd": tk.StringVar(value=f"{rule.min_speed:g}"),
                "max_spd": tk.StringVar(value=f"{rule.max_speed:g}"),
                "zone": tk.StringVar(value=rule.position_zone),
                "reg": tk.StringVar(value=rule.regularity),
                "trend": tk.StringVar(value=rule.trend),
                "spatial": tk.StringVar(value=rule.primary_spatial),
                "texture": tk.StringVar(value=rule.texture),
                "variation": tk.StringVar(value=rule.variation),
                "symphony": tk.StringVar(value=rule.symphony_mix),
                "harmony": tk.StringVar(value=rule.prostate_harmony),
            }
            row_vars.append(rv)
            ttk.Checkbutton(rows_frame, variable=rv["enabled"]).grid(row=idx, column=0, padx=2, pady=2)
            ttk.Entry(rows_frame, textvariable=rv["name"], width=16).grid(row=idx, column=1, padx=2, pady=2)

            amp_f = ttk.Frame(rows_frame)
            amp_f.grid(row=idx, column=2, padx=2, pady=2)
            ttk.Entry(amp_f, textvariable=rv["min_amp"], width=4).pack(side="left")
            ttk.Label(amp_f, text="–").pack(side="left")
            ttk.Entry(amp_f, textvariable=rv["max_amp"], width=4).pack(side="left")

            spd_f = ttk.Frame(rows_frame)
            spd_f.grid(row=idx, column=3, padx=2, pady=2)
            ttk.Entry(spd_f, textvariable=rv["min_spd"], width=4).pack(side="left")
            ttk.Label(spd_f, text="–").pack(side="left")
            ttk.Entry(spd_f, textvariable=rv["max_spd"], width=4).pack(side="left")

            ttk.Combobox(rows_frame, textvariable=rv["zone"], values=POSITION_ZONES, state="readonly", width=6).grid(row=idx, column=4, padx=2)
            ttk.Combobox(rows_frame, textvariable=rv["reg"], values=REGULARITIES, state="readonly", width=9).grid(row=idx, column=5, padx=2)
            ttk.Combobox(rows_frame, textvariable=rv["trend"], values=TRENDS, state="readonly", width=8).grid(row=idx, column=6, padx=2)
            ttk.Combobox(rows_frame, textvariable=rv["spatial"], values=sp_vals, state="readonly", width=13).grid(row=idx, column=7, padx=2)
            ttk.Combobox(rows_frame, textvariable=rv["texture"], values=tx_vals, state="readonly", width=10).grid(row=idx, column=8, padx=2)
            ttk.Combobox(rows_frame, textvariable=rv["variation"], values=va_vals, state="readonly", width=10).grid(row=idx, column=9, padx=2)
            ttk.Combobox(rows_frame, textvariable=rv["symphony"], values=sy_vals, state="readonly", width=14).grid(row=idx, column=10, padx=2)
            ttk.Combobox(rows_frame, textvariable=rv["harmony"], values=ha_vals, state="readonly", width=14).grid(row=idx, column=11, padx=2)

            act_f = ttk.Frame(rows_frame)
            act_f.grid(row=idx, column=12, padx=2)
            i0 = idx - 1
            ttk.Button(act_f, text="↑", width=2, command=lambda i=i0: _move(i, -1)).pack(side="left")
            ttk.Button(act_f, text="↓", width=2, command=lambda i=i0: _move(i, 1)).pack(side="left")
            ttk.Button(act_f, text="×", width=2, command=lambda i=i0: _delete(i)).pack(side="left", padx=(2, 0))

    def _move(i: int, delta: int) -> None:
        nonlocal working
        working = _collect()
        j = i + delta
        if 0 <= j < len(working):
            working[i], working[j] = working[j], working[i]
            _rebuild()

    def _delete(i: int) -> None:
        nonlocal working
        working = _collect()
        if 0 <= i < len(working):
            working.pop(i)
            _rebuild()

    def _add() -> None:
        nonlocal working
        working = _collect()
        working.append(ActivityRule(name=f"Rule {len(working) + 1}"))
        _rebuild()

    def _reset() -> None:
        nonlocal working
        working = default_activity_rules()
        _rebuild()

    def _save() -> None:
        on_save(_collect())
        win.destroy()

    _rebuild()

    bar = ttk.Frame(win)
    bar.pack(side="bottom", fill="x", padx=12, pady=10)
    ttk.Button(bar, text="+ Add rule", command=_add).pack(side="left")
    ttk.Button(bar, text="Reset defaults", command=_reset).pack(side="left", padx=8)
    ttk.Button(bar, text="Cancel", command=win.destroy).pack(side="right")
    ttk.Button(bar, text="Save rules", command=_save).pack(side="right", padx=8)
