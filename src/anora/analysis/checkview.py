"""Opening a check is recorded (decision 7, docs/VISION_1_0.md; Rauf, 27 December 2026: as called, in the beta).

When the app shows an on-demand check of a logged test (a GET /api/analyses/{id}/<check> that answers, whether the
reader asked it in "All checks", from a Next check or from the command palette), one event line is appended to
analyses/log.jsonl through append_event:

    {"type": "event", "event": "check-viewed", "of": <the test's id>, "check": <its registry key>,
     "params": {<the route's arguments as asked>}, "sha256": <the result's SHA-256>, "ts": ..., "by": ..., ...}

The SHA-256 is of the result as shown, as canonical JSON (sorted keys, compact, non-finite numbers as their names), so
the line says which result was seen without holding any number of it. No statistic is written, no test is added, and
read_log folds only "hide" events: p-values, the Benjamini-Hochberg family, the course's Tries and the class curve
never see these lines. Review counts them per person under "checks opened" (anora.analysis.review); the replication
package's README and the "what was tried" appendix name them when there are any. "of" is the test's id as the app reads
it, as a hide event's is, so a merge's alias carries it (anora.analysis.merge).

Call (decision 7's rule for "once"): one line per opening of a given result. The same check of the same test with the
same parameters and the same result SHA-256 is written once per server session (one `anora open` or `anora start`
run: the launch's Session, anora.server.token, keeps what it recorded per project folder, so a project `anora start`
mounts again after another is not written twice, `for_launch`); a different parameter, test or result (changed data,
another build) is another line, and so is the same result opened again after Anora is started again. Not written: a
check that was refused (4xx), a request that would not pass the write guard as a change (no cookie of this launch's, an
Origin that is not the server's own, a Sec-Fetch-Site that is not same-origin: served, never recorded, since a GET is
not guarded and the line carries the researcher's name; anora.server.analysis_more.check_route), a project saved by a
newer Anora (read-only), and a v1 log, which opening a check never upgrades. Checks asked through `anora check` or the
Python API are not recorded in the beta: the decision is about what a person opens in the app.
"""
from __future__ import annotations

import hashlib
import json
import sys
import threading
import weakref
from pathlib import Path

from anora.analysis.log import _plain, append_event, log_format

KIND = "check-viewed"


def result_sha256(result) -> str:
    """The SHA-256 of a check's result as canonical JSON (the log's own: sorted keys, compact, UTF-8)."""
    body = json.dumps(_plain(result), ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(body.encode("utf-8")).hexdigest()


def _writable(project_dir) -> bool:
    """The project's log takes the line: a v2 log, in a project this Anora may write (not read-only)."""
    if log_format(project_dir) != 2:
        return False
    from anora import project as proj
    if (Path(project_dir) / proj.TOML_NAME).is_file():
        try:
            return proj.load(project_dir).read_only is None
        except proj.ProjectError:
            return False
    return True


class Viewed:
    """The check-viewed lines of one server session: each result opened is written once."""

    def __init__(self, project_dir):
        self.project_dir = project_dir
        self._seen: set[tuple] = set()
        self._lock = threading.Lock()

    def opened(self, of, check: str, params: dict, result) -> dict | None:
        """Record that the result of check `check` of test `of` with `params` was shown: the event line as written, or
        None when this session already wrote it or the log does not take it."""
        sha = result_sha256(result)
        params = _plain(params)
        key = (json.dumps(of), check, json.dumps(params, sort_keys=True), sha)
        with self._lock:
            if key in self._seen or not _writable(self.project_dir):
                return None
            ev = append_event(self.project_dir, {"event": KIND, "of": of, "check": check, "params": params,
                                                 "sha256": sha})
            self._seen.add(key)
            return ev

    def shown(self, of, check: str, params: dict, body: bytes) -> None:
        """opened() for a route's JSON answer. A log that cannot be written (a torn last line) does not withhold the
        check: the reason goes to the server's output, and the next opening tries again."""
        try:
            self.opened(of, check, params, json.loads(body))
        except (ValueError, OSError) as err:
            print(f"anora: check {check} of test #{of} was shown but not recorded in the analysis log: {err}",
                  file=sys.stderr, flush=True)


_LAUNCHES: weakref.WeakKeyDictionary = weakref.WeakKeyDictionary()     # a launch's Session -> {folder: Viewed}
_LAUNCHES_LOCK = threading.Lock()


def for_launch(session, project_dir) -> Viewed:
    """The check-viewed memory of this launch (its anora.server.token.Session) for this project folder, made once, so an
    app built again for the same project in the same launch (the launcher's remount) reuses it."""
    folder = str(Path(project_dir).resolve())
    with _LAUNCHES_LOCK:
        mine = _LAUNCHES.setdefault(session, {})
        if folder not in mine:
            mine[folder] = Viewed(project_dir)
        return mine[folder]


def counts(raw: list[dict]) -> dict[str, int]:
    """{by: check-viewed lines} of a log's lines as stored."""
    out: dict[str, int] = {}
    for o in raw:
        if o.get("type") == "event" and o.get("event") == KIND:
            out[o.get("by") or "not recorded"] = out.get(o.get("by") or "not recorded", 0) + 1
    return out
