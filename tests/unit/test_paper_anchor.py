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
    # Only the log is committed: another change stays as it was.
    (root / "notes.txt").write_text("not committed\n", encoding="utf-8")
    anchor.commit(root)
    status = subprocess.run(["git", "status", "--porcelain"], cwd=root, check=True, capture_output=True, text=True).stdout
    assert "notes.txt" in status


@pytest.mark.skipif(GIT is None, reason="git is not on PATH")
def test_a_refused_commit_appends_nothing(project, tmp_path):
    root = fresh(project, tmp_path, git=True)
    hook = root / ".git" / "hooks" / "pre-commit"
    hook.write_text("#!/bin/sh\necho 'the hook says no' >&2\nexit 1\n", encoding="utf-8")
    hook.chmod(0o755)
    anchor.mailed(root)                       # the log now differs from the committed one, so git must commit
    before = (root / LOG).read_bytes()
    with pytest.raises(anchor.AnchorError, match="git did not commit"):
        anchor.commit(root)
    assert (root / LOG).read_bytes() == before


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


def test_citation_cff_cites_anora():
    text = (Path(__file__).resolve().parents[2] / "CITATION.cff").read_text(encoding="utf-8")
    assert text.startswith("cff-version: 1.2.0\n")
    for line in ("title: Anora", "type: software", f'version: "{__version__}"', "message: "):
        assert line in text.splitlines() or any(x.startswith(line) for x in text.splitlines()), line
    assert re.search(r"^authors:\n  - ", text, re.MULTILINE)
