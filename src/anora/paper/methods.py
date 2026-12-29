"""A methods paragraph built only from what the project records, in fixed sentences; a field it does
not record is written "not recorded". Each sentence carries the file it was read from: listed under
the paragraph in Markdown, a comment after the sentence in LaTeX.

    the boundaries     anora.toml [boundaries] and [study_area], sources.tsv (each boundary file's SHA-256)
    the grid           anora.toml [frame]: the H3 resolution and the equal-area projection
    each dataset used  recipes/<key>.toml (file, SHA-256, kind, codebook: modelled, native_level) and
                       matches/<key>.tsv (how many keys were matched exactly, confirmed, rejected, unmatched)
    each test          analyses/log.jsonl: estimator, standard errors, Conley cutoffs, the checks it ran
    the family         analyses/log.jsonl: the number of tests and the Benjamini-Hochberg adjustment
    the anchor         analyses/log.jsonl: Anora's version, the log's line count and its last hash, last of all, so
                       the published paper records the chain it reports (PLAN_1_0 0.4)
"""
from __future__ import annotations

import tomllib
from collections import Counter

from anora import project as proj
from anora.analysis.jobs import used_keys
from anora.ingest.recipe import read_matches
from anora.paper import common as c
from anora.paper.tables import PREAMBLE

KIND = {"points": "points located in each unit", "raster": "a raster summarised over each unit",
        "polygons": "values on other polygons, interpolated by area",
        "bridged": "a table on older units, bridged to the frame through a crosswalk",
        "lines": "lines (roads, rivers, borders) measured on each unit"}


def _v(x) -> str:
    """A recorded field as text; "not recorded" when missing or blank."""
    return c.NR if x is None or str(x).strip() == "" else str(x)


def _and(xs: list[str]) -> str:
    """"a", "a and b", "a, b and c"; "none" for an empty list."""
    return xs[0] if len(xs) == 1 else ", ".join(xs[:-1]) + " and " + xs[-1] if xs else "none"


def _datasets(pp: c.Paper, E: list[dict]) -> dict[str, list[tuple[str, list]]]:
    """{dataset key: [(variable key, the tests using it)]}, in order of first use."""
    out: dict[str, dict[str, list]] = {}
    for e in E:
        s = e["spec"]
        for k in dict.fromkeys(used_keys(s) + list(s.get("composite") or [])):
            if k == "composite":
                continue
            v = pp.ctx.variables.get(k) if pp.ctx is not None else None
            out.setdefault((v.layer if v is not None else None) or k, {}).setdefault(k, []).append(e)
    return {d: list(vs.items()) for d, vs in out.items()}


def sentences(pp: c.Paper, ids=None) -> list[tuple[str, str]]:
    """[(sentence, the file it comes from)] for the tests ids (default: every test shown that ran)."""
    p, E = pp.p, c.chosen(pp, ids)
    S: list[tuple[str, str]] = []
    levels = [f"{p.level_names[k]} (level {k})" for k in sorted(p.level_names)]
    where = p.study_area_label or f"{p.country_name or p.country} ({p.country})"
    S.append(((f"The units of {where} are, by level, {_and(levels)}, from {p.provider} administrative boundaries "
               f"(version {_v(p.provider_version)}; licence {_v(p.licence)})."), "anora.toml [boundaries]"))
    if p.level0_included is None:
        S.append(("The study area is every level-0 row of the boundary file.", "anora.toml (no [study_area])"))
    else:
        nm = p.level0_names
        # Decision 16: where the boundaries may not be redistributed, the level-0 rows are named by id only.
        inc = [f"{nm.get(i) or i} ({i})" if p.redistributable else i for i in p.level0_included]
        exc = [f"{nm.get(i) or i} ({i})" if p.redistributable else i for i in p.level0_excluded]
        S.append((f"The study area is the level-0 {'row' if len(inc) == 1 else 'rows'} {_and(inc)}"
                  + (f"; {_and(exc)} {'is' if len(exc) == 1 else 'are'} left out" if exc else "")
                  + (f" ({p.study_area_note})" if p.study_area_note else "") + ".", "anora.toml [study_area]"))
    if p.sources_path.is_file():
        for s in proj.read_sources(p):
            if not proj.is_dataset_source(s):
                S.append((f"The boundary file {s.path.name} has SHA-256 {_v(s.sha256)} (publisher {_v(s.publisher)}).",
                          "sources.tsv"))
    else:
        S.append((f"The boundary files and their SHA-256: {c.NR}.", "sources.tsv (absent)"))
    S.append(((f"Hexagons are H3 cells at resolution {p.h3_res}; areas are computed in the equal-area projection "
               f"{p.crs}."), "anora.toml [frame]"))

    for d, variables in _datasets(pp, E).items():
        rp = p.recipes_dir / f"{d}.toml"
        if not rp.is_file():
            S.append((f"Dataset {d}: its source file, SHA-256 and matching are {c.NR} (no recipe).",
                      f"recipes/{d}.toml (absent)"))
            continue
        r = tomllib.loads(rp.read_text(encoding="utf-8"))
        src = r.get("source") or {}
        kind = str(src.get("kind") or "table")
        S.append((f"Dataset {d} is read from {_v(src.get('file'))} (SHA-256 {_v(src.get('sha256'))}).",
                  f"recipes/{d}.toml"))
        if kind in ("table", "bridged"):
            mp = p.matches_dir / f"{d}.tsv"
            mt = r.get("match") or r.get("bridged") or {}
            lv = mt.get("level")
            to = p.level_names_plural.get(lv, f"level {lv} units") if isinstance(lv, int) else "units"
            if mp.is_file():
                h = Counter(x["how"] for x in read_matches(p, d).values())
                n = sum(h.values())
                S.append((f"Of its {c.count(n, 'distinct key')}, matched to {to} by {_v(mt.get('by'))}, "
                          f"{h['exact_code'] + h['exact_name']} matched exactly, {h['confirmed']} were confirmed by a "
                          f"person, {h['rejected']} were rejected and {h['unmatched']} remain unmatched"
                          + (f", {h['ambiguous']} ambiguous" if h["ambiguous"] else "") + ".", f"matches/{d}.tsv"))
            else:
                S.append((f"How its keys were matched to {to}: {c.NR}.", f"matches/{d}.tsv (absent)"))
            if kind == "bridged":
                S.append((f"It is {KIND[kind]}.", f"recipes/{d}.toml"))
        else:
            S.append((f"It has no key matching: it is {KIND.get(kind, kind)}.", f"recipes/{d}.toml"))
        for k, tests in variables:
            cb = pp.codebook.get(k) or {}
            mod = cb.get("modelled")
            nat = cb.get("native_level")
            lab = pp.ctx.label(k) if pp.ctx is not None else k
            # Tests whose unit is finer than the level the variable was measured at (hexagons are finer than any).
            coarse = sorted({str(e["id"]) for e in tests if isinstance(nat, int) and not isinstance(nat, bool) and (
                e["unit"] == "hex" or (pp.ctx is not None and nat < (pp.ctx.level_of or {}).get(e["unit"], nat)))})
            S.append((f"For {lab}, modelled: {c.NR if mod is None else 'yes' if mod else 'no'}"
                      + (f" ({cb['method']})" if mod and cb.get("method") else "")
                      + f"; native level: {c.NR if nat is None else f'{p.level_names.get(nat, nat)} (level {nat})'}"
                      + (f", coarser than the unit of test {_and(coarse)}" if coarse else "") + ".",
                      f"recipes/{d}.toml [[columns]]"))

    for e in E:
        s = e["spec"]
        xs = [c.name(pp, t["key"], t["tf"]) for t in c.x_terms(e)]
        cs = [c.name(pp, v["key"], v["tf"]) for v in s["c"]]
        est = (f"a Poisson regression with exposure {c.name(pp, s['exposure'])}" if s["model"] == "poisson"
               and s.get("exposure") else "a Poisson regression" if s["model"] == "poisson" else "an OLS regression")
        fe = c.fe_text(pp, e)
        S.append((f"Test {e['id']} is {est} of {c.name(pp, s['y']['key'], s['y']['tf'])} on {_and(xs)}"
                  + (f" with controls {_and(cs)}" if cs else " with no controls")
                  + f" at {c.unit_name(pp, e['unit'])} level (n = {e['n']}), with "
                  + ("no fixed effects" if fe == "none" else f"{fe} fixed effects")
                  + f", {c.se_text(pp, e)} standard errors, and Conley standard errors at cutoffs of "
                  f"{c.km(e.get('cuts'))} km.", "analyses/log.jsonl"))
        m = e.get("moran")
        pl = next((t["placebo"] for t in c.x_terms(e) if t.get("placebo")), None)
        f = e.get("frag")
        checks = [f"Moran's I of the residuals ({_v(m.get('method'))}; weights: {_v(m.get('w'))})" if m
                  else "Moran's I: not run",
                  f"a spatial-noise placebo with {pl.get('R', c.NR)} draws" if pl else "spatial-noise placebo: not run"]
        if f:
            drop = (f.get("drop") or {}).get("name")
            checks.append("fragility refits leaving out " + (f"{drop}, " if drop else "")
                          + f"each of {len(f.get('lopo') or [])} larger units in turn, and the most influential "
                          f"{c.unit_name(pp, e['unit'])}")
        else:
            checks.append("fragility refits: not run")
        S.append((f"Its checks: {_and(checks)}.", "analyses/log.jsonl"))

    S.append(((f"The analysis log holds {c.count(len(pp.log), 'test')} of "
              f"{c.count(pp.bh['m'], 'distinct hypothesis', 'distinct hypotheses')} ({pp.bh['hidden']} hidden from "
              f"its table); each headline p is also given adjusted by Benjamini-Hochberg across all {pp.bh['m']}. The "
              "headline p is the largest of the p from the test's own standard errors, the Conley p at each cutoff "
              "and the spatial-noise placebo p."), "analyses/log.jsonl"))
    S.append((anchor_sentence(pp), "analyses/log.jsonl"))
    return S


def anchor_sentence(pp: c.Paper) -> str:
    """The paragraph's last sentence: the version that wrote it, the log's line count and its last hash."""
    from anora import __version__
    if not pp.lines:
        return f"Analysed with Anora {__version__}. The analysis log is empty."
    if not pp.last:
        return (f"Analysed with Anora {__version__}. The analysis log has {c.count(pp.lines, 'line')}, written before "
                "its lines were hash-chained, so it has no hash to anchor.")
    return (f"Analysed with Anora {__version__}. The analysis log has {c.count(pp.lines, 'line')}; its last hash is "
            f"{pp.last}; the replication package's results/verify_log.py checks the chain up to it.")


def to_md(S: list[tuple[str, str]]) -> str:
    """The paragraph in Markdown, then a numbered list of each sentence's file."""
    return ("## Methods\n\n" + " ".join(c.md(s) for s, _ in S) + "\n\nWhere each sentence comes from:\n\n"
            + "\n".join(f"{i}. {c.md(src)}" for i, (_, src) in enumerate(S, 1)) + "\n")


def to_tex(S: list[tuple[str, str]], standalone: bool = False) -> str:
    """The paragraph in LaTeX, one sentence a line with its file as a % comment (LaTeX joins the lines)."""
    body = [r"\section*{Methods}", *[f"{c.tex(s)} % {i}: {src}" for i, (s, src) in enumerate(S, 1)]]
    head = ["% Anora: a methods paragraph from recorded choices only; each line's comment names its file."]
    if standalone:
        return "\n".join([*head, *PREAMBLE, *body, r"\end{document}"]) + "\n"
    return "\n".join([*head, *body]) + "\n"


def render(pp: c.Paper, fmt: str, ids=None, standalone: bool = False) -> str:
    """The methods paragraph as "md", else LaTeX."""
    S = sentences(pp, ids)
    return to_md(S) if fmt == "md" else to_tex(S, standalone)
