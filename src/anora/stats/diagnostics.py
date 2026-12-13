"""Specification checks of an OLS fit, as Stata's estat vif, hettest and ovtest and R's car/lmtest report them.

With X the design (the intercept first), e the OLS residuals and n the units:
    VIF          1 / (1 - R²_j), R²_j from x_j on every other column of X           one per named column
    Breusch-Pagan (Koenker's studentised form) n R² of e² on the named columns     chi2(number named)
    White        n R² of e² on the named columns, their squares and cross-products chi2(rank - 1)
                 (White 1980, Stata's estat imtest, white; collinear terms such as a dummy's square dropped)
    Jarque-Bera  n/6 (S² + (K - 3)² / 4), S and K the residuals' skewness, kurtosis chi2(2)
    RESET        F for adding ŷ², ŷ³, ŷ⁴ to X (Ramsey 1969, as Stata's ovtest)  F(3, n - rank - 3)
    Q-Q          the standardised residuals e_i / (s sqrt(1 - h_i)), sorted, against the normal quantiles of
                 R's ppoints (R's plot.lm, second panel); at most QQ_MAX points, evenly spaced in rank
The checks describe the fit; a small p says the model's assumptions look strained here, not what to change.
"""
from __future__ import annotations

import math

import numpy as np
from scipy.stats import chi2, f, norm

from anora.stats.mle import lstsq, norms
from anora.stats.mle import rank as rank_of  # on unit-length columns (raw ones undercount GDP in dollars)


def _resid(X, v):
    """The residuals of v regressed on X."""
    return v - X @ lstsq(X, v)


def _r2(X, v) -> float:
    """The R² of v regressed on X; 0 when v is constant."""
    vc = v - v.mean()
    tss = float(vc @ vc)
    if tss == 0.0:
        return 0.0
    r = _resid(X, v)
    return 1.0 - float(r @ r) / tss


QQ_MAX = 1000


def qq_points(X, e) -> dict:
    """{theory, resid}: the sorted standardised residuals (rstandard: e_i / (s sqrt(1 - h_i)), s² = RSS / (n - rank))
    against the normal quantiles of ppoints(n), units with leverage 1 left out; at most QQ_MAX, evenly spaced."""
    U, sv, _ = np.linalg.svd(X / norms(X), full_matrices=False)   # leverage does not change with the units
    keep = sv > sv.max() * max(X.shape) * np.finfo(float).eps
    h = (U[:, keep] ** 2).sum(axis=1)
    n = len(e)
    s = math.sqrt(float(e @ e) / (n - int(keep.sum())))
    ok = h < 1 - 1e-10
    r = np.sort(e[ok] / (s * np.sqrt(1 - h[ok])))
    m = len(r)
    a = 3 / 8 if m <= 10 else 1 / 2
    q = norm.ppf((np.arange(1, m + 1) - a) / (m + 1 - 2 * a))
    pick = np.unique(np.linspace(0, m - 1, min(m, QQ_MAX)).round().astype(int))
    return {"theory": q[pick].tolist(), "resid": r[pick].tolist(), "n": m}


def ic(ll: float, k: int, n: int) -> dict:
    """Stata's estat ic: the log likelihood, AIC = -2 ll + 2 k and BIC = -2 ll + k ln n, k the coefficients."""
    return {"ll": ll, "k": k, "n": n, "aic": -2 * ll + 2 * k, "bic": -2 * ll + k * math.log(n)}


def condition_number(X) -> float | None:
    """Belsley, Kuh and Welsch's (1980) condition number of X (the intercept and the named columns): each column
    scaled to unit length, not centred, the largest singular value over the smallest (Stata's collin, R's
    perturb::colldiag). Above about 30 flags near-collinearity. None for a column of zeros or an exact collinearity."""
    X = np.asarray(X, dtype=np.float64)
    norms = np.sqrt((X * X).sum(axis=0))
    if (norms == 0).any():
        return None
    s = np.linalg.svd(X / norms, compute_uv=False)
    return float(s[0] / s[-1]) if s[-1] > 1e-12 * s[0] else None


def white(X, e, named: int) -> dict | None:
    """White's general test: n R² of e² on the intercept, the named columns, their squares and cross-products,
    chi2 with (rank of those columns - 1) df. None when that design has no fewer columns than units."""
    V = X[:, 1: named + 1]
    Z = np.column_stack([X[:, :1], V, *[V[:, i] * V[:, j] for i in range(named) for j in range(i, named)]])
    rank = rank_of(Z)
    if rank >= len(e) or rank < 2:
        return None
    stat = len(e) * _r2(Z, e * e)
    return {"stat": stat, "df": rank - 1, "p": float(chi2.sf(stat, rank - 1))}


def diagnostics(y, X, named: int) -> dict:
    """y: n values; X: n x k, column 0 the intercept, columns 1..named the variables to report (the rest, such as
    fixed-effect dummies, only conditioned on). Returns {vif: [float | None], bp, jb, reset: {stat, df, p}};
    a VIF is None when its column is an exact combination of the others. ValueError for an exact fit."""
    y = np.asarray(y, dtype=np.float64)
    X = np.asarray(X, dtype=np.float64)
    n = len(y)
    e = _resid(X, y)
    rss = float(e @ e)
    yc = y - y.mean()
    if rss <= 1e-20 * float(yc @ yc):
        raise ValueError("the fit is exact (every residual is zero), so the checks are undefined")
    vif = []
    for j in range(1, named + 1):
        r2 = _r2(np.delete(X, j, axis=1), X[:, j])
        vif.append(None if r2 >= 1 - 1e-12 else 1.0 / (1.0 - r2))
    bp = n * _r2(X[:, : named + 1], e * e)
    m = e - e.mean()
    s2 = float(m @ m) / n
    skew = float((m**3).mean()) / s2**1.5
    kurt = float((m**4).mean()) / s2**2
    jb = n / 6.0 * (skew**2 + (kurt - 3.0) ** 2 / 4.0)
    fit = y - e
    sd = fit.std()
    ll = -n / 2 * (math.log(2 * math.pi) + math.log(rss / n) + 1)
    out = {"vif": vif, "bp": {"stat": bp, "df": named, "p": float(chi2.sf(bp, named))},
           "white": white(X, e, named),
           "jb": {"stat": jb, "df": 2, "p": float(chi2.sf(jb, 2))}, "reset": None,
           "qq": qq_points(X, e) if n > rank_of(X) else None,
           "ic": ic(ll, rank_of(X), n), "cond": condition_number(X[:, : named + 1])}
    if sd > 0:
        z = (fit - fit.mean()) / sd                     # same span as ŷ powers with the intercept; better scaled
        Xu = np.column_stack([X, z**2, z**3, z**4])
        rank = rank_of(Xu)
        q = rank - rank_of(X)
        eu = _resid(Xu, y)
        rss_u = float(eu @ eu)
        if q > 0 and n > rank and rss_u > 0:
            F = (rss - rss_u) / q / (rss_u / (n - rank))
            out["reset"] = {"stat": F, "df": [q, n - rank], "p": float(f.sf(F, q, n - rank))}
    return out


def dispersion(y, mu, k: int) -> dict:
    """Checks of a Poisson fit's variance (y the counts, mu the fitted means, k the coefficients), as Stata's
    estat gof and R's AER::dispersiontest report them:
        Pearson     sum (y - mu)² / mu, chi2(n - k); its ratio to n - k is about 1 when the variance is the mean
        deviance    2 sum (y log(y / mu) - (y - mu)), chi2(n - k)
        Cameron and Trivedi (1990), with aux = ((y - mu)² - y) / mu:
            NB1  dispersion 1 + mean(aux), z = sqrt(n) mean(aux) / sd(aux)           (Var = (1 + a) mu)
            NB2  alpha from aux on mu without a constant, z its t-statistic          (Var = mu + alpha mu²)
        each p one-sided (overdispersion), against the normal.
        zeros       the counts of zero against the fit's predicted number, sum exp(-mu) (R's
                    performance::check_zeroinflation); many more observed than predicted may point to zero inflation
    Overdispersion leaves Poisson's coefficients consistent but makes classical standard errors too small."""
    from scipy.stats import norm
    y = np.asarray(y, dtype=np.float64)
    mu = np.asarray(mu, dtype=np.float64)
    n = len(y)
    df = n - k
    pearson = float(((y - mu) ** 2 / mu).sum())
    with np.errstate(divide="ignore", invalid="ignore"):
        ylog = np.where(y > 0, y * np.log(y / mu), 0.0)
    dev = float(2 * (ylog - (y - mu)).sum())
    aux = ((y - mu) ** 2 - y) / mu
    sd = float(aux.std(ddof=1)) if n > 1 else 0.0
    z1 = math.sqrt(n) * float(aux.mean()) / sd if sd > 0 else None
    a2 = float(aux @ mu / (mu @ mu))
    r = aux - a2 * mu
    s2 = float(r @ r) / (n - 1) if n > 1 else 0.0
    z2 = a2 / math.sqrt(s2 / float(mu @ mu)) if s2 > 0 else None
    up = (lambda z: None if z is None else float(norm.sf(z)))
    from scipy.special import gammaln
    ll = float((y * np.log(mu) - mu - gammaln(y + 1)).sum())
    return {"n": n, "df": df, "ic": ic(ll, k, n),
            "zeros": {"observed": int((y == 0).sum()), "predicted": float(np.exp(-mu).sum())},
            "pearson": {"stat": pearson, "df": df, "ratio": pearson / df if df > 0 else None,
                        "p": float(chi2.sf(pearson, df)) if df > 0 else None},
            "deviance": {"stat": dev, "df": df, "ratio": dev / df if df > 0 else None,
                         "p": float(chi2.sf(dev, df)) if df > 0 else None},
            "nb1": {"dispersion": 1 + float(aux.mean()), "z": z1, "p": up(z1)},
            "nb2": {"alpha": a2, "z": z2, "p": up(z2)}}
