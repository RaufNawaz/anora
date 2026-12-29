"""Opening a check is recorded (decision 7, docs/VISION_1_0.md; Rauf, 27 December 2026: as called; anora.analysis.
checkview): a "check-viewed" event with the check's name, the test, its parameters and the result's SHA-256, written
once per opening of a given result in a server session, never a statistic and never in the Benjamini-Hochberg family.
The writer and its dedupe, the route that writes it, the verifier (an old log verifies as it did, the new kind
verifies), merge, Review's count under "checks opened", Tries and the class curve unchanged, the package README and the
appendix naming it."""
from __future__ import annotations

import hashlib
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from test_log_merge import add, hashes, merged, text
from test_server_analysis import BASE, make, run

from anora import course as cs
from anora.analysis import checkview as cv
from anora.analysis import log as lg
from anora.analysis import review as rv
from anora.analysis.verify_log import check, verify
from anora.author import fixed
from anora.server import token as launch
from anora.server.app import create_app
from anora.stats.run import bh

OLD = Path(__file__).parent / "log_before_check_viewed.jsonl"
REAL_HOLDS = launch.Session.holds       # taken before tests/conftest.py's fixture opens every server to the tests
# The fixture's chain as verify_log reported it before check-viewed existed (generated at e157304).
OLD_INTACT = "intact: 7 lines, last hash 5359ac76afd624ca19d925f7e163954297e39721c5fb5264d2180d09f0e0c069"


def views(folder) -> list[dict]:
    return lg.events(folder, cv.KIND)


@pytest.fixture
def old(tmp_path):
    """A project folder holding the old fixture log (tests, a hide, a code-run; no check-viewed line)."""
    (tmp_path / "analyses").mkdir()
    shutil.copyfile(OLD, tmp_path / lg.LOG)
    return tmp_path


# ---- the writer and its dedupe ----------------------------------------------------------------------------------

def test_the_sha256_is_of_the_canonical_result():
    r = {"b": [1.5, float("nan")], "a": "x"}
    body = json.dumps({"a": "x", "b": [1.5, "NaN"]}, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    assert cv.result_sha256(r) == hashlib.sha256(body.encode("utf-8")).hexdigest()
    assert cv.result_sha256({"a": "x", "b": [1.5, float("nan")]}) == cv.result_sha256(dict(reversed(list(r.items()))))


def test_an_opened_check_is_one_event_line_with_name_test_parameters_and_hash(old):
    with fixed("sample"):
        ev = cv.Viewed(old).opened("sample-1", "quantile", {"q": 0.5}, {"id": "sample-1", "b": 0.25})
    assert ev is not None and ev["type"] == "event" and ev["event"] == "check-viewed"
    assert (ev["of"], ev["check"], ev["params"]) == ("sample-1", "quantile", {"q": 0.5})
    assert ev["sha256"] == cv.result_sha256({"id": "sample-1", "b": 0.25}) and ev["by"] == "sample" and ev["ts"]
    # no statistic: only the hash of what was shown, never a value of it
    assert set(ev) == {"type", "event", "of", "check", "params", "sha256", "ts", "by", "prev", "hash"}
    assert views(old) == [ev]


def test_reopening_the_same_result_in_a_session_writes_no_second_line(old):
    v = cv.Viewed(old)
    res = {"id": "sample-1", "b": 0.25}
    assert v.opened("sample-1", "quantile", {"q": 0.5}, res) is not None
    assert v.opened("sample-1", "quantile", {"q": 0.5}, dict(res)) is None
    assert len(views(old)) == 1
    # another parameter, another test, another check or another result is another opening
    assert v.opened("sample-1", "quantile", {"q": 0.25}, res) is not None
    assert v.opened("sample-3", "quantile", {"q": 0.5}, res) is not None
    assert v.opened("sample-1", "huber", {}, res) is not None
    assert v.opened("sample-1", "quantile", {"q": 0.5}, {**res, "b": 0.3}) is not None
    assert len(views(old)) == 5
    # a new session (a server started again) records the same result again, once
    assert cv.Viewed(old).opened("sample-1", "quantile", {"q": 0.5}, res) is not None
    assert len(views(old)) == 6


def test_nothing_is_written_to_a_v1_log_or_a_read_only_project(built, tmp_path):
    (tmp_path / "analyses").mkdir()
    v1 = json.dumps({"id": 1, "ts": "2026-11-01T00:00:00.000Z", "terms": []}) + "\n"
    (tmp_path / lg.LOG).write_text(v1, encoding="utf-8")
    assert cv.Viewed(tmp_path).opened(1, "huber", {}, {"id": 1}) is None
    assert (tmp_path / lg.LOG).read_text(encoding="utf-8") == v1          # opening a check never upgrades a v1 log
    ro = tmp_path / "ro"
    shutil.copytree(built, ro)
    (ro / "analyses").mkdir(exist_ok=True)
    shutil.copyfile(OLD, ro / lg.LOG)
    toml = ro / "anora.toml"
    toml.write_text(re.sub(r"(?m)^format_version = \d+$", "format_version = 99", toml.read_text(encoding="utf-8")),
                    encoding="utf-8")
    assert "format_version = 99" in toml.read_text(encoding="utf-8")
    before = (ro / lg.LOG).read_bytes()
    assert cv.Viewed(ro).opened("sample-1", "huber", {}, {"id": "sample-1"}) is None
    assert (ro / lg.LOG).read_bytes() == before


# ---- p-values, BH, Tries and the class curve do not see it ------------------------------------------------------

def test_bh_tries_and_the_read_log_are_unchanged(old):
    before_log, before_bh = lg.read_log(old), bh(lg.read_log(old))
    before_tries = cs.tries(lg.read_log(old), "y")
    v = cv.Viewed(old)
    for q in (0.25, 0.5, 0.75):
        v.opened("sample-1", "quantile", {"q": q}, {"q": q})
    v.opened("sample-2", "huber", {}, {"x": 1})
    assert len(views(old)) == 4
    assert lg.read_log(old) == before_log and bh(lg.read_log(old)) == before_bh
    assert cs.tries(lg.read_log(old), "y") == before_tries == {**before_tries, "tries": 3, "hidden": 1}
    # the class curve's specifications are the lab's tests, read from the same read_log
    assert cs._lab_tests(lg.read_log(old), "y") == cs._lab_tests(before_log, "y")


# ---- the verifier -----------------------------------------------------------------------------------------------

def test_an_old_log_with_no_such_line_verifies_exactly_as_before(old):
    ok, out = verify(old / lg.LOG)
    assert ok and out[0] == OLD_INTACT
    assert lg.read_log(old) == lg.read_log_file(OLD)


def test_the_verifier_and_the_package_checker_accept_the_new_kind(old, tmp_path):
    cv.Viewed(old).opened("sample-1", "huber", {}, {"id": "sample-1"})
    lines = text(old).split("\n")
    ok, out = check(lines)
    assert ok and out[0].startswith("intact: 8 lines")
    # the copy a replication package carries (results/verify_log.py) is the same file, standard library only
    from anora.analysis import verify_log
    r = subprocess.run([sys.executable, "-I", verify_log.__file__, str(old / lg.LOG)], capture_output=True, text=True,
                       check=False)
    assert r.returncode == 0, r.stdout + r.stderr
    # an edited check-viewed line breaks the chain like any other line
    edited = [x.replace('"check":"huber"', '"check":"logit"') for x in lines]
    assert not check(edited)[0]


# ---- merge ------------------------------------------------------------------------------------------------------

def test_merge_keeps_both_sides_check_lines_and_aliases_their_test(tmp_path):
    base = tmp_path / "base"
    add(base, "sample", 1)
    ours, theirs = tmp_path / "ours", tmp_path / "theirs"
    shutil.copytree(base, ours)
    shutil.copytree(base, theirs)
    add(ours, "rn")
    (rn_theirs,) = add(theirs, "rn")                                   # the same id on both sides: theirs takes an alias
    with fixed("rn"):
        cv.Viewed(ours).opened("rn-1", "huber", {}, {"side": "ours"})
        theirs_ev = cv.Viewed(theirs).opened(rn_theirs, "huber", {}, {"side": "theirs"})
    out, line = merged(base, ours, theirs)
    assert line is not None and check(out.split("\n"))[0]
    raw = [json.loads(x) for x in out.split("\n") if x.strip()]
    got = [o for o in raw if o.get("event") == cv.KIND]
    assert len(got) == 2 and theirs_ev["hash"] in hashes(out)
    # theirs' rn-1 reads as rn-2 after the merge, and so does the check opened on it
    assert line["aliases"][theirs_ev["hash"]] == "rn-2"
    assert cv.counts(raw) == {"rn": 2}
    # the BH family is the tests' alone
    assert line["bh"]["merged"] == bh(lg.read_lines(raw))["m"]


# ---- Review -----------------------------------------------------------------------------------------------------

def test_review_counts_checks_apart_from_tests(old):
    seen = old / "seen.jsonl"
    shutil.copyfile(old / lg.LOG, seen)
    since = hashes(text(old))[-1]
    with fixed("rn"):
        lg.append(old, {"id": "rn-1", "ts": "2026-12-27T00:00:00.000Z", "terms": [], "statement": "rn's test"})
        v = cv.Viewed(old)
        v.opened("rn-1", "huber", {}, {"a": 1})
        v.opened("rn-1", "quantile", {"q": 0.5}, {"a": 2})
        v.opened("rn-1", "quantile", {"q": 0.5}, {"a": 2})       # the same result again: no line
    r = rv.review(old, since=since)
    row = r["people"]["rn"]
    assert row["tests"] == 1 and row["checks"] == 2 and row["other"] == 0
    assert [t["id"] for t in r["tests"]] == ["rn-1"]
    md = rv.to_md(r)
    assert "| person | new tests | hid | showed | match verdicts | other lines | checks opened |" in md
    assert "| rn | 1 | 0 | 0 | 0 | 0 | 2 |" in md
    assert "| opened check huber of #rn-1 |" in md and "q=0.5" in md


# ---- the route --------------------------------------------------------------------------------------------------

@pytest.fixture(scope="module")
def built(tmp_path_factory):
    return make(tmp_path_factory.mktemp("cv"))


@pytest.fixture
def client(built, tmp_path):
    root = tmp_path / "p"
    shutil.copytree(built, root)
    with TestClient(create_app(root, web_dist=tmp_path), base_url=BASE) as c:
        yield root, c


def test_opening_a_check_in_the_app_writes_one_line_per_result(client):
    root, c = client
    i = run(c)
    before_bh = c.get("/api/analyses").json()
    r = c.get(f"/api/analyses/{i}/quantile?q=0.5")
    assert r.status_code == 200, r.text
    got = views(root)
    assert len(got) == 1 and (got[0]["of"], got[0]["check"], got[0]["params"]) == (i, "quantile", {"q": 0.5})
    assert got[0]["sha256"] == cv.result_sha256(r.json())
    assert c.get(f"/api/analyses/{i}/quantile?q=0.5").json() == r.json() and len(views(root)) == 1
    assert c.get(f"/api/analyses/{i}/quantile?q=0.25").status_code == 200 and len(views(root)) == 2
    assert c.get(f"/api/analyses/{i}/huber").status_code == 200 and len(views(root)) == 3
    # a refused check is not an opening
    assert c.get(f"/api/analyses/{i}/quantile?q=0.99").status_code == 422 and len(views(root)) == 3
    assert c.get(f"/api/analyses/{i}/negbin").status_code == 409 and len(views(root)) == 3
    # the test list, its BH-adjusted p and the family are as they were; the chain still verifies
    after = c.get("/api/analyses").json()
    assert {k: after[k] for k in ("m", "runs", "hidden", "n")} == {k: before_bh[k] for k in ("m", "runs", "hidden", "n")}
    assert [e["bh"] for e in after["entries"]] == [e["bh"] for e in before_bh["entries"]]
    assert verify(root / lg.LOG)[0]
    # the plate (receipt facts and Next checks) is not a check: reading it writes nothing
    c.get(f"/api/analyses/{i}/plate")
    assert len(views(root)) == 3


def test_a_check_opened_without_this_launchs_key_or_from_another_page_is_served_but_not_recorded(built, tmp_path,
                                                                                                monkeypatch):
    """A GET passes the write guard untouched, so the route records only a request that would pass it as a write: this
    launch's cookie, an Origin (when sent) that is the server's own, a Sec-Fetch-Site (when sent) of same-origin. A
    browser with no key, another program or OS user, and another site's page are served the check and write nothing."""
    root = tmp_path / "p"
    shutil.copytree(built, root)
    session = launch.Session()
    with TestClient(create_app(root, web_dist=tmp_path, session=session), base_url=BASE) as c:
        i = run(c)
        monkeypatch.setattr(launch.Session, "holds", REAL_HOLDS)
        key = {"Cookie": f"{launch.cookie_name(8750)}={session.secret}"}
        assert c.post(f"/api/analyses/{i}/hide", headers={"X-Anora": "1", "Origin": "http://evil.example"}).status_code == 403
        for q, h in ((0.1, {}), (0.2, {"Origin": "http://evil.example"}), (0.3, {**key, "Origin": "http://evil.example"}),
                     (0.4, {**key, "Sec-Fetch-Site": "cross-site"}), (0.6, {**key, "Sec-Fetch-Site": "same-site"}),
                     (0.7, {"Cookie": f"{launch.cookie_name(8750)}=not-the-secret"})):
            r = c.get(f"/api/analyses/{i}/quantile?q={q}", headers=h)
            assert r.status_code == 200, (q, r.text)
        assert views(root) == []
        # this launch's page: the cookie, its own Origin or none, Sec-Fetch-Site same-origin or none
        assert c.get(f"/api/analyses/{i}/quantile?q=0.5", headers=key).status_code == 200
        assert c.get(f"/api/analyses/{i}/quantile?q=0.25", headers={**key, "Origin": "http://127.0.0.1:8750",
                                                                    "Sec-Fetch-Site": "same-origin"}).status_code == 200
        assert [v["params"] for v in views(root)] == [{"q": 0.5}, {"q": 0.25}]


def test_a_project_mounted_again_in_the_same_launch_does_not_write_the_same_result_twice(built, tmp_path):
    """`anora start` builds a new app each time a project is mounted after another (launcher.ProjectMount.open) with the
    launch's one Session: what that launch has recorded is kept across the remount; a new launch records again."""
    root = tmp_path / "p"
    shutil.copytree(built, root)
    session = launch.Session()
    with TestClient(create_app(root, web_dist=tmp_path, session=session), base_url=BASE) as c:
        i = run(c)
        assert c.get(f"/api/analyses/{i}/huber").status_code == 200 and len(views(root)) == 1
    with TestClient(create_app(root.parent / "p", web_dist=tmp_path, session=session), base_url=BASE) as c:
        assert c.get(f"/api/analyses/{i}/huber").status_code == 200 and len(views(root)) == 1
    with TestClient(create_app(root, web_dist=tmp_path, session=launch.Session()), base_url=BASE) as c:
        assert c.get(f"/api/analyses/{i}/huber").status_code == 200 and len(views(root)) == 2


# ---- what Anora says it records ---------------------------------------------------------------------------------

def test_the_package_readme_and_the_appendix_name_it(built, tmp_path):
    from anora.analysis.context import project_context_for
    from anora.export import build_package
    from anora.paper import appendix
    from anora.paper import common as pc
    root = tmp_path / "p"
    shutil.copytree(built, root)
    e = lg.run_and_log(root, project_context_for(root), __import__("synthetic_project").spec())
    plain = appendix.disclosure(pc.load(root))
    assert "check" not in plain                                    # a log with no such line: the sentence as before
    cv.Viewed(root).opened(e["id"], "huber", {}, {"a": 1})
    assert appendix.disclosure(pc.load(root)).startswith(plain)
    said = appendix.disclosure(pc.load(root))
    # what the log holds, never a completeness it does not record (re-openings in a session, `anora check`, Python)
    assert "The log records 1 on-demand check opened in Anora's app (one line per result shown in a session" in said
    assert "checks run from the command line or Python are not recorded" in said and "We opened" not in said
    out = build_package(root, tmp_path / "pkg", include=("results",))
    readme = (out / "README.md").read_text(encoding="utf-8")
    assert "holds 1 `check-viewed` line:" in readme
