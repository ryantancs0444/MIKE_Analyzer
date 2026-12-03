"""
utils/lp_symbols.py
Symbols for the longitudinal-profile "reporting template" mode: the bridge /
kampung / town / road-crossing icons (assets/lp_icons) plus their label colours.
"""

import os

import numpy as np

ICON_FILES = {"bridge": "bridge_icon_transparent.png",
              "kampung": "kampung_icon_transparent.png",
              "town": "town_icon_transparent.png",
              "road": "road_crossing_icon_transparent.png"}

POI_COLOUR = {"kampung": "#7030A0", "town": "#1F4E79",
              "road": "#9E480E", "bridge": "#1F2937"}

# Settlement/POI types offered in the page; "poi" is the older generic type and
# is drawn with the kampung icon.
POI_TYPES = ["town", "kampung", "road", "poi"]
_KIND_ALIAS = {"poi": "kampung"}

_ICON_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                         "assets", "lp_icons")
_cache = {}


def icon_kind(kind: str) -> str:
    """Normalise a POI type to one of the ICON_FILES keys."""
    kind = _KIND_ALIAS.get(kind, kind)
    return kind if kind in ICON_FILES else "kampung"


def get_icon(kind: str):
    """RGBA float array for *kind* (cached), or None if the PNG is missing."""
    kind = icon_kind(kind)
    if kind not in _cache:
        path = os.path.join(_ICON_DIR, ICON_FILES[kind])
        try:
            import matplotlib.image as mpimg
            _cache[kind] = np.asarray(mpimg.imread(path)) if os.path.isfile(path) else None
        except Exception:
            _cache[kind] = None
    return _cache[kind]


def missing_icons() -> list:
    return [f for f in ICON_FILES.values() if not os.path.isfile(os.path.join(_ICON_DIR, f))]
