"""anora.stats.corr against the viewer's recorded outputs (primitives.json, specs/*.runSpec.corr)."""
import goldens
import pytest

from anora.stats.corr import corr_perm, pct_ranks, rank_of, ranks, spearman

P = goldens.load("primitives.json")
INDEX = goldens.load("specs/index.json")


def test_ranks():
    got = ranks(P["ranks"]["input"])
    assert got == P["ranks"]["output"]


def test_pct_ranks():
    goldens.assert_close(pct_ranks(P["pctRanks"]["input"]), P["pctRanks"]["output"])


def test_pct_ranks_missing_and_single():
    assert pct_ranks([None, 2.0, float("nan")]) == [None, 0.5, None]
    assert pct_ranks([1, None, 3, 2]) == [0.0, None, 1.0, 0.5]


def test_spearman():
    s = P["spearman"]
    goldens.assert_close(spearman(s["x"], s["y"]), s["output"])


def test_rank_of():
    # 3 among [3, 1, 4]: one above, one below; percentile round(100 * (1 + 1/2) / 3) = 50.
    assert rank_of([3, 1, 4, None], 0) == {"rank": 2, "n": 3, "pct": 50}
    assert rank_of([3, 1, 4, None], 3) is None
    # Ties: 2 among [2, 2, 1, 5]: above 1, below 1, tied 2 -> round(100 * (1 + 1) / 4) = 50.
    assert rank_of([2, 2, 1, 5], 0) == {"rank": 2, "n": 4, "pct": 50}
    # Math.round rounds halves up: round(100 * 0.5 / 4) = round(12.5) = 13.
    assert rank_of([1, 2, 3, 4], 0) == {"rank": 4, "n": 4, "pct": 13}


def _corr_params():
    out = []
    for row in INDEX:
        if row["refused"] or row["error"]:
            continue
        marks = [pytest.mark.slow] if row["unit"] == "hex" else []
        out.append(pytest.param(row["name"], marks=marks, id=row["name"]))
    return out


@pytest.mark.parametrize("name", _corr_params())
def test_corr_perm(name):
    g = goldens.load(f"specs/{name}.json.gz")
    spec, d = g["spec"], g["cjData"]
    nt = len(spec["x"]) + len(spec["c"])
    got = corr_perm(d["y"], d["X"][1:1 + nt], spec["perms"], spec["seed"])
    want = g["runSpec"]["corr"]
    assert len(got) == len(want) == nt
    for j, (a, w) in enumerate(zip(got, want)):
        goldens.assert_close(a["r"], w["r"], path=f"corr[{j}].r")
        goldens.assert_close(a["rho"], w["rho"], path=f"corr[{j}].rho")
        # Permutation p-values are counts: they must be equal, not close.
        assert a["pr"] == w["pr"], f"corr[{j}].pr: {a['pr']!r} != {w['pr']!r}"
        assert a["ps"] == w["ps"], f"corr[{j}].ps: {a['ps']!r} != {w['ps']!r}"
        assert set(a) == {"r", "pr", "rho", "ps"}
