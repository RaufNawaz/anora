"""The co-author review sheet (anora.analysis.review, `anora review`) in a throwaway git repository: lines and
verdicts added since a commit or a log line, by author; a rewritten log line is found and named."""
from __future__ import annotations

import shutil
import subprocess

import pytest
import synthetic_project as sp
from test_server_analysis import make

from anora import cli
from anora.analysis import log as lg
from anora.analysis import review as rv
from anora.analysis.context import project_context_for

HEAD = "source_key\tsource_parent\tunit_id\tunit_name\thow\tdecided\tby\n"


def git(root, *args):
    subprocess.run(["git", "-c", "user.name=Ann Author", "-c", "user.email=ann@example.org", *args], cwd=root,
                   check=True, capture_output=True)


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    return make(tmp_path_factory.mktemp("review"))


@pytest.fixture
def root(built, tmp_path):
    r = tmp_path / "p"
    shutil.copytree(built, r)
    lg.run_and_log(r, project_context_for(r), sp.spec())
    (r / "matches").mkdir(exist_ok=True)
    (r / "matches" / "welfare.tsv").write_text(HEAD + "D00\t\tD00\tDistrict 00\texact_code\t\tann\n", encoding="utf-8")
    git(r, "init", "-q")
    git(r, "add", "-A")
    git(r, "commit", "-q", "-m", "seen")
    return r


def test_what_was_added_since_a_commit(root):
    e = lg.run_and_log(root, project_context_for(root), sp.spec(se="classical"))
    lg.set_hidden(root, e["id"])
    (root / "matches" / "welfare.tsv").write_text(
        HEAD + "D00\t\tD01\tDistrict 01\tconfirmed\t2026-12-03T00:00:00+00:00\tbob\nX9\t\t\t\trejected\t2026-12-03\tbob\n",
        encoding="utf-8")
    r = rv.review(root, ref="HEAD")
    assert r["diverged"] is None and r["chain"][0]
    assert [o.get("type") for o in r["added"]] == ["test", "event"]
    assert [(v["source_key"], (v["now"] or {}).get("unit_id")) for v in r["verdicts"]] == [("D00", "D01"), ("X9", "")]
    md = rv.to_md(r)
    assert f"test #{e['id']}" in md and f"hid #{e['id']}" in md and "| welfare | D00 | D00 | D01 | bob |" in md
    assert "bob" in r["authors"]


def test_since_a_log_line(root):
    first = lg._raw(root / lg.LOG)[-1]["hash"]
    e = lg.run_and_log(root, project_context_for(root), sp.spec(c=[]))
    r = rv.review(root, since=first)
    assert [o.get("id") for o in r["added"]] == [e["id"]]
    with pytest.raises(rv.ReviewError, match="no line"):
        rv.review(root, since="0" * 64)


def test_a_rewritten_line_is_named(root, capsys):
    path = root / lg.LOG
    lines = path.read_text(encoding="utf-8").split("\n")
    lines[2] = lines[2].replace('"statement":"test"', '"statement":"rewritten"', 1)
    path.write_text("\n".join(lines), encoding="utf-8")
    r = rv.review(root, ref="HEAD")
    assert r["diverged"] == 3 and r["added"] == [] and not r["chain"][0]      # line 2 is "opened-by"
    assert "The analysis log was rewritten" in rv.to_md(r)
    assert cli.main(["review", "--git", "HEAD", "--project", str(root)]) == 1


def test_cli(root, tmp_path, capsys):
    lg.run_and_log(root, project_context_for(root), sp.spec(c=[]))
    out = tmp_path / "review.md"
    assert cli.main(["review", "--git", "HEAD", "--out", str(out), "--project", str(root)]) == 0
    assert "1 log line(s) and 0 verdict(s) since git HEAD." in capsys.readouterr().out
    assert out.read_text(encoding="utf-8").startswith("# Review since git HEAD")
    assert cli.main(["review", "--git", "nonsense-ref", "--project", str(root)]) == 2


def test_a_ref_that_is_an_option_is_refused(root):
    for bad in ("--output=x", "-p", "HEAD..main", ""):
        with pytest.raises(rv.ReviewError):
            rv.old_from_git(root, bad)


def test_the_server_route(root, tmp_path):
    from fastapi.testclient import TestClient
    from test_server_analysis import BASE

    from anora.server.app import create_app
    lg.run_and_log(root, project_context_for(root), sp.spec(se="classical"))
    with TestClient(create_app(root, web_dist=tmp_path), base_url=BASE) as c:
        r = c.get("/api/review?git=HEAD").json()
        assert r["added"] == 1 and r["chain_ok"] and r["diverged"] is None and "# Review since git HEAD" in r["md"]
        assert c.get("/api/review?git=--output=x").status_code == 422
        assert c.get("/api/review").status_code == 422
