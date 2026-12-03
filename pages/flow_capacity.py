import re
import threading

import customtkinter as ctk
import tkinter as tk
from tkinter import filedialog
from pathlib import Path
import pandas as pd

from ui_widgets import MplPanel, DataFrameTable, pick_save_path, show_error, show_info, export_excel_native_chart
from utils.loaders import read_reach_profile, get_marker_levels_for_reach, read_all_reach_profiles
import utils.flow_capacity as fc
import utils.capacity_export as cx
import utils.malaysia_crs as mc

# Design standards offered in the menu: every band a design event can be held to
# (the first band, "< 2-year ARI", holds no event).  "> 200-year ARI" is the
# standard scale's top band, so it sits in front of the CCF bands.
DESIGN_BANDS = (list(fc.ALL_ARI_CLASSES[1:7]) + [fc.STANDARD_ARI_CLASSES[-1]]
                + list(fc.ALL_ARI_CLASSES[7:]))

NO_EVENT_TEXT = "(select design event)"
EVENT_TEXT = {fc.event_name(ev) + " event": ev for ev in fc.ALL_EVENTS}
WARN_COLOR = "#e0a030"


def _wl_series_name(label, kind="peak"):
    """Legend name of a water-level line: the event, not the band tag."""
    event = fc.event_for_band(label)
    return f"{fc.event_name(event)} {kind} WL" if event is not None else label


def _design_event(band):
    """The design event a standard band asks the bank to hold: the one just
    below the band on the ladder (the 100-200 year band holds the 100-year)."""
    idx = fc.class_index(band)
    return fc.ALL_EVENTS[idx - 1] if idx else None


def _names(events):
    return ", ".join(fc.event_name(e) for e in events)


class FileArIRow(ctk.CTkFrame):
    NAME_PX = 120

    def __init__(self, parent, file_name, event=None, on_change=None):
        super().__init__(parent, fg_color="transparent")
        self.file_name = file_name
        self._on_change = on_change
        self.grid_columnconfigure(0, minsize=self.NAME_PX + 44)
        self.enabled = ctk.CTkCheckBox(self, text=file_name, width=self.NAME_PX + 30, command=self._changed)
        self.enabled.select()
        self.event_menu = ctk.CTkOptionMenu(self, values=[NO_EVENT_TEXT] + list(EVENT_TEXT), width=205,
                                            dynamic_resizing=False, command=lambda _v: self._changed())
        self.band_label = ctk.CTkLabel(self, text="", text_color="gray60", font=ctk.CTkFont(size=11),
                                       anchor="w")
        if ctk.CTkFont().measure(file_name) <= self.NAME_PX:
            self.enabled.grid(row=0, column=0, padx=(4, 10), sticky="w")
            self.event_menu.grid(row=0, column=1)
            self.band_label.grid(row=1, column=1, sticky="w", padx=(4, 0))
        else:
            # A long name gets its own line so it is never cut short (the part
            # that tells runs apart, e.g. Q100 vs Q100CCF, is often mid-name).
            self.enabled.grid(row=0, column=0, columnspan=2, padx=(4, 10), sticky="w")
            self.event_menu.grid(row=1, column=1, pady=(2, 0))
            self.band_label.grid(row=2, column=1, sticky="w", padx=(4, 0), pady=(0, 4))
        self.set_event(event)

    def event(self):
        """The design event id picked for this file, or None."""
        return EVENT_TEXT.get(self.event_menu.get())

    def set_event(self, event):
        text = next((t for t, ev in EVENT_TEXT.items() if ev == event), NO_EVENT_TEXT)
        self.event_menu.set(text)
        # the band a bank falls in when this event is the first to top it
        self.band_label.configure(text=f"-> {fc.closing_band(event)}" if event is not None else "")

    def _changed(self):
        self.set_event(self.event())
        if self._on_change:
            self._on_change()


class FlowCapacityPage(ctk.CTkFrame):
    def __init__(self, parent, state, app=None):
        super().__init__(parent, fg_color="transparent")
        self.state_obj = state
        self.app = app
        self.rows: list[FileArIRow] = []
        self._last_summary = None
        self._last_result = None
        self._last_files = []
        self._last_time_index = None
        self._last_unmapped = []
        self._busy_buttons = []
        self._batch_thread = None
        self._batch_cancel = threading.Event()
        self._batch_prog = {}
        self._batch_outcome = None
        self._batch_label = "Exporting"

        ctk.CTkLabel(self, text="Flow Capacity", font=ctk.CTkFont(size=22, weight="bold")).pack(
            anchor="w", padx=6, pady=(6, 10))

        body = ctk.CTkFrame(self, fg_color="transparent")
        body.pack(fill="both", expand=True, padx=6)
        body.grid_columnconfigure(1, weight=1)
        body.grid_rowconfigure(0, weight=1)

        controls = ctk.CTkScrollableFrame(body, width=380, label_text="Setup")
        self.controls = controls
        controls.grid(row=0, column=0, sticky="nsw", padx=(0, 10))

        r1 = ctk.CTkFrame(controls, fg_color="transparent")
        r1.pack(fill="x", pady=(0, 8))
        ctk.CTkLabel(r1, text="Reach").pack(side="left")
        self.reach_menu = ctk.CTkOptionMenu(r1, values=["(none)"], width=170)
        self.reach_menu.pack(side="left", padx=6)

        r2 = ctk.CTkFrame(controls, fg_color="transparent")
        r2.pack(fill="x", pady=(0, 8))
        ctk.CTkLabel(r2, text="XNS file").pack(side="left")
        self.xns_menu = ctk.CTkOptionMenu(r2, values=["(none)"], width=170)
        self.xns_menu.pack(side="left", padx=6)

        r3 = ctk.CTkFrame(controls, fg_color="transparent")
        r3.pack(fill="x", pady=(0, 8))
        ctk.CTkLabel(r3, text="Sub-segments/gap").pack(side="left")
        self.subdiv_entry = ctk.CTkEntry(r3, width=50)
        self.subdiv_entry.insert(0, "5")
        self.subdiv_entry.pack(side="left", padx=6)

        r4 = ctk.CTkFrame(controls, fg_color="transparent")
        r4.pack(fill="x", pady=(0, 8))
        ctk.CTkLabel(r4, text="Design ARI standard").pack(side="left")
        self.design_menu = ctk.CTkOptionMenu(r4, values=DESIGN_BANDS, width=185, dynamic_resizing=False)
        self.design_menu.set("100-200 year ARI")
        self.design_menu.pack(side="left", padx=6)

        self.peak_check = ctk.CTkCheckBox(controls, text="Peak water level (all timesteps)")
        self.peak_check.select()
        self.peak_check.pack(anchor="w", pady=(0, 8))

        ctk.CTkLabel(controls, text="Map result files -> design event", font=ctk.CTkFont(weight="bold")).pack(
            anchor="w")
        self.row_container = ctk.CTkFrame(controls, fg_color="transparent")
        self.row_container.pack(fill="x", pady=(4, 4))
        self.map_note = ctk.CTkLabel(controls, text="", text_color="gray60", justify="left", wraplength=350)
        self.map_note.pack(anchor="w", pady=(0, 6))

        self.classify_btn = ctk.CTkButton(controls, text="Classify", command=self._classify)
        self.classify_btn.pack(fill="x", pady=(6, 4))
        ctk.CTkButton(controls, text="Export summary CSV", fg_color="gray30", hover_color="gray20",
                      command=self._export).pack(fill="x", pady=(0, 4))
        ctk.CTkButton(controls, text="Export Excel (live chart)", fg_color="gray30", hover_color="gray20",
                      command=self._export_excel_native_chart).pack(fill="x", pady=(0, 4))

        ctk.CTkLabel(controls, text="Styled tables (this reach)", font=ctk.CTkFont(weight="bold")).pack(
            anchor="w", pady=(14, 0))
        r9 = ctk.CTkFrame(controls, fg_color="transparent")
        r9.pack(fill="x", pady=(4, 4))
        ctk.CTkLabel(r9, text="Table title").pack(side="left")
        self.title_entry = ctk.CTkEntry(r9, width=250, placeholder_text="River Flow Capacity of <reach>")
        self.title_entry.pack(side="left", padx=6)
        r10 = ctk.CTkFrame(controls, fg_color="transparent")
        r10.pack(fill="x", pady=(0, 4))
        for text, cmd in (("Excel...", self._export_tables_excel), ("PNG...", self._export_tables_png),
                          ("Detail CSV...", self._export_detail_csv)):
            ctk.CTkButton(r10, text=text, width=110, fg_color="gray30", hover_color="gray20",
                          command=cmd).pack(side="left", padx=(0, 6))
        ctk.CTkLabel(controls, text="Excel / PNG: Left+Right bank and Minimum bank tables, into a folder.",
                     text_color="gray60", wraplength=350, justify="left").pack(anchor="w")

        ctk.CTkLabel(controls, text="Shapefile (for GIS mapping)", font=ctk.CTkFont(weight="bold")).pack(
            anchor="w", pady=(14, 0))
        r5 = ctk.CTkFrame(controls, fg_color="transparent")
        r5.pack(fill="x", pady=(4, 4))
        ctk.CTkLabel(r5, text="Bank").pack(side="left")
        self.shp_bank_menu = ctk.CTkOptionMenu(
            r5, values=["Min bank (governing)", "Left bank", "Right bank"], width=170)
        self.shp_bank_menu.pack(side="left", padx=6)
        ctk.CTkLabel(controls, text="Projection (.prj)").pack(anchor="w")
        self.proj_menu = ctk.CTkOptionMenu(controls, values=list(self.PROJECTION_CHOICES), width=330,
                                           dynamic_resizing=False, command=self._on_projection_change)
        self.proj_menu.set(mc.PROJ_RSO_WEST)
        self.proj_menu.pack(anchor="w", pady=(0, 4))
        r5b = ctk.CTkFrame(controls, fg_color="transparent")
        r5b.pack(fill="x", pady=(0, 2))
        ctk.CTkLabel(r5b, text="Zone", width=60, anchor="w").pack(side="left")
        self.zone_menu = ctk.CTkOptionMenu(r5b, values=[mc.ZONE_NA], width=250, dynamic_resizing=False,
                                           command=lambda _v: self._update_proj_note())
        self.zone_menu.pack(side="left")
        r5c = ctk.CTkFrame(controls, fg_color="transparent")
        r5c.pack(fill="x", pady=(0, 4))
        ctk.CTkLabel(r5c, text="Datum", width=60, anchor="w").pack(side="left")
        self.datum_menu = ctk.CTkOptionMenu(r5c, values=list(mc.DATUMS), width=250, dynamic_resizing=False,
                                            command=lambda _v: self._update_proj_note())
        self.datum_menu.pack(side="left")
        self.proj_note = ctk.CTkLabel(controls, text="", text_color="gray60", wraplength=350, justify="left")
        self.proj_note.pack(anchor="w", pady=(0, 4))
        self._on_projection_change(mc.PROJ_RSO_WEST)
        r6 = ctk.CTkFrame(controls, fg_color="transparent")
        r6.pack(fill="x", pady=(0, 4))
        ctk.CTkLabel(r6, text="EPSG code (overrides)").pack(side="left")
        self.epsg_entry = ctk.CTkEntry(r6, width=90, placeholder_text="e.g. 4326")
        self.epsg_entry.pack(side="left", padx=6)
        ctk.CTkButton(controls, text="Export shapefile (.zip)...", fg_color="#1f6aa5",
                      command=self._export_shapefile).pack(fill="x", pady=(4, 4))

        ctk.CTkLabel(controls, text="Batch: selected reaches", font=ctk.CTkFont(weight="bold")).pack(
            anchor="w", pady=(14, 0))
        ctk.CTkLabel(controls, text="Click reaches to select / deselect them.",
                     text_color="gray60").pack(anchor="w")
        list_frame = ctk.CTkFrame(controls, fg_color="transparent")
        list_frame.pack(fill="x", pady=(4, 2))
        self.batch_list = tk.Listbox(list_frame, selectmode="multiple", height=8, exportselection=False,
                                     bg="#2b2b2b", fg="white", selectbackground="#1f6aa5",
                                     highlightthickness=0, activestyle="none")
        self.batch_list.pack(side="left", fill="both", expand=True)
        batch_scroll = ctk.CTkScrollbar(list_frame, height=20, command=self.batch_list.yview)
        batch_scroll.pack(side="left", fill="y")
        self.batch_list.configure(yscrollcommand=batch_scroll.set)
        self.batch_list.bind("<<ListboxSelect>>", lambda _e: self._on_batch_select())
        self._batch_deselected = set()

        r7 = ctk.CTkFrame(controls, fg_color="transparent")
        r7.pack(fill="x", pady=(2, 4))
        ctk.CTkButton(r7, text="All", width=60, fg_color="gray30", hover_color="gray20",
                      command=lambda: self._select_batch_reaches(True)).pack(side="left")
        ctk.CTkButton(r7, text="None", width=60, fg_color="gray30", hover_color="gray20",
                      command=lambda: self._select_batch_reaches(False)).pack(side="left", padx=6)
        self.batch_count = ctk.CTkLabel(r7, text="", text_color="gray60")
        self.batch_count.pack(side="left", padx=4)

        self.batch_classify_btn = ctk.CTkButton(controls, text="Classify selected reaches...",
                                                fg_color="#2f7a3d", hover_color="#255f30",
                                                command=self._batch_classify)
        self.batch_classify_btn.pack(fill="x", pady=(4, 4))

        ctk.CTkLabel(controls, text="Batch export", font=ctk.CTkFont(weight="bold")).pack(
            anchor="w", pady=(10, 0))
        r12 = ctk.CTkFrame(controls, fg_color="transparent")
        r12.pack(fill="x", pady=(4, 2))
        ctk.CTkLabel(r12, text="File name base").pack(side="left")
        self.batch_name_entry = ctk.CTkEntry(r12, width=170)
        self.batch_name_entry.insert(0, cx.DEFAULT_BASENAME)
        self.batch_name_entry.pack(side="left", padx=6)
        self.batch_artifact_checks = {}
        for pair in ((("detail", "Segment detail CSV"), ("summary", "Summary CSV")),
                     (("excel", "Excel tables"), ("png", "PNG tables")),
                     (("shapefile", "Shapefile"),)):
            rr = ctk.CTkFrame(controls, fg_color="transparent")
            rr.pack(fill="x", pady=(2, 0))
            for key, text in pair:
                cb = ctk.CTkCheckBox(rr, text=text, width=150)
                cb.select()
                cb.pack(side="left", padx=(0, 6))
                self.batch_artifact_checks[key] = cb
        r8 = ctk.CTkFrame(controls, fg_color="transparent")
        r8.pack(fill="x", pady=(2, 0))
        ctk.CTkLabel(r8, text="   Banks").pack(side="left")
        self.batch_bank_checks = {}
        for key, text in (("min", "Min"), ("left", "Left"), ("right", "Right")):
            cb = ctk.CTkCheckBox(r8, text=text, width=60)
            if key == "min":
                cb.select()
            cb.pack(side="left", padx=(6, 0))
            self.batch_bank_checks[key] = cb
        ctk.CTkLabel(controls, text="   Shapefiles use the Bank / Projection / Zone / Datum / EPSG settings of the "
                     "Shapefile section above; the banks ticked here are written.", text_color="gray60",
                     wraplength=350, justify="left").pack(anchor="w")
        self.batch_zip_check = ctk.CTkCheckBox(controls, text="Also write everything into one .zip")
        self.batch_zip_check.pack(anchor="w", pady=(6, 0))
        r13 = ctk.CTkFrame(controls, fg_color="transparent")
        r13.pack(fill="x", pady=(6, 4))
        self.batch_run_btn = ctk.CTkButton(r13, text="Batch export...", fg_color="#1f6aa5",
                                           command=self._batch_export)
        self.batch_run_btn.pack(side="left", fill="x", expand=True)
        self.batch_cancel_btn = ctk.CTkButton(r13, text="Cancel", width=80, fg_color="gray30",
                                              hover_color="gray20", state="disabled",
                                              command=self._batch_cancel_clicked)
        self.batch_cancel_btn.pack(side="left", padx=(6, 0))
        self._busy_buttons = [self.classify_btn, self.batch_classify_btn, self.batch_run_btn]
        self.batch_progress = ctk.CTkProgressBar(controls)
        self.batch_progress.set(0)
        self.batch_progress.pack(fill="x", pady=(6, 2))
        self.batch_status = ctk.CTkLabel(controls, text="", text_color="gray60", justify="left", wraplength=360)
        self.batch_status.pack(anchor="w", pady=(0, 10))

        right = ctk.CTkFrame(body, fg_color="transparent")
        right.grid(row=0, column=1, sticky="nsew")
        right.grid_rowconfigure(0, weight=3)
        right.grid_rowconfigure(1, weight=2)
        right.grid_columnconfigure(0, weight=1)

        self.plot_panel = MplPanel(right, figsize=(9, 4))
        self.plot_panel.grid(row=0, column=0, sticky="nsew")

        lower = ctk.CTkFrame(right, fg_color="transparent")
        lower.grid(row=1, column=0, sticky="nsew", pady=(6, 0))
        # uniform: otherwise the wide summary table squeezes the evaluation panel to zero width
        lower.grid_columnconfigure(0, weight=3, uniform="lower")
        lower.grid_columnconfigure(1, weight=2, uniform="lower")
        lower.grid_rowconfigure(0, weight=1)

        self.table = DataFrameTable(lower, height=10)
        self.table.grid(row=0, column=0, sticky="nsew", padx=(0, 6))

        eval_frame = ctk.CTkFrame(lower)
        eval_frame.grid(row=0, column=1, sticky="nsew")
        ctk.CTkLabel(eval_frame, text="Is capacity sufficient for the design ARI?",
                     font=ctk.CTkFont(weight="bold")).pack(anchor="w", padx=10, pady=(10, 4))
        self.eval_text = ctk.CTkTextbox(eval_frame, height=200)
        self.eval_text.pack(fill="both", expand=True, padx=10, pady=(0, 10))

    def on_show(self):
        res_names = self.state_obj.res_files()
        xns_names = ["(none)"] + self.state_obj.xns_files()
        self.xns_menu.configure(values=xns_names)
        if self.xns_menu.get() not in xns_names:
            self.xns_menu.set(xns_names[0])

        reaches = set()
        for n in res_names:
            reaches.update(self.state_obj.files[n]["metadata"].get("reach_names", []))
        reaches = sorted(reaches) or ["(none)"]
        self.reach_menu.configure(values=reaches)
        if self.reach_menu.get() not in reaches:
            self.reach_menu.set(reaches[0])
        self._refresh_batch_list([r for r in reaches if r != "(none)"])

        # a file keeps its event and tick; a new file's event is guessed from its name
        existing = {r.file_name: (r.event(), r.enabled.get()) for r in self.rows}
        for r in self.rows:
            r.destroy()
        self.rows = []
        for n in res_names:
            event, ticked = existing.get(n, (fc.guess_event_from_name(n), True))
            row = FileArIRow(self.row_container, n, event=event, on_change=self._update_mapping_note)
            row.pack(fill="x", pady=2)
            if not ticked:
                row.enabled.deselect()
            self.rows.append(row)
        self._update_mapping_note()

    def _refresh_batch_list(self, reaches):
        """Fill the batch reach list.  Every reach is selected unless the user
        deselected it - remembered even while its file is unloaded."""
        self.batch_list.delete(0, "end")
        for i, reach in enumerate(reaches):
            self.batch_list.insert("end", reach)
            if reach not in self._batch_deselected:
                self.batch_list.selection_set(i)
        self._update_batch_count()

    def _selected_batch_reaches(self):
        return [self.batch_list.get(i) for i in self.batch_list.curselection()]

    def _on_batch_select(self):
        shown = set(self.batch_list.get(0, "end"))
        self._batch_deselected = (self._batch_deselected - shown) | (shown - set(self._selected_batch_reaches()))
        self._update_batch_count()

    def _select_batch_reaches(self, select):
        if select:
            self.batch_list.selection_set(0, "end")
        else:
            self.batch_list.selection_clear(0, "end")
        self._on_batch_select()

    def _update_batch_count(self):
        self.batch_count.configure(
            text=f"{len(self.batch_list.curselection())} of {self.batch_list.size()} selected")

    # -- event mapping -------------------------------------------------------

    def _collect_ari_files(self):
        """The ticked files that have a design event; the band tag is derived
        from the event, never typed."""
        ari_files = []
        for row in self.rows:
            event = row.event()
            if not row.enabled.get() or event is None:
                continue
            ari_files.append({"label": fc.band_for_event(event), "file_dict": self.state_obj.files[row.file_name],
                              "name": row.file_name, "event": event})
        return ari_files

    def _unmapped_rows(self):
        """Ticked files without a design event (left out of the analysis)."""
        return [r.file_name for r in self.rows if r.enabled.get() and r.event() is None]

    def _duplicate_events(self, ari_files):
        """Show an error and return True if two files are mapped to the same event."""
        by_event = {}
        for f in ari_files:
            by_event.setdefault(fc.event_rank(f["event"]), []).append(f)
        clashes = [g for g in by_event.values() if len(g) > 1]
        if not clashes:
            return False
        lines = [f"{fc.event_name(g[0]['event'])} event: " + "; ".join(f["name"] for f in g) for g in clashes]
        show_error(self, "Same event mapped twice",
                   "Each design event can be mapped to only one result file. These are mapped "
                   "to the same event:\n\n" + "\n".join(lines))
        return True

    def _update_mapping_note(self):
        """Live feedback under the file list: which capacity criteria the mapped
        events can resolve, plus duplicates, empty files and unmapped files."""
        files = self._collect_ari_files()
        unmapped = self._unmapped_rows()
        lines, warn = [], False
        if not files:
            lines.append("Tick a result file and pick the design event it simulates.")
        else:
            events = sorted({f["event"] for f in files}, key=fc.event_rank)
            seen = {}
            for f in files:
                seen.setdefault(fc.event_rank(f["event"]), []).append(f["name"])
            for names in seen.values():
                if len(names) > 1:
                    lines.append(f"DUPLICATE: {' and '.join(names)} are both mapped to the "
                                 f"{fc.event_name(next(f['event'] for f in files if f['name'] == names[0]))} "
                                 "event - map one file per event.")
                    warn = True
            empty = [f["name"] for f in files
                     if int((f["file_dict"].get("metadata") or {}).get("n_timesteps", 0) or 0) == 0]
            if empty:
                lines.append("No timesteps (cannot be read): " + ", ".join(empty))
                warn = True
            scale = fc.SCALE_CCF if any(fc.is_ccf_event(e) for e in events) else fc.SCALE_STANDARD
            classes = fc.ladder_classes(scale)
            flags = fc.resolvable_bands(events)
            missing = [e for e in fc.scale_events(scale) if e not in events]
            lines.append("Order (frequent -> rare): " + " -> ".join(fc.event_short(e) for e in events))
            if missing:
                lines.append(f"{sum(flags)} of {len(classes)} capacity criteria can be reported. "
                             f"Missing: {', '.join(fc.event_short(e) for e in missing)}.")
                warn = True
            else:
                lines.append(f"All {len(classes)} capacity criteria can be reported.")
        if unmapped:
            lines.append("Not used (no design event picked): " + ", ".join(unmapped))
            warn = True
        self.map_note.configure(text="\n".join(lines), text_color=WARN_COLOR if warn else "gray60")

    # -- classification ------------------------------------------------------

    def _settings(self):
        """(subdivisions, time_index, wl_kind) from the setup panel."""
        try:
            subdiv = max(1, int(self.subdiv_entry.get()))
        except ValueError:
            subdiv = 5
        peak = bool(self.peak_check.get())
        return subdiv, (None if peak else -1), ("peak" if peak else "last-timestep")

    def _classify(self):
        xns_name = self.xns_menu.get()
        if xns_name == "(none)":
            show_error(self, "No XNS file", "Select an xns11 file for bank/bed levels.")
            return
        xns_fd = self.state_obj.files[xns_name]
        reach = self.reach_menu.get()
        subdiv, time_index, wl_kind = self._settings()

        ari_files = self._collect_ari_files()
        if not ari_files:
            show_error(self, "No files", "Tick a result file and map it to a design event.")
            return
        if self._duplicate_events(ari_files):
            return

        try:
            result = fc.classify_overtopping(
                reach, ari_files, xns_fd, "Water Level",
                read_reach_profile, get_marker_levels_for_reach, subdivisions=subdiv,
                time_index=time_index, read_all_profiles=read_all_reach_profiles,
            )
        except Exception as exc:
            show_error(self, "Failed", f"{type(exc).__name__}: {exc}")
            return
        if result is None:
            show_error(self, "Failed", "Could not classify overtopping for this reach/selection. Check that the "
                       "reach exists in the mapped result files, that the xns11 covers it with marker 1 / 3 bank "
                       "levels, and that its cross-sections overlap the chainages of the result files.")
            return

        self._last_result = result
        self._last_files = ari_files
        self._last_time_index = time_index
        self._last_unmapped = self._unmapped_rows()
        summary = fc.summarise_capacity(result)
        self._last_summary = summary
        self.state_obj.last_capacity = summary
        show = summary.copy()
        for col in show.columns[1:]:
            # unresolved bands are NaN: blank cells, not zero
            show[col] = show[col].map(lambda v: "" if pd.isna(v) else f"{v:.2f}")
        self.table.set_dataframe(show)
        for c in self.table.tree["columns"]:
            # fixed widths + the table's horizontal scrollbar, instead of shrinking to fit
            self.table.tree.column(c, stretch=False)
        if "ARI Class" in self.table.tree["columns"]:
            self.table.tree.column("ARI Class", width=200, minwidth=150)
        self._show_evaluation(result, wl_kind)

        self.plot_panel.clear()
        ax = self.plot_panel.fig.add_subplot(111)
        seg = result["segments"]
        ax.fill_between(seg["ch_mid"], seg["left_bank"], seg["right_bank"],
                        alpha=0.08, color="gray")
        ax.plot(seg["ch_mid"], seg["left_bank"], color="#548235", lw=1.5, label="Left bank")
        ax.plot(seg["ch_mid"], seg["right_bank"], color="#9E480E", lw=1.5, label="Right bank")
        for f in sorted(ari_files, key=lambda f: fc.event_rank(f["event"])):
            col = f"wl::{f['label']}"
            if col in seg.columns:
                ax.plot(seg["ch_mid"], seg[col], lw=1.1, ls="--", label=_wl_series_name(f["label"], wl_kind))
        ax.set_xlabel("Chainage (m)")
        ax.set_ylabel("Level (mRL)")
        ax.set_title(f"Bank levels & {wl_kind} WL - {reach}", fontsize=12, fontweight="bold")
        ax.legend(fontsize=7, ncol=3)
        ax.grid(alpha=0.3, ls="--")
        self.plot_panel.draw()

    def _show_evaluation(self, result, wl_kind="peak"):
        """Compare each segment's capacity class against the chosen design ARI
        and report what fraction of the reach is sufficient / insufficient,
        then the data checks (QA) behind the result."""
        design_label = self.design_menu.get()
        design_event = _design_event(design_label)
        design_name = fc.event_name(design_event)
        cov = fc.coverage(result)
        seg = result["segments"]
        inside = seg["min_class"].astype(str) != fc.OUTSIDE_EXTENT_LABEL
        total_len = seg.loc[inside, "length"].sum() or 1.0

        # Segments that no mapped run overtops only prove capacity up to the
        # largest run; if the design event is rarer than that, they are unassessed.
        top_cls = cov["top_band"]
        largest = cov["largest_event"]
        largest_name = fc.event_name(largest)
        not_modelled = fc.event_rank(design_event) > fc.event_rank(largest)

        lines = [f"Design standard: {design_label}", ""]
        if not_modelled:
            lines += [f"The design event ({design_name}) is rarer than the largest mapped run "
                      f"({largest_name}): lengths that run does not overtop are NOT ASSESSED.", ""]
        overall_ok = True
        any_unassessed = False
        any_indeterminate = False
        for title, col in [("Left bank", "left_class"), ("Right bank", "right_class"),
                           ("Governing (weaker) bank", "min_class")]:
            classes = seg[col].astype(str)
            nodata_mask = classes == fc.NO_DATA_LABEL
            indet_mask = classes == fc.INDETERMINATE_LABEL
            na_mask = (classes == top_cls) if not_modelled else (classes != classes)
            meets = classes.map(lambda c: fc.capacity_meets(c, design_event))
            suff_mask = (meets == True) & ~na_mask  # noqa: E712 - meets holds True/False/None
            insuff_mask = (meets == False) & ~na_mask  # noqa: E712

            suff_m = seg.loc[suff_mask, "length"].sum()
            insuff_m = seg.loc[insuff_mask, "length"].sum()
            nodata_m = seg.loc[nodata_mask, "length"].sum()
            indet_m = seg.loc[indet_mask, "length"].sum()
            na_m = seg.loc[na_mask, "length"].sum()
            suff_pct = suff_m / total_len * 100.0
            insuff_pct = insuff_m / total_len * 100.0

            verdict = "INSUFFICIENT" if insuff_pct >= 10 else (
                "MOSTLY SUFFICIENT" if insuff_pct >= 1e-6 else (
                    "NOT ASSESSED" if na_m > 0 else (
                        "UNDETERMINED" if indet_m > 0 else "SUFFICIENT")))
            if insuff_pct >= 10:
                overall_ok = False
            any_unassessed = any_unassessed or na_m > 0
            any_indeterminate = any_indeterminate or indet_m > 0

            lines.append(f"{title}: {verdict}")
            lines.append(f"  Sufficient:   {suff_m:.1f} m ({suff_pct:.1f}%)")
            lines.append(f"  Insufficient: {insuff_m:.1f} m ({insuff_pct:.1f}%)")
            if na_m > 0:
                lines.append(f"  Not assessed: {na_m:.1f} m ({na_m / total_len * 100.0:.1f}%) - "
                             f"not overtopped by the {largest_name} run")
            if indet_m > 0:
                lines.append(f"  {fc.INDETERMINATE_LABEL}: {indet_m:.1f} m ({indet_m / total_len * 100.0:.1f}%)")
            if nodata_m > 0:
                lines.append(f"  {fc.NO_DATA_LABEL}: {nodata_m:.1f} m")

            if insuff_mask.any():
                bad = seg.loc[insuff_mask, ["ch_start", "ch_end"]]
                ranges = ", ".join(f"{a:.1f}-{b:.1f}m" for a, b in
                                   zip(bad["ch_start"], bad["ch_end"]))
                if len(ranges) > 200:
                    ranges = ranges[:200] + " ..."
                lines.append(f"  Overtops before design event at: {ranges}")
            lines.append("")

        overall = ("NOT ADEQUATE - see detail below" if not overall_ok
                   else "UNDETERMINED - the design event is not among the mapped runs" if any_unassessed
                   else "UNDETERMINED - part of the reach is Indeterminate (see data checks)" if any_indeterminate
                   else "ADEQUATE")
        lines.insert(1, "Overall: " + overall)

        checks = self._qa_lines(result, cov, seg, total_len, design_label, design_event, wl_kind)
        if checks:
            lines += ["-" * 34, "Data checks", ""] + checks
        self.eval_text.delete("1.0", "end")
        self.eval_text.insert("1.0", "\n".join(lines))

    def _qa_lines(self, result, cov, seg, total_len, design_label, design_event, wl_kind):
        """The data-quality notes behind a result: unreadable events, inconsistent
        result files, CCF checks, unresolved criteria and the special classes."""
        reach = result["reach"]
        design_name = fc.event_name(design_event)
        out = []

        def note(*parts):
            out.append(" ".join(parts))
            out.append("")

        if cov["failed"]:
            failed = [fc.event_for_band(t) for t in cov["failed"]]
            note(f"WARNING - {len(failed)} mapped event(s) could not be read for {reach}: {_names(failed)}.",
                 "Those events were excluded, so the criteria depending on them cannot be reported. Check that "
                 "this reach exists in those result files and carries the water level quantity.")

        mono = fc.monotonicity_report(result)
        if not mono["clean"]:
            out.append(f"WARNING - inconsistent result files: {mono['n_non_monotonic']} of {mono['n_checked']} "
                       f"segments ({mono['fraction'] * 100:.0f}%) have a {wl_kind} water level that falls as the "
                       "return period rises.")
            for inv in mono["inversions"]:
                out.append(f"  the {fc.event_name(inv['from'])} level exceeds the {fc.event_name(inv['to'])} "
                           f"level at {inv['count']} segment(s), by up to {inv['max_drop_m']:.3f} m")
            for a, b in mono["identical"]:
                out.append(f"  the {fc.event_name(a)} and {fc.event_name(b)} files give identical levels "
                           "everywhere on this reach - likely the same run mapped twice")
            note("  A rarer flood cannot produce a lower level, so these files are not one consistent model set "
                 "(mixed model revisions, a changed downstream boundary, different structure operation). Each "
                 "segment takes the first run that overtops it, so none is reported with more capacity than the "
                 "worst run shows, but the band boundaries are unreliable until the inputs agree.")

        ccf = fc.ccf_consistency_report(result)
        if not ccf["clean"]:
            out.append("WARNING - suspect climate-change run(s): a CCF run is its base event with the climate "
                       f"factor applied, so it should not come out lower than the runs it is checked against "
                       f"({fc.ccf_check_phrase()}).")
            for inv in ccf["inversions"]:
                out.append(f"  the {fc.event_name(inv['to'])} level is below the {fc.event_name(inv['from'])} "
                           f"level at {inv['count']} of {inv['n_checked']} segment(s), by up to "
                           f"{inv['max_drop_m']:.3f} m")
            for a, b in ccf["identical"]:
                out.append(f"  the {fc.event_name(b)} and {fc.event_name(a)} files give identical levels "
                           "everywhere on this reach - "
                           + ("the climate-change factor may not have been applied"
                              if fc.is_ccf_base_pair(a, b) else "likely the same run mapped twice"))
            note("  CCF runs bound capacity bands here, so check that the right file is mapped, from the same "
                 "model revision, and that it ran for the whole event.")

        inversions = [inv for inv in fc.ccf_level_inversions(result) if inv["n_inverted"]]
        if inversions:
            out.append("NOTE - climate-change ladder (100-yr < 200-yr < 100-yr CCF < 200-yr CCF):")
            for inv in inversions:
                out.append(f"  The {inv['event']} peak is BELOW a more frequent run's peak (mostly the "
                           f"{inv['below'] or 'earlier run'}) along {inv['length_m']:.1f} m ({inv['n_inverted']}/"
                           f"{inv['n_segments']} segments, up to {inv['max_drop_m']:.2f} m lower).")
            out.append("  Classes follow the first run in ladder order that overtops, so along these lengths a "
                       "CCF verdict is governed by the more frequent run.")
            design_run = next((f["label"] for f in self._last_files if f["event"] == design_event), None)
            if fc.is_ccf_event(design_event) and design_run is not None and any(
                    inv["event_id"] == design_event for inv in inversions):
                wl = seg[f"wl::{design_run}"]
                over = (wl >= seg["min_bank"]) & wl.notna() & seg["min_bank"].notna()
                over_m = seg.loc[over, "length"].sum()
                insuff_m = seg.loc[(seg["min_class"].map(lambda c: fc.capacity_meets(c, design_event)) == False),  # noqa: E712
                                   "length"].sum()
                out.append(f"  Direct check, governing bank: the {design_name} run itself overtops "
                           f"{over_m:.1f} m ({over_m / total_len * 100.0:.1f}%), against "
                           f"{insuff_m:.1f} m judged insufficient on the ladder above.")
            out.append("")
        elif ccf["below_200"]:
            b = ccf["below_200"]
            note(f"NOTE - the {fc.event_name(b['to'])} level is below the {fc.event_name(b['from'])} level at "
                 f"{b['count']} of {b['n_checked']} segment(s), by up to {b['max_drop_m']:.3f} m. Classes "
                 "follow the first run that overtops, so the more frequent run governs there.")

        if ccf["unchecked"]:
            note("NOTE - not checked: " + _names(ccf["unchecked"]) + f" - no run it must not fall below "
                 f"({fc.ccf_check_phrase()}) could be read for {reach}.")

        gaps = fc.unmapped_events(result["ari_labels"])
        if gaps:
            note(f"NOTE - no result file is mapped for: {_names(gaps)}. A bank first overtopped by the next "
                 "mapped run cannot be pinned to one band across that gap and is Indeterminate.")

        if not cov["complete"]:
            out.append(f"WARNING - reporting {cov['n_resolved']} of {len(cov['classes'])} capacity criteria. "
                       "Not resolved: " + ", ".join(cov["unresolved"]) + " - those rows are blank, not zero.")
            if not cov["has_ceiling"] and cov["largest_event"] is not None:
                rarest = fc.scale_events(cov["scale"])[-1]
                out.append(f"  No {fc.event_name(rarest)} result was mapped, so the scale tops out at the "
                           f"{fc.event_name(cov['largest_event'])} event and '{cov['top_band']}' is the "
                           "open-ended top criterion: every length that run does not overtop.")
            if not cov["has_floor"]:
                out.append(f"  '{fc.STANDARD_ARI_CLASSES[0]}' needs the 2-year event: it is the length where the "
                           "2-year water level already tops the bank.")
            out.append("")

        classes = set(seg["min_class"].astype(str))
        if fc.INDETERMINATE_LABEL in classes:
            note(f"NOTE - {fc.INDETERMINATE_LABEL} length cannot be pinned to one capacity criterion: the mapped "
                 "events either side of where the water level first reaches the bank are not adjacent (a gap in "
                 "the mapping, or no 2-year run for '< 2-year ARI'), or an event has no water level there.")
        if fc.NO_DATA_LABEL in classes:
            note(f"NOTE - {fc.NO_DATA_LABEL}: the cross-sections give no bank level (marker 1 / 3) for part of "
                 "this reach, so it cannot be classified.")
        outside_km = fc.outside_extent_km(result)
        if outside_km > 0:
            note(f"NOTE - {outside_km:.2f} km of {reach} lies outside the hydraulic model: the cross-sections "
                 "extend beyond the chainage range of the result files, so there is no water level there. It "
                 f"is listed after the Total as '{fc.OUTSIDE_EXTENT_LABEL}' and excluded from the Total and "
                 "every percentage.")
        if self._last_unmapped:
            note("NOTE - ticked files with no design event were left out: " + ", ".join(self._last_unmapped) + ".")
        return out[:-1] if out and out[-1] == "" else out

    # -- single-reach exports ------------------------------------------------

    def _export(self):
        if self._last_summary is None:
            show_error(self, "Nothing to export", "Run Classify first.")
            return
        path = pick_save_path("flow_capacity_summary.csv", [("CSV", "*.csv")])
        if path:
            self._last_summary.to_csv(path, index=False)
            show_info(self, "Saved", f"Wrote {path}")

    def _export_excel_native_chart(self):
        if self._last_result is None:
            show_error(self, "Nothing to export", "Run Classify first.")
            return
        path = pick_save_path("flow_capacity_chart.xlsx", [("Excel", "*.xlsx")])
        if not path:
            return
        seg = self._last_result["segments"]
        kind = "peak" if self._last_time_index is None else "last-timestep"
        cols = ["left_bank", "right_bank"] + [c for c in seg.columns if c.startswith("wl::")]
        chart_df = seg.set_index("ch_mid")[cols].rename(columns={
            "left_bank": "Left bank", "right_bank": "Right bank",
            **{c: _wl_series_name(c.replace("wl::", ""), kind) for c in cols if c.startswith("wl::")},
        })

        def style(col):
            if col == "Left bank":
                return {"color": "#548235", "width": 1.75}
            if col == "Right bank":
                return {"color": "#9E480E", "width": 1.75}
            return {"width": 1.25, "dash": "dash"}

        export_excel_native_chart(
            path, chart_df, chart_title=f"Bank levels & {kind} WL - {self._last_result['reach']}",
            x_label="Chainage (m)", y_label="Level (mRL)", style_for=style,
            extra_sheets={"Summary": self._last_summary} if self._last_summary is not None else None,
        )
        show_info(self, "Saved", f"Wrote {path}\n\n(the chart is a real Excel chart, editable directly)")

    def _table_artifacts(self, **switches):
        """Build the styled single-reach artifacts for the last result."""
        title = self.title_entry.get().strip() or None
        none = dict(include_detail=False, include_summary_csv=False, include_excel=False,
                    include_png=False, include_shapefile=False)
        none.update(switches)
        return cx.reach_artifacts(self._last_result, self._last_result["reach"],
                                  title_lr=title, title_mb=title, **none)

    def _export_tables(self, kind, label):
        if self._last_result is None:
            show_error(self, "Nothing to export", "Run Classify first.")
            return
        outdir = filedialog.askdirectory(title=f"Choose a folder for the {label} tables")
        if not outdir:
            return
        try:
            built = self._table_artifacts(**{f"include_{kind}": True})
            paths = cx.write_artifacts(built["files"], outdir, subfolders=False)
        except Exception as exc:
            show_error(self, f"{label} export failed", f"{type(exc).__name__}: {exc}")
            return
        msg = "Wrote:\n" + "\n".join(paths) if paths else "Nothing was written."
        if built["errors"]:
            msg += "\n\nProblems:\n" + "\n".join(built["errors"])
        (show_error if built["errors"] or not paths else show_info)(self, f"{label} tables", msg)

    def _export_tables_excel(self):
        self._export_tables("excel", "Excel")

    def _export_tables_png(self):
        self._export_tables("png", "PNG")

    def _export_detail_csv(self):
        if self._last_result is None:
            show_error(self, "Nothing to export", "Run Classify first.")
            return
        built = self._table_artifacts(include_detail=True)
        name = next((n for n in built["files"] if n.endswith("_points.csv")), None)
        if name is None:
            show_error(self, "Detail export failed", "\n".join(built["errors"]) or "No detail table was built.")
            return
        path = pick_save_path(name, [("CSV", "*.csv")])
        if path:
            with open(path, "wb") as fh:
                fh.write(built["files"][name])
            show_info(self, "Saved", f"Wrote {path}")

    PROJECTION_CHOICES = (mc.PROJ_RSO_WEST, mc.PROJ_RSO_EAST, mc.PROJ_CASSINI,
                          "WGS 84 (EPSG:4326)", "Web Mercator (EPSG:3857)", "None (omit .prj)")

    def _on_projection_change(self, projection):
        """Zone applies to Cassini only; datum to the Malaysian projections only."""
        malaysian = projection in mc.PROJECTIONS
        zones = list(mc.zones_for(projection)) if malaysian else [mc.ZONE_NA]
        self.zone_menu.configure(values=zones, state="normal" if len(zones) > 1 else "disabled")
        if self.zone_menu.get() not in zones:
            self.zone_menu.set(zones[0])
        self.datum_menu.configure(state="normal" if malaysian else "disabled")
        self._update_proj_note()

    def _update_proj_note(self):
        p = self.proj_menu.get()
        self.proj_note.configure(
            text=mc.note_for(p, self.zone_menu.get(), self.datum_menu.get()) if p in mc.PROJECTIONS else "")

    def _projection(self):
        """(epsg, prj_wkt) from the projection / zone / datum menus and the EPSG box, or
        None after showing an error.  A typed EPSG code overrides the menus."""
        text = self.epsg_entry.get().strip()
        if text:
            try:
                return int(text), None
            except ValueError:
                show_error(self, "Invalid EPSG", "EPSG code must be an integer, e.g. 4326.")
                return None
        proj = self.proj_menu.get()
        if proj in mc.PROJECTIONS:
            return None, mc.wkt_for(proj, self.zone_menu.get(), self.datum_menu.get())
        return None, fc.NAMED_PROJECTIONS.get(proj)

    def _export_shapefile(self):
        if self._last_result is None:
            show_error(self, "Nothing to export", "Run Classify first.")
            return
        ari_files = self._last_files or self._collect_ari_files()
        if not ari_files:
            show_error(self, "No files", "Tick a result file and map it to a design event.")
            return

        reach = self._last_result["reach"]
        coords_df = None
        for f in ari_files:
            coords_df = fc.get_reach_coordinates(f["file_dict"], reach)
            if coords_df is not None and not coords_df.empty:
                break
        if coords_df is None or coords_df.empty:
            show_error(self, "No geometry",
                      "Could not extract planar (x, y) coordinates for this reach from any "
                      "of the mapped result files, so it can't be georeferenced.")
            return

        bank_map = {"Min bank (governing)": "min", "Left bank": "left", "Right bank": "right"}
        bank = bank_map.get(self.shp_bank_menu.get(), "min")
        proj = self._projection()
        if proj is None:
            return
        epsg, prj_wkt = proj

        shp_dict = fc.segments_to_shapefile_bytes(self._last_result, coords_df, bank=bank, epsg=epsg,
                                                  prj_wkt=prj_wkt)
        if shp_dict is None or "error" in shp_dict:
            show_error(self, "Shapefile export failed", (shp_dict or {}).get("error", "unknown error"))
            return

        basename = f"{cx.safe_name(reach)}_{bank}_ARI"
        data = fc.shapefile_zip_bytes(shp_dict, basename)

        path = filedialog.asksaveasfilename(defaultextension=".zip", initialfile=f"{basename}.zip",
                                            filetypes=[("Zipped shapefile", "*.zip")])
        if not path:
            return
        with open(path, "wb") as fh:
            fh.write(data)
        prj_note = ("" if epsg is None or fc.epsg_supported(epsg) else
                    f"\n\nEPSG {epsg} is not in the built-in projection list (3375, 4326, 3857), so no .prj "
                    "was written - assign the coordinate system in GIS.")
        show_info(self, "Saved", f"Wrote {path}\n\nUnzip and load the .shp into QGIS/ArcGIS - "
                                  "style by the ARI_CLASS or CAPACITY field to map where the "
                                  "reach overtops first." + prj_note)

    # -- batch ---------------------------------------------------------------

    def _batch_inputs(self):
        """Validate what both batch routes need; returns (xns_fd, ari_files, reaches,
        subdiv, time_index) or None after showing an error."""
        xns_name = self.xns_menu.get()
        if xns_name == "(none)":
            show_error(self, "No XNS file", "Select an xns11 file for bank/bed levels.")
            return None
        ari_files = self._collect_ari_files()
        if not ari_files:
            show_error(self, "No files", "Tick a result file and map it to a design event.")
            return None
        if self._duplicate_events(ari_files):
            return None
        reaches = self._selected_batch_reaches()
        if not reaches:
            show_error(self, "No reaches", "Select at least one reach in the batch list.")
            return None
        subdiv, time_index, _kind = self._settings()
        return self.state_obj.files[xns_name], ari_files, reaches, subdiv, time_index

    @staticmethod
    def _unique_token(base, used, limit=None):
        """base (cut to `limit`) made unique against `used` (case-insensitive) by a numeric suffix."""
        stem = base[:limit] if limit else base
        tok, k = stem, 1
        while tok.lower() in used:
            k += 1
            suffix = f"_{k}"
            tok = (stem[:limit - len(suffix)] if limit else stem) + suffix
        used.add(tok.lower())
        return tok

    def _classify_worker(self, reaches, ari_files, xns_fd, subdiv, time_index, outdir, progress, cancel):
        """The body of 'Classify selected reaches': per-reach summary CSVs plus one
        combined workbook.  Runs in a thread; returns a dict, write errors are
        collected instead of raised."""
        rows, sheets = [], {}
        ok, skipped, errors = [], [], []
        used_csv, used_sheets = set(), {"summary (all reaches)"}
        cancelled = False
        for i, reach in enumerate(reaches):
            if cancel():
                cancelled = True
                break
            progress(i, len(reaches), reach)
            try:
                result = fc.classify_overtopping(
                    reach, ari_files, xns_fd, "Water Level",
                    read_reach_profile, get_marker_levels_for_reach, subdivisions=subdiv,
                    time_index=time_index, read_all_profiles=read_all_reach_profiles,
                )
            except Exception as e:
                skipped.append(f"{reach}: {e}")
                continue
            if result is None:
                skipped.append(f"{reach}: no data")
                continue
            summary = fc.summarise_capacity(result)
            summary.insert(0, "Reach", reach)
            rows.append(summary)
            clean = re.sub(r"[\[\]:*?/\\]", "_", reach).strip("'") or "reach"
            sheets[self._unique_token(clean, used_sheets, 31)] = result["segments"]
            stem = self._unique_token(cx.safe_name(reach), used_csv)
            try:
                summary.to_csv(outdir / f"{stem}_capacity_summary.csv", index=False)
                ok.append(reach)
            except Exception as e:
                errors.append(f"{reach}: could not write its CSV ({e})")
        if rows:
            try:
                all_summary = pd.concat(rows, ignore_index=True)
                with pd.ExcelWriter(outdir / "all_reaches_flow_capacity.xlsx", engine="xlsxwriter") as xw:
                    all_summary.to_excel(xw, sheet_name="Summary (all reaches)", index=False)
                    for name, df in sheets.items():
                        df.to_excel(xw, sheet_name=name)
            except Exception as e:
                errors.append(f"all_reaches_flow_capacity.xlsx not written ({type(e).__name__}: {e}); "
                              "is it open in Excel?")
        progress(len(reaches), len(reaches), "")
        return {"ok": ok, "skipped": skipped, "errors": errors, "cancelled": cancelled,
                "outdir": str(outdir), "n": len(reaches)}

    def _batch_classify(self):
        if self.batch_running:
            return
        inputs = self._batch_inputs()
        if inputs is None:
            return
        xns_fd, ari_files, reaches, subdiv, time_index = inputs

        outdir = filedialog.askdirectory(title="Choose a folder for the batch output")
        if not outdir:
            return
        outdir = Path(outdir)

        self._batch_cancel.clear()
        self._batch_label = "Classifying"
        self._batch_prog = {"i": 0, "total": len(reaches), "reach": reaches[0]}
        self._batch_outcome = None
        self.batch_progress.set(0)
        self.batch_status.configure(text=f"Classifying 1/{len(reaches)}: {reaches[0]} ...")
        self._set_batch_busy(True)

        def progress(i, total, reach):
            self._batch_prog = {"i": i, "total": total, "reach": reach}

        def work():
            try:
                out = self._classify_worker(reaches, ari_files, xns_fd, subdiv, time_index, outdir,
                                            progress, self._batch_cancel.is_set)
                self._batch_outcome = ("classify", out)
            except Exception as exc:
                self._batch_outcome = ("error", exc)

        self._batch_thread = threading.Thread(target=work, daemon=True)
        self._batch_thread.start()
        self.after(100, self._poll_batch)

    def _classify_summary(self, out):
        msg = f"Done: {len(out['ok'])}/{out['n']} reaches classified to {out['outdir']}"
        if out["cancelled"]:
            msg = "Cancelled - " + msg[0].lower() + msg[1:]
        if out["skipped"]:
            msg += f"\nSkipped {len(out['skipped'])}: " + "; ".join(out["skipped"][:5]) + (
                " ..." if len(out["skipped"]) > 5 else "")
        if out["errors"]:
            msg += "\nProblems: " + "; ".join(out["errors"][:5])
        return msg

    @property
    def batch_running(self):
        return self._batch_thread is not None

    def _set_batch_busy(self, busy):
        for b in self._busy_buttons:
            b.configure(state="disabled" if busy else "normal")
        self.batch_cancel_btn.configure(state="normal" if busy else "disabled")

    def _batch_export(self):
        """Classify every selected reach and write the chosen artifacts (tables,
        CSVs, shapefiles, manifest) into a folder, optionally also a .zip.  The
        work runs in a thread so the window stays responsive."""
        if self.batch_running:
            return
        inputs = self._batch_inputs()
        if inputs is None:
            return
        xns_fd, ari_files, reaches, subdiv, time_index = inputs
        include = {k: bool(cb.get()) for k, cb in self.batch_artifact_checks.items()}
        banks = tuple(k for k, cb in self.batch_bank_checks.items() if cb.get()) if include["shapefile"] else ()
        if include["shapefile"] and not banks:
            show_error(self, "No bank ticked", "Shapefile is ticked but no bank (Min / Left / Right) is - "
                       "tick at least one bank, or untick Shapefile.")
            return
        if not any(include.values()):
            show_error(self, "Nothing to export", "Tick at least one artifact (a CSV, the tables or "
                       "the shapefile).")
            return
        proj = self._projection()
        if proj is None:
            return
        epsg, prj_wkt = proj

        outdir = filedialog.askdirectory(title="Choose a folder for the batch export")
        if not outdir:
            return
        basename = self.batch_name_entry.get().strip() or cx.DEFAULT_BASENAME
        kwargs = dict(
            outdir=outdir, make_zip=bool(self.batch_zip_check.get()), ref_file_dict=ari_files[0]["file_dict"],
            read_all_profiles=read_all_reach_profiles, subdivisions=subdiv, time_index=time_index,
            banks=banks or ("min",), epsg=epsg, prj_wkt=prj_wkt, include_detail=include["detail"],
            include_summary_csv=include["summary"], include_excel=include["excel"], include_png=include["png"],
            include_shapefile=bool(banks), basename=basename,
        )

        self._batch_cancel.clear()
        self._batch_label = "Exporting"
        self._batch_prog = {"i": 0, "total": len(reaches), "reach": reaches[0]}
        self._batch_outcome = None
        self.batch_progress.set(0)
        self.batch_status.configure(text=f"Exporting 1/{len(reaches)}: {reaches[0]} ...")
        self._set_batch_busy(True)

        def progress(i, total, reach):
            self._batch_prog = {"i": i, "total": total, "reach": reach}

        def work():
            try:
                out = cx.batch_export(reaches, ari_files, xns_fd, "Water Level", read_reach_profile,
                                      get_marker_levels_for_reach, progress=progress,
                                      cancel=self._batch_cancel.is_set, **kwargs)
                self._batch_outcome = ("ok", out)
            except Exception as exc:
                self._batch_outcome = ("error", exc)

        self._batch_thread = threading.Thread(target=work, daemon=True)
        self._batch_thread.start()
        self.after(100, self._poll_batch)

    def _batch_cancel_clicked(self):
        if self.batch_running:
            self._batch_cancel.set()
            self.batch_cancel_btn.configure(state="disabled")
            self.batch_status.configure(text="Cancelling after the current reach ...")

    def _poll_batch(self):
        p = self._batch_prog
        if self._batch_thread is not None and self._batch_thread.is_alive():
            if p and not self._batch_cancel.is_set():
                self.batch_progress.set(min(p["i"] / max(p["total"], 1), 1.0))
                self.batch_status.configure(
                    text=f"{self._batch_label} {min(p['i'] + 1, p['total'])}/{p['total']}: {p['reach']} ..."
                    if p["reach"] else "Writing the manifest ...")
            self.after(100, self._poll_batch)
            return
        self._batch_thread = None
        self._set_batch_busy(False)
        self.batch_progress.set(1.0)
        kind, out = self._batch_outcome or ("error", RuntimeError("the export produced no result"))
        what = "Batch export" if self._batch_label == "Exporting" else "Batch classify"
        if kind == "error":
            msg = f"{type(out).__name__}: {out}"
            self.batch_status.configure(text=f"{what} failed: {msg}")
            show_error(self, f"{what} failed", msg)
            return
        if kind == "classify":
            msg = self._classify_summary(out)
            self.batch_status.configure(text=msg)
            (show_error if out["errors"] else show_info)(
                self, "Batch complete with problems" if out["errors"] else "Batch complete", msg)
            return
        msg = self._batch_summary(out)
        self.batch_status.configure(text=msg.split("\n\n")[0])
        problems = out["n_partial"] or out["n_failed"] or out["errors"] or out["cancelled"]
        (show_error if out["n_failed"] or out["errors"] else show_info)(
            self, "Batch export finished with problems" if problems else "Batch export complete", msg)

    def _batch_summary(self, out):
        """The text of the results dialog: counts, where it went, and every
        reach that was not clean, with its notes."""
        n = out["n_ok"] + out["n_partial"] + out["n_failed"]
        head = (f"{out['n_ok']} of {n} reach(es) exported cleanly"
                + (f", {out['n_partial']} with warnings" if out["n_partial"] else "")
                + (f", {out['n_failed']} failed" if out["n_failed"] else "") + ".")
        if out["cancelled"]:
            head += " Cancelled - the reaches finished so far were kept."
        head += f"\nFolder: {out['outdir']}"
        if out["zip_path"]:
            head += f"\nZip: {out['zip_path']}"
        head += f"\n{len(out['files'])} file(s) written, including _manifest.csv."
        man = out["manifest"]
        detail = []
        if man is not None and not man.empty:
            for _, r in man[man["Status"] != "OK"].iterrows():
                notes = "" if pd.isna(r.get("Notes")) else str(r["Notes"])
                text = f"{r['Reach']}: {r['Status']}" + (f" - {notes}" if notes else "")
                detail.append(text if len(text) <= 150 else text[:147] + "...")
        msg = head
        if detail:
            msg += "\n\nReaches with warnings (details in _manifest.csv):\n" + "\n".join(detail[:12])
            if len(detail) > 12:
                msg += f"\n... and {len(detail) - 12} more"
        if out["errors"]:
            msg += "\n\nNot written / problems:\n" + "\n".join(out["errors"][:10])
            if len(out["errors"]) > 10:
                msg += f"\n... and {len(out['errors']) - 10} more"
        return msg
