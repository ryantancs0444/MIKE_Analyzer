"""Checks the Malaysian projection/zone/datum WKT against the EPSG database (needs pyproj)."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from pyproj import CRS, Transformer  # noqa: E402
from utils import malaysia_crs as mc  # noqa: E402
from utils import _malaysia_crs_data as d  # noqa: E402

FAILS = []


def check(cond, msg):
    print(("  ok   " if cond else "  FAIL ") + msg)
    if not cond:
        FAILS.append(msg)


def agree(wkt, epsg, lon, lat):
    """Largest offset in metres between the WKT CRS and the EPSG CRS for one geographic point."""
    a = CRS.from_wkt(wkt)
    b = CRS.from_epsg(epsg)
    # same geographic datum on both sides -> compare the projection maths only
    ga, gb = a.geodetic_crs, b.geodetic_crs
    pa = Transformer.from_crs(ga, a, always_xy=True).transform(lon, lat)
    pb = Transformer.from_crs(gb, b, always_xy=True).transform(lon, lat)
    return max(abs(pa[0] - pb[0]), abs(pa[1] - pb[1]))


print("RSO + Cassini vs EPSG")
refs = {(mc.PROJ_RSO_WEST, mc.ZONE_NA, mc.DATUM_GDM2000): (3375, 102.0, 3.5),
        (mc.PROJ_RSO_WEST, mc.ZONE_NA, mc.DATUM_KERTAU): (3168, 102.0, 3.5),
        (mc.PROJ_RSO_EAST, mc.ZONE_NA, mc.DATUM_GDM2000): (3376, 116.0, 5.0)}
states = {"Johor": (103.5, 2.0), "Kedah": (100.6, 6.1), "Kelantan": (102.2, 5.0), "Melaka": (102.3, 2.2),
          "Negeri Sembilan": (102.2, 2.7), "Pahang": (102.5, 3.8), "Perak": (101.1, 4.6),
          "Perlis": (100.2, 6.5), "Pulau Pinang": (100.4, 5.4), "Selangor": (101.5, 3.3),
          "Terengganu": (103.1, 5.3), "Kuala Lumpur / Putrajaya": (101.7, 3.1)}
for (p, z, dt), (epsg, lon, lat) in refs.items():
    err = agree(mc.wkt_for(p, z, dt), epsg, lon, lat)
    check(err < 0.001, f"{p} / {dt}: matches EPSG:{epsg} (max diff {err:.6f} m)")
for st, (lon, lat) in states.items():
    grid = mc.STATE_GRID[st]
    _, _, eg, ek = d.CASSINI[grid]
    for dt, epsg in ((mc.DATUM_GDM2000, eg), (mc.DATUM_KERTAU, ek)):
        err = agree(mc.wkt_for(mc.PROJ_CASSINI, st, dt), epsg, lon, lat)
        check(err < 0.001, f"Cassini / {st} / {dt}: matches EPSG:{epsg} (max diff {err:.6f} m)")

print("every menu combination parses and is distinct")
seen = {}
for p in mc.PROJECTIONS:
    for z in mc.zones_for(p):
        for dt in mc.DATUMS:
            w = mc.wkt_for(p, z, dt)
            CRS.from_wkt(w)
            seen[(p, z, dt)] = w
check(len(seen) == 2 + 2 + 12 * 2, f"{len(seen)} combinations (2 + 2 + 12 zones x 2 datums)")
check(len({w for k, w in seen.items() if k[0] != mc.PROJ_CASSINI}) == 4, "the 4 RSO combinations are all different")
check(len({w for k, w in seen.items() if k[0] == mc.PROJ_CASSINI}) == 9 * 2, "Cassini: 9 grids x 2 datums")
check(mc.zones_for(mc.PROJ_RSO_WEST) == (mc.ZONE_NA,) and mc.zones_for(mc.PROJ_RSO_EAST) == (mc.ZONE_NA,),
      "RSO has no zone")
east_k = CRS.from_wkt(mc.wkt_for(mc.PROJ_RSO_EAST, "N/A", mc.DATUM_KERTAU))
check("Kertau" in east_k.name and abs(east_k.ellipsoid.semi_major_metre - 6377295.664) < 1e-6,
      "RSO East + Kertau: Kertau (RSO) ellipsoid with the BRSO projection")
try:
    mc.wkt_for(mc.PROJ_CASSINI, "Sabah", mc.DATUM_GDM2000)
    check(False, "Sabah has no Cassini grid -> ValueError")
except ValueError:
    check(True, "Sabah has no Cassini grid -> ValueError")
from utils import flow_capacity as fc  # noqa: E402
old = CRS.from_wkt(fc.GDM2000_RSO_WEST_WKT)
check(old.coordinate_operation is not None and old.coordinate_operation.name == "unnamed",
      "(info) the older built-in RSO WKT is not understood by PROJ; the menu uses the EPSG form instead")
print("\nRESULT:", "ALL PASSED" if not FAILS else f"{len(FAILS)} FAILED")
sys.exit(1 if FAILS else 0)
