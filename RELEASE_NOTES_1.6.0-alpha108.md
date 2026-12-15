# Vector 1A 1.6.0-alpha108

Funscript waveform pattern analysis and user-configurable Activity Auto-Switch rules for Semantic Profiles, built on 1.6.0-alpha107.

## Highlights

### Waveform Pattern Analysis (Timeline & 60 s SLR Lookahead)

- `FunscriptTimeline._window_locked()` now reports waveform shape metrics alongside energy and speed:
  - **`amplitude_percent`** (`0–100%`)
  - **`mean_position`** and **`position_zone`** (`top` / `mid` / `base`)
  - **`period_cv`** and **`regularity`** (`steady` / `moderate` / `irregular` based on inter-reversal interval variance)
  - **`dwell_ratio`** (fraction of window spent holding near endpoints)
- Works identically on loaded `.funscript` files and v107's 60 s `MfpLookahead` (`A1`) axis for closed players like SexLikeReal.
- Exposed in `/v1/state → timeline` for Director/Gwendolyn clients and community scripts.

### Activity Auto-Switch (Funscript Pattern Rules)

- New **Activity Auto-Switch (Funscript Pattern Rules)** card in **Automation & Input** (off by default):
  - Evaluates ordered user rules against Amplitude %, Speed (reversals/s), Position Zone, Rhythm Regularity, and Ramp Trend.
  - Matching rules switch any combination of your saved **Primary Spatial**, **Texture**, **Variation**, **Symphony Mix**, and **Prostate Harmony** profiles.
  - Includes a full **Edit rules…** dialog (add, delete, reorder, toggle, edit conditions & target profiles, reset defaults) and a live status + waveform metrics readout.
  - Ships with 3 editable starter rules: **Tip / Shallow Tease** (`Moving focus` + `Smooth` + `Velvet Drift`), **Fast Build / Climax** (`Depth spread` + `Rough` + `Kinetic Pulse`), and **Steady Full Stroke** (`Depth spread` + `Smooth` + `Balanced Classic`).
- **Guardrails:**
  - **Lookahead persistence check:** when lookahead is active, brief transitions that don't persist into `next_10_seconds` are ignored.
  - **Hysteresis & Min hold (s):** confirms candidate switches (`1.5 s` with lookahead / `4.0 s` on live fallback) and holds each switch for at least `Min hold (s)` (default `12 s`).
  - **Live 10 s `L0` fallback:** works immediately on plain `L0` or right after a seek while `A1` re-verifies.
  - **Manual override & Director yield:** pauses for `45 s` after a manual profile change and yields automatically while a Director/Gwendolyn session is active.

## API & Settings

- `/v1/state` now includes `activity_rules` (active rule, status, `min_hold_seconds`, live waveform `features`, and configured `rules`).
- New settings: `activity_rules_enabled` (default `false`), `activity_rules_min_hold` (default `12.0`), and `activity_rules`.
