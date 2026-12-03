"""Logic tests for utils.flow_capacity (run with the build venv).

The engine is the Streamlit edition's engine with the CCF events promoted to
bounding events (ladder 100 < 200 < 100 CCF < 200 CCF).  So:

1. Oracle: with no CCF event mapped, every result/summary/report/shapefile must
   equal the Streamlit module (baseline/streamlit_flow_capacity.py) exactly, on
   real data, all reaches.  With CCF events mapped the standard bands must agree
   wherever the Streamlit module found a bank overtopped by a standard event.
2. Event registry, labels and helpers.
3. Synthetic ladder cases with known answers: CCF bands, non-monotonic CCF
   peaks, partial mappings (Indeterminate), missing bank data, outside-extent
   chainages, unreadable events.
4. Shapefile / batch export (real data, validated with an independent reader).
"""
import ctypes
import importlib.util
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import testkit as rt  # noqa: E402,F401
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from utils.loaders import (load_file, read_reach_profile, read_all_reach_profiles,  # noqa: E402
                           get_marker_levels_for_reach)
import utils.flow_capacity as fc  # noqa: E402

os.makedirs(os.path.join(rt.HERE, "out"), exist_ok=True)
DATA = r"D:\path\to\test_model\1D"
FAILS = []


def check(cond, msg):
    print(("  ok   " if cond else "  FAIL ") + msg)
    if not cond:
        FAILS.append(msg)


def load_module(name, filename):
    spec = importlib.util.spec_from_file_location(name, os.path.join(rt.HERE, "baseline", filename))
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod      # dataclasses looks the module up
    spec.loader.exec_module(mod)
    return mod


fcr = load_module("fc_streamlit", "streamlit_flow_capacity.py")      # the regression oracle
fcs = load_module("fc_shipped", "flow_capacity_original.py")         # the originally shipped module

STD_Q = [("Q2", 2), ("Q5", 5), ("Q10", 10), ("Q20", 20), ("Q50", 50), ("Q100", 100), ("Q200", 200)]
CCF_Q = [("Q100CCF", "100CCF"), ("Q200CCF", "200CCF")]
fds = {q: load_file(os.path.join(DATA, q + ".res11")) for q, _ in STD_Q + CCF_Q}
xns = load_file(os.path.join(DATA, "XSecIRBMSgMelaka_Final.xns11"))
reaches = fds["Q2"]["metadata"]["reach_names"]


def files_for(pairs, mod=fc):
    """[{"label", "file_dict"}] for (file key, event) pairs, labelled like the page does."""
    return [{"label": mod.band_for_event(ev), "file_dict": fds[q]} for q, ev in pairs]


def classify(mod, reach, pairs, **kw):
    return mod.classify_overtopping(reach, files_for(pairs, mod), xns, "Water Level", read_reach_profile,
                                    get_marker_levels_for_reach, **kw)


# ── 1. oracle: Streamlit module, standard scale ──────────────────────────────
print("1. oracle vs the Streamlit module (standard scale, all reaches)")
n_same, n_none = 0, 0
bad = []
for reach in reaches:
    a = classify(fcr, reach, STD_Q, read_all_profiles=read_all_reach_profiles)
    b = classify(fc, reach, STD_Q, read_all_profiles=read_all_reach_profiles)
    if a is None or b is None:
        n_none += 1
        same = a is None and b is None
    else:
        same = (a["segments"].equals(b["segments"]) and a["points"].equals(b["points"])
                and a["ari_labels"] == b["ari_labels"] and a["failed_labels"] == b["failed_labels"]
                and fcr.summarise_capacity(a).equals(fc.summarise_capacity(b), )
                and fcr.points_ari_wl(a).equals(fc.points_ari_wl(b))
                and fcr.monotonicity_report(a) == fc.monotonicity_report(b)
                and fcr.ccf_consistency_report(a) == fc.ccf_consistency_report(b)
                and fcr.outside_extent_km(a) == fc.outside_extent_km(b))
        cov_a, cov_b = fcr.coverage(a), fc.coverage(b)
        same = same and all(cov_a[k] == cov_b[k] for k in cov_a)
        if same:
            coords = fc.get_reach_coordinates(fds["Q2"], reach)
            for bank in ("min", "left", "right"):
                same = same and (fcr.segments_to_shapefile_bytes(a, coords, bank=bank, epsg=3375)
                                 == fc.segments_to_shapefile_bytes(b, coords, bank=bank, epsg=3375))
    n_same += bool(same)
    if not same:
        bad.append(reach)
check(n_same == len(reaches) and n_none < len(reaches),
      f"segments, points, summary, wl bands, QA reports, coverage, shapefile bytes identical for "
      f"{n_same}/{len(reaches)} reaches ({n_none} unclassifiable in both){' differs: ' + str(bad) if bad else ''}")

a = classify(fcr, reaches[0], STD_Q)
b = classify(fc, reaches[0], STD_Q)
check(a["segments"].equals(b["segments"]), f"sampled-peak path (no read_all_profiles) identical too ({reaches[0]})")
check(fc.coverage(b)["scale"] == "standard" and b["scale"] == "standard", "no CCF mapped -> standard scale")

# a 2-5-...-100 subset (the 200-year missing) and a no-2-year subset exercise the gap rules
for name, pairs in (("no 200-year", STD_Q[:-1]), ("no 2-year", STD_Q[1:]), ("gap (no 20, 50)", STD_Q[:3] + STD_Q[5:])):
    same = True
    for reach in reaches:
        a = classify(fcr, reach, pairs, read_all_profiles=read_all_reach_profiles)
        b = classify(fc, reach, pairs, read_all_profiles=read_all_reach_profiles)
        same = same and ((a is None and b is None) or (a["segments"].equals(b["segments"])
                         and fcr.summarise_capacity(a).equals(fc.summarise_capacity(b))))
    check(same, f"partial mapping '{name}' identical to the Streamlit module on every reach")

print("1b. real data with the CCF events mapped (bands are on the ladder now)")
ALL_Q = STD_Q + CCF_Q
n_checked = n_same_std = n_ccf_cls = n_ten_rows = n_indet = n_indet_ok = 0
inv_info = []
for reach in reaches:
    a = classify(fcr, reach, ALL_Q, read_all_profiles=read_all_reach_profiles)
    b = classify(fc, reach, ALL_Q, read_all_profiles=read_all_reach_profiles)
    if a is None or b is None:
        check(a is None and b is None, f"{reach}: both unclassifiable")
        continue
    n_checked += 1
    for col in ("left_class", "right_class", "min_class"):
        ref_c = a["segments"][col].to_numpy()
        new_c = b["segments"][col].to_numpy()
        # Streamlit: CCF bound nothing, so "> 200-year ARI" is its only class above the 200-year.
        # A bank the Streamlit module put anywhere below that must be classed identically.
        low = ref_c != fcr.STANDARD_ARI_CLASSES[-1]
        n_same_std += int((ref_c[low] == new_c[low]).all())
        n_ccf_cls += int(np.isin(new_c[~low], fc.ALL_ARI_CLASSES[7:] + [fc.NO_DATA_LABEL, fc.INDETERMINATE_LABEL]).all())
        if col == "left_class":
            # "Indeterminate" only where a CCF run has no level (its profile does not reach that far):
            # the bank is above the 200-year level but which CCF band it is in cannot be told
            indet = new_c == fc.INDETERMINATE_LABEL
            ccf_nan = b["segments"][[f"wl::{fc.band_for_event(e)}" for e in fc.CCF_EVENTS]].isna().any(axis=1).to_numpy()
            n_indet += int(indet.sum())
            n_indet_ok += int((indet & ccf_nan).sum())
    inv_info += [(reach, i["event"], i["below"], i["n_inverted"], round(i["max_drop_m"], 3))
                 for i in fc.ccf_level_inversions(b) if i["n_inverted"]]
    s = fc.summarise_capacity(b)
    n_ten_rows += int(list(s["ARI Class"])[:len(fc.ALL_ARI_CLASSES)] == fc.ALL_ARI_CLASSES)
check(n_ten_rows == n_checked, f"summary has the ten CCF-scale rows for {n_ten_rows}/{n_checked} reaches")
check(n_same_std == 3 * n_checked, f"classes below '> 200-year ARI' unchanged by the CCF events ({n_checked} reaches)")
check(n_ccf_cls == 3 * n_checked, "classes the Streamlit module lumped into '> 200-year ARI' are CCF-ladder bands "
      "(or Indeterminate / No bank data)")
check(n_indet == n_indet_ok, f"Indeterminate only where a CCF level is missing ({n_indet} left-bank segments)")
print("    info: CCF peaks below an earlier run (reach, event, below, n segments, max drop m):")
for row in inv_info[:12]:
    print("     ", row)

print("1c. the originally shipped module (informational: its classes differ by design)")
shipped_tags = [("Q2", "2-5 year ARI"), ("Q5", "5-10 year ARI"), ("Q10", "10-20 year ARI"),
                ("Q20", "20-50 year ARI"), ("Q50", "50-100 year ARI"), ("Q100", "100-200 year ARI"),
                ("Q200", "> 200-year ARI")]
r0 = reaches[1]
sh = fcs.classify_overtopping(r0, [{"label": l, "file_dict": fds[q], "ari": fcs.ari_sort_key(l)}
                                   for q, l in shipped_tags], xns, "Water Level", read_reach_profile,
                              get_marker_levels_for_reach)
nw = classify(fc, r0, STD_Q)
known = (sh["segments"]["left_class"] != "unknown").to_numpy() & (nw["segments"]["left_class"] != fc.OUTSIDE_EXTENT_LABEL).to_numpy()
check((sh["segments"]["left_class"].to_numpy()[known] == nw["segments"]["left_class"].to_numpy()[known]).mean() > 0.9,
      f"{r0}: >90% of segment classes agree with the shipped module "
      f"({(sh['segments']['left_class'].to_numpy()[known] == nw['segments']['left_class'].to_numpy()[known]).mean():.3f})")

# ── 2. registry, labels, helpers ─────────────────────────────────────────────
print("2. design-event registry and helpers")
check(fc.ARI_EVENTS == (2, 5, 10, 20, 50, 100, 200) and fc.CCF_EVENTS == ("100CCF", "200CCF")
      and fc.ALL_EVENTS == fc.ARI_EVENTS + fc.CCF_EVENTS, "event id tuples")
check(all(fc.bounds_band(e) for e in fc.ALL_EVENTS) and not fc.bounds_band("nope"), "every event bounds the bands")
check([fc.event_rank(e) for e in fc.ALL_EVENTS] == list(range(9)) and fc.event_rank(100.0) == 5, "event_rank = ladder position")
check([fc.closing_band(e) for e in fc.ALL_EVENTS] == fc.ALL_ARI_CLASSES[:9], "closing_band of event i = band i")
check(fc.closing_band("100CCF") == "200-year ARI - 100-year CCF"
      and fc.closing_band("200CCF") == "100-year CCF - 200-year CCF" and fc.closing_band(2) == "< 2-year ARI",
      "closing bands of the CCF events and the 2-year")
check(fc.band_for_event(200) == "> 200-year ARI" and fc.band_for_event("100CCF") == "100-year CCF - 200-year CCF"
      and fc.band_for_event("200CCF") == "> 200-year CCF" and fc.band_for_event(2) == "2-5 year ARI", "tags")
check(all(fc.event_for_band(fc.band_for_event(e)) == e for e in fc.ALL_EVENTS), "event_for_band inverts band_for_event")
check(fc.event_for_band("200-year ARI - 100-year CCF") == 200 and fc.event_for_band("custom") is None,
      "old CCF-scale tag of the 200-year file accepted; unknown label -> None")
check(fc.event_name("100CCF") == "100-year CCF" and fc.event_short(50) == "50-yr" and fc.event_years("200CCF") == 200
      and fc.is_ccf_event("200CCF") and not fc.is_ccf_event(200), "names / years / is_ccf_event")
check(fc.is_ccf_base_pair(100, "100CCF") and not fc.is_ccf_base_pair(200, "100CCF"), "is_ccf_base_pair")
check(fc.ccf_check_phrase() == "its base run; the 100-year CCF for the 200-year CCF", f"ccf_check_phrase: {fc.ccf_check_phrase()}")
check(fc.TAG_LADDER == ["< 2-year ARI", "2-5 year ARI", "5-10 year ARI", "10-20 year ARI", "20-50 year ARI",
                        "50-100 year ARI", "100-200 year ARI", "> 200-year ARI", "100-year CCF - 200-year CCF",
                        "> 200-year CCF"], "tag ladder")
check(fc.ladder_classes() == fc.STANDARD_ARI_CLASSES and len(fc.ladder_classes("ccf")) == 10, "ladder_classes")
check(fc.ALL_ARI_CLASSES[-3:] == ["200-year ARI - 100-year CCF", "100-year CCF - 200-year CCF", "> 200-year CCF"],
      "the three CCF bands")
for name, want in (("Q100CCF.res11", "100CCF"), ("Q200_CCF", "200CCF"), ("Q50CCF", None), ("Q100noCCF", 100),
                   ("Future200R2", 200), ("Q20_200yrBoundary", 20), ("Q2R5", 2), ("Event100_2", 100),
                   ("Q5", 5), ("model", None), (r"C:\x\Q10.res11", 10)):
    check(fc.guess_event_from_name(name) == want, f"guess_event_from_name({name!r}) == {want!r}")
check([fc.guess_event_from_name(q) for q, _ in STD_Q + CCF_Q] == list(fc.ALL_EVENTS), "guess names of the test files")
# resolvable bands / top band
check(fc.top_band_label([2, 5, 100]) == "100-200 year ARI" and fc.top_band_label(list(fc.ARI_EVENTS)) == "> 200-year ARI"
      and fc.top_band_label(list(fc.ARI_EVENTS) + ["100CCF"]) == "100-year CCF - 200-year CCF"
      and fc.top_band_label(list(fc.ALL_EVENTS)) == "> 200-year CCF" and fc.top_band_label([]) is None,
      "top_band_label on both scales")
check(fc.top_band_index(list(fc.ALL_EVENTS)) == 9 and fc.top_band_index([2]) == 1, "top_band_index")
check(fc.resolvable_bands(list(fc.ARI_EVENTS)) == [True] * 8, "standard events resolve all eight bands")
check(fc.resolvable_bands([5, 10, 20, 50, 100, 200]) == [False] * 2 + [True] * 6, "no 2-year -> bands 0 and 1 blank")
check(fc.resolvable_bands(list(fc.ALL_EVENTS)) == [True] * 10, "all events resolve all ten bands")
check(fc.resolvable_bands(list(fc.ARI_EVENTS) + ["200CCF"]) == [True] * 7 + [False, False, True],
      "200CCF without 100CCF: bands 7 and 8 need the missing event, top band reported")
check(fc.resolvable_bands(list(fc.ARI_EVENTS) + ["100CCF"]) == [True] * 9 + [False], "100CCF largest: top band is band 8")
check(fc.band_bounds(0) == (None, 2) and fc.band_bounds(7) == (200, None) and fc.band_bounds(7, "ccf") == (200, "100CCF")
      and fc.band_bounds(9, "ccf") == ("200CCF", None), "band_bounds")
check(fc.unmapped_events([2, 5, 10, 20, 50, 100, 200, "100CCF", "200CCF"]) == []
      and fc.unmapped_events([2, 50, "200CCF"]) == [5, 10, 20, 100, 200, "100CCF"]
      and fc.unmapped_events([fc.band_for_event(10), fc.band_for_event(50)]) == [20] and fc.unmapped_events([]) == [],
      "unmapped_events (ids or labels)")
check(fc.class_index("< 2-year ARI") == 0 and fc.class_index("> 200-year ARI") == 7
      and fc.class_index("200-year ARI - 100-year CCF") == 7 and fc.class_index("> 200-year CCF") == 9
      and fc.class_index(fc.INDETERMINATE_LABEL) is None, "class_index")
check(fc.capacity_meets("100-200 year ARI", 100) is True and fc.capacity_meets("100-200 year ARI", 200) is False
      and fc.capacity_meets("200-year ARI - 100-year CCF", 200) is True
      and fc.capacity_meets("100-year CCF - 200-year CCF", "100CCF") is True
      and fc.capacity_meets("100-year CCF - 200-year CCF", "200CCF") is False
      and fc.capacity_meets("> 200-year CCF", "200CCF") is True
      and fc.capacity_meets(fc.NO_DATA_LABEL, 100) is None, "capacity_meets")
check(fc.INDETERMINATE_LABEL == "Indeterminate" and fc.NO_DATA_LABEL == "No bank data"
      and fc.OUTSIDE_EXTENT_LABEL == "Outside model extent", "label strings")

# ── 3. synthetic ladder cases ────────────────────────────────────────────────
print("3. synthetic ladder cases")
CH = [0.0, 100.0]


def fake_reader(levels, none_ids=()):
    def read(fd, reach, quantity, ti):
        if fd["id"] in none_ids:
            return None
        return pd.DataFrame({"chainage": CH, quantity: [levels[fd["id"]]] * 2})
    return read


def fake_markers(banks, xs_ch=None):
    xs_ch = list(xs_ch) if xs_ch else CH

    def get(xfd, reach, target):
        ch = xs_ch if target is None else list(target)
        n = len(ch)
        return {"chainages": ch, "bed": [0.0] * n, "left_bank": [banks[0]] * n, "right_bank": [banks[1]] * n}
    return get


def run(events_levels, banks, subdiv=1, none_ids=(), xs_ch=None, as_label=True):
    """events_levels: [(event, wl)] -> (result, summary).  Bank levels are constant."""
    levels = {i: wl for i, (_, wl) in enumerate(events_levels)}
    files = [{("label" if as_label else "event"): (fc.band_for_event(ev) if as_label else ev),
              "file_dict": {"id": i, "metadata": {"n_timesteps": 1}}} for i, (ev, _) in enumerate(events_levels)]
    r = fc.classify_overtopping("R", files, {}, "Water Level", fake_reader(levels, none_ids), fake_markers(banks, xs_ch),
                                subdivisions=subdiv, time_index=0)
    return r, (fc.summarise_capacity(r) if r else None)


def cls(r, i=0):
    s = r["segments"]
    return s["left_class"].iloc[i], s["right_class"].iloc[i], s["min_class"].iloc[i]


FULL = list(zip(fc.ALL_EVENTS, [1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0, 8.0, 9.0]))
for bank, want in ((6.5, "100-200 year ARI"), (7.5, "200-year ARI - 100-year CCF"),
                   (8.5, "100-year CCF - 200-year CCF"), (9.5, "> 200-year CCF"), (0.5, "< 2-year ARI"),
                   (1.0, "< 2-year ARI"), (1.5, "2-5 year ARI"), (5.5, "50-100 year ARI")):
    r, _ = run(FULL, (bank, 99.0))
    check(cls(r)[0] == want, f"full ladder, bank {bank}: {cls(r)[0]!r} == {want!r}")
r, s = run(FULL, (7.5, 9.5))
check(r["scale"] == "ccf" and fc.coverage(r)["scale"] == "ccf", "scale detected as ccf")
check(list(s["ARI Class"]) == fc.ALL_ARI_CLASSES + ["Total"], "summary rows = 10 CCF classes + Total")
row = lambda cl: s[s["ARI Class"] == cl].iloc[0]  # noqa: E731
check(abs(row("200-year ARI - 100-year CCF")["LB %"] - 100) < 1e-9 and abs(row("> 200-year CCF")["RB %"] - 100) < 1e-9
      and abs(row("Total")["MB %"] - 100) < 1e-9 and not s.drop(columns="ARI Class").iloc[:10].isna().any().any(),
      "summary lengths and percentages; no blank cell with the full ladder")
check(fc.coverage(r)["complete"] and fc.coverage(r)["n_resolved"] == 10 and fc.coverage(r)["top_band"] == "> 200-year CCF"
      and fc.coverage(r)["has_ceiling"] and fc.coverage(r)["missing_events"] == [], "coverage: full ladder")

# the same by event id instead of label, and with the old tag of the 200-year file
r2, _ = run(FULL, (7.5, 9.5), as_label=False)
check(r2["segments"].equals(r["segments"]) and r2["ari_labels"] == r["ari_labels"], "files mapped by 'event' key = by 'label'")
OLD = [(("200-year ARI - 100-year CCF" if ev == 200 else fc.band_for_event(ev)), wl) for ev, wl in FULL]
files = [{"label": l, "file_dict": {"id": i, "metadata": {"n_timesteps": 1}}} for i, (l, _) in enumerate(OLD)]
r3 = fc.classify_overtopping("R", files, {}, "Water Level", fake_reader({i: w for i, (_, w) in enumerate(OLD)}),
                             fake_markers((7.5, 9.5)), subdivisions=1, time_index=0)
check(r3["segments"].equals(r["segments"]) and "wl::> 200-year ARI" in r3["segments"].columns,
      "old CCF-scale tag of the 200-year file is normalised to its canonical tag")
# input order does not matter
rs = fc.classify_overtopping("R", list(reversed(files)), {}, "Water Level",
                             fake_reader({i: w for i, (_, w) in enumerate(OLD)}), fake_markers((7.5, 9.5)),
                             subdivisions=1, time_index=0)
check(rs["ari_labels"] == r["ari_labels"], "files are taken in ladder order whatever the input order")

try:
    run([(5, 1.0), (5, 2.0)], (1.0, 1.0))
    check(False, "a design event mapped twice raises")
except ValueError as e:
    check("more than one file" in str(e), f"a design event mapped twice raises ValueError: {e}")
try:
    fc.classify_overtopping("R", [{"label": "17-year", "file_dict": {}}], {}, "WL", None, None)
    check(False, "unknown label raises")
except ValueError as e:
    check("17-year" in str(e), "unknown label raises ValueError")

# only the 100-yr CCF run (200-yr CCF unmapped): the 100-yr CCF is the largest event, so its open
# top band keeps its standard label, like "100-200 year ARI" when the 200-year is missing
ONLY100 = FULL[:8]
r, s = run(ONLY100, (7.5, 8.5))
check(cls(r)[:2] == ("200-year ARI - 100-year CCF", "100-year CCF - 200-year CCF"),
      f"only 100CCF: {cls(r)[:2]}")
check(list(s["ARI Class"]) == fc.ALL_ARI_CLASSES + ["Total"] and np.isnan(s.iloc[9]["LB Length (km)"]),
      "only 100CCF: ten rows, '> 200-year CCF' blank (not measurable)")
check(fc.coverage(r)["top_band"] == "100-year CCF - 200-year CCF" and not fc.coverage(r)["has_ceiling"]
      and fc.coverage(r)["missing_events"] == ["200CCF"] and fc.coverage(r)["unresolved"] == ["> 200-year CCF"],
      "coverage: 200CCF missing")

# 200-yr CCF without the 100-yr CCF: a bank between the 200 and the 200CCF level is Indeterminate
NO100 = FULL[:7] + FULL[8:]
r, s = run(NO100, (7.5, 9.5))
check(cls(r)[:2] == (fc.INDETERMINATE_LABEL, "> 200-year CCF"), f"no 100CCF: {cls(r)[:2]}")
check(fc.INDETERMINATE_LABEL in list(s["ARI Class"]) and s.loc[s["ARI Class"] == fc.INDETERMINATE_LABEL, "LB %"].iloc[0] == 100.0
      and np.isnan(s.loc[s["ARI Class"] == "200-year ARI - 100-year CCF", "LB %"].iloc[0])
      and np.isnan(s.loc[s["ARI Class"] == "100-year CCF - 200-year CCF", "LB %"].iloc[0])
      and abs(s.iloc[-1]["LB %"] - 100) < 1e-9 and s["ARI Class"].iloc[-1] == "Total",
      "no 100CCF: Indeterminate row carries the length, the two bands it spans are blank, Total reconciles")
check(fc.unmapped_events(r["ari_labels"]) == ["100CCF"], "no 100CCF: unmapped_events -> ['100CCF']")

# CCF events on the standard events with a missing 200-year: gap -> Indeterminate
r, s = run([e for e in FULL if e[0] != 200], (6.5, 7.5))   # the 100-year run does not top 6.5, the 100CCF does
check(cls(r)[0] == fc.INDETERMINATE_LABEL, f"no 200-year: bank between 100 and 100CCF is Indeterminate: {cls(r)[0]}")

# only CCF files readable / mapped: classification still runs (CCF events are ordinary events)
r, s = run([("100CCF", 8.0), ("200CCF", 9.0)], (7.5, 99.0))
check(r is not None and cls(r)[0] == fc.INDETERMINATE_LABEL and cls(r)[1] == "> 200-year CCF",
      f"CCF events alone: no floor, so a bank they top is Indeterminate ({cls(r)[0]}), none -> top band ({cls(r)[1]})")
check(fc.coverage(r)["resolved"] == ["100-year CCF - 200-year CCF", "> 200-year CCF"]
      and fc.coverage(r)["has_floor"] is False, "coverage with CCF only")

# standard scale: unchanged label for the open top band
r, s = run([(2, 1.0), (100, 6.0), (200, 7.0)], (6.5, 7.5))
check(r["scale"] == "standard" and list(s["ARI Class"]) == fc.STANDARD_ARI_CLASSES + ["Total"]
      and cls(r)[1] == "> 200-year ARI", "standard scale: eight rows, top band '> 200-year ARI'")

print("3b. non-monotonic CCF peaks (real data has Q100CCF/Q200CCF below Q200)")
# 100CCF 6.8 < 200 7.0 < 200CCF 7.2
INV = [(100, 6.0), (200, 7.0), ("100CCF", 6.8), ("200CCF", 7.2)]
for bank, want in ((6.9, "100-200 year ARI"),               # the 200-year run tops it first
                   (7.1, "100-year CCF - 200-year CCF"),    # only the 200-year CCF tops it, prev = 100CCF
                   (7.5, "> 200-year CCF")):
    r, _ = run(INV, (bank, 99.0))
    check(cls(r)[0] == want, f"100CCF < 200 at bank {bank}: {cls(r)[0]!r} == {want!r}")
r, _ = run(INV, (6.9, 6.9))
inv = fc.ccf_level_inversions(r)
check([(i["event"], i["below"], i["n_inverted"]) for i in inv] == [("100-year CCF", "200-year", 1), ("200-year CCF", None, 0)]
      and inv[0]["event_id"] == "100CCF" and inv[0]["below_id"] == 200, f"ccf_level_inversions: {inv}")
check(abs(inv[0]["max_drop_m"] - 0.2) < 1e-9 and inv[0]["length_m"] == 100.0 and inv[0]["n_segments"] == 1,
      "inversion size and length")
cc = fc.ccf_consistency_report(r)
check(cc["clean"] and cc["inversions"] == [] and cc["below_200"] is not None and cc["below_200"]["from"] == 200
      and cc["below_200"]["to"] == "100CCF", "100CCF below the 200-year run is informational only (ccf report stays clean)")
check(fc.monotonicity_report(r)["clean"], "standard events consistent")
check(fc.ccf_level_inversions(run([(100, 6.0), (200, 7.0)], (6.5, 7.5))[0]) == [], "no inversion report on the standard scale")
# 200CCF below the 200-year run although above the 100CCF run
INV2 = [(100, 6.0), (200, 7.0), ("100CCF", 6.5), ("200CCF", 6.8)]
r, _ = run(INV2, (9.0, 9.0))
inv2 = fc.ccf_level_inversions(r)
check([(i["event"], i["below"], i["n_inverted"]) for i in inv2] == [("100-year CCF", "200-year", 1), ("200-year CCF", "200-year", 1)],
      f"200CCF below the 200-year run is reported: {inv2}")
check(cls(r)[0] == "> 200-year CCF", "inverted CCF runs never overstate capacity: nothing tops the bank -> top band")
cc = fc.ccf_consistency_report(r)
check(not cc["clean"] and [(i["from"], i["to"]) for i in cc["inversions"]] == [(200, "200CCF")] and cc["below_200"], f"ccf report: {cc}")
# a CCF run below its own base, and identical runs
r, _ = run([(100, 6.0), (200, 7.0), ("100CCF", 5.0), ("200CCF", 7.0)], (9.0, 9.0))
cc = fc.ccf_consistency_report(r)
check([(i["from"], i["to"]) for i in cc["inversions"]] == [(100, "100CCF")] and (200, "200CCF") in cc["identical"]
      and not cc["clean"], f"CCF below its base / identical to its base flagged: {cc['inversions']}, {cc['identical']}")
r, _ = run([(2, 1.0), (5, 3.0), (10, 2.0), (20, 4.0)], (9.0, 9.0))
mono = fc.monotonicity_report(r)
check(not mono["clean"] and mono["inversions"][0]["from"] == 5 and mono["inversions"][0]["to"] == 10
      and abs(mono["inversions"][0]["max_drop_m"] - 1.0) < 1e-9, "monotonicity_report on the standard events")
# envelope: bank 2.5, 5-year level 3 tops it, the 10-year level (2) does not -> first crossing is the 5-year event
check(cls(run([(2, 1.0), (5, 3.0), (10, 2.0), (20, 4.0)], (2.5, 99))[0])[0] == "2-5 year ARI", "first crossing governs")

print("3c. partial mappings, missing bank data, outside extent, unreadable events")
r, s = run([(2, 1.0), (5, 2.0), (20, 4.0), (200, 7.0)], (3.0, 1.5))
check(cls(r)[:2] == (fc.INDETERMINATE_LABEL, "2-5 year ARI"), f"gap 5..20: left Indeterminate, right adjacent: {cls(r)[:2]}")
check(fc.coverage(r)["unresolved"] == ["5-10 year ARI", "10-20 year ARI", "20-50 year ARI", "50-100 year ARI",
                                       "100-200 year ARI"], "coverage lists the bands the gap leaves unresolved")
check(list(s["ARI Class"])[8:10] == [fc.INDETERMINATE_LABEL, "Total"] and np.isnan(s.iloc[2]["LB Length (km)"]),
      "Indeterminate row sits after the eight bands; unresolved bands are NaN, not 0")
r, s = run([(5, 2.0), (10, 3.0), (200, 7.0)], (2.5, 1.0))
check(cls(r)[:2] == ("5-10 year ARI", fc.INDETERMINATE_LABEL),
      f"no 2-year run: a bank the smallest mapped event tops is Indeterminate (never widened up): {cls(r)[:2]}")
# missing bank data
r, s = run(FULL, (np.nan, 6.5))
check(cls(r) == (fc.NO_DATA_LABEL, "100-200 year ARI", "100-200 year ARI"), f"left bank missing: {cls(r)}")
check(fc.NO_DATA_LABEL in list(s["ARI Class"]) and s.loc[s["ARI Class"] == fc.NO_DATA_LABEL, "LB %"].iloc[0] == 100.0
      and s.loc[s["ARI Class"] == fc.NO_DATA_LABEL, "RB %"].iloc[0] == 0.0
      and list(s["ARI Class"])[-2:] == [fc.NO_DATA_LABEL, "Total"], "No bank data row after the bands, before the Total")
r, s = run(FULL, (np.nan, np.nan))
check(cls(r) == (fc.NO_DATA_LABEL,) * 3 and r["segments"]["min_bank_side"].iloc[0] == "", "both banks missing")
# outside the model extent: cross-sections at 0, 100, 300 but profiles only to 100
r, s = run(FULL, (6.5, 6.5), xs_ch=[0.0, 100.0, 300.0])
seg = r["segments"]
check(list(seg["min_class"]) == ["100-200 year ARI", fc.OUTSIDE_EXTENT_LABEL], f"outside extent segment: {list(seg['min_class'])}")
check(s["ARI Class"].iloc[-1] == fc.OUTSIDE_EXTENT_LABEL and s["ARI Class"].iloc[-2] == "Total"
      and abs(s.iloc[-2]["LB Length (km)"] - 0.1) < 1e-9 and abs(s.iloc[-2]["LB %"] - 100) < 1e-9
      and abs(s.iloc[-1]["LB Length (km)"] - 0.2) < 1e-9 and np.isnan(s.iloc[-1]["LB %"]),
      "outside length listed after the Total, left out of Total and percentages")
check(abs(fc.outside_extent_km(r) - 0.2) < 1e-9, "outside_extent_km")
r, _ = run(FULL, (6.5, 6.5), xs_ch=[200.0, 300.0])
check(r is None, "every segment outside the profiles -> None")
# unreadable event
r, s = run(FULL, (7.5, 7.5), none_ids=(7,))     # the 100CCF file unreadable
check(r["failed_labels"] == ["100-year CCF - 200-year CCF"] and "100-year CCF - 200-year CCF" not in r["ari_labels"]
      and cls(r)[0] == fc.INDETERMINATE_LABEL and fc.coverage(r)["failed"] == r["failed_labels"] and r["scale"] == "ccf",
      f"unreadable 100CCF file reported in failed_labels; bank above 200 is Indeterminate ({cls(r)[0]})")
r, _ = run(FULL, (7.5, 7.5), none_ids=tuple(range(9)))
check(r is None, "no readable file -> None")
r, _ = run([], (1.0, 1.0))
check(r is None, "no files -> None")

print("3d. points_ari_wl on the ladder")
r, _ = run(FULL, (6.5, 6.5))
w = fc.points_ari_wl(r)
check(list(w.columns) == fc.TAG_LADDER, "ten band columns on the CCF scale")
check(list(w.iloc[0]) == [1.0, 1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0, 8.0, 9.0],
      f"each column holds its event's level (first = extrapolated floor): {list(w.iloc[0])}")
r, _ = run([(2, 1.0), (10, 3.0), ("200CCF", 9.0)], (6.5, 6.5))
w = fc.points_ari_wl(r)
check(w.iloc[0]["> 200-year CCF"] == 9.0 and w.iloc[0]["5-10 year ARI"] == 2.0 and w.iloc[0]["10-20 year ARI"] == 3.0
      and 3.0 < w.iloc[0]["100-year CCF - 200-year CCF"] < 9.0, "unmapped events are interpolated along the ladder")
r, _ = run([(2, 1.0), (200, 7.0)], (6.5, 6.5))
check(list(fc.points_ari_wl(r).columns) == fc.STANDARD_ARI_CLASSES, "standard scale: eight band columns")

# ── 4. shapefile / batch export ──────────────────────────────────────────────
print("4a. batch export robustness (synthetic reaches)")
real_coords = fc.get_reach_coordinates
fc.get_reach_coordinates = lambda fd, reach: pd.DataFrame({"chainage": [0.0, 40.0], "x": [0.0, 40.0], "y": [0.0, 0.0]})
syn_files = [{"label": fc.band_for_event(ev), "file_dict": {"id": i, "metadata": {"n_timesteps": 1}}}
             for i, (ev, _) in enumerate(FULL)]
syn_reader = fake_reader({i: w for i, (_, w) in enumerate(FULL)})
syn_marks = fake_markers((7.5, 8.5))
d1 = tempfile.mkdtemp(prefix="fc_syn_", dir=os.path.join(rt.HERE, "out"))


def syn_export(reach_names, **kw):
    return fc.batch_export_shapefiles(reach_names, syn_files, {}, "Water Level", syn_reader, syn_marks, d1,
                                      subdivisions=2, time_index=0, **kw)


rep = syn_export(["Sg A", "Sg.A", "sg a"], epsg=3375)
check(list(rep["log"]["File"]) == ["Sg_A", "Sg_A_2", "sg_a_3"], f"clashing names get suffixes: {list(rep['log']['File'])}")
check(len(os.listdir(os.path.join(d1, "per_reach"))) == 3 * 5, "3 distinct per-reach shapefiles")
check("1 segment(s), 50.0 m, lie outside the reach geometry" in rep["log"]["Message"].iloc[0],
      f"dropped segment reported: {rep['log']['Message'].iloc[0]!r}")
check(os.path.exists(os.path.join(d1, "all_reaches_capacity_min.prj")), ".prj written with EPSG 3375")
rep = syn_export(["Sg A"])
check(not os.path.exists(os.path.join(d1, "all_reaches_capacity_min.prj"))
      and not os.path.exists(os.path.join(d1, "per_reach", "Sg_A_capacity_min.prj")),
      "re-export without EPSG removes the stale .prj")
rep = syn_export(["Sg A"], epsg=29873)
check(rep["warnings"] and "29873" in rep["warnings"][0], "unsupported EPSG reported as a warning")
check(fc.epsg_supported(3375) and fc.epsg_supported("4326") and not fc.epsg_supported(29873) and not fc.epsg_supported("x"),
      "epsg_supported")
dup = fc.batch_export_shapefiles(["Sg A"], syn_files + [syn_files[0]], {}, "Water Level", syn_reader, syn_marks, d1,
                                 subdivisions=2, time_index=0)
check(dup["ok"] == [] and "more than one file" in dup["log"]["Message"].iloc[0] and dup["log"]["Status"].iloc[0] == "Error",
      "a bad mapping is logged per reach, not raised")

k32 = ctypes.windll.kernel32
k32.CreateFileW.restype = ctypes.c_void_p
lock = k32.CreateFileW(os.path.join(d1, "all_reaches_capacity_min.dbf"), 0x80000000, 0, None, 3, 0x80, None)
log_lock = k32.CreateFileW(os.path.join(d1, "shapefile_batch_log.csv"), 0x80000000, 0, None, 3, 0x80, None)
try:
    shp_before = open(os.path.join(d1, "all_reaches_capacity_min.shp"), "rb").read()
    rep = syn_export(["Sg A", "Sg B"])
    check(len(rep["errors"]) == 2 and "merged min layer" in rep["errors"][0] and rep["log_path"] is None,
          f"locked merged layer + log reported, not raised: {rep['errors']}")
    check(rep["ok"] == ["Sg A", "Sg B"], "per-reach files still written while merged layer is locked")
    check(open(os.path.join(d1, "all_reaches_capacity_min.shp"), "rb").read() == shp_before,
          "locked layer left untouched (no half-replaced .shp)")
finally:
    k32.CloseHandle(ctypes.c_void_p(lock))
    k32.CloseHandle(ctypes.c_void_p(log_lock))
fc.get_reach_coordinates = real_coords

print("4b. batch shapefile export (real data, all nine events, all reaches, 3 banks)")
out = tempfile.mkdtemp(prefix="fc_batch_", dir=os.path.join(rt.HERE, "out"))
calls = []
ari_files = files_for(ALL_Q)
rep = fc.batch_export_shapefiles(reaches, ari_files, xns, "Water Level", read_reach_profile,
                                 get_marker_levels_for_reach, out, banks=["right", "min", "left"], epsg=3375,
                                 progress=lambda i, n, r: calls.append((i, n, r)),
                                 read_all_profiles=read_all_reach_profiles)
print(rep["log"].to_string())
check(calls == [(i, len(reaches), r) for i, r in enumerate(reaches, 1)], "progress called once per reach in order")
check(set(rep["merged"]) == {"min", "left", "right"} and rep["ok"], "merged layer per bank")
check(os.path.isdir(os.path.join(out, "per_reach")) and os.path.exists(rep["log_path"])
      and len(pd.read_csv(rep["log_path"])) == len(reaches), "per_reach folder and shapefile_batch_log.csv")

import shapefile  # noqa: E402  (pyshp, an independent reader)
per = os.path.join(out, "per_reach")


def read_shp(path):
    with shapefile.Reader(path) as rd:
        return rd.shapeType, [f[0] for f in rd.fields[1:]], rd.records(), rd.shapes(), rd.bbox


allowed = set(fc.ALL_ARI_CLASSES) | {fc.INDETERMINATE_LABEL, fc.NO_DATA_LABEL, fc.OUTSIDE_EXTENT_LABEL}
for bank in ("min", "left", "right"):
    stype, fields, recs, shapes, bbox = read_shp(os.path.join(out, f"all_reaches_capacity_{bank}"))
    parts = [read_shp(os.path.join(per, f"{fc.safe_name(r)}_capacity_{bank}")) for r in rep["ok"]]
    check(len(recs) == len(shapes) == sum(len(p[2]) for p in parts) and recs,
          f"{bank}: merged features {len(recs)} == sum of per-reach {sum(len(p[2]) for p in parts)}")
    check(sorted({r["REACH"] for r in recs}) == sorted(rep["ok"]), f"{bank}: REACH field covers all exported reaches")
    check(stype == shapefile.POLYLINE and all(len(s_.points) >= 2 for s_ in shapes), f"{bank}: PolyLine, >=2 vertices")
    check(fields == [f[0] for f in fc.SHAPEFILE_FIELDS], f"{bank}: field names")
    check({r["ARI_CLASS"] for r in recs} <= allowed,
          f"{bank}: ARI_CLASS on the ladder: {sorted({r['ARI_CLASS'] for r in recs} - set(fc.ALL_ARI_CLASSES))} extra")
    check({r["BANK"] for r in recs} == {bank.upper()}, f"{bank}: BANK field")
    lo = [min(p[4][0] for p in parts), min(p[4][1] for p in parts), max(p[4][2] for p in parts),
          max(p[4][3] for p in parts)]
    check(np.allclose(bbox, lo), f"{bank}: merged bbox = union of per-reach bboxes")
    with open(os.path.join(out, f"all_reaches_capacity_{bank}.prj")) as f:
        check("GDM_2000_RSO_West_Malaysia" in f.read(), f"{bank}: .prj is GDM2000 RSO (EPSG 3375)")
check({r["NAME"] for r in read_shp(os.path.join(out, "all_reaches_capacity_min"))[2]} & set(fc.ALL_ARI_CLASSES[7:]),
      "CCF-ladder bands reach the shapefile")
ex = rep["ok"][1]
single = fc.segments_to_shapefile_bytes(
    fc.classify_overtopping(ex, ari_files, xns, "Water Level", read_reach_profile, get_marker_levels_for_reach,
                            read_all_profiles=read_all_reach_profiles),
    fc.get_reach_coordinates(fds["Q2"], ex), bank="min", epsg=3375)
with open(os.path.join(per, f"{fc.safe_name(ex)}_capacity_min.shp"), "rb") as f:
    check(f.read() == single["shp"], f"per-reach batch .shp == single-reach export bytes ({ex})")
check(fc.shapefile_zip_bytes(single, "x")[:2] == b"PK", "shapefile_zip_bytes")

print("\nRESULT:", "ALL PASSED" if not FAILS else f"{len(FAILS)} FAILED: {FAILS}")
sys.exit(1 if FAILS else 0)
