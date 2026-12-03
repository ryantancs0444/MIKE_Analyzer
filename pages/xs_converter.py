"""
pages/xs_converter.py
Thin wrapper embedding pages_impl/xs_converter_impl.py (originally a standalone
script that created its own `ctk.CTk()` root window) as a page in the MIKE
Analyzer desktop app.

xs_converter_impl.py is a large, mostly-procedural module: it builds its
entire UI directly at import time onto a module-level `app` variable. Rather
than risk a large mechanical refactor of ~4700 lines (which could easily
corrupt multi-line strings / docstrings if done via blind re-indentation),
this wrapper hands the module a parent container *before* the first import,
via a `builtins` attribute the module reads once at import time. Python only
executes a module's top-level code on its *first* import, so this page must
only be instantiated once (which matches how every other page in this app is
already instantiated once at startup).
"""

import builtins
import customtkinter as ctk


class XSConverterPage(ctk.CTkFrame):
    def __init__(self, parent, state, app=None):
        super().__init__(parent, fg_color="transparent")
        self.state_obj = state
        self.app = app

        # Hand the implementation module its parent container BEFORE first
        # import - its module-level code reads builtins._XSC_PARENT once.
        builtins._XSC_PARENT = self
        from pages_impl import xs_converter_impl as _impl
        self._impl = _impl
        # _impl.app_root is already packed into `self` by the module itself.

    def on_show(self):
        pass
