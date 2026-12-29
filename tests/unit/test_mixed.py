"""The random-intercept model (anora.stats.mixed) against Stata 19's mixed (stata_mixed.json)."""
import json
from pathlib import Path

import numpy as np
import pytest

from anora.stats.mixed import fit_mixed

CASES = json.loads((Path(__file__).parent / "stata_mixed.json").read_text())["cases"]


@pytest.mark.parametrize("case", range(len(CASES)))
@pytest.mark.parametrize("m", ["ml", "reml"])
def test_mixed_matches_stata(case, m):
    """The log likelihood to 1e-9 (anora's never lower but for rounding: Stata stops its search earlier), the LR test against OLS
    exactly, and b, its standard errors and the two standard deviations to Stata's convergence, about 1e-6."""
    c = CASES[case]
    st = c[m]
    r = fit_mixed(c["y"], c["X"], c["g"], reml=m == "reml")
    assert r["ll"] == pytest.approx(st["ll"], abs=1e-9) and r["ll"] >= st["ll"] - 1e-12 * abs(st["ll"])
    assert r["lr"] == pytest.approx(st["chi2_c"], rel=1e-8) and r["p_lr"] == pytest.approx(st["p_c"], rel=1e-6)
    assert [*r["b"][1:], r["b"][0]] == pytest.approx(st["b"][:3], rel=1e-5, abs=1e-6)
    assert [*r["se"][1:], r["se"][0]] == pytest.approx(st["se"][:3], rel=1e-5, abs=1e-6)
    assert [r["sd_u"], r["sd_e"]] == pytest.approx(np.exp(st["b"][3:5]), rel=1e-5, abs=1e-5)
    assert r["icc"] == pytest.approx(r["sd_u"] ** 2 / (r["sd_u"] ** 2 + r["sd_e"] ** 2), rel=1e-12)


def test_mixed_at_the_boundary_and_refusals():
    """Groups whose units differ more within than between: no variance between them, so OLS (LR 0, p 1)."""
    rng = np.random.default_rng(2)
    g = np.repeat(np.arange(20), 5)
    x = rng.normal(size=100)
    y = x + np.tile([-2.0, -1.0, 0.0, 1.0, 2.0], 20)  # every group has the same mean: less between-group spread than chance
    X = np.column_stack([np.ones(100), x])
    r = fit_mixed(y, X, g)
    ols = np.linalg.lstsq(X, y, rcond=None)[0]
    assert r["sd_u"] == 0 and r["icc"] == 0 and r["lr"] == 0 and r["p_lr"] == 1.0
    assert r["b"] == pytest.approx(ols.tolist(), rel=1e-12)
    with pytest.raises(ValueError, match="one group"):
        fit_mixed(y, X, np.zeros(100))
    with pytest.raises(ValueError, match="collinear"):
        fit_mixed(y, np.column_stack([X, 2 * x]), g)


@pytest.mark.parametrize("case", range(len(CASES)))
def test_mixed_robust_matches_stata(case):
    """Stata's mixed ..., vce(robust): b's covariance clustered by group, to Stata's convergence; REML refused."""
    c = CASES[case]
    st = c["ml_robust"]
    r = fit_mixed(c["y"], c["X"], c["g"], reml=False, robust=True)
    assert [*r["b"][1:], r["b"][0]] == pytest.approx(st["b"][:3], rel=1e-5, abs=1e-6)
    assert [*r["se"][1:], r["se"][0]] == pytest.approx(st["se"][:3], rel=1e-5)
    with pytest.raises(ValueError, match="maximum likelihood"):
        fit_mixed(c["y"], c["X"], c["g"], robust=True)


SLOPE = [c for c in CASES if "ml_slope" in c]


@pytest.mark.parametrize("case", range(len(SLOPE)))
@pytest.mark.parametrize("m", ["ml", "reml"])
def test_mixed_slope_matches_stata(case, m):
    """Stata's mixed y x1 x2 || g: x1, cov(unstructured): the log likelihood (never lower but for rounding), b, its
    standard errors, the slope's sd, the correlation and each group's slope (predict, reffects) to Stata's
    convergence; the LR test against the random intercept as lrtest's, from the two log likelihoods. Case a has the
    correlation at 1, where Stata's search stops about 1e-5 short."""
    from anora.stats.mixed import fit_mixed_slope
    c = SLOPE[case]
    st = c[f"{m}_slope"]
    tol = 1e-3 if c["name"] == "a" else 1e-5
    r = fit_mixed_slope(c["y"], c["X"], 1, c["g"], reml=m == "reml")
    assert r["ll"] >= st["ll"] - 1e-12 * abs(st["ll"]) and r["ll"] == pytest.approx(st["ll"], abs=1e-6)
    assert [*r["b"][1:], r["b"][0]] == pytest.approx(st["b"][:3], rel=tol, abs=1e-6)
    assert [*r["se"][1:], r["se"][0]] == pytest.approx(np.sqrt(st["var"][:3]), rel=tol)
    assert [r["sd_u1"], r["sd_u0"], r["sd_e"]] == pytest.approx(np.exp([st["b"][3], st["b"][4], st["b"][6]]), rel=tol)
    assert r["corr"] == pytest.approx(np.tanh(st["b"][5]), abs=tol)
    assert r["slopes"] == pytest.approx((st["b"][0] + np.array(st["u1"])).tolist(), rel=tol, abs=1e-6)
    assert r["lr"] == pytest.approx(2 * (st["ll"] - c[m]["ll"]), rel=tol, abs=1e-6)
    assert r["ll_ri"] == pytest.approx(c[m]["ll"], abs=1e-6)


def test_mixed_slope_refusals():
    from anora.stats.mixed import fit_mixed_slope
    c = SLOPE[0]
    with pytest.raises(ValueError, match="other than the constant"):
        fit_mixed_slope(c["y"], c["X"], 0, c["g"])
    with pytest.raises(ValueError, match="three groups"):
        fit_mixed_slope(c["y"], c["X"], 1, ["a", "b"] * (len(c["y"]) // 2) + ["a"] * (len(c["y"]) % 2))


XT = [c for c in CASES if "xtreg" in c]


@pytest.mark.parametrize("case", range(len(XT)))
def test_fe_re_tests_match_stata(case):
    """Stata's xtreg, fe and , re (Swamy-Arora), hausman fe re, and Mundlak's test (xtreg y x m, re vce(cluster g);
    test m): closed forms, so to rounding."""
    from anora.stats.mixed import fe_re_tests
    c = XT[case]
    st = c["xtreg"]
    r = fe_re_tests(c["y"], c["X"], c["g"])
    assert r["vary"] == [False, True, True] and r["b_fe"][0] is None
    assert r["b_fe"][1:] == pytest.approx(st["b_fe"][:2], rel=1e-12)
    assert np.square(r["se_fe"][1:]) == pytest.approx(st["v_fe"][:2], rel=1e-12)
    assert [*r["b_re"][1:], r["b_re"][0]] == pytest.approx(st["b_re"], rel=1e-12)
    assert np.square([*r["se_re"][1:], r["se_re"][0]]) == pytest.approx(st["v_re"], rel=1e-12)
    assert [r["sd_u"], r["sd_e"]] == pytest.approx([st["sigma_u"], st["sigma_e"]], rel=1e-12)
    assert r["h_df"] == st["h_df"] and r["mundlak_df"] == 2
    assert [r["h"], r["h_p"], r["mundlak"], r["mundlak_p"]] == pytest.approx([st["h"], st["h_p"], st["mundlak"], st["mundlak_p"]], rel=1e-11)


def test_fe_re_tests_drop_what_does_not_vary_and_refuse():
    """A variable constant within groups leaves both tests (the within fit cannot see it); none varying is refused,
    as are too few groups."""
    from anora.stats.mixed import fe_re_tests
    c = XT[0]
    y, X, g = np.array(c["y"]), np.array(c["X"]), np.array(c["g"])
    _, gi = np.unique(g, return_inverse=True)
    z = np.random.default_rng(1).normal(size=gi.max() + 1)[gi]     # one value per group
    r = fe_re_tests(y, np.column_stack([X, z]), g)
    assert r["vary"] == [False, True, True, False] and r["b_fe"][3] is None and r["mundlak_df"] == 2 == r["h_df"]
    with pytest.raises(ValueError, match="varies within"):
        fe_re_tests(y, np.column_stack([X[:, 0], z]), g)
    with pytest.raises(ValueError, match="too few groups"):
        fe_re_tests(y, X, np.where(gi < 3, gi, 0))


@pytest.mark.parametrize("case", range(3))
@pytest.mark.parametrize("m", ["ml", "reml"])
def test_mixed_slope_whatever_the_scale(case, m):
    """The slope's variable on a tiny, a large negative and a large scale (Stata's results): on x_j itself the search
    stopped far short (57 below Stata's log likelihood), crashed, or stopped 3e-7 short; fitted on x_j standardized
    and mapped back, all agree to Stata's convergence."""
    from anora.stats.mixed import fit_mixed_slope
    c = json.loads((Path(__file__).parent / "stata_mixed.json").read_text())["scale"][case]
    st = c[f"{m}_slope"]
    r = fit_mixed_slope(c["y"], c["X"], 1, c["g"], reml=m == "reml")
    assert r["ll"] == pytest.approx(st["ll"], abs=1e-8)
    assert [*r["b"][1:], r["b"][0]] == pytest.approx(st["b"][:3], rel=1e-5)
    assert [r["sd_u1"], r["sd_u0"], r["sd_e"]] == pytest.approx(np.exp([st["b"][3], st["b"][4], st["b"][6]]), rel=1e-4)
    assert r["corr"] == pytest.approx(np.tanh(st["b"][5]), abs=1e-5)
    assert r["slopes"] == pytest.approx((st["b"][0] + np.array(st["u1"])).tolist(), rel=1e-5, abs=1e-5 * np.std(st["u1"]))


STRESS = json.loads((Path(__file__).parent / "stata_mixed.json").read_text())["xtreg_stress"]


@pytest.mark.parametrize("case", range(len(STRESS)), ids=[c["name"] for c in STRESS])
def test_fe_re_tests_edge_cases_match_stata(case):
    """Means constant within groups or collinear (Stata's o.), a variable collinear within groups only, h < 0, four
    groups, and variables on scales 1e4 and 1e-3 (against Stata on the same data rescaled: h does not depend on
    the units, while Stata's rank does)."""
    from anora.stats.mixed import fe_re_tests
    c = STRESS[case]
    r = fe_re_tests(c["y"], c["X"], c["g"])
    assert [r["h_df"], r["mundlak_df"]] == [c["h_df"], c["mundlak_df"]]
    assert [r["h"], r["h_p"], r["mundlak"], r["mundlak_p"], r["sd_u"]] == pytest.approx(
        [c["h"], c["h_p"], c["mundlak"], c["mundlak_p"], c["sigma_u"]], rel=1e-8, abs=1e-12)


POIS = [(c, m) for c in json.loads((Path(__file__).parent / "stata_mixed.json").read_text())["poisson"]
        for m in ("mc30", "laplace") if m in c]


@pytest.mark.parametrize("case", range(len(POIS)), ids=[f"{c['name']}-{m}" for c, m in POIS])
def test_mepoisson_matches_stata(case):
    """Stata's mepoisson ... || g: with 30 adapted quadrature points or the Laplace approximation (one with an
    exposure, one with no variance between groups, where it is Poisson's fit, one with s_u 2.5, where Newton from
    u = 0 had overshot each group's mode, and one with variables on scales 1e4 and 1e-3, which had stalled the
    search): the log likelihood, b, its standard errors (Stata's numerical Hessian, as ours) and s_u² to Stata's
    convergence; Poisson's log likelihood to rounding."""
    from anora.stats.mixed import fit_mepoisson
    c, m = POIS[case]
    st = c[m]
    tol = c.get("tol", 2e-6)                           # bigsd: Stata's own search stops short
    r = fit_mepoisson(c["y"], c["X"], c["g"], np.log(c["pop"]) if "pop" in c else None, 30 if m == "mc30" else 1)
    assert r["ll"] >= st["ll"] - 1e-9 and r["ll"] == pytest.approx(st["ll"], abs=50 * tol)
    assert r["ll_pois"] == pytest.approx(c["poisson_ll"], abs=1e-9, rel=1e-12)
    assert [*r["b"][1:], r["b"][0]] == pytest.approx(st["b"][:3], rel=tol)
    assert [*r["se"][1:], r["se"][0]] == pytest.approx(st["se"][:3], rel=tol)
    assert r["sd_u"] ** 2 == pytest.approx(st["b"][3], rel=max(tol, 1e-5), abs=1e-12)
    assert r["lr"] == pytest.approx(st["chi2_c"], rel=1e-6, abs=1e-8)


def test_mepoisson_refusals():
    from anora.stats.mixed import fit_mepoisson
    c = POIS[0][0]
    with pytest.raises(ValueError, match="at least two"):
        fit_mepoisson(c["y"], c["X"], ["a"] * len(c["y"]))
    with pytest.raises(ValueError, match="collinear"):
        fit_mepoisson(c["y"], np.column_stack([c["X"], 2 * np.array(c["X"])[:, 1]]), c["g"])


NB = json.loads((Path(__file__).parent / "stata_mixed.json").read_text())["nb"]


@pytest.mark.parametrize("case", range(len(NB)), ids=[c["name"] for c in NB])
def test_menbreg_matches_stata(case):
    """Stata's menbreg ... || g:, intpoints(30) (one with exposure, one with little variance between groups): the
    log likelihood, b, its standard errors, alpha and s_u² to Stata's convergence; nbreg's log likelihood to rounding."""
    from anora.stats.mixed import fit_menbreg
    c = NB[case]
    st = c["mc30"]
    r = fit_menbreg(c["y"], c["X"], c["g"], np.log(c["pop"]) if "pop" in c else None)
    assert r["ll"] >= st["ll"] - 1e-9 and r["ll"] == pytest.approx(st["ll"], abs=1e-7)
    assert r["ll_nb"] == pytest.approx(c["nbreg"]["ll"], abs=1e-8)
    assert [*r["b"][1:], r["b"][0]] == pytest.approx(st["b"][:3], rel=1e-6)
    assert [*r["se"][1:], r["se"][0]] == pytest.approx(st["se"][:3], rel=1e-6)
    assert np.log(r["alpha"]) == pytest.approx(st["b"][3], abs=1e-6)
    assert r["sd_u"] ** 2 == pytest.approx(st["b"][4], rel=1e-4)   # case c's, 0.014, is flat in the likelihood
    assert r["lr"] == pytest.approx(st["chi2_c"], rel=1e-6, abs=1e-7)


def test_menbreg_with_no_overdispersion_within_groups():
    """Counts Poisson within groups, spread only between them: alpha runs to 0 with the random intercept in, and the
    fit is mepoisson's (it raised a singular-matrix error); Stata 19's menbreg ends at ln alpha -14.6 with
    ll -989.085394719, b_x .32624959 (se .03024405), as mepoisson's to 1e-6."""
    from anora.stats.mixed import fit_menbreg, fit_mepoisson
    r = np.random.default_rng(4)
    n, G = 600, 30
    g, x, u = r.integers(0, G, n), r.normal(size=n), r.normal(0, .5, G)
    y = r.poisson(np.exp(.5 + .3 * x + u[g]))
    X = np.column_stack([np.ones(n), x])
    nb, mp = fit_menbreg(y, X, g), fit_mepoisson(y, X, g)
    assert nb["alpha"] == 0 and nb["b"] == mp["b"] and nb["se"] == mp["se"] and nb["ll"] == mp["ll"]
    assert nb["ll"] == pytest.approx(-989.085394719, abs=1e-5) and nb["b"][1] == pytest.approx(.32624959, rel=1e-5)
    assert nb["se"][1] == pytest.approx(.03024405, rel=1e-4) and nb["lr"] == pytest.approx(2 * (nb["ll"] - nb["ll_nb"]))


LOGIT = json.loads((Path(__file__).parent / "stata_mixed.json").read_text())["logit"]


@pytest.mark.parametrize("case", range(len(LOGIT)), ids=[c["name"] for c in LOGIT])
def test_melogit_matches_stata(case):
    """Stata's melogit ... || g:, intpoints(30) (one with x on a 1e4 scale, one with little between groups, one of
    groups of 1 to 3 units): the log likelihood, b, its standard errors and s_u² to Stata's convergence; logit's
    log likelihood to rounding."""
    from anora.stats.mixed import fit_melogit
    c = LOGIT[case]
    st = c["stata"]
    r = fit_melogit(c["y"], c["X"], c["g"])
    assert r["ll"] >= st["ll"] - 1e-9 and r["ll"] == pytest.approx(st["ll"], abs=1e-8)
    assert r["ll_logit"] == pytest.approx(st["ll_logit"], abs=1e-9)
    assert [*r["b"][1:], r["b"][0]] == pytest.approx(st["b"][:3], rel=1e-5)
    assert [*r["se"][1:], r["se"][0]] == pytest.approx(st["se"][:3], rel=1e-5)
    assert r["sd_u"] ** 2 == pytest.approx(st["b"][3], rel=1e-5)
    assert r["icc"] == pytest.approx(st["b"][3] / (st["b"][3] + np.pi ** 2 / 3), rel=1e-5)
    assert r["lr"] == pytest.approx(st["chi2_c"], rel=1e-6, abs=1e-7)


def test_melogit_without_a_proper_maximum_or_quadrature():
    """Groups of 5 with s_u 15 (Stata ends at ll -63.39 with var(u) 1104; 30 points move by 2 with 60): refused, not
    nan standard errors; separation within every group: refused. On the fixture cases quad_gap is below 1e-7."""
    from anora.stats.mixed import fit_melogit
    r = np.random.default_rng(1)
    G = 60
    g = np.repeat(np.arange(G), 5)
    x = r.normal(size=len(g))
    y = (r.random(len(g)) < 1 / (1 + np.exp(-(0.7 * x + r.normal(0, 15, G)[g])))).astype(float)
    X = np.column_stack([np.ones(len(g)), x])
    with pytest.raises(ValueError, match="proper maximum|quadrature points"):
        fit_melogit(y, X, g)
    with pytest.raises(ValueError, match="proper maximum|quadrature points|separation"):   # pooled: the logit refuses
        fit_melogit((x > 0).astype(float), X, g)
    for c in LOGIT:
        assert fit_melogit(c["y"], c["X"], c["g"])["quad_gap"] < 1e-7


@pytest.mark.parametrize("core", ["Haswell", "SandyBridge", "Prescott"])
def test_mepoisson_standard_errors_do_not_follow_the_blas_kernel(core):
    """OpenBLAS picks its kernels by CPU, so CI's runners round differently from one run to the next. The bigsd
    case's standard error of the constant, from second differences of step 1e-4, moved by 1.4e-4 (its tolerance 1e-4)
    under these three; it is now taken at 1e-3. A fresh process, since the kernel is chosen when numpy loads."""
    import os
    import subprocess
    import sys
    code = ("import json, sys; from pathlib import Path; from anora.stats.mixed import fit_mepoisson; "
            "c = [c for c in json.loads(Path(sys.argv[1]).read_text())['poisson'] if c['name'] == 'bigsd'][0]; "
            "print(json.dumps(fit_mepoisson(c['y'], c['X'], c['g'], None, 1)['se']))")
    out = subprocess.run([sys.executable, "-c", code, str(Path(__file__).parent / "stata_mixed.json")],
                         env={**os.environ, "OPENBLAS_CORETYPE": core}, capture_output=True, text=True, check=True)
    se = json.loads(out.stdout)
    c = next(c for c in json.loads((Path(__file__).parent / "stata_mixed.json").read_text())["poisson"]
             if c["name"] == "bigsd")
    assert [*se[1:], se[0]] == pytest.approx(c["laplace"]["se"][:3], rel=c["tol"])
