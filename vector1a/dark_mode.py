"""Live-toggleable Dark Mode theme for Vector 1A (matches Gwendolyn Studio's slate palette)."""
from __future__ import annotations

import tkinter as tk
from tkinter import ttk

DARK_PALETTE: dict[str, str] = {
    "bg": "#0f172a",
    "surface": "#1e293b",
    "input_bg": "#0b1220",
    "fg": "#e2e8f0",
    "muted": "#94a3b8",
    "accent": "#38bdf8",
    "button_bg": "#334155",
    "button_active": "#475569",
    "select_bg": "#0284c7",
    "border": "#334155",
}

LIGHT_PALETTE: dict[str, str] = {
    "bg": "#f0f0f0",
    "surface": "#f0f0f0",
    "input_bg": "#ffffff",
    "fg": "#111827",
    "muted": "#4b5563",
    "accent": "#0369a1",
    "button_bg": "#e5e7eb",
    "button_active": "#d1d5db",
    "select_bg": "#2563eb",
    "border": "#cbd5e1",
}

_PRESERVE_BG = frozenset({"#b91c1c", "#991b1b", "#dc2626", "#15803d", "#0d9488", "#0284c7", "#4f46e5"})


def _apply_ttk_theme(root: tk.Misc, dark: bool) -> None:
    style = ttk.Style(root)
    p = DARK_PALETTE if dark else LIGHT_PALETTE
    if dark:
        try:
            style.theme_use("clam")
        except Exception:
            pass
    else:
        for candidate in ("vista", "xpnative", "winnative", "clam"):
            try:
                style.theme_use(candidate)
                break
            except Exception:
                continue

    style.configure(".", background=p["bg"], foreground=p["fg"], fieldbackground=p["input_bg"])
    style.configure("TFrame", background=p["bg"])
    style.configure("TLabelframe", background=p["surface"], foreground=p["accent"] if dark else p["fg"], bordercolor=p["border"])
    style.configure("TLabelframe.Label", background=p["surface"], foreground=p["accent"] if dark else p["fg"])
    style.configure("TLabel", background=p["bg"], foreground=p["fg"])
    style.configure("TButton", background=p["button_bg"], foreground=p["fg"], bordercolor=p["border"])
    style.map("TButton", background=[("active", p["button_active"]), ("disabled", p["surface"])])
    style.configure("TMenubutton", background=p["button_bg"], foreground=p["fg"])
    style.map("TMenubutton", background=[("active", p["button_active"])])
    style.configure("TCheckbutton", background=p["bg"], foreground=p["fg"])
    style.map("TCheckbutton", background=[("active", p["surface"])])
    style.configure("TRadiobutton", background=p["bg"], foreground=p["fg"])
    style.map("TRadiobutton", background=[("active", p["surface"])])
    style.configure("TEntry", fieldbackground=p["input_bg"], foreground=p["fg"], insertcolor=p["fg"])
    style.configure("TSpinbox", fieldbackground=p["input_bg"], foreground=p["fg"], arrowcolor=p["fg"])
    style.configure("TCombobox", fieldbackground=p["input_bg"], foreground=p["fg"], background=p["button_bg"], arrowcolor=p["fg"])
    style.map("TCombobox", fieldbackground=[("readonly", p["input_bg"])], selectbackground=[("readonly", p["select_bg"])])
    style.configure("TNotebook", background=p["bg"], bordercolor=p["border"])
    style.configure("TNotebook.Tab", background=p["surface"], foreground=p["muted"], padding=(10, 5))
    style.map("TNotebook.Tab", background=[("selected", p["button_bg"])], foreground=[("selected", p["fg"])])
    style.configure("TScale", background=p["bg"], troughcolor=p["input_bg"])
    style.configure("Vertical.TScrollbar", background=p["surface"], troughcolor=p["bg"], arrowcolor=p["fg"])
    style.configure("Horizontal.TScrollbar", background=p["surface"], troughcolor=p["bg"], arrowcolor=p["fg"])


def _recolor_tree(widget: tk.Misc, dark: bool) -> None:
    p = DARK_PALETTE if dark else LIGHT_PALETTE
    try:
        cls = str(widget.winfo_class())
    except Exception:
        return

    try:
        if cls in ("Tk", "Toplevel", "Frame"):
            widget.configure(bg=p["bg"])
        elif cls == "Canvas":
            cur_bg = str(widget.cget("bg") or "").lower()
            if cur_bg in ("", "systembuttonface", "#f0f0f0", "#ffffff", "white", "#0f172a", "#1e293b", "#0b1220"):
                widget.configure(bg=p["bg"])
        elif cls == "Labelframe":
            widget.configure(bg=p["surface"], fg=p["accent"] if dark else p["fg"])
        elif cls == "Label":
            cur_bg = str(widget.cget("bg") or "").lower()
            if cur_bg not in _PRESERVE_BG:
                widget.configure(bg=p["bg"], fg=p["fg"])
        elif cls in ("Text", "Listbox", "Entry", "Spinbox"):
            widget.configure(bg=p["input_bg"], fg=p["fg"], insertbackground=p["fg"], selectbackground=p["select_bg"])
        elif cls == "Button":
            cur_bg = str(widget.cget("bg") or "").lower()
            if cur_bg not in _PRESERVE_BG:
                widget.configure(bg=p["button_bg"], fg=p["fg"], activebackground=p["button_active"], activeforeground=p["fg"])
        elif cls in ("Checkbutton", "Radiobutton"):
            widget.configure(bg=p["bg"], fg=p["fg"], selectcolor=p["input_bg"], activebackground=p["surface"], activeforeground=p["fg"])
    except Exception:
        pass

    try:
        for child in widget.winfo_children():
            _recolor_tree(child, dark)
    except Exception:
        pass


def apply_theme(root: tk.Misc | None, dark: bool) -> bool:
    """Apply dark or light theme across Vector 1A's Tk widget tree."""
    if root is None:
        return False
    try:
        _apply_ttk_theme(root, dark)
        _recolor_tree(root, dark)
        return True
    except Exception:
        return False
