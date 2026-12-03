"""Referee rounds' endpoints (a project only; anora.analysis.rounds, anora.paper.rounds_report):

    GET  /api/rounds                         {rounds, open}: every round, its requests and answers, from the log
    POST /api/rounds                         {title}: open a round (409 while another is open)
    POST /api/rounds/close                   close the open round (409 when none is)
    POST /api/rounds/requests                {text, round?}: a request of the open round (or of round)
    POST /api/rounds/requests/{rid}/answer   {tests: [id], note?}: link logged tests to request rid
    GET  /api/rounds/report?format=md|tex    the response table

Each change is an event in the analysis log's hash chain; the answer is the event as written (its hash included).
"""
from __future__ import annotations

from pathlib import Path
from typing import Annotated, Any

from fastapi import Body, FastAPI, HTTPException
from fastapi.responses import Response

from anora.analysis import rounds as rd
from anora.analysis.log import parse_id
from anora.paper import rounds_report

MEDIA = {"md": "text/markdown; charset=utf-8", "tex": "text/plain; charset=utf-8"}


def add_rounds_routes(app: FastAPI, project_dir) -> None:
    """Register the endpoints above. project_dir: the project's folder, or None for a bare frame."""
    root = Path(project_dir) if project_dir is not None else None

    def need() -> Path:
        """The project folder, or 404 when a bare frame folder is served."""
        if root is None:
            raise HTTPException(404, detail="rounds belong to a project; this server is serving a frame folder")
        return root

    def guarded(fn, *args):
        """fn(*args), a RoundError as 409 (a round in the wrong state) or 422 (a bad request)."""
        try:
            return fn(*args)
        except rd.RoundError as e:
            raise HTTPException(409 if isinstance(e, rd.RoundState) else 422, detail=str(e)) from None

    def obj(body) -> dict:
        """The body as a dict, or 422."""
        if not isinstance(body, dict):
            raise HTTPException(422, detail="send a JSON object")
        return body

    @app.get("/api/rounds")
    def get_rounds():
        """Every round with its requests and answers, and which is open."""
        return rd.state(need())

    @app.post("/api/rounds")
    def open_round(body: Annotated[Any, Body()]):
        """Open a round; 409 while another is open."""
        return guarded(rd.open_round, need(), obj(body).get("title"))

    @app.post("/api/rounds/close")
    def close_round():
        """Close the open round; 409 when none is."""
        return guarded(rd.close_round, need())

    @app.post("/api/rounds/requests")
    def request(body: Annotated[Any, Body()]):
        """Add a referee's request to the open round (or to `round`)."""
        b = obj(body)
        return guarded(rd.add_request, need(), b.get("text"), b.get("round"))

    @app.post("/api/rounds/requests/{rid}/answer")
    def answer(rid: str, body: Annotated[Any, Body()]):
        """Link logged tests to request rid as its answer."""
        b = obj(body)
        tests = b.get("tests") or []
        if not isinstance(tests, list) or any(parse_id(t) is None for t in tests):
            raise HTTPException(422, detail="tests is a list of test ids")
        # parse_id: "rauf-3" stays a string, a v1 "12" becomes an int, as the log stores them.
        return guarded(rd.answer, need(), rid, [parse_id(t) for t in tests], b.get("note") or "")

    @app.get("/api/rounds/report")
    def report(format: str = "md"):
        """The response table as Markdown or LaTeX."""
        if format not in MEDIA:
            raise HTTPException(422, detail=f"no report as {format!r}; the formats are md and tex")
        return Response(guarded(rounds_report.render, need(), format).encode("utf-8"), media_type=MEDIA[format])
