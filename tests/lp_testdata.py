"""Synthetic profile data for the headless LP tests (no MIKE files or pythonnet needed)."""
import numpy as np
import pandas as pd

SERIES = [("2 ARI", 1.2), ("5 ARI", 1.6), ("10 ARI", 1.9), ("20 ARI", 2.1), ("50 ARI", 2.4), ("100 ARI", 2.7),
          ("200 ARI", 3.0), ("100 ARI + CCF", 3.1), ("200 ARI + CCF", 3.3)]


def make_df(step: float = 100.0, length: float = 6000.0) -> pd.DataFrame:
    x = np.arange(0, length + 1, step)
    bed = 20 - x * 0.0016 + 0.3 * np.sin(x / 500)
    df = pd.DataFrame(index=pd.Index(x, name="Chainage_m"))
    for name, h in SERIES:
        df[name] = bed + h + 0.15 * np.sin(x / 900)
    df["River Bed Level"] = bed
    df["Left Bank Level"] = bed + 3.2 + 0.2 * np.sin(x / 700)
    df["Right Bank Level"] = bed + 3.0 + 0.2 * np.cos(x / 650)
    return df


BRIDGES = [{"name": "Bridge A", "m": 1800.0}, {"name": "Bridge B", "m": 4200.0}]
SETTLEMENTS = [{"name": "Kg Sulum", "m": 1200.0, "type": "kampung", "note": "5 houses"},
               {"name": "Pekan", "m": 3000.0, "type": "town", "note": ""},
               {"name": "Jln Utama", "m": 4800.0, "type": "road", "note": "FL 12.3"},
               {"name": "Old", "m": 5400.0, "type": "poi", "note": ""}]
REF_LINES = [{"kind": "h", "value": 25.0, "label": "Design level"},
             {"kind": "v", "value": 3000.0, "label": "Confluence"}]
BOUNDARIES = [{"reach": "A", "start_m": 0.0, "end_m": 2500.0}, {"reach": "B", "start_m": 2500.0, "end_m": 6000.0}]
