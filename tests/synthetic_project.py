"""A small made-up country for tests of anora.analysis: a 6 x 6 block of one-degree squares at
40-46 degrees north (district-like units), in three columns of 12 (province-like units), built by
the real frame builder, with data layers written as the dataset import writes them."""
from __future__ import annotations

from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
from shapely.geometry import box

from anora.author import author, prefix
from anora.frame.build import build_frame
from anora.frame.io import write_frame
from anora.frame.model import BoundaryLevel, BoundarySet
from anora.frame.providers import pluralise

TOP = "province or territory"
FINE = "first-level administrative subdivision of the country"
TOP_KEY = "province_or_territory"
FINE_KEY = "first_level_administrative_sub"


def tid(root, n: int) -> str:
    """The id run_and_log gives this machine's author's n-th test in the project at root (their initials when set)."""
    from anora.analysis.log import read_log
    return f"{prefix(read_log(root), author(root))}-{n}"


def after(id_: str, k: int = 1) -> str:
    """The id k tests after id_ by the same author ("a-3", 1 -> "a-4")."""
    who, n = id_.rsplit("-", 1)
    return f"{who}-{int(n) + k}"


def _level(level, name, rows, geoms):
    df = gpd.GeoDataFrame(pd.DataFrame(rows, columns=["unit_id", "name", "name_alt", "parent_id"]),
                          geometry=geoms, crs=4326)
    return BoundaryLevel(level=level, name=name, name_plural=pluralise(name), units=df)


def build(root: Path, seed: int = 1) -> dict:
    """Write build/frame, build/layers and recipes under root. Returns the layer values by unit."""
    fine_rows, fine_geoms = [], []
    for c in range(6):
        for r in range(6):
            fine_rows.append((f"D{c}{r}", f"District {c}{r}", None, f"P{c // 2}"))
            fine_geoms.append(box(60 + c, 40 + r, 61 + c, 41 + r))
    top_rows = [(f"P{p}", f"Province {p}", None, "XX") for p in range(3)]
    top_geoms = [box(60 + 2 * p, 40, 62 + 2 * p, 46) for p in range(3)]
    bs = BoundarySet(
        country="XXX", country_name="Testland", provider="local", version="1", licence="", redistributable=True,
        levels=[_level(0, "country", [("XX", "Testland", None, None)], [box(60, 40, 66, 46)]),
                _level(1, TOP, top_rows, top_geoms), _level(2, FINE, fine_rows, fine_geoms)],
    )
    write_frame(build_frame(bs, h3_res=3), root / "build" / "frame")

    rng = np.random.default_rng(seed)
    ids = [r[0] for r in fine_rows]
    # Province P2 (columns 4 and 5) holds most of the count.
    x1 = np.array([int(rng.integers(0, 20)) + (40 if i[1] in "45" else 0) for i in ids])
    c1 = rng.normal(size=36)
    pop = rng.integers(1000, 5000, size=36)
    y = 3 + 0.4 * np.log1p(x1) + 0.5 * c1 + rng.normal(scale=0.5, size=36)
    n_cases = rng.poisson(np.exp(0.5 + 0.03 * x1))
    layers = {
        "shrines": pd.DataFrame({"unit_id": ids, "n_shrines": x1}),
        "welfare": pd.DataFrame({"unit_id": ids, "welfare": y, "lights": c1}),
        "census": pd.DataFrame({"unit_id": ids + [f"P{p}" for p in range(3)],
                                "population": list(pop) + [int(pop[12 * p:12 * p + 12].sum()) for p in range(3)]}),
        "cases": pd.DataFrame({"unit_id": ids, "value": n_cases}),
    }
    (root / "build" / "layers").mkdir(parents=True, exist_ok=True)
    (root / "recipes").mkdir(parents=True, exist_ok=True)
    for k, df in layers.items():
        df.to_parquet(root / "build" / "layers" / f"{k}.parquet", index=False)
    # As anora.ingest.recipe writes them: [source], [match], one [[columns]] per value column.
    columns = {
        "shrines": ['name = "n_shrines"\nlabel = "Shrines (count)"\nunit = "shrines"\ndirection = ""\ncount = true'],
        "welfare": ['name = "welfare"\nlabel = "Welfare index"\ndirection = "higher is better"',
                    'name = "lights"\nlabel = "Night lights"'],
        "census": ['name = "population"\nlabel = "Population"\npopulation = true\ncount = true\nyear = "2023"'],
        "cases": ['name = "value"\nlabel = "Cases"\ncount = true\ncaveat = "made up"'],
    }
    for k, cols in columns.items():
        level = "" if k == "census" else "level = 2\n"     # census spans two levels: no level, ids decide
        text = (f'[source]\nfile = "{k}.csv"\nsha256 = "{k}0000"\nformat = "csv"\n\n[match]\n{level}'
                'key_column = "code"\nby = "code"\n' + "".join(f"\n[[columns]]\n{c}\n" for c in cols))
        (root / "recipes" / f"{k}.toml").write_text(text, encoding="utf-8", newline="\n")
    return {"ids": ids, "x1": x1, "parent": [r[3] for r in fine_rows]}


def spec(**kw) -> dict:
    s = {"statement": "test", "fe": None, "exposure": None, "weights": "contig", "k": 6, "perms": 199,
         "mperms": 199, "seed": 7, "places": None, "composite": None, "unit": FINE_KEY, "model": "ols",
         "se": "hc1", "y": {"key": "welfare", "tf": "none"}, "x": [{"key": "n_shrines", "tf": "log1p", "sign": "+"}],
         "c": [{"key": "lights", "tf": "none"}]}
    s.update(kw)
    return s
