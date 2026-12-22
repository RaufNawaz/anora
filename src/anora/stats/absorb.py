"""OLS with one set of fixed effects absorbed by demeaning, for designs too wide to fit with dummy columns.

cj_data writes a fixed effect as G - 1 dummy columns after the named ones, [const, x..., c..., dummies] (the
viewer's design), and fit_ols factors all of them. At 20,000 hexagons and 700 districts that is a QR of a
20,000 x 703 matrix, and the checks repeat it: once per placebo variable, once per refit of the fragility check.

By Frisch-Waugh-Lovell the named coefficients are those of y on the regressors with each group's mean taken out
(X~, y~), and every estimate Anora reports from the fit is a linear function of y:

    beta  = A' y,    A  = X~ S,  S = (X~'X~)^-1               (x and the controls)
    const = a0' y,   a0 = 1_0 / n_0 - A xbar_0                 (the base group's effect, as the dummy fit's
                                                                intercept: group 0, the lowest id, is the base)

A covariance of the named terms is then a sandwich on these influence vectors: classical s^2 [A a0]'[A a0],
robust sum_i e_i^2 a_i a_i', clustered sum_g s_g s_g' with s_g = sum_(i in g) e_i a_i, Conley the kernel-weighted
sum. Each equals the named block of the dummy fit's covariance in exact arithmetic (tests/unit/test_absorb.py
holds them to 1e-9 on every recorded fixed-effect test), as do the residuals, fitted values, R², degrees of
freedom and k. The hat matrix is the projection on the group indicators plus that on X~, so leverage is
1 / n_g + x~_i' S x~_i, and Moran's analytic moments follow (anora.spatial.moran).

What differs: `kappa` is the condition number of the demeaned regressors (the dummy design's is the QR this
avoids), and the fixed effects' own coefficients are not computed (nothing reads them).

run_spec absorbs only above EXACT_K columns, where fit_ols already leaves the viewer's order of additions; below
it the dummy fit is kept, so the recorded goldens are reproduced digit for digit. Poisson keeps the dummies.
"""
from __future__ import annotations

import math

import numpy as np

from anora.stats.linalg import EXACT_K, _seqsum, lsq

ABSORB_K = EXACT_K  # an OLS with more columns than this, fixed-effect dummies included, absorbs them


def absorbs(pois: bool, n_fe: int, k: int) -> bool:
    """Whether a test is fitted with its fixed effects absorbed: OLS, with fixed effects, wider than ABSORB_K."""
    return not pois and n_fe > 0 and k > ABSORB_K


class Groups:
    """Each unit's fixed-effect group, codes 0..G-1 with none empty, and the group means of a column."""

    def __init__(self, codes):
        """codes: one integer per unit. Recoded to 0..G-1 in sorted order, so a subset with groups missing works."""
        lv, g = np.unique(np.asarray(codes), return_inverse=True)
        self.g = g.astype(np.intp)
        self.G = len(lv)
        self.size = np.bincount(self.g, minlength=self.G).astype(np.float64)

    def means(self, v) -> np.ndarray:
        """The mean of v in each group (G values)."""
        return np.bincount(self.g, weights=v, minlength=self.G) / self.size

    def demean(self, v) -> np.ndarray:
        """v minus its group's mean, unit by unit."""
        return v - self.means(v)[self.g]


def fit_ols_absorbed(X, y, n: int, fe, cl=None) -> dict:
    """OLS of y on the named columns X = [const, x..., c...] and fixed effects by the group codes fe, the
    effects absorbed. Returns fit_ols's keys for the named terms only (beta, Vc, Vr, XtXi are m x m for the
    m named columns) and `absorbed`: {groups, Xt (n x m-1, the demeaned regressors), S, A (n x m, the influence
    vectors, intercept first)}. {"error": "collinear", "col"} as fit_ols: col >= m when the fixed effects absorb a
    regressor (it does not vary within the groups), the column of X otherwise."""
    m = len(X)
    grp = Groups(np.asarray(fe)[:n])
    k = m + grp.G - 1                                  # the dummy design's columns: const, regressors, G - 1 dummies
    yv = np.asarray(y, dtype=np.float64)[:n]
    raw = [np.asarray(c, dtype=np.float64)[:n] for c in X[1:]]
    cols = [grp.demean(c) for c in raw]
    for j, (c, r) in enumerate(zip(cols, raw, strict=True)):
        # Nothing left within the groups (to rounding): the dummy fit refuses this too, naming a dummy column.
        if not math.sqrt(float(c @ c)) > 1e-10 * math.sqrt(float(r @ r)):
            return {"error": "collinear", "col": m + j}
    yt = grp.demean(yv)
    L = lsq(cols, yt, n)
    if "error" in L:
        return {**L, "col": L["col"] + 1} if L.get("col", -1) >= 0 else L
    Xt = np.column_stack(cols)
    S = np.asarray(L["XtXi"], dtype=np.float64)
    b = np.asarray(L["beta"], dtype=np.float64)
    e = yt - Xt @ b                                    # the dummy fit's residuals: y less its group effect and X b
    fitted = yv - e

    # The intercept: the base group's effect, y's mean there less the regressors' means there times b.
    base = grp.g == 0
    n0 = float(grp.size[0])
    xbar0 = np.array([float(r[base].sum()) / n0 for r in raw])
    const = float(yv[base].sum()) / n0 - float(xbar0 @ b)
    Sx = S @ xbar0
    XtXi = np.empty((m, m))
    XtXi[0, 0] = 1 / n0 + float(xbar0 @ Sx)            # a0'a0: X~ sums to zero within group 0, so no cross term
    XtXi[0, 1:] = XtXi[1:, 0] = -Sx
    XtXi[1:, 1:] = S
    Ab = Xt @ S
    A = np.column_stack([base / n0 - Ab @ xbar0, Ab])

    sse = _seqsum(e * e)
    my = _seqsum(yv) / n
    tss = _seqsum((yv - my) ** 2)
    with np.errstate(divide="ignore", invalid="ignore"):      # JavaScript's division, as fit_ols
        s2 = np.float64(sse) / np.float64(n - k)
        Ae = A * e[:, None]
        if cl is not None:
            _, cg = np.unique(np.asarray(cl)[:n], return_inverse=True)
            G = int(cg.max()) + 1
            Sg = np.zeros((G, m))
            np.add.at(Sg, cg, Ae)
            Vr = (Sg.T @ Sg) * G / np.float64(G - 1) * (np.float64(n - 1) / np.float64(n - k))
        else:
            G = None
            Vr = (Ae.T @ Ae) * n / np.float64(n - k)                       # HC1, as fit_ols
        r2 = 1 - np.float64(sse) / np.float64(tss)
        adj = 1 - (np.float64(sse) / (n - k)) / (np.float64(tss) / (n - 1))
    return {
        "beta": [const, *b.tolist()],
        "Vc": (XtXi * s2).tolist(),
        "Vr": Vr.tolist(),
        "G": G,
        "dfP": G - 1 if G is not None else n - k,
        "fitted": fitted,
        "resid": e,
        "r2": float(r2),
        "adj": float(adj),
        "df": n - k,
        "kappa": L["kappa"],
        "XtXi": XtXi.tolist(),
        "absorbed": {"groups": grp, "Xt": Xt, "S": S, "A": A, "k": k},
    }


def leverage(ab: dict) -> np.ndarray:
    """Each unit's hat value: 1 / n_g for the group effects plus x~_i' S x~_i for the regressors."""
    grp, Xt, S = ab["groups"], ab["Xt"], ab["S"]
    return 1 / grp.size[grp.g] + np.einsum("ij,ij->i", Xt @ S, Xt)


def partial_out(ab: dict, j: int, y, n: int):
    """For the placebo: (project, y~) where project(x) is x with the group means and the other regressors (every
    named column but j, j >= 1 in [const, x..., c...]) taken out, and y~ is y so treated. The fixed-effect
    version of _ols_t's QR of the other columns: by Frisch-Waugh-Lovell the same residual-maker."""
    grp, Xt = ab["groups"], ab["Xt"]
    W = np.delete(Xt, j - 1, axis=1)
    Q = np.linalg.qr(W)[0] if W.shape[1] else np.zeros((n, 0))

    def project(x):
        """x less its group means and its projection on the other demeaned regressors."""
        xt = grp.demean(np.asarray(x, dtype=np.float64)[:n])
        return xt - Q @ (Q.T @ xt)

    return project, project(y)
