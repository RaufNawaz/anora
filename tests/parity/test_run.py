"""Task F: validating and running a specification, hypothesis keys and Benjamini-Hochberg.

valid_spec(ctx, spec) against `validSpec` for all 24 recorded specifications; run_spec(ctx, spec,
unit, True) against the whole of `runSpec` (every key) and its hidden arrays against `hidden`, for
the 20 the viewer did not refuse; hyp_key against `hypKeys`; bh over the recorded entries against
bh.json.

Each number is judged by the rule for its kind (BUILD_GUIDE section 0): estimates to relative
1e-9; counts, flags and text exactly; permutation and placebo p-values exactly; p-values and
interval bounds from the t, normal, F and chi-squared distributions to 1e-6 (absolute, or relative
for a bound larger than 1), jStat's accuracy. Where jStat underflowed to 0 and scipy does not, the
difference is inside 1e-6 absolute.
"""
import math

import goldens
import numpy as np
import pytest
from pk import pk_context
from test_robust import check_rebased

from anora.stats.run import bh, head_p, hyp_key, run_spec, valid_spec

INDEX = goldens.load("specs/index.json")
ALL = [r["name"] for r in INDEX]
RUN = [r["name"] for r in INDEX if r["refused"] is None]
ENTRIES = [n for n in ALL if goldens.load(f"specs/{n}.json.gz").get("entry") is not None]
_UNIT = {r["name"]: r["unit"] for r in INDEX}

# Keys whose numbers come from a distribution's cdf or quantile (jStat in the viewer).
_DIST = {"pR", "pC", "pH", "loR", "hiR", "loC", "hiC"}
_SEEN = {"rel": 0.0, "rel_at": "", "abs": 0.0, "abs_at": ""}


def _case(name):
    return pytest.param(name, marks=pytest.mark.slow) if _UNIT[name] == "hex" else name


def _rule(path: list, parents: list) -> str:
    """'dist', 'exact' or 'est' for the leaf at this path (a list of keys and indices)."""
    keys = [p for p in path if isinstance(p, str)]
    last = keys[-1] if keys else ""
    if "placebo" in keys:
        return "exact" if last in ("pN", "pK", "p") else "est"
    if "corr" in keys and last in ("pr", "ps"):
        return "exact"
    if last in _DIST:
        return "dist"
    if last == "pK" and "terms" in keys:
        return "dist"
    if last == "p" and keys[-2:-1] == ["wald"]:
        return "dist"
    if last == "p" and keys[-2:-1] == ["moran"]:
        moran = parents[-1]
        return "exact" if moran.get("method") == "permutation" else "dist"
    if last == "p" and "frag" in keys and keys[-2:-1] == ["fit"]:
        return "dist"
    return "est"


def _fmt(path):
    return "".join(f"[{p}]" if isinstance(p, int) else f".{p}" for p in path)


def _judge(got, want, path=None, parents=None, rebased=None):
    path = path or []
    parents = parents or []
    where = _fmt(path)
    if isinstance(want, dict):
        assert isinstance(got, dict), f"{where}: expected a dict, got {type(got).__name__}"
        assert set(got) == set(want), f"{where}: keys {sorted(got)} != {sorted(want)}"
        for k, w in want.items():
            _judge(got[k], w, path + [k], parents + [want], rebased)
        return
    if isinstance(want, list):
        got = list(got)
        assert len(got) == len(want), f"{where}: length {len(got)} != {len(want)}"
        for i, (g, w) in enumerate(zip(got, want)):
            _judge(g, w, path + [i], parents + [want], rebased)
        return
    if want is None and rebased is not None and path[1:3] == ["frag", "lopo"] and path[4:] == ["fit"] \
            and isinstance(got, dict):
        rebased.append(path[3])  # the viewer cannot refit without the base group; checked by test_robust.check_rebased
        return
    if want is None or isinstance(want, (bool, str)):
        assert got == want and type(got) is type(want), f"{where}: {got!r} != {want!r}"
        return
    assert got is not None and not isinstance(got, (bool, str)), f"{where}: {got!r} != {want!r}"
    rule = _rule(path, parents)
    g, w = float(got), float(want)
    if rule == "exact":
        assert g == w, f"{where}: {got!r} != {want!r} (exact)"
    elif rule == "dist":
        assert goldens.close(g, w, rel=1e-6, abs_=1e-6), f"{where}: {got!r} != {want!r} (1e-6)"
        if math.isfinite(w) and abs(g - w) > _SEEN["abs"]:
            _SEEN["abs"], _SEEN["abs_at"] = abs(g - w), where
    elif isinstance(want, int):  # a count, an index, a degrees of freedom, a cutoff
        assert g == w, f"{where}: {got!r} != {want!r}"
    else:
        assert goldens.close(g, w, rel=1e-9), f"{where}: {got!r} != {want!r} (relative 1e-9)"
        m = max(abs(g), abs(w))
        # Counted where the relative rule governs: below goldens.close's absolute floor of 1e-12 (a
        # residual of 1e-15, say) a relative difference means nothing.
        r = 0.0 if m == 0 or not math.isfinite(m) or abs(g - w) <= 1e-12 else abs(g - w) / m
        if r > _SEEN["rel"]:
            _SEEN["rel"], _SEEN["rel_at"] = r, where


@pytest.mark.parametrize("name", ALL)
def test_valid_spec(name):
    g = goldens.load(f"specs/{name}.json.gz")
    assert valid_spec(pk_context(), g["spec"]) == g["validSpec"]


def test_valid_spec_places_not_supported():
    spec = dict(goldens.load("specs/ols_district_hc1.json.gz")["spec"])
    spec["places"] = {"src": "any"}
    assert valid_spec(pk_context(), spec) == "the places filter is not supported"


@pytest.mark.parametrize("name", [_case(n) for n in RUN])
def test_run_spec(name):
    g = goldens.load(f"specs/{name}.json.gz")
    spec = g["spec"]
    got = run_spec(pk_context(), spec, spec["unit"], True)
    want = g["runSpec"]
    hidden = got.pop("_", None)
    rebased = []
    _judge(got, want, [name], rebased=rebased)
    if rebased:
        check_rebased(name, got["frag"]["lopo"], rebased)
    if "error" in want:
        assert hidden is None
        return
    h = g["hidden"]
    assert [int(i) for i in hidden["idx"]] == h["idx"], "hidden.idx"
    for key in ("resid", "fitted", "y"):
        _judge(np.asarray(hidden[key], dtype=np.float64).tolist(), h[key], [name, "_", key])


def test_run_spec_collinear_message():
    """No golden covers a collinear design; this exercises the path with the viewer's template
    (line 4212): a control that is an exact transform of the explanatory variable."""
    spec = dict(goldens.load("specs/ols_district_hc1.json.gz")["spec"])
    spec["c"] = [{"key": "n_mus_pre1857", "tf": "log1p_z"}]
    got = run_spec(pk_context(), spec, "district", True)
    assert set(got) == {"unit", "error"}
    assert got["error"].startswith("The regressors are (nearly) collinear at district level: z(log(1 + ")
    assert got["error"].endswith(" is close to a combination of the others.") or "(condition number " in got["error"]


@pytest.mark.parametrize("name", ENTRIES)
def test_hyp_keys(name):
    g = goldens.load(f"specs/{name}.json.gz")
    e = g["entry"]
    got = [hyp_key(e, t) for t in e["terms"] if t["role"] == "x"]
    assert got == g["hypKeys"]


def test_head_p():
    assert head_p({"pH": 0.2, "pR": 0.1}) == 0.2
    assert head_p({"pH": None, "pR": 0.1}) is None
    assert head_p({"pR": 0.1}) == 0.1


def test_bh():
    log = [goldens.load(f"specs/{n}.json.gz")["entry"] for n in ENTRIES]
    got = bh(log)
    want = goldens.load("bh.json")
    assert got["m"] == want["m"]
    assert got["runs"] == want["runs"]
    assert got["hidden"] == want["hidden"]
    # One row per explanatory term of every entry, its bh the viewer's of(e, t): None (undefined)
    # for a term with no headline p (the few-degrees-of-freedom case), which is not in the family.
    rows = want["adjusted"]
    assert set(got["adjusted"]) == {r["hypKey"] for r in rows if r["bh"] is not None}
    for r in rows:
        a = got["adjusted"].get(r["hypKey"])
        assert goldens.close(a, r["bh"], rel=1e-9), f"{r['entry']} {r['key']}: {a!r} != {r['bh']!r}"


def test_report_max_diff():
    """Not a check: prints the largest differences seen (run with -s, after the others)."""
    print(
        f"\nlargest relative difference in an estimate: {_SEEN['rel']:.3g} at {_SEEN['rel_at']}"
        f"\nlargest absolute difference in a distribution-derived value: {_SEEN['abs']:.3g} at {_SEEN['abs_at']}"
    )
