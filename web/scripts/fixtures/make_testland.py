"""Build Testland, the offline project the browser checks run on when no Pakistan copy is at hand (docs/PLAN_1_0.md,
F5): a 6 x 6 block of one-degree squares at 60-66 degrees east, 40-46 degrees north (the districts, ids D<column><row>
as in tests/synthetic_project.py), in three provinces of two columns each, made with `anora new` from two local
GeoPackages and built with `anora frame build`. No network. Its names are made up; testland.json (beside this file)
names what each check script reads, and the CSVs under testland/ hold the same made-up values as the Pakistan
fixtures, row for row, so every count and every statistic a script compares comes out as it does on Pakistan.

    python web/scripts/fixtures/make_testland.py <folder>      # writes <folder>/data and <folder>/proj

A checks script then runs on a throwaway copy of <folder>/proj (cp -r), served by `anora open`.
"""
from __future__ import annotations

import sys
from pathlib import Path

import geopandas as gpd
from shapely.geometry import box
from shapely.ops import unary_union

from anora import cli

PROVINCES = {"P0": "Highmoor", "P1": "Saltmarsh", "P2": "Eastfell"}
# Column by column, six rows each; columns 0-1 are Highmoor, 2-3 Saltmarsh, 4-5 Eastfell.
NAMES = [
    ["Alder Cross", "Fallowfield", "Brindle", "Corvan", "Dunmere", "Elsbridge"],
    ["Garrow Valley", "Hollin", "Ivyhurst", "Juniper", "Kestle", "Larkmoor"],
    ["Marrow Bay", "Nettlecombe", "Oakhurst", "Pellow", "Quarry End", "Rushmere"],
    ["Sedgefold", "Thornby", "Umberley", "Vexmoor", "Wrenfield", "Yarrowby"],
    ["Ashgrove", "Birchmoor", "Coldwater", "Dovecote", "Easterly", "Foxmere"],
    ["Greywater", "Heathmoor", "Ironhill", "Kingsmere", "Longmoor", "Millbrook"],
]


def write_country(folder: Path) -> tuple[Path, Path]:
    folder.mkdir(parents=True, exist_ok=True)
    p, d = folder / "provinces.gpkg", folder / "districts.gpkg"
    rows = [(f"D{c}{r}", NAMES[c][r], f"P{c // 2}", box(60 + c, 40 + r, 61 + c, 41 + r)) for c in range(6) for r in range(6)]
    # Each province is the union of its districts, so their shared edges have the same vertices.
    gpd.GeoDataFrame({"code": list(PROVINCES), "label": list(PROVINCES.values())},
                     geometry=[unary_union([x[3] for x in rows if x[2] == k]) for k in PROVINCES], crs=4326).to_file(p, driver="GPKG")
    gpd.GeoDataFrame({"code": [x[0] for x in rows], "label": [x[1] for x in rows], "prov": [x[2] for x in rows]},
                     geometry=[x[3] for x in rows], crs=4326).to_file(d, driver="GPKG")
    return p, d


def build(data: Path, proj: Path) -> int:
    """The boundaries into data, the project into proj (also tools/ci/make_ci_project.py's, CI's project)."""
    p, d = write_country(data)
    code = cli.main(["new", str(proj), "--country", "XXX", "--provider", "local",
                     "--level", f"{p}:code:label", "--level", f"{d}:code:label:prov",
                     "--add-country-level", "--country-name", "Testland", "--level-names", "province,district", "--h3", "5"])
    return code or cli.main(["frame", "build", "--project", str(proj)])


def main(argv: list[str]) -> int:
    if len(argv) != 1:
        print(__doc__)
        return 2
    root = Path(argv[0])
    return build(root / "data", root / "proj")


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
