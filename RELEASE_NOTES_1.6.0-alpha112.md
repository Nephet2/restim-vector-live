# Vector 1A — v1.6.0-alpha112: Live Conductor Score Ribbon, Event Review & Tablet Live Cockpit

`v112` makes the **Unified Conductor** from `v111` visible, editable, and controllable at a glance — both inside Vector 1A on your PC and on your phone or tablet over LAN (no AI Director required).

---

## What's New in `v112`

### 1. Live Conductor Score Ribbon (in Vector 1A)
Located in **Session & Connections → Funscript & Media Player Sync** right beneath the Auto-Plan controls:
- **Live status strip:** Color-coded **Conductor Movement badge** (`Overture`, `Pre-Peak Dip`, `Peak Swell`, `Final Peak`, `Calm Breather`, `Steady`), active **Activity Auto-Switch Rule**, and **Active / Next Event countdown**.
- **Visual timeline ribbon:** Phase-colored segments (`rest`, `calm`, `steady`, `build`, `peak`), smooth funscript energy curve, color-coded event duration bars & pins, and a live playhead with timestamp.
- **Interactive inspection:** Hover over any event pin to see `time · event · duration · phase · reason`; **double-click** anywhere on the ribbon (or on a pin) to seek manual preview directly to that point.

### 2. Auto-Plan Event Review Dialog
Click **`Review events…`** on the Conductor Score Ribbon to open the live event table:
- Lists every auto-planned event (`Time | Phase | Event | Duration | Reason`).
- Select any event to **swap its recipe**, **adjust its duration (2–90 s)**, **delete it**, or **seek preview** to audition it.
- All edits hot-reload immediately into the live Vector event engine and ribbon, and you can export the edited plan with **`Save .events.yml…`** or regenerate with **`Re-plan`**.

### 3. Compact "Live Cockpit" on the Phone/Tablet Web Remote (`/remote`)
Enable the LAN Remote under **Automation & Input → Director API** and open `http://<your-pc-ip>:11436/remote` on any phone or tablet (no app required):
- **Live Cockpit mode (default):** Shows a distraction-free single-screen control view — **STOP ALL**, the new **Live Conductor Cockpit card** (Movement pill, active Rule, Active/Next Event countdown, live mini energy+event ribbon `<canvas>`, and quick **Softer −5% / Stronger +5% / Cancel event / Neutral / Resume** buttons), plus Levels, Texture & Variation, and Symphony Mix.
- **One-tap `Full controls` toggle** in the header (saved in browser storage) reveals all advanced cards (Event Library, Pulse Feel, Prostate Control, Incoming L0, 4-phase Top, Spatial Gain) whenever you want them.
- **Safety preserved:** PIN authentication, session-lock protection, and the 10% max-raise-per-request safety cap remain active on all remote controls.

---

## Upgrade Notes
- **Your existing `profile/` folder is 100% compatible** with `v111` and `v110` — copy your `profile/` folder into the new release folder to keep all presets, Activity Rules, and settings.
- **Tests:** All existing tests plus new unit tests for `conductor_ui` and `tablet_remote` Live Cockpit pass cleanly.
