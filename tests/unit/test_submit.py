"""Ready to submit (anora.export.submit, POST /api/export/submit; PLAN_1_0 0.4): on the sample, the package is built,
its own verify_package.py and anora verify pass on a copy in a clean folder, and the referee's view is written beside
the zip, the same twice. Where the boundaries may not be redistributed (a GADM project), no boundary file is in the
package and the view says why."""
from __future__ import annotations

import io
import shutil
import zipfile

import pytest
from fastapi.testclient import TestClient
from test_export import make

from anora import sample
from anora.export import submit as sb
from anora.paper import labels
from anora.server.app import create_app

BASE = "http://127.0.0.1:8750"


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    folder = tmp_path_factory.mktemp("submit") / "sample"
    sample.build(folder, say=lambda m: None)
    return folder


def by(checks: list[dict], who: str) -> dict[str, str]:
    return {c["check"]: c["result"] for c in checks if c["by"] == who}


def test_ready_to_submit_on_the_sample(built, tmp_path):
    pytest.importorskip("statsmodels")
    root = tmp_path / "sample"
    shutil.copytree(built, root)
    labels.write(root, {"labels": {"constant": "Intercept"}, "order": [], "omit": []})   # the composer's file goes too
    with TestClient(create_app(root, web_dist=tmp_path), base_url=BASE) as c:
        assert c.post("/api/export/submit").status_code == 403          # the write guard, as every write
        r = c.post("/api/export/submit", headers={"X-Anora": "1"})
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["ok"], body["checks"]
        vp = by(body["checks"], "verify_package.py")
        assert vp == {"manifest": "PASS", "chain": "PASS", "python": "PASS"}
        av = by(body["checks"], "anora verify")
        assert av["files"] == "PASS" and av["chain"] == "PASS" and av["plan"] == "PASS" and av["run python"] == "PASS"
        for lang in ("r", "stata"):                                     # found or not, each language is named
            assert av[f"run {lang}"] in ("PASS", "SKIP")
        assert not any("seconds" in c["detail"] or " s" == c["detail"][-2:] for c in body["checks"])
        exports = root / "build" / "exports"
        assert (exports / f"{body['name']}.zip").is_file()
        report = (exports / f"{body['name']}{sb.REPORT}").read_text(encoding="utf-8")
        assert report == body["report"]
        assert "## What a referee reads with care" in report and "no AI writes it" in report
        assert any(x.startswith("Test #sample-") for x in body["care"])         # the plate's Next checks
        assert "Not in the package: source file" in report
        assert str(root) not in report and body["name"] not in report
        z = c.get(body["download"])
        assert z.status_code == 200
        names = zipfile.ZipFile(io.BytesIO(z.content)).namelist()
        assert f"{body['name']}/verify_package.py" in names and f"{body['name']}/paper/labels.toml" in names
        got = c.get(body["report_download"])
        assert got.status_code == 200 and got.text == report
        assert c.get("/api/export/..%2Fx.referee.md").status_code == 404
        # the same project gives the same view
        import time
        time.sleep(1.1)                       # a new export name (to the second)
        again = c.post("/api/export/submit", headers={"X-Anora": "1"}).json()
        assert again["name"] != body["name"] and again["report"] == report


def test_a_project_whose_boundaries_may_not_travel(tmp_path):
    pytest.importorskip("statsmodels")
    root = make(tmp_path / "p", redistributable=False)
    res = sb.ready(root, tmp_path / "exports", "20270101T000000Z", langs=("python",))
    out = tmp_path / "exports" / "20270101T000000Z"
    names = zipfile.ZipFile(tmp_path / "exports" / "20270101T000000Z.zip").namelist()
    assert not (out / "data" / "boundaries.gpkg").exists()
    assert not any("gadm" in n.lower() for n in names), names
    assert any(x.startswith("Not in the package: boundary geometry") and "licence" in x for x in res["care"])
    assert "No plan was sealed: every test in the log is exploratory." in res["care"]
    assert res["ok"], res["checks"]
