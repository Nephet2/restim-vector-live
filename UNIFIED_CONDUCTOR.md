# Vector 1A — Unified Conductor Guide

The **Unified Conductor** lets you play your usual funscripts with an automatically orchestrated twist—**no AI Director or external companion required**.

Instead of a single static ReStim configuration from start to finish, Vector reads the shape and dramatic arc of your funscript and coordinates **two standalone layers** together:

1. **Activity Auto-Switch** — shifts your continuous spatial & pulse feel (`Moving focus` ↔ `Depth spread`, `Bottom Sweep` ↔ `Prostate Focus`, `Smooth` ↔ `Rough`, `Symphony Mix`, `Prostate Harmony`) right on scene boundaries.
2. **Whole-Script Custom Event Auto-Planner** — analyzes a loaded `.funscript` in under a second and places well-spaced accent Custom Events (`breath`, `heartbeat`, `caress`, `mcb_intensity_build`, `mcb_throb`, `shiver`, `tap_tap`) at calm stretches, builds, post-pause resumptions, and peaks.

---

## Quick Start (Standalone Funscript Playback)

### Step 1 — Turn On Whole-Script Event Auto-Planning
1. Open **Session & Connections → Funscript & Media Player Sync**.
2. Load a `.funscript` (or leave **Auto-load matching funscript** ticked with VLC / MPC / MPV).
3. Choose an **Auto-plan density** (`Sparse`, `Balanced`, or `Active`).
4. Click **Auto-plan events** (or tick **Auto-plan when no `.events.yml` found** so Vector plans every new video automatically).
5. Tick **Enable timeline events** so the planned events overlay live on the media clock.
6. *(Optional)* Click **Save `.events.yml`…** to export the generated schedule as a standard Edger-compatible `.events.yml` file you can inspect or tweak in Event Builder. Existing hand-authored `.events.yml` files are never overwritten.

### Step 2 — Turn On Activity Auto-Switch
1. Capture your personal **Smooth** and **Rough** Texture profiles (and any Variation / Symphony Mix profiles you like) under **Automation & Input → Semantic Profiles & Spatial Gain**.
2. Scroll to **Automation & Input → Activity Auto-Switch (Funscript Pattern Rules)** and tick **Enable automatic Semantic Profile switching**.
3. Leave the calibrated starter rules as-is to try them out, or click **Edit rules…** to customize `Amp %`, `Center %`, `Travel /s`, `Dwell %`, and `Energy` band thresholds and choose any combination of `Primary Spatial`, `Secondary Spatial`, `Top Focus`, `Prostate Mode`, `Texture`, `Variation`, `Symphony Mix`, `Prostate Harmony`, and one-shot `Entry Effect`.
4. With a loaded `.funscript` or v107's 60 s SLR lookahead (`A1`), switches are confirmed ahead in the future buffer and land cleanly on the scene boundary. Any manual profile change pauses auto-switching for 120 s.

---

## Optional AI Director / Gwendolyn Co-Pilot

Standalone users don't need anything else. If you *also* run an AI Director (such as Gwendolyn), leave **Allow with Gwendolyn (co-pilot)** ticked:
- Vector executes millisecond-accurate scene-boundary switches and auto-planned events.
- `/v1/state` exposes `orchestra`, `timeline_events` (including `next_event_in_seconds`), `timeline.script_analysis`, and plain-English `activity_rules.narration_cue` so the Director can align narration, opening foreshadowing, crescendo contrast dips, and `±15%` level moves without clashing with the funscript.
