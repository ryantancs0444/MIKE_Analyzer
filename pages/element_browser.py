import customtkinter as ctk
import pandas as pd

from ui_widgets import DataFrameTable


class ElementBrowserPage(ctk.CTkFrame):
    def __init__(self, parent, state, app=None):
        super().__init__(parent, fg_color="transparent")
        self.state_obj = state
        self.app = app

        ctk.CTkLabel(self, text="Element Browser", font=ctk.CTkFont(size=22, weight="bold")).pack(
            anchor="w", padx=6, pady=(6, 10))

        bar = ctk.CTkFrame(self, fg_color="transparent")
        bar.pack(fill="x", padx=6, pady=(0, 8))
        ctk.CTkLabel(bar, text="Result file:").pack(side="left", padx=(0, 6))
        self.file_menu = ctk.CTkOptionMenu(bar, values=["(none)"], command=self._on_file_change, width=280)
        self.file_menu.pack(side="left")
        ctk.CTkLabel(bar, text="Element type:").pack(side="left", padx=(20, 6))
        self.type_menu = ctk.CTkOptionMenu(bar, values=["reaches", "nodes", "catchments"],
                                           command=lambda _v: self._refresh_table())
        self.type_menu.pack(side="left")

        self.summary = ctk.CTkLabel(self, text="", text_color="gray60")
        self.summary.pack(anchor="w", padx=6, pady=(0, 6))

        self.table = DataFrameTable(self, height=18)
        self.table.pack(fill="both", expand=True, padx=6, pady=6)

    def on_show(self):
        names = self.state_obj.res_files() or ["(none)"]
        self.file_menu.configure(values=names)
        if self.file_menu.get() not in names:
            self.file_menu.set(names[0])
        self._refresh_table()

    def _on_file_change(self, _val):
        self._refresh_table()

    def _refresh_table(self):
        name = self.file_menu.get()
        fd = self.state_obj.files.get(name)
        if not fd or fd["type"] != "res1d_type":
            self.table.set_dataframe(pd.DataFrame())
            self.summary.configure(text="Load a res1d/res11 file in File Manager first.")
            return

        meta = fd["metadata"]
        etype = self.type_menu.get()
        ids = meta.get({"reaches": "reach_names", "nodes": "node_ids", "catchments": "catchment_ids"}[etype], [])
        quantities = meta.get("quantities", [])

        self.summary.configure(
            text=f"{len(meta.get('reach_names', []))} reaches | {len(meta.get('node_ids', []))} nodes | "
                 f"{len(meta.get('catchment_ids', []))} catchments | quantities: {', '.join(quantities) or '-'}")

        df = pd.DataFrame({etype[:-1].capitalize() + " ID": ids})
        self.table.set_dataframe(df)
