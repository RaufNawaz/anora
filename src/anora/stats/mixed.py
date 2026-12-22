"""A linear model with a random intercept by group (a province or district), as Stata's mixed y x || group: and
lme4's lmer(y ~ x + (1 | group)): y_gi = x_gi b + u_g + e_gi, u_g ~ N(0, s_u²), e_gi ~ N(0, s_e²). Fitted by REML
(lme4's default, Stata's reml) or ML (Stata's default), the likelihood profiled over the one ratio t = s_u² / s_e²:
for a given t, b is GLS and s_e² has a closed form, so only t is searched (on log t, to the end). b's standard errors
are model-based, s_e² (X' V^-1 X)^-1, as both report them. ICC = s_u² / (s_u² + s_e²), the share of the residual
variance that lies between groups. LR test against OLS: chibar2(01), half chi2(1)'s tail since s_u² >= 0, as
Stata's "LR test vs. linear model" (by REML, both likelihoods REML, as Stata). robust: b's covariance clustered by
group, as Stata's vce(robust) (ML only, as Stata): G / (G - 1) A^-1 (sum over groups of s_g s_g') A^-1, A = X' V^-1 X
and s_g = X_g' V_g^-1 r_g the group's score in b (Stata's observed information keeps b's block apart from the
variances', which is why this closed form is its fixed-effect block). fit_mixed_slope: a random slope too, on one
variable, the two random effects' covariance unstructured, with each group's slope. fe_re_tests: whether a random
intercept is enough, Stata's hausman fe re and Mundlak's test robust to clustering. fit_mepoisson: a Poisson test's
random intercept, as Stata's mepoisson and lme4's glmer(family = poisson); fit_menbreg and fit_melogit: the same
with negative binomial counts or a 0/1 outcome, as Stata's menbreg and melogit (_fit_aghq, one fitter for both).
"""
from __future__ import annotations

import numpy as np
from scipy.optimize import minimize, minimize_scalar
from scipy.special import digamma, expit, gammaln, logsumexp
from scipy.stats import chi2, norm

from anora.stats.mle import full_rank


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
    if not full_rank(X):   # judged on unit-length columns, as OLS's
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


def _sums(X, Z, y, g, G):
    """Each group's Z'Z, Z'X and Z'y (G x q x q, G x q x p, G x q): all the slope model needs of the data."""
    q, p = Z.shape[1], X.shape[1]
    ZZ, ZX, Zy = np.zeros((G, q, q)), np.zeros((G, q, p)), np.zeros((G, q))
    np.add.at(ZZ, g, Z[:, :, None] * Z[:, None, :])
    np.add.at(ZX, g, Z[:, :, None] * X[:, None, :])
    np.add.at(Zy, g, Z * y[:, None])
    return ZZ, ZX, Zy


def _profile_slope(theta, X, y, S, reml: bool):
    """-2 log likelihood (REML or ML) with the random effects' covariance s_e² L L', L lower-triangular from theta (as
    lme4), b and s_e² profiled out: V_g / s_e² = I + Z_g L L' Z_g' handled through M_g = I + L' Z_g'Z_g L (q x q)."""
    n, p = X.shape
    ZZ, ZX, Zy = S
    q = ZZ.shape[1]
    L = np.zeros((q, q))
    L[np.tril_indices(q)] = theta
    M = np.eye(q) + L.T @ ZZ @ L                       # G x q x q
    Mc = np.linalg.cholesky(M)                         # one factor gives log|V_g| (its diagonal) and, by Woodbury,
    U = np.linalg.solve(Mc, np.concatenate([L.T @ ZX, L.T @ Zy[:, :, None]], axis=2))   # V^-1 = I - Z L M^-1 L' Z'
    W = np.column_stack([X, y])
    C = W.T @ W - np.einsum("gqi,gqj->ij", U, U)      # [X y]' V^-1 [X y] * s_e²
    A, c = C[:p, :p], C[:p, p]
    b = np.linalg.solve(A, c)
    m = n - p if reml else n
    s2 = float(C[p, p] - b @ c) / m
    dev = m * (1 + np.log(2 * np.pi * s2)) + 2 * np.log(np.diagonal(Mc, axis1=1, axis2=2)).sum()
    if reml:
        dev += np.linalg.slogdet(A)[1]
    return dev, b, s2, A, L, M


def fit_mixed_slope(y, X, j: int, groups, reml: bool = True) -> dict:
    """A random intercept and a random slope on X's column j (1 <= j < p) by group, their covariance unstructured,
    as Stata's mixed y x || group: x_j, cov(unstructured) and lme4's (1 + x_j | group). (RE)ML profiled over the 3
    parameters of L (lme4's theta) by L-BFGS-B. Returns {b, se, z, p, sd_u0, sd_u1, corr, sd_e, ll, ll_ri, lr, p_lr,
    slopes: each group's b_j + u_1g (the BLUP, Stata's predict, reffects), labels}. lr: twice the gain in log
    likelihood over the random intercept alone (fit_mixed), p from chi2(2), conservative (the variances are at
    least 0), as Stata's lrtest. ValueError for fewer than 3 groups, a bad j, or a rank-deficient X."""
    y = np.asarray(y, dtype=np.float64)
    X = np.asarray(X, dtype=np.float64)
    p = X.shape[1]
    if not 1 <= j < p:
        raise ValueError(f"j: a column of X other than the constant, 1 to {p - 1}")
    ri = fit_mixed(y, X, groups, reml=reml)            # its refusals first (one group, collinear X)
    labels, g = np.unique(np.asarray(groups), return_inverse=True)
    G = len(labels)
    if G < 3:
        raise ValueError("a random slope needs at least three groups")
    # the random part is fitted on [1, (x_j - m) / sd] so that the starts below are on a fixed scale whatever x_j's
    # units (on x_j itself, a tiny or huge x_j left the search far from its optimum); the likelihood is the same,
    # and the covariance and each group's effects are mapped back to x_j by C below
    m, sd = X[:, j].mean(), X[:, j].std()
    C = np.array([[1.0, -m / sd], [0.0, 1 / sd]])     # (u0, u1) on x_j = C (u0, u1) on the standardized x_j
    S = _sums(X, np.column_stack([np.ones(len(y)), (X[:, j] - m) / sd]), y, g, G)
    f = lambda th: _profile_slope(th, X, y, S, reml)[0]
    bounds = [(0, None), (None, None), (0, None)]      # L's diagonal >= 0: one Cholesky factor for each covariance
    t0 = ri["sd_u"] / ri["sd_e"]                       # start from the random intercept's fit, and from a slope too
    best = min((minimize(f, s0, method="L-BFGS-B", bounds=bounds, options={"ftol": 1e-15, "gtol": 1e-10, "maxiter": 2000})
                for s0 in ([t0, 0.0, 0.1], [max(t0, 0.3), 0.0, 0.3])), key=lambda r: r.fun)
    dev, b, s2, A, L, M = _profile_slope(best.x, X, y, S, reml)
    Sig = s2 * C @ L @ L.T @ C.T
    se = np.sqrt(np.diag(s2 * np.linalg.inv(A)))
    z = b / se
    _, ZX, Zy = S
    u = C @ L @ np.linalg.solve(M, (L.T @ (Zy - ZX @ b)[:, :, None]))[:, :, 0].T   # q x G: L M_g^-1 L' Z_g'(y_g - X_g b)
    sd0, sd1 = np.sqrt(np.diag(Sig))
    lr = max(ri["ll"] * -2 - dev, 0.0)
    return {"b": b.tolist(), "se": se.tolist(), "z": z.tolist(), "p": (2 * norm.sf(np.abs(z))).tolist(),
            "sd_u0": float(sd0), "sd_u1": float(sd1), "corr": float(Sig[0, 1] / (sd0 * sd1)) if sd0 * sd1 > 0 else None,
            "sd_e": float(np.sqrt(s2)), "ll": -dev / 2, "ll_ri": ri["ll"], "lr": lr, "p_lr": float(chi2.sf(lr, 2)),
            "labels": labels.tolist(), "slopes": (b[j] + u[1]).tolist(), "reml": reml}


def _gmean(A, g, T):
    """Each group's mean of A (rows: units, g: their group numbers, T: the groups' sizes): G rows."""
    s = np.zeros((len(T),) + A.shape[1:])
    np.add.at(s, g, A)
    return s / T.reshape((-1,) + (1,) * (A.ndim - 1))


def _swamy_arora(y, X, g, T):
    """Stata's xtreg y x, re: s_e² from the within fit (its rank as df), s_u² from the between fit on the groups'
    means less s_e² over the harmonic mean size (at least 0), then OLS on the data quasi-demeaned by each group's
    theta = 1 - sqrt(s_e² / (T_g s_u² + s_e²)). Returns b, the quasi-demeaned X and residuals, s_u², s_e²."""
    N, G = len(y), len(T)
    mX, my = _gmean(X, g, T), _gmean(y, g, T)
    Xw, yw = X[:, 1:] - mX[g, 1:], y - my[g]
    ew = yw - Xw @ np.linalg.lstsq(Xw, yw, rcond=None)[0]
    s2e = float(ew @ ew) / (N - G - np.linalg.matrix_rank(Xw))
    eb = my - mX @ np.linalg.lstsq(mX, my, rcond=None)[0]
    s2u = max(float(eb @ eb) / (G - np.linalg.matrix_rank(mX)) - s2e * float(np.mean(1 / T)), 0.0)
    th = (1 - np.sqrt(s2e / (T * s2u + s2e)))[g]
    Xr, yr = X - th[:, None] * mX[g], y - th * my[g]
    b = np.linalg.lstsq(Xr, yr, rcond=None)[0]
    return b, Xr, yr - Xr @ b, s2u, s2e


def _added(M, start: int) -> list[int]:
    """M's columns from start on that each add to the rank of the columns kept before them (all of those before
    start kept), on unit-scaled columns: the later of two collinear columns is dropped, as Stata's o. prefix."""
    M = M / np.maximum(np.linalg.norm(M, axis=0), 1e-300)
    keep = list(range(start))
    for c in range(start, M.shape[1]):
        if np.linalg.matrix_rank(M[:, [*keep, c]]) == len(keep) + 1:
            keep.append(c)
    return keep[start:]


def fe_re_tests(y, X, groups) -> dict:
    """Is a random intercept by group enough, or do the variables' coefficients within groups differ from the pooled
    ones (as they do when the group intercepts move with the variables)? Hausman: Stata's xtreg y x, fe and xtreg y
    x, re (Swamy-Arora, above), then hausman fe re, d' (V_fe - V_re)^+ d with d the gap in b (each fit's own V; df
    the rank of the difference, which need not be positive definite, so h can be negative: the test's assumptions
    fail on the data). The rank and pseudo-inverse are taken with V_fe - V_re scaled to a unit diagonal, so h does
    not change with the variables' units (Stata's does: on variables of scales 1e4 and 1e-3 it reports df 1). Mundlak:
    the random-intercept fit with each variable's group mean added, its covariance clustered by group (xtreg y x m,
    re vce(cluster group): G / (G - 1) (N - 1) / (N - k) A^-1 sum s_g s_g' A^-1), and the Wald chi2 that the means'
    coefficients are all 0; valid without Hausman's assumption that the errors are homoskedastic and independent
    within groups. Only X's columns that vary within groups enter either test, the later of two collinear within
    groups dropped (as xtreg, fe), and a mean collinear with X or the means before it is left out (as Stata's o.).
    Returns {vary (X's columns in the within fit), b_fe, se_fe (None elsewhere), b_re, se_re, sd_u, sd_e, h, h_df,
    h_p, mundlak, mundlak_df, mundlak_p (None with no mean left)}. ValueError when no variable varies within groups,
    or for too few groups (the between fit needs more than p) or units."""
    y = np.asarray(y, dtype=np.float64)
    X = np.asarray(X, dtype=np.float64)
    labels, g = np.unique(np.asarray(groups), return_inverse=True)
    G, (N, p) = len(labels), X.shape
    T = np.bincount(g, minlength=G).astype(np.float64)
    if not full_rank(X):   # judged on unit-length columns, as OLS's
        raise ValueError("the variables are collinear")
    mX = _gmean(X, g, T)
    Xw = X[:, 1:] - mX[g, 1:]
    vary = np.flatnonzero(np.linalg.norm(Xw, axis=0) > 1e-10 * np.linalg.norm(X[:, 1:], axis=0))
    j = 1 + vary[_added(Xw[:, vary], 0)]              # X's columns in the within fit
    k = len(j)
    if not k:
        raise ValueError("no variable varies within the groups")
    if G <= p or N - G - k <= 0:
        raise ValueError(f"too few groups ({G}) or units for {p} coefficients")
    Xw = Xw[:, j - 1]
    bw = np.linalg.lstsq(Xw, y - _gmean(y, g, T)[g], rcond=None)[0]
    b, Xr, e, s2u, s2e = _swamy_arora(y, X, g, T)
    Vfe = s2e * np.linalg.inv(Xw.T @ Xw)               # s2e has the within fit's df, N - G - k, as xtreg, fe
    Vre = float(e @ e) / (N - p) * np.linalg.inv(Xr.T @ Xr)
    d, Vd = bw - b[j], Vfe - Vre[np.ix_(j, j)]
    sc = 1 / np.sqrt(np.maximum(np.abs(np.diag(Vd)), 1e-300))   # Vd on a unit diagonal: rank and h free of units
    Vs = Vd * np.outer(sc, sc)
    h, h_df = float((d * sc) @ np.linalg.pinv(Vs) @ (d * sc)), int(np.linalg.matrix_rank(Vs))
    M = mX[g][:, j]                                    # Mundlak: the within columns' group means, those that add
    km = [c - p for c in _added(np.column_stack([X, M]), p)]
    m = None
    if km:
        Xm = np.column_stack([X, M[:, km]])
        bm, Xrm, em, _, _ = _swamy_arora(y, Xm, g, T)
        A = np.linalg.inv(Xrm.T @ Xrm)
        S = np.zeros((G, Xm.shape[1]))
        np.add.at(S, g, Xrm * em[:, None])
        V = G / (G - 1) * (N - 1) / (N - Xm.shape[1]) * A @ (S.T @ S) @ A
        m = float(bm[p:] @ np.linalg.solve(V[p:, p:], bm[p:]))
    b_fe, se_fe = [None] * p, [None] * p
    for i, c in enumerate(j):
        b_fe[c], se_fe[c] = float(bw[i]), float(np.sqrt(Vfe[i, i]))
    return {"vary": [c in j for c in range(p)], "b_fe": b_fe, "se_fe": se_fe, "b_re": b.tolist(),
            "se_re": np.sqrt(np.diag(Vre)).tolist(), "sd_u": float(np.sqrt(s2u)), "sd_e": float(np.sqrt(s2e)),
            "h": h, "h_df": h_df, "h_p": float(chi2.sf(h, h_df)) if h_df else None, "mundlak": m, "mundlak_df": len(km),
            "mundlak_p": float(chi2.sf(m, len(km))) if km else None}


def _mep_ll(X, y, off, g, G: int, nq: int):
    """log L(b, log s_u) of Poisson with a random intercept u_g ~ N(0, s_u²), each group's integral over u by
    nq-point Gauss-Hermite adapted to its integrand's mode and curvature (Stata's mcaghermite; nq = 1 is the Laplace
    approximation, lme4's glmer default and Stata's intmethod(laplace)). Only group sums of the data enter. Each
    group's mode by Newton, all groups at once, from u = log(max(sy, Se) / Se), never left of the mode: the score
    sy - Se e^u - u / s_u² is concave and falling in u, so from there Newton walks down to the mode without
    overshooting (from 0, a group with counts far above the fixed part's jumped far past it and crawled back)."""
    x, w = np.polynomial.hermite.hermgauss(nq)
    lw = np.log(w) + x ** 2                            # Gauss-Hermite weights for an integrand not times e^-x²
    sy = np.bincount(g, y, G)
    const = np.bincount(g, gammaln(y + 1), G)
    p = X.shape[1]

    def ll(th) -> float:
        with np.errstate(over="ignore", invalid="ignore", divide="ignore"):   # a far step: -inf, which the search rejects
            s2 = np.exp(2 * th[p])
            eta = X @ th[:p] + off
            Se, sye = np.maximum(np.bincount(g, np.exp(eta), G), 1e-300), np.bincount(g, y * eta, G)
            u = np.log(np.maximum(sy, Se) / Se)
            for _ in range(200):
                step = (sy - Se * np.exp(u) - u / s2) / (Se * np.exp(u) + 1 / s2)
                u += step
                if not np.max(np.abs(step)) > 1e-12:   # converged, or nan
                    break
            else:
                return -np.inf                         # not converged: no finite value to trust
            tau = 1 / np.sqrt(Se * np.exp(u) + 1 / s2)    # the integrand's sd at its mode
            v = u[:, None] + np.sqrt(2) * tau[:, None] * x
            h = sye[:, None] + sy[:, None] * v - Se[:, None] * np.exp(v) - v ** 2 / (2 * s2)
            r = float(np.sum(np.log(np.sqrt(2) * tau) + logsumexp(lw + h, axis=1) - const - 0.5 * np.log(2 * np.pi * s2)))
        return r if np.isfinite(r) else -np.inf
    return ll


def _grad_hess(f, th, h):
    """f's gradient and Hessian at th by central differences, step h[i] in coordinate i."""
    k = len(th)
    E = np.diag(h)
    f0 = f(th)
    gr, H = np.zeros(k), np.zeros((k, k))
    for i in range(k):
        fp, fm = f(th + E[i]), f(th - E[i])
        gr[i] = (fp - fm) / (2 * h[i])
        H[i, i] = (fp - 2 * f0 + fm) / h[i] ** 2
        for j in range(i + 1, k):
            H[i, j] = H[j, i] = (f(th + E[i] + E[j]) - f(th + E[i] - E[j]) - f(th - E[i] + E[j])
                                 + f(th - E[i] - E[j])) / (4 * h[i] * h[j])
    return gr, H


def _poisson(X, y, off):
    """Poisson by Newton (X on a unit scale): b, its model-based covariance (the inverse information), log
    likelihood. ValueError when it does not converge (separation: a coefficient running off to infinity)."""
    b = np.linalg.lstsq(X, np.log(y + 0.5) - off, rcond=None)[0]
    for _ in range(100):
        with np.errstate(over="ignore"):
            mu = np.exp(X @ b + off)
        step = np.linalg.solve(X.T @ (X * mu[:, None]), X.T @ (y - mu))
        b = b + step
        if np.max(np.abs(step)) < 1e-10 * max(1.0, np.max(np.abs(b))):
            break
    else:
        raise ValueError("the Poisson fit does not converge (a variable may separate the zeros)")
    mu = np.exp(X @ b + off)
    ll = float(np.sum(y * np.log(np.where(y > 0, mu, 1)) - mu - gammaln(y + 1)))
    return b, np.linalg.inv(X.T @ (X * mu[:, None])), ll


def fit_mepoisson(y, X, groups, off=None, nq: int = 30) -> dict:
    """Poisson with a random intercept by group: log E(y_gi) = x_gi b + off_gi + u_g, u_g ~ N(0, s_u²), by maximum
    likelihood, as Stata's mepoisson y x, exposure() || group: and glmer. nq quadrature points per group (_mep_ll):
    30 (the default) is the integral to rounding (Stata's intpoints(30)); 1 is the Laplace approximation. Stata's
    own default, 7 points adapted by mean and variance, is about 1e-4 from the integral in log likelihood. Fitted on
    X's variables centred and scaled to sd 1 (on their own units a variable of scale 1e4 stalled the search and
    skewed the finite-difference steps), b and its covariance mapped back. BFGS on (b, log s_u) from the Poisson fit,
    then Newton on central differences; b's standard errors from that Hessian (Stata's OIM). With no variance between
    groups (s_u below 1e-6, or a log likelihood gain under 1e-9) it is Poisson's fit, as Stata's. LR test against
    Poisson: chibar2(01). Returns {b, se, z, p, b_pois, sd_u, ll, ll_pois, lr, p_lr, n_groups, sizes, nq}.
    ValueError for fewer than 2 groups, X's first column not the constant, a rank-deficient X, or a Poisson fit that
    does not converge."""
    y = np.asarray(y, dtype=np.float64)
    X = np.asarray(X, dtype=np.float64)
    p = X.shape[1]
    off = np.zeros(len(y)) if off is None else np.asarray(off, dtype=np.float64)
    labels, g = np.unique(np.asarray(groups), return_inverse=True)
    G = len(labels)
    if G < 2:
        raise ValueError("one group: a random intercept needs at least two")
    if not (X[:, 0] == 1).all():
        raise ValueError("X's first column must be the constant")
    if not full_rank(X):   # judged on unit-length columns, as OLS's
        raise ValueError("the variables are collinear")
    m, sd = X[:, 1:].mean(axis=0), X[:, 1:].std(axis=0)
    Z = np.column_stack([X[:, 0], (X[:, 1:] - m) / sd])
    C = np.eye(p)                                      # b on X's units = C b on Z's
    C[0, 1:], C[1:, 1:] = -m / sd, np.diag(1 / sd)
    bp, Vp, llp = _poisson(Z, y, off)
    ll = _mep_ll(Z, y, off, g, G, nq)
    best = min((minimize(lambda t: -ll(t), np.r_[bp, ls], method="BFGS", options={"gtol": 1e-10})
                for ls in (np.log(0.3), 0.0)), key=lambda r: r.fun)  # two starts for s_u: 0.3 and 1
    th, lv, H = best.x, -best.fun, None
    for _ in range(5):                                 # Newton steps: BFGS's own gradient stops short of rounding
        gr, H = _grad_hess(ll, th, 1e-4 * np.maximum(1, np.abs(th)))
        try:
            nt = th - np.linalg.solve(H, gr)
        except np.linalg.LinAlgError:                  # flat in log s_u near the boundary: leave it to the rule below
            break
        if not ll(nt) > lv:
            break
        th, lv, H = nt, ll(nt), None
    if th[p] < np.log(1e-6) or lv - llp < 1e-9:
        b, V, su, lv = bp, Vp, 0.0, llp
    else:
        # The standard errors' Hessian takes a step 10 times Newton's: at 1e-4 the log likelihood's rounding,
        # amplified by 1/h², moved a badly scaled fit's standard errors by up to 4e-4 between machines and runs
        # (s_u 2.5 with variables on 1e4 and 1e-3); at 1e-3 every Stata case agrees to its tolerance.
        H = _grad_hess(ll, th, 1e-3 * np.maximum(1, np.abs(th)))[1]
        b, V, su = th[:p], np.linalg.inv(-H)[:p, :p], float(np.exp(th[p]))
    b, V, bp = C @ b, C @ V @ C.T, C @ bp
    se = np.sqrt(np.diag(V))
    z = b / se
    sizes = np.bincount(g, minlength=G)
    lr = max(2 * (lv - llp), 0.0)
    return {"b": b.tolist(), "se": se.tolist(), "z": z.tolist(), "p": (2 * norm.sf(np.abs(z))).tolist(),
            "b_pois": bp.tolist(), "sd_u": su, "ll": lv, "ll_pois": llp, "lr": lr,
            "p_lr": float(0.5 * chi2.sf(lr, 1)) if lr > 0 else 1.0, "n_groups": G,
            "sizes": [int(sizes.min()), float(sizes.mean()), int(sizes.max())], "nq": nq}


def _logit_fam(y):
    """A 0/1 outcome's rows for _aghq: fam(e, ex, full) at linear predictors e (n, or n x nodes) gives (log f, its
    derivative in e, minus its second derivative, [its derivatives in the extra parameters: none]), or with full
    False the middle two; bounds(ex) the lowest and highest each row's derivative can be."""
    def fam(e, ex, full):
        y_ = y if e.ndim == 1 else y[:, None]
        q = expit(e)
        s, c = y_ - q, q * (1 - q)
        return (y_ * e - np.logaddexp(0, e), s, c, []) if full else (s, c)
    return fam, lambda ex: (y - 1, y)


def _nb_fam(y):
    """The same for NB2 counts (var = mu + alpha mu²), one extra parameter, ln alpha (r = 1 / alpha)."""
    lgy = gammaln(y + 1)

    def fam(e, ex, full):
        y_ = y if e.ndim == 1 else y[:, None]
        r = np.exp(-ex[0])
        q = expit(e + ex[0])                           # mu / (r + mu)
        s, c = y_ - (y_ + r) * q, (y_ + r) * q * (1 - q)
        if not full:
            return s, c
        t = np.logaddexp(-ex[0], e)                    # log(r + mu)
        c0, d0 = gammaln(y + r) - gammaln(r) - lgy, digamma(y + r) - digamma(r)   # the parts free of e, once per row
        if e.ndim == 2:
            c0, d0 = c0[:, None], d0[:, None]
        dr = np.log(r) + 1 - t - (y_ + r) * np.exp(-t) + d0                       # d log f / d r
        return y_ * e - (y_ + r) * t + r * np.log(r) + c0, s, c, [-r * dr]
    return fam, lambda ex: (np.full(len(y), -np.exp(-ex[0])), y)


def _aghq(fam, bounds, X, off, g, G: int, nq: int, k: int):
    """f(th) -> (log L, its gradient) of a family's model (fam, bounds: _logit_fam or _nb_fam) with a random
    intercept u_g ~ N(0, s_u²), th = (b, k extra parameters, ln s_u); X, off and g sorted by group. Each group's
    integral by nq-point Gauss-Hermite at its integrand's mode and curvature, as _mep_ll. Each mode by Newton kept
    inside a bracket that holds the root (the score need not be concave in u), steps of at most 1, bisecting when one
    leaves it, warm-started from the last call's modes. The gradient is the posterior mean, over each group's nodes,
    of the complete-data score: the derivative of the integral itself, exact to the quadrature's error."""
    x, w = np.polynomial.hermite.hermgauss(nq)
    lw = np.log(w) + x ** 2                            # Gauss-Hermite weights for an integrand not times e^-x²
    p = X.shape[1]
    start = np.r_[0, np.flatnonzero(np.diff(g)) + 1]   # each group's first row

    def gs(a):
        """Group sums of a's rows (the data sorted by group)."""
        return np.add.reduceat(a, start, axis=0)
    last = {"u": np.zeros(G)}

    def f(th):
        b, ex, s2 = th[:p], th[p:p + k], np.exp(2 * th[-1])
        with np.errstate(over="ignore", invalid="ignore", divide="ignore"):   # a far step: -inf, which the search rejects
            eta = X @ b + off
            smin, smax = bounds(ex)
            lo, hi = s2 * gs(smin), s2 * gs(smax)    # the score sum(s) - u / s2 has its root here
            u = np.clip(last["u"], lo, hi)
            for _ in range(300):
                s, c = fam(eta + u[g], ex, False)
                F, D = gs(s) - u / s2, -gs(c) - 1 / s2
                lo, hi = np.where(F > 0, u, lo), np.where(F > 0, hi, u)
                nu = u - np.clip(F / D, -1, 1)
                out = (nu < lo) | (nu > hi)
                nu[out] = 0.5 * (lo[out] + hi[out])
                step, u = nu - u, nu
                if not np.max(np.abs(step)) > 1e-12 * max(1.0, np.max(np.abs(u))):
                    break
            else:
                return -np.inf, np.zeros(len(th))
            last["u"] = u
            tau = 1 / np.sqrt(gs(fam(eta + u[g], ex, False)[1]) + 1 / s2)   # the integrand's sd at its mode
            v = u[:, None] + np.sqrt(2) * tau[:, None] * x           # G x nq nodes
            lf, s, _, dex = fam(eta[:, None] + v[g], ex, True)       # n x nq
            a = lw + gs(lf) - v ** 2 / (2 * s2) - 0.5 * np.log(2 * np.pi * s2)
            L = logsumexp(a, axis=1)
            ll = float(np.sum(np.log(np.sqrt(2) * tau) + L))
            if not np.isfinite(ll):
                return -np.inf, np.zeros(len(th))
            P = np.exp(a - L[:, None])                                # each group's posterior weights on its nodes
            Pi = P[g]
            gr = np.r_[X.T @ (Pi * s).sum(axis=1), [float((Pi * d).sum()) for d in dex], float((P * (v ** 2 / s2 - 1)).sum())]
        return ll, gr
    return f


def _fit_aghq(y, X, groups, off, nq: int, base, edge=None) -> dict:
    """A random intercept by group on the model base gives, by maximum likelihood with nq adapted quadrature points
    (_aghq). base(Z, y, off) -> (th0: b and the extra parameters, log likelihood, b's covariance, fam, bounds) of the
    model without it. On X's variables centred and scaled (b and its covariance mapped back), from th0, BFGS with
    _aghq's gradient from two starts for s_u (0.3 and 1); b's standard errors from the Hessian by central differences
    of that gradient. With no variance between groups (s_u below 1e-6, or a log likelihood gain under 1e-9) it is
    base's fit. edge(extra, ll0, b0): the result to return instead when the extra parameters end at the edge of their
    range, or None. LR test against base: chibar2(01). quad_gap: how far the log likelihood moves at the fit with 2 nq
    points: about 0 (1e-7 or less) unless small groups have a large spread between them (groups of 5, s_u near 5: 5e-4,
    where Stata's answer and this one differ by that order too, both off the integral). Returns {b, se, z, p, b0,
    extra, sd_u, ll, ll0, lr, p_lr, n_groups, sizes, nq, quad_gap}. ValueError for fewer than 2 groups, X's first
    column not the constant, a rank-deficient X, a fit with no proper maximum (the Hessian not negative definite: groups
    all 0 or all 1 with a very large spread, or separation within groups) or quad_gap above 0.01 (nq points do not hold
    the integral)."""
    y = np.asarray(y, dtype=np.float64)
    X = np.asarray(X, dtype=np.float64)
    p = X.shape[1]
    off = np.zeros(len(y)) if off is None else np.asarray(off, dtype=np.float64)
    labels, g = np.unique(np.asarray(groups), return_inverse=True)
    G = len(labels)
    if G < 2:
        raise ValueError("one group: a random intercept needs at least two")
    if not (X[:, 0] == 1).all():
        raise ValueError("X's first column must be the constant")
    if not full_rank(X):   # judged on unit-length columns, as OLS's
        raise ValueError("the variables are collinear")
    o = np.argsort(g, kind="stable")                   # _aghq sums by group over sorted rows
    y, X, off, g = y[o], X[o], off[o], g[o]
    m, sd = X[:, 1:].mean(axis=0), X[:, 1:].std(axis=0)
    Z = np.column_stack([X[:, 0], (X[:, 1:] - m) / sd])
    C = np.eye(p)                                      # b on X's units = C b on Z's
    C[0, 1:], C[1:, 1:] = -m / sd, np.diag(1 / sd)
    t0, ll0, V0, fam, bounds = base(Z, y, off)
    f = _aghq(fam, bounds, Z, off, g, G, nq, len(t0) - p)
    best = min((minimize(lambda t: tuple(-v for v in f(t)), np.r_[t0, ls], jac=True, method="BFGS",
                         options={"gtol": 1e-9, "maxiter": 1000}) for ls in (np.log(0.3), 0.0)), key=lambda r: r.fun)
    th, lv = best.x, -best.fun
    b0 = (C @ t0[:p]).tolist()
    if edge is not None and (r := edge(th[p:-1], ll0, b0)) is not None:
        return r
    if th[-1] < np.log(1e-6) or lv - ll0 < 1e-9:
        th, V, su, lv = np.r_[t0, -np.inf], V0, 0.0, ll0
    else:
        k = len(th)
        hs = 1e-5 * np.maximum(1, np.abs(th))
        H = np.array([(f(th + hs[i] * np.eye(k)[i])[1] - f(th - hs[i] * np.eye(k)[i])[1]) / (2 * hs[i]) for i in range(k)])
        H = (H + H.T) / 2
        if not np.linalg.eigvalsh(H).max() < 0:        # also nan; inv(-H) would give nan or negative variances
            raise ValueError("the fit has no proper maximum: a parameter is not identified on these data (groups all 0 or "
                             "all 1 with a very large spread between them, or separation within groups)")
        V, su = np.linalg.inv(-H)[:p, :p], float(np.exp(th[-1]))
    gap = 0.0 if su == 0 else abs(_aghq(fam, bounds, Z, off, g, G, 2 * nq, len(t0) - p)(th)[0] - lv)
    if gap > 0.01:
        raise ValueError(f"{nq} quadrature points do not hold the integral here (with {2 * nq} the log likelihood moves by "
                         f"{gap:.2g}): a very large spread between small groups")
    b, V = C @ th[:p], C @ V @ C.T
    se = np.sqrt(np.diag(V))
    z = b / se
    sizes = np.bincount(g, minlength=G)
    lr = max(2 * (lv - ll0), 0.0)
    return {"b": b.tolist(), "se": se.tolist(), "z": z.tolist(), "p": (2 * norm.sf(np.abs(z))).tolist(),
            "b0": b0, "extra": th[p:-1].tolist(), "sd_u": su, "ll": lv, "ll0": ll0, "lr": lr,
            "p_lr": float(0.5 * chi2.sf(lr, 1)) if lr > 0 else 1.0, "n_groups": G,
            "sizes": [int(sizes.min()), float(sizes.mean()), int(sizes.max())], "nq": nq, "quad_gap": gap}


def fit_menbreg(y, X, groups, off=None, nq: int = 30) -> dict:
    """Negative binomial (NB2) counts with a random intercept by group, by maximum likelihood with nq adapted
    quadrature points (30: the integral to rounding), as Stata's menbreg y x, exposure() || group:, intpoints(30);
    _fit_aghq from nbreg's fit (anora.stats.negbin). Returns {b, se, z, p, b_nb, alpha, sd_u, ll, ll_nb, lr, p_lr,
    n_groups, sizes, nq}. When alpha runs to 0 with the random intercept in (counts Poisson within groups, spread only
    between them) the fit is fit_mepoisson's, alpha 0, as Stata's menbreg ends there (ln alpha about -15); the
    likelihood is flat in ln alpha there and r = 1 / alpha cancels terms of 1e8. ValueError as _fit_aghq's, or counts
    with no overdispersion at all (nbreg's alpha runs to 0: the Poisson random intercept is the fit)."""
    from anora.stats.negbin import _ll_scores, fit_nb2

    def base(Z, y, off):                              # the fit without groups (nbreg), _fit_aghq's start
        nb = fit_nb2(Z, y, _poisson(Z, y, off)[0], off)
        t = np.r_[nb["b"], np.log(nb["alpha"])]
        return t, nb["ll"], np.linalg.inv(-_ll_scores(t, Z, y, off, hessian=True)[2])[:-1, :-1], *_nb_fam(y)
    def edge(ex, ll0, b0):                            # alpha ran to 0: no overdispersion, so mepoisson's fit
        if ex[0] >= np.log(1e-6):
            return None
        rp = fit_mepoisson(y, X, groups, off, nq)
        lr = max(2 * (rp["ll"] - ll0), 0.0)
        return {**{k: rp[k] for k in ("b", "se", "z", "p", "sd_u", "ll", "n_groups", "sizes", "nq")}, "quad_gap": None, "b0": b0,
                "ll0": ll0, "extra": [-np.inf], "lr": lr, "p_lr": float(0.5 * chi2.sf(lr, 1)) if lr > 0 else 1.0}
    r = _fit_aghq(y, X, groups, off, nq, base, edge)
    b0, ll0, ex = r.pop("b0"), r.pop("ll0"), r.pop("extra")
    return {**r, "b_nb": b0, "ll_nb": ll0, "alpha": float(np.exp(ex[0]))}


def fit_melogit(y, X, groups, nq: int = 30) -> dict:
    """A 0/1 outcome with a random intercept by group, logit P(y_gi = 1) = x_gi b + u_g, u_g ~ N(0, s_u²), by maximum
    likelihood with nq adapted quadrature points (30: the integral to 1e-7 or better, unless small groups have a large
    spread between them: see quad_gap), as Stata's melogit y x || group:, intpoints(30); _fit_aghq from logit's fit
    (anora.stats.logit). icc: s_u² / (s_u² + pi² / 3), the share between groups on the latent scale (Stata's estat icc). Returns {b, se, z, p, b_logit, sd_u, icc, ll, ll_logit, lr, p_lr,
    n_groups, sizes, nq, quad_gap}. ValueError as _fit_aghq's or fit_logit's (an outcome not 0/1 or never varying, separation)."""
    from anora.stats.logit import fit_logit

    def base(Z, y, off):                              # the fit without groups (logit), _fit_aghq's start
        r0 = fit_logit(Z, y, robust=False)
        return np.asarray(r0["b"]), r0["ll"], np.asarray(r0["V"]), *_logit_fam(y)
    r = _fit_aghq(y, X, groups, None, nq, base)
    b0, ll0 = r.pop("b0"), r.pop("ll0")
    del r["extra"]
    return {**r, "b_logit": b0, "ll_logit": ll0, "icc": r["sd_u"] ** 2 / (r["sd_u"] ** 2 + np.pi ** 2 / 3)}
