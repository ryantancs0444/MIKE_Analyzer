import tkinter as tk
import customtkinter as ctk
import pandas as pd

from ui_widgets import MplPanel, DataFrameTable, pick_save_path, show_error, export_excel_native_chart
from utils.loaders import read_timeseries, read_dfs0_dataframe
from utils.processors import df_to_csv_bytes


class TimeSeriesPage(ctk.CTkFrame):
    def __init__(self, parent, state, app=None):
        super().__init__(parent, fg_color="transparent")
        self.state_obj = state
        self.app = app
        self._last_df = pd.DataFrame()

        ctk.CTkLabel(self, text="Time Series", font=ctk.CTkFont(size=22, weight="bold")).pack(
            anchor="w", padx=6, pady=(6, 10))

        body = ctk.CTkFrame(self, fg_color="transparent")
        body.pack(fill="both", expand=True, padx=6)
        body.grid_columnconfigure(1, weight=1)
        body.grid_rowconfigure(0, weight=1)

        controls = ctk.CTkFrame(body, width=300)
        controls.grid(row=0, column=0, sticky="nsw", padx=(0, 10))

        ctk.CTkLabel(controls, text="File").pack(anchor="w", padx=10, pady=(10, 0))
        self.file_menu = ctk.CTkOptionMenu(controls, values=["(none)"], command=self._on_file_change, width=270)
        self.file_menu.pack(padx=10, pady=(0, 10))

        ctk.CTkLabel(controls, text="Element type").pack(anchor="w", padx=10)
        self.type_menu = ctk.CTkOptionMenu(controls, values=["reaches", "nodes", "catchments", "items"],
                                           command=lambda _v: self._populate_elements(), width=270)
        self.type_menu.pack(padx=10, pady=(0, 10))

        ctk.CTkLabel(controls, text="Elements (multi-select)").pack(anchor="w", padx=10)
        self.elem_list = tk.Listbox(controls, selectmode="extended", height=8, exportselection=False,
                                     bg="#2b2b2b", fg="white", selectbackground="#1f6aa5")
        self.elem_list.pack(padx=10, pady=(0, 10), fill="x")

        ctk.CTkLabel(controls, text="Quantities (multi-select)").pack(anchor="w", padx=10)
        self.qty_list = tk.Listbox(controls, selectmode="extended", height=4, exportselection=False,
                                    bg="#2b2b2b", fg="white", selectbackground="#1f6aa5")
        self.qty_list.pack(padx=10, pady=(0, 10), fill="x")

        ctk.CTkButton(controls, text="Plot", command=self._plot).pack(padx=10, pady=(4, 4), fill="x")
        ctk.CTkButton(controls, text="Export CSV", fg_color="gray30", hover_color="gray20",
                      command=self._export_csv).pack(padx=10, pady=(0, 4), fill="x")
        ctk.CTkButton(controls, text="Export Excel (live chart)", fg_color="gray30", hover_color="gray20",
                      command=self._export_excel_native_chart).pack(padx=10, pady=(0, 10), fill="x")

        right = ctk.CTkFrame(body, fg_color="transparent")
        right.grid(row=0, column=1, sticky="nsew")
        right.grid_rowconfigure(0, weight=3)
        right.grid_rowconfigure(1, weight=1)
        right.grid_columnconfigure(0, weight=1)

        self.plot_panel = MplPanel(right)
        self.plot_panel.grid(row=0, column=0, sticky="nsew")
        self.table = DataFrameTable(right, height=8)
        self.table.grid(row=1, column=0, sticky="nsew", pady=(6, 0))

    def on_show(self):
        names = (self.state_obj.res_files() + self.state_obj.dfs_files()) or ["(none)"]
        self.file_menu.configure(values=names)
        if self.file_menu.get() not in names:
            self.file_menu.set(names[0])
        self._populate_elements()

    def _on_file_change(self, _val):
        self._populate_elements()

    def _current_fd(self):
        return self.state_obj.files.get(self.file_menu.get())

    def _populate_elements(self):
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

    def _plot(self):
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
            etype = self.type_menu.get()
            df = read_timeseries(fd, etype, elems, qtys)

        if df.empty:
            show_error(self, "No data", "No data could be read for that selection.")
            return

        self._last_df = df
        self.state_obj.last_timeseries = df
        self.plot_panel.clear()
        ax = self.plot_panel.fig.add_subplot(111)
        for col in df.columns:
            ax.plot(df.index, df[col], label=str(col), lw=1.3)
        ax.set_xlabel("Time")
        ax.grid(alpha=0.3, ls="--")
        ax.legend(fontsize=8, ncol=2)
        self.plot_panel.draw()
        self.table.set_dataframe(df.reset_index())

    def _export_csv(self):
        if self._last_df.empty:
            show_error(self, "Nothing to export", "Plot something first.")
            return
        path = pick_save_path("timeseries.csv", [("CSV", "*.csv")])
        if path:
            self._last_df.to_csv(path)

    def _export_excel_native_chart(self):
        if self._last_df.empty:
            show_error(self, "Nothing to export", "Plot something first.")
            return
        path = pick_save_path("timeseries_chart.xlsx", [("Excel", "*.xlsx")])
        if path:
            export_excel_native_chart(path, self._last_df, chart_title="Time Series",
                                      x_label="Time", y_label="Value")
