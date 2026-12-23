"""Fixed effects absorbed by demeaning (anora.stats.absorb) against the viewer's recorded results.

run_spec absorbs the fixed effects of an OLS only when the design is wider than ABSORB_K columns, which no
recorded test is. Here the threshold is lowered to 0, so every recorded OLS with fixed effects is fitted the
absorbed way, and its whole result (coefficients; classical, robust, clustered and Conley errors; the placebo's
counts; Moran's analytic moments; leverage, Cook's distance and every fragility refit; Wald, R², residuals) is
judged against the recording by test_run's rules: estimates to relative 1e-9, counts exactly.

Two things differ by design and are set aside: `kappa` (the absorbed fit's is the demeaned regressors'
condition number) and a refit's coefficients on the fixed-effect dummies (an absorbed refit returns the named
terms only, all that is read).

The three points where the recording itself is wrong (recording.py) are checked against a direct fit instead.
"""
import goldens
import numpy as np
import pytest
import recording
from pk import pk_context
from test_run import INDEX, _case, _judge

from anora.stats import absorb
from anora.stats.design import cj_data
from anora.stats.run import run_spec

FE_OLS = [r["name"] for r in INDEX if r["refused"] is None and r["name"].startswith("ols_") and "_fe_" in r["name"]]


def test_there_are_recorded_tests_to_absorb():
    assert len(FE_OLS) >= 4, FE_OLS


def _named_only(want, m):
    """want with each fragility refit's b and p cut to the m named terms."""
    frag = want.get("frag")
    if not frag:
        return want
    def cut(f):
        return None if f is None else {**f, "b": f["b"][:m], "p": f["p"][:m]}
    out = {**frag, "top": {**frag["top"], "fit": cut(frag["top"]["fit"])},
           "lopo": [{**o, "fit": cut(o["fit"])} for o in frag["lopo"]]}
    for key in ("lahore", "drop"):
        if frag.get(key) and "fit" in frag[key]:
            out[key] = {**frag[key], "fit": cut(frag[key]["fit"])}
    return {**want, "frag": out}


@pytest.mark.parametrize("name", [_case(n) for n in FE_OLS])
def test_absorbed_run_matches_the_recording(name, monkeypatch):
    monkeypatch.setattr(absorb, "ABSORB_K", 0)
    g = goldens.load(f"specs/{name}.json.gz")
    spec = g["spec"]
    ctx = pk_context()
    assert cj_data(ctx, spec, spec["unit"], absorb=True).get("absorbed")      # the absorbed path is the one tested
    got = run_spec(ctx, spec, spec["unit"], True)
    hidden = got.pop("_")
    want = _named_only(g["runSpec"], len(got["terms"]))
    assert got["kappa"] > 0
    got["kappa"] = want["kappa"]
    recording.check(ctx, spec, got, want)
    _judge(got, want, [name])
    h = g["hidden"]
    assert [int(i) for i in hidden["idx"]] == h["idx"]
    # Residuals and fitted values to 1e-9 of y's scale: a singleton's residual is 0 here and 1e-11 of rounding in
    # the recording, which no relative rule can compare.
    scale = 1e-9 * float(np.max(np.abs(h["y"])))
    for key in ("resid", "fitted", "y"):
        assert len(hidden[key]) == len(h[key])
        for i, (a, w) in enumerate(zip(np.asarray(hidden[key], dtype=np.float64).tolist(), h[key], strict=True)):
            assert goldens.close(a, w, rel=1e-9, abs_=scale), f"{name}._.{key}[{i}]: {a!r} != {w!r}"

