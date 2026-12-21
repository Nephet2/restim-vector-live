# Vector 1A — v1.6.0-alpha115: Easy Mode, Starter Presets & AI Setup Helper

`v1.6.0-alpha115` makes first-time setup welcoming and cockpit-free while keeping every advanced tuning control one click away.

---

## What's New

### 1. Easy Mode (Default on First Launch)
- New **Easy Mode** view (`Easy Mode` toggle in the top bar) replaces the 5-tab cockpit with a calm **3-Step Quick Start** (**1. Connect ReStim** · **2. Load Funscript or Start MFP Input** · **3. Start / Neutral / STOP ALL**) and **4 essential controls** (Base Volume, Top Focus, Feel / Symphony Mix, Stroke Bias).
- Click **`Open Full Cockpit (All 5 Tabs) →`** (or uncheck `Easy Mode`) anytime for the full workspace.

### 2. Ready-to-Use Tuned Starter Presets (`vector1a/starter_settings.json`)
- Fresh installs now automatically load a curated starter set of **5 Texture profiles** (`Smoothest`, `Smooth`, `Normal`, `Rough`, `Roughest`), **5 Variation profiles** (`Still`, `Subtle`, `Normal`, `Lively`, `Wild`), **6 Symphony Mixes**, **Presets A & B**, smooth per-axis damping + `V0` Envelope, and **`Auto (follow Top Focus)`** Stroke Bias — so new users get great feel immediately without having to calibrate everything from scratch.
- Existing users' `settings.json` files are never overwritten.

### 3. AI Assistant Setup Helper (`AI_SETUP_HELPER.md` & Help Menu)
- Added **Help → Copy AI Setup Guide (for Claude / ChatGPT)** (and a button right inside Easy Mode) that copies a concise, port-accurate setup guide to your clipboard so you can ask any AI assistant to walk you through setup step by step.

---

## Verification
- Full Vector 1A test suite passing across Python 3.11, 3.13, and 3.14, including updated `test_settings_codec.py` and first-run starter settings verification.
- Recommended with **Gwendolyn Direct `v0.52.3-alpha1`**.
