"""Scripted GUI test of the modified Flow Capacity page inside the real app."""
import os
from pathlib import Path
import shutil
import sys
import time
import zipfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import testkit as rt  # noqa: E402
import pandas as pd  # noqa: E402

DATA = r"D:\path\to\test_model\1D"
SHOTS = os.path.join(rt.HERE, "shots")
OUT = os.path.join(rt.HERE, "out", "gui")
shutil.rmtree(OUT, ignore_errors=True)
os.makedirs(OUT)
EVENTS = {"Q2.res11": 2, "Q5.res11": 5, "Q10.res11": 10, "Q20.res11": 20, "Q50.res11": 50,
          "Q100.res11": 100, "Q200.res11": 200, "Q100CCF.res11": "100CCF", "Q200CCF.res11": "200CCF"}
FAILS = []


def check(cond, msg):
    print(("  ok   " if cond else "  FAIL ") + msg)
    if not cond:
        FAILS.append(msg)


def wait_batch(page, limit=600):
    """Pump the Tk loop until the batch thread is done; returns (seconds, longest
    single update() call, distinct progress values seen)."""
    t0, worst, seen = time.time(), 0.0, set()
    while page.batch_running and time.time() - t0 < limit:
        t1 = time.time()
        page.update()
        worst = max(worst, time.time() - t1)
        seen.add(round(page.batch_progress.get(), 2))
        time.sleep(0.05)
    page.update()
    return time.time() - t0, worst, seen


ns = rt.app_namespace()
app = ns["MikeAnalyzerApp"]()
app.update()
app.lower()
import pages.flow_capacity as fcp  # noqa: E402
import utils.flow_capacity as fc  # noqa: E402
dlg = rt.DialogRecorder().install(fcp)
rt.load_files(app, [os.path.join(DATA, f) for f in EVENTS] + [os.path.join(DATA, "XSecIRBMSgMelaka_Final.xns11")])
app.show_page("Flow Capacity")
page = app.pages["Flow Capacity"]
app.update()


def map_all():
    for row in page.rows:
        row.enabled.select()
        row.set_event(EVENTS[row.file_name])
    page._update_mapping_note()


print("1. page setup and event mapping")
check(list(page.rows[0].event_menu.cget("values"))[0] == fcp.NO_EVENT_TEXT and len(page.rows[0].event_menu.cget("values")) == 10,
      "event menu: placeholder + 9 design events")
check(list(page.design_menu.cget("values"))[-3:] == ["200-year ARI - 100-year CCF", "100-year CCF - 200-year CCF",
                                                     "> 200-year CCF"], "design menu includes CCF bands")
guess = {r.file_name: r.event() for r in page.rows}
check(guess == EVENTS, f"events guessed from the file names: {guess}")
check(page.rows[0].band_label.cget("text") == "-> < 2-year ARI"
      and page.rows[-1].band_label.cget("text").startswith("->"), "row shows the band its event closes")
check(page.rows[0].event_menu.winfo_width() == 205, "event menu stays 205px wide")
check(page.batch_list.size() == 19 and len(page._selected_batch_reaches()) == 19,
      "batch list has 19 reaches, all selected by default")
check(page.batch_count.cget("text") == "19 of 19 selected", f"count label: {page.batch_count.cget('text')!r}")
check("All 10 capacity criteria can be reported" in page.map_note.cget("text"), "note: full CCF mapping")
print(page.map_note.cget("text"))

print("2. classify SULUM on the CCF ladder")
page.reach_menu.set("SULUM")
page.xns_menu.set("XSecIRBMSgMelaka_Final.xns11")
page.design_menu.set("100-year CCF - 200-year CCF")
page._classify()
app.update()
s = page._last_summary
print(s.to_string())
ev = page.eval_text.get("1.0", "end")
print(ev)
cls = list(s["ARI Class"])
check(cls[:10] == list(fc.ALL_ARI_CLASSES) and "Total" in cls, "summary lists the 10 CCF bands and a Total")
check(abs(s.loc[s["ARI Class"] == "Total", "MB Length (km)"].iloc[0] - 6.0) < 1e-9, "total length 6.0 km")
check("Design standard: 100-year CCF - 200-year CCF" in ev and "Data checks" in ev
      and "climate-change ladder" in ev, "evaluation uses the CCF design standard and reports ladder notes")
shown = [page.table.tree.item(i, "values") for i in page.table.tree.get_children()]
check(all("nan" not in "".join(v).lower() for v in shown), "no 'nan' text in the summary table")
long_name = "Model_Existing_Q100CCF_HD_Final.res11"
long_row = fcp.FileArIRow(page.row_container, long_name, event="100CCF")
long_row.pack(fill="x", pady=2)
app.update()
canvas = page.controls._parent_canvas
edge = canvas.winfo_rootx() + canvas.winfo_width()
over = [(r.file_name, r.event_menu.winfo_rootx() + r.event_menu.winfo_width() - edge)
        for r in page.rows + [long_row] if r.event_menu.winfo_rootx() + r.event_menu.winfo_width() > edge]
check(not over, f"every event menu fully inside the Setup panel (overflow: {over})")
dm = page.design_menu
check(dm.winfo_rootx() + dm.winfo_width() <= edge and page.proj_menu.winfo_rootx() + page.proj_menu.winfo_width() <= edge,
      "design and projection menus inside the Setup panel")
check(long_row.enabled.cget("text") == long_name and long_row.event_menu.grid_info()["row"] == 1
      and page.rows[0].event_menu.grid_info()["row"] == 0,
      "long file name shown in full on its own line; short names stay on one line")
check(long_row.event_menu.winfo_rootx() == page.rows[0].event_menu.winfo_rootx(), "event menus aligned")
check(page.controls.winfo_width() <= 400, f"setup panel width stays fixed ({page.controls.winfo_width()})")
check(page.table.tree.column("ARI Class", "width") >= 200, "summary 'ARI Class' column widened")
check(page.eval_text.winfo_ismapped() and page.eval_text.winfo_width() > 200,
      f"evaluation panel visible after Classify (width {page.eval_text.winfo_width()})")
rt.screenshot(app, os.path.join(SHOTS, "gui_classify_SULUM.png"))
long_row.destroy()
legend = [t.get_text() for t in page.plot_panel.fig.axes[0].get_legend().get_texts()]
check(legend[-3:] == ["200-year peak WL", "100-year CCF peak WL", "200-year CCF peak WL"],
      f"plot legend names the events: {legend[-3:]}")
check("100-year CCF peak is BELOW" in ev or "200-year CCF peak is BELOW" in ev, "ladder inversion note present")
check("Direct check, governing bank: the 100-year CCF run itself overtops" in ev, "direct check with the CCF run")

print("2b. mapping guards")
dlg.messages.clear()
page.rows[8].set_event("100CCF")
page._update_mapping_note()
check("DUPLICATE" in page.map_note.cget("text"), "duplicate flagged live in the note")
page._classify()
check(dlg.messages and dlg.messages[-1][1] == "Same event mapped twice", "duplicate event rejected")
page.rows[8].set_event(None)
page._update_mapping_note()
check("Not used (no design event picked): Q200CCF.res11" in page.map_note.cget("text"),
      "unmapped ticked file noted")
dlg.messages.clear()
page._classify()
check(not dlg.messages and "ticked files with no design event were left out: Q200CCF.res11" in
      page.eval_text.get("1.0", "end"), "unmapped file ignored by Classify, noted in the data checks")
page.rows[8].set_event("200CCF")
for row in page.rows[7:]:
    row.enabled.deselect()
page.design_menu.set("100-year CCF - 200-year CCF")
page.reach_menu.set("SKOK")
page._update_mapping_note()
check("All 8 capacity criteria can be reported" in page.map_note.cget("text"), "note: standard scale, 8 criteria")
page._classify()
ev2 = page.eval_text.get("1.0", "end")
check("Overall: UNDETERMINED" in ev2 and "NOT ASSESSED" in ev2 and "Insufficient: 0.0 m" in ev2,
      "CCF standard without CCF runs: never-overtopped banks are NOT ASSESSED, not INSUFFICIENT")
check(list(page._last_summary["ARI Class"])[-2:] == ["> 200-year ARI", "Total"] or "> 200-year ARI" in
      list(page._last_summary["ARI Class"]), "no CCF file read: standard 8-band summary")
rt.screenshot(app, os.path.join(SHOTS, "gui_not_assessed_SKOK.png"))
# no 2-year run: the floor band is blank and the data checks explain it
page.rows[0].enabled.deselect()
page._update_mapping_note()
for row in page.rows[7:]:
    row.enabled.select()
page.reach_menu.set("SULUM")
page.design_menu.set("100-200 year ARI")
page._classify()
ev3 = page.eval_text.get("1.0", "end")
check("needs the 2-year event" in ev3 and "Not resolved: < 2-year ARI" in ev3, "no 2-year file: floor criterion explained")
page.rows[0].enabled.select()

print("2c. QA panel on a non-monotonic reach")
bad = None
for r in ("SM", "SAGONG", "SKOK", "SULUM"):
    page.reach_menu.set(r)
    page._classify()
    if "inconsistent result files" in page.eval_text.get("1.0", "end"):
        bad = r
        break
check(bad is not None, f"a non-monotonic reach found: {bad}")
if bad:
    txt = page.eval_text.get("1.0", "end")
    check("segments (" in txt and "falls as the return period rises" in txt, "monotonicity warning shown")
    page.eval_text.yview_moveto(1.0)
    rt.screenshot(page.eval_text.master, os.path.join(SHOTS, "gui_qa_panel.png"))
    page.eval_text.yview_moveto(0.0)

print("2d. styled single-reach exports")
page.reach_menu.set("SULUM")
page.design_menu.set("100-year CCF - 200-year CCF")
page._classify()
single = os.path.join(OUT, "single")
os.makedirs(single)
page.title_entry.insert(0, "My custom title")
dlg.next_dir = single
dlg.messages.clear()
page._export_tables_excel()
page._export_tables_png()
got = sorted(os.listdir(single))
check(got == ["SULUM_flow_capacity_LR.png", "SULUM_flow_capacity_LR.xlsx", "SULUM_flow_capacity_MB.png",
              "SULUM_flow_capacity_MB.xlsx"], f"Excel + PNG tables written: {got}")
check(all(m[0] == "info" for m in dlg.messages), f"no error dialogs: {dlg.messages[-1][:2]}")
import openpyxl  # noqa: E402
wb = openpyxl.load_workbook(os.path.join(single, "SULUM_flow_capacity_MB.xlsx"))
check(any("My custom title" == str(c.value) for row in wb.active.iter_rows() for c in row), "custom title used")
dlg.next_save = os.path.join(single, "detail.csv")
page._export_detail_csv()
det = pd.read_csv(dlg.next_save)
check("100ARI_CCF" in det.columns and "200ARI_CCF" in det.columns and len(det) > 50,
      f"detail CSV has CCF columns ({len(det)} rows)")
page.title_entry.delete(0, "end")
dlg.next_save = os.path.join(single, "shp.zip")
page.epsg_entry.insert(0, "9999")
dlg.messages.clear()
page._export_shapefile()
check(dlg.messages and "not in the built-in projection list" in dlg.messages[-1][2], "unsupported EPSG warns")
page.epsg_entry.delete(0, "end")
page._export_shapefile()
with zipfile.ZipFile(os.path.join(single, "shp.zip")) as z:
    names = sorted(z.namelist())
check(names == [f"SULUM_min_ARI.{e}" for e in ("cpg", "dbf", "prj", "shp", "shx")], f"shapefile zip: {names}")

print("3. batch on a selection of 3 reaches")
page._select_batch_reaches(False)
check(page._selected_batch_reaches() == [] and page.batch_count.cget("text") == "0 of 19 selected", "None button")
dlg.messages.clear()
page._batch_export()
check(dlg.messages and dlg.messages[-1][1] == "No reaches", "no selection -> error, nothing written")
names = list(page.batch_list.get(0, "end"))
for r in ("SM", "SULUM", "SAGONG"):
    page.batch_list.selection_set(names.index(r))
page._on_batch_select()
check(page.batch_count.cget("text") == "3 of 19 selected", "3 selected")
page.on_show()
check(sorted(page._selected_batch_reaches()) == ["SAGONG", "SM", "SULUM"], "selection survives on_show()")
check({r.file_name: r.event() for r in page.rows} == EVENTS, "event mapping survives on_show()")
saved = {n: app.state_obj.files[n] for n in list(app.state_obj.files)}
for n in list(saved):
    app.state_obj.remove_file(n)
app.show_page("Flow Capacity")
check(page.batch_list.size() == 0, "all files removed -> empty batch list")
for fd in saved.values():
    app.state_obj.add_file(fd)
app.show_page("Flow Capacity")
page.xns_menu.set("XSecIRBMSgMelaka_Final.xns11")
check(sorted(page._selected_batch_reaches()) == ["SAGONG", "SM", "SULUM"],
      f"selection restored after files are removed and re-added: {page.batch_count.cget('text')}")
map_all()

for cb in page.batch_bank_checks.values():
    cb.deselect()
for cb in page.batch_artifact_checks.values():
    cb.deselect()
dlg.messages.clear()
page._batch_export()
check(dlg.messages and dlg.messages[-1][1] == "Nothing to export", "nothing ticked -> error")
for cb in page.batch_artifact_checks.values():
    cb.select()
page.batch_bank_checks["min"].select()
page.batch_bank_checks["right"].select()
page.batch_zip_check.select()
page.epsg_entry.insert(0, "3375")
dlg.next_dir = OUT
dlg.messages.clear()
t0 = time.time()
page._batch_export()
check(page.batch_running and str(page.batch_run_btn.cget("state")) == "disabled"
      and str(page.batch_cancel_btn.cget("state")) == "normal", "batch runs in a thread; buttons switch state")
secs, worst, seen = wait_batch(page)
print(f"   export took {secs:.1f}s, longest UI update {worst:.2f}s, progress values {sorted(seen)}")
print(dlg.messages[-1][2])
check(worst < 3.0, f"window stays responsive during the batch (longest update {worst:.2f}s)")
check(len(seen) >= 2, "progress bar advanced during the batch")
check(not page.batch_running and str(page.batch_run_btn.cget("state")) == "normal", "buttons restored")
check(dlg.messages[-1][1] in ("Batch export complete", "Batch export finished with problems")
      and "3 of 3" in dlg.messages[-1][2] or "reach(es) exported cleanly" in dlg.messages[-1][2], "results dialog")
shp = sorted(os.listdir(os.path.join(OUT, "Shapefile")))
want = sorted([f"{r}_{b}_ARI.{e}" for r in ("SM", "SULUM", "SAGONG") for b in ("min", "right")
               for e in ("shp", "shx", "dbf", "prj", "cpg")]
              + [f"all_reaches_{b}_ARI.{e}" for b in ("min", "right") for e in ("shp", "shx", "dbf", "prj", "cpg")])
check(shp == want, f"Shapefile/ holds 3 reaches x 2 banks + merged layers ({len(shp)} files)")
xl = sorted(os.listdir(os.path.join(OUT, "Excel Tables")))
check(len(xl) == 12 and any(f.endswith("_MB.png") for f in xl) and any(f.endswith("_LR.xlsx") for f in xl),
      f"Excel Tables/: {len(xl)} files")
cs = sorted(os.listdir(os.path.join(OUT, "CSV Details")))
check(len(cs) == 6, f"CSV Details/: {cs}")
top = sorted(f for f in os.listdir(OUT) if os.path.isfile(os.path.join(OUT, f)))
check(top == ["_all_reaches_summary.xlsx", "_manifest.csv", "flow_capacity_export.zip"], f"top level: {top}")
man = pd.read_csv(os.path.join(OUT, "_manifest.csv"))
check(sorted(man["Reach"]) == ["SAGONG", "SM", "SULUM"] and set(man["Scale"]) == {"ccf"},
      f"manifest rows: {list(man['Reach'])} {list(man['Status'])}")
with zipfile.ZipFile(os.path.join(OUT, "flow_capacity_export.zip")) as z:
    check("_manifest.csv" in z.namelist() and any(n.startswith("Shapefile/all_reaches_min") for n in z.namelist()),
          f"zip holds the same layout ({len(z.namelist())} entries)")
page.batch_list.master.master._parent_canvas.yview_moveto(1.0)
app.update()
rt.screenshot(app, os.path.join(SHOTS, "gui_batch_section.png"))

print("3b. shapefile-only batch with a custom file name base")
out2 = os.path.join(OUT, "shp_only")
dlg.next_dir = out2
for k in ("detail", "summary", "excel", "png"):
    page.batch_artifact_checks[k].deselect()
page.batch_zip_check.deselect()
page.batch_name_entry.delete(0, "end")
page.batch_name_entry.insert(0, "myrun")
page._select_batch_reaches(False)
page.batch_list.selection_set(names.index("SKOK"))
page._on_batch_select()
dlg.messages.clear()
page._batch_export()
wait_batch(page)
check(sorted(os.listdir(out2)) == ["Shapefile", "_all_reaches_summary.xlsx", "_manifest.csv"] and
      sorted(os.listdir(os.path.join(out2, "Shapefile"))) == [f"SKOK_{b}_ARI.{e}" for b in ("min", "right")
                                                              for e in ("cpg", "dbf", "prj", "shp", "shx")],
      f"shapefile-only: {sorted(os.listdir(out2))}")

print("3b2. projection / zone / datum menus and the Shapefile tick")
page.epsg_entry.delete(0, "end")   # a typed EPSG code would override the menus
check("shapefile" in page.batch_artifact_checks and page.batch_artifact_checks["shapefile"].get() == 1,
      "Batch export has a Shapefile tick, on by default")
check(list(page.proj_menu.cget("values"))[:3] == ["RSO West Malaysia (Peninsular)", "RSO East Malaysia (Borneo)",
                                                    "Cassini Malaysia"], "projection menu leads with the 3 Malaysian projections")
check(str(page.zone_menu.cget("state")) == "disabled" and page.zone_menu.get() == "N/A", "RSO: zone is N/A and disabled")
page.proj_menu.set("Cassini Malaysia"); page._on_projection_change("Cassini Malaysia")
check(str(page.zone_menu.cget("state")) == "normal" and len(page.zone_menu.cget("values")) == 12
      and "Johor" in page.zone_menu.cget("values"), "Cassini: zone menu lists the states")
check(list(page.datum_menu.cget("values")) == ["GDM2000", "Kertau 1948"], "datum menu: GDM2000 / Kertau 1948")
page.zone_menu.set("Johor"); page.datum_menu.set("Kertau 1948"); page._update_proj_note()
epsg_, wkt_ = page._projection()
check(epsg_ is None and "Cassini" in wkt_ and "Kertau" in wkt_ and "103.5627" in wkt_,
      "Cassini / Johor / Kertau 1948 -> the Kertau Johor grid WKT")
page.proj_menu.set("WGS 84 (EPSG:4326)"); page._on_projection_change("WGS 84 (EPSG:4326)")
check(str(page.datum_menu.cget("state")) == "disabled" and "WGS_1984" in page._projection()[1],
      "WGS 84: datum disabled, plain WGS 84 WKT")
page.proj_menu.set("Cassini Malaysia"); page._on_projection_change("Cassini Malaysia")
page.zone_menu.set("Perak"); page.datum_menu.set("GDM2000")
check(page.zone_menu.get() == "Perak", "zone kept when switching back to Cassini")
page.proj_menu.set("RSO East Malaysia (Borneo)"); page._on_projection_change("RSO East Malaysia (Borneo)")
check(page.zone_menu.get() == "N/A" and "BRSO_East" in page._projection()[1], "RSO East -> BRSO WKT, zone reset to N/A")
page.proj_menu.set("Cassini Malaysia"); page._on_projection_change("Cassini Malaysia")
page.zone_menu.set("Johor"); page.datum_menu.set("Kertau 1948")

out2b = os.path.join(OUT, "cassini")
dlg.next_dir = out2b
for k in ("detail", "summary", "excel", "png"):
    page.batch_artifact_checks[k].deselect()
page.batch_artifact_checks["shapefile"].select()
page.epsg_entry.delete(0, "end")
page._select_batch_reaches(False)
page.batch_list.selection_set(names.index("SM"))
page._on_batch_select()
dlg.messages.clear()
page._batch_export()
wait_batch(page)
prj = open(os.path.join(out2b, "Shapefile", "SM_min_ARI.prj"), encoding="utf-8").read()
check('PROJECTION["Cassini"]' in prj and "Kertau_1968_Johor_Grid" in prj, f"batch .prj is the Johor Kertau Cassini: {prj[:60]}")

print("3b3. Shapefile unticked / no bank ticked")
out2c = os.path.join(OUT, "no_shp")
dlg.next_dir = out2c
page.batch_artifact_checks["shapefile"].deselect()
page.batch_artifact_checks["summary"].select()
dlg.messages.clear()
page._batch_export()
wait_batch(page)
check(os.path.isdir(out2c) and not os.path.exists(os.path.join(out2c, "Shapefile")),
      "Shapefile unticked -> no Shapefile folder even though banks are ticked")
page.batch_artifact_checks["shapefile"].select()
for cb in page.batch_bank_checks.values():
    cb.deselect()
dlg.messages.clear()
page._batch_export()
check(dlg.messages and dlg.messages[-1][1] == "No bank ticked" and not page.batch_running,
      "Shapefile ticked with no bank -> error, nothing started")
page.batch_bank_checks["min"].select()
page.batch_artifact_checks["summary"].deselect()
page.proj_menu.set("RSO West Malaysia (Peninsular)"); page._on_projection_change("RSO West Malaysia (Peninsular)")
page.datum_menu.set("GDM2000")

print("3c. cancel")
out3 = os.path.join(OUT, "cancelled")
dlg.next_dir = out3
page._select_batch_reaches(True)
dlg.messages.clear()
page._batch_export()
page._batch_cancel_clicked()
wait_batch(page)
check(dlg.messages and "Cancelled" in dlg.messages[-1][2], f"cancelled batch reports it: {dlg.messages[-1][2][:90]!r}")
check(os.path.isfile(os.path.join(out3, "_manifest.csv")), "manifest still written after cancel")
check(not page.batch_running and str(page.batch_cancel_btn.cget("state")) == "disabled", "buttons restored after cancel")
page._select_batch_reaches(False)
for r in ("SM", "SULUM", "SAGONG"):
    page.batch_list.selection_set(names.index(r))
page._on_batch_select()

print("3d. classify selected reaches (threaded route)")
dlg.next_dir = os.path.join(OUT, "classify")
os.makedirs(dlg.next_dir)
page._batch_classify()
check(page.batch_running and str(page.batch_cancel_btn.cget("state")) == "normal", "classify runs in a thread, Cancel enabled")
wait_batch(page)
check(not page.batch_running and str(page.batch_classify_btn.cget("state")) == "normal", "classify buttons restored")
got = sorted(os.listdir(dlg.next_dir))
check(got == sorted(["SM_capacity_summary.csv", "SULUM_capacity_summary.csv", "SAGONG_capacity_summary.csv",
                     "all_reaches_flow_capacity.xlsx"]), f"batch classify limited to selection: {got}")
allsum = pd.read_excel(os.path.join(dlg.next_dir, "all_reaches_flow_capacity.xlsx"), sheet_name=0)
check("100-year CCF - 200-year CCF" in set(allsum["ARI Class"]), "combined Excel summary has CCF bands")

print("3e. classify: cancel, locked workbook, awkward reach names")
out4 = os.path.join(OUT, "classify_cancel")
os.makedirs(out4)
dlg.next_dir = out4
page._batch_classify()
page._batch_cancel_clicked()
wait_batch(page)
check(not page.batch_running and "Cancelled" in page.batch_status.cget("text"), "classify can be cancelled")
out5 = os.path.join(OUT, "classify_locked")
os.makedirs(out5)
os.makedirs(os.path.join(out5, "all_reaches_flow_capacity.xlsx"))   # a directory in the way: the workbook cannot be written
dlg.next_dir = out5
dlg.messages.clear()
page._batch_classify()
wait_batch(page)
check(not page.batch_running and dlg.messages and "all_reaches_flow_capacity.xlsx" in dlg.messages[-1][2]
      and "Problems" in page.batch_status.cget("text"), "unwritable workbook is reported, not raised")
used_c, used_s = set(), {"summary (all reaches)"}
t1 = page._unique_token("A" * 40, used_s, 31)
t2 = page._unique_token("A" * 40, used_s, 31)
c1 = page._unique_token("x_y", used_c)
c2 = page._unique_token("X_Y", used_c)
check(t1 != t2 and len(t2) <= 31 and c1 != c2, f"sheet/CSV names de-duplicated: {t2!r} {c2!r}")
res = page._classify_worker(["SM"], [], None, 1, 0, Path(out4), lambda *a: None, lambda: False)
check(res["ok"] == [] and res["skipped"], "classify error per reach is collected")

print("4. standard-scale regression in the UI")
for row in page.rows[7:]:
    row.enabled.deselect()
page.design_menu.set("100-200 year ARI")
page.reach_menu.set("SULUM")
page._classify()
s2 = page._last_summary
check(list(s2["ARI Class"])[-2:] == ["> 200-year ARI", "Total"] and "climate-change" not in
      page.eval_text.get("1.0", "end"), "without CCF files: standard 8 classes, no CCF note")
page.controls._parent_canvas.yview_moveto(0.0)
app.update()
rt.screenshot(app, os.path.join(SHOTS, "gui_setup_top.png"))
page.controls._parent_canvas.yview_moveto(0.55)
app.update()
rt.screenshot(page.controls, os.path.join(SHOTS, "gui_setup_shapefile.png"))

app.destroy()
print("\nRESULT:", "ALL PASSED" if not FAILS else f"{len(FAILS)} FAILED: {FAILS}")
sys.exit(1 if FAILS else 0)
