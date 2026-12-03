"""
utils/loaders.py
File-loading for MIKE result and geometry formats.

Accepted formats
  Result files  : .res1d  (MIKE+ / MIKE URBAN)
                  .res11  (MIKE 11)
  Geometry file : .xns11  (MIKE 11 cross-section data)

For result files: mikeio1d is used (both old <0.5 and new >=0.7 APIs).
For xns11:        mikeio1d.CrossSectionCollection is used.
"""

from __future__ import annotations

import traceback
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

# ── Extension sets ─────────────────────────────────────────────────────────────

RESULT_EXT  = {".res1d", ".res11"}        # 1D time-series result files
XNS11_EXT   = {".xns11"}                  # cross-section geometry
DFS_EXT     = {".dfs0", ".dfs1", ".dfs2"} # MIKE IO gridded / point data
DFSU_EXT    = {".dfsu"}                   # MIKE flexible-mesh data
TABULAR_EXT = {".xlsx", ".csv"}           # spreadsheet / tabular data
ALL_EXT     = (RESULT_EXT | XNS11_EXT | DFS_EXT | DFSU_EXT | TABULAR_EXT)

# Legacy aliases so existing code that imports these still works
MIKEIO1D_EXT = RESULT_EXT
MIKEIO_EXT   = DFS_EXT | DFSU_EXT


def supported_extensions() -> list[str]:
    return sorted(ALL_EXT)


def ext_filter() -> list[str]:
    """Clean list (no leading dot) for Streamlit file_uploader."""
    return [e.lstrip(".") for e in sorted(ALL_EXT)]


# ── File-type detection ────────────────────────────────────────────────────────

def detect_type(filepath: str) -> str:
    ext = Path(filepath).suffix.lower()
    if ext in RESULT_EXT:
        return "res1d_type"
    if ext in XNS11_EXT:
        return "xns11_type"
    if ext in DFS_EXT:
        return "dfs_type"
    if ext in DFSU_EXT:
        return "dfsu_type"
    if ext in TABULAR_EXT:
        return "tabular_type"
    # Retain read support for older formats loaded via path (not upload)
    if ext in {".res", ".resx"}:
        return "res1d_type"
    return "unknown"


# ── Top-level loader ──────────────────────────────────────────────────────────

def load_file(filepath: str, display_name: str | None = None) -> dict:
    """
    Load a MIKE result or geometry file.

    Returns
    -------
    dict with keys:
        path, display_name, type, obj, metadata, error, traceback
    """
    if display_name is None:
        display_name = Path(filepath).name

    file_type = detect_type(filepath)

    result: dict[str, Any] = {
        "path":         filepath,
        "display_name": display_name,
        "type":         file_type,
        "obj":          None,
        "metadata":     {},
        "error":        None,
        "traceback":    None,
    }

    try:
        if file_type == "res1d_type":
            obj, meta = _load_res1d(filepath)
        elif file_type == "xns11_type":
            obj, meta = _load_xns11(filepath)
        elif file_type == "dfs_type":
            obj, meta = _load_dfs(filepath)
        elif file_type == "dfsu_type":
            obj, meta = _load_dfsu(filepath)
        elif file_type == "tabular_type":
            obj, meta = _load_tabular(filepath)
        else:
            # Unknown — try res1d first
            try:
                obj, meta = _load_res1d(filepath)
                result["type"] = "res1d_type"
            except Exception:
                raise ValueError(f"Unsupported file format: {Path(filepath).suffix}")

        result["obj"]      = obj
        result["metadata"] = meta

    except Exception as exc:
        result["error"]     = f"{type(exc).__name__}: {exc}"
        result["traceback"] = traceback.format_exc()

    return result


# ── res1d / res / resx ────────────────────────────────────────────────────────

def _load_res1d(filepath: str):
    from mikeio1d import Res1D

    res  = Res1D(filepath)
    meta = {"format": "res1d"}

    # ── time ──
    for attr in ("start_time", "end_time"):
        try:
            meta[attr] = pd.Timestamp(getattr(res, attr))
        except Exception:
            pass
    try:
        ti = res.time_index
        meta["time_index"]  = ti
        meta["n_timesteps"] = len(ti)
    except Exception:
        meta["n_timesteps"] = 0

    # ── quantities ──
    try:
        meta["quantities"] = list(res.quantities)
    except Exception:
        meta["quantities"] = []

    # ── nodes ──
    try:
        ids = _iter_element_ids(res.nodes)
        meta["node_ids"] = ids
        meta["n_nodes"]  = len(ids)
    except Exception:
        meta["node_ids"] = []
        meta["n_nodes"]  = 0

    # ── reaches ──
    try:
        names = _iter_element_ids(res.reaches)
        meta["reach_names"] = names
        meta["n_reaches"]   = len(names)
    except Exception:
        meta["reach_names"] = []
        meta["n_reaches"]   = 0

    # ── catchments ──
    try:
        ids = _iter_element_ids(res.catchments)
        meta["catchment_ids"] = ids
        meta["n_catchments"]  = len(ids)
    except Exception:
        meta["catchment_ids"] = []
        meta["n_catchments"]  = 0

    return res, meta


def _iter_element_ids(collection) -> list[str]:
    """
    Return a complete list of string IDs from any mikeio1d collection style.

    Tries every known API pattern and merges the results, because some
    mikeio1d versions expose only part of the collection through any one
    accessor (which previously caused nodes to be silently missed).
    """
    found: list[str] = []
    seen: set[str] = set()

    def _add(v):
        s = str(v)
        if s and s not in seen and not s.startswith("<"):
            seen.add(s)
            found.append(s)

    # Strategy 1 — dict-like .keys()
    try:
        for k in collection.keys():
            _add(k)
    except Exception:
        pass

    # Strategy 2 — explicit id-list attributes (newer mikeio1d)
    for attr in ("ids", "names", "node_ids", "keys_list"):
        try:
            vals = getattr(collection, attr, None)
            if vals is not None:
                for v in (vals() if callable(vals) else vals):
                    _add(v)
        except Exception:
            pass

    # Strategy 3 — iterate; entries may be IDs or element objects
    try:
        for entry in collection:
            if isinstance(entry, (str, int, float)):
                _add(entry)
            else:
                got = None
                for id_attr in ("id", "Id", "ID", "name", "Name"):
                    v = getattr(entry, id_attr, None)
                    if v is not None:
                        got = v
                        break
                if got is not None:
                    _add(got)
    except Exception:
        pass

    # Strategy 4 — .values() objects with id attributes
    try:
        for entry in collection.values():
            for id_attr in ("id", "Id", "ID", "name", "Name"):
                v = getattr(entry, id_attr, None)
                if v is not None:
                    _add(v)
                    break
    except Exception:
        pass

    return found


# ── dfs0 / dfs1 / dfs2 ────────────────────────────────────────────────────────

def _load_dfs(filepath: str):
    """
    Load a MIKE IO dfs file (dfs0, dfs1, dfs2) via mikeio.read().

    dfs0 — point time series:           shape (time,) per item
    dfs1 — line profile over time:      shape (time, x) per item
    dfs2 — 2D grid over time:           shape (time, y, x) per item
    """
    import mikeio

    ds  = mikeio.read(filepath)
    ext = Path(filepath).suffix.lower().lstrip(".")

    meta: dict[str, Any] = {
        "format":     ext,            # 'dfs0' | 'dfs1' | 'dfs2'
        "dfs_kind":   ext,
        "is_grid":    ext == "dfs2",
        "is_profile": ext == "dfs1",
        "is_point":   ext == "dfs0",
    }

    # ── time axis ──────────────────────────────────────────────────────────────
    try:
        meta["start_time"]  = pd.Timestamp(ds.start_time)
        meta["end_time"]    = pd.Timestamp(ds.end_time)
        meta["n_timesteps"] = ds.n_timesteps
        meta["time_index"]  = ds.time
    except Exception:
        meta["n_timesteps"] = 0
        meta["time_index"]  = None

    # ── items (each with name, unit, type) ────────────────────────────────────
    items_meta: list[dict] = []
    try:
        for item in ds.items:
            entry = {"name": str(item.name)}
            try:
                entry["unit"] = str(item.unit.name)
            except Exception:
                entry["unit"] = ""
            try:
                entry["item_type"] = str(item.type.name)
            except Exception:
                entry["item_type"] = ""
            items_meta.append(entry)
    except Exception:
        pass

    meta["items_meta"] = items_meta
    meta["items"]      = [e["name"] for e in items_meta]
    meta["quantities"] = meta["items"]
    meta["n_items"]    = len(items_meta)

    # ── geometry / shape ──────────────────────────────────────────────────────
    try:
        meta["shape"] = tuple(ds.shape)
    except Exception:
        meta["shape"] = ()

    try:
        geom = ds.geometry
        meta["geometry_type"] = type(geom).__name__
        # dfs1: x coordinates;  dfs2: x and y axes
        for ax in ("x", "y"):
            try:
                vals = getattr(geom, ax, None)
                if vals is not None:
                    meta[f"{ax}_coords"] = list(np.asarray(vals).ravel())
            except Exception:
                pass
        for attr in ("nx", "ny", "dx", "dy",
                     "origin", "projection_string"):
            try:
                v = getattr(geom, attr, None)
                if v is not None:
                    meta[attr] = v if not isinstance(v, tuple) else list(v)
            except Exception:
                pass
    except Exception:
        meta["geometry_type"] = "unknown"

    # DFS files have no nodes / reaches / catchments in the 1D sense
    meta.update({"node_ids": [], "reach_names": [], "catchment_ids": [],
                 "n_nodes": 0, "n_reaches": 0, "n_catchments": 0})

    return ds, meta


# ── DFS data extraction helpers ───────────────────────────────────────────────

def read_dfs0_dataframe(file_dict: dict,
                        item_names: list[str] | None = None) -> pd.DataFrame:
    """dfs0 → time-indexed DataFrame, one column per item."""
    ds = file_dict.get("obj")
    if ds is None:
        return pd.DataFrame()
    try:
        df = ds.to_dataframe()
        if item_names:
            cols = [c for c in df.columns if c in item_names]
            if cols:
                df = df[cols]
        return df
    except Exception:
        return pd.DataFrame()


def read_dfs1_profile(file_dict: dict, item_name: str,
                      time_index: int = 0) -> pd.DataFrame:
    """
    dfs1 → profile at one timestep.
    Returns DataFrame with columns ['x', item_name].
    """
    ds = file_dict.get("obj")
    if ds is None:
        return pd.DataFrame()
    try:
        da   = ds[item_name]
        vals = np.asarray(da.values)          # (time, x)
        row  = vals[time_index, :]
        meta = file_dict.get("metadata", {})
        x    = meta.get("x_coords") or list(range(len(row)))
        if len(x) != len(row):
            x = list(range(len(row)))
        return pd.DataFrame({"x": x, item_name: row})
    except Exception:
        return pd.DataFrame()


def read_dfs1_matrix(file_dict: dict, item_name: str) -> "pd.DataFrame | None":
    """
    dfs1 → full (time × x) matrix as DataFrame.
    Rows = timesteps (DatetimeIndex), columns = x coordinates.
    """
    ds = file_dict.get("obj")
    if ds is None:
        return None
    try:
        da   = ds[item_name]
        vals = np.asarray(da.values)          # (time, x)
        meta = file_dict.get("metadata", {})
        x    = meta.get("x_coords") or list(range(vals.shape[1]))
        if len(x) != vals.shape[1]:
            x = list(range(vals.shape[1]))
        ti   = meta.get("time_index")
        idx  = ti if ti is not None and len(ti) == vals.shape[0] \
                  else range(vals.shape[0])
        return pd.DataFrame(vals, index=idx,
                            columns=[f"{v:.2f}" if isinstance(v, float)
                                     else str(v) for v in x])
    except Exception:
        return None


def read_dfs2_grid(file_dict: dict, item_name: str,
                   time_index: int = 0) -> "np.ndarray | None":
    """
    dfs2 → 2D numpy array (y, x) at one timestep.
    """
    ds = file_dict.get("obj")
    if ds is None:
        return None
    try:
        da   = ds[item_name]
        vals = np.asarray(da.values)          # (time, y, x)
        if vals.ndim == 3:
            return vals[time_index]
        if vals.ndim == 2:
            return vals
        return None
    except Exception:
        return None


def dfs2_grid_stats(file_dict: dict, item_name: str) -> dict:
    """Aggregate stats over the full dfs2 cube for one item."""
    ds = file_dict.get("obj")
    if ds is None:
        return {}
    try:
        vals = np.asarray(ds[item_name].values).astype(float)
        # mikeio uses large delete values; mask non-finite + extremes
        vals = np.where(np.abs(vals) > 1e30, np.nan, vals)
        return {
            "min":  float(np.nanmin(vals)),
            "max":  float(np.nanmax(vals)),
            "mean": float(np.nanmean(vals)),
        }
    except Exception:
        return {}


# ── Computed (derived) dfs2 items ─────────────────────────────────────────────

# Keyword groups used to auto-detect the underlying physical quantity in a
# dfs2 file, regardless of the exact item naming used by the modeller.
_DEPTH_KWS    = ["water depth", "depth", "h water depth", "total water depth",
                 "flood depth", "inundation"]
_SURFACE_KWS  = ["surface elevation", "water level", "surface level",
                 "h water level", "wse", "water surface"]


def _find_item_by_keywords(items: list[str], kws: list[str]) -> "str | None":
    """Return the first item whose name matches any keyword (case-insensitive)."""
    low = {it: str(it).lower() for it in items}
    # Prefer exact-ish matches first (longer keywords), then any containment
    for kw in sorted(kws, key=len, reverse=True):
        for it, lname in low.items():
            if kw in lname:
                return it
    return None


def list_computed_dfs2_items(file_dict: dict) -> dict:
    """
    Identify which computed maxima can be derived from this dfs2 file.

    Returns a dict mapping a virtual item label to the *source* item name:
        {
          "Max H Water Depth":      "<source depth item>",
          "Max Surface Elevation":  "<source surface item>",
        }
    Only includes entries whose source item was found.
    """
    meta  = file_dict.get("metadata", {})
    items = meta.get("items", [])
    out: dict[str, str] = {}

    depth_src = _find_item_by_keywords(items, _DEPTH_KWS)
    if depth_src:
        out["Max H Water Depth"] = depth_src

    surf_src = _find_item_by_keywords(items, _SURFACE_KWS)
    if surf_src:
        out["Max Surface Elevation"] = surf_src

    return out


def compute_dfs2_max_grid(file_dict: dict, source_item: str) -> "np.ndarray | None":
    """
    Compute the temporal maximum grid (y, x) over all timesteps for *source_item*.

    Delete values (|v| > 1e30) are masked to NaN before taking the maximum,
    so dry cells that were never wet remain NaN rather than a spurious max.
    """
    ds = file_dict.get("obj")
    if ds is None:
        return None
    try:
        vals = np.asarray(ds[source_item].values).astype(float)   # (t, y, x)
        vals = np.where(np.abs(vals) > 1e30, np.nan, vals)
        if vals.ndim == 3:
            # nanmax over the time axis; all-NaN columns stay NaN
            with np.errstate(all="ignore"):
                return np.nanmax(vals, axis=0)
        if vals.ndim == 2:
            return vals
        return None
    except Exception:
        return None


# ── ESRI ASCII grid (.asc) export ─────────────────────────────────────────────

def dfs2_to_asc(file_dict: dict,
                grid: "np.ndarray",
                nodata: float = -9999.0) -> str:
    """
    Convert a 2D grid (y, x) into ESRI ASCII grid (.asc) text.

    Uses the dfs2 geometry (origin, dx, dy) from metadata where available;
    falls back to unit cell size and zero origin otherwise.

    The ESRI ASCII format expects rows ordered from the TOP (north) down,
    whereas dfs2 grids are typically stored bottom-up (row 0 = south).
    The grid is flipped vertically so the output is geographically correct.

    Returns the full .asc file contents as a string.
    """
    meta = file_dict.get("metadata", {})

    arr = np.asarray(grid, dtype=float)
    if arr.ndim != 2:
        raise ValueError("grid must be a 2D (y, x) array")

    ny, nx = arr.shape

    # ── Cell size ──────────────────────────────────────────────────────────────
    dx = meta.get("dx")
    dy = meta.get("dy")
    try:
        dx = float(dx) if dx is not None else None
    except Exception:
        dx = None
    try:
        dy = float(dy) if dy is not None else None
    except Exception:
        dy = None

    # ESRI .asc supports a single square cellsize; prefer dx, fall back to dy/1
    cellsize = dx or dy or 1.0

    # ── Lower-left origin ──────────────────────────────────────────────────────
    # mikeio origin is usually the grid centre or lower-left of cell (0,0).
    origin = meta.get("origin")
    xll = yll = 0.0
    if isinstance(origin, (list, tuple)) and len(origin) >= 2:
        try:
            xll = float(origin[0])
            yll = float(origin[1])
        except Exception:
            xll = yll = 0.0
    else:
        # Derive from coordinate arrays if present
        xs = meta.get("x_coords")
        ys = meta.get("y_coords")
        if xs:
            xll = float(min(xs)) - cellsize / 2.0
        if ys:
            yll = float(min(ys)) - cellsize / 2.0

    # ── Replace NaN / delete values with NODATA ────────────────────────────────
    out = np.where(np.isfinite(arr) & (np.abs(arr) < 1e30), arr, nodata)

    # ── Flip so first row written is the northernmost ──────────────────────────
    out = np.flipud(out)

    # ── Build the header ───────────────────────────────────────────────────────
    header = (
        f"ncols        {nx}\n"
        f"nrows        {ny}\n"
        f"xllcorner    {xll:.6f}\n"
        f"yllcorner    {yll:.6f}\n"
        f"cellsize     {cellsize:.6f}\n"
        f"NODATA_value {nodata:g}\n"
    )

    # ── Build the body ─────────────────────────────────────────────────────────
    lines = []
    for row in out:
        lines.append(" ".join(
            (f"{v:g}" if v != nodata else f"{nodata:g}") for v in row
        ))
    body = "\n".join(lines) + "\n"

    return header + body


# ── Batch dfs2 → asc and dfs2 → DataFrame ─────────────────────────────────────

def dfs2_max_grid_by_kind(file_dict: dict, kind: str) -> "tuple":
    """
    Resolve a virtual maxima *kind* to a computed max grid for one dfs2 file.

    Parameters
    ----------
    kind : "depth" → Max H Water Depth
           "surface" → Max Surface Elevation

    Returns
    -------
    (grid | None, source_item | None)
    """
    computed = list_computed_dfs2_items(file_dict)
    label = ("Max H Water Depth" if kind == "depth"
             else "Max Surface Elevation")
    src = computed.get(label)
    if src is None:
        return None, None
    grid = compute_dfs2_max_grid(file_dict, src)
    return grid, src


def dfs2_grid_to_dataframe(file_dict: dict,
                           grid: "np.ndarray") -> pd.DataFrame:
    """
    Convert a 2D grid (y, x) to a DataFrame labelled with real-world
    x (columns) and y (index) coordinates where available.
    """
    meta = file_dict.get("metadata", {})
    arr  = np.asarray(grid, dtype=float)
    arr  = np.where(np.abs(arr) > 1e30, np.nan, arr)
    df   = pd.DataFrame(arr)

    x = meta.get("x_coords")
    y = meta.get("y_coords")
    if x and len(x) == arr.shape[1]:
        df.columns = [f"{v:.2f}" for v in x]
    if y and len(y) == arr.shape[0]:
        df.index = [f"{v:.2f}" for v in y]
    return df




# ── Data-reading helpers ──────────────────────────────────────────────────────

def read_timeseries(file_dict: dict,
                    element_type: str,
                    element_ids: list[str],
                    quantities: list[str]) -> pd.DataFrame:
    """
    Read time-series data from a loaded file.

    Parameters
    ----------
    file_dict    : dict returned by load_file()
    element_type : 'nodes' | 'reaches' | 'catchments' | 'items'
    element_ids  : list of node/reach/catchment IDs or DFS item names
    quantities   : list of quantity strings (ignored for DFS files)

    Returns
    -------
    pd.DataFrame with DatetimeIndex; columns named '<id> — <quantity>'
    """
    obj   = file_dict.get("obj")
    ftype = file_dict.get("type", "")

    if obj is None:
        return pd.DataFrame()

    if ftype == "dfs_type":
        return _read_dfs_ts(obj, element_ids)
    elif ftype == "res1d_type":
        return _read_res1d_ts(obj, element_type, element_ids, quantities)
    return pd.DataFrame()


# ── res1d time-series reader ──────────────────────────────────────────────────

def _read_res1d_ts(res, element_type: str,
                   element_ids: list[str],
                   quantities: list[str]) -> pd.DataFrame:
    """
    Read time-series from a Res1D object using four progressive strategies.

    Strategy 1 — res.read() with element + quantity kwargs (most compatible).
    Strategy 2 — res.read() with element kwarg only, then column-filter by qty.
    Strategy 3 — element collection bracket/attribute access (new API).
    Strategy 4 — res.read() for everything, column-search by id + qty string.
    """
    frames: list[pd.DataFrame] = []

    for eid in element_ids:
        for qty in quantities:
            label = f"{eid} — {qty}"
            s = _try_read_one(res, element_type, str(eid), qty)
            if s is not None and not s.empty:
                frames.append(s.rename(label).to_frame())

    if not frames:
        return pd.DataFrame()

    result = pd.concat(frames, axis=1)
    result.index = pd.to_datetime(result.index)
    return result


def _try_read_one(res, element_type: str, eid: str, qty: str) -> "pd.Series | None":
    """
    Try every known API pattern for one (element, quantity) pair.
    Returns a pandas Series with a DatetimeIndex, or None.
    """

    # ── Strategy 1: res.read(nodes=[id], quantities=[qty]) ───────────────────
    # Works in all mikeio1d versions; most direct path.
    try:
        kw: dict = {}
        if element_type == "nodes":
            kw["nodes"] = [eid]
        elif element_type == "reaches":
            kw["reaches"] = [eid]
        elif element_type == "catchments":
            kw["catchments"] = [eid]

        # Some versions accept quantities=, others don't
        for q_kw in [{"quantities": [qty]}, {}]:
            try:
                df = res.read(**kw, **q_kw)
                if isinstance(df, pd.DataFrame) and not df.empty:
                    s = _pick_qty_column(df, qty, eid)
                    if s is not None:
                        return s
                    # First-column fallback ONLY if the frame is clearly
                    # element-filtered (few columns).  A wide frame means the
                    # filter was ignored and col 0 would be the WRONG element.
                    if len(df.columns) <= 3:
                        return df.iloc[:, 0]
            except TypeError:
                continue
            except Exception:
                break
    except Exception:
        pass

    # ── Strategy 2: element collection bracket access + qty attribute ─────────
    # New API: res.nodes["id"].WaterLevel.read()
    try:
        collection = getattr(res, element_type, None)
        if collection is not None:
            elem = _get_element(collection, eid)
            if elem is not None:
                qty_obj = _get_quantity_obj(elem, qty)
                if qty_obj is not None:
                    raw = qty_obj.read()
                    return _raw_to_series(raw)
    except Exception:
        pass

    # ── Strategy 3: res.read() → filter columns by qty string ────────────────
    # Read one element, find any column that mentions the quantity.
    try:
        kw = {}
        if element_type == "nodes":
            kw["nodes"] = [eid]
        elif element_type == "reaches":
            kw["reaches"] = [eid]
        elif element_type == "catchments":
            kw["catchments"] = [eid]
        if kw:
            df = res.read(**kw)
            if isinstance(df, pd.DataFrame) and not df.empty:
                s = _pick_qty_column(df, qty, eid)
                if s is not None:
                    return s
                # Guarded fallback — only when clearly element-filtered
                if len(df.columns) <= 3:
                    return df.iloc[:, 0]
    except Exception:
        pass

    # ── Strategy 4: read everything, grep columns ─────────────────────────────
    # Slowest but most compatible; avoids any filtering arguments.
    try:
        df = res.read()
        if isinstance(df, pd.DataFrame) and not df.empty:
            df = _flatten_multiindex(df)
            s  = _pick_qty_column(df, qty, eid)
            if s is not None:
                return s
    except Exception:
        pass

    return None


# ── Column helpers ────────────────────────────────────────────────────────────

def _flatten_multiindex(df: pd.DataFrame) -> pd.DataFrame:
    """Collapse MultiIndex columns to a single string level."""
    if isinstance(df.columns, pd.MultiIndex):
        df = df.copy()
        df.columns = [":".join(str(c) for c in col if str(c) != "nan")
                      for col in df.columns.values]
    return df


def _id_token_match(col: str, eid: str) -> int:
    """
    Score how well *eid* matches within column name *col*.

    Returns:
      2 — exact token match  (column split on :, /, space, etc. contains eid)
      1 — substring match only (risky: '10' inside '110')
      0 — no match

    Exact token matching prevents node '10' from grabbing the dataset of
    node '110' or '210', which happens with naive substring matching.
    """
    import re as _re
    col_l = str(col).lower()
    eid_l = str(eid).lower()

    if eid_l not in col_l:
        return 0

    # Split on common mikeio1d column delimiters and compare whole tokens
    tokens = _re.split(r"[:;,/\\\s\(\)\[\]]+", col_l)
    if eid_l in tokens:
        return 2
    return 1


def _pick_qty_column(df: pd.DataFrame, qty: str,
                     eid: str) -> "pd.Series | None":
    """
    Find the best column in *df* that matches (qty, eid).

    Priority:
      1. quantity present AND element ID matches as an exact token
      2. quantity present AND element ID matches as substring (fallback)
      3. quantity only (single column case)
    Column names can be strings or flattened MultiIndex.
    """
    df = _flatten_multiindex(df)
    qty_l = qty.lower()

    # Score every column that contains the quantity
    exact_cols, loose_cols = [], []
    for c in df.columns:
        if qty_l not in str(c).lower():
            continue
        score = _id_token_match(c, eid)
        if score == 2:
            exact_cols.append(c)
        elif score == 1:
            loose_cols.append(c)

    # 1. Exact-token matches take absolute priority
    if exact_cols:
        if len(exact_cols) > 1:
            # Multiple chainage points on one reach — average them
            return df[exact_cols].mean(axis=1)
        return df[exact_cols[0]]

    # 2. Substring fallback ONLY when no exact match exists anywhere
    if loose_cols:
        if len(loose_cols) > 1:
            return df[loose_cols].mean(axis=1)
        return df[loose_cols[0]]

    # 3. Quantity-only fallback — safe just when it's unambiguous
    qty_only = [c for c in df.columns if qty_l in str(c).lower()]
    if len(qty_only) == 1:
        return df[qty_only[0]]

    return None


def _raw_to_series(raw) -> "pd.Series | None":
    """Convert whatever read() returns to a Series."""
    if isinstance(raw, pd.DataFrame) and not raw.empty:
        if len(raw.columns) == 1:
            return raw.iloc[:, 0]
        return raw.mean(axis=1)
    if isinstance(raw, pd.Series) and not raw.empty:
        return raw
    return None


# ── Element-access helpers ────────────────────────────────────────────────────

def _get_element(collection, eid: str):
    """
    Retrieve an element from a mikeio1d collection by ID.
    Handles both dict-like collections and iterable collections.
    """
    # Dict-like (most common)
    try:
        return collection[eid]
    except (KeyError, TypeError):
        pass

    # Try with integer key
    try:
        return collection[int(eid)]
    except (KeyError, TypeError, ValueError):
        pass

    # Iterate and match by id/name attribute
    try:
        for elem in collection:
            for attr in ("id", "name", "Id", "Name"):
                val = getattr(elem, attr, None)
                if val is not None and str(val) == eid:
                    return elem
    except Exception:
        pass

    return None


def _get_quantity_obj(element, qty: str):
    """
    Retrieve a quantity accessor from an element object.
    Tries direct attribute, underscore-replaced, and case variants.
    """
    for candidate in (
        qty,
        qty.replace(" ", "_"),
        qty.replace(" ", ""),
        qty.lower(),
        qty.lower().replace(" ", "_"),
    ):
        obj = getattr(element, candidate, None)
        if obj is not None and callable(getattr(obj, "read", None)):
            return obj

    # Bracket access
    try:
        obj = element[qty]
        if callable(getattr(obj, "read", None)):
            return obj
    except Exception:
        pass

    return None


# ── DFS time-series reader ────────────────────────────────────────────────────

def _read_dfs_ts(ds, item_names: list[str]) -> pd.DataFrame:
    """Read DFS items as a time-series DataFrame."""
    try:
        df = ds.to_dataframe()
        if item_names:
            cols = [c for c in df.columns if c in item_names]
            df   = df[cols] if cols else df
        return df
    except Exception:
        return pd.DataFrame()


# ── Longitudinal profile readers ──────────────────────────────────────────────

def read_reach_profile(file_dict: dict,
                       reach_name: str,
                       quantity: str,
                       time_index: int = 0) -> pd.DataFrame:
    """
    Read a longitudinal profile for a reach at a specific timestep.
    Returns DataFrame with columns ['chainage', quantity].
    """
    obj = file_dict.get("obj")
    if obj is None or file_dict.get("type") != "res1d_type":
        return pd.DataFrame()

    # Strategy A — element.quantity.read()
    try:
        collection = getattr(obj, "reaches", None)
        if collection is not None:
            reach = _get_element(collection, reach_name)
            if reach is not None:
                qty_obj = _get_quantity_obj(reach, quantity)
                if qty_obj is not None:
                    raw = qty_obj.read()
                    if isinstance(raw, pd.DataFrame) and not raw.empty:
                        chainages = _extract_chainages(reach, raw)
                        row       = raw.iloc[time_index].values
                        return pd.DataFrame({"chainage": chainages,
                                              quantity:  row})
    except Exception:
        pass

    # Strategy B — res.read(reaches=[...], quantities=[...])
    try:
        df = obj.read(reaches=[reach_name], quantities=[quantity])
        if isinstance(df, pd.DataFrame) and not df.empty:
            df     = _flatten_multiindex(df)
            cols   = [c for c in df.columns if quantity.lower() in str(c).lower()]
            df     = df[cols] if cols else df
            row    = df.iloc[time_index].values
            ch     = _parse_chainages_from_columns(df.columns if cols else df.columns,
                                                    len(row))
            return pd.DataFrame({"chainage": ch, quantity: row})
    except Exception:
        pass

    # Strategy C — res.read() everything, filter
    try:
        df = obj.read()
        df = _flatten_multiindex(df)
        cols = [c for c in df.columns
                if quantity.lower() in str(c).lower()
                and reach_name.lower() in str(c).lower()]
        if not cols:
            cols = [c for c in df.columns if quantity.lower() in str(c).lower()]
        if cols:
            sub = df[cols]
            row = sub.iloc[time_index].values
            ch  = _parse_chainages_from_columns(cols, len(row))
            return pd.DataFrame({"chainage": ch, quantity: row})
    except Exception:
        pass

    return pd.DataFrame()


def read_all_reach_profiles(file_dict: dict,
                             reach_name: str,
                             quantity: str) -> "pd.DataFrame | None":
    """
    Read the full profile matrix for animation.
    Returns DataFrame: rows=timesteps, columns=chainages.
    Returns None on failure.
    """
    obj = file_dict.get("obj")
    if obj is None or file_dict.get("type") != "res1d_type":
        return None

    # Strategy A — element.quantity.read()
    try:
        collection = getattr(obj, "reaches", None)
        if collection is not None:
            reach = _get_element(collection, reach_name)
            if reach is not None:
                qty_obj = _get_quantity_obj(reach, quantity)
                if qty_obj is not None:
                    raw = qty_obj.read()
                    if isinstance(raw, pd.DataFrame) and not raw.empty:
                        chainages = _extract_chainages(reach, raw)
                        raw.columns = [f"{c:.2f}" if isinstance(c, float)
                                       else str(c) for c in chainages]
                        return raw
    except Exception:
        pass

    # Strategy B — res.read() with filter
    try:
        df = obj.read(reaches=[reach_name], quantities=[quantity])
        if isinstance(df, pd.DataFrame) and not df.empty:
            df = _flatten_multiindex(df)
            cols = [c for c in df.columns if quantity.lower() in str(c).lower()]
            return df[cols] if cols else df
    except Exception:
        pass

    # Strategy C — read all, filter columns
    try:
        df = obj.read()
        df = _flatten_multiindex(df)
        cols = [c for c in df.columns
                if quantity.lower() in str(c).lower()
                and reach_name.lower() in str(c).lower()]
        if cols:
            return df[cols]
    except Exception:
        pass

    return None


def get_reach_chainages(file_dict: dict, reach_name: str,
                        quantity: str) -> list:
    """
    Return the list of chainages (floats) available for a reach/quantity,
    derived from the column labels of the full profile matrix.
    """
    mat = read_all_reach_profiles(file_dict, reach_name, quantity)
    if mat is None or mat.empty:
        return []
    chs = []
    for c in mat.columns:
        try:
            chs.append(float(c))
        except (ValueError, TypeError):
            import re as _re
            nums = _re.findall(r"[-+]?\d*\.?\d+", str(c))
            chs.append(float(nums[-1]) if nums else float(len(chs)))
    return chs


def read_reach_timeseries_at_chainages(
    file_dict: dict,
    reach_name: str,
    quantity: str,
    chainages: "list | None" = None,
) -> pd.DataFrame:
    """
    Time series at one or more chainage points along a reach.

    Returns a DataFrame indexed by time, one column per requested chainage,
    named like ``<reach> @ <chainage> m``.  If *chainages* is None, every
    available chainage point is returned.  Requested chainages snap to the
    nearest available point, so approximate values are fine.
    """
    mat = read_all_reach_profiles(file_dict, reach_name, quantity)
    if mat is None or mat.empty:
        return pd.DataFrame()

    col_ch: list = []
    for c in mat.columns:
        try:
            col_ch.append((float(c), c))
        except (ValueError, TypeError):
            import re as _re
            nums = _re.findall(r"[-+]?\d*\.?\d+", str(c))
            col_ch.append((float(nums[-1]) if nums else float(len(col_ch)), c))

    if chainages is None:
        chosen = col_ch
    else:
        chosen = []
        for want in chainages:
            try:
                w = float(want)
            except (ValueError, TypeError):
                continue
            chosen.append(min(col_ch, key=lambda cc: abs(cc[0] - w)))

    out = pd.DataFrame(index=mat.index)
    seen = set()
    for ch_val, col in chosen:
        if col in seen:
            continue
        seen.add(col)
        out[f"{reach_name} @ {ch_val:.1f} m"] = mat[col].values
    return out


# ── Chainage extraction helpers ───────────────────────────────────────────────

def _extract_chainages(reach, df: pd.DataFrame) -> list:
    """Get chainage list from a reach object, falling back to column names."""
    try:
        ch = list(reach.chainages)
        if len(ch) == len(df.columns):
            return ch
    except Exception:
        pass
    return _parse_chainages_from_columns(df.columns, len(df.columns))


def _parse_chainages_from_columns(columns, n: int) -> list:
    """
    Try to parse numeric chainage values from column names.
    Falls back to 0..n-1 if parsing fails.
    """
    result = []
    for col in columns:
        # Column may look like "WaterLevel:reach_name:12.5" or "12.5"
        parts = str(col).replace(" ", "").split(":")
        for part in reversed(parts):
            try:
                result.append(float(part))
                break
            except ValueError:
                continue
        else:
            result.append(float(len(result)))

    if len(result) != n:
        return list(range(n))
    return result


# ── xns11 — MIKE 11 cross-section file ───────────────────────────────────────

def _load_xns11(filepath: str):
    """
    Load a MIKE 11 cross-section file (.xns11).

    mikeio1d 1.x API (confirmed via diagnostic):
      • for key in xns  → yields (location_id, chainage_str, topo_id) tuples
      • xns.items()     → yields (key_tuple, CrossSection_object) pairs  ← USE THIS
      • xns.location_ids → list of unique reach names
      • cs.markers       → marker data on the CrossSection object

    Marker convention:  1 = left bank,  2 = bed,  3 = right bank
    Z-value is extracted from the 4th column (index 3) of the markers data
    or by probing several fallback access patterns.
    """
    XSC = _import_xs_collection()
    if XSC is None:
        raise ImportError(
            "mikeio1d CrossSectionCollection not found.\n"
            "Run:  pip install --upgrade mikeio1d"
        )

    xns = XSC(filepath)

    # ── marker_db: { location_id: { chainage_float: {1:z, 2:z, 3:z} } } ─────
    marker_db: dict = {}
    n_loaded   = 0
    n_no_marker= 0

    # ── Primary path: .items() gives (key_tuple, cs_object) ──────────────────
    # Confirmed working in mikeio1d 1.2.1
    try:
        for key, cs in xns.items():
            if not isinstance(key, (tuple, list)) or len(key) < 2:
                continue

            loc     = str(key[0])
            ch_raw  = key[1]            # typically a string: '123.000'

            try:
                ch_f = float(ch_raw)
            except (ValueError, TypeError):
                continue

            z_map = _extract_marker_z(cs)

            if z_map:
                marker_db.setdefault(loc, {})[ch_f] = z_map
                n_loaded += 1
            else:
                n_no_marker += 1

    except Exception:
        # Fallback: iterate for keys, then bracket-access each cs object
        try:
            for key in xns:
                if not isinstance(key, (tuple, list)) or len(key) < 2:
                    continue
                loc    = str(key[0])
                ch_raw = key[1]
                topo   = str(key[2]) if len(key) > 2 else "1"
                try:
                    ch_f = float(ch_raw)
                except (ValueError, TypeError):
                    continue

                # Try multiple access patterns for the cs object
                cs = None
                for access in (
                    lambda: xns[key],
                    lambda: xns[loc, ch_raw, topo],
                    lambda: xns.get(loc, ch_raw, topo),
                ):
                    try:
                        cs = access()
                        if cs is not None and not isinstance(cs, tuple):
                            break
                        cs = None
                    except Exception:
                        pass

                if cs is None:
                    continue

                z_map = _extract_marker_z(cs)
                if z_map:
                    marker_db.setdefault(loc, {})[ch_f] = z_map
                    n_loaded += 1
        except Exception:
            pass

    # ── Reach names from location_ids (most reliable in 1.x) ─────────────────
    reach_names: list[str] = []
    try:
        reach_names = sorted(set(str(r) for r in xns.location_ids))
    except Exception:
        reach_names = sorted(marker_db.keys())

    # If marker_db is empty, still populate reach_names so the UI can show them
    if not reach_names:
        try:
            reach_names = sorted(set(str(k[0]) for k in xns.keys()
                                    if isinstance(k, (tuple, list)) and k))
        except Exception:
            pass

    n_xs = sum(len(v) for v in marker_db.values())

    meta: dict = {
        "format":           "xns11",
        "is_geometry":      True,
        "reach_names":      reach_names,
        "n_reaches":        len(reach_names),
        "n_cross_sections": n_xs,
        "n_total_keys":     n_loaded + n_no_marker,
        "n_no_marker":      n_no_marker,
        "marker_db":        marker_db,
        # compatibility stubs
        "quantities":   [],
        "node_ids":     [], "n_nodes":      0,
        "catchment_ids":[], "n_catchments": 0,
    }

    return xns, meta


def _extract_marker_z(cs) -> dict:
    """
    Extract z-elevations for MIKE 11 markers 1, 2, 3 from a CrossSection object.

    Tries these sources in order until one succeeds:
      1. cs.markers  — dedicated markers property (4th column / index 3)
      2. cs.raw      — raw DataFrame, search for marker + z columns
      3. cs.raw_data — older attribute name for raw data
      4. cs.to_dataframe() — explicit conversion
    """
    # ── Source 1: cs.markers ─────────────────────────────────────────────────
    try:
        m = cs.markers
        if m is not None:
            result = _parse_markers_obj(m)
            if result:
                return result
    except Exception:
        pass

    # ── Sources 2-4: raw tabular data ─────────────────────────────────────────
    for raw_getter in (
        lambda: getattr(cs, "raw",      None),
        lambda: getattr(cs, "raw_data", None),
        lambda: cs.to_dataframe() if callable(getattr(cs, "to_dataframe", None)) else None,
    ):
        try:
            raw = raw_getter()
            if raw is None:
                continue
            result = _parse_raw_df(raw)
            if result:
                return result
        except Exception:
            pass

    return {}


def _parse_markers_obj(markers) -> dict:
    """
    Parse whatever cs.markers returns into {marker_id: z_float}.
    Handles DataFrame, dict, Series, and sequence-of-objects.
    """
    result: dict = {}

    # ── DataFrame ─────────────────────────────────────────────────────────────
    if hasattr(markers, "iloc") and hasattr(markers, "iterrows"):
        df = markers

        # z column: prefer index 3 (4th col) as specified; fallback to named
        n_cols = len(df.columns)
        z_col_idx = 3 if n_cols >= 4 else (n_cols - 1 if n_cols > 0 else None)

        # Also look for a named z column
        z_named = next(
            (c for c in df.columns
             if str(c).lower() in ("z", "level", "elevation", "z_value",
                                    "zlevel", "z_level")),
            None,
        )

        # ── Read marker_id ALWAYS from column 0 ──────────────────────────────
        # The row index is unreliable: when not all markers are present
        # (e.g. only markers 2 and 3), pandas assigns row indices [1, 2]
        # which would incorrectly make index=1 appear as marker 1 (left bank)
        # while it is actually marker 2 (bed).  Column 0 always holds the
        # correct marker number regardless of how many rows exist.

        for _idx, row in df.iterrows():
            try:
                mk = int(row.iloc[0])          # marker ID is always in col 0
            except Exception:
                continue
            if mk not in (1, 2, 3):
                continue
            try:
                if z_named:
                    result[mk] = float(row[z_named])
                elif z_col_idx is not None:
                    result[mk] = float(row.iloc[z_col_idx])
            except Exception:
                pass

        if result:
            return result

        # Last resort: last column, marker_id still from col 0
        if not result and n_cols > 0:
            for _idx, row in df.iterrows():
                try:
                    mk = int(row.iloc[0])
                    if mk in (1, 2, 3):
                        result[mk] = float(row.iloc[-1])
                except Exception:
                    pass
        return result

    # ── dict ──────────────────────────────────────────────────────────────────
    if isinstance(markers, dict):
        for k, v in markers.items():
            try:
                mk = int(k)
                if mk in (1, 2, 3):
                    result[mk] = float(getattr(v, "z", v))
            except Exception:
                pass
        return result

    # ── Series indexed by marker_id ───────────────────────────────────────────
    if hasattr(markers, "loc") and hasattr(markers, "index"):
        for mk in (1, 2, 3):
            try:
                val = markers.loc[mk]
                z = float(val.iloc[3] if hasattr(val, "iloc") and len(val) >= 4
                          else val)
                result[mk] = z
            except Exception:
                pass
        if result:
            return result

    # ── Sequence of objects / namedtuples ─────────────────────────────────────
    try:
        for item in markers:
            mk = z = None
            for id_attr in ("marker_id", "marker", "id", "number", "type"):
                v = getattr(item, id_attr, None)
                if v is not None:
                    try:
                        mk = int(v); break
                    except Exception:
                        pass
            if mk is None:
                try:
                    mk = int(item[0]) if hasattr(item, "__getitem__") else None
                except Exception:
                    pass
            if mk not in (1, 2, 3):
                continue
            for z_attr in ("z", "level", "elevation", "z_value"):
                v = getattr(item, z_attr, None)
                if v is not None:
                    try:
                        z = float(v); break
                    except Exception:
                        pass
            if z is None:
                try:
                    z = float(item[3]) if hasattr(item, "__getitem__") and len(item) >= 4 else None
                except Exception:
                    pass
            if mk and z is not None:
                result[mk] = z
    except Exception:
        pass

    return result


def _parse_raw_df(df) -> dict:
    """
    Extract marker z-values from a raw cross-section DataFrame.
    Searches for a marker-flag column and a z/level column.
    """
    if not hasattr(df, "columns"):
        return {}

    result: dict = {}

    # Find marker column
    mk_col = next(
        (c for c in df.columns
         if str(c).lower() in ("marker", "mark", "mark_type", "markers",
                                "marktype", "flag", "code")),
        None,
    )

    # Find z column
    z_col = next(
        (c for c in df.columns
         if str(c).lower() in ("z", "level", "elevation", "z_value")),
        None,
    )
    if z_col is None and len(df.columns) >= 2:
        z_col = df.columns[1]   # second column is typically z in MIKE format

    if mk_col is None or z_col is None:
        return result

    for _, row in df.iterrows():
        try:
            mk = int(row[mk_col])
            if mk in (1, 2, 3):
                result[mk] = float(row[z_col])
        except Exception:
            pass

    return result


# backward-compat alias for older callers
_parse_markers_4th_col = _parse_markers_obj

def _import_xs_collection():
    """Try to import CrossSectionCollection from mikeio1d (multiple paths)."""
    for path in (
        "mikeio1d.cross_sections",
        "mikeio1d",
        "mikeio1d.result_network",
    ):
        try:
            mod = __import__(path, fromlist=["CrossSectionCollection"])
            return getattr(mod, "CrossSectionCollection")
        except Exception:
            continue
    return None


def _xs_attr(xs, *attr_names, default=None):
    """Return the first non-None attribute from *attr_names* on *xs*."""
    for name in attr_names:
        v = getattr(xs, name, None)
        if v is not None:
            return v
    return default


def get_marker_levels_for_reach(
    xns_file_dict: dict,
    reach_name: str,
    target_chainages: list | None = None,
) -> dict:
    """
    Return bed (marker 2), left-bank (marker 1), right-bank (marker 3)
    elevation profiles for *reach_name*, interpolated onto *target_chainages*.

    Reads from the ``marker_db`` that was built during xns11 loading.

    Parameters
    ----------
    xns_file_dict    : dict returned by load_file() for an xns11 file
    reach_name       : reach name as stored in the xns11 file
    target_chainages : result-file chainages to interpolate onto (optional)

    Returns
    -------
    dict with keys ``chainages``, ``bed``, ``left_bank``, ``right_bank``.
    Each value is a list[float] or None.
    """
    meta      = xns_file_dict.get("metadata", {})
    marker_db = meta.get("marker_db", {})

    if not marker_db:
        return {"chainages": [], "bed": None, "left_bank": None, "right_bank": None}

    # ── Find the reach (exact → case-insensitive → normalized) ───────────────
    reach_data: dict[float, dict[int, float]] | None = None

    reach_data = marker_db.get(reach_name)
    if reach_data is None:
        rn_low = str(reach_name).lower()
        for r in marker_db:
            if str(r).lower() == rn_low:
                reach_data = marker_db[r]
                break
    if reach_data is None:
        import re
        rn_norm = re.sub(r"[^a-z0-9]", "", str(reach_name).lower())
        for r in marker_db:
            if re.sub(r"[^a-z0-9]", "", str(r).lower()) == rn_norm:
                reach_data = marker_db[r]
                break

    if not reach_data:
        return {"chainages": [], "bed": None, "left_bank": None, "right_bank": None}

    xns_ch   = sorted(reach_data.keys())
    bed_raw  = [reach_data[c].get(2) for c in xns_ch]
    lb_raw   = [reach_data[c].get(1) for c in xns_ch]
    rb_raw   = [reach_data[c].get(3) for c in xns_ch]

    result = {
        "chainages":   xns_ch,
        "bed":         bed_raw   if any(v is not None for v in bed_raw)  else None,
        "left_bank":   lb_raw    if any(v is not None for v in lb_raw)   else None,
        "right_bank":  rb_raw    if any(v is not None for v in rb_raw)   else None,
    }

    if target_chainages and xns_ch:
        result["chainages"]  = target_chainages
        result["bed"]        = _interp_marker(xns_ch, bed_raw,  target_chainages)
        result["left_bank"]  = _interp_marker(xns_ch, lb_raw,   target_chainages)
        result["right_bank"] = _interp_marker(xns_ch, rb_raw,   target_chainages)

    return result


def _interp_marker(src_ch: list, src_vals: list, target_ch: list) -> list | None:
    """Linearly interpolate marker z-values onto target chainages."""
    valid = [(c, v) for c, v in zip(src_ch, src_vals) if v is not None]
    if len(valid) < 2:
        return None
    ch_arr  = np.array([v[0] for v in valid], dtype=float)
    val_arr = np.array([v[1] for v in valid], dtype=float)
    try:
        return np.interp(target_ch, ch_arr, val_arr).tolist()
    except Exception:
        return None

def save_uploaded(uploaded_file) -> str:
    """
    Save a Streamlit UploadedFile to disk. Returns the path string.

    If a file with the same name already exists in ./tmp, a numeric suffix
    is appended (e.g. results.dfsu → results_1.dfsu) so uploads with identical
    names never overwrite each other and never collide on the filesystem.
    """
    tmp_dir = Path("./tmp")
    tmp_dir.mkdir(exist_ok=True)

    original = Path(uploaded_file.name)
    stem, suffix = original.stem, original.suffix
    dest = tmp_dir / original.name

    counter = 1
    while dest.exists():
        dest = tmp_dir / f"{stem}_{counter}{suffix}"
        counter += 1

    dest.write_bytes(uploaded_file.getbuffer())
    return str(dest)


# ── MIKE flexible-mesh (.dfsu) loader ─────────────────────────────────────────

def _load_dfsu(filepath: str):
    """
    Load a MIKE flexible-mesh file (.dfsu) via mikeio.read().

    dfsu files store results on an unstructured triangular/quad mesh.
    Each item is shape (time, n_elements).  For mapping/export the element
    centroid coordinates (x, y) come from the mesh geometry.
    """
    import mikeio

    ds = mikeio.read(filepath)

    meta: dict[str, Any] = {
        "format":   "dfsu",
        "dfs_kind": "dfsu",
        "is_mesh":  True,
    }

    # ── time axis ──────────────────────────────────────────────────────────────
    try:
        meta["start_time"]  = pd.Timestamp(ds.start_time)
        meta["end_time"]    = pd.Timestamp(ds.end_time)
        meta["n_timesteps"] = ds.n_timesteps
        meta["time_index"]  = ds.time
    except Exception:
        meta["n_timesteps"] = 0
        meta["time_index"]  = None

    # ── items ──────────────────────────────────────────────────────────────────
    items_meta: list[dict] = []
    try:
        for item in ds.items:
            entry = {"name": str(item.name)}
            try:
                entry["unit"] = str(item.unit.name)
            except Exception:
                entry["unit"] = ""
            try:
                entry["item_type"] = str(item.type.name)
            except Exception:
                entry["item_type"] = ""
            items_meta.append(entry)
    except Exception:
        pass

    meta["items_meta"] = items_meta
    meta["items"]      = [e["name"] for e in items_meta]
    meta["quantities"] = meta["items"]
    meta["n_items"]    = len(items_meta)

    # ── mesh geometry: element centroids ──────────────────────────────────────
    try:
        geom = ds.geometry
        meta["geometry_type"] = type(geom).__name__
        try:
            ec = np.asarray(geom.element_coordinates)   # (n_elem, 3): x, y, z
            meta["element_x"] = ec[:, 0].tolist()
            meta["element_y"] = ec[:, 1].tolist()
            meta["n_elements"] = int(ec.shape[0])
        except Exception:
            meta["n_elements"] = 0
        for attr in ("projection_string", "n_nodes"):
            try:
                v = getattr(geom, attr, None)
                if v is not None:
                    meta[attr] = v
            except Exception:
                pass
    except Exception:
        meta["geometry_type"] = "unknown"
        meta["n_elements"]    = 0

    try:
        meta["shape"] = tuple(ds.shape)
    except Exception:
        meta["shape"] = ()

    # No 1D nodes / reaches / catchments
    meta.update({"node_ids": [], "reach_names": [], "catchment_ids": [],
                 "n_nodes": meta.get("n_nodes", 0),
                 "n_reaches": 0, "n_catchments": 0})

    return ds, meta


def read_dfsu_values(file_dict: dict, item_name: str,
                     time_index: int = 0) -> "np.ndarray | None":
    """dfsu → 1D array of element values (n_elements,) at one timestep."""
    ds = file_dict.get("obj")
    if ds is None:
        return None
    try:
        vals = np.asarray(ds[item_name].values)     # (time, n_elem)
        if vals.ndim == 2:
            return vals[time_index]
        if vals.ndim == 1:
            return vals
        return None
    except Exception:
        return None


def list_computed_dfsu_items(file_dict: dict) -> dict:
    """Same keyword detection as dfs2, applied to a dfsu file's items."""
    meta  = file_dict.get("metadata", {})
    items = meta.get("items", [])
    out: dict[str, str] = {}
    depth_src = _find_item_by_keywords(items, _DEPTH_KWS)
    if depth_src:
        out["Max H Water Depth"] = depth_src
    surf_src = _find_item_by_keywords(items, _SURFACE_KWS)
    if surf_src:
        out["Max Surface Elevation"] = surf_src
    return out


def compute_dfsu_max_values(file_dict: dict, source_item: str) -> "np.ndarray | None":
    """Temporal maximum per element (n_elements,) for a dfsu item."""
    ds = file_dict.get("obj")
    if ds is None:
        return None
    try:
        vals = np.asarray(ds[source_item].values).astype(float)   # (t, n_elem)
        vals = np.where(np.abs(vals) > 1e30, np.nan, vals)
        if vals.ndim == 2:
            with np.errstate(all="ignore"):
                return np.nanmax(vals, axis=0)
        if vals.ndim == 1:
            return vals
        return None
    except Exception:
        return None


def dfsu_max_values_by_kind(file_dict: dict, kind: str) -> "tuple":
    """Resolve 'depth'/'surface' to a temporal-max element array for a dfsu file."""
    computed = list_computed_dfsu_items(file_dict)
    label = ("Max H Water Depth" if kind == "depth"
             else "Max Surface Elevation")
    src = computed.get(label)
    if src is None:
        return None, None
    return compute_dfsu_max_values(file_dict, src), src


def dfsu_to_dataframe(file_dict: dict,
                      values: "np.ndarray") -> pd.DataFrame:
    """
    Build a point table from dfsu element values:
        columns = [x, y, value]  (one row per mesh element)
    """
    meta = file_dict.get("metadata", {})
    arr  = np.asarray(values, dtype=float)
    arr  = np.where(np.abs(arr) > 1e30, np.nan, arr)

    ex = meta.get("element_x")
    ey = meta.get("element_y")
    n  = len(arr)

    data: dict = {}
    if ex and len(ex) == n:
        data["x"] = ex
    if ey and len(ey) == n:
        data["y"] = ey
    data["value"] = arr
    return pd.DataFrame(data)


def suggest_dfsu_cellsize(file_dict: dict) -> float:
    """
    Suggest a sensible default grid cell size for a dfsu mesh, based on the
    mesh extent and element count (roughly the median element spacing).
    """
    meta = file_dict.get("metadata", {})
    ex = np.asarray(meta.get("element_x", []), dtype=float)
    ey = np.asarray(meta.get("element_y", []), dtype=float)
    if ex.size == 0 or ey.size == 0:
        return 10.0
    xmin, xmax = float(np.nanmin(ex)), float(np.nanmax(ex))
    ymin, ymax = float(np.nanmin(ey)), float(np.nanmax(ey))
    area     = max((xmax - xmin) * (ymax - ymin), 1.0)
    per_elem = area / max(ex.size, 1)
    cs       = float(np.sqrt(per_elem))
    return round(cs, 2) if cs > 0 else 10.0


def dfsu_interp_to_grid(
    file_dict: dict,
    item_name: str,
    cellsize: float,
    time_index: "int | None" = None,
    reduce_max: bool = False,
) -> "dict | None":
    """
    Interpolate a dfsu (flexible-mesh) item onto a regular grid — the
    ``.dfsu → .dfs2`` step of the export workflow.

    Uses mikeio's native overset-grid + interpolation so the result is a
    true regular grid (same engine that writes a real .dfs2 file), rather
    than a crude centroid binning.

    Parameters
    ----------
    item_name   : the dfsu item to convert.
    cellsize    : regular grid cell size (same units as the mesh, usually m).
    time_index  : timestep to extract; ignored when ``reduce_max`` is True.
    reduce_max  : if True, take the temporal maximum over all timesteps first.

    Returns a dict describing the regular grid:
        {
          "grid":     2D ndarray (ny, nx)  — row 0 = south (bottom-up),
          "nx", "ny": grid dimensions,
          "dx", "dy": cell sizes,
          "x0", "y0": lower-left corner coordinates,
          "x", "y":   1D coordinate arrays (cell centres),
          "dataset":  the mikeio Dataset on the Grid2D (for .dfs2 writing),
        }
    or None if interpolation could not be performed.
    """
    import mikeio

    ds = file_dict.get("obj")
    if ds is None:
        return None

    try:
        # Select the single item as its own dataset
        da = ds[item_name]

        # Reduce in the mesh domain first (cheaper than gridding every step)
        if reduce_max:
            try:
                da = da.max(axis="time")
            except Exception:
                # Fallback: manual temporal max on the raw values
                vals = np.asarray(da.values, dtype=float)
                vals = np.where(np.abs(vals) > 1e30, np.nan, vals)
                if vals.ndim == 2:
                    with np.errstate(all="ignore"):
                        red = np.nanmax(vals, axis=0)
                    da = da.isel(time=0)
                    da.values = red
        elif time_index is not None:
            try:
                da = da.isel(time=time_index)
            except Exception:
                pass

        # Build a regular overset grid over the mesh at the requested cell size
        geom = ds.geometry
        grid = geom.get_overset_grid(dx=float(cellsize))

        # Interpolate the mesh data onto the regular grid → dfs2-style dataset.
        # n_nearest must not exceed the element count (small meshes), so cap it.
        try:
            n_elem = int(getattr(geom, "n_elements", 0)) or len(da.values.ravel())
        except Exception:
            n_elem = 5
        n_near = max(1, min(5, n_elem))
        try:
            da_grid = da.interp_like(grid, n_nearest=n_near)
        except TypeError:
            # Older/newer signature without n_nearest
            da_grid = da.interp_like(grid)

        # Extract the 2D array. mikeio Grid2D arrays are (y, x), row 0 = south.
        arr = np.asarray(da_grid.values, dtype=float)
        if arr.ndim == 3:           # (time, y, x) — collapse a singleton time
            arr = arr[0]
        arr = np.where(np.abs(arr) > 1e30, np.nan, arr)

        g = da_grid.geometry        # Grid2D
        return {
            "grid":    arr,
            "ny":      int(arr.shape[0]),
            "nx":      int(arr.shape[1]),
            "dx":      float(getattr(g, "dx", cellsize)),
            "dy":      float(getattr(g, "dy", cellsize)),
            "x0":      float(np.min(g.x)) if hasattr(g, "x") else 0.0,
            "y0":      float(np.min(g.y)) if hasattr(g, "y") else 0.0,
            "x":       np.asarray(g.x) if hasattr(g, "x") else None,
            "y":       np.asarray(g.y) if hasattr(g, "y") else None,
            "dataset": da_grid,
        }
    except Exception as exc:
        # Record the real reason so the UI/log can show it instead of a
        # generic "interpolation failed". Common causes: a synthetic label
        # passed instead of a real item, or an unusual mesh geometry.
        file_dict.setdefault("metadata", {})["last_interp_error"] = (
            f"{type(exc).__name__}: {exc}")
        return None


def grid_dict_to_dfs2_bytes(grid_info: dict) -> "bytes | None":
    """
    Write the interpolated regular grid (from ``dfsu_interp_to_grid``) to an
    actual .dfs2 file and return its raw bytes — the materialised
    ``.dfsu → .dfs2`` artefact.
    """
    import tempfile, os
    ds = grid_info.get("dataset")
    if ds is None:
        return None
    tmp = tempfile.NamedTemporaryFile(suffix=".dfs2", delete=False)
    tmp.close()
    try:
        ds.to_dfs(tmp.name)
        with open(tmp.name, "rb") as fh:
            return fh.read()
    except Exception:
        return None
    finally:
        try:
            os.unlink(tmp.name)
        except Exception:
            pass


def grid_dict_to_asc(grid_info: dict, nodata: float = -9999.0) -> str:
    """
    Convert the interpolated regular grid (from ``dfsu_interp_to_grid``) to
    ESRI ASCII (.asc) text — the ``.dfs2 → .asc`` step.

    The grid is stored bottom-up (row 0 = south); ESRI .asc expects rows
    top-down (north first), so it is flipped vertically.
    """
    arr = np.asarray(grid_info["grid"], dtype=float)
    ny, nx = arr.shape
    dx = float(grid_info.get("dx", 1.0)) or 1.0
    x0 = float(grid_info.get("x0", 0.0))
    y0 = float(grid_info.get("y0", 0.0))

    # ESRI corner convention: xllcorner/yllcorner are the OUTER corner of the
    # lower-left cell. Grid2D x/y are cell centres, so shift by half a cell.
    xll = x0 - dx / 2.0
    yll = y0 - dx / 2.0

    out = np.where(np.isfinite(arr) & (np.abs(arr) < 1e30), arr, nodata)
    out = np.flipud(out)        # north first

    header = (
        f"ncols        {nx}\n"
        f"nrows        {ny}\n"
        f"xllcorner    {xll:.6f}\n"
        f"yllcorner    {yll:.6f}\n"
        f"cellsize     {dx:.6f}\n"
        f"NODATA_value {nodata:g}\n"
    )
    lines = [" ".join(f"{v:g}" for v in row) for row in out]
    return header + "\n".join(lines) + "\n"


def dfsu_to_asc(file_dict: dict,
                values: "np.ndarray",
                cellsize: "float | None" = None,
                nodata: float = -9999.0,
                item_name: "str | None" = None,
                time_index: "int | None" = None,
                reduce_max: bool = False) -> str:
    """
    Convert dfsu element data to ESRI ASCII (.asc) using the two-step
    ``.dfsu → .dfs2 → .asc`` workflow (mesh interpolated onto a regular grid,
    then written as ASCII).

    Preferred call style supplies *item_name* (+ *time_index* or
    *reduce_max*) so the mesh can be interpolated natively:

        dfsu_to_asc(fd, None, cellsize=50, item_name="Total water depth",
                    reduce_max=True)

    Backwards-compatible fallback: if *item_name* is None, the supplied
    pre-computed element ``values`` are binned onto a grid (legacy behaviour).
    """
    if cellsize is None:
        cellsize = suggest_dfsu_cellsize(file_dict)

    # ── Preferred path: native mesh → grid interpolation ─────────────────────
    if item_name is not None:
        grid_info = dfsu_interp_to_grid(
            file_dict, item_name, cellsize,
            time_index=time_index, reduce_max=reduce_max)
        if grid_info is not None:
            return grid_dict_to_asc(grid_info, nodata=nodata)

    # ── Legacy fallback: bin the provided element values ─────────────────────
    meta = file_dict.get("metadata", {})
    arr  = np.asarray(values, dtype=float)
    arr  = np.where(np.abs(arr) > 1e30, np.nan, arr)

    ex = np.asarray(meta.get("element_x", []), dtype=float)
    ey = np.asarray(meta.get("element_y", []), dtype=float)
    if ex.size == 0 or ey.size == 0 or ex.size != arr.size:
        raise ValueError("dfsu element coordinates unavailable for rasterisation")

    xmin, xmax = float(np.nanmin(ex)), float(np.nanmax(ex))
    ymin, ymax = float(np.nanmin(ey)), float(np.nanmax(ey))

    ncols = max(int(np.ceil((xmax - xmin) / cellsize)) + 1, 1)
    nrows = max(int(np.ceil((ymax - ymin) / cellsize)) + 1, 1)

    acc = np.zeros((nrows, ncols), dtype=float)
    cnt = np.zeros((nrows, ncols), dtype=float)
    for xv, yv, val in zip(ex, ey, arr):
        if not np.isfinite(val):
            continue
        col = min(max(int((xv - xmin) / cellsize), 0), ncols - 1)
        row = min(max(int((yv - ymin) / cellsize), 0), nrows - 1)
        acc[row, col] += val
        cnt[row, col] += 1.0

    with np.errstate(invalid="ignore"):
        grid = np.where(cnt > 0, acc / cnt, np.nan)

    out = np.flipud(np.where(np.isfinite(grid), grid, nodata))
    header = (
        f"ncols        {ncols}\n"
        f"nrows        {nrows}\n"
        f"xllcorner    {xmin:.6f}\n"
        f"yllcorner    {ymin:.6f}\n"
        f"cellsize     {cellsize:.6f}\n"
        f"NODATA_value {nodata:g}\n"
    )
    lines = [" ".join(f"{v:g}" for v in row) for row in out]
    return header + "\n".join(lines) + "\n"


# ── Tabular (.xlsx / .csv) loader ─────────────────────────────────────────────

def _load_tabular(filepath: str):
    """
    Load a spreadsheet (.xlsx) or CSV (.csv) into a dict of DataFrames.

    xlsx → one DataFrame per sheet.
    csv  → a single DataFrame under the sheet name 'data'.
    """
    ext = Path(filepath).suffix.lower()

    sheets: dict[str, pd.DataFrame] = {}
    if ext == ".csv":
        # Try several separators / encodings and keep the parse that yields
        # the most columns (a wrong separator collapses everything into one).
        best_df = None
        best_cols = 0
        for kwargs in ({}, {"sep": ";"}, {"sep": "\t"},
                       {"encoding": "latin-1"},
                       {"sep": ";", "encoding": "latin-1"},
                       {"sep": "\t", "encoding": "latin-1"}):
            try:
                df = pd.read_csv(filepath, **kwargs)
            except Exception:
                continue
            if df is not None and df.shape[1] > best_cols:
                best_df, best_cols = df, df.shape[1]
        if best_df is None:
            raise ValueError("Could not parse CSV file.")
        sheets["data"] = best_df
    else:  # .xlsx
        xl = pd.read_excel(filepath, sheet_name=None)   # dict of sheets
        for name, df in xl.items():
            sheets[str(name)] = df

    meta: dict[str, Any] = {
        "format":      ext.lstrip("."),
        "is_tabular":  True,
        "sheet_names": list(sheets.keys()),
        "n_sheets":    len(sheets),
        "shapes":      {k: tuple(v.shape) for k, v in sheets.items()},
        # compatibility stubs
        "items": [], "quantities": [],
        "node_ids": [], "reach_names": [], "catchment_ids": [],
        "n_nodes": 0, "n_reaches": 0, "n_catchments": 0,
    }

    # store the dict of DataFrames as the object
    return sheets, meta


def read_tabular_sheet(file_dict: dict, sheet_name: str) -> pd.DataFrame:
    """Return one sheet/DataFrame from a loaded tabular file."""
    obj = file_dict.get("obj")
    if isinstance(obj, dict):
        return obj.get(sheet_name, pd.DataFrame())
    return pd.DataFrame()

