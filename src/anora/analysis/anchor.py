"""Anchoring the analysis log (PLAN_1_0 0.4; docs/VISION_1_0.md Move 6): its last hash recorded somewhere this
machine does not control, each time as an appended event that the v2 checker verifies like any other line:

    {"type":"event","event":"anchored","anchor":<the hash anchored>,"lines":<the log's lines then>,"how":"git",
     "commit":<40 hex>,"ts":...,"by":...,"prev":...,"hash":...}

    commit(project)   "Commit and record": commits analyses/log.jsonl (that file only) in the git repository the
                      project is in, checks the commit holds the log as it was, then appends the event with the commit.
                      Outside git it is refused in one sentence and nothing is written.
    mailed(project)   the mailto: link was opened: the event with "how": "mail". Whether the e-mail was sent is not
                      recorded, and the event does not say it was. The link names nobody: she chooses whom.
    state(project)    {lines, last, version, git, anchors, mailto}: what the chain badge and the plate read.
    backup(project)   {git, committed, commit, changed, text}: the Study home's backup line (PLAN_1_0 0.4, "Backups
                      and a broken chain"; docs/VISION_1_0.md: "Back up this folder: git holds the recipes, not the
                      data"), with when git last committed the folder, or that it is not under version control.

The anchored hash is the log's last line before the event, so `anora log verify --anchor HASH` finds it with the
event (and anything later) after it. Only the hash leaves the machine, and only by the person's own hand.
"""
from __future__ import annotations

import json
import subprocess
from pathlib import Path
from urllib.parse import quote

from anora import gitrun
from anora import project as proj
from anora.analysis.log import LOG, _raw, append_event, writing

ANCHORED = "anchored"
HOWS = ("git", "mail")
NOT_GIT = ("This project is not in a git repository, so there is no commit to record the log in: use the e-mail "
           "link, or run git init in the project folder first.")


BACKUP = "Back up this folder, build/sources/ included: git holds the recipes, not the data."
NOT_VERSIONED = ("This folder is not under version control: back it up whole with your usual backup; "
                 "the manual's Backups page (manual/backups/) says how, and what to do if the analysis log's chain "
                 "breaks.")
NO_GIT = "Anora could not run git, so it cannot say whether this folder is under version control."


class AnchorError(proj.ProjectError):
    """The log cannot be anchored this way (no git repository, git refused, no log)."""


def _git(root: Path, *args: str) -> subprocess.CompletedProcess:
    """git in the project folder through anora.gitrun (nothing the folder's own git configuration names is run; only
    add and commit may write in .git), its output as UTF-8 text (the log is raw UTF-8, whatever the locale); never
    raises for git's own exit code."""
    return gitrun.run(root, *args, write=args[0] in ("add", "commit"))


def in_git(root) -> bool:
    """The project folder is inside a git work tree (and git is installed)."""
    try:
        return _git(Path(root), "rev-parse", "--is-inside-work-tree").stdout.strip() == "true"
    except (OSError, subprocess.SubprocessError):
        return False


def _tail(root: Path) -> tuple[int, str]:
    """(lines, last hash) of the log; AnchorError when there is nothing hash-chained to anchor."""
    raw = _raw(root / LOG)
    if not raw or not raw[-1].get("hash"):
        raise AnchorError("The analysis log has no hash to anchor yet: log a test first (a log written before the "
                          "hash chain is upgraded by the first new line).")
    return len(raw), str(raw[-1]["hash"])


def mailto(lines: int, last: str) -> str:
    """A mailto: link to nobody (she fills in whom), its subject and body naming the hash and how to check it."""
    from anora import __version__
    subject = f"Analysis log anchor: {last[:12]}"
    body = (f"The analysis log (analyses/log.jsonl) has {lines} lines; its last line's SHA-256 is\n\n{last}\n\n"
            f"Recorded with Anora {__version__}. Anyone holding the log can check that this line is in it, and what "
            f"came after: anora log verify --anchor {last} (or python results/verify_log.py --anchor {last} in its "
            "replication package).\n")
    return f"mailto:?subject={quote(subject)}&body={quote(body)}"


def anchors(root) -> list[dict]:
    """Every anchored event, oldest first: {line, anchor, lines, how, commit, ts, by}, line counted from 1."""
    return [{"line": i, "anchor": o.get("anchor"), "lines": o.get("lines"), "how": o.get("how"),
             "commit": o.get("commit"), "ts": o.get("ts"), "by": o.get("by")}
            for i, o in enumerate(_raw(Path(root) / LOG), 1) if o.get("type") == "event" and o.get("event") == ANCHORED]


def state(root) -> dict:
    """What the chain badge reads: the log's lines and last hash, this version, whether the project is in git, every
    anchor, and the mailto: link for the last hash (None without one)."""
    from anora import __version__
    root = Path(root)
    raw = _raw(root / LOG)
    last = raw[-1].get("hash") if raw else None
    return {"lines": len(raw), "last": last, "version": __version__, "git": in_git(root), "anchors": anchors(root),
            "mailto": mailto(len(raw), last) if last else None}


def commit(root) -> dict:
    """"Commit and record": commit analyses/log.jsonl alone, check the commit holds it, append the anchored event and
    return it as written. AnchorError (nothing written) outside git, or when git refuses (no identity, a locked
    branch). The repository's hooks are not run (anora.gitrun)."""
    root = Path(root)
    if not in_git(root):
        raise AnchorError(NOT_GIT)
    rel = LOG.as_posix()
    try:
        return _commit(root, rel)
    except (OSError, subprocess.SubprocessError) as e:
        raise AnchorError(f"git did not finish ({type(e).__name__}), so nothing is recorded.") from None


def _commit(root: Path, rel: str) -> dict:
    """commit()'s work, git's own failures (not finishing, not starting) left to it."""
    with writing(root):                       # no line is appended between reading the hash and committing it
        lines, last = _tail(root)
        add = _git(root, "add", "--", rel)
        if add.returncode != 0:
            raise AnchorError(f"git did not add the log: {_first(add)}.")
        if _git(root, "diff", "--cached", "--quiet", "--", rel).returncode != 0:
            message = f"Record the analysis log: {lines} lines, last hash {last}"
            done = _git(root, "commit", "-q", "-m", message, "--", rel)
            if done.returncode != 0:
                raise AnchorError(f"git did not commit the log: {_first(done)}.")
        sha = _git(root, "log", "-1", "--format=%H", "--", rel).stdout.strip()
        held = _git(root, "show", f"{sha}:./{rel}").stdout.splitlines() if sha else []
        if len(held) != lines or not held or json.loads(held[-1]).get("hash") != last:
            raise AnchorError(f"the commit {sha[:12] or '(none)'} does not hold the log as it is, so nothing is recorded.")
        return append_event(root, {"event": ANCHORED, "anchor": last, "lines": lines, "how": "git", "commit": sha})


def mailed(root) -> dict:
    """The mailto: link was opened for the log's last hash: append the anchored event ("how": "mail") and return it."""
    root = Path(root)
    with writing(root):
        lines, last = _tail(root)
        return append_event(root, {"event": ANCHORED, "anchor": last, "lines": lines, "how": "mail"})


def _first(r: subprocess.CompletedProcess) -> str:
    """git's first line of complaint, for a one-sentence refusal."""
    text = (r.stderr or r.stdout or "").strip().splitlines()
    return (text[0] if text else f"exit code {r.returncode}").rstrip(".")


def backup(root) -> dict:
    """The Study home's backup line: {git, committed (git's ISO commit time of the last commit touching the folder, or
    None), commit (its short hash), changed (files changed or not committed since; None outside git), text}; git is
    None when git could not run (not installed, not finishing), since then nothing says whether the folder is under
    version control. Read from git only, through anora.gitrun: nothing the folder's git configuration names is run,
    and git status takes no lock and writes no refreshed index (GIT_OPTIONAL_LOCKS=0), so nothing is written."""
    root = Path(root)
    try:
        inside = _git(root, "rev-parse", "--is-inside-work-tree").stdout.strip() == "true"
    except (OSError, subprocess.SubprocessError):
        return {"git": None, "committed": None, "commit": None, "changed": None, "text": f"{BACKUP} {NO_GIT}"}
    if not inside:
        return {"git": False, "committed": None, "commit": None, "changed": None, "text": f"{BACKUP} {NOT_VERSIONED}"}
    try:
        last = _git(root, "log", "-1", "--format=%cI%x09%h", "--", ".").stdout.strip()
        st = _git(root, "status", "--porcelain", "--ignore-submodules=all", "--", ".")
        changed = bool(st.stdout.strip()) if st.returncode == 0 else None
    except (OSError, subprocess.SubprocessError):
        last, changed, st = "", None, None
    if "\t" not in last:
        return {"git": True, "committed": None, "commit": None, "changed": changed,
                "text": f"{BACKUP} Git holds no commit of this folder yet."}
    when, short = last.split("\t", 1)
    if when.endswith("Z"):                                  # newer git prints UTC as Z in %cI, older as +00:00
        when = when[:-1] + "+00:00"
    since = ("; files have changed since." if changed else "." if changed is False else
             f"; Anora could not tell whether files have changed since: git status said \"{_first(st)}\".")
    text = (f"{BACKUP} Git last committed this folder on {when[:10]} at {when[11:16]} ({when[19:] or 'UTC'}), "
            f"commit {short}{since}")
    return {"git": True, "committed": when, "commit": short, "changed": changed, "text": text}
