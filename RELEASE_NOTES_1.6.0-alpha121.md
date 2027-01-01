# Vector 1A 1.6.0-alpha121

**Live 60 FPS `/stage` Hypnotic Spiral & Synced Keyword Visualizer** (Desktop & Quest 3 VR) — built on 1.6.0-alpha120 (Dark Mode + Unified Conductor + Multi-Sensor Biofeedback + Split-Stroke).

## Highlights

- **Live `/stage` Visualizer (`vector1a/stage_page.py`, `vector1a/director.py`):**
  - Open `http://127.0.0.1:11436/stage` in any Desktop browser (or `http://<PC-IP>:11436/stage` in Quest 3 when LAN Remote is enabled).
  - **3 Procedural 60 FPS Spiral Modes:** *Hypno*, *Vortex*, and *Trance Rings*.
  - **Hardware-Reactive Physics:** Spin speed, breathing pulse, and Act 1–4 color palettes automatically track Vector's live output energy and Civet biofeedback mode (jumping to crimson/violet in Civet Denial).
  - **Synced Keyword Flash Layer:** Receives live keyword flashes over `POST /stage/control` or `POST /v1/stage/flash` from Gwendolyn Direct (`v0.52.11-alpha1` Audio-Trance Silent Conductor & Caption Overlay), with smooth fade-in and 2-second dissolve.
  - **Auto-Hiding HUD Bar:** Fades away after 3.5 s of inactivity; includes Act selector (`Auto / Act 1–4`), Spiral Style, `Demo Keywords`, `Flash Test`, and `Fullscreen`.

---

## Notes for Your Personal LLM Assistant (Copy & Paste for Setup / Troubleshooting)

> **For Users:** If you want Claude, ChatGPT, or Gemini to help you set up or troubleshoot Vector 1A + Gwendolyn Direct (including `/stage` and Audio-Trance mode), copy and paste the block below into your AI chat along with your question:

```text
I am setting up Vector 1A v1.6.0-alpha121 (and optionally Gwendolyn Direct v0.52.11-alpha1) on Windows.
Please guide me step by step based on this exact architecture:

1. Stack & Default Local Ports:
   - MultiFunPlayer (MFP): sends L0 T-Code over UDP/WebSocket to Vector 1A on 127.0.0.1:12345 (MFP offset -2.00 s).
   - Vector 1A (v1.6.0-alpha121): real-time motion/estim engine; Director HTTP API on http://127.0.0.1:11436.
     - Primary ReStim output: ws://127.0.0.1:12346/tcode
     - Optional Prostate ReStim output: ws://127.0.0.1:12350/tcode
     - Built-in 4-tab VR/Browser HUD: http://127.0.0.1:11436/hud
     - Built-in 60 FPS Hypnotic Spiral & Caption Stage: http://127.0.0.1:11436/stage
     - Stage control/flash endpoint: POST http://127.0.0.1:11436/stage/control (and GET /stage/state)
     - Dark Mode toggle: checkbox right in Vector 1A's top bar beside Easy Mode / Advanced tuning.
   - MPC-HC (for Video Vision & Audio-Trance sync): enable View -> Options -> Player -> Web Interface on port 13579 (localhost only).
   - Gwendolyn Direct (v0.52.11-alpha1): launched via GWENDOLYN_STUDIO.bat (4-tab offline Studio).
     - Tab 3 has: Voice Exemplars (Velvet / Full On), Prompt Diet, Transparent Caption Overlay, Binaural Audio Bed, Silent Conductor (Audio Trance / Stage Sync), Analyse Audio Trance button (CPU faster-whisper + auto full-range .funscript generator), Open /stage Spiral button, Video Vision, and Dark Mode.

2. Audio-Trance + /stage Quick Flow (no existing funscript needed):
   - In Gwendolyn Studio -> Tab 3, click "Analyse Audio Trance..." and pick any .mp3/.m4a/.wav hypno/ASMR file.
   - It creates trance-cache/<name>.trance.json AND auto-generates a full-range 5-95 <name>.funscript right beside the audio file.
   - Tick "Silent Conductor (Audio Trance / Stage Sync)" in Studio Tab 3, save, launch Gwendolyn + Vector, open http://127.0.0.1:11436/stage, and play the audio file in MPC-HC.

Here is what I am trying to do / the issue I'm seeing:
[PASTE YOUR QUESTION OR ERROR HERE]
```
