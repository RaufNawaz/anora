"""Build the bundled offline basemap (web/public/basemap/*.geojson) from pinned Natural Earth files.

The source files are Natural Earth 5.1.2 GeoJSON as the nvkelso/natural-earth-vector repository serves them at its
v5.1.2 tag (public domain; web/public/basemap/SOURCE.md). Each is checked against the SHA-256 recorded below before
use; a file that does not match stops the build. The output keeps geometry only (no properties: no names, so the
basemap draws no labels and needs no font), with coordinates rounded to DECIMALS places and points that rounding
made equal dropped. The same inputs give the same bytes.

    python -I tools/basemap/build_basemap.py --cache <dir> [--out web/public/basemap]

Files missing from the cache are downloaded from raw.githubusercontent.com first.
"""
import argparse
import hashlib
import json
import sys
import urllib.request
from pathlib import Path

VERSION = "5.1.2"
BASE = f"https://raw.githubusercontent.com/nvkelso/natural-earth-vector/v{VERSION}/geojson/"
# source file -> (SHA-256 of the file as served, output name)
SOURCES = {
    "ne_50m_land.geojson": ("e874b27a51d146452be360cafb3cc50c86001074a67d534113e6534682f9826b", "land.geojson"),
    "ne_50m_lakes.geojson": ("d350b75978b26fe839b797c2c529b2fb8f47fb3983c03f4964e36d5df9378a52", "lakes.geojson"),
    "ne_50m_glaciated_areas.geojson": ("c7a097b4b8e0d360dc82c90ab20c34b78aa5939a5ec8ab157c18945938e9c0a7", "ice.geojson"),
    "ne_50m_antarctic_ice_shelves_polys.geojson": (
        "fedf866d20e20e37d037fa19968b6d3022fbe5323fd8728527b0f0ddb547e790", "ice.geojson"),
}
DECIMALS = 2   # about 1 km at the equator: finer than 1:50m's own detail at the zooms the map is used at


def ring(points):
    out = []
    for x, y in points:
        p = [round(x, DECIMALS), round(y, DECIMALS)]
        if not out or out[-1] != p:
            out.append(p)
    return out if len(out) >= 4 else None


def polygons(geom):
    polys = [geom["coordinates"]] if geom["type"] == "Polygon" else geom["coordinates"]
    for poly in polys:
        outer = ring(poly[0])
        if outer:   # a polygon whose outer ring rounding collapsed is dropped with its holes
            yield [outer] + [r for r in (ring(h) for h in poly[1:]) if r]


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--cache", type=Path, required=True)
    ap.add_argument("--out", type=Path, default=Path(__file__).resolve().parents[2] / "web" / "public" / "basemap")
    a = ap.parse_args(argv)
    a.cache.mkdir(parents=True, exist_ok=True)
    out = {}
    for name, (sha, target) in SOURCES.items():
        path = a.cache / name
        if not path.is_file():
            urllib.request.urlretrieve(BASE + name, path)
        got = hashlib.sha256(path.read_bytes()).hexdigest()
        if got != sha:
            sys.exit(f"{name}: SHA-256 {got}, pinned {sha}; not used")
        for f in json.loads(path.read_text(encoding="utf-8"))["features"]:
            if f.get("geometry") and f["geometry"]["type"] in ("Polygon", "MultiPolygon"):
                out.setdefault(target, []).extend(polygons(f["geometry"]))
    a.out.mkdir(parents=True, exist_ok=True)
    for target, polys in out.items():
        fc = {"type": "FeatureCollection", "features": [
            {"type": "Feature", "properties": {}, "geometry": {"type": "MultiPolygon", "coordinates": polys}}]}
        text = json.dumps(fc, separators=(",", ":")) + "\n"
        (a.out / target).write_text(text, encoding="utf-8", newline="\n")
        print(f"{target}: {len(polys)} polygons, {len(text.encode()):,} bytes")


if __name__ == "__main__":
    main()
