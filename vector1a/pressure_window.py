"""Civet pressure control window: Handy stroke and Restim volume tabs, each with
an A/B step mode and a response-curve mode, and a VacuGlide speed tab (curve only)."""
import json
import math
import tkinter as tk
from tkinter import ttk, messagebox

from .pressure_control import NUMBERS
from .spatial_curves_math import evaluate

PLOT, GRID, MUTED, LINE, LINE_PROSTATE = '#121d2c', '#26374c', '#acbed2', '#7ddfcb', '#f8fafc'
SHAPES = {'falling': [[0, 100], [100, 0]],
          'late fall': [[0, 100], [40, 95], [100, 0]],
          'early fall': [[0, 100], [30, 40], [100, 0]],
          'rising': [[0, 0], [100, 100]],
          'early rise': [[0, 0], [30, 60], [100, 100]],
          'late rise': [[0, 0], [60, 15], [100, 100]],
          'step at half': [[0, 100], [45, 100], [55, 0], [100, 0]],
          'flat (off)': [[0, 100], [100, 100]]}
MODE_LABELS = {'ab': 'A/B step (reduce by %)', 'curve': 'Response curve (CivLOW to CivHIGH)'}
# −/+ step per field: the window is often used from a VR controller without a keyboard.
STEPS = dict(lower=.05, upper=.05, reduction=5, response=.05, recovery=.5, stroke_reduction=5,
             stroke_response=.1, stroke_recovery=1, civ_low=.05, civ_high=.05, stroke_average=.5,
             stroke_hold=1, stroke_deadband=1, stroke_min=5,
             vol_civ_low=.05, vol_civ_high=.05, vol_average=.5, vol_hold=1, vol_recovery=.5,
             vol_deadband=1, vol_min=5, civ_delta=.05, vol_civ_delta=.05, stroke_track=10, vol_track=10,
             glide_civ_low=.05, glide_civ_high=.05, glide_average=.5, glide_hold=1, glide_recovery=.5,
             glide_deadband=1, glide_min=5, glide_civ_delta=.05, glide_track=10,
             mb_speed_civ_low=.05, mb_speed_civ_high=.05, mb_speed_average=.5, mb_speed_hold=1,
             mb_speed_recovery=.5, mb_speed_deadband=1, mb_speed_min=5, mb_speed_civ_delta=.05, mb_speed_track=10,
             mb_twirl_civ_low=.05, mb_twirl_civ_high=.05, mb_twirl_average=.5, mb_twirl_hold=1,
             mb_twirl_recovery=.5, mb_twirl_deadband=1, mb_twirl_min=5, mb_twirl_civ_delta=.05, mb_twirl_track=10)
# CivHIGH is entered as kPa above CivLOW (so it moves with a tracked baseline);
# it is stored as civ_high = civ_low + delta.
DELTAS = {'civ_delta': ('civ_low', 'civ_high'), 'vol_civ_delta': ('vol_civ_low', 'vol_civ_high'),
          'glide_civ_delta': ('glide_civ_low', 'glide_civ_high'),
          'mb_speed_civ_delta': ('mb_speed_civ_low', 'mb_speed_civ_high'),
          'mb_twirl_civ_delta': ('mb_twirl_civ_low', 'mb_twirl_civ_high')}
LOOPS = {'': 'stroke_loop', 'vol_': 'volume_loop', 'glide_': 'glide_loop',
         'mb_speed_': 'mb_speed_loop', 'mb_twirl_': 'mb_twirl_loop'}
DELTA_RANGE = (.05, 5.)
BUTTON = dict(font=('Segoe UI', 11, 'bold'), width=3, pady=0, repeatdelay=450, repeatinterval=90)


def step_value(text, step, lo, hi):
    """Text after one −/+ press, snapped to the step and kept inside the field's range."""
    try:
        value = float(text)
    except ValueError:
        value = lo if step > 0 else hi
    value = round((value + step) / abs(step)) * abs(step)
    value = max(lo, min(hi, value))
    decimals = max(0, -math.floor(math.log10(abs(step)) + 1e-9)) if abs(step) < 1 else 0
    return f'{value:.{decimals}f}'


def nice_ticks(lo, hi, most=6):
    """Round kPa values for the pressure axis between lo and hi."""
    span = hi - lo
    for step in (.01, .02, .025, .05, .1, .2, .25, .5, 1, 2, 2.5, 5, 10, 20, 25, 50, 100):
        if span / step <= most - 1:
            break
    first = math.ceil(lo / step - 1e-9) * step
    ticks, value = [], first
    while value <= hi + 1e-9:
        ticks.append(round(value, 6))
        value += step
    return ticks


class CurveEditor:
    """Drawn response curve for one output (stroke or volume), with live markers."""
    # Labels (the Pawprints curves window, 2026-12-04, uses movement-score wording).
    AXIS_TEXT, LOW_NAME, DRIVE_NAME, UNIT, DIGITS = 'averaged pressure, kPa', 'CivLOW', 'Averaged', ' kPa', 2
    def __init__(self, parent, control, window, key, prefix, title, noun,
                 secondary_key=None, secondary_loop=None, secondary_label='Prostate', primary_label='Primary'):
        self.control, self.window, self.key, self.noun = control, window, key, noun
        self.primary_key, self.secondary_key = key, secondary_key
        self.primary_loop = LOOPS[prefix]
        self.secondary_loop = secondary_loop
        self.primary_label, self.secondary_label = primary_label, secondary_label
        self.active_series = 'primary'
        self.low_key, self.high_key = f'{prefix}civ_low', f'{prefix}civ_high'
        self.min_key = f'{prefix}min' if prefix else 'stroke_min'
        self.loop_name = self.primary_loop
        self.curves = {'primary': json.loads(json.dumps(control.settings[key]))}
        if secondary_key:
            self.curves['secondary'] = json.loads(json.dumps(control.settings[secondary_key]))
        self.curve = self.curves['primary']
        self.drag = None
        head = ttk.Frame(parent); head.pack(fill='x')
        ttk.Label(head, text=title, font=('Segoe UI', 10, 'bold')).pack(side='left')
        self._series_btns = {}
        if secondary_key:
            btn_box = ttk.Frame(head); btn_box.pack(side='left', padx=(12, 0))
            for s_key, s_label, s_col in (('primary', primary_label, LINE), ('secondary', secondary_label, LINE_PROSTATE)):
                b = tk.Button(btn_box, text=s_label, font=('Segoe UI', 9, 'bold'), padx=8, pady=1,
                              relief='sunken' if s_key == 'primary' else 'raised',
                              bg='#1e3448' if s_key == 'primary' else '#e2e8f0',
                              fg=s_col if s_key == 'primary' else '#1e293b',
                              command=lambda sk=s_key: self.select_series(sk))
                b.pack(side='left', padx=(0, 4))
                self._series_btns[s_key] = b
        self.interpolation = tk.StringVar(value=self.curve['interpolation'])
        menu = ttk.Combobox(head, textvariable=self.interpolation, values=('linear', 'smooth'),
                            state='readonly', width=8)
        menu.pack(side='right')
        self.shape = tk.StringVar(value='Shape...')
        shapes = ttk.Combobox(head, textvariable=self.shape, values=tuple(SHAPES), state='readonly', width=12)
        shapes.pack(side='right', padx=6)
        ttk.Label(parent, text='Double-click to add a point  |  Drag to reshape  |  Right-click a point to remove',
                  foreground='#666').pack(anchor='w', pady=(2, 4))
        canvas = self.canvas = tk.Canvas(parent, width=440, height=300, bg=PLOT, highlightthickness=0)
        canvas.pack(fill='both', expand=True)
        self.readout = ttk.Label(parent, text='', foreground='#666')
        self.readout.pack(anchor='w', pady=(4, 0))
        shapes.bind('<<ComboboxSelected>>', self.change_shape)
        menu.bind('<<ComboboxSelected>>', self.change_interpolation)
        canvas.bind('<ButtonPress-1>', lambda e: setattr(self, 'drag', self.closest(e)))
        canvas.bind('<B1-Motion>', self.move)
        canvas.bind('<ButtonRelease-1>', self.release)
        canvas.bind('<Double-Button-1>', self.add)
        canvas.bind('<Button-3>', self.remove)
        canvas.bind('<Configure>', lambda e: self.draw())

    def select_series(self, series):
        if series not in self.curves: return
        self.active_series = series
        self.key = self.primary_key if series == 'primary' else self.secondary_key
        self.curve = self.curves[series]
        self.interpolation.set(self.curve['interpolation'])
        for s_key, btn in self._series_btns.items():
            active = (s_key == series)
            col = LINE if s_key == 'primary' else LINE_PROSTATE
            btn.configure(relief='sunken' if active else 'raised',
                          bg='#1e3448' if active else '#e2e8f0',
                          fg=col if active else '#1e293b')
        self.draw()

    def all_curves(self):
        out = {self.primary_key: self.curves['primary']}
        if self.secondary_key:
            out[self.secondary_key] = self.curves['secondary']
        return out

    def coords(self, x, y):
        w, h = max(200, self.canvas.winfo_width()), max(150, self.canvas.winfo_height())
        return 46 + x * (w - 62) / 100, 26 + (100 - y) * (h - 62) / 100

    def data(self, event):
        w, h = max(200, self.canvas.winfo_width()), max(150, self.canvas.winfo_height())
        return (max(0, min(100, (event.x - 46) * 100 / (w - 62))),
                max(0, min(100, 100 - (event.y - 26) * 100 / (h - 62))))

    def floor(self, series=None):
        which = self.active_series if series is None else series
        if which == 'secondary':
            return 0.0
        return self.control.settings[self.min_key]

    def closest(self, event):
        floor = self.floor()
        best = min((math.hypot(event.x - self.coords(x, floor + (100 - floor) * y / 100)[0],
                               event.y - self.coords(x, floor + (100 - floor) * y / 100)[1]), i)
                   for i, (x, y) in enumerate(self.curve['points']))
        return best[1] if best[0] <= 12 else None

    def commit(self):
        try:
            self.control.set_curve(self.key, self.curve)
        except (ValueError, OSError) as exc:
            messagebox.showerror('Pressure control', str(exc), parent=self.window)
        self.draw()

    def release(self, event):
        if self.drag is not None: self.commit()
        self.drag = None

    def unscale(self, y):
        floor = self.floor()
        return max(0, min(100, (y - floor) * 100 / (100 - floor))) if floor < 100 else 100

    def move(self, event):
        index, points = self.drag, self.curve['points']
        if index is None: return
        x, y = self.data(event)
        x = points[index][0] if index in (0, len(points) - 1) else \
            max(points[index - 1][0] + .1, min(points[index + 1][0] - .1, x))
        points[index] = [round(x, 2), round(self.unscale(y), 2)]
        self.draw()

    def add(self, event):
        if self.closest(event) is not None: return
        x, y = self.data(event)
        x, y = round(x, 2), round(self.unscale(y), 2)
        points = self.curve['points']
        if len(points) >= 24 or any(abs(x - p[0]) < .1 for p in points): return
        points.append([x, y]); points.sort(key=lambda p: p[0])
        self.commit()

    def remove(self, event):
        index, points = self.closest(event), self.curve['points']
        if index is not None and index not in (0, len(points) - 1):
            del points[index]
            self.commit()

    def change_shape(self, event=None):
        self.curve = dict(points=[p[:] for p in SHAPES[self.shape.get()]], interpolation=self.interpolation.get())
        self.curves[self.active_series] = self.curve
        self.shape.set('Shape...')
        self.commit()

    def change_interpolation(self, event=None):
        self.curve['interpolation'] = self.interpolation.get()
        self.commit()

    def draw(self, state=None):
        canvas = self.canvas
        if not canvas.winfo_exists() or self.drag is not None and state is not None: return
        settings = self.control.settings
        if self.drag is None:
            self.curves['primary'] = json.loads(json.dumps(settings[self.primary_key]))
            if self.secondary_key:
                self.curves['secondary'] = json.loads(json.dumps(settings[self.secondary_key]))
            self.curve = self.curves[self.active_series]
            self.interpolation.set(self.curve['interpolation'])
        canvas.delete('all')
        left_x, top = self.coords(0, 100); right_x, bottom = self.coords(100, 0)
        state = state or self.control.snapshot()
        loop = state[self.loop_name]
        lo, hi = settings[self.low_key], settings[self.high_key]
        if loop.get('low_kpa') is not None: lo, hi = loop['low_kpa'], loop['high_kpa']
        for tick in (0, 25, 50, 75, 100):
            y = self.coords(0, tick)[1]
            canvas.create_line(left_x, y, right_x, y, fill=GRID)
            canvas.create_text(left_x - 6, y, text=str(tick), anchor='e', fill=MUTED, font=('Segoe UI', 8))
        for kpa in nice_ticks(lo, hi):
            x = self.coords((kpa - lo) / (hi - lo) * 100, 0)[0]
            canvas.create_line(x, top, x, bottom, fill=GRID)
            canvas.create_text(x, bottom + 11, text=f'{kpa:g}', fill=MUTED, font=('Segoe UI', 8))
        canvas.create_text(right_x, bottom + 26, text=self.AXIS_TEXT, anchor='e', fill=MUTED,
                           font=('Segoe UI', 8))
        canvas.create_text(left_x - 30, top - 14, text=f'{self.noun.lower()} %', anchor='w', fill=MUTED,
                           font=('Segoe UI', 8))
        # Draw inactive reference curve first (if dual-curve graph), then active editable curve on top.
        if self.secondary_key:
            other = 'secondary' if self.active_series == 'primary' else 'primary'
            o_floor = self.floor(other)
            o_col = LINE if other == 'primary' else LINE_PROSTATE
            o_curve = self.curves[other]
            o_line = [v for i in range(201) for v in self.coords(i / 2, o_floor + (100 - o_floor) * evaluate(o_curve, i / 200))]
            canvas.create_line(*o_line, fill=o_col, width=2, dash=(5, 3))
            for ox, oy in o_curve['points']:
                px, py = self.coords(ox, o_floor + (100 - o_floor) * oy / 100)
                canvas.create_oval(px - 3, py - 3, px + 3, py + 3, fill=o_col, outline=PLOT, width=1)
        floor = self.floor()
        active_col = LINE if self.active_series == 'primary' else LINE_PROSTATE
        line = [v for i in range(201) for v in self.coords(i / 2, floor + (100 - floor) * evaluate(self.curve, i / 200))]
        canvas.create_line(*line, fill=active_col, width=2.5)
        if self.floor('primary') > 0:
            y = self.coords(0, self.floor('primary'))[1]
            canvas.create_line(left_x, y, right_x, y, fill='#61778f', dash=(4, 3))
        for x, y in self.curve['points']:
            px, py = self.coords(x, floor + (100 - floor) * y / 100)
            canvas.create_oval(px - 5, py - 5, px + 5, py + 5, fill=active_col, outline=PLOT, width=2)
        sec_loop = state.get(self.secondary_loop) if self.secondary_loop else None
        if sec_loop and sec_loop.get('average_kpa') is not None:
            sd = sec_loop['drive']
            sx, sy = self.coords(sd * 100, sec_loop['curve_target'] * 100)
            canvas.create_oval(sx - 7, sy - 7, sx + 7, sy + 7, outline='#fbbf24', width=2)
            sx, sy = self.coords(sd * 100, sec_loop['value'] * 100)
            canvas.create_oval(sx - 4, sy - 4, sx + 4, sy + 4, fill='#fbbf24', outline='white')
        if loop['average_kpa'] is not None or (sec_loop and sec_loop.get('average_kpa') is not None):
            show_loop = loop if loop['average_kpa'] is not None else sec_loop
            if loop['average_kpa'] is not None:
                drive = loop['drive']
                x, y = self.coords(drive * 100, loop['curve_target'] * 100)
                canvas.create_oval(x - 8, y - 8, x + 8, y + 8, outline='white', width=2)       # curve now
                x, y = self.coords(drive * 100, loop['value'] * 100)
                canvas.create_oval(x - 4, y - 4, x + 4, y + 4, fill='#ef97b9', outline='white')  # being sent
            phase = 'steady'
            if show_loop['decaying']:
                left_s = show_loop['hold_left'] or 0
                phase = f'holding {left_s:.1f} s' if left_s > 0 else 'recovering'
            d = self.DIGITS
            base = f"{self.LOW_NAME} {lo:.{d}f} (tracking)  |  " if show_loop.get('tracking') else ''
            extra = ''
            if sec_loop and sec_loop.get('average_kpa') is not None:
                extra = f"  |  {self.secondary_label} {sec_loop['value']*100:.0f}%"
            pri_txt = f"{self.noun} {loop['value']*100:.0f}%" if loop['average_kpa'] is not None else f"{self.noun} off"
            self.readout.configure(text=f"{base}{self.DRIVE_NAME} {show_loop['average_kpa']:.{d}f}{self.UNIT}  |  "
                                        f"Curve {show_loop['curve_target']*100:.0f}%"
                                        f"  |  {pri_txt}{extra}  |  {phase}")
        else:
            self.readout.configure(text=f'White ring: curve at {self.AXIS_TEXT.split(",")[0]}. Pink dot: {self.noun.lower()} '
                                        'being sent (amber dot: Prostate when enabled).')


def show(control, parent, stop_output):
    window = control.window = tk.Toplevel(parent)
    window.title('Civet pressure control')
    box = ttk.Frame(window, padding=16)
    box.pack(fill='both', expand=True)
    row = ttk.Frame(box); row.pack(fill='x')
    ttk.Button(row, text='Connect Civet', command=control.sensor.connect).pack(side='left')

    def disconnect():
        if control.active: stop_output()
        control.sensor.disconnect()
    ttk.Button(row, text='Disconnect', command=disconnect).pack(side='left', padx=8)
    status = ttk.Label(box, wraplength=980); status.pack(anchor='w', pady=(10, 4))
    entries = {}
    note = tk.StringVar()
    pending = {'after': None}
    limits = {key: (lo, hi) for key, lo, hi in NUMBERS}
    limits.update({key: DELTA_RANGE for key in DELTAS})
    editors = {}

    def current_values(stroke_mode, volume_mode):
        values = {k: v.get() for k, v in entries.items() if k not in DELTAS}
        for key, (low, high) in DELTAS.items():
            delta = float(entries[key].get())
            if not DELTA_RANGE[0] <= delta <= DELTA_RANGE[1]:
                raise ValueError(f'CivHIGH must be {DELTA_RANGE[0]:g} to {DELTA_RANGE[1]:g} kPa above CivLOW')
            values[high] = round(float(values[low]) + delta, 4)
        curve_map = {}
        for editor in editors.values():
            curve_map.update(editor.all_curves())
        return control.validate({**values,
                                 'stroke_mode': stroke_mode, 'volume_mode': volume_mode,
                                 **curve_map})

    def live_apply():
        """Apply the numeric fields without changing modes or what is enabled (−/+ and Enter)."""
        pending['after'] = None
        try:
            values = current_values(control.settings['stroke_mode'], control.settings['volume_mode'])
            control.configure(values, control.enabled, control.stroke_enabled)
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

    def field(parent, key, label, width=30):
        line = ttk.Frame(parent)
        if width: line.pack(fill='x', pady=1)
        else: line.pack(side='left', pady=1)   # inline, for the shared A/B row
        ttk.Label(line, text=label, **({'width': width} if width else {})).pack(side='left', padx=(0, 4))
        if key in DELTAS:
            low, high = DELTAS[key]
            value = round(control.settings[high] - control.settings[low], 4)
        else:
            value = control.settings[key]
        entries[key] = tk.StringVar(value=f'{value:g}')
        tk.Button(line, text='−', command=lambda: step(key, -1), **BUTTON).pack(side='left')
        entry = ttk.Entry(line, textvariable=entries[key], width=8, justify='center')
        entry.pack(side='left', padx=3)
        entry.bind('<Return>', lambda e: schedule_apply())
        tk.Button(line, text='+', command=lambda: step(key, 1), **BUTTON).pack(side='left', padx=(0, 18))

    def fields(parent, rows):
        for key, label in rows: field(parent, key, label)

    def heading(parent, text):
        ttk.Label(parent, text=text, foreground='#666').pack(anchor='w', pady=(6, 0))

    # Handy stroke range mirror: same HandyControl as the Handy window's slider.
    handy = getattr(control, 'handy_control', None)
    range_text = tk.StringVar()
    if handy is not None:
        from .handy_panel import RangeControl, configure_range_handle
        low_var, high_var = tk.DoubleVar(value=handy.low), tk.DoubleVar(value=handy.high)

        def range_changed(handle):
            value = (low_var if handle == 'low' else high_var).get()
            try:
                configure_range_handle(handy, handle, value)
            except (ValueError, TypeError) as exc:
                messagebox.showerror('Handy stroke range', str(exc), parent=window)

        def nudge(handle, delta):
            mirror.handle = handle
            mirror.apply((low_var if handle == 'low' else high_var).get() + delta)

        line = ttk.Frame(box); line.pack(fill='x', pady=(0, 4))
        ttk.Label(line, text='Handy stroke range', width=18).pack(side='left')
        for text, args in (('−', ('low', -1)), ('+', ('low', 1))):
            tk.Button(line, text=text, command=lambda a=args: nudge(*a), **BUTTON).pack(side='left', padx=1)
        mirror = RangeControl(line, low_var, high_var, range_changed)
        mirror.pack(side='left', fill='x', expand=True, padx=6)
        for text, args in (('−', ('high', -1)), ('+', ('high', 1))):
            tk.Button(line, text=text, command=lambda a=args: nudge(*a), **BUTTON).pack(side='left', padx=1)
        ttk.Label(line, textvariable=range_text, width=22, anchor='e').pack(side='left', padx=(8, 0))

    shared = ttk.Frame(box); shared.pack(fill='x', pady=(2, 6))
    ttk.Label(shared, text='A/B thresholds (both A/B modes)', width=30).pack(side='left')
    field(shared, 'lower', 'A · restore at kPa', width=0)
    field(shared, 'upper', 'B · reduce at kPa', width=0)

    tabs = ttk.Notebook(box); tabs.pack(fill='both', expand=True)
    style = ttk.Style(window)
    style.configure('Civet.TNotebook.Tab', padding=(18, 6), font=('Segoe UI', 10, 'bold'))
    tabs.configure(style='Civet.TNotebook')

    def tab(title):
        frame = ttk.Frame(tabs, padding=(10, 10)); tabs.add(frame, text=title)
        left = ttk.Frame(frame); left.pack(side='left', fill='y', anchor='n')
        right = ttk.Frame(frame); right.pack(side='left', fill='both', expand=True, padx=(24, 0))
        return left, right

    # --- Handy stroke tab ---
    left, right = tab('Handy stroke')
    stroke = tk.BooleanVar(value=control.stroke_enabled)
    ttk.Checkbutton(left, text='Enable Handy stroke control', variable=stroke).pack(anchor='w', pady=(0, 4))
    stroke_mode = tk.StringVar(value=control.settings['stroke_mode'])
    for value, label in MODE_LABELS.items():
        ttk.Radiobutton(left, text=label, value=value, variable=stroke_mode).pack(anchor='w')
    heading(left, 'A/B step')
    fields(left, [('stroke_reduction', 'Reduce stroke length by %'), ('stroke_response', 'Stroke response seconds')])
    heading(left, 'Both modes')
    fields(left, [('stroke_recovery', 'Stroke recovery seconds')])
    heading(left, 'Response curve')
    fields(left, [('civ_low', 'CivLOW kPa (start set point)'), ('civ_delta', 'CivHIGH, kPa above CivLOW'),
                  ('stroke_track', 'CivLOW tracking s (0 = fixed)'),
                  ('stroke_average', 'Pressure averaging seconds'), ('stroke_hold', 'Hold before recovery seconds'),
                  ('stroke_deadband', 'Dead band % of CivLOW–HIGH'), ('stroke_min', 'Minimum stroke %')])
    editors['stroke_curve'] = CurveEditor(right, control, window, 'stroke_curve', '', 'Stroke response curve', 'Stroke')
    ttk.Label(right, text='Rising pressure narrows the stroke at once; when pressure falls past the dead band it holds, '
              'then recovers. The Handy adds about 1 s of cloud delay.', wraplength=620,
              foreground='#444').pack(anchor='w', pady=(6, 0))

    # --- Restim volume tab ---
    left, right = tab('Restim volume')
    enabled = tk.BooleanVar(value=control.enabled)
    ttk.Checkbutton(left, text='Enable Restim volume control (Primary)', variable=enabled).pack(anchor='w', pady=(0, 2))
    prostate_vol = tk.BooleanVar(value=control.prostate_vol_enabled)
    ttk.Checkbutton(left, text='Enable Prostate volume curve (independent)', variable=prostate_vol).pack(anchor='w', pady=(0, 4))
    volume_mode = tk.StringVar(value=control.settings['volume_mode'])
    for value, label in MODE_LABELS.items():
        ttk.Radiobutton(left, text=label, value=value, variable=volume_mode).pack(anchor='w')
    heading(left, 'A/B step')
    fields(left, [('reduction', 'Reduce volume by %'), ('response', 'Response seconds'),
                  ('recovery', 'Recovery seconds')])
    heading(left, 'Response curve')
    fields(left, [('vol_civ_low', 'CivLOW kPa (start set point)'), ('vol_civ_delta', 'CivHIGH, kPa above CivLOW'),
                  ('vol_track', 'CivLOW tracking s (0 = fixed)'),
                  ('vol_average', 'Pressure averaging seconds'), ('vol_hold', 'Hold before recovery seconds'),
                  ('vol_recovery', 'Recovery seconds'), ('vol_deadband', 'Dead band % of CivLOW–HIGH'),
                  ('vol_min', 'Minimum volume %')])
    editors['vol_curve'] = CurveEditor(right, control, window, 'vol_curve', 'vol_', 'Volume response curve', 'Primary',
                                       secondary_key='prostate_vol_curve', secondary_loop='prostate_vol_loop',
                                       secondary_label='Prostate', primary_label='Primary')
    preset_row = ttk.Frame(right); preset_row.pack(fill='x', pady=(6, 2))
    ttk.Label(preset_row, text='Biofeedback presets:', foreground='#555').pack(side='left', padx=(0, 6))
    def _apply_civet_preset(mode_key):
        try:
            chosen = control.set_volume_preset(mode_key)
            ed = editors['vol_curve']
            ed.curves['primary'] = json.loads(json.dumps(control.settings['vol_curve']))
            ed.curves['secondary'] = json.loads(json.dumps(control.settings['prostate_vol_curve']))
            ed.curve = ed.curves[ed.active_series]
            ed.interpolation.set(ed.curve['interpolation'])
            if 'vol_min' in entries:
                entries['vol_min'].set(f"{control.settings['vol_min']:g}")
            if 'vol_civ_low' in entries:
                entries['vol_civ_low'].set(f"{control.settings['vol_civ_low']:g}")
            volume_mode.set('curve')
            ed.draw()
            note.set(f'Civet preset: {chosen} (CivLOW={control.settings["vol_civ_low"]:.2f})')
        except Exception as exc:
            note.set(f'Preset error: {exc}')
    preset_btns = {}
    for m_key, m_lbl in (('escalate', 'Escalate (90→100)'), ('neutral', 'Neutral (90)'),
                         ('deescalate', 'De-escalate (90→80)'), ('denial', 'Denial (Pri↓ / Pro↑)')):
        b = tk.Button(preset_row, text=m_lbl, font=('Segoe UI', 9, 'bold'), padx=8, pady=2,
                      relief='raised', bg='#e2e8f0', fg='#1e293b',
                      command=lambda k=m_key: _apply_civet_preset(k))
        b.pack(side='left', padx=(0, 4))
        preset_btns[m_key] = b
    auto_row = ttk.Frame(right); auto_row.pack(fill='x', pady=(2, 4))
    auto_mode_var = tk.BooleanVar(value=control.auto_civet_mode)
    denial_arc_var = tk.BooleanVar(value=control.auto_civet_denial_arc)
    auto_status_var = tk.StringVar(value='')
    def _sync_auto_civet():
        control.set_auto_mode(enabled=auto_mode_var.get(), denial_arc=denial_arc_var.get())
        note.set(f"Auto Civet {'ON' if auto_mode_var.get() else 'OFF'} · {'Denial arc' if denial_arc_var.get() else 'Escalate arc'}")
    ttk.Checkbutton(auto_row, text='Auto Civet Mode (20 s trend)', variable=auto_mode_var, command=_sync_auto_civet).pack(side='left', padx=(0, 12))
    ttk.Checkbutton(auto_row, text='Denial Arc (else hold Escalate)', variable=denial_arc_var, command=_sync_auto_civet).pack(side='left', padx=(0, 10))
    ttk.Label(auto_row, textvariable=auto_status_var, foreground='#0f766e').pack(side='left')
    ttk.Label(right, text='Scales Restim volume at the final send (no cloud delay); cuts ramp over one audio block. '
              'Applied after Gwendolyn\'s level band, so Civet always has the last word.', wraplength=620,
              foreground='#444').pack(anchor='w', pady=(6, 0))

    # --- VacuGlide speed tab (2026-12-04): curve only ---
    left, right = tab('VacuGlide speed')
    glide = tk.BooleanVar(value=control.glide_enabled)
    ttk.Checkbutton(left, text='Enable VacuGlide speed control', variable=glide).pack(anchor='w', pady=(0, 4))
    heading(left, 'Response curve')
    fields(left, [('glide_civ_low', 'CivLOW kPa (start set point)'), ('glide_civ_delta', 'CivHIGH, kPa above CivLOW'),
                  ('glide_track', 'CivLOW tracking s (0 = fixed)'),
                  ('glide_average', 'Pressure averaging seconds'), ('glide_hold', 'Hold before recovery seconds'),
                  ('glide_recovery', 'Recovery seconds'), ('glide_deadband', 'Dead band % of CivLOW–HIGH'),
                  ('glide_min', 'Minimum speed %')])
    editors['glide_curve'] = CurveEditor(right, control, window, 'glide_curve', 'glide_', 'VacuGlide speed curve',
                                         'Speed')
    ttk.Label(right, text='Scales whatever VacuGlide runs (script, Funscript, blend or speed slider, under the trim): '
              '100% leaves it alone, 0% rests the motor. Rising pressure cuts at once; falling pressure holds, then '
              'recovers. Updates go out every 0.5 s plus cloud delay, so it suits slow swings.', wraplength=620,
              foreground='#444').pack(anchor='w', pady=(6, 0))

    # --- Motorbunny / Wand Speed & Twirl tabs (positive gain: instant rise, slow decay) ---
    bunny = getattr(control, 'motorbunny_control', None)
    mb_speed = tk.BooleanVar(value=control.mb_speed_enabled)
    mb_twirl = tk.BooleanVar(value=control.mb_twirl_enabled)
    mb_mirrors = {}
    for axis, tab_title, prefix, en_var, noun, desc in (
        ('speed', 'Bunny Speed', 'mb_speed_', mb_speed, 'Speed',
         'Positive gain: rising pressure increases Speed at once inside the set Speed range; falling pressure holds, then decays slowly.'),
        ('twirl', 'Bunny Twirl', 'mb_twirl_', mb_twirl, 'Twirl',
         'Positive gain: rising pressure increases Twirl speed at once inside the set Twirl range; falling pressure holds, then decays slowly.'),
    ):
        left, right = tab(tab_title)
        ttk.Checkbutton(left, text=f'Enable Civet {noun} control', variable=en_var).pack(anchor='w', pady=(0, 4))
        if bunny is not None:
            from .handy_panel import RangeControl
            lo_i, hi_i = bunny.range_bounds(axis)
            r_low, r_high = tk.DoubleVar(value=lo_i), tk.DoubleVar(value=hi_i)
            r_text = tk.StringVar(value=f'{lo_i:.0f}–{hi_i:.0f}%')

            def _mb_range_changed(_handle, ax=axis, lv=r_low, hv=r_high):
                lo_v, hi_v = sorted((lv.get(), hv.get()))
                bunny.set_range_bounds(ax, lo_v, hi_v)

            def _mb_nudge(handle, delta, ax=axis):
                m_ctl, lv, hv, _rt = mb_mirrors[ax]
                m_ctl.handle = handle
                m_ctl.apply((lv if handle == 'low' else hv).get() + delta)

            r_line = ttk.Frame(left); r_line.pack(fill='x', pady=(2, 6))
            ttk.Label(r_line, text=f'{noun} range').pack(side='left')
            ttk.Label(r_line, textvariable=r_text, width=10, anchor='e').pack(side='right')
            r_bar = ttk.Frame(left); r_bar.pack(fill='x', pady=(0, 6))
            for txt, hnd, dl in (('−', 'low', -2), ('+', 'low', 2)):
                tk.Button(r_bar, text=txt, command=lambda h=hnd, d=dl: _mb_nudge(h, d), **BUTTON).pack(side='left', padx=1)
            rc = RangeControl(r_bar, r_low, r_high, _mb_range_changed)
            rc.pack(side='left', fill='x', expand=True, padx=4)
            for txt, hnd, dl in (('−', 'high', -2), ('+', 'high', 2)):
                tk.Button(r_bar, text=txt, command=lambda h=hnd, d=dl: _mb_nudge(h, d), **BUTTON).pack(side='left', padx=1)
            mb_mirrors[axis] = (rc, r_low, r_high, r_text)

        heading(left, 'Response curve (positive gain)')
        fields(left, [(f'{prefix}civ_low', 'CivLOW kPa (start set point)'), (f'{prefix}civ_delta', 'CivHIGH, kPa above CivLOW'),
                      (f'{prefix}track', 'CivLOW tracking s (0 = fixed)'),
                      (f'{prefix}average', 'Pressure averaging seconds'), (f'{prefix}hold', 'Hold before decay seconds'),
                      (f'{prefix}recovery', 'Slow decay seconds'), (f'{prefix}deadband', 'Dead band % of CivLOW–HIGH'),
                      (f'{prefix}min', f'Minimum {noun.lower()} factor %')])
        editors[f'{prefix}curve'] = CurveEditor(right, control, window, f'{prefix}curve', prefix, f'Motorbunny {noun} curve', noun)
        ttk.Label(right, text=desc, wraplength=620, foreground='#444').pack(anchor='w', pady=(6, 0))

    def apply():
        try:
            values = current_values(stroke_mode.get(), volume_mode.get())
            if control.enabled and not enabled.get(): stop_output()
            control.configure(values, enabled.get(), stroke.get(), glide.get(), mb_speed.get(), mb_twirl.get(),
                              prostate_vol_enabled=prostate_vol.get())
            control.save()
            note.set('Applied')
        except Exception as exc:
            messagebox.showerror('Pressure control', str(exc), parent=window)
    bottom = ttk.Frame(box); bottom.pack(fill='x', pady=(8, 0))
    ttk.Button(bottom, text='Apply settings', command=apply).pack(side='left')
    ttk.Label(bottom, textvariable=note, foreground='#666').pack(side='left', padx=8)
    ttk.Label(bottom, text='Curve edits, −/+ and Enter apply at once (hold a button to repeat); modes and Enable '
              'boxes need Apply. Stale readings latch volume at zero, stop the Handy and rest VacuGlide: switch '
              'them off and Apply, reconnect, then re-enable.', wraplength=640, foreground='#444').pack(side='left', padx=(12, 0))

    def mode_name(mode):
        return MODE_LABELS[mode].split(' (')[0]

    # Restore last active tab and remember tab switches across sessions
    try:
        saved_tab = int(getattr(control, 'last_tab', 0))
        if 0 <= saved_tab < tabs.index('end'):
            tabs.select(saved_tab)
    except Exception:
        pass

    def _on_tab_changed(_e=None):
        try:
            control.last_tab = int(tabs.index(tabs.select()))
            control.save()
        except Exception:
            pass

    tabs.bind('<<NotebookTabChanged>>', _on_tab_changed)

    def refresh():
        if not window.winfo_exists(): return
        control.stroke_advance()
        if control.enabled: control.target()   # keeps the volume loop live while Restim is idle
        if control.prostate_vol_enabled: control.prostate_factor()
        if control.glide_enabled: control.glide_factor()   # and the VacuGlide loop while it is idle
        if control.mb_speed_enabled: control.mb_speed_factor()
        if control.mb_twirl_enabled: control.mb_twirl_factor()
        state = control.snapshot(); sensor = state['sensor']
        pressure = '—' if sensor['pressure_kpa'] is None else f"{sensor['pressure_kpa']:.2f} kPa"
        settings = state['settings']
        factor = state['volume_loop']['value'] if settings['volume_mode'] == 'curve' else state['volume_factor']
        volume = (f"Primary volume {factor*100:.0f}% ({mode_name(settings['volume_mode'])})"
                  if state['enabled'] else 'Primary volume off')
        if state.get('prostate_vol_enabled'):
            volume += f" · Prostate volume {state['prostate_vol_factor']*100:.0f}%"
        stroke_text = (f"Handy stroke length {state['stroke_factor']*100:.0f}% ({mode_name(settings['stroke_mode'])})"
                       if state['stroke_enabled'] else 'Stroke control off')
        glide_text = (f"VacuGlide speed {state['glide_factor']*100:.0f}% (Response curve)"
                      if state['glide_enabled'] else 'VacuGlide control off')
        mb_parts = []
        if state.get('mb_speed_enabled'):
            mb_parts.append(f"Bunny Speed {state['mb_speed_factor']*100:.0f}%")
        if state.get('mb_twirl_enabled'):
            mb_parts.append(f"Bunny Twirl {state['mb_twirl_factor']*100:.0f}%")
        mb_text = (' · ' + ' · '.join(mb_parts)) if mb_parts else ''
        ab = 'OFF' if not (state['enabled'] or state['stroke_enabled']) else ('REDUCED' if state['reduced'] else 'NORMAL')
        status.configure(text=f"{sensor['status']} · {pressure} · A/B {ab}\n{volume} · {stroke_text} · {glide_text}{mb_text}\n{state['fault']}")
        for editor in editors.values():
            if editor.drag is None: editor.draw(state)
        active_cm = str(state.get('civet_mode') or 'custom')
        for m_key, btn in preset_btns.items():
            is_act = (m_key == active_cm)
            btn.configure(relief='sunken' if is_act else 'raised',
                          bg='#0f4c5c' if is_act else '#e2e8f0',
                          fg='#7ddfcb' if is_act else '#1e293b')
        if state.get('auto_civet_mode'):
            tr = state.get('trend_20s') or 'stable'
            a20 = state.get('avg_20s')
            a20_txt = f' · 20s avg {a20:.2f} kPa' if a20 is not None else ''
            auto_status_var.set(f'Active: {active_cm.upper()} · trend: {tr}{a20_txt}')
        else:
            auto_status_var.set(f'Active: {active_cm.upper()}' if active_cm != 'custom' else '')
        if auto_mode_var.get() != bool(state.get('auto_civet_mode', False)):
            auto_mode_var.set(bool(state.get('auto_civet_mode', False)))
        if denial_arc_var.get() != bool(state.get('auto_civet_denial_arc', True)):
            denial_arc_var.set(bool(state.get('auto_civet_denial_arc', True)))
        focused = window.focus_get()
        if not isinstance(focused, (ttk.Entry, tk.Entry)):
            if 'vol_civ_low' in entries:
                cur_lo = f"{settings['vol_civ_low']:g}"
                if entries['vol_civ_low'].get() != cur_lo:
                    entries['vol_civ_low'].set(cur_lo)
            if 'vol_min' in entries:
                cur_min = f"{settings['vol_min']:g}"
                if entries['vol_min'].get() != cur_min:
                    entries['vol_min'].set(cur_min)
        if bunny is not None:
            for ax, (rc, lv, hv, rt) in mb_mirrors.items():
                lo_i, hi_i = bunny.range_bounds(ax)
                if abs(lv.get() - lo_i) > 0.05: lv.set(lo_i)
                if abs(hv.get() - hi_i) > 0.05: hv.set(hi_i)
                rt.set(f'{lo_i:.0f}–{hi_i:.0f}%')
                rc.redraw()
        if handy is not None:
            for variable, value in ((low_var, handy.low), (high_var, handy.high)):
                if variable.get() != value: variable.set(value)
            low, high = handy.effective_range()
            range_text.set(f'{handy.low:.0f}–{handy.high:.0f}% → Civet {low:.0f}–{high:.0f}%'
                           if (low, high) != (handy.low, handy.high) else f'{handy.low:.0f}–{handy.high:.0f}%')
            mirror.redraw()
        window.after(200, refresh)
    refresh()
    window.update_idletasks()
    width, height = max(1020, box.winfo_reqwidth() + 32), max(640, box.winfo_reqheight() + 32)
    window.minsize(width, height)
    window.geometry(f'{width}x{height}')
