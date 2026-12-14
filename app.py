"""
Meesho Hub / Seller Heatmap — Snap Map style
Run locally:  streamlit run app.py
"""
from math import radians, sin, cos, asin, sqrt
from pathlib import Path

import folium
import pandas as pd
import streamlit as st
from branca.element import MacroElement
from folium.elements import JSCSSMixin
from folium.plugins import Fullscreen, HeatMap, MarkerCluster, MeasureControl, MiniMap
from jinja2 import Template
from streamlit_folium import st_folium

st.set_page_config(page_title="Meesho Hub Heatmap", page_icon="🗺️", layout="wide")

DATA_DIR = Path(__file__).parent / "data"
DELHI_NCR_CENTER = (28.6139, 77.2090)
INDIA_BOUNDS = [[6.75, 68.1], [37.1, 97.4]]  # Survey of India outline extent

# Snap Map-like glow: cool blue at low density -> hot red/yellow at peaks
SNAP_GRADIENT = {0.2: "#2b5cff", 0.4: "#7a2bff", 0.6: "#ff2bd6", 0.8: "#ff6a00", 1.0: "#fff200"}

_ESRI = "https://server.arcgisonline.com/ArcGIS/rest/services/{}/MapServer/tile/{{z}}/{{y}}/{{x}}"
_BND_ATTR = "Boundaries: Survey of India · DataMeet"
# name -> tile url, mask colour (= tile land colour, hides de-facto LoC/LAC lines; None = no lines in tiles),
#         outline colour, state-border colour.  All key-free, no labels.
BASEMAPS = {
    "Dark": dict(url=_ESRI.format("Canvas/World_Dark_Gray_Base"),
                                  mask="#444446", outline="#b4b4bc", states="#77777f"),
    "Light": dict(url=_ESRI.format("Canvas/World_Light_Gray_Base"),
                  mask="#efefef", outline="#55555c", states="#a0a0a8"),
    "Satellite": dict(url=_ESRI.format("World_Imagery"),
                      mask=None, outline="#ffffff", states="#e0e0e0"),
    # OpenStreetMap streets; its border lines are redrawn to India's official boundary in the browser
    # by @india-boundary-corrector. OSM already draws state borders, so ours are not overlaid.
    "Street": dict(url="https://tile.openstreetmap.org/{z}/{x}/{y}.png", corrected=True,
                   mask=None, outline=None, states=None),
}

# Pinned version of the client-side India boundary corrector for OSM tiles
_IBC_JS = "https://cdn.jsdelivr.net/npm/@india-boundary-corrector/leaflet-layer@0.2.2/dist/index.global.js"


class IndiaCorrectedTiles(JSCSSMixin, MacroElement):
    """OSM tile layer with India boundary corrections applied in the browser."""
    _template = Template("""
        {% macro script(this, kwargs) %}
        IndiaBoundaryCorrector.extendLeaflet(L);
        var {{ this.get_name() }} = L.tileLayer.indiaBoundaryCorrected({{ this.url|tojson }}, {
            maxZoom: 19,
            attribution: {{ this.attr|tojson }}
        }).addTo({{ this._parent.get_name() }});
        {% endmacro %}
    """)
    default_js = [("india_boundary_corrector", _IBC_JS)]

    def __init__(self, url, attr):
        super().__init__()
        self._name = "IndiaCorrectedTiles"
        self.url, self.attr = url, attr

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

uploaded = st.sidebar.file_uploader("Upload lat/long file (.xlsx / .csv)", type=["xlsx", "xls", "csv"])
local_files = sorted([p for p in DATA_DIR.glob("*") if p.suffix.lower() in {".xlsx", ".xls", ".csv"}]) if DATA_DIR.exists() else []

if uploaded is not None:
    src_name, src_bytes = uploaded.name, uploaded.getvalue()
elif local_files:
    choice = st.sidebar.selectbox("Or pick a file from data/", local_files, format_func=lambda p: p.name)
    src_name, src_bytes = choice.name, choice.read_bytes()
else:
    st.title("Meesho Hub Heatmap")
    st.info("Upload a file with **Latitude** and **Longitude** columns (and optionally a HubCode / seller ID) "
            "from the sidebar, or place it in the `data/` folder.")
    st.stop()

try:
    df, dropped = read_file(src_name, src_bytes)
except Exception as e:
    st.error(f"Could not read {src_name}: {e}")
    st.stop()

st.sidebar.markdown("---")
st.sidebar.subheader("Layers")
show_heat = st.sidebar.toggle("Heatmap", value=True)
show_markers = st.sidebar.toggle("Clickable markers", value=True)
cluster_markers = st.sidebar.toggle("Cluster markers when zoomed out", value=True, disabled=not show_markers)
basemap = st.sidebar.selectbox("Base map", list(BASEMAPS))
show_states = st.sidebar.toggle("State / UT borders", value=True)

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

c1, c2, c3, c4 = st.columns(4)
c1.metric("Points", f"{len(df):,}")
lat_span = haversine_km(df.lat.min(), df.lon.mean(), df.lat.max(), df.lon.mean())
lon_span = haversine_km(df.lat.mean(), df.lon.min(), df.lat.mean(), df.lon.max())
c2.metric("North–South spread", f"{lat_span:,.1f} km")
c3.metric("East–West spread", f"{lon_span:,.1f} km")
c4.metric("Dropped (bad / outside India)", dropped)

# ---------------------------------------------------------------- map
m = folium.Map(location=DELHI_NCR_CENTER, zoom_start=10, tiles=None, control_scale=True, prefer_canvas=True)
bm = BASEMAPS[basemap]
if bm.get("corrected"):
    IndiaCorrectedTiles(bm["url"], "&copy; OpenStreetMap contributors | India boundary corrected").add_to(m)
else:
    folium.TileLayer(bm["url"], attr=f"Tiles &copy; Esri | {_BND_ATTR}", name=basemap, control=False).add_to(m)

# Boundaries live in their own pane: above the tiles, below heatmap/markers, never catch clicks.
folium.map.CustomPane("india-boundary", z_index=350, pointer_events=False).add_to(m)
if bm["mask"]:
    # paint over the de-facto (LoC / LAC) lines that the tiles draw inside India's official territory
    folium.GeoJson(load_boundary("india_defacto_mask.geojson"), pane="india-boundary", control=False,
                   interactive=False, smooth_factor=0,
                   style_function=lambda _f, c=bm["mask"]: dict(fillColor=c, fillOpacity=1,
                                                                color=c, weight=5, opacity=1)).add_to(m)
if show_states and bm["states"]:
    folium.GeoJson(load_boundary("india_states.geojson"), pane="india-boundary", control=False,
                   interactive=False,
                   style_function=lambda _f, c=bm["states"]: dict(fill=False, color=c, weight=0.8,
                                                                  opacity=0.9, dashArray="4 3")).add_to(m)
if bm["outline"]:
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

m.add_child(MeasureControl(position="topright", primary_length_unit="kilometers",
                           secondary_length_unit="meters", primary_area_unit="sqkilometers"))
Fullscreen(position="topleft").add_to(m)
MiniMap(toggle_display=True, position="bottomright").add_to(m)
folium.LayerControl(collapsed=False).add_to(m)

map_state = st_folium(m, height=650, use_container_width=True, returned_objects=["last_object_clicked_tooltip"])

# ---------------------------------------------------------------- distance tools
st.subheader("📏 Distance between two points")
codes = df["code"].tolist()
clicked = (map_state or {}).get("last_object_clicked_tooltip")
d1, d2, d3 = st.columns([2, 2, 1])
a = d1.selectbox("From", codes, index=codes.index(clicked) if clicked in codes else 0)
b = d2.selectbox("To", codes, index=1 if len(codes) > 1 else 0)
ra, rb = df[df.code == a].iloc[0], df[df.code == b].iloc[0]
d3.metric("Straight-line", f"{haversine_km(ra.lat, ra.lon, rb.lat, rb.lon):.2f} km")
st.caption("Straight-line (as the crow flies) distance. Road distance is typically ~1.2–1.4× this. "
           "Click a marker on the map to set it as **From**.")

with st.expander("Nearest neighbours for each point"):
    rows = []
    for r in df.itertuples(index=False):
        best = min(((haversine_km(r.lat, r.lon, o.lat, o.lon), o.code)
                    for o in df.itertuples(index=False) if o.code != r.code), default=(None, None))
        rows.append({"code": r.code, "nearest": best[1],
                     "distance_km": round(best[0], 2) if best[0] is not None else None})
    nn = pd.DataFrame(rows).sort_values("distance_km", ascending=False)
    st.dataframe(nn, width="stretch", hide_index=True)
    st.download_button("Download CSV", nn.to_csv(index=False), "nearest_neighbours.csv", "text/csv")

with st.expander("Raw data"):
    st.dataframe(df, width="stretch", hide_index=True)
