"""Verify a package on the start screen (docs/SPEC_LAUNCHER.md, PLAN_1_0 VERIFY-ON-START): a replication package's
folder or .zip checked by Anora's own stdlib verify_package.py (the rule `python verify_package.py` and `anora verify`
apply), each check's PASS, FAIL or SKIP and its reason, as the script prints them; nothing opened, nothing written in
the package, the project or the recent list."""
from __future__ import annotations

import hashlib
import re
import shutil
import subprocess
import sys
import time
import zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from anora import sample
from anora.export import verify_package as vp
from anora.server import launcher, package_check

W = {"X-Anora": "1"}
ROW = re.compile(r"^(PASS|FAIL|SKIP)  (\S+)  (.*)$")


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    folder = tmp_path_factory.mktemp("verify-start") / "sample"
    sample.build(folder, say=lambda m: None)
    return folder


@pytest.fixture
def pkg(built, tmp_path):
    out = tmp_path / "package"
    shutil.copytree(built / sample.study.PACKAGE, out)
    return out


@pytest.fixture
def opened():
    return []


@pytest.fixture
def client(tmp_path, opened):
    dist = tmp_path / "dist"
    dist.mkdir()
    (dist / "index.html").write_text("<!doctype html><html><head></head><body></body></html>", encoding="utf-8")
    app = launcher.create_launcher(dist, opener=lambda f: opened.append(f) or "/p/x/")
    with TestClient(app, base_url="http://127.0.0.1:8750") as c:
        yield c


def wait(client: TestClient, job: str, timeout: float = 600) -> dict:
    t = time.time()
    while time.time() - t < timeout:
        st = client.get(f"/api/start/jobs/{job}").json()
        if st["state"] in ("done", "failed", "cancelled"):
            return st
        time.sleep(0.1)
    raise AssertionError(f"job {job} still {st['state']}")


def verify(client: TestClient, path) -> dict:
    r = client.post("/api/start/verify", json={"path": str(path)}, headers=W)
    assert r.status_code == 200, r.text
    return wait(client, r.json()["job"])


def tree(folder: Path) -> dict:
    """Every file under the folder and its SHA-256."""
    return {p.relative_to(folder).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(folder.rglob("*")) if p.is_file()}


def script_rows(path: Path) -> list[dict]:
    """The rows Anora's verify_package.py prints for the package, run as a referee runs it."""
    p = subprocess.run([sys.executable, "-I", "-B", vp.__file__, str(path)], capture_output=True, text=True,
                       encoding="utf-8", timeout=600, check=False, cwd=path.parent)
    return [{"result": m.group(1), "check": m.group(2), "detail": m.group(3)}
            for m in map(ROW.match, p.stdout.splitlines()) if m]


def test_the_sample_package_passes_as_the_script_says(client, pkg, built, opened):
    before, recent = tree(pkg), client.get("/api/start").json()["recent"]
    project = tree(built)
    st = verify(client, pkg)
    assert st["state"] == "done", st
    res = st["result"]
    assert [r["check"] for r in res["rows"]] == ["manifest", "chain", "python"]
    assert {r["check"]: r["result"] for r in res["rows"]} == {"manifest": "PASS", "chain": "PASS", "python": "PASS"}
    assert res["rows"] == script_rows(pkg)          # the same checks, results and reasons as the script prints
    assert res["code"] == 0 and res["summary"] == ["Nothing failed."]
    assert res["package"] == str(pkg.resolve())
    # Nothing opened, nothing written: the package, the project it came from, the recent list.
    assert tree(pkg) == before and tree(built) == project
    assert opened == [] and client.get("/api/start").json()["recent"] == recent


def test_the_zip_passes_and_is_not_unpacked_beside_it(client, pkg, tmp_path):
    zp = tmp_path / "zips" / "package.zip"
    zp.parent.mkdir()
    with zipfile.ZipFile(zp, "w") as z:
        for f in sorted(pkg.rglob("*")):
            if f.is_file():
                z.write(f, Path("package") / f.relative_to(pkg))
    st = verify(client, zp)
    assert st["state"] == "done", st
    assert [r["result"] for r in st["result"]["rows"]] == ["PASS", "PASS", "PASS"]
    assert sorted(p.name for p in zp.parent.iterdir()) == ["package.zip"]


def test_a_changed_byte_fails_the_manifest_naming_the_file(client, pkg):
    f = pkg / "README.md"
    b = bytearray(f.read_bytes())
    b[10] ^= 1
    f.write_bytes(bytes(b))
    st = verify(client, pkg)
    assert st["state"] == "done", st
    res = st["result"]
    manifest = res["rows"][0]
    assert manifest["check"] == "manifest" and manifest["result"] == "FAIL"
    assert manifest["detail"].startswith("README.md: changed (SHA-256 now ")
    assert res["code"] == 1 and res["summary"][0] == "Something failed: manifest."
    assert res["rows"] == script_rows(pkg)


def test_anoras_own_script_is_run_not_the_packages(client, pkg):
    """A package whose verify_package.py says everything passes: the manifest names it as changed."""
    (pkg / "verify_package.py").write_text("print('PASS  manifest  all fine')\n", encoding="utf-8")
    res = verify(client, pkg)["result"]
    assert res["rows"][0]["result"] == "FAIL" and "verify_package.py: changed" in res["rows"][0]["detail"]


def test_refusals(client, tmp_path):
    def refused(body):
        r = client.post("/api/start/verify", json=body, headers=W)
        assert r.status_code == 422, r.text
        return r.json()["detail"]

    assert refused({}) == "Give the package's folder or its .zip."
    assert refused({"path": "  "}) == "Give the package's folder or its .zip."
    assert refused({"path": str(tmp_path / "nowhere")}).endswith("nowhere: there is no such folder or file.")
    (tmp_path / "notes.txt").write_text("hello", encoding="utf-8")
    assert refused({"path": str(tmp_path / "notes.txt")}).endswith("notes.txt is neither a folder nor a .zip.")
    # A folder that is not a package: the script's own sentence.
    (tmp_path / "empty").mkdir()
    st = verify(client, tmp_path / "empty")
    assert st["state"] == "failed" and "does not look like a replication package" in st["error"]


def test_cancel_stops_the_script(client, tmp_path, monkeypatch):
    slow = tmp_path / "slow.py"
    slow.write_text("import time\ntime.sleep(60)\n", encoding="utf-8")
    monkeypatch.setattr(package_check, "SCRIPT", slow)
    (tmp_path / "p").mkdir()
    job = client.post("/api/start/verify", json={"path": str(tmp_path / "p")}, headers=W).json()["job"]
    t = time.time()
    while client.get(f"/api/start/jobs/{job}").json()["state"] != "running":
        time.sleep(0.05)
    client.post(f"/api/start/jobs/{job}/cancel", headers=W)
    assert wait(client, job, timeout=20)["state"] == "cancelled" and time.time() - t < 20
