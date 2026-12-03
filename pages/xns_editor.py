import tempfile
import customtkinter as ctk
import pandas as pd

from ui_widgets import MplPanel, DataFrameTable, show_error, show_info
from tkinter import filedialog
from utils.xns_editor import (
    cross_section_index, get_cross_section, get_raw_df, apply_raw_df,
    shift_z, scale_z, shift_x, update_marker_db, sync_marker_labels, save_xns11_bytes,
)


class XnsEditorPage(ctk.CTkFrame):
    def __init__(self, parent, state, app=None):
        super().__init__(parent, fg_color="transparent")
        self.state_obj = state
        self.app = app
        self._index = []
        self._current_cs = None
        self._current_key = None
        self._df = pd.DataFrame()

        ctk.CTkLabel(self, text="XNS Editor", font=ctk.CTkFont(size=22, weight="bold")).pack(
            anchor="w", padx=6, pady=(6, 10))

        top = ctk.CTkFrame(self, fg_color="transparent")
        top.pack(fill="x", padx=6, pady=(0, 8))
        ctk.CTkLabel(top, text="XNS file").pack(side="left")
        self.file_menu = ctk.CTkOptionMenu(top, values=["(none)"], command=lambda _v: self._reload_index(), width=220)
        self.file_menu.pack(side="left", padx=6)
        ctk.CTkLabel(top, text="Reach").pack(side="left", padx=(16, 0))
        self.reach_menu = ctk.CTkOptionMenu(top, values=["(none)"], command=lambda _v: self._reload_chainages(), width=160)
        self.reach_menu.pack(side="left", padx=6)
        ctk.CTkLabel(top, text="Chainage").pack(side="left", padx=(16, 0))
        self.ch_menu = ctk.CTkOptionMenu(top, values=["(none)"], command=lambda _v: self._load_section(), width=120)
        self.ch_menu.pack(side="left", padx=6)

        body = ctk.CTkFrame(self, fg_color="transparent")
        body.pack(fill="both", expand=True, padx=6)
        body.grid_columnconfigure(0, weight=1)
        body.grid_columnconfigure(1, weight=1)
        body.grid_rowconfigure(0, weight=1)

        self.table = DataFrameTable(body, height=18)
        self.table.grid(row=0, column=0, sticky="nsew", padx=(0, 6))
        self.plot_panel = MplPanel(body, figsize=(6, 5))
        self.plot_panel.grid(row=0, column=1, sticky="nsew")

        tools = ctk.CTkFrame(self, fg_color="transparent")
        tools.pack(fill="x", padx=6, pady=8)
        ctk.CTkLabel(tools, text="Shift Z").pack(side="left")
        self.dz_entry = ctk.CTkEntry(tools, width=60)
        self.dz_entry.insert(0, "0.0")
        self.dz_entry.pack(side="left", padx=(4, 4))
        ctk.CTkButton(tools, text="Apply", width=70, command=self._apply_shift_z).pack(side="left", padx=(0, 16))

        ctk.CTkLabel(tools, text="Scale Z (about bed) x").pack(side="left")
        self.scale_entry = ctk.CTkEntry(tools, width=60)
        self.scale_entry.insert(0, "1.0")
        self.scale_entry.pack(side="left", padx=(4, 4))
        ctk.CTkButton(tools, text="Apply", width=70, command=self._apply_scale_z).pack(side="left", padx=(0, 16))

        ctk.CTkLabel(tools, text="Shift X").pack(side="left")
        self.dx_entry = ctk.CTkEntry(tools, width=60)
        self.dx_entry.insert(0, "0.0")
        self.dx_entry.pack(side="left", padx=(4, 4))
        ctk.CTkButton(tools, text="Apply", width=70, command=self._apply_shift_x).pack(side="left", padx=(0, 16))

        ctk.CTkButton(tools, text="Push edits to section", fg_color="#1f6aa5",
                      command=self._push_edits).pack(side="left", padx=(20, 8))
        ctk.CTkButton(tools, text="Save .xns11 as...", fg_color="gray30", hover_color="gray20",
                      command=self._save_as).pack(side="left")

    def on_show(self):
        names = self.state_obj.xns_files() or ["(none)"]
        self.file_menu.configure(values=names)
        if self.file_menu.get() not in names:
            self.file_menu.set(names[0])
        self._reload_index()

    def _current_fd(self):
        return self.state_obj.files.get(self.file_menu.get())

    def _reload_index(self):
        fd = self._current_fd()
        if not fd or fd["type"] != "xns11_type":
            self._index = []
            self.reach_menu.configure(values=["(none)"])
            return
        self._index = cross_section_index(fd["obj"])
        reaches = sorted(set(r["location_id"] for r in self._index)) or ["(none)"]
        self.reach_menu.configure(values=reaches)
        self.reach_menu.set(reaches[0])
        self._reload_chainages()

    def _reload_chainages(self):
        reach = self.reach_menu.get()
        chs = sorted(str(r["chainage"]) for r in self._index if r["location_id"] == reach)
        chs = chs or ["(none)"]
        self.ch_menu.configure(values=chs)
        self.ch_menu.set(chs[0])
        self._load_section()

    def _load_section(self):
        fd = self._current_fd()
        reach = self.reach_menu.get()
        ch_str = self.ch_menu.get()
        if not fd or ch_str == "(none)":
            return
        rec = next((r for r in self._index if r["location_id"] == reach and str(r["chainage"]) == ch_str), None)
        if not rec:
            return
        cs = get_cross_section(fd["obj"], rec["key"])
        if cs is None:
            show_error(self, "Not found", "Could not open that cross-section.")
            return
        self._current_cs = cs
        self._current_key = rec
        self._df = get_raw_df(cs)
        self.table.set_dataframe(self._df)
        self._draw_section()

    def _draw_section(self):
        if self._df.empty:
            return
        self.plot_panel.clear()
        ax = self.plot_panel.fig.add_subplot(111)
        df = self._df.sort_values("x")
        ax.plot(df["x"], df["z"], "-o", color="#404040", ms=3, lw=1.5)
        ax.set_xlabel("x (m)")
        ax.set_ylabel("z (mRL)")
        ax.set_title(f"{self.reach_menu.get()} @ {self.ch_menu.get()} m", fontsize=12, fontweight="bold")
        ax.grid(alpha=0.3, ls="--")
        self.plot_panel.draw()

    def _apply_shift_z(self):
        try:
            self._df = shift_z(self._df, float(self.dz_entry.get()))
        except ValueError:
            return
        self.table.set_dataframe(self._df)
        self._draw_section()

    def _apply_scale_z(self):
        try:
            self._df = scale_z(self._df, float(self.scale_entry.get()), about="bed")
        except ValueError:
            return
        self.table.set_dataframe(self._df)
        self._draw_section()

    def _apply_shift_x(self):
        try:
            self._df = shift_x(self._df, float(self.dx_entry.get()))
        except ValueError:
            return
        self.table.set_dataframe(self._df)
        self._draw_section()

    def _push_edits(self):
        if self._current_cs is None:
            return
        try:
            df = sync_marker_labels(self._df)
            apply_raw_df(self._current_cs, df)
            fd = self._current_fd()
            update_marker_db(fd, self._current_key["location_id"], self._current_key["chainage"], df)
            show_info(self, "Applied", "Edits pushed into the in-memory cross-section.")
        except Exception as e:
            show_error(self, "Failed", str(e))

    def _save_as(self):
        fd = self._current_fd()
        if not fd:
            return
        path = filedialog.asksaveasfilename(defaultextension=".xns11", initialfile="edited.xns11",
                                            filetypes=[("MIKE 11 cross-sections", "*.xns11")])
        if not path:
            return
        try:
            with tempfile.NamedTemporaryFile(suffix=".xns11", delete=False) as tmp:
                data = save_xns11_bytes(fd["obj"], tmp.name)
            with open(path, "wb") as f:
                f.write(data)
            show_info(self, "Saved", f"Wrote {path}")
        except Exception as e:
            show_error(self, "Save failed", str(e))
