"""The pre-registration endpoints (a project only; anora.analysis.prereg):

    GET  /api/plan                    {plan (null when none), state, pending (ids of planned tests not yet run as
                                      planned; [] before the seal), done}
    PUT  /api/plan                    the whole plan {title, authors, known, blind, tests: [{id?, statement, spec}]},
                                      only while unsealed (409 after): each spec checked as a conjecture is (422 with
                                      the reason); returns {plan, state}
    POST /api/plan/seal               {event, state}: the "plan-sealed" line as written to the log
    POST /api/plan/amend              {reason, plan?}: plan as in PUT, or plan.toml as edited on disk; {event, state}
    POST /api/plan/run                {jobs: [{plan_id, job}], done}: each planned test not yet run, one job each
                                      (GET /api/jobs/{job}); 409 before the seal or when plan.toml was edited by hand
    GET  /api/plan/report?format=md|tex       the deviations report
    GET  /api/plan/export?format=osf|json     the plan for a registry (OSF's secondary-data template or plain
                                              JSON); Anora uploads nothing

Outcome blinding (blind = true in the plan, until the seal): the layer endpoints, /api/explore, /api/lisa and the analysis
endpoints that return values refuse (403) those of the planned outcomes, and a test that uses one is refused; exposures and
covariates stay open. Nothing in the data changes, only what is shown.
"""
from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path
from typing import Annotated, Any
from urllib.parse import parse_qsl

from fastapi import Body, FastAPI, HTTPException
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse, Response
from starlette.concurrency import run_in_threadpool
from starlette.middleware import Middleware

from anora import project as anora_project
from anora.analysis import jobs as jb
from anora.analysis import prereg as pr
from anora.analysis.log import parse_id, read_log
from anora.paper import prereg_report

MEDIA = {"md": "text/markdown; charset=utf-8", "tex": "text/plain; charset=utf-8", "osf": "text/markdown; charset=utf-8",
         "json": "application/json"}
BLIND_LIMIT = 1_000_000          # a test's body is a few kB; while blinding is on, a larger one is refused


def _keys(obj) -> set:
    """Every value of a "key" field, and every string in a "composite" list, anywhere in a JSON body."""
    out = set()
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k == "key" and isinstance(v, str):
                out.add(v)
            elif k == "composite" and isinstance(v, list):
                out.update(x for x in v if isinstance(x, str))
            out |= _keys(v)
    elif isinstance(obj, list):
        for v in obj:
            out |= _keys(v)
    return out


class Blind:
    """Outcome blinding, as an ASGI middleware inside the host and write guards."""

    def __init__(self, app, root: Path):
        self.app, self.root = app, root

    def why(self, method: str, parts: list[str], body, query: dict | None = None) -> str | None:
        blinded = set(pr.state(self.root)["blinded"])
        if not blinded:
            return None
        msg = ("outcome blinding is on until the plan is sealed: {} is a planned outcome (the plan's blind = true; "
               "`anora plan seal` lifts it)")
        if method == "GET" and len(parts) == 4 and parts[1] == "layers":                     # /api/layers/k/c
            hit = parts[3] if parts[3] in blinded else parts[2] if parts[3] == "value" and parts[2] in blinded else None
            return None if hit is None else msg.format(hit)
        if method == "GET" and len(parts) == 5 and parts[1] == "datasets" and parts[3] == "layer":
            hit = parts[4] if parts[4] in blinded else parts[2] if parts[4] == "value" and parts[2] in blinded else None
            return None if hit is None else msg.format(hit)
        if method == "GET" and parts[1:] in (["explore"], ["lisa"], ["power"], ["explore", "correlogram"],
                                             ["explore", "bygroup"]):
            q = query or {}
            cs = {v.partition(":")[0] for v in q.get("c", "").split(",")}
            xs = {v.partition(":")[0] for v in q.get("x", "").split(",")} if parts[1] == "power" else {q.get("x")}
            asked = xs | {q.get("y"), q.get("per")} | cs
            if "composite" in asked:                 # built from parts this query does not name: fail closed
                return msg.format("a composite (it may hold one)")
            hit = sorted(asked & blinded)
            return msg.format(", ".join(hit)) if hit else None
        if method == "GET" and parts[1:] in (["explore", "correlations"], ["explore", "describe"]):
            asked = set((query or {}).get("keys", "").split(","))
            if "composite" in asked:
                return msg.format("a composite (it may hold one)")
            hit = sorted(asked & blinded)
            return msg.format(", ".join(hit)) if hit else None
        if method == "GET" and parts[1:] in (["paper", "sumstats"], ["paper", "quantiles"], ["paper", "spatial"], ["paper", "checks"]):          # the data's values, not logged ones
            keys = [parse_id(x.strip()) for x in (query or {}).get("ids", "").split(",") if x.strip()]
            hit = sorted({k for e in read_log(self.root) if e.get("id") in keys for k in _keys(e["spec"])} & blinded)
            return msg.format(", ".join(hit)) if hit else None
        if method == "GET" and len(parts) == 4 and parts[1] == "analyses" and parts[3] == "data.csv":
            return msg.format("every variable at the unit, the planned outcomes among them,")
        if len(parts) == 4 and parts[1] == "analyses" and parts[3] in ("units", "every-unit", "curve", "curve.csv", "lm", "diagnostics",
                                                                   "predictions", "sensitivity", "wildboot", "avplot", "dfbeta", "predictive",
                                                                   "dispersion", "correlogram", "dominance", "regimes", "lincom", "equivalence", "compare", "spline", "joint", "interaction", "iv", "weighted", "permutation", "negbin", "zip", "hurdle", "logit", "huber", "jackknife", "tobit", "lag", "lag-code", "quantile", "residual-lisa", "gwr"):
            key = parse_id(parts[2])
            e = next((x for x in read_log(self.root) if x.get("id") == key), None)
            asked = set() if e is None else _keys(e["spec"])
            if parts[3] == "compare":                  # the other test's variables too
                other = parse_id((query or {}).get("with", ""))
                o = next((x for x in read_log(self.root) if x.get("id") == other), None)
                asked |= set() if o is None else _keys(o["spec"])
            if parts[3] in ("iv", "weighted"):         # the instruments and the weight are named by the query, not the test
                asked |= {k for k in (query or {}).get("z" if parts[3] == "iv" else "by", "").split(",") if k}
                if blinded and "composite" in asked:
                    return msg.format("a composite (it may hold one)")
            hit = sorted(asked & blinded)
            return msg.format(", ".join(hit)) if hit else None
        if body is not None:
            hit = sorted(_keys(body) & blinded)
            return msg.format(", ".join(hit)) if hit else None
        return None

    async def __call__(self, scope, receive, send):
        path = scope.get("path", "")
        if scope["type"] != "http" or not path.startswith("/api/") or path.startswith("/api/plan"):
            await self.app(scope, receive, send)
            return
        parts, body, chunks = path.strip("/").split("/"), None, []
        head = {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in scope.get("headers", [])}
        posted = scope["method"] == "POST" and path in ("/api/conjectures", "/api/analyses/rerun")
        if posted and head.get("content-length", "").isdigit() and int(head["content-length"]) <= BLIND_LIMIT:
            more = True
            while more:
                m = await receive()
                chunks.append(m)
                more = m.get("more_body", False) and m["type"] == "http.request"
            try:
                body = json.loads(b"".join(m.get("body", b"") for m in chunks).decode("utf-8-sig"))
            except (UnicodeDecodeError, json.JSONDecodeError):
                body = None              # the route says what is wrong with it
        unread = posted and not chunks           # too large (or no length) to read: cannot be checked
        try:
            query = dict(parse_qsl(scope.get("query_string", b"").decode("latin-1")))
            if unread and await run_in_threadpool(lambda: bool(pr.state(self.root)["blinded"])):
                why = (f"outcome blinding is on until the plan is sealed, and a body over {BLIND_LIMIT:,} bytes "
                       "cannot be checked for a planned outcome; send fewer specifications at a time")
            else:
                why = await run_in_threadpool(self.why, scope["method"], parts, body, query)
        except anora_project.ProjectError as e:
            why = f"outcome blinding cannot be checked: {e}"           # fail closed
        if why is not None:
            await JSONResponse({"detail": why}, status_code=403)(scope, receive, send)
            return
        if chunks:
            pending = list(chunks)

            async def replay():
                return pending.pop(0) if pending else await receive()

            await self.app(scope, replay, send)
            return
        await self.app(scope, receive, send)


def add_plan_routes(app: FastAPI, project_dir) -> list[Callable[[], None]]:
    """The endpoints above and outcome blinding. project_dir: the project's folder, or None when serving a bare
    frame. Returns what stops their job queue."""
    root = Path(project_dir) if project_dir is not None else None
    queue = jb.Jobs("plan")
    cache = jb.ContextCache(root) if root is not None else None
    if root is not None:
        # Appended, not add_middleware (which puts it outermost): the host and write guards run first.
        app.user_middleware.append(Middleware(Blind, root=root))

    def need():
        if root is None:
            raise HTTPException(404, detail="a plan belongs to a project; this server is serving a frame folder")
        return root

    def context():
        try:
            return cache.get()[0]
        except (ValueError, OSError) as e:
            raise HTTPException(400, detail=f"the project's data could not be read: {e}") from None

    def guarded(fn, *args):
        try:
            return fn(*args)
        except pr.PlanError as e:
            code = 404 if isinstance(e, pr.NoPlan) else 409 if isinstance(e, pr.PlanState) else 422
            raise HTTPException(code, detail=str(e)) from None

    def body_of(st) -> JSONResponse:
        return JSONResponse(jsonable_encoder(jb._plain(st)))

    def event(ev: dict) -> dict:
        return {"event": {k: v for k, v in ev.items() if k != "plan"}, "state": pr.state(root)}

    @app.get("/api/plan")
    def get_plan():
        need()
        plan, st = guarded(pr.read_plan, root), guarded(pr.state, root)
        todo, done = guarded(pr.pending, root) if st["sealed"] and not st["modified"] else ([], [])
        return body_of({"plan": plan, "state": st, "pending": [t["id"] for t in todo], "done": done})

    @app.put("/api/plan")
    def put_plan(body: Annotated[Any, Body()]):
        need()
        plan = guarded(pr.replace_plan, root, context(), body)
        return body_of({"plan": plan, "state": pr.state(root)})

    @app.post("/api/plan/seal")
    def seal():
        need()
        return body_of(event(guarded(pr.seal, root, context())))

    @app.post("/api/plan/amend")
    def amend(body: Annotated[Any, Body()]):
        need()
        if not isinstance(body, dict):
            raise HTTPException(422, detail="send {reason, plan?}")
        return body_of(event(guarded(pr.amend, root, body.get("reason"), context(), body.get("plan"))))

    @app.post("/api/plan/run")
    def run():
        need()
        todo, done = guarded(pr.pending, root)
        context()

        def work(t):
            e = pr.run_one(root, cache.get()[0], t)
            if "refused" in e:
                raise ValueError(e["refused"])
            return {"id": e["id"], "plan_id": t["id"], "error": e.get("error")}

        return {"jobs": [{"plan_id": t["id"], "job": queue.submit("plan", work, t)} for t in todo], "done": done}

    @app.get("/api/plan/report")
    def report(format: str = "md"):
        need()
        if format not in ("md", "tex"):
            raise HTTPException(422, detail=f"no report as {format!r}; the formats are md and tex")
        text = guarded(prereg_report.render, root, format)
        return Response(text.encode("utf-8"), media_type=MEDIA[format])

    @app.get("/api/plan/export")
    def export(format: str = "osf"):
        need()
        make = {"osf": pr.export_osf, "json": pr.export_json}.get(format)
        if make is None:
            raise HTTPException(422, detail=f"no export as {format!r}; the formats are osf and json")
        text = guarded(make, root)
        name = "preregistration_osf.md" if format == "osf" else "plan.json"
        return Response(text.encode("utf-8"), media_type=MEDIA[format],
                        headers={"Content-Disposition": f'attachment; filename="{name}"'})

    return [queue.shutdown]
