"""The upgraded Longitudinal Profile page (pages/longitudinal_profile.py) on the real test test
model: page view, exports and Batch (stage 2), drag / Ctrl+drag / undo (stage 3). Later stages
append their sections below. Opens the app window."""
import os
import shutil
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import testkit as rt  # noqa: E402
from matplotlib.backend_bases import MouseEvent  # noqa: E402
from PIL import Image  # noqa: E402

DATA = r"D:\path\to\test_model\1D"
OUT = os.path.join(rt.HERE, "out", "lp_page")
shutil.rmtree(OUT, ignore_errors=True)
os.makedirs(OUT)
os.environ["MIKE_ANALYZER_SETTINGS_DIR"] = os.path.join(OUT, "settings")   # never touch the real settings
LABELS = {"Q2.res11": "2 ARI", "Q5.res11": "5 ARI", "Q10.res11": "10 ARI", "Q20.res11": "20 ARI",
          "Q50.res11": "50 ARI", "Q100.res11": "100 ARI", "Q200.res11": "200 ARI",
          "Q100CCF.res11": "100 ARI + CCF", "Q200CCF.res11": "200 ARI + CCF"}
XNS = "XSecIRBMSgMelaka_Final.xns11"
PAGE_PX_300 = (int(24.5 / 2.54 * 300), int(13.0 / 2.54 * 300))
FAILS = []


def check(cond, msg):
    print(("  ok   " if cond else "  FAIL ") + msg)
    if not cond:
        FAILS.append(msg)


ns = rt.app_namespace()
app = ns["MikeAnalyzerApp"]()
app.update()
import pages.longitudinal_profile as lpp  # noqa: E402
dlg = rt.DialogRecorder().install(lpp)
rt.load_files(app, [os.path.join(DATA, f) for f in LABELS] + [os.path.join(DATA, XNS)])
app.show_page("Longitudinal Profile")
page = app.pages["Longitudinal Profile"]
app.update()


def pump(n=4):
    for _ in range(n):
        app.update()


def target(item_id, part):
    return next(t for t in page._registry.targets if t.item_id == item_id and t.part == part)


def centre(artist):
    from lp_interact import box_of
    bb = box_of(artist, page.plot_panel.canvas.get_renderer())
    return (bb.x0 + bb.x1) / 2, (bb.y0 + bb.y1) / 2


def mouse(name, x, y, mods=None, button=1, dblclick=False):
    MouseEvent(name, page.plot_panel.canvas, x, y, button=button, dblclick=dblclick,
               modifiers=frozenset(mods or ()))._process()


def drag(x, y, dx, dy, mods=None):
    mouse("button_press_event", x, y, mods)
    for i in range(1, 5):
        mouse("motion_notify_event", x + dx * i / 4, y + dy * i / 4, mods)
    mouse("button_release_event", x + dx, y + dy, mods)
    pump()


# set up SULUM like a user would, then add items at fractions of the reach length
page.reach_menu.set("SULUM")
page.xns_menu.set(XNS)
for row in page.scenario_rows:
    row.label_menu.set(LABELS[row.file_name])
page._plot()
pump()
L = float(page._last_df.index.max())
page._add_bridge()
page.bridge_rows[0].name.insert(0, "Bridge A")
page.bridge_rows[0].chainage_m.insert(0, f"{L * 0.3:.0f}")
for name, f, typ, note in (("Kg Sulum", 0.2, "kampung", "5 houses"), ("Pekan", 0.5, "town", ""),
                           ("Jln Utama", 0.8, "road", "")):
    page._add_settlement()
    r = page.settlement_rows[-1]
    r.name.insert(0, name)
    r.chainage_m.insert(0, f"{L * f:.0f}")
    r.type_menu.set(typ)
    r.note.insert(0, note)
page._plot()
pump(6)

print("1. page view (stage 2)")
check(page.format_panel is None or not page.format_panel.winfo_ismapped(), "the Format panel starts hidden")
panel = page.plot_panel
w, h = panel.widget.winfo_width(), panel.widget.winfo_height()
check(w > 200 and abs(w / h - 24.5 / 13.0) < 0.03, f"the profile is a 24.5 x 13.0 cm page ({w} x {h} px)")
check(len(page.spec.pois) == 3 and len(page.spec.bridges) == 1 and page._registry is not None, "the spec holds the Setup rows")
check(page.spec.page.margins_cm is not None, "margins fitted")
ids = [p.id for p in page.spec.pois]
page._plot()
pump()
check([p.id for p in page.spec.pois] == ids, "re-plotting keeps the POI ids")
check(not dlg.messages, f"no pop-ups so far {dlg.messages}")

print("2. exports and Batch (stage 2)")
png = os.path.join(OUT, "export.png")
page._export_to(png, dpi=300, fmt="png")
with Image.open(png) as im:
    check(im.size == PAGE_PX_300, f"PNG export: 24.5 x 13.0 cm at 300 dpi {im.size}")
pdf = os.path.join(OUT, "export.pdf")
page._export_to(pdf, fmt="pdf")
check(os.path.getsize(pdf) > 1000, "PDF export")
dlg.next_save = os.path.join(OUT, "chart.xlsx")
page._export_excel_native_chart()
import openpyxl  # noqa: E402
wb = openpyxl.load_workbook(dlg.next_save)
check("Bridges and POIs" in wb.sheetnames and "Chart" in wb.sheetnames, "native Excel chart + bridges/POIs sheet")
dlg.next_dir = os.path.join(OUT, "batch")
page.batch_annotate.select()
page._batch_process()
pump()
plots = os.path.join(OUT, "batch", "plots")
pngs = sorted(os.listdir(plots)) if os.path.isdir(plots) else []
check(len(pngs) >= 10, f"Batch wrote {len(pngs)} PNGs")
if pngs:
    with Image.open(os.path.join(plots, pngs[0])) as im:
        check(im.size == PAGE_PX_300, "Batch PNGs are page-sized at the export DPI")

print("3. drag, Ctrl+drag, undo/redo (stage 3)")
kg = page.spec.pois[0]
x, y = centre(target(f"poi:{kg.id}", "icon").artist)
drag(x, y, 40, 30)
kg = page.spec.pois[0]
check(kg.icon_off != (0.0, 0.0) and kg.name_off == kg.icon_off, f"dragging an icon moves it with its labels {kg.icon_off}")
check(page.undo.can_undo() and page.undo_btn.cget("state") == "normal", "the move can be undone")
page._undo()
pump()
check(page.spec.pois[0].icon_off == (0.0, 0.0), "Undo puts it back")
page._redo()
pump()
check(page.spec.pois[0].icon_off != (0.0, 0.0), "Redo moves it again")
pk = page.spec.pois[1]
old_m = pk.m
x, y = centre(target(f"poi:{pk.id}", "icon").artist)
ax = page._registry.ax
px_per_m = ax.transData.transform((1.0, 0))[0] - ax.transData.transform((0.0, 0))[0]
drag(x, y, 0.1 * L * px_per_m, 0, mods={"ctrl"})
pk = page.spec.pois[1]
check(abs(pk.m - (old_m + 0.1 * L)) <= 1 / px_per_m + 1, f"Ctrl+drag moves the POI along the river ({old_m:g} -> {pk.m:g})")
check(page.settlement_rows[1].chainage_m.get() == f"{pk.m:g}", "the Setup row shows the new chainage")
page._plot()
pump()
check(page.spec.pois[0].icon_off != (0.0, 0.0) and page.spec.pois[1].m == pk.m, "re-plotting keeps moves and chainages")
page.legend_menu.set("right")
page._display_changed()
pump()
check(page.spec.legend.position == "right", "the Setup legend menu still applies")
page.template_mode.deselect()
page._display_changed()
pump()
check(page.spec.display.mode == "plain" and page._registry is not None, "plain mode from the Setup panel")
page.template_mode.select()
page._display_changed()
pump()
page.spec.xaxis.vmin, page.spec.xaxis.vmax = L * 0.2, L * 0.6
page._commit("zoom test")
pump()
check(abs(page._registry.ax.get_xlim()[0] - L * 0.2) < 1e-6, "a stored zoom is drawn")
page._view_home()
pump()
check(page.spec.xaxis.vmin is None and page._registry.ax.get_xlim()[0] == 0.0, "Home clears the zoom")

# ===== stage 4: Format panel (skipped until the page has one) ================
if page.format_panel is not None:
    print("4. Format panel (stage 4)")
    fp = page.format_panel
    items = fp.tree_items()
    check(items[:1] == ["page"] and "legend" in items and any(i.startswith("poi:") for i in items),
          f"element list: Page first, legend and POIs listed ({len(items)} rows)")
    page.controller.select(["series:100 ARI"])
    pump()
    check(fp.current_items == ["series:100 ARI"], "selecting a line shows it in the panel")
    check(fp.apply_value("color", "#C00000"), "colour accepted")
    pump()
    check(page._registry.series_lines["100 ARI"].get_color().upper() == "#C00000", "the line is redrawn in the new colour")
    fp.apply_value("label", "Q100 (existing)")
    pump()
    legend_texts = [t.get_text() for t in page._registry.ax.get_legend().get_texts()]
    check("Q100 (existing)" in legend_texts, "legend text renamed from the panel")
    page._undo()
    pump()
    legend_texts = [t.get_text() for t in page._registry.ax.get_legend().get_texts()]
    check("Q100 (existing)" not in legend_texts
          and page._registry.series_lines["100 ARI"].get_color().upper() == "#C00000", "Undo reverts only the rename")
    dlg.messages.clear()
    check(fp.apply_value("linewidth", 0) is False and any(m[0] == "error" for m in dlg.messages),
          "a zero width is refused with a message")
    dlg.messages.clear()
    page.controller.select(["page"])
    pump()
    fp.apply_value("lines_top", 0.55)
    pump()
    check(abs(page.spec.display.lines_top - 0.55) < 1e-9, "line-area height from the panel")
    fp.apply_value("preset", "a4_landscape_full")
    pump(8)
    w, h = page.plot_panel.widget.winfo_width(), page.plot_panel.widget.winfo_height()
    check(abs(w / h - 24.6 / 15.9) < 0.03, f"a page preset changes the page on screen ({w} x {h})")
    fp.apply_value("preset", "report_a4_landscape")
    pump(8)
    third = page.spec.pois[2]
    page.controller.select([f"poi:{third.id}"])
    pump()
    fp.apply_value("name", "Jalan Besar")
    pump()
    check(page.settlement_rows[2].name.get() == "Jalan Besar", "renaming a POI in the panel updates its Setup row")
    two = [f"poi:{page.spec.pois[0].id}", f"poi:{page.spec.pois[1].id}"]
    page.controller.select(two)
    pump()
    fp.apply_value("locked", True)
    pump()
    check(page.spec.pois[0].locked and page.spec.pois[1].locked, "one change applied to two selected POIs")
    fp._toggle_show(two[1], "poi")
    pump()
    check(page.spec.pois[1].hidden and fp._flags(two[1])[0] == "no", "the Show switch hides a POI")
    page._show_hidden()
    pump()
    page._on_activate("legend")
    pump()
    check(fp.current_items == ["legend"], "double-click (activate) shows the item in the panel")
    fp.toggle()
    pump()
    check(not fp.winfo_ismapped(), "the panel can be hidden")
    fp.toggle()
    pump()
    check(fp.winfo_ismapped(), "... and shown again")
    check(not dlg.messages, f"no unexpected pop-ups {dlg.messages}")

# ===== stage 5: set-ups and style templates ==================================
if hasattr(page, "_save_setup_to"):
    print("5. set-ups and style templates (stage 5)")
    import json
    import lp_spec
    page._refresh_style_menu()
    for p in page.spec.pois:
        p.locked = p.hidden = False
    page.spec.pois[0].icon_off = page.spec.pois[0].name_off = (15.0, 12.0)
    page._commit("test set-up")
    setup = os.path.join(OUT, "SULUM.lpsetup.json")
    page._save_setup_to(setup)
    with open(setup, encoding="utf-8") as f:
        data = json.load(f)
    check(data["inputs"]["reach"] == "SULUM" and len(data["inputs"]["scenarios"]) == len(LABELS),
          "set-up saved with reach and scenario mapping")
    page.spec.pois[0].icon_off = page.spec.pois[0].name_off = (0.0, 0.0)
    page.reach_menu.set([v for v in page.reach_menu.cget("values") if v != "SULUM"][0])
    page._commit("changed")
    problems = page._open_setup_from(setup)
    pump(6)
    check(not problems and page.reach_menu.get() == "SULUM", f"set-up reopened: reach back {problems}")
    check(page.spec.pois[0].icon_off == (15.0, 12.0) and len(page.settlement_rows) == len(page.spec.pois),
          "positions and Setup rows back")
    gone = page.scenario_rows[0].file_name
    app.state_obj.remove_file(gone)
    page.on_show()
    pump()
    problems = page._open_setup_from(setup)
    pump(6)
    check(not problems and gone in [r.file_name for r in page.scenario_rows], "a result file not loaded is loaded from the set-up")
    page.spec.series["100 ARI"] = lp_spec.SeriesStyle(color="#C00000")
    page._commit("style")
    tpath = page._save_style_as("House style")
    check(os.path.isfile(tpath) and tpath.startswith(os.path.join(OUT, "settings")), "style saved in the styles folder")
    check("House style" in page.batch_style_menu.cget("values"), "the Batch style menu lists it")
    page.spec.series = {}
    page._commit("cleared")
    page._apply_style("House style", ["lines"])
    pump()
    check(page.spec.series.get("100 ARI") is not None and page.spec.series["100 ARI"].color == "#C00000",
          "style applied (line styles only)")
    d = page._apply_style_dialog()
    pump(2)
    d.name.set("Plain")
    for key, box in d.parts.items():
        (box.select if key == "icons" else box.deselect)()
    d.apply()
    pump()
    check(page.spec.display.mode == "plain" and not page.template_mode.get(), "Apply-style dialog: built-in Plain; Setup checkbox follows")
    page._apply_style("Reporting template", ["icons"])
    pump()
    page.batch_style_menu.set("Plain")
    check(page._batch_base().display.mode == "plain", "Batch uses the chosen style")
    page.batch_style_menu.set(lpp.CURRENT_STYLE)
    check(not dlg.messages, f"no unexpected pop-ups {dlg.messages}")
else:
    print("5. set-ups and style templates - skipped (stage 5 not done yet)")

# ===== stage 6, F9: bridge/POI table ========================================
if hasattr(page, "_import_items_from"):
    print("6. bridge/POI table (F9)")
    import pandas as pd
    other = [v for v in page.reach_menu.cget("values") if v != "SULUM"][0]
    table = os.path.join(OUT, "items.csv")
    pd.DataFrame({"Reach": ["SULUM", "SULUM", other, ""], "Type": ["bridge", "kampung", "town", "road"],
                  "Name": ["Jambatan X", "Kg Y", "Pekan Z", "Jalan W"],
                  "Chainage (m)": [L * 0.55, L * 0.65, 100, L * 0.9]}).to_csv(table, index=False)
    nb, npoi = len(page.spec.bridges), len(page.spec.pois)
    problems = page._import_items_from(table)
    pump()
    check(problems == [], "table read without problems")
    check(len(page.spec.bridges) == nb + 1 and len(page.spec.pois) == npoi + 2, "this reach's rows and rows without a reach added")
    check(len(page.items_table) == 4, "all rows kept for Batch")
    page.batch_annotate.select()
    names = [p.name for p in page._batch_spec(page._batch_base(), other, "T").pois]
    check("Pekan Z" in names and "Kg Y" not in names and "Jalan W" in names, "Batch: each reach gets its own rows")
    out = os.path.join(OUT, "items_out.xlsx")
    page._export_items_to(out)
    check(os.path.isfile(out), "table export")
    setup2 = os.path.join(OUT, "SULUM_items.lpsetup.json")
    page._save_setup_to(setup2)
    page.items_table, page._item_reach = [], {}
    page._open_setup_from(setup2)
    pump(6)
    names = [p.name for p in page._batch_spec(page._batch_base(), other, "T").pois]
    check(len(page.items_table) == 4 and "Pekan Z" in names and "Kg Y" not in names,
          "the table and its reach links are saved in the set-up")
else:
    print("6. bridge/POI table (F9) - skipped (not done yet)")

# ===== stage 6, F10: auto-arrange ============================================
if hasattr(page, "_auto_arrange"):
    print("7. auto-arrange (F10)")
    while len(page.spec.pois) < 2:
        page._add_settlement()
        page.settlement_rows[-1].name.insert(0, f"Extra {len(page.settlement_rows)}")
        page.settlement_rows[-1].chainage_m.insert(0, f"{L * 0.4:.0f}")
        page._sync_spec_from_setup()
    for p in page.spec.pois:
        p.locked = p.hidden = False
        p.icon_off = p.name_off = p.note_off = (0.0, 0.0)
    page.spec.pois[0].kind = page.spec.pois[1].kind = "kampung"
    page.spec.pois[0].m = page.spec.pois[1].m = round(L * 0.4)
    page._commit("crowd", setup_changed=True)
    pump()
    n = page._auto_arrange()
    pump()
    check(n >= 1 and page.spec.pois[0].icon_off != page.spec.pois[1].icon_off, f"auto-arrange separated the crowded POIs ({n})")
    page._undo()
    pump()
    check(page.spec.pois[0].icon_off == (0.0, 0.0) and page.spec.pois[1].icon_off == (0.0, 0.0), "one Undo reverts it")
else:
    print("7. auto-arrange (F10) - skipped (not done yet)")

# ===== stage 6, F11: bridge levels ===========================================
if not page.bridge_rows:
    page._add_bridge()
    page.bridge_rows[-1].name.insert(0, "Bridge T")
    page.bridge_rows[-1].chainage_m.insert(0, f"{L * 0.5:.0f}")
if hasattr(page.bridge_rows[0], "soffit"):
    print("8. bridge soffit/deck (F11)")
    row = page.bridge_rows[0]
    top = float(page._last_df.max().max())
    row.soffit.delete(0, "end")
    row.soffit.insert(0, f"{top - 2:.2f}")
    row.deck.delete(0, "end")
    row.deck.insert(0, f"{top - 1:.2f}")
    page._plot()
    pump()
    check(page.spec.bridges[0].soffit is not None and "Bridge deck" in page._registry.series_lines,
          "soffit/deck from the Setup row are drawn as a deck block")
else:
    print("8. bridge soffit/deck (F11) - skipped (not done yet)")

# ===== stage 6, F12 + F13: freeboard and envelope lines ======================
if hasattr(page, "_add_freeboard"):
    print("9. freeboard and envelope lines (F12, F13)")
    dlg.messages.clear()
    d = page._freeboard_dialog()
    pump(2)
    d.base.set("100 ARI")
    d.offset.delete(0, "end")
    d.offset.insert(0, "abc")
    check(d.add() is False and any(m[0] == "error" for m in dlg.messages), "a non-numeric offset is refused")
    dlg.messages.clear()
    d.offset.delete(0, "end")
    d.offset.insert(0, "1.0")
    check(d.add() is True, "the freeboard dialog adds the line")
    pump()
    check("100 ARI + 1 m" in page._registry.series_lines, "freeboard line drawn")
    e = page._envelope_dialog()
    pump(2)
    e.members["2 ARI"].select()
    e.members["200 ARI"].select()
    check(e.add() is True, "the envelope dialog adds the line")
    pump()
    check("Envelope" in page._registry.series_lines, "envelope line drawn")
    page._remove_computed("Envelope")
    pump()
    check("Envelope" not in page._registry.series_lines and not page.spec.envelopes, "a computed line can be removed")
    page._undo()
    pump()
    check("Envelope" in page._registry.series_lines, "... and the removal undone")
else:
    print("9. freeboard and envelope lines (F12, F13) - skipped (not done yet)")

# ===== fixes after the first review ===================
print("10. review fixes")
import customtkinter as ctk  # noqa: E402
page.status_label.configure(text=lpp.EDIT_HINT)       # the longest status text, as at start-up
pump(4)
parts = [w for w in page.edit_bar.winfo_children() if isinstance(w, (ctk.CTkButton, ctk.CTkLabel))]
need = sum(w.winfo_reqwidth() for w in parts) + 48     # + the padding between the buttons
check(len([w for w in parts if isinstance(w, ctk.CTkButton)]) == 8 and need <= 800,
      f"the edit bar fits the 811 px it gets in a maximised 1440 px window (needs {need} px)")
m0 = page.spec.page.margins_cm
page.spec.legend.fontsize = 14
page._commit("Bigger legend text")
pump()
fig = page.plot_panel.fig
bb = page._registry.ax.get_legend().get_window_extent(fig.canvas.get_renderer())
check(page.spec.page.margins_cm != m0 and bb.y0 >= -0.5 and bb.y1 <= fig.bbox.height + 0.5,
      "a bigger legend refits the margins, so the legend stays on the page")
m1 = page.spec.page.margins_cm
p = page.spec.pois[-1]
x, y = centre(target(f"poi:{p.id}", "icon").artist)
drag(x, y, 20, 10)
check(page.spec.page.margins_cm == m1, "dragging an icon does not refit the margins")
if hasattr(page, "_import_items_from"):
    nb, npoi = len(page.spec.bridges), len(page.spec.pois)
    page._import_items_from(os.path.join(OUT, "items.csv"))
    pump()
    check((len(page.spec.bridges), len(page.spec.pois)) == (nb, npoi), "importing the same table again replaces its rows")
    page._undo()
    pump()
    check(len(page.items_table) == 4 and (len(page.spec.bridges), len(page.spec.pois)) == (nb, npoi),
          "Undo after an import keeps the table and the Setup rows in step")
    out = os.path.join(OUT, "items_roundtrip.csv")
    page._export_items_to(out)
    import pandas as pd  # noqa: E402
    t = pd.read_csv(out)
    check(other in set(t["Reach"].dropna()) and "Pekan Z" in set(t["Name"]) and "SULUM" in set(t["Reach"].dropna()),
          "the exported table keeps the rows for other reaches")

app.destroy()
print("FAILS:", FAILS)
sys.stdout.flush()
os._exit(1 if FAILS else 0)
