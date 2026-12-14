# Vector 1A 1.6.0-alpha102

The 4-phase **Reverse L0 direction** switch can be reached again, from Vector and from the tablet. Built on 1.6.0-alpha101.

## Highlights

- **4-phase Reverse L0 direction is back in view.** It reverses the 4-phase (E1–E4) primary spatial path for every spatial model, including Howl. Since the UI rework it had only been shown inside the Moving focus panel, which is hidden for the other models.
  - **Live Feel → Core Motion:** a "Reverse L0 direction (4-phase primary)" checkbox.
  - **Signal & Spatial → Four-Phase Spatial Output:** the checkbox is now on the top row, next to Spatial model, whatever model is chosen.
  - Both checkboxes control the same saved setting as before, so existing profiles keep their choice.
- **Director API:** `POST /v1/primary/l0-direction` with `{"reverse_l0": true | false}`. `/v1/state` and the tablet state report `primary_l0_direction`.
- **Tablet remote:** **L0 direction** Normal / Reversed buttons in the **Mix & motion** card and the **Top · 4-phase only** card. The two stay in step and follow the session lock. The 4-phase note now mentions L0 direction.
- **Fix:** when Vector refuses a tablet or browser request (wrong PIN, cross-site), it now reads the request before answering. Before, Windows could reset the connection, so the client saw a dropped connection instead of the error message.
