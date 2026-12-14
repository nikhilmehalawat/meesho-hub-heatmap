"""Shared settings for the app and the helper scripts."""
from pathlib import Path

ROOT = Path(__file__).parent
DATA_DIR = ROOT / "data"
DATA_FILE = DATA_DIR / "Lat long Delhi Hubs Dec 2026.xlsx"
# Road distances hub <-> warehouse, precomputed with OSRM by scripts/road_distances.py
ROAD_FILE = DATA_DIR / "road_distances.csv"

# Existing Meesho warehouses: always shown on the map (not part of the heatmap).
# Add more as dict(code=..., name=..., lat=..., lon=...), then run:  python scripts/road_distances.py
WAREHOUSES = [
    dict(code="PCDA", name="PCDA Warehouse", lat=28.67514566649962, lon=77.60626573438977),
]
