"""Restricted cubic splines (anora.stats.spline) against R's splines::ns, which spans the same space: knots
(quantile type 7), the fitted values of lm(y ~ ns(x, knots, Boundary.knots) + w), and anova's F against the
linear fit (tests/unit/ns_spline.json, from R 4.6.1)."""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest
from scipy.stats import f as f_dist

from anora.stats.spline import knots_for, rcs_terms

REF = json.loads((Path(__file__).parent / "ns_spline.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("fit", REF["fits"], ids=lambda f: f"{f['k']} knots")
def test_rcs_spans_rs_natural_spline(fit):
    x, w, y = (np.asarray(REF[k]) for k in ("x", "w", "y"))
    t = knots_for(x, fit["k"])
    assert t == pytest.approx(fit["knots"], rel=1e-12)
    lin = np.column_stack([np.ones_like(x), x, w])
    X = np.column_stack([lin, rcs_terms(x, t)])
    b = np.linalg.lstsq(X, y, rcond=None)[0]
    assert X @ b == pytest.approx(fit["fitted"], rel=1e-9)
    sse1 = float(np.sum((y - X @ b) ** 2))
    sse0 = float(np.sum((y - lin @ np.linalg.lstsq(lin, y, rcond=None)[0]) ** 2))
    q, df = fit["k"] - 2, len(y) - X.shape[1]
    F = (sse0 - sse1) / q / (sse1 / df)
    assert (q, df) == (fit["df1"], fit["df2"])
    assert F == pytest.approx(fit["F"], rel=1e-9) and f_dist.sf(F, q, df) == pytest.approx(fit["p"], rel=1e-6)


def test_rcs_is_linear_beyond_the_outer_knots():
    t = [1.0, 2.0, 4.0, 7.0]
    v = np.array([8.0, 9.0, 10.0, -1.0, -2.0])
    B = rcs_terms(v, t)
    assert np.allclose(np.diff(B[:3], 2, axis=0), 0) and np.allclose(B[3:], 0)


def test_knots_refuse_ties():
    with pytest.raises(ValueError, match="distinct"):  # quantiles 5, 10, 10: Hmisc switches to other knots
        knots_for([*range(1, 6), *[10] * 30, *range(11, 36)], 3)
    with pytest.raises(ValueError, match="distinct"):
        knots_for([0.0] * 50 + [1.0] * 3, 4)
    with pytest.raises(ValueError, match="3, 4 or 5"):
        knots_for(range(100), 6)


HMISC = json.loads((Path(__file__).parent / "hmisc_knots.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("c", HMISC, ids=lambda c: f"n{len(c['v'])}-k{c['k']}")
def test_knots_where_hmisc_puts_them(c):
    """Hmisc 5.3.1's rcspline.eval(v, nk = k, knots.only = TRUE) on 80 samples of 8 to 101 values: continuous,
    rounded, one or both ends heavily tied, a few integers. Where Hmisc fails or falls back to other than k knots,
    knots_for refuses."""
    r = c["hmisc"]
    if r is None or len(r) != c["k"]:
        with pytest.raises(ValueError, match="distinct"):
            knots_for(c["v"], c["k"])
    else:
        assert knots_for(c["v"], c["k"]) == pytest.approx(r, rel=0, abs=1e-12)

