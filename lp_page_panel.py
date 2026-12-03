"""
lp_page_panel.py
A matplotlib Figure shown as a fixed-size page (cm) scaled to fit the panel, like Word's page
view. Fonts, icons and offsets are physical sizes (pt), so the screen shows exactly what
lp_render.export_figure() writes at any DPI - only the zoom (the screen DPI) changes.

The standard toolbar keeps Home, Pan, Zoom and Save. Save calls on_save (the app's export
dialog) instead of matplotlib's own save, and Home also calls on_home (the page clears the zoom
it stored in the spec).
"""
from __future__ import annotations

import tkinter as tk

import customtkinter as ctk
import matplotlib

matplotlib.use("TkAgg")
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg, NavigationToolbar2Tk  # noqa: E402
from matplotlib.figure import Figure  # noqa: E402

CM_PER_INCH = 2.54
PAGE_PAD_PX = 12          # grey margin around the page


class PageToolbar(NavigationToolbar2Tk):
    toolitems = [t for t in NavigationToolbar2Tk.toolitems if t[0] in ("Home", "Pan", "Zoom", "Save")]

    def __init__(self, canvas, window, on_save=None, on_home=None):
        self._on_save = on_save
        self._on_home = on_home
        super().__init__(canvas, window, pack_toolbar=False)

    def save_figure(self, *args):
        if self._on_save is not None:
            self._on_save()

    def home(self, *args):
        super().home(*args)
        if self._on_home is not None:
            self._on_home()

    def is_navigating(self) -> bool:
        """True while Pan or Zoom is switched on."""
        return str(self.mode) != ""


class PagePanel(ctk.CTkFrame):
    def __init__(self, parent, width_cm: float = 24.5, height_cm: float = 13.0, on_save=None,
                 on_home=None, page_bg: str = "#5a5a5a"):
        super().__init__(parent, fg_color="transparent")
        self.grid_rowconfigure(0, weight=1)
        self.grid_columnconfigure(0, weight=1)
        self.width_cm, self.height_cm = float(width_cm), float(height_cm)

        self.area = tk.Frame(self, bg=page_bg, highlightthickness=0)
        self.area.grid(row=0, column=0, sticky="nsew")
        self.fig = Figure(figsize=(self.width_cm / CM_PER_INCH, self.height_cm / CM_PER_INCH), dpi=100)
        self.canvas = FigureCanvasTkAgg(self.fig, master=self.area)
        self.widget = self.canvas.get_tk_widget()
        self.widget.configure(highlightthickness=0, borderwidth=0)
        self.widget.place(relx=0.5, rely=0.5, anchor="center", width=10, height=10)

        bar = tk.Frame(self)
        bar.grid(row=1, column=0, sticky="ew")
        self.toolbar = PageToolbar(self.canvas, bar, on_save=on_save, on_home=on_home)
        self.toolbar.pack(side="left", fill="x")
        self.info = tk.Label(bar, text="")
        self.info.pack(side="right", padx=8)

        self.area.bind("<Configure>", lambda _e: self.fit())
        self.widget.bind("<Map>", lambda _e: self.after_idle(self.fit), add="+")
        self.widget.bind("<Button-1>", lambda _e: self.widget.focus_set(), add="+")
        self.widget.bind("<Button-3>", lambda _e: self.widget.focus_set(), add="+")

    def set_page_size(self, width_cm: float, height_cm: float):
        self.width_cm, self.height_cm = float(width_cm), float(height_cm)
        # set the figure size now, so a render before the next fit() (e.g. while the panel is
        # hidden behind another tab) already lays out the new page size
        self.fig.set_size_inches(self.width_cm / CM_PER_INCH, self.height_cm / CM_PER_INCH, forward=False)
        self.fit(force=True)

    def fit(self, force: bool = False):
        """Scale the page to the available space (keeps the page size in cm, changes only the DPI)."""
        aw, ah = self.area.winfo_width(), self.area.winfo_height()
        if aw < 40 or ah < 40:
            return
        w_in, h_in = self.width_cm / CM_PER_INCH, self.height_cm / CM_PER_INCH
        dpi = max(10.0, min((aw - 2 * PAGE_PAD_PX) / w_in, (ah - 2 * PAGE_PAD_PX) / h_in))
        wpx, hpx = int(round(w_in * dpi)), int(round(h_in * dpi))
        same = (abs(self.fig.dpi - dpi) < 0.01 and self.widget.winfo_width() == wpx
                and self.widget.winfo_height() == hpx)
        if same and not force:
            return
        self.fig.set_dpi(dpi)
        self.fig.set_size_inches(w_in, h_in, forward=False)
        self.widget.place_configure(width=wpx, height=hpx)
        actual = self.winfo_fpixels("1i")            # screen pixels per real inch
        self.info.configure(text=f"Page {self.width_cm:g} x {self.height_cm:g} cm   zoom {dpi / actual:.0%}")
        self.canvas.draw_idle()

    def draw(self):
        self.fit()
        self.canvas.draw()

    def is_navigating(self) -> bool:
        return self.toolbar.is_navigating()
