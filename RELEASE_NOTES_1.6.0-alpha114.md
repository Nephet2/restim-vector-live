# Vector 1A — v1.6.0-alpha114: Amplitude-Preserving Stroke Bias & Stale-Scene Activity Auto-Switch

## What's New

### 1. Live Amplitude-Preserving Stroke Bias (`vector1a/l0_shaping.py`, `timeline.py`, `app.py`, `ui_tabs.py`)
- New **Stroke bias** control directly under **Incoming L0 shaping** in the Core Controls card (`Off` · `Auto (follow Top Focus)` · `Top bias` · `Bottom bias`) with adjustable **Strength %** (`0–100`, default `100%`).
- Shifts partial-amplitude strokes (common in mechanical-stroker scripts, e.g. `35–65`) cleanly to the upper band (`70–100`) or lower band (`0–30`) while **preserving exact per-cycle amplitude** and leaving full `0–100` strokes untouched.
- Works live on both **loaded funscripts** (via local peak/valley envelope tracking) and **live MultiFunPlayer UDP streams** (via sliding peak/valley tracking in `L0Shaper`).
- **`Auto (follow Top Focus)`** automatically maps `Glans Focus` → **Top bias**, `Root Focus` / `Lower Shaft Focus` → **Bottom bias**, and `Shaft Focus` / `Top Sweep` / `Top Full` → **Off** whenever Top Focus changes (manually, via Activity Rules, or via Gwendolyn).
- Persisted in `settings.json`, exposed in `/v1/state`, and controllable via `POST /v1/semantic/l0-shaping`.

### 2. Activity Auto-Switch Stale-Scene Rotation (`vector1a/activity_rules.py`, `app.py`, `ui_tabs.py`)
- Added **`Auto switch to next preset if no sustained scene change for [120] seconds`** (`15–900 s`, off by default) in **Automation → Activity Rules**.
- Keeps long, steady scenes engaging by rotating cleanly to the next enabled Activity Rule after the configured interval with a live countdown in the status bar.

---

## Verification
- Full Vector 1A test suite passing (1,102 tests across Python 3.11, 3.13, and 3.14), including new unit tests for `bias_script_positions`, live `L0Shaper` bias, `Auto (follow Top Focus)`, stale-scene rotation, and updated settings codec fixtures.
- Recommended with **Gwendolyn Direct `v0.52.2-alpha1`**.
