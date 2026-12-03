"""Spatial regression models fitted by GMM, as PySAL spreg fits them.

The spatial lag model y = rho W y + X b + e by spatial two-stage least squares (Kelejian and Prucha 1998), as
PySAL spreg's GM_Lag fits it with its defaults: W row-standardised (an isolate keeps a zero row), W y instrumented
by W X (the regressors' lags, the constant left out), the standard errors homoskedastic (sigma² = e'e / n) or
White's (HC0, spreg's robust="white"), z-tests. With |rho| < 1, b / (1 - rho) is the average change in y per unit
of x once the feedback through neighbours is counted (spreg's "simple" total, LeSage and Pace 2009). The Spatial
Durbin model is this on [X, W x]: spreg's slx_lags=1 gives the same fit (its instruments W² x span the same space).

The spatial error model y = X b + u, u = lambda W u + e, as spreg's GM_Error: lambda from Kelejian and Prucha's
(1999) three moments of the OLS residuals (minimised here to the end, spreg stops its L-BFGS-B earlier, so they
agree to about 1e-6 where spreg's search reaches the minimum; in small samples it can stop short, often at
±0.99, and anora's lambda has the lower objective), then OLS on the filtered y - lambda W y and X - lambda W X, sigma² = e'e / n. lambda gets
no standard error (spreg reports none either).
"""
from __future__ import annotations

import numpy as np
import scipy.sparse as _sp
from scipy.linalg import block_diag
from scipy.optimize import minimize_scalar
from scipy.stats import chi2, norm

from anora.spatial.lmtests import _check_fit, _lag, _row_std


def _full_rank(A, m: int) -> bool:
    """Whether the cross-product A (Zh'Zh) has rank m once scaled to a unit diagonal: blind to the variables' units
    (a population in the 1e7s fits) while still refusing a nearly collinear design, whose inverse would be noise."""
    dz = np.sqrt(np.diag(A))
    return bool((dz > 0).all()) and np.linalg.matrix_rank(A / np.outer(dz, dz)) >= m


def gm_lag(y, X, nb: list[list[int]], robust: bool = False, coords=None, cuts=()) -> dict:
    """y: n; X: n x k (the constant first); nb[i]: positions of unit i's neighbours. Returns {b (k), rho, V
    ((k + 1) x (k + 1), b then rho), z, p, sig2, ak, p_ak, V_hac}; with coords ([lon, lat] per unit) and cuts (km),
    V_hac holds the HAC covariance at each cutoff (None where a variance is not > 0). ValueError when no unit has a neighbour or W y is not identified
    (its instruments add nothing to X)."""
    y = np.asarray(y, dtype=np.float64)
    X = np.asarray(X, dtype=np.float64)
    n, k = X.shape
    if not any(nb):
        raise ValueError("no unit in the sample has a neighbour, so there is no spatial lag")
    _check_fit(y, X)
    W = _row_std(nb, n)
    Wy = _lag(W, y)
    WX = np.column_stack([_lag(W, X[:, j]) for j in range(1, k)]) if k > 1 else np.empty((n, 0))
    H = np.column_stack([X, WX])
    Z = np.column_stack([X, Wy])
    if np.linalg.matrix_rank(H) <= np.linalg.matrix_rank(X):
        raise ValueError("the neighbours' averages of the regressors add nothing to them, so W y is not identified")
    Zh = H @ np.linalg.lstsq(H, Z, rcond=None)[0]           # Z projected on the instruments
    A = Zh.T @ Zh
    if not _full_rank(A, k + 1):
        raise ValueError("the instrumented regressors are collinear")
    Ai = np.linalg.inv(A)
    d = Ai @ Zh.T @ y
    e = y - Z @ d
    sig2 = float(e @ e) / n
    V = Ai @ ((Zh * (e * e)[:, None]).T @ Zh) @ Ai if robust else sig2 * Ai
    se = np.sqrt(np.maximum(np.diag(V), 0))
    with np.errstate(divide="ignore", invalid="ignore"):
        z = np.where(se > 0, d / se, np.nan)
    # Anselin and Kelejian's (1997) test of spatial dependence left in the residuals (spreg's ak_test)
    r_, c_, w_ = W
    s0 = float(w_.sum())
    t = float(w_ @ w_) + float(_sp.csr_matrix((w_, (r_, c_)), shape=(n, n)).multiply(
        _sp.csr_matrix((w_, (c_, r_)), shape=(n, n))).sum())          # tr((W' + W) W)
    we = _lag(W, e)
    ee = float(e @ e)
    if ee == 0 or s0 == 0:                             # a perfect fit: nothing left to test
        return {"b": d[:k].tolist(), "rho": float(d[k]), "V": V.tolist(), "z": z.tolist(),
                "p": [float(2 * norm.sf(abs(v))) if np.isfinite(v) else None for v in z], "sig2": sig2,
                "ak": None, "p_ak": None}
    mi = n * float(e @ we) / (s0 * ee)
    etwz = np.bincount(c_, weights=w_ * e[r_], minlength=n) @ Z      # e' W Z = (W' e)' Z
    phi2 = (t + 4 / sig2 * float(etwz @ Ai @ etwz)) / ((s0 / n) ** 2 * n)
    ak = n * mi * mi / phi2
    hac = []
    if coords is not None and cuts:                    # Kelejian and Prucha's HAC (spreg's robust="hac"), Bartlett
        from anora.spatial.conley import conley  # kernel on the Conley distances, no small-sample factor
        hac = conley(Ai.tolist(), [Zh[:, j] for j in range(k + 1)], e, coords, n, list(cuts), 1.0)
    return {"b": d[:k].tolist(), "rho": float(d[k]), "V": V.tolist(), "z": z.tolist(),
            "p": [float(2 * norm.sf(abs(v))) if np.isfinite(v) else None for v in z], "sig2": sig2,
            "ak": ak, "p_ak": float(chi2.sf(ak, 1)), "V_hac": hac}


LAMBDA_BOUND = 0.99                                    # spreg's bounds on lambda


def _gm_lambda(W, u) -> float:
    """lambda of an error process in residuals u by Kelejian and Prucha's (1999) three moments (spreg's
    _momentsGM_Error and optim_moments), unweighted; searched to the end within +-LAMBDA_BOUND (a grid, then a
    bounded search), where spreg's L-BFGS-B agrees to about 1e-7."""
    n = len(u)
    wu = _lag(W, u)
    wwu = _lag(W, wu)
    w = W[2]                                           # tr(W'W): the sum of squared weights
    trWtW = float(w @ w)
    G = np.array([[2 * u @ wu, -wu @ wu, n], [2 * wu @ wwu, -wwu @ wwu, trWtW],
                  [u @ wwu + wu @ wu, -wu @ wwu, 0.0]]) / n
    g = np.array([u @ u, wu @ wu, u @ wu]) / n

    def ssr(lam):                                      # sigma² enters linearly: its best value, kept at 0 or more
        """The moment conditions' sum of squared residuals at lam, sigma² at its best value."""
        a = g - G[:, 0] * lam - G[:, 1] * lam * lam
        s2 = max(float(G[:, 2] @ a) / float(G[:, 2] @ G[:, 2]), 0.0)
        res = a - G[:, 2] * s2
        return float(res @ res)

    grid = np.linspace(-LAMBDA_BOUND, LAMBDA_BOUND, 199)   # quartic in lambda: start from the best grid point
    i = int(np.argmin([ssr(v) for v in grid]))
    lo, hi = grid[max(i - 1, 0)], grid[min(i + 1, len(grid) - 1)]
    return float(minimize_scalar(ssr, bounds=(lo, hi), method="bounded", options={"xatol": 1e-13}).x)


def gm_sac(y, X, nb: list[list[int]], robust: bool = False) -> dict:
    """The SAC model (a spatial lag and a spatial error process together) by GMM, as spreg's GM_Combo with its
    defaults (Kelejian and Prucha 1998): 2SLS of y on X and W y with instruments X and W X; lambda from those
    residuals' moments (_gm_lambda); 2SLS again on y, X and W y filtered by lambda (I - lambda W), same instruments.
    Returns {b (k), rho, lam, V ((k + 1) x (k + 1), b then rho; spreg gives lambda no standard error), z, p, sig2,
    at_bound}. robust: as spreg's GM_Combo_Het instead (_sac_het), V (k + 2) x (k + 2) with lambda last and no
    sig2. ValueError as gm_lag's."""
    y = np.asarray(y, dtype=np.float64)
    X = np.asarray(X, dtype=np.float64)
    n, k = X.shape
    if not any(nb):
        raise ValueError("no unit in the sample has a neighbour, so there is no spatial lag")
    _check_fit(y, X)
    W = _row_std(nb, n)
    Wy = _lag(W, y)
    H = np.column_stack([X, *(_lag(W, X[:, j]) for j in range(1, k))])
    if np.linalg.matrix_rank(H) <= np.linalg.matrix_rank(X):
        raise ValueError("the neighbours' averages of the regressors add nothing to them, so W y is not identified")

    def tsls(yv, Z):
        """2SLS of yv on Z with instruments H: (coefficients, (Z'P Z)^-1), P the projection on H."""
        Zh = H @ np.linalg.lstsq(H, Z, rcond=None)[0]
        A = Zh.T @ Zh
        if not _full_rank(A, k + 1):
            raise ValueError("the instrumented regressors are collinear")
        Ai = np.linalg.inv(A)
        return Ai @ (Zh.T @ yv), Ai

    Z = np.column_stack([X, Wy])
    if robust:
        return _sac_het(y, Z, H, _sp.csr_matrix((W[2], (W[0], W[1])), shape=(n, n)), lambda v, M: tsls(v, M)[0])
    d, _ = tsls(y, Z)
    lam = _gm_lambda(W, y - Z @ d)
    f = lambda v: v - lam * _lag(W, v)                 # the filter I - lambda W, column by column
    Zs = np.column_stack([f(Z[:, j]) for j in range(k + 1)])
    ys = f(y)
    d, Ai = tsls(ys, Zs)
    es = ys - Zs @ d
    sig2 = float(es @ es) / n
    V = sig2 * Ai
    se = np.sqrt(np.maximum(np.diag(V), 0))
    with np.errstate(divide="ignore", invalid="ignore"):
        z = np.where(se > 0, d / se, np.nan)
    return {"b": d[:k].tolist(), "rho": float(d[k]), "lam": lam, "V": V.tolist(), "z": z.tolist(),
            "p": [float(2 * norm.sf(abs(v))) if np.isfinite(v) else None for v in z], "sig2": sig2,
            "at_bound": max(abs(float(d[k])), abs(lam)) >= LAMBDA_BOUND - 1e-6}


def gm_error(y, X, nb: list[list[int]], D=None) -> dict:
    """y: n; X: n x k (the constant first); nb[i]: positions of unit i's neighbours; D: n x R regime indicators to
    give every coefficient its own value by regime (gm_error_regimes), X filtered before it is split, as spreg.
    Returns {b (k, or R k), lam, V, z, p, sig2, at_bound}. ValueError when no unit has a neighbour or the filtered
    regressors are collinear."""
    y = np.asarray(y, dtype=np.float64)
    X = np.asarray(X, dtype=np.float64)
    XR = _by(X, D)
    n, k = XR.shape
    if not any(nb):
        raise ValueError("no unit in the sample has a neighbour, so there is no spatial error process")
    _check_fit(y, XR)
    W = _row_std(nb, n)
    lam = _gm_lambda(W, y - XR @ np.linalg.lstsq(XR, y, rcond=None)[0])
    xs = _by(X - lam * np.column_stack([_lag(W, X[:, j]) for j in range(X.shape[1])]), D)
    ys = y - lam * _lag(W, y)
    if np.linalg.matrix_rank(xs) < k:
        raise ValueError("the filtered regressors are collinear")
    xtxi = np.linalg.inv(xs.T @ xs)
    b = xtxi @ xs.T @ ys
    es = ys - xs @ b
    sig2 = float(es @ es) / n
    V = sig2 * xtxi
    se = np.sqrt(np.maximum(np.diag(V), 0))
    z = b / se
    return {"b": b.tolist(), "lam": lam, "V": V.tolist(), "z": z.tolist(),
            "p": [float(2 * norm.sf(abs(v))) for v in z], "sig2": sig2,
            "at_bound": abs(lam) >= LAMBDA_BOUND - 1e-6}


MORAN_PERMS = 999
MORAN_MAX_WORK = 20_000_000                            # n * permutations: past this, I without a p


def resid_moran(e, nb: list[list[int]], perms: int = MORAN_PERMS, seed: int = 1) -> dict:
    """Moran's I of a model's residuals e under row-standardised W (isolates contribute nothing), with a
    permutation pseudo p folded to the side I lies on, as esda's p_sim and GeoDa's: (1 + the smaller of #{I* >= I}
    and #{I* < I}) / (perms + 1); p is None
    when n times perms passes MORAN_MAX_WORK. The analytic moments for OLS residuals do not hold for these."""
    e = np.asarray(e, dtype=np.float64)
    n = len(e)
    W = _row_std(nb, n)
    s0 = sum(1 for a in nb if a)
    z = e - e.mean()
    zz = float(z @ z)
    if s0 == 0 or zz == 0:
        return {"I": None, "p": None, "perms": 0}
    i0 = n / s0 * float(z @ _lag(W, z)) / zz
    if n * perms > MORAN_MAX_WORK:
        return {"I": i0, "p": None, "perms": 0}
    r, c, w = W
    Ws = _sp.csr_matrix((w, (r, c)), shape=(n, n))
    rng = np.random.default_rng(seed)
    hits = 0
    for start in range(0, perms, 100):
        m = min(100, perms - start)
        Z = rng.permuted(np.tile(z, (m, 1)), axis=1).T          # n x m, each column a shuffle
        hits += int((n / s0 * (Z * (Ws @ Z)).sum(axis=0) / zz >= i0 - 1e-12 * abs(i0)).sum())
    return {"I": i0, "p": (1 + min(hits, perms - hits)) / (perms + 1), "perms": perms}


def mean_direct(nb: list[list[int]], rho: float) -> float | None:
    """tr((I - rho W)^-1) / n, the average own-unit multiplier of a lag model (LeSage and Pace 2009; spreg's "full"
    spat_impacts), with W row-standardised: the part of the average association b that sits at a unit's own
    outcome, the rest of the total (mean_total) running through its neighbours'. None when |rho| >= 1 or there are
    more than ML_MAX units (a dense n x n solve). For the Spatial Durbin model, tr((I - rho W)^-1 W) / n =
    (mean_direct - 1) / rho, which holds with isolates too."""
    from anora.spatial.ml import ML_MAX, _dense, _eigvals
    n = len(nb)
    if abs(rho) >= 1 or n > ML_MAX:
        return None
    links = {(i, int(j)) for i, a in enumerate(nb) for j in a}
    if all((j, i) in links for i, j in links):        # links both ways: W's eigenvalues (cached, real) give the trace
        ev = _eigvals(tuple(tuple(int(j) for j in a) for a in nb))
        return float(np.sum(1 / (1 - rho * ev)).real) / n
    return float(np.trace(np.linalg.inv(np.eye(n) - rho * _dense(nb, n)))) / n     # knn: eigvals of a non-symmetric W is slower


def mean_total(nb: list[list[int]], rho: float) -> tuple[float, float] | None:
    """(mean((I - rho W)^-1 1), mean((I - rho W)^-1 W 1)): the average totals per unit of b and of theta, by a
    sparse solve at any n. Without isolates both are 1 / (1 - rho), spreg's total; an isolate's zero row makes them
    smaller (spreg keeps 1 / (1 - rho) and so overstates the part through neighbours). None when |rho| >= 1."""
    from scipy.sparse.linalg import spsolve
    n = len(nb)
    if abs(rho) >= 1:
        return None
    r, c, w = _row_std(nb, n)
    W = _sp.csr_matrix((w, (r, c)), shape=(n, n))
    A = (_sp.identity(n, format="csc") - rho * W).tocsc()
    w1 = np.asarray(W.sum(axis=1)).ravel()
    s1, sw = spsolve(A, np.ones(n)), spsolve(A, w1)
    return float(s1.mean()), float(sw.mean())


def total_split(nb: list[list[int]], rho: float, b, V, theta=None) -> list[dict] | None:
    """Each term's average total in a lag model split into direct and indirect parts (LeSage and Pace 2009) with delta-method
    standard errors in (b, theta, rho), as Stata's estat impact: total = mean((I - rho W)^-1 (b 1 + theta W 1)),
    direct = tr((I - rho W)^-1 (b I + theta W)) / n, indirect = total - direct. b: the terms' coefficients;
    theta: their W x coefficients (a Spatial Durbin model) or None; V: the covariance of [b, theta, rho] in that
    order. Returns one {total, se_total, direct, se_direct, indirect, se_indirect} per term, direct and indirect
    None over ML_MAX units (a dense n x n inverse); None when |rho| >= 1."""
    from scipy.sparse.linalg import splu

    from anora.spatial.ml import ML_MAX, _dense, _eigvals
    n = len(nb)
    if abs(rho) >= 1:
        return None
    r, c, w = _row_std(nb, n)
    W = _sp.csr_matrix((w, (r, c)), shape=(n, n))
    lu = splu((_sp.identity(n, format="csc") - rho * W).tocsc())
    s = lu.solve(np.column_stack([np.ones(n), W @ np.ones(n)]))      # S 1 and S W 1, S = (I - rho W)^-1
    T, dT = s.mean(0), lu.solve(np.asarray(W @ s)).mean(0)          # their means and the means' derivatives (dS = S W S)
    D = dD = None                                      # tr(S) / n, tr(S W) / n and their derivatives in rho
    if n <= ML_MAX:
        links = {(i, int(j)) for i, a in enumerate(nb) for j in a}
        if all((j, i) in links for i, j in links):    # real eigenvalues ev: tr(S^a W^m) = sum ev^m / (1 - rho ev)^a
            ev = np.real(_eigvals(tuple(tuple(int(j) for j in a) for a in nb)))
            f = 1 / (1 - rho * ev)
            D, dD = np.array([f.mean(), (ev * f).mean()]), np.array([(ev * f * f).mean(), (ev * ev * f * f).mean()])
        else:
            Wd = _dense(nb, n)
            S = np.linalg.inv(np.eye(n) - rho * Wd)
            SW = S @ Wd
            D = np.array([np.trace(S), np.trace(SW)]) / n
            dD = np.array([np.sum(S * SW.T), np.sum(SW * SW.T)]) / n
    b = np.asarray(b, dtype=np.float64)
    nt = len(b)
    th = np.zeros(nt) if theta is None else np.asarray(theta, dtype=np.float64)
    V = np.asarray(V, dtype=np.float64)
    out = []
    for j in range(nt):
        ix = [j, nt + j, -1] if theta is not None else [j, -1]
        Vj = V[np.ix_(ix, ix)]
        row = {}
        for name, M, dM in (("total", T, dT), ("direct", D, dD), ("indirect", None if D is None else T - D, None if D is None else dT - dD)):
            if M is None:                              # over ML_MAX units: no trace
                row.update({name: None, "se_" + name: None})
                continue
            g = np.array([M[0], M[1], b[j] * dM[0] + th[j] * dM[1]])   # gradient of b M[0] + theta M[1] in (b, theta, rho)
            g = g if theta is not None else g[[0, 2]]
            row.update({name: float(b[j] * M[0] + th[j] * M[1]), "se_" + name: float(np.sqrt(max(g @ Vj @ g, 0.0)))})
        out.append(row)
    return out


def _het_parts(W, u):
    """Kelejian and Prucha's (2010) two moments of residuals u under sparse W: (G (2 x 2), g (2)), with
    A1 = W'W - diag(W'W) (spreg's get_A1_het and _moments2eqs)."""
    n = len(u)
    A1 = W.T @ W
    A1 = A1 - _sp.diags(A1.diagonal())
    wu = W @ u
    g = np.array([u @ (A1 @ u), u @ wu]) / n
    G = np.array([[u @ ((A1 + A1.T) @ wu), -wu @ (A1 @ wu)], [u @ ((W + W.T) @ wu), -wu @ (W @ wu)]]) / n
    return A1, G, g


def _het_psi(W, A1, e2):
    """spreg's get_vc_het: Psi from the squared filtered residuals e2, tr(A E B E) summed over the nonzeros."""
    n = len(e2)

    def tr(A, B):                                      # tr(A E B E) = sum_ij A_ij B_ji e_i e_j
        """The trace in the comment, summed over the nonzero entries of A times B transposed."""
        M = A.multiply(B.T).tocoo()
        return float((M.data * e2[M.row] * e2[M.col]).sum())
    a, s = 2 * A1, W + W.T
    return np.array([[tr(a, a), tr(a, s)], [tr(a, s), tr(s, s)]]) / (2 * n)


def _het_lambda(G, g, Pi=None) -> float:
    """lambda minimising (g - G [lam, lam²])' Pi (g - G [lam, lam²]) on spreg's bounds (grid, then bounded search)."""
    Pi = np.eye(2) if Pi is None else Pi

    def f(lam):
        """The objective at lam: the moment residuals weighted by Pi."""
        r = g - G @ np.array([lam, lam * lam])
        return float(r @ Pi @ r)
    grid = np.linspace(-LAMBDA_BOUND, LAMBDA_BOUND, 199)
    i = int(np.argmin([f(v) for v in grid]))
    lo, hi = grid[max(i - 1, 0)], grid[min(i + 1, len(grid) - 1)]
    return float(minimize_scalar(f, bounds=(lo, hi), method="bounded", options={"xatol": 1e-13}).x)


def gm_error_het(y, X, nb: list[list[int]], D=None) -> dict:
    """The spatial error model robust to heteroskedasticity of unknown form, as spreg's GM_Error_Het with its
    defaults (Arraiz, Drukker, Kelejian and Prucha 2010; one iteration, no step 1c): lambda from the OLS residuals'
    two moments, b by OLS on y and X filtered by it, lambda again from those residuals' moments weighted by the
    inverse of their heteroskedasticity-robust covariance, b's covariance a sandwich and lambda's from the moments
    (z-tests). Returns {b (k), lam, V ((k + 1) x (k + 1), b then lambda), z, p, at_bound}. lambda is searched to
    the end (a grid, then a bounded search); spreg's L-BFGS-B agrees to about 1e-7 but can stop short or at
    ±0.99 in small samples, where this lambda has the lower objective. D: as gm_error's (spreg's
    GM_Error_Het_Regimes: b from X filtered then split by regime, its covariance from X split then filtered)."""
    y = np.asarray(y, dtype=np.float64)
    X0 = np.asarray(X, dtype=np.float64)
    X = _by(X0, D)
    n, k = X.shape
    if not any(nb):
        raise ValueError("no unit in the sample has a neighbour, so there is no spatial error process")
    _check_fit(y, X)
    r, c, w = _row_std(nb, n)
    W = _sp.csr_matrix((w, (r, c)), shape=(n, n))
    u = y - X @ np.linalg.lstsq(X, y, rcond=None)[0]
    A1, G, g = _het_parts(W, u)
    lam1 = _het_lambda(G, g)
    Xs, ys = _by(X0 - lam1 * (W @ X0), D), y - lam1 * (W @ y)
    if np.linalg.matrix_rank(Xs) < k:
        raise ValueError("the filtered regressors are collinear")
    b = np.linalg.lstsq(Xs, ys, rcond=None)[0]
    u = y - X @ b
    _, G, g = _het_parts(W, u)
    psi = _het_psi(W, A1, (u - lam1 * (W @ u)) ** 2)
    lam = _het_lambda(G, g, np.linalg.inv(psi))
    e2 = (u - lam * (W @ u)) ** 2
    psi = _het_psi(W, A1, e2)
    Zs = X - lam * (W @ X)
    Zi = np.linalg.inv(Zs.T @ Zs)
    V = np.zeros((k + 1, k + 1))
    V[:k, :k] = Zi @ ((Zs * e2[:, None]).T @ Zs) @ Zi
    J = G @ np.array([1.0, 2 * lam])
    V[k, k] = 1 / float(J @ np.linalg.inv(psi) @ J) / n
    d = np.r_[b, lam]
    z = d / np.sqrt(np.maximum(np.diag(V), 1e-300))
    return {"b": b.tolist(), "lam": lam, "V": V.tolist(), "z": z.tolist(), "p": [float(2 * norm.sf(abs(v))) for v in z],
            "at_bound": abs(lam) >= LAMBDA_BOUND - 1e-6}


def gm_lag_regimes(y, X, nb: list[list[int]], regimes, robust: bool = False) -> dict:
    """The spatial lag model with every coefficient of X free to differ across regimes and one rho, by S2SLS as
    spreg's GM_Lag_Regimes with its defaults (constant_regi "many", cols2regi "all", regime_lag_sep False): W y
    instrumented by W X (X's lags over the whole W, the constant left out) interacted with each regime; the
    covariance homoskedastic (sigma² = e'e / n) or White's (robust); and Chow's tests that the coefficients do not
    differ (anora.stats.regimes.chow_wald). y: n; X: n x k (the constant first); regimes: n labels. Returns
    {labels, n_by, b (R x k), rho, se_rho, p_rho, joint, cols}. ValueError for fewer than 2 regimes, a regime with
    no more units than its 2k - 1 instruments, no unit with a neighbour, or W y not identified."""
    from anora.stats.regimes import chow_wald
    y = np.asarray(y, dtype=np.float64)
    X = np.asarray(X, dtype=np.float64)
    n, k = X.shape
    labels, n_by, D, XR = _regime_frame(X, regimes)
    R = len(labels)
    if (n_by <= 2 * k - 1).any():                      # as many instruments as units: W y would go uninstrumented there
        r = int(np.argmax(n_by <= 2 * k - 1))
        raise ValueError(f"regime {labels[r]} has {n_by[r]} units: too few for its {2 * k - 1} instruments")
    if not any(nb):
        raise ValueError("no unit in the sample has a neighbour, so there is no spatial lag")
    _check_fit(y, X)
    W = _row_std(nb, n)
    WX = np.column_stack([_lag(W, X[:, j]) for j in range(1, k)]) if k > 1 else np.empty((n, 0))
    H = np.column_stack([XR, _by(WX, D)])
    Z = np.column_stack([XR, _lag(W, y)])
    Zh = H @ np.linalg.lstsq(H, Z, rcond=None)[0]
    A = Zh.T @ Zh
    if not _full_rank(A, R * k + 1):
        raise ValueError("the neighbours' averages of the regressors add nothing to them, so W y is not identified")
    Ai = np.linalg.inv(A)
    d = Ai @ (Zh.T @ y)
    e = y - Z @ d
    V = Ai @ ((Zh * (e * e)[:, None]).T @ Zh) @ Ai if robust else float(e @ e) / n * Ai
    joint, cols = chow_wald(d, V, R, k)
    se = float(np.sqrt(max(V[-1, -1], 0.0)))
    return {"labels": labels.tolist(), "n_by": n_by.tolist(), "b": d[:-1].reshape(R, k).tolist(), "rho": float(d[-1]),
            "se_rho": se, "p_rho": float(2 * norm.sf(abs(d[-1] / se))) if se > 0 else None, "joint": joint, "cols": cols}


def _by(A, D):
    """A's columns interacted with each regime indicator (D: n x R), regime by regime; A itself when D is None."""
    return A if D is None else np.column_stack([A * D[:, [r]] for r in range(D.shape[1])])


def _regime_frame(X, regimes):
    """(labels, n_by, D, X by regime) for a model whose every coefficient differs across regimes. ValueError for
    fewer than 2 regimes, a regime with no more units than X has columns, or a variable constant within a regime."""
    k = X.shape[1]
    labels, g = np.unique(np.asarray(regimes), return_inverse=True)
    R = len(labels)
    if R < 2:
        raise ValueError("one regime: there is nothing to compare")
    n_by = np.bincount(g, minlength=R)
    if (n_by <= k).any():
        r = int(np.argmax(n_by <= k))
        raise ValueError(f"regime {labels[r]} has {n_by[r]} units: too few to fit its own {k} coefficients")
    D = np.eye(R)[g]                                   # n x R regime indicators
    XR = _by(X, D)
    if np.linalg.matrix_rank(XR) < R * k:
        raise ValueError("in a regime a variable does not vary, or is a combination of the others")
    return labels, n_by, D, XR


def gm_error_regimes(y, X, nb: list[list[int]], regimes, robust: bool = False) -> dict:
    """The spatial error model with every coefficient of X free to differ across regimes and one lambda, as spreg's
    GM_Error_Regimes (robust: GM_Error_Het_Regimes) with its defaults (regime_err_sep False): gm_error or
    gm_error_het on X by regime, with X filtered by lambda before it is split by regime, as spreg does. Chow's
    tests as gm_lag_regimes'. Returns {labels, n_by, b (R x k), lam, se_lam and p_lam (robust only), joint, cols};
    ValueError as gm_lag_regimes'."""
    from anora.stats.regimes import chow_wald
    X = np.asarray(X, dtype=np.float64)
    labels, n_by, D, _ = _regime_frame(X, regimes)
    R, k = len(labels), X.shape[1]
    r = (gm_error_het if robust else gm_error)(y, X, nb, D)
    b, V = np.asarray(r["b"]), np.asarray(r["V"])
    joint, cols = chow_wald(np.r_[b, r["lam"]] if robust else b, V, R, k)    # V: b's, then lambda's when robust
    out = {"labels": labels.tolist(), "n_by": n_by.tolist(), "b": b.reshape(R, k).tolist(), "lam": r["lam"],
           "at_bound": r["at_bound"], "joint": joint, "cols": cols}
    if robust:
        out["se_lam"] = float(np.sqrt(V[-1, -1]))
        out["p_lam"] = r["p"][-1]
    return out

RHO_CAP = 0.9                                          # GM_Combo_Het caps each 2SLS rho at +-0.9 (spreg, to keep step 2 identified)


def _sac_het(y, Z, H, W, tsls) -> dict:
    """gm_sac(robust=True): spreg's BaseGM_Endog_Error_Het with its defaults (Arraiz, Drukker, Kelejian and Prucha
    2010; one iteration, no step 1c) on Z = [X, W y], instruments H, sparse row-standardised W; tsls(v, M) the 2SLS
    coefficients of v on M. rho is capped at +-RHO_CAP after each 2SLS as spreg does (at_bound when the final one is);
    lambda's moments are weighted by the inverse of their robust covariance, which includes the 2SLS estimate's
    part (get_vc_het_tsls); V is Arraiz et al.'s joint covariance of b, rho and lambda (get_Omega_GS2SLS)."""
    n = len(y)
    # Everything below depends on H only through the space it spans, so an orthonormal basis of it gives the same
    # fit and keeps H'H invertible where a group's lag repeats its dummy (an island region: W d = d)
    U, sv, _ = np.linalg.svd(H, full_matrices=False)
    H = U[:, sv > 1e-10 * sv[0]]
    Hi = np.eye(H.shape[1])

    def cap(d):
        """The estimate with its last entry, rho, kept within +-RHO_CAP."""
        return np.r_[d[:-1], np.clip(d[-1], -RHO_CAP, RHO_CAP)]

    def psi(u, lam, Zs):
        """(Psi, a, P, e2): the moments' covariance with the 2SLS part, its a1 a2 (n x 2), P and the e^2 at lam."""
        HZ = H.T @ Zs
        P = n * (Hi @ HZ) @ np.linalg.inv(HZ.T @ Hi @ HZ)
        us = u - lam * (W @ u)
        alpha = -np.column_stack([2 * Zs.T @ (A1 @ us), Zs.T @ ((W + W.T) @ us)]) / n
        a = H @ (P @ alpha)
        e2 = us * us
        return _het_psi(W, A1, e2) + (a * e2[:, None]).T @ a / n, a, P, e2

    u = y - Z @ cap(tsls(y, Z))
    A1, G, g = _het_parts(W, u)
    lam = _het_lambda(G, g)
    d = cap(tsls(y - lam * (W @ y), Z - lam * (W @ Z)))
    u = y - Z @ d
    _, G, g = _het_parts(W, u)
    lam = _het_lambda(G, g, np.linalg.inv(psi(u, lam, Z - lam * (W @ Z))[0]))
    S, a, P, e2 = psi(u, lam, Z - lam * (W @ Z))
    dd, dl = H.T @ (H * e2[:, None]) / n, H.T @ (a * e2[:, None]) / n
    j = G @ np.array([1.0, 2 * lam])
    Si = np.linalg.inv(S)
    L = block_diag(P.T, (j @ Si / float(j @ Si @ j))[None, :])
    V = L @ np.block([[dd, dl], [dl.T, S]]) @ L.T / n
    est = np.r_[d, lam]
    z = est / np.sqrt(np.maximum(np.diag(V), 1e-300))
    return {"b": d[:-1].tolist(), "rho": float(d[-1]), "lam": lam, "V": V.tolist(), "z": z.tolist(),
            "p": [float(2 * norm.sf(abs(v))) for v in z],
            "at_bound": bool(abs(d[-1]) >= RHO_CAP or abs(lam) >= LAMBDA_BOUND - 1e-6)}   # the rho reported, capped or not


def common_factor(b, theta, rho: float, V) -> tuple[float, float]:
    """The common factor test of a Spatial Durbin model (Burridge 1981; spreg's cfh_test): a Wald test that
    theta = -rho b for every lagged variable, when the model is the spatial error model in disguise. b, theta: the
    lagged variables' coefficients and their W x's; V: their covariance with rho, ordered b, theta, rho.
    Returns (W, p), chi-squared with len(b) degrees of freedom."""
    b, theta = np.asarray(b, dtype=np.float64), np.asarray(theta, dtype=np.float64)
    m = len(b)
    g = rho * b + theta
    G = np.vstack([rho * np.eye(m), np.eye(m), b[None, :]])
    w = float(g @ np.linalg.inv(G.T @ np.asarray(V) @ G) @ g)
    return w, float(chi2.sf(w, m))
