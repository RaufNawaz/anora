"""Sensitivity of an OLS coefficient to an omitted variable (Cinelli and Hazlett 2020, "Making sense of
sensitivity", JRSS B; the sensemakr package), from the coefficient's classical t-statistic and residual df:

    partial R² of the variable with the outcome   t² / (t² + df)
    robustness value RV_q   0.5 (sqrt(f⁴ + 4f²) - f²) with f = q |t| / sqrt(df): an omitted variable explaining
                            RV of the residual variance of both the outcome and the variable would cut the
                            estimate by 100q% (q = 1: to zero)
    RV_q,alpha              the same with f = q |t| / sqrt(df) - t*(1 - alpha/2, df - 1) / sqrt(df - 1) (0 if
                            negative): enough to make the 95% interval include the reduced estimate

and the bound on an omitted variable k times as strong as an observed control (both partial R²s scaled by k),
with the estimate, t and interval it would leave. These describe how strong a confounder would have to be;
they do not say whether one exists, and a robust association is still only an association.
"""
from __future__ import annotations

import math

from scipy.stats import t as t_dist


def _rv(f: float) -> float:
    """The robustness value at f (0 when f is not positive)."""
    return 0.0 if f <= 0 else 0.5 * (math.sqrt(f**4 + 4 * f**2) - f**2)


def robustness(t: float, df: int, q: float = 1.0, alpha: float = 0.05) -> dict:
    """{r2yd_x, rv_q, rv_qa} for a coefficient with classical t-statistic t and residual df."""
    f = q * abs(t) / math.sqrt(df)
    fa = f - abs(float(t_dist.ppf(1 - alpha / 2, df - 1))) / math.sqrt(df - 1)
    return {"r2yd_x": t * t / (t * t + df), "rv_q": _rv(f), "rv_qa": _rv(fa)}


def bound(b: float, se: float, df: int, r2dxj_x: float, r2yxj_dx: float, k: float = 1.0, alpha: float = 0.05) -> dict:
    """An omitted variable k times as strong as an observed control j, whose partial R² with the explanatory
    variable (given the other controls) is r2dxj_x and with the outcome (given the variable and the other
    controls) r2yxj_dx (sensemakr's ovb_bounds, kd = ky = k). Returns {r2dz_x, r2yz_dx, b, se, t, lo, hi}; the
    estimate is moved toward zero."""
    r2dz = k * r2dxj_x / (1 - r2dxj_x)
    if r2dz >= 1 or k * r2dxj_x >= 1:
        return {"r2dz_x": None, "r2yz_dx": None, "b": None, "se": None, "t": None, "lo": None, "hi": None}
    r2zxj = k * r2dxj_x**2 / ((1 - k * r2dxj_x) * (1 - r2dxj_x))
    r2yz = min(1.0, ((math.sqrt(k) + math.sqrt(r2zxj)) / math.sqrt(1 - r2zxj)) ** 2 * (r2yxj_dx / (1 - r2yxj_dx)))
    bias = se * math.sqrt(r2yz * r2dz / (1 - r2dz) * df)
    b_adj = math.copysign(1.0, b) * (abs(b) - bias)          # past zero when the bias exceeds |b|, as sensemakr
    se_adj = se * math.sqrt((1 - r2yz) / (1 - r2dz) * df / (df - 1))
    crit = float(t_dist.ppf(1 - alpha / 2, df - 1))
    if se_adj == 0:                    # r2yz capped at 1: nothing left over, so no interval
        return {"r2dz_x": r2dz, "r2yz_dx": r2yz, "b": b_adj, "se": 0.0, "t": None, "lo": None, "hi": None}
    return {"r2dz_x": r2dz, "r2yz_dx": r2yz, "b": b_adj, "se": se_adj, "t": b_adj / se_adj,
            "lo": b_adj - crit * se_adj, "hi": b_adj + crit * se_adj}
