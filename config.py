"""Shared settings for the app and the helper scripts."""
from pathlib import Path

ROOT = Path(__file__).parent
DATA_DIR = ROOT / "data"
DATA_FILE = DATA_DIR / "Lat long Delhi Hubs Dec 2026.xlsx"
# Road distances hub <-> warehouse, precomputed with OSRM by scripts/road_distances.py
ROAD_FILE = DATA_DIR / "road_distances.csv"

# Meesho warehouses shown on the map (not part of the heatmap). status: "existing" or "prospective".
# Add more as dict(code=..., name=..., lat=..., lon=..., status=...), then run:
#     python scripts/road_distances.py
WAREHOUSES = [
    dict(code="PCDA", name="PCDA Warehouse", lat=28.67514566649962, lon=77.60626573438977, status="existing"),
    # prospective sites
    dict(code="Farrukhnagar", name="Farrukhnagar Warehouse", lat=28.475888, lon=76.807516, status="prospective"),
    dict(code="Greater Noida", name="Greater Noida Warehouse", lat=28.542341602337746, lon=77.46407077346691, status="prospective"),
    dict(code="Dadri", name="Dadri Warehouse", lat=28.57083011384951, lon=77.57345300638781, status="prospective"),
    dict(code="Kundli", name="Kundli Warehouse", lat=28.9016255869133, lon=77.0702511426211, status="prospective"),
    dict(code="Rai", name="Rai Warehouse", lat=28.935028934897755, lon=77.08761496961007, status="prospective"),
    dict(code="Noida", name="Noida Warehouse", lat=28.60435408327671, lon=77.36499984573936, status="prospective"),
]
