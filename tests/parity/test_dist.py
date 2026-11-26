"""dist against jStat's values as the viewer called them: absolute 1e-6."""
import math

import goldens
import pytest

from anora.stats import dist

P = goldens.load("primitives.json")
ABS = 1e-6


@pytest.mark.parametrize("row", P["pval_t"], ids=lambda r: f"t{r['t']}_df{r['df']}")
def test_pval_t(row):
    assert abs(dist.pval(row["t"], row["df"]) - row["p"]) <= ABS


@pytest.mark.parametrize("row", P["pval_normal"], ids=lambda r: f"t{r['t']}")
def test_pval_normal(row):
    assert abs(dist.pval(row["t"], math.inf) - row["p"]) <= ABS


@pytest.mark.parametrize("row", P["crit_t"], ids=lambda r: f"df{r['df']}")
def test_crit_t(row):
    assert abs(dist.crit(row["df"]) - row["q"]) <= ABS


def test_crit_normal():
    assert abs(dist.crit(math.inf) - P["crit_normal"]) <= ABS


@pytest.mark.parametrize("row", P["chisq_sf"], ids=lambda r: f"x{r['x']}_k{r['k']}")
def test_chi2_sf(row):
    assert abs(dist.chi2_sf(row["x"], row["k"]) - row["p"]) <= ABS


@pytest.mark.parametrize("row", P["f_sf"], ids=lambda r: f"x{r['x']}_{r['d1']}_{r['d2']}")
def test_f_sf(row):
    assert abs(dist.f_sf(row["x"], row["d1"], row["d2"]) - row["p"]) <= ABS


@pytest.mark.parametrize("t", [math.nan, math.inf, -math.inf, None])
def test_pval_not_finite_is_none(t):
    assert dist.pval(t, 10) is None
