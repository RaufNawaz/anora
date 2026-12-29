"""Merging two analysis logs (PLAN_1_0 MERGE; Rauf's decision 6 of 26 December 2026): a merge line with two parents.

Two co-authors who log tests on two branches each append to analyses/log.jsonl, a hash chain that is never
rewritten (anora.analysis.log). Re-chaining one side would change every hash on it, so any anchor recorded from that
branch would stop verifying. Instead the merged log is ours as it stands, then every line of theirs that ours does
not already hold, unchanged and in its order, then one merge line:

    {"type": "event", "event": "merge", "parents": [<ours' last hash>, <theirs' last hash>], "base": <hash>,
     "lines": {"ours": n, "theirs": n}, "bh": {"ours": m, "theirs": m, "merged": m}, "aliases": {...},
     "anora": {version, commit, lock}, "ts": ..., "by": ..., "prev": <theirs' last hash>, "hash": ...}

base is the last line of the merge base's log (the last line both sides shared; 64 zeros when the two logs were
begun apart); bh holds the Benjamini-Hochberg family sizes before and after (the merged family is every hypothesis
of both, each at its first run's p, ours first). Every hash either side ever wrote still verifies; the v3 checker
(anora.analysis.verify_log) follows the two parents.

The merge is refused, in one sentence, when either side rewrote or removed a line the merge base held (a rewritten
prefix), when either side's chain is broken, and when both sides sealed or amended the plan (two plan seals).

When both sides logged the same test id (the same initials on two machines: "rn-3" twice), theirs' test keeps its
line and its hash; the merge line records an alias, {<that line's hash>: "rn-5"}, a fresh id read in its place
(anora.analysis.log.read_lines), and the same for theirs' events about it. A hashed line is never renamed. git still
stops on that test's own files (analyses/units/<id>.json on both branches: an add/add conflict), which a person
resolves (docs/TROUBLESHOOTING.md).

git runs the merge as a merge driver (`anora log merge-driver %O %A %B %P`), which `anora log merge-driver
--install` sets up when asked, never by itself: the project's .gitattributes line
"analyses/log.jsonl merge=anora-log" (new projects carry it) and the `merge.anora-log` entries in the repository's
.git/config. The first merge makes the project format 2, so a build that reads only format 1 opens it read-only.
git's merge commit cannot carry a change the driver makes to anora.toml, so the driver says to run `--install`
once the merge is done: it writes format_version = 2 into anora.toml, to be committed.
"""
from __future__ import annotations

import json
import re
import shlex
import subprocess
import sys
from pathlib import Path

from anora import gitrun
from anora import project as proj
from anora.analysis.log import LOG, _now, _plain, aliases, build, read_lines
from anora.analysis.verify_log import ZERO, check, seal
from anora.stats.run import bh

DRIVER = "anora-log"
ATTRIBUTE = f"{LOG.as_posix()} merge={DRIVER}"
FORMAT = 2              # a project whose log holds a merge line
_SEALS = ("plan-sealed", "plan-amended")
_ONE = re.compile(r"(?m)^format_version = 1$")


class MergeRefused(proj.ProjectError):
    """The two logs cannot be merged without rewriting a line (the message says why, in one sentence)."""


def _lines(text: str) -> list[str]:
    """The non-blank lines, without the CR a CRLF checkout adds."""
    return [x.rstrip("\r") for x in text.split("\n") if x.strip()]


def _hash(line: str) -> str:
    """A sealed line's hash (its last 64 hex before the closing quote and brace)."""
    return line[-66:-2]


def _fresh(old: str, taken: set) -> str:
    """"<prefix>-<n>" for the first n above every id of that prefix in taken."""
    pre = old.rsplit("-", 1)[0] + "-"
    n = [int(i[len(pre):]) for i in taken if isinstance(i, str) and i.startswith(pre) and i[len(pre):].isdigit()]
    return f"{pre}{max(n, default=0) + 1}"


def _aliases(ours: list[dict], theirs_all: list[dict], new: list[dict]) -> dict[str, str]:
    """{line hash: fresh id} for each of theirs' new tests whose id ours already holds, and each of theirs' new
    events whose "of" names a test ours reads under another id."""
    a_alias, b_alias = aliases(ours), aliases(theirs_all)
    taken = {a_alias.get(o.get("hash"), o.get("id")) for o in ours if o.get("type") == "test"}
    taken |= {b_alias.get(o.get("hash"), o.get("id")) for o in theirs_all if o.get("type") == "test"}
    ours_id = {o["hash"]: a_alias.get(o["hash"], o.get("id")) for o in ours if o.get("type") == "test"}
    out: dict[str, str] = {}
    held = {i for i in ours_id.values()}
    for o in new:
        if o.get("type") != "test":
            continue
        logged = b_alias.get(o["hash"], o.get("id"))
        if logged in held:
            if not isinstance(logged, str) or "-" not in logged:
                raise MergeRefused(f"both sides logged a test with the id {logged!r}, which cannot take an alias")
            out[o["hash"]] = _fresh(logged, taken | set(out.values()))
        held.add(out.get(o["hash"], logged))
    # An event of theirs names a test by the id theirs reads it under; the merged log may read that test otherwise.
    theirs_test = {b_alias.get(o["hash"], o.get("id")): o["hash"] for o in theirs_all if o.get("type") == "test"}
    for o in new:
        if o.get("type") == "event" and "of" in o:
            h = theirs_test.get(b_alias.get(o["hash"], o["of"]))
            now = out.get(h) or ours_id.get(h) if h is not None else None
            if now is not None and now != b_alias.get(o["hash"], o["of"]):
                out[o["hash"]] = now
    return out


def merge_texts(base: str, ours: str, theirs: str, by: str) -> tuple[str, dict | None]:
    """(the merged log's text, its merge line or None when one side already holds the other) for three versions of
    analysis/log.jsonl: the merge base's, ours and theirs. MergeRefused when they cannot be merged."""
    o, a, b = _lines(base), _lines(ours), _lines(theirs)
    for name, side in (("ours", a), ("theirs", b)):
        if not side:
            continue
        ok, msg = check(side)
        if not ok:
            raise MergeRefused(f"the analysis log on {name} does not verify ({msg[0]}); restore it from its last "
                               "commit (`git checkout <commit> -- analyses/log.jsonl`) and merge again")
    # A criss-cross history: git merges the two merge bases into a virtual one with this driver, whose merge line
    # neither side holds. A merge line missing from both sides is that artefact, not a rewrite.
    either = {_hash(x) for x in a} | {_hash(x) for x in b}
    made = {_hash(x) for x in o if _hash(x) not in either and '"event":"merge"' in x}
    for name, side in (("ours", a), ("theirs", b)):
        held = {_hash(x) for x in side} | made
        lost = next((i for i, x in enumerate(o, start=1) if _hash(x) not in held), None)
        if lost is not None:
            raise MergeRefused(f"the analysis log on {name} rewrote or removed line {lost}, which both sides held at "
                               "the merge base, and a logged line is never rewritten: restore the log from the last "
                               "commit that held it and merge again")
    a_hashes, b_hashes = {_hash(x) for x in a}, {_hash(x) for x in b}
    if b_hashes <= a_hashes:
        return ("\n".join(a) + "\n" if a else ""), None
    if a_hashes <= b_hashes:
        return "\n".join(b) + "\n", None
    new = [x for x in b if _hash(x) not in a_hashes]
    ao, bo, no = [json.loads(x) for x in a], [json.loads(x) for x in b], [json.loads(x) for x in new]
    shared = a_hashes & b_hashes
    seal_a = next((i for i, x in enumerate(ao, 1) if x.get("event") in _SEALS and x["hash"] not in shared), None)
    seal_b = next((i for i, x in enumerate(bo, 1) if x.get("event") in _SEALS and x["hash"] not in shared), None)
    if seal_a and seal_b:
        raise MergeRefused(f"both sides sealed or amended the plan (line {seal_a} of ours, line {seal_b} of theirs), "
                           "and a log holds one sealed plan: agree the plan on one branch, then merge")
    alias = _aliases(ao, bo, no)
    o = [x for x in o if _hash(x) not in made]
    if o:
        base_hash = _hash(o[-1])
    else:
        k = next((i for i, (x, y) in enumerate(zip(a, b, strict=False)) if x != y), min(len(a), len(b)))
        base_hash = _hash(a[k - 1]) if k else ZERO
    line = {"type": "event", "event": "merge", "parents": [_hash(a[-1]), _hash(b[-1])], "base": base_hash,
            "lines": {"ours": len(a) - len(shared), "theirs": len(new)},
            "bh": {"ours": bh(read_lines(ao))["m"], "theirs": bh(read_lines(bo))["m"]},
            **({"aliases": alias} if alias else {}), "anora": build(), "ts": _now(), "by": by}
    merged = [*ao, *no, line]
    line["bh"]["merged"] = bh(read_lines(merged))["m"]
    text = "\n".join([*a, *new, seal({**_plain(line), "prev": _hash(b[-1])})]) + "\n"
    return text, json.loads(text.rsplit("\n", 2)[-2])


def _format_1(project_dir) -> bool:
    """The project's anora.toml says format_version = 1."""
    path = Path(project_dir) / proj.TOML_NAME
    return path.is_file() and _ONE.search(path.read_text(encoding="utf-8")) is not None


def raise_format(project_dir) -> bool:
    """Write format_version = 2 into the project's anora.toml when it says 1 (changing that line only). True when
    it was changed."""
    path = Path(project_dir) / proj.TOML_NAME
    if not path.is_file():
        return False
    text = path.read_text(encoding="utf-8")
    new, n = _ONE.subn(f"format_version = {FORMAT}", text, count=1)
    if n:
        proj.write_text(path, new)
    return bool(n)


def driver(base: str, ours: str, theirs: str, path: str | None = None, say=print, err=None) -> int:
    """git's merge driver: merge the three files, writing the result over ours (%A). 0 on success; 1 with one
    sentence on stderr, ours left as it was, when the merge is refused or ours cannot be written (git then reports a
    conflict). path (%P) is the log's path in the repository, from which the project folder (two levels up) is found."""
    from anora.analysis.log import writing
    from anora.author import author
    err = err or (lambda m: print(m, file=sys.stderr, flush=True))
    project = Path(path).parent.parent if path else None
    if project is not None and not (project / proj.TOML_NAME).is_file():
        project = None
    try:
        texts = [Path(f).read_text(encoding="utf-8") if Path(f).is_file() else "" for f in (base, ours, theirs)]
        who = author(project if project is not None else Path.cwd())
        if project is not None:
            with writing(project):
                text, line = merge_texts(*texts, by=who)
        else:
            text, line = merge_texts(*texts, by=who)
    except MergeRefused as e:
        err(f"anora: the analysis log was not merged: {e}")
        return 1
    try:
        proj.write_text(Path(ours), text)                 # whole or not at all: ours stays as it was
    except OSError as e:
        err(f"anora: the analysis log was not merged: {ours} could not be written ({e.strerror or e}); it is as it was")
        return 1
    if line is not None:
        n = len(line.get("aliases") or {})
        say(f"anora: analysis log merged: {line['lines']['theirs']} line(s) of theirs after {line['lines']['ours']} "
            f"of ours, joined by a merge line; BH family {line['bh']['ours']} and {line['bh']['theirs']} before, "
            f"{line['bh']['merged']} after" + (f"; {n} id alias(es) recorded" if n else ""))
        # git's merge commit would leave out a change to anora.toml made here (and git overwrites it when theirs
        # changed anora.toml), so the raise to format 2 is a step after the merge, said plainly.
        if project is not None and _format_1(project):
            say(f"anora: a merged log makes this project format {FORMAT}, and git's merge commit cannot carry that "
                f"change to {proj.TOML_NAME}: once the merge is done, run `anora log merge-driver --install`, which "
                f"writes format_version = {FORMAT}, and commit {proj.TOML_NAME}")
    return 0


def _git(folder: Path, *args: str) -> str:
    """git's stdout in folder; ProjectError when git fails."""
    try:
        p = gitrun.run(folder, *args, write=args[0] == "config" and "--get" not in args)
    except (OSError, subprocess.SubprocessError) as e:
        raise proj.ProjectError(f"git could not be run: {e}") from None
    if p.returncode != 0:
        raise proj.ProjectError(f"git {' '.join(args)}: {p.stderr.strip() or f'exit code {p.returncode}'}")
    return p.stdout


def command() -> str:
    """The driver's command line as git runs it (through sh): this Python, so the right Anora answers."""
    return f"{shlex.quote(sys.executable)} -m anora.cli log merge-driver %O %A %B %P"


def install(project_dir) -> list[str]:
    """Set up the merge driver for the project's git repository, when asked (`anora log merge-driver --install`):
    the .gitattributes line in the project folder, and merge.anora-log.name and merge.anora-log.driver in the
    repository's own .git/config (never the global one); after a merge, format_version = 2 in anora.toml. Returns
    what was written (or is still to commit), one sentence each. ProjectError when the project is not in a git
    repository."""
    folder = Path(project_dir)
    _git(folder, "rev-parse", "--show-toplevel")
    done = []
    ga = folder / ".gitattributes"
    text = ga.read_text(encoding="utf-8") if ga.is_file() else ""
    if ATTRIBUTE not in _lines(text):
        proj.write_text(ga, text + ("" if not text or text.endswith("\n") else "\n") + ATTRIBUTE + "\n")
        done.append(f'.gitattributes: added "{ATTRIBUTE}" (commit it, so co-authors\' merges use the driver too)')
    for key, value in (("name", "Anora analysis log (a merge line with two parents)"), ("driver", command())):
        have = gitrun.run(folder, "config", "--local", "--get", f"merge.{DRIVER}.{key}").stdout.strip()
        if have != value:
            _git(folder, "config", "--local", f"merge.{DRIVER}.{key}", value)
            done.append(f"git config --local merge.{DRIVER}.{key} {value}")
    # After a merge: the log holds a merge line, so the project is format 2 (git's merge commit cannot carry it).
    log = folder / LOG
    if log.is_file() and b'"event":"merge"' in log.read_bytes():
        if raise_format(folder):
            done.append(f"{proj.TOML_NAME}: format_version = {FORMAT}, as the analysis log holds a merge line "
                        f"(commit it)")
        else:
            try:
                committed = _git(folder, "show", f"HEAD:./{proj.TOML_NAME}")
            except proj.ProjectError:
                committed = ""
            if _ONE.search(committed):
                done.append(f"{proj.TOML_NAME} says format_version = {FORMAT}, which the last commit does not: "
                            f"commit it")
    return done
