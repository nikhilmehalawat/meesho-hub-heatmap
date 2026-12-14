"""
Everything the map needs is served from this repo — no CDN, no tile server.

* `localize(m)`      : rewrites every JS/CSS URL that folium / plugins would load from a CDN
                       to the copies in static/vendor/ (served by Streamlit at /app/static/).
* `OfflineBasemap`   : OpenStreetMap vector basemap (Protomaps) rendered in the browser by
                       protomaps-leaflet from static/basemap/*.pmtiles.NNN chunks.

URLs are relative to the streamlit-folium component page
(<base>/component/streamlit_folium.st_folium/index.html), so "../../app/static/..." resolves to
<base>/app/static/... both locally and behind Streamlit Community Cloud's path prefix.
"""
import json
from pathlib import Path

from branca.element import MacroElement
from folium.elements import JSCSSMixin
from jinja2 import Template

ROOT = Path(__file__).parent
STATIC = ROOT / "static"
STATIC_URL = "../../app/static/"
VENDOR = STATIC_URL + "vendor/"

# CDN file name -> local copy. None = not needed by this app, dropped.
_LOCAL = {
    "leaflet.js": VENDOR + "leaflet/leaflet.js",
    "leaflet.css": VENDOR + "leaflet/leaflet.css",
    "leaflet_heat.min.js": VENDOR + "heat/leaflet_heat.min.js",
    "leaflet.markercluster.js": VENDOR + "markercluster/leaflet.markercluster.js",
    "MarkerCluster.css": VENDOR + "markercluster/MarkerCluster.css",
    "MarkerCluster.Default.css": VENDOR + "markercluster/MarkerCluster.Default.css",
    "leaflet-measure.min.js": VENDOR + "leaflet-measure/leaflet-measure.min.js",
    "leaflet-measure.min.css": VENDOR + "leaflet-measure/leaflet-measure.css",
    "Control.FullScreen.min.js": VENDOR + "fullscreen/Control.FullScreen.js",
    "Control.FullScreen.js": VENDOR + "fullscreen/Control.FullScreen.js",
    "Control.FullScreen.css": VENDOR + "fullscreen/Control.FullScreen.css",
    # folium defaults this app does not use (icon markers, bootstrap popups)
    "jquery-3.7.1.min.js": VENDOR + "jquery/jquery.min.js",
    "bootstrap.bundle.min.js": None,
    "bootstrap.min.css": None,
    "bootstrap-glyphicons.css": None,
    "all.min.css": None,
    "leaflet.awesome-markers.js": None,
    "leaflet.awesome-markers.css": None,
    "leaflet.awesome.rotate.min.css": None,
}


def _walk(el):
    yield el
    for child in getattr(el, "_children", {}).values():
        yield from _walk(child)


def localize(m):
    """Point every script/stylesheet at static/vendor. Raises on anything unknown, so the app can
    never silently start fetching from the internet after a library upgrade."""
    for el in _walk(m):
        for attr in ("default_js", "default_css"):
            items = getattr(el, attr, None)
            if not items:
                continue
            new = []
            for name, url in items:
                if not url.startswith("http"):
                    new.append((name, url))
                    continue
                fname = url.rsplit("/", 1)[-1]
                if fname not in _LOCAL:
                    raise RuntimeError(f"No local copy for {url} — add it to static/vendor and _LOCAL")
                if _LOCAL[fname]:
                    new.append((name, _LOCAL[fname]))
            setattr(el, attr, new)
    return m


def basemap_manifest():
    p = STATIC / "basemap" / "manifest.json"
    return json.loads(p.read_text()) if p.exists() else None


class OfflineBasemap(JSCSSMixin, MacroElement):
    """Protomaps vector basemap from chunked PMTiles in static/basemap/.

    The archive holds three detail tiers (see coverage.json):
      z0-6  : South Asia
      z7-8  : India           (z6 tiles listed in coverage.z6)
      z9-13 : data states + neighbours (z8 tiles listed in coverage.z8)
    A View subclass picks, per area, the deepest tier that exists and over-zooms it, so there are
    no blank areas and no duplicate drawing.
    """
    _template = Template("""
{% macro script(this, kwargs) %}
(function () {
  var map = {{ this._parent.get_name() }};
  var BASE = new URL({{ this.base|tojson }}, document.baseURI).href;
  var MF = {{ this.manifest|tojson }};
  var set6 = new Set(MF.coverage.z6), set8 = new Set(MF.coverage.z8);
  var set8hi = new Set(MF.coverage.z8_hi || MF.coverage.z8);

  // --- PMTiles split into <100 MB parts (GitHub file limit): map byte ranges onto parts
  function ChunkedSource() {}
  ChunkedSource.prototype.getKey = function () { return BASE + MF.name; };
  ChunkedSource.prototype.getBytes = async function (offset, length, signal) {
    var out = new Uint8Array(length), pos = 0;
    while (pos < length) {
      var abs = offset + pos, ci = Math.floor(abs / MF.chunk_size), inOff = abs - ci * MF.chunk_size;
      var n = Math.min(length - pos, MF.chunk_size - inOff);
      var resp = await fetch(BASE + MF.parts[ci], {headers: {Range: "bytes=" + inOff + "-" + (inOff + n - 1)}, signal: signal});
      if (!resp.ok) throw new Error("basemap part " + MF.parts[ci] + " HTTP " + resp.status);
      var buf = new Uint8Array(await resp.arrayBuffer());
      if (resp.status === 200) buf = buf.subarray(inOff, inOff + n);   // server ignored Range
      out.set(buf, pos); pos += n;
    }
    return {data: out.buffer};
  };

  // --- tiered detail: effective max data zoom for the area of data tile (z,x,y), z >= 6
  function anc(z, x, y, az) { var s = z - az; return (x >> s) + "/" + (y >> s); }
  function eff(z, x, y) {
    if (!set6.has(anc(z, x, y, 6))) return 6;
    if (z < 8) return 8;
    var a8 = anc(z, x, y, 8);
    if (!set8.has(a8)) return 8;
    return set8hi.has(a8) ? 13 : 12;   // data states keep z13; other detail states stop at z12
  }
  var V = protomapsL.View.prototype;
  function withLevel(view, L, fn) { var s = view.maxDataLevel; view.maxDataLevel = L; try { return fn(); } finally { view.maxDataLevel = s; } }
  function TieredView() {}
  TieredView.prototype = Object.create(V);
  TieredView.prototype.dataTileForDisplayTile = function (t) {
    var view = this, D = t.z - this.levelDiff;
    if (D <= 6) return withLevel(view, 13, function () { return V.dataTileForDisplayTile.call(view, t); });
    var f = 1 << this.levelDiff;
    var L = eff(D, Math.floor(t.x / f), Math.floor(t.y / f));
    return withLevel(view, L, function () { return V.dataTileForDisplayTile.call(view, t); });
  };
  TieredView.prototype.dataTilesForBounds = function (dz, bounds) {
    var view = this, D = Math.ceil(dz) - this.levelDiff;
    var run = function (L) { return withLevel(view, L, function () { return V.dataTilesForBounds.call(view, dz, bounds); }); };
    if (D <= 6) return run(13);
    var plan = D <= 8 ? [[13, [8, 12, 13]], [6, [6]]]
             : D <= 12 ? [[13, [13, 12]], [8, [8]], [6, [6]]]
             : [[13, [13]], [12, [12]], [8, [8]], [6, [6]]];
    var out = [];
    plan.forEach(function (p) {
      run(p[0]).forEach(function (tt) { var d = tt.dataTile; if (p[1].indexOf(eff(d.z, d.x, d.y)) >= 0) out.push(tt); });
    });
    return out;
  };

  var archive = new pmtiles.PMTiles(new ChunkedSource());
  var layer = protomapsL.leafletLayer({
    url: archive, flavor: {{ this.flavor|tojson }}, lang: "en", maxDataZoom: 13,
    attribution: {{ this.attr|tojson }}
  });
  layer.views.forEach(function (v) { Object.setPrototypeOf(v, TieredView.prototype); });
  layer.addTo(map);
})();
{% endmacro %}
""")
    default_js = [
        ("pmtiles", VENDOR + "protomaps/pmtiles.js"),
        ("protomaps_leaflet", VENDOR + "protomaps/protomaps-leaflet.js"),
    ]

    def __init__(self, flavor: str, manifest: dict, attr: str):
        super().__init__()
        self._name = "OfflineBasemap"
        self.flavor, self.manifest, self.attr = flavor, manifest, attr
        self.base = STATIC_URL + "basemap/"
