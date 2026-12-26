"""The problem report's route (PLAN_1_0 0.5; anora.report):

    POST /api/report    {"renderer", "theme", "basemap", "hexagons", ...}: the page's renderer and settings
                        (anora.report.PAGE_FIELDS; any other field is dropped, so the AI key or the person's CSS
                        never enters it) -> {"text": the report, names redacted}

It reads the project and the settings folder and writes nothing, so a read-only project answers it too (app.py's
READ_POSTS). Settings > About shows the whole text in a read-only box; Save and Copy happen in the page. The text is
sent nowhere.
"""
from __future__ import annotations

from pathlib import Path
from typing import Annotated, Any

from fastapi import Body, FastAPI

from anora import report


def add_report_routes(app: FastAPI, path: Path) -> None:
    """POST /api/report on the served folder (a project, or a frame folder: then the report names no project)."""

    @app.post("/api/report")
    def problem_report(body: Annotated[dict[str, Any] | None, Body()] = None):
        """The problem report's text for this server's folder and the page's settings."""
        return {"text": report.build(path, page=report.page_fields(body or {}))}
