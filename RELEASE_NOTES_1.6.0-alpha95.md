# Vector 1A v95

Builds on v94 (smoother Signal Quality plot).

## Civet pressure: response curves for three outputs
- The Civet window (**Pressure** in the toolbar) now has three tabs: **Handy stroke**, **Restim volume** and **VacuGlide speed**. Each can use a drawn response curve between CivLOW and CivHIGH, with averaging, hold before recovery, recovery time, dead band and a minimum. Stroke and volume also keep the earlier A/B step mode.
- Rising pressure follows at once; falling pressure holds, then recovers.
- Optional **CivLOW tracking** follows a slowly drifting resting pressure.
- The VacuGlide curve scales whatever VacuGlide runs (script, Funscript, blend or slider); 0% rests the motor.
- A stale or disconnected Civet holds volume at zero, stops the Handy and rests VacuGlide until the control is switched off and applied.
- Details: `CIVET_PRESSURE.md`.

## DG-Lab Pawprints movement sensor (new)
- **Pawprints** in the toolbar connects a DG-Lab Pawprints (V1.0/V1.1) over Bluetooth and shows a live movement level: still, shifting, moving or vigorous.
- The level boundaries are user settable (**Movement levels**), because the score depends on where it is worn. Defaults: still below 2, shifting to 6, moving to 10, vigorous above.
- **Movement curves...** lets movement lower Restim volume, Handy stroke length or VacuGlide speed, with the same curve editor as the Civet. Off until enabled. With the Civet also on, the two cuts multiply.
- A stale Pawprints with a curve enabled behaves like a stale Civet.
- `/v1/state` reports `pawprints` and `motion_control`. Details: `PAWPRINTS.md`.
- The movement curves are new and not yet tried on hardware; the reader and levels are.

## Handy
- **Follow source: MFP live L0 + look-ahead**: the Handy can play MultiFunPlayer's L0 with the same look-ahead Vector uses for Restim, so Handy, Restim and video line up. Not yet tried on hardware.
- A stale cloud connection no longer fails Start: Vector reconnects after 4 s idle and retries preparation once. Motion and stop requests are never replayed.

## VacuGlide
- **Funscript full speed at a full stroke in ... s** (0.1–1.0 s, default 0.17 s as before) lets ordinary scripts reach 100%. Saved with Funscript averaging, which is now also kept between launches.

## Companion level band (optional)
- An opt-in ±15% level band per output (Primary and Prostate) that a companion app can set through the local Director API (`/v1/director/level`). It only acts when the Director API is enabled and a companion sends levels; Stop, Neutral and a 5-minute ceiling reset it.

## Fixes
- Variation presets now save Boost near stroke reversal, Stroke-phase texture, Damping and Envelope, so presets set up with those controls are no longer saved identical.

## Installation

Extract the Windows source ZIP into a new folder and run `start-vector1a.bat` with Python 3.13 x64 installed. Keep the bundled dependencies beside the launcher. To migrate preferences, close both copies of Vector and copy your previous `profile/Vector1A/settings.json` into the corresponding folder in the new installation.

This alpha prerelease includes a SHA-256 checksum for the Windows source ZIP.
