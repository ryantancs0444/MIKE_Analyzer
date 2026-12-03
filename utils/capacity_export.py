"""
utils/capacity_export.py
========================

Artifact builders for the River Flow Capacity deliverable, and a one-call batch
export across many reaches (ported from the Streamlit edition, adapted to the
desktop: the batch writes into a folder and can also produce a .zip).

Every artifact is built here, so :func:`batch_export` and the single-reach
buttons of the Flow Capacity page come out of the same code path - there is no
second implementation to drift.  CSVs, PNGs and the shapefile components are
byte-identical between the two routes; the .xlsx files are identical cell for
cell but not byte for byte, because openpyxl stamps a creation time into
``docProps/core.xml``.

Layout of the export folder (and of the optional .zip), with a file-name base
(default "flow_capacity"):

    Shapefile/
        <reach>_<bank>_ARI.shp|.shx|.dbf|.prj|.cpg
        all_reaches_<bank>_ARI.shp|...           every exported reach, one layer
    Excel Tables/
        <reach>_<basename>_LR.xlsx|.png          Left & Right Bank table
        <reach>_<basename>_MB.xlsx|.png          Minimum Bank table
    CSV Details/
        <reach>_<basename>_points.csv            segment detail
        <reach>_<basename>.csv                   full summary (all banks + cum)
    _manifest.csv                                per-reach QA row (root)
    _all_reaches_summary.xlsx                    one sheet per reach (root)

The summary tables follow the capacity scale of the classification: eight bands
on the standard scale, ten when a CCF event was mapped, then the optional
Indeterminate / No bank data rows, Total and the optional Outside model extent
row.  Bands the mapped events cannot resolve are blank cells, never 0.00.

Relation to ``fc.batch_export_shapefiles``: that engine function is the quick
"shapefiles only" route (``per_reach/<name>_capacity_<bank>.*``,
``all_reaches_capacity_<bank>.*``, ``shapefile_batch_log.csv``).  This module's
``Shapefile/`` folder holds the same geometry and attributes under the
reference naming, so a page offering one coherent batch export uses
:func:`batch_export` (shapefile switch on) and keeps the engine route for a
shapefile-only run.

Names are made safe for Windows: reach names and the file-name base lose path
separators, ``: * ? " < > |`` and control characters; reach stems that collide
(case-insensitively) or are reserved device names get a suffix, so two reaches
never overwrite each other.  Nothing here touches Tk or pyplot, so it is safe
to run from a worker thread.
"""

from __future__ import annotations

import io
import os
import re
import zipfile
from typing import Callable

import numpy as np
import pandas as pd

import utils.flow_capacity as fc

# ──────────────────────────────────────────────────────────────────────────────
#  Bank-group descriptors used by both renderers
# ──────────────────────────────────────────────────────────────────────────────

GROUP_LB = {"name": "Left Bank",    "len": "LB Length (km)",
            "pct": "LB %",  "cum": "LB Cumulative %"}
GROUP_RB = {"name": "Right Bank",   "len": "RB Length (km)",
            "pct": "RB %",  "cum": "RB Cumulative %"}
GROUP_MB = {"name": "Minimum Bank", "len": "MB Length (km)",
            "pct": "MB %",  "cum": "MB Cumulative %"}

#: Rows that are not capacity bands (shown italic in the rendered tables).
_SPECIAL_ROWS = {fc.INDETERMINATE_LABEL.lower(), fc.NO_DATA_LABEL.lower(),
                 fc.OUTSIDE_EXTENT_LABEL.lower()}

#: Longest reach stem kept; the folder, base and suffix are added to it.
MAX_STEM = 60

_RESERVED = {"con", "prn", "aux", "nul",
             *(f"com{i}" for i in range(1, 10)), *(f"lpt{i}" for i in range(1, 10))}


def safe_name(name: str) -> str:
    """Filesystem-safe token from a reach name (letters/digits, others -> "_")."""
    s = "".join(c if c.isalnum() else "_" for c in str(name))[:MAX_STEM]
    if not s.strip("_"):
        s = "reach" + s
    if s.lower() in _RESERVED:
        s = "_" + s
    return s


#: File stem of the merged shapefile layer; no reach may take it.
MERGED_STEM = "all_reaches"


def unique_stems(reaches: "list[str]", basename: "str | None" = None) -> "dict[str, str]":
    """{reach: file stem}, stems unique ignoring case ("Sg A" / "Sg.A" -> Sg_A, Sg_A_2).

    No stem equals the merged-layer stem, and with *basename* no two reaches'
    CSV names ("<stem>_<basename>.csv" / "<stem>_<basename>_points.csv") coincide.
    """
    def keys(c):
        return ({f"{c}_{basename}".lower(), f"{c}_{basename}_points".lower()}
                if basename else set())

    out: dict[str, str] = {}
    taken: set[str] = {MERGED_STEM}
    names: set[str] = set()
    for reach in reaches:
        if reach in out:
            continue
        stem = cand = safe_name(reach)
        k = 1
        while cand.lower() in taken or keys(cand) & names:
            k += 1
            cand = f"{stem[:MAX_STEM - 4]}_{k}"
        taken.add(cand.lower())
        names |= keys(cand)
        out[reach] = cand
    return out


# ──────────────────────────────────────────────────────────────────────────────
#  Segment-detail table
# ──────────────────────────────────────────────────────────────────────────────

def build_segment_detail(result: dict) -> pd.DataFrame:
    """One row per point: chainage, bank/bed levels, capacity, per-event levels.

    ``Capacity`` is the minimum-bank class of the segment that starts at the
    point (classified at its midpoint, like the summary table), so summing
    ``Length (m)`` by ``Capacity`` reproduces the table; the last row starts no
    segment and is blank.

    ``Feature ID`` matches the shapefile ``INDEX``/``NAME`` attribute so each row
    ties to its polyline feature (the last row has no segment).  The ``...ARI``
    columns hold the interpolated water level for each mapped design event (the
    peak, or each file's last timestep when classified that way); the
    ``< 2-year ARI`` floor has no column - it is the region below the smallest
    modelled event, not an event.  On the CCF scale ``100ARI_CCF`` /
    ``200ARI_CCF`` follow ``200ARI`` and hold the CCF runs' levels.
    """
    pts = result["points"].copy()
    seg_class = result["segments"]["min_class"].astype(str).tolist()
    capacity = (seg_class + [""] * len(pts))[:len(pts)]
    detail = pd.DataFrame({
        "Feature ID":              np.arange(len(pts)),
        "Chainage (m)":            pts["chainage"].round(2),
        "Cumulative distance (m)": pts["cum_dist"].round(2),
        "Length (m)":              pts["length"].round(2),
        "Left bank (m)":           pts["left_bank"].round(3),
        "Bed level (m)":           pts["bed"].round(3),
        "Right bank (m)":          pts["right_bank"].round(3),
        "Min bank level (m)":      pts["min_bank"].round(3),
        "Min bank side":           pts["min_bank_side"],
        "Capacity":                capacity,
    })

    wl_bands = fc.points_ari_wl(result)
    wl_bands.index = detail.index
    for ev in fc.DESIGN_EVENTS:
        if ev.tag in wl_bands.columns:
            detail[ev.column] = wl_bands[ev.tag].round(3)
    return detail


# ──────────────────────────────────────────────────────────────────────────────
#  Styled Excel renderer
# ──────────────────────────────────────────────────────────────────────────────

def _is_special(label) -> bool:
    return str(label).lower() in _SPECIAL_ROWS


def summary_to_excel(summary: pd.DataFrame, title: str, groups, *,
                     include_cum: bool = False) -> "bytes | None":
    """Write the summary to a styled .xlsx shaped like the standard table.

    *groups* is a list of bank-group descriptors (:data:`GROUP_LB` etc.).
    When *include_cum* is False the Cumulative Percentage sub-column is omitted.
    Non-finite values (bands the mapped events could not resolve) become blank
    cells, never 0.00.
    """
    try:
        from openpyxl import Workbook
        from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
        from openpyxl.utils import get_column_letter
    except Exception:
        return None

    sub = ["Length (km)", "Percentage (%)"] + (
        ["Cumulative Percentage (%)"] if include_cum else [])
    n_sub = len(sub)
    n_cols = 1 + len(groups) * n_sub

    wb = Workbook()
    ws = wb.active
    ws.title = "Flow Capacity"

    hdr_fill = PatternFill("solid", fgColor="D9D9D9")
    bold = Font(bold=True)
    italic = Font(italic=True)
    center = Alignment(horizontal="center", vertical="center", wrap_text=True)
    thin = Side(style="thin", color="000000")
    border = Border(left=thin, right=thin, top=thin, bottom=thin)

    L = get_column_letter
    ws.merge_cells(f"A1:{L(n_cols)}1")
    ws["A1"] = title
    ws["A1"].font = Font(bold=True, size=12)
    ws["A1"].alignment = center
    ws.row_dimensions[1].height = 22

    ws.merge_cells("A2:A3"); ws["A2"] = "River Flow Capacity"
    col = 2
    for g in groups:
        ws.merge_cells(f"{L(col)}2:{L(col + n_sub - 1)}2")
        ws[f"{L(col)}2"] = g["name"]
        for i, s in enumerate(sub):
            ws.cell(row=3, column=col + i, value=s)
        col += n_sub

    for r in (2, 3):
        for c in range(1, n_cols + 1):
            cell = ws.cell(row=r, column=c)
            cell.fill = hdr_fill; cell.font = bold
            cell.alignment = center; cell.border = border
    ws.row_dimensions[2].height = 20
    ws.row_dimensions[3].height = 34

    keys = ["len", "pct"] + (["cum"] if include_cum else [])
    start = 4
    for ri, (_, row) in enumerate(summary.iterrows()):
        vals = [row["ARI Class"]]
        for g in groups:
            for k in keys:
                vals.append(row[g[k]])
        is_total = str(row["ARI Class"]).lower() == "total"
        special = _is_special(row["ARI Class"])
        for ci, v in enumerate(vals):
            cell = ws.cell(row=start + ri, column=1 + ci)
            if isinstance(v, float) and not np.isfinite(v):
                v = ""
            elif isinstance(v, np.generic):
                v = v.item()
            cell.value = v
            cell.alignment = center; cell.border = border
            if is_total:
                cell.font = bold; cell.fill = hdr_fill
            elif special:
                cell.font = italic
        ws.row_dimensions[start + ri].height = 28

    ws.column_dimensions["A"].width = 30       # "200-year ARI - 100-year CCF" fits
    for c in range(2, n_cols + 1):
        ws.column_dimensions[L(c)].width = 15

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


# ──────────────────────────────────────────────────────────────────────────────
#  Styled PNG renderer
# ──────────────────────────────────────────────────────────────────────────────

def _wrap_label(label: str) -> str:
    """Break long band names ("200-year ARI - 100-year CCF") at the dash."""
    return label.replace(" - ", " -\n", 1) if len(label) > 20 and " - " in label else label


def summary_to_png(summary: pd.DataFrame, title: str, groups, *,
                   include_cum: bool = False) -> "bytes | None":
    """Render the summary as a PNG shaped like the standard deliverable.

    Cells are drawn as explicit rectangles at absolute coordinates so the group
    headers line up exactly over their sub-columns.  Uses matplotlib's Figure
    with the Agg canvas directly (no pyplot, no global state), so it is safe to
    call from a worker thread.  Returns None if matplotlib is unavailable.
    """
    try:
        from matplotlib.figure import Figure
        from matplotlib.backends.backend_agg import FigureCanvasAgg
        from matplotlib.patches import Rectangle
    except Exception:
        return None

    def _fmt(v):
        return "" if (v is None or (isinstance(v, float)
                                    and not np.isfinite(v))) else f"{v:.2f}"

    keys = ["len", "pct"] + (["cum"] if include_cum else [])
    n_sub = len(keys)
    n_grp = len(groups)
    n_dcols = n_grp * n_sub

    data_rows = []
    for _, r in summary.iterrows():
        row = [str(r["ARI Class"])]
        for g in groups:
            for k in keys:
                row.append(_fmt(r[g[k]]))
        data_rows.append(row)

    w0 = 0.16
    wc = (1.0 - w0) / n_dcols
    xedges = [0.0, w0] + [w0 + wc * (i + 1) for i in range(n_dcols)]

    n_data = len(data_rows)
    header_h = 1.0
    data_h = 0.85
    total_units = 2 * header_h + n_data * data_h
    yedges = [1.0]
    yedges.append(yedges[-1] - header_h / total_units)
    yedges.append(yedges[-1] - header_h / total_units)
    for _ in range(n_data):
        yedges.append(yedges[-1] - data_h / total_units)

    fig_w = 5.5 + 1.7 * n_dcols
    fig_h = 0.46 * (n_data + 2) + 0.9
    fig = Figure(figsize=(fig_w, fig_h))
    FigureCanvasAgg(fig)
    ax = fig.add_subplot(111)
    ax.set_xlim(0, 1); ax.set_ylim(0, 1); ax.axis("off")
    fig.suptitle(title, fontsize=14, fontweight="bold", y=0.985)

    grey = "#D9D9D9"
    grey_l = "#ECECEC"
    edge = "#444444"

    def cell(x0, x1, y0, y1, text, facecolor="white", bold=False, fs=9, italic=False):
        ax.add_patch(Rectangle((x0, y1), x1 - x0, y0 - y1,
                               facecolor=facecolor, edgecolor=edge, lw=0.8))
        ax.text((x0 + x1) / 2, (y0 + y1) / 2, text, ha="center", va="center",
                fontsize=fs, fontweight=("bold" if bold else "normal"),
                fontstyle=("italic" if italic else "normal"), wrap=True)

    yH0, yH1, yH2 = yedges[0], yedges[1], yedges[2]
    cell(xedges[0], xedges[1], yH0, yH2, "River Flow\nCapacity", grey, bold=True)
    sub_labels = (["Length\n(km)", "Percentage\n(%)"] +
                  (["Cumulative\nPercentage (%)"] if include_cum else []))
    for gi, g in enumerate(groups):
        c0 = 1 + gi * n_sub
        cell(xedges[c0], xedges[c0 + n_sub], yH0, yH1, g["name"],
             grey, bold=True, fs=10)
        for i in range(n_sub):
            cell(xedges[c0 + i], xedges[c0 + i + 1], yH1, yH2,
                 sub_labels[i], grey, bold=True, fs=8.5)

    n_total_cols = 1 + n_dcols
    for di, drow in enumerate(data_rows):
        y0 = yedges[2 + di]; y1 = yedges[3 + di]
        is_total = drow[0].lower() == "total"
        special = _is_special(drow[0])
        fc_row = grey_l if is_total else "white"
        for c in range(n_total_cols):
            text = _wrap_label(drow[c]) if c == 0 else drow[c]
            cell(xedges[c], xedges[c + 1], y0, y1, text,
                 facecolor=fc_row, bold=is_total, fs=9, italic=special)

    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=170, bbox_inches="tight",
                facecolor="white")
    return buf.getvalue()


# ──────────────────────────────────────────────────────────────────────────────
#  Per-reach artifact bundle
# ──────────────────────────────────────────────────────────────────────────────

#: Canonical bank keys accepted by the shapefile writer.
BANK_KEYS = ("min", "left", "right")

#: Longest file-name base kept.  Windows rejects paths over 260 characters, and
#: the folder and reach name are added to the base.
MAX_BASENAME = 100

DEFAULT_BASENAME = "flow_capacity"


def sanitize_basename(basename: str) -> str:
    """Sanitize a file-name base for use in file paths.

    Replaces path separators, Windows-invalid characters, and control chars
    with "_". Keeps letters, digits, spaces, "-", "_", and "." as typed.
    Cuts it to :data:`MAX_BASENAME` characters, then trims surrounding
    whitespace and dots; defaults to "flow_capacity" if nothing is left.
    """
    if not basename or not isinstance(basename, str):
        return DEFAULT_BASENAME
    s = re.sub(r'[/\\:*?"<>|]', '_', basename)
    s = re.sub(r'[\x00-\x1f]', '_', s)
    s = s[:MAX_BASENAME].strip(' \t\n\r.')
    return s if s else DEFAULT_BASENAME


def category_for(name: str) -> str:
    """Sub-folder of a file name: "Shapefile", "Excel Tables" or "CSV Details"."""
    if name.endswith((".shp", ".shx", ".dbf", ".prj", ".cpg")):
        return "Shapefile"
    if name.endswith((".xlsx", ".png")):
        return "Excel Tables"
    return "CSV Details"


def reach_artifacts(
    result: dict,
    reach: str,
    *,
    coords: "pd.DataFrame | None" = None,
    banks: "tuple[str, ...]" = ("min",),
    epsg: "int | None" = None,
    prj_wkt: "str | None" = None,
    include_detail: bool = True,
    include_summary_csv: bool = True,
    include_excel: bool = True,
    include_png: bool = True,
    include_shapefile: bool = True,
    title_lr: "str | None" = None,
    title_mb: "str | None" = None,
    basename: str = DEFAULT_BASENAME,
    stem: "str | None" = None,
) -> dict:
    """Build every export artifact for one already-classified reach.

    Returns::

        {"files":    {file_name: bytes, ...},     # no sub-folders; see category_for
         "summary":  DataFrame,
         "errors":   [str, ...],
         "features": {bank: {"polylines", "records"}}}   # for merged layers

    With the default *basename* the file names match the single-reach download
    names exactly; both table titles default to "River Flow Capacity of
    <reach>".  *stem* overrides the file stem (default ``safe_name(reach)``;
    the batch passes collision-free stems).  *coords* is the reach geometry from
    ``fc.get_reach_coordinates``; without it the shapefile is skipped and the
    reason recorded in ``errors``.
    """
    files: dict[str, bytes] = {}
    errors: list[str] = []
    features: dict[str, dict] = {}
    stem = stem or safe_name(reach)
    basename = sanitize_basename(basename)

    summary = fc.summarise_capacity(result)
    title_lr = title_lr or f"River Flow Capacity of {reach}"
    title_mb = title_mb or f"River Flow Capacity of {reach}"

    if include_detail:
        detail = build_segment_detail(result)
        files[f"{stem}_{basename}_points.csv"] = (
            detail.to_csv(index=True).encode("utf-8"))

    if include_summary_csv:
        files[f"{stem}_{basename}.csv"] = (
            summary.to_csv(index=True).encode("utf-8"))

    if include_excel:
        for suffix, title, groups in (
            ("LR", title_lr, [GROUP_LB, GROUP_RB]),
            ("MB", title_mb, [GROUP_MB]),
        ):
            xls = summary_to_excel(summary, title, groups, include_cum=False)
            if xls is None:
                errors.append("Excel renderer unavailable (openpyxl missing)")
                break
            files[f"{stem}_{basename}_{suffix}.xlsx"] = xls

    if include_png:
        for suffix, title, groups in (
            ("LR", title_lr, [GROUP_LB, GROUP_RB]),
            ("MB", title_mb, [GROUP_MB]),
        ):
            png = summary_to_png(summary, title, groups, include_cum=False)
            if png is None:
                errors.append("PNG renderer unavailable (matplotlib missing)")
                break
            files[f"{stem}_{basename}_{suffix}.png"] = png

    if include_shapefile:
        if coords is None or getattr(coords, "empty", True):
            errors.append("no planar coordinates for this reach - "
                          "shapefile skipped")
        else:
            n_seg = len(result["segments"])
            for bnk in banks:
                try:
                    feats = fc.segment_features(result, coords, bnk)
                    if "error" in feats:
                        errors.append(f"shapefile ({bnk}): {feats['error']}")
                        continue
                    dropped = n_seg - len(feats["records"])
                    if dropped:
                        errors.append(f"shapefile ({bnk}): {dropped} segment(s) lie "
                                      f"outside the reach geometry and were not written")
                    shp = fc.features_to_shapefile_bytes(
                        feats["fields"], feats["polylines"], feats["records"],
                        epsg=epsg, prj_wkt=prj_wkt)
                except Exception as exc:
                    errors.append(f"shapefile ({bnk}): {type(exc).__name__}: {exc}")
                    continue
                features[bnk] = {"polylines": feats["polylines"],
                                 "records": feats["records"]}
                base = f"{stem}_{bnk}_ARI"
                files[f"{base}.shp"] = shp["shp"]
                files[f"{base}.shx"] = shp["shx"]
                files[f"{base}.dbf"] = shp["dbf"]
                if shp.get("prj"):
                    files[f"{base}.prj"] = shp["prj"]
                if shp.get("cpg"):
                    files[f"{base}.cpg"] = shp["cpg"]

    return {"files": files, "summary": summary, "errors": errors,
            "features": features}


def write_artifacts(files: "dict[str, bytes]", outdir, *, subfolders: bool = True) -> "list[str]":
    """Write a :func:`reach_artifacts` file dict to *outdir*, into the
    Shapefile / Excel Tables / CSV Details sub-folders (or flat when
    ``subfolders`` is False).  Returns the paths written.  Raises OSError
    (e.g. PermissionError for a file open in Excel) on the first failure."""
    written = []
    for name, data in files.items():
        folder = os.path.join(str(outdir), category_for(name)) if subfolders else str(outdir)
        os.makedirs(folder, exist_ok=True)
        path = os.path.join(folder, name)
        with open(path, "wb") as f:
            f.write(data)
        written.append(path)
    return written


# ──────────────────────────────────────────────────────────────────────────────
#  Manifest
# ──────────────────────────────────────────────────────────────────────────────

def water_level_label(time_index: "int | None") -> str:
    """How the water level was taken - the wording of the manifest's "Water
    level" column and of the page's caption."""
    if time_index is None:
        return "peak (max over all timesteps)"
    if time_index == -1:
        return "last timestep"
    return f"timestep {time_index}"


MANIFEST_COLUMNS = ["Reach", "Status", "Water level", "Scale", "Segments",
                    "Total length (km)", "Outside model extent (km)",
                    "Indeterminate (km)", "No bank data (km)",
                    "Criteria resolved", "Top band", "Blank criteria",
                    "Unreadable events", "Non-monotonic segments", "Notes"]


def _class_km(result: dict, label: str) -> float:
    seg = result["segments"]
    return round(float(seg.loc[seg["min_class"] == label, "length"].sum()) / 1000.0, 3)


def _manifest_row(reach: str, result: "dict | None",
                  errors: "list[str]",
                  time_index: "int | None" = None) -> dict:
    """One QA row per reach: coverage, unreadable events, input consistency
    (the standard events' monotonicity, and each CCF run against its base),
    and which water level was classified (the peak or a single timestep)."""
    if result is None:
        return {
            "Reach": reach, "Status": "FAILED",
            "Water level": water_level_label(time_index), "Scale": "",
            "Segments": 0, "Total length (km)": np.nan,
            "Outside model extent (km)": np.nan,
            "Indeterminate (km)": np.nan, "No bank data (km)": np.nan,
            "Criteria resolved": 0,
            "Top band": "", "Blank criteria": "",
            "Unreadable events": "", "Non-monotonic segments": "",
            "Notes": "; ".join(errors) or
                     "could not classify (reach missing from results, or no "
                     "bank levels in the xns11)",
        }

    cov = fc.coverage(result)
    mono = fc.monotonicity_report(result)
    ccf = fc.ccf_consistency_report(result)
    seg = result["segments"]
    outside_km = fc.outside_extent_km(result)
    failed_ev = [fc.event_for_band(l) for l in cov["failed"]]
    notes = list(errors)
    if not mono["clean"]:
        for inv in mono["inversions"]:
            notes.append(f"{fc.event_short(inv['from'])} level exceeds "
                         f"{fc.event_short(inv['to'])} at "
                         f"{inv['count']} seg (max {inv['max_drop_m']:.3f} m)")
        for a, b in mono["identical"]:
            notes.append(f"{fc.event_short(a)} and {fc.event_short(b)} "
                         f"levels identical")
    for inv in ccf["inversions"]:
        notes.append(f"{fc.event_short(inv['to'])} level below "
                     f"{fc.event_short(inv['from'])} at {inv['count']} seg "
                     f"(max {inv['max_drop_m']:.3f} m)")
    for a, b in ccf["identical"]:
        why = ("climate-change factor not applied?" if fc.is_ccf_base_pair(a, b)
               else "same run or wrong file mapped?")
        notes.append(f"{fc.event_short(b)} and {fc.event_short(a)} levels "
                     f"identical ({why})")
    for c in ccf["unchecked"]:
        notes.append(f"info: {fc.event_short(c)} not checked (no run it must "
                     f"not fall below was read)")
    if ccf["below_200"]:
        b200 = ccf["below_200"]
        notes.append(f"info: {fc.event_short(b200['to'])} level below "
                     f"{fc.event_short(b200['from'])} at {b200['count']} seg (max "
                     f"{b200['max_drop_m']:.3f} m)")

    # "OK" must mean the deliverable is complete AND trustworthy.  An artifact
    # error, a criterion that could not be reported, an event that would not
    # read, or contradictory input files all make it something less than that -
    # a manifest that says OK next to "Unreadable events: 200-yr" is misleading.
    # A suspect CCF run counts too: its levels are in the segment detail.
    status = "OK"
    if (errors or not cov["complete"] or cov["failed"] or not mono["clean"]
            or not ccf["clean"]):
        status = "PARTIAL"
    return {
        "Reach":                  reach,
        "Status":                 status,
        "Water level":            water_level_label(time_index),
        "Scale":                  cov["scale"],
        "Segments":               int(len(seg)),
        "Total length (km)":      round(float(seg["length"].sum()) / 1000.0
                                        - outside_km, 3),
        "Outside model extent (km)": round(outside_km, 3),
        "Indeterminate (km)":     _class_km(result, fc.INDETERMINATE_LABEL),
        "No bank data (km)":      _class_km(result, fc.NO_DATA_LABEL),
        "Criteria resolved":      f"{cov['n_resolved']}/{len(cov['classes'])}",
        "Top band":               cov["top_band"] or "",
        "Blank criteria":         "; ".join(cov["unresolved"]),
        "Unreadable events":      "; ".join(fc.event_short(y)
                                            for y in failed_ev if y),
        "Non-monotonic segments": (f"{mono['n_non_monotonic']}/"
                                   f"{mono['n_checked']}"
                                   if mono["n_checked"] else ""),
        "Notes":                  "; ".join(notes),
    }


def _combined_summary_xlsx(per_reach: "dict[str, pd.DataFrame]") -> "bytes | None":
    """One workbook, one sheet per reach (plain, for cross-reach QA)."""
    if not per_reach:
        return None
    try:
        buf = io.BytesIO()
        used: set[str] = set()
        with pd.ExcelWriter(buf, engine="openpyxl") as xw:
            for reach, df in per_reach.items():
                # Excel sheet names: <=31 chars, unique ignoring case
                name = safe_name(reach)[:31] or "sheet"
                if name.lower() in used:
                    i = 2
                    while f"{name[:28]}_{i}".lower() in used:
                        i += 1
                    name = f"{name[:28]}_{i}"
                used.add(name.lower())
                df.to_excel(xw, sheet_name=name, index=False)
        return buf.getvalue()
    except Exception:
        return None


# ──────────────────────────────────────────────────────────────────────────────
#  Batch export
# ──────────────────────────────────────────────────────────────────────────────

def _safe_manifest_row(reach: str, result: "dict | None", errors: "list[str]",
                       time_index: "int | None" = None) -> dict:
    """``_manifest_row`` that never raises: a failing QA check leaves a row
    that names the reach, the reason and the problems already found."""
    try:
        return _manifest_row(reach, result, errors, time_index)
    except Exception as exc:
        row = _manifest_row(reach, None, list(errors) +
                            [f"QA checks failed: {type(exc).__name__}: {exc}"],
                            time_index)
        if result is not None:
            row["Status"] = "PARTIAL"
        return row


def batch_export(
    reaches: "list[str]",
    ari_files: "list[dict]",
    xns_file_dict: dict,
    quantity: str,
    read_reach_profile: Callable,
    get_marker_levels_for_reach: Callable,
    *,
    outdir=None,
    make_zip: bool = False,
    zip_path=None,
    ref_file_dict: "dict | None" = None,
    read_all_profiles: "Callable | None" = None,
    subdivisions: int = 5,
    time_index: "int | None" = None,
    banks: "tuple[str, ...]" = ("min",),
    epsg: "int | None" = None,
    prj_wkt: "str | None" = None,
    include_detail: bool = True,
    include_summary_csv: bool = True,
    include_excel: bool = True,
    include_png: bool = True,
    include_shapefile: bool = True,
    merged_shapefile: bool = True,
    title_mb: "str | None" = None,
    basename: str = DEFAULT_BASENAME,
    progress: "Callable | None" = None,
    cancel: "Callable[[], bool] | None" = None,
) -> dict:
    """Classify every reach in *reaches* and write all artifacts.

    Output goes to the folder *outdir* (created if needed) in the layout of the
    module docstring and/or into a .zip: ``make_zip=True`` writes
    ``<outdir>/<basename>_export.zip`` (or *zip_path*); with no *outdir* the zip
    is built in memory and returned as ``"zip"`` bytes.  Parameters mirror
    ``fc.classify_overtopping`` plus the artifact switches of
    :func:`reach_artifacts`; ``merged_shapefile`` adds
    ``Shapefile/all_reaches_<bank>_ARI.*`` (every exported reach in one layer,
    REACH field) when more than one reach was written.  *ref_file_dict*
    supplies the reach geometry (default: the first mapped file that has
    coordinates for the reach).

    *progress(index, total, reach)* is called before each reach (and once with
    ``(total, total, "")`` at the end); *cancel()*, polled before each reach, or
    a *progress* callback returning ``True`` stops the batch cleanly: reaches
    done so far are kept and the manifest/workbook are still written
    (``"cancelled": True``).  Callback exceptions are swallowed.  Run it in a
    worker thread; nothing here touches Tk.

    A reach that cannot be classified is recorded in the manifest and skipped;
    one bad reach, or a file that cannot be written, never aborts the batch.

    Returns::

        {"manifest": DataFrame, "n_ok", "n_partial", "n_failed": int,
         "cancelled": bool, "outdir": str | None, "zip_path": str | None,
         "zip": bytes | None,          # only for an in-memory zip
         "files": [relative path, ...], "errors": [str, ...]}
    """
    basename = sanitize_basename(basename)
    reaches = list(dict.fromkeys(reaches))
    stems = unique_stems(reaches, basename)
    banks = [b for b in BANK_KEYS if b in set(banks)] or ["min"]
    errors: list[str] = []
    if epsg is not None and not prj_wkt and not fc.epsg_supported(epsg):
        errors.append(f"EPSG {epsg} is not in the built-in projection list, so no .prj "
                      "was written - assign the coordinate system in GIS.")

    if outdir is not None:
        outdir = os.fspath(outdir)
        os.makedirs(outdir, exist_ok=True)
    zbuf = None
    zf = None
    zpath = None
    if make_zip:
        if outdir is not None or zip_path is not None:
            zpath = os.fspath(zip_path) if zip_path else os.path.join(outdir, f"{basename}_export.zip")
            zf = zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED)
        else:
            zbuf = io.BytesIO()
            zf = zipfile.ZipFile(zbuf, "w", zipfile.ZIP_DEFLATED)

    written: list[str] = []

    def emit(rel: str, data: bytes) -> None:
        if outdir is not None:
            path = os.path.join(outdir, *rel.split("/"))
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "wb") as f:
                f.write(data)
        if zf is not None:
            zf.writestr(rel, data)
        written.append(rel)

    def call(cb, *a):
        if cb is None:
            return None
        try:
            return cb(*a)
        except Exception:
            return None

    if ref_file_dict is None and ari_files:
        ref_file_dict = ari_files[0].get("file_dict")

    rows: list[dict] = []
    per_reach_summary: dict[str, pd.DataFrame] = {}
    merged = {b: {"polylines": [], "records": []} for b in banks}
    n_ok = n_partial = n_failed = 0
    cancelled = False
    total = len(reaches)

    try:
        for i, reach in enumerate(reaches):
            if call(cancel) is True:
                cancelled = True
                break
            if call(progress, i, total, reach) is True:
                cancelled = True
                break

            try:
                result = fc.classify_overtopping(
                    reach, ari_files, xns_file_dict, quantity,
                    read_reach_profile, get_marker_levels_for_reach,
                    subdivisions=subdivisions, time_index=time_index,
                    read_all_profiles=read_all_profiles)
            except Exception as exc:
                rows.append(_manifest_row(
                    reach, None, [f"{type(exc).__name__}: {exc}"], time_index))
                n_failed += 1
                continue

            if result is None:
                rows.append(_manifest_row(reach, None, [], time_index))
                n_failed += 1
                continue

            coords = None
            if include_shapefile:
                candidates = ([ref_file_dict] if ref_file_dict is not None else []) + \
                             [f.get("file_dict") for f in ari_files
                              if f.get("file_dict") is not ref_file_dict]
                for fd in candidates:
                    try:
                        coords = fc.get_reach_coordinates(fd, reach)
                    except Exception:
                        coords = None
                    if coords is not None and not coords.empty:
                        break

            try:
                built = reach_artifacts(
                    result, reach, coords=coords, banks=banks,
                    epsg=epsg, prj_wkt=prj_wkt,
                    include_detail=include_detail,
                    include_summary_csv=include_summary_csv,
                    include_excel=include_excel,
                    include_png=include_png,
                    include_shapefile=include_shapefile,
                    title_mb=title_mb, basename=basename, stem=stems[reach])
            except Exception as exc:
                rows.append(_safe_manifest_row(
                    reach, result, [f"artifact build failed: "
                                    f"{type(exc).__name__}: {exc}"],
                    time_index))
                n_failed += 1
                continue

            problems = list(built["errors"])
            for name, data in built["files"].items():
                try:
                    emit(f"{category_for(name)}/{name}", data)
                except Exception as exc:
                    problems.append(f"{name} not written - {type(exc).__name__}: {exc}")
            per_reach_summary[reach] = built["summary"]
            for b, feats in built["features"].items():
                merged[b]["polylines"].extend(feats["polylines"])
                merged[b]["records"].extend(feats["records"])

            row = _safe_manifest_row(reach, result, problems, time_index)
            rows.append(row)
            if row["Status"] == "OK":
                n_ok += 1
            else:
                n_partial += 1

        if include_shapefile and merged_shapefile and len(per_reach_summary) > 1:
            for b, feats in merged.items():
                if not feats["polylines"]:
                    continue
                try:
                    shp = fc.features_to_shapefile_bytes(
                        list(fc.SHAPEFILE_FIELDS), feats["polylines"], feats["records"],
                        epsg=epsg, prj_wkt=prj_wkt)
                    for ext in ("shp", "shx", "dbf", "prj", "cpg"):
                        if shp.get(ext):
                            emit(f"Shapefile/all_reaches_{b}_ARI.{ext}", shp[ext])
                except Exception as exc:
                    errors.append(f"merged {b} layer not written - {type(exc).__name__}: {exc}")

        manifest = pd.DataFrame(rows, columns=MANIFEST_COLUMNS)
        try:
            emit("_manifest.csv", manifest.to_csv(index=False).encode("utf-8"))
        except Exception as exc:
            errors.append(f"_manifest.csv not written - {type(exc).__name__}: {exc}")
        combined = _combined_summary_xlsx(per_reach_summary)
        if combined:
            try:
                emit("_all_reaches_summary.xlsx", combined)
            except Exception as exc:
                errors.append(f"_all_reaches_summary.xlsx not written - {type(exc).__name__}: {exc}")
    finally:
        if zf is not None:
            zf.close()

    call(progress, total, total, "")
    return {
        "manifest":  manifest,
        "n_ok":      n_ok,
        "n_partial": n_partial,
        "n_failed":  n_failed,
        "cancelled": cancelled,
        "outdir":    outdir,
        "zip_path":  zpath,
        "zip":       zbuf.getvalue() if zbuf is not None else None,
        "files":     written,
        "errors":    errors,
    }


def batch_export_zip(reaches, ari_files, xns_file_dict, quantity,
                     read_reach_profile, get_marker_levels_for_reach, **kw) -> dict:
    """In-memory variant (the Streamlit API): :func:`batch_export` with
    ``make_zip=True`` and no folder.  Returns its dict (the bytes in ``"zip"``)."""
    kw.pop("outdir", None)
    kw.pop("zip_path", None)
    kw["make_zip"] = True
    return batch_export(reaches, ari_files, xns_file_dict, quantity,
                        read_reach_profile, get_marker_levels_for_reach, **kw)
