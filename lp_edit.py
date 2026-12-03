"""
lp_edit.py
Every edit the Format panel (and the right-click menu) can make to an LPSpec, as plain functions,
so the panel stays a thin layer of widgets and the logic is tested without a GUI.

  FIELDS[kind]                      the editable fields of each kind of item, in panel order:
                                    (field, label, type[, choices]); types are listed in FIELD_TYPES
  item_kind(item_id)                "poi:1a2b3c4d" -> ("poi", "1a2b3c4d")
  get_value(spec, item_id, field)   current value, for filling a widget
  parse_field(ftype, text)          widget text -> typed value (ValueError if invalid)
  format_value(ftype, value)        typed value -> widget text
  apply_edit(spec, item_id, field, value)   change the spec (ValueError if invalid)
  legend_entries(spec, reg)         [(series key, legend text, shown)] in legend order
  reset_item(spec, item_id), reset_layout(spec), reset_styles(spec)

Item ids (made by lp_render.render_profile): "title", "axes", "legend", "symbolkey", "page",
"series:<column>", "poi:<id>", "bridge:<id>", "ref:<id>", "chainage:<chainage_key>".
"""
from __future__ import annotations

from lp_spec import (LEGEND_PRESETS, LINESTYLES, MARKERS, PAGE_PRESETS, POI_KINDS, AxisSpec, DisplaySpec,
                     LabelOverride, LegendSpec, LPSpec, TextStyle, chainage_key, find_bridge, find_poi, find_ref,
                     ref_line_id, series_style)

FONTS = ("(default)", "Arial", "Calibri", "Cambria", "Segoe UI", "Times New Roman")
FIELD_TYPES = ("text", "number", "int", "bool", "color", "choice", "percent", "offset", "margins")

FIELDS = {
    "title": [("text", "Title", "text"), ("size", "Font size (pt)", "number"), ("bold", "Bold", "bool"),
              ("color", "Colour", "color")],
    "axes": [("x_title", "Chainage axis title", "text"), ("y_title", "Level axis title", "text"),
             ("title_size", "Axis title size (pt)", "number"), ("tick_size", "Tick label size (pt)", "number"),
             ("x_min", "Chainage from (m)", "number"), ("x_max", "Chainage to (m)", "number"),
             ("y_min", "Level from", "number"), ("y_max", "Level to", "number"),
             ("x_step", "Chainage tick every (m)", "number"), ("y_step", "Level tick every", "number"),
             ("x_decimals", "Chainage decimals", "int"), ("y_decimals", "Level decimals", "int"),
             ("x_thousands", "1,000 separators on chainage", "bool"),
             ("grid_major", "Major grid", "bool"), ("grid_minor", "Minor grid", "bool")],
    "legend": [("position", "Position", "choice", LEGEND_PRESETS + ("custom",)), ("ncol", "Columns", "int"),
               ("fontsize", "Font size (pt)", "number"), ("frame", "Frame", "bool"), ("title", "Legend title", "text"),
               ("show_symbol_key", "Icon key box", "bool")],
    "series": [("label", "Legend text", "text"), ("color", "Colour", "color"),
               ("linestyle", "Line type", "choice", tuple(LINESTYLES)), ("linewidth", "Width (pt)", "number"),
               ("marker", "Markers", "choice", tuple(MARKERS)), ("markersize", "Marker size (pt)", "number"),
               ("visible", "Show line", "bool"), ("in_legend", "Show in legend", "bool")],
    "poi": [("name", "Name", "text"), ("m", "Chainage (m)", "number"), ("kind", "Type", "choice", POI_KINDS),
            ("note", "Note", "text"), ("icon_off", "Icon offset x, y (pt)", "offset"),
            ("name_off", "Name offset x, y (pt)", "offset"), ("note_off", "Note offset x, y (pt)", "offset"),
            ("leader", "Leader line when moved", "bool"), ("locked", "Locked", "bool"), ("hidden", "Hidden", "bool")],
    "bridge": [("name", "Name", "text"), ("m", "Chainage (m)", "number"), ("soffit", "Soffit level", "number"),
               ("deck", "Deck level", "number"), ("icon_off", "Icon offset x, y (pt)", "offset"),
               ("name_off", "Name offset x, y (pt)", "offset"), ("leader", "Leader line when moved", "bool"),
               ("locked", "Locked", "bool"), ("hidden", "Hidden", "bool")],
    "ref": [("label", "Label", "text"), ("value", "Value", "number"), ("color", "Colour", "color"),
            ("linestyle", "Line type", "choice", tuple(LINESTYLES)), ("linewidth", "Width (pt)", "number"),
            ("label_off", "Label offset x, y (pt)", "offset"), ("locked", "Locked", "bool"), ("hidden", "Hidden", "bool")],
    "chainage": [("off", "Offset x, y (pt)", "offset"), ("locked", "Locked", "bool"), ("hidden", "Hidden", "bool")],
    "symbolkey": [("key_off", "Offset x, y (pt)", "offset"), ("show", "Show", "bool")],
    "page": [("preset", "Page size", "choice", tuple(PAGE_PRESETS)), ("width_cm", "Width (cm)", "number"),
             ("height_cm", "Height (cm)", "number"), ("margins_mode", "Margins", "choice", ("auto", "fixed")),
             ("margins_cm", "Margins left, right, top, bottom (cm)", "margins"),
             ("mode", "Plot style", "choice", ("template", "plain")),
             ("show_chainage_labels", "Chainage labels", "bool"), ("lines_top", "Line area (% of height)", "percent"),
             ("icon_scale", "Icon size (%)", "percent"), ("label_size", "Name label size (pt)", "number"),
             ("note_size", "Note size (pt)", "number"), ("font_family", "Font", "choice", FONTS),
             ("transparent", "Transparent background", "bool"), ("dpi", "Export DPI", "choice", ("150", "300", "600")),
             ("fmt", "Export format", "choice", ("png", "pdf", "svg"))],
}


def item_kind(item_id: str):
    kind, _sep, key = item_id.partition(":")
    return kind, key


def field_type(kind: str, field: str) -> str:
    for f in FIELDS.get(kind, ()):
        if f[0] == field:
            return f[2]
    raise ValueError(f"{kind} has no field {field!r}")


# --------------------------------------------------------------------------- #
# text <-> value

def parse_field(ftype: str, text: str):
    """Widget text -> value. Blank number/int/margins -> None (= automatic)."""
    text = (text or "").strip()
    if ftype in ("text", "choice"):
        return text
    if ftype in ("number", "int", "margins") and text == "":
        return None
    if ftype == "number":
        return float(text.replace(",", ""))
    if ftype == "int":
        return int(float(text))
    if ftype == "percent":
        return float(text.rstrip("%")) / 100.0
    if ftype in ("offset", "margins"):
        parts = [float(p) for p in text.replace(";", ",").split(",")]
        if len(parts) != (2 if ftype == "offset" else 4):
            raise ValueError(f"expected {2 if ftype == 'offset' else 4} numbers separated by commas")
        return tuple(parts)
    if ftype == "color":
        if text == "":
            return None
        if not (text.startswith("#") and len(text) == 7):
            raise ValueError("expected a colour like #C00000")
        int(text[1:], 16)
        return text.upper()
    raise ValueError(f"cannot parse a {ftype} field from text")


def format_value(ftype: str, value) -> str:
    if value is None:
        return ""
    if ftype == "percent":
        return f"{float(value) * 100:g}"
    if ftype in ("offset", "margins"):
        return ", ".join(f"{float(v):g}" for v in value)
    if ftype == "number":
        return f"{float(value):g}"
    return str(value)


# --------------------------------------------------------------------------- #
# read

def _obj(spec: LPSpec, item_id: str):
    kind, key = item_kind(item_id)
    if kind == "poi":
        obj = find_poi(spec, key)
    elif kind == "bridge":
        obj = find_bridge(spec, key)
    elif kind == "ref":
        obj = find_ref(spec, key)
    else:
        return kind, key, None
    if obj is None:
        raise ValueError(f"{item_id} is not in the spec")
    return kind, key, obj


def get_value(spec: LPSpec, item_id: str, field: str):
    kind, key, obj = _obj(spec, item_id)
    if obj is not None:
        return getattr(obj, field)
    if kind == "title":
        return getattr(spec.title, field)
    if kind == "axes":
        x, y = spec.xaxis, spec.yaxis
        return {"x_title": x.title.text, "y_title": y.title.text, "title_size": x.title.size, "tick_size": x.tick_size,
                "x_min": x.vmin, "x_max": x.vmax, "y_min": y.vmin, "y_max": y.vmax, "x_step": x.tick_step,
                "y_step": y.tick_step, "x_decimals": x.decimals, "y_decimals": y.decimals,
                "x_thousands": x.thousands, "grid_major": y.grid_major, "grid_minor": y.grid_minor}[field]
    if kind == "legend":
        return getattr(spec.legend, field)
    if kind == "series":
        return getattr(spec.series[key], field) if key in spec.series else getattr(series_style(LPSpec(), key), field)
    if kind == "chainage":
        return getattr(spec.chainage_labels.get(key) or LabelOverride(), field)
    if kind == "symbolkey":
        return spec.legend.key_off if field == "key_off" else spec.legend.show_symbol_key
    if kind == "page":
        if field in ("dpi", "fmt"):
            return str(getattr(spec.export, field))
        if field in ("mode", "show_chainage_labels", "lines_top", "icon_scale", "label_size", "note_size"):
            return getattr(spec.display, field)
        if field == "font_family":
            return spec.display.font_family or FONTS[0]
        return getattr(spec.page, field)
    raise ValueError(f"unknown item {item_id!r}")


# --------------------------------------------------------------------------- #
# write

def apply_edit(spec: LPSpec, item_id: str, field: str, value) -> None:
    """Change one field of one item. Raises ValueError for an unknown item/field or a bad value."""
    kind, key, obj = _obj(spec, item_id)
    ftype = field_type(kind, field)
    choices = next((f[3] for f in FIELDS[kind] if f[0] == field and len(f) > 3), None)
    if choices is not None and value not in choices:
        raise ValueError(f"{value!r} is not one of {', '.join(map(str, choices))}")
    if ftype == "number" and value is not None and kind in ("title", "series", "ref", "legend", "page", "axes") \
            and field.endswith(("size", "width", "width_cm", "height_cm")) and float(value) <= 0:
        raise ValueError("must be greater than 0")
    if kind in ("poi", "bridge", "ref") and field in ("m", "value", "name") and value in (None, ""):
        raise ValueError(f"{field} cannot be blank")
    if kind == "poi" or kind == "bridge":
        setattr(obj, field, _typed(ftype, value))
        return
    if kind == "ref":
        setattr(obj, field, _typed(ftype, value))
        if field in ("label", "value"):
            obj.id = ref_line_id(obj.kind, obj.value, obj.label)
        return
    if kind == "title":
        setattr(spec.title, field, value)
        return
    if kind == "axes":
        _apply_axes(spec, field, value)
        return
    if kind == "legend":
        if field == "position":
            spec.legend.position = value
            if value != "custom":
                spec.legend.loc_axes = None
            elif spec.legend.loc_axes is None:
                spec.legend.loc_axes = (0.02, 0.6)
        else:
            setattr(spec.legend, field, value)
        return
    if kind == "series":
        setattr(series_style(spec, key), field, value)
        return
    if kind == "chainage":
        setattr(spec.chainage_labels.setdefault(key, LabelOverride()), field, _typed(ftype, value))
        return
    if kind == "symbolkey":
        if field == "key_off":
            spec.legend.key_off = tuple(value)
        else:
            spec.legend.show_symbol_key = bool(value)
        return
    if kind == "page":
        _apply_page(spec, field, value)
        return
    raise ValueError(f"unknown item {item_id!r}")


def _typed(ftype, value):
    if ftype == "offset":
        return (round(float(value[0]), 2), round(float(value[1]), 2))
    if ftype == "number" and value is not None:
        return float(value)
    return value


def _apply_axes(spec, field, value):
    x, y = spec.xaxis, spec.yaxis
    simple = {"x_title": (x.title, "text"), "y_title": (y.title, "text"), "x_min": (x, "vmin"), "x_max": (x, "vmax"),
              "y_min": (y, "vmin"), "y_max": (y, "vmax"), "x_step": (x, "tick_step"), "y_step": (y, "tick_step"),
              "x_decimals": (x, "decimals"), "y_decimals": (y, "decimals"), "x_thousands": (x, "thousands")}
    if field in simple:
        target, attr = simple[field]
        if field.endswith("_step") and value is not None and value <= 0:
            raise ValueError("the tick step must be greater than 0")
        setattr(target, attr, value)
    elif field == "title_size":
        x.title.size = y.title.size = value
    elif field == "tick_size":
        x.tick_size = y.tick_size = value
    elif field in ("grid_major", "grid_minor"):
        setattr(x, field, value)
        setattr(y, field, value)
    else:
        raise ValueError(f"axes has no field {field!r}")


def _apply_page(spec, field, value):
    p, d = spec.page, spec.display
    if field == "preset":
        p.preset = value
        if value != "custom":
            p.width_cm, p.height_cm = PAGE_PRESETS[value][1:]
        if p.margins_mode == "auto":
            p.margins_cm = None
    elif field in ("width_cm", "height_cm"):
        if value is None or not 3.0 <= float(value) <= 120.0:
            raise ValueError("page size must be between 3 and 120 cm")
        setattr(p, field, float(value))
        p.preset = "custom"
        if p.margins_mode == "auto":
            p.margins_cm = None
    elif field == "margins_mode":
        p.margins_mode = value
        if value == "auto":
            p.margins_cm = None
    elif field == "margins_cm":
        p.margins_cm = tuple(round(float(v), 2) for v in value) if value is not None else None
        p.margins_mode = "fixed" if value is not None else p.margins_mode
    elif field == "transparent":
        p.transparent = bool(value)
    elif field in ("dpi", "fmt"):
        setattr(spec.export, field, int(value) if field == "dpi" else value)
    elif field == "lines_top":
        if not 0.2 <= float(value) <= 0.95:
            raise ValueError("the line area must be between 20% and 95% of the height")
        d.lines_top = float(value)
    elif field == "icon_scale":
        if not 0.2 <= float(value) <= 3.0:
            raise ValueError("icon size must be between 20% and 300%")
        d.icon_scale = float(value)
    elif field == "font_family":
        d.font_family = None if value == FONTS[0] else value
    elif field in ("mode", "show_chainage_labels", "label_size", "note_size"):
        setattr(d, field, value)
    else:
        raise ValueError(f"page has no field {field!r}")


# --------------------------------------------------------------------------- #
# legend entries

def legend_entries(spec: LPSpec, reg) -> list:
    """[(series key, legend text, shown)] for the plotted series, in legend order."""
    keys = [k for k in spec.legend.order if k in reg.series_lines]
    keys += [k for k in reg.series_lines if k not in keys]
    out = []
    for k in keys:
        st = spec.series.get(k)
        out.append((k, (st.label if st and st.label else k), bool(st.in_legend) if st else True))
    return out


def set_legend_entry(spec: LPSpec, key: str, label=None, shown=None):
    st = series_style(spec, key)
    if label is not None:
        st.label = label.strip() or None
    if shown is not None:
        st.in_legend = bool(shown)


def move_legend_entry(spec: LPSpec, reg, key: str, step: int):
    """Move an entry up (step -1) or down (+1) in the legend."""
    keys = [k for k, _l, _s in legend_entries(spec, reg)]
    i = keys.index(key)
    j = min(max(i + step, 0), len(keys) - 1)
    keys.insert(j, keys.pop(i))
    spec.legend.order = keys


# --------------------------------------------------------------------------- #
# resets

def reset_item(spec: LPSpec, item_id: str):
    """Put one item back at its automatic position."""
    kind, key, obj = _obj(spec, item_id)
    zero = (0.0, 0.0)
    if kind == "poi":
        obj.icon_off = obj.name_off = obj.note_off = zero
    elif kind == "bridge":
        obj.icon_off = obj.name_off = zero
    elif kind == "ref":
        obj.label_off = zero
    elif kind == "chainage" and key in spec.chainage_labels:
        spec.chainage_labels[key].off = zero
    elif kind == "symbolkey":
        spec.legend.key_off = zero
    elif kind == "legend" and spec.legend.position == "custom":
        spec.legend.position, spec.legend.loc_axes = "bottom", None


def reset_layout(spec: LPSpec):
    """Every item back at its automatic position (styles are kept)."""
    for p in spec.pois:
        reset_item(spec, f"poi:{p.id}")
    for b in spec.bridges:
        reset_item(spec, f"bridge:{b.id}")
    for r in spec.ref_lines:
        r.label_off = (0.0, 0.0)
    for o in spec.chainage_labels.values():
        o.off = (0.0, 0.0)
    reset_item(spec, "symbolkey")
    reset_item(spec, "legend")


def reset_styles(spec: LPSpec):
    """Back to the reporting-template look. Keeps the title text, bridges, POIs, reference lines,
    positions, page size and export settings."""
    spec.series = {}
    spec.title = TextStyle(text=spec.title.text)
    spec.xaxis, spec.yaxis = AxisSpec(), AxisSpec()
    spec.legend = LegendSpec(position=spec.legend.position, loc_axes=spec.legend.loc_axes,
                             key_off=spec.legend.key_off)
    spec.display = DisplaySpec(mode=spec.display.mode, show_chainage_labels=spec.display.show_chainage_labels)
    for r in spec.ref_lines:
        r.color = r.linestyle = r.linewidth = None


__all__ = ["FIELDS", "FIELD_TYPES", "FONTS", "apply_edit", "chainage_key", "field_type", "format_value",
           "get_value", "item_kind", "legend_entries", "move_legend_entry", "parse_field", "reset_item",
           "reset_layout", "reset_styles", "set_legend_entry"]
