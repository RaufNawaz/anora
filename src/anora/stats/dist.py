"""Distribution functions, ported from the Shrines viewer (viewer_index.html 3514-3522).

The viewer calls jStat, which is accurate to about 1e-6 absolute; these use scipy.stats. A
degrees-of-freedom of `math.inf` means the standard normal.
"""
import math

from scipy import stats


def pval(t, df):
    """Two-sided p-value of t with df degrees of freedom; None when t is not a finite number."""
    if t is None or isinstance(t, bool) or not math.isfinite(float(t)):
        return None
    t = float(t)
    if df == math.inf:
        return float(2 * stats.norm.cdf(-abs(t), 0, 1))
    return float(2 * stats.t.cdf(-abs(t), df))


def crit(df):
    """The 0.975 quantile: two-sided 5% critical value."""
    if df == math.inf:
        return float(stats.norm.ppf(0.975, 0, 1))
    return float(stats.t.ppf(0.975, df))


def chi2_sf(x, k):
    """P(chi-squared with k degrees of freedom > x)."""
    return float(stats.chi2.sf(x, k))


def f_sf(x, d1, d2):
    """P(F with d1, d2 degrees of freedom > x)."""
    return float(stats.f.sf(x, d1, d2))
