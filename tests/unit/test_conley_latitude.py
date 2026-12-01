"""Conley's spatial buckets must find every pair within the cutoff at any latitude, not only near
30° (where the Pakistan viewer's constant cos(30°) was safe): compared with a brute-force sum over
all pairs, with the same distance and Bartlett kernel."""
import math

import numpy as np
import pytest

from anora.spatial.conley import KM, conley


def brute(X, u, C, cuts, km=KM):
    n, k = len(u), len(X)
    G = np.array([[X[q][i] * u[i] for q in range(k)] for i in range(n)])
    lon = np.array([c[0] for c in C])
    lat = np.array([c[1] for c in C])
    dy = (lat[:, None] - lat[None, :]) * km
    dx = (lon[:, None] - lon[None, :]) * km * np.cos((lat[:, None] + lat[None, :]) * math.pi / 360)
    d = np.sqrt(dx * dx + dy * dy)
    out = []
    for c in cuts:
        W = np.where(d < c, 1 - d / c, 0.0)
        out.append(G.T @ W @ G)
    return out


@pytest.mark.parametrize("lat0", [30.0, 45.0, 60.0, 70.0, -55.0])
def test_conley_finds_every_pair_within_the_cutoff(lat0):
    rng = np.random.default_rng(7)
    n = 400
    C = [[20.0 + 12.0 * rng.random(), lat0 + 3.0 * rng.random()] for _ in range(n)]
    x = rng.normal(size=n)
    X = [np.ones(n), x]
    u = rng.normal(size=n)
    cuts = [100.0, 250.0]
    eye = [[1.0, 0.0], [0.0, 1.0]]
    got = conley(eye, X, u, C, n, cuts, 1.0)
    for V, M in zip(got, brute(X, u, C, cuts), strict=True):
        assert V is not None
        np.testing.assert_allclose(np.array(V), M, rtol=1e-9, atol=1e-9 * np.abs(M).max())
