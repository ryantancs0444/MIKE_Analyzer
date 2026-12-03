"""
Drainage Cross Section Generator -- CustomTkinter Desktop App (all shapes)
------------------------------------------------------------------------------
Native desktop GUI, no browser, no server. Run with:

    pip install customtkinter matplotlib
    python drainage_shapes_customtkinter_app.py

Two tabs:
  - Open channel: pick a shape (rectangular, trapezoidal, triangular,
    u_drain, semi_circular, parabolic, egg_invert), enter dimensions, get
    a live drawing plus a station-elevation point table/export for
    hydraulic models (HEC-RAS GR editor, SWMM transect, etc.)
  - Closed conduit: pick a pipe/culvert shape (circular, box, egg,
    horseshoe, arch, ellipses) and get the shape keyword + dimensions to
    enter directly into a model's conduit editor (these are NOT defined
    by station-elevation in real models).

Requires drainage_cross_sections.py in the same folder.
"""

import csv
import json
import os
import math
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

import customtkinter as ctk
import matplotlib
matplotlib.use("TkAgg")
import matplotlib.pyplot as plt
import matplotlib.patches as patches
from matplotlib.path import Path
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg

import utils.drainage_cross_sections as dxs

# NOTE: appearance mode / color theme are set once by the main app (app.py);
# this module no longer sets them globally since it's an embedded page now.


# ============================================================================
# Shape field definitions (open channel)
# ============================================================================
OPEN_SHAPE_FIELDS = {
    "rectangular": [("width", "Width (m)", 0.60), ("depth", "Depth (m)", 0.60),
                     ("fillet_radius", "Invert rounding (m, 0=flat)", 0.0)],
    "trapezoidal": [("bottom_width", "Bottom width (m)", 0.40), ("depth", "Depth (m)", 0.80),
                     ("top_width", "Top width (m)", 1.60),
                     ("fillet_radius", "Corner rounding (m, 0=sharp)", 0.0)],
    "triangular": [("depth", "Depth (m)", 0.50), ("side_slope", "Side slope (H:1V)", 2.0),
                    ("fillet_radius", "Invert point rounding (m, 0=sharp V)", 0.0)],
    "u_drain": [("width", "Width (m)", 0.60), ("depth", "Depth (m)", 0.60)],
    "semi_circular": [("diameter", "Diameter (m)", 0.60)],
    "parabolic": [("top_width", "Top width (m)", 1.00), ("depth", "Depth (m)", 0.50)],
    "egg_invert": [("height", "Full egg height (m)", 0.90)],
}

DEFAULT_INVERT = 10.00
DEFAULT_GROUND = 10.75

def _user_data_dir() -> str:
    """A writable per-user folder that works whether running from source or
    frozen into an exe (PyInstaller's bundle folder is not reliably writable,
    especially for onefile builds which extract to a fresh temp dir each run)."""
    base = os.environ.get("APPDATA") or os.path.expanduser("~")
    d = os.path.join(base, "MIKE_Analyzer")
    os.makedirs(d, exist_ok=True)
    return d

PRESETS_FILE = os.path.join(_user_data_dir(), "drainage_presets.json")

# Starter presets so switching between common sizes is one click, not a retype
DEFAULT_PRESETS = {
    "U-drain 0.9 x 0.9": {
        "shape": "u_drain",
        "vals": {"width": "0.90", "depth": "0.90"},
        "common": {"ground_level": "10.90", "wall_thickness": "0.15", "bank_width": "1.0"},
        "extra": {"round_pct": "50", "notch_w": "0.20", "notch_d": "0.15", "lean_mm": "50",
                  "grating": True, "rebar_main": "T12", "rebar_sp": "150", "rebar_corner": "4T12"},
    },
    "U-drain 1.2 x 1.2": {
        "shape": "u_drain",
        "vals": {"width": "1.20", "depth": "1.20"},
        "common": {"ground_level": "11.20", "wall_thickness": "0.15", "bank_width": "1.0"},
        "extra": {"round_pct": "50", "notch_w": "0.25", "notch_d": "0.20", "lean_mm": "50",
                  "grating": True, "rebar_main": "T12", "rebar_sp": "150", "rebar_corner": "4T12"},
    },
}


def shape_vertical_extent(shape, vals):
    """How far below ground level (GL) the top of this shape's channel
    sits, i.e. GL - this = invert level. Most shapes use their 'depth'
    field directly; a few need conversion (semi-circular's opening is
    only its radius; egg_invert's open top is bounded to its widest
    point, not the full egg height)."""
    if shape == "semi_circular":
        return vals["diameter"] / 2.0
    if shape == "egg_invert":
        return vals["height"] * 0.35  # matches default widest_frac in drainage_cross_sections
    return vals["depth"]


def shape_extent_field(shape):
    """The (field_key, extent -> field_value) inverse of shape_vertical_extent,
    used when the user edits invert level directly and the linked
    dimension field needs to update to match (with GL held fixed)."""
    if shape == "semi_circular":
        return "diameter", lambda extent: 2.0 * extent
    if shape == "egg_invert":
        return "height", lambda extent: extent / 0.35
    return "depth", lambda extent: extent

CLOSED_SHAPE_FIELDS = {
    "circular": [("diameter", "Diameter (m)", 0.60)],
    "box": [("height", "Height (m)", 0.60), ("width", "Width (m)", 0.90)],
    "egg": [("height", "Full height (m)", 0.90)],
    "horseshoe": [("height", "Full height (m)", 0.75)],
    "arch": [("height", "Height (m)", 0.60), ("width", "Width (m)", 0.90)],
    "horiz_ellipse": [("height", "Height / minor axis (m)", 0.45), ("width", "Width / major axis (m)", 0.60)],
    "vert_ellipse": [("height", "Height / major axis (m)", 0.60), ("width", "Width / minor axis (m)", 0.45)],
}


# ============================================================================
# Drawing: rich U-drain figure (construction detail)
# ============================================================================
def _leader(ax, xy, xytext, color="black", lw=0.7):
    """Cheap replacement for ax.annotate(..., arrowprops=dict(arrowstyle='-')).
    A plain Line2D is far faster to render on repeated redraws than routing
    through matplotlib's FancyArrowPatch/annotate machinery (profiling showed
    annotate's bezier-clipping was the single biggest cost in live redraws)."""
    ax.plot([xy[0], xytext[0]], [xy[1], xytext[1]], color=color, lw=lw)


def _dim_line(ax, p1, p2, color="black", lw=1):
    """Cheap replacement for a double-headed ax.annotate dimension arrow --
    a plain line plus triangle end-markers (only handles axis-aligned lines,
    which is all this tool ever draws)."""
    x1, y1 = p1
    x2, y2 = p2
    ax.plot([x1, x2], [y1, y2], color=color, lw=lw)
    if abs(y1 - y2) < 1e-9:
        m1, m2 = "<", ">"
    else:
        m1, m2 = "v", "^"
    ax.plot([x1], [y1], marker=m1, markersize=5, color=color)
    ax.plot([x2], [y2], marker=m2, markersize=5, color=color)


def build_u_drain_figure(width, depth, invert_level, ground_level, wall_thickness, base_thickness,
                          fillet_radius, notch_width, notch_depth, notch_radius,
                          show_grating, grating_thickness, lean_concrete_thickness,
                          rebar_main, rebar_spacing_mm, rebar_corner, title="U-Drain Cross Section",
                          ax=None):
    wall_top = invert_level + depth
    outer_bottom = invert_level - base_thickness
    inner_left, inner_right = -width / 2.0, width / 2.0
    outer_left, outer_right = inner_left - wall_thickness, inner_right + wall_thickness
    outer_width = outer_right - outer_left
    channel_top = wall_top
    profile = dxs._u_drain_profile(width, invert_level, channel_top, fillet_radius,
                                    notch_width=notch_width, notch_depth=notch_depth,
                                    notch_radius=notch_radius)
    profile = dxs.ensure_center_point(profile)

    if ax is None:
        fig, ax = plt.subplots(figsize=(7.2, 6.4))
    else:
        ax.clear()
        fig = ax.figure

    ground_margin = max(outer_width * 1.2, 1.0)
    ax.add_patch(patches.Rectangle((outer_left - ground_margin, ground_level - 0.05),
                                    ground_margin, 0.05, facecolor="#c9a875", edgecolor="none"))
    ax.add_patch(patches.Rectangle((outer_right, ground_level - 0.05),
                                    ground_margin, 0.05, facecolor="#c9a875", edgecolor="none"))
    ax.plot([outer_left - ground_margin, outer_left], [ground_level, ground_level], color="#6b4f2a", lw=1.2)
    ax.plot([outer_right, outer_right + ground_margin], [ground_level, ground_level], color="#6b4f2a", lw=1.2)

    outer = [(outer_left, outer_bottom), (outer_right, outer_bottom),
             (outer_right, wall_top), (outer_left, wall_top), (outer_left, outer_bottom)]
    inner = list(profile)
    inner[0] = (inner_left, wall_top + 0.5)
    inner[-1] = (inner_right, wall_top + 0.5)
    inner.append(inner[0])
    codes_outer = [Path.MOVETO] + [Path.LINETO] * (len(outer) - 2) + [Path.CLOSEPOLY]
    codes_inner = [Path.MOVETO] + [Path.LINETO] * (len(inner) - 2) + [Path.CLOSEPOLY]
    path = Path(outer + inner, codes_outer + codes_inner)
    ax.add_patch(patches.PathPatch(path, facecolor="#b0b0b0", edgecolor="black", lw=1.5, hatch="///"))

    chan_poly = [(inner_left, channel_top)] + profile[1:-1] + [(inner_right, channel_top)]
    ax.add_patch(patches.Polygon(chan_poly, closed=True, facecolor="#dff0fa", edgecolor="none", zorder=0))

    lc_margin = 0.1
    lc_top, lc_bottom = outer_bottom, outer_bottom - lean_concrete_thickness
    ax.add_patch(patches.Rectangle((outer_left - lc_margin, lc_bottom), outer_width + 2 * lc_margin,
                                    lean_concrete_thickness, facecolor="#f5e642", edgecolor="black", lw=0.8))
    _leader(ax, (outer_right + lc_margin, (lc_top + lc_bottom) / 2),
            (outer_right + 0.5, (lc_top + lc_bottom) / 2 - 0.15))
    ax.text(outer_right + 0.5, (lc_top + lc_bottom) / 2 - 0.15,
            f"{int(round(lean_concrete_thickness * 1000))}mm thk. lean concrete",
            fontsize=8.5, va="center", ha="left")

    if show_grating:
        gy0 = wall_top
        n_bars = max(6, int(width / 0.03))
        bar_w = width / n_bars
        for i in range(n_bars):
            x0 = inner_left + i * bar_w
            ax.add_patch(patches.Rectangle((x0 + bar_w * 0.12, gy0), bar_w * 0.76, grating_thickness,
                                            facecolor="#1d5fa8", edgecolor="black", lw=0.3))
        nv = min(0.04, wall_thickness * 0.5)
        for side in (-1, 1):
            xw = inner_left if side < 0 else inner_right - nv
            ax.add_patch(patches.Rectangle((xw, gy0), nv, grating_thickness,
                                            facecolor="white", edgecolor="black", lw=0.6, zorder=5))
        _leader(ax, (0, gy0 + grating_thickness), (0, gy0 + grating_thickness + 0.35), lw=0.8)
        ax.plot([0], [gy0 + grating_thickness], marker="v", markersize=5, color="black")
        ax.text(0, gy0 + grating_thickness + 0.35, "M.S. grating", fontsize=9, ha="center", va="bottom")

    rebar_label = f"{rebar_main}@{rebar_spacing_mm} C/C"
    _leader(ax, (outer_left, (wall_top + invert_level) / 2),
            (outer_left - ground_margin * 0.55, (wall_top + invert_level) / 2 + 0.1))
    ax.text(outer_left - ground_margin * 0.55, (wall_top + invert_level) / 2 + 0.1,
            rebar_label, fontsize=8.5, va="center", ha="left")
    _leader(ax, (outer_left + wall_thickness * 0.5, wall_top - 0.03),
            (outer_left - ground_margin * 0.55, wall_top + 0.15))
    ax.text(outer_left - ground_margin * 0.55, wall_top + 0.15,
            rebar_corner, fontsize=8.5, va="center", ha="left")

    dim_y = channel_top + (0.55 if show_grating else 0.18)
    _dim_line(ax, (inner_left, dim_y), (inner_right, dim_y))
    ax.plot([inner_left, inner_left], [channel_top, dim_y], color="black", lw=0.7)
    ax.plot([inner_right, inner_right], [channel_top, dim_y], color="black", lw=0.7)
    ax.text(0, dim_y + 0.05, f"Width = {width:.2f} m", ha="center", va="bottom", fontsize=10, fontweight="bold")

    dim_x = outer_right + 0.9
    _dim_line(ax, (dim_x, invert_level), (dim_x, wall_top))
    ax.plot([outer_right, dim_x], [wall_top, wall_top], color="black", lw=0.7)
    ax.plot([outer_right, dim_x], [invert_level, invert_level], color="black", lw=0.7)
    ax.text(dim_x + 0.08, (wall_top + invert_level) / 2, f"Depth = {depth:.2f} m",
            ha="left", va="center", fontsize=10, fontweight="bold", rotation=90)

    _leader(ax, (0, invert_level), (outer_left - ground_margin * 0.55, invert_level - 0.25), color="#0b5394", lw=0.8)
    ax.text(outer_left - ground_margin * 0.55, invert_level - 0.25, f"IL {invert_level:.2f} m",
            fontsize=9, va="center", ha="left", color="#0b5394")
    ax.text(outer_left - ground_margin * 0.5, ground_level + 0.25, f"GL {ground_level:.2f} m",
            fontsize=9, ha="center", color="#6b4f2a", fontweight="bold")

    if notch_width > 1e-9 and notch_depth > 1e-9:
        shelf_y = invert_level + notch_depth
        _leader(ax, (notch_width / 2, shelf_y), (dim_x - 0.6, shelf_y - 0.15), color="#0b5394")
        ax.text(dim_x - 0.6, shelf_y - 0.15, f"Notch {notch_width:.2f}x{notch_depth:.2f} m",
                fontsize=8.5, va="center", ha="left", color="#0b5394")

    ax.set_title(title, fontsize=13, fontweight="bold", pad=15)
    ax.set_aspect("equal")
    ax.axis("off")
    pad = 0.6
    ax.set_xlim(outer_left - ground_margin - pad, dim_x + pad * 1.6)
    ax.set_ylim(lc_bottom - pad, dim_y + pad + (0.4 if show_grating else 0))
    fig.tight_layout()
    return fig


# ============================================================================
# Drawing: generic profile figure (for all other open-channel shapes)
# ============================================================================
def build_generic_figure(shape, profile, ground_level, wall_thickness, title, ax=None):
    xs = [p[0] for p in profile]
    ys = [p[1] for p in profile]
    inner_left, inner_right = min(xs), max(xs)
    top_elev = max(ys)
    invert_level = min(ys)
    outer_left, outer_right = inner_left - wall_thickness, inner_right + wall_thickness

    if ax is None:
        fig, ax = plt.subplots(figsize=(7.2, 6.4))
    else:
        ax.clear()
        fig = ax.figure
    span = outer_right - outer_left
    ground_margin = max(span * 1.0, 1.0)

    ax.plot([outer_left - ground_margin, outer_left], [ground_level, ground_level], color="#6b4f2a", lw=1.4)
    ax.plot([outer_right, outer_right + ground_margin], [ground_level, ground_level], color="#6b4f2a", lw=1.4)
    ax.add_patch(patches.Rectangle((outer_left - ground_margin, ground_level - 0.04), ground_margin, 0.04,
                                    facecolor="#c9a875", edgecolor="none"))
    ax.add_patch(patches.Rectangle((outer_right, ground_level - 0.04), ground_margin, 0.04,
                                    facecolor="#c9a875", edgecolor="none"))

    if wall_thickness > 1e-9:
        outer_poly = [(outer_left, top_elev), (outer_left, invert_level - wall_thickness),
                      (outer_right, invert_level - wall_thickness), (outer_right, top_elev)]
        # simple lined channel: draw a thick border following the profile, offset outward
        ax.plot(xs, ys, color="black", lw=1.2)
        ax.fill(xs, ys, color="#dff0fa", alpha=0.7, zorder=1)
        ax.fill_between(xs, ys, invert_level - wall_thickness, color="#b0b0b0", hatch="///",
                         edgecolor="black", lw=1, zorder=0)
    else:
        ax.plot(xs, ys, color="black", lw=1.4)
        ax.fill(xs, ys, color="#dff0fa", alpha=0.7, zorder=1)

    dim_y = top_elev + 0.35
    _dim_line(ax, (inner_left, dim_y), (inner_right, dim_y))
    ax.plot([inner_left, inner_left], [top_elev, dim_y], color="black", lw=0.6)
    ax.plot([inner_right, inner_right], [top_elev, dim_y], color="black", lw=0.6)
    ax.text((inner_left + inner_right) / 2, dim_y + 0.05, f"Top width = {inner_right - inner_left:.2f} m",
            ha="center", va="bottom", fontsize=10, fontweight="bold")

    dim_x = outer_right + 0.5
    _dim_line(ax, (dim_x, invert_level), (dim_x, top_elev))
    ax.plot([outer_right, dim_x], [top_elev, top_elev], color="black", lw=0.6)
    ax.plot([outer_right, dim_x], [invert_level, invert_level], color="black", lw=0.6)
    ax.text(dim_x + 0.08, (top_elev + invert_level) / 2, f"Depth = {top_elev - invert_level:.2f} m",
            ha="left", va="center", fontsize=10, fontweight="bold", rotation=90)

    _leader(ax, (0, invert_level), (outer_left - ground_margin * 0.5, invert_level - 0.2), color="#0b5394", lw=0.8)
    ax.text(outer_left - ground_margin * 0.5, invert_level - 0.2, f"IL {invert_level:.2f} m",
            fontsize=9, va="center", ha="left", color="#0b5394")
    ax.text(outer_left - ground_margin * 0.5, ground_level + 0.2, f"GL {ground_level:.2f} m",
            fontsize=9, ha="center", color="#6b4f2a", fontweight="bold")

    ax.set_title(title, fontsize=13, fontweight="bold", pad=15)
    ax.set_aspect("equal")
    ax.axis("off")
    pad = 0.5
    ax.set_xlim(outer_left - ground_margin - pad, dim_x + pad * 1.6)
    ax.set_ylim(invert_level - wall_thickness - pad, dim_y + pad)
    fig.tight_layout()
    return fig


# ============================================================================
# Closed-conduit schematic (simple, illustrative only)
# ============================================================================
def build_closed_conduit_figure(shape, height, width, title):
    fig, ax = plt.subplots(figsize=(5.5, 5.5))
    if shape == "circular":
        r = height / 2
        ax.add_patch(patches.Circle((0, 0), r, facecolor="#dff0fa", edgecolor="black", lw=1.5))
        ax.annotate("", xy=(r, 0), xytext=(-r, 0), arrowprops=dict(arrowstyle="<->"))
        ax.text(0, -r - 0.15, f"Diameter = {height:.2f} m", ha="center", fontsize=10, fontweight="bold")
    elif shape in ("box", "arch", "horiz_ellipse", "vert_ellipse"):
        w = width if width else height
        if shape in ("box", "arch"):
            ax.add_patch(patches.Rectangle((-w / 2, -height / 2), w, height,
                                            facecolor="#dff0fa", edgecolor="black", lw=1.5))
        else:
            ax.add_patch(patches.Ellipse((0, 0), w, height, facecolor="#dff0fa", edgecolor="black", lw=1.5))
        ax.text(0, -height / 2 - 0.15, f"{w:.2f} m wide x {height:.2f} m high", ha="center",
                fontsize=10, fontweight="bold")
    else:  # egg, horseshoe -- illustrative approximation via egg_invert profile mirrored
        w = (2.0 / 3.0) * height
        lower = dxs._egg_invert_profile(height, width=w, invert_level=-height / 2, widest_frac=0.35)
        xs = [p[0] for p in lower]
        ys = [p[1] for p in lower]
        top_y = max(ys)
        # close the crown with a simple arc back to apex
        crown_r = w / 2
        crown_cx, crown_cy = 0, top_y - crown_r
        import numpy as np
        theta = [math.pi * t / 20 for t in range(21)]
        crown = [(crown_cx - crown_r * math.cos(t) * 0, 0) for t in theta]  # placeholder unused
        apex_y = height / 2
        ax.plot(xs, ys, color="black", lw=1.5)
        ax.plot([xs[-1], 0, xs[0]], [ys[-1], apex_y, ys[0]], color="black", lw=1.5)
        full_x = xs + [0]
        full_y = ys + [apex_y]
        ax.fill(full_x, full_y, color="#dff0fa", alpha=0.7)
        ax.text(0, -height / 2 - 0.15, f"Height = {height:.2f} m (illustrative only)",
                ha="center", fontsize=10, fontweight="bold")

    ax.set_aspect("equal")
    ax.axis("off")
    ax.set_title(title, fontsize=12, fontweight="bold")
    fig.tight_layout()
    return fig


# ============================================================================
# App
# ============================================================================
class DrainageApp(ctk.CTkFrame):
    def __init__(self, parent, state=None, app=None):
        super().__init__(parent, fg_color="transparent")
        self.state_obj = state
        self.app = app

        self.presets = self._load_presets_from_disk()
        self._debounce_id = None

        self.tabview = ctk.CTkTabview(self)
        self.tabview.pack(fill="both", expand=True, padx=10, pady=10)
        self.tab_open = self.tabview.add("Open channel")
        self.tab_closed = self.tabview.add("Closed conduit")

        self._build_open_tab()
        self._build_closed_tab()

        self.current_fig = None
        self.current_points = []
        self.generate_open()
        self.generate_closed()

    # ---- preset persistence ---------------------------------------------
    def _load_presets_from_disk(self):
        presets = dict(DEFAULT_PRESETS)
        if os.path.exists(PRESETS_FILE):
            try:
                with open(PRESETS_FILE, "r") as f:
                    saved = json.load(f)
                presets.update(saved)
            except (json.JSONDecodeError, OSError):
                pass
        return presets

    def _save_presets_to_disk(self):
        # only persist presets beyond the two built-in starters, so the
        # starters always stay as a clean reference even if edited in-session
        to_save = {k: v for k, v in self.presets.items()}
        try:
            with open(PRESETS_FILE, "w") as f:
                json.dump(to_save, f, indent=2)
        except OSError as e:
            messagebox.showerror("Couldn't save presets", str(e))

    def on_closing(self):
        """Fully terminate on close.

        CustomTkinter runs a background DPI-scaling watcher (a Tk 'after'
        loop) that keeps the Tcl interpreter alive even after the window is
        destroyed, so a plain self.destroy() alone leaves the Python
        process running invisibly in the background. Closing all
        matplotlib figures and force-exiting the process guarantees it
        actually quits.
        """
        try:
            plt.close("all")
        except Exception:
            pass
        try:
            self.quit()
            self.destroy()
        except Exception:
            pass
        import os
        os._exit(0)

    # ------------------------------------------------------------------
    # OPEN CHANNEL TAB
    # ------------------------------------------------------------------
    def _build_open_tab(self):
        tab = self.tab_open
        tab.grid_columnconfigure(0, weight=0)
        tab.grid_columnconfigure(1, weight=1)
        tab.grid_rowconfigure(0, weight=1)

        sidebar = ctk.CTkScrollableFrame(tab, width=320, label_text="Channel spec")
        sidebar.grid(row=0, column=0, sticky="nsw", padx=(0, 6), pady=6)
        self.open_sidebar = sidebar

        preset_frame = ctk.CTkFrame(sidebar, fg_color="transparent")
        preset_frame.pack(fill="x", pady=(2, 14))
        ctk.CTkLabel(preset_frame, text="Presets", font=ctk.CTkFont(size=13, weight="bold")).pack(anchor="w", pady=(0, 4))
        self.preset_var = tk.StringVar(value="")
        self.preset_menu = ctk.CTkOptionMenu(preset_frame, values=list(self.presets.keys()),
                                              variable=self.preset_var, command=self._on_preset_selected)
        self.preset_menu.pack(fill="x", pady=(0, 6))
        preset_btn_row = ctk.CTkFrame(preset_frame, fg_color="transparent")
        preset_btn_row.pack(fill="x")
        ctk.CTkButton(preset_btn_row, text="Save as preset...", command=self.save_preset, width=140).pack(
            side="left", padx=(0, 6))
        ctk.CTkButton(preset_btn_row, text="Delete", command=self.delete_preset, width=70).pack(side="left")

        ctk.CTkLabel(sidebar, text="Shape", font=ctk.CTkFont(size=13, weight="bold")).pack(anchor="w", pady=(4, 4))
        self.shape_var = tk.StringVar(value="u_drain")
        shape_menu = ctk.CTkOptionMenu(sidebar, values=list(OPEN_SHAPE_FIELDS.keys()),
                                        variable=self.shape_var, command=self._on_shape_change)
        shape_menu.pack(fill="x", pady=(0, 12))

        self.dyn_frame = ctk.CTkFrame(sidebar, fg_color="transparent")
        self.dyn_frame.pack(fill="x")
        self.dyn_vars = {}

        common = ctk.CTkFrame(sidebar, fg_color="transparent")
        common.pack(fill="x", pady=(10, 0))
        ctk.CTkLabel(common, text="Common", font=ctk.CTkFont(size=13, weight="bold")).pack(anchor="w", pady=(6, 4))
        self.common_vars = {}

        for key, label, default in [("ground_level", "Ground level, GL (m)", DEFAULT_GROUND),
                                     ("wall_thickness", "Wall thickness (m, 0=unlined)", 0.15),
                                     ("bank_width", "Bank/ground extent (m)", 1.0)]:
            row = ctk.CTkFrame(common, fg_color="transparent")
            row.pack(fill="x", pady=2)
            ctk.CTkLabel(row, text=label, width=170, anchor="w", font=ctk.CTkFont(size=11)).pack(side="left")
            var = tk.StringVar(value=str(default))
            e = ctk.CTkEntry(row, textvariable=var, width=90)
            e.pack(side="right")
            if key == "ground_level":
                e.bind("<Return>", lambda ev: self._debounced(self._on_dimension_change))
                e.bind("<FocusOut>", lambda ev: self._debounced(self._on_dimension_change))
            else:
                e.bind("<Return>", lambda ev: self._debounced(self.generate_open))
                e.bind("<FocusOut>", lambda ev: self._debounced(self.generate_open))
            self.common_vars[key] = var

        invert_row = ctk.CTkFrame(common, fg_color="transparent")
        invert_row.pack(fill="x", pady=(6, 2))
        ctk.CTkLabel(invert_row, text="Invert level, IL (m)", width=170, anchor="w",
                     font=ctk.CTkFont(size=11)).pack(side="left")
        invert_var = tk.StringVar(value=f"{DEFAULT_GROUND - 0.6:.2f}")
        invert_entry = ctk.CTkEntry(invert_row, textvariable=invert_var, width=90)
        invert_entry.pack(side="right")
        invert_entry.bind("<Return>", lambda ev: self._debounced(self._on_invert_level_change))
        invert_entry.bind("<FocusOut>", lambda ev: self._debounced(self._on_invert_level_change))
        self.common_vars["invert_level"] = invert_var

        self.auto_calc_var = tk.BooleanVar(value=True)
        ctk.CTkCheckBox(common, text="Auto-calculate (keep GL / depth / IL linked)",
                         variable=self.auto_calc_var, command=self._on_auto_calc_toggle).pack(anchor="w", pady=(4, 2))
        ctk.CTkLabel(common, text="When ticked: editing GL or the shape's depth updates IL, and "
                                   "editing IL updates depth instead (GL stays fixed). Untick to "
                                   "set all three independently.",
                     text_color="gray60", font=ctk.CTkFont(size=10), wraplength=280, justify="left").pack(
            anchor="w", pady=(0, 4))

        self.udrain_frame = ctk.CTkFrame(sidebar, fg_color="transparent")
        self._build_udrain_extra(self.udrain_frame)

        ctk.CTkButton(sidebar, text="Generate drawing", command=self.generate_open).pack(fill="x", pady=(16, 6))

        main = ctk.CTkFrame(tab)
        main.grid(row=0, column=1, sticky="nsew", padx=(6, 0), pady=6)
        main.grid_rowconfigure(0, weight=3)
        main.grid_rowconfigure(2, weight=2)
        main.grid_columnconfigure(0, weight=1)

        self.open_canvas_frame = ctk.CTkFrame(main)
        self.open_canvas_frame.grid(row=0, column=0, sticky="nsew", pady=(0, 8))
        self.open_canvas = None  # created lazily on first draw, then reused
        self.open_ax = None      # reused across redraws to avoid rebuilding the whole Figure each time

        btn_row = ctk.CTkFrame(main, fg_color="transparent")
        btn_row.grid(row=1, column=0, sticky="ew", pady=(0, 8))
        ctk.CTkButton(btn_row, text="Save PNG", command=self.save_open_png, width=130).pack(side="left", padx=(0, 8))
        ctk.CTkButton(btn_row, text="Save model points (CSV)", command=self.save_open_csv, width=200).pack(
            side="left", padx=(0, 8))
        ctk.CTkButton(btn_row, text="Copy table", command=self.copy_open_table, width=120).pack(side="left")

        table_frame = ctk.CTkFrame(main)
        table_frame.grid(row=2, column=0, sticky="nsew")
        table_frame.grid_rowconfigure(0, weight=1)
        table_frame.grid_columnconfigure(0, weight=1)
        self.open_table = ttk.Treeview(table_frame, columns=("station", "elevation", "label"),
                                        show="headings", height=8)
        self.open_table.heading("station", text="Station (m)")
        self.open_table.heading("elevation", text="Elevation (m)")
        self.open_table.heading("label", text="Description")
        self.open_table.column("station", width=100, anchor="w")
        self.open_table.column("elevation", width=110, anchor="w")
        self.open_table.column("label", width=260, anchor="w")
        table_scroll = ttk.Scrollbar(table_frame, orient="vertical", command=self.open_table.yview)
        self.open_table.configure(yscrollcommand=table_scroll.set)
        self.open_table.grid(row=0, column=0, sticky="nsew")
        table_scroll.grid(row=0, column=1, sticky="ns")

        self._build_shape_fields("u_drain")

    def _build_udrain_extra(self, frame):
        for w in frame.winfo_children():
            w.destroy()
        ctk.CTkLabel(frame, text="U-drain detail", font=ctk.CTkFont(size=13, weight="bold")).pack(anchor="w", pady=(10, 4))

        round_row = ctk.CTkFrame(frame, fg_color="transparent")
        round_row.pack(fill="x")
        ctk.CTkLabel(round_row, text="Main corner rounding").pack(anchor="w")
        self.round_label = ctk.CTkLabel(round_row, text="50%")
        self.round_label.pack(anchor="e")
        self.round_slider = ctk.CTkSlider(frame, from_=0, to=100, number_of_steps=20, command=self._on_round_change)
        self.round_slider.set(50)
        self.round_slider.pack(fill="x", pady=(0, 6))

        for key, label, default in [("notch_w", "Notch width (m)", 0.20), ("notch_d", "Notch depth (m)", 0.15),
                                     ("lean_mm", "Lean concrete (mm)", 50)]:
            row = ctk.CTkFrame(frame, fg_color="transparent")
            row.pack(fill="x", pady=2)
            ctk.CTkLabel(row, text=label, width=170, anchor="w", font=ctk.CTkFont(size=11)).pack(side="left")
            var = tk.StringVar(value=str(default))
            e = ctk.CTkEntry(row, textvariable=var, width=90)
            e.pack(side="right")
            e.bind("<Return>", lambda ev: self._debounced(self.generate_open))
            e.bind("<FocusOut>", lambda ev: self._debounced(self.generate_open))
            self.dyn_vars[key] = var

        self.grating_var = tk.BooleanVar(value=True)
        ctk.CTkCheckBox(frame, text="M.S. grating cover", variable=self.grating_var,
                         command=self.generate_open).pack(anchor="w", pady=4)

        for key, label, default in [("rebar_main", "Main rebar", "T12"), ("rebar_sp", "Spacing (mm)", 150),
                                     ("rebar_corner", "Corner rebar", "4T12")]:
            row = ctk.CTkFrame(frame, fg_color="transparent")
            row.pack(fill="x", pady=2)
            ctk.CTkLabel(row, text=label, width=170, anchor="w", font=ctk.CTkFont(size=11)).pack(side="left")
            var = tk.StringVar(value=str(default))
            e = ctk.CTkEntry(row, textvariable=var, width=90)
            e.pack(side="right")
            e.bind("<Return>", lambda ev: self._debounced(self.generate_open))
            e.bind("<FocusOut>", lambda ev: self._debounced(self.generate_open))
            self.dyn_vars[key] = var

    def _on_round_change(self, value):
        self.round_label.configure(text=f"{int(value)}%")
        self._debounced(self.generate_open)

    def _debounced(self, func, delay=150):
        """Schedule func to run after `delay` ms, canceling any previously
        scheduled call. Prevents rapid successive edits (tabbing through
        several fields, dragging a slider) from each triggering a full
        regenerate -- only the last one after things settle actually runs."""
        if self._debounce_id is not None:
            self.after_cancel(self._debounce_id)
        self._debounce_id = self.after(delay, func)

    def _on_dimension_change(self):
        """Bound to ground level and the shape's dimension field (depth /
        diameter / height): when auto-calc is on, recomputes invert level
        from them (GL - shape depth)."""
        if self.auto_calc_var.get():
            try:
                shape, vals, common = self._read_open_params()
            except (ValueError, KeyError):
                self.generate_open()  # let generate_open show the error dialog
                return
            invert_level = common["ground_level"] - shape_vertical_extent(shape, vals)
            self.common_vars["invert_level"].set(f"{invert_level:.2f}")
        self.generate_open()

    def _on_invert_level_change(self):
        """Bound to the Invert level field itself: when auto-calc is on,
        recomputes the shape's dimension field from it instead (GL held
        fixed, so depth = GL - IL)."""
        if self.auto_calc_var.get():
            try:
                shape, vals, common = self._read_open_params()
            except (ValueError, KeyError):
                self.generate_open()
                return
            extent = common["ground_level"] - common["invert_level"]
            if extent <= 0:
                messagebox.showwarning("Check levels", "Invert level is at or above ground level -- "
                                                        "the shape's depth would be zero or negative. "
                                                        "Adjust ground level or invert level.")
            else:
                field_key, inv_fn = shape_extent_field(shape)
                if field_key in self.dyn_vars:
                    self.dyn_vars[field_key].set(f"{inv_fn(extent):.3f}")
        self.generate_open()

    def _on_auto_calc_toggle(self):
        """When re-enabling auto-calc, immediately resync IL from the
        current GL and depth so the three values agree again."""
        if self.auto_calc_var.get():
            self._on_dimension_change()
        else:
            self.generate_open()

    def _build_shape_fields(self, shape):
        for w in self.dyn_frame.winfo_children():
            w.destroy()
        self.dyn_vars = {k: v for k, v in self.dyn_vars.items() if k in ("notch_w", "notch_d", "lean_mm",
                                                                          "rebar_main", "rebar_sp", "rebar_corner")}
        for key, label, default in OPEN_SHAPE_FIELDS[shape]:
            row = ctk.CTkFrame(self.dyn_frame, fg_color="transparent")
            row.pack(fill="x", pady=2)
            ctk.CTkLabel(row, text=label, width=170, anchor="w", font=ctk.CTkFont(size=11)).pack(side="left")
            var = tk.StringVar(value=str(default))
            e = ctk.CTkEntry(row, textvariable=var, width=90)
            e.pack(side="right")
            # only the shape's primary depth-equivalent field drives the IL link;
            # side_slope/fillet_radius/etc. don't affect vertical extent
            field_key, _ = shape_extent_field(shape)
            if key == field_key:
                e.bind("<Return>", lambda ev: self._debounced(self._on_dimension_change))
                e.bind("<FocusOut>", lambda ev: self._debounced(self._on_dimension_change))
            else:
                e.bind("<Return>", lambda ev: self._debounced(self.generate_open))
                e.bind("<FocusOut>", lambda ev: self._debounced(self.generate_open))
            self.dyn_vars[key] = var

        if shape == "u_drain":
            self.udrain_frame.pack(fill="x")
        else:
            self.udrain_frame.pack_forget()

    def _on_shape_change(self, shape):
        self._build_shape_fields(shape)
        if self.auto_calc_var.get():
            self._on_dimension_change()
        else:
            self.generate_open()

    def _read_open_params(self):
        shape = self.shape_var.get()
        vals = {}
        for key, _, _ in OPEN_SHAPE_FIELDS[shape]:
            vals[key] = float(self.dyn_vars[key].get())
        common = {k: float(v.get()) for k, v in self.common_vars.items()}
        return shape, vals, common

    def generate_open(self):
        try:
            shape, vals, common = self._read_open_params()
        except (ValueError, KeyError):
            messagebox.showerror("Invalid input", "Please check that all numeric fields contain valid numbers.")
            return

        ground_level = common["ground_level"]
        wall_thickness = common["wall_thickness"]
        bank_width = common["bank_width"]
        invert_level = common["invert_level"]

        if shape == "u_drain":
            round_pct = self.round_slider.get()
            fillet_radius = (round_pct / 100.0) * (vals["width"] / 2.0)
            notch_w = float(self.dyn_vars["notch_w"].get())
            notch_d = float(self.dyn_vars["notch_d"].get())
            lean_m = float(self.dyn_vars["lean_mm"].get()) / 1000.0
            fig = build_u_drain_figure(
                width=vals["width"], depth=vals["depth"], invert_level=invert_level, ground_level=ground_level,
                wall_thickness=wall_thickness, base_thickness=0.15, fillet_radius=fillet_radius,
                notch_width=notch_w, notch_depth=notch_d, notch_radius=None,
                show_grating=self.grating_var.get(), grating_thickness=0.05, lean_concrete_thickness=lean_m,
                rebar_main=self.dyn_vars["rebar_main"].get(), rebar_spacing_mm=int(float(self.dyn_vars["rebar_sp"].get())),
                rebar_corner=self.dyn_vars["rebar_corner"].get(), title="U-drain cross section",
                ax=self.open_ax)
            points = dxs.get_open_channel_points("u_drain", ground_level=ground_level, wall_thickness=wall_thickness,
                                                  bank_width=bank_width, width=vals["width"], depth=vals["depth"],
                                                  invert_level=invert_level, fillet_radius=fillet_radius,
                                                  notch_width=notch_w, notch_depth=notch_d)
        else:
            params = dict(vals)
            params["invert_level"] = invert_level
            if shape == "trapezoidal":
                if params["top_width"] < params["bottom_width"]:
                    messagebox.showwarning(
                        "Check dimensions",
                        "Top width is narrower than bottom width, which means the walls "
                        "lean inward (overhanging) -- unusual for an open channel. "
                        "Using it anyway, but you may want to check these numbers.")
                params["side_slope"] = (params["top_width"] - params["bottom_width"]) / (2.0 * params["depth"])
            profile = dxs._OPEN_CHANNEL_BUILDERS[shape](params)
            profile = dxs.ensure_center_point(profile)
            fig = build_generic_figure(shape, profile, ground_level, wall_thickness,
                                        title=shape.replace("_", " ").title() + " cross section",
                                        ax=self.open_ax)
            points = dxs.get_open_channel_points(shape, ground_level=ground_level, wall_thickness=wall_thickness,
                                                  bank_width=bank_width, **params)

        self.current_fig = fig
        if self.open_canvas is None:
            self.open_ax = fig.axes[0]
            self.open_canvas = FigureCanvasTkAgg(fig, master=self.open_canvas_frame)
            self.open_canvas.get_tk_widget().pack(fill="both", expand=True)
        self.open_canvas.draw_idle()

        self.current_points = points
        self._populate_open_table(points)

    def _populate_open_table(self, points):
        self.open_table.delete(*self.open_table.get_children())
        for p in points:
            self.open_table.insert("", "end", values=(f'{p["station"]:.3f}', f'{p["elevation"]:.3f}', p["label"]))

    # ---- presets ----------------------------------------------------------
    def _refresh_preset_menu(self):
        names = list(self.presets.keys())
        self.preset_menu.configure(values=names)

    def _on_preset_selected(self, name):
        preset = self.presets.get(name)
        if not preset:
            return
        shape = preset["shape"]
        self.shape_var.set(shape)
        self._build_shape_fields(shape)

        for key, val in preset.get("vals", {}).items():
            if key in self.dyn_vars:
                self.dyn_vars[key].set(val)
        for key, val in preset.get("common", {}).items():
            if key in self.common_vars:
                self.common_vars[key].set(val)
        self.auto_calc_var.set(bool(preset.get("auto_calc", True)))

        if shape == "u_drain":
            extra = preset.get("extra", {})
            round_pct = float(extra.get("round_pct", 50))
            self.round_slider.set(round_pct)
            self.round_label.configure(text=f"{int(round_pct)}%")
            for key in ("notch_w", "notch_d", "lean_mm", "rebar_main", "rebar_sp", "rebar_corner"):
                if key in extra and key in self.dyn_vars:
                    self.dyn_vars[key].set(extra[key])
            self.grating_var.set(bool(extra.get("grating", True)))

        self.generate_open()

    def save_preset(self):
        dialog = ctk.CTkInputDialog(text="Name this preset (e.g. '1.2 x 1.2'):", title="Save preset")
        name = dialog.get_input()
        if not name:
            return
        shape = self.shape_var.get()
        vals = {key: self.dyn_vars[key].get() for key, _, _ in OPEN_SHAPE_FIELDS[shape]}
        common = {k: v.get() for k, v in self.common_vars.items()}
        extra = {}
        if shape == "u_drain":
            extra = {
                "round_pct": self.round_slider.get(),
                "notch_w": self.dyn_vars["notch_w"].get(),
                "notch_d": self.dyn_vars["notch_d"].get(),
                "lean_mm": self.dyn_vars["lean_mm"].get(),
                "grating": self.grating_var.get(),
                "rebar_main": self.dyn_vars["rebar_main"].get(),
                "rebar_sp": self.dyn_vars["rebar_sp"].get(),
                "rebar_corner": self.dyn_vars["rebar_corner"].get(),
            }
        self.presets[name] = {"shape": shape, "vals": vals, "common": common, "extra": extra,
                               "auto_calc": self.auto_calc_var.get()}
        self._save_presets_to_disk()
        self._refresh_preset_menu()
        self.preset_var.set(name)
        messagebox.showinfo("Saved", f"Preset '{name}' saved. It'll be here next time you open the app too.")

    def delete_preset(self):
        name = self.preset_var.get()
        if not name or name not in self.presets:
            messagebox.showwarning("Nothing selected", "Pick a preset from the dropdown first.")
            return
        if not messagebox.askyesno("Delete preset", f"Delete preset '{name}'?"):
            return
        del self.presets[name]
        self._save_presets_to_disk()
        self._refresh_preset_menu()
        self.preset_var.set("")

    def copy_open_table(self):
        if not self.current_points:
            messagebox.showwarning("Nothing to copy", "Generate a drawing first.")
            return
        lines = []
        for p in self.current_points:
            lines.append(f'{p["station"]:.4f}\t{p["elevation"]:.4f}')
        text = "\n".join(lines)
        self.clipboard_clear()
        self.clipboard_append(text)
        self.update()  # ensures the clipboard content persists after the app loses focus
        messagebox.showinfo("Copied", f"{len(self.current_points)} rows of numbers copied (no header).\n"
                                       "Paste directly into Excel (or any spreadsheet) with Ctrl+V.")

    def save_open_png(self):
        if self.current_fig is None:
            return
        path = filedialog.asksaveasfilename(defaultextension=".png", filetypes=[("PNG image", "*.png")],
                                             initialfile="cross_section.png")
        if not path:
            return
        self.current_fig.savefig(path, dpi=200, bbox_inches="tight")
        messagebox.showinfo("Saved", f"Drawing saved to:\n{path}")

    def save_open_csv(self):
        if not self.current_points:
            return
        path = filedialog.asksaveasfilename(defaultextension=".csv", filetypes=[("CSV file", "*.csv")],
                                             initialfile="cross_section_points.csv")
        if not path:
            return
        with open(path, "w", newline="") as f:
            writer = csv.writer(f)
            writer.writerow(["station_m", "elevation_m", "description"])
            for p in self.current_points:
                writer.writerow([p["station"], p["elevation"], p["label"]])
        messagebox.showinfo("Saved", f"Points saved to:\n{path}")

    # ------------------------------------------------------------------
    # CLOSED CONDUIT TAB
    # ------------------------------------------------------------------
    def _build_closed_tab(self):
        tab = self.tab_closed
        tab.grid_columnconfigure(0, weight=0)
        tab.grid_columnconfigure(1, weight=1)
        tab.grid_rowconfigure(0, weight=1)

        sidebar = ctk.CTkFrame(tab, width=320)
        sidebar.grid(row=0, column=0, sticky="nsw", padx=(0, 6), pady=6)

        ctk.CTkLabel(sidebar, text="Shape", font=ctk.CTkFont(size=13, weight="bold")).pack(anchor="w", padx=12, pady=(12, 4))
        self.closed_shape_var = tk.StringVar(value="circular")
        ctk.CTkOptionMenu(sidebar, values=list(CLOSED_SHAPE_FIELDS.keys()), variable=self.closed_shape_var,
                           command=self._on_closed_shape_change).pack(fill="x", padx=12, pady=(0, 12))

        self.closed_dyn_frame = ctk.CTkFrame(sidebar, fg_color="transparent")
        self.closed_dyn_frame.pack(fill="x", padx=12)
        self.closed_vars = {}

        ctk.CTkButton(sidebar, text="Generate", command=self.generate_closed).pack(fill="x", padx=12, pady=(16, 12))

        main = ctk.CTkFrame(tab)
        main.grid(row=0, column=1, sticky="nsew", padx=(6, 0), pady=6)
        main.grid_columnconfigure(0, weight=1)
        main.grid_columnconfigure(1, weight=1)
        main.grid_rowconfigure(0, weight=1)

        self.closed_canvas_frame = ctk.CTkFrame(main)
        self.closed_canvas_frame.grid(row=0, column=0, sticky="nsew", padx=(0, 6))

        info_frame = ctk.CTkFrame(main)
        info_frame.grid(row=0, column=1, sticky="nsew")
        ctk.CTkLabel(info_frame, text="Model definition", font=ctk.CTkFont(size=14, weight="bold")).pack(
            anchor="w", padx=14, pady=(14, 8))
        self.closed_info_text = ctk.CTkTextbox(info_frame, wrap="word")
        self.closed_info_text.pack(fill="both", expand=True, padx=14, pady=(0, 14))

        self._build_closed_fields("circular")

    def _build_closed_fields(self, shape):
        for w in self.closed_dyn_frame.winfo_children():
            w.destroy()
        self.closed_vars = {}
        for key, label, default in CLOSED_SHAPE_FIELDS[shape]:
            row = ctk.CTkFrame(self.closed_dyn_frame, fg_color="transparent")
            row.pack(fill="x", pady=3)
            ctk.CTkLabel(row, text=label, width=170, anchor="w", font=ctk.CTkFont(size=11)).pack(side="left")
            var = tk.StringVar(value=str(default))
            e = ctk.CTkEntry(row, textvariable=var, width=90)
            e.pack(side="right")
            e.bind("<Return>", lambda ev: self.generate_closed())
            e.bind("<FocusOut>", lambda ev: self.generate_closed())
            self.closed_vars[key] = var

    def _on_closed_shape_change(self, shape):
        self._build_closed_fields(shape)
        self.generate_closed()

    def generate_closed(self):
        shape = self.closed_shape_var.get()
        try:
            vals = {k: float(v.get()) for k, v in self.closed_vars.items()}
        except ValueError:
            messagebox.showerror("Invalid input", "Please check that all numeric fields contain valid numbers.")
            return

        try:
            definition = dxs.get_conduit_definition(shape, **vals)
        except ValueError as e:
            messagebox.showerror("Error", str(e))
            return

        for w in self.closed_canvas_frame.winfo_children():
            w.destroy()
        height = vals.get("height", vals.get("diameter"))
        width = vals.get("width")
        fig = build_closed_conduit_figure(shape, height, width, shape.replace("_", " ").title())
        canvas = FigureCanvasTkAgg(fig, master=self.closed_canvas_frame)
        canvas.draw()
        canvas.get_tk_widget().pack(fill="both", expand=True)

        text = (
            f"Model shape keyword:  {definition['model_shape']}\n\n"
            f"geom1 = {definition['geom1']}\n"
            f"geom2 = {definition['geom2']}\n"
            f"geom3 = {definition['geom3']}\n"
            f"geom4 = {definition['geom4']}\n\n"
            f"Note:\n{definition['note']}\n\n"
            "This shape is defined by its keyword + dimensions in the model's\n"
            "conduit/culvert editor (SWMM, HEC-RAS, InfoWorks, MIKE URBAN all\n"
            "use this same shape-plus-dimensions approach for closed pipes) --\n"
            "not by a station-elevation point list, which only applies to open\n"
            "channels (see the Open channel tab)."
        )
        self.closed_info_text.delete("1.0", "end")
        self.closed_info_text.insert("1.0", text)


if __name__ == "__main__":
    app = DrainageApp()
    app.mainloop()
