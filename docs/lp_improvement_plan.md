# Longitudinal Profile: flexible, report-ready graphs

**Roadmap item 1 (short term, 1 month) - plan, agreed 26 November 2026, implemented 2026-12-01.**
- The decisions are in section 9.

## How this plan was made: working backwards from the outcome

1. Write down what a modeller should be able to do at the end of the month (section 1) and
   how we will check it (section 2).
2. Walk through real report-figure tasks and note what blocks each one in today's page
   (section 3).
3. Check that against what users of other charting and modelling tools say (section 4).
4. Derive the features (section 5) and the technical pieces those features need (section 6).
5. Schedule the pieces in the reverse order of that derivation, foundations first, with a
   usable demo at the end of every week (section 7).

## 1. The outcome: the end-of-month release note, written in advance

> **Longitudinal Profile - adjust the graph directly**
>
> - **Drag what you see.** Bridge, kampung, town and road icons, their labels, the legend,
>   reference-line labels and chainage labels can all be dragged into place. A moved item
>   keeps its true chainage, and a thin leader line links it back when it is moved away.
>   Arrow keys nudge the selected item; Esc cancels a drag.
> - **Move a POI along the river** with Ctrl+drag: its chainage updates in the table.
> - **Double-click anything to format it** (or right-click > Format): line colour, line
>   type, width and markers; legend text, order, columns and frame; title, axis titles,
>   axis limits, tick spacing, gridlines and fonts; icon and label sizes.
> - **Edit the legend in place**: rename entries ("100 ARI" to "Q100 Existing"), hide or
>   reorder them, drag the legend anywhere.
> - **Experiment safely**: Ctrl+Z / Ctrl+Y, plus Reset layout and Reset styles.
> - **Nothing is lost on re-plot**: change scenarios, zoom in, re-run the model - positions
>   and styles stay.
> - **Save and reuse**: save the whole set-up (reach or path, scenario mapping, bridges,
>   POIs, styles, positions) to a file and reopen it next week; save a look as a style
>   template and apply it to other reaches and to Batch.
> - **Report-size export**: choose the size in cm and the DPI; the file is exactly what the
>   screen shows.

The same synthetic profile, drawn by today's code (top) and edited by hand in matplotlib to
show the target (bottom). The bottom figure is a mock-up, not working software:

![Today vs end-of-month mock-up](img/lp_outcome_mock.png)

## 2. How we will know it worked

| Check | Target |
|---|---|
| A colleague turns a raw profile with 2 bridges and 5 POIs into a report-ready figure | 5 minutes or less, with no PowerPoint/Excel touch-up (today's time measured in week 0) |
| Manual adjustments survive re-plot, scenario change, zoom, save/reopen and Batch | all of them |
| Dragging on a full-screen plot | smooth, no visible lag |
| Exported PNG/PDF compared with the screen, A5 to A3 | nothing jumps, nothing clipped |
| Default look | identical to today's reporting template until the user changes something |
| Packaging | no new third-party packages, so the exe build and distribution folder process stay as they are |

## 3. Report-figure tasks and what blocks them today

Feature numbers (F1...) refer to section 5.

| # | Task | What happens today | Needed |
|---|---|---|---|
| T1 | Two POIs 80 m apart: icons and names overlap | Icons sit in fixed lanes by type; the only workaround is to enter a false chainage | Drag icons and labels with a leader line (F1); auto-spread (F10) |
| T2 | A bridge name collides with a chainage or reference-line label | Label positions are computed and cannot be changed | F1 |
| T3 | The report needs "Q100 (Existing)" instead of "100 ARI" | Legend text comes from the fixed ARI list | Legend editing (F3) |
| T4 | The client wants the 100-year line red and dashed | Colours and line types are fixed in code (`STANDARD` in `lp_core.py`) | Series formatting (F2) |
| T5 | The axis must read "Water Level (m LSD)", or chainage in km | Axis titles are hard-coded | Axes formatting (F2) |
| T6 | Water levels are squeezed into the lower 40% of the plot | Fixed split between the line area and the icon band (`_LINES_TOP = 0.40`) | Adjustable split (F5) |
| T7 | Zoom into a 1 km stretch for a detail figure | Icons are placed in data coordinates for the full extent, so after zooming they sit outside the band or off-screen | Zoom-safe icon band (F5) |
| T8 | The model is re-run next week and the figure must be redone | Nothing is saved; bridges and POIs are retyped every session | Save/open set-up, re-applied on re-plot (F6) |
| T9 | 19 reaches must look identical in the report | Batch uses the fixed defaults and the same POI list for every reach | Style templates in Batch (F7); per-reach POI lists from Excel/CSV (F9) |
| T10 | The figure must be 16 cm wide at 300 dpi | Three export paths, three results: Save plot image (200 dpi, tight crop changes the size), toolbar Save (window size, 100 dpi), Batch (11 x 6 in, 150 dpi) | One export dialog (F8) |
| T11 | Chainage labels pile up where points are close (e.g. 2,400-2,500 m in the test test reach) | Fixed three-tier stagger only | Hide or drag single labels (F1); thinning (F10) |
| T12 | Show the bridge soffit and deck level | Bridges have a name and a chainage only | Structure levels (F11) |
| T13 | Show that the design level clears the banks or the bridge soffit by the required freeboard (e.g. 1 m above the 100-year level, 300 mm for drains) | Only constant horizontal reference lines | Freeboard lines (F12) |
| T14 | Show the worst case of several storm durations as one line | One line per result file | Envelope line (F13) |

## 4. What users say

Web research, 24 November 2026, from user forums, vendor support pages and HCI papers.
Reddit, Stack Overflow, G2 and Capterra blocked automated reading. Anything seen there only
as a search snippet is not cited.

### General charting tools (Excel, matplotlib, Plotly, Origin, GraphPad Prism, Grapher)

| Theme (strongest first) | What users report | What it means for the LP |
|---|---|---|
| **Edits lost on refresh** | Hand-placed labels and custom formatting vanish or jump when the chart gets new data or is redrawn: Excel ([Peltier](https://peltiertech.com/properties-follow-chart-data-point/), [ICAEW 2026](https://www.icaew.com/technical/technology/excel-community/excel-community-articles/2026/the-secret-setting-that-stops-charts-breaking)), Plotly's editable mode ([forum](https://community.plotly.com/t/allowing-users-to-edit-graph-properties-without-code-changes/72031)), a dragged matplotlib legend ([Stack Overflow](https://stackoverflow.com/questions/21021685/how-can-i-get-and-set-the-position-of-a-draggable-legend-in-matplotlib)). | Keep every edit in its own store, keyed to stable IDs (series, POI), and re-apply it after each re-plot. Flag edits whose POI no longer exists instead of dropping them (F6). |
| **Overlapping labels** | Excel has no fix, so people drag labels one by one and ask for automation ([Peltier](https://peltiertech.com/prevent-overlapping-data-labels-in-excel-charts/), [Microsoft community](https://techcommunity.microsoft.com/discussions/excelgeneral/overlapping-labels-in-stacked-bar-charts/3906073)). In dense matplotlib plots the wrong label got picked up ([matplotlib #7894](https://github.com/matplotlib/matplotlib/pull/7894)). Prism snaps text but lets a key suspend snapping ([GraphPad](https://www.graphpad.com/support/faq/how-to-turn-off-automatic-snapping)). | Dragging with leader lines; the topmost item is picked and kept for the whole drag (F1). Auto-spread that leaves pinned labels alone (F10). |
| **Legend control** | Legend order locked to plot order, a complaint from 2009 to 2023 ([Peltier](https://peltiertech.com/order-of-legend-entries-in-excel-charts/), [Plotly](https://community.plotly.com/t/customizing-the-order-of-legends/12668)). In matplotlib's Qt editor, hidden lines stay in the legend and restyled lines keep old swatches ([mailing list](https://mail.python.org/pipermail/matplotlib-devel/2023-November/001492.html), [forum](https://discourse.matplotlib.org/t/figure-options-dialog-does-not-update-the-legend/15673)). | Rename, hide and reorder entries independently of draw order; swatches always rebuilt from the current styles (F3). |
| **Click the element to edit it** | Origin, Prism and Grapher are praised for this. Complaints are about options hidden behind icons ([Microsoft Q&A](https://learn.microsoft.com/en-us/answers/questions/5320308/change-size-of-data-point-in-excel-365-chart)) and restyling 50+ series one at a time ([Microsoft community](https://techcommunity.microsoft.com/discussions/excelgeneral/excel-charts-has-lost-so-much-functionality-since-excel-2003-no-more-value-using/4112702)). | Double-click or right-click opens that element's panel with live preview; one change can apply to several selected items (F2). |
| **Style templates** | Excel templates drop titles, axis labels and axis bounds; Prism copies axis ranges only when they were set manually ([Microsoft Q&A](https://learn.microsoft.com/en-us/answers/a/9944192), [Microsoft community](https://techcommunity.microsoft.com/t5/excel/simultaneous-formatting-of-multiple-charts/td-p/3066342), [GraphPad](https://www.graphpad.com/support/faq/when-i-use-andquotmagicandquot-to-make-graphs-consistent-the-axis-range-and-intervals-dont-change)). | Named templates where you tick what to apply; each axis remembers whether it is automatic or fixed; apply to all reaches in one go (F7). |
| **Export for reports** | Users can't get an exact size at 300 dpi and rebuild charts in other tools ([Microsoft community](https://techcommunity.microsoft.com/discussions/excelgeneral/printing-excel-chart-in-high-quality/4280202)). Downloads don't match the screen ([Plotly](https://community.plotly.com/t/downloaded-plot-looks-nothing-like-it-does-on-the-web-page/31987)). The legend shifts when export DPI differs from the page ([Origin](https://docs.originlab.com/quick-help/keep-legends-position-size/)). | Size in cm, fonts in pt, DPI; the page preview equals the file (F8). matplotlib 3.11, the version pinned for the exe, accepts figure sizes in cm (checked). |
| **Undo** | Prism's Cancel does not undo Apply ([GraphPad](https://graphpad.com/guides/prism/latest/user-guide/the_format_graph_and_format_ax.htm)). Origin keeps 100 undo levels ([Origin](https://docs.originlab.com/quick-help/increase-number-undo/)). matplotlib's Back/Forward only cover zoom and pan. | Undo/redo for drags and edits, one drag = one step; reset one item or everything (F4). |
| **Precision and crowding** | Dragging is good for rough placement but weak for exact values, so pair it with numeric entry ([Nielsen Norman Group](https://www.nngroup.com/articles/direct-manipulation/)). Small click targets hurt in chart-authoring tools ([Satyanarayan et al. 2020](https://ar5iv.arxiv.org/html/1907.13568)). | Numeric x/y position fields; a list of elements with show and lock toggles (F2). |
| **Fixed plot area** | Office charts resize the plot area whenever the title or legend changes, so figures don't line up ([Microsoft Q&A](https://learn.microsoft.com/en-us/answers/questions/4871132/charts-positioning-plot-area-vs-chart-area)). | A fixed axes box in cm in page mode, so every reach's figure lines up (F7, F8). |
| **Lag** | Full redraws cause lag. Blitting fixes it but can break toolbar pan and zoom ([forum](https://discourse.matplotlib.org/t/extreme-navigation-slowness-for-subplots/16126), [forum](https://discourse.matplotlib.org/t/pan-zoom-cant-work-with-blitting/17857)). | Redraw only the moving item, then everything on release; dragging is off while Pan/Zoom is on (section 6). |

The Hanpuku paper ([Bigelow et al. 2016](https://vdl.sci.utah.edu/publications/2016_infovis_hanpuku)) argues that regenerating a
chart should merge the user's manual edits back in instead of discarding them. That is the
"override store" in section 6.

### Hydraulic modelling tools (HEC-RAS, MIKE+, InfoWorks ICM, Flood Modeller, SWMM/PCSWMM, TUFLOW, 12d)

| Theme (strongest first) | What users report | What it means for the LP |
|---|---|---|
| **Figures finished outside the modelling tool** | Modellers copy long-section data into Excel, CAD, GIS or R, or label printouts by hand. Examples: HEC-RAS profile data copied out manually ([RAS Solution forum](https://therassolution.kleinschmidtgroup.com/the-ras-solution-forum/topic/profile-lines-plottable-exportae/)); a MIKE 1D user scripting bank levels to draw their own profile ([mikeio1d #60](https://github.com/DHI/mikeio1d/discussions/60)); TUFLOW and Flood Modeller documenting Excel as the route ([TUFLOW wiki](https://wiki.tuflow.com/MI_1D_Result_Viewer), [Flood Modeller](https://help.floodmodeller.com/docs/the-long-section-plot-urban-results)); InfoWorks users labelling PDFs by hand and calling the print layout basic ([idea 124](https://innovyzefeedback.autodesk.com/ideas/INWAPRO-I-124), [idea 617](https://innovyzefeedback.autodesk.com/ideas/IWICM-I-617)). USACE and FEMA staff wrote separate tools just for report profiles ([razviz](https://github.com/mpdougherty/razviz), [RASPLOT](https://www.fema.gov/sites/default/files/2020-07/rasplot-tutorial-2.1.0.txt)). | This is the target in section 2: the figure is finished inside the app. |
| **Label clutter** | ICM users move overlapping long-section labels by hand and ask for automatic spacing without crossing leader lines ([idea 310](https://innovyzefeedback.autodesk.com/ideas/IWICM-I-310)). 26 votes for control of decimal places and editable axis labels ([idea 116](https://innovyzefeedback.autodesk.com/ideas/IWICM-I-116)). | F1, F10; number formats in F2. |
| **Comparing scenarios** | ICM long sections show only two simulations; 46 votes to lift that ([idea 392](https://innovyzefeedback.autodesk.com/ideas/IWICM-I-392)). Users want the maximum over several storm durations without merging results elsewhere ([idea 663](https://innovyzefeedback.autodesk.com/ideas/IWICM-I-663)). | The LP already plots any number of ARIs. Add an envelope line (F13). |
| **Consistency across many plots** | HEC-RAS saves default line styles but not profile scaling ([HEC-RAS manual](https://www.hec.usace.army.mil/confluence/rasdocs/rasum/6.1/viewing-results/cross-sections-profiles-and-rating-curves/graphical-plot-options)). ICM users merge PDFs with outside tools ([idea 107](https://innovyzefeedback.autodesk.com/ideas/IWICM-I-107)). A 64 km section needed a custom sheet ([12d forum](https://forums.12dmodel.com/viewtopic.php?p=8533)). | Templates include axis settings (F7); Batch; paging for long reaches (F17, backlog). |
| **CAD hand-off** | Users ask for DWG export with one layer per element, e.g. banks and flood level ([idea 653](https://innovyzefeedback.autodesk.com/ideas/IWICM-I-653)). PCSWMM tags each component in its CAD export ([CHI](https://www.chiwater.com/Home/blog/65791/pcswmm-supports-multiple-profiles-and-autocad-profile-exporting)). | SVG with one named group per element now (F8). DXF later, because it needs a new package. |

**What other tools already offer:**
- Saved layouts: MIKE+ `*.profileplot` files, Flood Modeller `.psf` files with batch image export, InfoWorks ICM settings, TUFLOW Viewer styles remembered per plot type, 12d plot parameter files.
- Labels tied to chainage or objects: ICM callout labels that can be dragged, stay attached and save as label lists; MIKE+ custom text labels saved to file; HEC-RAS "land marks" under the invert.
- Style editing: series on/off, colours, line types, names, legend position (HEC-RAS, Flood Modeller, TUFLOW Viewer).
- A data table under the plot: MIKE+, 12d, InfoDrainage.
- Flipping the flow direction: ICM, InfoDrainage.

Sources: [HEC-RAS](https://www.hec.usace.army.mil/confluence/rasdocs/rasum/6.1/viewing-results/cross-sections-profiles-and-rating-curves/graphical-plot-options), [MIKE+](https://docs.mike-plus.dhigroup.com/en/2026/ModelManager/ModelManager_Results_Presentation/Profile_Plots/), [Flood Modeller](https://help.floodmodeller.com/docs/long-section-selection-window-river-results), [InfoWorks ICM](https://help2.innovyze.com/infoworksicm/Content/HTML/ICM_IN_IL/Displaying_Custom_Labels_on_the_Long_Section.htm), [TUFLOW Viewer](https://wiki.tuflow.com/TUFLOW_Viewer_-_Customising_The_Plotting_Styles).
So draggable, chainage-anchored labels and saved layouts are standard in commercial tools.

**Report conventions in Malaysia (JPS) and elsewhere:**
- **JPS guideline for basement car-park flood protection**
  ([PDF](https://www.water.gov.my/jps/resources/auto%20download%20images/5840fb1d41ec3.pdf)).
  Drain and stream long sections must show existing and proposed bank levels on both banks,
  invert levels, the top water level for the required ARI, chainages, drain types, and
  incoming drains with their invert levels. Its worked example uses mRL and checks a level
  1 m above the 100-year ARI.
- **JPS stormwater submission checklist**
  ([copy hosted by a Kedah council](https://pbt.kedah.gov.my/wp-content/uploads/2021/09/MPLBP-Annex-B-JPS.pdf)):
  - water-level profiles for the design ARI and the 100-year ARI;
  - at least 300 mm freeboard for drains and culverts;
  - existing ground drawn as a broken line, invert levels and gradients;
  - culverts labelled with ID, size, type and slope;
  - survey scales of 1:100 vertical and 1:1,000 horizontal.
- **Bridge soffit at least 1.0 m above the 100-year level** is quoted from JKR bridge guidance,
  but only from secondary copies; it needs checking against the original.
- **FEMA flood profiles** show the 1% event together with the 10, 4, 2 and 0.2% events, plus
  streambed, bridges, culverts, dams and weirs ([FEMA](https://emilms.fema.gov/is_0274/groups/92.html)).

For the LP this means:
- freeboard lines (F12) and structure levels (F11);
- an optional broken-line style for existing ground;
- editable axis titles, so "mRL" or "m LSD" can be shown as the report requires (F2).

### Design principles taken from this

1. **Edits are data**: stored separately, re-applied after every re-plot, saved with the
   set-up.
2. **Drag for rough placement, numbers for precision**: both write to the same store.
3. **Click the thing to edit the thing.** No settings hidden in menus.
4. **Everything is reversible**: undo, reset item, reset all.
5. **Consistency at scale**: templates, a fixed plot box, Batch.
6. **What you see is what you export.**
7. **Smart defaults first, manual override second**: automatic layout, then drag.

## 5. Features for the month

### Must

| # | Feature | Done when |
|---|---|---|
| F1 | **Drag and drop on the plot.** Icons and their name/note labels, bridge labels, legend, reference-line labels, single chainage labels. Leader line from a moved item to its true position (automatic beyond a few mm, can be switched off per item). Arrow keys nudge 1 pt, Shift+arrow 10 pt; Esc cancels. Hand cursor on hover, outline on the selected item. Ctrl+drag moves a POI or bridge along the river (chainage snaps to 1 m and updates the table). The topmost item under the cursor is picked and kept for the whole drag; any item can be locked. Dragging is paused while the toolbar's Pan or Zoom is on. | Every element type can be dragged and nudged; positions survive re-plot, zoom, save/reopen and Batch. |
| F2 | **Format anything.** Double-click, or right-click > Format, opens the Format panel for that element. *Series:* legend text, colour (picker plus the standard palette), line type (solid, dash, dot, dash-dot, dash-dot-dot), width, markers, show/hide, show in legend, draw order. *Axes:* title, axis titles, x/y limits (auto or fixed), tick spacing, number format (decimal places, thousands separator), major/minor grid. *Icons and labels:* icon size, font size, bold, colour, exact x/y position. *Figure:* one font family for all text, white or transparent background. The panel also lists every element, with show and lock toggles, for items that are hard to click. Ctrl+click selects several items so that one change applies to all of them. | Each property changes on screen at once and is carried into exports, saved set-ups and undo. |
| F3 | **Legend editing.** Rename entries in place, reorder, hide; columns, font size, frame, title; position presets (bottom, right, top, inside, hidden) plus free drag. Legend swatches always match the current line styles. Optional key entries for the icons (Bridge, Kampung, Town, Road crossing). | The legend can be made to match a report's wording without leaving the app. |
| F4 | **Undo/redo and reset.** Ctrl+Z / Ctrl+Y and toolbar buttons for every move and format change; one whole drag counts as one step. Reset one item, reset layout (positions only) and reset styles (back to the reporting template). | 50 steps of undo across mixed moves and format changes, with no drift. |
| F5 | **Plot-area layout.** Adjustable split between the line area and the icon band (drag the divider or type a %). Icon lanes stay fixed to the band, so zoom and pan keep icons visible while x still follows chainage. Option to turn lanes off and place icons next to the lines. | Zoomed detail figures keep their icons; water levels can use most of the height. |
| F6 | **Save and open the set-up** (a .json file): reach or path, scenario-to-ARI mapping (by file name), xns file, title, bridges, POIs, reference lines, styles, positions and export settings. Opening re-plots and re-applies everything. Missing result files are reported, not fatal. Edits whose POI or series no longer exists are listed, not silently dropped. | A set-up saved today reopens next week with the same figure. |
| F7 | **Style templates.** Save the current look (styles, fonts, legend, axis formats, figure size - not positions or POIs) as a named template; apply it to the current plot or use it in Batch. You tick what a template applies (line styles, fonts, legend layout, icon set, axis ranges, figure size). Each axis remembers whether it is automatic or fixed. Built-ins: "Reporting template" (today's look) and "Plain". | Batch output for all reaches uses the chosen template. |
| F8 | **Export dialog.** Size presets (A4/A3, landscape/portrait, report text width) or custom cm; DPI 150/300/600; PNG, PDF or SVG; optional transparent background. A page-preview mode gives the screen the export's proportions. Single export, Batch and the toolbar Save all go through it. A fixed plot-area size in cm makes every reach's figure line up. SVG files have one named group per element, for anyone finishing in CAD or Illustrator. The native Excel chart uses the user's series colours and line types, and the Excel export also lists the bridges and POIs. | The exported file has exactly the requested size and matches the screen. |

### Should (stretch goals, built in this order if weeks 1-3 finish early)

| # | Feature |
|---|---|
| F9 | Bridge/POI table import and export (Excel/CSV: reach, name, chainage, type, note, and soffit/deck levels if used); per-reach lists for Batch; paste from the clipboard. |
| F10 | Auto-arrange: one click spreads overlapping icons and labels without crossing leader lines, leaving locked items alone, as a starting point for manual tweaks; chainage-label thinning. |
| F11 | Structure levels: bridge soffit and deck (and culvert obvert) drawn as a block at the chainage, with a legend entry. |
| F12 | Freeboard lines: any series plus an offset (e.g. 100 ARI + 1.0 m, or + 300 mm for drains) drawn as a line, with the clearance to bank or soffit labelled. |
| F13 | Envelope line: the maximum of selected result files (e.g. several storm durations) as one series. |

### Could (backlog for the next cycle)

- F14 More POI types and custom icons from a user PNG (weir, culvert, gauging station, pump
  house, tidal gate).
- F15 Free text boxes and arrows anywhere on the plot.
- F16 Chainage options: start offset (e.g. CH 12,500), km units, reversed flow direction,
  drawing scales (e.g. H 1:1,000, V 1:100).
- F17 Long reaches split into pages at one consistent scale.
- F18 A data table under the plot (chainage, bed, banks, water levels), as in MIKE+ and 12d.
- F19 DXF export with one layer per element. This needs a new package (e.g. ezdxf), so it
  also changes the exe build.

### Not this month

- A different plotting library or web/Plotly charts: matplotlib stays, which keeps packaging
  risk at zero.
- Animation of water levels over time along the profile.
- Multi-panel figures (e.g. profile plus cross-sections).
- Bridge/POI annotations inside the native Excel chart (Excel charts have no equivalent).

## 6. Technical approach

### Today, from the code

- `lp_core.plot_profile()` draws everything in one pass from fixed tables (`STANDARD`
  styles, `_LANE` icon lanes, `_ICON_ZOOM`). The page clears and rebuilds the figure on
  every Plot.
- Bridges and POIs live only in the entry rows on the page; nothing is saved anywhere in the
  app.
- The plot uses matplotlib's standard Tk toolbar (pan, zoom, subplot spacing, save). There
  is no element editing: matplotlib's "figure options" editor exists only for Qt.
- `MplPanel.draw()` runs `tight_layout()` on every draw, so moving the legend outside the
  axes would make the whole plot jump.

### Design

Keep *what is drawn* (the profile table), *how it looks* (a style and layout "spec") and
*what the user changed* in separate places:

```
profile table (data) + LP spec (JSON: styles, legend, axes, items, positions, export)
                  \     /
             renderer (lp_core) --> artists + item-id map --> interaction layer
                                                              (select, drag, nudge, format)
                                                                        |
             spec updated  <--------------------------------------------+
             (undo stack, save/open, templates, Batch)
```

1. **`lp_spec.py`**: the spec as plain dataclasses saved as versioned JSON. Its defaults
   reproduce today's reporting template. It also holds the style templates and the undo
   stack.
2. **`lp_render.py`**: `render_profile(ax, df, spec)` draws from the spec and returns a
   Registry (item id -> artists and how each may be moved).
   - Every item has an anchor (chainage, plus a level or a lane) and a user offset in
     points, so positions stay right at any zoom, window size or export size.
   - The module also holds the page layout (fixed margins in cm) and the file export used by
     the screen, single exports and Batch.
   - `lp_core.plot_profile()` remains as a thin wrapper around it.
3. **`lp_interact.py`**: the interaction layer, on matplotlib's mouse and key events.
   - Hit-testing; when lines are close together, the nearest line wins.
   - Dragging with blitting; a selection outline.
   - Ctrl+drag along the river; nudge keys; Esc.
   - A right-click menu, and double-click to open the Format panel.
   - Paused while Pan/Zoom is on.
4. **`lp_page_panel.py`**: the figure shown as a fixed-size page (cm) scaled to the window.
   The toolbar's Save goes to the export dialog. A zoom or pan is stored in the spec, so
   exports match the screen.
5. **`lp_edit.py` + `lp_format_panel.py`**: every Format-panel edit as a plain function, and
   the panel built from a fields table. The colour picker is Tk's colour chooser.
6. **`lp_files.py`**: set-up files, style templates in a configurable (shared) folder, and
   the bridge/POI tables.
7. **`lp_arrange.py`**: Auto-arrange (F10), and thinning of chainage labels.

