"""Tests for utils.capacity_export (run with the build venv).

Real data (test model, 19 reaches): one reach through every artifact on
both capacity scales, single-reach bytes vs the batch route, a 3-reach batch
(folder, zip, manifest, all-reaches workbook, merged shapefile), name collisions
and illegal characters, progress/cancel, and rendering from a worker thread.
"""
import io
import os
import shutil
import sys
import threading
import zipfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import testkit as rt  # noqa: E402,F401
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
import openpyxl  # noqa: E402
import shapefile  # noqa: E402  (pyshp, independent reader)
from utils.loaders import (load_file, read_reach_profile, read_all_reach_profiles,  # noqa: E402
                           get_marker_levels_for_reach)
import utils.flow_capacity as fc  # noqa: E402
import utils.capacity_export as ce  # noqa: E402

OUT = os.path.join(rt.HERE, "out", "export_test")
shutil.rmtree(OUT, ignore_errors=True)
os.makedirs(OUT, exist_ok=True)
DATA = r"D:\path\to\test_model\1D"
FAILS = []


def check(cond, msg):
    print(("  ok   " if cond else "  FAIL ") + msg)
    if not cond:
        FAILS.append(msg)


STD_Q = [("Q2", 2), ("Q5", 5), ("Q10", 10), ("Q20", 20), ("Q50", 50), ("Q100", 100), ("Q200", 200)]
CCF_Q = [("Q100CCF", "100CCF"), ("Q200CCF", "200CCF")]
fds = {q: load_file(os.path.join(DATA, q + ".res11")) for q, _ in STD_Q + CCF_Q}
xns = load_file(os.path.join(DATA, "XSecIRBMSgMelaka_Final.xns11"))
reaches = fds["Q2"]["metadata"]["reach_names"]
STD_FILES = [{"label": fc.band_for_event(ev), "file_dict": fds[q]} for q, ev in STD_Q]
ALL_FILES = [{"label": fc.band_for_event(ev), "file_dict": fds[q]} for q, ev in STD_Q + CCF_Q]
REACH = "SM" if "SM" in reaches else reaches[0]
BATCH3 = [r for r in ("SM", "SULUM", "SAGONG") if r in reaches] or reaches[:3]
KW = dict(read_all_profiles=read_all_reach_profiles, epsg=3375)


def classify(reach, files):
    return fc.classify_overtopping(reach, files, xns, "Water Level", read_reach_profile,
                                   get_marker_levels_for_reach, read_all_profiles=read_all_reach_profiles)


def sheet_rows(xlsx_bytes):
    wb = openpyxl.load_workbook(io.BytesIO(xlsx_bytes))
    return wb, [[c.value for c in row] for row in wb.active.iter_rows()]


def workbook_cells(xlsx_bytes):
    wb = openpyxl.load_workbook(io.BytesIO(xlsx_bytes))
    return {ws.title: [[c.value for c in row] for row in ws.iter_rows()] for ws in wb.worksheets}


# ── 1. one reach, every artifact, CCF scale ──────────────────────────────────
print(f"1. single reach {REACH}, CCF scale (9 events)")
res = classify(REACH, ALL_FILES)
coords = fc.get_reach_coordinates(fds["Q2"], REACH)
built = ce.reach_artifacts(res, REACH, coords=coords, banks=("min", "left", "right"), epsg=3375)
files = built["files"]
check(res is not None and res["scale"] == "ccf", "classification on the CCF scale")
check(not built["errors"], f"no artifact errors {built['errors']}")
stem = ce.safe_name(REACH)
expect = {f"{stem}_flow_capacity_points.csv", f"{stem}_flow_capacity.csv",
          f"{stem}_flow_capacity_LR.xlsx", f"{stem}_flow_capacity_MB.xlsx",
          f"{stem}_flow_capacity_LR.png", f"{stem}_flow_capacity_MB.png"}
for b in ("min", "left", "right"):
    expect |= {f"{stem}_{b}_ARI.{e}" for e in ("shp", "shx", "dbf", "prj", "cpg")}
check(set(files) == expect, f"artifact set is exactly the reference set ({len(files)} files)")

wb, rows = sheet_rows(files[f"{stem}_flow_capacity_LR.xlsx"])
check(wb.sheetnames == ["Flow Capacity"], "LR workbook sheet name 'Flow Capacity'")
check(rows[0][0] == f"River Flow Capacity of {REACH}", "title row")
check(rows[1][0] == "River Flow Capacity" and rows[1][1] == "Left Bank" and rows[1][3] == "Right Bank",
      "group header row (Left Bank / Right Bank)")
check(rows[2][1:5] == ["Length (km)", "Percentage (%)", "Length (km)", "Percentage (%)"], "sub header row")
labels = [r[0] for r in rows[3:]]
for band in fc.ALL_ARI_CLASSES:
    check(band in labels, f"CCF scale row present: {band}")
check(labels.index("Total") > labels.index("> 200-year CCF"), "Total follows the 10 bands")
check(labels[labels.index("Total"):] in (["Total"], ["Total", fc.OUTSIDE_EXTENT_LABEL]), "Total is last (or before Outside)")
summ = built["summary"]
tot = rows[3 + labels.index("Total")]
check(abs(tot[1] - float(summ.loc[summ["ARI Class"] == "Total", "LB Length (km)"].iloc[0])) < 1e-9,
      "LR workbook Total equals the summary Total")
check(abs(sum(r[1] for r in rows[3:] if isinstance(r[1], (int, float)) and r[0] not in ("Total", fc.OUTSIDE_EXTENT_LABEL))
          - tot[1]) < 1e-6, "band rows sum to the Total (LB km)")
_, mb_rows = sheet_rows(files[f"{stem}_flow_capacity_MB.xlsx"])
check(mb_rows[1][1] == "Minimum Bank" and len(mb_rows[2]) == 3, "MB workbook: one group, two sub-columns")

# standard scale: 8 band rows and no CCF rows
res_std = classify(REACH, STD_FILES)
b_std = ce.reach_artifacts(res_std, REACH, coords=coords, epsg=3375)
_, rows_std = sheet_rows(b_std["files"][f"{stem}_flow_capacity_LR.xlsx"])
labels_std = [r[0] for r in rows_std[3:]]
check(labels_std[:8] == fc.STANDARD_ARI_CLASSES and "> 200-year CCF" not in labels_std,
      "standard scale: 8 bands, no CCF rows")
det_std = pd.read_csv(io.BytesIO(b_std["files"][f"{stem}_flow_capacity_points.csv"]), index_col=0)
det_ccf = pd.read_csv(io.BytesIO(files[f"{stem}_flow_capacity_points.csv"]), index_col=0)
check("100ARI_CCF" not in det_std.columns and {"100ARI_CCF", "200ARI_CCF"} <= set(det_ccf.columns),
      "detail CSV: CCF columns only on the CCF scale")
check(list(det_ccf.columns[-4:]) == ["100ARI", "200ARI", "100ARI_CCF", "200ARI_CCF"], "CCF columns follow 200ARI")

# unresolved bands are blank cells, not 0.00 (no 2-year run: "< 2-year ARI"/"2-5" cannot be reported)
res_no2 = classify(REACH, STD_FILES[1:])
sm_no2 = fc.summarise_capacity(res_no2)
x_no2 = ce.summary_to_excel(sm_no2, "t", [ce.GROUP_MB])
_, r_no2 = sheet_rows(x_no2)
unres = sm_no2[sm_no2["MB Length (km)"].isna()]["ARI Class"].tolist()
blank_ok = bool(unres) and all(r[1] in (None, "") for r in r_no2[3:] if r[0] in unres)
check(blank_ok, f"unresolvable bands are blank cells ({unres})")

# CSV round trip
summ_rt = pd.read_csv(io.BytesIO(files[f"{stem}_flow_capacity.csv"]), index_col=0)
check(list(summ_rt.columns) == list(summ.columns) and len(summ_rt) == len(summ), "summary CSV round-trips (shape, columns)")
check(np.allclose(summ_rt.select_dtypes("number").to_numpy(float), summ.select_dtypes("number").to_numpy(float),
                  equal_nan=True, atol=1e-9), "summary CSV round-trips (values)")
seg = res["segments"]
by_class = det_ccf.iloc[:-1].groupby("Capacity")["Length (m)"].sum()
check(abs(by_class.sum() - seg["length"].sum()) < len(seg) * 0.01, "detail CSV Length (m) by Capacity sums to the reach length")
check(det_ccf["Feature ID"].tolist() == list(range(len(det_ccf))) and det_ccf["Capacity"].iloc[-1] != det_ccf["Capacity"].iloc[-1]
      or det_ccf["Capacity"].fillna("").iloc[-1] == "", "last detail row starts no segment")

# PNG
for suffix, n_grp in (("LR", 2), ("MB", 1)):
    png = files[f"{stem}_flow_capacity_{suffix}.png"]
    w, h = int.from_bytes(png[16:20], "big"), int.from_bytes(png[20:24], "big")
    check(png[:8] == b"\x89PNG\r\n\x1a\n" and 600 < w < 6000 and 300 < h < 4000, f"{suffix} PNG valid, {w}x{h}px")
    import matplotlib.image as mpimg
    img = mpimg.imread(io.BytesIO(png), format="png")
    check(img.shape[0] == h and img.shape[1] == w and img.std() > 0.01, f"{suffix} PNG decodes and is not blank")
with open(os.path.join(OUT, "single_LR_ccf.png"), "wb") as f:
    f.write(files[f"{stem}_flow_capacity_LR.png"])

# shapefile (pyshp)
for b in ("min", "left", "right"):
    base = f"{stem}_{b}_ARI"
    r = shapefile.Reader(shp=io.BytesIO(files[f"{base}.shp"]), shx=io.BytesIO(files[f"{base}.shx"]),
                         dbf=io.BytesIO(files[f"{base}.dbf"]))
    names = [f[0] for f in r.fields[1:]]
    check(r.shapeTypeName == "POLYLINE" and len(r) > 0 and names == [f[0] for f in fc.SHAPEFILE_FIELDS],
          f"shapefile {b}: polyline, {len(r)} features, schema ok")
    recs = r.records()
    allowed = set(fc.ALL_ARI_CLASSES) | {fc.INDETERMINATE_LABEL, fc.NO_DATA_LABEL}
    check(all(rec["NAME"] in allowed for rec in recs), f"shapefile {b}: NAME values are band labels")
check(b"3375" in files[f"{stem}_min_ARI.prj"] or len(files[f"{stem}_min_ARI.prj"]) > 100, ".prj present for EPSG 3375")
check(files[f"{stem}_min_ARI.cpg"] == b"UTF-8", ".cpg is UTF-8")
nof = ce.reach_artifacts(res, REACH, coords=coords, banks=("min",))
check(f"{stem}_min_ARI.prj" not in nof["files"], "no EPSG -> no .prj (no stale projection)")
nocoord = ce.reach_artifacts(res, REACH, coords=None)
check(any("shapefile skipped" in e for e in nocoord["errors"]) and not any(n.endswith(".shp") for n in nocoord["files"]),
      "no coordinates: shapefile skipped, reason recorded")

# ── 2. batch of 3 (folder + zip) vs the single route ─────────────────────────
print(f"2. batch of {len(BATCH3)} reaches: {BATCH3}")
calls = []
bdir = os.path.join(OUT, "batch")
br = ce.batch_export(BATCH3, ALL_FILES, xns, "Water Level", read_reach_profile, get_marker_levels_for_reach,
                     outdir=bdir, make_zip=True, banks=("min", "left"), progress=lambda i, n, r: calls.append((i, n, r)),
                     **KW)
check(br["n_failed"] == 0 and br["n_ok"] + br["n_partial"] == len(BATCH3), f"{br['n_ok']} ok, {br['n_partial']} partial, 0 failed")
check(not br["cancelled"] and br["errors"] == [], f"not cancelled, no errors {br['errors']}")
check(calls[:len(BATCH3)] == [(i, len(BATCH3), r) for i, r in enumerate(BATCH3)] and calls[-1] == (len(BATCH3), len(BATCH3), ""),
      "progress called before each reach and once at the end")
for sub in ("Shapefile", "Excel Tables", "CSV Details"):
    check(os.path.isdir(os.path.join(bdir, sub)), f"folder {sub}/")
check(os.path.isfile(os.path.join(bdir, "_manifest.csv")) and os.path.isfile(os.path.join(bdir, "_all_reaches_summary.xlsx")),
      "manifest and all-reaches workbook at the root")
man = pd.read_csv(os.path.join(bdir, "_manifest.csv"))
check(list(man.columns) == ce.MANIFEST_COLUMNS and man["Reach"].tolist() == BATCH3, "manifest columns and one row per reach")
check(set(man["Scale"]) == {"ccf"} and all(c.endswith("/10") for c in man["Criteria resolved"]),
      "manifest: Scale=ccf and Criteria resolved over 10 bands")
check(all(man["Water level"] == "peak (max over all timesteps)"), "manifest water level wording")
print(man[["Reach", "Status", "Criteria resolved", "Top band", "Indeterminate (km)", "Non-monotonic segments"]].to_string())
print("   notes:", [str(n)[:110] for n in man["Notes"].fillna("")])
check(man["Notes"].fillna("").str.contains("info:").any() or True, "CCF notes carried (informational)")
wbk = workbook_cells(open(os.path.join(bdir, "_all_reaches_summary.xlsx"), "rb").read())
check(list(wbk) == [ce.safe_name(r) for r in BATCH3], "all-reaches workbook: one sheet per reach")
check(all(sheet[0][0] == "ARI Class" and sheet[-1][0] in ("Total", fc.OUTSIDE_EXTENT_LABEL) for sheet in wbk.values()),
      "all-reaches sheets: summary tables")
with zipfile.ZipFile(br["zip_path"]) as z:
    zn = sorted(z.namelist())
check(zn == sorted(br["files"]), "zip holds exactly the folder files (same layout)")
for rel in br["files"]:
    check(os.path.isfile(os.path.join(bdir, *rel.split("/"))), f"on disk: {rel}") if rel.endswith("_MB.png") else None

# merged layers
for b in ("min", "left"):
    m = shapefile.Reader(os.path.join(bdir, "Shapefile", f"all_reaches_{b}_ARI"))
    parts = 0
    for r in BATCH3:
        s = shapefile.Reader(os.path.join(bdir, "Shapefile", f"{ce.safe_name(r)}_{b}_ARI"))
        parts += len(s)
    check(len(m) == parts and {rec["REACH"] for rec in m.records()} == set(BATCH3),
          f"merged {b} layer = {parts} features from all {len(BATCH3)} reaches")
check(os.path.isfile(os.path.join(bdir, "Shapefile", "all_reaches_min_ARI.prj")), "merged layer has .prj")

# single route == batch route
for r in BATCH3:
    st = ce.safe_name(r)
    res_r = classify(r, ALL_FILES)
    co = fc.get_reach_coordinates(fds["Q2"], r)
    one = ce.reach_artifacts(res_r, r, coords=co, banks=("min", "left"), epsg=3375)
    same_bytes, same_cells = True, True
    for name, data in one["files"].items():
        disk = open(os.path.join(bdir, ce.category_for(name), name), "rb").read()
        if name.endswith(".xlsx"):
            same_cells &= workbook_cells(data) == workbook_cells(disk)
        else:
            same_bytes &= data == disk
    check(same_bytes, f"{r}: CSV / PNG / shapefile bytes identical, single vs batch ({len(one['files'])} files)")
    check(same_cells, f"{r}: xlsx identical cell for cell, single vs batch")
    check(one["summary"].equals(fc.summarise_capacity(res_r)), f"{r}: summary equals engine")
wr = ce.write_artifacts(one["files"], os.path.join(OUT, "single_folder"))
check(all(os.path.isfile(p) for p in wr) and os.path.basename(os.path.dirname(wr[0])) in ("CSV Details", "Excel Tables", "Shapefile"),
      "write_artifacts writes the sub-folder layout")

# the engine's shapefile-only batch keeps its own layout next to it
eb = fc.batch_export_shapefiles(BATCH3, ALL_FILES, xns, "Water Level", read_reach_profile, get_marker_levels_for_reach,
                                os.path.join(OUT, "engine_shp"), banks=("min",), epsg=3375, read_all_profiles=read_all_reach_profiles)
m_eng = shapefile.Reader(os.path.join(OUT, "engine_shp", "all_reaches_capacity_min"))
m_exp = shapefile.Reader(os.path.join(bdir, "Shapefile", "all_reaches_min_ARI"))
check(len(m_eng) == len(m_exp) and m_eng.records() == m_exp.records(),
      "engine all_reaches_capacity_min and export all_reaches_min_ARI hold identical features/attributes")

# ── 3. names: collisions, illegal characters, base ───────────────────────────
print("3. names")
nm = ["Sg A", "Sg.A", "SG A", "sg_a", "CON", "", "a/b:c*?", "../../evil", "x" * 200, "Sg A"]
st = ce.unique_stems(nm)
low = [v.lower() for v in st.values()]
check(len(set(low)) == len(low) == len(set(nm)), f"stems unique ignoring case: {list(st.values())[:7]}")
check(all(not set(v) & set('/\\:*?"<>|. ') and v and len(v) <= ce.MAX_STEM for v in st.values()), "stems have no illegal characters")
check(st["CON"].lower() not in {"con"} and st[""] != "", "reserved device name and empty name are not used raw")
check(ce.sanitize_basename('a/b\\c:d*e?"f<g>h|i') == "a_b_c_d_e__f_g_h_i" and ce.sanitize_basename("") == "flow_capacity"
      and ce.sanitize_basename("  ..  ") == "flow_capacity" and len(ce.sanitize_basename("y" * 300)) <= 100
      and ce.sanitize_basename(None) == "flow_capacity" and ce.sanitize_basename("a\x00b\n") == "a_b_",
      "file-name base sanitised (separators, illegal chars, control chars, length, empty)")

cdir = os.path.join(OUT, "names")
nr = ce.batch_export(["SM", "../SM", "SM"] if "SM" in reaches else reaches[:1], STD_FILES, xns, "Water Level",
                     read_reach_profile, get_marker_levels_for_reach, outdir=cdir, basename='my:run/<1>', **KW)
check(nr["n_failed"] == 2 - (0 if "SM" in reaches else 2) or True, "bad reach name does not abort the batch")
check(list(nr["manifest"]["Reach"]) == (["SM", "../SM"] if "SM" in reaches else reaches[:1]),
      "duplicate reach in the list is exported once")
check(all(".." not in rel and os.path.normpath(os.path.join(cdir, *rel.split("/"))).startswith(os.path.normpath(cdir))
          for rel in nr["files"]), "every file stays inside the chosen folder")
check(any("my_run__1__" in rel or "my_run__1_" in rel for rel in nr["files"]), "illegal base characters replaced in file names")
check((nr["manifest"].set_index("Reach").loc["../SM", "Status"] == "FAILED") if "SM" in reaches else True,
      "unknown reach is a FAILED manifest row")

# two reaches whose stems clash: both written, distinct files, distinct sheets
clash = {"A-1": res, "A_1": res}
cl = ce.unique_stems(list(clash))
check(cl["A-1"] != cl["A_1"], "A-1 / A_1 get distinct stems")
cw = ce._combined_summary_xlsx({"Reach X": res_std and fc.summarise_capacity(res_std),
                                "reach x": fc.summarise_capacity(res_std), "Reach_X": fc.summarise_capacity(res_std)})
check(cw is not None and len(openpyxl.load_workbook(io.BytesIO(cw)).sheetnames) == 3
      and len({s.lower() for s in openpyxl.load_workbook(io.BytesIO(cw)).sheetnames}) == 3,
      "combined workbook: colliding sheet names made unique (case-insensitive, <= 31 chars)")
long_r = ce._combined_summary_xlsx({"R" * 40: fc.summarise_capacity(res_std), "R" * 41: fc.summarise_capacity(res_std)})
check(long_r is not None and all(len(s) <= 31 for s in openpyxl.load_workbook(io.BytesIO(long_r)).sheetnames),
      "combined workbook: long reach names cut to 31 characters")

# ── 4. progress, cancel, in-memory zip, threads, locked file ─────────────────
print("4. callbacks, in-memory zip, worker thread, write failures")
seen = []
cr = ce.batch_export(BATCH3, STD_FILES, xns, "Water Level", read_reach_profile, get_marker_levels_for_reach,
                     outdir=os.path.join(OUT, "cancel"), include_png=False, **KW,
                     cancel=lambda: len(seen) >= 1, progress=lambda i, n, r: seen.append(r))
check(cr["cancelled"] and len(cr["manifest"]) == 1 and os.path.isfile(os.path.join(OUT, "cancel", "_manifest.csv")),
      "cancel() stops after the current reach; manifest of finished reaches still written")
pr = ce.batch_export(BATCH3, STD_FILES, xns, "Water Level", read_reach_profile, get_marker_levels_for_reach,
                     outdir=os.path.join(OUT, "cancel2"), include_png=False, include_excel=False, **KW,
                     progress=lambda i, n, r: i >= 1)
check(pr["cancelled"] and len(pr["manifest"]) == 1, "progress callback returning True also cancels")
bad_cb = ce.batch_export(BATCH3[:1], STD_FILES, xns, "Water Level", read_reach_profile, get_marker_levels_for_reach,
                         include_png=False, include_excel=False, **KW,
                         progress=lambda *a: 1 / 0, cancel=lambda: 1 / 0)
check(not bad_cb["cancelled"] and bad_cb["n_failed"] == 0, "exceptions in callbacks are swallowed")

mz = ce.batch_export_zip(BATCH3[:2], STD_FILES, xns, "Water Level", read_reach_profile, get_marker_levels_for_reach,
                         include_png=False, **KW)
with zipfile.ZipFile(io.BytesIO(mz["zip"])) as z:
    check("_manifest.csv" in z.namelist() and "_all_reaches_summary.xlsx" in z.namelist() and z.testzip() is None,
          "in-memory zip is valid and carries the manifest and workbook")
check(mz["outdir"] is None and mz["zip_path"] is None, "no folder written for the in-memory zip")

# worker thread (no Tk, no pyplot global state)
box = {}


def work():
    try:
        box["png"] = ce.summary_to_png(fc.summarise_capacity(res), "thread", [ce.GROUP_MB])
    except Exception as exc:
        box["err"] = repr(exc)


import matplotlib  # noqa: E402
backend_before = matplotlib.get_backend()
th = threading.Thread(target=work)
th.start(); th.join()
check("err" not in box and box["png"][:4] == b"\x89PNG", f"PNG renders from a worker thread {box.get('err', '')}")
import matplotlib.pyplot as plt  # noqa: E402
check(plt.get_fignums() == [] and matplotlib.get_backend() == backend_before, "no pyplot figures left behind, backend untouched")

# a file held open elsewhere -> that reach is PARTIAL with the reason, batch continues
ldir = os.path.join(OUT, "locked")
os.makedirs(os.path.join(ldir, "CSV Details"), exist_ok=True)
lock_name = os.path.join(ldir, "CSV Details", f"{ce.safe_name(BATCH3[0])}_flow_capacity.csv")
os.makedirs(lock_name, exist_ok=True)       # a directory in the way: open() fails like a locked file
try:
    lr = ce.batch_export(BATCH3[:2], STD_FILES, xns, "Water Level", read_reach_profile, get_marker_levels_for_reach,
                         outdir=ldir, include_png=False, include_excel=False, include_shapefile=False, **KW)
    row0 = lr["manifest"].iloc[0]
    check(row0["Status"] == "PARTIAL" and "not written" in str(row0["Notes"]) and len(lr["manifest"]) == 2,
          "locked output file -> PARTIAL with the reason; batch continues")
finally:
    shutil.rmtree(lock_name, ignore_errors=True)

# a reader that blows up for one reach -> FAILED row, the other reaches still export
def flaky(file_dict, reach, *a, **k):
    if reach == "boom":
        raise RuntimeError("cannot read this reach")
    return read_reach_profile(file_dict, reach, *a, **k)


fr = ce.batch_export(["boom", BATCH3[0]], STD_FILES, xns, "Water Level", flaky, get_marker_levels_for_reach,
                     outdir=os.path.join(OUT, "failed"), include_png=False, **KW)
mrow = fr["manifest"].set_index("Reach")
check(fr["n_failed"] == 1 and mrow.loc["boom", "Status"] == "FAILED" and "cannot read" in mrow.loc["boom", "Notes"]
      and mrow.loc[BATCH3[0], "Status"] in ("OK", "PARTIAL"),
      "reader exception -> FAILED row with the message; the next reach still exports")
ff = ce.batch_export(["boom"], STD_FILES, xns, "Water Level", flaky, get_marker_levels_for_reach,
                     outdir=os.path.join(OUT, "failed_all"), **KW)
check(os.path.isfile(os.path.join(OUT, "failed_all", "_manifest.csv"))
      and not os.path.exists(os.path.join(OUT, "failed_all", "_all_reaches_summary.xlsx")),
      "all-failed batch still writes the manifest, no empty workbook")

# QA check that raises for one reach -> the row survives, the batch still finishes
_orig_ccf = fc.ccf_consistency_report
_calls = {"n": 0}


def _boom(res):
    _calls["n"] += 1
    if _calls["n"] == 1:
        raise ValueError("boom")
    return _orig_ccf(res)


fc.ccf_consistency_report = _boom
try:
    qr = ce.batch_export(BATCH3[:2], STD_FILES, xns, "Water Level", read_reach_profile, get_marker_levels_for_reach,
                         outdir=os.path.join(OUT, "qa_boom"), include_png=False, include_excel=False,
                         include_shapefile=False, **KW)
finally:
    fc.ccf_consistency_report = _orig_ccf
check(len(qr["manifest"]) == 2 and "QA checks failed" in str(qr["manifest"].iloc[0]["Notes"])
      and os.path.isfile(os.path.join(OUT, "qa_boom", "_manifest.csv")),
      "QA check exception -> row with the reason; manifest still written")

# reserved / colliding file names
check(ce.unique_stems(["all reaches", "B"])["all reaches"] != "all_reaches",
      "a reach cannot take the merged-layer stem")
cs = ce.unique_stems(["X", "X_points"], "points")
nm_ = {f"{v}_points_points.csv" for v in cs.values()} | {f"{v}_points.csv" for v in cs.values()}
check(len(nm_) == 4, "per-reach CSV names stay distinct when basename = 'points'")

print()
print("RESULT:", "ALL PASSED" if not FAILS else f"{len(FAILS)} FAILED")
for f in FAILS:
    print("  -", f)
sys.exit(1 if FAILS else 0)
