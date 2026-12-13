"""The co-author review sheet in the app (a project only; anora.analysis.review):

    GET /api/review?git=REF | ?since=HASH   what was added to the analysis log and the match verdicts since a git
                                            commit (ORIG_HEAD after a pull) or a line of the log: {md, diverged,
                                            chain_ok, added, verdicts}. 422 when the point cannot be read (not a
                                            git repository, an unknown commit, a hash not in the log).
"""
from __future__ import annotations

from fastapi import FastAPI
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse

from anora.analysis import review as rv
from anora.server.common import answering, need_project


def add_review_routes(app: FastAPI, project_dir) -> None:
    """Register GET /api/review. project_dir: the project's folder, or None for a bare frame."""
    @app.get("/api/review")
    def review(git: str | None = None, since: str | None = None):
        """What changed in the log and the verdicts since a commit or a log line, as Markdown and counts."""
        need_project(project_dir, "the review sheet belongs to a project")
        with answering(rv.ReviewError, malformed=True):
            r = rv.review(project_dir, ref=git or None, since=since or None)  # empty: none
        return JSONResponse(jsonable_encoder({"md": rv.to_md(r), "diverged": r["diverged"], "chain_ok": r["chain"][0],
                                              "added": len(r["added"]), "verdicts": len(r["verdicts"])}))
