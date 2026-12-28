"""The check registry (docs/VISION_1_0.md Move 3; PLAN_1_0 0.2): every on-demand check of a logged test declared once.

A declaration (Check) names the function in anora.analysis.more that computes the check (`fn`, a *_of(ctx, e, ...)),
its name on the result card, the question it answers (QUESTIONS), when it applies (APPLIES, checked in order: the
first that fails is the reason the card gives), the line `anora check` shows, the Python API's docstring, its
arguments (Param) with the route's own checks of them, the query arguments that name variables outside the test
(blinding), the words the command palette finds it by, and the command its numbers are compared with (`reference`:
Stata, R, PySAL, statsmodels or scipy, or "none yet") with the tests that compare them (`proved_by`). ESTIMATORS does
the same for what every logged test reports. From them come:

    the route              GET /api/analyses/{id}/<key>          anora.server.analysis_more (check_route)
    the registry's route   GET /api/analyses/checks              the card's "All checks" and the palette
    the blinding entry     <key> among the per-test routes       anora.server.plan_routes (Blind.why)
    the API method         Project.<method>(id, ..., show_p)     anora.api (the p rule applied: P_RULE)
    the CLI entry          anora check ID <cli> k=v ...          anora.cli (CHECKS)
    the card row           its name, question and applies rule   web/src/checks.tsx, ResultCard.tsx (its Part by key)
    the palette words      name and words                        web/src/checks.tsx, App.tsx
    the methods reference  docs/CHECKS.md                        `python -m anora.analysis.registry --write`

A new check is its *_of in more.py, one Check below, its Part in web/src/ResultExtras.tsx (keyed in ResultCard.tsx's
`parts`), its fetch in web/src/api.ts and its row in docs/API.md, each by hand; tests/unit/test_registry.py fails
until each is there. The freeze holds (docs/VISION_1_0.md): until 1.0 no check is added. Nothing here imports
more.py, so the CLI starts without numpy; the functions are looked up by name when a check runs.
"""
from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

REQUIRED = object()      # a Param without a default

# The seven questions "All checks" is grouped by, as on-screen copy (PLAN_1_0 0.3, layer 3).
QUESTIONS = (
    "Does one place decide it?",
    "Is space doing the work?",
    "Is the inference right?",
    "Is the outcome's form right?",
    "Is the line the right shape?",
    "What if something was left out?",
    "Do the coefficients hold under other tests?",
)

# When a check applies, and the reason the card gives when it does not (web/src/checks.tsx evaluates them on the
# test: ols, its model is OLS; poisson, Poisson; clustered, its standard errors are clustered).
APPLIES = {
    "ols": "for an OLS test; this test is Poisson",
    "poisson": "for a Poisson test; this test is OLS",
    "ols_or_clustered": "for an OLS test or clustered standard errors",
    "clustered": "the standard errors are not clustered, so there are no clusters to resample",
}

# The *_of functions in more.py that are not checks: the views of a test that are blinded as checks are.
VIEWS = {"units_of": "units"}

# Per-test routes that are not checks but show the data's values, blinded as checks are (plan_routes.Blind).
BLINDED_VIEWS = ("units", "every-unit", "curve", "curve.csv", "lag-code")


class BadArg(ValueError):
    """A route argument a check refuses before it runs: a 422 with this message."""


@dataclass(frozen=True)
class Param:
    """One argument of a check, after the test: its name (the API's keyword, the route's query name unless alias),
    its kind (int, float, str; ints, floats or keys for a list, a comma-joined string on the route and the CLI;
    test for another logged test's id), its default (REQUIRED for none) and whether the route takes it."""
    name: str
    kind: str
    default: Any = REQUIRED
    route: bool = True
    alias: str | None = None


@dataclass(frozen=True)
class Check:
    """One on-demand check (see the module's docstring)."""
    key: str                      # the card's id and the route's last segment
    fn: str                       # more.<fn>(ctx, e, *args)
    name: str                     # on the result card
    group: int                    # index into QUESTIONS
    applies: tuple[str, ...]      # keys of APPLIES, checked in order
    help: str                     # `anora check`'s line; the methods reference's "reports"
    doc: str                      # the Python API method's docstring
    words: str = ""               # more words the palette finds it by
    params: tuple[Param, ...] = ()
    method: str | None = None     # the API method, when not key with "-" as "_"
    query_keys: tuple[str, ...] = ()      # route arguments that name variables (blinding checks them too)
    rank_p: str | None = None     # its p is a rank among these, not read from t, F or chi2 (more.RANK_P)
    pre: Callable[[dict], None] | None = field(default=None, compare=False)        # route checks before the test is read
    post: Callable[[str, dict, dict], None] | None = field(default=None, compare=False)   # and after (id_, e, kw)
    reference: str = ""           # the command(s) its numbers are compared with, or "none yet"
    proved_by: tuple[str, ...] = ()       # the tests that compare them (pytest node ids), () for none yet

    def __post_init__(self):
        if self.method is None:
            object.__setattr__(self, "method", self.key.replace("-", "_"))

    @property
    def cli(self) -> str:
        """`anora check`'s name for it: the API method with "_" as "-"."""
        return self.method.replace("_", "-")

    @property
    def other(self) -> Param | None:
        """The argument naming another logged test (compare's), else None."""
        return next((p for p in self.params if p.kind == "test"), None)


# ---- the route's own checks of the arguments (the messages are the route's 422s) -------------------------------

def _nx(e: dict) -> int:
    return len(e["spec"]["x"])


def _nk(e: dict) -> int:
    return len(e["spec"]["x"]) + len(e["spec"]["c"])     # explanatory variables first, then controls


def _perms(kw):
    if not 99 <= kw["perms"] <= 9999:
        raise BadArg("perms: a whole number from 99 to 9999")


def _x_named(id_, e, kw):
    if not 0 <= kw["x"] < _nx(e):
        raise BadArg(f"test #{id_}: x must name one of its explanatory variables, from 0")


def _one_of(name: str, allowed: tuple, text: str):
    def check(kw):
        if kw[name] not in allowed:
            raise BadArg(text)
    return check


def _regimes(kw):
    _one_of("vc", ("classical", "white"), "vc: classical or white")(kw)


def _mixed(kw):
    if kw["method"] not in (None, "reml", "ml", "logit", "aghq", "laplace", "nb") or kw["vc"] not in ("model", "robust"):
        raise BadArg("method: reml, ml or logit (OLS), aghq, laplace or nb (Poisson); vc: model or robust")


def _predictive(id_, e, kw):
    kw["group"] = kw["group"] or None              # ?group= (empty) means no group


def _permutation(id_, e, kw):
    _x_named(id_, e, kw)
    if not 99 <= kw["B"] <= 99999:
        raise BadArg("B: a whole number from 99 to 99999")


def _predictions(id_, e, kw):
    if not 0 <= kw["x"] < _nx(e) or not 2 <= kw["points"] <= 200:
        raise BadArg(f"test #{id_}: x must name one of its {_nx(e)} explanatory "
                     "variable(s), counting from 0, and points must be between 2 and 200")


def _quantile(kw):
    if not 0.05 <= kw["q"] <= 0.95:
        raise BadArg("q: a quantile from 0.05 to 0.95")


def _lincom(id_, e, kw):
    try:
        ws = [float(a) for a in kw["w"].split(",")]
    except ValueError:
        raise BadArg("w: numbers separated by commas") from None
    k = _nk(e)
    if len(ws) != k or not all(math.isfinite(a) for a in ws) or not any(ws):
        raise BadArg(f"w: {k} numbers, not all 0, one per explanatory variable and control")
    kw["w"] = ws


def _logit(id_, e, kw):
    _one_of("link", ("logit", "probit", "ologit", "oprobit", "firth", "mlogit", "clogit", "beta", "cloglog"),
            "link: logit, probit, ologit, oprobit, firth, mlogit, clogit, beta or cloglog")(kw)


_METHOD = "method: gm (GMM, spreg's GM_*) or ml (maximum likelihood, ML_*)"


def _lag(kw):
    _one_of("method", ("gm", "ml"), _METHOD)(kw)


def _tobit(kw):
    _one_of("limits", ("lower", "upper", "both"),
            "limits: lower (censored at the lowest value), upper (at the highest) or both")(kw)


def _hurdle(kw):
    _one_of("dist", ("poisson", "negbin"), "dist: poisson or negbin")(kw)


def _zip(kw):
    if kw["inflate"] not in ("cons", "vars") or kw["dist"] not in ("poisson", "negbin"):
        raise BadArg("inflate: cons (a constant) or vars (the test's variables); dist: poisson or negbin")


def _interaction(id_, e, kw):
    k, x, m = _nk(e), kw["x"], kw["m"]
    if not (0 <= x < k and 0 <= m < k) or x == m:
        raise BadArg(f"x, m: two different terms, numbered 0 to {k - 1}")


def _iv(id_, e, kw):
    from anora.analysis.more import IV_MAX
    zs = [k for k in kw["z"].split(",") if k]
    if not 0 <= kw["x"] < _nx(e):
        raise BadArg(f"x: one of the test's explanatory variables, numbered 0 to {_nx(e) - 1}")
    if not 1 <= len(zs) <= IV_MAX:
        raise BadArg(f"z: 1 to {IV_MAX} instruments, their keys joined by commas")
    kw["z"] = zs


def _spline(id_, e, kw):
    if not 0 <= kw["x"] < _nx(e) or kw["knots"] not in (3, 4, 5):
        raise BadArg("x: one of the test's explanatory variables, from 0; knots: 3, 4 or 5")


def _compare(id_, e, kw):
    std = kw["std"]
    if not 0 <= kw["x"] < _nx(e) or not (math.isfinite(std) and std > 0):
        raise BadArg("x: one of the test's explanatory variables, from 0; std: a positive number")


def _equivalence(id_, e, kw):
    std, bound = kw["std"], kw["bound"]
    if not 0 <= kw["x"] < _nx(e):
        raise BadArg(f"x: one of the test's explanatory variables, numbered 0 to {_nx(e) - 1}")
    if not (math.isfinite(std) and std > 0) or (bound is not None and not (math.isfinite(bound) and bound > 0)):
        raise BadArg("std, bound: positive numbers")


def _joint(id_, e, kw):
    k = _nk(e)
    try:
        ps = [int(a) for a in kw["pick"].split(",")]
    except ValueError:
        raise BadArg("pick: whole numbers separated by commas") from None
    if len(ps) < 2 or len(set(ps)) != len(ps) or not all(0 <= i < k for i in ps):
        raise BadArg(f"pick: two or more different terms, numbered 0 to {k - 1}")
    kw["pick"] = ps


X0 = Param("x", "int", 0)


def _t(path: str, *tests: str) -> tuple[str, ...]:
    """The pytest node ids of tests in tests/<path>."""
    return tuple(f"tests/{path}::{t}" for t in tests)

# ---- the checks, in the card's order within each question ------------------------------------------------------

CHECKS: tuple[Check, ...] = (
    # Does one place decide it?
    Check("dfbeta", "dfbeta_of", "DFBETAS and the leverage plot", 0, ("ols",),
          "DFBETAS: units that move x's coefficient most (x=)",
          "DFBETAS of an OLS test's explanatory variable x: the units that move its coefficient most when left out "
          "(GET /api/analyses/{id}/dfbeta).",
          words="influence leverage outliers one unit left out", params=(X0,), post=_x_named,
          reference="statsmodels `OLSInfluence(OLS(y, X).fit()).dfbetas`",
          proved_by=_t("unit/test_analysis_more.py", "test_dfbeta_matches_statsmodels")),
    Check("jackknife", "jackknife_of", "Jackknife standard errors", 0, ("ols_or_clustered",),
          "jackknife SEs (CV3 and CR2 over clusters, else HC3)",
          "An OLS test's jackknife standard errors: CV3 over its clusters (MacKinnon, Nielsen and Webb 2023, "
          "summclust) and CR2 with Bell-McCaffrey df (clubSandwich), else HC3, beside the test's own "
          "(GET /api/analyses/{id}/jackknife).",
          words="leave one cluster out CV3 CR2 HC3",
          reference=("R sandwich `vcovHC(m, type = \"HC3\")` and `vcovJK(m, cluster = ~cl, center = "
                     "\"estimate\")` (CV3, of lm and glm); clubSandwich `vcovCR(m, type = \"CR2\")` and "
                     "`coef_test(m, test = \"Satterthwaite\")`"),
          proved_by=(_t("unit/test_jackknife.py", "test_hc3_and_cv3_match_sandwich",
                        "test_fixed_effects_clustered_by_their_groups", "test_poisson_cv3_matches_sandwich")
                     + _t("unit/test_cr2.py", "test_cr2_matches_clubsandwich"))),
    Check("residual-lisa", "residual_lisa_of", "Where the residuals cluster (local Moran)", 0, (),
          "local Moran clusters of the residuals (perms=)",
          "Local Moran's I of a test's residuals under its own neighbours (GET /api/analyses/{id}/residual-lisa).",
          words="LISA hot spots residual clusters", params=(Param("perms", "int", 999),), pre=_perms,
          rank_p="permutations",
          reference=("PySAL esda `Moran_Local_Rate`'s local I, on the rates it standardises (the permutation p is "
                     "not compared)"),
          proved_by=_t("unit/test_lisa.py", "test_eb_rate_and_eb_moran_match_esda")),
    Check("predictive", "predictive_of", "Prediction out of sample", 0, ("ols",),
          "out-of-sample R² with and without x: leave one out, leave each group out (group=)",
          "An OLS test's fit out of sample with and without its explanatory variables: in the sample, leaving each "
          "unit out (PRESS), and with group, leaving each province or district out (spatial block cross-validation) "
          "(GET /api/analyses/{id}/predictive).",
          words="cross-validation PRESS leave one out spatial blocks", params=(Param("group", "str", None),),
          post=_predictive,
          reference=("statsmodels `OLSInfluence(fit).ess_press`; each group left out refitted by "
                     "statsmodels `OLS`"),
          proved_by=_t("unit/test_analysis_more.py", "test_predictive_press_and_block_cv")),
    # Is space doing the work?
    Check("lm", "lm_of", "LM tests for lag and error", 1, ("ols",),
          "LM tests for a spatial lag or error",
          "The LM tests for a spatial lag or error process after an OLS test (GET /api/analyses/{id}/lm).",
          words="Lagrange multiplier spatial dependence Moran's I of the residuals",
          reference=("PySAL spreg `OLS(..., spat_diag=True)` (Columbus) and `LMtests` (the WX tests); R "
                     "spdep `lm.morantest.exact`"),
          proved_by=(_t("unit/test_lmtests.py", "test_columbus_as_spreg_reports_it",
                        "test_koley_bera_wx_tests_match_spreg")
                     + _t("unit/test_moran_exact.py", "test_moran_exact_matches_spdep"))),
    Check("lag", "lag_of", "Spatial lag and error models", 1, ("ols",),
          "an OLS test refitted as spatial lag and error models (method=gm or ml) and SLX",
          "An OLS test refitted as spatial lag and error models under its own neighbours (method \"gm\": spreg's "
          "GM_Lag and GM_Error; \"ml\": ML_Lag and ML_Error, GeoDa's) and as SLX: rho, lambda, the coefficients "
          "beside OLS's and b / (1 - rho) (GET /api/analyses/{id}/lag).",
          words="spatial autoregressive SAR SEM SLX spreg rho lambda", params=(Param("method", "str", "gm"),),
          pre=_lag,
          reference=("PySAL spreg `GM_Lag` (robust None or 'white'; slx_lags=1, the Spatial Durbin model; "
                     "spat_impacts='full'; robust='hac'; its AK test), `GM_Error`, `GM_Error_Het`, "
                     "`ML_Lag`, `ML_Error`, `GM_Combo`, `GM_Combo_Het`; R spatialreg `errorsarlm(Durbin = "
                     "TRUE)`, `sacsarlm`, `Hausman.test`; Stata `spregress` with the total split into "
                     "direct and indirect parts after it (`estat`); SLX as statsmodels `OLS` on X and WX"),
          proved_by=(_t("unit/test_spatial_lag.py", "test_matches_spreg", "test_error_model_matches_spreg",
                        "test_heteroskedastic_error_model_matches_spreg",
                        "test_maximum_likelihood_matches_spreg",
                        "test_spatial_durbin_is_the_lag_model_with_w_x",
                        "test_direct_matches_spreg_full_impacts", "test_hac_matches_spreg",
                        "test_anselin_kelejian_matches_spreg", "test_common_factor_matches_spreg",
                        "test_gm_sac_matches_spreg_gm_combo",
                        "test_robust_gm_sac_matches_spreg_gm_combo_het",
                        "test_spatial_durbin_error_matches_spatialreg", "test_sac_matches_spatialreg",
                        "test_spatial_hausman_matches_spatialreg",
                        "test_total_split_matches_stata_estat_impact",
                        "test_gm_lag_total_split_matches_stata_gs2sls")
                     + _t("unit/test_analysis_more.py", "test_spatial_lag_refit"))),
    Check("correlogram", "correlogram_of", "Residual correlogram", 1, (),
          "Moran's I of the residuals by distance band (perms=)",
          "Moran's I of a test's residuals by distance band up to its Conley cutoffs "
          "(GET /api/analyses/{id}/correlogram).",
          words="Moran's I of the residuals by distance band", params=(Param("perms", "int", 999),), pre=_perms,
          method="residual_correlogram", rank_p="permutations",
          reference=("PySAL esda `Moran(e, w, transformation=\"B\")` on each band's binary weights; the residuals "
                     "statsmodels `OLS(...).resid` (Poisson `GLM(...).resid_pearson`)"),
          proved_by=_t("unit/test_reference_checks.py", "test_correlogram_matches_esda",
                       "test_correlogram_reads_statsmodels_residuals")),
    Check("gwr", "gwr_of", "Geographically weighted regression", 1, ("ols",),
          "geographically weighted regression",
          "An OLS test as a geographically weighted regression (mgwr's; GET /api/analyses/{id}/gwr).",
          words="GWR local coefficients bandwidth mgwr",
          reference="PySAL mgwr `Sel_BW` (AICc, adaptive bisquare kernel, spherical coordinates) and `GWR`",
          proved_by=_t("unit/test_gwr.py", "test_matches_mgwr")),
    Check("regimes", "regimes_of", "Coefficients free across groups (regimes)", 1, ("ols",),
          "Chow tests across regimes (group=, vc=)",
          "An OLS test with every coefficient free across the provinces or districts, and Chow's tests that they do "
          "not differ (spreg's OLS_Regimes; GET /api/analyses/{id}/regimes).",
          words="Chow test structural break groups provinces",
          params=(Param("group", "str"), Param("vc", "str", "classical")), pre=_regimes,
          reference=("PySAL spreg `OLS_Regimes` (classical and White), `GM_Lag_Regimes`, "
                     "`GM_Error_Regimes`, `GM_Error_Het_Regimes`"),
          proved_by=(_t("unit/test_regimes.py", "test_matches_spreg")
                     + _t("unit/test_spatial_lag.py", "test_lag_regimes_match_spreg",
                          "test_error_regimes_match_spreg"))),
    # Is the inference right?
    Check("wildboot", "wildboot_of", "Wild cluster bootstrap", 2, ("ols", "clustered"),
          "wild cluster bootstrap p (x=, B=, seed=)",
          "The wild cluster bootstrap p (WCR, Rademacher; exact by enumeration when 2^G <= B) of a clustered OLS "
          "test's explanatory variable x (GET /api/analyses/{id}/wildboot).",
          words="few clusters boottest Rademacher",
          params=(X0, Param("B", "int", 9999, route=False), Param("seed", "int", 1, route=False)), post=_x_named,
          rank_p="the bootstrap's sign patterns",
          reference=("wildboottest (Python; WCR11, Rademacher, full enumeration); the interval by test "
                     "inversion is not compared"),
          proved_by=_t("unit/test_wildboot.py", "test_matches_wildboottest")),
    Check("permutation", "permutation_of", "Permutation p", 2, ("ols",),
          "Freedman-Lane permutation p (x=, B=, seed=, within=province)",
          "Freedman and Lane's permutation p of an OLS test's explanatory variable x, its t studentised by the "
          "test's own standard errors (R's permuco; GET /api/analyses/{id}/permutation).",
          words="randomization inference Freedman-Lane shuffle",
          params=(X0, Param("B", "int", 9999), Param("seed", "int", 1), Param("within", "str", None)),
          post=_permutation, rank_p="permutations",
          reference=("statsmodels `OLS` t refitted by brute force over the same permutations (R's permuco "
                     "is not compared)"),
          proved_by=_t("unit/test_permtest.py", "test_matches_brute_force")),
    Check("diagnostics", "diagnostics_of", "VIF, heteroskedasticity, normality and RESET", 2, ("ols",),
          "VIF, Breusch-Pagan, White, Jarque-Bera, RESET, condition number, AIC/BIC of an OLS test",
          "VIF, Breusch-Pagan (Koenker), Jarque-Bera and RESET of an OLS test (GET /api/analyses/{id}/diagnostics).",
          words="multicollinearity Breusch-Pagan White Jarque-Bera Q-Q condition number AIC BIC",
          reference=("statsmodels `variance_inflation_factor`, `het_breuschpagan(robust=True)`, "
                     "`het_white`, `jarque_bera`, `linear_reset(power=4, test_type=\"fitted\", use_f=True)` "
                     "and `OLS`'s llf, aic and bic"),
          proved_by=_t("unit/test_diagnostics.py", "test_matches_statsmodels")),
    Check("mixed", "mixed_of", "Mixed model (random intercepts)", 2, (),
          "a random intercept by group: ICC, LR, Hausman and Mundlak tests (group=, method=reml, ml or logit for "
          "OLS, aghq, laplace or nb for Poisson, vc=model or robust, x= for a random slope)",
          "A test with a random intercept by province or district. OLS (Stata's mixed, method \"reml\" or \"ml\"): "
          "the share of the unexplained variance between groups (ICC) and its LR test, the within-group b with "
          "Hausman's and Mundlak's tests; vc=\"robust\" clusters b's errors by group, ML only; x: that explanatory "
          "variable's slope random too, with each group's slope. Poisson (Stata's mepoisson, method \"aghq\", 30 "
          "quadrature points, or \"laplace\"; or negative binomial, \"nb\", as menbreg, with alpha): sd_u on the log "
          "scale and the LR test against the model without it. An OLS test of a 0/1 outcome with method "
          "\"logit\": Stata's melogit, sd_u on the log-odds scale, the latent ICC (GET /api/analyses/{id}/mixed).",
          words="multilevel random intercepts ICC Hausman Mundlak",
          params=(Param("group", "str"), Param("method", "str", None), Param("vc", "str", "model"),
                  Param("x", "int", None)), pre=_mixed,
          reference=("Stata `mixed y x || g:` (ML, REML, vce(robust), a random slope), `xtreg, fe` and "
                     "`xtreg, re` with `hausman fe re` and Mundlak's `test`, `mepoisson`, `menbreg`, "
                     "`melogit`"),
          proved_by=_t("unit/test_mixed.py", "test_mixed_matches_stata", "test_mixed_robust_matches_stata",
                       "test_mixed_slope_matches_stata", "test_fe_re_tests_match_stata",
                       "test_mepoisson_matches_stata", "test_menbreg_matches_stata",
                       "test_melogit_matches_stata")),
    # Is the outcome's form right?
    Check("logit", "logit_of", "Logit refit", 3, ("ols",),
          "an OLS test of a 0/1 outcome refitted as a logit (link=probit for a probit, cloglog for a complementary "
          "log-log model; ologit or oprobit for 3 to 10 ordered values; firth for Firth's penalized logit; mlogit "
          "for 3 to 10 unordered values; clogit for the conditional logit of a test with fixed effects; beta for a "
          "beta regression of shares)",
          "An OLS test of a 0/1 outcome refitted as a logit (Stata's logit and margins, dydx(*)): coefficients, "
          "odds ratios and average slopes of the probability beside the linear probability model's "
          "(GET /api/analyses/{id}/logit); a share from 0 to 1 as a fractional logit (fracreg logit); "
          "link=\"probit\" a probit (probit), \"cloglog\" a complementary log-log model (cloglog, for a rare 1); "
          "\"ologit\" or \"oprobit\" an outcome with 3 to 10 ordered values as an ordered logit or probit (ologit, "
          "oprobit: cutpoints, and the average slope of the chance of each value); \"firth\" Firth's penalized "
          "logit (R's logistf), finite under separation, with penalized likelihood-ratio p's and profile "
          "intervals; \"mlogit\" an outcome with 3 to 10 unordered values as a multinomial logit (Stata's mlogit: "
          "per value but the base, coefficients and relative-risk ratios; a joint test per term; the average slope "
          "of each value's chance); \"clogit\" a 0/1 outcome of a test with fixed effects as a conditional logit "
          "(Stata's clogit, xtlogit, fe: the groups' intercepts conditioned out, no incidental-parameter bias); "
          "\"beta\" shares strictly between 0 and 1 as a beta regression (Stata's betareg: the mean share's odds "
          "ratios and average slopes, and the precision phi).",
          words="probit binary 0/1 ordered multinomial Firth beta cloglog fractional",
          params=(Param("link", "str", "logit"),), post=_logit,
          reference=("statsmodels `Logit`, `Probit` and binomial `GLM` (the fractional logit); Stata "
                     "`cloglog`, `mlogit`, `clogit`, `betareg`, each with `margins, dydx()`, and `lroc`, "
                     "`estat classification`, `estat gof, group(10)`; R ordinal `clm` (ologit, oprobit) "
                     "with marginaleffects `avg_slopes` and `brant`, logistf `logistf` (Firth)"),
          proved_by=(_t("unit/test_logit.py", "test_matches_statsmodels", "test_probit_matches_statsmodels",
                        "test_fractional_matches_a_binomial_glm")
                     + _t("unit/test_cloglog.py", "test_cloglog_matches_stata")
                     + _t("unit/test_mlogit.py", "test_mlogit_matches_stata")
                     + _t("unit/test_clogit.py", "test_clogit_matches_stata")
                     + _t("unit/test_betareg.py", "test_beta_matches_stata")
                     + _t("unit/test_classify.py", "test_fit_stats_match_stata",
                          "test_hosmer_lemeshow_edges_match_lfit")
                     + _t("unit/test_ordered.py", "test_ordered_logit_and_probit_match_r",
                          "test_average_slopes_by_value_match_marginaleffects",
                          "test_brant_matches_r_brant_with_a_symmetric_covariance")
                     + _t("unit/test_firth.py", "test_firth_matches_logistf"))),
    Check("ppml", "ppml_of", "Poisson refit (PPML)", 3, ("ols",),
          "an OLS test refitted by Poisson pseudo-maximum likelihood on its outcome untransformed (its 0s as they "
          "are, no 1 added before a log)",
          "An OLS test refitted by Poisson pseudo-maximum likelihood on its outcome untransformed (Stata's poisson, "
          "vce(robust); ppmlhdfe's separated units left out): b, exp(b) and the average slope beside OLS's "
          "(GET /api/analyses/{id}/ppml).",
          words="pseudo-maximum likelihood zeros log of zero",
          reference=("Stata `poisson y x, vce(robust)` and `vce(cluster c)` with `margins, dydx()`; "
                     "`poisson ... if d == 0` (ppmlhdfe's sample, the separated units left out)"),
          proved_by=_t("unit/test_ppml.py", "test_robust_and_clustered_match_stata",
                       "test_separated_units_left_out")),
    Check("gamma", "gamma_of", "Gamma GLM", 3, ("ols",),
          "an OLS test of an outcome above 0 refitted as a gamma GLM (log link)",
          "An OLS test of an outcome above 0 refitted as a gamma GLM with a log link (Stata's glm, family(gamma) "
          "link(log)): coefficients, exp(b) and the average slope of the expected outcome beside OLS's, and "
          "Pearson's dispersion (GET /api/analyses/{id}/gamma).",
          words="generalized linear model log link positive outcome",
          reference=("Stata `glm y x, family(gamma) link(log)` (oim, robust, clustered) with `margins, "
                     "dydx()`"),
          proved_by=_t("unit/test_gamma.py", "test_gamma_matches_stata")),
    Check("tobit", "tobit_of", "Tobit", 3, ("ols",),
          "an OLS test refitted as Tobit (limits=lower, upper or both)",
          "An OLS test refitted as a Tobit model (Stata's tobit, R's survreg), censored at the outcome's lowest "
          "value (\"lower\"), highest (\"upper\") or both: latent coefficients and average slopes of E[y | x] beside "
          "OLS's, sigma, the units at each limit (GET /api/analyses/{id}/tobit).",
          words="censored outcome limits", params=(Param("limits", "str", "lower"),), pre=_tobit,
          reference=("R survival `survreg(Surv(l, r, type = \"interval2\") ~ x, dist = \"gaussian\")`, "
                     "robust = TRUE and cluster"),
          proved_by=_t("unit/test_tobit.py", "test_matches_survreg")),
    Check("boxcox", "boxcox_of", "Box-Cox", 3, ("ols",),
          "the Box-Cox power of the outcome, with LR tests of -1, 0 (log) and 1",
          "Which power of an OLS test's outcome (as recorded) fits best: Box-Cox's theta with its interval and LR "
          "tests of -1, 0 (log) and 1 (as Stata's boxcox, model(lhsonly)) (GET /api/analyses/{id}/boxcox).",
          words="transformation power log of the outcome",
          reference="Stata `boxcox y x, model(lhsonly)`",
          proved_by=_t("unit/test_boxcox.py", "test_boxcox_matches_stata")),
    Check("dispersion", "dispersion_of", "Dispersion test", 3, ("poisson",),
          "overdispersion and zero counts of a Poisson test",
          "Pearson, deviance and Cameron-Trivedi overdispersion checks of a Poisson test "
          "(GET /api/analyses/{id}/dispersion).",
          words="overdispersion counts NB1 NB2 Cameron-Trivedi",
          reference=("statsmodels Poisson `GLM` (Pearson chi2, deviance, llf, aic) and the Cameron-Trivedi "
                     "auxiliary `OLS`"),
          proved_by=_t("unit/test_diagnostics.py", "test_dispersion_matches_statsmodels_and_aer_formulas")),
    Check("negbin", "negbin_of", "Negative binomial", 3, ("poisson",),
          "a Poisson test refitted as NB2",
          "A Poisson test refitted as negative binomial (NB2; Stata's nbreg), its own kind of standard errors, with "
          "alpha and the LR test of alpha = 0 (GET /api/analyses/{id}/negbin).",
          words="NB2 nbreg overdispersion counts",
          reference="statsmodels `NegativeBinomial` (NB2), the sandwiches from its own scores and Hessian",
          proved_by=_t("unit/test_negbin.py", "test_matches_statsmodels")),
    Check("zip", "zip_of", "Zero-inflated counts", 3, ("poisson",),
          "a Poisson test refitted as zero-inflated Poisson (inflate=cons or vars; dist=negbin for zinb)",
          "A Poisson test refitted as zero-inflated Poisson (Stata's zip) or, dist=\"negbin\", negative binomial "
          "(zinb, with alpha), the inflation a constant (\"cons\") or on the test's variables (\"vars\", "
          "inflate(varlist)): the share of excess zeros, the coefficients beside Poisson's, zeros observed and "
          "predicted (GET /api/analyses/{id}/zip).",
          words="ZIP ZINB excess zeros counts",
          params=(Param("inflate", "str", "cons"), Param("dist", "str", "poisson")), pre=_zip,
          reference="statsmodels `ZeroInflatedPoisson` (a constant inflation, and `exog_infl`); Stata `zinb`",
          proved_by=_t("unit/test_zeroinfl.py", "test_matches_statsmodels",
                       "test_inflation_covariates_match_statsmodels", "test_zinb_matches_stata")),
    Check("hurdle", "hurdle_of", "Hurdle model", 3, ("poisson",),
          "a Poisson test refitted as a hurdle model (dist=negbin for negative binomial counts)",
          "A Poisson test refitted as a hurdle model (R's pscl::hurdle): a logit of any count and a zero-truncated "
          "Poisson of the positive counts (dist=\"negbin\": negative binomial, as tnbreg, with alpha), each term's "
          "coefficients beside Poisson's (GET /api/analyses/{id}/hurdle).",
          words="two-part zeros counts truncated", params=(Param("dist", "str", "poisson"),), pre=_hurdle,
          reference=("R pscl `hurdle(dist = \"poisson\", zero.dist = \"binomial\")`; statsmodels "
                     "`TruncatedLFPoisson`; Stata `tnbreg, ll(0)`"),
          proved_by=_t("unit/test_hurdle.py", "test_the_hurdle_matches_pscl", "test_matches_statsmodels",
                       "test_truncated_nb_matches_stata")),
    # Is the line the right shape?
    Check("predictions", "predictions_of", "Predictions", 4, (),
          "predicted outcome across x (x=, points=)",
          "The average prediction as explanatory variable x (an index) runs over its range, with a 95% band "
          "(GET /api/analyses/{id}/predictions; Stata's margins, at()).",
          words="margins predicted values average slopes", params=(X0, Param("points", "int", 25)),
          post=_predictions,
          reference="statsmodels `OLS(...).fit(cov_type=\"HC1\").get_prediction()`, its band on t",
          proved_by=_t("unit/test_analysis_more.py", "test_predictions_match_statsmodels")),
    Check("spline", "spline_of", "Spline", 4, (),
          "is x's relation linear? a restricted cubic spline (x=, knots=4)",
          "A test refitted with its x-th explanatory variable as a restricted cubic spline (rms's rcs) with 3 to 5 "
          "knots: Wald tests that the relation is linear and that there is none, and the fitted curve "
          "(GET /api/analyses/{id}/spline).",
          words="nonlinear restricted cubic linearity curve", params=(X0, Param("knots", "int", 4)), post=_spline,
          reference=("R `lm(y ~ splines::ns(x, knots) + w)` and `anova`; Hmisc `rcspline.eval(knots.only = "
                     "TRUE)`; statsmodels `OLS(...).wald_test`"),
          proved_by=(_t("unit/test_spline.py", "test_rcs_spans_rs_natural_spline",
                        "test_knots_where_hmisc_puts_them")
                     + _t("unit/test_analysis_more.py", "test_spline_matches_statsmodels"))),
    Check("avplot", "avplot_of", "Added-variable plot", 4, ("ols",),
          "added-variable plot (x=)",
          "The added-variable plot's points of an OLS test's explanatory variable x; the slope is its coefficient "
          "(GET /api/analyses/{id}/avplot).",
          words="partial regression plot avplot", params=(X0,), post=_x_named,
          reference=("statsmodels `OLS(y, W).resid` and `OLS(x, W).resid`, W every other regressor; the slope is "
                     "`OLS(y, X).params`' coefficient of x"),
          proved_by=_t("unit/test_reference_checks.py", "test_avplot_matches_statsmodels")),
    Check("quantile", "quantile_of", "Quantile regression", 4, ("ols",),
          "quantile regression (q=)",
          "An OLS test refitted as a quantile regression at q (Stata's qreg, R's rq; GET /api/analyses/{id}/quantile).",
          words="median regression qreg", params=(Param("q", "float", 0.5),), pre=_quantile,
          reference="R quantreg `rq()` and `summary.rq(se = \"ker\")`",
          proved_by=_t("unit/test_quantreg.py", "test_matches_r_quantreg")),
    Check("interaction", "interaction_of", "Interaction", 4, (),
          "refit with x times m (x=, m=)",
          "A test refitted with the product of two of its terms (indices over its explanatory variables then its "
          "controls): the product's coefficient and x's slope at m's 10th to 90th percentiles (Stata's c.x##c.m "
          "and margins; GET /api/analyses/{id}/interaction).",
          words="moderation product term slope by", params=(Param("x", "int"), Param("m", "int")),
          post=_interaction,
          reference="statsmodels `OLS` with the product column, and `t_test`",
          proved_by=_t("unit/test_analysis_more.py", "test_interaction_matches_statsmodels")),
    Check("huber", "huber_of", "Huber's robust regression", 4, ("ols",),
          "an OLS test refitted by Huber's M-estimator",
          "An OLS test refitted by Huber's M-estimator (statsmodels' RLM, MASS::rlm): robust coefficients with H1 "
          "standard errors beside OLS's, and the units downweighted (GET /api/analyses/{id}/huber).",
          words="robust regression M-estimator outliers downweighted",
          reference="statsmodels `RLM` (HuberT, MAD scale, H1)",
          proved_by=(_t("unit/test_huber.py", "test_matches_statsmodels",
                        "test_fixed_effects_swept_and_singletons_dropped")
                     + _t("unit/test_analysis_more.py", "test_huber_refit_matches_statsmodels"))),
    # What if something was left out?
    Check("sensitivity", "sensitivity_of", "An omitted variable (sensitivity)", 5, ("ols",),
          "omitted-variable bounds",
          "How strong an omitted variable would have to be to move an OLS test's coefficients (Cinelli and Hazlett "
          "2020, as sensemakr): partial R², robustness values, bounds benchmarked on each control "
          "(GET /api/analyses/{id}/sensitivity).",
          words="omitted variable bias Cinelli Hazlett robustness value sensemakr",
          reference="PySensemakr (sensemakr) on its Darfur example; R robomit `o_delta` and `o_beta` (Oster)",
          proved_by=(_t("unit/test_sensitivity.py", "test_robustness_value_matches_sensemakr",
                        "test_benchmark_bounds_match_sensemakr")
                     + _t("unit/test_oster.py", "test_matches_robomit"))),
    Check("dominance", "dominance_of", "Each variable's share of R² (dominance)", 5, ("ols",),
          "Shapley shares of R² and beta coefficients",
          "Each variable's Shapley share of an OLS test's R² (relaimpo's lmg; GET /api/analyses/{id}/dominance).",
          words="Shapley relative importance lmg beta coefficients",
          reference="R relaimpo `calc.relimp(type = \"lmg\", always = )`",
          proved_by=_t("unit/test_dominance.py", "test_matches_relaimpo_with_a_column_always_in")),
    Check("iv", "iv_of", "Instrumental variables (2SLS)", 5, (),
          "2SLS, x instrumented by z (x=, z=key1,key2)",
          "An OLS test by two-stage least squares (Stata's ivregress 2sls, fixest), its explanatory variable x (an "
          "index) instrumented by z (variable keys, a list or a comma-joined string): 2SLS beside OLS, the first "
          "stage's F, the endogeneity test, Sargan's when overidentified (GET /api/analyses/{id}/iv).",
          words="instruments 2SLS endogeneity first stage Sargan",
          params=(Param("x", "int"), Param("z", "keys")), query_keys=("z",), post=_iv,
          reference=("R fixest `feols(y ~ w | x ~ z1 + z2)` (vcov \"iid\", \"hetero\", ~cl): the first "
                     "stage's Wald F, the endogeneity test, Sargan's"),
          proved_by=_t("unit/test_iv.py", "test_matches_fixest")),
    Check("weighted", "weighted_of", "Weighted least squares", 5, (),
          "an OLS test by weighted least squares (by=key)",
          "An OLS test refitted by weighted least squares, each unit weighted by the variable by (Stata's regress "
          "[aweight=], R's lm(weights=)), beside the unweighted fit (GET /api/analyses/{id}/weighted?by=).",
          words="WLS weights population aweight", params=(Param("by", "str"),), query_keys=("by",),
          reference="statsmodels `WLS` (classical, HC1, clustered)",
          proved_by=_t("unit/test_analysis_more.py", "test_weighted_refit_matches_statsmodels")),
    # Do the coefficients hold under other tests?
    Check("lincom", "lincom_of", "A weighted sum of coefficients", 6, (),
          "a weighted sum of coefficients (w=1,-1)",
          "A weighted sum of a test's coefficients (w over its explanatory variables then its controls), its "
          "standard error under the test's own covariance and a test that it is 0 (Stata's lincom; "
          "GET /api/analyses/{id}/lincom).",
          words="linear combination sum difference of coefficients lincom", params=(Param("w", "floats"),),
          post=_lincom,
          reference="statsmodels `OLS(...).t_test(w)`",
          proved_by=_t("unit/test_analysis_more.py", "test_lincom_matches_statsmodels")),
    Check("equivalence", "equivalence_of", "Equivalence (two one-sided tests)", 6, (),
          "TOST that x's coefficient is near 0 (x=, std=0.1 or bound=)",
          "Two one-sided tests (TOST) that a test's x-th explanatory variable's coefficient lies inside (-bound, "
          "bound), by default std standard deviations of the outcome per standard deviation of x, under the test's "
          "own covariance (GET /api/analyses/{id}/equivalence).",
          words="TOST near zero negligible bounds",
          params=(X0, Param("std", "float", 0.1), Param("bound", "float", None)), post=_equivalence,
          reference="statsmodels `OLS(...).t_test` against each bound, and `conf_int(alpha=0.1)`",
          proved_by=_t("unit/test_analysis_more.py", "test_equivalence_matches_statsmodels")),
    Check("compare", "compare_of", "Compare with another test", 6, (),
          "x's coefficient against another test's, as suest (other=ID, x=, std=)",
          "The difference of a test's x-th explanatory variable's coefficient from the same variable's in another "
          "test of the same unit, model and outcome, under both fits' joint covariance (as Stata's suest), and two "
          "one-sided tests that it lies inside ±bound (GET /api/analyses/{id}/compare?with=).",
          words="difference between two tests suest",
          params=(Param("other", "test", alias="with"), X0, Param("std", "float", 0.1)), post=_compare,
          reference=("statsmodels `OLS` or Poisson `GLM` of the two tests stacked, clustered by unit "
                     "(suest's covariance)"),
          proved_by=_t("unit/test_analysis_more.py", "test_compare_matches_a_stacked_fit")),
    Check("joint", "joint_of", "Joint test of several terms", 6, (),
          "joint Wald test (pick=0,1)",
          "A joint Wald test that a test's coefficients at pick (indices over its explanatory variables then its "
          "controls) are all 0, under its own covariance (Stata's test; GET /api/analyses/{id}/joint).",
          words="Wald F test several coefficients together", params=(Param("pick", "ints"),), post=_joint,
          reference="statsmodels `OLS(...).f_test(R)`",
          proved_by=_t("unit/test_analysis_more.py", "test_joint_wald_matches_statsmodels")),
)


@dataclass(frozen=True)
class Estimator:
    """One thing every logged test reports (anora.stats.run.run_spec), with the command its numbers are compared with
    and the tests that compare them, as a Check's reference and proved_by."""
    kind: str
    name: str
    reference: str
    proved_by: tuple[str, ...]


# The generated Stata, R and Python code run and compared with the log's numbers (the goldens), and the log's numbers
# compared with the goldens; the Stata and R runs skip, saying so, where the program is not installed.
_RUN = (_t("parity/test_codegen_run.py", "test_stata", "test_r", "test_python") + _t("parity/test_run.py", "test_run_spec")
        + _t("parity/test_synthetic.py", "test_generated_stata_runs", "test_generated_r_runs",
             "test_generated_python_runs", "test_run_spec"))
_VIEWER = "the Shrines viewer's JavaScript (its goldens); no Stata, R or PySAL command yet"
_SYNTH = _t("parity/test_synthetic.py", "test_run_spec")
_REF = "unit/test_reference_checks.py"

ESTIMATORS: tuple[Estimator, ...] = (
    Estimator("ols-classical", "OLS, classical standard errors",
              "Stata `regress y x`; R `summary(lm(y ~ x))`; the generated Python's statsmodels `OLS(y, X).fit()`", _RUN),
    Estimator("ols-hc1", "OLS, robust standard errors (HC1)",
              "Stata `regress y x, vce(robust)`; R `coeftest(m, vcov = vcovHC(m, type = \"HC1\"))`; the generated "
              "Python (statsmodels `OLS`, HC1 by numpy)", _RUN),
    Estimator("ols-cluster", "OLS, standard errors clustered by a group",
              "Stata `regress y x, vce(cluster g)`; R `coeftest(m, vcov = vcovCL(m, cluster = ~g, type = \"HC1\"), "
              "df = G - 1)`; the generated Python", _RUN),
    Estimator("poisson-robust", "Poisson, robust standard errors",
              "Stata `poisson y x, vce(robust) exposure(e)`; R `glm(y ~ x, family = poisson, offset = log(e))` with "
              "`vcovHC(m, type = \"HC0\") * n / (n - 1)`; the generated Python (statsmodels Poisson `GLM`)", _RUN),
    Estimator("poisson-cluster", "Poisson, standard errors clustered by a group",
              "Stata `poisson y x, vce(cluster g)`; R `coeftest(m, vcov = vcovCL(m, cluster = ~g, type = \"HC0\"))`; "
              "the generated Python", _RUN),
    Estimator("conley", "Conley standard errors at each cutoff",
              "the Shrines viewer's JavaScript (its goldens); no Stata or R command yet: the generated code says a "
              "user-written command (acreg, fixest's `conley()`) may use another kernel or factor",
              _t("parity/test_conley.py", "test_conley_sek") + _SYNTH),
    Estimator("moran", "Moran's I of the residuals",
              "spreg's Moran test of OLS residuals (`diagnostics_sp.MoranRes`, the test R spdep's `lm.morantest` runs, "
              "which the generated R code names) and esda `Moran` (for the permutation form, its I only) on libpysal "
              "`KNN` weights; the Shrines viewer's JavaScript (its goldens)",
              _t(_REF, "test_residual_moran_matches_spreg") + _t("parity/test_moran.py", "test_moran_of") + _SYNTH),
    Estimator("wald", "Joint Wald test of the named terms",
              "statsmodels `OLS(...).fit(use_t=True).f_test(R)` (OLS: F = W / q on n - k df, G - 1 clustered) and "
              "Poisson `GLM(...).wald_test(R, cov_p=V, use_f=False)` (W on chi-square(q)); the Shrines viewer's "
              "JavaScript (its goldens)",
              _t(_REF, "test_wald_ols_matches_statsmodels_f_test", "test_wald_poisson_matches_statsmodels_wald_test")
              + _t("parity/test_run.py", "test_run_spec") + _SYNTH),
    Estimator("fragility", "Fragility (the most influential unit, and each province, refitted away)",
              "statsmodels `OLSInfluence` (Poisson `GLM(...).get_influence()`) for the leverage and Cook's distance, "
              "and `OLS` or Poisson `GLM` on the units kept for each refit; the Shrines viewer's JavaScript (its "
              "goldens)", _t(_REF, "test_fragility_matches_statsmodels") + _t("parity/test_robust.py", "test_fragility")
              + _SYNTH),
    Estimator("placebo", "Spatial-noise placebo", _VIEWER, _t("parity/test_robust.py", "test_placebo") + _SYNTH),
    Estimator("corr", "Rank correlations with a permutation p",
              "scipy `spearmanr` and `pearsonr` for rho and r; their permutation p, the Shrines viewer's JavaScript "
              "(its goldens) only", _t(_REF, "test_spearman_matches_scipy")
              + _t("parity/test_corr.py", "test_spearman", "test_corr_perm") + _SYNTH),
    Estimator("bh", "Benjamini-Hochberg across the log",
              "statsmodels `multipletests(p, method=\"fdr_bh\")`; the Shrines viewer's JavaScript (its goldens)",
              _t(_REF, "test_bh_matches_statsmodels") + _t("parity/test_run.py", "test_bh")
              + _t("parity/test_synthetic.py", "test_bh")),
)

_BY_KEY = {c.key: c for c in CHECKS}


def by_key(key: str) -> Check:
    """The check whose card id and route segment is key; KeyError for none."""
    return _BY_KEY[key]


def as_json() -> dict:
    """What GET /api/analyses/checks answers: the questions, the applies reasons and each check's declaration as the
    card and the palette read it (the route's own checks stay on the server)."""
    return {"questions": list(QUESTIONS), "applies": dict(APPLIES), "checks": [
        {"key": c.key, "name": c.name, "group": c.group, "applies": list(c.applies), "words": c.words,
         "help": c.help, "method": c.method, "cli": c.cli,
         "params": [{"name": p.alias or p.name, "kind": p.kind, "default": None if p.default is REQUIRED else p.default}
                    for p in c.params if p.route]}
        for c in CHECKS]}


def _sig(c: Check, *, route: bool) -> str:
    ps = [p for p in c.params if p.route or not route]
    if route:
        return "&".join(f"{p.alias or p.name}={'' if p.default in (REQUIRED, None) else p.default}" for p in ps)
    return ", ".join(["id", *(p.name if p.default is REQUIRED else f"{p.name}={p.default!r}" for p in ps)])


def _proved(nodes: tuple[str, ...]) -> str:
    """A Proved by cell: each file once, then its tests; "none yet" for none."""
    by: dict[str, list[str]] = {}
    for n in nodes:
        path, test = n.split("::")
        by.setdefault(path, []).append(f"`{test}`")
    return "; ".join(f"`{p}`: {', '.join(ts)}" for p, ts in by.items()) or "none yet"


def _row(*cells: str) -> str:
    """A table row, each `|` in a cell escaped: GFM ends a cell at a bare pipe even inside a code span."""
    return "| " + " | ".join(c.replace("|", "\\|") for c in cells) + " |"


def reference_md() -> str:
    """docs/CHECKS.md: the methods reference, one row per check and per logged estimator, generated from the
    declarations."""
    applies = {"ols": "OLS", "poisson": "Poisson", "ols_or_clustered": "OLS, or clustered", "clustered": "clustered"}
    ranks = ", ".join(c.name for c in CHECKS if c.rank_p)
    out = ["# The on-demand checks (methods reference)", "",
           ("Generated from `src/anora/analysis/registry.py` by `python -m anora.analysis.registry --write`; do not "
           "edit by hand (tests/unit/test_registry.py compares them). Every check refits a logged test and logs "
           "nothing; each withholds its p below 10 residual degrees of freedom of the fit it rests on (decision 2), "
           f"except those whose p is a rank among permutations or sign patterns ({ranks}), which show it with a note "
           "saying so; each is refused while the plan blinds a variable it reads. The full description of each is "
           "its row in docs/API.md."), "",
           ("Reference is the command (Stata, R, PySAL, statsmodels or scipy) whose numbers a test in this repository "
           "compares with the check's, and Proved by names those tests (each file, then its tests); \"none yet\" "
           "where no test compares the check with another implementation. The estimators every logged test reports "
           "are listed the same way at the end."), ""]
    for g, q in enumerate(QUESTIONS):
        out += [f"## {q}", "", "| Check | Applies to | Reports | Route | `anora check` | Python | Reference | Proved by |",
                "|---|---|---|---|---|---|---|---|"]
        for c in (c for c in CHECKS if c.group == g):
            when = " and ".join(applies[a] for a in c.applies) or "any test"
            q_ = _sig(c, route=True)
            route = f"`GET /api/analyses/{{id}}/{c.key}{'?' + q_ if q_ else ''}`"
            out.append(_row(c.name, when, c.help, route, f"`{c.cli}`", f"`.{c.method}({_sig(c, route=False)})`",
                            c.reference, _proved(c.proved_by)))
        out.append("")
    out += ["## The logged estimators", "",
            ("What every logged test reports (anora.stats.run.run_spec), fixed effects as dummies (Stata's `i.g`, "
             "R's `factor(g)`). The goldens are what the Shrines viewer's JavaScript computed (tests/parity/pakistan/, "
             "in the private repository only, and tests/parity/synthetic/); the generated code's runs compare Stata, R "
             "and Python with them, and skip, saying so, where the program is not installed."), "",
            "| Estimator | Reference | Proved by |", "|---|---|---|"]
    out += [_row(e.name, e.reference, _proved(e.proved_by)) for e in ESTIMATORS]
    out.append("")
    return "\n".join(out)


if __name__ == "__main__":      # --write [PATH]: docs/CHECKS.md as UTF-8 with LF, whatever the console's encoding
    import sys
    from pathlib import Path
    if sys.argv[1:2] == ["--write"]:
        to = Path(sys.argv[2]) if len(sys.argv) > 2 else Path(__file__).resolve().parents[3] / "docs" / "CHECKS.md"
        with open(to, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(reference_md())
    else:
        sys.stdout.buffer.write(reference_md().encode("utf-8"))
