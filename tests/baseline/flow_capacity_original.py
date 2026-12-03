"""
utils/flow_capacity.py
======================

River-flow-capacity ("overtopping") analysis for the MIKE Results Analyzer.

Given a set of MIKE 1D result files — one per return period (ARI) — plus an
.xns11 cross-section file for bank levels, this module determines, for every
short segment along a reach, the *lowest* ARI at which the peak water level
first overtops each bank.  It then summarises the result into a table shaped
exactly like the standard "River Flow Capacity" deliverable (length, % of
total length, cumulative %, split by left and right bank), and can export the
classified segments as a GIS line shapefile.

Method (as specified by the user)
---------------------------------
1. Bank level source : marker 1 (left) and marker 3 (right) from the .xns11.
2. Segment rule      : the gap between consecutive cross-sections is divided
                       into 5 equal sub-segments; overtopping is evaluated at
                       each sub-segment (using its midpoint chainage).
3. ARI mapping       : the user loads one result file per return period and
                       labels each with its ARI class.

The capacity class of a segment is the LOWEST ARI whose peak water level
exceeds the bank crest at that segment.  If no loaded ARI overtops it, the
segment is classed "> <largest ARI>" (i.e. it still has capacity beyond the
largest modelled event).

This module is deliberately self-contained (only numpy / pandas plus the
two reader functions passed in) so it can be dropped in without touching
utils/__init__.py.
"""

from __future__ import annotations
import numpy as np
import pandas as pd


# ──────────────────────────────────────────────────────────────────────────────
#  ARI ordering helpers
# ──────────────────────────────────────────────────────────────────────────────

# Canonical ordered list of ARI class labels used in the standard table.
STANDARD_ARI_CLASSES = [
    "< 2-year ARI",
    "2-5 year ARI",
    "5-10 year ARI",
    "10-20 year ARI",
    "20-50 year ARI",
    "50-100 year ARI",
    "100-200 year ARI",
    "> 200-year ARI",
]

# The floor class — assigned when a bank is below even the lowest flow result.
BELOW_FLOOR_LABEL = STANDARD_ARI_CLASSES[0]          # "< 2-year ARI"

# The bands the user can TAG a result file with (the floor is computed, never
# tagged — there is no "< 2-year" result file, only the computed classification).
SELECTABLE_ARI_BANDS = STANDARD_ARI_CLASSES[1:]      # "2-5 year ARI" … "> 200-year ARI"

# Representative ordinal for each standard band, used as the x-axis when
# interpolating a water level for a band that has no result file mapped to it.
_BAND_ORDINAL = {lbl: i for i, lbl in enumerate(STANDARD_ARI_CLASSES)}


def _class_below(label: str) -> str:
    """
    The standard ARI class immediately BELOW (more frequent than) *label*.

    A bank whose lowest overtopping result is the file tagged *label* is
    classed one band lower, because all we know is that it overtops somewhere
    between the next-more-frequent event and this one.  The floor wraps to
    "< 2-year ARI".  Non-standard / custom labels are returned unchanged so the
    legacy behaviour still applies to free-form tags.
    """
    if label in _BAND_ORDINAL:
        i = _BAND_ORDINAL[label]
        return STANDARD_ARI_CLASSES[i - 1] if i > 0 else STANDARD_ARI_CLASSES[0]
    return label


def ari_sort_key(label: str) -> float:
    """
    Return a numeric sort key for an ARI label so that result files can be
    ordered from most frequent (smallest ARI) to rarest (largest ARI),
    regardless of how the user typed the label.

    Examples that all sort correctly:
        "2 year", "2-yr", "ARI 2", "Q2"           -> 2
        "100-year", "100 yr ARI"                   -> 100
        "5-10 year ARI"                            -> 5  (uses the FIRST number)
    """
    import re
    nums = re.findall(r"\d+(?:\.\d+)?", str(label))
    if not nums:
        return float("inf")
    return float(nums[0])


def _beyond_label(largest_lbl: str) -> str:
    """
    Label for segments not overtopped by any loaded ARI ("still has capacity").

    If the largest loaded class is already open-ended (starts with '>' or
    contains 'greater'), reuse it as-is so we don't get a doubled '> > ...'.
    Otherwise prefix with '> '.
    """
    s = str(largest_lbl).strip()
    if s.startswith(">") or "greater" in s.lower():
        return s
    return f"> {s}"


def _col_or_nan(values, n: int):
    """Return a length-n numpy array from a list that may be None."""
    if values is None:
        return np.full(n, np.nan)
    arr = np.asarray(values, dtype=float)
    if arr.size != n:
        out = np.full(n, np.nan)
        out[:min(n, arr.size)] = arr[:min(n, arr.size)]
        return out
    return arr


# ──────────────────────────────────────────────────────────────────────────────
#  Segment construction
# ──────────────────────────────────────────────────────────────────────────────

def build_points(xns_chainages: list[float],
                 subdivisions: int = 5) -> pd.DataFrame:
    """
    Build the ordered list of POINTS along the reach: every cross-section
    chainage plus the interpolated chainages that divide each gap into
    *subdivisions* equal parts.

    For cross-sections [0, 1000] with subdivisions=5 this yields points at
    0, 200, 400, 600, 800, 1000 (the 4 interior interpolated points plus the
    two cross-section ends).

    Returns a DataFrame with:
        chainage     — point chainage (m)
        cum_dist     — cumulative distance from the reach start (= chainage
                        relative to the first point)
        length       — distance from this point to the NEXT point (0 for the
                        last point)
        is_xsection  — True if this point is an actual cross-section chainage
    """
    chs = sorted(float(c) for c in xns_chainages)
    pts = []
    xs_set = set(chs)
    for a, b in zip(chs[:-1], chs[1:]):
        if b <= a:
            continue
        step = (b - a) / subdivisions
        for k in range(subdivisions):       # include start, exclude end here
            pts.append(a + k * step)
    pts.append(chs[-1])                      # final cross-section chainage
    # de-duplicate while preserving order (floating tolerance)
    uniq = []
    for p in pts:
        if not uniq or abs(p - uniq[-1]) > 1e-6:
            uniq.append(p)

    start = uniq[0]
    rows = []
    for i, ch in enumerate(uniq):
        nxt = uniq[i + 1] if i + 1 < len(uniq) else ch
        rows.append({
            "chainage":    ch,
            "cum_dist":    ch - start,
            "length":      max(nxt - ch, 0.0),
            "is_xsection": any(abs(ch - x) < 1e-6 for x in xs_set),
        })
    return pd.DataFrame(rows)


def points_ari_wl(result: dict) -> pd.DataFrame:
    """
    For every point along the reach, return the interpolated peak water level
    for EACH standard ARI band (all eight, "< 2-year ARI" … "> 200-year ARI").

    Bands that have a result file mapped to them use that file's
    chainage-interpolated water level directly (already stored on the points as
    ``wl::<label>``).  Bands with no mapped file are filled by interpolating
    across the loaded bands (linear in band order — i.e. from the nearest
    available return periods); outside the loaded range the nearest loaded
    value is carried across.

    Returns a DataFrame indexed like ``result["points"]`` with one column per
    standard band label.  Cells are NaN only where no loaded band had a finite
    water level at that point.
    """
    points = result["points"]
    used = [l for l in result.get("ari_labels", []) if f"wl::{l}" in points.columns]
    n = len(points)

    # Loaded standard bands provide the (x = band ordinal, y = WL) anchors.
    anchor_labels = [l for l in used if l in _BAND_ORDINAL]
    anchor_labels = sorted(anchor_labels, key=lambda l: _BAND_ORDINAL[l])

    out = pd.DataFrame(index=points.index)

    # If no standard bands were loaded, just echo whatever loaded columns exist
    # under their own names and leave the rest NaN (nothing to interpolate on).
    if not anchor_labels:
        for band in STANDARD_ARI_CLASSES:
            col = f"wl::{band}"
            out[band] = (points[col].to_numpy(dtype=float)
                         if col in points.columns else np.full(n, np.nan))
        return out

    anchor_x = np.array([_BAND_ORDINAL[l] for l in anchor_labels], dtype=float)
    anchor_y = np.column_stack([points[f"wl::{l}"].to_numpy(dtype=float)
                                for l in anchor_labels])          # (n_points, n_anchor)
    target_x = np.array([_BAND_ORDINAL[b] for b in STANDARD_ARI_CLASSES],
                        dtype=float)

    cols = {b: np.full(n, np.nan) for b in STANDARD_ARI_CLASSES}
    for i in range(n):
        ys = anchor_y[i]
        finite = np.isfinite(ys)
        if not finite.any():
            continue
        xs_i, ys_i = anchor_x[finite], ys[finite]
        # np.interp needs ascending x and clamps (nearest) outside the range.
        vals = np.interp(target_x, xs_i, ys_i)
        for j, b in enumerate(STANDARD_ARI_CLASSES):
            cols[b][i] = vals[j]

    for b in STANDARD_ARI_CLASSES:
        out[b] = cols[b]
    return out


def build_segments(xns_chainages: list[float],
                   subdivisions: int = 5) -> pd.DataFrame:
    """
    Divide the gaps between consecutive cross-section chainages into
    *subdivisions* equal parts.

    Returns a DataFrame with one row per sub-segment:
        ch_start, ch_end, ch_mid, length

    For cross-sections at [0, 1000] with subdivisions=5 this yields 5 segments
    of length 200 each, with midpoints at 100, 300, 500, 700, 900.
    """
    chs = sorted(float(c) for c in xns_chainages)
    rows = []
    for a, b in zip(chs[:-1], chs[1:]):
        if b <= a:
            continue
        step = (b - a) / subdivisions
        for k in range(subdivisions):
            s = a + k * step
            e = a + (k + 1) * step
            rows.append({"ch_start": s,
                         "ch_end":   e,
                         "ch_mid":   (s + e) / 2.0,
                         "length":   e - s})
    return pd.DataFrame(rows)


# ──────────────────────────────────────────────────────────────────────────────
#  Core classification
# ──────────────────────────────────────────────────────────────────────────────

def classify_overtopping(
    reach_name: str,
    ari_files: list[dict],
    xns_file_dict: dict,
    quantity: str,
    read_reach_profile,
    get_marker_levels_for_reach,
    subdivisions: int = 5,
    time_index: int = -1,
) -> "dict | None":
    """
    Build the segment-level overtopping classification for one reach.

    Parameters
    ----------
    reach_name   : the reach to analyse.
    ari_files    : ordered list of dicts, one per return period, each:
                       { "label": "10-20 year ARI",
                         "file_dict": <res1d file_dict>,
                         "ari": 10.0 }            # numeric sort value
                   The list should be sorted ascending by ARI before calling,
                   but this function will sort defensively as well.
    xns_file_dict: the loaded .xns11 file_dict (bank levels via markers).
    quantity     : the water-level quantity name (e.g. "Water Level").
    read_reach_profile          : loaders.read_reach_profile (injected).
    get_marker_levels_for_reach : loaders.get_marker_levels_for_reach (injected).
    subdivisions : sub-segments per cross-section gap (default 5).
    time_index   : timestep to read the profile at. -1 = use the temporal
                   maximum (peak) computed across all timesteps if available;
                   otherwise the last timestep.

    Returns
    -------
    dict with:
        "segments"  : DataFrame (ch_start, ch_end, ch_mid, length,
                       left_bank, right_bank, wl_<label>..., left_class,
                       right_class)
        "ari_labels": ordered ARI labels actually used
        "reach"     : reach_name
    or None if the profile/markers could not be read.
    """
    # Order the ARI files ascending (most frequent first)
    files = sorted(ari_files, key=lambda d: d.get("ari", ari_sort_key(d["label"])))
    ari_labels = [f["label"] for f in files]
    if not files:
        return None

    # ── 1. Peak water-level profile for each ARI file ────────────────────────
    #    We read the profile and align to a common chainage axis.
    wl_profiles: dict[str, pd.DataFrame] = {}
    for f in files:
        prof = _read_peak_profile(read_reach_profile, f["file_dict"],
                                  reach_name, quantity, time_index)
        if prof is None or prof.empty:
            continue
        wl_profiles[f["label"]] = prof

    if not wl_profiles:
        return None

    # ── 2. Cross-section chainages → points & segments ───────────────────────
    #    Use the xns11 chainages to define the cross-section spacing.
    marker0 = get_marker_levels_for_reach(xns_file_dict, reach_name, None)
    xns_ch = marker0.get("chainages") or []
    if len(xns_ch) < 2:
        # fall back to the result-file chainages if xns spacing unavailable
        any_prof = next(iter(wl_profiles.values()))
        xns_ch = sorted(any_prof["chainage"].tolist())
    if len(xns_ch) < 2:
        return None

    points = build_points(xns_ch, subdivisions=subdivisions)
    segments = build_segments(xns_ch, subdivisions=subdivisions)
    if points.empty or segments.empty:
        return None

    pt_ch  = points["chainage"].tolist()
    seg_mid = segments["ch_mid"].tolist()

    # ── 3. Bed + bank levels interpolated onto the POINTS ────────────────────
    pm = get_marker_levels_for_reach(xns_file_dict, reach_name, pt_ch)
    points["bed"]        = _col_or_nan(pm.get("bed"),        len(points))
    points["left_bank"]  = _col_or_nan(pm.get("left_bank"),  len(points))
    points["right_bank"] = _col_or_nan(pm.get("right_bank"), len(points))

    # Minimum bank (the side water overtops first) per point
    lb = points["left_bank"].to_numpy(dtype=float)
    rb = points["right_bank"].to_numpy(dtype=float)
    min_level = np.where(np.nan_to_num(lb, nan=np.inf) <= np.nan_to_num(rb, nan=np.inf),
                         lb, rb)
    min_side = np.where(np.nan_to_num(lb, nan=np.inf) <= np.nan_to_num(rb, nan=np.inf),
                        "LB", "RB")
    # where both NaN, blank the side
    both_nan = ~np.isfinite(lb) & ~np.isfinite(rb)
    min_side = np.where(both_nan, "", min_side)
    points["min_bank"]      = min_level
    points["min_bank_side"] = min_side

    # ── 4. Bank levels + water levels on the SEGMENT midpoints ───────────────
    msg = get_marker_levels_for_reach(xns_file_dict, reach_name, seg_mid)
    segments["left_bank"]  = _col_or_nan(msg.get("left_bank"),  len(segments))
    segments["right_bank"] = _col_or_nan(msg.get("right_bank"), len(segments))

    for label, prof in wl_profiles.items():
        ch  = prof["chainage"].to_numpy(dtype=float)
        wl  = prof[prof.columns[1]].to_numpy(dtype=float)
        order = np.argsort(ch)
        segments[f"wl::{label}"] = np.interp(seg_mid, ch[order], wl[order],
                                             left=np.nan, right=np.nan)
        # also record water level on points (for the detail table)
        points[f"wl::{label}"] = np.interp(pt_ch, ch[order], wl[order],
                                           left=np.nan, right=np.nan)

    # ── 5. Classify each SEGMENT: lowest ARI that overtops each bank ─────────
    used_labels = [lbl for lbl in ari_labels if lbl in wl_profiles]
    largest_lbl = used_labels[-1]
    beyond_lbl  = _beyond_label(largest_lbl)

    # The class assigned when a given loaded band is the FIRST (lowest) result
    # to overtop a bank is the standard band IMMEDIATELY BELOW that band's
    # label.  This makes the new "< 2-year ARI" floor reachable: a bank that is
    # below even the lowest flow result (the "2-5 year ARI" file) is classed
    # "< 2-year ARI" — i.e. it overtops more frequently than the smallest
    # modelled event.  (See _class_below.)
    class_for_label = {lbl: _class_below(lbl) for lbl in used_labels}

    def classify(frame: pd.DataFrame, bank_col: str) -> list[str]:
        classes = []
        for _, row in frame.iterrows():
            bank = row[bank_col]
            cls = beyond_lbl                   # default: capacity beyond all ARIs
            if not np.isfinite(bank):
                cls = "unknown"
            else:
                for lbl in used_labels:
                    wl = row.get(f"wl::{lbl}", np.nan)
                    if np.isfinite(wl) and wl >= bank:
                        cls = class_for_label[lbl]   # band BELOW this file's label
                        break
            classes.append(cls)
        return classes

    segments["left_class"]  = classify(segments, "left_bank")
    segments["right_class"] = classify(segments, "right_bank")

    # Minimum-bank level + side for the SEGMENTS (the side that overtops first).
    slb = segments["left_bank"].to_numpy(dtype=float)
    srb = segments["right_bank"].to_numpy(dtype=float)
    seg_min = np.where(np.nan_to_num(slb, nan=np.inf) <= np.nan_to_num(srb, nan=np.inf),
                       slb, srb)
    seg_side = np.where(np.nan_to_num(slb, nan=np.inf) <= np.nan_to_num(srb, nan=np.inf),
                        "LB", "RB")
    seg_side = np.where(~np.isfinite(slb) & ~np.isfinite(srb), "", seg_side)
    segments["min_bank"]      = seg_min
    segments["min_bank_side"] = seg_side

    # Point-level classes too (handy in the detail table / shapefile vertices)
    points["left_class"]  = classify(points, "left_bank")
    points["right_class"] = classify(points, "right_bank")

    # Capacity = the class of whichever bank is the MINIMUM (overtops first).
    def _min_class(frame: pd.DataFrame) -> np.ndarray:
        side = frame["min_bank_side"].astype(str).to_numpy()
        lc = frame["left_class"].astype(str).to_numpy()
        rc = frame["right_class"].astype(str).to_numpy()
        return np.where(side == "RB", rc, lc)

    segments["min_class"] = _min_class(segments)
    points["min_class"]   = _min_class(points)

    return {
        "segments":   segments,
        "points":     points,
        "ari_labels": used_labels,
        "reach":      reach_name,
    }


def _read_peak_profile(read_reach_profile, file_dict, reach_name,
                       quantity, time_index):
    """
    Read a reach profile representing the PEAK (maximum) water level.

    If time_index == -1, attempt to read every timestep and take the
    column-wise maximum; otherwise read the single requested timestep.
    Falls back gracefully to the last timestep.
    """
    if time_index is not None and time_index >= 0:
        return read_reach_profile(file_dict, reach_name, quantity, time_index)

    # Peak: try reading several timesteps and taking the max per chainage.
    # read_reach_profile only returns one timestep, so we probe the number of
    # timesteps from metadata and sample them, taking the elementwise max.
    meta = file_dict.get("metadata", {})
    n_ts = int(meta.get("n_timesteps", 0) or 0)

    # Single read (last timestep) as the baseline
    base = read_reach_profile(file_dict, reach_name, quantity, -1)
    if base is None or base.empty:
        # try first timestep
        base = read_reach_profile(file_dict, reach_name, quantity, 0)
    if base is None or base.empty:
        return None

    if n_ts <= 1:
        return base

    # Sample up to ~40 timesteps across the run for the peak envelope
    qcol = base.columns[1]
    peak = base.copy()
    sample_idx = sorted(set(
        int(round(i)) for i in np.linspace(0, n_ts - 1, min(n_ts, 40))
    ))
    for ti in sample_idx:
        prof = read_reach_profile(file_dict, reach_name, quantity, ti)
        if prof is None or prof.empty:
            continue
        # align on chainage and take elementwise max
        if len(prof) == len(peak) and np.allclose(
                prof["chainage"].to_numpy(dtype=float),
                peak["chainage"].to_numpy(dtype=float), atol=1e-6):
            peak[qcol] = np.maximum(peak[qcol].to_numpy(dtype=float),
                                    prof[qcol].to_numpy(dtype=float))
        else:
            # chainage mismatch — interpolate onto the baseline axis
            pch = prof["chainage"].to_numpy(dtype=float)
            pwl = prof[prof.columns[1]].to_numpy(dtype=float)
            order = np.argsort(pch)
            interp = np.interp(peak["chainage"].to_numpy(dtype=float),
                               pch[order], pwl[order],
                               left=np.nan, right=np.nan)
            peak[qcol] = np.fmax(peak[qcol].to_numpy(dtype=float), interp)
    return peak


# ──────────────────────────────────────────────────────────────────────────────
#  Summary table (shaped like the standard River Flow Capacity table)
# ──────────────────────────────────────────────────────────────────────────────

def summarise_capacity(result: dict) -> pd.DataFrame:
    """
    Turn the segment classification into the standard summary table.

    Returns a DataFrame with a row per ARI class (in canonical order, only
    including classes that are relevant given the loaded ARIs) plus a Total
    row, and these columns:

        ARI Class,
        LB Length (km), LB %, LB Cumulative %,
        RB Length (km), RB %, RB Cumulative %

    Lengths are converted to kilometres (model units assumed metres).
    """
    seg = result["segments"]
    used = result["ari_labels"]
    largest_lbl = used[-1] if used else None
    beyond_lbl  = _beyond_label(largest_lbl) if largest_lbl else "> max ARI"

    # The classes that can appear, in canonical order.  Because each loaded band
    # classifies a bank one band lower (see _class_below), the producible
    # standard classes run from the floor "< 2-year ARI" up to the band just
    # below the largest loaded file, then the open-ended "beyond" class.
    if largest_lbl in _BAND_ORDINAL:
        top_idx = _BAND_ORDINAL[largest_lbl]
        ordered_classes = list(STANDARD_ARI_CLASSES[:top_idx])   # floor … below-top
        if beyond_lbl not in ordered_classes:
            ordered_classes.append(beyond_lbl)
    else:
        # Custom / non-standard largest label → fall back to legacy listing.
        ordered_classes = list(used)
        if beyond_lbl not in ordered_classes:
            ordered_classes = ordered_classes + [beyond_lbl]

    total_len = seg["length"].sum()

    def bank_breakdown(class_col: str) -> pd.DataFrame:
        # length per class
        grp = (seg.groupby(class_col)["length"].sum()
                  .reindex(ordered_classes, fill_value=0.0))
        length_km = grp / 1000.0
        pct = (grp / total_len * 100.0) if total_len > 0 else grp * 0.0
        cum = pct.cumsum()
        return pd.DataFrame({"length_km": length_km, "pct": pct, "cum": cum})

    lb = bank_breakdown("left_class")
    rb = bank_breakdown("right_class")
    mb = bank_breakdown("min_class")

    rows = []
    for cls in ordered_classes:
        rows.append({
            "ARI Class":          cls,
            "LB Length (km)":     round(float(lb.loc[cls, "length_km"]), 2),
            "LB %":               round(float(lb.loc[cls, "pct"]), 2),
            "LB Cumulative %":    round(float(lb.loc[cls, "cum"]), 2),
            "RB Length (km)":     round(float(rb.loc[cls, "length_km"]), 2),
            "RB %":               round(float(rb.loc[cls, "pct"]), 2),
            "RB Cumulative %":    round(float(rb.loc[cls, "cum"]), 2),
            "MB Length (km)":     round(float(mb.loc[cls, "length_km"]), 2),
            "MB %":               round(float(mb.loc[cls, "pct"]), 2),
            "MB Cumulative %":    round(float(mb.loc[cls, "cum"]), 2),
        })

    # Total row
    rows.append({
        "ARI Class":          "Total",
        "LB Length (km)":     round(float(lb["length_km"].sum()), 2),
        "LB %":               round(float(lb["pct"].sum()), 2),
        "LB Cumulative %":    np.nan,
        "RB Length (km)":     round(float(rb["length_km"].sum()), 2),
        "RB %":               round(float(rb["pct"].sum()), 2),
        "RB Cumulative %":    np.nan,
        "MB Length (km)":     round(float(mb["length_km"].sum()), 2),
        "MB %":               round(float(mb["pct"].sum()), 2),
        "MB Cumulative %":    np.nan,
    })

    return pd.DataFrame(rows)


# ──────────────────────────────────────────────────────────────────────────────
#  Reach coordinate extraction (for the shapefile)
# ──────────────────────────────────────────────────────────────────────────────

def get_reach_coordinates(file_dict: dict, reach_name: str) -> "pd.DataFrame | None":
    """
    Extract the planar geometry of a reach as a chainage→(x, y) table so that
    classified segments can be placed in space for the shapefile.

    Tries several mikeio1d access patterns (the library version on the user's
    machine determines which one works), each wrapped defensively.

    Returns a DataFrame with columns [chainage, x, y] sorted by chainage,
    or None if no geometry could be extracted.
    """
    obj = file_dict.get("obj")
    if obj is None or file_dict.get("type") != "res1d_type":
        return None

    reaches = getattr(obj, "reaches", None)
    reach = _safe_get(reaches, reach_name) if reaches is not None else None

    # ── Strategy A — high-level ReachGeometry (mikeio1d ≥ 1.x) ───────────────
    #   reach.geometry is a ReachGeometry whose .points carry chainage + x + y
    #   (digipoints use .M for chainage, gridpoints use .Chainage; the library
    #   merges and sorts them for us).  to_shapely() is the fallback.
    if reach is not None:
        try:
            geom = getattr(reach, "geometry", None)
            if geom is not None:
                pts = getattr(geom, "points", None)
                if pts:
                    ch = [float(getattr(p, "chainage")) for p in pts]
                    xs = [float(getattr(p, "x")) for p in pts]
                    ys = [float(getattr(p, "y")) for p in pts]
                    df = _coords_df_from_lists(ch, xs, ys)
                    if df is not None:
                        return df
                # fallback: a shapely LineString (loses true chainage → synth)
                to_shp = getattr(geom, "to_shapely", None)
                if callable(to_shp):
                    df = _linestring_to_chainage_df(to_shp())
                    if df is not None and not df.empty:
                        return df
                # very old: geometry.coords
                coords = getattr(geom, "coords", None)
                if coords is not None:
                    pts = list(coords)
                    if pts:
                        xs = [p[0] for p in pts]; ys = [p[1] for p in pts]
                        return pd.DataFrame({"chainage": _chainage_from_xy(xs, ys),
                                             "x": xs, "y": ys})
        except Exception:
            pass

    # ── Strategy B — raw .NET IRes1DReach DigiPoints / GridPoints ────────────
    #   This is the version-independent path: it reads the underlying MIKE 1D
    #   objects directly, so it works for both .res1d and .res11 regardless of
    #   the mikeio1d wrapper version (0.4.x … 1.x).  A reach name can map to
    #   several IRes1DReach segments; all are concatenated.
    try:
        net_reaches = _dotnet_reaches_for(obj, reach, reach_name)
        if net_reaches:
            df = _points_from_dotnet_reaches(net_reaches)
            if df is not None and not df.empty:
                return df
    except Exception:
        pass

    # ── Strategy C — to_geopandas() on the result / reaches collection ───────
    for src in (getattr(obj, "reaches", None), obj,
                getattr(obj, "network", None)):
        if src is None:
            continue
        for meth in ("to_geopandas", "to_geopandas_reaches"):
            fn = getattr(src, meth, None)
            if not callable(fn):
                continue
            try:
                gdf = fn()
                row = _match_geo_row(gdf, reach_name)
                if row is not None:
                    df = _linestring_to_chainage_df(row.geometry)
                    if df is not None and not df.empty:
                        return df
            except Exception:
                continue

    return None


# ──────────────────────────────────────────────────────────────────────────────
#  Reach-coordinate helpers
# ──────────────────────────────────────────────────────────────────────────────

def _coords_df_from_lists(ch, xs, ys) -> "pd.DataFrame | None":
    """Assemble + clean a chainage→(x,y) table: drop bad/zero points, sort,
    de-duplicate.  Falls back to a synthetic chainage if the supplied chainages
    are unusable (all equal / non-finite)."""
    ch = np.asarray(ch, dtype=float)
    xs = np.asarray(xs, dtype=float)
    ys = np.asarray(ys, dtype=float)
    n = min(len(ch), len(xs), len(ys))
    if n == 0:
        return None
    ch, xs, ys = ch[:n], xs[:n], ys[:n]

    # keep points with finite, non-(0,0) coordinates
    good = np.isfinite(xs) & np.isfinite(ys) & ~((xs == 0.0) & (ys == 0.0))
    if good.sum() < 2:
        return None
    ch, xs, ys = ch[good], xs[good], ys[good]

    # if chainage is unusable, synthesize from cumulative planar distance
    if not np.isfinite(ch).all() or np.unique(ch).size < 2:
        ch = np.asarray(_chainage_from_xy(xs, ys), dtype=float)

    df = pd.DataFrame({"chainage": ch, "x": xs, "y": ys})
    df = (df.drop_duplicates(subset=["chainage", "x", "y"])
            .sort_values("chainage")
            .reset_index(drop=True))
    return df if len(df) >= 2 else None


def _dotnet_reaches_for(obj, reach, reach_name: str) -> list:
    """Return the underlying .NET IRes1DReach objects for *reach_name*.

    Works across mikeio1d versions:
      • 1.x ResultReach exposes ``.res1d_reaches`` (a list of IRes1DReach).
      • Otherwise fall back to the raw ``ResultData.Reaches`` collection
        (available as ``obj.data`` / ``obj.result_data`` in every version) and
        match on ``.Name`` — a reach may be split into several segments.
    """
    # 1.x convenience accessor on the wrapper
    if reach is not None:
        r1d = getattr(reach, "res1d_reaches", None)
        if r1d:
            try:
                return list(r1d)
            except Exception:
                pass

    # Raw ResultData.Reaches (universal)
    data = _first_attr(obj, ("data", "result_data", "ResultData"))
    reaches_net = getattr(data, "Reaches", None) if data is not None else None
    if reaches_net is None:
        return []
    out = []
    try:
        for r in reaches_net:
            if str(getattr(r, "Name", "")) == str(reach_name):
                out.append(r)
    except Exception:
        return []
    return out


def _points_from_dotnet_reaches(net_reaches) -> "pd.DataFrame | None":
    """Build a chainage→(x,y) table from the DigiPoints and GridPoints of one
    or more .NET IRes1DReach objects.

    DigiPoints carry the planar alignment with chainage in ``.M``; GridPoints
    are the computational points with chainage in ``.Chainage``.  Both expose
    ``.X`` / ``.Y``.  We merge them onto a single chainage axis (matching how
    MIKE / mikeio1d's ReachGeometry does it).
    """
    ch, xs, ys = [], [], []

    def _add(collection, chain_attrs):
        if collection is None:
            return
        try:
            iterator = list(collection)
        except Exception:
            return
        for p in iterator:
            x = _first_attr(p, ("X", "x"))
            y = _first_attr(p, ("Y", "y"))
            m = _first_attr(p, chain_attrs)
            if x is None or y is None:
                continue
            xs.append(float(x)); ys.append(float(y))
            ch.append(float(m) if m is not None else np.nan)

    for r in net_reaches:
        _add(getattr(r, "DigiPoints", None), ("M", "m", "Chainage", "chainage"))
        _add(getattr(r, "GridPoints", None), ("Chainage", "chainage", "M", "m"))

    return _coords_df_from_lists(ch, xs, ys)


# ──────────────────────────────────────────────────────────────────────────────
#  Shapefile writer (pure-Python — NO third-party dependency, no GDAL/pyshp)
# ──────────────────────────────────────────────────────────────────────────────
#
#  The ESRI shapefile format is simple enough to emit directly, so the app no
#  longer depends on pyshp being installed in its environment.  We write the
#  three mandatory components — .shp (geometry), .shx (index) and .dbf
#  (attributes) — plus an optional .prj.  Geometry is the PolyLine type (3).

def segments_to_shapefile_bytes(
    result: dict,
    coords_df: "pd.DataFrame | None",
    bank: str = "left",
    epsg: "int | None" = None,
    prj_wkt: "str | None" = None,
) -> "dict | None":
    """
    Write the classified segments of a reach as a polyline shapefile and
    return the component files as raw bytes (for download / zipping).

    Each segment becomes one polyline feature with attributes:
        INDEX, NAME, REACH, BANK, ARI_CLASS, CAPACITY, BANK_LVL, CH_START,
        CH_END, CUM_START, LENGTH_M
    INDEX matches the Segment-detail table row number and NAME is that row's
    Capacity value (the minimum-bank class), so features can be named/labelled
    straight from the Segment detail.  CAPACITY duplicates NAME for convenience.

    Parameters
    ----------
    result    : output of classify_overtopping().
    coords_df : reach geometry from get_reach_coordinates() (chainage, x, y).
                If None, no shapefile can be produced (returns an error dict).
    bank      : "left", "right" or "min" — which classification/level to
                attribute.  "min" uses the minimum (lower) bank, i.e. the side
                that overtops first, and writes that bank's level.
    epsg      : optional EPSG code; if given a .prj WKT is written.

    Returns
    -------
    On success: dict { "shp": bytes, "shx": bytes, "dbf": bytes, "prj": bytes|None }
    On failure: dict { "error": <human-readable reason> }.
    """
    if coords_df is None or getattr(coords_df, "empty", True):
        return {"error": "No planar coordinates were available for this reach, "
                         "so the segments can't be georeferenced."}

    seg = result["segments"]
    class_col = {"left": "left_class", "right": "right_class",
                 "min": "min_class"}.get(bank, "left_class")
    level_col = {"left": "left_bank", "right": "right_bank",
                 "min": "min_bank"}.get(bank, "left_bank")
    bank_tag = {"left": "LEFT", "right": "RIGHT", "min": "MIN"}.get(bank, bank.upper())

    try:
        ch = coords_df["chainage"].to_numpy(dtype=float)
        xs = coords_df["x"].to_numpy(dtype=float)
        ys = coords_df["y"].to_numpy(dtype=float)
        order = np.argsort(ch)
        ch, xs, ys = ch[order], xs[order], ys[order]

        def xy_at(chainage: float):
            return (float(np.interp(chainage, ch, xs)),
                    float(np.interp(chainage, ch, ys)))

        seg_start = float(seg["ch_start"].min())

        # Field schema: (name, type, length, decimals)
        #   INDEX / NAME are added FIRST so each feature matches the
        #   Segment-detail table: INDEX = that table's row number, NAME = its
        #   Capacity value (the minimum-bank ARI class at that point).
        fields = [
            ("INDEX",     "N", 10, 0),
            ("NAME",      "C", 40, 0),
            ("REACH",     "C", 60, 0),
            ("BANK",      "C",  6, 0),
            ("ARI_CLASS", "C", 40, 0),
            ("CAPACITY",  "C", 40, 0),
            ("BANK_LVL",  "N", 18, 3),
            ("CH_START",  "N", 18, 2),
            ("CH_END",    "N", 18, 2),
            ("CUM_START", "N", 18, 2),
            ("LENGTH_M",  "N", 18, 2),
        ]

        # Capacity per Segment-detail row (the points table), positionally
        # aligned with the segments: segment k starts at point k, so its
        # Segment-detail index and Capacity are row k of the points table.
        pts_cap = (result["points"]["min_class"].astype(str).tolist()
                   if "min_class" in result["points"].columns else [])

        polylines = []   # each: list[(x, y)]
        records = []     # each: list of attribute values (matching `fields`)
        for k, (_, row) in enumerate(seg.reset_index(drop=True).iterrows()):
            a = float(row["ch_start"]); b = float(row["ch_end"])
            inner = ch[(ch > a) & (ch < b)]
            chain_pts = [a] + inner.tolist() + [b]
            line = [xy_at(c) for c in chain_pts]
            # drop consecutive duplicate vertices, then require ≥ 2 distinct
            dedup = [line[0]]
            for p in line[1:]:
                if p != dedup[-1]:
                    dedup.append(p)
            if len(dedup) < 2:
                continue
            lvl = float(row.get(level_col, np.nan))
            lvl_out = round(lvl, 3) if np.isfinite(lvl) else None
            # NAME / Capacity taken from the Segment-detail row of the SAME
            # index; fall back to the segment's own min-class if out of range.
            capacity = (pts_cap[k] if k < len(pts_cap)
                        else str(row.get("min_class", "")))
            polylines.append(dedup)
            records.append([
                k, capacity,
                str(result["reach"]), bank_tag, str(row[class_col]),
                capacity,                               # CAPACITY (= NAME)
                lvl_out, round(a, 2), round(b, 2),
                round(a - seg_start, 2), round(float(row["length"]), 2),
            ])

        if not polylines:
            return {"error": "No segments could be placed on the reach geometry "
                             "(chainage ranges may not overlap the coordinates)."}

        shp_b, shx_b = _encode_shp_shx(polylines)
        dbf_b = _encode_dbf(fields, records)

        # Projection: an explicit WKT wins; otherwise look up the EPSG code.
        prj_bytes = None
        if prj_wkt:
            prj_bytes = prj_wkt.encode("utf-8")
        elif epsg is not None:
            wkt = _epsg_wkt(epsg)
            if wkt:
                prj_bytes = wkt.encode("utf-8")

        # Code page sidecar so GIS reads the .dbf as UTF-8.
        cpg_bytes = b"UTF-8"

        return {"shp": shp_b, "shx": shx_b, "dbf": dbf_b,
                "prj": prj_bytes, "cpg": cpg_bytes}

    except Exception as exc:
        import traceback
        return {"error": f"{type(exc).__name__}: {exc}",
                "trace": traceback.format_exc()}


def _encode_shp_shx(polylines: "list") -> "tuple[bytes, bytes]":
    """Encode a list of polylines (each a list of (x, y)) into the raw bytes of
    an ESRI .shp main file and its .shx index, as a (shp, shx) tuple.

    Shape type 3 = PolyLine.  All coordinates are 2-D (no Z/M).
    """
    import struct

    def bbox(points):
        xsv = [p[0] for p in points]; ysv = [p[1] for p in points]
        return min(xsv), min(ysv), max(xsv), max(ysv)

    # overall bounding box
    all_pts = [p for line in polylines for p in line]
    gxmin, gymin, gxmax, gymax = bbox(all_pts)

    record_bodies = []          # content bytes (without the 8-byte record header)
    for line in polylines:
        n_pts = len(line)
        xmin, ymin, xmax, ymax = bbox(line)
        body = struct.pack("<i", 3)                       # shape type = PolyLine
        body += struct.pack("<4d", xmin, ymin, xmax, ymax)  # box
        body += struct.pack("<i", 1)                      # num parts
        body += struct.pack("<i", n_pts)                  # num points
        body += struct.pack("<i", 0)                      # part 0 start index
        for (x, y) in line:
            body += struct.pack("<2d", float(x), float(y))
        record_bodies.append(body)

    # .shp records: 8-byte header (record no [BE], content length in words [BE])
    shp_records = bytearray()
    shx_records = bytearray()
    offset_words = 50                                     # 100-byte header / 2
    for i, body in enumerate(record_bodies, start=1):
        content_words = len(body) // 2
        shp_records += struct.pack(">i", i)               # record number
        shp_records += struct.pack(">i", content_words)   # content length
        shp_records += body
        # .shx entry: offset (to record header) + content length, both BE words
        shx_records += struct.pack(">i", offset_words)
        shx_records += struct.pack(">i", content_words)
        offset_words += 4 + content_words                 # 8-byte header = 4 words

    def _header(file_len_words):
        h = struct.pack(">i", 9994)                       # file code
        h += struct.pack(">5i", 0, 0, 0, 0, 0)            # unused
        h += struct.pack(">i", file_len_words)            # total length in words
        h += struct.pack("<i", 1000)                      # version
        h += struct.pack("<i", 3)                         # shape type = PolyLine
        h += struct.pack("<4d", gxmin, gymin, gxmax, gymax)  # bbox X/Y
        h += struct.pack("<4d", 0.0, 0.0, 0.0, 0.0)       # Z/M min/max (unused)
        return h

    shp_len_words = (100 + len(shp_records)) // 2
    shx_len_words = (100 + len(shx_records)) // 2
    shp_bytes = _header(shp_len_words) + bytes(shp_records)
    shx_bytes = _header(shx_len_words) + bytes(shx_records)
    return shp_bytes, shx_bytes


def _encode_dbf(fields: "list", records: "list") -> bytes:
    """Encode attribute *records* into a dBASE III (.dbf) byte string.

    *fields* is a list of (name, type, length, decimals); *records* is a list
    of value-lists aligned with *fields*.  Character fields are left-justified,
    numeric fields right-justified; None / NaN become blanks.
    """
    import struct, datetime

    n_records = len(records)
    n_fields = len(fields)
    header_len = 32 + 32 * n_fields + 1
    record_len = 1 + sum(f[2] for f in fields)            # 1 = deletion flag

    today = datetime.date.today()
    out = bytearray()
    out += struct.pack("<B", 0x03)                        # dBASE III, no memo
    out += struct.pack("<3B", today.year - 1900, today.month, today.day)
    out += struct.pack("<i", n_records)
    out += struct.pack("<H", header_len)
    out += struct.pack("<H", record_len)
    out += b"\x00" * 20                                   # reserved

    for (name, ftype, length, dec) in fields:
        nm = name.encode("ascii", "replace")[:11]
        nm = nm + b"\x00" * (11 - len(nm))
        out += nm
        out += ftype.encode("ascii")                      # field type
        out += b"\x00" * 4                                # field data address
        out += struct.pack("<B", length)
        out += struct.pack("<B", dec)
        out += b"\x00" * 14                               # reserved
    out += b"\x0D"                                        # header terminator

    def _fmt(value, ftype, length, dec):
        if value is None or (isinstance(value, float) and not np.isfinite(value)):
            s = ""
        elif ftype == "N":
            s = f"{float(value):.{dec}f}" if dec else f"{int(round(float(value)))}"
        else:
            s = str(value)
        b = s.encode("ascii", "replace")
        if ftype == "N":
            b = b[:length].rjust(length, b" ")
        else:
            b = b[:length].ljust(length, b" ")
        return b

    for rec in records:
        out += b" "                                       # not deleted
        for (name, ftype, length, dec), value in zip(fields, rec):
            out += _fmt(value, ftype, length, dec)
    out += b"\x1A"                                        # EOF marker
    return bytes(out)


def shapefile_zip_bytes(shp_dict: dict, basename: str) -> bytes:
    """Bundle the shapefile components into a single .zip for download."""
    import io, zipfile
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(f"{basename}.shp", shp_dict["shp"])
        zf.writestr(f"{basename}.shx", shp_dict["shx"])
        zf.writestr(f"{basename}.dbf", shp_dict["dbf"])
        if shp_dict.get("prj"):
            zf.writestr(f"{basename}.prj", shp_dict["prj"])
        if shp_dict.get("cpg"):
            zf.writestr(f"{basename}.cpg", shp_dict["cpg"])
    return buf.getvalue()


# ──────────────────────────────────────────────────────────────────────────────
#  Small helpers
# ──────────────────────────────────────────────────────────────────────────────

def _safe_get(collection, key):
    try:
        return collection[key]
    except Exception:
        pass
    try:
        for el in collection:
            for a in ("name", "Name", "id", "Id"):
                if str(getattr(el, a, None)) == str(key):
                    return el
    except Exception:
        pass
    return None


def _first_attr(obj, names):
    for n in names:
        v = getattr(obj, n, None)
        if v is not None:
            return v
    return None


def _chainage_from_xy(xs, ys) -> list:
    """Cumulative planar distance along the vertices = synthetic chainage."""
    xs = np.asarray(xs, dtype=float)
    ys = np.asarray(ys, dtype=float)
    d = np.zeros(len(xs))
    if len(xs) > 1:
        seg = np.hypot(np.diff(xs), np.diff(ys))
        d[1:] = np.cumsum(seg)
    return d.tolist()


def _match_geo_row(gdf, reach_name):
    try:
        for col in ("name", "Name", "reach", "Reach", "id", "Id"):
            if col in getattr(gdf, "columns", []):
                hit = gdf[gdf[col].astype(str) == str(reach_name)]
                if len(hit):
                    return hit.iloc[0]
        # fallback: first row
        return gdf.iloc[0] if len(gdf) else None
    except Exception:
        return None


def _linestring_to_chainage_df(geom):
    try:
        xs, ys = geom.xy
        xs = list(xs); ys = list(ys)
        ch = _chainage_from_xy(xs, ys)
        return pd.DataFrame({"chainage": ch, "x": xs, "y": ys})
    except Exception:
        try:
            coords = list(geom.coords)
            xs = [c[0] for c in coords]; ys = [c[1] for c in coords]
            ch = _chainage_from_xy(xs, ys)
            return pd.DataFrame({"chainage": ch, "x": xs, "y": ys})
        except Exception:
            return None


# Exact GDM2000 / RSO West Malaysia (Peninsular) projection WKT (ESRI flavour).
# Datum = GDM2000 (D_GDM_2000, GRS 1980).  Projection = Rectified Skew
# Orthomorphic (RSO), West Malaysia.  Parameters match the project's reference
# .prj so coordinates are unchanged; only the CS/datum names are canonical.
# EPSG:3375 maps to this.
GDM2000_RSO_WEST_WKT = (
    'PROJCS["GDM_2000_RSO_West_Malaysia",'
    'GEOGCS["GCS_GDM_2000",'
    'DATUM["D_GDM_2000",SPHEROID["GRS_1980",6378137,298.257222101]],'
    'PRIMEM["Greenwich",0],UNIT["Degree",0.017453292519943295]],'
    'PROJECTION["RSO"],PARAMETER["scale_factor",0.99984],'
    'PARAMETER["azimuth",323.0257964666666],'
    'PARAMETER["longitude_of_center",102.25],'
    'PARAMETER["latitude_of_origin",4],PARAMETER["false_easting",804671],'
    'PARAMETER["false_northing",0],UNIT["Meter",1]]'
)
# Backwards-compatible alias.
GDM2000_PENINSULAR_WKT = GDM2000_RSO_WEST_WKT

# Minimal WKT for the projections most common in Malaysian H&H work + WGS84.
_EPSG_WKT = {
    4326: 'GEOGCS["WGS 84",DATUM["WGS_1984",SPHEROID["WGS 84",6378137,298.257223563]],'
          'PRIMEM["Greenwich",0],UNIT["degree",0.0174532925199433]]',
    3857: 'PROJCS["WGS 84 / Pseudo-Mercator",GEOGCS["WGS 84",DATUM["WGS_1984",'
          'SPHEROID["WGS 84",6378137,298.257223563]],PRIMEM["Greenwich",0],'
          'UNIT["degree",0.0174532925199433]],PROJECTION["Mercator_1SP"],'
          'UNIT["metre",1]]',
    # GDM2000 / RSO West Malaysia (metres) — standard for MIKE models here
    3375: GDM2000_RSO_WEST_WKT,
}

# Named projections offered in the UI → WKT string (None = omit .prj).
NAMED_PROJECTIONS = {
    "GDM2000 RSO West Malaysia (Peninsular)": GDM2000_RSO_WEST_WKT,
    "WGS 84 (EPSG:4326)":                     _EPSG_WKT[4326],
    "Web Mercator (EPSG:3857)":               _EPSG_WKT[3857],
}


def _epsg_wkt(epsg: int) -> "str | None":
    return _EPSG_WKT.get(int(epsg))