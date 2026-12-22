"""Generated code for a project whose levels have long names with spaces ("province or territory",
"first-level administrative subdivision of the country"): the level keys become the identifiers,
the header says Anora, and the code runs in Python, Stata and R and reproduces the run to 1e-6.

Stata and R are marked `stata` and `rlang` and skip, saying what was missing, without them."""
import pytest
import synthetic_project as sp

from anora.analysis.context import project_context_for
from anora.analysis.log import entry_of
from anora.codegen import runlocal
from anora.codegen.r import r_code
from anora.codegen.stata import stata_code
from anora.external import find_rscript, find_stata, rscript_places, stata_places
from anora.stats.run import run_spec, valid_spec

SPECS = {
    "ols_fe_cluster": {"fe": sp.TOP_KEY, "se": f"cl_{sp.TOP_KEY}"},
    "poisson_exposure_cluster": {"model": "poisson", "se": f"cl_{sp.TOP_KEY}", "y": {"key": "cases", "tf": "none"},
                                 "exposure": "population"},
}


@pytest.fixture(scope="module")
def ctx(tmp_path_factory):
    root = tmp_path_factory.mktemp("levels")
    sp.build(root)
    return project_context_for(root)


def _entry(ctx, name):
    s = sp.spec(**SPECS[name])
    assert valid_spec(ctx, s) is None
    res = run_spec(ctx, s, s["unit"], True)
    assert "error" not in res, res
    return entry_of(s, res, 1, "2026-12-01T00:00:00.000Z", "test")


def test_identifiers_and_header(ctx):
    e = _entry(ctx, "ols_fe_cluster")
    code = stata_code(ctx, e)
    assert code.startswith("* Test #1 from Anora, recorded 2026-12-01T00:00:00.000Z")
    assert f"encode {sp.TOP_KEY}, generate(g_{sp.TOP_KEY})" in code
    assert f"vce(cluster g_{sp.TOP_KEY})" in code
    assert f"factor({sp.TOP_KEY})" in r_code(ctx, e)


def _check(lang, got, e):
    res = runlocal.compare(e, got)
    assert res["ok"], f"{lang}: " + "; ".join(res["problems"])


@pytest.mark.parametrize("name", SPECS)
def test_python(ctx, name, tmp_path):
    e = _entry(ctx, name)
    _check("python", runlocal.run_python(e, ctx, tmp_path), e)


@pytest.mark.stata
@pytest.mark.parametrize("name", SPECS)
def test_stata(ctx, name, tmp_path):
    stata = find_stata()
    if stata is None:
        pytest.skip("Stata not found: looked for " + ", ".join(stata_places()))
    e = _entry(ctx, name)
    _check("stata", runlocal.run_stata(e, ctx, tmp_path, stata=stata), e)


@pytest.mark.rlang
@pytest.mark.parametrize("name", SPECS)
def test_r(ctx, name, tmp_path):
    rscript = find_rscript()
    if rscript is None:
        pytest.skip("Rscript not found: looked for " + ", ".join(rscript_places()))
    e = _entry(ctx, name)
    missing = runlocal.r_missing(str(rscript), tuple(runlocal.r_packages(r_code(ctx, e))))
    if missing:
        pytest.skip(f"R package(s) missing: {', '.join(missing)} (not installed for {rscript})")
    _check("R", runlocal.run_r(e, ctx, tmp_path, rscript=rscript), e)


def test_an_unsafe_id_in_an_older_frame_is_refused(ctx, monkeypatch):
    # A frame built before the build refused such ids: the generators refuse it, so no id becomes code.
    e = _entry(ctx, "ols_fe_cluster")
    t = ctx.tables[e["spec"]["unit"]]
    monkeypatch.setattr(t, "ids", ['D00"); cat("INJECTED"); x <- ("', *list(t.ids)[1:]])
    for gen in (r_code, stata_code):
        with pytest.raises(ValueError, match="generated code cannot carry"):
            gen(ctx, e)
