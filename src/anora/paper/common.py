"""What every paper output reads, read once: the project, the analysis log with each line's hash, the
Benjamini-Hochberg family (anora.stats.run.bh), the project's Context and codebook; and the small
formatters the outputs share. Nothing here computes a statistic: every number is a logged one.
"""
from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass, field
from pathlib import Path

from anora import project as proj
from anora.analysis import jobs as jb
from anora.analysis.flags import fn, fp, se_label
from anora.analysis.log import LOG, _raw, aliases, read_log
from anora.stats.design import term_name
from anora.stats.run import bh, hyp_key

NR = "not recorded"
SIGN = {"+": "positive", "-": "negative", "0": "none predicted"}
STARS = ((0.01, "***"), (0.05, "**"), (0.10, "*"))
STARS_NOTE = "Stars mark the headline p: * p < 0.10, ** p < 0.05, *** p < 0.01."
READ_WITH = ("Coefficients describe associations among areal units, not among people, and none of them says why "
             "one thing goes with another.")


class PaperError(proj.ProjectError):
    """A paper output cannot be written: no such test, a test that did not run, no log."""


@dataclass
class Paper:
    """Everything a paper output reads, loaded once by `load` and passed to every builder."""

    p: proj.Project
    root: Path                  # the project folder
    log: list[dict]             # the analysis log's tests, in order (read_log)
    bh: dict                    # anora.stats.run.bh(log): m, hidden, adjusted {hyp_key: p}
    ctx: object                 # the analysis Context (None when the log is empty)
    codebook: dict              # variable key -> its codebook fields
    hashes: dict                # json.dumps(test id) -> its log line's SHA-256 (v2 logs only)
    labels: dict = field(default_factory=lambda: {"labels": {}, "order": [], "omit": []})  # paper/labels.toml
    lines: int = 0              # the log's lines, its header included (0: no log)
    last: str | None = None     # the log's last line's SHA-256 (None: no log, or a v1 log without hashes)


def load(project_dir, ctx=None, codebook=None) -> Paper:
    """The project at project_dir with its log; ctx and codebook when the caller has built them."""
    p = proj.load(project_dir)
    log = read_log(p.folder)
    if ctx is None and log:
        try:
            ctx, codebook = jb.ContextCache(p.folder).get()
        except (ValueError, OSError) as e:
            raise PaperError(f"the project's data could not be read: {e}") from e
    raw = _raw(p.folder / LOG)
    alias = aliases(raw)                # a test a merge gave an alias is read under it (anora.analysis.merge)
    hashes = {json.dumps(alias.get(o.get("hash"), o.get("id"))): o.get("hash") for o in raw if o.get("type") == "test"}
    from anora.paper import labels  # it reads this module's PaperError
    try:
        lab = labels.read(p.folder)
    except PaperError as e:     # only the regression table reads the labels, so only it is refused (tables.build)
        lab = {**labels.EMPTY, "error": str(e)}
    return Paper(p, p.folder, log, bh(log), ctx, codebook or {}, hashes, lab, len(raw),
                 raw[-1].get("hash") if raw else None)


def chosen(pp: Paper, ids=None) -> list[dict]:
    """The entries named by ids, in that order; with no ids, every test that ran and is not hidden.
    PaperError for an id not in the log or a test that did not run."""
    if not ids:
        return [e for e in pp.log if not e.get("error") and not e.get("cleared")]
    out = []
    for i in ids:
        e = next((x for x in pp.log if x.get("id") == i), None)
        if e is None:
            raise PaperError(f"no test #{i} in the analysis log")
        if e.get("error"):
            raise PaperError(f"test #{i} did not run ({e['error']}), so it has no numbers")
        out.append(e)
    return out


def name(pp: Paper, key, tf: str = "none") -> str:
    """A term's name as the page shows it; asinh spelled out, which term_name leaves bare."""
    if key is None:
        return "Constant"
    if pp.ctx is None:
        lab = str(key)
    else:
        lab = term_name(pp.ctx, key, tf if tf not in ("asinh", "asinh_z") else "none")
    return f"asinh({lab})" if tf == "asinh" else f"z(asinh({lab}))" if tf == "asinh_z" else lab


def unit_name(pp: Paper, u: str, plural: bool = False) -> str:
    """A unit of analysis ("district", "hex") as the page names it; the bare key without a Context."""
    if pp.ctx is None:
        return u
    return (pp.ctx.unitn if plural else pp.ctx.unit1).get(u, u)


def own(e: dict, t: dict) -> dict:
    """A term's numbers under the test's own standard errors (classical or robust/clustered)."""
    c = e["spec"].get("se") == "classical"
    return {"se": t["seC" if c else "seR"], "p": t.get("pC" if c else "pR"), "lo": t.get("loC" if c else "loR"),
            "hi": t.get("hiC" if c else "hiR")}


def bh_p(pp: Paper, e: dict, t: dict):
    """The term's Benjamini-Hochberg-adjusted headline p; None for a control (only x terms are hypotheses)."""
    return pp.bh["adjusted"].get(hyp_key(e, t)) if t["role"] == "x" else None


def se_text(pp: Paper, e: dict) -> str:
    """The test's standard errors in words, as the app labels them (anora.analysis.flags.se_label)."""
    return se_label(e, pp.ctx)


def fe_text(pp: Paper, e: dict) -> str:
    """The name of the unit the test absorbs with one dummy per group (its `fe`), or "none"."""
    fe = e["spec"].get("fe")
    if not fe:
        return "none"
    return unit_name(pp, fe)


def model_text(e: dict) -> str:
    """"Poisson" or "OLS"."""
    return "Poisson" if e["spec"]["model"] == "poisson" else "OLS"


def observed(b) -> str:
    """An estimate's sign in words; "—" when there is no estimate."""
    return "—" if b is None or math.isnan(b) else "positive" if b > 0 else "negative" if b < 0 else "zero"


def stars(p) -> str:
    """The significance stars of p (STARS: the smallest cut it is below wins, since STARS runs small to large)."""
    return next((s for cut, s in STARS if p is not None and p < cut), "")


def num(v) -> str:
    """A coefficient or statistic as the app prints it: 3 decimals, exponent form when tiny or huge, "—" if none."""
    return fn(v, 3)


def pnum(v) -> str:
    """A p-value as the app prints it: 4 decimals, "< 0.0001" below that, "—" for None."""
    return fp(v)


def km(cuts) -> str:
    """Conley cutoffs in whole km, comma-separated; "none" when there are none."""
    return ", ".join(fn(c, 0) for c in cuts or []) or "none"


def count(n: int, one: str, many: str | None = None) -> str:
    """"1 test", "3 tests"; `many` for an irregular plural."""
    return f"{n} {one if n == 1 else many or one + 's'}"


def x_terms(e: dict) -> list[dict]:
    """The test's explanatory-variable terms (role "x"), in order; controls and the constant left out."""
    return [t for t in e.get("terms") or [] if t["role"] == "x"]


# ---- text escapes ------------------------------------------------------------------------------------

_TEX = {"\\": r"\textbackslash{}", "&": r"\&", "%": r"\%", "$": r"\$", "#": r"\#", "_": r"\_", "{": r"\{",
        "}": r"\}", "~": r"\textasciitilde{}", "^": r"\textasciicircum{}", "²": r"\textsuperscript{2}",
        "—": "---", "–": "--", "<": r"\textless{}", ">": r"\textgreater{}"}
# A number in text (not inside a word such as a test id "rauf-3"): its minus and exponent need math mode.
_NUM = re.compile(r"(?<![\w.])(-?)(\d+(?:\.\d+)?)(?:e([+-]\d+))?")


def _tex_num(m) -> str:
    """One _NUM match in math mode when it has a minus or an exponent; a plain number is left as text."""
    if not m.group(1) and not m.group(3):
        return m.group(0)
    return "$" + m.group(1) + m.group(2) + (rf"\times 10^{{{int(m.group(3))}}}" if m.group(3) else "") + "$"


def tex(s) -> str:
    """Text for LaTeX: special characters escaped, -0.5 with a minus sign, 1.2e-5 as 1.2 x 10^-5."""
    return _NUM.sub(_tex_num, "".join(_TEX.get(ch, ch) for ch in str(s)))


def md(s) -> str:
    """Text for a Markdown table cell: line breaks become spaces and "|" is escaped."""
    return re.sub(r"[\r\n]+", " ", str(s)).replace("|", "\\|")
