"""Referee rounds ("A day in 2029", item 11, docs/VISION.md): a round of review opened, its requests written down,
the tests that answer each request linked to it, and the round closed, all as events in the analysis log's hash
chain (anora.analysis.log.append_event), so a round is as tamper-evident as the tests:

    {"type":"event","event":"round-opened","round":"R1","title":"Referee 2, first round",...}
    {"type":"event","event":"round-request","round":"R1","request":"R1.1","text":"State fixed effects",...}
    {"type":"event","event":"round-answer","request":"R1.1","tests":["rauf-7"],"note":"...",...}
    {"type":"event","event":"round-closed","round":"R1",...}

Every test logged while a round is open belongs to it: Benjamini-Hochberg is computed within each round's family
and across the whole log, and both are reported (anora.paper.rounds_report), because a round's re-runs are still
part of everything that was tried. Only one round is open at a time.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from anora import project as proj
from anora.analysis.log import LOG, _is_v2, _raw, aliases, along, append_event, read_log
from anora.stats.run import bh

EVENTS = ("round-opened", "round-request", "round-answer", "round-closed")
_RID = re.compile(r"R\d+")
_QID = re.compile(r"R\d+\.\d+")


class RoundError(proj.ProjectError):
    """A round cannot be opened, changed or answered as asked (the message says why)."""


class RoundState(RoundError):
    """Asked at the wrong moment: no round open, or one still open."""


def _key(id_) -> str:
    """A test id as a dict key that keeps its type: 1 and "1" are different ids."""
    return json.dumps(id_)


def _lines(project_dir) -> list[dict]:
    """The log's lines after the header; a v1 log has no events, so no rounds."""
    raw = _raw(Path(project_dir) / LOG)
    return raw[1:] if _is_v2(raw) else []


def state(project_dir) -> dict:
    """{rounds: [{id, title, opened, by, closed, tests, requests: [{id, text, ts, by, answers: [{tests, note, ts,
    by}]}]}], open: the open round's id or None}, from the log alone."""
    rounds: dict[str, dict] = {}
    reqs: dict[str, dict] = {}
    lines = _lines(project_dir)
    alias = aliases(lines)

    def step(cur, o):
        ev = o.get("event") if o.get("type") == "event" else None
        if ev == "round-opened":
            return o["round"]
        # Closing an older round leaves the open one.
        return None if ev == "round-closed" and cur == o.get("round") else cur
    # The open round along each line's own ancestry: a merged branch's test never joins the other side's round.
    opened = along(lines, step)
    for o, current in zip(lines, opened, strict=True):
        ev = o.get("event") if o.get("type") == "event" else None
        if ev == "round-opened":
            rounds[current] = {"id": current, "title": o.get("title", ""), "opened": o["ts"], "by": o["by"],
                               "closed": None, "tests": [], "requests": []}
        elif ev == "round-closed" and o.get("round") in rounds:
            rounds[o["round"]]["closed"] = o["ts"]
        elif ev == "round-request" and o.get("round") in rounds:
            q = {"id": o["request"], "text": o.get("text", ""), "ts": o["ts"], "by": o["by"], "answers": []}
            rounds[o["round"]]["requests"].append(q)
            reqs[q["id"]] = q
        elif ev == "round-answer" and o.get("request") in reqs:
            reqs[o["request"]]["answers"].append({"tests": o.get("tests", []), "note": o.get("note", ""),
                                                  "ts": o["ts"], "by": o["by"]})
        # A test logged while a round is open belongs to that round's family.
        elif o.get("type", "test") == "test" and current is not None:
            rounds[current]["tests"].append(alias.get(o.get("hash"), o.get("id")))
    return {"rounds": list(rounds.values()), "open": opened[-1] if opened else None}


def _round(st: dict, rid: str | None) -> dict:
    """Round rid from state(), or the open one when rid is None; RoundState when none is open."""
    rid = rid or st["open"]
    if rid is None:
        raise RoundState("no round is open: `anora round open --title ...` first")
    hit = next((r for r in st["rounds"] if r["id"] == rid), None)
    if hit is None:
        raise RoundError(f"no round {rid}")
    return hit


def open_round(project_dir, title: str) -> dict:
    """Open the next round, R<n>; RoundState while another is open. Returns the event line."""
    if not isinstance(title, str) or not title.strip():
        raise RoundError("name the round (--title), e.g. \"Referee 2, first round\"")
    st = state(project_dir)
    if st["open"]:
        raise RoundState(f"round {st['open']} is still open: close it first (`anora round close`)")
    rid = f"R{len(st['rounds']) + 1}"
    return append_event(project_dir, {"event": "round-opened", "round": rid, "title": title.strip()})


def close_round(project_dir) -> dict:
    """Close the open round. Returns the event line."""
    r = _round(state(project_dir), None)
    return append_event(project_dir, {"event": "round-closed", "round": r["id"]})


def add_request(project_dir, text: str, round_id: str | None = None) -> dict:
    """A request of the open round (or of round_id, open or closed: a request noted late), numbered R<n>.<k>."""
    if not isinstance(text, str) or not text.strip():
        raise RoundError("write the request in words")
    if round_id is not None and not _RID.fullmatch(str(round_id)):
        raise RoundError(f"{round_id!r} is not a round id (R1, R2, ...)")
    r = _round(state(project_dir), round_id)
    return append_event(project_dir, {"event": "round-request", "round": r["id"],
                                      "request": f"{r['id']}.{len(r['requests']) + 1}", "text": text.strip()})


def answer(project_dir, request_id: str, tests: list, note: str = "") -> dict:
    """Link logged tests to a request (each must be in the log), with an optional note."""
    if not _QID.fullmatch(str(request_id)):
        raise RoundError(f"{request_id!r} is not a request id (R1.1, R1.2, ...)")
    st = state(project_dir)
    if not any(q["id"] == request_id for r in st["rounds"] for q in r["requests"]):
        raise RoundError(f"no request {request_id}")
    ids = {_key(e["id"]): e["id"] for e in read_log(project_dir)}
    tests = list(tests or [])
    missing = [str(t) for t in tests if _key(t) not in ids]
    if missing:
        raise RoundError(f"not in the analysis log: {', '.join(missing)}")
    if not tests and not str(note or "").strip():
        raise RoundError("an answer links at least one test, or says in a note why none")
    return append_event(project_dir, {"event": "round-answer", "request": request_id, "tests": tests,
                                      "note": str(note or "").strip()})


def labels(project_dir) -> dict[str, str]:
    """{json.dumps(test id): the round it was logged in}."""
    return {_key(t): r["id"] for r in state(project_dir)["rounds"] for t in r["tests"]}


def annotate(project_dir, views: list[dict]) -> list[dict]:
    """Add round (the round a test was logged in, or None) to log views."""
    labs = labels(project_dir)
    for v in views:
        v["round"] = labs.get(_key(v.get("id")))
    return views


def families(project_dir, log: list[dict] | None = None) -> dict:
    """Benjamini-Hochberg within each round's tests, and across the whole log ("all")."""
    log = read_log(project_dir) if log is None else log
    labs = labels(project_dir)
    out = {r["id"]: bh([e for e in log if labs.get(_key(e["id"])) == r["id"]]) for r in state(project_dir)["rounds"]}
    return out | {"all": bh(log)}
