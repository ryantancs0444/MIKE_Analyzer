"""LP renderer (lp_render.py): default look, user offsets, hidden/locked items, band split, legend
presets, series styles, F11-F13 series, text options, page layout and export sizes.
Headless, synthetic data - no MIKE files needed."""
import os
import re
import shutil
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import testkit as rt  # noqa: E402,F401  (puts mike_ctk on sys.path)
import matplotlib  # noqa: E402
matplotlib.use("Agg")
import numpy as np  # noqa: E402
from matplotlib.offsetbox import AnnotationBbox  # noqa: E402
from PIL import Image  # noqa: E402

import lp_core  # noqa: E402
import lp_render as R  # noqa: E402
import lp_spec as S  # noqa: E402
from lp_testdata import BOUNDARIES, BRIDGES, REF_LINES, SETTLEMENTS, make_df  # noqa: E402

FAILS = []
DF = make_df()
TMP = tempfile.mkdtemp(prefix="lp_render_")


def check(cond, msg):
    print(("  ok   " if cond else "  FAIL ") + msg)
    if not cond:
        FAILS.append(msg)


def base_spec(**kw):
    kw.setdefault("template", True)
    return S.spec_from_legacy("Render test", BRIDGES, SETTLEMENTS, ref_lines=REF_LINES, **kw)


def render(spec, df=None, boundaries=None):
    fig, reg = R.render_page_figure(DF if df is None else df, spec, boundaries, dpi=100)
    fig.canvas.draw()
    return fig, fig.axes[0], reg


def icons(ax):
    return [a for a in ax.artists if isinstance(a, AnnotationBbox) and a.get_gid() != "symbol-key"]


def ext(artist):
    """Window extent; for an icon, the image box only (get_window_extent would add the leader line)."""
    renderer = artist.figure.canvas.get_renderer()
    if isinstance(artist, AnnotationBbox):
        artist.update_positions(renderer)
        return artist.offsetbox.get_window_extent(renderer)
    return artist.get_window_extent(renderer)


def lines(ax):
    return {ln.get_label(): ln for ln in ax.get_lines() if not ln.get_label().startswith("_")}


try:
    print("1. default look (empty spec = the pre-upgrade reporting template)")
    spec = base_spec()
    fig, ax, reg = render(spec)
    ls = lines(ax)
    check(ls["100 ARI"].get_color() == "#FFC000" and ls["100 ARI"].get_linewidth() == 1.8, "100 ARI colour/width")
    check(ls["2 ARI"].get_linestyle() == ":" and ls["River Bed Level"].get_linewidth() == 3.0, "2 ARI dotted, bed 3.0")
    leg = [t.get_text() for t in ax.get_legend().get_texts()]
    check(leg[0] == "2 ARI" and leg[-1] == "River Bed Level" and len(leg) == 12, "legend in design-standard order")
    check(len(icons(ax)) == 6, "6 icons: 2 bridges + 4 POIs")
    check({"title", "axes", "legend", "page"} <= set(reg.items), "registry lists title/axes/legend/page")
    check(sum(i.startswith("poi:") for i in reg.items) == 4 and sum(i.startswith("bridge:") for i in reg.items) == 2,
          "registry lists every POI and bridge")
    y0, y1 = ax.get_ylim()
    check((float(DF.max().max()) - y0) / (y1 - y0) < 0.41, "lines stay in the lower 40% (icon band above)")
    check(ax.get_title() == "Render test" and ax.get_ylabel() == "Water Level (mRL)", "title and axis titles")

    print("2. icons are tied to chainage (x) and the band (y)")
    kg = spec.pois[0]
    icon = next(a for a in icons(ax) if abs(a.xy[0] - kg.m) < 1e-9)
    frac0 = ax.transAxes.inverted().transform(ext(icon).p0)[1]
    ax.set_ylim(y0, y0 + (y1 - y0) * 0.5)
    fig.canvas.draw()
    frac1 = ax.transAxes.inverted().transform(ext(icon).p0)[1]
    check(abs(frac0 - frac1) < 1e-3, "zooming the levels keeps icons in their lane")
    ax.set_xlim(2000, 3500)
    fig.canvas.draw()
    renderer = fig.canvas.get_renderer()
    check(not icon._check_xy(renderer), "an icon outside the zoomed chainage range is not drawn")

    print("3. user offsets move items; anchors stay")
    fig, ax, reg = render(spec)
    icon0 = ext(next(a for a in icons(ax) if abs(a.xy[0] - kg.m) < 1e-9))
    s2 = S.clone(spec)
    s2.pois[0].icon_off = (40.0, 25.0)
    fig2, ax2, reg2 = render(s2)
    ic2 = next(a for a in icons(ax2) if abs(a.xy[0] - kg.m) < 1e-9)
    e2 = ext(ic2)
    k = 100 / 72.0
    check(abs((e2.x0 - icon0.x0) - 40 * k) < 1.0 and abs((e2.y0 - icon0.y0) - 25 * k) < 1.0, "icon moved by its offset in points")
    check(ic2.arrow_patch.get_visible() and not next(a for a in icons(ax) if abs(a.xy[0] - kg.m) < 1e-9).arrow_patch.get_visible(),
          "leader line only once moved")
    name_t = next(t for t in reg2.targets if t.item_id == f"poi:{kg.id}" and t.part == "name")
    name_0 = next(t for t in reg.targets if t.item_id == f"poi:{kg.id}" and t.part == "name")
    check(abs(ext(name_t.artist).x0 - ext(name_0.artist).x0) < 0.5, "name label not moved by the icon offset alone")
    check(abs(ic2.xy[0] - kg.m) < 1e-9, "the anchor (true chainage) is unchanged")

    print("4. hidden and locked")
    s3 = S.clone(spec)
    s3.pois[1].hidden = True
    s3.bridges[0].locked = True
    fig3, ax3, reg3 = render(s3)
    check(len(icons(ax3)) == 5, "hidden POI not drawn")
    check("hidden" in reg3.items[f"poi:{s3.pois[1].id}"], "hidden POI still listed for the element list")
    check(all(t.locked for t in reg3.targets_for(f"bridge:{s3.bridges[0].id}")), "locked bridge: every part locked")

    print("5. band split and icon size")
    s4 = S.clone(spec)
    s4.display.lines_top = 0.6
    s4.display.icon_scale = 0.5
    fig4, ax4, reg4 = render(s4)
    a, b = ax4.get_ylim()
    check(abs((float(DF.max().max()) - a) / (b - a) - 0.6) < 0.01, "lines use 60% of the height")
    ic4 = next(x for x in icons(ax4) if abs(x.xy[0] - kg.m) < 1e-9)
    check(abs(ic4.xy[1] - (0.6 + (0.47 - 0.4) / 0.6 * 0.4)) < 1e-6, "kampung lane moved into the smaller band")
    check(abs(ext(ic4).height - icon0.height * 0.5) < 1.5, "icon_scale 0.5 halves the icon")

    print("6. legend presets")
    for pos in ("bottom", "right", "top", "inside", "hidden", "custom"):
        s5 = S.clone(spec)
        s5.legend.position = pos
        if pos == "custom":
            s5.legend.loc_axes = (0.05, 0.6)
        fig5, ax5, reg5 = render(s5)
        lg = ax5.get_legend()
        axb = ax5.get_window_extent()
        if pos == "hidden":
            check(lg is None and "legend" in reg5.items, "hidden: no legend, still listed")
            continue
        lb = ext(lg)
        if pos == "bottom":
            xl = ext(ax5.xaxis.label)
            check(lb.y1 < xl.y0 and abs((lb.x0 + lb.x1) / 2 - (axb.x0 + axb.x1) / 2) < 2, "bottom: centred under the x title")
        elif pos == "right":
            check(lb.x0 > axb.x1, "right: outside the axes on the right")
        elif pos == "top":
            check(lb.y0 >= axb.y1 - 1, "top: above the axes")
        elif pos == "inside":
            check(axb.contains(lb.x0 + 1, lb.y0 + 1) and axb.contains(lb.x1 - 1, lb.y1 - 1), "inside: within the axes")
        else:
            fx, fy = ax5.transAxes.inverted().transform((lb.x0, lb.y0))
            check(abs(fx - 0.05) < 0.01 and abs(fy - 0.6) < 0.01, "custom: lower-left corner at loc_axes")
    s6 = S.clone(spec)
    s6.legend.order = ["River Bed Level", "100 ARI"]
    s6.series["100 ARI"] = S.SeriesStyle(label="Q100")
    s6.series["2 ARI"] = S.SeriesStyle(in_legend=False)
    fig6, ax6, _ = render(s6)
    leg6 = [t.get_text() for t in ax6.get_legend().get_texts()]
    check(leg6[:2] == ["River Bed Level", "Q100"] and "2 ARI" not in leg6, "legend order, renamed entry, entry left out")

    print("7. series styles from the spec")
    s7 = S.clone(spec)
    s7.series["100 ARI"] = S.SeriesStyle(color="#C00000", linestyle="dashed", linewidth=2.5, marker="square")
    s7.series["5 ARI"] = S.SeriesStyle(visible=False)
    fig7, ax7, _ = render(s7)
    l7 = lines(ax7)
    check(l7["100 ARI"].get_color() == "#C00000" and l7["100 ARI"].get_linestyle() == "--"
          and l7["100 ARI"].get_linewidth() == 2.5 and l7["100 ARI"].get_marker() == "s", "colour/type/width/marker")
    check(not l7["5 ARI"].get_visible() and "5 ARI" not in [t.get_text() for t in ax7.get_legend().get_texts()],
          "hidden series: not drawn, not in the legend")

    print("8. freeboard (F12), envelope (F13), structure levels (F11)")
    s8 = S.clone(spec)
    s8.freeboard.append(S.FreeboardLine(base="100 ARI", offset_m=1.0))
    s8.envelopes.append(S.Envelope(label="Envelope", members=["2 ARI", "200 ARI + CCF"]))
    s8.bridges[0].soffit, s8.bridges[0].deck = 20.0, 22.0
    fig8, ax8, reg8 = render(s8)
    l8 = lines(ax8)
    fb = l8.get("100 ARI + 1 m")
    check(fb is not None and np.allclose(fb.get_ydata(), DF["100 ARI"] + 1.0), "freeboard line = 100 ARI + 1 m")
    env = l8.get("Envelope")
    check(env is not None and np.allclose(env.get_ydata(), DF[["2 ARI", "200 ARI + CCF"]].max(axis=1)), "envelope = max of members")
    deck = l8.get(R.DECK_KEY)
    check(deck is not None and list(deck.get_ydata()) == [20.0, 22.0] and list(deck.get_xdata()) == [1800.0, 1800.0],
          "bridge deck block from soffit to deck")
    check(R.DECK_KEY in [t.get_text() for t in ax8.get_legend().get_texts()], "deck block in the legend")
    s8.bridges[1].soffit = 21.0
    _f, ax8b, _r = render(s8)
    check(len([ln for ln in ax8b.get_lines() if ln.get_label() == R.DECK_KEY]) == 1, "only one legend entry for decks")

    print("9. text options, ticks")
    s9 = S.clone(spec)
    s9.display.font_family = "DejaVu Serif"
    s9.yaxis.title.text = "Water Level (m LSD)"
    s9.xaxis.thousands = True
    s9.xaxis.tick_step = 500
    s9.yaxis.decimals = 1
    fig9, ax9, _ = render(s9)
    check(ax9.title.get_fontfamily() == ["DejaVu Serif"], "one font family for every text")
    check(ax9.get_ylabel() == "Water Level (m LSD)", "axis title text")
    xt = [t.get_text() for t in ax9.get_xticklabels()]
    check("1,000" in xt and "1,500" in xt, f"x tick every 500 m with 1,000 separators ({xt[:4]}...)")
    check(all(re.fullmatch(r"-?\d+\.\d", t.get_text()) for t in ax9.get_yticklabels() if t.get_text()), "y ticks with 1 decimal")
    s9.xaxis.tick_step = 0.001
    _f, ax9b, _r = render(s9)
    check(len(ax9b.get_xticks()) < 50, "an absurd tick step is ignored instead of hanging")

    print("10. page layout and export")
    s10 = base_spec()
    f1, a1, _ = render(s10)
    m1 = s10.page.margins_cm
    check(m1 is not None and all(v > 0 for v in m1), f"margins fitted and stored in cm {m1}")
    s10.legend.position, s10.legend.loc_axes = "custom", (0.6, 1.02)
    f2, a2, _ = render(s10)
    check(np.allclose(a1.get_position().bounds, a2.get_position().bounds), "stored margins: moving the legend does not move the plot")
    png = os.path.join(TMP, "p.png")
    R.export_figure(DF, s10, png, dpi=300, fmt="png")
    with Image.open(png) as im:
        size, dpi = im.size, im.info.get("dpi", (0, 0))
    check(size == (int(24.5 / 2.54 * 300), int(13.0 / 2.54 * 300)), f"PNG is 24.5 x 13.0 cm at 300 dpi {size}")
    check(round(dpi[0]) == 300, "PNG carries 300 dpi, so Word inserts it at 24.5 cm")
    pdf = os.path.join(TMP, "p.pdf")
    R.export_figure(DF, s10, pdf, fmt="pdf")
    box = re.search(rb"/MediaBox\s*\[\s*0\s+0\s+([\d.]+)\s+([\d.]+)", open(pdf, "rb").read())
    check(box is not None and abs(float(box.group(1)) - 24.5 / 2.54 * 72) < 0.1
          and abs(float(box.group(2)) - 13.0 / 2.54 * 72) < 0.1, "PDF page is 24.5 x 13.0 cm")
    svg = os.path.join(TMP, "p.svg")
    R.export_figure(DF, s10, svg, fmt="svg")
    svg_text = open(svg, encoding="utf-8").read()
    check('id="series-100_ARI"' in svg_text and 'id="legend"' in svg_text, "SVG groups named after the items")
    s10.page.transparent = True
    tpng = os.path.join(TMP, "t.png")
    R.export_figure(DF, s10, tpng, dpi=100)
    with Image.open(tpng) as im:
        check(im.mode == "RGBA" and im.getpixel((1, 1))[3] == 0, "transparent background")
    s11 = base_spec()
    s11.page.width_cm, s11.page.height_cm = S.PAGE_PRESETS["a3_landscape_full"][1:]
    a3 = os.path.join(TMP, "a3.png")
    R.export_figure(DF, s11, a3, dpi=150, reach_boundaries=BOUNDARIES)
    with Image.open(a3) as im:
        check(im.size == (int(36.9 / 2.54 * 150), int(24.6 / 2.54 * 150)), "A3 preset size, path mode")

    print("11. edge cases")
    try:
        render(base_spec(), df=DF.iloc[:0])
        render(base_spec(template=False, show_chainage_labels=True))
        ok = True
    except Exception as e:  # noqa: BLE001
        ok = False
        print("   ", type(e).__name__, e)
    check(ok, "empty table and plain mode + chainage labels draw without errors")

    print("12. old entry points")
    import matplotlib.pyplot as plt
    fig12 = plt.Figure()
    reg12 = lp_core.plot_profile(fig12.add_subplot(111), DF, "t", BRIDGES, SETTLEMENTS, template=True)
    check(isinstance(reg12, R.Registry), "lp_core.plot_profile() still works and returns the Registry")
    check(lp_core.excel_style_for("2 ARI")["dash"] == "round_dot", "excel_style_for() without a spec: unchanged")
    s12 = S.LPSpec()
    s12.series["2 ARI"] = S.SeriesStyle(linestyle="dashed", color="#123456", linewidth=3.0)
    check(lp_core.excel_style_for("2 ARI", s12) == {"color": "#123456", "dash": "dash", "width": 3.0}, "excel_style_for() with a spec")
    check(lp_core.excel_style_for("100 ARI + CCF", S.LPSpec())["dash"] == "long_dash_dot_dot", "default dash with a spec")
    s12.envelopes.append(S.Envelope(label="Env", members=["2 ARI"]))
    _df, computed = R.with_computed_series(DF, s12)
    check(lp_core.excel_style_for("Env", s12, computed) == {"color": "#000000", "dash": "dash_dot", "width": 2.0},
          "excel_style_for() for an envelope")
finally:
    shutil.rmtree(TMP, ignore_errors=True)

print("FAILS:", FAILS)
sys.exit(1 if FAILS else 0)
