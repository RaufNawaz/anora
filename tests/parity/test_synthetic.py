"""The synthetic goldens (docs/PLAN_1_0.md A14; tests/parity/synthetic/README.md): Anora's engine on the sample
(`anora demo`, made up, CC0 1.0) against what the Shrines viewer's own JavaScript computed on the same tables
(tools/goldens/sample_page.py, specs_sample.cjs, make_goldens.cjs). No golden here was recorded from Anora's output.

Every number is judged by test_run's rules (test_run._judge, the rules of tests/parity/TOLERANCES.json; this file
writes no tolerance of its own): estimates to a relative 1e-9; counts, flags and text exactly; permutation and
placebo p-values exactly; values from the t, normal, F and chi-squared distributions to 1e-6. The curve's p, lo and hi
are judged as test_curve judges them, by the same distribution rule.

The sample is built here (anora.sample.build, a fixed seed, no network) and read two ways:
- as test_project_context reads Pakistan, with the viewer's two choices: contiguity by a shared vertex, and
  k-nearest-neighbour distances with longitude scaled by cos 30 degrees;
- as the app reads a project (project_context_for: the frame's contiguity, the sample's mean latitude).
Excluded, as in test_project_context: fragility's Lahore row (null in the viewer: no unit is Lahore), which Anora's
generic "drop" row replaces. The differences found are named where they are expected to fail (strict, so a change
that removes one is seen); docs/findings/synthetic_goldens_2026-12.md lists them.

    python tests/parity/test_synthetic.py --write     # rewrites synthetic/GOLDEN.sha256: a parity change
"""
from __future__ import annotations

import contextlib
import copy
import gzip
import hashlib
import io
import json
import math
import sys
from functools import cache
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
GOLDEN = HERE / "synthetic" / "golden"
MANIFEST = HERE / "synthetic" / "GOLDEN.sha256"
VIEWER_HEADER = "the Shrines and Welfare viewer"     # generated code's first line: who wrote it, not a statistic
# The page fills these from its (empty) places table; Anora has no places filter (valid_spec refuses one).
PAGE_ONLY = {"n_pf", "pf_per_million", "pf_per_1000km2"}


def _decode(v):
    if isinstance(v, str):
        return {"NaN": float("nan"), "Infinity": float("inf"), "-Infinity": float("-inf")}.get(v, v)
    if isinstance(v, list):
        return [_decode(x) for x in v]
    if isinstance(v, dict):
        return {k: _decode(x) for k, x in v.items()}
    return v


@cache
def load(name: str):
    with (gzip.open if name.endswith(".gz") else open)(GOLDEN / name, "rt", encoding="utf-8") as f:
        return _decode(json.load(f))


def golden_hashes() -> dict[str, str]:
    out = {}
    for f in sorted(p for p in GOLDEN.rglob("*") if p.is_file()):
        b = f.read_bytes()
        if f.suffix != ".gz":
            b = b.replace(b"\r\n", b"\n")
        out[f.relative_to(GOLDEN).as_posix()] = hashlib.sha256(b).hexdigest()
    return out


def _judge(*a, **k):
    # test_run's rules, imported where they are used
    from test_run import _judge as judge
    return judge(*a, **k)


INDEX = load("specs/index.json")
ALL = [r["name"] for r in INDEX]
RUN = [r["name"] for r in INDEX if r["refused"] is None and r["error"] is None]
ENTRIES = [n for n in ALL if load(f"specs/{n}.json.gz").get("entry") is not None]
# The differences found (docs/findings/synthetic_goldens_2026-12.md).
FE_AT_HEX = "the viewer refuses district fixed effects at hexagons (its FE_AT); Anora allows fixed effects at every " \
            "level above the unit"
KNN_LAT = "the viewer scales longitude by cos 30 degrees for k-nearest neighbours; a project scales by its mean latitude"


def _known(name, reasons):
    return pytest.param(name, marks=pytest.mark.xfail(reason=reasons[name], strict=True)) if name in reasons else name


# ---- the goldens are present, unchanged, and hold no restricted data ------------------------------------------------
def test_present():
    m = load("meta.json")
    assert m["n"] == {"hex": 1152, "tehsil": 0, "district": 48, "province": 4}
    assert len(ALL) == 20 and len(RUN) == 14
    for n in ALL:
        assert load(f"specs/{n}.json.gz")["name"] == n
    for u, n in m["n"].items():
        assert len(load(f"tables/{u}.json.gz")["ids"]) == n


def test_goldens_unchanged():
    rows = (x.split("  ", 1) for x in MANIFEST.read_text(encoding="utf-8").splitlines() if x.strip())
    want = {name: h for h, name in rows}
    got = golden_hashes()
    assert got.keys() == want.keys(), f"golden files added or removed: {sorted(got.keys() ^ want.keys())}"
    assert not (changed := sorted(k for k in got if got[k] != want[k])), f"golden files changed: {changed}"


@cache
def _public_tree():
    import importlib.util
    spec = importlib.util.spec_from_file_location("public_tree", HERE.parents[1] / "tools/release/public_tree.py")
    pt = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(pt)
    # The hash rule `public_tree.py check` applies: a copy of a restricted file (primitives.json, which does not depend
    # on the data, comes out byte for byte Pakistan's from the Mac that recorded those). No git, no restricted files.
    hashes = pt.restricted_hashes(pt.REPO, "HEAD") if (pt.REPO / ".git").exists() else {}
    return pt, hashes


def _restricted_findings(where: str, data: bytes) -> list[str]:
    pt, hashes = _public_tree()
    found = [why] if (why := pt.restricted(where)) else []
    if data and (src := hashes.get(hashlib.sha256(data).hexdigest())):
        found.append(f"the same bytes as {src}")
    return found + pt.markers(where, gzip.decompress(data) if where.endswith(".gz") else data)


def test_no_restricted_data():
    for f in sorted(p for p in (HERE / "synthetic").rglob("*") if p.is_file()):
        where = f.relative_to(HERE.parents[1]).as_posix()
        assert _restricted_findings(where, f.read_bytes()) == [], where


def test_no_restricted_data_catches_a_copy():
    src = HERE / "pakistan" / "golden" / "primitives.json"
    if not src.exists():
        pytest.skip("no Pakistan goldens in this tree")
    found = _restricted_findings("tests/parity/synthetic/golden/primitives.json", src.read_bytes())
    assert found == ["the same bytes as tests/parity/pakistan/golden/primitives.json"]


# ---- the sample, read two ways ----------------------------------------------------------------------------------------
@pytest.fixture(scope="module")
def sample(tmp_path_factory):
    from anora import sample as smp
    folder = tmp_path_factory.mktemp("synthetic") / "sample"
    with contextlib.redirect_stdout(io.StringIO()):
        smp.build(folder, say=lambda *_: None)
    return folder


@pytest.fixture(scope="module")
def viewer_base(sample):
    from anora.analysis.context import load_layers, project_context
    layers, codebook = load_layers(sample)
    return project_context(sample / "build" / "frame", layers, codebook, None, contiguity="vertex", knn_mean_lat=False)


@pytest.fixture(scope="module")
def project_base(sample):
    from anora.analysis.context import project_context_for
    return project_context_for(sample)


def _fresh(base):
    """A copy per test, as pk_context gives: a column added by one test must not leak into another."""
    c = copy.copy(base)
    c.tables = {u: copy.copy(t) for u, t in base.tables.items()}
    for t in c.tables.values():
        t.columns = dict(t.columns)
    c.variables = dict(base.variables)
    return c


@pytest.fixture
def ctx(viewer_base):
    return _fresh(viewer_base)


def test_the_sample_is_the_one_recorded(viewer_base):
    """If this fails, the sample changed: the goldens were recorded on another sample and must be recorded again."""
    assert viewer_base.units == ["hex", "district", "province"]
    for u in ("province", "district", "hex"):
        t, mine = load(f"tables/{u}.json.gz"), viewer_base.tables[u]
        assert mine.ids == t["ids"], u
        if u != "hex":
            assert mine.names == t["names"], u
        assert set(t["columns"]) - PAGE_ONLY == set(mine.columns), u
        for k, col in mine.columns.items():
            assert [None if isinstance(v, float) and math.isnan(v) else v for v in col] == t["columns"][k], f"{u}.{k}"
    # The viewer's own extra variables (its archive's counts) exist nowhere in the sample: no units.
    have = {v["key"]: v["units"] for v in load("meta.json")["variables"] if v["units"] and v["key"] not in PAGE_ONLY}
    assert have == {k: v.units for k, v in viewer_base.variables.items()}


@pytest.mark.parametrize("u", ["province", "district", "hex"])
def test_geometry_equals_the_viewers(viewer_base, project_base, u):
    g = load(f"geometry/{u}.json.gz")
    if u == "hex":     # h3-js's cell centres against h3-py's: the last bits (no hexagon estimate is recorded)
        _judge(viewer_base.geometry[u].centroids, g["centroids"], ["hex centroids"])
    else:
        assert viewer_base.geometry[u].centroids == g["centroids"]
    assert viewer_base.geometry[u].contiguity == g["contiguity"]
    assert project_base.geometry[u].contiguity == g["contiguity"], "the frame's contiguity (any shared point)"
    if u != "province":
        assert viewer_base.group_of("province", u) == g["prov"]
    if u == "hex":
        assert viewer_base.group_of("district", u) == g["dist"]


# ---- the specifications -----------------------------------------------------------------------------------------------
@pytest.mark.parametrize("name", [_known(n, {"refuse_fe_district_at_hex": FE_AT_HEX}) for n in ALL])
def test_valid_spec(ctx, name):
    from anora.stats.run import valid_spec
    g = load(f"specs/{name}.json.gz")
    assert valid_spec(ctx, g["spec"]) == g["validSpec"]


def _run(ctx, name):
    from anora.stats.run import run_spec
    g = load(f"specs/{name}.json.gz")
    got = run_spec(ctx, g["spec"], g["spec"]["unit"], True)
    want = dict(g["runSpec"])
    hidden = got.pop("_", None)
    if "error" in want:
        _judge(got, want, [name])
        assert hidden is None
        return
    # The one exclusion, as in test_project_context: the generic "drop" row replaces the viewer's Lahore row.
    if want["frag"] is not None:                # None at provinces: no level above to drop
        got["frag"].pop("drop", None)
        assert want["frag"]["lahore"] is None
        want["frag"] = {k: v for k, v in want["frag"].items() if k != "lahore"}
    _judge(got, want, [name])
    h = g["hidden"]
    assert [int(i) for i in hidden["idx"]] == h["idx"], "hidden.idx"
    for key in ("resid", "fitted", "y"):
        _judge([float(x) for x in hidden[key]], h[key], [name, "_", key])


ESTIMATED = [n for n in ALL if load(f"specs/{n}.json.gz")["validSpec"] is None]


@pytest.mark.parametrize("name", ESTIMATED)
def test_run_spec(ctx, name):
    _run(ctx, name)


@pytest.mark.parametrize("name", [_known(n, {"ols_district_knn": KNN_LAT}) for n in ESTIMATED])
def test_run_spec_as_the_app_reads_the_sample(project_base, name):
    _run(_fresh(project_base), name)


@pytest.mark.parametrize("name", ENTRIES)
def test_hyp_keys(name):
    from anora.stats.run import hyp_key
    g = load(f"specs/{name}.json.gz")
    assert [hyp_key(g["entry"], t) for t in g["entry"]["terms"] if t["role"] == "x"] == g["hypKeys"]


def test_bh():
    from anora.stats.run import bh
    got = bh([load(f"specs/{n}.json.gz")["entry"] for n in ENTRIES])
    want = load("bh.json")
    assert (got["m"], got["runs"], got["hidden"]) == (want["m"], want["runs"], want["hidden"])
    rows = want["adjusted"]
    assert set(got["adjusted"]) == {r["hypKey"] for r in rows if r["bh"] is not None}
    _judge({r["hypKey"]: got["adjusted"].get(r["hypKey"]) for r in rows}, {r["hypKey"]: r["bh"] for r in rows}, ["bh"])


def test_curve(ctx):
    from anora.stats.curve import curve_specs, quick_fit
    c = load("curve.json")
    e = load(f"specs/{c['entry'].removeprefix('golden-')}.json.gz")["entry"]
    assert curve_specs(ctx, e, c["dims"]) == c["curveSpecs"]
    for i, s in enumerate(c["curveSpecs"]):
        got, want = quick_fit(ctx, s, 1), c["quickFit"][i]
        assert set(got) == set(want), i
        if "error" in want:
            assert got["error"] == want["error"], i
            continue
        # b, se, std are estimates; p, lo and hi come from the t distribution (test_curve's rule): renamed so that
        # _judge applies the distribution rule to them.
        dist = {"p": "pR", "lo": "loR", "hi": "hiR"}
        _judge({dist.get(k, k): v for k, v in got.items()}, {dist.get(k, k): v for k, v in want.items()},
               ["curve", i])


@pytest.mark.parametrize("name", ENTRIES)
def test_generated_code(ctx, name):
    from anora.codegen.data import stata_data_csv, stata_request
    from anora.codegen.r import r_code
    from anora.codegen.stata import stata_code
    g = load(f"specs/{name}.json.gz")
    ctx.code_header = VIEWER_HEADER
    assert stata_code(ctx, g["entry"]) == g["stataCode"]
    assert r_code(ctx, g["entry"]) == g["rCode"]
    got = stata_request(ctx, g["entry"], False)
    assert got == g["stataRequest"]
    assert len(stata_data_csv(got)) == g["stataDataCsv_length"]


# ---- the generated code, run (test_codegen_run's way: anora.codegen.runlocal's runs and its comparison) -------------
SECONDS = 300.0


def _rerun(lang, name, ctx, tmp_path, *program):
    from anora.codegen import runlocal
    g = load(f"specs/{name}.json.gz")
    try:
        got = getattr(runlocal, f"run_{lang}")(g["entry"], ctx, tmp_path, SECONDS, *program)
    except runlocal.RunError as e:
        pytest.fail(f"{lang} {name}: {e}")
    res = runlocal.compare({**g["runSpec"], "spec": g["entry"]["spec"]}, got)
    assert res["ok"], f"{lang} {name}: " + "; ".join(res["problems"])
    print(f"\n{lang} {name}: largest relative difference {res['worst']:.3g}")


@pytest.mark.parametrize("name", RUN)
def test_generated_python_runs(ctx, name, tmp_path):
    _rerun("python", name, ctx, tmp_path)


@pytest.mark.stata
@pytest.mark.parametrize("name", RUN)
def test_generated_stata_runs(ctx, name, tmp_path):
    from anora.external import find_stata, stata_places
    if (stata := find_stata()) is None:
        pytest.skip("Stata not found: looked for " + ", ".join(stata_places()))
    _rerun("stata", name, ctx, tmp_path, stata)


@pytest.mark.rlang
@pytest.mark.parametrize("name", RUN)
def test_generated_r_runs(ctx, name, tmp_path):
    from anora.codegen import runlocal
    from anora.codegen.r import r_code
    from anora.external import find_rscript, rscript_places
    if (rscript := find_rscript()) is None:
        pytest.skip("Rscript not found: looked for " + ", ".join(rscript_places()))
    code = r_code(ctx, load(f"specs/{name}.json.gz")["entry"])
    if missing := runlocal.r_missing(str(rscript), tuple(runlocal.r_packages(code))):
        pytest.skip(f"R package(s) missing: {', '.join(missing)} (not installed for {rscript})")
    _rerun("r", name, ctx, tmp_path, rscript)


if __name__ == "__main__" and sys.argv[1:] == ["--write"]:
    MANIFEST.write_text("".join(f"{h}  {n}\n" for n, h in golden_hashes().items()), encoding="utf-8", newline="\n")
    print(f"Written: {MANIFEST}")
