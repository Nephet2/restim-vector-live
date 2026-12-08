"""Reusable UI simplification helpers: scrollable tabs, tooltips, badges, debounced apply, and non-blocking help."""
from __future__ import annotations

import tkinter as tk
from tkinter import ttk


class Tooltip:
    """Non-blocking hover tooltip attached to a Tk widget."""

    def __init__(self, widget: tk.Widget, text: str, *, delay_ms: int = 400, wraplength: int = 340):
        self.widget = widget
        self.text = text
        self.delay_ms = delay_ms
        self.wraplength = wraplength
        self._after_id: str | None = None
        self._tip: tk.Toplevel | None = None
        widget.bind("<Enter>", self._schedule, add="+")
        widget.bind("<Leave>", self._hide, add="+")
        widget.bind("<ButtonPress>", self._hide, add="+")
        widget.bind("<Destroy>", self._on_destroy, add="+")

    def _schedule(self, _event=None) -> None:
        self._cancel()
        if not self.text:
            return
        self._after_id = self.widget.after(self.delay_ms, self._show)

    def _cancel(self) -> None:
        if self._after_id is not None:
            try:
                self.widget.after_cancel(self._after_id)
            except tk.TclError:
                pass
            self._after_id = None

    def _show(self) -> None:
        self._after_id = None
        if self._tip is not None or not self.widget.winfo_exists():
            return
        x = self.widget.winfo_rootx() + 14
        y = self.widget.winfo_rooty() + self.widget.winfo_height() + 6
        tip = tk.Toplevel(self.widget)
        tip.wm_overrideredirect(True)
        tip.wm_geometry(f"+{x}+{y}")
        frame = tk.Frame(tip, background="#1f2937", padx=8, pady=6, borderwidth=1, relief="solid")
        frame.pack()
        tk.Label(
            frame, text=self.text, justify="left", wraplength=self.wraplength,
            background="#1f2937", foreground="#f9fafb", font=("TkDefaultFont", 9),
        ).pack()
        self._tip = tip

    def _hide(self, _event=None) -> None:
        self._cancel()
        if self._tip is not None:
            try:
                self._tip.destroy()
            except tk.TclError:
                pass
            self._tip = None

    def _on_destroy(self, event) -> None:
        if event.widget is self.widget:
            self._hide()


def add_help_badge(parent: tk.Widget, text: str) -> ttk.Label:
    """Create a subtle '?' badge with an attached hover tooltip."""
    badge = ttk.Label(parent, text="?", foreground="#4b5563", cursor="question_arrow", padding=(3, 0))
    Tooltip(badge, text)
    return badge


class ScrollableTab(ttk.Frame):
    """Vertically scrollable container for a notebook tab, keeping horizontal width bounded."""

    _SKIP_CLASSES = ("TSpinbox", "Spinbox", "TCombobox", "Scale", "TScale", "Text", "Listbox", "Treeview")

    def __init__(self, parent: tk.Widget, *, padding: int = 12):
        super().__init__(parent)
        self.columnconfigure(0, weight=1)
        self.rowconfigure(0, weight=1)
        self.canvas = tk.Canvas(self, highlightthickness=0, yscrollincrement=24)
        self.canvas.grid(row=0, column=0, sticky="nsew")
        self.scrollbar = ttk.Scrollbar(self, orient="vertical", command=self.canvas.yview)
        self.scrollbar.grid(row=0, column=1, sticky="ns")
        self.canvas.configure(yscrollcommand=self.scrollbar.set)
        self.body = ttk.Frame(self.canvas, padding=padding)
        self._window_id = self.canvas.create_window(0, 0, anchor="nw", window=self.body)
        self.body.bind("<Configure>", self._sync_scrollregion)
        self.canvas.bind("<Configure>", self._sync_width)
        for seq in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
            self.canvas.bind(seq, self._on_wheel, add="+")
            self.body.bind(seq, self._on_wheel, add="+")

    def _sync_scrollregion(self, _event=None) -> None:
        bbox = self.canvas.bbox("all")
        if bbox:
            self.canvas.configure(scrollregion=bbox)

    def _sync_width(self, event) -> None:
        self.canvas.itemconfigure(self._window_id, width=max(1, event.width))

    def bind_wheel_recursive(self, root: tk.Widget | None = None) -> None:
        """Bind wheel events on descendants created after __init__."""
        target = root or self.body
        for child in target.winfo_children():
            if child.winfo_class() not in self._SKIP_CLASSES:
                for seq in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
                    child.bind(seq, self._on_wheel, add="+")
                self.bind_wheel_recursive(child)

    def _on_wheel(self, event):
        if event.widget.winfo_class() in self._SKIP_CLASSES:
            return None
        low, high = self.canvas.yview()
        if high - low >= 0.999:
            return None
        number = getattr(event, "num", None)
        delta = getattr(event, "delta", 0)
        units = (-1 if number == 4 else 1) if number in (4, 5) else (
            -max(1, abs(int(delta)) // 120) if delta > 0 else max(1, abs(int(delta)) // 120)
        )
        self.canvas.yview_scroll(units * 3, "units")
        return "break"

    def scroll_to(self, widget: tk.Widget) -> None:
        self.update_idletasks()
        bounds = self.canvas.bbox("all")
        if not bounds:
            return
        total_h = max(1, bounds[3] - bounds[1])
        rel_y = widget.winfo_rooty() - self.body.winfo_rooty()
        self.canvas.yview_moveto(max(0.0, min(1.0, (rel_y - 8) / total_h)))


class StatusBadge(ttk.Frame):
    """Compact clickable status pill with colored dot and fixed-width label to prevent layout jitter."""

    TONE_COLORS = {
        "ok": "#16a34a",
        "warn": "#d97706",
        "error": "#dc2626",
        "idle": "#6b7280",
    }

    def __init__(self, parent: tk.Widget, title: str, command=None, *, label_width: int = 22):
        super().__init__(parent, padding=(4, 2))
        self.dot = tk.Label(self, text="●", font=("TkDefaultFont", 9), foreground=self.TONE_COLORS["idle"])
        self.dot.pack(side="left", padx=(0, 3))
        if command is not None:
            self.title_btn = ttk.Button(self, text=title, command=command)
            self.title_btn.pack(side="left", padx=(0, 4))
        else:
            ttk.Label(self, text=title, font=("TkDefaultFont", 9, "bold")).pack(side="left", padx=(0, 4))
        self.status_var = tk.StringVar(master=parent, value="Idle")
        self.status_label = ttk.Label(self, textvariable=self.status_var, width=label_width, anchor="w", foreground="#4b5563")
        self.status_label.pack(side="left", fill="x", expand=True)

    def set_status(self, text: str, tone: str = "idle") -> None:
        if self.status_var.get() != text:
            self.status_var.set(text)
        color = self.TONE_COLORS.get(tone, self.TONE_COLORS["idle"])
        if str(self.dot.cget("foreground")) != color:
            self.dot.configure(foreground=color)


class DebouncedApplier:
    """Unified debounced apply_config + save_settings handler for input widgets."""

    def __init__(self, root: tk.Tk, apply_fn, save_fn):
        self.root = root
        self._apply_fn = apply_fn
        self._save_fn = save_fn
        self._job: str | None = None

    def schedule(self, delay_ms: int = 160, *, save: bool = True) -> None:
        if self._job is not None:
            try:
                self.root.after_cancel(self._job)
            except tk.TclError:
                pass
        self._job = self.root.after(delay_ms, lambda: self.commit(save=save))

    def commit(self, *, save: bool = True) -> bool:
        if self._job is not None:
            try:
                self.root.after_cancel(self._job)
            except tk.TclError:
                pass
            self._job = None
        ok = self._apply_fn(interactive=False)
        if ok and save:
            self._save_fn()
        return ok

    def bind_spinbox(self, widget: ttk.Spinbox, *, save: bool = True) -> ttk.Spinbox:
        widget.configure(command=lambda: self.commit(save=save))
        widget.bind("<Return>", lambda _e: self.commit(save=save), add="+")
        widget.bind("<FocusOut>", lambda _e: self.commit(save=save), add="+")
        widget.bind("<KeyRelease>", lambda _e: self.schedule(220, save=save), add="+")
        return widget

    def bind_combobox(self, widget: ttk.Combobox, *, save: bool = True) -> ttk.Combobox:
        widget.bind("<<ComboboxSelected>>", lambda _e: self.commit(save=save), add="+")
        return widget


class HelpWindow:
    """Non-blocking tabbed reference window replacing modal messagebox guides."""

    def __init__(self, root: tk.Tk, sections: list[tuple[str, str]], initial_tab: int = 0):
        self.window = tk.Toplevel(root)
        self.window.title("Vector 1A — Quick Guide")
        self.window.geometry("760x540")
        self.window.minsize(600, 420)
        self.notebook = ttk.Notebook(self.window)
        self.notebook.pack(fill="both", expand=True, padx=10, pady=10)
        for title, body_text in sections:
            tab = ttk.Frame(self.notebook, padding=10)
            self.notebook.add(tab, text=title)
            text = tk.Text(tab, wrap="word", relief="flat", background="#f8fafc", padx=10, pady=10)
            scroll = ttk.Scrollbar(tab, orient="vertical", command=text.yview)
            text.configure(yscrollcommand=scroll.set)
            scroll.pack(side="right", fill="y")
            text.pack(side="left", fill="both", expand=True)
            text.insert("1.0", body_text)
            text.configure(state="disabled")
        if 0 <= initial_tab < len(sections):
            self.notebook.select(initial_tab)
        footer = ttk.Frame(self.window, padding=(10, 0, 10, 10))
        footer.pack(fill="x")
        ttk.Button(footer, text="Close", command=self.window.destroy).pack(side="right")

    def focus_tab(self, index: int) -> None:
        self.window.deiconify()
        self.window.lift()
        if 0 <= index < self.notebook.index("end"):
            self.notebook.select(index)
