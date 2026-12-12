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

import os
import shutil
import subprocess
import sys
from pathlib import Path

from anora import paper
from anora.analysis import prereg
from anora.external import _kill_tree, find_tex, tex_places
from anora.paper.common import chosen
from anora.workbench import Blinded, Conflict, files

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
    """Every file under code/paper/ (main.tex, a .bib, figures, a .cls or .sty), as relative paths: dot-files and
    dot-folders left out, and anything that resolves outside code/paper/ (a link leading out)."""
    base = (Path(root) / FOLDER).resolve()
    if not base.is_dir():
        return []
    out = []
    for f in sorted(base.rglob("*")):
        rel = f.relative_to(base)
        if f.is_file() and not any(p.startswith(".") for p in rel.parts) and f.resolve().is_relative_to(base):
            out.append(f"{FOLDER}/{rel.as_posix()}")
    return out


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
    """The runs that turn main.tex into main.pdf with this engine: pdflatex twice, for references. No shell escape."""
    name = tex.stem.lower()
    if name == "latexmk":
        return [[str(tex), "-pdf", "-no-shell-escape", "-interaction=nonstopmode", "-halt-on-error", "main.tex"]]
    if name == "tectonic":
        return [[str(tex), "main.tex"]]          # tectonic runs no shell unless asked to (-Z shell-escape)
    return [[str(tex), "-no-shell-escape", "-interaction=nonstopmode", "-halt-on-error", "main.tex"]] * 2


def _run(args: list[str], cwd: Path) -> tuple[int | None, str]:
    """Run one TeX command in cwd: (its exit code, None when it was stopped after TIMEOUT; its output)."""
    # TeX Live and MiKTeX read these: no file above the build folder (../exports/...) is read or written.
    env = {**os.environ, "openin_any": "p", "openout_any": "p"}
    kw: dict = {"cwd": cwd, "stdin": subprocess.DEVNULL, "stdout": subprocess.PIPE, "stderr": subprocess.STDOUT,
                "env": env}
    if sys.platform == "win32":
        kw["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP
    else:
        kw["start_new_session"] = True
    proc = subprocess.Popen(args, **kw)
    try:
        out, _ = proc.communicate(timeout=TIMEOUT)
    except subprocess.TimeoutExpired:
        _kill_tree(proc)                    # latexmk's own pdflatex too
        return None, ""
    return proc.returncode, (out or b"").decode("utf-8", "replace")


def build_pdf(root, ids=None) -> dict:
    """Write main.tex and its inputs into build/paper/ (afresh) and compile them when TeX is on the PATH:
    {ok, tex (the engine's name, None when absent), places (where it was looked for), log (the engine's output's
    tail, or why nothing ran), pdf (build/paper/main.pdf when made)}. Blinded while the plan blinds an outcome (TeX
    can read any file of the project into the PDF); PaperError for a bad id, before anything is deleted."""
    root = Path(root)
    hit = prereg.state(root)["blinded"]
    if hit:
        raise Blinded(f"outcome blinding is on until the plan is sealed, and main.tex could read {', '.join(hit)} into "
                      f"the PDF; `anora plan seal` lifts it")
    tex = find_tex()
    res = {"ok": False, "tex": tex.stem if tex else None, "places": tex_places(), "log": "", "pdf": None}
    if not (root / MAIN).is_file():
        res["log"] = f"there is no {MAIN} yet: start it from the template first"
        return res
    pp = paper.load(root)
    ids = list(dict.fromkeys(ids)) if ids else None
    chosen(pp, ids)                         # a bad id raises here, so the last build is kept
    out = root / BUILD
    shutil.rmtree(out, ignore_errors=True)
    write(pp, out, ids)
    if tex is None:
        res["log"] = "no TeX was found (looked for " + ", ".join(tex_places()) + "); the .tex files are in " + BUILD
        return res
    code, text = 0, ""
    for args in command(tex):
        code, text = _run(args, out)
        if code is None:
            res["log"] = f"{tex.stem} did not finish within {TIMEOUT} s; stopped it"
            return res
        if code != 0:
            break
    pdf = out / "main.pdf"
    res["ok"] = code == 0 and pdf.is_file()
    res["pdf"] = f"{BUILD}/main.pdf" if res["ok"] else None
    res["log"] = text[-4000:]
    return res
