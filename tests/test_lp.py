"""Longitudinal Profile: template mode + symbols, headless (lp_core, Agg) and through the real page."""
import os
import shutil
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import testkit as rt  # noqa: E402
import matplotlib  # noqa: E402
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.offsetbox import AnnotationBbox  # noqa: E402

DATA = r"D:\path\to\test_model\1D"
OUT = os.path.join(rt.HERE, "out", "lp")
shutil.rmtree(OUT, ignore_errors=True)
os.makedirs(OUT)
LABELS = {"Q2.res11": "2 ARI", "Q5.res11": "5 ARI", "Q10.res11": "10 ARI", "Q20.res11": "20 ARI",
          "Q50.res11": "50 ARI", "Q100.res11": "100 ARI", "Q200.res11": "200 ARI",
          "Q100CCF.res11": "100 ARI + CCF", "Q200CCF.res11": "200 ARI + CCF"}
FAILS = []


def check(cond, msg):
    print(("  ok   " if cond else "  FAIL ") + msg)
    if not cond:
        FAILS.append(msg)


def icons(ax):
    return [a for a in ax.artists if isinstance(a, AnnotationBbox)]


from utils.loaders import load_file  # noqa: E402
import lp_core  # noqa: E402
from utils import lp_symbols  # noqa: E402

print("1. symbols + styles")
check(not lp_symbols.missing_icons(), "all four icon PNGs present")
check(all(lp_symbols.get_icon(k) is not None and lp_symbols.get_icon(k).shape[2] == 4 for k in lp_symbols.ICON_FILES),
      "icons load as RGBA arrays")
check(lp_symbols.icon_kind("poi") == "kampung" and lp_symbols.icon_kind("zzz") == "kampung", "poi -> kampung icon")
check(lp_core.canon("2 ARI") == "2 ari" and lp_core.canon("Normal Flow") == "normal water level"
      and lp_core.canon("Dry Weather Flow") == "dry weather flow", "2 ARI / Normal Flow / Dry Weather Flow have own styles")
check(lp_core.excel_style_for("2 ARI")["dash"] == "round_dot", "excel dash for 2 ARI")

print("2. headless lp_core")
res = {lab: load_file(os.path.join(DATA, f)) for f, lab in LABELS.items()}
xns = load_file(os.path.join(DATA, "XSecIRBMSgMelaka_Final.xns11"))
check(not any(fd.get("error") for fd in list(res.values()) + [xns]), "test files load")
df = lp_core.build_profile_table(res, "SULUM", xns)
print(df.shape, list(df.columns))
check(not df.empty and "100 ARI + CCF" in df.columns and "River Bed Level" in df.columns, "profile table built")
mid = float(df.index.max())
bridges = [{"name": "Bridge A", "m": mid * 0.3}, {"name": "Bridge B", "m": mid * 0.7}]
sett = [{"name": "Kg Sulum", "m": mid * 0.2, "type": "kampung", "note": "5 houses"},
        {"name": "Pekan", "m": mid * 0.5, "type": "town", "note": ""},
        {"name": "Jln Utama", "m": mid * 0.8, "type": "road", "note": "FL 12.3"},
        {"name": "Old", "m": mid * 0.9, "type": "poi", "note": ""}]
refs = [{"kind": "h", "value": float(df["100 ARI"].max()), "label": "Design level"},
        {"kind": "v", "value": mid * 0.5, "label": "Confluence"}]
for tmpl in (False, True):
    fig = plt.Figure(figsize=(11, 6), dpi=110)
    ax = fig.add_subplot(111)
    lp_core.plot_profile(ax, df, "SULUM test", bridges, sett, template=tmpl, show_chainage_labels=tmpl,
                         ref_lines=refs)
    fig.savefig(os.path.join(OUT, f"core_{'template' if tmpl else 'plain'}.png"), bbox_inches="tight")
    n_icons = len(icons(ax))
    leg = [t.get_text() for t in ax.get_legend().get_texts()]
    check(len(ax.get_lines()) >= len(df.columns), f"template={tmpl}: lines drawn ({len(ax.get_lines())})")
    check(len(leg) == len(df.columns), f"template={tmpl}: legend entries {len(leg)}")
    check(n_icons == (6 if tmpl else 0), f"template={tmpl}: icon count {n_icons}")
    if tmpl:
        y0, y1 = ax.get_ylim()
        check(y1 > float(df.max().max()) * 1.2, "template: headroom above the lines for the icon band")
for pos in ("right", "top", "hidden"):
    fig = plt.Figure()
    ax = fig.add_subplot(111)
    lp_core.plot_profile(ax, df, "t", [], [], legend_pos=pos)
    check((ax.get_legend() is None) == (pos == "hidden"), f"legend_pos={pos}")
fig = plt.Figure()
ax = fig.add_subplot(111)
lp_core.plot_profile(ax, df.iloc[:0], "empty", bridges, sett, template=True)
check(True, "empty table does not raise")
# multi-reach path
dfp, bnd = lp_core.build_multi_reach_profile_table(res, ["SULUM", "SM"], xns)
fig = plt.Figure()
ax = fig.add_subplot(111)
lp_core.plot_profile(ax, dfp, "path", bridges, sett, reach_boundaries=bnd, template=True)
check(len(ax.get_lines()) > 0, "path mode + template draws")

print("3. real page")
ns = rt.app_namespace()
app = ns["MikeAnalyzerApp"]()
app.update()
app.lower()
import pages.longitudinal_profile as lpp  # noqa: E402
dlg = rt.DialogRecorder().install(lpp)
rt.load_files(app, [os.path.join(DATA, f) for f in LABELS] + [os.path.join(DATA, "XSecIRBMSgMelaka_Final.xns11")])
app.show_page("Longitudinal Profile")
page = app.pages["Longitudinal Profile"]
app.update()
check(bool(page.template_mode.get()), "template mode on by default")
page.reach_menu.set("SULUM")
page.xns_menu.set("XSecIRBMSgMelaka_Final.xns11")
for row in page.scenario_rows:
    row.label_menu.set(LABELS[row.file_name])
page._add_bridge()
page.bridge_rows[0].name.insert(0, "Bridge A")
page.bridge_rows[0].chainage_m.insert(0, f"{mid * 0.3:.0f}")
for name, f, typ, note in (("Kg Sulum", 0.2, "kampung", "5 houses"), ("Pekan", 0.5, "town", ""),
                           ("Jln Utama", 0.8, "road", "")):
    page._add_settlement()
    r = page.settlement_rows[-1]
    r.name.insert(0, name)
    r.chainage_m.insert(0, f"{mid * f:.0f}")
    r.type_menu.set(typ)
    r.note.insert(0, note)
page.href_text.insert("1.0", f"{float(df['100 ARI'].max()):.2f}, Design level")
page.vref_text.insert("1.0", f"{mid * 0.5:.0f}, Confluence")
check(list(page.settlement_rows[0].type_menu.cget("values")) == ["town", "kampung", "road", "poi"], "POI type menu")

page._plot()
app.update()
ax = page.plot_panel.fig.axes[0]
check(not dlg.messages, f"no dialogs: {dlg.messages}")
check(len(icons(ax)) == 4, f"page template: 4 icons ({len(icons(ax))})")
check(len(ax.get_legend().get_texts()) >= 9, "page template: legend has all series")
rt.screenshot(page.plot_panel, os.path.join(OUT, "page_template.png"))
page.plot_panel.fig.savefig(os.path.join(OUT, "page_template_fig.png"), dpi=110, bbox_inches="tight")

page.template_mode.deselect()
page.chainage_labels.select()
page.legend_menu.set("right")
page._plot()
app.update()
ax = page.plot_panel.fig.axes[0]
check(len(icons(ax)) == 0, "page plain: no icons")
check(any(t.get_rotation() == 90 and t.get_text().isdigit() for t in ax.texts), "chainage labels drawn")
page.plot_panel.fig.savefig(os.path.join(OUT, "page_plain_fig.png"), dpi=110, bbox_inches="tight")

# batch (template on) writes PNG + xlsx per reach
page.template_mode.select()
page.chainage_labels.deselect()
page.legend_menu.set("bottom")
dlg.next_dir = os.path.join(OUT, "batch")
page.batch_annotate.select()
page._batch_process()
app.update()
pngs = os.listdir(os.path.join(OUT, "batch", "plots")) if os.path.isdir(os.path.join(OUT, "batch", "plots")) else []
check(len(pngs) >= 10, f"batch wrote {len(pngs)} PNGs")

print("4. every page builds")
for name, _i, _m, _c in ns["NAV"]:
    app.show_page(name)
    app.update()
    check(name in app.pages, f"page builds: {name}")
app.destroy()
print("FAILS:", FAILS)
sys.stdout.flush()
os._exit(1 if FAILS else 0)   # skip interpreter shutdown: pythonnet + Tk can crash there
