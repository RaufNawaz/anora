"""A coefficient plot of chosen tests: each explanatory variable's estimate with its 95% confidence interval
under the test's own standard errors, one row per test and variable, as an SVG figure or the same numbers as
CSV. Every number is the logged one. Rows from different outcomes or models are on different scales (a
Poisson coefficient is a log rate ratio); the figure's note says so rather than rescaling anything. The SVG is drawn
at its true size (1 px = 1/96 in) and its <metadata> names each test's log id and log line SHA-256.
"""
from __future__ import annotations

import csv
import io
import json
import math
from xml.sax.saxutils import escape

from anora.paper import common as c

FORMATS = ("svg", "csv")
# SVG layout in px: row height, right/top/bottom margins, plot width (the left margin fits the labels).
ROW, RIGHT, TOP, BOTTOM, PLOT = 28, 24, 16, 80, 440


def rows(pp: c.Paper, ids) -> list[dict]:
    """One dict per test and explanatory variable: the logged estimate, CI bounds and SE; tests that
    did not run add no row. PaperError when nothing is left to plot."""
    out = []
    for e in c.chosen(pp, ids):
        y = c.name(pp, e["spec"]["y"]["key"], e["spec"]["y"]["tf"])
        for t in c.x_terms(e):
            o = c.own(e, t)
            out.append({"test": str(e["id"]), "outcome": y, "term": c.name(pp, t["key"], t["tf"]),
                        "model": c.model_text(e), "b": t["b"], "lo": o["lo"], "hi": o["hi"], "se": o["se"]})
    if not out:
        raise c.PaperError("no explanatory variable to plot: name tests that ran")
    return out


def _ok(v) -> bool:
    """True for a finite number (a missing or infinite bound is not drawn)."""
    return v is not None and isinstance(v, (int, float)) and math.isfinite(v)


def _ticks(lo: float, hi: float, n: int = 6) -> list[float]:
    """At most about `n` axis ticks on [lo, hi], at a 1, 2 or 5 times a power of ten step."""
    span = hi - lo or 1.0
    mag = 10 ** math.floor(math.log10(span / n))
    step = next((m * mag for m in (1, 2, 5, 10) if span / (m * mag) <= n), 10 * mag)
    t, out = math.ceil(lo / step) * step, []
    while t <= hi + step * 1e-9:
        out.append(round(t, 12))
        t += step
    return out


def to_svg(R: list[dict], meta: str | None = None) -> str:
    """The rows as an SVG figure: a dot per estimate, a line per interval, a reference line at 0; meta, when given,
    as its <metadata> (the tests' log ids and hashes)."""
    # 0 is always in range so the reference line is drawn.
    vals = [v for r in R for v in (r["b"], r["lo"], r["hi"]) if _ok(v)] + [0.0]
    lo, hi = min(vals), max(vals)
    pad = (hi - lo or 1.0) * 0.06
    lo, hi = lo - pad, hi + pad
    H = TOP + ROW * len(R) + BOTTOM
    labels = [f"#{r['test']} {r['outcome']}: {r['term']}" + (" (Poisson)" if r["model"] == "Poisson" else "") for r in R]
    LEFT = 24 + round(6.6 * max(len(x) for x in labels))            # about 6.6 px a character at 12 px
    WIDTH = LEFT + PLOT + RIGHT
    sx = lambda v: LEFT + (v - lo) / (hi - lo) * (WIDTH - LEFT - RIGHT)
    L = [(f'<svg xmlns="http://www.w3.org/2000/svg" width="{WIDTH}" height="{H}" viewBox="0 0 {WIDTH} {H}" '
          'font-family="Helvetica, Arial, sans-serif" font-size="12">'),
         "<title>Coefficients with 95% confidence intervals, each test's own standard errors</title>",
         *([f'<metadata id="anora-log">{escape(meta)}</metadata>'] if meta else []),
         '<rect width="100%" height="100%" fill="#ffffff"/>']
    for t in _ticks(lo, hi):
        x = sx(t)
        L.append(f'<line x1="{x:.1f}" x2="{x:.1f}" y1="{TOP}" y2="{H - BOTTOM}" stroke="#e5e5e5"/>')
        L.append(f'<text x="{x:.1f}" y="{H - BOTTOM + 16}" text-anchor="middle" fill="#555">{t:g}</text>')
    L.append(f'<line x1="{sx(0):.1f}" x2="{sx(0):.1f}" y1="{TOP}" y2="{H - BOTTOM}" stroke="#333" stroke-width="1"/>')
    for i, r in enumerate(R):
        y = TOP + ROW * i + ROW / 2
        L.append(f'<text x="{LEFT - 10}" y="{y + 4:.1f}" text-anchor="end" fill="#111">{escape(labels[i])}</text>')
        if _ok(r["lo"]) and _ok(r["hi"]):
            L.append(f'<line x1="{sx(r["lo"]):.1f}" x2="{sx(r["hi"]):.1f}" y1="{y:.1f}" y2="{y:.1f}" '
                     'stroke="#111" stroke-width="2"/>')
        if _ok(r["b"]):
            L.append(f'<circle cx="{sx(r["b"]):.1f}" cy="{y:.1f}" r="4.5" fill="#111"/>')
    for j, note in enumerate(("Dots: estimates; lines: 95% confidence intervals under each test's own standard errors.",
                              "Rows from different outcomes or models are on different scales.")):
        L.append(f'<text x="12" y="{H - 34 + 15 * j}" fill="#555" font-size="11">{escape(note)}</text>')
    L.append("</svg>")
    return "\n".join(L) + "\n"


def to_csv(R: list[dict]) -> str:
    """The rows' numbers as CSV (LF line endings), unrounded."""
    buf = io.StringIO()
    w = csv.DictWriter(buf, ["test", "outcome", "term", "model", "b", "lo", "hi", "se"], lineterminator="\n")
    w.writeheader()
    w.writerows(R)
    return buf.getvalue()


def render(pp: c.Paper, ids, fmt: str) -> str:
    """The plot of tests `ids` as "svg", else CSV."""
    R = rows(pp, ids)
    if fmt != "svg":
        return to_csv(R)
    tests = dict.fromkeys(r["test"] for r in R)
    hashes = {str(e["id"]): pp.hashes.get(json.dumps(e["id"])) for e in c.chosen(pp, ids)}
    return to_svg(R, "Anora analysis log (analyses/log.jsonl): " + "; ".join(
        f"test {t}, log line SHA-256 {hashes.get(t) or c.NR}" for t in tests))
