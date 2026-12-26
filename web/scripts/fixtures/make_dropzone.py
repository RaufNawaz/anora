"""Write the drop zone's two made-up Testland files (docs/PLAN_1_0.md 0.2, "One drop zone"), which verify_data.cjs
adds by dropping them on the map and in Data:

    python web/scripts/fixtures/make_dropzone.py       # writes testland/test_values.xlsx and testland/test_grid.tif

test_values.xlsx: the rows of testland/test_values.csv whose district names match Testland exactly (the misspelt and
the unknown key left out), on a first sheet "values", and a second sheet "about" saying so, so the preview offers a
choice of sheet. test_grid.tif: a 14 x 14 grid of half-degree cells over Testland and half a degree beyond (59.5-66.5
E, 39.5-46.5 N, EPSG:4326: a raster must cover the study area), float32, cell (row r, column c) holding 1 + c + 14 r,
nodata -9999 in the top-left cell (outside Testland). testland/test_points.csv, written by hand beside them: seven
made-up cluster positions inside Testland with an urban/rural column, for the DHS displacement; and
testland/test_values_1252.csv, four districts in Windows-1252 (a note with curly quotes and an accent), separated by
semicolons, with decimal commas, for the reading the preview names. Every value is made up (CC0). Run again only to
change the first two; the files are committed.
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


if __name__ == "__main__":
    write_xlsx(HERE / "test_values.xlsx")
    write_tif(HERE / "test_grid.tif")
    print(f"wrote {HERE / 'test_values.xlsx'} and {HERE / 'test_grid.tif'}")
