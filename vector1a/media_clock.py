from __future__ import annotations

from dataclasses import dataclass
import base64
import html
import json
import os
from pathlib import Path
import re
import socket
import urllib.parse
import urllib.request


@dataclass(frozen=True)
class MediaSnapshot:
    player: str
    connected: bool
    state: str = "unknown"
    position_seconds: float | None = None
    duration_seconds: float | None = None
    rate: float = 1.0
    media_path: str | None = None
    title: str | None = None
    error: str | None = None
    raw_position: str | None = None
    raw_duration: str | None = None
    position_source: str | None = None


def _http_text(url: str, *, timeout: float = 0.35, auth: tuple[str, str] | None = None) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": "Vector1A/1.6"})
    if auth is not None:
        token = base64.b64encode(f"{auth[0]}:{auth[1]}".encode("utf-8")).decode("ascii")
        req.add_header("Authorization", f"Basic {token}")
    with urllib.request.urlopen(req, timeout=timeout) as res:
        return res.read().decode("utf-8", errors="replace")


def _file_uri_to_path(uri: str | None) -> str | None:
    if not uri:
        return None
    try:
        parsed = urllib.parse.urlparse(uri)
        if parsed.scheme.lower() != "file":
            return None
        path = urllib.parse.unquote(parsed.path or "")
        if parsed.netloc:
            path = f"//{parsed.netloc}{path}"
        if os.name == "nt" and re.match(r"^/[A-Za-z]:/", path):
            path = path[1:]
        return os.path.normpath(path)
    except Exception:
        return None


def _vlc_current_uri(node: object, current_id: str | int | None) -> str | None:
    if isinstance(node, dict):
        if current_id is not None and str(node.get("id")) == str(current_id) and node.get("uri"):
            return str(node.get("uri"))
        if str(node.get("current", "")).lower() == "current" and node.get("uri"):
            return str(node.get("uri"))
        children = node.get("children")
        if isinstance(children, list):
            for child in children:
                found = _vlc_current_uri(child, current_id)
                if found:
                    return found
    elif isinstance(node, list):
        for item in node:
            found = _vlc_current_uri(item, current_id)
            if found:
                return found
    return None


def poll_vlc(host: str = "127.0.0.1", port: int = 8080, password: str = "") -> MediaSnapshot:
    base = f"http://{host}:{int(port)}"
    try:
        status = json.loads(_http_text(base + "/requests/status.json", auth=("", password)))
        state = str(status.get("state") or "unknown")
        pos = float(status["time"]) if status.get("time") is not None else None
        dur = float(status["length"]) if status.get("length") is not None else None
        rate = float(status.get("rate") or 1.0)
        title = None
        media_path = None
        info = status.get("information") if isinstance(status, dict) else None
        if isinstance(info, dict):
            category = info.get("category")
            if isinstance(category, dict):
                meta = category.get("meta")
                if isinstance(meta, dict):
                    title = str(meta.get("title") or meta.get("filename") or "") or None
                    raw_path = meta.get("path") or meta.get("filename")
                    if raw_path and os.path.isabs(str(raw_path)):
                        media_path = os.path.normpath(str(raw_path))
        try:
            playlist = json.loads(_http_text(base + "/requests/playlist.json", auth=("", password)))
            uri = _vlc_current_uri(playlist, status.get("currentplid"))
            media_path = _file_uri_to_path(uri) or media_path
        except Exception:
            pass
        if not title and media_path:
            title = os.path.basename(media_path)
        return MediaSnapshot("VLC", True, state, pos, dur, rate, media_path, title)
    except Exception as exc:
        return MediaSnapshot("VLC", False, error=str(exc))


def _parse_clock_value(text: str | None) -> float | None:
    if text is None:
        return None
    s = html.unescape(re.sub(r"<[^>]*>", "", str(text))).strip()
    if not s:
        return None
    try:
        return float(s)
    except ValueError:
        pass
    parts = s.split(":")
    if len(parts) in (2, 3):
        try:
            nums = [float(x) for x in parts]
            if len(nums) == 2:
                return nums[0] * 60.0 + nums[1]
            return nums[0] * 3600.0 + nums[1] * 60.0 + nums[2]
        except ValueError:
            return None
    return None


def _extract_mpc_value(source: str, key: str) -> str | None:
    patterns = [
        rf'<[^>]+(?:id|name)=["\']{re.escape(key)}["\'][^>]*>(.*?)</[^>]+>',
        rf'<!--\s*{re.escape(key)}\s*-->(.*?)<!--\s*/{re.escape(key)}\s*-->',
        rf'\b{re.escape(key)}\b\s*[:=]\s*["\']?([^\r\n<"\']+)',
    ]
    for pattern in patterns:
        m = re.search(pattern, source, flags=re.IGNORECASE | re.DOTALL)
        if m:
            return html.unescape(re.sub(r"<[^>]*>", "", m.group(1))).strip()
    return None


def _mpc_milliseconds(value: str | None) -> float | None:
    """Parse MPC's numeric position/duration variables, which are milliseconds."""
    if value is None:
        return None
    try:
        return float(str(value).strip()) / 1000.0
    except (TypeError, ValueError):
        return None


def _normalize_mpc_state(state_value: str | None, state_string: str | None) -> str:
    # MPC's variables page exposes a numeric state. In current MPC-HC/BE builds
    # 0=stopped/closed, 1=paused, 2=playing. Prefer it over statestring because
    # statestring is localized on non-English installations.
    try:
        code = int(str(state_value).strip()) if state_value is not None else None
    except (TypeError, ValueError):
        code = None
    if code == 2:
        return "playing"
    if code == 1:
        return "paused"
    if code == 0:
        return "stopped"
    text = str(state_string or state_value or "unknown").strip().lower()
    if text in {"play", "playing"}:
        return "playing"
    if text in {"pause", "paused"}:
        return "paused"
    if text in {"stop", "stopped", "closed"}:
        return "stopped"
    return text or "unknown"


def poll_mpc(host: str = "127.0.0.1", port: int = 13579) -> MediaSnapshot:
    base = f"http://{host}:{int(port)}"
    try:
        source = _http_text(base + "/variables.html")
        path = (_extract_mpc_value(source, "filepath") or
                _extract_mpc_value(source, "file") or
                _extract_mpc_value(source, "filename"))
        if path:
            path = urllib.parse.unquote(path.strip())
            if path.lower().startswith("file://"):
                path = _file_uri_to_path(path)
            elif not os.path.isabs(path):
                folder = _extract_mpc_value(source, "filedir")
                if folder:
                    path = os.path.join(folder, path)
            if path:
                path = os.path.normpath(path)

        raw_pos = _extract_mpc_value(source, "position")
        raw_dur = _extract_mpc_value(source, "duration")
        raw_pos_string = _extract_mpc_value(source, "positionstring")
        raw_dur_string = _extract_mpc_value(source, "durationstring")

        # Critical detail: MPC's numeric <position> and <duration> variables are
        # milliseconds, while positionstring/durationstring are whole-second clock
        # strings. Prefer numeric milliseconds for precision, with strings as fallback.
        pos = _mpc_milliseconds(raw_pos)
        position_source = "position_ms"
        if pos is None:
            pos = _parse_clock_value(raw_pos_string)
            position_source = "positionstring" if pos is not None else None
        dur = _mpc_milliseconds(raw_dur)
        if dur is None:
            dur = _parse_clock_value(raw_dur_string)

        state_value = _extract_mpc_value(source, "state")
        state_string = _extract_mpc_value(source, "statestring")
        state = _normalize_mpc_state(state_value, state_string)
        rate_text = _extract_mpc_value(source, "playbackrate")
        try:
            rate = float(rate_text) if rate_text else 1.0
        except ValueError:
            rate = 1.0
        title = os.path.basename(path) if path else (_extract_mpc_value(source, "filename") or None)
        return MediaSnapshot("MPC", True, state, pos, dur, rate, path, title,
                             raw_position=raw_pos, raw_duration=raw_dur,
                             position_source=position_source)
    except Exception as exc:
        return MediaSnapshot("MPC", False, error=str(exc))


DEFAULT_MPV_IPC_PATH = (
    r"\\.\pipe\mpvsocket" if os.name == "nt" else "/tmp/mpvsocket"
)


def normalize_mpv_ipc_path(path: str | None) -> str:
    """Resolve an mpv ``--input-ipc-server`` endpoint for this OS."""
    text = (path or "").strip() or DEFAULT_MPV_IPC_PATH
    if os.name != "nt":
        return text
    lower = text.lower()
    if lower.startswith("\\\\.\\pipe\\"):
        return text
    normalized = text.replace("/", "\\").lstrip("\\")
    return "\\\\.\\pipe\\" + normalized


def _mpv_ipc_exchange(endpoint: str, payload: dict, *, timeout: float = 0.35) -> dict | None:
    """Send one JSON IPC command and return the matching reply object."""
    message = (json.dumps(payload, separators=(",", ":")) + "\n").encode("utf-8")
    request_id = payload.get("request_id")

    def _read_reply(reader) -> dict | None:
        buf = b""
        while True:
            chunk = reader(4096)
            if not chunk:
                return None
            buf += chunk
            while b"\n" in buf:
                line, buf = buf.split(b"\n", 1)
                line = line.strip()
                if not line:
                    continue
                try:
                    obj = json.loads(line.decode("utf-8", errors="replace"))
                except json.JSONDecodeError:
                    continue
                if not isinstance(obj, dict):
                    continue
                if "event" in obj and "error" not in obj:
                    continue
                if request_id is not None and obj.get("request_id") not in (None, request_id):
                    continue
                return obj

    if os.name == "nt":
        try:
            with open(endpoint, "r+b", buffering=0) as pipe:
                pipe.write(message)
                return _read_reply(pipe.read)
        except OSError:
            return None

    sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    try:
        sock.settimeout(timeout)
        sock.connect(endpoint)
        sock.sendall(message)
        return _read_reply(sock.recv)
    except OSError:
        return None
    finally:
        try:
            sock.close()
        except OSError:
            pass


def _mpv_get_property(endpoint: str, name: str, *, request_id: int, timeout: float = 0.35):
    reply = _mpv_ipc_exchange(
        endpoint,
        {"command": ["get_property", name], "request_id": request_id},
        timeout=timeout,
    )
    if not reply or reply.get("error") not in (None, "success"):
        return None
    return reply.get("data")


def poll_mpv(ipc_path: str | None = None) -> MediaSnapshot:
    """Read position/path from mpv JSON IPC (Unix socket or Windows named pipe)."""
    endpoint = normalize_mpv_ipc_path(ipc_path)
    try:
        paused = _mpv_get_property(endpoint, "pause", request_id=1)
        pos = _mpv_get_property(endpoint, "time-pos", request_id=2)
        if pos is None:
            pos = _mpv_get_property(endpoint, "playback-time", request_id=3)
        dur = _mpv_get_property(endpoint, "duration", request_id=4)
        speed = _mpv_get_property(endpoint, "speed", request_id=5)
        path = _mpv_get_property(endpoint, "path", request_id=6)
        title = _mpv_get_property(endpoint, "media-title", request_id=7)
        if pos is None and paused is None and path is None:
            return MediaSnapshot("MPV", False, error=f"mpv IPC not available at {endpoint}")
        media_path = str(path).strip() if path else None
        if media_path and not os.path.isabs(media_path):
            working = _mpv_get_property(endpoint, "working-directory", request_id=8)
            if working:
                media_path = os.path.normpath(os.path.join(str(working), media_path))
        try:
            position = float(pos) if pos is not None else None
        except (TypeError, ValueError):
            position = None
        try:
            duration = float(dur) if dur is not None else None
        except (TypeError, ValueError):
            duration = None
        try:
            rate = float(speed) if speed is not None else 1.0
        except (TypeError, ValueError):
            rate = 1.0
        if paused is True:
            state = "paused"
        elif paused is False:
            state = "playing"
        else:
            state = "unknown"
        if not title and media_path:
            title = os.path.basename(media_path)
        elif title:
            title = str(title)
        return MediaSnapshot(
            "MPV", True, state, position, duration, rate, media_path, title,
            position_source="time-pos",
        )
    except Exception as exc:
        return MediaSnapshot("MPV", False, error=str(exc))


def local_smb_path(resource: str) -> Path | None:
    """Resolve a HereSphere SMB resource against this PC's Windows shares."""
    if os.name != "nt":
        return None
    # HereSphere may send an SMB filename with a literal #.
    uri = urllib.parse.urlsplit(resource, allow_fragments=False)
    host = (uri.hostname or "").rstrip(".").casefold()
    if not host or uri.port not in (None, 445):
        return None
    names = {socket.gethostname().rstrip(".").casefold(), "localhost", "127.0.0.1", "::1"}
    if host not in names:
        # HereSphere commonly addresses the share by the PC's LAN IP.
        try:
            names.update(item[4][0].split("%", 1)[0] for item in
                         socket.getaddrinfo(socket.gethostname(), None))
        except OSError:
            pass
    if host not in names:
        return None

    # HereSphere may encode the relative path in one URL segment, including its slashes.
    parts = urllib.parse.unquote(uri.path, errors="strict").removeprefix("/").split("/")
    if len(parts) < 2 or any(
        not part or part.endswith((".", " ")) or any(c in part for c in '<>:"/\\|?*\x00')
        for part in parts
    ):
        return None

    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,
                            r"SYSTEM\CurrentControlSet\Services\LanmanServer\Shares") as shares:
            settings, _ = winreg.QueryValueEx(shares, parts[0])
    except OSError:
        return None
    if not isinstance(settings, list):
        return None
    for setting in settings:
        if setting.startswith("Path="):
            root = Path(setting[5:])
            if root.is_absolute():
                return root.joinpath(*parts[1:])
    return None


def media_filename_stem(media_path: str | None) -> str | None:
    """Return the final path component stem, handling both ``\\`` and ``/`` separators."""
    if not media_path:
        return None
    name = str(media_path).strip().replace("\\", "/").rsplit("/", 1)[-1]
    if not name:
        return None
    stem = Path(name).stem
    return stem or None


def _find_matching_named_files(
    media_path: str | None,
    exact_names: tuple[str, ...] | list[str],
    library_dirs: list[str] | tuple[str, ...] = (),
) -> str | None:
    if not media_path or not exact_names:
        return None
    names = tuple(exact_names)
    candidates: list[Path] = []
    if os.path.isfile(media_path):
        parent = Path(media_path).resolve().parent
        for name in names:
            candidates.append(parent / name)
    for folder in library_dirs:
        if not folder:
            continue
        root = Path(os.path.expanduser(folder))
        for name in names:
            candidates.append(root / name)
    for candidate in candidates:
        if candidate.is_file():
            return str(candidate.resolve())
    for folder in library_dirs:
        if not folder:
            continue
        root = Path(os.path.expanduser(folder))
        if not root.is_dir():
            continue
        try:
            for name in names:
                for match in root.rglob(name):
                    if match.is_file():
                        return str(match.resolve())
        except OSError:
            continue
    return None


def find_matching_funscript(media_path: str | None, library_dirs: list[str] | tuple[str, ...] = ()) -> str | None:
    stem = media_filename_stem(media_path)
    if not stem:
        return None
    return _find_matching_named_files(media_path, (stem + ".funscript",), library_dirs)


def find_matching_events_file(
    media_path: str | None,
    library_dirs: list[str] | tuple[str, ...] = (),
) -> str | None:
    stem = media_filename_stem(media_path)
    if not stem:
        return None
    return _find_matching_named_files(
        media_path, (stem + ".events.yml", stem + ".events.yaml"), library_dirs
    )
