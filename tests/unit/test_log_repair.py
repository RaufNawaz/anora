"""`anora log repair` (anora.analysis.log.repair; PLAN_1_0 LOG-REPAIR, "Backups and a broken chain"): a crash mid-write
leaves a torn last line with no hash; repair moves only that line to analyses/log.torn-<date>.jsonl and leaves every
chained line byte for byte; an edited line or damage before the last line is refused, nothing moved."""
from __future__ import annotations

import json

import pytest

from anora import cli
from anora.analysis import log as lg
from anora.analysis.verify_log import verify

TS = "2026-12-26T00:00:00.000Z"


def small(folder, n=3):
    for i in range(1, n + 1):
        lg.append(folder, {"id": f"t-{i}", "ts": TS, "terms": [], "statement": f"test {i}"})
    return (folder / lg.LOG).read_bytes()


def torn(folder) -> bytes:
    """Half of a further line, as a crash mid-write leaves it: no closing brace, no hash, no newline."""
    line = lg._sealed([{"type": "test", "id": "t-9", "ts": TS, "terms": [], "statement": "never finished"}],
                      lg._raw(folder / lg.LOG)[-1]["hash"])
    part = line[: len(line) // 2].encode()
    with (folder / lg.LOG).open("ab") as f:
        f.write(part)
    return part


def test_a_torn_last_line_moves_aside_and_every_chained_line_stays(tmp_path):
    before = small(tmp_path)
    part = torn(tmp_path)
    with pytest.raises(ValueError):
        lg.read_log(tmp_path)                                  # the torn line stops every reader
    assert not verify(tmp_path / lg.LOG)[0]
    r = lg.repair(tmp_path)
    assert (tmp_path / lg.LOG).read_bytes() == before         # nothing chained rewritten, byte for byte
    assert r["moved"].name.startswith("log.torn-") and r["moved"].parent == tmp_path / "analyses"
    assert r["moved"].read_bytes() == part + b"\n" and r["lines"] == len(before.splitlines())
    assert verify(tmp_path / lg.LOG)[0] and [e["id"] for e in lg.read_log(tmp_path)] == ["t-1", "t-2", "t-3"]
    lg.append(tmp_path, {"id": "t-4", "ts": TS, "terms": []})  # the log takes appends again
    assert verify(tmp_path / lg.LOG)[0]
    torn(tmp_path)
    again = lg.repair(tmp_path)
    assert again["moved"] != r["moved"] and again["moved"].name.endswith("-2.jsonl")


def test_an_intact_log_is_left_alone(tmp_path):
    before = small(tmp_path)
    assert lg.repair(tmp_path) == {"moved": None, "lines": len(before.splitlines()), "torn": 0}
    assert (tmp_path / lg.LOG).read_bytes() == before
    assert not list((tmp_path / "analyses").glob("log.torn-*"))


def test_an_edited_line_or_damage_before_the_last_is_refused(tmp_path):
    small(tmp_path)
    path = tmp_path / lg.LOG
    rows = path.read_text(encoding="utf-8").split("\n")
    edited = rows[-2].replace('"test 3"', '"test three"')          # whole, but its hash no longer matches
    path.write_text("\n".join([*rows[:-2], edited, ""]), encoding="utf-8")
    with pytest.raises(lg.RepairRefused, match="line 5, the last, .*edited.*restore the log from the last commit"):
        lg.repair(tmp_path)
    path.write_text("\n".join([*rows[:2], rows[3][:30], rows[4], ""]), encoding="utf-8")   # torn in the middle
    before = path.read_bytes()
    with pytest.raises(lg.RepairRefused, match="line 3"):
        lg.repair(tmp_path)
    assert path.read_bytes() == before and not list((tmp_path / "analyses").glob("log.torn-*"))


def test_the_command(tmp_path, capsys):
    from test_server_analysis import make
    root = make(tmp_path / "p")
    small(root)
    torn(root)
    assert cli.main(["log", "repair", "--project", str(root)]) == 0
    out = capsys.readouterr().out
    assert "Moved the torn last line" in out and "log.torn-" in out
    assert cli.main(["log", "verify", "--project", str(root)]) == 0
    capsys.readouterr()
    assert cli.main(["log", "repair", "--project", str(root)]) == 0
    assert "intact" in capsys.readouterr().out
    lines = (root / lg.LOG).read_text(encoding="utf-8").split("\n")
    last = lines[2][-3]                                             # the hash's last digit, set to one it is not
    lines[2] = lines[2][:-3] + ("1" if last == "0" else "0") + '"}'  # (a fixed "0" left 1 hash in 16 unchanged)
    (root / lg.LOG).write_text("\n".join(lines), encoding="utf-8")
    assert cli.main(["log", "repair", "--project", str(root)]) == cli.EXIT_ERROR
    assert "anora log repair moves only a torn last line" in capsys.readouterr().err
    assert json.loads(lines[1])                                     # the chained lines are as they were
