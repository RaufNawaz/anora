"""Fixed effects absorbed (anora.stats.absorb) against the same test fitted with dummy columns, on a made-up
country of 1,200 hexagons in 300 districts: wide enough (k > ABSORB_K) that run_spec absorbs by itself.

Every number of the full result is held to relative 1e-9 (the two differ at about 1e-12), but for what differs by
design (kappa; a refit's coefficients on the dummies, not returned) or by the dummy fit's rounding or design (a
tie in Cook's distance broken by rounding; no refit when the province holding the base group is dropped). The
recorded Pakistan tests are held to the viewer's results by tests/parity/test_absorb.py."""
from __future__ import annotations

import math

import numpy as np
import pytest

from anora.stats import absorb
from anora.stats.context import Context, UnitGeometry, UnitTable, Variable
from anora.stats.design import cj_data
from anora.stats.run import run_spec


def country(n: int = 1200, districts: int = 300, provinces: int = 9, seed: int = 3) -> Context:
    """A square grid of hexagons with rook neighbours, districts and provinces blocks of it, y on x, z, district."""
    side = math.ceil(math.sqrt(n))
    rng = np.random.default_rng(seed)
    r, c = np.divmod(np.arange(n), side)
    db, pb = max(1, round(side / math.sqrt(districts))), max(1, round(side / math.sqrt(provinces)))
    dist = [f"d{a:03d}_{b:03d}" for a, b in zip(r // db, c // db, strict=True)]
    prov = [f"p{a}_{b}" for a, b in zip(r // pb, c // pb, strict=True)]
    eff = {d: rng.normal() for d in set(dist)}
    x, z = rng.lognormal(size=n), rng.normal(size=n)
    y = 0.3 * np.log1p(x) + 0.5 * z + np.array([eff[d] for d in dist]) + rng.normal(size=n)
    within = np.array([hash(d) % 7 for d in dist], dtype=float)          # constant within each district
    nb = [[j for j in (i - side, i - 1, i + 1, i + side)
           if 0 <= j < n and (j // side == i // side or j % side == i % side)] for i in range(n)]
    ids = [f"h{i}" for i in range(n)]
    cols = {"y": y.tolist(), "x": x.tolist(), "z": z.tolist(), "w": within.tolist()}
    geo = UnitGeometry("hex", nb, np.column_stack([68 + 9 * c / side, 24 + 9 * r / side]).tolist(), dist, prov)
    return Context(units=["hex", "district", "province"],
                   unit1={"hex": "hexagon", "district": "district", "province": "province"},
                   unitn={"hex": "hexagons", "district": "districts", "province": "provinces"},
                   tables={"hex": UnitTable("hex", ids, ids, cols),
                           **{lv: UnitTable(lv, s, s) for lv, s in (("district", sorted(set(dist))),
                                                                    ("province", sorted(set(prov))))}},
                   geometry={"hex": geo}, variables={k: Variable(k, k, "g", ["hex"]) for k in cols},
                   groups={"district": ["hex"], "province": ["hex"]},
                   fe_at={"district": ["hex"], "province": ["hex"]}, expo=[], cuts=[50, 100])


def spec(**kw) -> dict:
    return {"y": {"key": "y", "tf": "none"}, "x": [{"key": "x", "tf": "log1p", "sign": "+"}],
            "c": [{"key": "z", "tf": "none"}], "model": "ols", "se": "district", "fe": "district", "unit": "hex",
            "seed": 1, "perms": 99, "mperms": 99, **kw}


@pytest.fixture(scope="module")
def ctx():
    return country()


def both(ctx, s, monkeypatch):
    """run_spec's full result absorbed (as run_spec chooses at this width) and with dummies."""
    assert cj_data(ctx, s, "hex", absorb=True).get("absorbed")
    a = run_spec(ctx, s, "hex", True)
    monkeypatch.setattr(absorb, "ABSORB_K", 10**9)
    assert not cj_data(ctx, s, "hex", absorb=True).get("absorbed")
    d = run_spec(ctx, s, "hex", True)
    monkeypatch.undo()
    return a, d


def same(a, d, path=""):
    """Assert a (absorbed) equals d (dummies) to relative 1e-9, but for the points in the module docstring."""
    if isinstance(d, dict):
        assert set(a) == set(d), path
        for k in d:
            if path + "." + k in (".kappa", ".frag.top"):
                continue
            if path.startswith(".frag.lopo") and k == "fit" and d[k] is None:
                continue                                     # the province of the base group: see the docstring
            same(a[k], d[k], path + "." + k)
    elif isinstance(d, list | np.ndarray):
        d = list(d)
        if path.startswith(".frag") and path.endswith((".b", ".p")):
            d = d[:len(a)]                                   # the named terms; the dummies' are not returned
        assert len(a) == len(d), path
        for i, (u, v) in enumerate(zip(a, d, strict=True)):
            same(u, v, f"{path}[{i}]")
    elif isinstance(d, float) and isinstance(a, float):
        assert a == pytest.approx(d, rel=1e-9, abs=1e-12, nan_ok=True), path
    else:
        assert a == d, path


@pytest.mark.parametrize("se", ["district", "classical", "robust"])
def test_absorbed_equals_dummies(ctx, se, monkeypatch):
    a, d = both(ctx, spec(se=se), monkeypatch)
    assert "error" not in a and a["k"] == d["k"] > absorb.ABSORB_K
    same(a, d)
    assert a["frag"]["top"]["D"] == pytest.approx(d["frag"]["top"]["D"], rel=1e-9)    # a tie, or the same unit


def test_a_regressor_the_fixed_effects_absorb_is_refused_alike(ctx, monkeypatch):
    s = spec(c=[{"key": "w", "tf": "none"}])                 # w is constant within each district
    a, d = both(ctx, s, monkeypatch)
    assert a == d and "fixed effects absorb it" in a["error"]


def test_narrow_designs_keep_the_dummies(ctx):
    s = spec(fe="province")
    assert not cj_data(ctx, s, "hex", absorb=True).get("absorbed")
    assert set(cj_data(ctx, s, "hex", absorb=True)) == set(cj_data(ctx, s, "hex"))
    assert not cj_data(ctx, spec(model="poisson", y={"key": "w", "tf": "none"}), "hex", absorb=True).get("absorbed")


def _absorbed_entry(ctx):
    """A logged test fitted the absorbed way, as run_and_log makes it."""
    from anora.analysis.log import entry_of
    s = spec()
    assert cj_data(ctx, s, "hex", absorb=True).get("absorbed")
    res = run_spec(ctx, s, "hex", True)
    assert "error" not in res
    return entry_of(s, res, 1, "2026-12-22T00:00:00.000Z", "test")


def _reproduces(lang, got, e):
    from anora.codegen import runlocal
    res = runlocal.compare(e, got)
    assert res["ok"], f"{lang}: " + "; ".join(res["problems"])


# The generated code still writes the fixed effects as dummies (i.district, factor(district), C(district)): it must
# reproduce the absorbed fit's logged estimates to runlocal's 1e-6, as it does the dummy fit's.
def test_generated_python_reproduces_an_absorbed_test(ctx, tmp_path):
    from anora.codegen import runlocal
    e = _absorbed_entry(ctx)
    _reproduces("python", runlocal.run_python(e, ctx, tmp_path), e)


@pytest.mark.stata
def test_generated_stata_reproduces_an_absorbed_test(ctx, tmp_path):
    from anora.codegen import runlocal
    from anora.external import find_stata, stata_places
    stata = find_stata()
    if stata is None:
        pytest.skip("Stata not found: looked for " + ", ".join(stata_places()))
    e = _absorbed_entry(ctx)
    _reproduces("stata", runlocal.run_stata(e, ctx, tmp_path, stata=stata), e)


@pytest.mark.rlang
def test_generated_r_reproduces_an_absorbed_test(ctx, tmp_path):
    from anora.codegen import runlocal
    from anora.external import find_rscript, rscript_places
    rscript = find_rscript()
    if rscript is None:
        pytest.skip("Rscript not found: looked for " + ", ".join(rscript_places()))
    e = _absorbed_entry(ctx)
    from anora.codegen.r import r_code
    missing = runlocal.r_missing(str(rscript), tuple(runlocal.r_packages(r_code(ctx, e))))
    if missing:
        pytest.skip(f"R package(s) missing: {', '.join(missing)} (not installed for {rscript})")
    _reproduces("r", runlocal.run_r(e, ctx, tmp_path, rscript=rscript), e)
