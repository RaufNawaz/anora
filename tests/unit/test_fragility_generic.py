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


def test_placebo_kernel_family_capped(project, monkeypatch):
    """Over KERNEL_MAX sample units the placebo leaves out the Gaussian-kernel family (its n x n matrices), as for
    hexagons: bw and pK None, p the neighbour family's, and kernel says why (flags turns it into a note)."""
    from anora.stats import robust
    ctx = project_context_for(project[0])
    got = run_spec(ctx, sp.spec(), sp.FINE_KEY, True)["terms"][1]["placebo"]
    assert got["pK"] is not None and got["bw"] is not None and "kernel" not in got
    monkeypatch.setattr(robust, "KERNEL_MAX", 10)
    got = run_spec(ctx, sp.spec(), sp.FINE_KEY, True)["terms"][1]["placebo"]
    assert got["pK"] is None and got["bw"] is None and got["p"] == got["pN"]
    assert got["kernel"] == "skipped: over 10 units"


def test_refit_without_the_province_of_the_base_group():
    """District fixed effects, and the province dropped holds the base district: the dummies left sum to 1, as the
    constant does. The refit made another district the base; it returned None (cannot be fitted)."""
    import types

    from anora.stats.models import fit_ols
    from anora.stats.robust import refit
    rng = np.random.default_rng(0)
    n, G = 300, 10
    g = rng.integers(0, G, n)
    x = rng.normal(size=n)
    y = x + rng.normal(size=n) + 0.1 * g
    X = [np.ones(n), x] + [(g == j).astype(float) for j in range(1, G)]
    d = {"n": n, "k": len(X), "X": X, "y": y, "nFe": G - 1, "off": None, "cl": None}
    ctx = types.SimpleNamespace(min_df=2)
    for prov in (0, 1):                                # districts 0-4 in province 0 (district 0 the base), 5-9 in 1
        keep = g // 5 != prov
        r = refit(ctx, d, keep, False, False)
        live = [c[keep] for c in X[:2]] + [c[keep] for c in X[2:] if c[keep].any()][prov == 0:]
        assert r["b"][:2] == pytest.approx(fit_ols(live, y[keep], int(keep.sum()))["beta"][:2], rel=1e-10)
