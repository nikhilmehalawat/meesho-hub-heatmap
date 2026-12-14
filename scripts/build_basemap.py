"""
Turn the raw Protomaps extracts (build/raw/*.pmtiles, from scripts/get_basemap.ps1) into the
offline basemap served by the app (static/basemap/).

  python scripts/build_basemap.py

1. Merge   world_ctx (z0-6) + india (z7-8) + detail (z9-13) into one archive.
2. Fix     India's boundary depiction inside the tiles, in tiles touching PoK / Gilgit-Baltistan /
           Aksai Chin / Shaksgam (scripts/regions/defacto_fix_zone.geojson):
             - boundary lines inside that zone are cut out (LoC, LAC, Pakistani/Chinese
               provincial lines). India's border there is drawn by the app's Survey of India overlay.
             - Pakistani / Chinese region & country labels inside the zone are dropped
               ("Azad Kashmir", "Gilgit-Baltistan", ...). Towns keep their (English) names, and
               OSM's own "Jammu and Kashmir" / "Ladakh" labels remain.
3. Trim    zoom 13 to the data states (coverage.json z8_hi); other states stop at zoom 12.
4. Split   into <95 MB parts (GitHub's per-file limit is 100 MB) + manifest.json.

Needs: pip install pmtiles mapbox-vector-tile shapely
"""
import gzip
import json
import math
import sys
from pathlib import Path

import mapbox_vector_tile as mvt
from pmtiles.reader import MmapSource, Reader, all_tiles
from pmtiles.tile import Compression, TileType, zxy_to_tileid
from pmtiles.writer import Writer
from shapely.geometry import box, mapping, shape
from shapely.ops import transform

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "build" / "raw"
OUT = ROOT / "static" / "basemap"
REGIONS = ROOT / "scripts" / "regions"
NAME = "india_basemap.pmtiles"
PART_SIZE = 95 * 1024 * 1024

SOURCES = [("world_ctx.pmtiles", 0, 6), ("india.pmtiles", 7, 8), ("detail.pmtiles", 9, 13)]

ZONE = shape(json.loads((REGIONS / "defacto_fix_zone.geojson").read_text())["features"][0]["geometry"])
ZONE_CUT = ZONE.buffer(0.03)       # also catch lines drawn exactly on the zone's edge
DROP_PLACE_KINDS = {"region", "country"}


def tile_lonlat_bounds(z, x, y):
    n = 2 ** z
    lat = lambda t: math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * t / n))))
    return x / n * 360 - 180, lat(y + 1), (x + 1) / n * 360 - 180, lat(y)


def pixel_transforms(z, x, y, extent):
    """tile pixel (y up, as decoded by mapbox_vector_tile defaults) <-> lon/lat"""
    n = 2 ** z

    def to_ll(px, py, pz=None):
        gx = (x + px / extent) / n
        gy = (y + 1 - py / extent) / n
        lon = gx * 360 - 180
        lat = math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * gy))))
        return lon, lat

    def to_px(lon, lat, pz=None):
        gx = (lon + 180) / 360
        gy = (1 - math.asinh(math.tan(math.radians(lat))) / math.pi) / 2
        return (gx * n - x) * extent, (y + 1 - gy * n) * extent

    return to_ll, to_px


def fix_tile(z, x, y, data, stats):
    raw = gzip.decompress(data) if data[:2] == b"\x1f\x8b" else data
    layers = mvt.decode(raw)
    changed = False
    out_layers = []
    for lname, layer in layers.items():
        extent = layer.get("extent", 4096)
        to_ll, to_px = pixel_transforms(z, x, y, extent)
        feats = []
        for f in layer["features"]:
            props = f.get("properties", {})
            geom = f["geometry"]
            if lname == "boundaries":
                g = shape(geom)
                if not g.is_empty:
                    gl = transform(to_ll, g)
                    if gl.intersects(ZONE_CUT):
                        rest = gl.difference(ZONE_CUT)
                        changed = True
                        stats["boundary_cut"] += 1
                        if rest.is_empty or rest.length == 0:
                            continue
                        geom = mapping(transform(to_px, rest))
            elif lname == "places" and props.get("kind") in DROP_PLACE_KINDS:
                g = shape(geom)
                if not g.is_empty and ZONE.contains(transform(to_ll, g)):
                    changed = True
                    stats["label_drop"] += 1
                    stats["labels"].add(props.get("name:en") or props.get("name"))
                    continue
            feats.append({"geometry": geom, "properties": props, "id": f.get("id")})
        out_layers.append({"name": lname, "features": feats, "extent": extent})
    if not changed:
        return data
    stats["tiles_fixed"] += 1
    enc = mvt.encode(out_layers, default_options={"extents": out_layers[0]["extent"] if out_layers else 4096})
    return gzip.compress(enc) if data[:2] == b"\x1f\x8b" else enc


def main():
    coverage = json.loads((OUT / "coverage.json").read_text())
    z8_hi = set(coverage.get("z8_hi") or coverage["z8"])   # z8 tiles whose area keeps zoom 13

    zb = ZONE_CUT.bounds
    stats = {"tiles_fixed": 0, "boundary_cut": 0, "label_drop": 0, "labels": set(), "z13_dropped": 0}
    OUT.mkdir(parents=True, exist_ok=True)
    tmp = OUT / (NAME + ".tmp")
    n_tiles, hdr0, meta, last_tid = 0, None, None, -1
    with open(tmp, "wb") as f:
        w = Writer(f)
        # sources hold disjoint zoom ranges in increasing order and pmtiles tile ids are grouped by
        # zoom, so streaming them one after the other keeps tile ids sorted (no need to hold in RAM)
        for fname, zmin, zmax in SOURCES:
            p = RAW / fname
            if not p.exists():
                sys.exit(f"missing {p} - run scripts/get_basemap.py first")
            with open(p, "rb") as fh:
                r = Reader(MmapSource(fh))
                if hdr0 is None:
                    hdr0, meta = r.header(), r.metadata()
                for (z, x, y), data in all_tiles(r.get_bytes):
                    if not (zmin <= z <= zmax):
                        continue
                    if z == 13 and f"{x >> 5}/{y >> 5}" not in z8_hi:
                        stats["z13_dropped"] += 1
                        continue
                    tid = zxy_to_tileid(z, x, y)
                    assert tid > last_tid, "tiles out of order"
                    last_tid = tid
                    tb = box(*tile_lonlat_bounds(z, x, y))
                    if tb.intersects(box(*zb)) and tb.intersects(ZONE_CUT):
                        data = fix_tile(z, x, y, data, stats)
                    w.write_tile(tid, data)
                    n_tiles += 1
            print(f"{fname}: tiles so far {n_tiles}")
        header = {
            "tile_type": TileType.MVT, "tile_compression": hdr0["tile_compression"],
            "min_zoom": 0, "max_zoom": 13,
            "min_lon_e7": int(55e7), "min_lat_e7": 0, "max_lon_e7": int(105e7), "max_lat_e7": int(42e7),
            "center_zoom": 5, "center_lon_e7": int(78.9e7), "center_lat_e7": int(22.6e7),
        }
        meta = dict(meta or {})
        meta["attribution"] = "© OpenStreetMap contributors · Protomaps"
        w.finalize(header, meta)

    # split into parts
    for old in OUT.glob(NAME + ".*"):
        if old != tmp:
            old.unlink()
    total = tmp.stat().st_size
    parts = []
    with open(tmp, "rb") as f:
        i = 0
        while chunk := f.read(PART_SIZE):
            pn = f"{NAME}.{i:03d}"
            (OUT / pn).write_bytes(chunk)
            parts.append(pn)
            i += 1
    tmp.unlink()
    source = (RAW / "SOURCE.txt").read_text().strip() if (RAW / "SOURCE.txt").exists() else ""
    (OUT / "manifest.json").write_text(json.dumps({
        "name": NAME, "parts": parts, "chunk_size": PART_SIZE, "total_size": total,
        "coverage": {"z6": coverage["z6"], "z8": coverage["z8"], "z8_hi": sorted(z8_hi)},
        "detail_states": coverage.get("detail_states", []), "source": source,
    }, indent=1))
    print(f"tiles {n_tiles} (dropped {stats['z13_dropped']} zoom-13 tiles outside the data states), size {total/1e6:.1f} MB in {len(parts)} part(s)")
    print(f"fixed {stats['tiles_fixed']} tiles: {stats['boundary_cut']} boundary features cut, "
          f"{stats['label_drop']} labels dropped: {sorted(x for x in stats['labels'] if x)}")


if __name__ == "__main__":
    main()
