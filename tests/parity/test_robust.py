"""Task E: fragility and the spatial-noise placebo against the recorded specifications.

d is the recorded cjData with its arrays restored, F the recorded fit (viewer lines 4197-4201, as
runSpec builds them). fragility(ctx, u, d, F, pois, cls) is compared with runSpec.frag;
placebo(ctx, spec, u, d, F, pois, cls)[j] with the `placebo` of the j-th term whose role is "x".
When runSpec.few is true the caller does not run the placebo (line 4224): only the recorded None
is checked there.

Estimates to relative 1e-9; counts, names, bandwidths and the placebo p-values (counts over seeded
draws) exactly; p-values from the t and normal distributions to absolute 1e-6 (section 0).
"""
import re

import goldens
import numpy as np
import pytest
from pk import pk_context

from anora.stats.robust import fragility, placebo


def _case(name):
    return pytest.param(name, marks=pytest.mark.slow) if "_hex_" in name else name


SPECS = [_case(n) for n in goldens.spec_names(include_refused=False)]

_MAX_REL = [0.0]  # the largest relative difference seen in an estimate, for the report


def _rel(a, b):
    a, b = float(a), float(b)
    m = max(abs(a), abs(b))
    return 0.0 if m == 0 else abs(a - b) / m


def _inputs(name):
    s = goldens.load(f"specs/{name}.json.gz")
    spec, cj, fit = s["spec"], s["cjData"], s["fit"]
    d = dict(cj)
    d["y"] = np.asarray(cj["y"], dtype=np.float64)
    d["X"] = [np.asarray(c, dtype=np.float64) for c in cj["X"]]
    d["off"] = None if cj["off"] is None else np.asarray(cj["off"], dtype=np.float64)
    d["idx"] = np.asarray(cj["idx"], dtype=np.int64)
    d["cl"] = None if cj["cl"] is None else np.asarray(cj["cl"], dtype=np.int32)
    F = dict(fit)
    F["fitted"] = np.asarray(fit["fitted"], dtype=np.float64)
    F["resid"] = np.asarray(fit["resid"], dtype=np.float64)
    pois = spec["model"] == "poisson"
    cls = not pois and spec["se"] == "classical"
    return s, spec, spec["unit"], d, F, pois, cls


def _same(got, want, path, pkey=False, rebased=None):
    """Exact for text, booleans and integers; relative 1e-9 for estimates; absolute 1e-6 for the
    distribution p-values under a refit's `p`. A leave-one-province-out fit where the viewer recorded
    None (it cannot refit without the base fixed-effect group; refit makes another the base) is the one
    deliberate difference: its index goes to rebased, for test_fragility to check against a refit."""
    if isinstance(want, dict):
        assert isinstance(got, dict), f"{path}: expected a dict, got {type(got).__name__}"
        assert set(got) == set(want), f"{path}: keys {sorted(got)} != {sorted(want)}"
        for k, w in want.items():
            _same(got[k], w, f"{path}.{k}", (k == "p" and path.endswith(".fit")), rebased)
    elif isinstance(want, list):
        assert isinstance(got, list), f"{path}: expected a list, got {type(got).__name__}"
        assert len(got) == len(want), f"{path}: length {len(got)} != {len(want)}"
        for i, (g, w) in enumerate(zip(got, want)):
            _same(g, w, f"{path}[{i}]", pkey, rebased)
    elif want is None and rebased is not None and re.fullmatch(r"frag\.lopo\[\d+\]\.fit", path) and isinstance(got, dict):
        rebased.append(int(path[len("frag.lopo["):-len("].fit")]))
    elif want is None or isinstance(want, (bool, str)):
        assert got == want and type(got) is type(want), f"{path}: {got!r} != {want!r}"
    elif pkey:  # jStat underflows to 0 where scipy does not: JSON then holds the integer 0
        assert got is not None and goldens.close(float(got), float(want), rel=0.0, abs_=1e-6), f"{path}: {got!r} != {want!r}"
    elif isinstance(want, int):
        assert got == want, f"{path}: {got!r} != {want!r}"
    else:
        assert got is not None, f"{path}: got None, expected {want!r}"
        assert goldens.close(float(got), want, rel=1e-9), f"{path}: {got!r} != {want!r}"
        _MAX_REL[0] = max(_MAX_REL[0], _rel(got, want))


@pytest.mark.parametrize("name", SPECS)
def test_fragility(name):
    s, _, u, d, F, pois, cls = _inputs(name)
    ctx = pk_context()
    got = fragility(ctx, u, d, F, pois, cls)
    rebased: list[int] = []
    _same(got, s["runSpec"]["frag"], "frag", rebased=rebased)
    check_rebased(name, got and got["lopo"], rebased)


def check_rebased(name, lopo, rebased):
    """Each lopo[i] in rebased (a fit where the viewer recorded None) is the refit on the province's
    complement with more._live_fe's columns (the empty dummies dropped, then the first one left, the
    base group being gone), one coefficient fewer than the viewer had. Also used by test_run."""
    if not rebased:
        return
    from anora.analysis.more import _live_fe
    from anora.stats.models import fit_ols, fit_poisson
    _, _, u, d, _, pois, _ = _inputs(name)
    ctx = pk_context()
    prov = np.array([ctx.group_of(ctx.top_group or "province", u)[f] for f in d["idx"]], dtype=object)   # as fragility
    X = np.column_stack(d["X"])
    nt = len(d["X"]) - (d["nFe"] or 0) - 1
    for i in rebased:
        keep = prov != lopo[i]["id"]
        Xk = _live_fe(X[keep], nt)
        assert Xk.shape[1] < int((X[keep] != 0).any(axis=0).sum()), f"lopo[{i}]: no base group was dropped"
        off = None if d["off"] is None else d["off"][keep]
        cl = None if d["cl"] is None else d["cl"][keep]
        n = int(keep.sum())
        ref = fit_poisson(list(Xk.T), d["y"][keep], off, n, cl) if pois else fit_ols(list(Xk.T), d["y"][keep], n, cl)
        _same(list(lopo[i]["fit"]["b"]), [float(v) for v in ref["beta"]], f"lopo[{i}].refit")   # estimates: relative 1e-9


@pytest.mark.parametrize("name", SPECS)
def test_placebo(name):
    s, spec, u, d, F, pois, cls = _inputs(name)
    rs = s["runSpec"]
    want = [t["placebo"] for t in rs["terms"] if t["role"] == "x"]
    if rs["few"]:
        assert all(w is None for w in want)  # the caller skips the placebo (line 4224)
        return
    got = placebo(pk_context(), spec, u, d, F, pois, cls)
    assert len(got) == len(want) == len(spec["x"])
    for j, (g, w) in enumerate(zip(got, want)):
        for key in ("passes", "bw", "R", "pN", "pK", "p", "capped"):
            # JSON writes 1.0 as 1, so a number is compared by value; None and booleans by kind too.
            assert g[key] == w[key], f"placebo[{j}].{key}: {g[key]!r} != {w[key]!r}"
            assert (g[key] is None) == (w[key] is None), f"placebo[{j}].{key}: {g[key]!r} != {w[key]!r}"
            assert isinstance(g[key], bool) == isinstance(w[key], bool), f"placebo[{j}].{key}: {g[key]!r}"
        _same({k: g[k] for k in ("Ix", "Inoise")}, {k: w[k] for k in ("Ix", "Inoise")}, f"placebo[{j}]")
        assert set(g) == set(w), f"placebo[{j}]: keys {sorted(g)} != {sorted(w)}"


def test_report_max_rel():
    """Not a check: prints the largest relative difference seen (run with -s, after the others)."""
    print(f"\nlargest relative difference in an estimate: {_MAX_REL[0]:.3g}")
