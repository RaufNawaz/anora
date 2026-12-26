"""paper/labels.toml: the names the regression table gives its rows, the order of its terms and the control and
constant rows it leaves out (PLAN_1_0 0.4, the table composer). The app's composer writes it; it is plain TOML, kept
in the project (and in git with it), and may be edited by hand:

    # paper/labels.toml: ...
    [labels]
    "log1p(n_shrines)" = "Shrines per district (log)"
    welfare = "Welfare index"

    [rows]
    order = ["log1p(n_shrines)", "lights"]
    omit = ["constant"]

A term is named as numbers.csv names it: the variable's key, transform(key) for a transformed one, "constant".
The order puts the terms it names in that order among the places they take; a term it does not name keeps its place
(explanatory variables first, then controls, then the constant).
Labels change only the words of the regression table (anora.paper.tables); every number stays the logged one, and
methods, numbers.tex and the appendix keep the codebook's names. An explanatory variable is a hypothesis: its row is
never left out. Without the file every table is what it was before the composer.
"""
from __future__ import annotations

import tomllib
from pathlib import Path

from anora import project as proj
from anora.paper import common as c

PATH = Path("paper") / "labels.toml"
EMPTY = {"labels": {}, "order": [], "omit": []}
HEAD = ("# paper/labels.toml: the names Anora's regression table gives its rows, the order of its terms and the rows\n"
        "# it leaves out, written by the table composer (Paper, Results table). Edit by hand if you like: a term is\n"
        "# the variable's key, transform(key) for a transformed one, or \"constant\". Numbers are never changed here.\n")


def term_of(key, tf: str = "none") -> str:
    """A term's name in this file: "constant", the key, or "tf(key)"."""
    return "constant" if key is None else str(key) if tf in (None, "none") else f"{tf}({key})"


def _clean(d) -> dict:
    """{labels, order, omit} checked and normalised (blank labels dropped, duplicates kept once); PaperError when a
    part has the wrong shape."""
    if not isinstance(d, dict):
        raise c.PaperError("paper/labels.toml must hold [labels] and [rows]")
    lab = {} if d.get("labels") is None else d["labels"]
    if not isinstance(lab, dict) or not all(isinstance(k, str) and isinstance(v, str) for k, v in lab.items()):
        raise c.PaperError("the labels must be text: \"term\" = \"label\"")
    out = {"labels": {k: v.strip() for k, v in sorted(lab.items()) if v.strip()}}
    for part in ("order", "omit"):
        xs = [] if d.get(part) is None else d[part]
        if not isinstance(xs, list) or not all(isinstance(x, str) for x in xs):
            raise c.PaperError(f"the rows' {part} must be a list of terms")
        out[part] = list(dict.fromkeys(xs))
    return out


def read(root) -> dict:
    """{labels: {term: label}, order: [term], omit: [term]} from the project's paper/labels.toml; EMPTY's shape when
    there is none. PaperError when the file is not valid TOML or has the wrong shape."""
    path = Path(root) / PATH
    if not path.is_file():
        return {"labels": {}, "order": [], "omit": []}
    try:
        raw = tomllib.loads(path.read_text(encoding="utf-8"))
    except (tomllib.TOMLDecodeError, UnicodeDecodeError) as e:
        raise c.PaperError(f"paper/labels.toml is not valid TOML: {e}") from None
    rows = {} if raw.get("rows") is None else raw["rows"]
    if not isinstance(rows, dict):
        raise c.PaperError("paper/labels.toml's [rows] must be a table")
    return _clean({"labels": raw.get("labels"), "order": rows.get("order"), "omit": rows.get("omit")})


def explanatory(log: list[dict]) -> set[str]:
    """Every term that is an explanatory variable of some test in the log."""
    return {term_of(t["key"], t["tf"]) for e in log for t in e.get("terms") or [] if t["role"] == "x"}


def write(root, d: dict, log: list[dict] | None = None) -> Path:
    """Write paper/labels.toml from {labels, order, omit} (the same content, the same bytes). PaperError for a part of
    the wrong shape, or an explanatory variable of a test in log among the rows to leave out."""
    d = _clean(d)
    held = sorted(set(d["omit"]) & explanatory(log or []))
    if held:
        raise c.PaperError(f"{', '.join(held)} {'is an explanatory variable' if len(held) == 1 else 'are explanatory '
                           'variables'} of a logged test: a hypothesis's row stays in its table")
    body = proj.toml_dumps({"labels": d["labels"], "rows": {"order": d["order"], "omit": d["omit"]}})
    return proj.write_text(Path(root) / PATH, HEAD + "\n" + body)


def ordered(L: dict, terms: list[tuple]) -> list[tuple]:
    """terms [(role, key, tf)], in their default order, with those named in L's order put in that order among the
    places they take: a term it does not name (a test logged later, a term of another table) keeps its own place, so
    one project-wide order never lifts another table's constant or control above an explanatory variable."""
    rank = {t: i for i, t in enumerate(L["order"])}
    named = sorted((r for r in terms if term_of(r[1], r[2]) in rank), key=lambda r: rank[term_of(r[1], r[2])])
    it = iter(named)
    return [next(it) if term_of(r[1], r[2]) in rank else r for r in terms]


def terms(pp: c.Paper, ids) -> list[dict]:
    """The composer's rows for the tests ids: each term once, in the table's order, with its role ("x" when it is an
    explanatory variable of any of them), the codebook's name, the label (None: the name) and whether it is shown."""
    E = c.chosen(pp, ids)
    seen = list(dict.fromkeys((t["role"], t["key"], t["tf"]) for role in ("x", "c", "const") for e in E
                              for t in e["terms"] if t["role"] == role))
    L, out, done = pp.labels, [], set()
    for role, key, tf in ordered(pp.labels, seen):
        term = term_of(key, tf)
        if term in done:
            continue
        done.add(term)
        x = any(r == "x" and term_of(k, f) == term for r, k, f in seen)
        out.append({"term": term, "role": "x" if x else role, "name": c.name(pp, key, tf),
                    "label": L["labels"].get(term), "shown": x or term not in L["omit"]})
    return out
