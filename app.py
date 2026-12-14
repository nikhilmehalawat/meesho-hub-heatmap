"""
Meesho Hub / Seller Heatmap — Snap Map style
Run locally:  streamlit run app.py
"""
from math import radians, sin, cos, asin, sqrt
from pathlib import Path

import folium
import pandas as pd
import streamlit as st
from folium.plugins import Fullscreen, HeatMap, MarkerCluster, MeasureControl
from streamlit_folium import st_folium

from config import DATA_FILE, ROAD_FILE, WAREHOUSES
from offline_map import OfflineBasemap, basemap_manifest, localize

st.set_page_config(page_title="Meesho Hub Heatmap", page_icon="🗺️", layout="wide")

DELHI_NCR_CENTER = (28.6139, 77.2090)

INDIA_BOUNDS = [[6.75, 68.1], [37.1, 97.4]]  # Survey of India outline extent

# Snap Map-like glow: cool blue at low density -> hot red/yellow at peaks
SNAP_GRADIENT = {0.2: "#2b5cff", 0.4: "#7a2bff", 0.6: "#ff2bd6", 0.8: "#ff6a00", 1.0: "#fff200"}

_ATTR = ("&copy; OpenStreetMap contributors &middot; Protomaps &middot; "
         "Boundaries: Survey of India &middot; DataMeet")
# Offline vector basemaps (Protomaps flavors) + colours for our Survey-of-India overlay.
BASEMAPS = {
    "Dark": dict(flavor="dark", outline="#c8c8d0", states="#8a8a94"),
    "Light": dict(flavor="white", outline="#55555c", states="#a0a0a8"),
    "Street": dict(flavor="light", outline="#8a5c9e", states="#b493c4"),
}

# Official India boundary as per Survey of India (incl. full J&K, Ladakh incl. Gilgit-Baltistan
# & Aksai Chin, Arunachal Pradesh). Bundled, simplified GeoJSON in data/boundaries/.
BND_DIR = Path(__file__).parent / "data" / "boundaries"


@st.cache_data
def load_boundary(name: str) -> dict:
    import json
    return json.loads((BND_DIR / name).read_text())


# ---------------------------------------------------------------- data
def _find_col(cols, candidates):
    low = {c.lower().strip(): c for c in cols}
    for cand in candidates:
        if cand in low:
            return low[cand]
    return None


def normalise(df: pd.DataFrame) -> pd.DataFrame:
    lat = _find_col(df.columns, ["latitude", "lat"])
    lon = _find_col(df.columns, ["longitude", "long", "lon", "lng"])
    if not lat or not lon:
        raise ValueError(f"Could not find latitude/longitude columns. Found: {list(df.columns)}")
    code = _find_col(df.columns, ["hubcode", "hub_code", "hub", "seller_id", "sellerid", "code", "name", "id"])
    out = pd.DataFrame({
        "code": df[code].astype(str) if code else [f"Point {i+1}" for i in range(len(df))],
        "lat": pd.to_numeric(df[lat], errors="coerce"),
        "lon": pd.to_numeric(df[lon], errors="coerce"),
    })
    # keep any extra columns for popups
    extras = [c for c in df.columns if c not in {lat, lon, code}]
    for c in extras:
        out[c] = df[c].values
    out = out.dropna(subset=["lat", "lon"])
    # drop points obviously outside India (bad data)
    in_india = out["lat"].between(6, 38) & out["lon"].between(68, 98)
    return out[in_india].reset_index(drop=True), int((~in_india).sum())


@st.cache_data
def read_file(name: str, data: bytes):
    import io
    if name.lower().endswith(".csv"):
        df = pd.read_csv(io.BytesIO(data))
    else:
        df = pd.read_excel(io.BytesIO(data))
    return normalise(df)


def haversine_km(lat1, lon1, lat2, lon2):
    lat1, lon1, lat2, lon2 = map(radians, (lat1, lon1, lat2, lon2))
    a = sin((lat2 - lat1) / 2) ** 2 + cos(lat1) * cos(lat2) * sin((lon2 - lon1) / 2) ** 2
    return 6371.0088 * 2 * asin(sqrt(a))


# ---------------------------------------------------------------- sidebar
st.sidebar.title("🗺️ Heatmap controls")

# Fixed dataset: only the hubs in this file (plus WAREHOUSES) are shown. No upload option.
try:
    df, _ = read_file(DATA_FILE.name, DATA_FILE.read_bytes())
    src_name = DATA_FILE.name
except Exception as e:
    st.error(f"Could not read {DATA_FILE.name}: {e}")
    st.stop()

st.sidebar.subheader("Layers")
show_heat = st.sidebar.toggle("Heatmap", value=True)
show_markers = st.sidebar.toggle("Clickable markers", value=True)
cluster_markers = st.sidebar.toggle("Cluster markers when zoomed out", value=True, disabled=not show_markers)
basemap = st.sidebar.selectbox("Base map", list(BASEMAPS), index=list(BASEMAPS).index("Light"))
show_states = st.sidebar.toggle("State / UT borders", value=True)
show_wh = st.sidebar.toggle("Warehouses", value=True)
show_pros = st.sidebar.toggle("Prospective warehouses", value=True)

st.sidebar.subheader("Heatmap look")
radius = st.sidebar.slider("Glow radius (px)", 5, 60, 25,
                           help="Heat is drawn in screen pixels, so it re-clusters as you zoom in/out.")
blur = st.sidebar.slider("Blur", 5, 50, 20)
min_opacity = st.sidebar.slider("Min opacity", 0.0, 1.0, 0.35, 0.05)

weight_cols = [c for c in df.columns if c not in {"code", "lat", "lon"} and pd.api.types.is_numeric_dtype(df[c])]
weight_col = st.sidebar.selectbox("Weight heat by", ["(equal weight)"] + weight_cols)

view = st.sidebar.radio("Open map on", ["Delhi NCR", "All data", "Whole India"], horizontal=True)

# ---------------------------------------------------------------- header + metrics
st.title("Meesho Hub Heatmap")
st.caption(f"Source: **{src_name}** · zoom/scroll the map — the heat re-clusters at every zoom level. "
           "Use the ruler icon (top-right) to measure distances.")

c1, c2, c3 = st.columns(3)
c1.metric("Points", f"{len(df):,}")
lat_span = haversine_km(df.lat.min(), df.lon.mean(), df.lat.max(), df.lon.mean())
lon_span = haversine_km(df.lat.mean(), df.lon.min(), df.lat.mean(), df.lon.max())
c2.metric("North–South spread", f"{lat_span:,.1f} km")
c3.metric("East–West spread", f"{lon_span:,.1f} km")

# ---------------------------------------------------------------- map
m = folium.Map(location=DELHI_NCR_CENTER, zoom_start=10, tiles=None, control_scale=True,
               prefer_canvas=True)
m.options.update(maxZoom=17, minZoom=3)   # no raster tile layer, so set zoom limits on the map itself
bm = BASEMAPS[basemap]
manifest = basemap_manifest()
if manifest:
    OfflineBasemap(bm["flavor"], manifest, _ATTR).add_to(m)
else:
    st.warning("Offline basemap not built yet (static/basemap/manifest.json missing) — "
               "showing boundaries only. Run scripts\\get_basemap.ps1, see README.")

# Survey of India boundary overlay: own pane above the basemap, below heatmap/markers, no clicks.
folium.map.CustomPane("india-boundary", z_index=350, pointer_events=False).add_to(m)
if show_states:
    folium.GeoJson(load_boundary("india_states.geojson"), pane="india-boundary", control=False,
                   interactive=False,
                   style_function=lambda _f, c=bm["states"]: dict(fill=False, color=c, weight=0.8,
                                                                  opacity=0.9, dashArray="4 3")).add_to(m)
folium.GeoJson(load_boundary("india_outline.geojson"), pane="india-boundary", control=False,
               interactive=False,
               style_function=lambda _f, c=bm["outline"]: dict(fill=False, color=c, weight=1.8,
                                                               opacity=1)).add_to(m)

if view == "All data" and len(df):
    m.fit_bounds([[df.lat.min(), df.lon.min()], [df.lat.max(), df.lon.max()]], padding=(30, 30))
elif view == "Whole India":
    m.fit_bounds(INDIA_BOUNDS)

if show_heat:
    if weight_col == "(equal weight)":
        pts = df[["lat", "lon"]].values.tolist()
    else:
        w = pd.to_numeric(df[weight_col], errors="coerce").fillna(0)
        w = w / w.max() if w.max() > 0 else w
        pts = [[a, b, c] for a, b, c in zip(df.lat, df.lon, w)]
    HeatMap(pts, name="🔥 Heatmap", radius=radius, blur=blur, min_opacity=min_opacity,
            gradient=SNAP_GRADIENT, max_zoom=18).add_to(m)

if show_markers:
    group = MarkerCluster(name="📍 Markers") if cluster_markers else folium.FeatureGroup(name="📍 Markers")
    extra_cols = [c for c in df.columns if c not in {"code", "lat", "lon"}]
    for r in df.itertuples(index=False):
        rd = r._asdict()
        extra = "".join(f"<br><b>{c}:</b> {rd[c]}" for c in extra_cols if c in rd)
        gmaps = f"https://www.google.com/maps?q={r.lat},{r.lon}"
        html = (f"<b style='font-size:14px'>{r.code}</b><br>{r.lat:.6f}, {r.lon:.6f}{extra}"
                f"<br><a href='{gmaps}' target='_blank'>Open in Google Maps ↗</a>")
        folium.CircleMarker(
            [r.lat, r.lon], radius=6, color="#ffffff", weight=1.5, fill=True,
            fill_color="#ffd400", fill_opacity=0.95,
            tooltip=r.code, popup=folium.Popup(html, max_width=260),
        ).add_to(group)
    group.add_to(m)

# existing = cyan, prospective = orange; drawn in HTML/CSS (no icon font / CDN), above markers and heat
WH_STYLE = {
    "existing": dict(fill="#00c2ff", glow="0,194,255", label="Warehouse", layer="🏭 Warehouse"),
    "prospective": dict(fill="#ff8a00", glow="255,138,0", label="Prospective", layer="🏗️ Prospective"),
}
folium.map.CustomPane("warehouses", z_index=650).add_to(m)
for status, show in (("existing", show_wh), ("prospective", show_pros)):
    sites = [w for w in WAREHOUSES if w.get("status", "existing") == status]
    if not (show and sites):
        continue
    stl = WH_STYLE[status]
    grp = folium.FeatureGroup(name=stl["layer"])
    for w in sites:
        pin = (
            '<div style="display:flex;align-items:center;gap:6px;transform:translate(-14px,-14px);">'
            f'<div style="width:28px;height:28px;border-radius:6px;background:{stl["fill"]};border:2px solid #fff;'
            f'box-shadow:0 0 10px 3px rgba({stl["glow"]},.7);display:flex;align-items:center;justify-content:center;">'
            '<svg width="18" height="18" viewBox="0 0 24 24" fill="#08263a"><path d="M12 2 1 8v14h6v-8h10v8h6V8z'
            'M9 16h6v2H9zm0 3h6v2H9z"/></svg></div>'
            '<div style="background:rgba(8,38,58,.9);color:#fff;font:600 12px/1.2 sans-serif;padding:3px 7px;'
            f'border-radius:4px;white-space:nowrap;">{w["code"]} · {stl["label"]}</div></div>'
        )
        kind = "Existing warehouse" if status == "existing" else "Prospective warehouse"
        html = (f"<b style='font-size:14px'>🏭 {w['name']}</b><br>{kind}<br>"
                f"{w['lat']:.6f}, {w['lon']:.6f}<br>"
                f"<a href='https://www.google.com/maps?q={w['lat']},{w['lon']}' target='_blank'>Open in Google Maps ↗</a>")
        folium.Marker([w["lat"], w["lon"]], icon=folium.DivIcon(html=pin, icon_size=(0, 0)),
                      tooltip=f"{w['code']} ({stl['label']})", popup=folium.Popup(html, max_width=260),
                      pane="warehouses", z_index_offset=1000).add_to(grp)
    grp.add_to(m)

m.add_child(MeasureControl(position="topright", primary_length_unit="kilometers",
                           secondary_length_unit="meters", primary_area_unit="sqkilometers"))
Fullscreen(position="topleft").add_to(m)
folium.LayerControl(collapsed=False).add_to(m)

localize(m)
st_folium(m, height=650, use_container_width=True, returned_objects=[])

# ---------------------------------------------------------------- warehouse distance tiles
# One tile per warehouse: average ROAD distance from all hubs, read from data/road_distances.csv
# (precomputed with OSRM / OpenStreetMap by scripts/road_distances.py - no internet needed here).
@st.cache_data
def load_road(path, mtime):
    return pd.read_csv(path)


road = load_road(ROAD_FILE, ROAD_FILE.stat().st_mtime) if ROAD_FILE.exists() else pd.DataFrame(
    columns=["HubCode", "warehouse", "road_km", "drive_min"])


def road_tiles(sites):
    cols = st.columns(3)
    for i, w in enumerate(sites):
        col = cols[i % 3]
        r = road[road.warehouse == w["code"]]
        missing = sorted(set(df["code"]) - set(r["HubCode"].astype(str)))
        if r.empty or missing:
            col.warning(f"Road distances to {w['code']} not computed for {len(missing) or len(df)} hub(s). "
                        "Run `python scripts/road_distances.py`.")
            continue
        r = r[r["HubCode"].astype(str).isin(df["code"])]
        col.metric(f"Avg road distance to {w['code']} warehouse", f"{r.road_km.mean():,.1f} km",
                   help=f"Average driving distance from the {len(r)} hubs to {w['name']} "
                        f"(OpenStreetMap roads via OSRM, no live traffic). "
                        f"Average drive time {r.drive_min.mean():,.0f} min.")


road_tiles([w for w in WAREHOUSES if w.get("status", "existing") == "existing"])
prospective = [w for w in WAREHOUSES if w.get("status") == "prospective"]
if prospective:
    st.subheader("Prospective warehouses")
    road_tiles(prospective)
