# Vector 1A — v1.6.0-alpha116

## Highlights

### 1. Independent Prostate Civet Volume Curve (Shared Graph)
- Added an independent **Prostate volume response curve** right alongside **Primary** on the **same `CivLOW–CivHIGH` graph** in the **Civet → Restim volume** tab.
- Both curves render together (Primary in cyan, Prostate in white) with independent positive/negative gain detection — allowing rising clench pressure to drive Prostate intensity **up** while simultaneously pulling Primary **down**.

### 2. Adaptive Civet Biofeedback Modes (`Escalate` / `Neutral` / `De-escalate` / `Denial`)
- Added 4 selectable Civet biofeedback curve presets with **automatic `CivLOW` re-anchoring** to your live averaged pressure on every mode switch (preserving your `CivHIGH` delta):
  - **Escalate** (`90% → 100%` on both channels)
  - **Neutral** (`90%` flat baseline)
  - **De-escalate** (`90% → 80%` gentle calming decay on both channels)
  - **Denial** (Primary decays `100% → 40%`, Prostate rises `75% → 98%`)
- Added **Auto Civet Mode (20 s trend)** + **Denial Arc** state machine (steps smoothly through `Escalate ↔ Neutral ↔ De-escalate ↔ Denial` on 20 s pressure trends, with an instant `CivHIGH` fast-path to `Denial`) and exposed `POST /v1/semantic/civet-mode` + `POST /v1/pressure/connect` for Gwendolyn Direct & VR HUD control.

### 3. Built-in 4-Tab Quest 3 / VR Control HUD (`/hud`)
- Vector now natively serves a big-button, VR-friendly 4-tab HUD at `http://<PC-IP>:11436/hud` whenever **Allow LAN tablet remote** is enabled:
  1. **Session & MFP** — MultiFunPlayer Connect (HereSphere / DeoVR / MPC-HC), Gwendolyn Dual-Voice & Narration Density controls, Civet bars, Quick Effects, and Live Transcript.
  2. **Vector Remote** — embeds Vector's full `/remote` LAN Tablet inline.
  3. **Civet Volume** — live shared Primary + Prostate curve graph, mode presets, Auto 20 s toggle, and `CivLOW`/`CivHIGH` steppers.
  4. **Signal Quality** — live 10-second `V0 / C0 / P0 / P3 / P1` oscilloscope (pre-ticked) with Primary/Prostate output switcher.
- Fixed LAN Tablet PIN input clearing mid-entry on slow/VR keyboards (`remote_page.py`) and passive observer polling (`X-Vector-Observer: 1`) no longer falsely triggers the Gwendolyn session lock (`director.py`).
