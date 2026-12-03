"""A linear model with a random intercept by group (a province or district), as Stata's mixed y x || group: and
lme4's lmer(y ~ x + (1 | group)): y_gi = x_gi b + u_g + e_gi, u_g ~ N(0, s_u²), e_gi ~ N(0, s_e²). Fitted by REML
(lme4's default, Stata's reml) or ML (Stata's default), the likelihood profiled over the one ratio t = s_u² / s_e²:
for a given t, b is GLS and s_e² has a closed form, so only t is searched (on log t, to the end). b's standard errors
are model-based, s_e² (X' V^-1 X)^-1, as both report them. ICC = s_u² / (s_u² + s_e²), the share of the residual
variance that lies between groups. LR test against OLS: chibar2(01), half chi2(1)'s tail since s_u² >= 0, as
Stata's "LR test vs. linear model" (by REML, both likelihoods REML, as Stata). robust: b's covariance clustered by
group, as Stata's vce(robust) (ML only, as Stata): G / (G - 1) A^-1 (sum over groups of s_g s_g') A^-1, A = X' V^-1 X
and s_g = X_g' V_g^-1 r_g the group's score in b (Stata's observed information keeps b's block apart from the
variances', which is why this closed form is its fixed-effect block).
"""
from __future__ import annotations

import numpy as np
from scipy.optimize import minimize_scalar
from scipy.stats import chi2, norm


def _profile(t: float, X, y, g, sizes, reml: bool):
    """-2 log likelihood (REML or ML) at ratio t, with b and s_e² at their profiled values."""
    n, p = X.shape
    a = t / (1 + t * sizes)                            # V_g^-1 = (I - a_g 1 1') / s_e² within group g
    Xs, ys = np.zeros((len(sizes), p)), np.zeros(len(sizes))
    np.add.at(Xs, g, X)
    np.add.at(ys, g, y)
    A = X.T @ X - (Xs * a[:, None]).T @ Xs            # X' V^-1 X * s_e²
    c = X.T @ y - (Xs * a[:, None]).T @ ys
    b = np.linalg.solve(A, c)
    r = y - X @ b
    rs = np.zeros(len(sizes))
    np.add.at(rs, g, r)
    q = float(r @ r - a @ (rs * rs))                  # r' V^-1 r * s_e²
    logdet = float(np.sum(np.log1p(t * sizes)))
    m = n - p if reml else n
    s2 = q / m
    dev = m * (1 + np.log(2 * np.pi * s2)) + logdet
    if reml:
        dev += np.linalg.slogdet(A)[1]
    return dev, b, s2, A


def fit_mixed(y, X, groups, reml: bool = True, robust: bool = False) -> dict:
    """y: n; X: n x p (the constant first); groups: n labels. Returns {b, se, z, p, sd_u, sd_e, icc, ll, ll_ols, lr,
    p_lr, n_groups, sizes: (min, mean, max), reml, robust}. ValueError for fewer than 2 groups, a rank-deficient X,
    or robust with REML."""
    y = np.asarray(y, dtype=np.float64)
    X = np.asarray(X, dtype=np.float64)
    p = X.shape[1]
    labels, g = np.unique(np.asarray(groups), return_inverse=True)
    G = len(labels)
    if G < 2:
        raise ValueError("one group: a random intercept needs at least two")
    if robust and reml:
        raise ValueError("robust standard errors need maximum likelihood (as Stata, which does not allow them with REML)")
    if np.linalg.matrix_rank(X) < p:
        raise ValueError("the variables are collinear")
    sizes = np.bincount(g, minlength=G).astype(np.float64)
    # t = s_u² / s_e² searched on log t (a grid over e^-20..e^20, then a bounded search between the grid points
    # around its minimum): t is then found to a relative 1e-12 even when nearly all the variance is between groups;
    # t = 0 (OLS) is compared separately, the boundary the log cannot reach
    f = lambda lt: _profile(np.exp(lt), X, y, g, sizes, reml)[0]
    ls = np.linspace(-20, 20, 81)
    i = int(np.argmin([f(v) for v in ls]))
    lt = float(minimize_scalar(f, bounds=(ls[max(i - 1, 0)], ls[min(i + 1, len(ls) - 1)]), method="bounded",
                               options={"xatol": 1e-12}).x)
    dev0 = _profile(0.0, X, y, g, sizes, reml)[0]
    t = 0.0 if dev0 <= f(lt) else float(np.exp(lt))
    dev, b, s2, A = _profile(t, X, y, g, sizes, reml)
    Ai = np.linalg.inv(A)
    if robust:                                         # each group's score in b, s_e² factored out (it cancels)
        a = t / (1 + t * sizes)
        r = y - X @ b
        Sg, Xs, rs = np.zeros((G, p)), np.zeros((G, p)), np.zeros(G)
        np.add.at(Sg, g, X * r[:, None])
        np.add.at(Xs, g, X)
        np.add.at(rs, g, r)
        Sg -= (a * rs)[:, None] * Xs
        V = G / (G - 1) * Ai @ (Sg.T @ Sg) @ Ai
    else:
        V = s2 * Ai
    se = np.sqrt(np.diag(V))
    z = b / se
    lr = max(dev0 - dev, 0.0)
    return {"b": b.tolist(), "se": se.tolist(), "z": z.tolist(), "p": (2 * norm.sf(np.abs(z))).tolist(),
            "sd_u": float(np.sqrt(t * s2)), "sd_e": float(np.sqrt(s2)), "icc": t / (1 + t),
            "ll": -dev / 2, "ll_ols": -dev0 / 2, "lr": lr, "p_lr": float(0.5 * chi2.sf(lr, 1)) if lr > 0 else 1.0,
            "n_groups": G, "sizes": [int(sizes.min()), float(sizes.mean()), int(sizes.max())], "reml": reml, "robust": robust}
