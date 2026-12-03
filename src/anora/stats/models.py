"""OLS and Poisson fits, ported from the Shrines viewer (viewer_index.html 3365-3511).

X is a list of columns (column 0 the intercept), y one value per unit. The fits return the
JavaScript's keys; `fitted` and `resid` are float64 arrays, as the JavaScript's Float64Array.
Sums over units are taken left to right (see `linalg._seqsum`).
"""
import math

import numpy as np

from anora.stats.linalg import _seqsum, cluster_sandwich, lsq, sandwich


def _div(a, b) -> float:
    """a / b as JavaScript divides: a zero denominator gives +-Infinity or NaN, never an error (a
    refit can leave one cluster or no residual degrees of freedom; the viewer reads that as no p)."""
    with np.errstate(divide="ignore", invalid="ignore"):
        return float(np.float64(a) / np.float64(b))


def _f64(c) -> np.ndarray:
    """A float64 copy of a column."""
    return np.array(c, dtype=np.float64)


def _lin(X, beta, start, n):
    """start[i] + sum_j X[j][i] beta[j], the sum over j taken in order for every unit."""
    s = start.copy()
    for j, b in enumerate(beta):
        s = s + X[j][:n] * b
    return s


def fit_ols(X, y, n, cl=None):
    """OLS by QR. With cl (each unit's cluster code) Vr is clustered with Stata's regress factor
    G/(G-1) (n-1)/(n-k), and t-tests take G-1 degrees of freedom (dfP), as Stata's do."""
    k = len(X)
    L = lsq(X, y, n)
    if "error" in L:
        return L
    Xc = [np.asarray(c, dtype=np.float64) for c in X]     # read only: no copy
    yv = _f64(y)[:n]
    fit = _lin(Xc, L["beta"], np.zeros(n), n)
    e = yv - fit
    sse = _seqsum(e * e)
    my = _seqsum(yv)
    my /= n
    dev = yv - my
    tss = _seqsum(dev * dev)
    s2 = _div(sse, n - k)
    C = cluster_sandwich(L["XtXi"], Xc, e, cl, n) if cl is not None else None
    with np.errstate(divide="ignore", invalid="ignore"):     # JavaScript's division: 1 cluster gives Infinity
        if C is not None:
            G = C["G"]
            Vr = (np.array(C["V"]) * G / np.float64(G - 1) * _div(n - 1, n - k)).tolist()
        else:
            Vr = (np.array(sandwich(L["XtXi"], Xc, e * e, n)) * n / np.float64(n - k)).tolist()   # HC1: HC0 times n/(n-k), Stata's regress, robust
    return {
        "beta": L["beta"],
        "Vc": (np.array(L["XtXi"]) * s2).tolist(),                # classical: s^2 (X'X)^-1
        "Vr": Vr,
        "G": C["G"] if C is not None else None,
        "dfP": C["G"] - 1 if C is not None else n - k,
        "fitted": fit,
        "resid": e,
        "r2": 1 - _div(sse, tss),
        "adj": 1 - _div(_div(sse, n - k), _div(tss, n - 1)),
        "df": n - k,
        "kappa": L["kappa"],
        "XtXi": L["XtXi"],
    }


def log_fact(y):
    """log(y!) as the sum of log(j) for j = 2..y."""
    s = 0.0
    j = 2
    while j <= y:
        s += math.log(j)
        j += 1
    return s


def fit_poisson(X, y, off, n, cl=None):
    """Poisson with a log link by iteratively reweighted least squares, each step a weighted QR solve.

    Converged when the deviance changes by less than 1e-12 relative. With cl, Vr is clustered with
    the factor G/(G-1), Stata's poisson vce(cluster); otherwise robust, HC0 times n/(n-1).
    """
    k = len(X)
    Xc = [_f64(c)[:n] for c in X]
    yv = _f64(y)[:n]
    o = _f64(off)[:n] if off is not None else np.zeros(n)
    mu = yv + 0.5  # the usual GLM start: y + 0.5 keeps log(mu) finite where y = 0
    eta = np.log(mu)
    L = None
    dev = math.inf
    conv = False
    pos = yv > 0
    ysafe = np.where(pos, yv, 1.0)

    def dev_of(m):
        """Poisson deviance 2 sum[y log(y/mu) - (y - mu)], with y log(y/mu) = 0 where y = 0."""
        with np.errstate(divide="ignore", invalid="ignore"):
            t = np.where(pos, yv * np.log(ysafe / m), 0.0) - (yv - m)
        return 2 * _seqsum(t)

    it = 0
    for it in range(1, 101):
        # IRLS step: weights W = mu, working response z = eta - offset + (y - mu)/mu, both scaled by sqrt(W).
        sw = np.sqrt(mu)
        Xw = [c * sw for c in Xc]
        z = (eta - o + (yv - mu) / mu) * sw
        L = lsq(Xw, z, n)
        if "error" in L:
            return L
        eta = _lin(Xc, L["beta"], o, n)
        if np.any(eta > 700):  # exp(709.8) overflows float64; stop before mu becomes inf
            return {"error": "diverged"}
        mu = np.exp(eta)
        d = dev_of(mu)
        # The relative-change rule of R's glm.fit, |d - d_old| / (|d| + 0.1), at a tighter 1e-12.
        if abs(d - dev) / (abs(d) + 0.1) < 1e-12:
            dev = d
            conv = True
            break
        dev = d
    if not conv:
        return {"error": "diverged"}
    # The bread, (X'WX)^-1, at the final fitted means.
    swf = np.sqrt(mu)
    B = lsq([c * swf for c in Xc], np.zeros(n), n)
    if "error" in B:
        return B
    r = yv - mu
    u2 = r * r
    C = cluster_sandwich(B["XtXi"], Xc, r, cl, n) if cl is not None else None
    if C is not None:
        G = C["G"]
        Vr = [[_div(x * G, G - 1) for x in row] for row in C["V"]]
    else:
        Vr = [[_div(x * n, n - 1) for x in row] for row in sandwich(B["XtXi"], Xc, u2, n)]
    # The null model's means: the intercept-only fit with the offset, mu0_i = exp(o_i) sum(y) / sum(exp(o)).
    sy = _seqsum(yv)
    eo = np.exp(o)
    se = _seqsum(eo)
    cache: dict = {}  # log(y!) memoised by y, since counts repeat
    lf = np.empty(n)
    for i, t in enumerate(yv.tolist()):
        v = cache.get(t)
        if v is None:
            v = cache[t] = log_fact(t)
        lf[i] = v
    m0 = (eo * sy) / se
    with np.errstate(divide="ignore", invalid="ignore"):
        ll = _seqsum(yv * np.log(mu) - mu - lf)
        ll0 = _seqsum(np.where(pos, yv * np.log(m0), 0.0) - m0 - lf)
    pr = (yv - mu) / np.sqrt(mu)  # Pearson residuals; their sum of squares / (n - k) is the dispersion
    chi = _seqsum(pr * pr)
    return {
        "beta": L["beta"],
        "Vc": B["XtXi"],
        "Vr": Vr,
        "G": C["G"] if C is not None else None,
        "fitted": mu,
        "resid": pr,
        "ll": ll,
        "ll0": ll0,
        "pseudo": 1 - ll / ll0,
        "disp": _div(chi, n - k),
        "dev": dev,
        "iter": it,
        "kappa": B["kappa"],
        "XtXi": B["XtXi"],
    }
