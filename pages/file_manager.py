import threading
import customtkinter as ctk

from ui_widgets import DataFrameTable, show_error, show_info
from tkinter import filedialog
import pandas as pd

from utils.loaders import load_file, supported_extensions

FILETYPES = [
    ("All supported", " ".join(f"*.{e.lstrip('.')}" for e in supported_extensions())),
    ("MIKE 1D results (res1d/res11)", "*.res1d *.res11 *.res *.resx"),
    ("Cross sections (xns11)", "*.xns11"),
    ("DFS grids/series (dfs0/dfs1/dfs2)", "*.dfs0 *.dfs1 *.dfs2"),
    ("Flexible mesh (dfsu)", "*.dfsu"),
    ("Spreadsheets", "*.xlsx *.csv"),
    ("All files", "*.*"),
]

TYPE_LABELS = {
    "res1d_type": "MIKE 1D result",
    "xns11_type": "Cross-section (xns11)",
    "dfs_type": "DFS grid/series",
    "dfsu_type": "Flexible mesh (dfsu)",
    "tabular_type": "Spreadsheet",
    "unknown": "Unknown",
}


class FileManagerPage(ctk.CTkFrame):
    def __init__(self, parent, state, app=None):
        super().__init__(parent, fg_color="transparent")
        self.state_obj = state
        self.app = app

        header = ctk.CTkFrame(self, fg_color="transparent")
        header.pack(fill="x", padx=6, pady=(6, 10))
        ctk.CTkLabel(header, text="File Manager", font=ctk.CTkFont(size=22, weight="bold")).pack(side="left")

        btns = ctk.CTkFrame(self, fg_color="transparent")
        btns.pack(fill="x", padx=6, pady=(0, 10))
        ctk.CTkButton(btns, text="+ Add file(s)", command=self._add_files, width=140).pack(side="left")
        ctk.CTkButton(btns, text="Remove selected", fg_color="#8a3232", hover_color="#6e2828",
                      command=self._remove_selected, width=140).pack(side="left", padx=8)
        self.status_label = ctk.CTkLabel(btns, text="", text_color="gray60")
        self.status_label.pack(side="left", padx=12)

        self.table = DataFrameTable(self, height=16)
        self.table.pack(fill="both", expand=True, padx=6, pady=6)
        self._rows_order: list[str] = []

        self.detail = ctk.CTkTextbox(self, height=140)
        self.detail.pack(fill="x", padx=6, pady=(0, 6))
        self.table.tree.bind("<<TreeviewSelect>>", self._show_detail)

        self._refresh_table()

    # ------------------------------------------------------------------ #
    def _add_files(self):
        paths = filedialog.askopenfilenames(title="Select MIKE result / geometry files", filetypes=FILETYPES)
        if not paths:
            return
        self.status_label.configure(text=f"Loading {len(paths)} file(s)...")
        self.update_idletasks()
        errors = []
        for p in paths:
            fd = load_file(p)
            name = self.state_obj.add_file(fd)
            if fd.get("error"):
                errors.append(f"{name}: {fd['error']}")
        self.status_label.configure(text=f"{len(paths)} file(s) processed.")
        self._refresh_table()
        if errors:
            show_error(self, "Some files failed to load", "\n\n".join(errors))

    def _remove_selected(self):
        sel = self.table.tree.selection()
        if not sel:
            return
        for item in sel:
            idx = self.table.tree.index(item)
            if idx < len(self._rows_order):
                self.state_obj.remove_file(self._rows_order[idx])
        self._refresh_table()

    def _refresh_table(self):
        rows = []
        self._rows_order = []
        for name, fd in self.state_obj.files.items():
            self._rows_order.append(name)
            meta = fd.get("metadata", {})
            status = "ERROR" if fd.get("error") else "OK"
            summary = self._summary(fd)
            rows.append({
                "File": name,
                "Type": TYPE_LABELS.get(fd["type"], fd["type"]),
                "Status": status,
                "Summary": summary,
            })
        df = pd.DataFrame(rows) if rows else pd.DataFrame(columns=["File", "Type", "Status", "Summary"])
        self.table.set_dataframe(df)

    @staticmethod
    def _summary(fd) -> str:
        meta = fd.get("metadata", {})
        t = fd["type"]
        if fd.get("error"):
            return fd["error"][:80]
        if t == "res1d_type":
            return f"{meta.get('n_reaches', 0)} reaches, {meta.get('n_nodes', 0)} nodes, {meta.get('n_timesteps', 0)} steps"
        if t == "xns11_type":
            return f"{meta.get('n_reaches', 0)} reaches, {meta.get('n_cross_sections', 0)} cross-sections"
        if t in ("dfs_type", "dfsu_type"):
            return f"{meta.get('n_items', 0)} items, {meta.get('n_timesteps', 0)} steps"
        if t == "tabular_type":
            return f"{meta.get('n_sheets', 0)} sheet(s)"
        return ""

    def _show_detail(self, _evt=None):
        sel = self.table.tree.selection()
        self.detail.delete("1.0", "end")
        if not sel:
            return
        idx = self.table.tree.index(sel[0])
        if idx >= len(self._rows_order):
            return
        name = self._rows_order[idx]
        fd = self.state_obj.files.get(name, {})
        meta = fd.get("metadata", {})
        lines = [f"{k}: {v}" for k, v in meta.items()
                 if k not in ("time_index", "marker_db") and not str(v).startswith("[")]
        if fd.get("traceback"):
            lines.append("")
            lines.append(fd["traceback"])
        self.detail.insert("1.0", "\n".join(lines) or "(no metadata)")

    def on_show(self):
        self._refresh_table()
