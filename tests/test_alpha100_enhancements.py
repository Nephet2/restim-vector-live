"""Unit tests for the alpha100 enhancements ported & adapted from Senorgif33's fork."""
from __future__ import annotations

from pathlib import Path

from vector1a import media_clock as mc
from vector1a.engine import VectorEngine, normalize_prostate_stroke_axis
from vector1a.events import (
    ActiveStep,
    EventEngine,
    compute_event_volume_headroom,
    load_director_event_policy,
    scale_volume_for_event_headroom,
)
from vector1a.motion import MotionMode, MotionParameters
from vector1a.send_capture import SendCaptureLog, parse_sample
from vector1a.timeline import FunscriptTimeline


def test_media_filename_stem_handles_windows_and_posix_separators():
    assert mc.media_filename_stem(r"C:\Videos\Sub\Demo Clip.mp4") == "Demo Clip"
    assert mc.media_filename_stem("/mnt/media/Demo Clip.mkv") == "Demo Clip"
    assert mc.media_filename_stem("") is None


def test_find_matching_events_file_prefers_library_when_media_remote(tmp_path):
    lib = tmp_path / "lib"
    lib.mkdir()
    ev = lib / "Show.events.yml"
    ev.write_text("events: []\n", encoding="utf-8")
    # Remote Windows path does not exist locally, should fall back to library cleanly.
    found = mc.find_matching_events_file(r"Z:\NonExistent\Show.mp4", [str(lib)])
    assert found == str(ev.resolve())


def test_poll_mpv_reads_properties_and_timeline_accepts_clock_mpv(monkeypatch):
    props = {
        "pause": False,
        "time-pos": 42.5,
        "duration": 180.0,
        "speed": 1.0,
        "path": "/media/clip.mp4",
        "media-title": "clip.mp4",
    }
    monkeypatch.setattr(mc, "_mpv_get_property", lambda _ep, name, **_kw: props.get(name))
    snap = mc.poll_mpv("/tmp/mpvsocket")
    assert snap.connected is True
    assert snap.player == "MPV"
    assert snap.state == "playing"
    assert snap.position_seconds == 42.5
    assert snap.duration_seconds == 180.0
    assert snap.media_path == "/media/clip.mp4"

    tl = FunscriptTimeline()
    tl.set_clock_mode(FunscriptTimeline.CLOCK_MPV)
    assert tl.metadata()["clock_source"] == FunscriptTimeline.CLOCK_MPV


def test_async_send_capture_writes_and_parses_samples(tmp_path):
    log_path = tmp_path / "capture.log"
    log = SendCaptureLog(log_path, flush_interval=0.05)
    log.write_sample(
        media_ms=12345,
        events_on=True,
        active=["mcb_throb"],
        V0=0.72,
        C0=0.55,
        P0=0.31,
        P3=0.40,
        P1=0.60,
        S1=0.0,
        Vp=0.68,
    )
    log.close()

    lines = log_path.read_text(encoding="utf-8").splitlines()
    assert any("META  session_start" in line for line in lines)
    assert any("META  session_end" in line for line in lines)
    sample_lines = [line for line in lines if "media_ms=12345" in line]
    assert len(sample_lines) == 1
    parsed = parse_sample(sample_lines[0])
    assert parsed["events_on"] == "1"
    assert parsed["active"] == "mcb_throb"
    assert parsed["V0"] == "0.7200"
    assert parsed["C0"] == "0.5500"
    assert parsed["P3"] == "0.4000"
    assert parsed["Vp"] == "0.6800"


def test_event_volume_headroom_computes_peak_and_scales():
    steps = [
        ActiveStep("mcb_throb", "apply_modulation", "volume", 0, 10000,
                   {"amplitude": 0.20, "max_level_offset": 0.0, "mode": "additive"}),
        ActiveStep("test_slaps", "apply_linear_change", "volume", 0, 5000,
                   {"start_value": 0.45, "end_value": 0.45, "mode": "additive"}),
    ]
    headroom, winner = compute_event_volume_headroom(steps)
    assert winner == "mcb_throb"
    assert abs(headroom - 0.20) < 1e-9
    assert abs(scale_volume_for_event_headroom(0.80, headroom) - 0.64) < 1e-9


def test_director_event_allowlist_yaml_loads_and_respects_policy(tmp_path):
    catalog, overrides, min_s, max_s = load_director_event_policy()
    assert "mcb_throb" in catalog
    assert "test_slaps" not in catalog
    assert min_s == 2.0
    assert max_s == 60.0
    assert overrides["mcb_throb"]["throb_amplitude"] == 0.20

    custom_policy = tmp_path / "allow.yml"
    custom_policy.write_text(
        "include:\n  - mcb_tease\nduration_seconds:\n  minimum: 3.0\n  maximum: 45.0\n",
        encoding="utf-8",
    )
    cat2, _ov2, mn2, mx2 = load_director_event_policy(allowlist_path=custom_policy)
    assert list(cat2.keys()) == ["mcb_tease"]
    assert (mn2, mx2) == (3.0, 45.0)


def test_independent_prostate_stroke_axis_status_and_fallback():
    now = [10.0]
    engine = VectorEngine(lambda _s: None, clock=lambda: now[0])
    assert normalize_prostate_stroke_axis("l3") == "L3"
    assert normalize_prostate_stroke_axis("bogus") == "L0"
    assert engine.prostate_axis_status() == "Shared L0"

    engine.configure(
        rate_hz=50, lookahead_seconds=0.5, volume=0.7,
        mode=MotionMode.RESTIM_ORIGINAL, params=MotionParameters(),
        prostate_stroke_axis="L3", prostate_axis_fallback_to_l0=True,
    )
    assert engine.prostate_axis_status() == "L3 silent → using L0"

    engine.receive_prostate_axis("L3", 0.85, 100, received_at=10.0)
    assert engine.prostate_axis_status() == "L3 live"

    # After stale window expires with fallback disabled, status shows held.
    engine.configure(
        rate_hz=50, lookahead_seconds=0.5, volume=0.7,
        mode=MotionMode.RESTIM_ORIGINAL, params=MotionParameters(),
        prostate_stroke_axis="L3", prostate_axis_fallback_to_l0=False,
    )
    now[0] = 15.0
    assert engine.prostate_axis_status() == "L3 silent (prostate held)"
