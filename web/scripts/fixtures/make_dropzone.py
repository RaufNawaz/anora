"""Write the drop zone's made-up Testland files (docs/PLAN_1_0.md 0.2, "One drop zone"), which verify_data.cjs
adds by dropping them on the map and in Data:

    python web/scripts/fixtures/make_dropzone.py    # testland/test_values.xlsx, test_grid.tif, test_polygons.geojson

test_values.xlsx: the rows of testland/test_values.csv whose district names match Testland exactly (the misspelt and
the unknown key left out), on a first sheet "values", and a second sheet "about" saying so, so the preview offers a
choice of sheet. test_grid.tif: a 14 x 14 grid of half-degree cells over Testland and half a degree beyond (59.5-66.5
E, 39.5-46.5 N, EPSG:4326: a raster must cover the study area), float32, cell (row r, column c) holding 1 + c + 14 r,
nodata -9999 in the top-left cell (outside Testland). testland/test_points.csv, written by hand beside them: seven
made-up cluster positions inside Testland with an urban/rural column, for the DHS displacement; and
testland/test_values_1252.csv, four districts in Windows-1252 (a note with curly quotes and an accent), separated by
semicolons, with decimal commas, for the reading the preview names. test_polygons.geojson: Testland and half a degree
beyond (the grid's extent) cut into four squares, zone Z1-Z4, each with a made-up total (zone_people) and rate
(zone_rate), for values on polygons placed on the frame by area. Every value is made up (CC0). Run again only to
change the files it writes; the files are committed.
"""
from __future__ import annotations

import csv
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent / "testland"
LEFT_OUT = ("Elsbrige", "Nowhere Test Place")


def write_xlsx(path: Path) -> None:
    import openpyxl
    with (HERE / "test_values.csv").open(encoding="utf-8", newline="") as f:
        rows = [r for r in csv.reader(f)]
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "values"
    ws.append(rows[0])
    for name, value in rows[1:]:
        if name not in LEFT_OUT:
            ws.append([name, float(value) if "." in value else int(value)])
    about = wb.create_sheet("about")
    about.append(["Made-up test values for Testland's districts (CC0), for Anora's browser checks."])
    wb.properties.creator = "anora"
    wb.save(path)


def write_tif(path: Path) -> None:
    import rasterio
    from rasterio.transform import from_origin
    values = (1 + np.arange(14)[None, :] + 14 * np.arange(14)[:, None]).astype("float32")
    values[0, 0] = -9999
    with rasterio.open(path, "w", driver="GTiff", width=14, height=14, count=1, dtype="float32", crs="EPSG:4326",
                       transform=from_origin(59.5, 46.5, 0.5, 0.5), nodata=-9999) as dst:
        dst.write(values, 1)


# Four squares, each zone's made-up total and rate (the totals sum to 10,000).
ZONES = (("Z1", 1200, 0.5), ("Z2", 2300, 1.5), ("Z3", 2900, 2.5), ("Z4", 3600, 3.5))


def write_polygons(path: Path, west: float, south: float, east: float, north: float) -> None:
    """The extent cut in half each way into four squares, Z1 south-west, Z2 south-east, Z3 north-west, Z4 north-east,
    as GeoJSON in CRS84, one feature per line."""
    import json
    mx, my = round((west + east) / 2, 4), round((south + north) / 2, 4)
    boxes = ((west, south, mx, my), (mx, south, east, my), (west, my, mx, north), (mx, my, east, north))
    feats = []
    for (zone, people, rate), (x0, y0, x1, y1) in zip(ZONES, boxes):
        ring = [[x0, y0], [x1, y0], [x1, y1], [x0, y1], [x0, y0]]
        props = {"zone": zone, "zone_people": people, "zone_rate": rate}
        feats.append("    " + json.dumps({"type": "Feature", "properties": props,
                                         "geometry": {"type": "Polygon", "coordinates": [ring]}}))
    path.write_text('{\n  "type": "FeatureCollection",\n  "name": "test_polygons",\n'
                    '  "crs": { "type": "name", "properties": { "name": "urn:ogc:def:crs:OGC:1.3:CRS84" } },\n'
                    '  "features": [\n' + ",\n".join(feats) + "\n  ]\n}\n", encoding="utf-8")


if __name__ == "__main__":
    write_xlsx(HERE / "test_values.xlsx")
    write_tif(HERE / "test_grid.tif")
    write_polygons(HERE / "test_polygons.geojson", 59.5, 39.5, 66.5, 46.5)
    print(f"wrote {HERE / 'test_values.xlsx'}, {HERE / 'test_grid.tif'} and {HERE / 'test_polygons.geojson'}")
