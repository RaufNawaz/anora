"""tools/release/public_tree.py (PLAN_1_0 decision 9, LICPREP 5): a clean copy of one commit for a future public
repository, with no history and no restricted file (the Pakistan fixtures and goldens, boundary and project data), and
a check that finds a restricted file by its path, by content markers (the viewer's embedded data, GADM's file names,
headers and ids, Pakistan's p-codes) and by the bytes of any restricted file under another name. It never creates a
repository or pushes."""
from __future__ import annotations

import base64
import gzip
import hashlib
import importlib.util
import shutil
import subprocess
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]

pytestmark = pytest.mark.skipif(shutil.which("git") is None, reason="git is not on PATH")


def _tool():
    spec = importlib.util.spec_from_file_location("public_tree", REPO / "tools" / "release" / "public_tree.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


P = _tool()


def _git(root: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(root), "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgSign=false",
                    *args], check=True, capture_output=True)


def _repo(tmp_path: Path, files: dict[str, bytes]) -> Path:
    root = tmp_path / "repo"
    for rel, data in files.items():
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_bytes(data)
    _git(root, "init", "-q")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "x")
    return root


GOLDEN = b'{"spec": "ols_district", "b": [0.25, 1.5]}\n'
BASE = {"src/anora/x.py": b"print('GID_0, NAME_0 in code is fine')\n",
        "tests/parity/pakistan/golden/a.json": GOLDEN,
        "tests/parity/pakistan/source/viewer_index.html": b"<html>data</html>",
        "tests/parity/test_x.py": b"# code that reads the fixtures stays\n",
        "web/public/basemap/land.geojson": b'{"type": "FeatureCollection", "features": []}',
        "design/concept-1.0/build/build.py": b"# a tracked build/ below the top is code\n",
        "README.md": b"Lakshadweep ('IND.18_1') is quoted, as findings do.\n"}


def test_the_public_tree_has_no_history_and_no_restricted_file(tmp_path):
    root = _repo(tmp_path, {**BASE, "data/pak.gpkg": b"SQLite format 3", "build/sources/gadm41_PAK_2.json": b"{}"})
    out = tmp_path / "public"
    n, left, findings = P.build(root, "HEAD", out)
    assert findings == []
    assert sorted(p.relative_to(out).as_posix() for p in out.rglob("*") if p.is_file()) == [
        "PUBLIC_TREE", "README.md", "design/concept-1.0/build/build.py", "src/anora/x.py", "tests/parity/test_x.py",
        "web/public/basemap/land.geojson"]
    assert n == 5 and not (out / ".git").exists() and not (out / "tests" / "parity" / "pakistan").exists()
    assert sorted(x.split(":")[0] for x in left) == ["build/sources/gadm41_PAK_2.json", "data/pak.gpkg",
                                                     "tests/parity/pakistan/golden/a.json",
                                                     "tests/parity/pakistan/source/viewer_index.html"]
    with pytest.raises(SystemExit, match="not empty"):
        P.build(root, "HEAD", out)


@pytest.mark.parametrize("rel, data, says", [
    ("docs/copy_of_golden.json", GOLDEN, "the same bytes as tests/parity/pakistan/golden/a.json"),
    ("web/viewer.html", b"<script>const D='" + base64.b64encode(gzip.compress(
        b"".join(hashlib.sha256(bytes([i])).digest() for i in range(256)))) + b"'", "base64 gzip"),
    ("web/fixtures/units.csv", b"GID_0,NAME_0,GID_1\nPAK,Pakistan,PAK.1_1\n", "GADM's column headers"),
    ("web/fixtures/where.json", b'{"from": "gadm41_PAK_3.json"}', "a GADM file name"),
    ("docs/units.md", " ".join(f"PAK.{i}.1_1" for i in range(30)).encode(), "30 distinct GADM-shaped ids"),
    ("docs/log.txt", " ".join(f"PK{40100 + i}" for i in range(30)).encode(), "30 distinct Pakistan p-codes"),
])
def test_a_restricted_file_under_another_name_is_caught(tmp_path, rel, data, says):
    root = _repo(tmp_path, {**BASE, rel: data})
    findings = P.build(root, "HEAD", tmp_path / "public")[2]
    assert len(findings) == 1 and findings[0].startswith(f"{rel}: ") and says in findings[0]


def test_a_git_folder_in_a_tree_is_a_finding(tmp_path):
    (tmp_path / "t" / ".git").mkdir(parents=True)
    assert P.check(tmp_path / "t", {}) == [".git: a git folder (the public tree carries no history)"]


@pytest.mark.skipif((REPO / "PUBLIC_TREE").is_file(), reason="a public tree: nothing to leave out")
def test_this_repository_s_public_tree_is_clean(tmp_path):
    n, left, findings = P.build(REPO, "HEAD", tmp_path / "public")
    assert findings == []
    assert left and all(x.startswith("tests/parity/pakistan/") for x in left)
    tracked = subprocess.run(["git", "-C", str(REPO), "ls-tree", "-r", "--name-only", "HEAD"], capture_output=True,
                             text=True, check=True).stdout.split()
    assert n == len(tracked) - len(left)
    # and the check, run on the private tree itself, finds the fixtures
    hashes = P.restricted_hashes(REPO, "HEAD")
    assert any(p.endswith("viewer_index.html") for p in hashes.values())
