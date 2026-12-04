"""Supervised Pawprints capture: find out what the undocumented bytes really mean.

Connects to one Pawprints (read only: start + raw-data commands, no triggers), follows a
short guided routine and writes every D0 reading to a CSV, then prints a per-phase summary.
It does not touch Restim, the Handy, VacuGlide or Vector.

Run it yourself (the DG-LAB app must not be connected to the Pawprints):
    START_PAWPRINTS_PROBE.bat            or    python -I tools/pawprints_probe.py [--out FILE]
"""
from __future__ import annotations

import argparse
import csv
import platform
import statistics
import sys
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
# Same bundled Bluetooth wheels as standalone_entry.py (CPython 3.13 x64 only).
if sys.version_info[:2] == (3, 13) and platform.machine().lower() in ('amd64', 'x86_64'):
    if (ROOT / 'dependencies').is_dir():
        sys.path.insert(0, str(ROOT / 'dependencies'))

from vector1a.pawprints import Pawprints  # noqa: E402

# (phase, seconds, instruction)
ROUTINE = [
    ('still_flat', 15, 'Lay it flat on a table and leave it completely still.'),
    ('still_held', 15, 'Hold it in your hand, as still as you can.'),
    ('tilt_x', 10, 'Slowly tilt it forward and back as far as it goes, a few times.'),
    ('tilt_y', 10, 'Slowly tilt it left and right as far as it goes, a few times.'),
    ('turn_z', 10, 'Keep it level and turn it round slowly, like a dial.'),
    ('shake_gentle', 10, 'Move it gently, like a restless hand.'),
    ('shake_hard', 10, 'Shake it firmly.'),
    ('button', 10, 'Press and release the button about five times.'),
]
FIELDS = ('accel', 'x', 'y', 'z', 'voltage')


def collect_new(history, last, phase):
    """CSV rows for readings newer than time `last`; returns (rows, newest time)."""
    rows = []
    for t, r in history:
        if last is not None and t <= last:
            continue
        rows.append(dict(time=round(t, 3), phase=phase, seq=r['seq'], button=int(r['button']),
                         accel=r['accel'], x=r['x'], y=r['y'], z=r['z'],
                         x_raw=r['x_raw'], y_raw=r['y_raw'], z_raw=r['z_raw'],
                         voltage_raw=r['voltage_raw'], voltage=round(r['voltage'], 2)))
        last = t
    return rows, last


def summarize(rows):
    """rows: dicts with 'phase' and FIELDS. Returns {phase: {field: (min, mean, max, stdev)}}."""
    out = {}
    for phase in dict.fromkeys(r['phase'] for r in rows):
        part = [r for r in rows if r['phase'] == phase]
        stats = {}
        for f in FIELDS:
            values = [float(r[f]) for r in part]
            stats[f] = (min(values), statistics.fmean(values), max(values),
                        statistics.pstdev(values) if len(values) > 1 else 0.0)
        stats['samples'] = len(part)
        stats['button_down'] = sum(1 for r in part if r['button'])
        out[phase] = stats
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('--out', type=Path,
                    default=ROOT / f'pawprints-capture-{datetime.now():%Y%m%d-%H%M%S}.csv')
    args = ap.parse_args(argv)

    print('Hold the Pawprints button until its lights alternate white and blue, then press Enter.')
    input()
    p = Pawprints()
    p.connect()
    deadline, shown = time.monotonic() + 30, None
    while time.monotonic() < deadline:
        s = p.snapshot()
        if s['status'] != shown:
            shown = s['status']
            print(' ', shown)
        if s['fresh'] or not s['busy']:
            break
        time.sleep(.2)
    s = p.snapshot()
    if not s['fresh']:
        print('No data:', s['status'])
        print(f"  Packets: {s['readings']} data, {s['other_packets']} other, {s['bad_packets']} bad; "
              f"battery {s['battery']}, device type {s['device_type']}")
        p.disconnect()
        return 1
    print(f"Connected to {s['name']} (device type {s['device_type']}, battery {s['battery']}).")

    rows, last = [], None
    try:
        for phase, seconds, text in ROUTINE:
            print(f'\n[{phase}] {text}  ({seconds} s)')
            end = time.monotonic() + seconds
            while time.monotonic() < end:
                time.sleep(.5)
                new, last = collect_new(p.recent(), last, phase)
                rows.extend(new)
                s = p.snapshot()
                if not s['fresh']:
                    print('  Data stopped:', s['status'])
                    raise KeyboardInterrupt
                print(f"  button {'DOWN' if s['button'] else 'up  '}  accel {s['accel']:3d}  "
                      f"x {s['x']:4d}  y {s['y']:4d}  z {s['z']:4d}", end='\r')
    except KeyboardInterrupt:
        print('\nStopped early.')
    finally:
        final = p.snapshot()
        p.disconnect()

    if rows:
        with open(args.out, 'w', newline='') as fh:
            w = csv.DictWriter(fh, fieldnames=list(rows[0]))
            w.writeheader()
            w.writerows(rows)
        print(f'\nSaved {len(rows)} readings to {args.out}')
        for phase, st in summarize(rows).items():
            print(f"\n{phase}: {st['samples']} samples, button down in {st['button_down']}")
            for f in FIELDS:
                lo, mean, hi, sd = st[f]
                print(f'  {f:8s} min {lo:7.2f}  mean {mean:7.2f}  max {hi:7.2f}  sd {sd:6.2f}')
    print(f"\nDropped packets: {final['dropped']}, bad: {final['bad_packets']}, other: {final['other_packets']}, "
          f"battery: {final['battery']}")
    return 0


if __name__ == '__main__':
    sys.exit(main())
