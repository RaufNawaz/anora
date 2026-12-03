"""How well several variables hang together as one index (a composite's parts, say): Cronbach's alpha with each item's
correlation with the rest and the alpha without it (Stata's alpha, asis item; R's psych::alpha), and the principal
components of their correlation matrix (Stata's pca, R's prcomp(scale. = TRUE)). Over the units with every variable
(listwise, as both do). A variable whose direction is "lower is better" is reversed first, as the composite orients
it, so a high alpha means the parts agree on which units do well. Descriptive, like explore(): no p-values.
"""
from __future__ import annotations

import numpy as np

from anora.analysis.explore import ExploreError, column
from anora.stats.context import Context

MAX_ITEMS = 30


def _alpha(C) -> float | None:
    """Cronbach's alpha from a covariance (or, for the standardized alpha, correlation) matrix of k items:
    k / (k - 1) (1 - trace C / sum C), the same as k c / (v + (k - 1) c) with c the mean covariance, v the mean
    variance. None below 0 (the items covary negatively on average), as Stata's alpha shows '.'; at most 1 (above it
    only by rounding, where the items' sum barely varies)."""
    k = len(C)
    with np.errstate(divide="ignore", invalid="ignore"):
        a = k / (k - 1) * (1 - np.trace(C) / C.sum())
    return float(min(a, 1.0)) if 0 <= a else None


def scale(ctx: Context, unit: str, keys: list[str]) -> dict:
    """{unit, units, n, missing, items: [{key, label, reversed, rest_r, alpha_without}], alpha, alpha_std, mean_r,
    pca: {eigenvalues, share, cumulative, loadings (one list per item, a column per component)}}. rest_r: the item's
    correlation with the sum of the others (alpha, item's item-rest); alpha_without: the alpha of the others (None with
    2 items). Loadings: unit-length eigenvectors, each signed so its loadings sum above 0 (an eigenvector's sign is
    arbitrary; Stata's may differ). ExploreError for under 2 or over MAX_ITEMS variables, fewer than 3 units with all
    of them, a variable constant over those units, or variables that add to a constant (shares of a whole)."""
    keys = list(dict.fromkeys(keys))
    if not 2 <= len(keys) <= MAX_ITEMS:
        raise ExploreError(f"name 2 to {MAX_ITEMS} variables")
    cols = [column(ctx, unit, k, "none") for k in keys]
    ok = [i for i in range(len(cols[0])) if all(c[i] is not None for c in cols)]
    if len(ok) < 3:
        raise ExploreError(f"only {len(ok)} units have every one of these variables")
    rev = [ctx.variables[k].good is False for k in keys]
    X = np.array([[c[i] for c in cols] for i in ok], dtype=np.float64) * np.where(rev, -1.0, 1.0)
    sd = X.std(axis=0, ddof=1)
    if (sd == 0).any():
        raise ExploreError(f"{ctx.variables[keys[int(np.argmin(sd))]].label} does not vary over the units with every variable")
    if X.sum(axis=1).var() <= 1e-12 * X.var(axis=0).sum():   # u and 1 - u: the sum does not vary, so no index
        raise ExploreError("these variables add to the same total in every unit (shares of one whole), so they cannot "
                           "rank the units alike: one rises exactly as the others fall")
    r = stats(X)
    for it, key, rv in zip(r["items"], keys, rev, strict=True):
        it.update(key=key, label=ctx.variables[key].label, reversed=rv)
    return {"unit": unit, "units": ctx.unitn.get(unit, unit), "n": len(ok), "missing": len(cols[0]) - len(ok), **r}


def stats(X) -> dict:
    """{items: [{rest_r, alpha_without}], alpha, alpha_std, mean_r, pca} of the items in X's columns (n x k, each
    varying), as scale() describes; an alpha None below 0, rest_r None where the rest is constant."""
    k = X.shape[1]
    C = np.cov(X, rowvar=False)
    sd = np.sqrt(np.diag(C))
    R = C / np.outer(sd, sd)
    items = []
    for j in range(k):
        rest = np.delete(np.arange(k), j)
        with np.errstate(divide="ignore", invalid="ignore"):   # the rest's own sum: total - x_j leaves rounding noise
            r = float(np.corrcoef(X[:, j], X[:, rest].sum(axis=1))[0, 1])
        items.append({"rest_r": r if np.isfinite(r) else None,
                      "alpha_without": _alpha(C[np.ix_(rest, rest)]) if k > 2 else None})
    ev, vec = np.linalg.eigh(R)
    ev, vec = ev[::-1], vec[:, ::-1]                   # largest first
    vec = vec * np.where(vec.sum(axis=0) < 0, -1.0, 1.0)
    ev = np.maximum(ev, 0.0)                           # rounding can leave a zero eigenvalue at -1e-17
    return {"items": items, "alpha": _alpha(C), "alpha_std": _alpha(R), "mean_r": float(R[np.triu_indices(k, 1)].mean()),
            "pca": {"eigenvalues": ev.tolist(), "share": (ev / k).tolist(), "cumulative": (np.cumsum(ev) / k).tolist(),
                    "loadings": vec.tolist()}}
