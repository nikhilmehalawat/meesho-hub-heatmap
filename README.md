# Meesho Lat/Long Heatmap

Interactive, Snap Map-style heatmap of hub / seller locations, built with Streamlit + Folium (Leaflet).
**Runs fully from this repo.** The base map, libraries and boundaries are all bundled. There are no CDN, tile-server or API calls at runtime.

## Features
- Dark glowing heatmap that re-clusters as you zoom in and out
- Clickable markers (code, coordinates, Google Maps link), clustered when zoomed out
- Offline OpenStreetMap base maps: **Dark**, **Light**, **Street**, with English labels
- India shown as per the official Survey of India boundary (full J&K and Ladakh incl. PoK, Gilgit-Baltistan and Aksai Chin), with state/UT borders. De facto LoC/LAC lines and Pakistani/Chinese region labels are removed from the base map data.
- Ruler tool on the map that measures distance (km) and area
- Shows a fixed dataset: the hubs in `data/Lat long Delhi Hubs Dec 2026.xlsx` plus the **PCDA warehouse** (`WAREHOUSES` in `app.py`). Viewers can't upload other data.
- Tile under the map: average **road** distance from all hubs to each warehouse (hover for average drive time)

## Run locally (Windows)
```
cd C:\Projects\Meesho_lat_long
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
streamlit run app.py
```
To change the data, replace `data/Lat long Delhi Hubs Dec 2026.xlsx` (same columns: `HubCode`, `Latitude`, `Longitude`) or change `DATA_FILE` in `app.py`.

## Deploy to Streamlit Community Cloud
1. Push this repo to GitHub.
2. On share.streamlit.io, create a new app pointing to `app.py`.
3. `.streamlit/config.toml` turns on static file serving, so `static/` is served at `/app/static/`.
4. The hub file **is committed** (the app shows exactly that data), so **keep the GitHub repo private**. After deploying, check who can view the app in its sharing settings on Streamlit Community Cloud.

## Road distances
Road distances are **precomputed** (OpenStreetMap roads via the public OSRM server, car, no live traffic) and stored in `data/road_distances.csv`, so the app needs no internet.
Warehouses and the data file are set in `config.py`. After adding a warehouse or changing the hub file, run (on a machine with internet):
```
python scripts\road_distances.py
```
then commit the updated CSV. Until then, the app shows a warning in place of that warehouse's tile.

## How the offline map works
| Path | What |
|---|---|
| `static/vendor/` | Leaflet, plugins, jQuery, protomaps-leaflet, pmtiles JS (pinned copies, licenses included) |
| `static/basemap/india_basemap.pmtiles.NNN` | OpenStreetMap vector tiles (Protomaps), split into < 95 MB parts for GitHub |
| `static/basemap/manifest.json`, `coverage.json` | Part list + which areas have which detail |
| `data/boundaries/` | Survey of India outline + state/UT borders (via DataMeet) |
| `offline_map.py` | Rewrites all JS/CSS to local copies; renders the vector base map |

Detail levels in the base map:
- zoom 0–6: South Asia
- zoom 7–8: India
- zoom 9–13: the states with data + their neighbours (Delhi, UP, Haryana, Punjab, Chandigarh, HP, Uttarakhand, Rajasthan, MP, Chhattisgarh, Jharkhand, Bihar)

Beyond a region's detail level the map over-zooms (stays visible, gets less detailed).

### Rebuilding / updating the base map
Only needed to refresh OpenStreetMap data or change the covered states.
```
python scripts\get_basemap.py      # downloads cut-outs of the daily Protomaps build into build\raw\ (asks before downloading)
python scripts\build_basemap.py    # merge + India boundary fix + split  -> static\basemap\
```
(`scripts\get_basemap.ps1` does the same as the first step, where PowerShell is allowed.)
To change the covered area, regenerate `scripts/regions/detail_cover_z8.geojson` and `static/basemap/coverage.json`.

## Data & licences
- Map data © OpenStreetMap contributors (ODbL), tiles built by Protomaps.
- India boundaries: Survey of India, via DataMeet (CC-BY-SA 2.5 / ODbL).
- JS libraries: see `static/vendor/LICENSE.*`.
