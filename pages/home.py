import customtkinter as ctk

MODULES = [
    ("\U0001F4C1", "File Manager", "Load res1d/res11, xns11, dfs0/1/2, dfsu, or Excel/CSV files."),
    ("\U0001F333", "Element Browser", "Browse nodes, reaches, and catchments in a loaded result file."),
    ("\U0001F4C8", "Time Series", "Plot time series for any element/quantity combination."),
    ("\U0001F4CA", "Statistics", "Min/max/mean/std summary tables for selected series."),
    ("\U0001F30A", "Longitudinal Profile", "Design water-level profile: bridges, POIs, ARI scenarios."),
    ("\U0001F309", "Flow Capacity", "Bank-overtopping classification along a reach."),
    ("\U0001F4E4", "Export", "Combine results into an Excel workbook."),
    ("\U0000270F", "XNS Editor", "View/edit cross-section marker levels."),
    ("\U0001F5FA", "DFS Explorer", "Browse dfs0/dfs2/dfsu items and grids."),
    ("\U0001F6E0", "Drainage Shapes", "Generate open-channel/conduit cross-section shapes for model input."),
    ("\U0001F4D0", "XS Converter", "Extract cross-sections from DEM/AutoCAD, export MIKE 11 TXT + XNS11."),
]


class HomePage(ctk.CTkFrame):
    def __init__(self, parent, state, app=None):
        super().__init__(parent, fg_color="transparent")
        self.state_obj = state
        self.app = app

        ctk.CTkLabel(self, text="MIKE Results Analyzer",
                     font=ctk.CTkFont(size=26, weight="bold")).pack(anchor="w", padx=6, pady=(6, 0))
        ctk.CTkLabel(self, text="Desktop edition - no browser, no launcher, no bundled Python.",
                     font=ctk.CTkFont(size=13), text_color="gray60").pack(anchor="w", padx=6, pady=(0, 18))

        grid = ctk.CTkFrame(self, fg_color="transparent")
        grid.pack(fill="both", expand=True, padx=6)
        for i in range(3):
            grid.grid_columnconfigure(i, weight=1, uniform="a")

        for i, (icon, name, desc) in enumerate(MODULES):
            r, c = divmod(i, 3)
            card = ctk.CTkFrame(grid, corner_radius=12)
            card.grid(row=r, column=c, padx=8, pady=8, sticky="nsew")
            ctk.CTkLabel(card, text=icon, font=ctk.CTkFont(size=28)).pack(pady=(16, 4))
            ctk.CTkLabel(card, text=name, font=ctk.CTkFont(size=15, weight="bold")).pack()
            ctk.CTkLabel(card, text=desc, font=ctk.CTkFont(size=11), text_color="gray60",
                         wraplength=220, justify="center").pack(padx=12, pady=(4, 10))
            ctk.CTkButton(card, text="Open", width=100,
                          command=lambda n=name: self.app.show_page(n)).pack(pady=(0, 14))

    def on_show(self):
        pass
