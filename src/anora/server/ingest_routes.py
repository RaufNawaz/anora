"""The dataset endpoints for every kind of file (anora.ingest): tables (CSV, Excel, Stata), points, rasters,
values on other polygons and lines.

    GET  /api/datasets
            every recipe with its match counts and its checks
    POST /api/datasets?filename=NAME[&sheet=S]
            the raw file as the body (a shapefile as one .zip holding its .shp, .shx, .dbf, .prj):
            stored as build/sources/uploads/<sha256>.<ext>, and a preview:
            {filename, sha256, size, format, kind ("table" | "raster" | "polygons" | "lines"), key
             (proposed), columns, rows (first 20), n_rows, sheets and sheet (Excel), layers and crs
             (polygons and lines), raster ({width, height, bands, dtype, crs, cell, bounds, nodata,
             resolution})}. A .gpkg, .geojson or .zip is "lines" when every feature is a LineString or
             MultiLineString, otherwise "polygons".
            A table with latitude and longitude columns is imported as points: the preview cannot know.
            400 when the file is not what its name says (a CSV named .xlsx), 422 when it is but cannot
            be used (a CSV that is not UTF-8, duplicate column names).
    POST /api/datasets/fetch
            {url, sheet}: the file at an http(s) address downloaded once (anora.ingest.table.fetch_url:
            cached under uploads/web, its URL, publisher and licence recorded for sources.tsv) and
            stored as an upload; returns what POST /api/datasets returns, with the url. 502 when it
            cannot be downloaded.
    GET  /api/catalog
            the public tables (anora.catalog) whose keys hold this project's units: [{id, title,
            publisher, licence, licence_url, redistributable, url, page, countries, provider, level,
            key, by, example, description, verified}]
    POST /api/datasets/{key}/add
            {kind, sha256 + filename of an upload (omitted: the dataset's own file), sheet, and the
             kind's options}; points, rasters and polygons have no matching step, so this returns the
             import's checks directly:
               table     level, key_column, by ("code" | "name"), parent_column, columns
                         (returns the match table: rows, unresolved, ...)
               points    lat, lon, urban_column, displacement ("none" | "dhs"), max_outside,
                         value_column, value_stat ("sum" | "mean")
               raster    stat ("mean" | "sum"), band, negatives_valid, weights_sha256 + weights_filename
               polygons  id_column, extensive [..], intensive [..], layer,
                         polygons_sha256 + polygons_filename (when the values are a separate table)
               bridged   crosswalk (its key), key_column, by ("code" | "name"), extensive [..],
                         intensive [..], weights ("area" | "population:COLUMN"); matched to the
                         crosswalk's old units like a table (rows, unresolved; PUT .../verdicts)
               lines     measures ["density", "distance", "buffer:2", ...] (default density and
                         distance), filter ("highway=primary,trunk"), population ("DATASET.COLUMN",
                         weighting the buffer share), layer
            -> {key, kind, rows ([] but for tables), unresolved, checks, failed, layer, left_out,
                dropped, columns (the codebook rows: name, modelled, method, ...)}
    POST /api/datasets/{key}/match
            the page's match step: /add with kind "table" (the body's kind is ignored)
    PUT  /api/datasets/{key}/verdicts
            {verdicts: [{source_key, source_parent, unit_id or null}]}: one person's verdict per row,
            saved in matches/<key>.tsv, all or none; {rows, unresolved}
    PUT  /api/datasets/{key}/names
            {title, labels: {column: label}} (either left out: unchanged; "" clears): written into the
            recipe; the dataset as GET /api/datasets lists it
    POST /api/datasets/{key}/import
            replays any kind's recipe with the saved verdicts; what /add returns
    GET  /api/datasets/{key}/layer/{column}?level=N | ?level=hex
            {id: value or null} for every unit at level N, or every hexagon; any kind of dataset
            (a table only at its own level: 404 at another, hexagons included).

Writes are made one at a time (project.WRITE, the library's own lock) and pass app.py's WriteGuard; errors in
what was asked are 400 or 404 with the reason, never a traceback.
"""
from __future__ import annotations

import hashlib
import os
import shutil
import tempfile
from functools import partial
from pathlib import Path
from typing import Annotated

import pandas as pd
from fastapi import Body, FastAPI, HTTPException, Request
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse, Response
from starlette.concurrency import run_in_threadpool
from starlette.routing import Route

from anora import catalog, fetch, graph
from anora import project as anora_project

SHA256_LEN = 64
FETCH_DEADLINE_S = 15 * 60       # POST /api/datasets/fetch: the whole download, beside the body cap


def project_or_404(proj):
    """The project, or 404 when a bare frame folder is served (proj None)."""
    if proj is None:
        raise HTTPException(404, detail="datasets belong to a project; this server is serving a frame folder")
    return proj


def add_ingest_routes(app: FastAPI, proj, index, max_body: int) -> None:
    """Register the endpoints above. `proj`: the project (None when serving a bare frame folder);
    `index`: app.py's FrameIndex (the units of each level)."""
    from anora.ingest import crosswalk, interpolate, lines, points, raster
    from anora.ingest import recipe as rc
    from anora.ingest.layers import HEX
    from anora.ingest.table import (
        FormatError,
        IngestError,
        dataset_key,
        detect_kind,
        fetch_url,
        preview,
        read_table,
        safe_filename,
        sheet_names,
    )

    # Imported here, not at the top: app.py imports this module, so a top-level import would be circular.
    from anora.server.app import _f, _json_bytes, etag_of, tagged_response

    # Recipes, matches/<key>.tsv and layers are read, changed and rewritten: one writer at a time, the lock the
    # library's own writers hold too.
    write_lock = anora_project.WRITE

    need_project = partial(project_or_404, proj)

    def answered(fn, *args, **kwargs):
        """fn(...), a project error (IngestError and FormatError are ones) turned into 400 with its message."""
        try:
            return fn(*args, **kwargs)
        except anora_project.ProjectError as e:
            raise HTTPException(400, detail=str(e)) from None

    def guarded(fn, *args, **kwargs):
        """answered(fn, ...) under the write lock."""
        with write_lock:
            return answered(fn, *args, **kwargs)

    def need_dataset(key: str):
        """The dataset's recipe, or 404 naming why it cannot be read."""
        try:
            return rc.read_recipe(need_project(), key)
        except IngestError as e:
            raise HTTPException(404, detail=str(e)) from None

    def tagged_json(request: Request, obj) -> Response:
        """obj as JSON with its ETag (304 when the client has it)."""
        body = _json_bytes(jsonable_encoder(obj))
        return tagged_response(request, (body, etag_of(body)), "application/json")

    @app.get("/api/datasets")
    def datasets(request: Request):
        """Every recipe with its match counts and checks."""
        p = need_project()
        # Not under the write lock, which an import holds for minutes: recipes and matches are written atomically.
        return tagged_json(request, answered(lambda: [rc.describe(p, k) for k in rc.list_keys(p)]))  # broken: 400

    def upload_path(sha, filename, what="") -> tuple[str, Path]:
        """(safe name, path) of an earlier upload; the strict hex check keeps the path inside uploads_dir."""
        if not isinstance(sha, str) or len(sha) != SHA256_LEN or any(c not in "0123456789abcdef" for c in sha) \
                or not filename:
            raise HTTPException(400, detail=f"{what}sha256 must be an upload's 64-character hash, with its filename")
        try:
            name = safe_filename(str(filename))
        except IngestError as e:
            raise HTTPException(400, detail=str(e)) from None
        path = need_project().uploads_dir / f"{sha}{Path(name).suffix.lower()}"
        if not path.is_file():
            raise HTTPException(404, detail=f"no upload {sha} with the extension of {name!r}")
        return name, path

    def describe_file(path: Path, name: str, sheet: str | None) -> dict:
        """The upload's preview: kind, format, and columns and first rows, sheets, layers or raster facts."""
        kind, fmt = detect_kind(name)
        out = {"format": fmt, "kind": kind, "columns": [], "rows": [], "n_rows": 0, "sheets": None, "sheet": None,
               "layers": None, "crs": None, "raster": None}
        if kind == "raster":
            out["raster"] = raster.describe_raster(path, name)
            return out
        if kind == "polygons":
            gdf = interpolate.read_polygons(path, name)
            df = pd.DataFrame(gdf.drop(columns="geometry"))
            out.update(layers=interpolate.layers_of(path), crs=gdf.crs.to_string() if gdf.crs is not None else None)
            # The extension cannot tell lines from polygons; only the geometries can.
            if len(gdf) and gdf.geom_type.isin(["LineString", "MultiLineString"]).all():
                out["kind"] = "lines"
        else:
            if fmt == "xlsx":
                out["sheets"] = sheet_names(path, name)
                out["sheet"] = sheet or out["sheets"][0]
            df = read_table(path, fmt, name, sheet)
        out.update(columns=[str(c) for c in df.columns], rows=preview(df), n_rows=len(df))
        return out

    async def upload(request: Request):
        """Store the raw body as uploads/<sha256><ext> and return its preview (POST /api/datasets)."""
        p = need_project()
        filename = request.query_params.get("filename")
        if not filename:
            raise HTTPException(400, detail="give the file's name: ?filename=NAME")
        try:
            name = safe_filename(filename)
            detect_kind(name)  # refuse an unknown extension before reading the body
        except IngestError as e:
            raise HTTPException(400, detail=str(e)) from None
        p.uploads_dir.mkdir(parents=True, exist_ok=True)
        # Streamed to a part file beside its destination: os.replace is atomic, the body never in memory.
        fd, tmp = tempfile.mkstemp(dir=p.uploads_dir, suffix=".part")
        h, size = hashlib.sha256(), 0

        def take(f, chunk: bytes) -> None:
            """Hash and write one chunk (blocking work, so run off the event loop)."""
            h.update(chunk)
            f.write(chunk)

        try:
            with os.fdopen(fd, "wb") as f:
                async for chunk in request.stream():
                    await run_in_threadpool(take, f, chunk)
                    size += len(chunk)
            if size == 0:
                raise HTTPException(400, detail="the upload is empty")
            dest = p.uploads_dir / f"{h.hexdigest()}{Path(name).suffix.lower()}"  # named by content
            os.replace(tmp, dest)
        finally:
            Path(tmp).unlink(missing_ok=True)  # removes the part file after a failure
        try:
            # Reading a large table or raster blocks: off the event loop.
            body = await run_in_threadpool(describe_file, dest, name, request.query_params.get("sheet"))
        except FormatError as e:
            raise HTTPException(400, detail=str(e)) from None
        except IngestError as e:
            raise HTTPException(422, detail=str(e)) from None
        return JSONResponse(jsonable_encoder({"filename": name, "sha256": h.hexdigest(), "size": size,
                                              "key": dataset_key(name), **body}))

    # A plain Starlette route: the handler reads the body as a stream, which FastAPI would not parse.
    app.router.routes.append(Route("/api/datasets", upload, methods=["POST"]))

    @app.get("/api/catalog")
    def catalog_entries():
        """The public tables known to link to this project's units (anora.catalog)."""
        return JSONResponse(catalog.for_project(need_project()))

    @app.post("/api/datasets/fetch")
    def fetch_upload(body: Annotated[dict, Body()]):
        """Download {url} (cached, pinned by SHA-256, its source recorded) and return what an upload returns."""
        p = need_project()
        url = str(body.get("url") or "").strip()
        # Not under the write lock: a download can take minutes, and fetch.download writes atomically.
        try:
            path = fetch_url(p, url, max_bytes=max_body, deadline_s=FETCH_DEADLINE_S, **catalog.provenance(url))
        except fetch.FetchError as e:
            raise HTTPException(502, detail=str(e)) from None
        except anora_project.ProjectError as e:          # IngestError is one
            raise HTTPException(400, detail=str(e)) from None
        name, digest = path.name, fetch.sha256_file(path)
        dest = p.uploads_dir / f"{digest}{path.suffix.lower()}"   # where /add and /match look for an upload
        if not dest.is_file():
            with anora_project.atomic_write(dest) as tmp:   # never a half-copied upload for /add to read
                shutil.copyfile(path, tmp)
        try:
            described = describe_file(dest, name, body.get("sheet"))
        except FormatError as e:
            raise HTTPException(400, detail=str(e)) from None
        except IngestError as e:
            raise HTTPException(422, detail=str(e)) from None
        return JSONResponse(jsonable_encoder({"filename": name, "sha256": digest, "size": path.stat().st_size,
                                              "key": dataset_key(name), "url": url, **described}))

    def result(res) -> dict:
        """An import's result as the page shows it, with the codebook rows."""
        r = res.recipe
        return {"key": r.key, "kind": r.kind, "rows": res.rows, "unresolved": len(res.unresolved),
                "checks": res.checks, "failed": res.failed, "layer": res.layer is not None,
                "left_out": res.left_out, "dropped": res.dropped, "columns": r.columns}

    def second_file(body: dict, role: str, r) -> tuple[str | None, Path | None]:
        """A second file (raster weights, polygons): a new upload, else the recipe's, else (None, None)."""
        if body.get(f"{role}_sha256") is not None:
            return upload_path(body[f"{role}_sha256"], body.get(f"{role}_filename"), f"{role}_")
        if r is not None and r.options.get(f"{role}_file"):
            return r.options[f"{role}_file"], rc.role_path(proj, r, role)
        return None, None

    def as_list(v, what: str) -> list[str]:
        """A list of column names from the body ([] when absent), or 400."""
        if v is None:
            return []
        if not isinstance(v, list) or not all(isinstance(x, str) for x in v):
            raise HTTPException(400, detail=f"{what} must be a list of column names")
        return v

    @app.post("/api/datasets/{key}/add")
    def add(key: str, body: Annotated[dict, Body()]):
        """Import a dataset of any kind; its checks, or the match table for a table or bridged file."""
        p = need_project()
        kind = body.get("kind")
        if kind not in rc.KINDS:
            raise HTTPException(400, detail=f"kind must be one of {', '.join(rc.KINDS)}")
        old = rc.read_recipe(p, key) if rc.recipe_path(p, key).is_file() else None  # re-adding
        if body.get("sha256") is not None:
            name, path = upload_path(body["sha256"], body.get("filename"))
        elif old is not None:
            name, path = old.file, guarded(rc.pinned, p, rc.source_path(p, old), old.sha256, f"dataset {key}")
        else:
            raise HTTPException(404, detail=f"no dataset {key!r}: give sha256 and filename of an upload")
        sheet = body.get("sheet")
        try:
            if kind == "table":
                if not isinstance(body.get("columns"), list | None):
                    raise TypeError("columns as a list")
                job = partial(rc.add_dataset, p, path, key=key, level=int(body["level"]),
                              key_column=str(body["key_column"]), by=str(body.get("by", "name")),
                              parent_column=str(body.get("parent_column") or ""), columns=body.get("columns"),
                              filename=name, sheet=sheet)
            elif kind == "points":
                job = partial(points.add_points, p, path, key=key, lat=str(body["lat"]), lon=str(body["lon"]),
                              filename=name, sheet=sheet, urban_column=str(body.get("urban_column") or ""),
                              displacement=str(body.get("displacement") or "none"),
                              max_outside=int(body.get("max_outside") or 0),
                              value_column=str(body.get("value_column") or ""),
                              value_stat=str(body.get("value_stat") or "sum"))
            elif kind == "raster":
                wname, wpath = second_file(body, "weights", old)
                job = partial(raster.add_raster, p, path, key=key, stat=str(body.get("stat") or "mean"),
                              band=int(body.get("band") or 1), weights=wpath, weights_filename=wname,
                              negatives_valid=bool(body.get("negatives_valid", False)), filename=name)
            elif kind == "bridged":
                job = partial(crosswalk.add_bridged, p, path, key=key, crosswalk=str(body["crosswalk"]),
                              key_column=str(body["key_column"]), by=str(body.get("by", "name")),
                              extensive=as_list(body.get("extensive"), "extensive"),
                              intensive=as_list(body.get("intensive"), "intensive"),
                              weights=str(body.get("weights") or "area"), filename=name, sheet=sheet)
            elif kind == "lines":
                job = partial(lines.add_lines, p, path, key=key,
                              measures=as_list(body.get("measures"), "measures") or None,
                              filter=str(body.get("filter") or ""), population=str(body.get("population") or ""),
                              layer=body.get("layer") or None, filename=name)
            else:
                pname, ppath = second_file(body, "polygons", old)
                job = partial(interpolate.add_polygons, p, path, key=key, id_column=str(body["id_column"]),
                              extensive=as_list(body.get("extensive"), "extensive"),
                              intensive=as_list(body.get("intensive"), "intensive"), polygons=ppath,
                              polygons_filename=pname, layer=body.get("layer") or None, filename=name, sheet=sheet)
        except (KeyError, TypeError, ValueError) as e:  # a missing or malformed field: 400 naming it
            raise HTTPException(400, detail=f"a {kind} import needs {e}: see the request's fields") from None
        res = guarded(job)     # outside the try: an error inside the import is not the request's
        if res.layer is not None:
            graph.note_built(p, f"dataset:{key}")
        return JSONResponse(jsonable_encoder(result(res)))

    @app.post("/api/datasets/{key}/match")
    def match(key: str, body: Annotated[dict, Body()]):
        """The page's match step (web/src/Data.tsx): a table import, the same code path as /add."""
        return add(key, {**body, "kind": "table"})

    @app.put("/api/datasets/{key}/verdicts")
    def verdicts(key: str, body: Annotated[dict, Body()]):
        """Save a person's verdicts (confirm a unit, or null to reject); the rows and how many are left."""
        p = need_project()
        need_dataset(key)
        items = body.get("verdicts")
        if not isinstance(items, list) or not all(isinstance(v, dict) and "source_key" in v and "unit_id" in v
                                                  for v in items):
            raise HTTPException(400, detail="verdicts must be a list of {source_key, source_parent, unit_id} "
                                            "(unit_id null rejects the key)")
        _, left = guarded(rc.set_verdicts, p, key, [
            (str(v["source_key"]), None if v["unit_id"] is None else str(v["unit_id"]),
             None if v.get("source_parent") is None else str(v["source_parent"])) for v in items])
        return JSONResponse(jsonable_encoder({"rows": list(rc.read_matches(p, key).values()), "unresolved": left}))

    @app.put("/api/datasets/{key}/names")
    def names(key: str, body: Annotated[dict, Body()]):
        """Set the dataset's title and its columns' labels; the dataset as the list shows it."""
        p = need_project()
        need_dataset(key)
        title, labels = body.get("title"), body.get("labels")
        if not (title is None or isinstance(title, str)) or not (labels is None or isinstance(labels, dict) and all(
                isinstance(v, str) for v in labels.values())):
            raise HTTPException(400, detail="title must be text, and labels {column: text}")
        guarded(rc.set_names, p, key, title=title, labels=labels)
        return JSONResponse(jsonable_encoder(rc.describe(p, key)))

    @app.post("/api/datasets/{key}/import")
    def import_(key: str):
        """Replay the recipe with the saved verdicts; what /add returns."""
        p = need_project()
        need_dataset(key)
        res = guarded(rc.replay, p, key)
        if res.layer is not None:        # tell `anora rebuild` this step is up to date
            graph.note_built(p, f"dataset:{key}")
        return JSONResponse(jsonable_encoder(result(res)))

    @app.get("/api/datasets/{key}/layer/{column}")
    def layer(key: str, column: str, level: str, request: Request):
        """{id: value or null} for one column over every unit at a level, or every hexagon (level=hex)."""
        p = need_project()
        r = need_dataset(key)
        if column not in r.column_names:
            raise HTTPException(404, detail=f"dataset {key} has no column {column!r}; it has {', '.join(r.column_names)}")
        # level is a str in the signature so that "hex" can be asked for.
        if level == HEX:
            lv, ids = HEX, index.hex_ids
        else:
            try:
                lv = int(level)
            except ValueError:
                raise HTTPException(400, detail=f"level must be a level number or {HEX!r}, not {level!r}") from None
            if lv not in index.levels:
                raise HTTPException(404, detail=f"no level {lv}; the levels are {', '.join(map(str, index.levels))}")
            ids = [u["unit_id"] for u in index.by_level.get(lv, [])]
        try:
            values = rc.layer_values(p, r, column, lv, ids)
        except (ValueError, FileNotFoundError) as e:      # a table at another level, or no layer
            raise HTTPException(404, detail=str(e)) from None
        body = _json_bytes({u: _f(v) for u, v in values.items()})   # str keys, float or None values: already JSON
        return tagged_response(request, (body, etag_of(body)), "application/json")
