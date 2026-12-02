"""Exploration (a project only; anora.analysis.explore):

    GET /api/explore?unit=U&x=K[&tfx=TF][&y=K2][&tfy=TF]   one variable's summary and histogram at a unit, or two
                                                           variables' pairs with Pearson's r and Spearman's rho;
                                                           no p-value. 422 for an unknown unit, variable or
                                                           transform; 403 for a planned outcome while blinded.
"""
from __future__ import annotations

from fastapi import FastAPI, HTTPException
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse

from anora.analysis import explore as ex
from anora.analysis import jobs as jb


def add_explore_routes(app: FastAPI, project_dir) -> None:
    cache = jb.ContextCache(project_dir) if project_dir is not None else None

    @app.get("/api/explore")
    def explore(unit: str, x: str, tfx: str = "none", y: str | None = None, tfy: str = "none"):
        if cache is None:
            raise HTTPException(404, detail="exploration belongs to a project; this server is serving a frame folder")
        try:
            ctx = cache.get()[0]
        except (ValueError, OSError) as e:
            raise HTTPException(400, detail=f"the project's data could not be read: {e}") from None
        try:
            return JSONResponse(jsonable_encoder(ex.explore(ctx, unit, x, tfx, y or None, tfy)))
        except ex.ExploreError as e:
            raise HTTPException(422, detail=str(e)) from None
