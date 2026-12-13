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
from anora.analysis.log import LOG, parse_id, read_log
from anora.paper import prereg_report
from anora.workbench.variables import blinded_with_code

MEDIA = {"md": "text/markdown; charset=utf-8", "tex": "text/plain; charset=utf-8", "osf": "text/markdown; charset=utf-8",
         "json": "application/json"}
BLIND_LIMIT = 1_000_000          # a test's body is a few kB; while blinding is on, a larger one is refused
# The second part of every path why() can refuse: any other request passes without reading plan.toml or the log.
GUARDED = {"layers", "datasets", "explore", "lisa", "power", "paper", "analyses"}


class Blind:
    """Outcome blinding, as an ASGI middleware inside the host and write guards."""

    def __init__(self, app, root: Path):
        """Wrap the ASGI app for the project at root."""
        self.app, self.root = app, root
        self._seen = None        # (plan.toml's and the log's mtime, size and inode, the outcomes the plan blinds then)

    def blinded(self) -> set:
        """pr.state(root)["blinded"], reading plan.toml and the log again only when one of them changed."""
        try:
            ps = (self.root / pr.PLAN).stat()
        except FileNotFoundError:
            return set()                                   # no plan, nothing blinded
        log = self.root / LOG
        ls = log.stat() if log.is_file() else None
        key = (ps.st_mtime_ns, ps.st_size, ps.st_ino, ls and (ls.st_mtime_ns, ls.st_size, ls.st_ino))
        if self._seen is None or self._seen[0] != key:
            plan = pr.read_plan(self.root)
            # As pr.state: the planned outcomes while blind = true, until the seal (the log's seal line).
            self._seen = (key, set(pr.outcomes(plan)) if plan and plan["blind"] and not pr._events(self.root) else set())
        out = self._seen[1]
        # Not cached: a code file's text, which blinds the variables it makes, changes neither file.
        return blinded_with_code(self.root, out) if out else set()

    def why(self, method: str, parts: list[str], body, query: dict | None = None) -> str | None:
        """The 403 message when the request would show a planned outcome while blinding is on, else None."""
        if body is None and (len(parts) < 2 or parts[1] not in GUARDED):
            return None
        blinded = self.blinded()  # empty once sealed or when blind = false
        if not blinded:
            return None
        msg = ("outcome blinding is on until the plan is sealed: {} is a planned outcome (the plan's blind = true; "
               "`anora plan seal` lifts it)")
        if method == "GET" and len(parts) == 4 and parts[1] == "layers":                     # /api/layers/k/c
            # A column named "value" is the dataset's one variable and goes by the dataset's key.
            hit = parts[3] if parts[3] in blinded else parts[2] if parts[3] == "value" and parts[2] in blinded else None
            return None if hit is None else msg.format(hit)
        if method == "GET" and len(parts) == 5 and parts[1] == "datasets" and parts[3] == "layer":
            hit = parts[4] if parts[4] in blinded else parts[2] if parts[4] == "value" and parts[2] in blinded else None
            return None if hit is None else msg.format(hit)
        # Variables named in the query: x (a list for power and oaxaca), y, per, the weight w, the counts a and b
        # (segregation), the 0/1 variable by (oaxaca) and the controls c ("key:tf").
        if method == "GET" and parts[1:] in (["explore"], ["lisa"], ["power"], ["explore", "correlogram"],
                                             ["explore", "bygroup"], ["explore", "inequality"],
                                             ["explore", "segregation"], ["explore", "oaxaca"], ["explore", "rates"]):
            q = query or {}
            cs = {v.partition(":")[0] for v in q.get("c", "").split(",")}
            listed = parts[1] == "power" or parts[1:] == ["explore", "oaxaca"]
            xs = {v.partition(":")[0] for v in q.get("x", "").split(",")} if listed else {q.get("x")}
            asked = xs | {q.get(k) for k in ("y", "per", "w", "a", "b", "by")} | cs
            if "composite" in asked:                 # built from parts this query does not name: fail closed
                return msg.format("a composite (it may hold one)")
            hit = sorted(asked & blinded)
            return msg.format(", ".join(hit)) if hit else None
        if method == "GET" and parts[1:] in (["explore", "correlations"], ["explore", "describe"], ["explore", "scale"],
                                                 ["explore", "clusters"]):
            asked = set((query or {}).get("keys", "").split(","))
            if "composite" in asked:
                return msg.format("a composite (it may hold one)")
            hit = sorted(asked & blinded)
            return msg.format(", ".join(hit)) if hit else None
        if method == "GET" and parts[1:] in (["paper", "sumstats"], ["paper", "quantiles"], ["paper", "spatial"], ["paper", "checks"]):          # the data's values, not logged ones
            # These name logged tests by id: check every variable their specs use.
            keys = [parse_id(x.strip()) for x in (query or {}).get("ids", "").split(",") if x.strip()]
            hit = sorted({k for e in read_log(self.root) if e.get("id") in keys for k in pr.spec_keys(e["spec"])} & blinded)
            return msg.format(", ".join(hit)) if hit else None
        # data.csv holds every variable at the unit, so it is refused outright.
        if method == "GET" and len(parts) == 4 and parts[1] == "analyses" and parts[3] == "data.csv":
            return msg.format("every variable at the unit, the planned outcomes among them,")
        if len(parts) == 4 and parts[1] == "analyses" and parts[3] in ("units", "every-unit", "curve", "curve.csv", "lm", "diagnostics",
                                                                   "predictions", "sensitivity", "boxcox", "wildboot", "avplot", "dfbeta", "predictive",
                                                                   "dispersion", "correlogram", "dominance", "regimes", "mixed", "lincom", "equivalence", "compare", "spline", "joint", "interaction", "iv", "weighted", "permutation", "negbin", "zip", "hurdle", "logit", "huber", "gamma", "ppml", "jackknife", "tobit", "lag", "lag-code", "quantile", "residual-lisa", "gwr"):
            # /api/analyses/{id}/<view>: these show the data's values, so check the test's own variables.
            key = parse_id(parts[2])
            e = next((x for x in read_log(self.root) if x.get("id") == key), None)
            asked = set() if e is None else pr.spec_keys(e["spec"])
            if parts[3] == "compare":                  # the other test's variables too
                other = parse_id((query or {}).get("with", ""))
                o = next((x for x in read_log(self.root) if x.get("id") == other), None)
                asked |= set() if o is None else pr.spec_keys(o["spec"])
            if parts[3] in ("iv", "weighted"):         # the instruments and the weight are named by the query, not the test
                asked |= {k for k in (query or {}).get("z" if parts[3] == "iv" else "by", "").split(",") if k}
                if blinded and "composite" in asked:
                    return msg.format("a composite (it may hold one)")
            hit = sorted(asked & blinded)
            return msg.format(", ".join(hit)) if hit else None
        # A posted spec (a conjecture, or a rerun file): any key it names.
        if body is not None:
            hit = sorted(pr.spec_keys(body) & blinded)
            return msg.format(", ".join(hit)) if hit else None
        return None

    async def __call__(self, scope, receive, send):
        """Check the request; 403 with the reason, else pass it on (a read body replayed to the app)."""
        path = scope.get("path", "")
        # The plan's own routes stay open: blinding must not stop the plan being read or sealed.
        if scope["type"] != "http" or not path.startswith("/api/") or path.startswith("/api/plan"):
            await self.app(scope, receive, send)
            return
        parts, body, chunks = path.strip("/").split("/"), None, []
        head = {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in scope.get("headers", [])}
        # Only these two take specs in the body; reading it consumes it, so it is replayed below.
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
            if unread and await run_in_threadpool(lambda: bool(self.blinded())):
                why = (f"outcome blinding is on until the plan is sealed, and a body over {BLIND_LIMIT:,} bytes "
                       "cannot be checked for a planned outcome; send fewer specifications at a time")
            else:
                # why() reads plan.toml and the log: blocking file reads, kept off the event loop.
                why = await run_in_threadpool(self.why, scope["method"], parts, body, query)
        except anora_project.ProjectError as e:
            why = f"outcome blinding cannot be checked: {e}"           # fail closed
        if why is not None:
            await JSONResponse({"detail": why}, status_code=403)(scope, receive, send)
            return
        if chunks:
            pending = list(chunks)

            async def replay():
                """The body chunks already read, then the rest of the request from receive."""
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
        """The project folder, or 404 when a bare frame folder is served."""
        if root is None:
            raise HTTPException(404, detail="a plan belongs to a project; this server is serving a frame folder")
        return root

    def context():
        """A copy of the project's Context (call need() first: cache is None without a project)."""
        try:
            return cache.get()[0]
        except (ValueError, OSError) as e:
            raise HTTPException(400, detail=f"the project's data could not be read: {e}") from None

    def guarded(fn, *args):
        """fn(*args), a PlanError as 404 (no plan), 409 (wrong state) or 422 (a bad plan)."""
        try:
            return fn(*args)
        except pr.PlanError as e:
            code = 404 if isinstance(e, pr.NoPlan) else 409 if isinstance(e, pr.PlanState) else 422
            raise HTTPException(code, detail=str(e)) from None

    def body_of(st) -> JSONResponse:
        """st as JSON, numpy values made plain."""
        return JSONResponse(jsonable_encoder(jb._plain(st)))

    def event(ev: dict) -> dict:
        """The log event without the plan copied into it, and the plan's state after it."""
        return {"event": {k: v for k, v in ev.items() if k != "plan"}, "state": pr.state(root)}

    @app.get("/api/plan")
    def get_plan():
        """The plan, its state, and which planned tests are still to run."""
        need()
        plan, st = guarded(pr.read_plan, root), guarded(pr.state, root)
        # Nothing is pending before the seal, or while plan.toml differs from what was sealed.
        todo, done = guarded(pr.pending, root) if st["sealed"] and not st["modified"] else ([], [])
        return body_of({"plan": plan, "state": st, "pending": [t["id"] for t in todo], "done": done})

    @app.put("/api/plan")
    def put_plan(body: Annotated[Any, Body()]):
        """Replace the draft plan, each spec checked as a conjecture is; 409 once sealed."""
        need()
        plan = guarded(pr.replace_plan, root, context(), body)
        return body_of({"plan": plan, "state": pr.state(root)})

    @app.post("/api/plan/seal")
    def seal():
        """Seal the plan: a "plan-sealed" line in the log, which lifts blinding."""
        need()
        return body_of(event(guarded(pr.seal, root, context())))

    @app.post("/api/plan/amend")
    def amend(body: Annotated[Any, Body()]):
        """Amend a sealed plan with a reason, logged as an event."""
        need()
        if not isinstance(body, dict):
            raise HTTPException(422, detail="send {reason, plan?}")
        return body_of(event(guarded(pr.amend, root, body.get("reason"), context(), body.get("plan"))))

    @app.post("/api/plan/run")
    def run():
        """Queue each planned test not yet run as planned, one job each."""
        need()
        todo, done = guarded(pr.pending, root)
        context()

        def work(t):
            """Run and log one planned test on the data as it is when the job starts."""
            e = pr.run_one(root, cache.get()[0], t)
            if "refused" in e:
                raise ValueError(e["refused"])
            return {"id": e["id"], "plan_id": t["id"], "error": e.get("error")}

        return {"jobs": [{"plan_id": t["id"], "job": queue.submit("plan", work, t)} for t in todo], "done": done}

    @app.get("/api/plan/report")
    def report(format: str = "md"):
        """The deviations report as Markdown or LaTeX."""
        need()
        if format not in ("md", "tex"):
            raise HTTPException(422, detail=f"no report as {format!r}; the formats are md and tex")
        text = guarded(prereg_report.render, root, format)
        return Response(text.encode("utf-8"), media_type=MEDIA[format])

    @app.get("/api/plan/export")
    def export(format: str = "osf"):
        """The plan for a registry, as OSF's template or JSON; nothing is uploaded."""
        need()
        make = {"osf": pr.export_osf, "json": pr.export_json}.get(format)
        if make is None:
            raise HTTPException(422, detail=f"no export as {format!r}; the formats are osf and json")
        text = guarded(make, root)
        name = "preregistration_osf.md" if format == "osf" else "plan.json"
        return Response(text.encode("utf-8"), media_type=MEDIA[format],
                        headers={"Content-Disposition": f'attachment; filename="{name}"'})

    return [queue.shutdown]
