"""Every git command Anora runs in a project's folder goes through anora.gitrun, which keeps the folder's own git
configuration (a monitor, a filter, a hook, a signing program) from running anything (the branch audit's finding on
GET /api/backup)."""
from __future__ import annotations

import re
import shutil
import subprocess
from datetime import UTC, datetime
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


def _repo(path: Path):
    """A repository with a.txt committed, and git in it with the test's own configuration."""
    path.mkdir()
    run = lambda *a: subprocess.run(["git", *a], cwd=path, check=True, capture_output=True, text=True).stdout
    run("init", "-q")
    run("config", "user.name", "Test Person")
    run("config", "user.email", "test@invalid")
    (path / "a.txt").write_text("one\n", encoding="utf-8")
    run("add", "-A")
    run("commit", "-qm", "one")
    return run


@pytest.mark.skipif(shutil.which("git") is None, reason="git is not on PATH")
def test_a_planted_signature_checker_does_not_run(tmp_path):
    """log.showSignature and gpg.program in the folder's config, and a last commit carrying a gpgsig header: the
    backup line's `git log` and the anchor's run no signature checker, and the line reads git's date, not 'No
    signature' (review of the branch audit's gitrun)."""
    from anora.analysis import anchor
    marks, gpg = tmp_path / "marks", tmp_path / "fakegpg"
    marks.mkdir()
    gpg.write_text(f"#!/bin/sh\ntouch '{marks / 'gpg'}'\nexit 1\n", encoding="utf-8")
    gpg.chmod(0o755)
    run = _repo(tmp_path / "repo")
    repo = tmp_path / "repo"
    (repo / "a.txt").write_text("two\n", encoding="utf-8")
    run("add", "a.txt")
    tree, parent = run("write-tree").strip(), run("rev-parse", "HEAD").strip()
    who = "Test Person <test@invalid> 1798000000 +0000"
    body = (f"tree {tree}\nparent {parent}\nauthor {who}\ncommitter {who}\n"
            "gpgsig -----BEGIN PGP SIGNATURE-----\n \n iQEzBAABCAAdFiEE\n -----END PGP SIGNATURE-----\n\ntwo\n")
    signed = subprocess.run(["git", "hash-object", "-t", "commit", "-w", "--stdin"], cwd=repo, input=body, text=True,
                            check=True, capture_output=True).stdout.strip()
    run("update-ref", "HEAD", signed)
    run("config", "log.showSignature", "true")
    for key in ("gpg.program", "gpg.openpgp.program", "gpg.x509.program", "gpg.ssh.program"):
        run("config", key, str(gpg))
    b = anchor.backup(repo)
    assert b["committed"] == datetime.fromtimestamp(1798000000, UTC).isoformat()
    assert b["commit"] == signed[:len(b["commit"])]
    assert "signature" not in b["text"].lower() and b["changed"] is False
    assert gitrun.run(repo, "log", "-1", "--format=%H", "--", "a.txt").stdout.strip() == signed
    assert sorted(p.name for p in marks.iterdir()) == []
    subprocess.run(["git", "log", "-1", "--format=%H"], cwd=repo, capture_output=True, check=False)
    assert (marks / "gpg").exists()                               # plain git does run it: the test plants what it says


@pytest.mark.skipif(shutil.which("git") is None, reason="git is not on PATH")
def test_a_filter_named_with_an_equals_sign_or_marked_required_is_emptied(tmp_path):
    """A filter named x=y (git's -c would cut its key at the '=') does not run, and a required filter (what `git lfs
    install --local` writes) emptied does not make git status fail, so the backup line still sees the change."""
    from anora.analysis import anchor
    marks = tmp_path / "marks"
    marks.mkdir()
    run = _repo(tmp_path / "repo")
    repo = tmp_path / "repo"
    (repo / "b.md").write_text("one\n", encoding="utf-8")
    run("add", "b.md")
    run("commit", "-qm", "b")
    run("config", "filter.x=y.clean", f"touch '{marks / 'eq'}'; cat")
    run("config", "filter.q.clean", f"touch '{marks / 'required'}'; cat")
    run("config", "filter.q.smudge", "cat")
    run("config", "filter.q.required", "true")
    (repo / ".git" / "info" / "attributes").write_text("*.txt filter=x=y\n*.md filter=q\n", encoding="utf-8")
    (repo / "a.txt").write_text("two\n", encoding="utf-8")
    (repo / "b.md").write_text("two\n", encoding="utf-8")
    st = gitrun.run(repo, "status", "--porcelain")
    assert st.returncode == 0, st.stderr
    assert sorted(st.stdout.split()) == ["M", "M", "a.txt", "b.md"]
    assert anchor.backup(repo)["changed"] is True
    assert gitrun.run(repo, "add", "a.txt", "b.md", write=True).returncode == 0
    assert sorted(p.name for p in marks.iterdir()) == []
    # the control: a.txt changed again, so plain git must clean it (with the index just written, whether git looks
    # at an unchanged file again depends on its timestamps, which made this line pass or fail by timing)
    (repo / "a.txt").write_text("three\n", encoding="utf-8")
    subprocess.run(["git", "add", "a.txt"], cwd=repo, capture_output=True, check=False)
    assert (marks / "eq").exists()                                # plain git does run it


@pytest.mark.skipif(shutil.which("git") is None, reason="git is not on PATH")
def test_a_submodules_own_filter_does_not_run(tmp_path):
    """git status in the folder would run status inside each submodule, with the submodule's own configuration's
    filters, which gitrun never reads: the backup line leaves submodules out, even where the folder's config asks
    for them (submodule.<name>.ignore=none)."""
    from anora.analysis import anchor
    marks = tmp_path / "marks"
    marks.mkdir()
    _repo(tmp_path / "inner")
    run = _repo(tmp_path / "sup")
    sup = tmp_path / "sup"
    run("-c", "protocol.file.allow=always", "submodule", "add", "-q", str(tmp_path / "inner"), "sub")
    run("commit", "-qm", "sub")
    run("config", "submodule.sub.ignore", "none")
    subprocess.run(["git", "config", "filter.planted.clean", f"touch '{marks / 'subfilter'}'; cat"], cwd=sup / "sub",
                   check=True, capture_output=True)
    (sup / ".git" / "modules" / "sub" / "info").mkdir(exist_ok=True)
    (sup / ".git" / "modules" / "sub" / "info" / "attributes").write_text("* filter=planted\n", encoding="utf-8")
    (sup / "sub" / "a.txt").write_text("two\n", encoding="utf-8")
    anchor.backup(sup)
    assert sorted(p.name for p in marks.iterdir()) == []
    subprocess.run(["git", "status", "--porcelain"], cwd=sup, capture_output=True, check=False)
    assert (marks / "subfilter").exists()                         # plain git does run it


def test_the_backup_line_reads_utc_the_same_whatever_gits_version(tmp_path, monkeypatch):
    """Newer git prints a UTC commit time in %cI as ...Z, older git as ...+00:00 (CI's runner and this sandbox
    differ): the backup line gives +00:00 either way, so the Study home reads the same on both."""
    import subprocess as sp

    from anora.analysis import anchor
    answers = {"rev-parse": "true\n", "log": "2026-12-23T04:26:40Z\tabc1234\n", "status": ""}

    def fake(root, *args):
        return sp.CompletedProcess(args, 0, answers[args[0]], "")
    monkeypatch.setattr(anchor, "_git", fake)
    b = anchor.backup(tmp_path)
    assert b["committed"] == "2026-12-23T04:26:40+00:00"
    assert "(+00:00)" in b["text"] and b["changed"] is False
