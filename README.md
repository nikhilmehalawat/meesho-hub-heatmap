# Meesho Lat/Long Heatmap

Interactive, Snap Map-style heatmap of hub / seller locations, built with Streamlit + Folium (Leaflet).

## Features
- Dark glowing heatmap that re-clusters as you zoom in and out
- Clickable markers (code, coordinates, Google Maps link), clustered when zoomed out
- Layer toggle for the heatmap and markers; dark, light, satellite and street (OpenStreetMap) base maps
- India shown as per the official Survey of India boundary (full J&K and Ladakh), with state/UT borders
- Street map uses OpenStreetMap tiles with India boundary corrections applied in the browser by [`@india-boundary-corrector/leaflet-layer`](https://www.npmjs.com/package/@india-boundary-corrector/leaflet-layer) (Unlicense). OpenStreetMap's tile servers are for light use; for heavy public traffic switch to a commercial OSM tile provider.
- Ruler tool on the map that measures distance (km) and area
- Calculator for the straight-line distance between any two points, plus a nearest-neighbour table you can download as CSV
- Upload any `.xlsx` or `.csv` with `Latitude` and `Longitude` columns. An optional `HubCode` or ID column is used as the label, and numeric columns can weight the heat.

## Run locally (Windows)
```powershell
cd C:\Projects\Meesho_lat_long
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
streamlit run app.py
```
Put data files in `data/`, or upload one from the sidebar.

## Deploy to Streamlit Community Cloud
1. Push this repo to GitHub.
2. On share.streamlit.io, create a new app pointing to `app.py`.
3. Data files are **git-ignored** by default because they hold internal locations. On the hosted app, use the sidebar uploader. If you want the data bundled, remove the data lines from `.gitignore`, and keep the repo private.
