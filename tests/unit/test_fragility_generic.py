"""The generic fragility rule (owner's decision, 1 December 2026): refit without the unit one level
up holding the largest share of x1's raw total, skipped with a reason for negative or z/asinh x1;
a unit named in anora.toml ([analysis] fragility_unit) overrides it."""
import copy

import numpy as np
import pytest
import synthetic_project as sp

from anora.analysis.context import project_context_for
from anora.stats.robust import fragility
from anora.stats.run import run_spec


@pytest.fixture(scope="module")
def project(tmp_path_factory):
    root = tmp_path_factory.mktemp("fragility")
    data = sp.build(root)
    return root, data


def _frag(ctx, **kw):
    res = run_spec(ctx, sp.spec(**kw), kw.get("unit", sp.FINE_KEY), True)
    assert "error" not in res, res
    return res["frag"]


def test_largest_share(project):
    root, data = project
    ctx = project_context_for(root)
    f = _frag(ctx)
    assert "lahore" not in f
    tot = {}
    for x, p in zip(data["x1"], data["parent"]):
        tot[p] = tot.get(p, 0) + int(x)
    best = max(sorted(tot), key=tot.get)
    d = f["drop"]
    assert (d["id"], d["level"], d["name"]) == (best, sp.TOP_KEY, f"Province {best[1]}")
    assert d["share"] == pytest.approx(tot[best] / sum(tot.values()))
    assert d["nDrop"] == 12 and d["fit"]["n"] == 24
    # the leave-one-out rows are by the top level, three of them
    assert [r["id"] for r in f["lopo"]] == ["P0", "P1", "P2"]


@pytest.mark.parametrize("tf, why", [("z", "z-scored"), ("log1p_z", "z-scored"), ("asinh", "asinh")])
def test_skipped_for_transforms(project, tf, why):
    f = _frag(project_context_for(project[0]), x=[{"key": "n_shrines", "tf": tf, "sign": "+"}])
    assert set(f["drop"]) == {"skipped"} and why in f["drop"]["skipped"]


def test_skipped_for_negative_values(project):
    f = _frag(project_context_for(project[0]), x=[{"key": "lights", "tf": "none", "sign": "+"}], c=[])
    assert "negative values" in f["drop"]["skipped"]


def test_named_unit_overrides(project):
    root, _ = project
    f = _frag(project_context_for(root, fragility_unit="P0"))["drop"]
    assert (f["id"], f["rule"], f["nDrop"], f["fit"]["n"]) == ("P0", "named in anora.toml", 12, 24)
    f = _frag(project_context_for(root, fragility_unit="D00"))["drop"]
    assert (f["id"], f["level"], f["nDrop"]) == ("D00", sp.FINE_KEY, 1)
    f = _frag(project_context_for(root, fragility_unit="nowhere"))["drop"]
    assert "nowhere" in f["skipped"]


def test_none_at_the_top_level(project):
    assert fragility(project_context_for(project[0]), sp.TOP_KEY, {}, {}, False, False) is None


def test_viewer_rule_without_lahore_drops_nothing(project):
    """The viewer's rule with no Lahore must not count every unit outside any district."""
    ctx = copy.copy(project_context_for(project[0]))
    ctx.fragility_rule, ctx.lahore, ctx.group_ids = "lahore", None, None
    g = ctx.geometry[sp.FINE_KEY]
    g.dist, g.prov = [None] * len(g.dist), list(np.repeat(["P0", "P1", "P2"], 12))
    ctx.top_group = None
    ctx.tables["province"] = ctx.tables[sp.TOP_KEY]
    ctx.tables["district"] = ctx.tables[sp.FINE_KEY]
    assert _frag(ctx)["lahore"] is None


def test_no_cooks_d_at_leverage_one(project):
    """Rauf's ruling of 26 December 2026 (decision 17): a unit at leverage 1 - 1e-9 or above (alone in a
    fixed-effect group, say) is given no Cook's D, as Stata's cooksd; the most influential unit is the
    largest D among the rest. Its leverage is still reported."""
    from anora.stats.design import cj_data
    from anora.stats.models import fit_ols

    ctx = project_context_for(project[0])
    d = cj_data(ctx, sp.spec(), sp.FINE_KEY)
    for alone in range(3):                              # a dummy for one unit: that unit's h is 1 up to rounding
        dd = {**d, "X": [*d["X"], np.eye(d["n"])[alone]], "k": d["k"] + 1}
        F = fit_ols(dd["X"], dd["y"], dd["n"])
        f = fragility(ctx, sp.FINE_KEY, dd, F, False, False)
        name = ctx.tables[sp.FINE_KEY].names[int(dd["idx"][alone])]
        assert f["lev"]["name"] == name and f["lev"]["h"] == pytest.approx(1, abs=1e-9)
        assert f["top"]["name"] != name and np.isfinite(f["top"]["D"]) and f["top"]["D"] < 1
        assert f["top"]["fit"]["n"] == dd["n"] - 1


def test_largest_leverage_tie_at_one_first_by_unit_id(project):
    """Rauf's ruling of 26 December 2026 (K1b): among units at leverage 1 - 1e-9 or above, the largest-leverage
    row names the first by unit id, not whichever rounding puts highest; otherwise the largest leverage."""
    from anora.stats.design import cj_data
    from anora.stats.models import fit_ols

    ctx = project_context_for(project[0])
    d = cj_data(ctx, sp.spec(), sp.FINE_KEY)
    # The sample rows come in unit-id order; reversed, so that the first by unit id is the last tied row met.
    rev = np.arange(d["n"])[::-1]
    d = {**d, "idx": d["idx"][rev], "y": d["y"][rev], "X": [c[rev] for c in d["X"]]}
    tab = ctx.tables[sp.FINE_KEY]
    ids = [tab.ids[int(f)] for f in d["idx"]]
    for alone in ([5, 1, 3], [7, 2], [4, 0, 6, 8]):    # a dummy for each: each is at leverage 1 up to rounding
        dd = {**d, "X": [*d["X"], *(np.eye(d["n"])[a] for a in alone)], "k": d["k"] + len(alone)}
        F = fit_ols(dd["X"], dd["y"], dd["n"])
        f = fragility(ctx, sp.FINE_KEY, dd, F, False, False)
        first = min(alone, key=lambda a: ids[a])
        assert first != min(alone)                      # "the first tied row" would name another unit
        assert f["lev"]["name"] == tab.names[int(dd["idx"][first])]
        assert f["lev"]["h"] == pytest.approx(1, abs=1e-9)
