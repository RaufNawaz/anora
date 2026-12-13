"""The smallest association a planned OLS test could detect (power analysis's MDE), from its explanatory
variables, controls and fixed effects alone: the outcome is never read, so it can be computed while the plan
blinds it.

For explanatory variable x_j, with R²_j from x_j on every other regressor and n units having every regressor,
OLS gives Var(b_j) = σ² / ((n - 1) var(x_j) (1 - R²_j)). In standard deviations (b_j sd(x_j) / sd(y)) and with
σ² ≤ var(y), the smallest coefficient a two-sided test at level alpha detects with the given power is at most

    MDE_j = (t(1 - alpha/2, df) + t(power, df)) / sqrt((n - 1) (1 - R²_j)),    df = n - k.

It is a floor on what the test can see, and an optimistic one: it treats the units as independent, while
neighbouring units, clustered or Conley standard errors and the placebo widen the real interval; and units the
outcome lacks shrink n.
"""
from __future__ import annotations

import numpy as np
from scipy.stats import t as t_dist

from anora.analysis.explore import ExploreError, column
from anora.stats.context import Context
from anora.stats.design import group_ok
from anora.stats.mle import resid

NOTE = ("The smallest association the test could detect, in standard deviations of the outcome per standard deviation "
        "of the variable, assuming independent units and that the controls explain none of the outcome. Spatial "
        "dependence, clustered or Conley standard errors, the placebo, and units missing the outcome raise it; "
        "controls that explain the outcome lower it.")


def mde(ctx: Context, unit: str, x: list[dict], c: list[dict], fe: str | None = None, alpha: float = 0.05,
        power: float = 0.8) -> dict:
    """x, c: [{key, tf}]. Returns {unit, n, k, df, alpha, power, rows: [{key, tf, r2, mde}], note}; a row's r2 is
    x_j on the other regressors and its mde None when x_j is a combination of them. ExploreError for a name that
    does not exist or no usable sample."""
    if not x:
        raise ExploreError("name at least one explanatory variable")
    if not (0 < alpha < 1 and 0 < power < 1):
        raise ExploreError("alpha and power must be between 0 and 1")
    if fe and not group_ok(ctx, fe, unit, True):
        raise ExploreError(f"no {fe} fixed effects at the {ctx.unitn.get(unit, unit)}")
    cols = [column(ctx, unit, v["key"], v.get("tf", "none")) for v in [*x, *c]]
    groups = ctx.group_of(fe, unit) if fe else None
    # The units a fit would use: every regressor present and, with fe, a group.
    keep = [i for i in range(len(cols[0])) if all(col[i] is not None for col in cols) and (groups is None or groups[i])]
    n = len(keep)
    if n == 0:
        raise ExploreError(f"no {ctx.unit1.get(unit, unit)} has every one of these variables")
    R = np.array([[col[i] for col in cols] for i in keep], dtype=np.float64).reshape(n, len(cols))
    parts = [np.ones((n, 1)), R]
    if groups is not None:
        # One dummy per group but the first, which the constant stands for.
        gk = [groups[i] for i in keep]
        _, codes = np.unique(gk, return_inverse=True)
        parts.append((codes[:, None] == np.arange(1, codes.max() + 1)).astype(np.float64))
    X = np.hstack(parts)  # columns: constant, x..., c..., group dummies
    k = X.shape[1]
    df = n - k
    if df < 1:
        raise ExploreError(f"{n} {ctx.unitn.get(unit, unit)} with every value: too few for {k} coefficients")
    q = float(t_dist.ppf(1 - alpha / 2, df) + t_dist.ppf(power, df))
    rows = []
    for j, v in enumerate(x):
        xj = X[:, 1 + j]  # 1 + j: column 0 is the constant
        others = np.delete(X, 1 + j, axis=1)
        r = resid(others, xj)
        xc = xj - xj.mean()
        sst = float(xc @ xc)
        r2 = 1.0 - float(r @ r) / sst if sst > 0 else 1.0
        rows.append({"key": v["key"], "tf": v.get("tf", "none"), "r2": r2,
                     # R² of 1 up to rounding: x_j is a combination of the others and has no MDE.
                     "mde": None if r2 >= 1 - 1e-12 else q / float(np.sqrt((n - 1) * (1 - r2)))})
    return {"unit": unit, "units": ctx.unitn.get(unit, unit), "n": n, "k": k, "df": df, "alpha": alpha,
            "power": power, "rows": rows, "note": NOTE}
