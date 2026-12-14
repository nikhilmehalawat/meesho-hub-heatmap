"""
Precompute road distances from every hub to every warehouse -> data/road_distances.csv
Run this (on a machine with internet) whenever the hub file or WAREHOUSES in config.py change:

    python scripts\\road_distances.py

Uses the public OSRM demo server (OpenStreetMap roads, car profile, no live traffic).
It is meant for light use: one request per 100 hubs per warehouse, run occasionally.
The app itself never calls OSRM - it only reads the CSV.
"""
import json
import sys
import time
import urllib.request
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from config import DATA_FILE, ROAD_FILE, WAREHOUSES  # noqa: E402

OSRM = "https://router.project-osrm.org/table/v1/driving/"
BATCH = 100


def main():
    hubs = pd.read_excel(DATA_FILE)
    rows = []
    for w in WAREHOUSES:
        for i in range(0, len(hubs), BATCH):
            part = hubs.iloc[i:i + BATCH]
            coords = [(w["lon"], w["lat"])] + list(zip(part.Longitude, part.Latitude))
            url = OSRM + ";".join(f"{lo:.6f},{la:.6f}" for lo, la in coords) + \
                "?sources=0&annotations=distance,duration"
            req = urllib.request.Request(url, headers={"User-Agent": "meesho-hub-heatmap/1.0"})
            res = json.loads(urllib.request.urlopen(req, timeout=60).read())
            if res.get("code") != "Ok":
                sys.exit(f"OSRM error for {w['code']}: {res}")
            dist, dur = res["distances"][0][1:], res["durations"][0][1:]
            for (_, h), d, t in zip(part.iterrows(), dist, dur):
                rows.append({"HubCode": h.HubCode, "Latitude": h.Latitude, "Longitude": h.Longitude,
                             "warehouse": w["code"],
                             "road_km": round(d / 1000, 2) if d is not None else None,
                             "drive_min": round(t / 60, 1) if t is not None else None})
            time.sleep(1)   # be polite to the shared demo server
        print(f"{w['code']}: done")
    out = pd.DataFrame(rows)
    out.to_csv(ROAD_FILE, index=False)
    print(out.groupby("warehouse")[["road_km", "drive_min"]].mean().round(1))
    print(f"wrote {ROAD_FILE}")


if __name__ == "__main__":
    main()
