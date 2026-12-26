"""analyses/ai.jsonl: one line per tool call the AI asked for: the time, the provider and model, the tool, its
arguments, and whether the researcher granted it. Prompts and replies are not stored (they may hold data the
researcher granted once); a test the AI ran also carries "via" in the analysis log itself (anora.analysis.log)."""
from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

from anora.analysis.log import writing  # one line at a time, whole, across processes too (PLAN_1_0 F11)

RECORD = Path("analyses") / "ai.jsonl"


def note(project_dir, cfg: dict, tool: str, args, granted: bool) -> dict:
    """Append one call's line and return it. cfg: the connection (its key is never read here)."""
    line = {"ts": datetime.now(UTC).isoformat(timespec="seconds").replace("+00:00", "Z"), "provider": cfg["provider"],
            "model": cfg["model"], "tool": tool, "args": args, "granted": bool(granted)}
    path = Path(project_dir) / RECORD
    with writing(project_dir):
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8", newline="\n") as f:
            f.write(json.dumps(line, ensure_ascii=False, default=str) + "\n")
    return line


def read(project_dir) -> list[dict]:
    """Every line of the record, oldest first; [] when there is none."""
    path = Path(project_dir) / RECORD
    return [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x.strip()] if path.is_file() else []
