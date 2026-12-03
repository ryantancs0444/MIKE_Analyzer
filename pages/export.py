import customtkinter as ctk
import pandas as pd

from ui_widgets import show_error, show_info
from tkinter import filedialog


class ExportPage(ctk.CTkFrame):
    def __init__(self, parent, state, app=None):
        super().__init__(parent, fg_color="transparent")
        self.state_obj = state
        self.app = app

        ctk.CTkLabel(self, text="Export", font=ctk.CTkFont(size=22, weight="bold")).pack(
            anchor="w", padx=6, pady=(6, 10))
        ctk.CTkLabel(self, text="Gathers the latest result from each analysis page into one workbook.\n"
                                "Run Time Series / Statistics / Longitudinal Profile / Flow Capacity first.",
                     text_color="gray60", justify="left").pack(anchor="w", padx=6, pady=(0, 16))

        self.check_vars = {}
        names = ["Time Series", "Statistics", "Longitudinal Profile", "Flow Capacity", "File Manager summary"]
        for n in names:
            var = ctk.CTkCheckBox(self, text=n)
            var.select()
            var.pack(anchor="w", padx=20, pady=4)
            self.check_vars[n] = var

        self.status = ctk.CTkLabel(self, text="", text_color="gray60")
        self.status.pack(anchor="w", padx=6, pady=(10, 0))

        ctk.CTkButton(self, text="Export to Excel...", command=self._export, width=200).pack(
            anchor="w", padx=6, pady=16)

    def on_show(self):
        pass

    def _export(self):
        sheets = {}
        if self.check_vars["Time Series"].get() and self.state_obj.last_timeseries is not None:
            sheets["Time Series"] = self.state_obj.last_timeseries
        if self.check_vars["Statistics"].get() and self.state_obj.last_stats is not None:
            sheets["Statistics"] = self.state_obj.last_stats
        if self.check_vars["Longitudinal Profile"].get() and self.state_obj.last_profile is not None:
            sheets["Longitudinal Profile"] = self.state_obj.last_profile
        if self.check_vars["Flow Capacity"].get() and self.state_obj.last_capacity is not None:
            sheets["Flow Capacity Summary"] = self.state_obj.last_capacity
        if self.check_vars["File Manager summary"].get():
            rows = []
            for name, fd in self.state_obj.files.items():
                meta = fd.get("metadata", {})
                rows.append({"File": name, "Type": fd["type"],
                            "Error": fd.get("error") or ""})
            if rows:
                sheets["Files"] = pd.DataFrame(rows)

        if not sheets:
            show_error(self, "Nothing to export", "No results available yet - run the analysis pages first.")
            return

        path = filedialog.asksaveasfilename(defaultextension=".xlsx", initialfile="mike_export.xlsx",
                                            filetypes=[("Excel", "*.xlsx")])
        if not path:
            return
        with pd.ExcelWriter(path, engine="xlsxwriter") as xw:
            for name, df in sheets.items():
                safe = name[:31]
                df.to_excel(xw, sheet_name=safe)
        self.status.configure(text=f"Wrote {len(sheets)} sheet(s) to {path}")
        show_info(self, "Export complete", f"Wrote {len(sheets)} sheet(s) to:\n{path}")
