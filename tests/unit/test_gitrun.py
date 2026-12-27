"""Every git command Anora runs in a project's folder goes through anora.gitrun, which keeps the folder's own git
configuration (a monitor, a filter, a hook, a signing program) from running anything (the branch audit's finding on
GET /api/backup)."""
from __future__ import annotations

import re
import shutil
import subprocess
from pathlib import Path

import pytest

from anora import gitrun

SRC = Path(__file__).resolve().parents[2] / "src" / "anora"


def test_no_module_runs_git_but_gitrun():
    """`["git", ...]` appears in no module but gitrun (the code generators write code, they run no git)."""
    found = [p.relative_to(SRC).as_posix() for p in SRC.rglob("*.py")
             if p.name != "gitrun.py" and "codegen" not in p.parts
             and re.search(r"""\[\s*["']git["']\s*,""", p.read_text(encoding="utf-8"))]
    assert found == []


@pytest.mark.skipif(shutil.which("git") is None, reason="git is not on PATH")
def test_a_planted_monitor_filter_and_hook_do_not_run(tmp_path):
    repo, marks = tmp_path / "repo", tmp_path / "marks"
    repo.mkdir()
    marks.mkdir()
    run = lambda *a: subprocess.run(["git", *a], cwd=repo, check=True, capture_output=True)
    run("init", "-q")
    run("config", "user.name", "Test Person")
    run("config", "user.email", "test@invalid")
    (repo / "a.txt").write_text("one\n", encoding="utf-8")
    run("add", "-A")
    run("commit", "-qm", "one")
    run("config", "core.fsmonitor", f"touch '{marks / 'fsmonitor'}'; false")
    run("config", "filter.planted.clean", f"touch '{marks / 'filter'}'; cat")
    run("config", "commit.gpgSign", "true")
    run("config", "gpg.program", str(marks / "nowhere-gpg"))
    (repo / ".git" / "info" / "attributes").write_text("* filter=planted\n", encoding="utf-8")
    for name in ("pre-commit", "post-commit", "post-index-change"):
        hook = repo / ".git" / "hooks" / name
        hook.write_text(f"#!/bin/sh\ntouch '{marks / name}'\n", encoding="utf-8")
        hook.chmod(0o755)
    (repo / "a.txt").write_text("two\n", encoding="utf-8")
    assert gitrun.run(repo, "status", "--porcelain").stdout.strip() == "M a.txt"
    assert gitrun.run(repo, "add", "a.txt", write=True).returncode == 0
    done = gitrun.run(repo, "commit", "-qm", "two", write=True)
    assert done.returncode == 0, done.stderr                      # no signing program was asked for
    assert sorted(p.name for p in marks.iterdir()) == []
    # The same folder through plain git does run them: the test plants what it says.
    (repo / "a.txt").write_text("three\n", encoding="utf-8")
    subprocess.run(["git", "status", "--porcelain"], cwd=repo, capture_output=True, check=False)
    subprocess.run(["git", "add", "a.txt"], cwd=repo, capture_output=True, check=False)
    assert {"fsmonitor", "filter", "post-index-change"} <= {p.name for p in marks.iterdir()}
