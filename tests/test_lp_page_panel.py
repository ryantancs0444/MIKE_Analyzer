"""LP page view (lp_page_panel.py) in a real Tk window: the page keeps its size in cm and its
proportions at any window size; real Tk mouse events reach the controller at any zoom; Pan/Zoom
pause editing; the toolbar's Save and Home call the page. Opens a window for a few seconds."""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import testkit as rt  # noqa: E402,F401  (puts mike_ctk on sys.path)
import customtkinter as ctk  # noqa: E402

import lp_interact as I  # noqa: E402
import lp_render as R  # noqa: E402
import lp_spec as S  # noqa: E402
from lp_page_panel import PagePanel  # noqa: E402
from lp_testdata import BRIDGES, REF_LINES, SETTLEMENTS, make_df  # noqa: E402

FAILS = []
DF = make_df()


def check(cond, msg):
    print(("  ok   " if cond else "  FAIL ") + msg)
    if not cond:
        FAILS.append(msg)


def pump(root, n=5):
    for _ in range(n):
        root.update()
        time.sleep(0.05)


root = ctk.CTk()
root.geometry("1300x760+40+40")
saves, homes, commits = [], [], []
panel = PagePanel(root, 24.5, 13.0, on_save=lambda: saves.append(1), on_home=lambda: homes.append(1))
panel.pack(fill="both", expand=True)
pump(root)

spec = S.spec_from_legacy("Page view", BRIDGES, SETTLEMENTS, ref_lines=REF_LINES, template=True)
state = {}


def render():
    panel.fig.clear()
    ax = panel.fig.add_subplot(111)
    state["reg"] = R.render_profile(ax, DF, spec)
    R.layout_page(panel.fig, spec)
    ctl.set_registry(state["reg"])
    panel.draw()


ctl = I.LPController(panel.canvas, is_navigating=panel.is_navigating,
                     on_commit=lambda what: (commits.append(what), render()))
render()
pump(root)


def target(item_id, part):
    return next(t for t in state["reg"].targets if t.item_id == item_id and t.part == part)


def tk_point(artist):
    bb = I.box_of(artist, panel.canvas.get_renderer())
    x, y = (bb.x0 + bb.x1) / 2, (bb.y0 + bb.y1) / 2
    return int(round(x)), int(round(panel.widget.winfo_height() - y))   # Tk y runs down from the top


def tk_click(artist):
    x, y = tk_point(artist)
    panel.widget.event_generate("<ButtonPress-1>", x=x, y=y)
    panel.widget.event_generate("<ButtonRelease-1>", x=x, y=y)
    pump(root, 2)


print("1. page size and proportions")
w, h = panel.widget.winfo_width(), panel.widget.winfo_height()
wi, hi = panel.fig.get_size_inches()
check(w > 300 and abs(w / h - 24.5 / 13.0) < 0.02, f"page keeps its proportions ({w} x {h} px)")
check(abs(wi * 2.54 - 24.5) < 0.05 and abs(hi * 2.54 - 13.0) < 0.05, "the figure is 24.5 x 13.0 cm")
print("    zoom label:", panel.info.cget("text"))

print("2. real clicks at two zoom levels")
kg, pekan = spec.pois[0], spec.pois[1]
tk_click(target(f"poi:{kg.id}", "icon").artist)
check(ctl.selection == [f"poi:{kg.id}"], "a real click selects the icon under the mouse")
dpi1 = panel.fig.dpi
root.geometry("950x560")
pump(root, 10)
wi2, hi2 = panel.fig.get_size_inches()
check(panel.fig.dpi < dpi1 - 1, f"smaller window -> smaller zoom ({dpi1:.0f} -> {panel.fig.dpi:.0f} dpi)")
check(abs(wi2 - wi) < 0.02 and abs(hi2 - hi) < 0.02, "the page size in cm does not change")
tk_click(target(f"poi:{pekan.id}", "name").artist)
check(ctl.selection == [f"poi:{pekan.id}"], "clicks still hit the right item after the zoom changes")

print("3. real drag")
x, y = tk_point(target(f"poi:{kg.id}", "icon").artist)
panel.widget.event_generate("<ButtonPress-1>", x=x, y=y)
for i in range(1, 6):
    panel.widget.event_generate("<Motion>", x=x + 8 * i, y=y, state=0x100)
    pump(root, 1)
panel.widget.event_generate("<ButtonRelease-1>", x=x + 40, y=y)
pump(root, 3)
expect = 40 * 72.0 / panel.fig.dpi
check(abs(kg.icon_off[0] - expect) < 1.5 and abs(kg.icon_off[1]) < 1.5 and commits == ["move"],
      f"a real drag of 40 px moves the icon {expect:.1f} pt ({kg.icon_off})")

print("4. page size change")
panel.set_page_size(15.9, 10.0)
pump(root, 5)
wi3, hi3 = panel.fig.get_size_inches()
w3, h3 = panel.widget.winfo_width(), panel.widget.winfo_height()
check(abs(wi3 * 2.54 - 15.9) < 0.05 and abs(hi3 * 2.54 - 10.0) < 0.05 and abs(w3 / h3 - 1.59) < 0.03,
      "a new page size changes the figure and the page on screen")
panel.set_page_size(24.5, 13.0)
pump(root, 5)
render()
pump(root, 3)

print("5. toolbar")
check(set(panel.toolbar._buttons) == {"Home", "Pan", "Zoom", "Save"}, "toolbar has Home, Pan, Zoom, Save")
panel.toolbar.pan()
pump(root, 2)
check(panel.is_navigating(), "Pan switched on")
tk_click(target("title", "title").artist)
check(ctl.selection == [f"poi:{kg.id}"], "while panning, clicks do not change the selection")
panel.toolbar.pan()
pump(root, 2)
check(not panel.is_navigating(), "Pan switched off")
panel.toolbar.save_figure()
panel.toolbar.home()
check(saves == [1] and homes == [1], "Save and Home call the page")

root.destroy()
print("FAILS:", FAILS)
sys.stdout.flush()
os._exit(1 if FAILS else 0)
