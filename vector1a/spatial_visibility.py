"""Dedicated spatial model panel switching; never mutates settings or layout hacks."""
from tkinter import ttk


class SpatialVisibility:
    """Shows only the subframe and subcontrols belonging to the active Spatial model."""

    def __init__(
        self,
        app,
        panel,
        *,
        moving_frame,
        depth_frame,
        howl_frame,
        custom_button,
        howl_widgets: dict[str, list],
        note_label: ttk.Label,
    ):
        self.app = app
        self.panel = panel
        self.moving_frame = moving_frame
        self.depth_frame = depth_frame
        self.howl_panel = howl_frame
        self.custom_button = custom_button
        self.howl_widgets = howl_widgets
        self.note = note_label

        for variable in (app.four_phase_spatial_model, app.match_spatial_intensity, app.howl_pulse):
            variable.trace_add("write", self.refresh)
        self.refresh()

    @staticmethod
    def show(widget, visible: bool) -> None:
        if visible:
            widget.grid()
        else:
            widget.grid_remove()

    def refresh(self, *_args) -> None:
        model = self.app.four_phase_spatial_model.get()
        moving = model == "Moving focus"
        depth = model == "Depth spread"
        howl = model.startswith("Howl ")
        matching = bool(self.app.match_spatial_intensity.get())

        self.show(self.moving_frame, moving)
        self.show(self.depth_frame, depth)
        self.show(self.howl_panel, howl or matching)
        if model == "Custom":
            self.custom_button.grid()
        else:
            self.custom_button.grid_remove()

        self.howl_panel.configure(
            text="Howl conversion" if howl else "Intensity matching — Howl amplitude controls"
        )
        pulse_active = howl and bool(self.app.howl_pulse.get())
        visibility_map = {
            "positional": model == "Howl Positional",
            "dynamic": model == "Howl Dynamic",
            "howl": howl,
            "pulse": pulse_active,
        }
        for kind, widgets in self.howl_widgets.items():
            vis = visibility_map.get(kind, False)
            for widget in widgets:
                self.show(widget, vis)

        if moving:
            message = (
                "Moving focus: crossover, return stroke, width texture, group delay, and sequence bias apply. "
                "Depth shaping and Custom curves are bypassed."
            )
        elif depth:
            message = (
                "Depth spread: tip retention, spread softness, and full-depth capture apply. "
                "Crossover, sequence bias, and group delay are bypassed."
            )
        elif model == "Custom":
            message = (
                "Custom curves: edit curves directly; electrode order and focus still apply. "
                "Crossover, depth shaping, sequence bias, and group delay are bypassed."
            )
        else:
            message = (
                f"{model}: raw L0 conversion and static electrode order apply. "
                "Crossover, depth shaping, sequence bias, and group delay are bypassed."
            )
        if matching and not howl:
            message += " Intensity matching is active, so Howl amplitude controls remain available."
        self.note.configure(
            text=message + " Shapes four-phase electrodes (E1–E4), not the three-phase alpha/beta plot."
        )
