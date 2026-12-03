"""
utils/processors.py
Data-processing helpers for MIKE Results Analyzer.
"""

from __future__ import annotations

import io
from typing import Any

import numpy as np
import pandas as pd


# ── Statistics ────────────────────────────────────────────────────────────────

def compute_statistics(df: pd.DataFrame) -> pd.DataFrame:
    """
    Compute comprehensive per-column statistics.

    Returns a DataFrame with one row per column and stats as columns:
    count, mean, std, min, p10, p25, p50, p75, p90, max,
    peak_time, min_time, range, cv (coeff. of variation).
    """
    if df.empty:
        return pd.DataFrame()

    rows: dict[str, dict[str, Any]] = {}
    for col in df.columns:
        s = df[col].dropna()
        if s.empty:
            continue
        rows[col] = {
            "count":     int(len(s)),
            "mean":      s.mean(),
            "std":       s.std(),
            "min":       s.min(),
            "p10":       s.quantile(0.10),
            "p25":       s.quantile(0.25),
            "p50":       s.quantile(0.50),
            "p75":       s.quantile(0.75),
            "p90":       s.quantile(0.90),
            "max":       s.max(),
            "peak_time": s.idxmax(),
            "min_time":  s.idxmin(),
            "range":     s.max() - s.min(),
            "cv":        (s.std() / s.mean()) if s.mean() != 0 else np.nan,
        }

    if not rows:
        return pd.DataFrame()

    return pd.DataFrame(rows).T


def format_stats(stats: pd.DataFrame, decimals: int = 4) -> pd.DataFrame:
    """Round numerics and format datetime columns for display."""
    if stats.empty:
        return stats

    out = stats.copy()
    num_cols = out.select_dtypes(include=[np.number]).columns
    out[num_cols] = out[num_cols].round(decimals)

    for col in ("peak_time", "min_time"):
        if col in out.columns:
            try:
                out[col] = pd.to_datetime(out[col]).dt.strftime("%Y-%m-%d %H:%M")
            except Exception:
                pass
    return out


# ── Resampling / filtering ────────────────────────────────────────────────────

def resample(df: pd.DataFrame, freq: str = "1h") -> pd.DataFrame:
    """Resample to a coarser frequency (mean aggregation)."""
    try:
        return df.resample(freq).mean()
    except Exception:
        return df


def clip_daterange(df: pd.DataFrame,
                   start: pd.Timestamp | None,
                   end:   pd.Timestamp | None) -> pd.DataFrame:
    """Slice a time-indexed DataFrame to [start, end]."""
    if df.empty:
        return df
    if start:
        df = df.loc[df.index >= start]
    if end:
        df = df.loc[df.index <= end]
    return df


def rolling_stats(series: pd.Series,
                   window: int = 12) -> pd.DataFrame:
    """Compute rolling mean ± 1 std."""
    rm  = series.rolling(window).mean()
    rs  = series.rolling(window).std()
    return pd.DataFrame({
        "rolling_mean":   rm,
        "rolling_upper":  rm + rs,
        "rolling_lower":  rm - rs,
    })


# ── Time-series alignment ─────────────────────────────────────────────────────

def align_series(series_dict: dict[str, pd.Series],
                  method: str = "inner") -> dict[str, pd.Series]:
    """
    Align multiple Series to a common DatetimeIndex.
    method='inner'  → only overlapping periods
    method='outer'  → all periods, NaN fill
    """
    if not series_dict:
        return {}
    combined = pd.concat(series_dict, axis=1, join=method)
    return {col: combined[col] for col in combined.columns}


# ── Volume / integral ─────────────────────────────────────────────────────────

def compute_volume(series: pd.Series) -> float:
    """
    Trapezoidal integration of a discharge series.
    Assumes discharge in m³/s and DatetimeIndex → returns volume in m³.
    Returns NaN on failure.
    """
    try:
        t_sec = (series.index - series.index[0]).total_seconds().values
        return float(np.trapz(series.values, t_sec))
    except Exception:
        return float("nan")


# ── Export helpers ────────────────────────────────────────────────────────────

def df_to_csv_bytes(df: pd.DataFrame) -> bytes:
    """Serialize DataFrame to UTF-8 CSV bytes."""
    return df.to_csv(index=True).encode("utf-8")


def dict_to_excel_bytes(data: dict[str, pd.DataFrame]) -> bytes:
    """
    Write multiple DataFrames to an in-memory Excel workbook.
    Keys become sheet names (truncated to 31 chars).
    Returns raw bytes.
    """
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as writer:
        for sheet, frame in data.items():
            frame.to_excel(writer, sheet_name=sheet[:31], index=True)
    return buf.getvalue()


# ── Utility ───────────────────────────────────────────────────────────────────

def human_duration(n_steps: int, ti: pd.DatetimeIndex | None) -> str:
    """Return a human-readable duration string from a time index."""
    if ti is None or len(ti) < 2:
        return f"{n_steps} steps"
    try:
        delta = ti[-1] - ti[0]
        days  = delta.days
        hours = delta.seconds // 3600
        if days:
            return f"{days}d {hours}h  ({n_steps} steps)"
        return f"{hours}h  ({n_steps} steps)"
    except Exception:
        return f"{n_steps} steps"


def infer_unit(quantity: str) -> str:
    """Guess the physical unit from a quantity name string."""
    q = quantity.lower()
    if "water" in q or "level" in q or "head" in q or "depth" in q:
        return "m"
    if "discharge" in q or "flow" in q:
        return "m³/s"
    if "velocity" in q:
        return "m/s"
    if "volume" in q:
        return "m³"
    if "rainfall" in q or "rain" in q:
        return "mm/h"
    if "runoff" in q:
        return "m³/s"
    if "pressure" in q:
        return "Pa"
    return ""


# ── Reach-name matching (result file ↔ xns11) ─────────────────────────────────

import re
from difflib import SequenceMatcher


def _norm_reach(s: str) -> str:
    """Normalise a reach name: lowercase, remove all non-alphanumeric chars."""
    return re.sub(r"[^a-z0-9]", "", str(s).lower())


# Confidence labels returned by match_reach()
CONF_EXACT      = "exact"
CONF_CASE       = "case-insensitive"
CONF_NORM       = "normalized"
CONF_PARTIAL    = "partial"
CONF_FUZZY      = "fuzzy"
CONF_NONE       = "no match"

# Badge colours for each confidence level
CONF_BADGE = {
    CONF_EXACT:   ("badge-green", "✓ Exact"),
    CONF_CASE:    ("badge-green", "✓ Case"),
    CONF_NORM:    ("badge-cyan",  "≈ Normalized"),
    CONF_PARTIAL: ("badge-amber", "⊂ Partial"),
    CONF_FUZZY:   ("badge-amber", "~ Fuzzy"),
    CONF_NONE:    ("badge-gray",  "✗ No match"),
}


def match_reach(target: str, candidates: list) -> tuple:
    """
    Find the best matching xns11 reach name for *target*.

    Matching cascade (stops at first hit):
      1. Exact string equality
      2. Case-insensitive equality
      3. Normalised equality  (strip spaces / punctuation / case)
      4. Partial containment  (normalised one is substring of the other)
      5. Fuzzy similarity     (SequenceMatcher ratio ≥ 0.55)

    Returns
    -------
    (matched_name | None, confidence_label)
    """
    if not candidates:
        return None, CONF_NONE

    t      = str(target)
    t_low  = t.lower()
    t_norm = _norm_reach(t)

    # 1. Exact
    if t in candidates:
        return t, CONF_EXACT

    # 2. Case-insensitive
    for c in candidates:
        if str(c).lower() == t_low:
            return c, CONF_CASE

    # 3. Normalised
    for c in candidates:
        if _norm_reach(c) == t_norm:
            return c, CONF_NORM

    # 4. Partial (normalised)
    for c in candidates:
        cn = _norm_reach(c)
        if t_norm and cn and (t_norm in cn or cn in t_norm):
            return c, CONF_PARTIAL

    # 5. Fuzzy
    best_c, best_r = None, 0.0
    for c in candidates:
        r = SequenceMatcher(None, t_norm, _norm_reach(c)).ratio()
        if r > best_r:
            best_c, best_r = c, r

    if best_r >= 0.55 and best_c is not None:
        label = f"{CONF_FUZZY} ({best_r:.0%})"
        return best_c, label

    return None, CONF_NONE


def build_match_table(result_reaches: list, xns_reaches: list) -> "pd.DataFrame":
    """
    Build a full match table for all reaches in the result file.

    Returns DataFrame with columns:
        Result Reach | XNS11 Reach | Confidence | Matched
    """
    rows = []
    for r in result_reaches:
        matched, conf = match_reach(str(r), [str(x) for x in xns_reaches])
        rows.append({
            "Result Reach": str(r),
            "XNS11 Reach":  str(matched) if matched else "— no match —",
            "Confidence":   conf,
            "Matched":      matched is not None,
        })
    return pd.DataFrame(rows)
