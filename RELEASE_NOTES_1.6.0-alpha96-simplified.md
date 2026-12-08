# Vector 1A — 1.6.0-alpha96-simplified

Standalone simplified-UI release built on 1.6.0-alpha96.

## Highlights

- **5-Tab Workspace with Highlighted Tab Bar:** Replaced the 13-section vertical scroll page and ~15 separate popups with 5 clear tabs (`Session & Connections`, `Live Feel`, `Signal & Spatial`, `Automation & Input`, `Diagnostics & Logs`) and a high-contrast segmented tab bar.
- **Persistent Transport & Status Strip:** Always-visible `Resume`, `Neutral`, `STOP ALL`, `Baseline / A / B` presets, `Advanced tuning` toggle, and clickable device status badges.
- **Pulse Channels Table (`C0`, `P0`, `P3`, `P1`):**
  - Inline live `Ratio` blend breakdown (e.g. `50% Ramp / 50% Speed`) plus hover tooltips and a **Pulse Ratios & Lag** help tab.
  - Settable **`Lag (ms)`** (`-500` to `+500 ms`) directly per channel.
  - Selectable **`Blend with`** secondary driver (`Default`, `Speed`, `Inv Speed`, `L0 position`, `Inv L0`, `Alpha`, `Beta`, `Volume`, `Ramp level`, `Inv Ramp`, `Carrier (C0)`, `Pulse freq (P0)`, `Pulse rise (P3)`).
- **Consolidated Auto-Apply, Validation & Non-Blocking Help:** Debounced auto-apply across tuning controls, an inline non-blocking validation banner during live edits, and a tabbed non-blocking Quick Guide window.
