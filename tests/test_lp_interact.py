"""LP interaction (lp_interact.py) with simulated mouse/keyboard events on a headless canvas:
select, Ctrl+click, drag (group and single label), Ctrl+drag along the river, legend drag, Esc,
locked items, toolbar navigation, nudge keys, double/right click, undo keys, drag speed."""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import testkit as rt  # noqa: E402,F401  (puts mike_ctk on sys.path)
import matplotlib  # noqa: E402
matplotlib.use("Agg")
from matplotlib.backend_bases import KeyEvent, MouseEvent  # noqa: E402

import lp_interact as I  # noqa: E402
import lp_render as R  # noqa: E402
import lp_spec as S  # noqa: E402
from lp_testdata import BRIDGES, REF_LINES, SETTLEMENTS, make_df  # noqa: E402

FAILS = []
DF = make_df()


def check(cond, msg):
    print(("  ok   " if cond else "  FAIL ") + msg)
    if not cond:
        FAILS.append(msg)


class Harness:
    """A rendered page + controller, wired like the LP page: every commit re-renders from the spec."""

    def __init__(self, spec=None, **spec_kw):
        spec_kw.setdefault("template", True)
        self.spec = spec or S.spec_from_legacy("Edit", BRIDGES, SETTLEMENTS, ref_lines=REF_LINES, **spec_kw)
        self.fig = R.new_page_figure(self.spec, dpi=100)
        self.nav = False
        self.log = {"commit": [], "select": [], "activate": [], "context": [], "chainage": [], "undo": 0, "redo": 0}
        self.ctl = I.LPController(
            self.fig.canvas, is_navigating=lambda: self.nav,
            on_select=lambda s: self.log["select"].append(s),
            on_commit=self._commit,
            on_activate=lambda i: self.log["activate"].append(i),
            on_context=lambda i, e: self.log["context"].append(i),
            on_chainage=lambda i, m: self.log["chainage"].append((i, m)),
            on_undo=lambda: self.log.__setitem__("undo", self.log["undo"] + 1),
            on_redo=lambda: self.log.__setitem__("redo", self.log["redo"] + 1))
        self.render()

    def _commit(self, what):
        self.log["commit"].append(what)
        self.render()

    def render(self):
        self.fig.clear()
        ax = self.fig.add_subplot(111)
        self.reg = R.render_profile(ax, DF, self.spec)
        R.layout_page(self.fig, self.spec)
        self.ctl.set_registry(self.reg)
        self.fig.canvas.draw()
        self.ax = ax

    def target(self, item_id, part):
        return next(t for t in self.reg.targets if t.item_id == item_id and t.part == part)

    def centre(self, artist):
        bb = I.box_of(artist, self.fig.canvas.get_renderer())
        return (bb.x0 + bb.x1) / 2, (bb.y0 + bb.y1) / 2

    def on_series(self, name, m=500.0):
        """A point exactly on a series line (display pixels)."""
        return tuple(self.ax.transData.transform((m, float(DF.loc[m, name]))))

    def mouse(self, name, x, y, button=1, dblclick=False, mods=None):
        MouseEvent(name, self.fig.canvas, x, y, button=button, dblclick=dblclick,
                   modifiers=frozenset(mods or ()))._process()

    def click(self, x, y, mods=None, button=1, dblclick=False):
        self.mouse("button_press_event", x, y, button=button, dblclick=dblclick, mods=mods)
        self.mouse("button_release_event", x, y, button=button, mods=mods)

    def drag(self, x, y, dx, dy, mods=None, steps=4, release=True):
        self.mouse("button_press_event", x, y, mods=mods)
        for i in range(1, steps + 1):
            self.mouse("motion_notify_event", x + dx * i / steps, y + dy * i / steps, mods=mods)
        if release:
            self.mouse("button_release_event", x + dx, y + dy, mods=mods)

    def key(self, k):
        KeyEvent("key_press_event", self.fig.canvas, k, x=0, y=0)._process()


K = 72.0 / 100.0          # points per pixel at 100 dpi

print("1. click to select")
h = Harness()
kg, pekan = h.spec.pois[0], h.spec.pois[1]
kg_id = f"poi:{kg.id}"
h.click(*h.centre(h.target(kg_id, "icon").artist))
check(h.ctl.selection == [kg_id] and h.log["select"][-1] == [kg_id], "click on an icon selects its POI")
check(len(h.ctl._marks) == 1, "selection outline drawn")
h.click(*h.centre(h.target(f"poi:{pekan.id}", "name").artist), mods={"ctrl"})
check(h.ctl.selection == [kg_id, f"poi:{pekan.id}"], "Ctrl+click adds")
h.click(*h.centre(h.target(kg_id, "icon").artist), mods={"ctrl"})
check(h.ctl.selection == [f"poi:{pekan.id}"], "Ctrl+click again removes")
h.click(2, 2)
check(h.ctl.selection == [], "click on empty page clears the selection")
h.click(*h.on_series("100 ARI"))
check(h.ctl.selection == ["series:100 ARI"] and h.ctl._glow, "click on a line selects the series (glow)")
check(not h.log["commit"], "clicks never commit changes")

print("2. drag an icon: its labels come along, chainage stays")
x, y = h.centre(h.target(kg_id, "icon").artist)
h.drag(x, y, 60, 40)
kg = next(p for p in h.spec.pois if p.id == kg.id)
check(abs(kg.icon_off[0] - 60 * K) < 0.6 and abs(kg.icon_off[1] - 40 * K) < 0.6, f"icon offset in points {kg.icon_off}")
check(kg.name_off == kg.icon_off and kg.note_off == kg.icon_off, "name and note moved with the icon")
check(kg.m == 1200.0 and h.log["commit"] == ["move"], "chainage unchanged, one commit")
x2, y2 = h.centre(h.target(kg_id, "icon").artist)
check(abs(x2 - x - 60) < 1.0 and abs(y2 - y - 40) < 1.0, "after re-render the icon is where it was dropped")
check(h.target(kg_id, "icon").artist.arrow_patch.get_visible(), "leader line shown")

print("3. drag one label only")
before = (tuple(kg.icon_off), tuple(kg.note_off))
h.drag(*h.centre(h.target(kg_id, "name").artist), -30, 10)
check((tuple(kg.icon_off), tuple(kg.note_off)) == before, "icon and note stay")
check(abs(kg.name_off[0] - (before[0][0] - 30 * K)) < 0.6, "name label moved on its own")

print("4. Ctrl+drag moves the POI along the river")
x, y = h.centre(h.target(f"poi:{pekan.id}", "icon").artist)
px_per_m = h.ax.transData.transform((1.0, 0))[0] - h.ax.transData.transform((0.0, 0))[0]
h.drag(x, y, 250 * px_per_m, 30, mods={"ctrl"})
pekan = next(p for p in h.spec.pois if p.id == pekan.id)
tol = 1.0 / px_per_m + 1.0       # mouse positions are whole pixels: 1 px is several metres at this zoom
check(abs(pekan.m - 3250.0) <= tol and pekan.m == round(pekan.m), f"chainage moved by the ~250 m dragged, whole metres ({pekan.m})")
check(pekan.icon_off == (0.0, 0.0), "Ctrl+drag does not change the display offset")
check(h.log["chainage"][-1] == (f"poi:{pekan.id}", pekan.m), "the page is told the new chainage")
x, y = h.centre(h.target(f"poi:{pekan.id}", "icon").artist)
h.drag(x, y, 100000, 0, mods={"ctrl"})
check(next(p for p in h.spec.pois if p.id == pekan.id).m == 6000.0, "clamped to the end of the profile")
b = h.spec.bridges[0]
x, y = h.centre(h.target(f"bridge:{b.id}", "line").artist)
h.drag(x, h.ax.bbox.y0 + 20, -100 * px_per_m, 0, mods={"ctrl"})
check(abs(next(q for q in h.spec.bridges if q.id == b.id).m - 1700.0) <= tol, "Ctrl+drag on a bridge line moves the bridge")

print("5. reference label, chainage label, symbol key")
ref = h.spec.ref_lines[0]
h.drag(*h.centre(h.target(f"ref:{ref.id}", "label").artist), -50, 0, mods={"ctrl"})
ref = next(r for r in h.spec.ref_lines if r.id == ref.id)
check(abs(ref.label_off[0] + 50 * K) < 0.6, "Ctrl+drag on an item without a chainage is a normal drag")
hc = Harness(show_chainage_labels=True)
hc.spec.legend.show_symbol_key = True
hc.render()
t = next(t for t in hc.reg.targets if t.part == "chainage")
key = t.item_id.split(":", 1)[1]
hc.drag(*hc.centre(t.artist), 0, 20)
check(key in hc.spec.chainage_labels and abs(hc.spec.chainage_labels[key].off[1] - 20 * K) < 0.6, "chainage label moved")
hc.drag(*hc.centre(hc.target("symbolkey", "key").artist), -40, -40)
check(abs(hc.spec.legend.key_off[0] + 40 * K) < 0.6, "symbol key moved")

print("6. legend drag")
h = Harness()
lg = h.target("legend", "legend").artist
bb = lg.get_window_extent(h.fig.canvas.get_renderer())
start = h.ax.transAxes.inverted().transform((bb.x0, bb.y0))
h.drag((bb.x0 + bb.x1) / 2, (bb.y0 + bb.y1) / 2, -80, 200)
check(h.spec.legend.position == "custom", "legend switches to a custom position")
exp = (start[0] - 80 / h.ax.bbox.width, start[1] + 200 / h.ax.bbox.height)
got = h.spec.legend.loc_axes
check(abs(got[0] - exp[0]) < 0.003 and abs(got[1] - exp[1]) < 0.003, f"stored where it was dropped {got}")
bb2 = h.target("legend", "legend").artist.get_window_extent(h.fig.canvas.get_renderer())
check(abs(bb2.x0 - (bb.x0 - 80)) < 1.5 and abs(bb2.y0 - (bb.y0 + 200)) < 1.5, "re-rendered legend at the drop position")

print("7. Esc, locked, navigation, short moves")
h = Harness()
p = h.spec.pois[2]
x, y = h.centre(h.target(f"poi:{p.id}", "icon").artist)
h.drag(x, y, 50, 50, release=False)
h.key("escape")
h.mouse("button_release_event", x + 50, y + 50)
check(p.icon_off == (0.0, 0.0) and not h.log["commit"], "Esc cancels the drag")
x2, y2 = h.centre(h.target(f"poi:{p.id}", "icon").artist)
check(abs(x2 - x) < 0.5 and abs(y2 - y) < 0.5, "icon back in place")
p.locked = True
h.render()
h.drag(x, y, 50, 50)
check(p.icon_off == (0.0, 0.0) and not h.log["commit"] and h.ctl.selection == [f"poi:{p.id}"], "locked: no move, still selectable")
p.locked = False
h.render()
h.nav = True
h.drag(x, y, 50, 50)
check(p.icon_off == (0.0, 0.0) and h.ctl.selection == [f"poi:{p.id}"], "toolbar Pan/Zoom on: the controller does nothing")
h.nav = False
h.drag(x, y, 2, 1)
check(p.icon_off == (0.0, 0.0) and not h.log["commit"], "a 2-pixel wobble is a click, not a drag")
h.drag(*h.on_series("100 ARI"), 30, 30)
check(not h.log["commit"] and h.ctl.selection == ["series:100 ARI"], "dragging a line does nothing but select it")

print("8. keys")
h = Harness()
p = h.spec.pois[0]
h.click(*h.centre(h.target(f"poi:{p.id}", "icon").artist))
h.key("right")
h.key("shift+up")
check(p.icon_off == (1.0, 10.0) and p.name_off == (1.0, 10.0), "arrow nudges 1 pt, Shift+arrow 10 pt (whole item)")
check(h.log["commit"] == ["nudge", "nudge"], "each nudge is one commit (one undo step)")
h.click(*h.centre(h.target("legend", "legend").artist))
h.key("left")
check(h.spec.legend.position == "custom", "nudging the legend makes its position custom")
h.key("ctrl+z")
h.key("ctrl+y")
check(h.log["undo"] == 1 and h.log["redo"] == 1, "Ctrl+Z / Ctrl+Y reach the page")

print("9. double-click and right-click")
h = Harness()
b = h.spec.bridges[1]
x, y = h.centre(h.target(f"bridge:{b.id}", "icon").artist)
h.mouse("button_press_event", x, y)
h.mouse("button_release_event", x, y)
h.mouse("button_press_event", x, y, dblclick=True)
h.mouse("button_release_event", x, y)
check(h.log["activate"] == [f"bridge:{b.id}"] and not h.log["commit"], "double-click opens the item, no move")
h.click(*h.centre(h.target("title", "title").artist), button=3)
check(h.log["context"] == ["title"] and h.ctl.selection == ["title"], "right-click selects and asks for the menu")

print("10. drag speed")
h = Harness()
x, y = h.centre(h.target(f"poi:{h.spec.pois[0].id}", "icon").artist)
h.mouse("button_press_event", x, y)
h.mouse("motion_notify_event", x + 5, y + 5)
t0 = time.perf_counter()
for i in range(30):
    h.mouse("motion_notify_event", x + 5 + i, y + 5 + i)
ms = (time.perf_counter() - t0) / 30 * 1000
h.mouse("button_release_event", x + 35, y + 35)
print(f"    {ms:.1f} ms per drag frame")
check(ms < 40, "dragging redraws only the moving item (fast enough to feel smooth)")

print("FAILS:", FAILS)
sys.exit(1 if FAILS else 0)
