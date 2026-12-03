import customtkinter as ctk
import numpy as np

from ui_widgets import MplPanel, show_error, show_info
from tkinter import filedialog
from utils.loaders import (
    read_dfs0_dataframe, read_dfs2_grid, dfs2_grid_stats, compute_dfs2_max_grid,
    dfs2_to_asc, read_dfsu_values, compute_dfsu_max_values, dfsu_to_asc,
)


class DfsExplorerPage(ctk.CTkFrame):
    def __init__(self, parent, state, app=None):
        super().__init__(parent, fg_color="transparent")
        self.state_obj = state
        self.app = app

        ctk.CTkLabel(self, text="DFS Explorer", font=ctk.CTkFont(size=22, weight="bold")).pack(
            anchor="w", padx=6, pady=(6, 10))

        top = ctk.CTkFrame(self, fg_color="transparent")
        top.pack(fill="x", padx=6, pady=(0, 8))
        ctk.CTkLabel(top, text="File").pack(side="left")
        self.file_menu = ctk.CTkOptionMenu(top, values=["(none)"], command=lambda _v: self._on_file_change(), width=240)
        self.file_menu.pack(side="left", padx=6)
        ctk.CTkLabel(top, text="Item").pack(side="left", padx=(16, 0))
        self.item_menu = ctk.CTkOptionMenu(top, values=["(none)"], command=lambda _v: self._refresh(), width=220)
        self.item_menu.pack(side="left", padx=6)

        self.time_var = ctk.IntVar(value=0)
        self.time_slider = ctk.CTkSlider(self, from_=0, to=1, number_of_steps=1, variable=self.time_var,
                                         command=lambda _v: self._refresh())
        self.time_slider.pack(fill="x", padx=6, pady=(0, 4))
        self.time_label = ctk.CTkLabel(self, text="Timestep: -")
        self.time_label.pack(anchor="w", padx=6)

        opt_bar = ctk.CTkFrame(self, fg_color="transparent")
        opt_bar.pack(fill="x", padx=6, pady=(4, 8))
        self.max_toggle = ctk.CTkCheckBox(opt_bar, text="Show temporal maximum instead", command=self._refresh)
        self.max_toggle.pack(side="left")
        ctk.CTkButton(opt_bar, text="Export ASCII grid (.asc)", command=self._export_asc, width=190).pack(
            side="left", padx=16)

        self.stats_label = ctk.CTkLabel(self, text="", text_color="gray60")
        self.stats_label.pack(anchor="w", padx=6, pady=(0, 6))

        self.plot_panel = MplPanel(self, figsize=(9, 6))
        self.plot_panel.pack(fill="both", expand=True, padx=6, pady=6)

    def on_show(self):
        names = (self.state_obj.dfs_files() + self.state_obj.dfsu_files()) or ["(none)"]
        self.file_menu.configure(values=names)
        if self.file_menu.get() not in names:
            self.file_menu.set(names[0])
        self._on_file_change()

    def _current_fd(self):
        return self.state_obj.files.get(self.file_menu.get())

    def _on_file_change(self):
        fd = self._current_fd()
        items = fd["metadata"].get("items", []) if fd else []
        self.item_menu.configure(values=items or ["(none)"])
        if items:
            self.item_menu.set(items[0])
        n_steps = fd["metadata"].get("n_timesteps", 1) if fd else 1
        to_val = max(1, n_steps - 1)
        self.time_slider.configure(from_=0, to=to_val, number_of_steps=to_val)
        self.time_var.set(0)
        self._refresh()

    def _refresh(self):
        fd = self._current_fd()
        item = self.item_menu.get()
        if not fd or item == "(none)":
            return
        t = int(self.time_var.get())
        self.time_label.configure(text=f"Timestep: {t}")
        kind = "surface" if "level" in item.lower() or "elevation" in item.lower() else "depth"

        self.plot_panel.clear()
        ax = self.plot_panel.fig.add_subplot(111)

        if fd["type"] == "dfs_type" and fd["metadata"].get("dfs_kind") == "dfs0":
            df = read_dfs0_dataframe(fd, item_names=[item])
            ax.plot(df.index, df[item], color="#4472C4", lw=1.3)
            ax.set_xlabel("Time")
            ax.set_title(item, fontsize=12, fontweight="bold")
            ax.grid(alpha=0.3, ls="--")
            self.stats_label.configure(text=f"min={df[item].min():.3f}  max={df[item].max():.3f}  mean={df[item].mean():.3f}")

        elif fd["type"] == "dfs_type":  # dfs2
            if self.max_toggle.get():
                grid = compute_dfs2_max_grid(fd, item)
                title = f"{item} - temporal max"
            else:
                grid = read_dfs2_grid(fd, item, time_index=t)
                title = f"{item} - t={t}"
            if grid is not None:
                im = ax.imshow(grid, origin="lower", cmap="viridis", aspect="auto")
                self.plot_panel.fig.colorbar(im, ax=ax, shrink=0.8)
                ax.set_title(title, fontsize=12, fontweight="bold")
                finite = grid[np.isfinite(grid)]
                if finite.size:
                    self.stats_label.configure(
                        text=f"min={np.nanmin(finite):.3f}  max={np.nanmax(finite):.3f}  mean={np.nanmean(finite):.3f}")

        elif fd["type"] == "dfsu_type":
            if self.max_toggle.get():
                vals = compute_dfsu_max_values(fd, item)
                title = f"{item} - temporal max"
            else:
                vals = read_dfsu_values(fd, item, time_index=t)
                title = f"{item} - t={t}"
            ex = fd["metadata"].get("element_x")
            ey = fd["metadata"].get("element_y")
            if vals is not None and ex and ey:
                sc = ax.scatter(ex, ey, c=vals, cmap="viridis", s=6)
                self.plot_panel.fig.colorbar(sc, ax=ax, shrink=0.8)
                ax.set_aspect("equal")
                ax.set_title(title, fontsize=12, fontweight="bold")
                finite = np.asarray(vals, dtype=float)
                finite = finite[np.isfinite(finite)]
                if finite.size:
                    self.stats_label.configure(
                        text=f"min={np.nanmin(finite):.3f}  max={np.nanmax(finite):.3f}  mean={np.nanmean(finite):.3f}")

        self.plot_panel.draw()

    def _export_asc(self):
        fd = self._current_fd()
        item = self.item_menu.get()
        if not fd or item == "(none)":
            return
        path = filedialog.asksaveasfilename(defaultextension=".asc", initialfile="grid.asc",
                                            filetypes=[("ESRI ASCII grid", "*.asc")])
        if not path:
            return
        try:
            if fd["type"] == "dfs_type":
                grid = compute_dfs2_max_grid(fd, item) if self.max_toggle.get() else read_dfs2_grid(fd, item, 0)
                text = dfs2_to_asc(fd, grid)
            else:
                text = dfsu_to_asc(fd, None, item_name=item, reduce_max=self.max_toggle.get(),
                                   time_index=None if self.max_toggle.get() else int(self.time_var.get()))
            with open(path, "w") as f:
                f.write(text)
            show_info(self, "Saved", f"Wrote {path}")
        except Exception as e:
            show_error(self, "Export failed", str(e))
