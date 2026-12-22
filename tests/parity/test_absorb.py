"""Fixed effects absorbed by demeaning (anora.stats.absorb) against the viewer's recorded results.

run_spec absorbs the fixed effects of an OLS only when the design is wider than ABSORB_K columns, which no
recorded test is. Here the threshold is lowered to 0, so every recorded OLS with fixed effects is fitted the
absorbed way, and its whole result (coefficients; classical, robust, clustered and Conley errors; the placebo's
counts; Moran's analytic moments; leverage, Cook's distance and every fragility refit; Wald, R², residuals) is
judged against the recording by test_run's rules: estimates to relative 1e-9, counts exactly.

Two things differ by design and are set aside: `kappa` (the absorbed fit's is the demeaned regressors'
condition number) and a refit's coefficients on the fixed-effect dummies (an absorbed refit returns the named
terms only, all that is read).

Three things differ because the recorded dummy fit is wrong there, by rounding or by its design; each is
checked here against a direct least-squares fit instead of the recording:

- A unit alone in its group (Islamabad, alone in its province) has leverage 1 and residual 0: its dummy fits it,
  and dropping it changes nothing, so its Cook's distance is 0. The dummy fit's h is 1 - 1e-16 and e 1e-16, so
  its D is rounding (5.1, or infinite), and Islamabad is named "the most influential" unit. Absorbed, D is 0, and
  the most influential unit (and the refit without it) is another.
- Of several units with leverage 1, the dummy fit names the one rounding puts highest; here the first.
- Dropping the province holding the base group leaves dummies that sum to the intercept, so the dummy refit is
  refused as collinear (no fit). Absorbed, the refit is made, and matches the direct fit.
"""
import goldens
import numpy as np
import pytest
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
    _check_where_the_recording_is_wrong(ctx, spec, got, want)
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



def _direct(ctx, spec, keep):
    """The named coefficients on the units of the full sample that keep selects, by least squares on the named
    columns and one indicator per group present (no intercept: the base is then the lowest group present, whose
    indicator's coefficient is the intercept). The independent check of an absorbed refit."""
    d = cj_data(ctx, spec, spec["unit"])                        # the dummy design: its sample and named columns
    m = 1 + len(spec["x"]) + len(spec["c"])
    keep = np.asarray(keep)
    fe = np.asarray(ctx.group_of(spec["fe"], spec["unit"]))[np.asarray(d["idx"])][keep]
    levels = sorted(set(fe.tolist()))
    D = np.column_stack([(fe == v).astype(float) for v in levels])
    X = np.column_stack([np.asarray(c)[keep] for c in d["X"][1:m]] + [D])
    b = np.linalg.lstsq(X, np.asarray(d["y"])[keep], rcond=None)[0]
    return [b[m - 1], *b[:m - 1]], int(keep.sum())


def _close(got, want):
    return len(got) == len(want) and all(goldens.close(a, b, rel=1e-9) for a, b in zip(got, want, strict=True))


def _check_where_the_recording_is_wrong(ctx, spec, got, want):
    """Check the three points of the module docstring against the direct fit, then put the recording's values
    in their place, so _judge holds everything else to the recording."""
    fg, fw = got["frag"], want["frag"]
    u = spec["unit"]
    idx = np.asarray(cj_data(ctx, spec, u)["idx"])
    n = got["n"]
    top = fg["top"]
    assert np.isfinite(top["D"]) and top["D"] < 1e3
    if fw["top"]["name"] != top["name"]:
        # The recording's top unit is a singleton whose D is rounding; ours is a real one: its refit is the
        # direct fit without it, and the recording's D for the singleton is above it only by rounding.
        assert u != "hex"
        names = [ctx.tables[u].names[f] for f in idx]
        i = names.index(top["name"])
        b, nn = _direct(ctx, spec, np.arange(n) != i)
        assert nn == top["fit"]["n"] and _close(top["fit"]["b"], b)
        assert fw["top"]["D"] > top["D"]
        fg["top"] = fw["top"]
    if fw["lev"]["name"] != fg["lev"]["name"]:
        assert fg["lev"]["h"] == 1.0 and goldens.close(fw["lev"]["h"], 1.0, rel=1e-9)   # a tie at h = 1
        fg["lev"] = {**fg["lev"], "name": fw["lev"]["name"]}
    # A province dropped where the recording has no fit: the direct fit.
    prov = np.asarray(ctx.group_of(ctx.top_group or "province", u))[idx]
    for o, w in zip(fg["lopo"], fw["lopo"], strict=True):
        if w["fit"] is None and o["fit"] is not None:
            b, nn = _direct(ctx, spec, prov != o["id"])
            assert nn == o["fit"]["n"] and _close(o["fit"]["b"], b)
            o["fit"] = None
