"""
lp_interact.py
Mouse and keyboard editing of the Longitudinal Profile figure, built on matplotlib's own
events, so it works on the app's Tk canvas and on a headless Agg canvas (the tests use that).

  click            select the item under the cursor (Ctrl+click adds it to / removes it from the selection)
  drag             move an icon, label, the legend or the symbol key; an icon takes its labels along
  Ctrl+drag        move a POI or bridge along the river (chainage snaps to whole metres)
  arrow keys       nudge the selection by 1 pt (Shift+arrow: 10 pt)
  Esc              cancel the drag in progress
  double-click     on_activate(item_id): the page shows that item in the Format panel
  right-click      on_context(item_id or None, mouse_event)
  Ctrl+Z / Ctrl+Y  on_undo() / on_redo()

Moves are written straight into the spec objects the Registry (lp_render.py) points at. The
page is then told through on_commit(description) and re-renders the figure and pushes an undo
snapshot. Nothing happens while the toolbar's Pan or Zoom is on (is_navigating() is True).
"""
from __future__ import annotations

import math

import matplotlib.patheffects as pe
import numpy as np
from matplotlib.backend_tools import Cursors
from matplotlib.lines import Line2D
from matplotlib.offsetbox import AnnotationBbox
from matplotlib.patches import Rectangle

DRAG_START_PX = 3.0                 # the mouse must move this far before a press becomes a drag
NUDGE_KEYS = {"left": (-1.0, 0.0), "right": (1.0, 0.0), "up": (0.0, 1.0), "down": (0.0, -1.0)}
SELECT_COLOUR = "#1f6aa5"


def _noop(*_args, **_kwargs):
    return None


def box_of(artist, renderer):
    """Window extent used for hit-testing and outlines. For an icon or the symbol key this is
    the box itself, not the box plus its leader line (which get_window_extent would include)."""
    if isinstance(artist, AnnotationBbox):
        artist.update_positions(renderer)
        part = artist.patch if artist.patch.get_visible() else artist.offsetbox
        return part.get_window_extent(renderer)
    return artist.get_window_extent(renderer)


def line_distance(line, event) -> float:
    """Pixel distance from the mouse to a Line2D (used to pick the nearest of several close lines)."""
    xy = line.get_transform().transform(np.asarray(line.get_xydata(), dtype=float))
    xy = xy[np.isfinite(xy).all(axis=1)]
    if len(xy) == 0:
        return math.inf
    p = np.array([event.x, event.y], dtype=float)
    if len(xy) == 1:
        return float(np.hypot(*(p - xy[0])))
    a, b = xy[:-1], xy[1:]
    ab = b - a
    denom = np.maximum((ab ** 2).sum(axis=1), 1e-12)
    t = np.clip(((p - a) * ab).sum(axis=1) / denom, 0.0, 1.0)
    proj = a + ab * t[:, None]
    return float(np.min(np.hypot(*(p - proj).T)))


def hits(artist, event, renderer) -> bool:
    """Is the mouse event on this artist? Icons and the symbol key count anywhere inside their
    box (matplotlib's own test misses the gaps between a box's children)."""
    if isinstance(artist, AnnotationBbox):
        # matplotlib 3.11: _check_xy() is False when the anchor is outside the axes (not drawn)
        check_xy = getattr(artist, "_check_xy", None)
        if check_xy is not None and not check_xy(renderer):
            return False
        return bool(box_of(artist, renderer).contains(event.x, event.y))
    return bool(artist.contains(event)[0])


def modifiers(event) -> set:
    """{'ctrl', 'shift', 'alt'} held during a mouse or key event."""
    mods = {str(m) for m in (getattr(event, "modifiers", None) or ())}
    key = getattr(event, "key", None) or ""
    if "ctrl" in key or "control" in key:
        mods.add("ctrl")
    if "shift" in key:
        mods.add("shift")
    if "alt" in key:
        mods.add("alt")
    return mods


class LPController:
    def __init__(self, canvas, *, is_navigating=None, on_select=None, on_commit=None, on_activate=None,
                 on_context=None, on_chainage=None, on_undo=None, on_redo=None):
        self.canvas = canvas
        self.reg = None
        self.selection: list[str] = []
        self.is_navigating = is_navigating or (lambda: False)
        self.on_select = on_select or _noop
        self.on_commit = on_commit or _noop
        self.on_activate = on_activate or _noop
        self.on_context = on_context or _noop
        self.on_chainage = on_chainage or _noop
        self.on_undo = on_undo or _noop
        self.on_redo = on_redo or _noop
        self._press = None        # dict while the left button is down
        self._drag = None         # dict while dragging
        self._marks = []          # selection outlines (figure artists)
        self._glow = []           # [(line, previous path effects)] for selected series
        self._hand = False
        self._cids = [canvas.mpl_connect(name, fn) for name, fn in (
            ("button_press_event", self._on_press),
            ("motion_notify_event", self._on_motion),
            ("button_release_event", self._on_release),
            ("key_press_event", self._on_key))]

    @property
    def fig(self):
        return self.canvas.figure

    def disconnect(self):
        for cid in self._cids:
            self.canvas.mpl_disconnect(cid)
        self._cids = []

    # ------------------------------------------------------------------ #
    def set_registry(self, reg):
        """Call after every render (the figure was cleared, so old outlines are gone)."""
        self._press = None
        self._drag = None
        self._marks = []
        self._glow = []
        self.reg = reg
        self.selection = [i for i in self.selection if i in reg.items]
        self.show_selection()

    def select(self, item_ids, notify: bool = True):
        known = self.reg.items if self.reg is not None else {}
        self.selection = [i for i in dict.fromkeys(item_ids) if i in known]
        self.show_selection()
        self.canvas.draw_idle()
        if notify:
            self.on_select(list(self.selection))

    def target_at(self, event):
        """The target under the mouse: highest priority first; among lines the nearest one;
        otherwise the one drawn last (on top). None if nothing is hit."""
        if self.reg is None or event.x is None or event.y is None:
            return None
        renderer = self.canvas.get_renderer()
        best, best_key = None, None
        for idx, t in enumerate(self.reg.targets):
            art = t.artist
            if art is None or not art.get_visible():
                continue
            try:
                hit = hits(art, event, renderer)
                closeness = -line_distance(art, event) if isinstance(art, Line2D) else 0.0
            except Exception:
                hit = False
            if hit and (best_key is None or (t.priority, closeness, idx) > best_key):
                best, best_key = t, (t.priority, closeness, idx)
        return best

    def primary_target(self, item_id):
        """The target that moves the whole item (an icon with its labels, a label, the legend)."""
        if self.reg is None:
            return None
        for t in self.reg.targets:
            if t.item_id == item_id and (t.movers or t.legend is not None):
                return t
        return None

    # ------------------------------------------------------------------ #
    def _on_press(self, event):
        if self.reg is None or self.is_navigating() or self._drag is not None:
            return
        t = self.target_at(event)
        if event.button == 3:
            if t is not None and t.item_id not in self.selection:
                self.select([t.item_id])
            self.on_context(t.item_id if t is not None else None, event)
            return
        if event.button != 1:
            return
        if event.dblclick:
            self._press = None
            if t is not None:
                self.select([t.item_id])
                self.on_activate(t.item_id)
            return
        self._press = {"x": event.x, "y": event.y, "target": t, "mods": modifiers(event), "nodrag": False}

    def _on_motion(self, event):
        if self._drag is not None:
            self._update_drag(event)
            return
        p = self._press
        if p is not None:
            if not p["nodrag"] and math.hypot(event.x - p["x"], event.y - p["y"]) >= DRAG_START_PX:
                self._start_drag(event)
            return
        self._hover(event)

    def _on_release(self, event):
        d, p = self._drag, self._press
        self._press = None
        if d is not None:
            self._update_drag(event)          # the drop point is where the button was released
            self._drag = None
            for a in d["artists"]:
                a.set_animated(False)
            self._commit_drag(d)
            return
        if p is None or event.button != 1:
            return
        t = p["target"]
        if t is None:
            if "ctrl" not in p["mods"]:
                self.select([])
            return
        if "ctrl" in p["mods"]:
            sel = list(self.selection)
            if t.item_id in sel:
                sel.remove(t.item_id)
            else:
                sel.append(t.item_id)
            self.select(sel)
        else:
            self.select([t.item_id])

    def _on_key(self, event):
        key = (event.key or "").lower()
        if key == "escape":
            self.cancel_drag()
        elif key == "ctrl+z":
            self.on_undo()
        elif key in ("ctrl+y", "ctrl+shift+z"):
            self.on_redo()
        else:
            base = key.replace("shift+", "")
            if base in NUDGE_KEYS and self.selection and self._drag is None:
                step = 10.0 if key.startswith("shift+") else 1.0
                ux, uy = NUDGE_KEYS[base]
                if self.nudge(ux * step, uy * step):
                    self.on_commit("nudge")
                    self.canvas.draw_idle()

    # ------------------------------------------------------------------ #
    def _hover(self, event):
        if self.reg is None or self.is_navigating():
            return
        t = self.target_at(event)
        hand = t is not None and not t.locked and (bool(t.movers) or t.legend is not None)
        if hand != self._hand:
            self._hand = hand
            try:
                self.canvas.set_cursor(Cursors.HAND if hand else Cursors.POINTER)
            except Exception:
                pass

    def _start_drag(self, event):
        p = self._press
        t = p["target"]
        mode = None
        if t is not None and not t.locked:
            if "ctrl" in p["mods"] and t.chainage is not None:
                mode = "chainage"
            elif t.legend is not None:
                mode = "legend"
            elif t.movers:
                mode = "offset"
        if mode is None:
            p["nodrag"] = True        # not draggable: the release is treated as a click
            return
        if mode == "legend":
            artists = [t.artist]
            start = t.legend.start(self.reg.ax)
        elif mode == "chainage":
            artists = [a for a, _how in t.chainage.anchors]
            start = t.chainage.get_m()
            # move by the distance dragged, so grabbing an icon off-centre does not make it jump
            p["x_data"] = self.reg.ax.transData.inverted().transform((p["x"], p["y"]))[0]
        else:
            artists = []
            for mv in t.movers:
                artists.append(mv.artist)
                if mv.dot is not None:
                    artists.append(mv.dot)
            start = [tuple(mv.current) for mv in t.movers]
        self._clear_marks()
        for a in artists:
            a.set_animated(True)
        self.canvas.draw()                                   # background without the moving artists
        bg = self.canvas.copy_from_bbox(self.fig.bbox)
        self._drag = {"mode": mode, "target": t, "artists": artists, "start": start,
                      "x0": p["x"], "y0": p["y"], "x0_data": p.get("x_data"), "bg": bg,
                      "m": start if mode == "chainage" else None}
        self._update_drag(event)

    def _update_drag(self, event):
        d = self._drag
        dx, dy = event.x - d["x0"], event.y - d["y0"]
        t = d["target"]
        if d["mode"] == "offset":
            k = 72.0 / self.fig.dpi                          # pixels -> points at the current zoom
            for mv, (sx, sy) in zip(t.movers, d["start"]):
                mv.place((sx + dx * k, sy + dy * k))
        elif d["mode"] == "legend":
            ax = self.reg.ax
            t.legend.place((d["start"][0] + dx / ax.bbox.width, d["start"][1] + dy / ax.bbox.height))
        else:
            x = self.reg.ax.transData.inverted().transform((event.x, event.y))[0]
            m = float(round(d["start"] + (x - d["x0_data"])))          # whole metres
            m = min(max(m, t.chainage.xmin), t.chainage.xmax)
            t.chainage.place(m)
            d["m"] = m
        self.canvas.restore_region(d["bg"])
        for a in d["artists"]:
            self.reg.ax.draw_artist(a)
        self.canvas.blit(self.fig.bbox)

    def _commit_drag(self, d):
        t = d["target"]
        if d["mode"] == "offset":
            for mv in t.movers:
                mv.set(mv.current)
            what = "move"
        elif d["mode"] == "legend":
            t.legend.commit()
            what = "move legend"
        else:
            t.chainage.set_m(d["m"])
            self.on_chainage(t.item_id, d["m"])
            what = "move along river"
        self.selection = [t.item_id]
        self.on_select(list(self.selection))
        self.on_commit(what)
        self.canvas.draw_idle()

    def cancel_drag(self) -> bool:
        """Esc: put the dragged item back where it was. Returns True if a drag was cancelled."""
        d = self._drag
        if d is None:
            return False
        self._drag = None
        self._press = None
        t = d["target"]
        if d["mode"] == "offset":
            for mv, start in zip(t.movers, d["start"]):
                mv.place(start)
        elif d["mode"] == "legend":
            t.legend.place(d["start"])
        else:
            t.chainage.place(d["start"])
        for a in d["artists"]:
            a.set_animated(False)
        self.show_selection()
        self.canvas.draw_idle()
        return True

    def nudge(self, dx_pt: float, dy_pt: float) -> bool:
        """Move every selected, unlocked item by (dx, dy) points. Returns True if anything moved."""
        moved = False
        for item_id in self.selection:
            t = self.primary_target(item_id)
            if t is None or t.locked:
                continue
            if t.legend is not None:
                ax = self.reg.ax
                fx, fy = t.legend.start(ax)
                k = self.fig.dpi / 72.0                       # points -> pixels
                t.legend.place((fx + dx_pt * k / ax.bbox.width, fy + dy_pt * k / ax.bbox.height))
                t.legend.commit()
            else:
                for mv in t.movers:
                    ox, oy = mv.current
                    mv.place((ox + dx_pt, oy + dy_pt))
                    mv.set(mv.current)
            moved = True
        return moved

    # ------------------------------------------------------------------ #
    def show_selection(self):
        """Dashed outline around each selected item; a glow on selected series lines.
        Screen only: exports draw a fresh figure, so none of this is ever saved."""
        self._clear_marks()
        if self.reg is None or not self.selection:
            return
        renderer = self.canvas.get_renderer()
        to_fig = self.fig.transFigure.inverted()
        for item_id in self.selection:
            boxes = []
            for t in self.reg.targets_for(item_id):
                art = t.artist
                if art is None or not art.get_visible() or t.part == "axes":
                    continue
                if t.part == "series":
                    self._glow.append((art, art.get_path_effects()))
                    art.set_path_effects([pe.Stroke(linewidth=art.get_linewidth() + 5, foreground="#FFC107",
                                                    alpha=0.55), pe.Normal()])
                    continue
                try:
                    bb = box_of(art, renderer)
                except Exception:
                    continue
                if bb.width > 0 and bb.height > 0 and math.isfinite(bb.x0) and math.isfinite(bb.y0):
                    boxes.append(bb)
            if boxes:
                (x0, y0), (x1, y1) = to_fig.transform([
                    (min(b.x0 for b in boxes) - 3, min(b.y0 for b in boxes) - 3),
                    (max(b.x1 for b in boxes) + 3, max(b.y1 for b in boxes) + 3)])
                rect = Rectangle((x0, y0), x1 - x0, y1 - y0, transform=self.fig.transFigure, fill=False,
                                 edgecolor=SELECT_COLOUR, linewidth=1.2, linestyle=(0, (4, 2)), zorder=1000)
                self.fig.add_artist(rect)
                self._marks.append(rect)

    def _clear_marks(self):
        for rect in self._marks:
            try:
                rect.remove()
            except Exception:
                pass
        self._marks = []
        for line, effects in self._glow:
            line.set_path_effects(effects)
        self._glow = []
