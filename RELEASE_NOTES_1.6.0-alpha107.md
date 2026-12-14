# Vector 1A 1.6.0-alpha107

A lookahead for players that keep the script to themselves (SexLikeReal, for one), and effects that work without a Director. Built on 1.6.0-alpha106.

## Highlights

### Lookahead from MultiFunPlayer (SLR and other closed players)

- **The problem.** With SexLikeReal, the funscript lives inside MultiFunPlayer: SLR has no public API, and MFP fetches the script from SLR in chunks. Vector only ever saw the live L0 position, so it couldn't see a rest or a build coming.
- **The fix.** MultiFunPlayer can play a second axis linked to L0 with its own time offset. Vector reads that axis as a view of the script ahead.
  - Vector works out the offset itself by matching the axis against L0 as it arrives.
  - Once matched, the lookahead stands in for a locked funscript: effects hold for movement or play straight away, and Gwendolyn and other Director clients see the same **now / next 10 s / next 30 s** energy picture in `/v1/state` (`timeline.source = "mfp_lookahead_axis"`).
- **The setting:** **Session** tab → **MultiFunPlayer Input** → **Lookahead axis** (default **A1**; **Off** to disable). The status line under it shows what Vector sees.
- **Safety:**
  - Vector uses the axis only once it matches L0 closely. An A1 that is a real script of its own (suction, say) is never used.
  - A seek drops the match until the axis matches again.
  - A paused player keeps the match.
  - Vector never sends the lookahead axis to ReStim.

#### Setting it up in MultiFunPlayer

1. Connect MultiFunPlayer to the player as usual (for SLR, the **DeoVR** connection) and load the scene's script on **L0**.
2. In MultiFunPlayer's output (UDP, TCP or WebSocket to Vector's port), **add A1** to the output axes.
3. Select the **A1** axis tab and **link it to L0** (the link icon), so it plays the same script.
4. In A1's settings, set its **offset to -60 s**, so A1 runs about a minute ahead.
5. In Vector, leave **Lookahead axis** on **A1**. Play the scene.
6. After the offset plus about 30 s of playback (around 90 s), the status line should read **"Lookahead: A1 verified, 60.0 s ahead of L0"** or similar.

Notes:
- **MultiFunPlayer's global offset adds to the axis offset.** With a global offset of -3 s and A1 at -60 s, Vector reports **63 s ahead**. That's expected; you don't need to enter the number anywhere.
- Vector accepts offsets from 5 to 120 s. **-60 s** gives room for long effects; **-30 s** is enough for the 10-second effect hold and the rest check.
- After each seek, the match needs that offset plus about 30 s of strokes again before "verified" returns.
- If the status says the axis doesn't match, check that A1 is linked to L0 and included in the output.

### Effects work without the Director

- Tablet effects, events and the library drawer play with **"Allow curated Director custom events"** off.
- That checkbox now only controls whether Director clients (Gwendolyn, `/v1/event/trigger`) may start events.

### Effects pressed in a pause are felt

- Before, a tablet press during a rest waited up to 10 s for movement and was dropped if none came.
- Now, when the lookahead (a locked funscript or the MFP axis) shows no movement within 10 s, or there is no lookahead at all, a press plays straight away.
  - While it runs, Vector lifts the dynamic-volume rest floor to the moving level. With rest level 0.4 and Base 0.67, that's 0.26 → 0.64.
  - It eases back to rest afterwards.
  - The effect starts after Vector's output delay, so it lands on the lifted level.
- When movement is coming within 10 s, a press still waits for it.
- Director/Gwendolyn requests keep the v106 rule: hold for movement, or decline (`409`, `resting: true`) when the lookahead shows none coming.
- `"when_resting": "play"` now plays on the lifted floor too.

## API

- `/v1/state` → `timeline`: when no funscript is locked and the lookahead axis is verified, it carries `source: "mfp_lookahead_axis"`, `axis`, `lookahead_seconds`, `now`, `next_10_seconds` and `next_30_seconds`.
  - `remaining_seconds` is `null` and `loaded` is absent: the lookahead never claims a script position or a loaded file.
- `/v1/effect` replies `"lifted": true` when it played on the lifted floor.
- The `effects` state has `"enabled": true` for the tablet, plus `"director_enabled"` for the Director checkbox.

## Settings

- New: `mfp_lookahead_axis` (default `A1`).

## Tests

- 1071 passed, 2 skipped. New tests:
  - the lookahead finds and follows the offset, sees a rest coming and the end of it, survives a pause, and rejects a seek or an unrelated A1;
  - an end-to-end run from MFP packets through the app to rest decisions;
  - manual presses and the lifted floor on the real engine.
