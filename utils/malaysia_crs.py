"""Projection / zone / datum choices for the Malaysian shapefile .prj.

Three projections x two datums:

  * RSO West Malaysia (Peninsular)   - no zone
  * RSO East Malaysia (Borneo, BRSO) - no zone
  * Cassini Malaysia                 - zone = state (the peninsular state grids)

Datums: GDM2000, Kertau 1948.  Definitions come from the EPSG database (see
tools/gen_malaysia_crs.py).  Notes:

  * Cassini has official grids only for the peninsular states; Kedah and Perlis share one
    grid and Negeri Sembilan and Melaka share one.  Sabah and Sarawak have no Cassini
    grid (they use BRSO).  Kuala Lumpur / Putrajaya are on the Selangor grid.
  * "Kertau 1948" Cassini uses EPSG's Kertau 1968 grids (Everest 1830 Modified); "Kertau 1948" RSO West
    uses EPSG's Kertau (RSO) (Everest 1830, RSO 1969).
  * RSO East + Kertau 1948 has no EPSG definition: it is the BRSO projection on the Kertau (RSO)
    datum, offered because it was asked for - check it against your own control before relying on it.
"""
from utils import _malaysia_crs_data as _d

PROJ_RSO_WEST = "RSO West Malaysia (Peninsular)"
PROJ_RSO_EAST = "RSO East Malaysia (Borneo)"
PROJ_CASSINI = "Cassini Malaysia"
PROJECTIONS = (PROJ_RSO_WEST, PROJ_RSO_EAST, PROJ_CASSINI)

DATUM_GDM2000 = "GDM2000"
DATUM_KERTAU = "Kertau 1948"
DATUMS = (DATUM_GDM2000, DATUM_KERTAU)

ZONE_NA = "N/A"

# state -> Cassini grid key (see _malaysia_crs_data.CASSINI)
STATE_GRID = {
    "Johor": "Johor",
    "Kedah": "Kedah & Perlis",
    "Kelantan": "Kelantan",
    "Melaka": "Negeri Sembilan & Melaka",
    "Negeri Sembilan": "Negeri Sembilan & Melaka",
    "Pahang": "Pahang",
    "Perak": "Perak",
    "Perlis": "Kedah & Perlis",
    "Pulau Pinang": "Pulau Pinang",
    "Selangor": "Selangor",
    "Terengganu": "Terengganu",
    "Kuala Lumpur / Putrajaya": "Selangor",
}
ZONES = tuple(STATE_GRID)


def zones_for(projection):
    """The zone choices for *projection*: the states for Cassini, else just N/A."""
    return ZONES if projection == PROJ_CASSINI else (ZONE_NA,)


def wkt_for(projection, zone, datum):
    """ESRI WKT for the .prj, or raises ValueError for an unknown combination."""
    if datum not in DATUMS:
        raise ValueError(f"unknown datum {datum!r}")
    gdm = datum == DATUM_GDM2000
    if projection == PROJ_RSO_WEST:
        return _d.RSO_WEST_GDM2000 if gdm else _d.RSO_WEST_KERTAU
    if projection == PROJ_RSO_EAST:
        return _d.RSO_EAST_GDM2000 if gdm else _d.RSO_EAST_KERTAU
    if projection == PROJ_CASSINI:
        grid = STATE_GRID.get(zone)
        if grid is None:
            raise ValueError(f"unknown Cassini zone {zone!r}")
        g_wkt, k_wkt, _, _ = _d.CASSINI[grid]
        return g_wkt if gdm else k_wkt
    raise ValueError(f"unknown projection {projection!r}")


def note_for(projection, zone, datum):
    """A short caveat to show beside the menus, or ''."""
    if projection == PROJ_RSO_EAST and datum == DATUM_KERTAU:
        return ("RSO East + Kertau 1948 has no EPSG definition (BRSO on the Kertau datum); "
                "check it against your control.")
    if projection == PROJ_CASSINI:
        extra = " Sabah/Sarawak have no Cassini grid - use RSO East." 
        sh = ""
        grid = STATE_GRID.get(zone)
        if grid and grid != zone and zone != "Kuala Lumpur / Putrajaya":
            sh = f" {zone} uses the shared {grid} grid."
        if zone == "Kuala Lumpur / Putrajaya":
            sh = " Kuala Lumpur / Putrajaya use the Selangor grid."
        return (sh + extra).strip()
    return ""
