"""Referee mode (anora.export.verify, `anora verify`) on the package of test_export's made-up project: a clean
package passes as a folder and as a zip; a changed file, an edited estimate in a script, an edited log line, a
plan that is not the sealed one, and a zip that reaches outside its folder each FAIL. Python only: Stata and R
are run by the parity tests."""
from __future__ import annotations

import re
import shutil
import zipfile

import pytest
import synthetic_project as sp
from test_export import make

from anora import cli
from anora.analysis import prereg as pr
from anora.analysis.context import project_context_for
from anora.export import build_package
from anora.export import verify as vf

PY = ("python",)


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    root = make(tmp_path_factory.mktemp("verify") / "p", redistributable=False)
    ctx = project_context_for(root)
    pr.add_test(root, ctx, sp.spec(se="classical", statement="planned"))
    pr.seal(root, ctx)
    out = build_package(root, root.parent / "pkg", make_zip=True)
    return root, out


@pytest.fixture
def pkg(built, tmp_path):
    out = tmp_path / "pkg"
    shutil.copytree(built[1], out)
    return out


def results(res: dict) -> dict[str, str]:
    return {r["check"]: r["result"] for r in res["rows"]}


def test_a_clean_package_passes(built):
    res = vf.verify(built[1], PY)
    got = results(res)
    assert res["ok"], res["rows"]
    assert got["files"] == "PASS" and got["chain"] == "PASS" and got["plan"] == "PASS" and got["readme"] in ("PASS", "WARN")
    runs = [r for r in res["rows"] if r["check"].startswith("run python")]
    assert len(runs) == 2 and all(r["result"] == "PASS" for r in runs)          # the failed test has no script
    assert any(r["check"] == "sources" and "gadm41_XXX" in r["detail"] for r in res["rows"])
    md = vf.to_md(res)
    assert "Nothing failed." in md and "| files | PASS |" in md


def test_the_zip_passes_too(built):
    assert vf.verify(built[1].with_name("pkg.zip"), PY)["ok"]


def test_manifest_is_sha256sum_format(built):
    lines = (built[1] / vf.MANIFEST).read_text(encoding="utf-8").splitlines()
    assert lines and all(re.fullmatch(r"[0-9a-f]{64}  \S.*", x) for x in lines)
    assert not any(x.endswith(vf.MANIFEST) for x in lines)


def test_a_changed_file_fails(pkg):
    f = pkg / "data" / "codebook.csv"
    f.write_text(f.read_text(encoding="utf-8") + "extra,row\n", encoding="utf-8")
    (pkg / "extra.txt").write_text("x", encoding="utf-8")
    res = vf.verify(pkg, ())
    row = next(r for r in res["rows"] if r["check"] == "files")
    assert not res["ok"] and "data/codebook.csv: changed" in row["detail"] and "extra.txt: not in" in row["detail"]


def test_an_edited_script_fails_its_run(pkg):
    script = min((pkg / "code" / "python").glob("test_*.py"))
    text = script.read_text(encoding="utf-8")
    edited = re.sub(r"(\('D00', '[^']*', )(-?\d+\.\d+)", lambda m: m.group(1) + str(float(m.group(2)) + 1), text, count=1)
    assert edited != text
    script.write_text(edited, encoding="utf-8")
    vf.write_manifest(pkg)                                   # a careful forger: only the run can tell
    res = vf.verify(pkg, PY)
    fails = [r for r in res["rows"] if r["result"] == "FAIL"]
    assert not res["ok"] and [r["check"] for r in fails] == [f"run python #{script.stem[5:]}"]


def test_an_edited_log_line_breaks_the_chain(pkg):
    log = pkg / "results" / "log.jsonl"
    lines = log.read_text(encoding="utf-8").split("\n")
    lines[2] = lines[2].replace('"n":', '"n": ', 1)       # lines[1] is "opened-by"
    log.write_text("\n".join(lines), encoding="utf-8")
    vf.write_manifest(pkg)
    assert results(vf.verify(pkg, ()))["chain"] == "FAIL"


def test_a_plan_that_is_not_the_sealed_one_fails(pkg):
    p = pkg / "results" / "plan.toml"
    p.write_text(p.read_text(encoding="utf-8").replace('"planned"', '"changed"'), encoding="utf-8")
    vf.write_manifest(pkg)
    assert results(vf.verify(pkg, ()))["plan"] == "FAIL"


def test_a_zip_that_reaches_outside_is_refused(tmp_path):
    zp = tmp_path / "bad.zip"
    with zipfile.ZipFile(zp, "w") as z:
        z.writestr("../evil.txt", "x")
    with pytest.raises(vf.VerifyError, match="outside"):
        vf.verify(zp, ())
    assert not (tmp_path.parent / "evil.txt").exists()


def test_cli(built, tmp_path, capsys):
    out = tmp_path / "report.md"
    assert cli.main(["verify", str(built[1]), "--lang", "python", "--out", str(out)]) == 0
    assert "Nothing failed." in capsys.readouterr().out and out.read_text(encoding="utf-8").startswith("# Verification")
    assert cli.main(["verify", str(tmp_path / "nowhere")]) != 0


def test_a_zip_too_large_unpacked_is_refused(tmp_path, monkeypatch):
    zp = tmp_path / "big.zip"
    with zipfile.ZipFile(zp, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("pkg/README.md", "x" * 10_000)                 # compresses to almost nothing
    monkeypatch.setattr(vf, "MAX_UNZIPPED", 5_000)
    with pytest.raises(vf.VerifyError, match="would unpack to"):
        vf.verify(zp, PY)
