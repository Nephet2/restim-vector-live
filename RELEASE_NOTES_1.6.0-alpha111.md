# Vector 1A 1.6.0-alpha111

**The Unified Conductor** — Whole-Script Custom Event Auto-Planner, coordinated Activity Auto-Switch, built-in Conductor Guide, and optional AI Director co-pilot cues. Built on 1.6.0-alpha110.

> **No AI Director required:** Everything in the Unified Conductor works **100% standalone** for normal funscript playback, giving your usual funscripts an automatically orchestrated twist. If you *also* run Gwendolyn or another Director client, Vector shares the same conductor score over `/v1/state` so narration and level moves harmonize instead of clashing.

## What Is the Unified Conductor?

An orchestra works because every section follows the same score. In `v111`, Vector reads the full structural arc of your loaded `.funscript` (warm-ups, builds, quiet pauses, and peaks) and coordinates two layers together:

1. **Whole-Script Custom Event Auto-Planner (`event_planner.py`)**
   - Analyzes any loaded `.funscript` in `< 0.5 s` using `p10`/`p90` envelope, travel speed, dwell %, and script-normalized energy.
   - Automatically places non-overlapping, density-spaced Custom Events (`breath`, `heartbeat`, `caress`, `mcb_calm`, `clutch_tranquil`, `mcb_intensity_build`, `mcb_tease`, `clutch_pulse_wobble`, `mcb_throb`, `shiver`, `tap_tap`) at structural landmarks across the whole video.
   - **Never overwrites hand-authored `.events.yml` files:** if a matching `.events.yml` exists on disk, Vector loads it and still builds the read-only arc map.
   - **Exportable:** click **Save `.events.yml`…** to save the auto-planned schedule as a standard Edger-compatible `.events.yml` file you can inspect or tweak in Event Builder.
2. **Coordinated Activity Auto-Switch**
   - Continuously adapts your spatial models (`Moving focus` ↔ `Depth spread`), `Secondary Spatial` (`Bottom Sweep` ↔ `Prostate Focus`), `Top Focus`, `Prostate Mode`, `Texture` (`Smooth` ↔ `Rough`), `Symphony Mix`, `Prostate Harmony`, and optional one-shot `Entry Effect` right on exact scene boundaries.
3. **In-App Quick Guide (`Conductor guide…`)**
   - Added a dedicated **Unified Conductor** tab inside Vector's **Quick Guide** (reachable from both `Funscript & Media Player Sync` and `Activity Auto-Switch`), plus `UNIFIED_CONDUCTOR.md`.

## How to Use It (Standalone Funscript Playback)

1. **Enable Whole-Script Event Auto-Planning:**
   - Go to **Session & Connections → Funscript & Media Player Sync**.
   - Load a `.funscript` (or let **Auto-load matching funscript** load it automatically from VLC, MPC, or MPV).
   - Pick **Auto-plan density** (`Sparse` / `Balanced` / `Active`) and click **Auto-plan events** (or tick **Auto-plan when no `.events.yml` found**).
   - Tick **Enable timeline events** so the planned events play live on the media clock.
2. **Enable Activity Auto-Switch:**
   - Go to **Automation & Input → Activity Auto-Switch (Funscript Pattern Rules)**.
   - Tick **Enable automatic Semantic Profile switching** (click **Reset defaults** if importing an older profile to load the latest calibrated starter rules, or **Edit rules…** to customize your own).
3. **Play your video as usual:** Vector handles both the continuous scene-boundary feel switches and the well-spaced accent events automatically.

## Optional AI Director / Gwendolyn Co-Pilot

- Added **Allow with Gwendolyn (co-pilot)** (`activity_rules_allow_with_director`, default `true`) in **Automation & Input → Activity Auto-Switch** so Vector keeps executing exact scene-boundary switches alongside a Director session.
- `/v1/state` now exposes:
  - `timeline.script_analysis` — whole-script arc summary, current/next structural segment, and countdown.
  - `timeline_events` — active timeline events plus `next_event_in_seconds` and `next_event_name`.
  - `activity_rules.narration_cue` — plain-English, setting-free, number-free feel & upcoming transition cue (works automatically for **any** user-created custom rule).
  - `orchestra` — conductor stage (`overture`, `pre_peak_dip`, `peak_swell`, `final_peak`, `calm_breather`, `steady`), crescendo contrast & Primary↔Prostate counterpoint hints, overture/callback cues, and `7–14 s` voice-before-beat `lead_in` triggers.
