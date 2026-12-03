"""
lp_arrange.py
F10 "Auto-arrange": a starting point for manual tweaks.
- auto_arrange(): moves each bridge/POI icon group (icon + labels) that overlaps another group
  to the nearest free spot inside the icon band (vertical moves preferred). Locked items, and a
  legend or symbol key inside the plot, never move and count as obstacles. Moved items get a
  leader line automatically (their offset is no longer zero).
- thin_chainage_labels(): hides chainage labels that still overlap the label before them.
Both work on a drawn figure (positions in screen pixels) and write into the spec; the caller
then re-renders and pushes one undo snapshot.
"""
from __future__ import annotations

from matplotlib.transforms import Bbox

from lp_interact import box_of
from lp_spec import LabelOverride

GAP_PT = 3.0       # clearance kept between groups
MAX_STEPS = 8      # search reach: 8 group-widths sideways, 8 group-heights up/down


def _overlap(a: Bbox, b: Bbox, gap: float) -> bool:
    return a.x0 < b.x1 + gap and a.x1 > b.x0 - gap and a.y0 < b.y1 + gap and a.y1 > b.y0 - gap


def _groups(fig, reg):
    renderer = fig.canvas.get_renderer()
    out = []
    for item_id in reg.items:
        if not item_id.startswith(("poi:", "bridge:")):
            continue
        t = next((t for t in reg.targets if t.item_id == item_id and t.movers), None)
        if t is None:
            continue
        boxes = [box_of(mv.artist, renderer) for mv in t.movers if mv.artist.get_visible()]
        boxes = [b for b in boxes if b.width > 0 and b.height > 0]
        if boxes:
            out.append((item_id, t, Bbox.union(boxes)))
    return out


def auto_arrange(fig, reg, spec) -> int:
    """Spread overlapping icon groups. Returns the number of items moved."""
    fig.canvas.draw()
    px_per_pt = fig.dpi / 72.0
    gap = GAP_PT * px_per_pt
    ax_bb = reg.ax.bbox
    band_y0 = ax_bb.y0
    if spec.display.mode == "template":
        band_y0 = ax_bb.y0 + min(max(float(spec.display.lines_top), 0.2), 0.95) * ax_bb.height
    groups = _groups(fig, reg)
    placed = [bb for _i, t, bb in groups if t.locked]
    renderer = fig.canvas.get_renderer()
    for t in reg.targets:            # a legend or symbol key inside the plot is an obstacle too
        if t.part in ("legend", "key") and t.artist.get_visible():
            bb = box_of(t.artist, renderer)
            if bb.overlaps(ax_bb):
                placed.append(bb)
    moved = 0
    for item_id, t, bb in sorted((g for g in groups if not g[1].locked), key=lambda g: g[2].x0):
        # half the gap here: groups placed by an earlier run are a whisker under the full gap
        # after re-rendering (pixel rounding), and must not be moved again
        if not any(_overlap(bb, o, gap * 0.5) for o in placed):
            placed.append(bb)
            continue
        best = None
        # nearest free spot on a grid of quarter-heights x half-widths; vertical moves are cheaper
        step_y, step_x = (bb.height + gap) / 4, (bb.width + gap) / 2
        candidates = [(i * step_x, j * step_y) for i in range(-MAX_STEPS, MAX_STEPS + 1)
                      for j in range(-4 * MAX_STEPS, 4 * MAX_STEPS + 1) if (i, j) != (0, 0)]
        candidates.sort(key=lambda c: (abs(c[0]) * 1.5) ** 2 + c[1] ** 2)
        for dx, dy in candidates:
            cand = bb.translated(dx, dy)
            inside = (cand.y0 >= band_y0 and cand.y1 <= ax_bb.y1 and cand.x0 >= ax_bb.x0 and cand.x1 <= ax_bb.x1)
            if inside and not any(_overlap(cand, o, gap) for o in placed):
                best = (dx, dy, cand)
                break
        if best is None:
            placed.append(bb)        # nowhere free: leave it for the user
            continue
        dx_pt, dy_pt = best[0] / px_per_pt, best[1] / px_per_pt
        for mv in t.movers:
            ox, oy = mv.current
            mv.place((ox + dx_pt, oy + dy_pt))
            mv.set(mv.current)
        placed.append(best[2])
        moved += 1
    return moved


def thin_chainage_labels(fig, reg, spec) -> int:
    """Hide chainage labels that overlap the previous visible one. Returns how many were hidden."""
    fig.canvas.draw()
    renderer = fig.canvas.get_renderer()
    labels = [t for t in reg.targets if t.part == "chainage" and t.artist.get_visible()]
    labels.sort(key=lambda t: t.artist.xy[0])
    hidden, last = 0, None
    for t in labels:
        bb = t.artist.get_window_extent(renderer)
        if last is not None and _overlap(bb, last, 1.0) and not t.locked:
            key = t.item_id.split(":", 1)[1]
            spec.chainage_labels.setdefault(key, LabelOverride()).hidden = True
            hidden += 1
            continue
        last = bb
    return hidden
