"""What the researcher has let the AI do, by kind of access (docs/SPEC_WORKBENCH.md, section 7 D).

A grant is "once" (this call only: nothing is kept), "session" (until the server stops, the AI is disconnected or
the provider changes; kept in memory) or "always" (for this project, kept in the user's settings folder as
ai_grants.json, keyed by the project's folder, never in the project). Rows (kind 4) are granted per dataset.

The widest scope per kind: editing code (6) and running code (7) are asked for every time, because each edit is a
diff the researcher accepts and a script can print any row of any dataset; running a test (8) and adding data (9) for
a session at most; the rest may be "always".
"""
from __future__ import annotations

import json
from pathlib import Path

from anora.ai import settings

KINDS = {
    1: "Structure: datasets, variables, labels, levels, checks (names and labels are sent)",
    2: "Summaries: describe, correlations, distributions (aggregates are sent)",
    3: "Results: the log and the checks of a logged test (estimates are sent)",
    4: "Rows: the values of one dataset at every unit (the data itself is sent, unit ids included)",
    5: "Read code: files under code/ and the project's text files (their text is sent)",
    6: "Edit code: write a file under code/ (each edit shown as a diff for you to accept)",
    7: "Run code: run a file (its output is sent)",
    8: "Run a test: the result is sent, and the test is logged and counts",
    9: "Add data: import a file already on this computer (its checks are sent)",
}
SCOPES = ("once", "session", "always")
WIDEST = {1: "always", 2: "always", 3: "always", 4: "always", 5: "always", 6: "once", 7: "once", 8: "session", 9: "session"}
FILE = "ai_grants.json"


def scopes(kind: int) -> list[str]:
    """The scopes the researcher may choose for kind, narrowest first."""
    return list(SCOPES[:SCOPES.index(WIDEST[kind]) + 1])


class Grants:
    """The grants for one project: its "always" ones on disk, this session's in memory."""

    def __init__(self, project_dir):
        """For the project at project_dir; no session grant yet."""
        self.project = str(Path(project_dir).resolve())
        self.session: set[tuple[int, str | None]] = set()

    def _all(self) -> dict:
        """ai_grants.json: {project folder: [[kind, dataset], ...]}; {} when there is none."""
        p = settings.folder() / FILE
        try:
            return json.loads(p.read_text(encoding="utf-8")) if p.is_file() else {}
        except (OSError, ValueError):
            return {}

    def _always(self) -> set[tuple[int, str | None]]:
        """This project's "always" grants."""
        return {(int(k), d) for k, d in self._all().get(self.project, [])}

    def _keep(self, always: set) -> None:
        """Write this project's "always" grants back."""
        every = {**self._all(), self.project: sorted([[k, d] for k, d in always], key=lambda r: (r[0], r[1] or ""))}
        settings.write_private(settings.folder() / FILE, json.dumps({p: g for p, g in every.items() if g}, indent=1))

    def allowed(self, kind: int, dataset: str | None = None) -> bool:
        """True when kind (for dataset, kind 4) is granted beyond a single call."""
        key = (kind, dataset if kind == 4 else None)
        return key in self.session or key in self._always()

    def grant(self, kind: int, scope: str, dataset: str | None = None) -> None:
        """Grant kind at scope; ValueError beyond the kind's widest scope, or kind 4 without a dataset."""
        if kind not in KINDS or scope not in SCOPES:
            raise ValueError(f"no grant of kind {kind!r} {scope!r}")
        if scope not in scopes(kind):
            raise ValueError(f"kind {kind} can be granted {WIDEST[kind]} at most")
        if kind == 4 and not dataset:
            raise ValueError("rows are granted per dataset: name it")
        key = (kind, dataset if kind == 4 else None)
        if scope == "session":
            self.session.add(key)
        elif scope == "always":
            self._keep(self._always() | {key})

    def revoke(self, kind: int, dataset: str | None = None) -> None:
        """Take kind (for dataset) back, at every scope."""
        key = (kind, dataset if kind == 4 else None)
        self.session.discard(key)
        if key in (always := self._always()):
            self._keep(always - {key})

    def end_session(self) -> None:
        """Forget the session's grants (a disconnect, a new provider)."""
        self.session.clear()

    def listing(self) -> list[dict]:
        """Every lasting grant: {kind, dataset, scope, text}, kind order."""
        rows = [(k, d, "always") for k, d in self._always()] + [(k, d, "session") for k, d in self.session - self._always()]
        return [{"kind": k, "dataset": d, "scope": s, "text": KINDS[k]} for k, d, s in sorted(rows, key=lambda r: (r[0], r[1] or ""))]
