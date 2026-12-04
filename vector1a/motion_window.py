"""Pawprints movement curves window (2026-12-04): Restim volume, Handy stroke and VacuGlide speed tabs,
response curves only, driven by the movement score instead of Civet kPa. Opened from the Pawprints window."""
import tkinter as tk
from tkinter import ttk, messagebox

from .pressure_control import NUMBERS
from .pressure_window import BUTTON, CurveEditor, step_value
from .pawprints_motion import DEFAULT_THRESHOLDS


class MotionCurveEditor(CurveEditor):
    AXIS_TEXT, LOW_NAME, DRIVE_NAME, UNIT, DIGITS = 'averaged movement score', 'Low', 'Movement', '', 1


STEPS = dict(civ_low=.5, civ_high=.5, stroke_average=.5, stroke_hold=1, stroke_recovery=1, stroke_deadband=1,
             stroke_min=5, vol_civ_low=.5, vol_civ_high=.5, vol_average=.5, vol_hold=1, vol_recovery=.5,
             vol_deadband=1, vol_min=5, glide_civ_low=.5, glide_civ_high=.5, glide_average=.5, glide_hold=1,
             glide_recovery=.5, glide_deadband=1, glide_min=5)
SCORE_RANGE = (0, 200)


def rows(prefix, noun):
    low, high = (f'{prefix}civ_low', f'{prefix}civ_high') if prefix else ('civ_low', 'civ_high')
    p = prefix or 'stroke_'
    return [(low, 'Start cutting at score'), (high, f'Lowest {noun.lower()} at score'),
            (f'{p}average', 'Averaging seconds'), (f'{p}hold', 'Hold before recovery seconds'),
            (f'{p}recovery', 'Recovery seconds'), (f'{p}deadband', 'Dead band % of the range'),
            (f'{p}min', f'Minimum {noun.lower()} %')]


def show(control, parent, stop_output):
    window = control.window = tk.Toplevel(parent)
    window.title('Pawprints movement curves')
    box = ttk.Frame(window, padding=16)
    box.pack(fill='both', expand=True)
    status = ttk.Label(box, wraplength=980)
    status.pack(anchor='w', pady=(0, 6))
    paw = getattr(control.sensor, 'pawprints', None)
    levels = tuple(getattr(paw, 'thresholds', DEFAULT_THRESHOLDS))
    ttk.Label(box, wraplength=980, foreground='#444', text=(
        f'Movement score with your levels: 0–{levels[0]:g} still, {levels[0]:g}–{levels[1]:g} shifting, '
        f'{levels[1]:g}–{levels[2]:g} moving, over {levels[2]:g} vigorous (set in the Pawprints window). More '
        'movement can only lower an output. With the Civet also on, both cuts multiply.')).pack(anchor='w', pady=(0, 6))
    entries, editors, note = {}, {}, tk.StringVar()
    pending = {'after': None}
    limits = {key: (lo, hi) for key, lo, hi in NUMBERS}
    for key in ('civ_low', 'civ_high', 'vol_civ_low', 'vol_civ_high', 'glide_civ_low', 'glide_civ_high'):
        limits[key] = SCORE_RANGE

    def current_values():
        values = {k: v.get() for k, v in entries.items()}
        for key, (lo, hi) in limits.items():
            if key in values and not lo <= float(values[key]) <= hi:
                raise ValueError(f'{key} must be from {lo} to {hi}')
        return control.validate({**control.settings, **values,
                                 **{key: editor.curve for key, editor in editors.items()}})

    def live_apply():
        pending['after'] = None
        try:
            control.configure(current_values(), control.enabled, control.stroke_enabled, control.glide_enabled)
            control.save()
            note.set('Applied')
        except Exception as exc:
            note.set(f'Not applied: {exc}')

    def schedule_apply():
        note.set('Applying…')
        if pending['after']: window.after_cancel(pending['after'])
        pending['after'] = window.after(500, live_apply)

    def step(key, direction):
        lo, hi = limits[key]
        entries[key].set(step_value(entries[key].get(), direction * STEPS[key], lo, hi))
        schedule_apply()

    def field(parent, key, label):
        line = ttk.Frame(parent); line.pack(fill='x', pady=1)
        ttk.Label(line, text=label, width=30).pack(side='left', padx=(0, 4))
        entries[key] = tk.StringVar(value=f'{control.settings[key]:g}')
        tk.Button(line, text='−', command=lambda: step(key, -1), **BUTTON).pack(side='left')
        entry = ttk.Entry(line, textvariable=entries[key], width=8, justify='center')
        entry.pack(side='left', padx=3)
        entry.bind('<Return>', lambda e: schedule_apply())
        tk.Button(line, text='+', command=lambda: step(key, 1), **BUTTON).pack(side='left', padx=(0, 18))

    tabs = ttk.Notebook(box); tabs.pack(fill='both', expand=True)
    flags = {}

    def tab(title, flag, enabled, prefix, key, noun, note_text):
        frame = ttk.Frame(tabs, padding=(10, 10)); tabs.add(frame, text=title)
        left = ttk.Frame(frame); left.pack(side='left', fill='y', anchor='n')
        right = ttk.Frame(frame); right.pack(side='left', fill='both', expand=True, padx=(24, 0))
        flags[flag] = tk.BooleanVar(value=enabled)
        ttk.Checkbutton(left, text=f'Enable {title} from movement', variable=flags[flag]).pack(anchor='w', pady=(0, 4))
        for row_key, label in rows(prefix, noun): field(left, row_key, label)
        editors[key] = MotionCurveEditor(right, control, window, key, prefix, f'{title} curve', noun)
        ttk.Label(right, text=note_text, wraplength=620, foreground='#444').pack(anchor='w', pady=(6, 0))

    tab('Restim volume', 'volume', control.enabled, 'vol_', 'vol_curve', 'Volume',
        'Scales Restim volume at the final send, after Gwendolyn\'s level band and together with the Civet.')
    tab('Handy stroke', 'stroke', control.stroke_enabled, '', 'stroke_curve', 'Stroke',
        'Narrows the Handy stroke when he moves. The Handy adds about 1 s of cloud delay.')
    tab('VacuGlide speed', 'glide', control.glide_enabled, 'glide_', 'glide_curve', 'Speed',
        'Scales whatever VacuGlide runs; 0% rests the motor. Updates every 0.5 s plus cloud delay.')

    def apply():
        try:
            values = current_values()
            if control.enabled and not flags['volume'].get(): stop_output()
            control.configure(values, flags['volume'].get(), flags['stroke'].get(), flags['glide'].get())
            control.save()
            note.set('Applied')
        except Exception as exc:
            messagebox.showerror('Pawprints movement curves', str(exc), parent=window)
    bottom = ttk.Frame(box); bottom.pack(fill='x', pady=(8, 0))
    ttk.Button(bottom, text='Apply settings', command=apply).pack(side='left')
    ttk.Label(bottom, textvariable=note, foreground='#666').pack(side='left', padx=8)
    ttk.Label(bottom, text='Curve edits, −/+ and Enter apply at once; Enable boxes need Apply. A stale or '
              'disconnected Pawprints latches volume at zero, stops the Handy and rests VacuGlide: switch them '
              'off and Apply, reconnect, then re-enable.', wraplength=640, foreground='#444').pack(side='left', padx=(12, 0))

    def refresh():
        if not window.winfo_exists(): return
        control.stroke_advance()
        if control.enabled: control.target()
        if control.glide_enabled: control.glide_factor()
        state = control.snapshot(); sensor = state['sensor']
        score = '—' if sensor['pressure_kpa'] is None else f"score {sensor['pressure_kpa']:.1f} ({sensor.get('state')})"
        parts = [f"Restim volume {state['volume_loop']['value']*100:.0f}%" if state['enabled'] else 'Volume off',
                 f"Handy stroke {state['stroke_factor']*100:.0f}%" if state['stroke_enabled'] else 'Stroke off',
                 f"VacuGlide speed {state['glide_factor']*100:.0f}%" if state['glide_enabled'] else 'VacuGlide off']
        status.configure(text=f"Pawprints {sensor['status']} · {score}\n{' · '.join(parts)}\n{state['fault']}")
        for editor in editors.values():
            if editor.drag is None: editor.draw(state)
        window.after(200, refresh)
    refresh()
    window.update_idletasks()
    width, height = max(1020, box.winfo_reqwidth() + 32), max(600, box.winfo_reqheight() + 32)
    window.minsize(width, height)
    window.geometry(f'{width}x{height}')
