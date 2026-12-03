"""
lp_render.py
Draws the Longitudinal Profile figure from a profile table and an LPSpec (lp_spec.py) and
returns a Registry: which artist belongs to which spec item, and how each one may be moved
(used by lp_interact.py). Also holds the page layout (fixed margins) and file export, shared by
the screen, single exports and Batch so that all three always match.

With an empty LPSpec() the figure keeps the pre-upgrade reporting-template look: the same
series colours, line types and widths, legend, icons and labels.
"""
from __future__ import annotations

import math
import re

import numpy as np
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure
from matplotlib.offsetbox import AnnotationBbox, HPacker, OffsetImage, TextArea, VPacker
from matplotlib.text import OffsetFrom, Text
from matplotlib.ticker import AutoMinorLocator, FuncFormatter, MultipleLocator
from matplotlib.transforms import ScaledTranslation

from lp_core import PLOT_ORDER, canon, style_for
from lp_spec import LINESTYLES, MARKERS, LabelOverride, LPSpec, SeriesStyle, chainage_key
from utils.lp_symbols import POI_COLOUR, get_icon, icon_kind

CM_PER_INCH = 2.54
ICON_ZOOM = 0.075                 # the icon PNGs are 512 px tall -> 38.4 pt at icon_scale 1
LANES = {"kampung": 0.47, "town": 0.60, "road": 0.73}   # icon lanes (axes fraction) at lines_top 0.40
BASE_LINES_TOP = 0.40
LEADER_MIN_PT = 3.0               # a leader line appears once an icon is moved further than this
LEGEND_GAP_PT = 36.0              # "bottom" legend: distance below the axes
LEGEND_GAP_BOUNDARY_PT = 46.0     # ... when reach names are printed under the axis
BOUNDARY_LABEL_PT = 17.0          # reach names: distance below the axes
MAX_TICKS = 200                   # a tick step giving more ticks than this is ignored
ENVELOPE_STYLE = dict(color="#000000", ls="-.", lw=2.0, marker=None, z=8)
DECK_KEY = "Bridge deck"          # series key of the bridge soffit-deck blocks (F11)
DECK_STYLE = dict(color="#7F7F7F", ls="-", lw=6.0, marker=None, z=7)
PLAIN_POI_COLOURS = {"town": "#7030A0", "poi": "#9E480E", "kampung": POI_COLOUR["kampung"],
                     "road": POI_COLOUR["road"]}
SYMBOL_KEY_TEXT = {"bridge": "Bridge", "kampung": "Kampung (settlement)", "town": "Town (built-up area)",
                   "road": "Road crossing"}
# hit-test priority: when items overlap, the highest number is picked
PRIORITY = {"legend": 100, "key": 100, "icon": 90, "name": 90, "note": 90, "label": 80,
            "chainage": 70, "title": 60, "axislabel": 60, "series": 50, "line": 40, "axes": 0}


# --------------------------------------------------------------------------- #
# registry: what the interaction layer needs to know about the drawn figure

class Mover:
    """One artist moved by an offset drag. On-plot offset (pt) = base + user offset; the user
    offset is read from / written to the spec with get() / set()."""

    def __init__(self, artist, base, get, set, leader=None, leader_on=False, dot=None):
        self.artist = artist
        self.base = (float(base[0]), float(base[1]))
        self.get = get
        self.set = set
        self.leader = leader
        self.leader_on = leader_on
        self.dot = dot
        self.current = tuple(get())
        self.place(self.current)

    def place(self, user):
        user = (float(user[0]), float(user[1]))
        self.current = user
        self.artist.xyann = (self.base[0] + user[0], self.base[1] + user[1])
        show = bool(self.leader_on) and math.hypot(*user) > LEADER_MIN_PT
        if self.leader is not None:
            self.leader.set_visible(show)
        if self.dot is not None:
            self.dot.set_visible(show)


class ChainageMove:
    """Ctrl+drag: move a bridge or POI along the river. anchors = [(artist, how)], how is
    "xy" (annotation anchor), "vline" (vertical Line2D) or "dot" (one-point Line2D)."""

    def __init__(self, obj, anchors, xmin, xmax):
        self.obj = obj
        self.anchors = [(a, how) for a, how in anchors if a is not None]
        self.xmin, self.xmax = float(xmin), float(xmax)

    def get_m(self) -> float:
        return float(self.obj.m)

    def set_m(self, m: float):
        self.obj.m = float(m)

    def place(self, m: float):
        for art, how in self.anchors:
            if how == "xy":
                art.xy = (m, art.xy[1])
            elif how == "vline":
                art.set_xdata([m, m])
            elif how == "dot":
                art.set_xdata([m])


class LegendDrag:
    """Free dragging of the legend; commit() stores the position as legend.position = "custom"."""

    def __init__(self, legend, spec: LPSpec):
        self.legend = legend
        self.spec = spec
        self.current = None

    def start(self, ax):
        renderer = ax.figure.canvas.get_renderer()
        bb = self.legend.get_window_extent(renderer)
        fx, fy = ax.transAxes.inverted().transform((bb.x0, bb.y0))
        self.legend.set_bbox_to_anchor(None)
        self.place((fx, fy))
        return self.current

    def place(self, loc):
        self.current = (float(loc[0]), float(loc[1]))
        self.legend.set_loc(self.current)

    def commit(self):
        if self.current is not None:
            self.spec.legend.position = "custom"
            self.spec.legend.loc_axes = (round(self.current[0], 4), round(self.current[1], 4))


class Target:
    """A clickable part of an item. item_id names the item (what gets selected); part says which
    piece was hit; movers / legend / chainage say how it may be dragged."""

    def __init__(self, item_id, part, artist, label="", movers=None, legend=None, chainage=None,
                 locked=False):
        self.item_id = item_id
        self.part = part
        self.artist = artist
        self.priority = PRIORITY[part]
        self.label = label
        self.movers = movers or []
        self.legend = legend
        self.chainage = chainage
        self.locked = locked


class Registry:
    def __init__(self, ax):
        self.ax = ax
        self.targets: list[Target] = []
        self.items: dict[str, str] = {}          # item_id -> element-list text, in drawing order
        self.series_lines: dict[str, object] = {}
        self.legend_ok: dict[str, bool] = {}
        self.unused: list[str] = []              # saved edits that matched nothing in this plot

    def add(self, target: Target, listed: bool = True) -> Target:
        self.targets.append(target)
        if listed:
            self.items.setdefault(target.item_id, target.label or target.item_id)
        return target

    def add_item(self, item_id: str, label: str):
        """List an item that has nothing drawn (e.g. hidden), so the element list can show it."""
        self.items.setdefault(item_id, label)

    def targets_for(self, item_id: str) -> list[Target]:
        return [t for t in self.targets if t.item_id == item_id]


def _gid(*parts) -> str:
    return "-".join(re.sub(r"[^A-Za-z0-9_.]", "_", str(p)) for p in parts)


def _getset(obj, attr):
    def get():
        return tuple(getattr(obj, attr))

    def set_(value):
        setattr(obj, attr, (round(float(value[0]), 2), round(float(value[1]), 2)))
    return get, set_


def _leader_props(color):
    return dict(arrowstyle="-", color=color, lw=0.9, linestyle=(0, (2, 1.5)), shrinkA=0, shrinkB=0)


def _weight(bold, default):
    return "bold" if (default if bold is None else bold) else "normal"


def _text_kw(style, default_size, default_bold, default_color=None):
    kw = dict(fontsize=style.size or default_size, fontweight=_weight(style.bold, default_bold))
    color = style.color or default_color
    if color:
        kw["color"] = color
    return kw


# --------------------------------------------------------------------------- #
# series

def with_computed_series(df, spec: LPSpec):
    """The profile table plus the envelope (F13) and freeboard (F12) columns, and their
    default styles {column: style dict}."""
    out = df.copy()
    defaults = {}
    for env in spec.envelopes:
        cols = [c for c in env.members if c in out.columns]
        if cols and env.label:
            out[env.label] = out[cols].max(axis=1)
            defaults[env.label] = dict(ENVELOPE_STYLE)
    for fb in spec.freeboard:
        if fb.base in out.columns:
            label = fb.label or f"{fb.base} + {fb.offset_m:g} m"
            out[label] = out[fb.base] + float(fb.offset_m)
            base = resolved_series_style(fb.base, spec, defaults)
            defaults[label] = dict(color=base["color"], ls="--", lw=1.2, marker=None, z=6)
    return out, defaults


def resolved_series_style(col: str, spec: LPSpec, computed_defaults=None) -> dict:
    """Final style of one series: the user's override where set, else the design standard."""
    if computed_defaults and col in computed_defaults:
        st = dict(computed_defaults[col])
    elif col == DECK_KEY:
        st = dict(DECK_STYLE)
    else:
        st = dict(style_for(col)[0])
    ov = spec.series.get(col) or SeriesStyle()
    return dict(
        color=ov.color or st["color"],
        ls=LINESTYLES[ov.linestyle] if ov.linestyle in LINESTYLES else st["ls"],
        lw=float(ov.linewidth) if ov.linewidth else st["lw"],
        marker=MARKERS[ov.marker] if ov.marker in MARKERS else st["marker"],
        ms=float(ov.markersize) if ov.markersize else 4.5,
        z=st["z"],
        label=ov.label or col,
        visible=bool(ov.visible),
        in_legend=bool(ov.in_legend),
    )


def _lane(kind: str, spec: LPSpec) -> float:
    """Icon lane (axes fraction), scaled into the band above lines_top."""
    top = min(max(float(spec.display.lines_top), 0.2), 0.95)
    return top + (LANES[kind] - BASE_LINES_TOP) / (1 - BASE_LINES_TOP) * (1 - top)


# --------------------------------------------------------------------------- #
# the figure

def render_profile(ax, df, spec: LPSpec, reach_boundaries=None) -> Registry:
    """Draw the profile in `df` (index = chainage in m, one column per series) on `ax`."""
    fig = ax.figure
    reg = Registry(ax)
    template = spec.display.mode == "template"
    df, computed = with_computed_series(df, spec)
    has_data = len(df) > 0
    xmin = float(df.index.min()) if has_data else 0.0
    xmax = float(df.index.max()) if has_data else 1.0
    blended = ax.get_xaxis_transform()            # x = data (chainage), y = axes fraction
    if not has_data:                              # nothing to anchor bridges, POIs or labels to
        _titles(ax, spec, reg, template)
        for b in spec.bridges:
            reg.add_item(f"bridge:{b.id}", f"Bridge: {b.name} ({b.m:g} m)")
        for p in spec.pois:
            reg.add_item(f"poi:{p.id}", f"POI: {p.name} ({p.m:g} m)")
        reg.add_item("legend", "Legend")
        reg.add_item("page", "Page and figure")
        return reg

    # ---- series lines -------------------------------------------------------
    mapped = {c: canon(c) for c in df.columns}
    ordered = sorted(df.columns, key=lambda c: PLOT_ORDER.index(mapped[c]) if mapped[c] in PLOT_ORDER else 99)
    marker_every = max(1, len(df) // 30) if has_data else 1
    for col in ordered:
        s = resolved_series_style(col, spec, computed)
        (line,) = ax.plot(df.index, df[col], color=s["color"], linestyle=s["ls"], linewidth=s["lw"],
                          marker=s["marker"], markevery=marker_every, markersize=s["ms"], zorder=s["z"],
                          label=s["label"])
        line.set_visible(s["visible"])
        line.set_gid(_gid("series", col))
        reg.series_lines[col] = line
        reg.legend_ok[col] = s["visible"] and s["in_legend"]
        reg.add(Target(f"series:{col}", "series", line, label=f"Series: {col}"))
    for key in spec.series:
        if key not in reg.series_lines and key != DECK_KEY:
            reg.unused.append(f"series '{key}' is not in this plot")

    # ---- data range (for limits and plain-mode labels) ---------------------
    data = df.to_numpy(dtype=float) if has_data else np.zeros((0, 0))
    finite = data.size > 0 and bool(np.isfinite(data).any())
    top = float(np.nanmax(data)) if finite else 0.0
    bot = float(np.nanmin(data)) if finite else 0.0

    # ---- bridges ------------------------------------------------------------
    label_size = spec.display.label_size
    deck_labelled = False
    for b in spec.bridges:
        item = f"bridge:{b.id}"
        title = f"Bridge: {b.name} ({b.m:g} m)"
        if b.hidden:
            reg.add_item(item, title + " - hidden")
            continue
        col = POI_COLOUR["bridge"] if template else "#404040"
        vline = ax.axvline(b.m, color=col, ls=(0, (5, 3)) if template else (0, (4, 3)),
                           lw=1.2 if template else 1.0, zorder=2)
        vline.set_gid(_gid("bridge", b.id, "line"))
        anchors = [(vline, "vline")]
        deck_line = None
        if b.soffit is not None or b.deck is not None:                       # F11
            s = resolved_series_style(DECK_KEY, spec)
            lo = b.soffit if b.soffit is not None else b.deck
            hi = b.deck if b.deck is not None else b.soffit
            lab = s["label"] if (not deck_labelled and s["in_legend"]) else "_nolegend_"
            if lo == hi:
                (deck_line,) = ax.plot([b.m], [lo], marker="_", markersize=14, markeredgewidth=2.5,
                                       color=s["color"], zorder=s["z"], label=lab, linestyle="none")
                anchors.append((deck_line, "dot"))
            else:
                (deck_line,) = ax.plot([b.m, b.m], [lo, hi], color=s["color"], linewidth=s["lw"],
                                       solid_capstyle="butt", zorder=s["z"], label=lab)
                anchors.append((deck_line, "vline"))
            deck_line.set_visible(s["visible"])
            if not deck_labelled:
                reg.series_lines[DECK_KEY] = deck_line
                reg.legend_ok[DECK_KEY] = s["visible"] and s["in_legend"]
                reg.add(Target(f"series:{DECK_KEY}", "series", deck_line, label=f"Series: {DECK_KEY}"))
                deck_labelled = True
        if template:
            size = label_size or 8.5
            name = ax.annotate(b.name, xy=(b.m, 0.99), xycoords=blended, xytext=tuple(b.name_off),
                               textcoords="offset points", ha="center", va="top", fontsize=size,
                               fontweight="bold", color=col, zorder=9, annotation_clip=True)
            name.set_gid(_gid("bridge", b.id, "name"))
            name_mover = Mover(name, (0, 0), *_getset(b, "name_off"))
            anchors.append((name, "xy"))
            movers = [name_mover]
            icon = None
            img = get_icon("bridge")
            if img is not None:
                below_name = blended + ScaledTranslation(0, -(size * 1.25 + 1.0) / 72, fig.dpi_scale_trans)
                icon = AnnotationBbox(OffsetImage(img, zoom=ICON_ZOOM * spec.display.icon_scale), (b.m, 0.99),
                                      xycoords=below_name, xybox=tuple(b.icon_off), boxcoords="offset points",
                                      frameon=False, box_alignment=(0.5, 1.0), pad=0, zorder=9,
                                      annotation_clip=True, arrowprops=_leader_props(col))
                ax.add_artist(icon)
                icon.set_gid(_gid("bridge", b.id, "icon"))
                movers.insert(0, Mover(icon, (0, 0), *_getset(b, "icon_off"), leader=icon.arrow_patch,
                                       leader_on=b.leader))
                anchors.append((icon, "xy"))
            move = ChainageMove(b, anchors, xmin, xmax)
            if icon is not None:
                reg.add(Target(item, "icon", icon, title, movers=movers, chainage=move, locked=b.locked))
            reg.add(Target(item, "name", name, title, movers=[name_mover], chainage=move, locked=b.locked))
        else:
            name = ax.annotate(f"{b.name}\n({b.m:.0f} m)", xy=(b.m, 1.0), xycoords=blended,
                               xytext=(0, 6), textcoords="offset points", ha="center", va="bottom",
                               fontsize=label_size or 8, fontweight="bold", annotation_clip=False)
            name.set_visible(xmin <= b.m <= xmax)
            name.set_gid(_gid("bridge", b.id, "name"))
            name_mover = Mover(name, (0, 6), *_getset(b, "name_off"))
            anchors.append((name, "xy"))
            move = ChainageMove(b, anchors, xmin, xmax)
            reg.add(Target(item, "name", name, title, movers=[name_mover], chainage=move, locked=b.locked))
        reg.add(Target(item, "line", vline, title, chainage=move, locked=b.locked))

    # ---- POIs, plain mode (text + arrow) -----------------------------------
    if not template:
        ref_col = next((c for c in df.columns if canon(c) == "100 ari"), None)
        for p in spec.pois:
            item = f"poi:{p.id}"
            title = f"POI: {p.name} ({p.m:g} m)"
            if p.hidden:
                reg.add_item(item, title + " - hidden")
                continue
            y_ref = float(np.interp(p.m, df.index, df[ref_col])) if ref_col is not None and has_data else top
            y_lab = max(y_ref, top * 0.98) + 5
            colour = PLAIN_POI_COLOURS.get(p.kind, "#7030A0")
            text = p.name + ("\n" + p.note if p.note else "")
            ann = ax.annotate(text, xy=(p.m, y_ref + 0.5), xycoords="data", xytext=tuple(p.name_off),
                              textcoords=OffsetFrom(ax.transData, (p.m, y_lab), unit="points"),
                              ha="center", va="bottom", fontsize=label_size or 7.5, color=colour,
                              fontweight="bold", arrowprops=dict(arrowstyle="-|>", color="black", lw=0.9),
                              zorder=8)
            ann.set_gid(_gid("poi", p.id, "label"))
            mover = Mover(ann, (0, 0), *_getset(p, "name_off"))
            move = ChainageMove(p, [(ann, "xy")], xmin, xmax)
            reg.add(Target(item, "label", ann, title, movers=[mover], chainage=move, locked=p.locked))

    # ---- reach boundaries (path mode) -------------------------------------
    if reach_boundaries:
        all_m = [b["start_m"] for b in reach_boundaries] + [reach_boundaries[-1]["end_m"]]
        for m in all_m:
            ax.axvline(m, color="#9AA0A6", lw=0.8, ls="-", zorder=1)
        below = blended + ScaledTranslation(0, -BOUNDARY_LABEL_PT / 72, fig.dpi_scale_trans)
        for b in reach_boundaries:
            mid = (b["start_m"] + b["end_m"]) / 2.0
            ax.text(mid, 0.0, b["reach"], transform=below, ha="center", va="top", fontsize=7.5,
                    color="#404040", fontweight="bold", clip_on=False)
        ax.xaxis.labelpad = 14

    # ---- reference lines ----------------------------------------------------
    for r in spec.ref_lines:
        item = f"ref:{r.id}"
        title = f"Reference line: {r.label or r.value}"
        if r.hidden:
            reg.add_item(item, title + " - hidden")
            continue
        colour = r.color or "#0D1B35"
        ls = LINESTYLES[r.linestyle] if r.linestyle in LINESTYLES else ":"
        lw = r.linewidth or 1.3
        if r.kind == "h":
            line = ax.axhline(r.value, color=colour, lw=lw, ls=ls, zorder=3)
            base = (-4.0, 2.0)
            lab = ax.annotate(r.label, xy=(1.0, r.value), xycoords=("axes fraction", "data"),
                              xytext=base, textcoords="offset points", ha="right", va="bottom",
                              fontsize=8, color=colour)
        else:
            line = ax.axvline(r.value, color=colour, lw=lw, ls=ls, zorder=3)
            base = (3.0, 4.0)
            lab = ax.annotate(r.label, xy=(r.value, 0.0), xycoords=("data", "axes fraction"),
                              xytext=base, textcoords="offset points", ha="left", va="bottom",
                              fontsize=8, color=colour, rotation=90)
        line.set_gid(_gid("ref", r.id, "line"))
        lab.set_gid(_gid("ref", r.id, "label"))
        mover = Mover(lab, base, *_getset(r, "label_off"))
        reg.add(Target(item, "line", line, title, locked=r.locked))
        reg.add(Target(item, "label", lab, title, movers=[mover], locked=r.locked))

    _titles(ax, spec, reg, template)

    # ---- limits -------------------------------------------------------------
    x0 = spec.xaxis.vmin if spec.xaxis.vmin is not None else xmin
    x1 = spec.xaxis.vmax if spec.xaxis.vmax is not None else xmax
    if has_data and x1 > x0:
        ax.set_xlim(x0, x1)
    span = max(top - bot, 1e-6)
    shown_icons = template and any(not o.hidden for o in list(spec.bridges) + list(spec.pois))
    ylim = None
    if shown_icons:
        lines_top = min(max(float(spec.display.lines_top), 0.2), 0.95)
        y_lo = bot - span * 0.05
        ylim = (y_lo, y_lo + (top - y_lo) / lines_top)
    elif spec.display.show_chainage_labels and has_data:
        ylim = (bot - span * 0.03, top + span * 0.30)
    if spec.yaxis.vmin is not None or spec.yaxis.vmax is not None:
        cur = ylim or ax.get_ylim()
        ylim = (spec.yaxis.vmin if spec.yaxis.vmin is not None else cur[0],
                spec.yaxis.vmax if spec.yaxis.vmax is not None else cur[1])
    if ylim and ylim[1] > ylim[0]:
        ax.set_ylim(*ylim)

    # ---- POIs, template mode (icons in lanes above the lines) --------------
    if template:
        for p in spec.pois:
            item = f"poi:{p.id}"
            title = f"POI: {p.name} ({p.m:g} m)"
            if p.hidden:
                reg.add_item(item, title + " - hidden")
                continue
            kind = icon_kind(p.kind)
            colour = POI_COLOUR[kind]
            lane = _lane(kind, spec)
            img = get_icon(kind)
            zoom = ICON_ZOOM * spec.display.icon_scale
            icon_h = float(img.shape[0]) * zoom if img is not None else 0.0
            movers, anchors, icon = [], [], None
            if img is not None:
                icon = AnnotationBbox(OffsetImage(img, zoom=zoom), (p.m, lane), xycoords=blended,
                                      xybox=tuple(p.icon_off), boxcoords="offset points", frameon=False,
                                      box_alignment=(0.5, 0.0), pad=0, zorder=9, annotation_clip=True,
                                      arrowprops=_leader_props(colour))
                ax.add_artist(icon)
                icon.set_gid(_gid("poi", p.id, "icon"))
                (dot,) = ax.plot([p.m], [lane], transform=blended, marker="o", markersize=3.2,
                                 color=colour, zorder=9, label="_nolegend_")
                movers.append(Mover(icon, (0, 0), *_getset(p, "icon_off"), leader=icon.arrow_patch,
                                    leader_on=p.leader, dot=dot))
                anchors += [(icon, "xy"), (dot, "dot")]
            above_icon = blended + ScaledTranslation(0, (icon_h + 1.0) / 72, fig.dpi_scale_trans)
            name = ax.annotate(p.name, xy=(p.m, lane), xycoords=above_icon, xytext=tuple(p.name_off),
                               textcoords="offset points", ha="center", va="bottom",
                               fontsize=label_size or 8, fontweight="bold", color=colour, zorder=9,
                               annotation_clip=True)
            name.set_gid(_gid("poi", p.id, "name"))
            name_mover = Mover(name, (0, 0), *_getset(p, "name_off"))
            movers.append(name_mover)
            anchors.append((name, "xy"))
            note, note_mover = None, None
            if p.note:
                below_lane = blended + ScaledTranslation(0, -1.0 / 72, fig.dpi_scale_trans)
                note = ax.annotate(p.note, xy=(p.m, lane), xycoords=below_lane, xytext=tuple(p.note_off),
                                   textcoords="offset points", ha="center", va="top",
                                   fontsize=spec.display.note_size or 7.5, color=colour, zorder=9,
                                   annotation_clip=True)
                note.set_gid(_gid("poi", p.id, "note"))
                note_mover = Mover(note, (0, 0), *_getset(p, "note_off"))
                movers.append(note_mover)
                anchors.append((note, "xy"))
            move = ChainageMove(p, anchors, xmin, xmax)
            if icon is not None:
                reg.add(Target(item, "icon", icon, title, movers=movers, chainage=move, locked=p.locked))
            reg.add(Target(item, "name", name, title, movers=[name_mover], chainage=move, locked=p.locked))
            if note is not None:
                reg.add(Target(item, "note", note, title, movers=[note_mover], chainage=move, locked=p.locked))

    # ---- chainage labels ----------------------------------------------------
    if spec.display.show_chainage_labels and has_data:
        y0, y1 = ax.get_ylim()
        y_off = (y1 - y0) * 0.012
        xs = df.index.to_numpy(dtype=float)
        tops = df.max(axis=1).to_numpy(dtype=float)
        min_gap = (xs.max() - xs.min()) * 0.012 if len(xs) > 1 else 0.0
        stag, tier, last_x = (0.0, 0.05, 0.10), 0, None
        for k in range(len(xs)):
            if not np.isfinite(tops[k]):
                continue
            tier = (tier + 1) % len(stag) if (last_x is not None and xs[k] - last_x < min_gap) else 0
            last_x = xs[k]
            key = chainage_key(xs[k])
            ov = spec.chainage_labels.get(key) or LabelOverride()
            if ov.hidden:
                continue
            ann = ax.annotate(f"{xs[k]:.0f}", xy=(xs[k], tops[k] + y_off * (1 + stag[tier] * 10)),
                              xycoords="data", xytext=tuple(ov.off), textcoords="offset points",
                              rotation=90, ha="center", va="bottom", fontsize=7, color="#333333",
                              clip_on=True, zorder=8, annotation_clip=True)
            ann.set_gid(_gid("chainage", key))

            def get(key=key):
                o = spec.chainage_labels.get(key)
                return tuple(o.off) if o else (0.0, 0.0)

            def set_(value, key=key):
                spec.chainage_labels.setdefault(key, LabelOverride()).off = (
                    round(float(value[0]), 2), round(float(value[1]), 2))
            reg.add(Target(f"chainage:{key}", "chainage", ann, f"Chainage label {xs[k]:.0f}",
                           movers=[Mover(ann, (0, 0), get, set_)], locked=ov.locked), listed=False)

    # ---- frame, grid, ticks -------------------------------------------------
    if template:
        for sp in ax.spines.values():
            sp.set_color("#000000")
            sp.set_linewidth(1.2)
        major_kw, minor_kw = dict(color="#C6CEDC", lw=0.7), dict(color="#D9E0EC", lw=0.4)
        defaults = {"x": (True, True), "y": (True, True)}
        ax.set_axisbelow(True)
    else:
        major_kw, minor_kw = dict(ls="--", alpha=0.35), dict(ls=":", alpha=0.25)
        defaults = {"x": (False, False), "y": (True, False)}
    for name_, axis_obj, a in (("x", ax.xaxis, spec.xaxis), ("y", ax.yaxis, spec.yaxis)):
        lo, hi = (ax.get_xlim() if name_ == "x" else ax.get_ylim())
        if a.tick_step and a.tick_step > 0 and abs(hi - lo) / a.tick_step <= MAX_TICKS:
            axis_obj.set_major_locator(MultipleLocator(a.tick_step))
        if a.decimals is not None or a.thousands:
            fmt = "{:" + ("," if a.thousands else "") + f".{a.decimals if a.decimals is not None else 0}f" + "}"
            axis_obj.set_major_formatter(FuncFormatter(lambda v, _pos, f=fmt: f.format(v)))
        if a.tick_size:
            ax.tick_params(axis=name_, labelsize=a.tick_size)
        major = defaults[name_][0] if a.grid_major is None else a.grid_major
        minor = defaults[name_][1] if a.grid_minor is None else a.grid_minor
        if major:
            axis_obj.grid(True, which="major", **major_kw)
        else:
            axis_obj.grid(False, which="major")
        if minor:
            axis_obj.set_minor_locator(AutoMinorLocator())
            axis_obj.grid(True, which="minor", **minor_kw)
        else:
            axis_obj.grid(False, which="minor")

    # ---- legend -------------------------------------------------------------
    if spec.legend.position != "hidden":
        keys = [k for k in spec.legend.order if k in reg.series_lines]
        keys += [k for k in reg.series_lines if k not in keys]
        keys = [k for k in keys if reg.legend_ok.get(k)]
        handles = [reg.series_lines[k] for k in keys]
        if handles:
            leg = ax.legend(handles=handles, labels=[h.get_label() for h in handles],
                            **_legend_kwargs(ax, spec, len(handles), bool(reach_boundaries)))
            leg.set_zorder(20)
            leg.set_gid("legend")
            reg.add(Target("legend", "legend", leg, "Legend", legend=LegendDrag(leg, spec)))
    if spec.legend.position == "hidden" or "legend" not in reg.items:
        reg.add_item("legend", "Legend - hidden")

    # ---- symbol key (optional box explaining the icons) --------------------
    if template and spec.legend.show_symbol_key:
        kinds = (["bridge"] if any(not b.hidden for b in spec.bridges) else [])
        kinds += sorted({icon_kind(p.kind) for p in spec.pois if not p.hidden}, key=list(LANES).index)
        rows = []
        for kind in kinds:
            img = get_icon(kind)
            if img is not None:
                rows.append(HPacker(children=[OffsetImage(img, zoom=ICON_ZOOM * 0.45),
                                              TextArea(SYMBOL_KEY_TEXT[kind], textprops=dict(size=7.5))],
                                    align="center", pad=0, sep=4))
        if rows:
            box = AnnotationBbox(VPacker(children=rows, align="left", pad=0, sep=2), (1.0, 1.0),
                                 xycoords="axes fraction", xybox=(0, 0), boxcoords="offset points",
                                 box_alignment=(1.0, 1.0), frameon=True, pad=0.4, zorder=21,
                                 bboxprops=dict(boxstyle="round,pad=0.3", fc="white", ec="#888888", lw=0.6))
            ax.add_artist(box)
            box.set_gid("symbol-key")
            mover = Mover(box, (-6.0, -6.0), *_getset(spec.legend, "key_off"))
            reg.add(Target("symbolkey", "key", box, "Symbol key", movers=[mover]))

    # ---- one font for every text -------------------------------------------
    family = spec.display.font_family
    if family:
        for t in fig.findobj(Text):
            t.set_fontfamily(family)
        ax.tick_params(labelfontfamily=family)

    reg.add_item("page", "Page and figure")
    return reg


def _titles(ax, spec: LPSpec, reg: Registry, template: bool):
    xt, yt = spec.xaxis.title, spec.yaxis.title
    ax.set_xlabel(xt.text or "Distance along River (m)", **_text_kw(xt, 11, True))
    ax.set_ylabel(yt.text or "Water Level (mRL)", **_text_kw(yt, 11, True))
    ax.set_title(spec.title.text or "", pad=26,
                 **_text_kw(spec.title, 14, True, "#000000" if template else "#1F3864"))
    ax.title.set_gid("title")
    reg.add(Target("title", "title", ax.title, "Title"))
    reg.add(Target("axes", "axislabel", ax.xaxis.label, "Axes"))
    reg.add(Target("axes", "axislabel", ax.yaxis.label, "Axes"))
    reg.add(Target("axes", "axes", ax.patch, "Axes"))


def _legend_kwargs(ax, spec: LPSpec, n_entries: int, has_boundaries: bool) -> dict:
    fig = ax.figure
    lg = spec.legend
    kw = dict(fontsize=lg.fontsize or 7.5, frameon=lg.frame)
    if lg.title:
        kw["title"] = lg.title
    pos = lg.position
    if pos == "custom" and lg.loc_axes:
        return dict(loc=tuple(lg.loc_axes), ncol=lg.ncol or min(6, max(1, n_entries)), **kw)
    if pos == "right":
        return dict(loc="center left", bbox_to_anchor=(1.0, 0.5),
                    bbox_transform=ax.transAxes + ScaledTranslation(6 / 72, 0, fig.dpi_scale_trans),
                    ncol=lg.ncol or 1, **kw)
    if pos == "top":
        return dict(loc="lower center", bbox_to_anchor=(0.5, 1.0), ncol=lg.ncol or min(6, max(1, n_entries)), **kw)
    if pos == "inside":
        return dict(loc="best", ncol=lg.ncol or 1, **kw)
    gap = LEGEND_GAP_BOUNDARY_PT if has_boundaries else LEGEND_GAP_PT
    return dict(loc="upper center", bbox_to_anchor=(0.5, 0.0),
                bbox_transform=ax.transAxes + ScaledTranslation(0, -gap / 72, fig.dpi_scale_trans),
                ncol=lg.ncol or min(6, max(1, n_entries)), **kw)


# --------------------------------------------------------------------------- #
# page layout and export

def layout_page(fig, spec: LPSpec, refit: bool = False):
    """Fixed margins (cm) so the plot area does not jump while the user edits. With refit, or
    no stored margins, fit them to the current content and store them in spec.page.margins_cm."""
    w_cm, h_cm = (float(v) * CM_PER_INCH for v in fig.get_size_inches())
    margins = spec.page.margins_cm
    if refit or margins is None:
        fig.tight_layout(pad=0.4)
        sp = fig.subplotpars
        margins = (sp.left * w_cm, (1 - sp.right) * w_cm, (1 - sp.top) * h_cm, sp.bottom * h_cm)
        margins = tuple(round(v, 2) for v in margins)
        spec.page.margins_cm = margins
    left, right, top, bottom = margins
    l_f, r_f = left / w_cm, 1 - right / w_cm
    b_f, t_f = bottom / h_cm, 1 - top / h_cm
    if r_f - l_f < 0.1 or t_f - b_f < 0.1:     # margins too big for this page
        if not refit:
            return layout_page(fig, spec, refit=True)
        l_f, r_f, b_f, t_f = 0.08, 0.98, 0.15, 0.88   # content cannot fit: plain fallback
        spec.page.margins_cm = (round(l_f * w_cm, 2), round((1 - r_f) * w_cm, 2),
                                round((1 - t_f) * h_cm, 2), round(b_f * h_cm, 2))
    fig.subplots_adjust(left=l_f, right=r_f, bottom=b_f, top=t_f)
    return spec.page.margins_cm


def new_page_figure(spec: LPSpec, dpi: float = 100) -> Figure:
    fig = Figure(figsize=(spec.page.width_cm / CM_PER_INCH, spec.page.height_cm / CM_PER_INCH), dpi=dpi)
    FigureCanvasAgg(fig)
    return fig


def render_page_figure(df, spec: LPSpec, reach_boundaries=None, dpi: float = 100):
    """An off-screen Figure at the page size, drawn and laid out exactly as on screen."""
    fig = new_page_figure(spec, dpi)
    ax = fig.add_subplot(111)
    reg = render_profile(ax, df, spec, reach_boundaries)
    layout_page(fig, spec, refit=spec.page.margins_cm is None)
    return fig, reg


def export_figure(df, spec: LPSpec, path, reach_boundaries=None, dpi=None, fmt=None) -> str:
    """Write the figure to `path` at the page size in spec.page (no cropping), so it drops into
    a Word page at exactly that size."""
    dpi = int(dpi or spec.export.dpi)
    fmt = (fmt or spec.export.fmt or "png").lower()
    fig, _reg = render_page_figure(df, spec, reach_boundaries, dpi=dpi)
    transparent = bool(spec.page.transparent)
    fig.savefig(path, dpi=dpi, format=fmt, transparent=transparent,
                facecolor="none" if transparent else "white")
    return str(path)
