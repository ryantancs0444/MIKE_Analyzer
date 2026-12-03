"""
utils/flow_capacity.py
======================

River-flow-capacity ("overtopping") analysis for the MIKE Results Analyzer.

Given a set of MIKE 1D result files — one per design event (return period) —
plus an .xns11 cross-section file for bank levels, this module determines, for
every short segment along a reach, the *lowest* design event at which the peak
water level first overtops each bank.  It then summarises the result into a
table shaped exactly like the standard "River Flow Capacity" deliverable
(length, % of total length, cumulative %, split by left and right bank), and can
export the classified segments as a GIS line shapefile.

Method (as specified by the user)
---------------------------------
1. Bank level source : marker 1 (left) and marker 3 (right) from the .xns11.
2. Segment rule      : the gap between consecutive cross-sections is divided
                       into 5 equal sub-segments; overtopping is evaluated at
                       each sub-segment (using its midpoint chainage).
3. Event mapping     : the user maps each result file to the DESIGN EVENT it
                       models ("10-year", "100-year CCF", …); the capacity band
                       is derived from the events, never typed.

A segment's capacity band is closed by the first design event, from most to
least frequent, whose water level reaches the bank crest (``wl >= bank``): if
the 2-year level already reaches it the segment is "< 2-year ARI", an
open-ended band that says nothing about smaller floods.  If no mapped event
reaches it, the segment falls in the open-ended top band ("> 200-year ARI"
when the 200-year is the largest event mapped).

Climate-change (CCF) runs of the 100- and 200-year events are ordinary bounding
events that continue the ladder above the 200-year event:

    2 < 5 < 10 < 20 < 50 < 100 < 200 < 100-year CCF < 200-year CCF

When any CCF event is mapped the report switches to the ten-band CCF scale,
whose bands replace "> 200-year ARI" with "200-year ARI - 100-year CCF",
"100-year CCF - 200-year CCF" and "> 200-year CCF".  With no CCF event mapped
the output is the standard eight-band scale, identical to the Streamlit
edition of this tool (utils/flow_capacity.py there treats CCF runs as bounding
no band; this module is that engine with the ladder extended).

This module is deliberately self-contained (only numpy / pandas plus the
two reader functions passed in) so it can be dropped in without touching
utils/__init__.py.
"""

from __future__ import annotations
from dataclasses import dataclass

import numpy as np
import pandas as pd


# ──────────────────────────────────────────────────────────────────────────────
#  ARI ordering helpers
# ──────────────────────────────────────────────────────────────────────────────

# Canonical ordered list of ARI class labels used in the standard table.
STANDARD_ARI_CLASSES = [
    "< 2-year ARI",
    "2-5 year ARI",
    "5-10 year ARI",
    "10-20 year ARI",
    "20-50 year ARI",
    "50-100 year ARI",
    "100-200 year ARI",
    "> 200-year ARI",
]

#: The ten bands of the CCF scale: the standard ones up to "100-200 year ARI",
#: then the three bands the CCF events add.  The open-ended "> 200-year ARI" of
#: the standard scale takes the place of "200-year ARI - 100-year CCF" when no
#: CCF event is mapped.
ALL_ARI_CLASSES = STANDARD_ARI_CLASSES[:-1] + [
    "200-year ARI - 100-year CCF",
    "100-year CCF - 200-year CCF",
    "> 200-year CCF",
]

SCALE_STANDARD = "standard"
SCALE_CCF = "ccf"


# ──────────────────────────────────────────────────────────────────────────────
#  Design events — the registry
# ──────────────────────────────────────────────────────────────────────────────
#
#  A result file represents a single DESIGN EVENT (the 2-year flood, the 5-year
#  flood, …).  The reported classes are CAPACITY BANDS — intervals between
#  consecutive design events.  The two are offset by one, which is the single
#  most error-prone part of setting up this analysis:
#
#     the 10-year result file  →  band "10-20 year ARI"
#     a bank first overtopped by the 10-year event has capacity 5-10 years
#
#  Selecting the event (not the band) in the UI removes that off-by-one entirely:
#  the band is derived here instead of being typed by the user.
#
#  DESIGN_EVENTS is the single place that knows which events exist; every other
#  event constant and helper below is derived from it.  Every event bounds the
#  capacity bands: the nine events form one ladder, and the event of rank i
#  closes band i of ALL_ARI_CLASSES.  A climate-change (CCF) run is a standard
#  event re-run with the climate-change factor applied; it sits above the
#  200-year event on the ladder (100-year CCF, then 200-year CCF), so with a CCF
#  event mapped the scale gains the bands between them.
#
#  To add an event, add one DesignEvent (and any LevelCheck it needs) and extend
#  the band lists.  _validate_registry() refuses an inconsistent registry at
#  import time.
#
#  Event ids are ints (standard events) and strings (CCF runs), so never sort a
#  mix of them directly — use event_rank.


@dataclass(frozen=True)
class DesignEvent:
    """One design event a result file can be mapped to.

    id          : the id used everywhere else — the return period for a
                  standard event (2, 5, …, 200), a string for a CCF run
                  ("100CCF").
    years       : return period in years (a CCF run's is its base event's).
    name, short : display names — "100-year" / "100-yr", "100-year CCF" /
                  "100-yr CCF".
    tag         : the label a mapped file carries internally; its levels are
                  the column ``wl::<tag>``.  It is the band ABOVE the event on
                  the ladder (the 200-year keeps the standard scale's
                  "> 200-year ARI").
    closes      : the band a bank falls in when this event is the first to top
                  it — what the event selector shows.
    bounds_band : always True — every event bounds the capacity bands.  Kept so
                  code written for the Streamlit edition (where CCF runs bound
                  none) keeps working.
    column      : the segment-detail CSV column for the event's water level.
    scenario    : "base", or "CCF" for a climate-change run.
    base        : for a CCF run, the id of the standard event it uplifts.
    """

    id: object
    years: int
    name: str
    short: str
    tag: str
    closes: str
    bounds_band: bool
    column: str
    scenario: str = "base"
    base: object = None


def _standard_event(index: int, years: int) -> DesignEvent:
    """The standard event closing band *index* and opening band *index* + 1."""
    return DesignEvent(id=years, years=years, name=f"{years}-year",
                       short=f"{years}-yr", tag=STANDARD_ARI_CLASSES[index + 1],
                       closes=STANDARD_ARI_CLASSES[index], bounds_band=True,
                       column=f"{years}ARI")


def _ccf_event(base: int, index: int) -> DesignEvent:
    """The climate-change run of the standard event *base*, rung *index* of the
    ladder: it closes band *index* and opens band *index* + 1 of
    :data:`ALL_ARI_CLASSES`."""
    return DesignEvent(id=f"{base}CCF", years=base, name=f"{base}-year CCF",
                       short=f"{base}-yr CCF", tag=ALL_ARI_CLASSES[index + 1],
                       closes=ALL_ARI_CLASSES[index], bounds_band=True,
                       column=f"{base}ARI_CCF", scenario="CCF", base=base)


#: Every design event, frequent → rare; this order is the event rank.
DESIGN_EVENTS: tuple = (
    tuple(_standard_event(i, y) for i, y in enumerate((2, 5, 10, 20, 50, 100, 200)))
    + (_ccf_event(100, 7), _ccf_event(200, 8))
)


@dataclass(frozen=True)
class LevelCheck:
    """Two runs compared by :func:`ccf_consistency_report`: *upper* should
    never come out below *lower*.

    A drop, or levels identical everywhere, makes *upper* suspect and counts
    against ``clean`` — unless *informational*, when a drop is only reported
    (identical levels are still flagged: the same run is mapped twice).
    """

    lower: object
    upper: object
    informational: bool = False


#: The checks on the climate-change runs: each CCF run against its own base
#: run, the 200-year CCF against the 100-year CCF, and — for information only —
#: the 100-year CCF against the 200-year run: it is the next rung above it on
#: the ladder, but a climate uplift smaller than the 100- to 200-year step
#: leaves it lower.  Where it does, a bank the 200-year run overtops is
#: classified by the 200-year run (the first crossing wins), so the capacity
#: is never overstated; :func:`ccf_level_inversions` measures that length.
LEVEL_CHECKS: tuple = (
    LevelCheck(100, "100CCF"),
    LevelCheck(200, "200CCF"),
    LevelCheck("100CCF", "200CCF"),
    LevelCheck(200, "100CCF", informational=True),
)

#: id → DesignEvent
EVENTS: dict = {e.id: e for e in DESIGN_EVENTS}

#: The seven standard design events (the eight-band scale).
ARI_EVENTS: tuple = tuple(e.id for e in DESIGN_EVENTS if e.scenario == "base")

#: The climate-change events, frequent → rare.
CCF_EVENTS: tuple = tuple(e.id for e in DESIGN_EVENTS if e.scenario == "CCF")

#: Every design event, frequent → rare (the CCF runs after the 200-year).
ALL_EVENTS: tuple = tuple(e.id for e in DESIGN_EVENTS)

#: event → the label a file for that event is tagged with, and its inverse.
EVENT_TO_BAND: dict = {e.id: e.tag for e in DESIGN_EVENTS}
BAND_TO_EVENT: dict = {e.tag: e.id for e in DESIGN_EVENTS}

#: Older tag of the 200-year file on the CCF scale (the band above it) — still
#: accepted wherever a file label is read.
_TAG_SYNONYMS: dict = {ALL_ARI_CLASSES[7]: 200}

#: position of each event on the ladder (the event rank)
EVENT_INDEX: dict = {e.id: i for i, e in enumerate(DESIGN_EVENTS)}

#: "< 2-year ARI" followed by every event's tag: entry i is the band label whose
#: level column holds the water level of the event ranked i - 1 (entry 0 is the
#: extrapolation below the 2-year event).  points_ari_wl's columns.
TAG_LADDER: list = [STANDARD_ARI_CLASSES[0]] + [e.tag for e in DESIGN_EVENTS]

_TAG_ORDINAL: dict = {lbl: i for i, lbl in enumerate(TAG_LADDER)}

#: band label → position on the CCF scale; the standard scale's open-ended
#: "> 200-year ARI" shares position 7 with "200-year ARI - 100-year CCF".
_CLASS_INDEX: dict = {c: i for i, c in enumerate(ALL_ARI_CLASSES)}
_CLASS_INDEX[STANDARD_ARI_CLASSES[-1]] = 7


def _validate_registry() -> None:
    """Refuse an inconsistent event registry when the module is imported."""
    ids = [e.id for e in DESIGN_EVENTS]
    tags = [e.tag for e in DESIGN_EVENTS]
    standard = [e for e in DESIGN_EVENTS if e.scenario == "base"]
    problems = []
    if len(set(ids)) != len(ids):
        problems.append("event ids are not unique")
    if len(set(tags)) != len(tags):
        problems.append("event tags are not unique")
    if len(DESIGN_EVENTS) + 1 != len(ALL_ARI_CLASSES):
        problems.append("there must be one event per band boundary")
    if len(standard) + 1 != len(STANDARD_ARI_CLASSES):
        problems.append("there must be one standard event per band boundary")
    for i, e in enumerate(DESIGN_EVENTS[:len(ALL_ARI_CLASSES) - 1]):
        above = STANDARD_ARI_CLASSES[-1] if e.id == 200 else ALL_ARI_CLASSES[i + 1]
        if (e.closes, e.tag) != (ALL_ARI_CLASSES[i], above):
            problems.append(f"{e.id}: closes/tag do not match its bands")
    if [e.years for e in standard] != sorted(e.years for e in standard):
        problems.append("standard events are not ordered by return period")
    if ids[:len(standard)] != [e.id for e in standard]:
        problems.append("CCF events must come after the standard events")
    for e in DESIGN_EVENTS:
        if e.base is not None and e.base not in ids:
            problems.append(f"{e.id}: unknown base event {e.base!r}")
    for c in LEVEL_CHECKS:
        for ev in (c.lower, c.upper):
            if ev not in ids:
                problems.append(f"level check {c}: unknown event {ev!r}")
    if sum(c.informational for c in LEVEL_CHECKS) > 1:
        problems.append("at most one informational level check is supported "
                        "(ccf_consistency_report reports it as 'below_200')")
    if problems:
        raise ValueError("Invalid design-event registry: " + "; ".join(problems))


_validate_registry()


def _event(event) -> "DesignEvent | None":
    """The registry entry for *event* — an id, or a number such as 100.0."""
    try:
        found = EVENTS.get(event)
    except TypeError:
        return None
    if found is None:
        try:
            found = EVENTS.get(int(event))
        except (TypeError, ValueError):
            found = None
    return found


def band_for_event(years) -> "str | None":
    """Label a result file for the *years*-year event is tagged with.

    *years* is a return period, or one of :data:`CCF_EVENTS`.  This is the
    internal tag — the band ABOVE the event; what the event selector shows is
    :func:`closing_band`.
    """
    ev = _event(years)
    return ev.tag if ev else None


def event_for_band(band: str) -> "int | str | None":
    """Design event whose result file carries the label *band*."""
    band = str(band)
    ev = BAND_TO_EVENT.get(band)
    return ev if ev is not None else _TAG_SYNONYMS.get(band)


def bounds_band(event) -> bool:
    """True for an event that bounds the capacity bands — every design event."""
    ev = _event(event)
    return bool(ev and ev.bounds_band)


def ccf_event_for(years) -> "str | None":
    """The climate-change run of the *years*-year event, if there is one."""
    for ev in DESIGN_EVENTS:
        if ev.scenario == "CCF" and ev.years == years:
            return ev.id
    return None


def is_ccf_event(event) -> bool:
    """True for a climate-change design event (one of :data:`CCF_EVENTS`)."""
    ev = _event(event)
    return ev is not None and ev.scenario == "CCF"


def event_years(event) -> "int | None":
    """Return period of *event* — for a CCF event, that of its base event."""
    ev = _event(event)
    if ev is not None:
        return ev.years
    try:
        return int(event)
    except (TypeError, ValueError):
        return None


def event_name(event) -> str:
    """Display name: ``100 -> "100-year"``, ``"100CCF" -> "100-year CCF"``."""
    ev = _event(event)
    return ev.name if ev else f"{event}-year"


def event_short(event) -> str:
    """Compact name: ``100 -> "100-yr"``, ``"100CCF" -> "100-yr CCF"``."""
    ev = _event(event)
    return ev.short if ev else f"{event}-yr"


def event_rank(event) -> int:
    """Position of *event* on the ladder, 2-year (0) … 200-year CCF (8)."""
    ev = _event(event)
    if ev is None:
        raise KeyError(event)
    return EVENT_INDEX[ev.id]


def closing_band(event) -> "str | None":
    """The capacity band a bank falls in when *event* is the first to top it.

    This is what the event selector shows: the 2-year event closes
    ``< 2-year ARI`` (the bank floods more often than the 2-year flood), the
    5-year ``2-5 year ARI``, … the 200-year ``100-200 year ARI``, the 100-year
    CCF ``200-year ARI - 100-year CCF`` and the 200-year CCF
    ``100-year CCF - 200-year CCF``.
    """
    ev = _event(event)
    return ev.closes if ev else None


def guess_event_from_name(name: str) -> "int | str | None":
    """Best-guess design event from a result filename, or None.

    1. Only the file stem counts (any folder and extension are dropped).
    2. Revision tags — ``R2``, ``r16``, ``Rev3``, ``v5`` — are ignored when
       they follow a digit, a separator or the start of the name, so ``Q2R5``
       is the 2-year and ``Future200R2`` the 200-year.
    3. A trailing copy number such as ``_3`` is ignored when a design event
       remains without it, so ``Future2_5`` is the 2-year.
    4. A number written straight after ``Q`` wins when exactly one such number
       is a design event (``Q20_200yrBoundary`` is the 20-year); otherwise the
       largest design-event number in the name is used (``Event100_2`` is the
       100-year).
    5. A name containing "CCF" — but not "noCCF", "woCCF", "withoutCCF" or
       "nonCCF" — is the climate-change run of that event (``Q100CCF`` ->
       ``"100CCF"``).  With no CCF event for that return period (``Q50CCF``)
       the answer is None, never the plain 50-year run.
    """
    import os
    import re
    stem = os.path.splitext(os.path.basename(str(name)))[0]
    stem = re.sub(r"(?i)(?<![a-z])(?:rev|r|v)\d+", " ", stem)

    def _events_in(text: str) -> list:
        return [int(n) for n in re.findall(r"\d+", text) if int(n) in ARI_EVENTS]

    copy_no = re.search(r"_\d+$", stem)
    if copy_no and _events_in(stem[:copy_no.start()]):
        stem = stem[:copy_no.start()]

    negated = re.sub(r"(?i)(?:no|wo|without|non)[ _-]?ccf", " ", stem)
    is_ccf = re.search(r"(?i)ccf", negated) is not None

    q_hits = {int(n) for n in re.findall(r"(?i)q(\d+)", stem)
              if int(n) in ARI_EVENTS}
    hits = _events_in(stem)
    if len(q_hits) == 1:
        years = q_hits.pop()
    elif hits:
        years = max(hits)
    else:
        return None
    if is_ccf:
        return ccf_event_for(years)
    return years


# ──────────────────────────────────────────────────────────────────────────────
#  Scales, labels and coverage
# ──────────────────────────────────────────────────────────────────────────────

#: Bank levels whose capacity cannot be pinned to a single band because the
#: bracketing design events were not both mapped.  Only appears as a row when
#: some length actually falls into it.
INDETERMINATE_LABEL = "Indeterminate"

#: Label for segments whose bank level is unavailable, so no class applies.
NO_DATA_LABEL = "No bank data"

#: Label for segments beyond the chainage range of every result profile: the
#: cross-sections extend past the hydraulic model, so there is no water level.
#: summarise_capacity lists this length after the Total and leaves it out of
#: the Total and every percentage.
OUTSIDE_EXTENT_LABEL = "Outside model extent"


def _has_ccf(events) -> bool:
    return any(is_ccf_event(e) for e in events)


def ari_scale(labels) -> str:
    """The scale a set of file labels (tags) produces: SCALE_CCF when any of
    them is a CCF event's tag, else SCALE_STANDARD."""
    return SCALE_CCF if _has_ccf(event_for_band(l) for l in labels) else SCALE_STANDARD


def ladder_classes(scale: str = SCALE_STANDARD) -> list:
    """The band labels of *scale*, frequent → rare: eight on the standard
    scale, ten on the CCF scale."""
    return list(ALL_ARI_CLASSES if scale == SCALE_CCF else STANDARD_ARI_CLASSES)


def scale_events(scale: str = SCALE_STANDARD) -> tuple:
    """The design events that bound the bands of *scale*."""
    return ALL_EVENTS if scale == SCALE_CCF else ARI_EVENTS


def class_index(label: str) -> "int | None":
    """Position of a band label on the ladder (0 = "< 2-year ARI"); None for
    ``Indeterminate`` / ``No bank data`` / ``Outside model extent`` or any
    other label.  The standard scale's "> 200-year ARI" is 7, like
    "200-year ARI - 100-year CCF"."""
    return _CLASS_INDEX.get(str(label))


def capacity_meets(label: str, event) -> "bool | None":
    """Whether a segment of band *label* has capacity for design *event*.

    A bank is overtopped first by the event that closes its band, so it holds
    *event* exactly when its band lies above it on the ladder
    (``class_index(label) > event_rank(event)``).  None when *label* is not a
    band.  For the open-ended top band this is only meaningful when *event* is
    not rarer than the largest event mapped — otherwise the length is simply
    not assessed (see :func:`coverage`'s ``largest_event``).
    """
    idx = class_index(label)
    ev = _event(event)
    if idx is None or ev is None:
        return None
    return idx > event_rank(ev.id)


def mapped_events(used_labels: "list[str]") -> list:
    """Design events implied by the band labels actually used, frequent → rare."""
    out = {event_for_band(l) for l in used_labels}
    return sorted((y for y in out if y is not None), key=event_rank)


def unmapped_events(events) -> list:
    """Events on the ladder between the smallest and largest of *events* (ids,
    or file labels) that are not among them — a gap the bands cannot bracket,
    so banks across it come out ``Indeterminate``.  Frequent → rare."""
    ranks = set()
    for e in events:
        ev = _event(e) or _event(event_for_band(e))
        if ev is not None:
            ranks.add(event_rank(ev.id))
    if not ranks:
        return []
    return [ALL_EVENTS[i] for i in range(min(ranks), max(ranks) + 1) if i not in ranks]


def _used_events_with_labels(result: dict) -> "list[tuple[int, str]]":
    """``[(years, band_label), …]`` ascending, for the STANDARD events actually
    used — what monotonicity_report compares (the CCF runs are checked by
    ccf_consistency_report)."""
    used = result.get("ari_labels", []) if result else []
    pairs = [(event_for_band(l), l) for l in used]
    return sorted((y, l) for y, l in pairs if y in ARI_EVENTS)


#: Water-level differences smaller than this (metres) are treated as equal when
#: testing monotonicity, so floating-point noise is not reported as an inversion.
MONOTONIC_TOL = 1e-6


def monotonicity_report(result: dict) -> dict:
    """Check that peak water level rises with return period, and report where not.

    A consistent set of design-event results must give a peak water level
    that never DECREASES as the return period increases — the 50-year flood
    cannot produce a lower level than the 20-year. When it does, the result files
    are mutually inconsistent (typically mixed model revisions, a changed
    downstream boundary, or different structure/gate operation between runs).

    This does not change the classification — see ``classify_overtopping``, which
    is envelope-based and therefore always governed by the most severe modelled
    event — but it is a data-quality problem the user must be told about, because
    it means the reported capacity bands rest on contradictory inputs.

    Only the standard events are compared here; the CCF runs are checked by
    :func:`ccf_consistency_report` (and measured against every earlier rung by
    :func:`ccf_level_inversions`).

    Returns::

        {"n_checked": int,          # segments with a level for every event
         "n_non_monotonic": int,    # of those, how many invert somewhere
         "fraction": float,         # n_non_monotonic / n_checked
         "inversions": [{"from": int, "to": int, "count": int,
                         "max_drop_m": float}, …],   # worst first
         "identical": [(int, int), …],  # consecutive events with equal levels
         "clean": bool}
    """
    empty = {"n_checked": 0, "n_non_monotonic": 0, "fraction": 0.0,
             "inversions": [], "identical": [], "clean": True}
    if not result:
        return empty
    seg = result.get("segments")
    ev = _used_events_with_labels(result)
    if seg is None or len(ev) < 2:
        return empty

    cols = [f"wl::{lbl}" for _, lbl in ev]
    if any(c not in seg.columns for c in cols):
        return empty

    years = [y for y, _ in ev]
    M = np.column_stack([seg[c].to_numpy(dtype=float) for c in cols])

    # Only rows with a level for EVERY event can be tested end to end.
    rows = np.all(np.isfinite(M), axis=1)
    n_checked = int(rows.sum())
    if n_checked == 0:
        return empty

    sub = M[rows]
    diffs = np.diff(sub, axis=1)              # (n_checked, n_events - 1)
    bad = diffs < -MONOTONIC_TOL

    inversions = []
    identical = []
    for j in range(diffs.shape[1]):
        col = bad[:, j]
        cnt = int(col.sum())
        if cnt:
            inversions.append({
                "from":       years[j],
                "to":         years[j + 1],
                "count":      cnt,
                "max_drop_m": float(-np.min(diffs[col, j])),
            })
        # consecutive events that agree everywhere -> almost certainly the same
        # run mapped twice, or two files with identical content
        if np.all(np.abs(diffs[:, j]) <= MONOTONIC_TOL):
            identical.append((years[j], years[j + 1]))

    inversions.sort(key=lambda d: d["max_drop_m"], reverse=True)
    n_non = int(np.any(bad, axis=1).sum())
    return {
        "n_checked":       n_checked,
        "n_non_monotonic": n_non,
        "fraction":        n_non / n_checked,
        "inversions":      inversions,
        "identical":       identical,
        "clean":           n_non == 0 and not identical,
    }


def ccf_consistency_report(result: dict) -> dict:
    """Check each mapped CCF run against the runs it must not fall below.

    A CCF run is its base event with the climate-change factor applied, so its
    peak water level cannot be lower than the base run's, and the 200-year CCF
    cannot be lower than the 100-year CCF.  A pair that inverts, or agrees
    everywhere, points to a CCF run that is wrong — factor not applied, the
    wrong file mapped, a different model revision, or a run cut short before
    the peak.

    The CCF runs are bounding events (the classification is first-crossing, so
    an inverted run never overstates capacity), but inverted lengths are
    classified by the more frequent run — this report says whether the CCF
    levels can be trusted, :func:`ccf_level_inversions` how much length is
    affected.  Each check in :data:`LEVEL_CHECKS` with both runs read is
    compared over the segments where both have a level.

    The informational check (the 100-year CCF against the 200-year run) puts a
    drop in ``below_200`` — with its ``from``/``to`` events — and does not
    affect ``clean``: a climate uplift smaller than the 100- to 200-year step is
    plausible for sound runs, unlike a CCF run below its own base.  Identical
    levels still count as ``identical`` (the wrong file is mapped).

    ``unchecked`` lists the CCF runs that were read but could not be compared
    with any run they must not fall below, because none of those was read.

    Returns::

        {"inversions": [{"from": event, "to": event, "count": int,
                         "n_checked": int, "max_drop_m": float}, …],
         "identical": [(event, event), …],
         "clean": bool,
         "below_200": {"from", "to", "count", "n_checked", "max_drop_m"} | None,
         "unchecked": [event, …]}
    """
    out = {"inversions": [], "identical": [], "clean": True,
           "below_200": None, "unchecked": []}
    seg = (result or {}).get("segments")
    if seg is None:
        return out
    checked = set()
    for check in LEVEL_CHECKS:
        lo, hi = check.lower, check.upper
        a, b = f"wl::{band_for_event(lo)}", f"wl::{band_for_event(hi)}"
        if a not in seg.columns or b not in seg.columns:
            continue
        lo_wl = seg[a].to_numpy(dtype=float)
        hi_wl = seg[b].to_numpy(dtype=float)
        both = np.isfinite(lo_wl) & np.isfinite(hi_wl)
        if not both.any():
            continue
        diff = hi_wl[both] - lo_wl[both]
        bad = diff < -MONOTONIC_TOL
        if bad.any():
            drop = {"from":       lo,
                    "to":         hi,
                    "count":      int(bad.sum()),
                    "n_checked":  int(both.sum()),
                    "max_drop_m": float(-diff[bad].min())}
            if check.informational:
                out["below_200"] = drop
            else:
                out["inversions"].append(drop)
        if not check.informational:
            checked.add(hi)
        if np.all(np.abs(diff) <= MONOTONIC_TOL):
            out["identical"].append((lo, hi))

    out["unchecked"] = [c for c in CCF_EVENTS
                        if f"wl::{band_for_event(c)}" in seg.columns
                        and c not in checked]
    out["clean"] = not out["inversions"] and not out["identical"]
    return out


def ccf_level_inversions(result: dict, tol: float = MONOTONIC_TOL) -> list:
    """Where a CCF run peaks BELOW a more frequent run on the ladder (e.g. the
    100-year CCF level under the 200-year level), with the length affected.

    Each mapped CCF run is compared with the envelope (maximum) of every run
    before it on the ladder.  The classification takes the first run in ladder
    order that overtops a bank, so along inverted lengths a verdict against a
    CCF standard is governed by the more frequent run.  Returns one dict per
    mapped CCF run that has earlier runs (``[]`` on the standard scale)::

        {"event": "100-year CCF", "event_id": "100CCF",
         "below": "200-year" | None, "below_id": 200 | None,
         "n_segments": int, "n_inverted": int, "length_m": float,
         "max_drop_m": float}

    ``below`` is the earlier event most often on top along the inverted lengths.
    """
    seg = (result or {}).get("segments")
    if seg is None:
        return []
    events = mapped_events(result.get("ari_labels", []))
    out = []
    for j, hi in enumerate(events):
        earlier = events[:j]
        if not is_ccf_event(hi) or not earlier:
            continue
        cols = [f"wl::{band_for_event(e)}" for e in earlier]
        hi_col = f"wl::{band_for_event(hi)}"
        if hi_col not in seg.columns or any(c not in seg.columns for c in cols):
            continue
        b = seg[hi_col].to_numpy(dtype=float)
        stack = np.column_stack([seg[c].to_numpy(dtype=float) for c in cols])
        filled = np.where(np.isfinite(stack), stack, -np.inf)
        env = filled.max(axis=1)
        top = filled.argmax(axis=1)
        both = np.isfinite(b) & np.isfinite(env)
        inv = both & (b < env - tol)
        below = None
        if inv.any():
            below = earlier[int(np.bincount(top[inv], minlength=len(earlier)).argmax())]
        out.append({
            "event":      event_name(hi),
            "event_id":   hi,
            "below":      event_name(below) if below is not None else None,
            "below_id":   below,
            "n_segments": int(both.sum()),
            "n_inverted": int(inv.sum()),
            "length_m":   float(seg.loc[inv, "length"].sum()),
            "max_drop_m": float((env - b)[inv].max()) if inv.any() else 0.0,
        })
    return out


def is_ccf_base_pair(lo, hi) -> bool:
    """True when *hi* is the CCF run of the standard event *lo* (100 → 100CCF)."""
    ev = _event(hi)
    return (ev is not None and ev.scenario == "CCF" and not is_ccf_event(lo)
            and ev.base == lo)


def ccf_check_phrase() -> str:
    """The checks on a CCF run in words — "its base run; the 100-year CCF for
    the 200-year CCF" — built from :data:`LEVEL_CHECKS` for the page text."""
    parts = ["its base run"]
    for c in LEVEL_CHECKS:
        if not c.informational and not is_ccf_base_pair(c.lower, c.upper):
            parts.append(f"the {event_name(c.lower)} for the {event_name(c.upper)}")
    return "; ".join(parts)


def band_bounds(band_index: int,
                scale: str = SCALE_STANDARD) -> "tuple[int | str | None, int | str | None]":
    """The (lower, upper) design events bounding a band of *scale*.

    ``None`` means open-ended:  band 0 is ``(None, 2)`` — everything below the
    2-year event — and the last band of the scale has no upper event
    (``(200, None)`` on the standard scale, ``("200CCF", None)`` on the CCF one).
    """
    evs = scale_events(scale)
    lo = evs[band_index - 1] if band_index > 0 else None
    hi = evs[band_index] if band_index < len(evs) else None
    return lo, hi


def top_band_index(events: list) -> "int | None":
    """Index of the OPEN-ENDED top band for the given design events, into
    :func:`ladder_classes` of their scale (CCF scale when any of them is a CCF
    event).

    The largest mapped event defines the top of the scale, and the band directly
    above it collects every bank the largest event does not overtop — those banks
    still have capacity, and it is reported under that band's standard label:

        largest event 200-year      ->  band 7  "> 200-year ARI"
        largest event 100-year      ->  band 6  "100-200 year ARI"
        largest event  50-year      ->  band 5  "50-100 year ARI"
        largest event 100-year CCF  ->  band 8  "100-year CCF - 200-year CCF"
        largest event 200-year CCF  ->  band 9  "> 200-year CCF"

    So when the rarest event is not available the scale simply tops out one
    event lower and the band above it becomes the open bucket, keeping its label
    and its lower bound.  Returns None when no design event was mapped.
    """
    E = [e for e in events if _event(e) is not None]
    if not E:
        return None
    return max(event_rank(e) for e in E) + 1


def top_band_label(events: list) -> "str | None":
    """The open-ended top band's label for the given events (see
    :func:`top_band_index`), e.g. ``"> 200-year ARI"``; None with no event."""
    idx = top_band_index(events)
    if idx is None:
        return None
    scale = SCALE_CCF if _has_ccf(events) else SCALE_STANDARD
    return ladder_classes(scale)[idx]


def resolvable_bands(events: list) -> list[bool]:
    """Which bands of the events' scale the given design events can resolve.

    Two rules combine:

    1. The **open-ended top band** (see :func:`top_band_index`) is always
       reportable — it is the length the largest mapped event does not overtop.
       With the 200-year mapped that is ``> 200-year ARI``; with only the
       100-year it is ``100-200 year ARI``.
    2. Every band *below* the top band needs **both** of its bounding events, so
       capacity can be bracketed to that interval and no wider.  In particular
       ``< 2-year ARI`` needs the **2-year** event: a bank is in that band when
       the 2-year water level already tops it, and without that run there is no
       way to distinguish "floods more often than 2-year" from "2-5 year".

    Bands above the top band are not measurable at all and are reported blank
    rather than as a zero length.  Returns one boolean per band in
    :func:`ladder_classes` order: 8 on the standard scale, 10 when any CCF event
    is among *events*.
    """
    E = {_event(e).id for e in events if _event(e) is not None}
    scale = SCALE_CCF if _has_ccf(E) else SCALE_STANDARD
    top = top_band_index(sorted(E, key=event_rank))
    out: list[bool] = []
    for i in range(len(ladder_classes(scale))):
        if top is None:
            out.append(False)
        elif i == top:
            out.append(True)              # the open-ended top bucket
        elif i > top:
            out.append(False)             # beyond the top of the scale
        else:
            lo, hi = band_bounds(i, scale)
            out.append((lo is None or lo in E) and (hi is None or hi in E))
    return out


def coverage(result: dict) -> dict:
    """Describe which bands this run could actually resolve.

    Returns::

        {"scale": "standard" | "ccf", "classes": [...],
         "n_resolved": int, "resolved": [...], "unresolved": [...],
         "events": [...], "missing_events": [...],
         "smallest_event": id|None, "largest_event": id|None,
         "top_band": str|None,
         "has_floor": bool, "has_ceiling": bool,
         "failed": [...], "complete": bool}

    ``classes`` are the bands of the scale (eight on the standard scale, ten
    when a CCF event was read); ``events`` are the design events read, CCF runs
    included.  ``missing_events`` are the events of the scale not read.
    ``top_band`` is the open-ended band that collects everything the largest
    mapped event does not overtop — ``"> 200-year ARI"`` with the 200-year
    modelled, ``"100-200 year ARI"`` when the scale tops out at the 100-year.
    ``has_floor`` says whether the 2-year event was modelled, i.e. whether
    ``< 2-year ARI`` can be reported at all; ``has_ceiling`` whether the rarest
    event of the scale (the 200-year, or the 200-year CCF on the CCF scale) was,
    i.e. whether the top band is the true last band.  ``failed`` lists mapped
    band tags whose profile could not be read for this reach (see
    ``classify_overtopping``).
    """
    used = result.get("ari_labels", []) if result else []
    events = mapped_events(used)
    scale = SCALE_CCF if _has_ccf(events) else SCALE_STANDARD
    classes = ladder_classes(scale)
    flags = resolvable_bands(events)
    have = set(events)
    return {
        "scale":          scale,
        "classes":        classes,
        "n_resolved":     sum(flags),
        "resolved":       [c for c, ok in zip(classes, flags) if ok],
        "unresolved":     [c for c, ok in zip(classes, flags) if not ok],
        "events":         events,
        "missing_events": [y for y in scale_events(scale) if y not in have],
        "smallest_event": events[0] if events else None,
        "largest_event":  events[-1] if events else None,
        "top_band":       top_band_label(events),
        "has_floor":      ARI_EVENTS[0] in have,
        "has_ceiling":    scale_events(scale)[-1] in have,
        "failed":         list((result or {}).get("failed_labels", [])),
        "complete":       all(flags),
    }


def outside_extent_km(result: dict) -> float:
    """Length (km) of the segments outside the hydraulic model's extent."""
    seg = (result or {}).get("segments")
    if seg is None or "min_class" not in seg.columns:
        return 0.0
    outside = seg["min_class"].astype(str) == OUTSIDE_EXTENT_LABEL
    return float(seg.loc[outside, "length"].sum()) / 1000.0


def _col_or_nan(values, n: int):
    """Return a length-n numpy array from a list that may be None."""
    if values is None:
        return np.full(n, np.nan)
    arr = np.asarray(values, dtype=float)
    if arr.size != n:
        out = np.full(n, np.nan)
        out[:min(n, arr.size)] = arr[:min(n, arr.size)]
        return out
    return arr


def _outside_model_extent(chainages, profiles) -> np.ndarray:
    """True where a chainage lies beyond the chainage range of every profile —
    outside the hydraulic model, where no event has a water level."""
    x = np.asarray(chainages, dtype=float)
    inside = np.zeros(x.shape, dtype=bool)
    for prof in profiles:
        ch = prof["chainage"].to_numpy(dtype=float)
        ch = ch[np.isfinite(ch)]
        if ch.size:
            inside |= (x >= ch.min() - 1e-6) & (x <= ch.max() + 1e-6)
    return ~inside


# ──────────────────────────────────────────────────────────────────────────────
#  Segment construction
# ──────────────────────────────────────────────────────────────────────────────

def build_points(xns_chainages: list[float],
                 subdivisions: int = 5) -> pd.DataFrame:
    """
    Build the ordered list of POINTS along the reach: every cross-section
    chainage plus the interpolated chainages that divide each gap into
    *subdivisions* equal parts.

    For cross-sections [0, 1000] with subdivisions=5 this yields points at
    0, 200, 400, 600, 800, 1000 (the 4 interior interpolated points plus the
    two cross-section ends).

    Returns a DataFrame with:
        chainage     — point chainage (m)
        cum_dist     — cumulative distance from the reach start (= chainage
                        relative to the first point)
        length       — distance from this point to the NEXT point (0 for the
                        last point)
        is_xsection  — True if this point is an actual cross-section chainage
    """
    chs = sorted(float(c) for c in xns_chainages)
    pts = []
    xs_set = set(chs)
    for a, b in zip(chs[:-1], chs[1:]):
        if b <= a:
            continue
        step = (b - a) / subdivisions
        for k in range(subdivisions):       # include start, exclude end here
            pts.append(a + k * step)
    pts.append(chs[-1])                      # final cross-section chainage
    # de-duplicate while preserving order (floating tolerance)
    uniq = []
    for p in pts:
        if not uniq or abs(p - uniq[-1]) > 1e-6:
            uniq.append(p)

    start = uniq[0]
    rows = []
    for i, ch in enumerate(uniq):
        nxt = uniq[i + 1] if i + 1 < len(uniq) else ch
        rows.append({
            "chainage":    ch,
            "cum_dist":    ch - start,
            "length":      max(nxt - ch, 0.0),
            "is_xsection": any(abs(ch - x) < 1e-6 for x in xs_set),
        })
    return pd.DataFrame(rows)


def points_ari_wl(result: dict) -> pd.DataFrame:
    """
    For every point along the reach, return the interpolated peak water level
    for EACH band label of the result's scale: on the standard scale all eight,
    "< 2-year ARI" … "> 200-year ARI"; when a CCF event was read ten, the last
    two being "100-year CCF - 200-year CCF" and "> 200-year CCF"
    (:data:`TAG_LADDER`).  A column is named for the tag of the event whose
    level it holds (:func:`band_for_event`); "< 2-year ARI" is the level
    extrapolated below the 2-year event.

    Bands that have a result file mapped to them use that file's
    chainage-interpolated water level directly (already stored on the points as
    ``wl::<label>``).  Bands with no mapped file are filled by interpolating
    across the loaded bands (linear in band order — i.e. from the nearest
    available events on the ladder); outside the loaded range the nearest loaded
    value is carried across.  CCF events are anchors like any other.

    Returns a DataFrame indexed like ``result["points"]``.  Cells are NaN only
    where no loaded band had a finite water level at that point.
    """
    points = result["points"]
    used = [l for l in result.get("ari_labels", []) if f"wl::{l}" in points.columns]
    n = len(points)
    columns = TAG_LADDER[:len(ladder_classes(ari_scale(used)))]

    # Loaded bands provide the (x = band ordinal, y = WL) anchors.
    anchor_labels = [l for l in used if l in _TAG_ORDINAL]
    anchor_labels = sorted(anchor_labels, key=lambda l: _TAG_ORDINAL[l])

    out = pd.DataFrame(index=points.index)

    if not anchor_labels:
        # Nothing loaded: echo whatever loaded columns exist under their own
        # names and leave the rest NaN (nothing to interpolate on).
        for band in columns:
            col = f"wl::{band}"
            out[band] = (points[col].to_numpy(dtype=float)
                         if col in points.columns else np.full(n, np.nan))
    else:
        anchor_x = np.array([_TAG_ORDINAL[l] for l in anchor_labels], dtype=float)
        anchor_y = np.column_stack([points[f"wl::{l}"].to_numpy(dtype=float)
                                    for l in anchor_labels])      # (n_points, n_anchor)
        target_x = np.array([_TAG_ORDINAL[b] for b in columns], dtype=float)

        cols = {b: np.full(n, np.nan) for b in columns}
        for i in range(n):
            ys = anchor_y[i]
            finite = np.isfinite(ys)
            if not finite.any():
                continue
            xs_i, ys_i = anchor_x[finite], ys[finite]
            # np.interp needs ascending x and clamps (nearest) outside the range.
            vals = np.interp(target_x, xs_i, ys_i)
            for j, b in enumerate(columns):
                cols[b][i] = vals[j]

        for b in columns:
            out[b] = cols[b]
    return out


def build_segments(xns_chainages: list[float],
                   subdivisions: int = 5) -> pd.DataFrame:
    """
    Divide the gaps between consecutive cross-section chainages into
    *subdivisions* equal parts.

    Returns a DataFrame with one row per sub-segment:
        ch_start, ch_end, ch_mid, length

    For cross-sections at [0, 1000] with subdivisions=5 this yields 5 segments
    of length 200 each, with midpoints at 100, 300, 500, 700, 900.
    """
    chs = sorted(float(c) for c in xns_chainages)
    rows = []
    for a, b in zip(chs[:-1], chs[1:]):
        if b <= a:
            continue
        step = (b - a) / subdivisions
        for k in range(subdivisions):
            s = a + k * step
            e = a + (k + 1) * step
            rows.append({"ch_start": s,
                         "ch_end":   e,
                         "ch_mid":   (s + e) / 2.0,
                         "length":   e - s})
    return pd.DataFrame(rows)


# ──────────────────────────────────────────────────────────────────────────────
#  Core classification
# ──────────────────────────────────────────────────────────────────────────────

def classify_overtopping(
    reach_name: str,
    ari_files: list[dict],
    xns_file_dict: dict,
    quantity: str,
    read_reach_profile,
    get_marker_levels_for_reach,
    subdivisions: int = 5,
    time_index: "int | None" = None,
    read_all_profiles=None,
) -> "dict | None":
    """
    Build the segment-level overtopping classification for one reach.

    Parameters
    ----------
    reach_name   : the reach to analyse.
    ari_files    : list of dicts, one per mapped result file, each:
                       { "label": band_for_event(event),  # e.g. "10-20 year ARI"
                         "file_dict": <res1d file_dict> }
                   or, instead of "label", { "event": 10, "file_dict": … } with
                   the design event's id (other keys are ignored).  The files
                   are taken in :func:`event_rank` order, so CCF runs come after
                   the 200-year; every event, CCF included, bounds the bands.
                   A label that is not a design-event tag, or an event mapped to
                   two files, raises ValueError.  Labels in the result are the
                   canonical tags (:func:`band_for_event`).
    xns_file_dict: the loaded .xns11 file_dict (bank levels via markers).
    quantity     : the water-level quantity name (e.g. "Water Level").
    read_reach_profile          : loaders.read_reach_profile (injected).
    get_marker_levels_for_reach : loaders.get_marker_levels_for_reach (injected).
    subdivisions : sub-segments per cross-section gap (default 5).
    time_index   : None (default) = the peak (maximum) water level over every
                   timestep.  An int = that single timestep of each file,
                   negative counting from the end (-1 = each file's last).
    read_all_profiles
                 : optional loaders.read_all_reach_profiles (injected).  When
                   given, the peak envelope is the exact maximum over every
                   timestep read from one cached profile matrix per file.
                   Without it, the peak falls back to sampling ~40 timesteps,
                   which can under-report the crest.

    Returns
    -------
    dict with:
        "segments"  : DataFrame (ch_start, ch_end, ch_mid, length,
                       left_bank, right_bank, wl::<label>..., left_class,
                       right_class, min_bank, min_bank_side, min_class);
                       a segment beyond every profile's chainage range is
                       classed OUTSIDE_EXTENT_LABEL
        "points"    : DataFrame of the segment end points (chainage, length,
                       bank and bed levels, min_bank, min_bank_side, wl::<label>)
        "ari_labels": ordered band tags actually used (CCF runs included)
        "failed_labels": tags of mapped files whose profile could not be read
        "reach"     : reach_name
        "scale"     : SCALE_STANDARD, or SCALE_CCF when a CCF event was read
    or None if the markers could not be read, no mapped profile could be read,
    or every segment lies outside the chainage range of the result profiles.
    """
    # Most frequent event first; CCF runs come after the 200-year.
    files, unknown = [], []
    for d in ari_files:
        ev = (event_for_band(d["label"]) if d.get("label") is not None
              else (_event(d["event"]).id if _event(d.get("event")) is not None else None))
        if ev is None:
            unknown.append(d.get("label", d.get("event")))
        else:
            files.append(dict(d, label=band_for_event(ev), _rank=event_rank(ev)))
    if unknown:
        raise ValueError(f"not design-event labels: {unknown}")
    files.sort(key=lambda d: d["_rank"])
    ari_labels = [f["label"] for f in files]
    if len(set(ari_labels)) != len(ari_labels):
        raise ValueError("a design event is mapped to more than one file: "
                         f"{sorted({l for l in ari_labels if ari_labels.count(l) > 1})}")
    if not files:
        return None

    # ── 1. Peak water-level profile for each ARI file ────────────────────────
    #    We read the profile and align to a common chainage axis.
    wl_profiles: dict[str, pd.DataFrame] = {}
    failed_labels: list[str] = []
    for f in files:
        prof = _read_peak_profile(read_reach_profile, f["file_dict"],
                                  reach_name, quantity, time_index,
                                  read_all_profiles=read_all_profiles)
        if prof is None or prof.empty:
            # Record instead of dropping silently: losing a mapped event
            # silently removes whole capacity bands from the report, which
            # previously looked identical to "the user never mapped that event".
            failed_labels.append(f["label"])
            continue
        wl_profiles[f["label"]] = prof

    if not wl_profiles:
        return None

    # ── 2. Cross-section chainages → points & segments ───────────────────────
    #    Use the xns11 chainages to define the cross-section spacing.
    marker0 = get_marker_levels_for_reach(xns_file_dict, reach_name, None)
    xns_ch = marker0.get("chainages") or []
    if len(xns_ch) < 2:
        # fall back to the result-file chainages if xns spacing unavailable
        any_prof = next(iter(wl_profiles.values()))
        xns_ch = sorted(any_prof["chainage"].tolist())
    if len(xns_ch) < 2:
        return None

    points = build_points(xns_ch, subdivisions=subdivisions)
    segments = build_segments(xns_ch, subdivisions=subdivisions)
    if points.empty or segments.empty:
        return None

    pt_ch  = points["chainage"].tolist()
    seg_mid = segments["ch_mid"].tolist()

    # ── 3. Bed + bank levels interpolated onto the POINTS ────────────────────
    pm = get_marker_levels_for_reach(xns_file_dict, reach_name, pt_ch)
    points["bed"]        = _col_or_nan(pm.get("bed"),        len(points))
    points["left_bank"]  = _col_or_nan(pm.get("left_bank"),  len(points))
    points["right_bank"] = _col_or_nan(pm.get("right_bank"), len(points))

    # Minimum bank (the side water overtops first) per point
    lb = points["left_bank"].to_numpy(dtype=float)
    rb = points["right_bank"].to_numpy(dtype=float)
    min_level = np.where(np.nan_to_num(lb, nan=np.inf) <= np.nan_to_num(rb, nan=np.inf),
                         lb, rb)
    min_side = np.where(np.nan_to_num(lb, nan=np.inf) <= np.nan_to_num(rb, nan=np.inf),
                        "LB", "RB")
    # where both NaN, blank the side
    both_nan = ~np.isfinite(lb) & ~np.isfinite(rb)
    min_side = np.where(both_nan, "", min_side)
    points["min_bank"]      = min_level
    points["min_bank_side"] = min_side

    # ── 4. Bank levels + water levels on the SEGMENT midpoints ───────────────
    msg = get_marker_levels_for_reach(xns_file_dict, reach_name, seg_mid)
    segments["left_bank"]  = _col_or_nan(msg.get("left_bank"),  len(segments))
    segments["right_bank"] = _col_or_nan(msg.get("right_bank"), len(segments))

    for label, prof in wl_profiles.items():
        ch  = prof["chainage"].to_numpy(dtype=float)
        wl  = prof[prof.columns[1]].to_numpy(dtype=float)
        order = np.argsort(ch)
        segments[f"wl::{label}"] = np.interp(seg_mid, ch[order], wl[order],
                                             left=np.nan, right=np.nan)
        # also record water level on points (for the detail table)
        points[f"wl::{label}"] = np.interp(pt_ch, ch[order], wl[order],
                                           left=np.nan, right=np.nan)

    # ── 5. Classify each SEGMENT against the capacity criteria ────────────────
    used_labels = [lbl for lbl in ari_labels if lbl in wl_profiles]
    scale = ari_scale(used_labels)

    # Design events actually available, frequent → rare, as (ladder rank, band
    # label).  Every event bounds the bands, the CCF runs included.
    used_events = sorted((event_rank(event_for_band(l)), l) for l in used_labels)

    # ── The classification rule ───────────────────────────────────────────────
    #
    #  Walk the mapped events from most frequent to rarest and find the first one
    #  whose peak water level reaches the bank crest.  The capacity is then the
    #  interval between that event and the previous mapped one.  The two extreme
    #  criteria are the boundary cases of exactly that rule:
    #
    #    < 2-year ARI    the 2-year water level ALREADY tops the bank, so the
    #                    bank overtops more often than the 2-year event.
    #                    Requires the 2-year event to be mapped.
    #
    #    > 200-year ARI  even the 200-year water level stays BELOW the bank, so
    #                    the bank still has capacity beyond the 200-year event.
    #                    Requires the 200-year event to be mapped.  With CCF
    #                    events mapped the same goes for the rarest of them:
    #                    "> 200-year CCF" when even the 200-year CCF level stays
    #                    below the bank.
    #
    #  NON-MONOTONIC INPUTS.  Peak water level should rise with return period,
    #  but inconsistent result files (mixed model revisions, a changed boundary,
    #  different structure operation) can break that.  "First event to overtop"
    #  is therefore evaluated against the MONOTONIC ENVELOPE of the levels — the
    #  running maximum over events up to and including each one.  Searching the
    #  raw levels for the first crossing is mathematically identical to searching
    #  the envelope (the running maximum first reaches the bank at exactly the
    #  first raw crossing), so the loop below needs no explicit cummax.
    #
    #  The consequence is the safe one: a segment is only in the top band when
    #  NO modelled event tops the bank.  If the 20-year run overtops it but the
    #  200-year run does not, it is reported at 10-20 year capacity, never as
    #  having capacity beyond the 200-year event.  The same holds along the CCF
    #  rungs: a 100-year CCF run that peaks below the 200-year run (a climate
    #  uplift smaller than the 100- to 200-year step, or inconsistent files)
    #  never lowers a verdict the 200-year run has already given.  Use
    #  monotonicity_report() / ccf_consistency_report() / ccf_level_inversions()
    #  to tell the user their inputs contradict each other.
    #
    #  When the two events bracketing an interval are not adjacent on the ladder
    #  (a gap in the mapping) the capacity spans more than one band and cannot be
    #  attributed to a single criterion — it is reported as INDETERMINATE rather
    #  than being credited to a band the data does not support.
    # Largest mapped event, and the open-ended top band it implies.
    max_rank = used_events[-1][0] if used_events else None
    top_label = top_band_label([ALL_EVENTS[r] for r, _ in used_events])

    def _exact_band(prev_r: "int | None", hit_r: "int | None") -> str:
        """Canonical band for capacity in the interval (prev_r, hit_r), both
        event ranks."""
        if hit_r is None:
            # Nothing overtopped this bank, so it still has capacity above the
            # largest mapped event -> the open-ended top band, under its own
            # standard label ("> 200-year ARI" with the 200-year mapped,
            # "100-200 year ARI" when the scale tops out at the 100-year).
            #
            # Only valid when the largest mapped event was actually evaluated
            # here: if its level was missing (NaN) at this point, prev_r is some
            # smaller event and the top bucket cannot be claimed.
            if prev_r is not None and prev_r == max_rank and top_label is not None:
                return top_label
            return INDETERMINATE_LABEL
        if prev_r is None:                     # overtopped by the smallest event
            if hit_r == 0:                     # < 2-year ARI  (user rule 2)
                return STANDARD_ARI_CLASSES[0]
            # The floor is deliberately NOT widened the way the ceiling is: with
            # no 2-year run, "topped by the smallest mapped event" could be
            # "< 2-year" or "2-5 year", and picking the higher one would overstate
            # capacity — the unsafe direction.  Widening the ceiling understates
            # capacity, which is conservative, so that case is allowed above.
            return INDETERMINATE_LABEL
        # Interior interval: exact only when the bounds are adjacent events.
        if hit_r - prev_r == 1:
            return DESIGN_EVENTS[hit_r].closes
        return INDETERMINATE_LABEL

    def classify(frame: pd.DataFrame, bank_col: str) -> list[str]:
        classes = []
        for _, row in frame.iterrows():
            bank = row[bank_col]
            if not np.isfinite(bank):
                classes.append(NO_DATA_LABEL)
                continue

            prev_r = None
            hit_r = None
            for rank, lbl in used_events:
                wl = row.get(f"wl::{lbl}", np.nan)
                if not np.isfinite(wl):
                    continue          # this event has no level here; skip it
                if wl >= bank:
                    hit_r = rank
                    break
                prev_r = rank         # highest event confirmed NOT to overtop
            classes.append(_exact_band(prev_r, hit_r))
        return classes

    segments["left_class"]  = classify(segments, "left_bank")
    segments["right_class"] = classify(segments, "right_bank")

    # Segments beyond every profile's chainage range lie outside the hydraulic
    # model: they get no capacity band, and summarise_capacity excludes them.
    outside = _outside_model_extent(segments["ch_mid"],
                                    [wl_profiles[l] for l in used_labels])
    if outside.all():
        return None
    segments.loc[outside, ["left_class", "right_class"]] = OUTSIDE_EXTENT_LABEL

    # Minimum-bank level + side for the SEGMENTS (the side that overtops first).
    slb = segments["left_bank"].to_numpy(dtype=float)
    srb = segments["right_bank"].to_numpy(dtype=float)
    seg_min = np.where(np.nan_to_num(slb, nan=np.inf) <= np.nan_to_num(srb, nan=np.inf),
                       slb, srb)
    seg_side = np.where(np.nan_to_num(slb, nan=np.inf) <= np.nan_to_num(srb, nan=np.inf),
                        "LB", "RB")
    seg_side = np.where(~np.isfinite(slb) & ~np.isfinite(srb), "", seg_side)
    segments["min_bank"]      = seg_min
    segments["min_bank_side"] = seg_side

    # Capacity = the class of whichever bank is the MINIMUM (overtops first).
    def _min_class(frame: pd.DataFrame) -> np.ndarray:
        side = frame["min_bank_side"].astype(str).to_numpy()
        lc = frame["left_class"].astype(str).to_numpy()
        rc = frame["right_class"].astype(str).to_numpy()
        return np.where(side == "RB", rc, lc)

    segments["min_class"] = _min_class(segments)

    return {
        "segments":      segments,
        "points":        points,
        "ari_labels":    used_labels,
        "failed_labels": failed_labels,
        "reach":         reach_name,
        "scale":         scale,
    }


def _read_peak_profile(read_reach_profile, file_dict, reach_name,
                       quantity, time_index, read_all_profiles=None):
    """
    Read the reach profile to classify against: by default the PEAK (maximum)
    water level.

    If *time_index* is an int, that single timestep is returned — negative counts
    from the end, so -1 is the file's last timestep.  If it is None, the peak
    envelope is computed:

    * When *read_all_profiles* is supplied (``loaders.read_all_reach_profiles``),
      the peak is the exact column-wise maximum over EVERY timestep, taken from
      the full profile matrix in one read.
    * Otherwise the legacy sampling path runs: up to 40 timesteps spread across
      the run are read individually and reduced elementwise.  That is an
      approximation and can under-report the true peak when the hydrograph
      crest falls between samples, so the matrix path is strongly preferred.
    """
    if time_index is not None:
        return read_reach_profile(file_dict, reach_name, quantity, time_index)

    # ── Exact peak from the full (timestep × chainage) matrix ─────────────────
    if read_all_profiles is not None:
        try:
            mat = read_all_profiles(file_dict, reach_name, quantity)
            if mat is not None and not getattr(mat, "empty", True):
                peak_vals = np.nanmax(
                    np.asarray(mat.to_numpy(), dtype=float), axis=0)
                chainages = []
                for c in mat.columns:
                    try:
                        chainages.append(float(c))
                    except (TypeError, ValueError):
                        import re as _re
                        nums = _re.findall(r"[-+]?\d*\.?\d+", str(c))
                        chainages.append(float(nums[-1]) if nums
                                         else float(len(chainages)))
                return pd.DataFrame({"chainage": chainages,
                                     quantity:   peak_vals})
        except Exception:
            pass    # fall through to the sampling path below

    # ── Legacy fallback: sample up to 40 timesteps and reduce ─────────────────
    meta = file_dict.get("metadata", {})
    n_ts = int(meta.get("n_timesteps", 0) or 0)

    # Single read (last timestep) as the baseline
    base = read_reach_profile(file_dict, reach_name, quantity, -1)
    if base is None or base.empty:
        # try first timestep
        base = read_reach_profile(file_dict, reach_name, quantity, 0)
    if base is None or base.empty:
        return None

    if n_ts <= 1:
        return base

    # Sample up to ~40 timesteps across the run for the peak envelope
    qcol = base.columns[1]
    peak = base.copy()
    sample_idx = sorted(set(
        int(round(i)) for i in np.linspace(0, n_ts - 1, min(n_ts, 40))
    ))
    for ti in sample_idx:
        prof = read_reach_profile(file_dict, reach_name, quantity, ti)
        if prof is None or prof.empty:
            continue
        # align on chainage and take elementwise max
        if len(prof) == len(peak) and np.allclose(
                prof["chainage"].to_numpy(dtype=float),
                peak["chainage"].to_numpy(dtype=float), atol=1e-6):
            peak[qcol] = np.maximum(peak[qcol].to_numpy(dtype=float),
                                    prof[qcol].to_numpy(dtype=float))
        else:
            # chainage mismatch — interpolate onto the baseline axis
            pch = prof["chainage"].to_numpy(dtype=float)
            pwl = prof[prof.columns[1]].to_numpy(dtype=float)
            order = np.argsort(pch)
            interp = np.interp(peak["chainage"].to_numpy(dtype=float),
                               pch[order], pwl[order],
                               left=np.nan, right=np.nan)
            peak[qcol] = np.fmax(peak[qcol].to_numpy(dtype=float), interp)
    return peak


# ──────────────────────────────────────────────────────────────────────────────
#  Summary table (shaped like the standard River Flow Capacity table)
# ──────────────────────────────────────────────────────────────────────────────

def summarise_capacity(result: dict) -> pd.DataFrame:
    """
    Turn the segment classification into the standard summary table.

    ALWAYS reports every capacity criterion of the result's scale
    (:func:`ladder_classes`), in canonical order.  The standard scale has eight:

        1. < 2-year ARI          5. 20-50 year ARI
        2. 2-5 year ARI          6. 50-100 year ARI
        3. 5-10 year ARI         7. 100-200 year ARI
        4. 10-20 year ARI        8. > 200-year ARI

    When a CCF event was read the scale has ten: rows 1-7 as above, then
    ``200-year ARI - 100-year CCF``, ``100-year CCF - 200-year CCF`` and
    ``> 200-year CCF`` in place of row 8.  The rows are followed by optional
    ``"Indeterminate"`` / ``"No bank data"`` rows and a ``Total`` row.
    Columns:

        ARI Class,
        LB Length (km), LB %, LB Cumulative %,
        RB Length (km), RB %, RB Cumulative %,
        MB Length (km), MB %, MB Cumulative %

    Lengths are in kilometres (model units assumed metres).

    Bands the mapped events cannot resolve are reported as **NaN**, not 0.00, so
    "no result file covers this band" is never mistaken for "measured zero
    length".  Resolvability follows :func:`resolvable_bands`: the open-ended top
    band implied by the largest mapped event is always reported, every band below
    it needs both of its bounding events, and bands above it are blank.  So with
    no 200-year run the scale tops out at ``100-200 year ARI`` (which then
    carries the not-overtopped length) and only ``> 200-year ARI`` is blank.
    Both exporters render NaN as an empty cell.  Use :func:`coverage` to report
    which bands those are.  With every event of the scale mapped every band is
    resolved and no cell is blank.

    Two extra rows appear only when they carry length, so the Total always
    reconciles with the classified reach length:

    * ``"Indeterminate"`` — capacity spans more than one band because of a gap in
      the mapped events.
    * ``"No bank data"``  — no bank level for those segments in the xns11.

    Length outside the hydraulic model (:data:`OUTSIDE_EXTENT_LABEL`) is not
    classified: it is listed in a last row, AFTER the Total, with its length
    only — it is left out of the Total and of every percentage.
    """
    seg = result["segments"]
    outside = seg["min_class"].astype(str) == OUTSIDE_EXTENT_LABEL
    outside_km = round(float(seg.loc[outside, "length"].sum()) / 1000.0, 2)
    seg = seg.loc[~outside]
    used = result["ari_labels"]

    # Always every canonical class of the scale, whatever was mapped.
    ordered_classes = ladder_classes(ari_scale(used))

    # Which bands the mapped events can actually resolve (bracketing rule).
    flags = resolvable_bands(mapped_events(used))
    unresolved = {c for c, ok in zip(ordered_classes, flags) if not ok}

    # Extra rows only when some length actually lands in them.
    present = set()
    for col in ("left_class", "right_class", "min_class"):
        if col in seg.columns:
            present.update(seg[col].astype(str).unique())
    has_indet   = INDETERMINATE_LABEL in present
    has_no_data = NO_DATA_LABEL in present
    row_classes = (ordered_classes
                   + ([INDETERMINATE_LABEL] if has_indet else [])
                   + ([NO_DATA_LABEL] if has_no_data else []))

    # Total over ALL segments so percentages and the Total row reconcile.
    total_len = float(seg["length"].sum())

    def bank_breakdown(class_col: str) -> pd.DataFrame:
        counts = seg.groupby(class_col)["length"].sum()
        grp = counts.reindex(row_classes, fill_value=0.0)
        length_km = grp / 1000.0
        pct = (grp / total_len * 100.0) if total_len > 0 else grp * 0.0
        cum = pct.cumsum()
        return pd.DataFrame({"length_km": length_km, "pct": pct, "cum": cum})

    lb = bank_breakdown("left_class")
    rb = bank_breakdown("right_class")
    mb = bank_breakdown("min_class")

    def cell(frame: pd.DataFrame, cls: str, key: str) -> float:
        """Rounded value, or NaN when this band was not modelled."""
        if cls in unresolved:
            return np.nan
        return round(float(frame.loc[cls, key]), 2)

    rows = []
    for cls in row_classes:
        rows.append({
            "ARI Class":       cls,
            "LB Length (km)":  cell(lb, cls, "length_km"),
            "LB %":            cell(lb, cls, "pct"),
            "LB Cumulative %": cell(lb, cls, "cum"),
            "RB Length (km)":  cell(rb, cls, "length_km"),
            "RB %":            cell(rb, cls, "pct"),
            "RB Cumulative %": cell(rb, cls, "cum"),
            "MB Length (km)":  cell(mb, cls, "length_km"),
            "MB %":            cell(mb, cls, "pct"),
            "MB Cumulative %": cell(mb, cls, "cum"),
        })

    # Total row — summed over every segment, including unresolved/no-data rows,
    # so it always equals the classified reach length.
    rows.append({
        "ARI Class":       "Total",
        "LB Length (km)":  round(float(lb["length_km"].sum()), 2),
        "LB %":            round(float(lb["pct"].sum()), 2),
        "LB Cumulative %": np.nan,
        "RB Length (km)":  round(float(rb["length_km"].sum()), 2),
        "RB %":            round(float(rb["pct"].sum()), 2),
        "RB Cumulative %": np.nan,
        "MB Length (km)":  round(float(mb["length_km"].sum()), 2),
        "MB %":            round(float(mb["pct"].sum()), 2),
        "MB Cumulative %": np.nan,
    })

    # Length outside the hydraulic model: listed for completeness after the
    # Total, outside it, with no percentage.
    if outside.any():
        rows.append({
            "ARI Class":       OUTSIDE_EXTENT_LABEL,
            "LB Length (km)":  outside_km, "LB %": np.nan, "LB Cumulative %": np.nan,
            "RB Length (km)":  outside_km, "RB %": np.nan, "RB Cumulative %": np.nan,
            "MB Length (km)":  outside_km, "MB %": np.nan, "MB Cumulative %": np.nan,
        })

    return pd.DataFrame(rows)


# ──────────────────────────────────────────────────────────────────────────────
#  Reach coordinate extraction (for the shapefile)
# ──────────────────────────────────────────────────────────────────────────────

def get_reach_coordinates(file_dict: dict, reach_name: str) -> "pd.DataFrame | None":
    """
    Extract the planar geometry of a reach as a chainage→(x, y) table so that
    classified segments can be placed in space for the shapefile.

    Tries several mikeio1d access patterns (the library version on the user's
    machine determines which one works), each wrapped defensively.

    Returns a DataFrame with columns [chainage, x, y] sorted by chainage,
    or None if no geometry could be extracted.
    """
    obj = file_dict.get("obj")
    if obj is None or file_dict.get("type") != "res1d_type":
        return None

    reaches = getattr(obj, "reaches", None)
    reach = _safe_get(reaches, reach_name) if reaches is not None else None

    # ── Strategy A — high-level ReachGeometry (mikeio1d ≥ 1.x) ───────────────
    #   reach.geometry is a ReachGeometry whose .points carry chainage + x + y
    #   (digipoints use .M for chainage, gridpoints use .Chainage; the library
    #   merges and sorts them for us).  to_shapely() is the fallback.
    if reach is not None:
        try:
            geom = getattr(reach, "geometry", None)
            if geom is not None:
                pts = getattr(geom, "points", None)
                if pts:
                    ch = [float(getattr(p, "chainage")) for p in pts]
                    xs = [float(getattr(p, "x")) for p in pts]
                    ys = [float(getattr(p, "y")) for p in pts]
                    df = _coords_df_from_lists(ch, xs, ys)
                    if df is not None:
                        return df
                # fallback: a shapely LineString (loses true chainage → synth)
                to_shp = getattr(geom, "to_shapely", None)
                if callable(to_shp):
                    df = _linestring_to_chainage_df(to_shp())
                    if df is not None and not df.empty:
                        return df
                # very old: geometry.coords
                coords = getattr(geom, "coords", None)
                if coords is not None:
                    pts = list(coords)
                    if pts:
                        xs = [p[0] for p in pts]; ys = [p[1] for p in pts]
                        return pd.DataFrame({"chainage": _chainage_from_xy(xs, ys),
                                             "x": xs, "y": ys})
        except Exception:
            pass

    # ── Strategy B — raw .NET IRes1DReach DigiPoints / GridPoints ────────────
    #   This is the version-independent path: it reads the underlying MIKE 1D
    #   objects directly, so it works for both .res1d and .res11 regardless of
    #   the mikeio1d wrapper version (0.4.x … 1.x).  A reach name can map to
    #   several IRes1DReach segments; all are concatenated.
    try:
        net_reaches = _dotnet_reaches_for(obj, reach, reach_name)
        if net_reaches:
            df = _points_from_dotnet_reaches(net_reaches)
            if df is not None and not df.empty:
                return df
    except Exception:
        pass

    # ── Strategy C — to_geopandas() on the result / reaches collection ───────
    for src in (getattr(obj, "reaches", None), obj,
                getattr(obj, "network", None)):
        if src is None:
            continue
        for meth in ("to_geopandas", "to_geopandas_reaches"):
            fn = getattr(src, meth, None)
            if not callable(fn):
                continue
            try:
                gdf = fn()
                row = _match_geo_row(gdf, reach_name)
                if row is not None:
                    df = _linestring_to_chainage_df(row.geometry)
                    if df is not None and not df.empty:
                        return df
            except Exception:
                continue

    return None


# ──────────────────────────────────────────────────────────────────────────────
#  Reach-coordinate helpers
# ──────────────────────────────────────────────────────────────────────────────

def _coords_df_from_lists(ch, xs, ys) -> "pd.DataFrame | None":
    """Assemble + clean a chainage→(x,y) table: drop bad/zero points, sort,
    de-duplicate.  Falls back to a synthetic chainage if the supplied chainages
    are unusable (all equal / non-finite)."""
    ch = np.asarray(ch, dtype=float)
    xs = np.asarray(xs, dtype=float)
    ys = np.asarray(ys, dtype=float)
    n = min(len(ch), len(xs), len(ys))
    if n == 0:
        return None
    ch, xs, ys = ch[:n], xs[:n], ys[:n]

    # keep points with finite, non-(0,0) coordinates
    good = np.isfinite(xs) & np.isfinite(ys) & ~((xs == 0.0) & (ys == 0.0))
    if good.sum() < 2:
        return None
    ch, xs, ys = ch[good], xs[good], ys[good]

    # if chainage is unusable, synthesize from cumulative planar distance
    if not np.isfinite(ch).all() or np.unique(ch).size < 2:
        ch = np.asarray(_chainage_from_xy(xs, ys), dtype=float)

    df = pd.DataFrame({"chainage": ch, "x": xs, "y": ys})
    df = (df.drop_duplicates(subset=["chainage", "x", "y"])
            .sort_values("chainage")
            .reset_index(drop=True))
    return df if len(df) >= 2 else None


def _dotnet_reaches_for(obj, reach, reach_name: str) -> list:
    """Return the underlying .NET IRes1DReach objects for *reach_name*.

    Works across mikeio1d versions:
      • 1.x ResultReach exposes ``.res1d_reaches`` (a list of IRes1DReach).
      • Otherwise fall back to the raw ``ResultData.Reaches`` collection
        (available as ``obj.data`` / ``obj.result_data`` in every version) and
        match on ``.Name`` — a reach may be split into several segments.
    """
    # 1.x convenience accessor on the wrapper
    if reach is not None:
        r1d = getattr(reach, "res1d_reaches", None)
        if r1d:
            try:
                return list(r1d)
            except Exception:
                pass

    # Raw ResultData.Reaches (universal)
    data = _first_attr(obj, ("data", "result_data", "ResultData"))
    reaches_net = getattr(data, "Reaches", None) if data is not None else None
    if reaches_net is None:
        return []
    out = []
    try:
        for r in reaches_net:
            if str(getattr(r, "Name", "")) == str(reach_name):
                out.append(r)
    except Exception:
        return []
    return out


def _points_from_dotnet_reaches(net_reaches) -> "pd.DataFrame | None":
    """Build a chainage→(x,y) table from the DigiPoints and GridPoints of one
    or more .NET IRes1DReach objects.

    DigiPoints carry the planar alignment with chainage in ``.M``; GridPoints
    are the computational points with chainage in ``.Chainage``.  Both expose
    ``.X`` / ``.Y``.  We merge them onto a single chainage axis (matching how
    MIKE / mikeio1d's ReachGeometry does it).
    """
    ch, xs, ys = [], [], []

    def _add(collection, chain_attrs):
        if collection is None:
            return
        try:
            iterator = list(collection)
        except Exception:
            return
        for p in iterator:
            x = _first_attr(p, ("X", "x"))
            y = _first_attr(p, ("Y", "y"))
            m = _first_attr(p, chain_attrs)
            if x is None or y is None:
                continue
            xs.append(float(x)); ys.append(float(y))
            ch.append(float(m) if m is not None else np.nan)

    for r in net_reaches:
        _add(getattr(r, "DigiPoints", None), ("M", "m", "Chainage", "chainage"))
        _add(getattr(r, "GridPoints", None), ("Chainage", "chainage", "M", "m"))

    return _coords_df_from_lists(ch, xs, ys)


# ──────────────────────────────────────────────────────────────────────────────
#  Shapefile writer (pure-Python — NO third-party dependency, no GDAL/pyshp)
# ──────────────────────────────────────────────────────────────────────────────
#
#  The ESRI shapefile format is simple enough to emit directly, so the app no
#  longer depends on pyshp being installed in its environment.  We write the
#  three mandatory components — .shp (geometry), .shx (index) and .dbf
#  (attributes) — plus an optional .prj.  Geometry is the PolyLine type (3).

def segments_to_shapefile_bytes(
    result: dict,
    coords_df: "pd.DataFrame | None",
    bank: str = "left",
    epsg: "int | None" = None,
    prj_wkt: "str | None" = None,
) -> "dict | None":
    """
    Write the classified segments of a reach as a polyline shapefile and
    return the component files as raw bytes (for download / zipping).

    Each segment becomes one polyline feature with attributes:
        INDEX, NAME, REACH, BANK, ARI_CLASS, CAPACITY, BANK_LVL, CH_START,
        CH_END, CUM_START, LENGTH_M
    INDEX matches the Segment-detail table row number and NAME is that row's
    Capacity value (the minimum-bank class), so features can be named/labelled
    straight from the Segment detail.  CAPACITY duplicates NAME for convenience.

    Parameters
    ----------
    result    : output of classify_overtopping().
    coords_df : reach geometry from get_reach_coordinates() (chainage, x, y).
                If None, no shapefile can be produced (returns an error dict).
    bank      : "left", "right" or "min" — which classification/level to
                attribute.  "min" uses the minimum (lower) bank, i.e. the side
                that overtops first, and writes that bank's level.
    epsg      : optional EPSG code; if given a .prj WKT is written.
    prj_wkt   : optional explicit WKT for the .prj (wins over *epsg*).

    Returns
    -------
    On success: dict { "shp": bytes, "shx": bytes, "dbf": bytes,
                       "prj": bytes|None, "cpg": bytes }
    On failure: dict { "error": <human-readable reason> }.
    """
    if coords_df is None or getattr(coords_df, "empty", True):
        return {"error": "No planar coordinates were available for this reach, "
                         "so the segments can't be georeferenced."}

    try:
        feats = segment_features(result, coords_df, bank)
        if "error" in feats:
            return feats
        return features_to_shapefile_bytes(feats["fields"], feats["polylines"],
                                           feats["records"], epsg=epsg, prj_wkt=prj_wkt)

    except Exception as exc:
        import traceback
        return {"error": f"{type(exc).__name__}: {exc}",
                "trace": traceback.format_exc()}


# Field schema: (name, type, length, decimals)
#   INDEX / NAME are added FIRST so each feature matches the
#   Segment-detail table: INDEX = that table's row number, NAME = its
#   Capacity value (the minimum-bank class of this segment).
SHAPEFILE_FIELDS = [
    ("INDEX",     "N", 10, 0),
    ("NAME",      "C", 40, 0),
    ("REACH",     "C", 60, 0),
    ("BANK",      "C",  6, 0),
    ("ARI_CLASS", "C", 40, 0),
    ("CAPACITY",  "C", 40, 0),
    ("BANK_LVL",  "N", 18, 3),
    ("CH_START",  "N", 18, 2),
    ("CH_END",    "N", 18, 2),
    ("CUM_START", "N", 18, 2),
    ("LENGTH_M",  "N", 18, 2),
]


def segment_features(result: dict, coords_df: pd.DataFrame, bank: str = "left") -> dict:
    """
    Place the classified segments of one reach on its geometry.

    Returns {"fields", "polylines", "records"} (see segments_to_shapefile_bytes
    for the attributes), or {"error": reason} if no segment could be placed.
    Features of several reaches can be concatenated into one layer because
    every record carries its REACH.  ``records[i][0]`` is the segment's row
    number in ``result["segments"]``; a segment that cannot be placed (fewer than
    two distinct vertices) is left out, so the numbers may skip.
    """
    seg = result["segments"]
    class_col = {"left": "left_class", "right": "right_class",
                 "min": "min_class"}.get(bank, "left_class")
    level_col = {"left": "left_bank", "right": "right_bank",
                 "min": "min_bank"}.get(bank, "left_bank")
    bank_tag = {"left": "LEFT", "right": "RIGHT", "min": "MIN"}.get(bank, bank.upper())

    ch = coords_df["chainage"].to_numpy(dtype=float)
    xs = coords_df["x"].to_numpy(dtype=float)
    ys = coords_df["y"].to_numpy(dtype=float)
    order = np.argsort(ch)
    ch, xs, ys = ch[order], xs[order], ys[order]

    def xy_at(chainage: float):
        return (float(np.interp(chainage, ch, xs)),
                float(np.interp(chainage, ch, ys)))

    seg_start = float(seg["ch_start"].min())

    polylines = []   # each: list[(x, y)]
    records = []     # each: list of attribute values (matching SHAPEFILE_FIELDS)
    for k, (_, row) in enumerate(seg.reset_index(drop=True).iterrows()):
        a = float(row["ch_start"]); b = float(row["ch_end"])
        inner = ch[(ch > a) & (ch < b)]
        chain_pts = [a] + inner.tolist() + [b]
        line = [xy_at(c) for c in chain_pts]
        # drop consecutive duplicate vertices, then require ≥ 2 distinct
        dedup = [line[0]]
        for p in line[1:]:
            if p != dedup[-1]:
                dedup.append(p)
        if len(dedup) < 2:
            continue
        lvl = float(row.get(level_col, np.nan))
        lvl_out = round(lvl, 3) if np.isfinite(lvl) else None
        # NAME / CAPACITY = this segment's minimum-bank class, which is also
        # the Capacity of Segment-detail row k (segment k starts at point k).
        capacity = str(row.get("min_class", ""))
        polylines.append(dedup)
        records.append([
            k, capacity,
            str(result["reach"]), bank_tag, str(row[class_col]),
            capacity,                               # CAPACITY (= NAME)
            lvl_out, round(a, 2), round(b, 2),
            round(a - seg_start, 2), round(float(row["length"]), 2),
        ])

    if not polylines:
        return {"error": "No segments could be placed on the reach geometry "
                         "(chainage ranges may not overlap the coordinates)."}
    return {"fields": list(SHAPEFILE_FIELDS), "polylines": polylines, "records": records}


def features_to_shapefile_bytes(fields, polylines, records,
                                epsg: "int | None" = None,
                                prj_wkt: "str | None" = None) -> dict:
    """Encode polyline features as {"shp", "shx", "dbf", "prj", "cpg"} bytes."""
    shp_b, shx_b = _encode_shp_shx(polylines)
    dbf_b = _encode_dbf(fields, records)

    # Projection: an explicit WKT wins; otherwise look up the EPSG code.
    prj_bytes = None
    if prj_wkt:
        prj_bytes = prj_wkt.encode("utf-8")
    elif epsg is not None:
        wkt = _epsg_wkt(epsg)
        if wkt:
            prj_bytes = wkt.encode("utf-8")

    # Code page sidecar so GIS reads the .dbf as UTF-8.
    cpg_bytes = b"UTF-8"

    return {"shp": shp_b, "shx": shx_b, "dbf": dbf_b,
            "prj": prj_bytes, "cpg": cpg_bytes}


def _encode_shp_shx(polylines: "list") -> "tuple[bytes, bytes]":
    """Encode a list of polylines (each a list of (x, y)) into the raw bytes of
    an ESRI .shp main file and its .shx index, as a (shp, shx) tuple.

    Shape type 3 = PolyLine.  All coordinates are 2-D (no Z/M).
    """
    import struct

    def bbox(points):
        xsv = [p[0] for p in points]; ysv = [p[1] for p in points]
        return min(xsv), min(ysv), max(xsv), max(ysv)

    # overall bounding box
    all_pts = [p for line in polylines for p in line]
    gxmin, gymin, gxmax, gymax = bbox(all_pts)

    record_bodies = []          # content bytes (without the 8-byte record header)
    for line in polylines:
        n_pts = len(line)
        xmin, ymin, xmax, ymax = bbox(line)
        body = struct.pack("<i", 3)                       # shape type = PolyLine
        body += struct.pack("<4d", xmin, ymin, xmax, ymax)  # box
        body += struct.pack("<i", 1)                      # num parts
        body += struct.pack("<i", n_pts)                  # num points
        body += struct.pack("<i", 0)                      # part 0 start index
        for (x, y) in line:
            body += struct.pack("<2d", float(x), float(y))
        record_bodies.append(body)

    # .shp records: 8-byte header (record no [BE], content length in words [BE])
    shp_records = bytearray()
    shx_records = bytearray()
    offset_words = 50                                     # 100-byte header / 2
    for i, body in enumerate(record_bodies, start=1):
        content_words = len(body) // 2
        shp_records += struct.pack(">i", i)               # record number
        shp_records += struct.pack(">i", content_words)   # content length
        shp_records += body
        # .shx entry: offset (to record header) + content length, both BE words
        shx_records += struct.pack(">i", offset_words)
        shx_records += struct.pack(">i", content_words)
        offset_words += 4 + content_words                 # 8-byte header = 4 words

    def _header(file_len_words):
        h = struct.pack(">i", 9994)                       # file code
        h += struct.pack(">5i", 0, 0, 0, 0, 0)            # unused
        h += struct.pack(">i", file_len_words)            # total length in words
        h += struct.pack("<i", 1000)                      # version
        h += struct.pack("<i", 3)                         # shape type = PolyLine
        h += struct.pack("<4d", gxmin, gymin, gxmax, gymax)  # bbox X/Y
        h += struct.pack("<4d", 0.0, 0.0, 0.0, 0.0)       # Z/M min/max (unused)
        return h

    shp_len_words = (100 + len(shp_records)) // 2
    shx_len_words = (100 + len(shx_records)) // 2
    shp_bytes = _header(shp_len_words) + bytes(shp_records)
    shx_bytes = _header(shx_len_words) + bytes(shx_records)
    return shp_bytes, shx_bytes


def _encode_dbf(fields: "list", records: "list") -> bytes:
    """Encode attribute *records* into a dBASE III (.dbf) byte string.

    *fields* is a list of (name, type, length, decimals); *records* is a list
    of value-lists aligned with *fields*.  Character fields are left-justified,
    numeric fields right-justified; None / NaN become blanks.
    """
    import struct, datetime

    n_records = len(records)
    n_fields = len(fields)
    header_len = 32 + 32 * n_fields + 1
    record_len = 1 + sum(f[2] for f in fields)            # 1 = deletion flag

    today = datetime.date.today()
    out = bytearray()
    out += struct.pack("<B", 0x03)                        # dBASE III, no memo
    out += struct.pack("<3B", today.year - 1900, today.month, today.day)
    out += struct.pack("<i", n_records)
    out += struct.pack("<H", header_len)
    out += struct.pack("<H", record_len)
    out += b"\x00" * 20                                   # reserved

    for (name, ftype, length, dec) in fields:
        nm = name.encode("ascii", "replace")[:11]
        nm = nm + b"\x00" * (11 - len(nm))
        out += nm
        out += ftype.encode("ascii")                      # field type
        out += b"\x00" * 4                                # field data address
        out += struct.pack("<B", length)
        out += struct.pack("<B", dec)
        out += b"\x00" * 14                               # reserved
    out += b"\x0D"                                        # header terminator

    def _fmt(value, ftype, length, dec):
        if value is None or (isinstance(value, float) and not np.isfinite(value)):
            s = ""
        elif ftype == "N":
            s = f"{float(value):.{dec}f}" if dec else f"{int(round(float(value)))}"
        else:
            s = str(value)
        b = s.encode("ascii", "replace")
        if ftype == "N":
            b = b[:length].rjust(length, b" ")
        else:
            b = b[:length].ljust(length, b" ")
        return b

    for rec in records:
        out += b" "                                       # not deleted
        for (name, ftype, length, dec), value in zip(fields, rec):
            out += _fmt(value, ftype, length, dec)
    out += b"\x1A"                                        # EOF marker
    return bytes(out)


def shapefile_zip_bytes(shp_dict: dict, basename: str) -> bytes:
    """Bundle the shapefile components into a single .zip for download."""
    import io, zipfile
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(f"{basename}.shp", shp_dict["shp"])
        zf.writestr(f"{basename}.shx", shp_dict["shx"])
        zf.writestr(f"{basename}.dbf", shp_dict["dbf"])
        if shp_dict.get("prj"):
            zf.writestr(f"{basename}.prj", shp_dict["prj"])
        if shp_dict.get("cpg"):
            zf.writestr(f"{basename}.cpg", shp_dict["cpg"])
    return buf.getvalue()


def safe_name(name: str) -> str:
    """File-name-safe version of a reach name (same rule as the page uses)."""
    return "".join(c if c.isalnum() or c in "-_" else "_" for c in str(name))


def write_shapefile(shp_dict: dict, folder, basename: str) -> list:
    """Write the shapefile components to *folder*; returns the paths written.

    A component this export does not produce (e.g. no .prj without an EPSG) is
    removed if an earlier export left one under the same name, so a stale
    projection is never paired with new geometry.  If any existing component
    is locked (open in GIS/Excel) nothing is touched and PermissionError is
    raised, so a layer is never left half-replaced."""
    from pathlib import Path
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    exts = ("shp", "shx", "dbf", "prj", "cpg")
    for ext in exts:
        path = folder / f"{basename}.{ext}"
        if path.exists():
            open(path, "r+b").close()
    written = []
    for ext in exts:
        data = shp_dict.get(ext)
        path = folder / f"{basename}.{ext}"
        if data:
            path.write_bytes(data)
            written.append(str(path))
        elif path.exists():
            path.unlink()
    return written


def epsg_supported(epsg) -> bool:
    """True if a .prj can be written for *epsg* (see _EPSG_WKT)."""
    try:
        return _epsg_wkt(int(epsg)) is not None
    except (TypeError, ValueError):
        return False


BATCH_BANKS = ("min", "left", "right")


def batch_export_shapefiles(
    reaches: list,
    ari_files: list,
    xns_file_dict: dict,
    quantity: str,
    read_reach_profile,
    get_marker_levels_for_reach,
    outdir,
    banks=("min",),
    subdivisions: int = 5,
    epsg: "int | None" = None,
    prj_wkt: "str | None" = None,
    progress=None,
    time_index: "int | None" = None,
    read_all_profiles=None,
) -> dict:
    """
    Classify each of *reaches* and export its segments as shapefiles.

    Writes, for every bank in *banks* ("min", "left", "right"):
        <outdir>/per_reach/<reach>_capacity_<bank>.shp|.shx|.dbf|.prj|.cpg
        <outdir>/all_reaches_capacity_<bank>.shp|...   (every exported reach
                                                       in one layer, REACH field)
    plus <outdir>/shapefile_batch_log.csv with one row per reach.  Reaches whose
    file names would clash (e.g. "Sg A" / "Sg.A") get a numeric suffix; the
    log's File column gives the name used.

    *ari_files*, *time_index* and *read_all_profiles* are those of
    :func:`classify_overtopping` (``time_index=None``: the peak).  The reach
    geometry is taken from the first result file in *ari_files* that has planar
    coordinates for it.  *progress(i, n, reach)* is called before each reach.
    Nothing is raised: a failing reach is logged and skipped, and failures
    writing the merged layers or the log (e.g. a file open in GIS/Excel) are
    returned in "errors".  A ValueError from a bad *ari_files* mapping is logged
    per reach like any other failure.

    Returns {"log": DataFrame, "ok": [reaches], "skipped": [(reach, reason)],
             "merged": {bank: [paths]}, "per_reach_dir": str,
             "log_path": str | None, "errors": [str], "warnings": [str]}.
    """
    from pathlib import Path
    outdir = Path(outdir)
    per_reach_dir = outdir / "per_reach"
    banks = [b for b in BATCH_BANKS if b in set(banks)] or ["min"]

    merged = {b: {"polylines": [], "records": []} for b in banks}
    log_rows, ok, skipped, errors, warnings = [], [], [], [], []
    if epsg is not None and not prj_wkt and not epsg_supported(epsg):
        warnings.append(f"EPSG {epsg} is not in the built-in projection list (3375, 4326, 3857), "
                        "so no .prj was written - assign the coordinate system in GIS.")
    taken = set()
    n = len(reaches)

    for i, reach in enumerate(reaches, start=1):
        if progress is not None:
            progress(i, n, reach)
        row = {"Reach": reach, "Status": "", "Segments": 0, "Length (m)": 0.0,
               "Banks": "", "File": "", "Message": ""}
        try:
            result = classify_overtopping(
                reach, ari_files, xns_file_dict, quantity,
                read_reach_profile, get_marker_levels_for_reach,
                subdivisions=subdivisions, time_index=time_index,
                read_all_profiles=read_all_profiles,
            )
            if result is None:
                row.update(Status="Skipped", Message="no water level / bank data for this reach")
            else:
                seg = result["segments"]
                row["Segments"] = int(len(seg))
                row["Length (m)"] = round(float(seg["length"].sum()), 2)
                coords_df = None
                for f in ari_files:
                    coords_df = get_reach_coordinates(f["file_dict"], reach)
                    if coords_df is not None and not coords_df.empty:
                        break
                if coords_df is None or coords_df.empty:
                    row.update(Status="Skipped", Message="no planar (x, y) coordinates in the result files")
                else:
                    stem = candidate = safe_name(reach)
                    k = 1
                    while candidate.lower() in taken:
                        k += 1
                        candidate = f"{stem}_{k}"
                    taken.add(candidate.lower())
                    row["File"] = candidate
                    done, problems = [], []
                    for bank in banks:
                        try:
                            feats = segment_features(result, coords_df, bank)
                            if "error" in feats:
                                problems.append(f"{bank}: {feats['error']}")
                                continue
                            dropped = sorted(set(range(len(seg))) - {r[0] for r in feats["records"]})
                            if dropped:
                                problems.append(
                                    f"{bank}: {len(dropped)} segment(s), "
                                    f"{seg['length'].iloc[dropped].sum():.1f} m, lie outside the reach "
                                    "geometry and were not written")
                            shp = features_to_shapefile_bytes(feats["fields"], feats["polylines"],
                                                              feats["records"], epsg=epsg, prj_wkt=prj_wkt)
                            write_shapefile(shp, per_reach_dir, f"{candidate}_capacity_{bank}")
                        except Exception as exc:
                            problems.append(f"{bank}: {type(exc).__name__}: {exc}")
                            continue
                        merged[bank]["polylines"].extend(feats["polylines"])
                        merged[bank]["records"].extend(feats["records"])
                        done.append(bank)
                    row["Banks"] = ", ".join(done)
                    row["Message"] = "; ".join(problems)
                    row["Status"] = "OK" if done else "Skipped"
        except Exception as exc:
            row.update(Status="Error", Message=f"{type(exc).__name__}: {exc}")

        log_rows.append(row)
        if row["Status"] == "OK":
            ok.append(reach)
        else:
            skipped.append((reach, row["Message"]))

    merged_paths = {}
    for bank, feats in merged.items():
        if not feats["polylines"]:
            continue
        try:
            shp = features_to_shapefile_bytes(list(SHAPEFILE_FIELDS), feats["polylines"],
                                              feats["records"], epsg=epsg, prj_wkt=prj_wkt)
            merged_paths[bank] = write_shapefile(shp, outdir, f"all_reaches_capacity_{bank}")
        except Exception as exc:
            errors.append(f"merged {bank} layer not written - {type(exc).__name__}: {exc}")

    log = pd.DataFrame(log_rows, columns=["Reach", "Status", "Segments", "Length (m)", "Banks", "File",
                                          "Message"])
    log_path = outdir / "shapefile_batch_log.csv"
    try:
        outdir.mkdir(parents=True, exist_ok=True)
        log.to_csv(log_path, index=False)
    except Exception as exc:
        errors.append(f"log not written - {type(exc).__name__}: {exc}")
        log_path = None

    return {"log": log, "ok": ok, "skipped": skipped, "merged": merged_paths,
            "per_reach_dir": str(per_reach_dir), "log_path": str(log_path) if log_path else None,
            "errors": errors, "warnings": warnings}


# ──────────────────────────────────────────────────────────────────────────────
#  Small helpers
# ──────────────────────────────────────────────────────────────────────────────

def _safe_get(collection, key):
    try:
        return collection[key]
    except Exception:
        pass
    try:
        for el in collection:
            for a in ("name", "Name", "id", "Id"):
                if str(getattr(el, a, None)) == str(key):
                    return el
    except Exception:
        pass
    return None


def _first_attr(obj, names):
    for n in names:
        v = getattr(obj, n, None)
        if v is not None:
            return v
    return None


def _chainage_from_xy(xs, ys) -> list:
    """Cumulative planar distance along the vertices = synthetic chainage."""
    xs = np.asarray(xs, dtype=float)
    ys = np.asarray(ys, dtype=float)
    d = np.zeros(len(xs))
    if len(xs) > 1:
        seg = np.hypot(np.diff(xs), np.diff(ys))
        d[1:] = np.cumsum(seg)
    return d.tolist()


def _match_geo_row(gdf, reach_name):
    try:
        for col in ("name", "Name", "reach", "Reach", "id", "Id"):
            if col in getattr(gdf, "columns", []):
                hit = gdf[gdf[col].astype(str) == str(reach_name)]
                if len(hit):
                    return hit.iloc[0]
        # fallback: first row
        return gdf.iloc[0] if len(gdf) else None
    except Exception:
        return None


def _linestring_to_chainage_df(geom):
    try:
        xs, ys = geom.xy
        xs = list(xs); ys = list(ys)
        ch = _chainage_from_xy(xs, ys)
        return pd.DataFrame({"chainage": ch, "x": xs, "y": ys})
    except Exception:
        try:
            coords = list(geom.coords)
            xs = [c[0] for c in coords]; ys = [c[1] for c in coords]
            ch = _chainage_from_xy(xs, ys)
            return pd.DataFrame({"chainage": ch, "x": xs, "y": ys})
        except Exception:
            return None


# Exact GDM2000 / RSO West Malaysia (Peninsular) projection WKT (ESRI flavour).
# Datum = GDM2000 (D_GDM_2000, GRS 1980).  Projection = Rectified Skew
# Orthomorphic (RSO), West Malaysia.  Parameters match the project's reference
# .prj so coordinates are unchanged; only the CS/datum names are canonical.
# EPSG:3375 maps to this.
GDM2000_RSO_WEST_WKT = (
    'PROJCS["GDM_2000_RSO_West_Malaysia",'
    'GEOGCS["GCS_GDM_2000",'
    'DATUM["D_GDM_2000",SPHEROID["GRS_1980",6378137,298.257222101]],'
    'PRIMEM["Greenwich",0],UNIT["Degree",0.017453292519943295]],'
    'PROJECTION["RSO"],PARAMETER["scale_factor",0.99984],'
    'PARAMETER["azimuth",323.0257964666666],'
    'PARAMETER["longitude_of_center",102.25],'
    'PARAMETER["latitude_of_origin",4],PARAMETER["false_easting",804671],'
    'PARAMETER["false_northing",0],UNIT["Meter",1]]'
)
# Backwards-compatible alias.
GDM2000_PENINSULAR_WKT = GDM2000_RSO_WEST_WKT

# Minimal WKT for the projections most common in Malaysian H&H work + WGS84.
_EPSG_WKT = {
    4326: 'GEOGCS["WGS 84",DATUM["WGS_1984",SPHEROID["WGS 84",6378137,298.257223563]],'
          'PRIMEM["Greenwich",0],UNIT["degree",0.0174532925199433]]',
    3857: 'PROJCS["WGS 84 / Pseudo-Mercator",GEOGCS["WGS 84",DATUM["WGS_1984",'
          'SPHEROID["WGS 84",6378137,298.257223563]],PRIMEM["Greenwich",0],'
          'UNIT["degree",0.0174532925199433]],PROJECTION["Mercator_1SP"],'
          'UNIT["metre",1]]',
    # GDM2000 / RSO West Malaysia (metres) — standard for MIKE models here
    3375: GDM2000_RSO_WEST_WKT,
}

# Named projections offered in the UI → WKT string (None = omit .prj).
NAMED_PROJECTIONS = {
    "GDM2000 RSO West Malaysia (Peninsular)": GDM2000_RSO_WEST_WKT,
    "WGS 84 (EPSG:4326)":                     _EPSG_WKT[4326],
    "Web Mercator (EPSG:3857)":               _EPSG_WKT[3857],
}


def _epsg_wkt(epsg: int) -> "str | None":
    return _EPSG_WKT.get(int(epsg))