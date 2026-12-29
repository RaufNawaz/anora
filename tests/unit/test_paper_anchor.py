"""The paper anchors its log (PLAN_1_0 0.4, "The paper anchors its log"): the methods paragraph's last sentence names
the log's line count and last hash, numbers.tex gains \\anoraLogHash, \\anoraLogLines and \\anoraVersion, and each
anchor ("Commit and record" in a git repository, or the mailto: link) is an appended `anchored` event that the v2
checker verifies, the anchored hash found in the chain; a project outside git is refused in one sentence; the
plate's place in the log carries the latest anchor; CITATION.cff cites Anora itself."""
from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest
import synthetic_project as sp
from fastapi.testclient import TestClient

from anora import __version__, paper
from anora import project as proj
from anora.analysis import anchor
from anora.analysis.context import project_context_for
from anora.analysis.log import LOG, _raw, run_and_log
from anora.analysis.nextchecks import place
from anora.analysis.verify_log import verify
from anora.frame.io import read_frame
from anora.paper import methods, numbers
from anora.server.app import create_app

HEADERS = {"X-Anora": "1"}
GIT = shutil.which("git")


@pytest.fixture(scope="module")
def project(tmp_path_factory):
    root = tmp_path_factory.mktemp("anchor") / "p"
    sp.build(root)
    f = read_frame(root / "build" / "frame")
    proj.Project(folder=root, country="XXX", country_name="Testland", provider="ocha", provider_version="",
                 licence="CC BY-IGO", redistributable=True, crs=f.crs, h3_res=f.h3_res, h3_parent_res=f.h3_parent_res,
                 cell_cap=60_000, level_names=f.level_names, level_names_plural=f.level_names_plural).save()
    e = run_and_log(root, project_context_for(root), sp.spec())
    return root, e["id"]


def fresh(project, tmp_path, git: bool = False) -> Path:
    copy = tmp_path / "p"
    shutil.copytree(project[0], copy)
    if git:
        run = lambda *a: subprocess.run(["git", *a], cwd=copy, check=True, capture_output=True)
        run("init", "-q")
        run("config", "user.name", "Test Person")
        run("config", "user.email", "test@invalid")
        run("add", "-A")
        run("commit", "-qm", "the project")
    return copy


def tail(root: Path) -> tuple[int, str]:
    raw = _raw(root / LOG)
    return len(raw), raw[-1]["hash"]


def test_the_methods_paragraph_ends_with_the_logs_hash_and_length(project):
    root, _ = project
    n, h = tail(root)
    S = methods.sentences(paper.load(root))
    assert S[-1] == ((f"Analysed with Anora {__version__}. The analysis log has {n} lines; its last hash is {h}; the "
                      "replication package's results/verify_log.py checks the chain up to it."), "analyses/log.jsonl")
    assert methods.render(paper.load(root), "md").split("\n\n")[1].endswith("checks the chain up to it.")


def test_numbers_tex_gains_the_logs_macros(project):
    root, _ = project
    n, h = tail(root)
    pp = paper.load(root)
    tex = numbers.render(pp, "tex")
    for line in (rf"\newcommand{{\anoraLogHash}}{{{h}}}", rf"\newcommand{{\anoraLogLines}}{{{n}}}",
                 rf"\newcommand{{\anoraVersion}}{{{__version__}}}"):
        assert line in tex.splitlines(), line
    assert tex.index(r"\anoraLogHash") < tex.index("% test ")
    assert "anoraLog" not in numbers.render(pp, "csv")                   # numbers.csv holds the tests' numbers only
    assert all(r["macro"].startswith("anora") and "Log" not in r["macro"][:8] for r in numbers.rows(pp))


def test_outside_git_commit_and_record_is_refused_in_one_sentence(project, tmp_path):
    root = fresh(project, tmp_path)
    before = (root / LOG).read_bytes()
    with pytest.raises(anchor.AnchorError) as e:
        anchor.commit(root)
    msg = str(e.value)
    assert "not in a git repository" in msg and "\n" not in msg and msg.endswith(".") and msg.count(". ") == 0
    assert (root / LOG).read_bytes() == before
    assert anchor.state(root)["git"] is False


@pytest.mark.skipif(GIT is None, reason="git is not on PATH")
def test_commit_and_record_commits_the_log_and_appends_an_anchored_event(project, tmp_path):
    root = fresh(project, tmp_path, git=True)
    n, h = tail(root)
    ev = anchor.commit(root)
    assert ev["event"] == "anchored" and ev["how"] == "git" and ev["anchor"] == h and ev["lines"] == n
    assert re.fullmatch(r"[0-9a-f]{40}", ev["commit"])
    shown = subprocess.run(["git", "show", f"{ev['commit']}:analyses/log.jsonl"], cwd=root, check=True,
                           capture_output=True, text=True).stdout
    assert json.loads(shown.splitlines()[-1])["hash"] == h and len(shown.splitlines()) == n
    raw = _raw(root / LOG)
    assert raw[-1]["event"] == "anchored" and raw[-1]["hash"] == ev["hash"] and len(raw) == n + 1
    ok, report = verify(root / LOG, h)
    assert ok and any("anchor found at line" in r for r in report), report
    assert verify(root / LOG)[0]
    st = anchor.state(root)
    assert st["git"] is True and st["anchors"][-1]["commit"] == ev["commit"] and st["anchors"][-1]["line"] == n + 1
    # Again: the log changed (the event), so a second commit holds it.
    ev2 = anchor.commit(root)
    assert ev2["commit"] != ev["commit"] and ev2["anchor"] == ev["hash"] and ev2["lines"] == n + 1
    assert verify(root / LOG, ev["hash"])[0]
    # Only the log is committed: a change she staged stays staged, out of the commit.
    (root / "anora.toml").write_text((root / "anora.toml").read_text(encoding="utf-8") + "\n", encoding="utf-8")
    subprocess.run(["git", "add", "anora.toml"], cwd=root, check=True, capture_output=True)
    ev3 = anchor.commit(root)
    status = subprocess.run(["git", "status", "--porcelain"], cwd=root, check=True, capture_output=True, text=True).stdout
    assert "M  anora.toml" in status.splitlines()
    files = subprocess.run(["git", "show", "--name-only", "--format=", ev3["commit"]], cwd=root, check=True,
                           capture_output=True, text=True).stdout.split()
    assert files == ["analyses/log.jsonl"]


@pytest.mark.skipif(GIT is None, reason="git is not on PATH")
def test_commit_and_record_reads_gits_output_as_utf8_whatever_the_locale(project, tmp_path):
    """The log holds raw UTF-8 (ensure_ascii=False); a machine whose locale is not UTF-8 (Windows' cp1252) still
    anchors it. Here the locale is ASCII, in a child Python with UTF-8 mode off."""
    import os
    import sys
    root = fresh(project, tmp_path, git=True)
    run_and_log(root, project_context_for(root), sp.spec(statement="Á, Ð and ف: a statement in raw UTF-8"))
    env = {**os.environ, "LC_ALL": "C", "LANG": "C", "PYTHONCOERCECLOCALE": "0", "PYTHONUTF8": "0"}
    code = "import sys; from anora.analysis import anchor; print(anchor.commit(sys.argv[1])['commit'])"
    r = subprocess.run([sys.executable, "-X", "utf8=0", "-c", code, str(root)], env=env, capture_output=True,
                       text=True, encoding="utf-8", errors="replace", check=False)
    assert r.returncode == 0, r.stderr[-2000:]
    assert _raw(root / LOG)[-1]["event"] == "anchored" and verify(root / LOG)[0]


@pytest.mark.skipif(GIT is None, reason="git is not on PATH")
def test_git_that_hangs_is_refused_in_one_sentence(project, tmp_path, monkeypatch):
    root = fresh(project, tmp_path, git=True)
    anchor.mailed(root)
    before = (root / LOG).read_bytes()
    real = subprocess.run

    def slow(args, **kw):
        if args[0] == "git" and "commit" in args:
            raise subprocess.TimeoutExpired(args, kw.get("timeout"))
        return real(args, **kw)

    monkeypatch.setattr(anchor.subprocess, "run", slow)
    with pytest.raises(anchor.AnchorError) as e:
        anchor.commit(root)
    assert "\n" not in str(e.value) and str(e.value).endswith(".")
    assert (root / LOG).read_bytes() == before


@pytest.mark.skipif(GIT is None, reason="git is not on PATH")
def test_a_refused_commit_appends_nothing(project, tmp_path):
    root = fresh(project, tmp_path, git=True)
    branch = subprocess.run(["git", "symbolic-ref", "HEAD"], cwd=root, check=True, capture_output=True,
                            text=True).stdout.strip()
    (root / ".git" / f"{branch}.lock").write_text("", encoding="utf-8")     # git cannot move the branch
    anchor.mailed(root)                       # the log now differs from the committed one, so git must commit
    before = (root / LOG).read_bytes()
    with pytest.raises(anchor.AnchorError, match="git did not commit"):
        anchor.commit(root)
    assert (root / LOG).read_bytes() == before


def planted(root: Path, marks: Path) -> list[Path]:
    """A repository configuration the person did not write (a folder received with its .git): a file-system monitor,
    a filter's clean command on every file, and hooks, each writing a file in marks when git runs it."""
    marks.mkdir()
    out = [marks / n for n in ("fsmonitor", "filter", "pre-commit", "post-commit", "post-index-change")]
    run = lambda *a: subprocess.run(["git", *a], cwd=root, check=True, capture_output=True)
    run("config", "core.fsmonitor", f"touch '{out[0]}'; false")
    run("config", "filter.planted.clean", f"touch '{out[1]}'; cat")
    (root / ".git" / "info" / "attributes").write_text("* filter=planted\n", encoding="utf-8")
    for mark in out[2:]:
        hook = root / ".git" / "hooks" / mark.name
        hook.write_text(f"#!/bin/sh\ntouch '{mark}'\n", encoding="utf-8")
        hook.chmod(0o755)
    return out


@pytest.mark.skipif(GIT is None, reason="git is not on PATH")
def test_the_backup_line_runs_nothing_the_folders_git_names_and_writes_nothing(project, tmp_path):
    """GET /api/backup on load of the Study home: git status runs with no monitor, filter or hook of the folder's own,
    and takes no lock and writes no index (GIT_OPTIONAL_LOCKS=0)."""
    root = fresh(project, tmp_path, git=True)
    marks = planted(root, tmp_path / "marks")
    (root / "notes.md").write_text("a change\n", encoding="utf-8")
    (root / "anora.toml").write_bytes((root / "anora.toml").read_bytes() + b"\n")   # tracked, changed: git hashes it
    index = root / ".git" / "index"
    before = (index.read_bytes(), index.stat().st_mtime_ns)
    assert anchor.backup(root)["changed"] is True
    with TestClient(create_app(root, web_dist=tmp_path), base_url="http://127.0.0.1:8750") as cl:
        assert cl.get("/api/backup").json()["changed"] is True
    assert [m.name for m in marks if m.exists()] == []
    assert (index.read_bytes(), index.stat().st_mtime_ns) == before


@pytest.mark.skipif(GIT is None, reason="git is not on PATH")
def test_commit_and_record_runs_nothing_the_folders_git_names(project, tmp_path):
    root = fresh(project, tmp_path, git=True)
    marks = planted(root, tmp_path / "marks")
    anchor.mailed(root)
    ev = anchor.commit(root)
    assert ev["how"] == "git" and verify(root / LOG)[0]
    assert [m.name for m in marks if m.exists()] == []


def test_the_mail_link_names_the_hash_and_nobody(project, tmp_path):
    root = fresh(project, tmp_path)
    n, h = tail(root)
    st = anchor.state(root)
    link = urlsplit(st["mailto"])
    assert link.scheme == "mailto" and link.path == ""                          # to nobody: she chooses
    q = parse_qs(link.query)
    assert h in q["subject"][0] or h[:12] in q["subject"][0]
    assert h in q["body"][0] and f"{n} lines" in q["body"][0] and f"anora log verify --anchor {h}" in q["body"][0]
    ev = anchor.mailed(root)
    assert ev["how"] == "mail" and ev["anchor"] == h and "commit" not in ev
    assert verify(root / LOG, h)[0]


def test_the_plates_place_carries_the_latest_anchor(project, tmp_path):
    root = fresh(project, tmp_path)
    tid = project[1]
    assert place(root, tid)["anchor"] is None
    ev = anchor.mailed(root)
    a = place(root, tid)["anchor"]
    assert a == {"line": len(_raw(root / LOG)), "anchor": ev["anchor"], "lines": ev["lines"], "how": "mail",
                 "commit": None, "ts": ev["ts"]}


def test_the_anchor_routes(project, tmp_path):
    root = fresh(project, tmp_path)
    n, h = tail(root)
    with TestClient(create_app(root, web_dist=tmp_path), base_url="http://127.0.0.1:8750") as cl:
        r = cl.get("/api/paper/anchor")
        assert r.status_code == 200 and r.json()["lines"] == n and r.json()["last"] == h and r.json()["git"] is False
        assert r.json()["version"] == __version__ and r.json()["anchors"] == []
        assert cl.post("/api/paper/anchor", json={"how": "mail"}).status_code == 403
        assert cl.post("/api/paper/anchor", json={"how": "fax"}, headers=HEADERS).status_code == 422
        r = cl.post("/api/paper/anchor", json={"how": "git"}, headers=HEADERS)
        assert r.status_code == 409 and "not in a git repository" in r.json()["detail"]
        r = cl.post("/api/paper/anchor", json={"how": "mail"}, headers=HEADERS)
        assert r.status_code == 200 and r.json()["event"]["anchor"] == h
        assert r.json()["state"]["anchors"][-1]["how"] == "mail" and r.json()["state"]["lines"] == n + 1


def test_the_study_homes_backup_line(project, tmp_path):
    """PLAN_1_0 0.4 "Backups and a broken chain: the Study home's backup line" (docs/VISION_1_0.md, Study home: "Back up
    this folder: git holds the recipes, not the data"): GET /api/backup gives the sentence and, in git, when git last
    committed the folder; outside git, that it is not under version control, pointing at the manual's Backups page
    (an installed Anora ships the manual, not docs/: branch audit, firstrun 4)."""
    plain = fresh(project, tmp_path / "plain")
    b = anchor.backup(plain)
    assert (b["git"], b["committed"], b["commit"], b["changed"]) == (False, None, None, None)
    assert b["text"] == f"{anchor.BACKUP} {anchor.NOT_VERSIONED}" and "the manual's Backups page" in b["text"]
    assert "TROUBLESHOOTING" not in b["text"]
    assert "build/sources/" in b["text"] and "git holds the recipes, not the data" in b["text"]
    if GIT is None:
        pytest.skip("git is not installed")
    kept = fresh(project, tmp_path / "git", git=True)
    when, short = subprocess.run(["git", "log", "-1", "--format=%cI%x09%h"], cwd=kept, check=True, capture_output=True,
                                 text=True).stdout.strip().split("\t")
    when = when[:-1] + "+00:00" if when.endswith("Z") else when   # newer git prints UTC as Z; Anora gives +00:00
    b = anchor.backup(kept)
    assert (b["git"], b["committed"], b["commit"], b["changed"]) == (True, when, short, False)
    assert b["text"] == (f"{anchor.BACKUP} Git last committed this folder on {when[:10]} at {when[11:16]} "
                         f"({when[19:] or 'UTC'}), commit {short}.")
    (kept / "notes.md").write_text("a change\n", encoding="utf-8")
    assert anchor.backup(kept)["changed"] is True
    assert anchor.backup(kept)["text"].endswith(f"commit {short}; files have changed since.")
    empty = tmp_path / "empty"
    shutil.copytree(project[0], empty)
    subprocess.run(["git", "init", "-q"], cwd=empty, check=True, capture_output=True)
    b = anchor.backup(empty)
    assert b["git"] is True and b["committed"] is None
    assert b["text"] == f"{anchor.BACKUP} Git holds no commit of this folder yet."
    with TestClient(create_app(kept, web_dist=tmp_path), base_url="http://127.0.0.1:8750") as cl:
        assert cl.get("/api/backup").json() == anchor.backup(kept)


def test_the_backup_line_when_git_cannot_run(project, tmp_path, monkeypatch):
    """Without git on PATH (or git not finishing) Anora cannot tell whether the folder is under version control, so the
    backup line says that, git None, rather than "not under version control" (nothing invented)."""
    kept = fresh(project, tmp_path / "git")

    def no_git(*a, **k):
        raise FileNotFoundError("git")
    monkeypatch.setattr(anchor.subprocess, "run", no_git)
    b = anchor.backup(kept)
    assert (b["git"], b["committed"], b["commit"], b["changed"]) == (None, None, None, None)
    assert b["text"] == f"{anchor.BACKUP} {anchor.NO_GIT}" and anchor.NOT_VERSIONED not in b["text"]

    def slow(*a, **k):
        raise subprocess.TimeoutExpired("git", 60)
    monkeypatch.setattr(anchor.subprocess, "run", slow)
    assert anchor.backup(kept)["git"] is None


@pytest.mark.skipif(GIT is None, reason="git is not on PATH")
def test_the_backup_line_when_git_status_fails(project, tmp_path):
    """git status failing (here a damaged index) leaves whether files changed unknown: changed None and a sentence
    saying so with git's complaint, never "matches its last commit" (review of the branch audit's gitrun)."""
    kept = fresh(project, tmp_path / "git", git=True)
    (kept / ".git" / "index").write_bytes(b"not an index")
    b = anchor.backup(kept)
    assert b["git"] is True and b["committed"] is not None and b["changed"] is None
    assert b["text"].endswith("; Anora could not tell whether files have changed since: git status said "
                              f"\"{anchor._first(anchor._git(kept, 'status', '--porcelain'))}\".")


def test_citation_cff_cites_anora():
    text = (Path(__file__).resolve().parents[2] / "CITATION.cff").read_text(encoding="utf-8")
    assert text.startswith("cff-version: 1.2.0\n")
    for line in ("title: Anora", "type: software", f'version: "{__version__}"', "message: "):
        assert line in text.splitlines() or any(x.startswith(line) for x in text.splitlines()), line
    assert re.search(r"^authors:\n  - ", text, re.MULTILINE)
