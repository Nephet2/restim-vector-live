# Vector 1A v1.6.0-alpha119 — Direct FapTap / Intiface / OSR WebSocket Input, Primary Spatial Split-Stroke Cascade & Windows EXE

This release lets you drive Vector 1A **directly from FapTap (and other browser players) with zero MultiFunPlayer**, promotes **Split-Stroke Cascade** to a first-class **Primary Spatial** mode (for Vector UI, Activity Auto-Switch, and Gwendolyn), and includes a ready-to-run **Windows Executable**.

---

## Quick Start (Windows — No Python Required!)
1. Download **`Vector1A-1.6.0-alpha119-windows-exe.zip`** from the Assets below.
2. Right-click the ZIP → **Extract All…** to a folder (e.g., `C:\Vector1A`).
3. Double-click **`Vector1A-1.6.0-alpha119.exe`** to launch!

---

## Plain-English Guide: What's New & How to Use It

### 1. Direct Web / FapTap Input (Intiface / Buttplug v1–v3 + OSR TCode WebSocket — No MFP Needed!)
- **Where to find it:** **Session & Connections** tab → **Direct Web / FapTap (Intiface / OSR WS)** (default port **`12345`**).
- **How to use with FapTap:**
  1. In Vector 1A, click **`Start Web Input`** (automatically hands off port `12345` from MFP listener if needed).
  2. Open **https://faptap.net/** in Chrome or Edge → click the blue **`Connect`** button → choose **`Intiface`** (`ws://127.0.0.1:12345`) → select **`Vector 1A (Linear / TCode)`**.
  3. Hit **Play** on any scripted video — live `L0` strokes flow straight from your browser into Vector 1A → ReStim!
- **Important FapTap Low-Latency Tip:** Since FapTap plays video live in the browser without a script offset, set Vector's **`Lookahead`** to **`0–0.2 s`** and **turn off `Stroke phase texture`** for smooth, tight browser sync!
- Also accepts raw **OSR / TCode WebSocket frames** (`L0500I200`) on the exact same port.

### 2. Split-Stroke Cascade as a First-Class Primary Spatial Mode
- **`Split-Stroke Cascade`** is now right inside Vector's **Primary Spatial** selector alongside **`Moving focus`** and **`Depth spread`** (forming an electrode-coherence ladder: `Moving focus` < `Depth spread` < `Split-Stroke Cascade`).
- Available in **Signal & Spatial**, **Activity Auto-Switch rules**, **Director UI**, and `/v1/semantic/primary-spatial` (`top_split_stroke_cascade`) so **Gwendolyn** can switch into and out of it autonomously.
- Selecting `Split-Stroke Cascade` automatically engages the dual-box cascade (`Idle floor = 1.00` steady volume by default; use **`Swap halves`** if your rig uses `Reverse L0`), while **Top Focus, Bottom Focus, and Prostate Harmony** remain completely independent for variety across all three spatial modes.

---

## 🤖 Notes for Your Personal LLM Assistant (Copy & Paste for Setup / Troubleshooting)

```text
Vector 1A v1.6.0-alpha119 (Windows EXE: Vector1A-1.6.0-alpha119-windows-exe.zip):
- Direct Web / FapTap Input (`vector1a/buttplug_server.py`):
  - Zero-dependency RFC 6455 WebSocket server speaking Buttplug/Intiface v1-v3 AND raw OSR/TCode frames on ws://127.0.0.1:12345.
  - UI: Session & Connections tab -> "Direct Web / FapTap (Intiface / OSR WS)" -> Start Web Input.
  - FapTap setup: Connect -> Intiface -> ws://127.0.0.1:12345 -> select "Vector 1A (Linear / TCode)".
  - Low-latency browser sync tip: set Vector Lookahead to 0-0.2 s and disable "Stroke phase texture".
- Primary Spatial Models (`SPATIAL_MODELS`):
  - "Moving focus" (`top_moving_focus`) < "Depth spread" (`top_depth_spread`) < "Split-Stroke Cascade" (`top_split_stroke_cascade`).
  - POST http://127.0.0.1:8765/v1/semantic/primary-spatial {"primary_spatial": "top_split_stroke_cascade"} enables Split-Stroke Cascade automatically; Top Focus, Bottom Focus, and Prostate Harmony stay orthogonal.
- Full sensor & biofeedback guide: SENSORS_AND_BIOFEEDBACK_GUIDE.md
```
