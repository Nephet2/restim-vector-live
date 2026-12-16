# Vector 1A 1.6.0-alpha109

Calibrated p10/p90 waveform detection with exact lookahead scene-boundary scheduling, plus independent 3-phase primary L0 invert. Built on 1.6.0-alpha108.

## Highlights

### Calibrated Activity Auto-Switch & Lookahead Scene-Boundary Scheduling

- **Outlier-resistant `p10`/`p90` envelope & stroke-travel speed** (inspired by Thorndahl's `live_switcher` calibration):
  - `amplitude_percent` and `center_percent` now use the 10th–90th percentile band (`p10`/`p90`), so a single deep stroke or stray outlier inside an 8 s window does not skew detection.
  - Added `travel_speed_per_second` (`sum(|ΔL0|) / s`) alongside `reversals_per_second`.
- **Numeric `Center %` & `Travel /s` rule conditions + calibrated starter rules:**
  - `Edit rules…` now exposes `Amp %`, `Center %`, and `Travel /s` min–max ranges so gaps between ranges act as a clean Schmitt-trigger deadband.
  - Starter rules use the calibrated `48–55%` center deadband:
    - **Slow / Tease (HJ/BJ):** `Travel ≤ 0.8 /s` → `Moving focus` + `Smooth` + `Velvet Drift`
    - **Upper Focus (HJ/BJ):** `Center ≥ 55%` → `Moving focus` + `Smooth` + `Velvet Drift`
    - **Full Stroke (PIV):** `Center ≤ 48%` & `Travel ≥ 0.8 /s` → `Depth spread` + `Rough` + `Kinetic Pulse`
- **Exact scene-boundary scheduling:**
  - When a loaded funscript or verified v107 `MfpLookahead` (`A1`) axis is active, Vector scans future windows (`0–24 s` ahead), confirms a new scene holds for `10 s`, displays `Scheduled → <Rule> in X.Xs`, and fires the switch right as the scene transition arrives.
  - Manual profile changes hold automatic switching for `120 s`.

### Independent 3-Phase Primary L0 Invert

- New **Reverse L0 direction (3-phase primary)** checkbox in **Live Feel** right beside **Reverse L0 direction (4-phase primary)**.
- Mirrors `L0` (`1 - x`) cleanly for 3-phase `ABCBA` (`alpha`/`beta`) across all 4 motion modes while keeping `output_l0` and 4-phase (`E1–E4`) completely independent. Saved in `settings.json` (`three_phase_invert`, default `false`).
