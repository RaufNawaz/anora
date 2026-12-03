"""The exact distribution of Moran's I of OLS residuals (Tiefelsdorf and Boots 1995; Tiefelsdorf 2000), as
spdep's lm.morantest.exact: the normal approximation of lm.morantest (anora.spatial.moran) is poor in small
samples, while this p is exact under normal errors.

With U = (W + W') / 2 (W row-standardised; u'Wu = u'Uu) and M = I - X(X'X)^-1 X', I = u'Uu / u'u, and
P(I > i) = P(eps' M (U - i I) M eps > 0), a quadratic form in normal variables whose weights are gamma_k - i, gamma
the eigenvalues of M U M less the k that M zeroes. Imhof's (1961) integral gives that probability; spdep turns it
into a standard deviate, sd = qnorm(1/2 - integral / pi), and a normal p from sd (two-sided here, as the app's
lm.morantest). Dense: M U M's eigenvalues are O(n^3), so it is for samples up to ML_MAX."""

from __future__ import annotations

import numpy as np
from scipy.integrate import quad
from scipy.stats import norm

ZERO = 1e-7                                            # spdep's zero.tol: an eigenvalue this small is one M zeroed


def moran_exact(u, X, nb: list[list[int]]) -> dict:
    """u: the OLS residuals (n), X: n x k (full column rank), nb[i]: unit i's neighbours (positions). Returns {I, sd,
    p}: I as lm.morantest.exact's estimate (u'Wu / u'u: unlike lm.morantest's, not scaled by n / S0 when a unit
    has no neighbour), its exact standard deviate and two-sided p. ValueError over ML_MAX units or with no neighbours."""
    from anora.spatial.ml import ML_MAX, _dense
    u = np.asarray(u, dtype=np.float64)
    X = np.asarray(X, dtype=np.float64)
    n, k = X.shape
    if n > ML_MAX:
        raise ValueError(f"{n:,} units: the exact Moran test here is for at most {ML_MAX:,} (it needs n x n eigenvalues)")
    if not any(nb):
        raise ValueError("no unit in the sample has a neighbour, so there is no Moran's I")
    W = _dense(nb, n)
    U = (W + W.T) / 2
    i = float(u @ U @ u) / float(u @ u)
    Q, _ = np.linalg.qr(X)
    MU = U - Q @ (Q.T @ U)                             # M U
    MUM = MU - (MU @ Q) @ Q.T
    ev = np.sort(np.linalg.eigvalsh((MUM + MUM.T) / 2))[::-1]
    z = np.flatnonzero(np.abs(ev) < ZERO)
    if len(z) == 0:
        raise ValueError("M U M has no zero eigenvalue, so the design is not what the test assumes")
    g = np.delete(ev, np.arange(z[0], min(z[0] + k, n))) - i   # spdep drops k eigenvalues from the first near 0

    def imhof(x):
        """Imhof's integrand at x > 0 for weights g."""
        return np.sin(0.5 * np.sum(np.arctan(g * x))) / (x * np.prod((1 + (g * x) ** 2) ** 0.25))

    II = quad(imhof, 0, np.inf, limit=500, epsabs=1e-12, epsrel=1e-10)[0]
    sd = float(norm.ppf(0.5 - II / np.pi))
    return {"I": i, "sd": sd, "p": float(2 * norm.sf(abs(sd)))}
