import tkinter as tk
import customtkinter as ctk

from ui_widgets import DataFrameTable, pick_save_path, show_error
from utils.loaders import read_timeseries, read_dfs0_dataframe
from utils.processors import compute_statistics, format_stats, df_to_csv_bytes


class StatisticsPage(ctk.CTkFrame):
    def __init__(self, parent, state, app=None):
        super().__init__(parent, fg_color="transparent")
        self.state_obj = state
        self.app = app
        self._last_stats = None

        ctk.CTkLabel(self, text="Statistics", font=ctk.CTkFont(size=22, weight="bold")).pack(
            anchor="w", padx=6, pady=(6, 10))

        body = ctk.CTkFrame(self, fg_color="transparent")
        body.pack(fill="both", expand=True, padx=6)
        body.grid_columnconfigure(1, weight=1)
        body.grid_rowconfigure(0, weight=1)

        controls = ctk.CTkFrame(body, width=300)
        controls.grid(row=0, column=0, sticky="nsw", padx=(0, 10))

        ctk.CTkLabel(controls, text="File").pack(anchor="w", padx=10, pady=(10, 0))
        self.file_menu = ctk.CTkOptionMenu(controls, values=["(none)"], command=lambda _v: self._populate(), width=270)
        self.file_menu.pack(padx=10, pady=(0, 10))

        ctk.CTkLabel(controls, text="Element type").pack(anchor="w", padx=10)
        self.type_menu = ctk.CTkOptionMenu(controls, values=["reaches", "nodes", "catchments", "items"],
                                           command=lambda _v: self._populate(), width=270)
        self.type_menu.pack(padx=10, pady=(0, 10))

        ctk.CTkLabel(controls, text="Elements (multi-select)").pack(anchor="w", padx=10)
        self.elem_list = tk.Listbox(controls, selectmode="extended", height=10, exportselection=False,
                                     bg="#2b2b2b", fg="white", selectbackground="#1f6aa5")
        self.elem_list.pack(padx=10, pady=(0, 10), fill="x")

        ctk.CTkLabel(controls, text="Quantities (multi-select)").pack(anchor="w", padx=10)
        self.qty_list = tk.Listbox(controls, selectmode="extended", height=4, exportselection=False,
                                    bg="#2b2b2b", fg="white", selectbackground="#1f6aa5")
        self.qty_list.pack(padx=10, pady=(0, 10), fill="x")

        ctk.CTkButton(controls, text="Compute statistics", command=self._compute).pack(padx=10, pady=(4, 4), fill="x")
        ctk.CTkButton(controls, text="Export CSV", fg_color="gray30", hover_color="gray20",
                      command=self._export).pack(padx=10, pady=(0, 10), fill="x")

        self.table = DataFrameTable(body, height=22)
        self.table.grid(row=0, column=1, sticky="nsew")

    def on_show(self):
        names = (self.state_obj.res_files() + self.state_obj.dfs_files()) or ["(none)"]
        self.file_menu.configure(values=names)
        if self.file_menu.get() not in names:
            self.file_menu.set(names[0])
        self._populate()

    def _current_fd(self):
        return self.state_obj.files.get(self.file_menu.get())

    def _populate(self):
        self.elem_list.delete(0, "end")
        self.qty_list.delete(0, "end")
        fd = self._current_fd()
        if not fd:
            return
        meta = fd["metadata"]
        if fd["type"] == "res1d_type":
            etype = self.type_menu.get()
            ids = meta.get({"reaches": "reach_names", "nodes": "node_ids",
                            "catchments": "catchment_ids", "items": []}.get(etype, []), [])
            for i in ids:
                self.elem_list.insert("end", i)
            for q in meta.get("quantities", []):
                self.qty_list.insert("end", q)
        elif fd["type"] == "dfs_type":
            for it in meta.get("items", []):
                self.elem_list.insert("end", it)
            self.qty_list.insert("end", "(value)")

    def _compute(self):
        fd = self._current_fd()
        if not fd:
            return
        elems = [self.elem_list.get(i) for i in self.elem_list.curselection()]
        if not elems:
            show_error(self, "No selection", "Select at least one element.")
            return
        if fd["type"] == "dfs_type":
            df = read_dfs0_dataframe(fd, item_names=elems)
        else:
            qtys = [self.qty_list.get(i) for i in self.qty_list.curselection()] or (fd["metadata"].get("quantities") or [])[:1]
            df = read_timeseries(fd, self.type_menu.get(), elems, qtys)
        if df.empty:
            show_error(self, "No data", "No data could be read for that selection.")
            return
        stats = format_stats(compute_statistics(df))
        self._last_stats = stats
        self.state_obj.last_stats = stats
        self.table.set_dataframe(stats, index_name="Series")

    def _export(self):
        if self._last_stats is None:
            show_error(self, "Nothing to export", "Compute statistics first.")
            return
        path = pick_save_path("statistics.csv", [("CSV", "*.csv")])
        if path:
            self._last_stats.to_csv(path)
