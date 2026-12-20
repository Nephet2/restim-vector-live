"""Incoming L0 shaping (alpha100): live filters, script smoothing, and engine responsiveness."""
import json
import math
import random

import pytest

from vector1a.input_pipeline import InputPipeline
from vector1a.l0_shaping import (ADAPTIVE, AS_WRITTEN, SHAPING_MODES, SOFT_REVERSALS, VIRTUAL_INERTIA,
                                 L0Shaper, normalize_mode, significant_reversals,
                                 smooth_script_positions)
from vector1a.timeline import FunscriptTimeline

DT = 1 / 60


def triangle(t, hz=1.5, low=0.05, high=0.95):
    phase = (t * hz) % 1.0
    tri = 2 * phase if phase < 0.5 else 2 - 2 * phase
    return low + (high - low) * tri


def run(shaper, signal, seconds=10.0):
    out = []
    for i in range(int(seconds / DT)):
        t = i * DT
        out.append(shaper.process(signal(t), t))
    return out


def shaped(mode, strength):
    s = L0Shaper()
    s.configure(mode, strength)
    return s


@pytest.mark.parametrize("mode", SHAPING_MODES)
def test_zero_strength_and_as_written_are_exact_passthrough(mode):
    for s in (shaped(mode, 0.0), shaped(AS_WRITTEN, 1.0)):
        values = [random.Random(i).random() for i in range(200)]
        assert [s.process(v, i * DT) for i, v in enumerate(values)] == values


def test_unknown_mode_falls_back_to_as_written():
    assert normalize_mode("Bogus") == AS_WRITTEN
    s = shaped("Bogus", 1.0)
    assert s.mode == AS_WRITTEN and not s.active


@pytest.mark.parametrize("mode", [SOFT_REVERSALS, VIRTUAL_INERTIA, ADAPTIVE])
@pytest.mark.parametrize("strength", [0.25, 0.5, 1.0])
def test_strokes_keep_most_of_their_range_and_stay_in_bounds(mode, strength):
    out = run(shaped(mode, strength), triangle)[120:]
    assert all(0.0 <= x <= 1.0 for x in out)
    # 1.5 Hz full strokes keep at least 80% of their 0.90 travel (soft reversals trims tips most).
    assert max(out) - min(out) >= 0.80 * 0.90


def test_inertia_keeps_full_stroke_length():
    out = run(shaped(VIRTUAL_INERTIA, 1.0), triangle)[120:]
    assert max(out) == pytest.approx(0.95, abs=0.01)
    assert min(out) == pytest.approx(0.05, abs=0.01)


def spike_peak(mode, strength):
    s = shaped(mode, strength)
    return max(s.process(0.5 + (0.45 if i == 30 else 0.0), i * DT) for i in range(60))


@pytest.mark.parametrize("mode", [SOFT_REVERSALS, VIRTUAL_INERTIA, ADAPTIVE])
def test_one_tick_spike_is_softened_more_with_strength(mode):
    gentle, strong = spike_peak(mode, 0.25), spike_peak(mode, 1.0)
    assert strong < 0.80          # a 0.45 jump for one tick no longer arrives whole
    assert strong <= gentle + 1e-9


@pytest.mark.parametrize("mode", [SOFT_REVERSALS, ADAPTIVE])
def test_slow_jitter_is_reduced(mode):
    rng = random.Random(7)
    noise = [rng.uniform(-0.03, 0.03) for _ in range(600)]
    s = shaped(mode, 0.5)
    residual = [s.process(0.5 + 0.2 * math.sin(i * DT) + noise[i], i * DT) - (0.5 + 0.2 * math.sin(i * DT))
                for i in range(600)][60:]
    rms_in = math.sqrt(sum(n * n for n in noise[60:]) / len(residual))
    rms_out = math.sqrt(sum(r * r for r in residual) / len(residual))
    assert rms_out < 0.7 * rms_in


@pytest.mark.parametrize("mode", [SOFT_REVERSALS, VIRTUAL_INERTIA, ADAPTIVE])
def test_pause_or_seek_snaps_instead_of_gliding(mode):
    s = shaped(mode, 1.0)
    for i in range(30):
        s.process(0.1, i * DT)
    assert s.process(0.9, 30 * DT + 0.5) == 0.9   # half a second later: a seek, not motion


def test_mode_change_starts_cleanly():
    s = shaped(SOFT_REVERSALS, 1.0)
    for i in range(30):
        s.process(0.2, i * DT)
    s.configure(ADAPTIVE, 1.0)
    assert s.process(0.8, 31 * DT) == 0.8


def test_lag_estimate_reported_only_for_delaying_modes():
    assert shaped(AS_WRITTEN, 1.0).nominal_lag_ms() == 0.0
    assert shaped(VIRTUAL_INERTIA, 1.0).nominal_lag_ms() == 0.0
    assert 0 < shaped(SOFT_REVERSALS, 1.0).nominal_lag_ms() <= 60
    assert 0 < shaped(ADAPTIVE, 1.0).nominal_lag_ms() <= 60


# ----- Pipeline and engine guardrails -------------------------------------------------------------

class _Engine:
    def __init__(self):
        self.values = []

    def receive_l0(self, value, interval_ms, now, **_):
        self.values.append(value)


class _Timeline:
    def __init__(self):
        self.observed = []

    def observe_live(self, value, now):
        self.observed.append(value)


class _Generated:
    active = False


class _Tempo:
    @staticmethod
    def transform(value, now):
        return value


def test_pipeline_shapes_engine_input_but_timeline_sees_raw():
    engine, timeline = _Engine(), _Timeline()
    pipe = InputPipeline(engine, timeline, _Generated(), _Tempo())
    pipe.shaper.configure(VIRTUAL_INERTIA, 1.0)
    for i in range(40):
        pipe.receive_authored(0.5 + (0.45 if i == 20 else 0.0), 0, i * DT)
    assert max(timeline.observed) == pytest.approx(0.95)
    assert max(engine.values) < 0.8
    assert pipe.latest_authored_l0 == pytest.approx(0.5)


def test_engine_still_detects_strokes_and_speed_with_shaping():
    from vector1a.engine import VectorEngine
    results = {}
    for mode in (AS_WRITTEN, SOFT_REVERSALS, VIRTUAL_INERTIA, ADAPTIVE):
        engine = VectorEngine(lambda _sample: None)
        shaper = shaped(mode, 0.5)
        engine.rebase_input(triangle(0), 0.0)
        for i in range(1, int(6 / DT)):
            t = i * DT
            engine.receive_l0(shaper.process(triangle(t), t), 0, t)
        results[mode] = (len(engine._completed_strokes), engine.diagnostics().speed_percent
                         if hasattr(engine.diagnostics(), "speed_percent") else None)
    base_strokes = results[AS_WRITTEN][0]
    assert base_strokes >= 15
    for mode, (strokes, _speed) in results.items():
        # Same stroke count within one: reversals are neither lost nor invented.
        assert abs(strokes - base_strokes) <= 1, (mode, strokes, base_strokes)


# ----- Loaded funscript smoothing ----------------------------------------------------------------

def jittery_script(seed=3):
    """Strokes with keyframes every 50 ms, plus AI-tracking jitter on the in-between points."""
    rng = random.Random(seed)
    times, positions, peaks, clean = [], [], [], []
    t = 0.0
    for stroke in range(12):
        low, high = (0.1, 0.9) if stroke % 2 == 0 else (0.9, 0.1)
        steps = 8
        for k in range(steps):
            p = low + (high - low) * k / steps
            clean.append(p)
            if k:
                p += rng.uniform(-0.04, 0.04)
            else:
                peaks.append(len(times))
            times.append(round(t, 3))
            positions.append(min(1.0, max(0.0, p)))
            t += 0.05
    times.append(round(t, 3))
    positions.append(0.1)
    clean.append(0.1)
    peaks.append(len(times) - 1)
    jittery_script.clean = clean
    return times, positions, peaks


def roughness(values):
    """Sum of |second difference|: staircases and jitter show up here."""
    return sum(abs(values[i + 1] - 2 * values[i] + values[i - 1]) for i in range(1, len(values) - 1))


def test_reversals_found_and_jitter_ignored():
    times, positions, peaks = jittery_script()
    kept = significant_reversals(times, positions, min_swing=0.08)
    assert set(peaks) <= kept
    assert len(kept) <= len(peaks) + 2


def test_script_smoothing_keeps_peaks_exact_and_reduces_jitter():
    times, positions, peaks = jittery_script()
    smoothed = smooth_script_positions(times, positions, 0.6)
    for i in peaks:
        assert smoothed[i] == positions[i]
    assert max(smoothed) == max(positions) and min(smoothed) == min(positions)
    clean = jittery_script.clean
    rms = lambda xs: math.sqrt(sum((x - c) ** 2 for x, c in zip(xs, clean)) / len(clean))
    assert rms(smoothed) < 0.7 * rms(positions)


def test_script_smoothing_zero_is_identity():
    times, positions, _ = jittery_script()
    assert smooth_script_positions(times, positions, 0.0) == positions


def test_timeline_smoothing_affects_output_but_not_clock_matching(tmp_path):
    times, positions, peaks = jittery_script()
    path = tmp_path / "jitter.funscript"
    path.write_text(json.dumps({"actions": [{"at": int(round(t * 1000)), "pos": round(p * 100)}
                                            for t, p in zip(times, positions)]}))
    timeline = FunscriptTimeline()
    timeline.load(str(path))
    raw_mid = timeline.sample_position(times[3])
    timeline.set_script_smoothing(0.6)
    assert timeline.script_smoothing == pytest.approx(0.6)
    assert timeline.sample_position(times[peaks[2]]) == pytest.approx(round(positions[peaks[2]] * 100) / 100)
    with timeline._lock:
        assert timeline._interp_locked(times[3]) == pytest.approx(raw_mid)  # matching path untouched
    timeline.set_script_smoothing(0.0)
    assert timeline.sample_position(times[3]) == pytest.approx(raw_mid)


def test_script_top_and_bottom_bias_preserve_cycle_amplitude():
    from vector1a.l0_shaping import BIAS_BOTTOM, BIAS_OFF, BIAS_TOP, bias_script_positions

    # 3 partial cycles (0.35 <-> 0.65, amplitude 0.30) followed by 3 full cycles (0.0 <-> 1.0)
    times = [i * 0.5 for i in range(13)]
    positions = [0.35, 0.65, 0.35, 0.65, 0.35, 0.65, 0.0, 1.0, 0.0, 1.0, 0.0, 1.0, 0.0]

    assert bias_script_positions(times, positions, BIAS_OFF, 1.0) == positions

    top = bias_script_positions(times, positions, BIAS_TOP, 1.0)
    # Partial cycles shift to 0.70 <-> 1.00 (amplitude 0.30 preserved!)
    assert top[1] == pytest.approx(1.0, abs=1e-6)
    assert top[2] == pytest.approx(0.70, abs=1e-6)
    assert top[3] == pytest.approx(1.0, abs=1e-6)
    # Full cycles remain untouched at 0.0 <-> 1.0
    assert top[7] == pytest.approx(1.0, abs=1e-6)
    assert top[8] == pytest.approx(0.0, abs=1e-6)
    assert top[9] == pytest.approx(1.0, abs=1e-6)

    bot = bias_script_positions(times, positions, BIAS_BOTTOM, 1.0)
    # Partial cycles shift to 0.00 <-> 0.30 (amplitude 0.30 preserved!)
    assert bot[1] == pytest.approx(0.30, abs=1e-6)
    assert bot[2] == pytest.approx(0.0, abs=1e-6)
    assert bot[3] == pytest.approx(0.30, abs=1e-6)
    # Full cycles remain untouched at 0.0 <-> 1.0
    assert bot[7] == pytest.approx(1.0, abs=1e-6)
    assert bot[8] == pytest.approx(0.0, abs=1e-6)


def test_live_shaper_top_and_bottom_bias():
    from vector1a.l0_shaping import AS_WRITTEN, BIAS_BOTTOM, BIAS_TOP, L0Shaper

    shaper = L0Shaper()
    shaper.configure(AS_WRITTEN, 0.5, bias_mode=BIAS_TOP, bias_strength=1.0)
    # Stream 4 seconds of partial 0.35 <-> 0.65 sine strokes at 50 Hz
    out = []
    for i in range(200):
        t = i * 0.02
        val = 0.50 + 0.15 * math.sin(2 * math.pi * 1.0 * t)
        out.append(shaper.process(val, t))
    tail = out[-50:]  # last full second after envelope settles
    assert max(tail) > 0.92
    assert min(tail) > 0.62
    assert (max(tail) - min(tail)) == pytest.approx(0.30, abs=0.05)

    shaper.configure(AS_WRITTEN, 0.5, bias_mode=BIAS_BOTTOM, bias_strength=1.0)
    shaper.reset()
    out_b = []
    for i in range(200):
        t = i * 0.02
        val = 0.50 + 0.15 * math.sin(2 * math.pi * 1.0 * t)
        out_b.append(shaper.process(val, t))
    tail_b = out_b[-50:]
    assert min(tail_b) < 0.08
    assert max(tail_b) < 0.38
    assert (max(tail_b) - min(tail_b)) == pytest.approx(0.30, abs=0.05)


def test_auto_bias_follows_top_focus():
    from vector1a.l0_shaping import BIAS_AUTO, BIAS_BOTTOM, BIAS_OFF, BIAS_TOP, effective_bias_for_focus

    assert effective_bias_for_focus(BIAS_AUTO, "Glans Focus") == BIAS_TOP
    assert effective_bias_for_focus(BIAS_AUTO, "Root Focus") == BIAS_BOTTOM
    assert effective_bias_for_focus(BIAS_AUTO, "Lower Shaft Focus") == BIAS_BOTTOM
    assert effective_bias_for_focus(BIAS_AUTO, "Shaft Focus") == BIAS_OFF
    assert effective_bias_for_focus(BIAS_AUTO, "Top Sweep") == BIAS_OFF
    assert effective_bias_for_focus(BIAS_AUTO, "Top Full") == BIAS_OFF
    assert effective_bias_for_focus(BIAS_TOP, "Root Focus") == BIAS_TOP
    assert effective_bias_for_focus(BIAS_OFF, "Glans Focus") == BIAS_OFF
