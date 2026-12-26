"""Paper outputs from the analysis log, deterministic text from recorded fields only (docs/VISION.md,
phase 2): nothing is invented, a field the project does not record is written "not recorded", and no
result is worded causally.

    tables     a regression table from chosen tests: Markdown, LaTeX (booktabs), Word (.docx by hand)
    coefplot   a coefficient plot of chosen tests (SVG, or its numbers as CSV)
    sumstats   summary statistics of one test's sample (recomputed from the data, refused if it changed)
    quantiles  one OLS test as quantile regressions at five quantiles (recomputed, likewise)
    spatial    one OLS test beside its spatial lag, spatial error, SLX and Spatial Durbin refits (recomputed, likewise)
    checks     the specification checks of OLS tests, one column each (recomputed, likewise)
    appendix   "what was tried": every test, the disclosure sentence, the specification curves
    methods    a methods paragraph from recorded choices, each sentence traced to its file
    numbers    numbers.tex (one macro per reported number, keyed to log ids) and numbers.csv
    labels     paper/labels.toml: the regression table's row labels, term order and rows left out (the composer)

    pp = load(project_dir)          # the project, its log and BH family, read once
    tables.render(pp, ["rauf-1", "rauf-2"], "tex")
"""
from __future__ import annotations

from pathlib import Path

from anora import project as proj
from anora.analysis.prereg import read_plan
from anora.paper import (
    appendix,
    checks,
    coefplot,
    labels,
    methods,
    numbers,
    prereg_report,
    quantiles,
    spatial,
    sumstats,
    tables,
)
from anora.paper.common import Paper, PaperError, load

__all__ = [
    "FILES",
    "PLAN_FILES",
    "Paper",
    "PaperError",
    "appendix",
    "checks",
    "coefplot",
    "labels",
    "load",
    "methods",
    "numbers",
    "prereg_report",
    "quantiles",
    "spatial",
    "sumstats",
    "tables",
    "write_all",
]
# What write_all writes, with what each holds (the export package's manifest lists them).
FILES = {"appendix.md": "what was tried: every test, the disclosure sentence, the specification curves",
         "appendix.tex": "the same appendix in LaTeX (booktabs, longtable)",
         "appendix.docx": "the same appendix as a Word document",
         "methods.md": "a methods paragraph from recorded choices, each sentence traced to its file",
         "methods.tex": "the same methods paragraph in LaTeX",
         "numbers.tex": "one LaTeX macro per reported number of the tests shown, keyed to log ids",
         "numbers.csv": "the same numbers in full, with each test's log line hash"}
# Also written when the project has a plan (analyses/plan.toml, anora.analysis.prereg).
PLAN_FILES = {"plan_report.md": "the pre-registration: each planned test beside what was run, deviations, and "
                                "Benjamini-Hochberg within the planned family and across all tests",
              "plan_report.tex": "the same report in LaTeX"}


def write_all(pp: Paper, folder) -> list:
    """The appendix (md, tex, docx), the methods paragraph (md, tex), numbers.tex/.csv for every test
    shown that ran and, with a plan, plan_report.md/.tex, into folder (the export package's paper/). Returns the paths written."""
    out = Path(folder)
    texts = {"appendix.md": appendix.render(pp, "md"), "appendix.tex": appendix.render(pp, "tex"),
             "methods.md": methods.render(pp, "md"), "methods.tex": methods.render(pp, "tex"),
             "numbers.tex": numbers.render(pp, "tex"), "numbers.csv": numbers.render(pp, "csv")}
    if read_plan(pp.root) is not None:
        texts |= {"plan_report.md": prereg_report.render(pp.root, "md"),
                  "plan_report.tex": prereg_report.render(pp.root, "tex")}
    paths = [proj.write_text(out / k, v) for k, v in texts.items()]
    d = out / "appendix.docx"
    d.write_bytes(appendix.render(pp, "docx"))
    return [*paths, d]
