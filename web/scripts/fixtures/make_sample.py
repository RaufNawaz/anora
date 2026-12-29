"""Write the browser checks' files for `anora demo`'s sample (docs/PLAN_1_0.md F5): sample/ beside this file, which
sample.json names, so every check script can run on a throwaway copy of the sample as on Testland.

    python web/scripts/fixtures/make_sample.py [FOLDER]     # writes web/scripts/fixtures/sample/ (or FOLDER)

Each file is its Testland counterpart (testland/, written by hand and by make_dropzone.py) with Testland's names put
into the sample's, row for row and value for value, so every count a script compares comes out as on Testland.
Testland's province P<k> is the sample's XSM<k+1> and its district D<c><r> (column c, row r) the sample's
XSM<c//2+1><(c%2)*6+r+1, two digits>, so each district keeps its province (twelve in each; the sample's fourth
province, XSM4, holds no value of these files). The misspelt and respelt keys are the same kind of slip on the
sample's names (a letter doubled, the name in capitals); the parent values spell the sample's provinces in part, as
"Moor" spells Highmoor. Testland's coordinates (60-66 E, 40-46 N: the lines, the points) are moved by one affine map
onto a rectangle well inside the sample's coast, so no point or line falls outside it; the GeoTIFF is a 14 x 14 grid
over the sample and one cell beyond, as Testland's is over Testland, and the four squares of test_polygons.geojson
cut that grid's extent as Testland's cut its. The sample's names, ids and coast come from
anora.sample.country (its fixed seed), so no project and no network is needed. Every value is made up (CC0). Run
again only when the sample or a Testland file changes; the files are committed.
"""
from __future__ import annotations

import csv
import datetime
import json
import math
import sys
from pathlib import Path

import numpy as np
from shapely.geometry import box

from anora.sample import country as cty

HERE = Path(__file__).resolve().parent
SRC, OUT = HERE / "testland", HERE / "sample"
TL_PROVINCES = ["Highmoor", "Saltmarsh", "Eastfell"]
TL_NAMES = [
    ["Alder Cross", "Fallowfield", "Brindle", "Corvan", "Dunmere", "Elsbridge"],
    ["Garrow Valley", "Hollin", "Ivyhurst", "Juniper", "Kestle", "Larkmoor"],
    ["Marrow Bay", "Nettlecombe", "Oakhurst", "Pellow", "Quarry End", "Rushmere"],
    ["Sedgefold", "Thornby", "Umberley", "Vexmoor", "Wrenfield", "Yarrowby"],
    ["Ashgrove", "Birchmoor", "Coldwater", "Dovecote", "Easterly", "Foxmere"],
    ["Greywater", "Heathmoor", "Ironhill", "Kingsmere", "Longmoor", "Millbrook"],
]
TL_PARENTS = {"Moor": 0, "Marsh": 1, "Fell": 2}          # the parent values of testland/parent_survey.csv


def sample_id(c: int, r: int) -> str:
    return f"{cty.ISO3}{c // 2 + 1}{(c % 2) * 6 + r + 1:02d}"


def doubled(name: str) -> str:
    """The name with its last consonant doubled ("Legitres" -> "Legitress"): one letter's slip, as "Elsbrige"."""
    i = max(i for i, ch in enumerate(name) if ch.lower() not in "aeiou")
    return name[:i + 1] + name[i] + name[i + 1:]


def part(name: str) -> str:
    """A province spelt in part, as "Moor" spells Highmoor: its last four letters, capitalised."""
    return name[-4:].capitalize()


def names() -> tuple[dict[str, str], dict[str, str], dict[str, str]]:
    """Testland's name -> the sample's (districts, provinces as the frame spells them, and every replacement of
    the files' text), and Testland's id -> the sample's."""
    c = cty.make_country()
    dname = dict(zip(c.district_ids, c.district_names, strict=True))
    pname = dict(zip(c.province_ids, c.province_names, strict=True))
    ids = {f"D{col}{r}": sample_id(col, r) for col in range(6) for r in range(6)}
    ids |= {f"P{k}": f"{cty.ISO3}{k + 1}" for k in range(3)}
    district = {TL_NAMES[col][r]: dname[sample_id(col, r)] for col in range(6) for r in range(6)}
    province = {TL_PROVINCES[k]: pname[f"{cty.ISO3}{k + 1}"] for k in range(3)}
    text = dict(district)
    text |= {"Elsbrige": doubled(district["Elsbridge"]), "Garrow Valey": doubled(district["Garrow Valley"]),
             "Fallowfeld": doubled(district["Fallowfield"]), "MARROW BAY": district["Marrow Bay"].upper(),
             "Alder-Fallow": f"{district['Alder Cross']}-{district['Fallowfield']}"}
    text |= {k: part(province[TL_PROVINCES[v]]) for k, v in TL_PARENTS.items()}
    return text, province, ids


def replace(value: str, text: dict[str, str]) -> str:
    return text.get(value, value)


def write_csv(out: Path, name: str, text: dict[str, str], cols: tuple[int, ...] = (0,)) -> None:
    with (SRC / name).open(encoding="utf-8", newline="") as f:
        rows = list(csv.reader(f))
    rows = [rows[0]] + [[replace(v, text) if i in cols else v for i, v in enumerate(row)] for row in rows[1:]]
    with (out / name).open("w", encoding="utf-8", newline="") as f:
        csv.writer(f, lineterminator="\n").writerows(rows)


def inner_rectangle(c: cty.Country) -> tuple[float, float]:
    """Half-widths (km) of a rectangle about the sample's centre that lies 40 km inside its coast."""
    a, b = cty.AXES_KM
    hx, hy, inside = 0.6 * a, 0.6 * b, c.coast.buffer(-40.0)
    while not inside.contains(box(-hx, -hy, hx, hy)):
        hx, hy = 0.95 * hx, 0.95 * hy
    return hx, hy


def mover(c: cty.Country):
    """Testland's lon, lat -> the sample's: 60-66 E, 40-46 N onto the inner rectangle, then to degrees."""
    hx, hy = inner_rectangle(c)

    def move(lon: float, lat: float) -> tuple[float, float]:
        xy = np.array([[-hx + (lon - 60.0) / 6.0 * 2 * hx, -hy + (lat - 40.0) / 6.0 * 2 * hy]])
        x, y = cty._to_degrees(xy)[0]
        return round(float(x), 4), round(float(y), 4)
    return move


def write_lines(out: Path, move) -> None:
    fc = json.loads((SRC / "test_lines.geojson").read_text(encoding="utf-8"))
    for f in fc["features"]:
        f["geometry"]["coordinates"] = [list(move(x, y)) for x, y in f["geometry"]["coordinates"]]
    feats = ",\n".join("    " + json.dumps(f) for f in fc["features"])
    (out / "test_lines.geojson").write_text(
        '{\n  "type": "FeatureCollection",\n  "name": "test_lines",\n'
        '  "crs": { "type": "name", "properties": { "name": "urn:ogc:def:crs:OGC:1.3:CRS84" } },\n'
        f'  "features": [\n{feats}\n  ]\n}}\n', encoding="utf-8")


def write_points(out: Path, move) -> None:
    with (SRC / "test_points.csv").open(encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f))
    with (out / "test_points.csv").open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["cluster", "lat", "lon", "urban"])
        for r in rows:
            lon, lat = move(float(r["lon"]), float(r["lat"]))
            w.writerow([r["cluster"], lat, lon, r["urban"]])


def write_1252(out: Path, text: dict[str, str]) -> None:
    lines = (SRC / "test_values_1252.csv").read_bytes().decode("cp1252").split("\n")
    lines = [lines[0]] + [";".join([replace(x.split(";")[0], text), *x.split(";")[1:]]) if x else x for x in lines[1:]]
    (out / "test_values_1252.csv").write_bytes("\n".join(lines).encode("cp1252"))


def write_xlsx(out: Path, text: dict[str, str]) -> None:
    import openpyxl
    with (out / "test_values.csv").open(encoding="utf-8", newline="") as f:
        rows = list(csv.reader(f))
    left_out = (text["Elsbrige"], "Nowhere Test Place")
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "values"
    ws.append(rows[0])
    for name, value in rows[1:]:
        if name not in left_out:
            ws.append([name, float(value) if "." in value else int(value)])
    about = wb.create_sheet("about")
    about.append(["Made-up test values for the sample's districts (CC0), for Anora's browser checks."])
    wb.properties.creator = "anora"
    wb.properties.created = wb.properties.modified = datetime.datetime(2027, 1, 1)
    wb.save(out / "test_values.xlsx")


def write_tif(out: Path, c: cty.Country) -> tuple[float, float, float, float]:
    """14 x 14 cells over the sample's bounds and one cell beyond, cell (r, c) holding 1 + c + 14 r, nodata in the
    top-left cell (outside the coast), as testland/test_grid.tif."""
    import rasterio
    from rasterio.transform import from_origin
    lon0, lat0 = cty._to_degrees(np.array(c.coast.bounds[:2])[None, :])[0]
    lon1, lat1 = cty._to_degrees(np.array(c.coast.bounds[2:])[None, :])[0]
    dx, dy = math.ceil((lon1 - lon0) / 12 * 100) / 100, math.ceil((lat1 - lat0) / 12 * 100) / 100
    west, north = round(math.floor(lon0 * 100) / 100 - dx, 2), round(math.ceil(lat1 * 100) / 100 + dy, 2)
    values = (1 + np.arange(14)[None, :] + 14 * np.arange(14)[:, None]).astype("float32")
    values[0, 0] = -9999
    with rasterio.open(out / "test_grid.tif", "w", driver="GTiff", width=14, height=14, count=1, dtype="float32",
                       crs="EPSG:4326", transform=from_origin(west, north, dx, dy), nodata=-9999) as dst:
        dst.write(values, 1)
    return west, north, dx, dy


def write_polygons(path: Path, west: float, south: float, east: float, north: float) -> None:
    """make_dropzone.py's four squares, on the sample's grid (that file is loaded by path: this one is too, by the
    tests)."""
    import importlib.util
    spec = importlib.util.spec_from_file_location("make_dropzone", HERE / "make_dropzone.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    mod.write_polygons(path, west, south, east, north)


def main(argv: list[str]) -> int:
    out = Path(argv[0]) if argv else OUT
    out.mkdir(parents=True, exist_ok=True)
    c = cty.make_country()
    text, _, _ = names()
    for name in ("test_values.csv", "test_outcome.csv", "test_map_values.csv", "literacy.csv", "few_values.csv",
                 "test_old_values.csv"):
        write_csv(out, name, text)
    write_csv(out, "parent_survey.csv", text, cols=(0, 1))
    move = mover(c)
    write_lines(out, move)
    write_points(out, move)
    write_1252(out, text)
    write_xlsx(out, text)
    grid = write_tif(out, c)
    west, north, dx, dy = grid
    write_polygons(out / "test_polygons.geojson", west, round(north - 14 * dy, 4), round(west + 14 * dx, 4), north)
    print(f"wrote {out}: Testland's files under the sample's names; the grid's west, north and cells {grid}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
