"""Make "Testland": a small made-up country built from local files, with one dataset imported, so the
release pipeline (and anyone without network access) can open the whole app and drive it in a browser.

    python tools/ci/testland.py FOLDER      # then: anora open --project FOLDER/project

Four provinces of 3 x 6 degrees, each of 18 one-degree districts (72 in all), and values.csv with pop,
lights, schools and poverty per district (seeded, so every run is the same). Uses the `anora` on PATH,
as a user would: the commands are the ones in the README.
"""
from __future__ import annotations

import csv
import json
import random
import shutil
import subprocess
import sys
from pathlib import Path


def box(x0, y0, x1, y1):
    return {"type": "Polygon", "coordinates": [[[x0, y0], [x1, y0], [x1, y1], [x0, y1], [x0, y0]]]}


def write_sources(src: Path) -> None:
    rng = random.Random(3)
    prov, dist, rows = [], [], []
    for p in range(4):
        prov.append({"type": "Feature", "properties": {"pid": f"P{p}", "pname": f"Province {p}"},
                     "geometry": box(70 + 3 * p, 30, 73 + 3 * p, 36)})
        for c in range(3):
            for r in range(6):
                did = f"D{p}{c}{r}"
                dist.append({"type": "Feature", "properties": {"did": did, "dname": f"District {p}-{c}{r}", "pid": f"P{p}"},
                             "geometry": box(70 + 3 * p + c, 30 + r, 71 + 3 * p + c, 31 + r)})
                pop, lights = rng.randint(5000, 90000), rng.random() * 10
                rows.append([did, pop, round(lights, 3), int(pop / 3000 + lights * 2 + rng.random() * 5),
                             round(0.6 - 0.03 * lights + rng.gauss(0, 0.05), 4)])
    src.mkdir(parents=True, exist_ok=True)
    for name, feats in (("provinces", prov), ("districts", dist)):
        (src / f"{name}.geojson").write_text(json.dumps({"type": "FeatureCollection", "features": feats}), encoding="utf-8")
    with open(src / "values.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["did", "pop", "lights", "schools", "poverty"])
        w.writerows(rows)


def main(argv: list[str]) -> int:
    if len(argv) != 1:
        print(__doc__)
        return 2
    root = Path(argv[0]).resolve()
    if root.exists():
        shutil.rmtree(root)
    src, proj = root / "sources", root / "project"
    write_sources(src)
    exe = shutil.which("anora") or str(Path(sys.executable).with_name("anora"))
    steps = [
        ["new", str(proj), "--country", "TST", "--provider", "local", "--country-name", "Testland",
         "--level", f"{src / 'provinces.geojson'}:pid:pname", "--level", f"{src / 'districts.geojson'}:did:dname:pid",
         "--level-names", "province,district", "--add-country-level", "--licence", "CC0", "--publisher", "Anora tests"],
        ["frame", "build", "--project", str(proj)],
        ["data", "add", str(src / "values.csv"), "--project", str(proj), "--level", "district", "--key", "did", "--by", "code"],
    ]
    for step in steps:
        print("$ anora " + " ".join(step), flush=True)
        if subprocess.run([exe, *step], check=False).returncode != 0:
            print(f"failed: anora {step[0]}", file=sys.stderr)
            return 1
    print(f"Testland is ready: anora open --project {proj}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
