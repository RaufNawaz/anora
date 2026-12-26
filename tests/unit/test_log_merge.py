"""Merging analysis logs (anora.analysis.merge; PLAN_1_0 MERGE, Rauf's decision 6 of 26 December 2026): a merge line
with two parents, every old hash still verifying, BH over the union, aliases for a colliding id, the refusals (a
rewritten prefix, a broken side, two plan seals), the v3 checker, format_version 1 to 2 at the first merge, and the
0.4 gate: two git branches of the sample merged by the driver."""
from __future__ import annotations

import json
import shutil
import subprocess
import sys

import pytest

from anora import cli
from anora import project as proj
from anora.analysis import log as lg
from anora.analysis import merge as mg
from anora.analysis.verify_log import ZERO, check, verify
from anora.author import fixed
from anora.stats.run import bh

TS = "2026-12-26T00:00:00.000Z"


def text(folder) -> str:
    return (folder / lg.LOG).read_text(encoding="utf-8")


def hashes(t: str) -> list[str]:
    return [json.loads(x)["hash"] for x in t.split("\n") if x.strip()]


def add(folder, who: str, n: int = 1) -> list[str]:
    """n made-up tests by who (no model is run), each with the next id of who's."""
    out = []
    with fixed(who):
        for _ in range(n):
            i = lg._next_id(lg.read_log(folder), who)
            lg.append(folder, {"id": i, "ts": TS, "terms": [], "statement": f"{who} {i} in {folder.name}"})
            out.append(i)
    return out


@pytest.fixture
def three(tmp_path):
    """(base, ours, theirs): a log of two tests, copied to two branches."""
    base = tmp_path / "base"
    add(base, "sample", 2)
    ours, theirs = tmp_path / "ours", tmp_path / "theirs"
    shutil.copytree(base, ours)
    shutil.copytree(base, theirs)
    return base, ours, theirs


def merged(base, ours, theirs, by="rn"):
    return mg.merge_texts(text(base), text(ours), text(theirs), by=by)


def test_both_sides_follow_the_common_lines_unchanged_and_a_merge_line_names_both_heads(three):
    base, ours, theirs = three
    add(ours, "rn", 2)
    add(theirs, "sk", 1)
    t, line = merged(base, ours, theirs)
    ok, out = check(t.split("\n"))
    assert ok and "1 merge line" in out[0], out
    assert set(hashes(text(ours))) | set(hashes(text(theirs))) <= set(hashes(t))     # every old hash kept
    assert t.startswith(text(ours))                                                      # ours byte for byte first
    assert line["parents"] == [hashes(text(ours))[-1], hashes(text(theirs))[-1]]
    assert line["base"] == hashes(text(base))[-1] and line["prev"] == line["parents"][1]
    assert line["lines"] == {"ours": 2, "theirs": 1}
    assert [e["id"] for e in lg.read_lines([json.loads(x) for x in t.split("\n") if x])] == [
        "sample-1", "sample-2", "rn-1", "rn-2", "sk-1"]
    assert "aliases" not in line and line["by"] == "rn"


def test_an_anchor_from_either_branch_still_verifies(three, tmp_path):
    base, ours, theirs = three
    add(ours, "rn")
    add(theirs, "sk")
    anchor = hashes(text(theirs))[-1]
    t, _ = merged(base, ours, theirs)
    (tmp_path / "m.jsonl").write_text(t, encoding="utf-8")
    ok, out = verify(tmp_path / "m.jsonl", anchor)
    assert ok and out[1].startswith("anchor found"), out


def test_one_side_holding_the_other_is_taken_whole_with_no_merge_line(three):
    base, ours, theirs = three
    add(theirs, "sk")
    assert merged(base, ours, theirs) == (text(theirs), None)
    assert merged(base, theirs, ours) == (text(theirs), None)


def test_the_same_id_on_both_sides_takes_an_alias_and_no_line_is_rewritten(three):
    base, ours, theirs = three
    add(ours, "rn")
    add(theirs, "rn", 2)                            # the same initials on another machine: rn-1 and rn-2 again
    with fixed("rn"):
        lg.set_hidden(theirs, "rn-1")
    t, line = merged(base, ours, theirs)
    assert check(t.split("\n"))[0]
    raw = [json.loads(x) for x in t.split("\n") if x]
    theirs_rn1 = next(o for o in raw[len(hashes(text(ours))):] if o.get("id") == "rn-1")
    hide = raw[-2]
    # Theirs' rn-1 is read as rn-3 (above every rn id of both), and so is its hide; theirs' rn-2 is no one else's.
    assert line["aliases"] == {theirs_rn1["hash"]: "rn-3", hide["hash"]: "rn-3"}
    views = lg.read_lines(raw)
    assert [(e["id"], e.get("aliasOf")) for e in views] == [
        ("sample-1", None), ("sample-2", None), ("rn-1", None), ("rn-3", "rn-1"), ("rn-2", None)]
    assert [e["id"] for e in views if e.get("cleared")] == ["rn-3"]          # theirs hid its own rn-1
    assert all(x in t for x in text(theirs).split("\n"))                       # theirs' lines as they were written
    # The next test either author logs takes an id no line holds.
    assert lg._next_id(views, "rn") == "rn-4"


def test_a_rewritten_prefix_is_refused_in_one_sentence(three):
    base, ours, theirs = three
    add(ours, "rn")
    add(theirs, "sk")
    rows = text(theirs).split("\n")
    body = json.loads(rows[1])
    body["statement"] = "rewritten"
    body.pop("hash")
    from anora.analysis.verify_log import seal
    rows[1] = seal({**body, "prev": json.loads(rows[0])["hash"]})       # re-sealed, so the chain is cut after it
    with pytest.raises(mg.MergeRefused, match="does not verify"):
        mg.merge_texts(text(base), text(ours), "\n".join(rows), by="rn")
    # A side whose own chain is whole but no longer holds a line of the base: rewritten from the start.
    lg.begin(base.parent / "fresh")
    add(base.parent / "fresh", "sk")
    with pytest.raises(mg.MergeRefused, match="rewrote or removed line 1") as e:
        mg.merge_texts(text(base), text(ours), text(base.parent / "fresh"), by="rn")
    assert str(e.value).count(". ") == 0


def test_two_plan_seals_are_refused(three):
    base, ours, theirs = three
    for side, who in ((ours, "rn"), (theirs, "sk")):
        with fixed(who):
            lg.append_event(side, {"event": "plan-sealed", "plan_sha256": who})
    with pytest.raises(mg.MergeRefused, match="both sides sealed or amended the plan"):
        merged(base, ours, theirs)


def test_logs_begun_apart_merge_under_a_second_header(tmp_path):
    a, b = tmp_path / "a", tmp_path / "b"
    add(a, "rn")
    add(b, "sk")
    t, line = mg.merge_texts("", text(a), text(b), by="rn")
    assert check(t.split("\n"))[0] and line["base"] == ZERO
    assert [e["id"] for e in lg.read_lines([json.loads(x) for x in t.split("\n") if x])] == ["rn-1", "sk-1"]


def test_a_third_branch_merged_on_both_sides_is_not_repeated(three, tmp_path):
    base, ours, theirs = three
    third = tmp_path / "third"
    shutil.copytree(base, third)
    add(third, "ab")
    add(ours, "rn")
    add(theirs, "sk")
    (ours / lg.LOG).write_text(merged(base, ours, third)[0], encoding="utf-8")
    (theirs / lg.LOG).write_text(merged(base, theirs, third, by="sk")[0], encoding="utf-8")
    t, _ = merged(base, ours, theirs)
    assert check(t.split("\n"))[0], check(t.split("\n"))
    ids = [e["id"] for e in lg.read_lines([json.loads(x) for x in t.split("\n") if x])]
    assert ids == ["sample-1", "sample-2", "rn-1", "ab-1", "sk-1"]


SPEC = {"y": {"key": "welfare"}, "x": [{"key": "population"}]}


def test_a_test_merged_from_a_branch_that_never_held_the_seal_stays_pre_seal(three):
    """Only ours sealed: theirs' test, logged on a branch without the seal (weeks before it), is labelled, placed and
    counted by the seal on its own ancestry, not by its line coming after ours' seal."""
    from anora.analysis import nextchecks, prereg, rounds
    base, ours, theirs = three
    with fixed("sk"):
        lg.append(theirs, {"id": "sk-1", "ts": "2026-12-01T00:00:00.000Z", "terms": [], "spec": SPEC})
    with fixed("rn"):
        lg.append_event(ours, {"event": "plan-sealed", "plan": {"tests": [{"id": "p1", "spec": SPEC}]}})
        rounds.open_round(ours, "Referee 1")
    assert prereg.labels(theirs)['"sk-1"']["status"] == "pre-seal"
    (ours / lg.LOG).write_text(merged(base, ours, theirs)[0], encoding="utf-8")
    with fixed("rn"):
        lg.append(ours, {"id": "rn-1", "ts": TS, "terms": [], "spec": SPEC})     # after the merge: under the seal
    labs = prereg.labels(ours)
    assert labs['"sk-1"']["status"] == "pre-seal" and labs['"rn-1"']["status"] == "planned"
    assert nextchecks.place(ours, "sk-1")["seal"] is None
    assert nextchecks.place(ours, "rn-1")["seal"]["event"] == "plan-sealed"
    st = rounds.state(ours)
    assert st["open"] == "R1" and st["rounds"][0]["tests"] == ["rn-1"]           # sk-1 joined no round of ours'


def test_every_reader_keyed_by_id_reads_an_aliased_test_under_its_alias(three):
    from anora.analysis import nextchecks, prereg
    base, ours, theirs = three
    add(ours, "rn")
    add(theirs, "rn")
    t, line = merged(base, ours, theirs)
    (ours / lg.LOG).write_text(t, encoding="utf-8")
    (theirs_hash,) = line["aliases"]
    assert line["aliases"][theirs_hash] == "rn-2"
    ours_hash = next(o["hash"] for o in lg._raw(ours / lg.LOG) if o.get("id") == "rn-1")
    assert set(prereg.labels(ours)) == {'"sample-1"', '"sample-2"', '"rn-1"', '"rn-2"'}
    assert nextchecks.place(ours, "rn-1")["hash"] == ours_hash
    assert nextchecks.place(ours, "rn-2")["hash"] == theirs_hash


def test_a_criss_cross_history_merges_through_the_virtual_base(tmp_path):
    """Both co-authors merge each other's branch, log again, and merge again: git builds a virtual merge base by
    running the driver on the two merge bases, whose merge line neither side holds. That is no rewrite."""
    d = tmp_path / "repo"
    d.mkdir()
    git(d, "init", "-q", "-b", "main")
    add(d, "sample")
    mg.install(d)
    git(d, "add", "-A")
    git(d, "commit", "-q", "-m", "base")
    git(d, "checkout", "-q", "-b", "sk")
    add(d, "sk")
    git(d, "commit", "-q", "-am", "sk-1")
    git(d, "checkout", "-q", "main")
    add(d, "rn")
    git(d, "commit", "-q", "-am", "rn-1")
    rn1 = git(d, "rev-parse", "HEAD").stdout.strip()
    assert git(d, "merge", "--no-edit", "sk", check=False).returncode == 0          # rn merges sk
    git(d, "checkout", "-q", "sk")
    assert git(d, "merge", "--no-edit", rn1, check=False).returncode == 0           # sk merges rn's at the same time
    add(d, "sk")
    git(d, "commit", "-q", "-am", "sk-2")
    sk = text(d)
    git(d, "checkout", "-q", "main")
    add(d, "rn")
    git(d, "commit", "-q", "-am", "rn-2")
    rn = text(d)
    r = git(d, "merge", "--no-edit", "sk", check=False)
    assert r.returncode == 0, r.stdout + r.stderr
    t = text(d)
    assert check(t.split("\n"))[0], check(t.split("\n"))
    assert set(hashes(rn)) | set(hashes(sk)) <= set(hashes(t))
    ids = [e["id"] for e in lg.read_lines([json.loads(x) for x in t.split("\n") if x])]
    assert ids == ["sample-1", "rn-1", "sk-1", "rn-2", "sk-2"]


def test_the_v3_checker_finds_a_line_added_beside_the_chain_and_a_removed_merge_line(three):
    base, ours, theirs = three
    add(ours, "rn")
    add(theirs, "sk")
    t, _ = merged(base, ours, theirs)
    rows = [x for x in t.split("\n") if x]
    ok, out = check(rows[:-1])                                       # the merge line removed
    assert not ok and "prev is not the previous line's hash" in out[0], out
    m = json.loads(rows[-1])
    m.pop("hash")
    from anora.analysis.verify_log import seal
    bad = seal({**m, "base": hashes(text(ours))[-1]})                # a base theirs does not descend from
    ok, out = check([*rows[:-1], bad])
    assert not ok and "base is not a line both its parents descend from" in out[0], out
    loose = seal({"type": "event", "event": "x", "prev": hashes(text(base))[-1]})
    ok, out = check([*rows[:len(hashes(text(base)))], loose, *rows[len(hashes(text(base))):]])
    assert not ok, out
    # A log never merged is checked as v2 checks it.
    lin = text(ours).split("\n")
    ok, out = check([lin[0], *lin[2:]])
    assert out == [("broken at line 2: its prev is not the previous line's hash (a line before it was removed, added "
                    "or reordered)")]


def test_the_driver_writes_ours_or_leaves_it_and_says_why(three, capsys):
    base, ours, theirs = three
    add(ours, "rn")
    add(theirs, "sk")
    with fixed("sample"):
        lg.append_event(ours, {"event": "plan-sealed"})
        lg.append_event(theirs, {"event": "plan-sealed"})
    before = text(ours)
    assert cli.main(["log", "merge-driver", str(base / lg.LOG), str(ours / lg.LOG), str(theirs / lg.LOG)]) == 1
    err = capsys.readouterr().err.strip()
    assert err.startswith("anora: the analysis log was not merged: both sides sealed") and "\n" not in err
    assert text(ours) == before
    assert cli.main(["log", "merge-driver", str(base / lg.LOG)]) == cli.EXIT_ERROR


def git(root, *args, check=True):
    return subprocess.run(["git", "-c", "user.name=Lab", "-c", "user.email=lab@example.org", *args], cwd=root,
                          check=check, capture_output=True, encoding="utf-8")


@pytest.fixture(scope="module")
def sample_folder(tmp_path_factory):
    from anora import sample
    folder = tmp_path_factory.mktemp("merge") / "sample"
    sample.build(folder, say=lambda m: None)
    return folder


def test_install_writes_the_attribute_and_the_local_config_once(sample_folder, tmp_path, capsys):
    root = tmp_path / "p"
    shutil.copytree(sample_folder, root)
    assert cli.main(["log", "merge-driver", "--install", "--project", str(root)]) == cli.EXIT_ERROR   # not git yet
    capsys.readouterr()
    git(root, "init", "-q")
    assert mg.ATTRIBUTE in (root / ".gitattributes").read_text(encoding="utf-8")   # new projects carry the line
    assert cli.main(["log", "merge-driver", "--install", "--project", str(root)]) == 0
    out = capsys.readouterr().out
    assert "merge.anora-log.driver" in out and ".gitattributes" not in out
    assert git(root, "config", "--local", "merge.anora-log.driver").stdout.strip() == mg.command()
    assert cli.main(["log", "merge-driver", "--install", "--project", str(root)]) == 0
    assert "already set up" in capsys.readouterr().out


def _branch(root, who, tests, hide=None):
    """Log the tests as who (statement, outcome, x, sign, options), hide one if asked, and commit."""
    from anora.api import Project
    ap = Project(root)
    with fixed(who):
        for statement, y, x, sign, kw in tests:
            ap.test(statement, y, x, sign, **kw)
        if hide:
            ap.hide(hide)
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", f"{who}'s tests")


RN = [("Districts with more literacy have higher welfare.", "welfare", "clinics_per_10k", "+",
       {"controls": [("population", "log1p")]})]
SK = [("Districts with more people have more clinics per 10,000 people.", "clinics_per_10k", "population", "+", {}),
      ("Districts with more clinics have higher welfare, classical SE.", "welfare", "clinics_per_10k", "+",
       {"se": "classical"})]


def test_the_04_gate_two_branches_of_the_sample_merge_with_every_old_hash_verifying(sample_folder, tmp_path, capsys,
                                                                                     monkeypatch):
    """PLAN_1_0's 0.4 gate: git merges two branches of the sample through the driver; every hash either branch
    wrote still verifies (an anchor from each branch too), BH is recomputed over the union, the project becomes
    format 2 (read-only to a build that reads only 1), and the package carries the v3 checker, which verifies it."""
    root = tmp_path / "p"
    shutil.copytree(sample_folder, root)
    git(root, "init", "-q", "-b", "main")
    assert cli.main(["log", "merge-driver", "--install", "--project", str(root)]) == 0
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", "the sample")
    git(root, "checkout", "-q", "-b", "sk")
    _branch(root, "sk", SK, hide="sample-1")
    theirs = text(root)
    git(root, "checkout", "-q", "main")
    _branch(root, "rn", RN)
    ours = text(root)
    r = git(root, "merge", "--no-edit", "sk", check=False)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "analysis log merged" in r.stdout + r.stderr
    t = text(root)
    assert set(hashes(ours)) | set(hashes(theirs)) <= set(hashes(t))
    for anchor in (hashes(ours)[-1], hashes(theirs)[-1]):
        assert cli.main(["log", "verify", "--project", str(root), "--anchor", anchor]) == 0
    capsys.readouterr()
    log = lg.read_log(root)
    assert [e["id"] for e in log if e["by"] != "sample"] == ["rn-1", "sk-1", "sk-2"]
    assert [e["id"] for e in log if e.get("cleared")] == ["sample-1", "sample-5"]
    line = lg.events(root, "merge")[-1]
    union = bh(log)
    assert line["bh"]["merged"] == union["m"] == line["bh"]["ours"] + 2   # sk's two hypotheses joined the family
    assert line["bh"]["theirs"] == line["bh"]["ours"] + 1                 # one of rn's, two of sk's, before
    # git's merge commit cannot carry a change to anora.toml, so the driver says what to run once it is done.
    assert "format_version = 1" in git(root, "show", f"HEAD:{proj.TOML_NAME}").stdout
    assert "run `anora log merge-driver --install`" in r.stdout + r.stderr
    capsys.readouterr()
    assert cli.main(["log", "merge-driver", "--install", "--project", str(root)]) == 0
    assert "format_version = 2" in capsys.readouterr().out
    git(root, "commit", "-q", "-am", "format 2")
    assert "format_version = 2" in git(root, "show", f"HEAD:{proj.TOML_NAME}").stdout
    p = proj.load(root)
    assert p.format_version == 2 and p.read_only is None
    monkeypatch.setattr(proj, "FORMAT_VERSION", 1)                        # a build that reads only format 1
    assert "opens the project read-only" in proj.load(root).read_only
    monkeypatch.undo()
    # The package of the merged project carries the v3 checker, and it verifies the merged log.
    assert cli.main(["export", "--project", str(root), str(tmp_path / "pkg")]) == 0
    r = subprocess.run([sys.executable, str(tmp_path / "pkg" / "results" / "verify_log.py")], capture_output=True,
                       encoding="utf-8", check=False)
    assert r.returncode == 0 and "1 merge line" in r.stdout, r.stdout + r.stderr


def _repo(sample_folder, tmp_path):
    root = tmp_path / "p"
    shutil.copytree(sample_folder, root)
    git(root, "init", "-q", "-b", "main")
    assert cli.main(["log", "merge-driver", "--install", "--project", str(root)]) == 0
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", "the sample")
    return root


def test_format_2_reaches_the_commit_when_theirs_changed_anora_toml_too(sample_folder, tmp_path, capsys):
    """git writes theirs' anora.toml over anything the driver could write there: the step after the merge still
    raises it, keeping theirs' change."""
    root = _repo(sample_folder, tmp_path)
    git(root, "checkout", "-q", "-b", "sk")
    toml = root / proj.TOML_NAME
    toml.write_text(toml.read_text(encoding="utf-8") + '\n[code]\nlanguage = "r"\n', encoding="utf-8")
    _branch(root, "sk", SK[:1])
    git(root, "checkout", "-q", "main")
    _branch(root, "rn", RN)
    r = git(root, "merge", "--no-edit", "sk", check=False)
    assert r.returncode == 0 and "--install" in r.stdout + r.stderr, r.stdout + r.stderr
    assert git(root, "status", "--porcelain").stdout == ""
    capsys.readouterr()
    assert cli.main(["log", "merge-driver", "--install", "--project", str(root)]) == 0
    assert "format_version = 2" in capsys.readouterr().out
    git(root, "commit", "-q", "-am", "format 2")
    head = git(root, "show", f"HEAD:{proj.TOML_NAME}").stdout
    assert "format_version = 2" in head and 'language = "r"' in head
    assert cli.main(["log", "merge-driver", "--install", "--project", str(root)]) == 0
    assert "already set up" in capsys.readouterr().out


def test_the_same_id_on_two_branches_stops_on_its_unit_file_and_the_documented_steps_resolve_it(sample_folder,
                                                                                                tmp_path):
    """Two branches each log a real test as rn: the log merges with an alias, but git stops on the add/add of
    analyses/units/rn-1.json. docs/TROUBLESHOOTING.md's steps (ours keeps rn-1's file, theirs' is saved under the
    alias) leave each test with its own per-unit values, its own line's hash in the paper and its place."""
    from anora.analysis import nextchecks
    from anora.paper import common
    root = _repo(sample_folder, tmp_path)
    git(root, "checkout", "-q", "-b", "other")
    _branch(root, "rn", SK[:1])
    theirs_units = (root / "analyses" / "units" / "rn-1.json").read_text(encoding="utf-8")
    git(root, "checkout", "-q", "main")
    _branch(root, "rn", RN)
    ours_units = (root / "analyses" / "units" / "rn-1.json").read_text(encoding="utf-8")
    r = git(root, "merge", "--no-edit", "other", check=False)
    assert r.returncode != 0 and "1 id alias(es) recorded" in r.stdout + r.stderr
    assert "AA analyses/units/rn-1.json" in git(root, "status", "--porcelain").stdout
    # The steps docs/TROUBLESHOOTING.md gives.
    git(root, "checkout", "--ours", "analyses/units/rn-1.json")
    (root / "analyses" / "units" / "rn-2.json").write_text(
        git(root, "show", "MERGE_HEAD:analyses/units/rn-1.json").stdout, encoding="utf-8")
    git(root, "add", "analyses/units/rn-1.json", "analyses/units/rn-2.json")
    git(root, "commit", "-q", "--no-edit")
    assert (root / "analyses" / "units" / "rn-1.json").read_text(encoding="utf-8") == ours_units
    assert (root / "analyses" / "units" / "rn-2.json").read_text(encoding="utf-8") == theirs_units
    raw = lg._raw(root / lg.LOG)
    ours_h, theirs_h = (o["hash"] for o in raw if o.get("type") == "test" and o.get("id") == "rn-1")
    pp = common.load(root)
    assert pp.hashes['"rn-1"'] == ours_h and pp.hashes['"rn-2"'] == theirs_h
    from anora.paper import numbers
    got = {(x["test"], x["log_hash"]) for x in numbers.rows(pp, ["rn-1", "rn-2"])}
    assert got == {("rn-1", ours_h), ("rn-2", theirs_h)}                        # numbers.tex's log_hash
    assert nextchecks.place(root, "rn-2")["hash"] == theirs_h
