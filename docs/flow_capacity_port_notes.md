# Flow Capacity engine port - notes for the export-module and page ports

Engine: `utils/flow_capacity.py` (rebuilt on the Streamlit engine,
`reference/utils/flow_capacity.py`, copied unchanged to
`tests/baseline/streamlit_flow_capacity.py` as the regression oracle).
Tests: `tests/test_logic.py` (all pass). The originally shipped module is kept in
`tests/baseline/flow_capacity_original.py`.

## 1. The model in one paragraph

A result file represents a **design event**. The user maps each file to an event
("10-year", "100-year CCF"); the capacity **band** is derived, never typed. Nine
events form one ladder (rank 0..8):

    2 < 5 < 10 < 20 < 50 < 100 < 200 < 100CCF < 200CCF

Event of rank *i* **closes** band *i*: a bank first overtopped by it falls in that
band. Ladder bands (`ALL_ARI_CLASSES`, 10):

    0 "< 2-year ARI"  1 "2-5 year ARI"  2 "5-10 year ARI"  3 "10-20 year ARI"
    4 "20-50 year ARI"  5 "50-100 year ARI"  6 "100-200 year ARI"
    7 "200-year ARI - 100-year CCF"  8 "100-year CCF - 200-year CCF"  9 "> 200-year CCF"

Rule (unchanged from the reference): walk mapped events frequent -> rare, the first
whose peak level `>= bank` closes the band (first-crossing = monotonic envelope, so
inconsistent files never overstate capacity). Nothing overtops and the largest
mapped event had a level -> the **open top band** above the largest mapped event,
under its own label. Hit event not adjacent to the previously-checked mapped event
(gap, or no 2-year run so the floor is unknown, or a NaN level) -> `Indeterminate`.

**Scale.** No CCF event read -> **standard scale**, 8 bands, band 7 is the open
"> 200-year ARI": output is *identical* to the Streamlit module (tested on all 19
reaches: segments, points, summary, wl bands, QA reports, shapefile bytes, plus
no-200 / no-2yr / gap mappings). Any CCF event read -> **CCF scale**, 10 bands.

## 2. Registry API (names, ids, labels)

| Name | Meaning |
|---|---|
| `DESIGN_EVENTS` | tuple of `DesignEvent(id, years, name, short, tag, closes, bounds_band, column, scenario, base)` in rank order |
| ids | `2,5,10,20,50,100,200` (ints), `"100CCF"`, `"200CCF"` (str) |
| `ARI_EVENTS`, `CCF_EVENTS`, `ALL_EVENTS` | id tuples (7 / 2 / 9). `EVENT_INDEX` = id -> rank |
| `STANDARD_ARI_CLASSES` (8), `ALL_ARI_CLASSES` (10), `TAG_LADDER` (10, "< 2-year ARI" + every tag) | band lists |
| `SCALE_STANDARD="standard"`, `SCALE_CCF="ccf"`, `ari_scale(labels)`, `ladder_classes(scale)`, `scale_events(scale)` | scale helpers (`ari_scale` takes file tags) |
| `event_name(e)` "100-year CCF", `event_short(e)` "100-yr CCF", `event_years(e)`, `event_rank(e)`, `is_ccf_event(e)`, `bounds_band(e)` (True for all), `ccf_event_for(years)`, `is_ccf_base_pair(lo,hi)`, `ccf_check_phrase()` | as reference |
| `closing_band(e)` | what the event selector shows: `"{event} event -> {closing_band}"`. 2 -> "< 2-year ARI", 200 -> "100-200 year ARI", 100CCF -> "200-year ARI - 100-year CCF", 200CCF -> "100-year CCF - 200-year CCF" |
| `band_for_event(e)` | the internal **tag** (= file label, column `wl::<tag>`): 2->"2-5 year ARI" ... 200->"> 200-year ARI", 100CCF->"100-year CCF - 200-year CCF", 200CCF->"> 200-year CCF" |
| `event_for_band(tag)` | inverse; also accepts the old tag "200-year ARI - 100-year CCF" -> 200; unknown -> None |
| `guess_event_from_name(name)` | auto-guess from a filename -> id or None (`Q100CCF.res11`->`"100CCF"`, `Q50CCF`->None) |
| `mapped_events(labels)`, `unmapped_events(events_or_labels)` | events implied by tags; ladder gaps between smallest and largest mapped (ids) |
| `class_index(label)`, `capacity_meets(label, event)` | band position (None for Indeterminate/No bank data/Outside); True/False if a band has capacity for a design event (`class_index > event_rank`). For the open top band only meaningful if event rank <= largest mapped event, else "not assessed" |
| `top_band_index(events)`, `top_band_label(events)`, `band_bounds(i, scale)`, `resolvable_bands(events)` | `resolvable_bands` returns one bool per band of the events' scale (8 or 10) |
| Labels | `INDETERMINATE_LABEL="Indeterminate"`, `NO_DATA_LABEL="No bank data"`, `OUTSIDE_EXTENT_LABEL="Outside model extent"` |

### How a UI maps files to events
Offer `[None] + list(ALL_EVENTS)`; display `f"{event_name(ev)} event -> {closing_band(ev)}"`.
Pre-select with `guess_event_from_name(file_name)`. Build `ari_files` as
`[{"label": band_for_event(ev), "file_dict": fd}, ...]` (or `{"event": ev, "file_dict": fd}`).
One file per event: mapping an event twice raises `ValueError`. Any order is fine.

## 3. CCF representation (decision 1) and every intentional change vs the reference

1. **CCF events are bounding events.** `DesignEvent.bounds_band` is True for all
   (field and `bounds_band()` kept so reference callers work; code that branched on
   it for "CCF leaves the table unchanged" must be removed). `_classifying_labels`
   removed; no function skips CCF runs any more.
2. **Two new events' tags/closing bands**: 100CCF tag "100-year CCF - 200-year CCF",
   closes "200-year ARI - 100-year CCF"; 200CCF tag "> 200-year CCF", closes
   "100-year CCF - 200-year CCF". The 200-year keeps tag "> 200-year ARI".
3. **Summary table**: 8 rows (standard scale) or 10 rows (CCF scale), then optional
   `Indeterminate` / `No bank data` rows, `Total`, optional `Outside model extent`.
   Unresolvable bands (`resolvable_bands`) are NaN. With 100CCF the largest event
   the open top band is "100-year CCF - 200-year CCF" (keeps its label, like
   "100-200 year ARI" when the 200-year is missing); "> 200-year CCF" is then NaN.
   This replaces the earlier desktop's "> 100-year CCF".
4. **`points_ari_wl`** columns = `TAG_LADDER[:8 or 10]`. CCF events are ordinary
   anchors, filled/interpolated along the ladder like the standard events (the
   reference left unread CCF columns out and never filled them). Detail-CSV column
   names stay `DesignEvent.column` (`100ARI_CCF`, `200ARI_CCF`); export code:
   `for ev in DESIGN_EVENTS: if ev.tag in wl_bands.columns: detail[ev.column] = wl_bands[ev.tag]`
   works unchanged (CCF columns exist only on the CCF scale).
5. **`coverage()`** keys as reference plus `scale`, `classes`. `events` now includes CCF
   events; `missing_events` = events of the scale not read (standard scale: the
   standard ones, so identical to the reference); `has_ceiling` = rarest event of
   the scale read (200, or 200CCF on the CCF scale); `top_band` can be a CCF band.
   Export manifest: "Criteria resolved" should be `n_resolved/len(cov["classes"])`,
   not `/len(STANDARD_ARI_CLASSES)`.
6. **`monotonicity_report`**: unchanged, compares the standard events only.
   **`ccf_consistency_report`**: same result shape and checks (`LEVEL_CHECKS`); its
   text now says CCF runs affect classification. The informational 200 -> 100CCF
   check stays informational (`below_200`, not counted against `clean`): real data
   (the test model) has Q100CCF/Q200CCF peaks below Q200 on most reaches;
   first-crossing keeps capacity safe there. Page text that said CCF runs are
   "placed in > 200-year ARI" must change.
7. **`ccf_level_inversions(result, tol)`** kept from the earlier desktop work and
   reimplemented on the events: `[]` on the standard scale, else one dict per mapped
   CCF event that has earlier events: `event` ("100-year CCF"), `event_id`, `below`
   ("200-year" or None), `below_id`, `n_segments`, `n_inverted`, `length_m`, `max_drop_m`.
8. **`classify_overtopping`**: returns a result even when only CCF files are
   readable (they classify; with no floor a bank they top is `Indeterminate`).
   Accepts `{"event": id}` instead of `"label"`; labels are normalised to canonical
   tags; a duplicate event raises `ValueError` (reference silently overwrote).
   Result gains `"scale"`. A CCF level that is NaN where the standard levels exist
   (CCF profile does not reach that chainage, e.g. SBADIN) gives `Indeterminate`
   for banks the 200-year does not top (reference lumped them in "> 200-year ARI").
9. **Peak default**: `time_index=None` = peak (pass `read_all_profiles=loaders.read_all_reach_profiles`
   for the exact peak; without it ~40 timesteps are sampled). The earlier desktop
   engine used `time_index=-1` for "peak"; now `-1` means each file's last timestep.
10. **Shapefile**: attributes come from `result["segments"]["min_class"]` (reference
    behaviour; the earlier desktop read `result["points"]["min_class"]`). Bytes equal
    the reference's. `points` no longer carry `left_class/right_class/min_class`;
    use `segments`.

## 4. Result dict (`classify_overtopping`)

```
{"segments": DataFrame[ch_start, ch_end, ch_mid, length, left_bank, right_bank,
                       wl::<tag>..., left_class, right_class, min_bank, min_bank_side, min_class],
 "points":   DataFrame[chainage, cum_dist, length, is_xsection, bed, left_bank, right_bank,
                       min_bank, min_bank_side, wl::<tag>...],
 "ari_labels": [tags used, ladder order, CCF included], "failed_labels": [tags unreadable],
 "reach": str, "scale": "standard" | "ccf"}   # or None
```
Class strings are band labels or the three special labels above. `summarise_capacity(result)`
columns: ARI Class, {LB,RB,MB} x {Length (km), %, Cumulative %}.

## 5. Other public functions

`build_points`, `build_segments`, `get_reach_coordinates`, `summarise_capacity`,
`outside_extent_km`, `coverage`, `monotonicity_report`, `ccf_consistency_report` as above.
Shapefile: `segments_to_shapefile_bytes(result, coords_df, bank, epsg, prj_wkt)`,
`segment_features`, `features_to_shapefile_bytes`, `SHAPEFILE_FIELDS`, `shapefile_zip_bytes`,
`write_shapefile`, `safe_name`, `epsg_supported`, `NAMED_PROJECTIONS`, `GDM2000_RSO_WEST_WKT`.
`batch_export_shapefiles(reaches, ari_files, xns, quantity, read_reach_profile, get_marker_levels, outdir,
banks=("min",), subdivisions=5, epsg=None, prj_wkt=None, progress=None, time_index=None,
read_all_profiles=None)` - outputs unchanged (`per_reach/<name>_capacity_<bank>.*`,
`all_reaches_capacity_<bank>.*`, `shapefile_batch_log.csv`; return dict keys unchanged).
Not ported (reference has them in `capacity_export.py`): styled Excel/PNG, batch tables, manifest.

## 6. Removed or renamed public names (earlier desktop engine -> now)

| Old | Now |
|---|---|
| `ari_sort_key(label)` | removed; rank by event: `event_rank(event_for_band(tag))`, or `class_index(band)` for classes |
| `BELOW_FLOOR_LABEL`, `SELECTABLE_ARI_BANDS`, `ALL_SELECTABLE_ARI_BANDS`, `ALL_ARI_LABELS`, `CCF_ARI_BANDS`, `CCF_ARI_CLASSES` | removed; use `ALL_EVENTS`/`closing_band` for selectors, `ALL_ARI_CLASSES`/`ladder_classes` for bands |
| `event_for_label(label)` (returned "100-year") | `event_for_band(tag)` returns the id; `event_name(id)` for the text |
| `beyond_class(result)` | `top_band_label(mapped_events(result["ari_labels"]))` (or `coverage(result)["top_band"]`) |
| `unmapped_events(labels)` returned names | same name, accepts ids or tags, returns ids |
| `ari_scale(labels)`, `SCALE_*`, `result["scale"]` | kept (tags as input) |
| `ccf_level_inversions` | kept, extra keys (`event_id`, `below_id`), takes event ids from tags |
| `_class_below`, `_beyond_label`, `_CCF_*` privates | gone |
| tag `"200-year ARI - 100-year CCF"` for the 200-year file | canonical tag is "> 200-year ARI"; the old one is still accepted on input |
| class `"unknown"` | `"No bank data"` |
| class `"> 100-year CCF"` | `"100-year CCF - 200-year CCF"` (open top band when 100CCF is largest) |
| `ari_files[i]["ari"]` | ignored |
| `points[...]["left_class"/"right_class"/"min_class"]` | gone (use segments) |
| `time_index=-1` meaning peak | `time_index=None` is the peak; `-1` = last timestep |
