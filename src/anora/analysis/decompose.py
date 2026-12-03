"""The gap in a variable's mean between two sets of units (those where a 0/1 variable is 1 and those where it is 0),
split by Oaxaca and Blinder into the part from the sets' different levels of other variables and the part from their
different coefficients (Jann 2008; Stata's oaxaca with swap, as below, since it puts the 0s first; R's oaxaca). Descriptive, like explore(): no p-values, and no claim
about why the sets differ: "different levels" means only that the sets' means of the variables differ, and the
coefficient part holds whatever the variables leave out (with the constant, so it changes when a variable is
recentred).

With A the units at 1 and B at 0, X-bar each set's means (a 1 for the constant), b_A and b_B the OLS coefficients
fitted within each set, and b* those of one OLS on both with the 0/1 variable among the regressors (Jann's pooled:
oaxaca y x, by(g) swap pooled; the threefold below is oaxaca y x, by(g) swap threefold):
  gap         = y-bar_A - y-bar_B
  twofold     levels = (X-bar_A - X-bar_B)' b*,  coefficients = X-bar_A'(b_A - b*) + X-bar_B'(b* - b_B)
  threefold   levels = (X-bar_A - X-bar_B)' b_B,  coefficients = X-bar_B'(b_A - b_B),
              interaction = (X-bar_A - X-bar_B)'(b_A - b_B)          (B's coefficients the reference)
Each split adds up to the gap exactly; the levels parts are also given variable by variable.
"""
from __future__ import annotations

import numpy as np

from anora.analysis.explore import ExploreError, column
from anora.stats.context import Context
from anora.stats.design import term_name

MAX_VARS = 10


def _ols(X, y):
    """OLS coefficients; ExploreError when the columns are collinear in these units."""
    b, _, rank, _ = np.linalg.lstsq(X, y, rcond=None)
    if rank < X.shape[1]:
        raise ExploreError("the variables are collinear within one of the two sets of units")
    return b


def split(y, g, X) -> dict:
    """The parts of the gap in y between rows with g == 1 (A) and g == 0 (B), X their variables (n x k, no constant).
    {gap, mean_a, mean_b, n_a, n_b, twofold: {levels, coefficients, by: [per variable levels]}, threefold: {levels,
    coefficients, interaction, by}}."""
    a = g == 1
    X = X - X.mean(axis=0)   # centred: no part changes, and an offset (1e8 + x) is not taken for collinearity
    D = np.column_stack([X, np.ones(len(y))])
    bA, bB = _ols(D[a], y[a]), _ols(D[~a], y[~a])
    bP = np.delete(_ols(np.column_stack([D, g]), y), -1)       # pooled with the 0/1 variable, its own b left out
    mA, mB = D[a].mean(axis=0), D[~a].mean(axis=0)
    d = mA - mB
    return {"gap": float(y[a].mean() - y[~a].mean()), "mean_a": float(y[a].mean()), "mean_b": float(y[~a].mean()),
            "n_a": int(a.sum()), "n_b": int((~a).sum()),
            "twofold": {"levels": float(d @ bP), "coefficients": float(mA @ (bA - bP) + mB @ (bP - bB)),
                        "by": (d * bP)[:-1].tolist()},
            "threefold": {"levels": float(d @ bB), "coefficients": float(mB @ (bA - bB)),
                          "interaction": float(d @ (bA - bB)), "by": (d * bB)[:-1].tolist()}}


def oaxaca(ctx: Context, unit: str, y: str, tf: str, by: str, x: list[dict]) -> dict:
    """{unit, units, y: {key, tf, label}, by: {key, label}, x: [{key, tf, label}], missing, **split()} over the units
    with y, by and every x. x: [{key, tf}]. ExploreError for by not 0/1 (both present), y or by among x, no x or over
    MAX_VARS, a set with too few units to fit its own coefficients, or collinear variables."""
    terms = list(dict.fromkeys((t["key"], t.get("tf") or "none") for t in x))
    if not 1 <= len(terms) <= MAX_VARS:
        raise ExploreError(f"name 1 to {MAX_VARS} variables to split the gap by")
    if {y, by} & {k for k, _ in terms} or y == by:
        raise ExploreError("the outcome, the 0/1 variable and the variables to split by must all differ")
    ys, gs = column(ctx, unit, y, tf), column(ctx, unit, by, "none")
    cols = [column(ctx, unit, k, t) for k, t in terms]
    ok = [i for i in range(len(ys)) if ys[i] is not None and gs[i] is not None and all(c[i] is not None for c in cols)]
    g = np.array([gs[i] for i in ok], dtype=np.float64)
    if not set(np.unique(g)) == {0.0, 1.0}:
        raise ExploreError(f"{ctx.variables[by].label} must be 0 or 1 in every unit, with some of each")
    k = len(terms) + 1
    if min((g == 1).sum(), (g == 0).sum()) <= k:
        raise ExploreError(f"each set needs more than {k} units with every value to fit its own coefficients")
    Y = np.array([ys[i] for i in ok], dtype=np.float64)
    X = np.array([[c[i] for c in cols] for i in ok], dtype=np.float64).reshape(len(ok), len(terms))
    for side, rows in ((1, g == 1), (0, g == 0)):   # name the variable a set cannot fit, not just "collinear"
        if (flat := [term_name(ctx, key, t) for (key, t), s in zip(terms, np.ptp(X[rows], axis=0), strict=True) if s == 0]):
            raise ExploreError(f"{', '.join(flat)} is the same in every unit where {ctx.variables[by].label} is {side}")
    return {"unit": unit, "units": ctx.unitn.get(unit, unit), "missing": len(ys) - len(ok),
            "y": {"key": y, "tf": tf, "label": term_name(ctx, y, tf)}, "by": {"key": by, "label": ctx.variables[by].label},
            "x": [{"key": key, "tf": t, "label": term_name(ctx, key, t)} for key, t in terms], **split(Y, g, X)}
