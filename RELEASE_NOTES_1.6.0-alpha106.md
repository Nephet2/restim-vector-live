# Vector 1A 1.6.0-alpha106

The whole event library on the tablet, nine more calibrated events for the Director, scripted `.events.yml` overlays on the media timeline, and effects that wait for the script to move instead of being lost in a rest. Built on 1.6.0-alpha105.

## Acknowledgement

Vector's event engine, its event library and the `.events.yml` format all come from **edger477's [funscript-tools](https://github.com/edger477/funscript-tools/releases)**. Vector plays them live on its delayed media timeline. Thank you, edger477.

## Highlights

### Tablet: "More library events…"

- A collapsible drawer under **Events & Effects** holds the other library recipes, grouped **MCB / Clutch / CH / 4-Phase-Extract / Classic**.
  - They play at the recipes' own strengths and are **manual only**. Gwendolyn and the Director never pick them.
  - They play through `/v1/effect`. `/v1/event/trigger` still only takes the curated catalogue.
  - `test_slaps` and the empty `CH_normal` are left out.
- A **Cancel active** button stops whatever events and effects are playing (`POST /v1/effect/cancel`).
- The **Active:** line shows button names, not internal ids: "Scramble", not "corrupt_4p".

### Nine more curated events (now 24)

Nine calibrated library events have joined the curated catalogue, with strengths set in `director_event_allowlist.yml`:

**Edge, Spike, Tantalize, Cum tease, Cum, Countdown** (46.9 s), **Scramble** (`corrupt_4p`, four-phase only), **Denial, Ruin**.

### Timeline events overlay (`.events.yml`)

- Vector can play a funscript-tools `.events.yml` file in step with the video, on top of whatever is running.
- **Credit:** the `.events.yml` format is **edger477's**, from funscript-tools.
- **Where to find it:** the **Session** tab's **Funscript & Media Player Sync** card has a new **Events overlay (.yml)** row with **Load events…**, **Clear**, **Enable timeline events** and **Auto-load matching .events.yml**.
  - With auto-load on, Vector picks up the events file that matches the video from your script libraries, just as it does for the funscript.
  - A status line shows which events are active.
- **Tablet:** the Events & Effects card shows the loaded file and has an Off/On switch.
- **Director API:** `POST /v1/timeline-events` with `{"enabled": true|false}`.
- The overlay plays even when Director events are off.

### Effects wait out rest periods

- While the script rests, Vector's dynamic volume drops to its rest floor, so an effect started then is barely felt.
- `/v1/effect` and `/v1/event/trigger` now hold an effect for up to 10 s and start it when the script moves.
- With a timeline lock and no movement in the next 10 s, Vector declines with a 409 and `"resting": true`.
- `"when_resting": "play"` overrides this and plays the effect at once.
- The tablet shows "Waiting for the script to move" while an effect is held.

### Clearer "waiting for timeline lock"

When **Clock source** is MFP pattern sync but no strokes arrive from MultiFunPlayer, the timeline status now says so. It suggests choosing **MPC/VLC/MPV direct** or **Auto** instead.

## Notes

- New settings are saved per folder, as usual: `timeline_events_enabled` and `timeline_auto_load_events`. Both are on by default. Copy your `profile` folder across when upgrading.
- **Test fixes:**
  - The tablet page test now checks for `<h2>Events &amp; Effects</h2>`.
  - The timeline settings that were missing from the `v85_settings.json` fixture have been added.
- The full test suite passes.
