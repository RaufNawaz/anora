"""The dataset endpoints for every kind of file (anora.ingest): Excel sheets, points, rasters and
values on other polygons, beside the table matching of app.py's add_dataset_routes.

    POST /api/datasets?filename=NAME[&sheet=S][&encoding=E&delimiter=D&decimal=M][&layer=L]
            the raw file as the body (a shapefile as one .zip holding its .shp, .shx, .dbf, .prj):
            stored as build/sources/uploads/<sha256>.<ext>, and a preview:
            {filename, sha256, size, format, kind ("table" | "raster" | "polygons" | "lines"), key
             (proposed), columns, rows (first 20), n_rows, sheets and sheet (Excel), dialect (CSV:
             {encoding, delimiter, decimal, found}: the reading asked for, or else the one anora.ingest.table.sniff
             proposes, and the sentence naming what it found), layers, layer (the one whose columns are listed:
             the one asked for, else the first) and crs (polygons and lines),
             raster ({width, height, bands, dtype, crs, cell, bounds, nodata, resolution})}. A .gpkg,
             .geojson or .zip is "lines" when every feature is a LineString or MultiLineString, otherwise
             "polygons". A CSV that fits no reading, or not the one asked for, is 422 with the reason.
            A table with latitude and longitude columns is imported as points: the preview cannot know.
            400 when the file is not what its name says (a CSV named .xlsx), 422 when it is but cannot
            be used (a CSV that is not UTF-8, duplicate column names).
            This route is registered ahead of app.py's own POST /api/datasets (which reads CSV and
            .dta only), so it serves that URL; the response is a superset of the old one.
    POST /api/datasets/{key}/add
            {kind, sha256 + filename of an upload (omitted: the dataset's own file), sheet, and the
             kind's options}; points, rasters and polygons have no matching step, so this returns the
             import's checks directly:
               table     level, key_column, by ("code" | "name"), parent_column, columns, and a CSV's
                         encoding, delimiter, decimal (recorded in the recipe; absent: UTF-8, commas, a point)
                         (returns what /match returns: rows, unresolved, ...)
               points    lat, lon, urban_column, displacement ("none" | "dhs"), max_outside,
                         value_column, value_stat ("sum" | "mean"), encoding, delimiter, decimal
               raster    stat ("mean" | "sum"), band, negatives_valid, weights_sha256 + weights_filename
               polygons  id_column, extensive [..], intensive [..], layer,
                         polygons_sha256 + polygons_filename (when the values are a separate table),
                         and that table's encoding, delimiter, decimal (a CSV)
               bridged   crosswalk (its key), key_column, by ("code" | "name"), extensive [..],
                         intensive [..], weights ("area" | "population:COLUMN"), encoding, delimiter,
                         decimal (a CSV); matched to the
                         crosswalk's old units like a table (rows, unresolved; PUT .../verdicts)
               lines     measures ["density", "distance", "buffer:2", ...] (default density and
                         distance), filter ("highway=primary,trunk"), population ("DATASET.COLUMN",
                         weighting the buffer share), layer
            -> {key, kind, rows ([] but for tables), unresolved, checks, failed, layer, left_out,
                dropped, columns (the codebook rows: name, modelled, method, ...)}
    GET  /api/datasets/{key}/layer/{column}?level=N | ?level=hex
            {id: value or null} for every unit at level N, or every hexagon; any kind of dataset
            (a table only at its own level).

    GET  /api/datasets/{key}/parents
            {parents: [{source_parent, rows, mapped, choices: [{unit_id, name, turns_exact}]}], maps}: each
            parent value of a table that names no unit one level up and still has keys to decide, with
            every row a mapping would turn exact (anora.ingest.recipe.parent_proposals; decision 18), and
            the mappings recorded (read_parent_maps)
    POST /api/datasets/{key}/parents
            {source_parent, unit_id}: one keystroke maps that value for this file, recorded as one
            verdict with its author and rows in matches/<key>.parents.json
            -> {verdict, rows (the match rows it turned exact), unresolved, parents, maps}
    DELETE /api/datasets/{key}/parents?source_parent=V
            undoes it: {rows (to decide again, with their suggestions), unresolved, parents, maps}

    GET  /api/datasets/usage
            {datasets: {key: {tests: [{id, hidden, via}], planned, needed_by, made_from, retired, discard}},
             discarded: [manifest]}: what holds each dataset (anora.ingest.remove.usage; ids only, never a
            value), discard the reason it cannot be discarded (null: it can), and each discard Undo can put back
    DELETE /api/datasets/{key}
            discards an import no logged test used (decision 5): its files moved to build/discarded/<date>/<key>/
            -> the manifest; 409 naming the tests, planned tests and datasets that hold it
    POST /api/datasets/{key}/retire
            hides a dataset a test used from the pickers, every file kept (recipes/retired.tsv) -> its row; 409
            when nothing holds it (it is discarded instead) or it is retired already
    POST /api/datasets/{key}/restore[?folder=build/discarded/<date>/<key>]
            puts back the discard in folder (a row's Undo), else un-retires it, else puts its last discard back
            byte-identical -> {restored: "retired" | "discarded", ...}; 404 when there is nothing to put back,
            409 when a dataset of that key was added since or a file cannot be moved

    GET  /api/datasets/health
            {datasets: [{key, kind, layer, retired, keys, checks, modelled, measured, not_stated, tests, stale}],
             stale_error}: each dataset's keys by verdict, checks by result, modelled columns with their method,
            the logged tests that read it and those of them now stale (anora.ingest.health; ids and counts only)
    PUT  /api/datasets/{key}/codebook
            {column, fields: {label, unit, direction, year, caveat, count, population, native_level, rate,
             modelled, method}} (any of them; null clears one): written to recipes/<key>.toml, the record
            (anora.ingest.recipe.edit_codebook) -> {column (its entry), changed, stale (the ids of the logged
            tests that read the dataset and now show as run on data changed since; the log is never rewritten)};
            400 naming what cannot be changed (a flag the importer sets, a level the project lacks), 404 for no
            such dataset

POST /api/datasets/{key}/import (app.py) replays any kind's recipe. Every write passes app.py's
WriteGuard (an upload over its limit gets too_large's 413, naming `anora data add`); errors in what was asked are 400 or 404 with the reason, never a traceback.
"""
from __future__ import annotations

import hashlib
import math
import os
import tempfile
import threading
from functools import partial
from pathlib import Path
from typing import Annotated
from urllib.parse import parse_qs

import pandas as pd
from fastapi import Body, FastAPI, HTTPException, Request
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool
from starlette.routing import Route

from anora import graph
from anora import project as anora_project

SHA256_LEN = 64


def project_or_404(proj):
    """The project, or 404 when a bare frame folder is served (proj None)."""
    if proj is None:
        raise HTTPException(404, detail="datasets belong to a project; this server is serving a frame folder")
    return proj


def megabytes(n: int) -> str:
    """A size as the page says it (web/src/format.ts, megabytes): MB of 2**20 bytes, rounded up to one decimal so a
    file over the limit never reads as the limit; under 1 MB, in bytes."""
    if n < 2**20:
        return f"{n:,} bytes"
    return f"{math.ceil(n * 10 / 2**20) / 10:,.1f}".removesuffix(".0") + " MB"


def too_large(name: str, size: int, limit: int) -> str:
    """The 413 for an upload (POST /api/datasets) over `limit` bytes, in the words the page uses before it sends one
    (web/src/DropZone.tsx, tooLarge): the limit and the way forward. `anora data add` (anora.cli, cmd_data_add) reads
    the file where it is: no body, so no limit, though it copies the file into build/sources/datasets/ and reads a
    table whole into memory, as the preview does. The desktop app runs Anora as a sidecar with no anora command
    (desktop/sidecar/anora_sidecar.py; build_sidecar.sh removes the console scripts), so there the file is made smaller."""
    return (f"{name or 'The file'} is {megabytes(size)}, over the {megabytes(limit)} limit for a file added in the page. Add it from "
            f"where it is on disk with the command anora data add <path to {name or 'the file'}> --project <the "
            "project folder> (a table also needs --level and --key; anora data add --help lists every option): the "
            "command has no size limit, though it copies the file into the project and reads a table whole into "
            f"memory. The desktop app has no anora command: there, make the file smaller than {megabytes(limit)} "
            "(only the rows and columns the study needs; a raster cropped to the study area).")


def upload_too_large(scope, size: int, limit: int) -> str:
    """too_large for the upload request `scope` (its ?filename=, the last part of it only), for app.py's WriteGuard."""
    name = parse_qs(scope.get("query_string", b"").decode("latin-1")).get("filename", [""])[0]
    return too_large(Path(name.replace("\\", "/")).name, size, limit)


def add_ingest_routes(app: FastAPI, proj, index) -> None:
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
        dialect_of,
        preview,
        read_table,
        safe_filename,
        sheet_names,
        sniff,
    )

    # Imported here, not at the top: app.py imports this module, so a top-level import would be circular.
    from anora.server.app import _f, _json_bytes, etag_of, tagged_response

    # One writer at a time: these routes and app.py's dataset routes (/match, /verdicts, /import) rewrite the same
    # recipes and matches/<key>.tsv, so they share app.py's lock (it registers its routes first).
    write_lock = getattr(app.state, "dataset_write_lock", None) or threading.Lock()

    need_project = partial(project_or_404, proj)

    def guarded(fn, *args, lock=write_lock, **kwargs):
        """fn(...) under the write lock, a format or project error turned into 400 with its message."""
        with lock:
            try:
                return fn(*args, **kwargs)
            except FormatError as e:
                raise HTTPException(400, detail=str(e)) from None
            except anora_project.ProjectError as e:          # IngestError is one
                raise HTTPException(400, detail=str(e)) from None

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

    def describe_file(path: Path, name: str, sheet: str | None, asked: dict | None = None,
                      layer: str | None = None) -> dict:
        """The upload's preview: kind, format, and columns and first rows, sheets, a CSV's reading (`asked`, else the
        one sniff proposes), layers (the columns of `layer`, else the first) or raster facts."""
        kind, fmt = detect_kind(name)
        out = {"format": fmt, "kind": kind, "columns": [], "rows": [], "n_rows": 0, "sheets": None, "sheet": None,
               "layers": None, "layer": None, "crs": None, "raster": None, "dialect": None}
        if kind == "raster":
            out["raster"] = raster.describe_raster(path, name)
            return out
        if kind == "polygons":
            layers = interpolate.layers_of(path)
            if layer and layer not in (layers or []):
                raise IngestError(f"{name} has no layer {layer!r}; its layers are {', '.join(map(repr, layers or []))}")
            gdf = interpolate.read_polygons(path, name, layer or None)
            df = pd.DataFrame(gdf.drop(columns="geometry"))
            out.update(layers=layers, layer=layer or (layers[0] if layers else None),
                       crs=gdf.crs.to_string() if gdf.crs is not None else None)
            # The extension cannot tell lines from polygons; only the geometries can.
            if len(gdf) and gdf.geom_type.isin(["LineString", "MultiLineString"]).all():
                out["kind"] = "lines"
        else:
            if fmt == "xlsx":
                out["sheets"] = sheet_names(path, name)
                out["sheet"] = sheet or out["sheets"][0]
            dialect = None
            if fmt == "csv":
                if any((asked or {}).values()):
                    dialect = dialect_of(**asked)
                    found = f"Read as {dialect.words()}, as chosen."
                else:
                    dialect, found = sniff(path.read_bytes(), name)
                out["dialect"] = {"encoding": dialect.encoding, "delimiter": dialect.delimiter,
                                  "decimal": dialect.decimal, "found": found}
            df = read_table(path, fmt, name, sheet, *([dialect] if dialect else []))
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
        try:
            with os.fdopen(fd, "wb") as f:
                async for chunk in request.stream():
                    h.update(chunk)
                    f.write(chunk)
                    size += len(chunk)
            if size == 0:
                raise HTTPException(400, detail="the upload is empty")
            dest = p.uploads_dir / f"{h.hexdigest()}{Path(name).suffix.lower()}"  # named by content
            os.replace(tmp, dest)
        finally:
            Path(tmp).unlink(missing_ok=True)  # removes the part file after a failure
        try:
            # Reading a large table or raster blocks: off the event loop.
            body = await run_in_threadpool(describe_file, dest, name, request.query_params.get("sheet"),
                                           {k: request.query_params.get(k) for k in ("encoding", "delimiter", "decimal")},
                                           request.query_params.get("layer"))
        except FormatError as e:
            raise HTTPException(400, detail=str(e)) from None
        except IngestError as e:
            raise HTTPException(422, detail=str(e)) from None
        return JSONResponse(jsonable_encoder({"filename": name, "sha256": h.hexdigest(), "size": size,
                                              "key": dataset_key(name), **body}))

    # A plain Starlette route: the handler reads the body as a stream, which FastAPI would not parse.
    app.router.routes.append(Route("/api/datasets", upload, methods=["POST"]))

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

    def reading(body: dict) -> dict:
        """A CSV's encoding, delimiter and decimal from the body (each None when absent: anora.ingest.recipe.reading)."""
        return {k: (None if body.get(k) is None else str(body[k])) for k in ("encoding", "delimiter", "decimal")}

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
                res = guarded(rc.add_dataset, p, path, key=key, level=int(body["level"]),
                              key_column=str(body["key_column"]), by=str(body.get("by", "name")),
                              parent_column=str(body.get("parent_column") or ""), columns=body.get("columns"),
                              filename=name, sheet=sheet, **reading(body))
            elif kind == "points":
                res = guarded(points.add_points, p, path, key=key, lat=str(body["lat"]), lon=str(body["lon"]),
                              filename=name, sheet=sheet, urban_column=str(body.get("urban_column") or ""),
                              displacement=str(body.get("displacement") or "none"),
                              max_outside=int(body.get("max_outside") or 0),
                              value_column=str(body.get("value_column") or ""),
                              value_stat=str(body.get("value_stat") or "sum"), **reading(body))
            elif kind == "raster":
                wname, wpath = second_file(body, "weights", old)
                res = guarded(raster.add_raster, p, path, key=key, stat=str(body.get("stat") or "mean"),
                              band=int(body.get("band") or 1), weights=wpath, weights_filename=wname,
                              negatives_valid=bool(body.get("negatives_valid", False)), filename=name)
            elif kind == "bridged":
                res = guarded(crosswalk.add_bridged, p, path, key=key, crosswalk=str(body["crosswalk"]),
                              key_column=str(body["key_column"]), by=str(body.get("by", "name")),
                              extensive=as_list(body.get("extensive"), "extensive"),
                              intensive=as_list(body.get("intensive"), "intensive"),
                              weights=str(body.get("weights") or "area"), filename=name, sheet=sheet,
                              **reading(body))
            elif kind == "lines":
                res = guarded(lines.add_lines, p, path, key=key,
                              measures=as_list(body.get("measures"), "measures") or None,
                              filter=str(body.get("filter") or ""), population=str(body.get("population") or ""),
                              layer=body.get("layer") or None, filename=name)
            else:
                pname, ppath = second_file(body, "polygons", old)
                res = guarded(interpolate.add_polygons, p, path, key=key, id_column=str(body["id_column"]),
                              extensive=as_list(body.get("extensive"), "extensive"),
                              intensive=as_list(body.get("intensive"), "intensive"), polygons=ppath,
                              polygons_filename=pname, layer=body.get("layer") or None, filename=name, sheet=sheet,
                              **reading(body))
        except (KeyError, TypeError, ValueError) as e:  # a missing or malformed field: 400 naming it
            raise HTTPException(400, detail=f"a {kind} import needs {e}: see the request's fields") from None
        if res.layer is not None:
            graph.note_built(p, f"dataset:{key}")
        return JSONResponse(jsonable_encoder(result(res)))

    @app.get("/api/datasets/{key}/layer/{column}")
    def layer(key: str, column: str, level: str, request: Request):
        """{id: value or null} for one column over every unit at a level, or every hexagon (level=hex)."""
        p = need_project()
        try:
            r = rc.read_recipe(p, key)
        except IngestError as e:
            raise HTTPException(404, detail=str(e)) from None
        if column not in r.column_names:
            raise HTTPException(404, detail=f"dataset {key} has no column {column!r}; it has {', '.join(r.column_names)}")
        # level is a str in the signature so that "hex" can be asked for.
        if level == HEX:
            ids = [str(c) for c in index.frame.crosswalk["h3_id"]]
        else:
            try:
                lv = int(level)
            except ValueError:
                raise HTTPException(400, detail=f"level must be a level number or {HEX!r}, not {level!r}") from None
            if lv not in index.levels:
                raise HTTPException(404, detail=f"no level {lv}; the levels are {', '.join(map(str, index.levels))}")
            if r.kind == "table" and lv != r.level:
                raise HTTPException(404, detail=f"dataset {key} is at level {r.level}, not {lv}")
            ids = [u["unit_id"] for u in index.by_level.get(lv, [])]
        path = rc.layer_path(p, key)
        if not path.is_file():
            raise HTTPException(404, detail=f"dataset {key} has no layer: it is not imported or a check FAILed")
        df = pd.read_parquet(path, columns=["unit_id", column])
        have = {str(u): _f(v) for u, v in zip(df["unit_id"], df[column], strict=True)}
        body = _json_bytes({u: have.get(u) for u in ids})   # str keys, float or None values: already JSON
        return tagged_response(request, (body, etag_of(body)), "application/json")

    def mappable(key: str):
        """The project, after a 404 when dataset `key` has no recipe."""
        p = need_project()
        try:
            rc.read_recipe(p, key)
        except IngestError as e:
            raise HTTPException(404, detail=str(e)) from None
        return p

    # The parents routes rewrite matches/<key>.tsv, as app.py's verdicts route does: they take its lock (write_lock).
    match_lock = write_lock

    def parents_after(p, key: str, rows: list[dict]) -> dict:
        """What a mapping or its undo returns: the rows it changed, the keys left, the values to map."""
        saved = rc.read_matches(p, key)
        return {"rows": rows, "unresolved": sum(1 for v in saved.values() if v["how"] in ("unmatched", "ambiguous")),
                "parents": rc.parent_proposals(p, key), "maps": rc.read_parent_maps(p, key)}

    @app.get("/api/datasets/{key}/parents")
    def parents(key: str):
        """The parent values a person can map, each with the rows a mapping would turn exact (decision 18)."""
        p = mappable(key)
        return JSONResponse(jsonable_encoder({"parents": guarded(rc.parent_proposals, p, key, lock=match_lock),
                                              "maps": guarded(rc.read_parent_maps, p, key, lock=match_lock)}))

    @app.post("/api/datasets/{key}/parents")
    def map_parent(key: str, body: Annotated[dict, Body()]):
        """One keystroke: map the file's parent value to a unit one level up, recorded as one verdict."""
        p = mappable(key)
        sp, unit = body.get("source_parent"), body.get("unit_id")
        if not isinstance(sp, str) or not sp or not isinstance(unit, str) or not unit:
            raise HTTPException(400, detail="source_parent and unit_id (a unit one level up) are required")

        def do():
            """The mapping and what follows from it, under one hold of the lock."""
            verdict, rows, _ = rc.map_parent(p, key, sp, unit)
            return {"verdict": verdict, **parents_after(p, key, rows)}

        return JSONResponse(jsonable_encoder(guarded(do, lock=match_lock)))

    @app.delete("/api/datasets/{key}/parents")
    def unmap_parent(key: str, source_parent: str):
        """Undo the mapping of one parent value; the rows it decided are to decide again."""
        p = mappable(key)
        return JSONResponse(jsonable_encoder(guarded(
            lambda: parents_after(p, key, rc.unmap_parent(p, key, source_parent)), lock=match_lock)))

    # Discard, retire and restore move recipes and matches/<key>.tsv, so they take app.py's lock too.
    from anora.ingest import remove as rm

    def removal(fn, key: str):
        """fn(project, key) under the lock: 404 for no such dataset or discard, 409 when its state refuses it."""
        p = need_project()
        with match_lock:
            try:
                return JSONResponse(jsonable_encoder(fn(p, key)))
            except rm.Refused as e:
                raise HTTPException(409, detail=str(e)) from None
            except IngestError as e:
                status = 404 if str(e).startswith(("no dataset", "no discarded")) else 400
                raise HTTPException(status, detail=str(e)) from None
            except anora_project.ProjectError as e:          # a project a newer Anora saved
                raise HTTPException(409, detail=str(e)) from None

    @app.get("/api/datasets/usage")
    def usage():
        """What holds each dataset, whether it can be discarded, and the discards Undo can put back."""
        from anora.analysis.log import read_log
        p = need_project()
        log = read_log(p.folder)

        def one(k: str) -> dict:
            u = rm.usage(p, k, log)
            return {**u, "discard": rm.refusal(u)}

        return JSONResponse(jsonable_encoder(guarded(lambda: {"datasets": {k: one(k) for k in rc.list_keys(p)},
                                                              "discarded": rm.discarded(p)}, lock=match_lock)))

    @app.delete("/api/datasets/{key}")
    def discard(key: str):
        """Discard an import no logged test used, with Undo (decision 5)."""
        return removal(rm.discard, key)

    @app.post("/api/datasets/{key}/retire")
    def retire(key: str):
        """Retire a dataset a test used: hidden from the pickers, never deleted."""
        return removal(rm.retire, key)

    @app.post("/api/datasets/{key}/restore")
    def restore(key: str, folder: str | None = None):
        """Undo the discard in folder; else un-retire, or Undo the last discard."""
        return removal(lambda p, k: rm.restore(p, k, folder), key)

    # The codebook edited in the app, and each dataset's health (PLAN_1_0 0.3).
    from anora.ingest import health as hl

    @app.get("/api/datasets/health")
    def health():
        """Each dataset's keys, checks, modelled columns and stale tests."""
        return JSONResponse(jsonable_encoder(guarded(hl.health, need_project(), lock=match_lock)))

    @app.put("/api/datasets/{key}/codebook")
    def codebook(key: str, body: Annotated[dict, Body()]):
        """Edit one column's codebook fields; the recipe records it."""
        p = need_project()
        fields = body.get("fields")
        if not isinstance(fields, dict) or not isinstance(body.get("column"), str):
            raise HTTPException(400, detail="give the column and its fields: {column, fields: {label: ...}}")

        def do():
            if key not in rc.list_keys(p):
                raise HTTPException(404, detail=f"no dataset {key!r} in this project")
            fresh = up_to_date(p, f"dataset:{key}")
            entry, changed = rc.edit_codebook(p, key, body["column"], fields)
            if changed and fresh:
                graph.note_built(p, f"dataset:{key}")     # the layer is as built: a codebook holds no value
            h = next((d for d in hl.health(p)["datasets"] if d["key"] == key), {})
            return {"column": entry, "changed": changed, "stale": h.get("stale")}

        return JSONResponse(jsonable_encoder(guarded(do, lock=match_lock)))

    def up_to_date(p, name: str) -> bool:
        """The build step was up to date (anora.graph.why_stale), so an edit of its codebook alone keeps it so."""
        try:
            rec, ns = graph.read_record(p), graph.nodes(p)
            outs = {n: (rec.get(n) or {}).get("out") for n in ns}
            return name in ns and graph.why_stale(p, ns[name], rec.get(name), outs, set()) is None
        except Exception:  # noqa: BLE001 - a graph that cannot be read records nothing
            return False
