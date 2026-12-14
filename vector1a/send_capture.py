"""Opt-in async capture of the primary ReStim send path, stamped with media time.

A wall-clock frame log cannot be aligned to an ``.events.yml`` timeline.
Media position exists only inside Vector at send time, so this log is written
asynchronously from a background writer thread (bounded queue, never blocking
the real-time send path).
"""

from __future__ import annotations

import os
import queue
import sys
import threading
import time
from datetime import datetime
from pathlib import Path

SAMPLE_AXES = ("V0", "C0", "P0", "P3", "P1", "S1", "Vp")
_STOP = object()


def default_log_dir() -> Path:
    local_app_data = os.environ.get("LOCALAPPDATA")
    if local_app_data:
        return Path(local_app_data) / "Vector1A" / "send-capture"
    if sys.platform.startswith("win"):
        return Path.home() / "AppData" / "Local" / "Vector1A" / "send-capture"
    return Path.home() / ".local" / "share" / "Vector1A" / "send-capture"


def session_log_path(log_dir: Path | None = None) -> Path:
    stamp = time.strftime("%Y%m%d-%H%M%S")
    return (log_dir or default_log_dir()) / f"session-{stamp}.log"


def format_axis(value: float | None) -> str:
    if value is None:
        return "-"
    try:
        return f"{float(value):.4f}"
    except (TypeError, ValueError):
        return "-"


def format_active(active) -> str:
    if not active:
        return "-"
    if isinstance(active, str):
        names = [active]
    else:
        names = [str(name).strip() for name in active if str(name).strip()]
    if not names:
        return "-"
    return ",".join(names)


def format_sample(
    media_ms: int | None,
    events_on: bool,
    active,
    axes: dict[str, float | None],
) -> str:
    """Render the media-keyed payload of one capture line (no wall stamp)."""
    media = "-" if media_ms is None else str(int(media_ms))
    fields = " ".join(f"{axis}={format_axis(axes.get(axis))}" for axis in SAMPLE_AXES)
    return (
        f"media_ms={media}  events_on={int(bool(events_on))}  "
        f"active={format_active(active)}  {fields}"
    )


def parse_sample(line: str) -> dict[str, str]:
    """Split a capture line into its ``key=value`` fields (ignores the stamp)."""
    fields: dict[str, str] = {}
    for token in line.split():
        if "=" not in token:
            continue
        key, _, value = token.partition("=")
        fields[key] = value
    return fields


class SendCaptureLog:
    """Append-only async session log with bounded queue and periodic flushes.

    Writes from the real-time send thread only enqueue a formatted string and
    never block on disk I/O. If the queue fills, new samples are dropped and
    counted rather than stalling ReStim packet delivery.
    """

    def __init__(
        self,
        path: Path,
        *,
        max_queue: int = 4096,
        flush_interval: float = 0.25,
    ) -> None:
        self.path = Path(path)
        self._flush_interval = max(0.05, float(flush_interval))
        self._queue: queue.Queue[object] = queue.Queue(maxsize=max(16, int(max_queue)))
        self._closed = False
        self._lock = threading.Lock()
        self.dropped = 0
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._file = self.path.open("a", encoding="utf-8", newline="\n")
        self._thread = threading.Thread(
            target=self._writer_loop, name="VectorSendCaptureWriter", daemon=True
        )
        self._thread.start()
        self.write_meta(f"session_start path={self.path}")

    def write_meta(self, text: str) -> None:
        self._enqueue(f"META  {text}")

    def write_sample(
        self,
        media_ms: int | None = None,
        events_on: bool = False,
        active=(),
        **axes: float | None,
    ) -> None:
        self._enqueue(format_sample(media_ms, events_on, active, axes))

    def _enqueue(self, payload: str) -> None:
        with self._lock:
            if self._closed:
                return
        stamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S.%f")[:-3]
        line = f"{stamp}  {payload}\n"
        try:
            self._queue.put_nowait(line)
        except queue.Full:
            self.dropped += 1

    def _writer_loop(self) -> None:
        last_flush = time.monotonic()
        dirty = False
        try:
            while True:
                try:
                    item = self._queue.get(timeout=self._flush_interval)
                except queue.Empty:
                    if dirty:
                        try:
                            self._file.flush()
                        except Exception:
                            pass
                        dirty = False
                        last_flush = time.monotonic()
                    continue
                if item is _STOP:
                    break
                try:
                    self._file.write(item)  # type: ignore[arg-type]
                    dirty = True
                except Exception:
                    continue
                now = time.monotonic()
                if now - last_flush >= self._flush_interval:
                    try:
                        self._file.flush()
                    except Exception:
                        pass
                    dirty = False
                    last_flush = now
        finally:
            try:
                if self.dropped:
                    stamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S.%f")[:-3]
                    self._file.write(f"{stamp}  META  dropped={self.dropped}\n")
                stamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S.%f")[:-3]
                self._file.write(f"{stamp}  META  session_end\n")
                self._file.flush()
            except Exception:
                pass
            try:
                self._file.close()
            except Exception:
                pass

    def close(self) -> None:
        with self._lock:
            if self._closed:
                return
            self._closed = True
        while True:
            try:
                self._queue.put_nowait(_STOP)
                break
            except queue.Full:
                try:
                    self._queue.get_nowait()
                    self.dropped += 1
                except queue.Empty:
                    break
        self._thread.join(timeout=2.0)
