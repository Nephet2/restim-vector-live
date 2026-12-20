from __future__ import annotations

from bisect import bisect_right
from collections import deque
from dataclasses import dataclass
import json
import math
import os
import random
import threading
import time
from typing import Callable

from .l0_shaping import (BIAS_OFF, bias_script_positions, normalize_bias_mode,
                         smooth_script_positions)
from .media_clock import (
    DEFAULT_MPV_IPC_PATH, MediaSnapshot, find_matching_funscript, poll_mpc, poll_mpv, poll_vlc,
)
from .motion import restim_arc


KEYFRAME_ARC_REVERSAL_PROBABILITY = 0.075


@dataclass(frozen=True)
class FunscriptAction:
    at: float  # seconds
    pos: float  # 0..1


class FunscriptTimeline:
    """Read-only funscript timeline and lightweight MFP/L0 synchroniser.

    The timeline observes incoming L0 to estimate media/script time and can
    run an internal preview clock. The tempo transform can request positions
    from the authored script.
    """

    CLOCK_AUTO = "Auto media player"
    CLOCK_VLC = "VLC direct"
    CLOCK_MPC = "MPC direct"
    CLOCK_MPV = "MPV direct"
    CLOCK_MFP = "MFP pattern sync"
    CLOCK_MANUAL = "Manual preview"
    INTERPOLATIONS = ("Linear", "Gradient")

    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self.clock = clock
        self._lock = threading.RLock()
        self._actions: list[FunscriptAction] = []
        self._times: list[float] = []
        self._gradients: tuple[float, ...] = ()
        # Output copy of the keyframes after optional smoothing (alpha100). Clock matching keeps
        # using the authored keyframes so MFP pattern sync is unaffected.
        self._script_smoothing = 0.0
        self._script_bias_mode = BIAS_OFF
        self._script_bias_strength = 1.0
        self._raw_positions: list[float] = []
        self._out_positions: list[float] = []
        self._out_gradients: tuple[float, ...] = ()
        self._arc_directions: tuple[int, ...] = ()
        self._interpolation = "Linear"
        self._path: str = ""
        self._duration = 0.0
        self._clock_mode = self.CLOCK_MFP
        self._manual_position = 0.0
        self._manual_anchor_position = 0.0
        self._manual_anchor_clock = clock()
        self._manual_playing = False
        self._live: deque[tuple[float, float]] = deque(maxlen=256)
        self._last_live_kept = -math.inf
        self._match_position: float | None = None
        self._match_score: float | None = None
        self._match_updated_at = 0.0
        self._global_peak_speed = 1.0
        self._global_mean_amplitude = 0.5
        self._media_host = "127.0.0.1"
        self._vlc_port = 8080
        self._vlc_password = ""
        self._mpc_port = 13579
        self._mpv_ipc_path = DEFAULT_MPV_IPC_PATH
        self._script_library_dirs: list[str] = []
        self._auto_load_script = True
        self._media_snapshot: MediaSnapshot | None = None
        self._media_snapshot_received_at: float | None = None
        self._media_poll_inflight = False
        self._last_media_poll_at = -math.inf
        self._last_media_path: str | None = None
        self._last_auto_loaded_for_media: str | None = None
        self._auto_load_note: str | None = None
        self._media_clock_health = "unknown"
        self._media_last_position: float | None = None
        self._media_progress_changed_at: float | None = None

    def mfp_transport(self):
        # Sample MPC-HC directly even when only MFP has the funscript loaded.
        with self._lock:
            snap = self._media_snapshot
            received = self._media_snapshot_received_at
            if (self._clock_mode not in (self.CLOCK_AUTO, self.CLOCK_MPC)
                    or not snap or snap.player != "MPC" or not snap.connected
                    or snap.position_seconds is None or not math.isfinite(snap.position_seconds)
                    or self._media_clock_health == "stale" or received is None
                    or self.clock() - received >= 1.5):
                return None
            state = str(snap.state or "").strip().lower()
            playing = (state in ("playing", "play") and math.isfinite(snap.rate) and snap.rate > 0
                       and (snap.duration_seconds is None or snap.duration_seconds <= 0
                            or snap.position_seconds < snap.duration_seconds))
            return {"playing": playing, "position": float(snap.position_seconds),
                    "received_at": received, "source": snap.media_path or snap.title,
                    "precise": snap.position_source == "position_ms", "rate": float(snap.rate)}

    def passage_transport(self):
        with self._lock:
            snap = self._media_snapshot
            valid = (self._clock_mode in (self.CLOCK_AUTO, self.CLOCK_MPC, self.CLOCK_VLC, self.CLOCK_MPV)
                     and self._media_clock_health != "stale" and snap is not None
                     and snap.connected and snap.position_seconds is not None
                     and self._media_snapshot_received_at is not None
                     and self.clock() - self._media_snapshot_received_at < 3.0)
            return {"valid": bool(valid),
                    "playing": bool(snap and str(snap.state).lower() in ("playing", "play")),
                    "position_seconds": self.position_seconds() if valid else None,
                    "source": self._last_media_path}

    @property
    def loaded(self) -> bool:
        with self._lock:
            return bool(self._actions)

    def actions_copy(self) -> list[FunscriptAction]:
        with self._lock:
            return list(self._actions)

    def load(self, path: str) -> dict:
        path = os.path.abspath(os.path.expanduser(path))
        with open(path, "r", encoding="utf-8-sig") as fh:
            data = json.load(fh)
        raw = data.get("actions") if isinstance(data, dict) else None
        if not isinstance(raw, list) or len(raw) < 2:
            raise ValueError("funscript must contain at least two actions")
        actions: list[FunscriptAction] = []
        for item in raw:
            if not isinstance(item, dict):
                continue
            try:
                at = float(item["at"]) / 1000.0
                pos = min(1.0, max(0.0, float(item["pos"]) / 100.0))
            except (KeyError, TypeError, ValueError, OverflowError):
                continue
            if not math.isfinite(at):
                continue
            if actions and at < actions[-1].at:
                raise ValueError("funscript actions must be ordered by time")
            if actions and abs(at - actions[-1].at) < 1e-9:
                actions[-1] = FunscriptAction(at, pos)
            else:
                actions.append(FunscriptAction(at, pos))
        if len(actions) < 2:
            raise ValueError("funscript contains too few valid actions")
        return self.load_actions(actions, path)

    def load_actions(self, actions: list[FunscriptAction], path: str = "") -> dict:
        """Install ordered actions (seconds, 0-1) as the timeline: a file's, or v107's MFP lookahead track."""
        if len(actions) < 2:
            raise ValueError("timeline needs at least two actions")
        duration = actions[-1].at
        gradients = self._monotone_gradients(actions)
        arc_directions = self._keyframe_arc_directions(actions)
        peak = 0.0
        amplitudes: list[float] = []
        for a, b in zip(actions, actions[1:]):
            dt = max(1e-6, b.at - a.at)
            peak = max(peak, abs(b.pos - a.pos) / dt)
            amplitudes.append(abs(b.pos - a.pos))
        with self._lock:
            self._actions = actions
            self._times = [x.at for x in actions]
            self._gradients = gradients
            self._rebuild_output_locked()
            self._arc_directions = arc_directions
            self._path = path
            self._duration = duration
            self._manual_position = 0.0
            self._manual_anchor_position = 0.0
            self._manual_anchor_clock = self.clock()
            self._manual_playing = False
            self._live.clear()
            self._match_position = None
            self._match_score = None
            self._match_updated_at = 0.0
            self._global_peak_speed = max(0.05, peak)
            self._global_mean_amplitude = max(0.05, sum(amplitudes) / len(amplitudes))
        return self.metadata()

    def clear(self) -> None:
        with self._lock:
            self._actions = []
            self._times = []
            self._gradients = ()
            self._raw_positions = []
            self._out_positions = []
            self._out_gradients = ()
            self._arc_directions = ()
            self._path = ""
            self._duration = 0.0
            self._live.clear()
            self._match_position = None
            self._match_score = None
            self._manual_playing = False

    def metadata(self) -> dict:
        with self._lock:
            return {
                "loaded": bool(self._actions),
                "file": os.path.basename(self._path) if self._path else None,
                "path": self._path or None,
                "actions": len(self._actions),
                "duration_seconds": round(self._duration, 3),
                "clock_source": self._clock_mode,
                "interpolation": self._interpolation,
                "media_player": (self._media_snapshot.player if self._media_snapshot else None),
                "media_connected": bool(self._media_snapshot and self._media_snapshot.connected),
                "media_state": (self._media_snapshot.state if self._media_snapshot else None),
                "media_path": (self._media_snapshot.media_path if self._media_snapshot else None),
                "media_title": (self._media_snapshot.title if self._media_snapshot else None),
                "media_duration_seconds": (self._media_snapshot.duration_seconds if self._media_snapshot else None),
                "media_rate": (self._media_snapshot.rate if self._media_snapshot else None),
                "media_sample_age_seconds": (None if self._media_snapshot_received_at is None else round(max(0.0, self.clock() - self._media_snapshot_received_at), 3)),
                "media_clock_health": self._media_clock_health,
                "media_raw_position": (self._media_snapshot.raw_position if self._media_snapshot else None),
                "media_raw_duration": (self._media_snapshot.raw_duration if self._media_snapshot else None),
                "media_position_source": (self._media_snapshot.position_source if self._media_snapshot else None),
                "auto_load_note": self._auto_load_note,
            }

    def configure_media(self, *, host: str = "127.0.0.1", vlc_port: int = 8080,
                        vlc_password: str = "", mpc_port: int = 13579,
                        mpv_ipc_path: str | None = None,
                        library_dirs: list[str] | tuple[str, ...] = (),
                        auto_load_script: bool = True) -> None:
        with self._lock:
            self._media_host = str(host or "127.0.0.1")
            self._vlc_port = int(vlc_port)
            self._vlc_password = str(vlc_password or "")
            self._mpc_port = int(mpc_port)
            if mpv_ipc_path is not None:
                self._mpv_ipc_path = str(mpv_ipc_path).strip() or DEFAULT_MPV_IPC_PATH
            self._script_library_dirs = [str(x).strip() for x in library_dirs if str(x).strip()]
            self._auto_load_script = bool(auto_load_script)

    def media_config(self) -> dict:
        with self._lock:
            return {
                "host": self._media_host,
                "vlc_port": self._vlc_port,
                "mpc_port": self._mpc_port,
                "mpv_ipc_path": self._mpv_ipc_path,
                "library_dirs": list(self._script_library_dirs),
                "auto_load_script": self._auto_load_script,
            }

    def request_media_poll(self) -> None:
        with self._lock:
            if self._clock_mode not in (self.CLOCK_AUTO, self.CLOCK_VLC, self.CLOCK_MPC, self.CLOCK_MPV):
                return
            now = self.clock()
            if self._media_poll_inflight or now - self._last_media_poll_at < 0.45:
                return
            self._media_poll_inflight = True
            self._last_media_poll_at = now
            mode = self._clock_mode
            host = self._media_host
            vlc_port = self._vlc_port
            password = self._vlc_password
            mpc_port = self._mpc_port
            mpv_ipc_path = self._mpv_ipc_path
        threading.Thread(target=self._media_poll_worker,
                         args=(mode, host, vlc_port, password, mpc_port, mpv_ipc_path),
                         name="VectorTimelineMediaClock", daemon=True).start()

    def _media_poll_worker(self, mode: str, host: str, vlc_port: int, password: str, mpc_port: int,
                           mpv_ipc_path: str = DEFAULT_MPV_IPC_PATH) -> None:
        try:
            if mode == self.CLOCK_VLC:
                snap = poll_vlc(host, vlc_port, password)
            elif mode == self.CLOCK_MPC:
                snap = poll_mpc(host, mpc_port)
            elif mode == self.CLOCK_MPV:
                snap = poll_mpv(mpv_ipc_path)
            else:
                vlc = poll_vlc(host, vlc_port, password)
                if vlc.connected:
                    snap = vlc
                else:
                    mpc = poll_mpc(host, mpc_port)
                    snap = mpc if mpc.connected else poll_mpv(mpv_ipc_path)
            auto_candidate = None
            with self._lock:
                received_at = self.clock()
                state = str(snap.state or "").strip().lower()
                pos = snap.position_seconds
                if not snap.connected or pos is None:
                    self._media_clock_health = "disconnected" if not snap.connected else "no-position"
                    self._media_last_position = None
                    self._media_progress_changed_at = None
                elif state in {"playing", "play"}:
                    if self._media_last_position is None or abs(float(pos) - self._media_last_position) >= 0.02:
                        self._media_clock_health = "live"
                        self._media_progress_changed_at = received_at
                    elif self._media_progress_changed_at is None:
                        self._media_progress_changed_at = received_at
                        self._media_clock_health = "checking"
                    elif received_at - self._media_progress_changed_at >= 2.0:
                        self._media_clock_health = "stale"
                    else:
                        self._media_clock_health = "checking"
                    self._media_last_position = float(pos)
                else:
                    self._media_clock_health = "paused" if state in {"paused", "pause"} else "idle"
                    self._media_last_position = float(pos)
                    self._media_progress_changed_at = received_at
                self._media_snapshot = snap
                self._media_snapshot_received_at = received_at
                self._last_media_poll_at = received_at
                if snap.connected and snap.media_path:
                    self._last_media_path = snap.media_path
                    should_resolve = (self._auto_load_script and
                                      snap.media_path != self._last_auto_loaded_for_media)
                    libraries = list(self._script_library_dirs)
                else:
                    should_resolve = False
                    libraries = []
            if should_resolve:
                auto_candidate = find_matching_funscript(snap.media_path, libraries)
                if auto_candidate:
                    try:
                        self.load(auto_candidate)
                        with self._lock:
                            self._last_auto_loaded_for_media = snap.media_path
                            self._auto_load_note = f"auto-loaded {os.path.basename(auto_candidate)}"
                    except Exception as exc:
                        with self._lock:
                            self._auto_load_note = f"auto-load failed: {exc}"
                else:
                    with self._lock:
                        self._last_auto_loaded_for_media = snap.media_path
                        self._auto_load_note = "no matching funscript found"
        finally:
            with self._lock:
                self._media_poll_inflight = False

    def set_clock_mode(self, mode: str) -> None:
        if mode not in (self.CLOCK_AUTO, self.CLOCK_VLC, self.CLOCK_MPC, self.CLOCK_MPV, self.CLOCK_MFP, self.CLOCK_MANUAL):
            raise ValueError("unknown timeline clock source")
        with self._lock:
            current = self.position_seconds()
            self._clock_mode = mode
            if mode == self.CLOCK_MANUAL:
                self._manual_position = current or 0.0
                self._manual_anchor_position = self._manual_position
                self._manual_anchor_clock = self.clock()
                self._manual_playing = False

    def manual_seek(self, seconds: float) -> float:
        with self._lock:
            value = min(self._duration, max(0.0, float(seconds))) if self._actions else 0.0
            self._manual_position = value
            self._manual_anchor_position = value
            self._manual_anchor_clock = self.clock()
            return value

    def manual_play(self) -> None:
        with self._lock:
            if not self._actions:
                return
            current = self._manual_current_locked()
            self._manual_anchor_position = current
            self._manual_anchor_clock = self.clock()
            self._manual_playing = True

    def manual_pause(self) -> None:
        with self._lock:
            self._manual_position = self._manual_current_locked()
            self._manual_anchor_position = self._manual_position
            self._manual_anchor_clock = self.clock()
            self._manual_playing = False

    def _manual_current_locked(self) -> float:
        if not self._manual_playing:
            return self._manual_position
        pos = self._manual_anchor_position + max(0.0, self.clock() - self._manual_anchor_clock)
        if pos >= self._duration:
            self._manual_position = self._duration
            self._manual_playing = False
            return self._duration
        return pos

    def observe_live(self, value: float, received_at: float | None = None) -> None:
        now = self.clock() if received_at is None else float(received_at)
        with self._lock:
            if not self._actions:
                return
            # Keep a tiny MFP/L0 history even in direct-clock mode. It is normally
            # dormant, but gives Auto mode a safe fallback if a player claims to be
            # playing while its web clock is frozen.
            if now - self._last_live_kept < 0.09:
                return
            self._last_live_kept = now
            self._live.append((now, min(1.0, max(0.0, float(value)))))
            while self._live and self._live[0][0] < now - 4.0:
                self._live.popleft()
            should_match = (self._clock_mode == self.CLOCK_MFP or
                            (self._clock_mode == self.CLOCK_AUTO and self._media_clock_health == "stale"))
            if should_match and now - self._match_updated_at >= 0.45 and len(self._live) >= 8:
                self._match_updated_at = now
                self._match_locked(now)

    @staticmethod
    def _monotone_gradients(actions: list[FunscriptAction]) -> tuple[float, ...]:
        """Use the Signal Lab tangents in normalized L0 units per second."""
        widths = [right.at - left.at for left, right in zip(actions, actions[1:])]
        slopes = [(right.pos - left.pos) / width
                  for left, right, width in zip(actions, actions[1:], widths)]
        result = [0.0]
        for index, (before, after) in enumerate(zip(slopes, slopes[1:])):
            if before * after <= 0.0:
                result.append(0.0)
                continue
            left, right = widths[index:index + 2]
            first, second = 2 * right + left, right + 2 * left
            result.append((first + second) / (first / before + second / after))
        return (*result, 0.0)

    def set_interpolation(self, interpolation: str) -> None:
        if interpolation not in self.INTERPOLATIONS:
            raise ValueError(f"Unknown interpolation: {interpolation}")
        with self._lock:
            self._interpolation = interpolation

    def set_script_smoothing(self, strength: float) -> None:
        """0 = as written; up to 1 = strongest jitter/staircase smoothing on output (alpha100)."""
        strength = min(1.0, max(0.0, float(strength)))
        with self._lock:
            if abs(strength - self._script_smoothing) < 1e-9 and \
                    len(self._out_positions) == len(self._actions):
                return
            self._script_smoothing = strength
            self._rebuild_output_locked()

    def set_script_bias(self, mode: str, strength: float = 1.0) -> None:
        """Amplitude-preserving Top/Bottom Bias on loaded funscripts (keeps full strokes untouched)."""
        mode = normalize_bias_mode(mode)
        strength = min(1.0, max(0.0, float(strength)))
        with self._lock:
            if (mode == self._script_bias_mode
                    and abs(strength - self._script_bias_strength) < 1e-9
                    and len(self._out_positions) == len(self._actions)):
                return
            self._script_bias_mode = mode
            self._script_bias_strength = strength
            self._rebuild_output_locked()

    @property
    def script_smoothing(self) -> float:
        with self._lock:
            return self._script_smoothing

    def _rebuild_output_locked(self) -> None:
        raw = [a.pos for a in self._actions]
        self._raw_positions = raw
        bias_on = self._script_bias_mode != BIAS_OFF and self._script_bias_strength > 0.0 and len(raw) >= 3
        smooth_on = self._script_smoothing > 0.0 and len(raw) >= 5
        if not smooth_on and not bias_on:
            self._out_positions, self._out_gradients = raw, self._gradients
            return
        processed = smooth_script_positions(self._times, raw, self._script_smoothing) if smooth_on else list(raw)
        if bias_on:
            processed = bias_script_positions(self._times, processed, self._script_bias_mode, self._script_bias_strength)
        self._out_positions = processed
        self._out_gradients = self._monotone_gradients(
            [FunscriptAction(t, p) for t, p in zip(self._times, processed)])

    def _interp_locked(self, seconds: float, *, gradient: bool = False, output: bool = False) -> float:
        if not self._actions:
            return 0.5
        if len(self._raw_positions) != len(self._actions):
            self._raw_positions = [a.pos for a in self._actions]
        if output and len(self._out_positions) == len(self._actions):
            positions, gradients = self._out_positions, self._out_gradients
        else:
            positions, gradients = self._raw_positions, self._gradients
        if seconds <= self._actions[0].at:
            return positions[0]
        if seconds >= self._duration:
            return positions[-1]
        idx = bisect_right(self._times, seconds)
        a_at, b_at = self._times[idx - 1], self._times[idx]
        a_pos, b_pos = positions[idx - 1], positions[idx]
        span = max(1e-9, b_at - a_at)
        p = (seconds - a_at) / span
        if not gradient:
            return a_pos + (b_pos - a_pos) * p
        start_slope = gradients[idx - 1] * span
        end_slope = gradients[idx] * span
        # Cubic Hermite in Horner form, as in Signal Lab.
        cubic = 2 * (a_pos - b_pos) + start_slope + end_slope
        quadratic = 3 * (b_pos - a_pos) - 2 * start_slope - end_slope
        return a_pos + p * (start_slope + p * (quadratic + p * cubic))

    def _match_locked(self, now: float) -> None:
        samples = list(self._live)
        if len(samples) < 8:
            return
        recent = samples[-24:]
        rel = [(t - recent[-1][0], p) for t, p in recent]

        if self._match_position is None:
            step = 0.50
            start, end = 0.0, self._duration
        else:
            step = 0.05
            start = max(0.0, self._match_position - 5.0)
            end = min(self._duration, self._match_position + 5.0)

        best_t: float | None = None
        best_err = math.inf
        candidate = start
        while candidate <= end + 1e-9:
            err = 0.0
            for dt, observed in rel:
                expected = self._interp_locked(candidate + dt)
                diff = expected - observed
                err += diff * diff
            err /= len(rel)
            if err < best_err:
                best_err, best_t = err, candidate
            candidate += step

        if best_t is None:
            return
        # Reject very poor matches.  RMSE 0.22 still permits ordinary sampling/noise,
        # but prevents confident timeline claims when the loaded script is unrelated.
        rmse = math.sqrt(best_err)
        if rmse > 0.22:
            self._match_score = max(0.0, 1.0 - rmse / 0.5)
            return
        if self._match_position is None:
            self._match_position = best_t
        else:
            # Light smoothing prevents clock chatter while still tracking seeks quickly.
            delta = best_t - self._match_position
            self._match_position += delta * (0.75 if abs(delta) < 1.0 else 1.0)
        self._match_score = max(0.0, min(1.0, 1.0 - rmse / 0.22))

    def sample_position(self, seconds: float, interpolation: str | None = None) -> float | None:
        """Return authored L0 at an arbitrary script time without changing clock state."""
        with self._lock:
            if not self._actions:
                return None
            return self._interp_locked(min(self._duration, max(0.0, float(seconds))),
                                       gradient=(interpolation or self._interpolation) == "Gradient",
                                       output=True)

    @property
    def interpolation(self) -> str:
        with self._lock:
            return self._interpolation

    def sample_playing_position(self, seconds: float, interpolation: str, lead: float) -> float | None:
        """Sample ahead of the player clock to cover Vector's output queue delay."""
        with self._lock:
            if not self._actions or seconds >= self._duration or seconds + lead < self._times[0]:
                return None
            return self._interp_locked(seconds + lead, gradient=interpolation == "Gradient", output=True)

    @staticmethod
    def _keyframe_arc_directions(actions: list[FunscriptAction]) -> tuple[int, ...]:
        # A fixed sequence makes the same passage repeatable after a seek.
        rng = random.Random(0)
        direction = 1
        last_sign = 0
        directions = []
        for start, end in zip(actions, actions[1:]):
            sign = (end.pos > start.pos) - (end.pos < start.pos)
            if sign:
                if last_sign and sign != last_sign and rng.random() < KEYFRAME_ARC_REVERSAL_PROBABILITY:
                    direction *= -1
                last_sign = sign
            directions.append(direction)
        return tuple(directions)

    def sample_keyframe_arc(self, seconds: float) -> tuple[float, float] | None:
        with self._lock:
            if not self._actions:
                return None
            if seconds <= self._times[0]:
                return self._actions[0].pos, 0.5
            if seconds >= self._duration:
                return self._actions[-1].pos, 0.5
            index = bisect_right(self._times, seconds) - 1
            start, end = self._actions[index], self._actions[index + 1]
            progress = (seconds - start.at) / (end.at - start.at)
            return restim_arc(start.pos, end.pos, progress, self._arc_directions[index])

    def action_times(self, start, end):
        """Authored vertices for timed device playback, independent of L0 matching."""
        with self._lock:
            return tuple(self._times[bisect_right(self._times, start):bisect_right(self._times, end)])

    def position_seconds(self) -> float | None:
        # Playback position is extrapolated between authoritative player polls.
        # The Vector app refresh loop keeps those polls alive in direct-clock mode.
        with self._lock:
            if not self._actions:
                return None
            if self._clock_mode == self.CLOCK_MANUAL:
                return self._manual_current_locked()
            if self._clock_mode in (self.CLOCK_AUTO, self.CLOCK_VLC, self.CLOCK_MPC, self.CLOCK_MPV):
                snap = self._media_snapshot
                if self._clock_mode == self.CLOCK_AUTO and self._media_clock_health == "stale" and self._match_position is not None:
                    return self._match_position
                if snap and snap.connected and snap.position_seconds is not None:
                    pos = float(snap.position_seconds)
                    state = str(snap.state or '').strip().lower()
                    if state in {'playing', 'play'} and self._media_snapshot_received_at is not None:
                        elapsed = max(0.0, self.clock() - self._media_snapshot_received_at)
                        pos += elapsed * max(0.0, float(snap.rate or 1.0))
                    if snap.duration_seconds is not None:
                        pos = min(float(snap.duration_seconds), pos)
                    return pos
                return None
            return self._match_position

    @staticmethod
    def _band(score: float) -> str:
        if score < 25.0:
            return "relaxing"
        if score < 50.0:
            return "moderate"
        if score < 75.0:
            return "challenging"
        return "testing"

    def _window_locked(self, start: float, horizon: float) -> dict:
        end = min(self._duration, start + max(0.05, horizon))
        if end <= start:
            return {"horizon_seconds": 0.0, "activity": "ended", "energy_band": "relaxing"}
        # Sample at 10 Hz plus all authored actions in the window.
        points: list[tuple[float, float]] = []
        t = start
        while t <= end + 1e-9:
            points.append((t, self._interp_locked(t, gradient=self._interpolation == "Gradient")))
            t += 0.10
        left = bisect_right(self._times, start)
        right = bisect_right(self._times, end)
        for action in self._actions[left:right]:
            points.append((action.at, action.pos))
        points.sort(key=lambda x: x[0])
        dedup: list[tuple[float, float]] = []
        for item in points:
            if dedup and abs(item[0] - dedup[-1][0]) < 1e-8:
                dedup[-1] = item
            else:
                dedup.append(item)
        points = dedup
        positions = [p for _, p in points]
        speeds: list[float] = []
        directions: list[int] = []
        reversal_times: list[float] = []
        dwell_time = 0.0
        travel_dist = 0.0
        prev_dir = 0
        for (ta, pa), (tb, pb) in zip(points, points[1:]):
            dt = max(1e-6, tb - ta)
            dp = pb - pa
            travel_dist += abs(dp)
            v = dp / dt
            abs_v = abs(v)
            speeds.append(abs_v)
            if abs_v < 0.15:
                dwell_time += dt
            direction = 1 if v > 1e-4 else (-1 if v < -1e-4 else 0)
            directions.append(direction)
            if direction and prev_dir and direction != prev_dir:
                reversal_times.append(tb)
            if direction:
                prev_dir = direction
        local_min = min(positions)
        local_max = max(positions)
        amplitude = local_max - local_min
        pos_sorted = sorted(positions)
        n_pos = len(pos_sorted)
        p10 = pos_sorted[n_pos // 10] if n_pos else 0.5
        p90 = pos_sorted[min(n_pos - 1, (n_pos * 9) // 10)] if n_pos else 0.5
        p_amp = max(0.0, p90 - p10)
        p_center = (p10 + p90) / 2.0
        mean_pos = sum(positions) / len(positions) if positions else 0.5
        position_zone = "top" if p_center >= 0.55 else ("base" if p_center <= 0.35 else "mid")
        travel_speed = travel_dist / max(0.1, end - start)
        intervals = [b - a for a, b in zip(reversal_times, reversal_times[1:]) if b > a]
        if len(intervals) >= 2:
            mean_iv = sum(intervals) / len(intervals)
            var_iv = sum((x - mean_iv) ** 2 for x in intervals) / len(intervals)
            period_cv = (math.sqrt(var_iv) / mean_iv) if mean_iv > 1e-6 else 0.0
        else:
            period_cv = 0.0
        regularity = "steady" if period_cv <= 0.28 else ("moderate" if period_cv <= 0.55 else "irregular")
        dwell_ratio = min(1.0, max(0.0, dwell_time / max(1e-6, end - start)))
        mean_speed = sum(speeds) / len(speeds) if speeds else 0.0
        peak_speed = max(speeds, default=0.0)
        reversal_rate = len(reversal_times) / max(0.1, end - start)
        speed_norm = min(1.0, mean_speed / max(0.05, self._global_peak_speed * 0.45))
        amplitude_norm = min(1.0, amplitude / max(0.10, self._global_mean_amplitude * 3.0))
        reversal_norm = min(1.0, reversal_rate / 2.0)
        energy = 100.0 * (0.55 * speed_norm + 0.30 * amplitude_norm + 0.15 * reversal_norm)
        if mean_speed < 0.02 and amplitude < 0.04:
            activity = "lull"
        elif mean_speed < 0.05 and amplitude < 0.10:
            activity = "hold"
        else:
            activity = "active"
        center = (local_min + local_max) / 2.0
        focus = "lower" if center < 0.34 else ("upper" if center > 0.66 else "middle")
        first_pos, last_pos = positions[0], positions[-1]
        delta = last_pos - first_pos
        direction = "rising" if delta > 0.04 else ("falling" if delta < -0.04 else "mixed/steady")
        return {
            "horizon_seconds": round(end - start, 3),
            "activity": activity,
            "direction": direction,
            "position_range": [round(local_min, 4), round(local_max, 4)],
            "amplitude": round(amplitude, 4),
            "amplitude_percent": round(p_amp * 100.0, 1),
            "center_percent": round(p_center * 100.0, 1),
            "travel_speed_per_second": round(travel_speed, 3),
            "mean_position": round(mean_pos, 4),
            "position_zone": position_zone,
            "focus_region": focus,
            "period_cv": round(period_cv, 3),
            "regularity": regularity,
            "dwell_ratio": round(dwell_ratio, 3),
            "mean_speed_per_second": round(mean_speed, 3),
            "peak_speed_per_second": round(peak_speed, 3),
            "reversals": len(reversal_times),
            "reversals_per_second": round(reversal_rate, 3),
            "energy_score": round(energy, 1),
            "energy_band": self._band(energy),
            "first_reversal_seconds": (None if not reversal_times else round(max(0.0, reversal_times[0] - start), 3)),
        }

    def seconds_until_active(self, horizon: float) -> float | None:
        """With a timeline lock: seconds until the script next moves (0 if it moves now), or None if
        it stays in a lull or hold for the whole horizon.  Without a lock: None as well."""
        with self._lock:
            if not self._actions:
                return None
            pos = self.position_seconds()
            if pos is None:
                return None
            ahead = 0.0
            while ahead <= horizon + 1e-9:
                if pos + ahead >= self._duration:
                    return None
                if self._window_locked(pos + ahead, 1.0)["activity"] == "active":
                    return round(ahead, 1)
                ahead += 0.5
            return None

    def lookahead_windows(
        self,
        horizon: float = 24.0,
        window_s: float = 8.0,
        step_s: float = 1.0,
    ) -> list[tuple[float, dict]]:
        """Sample sliding windows ahead of the current position for scene-boundary scheduling."""
        with self._lock:
            if not self._actions:
                return []
            pos = self.position_seconds()
            if pos is None:
                return []
            out: list[tuple[float, dict]] = []
            offset = 0.0
            step = max(0.5, float(step_s))
            while offset <= horizon + 1e-9:
                if pos + offset + 1.0 > self._duration:
                    break
                out.append((round(offset, 2), self._window_locked(pos + offset, window_s)))
                offset += step
            return out

    def snapshot(self) -> dict:
        with self._lock:
            meta = self.metadata()
            if not self._actions:
                return {**meta, "synced": False}
            pos = self.position_seconds()
            if pos is None:
                return {
                    **meta,
                    "synced": False,
                    "sync_confidence": None if self._match_score is None else round(self._match_score, 3),
                    "note": "timeline loaded; waiting for enough matching live L0 to establish position",
                    "clock_mode": self._clock_mode,
                    "live_l0_age_seconds": (None if not self._live
                                            else round(max(0.0, self.clock() - self._live[-1][0]), 1)),
                }
            pos = min(self._duration, max(0.0, pos))
            now = self._window_locked(pos, 1.0)
            near = self._window_locked(pos, 10.0)
            ahead = self._window_locked(pos, 30.0)
            # Compare halves of the 30 s window to give the Director a compact trend.
            first = self._window_locked(pos, min(15.0, max(0.1, self._duration - pos)))
            second_start = min(self._duration, pos + 15.0)
            second = self._window_locked(second_start, 15.0) if second_start < self._duration else first
            delta = float(second.get("energy_score", 0.0)) - float(first.get("energy_score", 0.0))
            trend = "building" if delta > 10.0 else ("easing" if delta < -10.0 else "steady/mixed")
            return {
                **meta,
                "synced": True,
                "position_seconds": round(pos, 3),
                "remaining_seconds": round(max(0.0, self._duration - pos), 3),
                "sync_confidence": (1.0 if self._clock_mode == self.CLOCK_MANUAL or
                                      (self._clock_mode in (self.CLOCK_AUTO, self.CLOCK_VLC, self.CLOCK_MPC, self.CLOCK_MPV) and self._media_clock_health != "stale")
                                      else None if self._match_score is None else round(self._match_score, 3)),
                "clock_authoritative": (self._clock_mode in (self.CLOCK_AUTO, self.CLOCK_VLC, self.CLOCK_MPC, self.CLOCK_MPV) and
                                        self._media_clock_health != "stale"),
                "now": now,
                "next_10_seconds": near,
                "next_30_seconds": {**ahead, "energy_trend": trend},
                "energy_note": "relative authored-script energy derived from position, speed, amplitude and reversals; not physical output intensity",
            }
