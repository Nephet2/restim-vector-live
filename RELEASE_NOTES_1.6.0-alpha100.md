# Vector 1A 1.6.0-alpha100

A browser-based tablet remote, selectable smoothing for harsh scripts, an independent Prostate stroke axis and an MPV media clock, built on 1.6.0-alpha99.

## Highlights

- **Tablet remote (LAN, optional):** control Vector from a tablet or phone browser, with no app to install.
  - Turn on **Automation & Input → Director API → Allow LAN tablet remote** (off by default). Vector shows the address (e.g. `http://192.168.1.20:11436/remote`) and a 4-digit PIN; **New PIN** replaces it. On the tablet, open the address, enter the PIN, and use *Add to Home Screen* for a full-screen app.
  - Controls: **STOP ALL**, Neutral, Resume, Baseline / A / B, Primary ceiling and Base volume, Texture, Variation, Symphony mix, Prostate harmony, Motion mode, Primary spatial, Top / Bottom focus and Top / Bottom gain. Choices are buttons: the active one is highlighted, profiles not yet captured are greyed out.
  - Safety: the tablet reaches only these controls (no passages, events, VacuGlide or level band); raising a level is capped at +10% per press; five wrong PINs lock that device out for a minute; requests from other websites are refused. **Lock remote during Gwendolyn/Director session** (on by default) leaves only STOP ALL while a local Director client is active.
  - Windows may ask whether Python can accept connections the first time: allow **Private networks** only.
- **Incoming L0 shaping:** **Live Feel → Core Motion → Incoming L0 shaping**, with Strength % and Gentle / Medium / Strong. Applied to the live MFP stream before speed, reversal and rest detection.
  - **As written** (default, unchanged) · **Soft reversals** (rounds sharp triangle tips; about 12–50 ms delay) · **Virtual inertia** (speed and acceleration limit; removes sudden spikes, keeps full stroke length) · **Adaptive (One-Euro)** (strongest on slow jitter, opens up on fast strokes).
  - **Funscript Timeline → Smooth jitter %** for loaded scripts: smooths in-between keyframes within each stroke while real reversals keep their exact position and time. For S-shaped turnarounds on loaded scripts, use **Gradient** interpolation.
- **Independent Prostate stroke axis:** **Signal & Spatial → Prostate Controls** can drive Prostate from L0, L3, L1, L2, R0, R1 or R2, with *Fallback to L0 if axis silent* (on by default) and a live status.
- **MPV media clock:** *MPV direct* clock source (Windows named pipe / Unix socket), included in Auto (VLC → MPC → MPV). Matching funscripts are found for `\` and `/` paths.
- **Director events:** optional **Auto reserve event volume headroom**; the event allowlist is now `director_event_allowlist.yml` (alpha99 tuning kept; built-in list used if the file can't be read).
- **Diagnostics:** **Record send capture (async)** in Diagnostics & Logs logs V0, C0, P0, P3, P1, S1 and Prostate volume with media time and active events, written in the background.
- **UI:** wider Symphony Mixer fields; Live Feel and the Director panel note that Primary spatial and Top focus only affect a 4-phase (E1–E4) primary output.
