# Vector 1A 1.6.0-alpha104

A new pulse speed curve, a smooth fade when Reverse L0 is switched, and correct Howl pulse rates for any ReStim P0 range. Built on 1.6.0-alpha103.

## Highlights

- **Pulse speed curve (off by default).** When it's on, Vector reads its pulse frequency (P0) as a 0–1 speed. The gap between bursts then spreads evenly from slow, distinct pulses to near-continuous:
  - 0 gives 0.5 s between bursts.
  - 0.5 gives 50 ms.
  - 1 gives 5 ms.

  With the curve off, most of P0's range sits in the fast end. With it on, each step from slow to fast feels about equally different, and the output is more throbby.
  - **Credit:** the idea and the curve come from **edger477's ReStim fork, [v1.65](https://github.com/edger477/restim/releases/tag/v1.65)** ("reinterpret pulse_frequency funscript as speed (0-1)"). Vector applies the same curve before sending, so it works with a **standard ReStim**, FOC-Stim included.
  - For exactly those gaps, tick **ReStim → Volume → "Use burst gap instead of pulse frequency"**. It's on by default in recent ReStim.
  - Applies to Primary and Prostate P0, and to funscript pulse-frequency tracks. Howl pulse keeps its own Hz.
  - Your existing pulse settings feel slower with the curve on. If they're too slow, raise P0 min/max.
  - **Where to find it:**
    - **Signal & Spatial → Pulse Channels**, bottom row: **Pulse speed curve (P0 as 0–1 speed)**.
    - **Tablet remote → Mix & motion → Pulse speed curve**: Off / On.
    - **Director API:** `POST /v1/pulse/speed-curve` with `{"enabled": true|false, "p0_max_hz": n}`. `/v1/state` and `/v1/remote/state` report `pulse_speed_curve`.
- **ReStim P0 limit max (Hz).** This box sits next to the checkbox. Set it to match ReStim → Preferences → Funscript / T-Code → pulse frequency → Limit max, with Limit min at 0. ReStim's default is 100, and many setups use 200. Vector uses it for the speed curve and for Howl pulse.
- **Howl pulse rates are now correct.** Howl pulse used to assume ReStim's P0 range was 1–100 Hz. It now uses the P0 limit max above, so with ReStim set to 0–200 the rates are no longer doubled. At the default of 100, the change is under 1 Hz.
- **Reverse L0 fades instead of jumping.** Switching the direction on the 4-phase primary or on Prostate now blends over 0.5 s. This applies to the checkboxes, the tablet chips and the API.
  - Prostate reverse no longer clears the output queue and re-buffers, which used to cause a pause of a few seconds.

## Notes

- New settings, `pulse_speed_curve` and `restim_p0_max_hz`, are saved per folder, as usual. Copy your `profile` folder across when upgrading.
- Two reference fixtures were updated, and only their Howl P0 values changed.
- The full test suite passes.
