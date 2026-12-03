import os
import tkinter as tk
import customtkinter as ctk
from tkinter import filedialog
from pathlib import Path
import matplotlib
import numpy as np
import pandas as pd

from ui_widgets import MplPanel, pick_save_path, show_error, show_info, export_excel_with_plot, export_excel_native_chart
from lp_core import (build_profile_table, build_multi_reach_profile_table, get_network_geometry,
                     excel_style_for, LEGEND_POSITIONS)
from lp_spec import LPSpec, Bridge, Poi, RefLine, UndoStack, clone, new_id, ref_line_id, spec_from_dict, spec_to_dict
from lp_render import render_profile, layout_page, render_page_figure, export_figure, with_computed_series
from lp_interact import LPController
from lp_page_panel import PagePanel

from lp_format_panel import FormatPanel

from lp_spec import Envelope, FreeboardLine
from lp_render import DECK_KEY

from lp_arrange import auto_arrange, thin_chainage_labels

from lp_files import (SETUP_EXT, LPFileError, list_templates, load_setup, load_template, save_setup,
                      save_template, set_templates_dir, templates_dir, read_items_table, write_items_table)
from lp_spec import TEMPLATE_PARTS, apply_template, builtin_templates, extract_template
from utils.loaders import load_file
import lp_edit
from utils.lp_symbols import POI_TYPES, missing_icons

ARI_CHOICES = ["2 ARI", "5 ARI", "10 ARI", "20 ARI", "50 ARI", "100 ARI", "200 ARI",
               "100 ARI + CCF", "200 ARI + CCF", "Normal Water Level", "Dry Weather Flow", "(skip)"]
CURRENT_STYLE = "(current figure)"
EDIT_HINT = "Drag to move  |  Ctrl+drag: along the river  |  Arrows: nudge  |  Double-click: format  |  Right-click: menu"


class ScenarioRow(ctk.CTkFrame):
    def __init__(self, parent, file_name: str):
        super().__init__(parent, fg_color="transparent")
        self.file_name = file_name
        self.enabled = ctk.CTkCheckBox(self, text=file_name, width=260)
        self.enabled.select()
        self.enabled.grid(row=0, column=0, padx=(4, 10), sticky="w")
        self.label_menu = ctk.CTkOptionMenu(self, values=ARI_CHOICES, width=160)
        self.label_menu.grid(row=0, column=1)


class BridgeRow(ctk.CTkFrame):
    def __init__(self, parent, on_remove, item_id=None):
        super().__init__(parent, fg_color="transparent")
        self.item_id = item_id or new_id()        # links this row to its Bridge in the spec
        self.name = ctk.CTkEntry(self, placeholder_text="Bridge name", width=110)
        self.name.grid(row=0, column=0, padx=2)
        self.chainage_m = ctk.CTkEntry(self, placeholder_text="chainage (m)", width=75)
        self.chainage_m.grid(row=0, column=1, padx=2)
        self.soffit = ctk.CTkEntry(self, placeholder_text="soffit", width=55)
        self.soffit.grid(row=0, column=2, padx=2)
        self.deck = ctk.CTkEntry(self, placeholder_text="deck", width=55)
        self.deck.grid(row=0, column=3, padx=2)
        ctk.CTkButton(self, text="x", width=28, fg_color="#8a3232", hover_color="#6e2828",
                      command=lambda: on_remove(self)).grid(row=0, column=4, padx=2)


class SettlementRow(ctk.CTkFrame):
    def __init__(self, parent, on_remove, item_id=None):
        super().__init__(parent, fg_color="transparent")
        self.item_id = item_id or new_id()        # links this row to its Poi in the spec
        self.name = ctk.CTkEntry(self, placeholder_text="Name", width=110)
        self.name.grid(row=0, column=0, padx=2)
        self.chainage_m = ctk.CTkEntry(self, placeholder_text="chainage (m)", width=70)
        self.chainage_m.grid(row=0, column=1, padx=2)
        self.type_menu = ctk.CTkOptionMenu(self, values=POI_TYPES, width=80)
        self.type_menu.grid(row=0, column=2, padx=2)
        self.note = ctk.CTkEntry(self, placeholder_text="note", width=90)
        self.note.grid(row=0, column=3, padx=2)
        ctk.CTkButton(self, text="x", width=28, fg_color="#8a3232", hover_color="#6e2828",
                      command=lambda: on_remove(self)).grid(row=0, column=4, padx=2)


class ExportDialog(ctk.CTkToplevel):
    """Export the figure at the page size in the spec: choose DPI, format and background."""

    def __init__(self, parent, spec, export_to):
        super().__init__(parent)
        self.title("Export figure")
        self.resizable(False, False)
        self.spec, self.export_to = spec, export_to
        p = spec.page
        ctk.CTkLabel(self, text=f"Page: {p.width_cm:g} x {p.height_cm:g} cm  (change it in Format > Page)").grid(
            row=0, column=0, columnspan=2, padx=12, pady=(12, 8), sticky="w")
        ctk.CTkLabel(self, text="Resolution (DPI)").grid(row=1, column=0, padx=12, pady=4, sticky="w")
        self.dpi = ctk.CTkOptionMenu(self, values=["150", "300", "600"], width=110)
        self.dpi.set(str(spec.export.dpi))
        self.dpi.grid(row=1, column=1, padx=12, pady=4, sticky="w")
        ctk.CTkLabel(self, text="Format").grid(row=2, column=0, padx=12, pady=4, sticky="w")
        self.fmt = ctk.CTkOptionMenu(self, values=["png", "pdf", "svg"], width=110)
        self.fmt.set(spec.export.fmt)
        self.fmt.grid(row=2, column=1, padx=12, pady=4, sticky="w")
        self.transparent = ctk.CTkCheckBox(self, text="Transparent background")
        if p.transparent:
            self.transparent.select()
        self.transparent.grid(row=3, column=0, columnspan=2, padx=12, pady=4, sticky="w")
        btns = ctk.CTkFrame(self, fg_color="transparent")
        btns.grid(row=4, column=0, columnspan=2, padx=12, pady=(8, 12), sticky="e")
        ctk.CTkButton(btns, text="Save...", width=90, command=self._save).pack(side="left", padx=4)
        ctk.CTkButton(btns, text="Cancel", width=90, fg_color="gray30", hover_color="gray20",
                      command=self.destroy).pack(side="left")
        self.transient(parent)
        self.after(150, self._grab)

    def _grab(self):
        try:
            self.grab_set()
        except tk.TclError:
            pass                                  # window not viewable yet / already closed

    def _save(self):
        fmt = self.fmt.get()
        path = filedialog.asksaveasfilename(parent=self, defaultextension="." + fmt, initialfile="profile." + fmt,
                                            filetypes=[(fmt.upper(), "*." + fmt)])
        if not path:
            return
        self.spec.export.dpi = int(self.dpi.get())
        self.spec.export.fmt = fmt
        self.spec.page.transparent = bool(self.transparent.get())
        try:
            self.export_to(path)
        except Exception as e:  # noqa: BLE001 - show any export failure to the user
            show_error(self, "Export failed", f"{type(e).__name__}: {e}")
            return
        parent = self.master
        self.destroy()
        show_info(parent, "Saved", f"Wrote {path}")


class ApplyStyleDialog(ctk.CTkToplevel):
    """Apply a saved or built-in style to the figure, choosing which parts of it."""

    def __init__(self, page):
        super().__init__(page)
        self.title("Apply a style")
        self.resizable(False, False)
        self.page = page
        names = list(page._style_choices())
        ctk.CTkLabel(self, text="Style").grid(row=0, column=0, padx=12, pady=(12, 4), sticky="w")
        self.name = ctk.CTkOptionMenu(self, values=names, width=220)
        self.name.set(names[0])
        self.name.grid(row=0, column=1, padx=12, pady=(12, 4), sticky="w")
        self.parts = {}
        for i, (key, text) in enumerate(TEMPLATE_PARTS.items(), start=1):
            box = ctk.CTkCheckBox(self, text=text)
            if key != "page":
                box.select()
            box.grid(row=i, column=0, columnspan=2, padx=12, pady=2, sticky="w")
            self.parts[key] = box
        btns = ctk.CTkFrame(self, fg_color="transparent")
        btns.grid(row=len(TEMPLATE_PARTS) + 1, column=0, columnspan=2, padx=12, pady=(8, 12), sticky="e")
        ctk.CTkButton(btns, text="Apply", width=90, command=self.apply).pack(side="left", padx=4)
        ctk.CTkButton(btns, text="Cancel", width=90, fg_color="gray30", hover_color="gray20",
                      command=self.destroy).pack(side="left")
        self.transient(page)
        self.after(150, self._grab)

    def _grab(self):
        try:
            self.grab_set()
        except tk.TclError:
            pass                                  # window not viewable yet / already closed

    def apply(self):
        parts = [key for key, box in self.parts.items() if box.get()]
        name = self.name.get()
        self.destroy()
        if parts:
            self.page._apply_style(name, parts)


class FreeboardDialog(ctk.CTkToplevel):
    """Add a freeboard line: a plotted series plus a fixed offset in metres (F12)."""

    def __init__(self, page):
        super().__init__(page)
        self.title("Add freeboard line")
        self.resizable(False, False)
        self.page = page
        series = page._plotted_series() or ["(none)"]
        ctk.CTkLabel(self, text="Based on").grid(row=0, column=0, padx=12, pady=(12, 4), sticky="w")
        self.base = ctk.CTkOptionMenu(self, values=series, width=180)
        self.base.set("100 ARI" if "100 ARI" in series else series[0])
        self.base.grid(row=0, column=1, padx=12, pady=(12, 4), sticky="w")
        ctk.CTkLabel(self, text="Offset (m)").grid(row=1, column=0, padx=12, pady=4, sticky="w")
        self.offset = ctk.CTkEntry(self, width=100)
        self.offset.insert(0, "1.0")
        self.offset.grid(row=1, column=1, padx=12, pady=4, sticky="w")
        ctk.CTkLabel(self, text="Label (optional)").grid(row=2, column=0, padx=12, pady=4, sticky="w")
        self.label = ctk.CTkEntry(self, width=180)
        self.label.grid(row=2, column=1, padx=12, pady=4, sticky="w")
        btns = ctk.CTkFrame(self, fg_color="transparent")
        btns.grid(row=3, column=0, columnspan=2, padx=12, pady=(8, 12), sticky="e")
        ctk.CTkButton(btns, text="Add", width=90, command=self.add).pack(side="left", padx=4)
        ctk.CTkButton(btns, text="Cancel", width=90, fg_color="gray30", hover_color="gray20",
                      command=self.destroy).pack(side="left")
        self.transient(page)
        self.after(150, self._grab)

    def _grab(self):
        try:
            self.grab_set()
        except tk.TclError:
            pass

    def add(self) -> bool:
        try:
            offset = float(self.offset.get())
        except ValueError:
            show_error(self, "Not added", "The offset must be a number of metres, e.g. 1.0")
            return False
        base = self.base.get()
        if base == "(none)":
            show_error(self, "Not added", "Plot a profile first.")
            return False
        label = self.label.get().strip() or None
        self.destroy()
        self.page._add_freeboard(base, offset, label)
        return True


class EnvelopeDialog(ctk.CTkToplevel):
    """Add an envelope line: the maximum of several plotted series (F13)."""

    def __init__(self, page):
        super().__init__(page)
        self.title("Add envelope line")
        self.resizable(False, False)
        self.page = page
        ctk.CTkLabel(self, text="Label").grid(row=0, column=0, padx=12, pady=(12, 4), sticky="w")
        self.label = ctk.CTkEntry(self, width=180)
        self.label.insert(0, "Envelope")
        self.label.grid(row=0, column=1, padx=12, pady=(12, 4), sticky="w")
        ctk.CTkLabel(self, text="Maximum of:").grid(row=1, column=0, columnspan=2, padx=12, pady=(6, 2), sticky="w")
        self.members = {}
        series = page._plotted_series()
        for i, key in enumerate(series, start=2):
            box = ctk.CTkCheckBox(self, text=key)
            box.grid(row=i, column=0, columnspan=2, padx=12, pady=1, sticky="w")
            self.members[key] = box
        btns = ctk.CTkFrame(self, fg_color="transparent")
        btns.grid(row=len(series) + 2, column=0, columnspan=2, padx=12, pady=(8, 12), sticky="e")
        ctk.CTkButton(btns, text="Add", width=90, command=self.add).pack(side="left", padx=4)
        ctk.CTkButton(btns, text="Cancel", width=90, fg_color="gray30", hover_color="gray20",
                      command=self.destroy).pack(side="left")
        self.transient(page)
        self.after(150, self._grab)

    def _grab(self):
        try:
            self.grab_set()
        except tk.TclError:
            pass

    def add(self) -> bool:
        chosen = [key for key, box in self.members.items() if box.get()]
        if len(chosen) < 2:
            show_error(self, "Not added", "Tick at least two lines.")
            return False
        label = self.label.get().strip() or "Envelope"
        self.destroy()
        self.page._add_envelope(label, chosen)
        return True


class LongitudinalProfilePage(ctk.CTkFrame):
    def __init__(self, parent, state, app=None):
        super().__init__(parent, fg_color="transparent")
        self.state_obj = state
        self.app = app
        self._last_df = None
        self._last_boundaries = None
        self._last_label = None
        self.reach_path: list = []
        self.scenario_rows: list[ScenarioRow] = []
        self.bridge_rows: list[BridgeRow] = []
        self.settlement_rows: list[SettlementRow] = []
        # the figure: everything about how it looks and what the user moved lives in self.spec
        self.spec = LPSpec()

        self.items_table = []        # rows of the last imported bridge/POI table (all reaches)
        self._item_reach = {}        # item id -> reach, for imported rows that name a reach
        self._imported_ids = []      # ids of the bridges/POIs the last import added (a re-import replaces them)
        self._layout_key_seen = None  # what the auto margins were last fitted to (see _layout_key)
        self.undo = UndoStack()
        self._registry = None
        self._legend_menu_seen = "bottom"
        self.controller = None
        self.format_panel = None                  # Stage 4

        ctk.CTkLabel(self, text="Longitudinal Profile", font=ctk.CTkFont(size=22, weight="bold")).pack(
            anchor="w", padx=6, pady=(6, 10))

        body = ctk.CTkFrame(self, fg_color="transparent")
        body.pack(fill="both", expand=True, padx=6)
        body.grid_columnconfigure(1, weight=1)
        body.grid_rowconfigure(0, weight=1)

        # ---- left controls (scrollable) ----
        controls = ctk.CTkScrollableFrame(body, width=360, label_text="Setup")
        controls.grid(row=0, column=0, sticky="nsw", padx=(0, 10))
        self.controls = controls

        setup_row = ctk.CTkFrame(controls, fg_color="transparent")
        setup_row.pack(fill="x", pady=(0, 8))
        ctk.CTkLabel(setup_row, text="Set-up file").pack(side="left")
        ctk.CTkButton(setup_row, text="Open set-up...", width=110, command=self._open_setup).pack(side="left", padx=4)
        ctk.CTkButton(setup_row, text="Save set-up...", width=110, command=self._save_setup).pack(side="left")

        row1 = ctk.CTkFrame(controls, fg_color="transparent")
        row1.pack(fill="x", pady=(0, 8))
        ctk.CTkLabel(row1, text="Reach").pack(side="left")
        self.reach_menu = ctk.CTkOptionMenu(row1, values=["(none)"], width=180,
                                            command=lambda _v: self._draw_map())
        self.reach_menu.pack(side="left", padx=6)

        ctk.CTkLabel(controls, text="Combine several short reaches?", font=ctk.CTkFont(weight="bold")).pack(
            anchor="w", pady=(10, 0))
        ctk.CTkLabel(controls, text="Like MIKE View's connected long profile - pick reaches in\n"
                                    "order (upstream first) and they'll be stitched end-to-end\n"
                                    "into one continuous chainage.",
                     text_color="gray60", font=ctk.CTkFont(size=10), justify="left").pack(anchor="w", pady=(0, 4))

        self.path_mode = ctk.CTkCheckBox(controls, text="Use the path below instead of the single reach above",
                                         command=lambda: self._draw_map())
        self.path_mode.pack(anchor="w", pady=(0, 6))

        path_add_row = ctk.CTkFrame(controls, fg_color="transparent")
        path_add_row.pack(fill="x", pady=(0, 4))
        self.path_add_menu = ctk.CTkOptionMenu(path_add_row, values=["(none)"], width=180)
        self.path_add_menu.pack(side="left")
        ctk.CTkButton(path_add_row, text="+ Add to path", width=110,
                      command=self._path_add).pack(side="left", padx=6)

        self.path_listbox = tk.Listbox(controls, height=6, exportselection=False,
                                       bg="#2b2b2b", fg="white", selectbackground="#1f6aa5")
        self.path_listbox.pack(fill="x", pady=(0, 4))

        path_btn_row = ctk.CTkFrame(controls, fg_color="transparent")
        path_btn_row.pack(fill="x", pady=(0, 10))
        ctk.CTkButton(path_btn_row, text="Up", width=50, command=lambda: self._path_move(-1)).pack(side="left")
        ctk.CTkButton(path_btn_row, text="Down", width=55, command=lambda: self._path_move(1)).pack(side="left", padx=4)
        ctk.CTkButton(path_btn_row, text="Remove", width=70, command=self._path_remove).pack(side="left")
        ctk.CTkButton(path_btn_row, text="Clear", width=60, fg_color="#8a3232", hover_color="#6e2828",
                      command=self._path_clear).pack(side="left", padx=4)

        row2 = ctk.CTkFrame(controls, fg_color="transparent")
        row2.pack(fill="x", pady=(0, 8))
        ctk.CTkLabel(row2, text="Cross-sections (xns11)").pack(side="left")
        self.xns_menu = ctk.CTkOptionMenu(row2, values=["(none)"], width=150)
        self.xns_menu.pack(side="left", padx=6)

        ctk.CTkLabel(controls, text="Title").pack(anchor="w")
        self.title_entry = ctk.CTkEntry(controls, width=330)
        self.title_entry.insert(0, "Simulated Design Water Level - Longitudinal River Profile")
        self.title_entry.pack(fill="x", pady=(0, 10))

        ctk.CTkLabel(controls, text="Map result files -> ARI series", font=ctk.CTkFont(weight="bold")).pack(anchor="w")
        self.scenario_container = ctk.CTkFrame(controls, fg_color="transparent")
        self.scenario_container.pack(fill="x", pady=(4, 10))

        ctk.CTkLabel(controls, text="Bridges", font=ctk.CTkFont(weight="bold")).pack(anchor="w")
        self.bridge_container = ctk.CTkFrame(controls, fg_color="transparent")
        self.bridge_container.pack(fill="x", pady=(4, 2))
        ctk.CTkButton(controls, text="+ Add bridge", width=120, command=self._add_bridge).pack(anchor="w", pady=(0, 10))

        ctk.CTkLabel(controls, text="Settlements / POIs", font=ctk.CTkFont(weight="bold")).pack(anchor="w")
        self.settlement_container = ctk.CTkFrame(controls, fg_color="transparent")
        self.settlement_container.pack(fill="x", pady=(4, 2))
        ctk.CTkButton(controls, text="+ Add settlement/POI", width=150,
                      command=self._add_settlement).pack(anchor="w", pady=(0, 10))

        table_row = ctk.CTkFrame(controls, fg_color="transparent")
        table_row.pack(fill="x", pady=(0, 10))
        ctk.CTkButton(table_row, text="Import table...", width=120, fg_color="gray30", hover_color="gray20",
                      command=self._import_items).pack(side="left")
        ctk.CTkButton(table_row, text="Export table...", width=120, fg_color="gray30", hover_color="gray20",
                      command=self._export_items).pack(side="left", padx=6)

        ctk.CTkLabel(controls, text="Display", font=ctk.CTkFont(weight="bold")).pack(anchor="w")
        self.template_mode = ctk.CTkCheckBox(
            controls, text="Reporting-template style (bridge / kampung / town / road icons)",
            command=self._display_changed)
        self.template_mode.select()
        self.template_mode.pack(anchor="w", pady=(4, 0))
        ctk.CTkLabel(controls, text="Settlement types: kampung (settlement), town (built-up), road (crossing).\n"
                                    "Bridges and settlements are drawn as icons above the water-level lines.",
                     text_color="gray60", font=ctk.CTkFont(size=10), justify="left").pack(anchor="w", pady=(0, 4))
        if missing_icons():
            ctk.CTkLabel(controls, text="Icon files missing from assets/lp_icons: " + ", ".join(missing_icons()),
                         text_color="#d9822b", font=ctk.CTkFont(size=10), justify="left",
                         wraplength=320).pack(anchor="w", pady=(0, 4))
        self.chainage_labels = ctk.CTkCheckBox(controls, text="Show chainage labels on plot",
                                               command=self._display_changed)
        self.chainage_labels.pack(anchor="w", pady=(0, 6))
        leg_row = ctk.CTkFrame(controls, fg_color="transparent")
        leg_row.pack(fill="x", pady=(0, 6))
        ctk.CTkLabel(leg_row, text="Legend position").pack(side="left")
        self.legend_menu = ctk.CTkOptionMenu(leg_row, values=LEGEND_POSITIONS, width=110,
                                             command=lambda _v: self._display_changed())
        self.legend_menu.pack(side="left", padx=6)
        ctk.CTkLabel(controls, text="Reference lines (one per line: value, label)",
                     text_color="gray60", font=ctk.CTkFont(size=10)).pack(anchor="w")
        ctk.CTkLabel(controls, text="Horizontal levels (mRL)").pack(anchor="w")
        self.href_text = ctk.CTkTextbox(controls, height=52)
        self.href_text.pack(fill="x", pady=(0, 4))
        ctk.CTkLabel(controls, text="Vertical lines (chainage, m)").pack(anchor="w")
        self.vref_text = ctk.CTkTextbox(controls, height=52)
        self.vref_text.pack(fill="x", pady=(0, 10))

        ctk.CTkButton(controls, text="Plot profile", command=self._plot,
                      fg_color="#1f6aa5").pack(fill="x", pady=(6, 4))
        ctk.CTkButton(controls, text="Export Excel (live chart)", fg_color="gray30", hover_color="gray20",
                      command=self._export_excel_native_chart).pack(fill="x", pady=(0, 4))
        ctk.CTkButton(controls, text="Export figure...", fg_color="gray30", hover_color="gray20",
                      command=self._save_image).pack(fill="x", pady=(0, 4))

        ctk.CTkLabel(controls, text="Batch: all reaches", font=ctk.CTkFont(weight="bold")).pack(
            anchor="w", pady=(14, 0))
        self.batch_annotate = ctk.CTkCheckBox(
            controls, text="Apply the same bridges/settlements above to every reach")
        self.batch_annotate.pack(anchor="w", pady=(4, 6))

        style_row = ctk.CTkFrame(controls, fg_color="transparent")
        style_row.pack(fill="x", pady=(0, 6))
        ctk.CTkLabel(style_row, text="Style for batch").pack(side="left")
        self.batch_style_menu = ctk.CTkOptionMenu(style_row, values=[CURRENT_STYLE], width=180)
        self.batch_style_menu.pack(side="left", padx=6)
        ctk.CTkButton(controls, text="Process ALL reaches...", fg_color="#2f7a3d", hover_color="#255f30",
                      command=self._batch_process).pack(fill="x", pady=(0, 4))
        self.batch_progress = ctk.CTkProgressBar(controls)
        self.batch_progress.set(0)
        self.batch_progress.pack(fill="x", pady=(6, 2))
        self.batch_status = ctk.CTkLabel(controls, text="", text_color="gray60", justify="left", wraplength=320)
        self.batch_status.pack(anchor="w", pady=(0, 10))

        # ---- right: profile page + network map (tabbed) ----
        right_tabs = ctk.CTkTabview(body)
        right_tabs.grid(row=0, column=1, sticky="nsew")
        tab_profile = right_tabs.add("Profile")
        tab_map = right_tabs.add("Network Map (click to pick reaches)")

        prof = ctk.CTkFrame(tab_profile, fg_color="transparent")
        prof.pack(fill="both", expand=True)
        prof.grid_rowconfigure(1, weight=1)
        prof.grid_columnconfigure(0, weight=1)
        self.profile_frame = prof
        self.edit_bar = ctk.CTkFrame(prof, fg_color="transparent")
        self.edit_bar.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 4))
        self.undo_btn = ctk.CTkButton(self.edit_bar, text="Undo", width=70, command=self._undo, state="disabled")
        self.undo_btn.pack(side="left", padx=(0, 4))
        self.redo_btn = ctk.CTkButton(self.edit_bar, text="Redo", width=70, command=self._redo, state="disabled")
        self.redo_btn.pack(side="left", padx=(0, 12))
        ctk.CTkButton(self.edit_bar, text="Reset layout", width=100, fg_color="gray30", hover_color="gray20",
                      command=lambda: self._edit_all(lp_edit.reset_layout, "Layout reset")).pack(side="left", padx=(0, 4))
        ctk.CTkButton(self.edit_bar, text="Reset styles", width=100, fg_color="gray30", hover_color="gray20",
                      command=lambda: self._edit_all(lp_edit.reset_styles, "Styles reset")).pack(side="left", padx=(0, 4))
        self.status_label = ctk.CTkLabel(prof, text=EDIT_HINT, text_color="gray60",
                                         font=ctk.CTkFont(size=11), anchor="w")
        self.status_label.grid(row=2, column=0, columnspan=2, sticky="ew", padx=6, pady=(2, 0))

        self.plot_panel = PagePanel(prof, self.spec.page.width_cm, self.spec.page.height_cm,
                                    on_save=self._export_dialog, on_home=self._view_home)
        self.plot_panel.grid(row=1, column=0, sticky="nsew")
        self.plot_panel.canvas.mpl_connect("button_release_event", self._on_canvas_release)
        self.controller = LPController(
            self.plot_panel.canvas, is_navigating=self.plot_panel.is_navigating,
            on_select=self._on_select, on_commit=self._commit, on_activate=self._on_activate,
            on_context=self._on_context, on_chainage=self._on_chainage, on_undo=self._undo, on_redo=self._redo)

        self.format_panel = FormatPanel(prof, self)
        self.format_panel.grid(row=1, column=1, sticky="ns", padx=(6, 0))
        self.format_panel.collapse()                  # opens on double-click, "Format..." or the button
        ctk.CTkButton(self.edit_bar, text="Format panel", width=110, fg_color="gray30", hover_color="gray20",
                      command=self.format_panel.toggle).pack(side="left", padx=(8, 4))

        styles_btn = ctk.CTkButton(self.edit_bar, text="Styles...", width=80, fg_color="gray30", hover_color="gray20")
        styles_btn.configure(command=lambda: self._styles_menu(styles_btn))
        styles_btn.pack(side="left", padx=(0, 4))

        ctk.CTkButton(self.edit_bar, text="Auto-arrange", width=100, fg_color="gray30", hover_color="gray20",
                      command=self._auto_arrange).pack(side="left", padx=(0, 4))

        lines_btn = ctk.CTkButton(self.edit_bar, text="Lines...", width=70, fg_color="gray30", hover_color="gray20")
        lines_btn.configure(command=lambda: self._lines_menu(lines_btn))
        lines_btn.pack(side="left", padx=(0, 4))

        map_top = ctk.CTkFrame(tab_map, fg_color="transparent")
        map_top.pack(fill="x", pady=(4, 4))
        ctk.CTkLabel(map_top, text="Geometry from:").pack(side="left")
        self.map_ref_menu = ctk.CTkOptionMenu(map_top, values=["(none)"], width=200,
                                              command=lambda _v: self._draw_map())
        self.map_ref_menu.pack(side="left", padx=6)
        ctk.CTkButton(map_top, text="Redraw", width=80, command=self._draw_map).pack(side="left")
        ctk.CTkButton(map_top, text="Clear selection", width=110, fg_color="gray30", hover_color="gray20",
                      command=self._map_clear_selection).pack(side="left", padx=6)
        ctk.CTkLabel(map_top,
                     text="Click a reach: adds to the path (if path mode is on) or sets it as the single reach.",
                     text_color="gray60", font=ctk.CTkFont(size=10)).pack(side="left", padx=10)

        self.map_panel = MplPanel(tab_map, figsize=(10, 6))
        self.map_panel.pack(fill="both", expand=True)
        self._map_geometry = {}
        self._map_cid = None

    # ------------------------------------------------------------------ #
    def on_show(self):
        res_names = self.state_obj.res_files()
        xns_names = ["(none)"] + self.state_obj.xns_files()
        self.xns_menu.configure(values=xns_names)
        if self.xns_menu.get() not in xns_names:
            self.xns_menu.set(xns_names[0])

        # union of reach names across loaded res files
        reaches = set()
        for n in res_names:
            reaches.update(self.state_obj.files[n]["metadata"].get("reach_names", []))
        reaches = sorted(reaches) or ["(none)"]
        self.reach_menu.configure(values=reaches)
        if self.reach_menu.get() not in reaches:
            self.reach_menu.set(reaches[0])
        self.path_add_menu.configure(values=reaches)
        if self.path_add_menu.get() not in reaches:
            self.path_add_menu.set(reaches[0])
        map_names = res_names or ["(none)"]
        self.map_ref_menu.configure(values=map_names)
        if self.map_ref_menu.get() not in map_names:
            self.map_ref_menu.set(map_names[0])
        self._draw_map()

        # rebuild scenario rows to match currently loaded res files
        existing = {r.file_name: r.label_menu.get() for r in self.scenario_rows}
        for r in self.scenario_rows:
            r.destroy()
        self.scenario_rows = []
        for n in res_names:
            row = ScenarioRow(self.scenario_container, n)
            row.pack(fill="x", pady=2)
            if n in existing:
                row.label_menu.set(existing[n])
            self.scenario_rows.append(row)

        self._refresh_style_menu()

    def _add_bridge(self):
        row = BridgeRow(self.bridge_container, self._remove_bridge)
        row.pack(fill="x", pady=2)
        self.bridge_rows.append(row)

    def _remove_bridge(self, row):
        row.destroy()
        self.bridge_rows.remove(row)

    def _add_settlement(self):
        row = SettlementRow(self.settlement_container, self._remove_settlement)
        row.pack(fill="x", pady=2)
        self.settlement_rows.append(row)

    def _remove_settlement(self, row):
        row.destroy()
        self.settlement_rows.remove(row)

    def _path_add(self):
        reach = self.path_add_menu.get()
        if reach and reach != "(none)":
            self.reach_path.append(reach)
            self.path_listbox.insert("end", reach)
        self._draw_map()

    def _path_move(self, delta: int):
        sel = self.path_listbox.curselection()
        if not sel:
            return
        i = sel[0]
        j = i + delta
        if 0 <= j < len(self.reach_path):
            self.reach_path[i], self.reach_path[j] = self.reach_path[j], self.reach_path[i]
            self.path_listbox.delete(0, "end")
            for r in self.reach_path:
                self.path_listbox.insert("end", r)
            self.path_listbox.selection_set(j)
        self._draw_map()

    def _path_remove(self):
        sel = self.path_listbox.curselection()
        if not sel:
            return
        i = sel[0]
        del self.reach_path[i]
        self.path_listbox.delete(i)
        self._draw_map()

    def _path_clear(self):
        self.reach_path = []
        self.path_listbox.delete(0, "end")

    # ------------------------------------------------------------------ #
    # Network map: click a reach to pick it, like MIKE View's plot-selection
    def _draw_map(self):
        name = self.map_ref_menu.get()
        fd = self.state_obj.files.get(name)
        if not fd or fd["type"] != "res1d_type":
            return
        reach_names = fd["metadata"].get("reach_names", [])
        geometry = get_network_geometry(fd, reach_names)

        self.map_panel.clear()
        ax = self.map_panel.fig.add_subplot(111)
        self._map_geometry = {}

        selected = set(self.reach_path) if self.path_mode.get() else {self.reach_menu.get()}
        for reach, (x, y) in geometry.items():
            self._map_geometry[reach] = (x, y)
            is_sel = reach in selected
            ax.plot(x, y, color="#7030A0" if is_sel else "#4472C4",
                    lw=2.4 if is_sel else 1.3, alpha=1.0 if is_sel else 0.75)
            mx, my = x[len(x) // 2], y[len(y) // 2]
            if is_sel and self.path_mode.get() and reach in self.reach_path:
                order = self.reach_path.index(reach) + 1
                ax.annotate(str(order), (mx, my), fontsize=9, fontweight="bold", color="white",
                            ha="center", va="center",
                            bbox=dict(boxstyle="circle", fc="#7030A0", ec="none"))
            else:
                ax.annotate(reach, (mx, my), fontsize=6.5, color="#333333", ha="center", va="bottom")

        ax.set_aspect("equal")
        ax.set_xlabel("X")
        ax.set_ylabel("Y")
        ax.set_title("Click a reach to select it", fontsize=11, fontweight="bold")
        ax.grid(alpha=0.25, ls="--")
        self.map_panel.draw()

        if self._map_cid is not None:
            try:
                self.map_panel.canvas.mpl_disconnect(self._map_cid)
            except Exception:
                pass
        self._map_cid = self.map_panel.canvas.mpl_connect("button_press_event", self._on_map_click)

    def _on_map_click(self, event):
        """Resolve a click to the SINGLE nearest reach (by pixel distance),
        rather than relying on matplotlib's per-artist picker - which can
        fire for several overlapping/nearby lines at once right where two
        reaches join, and was the source of ambiguous/duplicate picks near
        junctions. Also skips clicks that don't land close to any reach."""
        if event.inaxes is None or event.xdata is None or event.button != 1:
            return
        ax = event.inaxes
        click_disp = ax.transData.transform((event.xdata, event.ydata))

        best_reach, best_dist = None, None
        for reach, (x, y) in self._map_geometry.items():
            pts_disp = ax.transData.transform(np.column_stack([x, y]))
            d = float(np.min(np.hypot(pts_disp[:, 0] - click_disp[0], pts_disp[:, 1] - click_disp[1])))
            if best_dist is None or d < best_dist:
                best_dist, best_reach = d, reach

        if best_reach is None or best_dist > 15:  # pixels - ignore clicks in empty space
            return
        self._select_reach_from_map(best_reach)

    def _select_reach_from_map(self, reach: str):
        if self.path_mode.get():
            if reach in self.reach_path:
                return  # already in the path - ignore instead of adding a duplicate
            self.reach_path.append(reach)
            self.path_listbox.insert("end", reach)
        else:
            self.reach_menu.set(reach)
        self._draw_map()

    def _map_clear_selection(self):
        if self.path_mode.get():
            self._path_clear()
        self._draw_map()

    # ------------------------------------------------------------------ #
    # Setup panel <-> spec
    def _collect_scenarios(self) -> dict:
        out = {}
        for row in self.scenario_rows:
            if row.enabled.get() and row.label_menu.get() != "(skip)":
                out[row.label_menu.get()] = self.state_obj.files[row.file_name]
        return out

    @staticmethod
    def _parse_ref_lines(txt: str, kind: str) -> list:
        out = []
        for line in (txt or "").splitlines():
            parts = [p.strip() for p in line.strip().split(",", 1)]
            try:
                val = float(parts[0])
            except ValueError:
                continue
            lbl = parts[1] if len(parts) > 1 and parts[1] else (f"{val:g} m" if kind == "h" else f"ch {val:g}")
            out.append({"kind": kind, "value": val, "label": lbl})
        return out

    def _collect_ref_lines(self) -> list:
        return (self._parse_ref_lines(self.href_text.get("1.0", "end"), "h")
                + self._parse_ref_lines(self.vref_text.get("1.0", "end"), "v"))

    def _sync_spec_from_setup(self):
        """Copy the Setup panel (left) into self.spec, keeping each item's id, offsets and styles."""
        s = self.spec
        s.title.text = self.title_entry.get()
        s.display.mode = "template" if self.template_mode.get() else "plain"
        s.display.show_chainage_labels = bool(self.chainage_labels.get())
        menu = self.legend_menu.get()
        if menu != self._legend_menu_seen:        # the user picked a preset in the Setup menu
            lp_edit.apply_edit(s, "legend", "position", menu)
            self._legend_menu_seen = menu
        old = {b.id: b for b in s.bridges}
        bridges = []
        for row in self.bridge_rows:
            try:
                m = float(row.chainage_m.get())
            except ValueError:
                continue
            b = old.get(row.item_id) or Bridge(id=row.item_id)
            b.name, b.m = row.name.get().strip() or "Bridge", m

            for attr in ("soffit", "deck"):
                text = getattr(row, attr).get().strip()
                try:
                    setattr(b, attr, float(text) if text else None)
                except ValueError:
                    setattr(b, attr, None)
            bridges.append(b)
        s.bridges = bridges
        old = {p.id: p for p in s.pois}
        pois = []
        for row in self.settlement_rows:
            try:
                m = float(row.chainage_m.get())
            except ValueError:
                continue
            p = old.get(row.item_id) or Poi(id=row.item_id)
            p.name, p.m = row.name.get().strip() or "POI", m
            p.kind, p.note = row.type_menu.get(), row.note.get().strip()
            pois.append(p)
        s.pois = pois
        old = {r.id: r for r in s.ref_lines}
        refs = []
        for rl in self._collect_ref_lines():
            rid = ref_line_id(rl["kind"], rl["value"], rl["label"])
            refs.append(old.get(rid) or RefLine(id=rid, kind=rl["kind"], value=rl["value"], label=rl["label"]))
        s.ref_lines = refs

    def _widgets_from_spec(self):
        """Show self.spec in the Setup panel (after undo/redo, opening a set-up, Format panel edits)."""
        s = self.spec
        self.title_entry.delete(0, "end")
        self.title_entry.insert(0, s.title.text or "")
        (self.template_mode.select if s.display.mode == "template" else self.template_mode.deselect)()
        (self.chainage_labels.select if s.display.show_chainage_labels else self.chainage_labels.deselect)()
        if s.legend.position in LEGEND_POSITIONS:
            self.legend_menu.set(s.legend.position)
        self._legend_menu_seen = self.legend_menu.get()
        for row in self.bridge_rows + self.settlement_rows:
            row.destroy()
        self.bridge_rows, self.settlement_rows = [], []
        for b in s.bridges:
            row = BridgeRow(self.bridge_container, self._remove_bridge, item_id=b.id)
            row.name.insert(0, b.name)
            row.chainage_m.insert(0, f"{b.m:g}")

            if b.soffit is not None:
                row.soffit.insert(0, f"{b.soffit:g}")
            if b.deck is not None:
                row.deck.insert(0, f"{b.deck:g}")
            row.pack(fill="x", pady=2)
            self.bridge_rows.append(row)
        for p in s.pois:
            row = SettlementRow(self.settlement_container, self._remove_settlement, item_id=p.id)
            row.name.insert(0, p.name)
            row.chainage_m.insert(0, f"{p.m:g}")
            row.type_menu.set(p.kind if p.kind in POI_TYPES else POI_TYPES[0])
            row.note.insert(0, p.note)
            row.pack(fill="x", pady=2)
            self.settlement_rows.append(row)
        for box, kind in ((self.href_text, "h"), (self.vref_text, "v")):
            box.delete("1.0", "end")
            box.insert("1.0", "\n".join(f"{r.value:g}, {r.label}" for r in s.ref_lines if r.kind == kind))

    def _display_changed(self):
        """Template / chainage-label / legend controls in the Setup panel apply straight away."""
        self._sync_spec_from_setup()
        if self._last_df is not None:
            self._commit("Display options changed")

    # ------------------------------------------------------------------ #
    # plot, render, commit, undo
    def _plot(self):
        scenarios = self._collect_scenarios()
        if not scenarios:
            show_error(self, "No scenarios", "Map at least one result file to an ARI series.")
            return
        xns_name = self.xns_menu.get()
        xns_fd = self.state_obj.files.get(xns_name) if xns_name != "(none)" else None

        use_path = self.path_mode.get() and len(self.reach_path) > 0
        if use_path:
            df, boundaries = build_multi_reach_profile_table(scenarios, self.reach_path, xns_fd)
            label = " -> ".join(self.reach_path)
        else:
            reach = self.reach_menu.get()
            df = build_profile_table(scenarios, reach, xns_fd)
            boundaries = None
            label = reach

        if df.empty:
            show_error(self, "No data", f"Could not extract a profile for '{label}'.")
            return
        self._last_df = df
        self._last_boundaries = boundaries
        self.state_obj.last_profile = df

        self._sync_spec_from_setup()
        if label != self._last_label:              # another reach or path: drop the last one's zoom
            for a in (self.spec.xaxis, self.spec.yaxis):
                a.vmin = a.vmax = None
            self._last_label = label
        if self.spec.page.margins_mode == "auto":
            self.spec.page.margins_cm = None       # refit the margins to this plot
        first = self._registry is None
        self._render()
        if first:
            self.undo.reset(self._state())
        else:
            self.undo.push(self._state())
        self._update_edit_buttons()

    def _render(self):
        """Draw self.spec on the page. Every change ends here."""
        if self._last_df is None:
            return
        panel = self.plot_panel
        if (panel.width_cm, panel.height_cm) != (self.spec.page.width_cm, self.spec.page.height_cm):
            panel.set_page_size(self.spec.page.width_cm, self.spec.page.height_cm)
        fig = panel.fig
        fig.clear()
        ax = fig.add_subplot(111)
        self._registry = render_profile(ax, self._last_df, self.spec, self._last_boundaries)
        key = self._layout_key()
        if self.spec.page.margins_mode == "auto" and key != self._layout_key_seen:
            self.spec.page.margins_cm = None           # legend/titles/fonts changed: refit the margins
        self._layout_key_seen = key
        layout_page(fig, self.spec)
        panel.toolbar.update()                     # forget pan/zoom history of the old axes
        self.controller.set_registry(self._registry)
        if self.format_panel is not None:
            self.format_panel.refresh()
        if self._registry.unused:
            self.status_label.configure(text="Not used in this plot: " + "; ".join(self._registry.unused))
        panel.draw()

    def _layout_key(self) -> tuple:
        """What the auto margins depend on: the legend entries and their look, the titles and the
        fonts. Moving icons, labels or the legend is not part of it, so a drag never refits."""
        s = self.spec
        lg = self._registry.ax.get_legend() if self._registry is not None else None
        entries = tuple(t.get_text() for t in lg.get_texts()) if lg is not None else ()
        legend = ("custom" if s.legend.position == "custom" else s.legend.position, s.legend.ncol,
                  s.legend.fontsize, s.legend.frame, s.legend.title, s.legend.show_symbol_key, entries)
        axes = tuple((a.title.text, a.title.size, a.title.bold, a.tick_size, a.decimals, a.thousands)
                     for a in (s.xaxis, s.yaxis))
        return (legend, axes, (s.title.text, s.title.size, s.title.bold), s.display.font_family, s.display.mode)

    def _state(self) -> dict:
        return {"spec": spec_to_dict(self.spec),
                "items": {"table": list(self.items_table), "reach": dict(self._item_reach),
                          "imported": list(self._imported_ids)}}

    def _commit(self, what: str = "Changed", setup_changed: bool = False):
        """Record the change for undo and redraw. Called after every edit (drag, Format panel, menus).
        setup_changed: the edit touched something the Setup panel shows (names, chainages, title...)."""
        if setup_changed:
            self._widgets_from_spec()
        self.undo.push(self._state())
        self._render()
        self._update_edit_buttons()
        if not (self._registry and self._registry.unused):
            self.status_label.configure(text=f"{what}  -  Ctrl+Z to undo")

    def _update_edit_buttons(self):
        self.undo_btn.configure(state="normal" if self.undo.can_undo() else "disabled")
        self.redo_btn.configure(state="normal" if self.undo.can_redo() else "disabled")

    def _undo(self):
        state = self.undo.undo()
        if state is not None:
            self._restore(state, "Undone")

    def _redo(self):
        state = self.undo.redo()
        if state is not None:
            self._restore(state, "Redone")

    def _restore(self, state: dict, what: str):
        self.spec = spec_from_dict(state["spec"])
        items = state.get("items")
        if items is not None:                         # the imported table goes back with Undo too
            self.items_table = list(items["table"])
            self._item_reach = dict(items["reach"])
            self._imported_ids = list(items["imported"])
        self._widgets_from_spec()
        self._render()
        self._update_edit_buttons()
        self.status_label.configure(text=what)

    # ------------------------------------------------------------------ #
    # controller callbacks (mouse/keyboard on the figure)
    def _on_select(self, item_ids):
        if self.format_panel is not None:
            self.format_panel.show(item_ids)
        elif self._registry is not None and item_ids:
            self.status_label.configure(text=", ".join(self._registry.items.get(i, i) for i in item_ids))

    def _on_activate(self, item_id):
        """Double-click or "Format...": show the item in the Format panel (Stage 4)."""
        if self.format_panel is not None:
            self.format_panel.expand()
            self.format_panel.show([item_id])

    def _on_chainage(self, item_id, m):
        """Ctrl+drag moved a bridge/POI along the river: show the new chainage in its Setup row."""
        key = lp_edit.item_kind(item_id)[1]
        for row in self.bridge_rows + self.settlement_rows:
            if row.item_id == key:
                row.chainage_m.delete(0, "end")
                row.chainage_m.insert(0, f"{m:g}")

    def _on_context(self, item_id, event):
        menu = tk.Menu(self, tearoff=0)
        if item_id is not None:
            kind = lp_edit.item_kind(item_id)[0]
            menu.add_command(label="Format...", command=lambda: self._on_activate(item_id))
            if kind in ("poi", "bridge", "ref", "chainage", "symbolkey", "legend"):
                menu.add_command(label="Reset position",
                                 command=lambda: self._edit_one(lp_edit.reset_item, item_id, "Position reset"))
            if kind in ("poi", "bridge", "ref", "chainage"):
                locked = bool(lp_edit.get_value(self.spec, item_id, "locked"))
                menu.add_command(label="Unlock" if locked else "Lock",
                                 command=lambda: self._set_field(item_id, "locked", not locked))
                menu.add_command(label="Hide", command=lambda: self._set_field(item_id, "hidden", True))
            elif kind == "series":
                menu.add_command(label="Hide line", command=lambda: self._set_field(item_id, "visible", False))
            menu.add_separator()
        if self.spec.display.show_chainage_labels:
            menu.add_command(label="Thin chainage labels", command=self._thin_chainage_labels)
        menu.add_command(label="Reset layout (all positions)",
                         command=lambda: self._edit_all(lp_edit.reset_layout, "Layout reset"))
        menu.add_command(label="Show hidden items", command=self._show_hidden)
        gui = getattr(event, "guiEvent", None)
        if gui is not None:
            try:
                menu.tk_popup(gui.x_root, gui.y_root)
            finally:
                menu.grab_release()

    def _set_field(self, item_id, field, value):
        try:
            lp_edit.apply_edit(self.spec, item_id, field, value)
        except ValueError as e:
            show_error(self, "Not changed", str(e))
            return
        self._commit(f"{field.capitalize()} changed")

    def _edit_one(self, fn, item_id, what):
        fn(self.spec, item_id)
        self._commit(what)

    def _edit_all(self, fn, what):
        fn(self.spec)
        if self._last_df is not None:
            self._commit(what)

    def _show_hidden(self):
        s = self.spec
        for o in s.pois + s.bridges + s.ref_lines:
            o.hidden = False
        for st in s.series.values():
            st.visible = True
        for o in s.chainage_labels.values():
            o.hidden = False
        if s.legend.position == "hidden":
            s.legend.position = "bottom"
        self._commit("Hidden items shown", setup_changed=True)

    # ------------------------------------------------------------------ #
    # toolbar pan/zoom and Home
    def _on_canvas_release(self, _event):
        if self._registry is not None and self.plot_panel.is_navigating():
            self.after_idle(self._store_view)      # after the toolbar has applied its pan/zoom

    def _store_view(self):
        """Pan/zoom is part of the figure (what you see is what you export): store the limits."""
        if self._registry is None:
            return
        ax = self._registry.ax
        (x0, x1), (y0, y1) = ax.get_xlim(), ax.get_ylim()
        s = self.spec
        if (s.xaxis.vmin, s.xaxis.vmax, s.yaxis.vmin, s.yaxis.vmax) == tuple(round(float(v), 3) for v in (x0, x1, y0, y1)):
            return
        s.xaxis.vmin, s.xaxis.vmax = round(float(x0), 3), round(float(x1), 3)
        s.yaxis.vmin, s.yaxis.vmax = round(float(y0), 3), round(float(y1), 3)
        self._commit("Zoomed")

    def _view_home(self):
        for a in (self.spec.xaxis, self.spec.yaxis):
            a.vmin = a.vmax = None
        if self._last_df is not None:
            self._commit("Zoom reset")

    # ------------------------------------------------------------------ #
    # exports
    def _export_to(self, path, dpi=None, fmt=None):
        """Write the figure to `path` at the page size in the spec (used by the export dialog and tests)."""
        return export_figure(self._last_df, self.spec, path, self._last_boundaries, dpi=dpi, fmt=fmt)

    def _export_dialog(self):
        if self._last_df is None:
            show_error(self, "Nothing to export", "Plot a profile first.")
            return
        ExportDialog(self, self.spec, self._export_to)

    def _save_image(self):
        self._export_dialog()

    def _items_rows(self) -> list:
        """Bridges and POIs as table rows (same columns as the F9 bridge/POI table)."""
        reach = self._last_label or ""
        rows = [{"kind": "bridge", "name": b.name, "m": b.m, "note": "", "reach": reach,
                 "soffit": b.soffit, "deck": b.deck} for b in self.spec.bridges]
        rows += [{"kind": p.kind, "name": p.name, "m": p.m, "note": p.note, "reach": reach,
                  "soffit": None, "deck": None} for p in self.spec.pois]
        return rows

    def _export_excel_native_chart(self):
        if self._last_df is None:
            show_error(self, "Nothing to export", "Plot a profile first.")
            return
        path = pick_save_path("profile_chart.xlsx", [("Excel", "*.xlsx")])
        if not path:
            return
        df, computed = with_computed_series(self._last_df, self.spec)
        keep = [c for c in df.columns if self.spec.series.get(c) is None or self.spec.series[c].visible]
        names, styles = {}, {}
        for c in keep:
            st = self.spec.series.get(c)
            names[c] = st.label if st is not None and st.label else c
            styles[names[c]] = excel_style_for(c, self.spec, computed)
        extra = {}
        if self._last_boundaries:
            extra["Reach boundaries"] = pd.DataFrame(self._last_boundaries)
        items = self._items_rows()
        if items:
            extra["Bridges and POIs"] = pd.DataFrame(items).rename(columns={
                "kind": "Type", "name": "Name", "m": "Chainage (m)", "note": "Note", "reach": "Reach",
                "soffit": "Soffit", "deck": "Deck"})
        export_excel_native_chart(
            path, df[keep].rename(columns=names),
            chart_title=self.spec.title.text or "",
            x_label=self.spec.xaxis.title.text or "Distance along River (m)",
            y_label=self.spec.yaxis.title.text or "Water Level (mRL)",
            style_for=lambda name: styles.get(name), extra_sheets=extra or None,
        )
        show_info(self, "Saved", f"Wrote {path}\n\n(the chart is a real Excel chart - "
                                  "click it to edit colors, add trendlines, resize, etc.)")

    def _batch_spec(self, base, reach: str, title_base: str):
        """The spec for one reach in Batch: the current look, that reach's title, no zoom, margins refitted."""
        s = clone(base)
        s.title.text = f"{title_base} - {reach}"
        for a in (s.xaxis, s.yaxis):
            a.vmin = a.vmax = None
        if s.page.margins_mode == "auto":
            s.page.margins_cm = None
        for r in self.items_table:                   # imported table rows that name this reach
            if r["reach"] and r["reach"].lower() == reach.lower():
                if r["kind"] == "bridge":
                    s.bridges.append(Bridge(name=r["name"], m=r["m"], soffit=r["soffit"], deck=r["deck"]))
                else:
                    s.pois.append(Poi(name=r["name"], m=r["m"], kind=r["kind"], note=r["note"]))
        return s

    # ------------------------------------------------------------------ #
    # set-ups and styles
    def _setup_inputs(self) -> dict:
        """Everything a set-up file needs besides the spec: reach/path, files, ARI labels, and
        the imported bridge/POI table (Stage 6, F9; empty until then)."""
        files = self.state_obj.files
        xns = self.xns_menu.get()
        return {"reach": self.reach_menu.get(), "path_mode": bool(self.path_mode.get()),
                "path": list(self.reach_path),
                "xns_path": files[xns]["path"] if xns in files else None,
                "scenarios": [{"path": files[r.file_name]["path"], "label": r.label_menu.get(),
                               "enabled": bool(r.enabled.get())} for r in self.scenario_rows],
                "batch_annotate": bool(self.batch_annotate.get()),
                "items_table": list(getattr(self, "items_table", [])),
                "item_reach": dict(getattr(self, "_item_reach", {})),
                "imported_ids": list(self._imported_ids)}

    def _save_setup_to(self, path):
        self._sync_spec_from_setup()
        save_setup(path, self._setup_inputs(), self.spec)

    def _save_setup(self):
        first = next((r for r in self.scenario_rows if r.enabled.get()), None)
        folder = os.path.dirname(self.state_obj.files[first.file_name]["path"]) if first else None
        name = ("path" if self.path_mode.get() else self.reach_menu.get()) + SETUP_EXT
        path = filedialog.asksaveasfilename(initialdir=folder, initialfile=name, defaultextension=SETUP_EXT,
                                            filetypes=[("LP set-up", "*" + SETUP_EXT)])
        if path:
            self._save_setup_to(path)
            show_info(self, "Saved", f"Set-up saved to {path}")

    def _open_setup_from(self, path) -> list:
        """Load a set-up: loads its result files if needed, restores mapping, reach and spec,
        and plots. Returns a list of problems (missing files); raises LPFileError for a bad file."""
        inputs, spec = load_setup(path)
        problems = []
        by_path = {os.path.normcase(os.path.abspath(fd["path"])): name
                   for name, fd in self.state_obj.files.items() if fd.get("path")}

        def ensure(p):
            if not p:
                return None
            key = os.path.normcase(os.path.abspath(p))
            if key in by_path:
                return by_path[key]
            if not os.path.isfile(p):
                problems.append(f"missing file: {p}")
                return None
            fd = load_file(p)
            if fd.get("error"):
                problems.append(f"{os.path.basename(p)}: {fd['error']}")
                return None
            by_path[key] = self.state_obj.add_file(fd)
            return by_path[key]

        mapping = {}
        for sc in inputs.get("scenarios", []):
            name = ensure(sc.get("path"))
            if name:
                mapping[name] = sc
        xns_name = ensure(inputs.get("xns_path"))
        self.on_show()                               # menus and scenario rows for the loaded files
        for row in self.scenario_rows:
            sc = mapping.get(row.file_name)
            if sc is None:
                row.enabled.deselect()
                continue
            row.label_menu.set(sc.get("label", "(skip)"))
            (row.enabled.select if sc.get("enabled", True) else row.enabled.deselect)()
        if xns_name:
            self.xns_menu.set(xns_name)
        if inputs.get("reach") in self.reach_menu.cget("values"):
            self.reach_menu.set(inputs["reach"])
        (self.path_mode.select if inputs.get("path_mode") else self.path_mode.deselect)()
        self.reach_path = list(inputs.get("path", []))
        self.path_listbox.delete(0, "end")
        for r in self.reach_path:
            self.path_listbox.insert("end", r)
        (self.batch_annotate.select if inputs.get("batch_annotate") else self.batch_annotate.deselect)()
        self.items_table = list(inputs.get("items_table", []))
        self._item_reach = dict(inputs.get("item_reach", {}))
        self._imported_ids = list(inputs.get("imported_ids", []))
        self.spec = spec
        self._widgets_from_spec()
        use_path = self.path_mode.get() and self.reach_path
        self._last_label = " -> ".join(self.reach_path) if use_path else self.reach_menu.get()   # keep its zoom
        if mapping:
            self._plot()
        return problems

    def _open_setup(self):
        path = filedialog.askopenfilename(filetypes=[("LP set-up", "*" + SETUP_EXT), ("All files", "*.*")])
        if not path:
            return
        try:
            problems = self._open_setup_from(path)
        except LPFileError as e:
            show_error(self, "Cannot open", str(e))
            return
        if problems:
            show_info(self, "Opened with problems", "\n".join(problems))

    def _style_choices(self) -> dict:
        """{name: template}: the two built-in styles plus the files in the styles folder."""
        out = dict(builtin_templates())
        for name, p in list_templates().items():
            try:
                out[name] = load_template(p)
            except LPFileError:
                pass
        return out

    def _refresh_style_menu(self):
        names = [CURRENT_STYLE] + list(self._style_choices())
        self.batch_style_menu.configure(values=names)
        if self.batch_style_menu.get() not in names:
            self.batch_style_menu.set(CURRENT_STYLE)

    def _save_style_as(self, name) -> str:
        path = save_template(name, extract_template(self.spec, name))
        self._refresh_style_menu()
        return path

    def _apply_style(self, name, parts):
        template = self._style_choices().get(name)
        if template is None:
            show_error(self, "No such style", name)
            return
        self.spec = apply_template(self.spec, template, parts)
        self._commit(f"Style '{name}' applied", setup_changed=True)

    def _apply_style_dialog(self):
        return ApplyStyleDialog(self)

    def _styles_menu(self, button):
        menu = tk.Menu(self, tearoff=0)
        menu.add_command(label="Save current style as...", command=self._save_style)
        menu.add_command(label="Apply a style...", command=self._apply_style_dialog)
        menu.add_separator()
        menu.add_command(label=f"Styles folder... ({templates_dir()})", command=self._choose_styles_folder)
        menu.tk_popup(button.winfo_rootx(), button.winfo_rooty() + button.winfo_height())

    def _save_style(self):
        name = ctk.CTkInputDialog(text="Name for this style:", title="Save style").get_input()
        if name and name.strip():
            path = self._save_style_as(name.strip())
            show_info(self, "Saved", f"Style saved to {path}")

    def _choose_styles_folder(self):
        folder = filedialog.askdirectory(title="Folder for shared LP styles (e.g. on the team drive)")
        if folder:
            set_templates_dir(folder)
            self._refresh_style_menu()

    def _batch_base(self):
        """The spec Batch starts from: the current figure, or the style chosen for Batch."""
        self._sync_spec_from_setup()
        base = clone(self.spec)
        style = self.batch_style_menu.get()
        if style != CURRENT_STYLE:
            template = self._style_choices().get(style)
            if template is not None:
                base = apply_template(base, template, TEMPLATE_PARTS)
        if not self.batch_annotate.get():
            base.bridges, base.pois = [], []
        base.bridges = [b for b in base.bridges if b.id not in self._item_reach]
        base.pois = [p for p in base.pois if p.id not in self._item_reach]
        return base

    # ------------------------------------------------------------------ #
    # bridge/POI tables (F9)
    def _import_items_from(self, path) -> list:
        """Add the table's bridges/POIs for this reach (and rows without a reach) to the Setup;
        keep all rows so Batch can give every reach its own. Returns the problems found."""
        rows, problems = read_items_table(path)
        self._sync_spec_from_setup()
        old = set(self._imported_ids)                 # a new import replaces the last one's rows
        self.spec.bridges = [b for b in self.spec.bridges if b.id not in old]
        self.spec.pois = [p for p in self.spec.pois if p.id not in old]
        self._item_reach = {k: v for k, v in self._item_reach.items() if k not in old}
        self._imported_ids = []
        self.items_table = rows
        reach = None if (self.path_mode.get() and self.reach_path) else self.reach_menu.get()
        for r in rows:
            named = bool(r["reach"])
            if named and (reach is None or r["reach"].lower() != reach.lower()):
                continue
            if r["kind"] == "bridge":
                item = Bridge(name=r["name"], m=r["m"], soffit=r["soffit"], deck=r["deck"])
                self.spec.bridges.append(item)
            else:
                item = Poi(name=r["name"], m=r["m"], kind=r["kind"], note=r["note"])
                self.spec.pois.append(item)
            self._imported_ids.append(item.id)
            if named:
                self._item_reach[item.id] = r["reach"]
        self._widgets_from_spec()
        if self._last_df is not None:
            self._commit("Table imported")
        return problems

    def _import_items(self):
        path = filedialog.askopenfilename(filetypes=[("Excel or CSV", "*.xlsx *.csv")])
        if not path:
            return
        try:
            problems = self._import_items_from(path)
        except LPFileError as e:
            show_error(self, "Cannot import", str(e))
            return
        if problems:
            show_info(self, "Some rows were skipped", "\n".join(problems[:20]))

    def _export_items_to(self, path):
        """The Setup's bridges/POIs (Reach = the reach they belong to; empty in path mode) plus the
        imported rows kept for other reaches, so exporting and importing again loses nothing."""
        self._sync_spec_from_setup()
        here = "" if (self.path_mode.get() and self.reach_path) else self.reach_menu.get()
        rows = [dict(r) for r in self._items_rows()]
        for r, item in zip(rows, self.spec.bridges + self.spec.pois):
            r["reach"] = self._item_reach.get(item.id, here)
        shown = {r["reach"].lower() for r in rows if r["reach"]}
        rows += [dict(r) for r in self.items_table if r["reach"] and r["reach"].lower() not in shown]
        write_items_table(path, rows)

    def _export_items(self):
        path = filedialog.asksaveasfilename(defaultextension=".xlsx", initialfile="bridges_and_pois.xlsx",
                                            filetypes=[("Excel", "*.xlsx"), ("CSV", "*.csv")])
        if path:
            self._export_items_to(path)
            show_info(self, "Saved", f"Wrote {path}")

    # ------------------------------------------------------------------ #
    # auto-arrange (F10)
    def _auto_arrange(self) -> int:
        if self._registry is None:
            return 0
        n = auto_arrange(self.plot_panel.fig, self._registry, self.spec)
        self._commit(f"Auto-arranged {n} item(s)")
        return n

    def _thin_chainage_labels(self) -> int:
        if self._registry is None:
            return 0
        n = thin_chainage_labels(self.plot_panel.fig, self._registry, self.spec)
        self._commit(f"{n} chainage label(s) hidden")
        return n

    # ------------------------------------------------------------------ #
    # freeboard and envelope lines (F12, F13)
    def _plotted_series(self) -> list:
        return [k for k in (self._registry.series_lines if self._registry else {}) if k != DECK_KEY]

    def _add_freeboard(self, base, offset_m, label=None):
        self.spec.freeboard.append(FreeboardLine(base=base, offset_m=float(offset_m), label=label or None))
        self._commit("Freeboard line added")

    def _add_envelope(self, label, members):
        self.spec.envelopes.append(Envelope(label=label or "Envelope", members=list(members)))
        self._commit("Envelope line added")

    def _remove_computed(self, key):
        s = self.spec
        s.freeboard = [f for f in s.freeboard if (f.label or f"{f.base} + {f.offset_m:g} m") != key]
        s.envelopes = [e for e in s.envelopes if e.label != key]
        s.series.pop(key, None)
        self._commit("Line removed")

    def _lines_menu(self, button):
        menu = tk.Menu(self, tearoff=0)
        menu.add_command(label="Add freeboard line...", command=self._freeboard_dialog)
        menu.add_command(label="Add envelope line...", command=self._envelope_dialog)
        menu.tk_popup(button.winfo_rootx(), button.winfo_rooty() + button.winfo_height())

    def _freeboard_dialog(self):
        return FreeboardDialog(self)

    def _envelope_dialog(self):
        return EnvelopeDialog(self)

    def _batch_process(self):
        scenarios = self._collect_scenarios()
        if not scenarios:
            show_error(self, "No scenarios", "Map at least one result file to an ARI series.")
            return

        reaches = [v for v in self.reach_menu.cget("values") if v != "(none)"]
        if not reaches:
            show_error(self, "No reaches", "No reaches available across the loaded result files.")
            return

        outdir = filedialog.askdirectory(title="Choose a folder for the batch output")
        if not outdir:
            return
        outdir = Path(outdir)
        plots_dir = outdir / "plots"
        plots_dir.mkdir(parents=True, exist_ok=True)

        xns_name = self.xns_menu.get()
        xns_fd = self.state_obj.files.get(xns_name) if xns_name != "(none)" else None
        base = self._batch_base()
        title_base = self.title_entry.get() or "Simulated Design Water Level"

        n = len(reaches)
        self.batch_progress.set(0)
        combined_sheets: dict[str, pd.DataFrame] = {}
        ok, skipped = [], []

        for i, reach in enumerate(reaches, start=1):
            self.batch_status.configure(text=f"Processing {i}/{n}: {reach} ...")
            self.batch_progress.set(i / n)
            self.update_idletasks()
            try:
                df = build_profile_table(scenarios, reach, xns_fd)
            except Exception as e:
                skipped.append(f"{reach}: {e}")
                continue
            if df.empty:
                skipped.append(f"{reach}: no data")
                continue

            safe = "".join(c if c.isalnum() or c in "-_" else "_" for c in reach)
            combined_sheets[reach[:31]] = df

            spec_r = self._batch_spec(base, reach, title_base)
            fig, _reg = render_page_figure(df, spec_r, None, dpi=spec_r.export.dpi)
            fig.savefig(plots_dir / f"{safe}_profile.png", dpi=spec_r.export.dpi,
                        transparent=spec_r.page.transparent,
                        facecolor="none" if spec_r.page.transparent else "white")
            export_excel_with_plot(outdir / f"{safe}_profile.xlsx", {"Profile data": df}, fig=fig)
            ok.append(reach)

        if combined_sheets:
            with pd.ExcelWriter(outdir / "all_reaches_combined.xlsx", engine="xlsxwriter") as xw:
                for name, df in combined_sheets.items():
                    df.to_excel(xw, sheet_name=name)

        self.batch_progress.set(1.0)
        summary = f"Done: {len(ok)}/{n} reaches exported to {outdir}"
        if skipped:
            summary += f"\nSkipped {len(skipped)}: " + "; ".join(skipped[:5]) + (" ..." if len(skipped) > 5 else "")
        self.batch_status.configure(text=summary)
        show_info(self, "Batch complete", summary)
