# mike_analyzer.spec
# Build with:  pyinstaller mike_analyzer.spec --clean --noconfirm
#
# Produces a one-folder distributable at dist/MIKE_Analyzer/ containing
# MIKE_Analyzer.exe plus all its dependencies. Zip that whole folder and
# your colleague can run it with no Python install.
#
# IMPORTANT: this must be run on Windows to produce a Windows .exe.
# PyInstaller does not cross-compile - running it on Linux/Mac builds a
# Linux/Mac binary instead.

import os
import sys
from PyInstaller.utils.hooks import collect_all, copy_metadata

block_cipher = None

datas = []
binaries = []
hiddenimports = []

# customtkinter ships its theme JSON files and other assets as package data,
# which PyInstaller's default analysis misses unless explicitly collected.
# pythonnet/clr_loader carry the .NET runtime facade DLLs that mikeio1d needs
# to read res1d/res11 files (pin pythonnet==3.1.0 - see requirements.txt).
for pkg in ("customtkinter", "mikeio1d", "mikecore", "mikeio", "pythonnet", "clr_loader"):
    d, b, h = collect_all(pkg)
    datas += d
    binaries += b
    hiddenimports += h

# Known PyInstaller gotcha: PIL's Tk image support needs this explicitly,
# or matplotlib's embedded toolbar icons crash at startup when frozen.
hiddenimports += ["PIL._tkinter_finder"]
datas += [("assets/lp_icons", "assets/lp_icons")]

# Optional GIS/CAD dependencies for XS Converter's DEM/AutoCAD features -
# only bundled if actually installed in the build environment. If you didn't
# pip install these, XS Converter's DEM/AutoCAD tabs simply won't work in
# the built exe (same as running from source without them).
for pkg in ("rasterio", "pyproj", "geopandas", "shapefile", "win32com"):
    try:
        d, b, h = collect_all(pkg)
        datas += d
        binaries += b
        hiddenimports += h
    except Exception:
        pass
for dist in ("pyshp", "pywin32"):
    try:
        datas += copy_metadata(dist)
    except Exception:
        pass

# Microsoft Visual C++ runtime, deployed app-local so the exe runs on PCs without the
# VC++ 2015-2022 Redistributable. PyInstaller only picks up the part Python itself uses
# (VCRUNTIME140/MSVCP140); mikecore's native DHI DLLs (DHIfl, MzCart, ams2004, ... - the
# .dfs0/.dfs2/.dfsu readers) also need mfc140.dll, which it misses, so DFS files fail to
# open on a clean PC. Taken from the build PC's System32 as one matching set (all the same
# version), into _internal, which PyInstaller puts on the DLL search path. Microsoft allows
# these files to be redistributed with an application.
_VC_RUNTIME = ("vcruntime140.dll", "vcruntime140_1.dll",
               "msvcp140.dll", "msvcp140_1.dll", "msvcp140_2.dll",
               "msvcp140_atomic_wait.dll", "msvcp140_codecvt_ids.dll",
               "concrt140.dll", "vcomp140.dll", "mfc140.dll", "mfc140u.dll")
_sys32 = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32")
_vc_missing = [f for f in _VC_RUNTIME if not os.path.isfile(os.path.join(_sys32, f))]
if _vc_missing:
    raise SystemExit("Visual C++ runtime DLLs missing from %s: %s - install the VC++ 2015-2022 "
                     "Redistributable (x64) on the build PC." % (_sys32, ", ".join(_vc_missing)))
binaries += [(os.path.join(_sys32, f), ".") for f in _VC_RUNTIME]

# Page loading is now LAZY (app.py imports each page module dynamically via
# importlib.import_module(), only when you first navigate to it - see
# app.py's NAV list and _build_page()). PyInstaller's static analysis can
# only discover modules reached via literal `import`/`from X import Y`
# statements, so a purely dynamic import is invisible to it - every page
# module has to be listed here explicitly, or the built exe will fail with
# "ModuleNotFoundError: No module named 'pages'" the moment you navigate to
# ANY page (this was caught by actually launching and clicking through the
# built exe, not just a clean compile).
#
# pages_impl.* (the large XS Converter / Drainage Shapes implementation
# modules) do NOT need to be listed separately: once pages.xs_converter and
# pages.drainage_shapes are included here, PyInstaller's normal recursive
# analysis follows their own literal imports and picks those up automatically.
hiddenimports += [
    "pages.home",
    "pages.file_manager",
    "pages.element_browser",
    "pages.time_series",
    "pages.statistics",
    "pages.longitudinal_profile",
    "pages.flow_capacity",
    "pages.export",
    "pages.xns_editor",
    "pages.dfs_explorer",
    "pages.drainage_shapes",
    "pages.xs_converter",
    "lp_spec",
    "lp_render",
    "lp_interact",
    "lp_page_panel",
    "lp_edit",
    "lp_files",
    "lp_arrange",
    "lp_format_panel",
]

a = Analysis(
    ["app.py"],
    pathex=[],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)
pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="MIKE_Analyzer",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,  # no command-prompt window - crashes now go to
                    # mike_analyzer_error.log next to the exe, plus a popup
                    # (see app.py's _log_crash), so nothing is lost by
                    # hiding the console.
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=None,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="MIKE_Analyzer",
)
