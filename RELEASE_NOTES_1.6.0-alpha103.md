# Vector 1A 1.6.0-alpha103

Fine timing of the incoming L0 against the video, from Vector and the tablet. Built on 1.6.0-alpha102.

## Highlights

- **Sync trim (−500 to +500 ms):** added to the look-ahead delay. **+** makes the strokes happen later against the video, **−** earlier.
  - **Live Feel → Core Motion → Sync trim ms**, next to Look-ahead delay, with a line showing the effective delay. Saved with your settings.
  - **Tablet remote:** the incoming L0 card is now **Incoming L0 · smoothing & timing**. Its **Timing vs video** row has −100 / −20 / 0 / +20 / +100 ms buttons and shows the current trim.
  - **Director API:** `POST /v1/l0/sync-trim` with `{"trim_ms": n}` (absolute) or `{"delta_ms": n}` (relative). `/v1/state` reports `semantic.l0_sync`.
  - **Changing it during playback:** whenever the delay changes (trim or Look-ahead delay), samples already queued move by the same amount, so timing shifts in one step instead of briefly stuttering.
- **Tablet labels:** Mix & motion now shows **L0 direction**, and the Top · 4-phase only card shows **L0 direction · 4-phase primary**.
