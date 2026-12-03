"""
ui_widgets.py
Reusable widgets shared across pages: an embedded matplotlib canvas (with the
standard nav toolbar) and a dataframe table built on ttk.Treeview (CTk has no
native table widget, and Treeview themes fine alongside CustomTkinter).
"""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk, filedialog

import customtkinter as ctk
import matplotlib
matplotlib.use("TkAgg")
import matplotlib.pyplot as plt
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg, NavigationToolbar2Tk

import pandas as pd


class MplPanel(ctk.CTkFrame):
    """A matplotlib Figure embedded with a toolbar, ready to redraw() new content."""

    def __init__(self, parent, figsize=(8, 5)):
        super().__init__(parent, fg_color="transparent")
        self.grid_rowconfigure(0, weight=1)
        self.grid_columnconfigure(0, weight=1)

        self.fig = plt.Figure(figsize=figsize, dpi=100)
        self.canvas = FigureCanvasTkAgg(self.fig, master=self)
        self.canvas.get_tk_widget().grid(row=0, column=0, sticky="nsew")

        toolbar_frame = tk.Frame(self)
        toolbar_frame.grid(row=1, column=0, sticky="ew")
        self.toolbar = NavigationToolbar2Tk(self.canvas, toolbar_frame)
        self.toolbar.update()

    def clear(self):
        self.fig.clear()

    def draw(self):
        self.fig.tight_layout()
        self.canvas.draw()

    def save_dialog(self, default_name="plot.png"):
        path = filedialog.asksaveasfilename(
            defaultextension=".png", initialfile=default_name,
            filetypes=[("PNG image", "*.png"), ("PDF", "*.pdf"), ("SVG", "*.svg")])
        if path:
            self.fig.savefig(path, dpi=200, bbox_inches="tight")
        return path


class DataFrameTable(ctk.CTkFrame):
    """A read-only tabular view of a pandas DataFrame using ttk.Treeview."""

    def __init__(self, parent, height=12):
        super().__init__(parent, fg_color="transparent")
        self.grid_rowconfigure(0, weight=1)
        self.grid_columnconfigure(0, weight=1)

        style = ttk.Style()
        try:
            style.theme_use("clam")
        except Exception:
            pass
        style.configure("Mike.Treeview", rowheight=24, font=("Segoe UI", 10),
                         background="#2b2b2b", fieldbackground="#2b2b2b", foreground="white")
        style.configure("Mike.Treeview.Heading", font=("Segoe UI", 10, "bold"))
        style.map("Mike.Treeview", background=[("selected", "#1f6aa5")])

        self.tree = ttk.Treeview(self, style="Mike.Treeview", height=height, show="headings")
        vsb = ttk.Scrollbar(self, orient="vertical", command=self.tree.yview)
        hsb = ttk.Scrollbar(self, orient="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=vsb.set, xscrollcommand=hsb.set)

        self.tree.grid(row=0, column=0, sticky="nsew")
        vsb.grid(row=0, column=1, sticky="ns")
        hsb.grid(row=1, column=0, sticky="ew")

    def set_dataframe(self, df: "pd.DataFrame", max_rows: int = 2000, index_name: str = ""):
        for row in self.tree.get_children():
            self.tree.delete(row)

        if df is None or df.empty:
            self.tree["columns"] = ()
            return

        show_index = df.index.name is not None or not isinstance(df.index, pd.RangeIndex)
        cols = ([index_name or (df.index.name or "index")] if show_index else []) + [str(c) for c in df.columns]
        self.tree["columns"] = cols
        for c in cols:
            self.tree.heading(c, text=c)
            self.tree.column(c, width=110, anchor="center", stretch=True)

        for i, (idx, row) in enumerate(df.head(max_rows).iterrows()):
            vals = ([str(idx)] if show_index else []) + [self._fmt(v) for v in row.tolist()]
            self.tree.insert("", "end", values=vals)

    @staticmethod
    def _fmt(v):
        if isinstance(v, float):
            return f"{v:.4f}"
        return str(v)


def export_excel_with_plot(path, sheets: dict, fig=None, plot_sheet_name="Plot", image_scale=0.85):
    """
    Write one or more DataFrames to an Excel workbook, and (if a matplotlib
    Figure is given) embed a rendered image of it on its own sheet - so
    exporting to Excel automatically brings the plot along, not just the
    numbers.

    sheets: {sheet_name: DataFrame}
    fig: a matplotlib Figure (e.g. panel.fig) to embed, or None to skip.
    """
    import io
    import pandas as pd

    with pd.ExcelWriter(path, engine="xlsxwriter") as xw:
        for name, df in sheets.items():
            safe = str(name)[:31]
            df.to_excel(xw, sheet_name=safe)
            ws = xw.sheets[safe]
            ws.set_column(0, 0, 20)
            ws.set_column(1, max(1, df.shape[1]), 13)
            ws.freeze_panes(1, 1)

        if fig is not None:
            buf = io.BytesIO()
            fig.savefig(buf, format="png", dpi=200, bbox_inches="tight")
            buf.seek(0)
            ws = xw.book.add_worksheet(plot_sheet_name[:31])
            ws.insert_image("B2", "plot.png", {"image_data": buf, "x_scale": image_scale, "y_scale": image_scale})


def export_excel_native_chart(path, df, sheet_name="Data", chart_title="", x_label="", y_label="",
                              style_for=None, chart_sheet_name="Chart", extra_sheets: "dict | None" = None):
    """
    Write a DataFrame to Excel AND build a real, native Excel line chart from
    it (editable in Excel - drag it, recolor it, click a point to see its
    value, add trendlines, etc.) rather than a flattened picture.

    df: indexed by the x-axis values (e.g. chainage or time); one column per
        series.
    style_for(col_name) -> dict, optional: return {"color": "#RRGGBB",
        "dash": "dash"|"long_dash_dot_dot"|None, "width": float} to style
        that series's line. Falls back to Excel's automatic colors if the
        column isn't recognised or style_for is None.
    extra_sheets: additional {sheet_name: DataFrame} written with no chart.
    """
    import pandas as pd

    with pd.ExcelWriter(path, engine="xlsxwriter", datetime_format="yyyy-mm-dd hh:mm:ss") as xw:
        book = xw.book
        df.to_excel(xw, sheet_name=sheet_name[:31])
        ws = xw.sheets[sheet_name[:31]]
        ws.set_column(0, 0, 16)
        ws.set_column(1, max(1, df.shape[1]), 13)
        ws.freeze_panes(1, 1)

        n_rows = len(df)
        chart = book.add_chart({"type": "line"})
        for i, col in enumerate(df.columns):
            col_idx = i + 1  # column 0 is the index
            series = {
                "name": str(col),
                "categories": [sheet_name[:31], 1, 0, n_rows, 0],
                "values": [sheet_name[:31], 1, col_idx, n_rows, col_idx],
                "line": {"width": 1.75},
            }
            st = style_for(col) if style_for else None
            if st:
                series["line"] = {k: v for k, v in {
                    "color": st.get("color"),
                    "dash_type": st.get("dash"),
                    "width": st.get("width", 1.75),
                }.items() if v is not None}
            chart.add_series(series)

        chart.set_title({"name": chart_title})
        chart.set_x_axis({"name": x_label})
        chart.set_y_axis({"name": y_label})
        chart.set_size({"width": 920, "height": 520})
        chart.set_legend({"position": "bottom"})

        chart_ws = book.add_worksheet(chart_sheet_name[:31])
        chart_ws.insert_chart("B2", chart)

        if extra_sheets:
            for name, extra_df in extra_sheets.items():
                extra_df.to_excel(xw, sheet_name=str(name)[:31], index=False)


def pick_files(filetypes, multiple=True):
    if multiple:
        return filedialog.askopenfilenames(filetypes=filetypes)
    return filedialog.askopenfilename(filetypes=filetypes)


def pick_save_path(default_name, filetypes):
    return filedialog.asksaveasfilename(initialfile=default_name, filetypes=filetypes)


def show_error(parent, title, message):
    from tkinter import messagebox
    messagebox.showerror(title, message, parent=parent)


def show_info(parent, title, message):
    from tkinter import messagebox
    messagebox.showinfo(title, message, parent=parent)
