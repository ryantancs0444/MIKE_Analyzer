"""
XS Converter  —  Cross Section Extraction & MIKE 11 Export Tool
================================================================
Standalone tool extracted from HYDRAULIC_CORE_V2.
Supports DEM extraction and AutoCAD text extraction.
Outputs MIKE 11 TXT + XNS11.
"""

# PostgreSQL/PostGIS ships an older PROJ that conflicts with rasterio/pyproj.
import os as _os, glob as _glob

def _fix_proj_path():
    """
    Set PROJ_DATA to a valid PROJ data directory with VERSION.MINOR >= 6.
    Checks each candidate and validates the proj.db version before using it.
    """
    import sqlite3

    def _check_proj_db(path):
        """Return True if proj.db in path has VERSION.MINOR >= 6."""
        db = _os.path.join(path, "proj.db")
        if not _os.path.exists(db):
            return False
        try:
            con = sqlite3.connect(db)
            cur = con.cursor()
            cur.execute("SELECT value FROM metadata WHERE key='DATABASE.LAYOUT.VERSION.MINOR'")
            row = cur.fetchone()
            con.close()
            if row:
                return int(row[0]) >= 6
            return True   # no version row → assume ok
        except:
            return False

    def _set(path):
        _os.environ["PROJ_DATA"] = path
        _os.environ["PROJ_LIB"]  = path
        return path

    # Check if already set correctly
    current = _os.environ.get("PROJ_DATA","")
    if current and _os.path.exists(current) and _check_proj_db(current):
        return current

    # Priority 1: rasterio bundled proj_data (usually most up-to-date)
    try:
        import rasterio
        p = _os.path.join(_os.path.dirname(rasterio.__file__), "proj_data")
        if _os.path.exists(p) and _check_proj_db(p):
            return _set(p)
    except Exception: pass

    # Priority 2: pyproj data dir
    try:
        import pyproj
        p = pyproj.datadir.get_data_dir()
        if p and _os.path.exists(p) and _check_proj_db(p):
            return _set(p)
    except Exception: pass

    # Priority 3: pyproj proj_dir share/proj
    try:
        import pyproj
        base = _os.path.dirname(pyproj.__file__)
        for sub in [
            _os.path.join(base, "proj_dir", "share", "proj"),
            _os.path.join(base, "proj_data"),
        ]:
            if _os.path.exists(sub) and _check_proj_db(sub):
                return _set(sub)
    except Exception: pass

    # Priority 4: common conda / pip install paths on Windows
    for pattern in [
        r"C:\Users\*\AppData\Local\Programs\Python\Python3*\Lib\site-packages\rasterio\proj_data",
        r"C:\Users\*\AppData\Local\Programs\Python\Python3*\Lib\site-packages\pyproj\proj_dir\share\proj",
        r"C:\ProgramData\miniconda3\Library\share\proj",
        r"C:\ProgramData\anaconda3\Library\share\proj",
        r"C:\Users\*\miniconda3\Library\share\proj",
        r"C:\Users\*\anaconda3\Library\share\proj",
    ]:
        for hit in _glob.glob(pattern):
            if _check_proj_db(hit):
                return _set(hit)

    return None

_proj_path = _fix_proj_path()
if _proj_path:
    print(f"[PROJ] Data path → {_proj_path}")
else:
    print("[PROJ] WARNING: could not find PROJ data directory")
# ─────────────────────────────────────────────────────────────────────────────



import os, shutil, threading, gc, traceback, copy
import openpyxl
import re, datetime
from tkinter import filedialog
import tkinter as tk

import customtkinter as ctk

# ── Theme ──────────────────────────────────────────────────────────────────
BG      = "#F1EFE8"
import numpy as np
import pandas as pd
import matplotlib
matplotlib.use("TkAgg")  # embedded interactive canvases; must match the main app's backend
import matplotlib.pyplot as plt
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg, NavigationToolbar2Tk
from matplotlib.figure import Figure

CARD    = "#FFFFFF"
DARK    = "#F5F4F0"
BLUE    = "#2563EB"
BHOVER  = "#1D4ED8"
BORDER  = "#D3D1C7"
FG      = "#1C1C1A"
FGMID   = "#5F5E5A"
GREEN   = "#1D7A4F"
ORANGE  = "#B45309"
RED     = "#B91C1C"
PURPLE  = "#5B21B6"
NAV_BG      = "#F1EFE8"
NAV_BORDER = "#D3D1C7"
NAV_SEL_BG = "#EEF2FF"
NAV_SEL_FG = "#2563EB"
NAV_HOVER  = "#F5F4F0"

MIKE_1D = r"C:\Program Files (x86)\DHI\MIKE Zero\2022\bin\x64\mike11.exe"
MIKE_21 = r"C:\Program Files (x86)\DHI\MIKE Zero\2022\bin\x64\mike21.exe"
MIKE_FM = r"C:\Program Files (x86)\DHI\MIKE Zero\2022\bin\x64\mike21fm.exe"

# ══════════════════════════════════════════════════════════════════════════════
#  APP
# ══════════════════════════════════════════════════════════════════════════════
# NOTE: this module was originally a standalone script that created its own
# root window. It's now embedded as a page in the MIKE Analyzer app, so it
# no longer sets the global appearance mode (the main app already does) and
# takes its parent container via a builtins handoff set just before import
# (see pages/xs_converter.py).
import builtins as _builtins
app = _builtins._XSC_PARENT
app.configure(fg_color=BG)


# ── State ─────────────────────────────────────────────────────────────────────
def agent_say(text): print(f"[XS Converter] {text}")

def sax(ax):
    ax.set_facecolor('#FAFAF8'); ax.tick_params(colors=FGMID)
    ax.xaxis.label.set_color(FGMID); ax.yaxis.label.set_color(FGMID)
    ax.title.set_color(FG)
    ax.xaxis.label.set_color(FGMID)
    ax.yaxis.label.set_color(FGMID)
    for sp in ax.spines.values(): sp.set_color('#D3D1C7')
    ax.grid(color=BORDER, linestyle="--", alpha=0.4)

def _card(parent, **kw):
    return ctk.CTkFrame(parent, fg_color=CARD, corner_radius=12,
                        border_width=1, border_color=BORDER,
                        **kw)
def _dk(parent, h=None):
    kw = {"fg_color":DARK,"corner_radius":6}
    if h: kw["height"]=h
    return ctk.CTkFrame(parent, **kw)
def _sec(parent, text):
    ctk.CTkLabel(parent, text=text.upper(), font=("Segoe UI",9,"bold"),
                 text_color=FGMID).pack(anchor="w", padx=12, pady=(10,3))
def _btn(parent, text, cmd, fg=None, h=28, full=False):
    kw = dict(text=text, command=cmd, height=h,
              fg_color=fg or "transparent",
              border_width=0 if fg else 1, border_color=BORDER,
              text_color=FG if fg else FGMID,
              hover_color=BHOVER if fg else "#334155")
    b = ctk.CTkButton(parent, **kw)
    if full: b.pack(fill="x", padx=12, pady=(0,2))
    else:    b.pack(anchor="w", padx=12, pady=(0,2))
    return b
def _infolbl(parent, init="[not set]"):
    l = ctk.CTkLabel(parent, text=init, font=("Consolas",9),
                     text_color=FGMID, wraplength=290, justify="left")
    l.pack(anchor="w", padx=12, pady=(0,2)); return l
def _entry(parent, ph, w=160):
    e = ctk.CTkEntry(parent, placeholder_text=ph, fg_color=DARK,
                     border_color=BORDER, text_color=FG, width=w, height=26)
    e.pack(anchor="w", padx=12, pady=(0,4)); return e
def _radio_row(parent, var, options, cmd=None):
    f = ctk.CTkFrame(parent, fg_color="transparent")
    f.pack(fill="x", padx=12, pady=(0,6))
    for v in options:
        ctk.CTkRadioButton(f, text=v, variable=var, value=v, command=cmd,
                           text_color=FG, fg_color=BLUE).pack(side="left", padx=(0,10))
def _mode_toggle(parent, var, cmd):
    f = ctk.CTkFrame(parent, fg_color=DARK, corner_radius=6)
    f.pack(fill="x", padx=12, pady=(0,8))
    for v in ["1D (MIKE 11)", "2D (MIKE 21/FM)"]:
        ctk.CTkRadioButton(f, text=v, variable=var, value=v, command=cmd,
                           text_color=FG, fg_color=BLUE).pack(
            side="left", padx=10, pady=6)

# ══════════════════════════════════════════════════════════════════════════════

# ══════════════════════════════════════════════════════════════════════════════
#  LAYOUT
# ══════════════════════════════════════════════════════════════════════════════
app_root = ctk.CTkFrame(app, fg_color=BG)
app_root.pack(fill="both", expand=True)

# Top bar
topbar = ctk.CTkFrame(app_root, fg_color=CARD, corner_radius=0,
                       border_width=1, border_color=NAV_BORDER, height=52)
topbar.pack(fill="x")
topbar.pack_propagate(False)
ctk.CTkLabel(topbar, text="XS Converter",
             font=("Segoe UI",14,"bold"), text_color=FG).pack(side="left", padx=20)
ctk.CTkLabel(topbar, text="AutoCAD + DEM", font=("Segoe UI",10),
             text_color=BLUE, fg_color=NAV_SEL_BG, corner_radius=12,
             width=110, height=22).pack(side="left", padx=4)

# Main content
pages = ctk.CTkFrame(app_root, fg_color=BG)
pages.pack(fill="both", expand=True, padx=12, pady=12)

page_xs = ctk.CTkFrame(pages, fg_color="transparent")
page_xs.pack(fill="both", expand=True)

# Stubs so engine code doesn't crash
xs_reaches      = []
xs_preview_text = {"v": ""}
xs_reach_scroll = ctk.CTkFrame(page_xs, fg_color="transparent")
xs_out_dir      = ctk.CTkEntry(page_xs, fg_color="transparent")
xs_list_lb      = tk.Listbox(page_xs)
xs_status       = ctk.CTkLabel(page_xs, text="")
xs_prog         = ctk.CTkProgressBar(page_xs); xs_prog.set(0)
xs_preview_box  = tk.Text(page_xs)
def _xs_add_reach(): pass
def _xs_run(): pass
def _xs_browse_out(): pass
def _xs_scan_sheets(): pass

# t0 = page_xs alias (used by XS tab code)
t0 = page_xs; t0.configure(fg_color="transparent")

# ══════════════════════════════════════════════════════════════════════════════
#  AUTOCAD XS EXTRACTION ENGINE
#  Replicates the VBA macro: connects to running AutoCAD via COM,
#  reads TEXT/MTEXT objects selected by user, pairs them, maps to
#  Distance/RL, writes to Excel sheets.
# ══════════════════════════════════════════════════════════════════════════════

import re as _re

def _cad_clean_numeric(s):
    """Strip non-numeric chars (IL, M, RL, commas etc) — matches VBA CleanNumeric."""
    s = s.upper().strip()
    for rm in ["IL","RL","M"]:
        s = s.replace(rm, "")
    s = s.replace(",","").replace(" ","").replace("\t","")
    # Keep digits, dot, minus
    s = "".join(c for c in s if c.isdigit() or c in "./-")
    # Fix double minus
    if s.count("-") > 1:
        s = "-" + s.replace("-","")
    return s

def _cad_is_numeric(s):
    t = _cad_clean_numeric(s)
    if not t: return False
    try: float(t); return True
    except: return False

# COM ProgIDs tried, in order, when connecting to a running CAD session.
# "AutoCAD.Application" is the standard AutoCAD ProgID. The others are
# best-guess ZWCAD ProgIDs - ZWCAD mirrors AutoCAD's COM object model closely
# (SelectionSets, ActiveDocument, TextString, InsertionPoint, etc. all work
# the same way), so once one of these successfully connects, the rest of
# this file's extraction logic should work unmodified.
#
# If none of these match your ZWCAD install, find the exact ProgID via
# ZWCAD's own COM/VBA documentation, or from Windows: open PowerShell and run
#   Get-ChildItem 'HKLM:\SOFTWARE\Classes' | Where-Object {$_.Name -like '*ZWCAD*'}
# then add the exact string to this list.
CAD_PROGIDS = [
    "AutoCAD.Application",
    "ZWCAD.Application",
    "ZWCAD.Application.2024",
    "ZWCAD.Application.2023",
]

# Real-world testing showed AutoCAD/ZWCAD don't always register a class-level
# "!AutoCAD.Application:pid" active-object moniker per running instance (only
# ONE instance seems to hold that at a time). What DOES show up in the ROT for
# every open drawing - including ones in separate windows - is a plain file-
# path moniker, e.g. "D:\...\drawing.dwg". Matching on these file
# extensions is what actually finds every open drawing across every window.
CAD_FILE_EXTENSIONS = (".dwg", ".dxf")

_cad_last_progid: str | None = None   # set on successful connection, for UI status
_cad_selected_doc_name: str | None = None  # set via the document picker; None = use whatever's active
_cad_targets: dict = {}   # label -> (app_com_object, doc_name), populated by _cad_test_connect()

def _cad_connect_app():
    """Connect to a running AutoCAD- or ZWCAD-compatible session via win32com.
    Tries each ProgID in CAD_PROGIDS in order. Returns the Application COM object
    (not a specific document). This only ever reaches ONE running instance -
    if AutoCAD/ZWCAD is open as several separate windows/processes rather than
    tabs in one window, use _cad_discover_targets() instead, which can see all
    of them via the Running Object Table."""
    global _cad_last_progid
    try:
        import win32com.client
    except ImportError:
        raise RuntimeError("pywin32 not installed.\nRun: pip install pywin32")

    errors = []
    for progid in CAD_PROGIDS:
        try:
            app = win32com.client.GetActiveObject(progid)
            _cad_last_progid = progid
            return app
        except Exception as e:
            errors.append(f"{progid}: {e}")

    _cad_last_progid = None
    tried = ", ".join(CAD_PROGIDS)
    raise RuntimeError(
        f"Could not connect to any of: {tried}\n"
        "Make sure AutoCAD or ZWCAD is open with a drawing loaded.\n"
        "If you're on ZWCAD and this still fails, its COM ProgID may differ "
        "from the ones tried here - see CAD_PROGIDS near the top of this file."
    )

def _cad_enum_running_instances():
    """
    Enumerate EVERY running AutoCAD/ZWCAD instance via the Windows COM
    Running Object Table (ROT) - not just whichever single one
    GetActiveObject() happens to hand back. This is what's needed when
    AutoCAD/ZWCAD is open as two (or more) completely separate
    windows/processes, each with its own drawing, rather than multiple
    tabs inside one window.

    Matches monikers two ways:
      - class-level "!AutoCAD.Application:pid" style (CAD_PROGIDS) - the
        conventional COM automation registration, but in practice only one
        running instance seems to hold this at a time.
      - plain file-path monikers ending in a CAD_FILE_EXTENSIONS extension
        (e.g. "D:\\...\\drawing.dwg") - what real-world testing showed
        AutoCAD/ZWCAD actually register for every OPEN DRAWING, including
        ones in separate windows. GetObject() on these gives the Document,
        so its owning Application is reached via doc.Application.

    Returns a list of (label, moniker_name, app_com_object), de-duplicated
    so the same running instance found via both routes only appears once.
    Returns an empty list (never raises) if pythoncom isn't available or ROT
    access fails entirely - callers should fall back to the single-instance
    path in that case.
    """
    try:
        import pythoncom
        import win32com.client
    except ImportError:
        return []

    found = []
    seen_fingerprints = set()  # dedup key: that instance's ActiveDocument name
    try:
        context = pythoncom.CreateBindCtx(0)
        rot = pythoncom.GetRunningObjectTable()
        seen_names = set()
        for moniker in rot:
            try:
                name = moniker.GetDisplayName(context, None)
            except Exception:
                continue
            if name in seen_names:
                continue
            lname = name.lower()

            matched_progid = next((p for p in CAD_PROGIDS if p.lower() in lname), None)
            is_cad_file = (not name.startswith("!")) and lname.endswith(CAD_FILE_EXTENSIONS)
            if not matched_progid and not is_cad_file:
                continue

            try:
                obj = rot.GetObject(moniker)
                dispatched = win32com.client.Dispatch(obj)
            except Exception:
                continue

            app = None
            if matched_progid:
                # class-level moniker -> this IS the Application object
                try:
                    _ = dispatched.Documents
                    app = dispatched
                except Exception:
                    continue
            else:
                # file-path moniker -> this is the DOCUMENT; climb to its
                # owning Application via .Application
                try:
                    app = dispatched.Application
                    _ = app.Documents
                except Exception:
                    continue

            try:
                fingerprint = app.ActiveDocument.Name
            except Exception:
                fingerprint = name  # fall back to the moniker itself if this fails
            if fingerprint in seen_fingerprints:
                continue
            seen_fingerprints.add(fingerprint)
            seen_names.add(name)
            found.append((matched_progid or "file-path", name, app))
    except Exception:
        return []

    return found

def _cad_discover_targets():
    """
    Build the flat list of every extraction target - (label, app, doc_name) -
    across every running CAD window found, covering both:
      - several documents open as tabs within ONE instance, and
      - several completely separate instances/windows, each with their own
        document(s).

    Combines TWO discovery routes, since real-world testing showed neither
    alone is complete: GetActiveObject() reliably finds whichever instance
    currently holds the class-level "!AutoCAD.Application" registration, but
    a second (or third...) independently-launched window doesn't seem to
    also claim that registration - it only shows up via a plain file-path
    moniker in the ROT for whatever document it has open. So both routes are
    always tried and merged, de-duplicated by each instance's current
    ActiveDocument name.

    Returns (targets, note): note is None on a clean discovery, or an
    explanatory string if something partial happened.
    """
    global _cad_last_progid
    apps = []              # list of (label_hint, app) - deduplicated instances
    seen_fingerprints = set()
    notes = []

    def _add_app(label_hint, app):
        try:
            fingerprint = app.ActiveDocument.Name
        except Exception as e:
            notes.append(f"found an instance but couldn't read its ActiveDocument: {e}")
            return
        if fingerprint in seen_fingerprints:
            return
        seen_fingerprints.add(fingerprint)
        apps.append((label_hint, app))

    # Route 1: classic GetActiveObject - finds whichever instance currently
    # holds the class-level active-object registration.
    try:
        app = _cad_connect_app()
        _add_app(_cad_last_progid or "AutoCAD.Application", app)
    except Exception as e:
        notes.append(f"GetActiveObject route: {e}")

    # Route 2: ROT enumeration - finds every OTHER window via its open
    # document's file-path moniker (or a class moniker, if one happens to
    # be registered for more than one instance).
    for kind, moniker_name, app in _cad_enum_running_instances():
        _add_app(kind, app)

    if not apps:
        return [], "; ".join(notes) if notes else "No AutoCAD/ZWCAD instances found."

    targets = []
    for _label_hint, app in apps:
        doc_names, list_err = _cad_list_documents(app)
        if list_err:
            notes.append(f"couldn't list documents for one window: {list_err}")
            continue
        for dn in doc_names:
            targets.append((dn, app, dn))

    if not targets:
        return [], "; ".join(notes) if notes else "Found CAD window(s) but no open documents."

    # De-duplicate labels if two different windows happen to have
    # identically-named open drawings (rare, but possible).
    counts = {}
    for dn, _app, _doc in targets:
        counts[dn] = counts.get(dn, 0) + 1
    seen = {}
    labeled = []
    for dn, app, doc_name in targets:
        if counts[dn] > 1:
            seen[dn] = seen.get(dn, 0) + 1
            label = f"{dn}  (window {seen[dn]})"
        else:
            label = dn
        labeled.append((label, app, doc_name))

    note = "; ".join(notes) if notes else None
    return labeled, note

def _cad_list_documents(app):
    """Names of every drawing currently open in the given instance.

    Returns (names, error): error is None on success, or a string
    describing exactly what went wrong - so a failure here is visible
    instead of silently acting like there's only one document open."""
    try:
        docs = app.Documents
    except Exception as e:
        return [], f"app.Documents not accessible: {e}"

    # Try direct iteration first - the normal case for AutoCAD/ZWCAD, whose
    # COM collections expose a standard enumerator.
    try:
        names = [d.Name for d in docs]
        return names, None
    except Exception as e_iter:
        iter_err_msg = str(e_iter)

    # Some CAD COM implementations don't support direct Python iteration -
    # fall back to Count + indexed Item() access instead of giving up.
    try:
        n = docs.Count
        names = [docs.Item(i).Name for i in range(n)]
        return names, None
    except Exception as e_idx:
        return [], f"iteration failed ({iter_err_msg}); indexed access also failed ({e_idx})"

def _cad_connect():
    """Connect and return a specific Document.
    If a target was picked via the Drawing dropdown (populated by
    _cad_discover_targets() across potentially several separate CAD
    windows), returns exactly that document. Otherwise falls back to
    whatever's ActiveDocument in a freshly-connected single instance."""
    if _cad_selected_doc_name and _cad_selected_doc_name in _cad_targets:
        app, doc_name = _cad_targets[_cad_selected_doc_name]
        try:
            for d in app.Documents:
                if d.Name == doc_name:
                    return d
        except Exception:
            pass
        try:
            docs = app.Documents
            for i in range(docs.Count):
                d = docs.Item(i)
                if d.Name == doc_name:
                    return d
        except Exception:
            pass
        # the picked window/document seems to be gone now - fall through
        # to a fresh single-instance connection rather than silently failing.

    app = _cad_connect_app()
    return app.ActiveDocument

def _cad_pair_texts(data, x_tol=0.5):
    """
    data: list of (x, y, value)
    Sort by X asc, Y desc.
    Pair items at same X (within x_tol) — one pair = one XS station.
    Returns list of (x_pos, top_val, bot_val) sorted by X.
    """
    data = sorted(data, key=lambda r: (round(r[0]/x_tol)*x_tol, -r[1]))
    used = [False] * len(data)
    pairs = []
    for i, (xi, yi, vi) in enumerate(data):
        if used[i]: continue
        # Find nearest unused item with same X
        best_j = None
        best_dx = x_tol + 1
        for j in range(i+1, len(data)):
            if used[j]: continue
            dx = abs(data[j][0] - xi)
            if dx <= x_tol and dx < best_dx:
                best_dx = dx
                best_j = j
            if data[j][0] - xi > x_tol:
                break
        if best_j is not None:
            xj, yj, vj = data[best_j]
            # Higher Y = top text
            if yi >= yj:
                pairs.append((xi, vi, vj))  # (x, top, bot)
            else:
                pairs.append((xi, vj, vi))
            used[i] = True
            used[best_j] = True
    return pairs

def _cad_sign_left_of_zero(dist_list, rl_list):
    """
    For keep-CAD-order mode: find the zero (or closest-to-zero) point
    and force negative signs on everything to its left.
    """
    n = len(dist_list)
    # Find zero index
    zero_idx = min(range(n), key=lambda i: abs(dist_list[i]))
    result_d = []
    for i, d in enumerate(dist_list):
        if i < zero_idx:
            result_d.append(-abs(d))
        else:
            result_d.append(d)
    return result_d, rl_list

# Session state for CAD extraction
_cad_state = {
    "wb_path":        "",
    "top_is_dist":    None,   # True/False/None (None = not asked yet)
    "sort_by_dist":   None,
    "x_tol":          0.5,
    "last_xs_name":   "CH",
}

def cad_extract_xs(acad_doc, status_cb=None):
    """
    Ask user to window-select TEXT in AutoCAD, extract one XS.
    Returns (pairs, raw_data) or (None, None) on cancel.
    status_cb(msg): optional callback for status updates.
    """
    def _log(m):
        print(f"[CAD] {m}")
        if status_cb: status_cb(m)

    _log("Waiting for user to select TEXT objects in AutoCAD...")

    # Create selection set
    ss_name = "SS_HC_XS"
    try: acad_doc.SelectionSets.Item(ss_name).Delete
    except: pass
    ss = acad_doc.SelectionSets.Add(ss_name)

    try:
        acad_doc.Utility.Prompt(
            "\nWINDOW-select TEXT for ONE cross section. Press Enter when done...\n")
        ss.SelectOnScreen()
    except Exception as e:
        _log(f"Selection cancelled: {e}")
        try: ss.Delete()
        except: pass
        return None, None

    # Collect numeric texts
    raw = []
    for ent in ss:
        obj_name = ent.ObjectName.lower()
        if obj_name not in ("acdbtext","acdbmtext"):
            continue
        txt = ent.TextString
        if not _cad_is_numeric(txt):
            continue
        try:
            ip = ent.InsertionPoint
        except:
            try: ip = ent.Origin
            except: continue
        val = float(_cad_clean_numeric(txt))
        raw.append((float(ip[0]), float(ip[1]), val))

    try: ss.Delete()
    except: pass

    if len(raw) < 2:
        _log(f"Only {len(raw)} numeric text(s) found — need at least 2.")
        return None, None

    _log(f"Found {len(raw)} numeric text objects.")
    pairs = _cad_pair_texts(raw, _cad_state["x_tol"])
    _log(f"Formed {len(pairs)} Distance/RL pairs.")
    return pairs, raw

# In-memory bank offset cache: populated by bulk extract, consumed by convert.
# Keys are sheet (XS) names; values are (m8_offset, m16_offset) or (None,None).
_cad_bank_cache: dict = {}

# Drawing locations of extracted XS tables (for "Show in AutoCAD"):
# {sheet_name: (xmin, ymin, xmax, ymax)} in drawing coordinates.
_cad_xs_locations: dict = {}

# ══════════════════════════════════════════════════════════════════════════════
#  BULK EXTRACT CONFIGURATION — tune these for new drawing formats.
#  All geometry values are in DRAWING UNITS of the DWG file.
# ══════════════════════════════════════════════════════════════════════════════
CAD_BULK_CFG = {
    # -- Text collection -------------------------------------------------------
    # Only texts matching this pattern become data points. Extend if a format
    # uses e.g. comma thousands ("1,500.00") or chainage style ("0+500").
    "numeric_pattern": r'^-?\d{1,6}(\.\d+)?\s*[mM]?$',

    # Patterns that identify a cross-section NAME label.
    # Add new alternatives here for new naming styles.
    "label_pattern": r'(\bCHAINAGE\s*\d[\d\+\.]*|\bCH\s*\d[\d\+\.]*'
                     r'|\bCH\s*[A-Za-z]{1,3}\d+[\w\.]*'
                     r'|\bBRIDGE\s*\d+\s*[:\-]?\s*[A-Za-z]*)',

    # -- Row geometry ----------------------------------------------------------
    "y_jitter":        3.0,   # texts within this Y range belong to one row
    "row_gap_min":     4.0,   # min vertical gap between DISTANCE & LEVEL rows
    "row_gap_max":    60.0,   # max vertical gap between DISTANCE & LEVEL rows
    "x_pair_tol":      1.0,   # DISTANCE & LEVEL text of one station: max X offset

    # -- Table validation ------------------------------------------------------
    "min_stations":      8,   # tables with fewer points are ignored
    "reset_threshold": 5.0,   # distance dropping to <= this starts a new XS
    "start_max":      5.01,   # first distance of a valid table must be <= this
    "max_distance": 5000.0,   # stations beyond this are dropped as implausible
                               # (also the trigger for missing-decimal repair;
                               #  raise further for very long cross sections)
    "ghost_frac":     0.25,   # reject table if > this fraction is out of order

    # -- Bank (TEBING) auto-detection → MIKE low-flow bank markers 4/5 --------
    "bank_pattern":  r'^TEBING',   # text that marks a bank position
    "bank_y_win":    120.0,        # bank text may sit this far above the table

    # -- Label matching --------------------------------------------------------
    "label_x_pad":   150.0,   # label may sit this far left/right of the table
    "label_y_win":    40.0,   # label may sit this far above/below DISTANCE row
}


def cad_extract_all_xs(acad_doc, wb_path, top_is_dist=False, sort_by_dist=True,
                        status_cb=None, cfg=None,
                        dry_run=False):
    """
    One-click bulk extract — template-independent.

    Works with any drawing template that has:
      * one text row of DISTANCES and one text row of LEVELS per XS,
        vertically separated (either row may be on top — auto-detected)
      * station distance & level texts sharing the same X position
      * each XS starting at distance ~0 and increasing left→right
      * a CH/CHAINAGE/BRIDGE label near each table

    Tune CAD_BULK_CFG above for new formats. Returns list of extracted names.
    """
    C = dict(CAD_BULK_CFG)
    if cfg:
        C.update(cfg)

    def _log(m):
        print(f"[CAD-BULK] {m}")
        if status_cb: status_cb(m)

    import re

    # ── Access model space (AutoCAD 2024 compatible) ─────────────────────────
    msp = None
    for getter in (lambda: acad_doc.Blocks.Item("*Model_Space"),
                   lambda: acad_doc.ModelSpace,
                   lambda: acad_doc.Blocks.Item("*MODEL_SPACE")):
        try:
            msp = getter()
            break
        except Exception:
            continue
    if msp is None:
        raise RuntimeError("Could not access ModelSpace via COM.")

    # FAST PATH: selection-set filter fetches only TEXT/MTEXT in one COM call
    # instead of iterating every entity. Falls back to full iteration.
    text_objs = None
    try:
        import pythoncom, win32com.client
        try:
            acad_doc.SelectionSets.Item("XSBULK").Delete()
        except Exception:
            pass
        ss = acad_doc.SelectionSets.Add("XSBULK")
        # Filter: TEXT/MTEXT only (DXF 0) AND model space only (DXF 410) —
        # without the 410 clause the selection also grabs paper-space
        # layouts, duplicating every XS that appears on a print sheet.
        ft = win32com.client.VARIANT(
            pythoncom.VT_ARRAY | pythoncom.VT_I2, [0, 410])
        fd = win32com.client.VARIANT(
            pythoncom.VT_ARRAY | pythoncom.VT_VARIANT,
            ["TEXT,MTEXT", "Model"])
        ss.Select(5, None, None, ft, fd)          # 5 = acSelectionSetAll
        n_sel = ss.Count
        try:
            n_all = msp.Count
        except Exception:
            n_all = -1
        if n_sel == 0 or (n_all > 50 and n_sel >= n_all):
            # filter did not apply — unusable, use fallback
            text_objs = None
            _log("Selection-set filter unavailable — using full scan.")
        else:
            text_objs = [ss.Item(i) for i in range(n_sel)]
            _log(f"Fast scan: {len(text_objs)} text objects (selection set).")
    except Exception:
        text_objs = None

    if text_objs is None:
        total = msp.Count
        _log(f"Scanning {total} objects (full iteration)...")
        text_objs = []
        for _i in range(total):
            try:
                _o = msp.Item(_i)
                if _o.ObjectName.lower() in ("acdbtext", "acdbmtext"):
                    text_objs.append(_o)
            except Exception:
                continue

    # ── Pass 1: collect texts ────────────────────────────────────────────────
    STRICT_NUM = re.compile(C['numeric_pattern'])
    name_pat   = re.compile(C['label_pattern'], re.I)

    pts    = []   # (x, y, numeric value) — strictly numeric texts only
    labels = []   # (x, y, name)
    banks  = []   # (x, y) of TEBING bank marks
    bank_pat = re.compile(C['bank_pattern'], re.I)

    for obj in text_objs:
        try:
            # Type check ALWAYS — even after selection-set filtering — so
            # attribute/dimension text can never leak into the data.
            try:
                if obj.ObjectName.lower() not in ("acdbtext", "acdbmtext"):
                    continue
            except Exception:
                continue
            try:    ip = obj.InsertionPoint
            except: ip = obj.Origin
            try:    raw = obj.TextString.strip()
            except: raw = obj.Contents.strip()
            if not raw:
                continue
            clean = re.sub(r'\{\\[^}]*\}', '', raw)
            clean = re.sub(r'\\[A-Za-z0-9,\.\-]*;?', '', clean)
            clean = re.sub(r'\{|\}', '', clean).strip()
            x, y = float(ip[0]), float(ip[1])

            if STRICT_NUM.match(clean):
                pts.append((x, y, float(clean.rstrip('mM').strip())))
            else:
                if bank_pat.search(clean):
                    banks.append((x, y))
                m = name_pat.search(clean)
                if m:
                    nm = m.group(0).strip()
                    # CH / Chainage labels -> keep ONLY the number, so the
                    # Excel sheet name is the chainage itself (e.g. '16000').
                    nm = re.sub(r'(?i)^CH(?:AINAGE)?\s*', '', nm)
                    nm = re.sub(r'[\\/*?\[\]:]', '_', nm)[:31]
                    labels.append((x, y, nm))
        except Exception:
            continue

    _log(f"Data points: {len(pts)}  |  XS labels: {len(labels)}"
         f"  |  bank marks: {len(banks)}")
    if not pts:
        _log("ERROR: no numeric data found.")
        return []

    # ── Pass 2: cluster Y levels ─────────────────────────────────────────────
    ylevels = []
    for x, y, v in sorted(pts, key=lambda p: p[1]):
        for lvl in ylevels:
            if abs(y - lvl[0]) <= C['y_jitter']:
                lvl.append(y)
                break
        else:
            ylevels.append([y])
    ymeans = sorted(sum(l)/len(l) for l in ylevels)
    _log(f"Y levels found: {len(ymeans)}")

    # ── Pass 2b: pair Y levels (template-independent) ────────────────────────
    # A DISTANCE row and its LEVEL row share the same station X positions,
    # so the correct partner is the level with the MOST matching X values,
    # searched in a wide gap window (4-30 units). This adapts to any drawing
    # template and to interleaved bridge baselines.
    def ynear(y, t): return abs(y - t) <= C['y_jitter']

    level_pts = []
    for ym in ymeans:
        level_pts.append(sorted([p for p in pts if ynear(p[1], ym)],
                                key=lambda p: p[0]))

    def _xmatch_count(pi, pj):
        """How many points in level i have an X partner in level j (±1.0)."""
        cnt, k = 0, 0
        xs_j = [p[0] for p in pj]
        for x, _, _ in pi:
            while k < len(xs_j) and xs_j[k] < x - C['x_pair_tol']:
                k += 1
            if k < len(xs_j) and abs(xs_j[k] - x) <= C['x_pair_tol']:
                cnt += 1
        return cnt

    cand_pairs = []
    for i in range(len(ymeans)):
        for j in range(i+1, len(ymeans)):
            gap = ymeans[j] - ymeans[i]
            if gap > C['row_gap_max']:
                break
            if gap < C['row_gap_min']:
                continue
            cnt = _xmatch_count(level_pts[i], level_pts[j])
            if cnt >= C['min_stations']:
                cand_pairs.append((cnt, gap, i, j))

    # most X-matches first; on ties, the CLOSER pair wins (so a 3rd row like
    # PROPOSED LEVEL sharing the same stations pairs correctly)
    cand_pairs.sort(key=lambda c: (-c[0], c[1]))
    row_pairs, used = [], set()
    for cnt, gap, i, j in cand_pairs:
        if i in used or j in used:
            continue
        row_pairs.append((ymeans[i], ymeans[j]))
        used.add(i); used.add(j)
    _log(f"Row pairs found: {len(row_pairs)}")

    # ── Pass 3-5: per row pair → X-pair → detect orientation → split ─────────
    def _distance_likeness(vals):
        """Score how much a value series behaves like survey distances.
        A step is OK if non-decreasing, or if it is a genuine table reset:
        dropping from a LARGE value (>= 20) back to ~0. The large-value
        condition stops rows of small ground levels (tidal rivers, levels
        <= 5 m or negative) from scoring as distance-like."""
        if len(vals) < 2:
            return 0.0
        ok = 0
        for a, b in zip(vals, vals[1:]):
            if b >= a - 0.001:
                ok += 1
            elif b <= C['reset_threshold'] and a >= 20.0:
                ok += 1   # genuine reset between adjacent tables
        return ok / (len(vals) - 1)

    all_tables = []   # (dist_y, y_lo, y_hi, [(x, dist, level), ...])
    for y_a, y_b in row_pairs:
        arow = sorted([p for p in pts if ynear(p[1], y_a)], key=lambda p: p[0])
        brow = sorted([p for p in pts if ynear(p[1], y_b)], key=lambda p: p[0])

        usedb = [False]*len(brow)
        seq_ab = []                      # (x, a_val, b_val)
        for ax, ay, av in arow:
            bj, bd = None, 1e9
            for j, (bx, by, bv) in enumerate(brow):
                if usedb[j]:
                    continue
                d = abs(bx - ax)
                if d < bd:
                    bd, bj = d, j
            if bj is not None and bd <= C['x_pair_tol']:
                usedb[bj] = True
                seq_ab.append((ax, av, brow[bj][2]))

        if len(seq_ab) < C['min_stations']:
            continue

        # NUMERIC orientation detection — no header text needed.
        # The distance series starts near 0 and increases; levels wander.
        #
        # V-SHAPE HANDLING: surveyors sometimes measure outward from the
        # centreline but forget the minus signs, giving 50…0…50 instead of
        # -50…0…50. _v_repair finds strictly-decreasing runs that bottom out
        # near 0 and restores the minus signs. Both raw and V-repaired
        # candidates are scored; the best wins.
        def _v_repair(vals):
            out, n, changed = list(vals), len(vals), False
            i = 0
            while i < n - 1:
                if out[i] > out[i+1]:
                    j = i
                    while j < n - 1 and out[j] > out[j+1]:
                        j += 1
                    run_len  = j - i
                    run_drop = out[i] - out[j]
                    if (run_len >= 3
                            and out[j] <= C['start_max']
                            and run_drop > 3 * C['start_max']):
                        for k in range(i, j):
                            out[k] = -out[k]
                        changed = True
                    i = j
                else:
                    i += 1
            return out, changed

        a_vals = [r[1] for r in seq_ab]
        b_vals = [r[2] for r in seq_ab]
        av_vals, av_ch = _v_repair(a_vals)
        bv_vals, bv_ch = _v_repair(b_vals)

        def _score(vals):
            return (_distance_likeness(vals)
                    + (0.2 if any(abs(v) <= 0.005 for v in vals) else 0))

        cands = [(_score(a_vals),  'a',  a_vals),
                 (_score(b_vals),  'b',  b_vals)]
        if av_ch: cands.append((_score(av_vals), 'av', av_vals))
        if bv_ch: cands.append((_score(bv_vals), 'bv', bv_vals))
        cands.sort(key=lambda c: -c[0])
        best_score, which, best_vals = cands[0]

        if which in ('a', 'av'):
            seq = [(x, dv, b) for (x, a, b), dv in zip(seq_ab, best_vals)]
            dist_y = y_a
        else:
            seq = [(x, dv, a) for (x, a, b), dv in zip(seq_ab, best_vals)]
            dist_y = y_b
            _log(f"  [auto] row pair at Y≈{y_a:.0f}: DISTANCE row on TOP")
        if which in ('av', 'bv'):
            _log(f"  [auto] V-shaped distances at Y≈{dist_y:.0f} — "
                 f"minus signs restored on the left side")

        # Repair missing-decimal typos (e.g. 45977 → 45.977).
        # STRICT rule: only repair when the fixed value fits BETWEEN two
        # normal neighbours — this prevents plan-view chainage markers
        # (500, 1000, 1500 …) from being "repaired" into fake stations.
        repaired = []
        for k, (x, d, o) in enumerate(seq):
            prev_d = seq[k-1][1] if k > 0 else None
            next_d = seq[k+1][1] if k < len(seq)-1 else None
            if d > C['max_distance']:
                fixed = d / 1000.0
                if (prev_d is not None and next_d is not None
                        and prev_d < C['max_distance'] and next_d < C['max_distance']
                        and prev_d - 0.001 < fixed < next_d + 0.001):
                    _log(f"  [repair] distance {d} -> {fixed}")
                    d = fixed
            repaired.append((x, d, o))
        seq = repaired

        # Split into tables: distance reset to <=5 starts a new XS
        tables, cur, prev_d = [], [], None
        for x, d, o in seq:
            if prev_d is not None and d < prev_d - 0.001 and d <= C['reset_threshold']:
                tables.append(cur)
                cur = []
            cur.append((x, d, o))
            prev_d = d
        if cur:
            tables.append(cur)

        # VALIDITY / CLEANUP — instead of rejecting whole tables, drop only
        # the bad points; reject only clear ghosts.
        for t in tables:
            # 1) drop points with implausible distances (> 500 m)
            t2 = [p for p in t if p[1] <= C['max_distance']]
            n_big = len(t) - len(t2)
            if n_big:
                _log(f"  [drop] {n_big} point(s) with distance > {C['max_distance']:.0f} "
                     f"at X≈{t[0][0]:.0f}")

            if len(t2) < C['min_stations']:
                continue

            # 2) keep the longest non-decreasing run of distances; this
            #    removes isolated out-of-order points (typos) while a truly
            #    decreasing/ghost row collapses and is rejected below.
            n = len(t2)
            dp   = [1]*n
            prev = [-1]*n
            for i in range(n):
                for j in range(i):
                    if t2[j][1] <= t2[i][1] + 0.001 and dp[j]+1 > dp[i]:
                        dp[i] = dp[j]+1
                        prev[i] = j
            best = max(range(n), key=lambda i: dp[i])
            keep_idx = []
            k = best
            while k != -1:
                keep_idx.append(k)
                k = prev[k]
            keep_idx.reverse()
            t3 = [t2[i] for i in keep_idx]
            dropped = n - len(t3)
            if dropped:
                _log(f"  [drop] {dropped} out-of-order point(s) "
                     f"at X≈{t2[0][0]:.0f}")

            # 3) ghost rejection
            if dropped / n > C['ghost_frac']:
                _log(f"  [skip] ghost row at X≈{t2[0][0]:.0f} "
                     f"({dropped}/{n} points out of order)")
                continue
            if len(t3) < C['min_stations']:
                continue
            if t3[0][1] > C['start_max']:   # must start at ~0
                _log(f"  [skip] fragment at X≈{t3[0][0]:.0f} "
                     f"(starts at {t3[0][1]:.1f}, not 0)")
                continue
            all_tables.append((dist_y, min(y_a, y_b), max(y_a, y_b), t3))

    _log(f"XS tables found: {len(all_tables)}")

    # ── Pass 6: name + write each table (skip duplicates) ────────────────────
    used_labels = set()
    seen_data   = set()   # exact data signatures already written
    seen_sets   = []      # point-sets, to catch partial/subset duplicates
    extracted   = []
    skipped_dup = 0
    # Give priority to tables that have a label nearby, so a stray duplicate
    # copy can never claim the data before the properly-labelled table does.
    def _has_label(entry):
        dist_y, y_lo, y_hi, table = entry
        xmin = min(r[0] for r in table)
        xmax = max(r[0] for r in table)
        return any(xmin-C['label_x_pad'] <= l[0] <= xmax+C['label_x_pad']
                   and y_lo-C['label_y_win'] <= l[1] <= y_hi+C['label_y_win']
                   for l in labels)

    # labeled first; within each group: top row first, then left→right
    all_tables.sort(key=lambda r: (not _has_label(r),
                                   -r[0], min(p[0] for p in r[3])))

    _cad_xs_locations.clear()
    sheets_out = []   # (name, dist_vals, rl_vals, m8_offset, m16_offset)
    for idx, (dist_y, y_lo, y_hi, table) in enumerate(all_tables):
        xmin = min(r[0] for r in table)
        xmax = max(r[0] for r in table)
        xmid = (xmin + xmax) / 2

        # Fixed orientation (per drawing standard):
        # r[1] = distance (lower row), r[2] = OGL (upper row).
        # The 'TOP text is' radio is intentionally ignored for bulk extract.
        dist_vals = [r[1] for r in table]
        rl_vals   = [r[2] for r in table]

        # Always write in ascending distance order (0 → 100)
        combined  = sorted(zip(dist_vals, rl_vals), key=lambda r: r[0])
        dist_vals = [r[0] for r in combined]
        rl_vals   = [r[1] for r in combined]

        # Duplicate check — identical OR subset of already-written data → skip
        sig = tuple((round(d, 3), round(r, 3))
                    for d, r in zip(dist_vals, rl_vals))
        sig_set = frozenset(sig)
        if sig in seen_data or any(
                len(sig_set & s) >= 0.9 * len(sig_set) for s in seen_sets):
            skipped_dup += 1
            continue
        seen_data.add(sig)
        seen_sets.append(sig_set)

        # Label: pick the candidate CLOSEST to the table centre
        cands = [l for l in labels
                 if xmin-C['label_x_pad'] <= l[0] <= xmax+C['label_x_pad']
                 and y_lo-C['label_y_win'] <= l[1] <= y_hi+C['label_y_win']
                 and l[2] not in used_labels]
        if cands:
            cands.sort(key=lambda l: abs(l[0] - xmid))
            xs_name = cands[0][2]
            used_labels.add(xs_name)
        else:
            xs_name = f"XS_{idx+1:03d}"

        # ── Auto-detect banks (TEBING) → MIKE low-flow bank markers ─────
        m8_off = m16_off = None
        tb = sorted(b[0] for b in banks
                    if xmin-2 <= b[0] <= xmax+2
                    and -5 <= b[1] - y_hi <= C['bank_y_win'])
        if len(tb) >= 2:
            # outermost pair = left & right bank; convert X → distance by
            # linear interpolation over the table's station positions
            stn = sorted((r[0], r[1]) for r in table)   # (x, dist)
            def _x_to_dist(bx):
                if bx <= stn[0][0]:  return stn[0][1]
                if bx >= stn[-1][0]: return stn[-1][1]
                for (x1, d1), (x2, d2) in zip(stn, stn[1:]):
                    if x1 <= bx <= x2:
                        if x2 - x1 < 1e-9: return d1
                        return d1 + (d2-d1)*(bx-x1)/(x2-x1)
                return None
            m8_off  = _x_to_dist(tb[0])
            m16_off = _x_to_dist(tb[-1])
            if len(tb) > 2:
                _log(f"  [note] [{xs_name}] {len(tb)} bank marks — "
                     f"using outermost pair")

        # record drawing location (used by the "Show in AutoCAD" feature
        # and printed for unnamed tables so they can be found manually)
        _cad_xs_locations[xs_name] = (xmin, y_lo, xmax, y_hi)
        loc_txt = (f" — at drawing X≈{(xmin+xmax)/2:.0f}, "
                   f"Y≈{(y_lo+y_hi)/2:.0f}"
                   if xs_name.startswith("XS_") else "")

        bank_txt = (f", banks {m8_off:.1f}/{m16_off:.1f}"
                    if m8_off is not None else "")
        if dry_run:
            _log(f"  [preview] [{xs_name}] {len(dist_vals)} pts, "
                 f"dist {dist_vals[0]:.1f} → {dist_vals[-1]:.1f}, "
                 f"level {min(rl_vals):.2f} … {max(rl_vals):.2f}"
                 f"{bank_txt}{loc_txt}")
        else:
            sheets_out.append((xs_name, dist_vals, rl_vals, m8_off, m16_off))
            _log(f"  [OK] [{xs_name}] {len(dist_vals)} points"
                 f"{bank_txt}{loc_txt}")
        extracted.append(xs_name)

    if skipped_dup:
        _log(f"Skipped {skipped_dup} duplicate table(s) "
             f"(drawing contains repeated copies).")

    # ── Summary (especially useful in preview mode) ──────────────────────────
    unnamed = [n for n in extracted if n.startswith('XS_')]
    unused_labels = sorted({l[2] for l in labels} - used_labels)
    _log(f"SUMMARY: {len(extracted)} XS "
         f"({len(extracted)-len(unnamed)} named, {len(unnamed)} unnamed)")
    if unnamed:
        _log(f"  ⚠ unnamed tables: {unnamed}")
        for un in unnamed:
            loc = _cad_xs_locations.get(un)
            if loc:
                cx, cy = (loc[0]+loc[2])/2, (loc[1]+loc[3])/2
                _log(f"      {un}: drawing X≈{cx:.1f}  Y≈{cy:.1f}   "
                     f"(use 'Show in AutoCAD' or ZOOM Center)")
    if unused_labels:
        _log(f"  ⚠ labels with no table: {unused_labels}")
    if dry_run:
        _log("PREVIEW ONLY — nothing was written. "
             "If counts and names look right, run EXTRACT ALL.")
        return extracted

    # ── Pass 7: reorder workbook sheets ──────────────────────────────────────
    # CH sheets sorted by chainage, then BRIDGE sheets by number
    # (downstream before upstream), then anything else.
    def _sheet_order_key(name):
        # pure-number names (chainage) sort first, numerically
        m = re.match(r'^(\d+(?:\.\d+)?)$', name.strip())
        if m:
            return (0, float(m.group(1)), 0)
        m = re.match(r'CH(?:AINAGE)?\s*(\d+(?:\.\d+)?)', name, re.I)
        if m:
            return (0, float(m.group(1)), 0)
        m = re.match(r'BRIDGE\s*(\d+)', name, re.I)
        if m:
            stream = 0 if 'DOWN' in name.upper() else 1
            return (1, int(m.group(1)), stream)
        return (2, 0, 0)

    # Single batch write: one workbook, all sheets, one save.
    sheets_out.sort(key=lambda s: _sheet_order_key(s[0]))
    _wb = openpyxl.Workbook()
    if "Sheet" in _wb.sheetnames:
        del _wb["Sheet"]
    from openpyxl.chart import ScatterChart, Reference, Series
    for xs_name, dist_vals, rl_vals, m8_off, m16_off in sheets_out:
        ws = _wb.create_sheet(xs_name[:31])
        ws["A1"] = "Distance (m)"
        ws["B1"] = "Reduced Level (m)"
        for i, (d, r) in enumerate(zip(dist_vals, rl_vals), start=2):
            ws.cell(row=i, column=1, value=round(d, 3))
            ws.cell(row=i, column=2, value=round(r, 3))
        # bank offsets held in memory only — NOT written to Excel
        try:
            chart = ScatterChart()
            chart.title = f"XS {xs_name}"
            chart.style = 10
            chart.x_axis.title = "Distance (m)"
            chart.y_axis.title = "RL (m)"
            chart.legend = None
            nrows = len(dist_vals)
            x_ref = Reference(ws, min_col=1, min_row=2, max_row=nrows+1)
            y_ref = Reference(ws, min_col=2, min_row=2, max_row=nrows+1)
            series = Series(y_ref, x_ref, title=xs_name)
            series.graphicalProperties.line.solidFill = "2563EB"
            chart.series.append(series)
            chart.shape = 4
            chart.width, chart.height = 18, 12
            ws.add_chart(chart, "D1")
        except Exception:
            pass
    try:
        _wb.save(wb_path)
        _log(f"Saved {len(sheets_out)} sheets → {wb_path}")
    except PermissionError:
        _log("ERROR: cannot save — close the Excel file first.")
        raise

    return extracted

# ── XS Converter engine + tab ──────────────────────────────────────────
# ══════════════════════════════════════════════════════════════════════════════
#  XS CONVERTER ENGINE
#  Converts Excel survey data (one sheet per XS) → MIKE 11 .txt + .xns11
# ══════════════════════════════════════════════════════════════════════════════

def xs_read_excel(filepath):
    """
    Read an Excel file where each sheet = one cross section.
    Sheet name = chainage or XS ID.
    Expects columns: X (offset), Z (elevation) in first two numeric columns.
    Returns list of {chainage_label, x_pts, z_pts}.
    """
    wb = openpyxl.load_workbook(filepath, read_only=True, data_only=True)
    sections = []
    for sheet_name in wb.sheetnames:
        ws = wb[sheet_name]
        x_pts, z_pts = [], []
        for row in ws.iter_rows(values_only=True):
            nums = [c for c in row if isinstance(c, (int, float))]
            if len(nums) >= 2:
                x_pts.append(float(nums[0]))
                z_pts.append(float(nums[1]))
        if len(x_pts) >= 2:
            sections.append({
                "chainage_label": str(sheet_name).strip(),
                "x": x_pts,
                "z": z_pts,
            })
    return sections

# Global bank-slope threshold (m/m) used when detecting MIKE markers 4/5
# from the profile. Adjustable in the UI ("Bank slope" field, CAD panel ⑤).
XS_SLOPE_THRESHOLD = 0.15

def xs_detect_banks_from_profile(x_pts, z_pts, slope_threshold=0.15):
    """
    Slope-based bank detection on the extracted profile itself — same idea
    as the DEM tab's detect_banks_slope, but using the XS (x, z) data.

    Walk outward from the thalweg on each side:
      * skip the flat channel bed,
      * climb the steep bank face (|dz/dx| >= slope_threshold),
      * the index where the steep climb ENDS is the bank top (marker 4/5).

    Returns (left_idx, right_idx) — point indices, or None where not found.
    """
    n = len(x_pts)
    if n < 3 or not z_pts:
        return None, None
    min_idx = z_pts.index(min(z_pts))

    def slope(i, j):
        dx = x_pts[j] - x_pts[i]
        return abs(z_pts[j] - z_pts[i]) / dx if dx > 1e-9 else 0.0

    # LEFT: walk from thalweg toward index 0
    left_idx, steep = None, False
    j = min_idx
    while j > 0:
        if slope(j-1, j) >= slope_threshold:
            steep = True
            j -= 1
        else:
            if steep:
                left_idx = j
                break
            j -= 1
    if steep and left_idx is None:
        left_idx = 0          # steep all the way to the end

    # RIGHT: walk from thalweg toward last index
    right_idx, steep = None, False
    j = min_idx
    while j < n - 1:
        if slope(j, j+1) >= slope_threshold:
            steep = True
            j += 1
        else:
            if steep:
                right_idx = j
                break
            j += 1
    if steep and right_idx is None:
        right_idx = n - 1

    return left_idx, right_idx


def xs_detect_markers(x_pts, z_pts,
                       marker8_offset=None, marker16_offset=None,
                       slope_threshold=None):
    """
    Assign MIKE 11 marker bitmask values to XS points — FULL 5 markers:
      <#1>  = Left levee bank    — always first point (outermost left)
      <#2>  = Thalweg            — lowest elevation point
      <#4>  = Right levee bank   — always last point (outermost right)
      <#8>  = Left low flow bank  (MIKE marker 4)
      <#16> = Right low flow bank (MIKE marker 5)

    Low-flow banks are resolved in priority order:
      1. explicit offsets (e.g. from DEM bank detection)
      2. slope-based detection on the profile itself (like the DEM tab)
      3. highest interior point on that side (guarantees a full marker set
         whenever interior points exist)
    """
    if slope_threshold is None:
        slope_threshold = XS_SLOPE_THRESHOLD

    markers = [0] * len(x_pts)
    if not z_pts or len(x_pts) < 2:
        return markers

    n       = len(x_pts)
    min_idx = z_pts.index(min(z_pts))

    # ── priority 1: explicit offsets ─────────────────────────────────────────
    if marker8_offset is not None:
        idx8 = min(range(n), key=lambda i: abs(x_pts[i] - marker8_offset))
        if 0 < idx8 < min_idx:
            markers[idx8] = 8
    if marker16_offset is not None:
        idx16 = min(range(n), key=lambda i: abs(x_pts[i] - marker16_offset))
        if min_idx < idx16 < n - 1:
            markers[idx16] = 16

    # ── priority 2: slope detection on the profile ───────────────────────────
    if 8 not in markers or 16 not in markers:
        li, ri = xs_detect_banks_from_profile(x_pts, z_pts, slope_threshold)
        if 8 not in markers and li is not None and 0 < li < min_idx:
            markers[li] = 8
        if 16 not in markers and ri is not None and min_idx < ri < n - 1:
            markers[ri] = 16

    # ── priority 3: highest interior point (guaranteed fallback) ─────────────
    if 8 not in markers and min_idx > 1:
        hi = max(range(1, min_idx), key=lambda i: z_pts[i])
        markers[hi] = 8
    if 16 not in markers and min_idx < n - 2:
        hi = max(range(min_idx + 1, n - 1), key=lambda i: z_pts[i])
        markers[hi] = 16

    # These always win — set last
    markers[0]       = 1   # <#1>  left levee bank
    markers[min_idx] = 2   # <#2>  thalweg
    markers[-1]      = 4   # <#4>  right levee bank

    return markers


def xs_to_mike11_txt(sections, river_name, reach_name,
                      start_chainage, end_chainage, interval):
    """
    Generate MIKE 11 cross section text format (.txt).
    Format matches Global Mapper / MIKE Zero import specification exactly.

    Structure per XS:
      RiverName
      RiverName
                chainage
      COORDINATES
          0
      FLOW DIRECTION
          0
      PROTECT DATA
          0
      DATUM
            0.00
      RADIUS TYPE
          0
      DIVIDE X-Section
      0
      SECTION ID
           
      INTERPOLATED
          0
      ANGLE
          0.00   0
      RESISTANCE NUMBERS
         1  0     1.000     1.000     1.000    1.000    1.000
      PROFILE        n_pts
      offset\tz     1.000     <#marker>     0     0.000     0
      ...
      LEVEL PARAMS
         0  0    0.000  0    0.000  50
      *******************************
    """
    lines = []

    for sec in sections:
        label     = sec["chainage_label"]
        x_pts     = sec["x"]
        z_pts     = sec["z"]
        markers   = xs_detect_markers(x_pts, z_pts,
                                    sec.get("marker8_offset"),
                                    sec.get("marker16_offset"))
        riv       = sec.get("river_name", river_name) or river_name
        rch       = sec.get("reach_name", reach_name) or reach_name

        try:
            chainage = float(label)
        except ValueError:
            chainage = 0.0

        # ── Header: river name twice then chainage ────────────────────────────
        lines.append(riv)
        lines.append(riv)
        lines.append(f"          {chainage:.3f}")

        # ── Fixed blocks ──────────────────────────────────────────────────────
        lines.append("COORDINATES")
        lines.append("    0")
        lines.append("FLOW DIRECTION")
        lines.append("    0")
        lines.append("PROTECT DATA")
        lines.append("    0")
        lines.append("DATUM")
        lines.append("      0.00")
        lines.append("RADIUS TYPE")
        lines.append("    0")
        lines.append("DIVIDE X-Section")
        lines.append("0")
        lines.append("SECTION ID")
        lines.append("     ")
        lines.append("INTERPOLATED")
        lines.append("    0")
        lines.append("ANGLE")
        lines.append("    0.00   0")
        lines.append("RESISTANCE NUMBERS")
        lines.append("   1  0     1.000     1.000     1.000    1.000    1.000")

        # ── PROFILE: n_pts on same line ───────────────────────────────────────
        lines.append(f"PROFILE        {len(x_pts)}")

        # ── Profile rows: offset TAB z  resistance  <#marker>  0  0.000  0 ───
        for x, z, m in zip(x_pts, z_pts, markers):
            # Marker: 1=left bank, 2=thalweg, 3=right bank, 0=no marker
            # Global Mapper uses <#N> notation
            marker_str = f"<#{m}>" if m > 0 else "<#0>"
            # MIKE 11 uses <#0> for no marker, <#1>,<#2>,<#3>,<#8>,<#16> for banks
            lines.append(f"{x:.3f}	{z:.3f}     1.000     {marker_str}     0     0.000     0")

        # ── Footer ────────────────────────────────────────────────────────────
        lines.append("LEVEL PARAMS")
        lines.append("   0  0    0.000  0    0.000  50")
        lines.append("*" * 31)

    return "\r\n".join(lines)

def xs_to_xns11(sections, river_name, reach_name, out_xns11_path):
    """
    Write cross sections directly to a .xns11 file via mikeio1d.
    Falls back to a helpful error message if mikeio1d write is not supported.
    """
    try:
        # mikeio1d Xns11 creation API (if available)
        from mikeio1d.cross_sections import CrossSectionCollection
        # Build collection
        csc = CrossSectionCollection()
        for sec in sections:
            label  = sec["chainage_label"]
            x_pts  = sec["x"]
            z_pts  = sec["z"]
            markers= xs_detect_markers(x_pts, z_pts,
                                       sec.get("marker8_offset"),
                                       sec.get("marker16_offset"))
            try:
                ch = float(label)
            except ValueError:
                ch = 0.0
            raw = pd.DataFrame({"x": x_pts, "z": z_pts, "markers": markers,
                                  "marker_labels": [""] * len(x_pts)})
            csc.add(location_id=reach_name, chainage=ch,
                    topo_id="1", raw=raw)
        csc.write(out_xns11_path)
        return True, f"xns11 written: {os.path.basename(out_xns11_path)}"
    except Exception as e:
        return False, (f"Direct xns11 write not supported by this mikeio1d version.\n"
                       f"({e})\nUse the .txt file and import via MIKE Zero instead.")

def xs_run_conversion(reaches, out_txt_path, out_xns11_path,
                       progress_cb=None, status_cb=None):
    """
    Main conversion engine. reaches is list of reach dicts:
      {river_name, reach_name, start_ch, end_ch, interval, excel_path}
    """
    all_sections = []
    total = len(reaches)

    for idx, reach in enumerate(reaches):
        if status_cb:
            status_cb(f"Reading {os.path.basename(reach['excel_path'])}  "
                      f"({idx+1}/{total})")
        try:
            secs = xs_read_excel(reach["excel_path"])
            # Filter to chainage range if numeric labels available
            filtered = []
            for s in secs:
                try:
                    ch = float(s["chainage_label"])
                    if reach["start_ch"] <= ch <= reach["end_ch"]:
                        filtered.append(s)
                except ValueError:
                    filtered.append(s)  # keep non-numeric labels
            if not filtered:
                filtered = secs  # if nothing in range, keep all
            # Attach river/reach info
            for s in filtered:
                s["river_name"] = reach["river_name"]
                s["reach_name"] = reach["reach_name"]
            all_sections.extend(filtered)
        except Exception as e:
            if status_cb: status_cb(f"Error reading reach {idx+1}: {e}")
        if progress_cb: progress_cb((idx + 0.5) / total)

    if not all_sections:
        return False, "No cross sections found.", ""

    # Write .txt
    txt_content = xs_to_mike11_txt(
        all_sections,
        reaches[0]["river_name"],
        reaches[0]["reach_name"],
        reaches[0]["start_ch"],
        reaches[0]["end_ch"],
        reaches[0]["interval"],
    )
    with open(out_txt_path, "w") as f:
        f.write(txt_content)

    # Write .xns11
    ok, xns_msg = xs_to_xns11(all_sections,
                                reaches[0]["river_name"],
                                reaches[0]["reach_name"],
                                out_xns11_path)

    if progress_cb: progress_cb(1.0)
    summary = (f"✅ Converted {len(all_sections)} cross section(s) "
               f"from {total} reach(es).\n"
               f"  📄 TXT → {os.path.basename(out_txt_path)}\n"
               f"  {'✅' if ok else '⚠️ '} XNS11 → {xns_msg}")
    return True, summary, txt_content


# ══════════════════════════════════════════════════════════════════════════════
#  TAB 1 — XS CONVERTER
# ══════════════════════════════════════════════════════════════════════════════
t0 = page_xs; t0.configure(fg_color="transparent")

# State
xs_reaches = []   # list of reach config dicts
xs_preview_text = {"v": ""}

def _xs_add_reach():
    """Add a reach row to the reaches table."""
    idx   = len(xs_reaches)
    frame = ctk.CTkFrame(xs_reach_scroll, fg_color=DARK, corner_radius=6)
    frame.pack(fill="x", padx=4, pady=3)

    def _e(ph, w=90):
        e = ctk.CTkEntry(frame, placeholder_text=ph, fg_color=CARD,
                          border_color=BORDER, text_color=FG,
                          width=w, height=26)
        e.pack(side="left", padx=2, pady=4)
        return e

    ctk.CTkLabel(frame, text=f"R{idx+1}", font=("Consolas",9),
                 text_color=FGMID, width=24).pack(side="left", padx=(6,2))

    e_river  = _e("River name",  110)
    e_reach  = _e("Reach name",  110)
    e_start  = _e("Start ch",     80)
    e_end    = _e("End ch",       80)
    e_int    = _e("Interval",     70)

    xl_lbl = ctk.CTkLabel(frame, text="[no file]", font=("Consolas",9),
                           text_color=FGMID, width=140)
    xl_lbl.pack(side="left", padx=4)

    reach = {"river_name":"","reach_name":"","start_ch":0,"end_ch":999999,
             "interval":1000,"excel_path":"","frame":frame}

    def _browse_xl():
        fp = filedialog.askopenfilename(
            title=f"Select Excel for Reach {idx+1}",
            filetypes=(("Excel","*.xlsx *.xls *.xlsm"),("All","*.*")))
        if fp:
            reach["excel_path"] = fp
            xl_lbl.configure(text=os.path.basename(fp), text_color=FG)

    ctk.CTkButton(frame, text="📂", width=28, height=26,
                  fg_color="transparent", border_width=1,
                  border_color=BORDER, text_color=FGMID,
                  hover_color=NAV_HOVER,
                  command=_browse_xl).pack(side="left", padx=2)

    def _remove():
        frame.destroy()
        try: xs_reaches.remove(reach)
        except: pass

    ctk.CTkButton(frame, text="✕", width=26, height=26,
                  fg_color=RED, hover_color="#B91C1C",
                  command=_remove).pack(side="left", padx=3)

    def _sync(*_):
        reach["river_name"] = e_river.get().strip()
        reach["reach_name"] = e_reach.get().strip()
        try: reach["start_ch"] = float(e_start.get())
        except: pass
        try: reach["end_ch"]   = float(e_end.get())
        except: pass
        try: reach["interval"] = float(e_int.get())
        except: pass

    for e in [e_river, e_reach, e_start, e_end, e_int]:
        e.bind("<FocusOut>", _sync)

    xs_reaches.append(reach)

def _xs_run():
    """Validate, run conversion, show results."""
    # Sync all entries
    for r in xs_reaches:
        pass  # FocusOut already synced

    if not xs_reaches:
        xs_status.configure(text="Add at least one reach.", text_color=RED)
        return
    if not all(r["excel_path"] for r in xs_reaches):
        xs_status.configure(text="Browse an Excel file for each reach.", text_color=RED)
        return

    out_dir = xs_out_dir.get().strip()
    if not out_dir or not os.path.isdir(out_dir):
        xs_status.configure(text="Select a valid output folder.", text_color=RED)
        return

    out_txt  = os.path.join(out_dir, "Mike11_CrossSections.txt")
    out_xns  = os.path.join(out_dir, "Mike11_CrossSections.xns11")

    xs_status.configure(text="CONVERTING...", text_color=ORANGE)
    xs_prog.set(0)
    xs_preview_box.configure(state="normal")
    xs_preview_box.delete("1.0","end")
    xs_preview_box.configure(state="disabled")

    def _run():
        ok, summary, txt = xs_run_conversion(
            xs_reaches, out_txt, out_xns,
            progress_cb=lambda v: app.after(0, lambda v=v: xs_prog.set(v)),
            status_cb=lambda s: app.after(0,
                lambda s=s: xs_status.configure(text=s, text_color=ORANGE))
        )
        xs_preview_text["v"] = txt
        app.after(0, lambda: xs_status.configure(
            text=summary if ok else summary,
            text_color=GREEN if ok else RED))
        # Show preview
        app.after(0, lambda: [
            xs_preview_box.configure(state="normal"),
            xs_preview_box.delete("1.0","end"),
            xs_preview_box.insert("end", txt[:4000] +
                                   ("\n... (truncated)" if len(txt)>4000 else "")),
            xs_preview_box.configure(state="disabled")
        ])
        if ok:
            agent_say(f"✅ XS conversion complete.\n{summary}")

    threading.Thread(target=_run, daemon=True).start()

def _xs_browse_out():
    d = filedialog.askdirectory(title="Select output folder")
    if d:
        xs_out_dir.delete(0,"end")
        xs_out_dir.insert(0, d)

def _xs_preview_xs(event=None):
    """When user clicks a row in XS list, plot that XS and sync navigator."""
    sel = xs_list_lb.curselection()
    if not sel: return
    item  = xs_list_lb.get(sel[0])
    label = item.split("  [")[0].strip()

    sec = None
    for s in dem_state.get("sections", []):
        if str(s["chainage_label"]).strip() == label:
            sec = s; break
    if sec is None and hasattr(_xs_preview_xs, "_lookup"):
        sec = _xs_preview_xs._lookup.get(label)
    if sec is None: return

    mks = xs_detect_markers(sec["x"], sec["z"],
                             sec.get("marker8_offset"),
                             sec.get("marker16_offset"))
    _xs_plot_section(sec["x"], sec["z"], mks,
        title=f"Ch {label}  —  {sec.get('river_name','')} "
              f"{sec.get('reach_name','')}")
    xs_xs_title.configure(text=f"Ch {label}", text_color=BLUE)
    # Sync navigator index
    for i, s in enumerate(_xs_nav.get("secs",[])):
        if str(s["chainage_label"]).strip() == label:
            _xs_nav["idx"] = i
            xs_nav_counter.configure(
                text=f"{i+1} / {len(_xs_nav['secs'])}", text_color=FGMID)
            break

_xs_preview_xs._lookup = {}

def _xs_scan_sheets():
    """Scan all loaded Excel files and populate the XS list."""
    xs_list_lb.delete(0,"end")
    for reach in xs_reaches:
        if not reach["excel_path"]: continue
        try:
            secs = xs_read_excel(reach["excel_path"])
            for s in secs:
                xs_list_lb.insert("end",
                    f"{s['chainage_label']}  [{reach['reach_name'] or reach['excel_path'][-15:]}]")
        except Exception as e:
            xs_list_lb.insert("end", f"Error: {e}")

# ── LEFT PANEL ────────────────────────────────────────────────────────────────
# Horizontal PanedWindow — left panel and right panel both resizable by drag
t0_hpaned = tk.PanedWindow(t0, orient="horizontal",
                            sashwidth=6, sashrelief="flat",
                            background=BORDER, bd=0)
t0_hpaned.pack(fill="both", expand=True)

t0_left_outer = ctk.CTkFrame(t0_hpaned, fg_color=CARD,
                               corner_radius=12,
                               border_width=1, border_color=BORDER)
t0_hpaned.add(t0_left_outer, stretch="never", minsize=280, width=360)
t0_left = t0_left_outer

# ── Source selector (pill toggle at top) ─────────────────────────────────────
xs_source_var = ctk.StringVar(value="cad")

src_hdr = ctk.CTkFrame(t0_left, fg_color=DARK, corner_radius=0)
src_hdr.pack(fill="x")
ctk.CTkLabel(src_hdr, text="INPUT SOURCE",
             font=("Segoe UI",10,"bold"),
             text_color=FGMID).pack(side="left", padx=14, pady=8)

src_pill = ctk.CTkFrame(src_hdr, fg_color=BG, corner_radius=20)
src_pill.pack(side="right", padx=10, pady=6)
btn_survey = None  # removed — survey is now inside AutoCAD tab

def _xs_switch_source(mode):
    xs_source_var.set(mode)
    xs_dem_panel.pack_forget()
    xs_cad_panel.pack_forget()
    btn_dem.configure(fg_color="transparent", text_color=FGMID)
    btn_cad.configure(fg_color="transparent", text_color=FGMID)
    if mode == "dem":
        xs_dem_panel.pack(fill="both", expand=True)
        btn_dem.configure(fg_color=BLUE, text_color=FG)
    else:  # cad
        xs_cad_panel.pack(fill="both", expand=True)
        btn_cad.configure(fg_color=BLUE, text_color=FG)

btn_dem = ctk.CTkButton(src_pill, text="DEM", width=60, height=26,
                         fg_color="transparent", text_color=FGMID,
                         hover_color=NAV_HOVER, corner_radius=20,
                         command=lambda: _xs_switch_source("dem"))
btn_dem.pack(side="left", padx=(0,2), pady=2)

btn_cad = ctk.CTkButton(src_pill, text="AutoCAD", width=76, height=26,
                         fg_color="transparent", text_color=FGMID,
                         hover_color=NAV_HOVER, corner_radius=20,
                         command=lambda: _xs_switch_source("cad"))
btn_cad.pack(side="left", padx=(0,2), pady=2)

# Survey panel removed — conversion now lives in the AutoCAD tab
# Create stub widgets so engine functions don't crash
xs_reach_scroll = ctk.CTkFrame(page_xs, fg_color="transparent")  # hidden stub
xs_out_dir      = ctk.CTkEntry(page_xs, fg_color="transparent")  # hidden stub
xs_list_lb      = tk.Listbox(page_xs)                            # hidden stub
xs_status       = ctk.CTkLabel(page_xs, text="")                 # hidden stub
xs_prog         = ctk.CTkProgressBar(page_xs)                    # hidden stub
xs_prog.set(0)

# ── DEM panel (hidden initially) ─────────────────────────────────────────────
xs_dem_panel = ctk.CTkScrollableFrame(t0_left, fg_color="transparent")
# not packed yet — shown when DEM pill is clicked

xs_cad_panel = ctk.CTkScrollableFrame(t0_left, fg_color="transparent")
# not packed yet — shown when AutoCAD pill is clicked

# ── RIGHT PANEL ───────────────────────────────────────────────────────────────
t0_right = ctk.CTkFrame(t0_hpaned, fg_color="transparent")
t0_hpaned.add(t0_right, stretch="always", minsize=400)
# Set initial sash position after window renders
app.after(300, lambda: t0_hpaned.sash_place(0, 370, 0))

# ── Vertical PanedWindow: map on top (most space), TXT preview below ──────────
from matplotlib.backends.backend_tkagg import NavigationToolbar2Tk
xs_paned = tk.PanedWindow(t0_right, orient="vertical",
                           sashwidth=6, sashrelief="flat",
                           background=BORDER, bd=0)
xs_paned.pack(fill="both", expand=True)
app.after(200, lambda: xs_paned.sash_place(0, 0, 340))  # top=340px bottom=rest

# ── Top pane: Map / XS preview ────────────────────────────────────────────────
xs_graph_card = _card(xs_paned)
xs_paned.add(xs_graph_card, stretch="always", minsize=300)

# Label + toolbar row
xs_graph_hdr = ctk.CTkFrame(xs_graph_card, fg_color="transparent")
xs_graph_hdr.pack(fill="x", padx=8, pady=(6,0))
ctk.CTkLabel(xs_graph_hdr, text="MAP / XS PREVIEW",
             font=("Segoe UI",11,"bold"), text_color=FGMID).pack(side="left", padx=6)

xs_fig = Figure(dpi=100)
xs_fig.patch.set_facecolor(CARD)
xs_graph_ax = xs_fig.add_subplot(111)
sax(xs_graph_ax)
xs_graph_ax.set_title("Load DEM and centreline, then click Step 1",
                        fontsize=9, color=FGMID)
xs_graph_canvas = FigureCanvasTkAgg(xs_fig, master=xs_graph_card)

xs_toolbar_frame = ctk.CTkFrame(xs_graph_card, fg_color=CARD, corner_radius=0)
xs_toolbar_frame.pack(fill="x", padx=8, pady=(0,2))
xs_toolbar = NavigationToolbar2Tk(xs_graph_canvas, xs_toolbar_frame,
                                   pack_toolbar=False)
xs_toolbar.config(background=CARD)
for child in xs_toolbar.winfo_children():
    try: child.config(background=CARD)
    except: pass
xs_toolbar.pack(side="left")

xs_graph_canvas.get_tk_widget().pack(fill="both", expand=True, padx=8, pady=(0,8))
xs_graph_canvas.draw()

# ── Bottom pane: TXT preview (collapsible by dragging sash) ──────────────────
xs_txt_card = _card(xs_paned)
xs_paned.add(xs_txt_card, stretch="always", minsize=220)

# Header row with title + nav toolbar
# ── XS Navigator state ───────────────────────────────────────────────────────
_xs_nav = {
    "secs":    [],    # list of {chainage_label, x, z, river_name, reach_name, ...}
    "idx":     0,     # current index
}

# ── XS preview panel ──────────────────────────────────────────────────────────
# Row 1: Excel picker
# xs_xl_pick_lbl stub — status shown in nav row title instead
xs_xl_pick_lbl = None   # removed browse row; files loaded via tab tables

def _xs_nav_load_from_path(fp, river_hint=""):
    """Load an Excel file into the XS navigator. Called by browse or row click."""
    try:
        wb = openpyxl.load_workbook(fp, read_only=True, data_only=True)
        river = river_hint or os.path.splitext(os.path.basename(fp))[0]
        river = river.replace("_CrossSections","").replace("_crosssections","")
        secs = []
        for sheet_name in wb.sheetnames:
            if sheet_name.lower() in ("sheet","sheet1"): continue
            ws = wb[sheet_name]
            x_pts, z_pts = [], []
            first = True
            for row in ws.iter_rows(values_only=True):
                if first:
                    first = False
                    if row[0] is not None and not isinstance(row[0],(int,float)):
                        continue
                if (len(row)>=2 and isinstance(row[0],(int,float))
                        and isinstance(row[1],(int,float))):
                    x_pts.append(float(row[0]))
                    z_pts.append(float(row[1]))
            if len(x_pts) >= 2:
                secs.append({
                    "chainage_label": str(sheet_name).strip(),
                    "x": x_pts, "z": z_pts,
                    "river_name": river, "reach_name": "",
                })
        wb.close()
        if not secs:
            xs_xs_title.configure(text="No XS found", text_color=RED)
            return
        _xs_nav["secs"] = secs
        _xs_nav["idx"]  = 0
        xs_xs_title.configure(
            text=f"📊 {os.path.basename(fp)}  —  {len(secs)} XS",
            text_color=BLUE)
        _xs_nav_show()
    except Exception as e:
        xs_xs_title.configure(text=f"Error: {e}", text_color=RED)

def _xs_nav_load_xl():
    fp = filedialog.askopenfilename(
        title="Select Excel file to browse cross sections",
        filetypes=(("Excel","*.xlsx *.xls *.xlsm"),("All","*.*")))
    if fp:
        _xs_nav_load_from_path(fp)



# Row 2: Navigation — Prev | chainage label | Next
xs_nav_row = ctk.CTkFrame(xs_txt_card, fg_color=CARD, corner_radius=0,
                           border_width=1, border_color=BORDER)
xs_nav_row.pack(fill="x", padx=0, pady=(0,0))

xs_nav_prev = ctk.CTkButton(xs_nav_row, text="◀ Prev",
    command=lambda: _xs_nav_step(-1),
    height=30, width=80, fg_color="transparent",
    border_width=0, text_color=BLUE,
    hover_color=NAV_SEL_BG, font=("Segoe UI",10,"bold"))
xs_nav_prev.pack(side="left", padx=4, pady=4)

xs_xs_title = ctk.CTkLabel(xs_nav_row,
    text="— no data —",
    font=("Segoe UI",10,"bold"), text_color=FG)
xs_xs_title.pack(side="left", fill="x", expand=True)

xs_nav_counter = ctk.CTkLabel(xs_nav_row, text="",
    font=("Segoe UI",9), text_color=FGMID, width=60)
xs_nav_counter.pack(side="right", padx=4)

xs_nav_next = ctk.CTkButton(xs_nav_row, text="Next ▶",
    command=lambda: _xs_nav_step(1),
    height=30, width=80, fg_color="transparent",
    border_width=0, text_color=BLUE,
    hover_color=NAV_SEL_BG, font=("Segoe UI",10,"bold"))
xs_nav_next.pack(side="right", padx=4, pady=4)

def _xs_nav_step(delta):
    secs = _xs_nav["secs"]
    if not secs: return
    _xs_nav["idx"] = (_xs_nav["idx"] + delta) % len(secs)
    _xs_nav_show()

def _xs_nav_show():
    secs = _xs_nav["secs"]
    if not secs: return
    idx = _xs_nav["idx"]
    sec = secs[idx]
    mks = xs_detect_markers(sec["x"], sec["z"],
                             sec.get("marker8_offset"),
                             sec.get("marker16_offset"))
    _xs_plot_section(sec["x"], sec["z"], mks,
        title=f"Ch {sec['chainage_label']}  ·  "
              f"{sec.get('river_name','')} {sec.get('reach_name','')}")
    xs_xs_title.configure(
        text=f"Ch {sec['chainage_label']}",
        text_color=BLUE)
    xs_nav_counter.configure(
        text=f"{idx+1} / {len(secs)}", text_color=FGMID)
    # Also sync XS list selection if populated
    try:
        for i in range(xs_list_lb.size()):
            if str(sec["chainage_label"]) in xs_list_lb.get(i):
                xs_list_lb.selection_clear(0, "end")
                xs_list_lb.selection_set(i)
                xs_list_lb.see(i)
                break
    except: pass

# Matplotlib figure for XS plot
xs_xs_fig  = Figure(figsize=(7, 3.8), dpi=100)
xs_xs_fig.patch.set_facecolor(CARD)
xs_xs_ax   = xs_xs_fig.add_subplot(111)
sax(xs_xs_ax)
xs_xs_ax.set_title("Browse Excel above or click XS list to preview",
                    fontsize=9, color=FGMID)
xs_xs_canvas = FigureCanvasTkAgg(xs_xs_fig, master=xs_txt_card)

xs_xs_tb_frame = ctk.CTkFrame(xs_txt_card, fg_color=CARD, corner_radius=0)
xs_xs_tb_frame.pack(fill="x", padx=8, pady=(2,0))
xs_xs_tb = NavigationToolbar2Tk(xs_xs_canvas, xs_xs_tb_frame, pack_toolbar=False)
xs_xs_tb.config(background=CARD)
for _ch in xs_xs_tb.winfo_children():
    try: _ch.config(background=CARD)
    except: pass
xs_xs_tb.pack(side="left")

xs_xs_canvas.get_tk_widget().pack(fill="both", expand=True, padx=8, pady=(0,4))
xs_xs_canvas.draw()

# Update _xs_preview_xs to also load into navigator when list is clicked
_orig_xs_preview = None  # forward ref patched below

# Stub xs_preview_box so engine code that writes to it doesn't crash
xs_preview_box = tk.Text(page_xs)   # hidden, never packed

def _xs_plot_section(x_pts, z_pts, markers, title="Cross Section"):
    """Plot a cross section with markers on the bottom panel."""
    xs_xs_ax.clear(); sax(xs_xs_ax)
    if not x_pts or not z_pts:
        xs_xs_canvas.draw(); return

    z_min = min(z_pts)
    xs_xs_ax.fill_between(x_pts, z_pts, z_min - 0.5,
                           color="#DBEAFE", alpha=0.6)
    xs_xs_ax.plot(x_pts, z_pts, color=BLUE, lw=2)

    # Marker symbols and labels
    marker_info = {
        1:  ("g^", "L Levee (#1)"),
        2:  ("rv", "Thalweg (#2)"),
        4:  ("b^", "R Levee (#4)"),
        8:  ("g>", "L Bank (#8)"),
        16: ("b<", "R Bank (#16)"),
    }
    plotted = set()
    for x, z, m in zip(x_pts, z_pts, markers):
        if m in marker_info:
            sym, lbl = marker_info[m]
            xs_xs_ax.plot(x, z, sym, ms=9,
                          label=lbl if m not in plotted else "_")
            plotted.add(m)

    xs_xs_ax.set_xlabel("Offset (m)", fontsize=8)
    xs_xs_ax.set_ylabel("RL (m)", fontsize=8)
    xs_xs_ax.set_title(title, fontsize=9)
    if plotted:
        xs_xs_ax.legend(facecolor=CARD, edgecolor=BORDER,
                         labelcolor=FG, fontsize=7,
                         loc="upper right")
    xs_xs_fig.tight_layout(pad=0.5)
    xs_xs_canvas.draw()


# ── DEM extraction engine + panel ──────────────────────────────────────
# ══════════════════════════════════════════════════════════════════════════════
#  DEM EXTRACTION ENGINE  —  clean rewrite
#  Workflow:
#    1. Load DEM (.tif or .asc)  +  centreline shapefile (.shp)
#    2. Generate XS lines perpendicular to centreline at given interval
#       Left→Right defined by looking downstream
#    3. Preview XS lines on a map (matplotlib)
#    4. Extract elevations from DEM along each XS line
#    5. Export MIKE 11 .txt + .xns11
# ══════════════════════════════════════════════════════════════════════════════

import numpy as np

# ── DEM helpers ───────────────────────────────────────────────────────────────
def _dem_open(dem_path):
    try:
        import rasterio
        import rasterio.env
        # Ensure PROJ env is set before opening (guards against late conflicts)
        _fix_proj_path()
        return rasterio.open(dem_path)
    except ImportError:
        raise RuntimeError("rasterio not installed.\nRun:  pip install rasterio")

def _dem_sample(ds, xy_list):
    """
    Sample DEM at list of (x,y) using bilinear interpolation.
    Matches Global Mapper's raster sampling behaviour.

    Key fixes vs nearest-neighbour:
    - Bilinear weighted average of 4 surrounding cells (smooth, consistent)
    - Robust nodata detection (handles float nodata like -9999, -32768 etc.)
    - Correct nodata threshold: 0.01% of value range not fixed ±1.0
    """
    import numpy as np
    nodata = ds.nodata
    inv    = ~ds.transform

    # Compute nodata threshold robustly
    # For integer DEMs nodata is exact; for float use a relative tolerance
    def _is_nodata(v):
        if nodata is None: return False
        if abs(nodata) > 1000:               # large sentinel like -9999
            return abs(v - nodata) < 0.5
        return abs(v - nodata) < 1e-3        # small nodata value

    result = []
    for (x, y) in xy_list:
        try:
            col_f, row_f = inv * (x, y)
            col0 = int(np.floor(col_f))
            row0 = int(np.floor(row_f))
            col1 = col0 + 1
            row1 = row0 + 1

            # Clamp to valid range
            col0c = max(0, min(col0, ds.width  - 1))
            row0c = max(0, min(row0, ds.height - 1))
            col1c = max(0, min(col1, ds.width  - 1))
            row1c = max(0, min(row1, ds.height - 1))

            # Read 2×2 window (may collapse to 1×1 at edges)
            win = ((row0c, row1c + 1), (col0c, col1c + 1))
            patch = ds.read(1, window=win).astype(np.float64)

            # Pad to 2×2 if at boundary
            if patch.shape != (2, 2):
                padded = np.full((2, 2), np.nan)
                padded[:patch.shape[0], :patch.shape[1]] = patch
                patch = padded

            # Replace nodata with NaN
            for ri in range(2):
                for ci in range(2):
                    if _is_nodata(patch[ri, ci]):
                        patch[ri, ci] = np.nan

            if np.all(np.isnan(patch)):
                result.append(None)
                continue

            # Bilinear weights — fractional distance within the cell
            dc = col_f - col0   # 0.0 → left edge, 1.0 → right edge
            dr = row_f - row0   # 0.0 → top edge,  1.0 → bottom edge

            z00, z01 = patch[0,0], patch[0,1]   # top-left,  top-right
            z10, z11 = patch[1,0], patch[1,1]   # bot-left,  bot-right

            if np.any(np.isnan([z00, z01, z10, z11])):
                # Partial nodata — weighted mean of valid cells only
                z = float(np.nanmean(patch))
            else:
                z = (z00*(1-dc)*(1-dr) +
                     z01*   dc *(1-dr) +
                     z10*(1-dc)*   dr  +
                     z11*   dc *   dr)

            result.append(round(float(z), 3))

        except Exception:
            result.append(None)

    return result

def _dem_sample_with_offset(ds, xy_list, z_offset=0.0):
    """Sample DEM and apply vertical datum offset."""
    raw = _dem_sample(ds, xy_list)
    if z_offset == 0.0:
        return raw
    return [round(z + z_offset, 3) if z is not None else None for z in raw]

# ── Centreline helpers ────────────────────────────────────────────────────────
def _cl_cum_dist(coords):
    """Cumulative distance array along centreline."""
    coords = np.array(coords)
    diffs  = np.diff(coords, axis=0)
    segs   = np.sqrt((diffs**2).sum(axis=1))
    return np.concatenate([[0], np.cumsum(segs)]), coords, diffs, segs

def _cl_point_at(dist, cum, coords, diffs, segs):
    """Interpolate position + tangent on centreline at given distance."""
    idx = int(np.searchsorted(cum, dist, side="right")) - 1
    idx = max(0, min(idx, len(coords) - 2))
    frac = (dist - cum[idx]) / max(segs[idx], 1e-9)
    cx = coords[idx][0] + frac * diffs[idx][0]
    cy = coords[idx][1] + frac * diffs[idx][1]
    tx = diffs[idx][0] / max(segs[idx], 1e-9)   # unit tangent (downstream)
    ty = diffs[idx][1] / max(segs[idx], 1e-9)
    return (cx, cy), (tx, ty)


# ── Bank detection from DEM ───────────────────────────────────────────────────
def detect_banks_slope(ds, xs, max_half_width, sample_spacing,
                        slope_threshold, buffer_m):
    """
    Walk outward from XS centre. Detect banks where slope >= threshold.
    Returns (left_offset, right_offset) from centre in metres, or (None,None).
    """
    n = max(int(max_half_width * 2 / max(sample_spacing, 0.5)) + 1, 20)
    t_vals = np.linspace(0, 1, n)
    samp_x = xs["x0_search"] + t_vals * (xs["x1_search"] - xs["x0_search"])
    samp_y = xs["y0_search"] + t_vals * (xs["y1_search"] - xs["y0_search"])
    z_raw  = _dem_sample(ds, list(zip(samp_x.tolist(), samp_y.tolist())))

    total_len = max_half_width * 2
    offsets   = (t_vals * total_len - max_half_width).tolist()
    valid     = [(off, z) for off, z in zip(offsets, z_raw) if z is not None]
    if len(valid) < 4:
        return None, None

    offs   = np.array([v[0] for v in valid])
    zs     = np.array([v[1] for v in valid])
    dx     = np.diff(offs); dx[dx==0] = 1e-9
    slopes = np.abs(np.diff(zs) / dx)

    centre_idx = int(np.argmin(np.abs(offs[:-1])))   # in slope array

    left_bank = -max_half_width
    for i in range(centre_idx, -1, -1):
        if slopes[i] >= slope_threshold:
            left_bank = offs[i] - buffer_m
            break

    right_bank = max_half_width
    for i in range(centre_idx, len(slopes)):
        if slopes[i] >= slope_threshold:
            right_bank = offs[i+1] + buffer_m
            break

    return left_bank, right_bank


def generate_xs_lines_adaptive(centreline_coords, xs_interval,
                                max_half_width, sample_spacing,
                                slope_threshold, buffer_m,
                                fallback_half_width,
                                start_chainage=0.0,
                                dem_ds=None):
    """
    Generate XS lines with per-XS adaptive width based on slope bank detection.
    Green on map = bank detected. Orange = fallback width used.
    """
    cum, coords, diffs, segs = _cl_cum_dist(centreline_coords)
    total = cum[-1]
    xs_list = []
    dist = start_chainage
    while dist <= total + 1e-6:
        (cx, cy), (tx, ty) = _cl_point_at(dist, cum, coords, diffs, segs)
        px, py = -ty, tx

        xs_entry = {
            "chainage": dist, "cx": cx, "cy": cy,
            "px": px, "py": py,
            "x0_search": cx + px * max_half_width,
            "y0_search": cy + py * max_half_width,
            "x1_search": cx - px * max_half_width,
            "y1_search": cy - py * max_half_width,
        }

        left_off = right_off = None
        if dem_ds is not None:
            try:
                left_off, right_off = detect_banks_slope(
                    dem_ds, xs_entry, max_half_width,
                    sample_spacing, slope_threshold, buffer_m)
            except: pass

        half_l = min(abs(left_off)  if left_off  is not None else fallback_half_width, max_half_width)
        half_r = min(abs(right_off) if right_off is not None else fallback_half_width, max_half_width)

        xs_entry["x0"] = cx + px * half_l
        xs_entry["y0"] = cy + py * half_l
        xs_entry["x1"] = cx - px * half_r
        xs_entry["y1"] = cy - py * half_r
        xs_entry["xs_length"]      = half_l + half_r
        xs_entry["bank_detected"]  = (left_off is not None and right_off is not None)
        # Store raw bank offsets WITHOUT buffer — these become markers 4 & 5
        # left_off is negative (left side), right_off is positive (right side)
        # Offset within the XS = distance from left endpoint (x0)
        # left bank edge offset from x0  = half_l - buffer_m (or half_l if no detection)
        # right bank edge offset from x0 = half_l + right_bank_raw
        if left_off is not None:
            # left_off already includes buffer (left_off = offs[i] - buffer_m)
            # raw bank = left_off + buffer_m
            raw_left  = abs(left_off) - buffer_m   # distance from centre to raw bank
            xs_entry["marker8_offset"] = half_l - raw_left   # offset from left endpoint
        else:
            xs_entry["marker8_offset"] = None
        if right_off is not None:
            raw_right = right_off - buffer_m        # distance from centre to raw bank
            xs_entry["marker16_offset"] = half_l + raw_right  # offset from left endpoint
        else:
            xs_entry["marker16_offset"] = None
        xs_list.append(xs_entry)
        dist += xs_interval

    return xs_list

# ── XS generation ─────────────────────────────────────────────────────────────
def generate_xs_lines(centreline_coords, xs_length, xs_interval,
                       start_chainage=0.0):
    """
    Generate XS lines perpendicular to centreline.
    Left/right defined looking downstream (left = left bank when facing ds).
    Returns list of dicts:
      {chainage, x0,y0 (left bank), x1,y1 (right bank), cx,cy (centre)}
    """
    cum, coords, diffs, segs = _cl_cum_dist(centreline_coords)
    total = cum[-1]
    half  = xs_length / 2.0
    xs_list = []

    dist = start_chainage
    while dist <= total + 1e-6:
        (cx, cy), (tx, ty) = _cl_point_at(dist, cum, coords, diffs, segs)
        # Perpendicular — LEFT bank: rotate tangent +90° (looking downstream)
        # downstream tangent (tx, ty) → left perp = (-ty, tx)
        px, py = -ty, tx   # points to left bank

        x0 = cx + px * half   # left bank end
        y0 = cy + py * half
        x1 = cx - px * half   # right bank end
        y1 = cy - py * half

        xs_list.append({
            "chainage": dist,
            "x0": x0, "y0": y0,   # left bank
            "x1": x1, "y1": y1,   # right bank
            "cx": cx, "cy": cy,
        })
        dist += xs_interval

    return xs_list

# ── DEM extraction ────────────────────────────────────────────────────────────
def extract_xs_from_dem(dem_path, xs_lines, xs_length, pt_spacing,
                         river_name="RIVER", reach_name="REACH"):
    """
    For each XS line (left→right, looking downstream):
      - sample DEM at pt_spacing intervals
      - build offset (distance from left bank) and elevation arrays
    Returns list of {chainage_label, x (offsets), z (elevations)}.
    """
    ds = _dem_open(dem_path)
    n_pts = max(int(xs_length / pt_spacing) + 1, 10)
    sections = []

    for xs in xs_lines:
        # Sample from left bank (x0,y0) → right bank (x1,y1)
        t_vals  = np.linspace(0, 1, n_pts)
        sample_x = xs["x0"] + t_vals * (xs["x1"] - xs["x0"])
        sample_y = xs["y0"] + t_vals * (xs["y1"] - xs["y0"])
        xy_list  = list(zip(sample_x.tolist(), sample_y.tolist()))
        z_vals   = _dem_sample(ds, xy_list)

        # Offsets = distance from left bank
        offsets = (t_vals * xs_length).tolist()

        # Filter nodata
        valid_off, valid_z = [], []
        for off, z in zip(offsets, z_vals):
            if z is not None:
                valid_off.append(round(off, 3))
                valid_z.append(round(z, 3))

        if len(valid_off) >= 2:
            sections.append({
                "chainage_label": f"{xs['chainage']:.0f}",
                "x": valid_off,
                "z": valid_z,
                "river_name": river_name,
                "reach_name":  reach_name,
            })

    ds.close()
    return sections

# ══════════════════════════════════════════════════════════════════════════════
#  DEM PANEL STATE
# ══════════════════════════════════════════════════════════════════════════════
DEFAULT_XS_PARAMS = {
    "half_width":   300.0,
    "pt_spacing":   5.0,
    "xs_interval":  1000.0,
    "start_ch":     0.0,
    "z_offset":     0.0,
    "use_bank":     True,
    "slope_thresh": 0.15,
    "buffer_m":     20.0,
}

dem_state = {
    "dem_path":    "",
    "cl_coords":   [],
    "xs_length":   300.0,
    "pt_spacing":  5.0,
    "xs_interval": 1000.0,
    "start_ch":    0.0,
    "river_name":  "",
    "reach_name":  "",
    "cl_shp_path": "",      # original shapefile path for CRS read
    "cl_rivers":   [],      # list of {coords, name} — one per river feature
    "xs_lines":    [],      # generated XS geometry
    "sections":    [],      # extracted elevation data
    "out_dir":     "",      # output folder for DEM extraction
    "z_offset":    0.0,     # vertical datum correction (m)
    # Bank detection
    "use_bank_detect": True,
    "slope_thresh":    0.15,   # m/m — bank slope threshold
    "buffer_m":        20.0,   # metres beyond detected bank
    "max_half_width":  300.0,  # max search half-width (fallback)
    "search_spacing":  2.0,    # dense sample spacing for detection
}


def _dem_sync(*_):
    """Sync panel values into the currently selected river's xs_params and dem_state."""
    # River/Reach: override field → this river's own name → default
    river = _selected_river.get("entry")
    try:
        override_riv = dem_river_e.get().strip() if dem_river_e else ""
        override_rea = dem_reach_e.get().strip() if dem_reach_e else ""
    except:
        override_riv = override_rea = ""
    riv_name = river.get("name", "") if river else ""
    dem_state["river_name"] = override_riv or riv_name or "RIVER"
    dem_state["reach_name"] = override_rea or "REACH"
    try: dem_state["out_dir"] = dem_out_entry.get().strip()
    except: pass

    # Build params dict from current panel values
    params = {}
    try: params["half_width"]   = float(dem_length_e.get())
    except: params["half_width"] = DEFAULT_XS_PARAMS["half_width"]
    try: params["pt_spacing"]   = float(dem_ptspace_e.get())
    except: params["pt_spacing"] = DEFAULT_XS_PARAMS["pt_spacing"]
    try: params["xs_interval"]  = float(dem_interval_e.get())
    except: params["xs_interval"] = DEFAULT_XS_PARAMS["xs_interval"]
    try: params["start_ch"]     = float(dem_startch_e.get())
    except: params["start_ch"] = DEFAULT_XS_PARAMS["start_ch"]
    try: params["z_offset"]     = float(dem_zoffset_e.get())
    except: params["z_offset"] = DEFAULT_XS_PARAMS["z_offset"]
    try: params["slope_thresh"] = float(dem_slope_e.get())
    except: params["slope_thresh"] = DEFAULT_XS_PARAMS["slope_thresh"]
    try: params["buffer_m"]     = float(dem_buffer_e.get())
    except: params["buffer_m"] = DEFAULT_XS_PARAMS["buffer_m"]
    params["use_bank"] = dem_bank_var.get()

    # Also update dem_state fallbacks
    dem_state["max_half_width"]  = params["half_width"]
    dem_state["search_spacing"]  = params["pt_spacing"]
    dem_state["xs_interval"]     = params["xs_interval"]
    dem_state["start_ch"]        = params["start_ch"]
    dem_state["z_offset"]        = params["z_offset"]
    dem_state["slope_thresh"]    = params["slope_thresh"]
    dem_state["buffer_m"]        = params["buffer_m"]
    dem_state["use_bank_detect"] = params["use_bank"]

    # Save into ONLY the currently selected river - not every river in its
    # file, which is what silently made per-river settings impossible before.
    if river is not None:
        river["xs_params"] = params

    _dem_update_info()

def _dem_update_info():
    try:
        if dem_state.get("use_bank_detect", True):
            dem_info_lbl.configure(
                text=f"→ auto-width  slope>={dem_state.get('slope_thresh',0.15):.2f}  "
                     f"·  +{dem_state.get('buffer_m',20):.0f}m buffer  "
                     f"·  max ±{dem_state.get('max_half_width',300):.0f}m")
        else:
            hw = dem_state.get("max_half_width", 300)
            sp = dem_state.get("search_spacing", 2)
            n  = max(int(hw*2 / max(sp,0.1))+1, 2)
            dem_info_lbl.configure(
                text=f"→ fixed ±{hw:.0f}m  ·  {n} pts/XS  "
                     f"·  {dem_state.get('xs_interval',1000):.0f}m spacing")
    except: pass

# ── Browse helpers ────────────────────────────────────────────────────────────
# ── CRS helpers ──────────────────────────────────────────────────────────────
def _read_dem_crs(dem_path):
    """Return rasterio CRS object or None."""
    try:
        import rasterio
        _fix_proj_path()
        with rasterio.open(dem_path) as ds:
            return ds.crs
    except: return None

def _read_shp_crs(shp_path):
    """Return pyproj CRS from .prj file or None."""
    prj = shp_path.replace(".shp",".prj")
    if not os.path.exists(prj): return None
    try:
        import warnings
        _fix_proj_path()
        from pyproj import CRS
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            with open(prj) as f:
                return CRS.from_wkt(f.read())
    except: return None

def _crs_name(crs):
    """Short human-readable CRS name."""
    if crs is None: return "Unknown"
    try: return crs.name
    except: return str(crs)[:60]


# ── Browse functions ──────────────────────────────────────────────────────────
def _dem_browse_dem():
    fp = filedialog.askopenfilename(
        title="Select DEM file",
        filetypes=(("DEM","*.tif *.tiff *.asc"),("All","*.*")))
    if not fp: return
    dem_state["dem_path"] = fp
    crs = _read_dem_crs(fp)
    name = _crs_name(crs)
    dem_dem_lbl.configure(
        text=os.path.basename(fp), text_color=FG)
    try: dem_crs_lbl.configure(
        text=f"CRS: {name}",
        text_color=GREEN if crs else ORANGE)
    except: pass

# dem_rivers_table: list of {shp_path, name_override, rows_frame, rivers}
dem_rivers_table = []

def _dem_read_shp_rivers(fp, name_override=""):
    """
    Read all line features from a shapefile.
    Uses geopandas when available (handles all CRS and multi-part geometries).
    Falls back to pyshp if geopandas not installed.
    Returns list of {coords, name}.
    """
    try:
        import geopandas as gpd
        gdf = gpd.read_file(fp)
        rivers = []
        name_col = next((c for c in ["name","river","reach","riv_name",
                                      "rivername","RIVER","NAME","Id"]
                         if c in gdf.columns), None)
        for i, row in gdf.iterrows():
            geom = row.geometry
            if geom is None: continue
            parts = []
            if geom.geom_type == "MultiLineString":
                parts = list(geom.geoms)
            elif geom.geom_type == "LineString":
                parts = [geom]
            else:
                continue
            name_val = name_override.strip() or (
                str(row[name_col]).strip() if name_col else "")
            base_name = name_val or f"River_{len(rivers)+1}"
            # Each part = separate continuous line (NEVER merge parts)
            for j, part in enumerate(parts):
                coords_2d = [(float(x), float(y)) for x, y, *_ in part.coords]
                if len(coords_2d) < 2: continue
                # Use base name if single part, else suffix
                riv_name = base_name if len(parts) == 1 else f"{base_name}_p{j+1}"
                rivers.append({
                    "coords": coords_2d,
                    "name":   riv_name,
                })
        print(f"[SHP] geopandas read {os.path.basename(fp)}: {len(rivers)} river(s)")
        for r in rivers:
            x0,y0 = r["coords"][0]; xl,yl = r["coords"][-1]
            print(f"      {r['name']}: {len(r['coords'])} pts "
                  f"start=({x0:.1f},{y0:.1f}) end=({xl:.1f},{yl:.1f})")
        return rivers

    except ImportError:
        pass  # Fall through to pyshp

    # ── pyshp fallback ────────────────────────────────────────────────────────
    import shapefile as sf_lib
    sf_r   = sf_lib.Reader(fp)
    fields = [f[0].lower() for f in sf_r.fields[1:]]
    rivers = []
    for sr in sf_r.shapeRecords():
        shape = sr.shape
        pts   = shape.points
        if len(pts) < 2: continue
        rec = sr.record
        name_val = name_override.strip()
        if not name_val:
            for attr in ["name","river","reach","riv_name","rivername","id"]:
                if attr in fields:
                    name_val = str(rec[fields.index(attr)]).strip()
                    break
        base_name = name_val or f"River_{len(rivers)+1}"
        parts = list(getattr(shape, "parts", [0]))
        # Each part = separate continuous line segment (NEVER merge)
        part_ranges = parts + [len(pts)]
        for i, (s, e_) in enumerate(zip(part_ranges[:-1], part_ranges[1:])):
            part_pts = pts[s:e_]
            if len(part_pts) < 2: continue
            riv_name = base_name if len(parts) == 1 else f"{base_name}_p{i+1}"
            rivers.append({
                "coords": [(float(x), float(y)) for x,y in part_pts],
                "name":   riv_name,
            })
    print(f"[SHP] pyshp read {os.path.basename(fp)}: {len(rivers)} river(s)")
    return rivers


def _dem_refresh_cl_state():
    """Rebuild cl_rivers and cl_coords from dem_rivers_table.
    Each river already carries its OWN xs_params (set when added, edited
    via the river dropdown) - this used to stamp every river in a file with
    one shared, file-level xs_params dict, which meant a multi-river
    shapefile could never have a different interval/width per river. Now it
    just flattens the list, leaving each river's own params untouched."""
    all_rivers = []
    for entry in dem_rivers_table:
        for riv in entry["rivers"]:
            riv.setdefault("xs_params", copy.deepcopy(DEFAULT_XS_PARAMS))
        all_rivers.extend(entry["rivers"])
    dem_state["cl_rivers"] = all_rivers
    dem_state["cl_coords"] = [c for r in all_rivers for c in r["coords"]]
    # Use first shp for CRS reference
    if dem_rivers_table:
        dem_state["cl_shp_path"] = dem_rivers_table[0]["shp_path"]
    total = sum(len(r["coords"]) for r in all_rivers)
    cl_summary_lbl.configure(
        text=f"{len(all_rivers)} river(s) loaded  ·  {total} pts total",
        text_color=GREEN if all_rivers else FGMID)
    print(f"[CL] Total rivers: {len(all_rivers)}")
    for r in all_rivers:
        print(f"     {r['name']}  ({len(r['coords'])} pts)")

def _dem_add_river():
    """Browse a shapefile and add its rivers to the table."""
    fp = filedialog.askopenfilename(
        title="Select river centreline shapefile (.shp)",
        filetypes=(("Shapefile","*.shp"),("All","*.*")))
    if not fp: return
    try:
        rivers = _dem_read_shp_rivers(fp)
        if not rivers:
            cl_summary_lbl.configure(
                text="⚠️  No line features in that shapefile", text_color=RED)
            return
        _dem_add_river_row(fp, rivers)
        _dem_refresh_cl_state()
        # Show CRS of first loaded shapefile
        crs  = _read_shp_crs(dem_rivers_table[0]["shp_path"])
        name = _crs_name(crs)
        cl_crs_lbl.configure(
            text=f"CRS: {name}",
            text_color=GREEN if crs else ORANGE)
    except ImportError:
        cl_summary_lbl.configure(
            text="⚠️  pyshp not installed — pip install pyshp", text_color=RED)
    except Exception as e:
        cl_summary_lbl.configure(text=f"Error: {e}", text_color=RED)

# Currently selected river entry
_selected_river = {"entry": None}

def _dem_select_river(river):
    """Select one river (from possibly-many in a shapefile) and load its
    own XS params + name override into the panel."""
    _selected_river["entry"] = river

    # Highlight the file row that owns the selected river, dim the rest
    for e in dem_rivers_table:
        try:
            owns_it = river in e.get("rivers", [])
            e["frame"].configure(fg_color=NAV_SEL_BG if owns_it else DARK)
        except: pass
        if e.get("river_var") is not None and river in e.get("rivers", []):
            try: e["river_var"].set(river["name"])
            except: pass

    # Load params into panel widgets
    p = river.get("xs_params", {})
    xs_params_title.configure(
        text=f"③ XS PARAMETERS  —  {river['name']}",
        text_color=BLUE)

    def _set(widget, val):
        try:
            widget.delete(0, "end")
            widget.insert(0, str(val))
        except: pass

    # Load this river's own name override
    _set(dem_river_e, river.get("name_override",""))
    _set(dem_reach_e, river.get("name_override_reach",""))

    _set(dem_length_e,   p.get("half_width",   300))
    _set(dem_ptspace_e,  p.get("pt_spacing",   5))
    _set(dem_interval_e, p.get("xs_interval",  1000))
    _set(dem_startch_e,  p.get("start_ch",     0))
    _set(dem_zoffset_e,  p.get("z_offset",     0))
    _set(dem_slope_e,    p.get("slope_thresh",  0.15))
    _set(dem_buffer_e,   p.get("buffer_m",     20))
    dem_bank_var.set(p.get("use_bank", True))
    _toggle_bank_params()

def _dem_save_selected_params():
    """Save current panel values (including the name override) into
    whichever single river is currently selected - not the whole file,
    so different rivers in the same shapefile keep independent settings."""
    river = _selected_river.get("entry")
    if not river: return
    try:
        river["name_override"] = dem_river_e.get().strip()
        river["name_override_reach"] = dem_reach_e.get().strip()
    except: pass
    try:
        river["xs_params"] = {
            "half_width":   float(dem_length_e.get()),
            "pt_spacing":   float(dem_ptspace_e.get()),
            "xs_interval":  float(dem_interval_e.get()),
            "start_ch":     float(dem_startch_e.get()),
            "z_offset":     float(dem_zoffset_e.get()),
            "use_bank":     dem_bank_var.get(),
            "slope_thresh": float(dem_slope_e.get()),
            "buffer_m":     float(dem_buffer_e.get()),
        }
    except: pass

def _dem_add_river_row(fp, rivers):
    """Add a file row. If the shapefile contains more than one river, a
    dropdown appears letting you pick which one to configure - each river
    gets its own independent xs_params (interval, width, etc.) and its own
    name override, so a multi-river shapefile can have different settings
    per river instead of one shared setting for the whole file."""
    for riv in rivers:
        riv.setdefault("xs_params", copy.deepcopy(DEFAULT_XS_PARAMS))
        riv.setdefault("name_override", "")

    entry = {
        "shp_path":  fp,
        "rivers":    rivers,
        "frame":     None,
    }

    row_frame = tk.Frame(dem_river_scroll, bg=DARK)
    row_frame.pack(fill="x", padx=4, pady=2, ipadx=2, ipady=2)
    entry["frame"] = row_frame

    top_row = tk.Frame(row_frame, bg=DARK)
    top_row.pack(fill="x")

    # Remove button
    def _remove():
        if _selected_river.get("entry") in rivers:
            _selected_river["entry"] = None
            xs_params_title.configure(
                text="③ XS PARAMETERS  —  select a river above",
                text_color=FGMID)
        row_frame.destroy()
        try: dem_rivers_table.remove(entry)
        except: pass
        _dem_refresh_cl_state()

    ctk.CTkButton(top_row, text="✕", width=28, height=28,
                  fg_color=RED, hover_color="#991B1B", text_color="white",
                  font=("Segoe UI",11,"bold"),
                  command=_remove).pack(side="right", padx=(2,4), pady=3)

    # River count badge
    ctk.CTkLabel(top_row,
        text=f"{len(rivers)} riv",
        font=("Segoe UI",8), text_color=BLUE,
        fg_color=NAV_SEL_BG, corner_radius=8,
        width=36).pack(side="right", padx=(0,2))

    # File label
    file_label_text = f"📄 {os.path.basename(fp)}"
    if len(rivers) == 1:
        # Single river in this file - clicking the file selects it directly,
        # same as before.
        file_btn = ctk.CTkButton(top_row,
            text=file_label_text,
            font=("Consolas",9), text_color=FG,
            fg_color="transparent", hover_color=NAV_SEL_BG,
            anchor="w", border_width=0,
            command=lambda r=rivers[0]: [_dem_save_selected_params(), _dem_select_river(r)])
        file_btn.pack(side="left", padx=4, pady=2, fill="x", expand=True)
    else:
        # Multiple rivers in this file - show the filename as a plain label,
        # plus a dropdown to pick which river's parameters to edit.
        ctk.CTkLabel(top_row, text=file_label_text,
            font=("Consolas",9), text_color=FG,
            anchor="w").pack(side="left", padx=4, pady=2, fill="x", expand=True)

        river_row = tk.Frame(row_frame, bg=DARK)
        river_row.pack(fill="x", padx=(20,4), pady=(0,4))
        ctk.CTkLabel(river_row, text="River:", font=("Segoe UI",8),
                     text_color=FGMID).pack(side="left", padx=(0,4))
        river_names = [r["name"] for r in rivers]
        river_var = ctk.StringVar(value=river_names[0])

        def _on_river_pick(choice, riv_list=rivers, names=river_names):
            _dem_save_selected_params()
            riv = riv_list[names.index(choice)]
            _dem_select_river(riv)

        river_menu = ctk.CTkOptionMenu(river_row, variable=river_var,
            values=river_names, command=_on_river_pick,
            fg_color=DARK, button_color=BORDER, button_hover_color=FGMID,
            text_color=FG, width=180, height=24, font=("Segoe UI",9))
        river_menu.pack(side="left", fill="x", expand=True)
        entry["river_menu"] = river_menu
        entry["river_var"] = river_var

    dem_rivers_table.append(entry)
    # Auto-select first river of the first file added
    if len(dem_rivers_table) == 1:
        _dem_select_river(rivers[0])

# Stub for backward compat (used by reproject)
def _dem_browse_cl():
    _dem_add_river()

# cl_crs_lbl is created in UI below — forward declare
cl_crs_lbl = None

# ── Step 1: Generate + preview XS lines ──────────────────────────────────────
def _save_xs_shapefile(xs_lines):
    """
    Save generated XS lines as a shapefile for verification in QGIS/ArcGIS.
    Attributes: chainage, river_name, xs_length, bank_detected
    Output: <out_dir>/XS_Lines.shp
    """
    out_dir = dem_state.get("out_dir","").strip()
    if not out_dir or not os.path.isdir(out_dir):
        # No folder set — prompt user to set one
        app.after(0, lambda: dem_status.configure(
            text="XS Lines shapefile NOT saved — set Output Folder first.",
            text_color=ORANGE))
        print("[XS SHP] No output folder set — set ⑤ OUTPUT FOLDER first")
        return
    try:
        import shapefile as sf_lib
        out_shp = os.path.join(out_dir, "XS_Lines.shp")
        w = sf_lib.Writer(out_shp)
        w.field("CHAINAGE",   "N", decimal=1)
        w.field("RIVER",      "C", size=60)
        w.field("XS_LENGTH",  "N", decimal=1)
        w.field("BANK_DET",   "C", size=5)   # YES/NO
        for xs in xs_lines:
            # Polyline: left bank → right bank
            w.line([[[xs["x0"], xs["y0"]], [xs["x1"], xs["y1"]]]])
            w.record(
                round(xs.get("chainage",0), 1),
                xs.get("river_name",""),
                round(xs.get("xs_length", 0), 1),
                "YES" if xs.get("bank_detected") else "NO",
            )
        w.close()
        # Write minimal .prj if DEM has a CRS
        crs = _read_dem_crs(dem_state["dem_path"])
        if crs:
            prj_path = out_shp.replace(".shp",".prj")
            try:
                from pyproj import CRS as _ProjCRS
                crs_obj = _ProjCRS(crs)
                try:
                    wkt = crs_obj.to_wkt(version="WKT1_ESRI")
                except:
                    wkt = crs_obj.to_wkt()
                with open(prj_path,"w") as pf:
                    pf.write(wkt)
            except: pass
        print(f"[XS SHP] Saved {len(xs_lines)} XS lines → {out_shp}")
        app.after(0, lambda p=out_shp: dem_status.configure(
            text=f"✅ {len(xs_lines)} XS lines generated\n"
                 f"📐 XS_Lines.shp saved → {os.path.dirname(p)}\n"
                 f"Open in QGIS/ArcGIS to verify before extracting.",
            text_color=GREEN))
    except Exception as e:
        print(f"[XS SHP] Error saving shapefile: {e}")
        app.after(0, lambda: dem_status.configure(
            text=f"XS lines generated but SHP save failed: {e}",
            text_color=ORANGE))

def _dem_preview_xs():
    _dem_save_selected_params()   # save current panel values before generating
    _dem_sync()
    if not dem_state.get("cl_rivers") and not dem_state["cl_coords"]:
        dem_status.configure(text="Add at least one centreline shapefile first.", text_color=RED)
        return
    if not dem_state["dem_path"]:
        dem_status.configure(text="Load DEM file first.", text_color=RED)
        return

    # ── Basic sanity check on coordinates ────────────────────────────────────
    coords = dem_state["cl_coords"]
    x0, y0 = coords[0]

    # Warn if coords look like degrees (not metres)
    if abs(x0) < 360 and abs(y0) < 90:
        dem_status.configure(
            text=f"Warning: coords look like lat/lon ({x0:.4f}, {y0:.4f}).\n"
                 "Ensure shapefile is reprojected to match DEM CRS.",
            text_color=ORANGE)
        # Don't block — user may know what they're doing

    import math
    total_len = sum(
        math.sqrt((coords[i+1][0]-coords[i][0])**2 +
                  (coords[i+1][1]-coords[i][1])**2)
        for i in range(len(coords)-1))
    print(f"[DEM] Centreline: {len(coords)} pts, total length={total_len:.0f}m")
    print(f"[DEM] First coord: ({x0:.1f}, {y0:.1f})")

    try:
        use_bank   = dem_state.get("use_bank_detect", True)
        rivers     = dem_state.get("cl_rivers", [])
        # Fallback: treat whole cl_coords as single unnamed river
        if not rivers:
            rivers = [{"coords": coords, "name": dem_state.get("river_name","RIVER")}]

        all_xs_lines = []
        ds_tmp = _dem_open(dem_state["dem_path"]) if use_bank else None

        for riv in rivers:
            riv_coords = riv["coords"]
            if use_bank:
                dem_status.configure(
                    text=f"Detecting banks — {riv['name']}...", text_color=ORANGE)
                # Use per-river xs_params
                p = riv.get("xs_params", DEFAULT_XS_PARAMS)
                xs_lines_riv = generate_xs_lines_adaptive(
                    riv_coords,
                    xs_interval         = p["xs_interval"],
                    max_half_width      = p["half_width"],
                    sample_spacing      = p["pt_spacing"],
                    slope_threshold     = p["slope_thresh"],
                    buffer_m            = p["buffer_m"],
                    fallback_half_width = p["half_width"],
                    start_chainage      = p["start_ch"],
                    dem_ds              = ds_tmp,
                )
            else:
                p = riv.get("xs_params", DEFAULT_XS_PARAMS)
                xs_lines_riv = generate_xs_lines(
                    riv_coords,
                    p["half_width"] * 2,
                    p["xs_interval"],
                    p["start_ch"],
                )
            # Tag each XS with river name
            # Priority: ③ panel override (if this river is selected) →
            # saved per-river override → shapefile/generated name → "RIVER"
            override_name = riv.get("name_override", "")
            if riv is _selected_river.get("entry"):
                try:
                    live = dem_river_e.get().strip()
                    if live:
                        override_name = live
                except: pass
            riv_display_name = override_name or riv["name"] or "RIVER"
            for xs in xs_lines_riv:
                xs["river_name"] = riv_display_name
                xs["xs_params"]  = riv.get("xs_params", DEFAULT_XS_PARAMS)
                xs["z_offset"]   = riv.get("xs_params", DEFAULT_XS_PARAMS).get("z_offset", 0.0)
            all_xs_lines.extend(xs_lines_riv)

        if ds_tmp: ds_tmp.close()

        detected = sum(1 for x in all_xs_lines if x.get("bank_detected"))
        total_xs = len(all_xs_lines)
        # Per-river summary
        riv_summary = "  |  ".join(
            f"{r['name']}: "
            f"{sum(1 for x in all_xs_lines if x.get('river_name')==r['name'])} XS "
            f"@ {r.get('xs_params', DEFAULT_XS_PARAMS).get('xs_interval',1000):.0f}m"
            for r in rivers)
        dem_status.configure(
            text=f"✅ {total_xs} XS  |  {len(rivers)} river(s)\n{riv_summary}",
            text_color=GREEN)

        dem_state["xs_lines"] = all_xs_lines

        # Save XS lines as shapefile
        _save_xs_shapefile(all_xs_lines)

        _draw_dem_map(all_xs_lines)
    except Exception as e:
        dem_status.configure(text=f"Error: {e}", text_color=RED)
        traceback.print_exc()

def _draw_dem_map(xs_lines):
    """Draw DEM raster + centreline + generated XS lines on the map axes."""
    xs_graph_ax.clear(); sax(xs_graph_ax)

    # ── Draw DEM raster ───────────────────────────────────────────────────────
    dem_path = dem_state.get("dem_path","")
    if dem_path and os.path.exists(dem_path):
        try:
            import rasterio
            from rasterio.plot import show as rio_show
            with rasterio.open(dem_path) as ds:
                # Downsample for display (max 512×512)
                h, w = ds.height, ds.width
                scale = max(1, max(h,w)//512)
                data  = ds.read(1,
                    out_shape=(1, h//scale, w//scale),
                    resampling=rasterio.enums.Resampling.average
                ).squeeze()
                # Mask nodata
                if ds.nodata is not None:
                    data = np.where(
                        np.abs(data - ds.nodata) < 1.0, np.nan, data)
                # Compute extent in map coords
                left, bottom, right, top = ds.bounds
                # Downsample transform extent matches original bounds
                xs_graph_ax.imshow(
                    data,
                    extent=[left, right, bottom, top],
                    cmap="terrain",
                    origin="upper",
                    alpha=0.75,
                    zorder=1,
                    aspect="auto",
                )
                # Colorbar
                import matplotlib.cm as cm_
                import matplotlib.colors as mcolors
                vmin = np.nanmin(data); vmax = np.nanmax(data)
                sm = plt.cm.ScalarMappable(
                    cmap="terrain",
                    norm=mcolors.Normalize(vmin=vmin, vmax=vmax))
                sm.set_array([])
                try:
                    # Remove existing colorbars before adding new one
                    for ax_ in xs_fig.axes[1:]:
                        ax_.remove()
                    xs_fig.colorbar(sm, ax=xs_graph_ax,
                                    label="Elevation (m)", shrink=0.6,
                                    pad=0.01)
                except Exception:
                    pass
        except Exception as e:
            xs_graph_ax.set_title(f"DEM load warning: {e}", fontsize=8)

    # ── Draw centreline — each river feature as separate line ────────────────
    rivers = dem_state.get("cl_rivers", [])
    if not rivers and dem_state["cl_coords"]:
        # fallback: single feature
        rivers = [{"coords": dem_state["cl_coords"], "name": ""}]
    for i, riv in enumerate(rivers):
        cl = np.array(riv["coords"])
        if len(cl) < 2: continue
        xs_graph_ax.plot(cl[:,0], cl[:,1],
                         color="#1D4ED8", lw=2.0,
                         label="Centreline" if i == 0 else "_",
                         zorder=3)
        # Upstream marker on first feature, downstream on last
        if i == 0:
            xs_graph_ax.plot(cl[0,0], cl[0,1], "g^", ms=10,
                             label="Upstream", zorder=4)
        if i == len(rivers) - 1:
            xs_graph_ax.plot(cl[-1,0], cl[-1,1], "rv", ms=10,
                             label="Downstream", zorder=4)

    # ── Draw XS lines (green=bank detected, orange=fallback) ────────────────
    detected_lbl = fallback_lbl = False
    for i, xs in enumerate(xs_lines):
        bank_det = xs.get("bank_detected", False)
        color = "#16A34A" if bank_det else "#F97316"
        if bank_det and not detected_lbl:
            lbl = "Bank detected"; detected_lbl = True
        elif not bank_det and not fallback_lbl:
            lbl = "Fallback width"; fallback_lbl = True
        else:
            lbl = "_"
        xs_graph_ax.plot([xs["x0"], xs["x1"]],
                          [xs["y0"], xs["y1"]],
                          color=color, lw=1.2,
                          alpha=0.85, label=lbl, zorder=5)
        xs_graph_ax.plot(xs["x0"], xs["y0"],
                          "o", color="#1D4ED8", ms=3, zorder=6,
                          label="Left bank" if i == 0 else "_")
        nth = max(1, len(xs_lines)//10)
        if i % nth == 0:
            xs_graph_ax.annotate(
                f"{xs['chainage']:.0f}",
                (xs["cx"], xs["cy"]),
                fontsize=7, color="#1E293B",
                fontweight="bold",
                ha="center", va="bottom", zorder=7,
                bbox=dict(boxstyle="round,pad=0.1",
                          fc="white", ec="none", alpha=0.6))

    xs_graph_ax.set_xlabel("Easting (m)")
    xs_graph_ax.set_ylabel("Northing (m)")
    xs_graph_ax.set_title(
        f"Map Preview  —  {len(xs_lines)} XS  ·  "
        f"DEM: {os.path.basename(dem_path) if dem_path else 'not loaded'}",
        fontsize=10)
    xs_graph_ax.legend(facecolor="white", edgecolor="#D3D1C7",
                       labelcolor="#1C1C1A", fontsize=8,
                       loc="upper right")
    xs_graph_ax.set_aspect("equal", adjustable="datalim")
    xs_graph_canvas.draw()

# ── Step 2: Extract from DEM ──────────────────────────────────────────────────
def _dem_save_excel(secs, out_dir):
    """
    Save DEM-extracted cross sections to Excel — ONE FILE PER RIVER.
    Groups sections by river_name, writes each group to its own .xlsx file.
    Each sheet = one chainage. Column A = Distance, Column B = RL.
    Returns list of (river_name, filepath) tuples.
    """
    from collections import defaultdict
    from openpyxl.chart import ScatterChart, Reference, Series

    # Group sections by river name
    groups = defaultdict(list)
    for sec in secs:
        river = sec.get("river_name", "RIVER") or "RIVER"
        groups[river].append(sec)

    saved = []
    for river_name, river_secs in groups.items():
        # Safe filename from river name
        safe = "".join(c if c.isalnum() or c in "._- " else "_"
                       for c in river_name).strip()
        out_xl = os.path.join(out_dir, f"{safe}_CrossSections.xlsx")
        try:
            wb = openpyxl.Workbook()
            if "Sheet" in wb.sheetnames:
                del wb["Sheet"]

            for sec in river_secs:
                ch_lbl = str(sec["chainage_label"])[:31]
                for ch in ["\\", "/", "?", "*", "[", "]", ":"]:
                    ch_lbl = ch_lbl.replace(ch, "_")
                ws = wb.create_sheet(ch_lbl)
                ws["A1"] = "Distance (m)"
                ws["B1"] = "Reduced Level (m)"
                for i, (x, z) in enumerate(zip(sec["x"], sec["z"]), start=2):
                    ws.cell(row=i, column=1, value=round(x, 3))
                    ws.cell(row=i, column=2, value=round(z, 3))
                # Chart
                try:
                    n = len(sec["x"])
                    chart = ScatterChart()
                    chart.title = f"Ch {ch_lbl}"
                    chart.style = 10
                    chart.x_axis.title = "Distance (m)"
                    chart.y_axis.title = "RL (m)"
                    chart.legend = None
                    x_ref = Reference(ws, min_col=1, min_row=2, max_row=n+1)
                    y_ref = Reference(ws, min_col=2, min_row=2, max_row=n+1)
                    s = Series(y_ref, x_ref)
                    s.graphicalProperties.line.solidFill = "2563EB"
                    chart.series.append(s)
                    chart.width = 16; chart.height = 10
                    ws.add_chart(chart, "D1")
                except: pass

            wb.save(out_xl)
            saved.append((river_name, out_xl))
            print(f"[DEM] Excel saved → {out_xl}  "
                  f"({len(river_secs)} XS, river: {river_name})")
        except Exception as e:
            print(f"[DEM] Excel save error ({river_name}): {e}")

    return saved

def _dem_extract():
    _dem_sync()
    if not dem_state["dem_path"]:
        dem_status.configure(text="Select DEM file first.", text_color=RED)
        return
    if not dem_state["xs_lines"]:
        dem_status.configure(
            text="Click 'Generate XS Lines' first.", text_color=RED)
        return
    out_dir = dem_state.get("out_dir","").strip()
    if not out_dir or not os.path.isdir(out_dir):
        dem_status.configure(
            text="Set output folder in the DEM panel.", text_color=RED)
        return

    dem_status.configure(text="EXTRACTING...", text_color=ORANGE)
    dem_prog.set(0)

    def _run():
        try:
            total = len(dem_state["xs_lines"])

            def _prog_cb(i):
                app.after(0, lambda v=i/total: dem_prog.set(v))
                app.after(0, lambda i=i: dem_status.configure(
                    text=f"Extracting XS {i+1}/{total}...",
                    text_color=ORANGE))

            # Extract in chunks to update progress
            secs = []
            ds = _dem_open(dem_state["dem_path"])
            n_pts = max(int(dem_state["xs_length"] /
                            max(dem_state["pt_spacing"], 0.1)) + 1, 10)

            for i, xs in enumerate(dem_state["xs_lines"]):
                _prog_cb(i)
                _p       = xs.get("xs_params", DEFAULT_XS_PARAMS)
                xs_len   = xs.get("xs_length", _p["half_width"]*2)
                n_pts    = max(int(xs_len / max(_p["pt_spacing"], 0.1)) + 1, 10)
                t_vals   = np.linspace(0, 1, n_pts)
                samp_x   = xs["x0"] + t_vals * (xs["x1"] - xs["x0"])
                samp_y   = xs["y0"] + t_vals * (xs["y1"] - xs["y0"])
                xy_list  = list(zip(samp_x.tolist(), samp_y.tolist()))
                z_offset = xs.get("z_offset", dem_state.get("z_offset", 0.0))
                z_vals   = _dem_sample_with_offset(ds, xy_list, z_offset)
                xs_len   = xs.get("xs_length", dem_state["max_half_width"]*2)
                offsets  = (t_vals * xs_len).tolist()

                valid_off, valid_z = [], []
                for off, z in zip(offsets, z_vals):
                    if z is not None:
                        valid_off.append(round(off, 3))
                        valid_z.append(round(z, 3))

                if len(valid_off) >= 2:
                    secs.append({
                        "chainage_label":  f"{xs['chainage']:.0f}",
                        "x": valid_off,
                        "z": valid_z,
                        "river_name":      xs.get("river_name") or dem_state["river_name"] or "RIVER",
                        "reach_name":      dem_state["reach_name"] or "REACH",
                        "marker8_offset":  xs.get("marker8_offset"),
                        "marker16_offset":  xs.get("marker16_offset"),
                    })

            ds.close()
            dem_state["sections"] = secs
            app.after(0, lambda: dem_prog.set(0.8))

            if not secs:
                app.after(0, lambda: dem_status.configure(
                    text="No valid XS extracted — check DEM coverage.",
                    text_color=RED))
                return

            # Write outputs
            out_txt = os.path.join(out_dir, "DEM_CrossSections.txt")
            out_xns = os.path.join(out_dir, "DEM_CrossSections.xns11")

            txt_content = xs_to_mike11_txt(
                secs,
                dem_state["river_name"] or "RIVER",
                dem_state["reach_name"] or "REACH",
                dem_state["start_ch"], 999999,
                dem_state["xs_interval"],
            )
            with open(out_txt, "w") as f:
                f.write(txt_content)

            ok_xns, xns_msg = xs_to_xns11(
                secs,
                dem_state["river_name"] or "RIVER",
                dem_state["reach_name"] or "REACH",
                out_xns,
            )

            # Save Excel — one file per river
            saved_xls = _dem_save_excel(secs, out_dir)

            app.after(0, lambda: dem_prog.set(1.0))

            # Populate XS list
            app.after(0, lambda: xs_list_lb.delete(0, "end"))
            for s in secs:
                app.after(0, lambda lbl=s["chainage_label"]:
                          xs_list_lb.insert("end", f"{lbl}  [DEM]"))

            # Inject preview handler for DEM sections
            _dem_inject_preview(secs)

            xl_lines = "\n".join(
                f"  📊 {os.path.basename(p)}"
                for _, p in saved_xls) if saved_xls else "  ⚠️  Excel save failed"
            msg = (f"✅ {len(secs)} XS extracted\n"
                   f"  📄 {os.path.basename(out_txt)}\n"
                   f"  {'✅' if ok_xns else '⚠️ '} {xns_msg}\n"
                   f"{xl_lines}")
            app.after(0, lambda: dem_status.configure(
                text=msg, text_color=GREEN))

            # Auto-load each river Excel into DEM table AND AutoCAD ⑤ table
            rea = dem_state.get("reach_name","") or "REACH"
            for riv, path in saved_xls:
                app.after(0, lambda p=path, r=riv, rc=rea:
                          _dem_xl_add_row(p, r, rc))
                app.after(0, lambda p=path, r=riv, rc=rea:
                          _cad_xl_add_row(p, r, rc))
            if saved_xls:
                app.after(0, _dem_xl_refresh_summary)
                app.after(0, _cad_xl_refresh_summary)
                # Auto-load first file into navigator
                first_path, first_riv = saved_xls[0][1], saved_xls[0][0]
                app.after(0, lambda p=first_path, r=first_riv:
                          _xs_nav_load_from_path(p, river_hint=r))

            agent_say(f"✅ DEM extraction complete.\n{msg}")

        except Exception as e:
            traceback.print_exc()
            app.after(0, lambda: dem_status.configure(
                text=f"Error: {e}", text_color=RED))

    threading.Thread(target=_run, daemon=True).start()

def _dem_inject_preview(secs):
    """Register sections for list click and navigator."""
    lookup = {str(s["chainage_label"]).strip(): s for s in secs}
    _xs_preview_xs._lookup.update(lookup)
    dem_state["sections"] = list(secs)
    # Load into navigator so Prev/Next works
    _xs_nav["secs"] = list(secs)
    _xs_nav["idx"]  = 0
    xs_xs_title.configure(
        text=f"📊 {len(secs)} XS loaded (DEM extraction)",
        text_color=GREEN)
    if secs:
        xs_nav_counter.configure(
            text=f"1 / {len(secs)}", text_color=FGMID)
    xs_list_lb.bind("<<ListboxSelect>>", _xs_preview_xs)

# ══════════════════════════════════════════════════════════════════════════════
#  DEM PANEL UI
# ══════════════════════════════════════════════════════════════════════════════

# xs_dem_panel is a ctk.CTkScrollableFrame created in the XS tab block
# All widgets pack into it directly

_sec(xs_dem_panel, "① DEM FILE  (.tif / .asc)")
dem_dem_row = ctk.CTkFrame(xs_dem_panel, fg_color="transparent")
dem_dem_row.pack(fill="x", padx=12, pady=(0,6))
dem_dem_lbl = ctk.CTkLabel(dem_dem_row, text="[no DEM]",
                             font=("Consolas",9), text_color=FGMID,
                             anchor="w", width=190)
dem_dem_lbl.pack(side="left")
ctk.CTkButton(dem_dem_row, text="📂 Browse",
              command=_dem_browse_dem, height=28, width=90,
              fg_color=BLUE, hover_color=BHOVER,
              text_color=FG).pack(side="right")
dem_crs_lbl = ctk.CTkLabel(xs_dem_panel, text="CRS: [not loaded]",
                             font=("Consolas",8), text_color=FGMID)
dem_crs_lbl.pack(anchor="w", padx=14, pady=(0,4))

_sec(xs_dem_panel, "② RIVER CENTRELINES  (.shp)  — add one per file")

# Scrollable table of loaded shapefiles
_dem_river_scroll_outer = tk.Frame(xs_dem_panel, bg=BORDER, bd=1, relief="flat", height=110)
_dem_river_scroll_outer.pack(fill="x", padx=12, pady=(0,4))
_dem_river_scroll_outer.pack_propagate(False)
_dem_river_scroll_vsb = tk.Scrollbar(_dem_river_scroll_outer, orient="vertical")
_dem_river_scroll_vsb.pack(side="right", fill="y")
_dem_river_scroll_hsb = tk.Scrollbar(_dem_river_scroll_outer, orient="horizontal")
_dem_river_scroll_hsb.pack(side="bottom", fill="x")
_dem_river_scroll_cv  = tk.Canvas(_dem_river_scroll_outer, bg=BG, bd=0, highlightthickness=0,
                              yscrollcommand=_dem_river_scroll_vsb.set,
                              xscrollcommand=_dem_river_scroll_hsb.set)
_dem_river_scroll_vsb.config(command=_dem_river_scroll_cv.yview)
_dem_river_scroll_hsb.config(command=_dem_river_scroll_cv.xview)
_dem_river_scroll_cv.pack(side="left", fill="both", expand=True)
dem_river_scroll = tk.Frame(_dem_river_scroll_cv, bg=BG)
_dem_river_scroll_win = _dem_river_scroll_cv.create_window((0,0), window=dem_river_scroll, anchor="nw")
def __dem_river_scroll_cfg(e, _cv=_dem_river_scroll_cv, _win=_dem_river_scroll_win, _f=dem_river_scroll):
    _cv.configure(scrollregion=_cv.bbox("all"))
    if _f.winfo_reqwidth() < _cv.winfo_width():
        _cv.itemconfig(_win, width=_cv.winfo_width())
dem_river_scroll.bind("<Configure>", __dem_river_scroll_cfg)

# Summary + CRS row
cl_bottom_row = ctk.CTkFrame(xs_dem_panel, fg_color="transparent")
cl_bottom_row.pack(fill="x", padx=12, pady=(0,2))

cl_summary_lbl = ctk.CTkLabel(cl_bottom_row,
    text="No rivers loaded",
    font=("Consolas",9), text_color=FGMID, anchor="w")
cl_summary_lbl.pack(side="left", fill="x", expand=True)

ctk.CTkButton(cl_bottom_row, text="+ Add Shapefile",
              command=_dem_add_river, height=28, width=120,
              fg_color=BLUE, hover_color=BHOVER,
              text_color=FG).pack(side="right")

cl_crs_lbl = ctk.CTkLabel(xs_dem_panel, text="CRS: [not loaded]",
                            font=("Consolas",8), text_color=FGMID)
cl_crs_lbl.pack(anchor="w", padx=14, pady=(0,2))

ctk.CTkLabel(xs_dem_panel,
             text="Each shapefile can contain multiple line features.\n"
                  "Override name applies to all rivers in that file.\n"
                  "Ensure centreline is in same CRS as DEM before loading.",
             font=("Segoe UI",8), text_color=FGMID,
             justify="left").pack(anchor="w", padx=14, pady=(0,6))


# ③ XS PARAMETERS — driven by river selection
xs_params_title = ctk.CTkLabel(xs_dem_panel,
    text="③ XS PARAMETERS  —  select a river above",
    font=("Segoe UI",9,"bold"), text_color=FGMID)
xs_params_title.pack(anchor="w", padx=12, pady=(10,3))

# Stub entries (river/reach now live inside params_card below)
dem_river_e = None
dem_reach_e = None

params_card = ctk.CTkFrame(xs_dem_panel, fg_color=DARK, corner_radius=8)
params_card.pack(fill="x", padx=12, pady=(0,8))

def _prow(lbl, hint, default, unit, parent=None):
    p = parent or params_card
    row_ = ctk.CTkFrame(p, fg_color="transparent")
    row_.pack(fill="x", padx=10, pady=(4,0))
    ctk.CTkLabel(row_, text=lbl, font=("Segoe UI",10),
                 text_color=FG, width=150, anchor="w").pack(side="left")
    e_ = ctk.CTkEntry(row_, fg_color=CARD, border_color=BORDER,
                       text_color=FG, width=80, height=28)
    e_.pack(side="left", padx=(0,6))
    e_.insert(0, default)
    ctk.CTkLabel(row_, text=unit, font=("Segoe UI",9),
                 text_color=FGMID).pack(side="left")
    ctk.CTkLabel(p, text=hint, font=("Segoe UI",8),
                 text_color=FGMID, justify="left").pack(
        anchor="w", padx=12, pady=(0,2))
    e_.bind("<FocusOut>",   lambda ev: _dem_sync())
    e_.bind("<KeyRelease>", lambda ev: _dem_sync())
    return e_

# River / Reach name override (blank = use from shapefile)
name_row = ctk.CTkFrame(params_card, fg_color="transparent")
name_row.pack(fill="x", padx=10, pady=(8,4))
ctk.CTkLabel(name_row, text="River:", font=("Segoe UI",9),
             text_color=FGMID, width=40).pack(side="left")
dem_river_e = ctk.CTkEntry(name_row,
    placeholder_text="override (blank=shapefile)",
    fg_color=CARD, border_color=BORDER, text_color=FG,
    width=130, height=26)
dem_river_e.pack(side="left", padx=(0,8))
ctk.CTkLabel(name_row, text="Reach:", font=("Segoe UI",9),
             text_color=FGMID, width=46).pack(side="left")
dem_reach_e = ctk.CTkEntry(name_row,
    placeholder_text="override",
    fg_color=CARD, border_color=BORDER, text_color=FG,
    width=100, height=26)
dem_reach_e.pack(side="left")
dem_river_e.bind("<FocusOut>", lambda ev: _dem_sync())
dem_reach_e.bind("<FocusOut>", lambda ev: _dem_sync())

# Bank detection toggle
bank_hdr = ctk.CTkFrame(params_card, fg_color="transparent")
bank_hdr.pack(fill="x", padx=10, pady=(4,2))
dem_bank_var = ctk.BooleanVar(value=True)

bank_params_frame = ctk.CTkFrame(params_card, fg_color="transparent")
bank_params_frame.pack(fill="x")

dem_slope_e  = _prow("Slope threshold",
                       "Bank detected where slope >= this value (m/m)",
                       "0.15", "m/m", bank_params_frame)
dem_buffer_e = _prow("Bank buffer",
                       "Metres to add beyond each detected bank edge",
                       "20", "m", bank_params_frame)

def _toggle_bank_params():
    if dem_bank_var.get():
        bank_params_frame.pack(fill="x")
        fallback_lbl.configure(text="Max search width (fallback if no bank found):")
    else:
        bank_params_frame.pack_forget()
        fallback_lbl.configure(text="XS half-width (fixed, each side):")
    _dem_sync()

ctk.CTkSwitch(bank_hdr, text="Auto-detect bank width from DEM",
              variable=dem_bank_var, onvalue=True, offvalue=False,
              font=("Segoe UI",10,"bold"), text_color=FG,
              progress_color=GREEN,
              command=_toggle_bank_params).pack(side="left")

fallback_lbl = ctk.CTkLabel(params_card,
    text="Max search width (fallback if no bank found):",
    font=("Segoe UI",9), text_color=FGMID)
fallback_lbl.pack(anchor="w", padx=10, pady=(6,0))

dem_length_e   = _prow("Half-width each side",
                         "Maximum distance to search for banks (metres)",
                         "300", "m")
dem_ptspace_e  = _prow("Sample spacing",
                         "Point spacing for bank detection + extraction",
                         "5", "m")
dem_interval_e = _prow("XS Interval",
                         "Distance between cross sections along river",
                         "1000", "m")
dem_startch_e  = _prow("Start chainage",
                         "Chainage label of the first XS",
                         "0", "m")
dem_zoffset_e  = _prow("Vertical offset",
                         "Datum correction (e.g. -11.7 to match MSL)",
                         "0", "m")

dem_info_lbl = ctk.CTkLabel(params_card,
    text="→ auto-width  ·  slope >= 0.15  ·  +20m buffer",
    font=("Segoe UI",9,"italic"), text_color=BLUE)
dem_info_lbl.pack(anchor="w", padx=12, pady=(2,8))

_sec(xs_dem_panel, "⑤ OUTPUT FOLDER")
dem_out_row = ctk.CTkFrame(xs_dem_panel, fg_color="transparent")
dem_out_row.pack(fill="x", padx=12, pady=(0,4))
dem_out_entry = ctk.CTkEntry(dem_out_row,
                              placeholder_text="Select output folder...",
                              fg_color=DARK, border_color=BORDER,
                              text_color=FG, height=28)
dem_out_entry.pack(side="left", fill="x", expand=True, padx=(0,6))

def _dem_browse_out():
    d = filedialog.askdirectory(title="Select DEM output folder")
    if d:
        dem_state["out_dir"] = d
        dem_out_entry.delete(0, "end")
        dem_out_entry.insert(0, d)

ctk.CTkButton(dem_out_row, text="📂", width=32, height=28,
              fg_color=BLUE, hover_color=BHOVER, text_color=FG,
              command=_dem_browse_out).pack(side="right")

# ── Excel files table (same as AutoCAD ⑤) ───────────────────────────────────
_sec(xs_dem_panel, "EXCEL FILES FOR CONVERT / PREVIEW")
ctk.CTkLabel(xs_dem_panel,
    text="Add Excel files (one per river). Click file to preview XS.",
    font=("Segoe UI",8), text_color=FGMID,
    justify="left").pack(anchor="w", padx=14, pady=(0,4))

# No column headers needed — simple file list

_dem_xl_scroll_outer = tk.Frame(xs_dem_panel, bg=BORDER, bd=1, relief="flat", height=100)
_dem_xl_scroll_outer.pack(fill="x", padx=12, pady=(0,4))
_dem_xl_scroll_outer.pack_propagate(False)
_dem_xl_scroll_vsb = tk.Scrollbar(_dem_xl_scroll_outer, orient="vertical")
_dem_xl_scroll_vsb.pack(side="right", fill="y")
_dem_xl_scroll_hsb = tk.Scrollbar(_dem_xl_scroll_outer, orient="horizontal")
_dem_xl_scroll_hsb.pack(side="bottom", fill="x")
_dem_xl_scroll_cv  = tk.Canvas(_dem_xl_scroll_outer, bg=BG, bd=0, highlightthickness=0,
                              yscrollcommand=_dem_xl_scroll_vsb.set,
                              xscrollcommand=_dem_xl_scroll_hsb.set)
_dem_xl_scroll_vsb.config(command=_dem_xl_scroll_cv.yview)
_dem_xl_scroll_hsb.config(command=_dem_xl_scroll_cv.xview)
_dem_xl_scroll_cv.pack(side="left", fill="both", expand=True)
dem_xl_scroll = tk.Frame(_dem_xl_scroll_cv, bg=BG)
_dem_xl_scroll_win = _dem_xl_scroll_cv.create_window((0,0), window=dem_xl_scroll, anchor="nw")
def __dem_xl_scroll_cfg(e, _cv=_dem_xl_scroll_cv, _win=_dem_xl_scroll_win, _f=dem_xl_scroll):
    _cv.configure(scrollregion=_cv.bbox("all"))
    if _f.winfo_reqwidth() < _cv.winfo_width():
        _cv.itemconfig(_win, width=_cv.winfo_width())
dem_xl_scroll.bind("<Configure>", __dem_xl_scroll_cfg)

dem_xl_files = []   # list of {path, river_e, reach_e, frame}

def _dem_xl_add():
    fps = filedialog.askopenfilenames(
        title="Select Excel file(s) — one per river",
        filetypes=(("Excel","*.xlsx *.xls *.xlsm"),("All","*.*")))
    for fp in fps:
        _dem_xl_add_row(fp)
    _dem_xl_refresh_summary()

def _dem_xl_add_row(fp, river="", reach=""):
    """Simple row — just filename + remove. Click to preview in navigator."""
    entry = {"path": fp, "frame": None}
    row_f = tk.Frame(dem_xl_scroll, bg=DARK)
    row_f.pack(fill="x", padx=4, pady=2, ipadx=2, ipady=2)
    entry["frame"] = row_f

    # Remove button
    def _rm():
        row_f.destroy()
        try: dem_xl_files.remove(entry)
        except: pass
        _dem_xl_refresh_summary()

    ctk.CTkButton(row_f, text="✕", width=26, height=26,
                  fg_color=RED, hover_color="#991B1B", text_color="white",
                  font=("Segoe UI",11,"bold"),
                  command=_rm).pack(side="right", padx=(2,4), pady=2)

    # File label — click to load navigator
    def _load_nav(fp=fp):
        hint = os.path.splitext(os.path.basename(fp))[0].replace("_CrossSections","")
        _xs_nav_load_from_path(fp, river_hint=hint)
        for xe in dem_xl_files:
            try: xe["frame"].configure(fg_color=DARK)
            except: pass
        try: row_f.configure(fg_color=NAV_SEL_BG)
        except: pass

    ctk.CTkButton(row_f,
        text=f"📄 {os.path.basename(fp)}",
        font=("Consolas",9), text_color=FG,
        fg_color="transparent", hover_color=NAV_SEL_BG,
        anchor="w", border_width=0,
        command=_load_nav).pack(side="left", padx=6, fill="x", expand=True)

    dem_xl_files.append(entry)

# Summary + add button
dem_xl_bot = ctk.CTkFrame(xs_dem_panel, fg_color="transparent")
dem_xl_bot.pack(fill="x", padx=12, pady=(0,8))
dem_xl_summary = ctk.CTkLabel(dem_xl_bot, text="No files added",
    font=("Consolas",9), text_color=FGMID, anchor="w")
dem_xl_summary.pack(side="left", fill="x", expand=True)
ctk.CTkButton(dem_xl_bot, text="+ Add Excel File(s)",
              command=_dem_xl_add, height=28, width=130,
              fg_color=BLUE, hover_color=BHOVER,
              text_color=FG).pack(side="right")

def _dem_xl_refresh_summary():
    n = len(dem_xl_files)
    dem_xl_summary.configure(
        text=f"{n} file(s) loaded" if n else "No files added",
        text_color=GREEN if n else FGMID)



_sec(xs_dem_panel, "⑥ GENERATE & EXTRACT")

ctk.CTkButton(xs_dem_panel,
              text="🗺  STEP 1 — GENERATE XS LINES  (preview map)",
              command=_dem_preview_xs, height=36, corner_radius=6,
              fg_color="transparent", border_width=2,
              border_color=BLUE, text_color=BLUE,
              hover_color=NAV_SEL_BG,
              font=("Segoe UI",11,"bold")).pack(
    fill="x", padx=12, pady=(0,4))

ctk.CTkButton(xs_dem_panel,
              text="⛏  STEP 2 — EXTRACT ELEVATION FROM DEM",
              command=_dem_extract, height=40, corner_radius=6,
              fg_color=BLUE, hover_color=BHOVER,
              font=("Segoe UI",11,"bold")).pack(
    fill="x", padx=12, pady=(0,4))

dem_status = ctk.CTkLabel(xs_dem_panel, text="STATUS: STANDBY",
                           font=("Consolas",9,"bold"),
                           text_color=FGMID, wraplength=290)
dem_status.pack(pady=(2,2))

dem_prog = ctk.CTkProgressBar(xs_dem_panel, progress_color=GREEN,
                               fg_color=DARK, height=8)
dem_prog.pack(fill="x", padx=12, pady=(2,10))
dem_prog.set(0)

# ── Convert Excel → TXT + XNS11 (from DEM tab Excel table) ──────────────────
ctk.CTkFrame(xs_dem_panel, fg_color=BORDER, height=1).pack(
    fill="x", padx=12, pady=(4,8))

_sec(xs_dem_panel, "CONVERT EXCEL → MIKE 11 TXT + XNS11")

# Chainage mode (shared with CAD tab logic)
dem_conv_ch_var = ctk.StringVar(value="sheet_name")
dem_ch_row = ctk.CTkFrame(xs_dem_panel, fg_color="transparent")
dem_ch_row.pack(fill="x", padx=12, pady=(0,4))
ctk.CTkLabel(dem_ch_row, text="Chainage:",
             font=("Segoe UI",9,"bold"), text_color=FG).pack(side="left", padx=(0,8))
ctk.CTkRadioButton(dem_ch_row, text="From sheet name",
    variable=dem_conv_ch_var, value="sheet_name",
    text_color=FG, fg_color=BLUE).pack(side="left", padx=(0,10))
ctk.CTkRadioButton(dem_ch_row, text="Fixed interval",
    variable=dem_conv_ch_var, value="interval",
    text_color=FG, fg_color=BLUE,
    command=lambda: dem_ch_int_row.pack(fill="x", padx=12, pady=(0,4))
    ).pack(side="left")

dem_ch_int_row = ctk.CTkFrame(xs_dem_panel, fg_color="transparent")
ctk.CTkLabel(dem_ch_int_row, text="Start ch:",
             font=("Segoe UI",9), text_color=FGMID).pack(side="left")
dem_conv_start_e = ctk.CTkEntry(dem_ch_int_row, fg_color=DARK,
    border_color=BORDER, text_color=FG, width=72, height=24)
dem_conv_start_e.insert(0, "0")
dem_conv_start_e.pack(side="left", padx=4)
ctk.CTkLabel(dem_ch_int_row, text="m  Interval:",
             font=("Segoe UI",9), text_color=FGMID).pack(side="left")
dem_conv_int_e = ctk.CTkEntry(dem_ch_int_row, fg_color=DARK,
    border_color=BORDER, text_color=FG, width=72, height=24)
dem_conv_int_e.insert(0, "1000")
dem_conv_int_e.pack(side="left", padx=4)
ctk.CTkLabel(dem_ch_int_row, text="m",
             font=("Segoe UI",9), text_color=FGMID).pack(side="left")

# Output folder (reuse DEM out_dir)
dem_conv_status = ctk.CTkLabel(xs_dem_panel, text="",
    font=("Consolas",9,"bold"), text_color=FGMID, wraplength=290)
dem_conv_status.pack(pady=(2,2))

dem_conv_prog = ctk.CTkProgressBar(xs_dem_panel, progress_color=GREEN,
                                    fg_color=DARK, height=8)
dem_conv_prog.pack(fill="x", padx=12, pady=(0,4))
dem_conv_prog.set(0)

def _dem_run_convert():
    """Convert all Excel files in the DEM table to MIKE 11 TXT + XNS11."""
    if not dem_xl_files:
        dem_conv_status.configure(
            text="Add Excel files to the table above.", text_color=RED)
        return
    out_dir = dem_state.get("out_dir","").strip()
    if not out_dir or not os.path.isdir(out_dir):
        dem_conv_status.configure(
            text="Set output folder (⑤ above).", text_color=RED)
        return

    dem_conv_status.configure(text="CONVERTING...", text_color=ORANGE)
    dem_conv_prog.set(0)

    def _run():
        try:
            all_sections = []
            ch_mode = dem_conv_ch_var.get()
            try:
                ch_start    = float(dem_conv_start_e.get())
                ch_interval = float(dem_conv_int_e.get())
            except:
                ch_start, ch_interval = 0.0, 1000.0

            xs_index = 0
            n_files  = len(dem_xl_files)

            for fi, file_entry in enumerate(dem_xl_files):
                fp     = file_entry["path"]
                river  = (os.path.splitext(os.path.basename(fp))[0]
                          .replace("_CrossSections","").replace("_crosssections","")
                          or "RIVER")
                reach  = dem_state.get("reach_name","") or "REACH"

                if not os.path.exists(fp):
                    continue

                wb = openpyxl.load_workbook(fp, read_only=True, data_only=True)
                sheets = [s for s in wb.sheetnames
                          if s.lower() not in ("sheet","sheet1")]
                if not sheets: sheets = wb.sheetnames
                wb.close()

                for i, sheet_name in enumerate(sheets):
                    app.after(0, lambda f=fi+1, s=sheet_name, i=i:
                              dem_conv_status.configure(
                        text=f"File {f}/{n_files}  Sheet: {s}",
                        text_color=ORANGE))

                    secs = xs_read_excel_sheet(fp, sheet_name, river, reach)
                    for sec in secs:
                        if ch_mode == "sheet_name":
                            ch = _cad_sheet_to_chainage(sheet_name)
                            sec["chainage_label"] = (
                                f"{ch:.0f}" if ch is not None else sheet_name)
                        else:
                            sec["chainage_label"] = (
                                f"{ch_start + xs_index * ch_interval:.0f}")
                        xs_index += 1
                    all_sections.extend(secs)
                    app.after(0, lambda v=xs_index/(max(n_files*5,1)):
                              dem_conv_prog.set(min(v*0.5, 0.5)))

            if not all_sections:
                app.after(0, lambda: dem_conv_status.configure(
                    text="No XS found in Excel files.", text_color=RED))
                return

            out_txt = os.path.join(out_dir, "Excel_CrossSections.txt")
            out_xns = os.path.join(out_dir, "Excel_CrossSections.xns11")

            txt_content = xs_to_mike11_txt(
                all_sections, "RIVER", "REACH", 0, 999999, 1000)
            with open(out_txt, "w") as f:
                f.write(txt_content)
            app.after(0, lambda: dem_conv_prog.set(0.8))

            ok_xns, xns_msg = xs_to_xns11(
                all_sections, "RIVER", "REACH", out_xns)
            app.after(0, lambda: dem_conv_prog.set(1.0))

            msg = (f"✅ {len(all_sections)} XS converted\n"
                   f"  📄 {os.path.basename(out_txt)}\n"
                   f"  {'✅' if ok_xns else '⚠️ '} {xns_msg}")
            app.after(0, lambda: dem_conv_status.configure(
                text=msg, text_color=GREEN))

        except Exception as e:
            traceback.print_exc()
            app.after(0, lambda: dem_conv_status.configure(
                text=f"Error: {e}", text_color=RED))

    threading.Thread(target=_run, daemon=True).start()

ctk.CTkButton(xs_dem_panel,
              text="▶  CONVERT EXCEL → MIKE 11 TXT + XNS11",
              command=_dem_run_convert, height=42, corner_radius=6,
              fg_color=GREEN, hover_color="#15803D",
              font=("Segoe UI",12,"bold")).pack(
    fill="x", padx=12, pady=(0,10))

# compat refs
dem_body       = xs_dem_panel
dem_toggle_btn = btn_dem
def _toggle_dem(): _xs_switch_source("dem")


#  AUTOCAD PANEL UI
# ══════════════════════════════════════════════════════════════════════════════

_sec(xs_cad_panel, "① CAD CONNECTION")
ctk.CTkLabel(xs_cad_panel,
    text="AutoCAD or ZWCAD must be running with the drawing open.\n"
         "Uses win32com — run: pip install pywin32",
    font=("Segoe UI",8), text_color=FGMID,
    justify="left").pack(anchor="w", padx=14, pady=(0,6))

cad_status_lbl = ctk.CTkLabel(xs_cad_panel, text="Not connected",
    font=("Consolas",9,"bold"), text_color=ORANGE, wraplength=290)
cad_status_lbl.pack(anchor="w", padx=14, pady=(0,4))

# Document picker - only shown once connected, lists every drawing open in
# that instance so a specific one can be chosen when several are open.
cad_doc_row = ctk.CTkFrame(xs_cad_panel, fg_color="transparent")
ctk.CTkLabel(cad_doc_row, text="Drawing:",
             font=("Segoe UI",9,"bold"), text_color=FG).pack(side="left", padx=(0,6))
_cad_doc_var = ctk.StringVar(value="(active tab)")
def _cad_on_doc_pick(choice):
    global _cad_selected_doc_name
    _cad_selected_doc_name = None if choice == "(active tab)" else choice
cad_doc_menu = ctk.CTkOptionMenu(cad_doc_row, variable=_cad_doc_var,
        values=["(active tab)"], command=_cad_on_doc_pick,
        fg_color=DARK, button_color=BORDER, button_hover_color=FGMID,
        text_color=FG, width=200, height=26, font=("Segoe UI",9))
cad_doc_menu.pack(side="left")
# not packed yet - shown once a connection succeeds, see _cad_test_connect()

def _cad_test_connect():
    global _cad_selected_doc_name, _cad_targets
    try:
        targets, note = _cad_discover_targets()

        if not targets:
            cad_doc_row.pack_forget()
            _cad_targets = {}
            cad_status_lbl.configure(
                text=f"❌ {note or 'No AutoCAD/ZWCAD documents found.'}", text_color=RED)
            return

        _cad_targets = {label: (app, doc_name) for label, app, doc_name in targets}
        n_windows = len({id(app) for _label, app, _doc in targets})

        if len(targets) > 1:
            labels = [label for label, _app, _doc in targets]
            cad_doc_menu.configure(values=["(active tab)"] + labels)
            cad_doc_row.pack(fill="x", padx=12, pady=(0,6), before=cad_test_btn)
            where = f"across {n_windows} CAD window(s)" if n_windows > 1 else "in this window"
            cad_status_lbl.configure(
                text=f"✅ {len(targets)} drawing(s) found {where} - pick one below",
                text_color=GREEN)
        else:
            cad_doc_row.pack_forget()
            _cad_selected_doc_name = None
            label, _app, doc_name = targets[0]
            if note:
                cad_status_lbl.configure(
                    text=f"✅ Connected: {doc_name}\n⚠ {note}", text_color=ORANGE)
            else:
                cad_status_lbl.configure(text=f"✅ Connected: {doc_name}", text_color=GREEN)
    except Exception as e:
        cad_doc_row.pack_forget()
        _cad_targets = {}
        cad_status_lbl.configure(text=f"❌ {e}", text_color=RED)

cad_test_btn = ctk.CTkButton(xs_cad_panel, text="🔌  Test Connection",
              command=_cad_test_connect, height=30,
              fg_color="transparent", border_width=1,
              border_color=BORDER, text_color=FGMID,
              hover_color=NAV_HOVER)
cad_test_btn.pack(fill="x", padx=12, pady=(0,8))

_sec(xs_cad_panel, "② OUTPUT EXCEL FILE")
cad_wb_lbl = ctk.CTkLabel(xs_cad_panel, text="[no file set]",
    font=("Consolas",9), text_color=FGMID, wraplength=290)
cad_wb_lbl.pack(anchor="w", padx=14, pady=(0,4))

def _cad_browse_wb():
    fp = filedialog.asksaveasfilename(
        title="Save cross section Excel file",
        defaultextension=".xlsx",
        initialfile="Cross_Section_Data.xlsx",
        filetypes=(("Excel","*.xlsx"),("All","*.*")))
    if fp:
        _cad_state["wb_path"] = fp
        cad_wb_lbl.configure(
            text=os.path.basename(fp), text_color=FG)

ctk.CTkButton(xs_cad_panel, text="📂  Set Output Excel File",
              command=_cad_browse_wb, height=30,
              fg_color=BLUE, hover_color=BHOVER,
              text_color=FG).pack(fill="x", padx=12, pady=(0,8))



# Top=Distance or Top=RL
cad_order_var = ctk.StringVar(value="top_is_dist")
cad_order_frame = ctk.CTkFrame(xs_cad_panel, fg_color=DARK, corner_radius=6)
cad_order_frame.pack(fill="x", padx=12, pady=(0,4))
ctk.CTkLabel(cad_order_frame, text="TOP text is:",
             font=("Segoe UI",9,"bold"), text_color=FG).pack(
    anchor="w", padx=10, pady=(6,2))
for val, lbl in [("top_is_dist","Distance (m)"), ("top_is_rl","Reduced Level (m)")]:
    ctk.CTkRadioButton(cad_order_frame, text=lbl,
                       variable=cad_order_var, value=val,
                       text_color=FG, fg_color=BLUE).pack(
        anchor="w", padx=14, pady=2)
cad_remember_order = ctk.BooleanVar(value=True)
ctk.CTkCheckBox(cad_order_frame,
    text="Remember for all XS in this session",
    variable=cad_remember_order,
    text_color=FGMID, font=("Segoe UI",8)).pack(
    anchor="w", padx=14, pady=(2,6))

# Sort options
cad_sort_var = ctk.StringVar(value="by_dist")
cad_sort_frame = ctk.CTkFrame(xs_cad_panel, fg_color=DARK, corner_radius=6)
cad_sort_frame.pack(fill="x", padx=12, pady=(0,8))
ctk.CTkLabel(cad_sort_frame, text="Row order in Excel:",
             font=("Segoe UI",9,"bold"), text_color=FG).pack(
    anchor="w", padx=10, pady=(6,2))
for val, lbl in [
    ("by_dist", "Sort by Distance (small → large)"),
    ("cad_order","Keep CAD left-to-right order (auto-sign left side)")]:
    ctk.CTkRadioButton(cad_sort_frame, text=lbl,
                       variable=cad_sort_var, value=val,
                       text_color=FG, fg_color=BLUE).pack(
        anchor="w", padx=14, pady=2)
ctk.CTkFrame(cad_sort_frame, height=6, fg_color="transparent").pack()

_sec(xs_cad_panel, "④ EXTRACT CROSS SECTION")

cad_xs_status = ctk.CTkLabel(xs_cad_panel, text="STATUS: STANDBY",
    font=("Consolas",9,"bold"), text_color=FGMID, wraplength=290)
cad_xs_status.pack(pady=(2,4))

cad_xs_log = ctk.CTkTextbox(xs_cad_panel, height=100, fg_color=DARK,
                              border_color=BORDER, text_color=FG,
                              font=("Consolas",8), state="disabled")
cad_xs_log.pack(fill="x", padx=12, pady=(0,4))

def _cad_log(msg):
    cad_xs_log.configure(state="normal")
    cad_xs_log.insert("end", msg + "\n")
    cad_xs_log.configure(state="disabled")
    cad_xs_log.see("end")
    cad_xs_status.configure(text=msg[:60], text_color=FGMID)

def _cad_run_extract():
    """Main extract function — called from Extract button."""
    import threading

    wb_path = _cad_state.get("wb_path","").strip()
    if not wb_path:
        cad_xs_status.configure(
            text="Set output Excel file first.", text_color=RED)
        return

    # Read options (x_tol UI entry was removed; fixed default is used)
    _cad_state["x_tol"] = 0.5

    top_is_dist  = (cad_order_var.get() == "top_is_dist")
    sort_by_dist = (cad_sort_var.get() == "by_dist")

    def _run():
        try:
            # Connect
            app.after(0, lambda: cad_xs_status.configure(
                text="Connecting to AutoCAD...", text_color=ORANGE))
            doc = _cad_connect()
            doc_name = doc.Name   # read on worker thread (COM is thread-bound)
            app.after(0, lambda n=doc_name: _cad_log(f"Connected: {n}"))

            # Extract
            pairs, raw = cad_extract_xs(doc, status_cb=lambda m: app.after(0, lambda m=m: _cad_log(m)))
            if not pairs:
                app.after(0, lambda: cad_xs_status.configure(
                    text="No pairs extracted.", text_color=RED))
                return

            # Map to dist/rl
            dist_vals = []
            rl_vals   = []
            for x_pos, top_v, bot_v in pairs:
                if top_is_dist:
                    dist_vals.append(top_v)
                    rl_vals.append(bot_v)
                else:
                    dist_vals.append(bot_v)
                    rl_vals.append(top_v)

            # Sort or sign
            if sort_by_dist:
                combined = sorted(zip(dist_vals, rl_vals), key=lambda r: r[0])
                dist_vals = [r[0] for r in combined]
                rl_vals   = [r[1] for r in combined]
            else:
                dist_vals, rl_vals = _cad_sign_left_of_zero(dist_vals, rl_vals)

            # Ask sheet name on main thread
            result = {"name": None}
            def _ask_name():
                import tkinter.simpledialog as sd
                name = sd.askstring(
                    "Cross-Section ID",
                    "Enter sheet name (e.g. CH33000):",
                    initialvalue=_cad_state.get("last_xs_name","CH"))
                result["name"] = name
            app.after(0, _ask_name)

            # Wait for dialog
            import time
            for _ in range(100):
                if result["name"] is not None or result["name"] == "":
                    break
                time.sleep(0.1)

            xs_name = (result["name"] or "").strip()
            if not xs_name:
                app.after(0, lambda: cad_xs_status.configure(
                    text="Cancelled — no sheet name.", text_color=ORANGE))
                return

            # Guard against silently overwriting a PREVIOUS extraction just
            # because the dialog's pre-filled suggestion wasn't changed -
            # confirm explicitly before replacing an existing sheet, so
            # one-by-one extraction correctly APPENDS new cross-sections
            # instead of quietly clobbering the last one.
            existing_sheets = set()
            if os.path.exists(wb_path):
                try:
                    _wb_check = openpyxl.load_workbook(wb_path, read_only=True)
                    existing_sheets = set(_wb_check.sheetnames)
                    _wb_check.close()
                except Exception:
                    pass

            safe_sheet_name = xs_name[:31]
            for ch in ["\\", "/", "?", "*", "[", "]", ":"]:
                safe_sheet_name = safe_sheet_name.replace(ch, "_")

            if safe_sheet_name in existing_sheets:
                confirm = {"ok": None}
                def _ask_overwrite():
                    from tkinter import messagebox
                    confirm["ok"] = messagebox.askyesno(
                        "Sheet already exists",
                        f"'{safe_sheet_name}' already exists in this workbook.\n\n"
                        f"Overwrite it with this new extraction?\n\n"
                        f"Choose No to cancel and re-extract with a different name "
                        f"instead - your other saved cross-sections are unaffected "
                        f"either way.")
                app.after(0, _ask_overwrite)
                for _ in range(100):
                    if confirm["ok"] is not None:
                        break
                    time.sleep(0.1)
                if not confirm["ok"]:
                    app.after(0, lambda: cad_xs_status.configure(
                        text=f"Cancelled - '{safe_sheet_name}' was not overwritten.",
                        text_color=ORANGE))
                    return

            _cad_state["last_xs_name"] = xs_name

            # Write to Excel
            _cad_write_excel(wb_path, xs_name, dist_vals, rl_vals)
            msg = (f"✅ {len(dist_vals)} points → sheet '{xs_name}'\n"
                   f"File: {os.path.basename(wb_path)}")
            app.after(0, lambda: cad_xs_status.configure(
                text=msg, text_color=GREEN))
            app.after(0, lambda: _cad_log(msg))

            # Update preview chart
            app.after(0, lambda: _cad_draw_preview(dist_vals, rl_vals, xs_name))

        except Exception as e:
            traceback.print_exc()
            app.after(0, lambda: cad_xs_status.configure(
                text=f"Error: {e}", text_color=RED))
            app.after(0, lambda: _cad_log(f"Error: {e}"))

    threading.Thread(target=_run, daemon=True).start()

def _cad_write_excel(wb_path, sheet_name, dist_vals, rl_vals):
    """Write Distance/RL to Excel sheet and add chart."""
    sheet_name = sheet_name[:31]
    for ch in ["\\","/","?","*","[","]",":"]:
        sheet_name = sheet_name.replace(ch, "_")

    wb = None
    if os.path.exists(wb_path):
        wb = openpyxl.load_workbook(wb_path)
    else:
        wb = openpyxl.Workbook()
        if "Sheet" in wb.sheetnames:
            del wb["Sheet"]

    # Create or replace sheet
    if sheet_name in wb.sheetnames:
        del wb[sheet_name]
    ws = wb.create_sheet(sheet_name)

    ws["A1"] = "Distance (m)"
    ws["B1"] = "Reduced Level (m)"
    for i, (d, r) in enumerate(zip(dist_vals, rl_vals), start=2):
        ws.cell(row=i, column=1, value=round(d, 3))
        ws.cell(row=i, column=2, value=round(r, 3))

    # Add chart
    try:
        from openpyxl.chart import ScatterChart, Reference, Series
        chart = ScatterChart()
        chart.title = f"XS {sheet_name}"
        chart.style = 10
        chart.x_axis.title = "Distance (m)"
        chart.y_axis.title = "RL (m)"
        chart.legend = None
        n = len(dist_vals)
        x_ref = Reference(ws, min_col=1, min_row=2, max_row=n+1)
        y_ref = Reference(ws, min_col=2, min_row=2, max_row=n+1)
        series = Series(y_ref, x_ref, title=sheet_name)
        series.graphicalProperties.line.solidFill = "2563EB"
        chart.series.append(series)
        chart.shape = 4
        chart.width  = 18
        chart.height = 12
        ws.add_chart(chart, "D1")
    except Exception as e:
        print(f"[CAD] Chart error: {e}")

    wb.save(wb_path)
    print(f"[CAD] Saved → {wb_path}  sheet: {sheet_name}")

def _cad_draw_preview(dist_vals, rl_vals, xs_name):
    """Show extracted XS in the right-panel graph."""
    xs_graph_ax.clear(); sax(xs_graph_ax)
    if dist_vals and rl_vals:
        xs_graph_ax.fill_between(dist_vals, rl_vals, min(rl_vals)-0.5,
                                  color="#DBEAFE", alpha=0.7)
        xs_graph_ax.plot(dist_vals, rl_vals, color=BLUE, lw=2,
                         marker="o", ms=4, label=xs_name)
        xs_graph_ax.plot(0, min(rl_vals), "rv", ms=9, label="Centre (0)")
    xs_graph_ax.set_xlabel("Distance (m)")
    xs_graph_ax.set_ylabel("RL (m)")
    xs_graph_ax.set_title(f"AutoCAD XS — {xs_name}", fontsize=10)
    xs_graph_ax.legend(facecolor=CARD, edgecolor=BORDER,
                       labelcolor=FG, fontsize=8)
    xs_graph_canvas.draw()

ctk.CTkButton(xs_cad_panel,
              text="📐  SELECT TEXT IN AUTOCAD & EXTRACT",
              command=_cad_run_extract, height=42, corner_radius=6,
              fg_color=BLUE, hover_color=BHOVER,
              font=("Segoe UI",12,"bold")).pack(
    fill="x", padx=12, pady=(0,4))

ctk.CTkLabel(xs_cad_panel,
    text="After clicking above: switch to AutoCAD, window-select\n"
         "the text labels for ONE cross section, press Enter.\n"
         "Repeat for each cross section.",
    font=("Segoe UI",8), text_color=FGMID,
    justify="left").pack(anchor="w", padx=14, pady=(0,6))



def _cad_run_extract_all():
    """Bulk extract ALL cross sections from the drawing in one click."""
    import threading

    wb_path = _cad_state.get("wb_path", "").strip()
    if not wb_path:
        cad_xs_status.configure(
            text="Set output Excel file first.", text_color=RED)
        return



    def _run():
        try:
            # Start FRESH — remove stale sheets from previous runs so old
            # XS_/unordered sheets can't pollute the new extraction.
            if os.path.exists(wb_path):
                try:
                    os.remove(wb_path)
                    app.after(0, lambda: _cad_log(
                        "Existing output file cleared — starting fresh."))
                except PermissionError:
                    app.after(0, lambda: cad_xs_status.configure(
                        text="Close the Excel file first — it is open in Excel.",
                        text_color=RED))
                    return

            app.after(0, lambda: cad_xs_status.configure(
                text="Connecting to AutoCAD...", text_color=ORANGE))
            doc = _cad_connect()
            doc_name = doc.Name   # read on worker thread (COM is thread-bound)
            app.after(0, lambda n=doc_name: _cad_log(f"Connected: {n}"))
            app.after(0, lambda: cad_xs_status.configure(
                text="Scanning drawing — please wait...", text_color=ORANGE))

            names = cad_extract_all_xs(
                doc, wb_path,
                cfg=_cad_get_cfg(),
                status_cb=lambda m: app.after(0, lambda m=m: _cad_log(m))
            )

            app.after(0, _cad_verify_refresh)
            if names:
                msg = f"✅ {len(names)} XS extracted → {os.path.basename(wb_path)}"
                app.after(0, lambda: cad_xs_status.configure(
                    text=msg, text_color=GREEN))
                app.after(0, lambda: _cad_log(msg))
            else:
                app.after(0, lambda: cad_xs_status.configure(
                    text="⚠ No XS extracted. Check Y-band value or text format.",
                    text_color=ORANGE))

        except Exception as e:
            traceback.print_exc()
            app.after(0, lambda: cad_xs_status.configure(
                text=f"Error: {e}", text_color=RED))
            app.after(0, lambda: _cad_log(f"Error: {e}"))

    threading.Thread(target=_run, daemon=True).start()

def _cad_run_check():
    """PREVIEW: scan the drawing and report what WOULD be extracted,
    without writing anything. Use before EXTRACT ALL to catch problems."""
    import threading

    def _run():
        try:
            app.after(0, lambda: cad_xs_status.configure(
                text="Connecting to AutoCAD...", text_color=ORANGE))
            doc = _cad_connect()
            doc_name = doc.Name   # read on worker thread (COM is thread-bound)
            app.after(0, lambda n=doc_name: _cad_log(f"— PREVIEW of {n} —"))
            app.after(0, lambda: cad_xs_status.configure(
                text="Checking drawing — please wait...", text_color=ORANGE))

            names = cad_extract_all_xs(
                doc, "",                      # no output file needed
                dry_run=True,
                cfg=_cad_get_cfg(),
                status_cb=lambda m: app.after(0, lambda m=m: _cad_log(m))
            )

            app.after(0, _cad_verify_refresh)
            unnamed = [n for n in names if n.startswith("XS_")]
            if not names:
                msg = "⚠ Preview: no XS detected — check drawing format."
                col = ORANGE
            elif unnamed:
                msg = (f"Preview: {len(names)} XS found, "
                       f"{len(unnamed)} without a name label — see log.")
                col = ORANGE
            else:
                msg = f"✅ Preview: {len(names)} XS ready to extract."
                col = GREEN
            app.after(0, lambda: cad_xs_status.configure(
                text=msg, text_color=col))

        except Exception as e:
            traceback.print_exc()
            app.after(0, lambda: cad_xs_status.configure(
                text=f"Error: {e}", text_color=RED))
            app.after(0, lambda: _cad_log(f"Error: {e}"))

    threading.Thread(target=_run, daemon=True).start()

# ── Hover tooltips ────────────────────────────────────────────────────────────
class _ToolTip:
    """Small hover tooltip for any widget."""
    def __init__(self, widget, text, delay=450, wrap=340):
        self.widget, self.text = widget, text
        self.delay, self.wrap  = delay, wrap
        self.tip = None
        self.after_id = None
        widget.bind("<Enter>",  self._schedule, add="+")
        widget.bind("<Leave>",  self._hide,     add="+")
        widget.bind("<Button>", self._hide,     add="+")

    def _schedule(self, _e=None):
        self._cancel()
        self.after_id = self.widget.after(self.delay, self._show)

    def _cancel(self):
        if self.after_id:
            try: self.widget.after_cancel(self.after_id)
            except Exception: pass
            self.after_id = None

    def _show(self):
        if self.tip: return
        try:
            x = self.widget.winfo_rootx() + 12
            y = self.widget.winfo_rooty() + self.widget.winfo_height() + 6
        except Exception:
            return
        self.tip = tk.Toplevel(self.widget)
        self.tip.wm_overrideredirect(True)
        self.tip.wm_geometry(f"+{x}+{y}")
        try: self.tip.attributes("-topmost", True)
        except Exception: pass
        tk.Label(self.tip, text=self.text, justify="left",
                 bg="#1F2937", fg="#F3F4F6", relief="solid", bd=1,
                 wraplength=self.wrap, font=("Segoe UI", 9),
                 padx=8, pady=6).pack()

    def _hide(self, _e=None):
        self._cancel()
        if self.tip:
            try: self.tip.destroy()
            except Exception: pass
            self.tip = None

def _add_tip(widget, text):
    try: _ToolTip(widget, text)
    except Exception: pass


# ── ⚙ ADVANCED FORMAT SETTINGS (override CAD_BULK_CFG per drawing) ───────────
_cad_adv_visible = False
_cad_adv_frame = ctk.CTkFrame(xs_cad_panel, fg_color=DARK, corner_radius=6)
_cad_adv_fields = {}

# (config key, label, full hover explanation in plain language)
_CAD_ADV_SPEC = [
    ("x_pair_tol",   "X pair tol",
     "Each survey point has TWO numbers in the drawing: a distance and a "
     "level, one above the other. This is how far apart LEFT-RIGHT they may "
     "be and still count as the same point (drawing units).\n"
     "INCREASE if the two rows of numbers are not exactly aligned above "
     "each other.  Default: 1.0"),
    ("y_jitter",     "Y jitter",
     "How much UP-DOWN wobble is allowed between numbers that belong to the "
     "same row (drawing units).\n"
     "INCREASE if a row of numbers is not written on a perfectly straight "
     "line.  Default: 3.0"),
    ("row_gap_min",  "Row gap min",
     "Smallest allowed vertical gap between the DISTANCE row and the LEVEL "
     "row (drawing units). Gaps smaller than this are ignored.\n"
     "Measure the gap in AutoCAD with the DI command if unsure.  Default: 4"),
    ("row_gap_max",  "Row gap max",
     "Largest allowed vertical gap between the DISTANCE row and the LEVEL "
     "row (drawing units).\n"
     "INCREASE if your template has extra rows (like a DATUM line) between "
     "them, making the gap bigger.  Symptom when too small: log says "
     "'Row pairs found: 0'.  Default: 60"),
    ("min_stations", "Min stations",
     "A real cross section must have at least this many survey points. "
     "Smaller groups of numbers (fragments, leftovers) are ignored.\n"
     "LOWER it only if you have very short sections.  Default: 8"),
    ("max_distance", "Max distance",
     "The longest believable distance value in metres. Bigger numbers are "
     "treated as typing mistakes (e.g. 45977 instead of 45.977) and "
     "repaired or dropped.\n"
     "INCREASE for very long cross sections.  Default: 5000"),
    ("start_max",    "Start max",
     "Every cross section must START near distance 0. If the first number "
     "of a group is bigger than this, the group is rejected as a fragment.\n"
     "The small allowance (5) forgives a missed 0.000 station.  Default: 5.01"),
    ("reset_threshold","Reset ≤",
     "When reading a row of tables left to right, a distance that suddenly "
     "DROPS back to this value or less means a NEW cross section begins.\n"
     "Rarely needs changing.  Default: 5.0"),
    ("label_x_pad",  "Label X pad",
     "How far LEFT or RIGHT of the data table to search for the section "
     "name (CH / Chainage / BRIDGE) in drawing units.\n"
     "INCREASE if names appear as 'XS_001' because the label sits far to "
     "the side of the table.  Default: 150"),
    ("label_y_win",  "Label Y win",
     "How far ABOVE or BELOW the distance row to search for the section "
     "name, in drawing units.\n"
     "INCREASE if labels are placed far from the table.  Default: 40"),
    ("bank_y_win",   "Bank Y win",
     "How far ABOVE the table to look for TEBING bank texts. This is "
     "informational only (shown in the log) — markers 4/5 in the XNS file "
     "are detected from the profile slope instead.  Default: 120"),
    ("ghost_frac",   "Ghost frac",
     "Protection against fake data: if MORE than this fraction of a "
     "group's points are out of order, the group is rejected (it is "
     "probably plan-view labels, not a cross section).\n"
     "0.25 means 25%.  Rarely needs changing."),
]

def _cad_adv_build():
    grid = ctk.CTkFrame(_cad_adv_frame, fg_color="transparent")
    grid.pack(fill="x", padx=8, pady=(6,2))
    for i, (key, lbl, hint) in enumerate(_CAD_ADV_SPEC):
        r, c = divmod(i, 2)
        cell = ctk.CTkFrame(grid, fg_color="transparent")
        cell.grid(row=r, column=c, sticky="w", padx=4, pady=2)
        lab = ctk.CTkLabel(cell, text=f"{lbl}:", width=86, anchor="w",
                     font=("Segoe UI",8), text_color=FGMID)
        lab.pack(side="left")
        e = ctk.CTkEntry(cell, fg_color=CARD, border_color=BORDER,
                         text_color=FG, width=56, height=22,
                         font=("Segoe UI",9))
        e.insert(0, str(CAD_BULK_CFG[key]))
        e.pack(side="left", padx=2)
        _cad_adv_fields[key] = e
        _add_tip(lab, hint)
        _add_tip(e, hint)

    # ── Label prefixes: the SIMPLE way to teach the tool new name styles ────
    pref_row = ctk.CTkFrame(_cad_adv_frame, fg_color="transparent")
    pref_row.pack(fill="x", padx=12, pady=(6,2))
    pref_lab = ctk.CTkLabel(pref_row, text="Names start with:", width=100,
                            anchor="w", font=("Segoe UI",9,"bold"),
                            text_color=FG)
    pref_lab.pack(side="left")
    pref_e = ctk.CTkEntry(pref_row, fg_color=CARD, border_color=BORDER,
                          text_color=FG, height=24, font=("Segoe UI",9),
                          placeholder_text="e.g.  SECTION, STA, XSEC")
    pref_e.pack(side="left", fill="x", expand=True, padx=2)
    _cad_adv_fields["label_prefixes"] = pref_e
    _pref_tip = (
        "The EASY way to recognise section names in a new drawing format.\n\n"
        "Type the word(s) that section names START WITH, separated by "
        "commas. Example:\n"
        "    SECTION, STA, XSEC\n"
        "will recognise names like 'SECTION 12', 'STA 1+500', 'XSEC A3'.\n\n"
        "CH, Chainage and BRIDGE are always understood — you only add NEW "
        "words here. Leave empty if not needed.\n"
        "Note: a name must be a word followed by numbers/letters; a bare "
        "number alone cannot be a name (it looks like survey data).")
    _add_tip(pref_lab, _pref_tip)
    _add_tip(pref_e, _pref_tip)

    # pattern fields (full-width)
    _pat_tips = {
        "label_pattern":
            "The pattern used to recognise cross-section NAMES in the "
            "drawing. It already understands: CH 500, CH500, Chainage "
            "500.000, BRIDGE 7 : DOWNSTREAM.\n"
            "To add a new style, append it with a | (OR) symbol. Example — "
            "to also recognise 'SECTION 12':\n"
            "...existing...|\\bSECTION\\s*\\d+",
        "bank_pattern":
            "The text that marks a river bank in the drawing. Default is "
            "TEBING (Malay). Change to BANK for English drawings.\n"
            "Informational only — XNS markers 4/5 come from the profile "
            "slope, not from these texts.",
    }
    for key, lbl in [("label_pattern", "Label regex"),
                     ("bank_pattern",  "Bank regex")]:
        row = ctk.CTkFrame(_cad_adv_frame, fg_color="transparent")
        row.pack(fill="x", padx=12, pady=2)
        lab = ctk.CTkLabel(row, text=f"{lbl}:", width=86, anchor="w",
                     font=("Segoe UI",8), text_color=FGMID)
        lab.pack(side="left")
        e = ctk.CTkEntry(row, fg_color=CARD, border_color=BORDER,
                         text_color=FG, height=22, font=("Consolas",8))
        e.insert(0, CAD_BULK_CFG[key])
        e.pack(side="left", fill="x", expand=True, padx=2)
        _cad_adv_fields[key] = e
        _add_tip(lab, _pat_tips[key])
        _add_tip(e, _pat_tips[key])

    def _reset():
        for key, e in _cad_adv_fields.items():
            e.delete(0, "end")
            if key in CAD_BULK_CFG:
                e.insert(0, str(CAD_BULK_CFG[key]))
    ctk.CTkButton(_cad_adv_frame, text="Reset defaults", command=_reset,
                  height=24, width=110, fg_color=BORDER, hover_color=FGMID,
                  font=("Segoe UI",9)).pack(anchor="e", padx=10, pady=(2,8))

_cad_adv_build()

def _cad_adv_toggle():
    global _cad_adv_visible
    _cad_adv_visible = not _cad_adv_visible
    if _cad_adv_visible:
        _cad_adv_frame.pack(fill="x", padx=12, pady=(0,6),
                            before=_cad_check_btn)
    else:
        _cad_adv_frame.pack_forget()

def _cad_get_cfg():
    """Read overrides from the advanced settings fields.
    Invalid numbers silently fall back to the defaults."""
    cfg = {}
    # "Names start with" prefixes → extra regex alternatives (word + id)
    prefixes_extra = ""
    pe = _cad_adv_fields.get("label_prefixes")
    if pe is not None:
        words = [w.strip() for w in pe.get().split(",") if w.strip()]
        parts = []
        import re as _re
        for w in words:
            if _re.fullmatch(r"[A-Za-z][A-Za-z ]{0,19}", w):
                esc = _re.escape(w).replace(r"\ ", r"\s+")
                parts.append(rf"\b{esc}\s*[A-Za-z]?\d[\w\.\+]*")
        if parts:
            prefixes_extra = "|" + "|".join(parts)

    for key, e in _cad_adv_fields.items():
        raw = e.get().strip()
        if not raw:
            continue
        if key == "label_prefixes":
            continue                       # handled above
        if key in ("label_pattern", "bank_pattern"):
            try:
                import re as _re
                _re.compile(raw)          # validate regex
                cfg[key] = raw
            except Exception:
                pass                       # invalid regex → keep default
        else:
            try:
                val = float(raw)
                if key == "min_stations":
                    val = int(val)
                cfg[key] = val
            except ValueError:
                pass

    if prefixes_extra:
        base = cfg.get("label_pattern", CAD_BULK_CFG["label_pattern"])
        # insert the new alternatives inside the outer (...) group
        if base.startswith("(") and base.endswith(")"):
            cfg["label_pattern"] = base[:-1] + prefixes_extra + ")"
        else:
            cfg["label_pattern"] = "(" + base + prefixes_extra + ")"
    return cfg

ctk.CTkButton(xs_cad_panel,
              text="⚙  ADVANCED FORMAT SETTINGS (show / hide)",
              command=_cad_adv_toggle, height=28, corner_radius=6,
              fg_color=BORDER, hover_color=FGMID,
              font=("Segoe UI",10)).pack(fill="x", padx=12, pady=(0,4))

ctk.CTkLabel(xs_cad_panel,
    text="Tune these when a new drawing format extracts wrongly.\n"
         "Values are in DRAWING UNITS. Hover names match CAD_BULK_CFG.",
    font=("Segoe UI",8), text_color=FGMID,
    justify="left").pack(anchor="w", padx=14, pady=(0,6))

_cad_check_btn = ctk.CTkButton(xs_cad_panel,
              text="🔍  CHECK DRAWING (PREVIEW — WRITES NOTHING)",
              command=_cad_run_check, height=36, corner_radius=6,
              fg_color=ORANGE, hover_color="#B45309",
              font=("Segoe UI",11,"bold"))
_cad_check_btn.pack(fill="x", padx=12, pady=(0,4))

ctk.CTkLabel(xs_cad_panel,
    text="Run this FIRST. It lists every XS it can see (name, points, range)\n"
         "and warns about unnamed tables or unmatched labels.",
    font=("Segoe UI",8), text_color=FGMID,
    justify="left").pack(anchor="w", padx=14, pady=(0,6))

ctk.CTkButton(xs_cad_panel,
              text="⚡  EXTRACT ALL XS FROM DRAWING (ONE CLICK)",
              command=_cad_run_extract_all, height=42, corner_radius=6,
              fg_color=GREEN, hover_color="#15803D",
              font=("Segoe UI",12,"bold")).pack(
    fill="x", padx=12, pady=(0,4))

ctk.CTkLabel(xs_cad_panel,
    text="Scans the ENTIRE drawing automatically — no manual selection needed.\n"
         "Groups text by Y-band, matches CH labels, writes all XS to Excel.",
    font=("Segoe UI",8), text_color=FGMID,
    justify="left").pack(anchor="w", padx=14, pady=(0,4))

# ── Verify: zoom AutoCAD to any extracted XS ─────────────────────────────────
_cad_verify_row = ctk.CTkFrame(xs_cad_panel, fg_color="transparent")
_cad_verify_row.pack(fill="x", padx=12, pady=(0,8))
ctk.CTkLabel(_cad_verify_row, text="Verify:",
             font=("Segoe UI",9,"bold"), text_color=FG).pack(side="left", padx=(0,6))
_cad_verify_var = ctk.StringVar(value="")
_cad_verify_menu = ctk.CTkOptionMenu(_cad_verify_row, variable=_cad_verify_var,
        values=["(run CHECK or EXTRACT first)"],
        fg_color=DARK, button_color=BORDER, button_hover_color=FGMID,
        text_color=FG, width=170, height=26, font=("Segoe UI",9))
_cad_verify_menu.pack(side="left", padx=(0,6))

def _cad_verify_refresh():
    """Fill the dropdown with extracted XS names, unnamed (XS_) first."""
    names = sorted(_cad_xs_locations.keys(),
                   key=lambda n: (not n.startswith("XS_"), n))
    if names:
        _cad_verify_menu.configure(values=names)
        _cad_verify_var.set(names[0])
    else:
        _cad_verify_menu.configure(values=["(run CHECK or EXTRACT first)"])
        _cad_verify_var.set("(run CHECK or EXTRACT first)")

def _cad_show_in_acad():
    """Zoom the AutoCAD view to the selected XS table."""
    import threading
    name = _cad_verify_var.get()
    loc = _cad_xs_locations.get(name)
    if not loc:
        cad_xs_status.configure(
            text="Run CHECK DRAWING or EXTRACT ALL first.", text_color=ORANGE)
        return

    def _run():
        try:
            doc = _cad_connect()
            xmin, ymin, xmax, ymax = loc
            # pad the window so the label above/below is visible too
            pad_x = max((xmax - xmin) * 0.15, 10)
            pad_y = max((ymax - ymin) * 2.0, 30)
            doc.SendCommand(
                f"_.ZOOM _W {xmin-pad_x},{ymin-pad_y} "
                f"{xmax+pad_x},{ymax+pad_y}\n")
            app.after(0, lambda: cad_xs_status.configure(
                text=f"AutoCAD zoomed to [{name}] — check the drawing.",
                text_color=GREEN))
            app.after(0, lambda: _cad_log(
                f"Zoomed AutoCAD to [{name}] at "
                f"X {xmin:.0f}-{xmax:.0f}, Y {ymin:.0f}-{ymax:.0f}"))
        except Exception as e:
            app.after(0, lambda: cad_xs_status.configure(
                text=f"Zoom failed: {e}", text_color=RED))

    threading.Thread(target=_run, daemon=True).start()

_cad_verify_btn = ctk.CTkButton(_cad_verify_row, text="Show in AutoCAD",
              command=_cad_show_in_acad, height=26, width=130,
              fg_color=BLUE, hover_color=BHOVER,
              font=("Segoe UI",9,"bold"))
_cad_verify_btn.pack(side="left")
_add_tip(_cad_verify_btn,
    "Zooms the AutoCAD window to the selected cross section so you can "
    "verify it against the drawing.\n"
    "Unnamed sections (XS_001, XS_002 …) are listed first — these are the "
    "ones whose name label was not recognised, so check those first.")

# ── ⑤ CONVERT EXCEL → TXT + XNS11 ───────────────────────────────────────────
ctk.CTkFrame(xs_cad_panel, fg_color=BORDER, height=1).pack(
    fill="x", padx=12, pady=(4,8))

_sec(xs_cad_panel, "⑤ CONVERT EXCEL → MIKE 11 TXT + XNS11")
ctk.CTkLabel(xs_cad_panel,
    text="Add one Excel file per river. Each sheet = one cross section.\n"
         "Set River and Reach name for each file.",
    font=("Segoe UI",8), text_color=FGMID,
    justify="left").pack(anchor="w", padx=14, pady=(0,4))

# ── Multi-file table ──────────────────────────────────────────────────────────
# Column headers
cad_xl_hdr = ctk.CTkFrame(xs_cad_panel, fg_color="transparent")
cad_xl_hdr.pack(fill="x", padx=14, pady=(0,2))
for txt, w in [("File", 150), ("River", 90), ("Reach", 90)]:
    ctk.CTkLabel(cad_xl_hdr, text=txt, font=("Segoe UI",8),
                 text_color=FGMID, width=w, anchor="w").pack(side="left", padx=1)

_cad_xl_scroll_outer = tk.Frame(xs_cad_panel, bg=BORDER, bd=1, relief="flat", height=120)
_cad_xl_scroll_outer.pack(fill="x", padx=12, pady=(0,4))
_cad_xl_scroll_outer.pack_propagate(False)
_cad_xl_scroll_vsb = tk.Scrollbar(_cad_xl_scroll_outer, orient="vertical")
_cad_xl_scroll_vsb.pack(side="right", fill="y")
_cad_xl_scroll_hsb = tk.Scrollbar(_cad_xl_scroll_outer, orient="horizontal")
_cad_xl_scroll_hsb.pack(side="bottom", fill="x")
_cad_xl_scroll_cv  = tk.Canvas(_cad_xl_scroll_outer, bg=BG, bd=0, highlightthickness=0,
                              yscrollcommand=_cad_xl_scroll_vsb.set,
                              xscrollcommand=_cad_xl_scroll_hsb.set)
_cad_xl_scroll_vsb.config(command=_cad_xl_scroll_cv.yview)
_cad_xl_scroll_hsb.config(command=_cad_xl_scroll_cv.xview)
_cad_xl_scroll_cv.pack(side="left", fill="both", expand=True)
cad_xl_scroll = tk.Frame(_cad_xl_scroll_cv, bg=BG)
_cad_xl_scroll_win = _cad_xl_scroll_cv.create_window((0,0), window=cad_xl_scroll, anchor="nw")
def __cad_xl_scroll_cfg(e, _cv=_cad_xl_scroll_cv, _win=_cad_xl_scroll_win, _f=cad_xl_scroll):
    _cv.configure(scrollregion=_cv.bbox("all"))
    if _f.winfo_reqwidth() < _cv.winfo_width():
        _cv.itemconfig(_win, width=_cv.winfo_width())
cad_xl_scroll.bind("<Configure>", __cad_xl_scroll_cfg)

cad_xl_files = []   # list of {path, river_e, reach_e, frame}

def _cad_xl_add():
    fps = filedialog.askopenfilenames(
        title="Select Excel file(s) — one per river",
        filetypes=(("Excel","*.xlsx *.xls *.xlsm"),("All","*.*")))
    for fp in fps:
        _cad_xl_add_row(fp)

def _cad_xl_add_row(fp, river="", reach=""):
    entry = {"path": fp, "river_e": None, "reach_e": None, "frame": None}

    row_f = tk.Frame(cad_xl_scroll, bg=DARK)
    row_f.pack(fill="x", padx=4, pady=2, ipadx=2, ipady=2)
    entry["frame"] = row_f

    # Remove button
    def _rm():
        row_f.destroy()
        try: cad_xl_files.remove(entry)
        except: pass

    ctk.CTkButton(row_f, text="✕", width=26, height=26,
                  fg_color=RED, hover_color="#991B1B", text_color="white",
                  font=("Segoe UI",11,"bold"),
                  command=_rm).pack(side="right", padx=(2,4), pady=2)

    # Reach entry
    reach_e = ctk.CTkEntry(row_f, placeholder_text="Reach (override)",
                            fg_color=CARD, border_color=BORDER,
                            text_color=FG, width=110, height=24)
    reach_e.pack(side="right", padx=(0,2))
    if reach: reach_e.insert(0, reach)
    entry["reach_e"] = reach_e

    # River entry
    river_e = ctk.CTkEntry(row_f, placeholder_text="River (override)",
                            fg_color=CARD, border_color=BORDER,
                            text_color=FG, width=110, height=24)
    river_e.pack(side="right", padx=(0,2))
    if river: river_e.insert(0, river)
    entry["river_e"] = river_e

    # File label — click to load into XS navigator
    def _load_nav(fp=fp, e=entry):
        river = e["river_e"].get().strip() if e["river_e"] else ""
        _xs_nav_load_from_path(fp, river_hint=river)
        # Highlight selected row
        for xe in cad_xl_files:
            try: xe["frame"].configure(fg_color=DARK)
            except: pass
        try: e["frame"].configure(fg_color=NAV_SEL_BG)
        except: pass

    ctk.CTkButton(row_f,
        text=f"📄 {os.path.basename(fp)}",
        font=("Consolas",9), text_color=FG,
        fg_color="transparent", hover_color=NAV_SEL_BG,
        anchor="w", border_width=0,
        command=_load_nav).pack(side="left", padx=4, fill="x", expand=True)

    cad_xl_files.append(entry)

# Bottom row: summary + add button
cad_xl_bot = ctk.CTkFrame(xs_cad_panel, fg_color="transparent")
cad_xl_bot.pack(fill="x", padx=12, pady=(0,6))
cad_xl_summary = ctk.CTkLabel(cad_xl_bot, text="No files added",
    font=("Consolas",9), text_color=FGMID, anchor="w")
cad_xl_summary.pack(side="left", fill="x", expand=True)
ctk.CTkButton(cad_xl_bot, text="+ Add Excel File(s)",
              command=_cad_xl_add, height=28, width=130,
              fg_color=BLUE, hover_color=BHOVER,
              text_color=FG).pack(side="right")

def _cad_xl_refresh_summary():
    n = len(cad_xl_files)
    cad_xl_summary.configure(
        text=f"{n} file(s) loaded" if n else "No files added",
        text_color=GREEN if n else FGMID)

# Auto-add extracted file when section is first used
def _cad_xl_autofill():
    wp = _cad_state.get("wb_path","")
    if wp and os.path.exists(wp) and not cad_xl_files:
        _cad_xl_add_row(wp)
        _cad_xl_refresh_summary()

# Chainage mode
cad_ch_mode_var = ctk.StringVar(value="sheet_name")
ch_mode_row = ctk.CTkFrame(xs_cad_panel, fg_color="transparent")
ch_mode_row.pack(fill="x", padx=12, pady=(0,2))
ctk.CTkLabel(ch_mode_row, text="Chainage:",
             font=("Segoe UI",9,"bold"), text_color=FG).pack(side="left", padx=(0,8))
ctk.CTkRadioButton(ch_mode_row, text="From sheet name",
    variable=cad_ch_mode_var, value="sheet_name",
    text_color=FG, fg_color=BLUE,
    command=lambda: _cad_ch_mode_toggle()).pack(side="left", padx=(0,10))
ctk.CTkRadioButton(ch_mode_row, text="Fixed interval",
    variable=cad_ch_mode_var, value="interval",
    text_color=FG, fg_color=BLUE,
    command=lambda: _cad_ch_mode_toggle()).pack(side="left")

# ── Bank slope threshold (MIKE markers 4/5 detection) ────────────────────────
_slope_row = ctk.CTkFrame(xs_cad_panel, fg_color="transparent")
_slope_row.pack(fill="x", padx=12, pady=(0,2))
ctk.CTkLabel(_slope_row, text="Bank slope (m/m):",
             font=("Segoe UI",9,"bold"), text_color=FG).pack(side="left", padx=(0,8))
_slope_var = ctk.StringVar(value=str(XS_SLOPE_THRESHOLD))
_slope_e = ctk.CTkEntry(_slope_row, textvariable=_slope_var,
                        fg_color=DARK, border_color=BORDER,
                        text_color=FG, width=64, height=26)
_slope_e.pack(side="left", padx=(0,6))
_slope_status = ctk.CTkLabel(_slope_row, text="markers 4/5 detected at slopes ≥ this",
             font=("Segoe UI",8), text_color=FGMID)
_slope_status.pack(side="left")
_add_tip(_slope_e,
    "Steepness (metres up per metre across) that counts as a river bank "
    "when placing MIKE markers 4 and 5 in the XNS file.\n"
    "0.15 = default, good for natural rivers.\n"
    "LOWER (0.05-0.10) for gentle wide channels.\n"
    "HIGHER (0.3-0.5) for steep engineered channels or noisy survey data.\n"
    "Tip: load a section in the XS preview and watch the green/blue bank "
    "markers move as you change this number.")

def _slope_changed(*_):
    """Live-update the global threshold; refresh the XS preview plot."""
    global XS_SLOPE_THRESHOLD
    try:
        v = float(_slope_var.get())
        if v <= 0: raise ValueError
        XS_SLOPE_THRESHOLD = v
        _slope_status.configure(
            text="markers 4/5 detected at slopes ≥ this", text_color=FGMID)
        try:
            if _xs_nav.get("secs"):
                _xs_nav_show()          # re-render preview with new markers
        except Exception:
            pass
    except ValueError:
        _slope_status.configure(text="invalid number — using previous value",
                                text_color=ORANGE)

_slope_var.trace_add("write", _slope_changed)

# Interval row (shown only when interval mode selected)
cad_ch_interval_row = ctk.CTkFrame(xs_cad_panel, fg_color="transparent")
_ch_int_fields = {}

def _cad_ch_mode_toggle():
    if cad_ch_mode_var.get() == "interval":
        cad_ch_interval_row.pack(fill="x", padx=10, pady=(0,4))
    else:
        cad_ch_interval_row.pack_forget()

# Build interval row
ctk.CTkLabel(cad_ch_interval_row, text="Start ch:",
             font=("Segoe UI",9), text_color=FGMID).pack(side="left")
_e_start = ctk.CTkEntry(cad_ch_interval_row, placeholder_text="0",
    fg_color=CARD, border_color=BORDER, text_color=FG, width=72, height=24)
_e_start.insert(0, "0")
_e_start.pack(side="left", padx=4)
ctk.CTkLabel(cad_ch_interval_row, text="m   Interval:",
             font=("Segoe UI",9), text_color=FGMID).pack(side="left")
_e_int = ctk.CTkEntry(cad_ch_interval_row, placeholder_text="1000",
    fg_color=CARD, border_color=BORDER, text_color=FG, width=72, height=24)
_e_int.insert(0, "1000")
_e_int.pack(side="left", padx=4)
ctk.CTkLabel(cad_ch_interval_row, text="m",
             font=("Segoe UI",9), text_color=FGMID).pack(side="left")
_ch_int_fields["start"] = _e_start
_ch_int_fields["interval"] = _e_int

# Helper to get chainage from sheet name
def _cad_sheet_to_chainage(sheet_name):
    """Extract numeric chainage from sheet name. e.g. CH33000 → 33000.0"""
    import re
    nums = re.findall(r"-?\d+\.?\d*", sheet_name)
    if nums:
        return float(nums[0])
    return None

# Output folder for conversion
_sec(xs_cad_panel, "OUTPUT FOLDER")
cad_conv_out_row = ctk.CTkFrame(xs_cad_panel, fg_color="transparent")
cad_conv_out_row.pack(fill="x", padx=12, pady=(0,6))
cad_conv_out_e = ctk.CTkEntry(cad_conv_out_row,
                               placeholder_text="Select output folder...",
                               fg_color=DARK, border_color=BORDER,
                               text_color=FG, height=28)
cad_conv_out_e.pack(side="left", fill="x", expand=True, padx=(0,6))

def _cad_browse_conv_out():
    d = filedialog.askdirectory(title="Select output folder for TXT/XNS11")
    if d:
        cad_conv_out_e.delete(0, "end")
        cad_conv_out_e.insert(0, d)

ctk.CTkButton(cad_conv_out_row, text="📂", width=32, height=28,
              fg_color=BLUE, hover_color=BHOVER, text_color=FG,
              command=_cad_browse_conv_out).pack(side="right")

cad_conv_status = ctk.CTkLabel(xs_cad_panel, text="",
    font=("Consolas",9,"bold"), text_color=FGMID, wraplength=290)
cad_conv_status.pack(pady=(2,2))

cad_conv_prog = ctk.CTkProgressBar(xs_cad_panel, progress_color=GREEN,
                                    fg_color=DARK, height=8)
cad_conv_prog.pack(fill="x", padx=12, pady=(0,4))
cad_conv_prog.set(0)

def _cad_run_convert():
    """
    Read all sheets from the extracted Excel file,
    treat each sheet as one cross section (sheet name = chainage),
    convert to MIKE 11 TXT + XNS11 using the existing xs_run_conversion engine.
    """
    # Auto-fill from extraction output if table is empty
    if not cad_xl_files:
        _cad_xl_autofill()
    if not cad_xl_files:
        cad_conv_status.configure(
            text="Add Excel file(s) in ⑤ above.", text_color=RED)
        return
    app.after(0, _cad_xl_refresh_summary)

    out_dir = cad_conv_out_e.get().strip()
    if not out_dir or not os.path.isdir(out_dir):
        cad_conv_status.configure(
            text="Select output folder.", text_color=RED)
        return

    cad_conv_status.configure(text="CONVERTING...", text_color=ORANGE)
    cad_conv_prog.set(0)

    def _run():
        try:
            # Build reach list — each sheet is one reach
            all_sections = []
            ch_mode = cad_ch_mode_var.get()
            try:
                ch_start    = float(_ch_int_fields["start"].get())
                ch_interval = float(_ch_int_fields["interval"].get())
            except:
                ch_start    = 0.0
                ch_interval = 1000.0

            xs_index = 0   # global XS counter for interval mode
            n_files  = len(cad_xl_files)

            for fi, file_entry in enumerate(cad_xl_files):
                wb_path = file_entry["path"]
                river   = (file_entry["river_e"].get().strip()
                           or os.path.splitext(os.path.basename(wb_path))[0])
                reach   = file_entry["reach_e"].get().strip() or "REACH"

                if not os.path.exists(wb_path):
                    app.after(0, lambda p=wb_path: cad_conv_status.configure(
                        text=f"File not found: {os.path.basename(p)}", text_color=RED))
                    continue

                wb = openpyxl.load_workbook(wb_path, read_only=True, data_only=True)
                sheets = [s for s in wb.sheetnames
                          if s.lower() not in ("sheet","sheet1")]
                if not sheets: sheets = wb.sheetnames
                wb.close()

                total = len(sheets)
                for i, sheet_name in enumerate(sheets):
                    app.after(0, lambda s=sheet_name, fi=fi, i=i:
                              cad_conv_status.configure(
                        text=f"File {fi+1}/{n_files}  Sheet: {s} ({i+1}/{total})",
                        text_color=ORANGE))

                    secs = xs_read_excel_sheet(wb_path, sheet_name, river, reach)

                    for sec in secs:
                        if ch_mode == "sheet_name":
                            ch = _cad_sheet_to_chainage(sheet_name)
                            sec["chainage_label"] = (
                                f"{ch:.0f}" if ch is not None else sheet_name)
                        else:
                            sec["chainage_label"] = (
                                f"{ch_start + xs_index * ch_interval:.0f}")
                        xs_index += 1

                    all_sections.extend(secs)
                    app.after(0, lambda v=(xs_index)/(max(n_files*5,1)):
                              cad_conv_prog.set(min(v*0.5, 0.5)))

            if not all_sections:
                app.after(0, lambda: cad_conv_status.configure(
                    text="No valid XS data found in Excel.", text_color=RED))
                return

            # Write outputs
            out_txt = os.path.join(out_dir, "CAD_CrossSections.txt")
            out_xns = os.path.join(out_dir, "CAD_CrossSections.xns11")

            txt_content = xs_to_mike11_txt(
                all_sections, river, reach, 0, 999999, 1000)
            with open(out_txt, "w") as f:
                f.write(txt_content)
            app.after(0, lambda: cad_conv_prog.set(0.8))

            ok_xns, xns_msg = xs_to_xns11(all_sections, river, reach, out_xns)
            app.after(0, lambda: cad_conv_prog.set(1.0))

            # Update XS list for preview
            app.after(0, lambda: xs_list_lb.delete(0, "end"))
            for s in all_sections:
                app.after(0, lambda lbl=s["chainage_label"]:
                          xs_list_lb.insert("end", f"{lbl}  [CAD]"))
            _dem_inject_preview(all_sections)

            # Show TXT preview
            app.after(0, lambda: [
                xs_preview_box.configure(state="normal"),
                xs_preview_box.delete("1.0", "end"),
                xs_preview_box.insert("end",
                    txt_content[:4000] +
                    ("\n... (truncated)" if len(txt_content)>4000 else "")),
                xs_preview_box.configure(state="disabled"),
            ])

            msg = (f"✅ {len(all_sections)} XS from {total} sheets\n"
                   f"📄 {os.path.basename(out_txt)}\n"
                   f"{'✅' if ok_xns else '⚠️ '} {xns_msg}")
            app.after(0, lambda: cad_conv_status.configure(
                text=msg, text_color=GREEN))
            agent_say(f"✅ CAD→MIKE11 conversion complete.\n{msg}")

        except Exception as e:
            traceback.print_exc()
            app.after(0, lambda: cad_conv_status.configure(
                text=f"Error: {e}", text_color=RED))

    threading.Thread(target=_run, daemon=True).start()

def xs_read_excel_sheet(filepath, sheet_name, river_name, reach_name):
    """
    Read a single sheet from an Excel file.
    Column A = Distance (offset), Column B = RL (elevation).
    Sheet name = chainage label.
    Returns list of section dicts for xs_to_mike11_txt.
    """
    # Bank markers are now detected from the profile geometry (slope method)
    # inside xs_detect_markers — no offsets are read from Excel or cache.
    m8_off = m16_off = None

    wb = openpyxl.load_workbook(filepath, read_only=True, data_only=True)
    ws = wb[sheet_name]
    x_pts, z_pts = [], []
    first_row = True
    for row in ws.iter_rows(values_only=True):
        if first_row:
            first_row = False
            if row[0] is not None and not isinstance(row[0], (int, float)):
                continue
        if len(row) >= 2 and isinstance(row[0], (int,float)) and isinstance(row[1], (int,float)):
            x_pts.append(float(row[0]))
            z_pts.append(float(row[1]))
    wb.close()

    if len(x_pts) < 2:
        return []
    return [{
        "chainage_label": str(sheet_name).strip(),
        "x": x_pts,
        "z": z_pts,
        "river_name": river_name,
        "reach_name":  reach_name,
        "marker8_offset":  m8_off,
        "marker16_offset": m16_off,
    }]

ctk.CTkButton(xs_cad_panel,
              text="▶  CONVERT EXCEL → MIKE 11 TXT + XNS11",
              command=_cad_run_convert, height=42, corner_radius=6,
              fg_color=GREEN, hover_color="#15803D",
              font=("Segoe UI",12,"bold")).pack(
    fill="x", padx=12, pady=(0,8))

# ── LAUNCH ───────────────────────────────────────────────────────────────────
_xs_switch_source("cad")   # show AutoCAD panel by default
# app.mainloop()  # removed - embedded page, driven by the main app's mainloop
