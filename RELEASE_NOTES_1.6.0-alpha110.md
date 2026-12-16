# Vector 1A 1.6.0-alpha110

Expanded Activity Auto-Switch rules with script-normalized Funscript Energy & Dwell % triggers, plus Secondary Spatial, Top Focus, Prostate Mode, and one-shot Entry Effect actions. Built on 1.6.0-alpha109.

## Highlights

### New Activity Auto-Switch Trigger Filters

- **`Energy` band (`any`, `relaxing`, `moderate`, `challenging`, `testing`, `challenging+`):**
  - Uses Vector's script-normalized `energy_band` (with an adaptive live-`L0` fallback), so `testing` or `challenging+` tracks the highest-intensity parts of *any* script regardless of overall speed.
  - Layers cleanly over `Center %` and `Travel /s` so you can separate normal PIV from peak climax automatically.
- **`Dwell %` (`min–max`):**
  - Percentage of the analysis window spent near standstill (`|v| < 0.15`), separating edge-holds and deep-throat pauses from continuous pumping.
- Live waveform metrics readout now displays `Amp % · Ctr % · Spd /s · Dwell % · Energy <band> (<score>)`.

### New Activity Auto-Switch Action Columns

- **`Secondary Spatial`** (`Bottom Full`, `Bottom Sweep`, `Prostate Focus`, `Anal Focus`, `Perineum Focus`)
- **`Top Focus`** (`Top Full`, `Tip Focus`, `Shaft Focus`, `Base Focus`, etc.)
- **`Prostate Mode`** (`Classic prostate`, `Mode 1–4`)
- **`Entry Effect`** — optional one-shot effect (`shiver`, `heartbeat`, `mcb_intensity_build`, etc.) fired once on rule entry without repeating while staying in that rule.
- Added horizontal and vertical scrollbars to the **Edit rules…** dialog so all columns fit cleanly on any screen.
- Updated starter rules include **`Peak Climax (PIV)`** (`Energy = testing` → `Depth spread` + `Prostate Focus` + `Rough` + `Kinetic Pulse`) right above **`Full Stroke (PIV)`**.
