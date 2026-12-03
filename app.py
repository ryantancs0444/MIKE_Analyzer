#!/usr/bin/env python3
"""
MIKE Results Analyzer - desktop edition
========================================
Native CustomTkinter rewrite of the Streamlit app. Same underlying logic
(utils/loaders.py, flow_capacity.py, processors.py, xns_editor.py), a real
desktop UI instead of a browser + bundled-Python launcher.

Run:  python app.py
Deps: pip install -r requirements.txt
"""

import sys
import os
import time
import traceback
import importlib
import customtkinter as ctk

from state import AppState

ctk.set_appearance_mode("dark")
ctk.set_default_color_theme("blue")

# (display name, icon, module path, class name) - modules are imported and
# pages are constructed lazily, on first visit, rather than all 12 up front.
# Two of these (XS Converter, Drainage Shapes) alone take the better part of
# a second to build, so deferring every page until it's actually opened is
# what makes the app start up quickly.
NAV = [
    ("Home",                 "\U0001F3E0", "pages.home", "HomePage"),
    ("File Manager",         "\U0001F4C1", "pages.file_manager", "FileManagerPage"),
    ("Element Browser",      "\U0001F333", "pages.element_browser", "ElementBrowserPage"),
    ("Time Series",          "\U0001F4C8", "pages.time_series", "TimeSeriesPage"),
    ("Statistics",           "\U0001F4CA", "pages.statistics", "StatisticsPage"),
    ("Longitudinal Profile", "\U0001F30A", "pages.longitudinal_profile", "LongitudinalProfilePage"),
    ("Flow Capacity",        "\U0001F309", "pages.flow_capacity", "FlowCapacityPage"),
    ("Export",               "\U0001F4E4", "pages.export", "ExportPage"),
    ("XNS Editor",           "\U0000270F", "pages.xns_editor", "XnsEditorPage"),
    ("DFS Explorer",         "\U0001F5FA", "pages.dfs_explorer", "DfsExplorerPage"),
    ("Drainage Shapes",      "\U0001F6E0", "pages.drainage_shapes", "DrainageShapesPage"),
    ("XS Converter",         "\U0001F4D0", "pages.xs_converter", "XSConverterPage"),
]


class MikeAnalyzerApp(ctk.CTk):
    def __init__(self):
        super().__init__()
        self.title("MIKE Results Analyzer")
        self.geometry("1400x900")
        self.minsize(1100, 700)
        self._start_maximized()

        self.state_obj = AppState()

        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(0, weight=1)

        self._build_sidebar()

        self.container = ctk.CTkFrame(self, fg_color="transparent")
        self.container.grid(row=0, column=1, sticky="nsew", padx=(0, 10), pady=10)
        self.container.grid_rowconfigure(0, weight=1)
        self.container.grid_columnconfigure(0, weight=1)

        self.pages: dict[str, ctk.CTkFrame] = {}  # built lazily, see show_page()
        self._current = None

        self._loading_label = ctk.CTkLabel(
            self.container, text="Loading...", font=ctk.CTkFont(size=14), text_color="gray60")
        self._loading_label.grid(row=0, column=0, sticky="nsew")

        self.state_obj.on_change(self._on_state_change)
        self._on_state_change()

        self.show_page("Home")

        self.protocol("WM_DELETE_WINDOW", self._on_close)

    def _start_maximized(self):
        """Open filling the screen instead of a fixed-size window every
        launch. Windows supports a proper native maximize (still has the
        normal title bar, minimize/restore/close buttons, and can be
        un-maximized like any other window); other platforms - or an
        environment where 'zoomed' isn't a valid state - fall back to
        just resizing the window to the full screen dimensions."""
        try:
            self.state("zoomed")
        except Exception:
            try:
                w = self.winfo_screenwidth()
                h = self.winfo_screenheight()
                self.geometry(f"{w}x{h}+0+0")
            except Exception:
                pass

    def _on_close(self):
        """CustomTkinter schedules a recurring DPI-scaling watcher via
        .after() that keeps trying to fire after the window is destroyed,
        which spams 'invalid command name ... ("after" script)' in the
        terminal (a known CTk issue, harmless but noisy). Destroying first,
        then hard-exiting the process, stops any further Tcl callbacks from
        running at all instead of letting them error out one by one."""
        self.destroy()
        os._exit(0)

    # ------------------------------------------------------------------ #
    def _build_sidebar(self):
        sidebar = ctk.CTkFrame(self, width=230, corner_radius=0)
        sidebar.grid(row=0, column=0, sticky="nsw")
        sidebar.grid_rowconfigure(len(NAV) + 2, weight=1)

        ctk.CTkLabel(sidebar, text="\U0001F4A7 MIKE Analyzer",
                     font=ctk.CTkFont(size=19, weight="bold")).grid(
            row=0, column=0, padx=20, pady=(22, 4), sticky="w")
        ctk.CTkLabel(sidebar, text="Results explorer - desktop",
                     font=ctk.CTkFont(size=11), text_color="gray60").grid(
            row=1, column=0, padx=20, pady=(0, 18), sticky="w")

        self._nav_buttons = {}
        for i, (name, icon, _mod, _cls) in enumerate(NAV, start=2):
            btn = ctk.CTkButton(
                sidebar, text=f"{icon}   {name}", anchor="w",
                fg_color="transparent", text_color=("gray10", "gray90"),
                hover_color=("gray80", "gray25"), height=36,
                command=lambda n=name: self.show_page(n),
            )
            btn.grid(row=i, column=0, padx=10, pady=2, sticky="ew")
            self._nav_buttons[name] = btn

        self.file_count_label = ctk.CTkLabel(
            sidebar, text="0 files loaded", font=ctk.CTkFont(size=11), text_color="gray60")
        self.file_count_label.grid(row=len(NAV) + 3, column=0, padx=20, pady=(0, 14), sticky="w")

    def _on_state_change(self):
        n = len(self.state_obj.files)
        self.file_count_label.configure(text=f"{n} file{'s' if n != 1 else ''} loaded")

    def _build_page(self, name: str) -> ctk.CTkFrame:
        """Import the page's module and construct it, on first visit only."""
        _display, _icon, module_path, class_name = next(
            item for item in NAV if item[0] == name)
        module = importlib.import_module(module_path)
        cls = getattr(module, class_name)
        frame = cls(self.container, self.state_obj, app=self)
        frame.grid(row=0, column=0, sticky="nsew")
        return frame

    # ------------------------------------------------------------------ #
    def show_page(self, name: str):
        for n, btn in self._nav_buttons.items():
            btn.configure(fg_color=("gray75", "gray28") if n == name else "transparent")

        if name not in self.pages:
            self._loading_label.tkraise()
            self.update_idletasks()  # actually paint "Loading..." before the build blocks the UI thread
            try:
                self.pages[name] = self._build_page(name)
            except Exception:
                traceback.print_exc()
                self._loading_label.configure(text=f"Failed to load {name} - see console/log.")
                return

        page = self.pages[name]
        page.tkraise()
        if hasattr(page, "on_show"):
            try:
                page.on_show()
            except Exception:
                traceback.print_exc()
        self._current = name


def _log_crash(exc: BaseException) -> str:
    """Write the full traceback to a log file next to the app (or next to
    the .exe when frozen), since there's no console window to see it in.
    Returns the log file path."""
    log_dir = os.path.dirname(os.path.abspath(sys.argv[0]))
    log_path = os.path.join(log_dir, "mike_analyzer_error.log")
    try:
        with open(log_path, "a", encoding="utf-8") as f:
            f.write(f"\n--- {time.strftime('%Y-%m-%d %H:%M:%S')} ---\n")
            traceback.print_exc(file=f)
    except Exception:
        pass  # if we can't even write the log, still try to show the popup below
    return log_path


def main():
    app = MikeAnalyzerApp()
    app.mainloop()


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        log_path = _log_crash(e)
        try:
            import tkinter as tk
            from tkinter import messagebox
            root = tk.Tk()
            root.withdraw()
            messagebox.showerror(
                "MIKE Analyzer - unexpected error",
                f"Something went wrong and the app needs to close.\n\n"
                f"{type(e).__name__}: {e}\n\n"
                f"Full details were saved to:\n{log_path}\n\n"
                f"Send that file along if you're reporting this.",
            )
        except Exception:
            pass  # if even the popup fails, the log file is still the fallback
        sys.exit(1)
