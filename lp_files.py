"""
lp_files.py
Files of the Longitudinal Profile page:
- set-up files (*.lpsetup.json): reach/path, scenario mapping, cross-section file and the whole
  LPSpec - saved next to the model results by default;
- style templates (*.lpstyle.json): house styles, kept in a templates folder that can be on a
  shared team drive;
- the app settings file that remembers that templates folder:
  %APPDATA%\\MIKE_Analyzer\\settings.json (MIKE_ANALYZER_SETTINGS_DIR overrides the folder; the
  tests use that).
"""
from __future__ import annotations

import datetime
import json
import os
import re

from lp_spec import SPEC_VERSION, TEMPLATE_KIND, LPSpec, spec_from_dict, spec_to_dict

SETUP_KIND = "mike_analyzer_lp_setup"
SETUP_EXT = ".lpsetup.json"
STYLE_EXT = ".lpstyle.json"


class LPFileError(Exception):
    """A file that is not an LP set-up / style template, or cannot be read."""


# --------------------------------------------------------------------------- #
# app settings

def settings_dir() -> str:
    override = os.environ.get("MIKE_ANALYZER_SETTINGS_DIR")
    if override:
        return override
    base = os.environ.get("APPDATA") or os.path.expanduser("~")
    return os.path.join(base, "MIKE_Analyzer")


def load_settings() -> dict:
    try:
        with open(os.path.join(settings_dir(), "settings.json"), encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save_settings(settings: dict):
    _write_json(os.path.join(settings_dir(), "settings.json"), settings)


def templates_dir() -> str:
    """The styles folder (not created here: save_template() creates it when a style is saved)."""
    return load_settings().get("lp_templates_dir") or os.path.join(settings_dir(), "lp_templates")


def set_templates_dir(folder: str):
    settings = load_settings()
    settings["lp_templates_dir"] = folder
    save_settings(settings)


# --------------------------------------------------------------------------- #
# style templates

def list_templates(folder: str | None = None) -> dict:
    """{template name: file path} for the *.lpstyle.json files in the templates folder."""
    folder = folder or templates_dir()
    out = {}
    try:
        names = sorted(os.listdir(folder), key=str.lower)
    except OSError:
        return out
    for fn in names:
        if fn.lower().endswith(STYLE_EXT):
            path = os.path.join(folder, fn)
            try:
                name = load_template(path).get("name") or fn[: -len(STYLE_EXT)]
            except LPFileError:
                continue
            out[name] = path
    return out


def save_template(name: str, template: dict, folder: str | None = None) -> str:
    folder = folder or templates_dir()
    safe = re.sub(r'[<>:"/\\|?*]+', "_", name).strip() or "style"
    path = os.path.join(folder, safe + STYLE_EXT)
    data = dict(template)
    data["name"] = name
    data["saved"] = _now()
    _write_json(path, data)
    return path


def load_template(path: str) -> dict:
    data = _read_json(path)
    if data.get("kind") != TEMPLATE_KIND or not isinstance(data.get("parts"), dict):
        raise LPFileError(f"{os.path.basename(path)} is not an LP style template.")
    return data


# --------------------------------------------------------------------------- #
# set-ups

def save_setup(path: str, inputs: dict, spec: LPSpec):
    _write_json(path, {"kind": SETUP_KIND, "version": SPEC_VERSION, "saved": _now(),
                       "inputs": inputs, "spec": spec_to_dict(spec)})


def load_setup(path: str):
    """(inputs dict, LPSpec) from a set-up file."""
    data = _read_json(path)
    if data.get("kind") != SETUP_KIND:
        raise LPFileError(f"{os.path.basename(path)} is not an LP set-up file.")
    inputs = data.get("inputs") if isinstance(data.get("inputs"), dict) else {}
    return inputs, spec_from_dict(data.get("spec") if isinstance(data.get("spec"), dict) else {})


# --------------------------------------------------------------------------- #
# bridge / POI tables (F9)

ITEM_COLUMNS = ["Reach", "Type", "Name", "Chainage (m)", "Note", "Soffit", "Deck"]
_COLUMN_NAMES = {
    "reach": "reach", "branch": "reach", "river": "reach",
    "type": "type", "kind": "type", "category": "type",
    "name": "name", "label": "name",
    "chainage": "m", "chainage (m)": "m", "chainage_m": "m", "ch": "m", "m": "m", "distance (m)": "m",
    "note": "note", "notes": "note", "remark": "note", "remarks": "note",
    "soffit": "soffit", "soffit level": "soffit", "deck": "deck", "deck level": "deck",
}
_TYPE_NAMES = {"bridge": "bridge", "jambatan": "bridge", "town": "town", "pekan": "town", "bandar": "town",
               "kampung": "kampung", "kg": "kampung", "village": "kampung", "settlement": "kampung",
               "road": "road", "road crossing": "road", "jalan": "road", "poi": "poi"}


def read_items_table(path: str):
    """Bridges and POIs from an Excel (.xlsx, first sheet) or CSV table with at least a Name and a
    Chainage column (Reach, Type, Note, Soffit, Deck optional; see ITEM_COLUMNS).
    Returns (rows, problems): rows = [{"kind", "name", "m", "note", "reach", "soffit", "deck"}],
    kind = "bridge" or a POI type (no Type column: "town"); problems = one line per skipped row."""
    import pandas as pd
    try:
        df = pd.read_csv(path) if path.lower().endswith(".csv") else pd.read_excel(path)
    except Exception as e:  # noqa: BLE001 - any reader error means "cannot use this file"
        raise LPFileError(f"Could not read {os.path.basename(path)}: {e}") from e
    names = {c: _COLUMN_NAMES.get(str(c).strip().lower()) for c in df.columns}
    if "name" not in names.values() or "m" not in names.values():
        raise LPFileError("The table needs at least a Name column and a Chainage column.")
    df = df.rename(columns={c: k for c, k in names.items() if k})

    def cell(row, key):
        v = row.get(key) if key in df.columns else None
        return None if v is None or (isinstance(v, float) and v != v) else v

    def number(row, key):
        v = cell(row, key)
        try:
            return None if v is None else float(v)
        except (TypeError, ValueError):
            return None

    rows, problems = [], []
    for i, row in df.iterrows():
        line = int(i) + 2                       # spreadsheet row (row 1 is the header)
        name = str(cell(row, "name") or "").strip()
        m = number(row, "m")
        if not name or m is None:
            problems.append(f"row {line}: needs a name and a numeric chainage")
            continue
        typ = str(cell(row, "type") or "").strip().lower()
        kind = _TYPE_NAMES.get(typ) if typ else "town"
        if kind is None:
            problems.append(f"row {line}: unknown type '{typ}'")
            continue
        rows.append({"kind": kind, "name": name, "m": m, "note": str(cell(row, "note") or "").strip(),
                     "reach": str(cell(row, "reach") or "").strip(), "soffit": number(row, "soffit"),
                     "deck": number(row, "deck")})
    return rows, problems


def write_items_table(path: str, rows: list):
    """Write rows as returned by read_items_table() to .xlsx or .csv (columns ITEM_COLUMNS)."""
    import pandas as pd
    df = pd.DataFrame([{"Reach": r.get("reach", ""), "Type": r["kind"], "Name": r["name"], "Chainage (m)": r["m"],
                        "Note": r.get("note", ""), "Soffit": r.get("soffit"), "Deck": r.get("deck")} for r in rows],
                      columns=ITEM_COLUMNS)
    if path.lower().endswith(".csv"):
        df.to_csv(path, index=False)
    else:
        df.to_excel(path, index=False)


# --------------------------------------------------------------------------- #

def _now() -> str:
    return datetime.datetime.now().isoformat(timespec="seconds")


def _read_json(path: str) -> dict:
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError) as e:
        raise LPFileError(f"Could not read {os.path.basename(path)}: {e}") from e
    if not isinstance(data, dict):
        raise LPFileError(f"{os.path.basename(path)} is not an LP file.")
    return data


def _write_json(path: str, data: dict):
    """Write via a temporary file, so a failed save never leaves half a file behind."""
    folder = os.path.dirname(os.path.abspath(path))
    os.makedirs(folder, exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
    os.replace(tmp, path)
