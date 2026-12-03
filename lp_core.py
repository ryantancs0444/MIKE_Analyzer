"""
lp_core.py
Longitudinal-profile extraction + the "Simulated Design Water Level" plotting
standard (fixed ARI color/style table). The figure itself is drawn by
lp_render.render_profile() from an LPSpec (lp_spec.py); plot_profile() below is
the old entry point, kept as a thin wrapper.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from utils.loaders import read_all_reach_profiles, get_reach_chainages, get_marker_levels_for_reach
from utils.flow_capacity import get_reach_coordinates

DASHDOTDOT = (0, (5, 1.5, 1, 1.5, 1, 1.5))
STANDARD = {
    "normal water level": dict(color="#5B9BD5", ls="--",       lw=1.6, marker=None, z=5),
    "dry weather flow":   dict(color="#A6A6A6", ls="--",       lw=1.6, marker=None, z=5),
    "2 ari":              dict(color="#5B9BD5", ls=":",        lw=1.6, marker=None, z=5),
    "5 ari":              dict(color="#4472C4", ls="-",        lw=1.6, marker=None, z=5),
    "10 ari":             dict(color="#00B0F0", ls="-",        lw=1.6, marker=None, z=5),
    "20 ari":             dict(color="#70AD47", ls="-",        lw=1.6, marker=None, z=5),
    "50 ari":             dict(color="#ED7D31", ls="-",        lw=1.6, marker=None, z=5),
    "100 ari":            dict(color="#FFC000", ls="-",        lw=1.8, marker=None, z=6),
    "200 ari":            dict(color="#7030A0", ls="-",        lw=1.8, marker="o",  z=7),
    "100 ari + ccf":      dict(color="#C000C0", ls=DASHDOTDOT, lw=1.8, marker=None, z=6),
    "200 ari + ccf":      dict(color="#595959", ls=DASHDOTDOT, lw=1.8, marker=None, z=6),
    "right bank level":   dict(color="#9E480E", ls="-",        lw=1.8, marker=None, z=4),
    "left bank level":    dict(color="#548235", ls="-",        lw=1.8, marker=None, z=4),
    "river bed level":    dict(color="#404040", ls="-",        lw=3.0, marker=None, z=4),
}
ALIASES = {
    "normal": "normal water level", "nwl": "normal water level", "normal flow": "normal water level",
    "dwf": "dry weather flow",
    "river bed": "river bed level", "bed": "river bed level", "bed level": "river bed level",
    "left bank": "left bank level", "right bank": "right bank level",
}
PLOT_ORDER = list(STANDARD)


def canon(name: str):
    k = " ".join(str(name).strip().lower().replace("_", " ").split())
    if k in STANDARD:
        return k
    if k in ALIASES:
        return ALIASES[k]
    for n in (2, 5, 10, 20, 50, 100, 200):
        if k in (f"ari {n}", f"ari{n}", f"q{n}", f"{n}ari", f"{n} ari"):
            key = f"{n} ari"
            return key if key in STANDARD else "5 ari"
        if "ccf" in k and k.replace("ccf", "").strip() in (f"ari {n}", f"{n} ari", f"q{n}"):
            key = f"{n} ari + ccf"
            return key if key in STANDARD else "100 ari + ccf"
    return None


def style_for(label: str):
    key = canon(label)
    return STANDARD.get(key, dict(color="#999999", ls="-", lw=1.3, marker=None, z=3)), key


_EXCEL_DASH = {"-": None, "--": "dash", ":": "round_dot", "-.": "dash_dot"}


def excel_style_for(col_name: str, spec=None, computed_defaults=None) -> dict:
    """Map a series name to {'color','dash','width'} for a native Excel chart line.
    Without a spec: the design-standard colors, as before. With an LPSpec: the
    user's own style for that series (computed_defaults: the second value returned
    by lp_render.with_computed_series, for envelope/freeboard columns)."""
    if spec is not None:
        from lp_render import resolved_series_style   # local import: lp_render imports this module
        s = resolved_series_style(col_name, spec, computed_defaults)
        ls = s["ls"]
        if ls == DASHDOTDOT:
            dash = "long_dash_dot_dot"
        else:
            dash = _EXCEL_DASH.get(ls) if isinstance(ls, str) else None
        return {"color": s["color"], "dash": dash, "width": s["lw"]}
    st, key = style_for(col_name)
    dash = None
    if key in ("normal water level", "dry weather flow"):
        dash = "dash"
    elif key == "2 ari":
        dash = "round_dot"
    elif key in ("100 ari + ccf", "200 ari + ccf"):
        dash = "long_dash_dot_dot"
    return {"color": st["color"], "dash": dash, "width": st["lw"]}


def find_reach_connections(geometry: dict, tol: "float | None" = None) -> dict:
    """
    {reach_name: set(other_reach_names)} - two reaches are "connected" if an
    endpoint of one sits within `tol` of an endpoint of the other (i.e. they
    share a junction node, the normal MIKE 11 network topology).

    tol defaults to 1% of the whole network's bounding-box diagonal, which
    is forgiving enough for slightly-mismatched digitised endpoints without
    falsely connecting unrelated nearby reaches.
    """
    if not geometry:
        return {}
    all_x = np.concatenate([xy[0] for xy in geometry.values()])
    all_y = np.concatenate([xy[1] for xy in geometry.values()])
    if tol is None:
        diag = float(np.hypot(all_x.max() - all_x.min(), all_y.max() - all_y.min()))
        tol = max(diag * 0.01, 1e-6)

    endpoints = {}
    for reach, (x, y) in geometry.items():
        if len(x) == 0:
            continue
        endpoints[reach] = [(x[0], y[0]), (x[-1], y[-1])]

    conns = {r: set() for r in endpoints}
    names = list(endpoints)
    for i, r1 in enumerate(names):
        for r2 in names[i + 1:]:
            close = any(
                np.hypot(p1[0] - p2[0], p1[1] - p2[1]) <= tol
                for p1 in endpoints[r1] for p2 in endpoints[r2]
            )
            if close:
                conns[r1].add(r2)
                conns[r2].add(r1)
    return conns


def nearest_reach_to_point(geometry: dict, px: float, py: float) -> "tuple[str, float] | tuple[None, None]":
    """Returns (reach_name, distance) for whichever reach's polyline is
    closest to (px, py) - a forgiving "click near a line" test, not an
    exact-hit test."""
    best_reach, best_dist = None, float("inf")
    for reach, (x, y) in geometry.items():
        if len(x) < 2:
            continue
        x1, y1, x2, y2 = x[:-1], y[:-1], x[1:], y[1:]
        dx, dy = x2 - x1, y2 - y1
        seg_len2 = dx * dx + dy * dy
        seg_len2 = np.where(seg_len2 == 0, 1e-12, seg_len2)
        t = np.clip(((px - x1) * dx + (py - y1) * dy) / seg_len2, 0, 1)
        projx, projy = x1 + t * dx, y1 + t * dy
        d = np.hypot(px - projx, py - projy)
        if len(d):
            m = float(d.min())
            if m < best_dist:
                best_dist, best_reach = m, reach
    return best_reach, best_dist


def pick_reach_for_click(geometry: dict, connections: dict, px: float, py: float,
                         current_path: list, search_radius: float) -> "str | None":
    """
    Click-to-select logic used by the Network Map tab:
    - find every reach within `search_radius` of the click
    - if the current path is non-empty and one of those candidates connects
      to the last-picked reach, prefer that one (so a loose click near a
      connected branch snaps to it)
    - otherwise fall back to the single nearest reach
    - never returns a reach that's already in current_path (no duplicates)
    """
    candidates = []
    for reach, (x, y) in geometry.items():
        _r, d = nearest_reach_to_point({reach: (x, y)}, px, py)
        if d <= search_radius:
            candidates.append((reach, d))
    if not candidates:
        nearest, _d = nearest_reach_to_point(geometry, px, py)
        candidates = [(nearest, _d)] if nearest else []
    candidates.sort(key=lambda t: t[1])

    last = current_path[-1] if current_path else None
    if last is not None:
        connected_here = [r for r, _d in candidates if r in connections.get(last, set()) and r not in current_path]
        if connected_here:
            return connected_here[0]

    for reach, _d in candidates:
        if reach not in current_path:
            return reach
    return None


def get_network_geometry(res_fd: dict, reach_names: list) -> dict:
    """{reach_name: (x_array, y_array)} for every reach that has extractable
    planar geometry - used to draw the clickable network map."""
    out = {}
    for reach in reach_names:
        df = get_reach_coordinates(res_fd, reach)
        if df is not None and not df.empty:
            out[reach] = (df["x"].to_numpy(), df["y"].to_numpy())
    return out


def extract_max_wl_profile(res_fd: dict, reach_name: str) -> pd.Series:
    """Max Water Level over the whole simulation, indexed by chainage (m)."""
    mat = read_all_reach_profiles(res_fd, reach_name, "Water Level")
    if mat is None or mat.empty:
        return pd.Series(dtype=float)
    chainages = get_reach_chainages(res_fd, reach_name, "Water Level")
    s = pd.Series(mat.max(axis=0).to_numpy(), index=chainages)
    s = s[~s.index.duplicated(keep="first")].sort_index()
    return s


def _extract_reach_table(scenario_fds: dict, reach_name: str, xns_fd: "dict | None" = None) -> pd.DataFrame:
    """DataFrame indexed by RAW chainage in metres (ascending, not normalised),
    one column per scenario label, plus bed/bank columns if xns_fd given."""
    series = {}
    for label, fd in scenario_fds.items():
        s = extract_max_wl_profile(fd, reach_name)
        if not s.empty:
            series[label] = s
    if not series:
        return pd.DataFrame()

    df = pd.DataFrame(series).sort_index()
    if xns_fd is not None:
        ch = df.index.to_numpy(dtype=float)
        levels = get_marker_levels_for_reach(xns_fd, reach_name, target_chainages=ch.tolist())
        if levels.get("bed"):
            df["River Bed Level"] = levels["bed"]
        if levels.get("left_bank"):
            df["Left Bank Level"] = levels["left_bank"]
        if levels.get("right_bank"):
            df["Right Bank Level"] = levels["right_bank"]
    return df


def build_profile_table(scenario_fds: dict, reach_name: str, xns_fd: "dict | None" = None) -> pd.DataFrame:
    """
    scenario_fds: {label: res_file_dict}
    Returns a DataFrame indexed by Chainage_m (0 at the upstream end, in
    metres), one column per scenario label, plus bed/bank columns if xns_fd
    given.
    """
    df = _extract_reach_table(scenario_fds, reach_name, xns_fd)
    if df.empty:
        return df
    ch = df.index.to_numpy(dtype=float)
    df.insert(0, "Chainage_m", ch - ch.min())
    return df.set_index("Chainage_m")


def build_multi_reach_profile_table(scenario_fds: dict, reach_path: list, xns_fd: "dict | None" = None):
    """
    Stitches several short reaches end-to-end into ONE continuous long
    profile - the same thing MIKE View does automatically when you plot a
    connected path through the network (e.g. DB30 -> DB31 -> DB33 -> ...).

    reach_path: ordered list of reach names, upstream-most first. Each
    reach's own chainage is laid end-to-end after the previous one - so this
    assumes the reaches genuinely connect head-to-tail in that order (which
    is on you to get right; there's no network topology check here).

    Returns (df, boundaries):
      df          - DataFrame indexed by continuous Chainage_m (metres)
                    across the whole path, columns as in build_profile_table.
      boundaries  - list of {"reach", "start_m", "end_m"} for drawing
                    divider lines + reach-name labels on the plot.
    """
    boundaries = []
    frames = []
    cum_offset_m = 0.0

    for reach in reach_path:
        df = _extract_reach_table(scenario_fds, reach, xns_fd)
        if df.empty:
            continue
        ch = df.index.to_numpy(dtype=float)
        ch_local = ch - ch.min()
        length_m = float(ch_local.max()) if len(ch_local) else 0.0

        frame = df.copy()
        frame.index = ch_local + cum_offset_m
        frame.index.name = "Chainage_m"
        frames.append(frame)

        boundaries.append({
            "reach": reach,
            "start_m": cum_offset_m,
            "end_m": cum_offset_m + length_m,
        })
        cum_offset_m += length_m

    if not frames:
        return pd.DataFrame(), []

    combined = pd.concat(frames).sort_index()
    combined = combined[~combined.index.duplicated(keep="first")]
    return combined, boundaries


LEGEND_POSITIONS = ["bottom", "right", "top", "inside", "hidden"]


def plot_profile(ax, df: pd.DataFrame, title: str, bridges: list, settlements: list, ylim=None,
                 reach_boundaries: "list | None" = None, template: bool = False,
                 show_chainage_labels: bool = False, ref_lines: "list | None" = None,
                 legend_pos: str = "bottom"):
    """Old entry point, kept for scripts and tests that pass plain lists:
    bridges [{"name", "m"}], settlements [{"name", "m", "type", "note"}],
    ref_lines [{"kind": "h"|"v", "value", "label"}], legend_pos one of
    LEGEND_POSITIONS, ylim = exact y-axis limits. Builds an LPSpec from them and
    draws it with lp_render.render_profile() (the LP page calls that directly).
    Returns the lp_render Registry."""
    from lp_render import render_profile          # local import: lp_render imports this module
    from lp_spec import spec_from_legacy
    spec = spec_from_legacy(title, bridges, settlements, template, show_chainage_labels, ref_lines,
                            legend_pos, ylim)
    return render_profile(ax, df, spec, reach_boundaries)
