# Vector 1A v96

Builds on v95.

## Prostate output now gets the Primary pulse smoothing
- Frequency (C0), Pulse frequency (P0), Pulse rise time (P3) and Pulse width (P1) sent to the Prostate ReStim now go through the same stages as Primary: **Pulse smoothing window**, primary pulse timing, the per-axis **Envelope** and **Damping (s)**. Previously the Prostate instance received the raw values and skipped all of them, so its pulse settings jumped while Primary changed smoothly.
- You will feel a difference on the Prostate output even with default settings: Pulse smoothing is on by default, so its pulse settings now change more gently.
- Stroke timing variation, Howl pulse and Director events stay Primary-only, as before. The Prostate keeps its uncut pulse values under timing variation, now smoothed.
- Alpha, beta and volume for both outputs are unchanged.

## Prostate mode
- **Prostate controls** has a new **Prostate mode** box: **Classic prostate** (the existing tear-shaped path, and the default) or **Mode 1 to Mode 4**, the same motion modes as Primary.
- Modes 1-4 calculate the Prostate alpha/beta exactly as Primary would in that mode, using the Motion settings (minimum distance from center, speed threshold, direction change probability). Mode 4 follows completed strokes and keeps its own arc direction.
- Return arc scale, Side arc depth, Stroke threshold and Timing phase apply only to Classic prostate. A note beside the box says which settings are in use.
- Prostate volume and the Gwendolyn level band act on the Prostate output in every mode.
- The choice is saved with your settings and shown in the Director state (`motion_mode.prostate`).

### Bottom Focus in Prostate modes 1-4
- Classic prostate keeps the existing Bottom Focus, which narrows Alpha to a band.
- In Modes 1-4 each focus is instead a 90-degree arc around the circle, as ReStim draws it:
  - **Perineum Focus:** 6 to 3 o'clock, towards C.
  - **Anal Focus:** 9 to 6 o'clock, around B.
  - **Prostate Focus:** 10:30 to 1:30, around A.
  - **Bottom Sweep / Bottom Full:** no arc; the mode's own full path.
- Inside the arc, Modes 1-3 sweep with stroke position at the mode's usual radius, so under a focus they move almost alike. Mode 4 sweeps once per stroke and reaches further out on longer strokes.
- Focus strength blends from the mode's own path (0) to the arc (1). Changing focus fades over the usual second.

### Reverse L0 direction
- New **Reverse L0 direction (Prostate only)** box in Prostate controls. It mirrors stroke position for the Prostate path in every mode, including Classic. Primary is unaffected. Saved with your settings.

## Installation

Extract the Windows source ZIP into a new folder and run `start-vector1a.bat` with Python 3.13 x64 installed. Keep the bundled dependencies beside the launcher. To migrate preferences, close both copies of Vector and copy your previous `profile/Vector1A/settings.json` into the corresponding folder in the new installation.

This alpha prerelease includes a SHA-256 checksum for the Windows source ZIP.
