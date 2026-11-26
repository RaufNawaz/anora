"""models.fit_ols and models.fit_poisson against the viewer's recorded fits (relative 1e-9; counts exact)."""
import goldens
import numpy as np
import pytest

from anora.stats import models

P = goldens.load("primitives.json")

# Integer-valued results that must agree exactly, not to a tolerance.
EXACT = ("G", "dfP", "df", "iter")


def _cols(X):
    return [np.asarray(c, dtype=np.float64) for c in X]


def check(got, want):
    assert "error" not in got, got
    for key in EXACT:
        if key in want:
            assert got[key] == want[key], f"{key}: {got[key]!r} != {want[key]!r}"
    assert set(want) <= set(got), set(want) - set(got)
    goldens.assert_close(got, want)


def test_fit_ols_primitive():
    p = P["fitOLS"]
    check(models.fit_ols(_cols(p["X"]), np.asarray(p["y"], float), len(p["y"])), p["output"])


def test_fit_ols_clustered_primitive():
    p = P["fitOLS_clustered"]
    got = models.fit_ols(_cols(p["X"]), np.asarray(p["y"], float), len(p["y"]), np.asarray(p["cl"]))
    check(got, p["output"])


def test_fit_poisson_primitive():
    p = P["fitPoisson"]
    check(models.fit_poisson(_cols(p["X"]), np.asarray(p["y"], float), None, len(p["y"])), p["output"])


def test_fit_poisson_offset_primitive():
    p = P["fitPoisson_offset"]
    got = models.fit_poisson(_cols(p["X"]), np.asarray(p["y"], float), np.asarray(p["off"], float), len(p["y"]))
    check(got, p["output"])


def test_log_fact():
    assert models.log_fact(0) == 0
    assert models.log_fact(1) == 0
    assert abs(models.log_fact(5) - np.log(120)) < 1e-12


def test_fit_ols_collinear_is_refused():
    X = [np.ones(5), np.arange(5.0), 2 * np.arange(5.0)]
    got = models.fit_ols(X, np.arange(5.0), 5)
    assert got["error"] == "collinear"


def _specs():
    out = []
    for row in goldens.load("specs/index.json"):
        if row["refused"] or row["error"]:
            continue
        marks = [pytest.mark.slow] if row["unit"] == "hex" else []
        out.append(pytest.param(row["name"], marks=marks, id=row["name"]))
    return out


@pytest.mark.parametrize("name", _specs())
def test_fit_on_recorded_specification(name):
    g = goldens.load(f"specs/{name}.json.gz")
    d, want = g["cjData"], g["fit"]
    X, y, n = _cols(d["X"]), np.asarray(d["y"], dtype=np.float64), d["n"]
    cl = None if d["cl"] is None else np.asarray(d["cl"])
    if g["spec"]["model"] == "poisson":
        off = None if d["off"] is None else np.asarray(d["off"], dtype=np.float64)
        got = models.fit_poisson(X, y, off, n, cl)
    else:
        got = models.fit_ols(X, y, n, cl)
    check(got, want)
