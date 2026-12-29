"""The paper endpoints (anora.paper), for a project only. Only PUT /api/paper/labels (paper/labels.toml) and POST
/api/paper/anchor (an appended `anchored` event; with "git", a commit of the log) write.

    GET /api/paper/table?ids=rauf-1,rauf-2&format=tex|md|docx|csv[&ci=1][&stars=1][&eform=1][&standalone=1]
    GET /api/paper/coefplot?ids=rauf-1,rauf-2&format=svg|csv               estimates with 95% intervals
    GET /api/paper/sumstats?ids=rauf-1&format=tex|md|docx|csv[&standalone=1]   one test's sample, described
    GET /api/paper/quantiles?ids=rauf-1&format=tex|md|docx|csv[&standalone=1]  one OLS test at five quantiles
    GET /api/paper/spatial?ids=rauf-1&format=tex|md|docx|csv[&standalone=1]    one OLS test beside lag, error, SLX, SDM
    GET /api/paper/checks?ids=rauf-1,rauf-2&format=tex|md|docx|csv[&standalone=1]  OLS tests' specification checks
    GET /api/paper/appendix?format=tex|md|docx[&standalone=1]
    GET /api/paper/methods?format=md|tex[&ids=...][&standalone=1]
    GET /api/paper/numbers?format=tex|csv[&ids=...]
    GET /api/paper/labels[?ids=...]           {path, labels, order, omit, terms, file_sha256}: paper/labels.toml
                                              (anora.paper.labels), the SHA-256 of the bytes read (null: no file) and,
                                              for the tests ids, each term's row ({term, role, name, label, shown})
    PUT /api/paper/labels[?ids=...]           {labels, order, omit, base_sha256}: writes paper/labels.toml over the
                                              version read: base_sha256 is the file_sha256 read (null: no file then),
                                              required (422 without it), 409 with nothing written when the file
                                              differs now; answers as GET, file_sha256 that of the bytes written
    GET /api/paper/anchor                     {lines, last, version, git, anchors, mailto} (anora.analysis.anchor.state)
    POST /api/paper/anchor {how: git|mail}    {event, state}: "Commit and record" (409 with the reason outside git or
                                              when git refuses) or the mailto: link opened; each an `anchored` event
    GET /api/backup                           {git, committed, commit, changed, text}: the Study home's backup line
                                              (anora.analysis.anchor.backup; read from git, nothing written)

ids: comma-separated test ids (methods and numbers default to every test shown that ran). The text is
the body (UTF-8); with download=1 it is an attachment named paper_<what>.<ext>. A .docx is always an
attachment. 404 when the server is serving a frame folder, 422 for an unknown format or a malformed id,
400 for a test not in the log or one that did not run (the detail says which).
"""
from __future__ import annotations

from pathlib import Path
from typing import Annotated, Any

from fastapi import Body, FastAPI, HTTPException
from fastapi.responses import Response

from anora import paper
from anora import project as anora_project
from anora.analysis import anchor
from anora.analysis.log import parse_id

MEDIA = {"svg": "image/svg+xml; charset=utf-8", "md": "text/markdown; charset=utf-8", "tex": "text/plain; charset=utf-8", "csv": "text/csv; charset=utf-8",
         "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document"}
FORMATS = {"table": ("tex", "md", "docx", "csv"), "coefplot": ("svg", "csv"), "sumstats": ("tex", "md", "docx", "csv"), "quantiles": ("tex", "md", "docx", "csv"), "spatial": ("tex", "md", "docx", "csv"), "checks": ("tex", "md", "docx", "csv"), "appendix": ("tex", "md", "docx"), "methods": ("md", "tex"),
           "numbers": ("tex", "csv")}


def add_paper_routes(app: FastAPI, project_dir) -> None:
    """Register the endpoints above. project_dir: the folder served, a project or a bare frame folder."""
    root = Path(project_dir)
    is_project = (root / anora_project.TOML_NAME).is_file()  # anora.toml: a project, not a frame

    def answer(what: str, fmt: str, ids: str | None, download: bool, make) -> Response:
        """make(paper, ids) as the response, after the checks every paper route shares."""
        if not is_project:
            raise HTTPException(404, detail="paper outputs belong to a project; this server is serving a frame folder")
        if fmt not in FORMATS[what]:
            raise HTTPException(422, detail=f"no {what} as {fmt!r}; the formats are {', '.join(FORMATS[what])}")
        keys = None
        if ids:
            keys = [parse_id(x.strip()) for x in ids.split(",") if x.strip()]
            if any(k is None for k in keys):
                raise HTTPException(422, detail=f"{ids!r} is not a list of test ids (rauf-3,rauf-4)")
        try:
            body = make(paper.load(root), keys)  # loaded per request, so a new test shows at once
        except anora_project.ProjectError as e:          # PaperError is one
            raise HTTPException(400, detail=str(e)) from None
        data = body if isinstance(body, bytes) else body.encode("utf-8")
        head = ({"Content-Disposition": f'attachment; filename="paper_{what}.{fmt}"'}
                if download or fmt == "docx" else {})  # a browser cannot show a .docx inline
        return Response(data, media_type=MEDIA[fmt], headers=head)

    @app.get("/api/paper/table")
    def table(ids: str | None = None, format: str = "tex", ci: bool = False, stars: bool = False,
              standalone: bool = False, download: bool = False, eform: bool = False):
        """A regression table of the named tests."""
        if not ids:
            raise HTTPException(422, detail="name the tests: ?ids=rauf-1,rauf-2")
        return answer("table", format, ids, download,
                      lambda pp, k: paper.tables.render(pp, k, format, ci=ci, stars=stars, standalone=standalone,
                                                          eform=eform))

    @app.get("/api/paper/coefplot")
    def coefplot(ids: str | None = None, format: str = "svg", download: bool = False):
        """The named tests' estimates with 95% intervals, as SVG or CSV."""
        if not ids:
            raise HTTPException(422, detail="name the tests: ?ids=rauf-1,rauf-2")
        return answer("coefplot", format, ids, download, lambda pp, k: paper.coefplot.render(pp, k, format))

    @app.get("/api/paper/sumstats")
    def sumstats(ids: str | None = None, format: str = "tex", standalone: bool = False, download: bool = False,
                 corr: bool = False):
        """One test's sample described, recomputed from the data (corr=1: its correlations instead)."""
        if not ids:
            raise HTTPException(422, detail="name the test: ?ids=rauf-1")
        return answer("sumstats", format, ids, download,
                      lambda pp, k: paper.sumstats.render(pp, k, format, standalone=standalone, corr=corr))

    @app.get("/api/paper/quantiles")
    def quantiles(ids: str | None = None, format: str = "tex", standalone: bool = False, download: bool = False):
        """One OLS test at five quantiles."""
        if not ids:
            raise HTTPException(422, detail="name the test: ?ids=rauf-1")
        return answer("quantiles", format, ids, download,
                      lambda pp, k: paper.quantiles.render(pp, k, format, standalone=standalone))

    @app.get("/api/paper/spatial")
    def spatial(ids: str | None = None, format: str = "tex", standalone: bool = False, download: bool = False):
        """One OLS test beside its spatial lag, error, SLX and SDM fits."""
        if not ids:
            raise HTTPException(422, detail="name the test: ?ids=rauf-1")
        return answer("spatial", format, ids, download,
                      lambda pp, k: paper.spatial.render(pp, k, format, standalone=standalone))

    @app.get("/api/paper/checks")
    def checks(ids: str | None = None, format: str = "tex", standalone: bool = False, download: bool = False):
        """The named OLS tests' specification checks."""
        if not ids:
            raise HTTPException(422, detail="name the tests: ?ids=rauf-1,rauf-2")
        return answer("checks", format, ids, download,
                      lambda pp, k: paper.checks.render(pp, k, format, standalone=standalone))

    @app.get("/api/paper/appendix")
    def appendix(format: str = "tex", standalone: bool = False, download: bool = False):
        """The "what was tried" appendix: every test in the log, hidden ones included."""
        return answer("appendix", format, None, download,
                      lambda pp, _: paper.appendix.render(pp, format, standalone=standalone))

    @app.get("/api/paper/methods")
    def methods(format: str = "md", ids: str | None = None, standalone: bool = False, download: bool = False):
        """The methods section (every test shown that ran when ids is omitted)."""
        return answer("methods", format, ids, download,
                      lambda pp, k: paper.methods.render(pp, format, k, standalone=standalone))

    @app.get("/api/paper/numbers")
    def numbers(format: str = "tex", ids: str | None = None, download: bool = False):
        """One TeX macro (or CSV row) per reported number, so each traces to a log id."""
        return answer("numbers", format, ids, download, lambda pp, k: paper.numbers.render(pp, format, k))

    def labels_answer(ids: str | None, written: tuple[dict, str] | None = None) -> dict:
        """paper/labels.toml, its file_sha256 and the composer's rows for the tests ids (none: no rows); written: the
        labels a PUT wrote and the hash of its bytes, answered rather than the file read again."""
        if not is_project:
            raise HTTPException(404, detail="paper outputs belong to a project; this server is serving a frame folder")
        keys = [parse_id(x.strip()) for x in (ids or "").split(",") if x.strip()]
        if any(k is None for k in keys):
            raise HTTPException(422, detail=f"{ids!r} is not a list of test ids (rauf-3,rauf-4)")
        try:
            L, sha = written or paper.labels.read_and_sha256(root)     # one read: the labels and their hash agree
            pp = paper.load(root)
            pp.labels = L
            return {"path": paper.labels.PATH.as_posix(), **L, "terms": paper.labels.terms(pp, keys) if keys else [],
                    "file_sha256": sha}
        except anora_project.ProjectError as e:
            raise HTTPException(400, detail=str(e)) from None

    @app.get("/api/paper/labels")
    def get_labels(ids: str | None = None):
        """The table composer's labels, order and rows left out, with the named tests' rows."""
        return labels_answer(ids)

    @app.put("/api/paper/labels")
    def put_labels(body: Annotated[Any, Body()], ids: str | None = None):
        """Write paper/labels.toml over the version read (400, nothing written, for a wrong shape or an explanatory
        variable left out; 409 when the file changed since; 422 without base_sha256)."""
        if not is_project:
            raise HTTPException(404, detail="paper outputs belong to a project; this server is serving a frame folder")
        if not isinstance(body, dict) or "base_sha256" not in body:
            raise HTTPException(422, detail="send base_sha256, the labels' file_sha256 as GET /api/paper/labels gave it "
                                            "(null when there was no paper/labels.toml)")
        if body["base_sha256"] is not None and not isinstance(body["base_sha256"], str):
            raise HTTPException(422, detail="base_sha256 is the labels' file_sha256 as text, or null")
        try:
            written = paper.labels.replace(root, body, paper.load(root).log, body["base_sha256"])
        except paper.labels.LabelsConflict as e:
            raise HTTPException(409, detail=str(e)) from None
        except anora_project.ProjectError as e:
            raise HTTPException(400, detail=str(e)) from None
        return labels_answer(ids, written)

    @app.get("/api/paper/anchor")
    def get_anchor():
        """The chain badge: the log's lines and last hash, whether the project is in git, every anchor so far."""
        if not is_project:
            raise HTTPException(404, detail="the analysis log belongs to a project; this server is serving a frame folder")
        return anchor.state(root)

    @app.get("/api/backup")
    def get_backup():
        """The Study home's backup line: when git last committed the folder, or that it is not under version control."""
        if not is_project:
            raise HTTPException(404, detail="the backup line belongs to a project; this server is serving a frame folder")
        return anchor.backup(root)

    @app.post("/api/paper/anchor")
    def post_anchor(body: Annotated[Any, Body()]):
        """Anchor the log's last hash: commit it in git ("git") or record that the mailto: link was opened ("mail")."""
        if not is_project:
            raise HTTPException(404, detail="the analysis log belongs to a project; this server is serving a frame folder")
        how = body.get("how") if isinstance(body, dict) else None
        if how not in anchor.HOWS:
            raise HTTPException(422, detail=f"how must be one of {', '.join(anchor.HOWS)}")
        try:
            ev = anchor.commit(root) if how == "git" else anchor.mailed(root)
        except anchor.AnchorError as e:
            raise HTTPException(409, detail=str(e)) from None
        return {"event": ev, "state": anchor.state(root)}
