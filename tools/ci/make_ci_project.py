"""Build the project CI's browser job opens, offline, until `anora demo` exists (docs/PLAN_1_0.md, F2).

    python tools/ci/make_ci_project.py FOLDER

Testland of tests/synthetic_project.py: 36 one-degree districts D<c><r> (60-66 E, 40-46 N, c the
column, r the row) in three provinces P0-P2 of two columns each, level 0 their union. The boundaries
are written as two GeoPackages beside FOLDER (FOLDER-sources/, which the project's sources.tsv names)
and go through the real `anora new --provider local` and `anora frame build`, so the checks, the
display files and anora.toml are the ones a person's project has; H3 resolution 5 gives 1,094
hexagons. The four data layers synthetic_project.build makes (seed 1) are written as CSVs and added
with `anora data add ... --level 2 --key code --by code`: shrines, welfare (with lights), census
(the district rows) and cases. Every value is made up. Nothing is fetched.

Exit 0 when built; 2 when FOLDER exists; otherwise the failing anora command's exit code.
"""
from __future__ import annotations

import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "tests"))

DATASETS = ("shrines", "welfare", "census", "cases")


def write_boundaries(out: Path) -> tuple[Path, Path]:
    """provinces.gpkg and districts.gpkg in out; each province is the union of its districts, so their
    edges share vertices and the coverage check sees no gap or overlap."""
    import geopandas as gpd
    from shapely.geometry import box
    from shapely.ops import unary_union

    out.mkdir(parents=True, exist_ok=True)
    rows = [(f"D{c}{r}", f"District {c}{r}", f"P{c // 2}", box(60 + c, 40 + r, 61 + c, 41 + r))
            for c in range(6) for r in range(6)]
    d = out / "districts.gpkg"
    gpd.GeoDataFrame({"code": [x[0] for x in rows], "label": [x[1] for x in rows], "prov": [x[2] for x in rows]},
                     geometry=[x[3] for x in rows], crs=4326).to_file(d, driver="GPKG")
    prov = [f"P{k}" for k in range(3)]
    p = out / "provinces.gpkg"
    gpd.GeoDataFrame({"code": prov, "label": [f"Province {k}" for k in range(3)]},
                     geometry=[unary_union([x[3] for x in rows if x[2] == k]) for k in prov],
                     crs=4326).to_file(p, driver="GPKG")
    return p, d


def write_datasets(out: Path) -> list[Path]:
    """The layers synthetic_project.build writes (seed 1), as the CSVs a person would add, keyed by `code`."""
    import pandas as pd
    import synthetic_project as sp

    with tempfile.TemporaryDirectory() as tmp:
        sp.build(Path(tmp))
        layers = {k: pd.read_parquet(Path(tmp) / "build" / "layers" / f"{k}.parquet") for k in DATASETS}
    files = []
    for k, df in layers.items():
        df = df[df["unit_id"].str.startswith("D")].rename(columns={"unit_id": "code"})
        f = out / f"{k}.csv"
        df.to_csv(f, index=False, lineterminator="\n")
        files.append(f)
    return files


def main(argv: list[str] | None = None) -> int:
    from anora import cli

    args = sys.argv[1:] if argv is None else argv
    if len(args) != 1:
        print(__doc__.strip().splitlines()[2].strip(), file=sys.stderr)
        return 2
    folder = Path(args[0]).resolve()
    if folder.exists():
        print(f"{folder} already exists; the CI project is built into a new folder", file=sys.stderr)
        return 2
    src = folder.parent / f"{folder.name}-sources"
    p, d = write_boundaries(src)
    steps = [["new", str(folder), "--country", "XXX", "--provider", "local", "--level", f"{p}:code:label",
              "--level", f"{d}:code:label:prov", "--add-country-level", "--country-name", "Testland",
              "--level-names", "province,district", "--licence", "made up for Anora's CI", "--h3", "5"],
             ["frame", "build", "--project", str(folder)]]
    steps += [["data", "add", str(f), "--level", "2", "--key", "code", "--by", "code", "--project", str(folder)]
              for f in write_datasets(src)]
    for step in steps:
        code = cli.main(step)
        if code != 0:
            print(f"make_ci_project: `anora {' '.join(step[:2])}` exited {code}", file=sys.stderr)
            return code
    print(f"CI project: {folder}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
