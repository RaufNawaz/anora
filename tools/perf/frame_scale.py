"""Time build_frame's steps on a synthetic country of India's size: 70-90 E, 10-30 N (about 4.5 million km2),
26 x 27 square districts in 6 x 6 states. With a resolution (3-7) it builds at that one; without, the default.

    .venv/Scripts/python tools/perf/frame_scale.py 5 6"""
from __future__ import annotations

import sys
import time

import geopandas as gpd
import numpy as np
import pandas as pd
import shapely
from shapely.geometry import box

from anora.frame import build as fb
from anora.frame.model import BoundaryLevel, BoundarySet


def level(lv, name, rows, geoms):
    df = gpd.GeoDataFrame(pd.DataFrame(rows, columns=["unit_id", "name", "name_alt", "parent_id"]),
                          geometry=geoms, crs=4326)
    return BoundaryLevel(level=lv, name=name, name_plural=name + "s", units=df)


def country() -> BoundarySet:
    W, S, E, N, nx, ny = 70.0, 10.0, 90.0, 30.0, 26, 27
    xs, ys = np.linspace(W, E, nx + 1), np.linspace(S, N, ny + 1)
    sx, sy = np.linspace(W, E, 7), np.linspace(S, N, 7)
    states = [(f"S{a}{b}", f"State {a}{b}", None, "XX") for a in range(6) for b in range(6)]
    sgeo = [box(sx[a], sy[b], sx[a + 1], sy[b + 1]) for a in range(6) for b in range(6)]
    rows, geo = [], []
    for a in range(nx):
        for b in range(ny):
            g = box(xs[a], ys[b], xs[a + 1], ys[b + 1])
            c = shapely.centroid(g)
            sa, sb = min(5, int((c.x - W) / (E - W) * 6)), min(5, int((c.y - S) / (N - S) * 6))
            rows.append((f"D{a}_{b}", f"District {a} {b}", None, f"S{sa}{sb}"))
            geo.append(g)
    return BoundarySet(country="XXX", country_name="Bigland", provider="local", version="1", licence="",
                       redistributable=True,
                       levels=[level(0, "country", [("XX", "Bigland", None, None)], [box(W, S, E, N)]),
                               level(1, "state", states, sgeo), level(2, "district", rows, geo)])


def clock(label, f):
    t = time.perf_counter()
    out = f()
    print(f"  {label:<26}{time.perf_counter() - t:8.2f} s", flush=True)
    return out


if __name__ == "__main__":
    bs = country()
    for res in [int(a) for a in sys.argv[1:]] or [None]:
        print(f"resolution {res or 'default'}")
        f = clock("build_frame", lambda res=res: fb.build_frame(bs, h3_res=res))
        print(f"  {'':<26}{len(f.grid):,} cells, {len(f.crosswalk):,} crosswalk rows")
