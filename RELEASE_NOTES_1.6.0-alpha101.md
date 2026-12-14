# Vector 1A 1.6.0-alpha101

Incoming L0 shaping and the Prostate control mode can now be set from the Director API and the tablet remote, built on 1.6.0-alpha100.

## Highlights

- **L0 shaping over the Director API:** `POST /v1/semantic/l0-shaping` with `{"l0_shaping": "as_written | soft_reversals | virtual_inertia | adaptive"}` and/or `{"strength": "gentle | medium | strong"}` (or `"strength_percent": 0–100`).
  - `/v1/state` reports `semantic.l0_shaping`: mode, strength and the added delay.
  - The modes are listed under `capabilities.commands.semantic.l0_shaping`.
  - Shaping only smooths movement and never raises a level.
  - The **Live Feel** box follows API changes.
- **Prostate control over the Director API:** `POST /v1/prostate/control` with `{"prostate_mode": "classic | mode_1 … mode_4"}` and/or `{"reverse_l0": true | false}`.
  - `/v1/state` reports `prostate_control`.
  - The **Signal & Spatial → Prostate Controls** box and checkbox follow API changes.
- **Tablet remote:**
  - A **Prostate control** card: Classic or Mode 1–4, plus **L0 direction (Prostate only)** Normal / Reversed.
  - A **Smoothing (incoming L0)** card: As written / Soft reversals / Virtual inertia / Adaptive and Gentle / Medium / Strong, with the current added delay.
  - Both cards follow the session lock like the other controls: while a local Director client is active, only STOP ALL is available.
- **Gwendolyn:** a matching update to Gwendolyn lets her set the stroke shaping when asked, or propose it when strokes feel jerky. Older Vector builds are never offered it.
- **Compatibility:** nothing changes until you use the new controls. Existing endpoints, settings and defaults are unchanged.
