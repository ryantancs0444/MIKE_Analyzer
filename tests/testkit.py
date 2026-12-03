"""Helpers for the scripted tests: puts mike_ctk on sys.path, runs app.py without
starting the main loop, stubs modal dialogs, loads files, screenshots the app window.

Run the tests with the pinned build venv (it has every package the app needs), e.g.
    ..\MIKE_Analyzer_build\venv\Scripts\python.exe tests\test_logic.py
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
APP_DIR = os.path.dirname(HERE)

sys.dont_write_bytecode = True
if APP_DIR not in sys.path:
    sys.path.insert(0, APP_DIR)


def app_namespace(name="mike_app"):
    """Execute app.py without running main(); returns its globals."""
    src = os.path.join(APP_DIR, "app.py")
    ns = {"__name__": name, "__file__": src, "__builtins__": __builtins__}
    with open(src, encoding="utf-8") as f:
        exec(compile(f.read(), src, "exec"), ns)
    return ns


# ── scripted GUI test helpers ────────────────────────────────────────────────

class DialogRecorder:
    """Replaces modal dialogs so scripted tests never block."""

    def __init__(self):
        self.messages = []          # (kind, title, message)
        self.next_dir = None        # returned by askdirectory
        self.next_save = None       # returned by asksaveasfilename / pick_save_path

    def install(self, *page_modules):
        import tkinter.filedialog as fd
        import tkinter.messagebox as mb
        import ui_widgets

        def err(parent, title, message):
            self.messages.append(("error", title, message))

        def info(parent, title, message):
            self.messages.append(("info", title, message))

        mb.showerror = lambda title=None, message=None, **k: self.messages.append(("error", title, message))
        mb.showinfo = lambda title=None, message=None, **k: self.messages.append(("info", title, message))
        mb.askyesno = lambda title=None, message=None, **k: (self.messages.append(("ask", title, message)), True)[1]
        fd.askdirectory = lambda **k: self.next_dir or ""
        fd.asksaveasfilename = lambda **k: self.next_save or ""
        ui_widgets.show_error, ui_widgets.show_info = err, info
        ui_widgets.pick_save_path = lambda default_name, filetypes: self.next_save or ""
        for m in page_modules:
            for attr, fn in (("show_error", err), ("show_info", info),
                             ("pick_save_path", ui_widgets.pick_save_path)):
                if hasattr(m, attr):
                    setattr(m, attr, fn)
        return self


def load_files(app, paths):
    from utils.loaders import load_file
    names = []
    for p in paths:
        fd = load_file(str(p))
        if fd.get("error"):
            raise RuntimeError(f"{p}: {fd['error']}")
        names.append(app.state_obj.add_file(fd))
    return names


def _grab_png(hwnd, x, y, w, h, path):
    """Render ONLY the app window (PrintWindow, so other windows on the desktop
    are never captured) and crop the (x, y, w, h) client-relative region."""
    import ctypes
    import struct
    import zlib
    from ctypes import wintypes

    user32, gdi32 = ctypes.windll.user32, ctypes.windll.gdi32
    gdi32.CreateCompatibleBitmap.restype = wintypes.HANDLE
    gdi32.SelectObject.restype = wintypes.HANDLE
    gdi32.CreateCompatibleDC.restype = wintypes.HANDLE
    user32.GetDC.restype = wintypes.HANDLE
    rect = wintypes.RECT()
    user32.GetClientRect(wintypes.HWND(hwnd), ctypes.byref(rect))
    cw, ch = rect.right, rect.bottom
    screen = user32.GetDC(None)
    mem = gdi32.CreateCompatibleDC(wintypes.HANDLE(screen))
    full = gdi32.CreateCompatibleBitmap(wintypes.HANDLE(screen), cw, ch)
    gdi32.SelectObject(wintypes.HANDLE(mem), wintypes.HANDLE(full))
    user32.PrintWindow(wintypes.HWND(hwnd), wintypes.HANDLE(mem), 1 | 2)   # client area, full content
    crop = gdi32.CreateCompatibleDC(wintypes.HANDLE(screen))
    bmp = gdi32.CreateCompatibleBitmap(wintypes.HANDLE(screen), w, h)
    gdi32.SelectObject(wintypes.HANDLE(crop), wintypes.HANDLE(bmp))
    gdi32.BitBlt(wintypes.HANDLE(crop), 0, 0, w, h, wintypes.HANDLE(mem), x, y, 0x00CC0020)
    gdi32.DeleteObject(wintypes.HANDLE(full))
    gdi32.DeleteDC(wintypes.HANDLE(mem))
    mem = crop

    class BITMAPINFOHEADER(ctypes.Structure):
        _fields_ = [("biSize", wintypes.DWORD), ("biWidth", wintypes.LONG), ("biHeight", wintypes.LONG),
                    ("biPlanes", wintypes.WORD), ("biBitCount", wintypes.WORD), ("biCompression", wintypes.DWORD),
                    ("biSizeImage", wintypes.DWORD), ("biXPelsPerMeter", wintypes.LONG),
                    ("biYPelsPerMeter", wintypes.LONG), ("biClrUsed", wintypes.DWORD),
                    ("biClrImportant", wintypes.DWORD)]

    bih = BITMAPINFOHEADER(ctypes.sizeof(BITMAPINFOHEADER), w, -h, 1, 32, 0, 0, 0, 0, 0, 0)
    buf = ctypes.create_string_buffer(w * h * 4)
    gdi32.GetDIBits(wintypes.HANDLE(mem), wintypes.HANDLE(bmp), 0, h, buf, ctypes.byref(bih), 0)
    gdi32.DeleteObject(wintypes.HANDLE(bmp))
    gdi32.DeleteDC(wintypes.HANDLE(mem))
    user32.ReleaseDC(None, wintypes.HANDLE(screen))

    raw = buf.raw
    rows = bytearray()
    for r in range(h):
        line = raw[r * w * 4:(r + 1) * w * 4]
        rows.append(0)
        px = bytearray(w * 3)
        px[0::3], px[1::3], px[2::3] = line[2::4], line[1::4], line[0::4]
        rows += px

    def chunk(tag, data):
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    png = (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
           + chunk(b"IDAT", zlib.compress(bytes(rows), 6)) + chunk(b"IEND", b""))
    with open(path, "wb") as f:
        f.write(png)


def screenshot(widget, path):
    import ctypes
    import time
    top = widget.winfo_toplevel()
    for _ in range(3):
        top.update()
        time.sleep(0.25)
    hwnd = ctypes.windll.user32.GetParent(top.winfo_id()) or top.winfo_id()
    pt = (ctypes.c_long * 2)(0, 0)
    ctypes.windll.user32.ClientToScreen(hwnd, pt)
    x, y = widget.winfo_rootx() - pt[0], widget.winfo_rooty() - pt[1]
    w, h = widget.winfo_width(), widget.winfo_height()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    _grab_png(hwnd, x, y, w, h, path)
    return path
