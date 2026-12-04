# DG-Lab Pawprints

Read only: the Pawprints drives no output in Vector. Step 1: reader and capture. Step 2: movement level and
Gwendolyn's narration (below).

- `vector1a/pawprints.py`: Bluetooth reader modelled on `civet.py` (same GATT service). Finds `47L120300`
  (V1.1) or `47L120100` (V1.0), sends one 0x50 start with trigger mode D0 (`50 04 D0 01` + 13 zeros, blue
  light; the Civet starts the same way; a separate bare D0 write gave no data on hardware), decodes the
  10 Hz D0 packet: button, acceleration, X/Y/Z, external voltage.
  Snapshot adds fresh/stale (1 s), dropped packets (sequence gaps), button presses, battery (0x51 reply)
  and a one-minute history for later motion and stillness detection. On disconnect it re-sends 0x50
  without a trigger mode.
- `START_PAWPRINTS_PROBE.bat` / `tools/pawprints_probe.py`: a guided ~90 s capture (still, tilts, turn,
  gentle and hard shake, button presses) that writes `pawprints-capture-<time>.csv` here and prints the
  range of each field for each phase. Close the DG-LAB app's connection first. If nothing is found it lists
  the DG-Lab names it saw; if no data arrives it prints packet counts and battery.

## First hardware capture (2026-12-04)

`pawprints-capture-20261204-095221.csv`: 903 readings, 10.0 per second, no dropped packets.

| Phase | accel mean (max) | what X/Y/Z did |
|---|---|---|
| still, flat | 0.4 (54 at connect) | z 62, x/y about 0 |
| still, in hand | 2.2 (27) | wobble of +/-20 |
| slow tilts / turning | 4-8 (33) | swing between -67 and +65 |
| gentle shake | 42 (99) | +/-50 |
| hard shake | 95 (127) | saturate at -128/127 |

- X/Y/Z are **gravity components, about 62 per g** (length about 62 in any still orientation), not angles in
  degrees; tilt comes from their direction. Range about +/-2 g.
- `accel` is a **motion magnitude**, 0 at rest, up to 127. It separates still (under 3), shifting (4-20),
  moving (about 40) and vigorous (about 95) clearly, which is what the hold-still game and narration need.
- The button reads pressed while held to pair, so presses right at connect are expected.
- Still unconfirmed: voltage scale (reads about 0.63 V with nothing attached), battery scale, the stop command.

## Step 2: movement level and Gwendolyn narration (2026-12-04)

Vector: **Pawprints** button beside Pressure in the top toolbar opens *Pawprints movement* (Connect, Disconnect,
status, battery, live level, score bar, button). Nothing connects automatically.

- `vector1a/pawprints_motion.py`: score = 2 s mean of the motion byte + mean change of the X/Y/Z gravity vector,
  so a slow tilt or turn counts as well as a shake. Levels: still < 6, shifting < 25, moving < 65, vigorous.
  A new level must hold 1 s. A gap of over 1 s in the readings (reconnect) starts again.
- `/v1/state` gains `pawprints`: `fresh`, `motion` (`state`, `score`, `state_seconds`, `still_seconds`; null when
  stale) and `sensor` (status, battery, button, presses, readings, dropped).
- Tests: `tests/test_pawprints_motion.py` (14, replaying the hardware capture in `tests/fixtures/`).
  Full suite 781 passed; the one failure is the known missing-bleak test in `.venv-test`.
- Backup of the changed files (app.py, navigation.py, pawprints.py): `.band-work/backup-pawprints-narration-20261204`.

Gwendolyn (`Gwendolyn-Turn-AB/harness/vector_motion.py`, staged, not deployed): events
**restless** (moving after at least 10 s calm), **vigorous** (moving hard; or escalation 20 s after her line),
**settled** (still 4 s after an episode she spoke about) and **stillness** (90 s still, once per stretch). One
short line each, in her own words and mood (shared with the Civet narration), never within 25 s of her last
movement line or 10 s of a Civet line, never over him. A `PAWPRINTS NOW` line (words only) joins her live
state. Config `vector_motion_narration` (default on). Tests: `test_vector_motion.py` (20); with the other
Vector harness suites 176 pass under the LFM3 venv.

Source: official Pawprint V1.1 protocol, github.com/dungeonlab-open/dglab-bluetooth-protocol (paw-prints).

Tests: `tests/test_pawprints.py` (20 offline checks: command bytes, decoding, signed axes, voltage
mapping, stale timing, sequence wrap, press edges, history bound, name filter, scan diagnostics,
missing bleak, probe helpers).

## Step 4: movement response curves (2026-12-04)

Pawprints window → **Movement curves...** opens *Pawprints movement curves*: tabs for Restim volume, Handy
stroke and VacuGlide speed, each with an Enable box, a drawn curve and −/+ fields in movement-score units
(defaults: start cutting at 6, lowest at 65, hold 5 s, recovery 2 s, minimum volume 40 %, stroke 0 %, speed 0 %).
All off until enabled there. Settings: `vector1a/pawprints-curves.json`.

- `vector1a/motion_control.py`: `MotionControl` is the Civet's `PressureControl` (same curve loop: rising
  movement cuts at once, falling movement holds, then recovers) fed by `PawprintsDrive` (movement score in
  place of kPa). Curve mode only.
- Stale or disconnected Pawprints with a curve on: same as the Civet (user's decision) — volume held at zero,
  the Handy stopped, VacuGlide rested, until the curves are switched off and applied, then re-enabled.
- `CombinedControl(Civet, Pawprints)` is what Restim, the Handy and VacuGlide now see: the factors multiply
  (user's decision), and a fault from either stops output. The Civet window itself is unchanged.
- `/v1/state` gains `motion_control` (the Pawprints curves' snapshot, like `pressure_control`).
- `CurveEditor` (pressure_window.py) has label attributes; Civet wording unchanged.
- Tests: `tests/test_pawprints_curves.py` (15). Full suite 796 passed; the one failure is the known
  missing-bleak test in `.venv-test`.
- Backup of the changed files (app.py, handy_control.py, navigation.py, pawprints_motion.py,
  pressure_window.py): `.band-work/backup-pawprints-curves-20261204`.

## Movement levels are user settable (2026-12-04)

After the first session with the Pawprints worn in place, the user set the levels for that location:
**still < 2, shifting 2–6, moving 6–10, vigorous above 10** (now the defaults). The hand-held capture used
6 / 25 / 65 (`CAPTURE_THRESHOLDS`, still used by the capture replay tests).

- Pawprints window → *Movement levels*: Still below / Shifting below / Moving below, −/+ in steps of 0.5,
  **Apply levels**. Saved in `vector1a/pawprints-motion.json`; must rise, 0 to 200. A bad file falls back
  to the defaults. Changes apply at once (a new level still needs 1 s to take).
- Gwendolyn's movement narration and the hold-still game use Vector's level names, so they follow the new
  levels with no change on her side. `/v1/state` `pawprints` gains `thresholds`.
- Movement curve defaults now cut from 2 to 10. A `pawprints-curves.json` saved earlier keeps its own values
  (the one saved at 11:05 on 2026-12-04 had 6 to 65; reset to 2 to 10 at the user's request, other settings kept).
- Tests: `tests/test_pawprints_motion.py` (+6 threshold tests).
- Backup: `.band-work/backup-pawprints-thresholds-20261204`.
