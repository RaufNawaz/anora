"""The co-author review sheet ("A day in 2029", item 10, docs/VISION.md): what changed in a project since a point
a co-author last saw, read from the project's own records.

    anora review --git REF      since a git commit (a pull: `anora review --git ORIG_HEAD`), comparing the log and
                                the match verdicts with the versions in that commit
    anora review --since HASH   since a line of the analysis log (a hash recorded earlier, e.g. a plan's seal)

The analysis log is append-only (anora.analysis.log): the old log must be a prefix of the new one, line for line.
If it is not, the review says where the two part, because a line was rewritten or removed after the co-author saw
it. Then it lists, by author, every line added since: tests (with their estimates), hidden or shown tests, plan
and round events; and every match verdict added or changed (matches/<key>.tsv), with who decided it and when.
"""
from __future__ import annotations

import csv
import io
import json
import re
import subprocess
from pathlib import Path

from anora import project as proj
from anora.analysis.log import LOG, _decode
from anora.analysis.verify_log import verify as verify_chain
from anora.stats.run import head_p


class ReviewError(proj.ProjectError):
    """The point to review from cannot be read (the message says why)."""


def _git(project_dir: Path, *args: str) -> str | None:
    """git's stdout, or None when the path does not exist at that commit; ReviewError when git cannot answer."""
    try:
        p = subprocess.run(["git", *args], cwd=project_dir, capture_output=True, encoding="utf-8", errors="replace",
                           timeout=60, check=False)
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
            "old_lines": len(old), "added": added, "verdicts": verdicts, "authors": authors}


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
    if o.get("type", "test") == "test":  # a v1 line has no type and is a test
        return f"test #{o.get('id')}", f"{o.get('statement') or ''} ({_test_text(o)})"
    ev = o.get("event")
    if ev == "hide":
        return f"{'hid' if o.get('hidden') else 'showed'} #{o.get('of')}", ""
    if ev in ("plan-sealed", "plan-amended"):
        return ev, f"plan SHA-256 {o.get('plan_sha256')}" + (f"; reason: {o.get('reason')}" if o.get("reason") else "")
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
    return "\n".join(L)
