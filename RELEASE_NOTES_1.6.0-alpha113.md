# Vector 1A — v1.6.0-alpha113: Auto-Plan Fixes, Video-Change Reset & Co-Pilot State Grounding

`v113` fixes the `Auto-plan events` error from `v112`, ensures the event plan and Conductor Score Ribbon reset cleanly and visibly whenever the video or funscript changes, and improves Activity Auto-Switch reporting for Gwendolyn co-pilot sessions.

---

## What's Fixed & Improved

### 1. Fixed `'VectorApp' object has no attribute '_refresh_output_config'`
- Replaced all seven stale `_refresh_output_config()` calls in `vector1a/app.py` and `vector1a/ui_tabs.py` with `_publish_output_config()`.
- Fixes clicking **Auto-plan events**, automatic planning on video change, **Load events…**, **Clear**, editing events in **Review events…**, toggling **Enable timeline events**, and toggling **Auto reserve event volume headroom**.

### 2. Clean, Visible Event-Plan Reset on Video / Funscript Changes
- Switching to a new video or loading a new funscript now immediately clears the previous video's loaded events and cached arc plan before loading a matching `.events.yml` or auto-planning for the new script.
- Fixed a timing race where the media player reported a new video path before its matching `.funscript` finished auto-loading: auto-event syncing now tracks both `(media_path, script_path)` so it re-plans cleanly once the new funscript finishes loading.
- **Conductor Score Ribbon:** The caption beneath the ribbon now updates immediately whenever the plan or script changes (no longer stuck on the previous video's summary until hovered) and prefixes the active funscript filename.
- The **Events overlay (.yml)** label now includes the active funscript filename (e.g., `Auto-planned (Balanced, 72 events) — CH-Tranquilizer.funscript`) so it is clear which video the current plan belongs to.

### 3. Director / Gwendolyn Co-Pilot State Grounding
- `/v1/state` now includes `activity_rules.enabled` so Gwendolyn Direct (`v0.51.3-alpha1+`) can perform axis-aware co-pilot handoff without conflicting with Vector's active Activity Auto-Switch rules.

---

## Upgrade Notes
- **Your existing `profile/` folder is 100% compatible** with `v112` / `v111` — copy your `profile/` folder into the new release folder to keep all presets, Activity Rules, and settings.
- **Pair with Gwendolyn Direct `v0.51.3-alpha1`** for the expanded narrative-matched conductor palette and axis-aware Activity Auto-Switch co-pilot.
