"""tools/ci/parity_change.sh, the goldens guard's commit-line check (docs/PLAN_1_0.md F3): a change that touches a
GOLDEN.sha256 under tests/parity/, a file under tests/parity/*/golden/ or tests/parity/TOLERANCES.json is red unless a
commit on the branch has a message line starting `parity change:`. Each case builds a throwaway repository in
tmp_path with a `main` and a branch off it, which is the plan's "a throwaway branch goes red", done locally."""
from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "tools" / "ci" / "parity_change.sh"

pytestmark = pytest.mark.skipif(not (shutil.which("git") and shutil.which("bash")), reason="needs git and bash")

FILES = {
    "tests/parity/TOLERANCES.json": '{"tests/parity/test_run.py": [1e-09]}\n',
    "tests/parity/pakistan/GOLDEN.sha256": "abc  specs/a.json.gz\n",
    "tests/parity/pakistan/golden/specs/a.json.gz": "a\n",
    "tests/parity/synthetic/GOLDEN.sha256": "def  specs/b.json.gz\n",
    "tests/parity/synthetic/golden/specs/b.json.gz": "b\n",
    "tests/parity/test_run.py": "x = 1\n",
    "src/anora/app.py": "y = 1\n",
}


def _git(repo: Path, *args: str) -> str:
    env = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid",
           "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid", "GIT_CONFIG_NOSYSTEM": "1"}
    env.pop("GIT_DIR", None)
    env.pop("GIT_WORK_TREE", None)
    return subprocess.run(["git", "-c", "commit.gpgsign=false", *args], cwd=repo, env=env, check=True,
                          capture_output=True, text=True).stdout


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    r = tmp_path / "r"
    r.mkdir()
    _git(r, "init", "-q", "-b", "main")
    for name, text in FILES.items():
        (r / name).parent.mkdir(parents=True, exist_ok=True)
        (r / name).write_text(text)
    _git(r, "add", "-A")
    _git(r, "commit", "-q", "-m", "base")
    _git(r, "checkout", "-q", "-b", "work")
    return r


def _commit(repo: Path, name: str, message: str) -> None:
    p = repo / name
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(p.read_text() + "changed\n" if p.exists() else "new\n")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", message)


def _check(repo: Path, base: str = "main") -> subprocess.CompletedProcess:
    return subprocess.run(["bash", str(SCRIPT), base], cwd=repo, capture_output=True, text=True, check=False)


def test_tolerances_edit_is_red(repo):
    _commit(repo, "tests/parity/TOLERANCES.json", "test(parity): loosen a tolerance")
    r = _check(repo)
    assert r.returncode == 1, r.stdout + r.stderr
    assert "tests/parity/TOLERANCES.json" in r.stdout + r.stderr


def test_tolerances_edit_with_parity_change_line_is_green(repo):
    _commit(repo, "tests/parity/TOLERANCES.json", "fix(stats): a ruled change\n\nparity change: ruled by Rauf")
    r = _check(repo)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "tests/parity/TOLERANCES.json" in r.stdout


def test_line_on_an_earlier_commit_of_the_branch_counts(repo):
    _commit(repo, "src/anora/app.py", "fix(stats): the ruling\n\nparity change: K1")
    _commit(repo, "tests/parity/pakistan/GOLDEN.sha256", "test(parity): the manifest rewritten")
    assert _check(repo).returncode == 0


def test_parity_change_inside_a_line_is_not_enough(repo):
    # K1's first commit (80d4019) had "parity change:" after its "fix(stats): " prefix only.
    _commit(repo, "tests/parity/TOLERANCES.json", "fix(stats): parity change: not at the start of a line")
    assert _check(repo).returncode == 1


def test_synthetic_manifest_edit_is_red(repo):
    _commit(repo, "tests/parity/synthetic/GOLDEN.sha256", "test(parity): rewrite the synthetic manifest")
    r = _check(repo)
    assert r.returncode == 1
    assert "tests/parity/synthetic/GOLDEN.sha256" in r.stdout + r.stderr


def test_pakistan_manifest_edit_is_red(repo):
    _commit(repo, "tests/parity/pakistan/GOLDEN.sha256", "test(parity): rewrite the manifest")
    assert _check(repo).returncode == 1


def test_golden_file_edit_is_red(repo):
    _commit(repo, "tests/parity/pakistan/golden/specs/a.json.gz", "test(parity): edit a golden")
    r = _check(repo)
    assert r.returncode == 1
    assert "tests/parity/pakistan/golden/specs/a.json.gz" in r.stdout + r.stderr


def test_new_and_removed_golden_files_are_red(repo):
    _commit(repo, "tests/parity/synthetic/golden/specs/new.json.gz", "test(parity): add a golden")
    assert _check(repo).returncode == 1
    _git(repo, "reset", "-q", "--hard", "main")
    _git(repo, "rm", "-q", "tests/parity/synthetic/golden/specs/b.json.gz")
    _git(repo, "commit", "-q", "-m", "test(parity): remove a golden")
    assert _check(repo).returncode == 1


def test_golden_moved_out_is_red(repo):
    # A rename is listed under both names, so moving a golden out of golden/ still counts.
    _git(repo, "mv", "tests/parity/pakistan/golden/specs/a.json.gz", "tests/a.json.gz")
    _git(repo, "commit", "-q", "-m", "chore: move a file")
    assert _check(repo).returncode == 1


def test_unrelated_change_is_green(repo):
    _commit(repo, "src/anora/app.py", "feat(app): something else")
    _commit(repo, "tests/parity/test_run.py", "test(parity): a parity test, not a golden or tolerance")
    r = _check(repo)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "src/anora/app.py" in r.stdout


def test_no_change_is_green(repo):
    assert _check(repo).returncode == 0


def test_base_that_is_not_a_commit_is_an_error(repo):
    r = _check(repo, "no-such-ref")
    assert r.returncode == 2
    assert "no-such-ref" in r.stderr


def test_without_a_base_is_an_error(repo):
    r = subprocess.run(["bash", str(SCRIPT)], cwd=repo, capture_output=True, text=True, check=False)
    assert r.returncode == 2


def test_ci_push_runs_never_share_a_concurrency_group():
    # GitHub cancels a run waiting in a concurrency group when a newer one queues. The step checks each push's own
    # github.event.before..github.sha, so a cancelled push run's commits would never be checked: every push run
    # gets its own group (its sha), and pull requests and manual runs keep theirs (the ref).
    text = (REPO / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    block = text.split("\nconcurrency:\n", 1)[1].split("\n\n", 1)[0]
    group = next(line for line in block.splitlines() if line.strip().startswith("group:"))
    assert "github.event_name == 'push' && github.sha || github.ref" in group, group
