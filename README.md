# MIKE Analyzer

A Windows desktop application for opening, inspecting and reporting on **DHI MIKE** model results
without writing any Python. It wraps the open-source **MIKE IO** and **MIKE IO 1D** packages in a
point-and-click interface, and adds tools for the GIS and reporting work that usually follows a
modelling study.

> MIKE Analyzer is an independent tool. It is not made, endorsed or supported by DHI. "MIKE" is a
> DHI product name. The MIKE IO packages it builds on are DHI's open-source projects.

---

## 1. Reading MIKE files with MIKE IO and MIKE IO 1D

All file reading is done by DHI's own Python packages. MIKE Analyzer does not parse MIKE formats
itself, so what it opens is what those packages support.

### MIKE IO (`mikeio`)

MIKE IO is DHI's package for the DFS family of files. Its repository describes it as:

> "Read, write and manipulate dfs0, dfs1, dfs2, dfs3, dfsu and mesh files."
> - [github.com/DHI/mikeio](https://github.com/DHI/mikeio)

The documentation presents it as *input/output of MIKE files in Python*. Files are read into a
`Dataset` (named data arrays sharing one time axis and geometry), which can be selected by
position and time and converted to `pandas` or `xarray`. It is released under the BSD-3-Clause
licence. Documentation: [dhi.github.io/mikeio](https://dhi.github.io/mikeio/).

MIKE Analyzer uses it for: time series (dfs0), grids (dfs2) and flexible-mesh results (dfsu).

### MIKE IO 1D (`mikeio1d`)

MIKE IO 1D is DHI's package for one-dimensional network results. Its documentation describes it as:

> "Read, manipulate, and analyze res1d, res, resx, out, and xns11 files."
> - [github.com/DHI/mikeio1d](https://github.com/DHI/mikeio1d)

Result files are opened as a `Res1D` object, from which reaches, nodes and quantities (for example
discharge or water level) are selected and read as `pandas` DataFrames. Cross-section files (xns11)
are read through the same package. It is released under the MIT licence.
Documentation: [dhi.github.io/mikeio1d](https://dhi.github.io/mikeio1d/).

MIKE Analyzer uses it for: MIKE 11 / MIKE 1D result files (res1d, res11) and cross-section files
(xns11).

| File type | Read with | Used by |
|---|---|---|
| `.res1d`, `.res11` (network results) | MIKE IO 1D | File Manager, Element Browser, Time Series, Statistics, Longitudinal Profile, Flow Capacity |
| `.xns11` (cross-sections) | MIKE IO 1D | XNS Editor, Longitudinal Profile, Flow Capacity |
| `.dfs0` / `.dfs2` / `.dfsu` | MIKE IO | DFS Explorer, File Manager |
| `.xlsx` / `.csv` | pandas / openpyxl | File Manager, bridge and settlement tables |

---

## 2. From Python packages to an app anyone can use

MIKE IO and MIKE IO 1D are powerful but need Python skills: installing an environment, writing
scripts, plotting by hand. MIKE Analyzer puts them behind a graphical interface (built with
[CustomTkinter](https://github.com/TomSchimansky/CustomTkinter) and matplotlib) so engineers who do
not code can:

- load model result files from disk with a file picker;
- browse every node, reach and catchment and its quantities;
- plot, compare and summarise results, and export them to CSV or Excel;
- get a result into a report-ready figure in a few clicks.

It can also be packaged into a **standalone folder with a double-click `.exe`**, so colleagues do
not need Python, `pip` or the MIKE IO packages installed (see
[Building the standalone exe](#building-the-standalone-exe)).

### Modules

| Module | What it does |
|---|---|
| Home | Dashboard with quick links to every module. |
| File Manager | Load res1d/res11, xns11, dfs0/dfs2/dfsu, xlsx and csv files. |
| Element Browser | Browse nodes, reaches and catchments and their quantities in a result file. |
| Time Series | Plot any element/quantity combination; export CSV and a native Excel chart. |
| Statistics | Min / max / mean / standard-deviation summary for selected series; export CSV. |
| DFS Explorer | Browse dfs0/dfs2/dfsu items; view time series, grids and mesh scatter. |
| XNS Editor | Browse and edit cross-section geometry (shift or scale levels, shift offsets) and save a new xns11. |

---

## 3. GIS and reporting tools

Beyond reading files, MIKE Analyzer includes tools for the processing that comes after the model
run: preparing figures and tables for reports, and producing GIS layers and model inputs.

### Reporting

| Module | What it does |
|---|---|
| **Longitudinal Profile** | Report-ready profile figures drawn on a page of the report size (default 24.5 x 13.0 cm, which fits Word "Normal" margins with room for a caption). Icons, labels, legend and reference-line labels are movable by mouse; a Format panel edits colours, line types, markers, legend text and order, axes, fonts and page size; undo/redo. Bridge and settlement tables import from Excel/CSV; also Auto-arrange, bridge soffit/deck levels, freeboard and envelope lines. Set-ups (`*.lpsetup.json`) and house styles (`*.lpstyle.json`) can be saved and reused. Exports PNG/PDF/SVG at the exact page size, a native Excel chart, and a batch mode for every reach. A clickable Network Map picks reaches. See [docs/lp_how_to.md](docs/lp_how_to.md). |
| **Flow Capacity** | Bank-overtopping classification along a reach. Each result file is mapped to a design event (2-year to 200-year, plus climate-change 100- and 200-year cases) and the capacity band is derived from it. Evaluates a chosen design standard with a verdict and chainage ranges, with quality checks for coverage and missing bank data. Exports styled Excel/PNG tables and CSV; batch export for many reaches. Engine notes: [docs/flow_capacity_port_notes.md](docs/flow_capacity_port_notes.md). |
| **Export** | Combines the latest result from each analysis module into one Excel workbook. |

### GIS

| Module | What it does |
|---|---|
| **Flow Capacity shapefiles** | Writes the capacity result as a shapefile, per reach or in batch, with a choice of projection: RSO West or East Malaysia, Cassini Malaysia by state (GDM2000 or Kertau 1948 datum), WGS 84, Web Mercator, an EPSG code, or no `.prj`. |
| **XS Converter** | Extracts cross-sections from a DEM (raster) or from AutoCAD/ZWCAD text, and exports MIKE 11 TXT and xns11. DEM extraction needs `rasterio`, `pyproj` and `geopandas`; CAD extraction needs `pywin32` and a running AutoCAD or ZWCAD (Windows). |
| **DFS Explorer grid export** | Exports dfs2 grids to ESRI ASCII (`.asc`) for use in GIS. |

### Model input helpers

| Module | What it does |
|---|---|
| **Drainage Shapes** | Generates idealised open-channel (rectangular, trapezoidal, triangular, U-drain, semi-circular, parabolic, egg) and closed-conduit (circular, box, egg, horseshoe, arch) cross-sections with a live preview; exports station-elevation points (CSV) for model input and a PNG. |

---

## Install and run from source

Requires Windows and Python 3.13 or newer (the shipped build uses 3.14).

```
python -m pip install -r requirements.txt
python app.py
```

Use `python -m pip` rather than a bare `pip`; on some Windows machines `pip.exe` is not on `PATH`
even though Python is installed correctly. If it fails with `No module named pip`, run
`python -m ensurepip --upgrade` once and retry.

`requirements.txt` is pinned to the exact versions of the shipped exe. Keep `pythonnet` at 3.1.0:
version 3.2.0 lacks the .NET runtime files `mikeio1d` needs, and res1d/res11 files then fail to load.
On Windows, `mikeio1d` reads these files through the .NET Framework 4.x built into Windows 10/11
(4.7.2 or newer); installing .NET 8 changes nothing.

## Building the standalone exe

Run on Windows, from the project folder:

1. Double-click `build_exe.bat` (or run it in a terminal). It installs the requirements and
   PyInstaller, then builds with `mike_analyzer.spec`.
2. The output is `dist\MIKE_Analyzer\MIKE_Analyzer.exe`. Zip the **whole** `dist\MIKE_Analyzer`
   folder, not just the `.exe`.
3. Colleagues unzip it anywhere and double-click `MIKE_Analyzer.exe`. No Python or install step.

The folder is roughly 400-600 MB because numpy, pandas, matplotlib and the MIKE readers are bundled.
The `.spec` file collects what PyInstaller misses by default: CustomTkinter theme files, the native
libraries of `mikeio1d` and `mikecore`, a Pillow/Tk helper, and the Visual C++ runtime DLLs
(including `mfc140.dll`, which the DFS readers need), so target PCs do not need the redistributable.

**If the zip arrived by download, email or Teams, unblock it first.** Windows marks such files with
"Mark of the Web" and .NET Framework refuses to load them. The symptom is
`Failed to resolve Python.Runtime.Loader.Initialize` when opening res1d/res11 files, or
"CrossSectionCollection not found" for xns11 files. Right-click the zip, choose Properties, tick
Unblock, then extract; or run in PowerShell:

```powershell
Get-ChildItem -Path "<app folder>" -Recurse | Unblock-File
```

## Project layout

```
app.py                    entry point
state.py                  shared state (loaded files, latest results)
ui_widgets.py             matplotlib canvas and table widgets
pages/                    one file per module (loaded lazily, so start-up is fast)
pages_impl/               the larger tools: Drainage Shapes, XS Converter
utils/                    loaders, Flow Capacity engine, XNS editing, styles, symbols
lp_*.py                   Longitudinal Profile: spec, renderer, mouse editing, page,
                          Format panel, set-up/style files, auto-arrange
assets/lp_icons/          bridge, kampung, town and road icons for profiles
docs/                     how-to, plans and engine notes
tests/                    logic and scripted GUI tests
requirements.txt          pinned dependencies
mike_analyzer.spec        PyInstaller build spec
build_exe.bat             builds the standalone exe
```

## Excel exports

Longitudinal Profile, Flow Capacity and Time Series can export a **native Excel chart** built from
the data, so it can be restyled in Excel (recolour a series, add a trendline, change chart type).
Bridge and settlement annotations appear in the app's own figure and PNG/PDF exports but not in
the Excel chart, since Excel charts have no equivalent.

## Tests

The scripts in `tests/` cover the Flow Capacity logic, the GUI and the Longitudinal Profile. They
need a sample MIKE 11 model: set the `DATA` path at the top of each test file to a folder holding
your own res11 and xns11 files.

## Credits

Built on [MIKE IO](https://github.com/DHI/mikeio) and [MIKE IO 1D](https://github.com/DHI/mikeio1d)
by DHI, with CustomTkinter, matplotlib, pandas, NumPy, SciPy, openpyxl, XlsxWriter, rasterio,
pyproj, GeoPandas and Shapely.
