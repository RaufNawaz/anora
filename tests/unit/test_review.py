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
        assert r["moved"] == 0 and "1 test by" in r["md"]          # the new test joined; the first p stays
        assert c.get("/api/review?git=--output=x").status_code == 422
        assert c.get("/api/review").status_code == 422


AB = [("Districts with more people have lower welfare, classical SE.", "welfare", "population", "-",
       {"se": "classical"})]


def test_after_a_three_person_merge_on_the_sample_each_moved_p_is_listed(tmp_path):
    """PLAN_1_0 REVIEW-AFTER-PULL: rn, sk and ab each log tests on a branch of the sample; rn merges sk's and ab's
    through the driver. The review since rn's commit gives verdicts and tests by person, sk's hidden test struck
    through, the sample test sk hid, and every adjusted p of rn's log the two merges moved, before and after."""
    from test_log_merge import RN, SK, _branch
    from test_log_merge import git as lab_git

    from anora import sample
    from anora.stats.run import bh
    root = tmp_path / "p"
    sample.build(root, say=lambda m: None)
    lab_git(root, "init", "-q", "-b", "main")
    assert cli.main(["log", "merge-driver", "--install", "--project", str(root)]) == 0
    lab_git(root, "add", "-A")
    lab_git(root, "commit", "-q", "-m", "the sample")
    for who, tests, hide in (("sk", SK, "sample-1"), ("ab", AB, None)):
        lab_git(root, "checkout", "-q", "-b", who, "main")
        _branch(root, who, tests, hide=hide)
        if who == "sk":
            from anora.api import Project
            from anora.author import fixed
            with fixed("sk"):
                Project(root).hide("sk-2")
            tsv = root / "matches" / "district_survey.tsv"
            rows = tsv.read_text(encoding="utf-8").split("\n")
            rows[1] = "\t".join(rows[1].split("\t")[:2] + ["", "", "rejected", "2026-12-26T00:00:00+00:00", "sk"])
            tsv.write_text("\n".join(rows), encoding="utf-8")        # sk leaves one district out
            lab_git(root, "commit", "-q", "-am", "sk's verdict")
    lab_git(root, "checkout", "-q", "main")
    _branch(root, "rn", RN)
    seen = lab_git(root, "rev-parse", "HEAD").stdout.strip()
    then = lg.read_log(root)
    for who in ("sk", "ab"):
        r = lab_git(root, "merge", "--no-edit", who, check=False)
        assert r.returncode == 0, r.stdout + r.stderr
    r = rv.review(root, ref=seen)
    assert r["chain"][0] and r["diverged"] is None
    people = r["people"]
    assert people["sk"] == {"tests": 2, "hidden": 2, "shown": 0, "verdicts": 1, "other": 0}
    assert people["ab"]["tests"] == 1 and people["lab"] == {"tests": 0, "hidden": 0, "shown": 0, "verdicts": 0,
                                                             "other": 2}            # the two merge lines, by git's user
    assert [(t["id"], t["hidden"]) for t in r["tests"]] == [("sk-1", False), ("sk-2", True), ("ab-1", False)]
    assert r["hidden_since"] == ["sample-1"]
    a, b = bh(then), bh(lg.read_log(root))
    assert (r["bh"]["before"], r["bh"]["after"]) == (a["m"], b["m"]) == (a["m"], a["m"] + 3)
    assert r["bh"]["joined"] == {"sk": 2, "ab": 1}
    moved = {k for k in a["adjusted"] if a["adjusted"][k] != b["adjusted"][k]}
    assert len(r["bh"]["moved"]) == len(moved) > 0
    md = rv.to_md(r)
    assert "| sk | 2 | 2 | 0 | 1 | 0 |" in md and "~~test #sk-2~~ hidden, by sk" in md and "~~test #sample-1~~ hidden since" in md
    assert "2 tests by sk joined the family" in md and "1 test by ab joined the family" in md
    assert "| lab | merge | 4 line(s) of another branch joined; BH family" in md
    for m in r["bh"]["moved"]:
        x, y = rv._p_pair(m["before"], m["after"])
        assert f"- {m['id']} ({m['term']}): {x} before, {y} after" in md


def test_a_log_begun_since_is_one_header_and_its_tests(built, tmp_path):
    r = tmp_path / "p"
    shutil.copytree(built, r)
    git(r, "init", "-q")
    git(r, "add", "-A")
    git(r, "commit", "-q", "-m", "no log yet")
    e = lg.run_and_log(r, project_context_for(r), sp.spec())
    out = rv.review(r, ref="HEAD")
    assert [t["id"] for t in out["tests"]] == [e["id"]] and out["people"][e["by"]]["tests"] == 1
    md = rv.to_md(out)
    assert "| log begun | anora-log v2 |" in md and "test #None" not in md


def test_after_a_fast_forward_to_a_merge_someone_else_made_nothing_reads_as_rewritten(tmp_path):
    """sk logs on a branch; rn merges it into main through the driver; sk fast-forwards to rn's merge. sk's old log
    is no longer a prefix (rn's lines come first), yet every line of it is held: the review lists rn's test and the
    merge line as added, not a rewrite."""
    from test_log_merge import add, text
    from test_log_merge import git as lab_git

    from anora.analysis import merge as mg
    root = tmp_path / "repo"
    root.mkdir()
    lab_git(root, "init", "-q", "-b", "main")
    add(root, "sample", 2)
    mg.install(root)
    lab_git(root, "add", "-A")
    lab_git(root, "commit", "-q", "-m", "base")
    lab_git(root, "checkout", "-q", "-b", "sk")
    add(root, "sk")
    lab_git(root, "commit", "-q", "-am", "sk")
    seen = lab_git(root, "rev-parse", "HEAD").stdout.strip()
    lab_git(root, "checkout", "-q", "main")
    add(root, "rn")
    lab_git(root, "commit", "-q", "-am", "rn")
    assert lab_git(root, "merge", "--no-edit", "sk", check=False).returncode == 0
    lab_git(root, "checkout", "-q", "sk")
    lab_git(root, "merge", "-q", "--ff-only", "main")
    assert not text(root).startswith(lab_git(root, "show", f"{seen}:analyses/log.jsonl").stdout)
    r = rv.review(root, ref=seen)
    assert r["chain"][0] and r["diverged"] is None
    assert [o.get("id") or o.get("event") for o in r["added"]] == ["rn-1", "merge"]
    assert [t["id"] for t in r["tests"]] == ["rn-1"] and r["people"]["rn"]["tests"] == 1
    md = rv.to_md(r)
    assert "The analysis log was rewritten" not in md and "- test #rn-1, by rn" in md


def test_an_r_using_co_author_sees_r_first(root):
    """PLAN_1_0 0.4 Review after a pull, "R first for an R-using co-author": nothing records a person's language, so the
    language of their own reruns and code runs in the log decides it. The reader whose reruns are mostly in R gets each
    moved test's rerun in R first, and the code views' order (GET /api/user's langs) with R first; anyone else Stata,
    R, Python, as before."""
    from fastapi.testclient import TestClient
    from test_server_analysis import BASE

    from anora.author import fixed
    from anora.server.app import create_app
    first = lg.read_log(root)[0]["id"]
    with fixed("ab"):
        for lang in ("r", "r", "stata"):                  # what jobs.run_local appends after a rerun
            lg.append_event(root, {"event": "rerun", "of": first, "lang": lang, "version": None, "ok": True,
                                   "worst": 0.0})
        lg.run_and_log(root, project_context_for(root), sp.spec(x=[{"key": "population", "tf": "none", "sign": "+"}],
                                                                c=[]))          # a larger p: the first one's moves
    raw = lg._raw(root / lg.LOG)
    assert rv.code_langs(raw, "ab") == ["r", "stata", "python"]
    assert rv.code_langs(raw, "zz") == ["stata", "r", "python"]
    assert rv.code_langs(raw + [{"type": "event", "event": "code-run", "language": "stata", "by": "ab"}] * 2,
                         "ab") == ["stata", "r", "python"]               # a tie is not "mostly R"
    for who, order in (("ab", ["r", "stata", "python"]), ("zz", ["stata", "r", "python"])):
        with fixed(who):
            out = rv.review(root, ref="HEAD")
        assert out["langs"] == order
        assert [m for m in out["bh"]["moved"] if m["id"] == first]          # its adjusted p moved
        line = next(x for x in rv.to_md(out).splitlines() if x.startswith(f"- {first} "))
        names = {"stata": "Stata", "r": "R", "python": "Python"}
        assert line.endswith(f"rerun it: `anora run {first} --lang {order[0]}` ({names[order[0]]}), "
                             f"or {order[1]}, {order[2]}"), line
        with fixed(who), TestClient(create_app(root, web_dist=root / "nothing"), base_url=BASE) as c:
            assert c.get("/api/user").json()["langs"] == order
            assert c.get("/api/review?git=HEAD").json()["langs"] == order
