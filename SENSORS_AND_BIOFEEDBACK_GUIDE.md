# Vector 1A — Sensors, Biofeedback Curves & Traffic-Light Rhythm Guide

Vector 1A supports **closed-loop physical biofeedback** across multiple body sensors in parallel (`CombinedControl` multiplies active sensor factors cleanly while respecting all Vector safety limits).

---

## Supported Sensors & How to Use Them

### 1. DG-Lab Civet (BLE Pressure Sensor) — `Pressure Sensor (Civet)…`
- **Best for:** Automated edging & denial loops (swell/balloon or clench).
- **4 Biofeedback Curve Presets** (`Escalate`, `Neutral`, `De-escalate`, `Denial`) + **Auto Civet Mode (20 s trend)** + **Denial Arc**:
  - `Escalate`: Primary & Prostate rise `90% → 100%`.
  - `Neutral`: Flat `90% → 90%`.
  - `De-escalate`: Both ease `90% → 80%`.
  - `Denial`: Starts seamlessly at **`80%`** on both channels (zero volume jump from De-escalate!) — Primary decays `80% → 40%` while Prostate rises `80% → 98%` on involuntary clenches.
- **Remembered Tab:** Reopens automatically on whichever tab you last used.

### 2. ReStim Built-in IMU & AS5311 WebSockets — `ReStim IMU Curves…`
- Vector connects automatically (zero external dependencies) to ReStim's local sensor streams:
  - **`ws://127.0.0.1:12355/sensors/imu`** — 104 Hz 6-axis accelerometer/gyroscope (e.g., FOC-Stim V4 worn on a belt to measure hip-thrust position `mm` & velocity `mm/s`).
    - *Tip:* In ReStim's IMU Hip Thrust tab, set `alpha amplitude` to `0.0` while leaving IMU enabled if you want Vector to own the rhythm/volume response cleanly without ReStim adding a separate alpha wobble.
  - **`ws://127.0.0.1:12355/sensors/as5311`** — FOC-Stim V4 AS5311 magnetic position/diameter sensor.
- **Independent Saved Config:** `ReStim IMU Curves…` saves/restores its own **`restim-imu-curves.json`** (`mm/s` scale, Traffic-Light modes, and `Enable Restim volume from ReStim IMU` — runs the full Red/Amber/Green Light game even without Pawprints!).

### 3. DG-Lab Pawprints (BLE Motion & 3-Axis Inclination) — `Pawprints Curves…`
- **Two Drive Modes:**
  1. **Movement Score (`0–200`):** Drives the 3 Traffic-Light modes (`Red Light` / `Amber` / `Green Light`) and runs cleanly in parallel with Civet Denial.
  2. **Inclination Change (`Δ°`):** Exact single-axis hinge math (`0° → 90°`, 100% immune to side-to-side roll!):
     - Click **`Zero Angle (0°)`** at rest → rotate slightly in your Up direction → click **`Set Up Direction`**.
     - **Settable Degree Zones** (default `Escalate < 20° < Neutral < 40° < De-escalate < 60° ≤ Denial`) + **`Base tracking seconds`** (`60–120 s`) to follow slow posture drift.
- **Independent Saved Config:** Saves/restores **`pawprints-curves.json`**.

### 4. Traffic-Light Funscript Auto-Plan & Vertical Rhythm Bar Overlay
- Runs **100% standalone inside Vector** (Gwendolyn is optional — she narrates Vector's transitions when running!).
- **3 Clear Modes (centered on 85% baseline — zero abrupt jumps):**
  - **🔴 Red Light (`Hold Still`):** Flat heartbeat-forgiving `85%` shelf up to `12%`, then sharp drop to `65%` on any real fidget.
  - **🟡 Amber (`Flat 85%`):** Steady resting baseline.
  - **🟢 Green Light (`Thrust Sync`):** `85% → 100%` synced to post-lookahead `output_l0` using a forgiving moderate-movement latch + `L0` cadence bonus.
- **Auto-Plan (Funscript):** Tick **`Auto-Plan (Funscript)`** and set **`Hold(s)`** (default `60 s`). Automatically picks Green Light during `0.5–2.0 Hz` full-stroke windows (Civet Escalate/Neutral), Red Light on fast peaks or Civet Denial, and Amber on calm sections.
- **Rhythm Bar Overlay:** Click **`Rhythm Bar Overlay`** for a compact, draggable, always-on-top vertical bar (`116×270`) you can park beside your video — rises & falls smoothly with `output_l0` and deepens from light green to deep emerald as your IMU/Pawprints sync climbs.

---

## Notes for an LLM Helping a User Set Up & Troubleshoot Sensors

> **For Users:** Paste this section into ChatGPT, Claude, or Gemini alongside any question or `/v1/state` snapshot for fast setup help.

- **Key Local Endpoints on Vector (`http://127.0.0.1:11436`):**
  - `GET /v1/state` — exposes live `pressure_control`, `pawprints`, `motion_control`, `restim_sensors` (`imu`, `as5311`), and `movement_conductor` (`l0_current`, `l0_hz`, `thrust_sync`, `last_transition`).
  - `POST /v1/pressure/connect` & `POST /v1/pressure/config` — Civet BLE connect & curve config.
  - `POST /v1/semantic/civet-mode` — `{"mode": "escalate|neutral|deescalate|denial", "auto_mode": true, "denial_arc": true}`.
  - `POST /v1/pawprints/connect` & `POST /v1/pawprints/arm` — Pawprints BLE connect & auto-arm last saved mode.
  - `POST /v1/semantic/pawprints-mode` — `{"mode": "punish_motion|neutral|thrust_reward", "enable": true}`.
- **Common Sensor Troubleshooting:**
  1. **Auto-Plan stays on Amber:** Ensure **MultiFunPlayer UDP** is connected to Vector (so `output_l0` is streaming) and `Auto-Plan (Funscript)` is ticked.
  2. **ReStim IMU button shows `Off`:** In ReStim → **Sensors → IMU**, tick **Enabled** (check `ws://127.0.0.1:12355/sensors/imu`). Only the first ReStim instance binds port `12355`.
  3. **Calibrating electrodes at 100% in ReStim without closing Vector:** Click **Disconnect** on Primary/Prostate ReStim in Vector (unlocks ReStim's volume slider), calibrate at 100%, then click **Connect** back in Vector.
  4. **Pawprints angle drifts or flips sign:** Click **`Zero Angle (0°)`** at rest, rotate ≥ 5° in your chosen Up direction, then click **`Set Up Direction`** to lock the orthogonal single-axis hinge plane.
  5. **Civet / Pawprints won't pair:** Close the DG-Lab phone app first; put Civet in advertising mode (5 back-button clicks) or Pawprints (hold button until alternating white/blue), then click Connect in Vector.
