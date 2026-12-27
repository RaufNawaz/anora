"""tools/release/write_build.py (PLAN_1_0 A2): the release build's src/anora/_build.py, which says which commit and
which uv.lock a wheel was built from. Its output must parse as Python and hold exactly HEAD's 40 hex and uv.lock's
SHA-256, or `anora --version` and the log's "opened-by" event (A12) would name another build."""
from __future__ import annotations

import ast
import hashlib
import importlib.util
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
TOOL = REPO / "tools" / "release" / "write_build.py"


def _git_head() -> str | None:
    if shutil.which("git") is None:
        return None
    r = subprocess.run(["git", "rev-parse", "HEAD"], cwd=REPO, capture_output=True, text=True, check=False)
    return r.stdout.strip() if r.returncode == 0 else None


def _assigned(path: Path) -> dict:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    return {t.id: n.value.value for n in tree.body if isinstance(n, ast.Assign)
            for t in n.targets if isinstance(t, ast.Name) and isinstance(n.value, ast.Constant)}


@pytest.mark.skipif(_git_head() is None, reason="not a git checkout (the public tree has no history)")
def test_the_build_file_parses_and_names_head_and_the_lock(tmp_path):
    out = tmp_path / "_build.py"
    r = subprocess.run([sys.executable, str(TOOL), "--out", str(out)], capture_output=True, text=True, check=False)
    assert r.returncode == 0, r.stderr
    values = _assigned(out)
    assert values == {"COMMIT": _git_head(), "LOCK": hashlib.sha256((REPO / "uv.lock").read_bytes()).hexdigest()}
    assert len(values["COMMIT"]) == 40 and len(values["LOCK"]) == 64
    spec = importlib.util.spec_from_file_location("_build_written", out)    # and it imports as anora._build would
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    assert (mod.COMMIT, mod.LOCK) == (values["COMMIT"], values["LOCK"])
    assert values["COMMIT"][:12] in r.stdout and values["LOCK"][:12] in r.stdout


def test_no_lock_no_build_file(tmp_path):
    """Without uv.lock there is no lock to name: it refuses and writes nothing, rather than a file with a blank."""
    out = tmp_path / "_build.py"
    r = subprocess.run([sys.executable, str(TOOL), "--root", str(tmp_path), "--out", str(out)],
                       capture_output=True, text=True, check=False)
    assert r.returncode != 0 and "uv.lock" in r.stderr
    assert not out.exists()


def test_the_default_place_is_the_gitignored_artifact():
    spec = importlib.util.spec_from_file_location("write_build", TOOL)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    assert mod.OUT == Path("src/anora/_build.py")
    assert "src/anora/_build.py" in (REPO / ".gitignore").read_text(encoding="utf-8").splitlines()


@pytest.mark.skipif(shutil.which("git") is None, reason="needs git")
def test_a_tree_inside_another_repository_names_no_commit(tmp_path):
    """A copied or unpacked tree with no .git of its own, sitting inside another repository: `git rev-parse HEAD`
    there answers with the outer repository's HEAD, which the wheel was not built from. It refuses and writes nothing."""
    outer, inner = tmp_path / "outer", tmp_path / "outer" / "inner"
    inner.mkdir(parents=True)
    git = ["git", "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false"]
    subprocess.run(git + ["init", "-q", str(outer)], check=True)
    subprocess.run(git + ["-C", str(outer), "commit", "-q", "--allow-empty", "-m", "outer"], check=True)
    (inner / "uv.lock").write_text("lock\n", encoding="utf-8")
    out = tmp_path / "_build.py"
    r = subprocess.run([sys.executable, str(TOOL), "--root", str(inner), "--out", str(out)],
                       capture_output=True, text=True, check=False)
    assert r.returncode != 0 and "not the top of a git checkout" in r.stderr
    assert not out.exists()
