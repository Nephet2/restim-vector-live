# Vector 1A 1.6.0-alpha119

**Dark Mode, Unified Conductor, Multi-Sensor Biofeedback, Split-Stroke Cascade & Quest VR HUD** — built on 1.6.0-alpha110.

## Highlights

- **Dark Mode (`vector1a/dark_mode.py`):**
  - Live-toggleable **Dark Mode** checkbox right in the persistent top bar next to *Easy Mode* and *Advanced tuning*, matching Gwendolyn Studio's dark slate palette while preserving status/accent buttons like **STOP ALL**.
  - Persists automatically in `settings.json`.
- **Unified Conductor (`event_planner.py`, `conductor_ui.py`):**
  - Whole-script Custom Event Auto-Planner (`Sparse` / `Balanced` / `Active`), coordinated Activity Auto-Switch on scene boundaries, and optional AI Director co-pilot cues over `/v1/state`.
  - Works 100% standalone for normal funscript playback without requiring an AI Director.
- **Multi-Sensor Biofeedback & Movement Conductor (`restim_sensors.py`, `movement_conductor.py`, `traffic_light_overlay.py`):**
  - ReStim IMU (hip thrust / velocity) & AS5311 telemetry curves, Civet pressure & Pawprints integration, Traffic-Light movement overlay, and `SENSORS_AND_BIOFEEDBACK_GUIDE.md`.
- **Split-Stroke Cascade (`split_stroke.py`):**
  - Dedicated split-stroke routing with adjustable split point, crossfade, invert, and idle floor—also exposed to the Director API.
- **Built-In VR / Browser HUD & Buttplug Server (`vr_hud.py`, `buttplug_server.py`):**
  - 4-tab live browser / Quest 3 Control HUD (`/hud`) and local Buttplug server bridge.
- **Starter Defaults & Polish (`starter_settings.json`):**
  - Clean calibrated first-run defaults and updated test coverage across the full 774-test suite.
