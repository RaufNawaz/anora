"""Least squares and sandwich variances, ported from the Shrines viewer (viewer_index.html 3225-3364).

Least squares by Householder QR, never by inverting X'X. Columns are first scaled to unit length, so
the condition number measures collinearity rather than units of measurement.

A matrix of regressors is a list of columns (float64 arrays, one entry per unit). Small k-by-k
matrices are lists of lists of Python floats, as in the JavaScript.

Every sum over units is taken left to right, as the JavaScript loop takes it: `_seqsum` uses
`numpy.add.accumulate`, which adds sequentially (unlike `numpy.sum`, which adds pairwise), so the
port is vectorised without changing the order of the additions.

Above EXACT_K columns (fixed effects by hundreds of groups, beyond any viewer golden) the viewer's loops
over k x k matrices took minutes; there least squares is LAPACK's QR and the k x k sums are numpy's: the
same arithmetic in another order of additions (tests/unit/test_linalg_wide.py holds the two to 1e-9).
"""
import math

import numpy as np

EXACT_K = 200


def _seqsum(v) -> float:
    """Left-to-right sum starting from 0, as `let s = 0; for (...) s += v[i]`."""
    if len(v) == 0:
        return 0.0
    return float(np.add.accumulate(v)[-1])


def _view(c) -> np.ndarray:
    """c as float64 without a copy when it already is (for reading only; _f64 copies, for writing)."""
    return np.asarray(c, dtype=np.float64)


def _f64(c) -> np.ndarray:
    """A float64 copy, so the caller's column is never modified in place."""
    return np.array(c, dtype=np.float64)


def _max(vals):
    """Math.max(...vals): NaN if any is NaN, -Infinity when empty."""
    out = -math.inf
    for x in vals:
        if math.isnan(x):
            return math.nan
        out = max(out, x)
    return out


def _min(vals):
    """Math.min(...vals): NaN if any is NaN, Infinity when empty."""
    out = math.inf
    for x in vals:
        if math.isnan(x):
            return math.nan
        out = min(out, x)
    return out


def _reflect(h, j, x):
    """Apply the Householder reflection h = (v, v'v) to x[j:] in place: x -= 2 v (v'x) / (v'v)."""
    if h is None:
        return
    v, vv = h
    m = len(v)
    d = _seqsum(v * x[j : j + m])
    f = (2 * d) / vv
    x[j : j + m] -= f * v


def qr_factor(cols, n):
    """Householder QR of the column-scaled matrix. Returns {"R", "sc", "k", "qty"}."""
    k = len(cols)
    if k > EXACT_K:
        return _qr_lapack(cols, n)
    A = [_f64(c) for c in cols]
    sc = [0.0] * k
    H = []
    for j in range(k):
        a = A[j][:n]
        s = _seqsum(a * a)
        r = math.sqrt(s) if s >= 0 else math.nan
        # A zero or NaN column keeps scale 1, so the zero pivot is caught later rather than divided by.
        sc[j] = r if (r and not math.isnan(r)) else 1.0
        A[j][:n] /= sc[j]
    for j in range(k):
        a = A[j]
        t = a[j:n]
        nrm = math.sqrt(_seqsum(t * t))
        h = None
        if nrm > 0:
            v = a[j:].copy()
            # v = a - alpha e1 with alpha of the opposite sign to a[j], which avoids cancellation.
            v[0] -= -nrm if a[j] > 0 else nrm
            vv = _seqsum(v * v)
            if vv > 0:
                h = (v, vv)
        H.append(h)
        for l in range(j, k):
            _reflect(h, j, A[l])
    # R[j][l]: row j, column l, read off the upper triangle of the reflected columns A[l].
    R = [[float(A[l][j]) if l >= j else 0 for l in range(k)] for j in range(k)]

    def qty(y):
        """Q'y, by replaying the stored reflections on a copy of y."""
        x = _f64(y)
        for j, h in enumerate(H):
            _reflect(h, j, x)
        return x

    return {"R": R, "sc": sc, "k": k, "qty": qty}


def _qr_lapack(cols, n, y=None):
    """qr_factor by LAPACK (the viewer's sign convention; a row of R that differs in sign changes neither
    beta, (X'X)^-1, kappa nor |R_jj|). qty(y) is Q'y: the k entries lsq reads. Given y, the QR is of [X y]
    without forming Q (half the work): the top of y's column of R is Q'y, "qy"."""
    k = len(cols)
    A = np.array([_view(c)[:n] for c in cols], dtype=np.float64).reshape(k, n)
    sc = [0.0] * k
    for j in range(k):
        s = _seqsum(A[j] * A[j])
        r = math.sqrt(s) if s >= 0 else math.nan
        sc[j] = r if (r and not math.isnan(r)) else 1.0
        A[j] /= sc[j]
    if y is not None:
        B = np.empty((n, k + 1))
        B[:, :k], B[:, k] = A.T, _f64(y)[:n]
        R1 = np.linalg.qr(B, mode="r")
        return {"R": R1[:k, :k].tolist(), "sc": sc, "k": k, "qy": R1[:k, k]}
    Q, R = np.linalg.qr(A.T)
    return {"R": R.tolist(), "sc": sc, "k": k, "qty": lambda y: Q.T @ _f64(y)[:n]}


def upper_inv(R):
    """Inverse of an upper-triangular R by back substitution, row by row from the bottom."""
    k = len(R)
    if k > EXACT_K:
        Ra, X = np.array(R, dtype=np.float64), np.zeros((k, k))
        for i in range(k - 1, -1, -1):                         # back substitution, a row at a time
            X[i, i] = 1 / Ra[i, i]
            X[i, i + 1:] = -(Ra[i, i + 1:] @ X[i + 1:, i + 1:]) / Ra[i, i]
        return X.tolist()
    X = [[0.0] * k for _ in range(k)]
    for i in range(k - 1, -1, -1):
        X[i][i] = 1 / R[i][i]
        for j in range(i + 1, k):
            s = 0.0
            for m in range(i + 1, j + 1):
                s += R[i][m] * X[m][j]
            X[i][j] = -s / R[i][i]
    return X


def norm1(M):
    """The largest column sum of absolute values."""
    if len(M) > EXACT_K:
        return _max(np.abs(np.array(M, dtype=np.float64)).sum(axis=0).tolist())
    out = []
    for j in range(len(M[0])):
        s = 0.0
        for r in M:
            s += abs(r[j])
        out.append(s)
    return _max(out)


def mm(A, B):
    """Matrix product of two lists of rows."""
    if len(A) > EXACT_K or len(B) > EXACT_K:
        return (np.array(A, dtype=np.float64) @ np.array(B, dtype=np.float64)).tolist()
    out = []
    kb = len(B[0])
    for r in A:
        row = []
        for j in range(kb):
            s = 0.0
            for l, x in enumerate(r):
                s += x * B[l][j]
            row.append(s)
        out.append(row)
    return out


def lsq(cols, y, n):
    """beta, (X'X)^-1 and the 1-norm condition number of the column-scaled X.

    Refuses a rank-deficient or near-collinear design (kappa >= 1e12) and names the offending column.
    """
    F = _qr_lapack(cols, n, y) if len(cols) > EXACT_K else qr_factor(cols, n)
    k = F["k"]
    R = F["R"]
    d = [abs(R[j][j]) for j in range(k)]
    # Columns have unit length, so a pivot under 1e-10 means the column is (numerically) in the span of
    # those before it; `not (x > ...)` also catches NaN.
    bad = next((j for j, x in enumerate(d) if not (x > 1e-10)), -1)
    if bad >= 0:
        return {"error": "collinear", "col": bad}
    Ri = upper_inv(R)
    kappa = norm1(R) * norm1(Ri)
    # 1e12 leaves about 4 significant digits of float64 in the coefficients; past it they are noise.
    if not (kappa < 1e12):
        # The smallest pivot is the column most nearly a combination of the others.
        dm = _min(d)
        col = d.index(dm) if dm in d else -1
        return {"error": "collinear", "col": col, "kappa": kappa}
    if k > EXACT_K:
        qy, sc, Ra = F["qy"], np.array(F["sc"]), np.array(Ri)
        XtXi = (Ra @ Ra.T) / np.outer(sc, sc)
        XtXi = np.triu(XtXi) + np.triu(XtXi, 1).T              # exactly symmetric
        return {"beta": ((Ra @ qy) / sc).tolist(), "XtXi": XtXi.tolist(), "kappa": kappa}
    qy = [float(x) for x in F["qty"](y)]
    sc = F["sc"]
    beta = [0.0] * k
    XtXi = [[0.0] * k for _ in range(k)]
    # beta = R^-1 Q'y on the scaled columns, then divided by each column's scale to undo it.
    for j in range(k):
        s = 0.0
        for l in range(j, k):
            s += Ri[j][l] * qy[l]
        beta[j] = s / sc[j]
    # (X'X)^-1 = R^-1 R^-T, unscaled by sc[a] sc[b]; filled symmetrically from the upper triangle.
    for a in range(k):
        for b in range(a, k):
            s = 0.0
            for l in range(b, k):
                s += Ri[a][l] * Ri[b][l]
            XtXi[a][b] = XtXi[b][a] = s / (sc[a] * sc[b])
    return {"beta": beta, "XtXi": XtXi, "kappa": kappa}


def sandwich(B, X, u2, n):
    """B (sum_i u2_i x_i x_i') B: the sandwich, with B the bread."""
    k = len(X)
    u2 = _f64(u2)[:n]
    if k > EXACT_K:
        Xa = np.array([_view(c)[:n] for c in X])
        if bool((u2 >= 0).all()):
            Y = Xa * np.sqrt(u2)
            M = Y @ Y.T                                         # a @ a.T: numpy's symmetric product (syrk)
        else:
            M = (Xa * u2) @ Xa.T
        return mm(mm(B, np.triu(M) + np.triu(M, 1).T), B)
    cols = [_view(c)[:n] for c in X]
    M = [[0.0] * k for _ in range(k)]
    for a in range(k):
        ua = u2 * cols[a]
        for b in range(a, k):
            s = _seqsum(ua * cols[b])
            M[a][b] = M[b][a] = s
    return mm(mm(B, M), B)


def cluster_sandwich(B, X, score, cl, n):
    """B (sum_g s_g s_g') B, s_g = sum over the units of cluster g of score_i x_i (Liang-Zeger).

    Before any small-sample factor. Clusters are taken in order of first appearance, as the
    JavaScript Map iterates; G counts the clusters present.
    """
    k = len(X)
    score = _f64(score)[:n]
    if k > EXACT_K:
        Xa = np.array([_view(c)[:n] for c in X])
        _, g = np.unique(np.asarray(cl[:n]), return_inverse=True)
        S = np.zeros((int(g.max()) + 1 if n else 0, k))
        np.add.at(S, g, (Xa * score).T)                         # s_g = sum of score_i x_i over the cluster
        M = S.T @ S
        return {"V": mm(mm(B, np.triu(M) + np.triu(M, 1).T), B), "G": len(S)}
    cols = [_view(c)[:n] for c in X]
    codes = list(cl[:n]) if not isinstance(cl, np.ndarray) else cl[:n].tolist()
    # A dict keeps insertion order, as the JavaScript Map does: clusters in order of first appearance.
    members: dict = {}
    for i, c in enumerate(codes):
        members.setdefault(c, []).append(i)
    S = []
    for idx in members.values():
        ix = np.asarray(idx, dtype=np.intp)
        sg = score[ix]
        S.append([_seqsum(sg * cols[a][ix]) for a in range(k)])
    M = [[0.0] * k for _ in range(k)]
    for s in S:
        for a in range(k):
            for b in range(a, k):
                M[a][b] += s[a] * s[b]
    for a in range(k):
        for b in range(a):
            M[a][b] = M[b][a]
    return {"V": mm(mm(B, M), B), "G": len(S)}


def inv_small(M):
    """Gauss-Jordan inverse with partial pivoting; None when a pivot is zero."""
    k = len(M)
    # Augmented [M | I]; after elimination the right half is M^-1.
    A = [[float(x) for x in r] + [1.0 if i == j else 0.0 for j in range(k)] for i, r in enumerate(M)]
    for c in range(k):
        p = c
        for r in range(c + 1, k):
            if abs(A[r][c]) > abs(A[p][c]):
                p = r
        A[c], A[p] = A[p], A[c]
        d = A[c][c]
        if not d or math.isnan(d):
            return None
        for j in range(2 * k):
            A[c][j] /= d
        for r in range(k):
            if r != c:
                f = A[r][c]
                for j in range(2 * k):
                    A[r][j] -= f * A[c][j]
    return [r[k:] for r in A]
