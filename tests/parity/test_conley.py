"""Task C: Conley standard errors against runSpec.terms[*].seK, from the recorded fit and cjData.

score, C and fac are built as viewer_index.html lines 4219-4223 build them: the score is the
residual for OLS and y - fitted for Poisson; fac is n/(n-k) for OLS and n/(n-1) for Poisson; C is
the recorded centroid of each unit in the fit.
"""
import math

import goldens
import pytest

from anora.spatial.conley import KM, conley, mm

CUTS = [50, 100, 200, 500]


def _cuts_for(u):
    return [c for c in CUTS if c <= 200] if u == "hex" else CUTS


def _case(name):
    return pytest.param(name, marks=pytest.mark.slow) if "_hex_" in name else name


SPECS = [_case(n) for n in goldens.spec_names(include_refused=False)]


def test_constants_match_meta():
    m = goldens.load("meta.json")
    assert m["CUTS"] == CUTS
    assert goldens.close(KM, m["KM"], rel=0, abs_=0)


@pytest.mark.parametrize("name", SPECS)
def test_conley_sek(name):
    s = goldens.load(f"specs/{name}.json.gz")
    u = s["spec"]["unit"]
    d, F = s["cjData"], s["fit"]
    pois = s["spec"]["model"] == "poisson"
    n, k = d["n"], d["k"]
    centroids = goldens.load(f"geometry/{u}.json.gz")["centroids"]
    C = [centroids[i] for i in d["idx"]]
    sc = [t - f for t, f in zip(d["y"], F["fitted"])] if pois else F["resid"]
    fac = n / (n - 1) if pois else n / (n - k)
    cuts = _cuts_for(u)
    assert s["runSpec"]["cuts"] == cuts
    VK = conley(F["XtXi"], d["X"], sc, C, n, cuts, fac)
    assert len(VK) == len(cuts)
    for j, t in enumerate(s["runSpec"]["terms"]):
        got = [math.sqrt(V[j][j]) if V else None for V in VK]
        goldens.assert_close(got, t["seK"], path=f"{name}.terms[{j}].seK")


def test_mm():
    assert mm([[1.0, 2.0], [3.0, 4.0]], [[5.0, 6.0], [7.0, 8.0]]) == [[19.0, 22.0], [43.0, 50.0]]


def test_non_positive_variance_is_none():
    # Two units at the same place with opposite scores: K = 1, the meat is exactly 0, and a
    # variance that is not > 0 is returned as None at every cutoff.
    C = [[70.0, 30.0], [70.0, 30.0]]
    assert conley([[1.0]], [[1.0, 1.0]], [1.0, -1.0], C, 2, [50, 100], 1.0) == [None, None]
    # 10 km apart, same scores: K = 0.8 at 50 km, 0.9 at 100 km; V = (1 + 1 + 2K) * fac.
    C = [[70.0, 30.0], [70.0, 30.0 + 10 / KM]]
    out = conley([[1.0]], [[1.0, 1.0]], [1.0, 1.0], C, 2, [50, 100], 2.0)
    goldens.assert_close([V[0][0] for V in out], [(2 + 2 * 0.8) * 2, (2 + 2 * 0.9) * 2])
