"""Funscript waveform-pattern activity detection and Semantic Profile rule engine.

Uses 10th-90th percentile (p10/p90) amplitude and center, stroke-travel speed,
dwell %, and script-normalized energy band so single-stroke outliers do not skew
detection. With a verified 60 s lookahead (loaded funscript or v107 MFP lookahead
axis), confirms scene transitions in the future buffer and schedules switches to
land on the exact scene boundary. Falls back seamlessly to an 8 s trailing live
L0 window when lookahead is unavailable.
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
ENERGY_BANDS = ("any", "relaxing", "moderate", "challenging", "testing", "challenging+")


def _band_for_score(score: float) -> str:
    if score < 25.0:
        return "relaxing"
    if score < 50.0:
        return "moderate"
    if score < 75.0:
        return "challenging"
    return "testing"


@dataclass(frozen=True)
class WaveformFeatures:
    amplitude_percent: float      # p10-p90 envelope width (0-100%)
    center_percent: float         # p10-p90 midpoint (0-100%)
    travel_speed: float           # sum(|dL0|) / s (stroke-lengths/s)
    mean_speed: float
    reversal_rate: float
    mean_position: float
    position_zone: str
    period_cv: float
    regularity: str
    dwell_ratio: float
    energy_score: float           # 0-100 script-normalized energy
    energy_band: str              # relaxing | moderate | challenging | testing
    trend: str
    activity: str
    source: str  # "timeline", "lookahead", or "live_l0"

    @property
    def dwell_percent(self) -> float:
        return round(self.dwell_ratio * 100.0, 1)

    def summary(self) -> str:
        if self.activity != "active":
            return f"{self.activity.capitalize()} ({self.source})"
        return (
            f"Amp {self.amplitude_percent:.0f}% · Ctr {self.center_percent:.0f}% · "
            f"Spd {self.travel_speed:.2f}/s · Dwell {self.dwell_percent:.0f}% · "
            f"Energy {self.energy_band} ({self.energy_score:.0f}) · {self.source}"
        )

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class ActivityRule:
    name: str
    enabled: bool = True
    min_amplitude: float = 5.0
    max_amplitude: float = 100.0
    min_center: float = 0.0
    max_center: float = 100.0
    min_travel_speed: float = 0.0
    max_travel_speed: float = 10.0
    min_dwell: float = 0.0        # 0-100% of window spent near standstill
    max_dwell: float = 100.0
    energy_band: str = "any"      # any | relaxing | moderate | challenging | testing | challenging+
    min_speed: float = 0.0        # reversals/s (kept for backwards compatibility)
    max_speed: float = 10.0
    position_zone: str = "any"
    regularity: str = "any"
    trend: str = "any"
    primary_spatial: str = ""
    secondary_spatial: str = ""   # Bottom Focus (Bottom Full / Sweep / Prostate / Anal / Perineum)
    top_focus: str = ""           # Top Focus (Top Full / Tip / Shaft / Base)
    prostate_mode: str = ""       # Classic prostate | Mode 1..4
    texture: str = ""
    variation: str = ""
    symphony_mix: str = ""
    prostate_harmony: str = ""
    entry_effect: str = ""        # Optional one-shot effect fired once when entering this rule

    def matches(self, f: WaveformFeatures) -> bool:
        if not self.enabled or f.activity != "active":
            return False
        if not (self.min_amplitude - 1e-6 <= f.amplitude_percent <= self.max_amplitude + 1e-6):
            return False
        if not (self.min_center - 1e-6 <= f.center_percent <= self.max_center + 1e-6):
            return False
        if not (self.min_travel_speed - 1e-6 <= f.travel_speed <= self.max_travel_speed + 1e-6):
            return False
        if not (self.min_dwell - 1e-6 <= f.dwell_percent <= self.max_dwell + 1e-6):
            return False
        if self.energy_band != "any":
            if self.energy_band == "challenging+":
                if f.energy_band not in ("challenging", "testing"):
                    return False
            elif f.energy_band != self.energy_band:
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
            self.secondary_spatial,
            self.top_focus,
            self.prostate_mode,
            self.texture,
            self.variation,
            self.symphony_mix,
            self.prostate_harmony,
            self.entry_effect,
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
        eband = str(raw.get("energy_band", "any")).strip().lower()
        if eband not in ENERGY_BANDS:
            eband = "any"
        min_amp = _flt("min_amplitude", 5.0, 0.0, 100.0)
        max_amp = max(min_amp, _flt("max_amplitude", 100.0, 0.0, 100.0))
        min_ctr = _flt("min_center", 0.0, 0.0, 100.0)
        max_ctr = max(min_ctr, _flt("max_center", 100.0, 0.0, 100.0))
        min_trv = _flt("min_travel_speed", 0.0, 0.0, 20.0)
        max_trv = max(min_trv, _flt("max_travel_speed", 10.0, 0.0, 20.0))
        min_dwl = _flt("min_dwell", 0.0, 0.0, 100.0)
        max_dwl = max(min_dwl, _flt("max_dwell", 100.0, 0.0, 100.0))
        min_spd = _flt("min_speed", 0.0, 0.0, 20.0)
        max_spd = max(min_spd, _flt("max_speed", 10.0, 0.0, 20.0))
        return cls(
            name=str(raw.get("name", "Rule")).strip() or "Rule",
            enabled=bool(raw.get("enabled", True)),
            min_amplitude=min_amp,
            max_amplitude=max_amp,
            min_center=min_ctr,
            max_center=max_ctr,
            min_travel_speed=min_trv,
            max_travel_speed=max_trv,
            min_dwell=min_dwl,
            max_dwell=max_dwl,
            energy_band=eband,
            min_speed=min_spd,
            max_speed=max_spd,
            position_zone=zone,
            regularity=reg,
            trend=trend,
            primary_spatial=str(raw.get("primary_spatial", "") or "").strip(),
            secondary_spatial=str(raw.get("secondary_spatial", "") or "").strip(),
            top_focus=str(raw.get("top_focus", "") or "").strip(),
            prostate_mode=str(raw.get("prostate_mode", "") or "").strip(),
            texture=str(raw.get("texture", "") or "").strip(),
            variation=str(raw.get("variation", "") or "").strip(),
            symphony_mix=str(raw.get("symphony_mix", "") or "").strip(),
            prostate_harmony=str(raw.get("prostate_harmony", "") or "").strip(),
            entry_effect=str(raw.get("entry_effect", "") or "").strip(),
        )


def default_activity_rules() -> list[ActivityRule]:
    """Calibrated starter rules (HJ/BJ vs PIV with 48-55% deadband + Energy peak layer)."""
    return [
        ActivityRule(
            name="Slow / Tease (HJ/BJ)",
            enabled=True,
            min_amplitude=5.0,
            max_amplitude=100.0,
            min_center=0.0,
            max_center=100.0,
            min_travel_speed=0.0,
            max_travel_speed=0.8,
            primary_spatial="Moving focus",
            secondary_spatial="Bottom Sweep",
            texture="Smooth",
            symphony_mix="Velvet Drift",
        ),
        ActivityRule(
            name="Upper Focus (HJ/BJ)",
            enabled=True,
            min_amplitude=5.0,
            max_amplitude=100.0,
            min_center=55.0,
            max_center=100.0,
            min_travel_speed=0.0,
            max_travel_speed=10.0,
            primary_spatial="Moving focus",
            secondary_spatial="Bottom Sweep",
            texture="Smooth",
            symphony_mix="Velvet Drift",
        ),
        ActivityRule(
            name="Peak Climax (PIV)",
            enabled=True,
            min_amplitude=5.0,
            max_amplitude=100.0,
            min_center=0.0,
            max_center=48.0,
            min_travel_speed=0.8,
            max_travel_speed=10.0,
            energy_band="testing",
            primary_spatial="Depth spread",
            secondary_spatial="Prostate Focus",
            texture="Rough",
            symphony_mix="Kinetic Pulse",
        ),
        ActivityRule(
            name="Full Stroke (PIV)",
            enabled=True,
            min_amplitude=5.0,
            max_amplitude=100.0,
            min_center=0.0,
            max_center=48.0,
            min_travel_speed=0.8,
            max_travel_speed=10.0,
            energy_band="any",
            primary_spatial="Depth spread",
            secondary_spatial="Bottom Full",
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
    ctr_pct = float(window.get("center_percent", mean_pos * 100.0))
    travel_spd = float(window.get("travel_speed_per_second", window.get("mean_speed_per_second", 0.0)))
    zone = str(window.get("position_zone") or (
        "top" if ctr_pct >= 55.0 else ("base" if ctr_pct <= 35.0 else "mid")
    ))
    period_cv = float(window.get("period_cv", 0.0))
    regularity = str(window.get("regularity") or (
        "steady" if period_cv <= 0.28 else ("moderate" if period_cv <= 0.55 else "irregular")
    ))
    dwell = float(window.get("dwell_ratio", 0.0))
    energy_score = float(window.get("energy_score", 0.0))
    energy_band = str(window.get("energy_band") or _band_for_score(energy_score)).strip().lower()
    return WaveformFeatures(
        amplitude_percent=round(amp_pct, 1),
        center_percent=round(ctr_pct, 1),
        travel_speed=round(travel_spd, 3),
        mean_speed=float(window.get("mean_speed_per_second", travel_spd)),
        reversal_rate=float(window.get("reversals_per_second", 0.0)),
        mean_position=round(mean_pos, 4),
        position_zone=zone,
        period_cv=round(period_cv, 3),
        regularity=regularity,
        dwell_ratio=round(dwell, 3),
        energy_score=round(energy_score, 1),
        energy_band=energy_band,
        trend=str(trend or "steady/mixed"),
        activity=activity,
        source=source,
    )


class LiveL0Analyzer:
    """8-second trailing live L0 waveform analyzer (p10/p90 fallback when lookahead isn't locked)."""

    def __init__(self, window_seconds: float = 8.0) -> None:
        self._window_seconds = max(3.0, float(window_seconds))
        self._samples: deque[tuple[float, float]] = deque()
        self._seen_peak_speed: float = 2.0

    def observe(self, value: float, now: float) -> None:
        v = min(1.0, max(0.0, float(value)))
        self._samples.append((now, v))
        cutoff = now - (self._window_seconds * 2.0)
        while self._samples and self._samples[0][0] < cutoff:
            self._samples.popleft()

    def clear(self) -> None:
        self._samples.clear()
        self._seen_peak_speed = 2.0

    def features(self, now: float) -> WaveformFeatures | None:
        start = now - self._window_seconds
        pts = [(t, v) for t, v in self._samples if t >= start]
        if len(pts) < 4:
            return None
        span = max(0.2, pts[-1][0] - pts[0][0])
        if now - pts[-1][0] > 2.0:
            last_v = pts[-1][1]
            return WaveformFeatures(
                0.0, round(last_v * 100.0, 1), 0.0, 0.0, 0.0, last_v, "mid", 0.0,
                "steady", 1.0, 0.0, "relaxing", "steady/mixed", "lull", "live_l0",
            )
        positions = [v for _, v in pts]
        speeds: list[float] = []
        reversal_times: list[float] = []
        dwell_time = 0.0
        travel_dist = 0.0
        prev_dir = 0
        for (ta, pa), (tb, pb) in zip(pts, pts[1:]):
            dt = max(1e-4, tb - ta)
            dp = pb - pa
            travel_dist += abs(dp)
            vel = dp / dt
            abs_v = abs(vel)
            speeds.append(abs_v)
            if abs_v < 0.15:
                dwell_time += dt
            direction = 1 if vel > 0.03 else (-1 if vel < -0.03 else 0)
            if direction and prev_dir and direction != prev_dir:
                reversal_times.append(tb)
            if direction:
                prev_dir = direction
        pos_sorted = sorted(positions)
        n_pos = len(pos_sorted)
        p10 = pos_sorted[n_pos // 10]
        p90 = pos_sorted[min(n_pos - 1, (n_pos * 9) // 10)]
        p_amp = max(0.0, p90 - p10)
        p_center = (p10 + p90) / 2.0
        mean_pos = sum(positions) / n_pos
        zone = "top" if p_center >= 0.55 else ("base" if p_center <= 0.35 else "mid")
        intervals = [b - a for a, b in zip(reversal_times, reversal_times[1:]) if b > a]
        if len(intervals) >= 2:
            mean_iv = sum(intervals) / len(intervals)
            var_iv = sum((x - mean_iv) ** 2 for x in intervals) / len(intervals)
            period_cv = (math.sqrt(var_iv) / mean_iv) if mean_iv > 1e-6 else 0.0
        else:
            period_cv = 0.0
        regularity = "steady" if period_cv <= 0.28 else ("moderate" if period_cv <= 0.55 else "irregular")
        mean_speed = sum(speeds) / len(speeds) if speeds else 0.0
        travel_speed = travel_dist / span
        self._seen_peak_speed = max(self._seen_peak_speed, travel_speed)
        rev_rate = len(reversal_times) / span
        dwell_ratio = min(1.0, max(0.0, dwell_time / span))
        speed_norm = min(1.0, travel_speed / max(0.5, self._seen_peak_speed * 0.85))
        amp_norm = min(1.0, p_amp / 0.85)
        rev_norm = min(1.0, rev_rate / 2.5)
        energy_score = 100.0 * (0.55 * speed_norm + 0.30 * amp_norm + 0.15 * rev_norm)
        energy_band = _band_for_score(energy_score)
        activity = "lull" if (travel_speed < 0.02 and p_amp < 0.04) else (
            "hold" if (travel_speed < 0.05 and p_amp < 0.05) else "active"
        )
        mid_i = len(speeds) // 2
        if mid_i >= 2:
            first_spd = sum(speeds[:mid_i]) / mid_i
            second_spd = sum(speeds[mid_i:]) / max(1, len(speeds) - mid_i)
            ratio = (second_spd - first_spd) / max(0.15, first_spd)
            trend = "building" if ratio > 0.25 else ("easing" if ratio < -0.25 else "steady/mixed")
        else:
            trend = "steady/mixed"
        return WaveformFeatures(
            amplitude_percent=round(p_amp * 100.0, 1),
            center_percent=round(p_center * 100.0, 1),
            travel_speed=round(travel_speed, 3),
            mean_speed=round(mean_speed, 3),
            reversal_rate=round(rev_rate, 3),
            mean_position=round(mean_pos, 4),
            position_zone=zone,
            period_cv=round(period_cv, 3),
            regularity=regularity,
            dwell_ratio=round(dwell_ratio, 3),
            energy_score=round(energy_score, 1),
            energy_band=energy_band,
            trend=trend,
            activity=activity,
            source="live_l0",
        )


class ActivityRuleEngine:
    """Evaluates ordered ActivityRules with lookahead boundary scheduling & guardrails."""

    def __init__(
        self,
        rules: list[ActivityRule] | None = None,
        *,
        confirm_seconds: float = 4.0,
        lookahead_confirm_seconds: float = 10.0,
        min_hold_seconds: float = 12.0,
        manual_hold_seconds: float = 120.0,
        stale_rotate_enabled: bool = False,
        stale_rotate_seconds: float = 120.0,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.rules: list[ActivityRule] = list(rules) if rules is not None else default_activity_rules()
        self.confirm_seconds = max(0.5, float(confirm_seconds))
        self.lookahead_confirm_seconds = max(2.0, float(lookahead_confirm_seconds))
        self.min_hold_seconds = max(1.0, float(min_hold_seconds))
        self.manual_hold_seconds = max(0.0, float(manual_hold_seconds))
        self.stale_rotate_enabled = bool(stale_rotate_enabled)
        self.stale_rotate_seconds = max(10.0, float(stale_rotate_seconds))
        self.clock = clock
        self.live_l0 = LiveL0Analyzer()

        self.active_rule_name: str | None = None
        self._last_switch_at: float = -1e9
        self._active_since: float | None = None
        self._candidate_name: str | None = None
        self._candidate_since: float = 0.0
        self._scheduled_rule: ActivityRule | None = None
        self._scheduled_at: float | None = None
        self._scheduled_features: WaveformFeatures | None = None
        self._manual_hold_until: float = -1e9
        self.last_features: WaveformFeatures | None = None
        self.last_status: str = "Auto-switch off"

    def observe_l0(self, value: float, now: float | None = None) -> None:
        self.live_l0.observe(value, self.clock() if now is None else float(now))

    def notify_manual_override(self, now: float | None = None) -> None:
        t = self.clock() if now is None else float(now)
        self._manual_hold_until = t + self.manual_hold_seconds
        self._active_since = t
        self._candidate_name = None
        self._scheduled_rule = None
        self._scheduled_at = None
        self._scheduled_features = None

    def reset_state(self) -> None:
        self.active_rule_name = None
        self._last_switch_at = -1e9
        self._active_since = None
        self._candidate_name = None
        self._candidate_since = 0.0
        self._scheduled_rule = None
        self._scheduled_at = None
        self._scheduled_features = None
        self._manual_hold_until = -1e9

    def _next_enabled_rule(self) -> ActivityRule | None:
        """Return the next enabled rule with actions after active_rule_name (wrapping around)."""
        eligible = [r for r in self.rules if r.enabled and r.has_actions()]
        if not eligible:
            return None
        if self.active_rule_name is None:
            return eligible[0]
        names = [r.name for r in eligible]
        if self.active_rule_name in names:
            idx = names.index(self.active_rule_name)
            return eligible[(idx + 1) % len(eligible)]
        return eligible[0]

    def _maybe_stale_rotate(self, t: float, base_status: str) -> ActivityRule | None:
        """If stale-scene rotation is enabled and no sustained change occurred for stale_rotate_seconds, advance."""
        if not self.stale_rotate_enabled or self.stale_rotate_seconds <= 0.0:
            self.last_status = base_status
            return None
        if self._active_since is None:
            self._active_since = t
        threshold = max(self.min_hold_seconds, self.stale_rotate_seconds)
        elapsed = t - self._active_since
        if elapsed >= threshold:
            nxt = self._next_enabled_rule()
            if nxt is not None and (nxt.name != self.active_rule_name or self.active_rule_name is None):
                self.active_rule_name = nxt.name
                self._last_switch_at = t
                self._active_since = t
                self._candidate_name = None
                self._scheduled_rule = None
                self._scheduled_at = None
                self._scheduled_features = None
                self.last_status = f"Auto-rotated → {nxt.name} (after {int(round(threshold))}s steady)"
                return nxt
        rem = max(1, int(math.ceil(threshold - elapsed)))
        self.last_status = f"{base_status} · next preset in {rem}s"
        return None

    def _first_match(self, f: WaveformFeatures) -> ActivityRule | None:
        for rule in self.rules:
            if rule.has_actions() and rule.matches(f):
                return rule
        return None

    def extract_features(
        self,
        timeline_snap: dict[str, Any] | None,
        now: float | None = None,
    ) -> tuple[WaveformFeatures | None, WaveformFeatures | None]:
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

    def _find_scheduled_transition(
        self,
        lookahead_windows: list[tuple[float, dict[str, Any]]],
        *,
        trend: str,
        source: str,
    ) -> tuple[float, ActivityRule, WaveformFeatures | None] | None:
        """Find earliest future offset where a new rule holds for lookahead_confirm_seconds."""
        if len(lookahead_windows) < 2:
            return None
        matches: list[tuple[float, ActivityRule | None, WaveformFeatures | None]] = []
        for offset_s, win in lookahead_windows:
            feat = features_from_window(win, trend=trend, source=source)
            matches.append((offset_s, self._first_match(feat) if feat else None, feat))

        run_rule: ActivityRule | None = None
        run_start: float = 0.0
        run_feat: WaveformFeatures | None = None
        for offset_s, rule, feat in matches:
            if rule is not None and rule.name != self.active_rule_name:
                if run_rule is None or run_rule.name != rule.name:
                    run_rule = rule
                    run_start = offset_s
                    run_feat = feat
                if (offset_s - run_start) >= self.lookahead_confirm_seconds - 1e-6:
                    return run_start, run_rule, run_feat
            else:
                run_rule = None
                run_feat = None
        return None

    def evaluate(
        self,
        timeline_snap: dict[str, Any] | None,
        *,
        enabled: bool,
        director_locked: bool = False,
        lookahead_windows: list[tuple[float, dict[str, Any]]] | None = None,
        now: float | None = None,
    ) -> ActivityRule | None:
        """Evaluate rules and return the newly triggered ``ActivityRule`` (or ``None``)."""
        t = self.clock() if now is None else float(now)
        cur, ahead = self.extract_features(timeline_snap, now=t)
        self.last_features = cur
        if not enabled:
            self.last_status = "Auto-switch off"
            self._candidate_name = None
            self._scheduled_rule = None
            self._scheduled_at = None
            return None
        if director_locked:
            self.last_status = "Paused (Director/Gwendolyn active)"
            self._candidate_name = None
            self._scheduled_rule = None
            self._scheduled_at = None
            return None
        if t < self._manual_hold_until:
            rem = int(math.ceil(self._manual_hold_until - t))
            self.last_status = f"Manual hold ({rem}s remaining)"
            self._candidate_name = None
            self._scheduled_rule = None
            self._scheduled_at = None
            return None
        if cur is None:
            self.last_status = "Waiting for motion…"
            self._candidate_name = None
            return None
        if cur.activity != "active":
            self.last_status = f"Idle ({cur.activity})"
            self._candidate_name = None
            return None

        # 1. Lookahead scene-boundary scheduling when future windows are available
        if lookahead_windows:
            next_30 = (timeline_snap or {}).get("next_30_seconds") or {}
            trend = str(next_30.get("energy_trend") or "steady/mixed")
            found = self._find_scheduled_transition(
                lookahead_windows, trend=trend, source=cur.source
            )
            if found is not None:
                offset_s, target_rule, target_feat = found
                hold_rem = (self._last_switch_at + self.min_hold_seconds) - t
                if offset_s <= 0.5 and hold_rem <= 0.0:
                    self.active_rule_name = target_rule.name
                    self._last_switch_at = t
                    self._active_since = t
                    self._scheduled_rule = None
                    self._scheduled_at = None
                    self._scheduled_features = None
                    self.last_status = f"Switched → {target_rule.name}"
                    return target_rule
                wait_s = max(offset_s, max(0.0, hold_rem))
                self._scheduled_rule = target_rule
                self._scheduled_at = t + wait_s
                self._scheduled_features = target_feat
                self.last_status = f"Scheduled → {target_rule.name} in {wait_s:.1f}s"
                return None
            self._scheduled_rule = None
            self._scheduled_at = None
            base_status = (
                f"Active: {self.active_rule_name}" if self.active_rule_name else "Holding (no sustained scene change)"
            )
            return self._maybe_stale_rotate(t, base_status)

        # 2. Trailing live-L0 fallback with hysteresis
        matched = self._first_match(cur)
        if matched is None:
            self._candidate_name = None
            base_status = (
                f"Active: {self.active_rule_name}" if self.active_rule_name else "No rule matched"
            )
            return self._maybe_stale_rotate(t, base_status)

        if matched.name == self.active_rule_name:
            self._candidate_name = None
            return self._maybe_stale_rotate(t, f"Active: {matched.name}")

        persists_ahead = ahead is not None and matched.matches(ahead)
        if ahead is not None and not persists_ahead:
            self._candidate_name = None
            self.last_status = f"Holding ({matched.name} brief in lookahead)"
            return None

        hold_rem = (self._last_switch_at + self.min_hold_seconds) - t
        if hold_rem > 0.0:
            self.last_status = f"Holding {self.active_rule_name or 'current'} ({int(math.ceil(hold_rem))}s)"
            return None

        if self._candidate_name != matched.name:
            self._candidate_name = matched.name
            self._candidate_since = t
        elapsed = t - self._candidate_since
        if elapsed < self.confirm_seconds:
            self.last_status = f"Confirming {matched.name} ({elapsed:.1f}/{self.confirm_seconds:.1f}s)"
            return None

        self.active_rule_name = matched.name
        self._last_switch_at = t
        self._active_since = t
        self._candidate_name = None
        self.last_status = f"Switched → {matched.name}"
        return matched

    def _sensory_phrase(
        self,
        rule_name: str | None,
        feat: WaveformFeatures | None,
        rule: ActivityRule | None = None,
    ) -> str:
        """Plain-English, setting-free, number-free feel description for any rule (built-in or custom)."""
        name = (rule_name or "").lower()
        if "peak" in name or "climax" in name:
            base = "intense, full-depth peak rhythm"
        elif "slow" in name or "tease" in name:
            base = "slow, light teasing"
        elif "upper" in name or "tip" in name or "hj" in name or "bj" in name:
            base = "focused upper teasing"
        elif "hold" in name or "edge" in name:
            base = "lingering edge-hold"
        elif "full" in name or "piv" in name or "steady" in name:
            base = "steady, full-depth rhythm"
        elif feat is not None:
            # Works for ANY user-created custom rule based on actual waveform shape
            if feat.dwell_percent >= 35.0:
                base = "lingering pauses and holds"
            elif feat.travel_speed < 0.8:
                base = "slow, gentle movement"
            elif feat.center_percent >= 55.0:
                base = "focused upper movement"
            elif feat.center_percent <= 35.0:
                base = "deep, low grinding rhythm"
            elif feat.center_percent <= 48.0:
                base = "deep, full-length rhythm"
            else:
                base = "mid-range rhythmic motion"
        elif rule is not None:
            # Fallback from the custom rule's own condition ranges
            if rule.min_dwell >= 30.0:
                base = "lingering pauses and holds"
            elif rule.max_travel_speed <= 0.9:
                base = "slow, gentle movement"
            elif rule.min_center >= 55.0:
                base = "focused upper movement"
            elif rule.max_center <= 35.0:
                base = "deep, low grinding rhythm"
            elif rule.max_center <= 48.0:
                base = "deep, full-length rhythm"
            elif rule.energy_band in ("testing", "challenging", "challenging+"):
                base = "energetic, building rhythm"
            else:
                base = "a new rhythmic pattern"
        else:
            return ""
        if feat is not None:
            qualifiers: list[str] = []
            if feat.dwell_percent >= 35.0 and "hold" not in base and "pause" not in base:
                qualifiers.append("with lingering pauses")
            if feat.energy_band == "testing" and "peak" not in base:
                qualifiers.append("at peak intensity")
            elif feat.energy_band == "relaxing" and "slow" not in base:
                qualifiers.append("soft and unhurried")
            if feat.trend == "building":
                qualifiers.append("building gradually")
            elif feat.trend == "easing":
                qualifiers.append("easing back")
            if qualifiers:
                return f"{base}, {', '.join(qualifiers)}"
        return base

    def narration_cue(self, now: float | None = None) -> str:
        """Compact plain-English cue for AI narration (no setting names, no numbers)."""
        t = self.clock() if now is None else float(now)
        feat = self.last_features
        if feat is None:
            return ""
        if feat.activity != "active":
            return "The rhythm is resting quietly right now."
        active_rule_obj = next((r for r in self.rules if r.name == self.active_rule_name), None)
        cur_phrase = self._sensory_phrase(self.active_rule_name, feat, active_rule_obj)
        parts: list[str] = []
        if cur_phrase:
            parts.append(f"Current feel: {cur_phrase}.")
        if self._scheduled_rule is not None and self._scheduled_at is not None:
            rem = self._scheduled_at - t
            if -0.5 <= rem <= 15.0:
                up_phrase = self._sensory_phrase(
                    self._scheduled_rule.name, self._scheduled_features, self._scheduled_rule
                )
                if up_phrase and up_phrase != cur_phrase:
                    parts.append(f"Shifting soon into {up_phrase}.")
        return " ".join(parts)

    def status_dict(self) -> dict[str, Any]:
        now = self.clock()
        sched_in = (
            round(max(0.0, self._scheduled_at - now), 1)
            if (self._scheduled_rule is not None and self._scheduled_at is not None)
            else None
        )
        return {
            "active_rule": self.active_rule_name,
            "status": self.last_status,
            "min_hold_seconds": self.min_hold_seconds,
            "scheduled_rule": (self._scheduled_rule.name if self._scheduled_rule else None),
            "scheduled_in_seconds": sched_in,
            "narration_cue": self.narration_cue(now),
            "features": (self.last_features.to_dict() if self.last_features else None),
            "rules": rules_to_list(self.rules),
        }


def open_activity_rules_editor(
    parent,
    rules: list[ActivityRule],
    *,
    spatial_options: tuple[str, ...],
    secondary_spatial_options: tuple[str, ...] = (),
    top_focus_options: tuple[str, ...] = (),
    prostate_mode_options: tuple[str, ...] = (),
    texture_options: tuple[str, ...],
    variation_options: tuple[str, ...],
    symphony_options: tuple[str, ...],
    harmony_options: tuple[str, ...],
    effect_options: tuple[str, ...] = (),
    on_save: Callable[[list[ActivityRule]], None],
) -> None:
    """Open a horizontally & vertically scrollable Tk dialog for Activity Auto-Switch rules."""
    import tkinter as tk
    from tkinter import ttk

    win = tk.Toplevel(parent)
    win.title("Activity Auto-Switch Rules")
    win.geometry("1340x520")
    win.minsize(960, 380)
    win.transient(parent)

    working: list[ActivityRule] = [ActivityRule(**r.to_dict()) for r in rules]

    ttk.Label(
        win,
        text=(
            "Rules are checked top-to-bottom using p10-p90 Amp %, Center %, Travel /s, Dwell %, and script-normalized Energy. "
            "Leave an action blank to keep it unchanged; scroll right for more action columns."
        ),
        foreground="#4b5563",
    ).pack(anchor="w", padx=12, pady=(10, 6))

    table_wrap = ttk.Frame(win)
    table_wrap.pack(side="top", fill="both", expand=True, padx=12)
    table_wrap.rowconfigure(0, weight=1)
    table_wrap.columnconfigure(0, weight=1)

    canvas = tk.Canvas(table_wrap, highlightthickness=0)
    vscroll = ttk.Scrollbar(table_wrap, orient="vertical", command=canvas.yview)
    hscroll = ttk.Scrollbar(table_wrap, orient="horizontal", command=canvas.xview)
    rows_frame = ttk.Frame(canvas)
    rows_frame.bind("<Configure>", lambda _e: canvas.configure(scrollregion=canvas.bbox("all")))
    canvas.create_window((0, 0), window=rows_frame, anchor="nw")
    canvas.configure(yscrollcommand=vscroll.set, xscrollcommand=hscroll.set)
    canvas.grid(row=0, column=0, sticky="nsew")
    vscroll.grid(row=0, column=1, sticky="ns")
    hscroll.grid(row=1, column=0, sticky="ew")

    row_vars: list[dict[str, Any]] = []

    def _collect() -> list[ActivityRule]:
        out: list[ActivityRule] = []
        for rv in row_vars:
            out.append(ActivityRule.from_dict({
                "name": rv["name"].get(),
                "enabled": rv["enabled"].get(),
                "min_amplitude": rv["min_amp"].get(),
                "max_amplitude": rv["max_amp"].get(),
                "min_center": rv["min_ctr"].get(),
                "max_center": rv["max_ctr"].get(),
                "min_travel_speed": rv["min_trv"].get(),
                "max_travel_speed": rv["max_trv"].get(),
                "min_dwell": rv["min_dwl"].get(),
                "max_dwell": rv["max_dwl"].get(),
                "energy_band": rv["energy"].get(),
                "regularity": rv["reg"].get(),
                "trend": rv["trend"].get(),
                "primary_spatial": rv["spatial"].get(),
                "secondary_spatial": rv["sec_spatial"].get(),
                "top_focus": rv["top_focus"].get(),
                "prostate_mode": rv["prostate_mode"].get(),
                "texture": rv["texture"].get(),
                "variation": rv["variation"].get(),
                "symphony_mix": rv["symphony"].get(),
                "prostate_harmony": rv["harmony"].get(),
                "entry_effect": rv["effect"].get(),
            }))
        return out

    headers = (
        "On", "Rule name",
        "Amp %", "Center %", "Travel /s", "Dwell %", "Energy", "Rhythm", "Trend",
        "Primary Spatial", "Secondary Spatial", "Top Focus", "Prostate Mode",
        "Texture", "Variation", "Symphony Mix", "Prostate Harmony", "Entry Effect", "",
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
        sec_vals = ("",) + tuple(secondary_spatial_options)
        tf_vals = ("",) + tuple(top_focus_options)
        pm_vals = ("",) + tuple(prostate_mode_options)
        tx_vals = ("",) + tuple(texture_options)
        va_vals = ("",) + tuple(variation_options)
        sy_vals = ("",) + tuple(symphony_options)
        ha_vals = ("",) + tuple(harmony_options)
        fx_vals = ("",) + tuple(effect_options)

        for idx, rule in enumerate(working, start=1):
            rv = {
                "enabled": tk.BooleanVar(value=rule.enabled),
                "name": tk.StringVar(value=rule.name),
                "min_amp": tk.StringVar(value=f"{rule.min_amplitude:g}"),
                "max_amp": tk.StringVar(value=f"{rule.max_amplitude:g}"),
                "min_ctr": tk.StringVar(value=f"{rule.min_center:g}"),
                "max_ctr": tk.StringVar(value=f"{rule.max_center:g}"),
                "min_trv": tk.StringVar(value=f"{rule.min_travel_speed:g}"),
                "max_trv": tk.StringVar(value=f"{rule.max_travel_speed:g}"),
                "min_dwl": tk.StringVar(value=f"{rule.min_dwell:g}"),
                "max_dwl": tk.StringVar(value=f"{rule.max_dwell:g}"),
                "energy": tk.StringVar(value=rule.energy_band),
                "reg": tk.StringVar(value=rule.regularity),
                "trend": tk.StringVar(value=rule.trend),
                "spatial": tk.StringVar(value=rule.primary_spatial),
                "sec_spatial": tk.StringVar(value=rule.secondary_spatial),
                "top_focus": tk.StringVar(value=rule.top_focus),
                "prostate_mode": tk.StringVar(value=rule.prostate_mode),
                "texture": tk.StringVar(value=rule.texture),
                "variation": tk.StringVar(value=rule.variation),
                "symphony": tk.StringVar(value=rule.symphony_mix),
                "harmony": tk.StringVar(value=rule.prostate_harmony),
                "effect": tk.StringVar(value=rule.entry_effect),
            }
            row_vars.append(rv)
            ttk.Checkbutton(rows_frame, variable=rv["enabled"]).grid(row=idx, column=0, padx=2, pady=2)
            ttk.Entry(rows_frame, textvariable=rv["name"], width=18).grid(row=idx, column=1, padx=2, pady=2)

            for col, (lo_k, hi_k) in (
                (2, ("min_amp", "max_amp")),
                (3, ("min_ctr", "max_ctr")),
                (4, ("min_trv", "max_trv")),
                (5, ("min_dwl", "max_dwl")),
            ):
                f = ttk.Frame(rows_frame)
                f.grid(row=idx, column=col, padx=2, pady=2)
                ttk.Entry(f, textvariable=rv[lo_k], width=4).pack(side="left")
                ttk.Label(f, text="–").pack(side="left")
                ttk.Entry(f, textvariable=rv[hi_k], width=4).pack(side="left")

            ttk.Combobox(rows_frame, textvariable=rv["energy"], values=ENERGY_BANDS, state="readonly", width=11).grid(row=idx, column=6, padx=2)
            ttk.Combobox(rows_frame, textvariable=rv["reg"], values=REGULARITIES, state="readonly", width=9).grid(row=idx, column=7, padx=2)
            ttk.Combobox(rows_frame, textvariable=rv["trend"], values=TRENDS, state="readonly", width=8).grid(row=idx, column=8, padx=2)
            ttk.Combobox(rows_frame, textvariable=rv["spatial"], values=sp_vals, state="readonly", width=13).grid(row=idx, column=9, padx=2)
            ttk.Combobox(rows_frame, textvariable=rv["sec_spatial"], values=sec_vals, state="readonly", width=14).grid(row=idx, column=10, padx=2)
            ttk.Combobox(rows_frame, textvariable=rv["top_focus"], values=tf_vals, state="readonly", width=12).grid(row=idx, column=11, padx=2)
            ttk.Combobox(rows_frame, textvariable=rv["prostate_mode"], values=pm_vals, state="readonly", width=18).grid(row=idx, column=12, padx=2)
            ttk.Combobox(rows_frame, textvariable=rv["texture"], values=tx_vals, state="readonly", width=10).grid(row=idx, column=13, padx=2)
            ttk.Combobox(rows_frame, textvariable=rv["variation"], values=va_vals, state="readonly", width=10).grid(row=idx, column=14, padx=2)
            ttk.Combobox(rows_frame, textvariable=rv["symphony"], values=sy_vals, state="readonly", width=14).grid(row=idx, column=15, padx=2)
            ttk.Combobox(rows_frame, textvariable=rv["harmony"], values=ha_vals, state="readonly", width=14).grid(row=idx, column=16, padx=2)
            ttk.Combobox(rows_frame, textvariable=rv["effect"], values=fx_vals, state="readonly", width=14).grid(row=idx, column=17, padx=2)

            act_f = ttk.Frame(rows_frame)
            act_f.grid(row=idx, column=18, padx=2)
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
