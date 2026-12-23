"""Task E: fragility and the spatial-noise placebo against the recorded specifications.

d is the recorded cjData with its arrays restored, F the recorded fit (viewer lines 4197-4201, as
runSpec builds them). fragility(ctx, u, d, F, pois, cls) is compared with runSpec.frag;
placebo(ctx, spec, u, d, F, pois, cls)[j] with the `placebo` of the j-th term whose role is "x".
When runSpec.few is true the caller does not run the placebo (line 4224): only the recorded None
is checked there.

Estimates to relative 1e-9; counts, names, bandwidths and the placebo p-values (counts over seeded
draws) exactly; p-values from the t and normal distributions to absolute 1e-6 (section 0).
"""
import goldens
import numpy as np
import pytest
import recording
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


def _same(got, want, path, pkey=False):
    """Exact for text, booleans and integers; relative 1e-9 for estimates; absolute 1e-6 for the
    distribution p-values under a refit's `p`."""
    if isinstance(want, dict):
        assert isinstance(got, dict), f"{path}: expected a dict, got {type(got).__name__}"
        assert set(got) == set(want), f"{path}: keys {sorted(got)} != {sorted(want)}"
        for k, w in want.items():
            _same(got[k], w, f"{path}.{k}", pkey=(k == "p" and path.endswith(".fit")))
    elif isinstance(want, list):
        assert isinstance(got, list), f"{path}: expected a list, got {type(got).__name__}"
        assert len(got) == len(want), f"{path}: length {len(got)} != {len(want)}"
        for i, (g, w) in enumerate(zip(got, want)):
            _same(g, w, f"{path}[{i}]", pkey)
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
    s, spec, u, d, F, pois, cls = _inputs(name)
    got = fragility(pk_context(), u, d, F, pois, cls, spec)
    want = s["runSpec"]["frag"]
    if got is not None:
        # three points where the viewer's fragility check was wrong, checked against a direct fit (recording.py)
        recording.check(pk_context(), spec, {"frag": got, "n": d["n"]}, {"frag": want})
    _same(got, want, "frag")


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
