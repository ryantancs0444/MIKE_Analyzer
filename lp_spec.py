"""
lp_spec.py
The Longitudinal Profile "spec": everything the LP figure needs apart from the profile table
itself - the user's style overrides, bridges and POIs with their on-plot offsets, and the
legend, axes, page and export settings.

Rules
- None means "use the built-in default" (the reporting-template look the app had before the
  LP upgrade), so a fresh LPSpec() draws the old default figure.
- On-plot positions are offsets in points (1/72 inch) from the automatic position, so they
  stay right at any zoom, window size or export DPI.
- spec_to_dict()/spec_from_dict() round-trip through JSON. Unknown keys are ignored and
  missing keys take their defaults, so files from older or newer versions still load.
"""
from __future__ import annotations

import copy
import dataclasses
import types
import typing
import uuid
from dataclasses import dataclass, field

SPEC_VERSION = 1

# Line types offered in the Format panel -> matplotlib linestyle.
LINESTYLES = {
    "solid": "-",
    "dashed": "--",
    "dotted": ":",
    "dash-dot": "-.",
    "dash-dot-dot": (0, (5, 1.5, 1, 1.5, 1, 1.5)),
}
# Markers offered in the Format panel -> matplotlib marker.
MARKERS = {"none": None, "circle": "o", "square": "s", "triangle": "^", "diamond": "D", "cross": "x"}
POI_KINDS = ("town", "kampung", "road", "poi")
LEGEND_PRESETS = ("bottom", "right", "top", "inside", "hidden")   # "custom" is set by dragging
# Page presets: key -> (menu label, width_cm, height_cm). The report preset is A4 landscape
# inside Word's "Normal" margins (2.54 cm) with room left for a 3-line caption at 1.5 spacing.
PAGE_PRESETS = {
    "report_a4_landscape": ("Report: A4 landscape, 3-line caption (24.5 x 13.0 cm)", 24.5, 13.0),
    "a4_landscape_full": ("A4 landscape, full text area (24.6 x 15.9 cm)", 24.6, 15.9),
    "a4_portrait_width": ("A4 portrait, text width (15.9 x 10.0 cm)", 15.9, 10.0),
    "a3_landscape_full": ("A3 landscape, full text area (36.9 x 24.6 cm)", 36.9, 24.6),
    "custom": ("Custom size", None, None),
}


def new_id() -> str:
    """Short random id for a bridge, POI, freeboard line or envelope."""
    return uuid.uuid4().hex[:8]


@dataclass
class TextStyle:
    text: str | None = None
    size: float | None = None
    bold: bool | None = None
    color: str | None = None


@dataclass
class SeriesStyle:
    label: str | None = None          # legend text (None = the column name)
    color: str | None = None
    linestyle: str | None = None      # a LINESTYLES key
    linewidth: float | None = None
    marker: str | None = None         # a MARKERS key
    markersize: float | None = None
    visible: bool = True
    in_legend: bool = True


@dataclass
class AxisSpec:
    title: TextStyle = field(default_factory=TextStyle)
    vmin: float | None = None         # None = automatic
    vmax: float | None = None
    tick_step: float | None = None    # None = automatic
    decimals: int | None = None       # None = automatic number format
    thousands: bool = False           # 1,000 separators
    tick_size: float | None = None
    grid_major: bool | None = None    # None = the plot mode's default
    grid_minor: bool | None = None


@dataclass
class LegendSpec:
    position: str = "bottom"          # a LEGEND_PRESETS value, or "custom" after a drag
    loc_axes: tuple | None = None     # custom: lower-left corner in axes fraction
    ncol: int | None = None
    fontsize: float | None = None
    frame: bool = True
    title: str = ""
    order: list[str] = field(default_factory=list)   # series keys, first = top-left entry
    show_symbol_key: bool = False     # separate box explaining the icons
    key_off: tuple = (0.0, 0.0)       # symbol-key box offset (pt)


@dataclass
class DisplaySpec:
    mode: str = "template"            # "template" (icons) | "plain" (text annotations)
    show_chainage_labels: bool = False
    lines_top: float = 0.40           # template mode: top of the line area, fraction of axes height
    icon_scale: float = 1.0
    label_size: float | None = None   # bridge/POI name labels
    note_size: float | None = None
    font_family: str | None = None    # None = matplotlib default (DejaVu Sans)


@dataclass
class PageSpec:
    preset: str = "report_a4_landscape"
    width_cm: float = 24.5
    height_cm: float = 13.0
    margins_mode: str = "auto"        # "auto" = refit on Plot / size change, "fixed" = keep
    margins_cm: tuple | None = None   # (left, right, top, bottom); None = fit on next render
    transparent: bool = False


@dataclass
class ExportSpec:
    dpi: int = 300
    fmt: str = "png"                  # "png" | "pdf" | "svg"


@dataclass
class Poi:
    id: str = field(default_factory=new_id)
    name: str = "POI"
    m: float = 0.0                    # chainage (m)
    kind: str = "town"                # a POI_KINDS value
    note: str = ""
    icon_off: tuple = (0.0, 0.0)      # user offsets (pt)
    name_off: tuple = (0.0, 0.0)
    note_off: tuple = (0.0, 0.0)
    leader: bool = True               # leader line when the icon is moved away
    locked: bool = False
    hidden: bool = False


@dataclass
class Bridge:
    id: str = field(default_factory=new_id)
    name: str = "Bridge"
    m: float = 0.0
    soffit: float | None = None       # optional levels (F11)
    deck: float | None = None
    icon_off: tuple = (0.0, 0.0)
    name_off: tuple = (0.0, 0.0)
    leader: bool = True
    locked: bool = False
    hidden: bool = False


@dataclass
class RefLine:
    id: str = ""                      # ref_line_id(kind, value, label)
    kind: str = "h"                   # "h" level line | "v" chainage line
    value: float = 0.0
    label: str = ""
    label_off: tuple = (0.0, 0.0)
    color: str | None = None
    linestyle: str | None = None
    linewidth: float | None = None
    locked: bool = False
    hidden: bool = False


@dataclass
class LabelOverride:
    off: tuple = (0.0, 0.0)
    hidden: bool = False
    locked: bool = False


@dataclass
class FreeboardLine:
    """F12: a line at a series plus a fixed offset, e.g. 100 ARI + 1.0 m."""
    id: str = field(default_factory=new_id)
    base: str = "100 ARI"
    offset_m: float = 1.0
    label: str | None = None          # None = "<base> + <offset> m"


@dataclass
class Envelope:
    """F13: the maximum of several series, drawn as one series."""
    id: str = field(default_factory=new_id)
    label: str = "Envelope"
    members: list[str] = field(default_factory=list)


@dataclass
class LPSpec:
    version: int = SPEC_VERSION
    title: TextStyle = field(default_factory=TextStyle)
    xaxis: AxisSpec = field(default_factory=AxisSpec)
    yaxis: AxisSpec = field(default_factory=AxisSpec)
    series: dict[str, SeriesStyle] = field(default_factory=dict)   # key = column name
    legend: LegendSpec = field(default_factory=LegendSpec)
    display: DisplaySpec = field(default_factory=DisplaySpec)
    page: PageSpec = field(default_factory=PageSpec)
    export: ExportSpec = field(default_factory=ExportSpec)
    bridges: list[Bridge] = field(default_factory=list)
    pois: list[Poi] = field(default_factory=list)
    ref_lines: list[RefLine] = field(default_factory=list)
    chainage_labels: dict[str, LabelOverride] = field(default_factory=dict)  # key = chainage_key()
    freeboard: list[FreeboardLine] = field(default_factory=list)
    envelopes: list[Envelope] = field(default_factory=list)


# --------------------------------------------------------------------------- #
# ids and lookups

def ref_line_id(kind: str, value: float, label: str) -> str:
    """Stable id for a reference line typed as 'value, label' in the Setup panel."""
    return f"{kind}:{float(value):g}:{label}"


def chainage_key(x: float) -> str:
    return f"{float(x):.1f}"


def find_poi(spec: LPSpec, poi_id: str) -> Poi | None:
    return next((p for p in spec.pois if p.id == poi_id), None)


def find_bridge(spec: LPSpec, bridge_id: str) -> Bridge | None:
    return next((b for b in spec.bridges if b.id == bridge_id), None)


def find_ref(spec: LPSpec, ref_id: str) -> RefLine | None:
    return next((r for r in spec.ref_lines if r.id == ref_id), None)


def series_style(spec: LPSpec, key: str) -> SeriesStyle:
    """The style override for a series, created on first use."""
    if key not in spec.series:
        spec.series[key] = SeriesStyle()
    return spec.series[key]


# --------------------------------------------------------------------------- #
# JSON round trip

def spec_to_dict(spec: LPSpec) -> dict:
    return dataclasses.asdict(spec)


def spec_from_dict(data: dict | None) -> LPSpec:
    return _from_dict(LPSpec, data or {})


def clone(spec: LPSpec) -> LPSpec:
    return spec_from_dict(copy.deepcopy(spec_to_dict(spec)))


def _from_dict(cls, data):
    hints = typing.get_type_hints(cls)
    kwargs = {}
    for f in dataclasses.fields(cls):
        if isinstance(data, dict) and f.name in data:
            try:
                kwargs[f.name] = _convert(hints[f.name], data[f.name])
            except (TypeError, ValueError):
                pass   # unusable value: keep the default
    return cls(**kwargs)


def _convert(tp, value):
    if value is None:
        return None
    origin = typing.get_origin(tp)
    if origin is typing.Union or origin is types.UnionType:
        args = [a for a in typing.get_args(tp) if a is not type(None)]
        return _convert(args[0], value) if len(args) == 1 else value
    if dataclasses.is_dataclass(tp):
        if not isinstance(value, dict):
            raise TypeError(f"expected an object for {tp.__name__}")
        return _from_dict(tp, value)
    if origin is list:
        args = typing.get_args(tp)
        item_tp = args[0] if args else typing.Any
        if not isinstance(value, (list, tuple)):
            raise TypeError("expected a list")
        return [_convert(item_tp, v) for v in value]
    if origin is dict:
        args = typing.get_args(tp)
        val_tp = args[1] if len(args) == 2 else typing.Any
        if not isinstance(value, dict):
            raise TypeError("expected an object")
        return {str(k): _convert(val_tp, v) for k, v in value.items()}
    if tp is tuple or origin is tuple:
        if not isinstance(value, (list, tuple)):
            raise TypeError("expected a list")
        return tuple(float(v) for v in value)
    if tp is bool:
        if not isinstance(value, bool):
            raise TypeError("expected true/false")
        return value
    if tp is int:
        return int(value)
    if tp is float:
        return float(value)
    if tp is str:
        return str(value)
    return value


# --------------------------------------------------------------------------- #
# the old plot_profile() arguments -> spec

def spec_from_legacy(title: str = "", bridges=(), settlements=(), template: bool = False,
                     show_chainage_labels: bool = False, ref_lines=None,
                     legend_pos: str = "bottom", ylim=None) -> LPSpec:
    spec = LPSpec()
    spec.title.text = title
    spec.display.mode = "template" if template else "plain"
    spec.display.show_chainage_labels = bool(show_chainage_labels)
    spec.legend.position = legend_pos if legend_pos in LEGEND_PRESETS else "bottom"
    if ylim:
        spec.yaxis.vmin, spec.yaxis.vmax = float(ylim[0]), float(ylim[1])
    for b in bridges or ():
        spec.bridges.append(Bridge(id=b.get("id") or new_id(), name=str(b.get("name", "Bridge")),
                                   m=float(b["m"]), soffit=b.get("soffit"), deck=b.get("deck")))
    for s in settlements or ():
        spec.pois.append(Poi(id=s.get("id") or new_id(), name=str(s.get("name", "POI")), m=float(s["m"]),
                             kind=str(s.get("type", "town")), note=str(s.get("note", "") or "")))
    for r in ref_lines or ():
        try:
            value = float(r["value"])
        except (KeyError, TypeError, ValueError):
            continue
        kind = "h" if r.get("kind") == "h" else "v"
        label = str(r.get("label", ""))
        spec.ref_lines.append(RefLine(id=ref_line_id(kind, value, label), kind=kind, value=value, label=label))
    return spec


# --------------------------------------------------------------------------- #
# style templates

TEMPLATE_KIND = "mike_analyzer_lp_style"
# part key -> checkbox text in the "Apply style template" dialog
TEMPLATE_PARTS = {
    "lines": "Line styles (colour, line type, width, markers, legend text)",
    "fonts": "Fonts and text sizes",
    "legend": "Legend layout",
    "icons": "Plot mode, icon band and icon size",
    "axes": "Axis titles, ranges, ticks and grid",
    "page": "Figure size, margins and export settings",
}
_FONT_KEYS = ("size", "bold", "color")
_LEGEND_KEYS = ("position", "loc_axes", "ncol", "fontsize", "frame", "title", "order", "show_symbol_key", "key_off")
_ICON_KEYS = ("mode", "lines_top", "icon_scale")


def extract_template(spec: LPSpec, name: str = "") -> dict:
    """The parts of a spec that make up a house style (never bridges, POIs or the title text)."""
    d = spec_to_dict(spec)
    return {
        "kind": TEMPLATE_KIND,
        "version": SPEC_VERSION,
        "name": name,
        "parts": {
            "lines": {"series": d["series"]},
            "fonts": {
                "title": {k: d["title"][k] for k in _FONT_KEYS},
                "xaxis_title": {k: d["xaxis"]["title"][k] for k in _FONT_KEYS},
                "yaxis_title": {k: d["yaxis"]["title"][k] for k in _FONT_KEYS},
                "xaxis_tick_size": d["xaxis"]["tick_size"],
                "yaxis_tick_size": d["yaxis"]["tick_size"],
                "legend_fontsize": d["legend"]["fontsize"],
                "label_size": d["display"]["label_size"],
                "note_size": d["display"]["note_size"],
                "font_family": d["display"]["font_family"],
            },
            "legend": {k: d["legend"][k] for k in _LEGEND_KEYS},
            "icons": {k: d["display"][k] for k in _ICON_KEYS},
            "axes": {"xaxis": d["xaxis"], "yaxis": d["yaxis"]},
            "page": {"page": d["page"], "export": d["export"]},
        },
    }


def apply_template(spec: LPSpec, template: dict, parts) -> LPSpec:
    """A copy of spec with the chosen template parts applied (parts: iterable of TEMPLATE_PARTS keys)."""
    out = spec_to_dict(spec)
    src = (template or {}).get("parts", {})
    parts = set(parts)
    if "lines" in parts and "lines" in src:
        out["series"] = copy.deepcopy(src["lines"].get("series", {}))
    if "fonts" in parts and "fonts" in src:
        f = src["fonts"]
        for k in _FONT_KEYS:
            out["title"][k] = f.get("title", {}).get(k)
            out["xaxis"]["title"][k] = f.get("xaxis_title", {}).get(k)
            out["yaxis"]["title"][k] = f.get("yaxis_title", {}).get(k)
        out["xaxis"]["tick_size"] = f.get("xaxis_tick_size")
        out["yaxis"]["tick_size"] = f.get("yaxis_tick_size")
        out["legend"]["fontsize"] = f.get("legend_fontsize")
        out["display"]["label_size"] = f.get("label_size")
        out["display"]["note_size"] = f.get("note_size")
        out["display"]["font_family"] = f.get("font_family")
    if "legend" in parts and "legend" in src:
        for k in _LEGEND_KEYS:
            if k in src["legend"]:
                out["legend"][k] = copy.deepcopy(src["legend"][k])
    if "icons" in parts and "icons" in src:
        for k in _ICON_KEYS:
            if k in src["icons"]:
                out["display"][k] = src["icons"][k]
    if "axes" in parts and "axes" in src:
        current = spec_to_dict(spec)
        out["xaxis"] = copy.deepcopy(src["axes"].get("xaxis", out["xaxis"]))
        out["yaxis"] = copy.deepcopy(src["axes"].get("yaxis", out["yaxis"]))
        if "fonts" not in parts:   # axis-title fonts and tick sizes belong to the "fonts" part
            for axis in ("xaxis", "yaxis"):
                for k in _FONT_KEYS:
                    out[axis]["title"][k] = current[axis]["title"][k]
                out[axis]["tick_size"] = current[axis]["tick_size"]
    if "page" in parts and "page" in src:
        out["page"] = copy.deepcopy(src["page"].get("page", out["page"]))
        out["export"] = copy.deepcopy(src["page"].get("export", out["export"]))
    return spec_from_dict(out)


def builtin_templates() -> dict:
    """{name: template dict} for the two styles that always exist."""
    plain = LPSpec()
    plain.display.mode = "plain"
    return {"Reporting template": extract_template(LPSpec(), "Reporting template"),
            "Plain": extract_template(plain, "Plain")}


# --------------------------------------------------------------------------- #
# undo / redo

class UndoStack:
    """Snapshots (plain dicts) of the LP state; the newest snapshot is the current state."""

    def __init__(self, limit: int = 100):
        self.limit = limit
        self._undo: list[dict] = []
        self._redo: list[dict] = []

    def reset(self, state: dict):
        self._undo = [copy.deepcopy(state)]
        self._redo = []

    def push(self, state: dict) -> bool:
        """Record a new current state. Returns False if nothing changed."""
        if self._undo and self._undo[-1] == state:
            return False
        self._undo.append(copy.deepcopy(state))
        if len(self._undo) > self.limit + 1:
            self._undo.pop(0)
        self._redo.clear()
        return True

    def can_undo(self) -> bool:
        return len(self._undo) > 1

    def can_redo(self) -> bool:
        return bool(self._redo)

    def undo(self) -> dict | None:
        if not self.can_undo():
            return None
        self._redo.append(self._undo.pop())
        return copy.deepcopy(self._undo[-1])

    def redo(self) -> dict | None:
        if not self._redo:
            return None
        state = self._redo.pop()
        self._undo.append(state)
        return copy.deepcopy(state)
