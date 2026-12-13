"""What every router shares: the project a route needs, how a domain error becomes an HTTP status, where an
earlier upload is, and the ETag every cached JSON response carries (app.py's docstring, "Caching in the browser").

The statuses (docs/API.md, "Errors"): 403 a refusal of blinding (or of the write guard), 404 nothing there (no project
when a bare frame folder is served, no such dataset, test, plan or file), 409 the project is in a state that refuses
it (a round already open, a sealed plan, a file changed on disk, a test that did not run or whose data changed), 422
the request itself is malformed (a field missing or of the wrong type, a value outside its choices), 400 any other
refusal of a well-formed request (an import whose key column is not in the file). Every error is {"detail": why}.
"""
from __future__ import annotations

import hashlib
import math
import re
from contextlib import contextmanager
from pathlib import Path

from fastapi import HTTPException, Request
from fastapi.responses import Response

from anora import project as anora_project

SHA256 = re.compile(r"[0-9a-f]{64}")


def finite(v) -> float | None:
    """A float for JSON, or None for a missing, NaN or infinite value (JSON has no NaN)."""
    if v is None:
        return None
    x = float(v)
    return x if math.isfinite(x) else None


def etag_of(body: bytes) -> str:
    """A strong ETag for a response body: a hash of its bytes."""
    return '"' + hashlib.blake2b(body, digest_size=16).hexdigest() + '"'


def with_etag(body: bytes) -> tuple[bytes, str]:
    """(body, its ETag): the form every cached response is kept in, hashed once."""
    return body, etag_of(body)


def if_none_match(header: str | None, etag: str) -> bool:
    """Whether an If-None-Match header names `etag` (or is "*"); weak tags compare by their value."""
    if not header:
        return False
    tags = [t.strip() for t in header.split(",")]
    return any(t == "*" or t.removeprefix("W/") == etag for t in tags)


def tagged_response(request: Request, tagged: tuple[bytes, str], media_type: str) -> Response:
    """The body with its ETag, or 304 with the tag and no body when the client already has it."""
    body, tag = tagged
    if if_none_match(request.headers.get("if-none-match"), tag):
        return Response(status_code=304, headers={"ETag": tag})
    return Response(body, media_type=media_type, headers={"ETag": tag})


def need_project(x, what: str):
    """x (the project or its folder), or 404 when a bare frame folder is served (x None). what: the start of the
    message, "datasets belong to a project"."""
    if x is None:
        raise HTTPException(404, detail=f"{what}; this server is serving a frame folder")
    return x


def status_of(e: Exception, malformed: bool = False) -> int:
    """The status of a domain error (see the module's docstring): 403, 404 or 409 by its class, else 422 when the
    caller's errors are all about the request (malformed), else 400."""
    from anora.ai.loop import AiError
    from anora.analysis.prereg import NoPlan, PlanState
    from anora.analysis.rounds import RoundState
    from anora.workbench import Blinded, Conflict, NotFound
    if isinstance(e, Blinded):
        return 403
    if isinstance(e, NotFound | NoPlan):
        return 404
    if isinstance(e, Conflict | PlanState | RoundState | AiError):
        return 409
    return 422 if malformed else 400


@contextmanager
def answering(*errors: type[Exception], malformed: bool = False):
    """Inside it, one of errors (default: anora.project.ProjectError, which every domain error but the AI's is) is
    raised again as an HTTPException with status_of's status and its message as the detail."""
    caught = errors or (anora_project.ProjectError,)
    try:
        yield
    except caught as e:
        raise HTTPException(status_of(e, malformed), detail=str(e)) from None


def cached_context(cache, what: str = "conjectures belong to a project"):
    """(a copy of the Context, the codebook) from `cache`, an anora.analysis.jobs.ContextCache; 404 for a frame
    folder (no cache; what as in need_project), 400 when the data is unreadable."""
    try:
        return need_project(cache, what).get()
    except (ValueError, OSError) as e:
        raise HTTPException(400, detail=f"the project's data could not be read: {e}") from None


def logged_test(project_dir, ctx, id_) -> dict:
    """anora.analysis.jobs.logged_test's entry: 404 when the log has no test id_, 409 when it did not run or its data
    changed since."""
    from anora.analysis import jobs as jb
    try:
        return jb.logged_test(project_dir, ctx, id_)
    except KeyError as e:
        raise HTTPException(404, detail=e.args[0]) from None
    except jb.Stale as e:
        raise HTTPException(409, detail=str(e)) from None


def upload_path(project, sha, filename, what: str = "") -> tuple[str, Path]:
    """(safe name, path) of an earlier upload (POST /api/datasets stores it as uploads/<sha256><ext>): 422 for a
    malformed hash or no file name, 400 for a name that cannot be used, 404 when there is no such upload. The strict
    hash keeps the path inside uploads_dir. what: the field's prefix in the message ("weights_")."""
    from anora.ingest.table import safe_filename
    if not isinstance(sha, str) or not SHA256.fullmatch(sha) or not filename:
        raise HTTPException(422, detail=f"{what}sha256 must be an upload's 64-character hash, with its filename")
    with answering():
        name = safe_filename(str(filename))
    path = project.uploads_dir / f"{sha}{Path(name).suffix.lower()}"
    if not path.is_file():
        raise HTTPException(404, detail=f"no upload {sha} with the extension of {name!r}")
    return name, path
