"""The analysis log v2 (anora.analysis.log, anora.analysis.verify_log): a hash chain that hiding appends
to rather than rewrites, author-namespaced ids, the converter from v1, `anora log verify`, the checker
exported into the replication package, and `by` on match verdicts."""
from __future__ import annotations

import itertools
import json
import shutil
import subprocess
import sys
from types import SimpleNamespace

import pytest
import synthetic_project as sp
from fastapi.testclient import TestClient
from test_server_analysis import BASE, W, make, run

from anora import cli
from anora.analysis import log as lg
from anora.analysis.context import project_context_for
from anora.analysis.verify_log import ZERO, check, verify
from anora.export import build_package
from anora.ingest import recipe as rc
from anora.server.app import create_app
from anora.stats.run import run_spec


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    return make(tmp_path_factory.mktemp("chain"))


@pytest.fixture
def root(built, tmp_path):
    r = tmp_path / "p"
    shutil.copytree(built, r)
    return r


def lines(root) -> list[str]:
    return (root / lg.LOG).read_text(encoding="utf-8").split("\n")


def small_log(tmp_path):
    """A log of a header, three made-up tests and two hide events, without running anything."""
    for i in (1, 2, 3):
        lg.append(tmp_path, {"id": f"t-{i}", "ts": "2026-12-03T00:00:00.000Z", "terms": [], "x": 0.5 * i,
                             "statement": "ß and   survive"})
    lg.set_hidden(tmp_path, "t-2")
    lg.set_hidden(tmp_path, "t-2", False)
    return lines(tmp_path)


def test_the_chain_is_intact_after_appends_and_hides(root):
    ctx = project_context_for(root)
    e1 = lg.run_and_log(root, ctx, sp.spec())
    e2 = lg.run_and_log(root, ctx, sp.spec(se="classical"))
    lg.set_hidden(root, e1["id"])
    before = (root / lg.LOG).read_bytes()
    lg.set_hidden(root, e2["id"])
    after = (root / lg.LOG).read_bytes()
    assert after.startswith(before)                         # hiding appends, never rewrites
    raw = [json.loads(x) for x in lines(root) if x]
    assert raw[0]["format"] == "anora-log" and raw[0]["v"] == 2 and raw[0]["prev"] == ZERO
    assert [x.get("type") for x in raw] == [None, "event", "test", "test", "event", "event"]
    assert raw[1]["event"] == "opened-by" and raw[1]["version"] == lg.build()["version"]
    assert all(x["prev"] == y["hash"] for y, x in itertools.pairwise(raw))
    assert raw[-1]["event"] == "hide" and raw[-1]["of"] == e2["id"] and raw[-1]["hidden"] is True
    assert all(x["by"] == lg.author(root) for x in raw)
    t = raw[2]
    assert len(t["dataIdFull"]) == 64 and t["dataId"] == t["dataIdFull"][:14] == e1["dataId"]
    assert [e.get("cleared") for e in lg.read_log(root)] == [True, True]
    ok, out = verify(root / lg.LOG)
    assert ok and out[0] == f"intact: 6 lines, last hash {raw[-1]['hash']}"


def test_editing_any_byte_of_any_line_is_detected_at_that_line(tmp_path):
    text = small_log(tmp_path)
    assert check(text)[0] and check(text)[1][0].startswith("intact: 7 lines")
    for k, line in enumerate(text):
        for j, ch in enumerate(line):
            bad = text.copy()
            bad[k] = line[:j] + ("x" if ch != "x" else "y") + line[j + 1:]
            ok, out = check(bad)
            assert not ok and out[0].startswith(f"broken at line {k + 1}:"), (k, j, out)


def test_deleting_a_line_is_detected_and_the_last_one_by_the_anchor(tmp_path):
    text = [x for x in small_log(tmp_path) if x]
    for k in range(len(text) - 1):
        ok, out = check(text[:k] + text[k + 1:])
        assert not ok and out[0].startswith(f"broken at line {k + 1}:"), (k, out)
    last = json.loads(text[-1])["hash"]
    ok, out = check(text[:-1], anchor=last)               # the chain alone cannot see the end cut off
    assert not ok and out[0].startswith("intact: 6 lines") and out[1] == f"anchor {last} is not in the chain"
    second = json.loads(text[1])["hash"]
    ok, out = check(text, anchor=second.upper())
    assert ok and out[1] == "anchor found at line 2; 5 lines came after it"
    assert check([x + "\r" for x in text])[0]              # a CRLF checkout still verifies


def v1_log(root) -> list[dict]:
    """Three entries written as the code before 3 December 2026 wrote them: integer ids, the second
    hidden in place (its "cleared"), the third a run that failed."""
    ctx = project_context_for(root)
    did = lg.data_id(root, ["welfare", "shrines"])
    entries = [lg.entry_of(sp.spec(), run_spec(ctx, sp.spec(), sp.FINE_KEY, True), 1, "2026-12-01T00:00:00.000Z",
                           did),
               {**lg.entry_of(sp.spec(se="classical"), run_spec(ctx, sp.spec(se="classical"), sp.FINE_KEY, True), 2,
                              "2026-12-01T00:01:00.000Z", did), "cleared": True},
               lg.entry_of(sp.spec(), {"unit": sp.FINE_KEY, "error": "made up"}, 3, "2026-12-01T00:02:00.000Z", did)]
    path = root / lg.LOG
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8", newline="\n") as f:
        for e in entries:
            f.write(json.dumps(lg._plain(e), ensure_ascii=False, separators=(",", ":"), allow_nan=False) + "\n")
    return entries


def test_the_converter_keeps_the_tests_ids_and_bh(root, capsys):
    v1_log(root)
    v1_bytes = (root / lg.LOG).read_bytes()
    assert lg.log_format(root) == 1
    views, bh = lg.read_log(root), lg.log_bh(root)                  # a v1 log is still read
    assert [e["id"] for e in views] == [1, 2, 3] and bh["hidden"] == 1 and bh["m"] == 2
    assert (root / lg.LOG).read_bytes() == v1_bytes                 # reading wrote nothing
    assert cli.main(["log", "verify", "--project", str(root)]) == 1
    assert "not a v2 log" in capsys.readouterr().out
    assert cli.main(["log", "upgrade", "--project", str(root)]) == 0
    assert "upgraded to v2: 3 tests, 1 hidden, ids unchanged" in capsys.readouterr().out
    assert (root / "analyses" / "log.v1.jsonl").read_bytes() == v1_bytes
    assert lg.log_format(root) == 2
    assert lg.read_log(root) == views and lg.log_bh(root) == bh
    assert verify(root / lg.LOG)[0]
    head = json.loads(lines(root)[0])
    assert head["upgraded"]["from"] == 1 and head["upgraded"]["lines"] == 3
    assert cli.main(["log", "upgrade", "--project", str(root)]) == 0
    assert "already v2 (3 tests)" in capsys.readouterr().out
    # A new test after the integer ids: the author's own numbering, the old ids untouched.
    e = lg.run_and_log(root, project_context_for(root), sp.spec())
    assert e["id"] == sp.tid(root, 1) and [x["id"] for x in lg.read_log(root)] == [1, 2, 3, e["id"]]


def test_any_write_to_a_v1_log_upgrades_it_first(root):
    v1_log(root)
    v1_bytes = (root / lg.LOG).read_bytes()
    assert lg.set_hidden(root, 1)["cleared"] is True
    assert (root / "analyses" / "log.v1.jsonl").read_bytes() == v1_bytes
    assert lg.log_format(root) == 2 and verify(root / lg.LOG)[0]
    assert [bool(e.get("cleared")) for e in lg.read_log(root)] == [True, True, False]


def test_two_authors_in_two_copies_make_distinct_ids(root, tmp_path, monkeypatch):
    ctx = project_context_for(root)
    lg.run_and_log(root, ctx, sp.spec())
    other = tmp_path / "copy"
    shutil.copytree(root, other)
    monkeypatch.setattr(lg, "author", lambda folder: "alice")
    a = lg.run_and_log(root, ctx, sp.spec())
    monkeypatch.setattr(lg, "author", lambda folder: "bob")
    b = lg.run_and_log(other, ctx, sp.spec())
    b2 = lg.run_and_log(other, ctx, sp.spec())
    assert (a["id"], b["id"], b2["id"]) == ("alice-1", "bob-1", "bob-2") and a["by"] == "alice"
    assert lg.read_log(root)[0]["id"] != a["id"] and verify(root / lg.LOG)[0] and verify(other / lg.LOG)[0]


def test_ids_from_urls_and_the_command_line():
    assert [lg.parse_id(x) for x in ("12", "rauf-nawaz-3", 4, "a-1")] == [12, "rauf-nawaz-3", 4, "a-1"]
    assert [lg.parse_id(x) for x in ("../x", "rauf", "Rauf-3", "-3", "a--3", "")] == [None] * 6


def test_the_server_hide_endpoint_appends_an_event(root, tmp_path):
    with TestClient(create_app(root, web_dist=tmp_path), base_url=BASE) as c:
        i = run(c)
        before = (root / lg.LOG).read_bytes()
        assert c.post(f"/api/analyses/{i}/hide", headers=W, json={"hidden": True}).json() == {"id": i, "hidden": True}
        assert c.get(f"/api/analyses/{i}/code/r").status_code == 200
        assert c.post("/api/analyses/..%2Fx/hide", headers=W, json={}).status_code == 404
    after = (root / lg.LOG).read_bytes()
    assert after.startswith(before)
    ev = json.loads(after[len(before):])
    assert {k: ev[k] for k in ("type", "event", "of", "hidden")} == {"type": "event", "event": "hide", "of": i,
                                                                   "hidden": True}
    assert verify(root / lg.LOG)[0]


def test_the_package_carries_the_log_verbatim_and_its_checker(root):
    lg.run_and_log(root, project_context_for(root), sp.spec())
    out = build_package(root, root.parent / "pkg", include=("results",))
    res = out / "results"
    assert (res / "log.jsonl").read_bytes() == (root / lg.LOG).read_bytes()
    assert "results/verify_log.py" in (out / "README.md").read_text(encoding="utf-8")
    # -I: the checker needs nothing but the standard library, not even Anora on the path.
    p = subprocess.run([sys.executable, "-I", str(res / "verify_log.py")], check=False, capture_output=True,
                       text=True, cwd=out, timeout=60)
    assert p.returncode == 0 and p.stdout.startswith("intact: 3 lines, last hash "), p.stdout + p.stderr
    text = (res / "log.jsonl").read_text(encoding="utf-8")
    (res / "log.jsonl").write_text(text.replace('"n":36', '"n":35', 1), encoding="utf-8", newline="\n")
    p = subprocess.run([sys.executable, "-I", str(res / "verify_log.py")], check=False, capture_output=True,
                       text=True, cwd=out, timeout=60)
    assert p.returncode == 1 and p.stdout.startswith("broken at line 3: its content does not match its hash")


def test_match_verdicts_record_who(tmp_path, monkeypatch):
    project = SimpleNamespace(matches_dir=tmp_path, folder=tmp_path)
    (tmp_path / "old.tsv").write_text("source_key\tsource_parent\tunit_id\tunit_name\thow\tdecided\n"
                                      "A\t\tU1\tUnit 1\tconfirmed\t2026-11-01T00:00:00Z\n", encoding="utf-8",
                                      newline="\n")
    [row] = rc.read_matches(project, "old").values()
    assert row["by"] == "" and row["decided"] == "2026-11-01T00:00:00Z"
    rc.write_matches(project, "old", [row])
    assert (tmp_path / "old.tsv").read_text(encoding="utf-8").splitlines() == [
        "source_key\tsource_parent\tunit_id\tunit_name\thow\tdecided\tby", "A\t\tU1\tUnit 1\tconfirmed\t2026-11-01T00:00:00Z\t"]
    monkeypatch.setattr(rc, "author", lambda folder: "alice")
    rows = [{"source_key": "A", "source_parent": "", "unit_id": "U1", "unit_name": "Unit 1", "how": "confirmed"},
            {"source_key": "B", "source_parent": "", "unit_id": "U2", "unit_name": "Unit 2", "how": "exact_code"},
            {"source_key": "C", "source_parent": "", "unit_id": "", "unit_name": "", "how": "unmatched"}]
    res = SimpleNamespace(rows=rows, recipe=SimpleNamespace(key="old"))
    rc.save_matches(project, res, rc.read_matches(project, "old"))
    by = {r["source_key"]: r for r in rc.read_matches(project, "old").values()}
    assert by["A"]["by"] == "" and by["A"]["decided"] == "2026-11-01T00:00:00Z"     # a standing verdict keeps its own
    assert by["B"]["by"] == "alice" and by["C"]["by"] == "" and by["C"]["decided"] == ""


def test_log_adjust_prints_each_term(root, capsys):
    ctx = project_context_for(root)
    a = lg.run_and_log(root, ctx, sp.spec())
    lg.run_and_log(root, ctx, sp.spec(se="classical"))
    assert cli.main(["log", "adjust", "--method", "holm", "--project", str(root)]) == 0
    out = capsys.readouterr().out
    want = lg.log_adjust(root, "holm")
    assert f"Holm over the Benjamini-Hochberg family of {want['m']} distinct hypotheses" in out
    q = next(v for v in want["adjusted"][str(a["id"])] if v is not None)
    assert f"#{a['id']}  " in out and f"holm {q:.4f}" in out
    assert cli.main(["log", "adjust", "--method", "hochberg", "--project", str(root)]) != 0


def test_a_rerun_is_chained_as_an_event(root):
    """PLAN_1_0 F10: each local run of a test's code appends a "rerun" event; the chain verifies and the tests read
    as before."""
    from anora.analysis import jobs as jb
    ctx = project_context_for(root)
    e = lg.run_and_log(root, ctx, sp.spec())
    view = lg.read_log(root)
    res = jb.run_local(root, jb.ContextCache(root).get()[0], e, "python")
    assert res["ok"] and lg.read_log(root) == view
    [ev] = lg.events(root, "rerun")
    assert {k: ev[k] for k in ("of", "lang", "version", "ok", "worst")} == {
        "of": e["id"], "lang": "python", "version": res["program"]["version"], "ok": True, "worst": res["worst"]}
    assert cli.main(["log", "verify", "--project", str(root)]) == 0


_APPENDER = """
import sys
from anora.analysis import log as lg
root = sys.argv[1]
for _ in range(200):
    with lg.writing(root):     # run_and_log's step: the next id and its append under one lock
        lg.append(root, {"id": lg._next_id(lg.read_log(root), "w"), "ts": "2026-12-26T00:00:00.000Z", "terms": [],
                         "by": "w"})
"""


def test_two_processes_appending_at_once_keep_one_chain(tmp_path):
    """PLAN_1_0 F11: every append holds build/log.lock as well as the thread lock, so two processes (the server and a
    script) appending at the same moment neither fork the chain nor take the same id."""
    import os
    env = {**os.environ, "PYTHONPATH": os.pathsep.join(sys.path)}
    procs = [subprocess.Popen([sys.executable, "-c", _APPENDER, str(tmp_path)], env=env) for _ in range(2)]
    assert [p.wait(timeout=300) for p in procs] == [0, 0]
    raw = [json.loads(x) for x in lines(tmp_path) if x]
    assert len(raw) == 402 and raw[1]["event"] == "opened-by" and len({x["id"] for x in raw[2:]}) == 400
    assert verify(tmp_path / lg.LOG)[0] is True
    assert (tmp_path / "build" / "log.lock").is_file()


def test_a_new_build_says_so_with_its_first_line_and_reading_writes_nothing(root, monkeypatch, capsys):
    """PLAN_1_0 A12: the first line a build appends to a log whose last "opened-by" event names another build is
    preceded by one "opened-by" event; the second append adds none; opening, reading and verifying write nothing."""
    ctx = project_context_for(root)
    lg.run_and_log(root, ctx, sp.spec())
    before = (root / lg.LOG).read_bytes()
    view = lg.read_log(root)
    client = TestClient(create_app(root), base_url=BASE)            # anora open, and what the page reads first
    for url in ("/api/project", "/api/analyses"):                  # /api/analyses verifies the chain too
        assert client.get(url).status_code == 200
    lg.read_log(root), lg.log_bh(root), verify(root / lg.LOG)
    assert cli.main(["log", "verify", "--project", str(root)]) == 0
    assert (root / lg.LOG).read_bytes() == before
    monkeypatch.setattr(lg, "build", lambda: {"version": "9.9.9", "commit": "abc1234", "lock": "0123456789ab"})
    e = lg.run_and_log(root, ctx, sp.spec(se="classical"))
    new = [json.loads(x) for x in (root / lg.LOG).read_bytes()[len(before):].decode("utf-8").splitlines()]
    assert [x.get("event") or x["type"] for x in new] == ["opened-by", "test"]
    assert {k: new[0][k] for k in ("version", "commit", "lock")} == {"version": "9.9.9", "commit": "abc1234",
                                                                    "lock": "0123456789ab"}
    lg.set_hidden(root, e["id"])                                    # the second append by the same build: none
    assert [o["event"] for o in lg.events(root, "opened-by")][-1:] == ["opened-by"]
    assert len(lg.events(root, "opened-by")) == 2
    assert [x.get("id") for x in lg.read_log(root)] == [v["id"] for v in view] + [e["id"]]
    capsys.readouterr()
    assert cli.main(["log", "verify", "--project", str(root)]) == 0


def test_a_release_build_names_its_commit_and_lock_in_the_event(root, monkeypatch):
    """PLAN_1_0 A12 with A2: the event's commit and lock are the release's anora/_build.py (write_build.py's COMMIT and
    LOCK, whole), so a wheel's first append says which commit and uv.lock wrote from there on; a checkout's are null."""
    import anora
    monkeypatch.setitem(sys.modules, "anora._build", None)              # as in a checkout: no _build.py
    monkeypatch.delattr(anora, "_build", raising=False)
    assert {k: lg.build()[k] for k in ("commit", "lock")} == {"commit": None, "lock": None}
    built = SimpleNamespace(COMMIT="0123456789abcdef0123456789abcdef01234567", LOCK="ab" * 32)
    monkeypatch.setitem(sys.modules, "anora._build", built)
    monkeypatch.setattr(anora, "_build", built, raising=False)
    before = (root / lg.LOG).read_bytes() if (root / lg.LOG).exists() else b""
    lg.run_and_log(root, project_context_for(root), sp.spec())
    new = [json.loads(x) for x in (root / lg.LOG).read_bytes()[len(before):].decode("utf-8").splitlines()]
    ev = [x for x in new if x.get("event") == "opened-by"]
    assert len(ev) == 1 and (ev[0]["commit"], ev[0]["lock"]) == (built.COMMIT, built.LOCK)
    assert verify(root / lg.LOG)[0] is True
