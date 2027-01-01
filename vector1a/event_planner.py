"""Whole-script funscript structural analyzer, Custom Event auto-planner, and Gwendolyn arc map.

Given a loaded funscript's actions, segments the full session into structural
phases (calm, build, steady, pause/resume, peak) in <0.2 s, places well-spaced
Edger-compatible Custom Events (never overwriting hand-authored .events.yml),
and produces a plain-English narrative arc for Gwendolyn.
"""
from __future__ import annotations

from dataclasses import dataclass, field
import math
from typing import Any, Sequence

DENSITY_CONFIG: dict[str, tuple[float, int]] = {
    "Sparse": (120.0, 8),    # (min_gap_seconds, max_events_per_30min)
    "Balanced": (75.0, 14),
    "Active": (45.0, 22),
}
DENSITY_CHOICES = tuple(DENSITY_CONFIG.keys())

CALM_RECIPES = ("breath", "heartbeat", "caress", "mcb_calm", "clutch_tranquil")
BUILD_RECIPES = ("mcb_intensity_build", "mcb_tease", "clutch_pulse_wobble")
PEAK_RECIPES = ("mcb_throb", "clutch_pulse_wobble", "mcb_intensity_build")
RESUME_RECIPES = ("shiver", "tap_tap")


@dataclass(frozen=True)
class PlannedEvent:
    time_ms: int
    name: str
    duration_ms: int
    phase: str          # "calm" | "build" | "peak" | "resume"
    reason: str
    params: dict[str, Any] = field(default_factory=dict)

    def to_event_dict(self) -> dict[str, Any]:
        merged = {"duration_ms": int(self.duration_ms), **self.params}
        return {
            "time": int(self.time_ms),
            "name": self.name,
            "params": merged,
        }


@dataclass(frozen=True)
class ArcSegment:
    start_s: float
    end_s: float
    phase: str          # "rest" | "calm" | "steady" | "build" | "peak"
    pace: str           # "resting" | "slow" | "moderate" | "fast"
    range_label: str    # "upper tease" | "mid rhythm" | "full depth" | "low grind"
    energy_score: float

    @property
    def duration_s(self) -> float:
        return max(0.0, self.end_s - self.start_s)


@dataclass
class EventPlan:
    duration_s: float
    density: str
    segments: list[ArcSegment]
    events: list[PlannedEvent]
    arc_summary: str

    def summary_line(self) -> str:
        if not self.events:
            return f"Auto-plan ({self.density}): no candidate event windows found"
        counts: dict[str, int] = {}
        for ev in self.events:
            counts[ev.phase] = counts.get(ev.phase, 0) + 1
        bits = ", ".join(f"{n} {k}" for k, n in counts.items())
        mins = max(1, int(round(self.duration_s / 60.0)))
        return f"Auto-planned {len(self.events)} events across ~{mins} min ({bits})"

    def to_events_data(self) -> dict[str, Any]:
        return {"events": [ev.to_event_dict() for ev in self.events]}

    def to_yaml(self) -> str:
        lines = [
            "# Auto-planned by Vector 1A Event Planner",
            f"# Density: {self.density} | Arc: {self.arc_summary}",
            "events:",
        ]
        for ev in self.events:
            lines.append(f"  - time: {ev.time_ms}  # {ev.phase}: {ev.reason}")
            lines.append(f"    name: {ev.name}")
            lines.append("    params:")
            merged = {"duration_ms": int(ev.duration_ms), **ev.params}
            for k, v in merged.items():
                lines.append(f"      {k}: {v}")
        return "\n".join(lines) + "\n"

    def script_analysis(
        self,
        position_s: float | None,
        *,
        clock_basis: str = "timeline",
    ) -> dict[str, Any]:
        """Structured whole-script map matching Session-Desk & Gwendolyn expectations."""
        if not self.segments:
            return {"available": False}
        pos_valid = (
            position_s is not None
            and math.isfinite(position_s)
            and 0.0 <= float(position_s) <= self.duration_s + 2.0
        )
        current_seg: ArcSegment | None = None
        next_seg: ArcSegment | None = None
        seconds_to_next: float | None = None
        if pos_valid:
            p = float(position_s)
            for idx, seg in enumerate(self.segments):
                if seg.start_s <= p <= seg.end_s + 1e-6:
                    current_seg = seg
                    if idx + 1 < len(self.segments):
                        next_seg = self.segments[idx + 1]
                        seconds_to_next = max(0.0, next_seg.start_s - p)
                    break
            prog_label = (
                "opening" if p < self.duration_s * 0.25 else
                ("mid-session" if p < self.duration_s * 0.72 else "late / finale")
            )
        else:
            prog_label = "unknown"

        def _seg_dict(seg: ArcSegment | None) -> dict[str, Any] | None:
            if seg is None:
                return None
            return {
                "phase": seg.phase,
                "pace": seg.pace,
                "range_label": seg.range_label,
                "progress": prog_label,
            }

        return {
            "available": True,
            "summary": self.arc_summary,
            "position_valid": pos_valid,
            "current": _seg_dict(current_seg),
            "next": _seg_dict(next_seg),
            "seconds_to_next": (None if seconds_to_next is None else round(seconds_to_next, 1)),
            "clock_basis": clock_basis,
            "planned_events_count": len(self.events),
        }

    def narration_arc_cue(self, position_s: float | None) -> str:
        """Plain-English, setting-free, number-free session-arc cue for Gwendolyn."""
        if not self.segments or position_s is None or not math.isfinite(position_s):
            return ""
        p = float(position_s)
        if self.duration_s <= 1.0:
            return ""
        frac = min(1.0, max(0.0, p / self.duration_s))
        peaks_ahead = any(seg.phase == "peak" and seg.start_s > p + 15.0 for seg in self.segments)
        builds_ahead = any(seg.phase == "build" and seg.start_s > p + 15.0 for seg in self.segments)
        if frac < 0.25:
            if peaks_ahead:
                return "Early in the session; plenty of build and stronger peaks still lie ahead."
            return "Early in the session; easing into the rhythm."
        if frac < 0.72:
            if peaks_ahead:
                return "Midway through the session, with a stronger peak still waiting ahead."
            if builds_ahead:
                return "Midway through the session, with another build coming later."
            return "Deep into the heart of the session."
        if peaks_ahead:
            return "Approaching the final peak of the session."
        return "In the closing stretch of the session."

    def orchestra_cue(self, position_s: float | None) -> dict[str, Any]:
        """Unified conductor score for Gwendolyn (contrast, counterpoint, overture/callback, lead-in).

        All text fields are strictly plain-English, setting-free, and number-free so they
        can be injected directly into Gwendolyn's narration and level-cue prompts.
        """
        if not self.segments or position_s is None or not math.isfinite(position_s) or self.duration_s <= 1.0:
            return {"available": False}
        p = float(position_s)
        frac = min(1.0, max(0.0, p / self.duration_s))

        # Find current segment and major peaks
        cur_seg: ArcSegment | None = None
        for seg in self.segments:
            if seg.start_s <= p <= seg.end_s + 1e-6:
                cur_seg = seg
                break
        peak_segs = [s for s in self.segments if s.phase == "peak" and s.duration_s >= 10.0]
        final_peak = peak_segs[-1] if peak_segs else None
        next_peak = next((s for s in peak_segs if s.start_s > p), None)
        sec_to_peak = (next_peak.start_s - p) if next_peak is not None else None

        # 1. Stage & Crescendo Contrast ("breath before the drop" 12-30 s before a major peak)
        in_final_peak = (
            final_peak is not None
            and final_peak.start_s <= p <= final_peak.end_s
            and final_peak.start_s >= self.duration_s * 0.65
        )
        if in_final_peak:
            stage = "final_peak"
            contrast_hint = "Final peak now: let the swell arrive in full rather than pulling back."
        elif cur_seg is not None and cur_seg.phase == "peak":
            stage = "peak_swell"
            contrast_hint = "Peak wave is live: sustain or lift into it cleanly."
        elif sec_to_peak is not None and 12.0 <= sec_to_peak <= 30.0:
            stage = "pre_peak_dip"
            contrast_hint = (
                "A major peak is just ahead: a brief, teasing dip right now creates "
                "contrast so the coming swell hits twice as hard."
            )
        elif frac < 0.18:
            stage = "overture"
            contrast_hint = "Opening stretch: keep changes gentle and unhurried."
        elif cur_seg is not None and cur_seg.phase in ("calm", "rest"):
            stage = "calm_breather"
            contrast_hint = "Quiet breather: ease tension and let anticipation settle."
        else:
            stage = "steady"
            contrast_hint = ""

        # 2. Primary <-> Prostate Counterpoint hint
        if cur_seg is not None and (cur_seg.phase == "peak" or cur_seg.range_label in ("full depth", "low grind")):
            counterpoint_hint = (
                "Bring the deeper lower sensation forward alongside the upper sensation "
                "so both swell together."
            )
        elif cur_seg is not None and cur_seg.range_label == "upper tease":
            counterpoint_hint = (
                "Let the upper sensation take the lead while keeping the deeper lower "
                "sensation soft and supportive."
            )
        else:
            counterpoint_hint = ""

        # 3. Overture Promise & Final-Peak Callback
        overture_hint = ""
        if stage == "overture" and peak_segs:
            overture_hint = (
                "Opening overture: casually promise that you are starting unhurried "
                "and saving the real depth and climax for later."
            )
        elif stage == "final_peak":
            overture_hint = (
                "Final peak callback: this is the big moment you were building toward "
                "from the opening—acknowledge his patience and let it crest."
            )

        # 4. Voice-Before-Beat Lead-In (7-14 s before a planned peak/build event)
        lead_in: dict[str, Any] | None = None
        for ev in self.events:
            if ev.phase not in ("peak", "build"):
                continue
            delta = (ev.time_ms / 1000.0) - p
            if 7.0 <= delta <= 14.0:
                feel = "an intense peak wave" if ev.phase == "peak" else "a rising build"
                lead_in = {
                    "event_key": f"{ev.time_ms}:{ev.name}",
                    "phase": ev.phase,
                    "in_seconds": round(delta, 1),
                    "prompt_hint": (
                        f"A major shift into {feel} is about to land in a few breaths—"
                        "deliver one short, vivid lead-in line right now so your last word "
                        "finishes just as the wave arrives."
                    ),
                }
                break

        return {
            "available": True,
            "stage": stage,
            "arc_summary": self.arc_summary,
            "contrast_hint": contrast_hint,
            "counterpoint_hint": counterpoint_hint,
            "overture_hint": overture_hint,
            "lead_in": lead_in,
        }


def _sample_window_metrics(
    times: list[float],
    positions: list[float],
    start_s: float,
    end_s: float,
) -> dict[str, float]:
    from bisect import bisect_left, bisect_right

    lo_i = max(0, bisect_left(times, start_s) - 1)
    hi_i = min(len(times), bisect_right(times, end_s) + 1)
    pts: list[tuple[float, float]] = []
    for i in range(lo_i, hi_i):
        t = times[i]
        if start_s <= t <= end_s:
            pts.append((t, positions[i]))
    if len(pts) < 2:
        val = positions[lo_i] if lo_i < len(positions) else 0.5
        return {
            "p_amp": 0.0, "p_center": val, "travel_speed": 0.0,
            "rev_rate": 0.0, "dwell_ratio": 1.0, "active": 0.0,
        }
    span = max(0.2, end_s - start_s)
    vals = [p for _, p in pts]
    travel = 0.0
    dwell = 0.0
    reversals = 0
    prev_dir = 0
    for (ta, pa), (tb, pb) in zip(pts, pts[1:]):
        dt = max(1e-4, tb - ta)
        dp = pb - pa
        travel += abs(dp)
        v = dp / dt
        if abs(v) < 0.15:
            dwell += dt
        d = 1 if v > 0.03 else (-1 if v < -0.03 else 0)
        if d and prev_dir and d != prev_dir:
            reversals += 1
        if d:
            prev_dir = d
    # Add un-sampled gap time at start/end as dwell
    covered = max(0.0, pts[-1][0] - pts[0][0])
    dwell += max(0.0, span - covered)
    svals = sorted(vals)
    n = len(svals)
    p10 = svals[n // 10]
    p90 = svals[min(n - 1, (n * 9) // 10)]
    p_amp = max(0.0, p90 - p10)
    p_center = (p10 + p90) / 2.0
    travel_speed = travel / span
    active = 0.0 if (travel_speed < 0.05 and p_amp < 0.05) else 1.0
    return {
        "p_amp": p_amp,
        "p_center": p_center,
        "travel_speed": travel_speed,
        "rev_rate": reversals / span,
        "dwell_ratio": min(1.0, dwell / span),
        "active": active,
    }


def plan_funscript_events(
    actions: Sequence[Any],
    *,
    density: str = "Balanced",
    allow_finale: bool = False,
    param_overrides: dict[str, dict[str, Any]] | None = None,
) -> EventPlan:
    """Analyze a full funscript and generate well-spaced Custom Events + Gwendolyn arc map."""
    if not actions or len(actions) < 2:
        return EventPlan(0.0, density, [], [], "No script loaded")

    times = [float(a.at) for a in actions]
    positions = [min(1.0, max(0.0, float(a.pos))) for a in actions]
    duration = max(0.0, times[-1])
    if duration < 15.0:
        return EventPlan(duration, density, [], [], "Short script")

    dens = density if density in DENSITY_CONFIG else "Balanced"
    min_gap, max_per_30m = DENSITY_CONFIG[dens]
    max_events = max(2, int(round(max_per_30m * max(duration / 1800.0, 0.25))))
    overrides = param_overrides or {}

    # 1. Sample 5-second blocks over 8-second sliding windows
    step_s = 5.0
    win_s = 8.0
    blocks: list[dict[str, float]] = []
    t = 0.0
    while t < duration - 2.0:
        m = _sample_window_metrics(times, positions, t, min(duration, t + win_s))
        m["t"] = t
        blocks.append(m)
        t += step_s

    if not blocks:
        return EventPlan(duration, dens, [], [], "Short script")

    active_speeds = sorted(b["travel_speed"] for b in blocks if b["active"] > 0.5)
    active_amps = [b["p_amp"] for b in blocks if b["active"] > 0.5]
    ref_speed = active_speeds[min(len(active_speeds) - 1, int(len(active_speeds) * 0.90))] if active_speeds else 1.0
    ref_amp = (sum(active_amps) / len(active_amps)) if active_amps else 0.5

    for b in blocks:
        if b["active"] < 0.5:
            b["energy"] = 0.0
        else:
            s_norm = min(1.0, b["travel_speed"] / max(0.25, ref_speed))
            a_norm = min(1.0, b["p_amp"] / max(0.20, ref_amp * 1.4))
            r_norm = min(1.0, b["rev_rate"] / 2.5)
            b["energy"] = 100.0 * (0.55 * s_norm + 0.30 * a_norm + 0.15 * r_norm)

    # 2. Classify each block into structural phase
    n_blk = len(blocks)
    for i, b in enumerate(blocks):
        if b["active"] < 0.5:
            b["phase"] = "rest"
            continue
        # Check if energy rises sharply over next 3-4 blocks (15-20 s)
        ahead_e = [blocks[j]["energy"] for j in range(i + 1, min(n_blk, i + 5)) if blocks[j]["active"] > 0.5]
        rise = (max(ahead_e) - b["energy"]) if ahead_e else 0.0
        if b["energy"] >= 72.0:
            b["phase"] = "peak"
        elif rise >= 18.0 and b["energy"] < 70.0:
            b["phase"] = "build"
        elif b["energy"] < 28.0:
            b["phase"] = "calm"
        else:
            b["phase"] = "steady"

    # 3. Merge contiguous blocks into ArcSegments
    segments: list[ArcSegment] = []
    i = 0
    while i < n_blk:
        ph = str(blocks[i]["phase"])
        j = i + 1
        while j < n_blk and str(blocks[j]["phase"]) == ph:
            j += 1
        seg_blocks = blocks[i:j]
        seg_start = seg_blocks[0]["t"]
        seg_end = min(duration, seg_blocks[-1]["t"] + step_s)
        avg_spd = sum(x["travel_speed"] for x in seg_blocks) / len(seg_blocks)
        avg_ctr = sum(x["p_center"] for x in seg_blocks) / len(seg_blocks)
        avg_e = sum(x["energy"] for x in seg_blocks) / len(seg_blocks)
        pace = "resting" if ph == "rest" else ("slow" if avg_spd < 0.8 else ("moderate" if avg_spd < 1.8 else "fast"))
        range_label = (
            "upper tease" if avg_ctr >= 0.55 else
            ("low grind" if avg_ctr <= 0.35 else ("full depth" if avg_ctr <= 0.48 else "mid rhythm"))
        )
        segments.append(ArcSegment(seg_start, seg_end, ph, pace, range_label, round(avg_e, 1)))
        i = j

    # 4. Build concise whole-script arc summary (merge tiny <10s blips)
    major = [s for s in segments if s.duration_s >= 10.0] or segments
    arc_words: list[str] = []
    phase_labels = {
        "rest": "quiet pause",
        "calm": "gentle warm-up",
        "steady": "steady rhythm",
        "build": "rising build",
        "peak": "intense peak",
    }
    for idx, seg in enumerate(major):
        lbl = phase_labels.get(seg.phase, seg.phase)
        if idx > 0 and seg.phase == "calm":
            lbl = "calm breather"
        if not arc_words or arc_words[-1] != lbl:
            arc_words.append(lbl)
    arc_summary = " → ".join(arc_words[:6]) if arc_words else "Steady session"

    # 5. Collect candidate event placements by structural priority
    # Tuple: (priority, time_s, duration_s, phase, recipe, reason)
    candidates: list[tuple[int, float, float, str, str, str]] = []
    peak_segs = [s for s in segments if s.phase == "peak" and s.duration_s >= 10.0]
    build_segs = [s for s in segments if s.phase == "build" and s.duration_s >= 15.0]
    calm_segs = [s for s in segments if s.phase == "calm" and s.duration_s >= 20.0]

    for idx, seg in enumerate(peak_segs):
        is_final_peak = (idx == len(peak_segs) - 1) and (seg.start_s >= duration * 0.75)
        if allow_finale and is_final_peak and seg.duration_s >= 15.0:
            recipe = "mcb_orgasm_countdown"
            dur = min(25.0, seg.duration_s)
            reason = "final peak climax"
        else:
            recipe = PEAK_RECIPES[idx % len(PEAK_RECIPES)]
            dur = min(18.0, max(8.0, seg.duration_s * 0.85))
            reason = "sustained high-energy peak"
        candidates.append((1, seg.start_s, dur, "peak", recipe, reason))

    for idx, seg in enumerate(build_segs):
        recipe = BUILD_RECIPES[idx % len(BUILD_RECIPES)]
        dur = min(20.0, max(10.0, seg.duration_s * 0.85))
        candidates.append((2, seg.start_s, dur, "build", recipe, "rising energy ramp"))

    # Resumptions after a rest/pause
    resume_idx = 0
    for idx in range(1, len(segments)):
        prev_s, cur_s = segments[idx - 1], segments[idx]
        if prev_s.phase == "rest" and prev_s.duration_s >= 5.0 and cur_s.phase != "rest" and cur_s.duration_s >= 10.0:
            recipe = RESUME_RECIPES[resume_idx % len(RESUME_RECIPES)]
            resume_idx += 1
            candidates.append((3, cur_s.start_s, min(12.0, cur_s.duration_s), "resume", recipe, "motion resumes after pause"))

    for idx, seg in enumerate(calm_segs):
        recipe = CALM_RECIPES[idx % len(CALM_RECIPES)]
        dur = min(30.0, max(12.0, seg.duration_s * 0.7))
        # Center inside the calm stretch
        start_at = seg.start_s + max(0.0, (seg.duration_s - dur) * 0.25)
        candidates.append((4, start_at, dur, "calm", recipe, "calm stretch"))

    # 6. Select non-overlapping, well-spaced events by priority
    candidates.sort(key=lambda item: (item[0], item[1]))
    chosen: list[PlannedEvent] = []
    for _prio, start_s, dur_s, phase, recipe, reason in candidates:
        if len(chosen) >= max_events:
            break
        if start_s < 5.0 or start_s + dur_s > duration - 2.0:
            continue
        start_ms = int(round(start_s * 1000.0))
        dur_ms = int(round(dur_s * 1000.0))
        conflict = False
        for existing in chosen:
            ex_start = existing.time_ms / 1000.0
            ex_end = (existing.time_ms + existing.duration_ms) / 1000.0
            if start_s < ex_end + min_gap and (start_s + dur_s) > ex_start - min_gap:
                conflict = True
                break
        if conflict:
            continue
        chosen.append(PlannedEvent(
            time_ms=start_ms,
            name=recipe,
            duration_ms=dur_ms,
            phase=phase,
            reason=reason,
            params=dict(overrides.get(recipe, {})),
        ))

    chosen.sort(key=lambda ev: ev.time_ms)
    return EventPlan(duration, dens, segments, chosen, arc_summary)
