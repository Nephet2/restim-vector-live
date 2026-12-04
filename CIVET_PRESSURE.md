# Civet pressure volume control

Signal Lab: click **Pressure sensor...** beside the output-volume controls.
Vector1A-Howl: click **Pressure** beside STOP in the top toolbar.

1. Disconnect Civet from the MP3 player or other app first. Only the app you are
   using should connect to the sensor.
2. Make the sensor Bluetooth icon yellow, then click Connect Civet promptly.
3. Set A (restore), B (reduce), reduction %, response and recovery seconds.
4. Tick Enable pressure reduction and click Apply settings. Connection alone does
   not enable control. Every application launch starts with control disabled.

Defaults: A=21 kPa, B=22 kPa, reduce by 20%. At B, volume approaches 80% of normal;
it stays reduced until pressure reaches A, then approaches normal volume. Response
and recovery use exponential smoothing, matching the player's principle. Each app
saves its own threshold settings; the enabled state and fault state are not saved.

The multiplier is applied after signal generation in Signal Lab and at final socket
send in Vector. Vector's primary and secondary V0 output, authored overrides,
events and neutral paths are covered. Other signal parameters and requested levels
are unchanged. While enabled, pressure control owns V0 even if V0 is deselected in
Vector's axis controls. Stop still sends zero; no volume change compounds itself.

If readings are stale/disconnected, output is held at zero. Signal Lab disarms;
Vector stops its engine. Reconnection does not clear the hold. Untick Enable and
Apply (this stops output), reconnect, then enable and Apply. Re-arm/resume output
explicitly when ready. Gwendolyn has no control over these settings and is instructed
not to compensate for the sensor's reduction by raising requested levels.

The existing Gwendolyn launcher paths are unchanged. Restart any already-open output
application and Gwendolyn to load the update. This update does not start output or
automatically connect the sensor.

Validation: 191 Vector/new pressure tests passed; 41 of 42 Signal Lab checks passed.
The remaining test also fails before this update: it expects 27 reference sessions,
while 30 are present. New checks cover both pressure thresholds, holding the reduction,
PCM scaling, authored V0 overrides, both Vector lanes, stale data, fault latching,
audio-worker disarm and socket reconnection. Physical output was mocked, not exercised.

## Handy stroke reduction (2026-12-02)

The Civet window (now titled **Civet pressure control**) has a second section,
**Handy stroke**, using the same A/B thresholds:

- Reduce stroke length by % (default 50), Stroke response seconds (default 0.5),
  Stroke recovery seconds (default 2), and **Enable Handy stroke reduction**.
- At B the commanded Handy range narrows about its centre; at A it eases back.
  Example: range 28–65% with 50% reduction becomes 37.25–55.75%.
- Volume and stroke reduction are enabled independently and smooth independently.
  Either one being enabled makes the sensor active; set volume off for stroke-only.
- The Handy range sliders are never rewritten. The Handy window shows
  "28–65% → Civet 37–56%" and its chart draws the narrowed commanded range.
- Timed playback (Follow, Script Library, timed Manual): each A/B crossing causes
  one buffered-stream replacement whose points already contain the whole ramp.
  It cannot react faster than one Handy cloud round trip (see Diagnostics).
- Native Manual: low/high are sent in whole-percent steps while ramping.
- Stale/disconnected readings with stroke control on: Vector stops (including the
  Handy) as before, the Handy panel refuses Start, and a pending resume is cancelled.
  Untick both Enable boxes, Apply, reconnect, re-enable.
- Unticking stroke reduction while reduced eases back using the recovery time.
- Settings files from earlier builds load with the stroke defaults.

Validation: tests/test_pressure_stroke.py (10 offline checks: centring, hold
between A and B, time constants, prediction/advance agreement, one stream
replacement per crossing, native whole-percent steps, fault stop and restart block,
disabled no-op, eased disable, settings migration). Full suite: 679 passed; the one
failure (bleak not installed in .venv-test) is environmental and unrelated. Physical
Handy and Civet output were mocked; the real-device feel still needs operator testing.
Pre-change copies of the edited files are in backups/stroke-pressure-20261202.

## Handy stroke response curve (2026-12-02)

Civet window → Handy stroke → **Response curve (CivLOW to CivHIGH)**. The older
**A/B step** mode is still there; Restim volume keeps its A/B control in both modes.

- **CivLOW kPa / CivHIGH kPa**: the averaged pressure that maps to the left and
  right ends of the curve. Below CivLOW the curve's left end applies (normally 100%
  stroke); above CivHIGH its right end (normally 0% = Handy still at range centre).
- **Pressure averaging seconds** (0–10): exponential average of the reading before
  the curve. This is the only lag on rising pressure; 0 = raw reading.
- **Rising pressure**: stroke follows the curve down immediately.
- **Falling pressure**: once the averaged pressure drops more than the **Dead band %**
  (of the CivLOW–CivHIGH span) below its recent peak, the stroke holds for **Hold
  before recovery seconds** (0–90), then recovers along the curve with **Stroke
  recovery seconds** (time constant). Any rise during hold or recovery cuts at once
  and restarts the hold.
- **Minimum stroke %**: floor; the curve is scaled between this and 100%.
- The curve editor applies edits live and saves to `civet-pressure.json`; the other
  fields take effect on **Apply settings**.
- Handy timed (HSP) stream: the hold and recovery ramp are sent ahead in the plan, so
  the buffer is replaced only when the plan would be ≥ 2% wrong, at most twice a
  second. The cloud round trip (~1 s) still applies to every cut.

Code: `pressure_control.py` (`_curve_advance`, `_plan_value`, `_curve_revise`),
`pressure_window.py` (window + editor). Tests: `tests/test_pressure_curve.py`.
Backup of the previous version: `backups/stroke-curve-20261202/`.

### Window controls for VR / controller use (2026-12-02)

- **Handy stroke range** at the top mirrors the Handy window's slider (same
  HandyControl; either window can change it). −/+ beside each end move it 1%.
- Every numeric field has −/+ buttons (hold to repeat). Steps: kPa fields 0.05,
  seconds fields 0.05–1, % fields 1–5. −/+ and Enter apply ~0.5 s after the last
  press without changing the Enable boxes or mode; those still need **Apply settings**.
- Pressure axis ticks are round kPa values; help text sits under the curve.

## Restim volume response curve (2026-12-02)

The Civet window now has two tabs, **Handy stroke** and **Restim volume**, each with
its own Enable box, mode (A/B step or Response curve), fields and curve editor. The
A/B thresholds (A, B) and the Handy stroke range mirror sit above the tabs.

Restim volume in **Response curve** mode works exactly like the stroke curve, with its
own settings: CivLOW/CivHIGH (`vol_civ_low`, `vol_civ_high`), averaging, hold before
recovery (0–90 s), recovery seconds (`vol_recovery`), dead band, and **Minimum volume %**
(default 40%: the curve is scaled between it and 100%).

- The factor scales V0 at the final T-code send and the PCM audio path, after
  Gwendolyn's level band, so Civet always has the last word.
- No cloud delay: a cut is applied on the next send; audio blocks ramp linearly from
  the previous gain to the new one to avoid clicks.
- A stale Civet reading still latches volume at zero, as in A/B mode.
- A/B volume behaviour is unchanged.

Code: `pressure_loop.py` (`CurveLoop`, shared by stroke and volume),
`pressure_control.py`, `pressure_window.py` (`CurveEditor`, tabs).
Tests: `tests/test_pressure_volume.py`. Backup: `backups/volume-curve-20261202/`.

## Tracked CivLOW baseline (2026-12-03)

Each response curve (Handy stroke, Restim volume) can let CivLOW drift with the
sensor instead of staying fixed:

- **CivLOW kPa (start set point)**: where CivLOW starts when the curve is
  enabled (and again whenever this value is changed).
- **CivLOW tracking s (0 = fixed)**: time constant of a slow exponential average
  of raw pressure that CivLOW then follows. At 120 s, CivLOW moves about 63% of
  the way to a new steady pressure in 2 minutes and about 95% in 6 minutes, so a
  squeeze of a few seconds is still seen in full, while slow drift is absorbed.
  A squeeze held for minutes is also slowly absorbed; lengthen the time if that
  masks intended behaviour. 0 keeps the old fixed CivLOW.
- **CivHIGH, kPa above CivLOW** (0.05–5): the curve's span. It moves with CivLOW.
  Stored as `civ_high = civ_low + delta` so older settings files still load.

The curve editor's pressure axis follows the live CivLOW..CivHIGH, and the
readout shows `CivLOW xx.xx (tracking)`. The loop snapshot carries `low_kpa`,
`high_kpa` and `tracking` (for a future Gwendolyn narration feed: pressure
relative to the tracked average). Tests: `tests/test_pressure_baseline.py`.

## Rising pressure follows at once (2026-12-03)

The hold and recovery ramp now apply only when pressure is **falling** and the curve asks for **more**.
Rising pressure follows the curve at once in either direction, so a curve that first rises
(for example 40% at CivLOW up to 100%, then down) raises the output without lag. Falling pressure
that asks for less still follows at once. Backup of the previous loop: `vector1a/pressure_loop.py.before-rising-lag`.

## VacuGlide speed response curve (2026-12-04)

A third tab in the Civet window, **VacuGlide speed**, has the same curve editor and fields as the
Restim volume curve (CivLOW, CivHIGH above CivLOW, tracking, averaging, hold, recovery, dead band,
minimum). It is curve only and starts off; tick **Enable VacuGlide speed control** and Apply.

- The curve **scales whatever VacuGlide runs**: script, Funscript, blend or the speed slider, all
  under the trim (Gwendolyn's trim commands apply first). 100% leaves it alone; 0% rests the motor.
- Same loop as the other curves (`pressure_loop.CurveLoop`): rising pressure follows at once, falling
  pressure holds and then recovers.
- A stale or faulty Civet rests VacuGlide (speed 0) until pressure control is switched off and applied.
- A Civet change is sent like a trim change, so the Funscript 0.75% dead band never swallows it.
  While VacuGlide hands over between sources, the speed already sent is held (it already carries the cut).
- The vacuum valves and their automation are unchanged.
- Status: the VacuGlide status line adds `Civet NN%` while the curve cuts; the Civet window shows
  `VacuGlide speed NN%`.
- The VacuGlide window's **Target speed** bars (and the targets Gwendolyn reads) include the cut, even
  while paused; `director_state` reports `civet_factor`. The script editor's readout under the chart
  ("Trim 100% peak · NN% target") is the authored script at the cursor and does not.
- Expect more lag than the Handy: VacuGlide updates every 0.5 s plus cloud delay, so it suits slow swings.

Code: `pressure_control.glide_factor`, `VacuGlideControl._civet`, the tab in `pressure_window.py`, wiring in
`app.py`. Settings keys `glide_*` in `civet-pressure.json`. Tests: `tests/test_pressure_vacuglide.py`.
Backup of the changed files: `.band-work/backup-vacuglide-curve-20261204`.

## VacuGlide Funscript "full speed at" (2026-12-04)

In Funscript (and Blend) mode VacuGlide speed follows how fast the script moves, averaged over
**Funscript averaging**. Before this setting, 100% meant a full 0-100 stroke in 1/6 s, so an ordinary
quick script topped out around 60% even with trim at 100%.

The VacuGlide window now has **Funscript full speed at a full stroke in ... s** (0.1 to 1.0 s, default
0.17 s = the old behaviour). Slower values let ordinary scripts reach 100%: at 0.30 s, a full stroke
every 0.3 s (or a half stroke every 0.15 s) runs at 100%. The trim, Gwendolyn's limits and the Civet
curve still apply on top.

Both Funscript averaging and full speed are saved in `vacuglide-follow.json` beside Vector's settings and
loaded at start (averaging was not saved before). `director_state` reports `mfp_full_speed_seconds`.
Not changed: the Output desk's mapped intensity, which keeps the 1/6 s scale.
Code: `vacuglide_mfp.TimedL0.set_full_speed`, `VacuGlideControl.load/save_follow_settings`, the slider in
`vacuglide_editor.py`, loading in `app.py`. Tests: `tests/test_vacuglide_full_speed.py`.
Backup: `.band-work/backup-vacuglide-full-speed-20261204`.
