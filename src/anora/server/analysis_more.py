"""The rest of the conjecture endpoints (a project only; anora.analysis.more):

    GET  /api/analyses/checks            {questions, applies, checks: [{key, name, group, applies, words, help, method,
                                         cli, params}]}: the check registry (anora.analysis.registry), from which
                                         every check's route below is made, as the card and the palette read it
    GET  /api/analyses/{id}/plate        {id, line, lines, hash, last, seal, reruns, outcome, outcome_why, rules,
                                         next, stale}: the result plate's receipt facts (its log line, the log's
                                         last hash, the plan seal in force, its rerun events) and its Next checks by
                                         the fixed table (anora.analysis.nextchecks); nothing logged
    GET  /api/analyses/{id}/units        {id, unit, level, n, ids, y, fitted, resid, std, what}: the test's units
                                         in fit order with the outcome as fitted (transformed), the fitted value,
                                         the residual and the residual over their SD (the residual map's
                                         colour); level is the frame level (null for hexagons); what says which
                                         residual (OLS: observed minus fitted; Poisson: Pearson)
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
    GET  /api/analyses/{id}/logit[?link=probit|cloglog|ologit|oprobit|firth|mlogit|clogit|beta]   an OLS test of a 0/1 outcome refitted as a logit
                                         (odds ratios, AMEs) or a probit, or of 3 to 10 ordered values as an ordered
                                         logit or probit, or of 3 to 10 unordered values as a multinomial logit;
                                         422 for a bad link
    GET  /api/analyses/{id}/negbin       a Poisson test refitted as negative binomial (NB2, Stata's nbreg)
    GET  /api/analyses/{id}/hurdle[?dist=negbin]   a Poisson test refitted as a hurdle model (pscl's hurdle, a logit and a
                                         zero-truncated Poisson)
    GET  /api/analyses/{id}/zip[?inflate=vars&dist=negbin]  a Poisson test refitted as zero-inflated Poisson (Stata's
                                         zip) or negative binomial (zinb), the inflation a constant or on the test's
                                         variables; 422 for a bad inflate or dist
    GET  /api/analyses/{id}/huber        an OLS test refitted by Huber's M-estimator (statsmodels' RLM, rlm)
    GET  /api/analyses/{id}/gamma        an OLS test of an outcome above 0 refitted as a gamma GLM with a log link
                                         (Stata's glm, family(gamma) link(log)); 409 for Poisson or y <= 0
    GET  /api/analyses/{id}/ppml         an OLS test refitted by Poisson pseudo-maximum likelihood on its outcome
                                         untransformed (Stata's poisson, vce(robust), ppmlhdfe); 409 for Poisson or y < 0
    GET  /api/analyses/{id}/weighted?by=key   an OLS test refitted by weighted least squares, each unit weighted
                                         by a variable (regress [aweight=], lm(weights=)); 409 for a bad weight
    GET  /api/analyses/{id}/jackknife    jackknife SEs: CV3 over the test's clusters (summclust; Poisson too) and CR2 (clubSandwich; OLS), else HC3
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
                                         joint, cols: [{stat, df, p}], regimes: [{id, name, n, b}], lag, error}:
                                         the OLS test with every coefficient free across the groups and Chow's Wald
                                         tests (spreg's OLS_Regimes; its fixed effects left out); lag and error the
                                         same in the spatial lag and error models ({rho or lam, joint, cols, b} or
                                         {error}); 409 for Poisson
    GET  /api/analyses/{id}/mixed?group=province&method=reml&vc=model&x=0
                                         {id, unit, n, no_group, fe, group, plural, method, vc, terms: [{key, tf, role,
                                         b, se, p, b_ols}], sd_u, sd_e, icc, ll, ll_ols, lr, p_lr, n_groups, sizes, slope}:
                                         the test with a random intercept by group, its fixed effects left out. OLS
                                         (Stata's mixed, method reml or ml; vc=robust clusters b's errors by group, ML
                                         only); x: x's slope random too (slope: {terms, sd_u0, sd_u1, corr, lr, p_lr,
                                         groups: [{id, name, slope}]} or {error}); tests: Hausman and Mundlak; a
                                         0/1 outcome by melogit, method logit (sd_e, slope, tests None). Poisson
                                         (Stata's mepoisson, method aghq or laplace, or menbreg, nb, with alpha;
                                         sd_e, icc, tests None); 409 for a
                                         method not the model's, REML or x with vc=robust, x or robust with Poisson
    GET  /api/analyses/{id}/dispersion   {id, unit, n, k, df, fe, se, pearson, deviance: {stat, df, ratio, p},
                                         nb1: {dispersion, z, p}, nb2: {alpha, z, p}, ic}: overdispersion checks of
                                         a Poisson test (Stata's estat gof, AER::dispersiontest); 409 for OLS
    GET  /api/analyses/{id}/boxcox       {id, unit, n, tf, fe, theta, se, lo, hi, ll, at_bound, sigma, tests:
                                         [{theta, ll, chi2, p}], terms: [{key, tf, role, b}]}: the Box-Cox power of
                                         an OLS test's outcome as recorded (Stata's boxcox, model(lhsonly)) with LR
                                         tests of -1, 0 (log) and 1; 409 for Poisson or an outcome not above 0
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
                                         Exploratory: nothing is logged. A clustered specification on fewer
                                         than 11 clusters has its p null and the result a p_rule; show_p:
                                         true shows it anyway
    GET  /api/analyses/{id}/curve.csv    the last curve drawn for the test, as the viewer's CSV
    GET  /api/analyses/adjust?method=holm|bonferroni|by
                                         {method, name, m, adjusted: {id: [p per term]}}: Holm, Bonferroni or
                                         Benjamini-Yekutieli over the BH family; 422 for another method
    GET  /api/analyses/export.csv|md|json
                                         the whole log as the viewer exports it, with the BH-adjusted p
    POST /api/analyses/rerun             a JSON file as the body (one spec, a list, or an export): {job}; the
                                         result is {ran, ids, refused, message}
    GET  /api/analyses/{id}/data.csv     every value at the test's unit, with ids, names and centroids

A test that did not run, or whose data changed since, is refused with 409 by every per-test endpoint. A check on a
test whose fit has fewer than 10 residual degrees of freedom (n - k, or G - 1 when clustered) answers with its
p-values null and p_rule {df, min_df, withheld, text, values} (decision 2; anora.analysis.more.withhold_p).
A check that answers appends one check-viewed line to the log (its name, the test, its arguments and the SHA-256 of
the answer; once per result per server session; decision 7, anora.analysis.checkview), never a test or a statistic,
when the request would pass the write guard as a change (recordable); any other caller is served it and nothing written.
Jobs run one at a time on their own queue; GET /api/jobs/{id} reports them.
"""
from __future__ import annotations

import inspect
import json
from collections.abc import Callable
from functools import partial
from typing import Annotated, Any

from fastapi import Body, FastAPI, HTTPException, Query, Request
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse, Response
from starlette.concurrency import run_in_threadpool

from anora.analysis import checkview, more, nextchecks, registry, unit_names
from anora.analysis import jobs as jb
from anora.analysis.log import parse_id, read_log
from anora.stats.curve import curve_specs
from anora.stats.run import valid_spec

# What GET /units' resid is, as stats.models fits it (OLS's e = y - yhat; Poisson's Pearson residual), indexed by
# whether the test is Poisson: the residual map's legend says it.
RESID_WHAT = ("observed minus fitted", "Pearson residuals, (observed − fitted) / √fitted")
EXPORTS = {"csv": "text/csv; charset=utf-8", "md": "text/markdown; charset=utf-8", "json": "application/json"}


def _json(obj) -> JSONResponse:
    """obj as a JSON response; jb._plain makes numpy values plain and NaN or infinity a string."""
    return JSONResponse(jsonable_encoder(jb._plain(obj)))


def _file(text: str, media: str, name: str) -> Response:
    """text as a file download named `name`."""
    return Response(text.encode("utf-8"), media_type=media,
                    headers={"Content-Disposition": f'attachment; filename="{name}"'})


def cached_context(cache: jb.ContextCache | None):
    """(a copy of the Context, the codebook) from `cache`; 404 for a frame folder (no cache), 400 when
    the data is unreadable."""
    if cache is None:
        raise HTTPException(404, detail="conjectures belong to a project; this server is serving a frame folder")
    try:
        return cache.get()
    except (ValueError, OSError) as e:
        raise HTTPException(400, detail=f"the project's data could not be read: {e}") from None


def recordable(request: Request, session) -> bool:
    """True when a check's GET would pass the write guard as a change (anora.server.app.WriteGuard), X-Anora aside,
    which the page's reads do not send: this launch's cookie (session.holds), an Origin, when sent, that is the
    server's own, and a Sec-Fetch-Site, when sent, of same-origin. A GET is never guarded, so without this a browser
    with no key, another program or OS user, or another site's page could append check-viewed lines in the
    researcher's name (decision 7; anora.analysis.checkview)."""
    from anora.server.app import ALLOWED_HOSTS
    server = request.scope.get("server")
    port = server[1] if server else None
    origin = request.headers.get("origin")
    if origin is not None and origin.lower() not in {f"http://{h}:{port}" for h in ALLOWED_HOSTS}:
        return False
    if request.headers.get("sec-fetch-site", "same-origin") != "same-origin":
        return False
    return session is not None and session.holds(request.headers.get("cookie"), port)


def check_route(c: registry.Check, current, refit, viewed: checkview.Viewed | None = None, session=None):
    """The route of check c (GET /api/analyses/{id}/<c.key>): its declared route arguments as query parameters (int
    and float as such, the rest as text; a list comma-joined), c.pre's checks of them, the test read by current() (and
    compare's other test, which must be current too), c.post's checks, then refit with more.<c.fn>. A BadArg is a
    422; FastAPI reads the arguments from the function's __signature__. A result shown is recorded by `viewed` (a
    check-viewed line, decision 7: anora.analysis.checkview) with the arguments as asked, when the request is
    recordable with the launch's session."""
    ps = [p for p in c.params if p.route]
    sig = [inspect.Parameter("id_", inspect.Parameter.POSITIONAL_OR_KEYWORD, annotation=str),
           inspect.Parameter("request_", inspect.Parameter.POSITIONAL_OR_KEYWORD, annotation=Request)]
    for p in ps:
        t = {"int": int, "float": float}.get(p.kind, str)
        t = t | None if p.default is None else t
        sig.append(inspect.Parameter(p.name, inspect.Parameter.KEYWORD_ONLY, annotation=Annotated[t, Query(alias=p.alias)]
                                     if p.alias else t, default=inspect.Parameter.empty if p.default is registry.REQUIRED
                                     else p.default))

    def route(id_: str, request_: Request, **kw):
        try:
            if c.pre:
                c.pre(kw)
            asked = {p.name: kw[p.name] for p in ps}
            e, ctx = current(id_)
            if c.other:
                kw[c.other.name], _ = current(kw[c.other.name])
            if c.post:
                c.post(id_, e, kw)
        except registry.BadArg as err:
            raise HTTPException(422, detail=str(err)) from None
        out = refit(id_, e, ctx, getattr(more, c.fn), *(kw[p.name] for p in ps), name=c.fn)
        if viewed is not None and recordable(request_, session):
            viewed.shown(e["id"], c.key, asked, out.body)
        return out

    route.__signature__ = inspect.Signature(sig)
    route.__name__, route.__doc__ = c.key.replace("-", "_"), c.help
    return route


def add_more_analysis_routes(app: FastAPI, project_dir) -> list[Callable[[], None]]:
    """The endpoints above. project_dir: the project's folder, or None when serving a bare frame.
    Returns what stops their job queue."""
    # Its own queue: a long every-unit run or curve does not hold up a test in app.py's queue.
    queue = jb.Jobs("analysis-more")
    cache = jb.ContextCache(project_dir) if project_dir is not None else None
    context = partial(cached_context, cache)

    def current(id_: str):
        """The entry and a fresh Context, refused when the test did not run or its data changed."""
        ctx, _ = context()
        key = parse_id(id_)      # "rauf-3" stays a string, a v1 "12" becomes an int; junk is None (404)
        e = None if key is None else next((x for x in read_log(project_dir) if x.get("id") == key), None)
        if e is None:
            raise HTTPException(404, detail=f"no test #{id_} in the log")
        if e.get("error"):
            raise HTTPException(409, detail=f"test #{id_} did not run ({e['error']})")
        # A refit on changed data would not be the logged test: refuse rather than mislead.
        if jb.current_data_id(project_dir, ctx, e["spec"]) != e.get("dataId"):
            raise HTTPException(409, detail=f"the data changed since test #{id_} was run; run it again first")
        return e, ctx

    # Per-test routes call current(), then refit() with a more.<name>_of from anora.analysis.more (check_route).
    def refit(id_: str, e: dict, ctx, f, *args, name: str | None = None):
        """f(ctx, e, *args) as JSON, its ValueError a 409 naming the test (the shared tail of the routes below); its
        p-values withheld when the fit has too few residual df (more.withhold_p, by the check's name, f's own by
        default; compare's other test counts too)."""
        try:
            fits = [e, *[a for a in args if isinstance(a, dict) and "spec" in a]]
            return _json(more.withhold_p(ctx, f(ctx, e, *args), name or f.__name__, *fits))
        except ValueError as err:
            raise HTTPException(409, detail=f"test #{id_}: {err}") from None

    @app.get("/api/analyses/checks")
    def checks():
        """The check registry as the card's "All checks" and the palette read it (anora.analysis.registry)."""
        return registry.as_json()

    @app.get("/api/analyses/adjust")
    def adjust(method: str = "holm"):
        """The log's p-values adjusted by Holm, Bonferroni or Benjamini-Yekutieli; 422 for another method."""
        from anora.analysis.log import log_adjust
        context()
        try:
            return _json(log_adjust(project_dir, method))
        except ValueError as err:
            raise HTTPException(422, detail=str(err)) from None

    @app.get("/api/analyses/export.{fmt}")
    def export(fmt: str):
        """The whole log as CSV, Markdown or JSON, the BH-adjusted p included."""
        if fmt not in EXPORTS:
            raise HTTPException(404, detail=f"no export as {fmt!r}; the formats are csv, md and json")
        ctx, _ = context()
        log = read_log(project_dir)
        text = (more.log_csv(log, ctx.cuts) if fmt == "csv" else more.log_md(log, ctx.cuts) if fmt == "md"
                else more.log_json(log))
        return _file(text, EXPORTS[fmt], f"conjectures.{fmt}")

    @app.post("/api/analyses/rerun")
    async def rerun(request: Request):
        """Queue a rerun of the specs in an uploaded JSON file (one spec, a list, or an export)."""
        await run_in_threadpool(context)  # a first Context build is slow and blocking: off the event loop
        try:
            obj = json.loads((await request.body()).decode("utf-8-sig"))  # -sig: accept a BOM
        except (UnicodeDecodeError, json.JSONDecodeError) as e:
            raise HTTPException(422, detail=f"not a JSON file: {e}") from None

        def work():
            """Run the uploaded specifications again on the current Context."""
            ctx, _ = cache.get()
            return more.rerun(project_dir, ctx, obj)

        return {"job": queue.submit("rerun", work)}

    @app.get("/api/analyses/{id_}/plate")
    def plate(id_: str):
        """The plate's receipt facts and Next checks (a stale test too: its Next checks are none)."""
        from anora.analysis import prereg
        from anora.server.plan_routes import spec_keys
        ctx, _ = context()
        key = parse_id(id_)
        e = None if key is None else next((x for x in read_log(project_dir) if x.get("id") == key), None)
        if e is None:
            raise HTTPException(404, detail=f"no test #{id_} in the log")
        stale = not e.get("error") and jb.current_data_id(project_dir, ctx, e["spec"]) != e.get("dataId")
        e = unit_names.on_screen(ctx, e)             # the fragility rows' unit ids named, as GET /api/analyses does
        # a composite's parts too, as the Blind middleware checks GET /units, whose values the summary reads
        blinded = set(prereg.state(project_dir)["blinded"]) & spec_keys(e["spec"])
        return _json(nextchecks.plate(project_dir, ctx, e, stale=stale, blinded=blinded))

    @app.get("/api/analyses/{id_}/units")
    def units(id_: str):
        """The test's units in fit order with outcome, fitted value and residual (the residual map)."""
        e, ctx = current(id_)
        try:
            out = more.units_of(project_dir, ctx, e)
        except ValueError as err:
            raise HTTPException(409, detail=f"test #{id_} cannot be refitted: {err}") from None
        return _json({**out, "level": (ctx.level_of or {}).get(out["unit"]), "n": len(out["ids"]),
                      "std": more.std_resid(out["resid"]), "what": RESID_WHAT[e["spec"]["model"] == "poisson"]})

    # Every on-demand check's route, from its declaration (anora.analysis.registry): its arguments as query
    # parameters, the declaration's own checks of them (422), the test (and compare's other test) read by current().
    session = getattr(app.state, "session", None)        # the launch's (anora.server.token), which keeps what it recorded
    viewed = checkview.for_launch(session, project_dir) if project_dir is not None and session is not None else None
    for c in registry.CHECKS:
        app.get(f"/api/analyses/{{id_}}/{c.key}", name=c.key)(check_route(c, current, refit, viewed, session))

    @app.get("/api/analyses/{id_}/lag-code")
    def lag_code(id_: str, method: str = "gm", download: bool = False):
        """That spatial refit as a PySAL spreg script, as text or a file."""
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

    @app.post("/api/analyses/{id_}/every-unit")
    def every_unit(id_: str):
        """Queue the test at every unit where it can run, each logged as a re-run."""
        e, _ = current(id_)

        def work():
            """Run the test at every unit where it can run."""
            ctx, _ = cache.get()
            return more.every_unit(project_dir, ctx, e)

        return {"job": queue.submit("every-unit", work)}

    @app.post("/api/analyses/{id_}/curve")
    def curve(id_: str, body: Annotated[Any, Body()] = None):
        """Queue a specification curve over the ticked choices; refused above more.SC_MAX specs."""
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
        show_p = body.get("show_p", False)        # the p rule's "Show anyway" (more.curve)
        if not isinstance(show_p, bool):
            raise HTTPException(422, detail="show_p must be true or false")
        xi = body.get("x", 0)
        # bool is an int in Python: true must not pass as index 1.
        if isinstance(xi, bool) or not isinstance(xi, int) or not 0 <= xi < len(e["spec"]["x"]):
            raise HTTPException(422, detail=f"x must be the index of an explanatory variable, 0 to "
                                            f"{len(e['spec']['x']) - 1}")
        valid_spec(ctx, e["spec"])     # registers a composite's parts, which curve_specs looks up
        n = len(curve_specs(ctx, e, dims))
        if n > more.SC_MAX:
            raise HTTPException(422, detail=f"{n:,} specifications: more than {more.SC_MAX:,}, untick a choice")

        def work():
            """Fit every specification of the curve and save the result."""
            c, _ = cache.get()
            return more.curve(c, e, dims, xi, show_p, save_to=project_dir)   # saved withheld, whatever show_p

        return {"job": queue.submit("curve", work), "n_specs": n}

    @app.get("/api/analyses/{id_}/curve.csv")
    def curve_csv(id_: str):
        """The last curve drawn for the test, as CSV; 404 before one is drawn."""
        context()
        key = parse_id(id_)
        c = None if key is None else more.read_curve(project_dir, key)
        if c is None:
            raise HTTPException(404, detail=f"no specification curve drawn for test #{id_} yet")
        return _file(more.curve_csv(c), "text/csv; charset=utf-8", f"specification_curve_test_{key}.csv")

    @app.get("/api/analyses/{id_}/data.csv")
    def data_csv(id_: str):
        """Every value at the test's unit, with ids, names and centroids, as CSV."""
        e, ctx = current(id_)
        u = e["unit"]
        return _file(more.unit_csv(ctx, u), "text/csv; charset=utf-8", f"anora_test_{e['id']}_{u}.csv")

    return [queue.shutdown]
