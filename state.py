"""
state.py
Shared application state for the desktop app - one instance passed to every page.
Deliberately plain (no framework magic) so pages can read/write it directly.
"""

from __future__ import annotations
from pathlib import Path


class AppState:
    def __init__(self):
        # display_name -> file_dict (as returned by utils.loaders.load_file)
        self.files: dict[str, dict] = {}
        # callbacks pages register so other pages can be notified of changes
        self._listeners = []
        # last computed result from each analysis page, for the Export page
        self.last_timeseries = None    # pd.DataFrame
        self.last_stats = None         # pd.DataFrame
        self.last_profile = None       # pd.DataFrame
        self.last_capacity = None      # pd.DataFrame (summary)

    def add_file(self, file_dict: dict):
        name = file_dict["display_name"]
        # never silently overwrite - loaders.save_uploaded-style suffixing
        base = name
        i = 1
        while name in self.files:
            stem = Path(base).stem
            suffix = Path(base).suffix
            name = f"{stem}_{i}{suffix}"
            i += 1
        file_dict["display_name"] = name
        self.files[name] = file_dict
        self._notify()
        return name

    def remove_file(self, name: str):
        self.files.pop(name, None)
        self._notify()

    def res_files(self) -> list[str]:
        return [n for n, f in self.files.items() if f["type"] == "res1d_type" and not f.get("error")]

    def xns_files(self) -> list[str]:
        return [n for n, f in self.files.items() if f["type"] == "xns11_type" and not f.get("error")]

    def dfs_files(self) -> list[str]:
        return [n for n, f in self.files.items() if f["type"] in ("dfs_type",) and not f.get("error")]

    def dfsu_files(self) -> list[str]:
        return [n for n, f in self.files.items() if f["type"] == "dfsu_type" and not f.get("error")]

    def tabular_files(self) -> list[str]:
        return [n for n, f in self.files.items() if f["type"] == "tabular_type" and not f.get("error")]

    def on_change(self, callback):
        self._listeners.append(callback)

    def _notify(self):
        for cb in list(self._listeners):
            try:
                cb()
            except Exception:
                pass
