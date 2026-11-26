"""anora.stats.design against the viewer's recorded design matrices (specs/*.cjData)."""
import goldens
import numpy as np
import pytest
from pk import pk_context

from anora.stats.design import (
    cj_data,
    cluster_of,
    codes,
    composite_of,
    ensure_composite,
    fmt,
    good_parts,
    group_ok,
    term_name,
    tf_fn,
)

INDEX = goldens.load("specs/index.json")
EXACT = ("n", "k", "nMiss", "nBad", "nFe", "nFeG", "nZeroFe")


def _valid_params():
    out = []
    for row in INDEX:
        if row["refused"]:
            continue
        marks = [pytest.mark.slow] if row["unit"] == "hex" else []
        out.append(pytest.param(row["name"], marks=marks, id=row["name"]))
    return out


def test_refused_are_exactly_the_invalid_ones():
    for row in INDEX:
        if row["unit"] == "hex" and not row["refused"]:
            continue  # loaded by the slow tests
        g = goldens.load(f"specs/{row['name']}.json.gz")
        assert (g["validSpec"] is None) == (row["refused"] is None), row["name"]


def _ints(a):
    return None if a is None else [int(t) for t in a]


@pytest.mark.parametrize("name", _valid_params())
def test_cj_data(name):
    g = goldens.load(f"specs/{name}.json.gz")
    assert g["validSpec"] is None
    spec, want = g["spec"], g["cjData"]
    got = cj_data(pk_context(), spec, spec["unit"])
    if "error" in want:
        assert got == {"error": want["error"]}
        return
    assert "error" not in got, got.get("error")
    assert set(got) == set(want) - {"ids"}
    for key in EXACT:
        assert got[key] == want[key], f"{key}: {got[key]!r} != {want[key]!r}"
    assert _ints(got["idx"]) == want["idx"]
    assert _ints(got["cl"]) == want["cl"]
    assert got["distinct"] == want["distinct"]
    assert [pk_context().tables[spec["unit"]].ids[i] for i in got["idx"]] == want["ids"]
    for key in ("y", "off"):
        if want[key] is None:
            assert got[key] is None
        else:
            assert isinstance(got[key], np.ndarray) and got[key].dtype == np.float64
            goldens.assert_close(got[key].tolist(), want[key], path=key)
    assert len(got["X"]) == len(want["X"]) == want["k"]
    for j, (a, w) in enumerate(zip(got["X"], want["X"])):
        assert isinstance(a, np.ndarray) and a.dtype == np.float64 and len(a) == want["n"]
        goldens.assert_close(a.tolist(), w, path=f"X[{j}]")


def test_composite_registered_and_written():
    ctx = pk_context()
    ensure_composite(ctx, ["literacy", "rwi_popw"], "district")
    v = ctx.variables["composite"]
    assert v.group == "Derived" and v.units == ["tehsil", "district"] and v.good is None
    assert v.label == (
        "Composite of 2 (rank average: Literacy, 10+ (%) (2023); Relative Wealth Index (Meta) (2021))"
    )
    col = ctx.tables["district"].columns["composite"]
    assert len(col) == len(ctx.tables["district"])
    # Not written at a unit where a part is missing, and not leaking into another context.
    ensure_composite(ctx, ["literacy", "rwi_popw"], "hex")
    assert "composite" not in ctx.tables["hex"].columns
    assert "composite" not in pk_context().tables["district"].columns


def test_composite_of_direction():
    ctx = pk_context()
    good = next(k for k, v in ctx.variables.items() if v.good is True)
    bad = next(k for k, v in ctx.variables.items() if v.good is False)
    vals = {good: [1, 2, 3, None], bad: [1, 2, 3, 4]}
    # good ranks 0, .5, 1; bad turned round: 1, .5, 0; the average is 50 everywhere.
    assert composite_of(ctx, [good, bad], vals) == [50.0, 50.0, 50.0, None]


def test_good_parts():
    ctx = pk_context()
    assert good_parts(ctx, ["literacy", "rwi_popw"])
    assert not good_parts(ctx, ["literacy"])
    assert not good_parts(ctx, ["literacy", "literacy"])
    assert not good_parts(ctx, ["literacy", "n_site"])  # n_site has no direction
    assert not good_parts(ctx, ["literacy", "no_such_key"])
    assert not good_parts(ctx, "literacy")


def test_term_name_and_tf():
    ctx = pk_context()
    lab = ctx.label("literacy")
    assert term_name(ctx, "literacy", "none") == lab
    assert term_name(ctx, "literacy", "log1p") == f"log(1 + {lab})"
    assert term_name(ctx, "literacy", "z") == f"z({lab})"
    assert term_name(ctx, "literacy", "log1p_z") == f"z(log(1 + {lab}))"
    assert term_name(ctx, "literacy", "asinh") == lab
    assert term_name(ctx, "unknown_key", "z") == "z(unknown_key)"
    assert tf_fn("log1p_z") is np.log1p and tf_fn("asinh") is np.arcsinh
    assert tf_fn("none") is None and tf_fn("z") is None


def test_groups_and_codes():
    ctx = pk_context()
    assert group_ok(ctx, None, "hex") and group_ok(ctx, "", "hex", True)
    assert group_ok(ctx, "district", "hex") and not group_ok(ctx, "district", "hex", True)
    assert group_ok(ctx, "province", "district", True) and not group_ok(ctx, "district", "district")
    assert not group_ok(ctx, "__proto__", "hex")
    assert cluster_of("cl_district") == "district" and cluster_of("hc1") is None and cluster_of(None) is None
    c = codes(["b", "a", "c", "a"])
    assert c["g"].tolist() == [1, 0, 2, 0] and c["G"] == 3 and c["levels"] == ["a", "b", "c"]


@pytest.mark.parametrize(
    "v, want",
    [
        (None, "—"),
        (float("nan"), "—"),
        (-1.04, "-1.04"),
        (0, "0.00"),
        (-0.0, "0.00"),
        (-0.001, "-0.00"),
        (1.005, "1.00"),  # the double is 1.00499999999999989...
        (0.125, "0.13"),  # exactly half: away from zero
        (-0.125, "-0.13"),
        (12.25, "12.3"),
        (150.5, "151"),
        (-150.5, "-151"),
        (12345.5, "12,346"),
        (-12345.5, "-12,345"),  # Math.round takes halves up
        (999999.4, "999,999"),
        (2.5e6, "2.50 M"),
        (-1234567, "-1.23 M"),
    ],
)
def test_fmt(v, want):
    assert fmt(v) == want
