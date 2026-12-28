"""Pawprints movement level for Vector's state feed (read only: drives no output).

Score per reading = mean motion byte over the last 2 s + mean change of the X/Y/Z gravity vector per
reading over the same window, so a shake and a slow tilt or turn both count. Levels and thresholds
are user settable (Pawprints window, saved in pawprints-motion.json beside this file), because the score
depends on where he wears it. Defaults (his choice, 2026-12-04, worn in place): still < 2 <= shifting < 6
<= moving < 10 <= vigorous. The hand-held hardware capture (tests/fixtures/pawprints-capture-20261204.csv)
used 6 / 25 / 65 (CAPTURE_THRESHOLDS). A new level must persist DWELL seconds before it is taken. A gap
of more than GAP seconds between readings (reconnect) starts again."""
import collections
import json
import math
from pathlib import Path
import threading
import time

from .pawprints import Pawprints

LEVELS = ('still', 'shifting', 'moving', 'vigorous')
DEFAULT_THRESHOLDS = (2.0, 6.0, 10.0)
CAPTURE_THRESHOLDS = (6.0, 25.0, 65.0)
THRESHOLDS = DEFAULT_THRESHOLDS     # earlier name
SCORE_MAX = 200.0
WINDOW = 20          # readings (2 s at 10 Hz)
MIN_READINGS = 5
DWELL = 1.0
GAP = 1.0


def validate_thresholds(values):
    """(still below, shifting below, moving below) as floats, rising, within 0 < t <= SCORE_MAX."""
    try:
        result = tuple(float(v) for v in values)
    except (TypeError, ValueError):
        raise ValueError('Movement levels must be numbers') from None
    if len(result) != 3 or not all(math.isfinite(v) for v in result):
        raise ValueError('Give three movement levels: still, shifting and moving upper limits')
    if not 0 < result[0] < result[1] < result[2] <= SCORE_MAX:
        raise ValueError(f'Movement levels must rise: still < shifting < moving, between 0 and {SCORE_MAX:g}')
    return result


def level_of(score, thresholds=DEFAULT_THRESHOLDS):
    for name, limit in zip(LEVELS, thresholds):
        if score < limit:
            return name
    return LEVELS[-1]


def _unit(v):
    mag = math.sqrt(sum(float(a) ** 2 for a in v))
    if mag < 1e-6:
        return None
    return (float(v[0]) / mag, float(v[1]) / mag, float(v[2]) / mag)


def _dot(a, b):
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def vector_tilt_deg(x, y, z):
    """Single-axis pitch angle (-180..180 deg) in the X-Z plane (immune to Y roll)."""
    return math.degrees(math.atan2(float(x), float(z)))


def angle_between_deg(v1, v2):
    """3D angular change (0..180 deg) between two gravity vectors."""
    u1, u2 = _unit(v1), _unit(v2)
    if u1 is None or u2 is None:
        return 0.0
    return math.degrees(math.acos(max(-1.0, min(1.0, _dot(u1, u2)))))


def planar_hinge_angle_deg(vec, u_axis, v_axis):
    """Exact signed single-axis rotation (-180..180 deg) in the orthogonal (u_axis, v_axis) hinge plane.

    100% immune to side-to-side roll perpendicular to the hinge plane:
    - vec aligned with u_axis -> 0.0 deg
    - vec rotated 90 deg toward v_axis -> +90.0 deg
    """
    g = _unit(vec)
    if g is None or u_axis is None or v_axis is None:
        return 0.0
    return math.degrees(math.atan2(_dot(g, v_axis), _dot(g, u_axis)))


class MotionTracker:
    def __init__(self, thresholds=DEFAULT_THRESHOLDS):
        self.thresholds = validate_thresholds(thresholds)
        self.reset()

    def reset(self):
        self.window = collections.deque(maxlen=WINDOW)   # (accel, change)
        self.previous = None
        self.last_t = None
        self.state = None
        self.since = None
        self.pending = None
        self.pending_since = None
        self.score = None
        self.samples_seen = 0
        self.last_vector = None
        self.zero_vector = None
        self.u_axis = None       # unit gravity vector at 0 deg (Zero Angle)
        self.v_axis = None       # orthogonal unit vector in the +Up hinge direction
        self.zero_tilt_deg = None
        self.up_sign = 1.0       # +1 normal, -1 inverted
        self.inclination_deg = None
        self.inclination_delta_deg = None

    def zero_inclination(self):
        if self.last_vector is not None:
            self.zero_vector = self.last_vector
            self.u_axis = _unit(self.last_vector)
            # Re-orthogonalize existing v_axis against the new u_axis if calibrated
            if self.v_axis is not None and self.u_axis is not None:
                d = _dot(self.v_axis, self.u_axis)
                orth = (self.v_axis[0] - d * self.u_axis[0],
                        self.v_axis[1] - d * self.u_axis[1],
                        self.v_axis[2] - d * self.u_axis[2])
                self.v_axis = _unit(orth)
            self.zero_tilt_deg = vector_tilt_deg(*self.last_vector)
            self.inclination_delta_deg = 0.0
            return True
        return False

    def set_up_sign(self, sign):
        self.up_sign = -1.0 if float(sign) < 0 else 1.0

    def calibrate_up_direction(self):
        """Call while rotated in your 'Up' direction from Zero: locks the exact single-axis hinge plane."""
        if self.last_vector is None or self.u_axis is None:
            return False
        g1 = _unit(self.last_vector)
        if g1 is None:
            return False
        d = _dot(g1, self.u_axis)
        orth = (g1[0] - d * self.u_axis[0],
                g1[1] - d * self.u_axis[1],
                g1[2] - d * self.u_axis[2])
        v = _unit(orth)
        if v is None or angle_between_deg(g1, self.u_axis) < 3.0:
            return False
        self.v_axis = v
        self.up_sign = 1.0
        self.inclination_delta_deg = planar_hinge_angle_deg(self.last_vector, self.u_axis, self.v_axis)
        return True

    def update(self, history):
        """history: (time, reading) pairs, oldest first; only readings newer than the last are used."""
        new = []
        for item in reversed(history):     # scan back only to the last reading used (called often)
            if self.last_t is not None and item[0] <= self.last_t:
                break
            new.append(item)
        for t, r in reversed(new):
            if self.last_t is not None and t - self.last_t > GAP:
                self.reset()
            vector = (r['x'], r['y'], r['z'])
            change = 0.0 if self.previous is None else math.dist(vector, self.previous)
            self.previous, self.last_t = vector, t
            self.last_vector = vector
            tilt = vector_tilt_deg(*vector)
            if self.zero_vector is None:
                self.zero_vector = vector
                self.u_axis = _unit(vector)
                self.zero_tilt_deg = tilt
            self.inclination_deg = tilt
            if self.u_axis is not None and self.v_axis is not None:
                # Exact single-axis hinge angle (immune to side-to-side roll!)
                self.inclination_delta_deg = planar_hinge_angle_deg(vector, self.u_axis, self.v_axis) * self.up_sign
            else:
                # Before Set Up Direction is clicked: wrap single-axis X-Z pitch difference to (-180..180)
                raw_diff = (tilt - (self.zero_tilt_deg if self.zero_tilt_deg is not None else tilt) + 180.0) % 360.0 - 180.0
                self.inclination_delta_deg = raw_diff * self.up_sign
            self.window.append((r['accel'], change))
            self.samples_seen += 1
            if len(self.window) < MIN_READINGS:
                continue
            accel = sum(a for a, _ in self.window) / len(self.window)
            changes = [c for _, c in self.window][1:] or [0.0]
            self.score = accel + sum(changes) / len(changes)
            wanted = level_of(self.score, self.thresholds)
            if self.state is None:
                self.state, self.since, self.pending = wanted, t, None
            elif wanted == self.state:
                self.pending = None
            elif wanted != self.pending:
                self.pending, self.pending_since = wanted, t
            elif t - self.pending_since >= DWELL - 1e-9:
                self.state, self.since, self.pending = wanted, t, None

    def snapshot(self):
        inc = None if self.inclination_deg is None else round(self.inclination_deg, 1)
        inc_d = None if self.inclination_delta_deg is None else round(self.inclination_delta_deg, 1)
        if self.state is None:
            return {'state': None, 'score': self.score, 'state_seconds': 0.0, 'still_seconds': 0.0,
                    'inclination_deg': inc, 'inclination_delta_deg': inc_d}
        seconds = max(0.0, self.last_t - self.since)
        return {'state': self.state, 'score': None if self.score is None else round(self.score, 1),
                'state_seconds': round(seconds, 1),
                'still_seconds': round(seconds, 1) if self.state == 'still' else 0.0,
                'inclination_deg': inc, 'inclination_delta_deg': inc_d}


class PawprintsControl:
    """Sensor + movement tracker; `snapshot()` goes into Vector's /v1/state as 'pawprints'."""

    def __init__(self, sensor=None, path=None):
        self.sensor = sensor or Pawprints()
        self.path = Path(path) if path else Path(__file__).with_name('pawprints-motion.json')
        self.thresholds = self._load()
        self.tracker = MotionTracker(self.thresholds)
        self.lock = threading.Lock()
        self.window = None
        self.open_curves = None    # set by the app: opens the movement response curves window

    def _load(self):
        try:
            return validate_thresholds(json.loads(self.path.read_text(encoding='utf-8'))['thresholds'])
        except (OSError, ValueError, KeyError, TypeError):
            return DEFAULT_THRESHOLDS

    def set_thresholds(self, values):
        """Validate, use at once and save. Raises ValueError and changes nothing on a bad value."""
        values = validate_thresholds(values)
        self.path.write_text(json.dumps({'thresholds': list(values)}, indent=2), encoding='utf-8')
        with self.lock:
            self.thresholds = self.tracker.thresholds = values
        return values

    def zero_inclination(self):
        with self.lock:
            return self.tracker.zero_inclination()

    def set_up_sign(self, sign):
        with self.lock:
            self.tracker.set_up_sign(sign)

    def calibrate_up_direction(self):
        with self.lock:
            return self.tracker.calibrate_up_direction()

    def snapshot(self):
        sensor = self.sensor.snapshot()
        with self.lock:
            self.tracker.update(self.sensor.recent())
            motion = self.tracker.snapshot() if sensor.get('fresh') else None
        keep = ('status', 'connected', 'fresh', 'battery', 'button', 'presses', 'readings', 'dropped')
        return {'fresh': bool(sensor.get('fresh')), 'motion': motion, 'thresholds': list(self.thresholds),
                'sensor': {k: sensor.get(k) for k in keep}}

    def show(self, parent):
        if self.window is not None and self.window.winfo_exists():
            self.window.lift()
            return
        show_window(self, parent)

    def close(self):
        self.sensor.disconnect()
        if self.sensor.thread:
            self.sensor.thread.join(timeout=3)


def show_window(control, parent):
    import tkinter as tk
    from tkinter import ttk
    win = tk.Toplevel(parent)
    control.window = win
    win.title('Pawprints movement')
    frame = ttk.Frame(win, padding=12)
    frame.pack(fill='both', expand=True)
    row = ttk.Frame(frame)
    row.pack(fill='x')
    ttk.Button(row, text='Connect Pawprints', command=control.sensor.connect).pack(side='left')
    ttk.Button(row, text='Disconnect', command=control.sensor.disconnect).pack(side='left', padx=6)
    status, level, detail = tk.StringVar(), tk.StringVar(), tk.StringVar()
    ttk.Label(frame, textvariable=status).pack(anchor='w', pady=(8, 0))
    ttk.Label(frame, textvariable=level, font=('TkDefaultFont', 14, 'bold')).pack(anchor='w', pady=(8, 0))
    ttk.Label(frame, textvariable=detail).pack(anchor='w')
    bar = ttk.Progressbar(frame, maximum=100, length=320)
    bar.pack(fill='x', pady=(6, 0))
    if control.open_curves is not None:
        ttk.Button(row, text='Movement curves...', command=control.open_curves).pack(side='left', padx=6)
    # Movement levels for where he wears it (2026-12-04): upper score limit of still, shifting and moving.
    levels = ttk.LabelFrame(frame, text='Movement levels (score where each level ends)', padding=8)
    levels.pack(fill='x', pady=(10, 0))
    fields, note = [], tk.StringVar()
    for i, name in enumerate(('Still below', 'Shifting below', 'Moving below')):
        line = ttk.Frame(levels)
        line.pack(fill='x', pady=1)
        ttk.Label(line, text=name, width=16).pack(side='left')
        var = tk.StringVar(value=f'{control.thresholds[i]:g}')
        fields.append(var)

        def nudge(var=var, step=0.5):
            try:
                value = float(var.get()) + step
            except ValueError:
                return
            var.set(f'{max(0.5, min(SCORE_MAX, round(value * 2) / 2)):g}')
        tk.Button(line, text='−', width=3, command=lambda n=nudge: n(step=-0.5)).pack(side='left')
        ttk.Entry(line, textvariable=var, width=7, justify='center').pack(side='left', padx=3)
        tk.Button(line, text='+', width=3, command=nudge).pack(side='left')
    ttk.Label(levels, text='Above "Moving below" is vigorous.', foreground='#666').pack(anchor='w', pady=(4, 0))

    def apply_levels():
        try:
            control.set_thresholds([v.get() for v in fields])
            note.set('Saved')
        except ValueError as exc:
            note.set(str(exc))
    bottom = ttk.Frame(levels)
    bottom.pack(fill='x', pady=(4, 0))
    ttk.Button(bottom, text='Apply levels', command=apply_levels).pack(side='left')
    ttk.Label(bottom, textvariable=note, foreground='#666', wraplength=260).pack(side='left', padx=8)
    ttk.Label(frame, wraplength=360, justify='left', text=(
        'Gwendolyn hears this movement level. Outputs follow it only through Movement curves (off until you '
        'enable them there). Hold the Pawprints button until '
        'its lights alternate white and blue, then click Connect. Close the DG-LAB app connection first.'
    )).pack(anchor='w', pady=(10, 0))

    def refresh():
        if not win.winfo_exists():
            return
        snap = control.snapshot()
        s, m = snap['sensor'], snap['motion']
        battery = '' if s['battery'] is None else f" · battery {s['battery']}"
        status.set(f"{s['status']}{battery}")
        if m and m['state']:
            level.set(m['state'].capitalize())
            detail.set(f"for {m['state_seconds']:.0f} s · score {m['score']:.1f} · button "
                       f"{'down' if s['button'] else 'up'} · presses {s['presses']}")
            bar['value'] = min(100, (m['score'] or 0) / (control.thresholds[-1] * 1.5) * 100)
        else:
            level.set('No movement data')
            detail.set('')
            bar['value'] = 0
        win.after(250, refresh)
    refresh()
