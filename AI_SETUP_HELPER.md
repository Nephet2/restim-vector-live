# Vector 1A + Gwendolyn Direct — AI Assistant Setup Helper

If you feel overwhelmed by the number of controls or are new to ReStim / MultiFunPlayer / Funscripts, you can paste this entire file into **Claude, ChatGPT, or Gemini** and say:
> *"Walk me through setting up Vector 1A (and optionally Gwendolyn Direct) one step at a time based on my hardware."*

You can also click **Help → Copy AI Setup Guide** inside Vector 1A's Easy Mode.

---

## 1. What Each Piece Does (Plain English)
- **ReStim:** The audio/e-stim signal generator connected to your hardware (3-phase or 4-phase FOC-Stim).
- **Vector 1A:** Sits between your video/funscript (or MultiFunPlayer) and ReStim. It translates 1D motion (`L0`) into smooth, varied 3-phase/4-phase spatial & pulse feel.
- **Gwendolyn Direct *(optional)*:** A local AI voice/text Director that connects to Vector 1A on your own PC (no cloud required) to narrate, run voice games, and adjust Vector's feel in character.

## 2. Start in Easy Mode (No 747 Cockpit!)
- On first launch, Vector 1A opens in **Easy Mode** (toggle anytime via the **Easy Mode** checkbox in the top bar).
- You only need **3 steps** to get running:
  1. **Connect ReStim:** Open ReStim, enable T-Code / WebSocket (`ws://127.0.0.1:12346` for Primary, optional `12347` for Prostate), and click **Connect Primary ReStim** in Vector 1A.
  2. **Pick Motion (choose ONE):**
     - **Direct Funscript (easiest):** Click **Load Funscript…** in Vector 1A (auto-syncs with VLC, MPC-HC, or MPV).
     - **OR MultiFunPlayer (MFP):** In MFP, add a UDP output to `127.0.0.1:12345` sending `L0`, and click **Start MFP Input** in Vector 1A.
  3. **Start Output:** Set **Base Volume** low (e.g. `0.20–0.40`), click **Start / Resume**, and use **STOP ALL** anytime for instant zero output.

## 3. Default Local Ports Reference
| Service | Default Address / Port | Notes |
|---|---|---|
| Vector 1A MFP Input | `127.0.0.1:12345` (UDP/TCP/WS) | Receives `L0` from MultiFunPlayer |
| ReStim Primary Output | `ws://127.0.0.1:12346` | Primary 3-phase or 4-phase ReStim |
| ReStim Prostate Output | `ws://127.0.0.1:12347` | Optional secondary ReStim |
| Vector 1A Director API | `http://127.0.0.1:11436` | Used automatically by Gwendolyn Direct |
| Gwendolyn Local LLM | `http://127.0.0.1:11434` (Ollama) or `1234` (LM Studio) | Enable **Compact Prompt / Low-VRAM mode** on 8 GB GPUs |
