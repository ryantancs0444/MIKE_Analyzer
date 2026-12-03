"""
Drainage Cross Section Generator -- All Common Shapes
========================================================
Generates model-ready geometry for the drainage/sewer shapes most commonly
used in practice. Two families, because hydraulic models represent them
differently:

1. OPEN CHANNELS -- represented as a station-elevation point list (the
   same format used by HEC-RAS cross section (GR) editors, SWMM
   transects, MIKE11, InfoWorks ICM, etc.):
     - rectangular
     - trapezoidal
     - triangular (V-shape)
     - u_drain (rounded invert, optional center low-flow notch)
     - semi_circular
     - parabolic
     - egg_invert (open-topped ovoid channel / sewer bench profile)

2. CLOSED CONDUITS (pipes/culverts) -- these are NOT defined by
   station-elevation in real models. SWMM, HEC-RAS etc. define them by a
   shape keyword plus one or two dimensions. get_conduit_definition()
   returns exactly that, using SWMM's shape vocabulary (the de facto
   standard most other tools mirror):
     - circular
     - box (rectangular closed)
     - egg (SWMM's built-in standard EGG shape, Metcalf & Eddy proportions)
     - horseshoe
     - arch

Usage:
    from drainage_cross_sections import get_open_channel_points, get_conduit_definition

    pts = get_open_channel_points("trapezoidal", bottom_width=0.6, depth=0.8,
                                   side_slope=1.5, invert_level=10.0, ground_level=10.9)
    export_points_csv(pts, "trapezoidal_points.csv")

    conduit = get_conduit_definition("circular", diameter=0.6)
    # -> {"model_shape": "CIRCULAR", "geom1": 0.6, "geom2": 0, ...}
"""

import csv
import math
import numpy as np


# ============================================================================
# Low-level profile builders (return centerline-relative (x, y) points,
# left top -> invert -> right top). These are the shapes themselves;
# get_open_channel_points() wraps them with ground/bank extensions.
# ============================================================================

def _fillet_corner(P, d1, d2, R, n_arc=10):
    """
    Round a corner at point P where two edges meet, given direction
    vectors d1, d2 pointing AWAY from P along each edge, and fillet
    radius R. Returns [tangent_point_on_edge1, ...arc..., tangent_point_on_edge2].
    Used to round the bottom corners of trapezoidal/triangular channels
    (e.g. where a sloped side meets the flat invert), the same "with vs
    without dry weather flow" rounding used on rectangular/u_drain shapes.
    """
    P = np.array(P, dtype=float)
    d1n = np.array(d1, dtype=float)
    d2n = np.array(d2, dtype=float)
    if R <= 1e-9:
        return [tuple(P)]
    d1n = d1n / np.linalg.norm(d1n)
    d2n = d2n / np.linalg.norm(d2n)
    dot = max(-1.0, min(1.0, float(np.dot(d1n, d2n))))
    theta = math.acos(dot)
    if theta < 1e-6 or theta > math.pi - 1e-6:
        return [tuple(P)]  # degenerate (straight or reversed) -- no meaningful fillet
    half = theta / 2.0
    tangent_len = R / math.tan(half)
    bis = d1n + d2n
    bis = bis / np.linalg.norm(bis)
    center_dist = R / math.sin(half)
    C = P + center_dist * bis

    T1 = P + tangent_len * d1n
    T2 = P + tangent_len * d2n

    a1 = math.atan2(T1[1] - C[1], T1[0] - C[0])
    a2 = math.atan2(T2[1] - C[1], T2[0] - C[0])
    diff = (a2 - a1 + math.pi) % (2 * math.pi) - math.pi
    pts = []
    for i in range(n_arc + 1):
        a = a1 + diff * (i / n_arc)
        pts.append((C[0] + R * math.cos(a), C[1] + R * math.sin(a)))
    return [tuple(T1)] + pts + [tuple(T2)]


def _rounded_bowl(width, invert_level, wall_top, fillet_radius, n_arc=12):
    """Flat-bottomed-to-fully-round U profile. fillet_radius=0 -> sharp
    rectangular corners. fillet_radius>=width/2 -> smooth semicircular bowl."""
    inner_left, inner_right = -width / 2.0, width / 2.0
    R = max(0.0, min(fillet_radius, width / 2.0))
    pts = [(inner_left, wall_top)]
    if R <= 1e-9:
        pts.append((inner_left, invert_level))
        pts.append((inner_right, invert_level))
    else:
        top_of_fillet = invert_level + R
        pts.append((inner_left, top_of_fillet))
        cx, cy = inner_left + R, invert_level + R
        for i in range(n_arc + 1):
            t = math.pi + (math.pi / 2) * (i / n_arc)
            pts.append((cx + R * math.cos(t), cy + R * math.sin(t)))
        if inner_right - R - (inner_left + R) > 1e-6:
            pts.append((inner_right - R, invert_level))
        cx, cy = inner_right - R, invert_level + R
        for i in range(n_arc + 1):
            t = (3 * math.pi / 2) + (math.pi / 2) * (i / n_arc)
            pts.append((cx + R * math.cos(t), cy + R * math.sin(t)))
        pts.append((inner_right, top_of_fillet))
    pts.append((inner_right, wall_top))
    return pts


def _u_drain_profile(width, invert_level, wall_top, fillet_radius=None, n_arc=12,
                      notch_width=0.0, notch_depth=0.0, notch_radius=None):
    """Rounded-invert channel with an optional center low-flow notch."""
    if fillet_radius is None:
        fillet_radius = width / 2.0
    inner_left, inner_right = -width / 2.0, width / 2.0
    R1 = max(0.0, min(fillet_radius, width / 2.0))

    if notch_width <= 1e-9 or notch_depth <= 1e-9:
        return _rounded_bowl(width, invert_level, wall_top, fillet_radius, n_arc=n_arc)

    notch_width = min(notch_width, width - 2 * R1 - 1e-6) if (width - 2 * R1) > 0 else notch_width
    if notch_radius is None:
        notch_radius = notch_width / 2.0
    shelf_y = invert_level + notch_depth

    pts = [(inner_left, wall_top)]
    if R1 <= 1e-9:
        pts.append((inner_left, shelf_y))
    else:
        top_of_fillet = shelf_y + R1
        pts.append((inner_left, top_of_fillet))
        cx, cy = inner_left + R1, shelf_y + R1
        for i in range(n_arc + 1):
            t = math.pi + (math.pi / 2) * (i / n_arc)
            pts.append((cx + R1 * math.cos(t), cy + R1 * math.sin(t)))
    left_shelf_end = -notch_width / 2.0
    if left_shelf_end - (inner_left + R1) > 1e-6:
        pts.append((left_shelf_end, shelf_y))
    pts.extend(_rounded_bowl(notch_width, invert_level, shelf_y, notch_radius, n_arc=n_arc))
    right_shelf_start = notch_width / 2.0
    right_main_start = inner_right - R1
    if right_main_start - right_shelf_start > 1e-6:
        pts.append((right_main_start, shelf_y))
    if R1 <= 1e-9:
        pts.append((inner_right, shelf_y))
    else:
        cx, cy = inner_right - R1, shelf_y + R1
        for i in range(n_arc + 1):
            t = (3 * math.pi / 2) + (math.pi / 2) * (i / n_arc)
            pts.append((cx + R1 * math.cos(t), cy + R1 * math.sin(t)))
        pts.append((inner_right, shelf_y + R1))
    pts.append((inner_right, wall_top))
    return pts


def _rectangular_profile(width, depth, invert_level, fillet_radius=0.0):
    """fillet_radius=0 -> sharp corners ('without dry weather flow' style).
    fillet_radius>0 -> rounded bottom corners; >=width/2 gives a full bowl
    ('with dry weather flow' style)."""
    return _rounded_bowl(width, invert_level, invert_level + depth, fillet_radius=fillet_radius)


def _trapezoidal_profile(bottom_width, depth, side_slope, invert_level, fillet_radius=0.0):
    """side_slope = horizontal run per unit vertical rise (H:V), e.g. 1.5
    means 1.5 m horizontal for every 1 m vertical.
    fillet_radius rounds the two bottom corners where the sloped sides
    meet the flat invert (0 = sharp corners, i.e. 'without dry weather
    flow'; >0 rounds them, i.e. 'with dry weather flow')."""
    top_half = bottom_width / 2.0 + side_slope * depth
    bot_half = bottom_width / 2.0
    top = invert_level + depth

    top_left = (-top_half, top)
    bot_left = (-bot_half, invert_level)
    bot_right = (bot_half, invert_level)
    top_right = (top_half, top)

    R = max(0.0, fillet_radius)
    if R <= 1e-9 or bot_half <= 1e-9:
        return [top_left, bot_left, bot_right, top_right]

    # left bottom corner: edge up the slope, edge right along the bottom
    d_up_left = (top_left[0] - bot_left[0], top_left[1] - bot_left[1])
    d_right = (1.0, 0.0)
    left_fillet = _fillet_corner(bot_left, d_up_left, d_right, R)

    # right bottom corner: edge left along the bottom, edge up the slope
    d_left = (-1.0, 0.0)
    d_up_right = (top_right[0] - bot_right[0], top_right[1] - bot_right[1])
    right_fillet = _fillet_corner(bot_right, d_left, d_up_right, R)

    return [top_left] + left_fillet + right_fillet + [top_right]


def _triangular_profile(depth, side_slope_left, side_slope_right, invert_level, fillet_radius=0.0):
    """fillet_radius rounds the bottom vertex (0 = sharp V, i.e. 'without
    dry weather flow'; >0 rounds the point into a small curve, i.e. 'with
    dry weather flow')."""
    top = invert_level + depth
    top_left = (-side_slope_left * depth, top)
    bottom = (0.0, invert_level)
    top_right = (side_slope_right * depth, top)

    R = max(0.0, fillet_radius)
    if R <= 1e-9:
        return [top_left, bottom, top_right]

    d_up_left = (top_left[0] - bottom[0], top_left[1] - bottom[1])
    d_up_right = (top_right[0] - bottom[0], top_right[1] - bottom[1])
    fillet = _fillet_corner(bottom, d_up_left, d_up_right, R)
    return [top_left] + fillet + [top_right]


def _semi_circular_profile(diameter, invert_level, n_arc=24):
    R = diameter / 2.0
    return _rounded_bowl(diameter, invert_level, invert_level + R, fillet_radius=R, n_arc=n_arc)


def _parabolic_profile(top_width, depth, invert_level, n_pts=24):
    half = top_width / 2.0
    pts = []
    for i in range(n_pts + 1):
        x = -half + (top_width) * (i / n_pts)
        y = invert_level + depth * (2 * x / top_width) ** 2 if top_width > 0 else invert_level
        pts.append((x, y))
    return pts


def _egg_invert_profile(height, width=None, invert_level=0.0, widest_frac=0.35, n_pts=24):
    """
    Approximate open-topped egg/ovoid channel profile, bounded to the
    physically sensible open-channel portion: from the widest point on
    one side, down through the rounded invert, back up to the widest
    point on the other side. (Above the widest point a true egg shape
    curves back inward/overhangs, which isn't a valid unsupported open
    channel wall -- that closed-crown portion belongs to the pipe case,
    see get_conduit_definition("egg", ...).)

    This is a smooth parametric APPROXIMATION (quarter-ellipse bowl) for
    general modeling and visualization, not a certified standard
    "Form 1/Form 2" egg-sewer profile.

    width defaults to (2/3)*height, the traditional egg-sewer proportion.
    widest_frac sets where (as a fraction of full pipe height, from the
    invert) the maximum width occurs -- typically 0.3-0.4 for an egg shape.
    """
    if width is None:
        width = (2.0 / 3.0) * height
    half_w = width / 2.0
    y_widest = widest_frac * height

    # trace invert (0,0) up to left-widest-point (-half_w, y_widest)
    rising = []
    for i in range(n_pts + 1):
        y = y_widest * (i / n_pts)
        frac = (y_widest - y) / y_widest if y_widest > 0 else 0
        x = -half_w * math.sqrt(max(0.0, 1 - frac ** 2))
        rising.append((x, invert_level + y))

    left_side = list(reversed(rising))                      # left-top -> invert
    right_side = [(-x, y) for x, y in rising[1:]]            # invert -> right-top
    return left_side + right_side


_OPEN_CHANNEL_BUILDERS = {
    "rectangular": lambda p: _rectangular_profile(p["width"], p["depth"], p["invert_level"],
                                                    fillet_radius=p.get("fillet_radius", 0.0)),
    "trapezoidal": lambda p: _trapezoidal_profile(p["bottom_width"], p["depth"], p["side_slope"], p["invert_level"],
                                                    fillet_radius=p.get("fillet_radius", 0.0)),
    "triangular": lambda p: _triangular_profile(
        p["depth"], p.get("side_slope_left", p.get("side_slope", 1.0)),
        p.get("side_slope_right", p.get("side_slope", 1.0)), p["invert_level"],
        fillet_radius=p.get("fillet_radius", 0.0)),
    "u_drain": lambda p: _u_drain_profile(
        p["width"], p["invert_level"], p["invert_level"] + p["depth"],
        fillet_radius=p.get("fillet_radius"), notch_width=p.get("notch_width", 0.0),
        notch_depth=p.get("notch_depth", 0.0), notch_radius=p.get("notch_radius")),
    "semi_circular": lambda p: _semi_circular_profile(p["diameter"], p["invert_level"]),
    "parabolic": lambda p: _parabolic_profile(p["top_width"], p["depth"], p["invert_level"]),
    "egg_invert": lambda p: _egg_invert_profile(
        p["height"], width=p.get("width"), invert_level=p["invert_level"],
        widest_frac=p.get("widest_frac", 0.35)),
}


# ============================================================================
# Open-channel station-elevation export (wraps the profile with ground/wall
# extensions, same convention used for the U-drain tool earlier)
# ============================================================================
def ensure_center_point(profile, center_x=0.0, tol=1e-6):
    """
    Guarantee an explicit point at x=center_x (the channel centerline).
    Flat-bottomed shapes (rectangular, trapezoidal, or a U-drain with
    partial rounding) otherwise only have the two corner/tangent points
    with nothing in between -- this inserts an interpolated point on
    whichever segment spans the centerline, so every shape has an
    explicit middle/invert point rather than just two side points.
    If a point already sits at (or within `tol` of) the centerline
    (true for fully-rounded bowls, symmetric V-points, etc.), the
    profile is returned unchanged.
    """
    for x, _ in profile:
        if abs(x - center_x) <= tol:
            return list(profile)
    for i in range(len(profile) - 1):
        x0, y0 = profile[i]
        x1, y1 = profile[i + 1]
        if (x0 - center_x) * (x1 - center_x) < 0:
            t = (center_x - x0) / (x1 - x0)
            y_c = y0 + t * (y1 - y0)
            new_profile = list(profile)
            new_profile.insert(i + 1, (center_x, y_c))
            return new_profile
    return list(profile)


def get_open_channel_points(shape, ground_level, wall_thickness=0.0, bank_width=1.0,
                             start_station=0.0, **params):
    """
    Build station-elevation points for an open-channel shape.

    shape: one of "rectangular", "trapezoidal", "triangular", "u_drain",
           "semi_circular", "parabolic", "egg_invert"
    ground_level: surrounding ground elevation
    wall_thickness: if > 0, adds a constant-thickness lined wall face
                    (rectangular/trapezoidal/u_drain only make sense with
                    this; leave at 0 for an unlined earth/formed channel)
    bank_width: how far the ground extends past the channel edge, for the
                model's overbank stations
    params: shape-specific parameters, e.g.:
        rectangular:   width, depth, invert_level
        trapezoidal:   bottom_width, depth, side_slope, invert_level
        triangular:    depth, side_slope (or side_slope_left/right), invert_level
        u_drain:       width, depth, invert_level, fillet_radius (opt),
                       notch_width (opt), notch_depth (opt)
        semi_circular: diameter, invert_level
        parabolic:     top_width, depth, invert_level
        egg_invert:    height, invert_level, width (opt, default 2/3*height)

    Returns a list of dicts: [{"station":.., "elevation":.., "label":..}, ...]
    """
    if shape not in _OPEN_CHANNEL_BUILDERS:
        raise ValueError(f"Unknown open-channel shape '{shape}'. Options: {list(_OPEN_CHANNEL_BUILDERS)}")

    profile = _OPEN_CHANNEL_BUILDERS[shape](params)
    profile = ensure_center_point(profile)
    xs = [p[0] for p in profile]
    inner_left, inner_right = min(xs), max(xs)
    outer_left, outer_right = inner_left - wall_thickness, inner_right + wall_thickness
    top_elev = max(p[1] for p in profile)

    x0 = outer_left - bank_width

    def sta(x):
        return round(start_station + (x - x0), 4)

    pts = [(sta(x0), ground_level, "Left ground (bank)")]
    if wall_thickness > 1e-9:
        pts.append((sta(outer_left), ground_level, "Ground at left wall (outer face)"))
        pts.append((sta(outer_left), top_elev, "Top of left wall (outer face)"))

    for i, (x, y) in enumerate(profile):
        if i == 0:
            label = "Left top of channel"
        elif i == len(profile) - 1:
            label = "Right top of channel"
        else:
            label = "Invert / side"
        pts.append((sta(x), y, label))

    if wall_thickness > 1e-9:
        pts.append((sta(outer_right), top_elev, "Top of right wall (outer face)"))
        pts.append((sta(outer_right), ground_level, "Ground at right wall (outer face)"))
    pts.append((sta(outer_right + bank_width) if wall_thickness > 1e-9 else sta(inner_right + bank_width),
                ground_level, "Right ground (bank)"))

    cleaned = []
    for s, e, label in pts:
        if cleaned and cleaned[-1][0] == s and cleaned[-1][1] == e:
            continue
        cleaned.append((s, e, label))
    return [{"station": s, "elevation": e, "label": label} for s, e, label in cleaned]


def export_points_csv(points, output_path):
    with open(output_path, "w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["station_m", "elevation_m", "description"])
        for p in points:
            writer.writerow([p["station"], p["elevation"], p["label"]])
    return output_path


# ============================================================================
# Closed conduits (pipes / culverts) -- shape + dimension definitions
# These follow SWMM's shape vocabulary, which most other packages
# (HEC-RAS culvert editor, InfoWorks, MIKE URBAN) mirror closely.
# geom1 = the primary "height" dimension, geom2 = width (0 if not needed).
# ============================================================================
_CLOSED_CONDUITS = {
    "circular": {
        "model_shape": "CIRCULAR",
        "required": ["diameter"],
        "geom": lambda p: (p["diameter"], 0, 0, 0),
        "note": "geom1 = diameter. Full circular pipe.",
    },
    "box": {
        "model_shape": "RECT_CLOSED",
        "required": ["height", "width"],
        "geom": lambda p: (p["height"], p["width"], 0, 0),
        "note": "geom1 = height, geom2 = width. Closed rectangular box culvert.",
    },
    "egg": {
        "model_shape": "EGG",
        "required": ["height"],
        "geom": lambda p: (p["height"], 0, 0, 0),
        "note": ("geom1 = full height only -- SWMM's built-in EGG shape uses "
                 "the standard Metcalf & Eddy proportions (width = 2/3 height) "
                 "automatically. Don't pass a separate width."),
    },
    "horseshoe": {
        "model_shape": "HORSESHOE",
        "required": ["height"],
        "geom": lambda p: (p["height"], 0, 0, 0),
        "note": "geom1 = height. Standard horseshoe proportions applied automatically.",
    },
    "arch": {
        "model_shape": "ARCH",
        "required": ["height", "width"],
        "geom": lambda p: (p["height"], p["width"], 0, 0),
        "note": "geom1 = height, geom2 = width. Pick the nearest catalog size for the arch shape you're using.",
    },
    "horiz_ellipse": {
        "model_shape": "HORIZ_ELLIPSE",
        "required": ["height", "width"],
        "geom": lambda p: (p["height"], p["width"], 0, 0),
        "note": "geom1 = height (minor axis), geom2 = width (major axis).",
    },
    "vert_ellipse": {
        "model_shape": "VERT_ELLIPSE",
        "required": ["height", "width"],
        "geom": lambda p: (p["height"], p["width"], 0, 0),
        "note": "geom1 = height (major axis), geom2 = width (minor axis).",
    },
}


def get_conduit_definition(shape, **params):
    """
    Return the shape keyword + dimensions to enter directly into a
    hydraulic model's conduit/culvert editor (SWMM shape vocabulary,
    which HEC-RAS/InfoWorks/MIKE URBAN closely mirror).

    Closed conduits are NOT defined by station-elevation in these models
    -- they're defined by a shape name plus 1-2 dimensions, which is what
    this returns.

    Example:
        get_conduit_definition("circular", diameter=0.6)
        -> {"model_shape": "CIRCULAR", "geom1": 0.6, "geom2": 0, "geom3": 0,
            "geom4": 0, "note": "..."}
    """
    if shape not in _CLOSED_CONDUITS:
        raise ValueError(f"Unknown closed-conduit shape '{shape}'. Options: {list(_CLOSED_CONDUITS)}")
    spec = _CLOSED_CONDUITS[shape]
    missing = [k for k in spec["required"] if k not in params]
    if missing:
        raise ValueError(f"Missing required parameter(s) for '{shape}': {missing}")
    g1, g2, g3, g4 = spec["geom"](params)
    return {"model_shape": spec["model_shape"], "geom1": g1, "geom2": g2,
            "geom3": g3, "geom4": g4, "note": spec["note"]}


# ============================================================================
# Quick visual sanity check (optional -- requires matplotlib)
# ============================================================================
def plot_shape(shape, ground_level=None, wall_thickness=0.0, bank_width=1.0,
               output_path=None, **params):
    """Plot any open-channel shape for a quick visual check."""
    import matplotlib.pyplot as plt

    profile = _OPEN_CHANNEL_BUILDERS[shape](params)
    profile = ensure_center_point(profile)
    xs = [p[0] for p in profile]
    ys = [p[1] for p in profile]

    fig, ax = plt.subplots(figsize=(6, 5))
    ax.plot(xs, ys, color="#0b5394", lw=2, marker="o", markersize=3)
    ax.fill(xs, ys, color="#dff0fa", alpha=0.6)
    if ground_level is not None:
        span = max(xs) - min(xs)
        ax.axhline(ground_level, color="#6b4f2a", lw=1, linestyle="--")
        ax.text(min(xs) - 0.1 * span, ground_level, "GL", color="#6b4f2a", va="bottom")
    ax.set_aspect("equal")
    ax.set_title(shape.replace("_", " ").title())
    ax.set_xlabel("x (m, centerline-relative)")
    ax.set_ylabel("elevation (m)")
    ax.grid(alpha=0.3)
    if output_path:
        fig.savefig(output_path, dpi=150, bbox_inches="tight")
    return fig
