# MIKE Results Analyzer - Desktop Edition

A native desktop rewrite of the Streamlit app, built with **CustomTkinter**.
Same underlying analysis logic (`utils/loaders.py`, `flow_capacity.py`,
`processors.py`, `xns_editor.py` are carried over unchanged) - just a real
desktop window instead of a browser + bundled-Python launcher.

Why this exists: the Streamlit version needed a ~1GB bundled Python
distribution, a batch-file launcher, and was fragile on cloud-synced drives
(OneDrive, etc.) and paths containing special characters. This version is a
normal Python application - install once, run with one command, no browser,
no port, no launcher scripts.

## Install

Requires Python 3.10+ (a normal install of Python, not embedded/portable).

```
python -m pip install -r requirements.txt
```

Use `python -m pip` rather than a bare `pip` command - `pip` on its own
fails with `CommandNotFoundException` / "not recognized" on plenty of
Windows machines even when Python itself is installed correctly, because the
separate `pip.exe` script isn't on PATH even though `python.exe` is. Running
it as a module through `python` sidesteps that entirely. If you have the
`py` launcher instead, `py -m pip install -r requirements.txt` works the
same way.

If that still fails with `No module named pip`, pip itself is missing from
the install - fix it once with `python -m ensurepip --upgrade`, then retry
the command above.

On Windows, `mikeio1d` reads res1d/res11/xns11 files through pythonnet on the
**.NET Framework 4.x** built into Windows (4.7.2 or newer; Windows 10/11 have
4.8). It does not use .NET 8 / .NET Core, so installing those changes nothing.

## Run

```
python app.py
```

## Modules

| Module | What it does |
|---|---|
| Home | Dashboard with quick links to every module. |
| File Manager | Load res1d/res11, xns11, dfs0/1/2, dfsu, xlsx/csv files from disk. |
| Element Browser | Browse nodes/reaches/catchments and quantities in a loaded result file. |
| Time Series | Plot time series for any element/quantity combination; export CSV. |
| Statistics | Min/max/mean/std summary table for selected series; export CSV. |
| Longitudinal Profile | **Report-ready profile figures.** The profile is shown as a page of the report size (default 24.5 x 13.0 cm: A4 landscape inside Word "Normal" margins with room for a 3-line caption) and can be adjusted directly: drag icons, labels, the legend and reference-line labels (leader lines keep the true chainage); Ctrl+drag moves a bridge/POI along the river; arrow keys nudge; Ctrl+Z / Ctrl+Y undo/redo; double-click or the Format panel changes colours, line types, widths, markers, legend text/order, axis titles/limits/ticks, fonts, icon size, the line-area height and the page size. Set-ups (`*.lpsetup.json`) are saved next to the model results; house styles (`*.lpstyle.json`) in a shared styles folder, also usable in Batch. Export figure writes PNG/PDF/SVG at exactly the page size (150/300/600 dpi). Unchanged: reporting-template icons, path mode, the clickable Network Map, the native Excel chart (now in the user's line styles, plus a bridges/POIs sheet) and Batch for every reach. Also: bridge/POI tables from Excel/CSV (per reach for Batch), Auto-arrange, bridge soffit/deck levels, freeboard and envelope lines. How-to: `docs/lp_how_to.md`. |
| Flow Capacity | Bank-overtopping classification along a reach. Each result file is mapped to a **design event** (2-year ... 200-year, 100-year CCF, 200-year CCF); the capacity band is derived from it. CCF is band-based on the ladder 100-year < 200-year < 100-year CCF < 200-year CCF. Evaluates a chosen design standard with a verdict and chainage ranges, plus QA checks (coverage, monotonicity, Indeterminate / No bank data / Outside model extent). Styled Excel/PNG tables, detail CSV and shapefile for one reach; shapefile projection chosen from **Projection / Zone / Datum** menus (RSO West Malaysia, RSO East Malaysia or Cassini Malaysia by state; datum GDM2000 or Kertau 1948; WGS 84, Web Mercator, an EPSG override or no .prj also available); **batch export** (the Batch export... button) for selected reaches, with Segment detail CSV / Summary CSV / Excel / PNG / **Shapefile** ticks, into Shapefile/, Excel Tables/, CSV Details/ plus a manifest and an all-reaches workbook (optional .zip). Engine notes: `docs/flow_capacity_port_notes.md`. |
| Export | Combine the latest result from each analysis module into one Excel workbook. |
| XNS Editor | Browse cross-sections, view/edit raw geometry (shift/scale Z, shift X), save an edited .xns11. |
| DFS Explorer | Browse dfs0/dfs2/dfsu items, view time series/grids/mesh scatter, export ESRI ASCII (.asc) grids. |
| Drainage Shapes | Generate idealized open-channel (rectangular, trapezoidal, triangular, u-drain, semi-circular, parabolic, egg) or closed-conduit (circular, box, egg, horseshoe, arch) cross-sections. Live preview, station-elevation point export (CSV) for model input, PNG export. |
| XS Converter | Extract cross-sections from a DEM (raster) or AutoCAD/ZWCAD text/MTEXT, export to MIKE 11 TXT + XNS11. Ported from a standalone tool - DEM extraction needs `rasterio`/`pyproj`/`geopandas` (optional deps, see requirements.txt); CAD extraction needs `pywin32` + a running AutoCAD or ZWCAD session (Windows only). ZWCAD support tries a few guessed COM ProgIDs (see `CAD_PROGIDS` in `pages_impl/xs_converter_impl.py`) - if none match your ZWCAD version, add the exact one there. |

## Development roadmap - new phase from 24 November 2026

On 24 November 2026 the app entered a new phase of development. The plan, from short term
to long term:

1. **Short term (1 month): improve Longitudinal Profile functionality and layout.**
   Movable POI, bridge and other icons on the graph (click and drag) for easier adjustment;
   editable legends; editable graph properties such as line colour and line type; and more.
   *Status:* implemented 2026-12-01 - how-to: [docs/lp_how_to.md](docs/lp_how_to.md); plan: [docs/lp_improvement_plan.md](docs/lp_improvement_plan.md).
2. **Medium term (2-3 months): new tool, "Calibration and Verification Assistance".**
   Verify and validate model accuracy by comparing simulated results with observed data for
   parameters such as velocity and flow, and produce best-fit analysis graphs and statistics
   such as Pearson's correlation coefficient (r) and R². Research and a literature review
   come first. *Status:* not started.
3. **Medium to long term (6-12 months): results from other hydrodynamic software.**
   Read and analyse result files from other hydrodynamic modelling software, such as HEC-RAS
   and SWMM, and closed-source packages such as TUFLOW. *Status:* not started.
4. **Long term (12 months and more): other water disciplines.**
   Result-file analysis for other water disciplines, e.g. HEC-HMS, OpenFOAM, MIKE 21 / MIKE 3
   and Delft3D. (DFS Explorer can already open MIKE 21 / MIKE 3 dfs2 and dfsu files for
   viewing; this item adds analysis.) *Status:* not started.

## Folder layout

```
mike_ctk/
├── app.py                 # entry point - run this
├── state.py                # shared app state (loaded files, last results)
├── ui_widgets.py            # matplotlib canvas + dataframe table widgets
├── lp_core.py               # longitudinal profile plotting standard
├── lp_spec.py               # LP spec: styles, bridges/POIs, JSON round trip, style templates, undo stack
├── lp_render.py             # draws the LP figure from a spec and returns the clickable registry
├── lp_interact.py           # mouse/keyboard editing of the LP figure: select, drag, nudge, undo keys
├── lp_page_panel.py         # the LP figure as a fixed-size page (cm) scaled to the window
├── lp_edit.py               # every Format-panel edit as a plain function, plus resets
├── lp_format_panel.py       # the LP Format panel (element list + property editors)
├── lp_files.py              # set-up files, style templates, settings, bridge/POI tables
├── lp_arrange.py            # Auto-arrange (F10) and chainage-label thinning
├── requirements.txt         # pinned to the versions in the shipped exe
├── mike_analyzer.spec        # PyInstaller build spec
├── tests/                    # Flow Capacity logic + scripted GUI tests
├── pages/                   # one file per module
│   ├── home.py
│   ├── file_manager.py
│   ├── element_browser.py
│   ├── time_series.py
│   ├── statistics.py
│   ├── longitudinal_profile.py
│   ├── flow_capacity.py
│   ├── export.py
│   ├── xns_editor.py
│   ├── dfs_explorer.py
│   ├── drainage_shapes.py       # thin wrapper - see pages_impl/
│   └── xs_converter.py          # thin wrapper - see pages_impl/
├── pages_impl/                # larger ported tools, kept close to their original form
│   ├── drainage_shapes_impl.py  # was a standalone CTk app; now a CTkFrame
│   └── xs_converter_impl.py     # was a standalone script; now embeds via a parent handoff
├── utils/                   # business logic, carried over from the Streamlit app
│   ├── loaders.py
│   ├── flow_capacity.py
│   ├── processors.py
│   ├── xns_editor.py
│   ├── styles.py
│   ├── lp_symbols.py            # LP icon files + label colours
│   └── drainage_cross_sections.py   # shape-generation logic used by Drainage Shapes
├── docs/                     # engine notes and development plans
└── assets/lp_icons/          # bridge/kampung/town/road icons (LP reporting-template style)
```


## Building a standalone .exe (no Python needed to run it)

To share this with a colleague who doesn't have Python installed, package it
with PyInstaller into a self-contained folder. **This step must be run on
Windows** - PyInstaller builds for whatever OS it runs on, it can't build a
Windows .exe from Linux/Mac.

1. Get the whole `mike_ctk` folder onto a Windows PC with Python installed.
2. Double-click `build_exe.bat` (or run it from a terminal). It will:
   - `pip install` the requirements + PyInstaller
   - run PyInstaller with `mike_analyzer.spec`
   - report the output location: `dist\MIKE_Analyzer\MIKE_Analyzer.exe`
3. Zip the entire `dist\MIKE_Analyzer` folder (not just the .exe - it needs
   everything alongside it) and send that to your colleague.
4. They unzip it anywhere and double-click `MIKE_Analyzer.exe`. No Python,
   no pip, no install step.

Build time is a few minutes; the resulting folder is roughly 400-600 MB
(numpy/pandas/matplotlib/mikeio1d bring a lot of weight - this is normal for
a scientific Python app packaged this way).

**What the .spec file already handles** (things that commonly break silently
when packaging a CustomTkinter + matplotlib + mikeio1d app):
- `customtkinter`'s theme JSON files, which PyInstaller's default analysis
  misses unless explicitly collected
- `mikeio1d`/`mikecore`'s bundled native DLLs (the actual DFS/MIKE 1D reading
  engines) - also missed by default
- A known PyInstaller + Pillow gotcha (`PIL._tkinter_finder`) that otherwise
  crashes matplotlib's embedded toolbar icons on startup
- The Microsoft Visual C++ runtime (`vcruntime140*`, `msvcp140*`, `concrt140`,
  `vcomp140`, `mfc140`, `mfc140u`), copied from the build PC's System32 into
  `_internal` so target PCs don't need the VC++ Redistributable. PyInstaller
  misses `mfc140.dll`, which mikecore's DFS readers need - without it .dfs0/
  .dfs2/.dfsu files only open on PCs that happen to have the Redistributable.
  The build stops with a message if any of these DLLs is missing on the build PC.

I built and ran this spec myself (on Linux, so it produced a Linux binary,
not the Windows .exe - but the packaging logic is identical either way) and
confirmed the app actually launches without the above issues before handing
it to you.

**Things that only show up building/running on Windows, which I couldn't
verify from here:**
- Any Windows-only DLL dependencies PyInstaller's analyzer might still miss
  (checked 2026-11-23: the only one was `mfc140.dll`, now bundled - see above)
- The .NET runtime `mikeio1d` needs is the .NET Framework 4.x built into
  Windows (4.7.2+), not .NET 8.
- **If the zip was downloaded or received by email/Teams, unblock it before
  extracting** (right-click the zip > Properties > tick Unblock > OK), or after
  extracting run in PowerShell:
  `Get-ChildItem -Path "<app folder>" -Recurse | Unblock-File`.
  Windows tags downloaded files with "Mark of the Web" and .NET Framework
  refuses to load them, which shows up as `Failed to resolve
  Python.Runtime.Loader.Initialize from ...Python.Runtime.dll` when opening
  res1d/res11 files and as "mikeio1d CrossSectionCollection not found" for
  xns11 files (the "pip install" advice in that message is misleading).
- If you installed the optional GIS packages (`rasterio`, `pyproj`,
  `geopandas`, `pyshp`) before building, XS Converter's DEM extraction will
  be bundled in and work too; if not, that one tab just won't work in the
  built exe (same as running from source without them)

If the built .exe throws an error your colleague's machine, send me the
message - the spec can be adjusted.

## Excel exports

Longitudinal Profile, Flow Capacity, and Time Series each have an
**"Export Excel (live chart)"** button that builds a real, native Excel
chart object from the data (colored to match the design standard where one
applies, e.g. the ARI color table). It's fully interactive in Excel: click a
line to see its value, drag to resize, recolor a series, add a trendline,
change chart type, etc. Bridge/settlement annotations aren't included in this
version since they don't map to native Excel chart features - those are only
in the plot itself (and in the batch-mode picture exports, see below).

Batch mode (Longitudinal Profile "Process ALL reaches") still exports a
picture of each reach's plot alongside its data - building a native chart for
every one of 19+ reaches would be slow, and the picture version already
preserves full annotation styling.

## Network map: click-to-pick reaches

The Longitudinal Profile page's "Network Map" tab resolves every click to
the single nearest reach by actual pixel distance to its geometry - not
matplotlib's default per-artist hit-testing, which could fire for several
overlapping/nearby lines at once right where two reaches join. This matters
most at junctions: clicking near where reach A ends and reach B begins
correctly picks whichever one is actually closer to your click, and clicking
a reach that's already in your path is a no-op (no duplicate is added)
rather than appending it again.

## Startup performance

Pages load lazily - only the module you actually navigate to gets imported
and built, instead of all 12 (including the two heaviest, Drainage Shapes
and XS Converter) being constructed up front. This cut cold-start time from
~5s to ~0.3s in testing. The first visit to a given page still takes its
real construction time (XS Converter is the heaviest at under a second);
every visit after that is instant since the built page is cached.

## Notes

- Every page was smoke-tested against real MIKE 11 result files (Q2-Q200
  res11 scenarios + xns11 cross-sections) during development, including the
  full Longitudinal Profile and Flow Capacity workflows.
- Plots are matplotlib. The Longitudinal Profile has its own page view and editing layer
  (lp_page_panel / lp_interact); the other pages keep the standard toolbar.
- If a page errors on a real file that differs from what was tested (e.g. an
  unusual quantity name or mikeio1d version), send the traceback and it can
  be patched directly.
