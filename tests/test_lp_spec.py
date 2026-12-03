"""LP spec, files and undo (lp_spec.py, lp_files.py): JSON round trip, tolerant loading, legacy
arguments, style templates, undo/redo, set-up and template files. Headless and fast."""
import json
import os
import shutil
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import testkit as rt  # noqa: E402,F401  (puts mike_ctk on sys.path)

import lp_files as F  # noqa: E402
import lp_spec as S  # noqa: E402

FAILS = []


def check(cond, msg):
    print(("  ok   " if cond else "  FAIL ") + msg)
    if not cond:
        FAILS.append(msg)


print("1. defaults")
spec = S.LPSpec()
check(spec.display.mode == "template" and spec.legend.position == "bottom", "template mode, legend at the bottom")
check((spec.page.width_cm, spec.page.height_cm, spec.export.dpi) == (24.5, 13.0, 300), "report page 24.5 x 13.0 cm, 300 dpi")
check(S.PAGE_PRESETS["report_a4_landscape"][1:] == (24.5, 13.0), "report preset size")

print("2. JSON round trip")
spec.title.text = "T"
spec.series["100 ARI"] = S.SeriesStyle(label="Q100", color="#C00000", linestyle="dashed", linewidth=2.2)
spec.pois.append(S.Poi(name="Kg A", m=950.0, kind="kampung", icon_off=(12.5, 30.0)))
spec.bridges.append(S.Bridge(name="B1", m=1500.0, soffit=12.3))
spec.ref_lines.append(S.RefLine(id=S.ref_line_id("h", 25, "Design"), kind="h", value=25.0, label="Design"))
spec.chainage_labels["2400.0"] = S.LabelOverride(off=(0.0, 8.0), hidden=True)
spec.legend.position, spec.legend.loc_axes = "custom", (0.1, 0.2)
spec.legend.order = ["100 ARI", "River Bed Level"]
spec.freeboard.append(S.FreeboardLine(base="100 ARI", offset_m=1.0))
spec.envelopes.append(S.Envelope(label="Env", members=["2 ARI", "5 ARI"]))
text = json.dumps(S.spec_to_dict(spec))
back = S.spec_from_dict(json.loads(text))
check(json.dumps(S.spec_to_dict(back)) == text, "spec -> JSON -> spec is lossless")
check(isinstance(back.pois[0], S.Poi) and back.pois[0].icon_off == (12.5, 30.0), "POIs come back as objects, offsets as tuples")
check(isinstance(back.series["100 ARI"], S.SeriesStyle) and back.series["100 ARI"].linestyle == "dashed", "series styles")
check(back.chainage_labels["2400.0"].hidden is True and back.legend.loc_axes == (0.1, 0.2), "label overrides, legend position")
check(S.ref_line_id("h", 25, "Design") == "h:25:Design" and S.chainage_key(2400) == "2400.0", "ids and keys")

print("3. tolerant loading")
d2 = json.loads(text)
d2["future_key"] = 1
d2["pois"][0]["future"] = "x"
del d2["legend"]["frame"]
d2["display"]["lines_top"] = "bad"
d2["pois"][0]["locked"] = "yes"
b2 = S.spec_from_dict(d2)
check(b2.legend.frame is True and b2.display.lines_top == 0.40, "missing or unusable values take the default")
check(b2.pois[0].name == "Kg A" and b2.pois[0].locked is False, "unknown keys ignored; a non-boolean flag is not trusted")
check(S.spec_from_dict(None).page.width_cm == 24.5 and S.spec_from_dict({"version": 99}).version == 99, "empty / newer files load")
c = S.clone(spec)
c.pois[0].name = "changed"
check(spec.pois[0].name == "Kg A", "clone() is independent of the original")

print("4. legacy plot_profile() arguments")
leg = S.spec_from_legacy("Title", [{"name": "B", "m": 10}], [{"name": "P", "m": 20, "type": "road", "note": "n"}],
                         template=True, show_chainage_labels=True,
                         ref_lines=[{"kind": "v", "value": 5, "label": "x"}, {"kind": "h", "value": "bad"}],
                         legend_pos="right", ylim=(1, 2))
check(leg.title.text == "Title" and leg.display.mode == "template" and leg.display.show_chainage_labels, "title and display flags")
check(leg.bridges[0].m == 10.0 and leg.pois[0].kind == "road" and leg.pois[0].note == "n", "bridges and POIs")
check(len(leg.ref_lines) == 1 and leg.ref_lines[0].id == "v:5:x", "reference lines (a bad value is skipped)")
check(leg.legend.position == "right" and (leg.yaxis.vmin, leg.yaxis.vmax) == (1.0, 2.0), "legend position, ylim")
check(S.spec_from_legacy(legend_pos="nonsense").legend.position == "bottom", "unknown legend position -> bottom")

print("5. style templates")
t = S.extract_template(spec, "House")
check(t["kind"] == S.TEMPLATE_KIND and set(t["parts"]) == set(S.TEMPLATE_PARTS), "a template has every part")
check("Kg A" not in json.dumps(t) and '"T"' not in json.dumps(t), "no POIs, bridges or title text in a template")
target = S.LPSpec()
target.pois.append(S.Poi(name="Keep", m=1.0))
target.title.text = "Reach 7"
only_lines = S.apply_template(target, t, ["lines"])
check(only_lines.series["100 ARI"].color == "#C00000" and only_lines.legend.position == "bottom", "'lines' changes line styles only")
allp = S.apply_template(target, t, S.TEMPLATE_PARTS)
check(allp.legend.position == "custom" and allp.legend.loc_axes == (0.1, 0.2), "'legend' applied")
check(allp.pois[0].name == "Keep" and allp.title.text == "Reach 7", "never changes POIs or the title text")
check(target.series == {}, "apply_template() returns a copy")
src = S.LPSpec()
src.yaxis.title.text, src.yaxis.title.size = "Water Level (m LSD)", 13
cur = S.LPSpec()
cur.yaxis.title.size = 9
r = S.apply_template(cur, S.extract_template(src), ["axes"])
check(r.yaxis.title.text == "Water Level (m LSD)" and r.yaxis.title.size == 9, "'axes' brings axis titles, keeps fonts")
r = S.apply_template(cur, S.extract_template(src), ["axes", "fonts"])
check(r.yaxis.title.size == 13, "'axes' + 'fonts' brings both")
builtin = S.builtin_templates()
check(set(builtin) == {"Reporting template", "Plain"}, "two built-in templates")
check(S.apply_template(spec, builtin["Plain"], ["icons"]).display.mode == "plain", "'Plain' switches to plain mode")

print("6. undo / redo")
u = S.UndoStack(limit=3)
u.reset({"v": 0})
check(not u.can_undo() and not u.can_redo(), "nothing to undo after reset")
for i in range(1, 6):
    u.push({"v": i})
check(u.push({"v": 5}) is False, "an unchanged state is not pushed")
check(u.undo() == {"v": 4} and u.undo() == {"v": 3} and u.undo() == {"v": 2} and u.undo() is None, "undo walks back (limit 3)")
check(u.redo() == {"v": 3}, "redo")
u.push({"v": 9})
check(not u.can_redo(), "a new change clears redo")

print("7. files")
tmp = tempfile.mkdtemp(prefix="lp_files_")
old_env = os.environ.get("MIKE_ANALYZER_SETTINGS_DIR")
os.environ["MIKE_ANALYZER_SETTINGS_DIR"] = os.path.join(tmp, "settings")
try:
    check(F.templates_dir().startswith(tmp), "templates folder defaults to the settings folder")
    shared = os.path.join(tmp, "team drive", "styles")
    os.makedirs(shared)
    F.set_templates_dir(shared)
    check(F.templates_dir() == shared, "the templates folder setting is remembered")
    p = F.save_template("House: A4/report", t)
    check(os.path.dirname(p) == shared and p.endswith(F.STYLE_EXT) and ":" not in os.path.basename(p), "safe file name")
    check(F.list_templates() == {"House: A4/report": p}, "listed under its own name")
    check(F.load_template(p)["parts"]["legend"]["position"] == "custom", "template loads")
    setup_path = os.path.join(tmp, "model", "Sg X" + F.SETUP_EXT)
    F.save_setup(setup_path, {"reach": "SULUM"}, spec)
    inputs, s2 = F.load_setup(setup_path)
    check(inputs == {"reach": "SULUM"} and s2.pois[0].icon_off == (12.5, 30.0), "set-up round trip")
    bad = os.path.join(tmp, "bad.json")
    with open(bad, "w", encoding="utf-8") as f:
        f.write("[1, 2]")
    for fn, path in ((F.load_setup, bad), (F.load_template, bad), (F.load_setup, p),
                     (F.load_template, setup_path), (F.load_setup, os.path.join(tmp, "missing.json"))):
        try:
            fn(path)
            ok = False
        except F.LPFileError:
            ok = True
        check(ok, f"{fn.__name__}({os.path.basename(path)}) -> LPFileError")
    leftovers = [f for _r, _d, files in os.walk(tmp) for f in files if f.endswith(".tmp")]
    check(not leftovers, "no temporary files left behind")

    print("8. bridge / POI tables (F9)")
    import pandas as pd
    src = pd.DataFrame({"Reach": ["SULUM", "SULUM", "", "SM", "SM"],
                        "Type": ["Bridge", "kampung", "Jalan", "town", "castle"],
                        "Name": ["Jambatan 1", "Kg Sulum", "Jln Utama", "", "Kota"],
                        "Chainage (m)": [1500, "1200", 800.5, 300, 50],
                        "Note": ["", "5 houses", None, "", ""], "Soffit": [21.3, None, None, None, None]})
    for ext in (".xlsx", ".csv"):
        path = os.path.join(tmp, "items" + ext)
        src.to_excel(path, index=False) if ext == ".xlsx" else src.to_csv(path, index=False)
        rows, problems = F.read_items_table(path)
        check([r["kind"] for r in rows] == ["bridge", "kampung", "road"], f"{ext}: types mapped (Bridge, kampung, Jalan)")
        check(rows[0]["soffit"] == 21.3 and rows[1]["m"] == 1200.0 and rows[1]["note"] == "5 houses"
              and rows[2]["reach"] == "", f"{ext}: numbers, notes, blank reach")
        check(len(problems) == 2 and "row 5" in problems[0] and "castle" in problems[1], f"{ext}: bad rows reported {problems}")
        out = os.path.join(tmp, "out" + ext)
        F.write_items_table(out, rows)
        again, _p = F.read_items_table(out)
        check(again == rows, f"{ext}: write -> read round trip")
    minimal = os.path.join(tmp, "minimal.csv")
    pd.DataFrame({"name": ["A"], "CH": [10]}).to_csv(minimal, index=False)
    check(F.read_items_table(minimal)[0][0]["kind"] == "town", "no Type column -> town")
    nocols = os.path.join(tmp, "nocols.csv")
    pd.DataFrame({"x": [1]}).to_csv(nocols, index=False)
    try:
        F.read_items_table(nocols)
        ok = False
    except F.LPFileError:
        ok = True
    check(ok, "a table without Name/Chainage -> LPFileError")
finally:
    if old_env is None:
        os.environ.pop("MIKE_ANALYZER_SETTINGS_DIR", None)
    else:
        os.environ["MIKE_ANALYZER_SETTINGS_DIR"] = old_env
    shutil.rmtree(tmp, ignore_errors=True)

print("FAILS:", FAILS)
sys.exit(1 if FAILS else 0)
