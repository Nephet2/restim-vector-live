# Vector 1A 1.6.0-alpha105

New ways to shape how the pulse feels, five body-like effects you can play on demand, event pulse rates that are correct for your ReStim setup, and a tidier tablet remote. Built on 1.6.0-alpha104.

## Highlights

### Pulse feel (all off by default)

- **Pulse width as duty cycle.** Vector reads its pulse width (P1) as the share of time the pulse is on, so 0.3 means on 30% of the time. It then sends the width in carrier cycles that gives that share at the carrier and pulse rate it's sending. The pulse keeps its shape as the pulse rate speeds up or slows down.
  - **Credit:** the idea comes from **edger477's ReStim fork, v1.65** (pulse width as duty cycle). Vector does the conversion itself, so it works with a **standard ReStim**.
  - Set the new **C0 Hz** and **P1 cycles** limits to match ReStim → Preferences → Funscript / T-Code. ReStim's defaults are 500–1000 Hz and 4–10 cycles.
  - Leave **ReStim burst gap** ticked while ReStim's "Use burst gap instead of pulse frequency" is ticked, which is ReStim's default.
- **Restless.** This makes a steady pulse less mechanical.
  - The pulse rate wobbles slowly but averages out, so it never drifts faster or slower overall.
  - Vector also turns on ReStim's own pulse-to-pulse randomness (P2). Vector didn't use this ReStim setting before.
  - The settings are Off / Low / Medium / High (0, 25, 50, 80%), for Primary and Prostate.
  - **Credit:** the idea comes from **voltmouse69's** Coyote fork of ReStim.
- **Where to find them:**
  - **Signal & Spatial → Pulse Channels**, in a new row under the speed curve.
  - **Tablet → Pulse feel.**
  - **Director API:** `POST /v1/pulse/texture` with `{"duty_cycle": true|false, "restless": "off|low|medium|high" or 0–100}`.

### Effects

These are named, body-like gestures, played as events on top of whatever is running.

| Effect | Length | What it does |
|---|---|---|
| **Heartbeat** | 40 s | A firm beat, then a softer echo about 0.3 s later, at 55 beats a minute (adjustable from 40 to 120 through the API). |
| **Breath** | 60 s | A slow swell and fade, one breath every 10 seconds. |
| **Caress** | 40 s | The sensation travels slowly around the four electrodes, and sweeps side to side on 3-phase. |
| **Tap-tap** | 12 s | Two crisp taps every 2 seconds, six times. |
| **Shiver** | 10 s | Three 2-second bursts of a quick 6 Hz flutter with a matching loudness flutter, each followed by stillness. **Credit:** the idea comes from **smokethis's** ReStim fork (beat-frequency "phaser"). |

- Effects only add a little loudness, at most +0.15, and never dip below your current level. With **Auto event headroom** on, they stay inside your Primary ceiling.
- **Where to find them:**
  - **Tablet → Effects.** This card needs Director events turned on in Vector.
  - **Director API:** `POST /v1/effect` with `{"effect": "heartbeat|breath|caress|tap_tap|shiver", "duration_seconds": n, "bpm": n}`. `bpm` is for the heartbeat only.
- All five are on the Director event allowlist, with descriptions.

### Event pulse rates are now correct

- Event pulse rates were read against the event file's 120 Hz scale. With ReStim's P0 range set to 0–200, every MCB and Clutch event played about 1.7× faster than written. Vector now reads them against **ReStim P0 limit max**, so 55 Hz in an event reaches ReStim as 55 Hz.
- **In ReStim's burst-gap mode,** P0 sets the pause between pulses. Vector now sends the pause that makes pulses repeat at the event's rate, after taking off the pulse width. Events therefore match the original box timing.
  - The pause never goes below the box's 5 ms minimum. If a pulse is too long for its rate, Vector shortens it, so the fastest events top out at about 114 Hz.
  - **Credit:** the method comes from **edger477's** burst-gap remixes of the Clutch and MCB sessions.
- The pulse speed curve now runs before events, so an event's rate keeps its meaning in Hz.

### Funscript pulse tracks play as written

- If a funscript brings its own pulse rate or pulse width, for example edger477's FOC remixes, Vector now sends them unchanged.
- The speed curve, duty cycle and Restless only reshape pulses that Vector generates itself.

### Tablet remote

- Cards are only as tall as their contents and stack in columns, so the empty space is gone. The page is about a quarter shorter on a wide screen.
- Mix & motion is split. The pulse controls moved to a new **Pulse feel** card, and there's a new **Effects** card.

## Notes

- New settings are saved per folder, as usual: `pulse_duty_cycle`, `restim_c0_min_hz`, `restim_c0_max_hz`, `restim_p1_min_cycles`, `restim_p1_max_cycles`, `restim_burst_gap` and `pulse_restless`. Copy your `profile` folder across when upgrading.
- **Events will feel different on setups whose ReStim P0 range isn't 0–120.** With 0–200 and burst gap off, events now play slower, at their written rate.
- **Test fixes:**
  - A Motorbunny/Domi test no longer races the previous device's stop message.
  - The window navigation tests switch off keyboard shortcuts, so stray typing during a test run can't press Neutral.
  - The WebSocket reconnect test now reports which step stalled if it ever fails.
- The full test suite passes.
