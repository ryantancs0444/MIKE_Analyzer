"""
utils/xns_editor.py — helpers for the XNS Editor toolkit.

Thin, defensive wrappers around a mikeio1d ``CrossSectionCollection`` (the
object stored as ``file_dict["obj"]`` for a loaded .xns11 file).  All geometry
edits are performed on the ``cs.raw`` DataFrame, which mikeio1d exposes with
columns: markers, marker_labels, x, z, resistance.

The functions here never import mikeio1d directly — they operate on whatever
collection / cross-section object is handed in, so they stay version-tolerant
and unit-testable with a mock.
"""

from __future__ import annotations

import pandas as pd

RAW_COLUMNS = ["markers", "marker_labels", "x", "z", "resistance"]
BANK_BED_MARKERS = {"1": "Left bank", "2": "Bed / lowest", "3": "Right bank"}

# id → human label, used to keep the marker_labels column in sync.
MARKER_LABELS = {"1": "Left bank", "2": "Bed", "3": "Right bank",
                 "4": "Left levee", "5": "Right levee"}


def labels_from_markers(markers_cell) -> str:
    """Human labels for a comma-separated marker cell (keeps grid in sync)."""
    ids = [t.strip() for t in str(markers_cell or "").split(",") if t.strip()]
    return ",".join(MARKER_LABELS.get(i, i) for i in ids)


def sync_marker_labels(df: pd.DataFrame) -> pd.DataFrame:
    """Return a copy with marker_labels recomputed from the markers column."""
    out = df.copy()
    out["marker_labels"] = out["markers"].apply(labels_from_markers)
    return out


def update_marker_db(file_dict: dict, reach: str, chainage: float,
                     df: pd.DataFrame) -> None:
    """Push edited bank/bed marker z-values into the file's cached marker_db so
    Longitudinal Profile and Flow Capacity (which read the cache) see them."""
    mk = marker_levels(df)                       # {"1":z,"2":z,"3":z}
    if not mk:
        return
    meta = file_dict.setdefault("metadata", {})
    mdb = meta.setdefault("marker_db", {})
    reach_map = mdb.setdefault(str(reach), {})
    z_map = reach_map.setdefault(float(chainage), {})
    for sid, z in mk.items():
        try:
            z_map[int(sid)] = float(z)
        except (TypeError, ValueError):
            pass


# ── locating cross-sections ──────────────────────────────────────────────────

def cross_section_index(obj) -> list[dict]:
    """Return [{location_id, chainage, topo_id, key}, …] for every section."""
    out: list[dict] = []
    try:
        keys = list(obj.keys())
    except Exception:
        keys = list(obj)
    for key in keys:
        if not isinstance(key, (tuple, list)) or len(key) < 2:
            continue
        loc = str(key[0])
        try:
            ch = float(key[1])
        except (TypeError, ValueError):
            continue
        topo = str(key[2]) if len(key) > 2 else "1"
        out.append({"location_id": loc, "chainage": ch,
                    "topo_id": topo, "key": tuple(key)})
    out.sort(key=lambda d: (d["location_id"], d["chainage"]))
    return out


def get_cross_section(obj, key):
    """Fetch a CrossSection via the collection, trying several access patterns."""
    accessors = [lambda: obj[tuple(key)]]
    if len(key) >= 2:
        loc, ch = key[0], key[1]
        topo = key[2] if len(key) > 2 else "1"
        accessors += [lambda: obj[loc, ch, topo],
                      lambda: obj.get(loc, ch, topo)]
    for acc in accessors:
        try:
            cs = acc()
            if cs is not None and not isinstance(cs, tuple):
                return cs
        except Exception:
            continue
    return None


# ── raw geometry get / set ───────────────────────────────────────────────────

def get_raw_df(cs) -> pd.DataFrame:
    """Return a copy of the cross-section's raw (markers/x/z/resistance) table."""
    df = cs.raw.copy()
    for col in RAW_COLUMNS:
        if col not in df.columns:
            df[col] = "" if col in ("markers", "marker_labels") else 0.0
    return df[RAW_COLUMNS]


def apply_raw_df(cs, df: pd.DataFrame) -> None:
    """Write an edited raw table back onto the cross-section (in memory)."""
    out = df.copy()
    # markers/marker_labels must be strings; x/z/resistance numeric
    out["markers"] = out["markers"].fillna("").astype(str)
    if "marker_labels" not in out.columns:
        out["marker_labels"] = ""
    out["marker_labels"] = out["marker_labels"].fillna("").astype(str)
    for c in ("x", "z", "resistance"):
        out[c] = pd.to_numeric(out[c], errors="coerce")
    if out[["x", "z"]].isna().any().any():
        raise ValueError("Every point needs a numeric x and z value.")
    out["resistance"] = out["resistance"].fillna(0.0)
    cs.raw = out[RAW_COLUMNS]


# ── geometry transforms (operate on a raw df, return a new df) ────────────────

def shift_z(df: pd.DataFrame, dz: float) -> pd.DataFrame:
    out = df.copy()
    out["z"] = pd.to_numeric(out["z"], errors="coerce") + float(dz)
    return out


def scale_z(df: pd.DataFrame, factor: float, about: str = "bed") -> pd.DataFrame:
    """Scale depths by *factor*. about='bed' keeps the lowest point fixed."""
    out = df.copy()
    z = pd.to_numeric(out["z"], errors="coerce")
    base = float(z.min()) if about == "bed" else 0.0
    out["z"] = base + (z - base) * float(factor)
    return out


def shift_x(df: pd.DataFrame, dx: float) -> pd.DataFrame:
    out = df.copy()
    out["x"] = pd.to_numeric(out["x"], errors="coerce") + float(dx)
    return out


def _has_marker(cell: str, marker: str) -> bool:
    return marker in [t.strip() for t in str(cell).split(",") if t.strip()]


def set_marker_level(df: pd.DataFrame, marker: int | str, z: float) -> pd.DataFrame:
    """Set the z of the point(s) carrying *marker* (1=LB, 2=bed, 3=RB)."""
    out = df.copy()
    m = str(marker)
    mask = out["markers"].apply(lambda s: _has_marker(s, m))
    out.loc[mask, "z"] = float(z)
    return out


def marker_levels(df: pd.DataFrame) -> dict:
    """Return {marker_id: z} for markers 1/2/3 found in the table."""
    out: dict = {}
    for _, r in df.iterrows():
        for t in str(r["markers"]).split(","):
            t = t.strip()
            if t in BANK_BED_MARKERS:
                out[t] = float(r["z"])
    return out


# ── saving ───────────────────────────────────────────────────────────────────

def save_xns11_bytes(obj, tmp_path: str) -> bytes:
    """Write the whole collection to *tmp_path* and return the file bytes."""
    obj.to_xns11(tmp_path)
    with open(tmp_path, "rb") as f:
        return f.read()
