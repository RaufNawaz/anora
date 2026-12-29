"""No save racing another loses a change (PLAN_1_0 0.1 Alpha gate, "no open bug that loses or rewrites project data"):
the Code view's file save (PUT /api/code/file, anora.workbench.files.write), Add to main (POST /api/code/add-to-main,
conjecture.add_to_main), a run's refresh of its table lines, a rename, keeping a variable (variables.keep), and a
course's task and new course (anora.course) each check the version they read and write it as one step, as
prereg.replace_plan and paper/labels.replace do. base_sha256 is required at the route (422 without it); null means "no file was there"."""
from __future__ import annotations

import shutil
import threading
import time

import pytest
import synthetic_project as sp
from fastapi.testclient import TestClient
from test_server_analysis import BASE, W, make

from anora import course as cs
from anora import workbench as wb
from anora.server.app import create_app
from anora.workbench import Conflict, conjecture, files
from anora.workbench import run as wr
from anora.workbench import variables as wv

FINE = sp.FINE_KEY
OLD = b"x = 1\n"


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    root = make(tmp_path_factory.mktemp("races") / "p")
    (root / "recipes" / "census.toml").unlink()        # no level: anora.graph cannot read it (as test_workbench_run)
    return root


@pytest.fixture
def root(built, tmp_path):
    r = tmp_path / "p"
    shutil.copytree(built, r)
    (r / "code").mkdir(exist_ok=True)
    (r / "code" / "a.py").write_bytes(OLD)
    return r


@pytest.fixture
def client(root, tmp_path):
    with TestClient(create_app(root, web_dist=tmp_path), base_url=BASE) as c:
        yield c


def put(c, body):
    return c.put("/api/code/file", headers=W, json={"path": "code/a.py", "text": "x = 2\n", **body})


def at_once(*jobs):
    """Run each job in its own thread, a little apart, and return what each gave ("conflict" for a Conflict)."""
    out: list = [None] * len(jobs)

    def go(i, job):
        try:
            out[i] = job()
        except (Conflict, cs.CourseError):
            out[i] = "conflict"

    ts = [threading.Thread(target=go, args=(i, j)) for i, j in enumerate(jobs)]
    for t in ts:
        t.start()
        time.sleep(0.05)
    for t in ts:
        t.join()
    return out


def slowed(monkeypatch, module, name):
    """module.name paused 0.3 s before it runs: a second writer reaches its check while the first is writing."""
    real = getattr(module, name)

    def slow(*a, **k):
        time.sleep(0.3)
        return real(*a, **k)

    monkeypatch.setattr(module, name, slow)


# --- The Code view's save ---------------------------------------------------------------------------------------

def test_a_save_without_base_sha256_is_refused_and_writes_nothing(root, client):
    for body in ({}, {"base_sha256": 5}, {"base_sha256": ["x"]}):
        r = put(client, body)
        assert r.status_code == 422 and "base_sha256" in r.json()["detail"], (body, r.text)
    assert (root / "code" / "a.py").read_bytes() == OLD


def test_a_stale_base_or_null_over_a_file_is_a_conflict_with_the_bytes_unchanged(root, client):
    for base in ("0" * 64, None):
        r = put(client, {"base_sha256": base})
        assert r.status_code == 409 and r.json()["detail"], (base, r.text)
        assert (root / "code" / "a.py").read_bytes() == OLD
    # A file deleted (or renamed) since it was read is not made again from the old tab.
    (root / "code" / "a.py").unlink()
    assert put(client, {"base_sha256": files.sha256(OLD)}).status_code == 409
    assert not (root / "code" / "a.py").exists()


def test_the_matching_base_and_a_new_file_with_null_are_written(root, client):
    r = put(client, {"base_sha256": files.sha256(OLD)})
    assert r.status_code == 200 and r.json()["sha256"] == files.sha256(b"x = 2\n")
    r = client.put("/api/code/file", headers=W, json={"path": "code/new.py", "text": "y\n", "base_sha256": None})
    assert r.status_code == 200 and (root / "code" / "new.py").read_bytes() == b"y\n"


def test_the_explicit_overwrite_sends_the_hash_it_has_just_read_and_is_written(root, client):
    """The Code view's "Save over it": the file changed on disk, the page reads its hash now and sends that."""
    (root / "code" / "a.py").write_bytes(b"theirs\n")
    assert put(client, {"base_sha256": files.sha256(OLD)}).status_code == 409
    now = client.get("/api/code/file", params={"path": "code/a.py"}).json()["sha256"]
    assert put(client, {"base_sha256": now}).status_code == 200
    assert (root / "code" / "a.py").read_bytes() == b"x = 2\n"


def test_two_saves_from_one_base_at_once_one_is_written_the_other_refused(root, monkeypatch):
    slowed(monkeypatch, files.proj, "write_bytes")
    base = files.sha256(OLD)
    out = at_once(lambda: files.write(root, "code/a.py", "first\n", base)["sha256"],
                  lambda: files.write(root, "code/a.py", "second\n", base)["sha256"])
    assert out == [files.sha256(b"first\n"), "conflict"]
    assert (root / "code" / "a.py").read_bytes() == b"first\n"


def test_two_new_files_at_one_path_at_once_one_is_written(root, monkeypatch):
    slowed(monkeypatch, files.proj, "write_bytes")
    out = at_once(lambda: files.write(root, "code/n.py", "first\n", None)["path"],
                  lambda: files.write(root, "code/n.py", "second\n", None)["path"])
    assert out == ["code/n.py", "conflict"] and (root / "code" / "n.py").read_bytes() == b"first\n"


def test_two_renames_onto_one_name_at_once_keep_both_files(root, monkeypatch):
    (root / "code" / "b.py").write_bytes(b"b\n")
    slowed(monkeypatch, files.os, "replace")
    out = at_once(lambda: files.rename(root, "code/a.py", "code/c.py")["path"],
                  lambda: files.rename(root, "code/b.py", "code/c.py")["path"])
    assert out == ["code/c.py", "conflict"]
    assert (root / "code" / "c.py").read_bytes() == OLD and (root / "code" / "b.py").read_bytes() == b"b\n"


def test_a_save_landing_while_a_run_refreshes_its_table_lines_is_kept(root, monkeypatch):
    """A run rewrites its file's table lines from the text it read; a save landing in between is not undone."""
    wb.set_language(root, "python")
    rel = "code/t.py"
    files.create(root, rel, FINE)
    stale = files.read(root, rel)
    real = wr.tb.with_block

    def with_block_after_a_save(text, block):
        files.write(root, rel, text + "mine = 1\n", stale["sha256"])          # the person's save, in between
        return real(text, block) + "# refreshed\n"                            # and the run's lines changed

    monkeypatch.setattr(wr.tb, "with_block", with_block_after_a_save)
    with pytest.raises(Conflict):
        wr.run_file(root, rel)
    assert (root / rel).read_text(encoding="utf-8").endswith("mine = 1\n")


# --- Add to main --------------------------------------------------------------------------------------------------

@pytest.fixture
def two(root):
    wb.set_language(root, "python")
    for name in ("g1", "g2"):
        f = files.create(root, f"code/{name}.py", FINE)
        files.write(root, f["path"], f["text"] + f"{name} = 1\n", f["sha256"])
    return root


def test_add_to_main_without_base_sha256_is_refused_when_it_writes(two, client):
    r = client.post("/api/code/add-to-main", headers=W, json={"path": "code/g1.py", "write": True})
    assert r.status_code == 422 and "base_sha256" in r.json()["detail"]
    shown = client.post("/api/code/add-to-main", headers=W, json={"path": "code/g1.py", "write": False})
    assert shown.status_code == 200 and shown.json()["sha256"] is None
    assert not (two / shown.json()["main"]).exists()
    r = client.post("/api/code/add-to-main", headers=W, json={"path": "code/g1.py", "write": True, "base_sha256": 3})
    assert r.status_code == 422


def test_add_to_main_with_a_stale_base_leaves_the_main_file(two, client):
    main = two / f"code/main_{FINE}.py"
    main.write_bytes(b"# theirs\n")
    r = client.post("/api/code/add-to-main", headers=W, json={"path": "code/g1.py", "write": True, "base_sha256": None})
    assert r.status_code == 409 and main.read_bytes() == b"# theirs\n"
    sha = client.post("/api/code/add-to-main", headers=W, json={"path": "code/g1.py", "write": False}).json()["sha256"]
    r = client.post("/api/code/add-to-main", headers=W, json={"path": "code/g1.py", "write": True, "base_sha256": sha})
    assert r.status_code == 200 and "g1 = 1" in main.read_text(encoding="utf-8")


def test_two_adds_to_main_from_one_base_at_once_one_is_written(two, monkeypatch):
    slowed(monkeypatch, files.proj, "write_bytes")
    out = at_once(lambda: conjecture.add_to_main(two, "code/g1.py", True, None)["main"],
                  lambda: conjecture.add_to_main(two, "code/g2.py", True, None)["main"])
    main = f"code/main_{FINE}.py"
    assert out == [main, "conflict"]
    text = (two / main).read_text(encoding="utf-8")
    assert "g1 = 1" in text and "g2 = 1" not in text


def made_read_slowly(monkeypatch):
    """variables.made paused 0.3 s after it reads made.json: a second writer reads it before the first writes."""
    real = wv.made

    def slow(project_dir):
        m = real(project_dir)
        time.sleep(0.3)
        return m

    monkeypatch.setattr(wv, "made", slow)
    return real


def test_add_to_main_and_a_run_recording_its_made_names_at_once_keep_both(two, monkeypatch):
    """Add to main's made names and a run's (set_made) are one read-modify-write of made.json each, not interleaved."""
    real = made_read_slowly(monkeypatch)
    out = at_once(lambda: conjecture.add_to_main(two, "code/g1.py", True, None)["main"],
                  lambda: wv.set_made(two, "code/g2.py", ["z"]))
    assert out == [f"code/main_{FINE}.py", None]
    assert real(two) == {f"code/main_{FINE}.py": [], "code/g2.py": ["z"]}


def test_a_rename_and_a_run_recording_its_made_names_at_once_keep_both(two, monkeypatch):
    wv.set_made(two, "code/g1.py", ["y"])
    real = made_read_slowly(monkeypatch)
    out = at_once(lambda: files.rename(two, "code/g1.py", "code/h.py")["path"],
                  lambda: wv.set_made(two, "code/g2.py", ["z"]))
    assert out == ["code/h.py", None]
    assert real(two) == {"code/h.py": ["y"], "code/g2.py": ["z"]}


# --- Keeping a variable ---------------------------------------------------------------------------------------------

def ran(root, name, body):
    """code/<name>.py with the level's table lines and body, run."""
    f = files.create(root, f"code/{name}.py", FINE)
    files.write(root, f["path"], f["text"] + body, f["sha256"])
    return wr.run_file(root, f["path"])


@pytest.fixture
def kept(two):
    """gap kept from code/g3.py, and a run of code/g4.py making gap with the same values."""
    gap = 'd["gap"] = d["welfare"] - d["lights"]\n'
    ran(two, "g4", gap)                                # g4 made gap before: its table leaves gap out (made.json)
    wv.keep(two, ran(two, "g3", gap), [{"name": "gap", "label": "Gap"}])
    run = wr.run_file(two, "code/g4.py")
    assert [(x["exists"], x["same"], x["owner"]) for x in run["new"]] == [(True, True, "code/g3.py")]
    return two, run


def test_a_keep_after_a_rename_keeps_the_new_name_as_owner(kept):
    """The run named the owner before the rename; keep asks the recipe as it is now."""
    root, run = kept
    files.rename(root, "code/g3.py", "code/h.py")
    assert wv.keep(root, run, [{"name": "gap", "label": "Gap"}]) == ["gap"]
    assert wv.code_variables(root)["gap"].options["path"] == "code/h.py"
    with pytest.raises(Conflict, match="makes the kept"):
        files.delete(root, "code/h.py")


def test_a_keep_and_a_rename_at_once_keep_the_rename(kept, monkeypatch):
    root, run = kept
    slowed(monkeypatch, wv.proj, "write_text")         # write_recipe's, and made.json's
    out = at_once(lambda: files.rename(root, "code/g3.py", "code/h.py")["path"],
                  lambda: wv.keep(root, run, [{"name": "gap", "label": "Gap again"}]))
    assert out == ["code/h.py", ["gap"]]
    r = wv.code_variables(root)["gap"]
    assert r.options["path"] == "code/h.py" and r.columns[0]["label"] == "Gap again"


def test_a_name_kept_since_the_run_needs_replace(two):
    """Two files make gap with other values; neither was kept when they ran. The second keep needs replace."""
    one = ran(two, "g3", 'd["gap"] = d["welfare"] - d["lights"]\n')
    other = ran(two, "g4", 'd["gap"] = d["welfare"] + d["lights"]\n')
    assert [x["exists"] for x in one["new"] + other["new"]] == [False, False]
    wv.keep(two, one, [{"name": "gap", "label": "Gap"}])
    before = wv.layer_values(two, "gap")
    with pytest.raises(Conflict, match=r"exists with other values \(made by code/g3.py\); keep it with replace to "
                                       r"replace them \(kept since this run: run the file again to choose replace\)"):
        wv.keep(two, other, [{"name": "gap", "label": "Gap"}])
    assert wv.code_variables(two)["gap"].options["path"] == "code/g3.py"
    assert wv.layer_values(two, "gap").equals(before)
    assert wv.keep(two, other, [{"name": "gap", "label": "Sum", "replace": True}]) == ["gap"]
    assert wv.code_variables(two)["gap"].options["path"] == "code/g4.py"


def test_two_keeps_of_one_name_at_once_one_is_kept_the_other_refused(two, monkeypatch):
    one = ran(two, "g3", 'd["gap"] = d["welfare"] - d["lights"]\n')
    other = ran(two, "g4", 'd["gap"] = d["welfare"] + d["lights"]\n')
    slowed(monkeypatch, wv.proj, "write_text")
    out = at_once(lambda: wv.keep(two, one, [{"name": "gap", "label": "Gap"}]),
                  lambda: wv.keep(two, other, [{"name": "gap", "label": "Sum"}]))
    assert out == [["gap"], "conflict"]
    r = wv.code_variables(two)["gap"]
    assert r.options["path"] == "code/g3.py" and r.sha256 == one["sha256"]


def test_two_keeps_of_two_names_at_once_get_two_numbers(two, monkeypatch):
    one = ran(two, "g3", 'd["a1"] = d["welfare"] * 2\n')
    other = ran(two, "g4", 'd["a2"] = d["welfare"] * 3\n')
    slowed(monkeypatch, wv.proj, "write_text")
    out = at_once(lambda: wv.keep(two, one, [{"name": "a1", "label": "A1"}]),
                  lambda: wv.keep(two, other, [{"name": "a2", "label": "A2"}]))
    assert out == [["a1"], ["a2"]]
    assert sorted(r.options["number"] for r in wv.code_variables(two).values()) == [1, 2]


def test_a_new_name_kept_after_its_own_file_is_renamed_or_deleted_is_refused(two):
    """The run's file is what rebuilds the variable: a keep never names a file that is gone as its owner."""
    gap = 'd["gap"] = d["welfare"] - d["lights"]\n'
    run = ran(two, "g3", gap)
    files.rename(two, "code/g3.py", "code/h.py")
    with pytest.raises(Conflict, match=r"code/g3.py was renamed or deleted since this run; run it again"):
        wv.keep(two, run, [{"name": "gap", "label": "Gap"}])
    run = ran(two, "g4", gap)
    files.delete(two, "code/g4.py")
    with pytest.raises(Conflict, match=r"code/g4.py was renamed or deleted since this run"):
        wv.keep(two, run, [{"name": "gap", "label": "Gap"}])
    assert "gap" not in wv.code_variables(two)


def test_a_rename_and_a_keep_of_a_new_name_from_its_file_at_once_refuse_the_keep(two, monkeypatch):
    run = ran(two, "g3", 'd["gap"] = d["welfare"] - d["lights"]\n')
    assert "gap" in wv.made(two)["code/g3.py"]         # so the rename writes made.json, slowed, holding its lock
    slowed(monkeypatch, wv.proj, "write_text")
    out = at_once(lambda: files.rename(two, "code/g3.py", "code/h.py")["path"],
                  lambda: wv.keep(two, run, [{"name": "gap", "label": "Gap"}]))
    assert out == ["code/h.py", "conflict"]
    assert "gap" not in wv.code_variables(two)


def writing_a_recipe(monkeypatch):
    """project.write_text paused 0.3 s, and an Event set as the first write starts: the keep has asked its checks."""
    real, started = wv.proj.write_text, threading.Event()

    def slow(*a, **k):
        started.set()
        time.sleep(0.3)
        return real(*a, **k)

    monkeypatch.setattr(wv.proj, "write_text", slow)
    return started


def test_a_keep_and_a_delete_of_its_file_at_once_keep_the_file(two, monkeypatch):
    run = ran(two, "g3", 'd["gap"] = d["welfare"] - d["lights"]\n')
    started = writing_a_recipe(monkeypatch)
    out = at_once(lambda: wv.keep(two, run, [{"name": "gap", "label": "Gap"}]),
                  lambda: started.wait(30) and files.delete(two, "code/g3.py"))
    assert out == [["gap"], "conflict"]
    assert (two / "code/g3.py").is_file() and wv.code_variables(two)["gap"].options["path"] == "code/g3.py"


def test_a_name_kept_after_add_to_main_is_left_out_of_the_main_files_table(two):
    """The main file holds g3's code, which makes gap: its table must not load gap too (Stata's gen would fail)."""
    from anora.analysis.jobs import ContextCache
    run = ran(two, "g3", 'd["gap"] = d["welfare"] - d["lights"]\n')
    main = conjecture.add_to_main(two, "code/g3.py", True, None)["main"]
    assert wv.made(two)[main] == []
    assert wv.keep(two, run, [{"name": "gap", "label": "Gap"}]) == ["gap"]
    assert wv.made(two)[main] == ["gap"]
    assert "gap" not in wr.tb.columns(two, ContextCache(two).get()[0], main, FINE)
    assert "gap" not in wv.made(two).get("code/g2.py", [])


def test_a_keep_and_add_to_main_at_once_leave_the_name_out_of_the_main_files_table(two, monkeypatch):
    run = ran(two, "g3", 'd["gap"] = d["welfare"] - d["lights"]\n')
    started = writing_a_recipe(monkeypatch)            # Add to main lands while the keep writes
    out = at_once(lambda: wv.keep(two, run, [{"name": "gap", "label": "Gap"}]),
                  lambda: started.wait(30) and conjecture.add_to_main(two, "code/g3.py", True, None)["main"])
    main = f"code/main_{FINE}.py"
    assert out == [["gap"], main]
    assert wv.made(two)[main] == ["gap"]


# --- The course -----------------------------------------------------------------------------------------------------

ENTRY = {"id": "rauf-1", "spec": {"unit": FINE, "y": {"key": "welfare", "tf": "none"}},
         "terms": [{"role": "x", "key": "lights", "tf": "none", "b": 0.5, "sign": "+"}]}


def test_two_course_tasks_added_at_once_are_both_kept_with_their_own_ids(tmp_path, monkeypatch):
    course = tmp_path / "course"
    cs.new(course, "Week 3")

    def slow_log(project_dir):                 # between reading course.toml and writing it again
        time.sleep(0.3)
        return [ENTRY]

    monkeypatch.setattr(cs, "read_log", slow_log)
    out = at_once(lambda: cs.task_from_test(course, tmp_path, "rauf-1", "First")["id"],
                  lambda: cs.task_from_test(course, tmp_path, "rauf-1", "Second")["id"])
    assert out == ["t1", "t2"]
    assert [(t["id"], t["prompt"]) for t in cs.load(course)["task"]] == [("t1", "First"), ("t2", "Second")]


def test_two_courses_made_at_once_one_is_refused(tmp_path, monkeypatch):
    course = tmp_path / "course"
    slowed(monkeypatch, cs.proj, "write_text")
    out = at_once(lambda: cs.new(course, "First").name, lambda: cs.new(course, "Second").name)
    assert out == ["course.toml", "conflict"] and cs.load(course)["course"]["title"] == "First"
