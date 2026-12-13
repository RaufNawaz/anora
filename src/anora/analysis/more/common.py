"""What every refit shares: the test's data and fit again from its spec (_data, _refit, _plus), its terms and
design matrix (_terms, _design), the fixed-effect dummies' groups, and the table of two fits side by side.
"""
from __future__ import annotations

import numpy as np

from anora.stats.context import Context
from anora.stats.design import cj_data
from anora.stats.models import fit_ols, fit_poisson
from anora.stats.run import valid_spec


def _terms(s: dict) -> list[dict]:
    """The spec's explanatory variables then its controls, as {key, tf, role}: the design's columns 1..nt."""
    return [{"key": v["key"], "tf": v["tf"], "role": role} for role in ("x", "c") for v in s[role]]


def _design(d: dict, k: int | None = None, n: int | None = None) -> np.ndarray:
    """d's columns (cj_data's list: const, terms, fixed-effect dummies) as a float matrix: the first k (all when
    None), each cut to n rows when n is given."""
    return np.column_stack([np.asarray(c, dtype=np.float64)[:n] for c in d["X"][:k]])


def _data(ctx: Context, s: dict) -> dict:
    """Test spec s's data at its unit (cj_data; valid_spec first, which registers a composite's parts), its error a
    ValueError. A logged spec passed valid_spec when logged, but a variable removed since would fail it now. Lenient
    as the viewer is with logged entries: an old (v1) entry may have no neighbour weights."""
    if (why := valid_spec(ctx, s, lenient=True)) is not None:
        raise ValueError(why)
    return _cj(ctx, s)


def _cj(ctx: Context, s: dict) -> dict:
    """cj_data of spec s at its unit, unchecked (a refit's spec from _plus), its error a ValueError."""
    d = cj_data(ctx, s, s["unit"])
    if "error" in d:
        raise ValueError(d["error"])
    return d


def _plus(ctx: Context, s: dict, keys, what: str) -> dict:
    """Spec s with the variables keys (untransformed) appended as controls, so cj_data builds one sample where all
    are present. Only the new ones are validated: the test's own passed when it was logged, and the cap of 20
    controls is the logged test's, not a refit's. ValueError "<what>: <why>" when one cannot be used."""
    new = [{"key": k, "tf": "none"} for k in keys]
    why = valid_spec(ctx, {**s, "c": new}, lenient=True)
    if why is None and {v["key"] for v in s["c"]} & set(keys):
        why = "a variable appears twice"
    if why:
        raise ValueError(f"{what}: {why}")
    return {**s, "c": [*s["c"], *new]}


def _refit(ctx: Context, s: dict, extra=None):
    """Test spec s refitted: (its data, Poisson or not, the fit, b, V under the test's own standard errors).
    extra(d): columns to append to the design (after any fixed-effect dummies)."""
    d = _data(ctx, s)
    pois = s["model"] == "poisson"
    X = list(d["X"]) + (extra(d) if extra else [])
    F = fit_poisson(X, d["y"], d["off"], d["n"], d["cl"]) if pois else fit_ols(X, d["y"], d["n"], d["cl"])
    if "error" in F:
        raise ValueError(f"the fit failed ({F['error']})")
    b = np.asarray(F["beta"], dtype=np.float64)
    # Vr is the robust or, when the spec clusters, the clustered covariance; Vc only for a classical OLS test
    V = np.asarray(F["Vc"] if not pois and s.get("se") == "classical" else F["Vr"], dtype=np.float64)
    return d, pois, F, b, V


def _beside(terms, b, V, b2, V2, base: str, df=None) -> list[dict]:
    """One row per term: the test's coefficient and SE (b_<base>, se_<base>) beside a refit's (b, se) with its p,
    from t with df degrees of freedom or, when df is None, the normal; p None when the SE is 0."""
    from scipy.stats import norm
    from scipy.stats import t as t_dist
    rows = []
    for j, t in enumerate(terms, start=1):
        se = float(np.sqrt(max(V2[j, j], 0.0)))
        z = abs(float(b2[j]) / se) if se > 0 else None
        rows.append({**t, f"b_{base}": float(b[j]), f"se_{base}": float(np.sqrt(max(V[j, j], 0.0))), "b": float(b2[j]),
                     "se": se, "p": None if z is None else float(2 * (norm.sf(z) if df is None else t_dist.sf(z, df)))})
    return rows


def _live_fe(X, nt):
    """X with only the fixed-effect dummies (after the constant and nt terms) that are 1 somewhere; when the base
    group is gone (the rest sum to 1, as the constant does), another becomes the base."""
    fe = [j for j in range(1 + nt, X.shape[1]) if X[:, j].any()]
    if fe and np.isclose(X[:, fe].sum(axis=1), 1).all():
        fe = fe[1:]
    return X[:, list(range(1 + nt)) + fe]


def _fe_group(X, nt) -> np.ndarray:
    """Each unit's fixed-effect group code: the column of its dummy (the dummies follow the constant and nt terms;
    X has at least one), the last that is 1 should several be, 0 for the base group."""
    D = X[:, :nt:-1] == 1                              # the dummies, last first, so argmax finds the last that is 1
    return np.where(D.any(axis=1), X.shape[1] - 1 - D.argmax(axis=1), 0)


def _whole_groups(X, nt, *masks) -> np.ndarray:
    """With fixed effects (dummies after the constant and nt terms), False for the units of each group whose units
    all satisfy one of the masks (a group all censored at one limit, say: its dummy would run off); else True."""
    keep = np.ones(X.shape[0], dtype=bool)
    if X.shape[1] <= 1 + nt:
        return keep
    g = _fe_group(X, nt)
    for mk in masks:                                   # a group stays if any of its units is outside the mask
        keep &= (np.bincount(g, weights=~mk, minlength=X.shape[1]) > 0)[g]
    return keep


def _flat_groups_out(X, yv, cl, nt):
    """With fixed effects, leave out the units of the groups where a 0-to-1 outcome is all 0 or all 1 (their dummy
    would run off, as Stata's logit drops them). Returns (X, yv, cl, how many units left out)."""
    if X.shape[1] <= 1 + nt:
        return X, yv, cl, 0
    g = _fe_group(X, nt)
    with np.errstate(invalid="ignore"):              # indices no group uses are 0 / 0, never read
        m = np.bincount(g, weights=yv) / np.bincount(g)
    keep = (m[g] > 0) & (m[g] < 1)
    dropped = int((~keep).sum())
    if dropped and keep.any():
        X, yv, cl = _live_fe(X[keep], nt), yv[keep], None if cl is None else cl[keep]
    return X, yv, cl, dropped
