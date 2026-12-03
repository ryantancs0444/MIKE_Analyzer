"""F10 auto-arrange and chainage-label thinning (lp_arrange.py). Headless, synthetic data."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import testkit as rt  # noqa: E402,F401  (puts mike_ctk on sys.path)
import matplotlib  # noqa: E402
matplotlib.use("Agg")
from matplotlib.transforms import Bbox  # noqa: E402

import lp_arrange as A  # noqa: E402
import lp_interact as I  # noqa: E402
import lp_render as R  # noqa: E402
import lp_spec as S  # noqa: E402
from lp_testdata import make_df  # noqa: E402

FAILS = []
DF = make_df()


def check(cond, msg):
    print(("  ok   " if cond else "  FAIL ") + msg)
    if not cond:
        FAILS.append(msg)


def group_boxes(fig, reg):
    renderer = fig.canvas.get_renderer()
    out = {}
    for item_id in reg.items:
        t = next((t for t in reg.targets if t.item_id == item_id and t.movers), None)
        if t is not None and item_id.startswith(("poi:", "bridge:")):
            out[item_id] = Bbox.union([I.box_of(mv.artist, renderer) for mv in t.movers])
    return out


def overlaps(boxes):
    items = list(boxes.items())
    return [(a, b) for i, (a, ba) in enumerate(items) for b, bb in items[i + 1:] if A._overlap(ba, bb, 0.0)]


def render(spec):
    fig, reg = R.render_page_figure(DF, spec, None, dpi=100)
    fig.canvas.draw()
    return fig, reg


print("1. crowded POIs are spread")
spec = S.spec_from_legacy("Crowded", [{"name": "Jambatan", "m": 1550.0}],
                          [{"name": "Kg Contoh", "m": 1400.0, "type": "kampung", "note": "flooded 2021"},
                           {"name": "Kg Tengah", "m": 1480.0, "type": "kampung", "note": ""},
                           {"name": "Kg Baru", "m": 1560.0, "type": "kampung", "note": ""},
                           {"name": "Pekan", "m": 4000.0, "type": "town", "note": ""}], template=True)
fig, reg = render(spec)
before = overlaps(group_boxes(fig, reg))
check(len(before) >= 2, f"test set-up really overlaps ({len(before)} pairs)")
spec.pois[0].locked = True
fig, reg = render(spec)
moved = A.auto_arrange(fig, reg, spec)
fig, reg = render(spec)
after = overlaps(group_boxes(fig, reg))
check(moved >= 1 and not after, f"{moved} item(s) moved, no overlaps left")
check(spec.pois[0].icon_off == (0.0, 0.0), "the locked POI did not move")
check(spec.pois[3].icon_off == (0.0, 0.0), "a POI with room around it did not move")
ax_bb = reg.ax.bbox
band_y0 = ax_bb.y0 + spec.display.lines_top * ax_bb.height
check(all(b.y0 >= band_y0 - 1 for b in group_boxes(fig, reg).values()), "everything stays in the icon band")
moved_pois = [p for p in spec.pois if p.icon_off != (0.0, 0.0)]
check(all(p.icon_off == p.name_off for p in moved_pois), "icons move together with their labels")
check(A.auto_arrange(fig, reg, spec) == 0, "running it again changes nothing")

print("2. chainage labels thinned")
dense = make_df(step=2.0, length=600.0)
spec2 = S.spec_from_legacy("Dense", template=False, show_chainage_labels=True)
fig2, reg2 = R.render_page_figure(dense, spec2, None, dpi=100)
n_hidden = A.thin_chainage_labels(fig2, reg2, spec2)
fig2, reg2 = R.render_page_figure(dense, spec2, None, dpi=100)
fig2.canvas.draw()
renderer = fig2.canvas.get_renderer()
labels = sorted((t for t in reg2.targets if t.part == "chainage"), key=lambda t: t.artist.xy[0])
boxes = [t.artist.get_window_extent(renderer) for t in labels]
clash = any(A._overlap(a, b, 0.0) for a, b in zip(boxes, boxes[1:]))
check(n_hidden > 0 and not clash, f"{n_hidden} labels hidden, the rest do not overlap")
check(all(spec2.chainage_labels[k].hidden for k in spec2.chainage_labels), "hidden flags stored in the spec")

print("FAILS:", FAILS)
sys.exit(1 if FAILS else 0)
