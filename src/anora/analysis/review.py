"""The co-author review sheet ("A day in 2029", item 10, docs/VISION.md): what changed in a project since a point
a co-author last saw, read from the project's own records.

    anora review --git REF      since a git commit (a pull: `anora review --git ORIG_HEAD`), comparing the log and
                                the match verdicts with the versions in that commit
    anora review --since HASH   since a line of the analysis log (a hash recorded earlier, e.g. a plan's seal)

The analysis log is append-only (anora.analysis.log): the old log must be a prefix of the new one, line for line.
If it is not, the review says where the two part, because a line was rewritten or removed after the co-author saw
it. Then it lists, by author, every line added since: tests (with their estimates), hidden or shown tests, plan
and round events; and every match verdict added or changed (matches/<key>.tsv), with who decided it and when.

After a pull (PLAN_1_0 REVIEW-AFTER-PULL; a merged log, anora.analysis.merge, is compared by line hash, as the other
side's lines can come before the old ones) it also says, per person, how many tests, hides and verdicts they added;
lists each new test, struck through when it is hidden now, and each earlier test hidden since; and gives every
Benjamini-Hochberg adjusted p the new lines moved ("sample-3: 0.118 before, 0.141 after"), with the family's size
before and after and whose tests joined it. Checks opened (check-viewed lines, decision 7) are counted apart, never
as tests.

R first for an R-using co-author (PLAN_1_0 0.4; docs/VISION_1_0.md "An R-using co-author sees R first in code
views"): nothing records a person's language (user.json holds only their initials), so the log's own record decides
it: the reader (the author slug `by` records on this computer) is R-using when more of their own reruns ("rerun"
events, F10) and code runs ("code-run") are in R than in either other language. code_langs gives the order: R, Stata,
Python for them, Stata, R, Python (the code views' own) for anyone else; GET /api/user gives it to the code views.
The review names no rerun: an adjusted p moves with its BH family, and `anora run` compares the test's own estimates.
"""
from __future__ import annotations

import csv
import io
import json
import re
import subprocess
from pathlib import Path

from anora import gitrun
from anora import project as proj
from anora.analysis.log import LOG, _decode, _is_v2, aliases, read_lines
from anora.analysis.verify_log import verify as verify_chain
from anora.stats.run import _truthy, bh, head_p, hyp_key

LANGS = ("stata", "r", "python")              # the code views' order (web/src/ResultCard.tsx)


def code_langs(raw: list[dict], who: str) -> list[str]:
    """The languages in the order who's code views show them: R first when more of who's own reruns and code runs in
    the log (raw, as stored) are in R than in Stata and than in Python; LANGS otherwise (see the module's docstring)."""
    n = dict.fromkeys(LANGS, 0)
    for o in raw:
        if o.get("type") == "event" and o.get("by") == who and o.get("event") in ("rerun", "code-run"):
            lang = o.get("lang") if o.get("event") == "rerun" else o.get("language")
            if lang in n:
                n[lang] += 1
    return ["r", "stata", "python"] if n["r"] > max(n["stata"], n["python"]) else list(LANGS)


class ReviewError(proj.ProjectError):
    """The point to review from cannot be read (the message says why)."""


def _git(project_dir: Path, *args: str) -> str | None:
    """git's stdout, or None when the path does not exist at that commit; ReviewError when git cannot answer."""
    try:
        p = gitrun.run(project_dir, *args)
    except (OSError, subprocess.SubprocessError) as e:
        raise ReviewError(f"git could not be run: {e}") from None
    if p.returncode != 0:
        # git show's wording for a path absent at the commit: an answer, not a failure.
        if "does not exist" in p.stderr or "exists on disk, but not in" in p.stderr:
            return None
        raise ReviewError(f"git {' '.join(args)}: {p.stderr.strip() or f'exit code {p.returncode}'}")
    return p.stdout


def _rel(project_dir: Path, path: Path) -> str:
    """path relative to the repository's top, as `git show REF:path` takes it."""
    top = _git(project_dir, "rev-parse", "--show-toplevel")
    return path.resolve().relative_to(Path(top.strip()).resolve()).as_posix()


def _lines(text: str) -> list[str]:
    """The non-blank lines, without the CR a CRLF checkout adds, so old and new compare line for line."""
    return [x.rstrip("\r") for x in text.split("\n") if x.strip()]


# A commit name that git cannot read as an option (no leading "-"); ".." ranges are refused below.
_REF = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_./~^@{}-]*")


def old_from_git(project_dir, ref: str) -> tuple[list[str], dict[str, str]]:
    """(the log's lines at ref, {matches file name: its text at ref})."""
    if not _REF.fullmatch(ref or "") or ".." in ref:
        raise ReviewError(f"{ref!r} is not a commit name (a hash, a branch, a tag, HEAD~1, ORIG_HEAD)")
    root = Path(project_dir)
    log = _git(root, "show", f"{ref}:{_rel(root, root / LOG)}")
    olds = {}
    md = root / "matches"
    # The trailing "/" lists the folder's files rather than the folder itself.
    names = _git(root, "ls-tree", "--name-only", f"{ref}", _rel(root, md) + "/") if md.is_dir() else ""
    for n in (names or "").splitlines():
        if n.endswith(".tsv"):
            olds[Path(n).name] = _git(root, "show", f"{ref}:{n}") or ""
    return _lines(log or ""), olds


def old_from_hash(project_dir, line_hash: str) -> list[str]:
    """The log's lines up to and including the one sealed with line_hash: the log as it was then."""
    lines = _lines((Path(project_dir) / LOG).read_text(encoding="utf-8")) if (Path(project_dir) / LOG).is_file() else []
    for i, x in enumerate(lines):
        if x.endswith(f'"hash":"{line_hash}"}}'):
            return lines[:i + 1]
    raise ReviewError(f"no line of the analysis log has the hash {line_hash}")


def _verdicts(text: str) -> dict[tuple[str, str], dict]:
    """A matches TSV's rows by (source_key, source_parent), the pair that names one source unit."""
    rows = list(csv.DictReader(io.StringIO(text), delimiter="\t")) if text else []
    return {(r.get("source_key", ""), r.get("source_parent", "")): r for r in rows}


def review(project_dir, *, ref: str | None = None, since: str | None = None) -> dict:
    """{since, chain: (ok, lines), diverged: line number or None, added: [log objects], verdicts: [{dataset,
    source_key, was, now}], authors}."""
    root = Path(project_dir)
    if (ref is None) == (since is None):
        raise ReviewError("say since when: --git REF or --since HASH")
    olds: dict[str, str] | None = None
    if ref is not None:
        old, olds = old_from_git(root, ref)
    else:
        old = old_from_hash(root, since)
    path = root / LOG
    new = _lines(path.read_text(encoding="utf-8")) if path.is_file() else []
    if any('"event":"merge"' in x for x in new):
        # A merged log (anora.analysis.merge) holds the old lines, but not always as a prefix: after a pull of a merge
        # someone else made, the other side's lines come first. Nothing was rewritten while every old hash is held.
        now, then = {x[-66:-2] for x in new}, {x[-66:-2] for x in old}
        diverged = next((i for i, x in enumerate(old, 1) if x[-66:-2] not in now), None)
        added = [json.loads(x) for x in new if x[-66:-2] not in then] if diverged is None else []
    else:
        diverged = next((i + 1 for i, (a, b) in enumerate(zip(old, new, strict=False)) if a != b), None)
        if diverged is None and len(old) > len(new):  # lines removed from the end
            diverged = len(new) + 1
        # After a rewrite, "added since" has no meaning, so nothing is listed.
        added = [json.loads(x) for x in new[len(old):]] if diverged is None else []
    verdicts = []
    if olds is not None:
        md = root / "matches"
        now = {f.name: f.read_text(encoding="utf-8") for f in sorted(md.glob("*.tsv"))} if md.is_dir() else {}
        for name in sorted(set(now) | set(olds)):
            a, b = _verdicts(olds.get(name, "")), _verdicts(now.get(name, ""))
            for k in sorted(set(a) | set(b)):
                # A verdict counts when its unit changed or the row was added or removed.
                if (a.get(k) or {}).get("unit_id") != (b.get(k) or {}).get("unit_id") or k not in a or k not in b:
                    verdicts.append({"dataset": Path(name).stem, "source_key": k[0], "source_parent": k[1],
                                     "was": a.get(k), "now": b.get(k)})
    ok, msg = verify_chain(path) if path.is_file() else (True, ["no analysis log"])
    authors = sorted({o.get("by") or "not recorded" for o in added}
                     | {(v["now"] or v["was"] or {}).get("by") or "not recorded" for v in verdicts})
    return {"since": f"git {ref}" if ref else f"log line {since}", "chain": (ok, msg), "diverged": diverged,
            "old_lines": len(old), "added": added, "verdicts": verdicts, "authors": authors,
            **after_pull([json.loads(x) for x in old], [json.loads(x) for x in new], added, verdicts)}


def after_pull(old: list[dict], new: list[dict], added: list[dict], verdicts: list[dict]) -> dict:
    """What a pull brought, from the log's lines then and now (as stored) and review()'s added lines and verdicts:
    {people: {by: {tests, hidden, shown, verdicts, other, checks}}, tests: [{id, logged, by, hidden}],
    hidden_since: [ids],
    bh: {before, after, moved: [{id, term, before, after}], joined: {by: tests}}}."""
    alias = aliases(new)
    views = {json.dumps(v.get("id")): v for v in read_lines(new)}
    people: dict[str, dict] = {}

    def count(by, what):
        row = people.setdefault(by or "not recorded", {"tests": 0, "hidden": 0, "shown": 0, "verdicts": 0, "other": 0,
                                                       "checks": 0})     # checks: opened, never tests (decision 7)
        row[what] += 1
    tests = []
    for o in added:
        if o.get("format") == "anora-log":
            count(o.get("by"), "other")
        elif o.get("type", "test") == "test":
            i = alias.get(o.get("hash"), o.get("id"))
            tests.append({"id": i, "logged": o.get("id"), "by": o.get("by"),
                          "hidden": bool(views.get(json.dumps(i), {}).get("cleared"))})
            count(o.get("by"), "tests")
        elif o.get("event") == "hide":
            count(o.get("by"), "hidden" if o.get("hidden") else "shown")
        elif o.get("event") == "check-viewed":
            count(o.get("by"), "checks")
        else:
            count(o.get("by"), "other")
    for v in verdicts:
        count((v["now"] or v["was"] or {}).get("by"), "verdicts")
    seen = {json.dumps(t["id"]) for t in tests} | {json.dumps(v.get("id")) for v in read_lines(old) if v.get("cleared")}
    hidden_since = [v["id"] for k, v in views.items() if v.get("cleared") and k not in seen]
    return {"people": people, "tests": tests, "hidden_since": hidden_since, "bh": moved_p(old, new)}


def moved_p(old: list[dict], new: list[dict]) -> dict:
    """Benjamini-Hochberg over the log then and now: {before, after (family sizes), moved: [{id, term, before,
    after}] for each hypothesis of then whose adjusted p is not what it was (named by the test that first ran it, as
    BH counts it), joined: {by: tests that brought a hypothesis new to the family}}."""
    then, now = read_lines(old), read_lines(new)
    a, b = bh(then), bh(now)
    first: dict[str, tuple] = {}
    for e in then:
        if not _truthy(e.get("error")):
            for t in e.get("terms", []):
                if t["role"] == "x" and head_p(t) is not None:
                    first.setdefault(hyp_key(e, t), (e["id"], t["key"] + ("" if t.get("tf", "none") == "none"
                                                                          else ":" + t["tf"])))
    moved = [{"id": i, "term": term, "before": a["adjusted"][k], "after": b["adjusted"].get(k)}
             for k, (i, term) in first.items() if b["adjusted"].get(k) != a["adjusted"][k]]
    joined: dict[str, int] = {}
    # The tests new since then: by line hash, as a merged log need not hold the old lines as a prefix.
    held = {o.get("hash") for o in old if o.get("hash")}
    fresh = ([v for o, v in zip([o for o in new if o.get("type") == "test"], now, strict=True)
              if o.get("hash") not in held] if _is_v2(new) else now[len(then):])
    for e in fresh:
        if not _truthy(e.get("error")) and any(t["role"] == "x" and head_p(t) is not None
                                               and hyp_key(e, t) not in a["adjusted"] for t in e.get("terms", [])):
            joined[e.get("by") or "not recorded"] = joined.get(e.get("by") or "not recorded", 0) + 1
    return {"before": a["m"], "after": b["m"], "moved": moved, "joined": joined}


def _p_pair(a: float, b: float) -> tuple[str, str]:
    """Two adjusted p as text, with as many digits as tell them apart (3 significant, else 6)."""
    for d in (3, 6):
        x, y = f"{a:.{d}g}", f"{b:.{d}g}"
        if x != y:
            return x, y
    return f"{a:.6g}", f"{b:.6g}"


def _test_text(o: dict) -> str:
    """A test line's estimates in one line: each explanatory variable's b and headline p."""
    e = _decode({k: v for k, v in o.items() if k not in ("prev", "hash", "type")})
    if e.get("error"):
        return f"did not run: {e['error']}"
    terms = [t for t in e.get("terms", []) if t.get("role") == "x"]
    return "; ".join(f"{t.get('key')}: b = {t.get('b'):.4g}, headline p = {head_p(t):.3g}" for t in terms
                     if isinstance(t.get("b"), (int, float)) and isinstance(head_p(t), (int, float))) or "no estimate"


def _line_text(o: dict) -> tuple[str, str]:
    """(what, detail) of one log line for the review table."""
    if o.get("format") == "anora-log":
        return "log begun", f"anora-log v{o.get('v')}" + (f"; {o['note']}" if o.get("note") else "")
    if o.get("type", "test") == "test":  # a v1 line has no type and is a test
        return f"test #{o.get('id')}", f"{o.get('statement') or ''} ({_test_text(o)})"
    ev = o.get("event")
    if ev == "hide":
        return f"{'hid' if o.get('hidden') else 'showed'} #{o.get('of')}", ""
    if ev == "check-viewed":
        args = " ".join(f"{k}={v}" for k, v in (o.get("params") or {}).items())
        return f"opened check {o.get('check')} of #{o.get('of')}", f"{args} (result SHA-256 {o.get('sha256')})".lstrip()
    if ev in ("plan-sealed", "plan-amended"):
        return ev, f"plan SHA-256 {o.get('plan_sha256')}" + (f"; reason: {o.get('reason')}" if o.get("reason") else "")
    if ev == "merge":
        b, n = o.get("bh") or {}, len(o.get("aliases") or {})
        return "merge", (f"{(o.get('lines') or {}).get('theirs')} line(s) of another branch joined; BH family "
                         f"{b.get('ours')} and {b.get('theirs')} before, {b.get('merged')} after"
                         + (f"; {n} id alias(es)" if n else ""))
    if ev and ev.startswith("round-"):
        return ev, " ".join(str(o.get(k)) for k in ("round", "request", "title", "text", "tests", "note") if o.get(k))
    return str(ev or o.get("type")), ""


def to_md(r: dict) -> str:
    """The review sheet as Markdown, from review()'s result."""
    ok, msg = r["chain"]
    L = [f"# Review since {r['since']}", ""]
    if r["diverged"] is not None:
        L += [(f"**The analysis log was rewritten:** its line {r['diverged']} is not the line {r['diverged']} of the log "
              f"at {r['since']} ({r['old_lines']} lines then). A line was edited, removed or reordered after it was "
              "seen; the log is append-only, so nothing after that point is listed as new."), ""]
    L += [f"The analysis log's chain now: {' '.join(msg) if ok else 'BROKEN, ' + ' '.join(msg)}", "",
          (f"Added since: {len(r['added'])} log line(s), {len(r['verdicts'])} match verdict(s) added or changed. "
          f"Authors: {', '.join(r['authors']) or 'none'}."), ""]
    if r["added"]:
        L += ["## Log lines added", "", "| when | by | what | detail |", "|---|---|---|---|"]
        for o in r["added"]:
            what, detail = _line_text(o)
            L.append(f"| {o.get('ts', '')} | {o.get('by') or 'not recorded'} | {what} | {detail.replace('|', '/')} |")
        L.append("")
    if r["verdicts"]:
        L += ["## Match verdicts added or changed", "", "| dataset | key | was | now | decided by | when |",
              "|---|---|---|---|---|---|"]
        for v in r["verdicts"]:
            was = (v["was"] or {}).get("unit_id", "—") if v["was"] else "(new)"
            now = v["now"] or {}
            L.append(f"| {v['dataset']} | {v['source_key']}{' / ' + v['source_parent'] if v['source_parent'] else ''} | "
                     f"{was or '(left out)'} | {(now.get('unit_id') or '(left out)') if v['now'] else '(removed)'} | "
                     f"{now.get('by') or 'not recorded'} | {now.get('decided') or ''} |")
        L.append("")
    return "\n".join(L + _after_pull_md(r))


def _after_pull_md(r: dict) -> list[str]:
    """The sheet's after-a-pull part: by person, the new and hidden tests, the adjusted p the new lines moved."""
    L = []
    if r.get("people") and r["diverged"] is None:
        L += ["## By person", "",
              "| person | new tests | hid | showed | match verdicts | other lines | checks opened |",
              "|---|---|---|---|---|---|---|"]
        L += [f"| {by} | {c['tests']} | {c['hidden']} | {c['shown']} | {c['verdicts']} | {c['other']} | {c['checks']} |"
              for by, c in sorted(r["people"].items())]
        L += ["", "Checks opened are on-demand checks looked at (decision 7): never tests, never in the adjustment."]
        L.append("")
    if r.get("tests") or r.get("hidden_since"):
        L += ["## New and hidden tests", ""]
        for t in r.get("tests", []):
            name = f"test #{t['id']}" + (f" (logged as {t['logged']})" if t["logged"] != t["id"] else "")
            L.append(f"- {'~~' + name + '~~ hidden' if t['hidden'] else name}, by {t['by'] or 'not recorded'}")
        L += [f"- ~~test #{i}~~ hidden since" for i in r.get("hidden_since", [])]
        L.append("")
    b = r.get("bh")
    if b and r["diverged"] is None and (b["moved"] or b["joined"] or b["before"] != b["after"]):
        joined = "; ".join(f"{n} test{'' if n == 1 else 's'} by {by} joined the family"
                           for by, n in sorted(b["joined"].items()))
        L += ["## Adjusted p the new lines moved", "",
              f"Benjamini-Hochberg family: {b['before']} hypotheses before, {b['after']} after" +
              (f"; {joined}." if joined else "."), ""]
        for m in b["moved"]:
            if m["after"] is None:
                L.append(f"- {m['id']} ({m['term']}): {m['before']:.3g} before, no longer in the family")
                continue
            x, y = _p_pair(m["before"], m["after"])
            L.append(f"- {m['id']} ({m['term']}): {x} before, {y} after")
        if not b["moved"]:
            L.append("No adjusted p of an earlier test moved.")
        L.append("")
    return L
