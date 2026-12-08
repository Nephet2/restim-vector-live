# Vector 1A 1.6.0-alpha97

Simplified 5-tab interface + Symphony Mixer pulse-channel routing, built on 1.6.0-alpha96.

## Highlights

- **5-Tab Workspace with Highlighted Tab Bar:** Replaces the 13-section vertical scroll page and ~15 separate popups with 5 tabs (`Session & Connections`, `Live Feel`, `Signal & Spatial`, `Automation & Input`, `Diagnostics & Logs`) and a high-contrast segmented tab bar.
- **Pulse Channels — Symphony Mixer (`C0`, `P0`, `P3`, `P1`):**
  - Separate **Primary (base)** and **Secondary (variety)** selectors with **Inv** (`1 - x`) checkboxes on every parameter for parallel or contrary motion.
  - Strictly downstream acyclic cross-channel routing (`C0 -> P0 -> P3 -> P1`) so no channel blends with itself or forms feedback loops.
  - **`Sec Mix %` (`0–100%`)** linear mix (`0%` = pure Primary, `20%` = `80/20`, `100%` = pure Secondary) with live mix summary labels and hover tooltips.
  - Settable **`Lag (ms)`** (`-500` to `+500 ms`) shifting each channel's timing independently.
  - One-click **Symphony mix** presets (`Balanced Classic`, `Contrary Motion`, `Call & Response`, `Anchored Groove`) plus a **Symphony Mix & Lag** help tab.
- **Persistent Transport & Status Strip:** Always-visible `Resume`, `Neutral`, `STOP ALL`, `Baseline / A / B` presets, `Advanced tuning` toggle, and clickable device status badges.
- **Consolidated Auto-Apply, Validation & Non-Blocking Help:** Debounced auto-apply across tuning controls, an inline non-blocking validation banner during live edits, and a tabbed non-blocking Quick Guide window.
