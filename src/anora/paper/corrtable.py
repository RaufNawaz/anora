"""A correlation table of chosen variables at one unit level, from anora.analysis.explore.correlations: Pearson's r
or Spearman's rho below the diagonal, 1 on it, and above it each pair's count of units when the counts differ
(else the one count is in the notes). Markdown, LaTeX, Word or CSV through anora.paper.tables' writers.
Descriptive, as Explore is: no p-values, no stars.
"""
from __future__ import annotations

from anora.paper import tables
from anora.paper.common import num

FORMATS = (*tables.FORMATS, "json")


def build(d: dict) -> dict:
    """{title, head, rows, notes, r} for a correlations() answer d; r is d's matrix, for shading on screen."""
    m, r, n = len(d["keys"]), d["r"], d["n"]
    counts = {n[i][j] for i in range(m) for j in range(i)}
    vary = len(counts) > 1

    def cell(i, j):
        """r below the diagonal, 1 on it, the pair's count above it when the counts differ."""
        if j == i:
            return "1" if r[i][i] is not None else "—"
        if j > i:
            return str(n[i][j]) if vary else ""
        return "—" if r[i][j] is None else num(r[i][j])
    what = "Spearman's rho" if d["method"] == "spearman" else "Pearson's r"
    rows = [[f"({i + 1}) {lab}", *[cell(i, j) for j in range(m)]] for i, lab in enumerate(d["labels"])]
    notes = [f"{what} between each pair of variables over the {d['units']} with both values, untransformed"
             + (f"; above the diagonal, the number of those {d['units']}." if vary
                else f": {counts.pop()} {d['units']} for every pair."), d["note"]]
    if any(x == "—" for row in rows for x in row):
        notes.append("—: too few units, or a variable with no variation among them.")
    return {"title": f"Correlations, {d['units']}", "head": ["", *[f"({j + 1})" for j in range(m)]],
            "rows": rows, "notes": notes, "r": r}


def render(d: dict, fmt: str, standalone: bool = False, bare: bool = False):
    """The table of d in fmt (text, or bytes for docx); the LaTeX comment line says it is from the data. bare: the
    tabular alone (tables.to_tex)."""
    t = build(d)
    if fmt == "tex":
        _, rest = tables.to_tex(t, standalone, bare).split("\n", 1)      # its first line says "from the log"
        return f"% Anora correlations from the project's data: {tables.comment(t['title'])}\n{rest}"
    return tables.to(t, fmt)
