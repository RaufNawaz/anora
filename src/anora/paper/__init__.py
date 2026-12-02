"""Paper outputs from the analysis log, deterministic text from recorded fields only (docs/VISION.md,
phase 2): nothing is invented, a field the project does not record is written "not recorded", and no
result is worded causally.

    tables     a regression table from chosen tests: Markdown, LaTeX (booktabs), Word (.docx by hand)
    appendix   "what was tried": every test, the disclosure sentence, the specification curves
    methods    a methods paragraph from recorded choices, each sentence traced to its file
    numbers    numbers.tex (one macro per reported number, keyed to log ids) and numbers.csv

    pp = load(project_dir)          # the project, its log and BH family, read once
    tables.render(pp, ["rauf-1", "rauf-2"], "tex")
"""
from __future__ import annotations

from pathlib import Path

from anora import project as proj
from anora.paper import appendix, methods, numbers, tables
from anora.paper.common import Paper, PaperError, load

__all__ = ["FILES", "Paper", "PaperError", "appendix", "load", "methods", "numbers", "tables", "write_all"]
# What write_all writes, with what each holds (the export package's manifest lists them).
FILES = {"appendix.md": "what was tried: every test, the disclosure sentence, the specification curves",
         "appendix.tex": "the same appendix in LaTeX (booktabs, longtable)",
         "appendix.docx": "the same appendix as a Word document",
         "methods.md": "a methods paragraph from recorded choices, each sentence traced to its file",
         "methods.tex": "the same methods paragraph in LaTeX",
         "numbers.tex": "one LaTeX macro per reported number of the tests shown, keyed to log ids",
         "numbers.csv": "the same numbers in full, with each test's log line hash"}


def write_all(pp: Paper, folder) -> list:
    """The appendix (md, tex, docx), the methods paragraph (md, tex) and numbers.tex/.csv for every test
    shown that ran, into folder (the export package's paper/). Returns the paths written."""
    out = Path(folder)
    texts = {"appendix.md": appendix.render(pp, "md"), "appendix.tex": appendix.render(pp, "tex"),
             "methods.md": methods.render(pp, "md"), "methods.tex": methods.render(pp, "tex"),
             "numbers.tex": numbers.render(pp, "tex"), "numbers.csv": numbers.render(pp, "csv")}
    paths = [proj.write_text(out / k, v) for k, v in texts.items()]
    d = out / "appendix.docx"
    d.write_bytes(appendix.render(pp, "docx"))
    return [*paths, d]
