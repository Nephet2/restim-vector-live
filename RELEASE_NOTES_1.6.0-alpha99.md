# Vector 1A 1.6.0-alpha99

Prostate Harmony Style and two new Symphony mixes, built on 1.6.0-alpha98.

## Highlights

- **Prostate Harmony Style:** the Prostate ReStim's pulse (C0, P0, P3, P1) can now follow Primary's in a set relationship instead of copying it.
  - Choose it in **Signal & Spatial → Prostate Controls** or **Automation & Input → Primary, Top & Bottom Spatial**. Changes apply live and are saved.
  - Styles: **Unison** (default: same as Primary, exactly as before), **Warm Interval**, **Deep Undertow**, **Bright Counterpoint**, **Contrary Motion** (Prostate's carrier moves opposite to Primary's) and **Tidal Swell** (lags in behind Primary).
  - Values stay inside your pulse ranges; a step that would pass a limit goes the other way, so the relationship is kept. The style is applied before Prostate's damping, so switching glides.
  - ReStim pulse axes are 0–1 within each instance's own ranges, so carrier steps are approximate intervals, and pulse-rate ratios change texture rather than rhythm.
- **New Symphony mixes (from Signal Lab):**
  - **Velvet Drift:** every channel follows the intensity arc (Ramp level) with gentle secondaries and staggered entrances.
  - **Kinetic Pulse:** carrier follows stroke position; attack, rate and width follow speed.
- **Director API:** `POST /v1/semantic/prostate-harmony` with `{"prostate_harmony": "<label or key>"}`; `/v1/capabilities` lists the styles and `/v1/state` reports the current one. `/v1/semantic/symphony-mix` accepts the two new mixes.
