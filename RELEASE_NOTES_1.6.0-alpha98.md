# Vector 1A 1.6.0-alpha98

Motorbunny (Speed + Twirl) & Lovense Domi 2 / BLE Wand support with Symphony-style channel mixing and Civet positive-gain modulation, plus UI polish built on 1.6.0-alpha97.

## Highlights

- **Motorbunny (Speed + Twirl) & Lovense Domi 2 / Wand Support:**
  - Dual transport support: **Intiface Central WebSocket v3** (`ws://127.0.0.1:12345`, `ScalarCmd` + `RotateCmd` for dual-axis Motorbunny and `ScalarCmd` for single-axis wands like Lovense Domi 2) and **Direct Bluetooth LE** via `bleak` (`MB Controller` / `MB LINK 201` on `0xfff0`/`0xfff6`, and Lovense `LVS-*` UART `Vibrate:0..20;`).
  - **Symphony-Style 2-Channel Mixer:** Independent **Primary** and **Secondary** driver dropdowns with **Invert** (`1 - x`), **Mix %**, **Lag ms** (`-500` to `+500 ms` with lookahead forecast on `VectorEngine`), and **Damp s** smoothing (`0.15s` default).
  - Defaults: **Speed (Vibration)** combines **Ramp level** + **Speed** (`50/50`), while **Twirl (Rotation)** follows **L0 position** (`100%` Primary) with selectable **Clockwise**, **Counter-clockwise**, or **Alternate on L0 reversal** direction.
  - Supports **Follow Vector** and **Manual test** slider modes, live dual trace graph, and persistent settings.
- **Civet Positive-Gain Speed & Twirl Modulation:**
  - Dedicated **Bunny Speed** and **Bunny Twirl** tabs in the Civet Pressure Control window with settable Min/Max output ranges synchronized bidirectionally with the Motorbunny workbench.
  - Positive-gain response curves (`[[0, 0], [100, 100]]`): rising pressure increases Speed/Twirl immediately; falling pressure holds briefly and decays slowly. Stale/faulted Civet sensor safely zeros active modulated output.
- **UI & Semantic Profile Refinements:**
  - Stabilized Symphony Mix `Pulse Channels` row layout so card geometry no longer shifts when switching modes or presets.
  - Active profile `Apply` buttons in `Automation & Input` highlight in blue/bold (`sunken`) and clear back when edited to `Custom`.
  - Exposes `/v1/semantic/symphony-mix` and Primary/Top/Bottom spatial preset discovery in the local Director API.
