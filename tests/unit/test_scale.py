"""India's size end to end (phase 10), run only with ANORA_SCALE=1 (a few minutes): a 4.5 million km2 country of
702 districts in 36 states (tools/perf/frame_scale.py), its frame at the default resolution, two 2,000 x 2,000
rasters imported (one read and in bands: the same values), and a test of one on the other at hexagon level with
district fixed effects (hundreds of dummies: the wide path) equal to the viewer's exact least squares."""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
import rasterio
from rasterio.transform import from_origin

from anora import project as proj
from anora.analysis.context import project_context_for
from anora.frame.build import build_frame
from anora.frame.io import write_frame
from anora.ingest import raster as ra
from anora.stats import linalg
from anora.stats.design import cj_data
from anora.stats.models import fit_ols
from anora.stats.run import run_spec

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools" / "perf"))
from frame_scale import country

pytestmark = pytest.mark.skipif(os.environ.get("ANORA_SCALE") != "1",
                                reason="India-sized; runs only when ANORA_SCALE=1 is set")
CELLS = 2000                                    # 0.0101 degree over 69.9-90.1 E, 9.9-30.1 N


def tif(path, seed):
    r, c = np.mgrid[0:CELLS, 0:CELLS] / CELLS
    data = (10 + 5 * np.sin(6 * r) * np.cos(4 * c) + np.random.default_rng(seed).normal(size=(CELLS, CELLS)))
    with rasterio.open(path, "w", driver="GTiff", width=CELLS, height=CELLS, count=1, dtype="float32",
                       crs="EPSG:4326", transform=from_origin(69.9, 30.1, 20.2 / CELLS, 20.2 / CELLS)) as dst:
        dst.write(data.astype("float32"), 1)
    return path


@pytest.fixture(scope="module")
def big(tmp_path_factory):
    root = tmp_path_factory.mktemp("big") / "p"
    f = build_frame(country())
    write_frame(f, root / "build" / "frame")
    meta = json.loads((root / "build" / "frame" / "frame.json").read_text(encoding="utf-8"))
    names = {int(k): v for k, v in meta["level_names"].items()}
    p = proj.Project(folder=root, country="XXX", country_name="Bigland", provider="local", provider_version="1",
                     licence="", redistributable=True, crs=meta["crs"], h3_res=meta["h3_res"],
                     h3_parent_res=meta["h3_parent_res"], cell_cap=60_000, level_names=names,
                     level_names_plural={k: v + "s" for k, v in names.items()})
    p.save()
    return p, len(f.grid)


def test_india_sized(big, tmp_path, monkeypatch):
    p, n_cells = big
    assert n_cells > 15_000
    assert not ra.add_raster(p, tif(tmp_path / "y.tif", 1), key="yy").failed
    assert not ra.add_raster(p, tif(tmp_path / "x.tif", 2), key="xx").failed
    one = pd.read_parquet(p.folder / "build" / "layers" / "xx.parquet").set_index("unit_id")["xx_mean"]
    monkeypatch.setattr(ra, "MAX_CELLS", CELLS * 150)             # 14 bands
    assert not ra.add_raster(p, tmp_path / "x.tif", key="xb").failed
    banded = pd.read_parquet(p.folder / "build" / "layers" / "xb.parquet").set_index("unit_id")["xb_mean"]
    assert np.allclose(one.to_numpy(), banded.reindex(one.index).to_numpy(), rtol=1e-12, equal_nan=True)

    ctx = project_context_for(p.folder)
    fe = next(u for u in ctx.units if u.startswith("district"))
    spec = {"y": {"key": "yy_mean", "tf": "none"}, "x": [{"key": "xx_mean", "tf": "none", "sign": "+"}], "c": [],
            "model": "ols", "se": fe, "fe": fe, "unit": "hex", "seed": 1, "perms": 99, "mperms": 99}
    d = cj_data(ctx, spec, "hex")
    assert d["n"] > 15_000 and d["k"] > linalg.EXACT_K, (d["n"], d["k"])
    wide = fit_ols(d["X"], d["y"], d["n"], d["cl"])
    monkeypatch.setattr(linalg, "EXACT_K", 10**6)
    exact = fit_ols(d["X"], d["y"], d["n"], d["cl"])
    assert np.allclose(wide["beta"], exact["beta"], rtol=1e-9, atol=1e-12)
    V = np.asarray(exact["Vr"])                                     # near-zero covariances cancel: floor at its scale
    assert np.allclose(wide["Vr"], V, rtol=1e-9, atol=1e-9 * np.abs(np.diag(V)).max())
    monkeypatch.setattr(linalg, "EXACT_K", 200)
    res = run_spec(ctx, spec, "hex", False)
    assert "error" not in res and res["n"] == d["n"]
