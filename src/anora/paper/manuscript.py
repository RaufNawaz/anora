r"""The paper's own text: code/paper/main.tex, written by the researcher in the Code view, which \inputs what
anora.paper writes from the log (table.tex, methods.tex, appendix.tex) and cites numbers.tex's macros, so a number
in the text is the logged one.

    start(root)                 code/paper/main.tex from TEMPLATE; Conflict when it exists
    write(pp, folder, ids)      code/paper/'s files, then write_all's, into folder (the package's paper/, or
                                build/paper/ to compile); returns the relative paths written
    build_pdf(root, ids)        build/paper/main.pdf when TeX is on the PATH (anora.external.find_tex)

The main file lives under code/ because that is the only folder the Code view writes (anora.workbench.files).
Anora's generated names (table.tex, numbers.tex, ...) win over a file of the same name in code/paper/.
"""
from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

from anora import paper
from anora.external import find_tex, tex_places
from anora.workbench import Conflict, files

FOLDER = "code/paper"
MAIN = f"{FOLDER}/main.tex"
BUILD = "build/paper"
TIMEOUT = 180

TEMPLATE = r"""% The paper. Write it here; Anora writes the rest from the analysis log each time it builds or exports:
%   numbers.tex   one macro per reported number, e.g. \anoraRaufDashThreeN for the N of test rauf-3;
%                 every name is in numbers.csv (the Paper section shows them for the chosen tests)
%   table.tex     the regression table of the tests chosen in the Paper section
%   methods.tex   the methods paragraph, from what the project records
%   appendix.tex  what was tried: every test in the log
%   coefplot.svg  the coefficient plot (pdflatex cannot read SVG: convert it to PDF to \includegraphics it)
% Do not name a file of your own after one of these: Anora's is written over it.
\documentclass[11pt]{article}
\usepackage[T1]{fontenc}
\usepackage[utf8]{inputenc}
\usepackage[margin=2.5cm]{geometry}
\usepackage{booktabs,longtable,array}
\usepackage{graphicx}

\input{numbers}

\title{Title}
\author{Author}
\date{\today}

\begin{document}
\maketitle

\begin{abstract}
One paragraph: the question, the units and data, what was found, and how far it goes.
\end{abstract}

\section{Introduction}

\section{Data}

\input{methods}

\section{Results}

\input{table}

\section{Conclusion}

% \bibliographystyle{plain}
% \bibliography{references}   % a references.bib beside this file

\appendix
\input{appendix}
% \input{plan_report}   % with a pre-registration: each planned test beside what was run, and the deviations

\end{document}
"""


def start(root) -> dict:
    """Write code/paper/main.tex from TEMPLATE (Conflict when it exists); the file as anora.workbench.files reads it."""
    if files.resolve(root, MAIN).exists():
        raise Conflict(f"{MAIN} exists")
    files.write(root, MAIN, TEMPLATE)
    return files.read(root, MAIN)


def sources(root) -> list[str]:
    """The files under code/paper/ the Code view lists (main.tex, a .bib, ...), as relative paths."""
    return [e["path"] for e in files.tree(root) if e["kind"] == "file" and e["path"].startswith(FOLDER + "/")]


def write(pp: paper.Paper, folder, ids=None) -> list[str]:
    """code/paper/'s files, then anora.paper.write_all's for tests ids, into folder; the paths written, relative to it."""
    out = Path(folder)
    for rel in sources(pp.root):
        dest = out / rel[len(FOLDER) + 1:]
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(pp.root / rel, dest)
    paper.write_all(pp, out, ids)
    return sorted(f.relative_to(out).as_posix() for f in out.rglob("*") if f.is_file())


def command(tex: Path) -> list[list[str]]:
    """The runs that turn main.tex into main.pdf with this engine: pdflatex twice, for references."""
    name = tex.stem.lower()
    if name == "latexmk":
        return [[str(tex), "-pdf", "-interaction=nonstopmode", "-halt-on-error", "main.tex"]]
    if name == "tectonic":
        return [[str(tex), "main.tex"]]
    return [[str(tex), "-interaction=nonstopmode", "-halt-on-error", "main.tex"]] * 2


def build_pdf(root, ids=None) -> dict:
    """Write main.tex and its inputs into build/paper/ (afresh) and compile them when TeX is on the PATH:
    {ok, tex (the engine's name, None when absent), places (where it was looked for), log (the engine's output's
    tail, or why nothing ran), pdf (build/paper/main.pdf when made)}. PaperError for a bad id."""
    root = Path(root)
    tex = find_tex()
    res = {"ok": False, "tex": tex.stem if tex else None, "places": tex_places(), "log": "", "pdf": None}
    if not (root / MAIN).is_file():
        res["log"] = f"there is no {MAIN} yet: start it from the template first"
        return res
    out = root / BUILD
    shutil.rmtree(out, ignore_errors=True)
    write(paper.load(root), out, ids)
    if tex is None:
        res["log"] = "no TeX was found (looked for " + ", ".join(tex_places()) + "); the .tex files are in " + BUILD
        return res
    text = ""
    for args in command(tex):
        try:
            run = subprocess.run(args, cwd=out, stdin=subprocess.DEVNULL, capture_output=True, timeout=TIMEOUT,
                                 check=False)
        except subprocess.TimeoutExpired:
            res["log"] = f"{tex.stem} did not finish within {TIMEOUT} s; stopped it"
            return res
        text = (run.stdout + run.stderr).decode("utf-8", "replace")
        if run.returncode != 0:
            break
    pdf = out / "main.pdf"
    res["ok"] = run.returncode == 0 and pdf.is_file()
    res["pdf"] = f"{BUILD}/main.pdf" if res["ok"] else None
    res["log"] = text[-4000:]
    return res
