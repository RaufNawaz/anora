"""Time one test (anora.stats.run.run_spec) on a synthetic country of N hexagons, to find what fails first at
India's size (about 600,000 populated hexagons, 700 districts, 36 states).

    .venv/Scripts/python tools/perf/scale.py 10000 40000 160000

Hexagons sit on a square grid (rook neighbours), districts are blocks of the grid, y depends on x and the
district. Prints seconds per step; run_spec(full=False) skips the heavy checks, full=True runs them all."""
from __future__ import annotations

import math
import sys
import time

import numpy as np

from anora.stats.context import Context, UnitGeometry, UnitTable, Variable
from anora.stats.design import cj_data
from anora.stats.models import fit_ols
from anora.stats.run import run_spec


def country(n: int, districts: int = 700, states: int = 36, seed: int = 1) -> Context:
    side = math.ceil(math.sqrt(n))
    rng = np.random.default_rng(seed)
    r, c = np.divmod(np.arange(n), side)
    db = max(1, round(side / math.sqrt(districts)))          # district = a db x db block of hexagons
    sb = max(1, round(side / math.sqrt(states)))
    dist = [f"d{a}_{b}" for a, b in zip(r // db, c // db, strict=True)]
    prov = [f"p{a}_{b}" for a, b in zip(r // sb, c // sb, strict=True)]
    deff = {d: rng.normal() for d in set(dist)}
    x = rng.lognormal(size=n)
    z = rng.normal(size=n)
    y = 0.3 * np.log1p(x) + 0.5 * z + np.array([deff[d] for d in dist]) + rng.normal(size=n)
    lon, lat = 68 + 29 * c / side, 8 + 29 * r / side
    nb = [[j for j in (i - side, i - 1, i + 1, i + side)
           if 0 <= j < n and (j // side == i // side or j % side == i % side)] for i in range(n)]
    ids = [f"h{i}" for i in range(n)]
    table = UnitTable("hex", ids, ids, {"y": y.tolist(), "n_x": x.tolist(), "z": z.tolist()})
    geo = UnitGeometry("hex", nb, np.column_stack([lon, lat]).tolist(), dist, prov)
    var = {k: Variable(k, k, "g", ["hex"]) for k in ("y", "n_x", "z")}
    return Context(units=["hex", "district", "province"], unit1={"hex": "hexagon", "district": "district",
                   "province": "province"}, unitn={"hex": "hexagons", "district": "districts",
                   "province": "provinces"}, tables={"hex": table, **{lv: UnitTable(lv, s, s) for lv, s in
                   (("district", sorted(set(dist))), ("province", sorted(set(prov))))}}, geometry={"hex": geo}, variables=var,
                   groups={"district": ["hex"], "province": ["hex"]},
                   fe_at={"district": ["hex"], "province": ["hex"]}, expo=[], cuts=[50, 100])


SPEC = {"y": {"key": "y", "tf": "none"}, "x": [{"key": "n_x", "tf": "log1p", "sign": "+"}],
        "c": [{"key": "z", "tf": "none"}], "model": "ols", "se": "district", "fe": "district", "unit": "hex", "seed": 1,
        "perms": 999, "mperms": 199}


def clock(label: str, f):
    t = time.perf_counter()
    out = f()
    print(f"  {label:<28}{time.perf_counter() - t:8.2f} s", flush=True)
    return out


if __name__ == "__main__":
    for n in [int(a) for a in sys.argv[1:]] or [10_000]:
        ctx = clock(f"build n={n:,}", lambda n=n: country(n))
        d = clock("cj_data (sample, design)", lambda ctx=ctx: cj_data(ctx, SPEC, "hex"))
        print(f"  {'':<28}k = {d['k']} columns, {d['n'] * d['k'] * 8 / 2**20:,.0f} MB of design")
        clock("fit_ols", lambda d=d: fit_ols(d["X"], d["y"], d["n"], d["cl"]))
        clock("run_spec(full=False)", lambda ctx=ctx: run_spec(ctx, SPEC, "hex", False))
        if n <= 20_000:
            clock("run_spec(full=True)", lambda ctx=ctx: run_spec(ctx, SPEC, "hex", True))
