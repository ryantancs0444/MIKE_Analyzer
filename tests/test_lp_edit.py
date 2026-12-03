"""Format-panel logic (lp_edit.py): fields table, parsing, get/apply for every kind of item,
legend entries, resets. Headless and fast."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import testkit as rt  # noqa: E402,F401  (puts mike_ctk on sys.path)
import matplotlib  # noqa: E402
matplotlib.use("Agg")

import lp_edit as E  # noqa: E402
import lp_render as R  # noqa: E402
import lp_spec as S  # noqa: E402
from lp_testdata import BRIDGES, REF_LINES, SETTLEMENTS, make_df  # noqa: E402

FAILS = []
DF = make_df()


def check(cond, msg):
    print(("  ok   " if cond else "  FAIL ") + msg)
    if not cond:
        FAILS.append(msg)


def raises(fn, *args):
    try:
        fn(*args)
    except ValueError:
        return True
    return False


spec = S.spec_from_legacy("Edit", BRIDGES, SETTLEMENTS, ref_lines=REF_LINES, template=True)
fig, reg = R.render_page_figure(DF, spec, None, dpi=100)
poi, bridge, ref = spec.pois[0], spec.bridges[0], spec.ref_lines[0]
P, B, F = f"poi:{poi.id}", f"bridge:{bridge.id}", f"ref:{ref.id}"

print("1. fields table")
kinds = {E.item_kind(i)[0] for i in reg.items}
check(kinds <= set(E.FIELDS), f"every item kind drawn has fields ({sorted(kinds)})")
check(all(f[2] in E.FIELD_TYPES and (f[2] != "choice" or len(f) == 4) for fs in E.FIELDS.values() for f in fs),
      "every field has a known type; choices have a list")
for kind, fields in E.FIELDS.items():
    sample = {"title": "title", "axes": "axes", "legend": "legend", "series": "series:100 ARI", "poi": P,
              "bridge": B, "ref": F, "chainage": "chainage:1200.0", "symbolkey": "symbolkey", "page": "page"}[kind]
    ok = True
    for f in fields:
        try:
            E.get_value(spec, sample, f[0])
        except Exception as e:  # noqa: BLE001
            ok = False
            print("    ", kind, f[0], type(e).__name__, e)
    check(ok, f"get_value works for every {kind} field")

print("2. parsing")
check(E.parse_field("number", " 1,250.5 ") == 1250.5 and E.parse_field("number", "") is None, "numbers, blank = automatic")
check(E.parse_field("int", "3") == 3 and E.parse_field("percent", "55%") == 0.55, "int and percent")
check(E.parse_field("offset", "12, -3.5") == (12.0, -3.5) and E.parse_field("margins", "1,0.5,1.4,2.4") == (1.0, 0.5, 1.4, 2.4),
      "offsets and margins")
check(E.parse_field("color", "#c00000") == "#C00000", "colours")
check(raises(E.parse_field, "offset", "12") and raises(E.parse_field, "color", "red") and raises(E.parse_field, "number", "x"),
      "bad text -> ValueError")
check(E.format_value("percent", 0.4) == "40" and E.format_value("offset", (1.0, -2.5)) == "1, -2.5"
      and E.format_value("number", None) == "", "values back to text")

print("3. apply_edit")
E.apply_edit(spec, "title", "size", 16.0)
E.apply_edit(spec, "axes", "y_title", "Water Level (m LSD)")
E.apply_edit(spec, "axes", "grid_minor", False)
E.apply_edit(spec, "axes", "x_step", 500.0)
check(spec.title.size == 16.0 and spec.yaxis.title.text == "Water Level (m LSD)", "title and axis title")
check(spec.xaxis.grid_minor is False and spec.yaxis.grid_minor is False and spec.xaxis.tick_step == 500.0, "grid and ticks")
E.apply_edit(spec, "series:100 ARI", "color", "#C00000")
E.apply_edit(spec, "series:100 ARI", "linestyle", "dashed")
check(spec.series["100 ARI"].color == "#C00000" and spec.series["100 ARI"].linestyle == "dashed", "series style")
E.apply_edit(spec, P, "m", 1250.0)
E.apply_edit(spec, P, "icon_off", (10, 20))
E.apply_edit(spec, P, "kind", "road")
check(poi.m == 1250.0 and poi.icon_off == (10.0, 20.0) and poi.kind == "road", "POI chainage, offset, type")
E.apply_edit(spec, B, "soffit", 21.5)
check(bridge.soffit == 21.5, "bridge soffit")
E.apply_edit(spec, F, "label", "Bund level")
check(ref.label == "Bund level" and ref.id == "h:25:Bund level", "reference line label changes its id")
F = f"ref:{ref.id}"
E.apply_edit(spec, "chainage:2400.0", "hidden", True)
check(spec.chainage_labels["2400.0"].hidden, "chainage label hidden")
E.apply_edit(spec, "legend", "position", "custom")
check(spec.legend.loc_axes is not None, "custom legend position gets a starting place")
E.apply_edit(spec, "legend", "position", "right")
check(spec.legend.position == "right" and spec.legend.loc_axes is None, "preset clears the custom place")
E.apply_edit(spec, "page", "preset", "a3_landscape_full")
check((spec.page.width_cm, spec.page.height_cm) == (36.9, 24.6) and spec.page.margins_cm is None, "page preset")
E.apply_edit(spec, "page", "width_cm", 20.0)
check(spec.page.preset == "custom", "typing a size makes the page custom")
E.apply_edit(spec, "page", "margins_cm", (1.5, 0.5, 1.5, 2.5))
check(spec.page.margins_mode == "fixed", "typed margins are fixed margins")
E.apply_edit(spec, "page", "lines_top", 0.55)
E.apply_edit(spec, "page", "font_family", "Arial")
E.apply_edit(spec, "page", "dpi", "600")
check(spec.display.lines_top == 0.55 and spec.display.font_family == "Arial" and spec.export.dpi == 600, "display and export")
E.apply_edit(spec, "page", "font_family", "(default)")
check(spec.display.font_family is None, "(default) font clears the override")
check(raises(E.apply_edit, spec, "series:100 ARI", "linestyle", "wavy"), "a choice outside the list is refused")
check(raises(E.apply_edit, spec, "page", "lines_top", 0.05) and raises(E.apply_edit, spec, "page", "width_cm", 1.0),
      "out-of-range values are refused")
check(raises(E.apply_edit, spec, P, "m", None) and raises(E.apply_edit, spec, "series:5 ARI", "linewidth", 0),
      "blank chainage / zero width refused")
check(raises(E.apply_edit, spec, "poi:nothere", "name", "x") and raises(E.apply_edit, spec, "title", "nonsense", 1),
      "unknown item or field refused")

print("4. legend entries")
fig, reg = R.render_page_figure(DF, spec, None, dpi=100)
entries = E.legend_entries(spec, reg)
check(entries[0][0] == "2 ARI" and len(entries) == len(reg.series_lines), "entries in legend order")
E.set_legend_entry(spec, "100 ARI", label="Q100 (existing)", shown=True)
E.set_legend_entry(spec, "2 ARI", shown=False)
E.move_legend_entry(spec, reg, "River Bed Level", -100)
entries = E.legend_entries(spec, reg)
check(entries[0][0] == "River Bed Level", "move to the top")
check(("100 ARI", "Q100 (existing)", True) in entries and ("2 ARI", "2 ARI", False) in entries, "rename / hide entries")
fig, reg = R.render_page_figure(DF, spec, None, dpi=100)
leg = [t.get_text() for t in reg.ax.get_legend().get_texts()]
check(leg[0] == "River Bed Level" and "Q100 (existing)" in leg and "2 ARI" not in leg, "the drawn legend follows")

print("5. resets")
E.apply_edit(spec, F, "label_off", (5, 5))
spec.legend.position, spec.legend.loc_axes = "custom", (0.3, 0.3)
E.reset_item(spec, P)
check(poi.icon_off == (0.0, 0.0) and poi.m == 1250.0, "reset item: position only")
E.reset_layout(spec)
check(spec.ref_lines[0].label_off == (0.0, 0.0) and spec.legend.position == "bottom", "reset layout")
E.reset_styles(spec)
check(spec.series == {} and spec.title.size is None and spec.title.text == "Edit" and spec.yaxis.title.text is None,
      "reset styles: back to the template, title text kept")
check(len(spec.pois) == 4 and spec.page.width_cm == 20.0, "reset styles keeps POIs and the page")

print("FAILS:", FAILS)
sys.exit(1 if FAILS else 0)
