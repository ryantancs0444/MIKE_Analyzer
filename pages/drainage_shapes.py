"""
pages/drainage_shapes.py
Thin wrapper embedding pages_impl/drainage_shapes_impl.DrainageApp (originally
a standalone CTk root window, converted to a CTkFrame) as a page in the
MIKE Analyzer desktop app.
"""

import customtkinter as ctk
from pages_impl.drainage_shapes_impl import DrainageApp


class DrainageShapesPage(ctk.CTkFrame):
    def __init__(self, parent, state, app=None):
        super().__init__(parent, fg_color="transparent")
        self.state_obj = state
        self.app = app

        self.impl = DrainageApp(self, state=state, app=app)
        self.impl.pack(fill="both", expand=True)

    def on_show(self):
        pass
