"""Check an Anora analysis log's hash chain (analyses/log.jsonl, format v2). Python standard library only:
this file is copied as it is into replication packages (results/verify_log.py).

    python verify_log.py [LOG] [--anchor HASH]          LOG defaults to log.jsonl beside this file

Each line is one JSON object written with sorted keys and compact separators, its SHA-256 appended
last as "hash"; "prev" is the previous line's hash (64 zeros on the first line, the header
{"format": "anora-log", "v": 2, ...}). The hash covers the line's bytes as written, without
`,"hash":"..."`, so editing any byte of a line breaks that line and deleting a line breaks the next.
Exit code 0 when the chain is intact (and the anchor, if given, is in it), 1 otherwise, 2 when the
log cannot be read.

v3 (PLAN_1_0 MERGE, decision 6) also verifies a merged log, whose two branches are appended unchanged after their
common lines and joined by a merge line, {"type": "event", "event": "merge", "parents": [ours, theirs], "base":
...}: the first line of the second branch may take as prev the hash of an earlier line (the branches' last common
line, or 64 zeros for a second header when the two logs were begun apart) only when the line before it is a
parent of a later merge line; a merge line's prev is the previous line's hash and one of its parents, both its
parents are earlier lines, and its base an earlier line both descend from; and every line but the last is
continued by a later one, so the chain has one end. A log with no merge line is checked exactly as v2 checks it.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

ZERO = "0" * 64
# A sealed line: the body without its closing brace, then ,"hash":"<64 hex>"}.
_SEALED = re.compile(r'(\{.*),"hash":"([0-9a-f]{64})"\}')
NOT_ANCHORED = ("An intact chain shows the lines agree with one another, not that none was rewritten: "
                "it proves nothing until its last hash is recorded outside this machine (a commit, an "
                "e-mail, a registry); check against that record with --anchor.")


def seal(obj: dict) -> str:
    """The line for obj (which carries "prev" and no "hash"): canonical JSON with its SHA-256 appended."""
    body = json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)
    # The hash covers body as written; the hash field then goes in before its closing brace.
    return body[:-1] + ',"hash":"' + hashlib.sha256(body.encode("utf-8")).hexdigest() + '"}'


def _parsed(line: str) -> tuple[dict | None, str | None]:
    """(the object, its hash) of a sealed line whose hash matches, else (None, None)."""
    m = _SEALED.fullmatch(line)
    if m is None:
        return None, None
    body = m.group(1) + "}"
    try:
        obj = json.loads(body)
    except ValueError:
        return None, None
    ok = isinstance(obj, dict) and hashlib.sha256(body.encode("utf-8")).hexdigest() == m.group(2)
    return (obj, m.group(2)) if ok else (None, None)


def _is_merge(obj) -> bool:
    """A merge line (v3)."""
    return isinstance(obj, dict) and obj.get("type") == "event" and obj.get("event") == "merge"


def _merge_fault(obj: dict, prev: str, up: dict[str, list[str]], joined: set[str]) -> str | None:
    """Why a merge line does not join two earlier lines of this log, or None when it does. up: each earlier
    line's hash -> the hashes it follows from; joined: the heads later merge lines join."""
    parents = obj.get("parents")
    if not (isinstance(parents, list) and len(parents) == 2 and parents[0] != parents[1]
            and all(isinstance(x, str) and x in up for x in parents)):
        return "the merge line's parents are not two earlier lines"
    # A merge line begins a merged branch when the other side merged too (a criss-cross: both its parents earlier).
    if prev not in parents and prev not in joined:
        return "the merge line does not name the line before it as a parent"

    def above(h: str) -> set[str]:
        """h and every line it descends from."""
        seen, todo = set(), [h]
        while todo:
            x = todo.pop()
            if x not in seen and x in up:
                seen.add(x)
                todo.extend(up[x])
        return seen
    base = obj.get("base")
    if base != ZERO and not all(base in above(x) for x in parents):
        return "the merge line's base is not a line both its parents descend from"
    return None


def check(lines: list[str], anchor: str | None = None) -> tuple[bool, list[str]]:
    """(intact, what to report) for a log's lines (blank ones skipped; a trailing CR is ignored, so a
    checkout that turned LF into CRLF still verifies)."""
    # The heads a merge line joins, known before the lines that branch off at them are reached.
    joined = {h for x in lines if _is_merge((po := _parsed(x.rstrip("\r\n")))[0])
              for h in po[0].get("parents") or [] if isinstance(h, str)}
    prev, hashes, n = ZERO, [], 0
    up: dict[str, list[str]] = {}          # each line's hash -> the hashes it follows from
    where: dict[str, int] = {}             # each line's hash -> its line number
    merges = 0
    for i, raw in enumerate(lines, start=1):
        line = raw.rstrip("\r\n")
        if not line.strip():
            continue
        m = _SEALED.fullmatch(line)
        why = None
        if m is None:
            why = "it does not end with its hash"
        else:
            body, h = m.group(1) + "}", m.group(2)  # the bytes seal() hashed
            try:
                obj = json.loads(body)
            except ValueError:
                obj = None
            if not isinstance(obj, dict):
                why = "it is not a JSON object"
            elif hashlib.sha256(body.encode("utf-8")).hexdigest() != h:
                why = "its content does not match its hash (the line was edited)"
            elif obj.get("prev") != prev and not (
                    # v3: the first line of a merged branch follows from an earlier line (or is a second header).
                    n and prev in joined and (obj.get("prev") in up or obj.get("prev") == ZERO and
                                              obj.get("format") == "anora-log" and obj.get("v") == 2)):
                why = ("its prev is not the previous line's hash (a line before it was removed, added or "
                       "reordered)" if n else "the first line's prev is not 64 zeros")
            elif n == 0 and (obj.get("format") != "anora-log" or obj.get("v") != 2):
                why = "the first line is not the header of an anora-log v2"
            elif _is_merge(obj):
                why = _merge_fault(obj, prev, up, joined)
        if why is not None:
            # A first line that is JSON with no hash and no header: a v1 log, not a damaged v2 one.
            if n == 0 and m is None and '"anora-log"' not in line and line.lstrip().startswith("{"):
                return False, [("this is not a v2 log (no hash chain): a log written before 3 December 2026 "
                                "is v1; `anora log upgrade` converts it")]
            return False, [f"broken at line {i}: {why}"]
        up[h] = [x for x in [obj.get("prev"), *(obj.get("parents") or [] if _is_merge(obj) else [])]
                 if x != ZERO]
        merges += _is_merge(obj)
        where[h] = i
        prev = h
        hashes.append(h)
        n += 1
    if not n:
        return False, ["the log is empty"]
    # One end: a line that no later line follows from was added beside the chain (v3; a linear log cannot get here).
    followed = {x for ups in up.values() for x in ups}
    loose = next((x for x in hashes[:-1] if x not in followed), None)
    if loose is not None:
        return False, [(f"broken at line {where[loose]}: no later line follows from it (a line was added, or a "
                        "merge line removed)")]
    out = [f"intact: {n} lines, last hash {prev}" + (f"; {merges} merge line{'' if merges == 1 else 's'}"
                                                      if merges else "")]
    if anchor is None:
        return True, out + [NOT_ANCHORED]
    a = anchor.strip().lower()
    if a not in hashes:
        return False, out + [f"anchor {a} is not in the chain"]
    after = n - 1 - hashes.index(a)
    return True, out + [(f"anchor found at line {hashes.index(a) + 1}; {after} line{'' if after == 1 else 's'} "
                         "came after it")]


def verify(path, anchor: str | None = None) -> tuple[bool, list[str]]:
    """check() of the log file at path."""
    return check(Path(path).read_text(encoding="utf-8").split("\n"), anchor)


def main(argv: list[str] | None = None) -> int:
    """The command line: prints the report, returns the exit code (0 intact, 1 not, 2 unreadable)."""
    ap = argparse.ArgumentParser(description="Check an Anora analysis log's hash chain.")
    ap.add_argument("log", nargs="?", default=str(Path(__file__).resolve().parent / "log.jsonl"))
    ap.add_argument("--anchor", default=None, help="a hash recorded elsewhere: is it in the chain, and how much came after")
    args = ap.parse_args(argv)
    try:
        ok, out = verify(args.log, args.anchor)
    except (OSError, UnicodeDecodeError) as e:
        print(f"cannot read {args.log}: {e}", file=sys.stderr)
        return 2
    print("\n".join(out))
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
