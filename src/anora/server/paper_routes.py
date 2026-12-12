r"""The paper endpoints (anora.paper), for a project only. The GETs write nothing; the main file's two POSTs write
code/paper/main.tex (once) and build/paper/ (anora.paper.manuscript).

    GET /api/paper/table?ids=rauf-1,rauf-2&format=tex|md|docx|csv|json[&ci=1][&stars=1][&eform=1][&standalone=1]
        [&brief=1: the controls as one Yes/No row][&bare=1: LaTeX as the tabular alone, to \\input]
    GET /api/paper/coefplot?ids=rauf-1,rauf-2&format=svg|csv               estimates with 95% intervals
    GET /api/paper/sumstats?ids=rauf-1&format=tex|md|docx|csv[&standalone=1]   one test's sample, described
    GET /api/paper/quantiles?ids=rauf-1&format=tex|md|docx|csv[&standalone=1]  one OLS test at five quantiles
    GET /api/paper/spatial?ids=rauf-1&format=tex|md|docx|csv[&standalone=1]    one OLS test beside lag, error, SLX, SDM
    GET /api/paper/checks?ids=rauf-1,rauf-2&format=tex|md|docx|csv[&standalone=1]  OLS tests' specification checks
    GET /api/paper/appendix?format=tex|md|docx[&standalone=1]
    GET /api/paper/methods?format=md|tex[&ids=...][&standalone=1]
    GET /api/paper/numbers?format=tex|csv[&ids=...]
    GET  /api/paper/manuscript       {path, exists, tex (the engine found, or null), places (where it was looked for)}
    POST /api/paper/manuscript       201 {path}: code/paper/main.tex from the template; 409 when it exists
    POST /api/paper/pdf  {ids}       {ok, tex, places, log, pdf}: main.tex and its inputs compiled in build/paper/
    GET  /api/paper/main.pdf         the PDF the last build made (404 when none)
Both PDF routes are 403 while the plan blinds an outcome: main.tex can \input any file of the project.

ids: comma-separated test ids (methods and numbers default to every test shown that ran). The text is
the body (UTF-8); with download=1 it is an attachment named paper_<what>.<ext>. A .docx is always an
attachment. 404 when the server is serving a frame folder, 422 for an unknown format or a malformed id,
400 for a test not in the log or one that did not run (the detail says which).
"""
from __future__ import annotations

import threading
from pathlib import Path
from typing import Annotated, Any

from fastapi import Body, FastAPI, HTTPException
from fastapi.responses import FileResponse, Response

from anora import paper
from anora import project as anora_project
from anora.analysis import prereg
from anora.analysis.log import parse_id
from anora.external import find_tex, tex_places
from anora.paper import manuscript
from anora.workbench import Blinded, Conflict

MEDIA = {"json": "application/json", "svg": "image/svg+xml; charset=utf-8", "md": "text/markdown; charset=utf-8", "tex": "text/plain; charset=utf-8", "csv": "text/csv; charset=utf-8",
         "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document"}
FORMATS = {"table": ("tex", "md", "docx", "csv", "json"), "coefplot": ("svg", "csv"), "sumstats": ("tex", "md", "docx", "csv"), "quantiles": ("tex", "md", "docx", "csv"), "spatial": ("tex", "md", "docx", "csv"), "checks": ("tex", "md", "docx", "csv"), "appendix": ("tex", "md", "docx"), "methods": ("md", "tex"),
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
              standalone: bool = False, download: bool = False, eform: bool = False, brief: bool = False,
              bare: bool = False):
        """A regression table of the named tests."""
        if not ids:
            raise HTTPException(422, detail="name the tests: ?ids=rauf-1,rauf-2")
        return answer("table", format, ids, download,
                      lambda pp, k: paper.tables.render(pp, k, format, ci=ci, stars=stars, standalone=standalone,
                                                          eform=eform, brief=brief, bare=bare))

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

    building = threading.Lock()         # one TeX run at a time: they share build/paper/

    def need_project():
        """404 when a bare frame folder is served."""
        if not is_project:
            raise HTTPException(404, detail="paper outputs belong to a project; this server is serving a frame folder")

    @app.get("/api/paper/manuscript")
    def get_manuscript():
        """Whether the main file exists, and the TeX that would compile it."""
        need_project()
        tex = find_tex()
        return {"path": manuscript.MAIN, "exists": (root / manuscript.MAIN).is_file(),
                "tex": tex.stem if tex else None, "places": tex_places()}

    @app.post("/api/paper/manuscript", status_code=201)
    def start_manuscript():
        """code/paper/main.tex from the template."""
        need_project()
        try:
            return {"path": manuscript.start(root)["path"]}
        except Conflict as e:
            raise HTTPException(409, detail=str(e)) from None

    @app.post("/api/paper/pdf")
    def build_pdf(body: Annotated[Any, Body()] = None):
        """Compile main.tex with the tests named (every test shown that ran when none)."""
        need_project()
        raw = body.get("ids") if isinstance(body, dict) else None
        keys = [parse_id(str(x)) for x in raw] if isinstance(raw, list) else None
        if raw is not None and (keys is None or None in keys):
            raise HTTPException(422, detail="ids must be a list of test ids (rauf-3)")
        with building:
            try:
                return manuscript.build_pdf(root, keys)
            except Blinded as e:
                raise HTTPException(403, detail=str(e)) from None
            except anora_project.ProjectError as e:
                raise HTTPException(400, detail=str(e)) from None

    @app.get("/api/paper/main.pdf")
    def main_pdf():
        """The PDF of the last build; 403 while the plan blinds an outcome (a build before it may hold one)."""
        need_project()
        hit = prereg.state(root)["blinded"]
        if hit:
            raise HTTPException(403, detail=f"outcome blinding is on until the plan is sealed: a PDF may hold "
                                            f"{', '.join(hit)} (`anora plan seal` lifts it)")
        pdf = root / manuscript.BUILD / "main.pdf"
        if not pdf.is_file():
            raise HTTPException(404, detail="no PDF has been built")
        return FileResponse(pdf, media_type="application/pdf")
