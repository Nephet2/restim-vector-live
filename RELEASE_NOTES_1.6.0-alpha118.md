# Vector 1A v1.6.0-alpha118 — Dual-Box Split-Stroke Cascade, Steady Volume & Windows Executable

This release adds **Dual-Box Split-Stroke Cascade** (inspired by `edger477`'s dual-box funscript split concept) so two electrically isolated ReStim boxes can deliver one continuous macro-stroke (`Restim 1 A→B→C → Restim 2 A→B→C→B→A → Restim 1 C→B→A`) with **zero hardware clock synchronization** and **steady volume**, plus shifts the Traffic-Light Movement Mode baseline to **80%** and includes a ready-to-run **Windows Executable**.

---

## Quick Start (Windows — No Python Required!)
1. Download **`Vector1A-1.6.0-alpha118-windows-exe.zip`** from the Assets below.
2. Right-click the ZIP → **Extract All…** to a folder (e.g., `C:\Vector1A`).
3. Double-click **`Vector1A-1.6.0-alpha118.exe`** to launch!
   *(Advanced/developer users can also download the `-source-windows.zip` archive.)*

---

## Plain-English Guide: What's New & How to Use It

### 1. Dual-Box Split-Stroke Cascade (Signal & Spatial → Prostate Controls)
- **What it does:** Splits a single funscript `L0` stroke (`0–100%`) across two electrically isolated ReStim boxes without needing hardware clock sync:
  - **Upper half (`50–100%`, top of funscript):** Drives **Primary (Restim 1)** smoothly `A → B → C` down to the midpoint (and `C → B → A` on the return).
  - **Lower half (`0–50%`, bottom of funscript):** Drives **Prostate (Restim 2)** smoothly `A → B → C → B → A` across its active Prostate Mode arc (including Mode 2's full 240° `A–B–C` rim curve).
  - **Steady Volume by Default (`Idle floor = 1.00`):** Both boxes maintain their normal comfortable volume with **zero painful `0% → max%` snapping** on every stroke. If you want a gentle emphasis dip on the waiting box, dial **`Idle floor`** down slightly (e.g., `0.85` for a soft 15% cosine ducking across the `Crossfade` band).
- **Controls (under Signal & Spatial → Prostate Controls):**
  - **`Split-Stroke Cascade (50–100% Primary ↔ 0–50% Prostate)`** — Enable / disable live.
  - **`Split`** (`0.20–0.80`, default `0.50`) — Adjust where the handoff occurs.
  - **`Crossfade`** (`0.00–0.40`, default `0.16`) — Width of the smooth cosine overlap band when `Idle floor < 1.00`.
  - **`Idle floor`** (`0.00–1.00`, default `1.00`) — Resting volume factor for the waiting box (`1.00` = steady volume, zero snap).
  - **`Swap halves (Primary 0–50%)`** — Flip which box owns the upper vs. lower half.
- **Electrical note:** As `edger477` noted, the two ReStim boxes should be electrically isolated (battery/isolated supplies) with non-overlapping current paths.

### 2. Traffic-Light Movement Modes Shifted to 80% Baseline
- Gives a full **20-point lift** on Green Light so the surge stands out clearly even with Civet and other multipliers active:
  - **🔴 Red Light (Hold Still):** `80% → 60%` (heartbeat-forgiving flat shelf `0–12%` at 80%, sharp drop to 60% on voluntary movement)
  - **🟡 Amber (Flat):** `80% → 80%`
  - **🟢 Green Light (Thrust Sync):** `80% → 100%` (rhythm sync scales `0.80 + 0.20 × sync_score`)

### 3. Sensors & Biofeedback Guide
Included in the ZIP and repo: **[SENSORS_AND_BIOFEEDBACK_GUIDE.md](https://github.com/Nephet2/restim-vector-live/blob/release/1.6.0-alpha118/SENSORS_AND_BIOFEEDBACK_GUIDE.md)** (covers ReStim IMU, ReStim AS5311, Pawprints Movement & Inclination Zones, Civet, and Traffic-Light Rhythm Bar).

---

## 🤖 Notes for Your Personal LLM Assistant (Copy & Paste for Setup / Troubleshooting)

```text
Vector 1A v1.6.0-alpha118 (Windows EXE: Vector1A-1.6.0-alpha118-windows-exe.zip):
- Dual-Box Split-Stroke Cascade:
  - Location in UI: Signal & Spatial tab -> Prostate Controls -> "Split-Stroke Cascade (50-100% Primary <-> 0-50% Prostate)".
  - Default orientation: Upper half (50-100% L0) drives Primary A->B->C / C->B->A; Lower half (0-50% L0) drives Prostate A->B->C->B->A along the active Prostate Mode's circular rim (Mode 2/3 full 240° arc).
  - Default Idle floor = 1.00 (steady volume on both boxes, zero 0%->max% snapping); lower Idle floor (e.g. 0.85) adds gentle cosine ducking across the Crossfade band.
  - Persisted settings in settings.json:
    `split_stroke_enabled`, `split_stroke_point` (0.50), `split_stroke_crossfade` (0.16),
    `split_stroke_idle_floor` (1.00), `split_stroke_invert` (false).
  - Exposed live in GET http://127.0.0.1:8765/v1/state under `split_stroke`.
- Traffic-Light Movement Mode baseline is 80% (Red 80->60%, Amber 80%, Green 80->100%).
- Full sensor & biofeedback guide: SENSORS_AND_BIOFEEDBACK_GUIDE.md
```
