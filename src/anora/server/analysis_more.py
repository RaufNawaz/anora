"""The rest of the conjecture endpoints (a project only; anora.analysis.more):

    GET  /api/analyses/{id}/units        {id, unit, level, n, ids, y, fitted, resid, std}: the test's units in
                                         fit order with the outcome as fitted (transformed), the fitted value,
                                         the residual and the residual over their SD (the residual map's
                                         colour); level is the frame level (null for hexagons)
    GET  /api/analyses/{id}/lm           {id, unit, n, k, w, isolates, tests: {lm_error, lm_lag, rlm_error,
                                         rlm_lag, sarma: {stat, df, p}}, others: [{w, isolates, tests}]}: the
                                         LM tests for a spatial lag or error process (anora.spatial.lmtests),
                                         and at a polygon level under other neighbours; 409 for Poisson
    GET  /api/analyses/{id}/diagnostics  {id, unit, n, k, fe, terms: [{key, tf, role, vif}], bp, jb, qq: {theory, resid, n}, ic: {ll, k, n, aic, bic}, cond, reset:
                                         {stat, df, p}}: VIF, Breusch-Pagan (Koenker), Jarque-Bera and RESET
                                         of an OLS test (anora.stats.diagnostics); 409 for Poisson
    GET  /api/analyses/{id}/correlogram?perms=999
                                         {id, unit, n, model, perms, seed, rows: [{lo, hi, pairs, I, p}]}: Moran's
                                         I of the test's residuals by distance band up to its Conley cutoffs
    GET  /api/analyses/{id}/residual-lisa?perms=999
                                         a /api/lisa answer (stat moran) of the test's residuals under its own
                                         neighbours, plus {id, model}: where the fit runs high or low in clusters
    GET  /api/analyses/{id}/dominance    {id, unit, n, fe, r2_base, r2_full, terms: [{key, tf, role, share,
                                         standardized, beta}]}: each variable's Shapley share of an OLS test's R²
                                         (relaimpo's lmg); 409 for Poisson or more than 12 variables
    GET  /api/analyses/{id}/gwr          {id, unit, n, fe, bw, aicc, aicc_ols, tr_s, r2, terms: [{key, tf, role, q:
                                         [min, q25, median, q75, max]}], rows: [{id, name, b, se}]}: an OLS test as
                                         a geographically weighted regression (mgwr's, bandwidth by AICc); 409 for
                                         Poisson, under 50 or over 2,000 units
    GET  /api/analyses/{id}/quantile?q=0.5
                                         {id, unit, n, q, df, fe, clustered, terms: [{key, tf, role, ols, b, se, p,
                                         lo, hi}]}: an OLS test as a quantile regression at q (R's rq, se "ker");
                                         422 for q outside 0.05 to 0.95, 409 for Poisson
    GET  /api/analyses/{id}/logit[?link=probit]   an OLS test of a 0/1 outcome refitted as a logit (odds ratios,
                                         AMEs) or a probit; 422 for a bad link
    GET  /api/analyses/{id}/negbin       a Poisson test refitted as negative binomial (NB2, Stata's nbreg)
    GET  /api/analyses/{id}/hurdle       a Poisson test refitted as a hurdle model (pscl's hurdle, a logit and a
                                         zero-truncated Poisson)
    GET  /api/analyses/{id}/zip[?inflate=vars]  a Poisson test refitted as zero-inflated Poisson (Stata's zip),
                                         the inflation a constant or on the test's variables; 422 for a bad inflate
    GET  /api/analyses/{id}/huber        an OLS test refitted by Huber's M-estimator (statsmodels' RLM, rlm)
    GET  /api/analyses/{id}/weighted?by=key   an OLS test refitted by weighted least squares, each unit weighted
                                         by a variable (regress [aweight=], lm(weights=)); 409 for a bad weight
    GET  /api/analyses/{id}/jackknife    jackknife SEs: CV3 over the test's clusters (summclust; Poisson too), else HC3
    GET  /api/analyses/{id}/tobit[?limits=lower|upper|both]  an OLS test refitted as Tobit (Stata's tobit,
                                         survreg), censored at the outcome's lowest and/or highest value
    GET  /api/analyses/{id}/lag[?method=ml]   an OLS test refitted as spatial lag and error models (spreg's GM_*, or ML_*)
    GET  /api/analyses/{id}/lag-code[?method=ml&download=1]  that refit as a PySAL spreg script (text/plain)
    GET  /api/analyses/{id}/iv?x=0&z=key1,key2   an OLS test by 2SLS (ivregress 2sls), x instrumented by z: first
                                         stage F, endogeneity and Sargan tests; 422 for a bad x or z
    GET  /api/analyses/{id}/interaction?x=0&m=1   the test refitted with x times m: the product's coefficient
                                         and x's slope at m's 10th to 90th percentiles (Stata's c.x##c.m, margins)
    GET  /api/analyses/{id}/permutation?x=0[&B=9999&seed=1&within=province]   Freedman-Lane permutation p of an
                                         OLS coefficient, shuffled across all units or within each group
    GET  /api/analyses/{id}/joint?pick=0,1    a joint Wald test that those terms' coefficients are all 0 (Stata's
                                         test: F after OLS, chi2 after Poisson); 422 for a bad pick
    GET  /api/analyses/{id}/equivalence?x=0[&std=0.1|&bound=b]  two one-sided tests (TOST) that x's coefficient lies
                                         inside the bounds; 422 for a bad x or bound
    GET  /api/analyses/{id}/spline?x=0&knots=4  x as a restricted cubic spline (rms's rcs): Wald tests of
                                         linearity and of any association, the curve; 422 for a bad x or knots
    GET  /api/analyses/{id}/compare?with=ID&x=0[&std=0.1]  the difference of x's coefficient between two tests
                                         of the same unit, model and outcome under their joint covariance (as
                                         suest), and TOST that it is inside ±bound; 422 for a bad x or std
    GET  /api/analyses/{id}/lincom?w=1,-1
                                         {id, unit, n, model, terms, w, est, se, stat, df, p, few, lo, hi}: a weighted
                                         sum of the coefficients (w over the explanatory variables then the
                                         controls) under the test's own covariance (Stata's lincom); 422 for bad w
    GET  /api/analyses/{id}/regimes?group=province&vc=classical
                                         {id, unit, n, no_group, fe, group, plural, vc, terms: [{key, tf, role}],
                                         joint, cols: [{stat, df, p}], regimes: [{id, name, n, b}]}: the OLS test
                                         with every coefficient free across the groups and Chow's Wald tests
                                         (spreg's OLS_Regimes; its fixed effects left out); 409 for Poisson
    GET  /api/analyses/{id}/dispersion   {id, unit, n, k, df, fe, se, pearson, deviance: {stat, df, ratio, p},
                                         nb1: {dispersion, z, p}, nb2: {alpha, z, p}, ic}: overdispersion checks of
                                         a Poisson test (Stata's estat gof, AER::dispersiontest); 409 for OLS
    GET  /api/analyses/{id}/sensitivity  {id, unit, n, df, fe, rows: [{key, tf, b, se, t, r2yd_x, rv_q, rv_qa,
                                         benchmarks: [{key, tf, r2dxj_x, r2yxj_dx, bounds: [{k, r2dz_x, r2yz_dx,
                                         b, se, t, lo, hi}]}]}]}: omitted-variable sensitivity of an OLS test
                                         (Cinelli and Hazlett 2020), classical standard errors; 409 for Poisson
    GET  /api/analyses/{id}/avplot?x=0   {id, unit, n, key, tf, b, points: [{id, name, x, y}]}: the added-variable
                                         plot of an OLS test (the slope is the coefficient); 409 for Poisson
    GET  /api/analyses/{id}/predictive[?group=G]  an OLS test's fit out of sample, with and without its
                                         explanatory variables: in sample, leave-one-out (PRESS), and leaving each
                                         group G out (spatial block cross-validation); 409 for Poisson or a bad G
    GET  /api/analyses/{id}/dfbeta?x=0   {id, unit, n, key, tf, b, cut, over, none, rows: [{id, name, dfbeta,
                                         b_without}]}: DFBETAS of an OLS test's x (dfbetas); 409 for Poisson
    GET  /api/analyses/{id}/wildboot?x=0 {id, unit, n, key, tf, t, p, B, G, enumerated, seed}: the wild cluster
                                         bootstrap p (WCR, Rademacher) of a clustered OLS test; 409 otherwise
    GET  /api/analyses/{id}/predictions?x=0&points=25
                                         {id, unit, n, model, x, y: {key, tf}, few, rows: [{x, y, lo, hi}], slope:
                                         {b, se, lo, hi} (Poisson's average derivative, margins dydx()) or null}: the
                                         average prediction as the x-th explanatory variable runs over its
                                         range, the rest as observed (Stata's margins, at()), 95% band by the
                                         delta method under the test's own covariance; 422 for a bad x
    POST /api/analyses/{id}/every-unit   {job}: the test at every unit where it can run, each logged as a
                                         re-run (maupOf = id) and counted in Benjamini-Hochberg; the job's
                                         result is {of, ids, rows, note}
    POST /api/analyses/{id}/curve        {c, u, tf, fe: bool; x: index of the explanatory variable}, each
                                         optional (the viewer's first ticks): 422 above 1,536 specifications,
                                         else {job, n_specs}; the result (the specifications sorted by their
                                         standardised coefficient) is saved as analyses/curves/<id>.json.
                                         Exploratory: nothing is logged
    GET  /api/analyses/{id}/curve.csv    the last curve drawn for the test, as the viewer's CSV
    GET  /api/analyses/adjust?method=holm|bonferroni|by
                                         {method, name, m, adjusted: {id: [p per term]}}: Holm, Bonferroni or
                                         Benjamini-Yekutieli over the BH family; 422 for another method
    GET  /api/analyses/export.csv|md|json
                                         the whole log as the viewer exports it, with the BH-adjusted p
    POST /api/analyses/rerun             a JSON file as the body (one spec, a list, or an export): {job}; the
                                         result is {ran, ids, refused, message}
    GET  /api/analyses/{id}/data.csv     every value at the test's unit, with ids, names and centroids

A test that did not run, or whose data changed since, is refused with 409 by every per-test endpoint.
Jobs run one at a time on their own queue; GET /api/jobs/{id} reports them.
"""
from __future__ import annotations

import json
import math
from collections.abc import Callable
from typing import Annotated, Any

from fastapi import Body, FastAPI, HTTPException, Query, Request
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse, Response
from starlette.concurrency import run_in_threadpool

from anora.analysis import jobs as jb
from anora.analysis import more
from anora.analysis.log import parse_id, read_log
from anora.stats.curve import curve_specs
from anora.stats.run import valid_spec

EXPORTS = {"csv": "text/csv; charset=utf-8", "md": "text/markdown; charset=utf-8", "json": "application/json"}


def _json(obj) -> JSONResponse:
    return JSONResponse(jsonable_encoder(jb._plain(obj)))


def _file(text: str, media: str, name: str) -> Response:
    return Response(text.encode("utf-8"), media_type=media,
                    headers={"Content-Disposition": f'attachment; filename="{name}"'})


def add_more_analysis_routes(app: FastAPI, project_dir) -> list[Callable[[], None]]:
    """The endpoints above. project_dir: the project's folder, or None when serving a bare frame.
    Returns what stops their job queue."""
    queue = jb.Jobs("analysis-more")
    cache = jb.ContextCache(project_dir) if project_dir is not None else None

    def context():
        if cache is None:
            raise HTTPException(404, detail="conjectures belong to a project; this server is serving a frame folder")
        try:
            return cache.get()
        except (ValueError, OSError) as e:
            raise HTTPException(400, detail=f"the project's data could not be read: {e}") from None

    def current(id_: str):
        """The entry and a fresh Context, refused when the test did not run or its data changed."""
        ctx, _ = context()
        key = parse_id(id_)
        e = None if key is None else next((x for x in read_log(project_dir) if x.get("id") == key), None)
        if e is None:
            raise HTTPException(404, detail=f"no test #{id_} in the log")
        if e.get("error"):
            raise HTTPException(409, detail=f"test #{id_} did not run ({e['error']})")
        if jb.current_data_id(project_dir, ctx, e["spec"]) != e.get("dataId"):
            raise HTTPException(409, detail=f"the data changed since test #{id_} was run; run it again first")
        return e, ctx

    @app.get("/api/analyses/adjust")
    def adjust(method: str = "holm"):
        from anora.analysis.log import log_adjust
        context()
        try:
            return _json(log_adjust(project_dir, method))
        except ValueError as err:
            raise HTTPException(422, detail=str(err)) from None

    @app.get("/api/analyses/export.{fmt}")
    def export(fmt: str):
        if fmt not in EXPORTS:
            raise HTTPException(404, detail=f"no export as {fmt!r}; the formats are csv, md and json")
        ctx, _ = context()
        log = read_log(project_dir)
        text = (more.log_csv(log, ctx.cuts) if fmt == "csv" else more.log_md(log, ctx.cuts) if fmt == "md"
                else more.log_json(log))
        return _file(text, EXPORTS[fmt], f"conjectures.{fmt}")

    @app.post("/api/analyses/rerun")
    async def rerun(request: Request):
        await run_in_threadpool(context)
        try:
            obj = json.loads((await request.body()).decode("utf-8-sig"))
        except (UnicodeDecodeError, json.JSONDecodeError) as e:
            raise HTTPException(422, detail=f"not a JSON file: {e}") from None

        def work():
            ctx, _ = cache.get()
            return more.rerun(project_dir, ctx, obj)

        return {"job": queue.submit("rerun", work)}

    @app.get("/api/analyses/{id_}/units")
    def units(id_: str):
        e, ctx = current(id_)
        try:
            out = more.units_of(project_dir, ctx, e)
        except ValueError as err:
            raise HTTPException(409, detail=f"test #{id_} cannot be refitted: {err}") from None
        return _json({**out, "level": (ctx.level_of or {}).get(out["unit"]), "n": len(out["ids"]),
                      "std": more.std_resid(out["resid"])})

    @app.get("/api/analyses/{id_}/lm")
    def lm(id_: str):
        e, ctx = current(id_)
        try:
            return _json(more.lm_of(ctx, e))
        except ValueError as err:
            raise HTTPException(409, detail=f"test #{id_}: {err}") from None

    @app.get("/api/analyses/{id_}/diagnostics")
    def diagnostics(id_: str):
        e, ctx = current(id_)
        try:
            return _json(more.diagnostics_of(ctx, e))
        except ValueError as err:
            raise HTTPException(409, detail=f"test #{id_}: {err}") from None

    @app.get("/api/analyses/{id_}/correlogram")
    def correlogram(id_: str, perms: int = 999):
        if not 99 <= perms <= 9999:
            raise HTTPException(422, detail="perms: a whole number from 99 to 9999")
        e, ctx = current(id_)
        try:
            return _json(more.correlogram_of(ctx, e, perms))
        except ValueError as err:
            raise HTTPException(409, detail=f"test #{id_}: {err}") from None

    @app.get("/api/analyses/{id_}/residual-lisa")
    def residual_lisa(id_: str, perms: int = 999):
        if not 99 <= perms <= 9999:
            raise HTTPException(422, detail="perms: a whole number from 99 to 9999")
        e, ctx = current(id_)
        try:
            return _json(more.residual_lisa_of(ctx, e, perms))
        except ValueError as err:
            raise HTTPException(409, detail=f"test #{id_}: {err}") from None

    @app.get("/api/analyses/{id_}/dominance")
    def dominance(id_: str):
        e, ctx = current(id_)
        try:
            return _json(more.dominance_of(ctx, e))
        except ValueError as err:
            raise HTTPException(409, detail=f"test #{id_}: {err}") from None

    @app.get("/api/analyses/{id_}/regimes")
    def regimes(id_: str, group: str, vc: str = "classical"):
        if vc not in ("classical", "white"):
            raise HTTPException(422, detail="vc: classical or white")
        e, ctx = current(id_)
        try:
            return _json(more.regimes_of(ctx, e, group, vc))
        except ValueError as err:
            raise HTTPException(409, detail=f"test #{id_}: {err}") from None

    @app.get("/api/analyses/{id_}/dispersion")
    def dispersion(id_: str):
        e, ctx = current(id_)
        try:
            return _json(more.dispersion_of(ctx, e))
        except ValueError as err:
            raise HTTPException(409, detail=f"test #{id_}: {err}") from None

    @app.get("/api/analyses/{id_}/sensitivity")
    def sensitivity(id_: str):
        e, ctx = current(id_)
        try:
            return _json(more.sensitivity_of(ctx, e))
        except ValueError as err:
            raise HTTPException(409, detail=f"test #{id_}: {err}") from None

    @app.get("/api/analyses/{id_}/avplot")
    def avplot(id_: str, x: int = 0):
        e, ctx = current(id_)
        if not 0 <= x < len(e["spec"]["x"]):
            raise HTTPException(422, detail=f"test #{id_}: x must name one of its explanatory variables, from 0")
        try:
            return _json(more.avplot_of(ctx, e, x))
        except ValueError as err:
            raise HTTPException(409, detail=f"test #{id_}: {err}") from None

    @app.get("/api/analyses/{id_}/predictive")
    def predictive(id_: str, group: str | None = None):
        e, ctx = current(id_)
        try:
            return _json(more.predictive_of(ctx, e, group or None))
        except ValueError as err:
            raise HTTPException(409, detail=f"test #{id_}: {err}") from None

    @app.get("/api/analyses/{id_}/dfbeta")
    def dfbeta(id_: str, x: int = 0):
        e, ctx = current(id_)
        if not 0 <= x < len(e["spec"]["x"]):
            raise HTTPException(422, detail=f"test #{id_}: x must name one of its explanatory variables, from 0")
        try:
            return _json(more.dfbeta_of(ctx, e, x))
        except ValueError as err:
            raise HTTPException(409, detail=f"test #{id_}: {err}") from None

    @app.get("/api/analyses/{id_}/wildboot")
    def wildboot(id_: str, x: int = 0):
        e, ctx = current(id_)
        if not 0 <= x < len(e["spec"]["x"]):
            raise HTTPException(422, detail=f"test #{id_}: x must name one of its explanatory variables, from 0")
        try:
            return _json(more.wildboot_of(ctx, e, x))
        except ValueError as err:
            raise HTTPException(409, detail=f"test #{id_}: {err}") from None

    @app.get("/api/analyses/{id_}/permutation")
    def permutation(id_: str, x: int = 0, B: int = more.PERM_B, seed: int = 1, within: str | None = None):
        e, ctx = current(id_)
        if not 0 <= x < len(e["spec"]["x"]):
            raise HTTPException(422, detail=f"test #{id_}: x must name one of its explanatory variables, from 0")
        if not 99 <= B <= 99999:
            raise HTTPException(422, detail="B: a whole number from 99 to 99999")
        try:
            return _json(more.permutation_of(ctx, e, x, B, seed, within))
        except ValueError as err:
            raise HTTPException(409, detail=f"test #{id_}: {err}") from None

    @app.get("/api/analyses/{id_}/predictions")
    def predictions(id_: str, x: int = 0, points: int = more.PRED_POINTS):
        e, ctx = current(id_)
        if not 0 <= x < len(e["spec"]["x"]) or not 2 <= points <= 200:
            raise HTTPException(422, detail=f"test #{id_}: x must name one of its {len(e['spec']['x'])} explanatory "
                                "variable(s), counting from 0, and points must be between 2 and 200")
        try:
            return _json(more.predictions_of(ctx, e, x, points))
        except ValueError as err:
            raise HTTPException(409, detail=f"test #{id_}: {err}") from None

    @app.get("/api/analyses/{id_}/gwr")
    def gwr(id_: str):
        e, ctx = current(id_)
        try:
            return _json(more.gwr_of(ctx, e))
        except ValueError as err:
            raise HTTPException(409, detail=f"test #{id_}: {err}") from None

    @app.get("/api/analyses/{id_}/quantile")
    def quantile(id_: str, q: float = 0.5):
        if not 0.05 <= q <= 0.95:
            raise HTTPException(422, detail="q: a quantile from 0.05 to 0.95")
        e, ctx = current(id_)
        try:
            return _json(more.quantile_of(ctx, e, q))
        except ValueError as err:
            raise HTTPException(409, detail=f"test #{id_}: {err}") from None

    @app.get("/api/analyses/{id_}/lincom")
    def lincom(id_: str, w: str):
        e, ctx = current(id_)
        try:
            ws = [float(a) for a in w.split(",")]
        except ValueError:
            raise HTTPException(422, detail="w: numbers separated by commas") from None
        k = len(e["spec"]["x"]) + len(e["spec"]["c"])
        if len(ws) != k or not all(math.isfinite(a) for a in ws) or not any(ws):
            raise HTTPException(422, detail=f"w: {k} numbers, not all 0, one per explanatory variable and control")
        try:
            return _json(more.lincom_of(ctx, e, ws))
        except ValueError as err:
            raise HTTPException(409, detail=f"test #{id_}: {err}") from None

    @app.get("/api/analyses/{id_}/logit")
    def logit(id_: str, link: str = "logit"):
        e, ctx = current(id_)
        if link not in ("logit", "probit"):
            raise HTTPException(422, detail="link: logit or probit")
        try:
            return _json(more.logit_of(ctx, e, link))
        except ValueError as err:
            raise HTTPException(409, detail=f"test #{id_}: {err}") from None

    @app.get("/api/analyses/{id_}/lag")
    def lag(id_: str, method: str = "gm"):
        if method not in ("gm", "ml"):
            raise HTTPException(422, detail="method: gm (GMM, spreg's GM_*) or ml (maximum likelihood, ML_*)")
        e, ctx = current(id_)
        try:
            return _json(more.lag_of(ctx, e, method))
        except ValueError as err:
            raise HTTPException(409, detail=f"test #{id_}: {err}") from None

    @app.get("/api/analyses/{id_}/lag-code")
    def lag_code(id_: str, method: str = "gm", download: bool = False):
        from anora.codegen.spreg import spreg_code
        if method not in ("gm", "ml"):
            raise HTTPException(422, detail="method: gm (GMM, spreg's GM_*) or ml (maximum likelihood, ML_*)")
        e, ctx = current(id_)
        try:
            text = spreg_code(ctx, e, method)
        except ValueError as err:
            raise HTTPException(409, detail=f"test #{id_}: {err}") from None
        headers = {"Content-Disposition": f'attachment; filename="anora_spatial_{e["id"]}_{method}.py"'} if download else {}
        return Response(text, media_type="text/plain; charset=utf-8", headers=headers)

    @app.get("/api/analyses/{id_}/tobit")
    def tobit(id_: str, limits: str = "lower"):
        if limits not in ("lower", "upper", "both"):
            raise HTTPException(422, detail="limits: lower (censored at the lowest value), upper (at the highest) or both")
        e, ctx = current(id_)
        try:
            return _json(more.tobit_of(ctx, e, limits))
        except ValueError as err:
            raise HTTPException(409, detail=f"test #{id_}: {err}") from None

    @app.get("/api/analyses/{id_}/jackknife")
    def jackknife_se(id_: str):
        e, ctx = current(id_)
        try:
            return _json(more.jackknife_of(ctx, e))
        except ValueError as err:
            raise HTTPException(409, detail=f"test #{id_}: {err}") from None

    @app.get("/api/analyses/{id_}/weighted")
    def weighted(id_: str, by: str):
        e, ctx = current(id_)
        try:
            return _json(more.weighted_of(ctx, e, by))
        except ValueError as err:
            raise HTTPException(409, detail=f"test #{id_}: {err}") from None

    @app.get("/api/analyses/{id_}/huber")
    def huber(id_: str):
        e, ctx = current(id_)
        try:
            return _json(more.huber_of(ctx, e))
        except ValueError as err:
            raise HTTPException(409, detail=f"test #{id_}: {err}") from None

    @app.get("/api/analyses/{id_}/hurdle")
    def hurdle(id_: str):
        e, ctx = current(id_)
        try:
            return _json(more.hurdle_of(ctx, e))
        except ValueError as err:
            raise HTTPException(409, detail=f"test #{id_}: {err}") from None

    @app.get("/api/analyses/{id_}/zip")
    def zip_refit(id_: str, inflate: str = "cons"):
        if inflate not in ("cons", "vars"):
            raise HTTPException(422, detail="inflate: cons (a constant) or vars (the test's variables)")
        e, ctx = current(id_)
        try:
            return _json(more.zip_of(ctx, e, inflate))
        except ValueError as err:
            raise HTTPException(409, detail=f"test #{id_}: {err}") from None

    @app.get("/api/analyses/{id_}/negbin")
    def negbin(id_: str):
        e, ctx = current(id_)
        try:
            return _json(more.negbin_of(ctx, e))
        except ValueError as err:
            raise HTTPException(409, detail=f"test #{id_}: {err}") from None

    @app.get("/api/analyses/{id_}/interaction")
    def interaction(id_: str, x: int, m: int):
        e, ctx = current(id_)
        k = len(e["spec"]["x"]) + len(e["spec"]["c"])
        if not (0 <= x < k and 0 <= m < k) or x == m:
            raise HTTPException(422, detail=f"x, m: two different terms, numbered 0 to {k - 1}")
        try:
            return _json(more.interaction_of(ctx, e, x, m))
        except ValueError as err:
            raise HTTPException(409, detail=f"test #{id_}: {err}") from None

    @app.get("/api/analyses/{id_}/iv")
    def iv(id_: str, x: int, z: str):
        e, ctx = current(id_)
        zs = [k for k in z.split(",") if k]
        if not 0 <= x < len(e["spec"]["x"]):
            raise HTTPException(422, detail=f"x: one of the test's explanatory variables, numbered 0 to {len(e['spec']['x']) - 1}")
        if not 1 <= len(zs) <= more.IV_MAX:
            raise HTTPException(422, detail=f"z: 1 to {more.IV_MAX} instruments, their keys joined by commas")
        try:
            return _json(more.iv_of(ctx, e, x, zs))
        except ValueError as err:
            raise HTTPException(409, detail=f"test #{id_}: {err}") from None

    @app.get("/api/analyses/{id_}/spline")
    def spline(id_: str, x: int = 0, knots: int = 4):
        e, ctx = current(id_)
        if not 0 <= x < len(e["spec"]["x"]) or knots not in (3, 4, 5):
            raise HTTPException(422, detail="x: one of the test's explanatory variables, from 0; knots: 3, 4 or 5")
        try:
            return _json(more.spline_of(ctx, e, x, knots))
        except ValueError as err:
            raise HTTPException(409, detail=f"test #{id_}: {err}") from None

    @app.get("/api/analyses/{id_}/compare")
    def compare(id_: str, with_: Annotated[str, Query(alias="with")], x: int = 0, std: float = 0.1):
        e, ctx = current(id_)
        o, _ = current(with_)
        if not 0 <= x < len(e["spec"]["x"]) or not (math.isfinite(std) and std > 0):
            raise HTTPException(422, detail="x: one of the test's explanatory variables, from 0; std: a positive number")
        try:
            return _json(more.compare_of(ctx, e, o, x, std))
        except ValueError as err:
            raise HTTPException(409, detail=f"test #{id_}: {err}") from None

    @app.get("/api/analyses/{id_}/equivalence")
    def equivalence(id_: str, x: int = 0, std: float = 0.1, bound: float | None = None):
        e, ctx = current(id_)
        if not 0 <= x < len(e["spec"]["x"]):
            raise HTTPException(422, detail=f"x: one of the test's explanatory variables, numbered 0 to {len(e['spec']['x']) - 1}")
        if not (math.isfinite(std) and std > 0) or (bound is not None and not (math.isfinite(bound) and bound > 0)):
            raise HTTPException(422, detail="std, bound: positive numbers")
        try:
            return _json(more.equivalence_of(ctx, e, x, std, bound))
        except ValueError as err:
            raise HTTPException(409, detail=f"test #{id_}: {err}") from None

    @app.get("/api/analyses/{id_}/joint")
    def joint(id_: str, pick: str):
        e, ctx = current(id_)
        k = len(e["spec"]["x"]) + len(e["spec"]["c"])
        try:
            ps = [int(a) for a in pick.split(",")]
        except ValueError:
            raise HTTPException(422, detail="pick: whole numbers separated by commas") from None
        if len(ps) < 2 or len(set(ps)) != len(ps) or not all(0 <= i < k for i in ps):
            raise HTTPException(422, detail=f"pick: two or more different terms, numbered 0 to {k - 1}")
        try:
            return _json(more.joint_of(ctx, e, ps))
        except ValueError as err:
            raise HTTPException(409, detail=f"test #{id_}: {err}") from None

    @app.post("/api/analyses/{id_}/every-unit")
    def every_unit(id_: str):
        e, _ = current(id_)

        def work():
            ctx, _ = cache.get()
            return more.every_unit(project_dir, ctx, e)

        return {"job": queue.submit("every-unit", work)}

    @app.post("/api/analyses/{id_}/curve")
    def curve(id_: str, body: Annotated[Any, Body()] = None):
        e, ctx = current(id_)
        body = body or {}
        if not isinstance(body, dict):
            raise HTTPException(422, detail="the choices must be an object")
        dims = more.default_dims(e)
        for k in dims:
            if k in body:
                if not isinstance(body[k], bool):
                    raise HTTPException(422, detail=f"{k} must be true or false")
                dims[k] = body[k]
        xi = body.get("x", 0)
        if isinstance(xi, bool) or not isinstance(xi, int) or not 0 <= xi < len(e["spec"]["x"]):
            raise HTTPException(422, detail=f"x must be the index of an explanatory variable, 0 to "
                                            f"{len(e['spec']['x']) - 1}")
        valid_spec(ctx, e["spec"])     # registers a composite's parts, which curve_specs looks up
        n = len(curve_specs(ctx, e, dims))
        if n > more.SC_MAX:
            raise HTTPException(422, detail=f"{n:,} specifications: more than {more.SC_MAX:,}, untick a choice")

        def work():
            c, _ = cache.get()
            res = more.curve(c, e, dims, xi)
            more.save_curve(project_dir, res)
            return res

        return {"job": queue.submit("curve", work), "n_specs": n}

    @app.get("/api/analyses/{id_}/curve.csv")
    def curve_csv(id_: str):
        context()
        key = parse_id(id_)
        c = None if key is None else more.read_curve(project_dir, key)
        if c is None:
            raise HTTPException(404, detail=f"no specification curve drawn for test #{id_} yet")
        return _file(more.curve_csv(c), "text/csv; charset=utf-8", f"specification_curve_test_{key}.csv")

    @app.get("/api/analyses/{id_}/data.csv")
    def data_csv(id_: str):
        e, ctx = current(id_)
        u = e["unit"]
        return _file(more.unit_csv(ctx, u), "text/csv; charset=utf-8", f"anora_test_{e['id']}_{u}.csv")

    return [queue.shutdown]
