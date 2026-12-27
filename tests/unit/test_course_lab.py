"""The forking-paths lab (PLAN_1_0 0.4 FORKING-LAB; docs/VISION_1_0.md Move 7): the sample's planted null outcome
(civic_index, drawn by the sample's generator from a stream of its own, marked as made up), `anora course lab`, and
the debrief read from the students' chained logs: per student, the tries at the lab's outcome before the first p below
0.05 (hidden tries counted), the Benjamini-Hochberg-adjusted p the student's own log gives that test (anora.stats.run's
bh over the whole log, nothing recomputed another way), and the class's specification curve (the curve's own code,
anora.analysis.more, fitted on the course project). On synthetic student logs.

Beside the outcome, about 20 made-up candidate regressors (Rauf, 27 December 2026), each drawn from a stream of its own,
never reading the outcome or one another, so chance hits come at their expected rate; no seed is picked to force one.
Nothing the students see calls them noise or the outcome a null."""
from __future__ import annotations

import csv
import json
import shutil
import zipfile
from pathlib import Path

import numpy as np
import pytest
from fastapi.testclient import TestClient

from anora import cli
from anora import course as cs
from anora import project as proj
from anora.analysis.log import read_log
from anora.analysis.verify_log import ZERO, seal
from anora.export import verify as vf
from anora.sample import country as cty
from anora.server.app import create_app
from anora.stats.run import bh, hyp_key

BASE = "http://127.0.0.1:8750"
W = {"X-Anora": "1"}
Y = cty.LAB_OUTCOME
CANDIDATES = [c[0] for c in cty.LAB_CANDIDATES]
GIVES_AWAY = ("null", "chance", "noise", "random", "independent", "unrelated", "spurious")  # never in the students' copy


def spec(x, tf="none", c=(), unit="district", fe=None, se="hc1", y=Y, sign="+"):
    return {"statement": f"{x} and {y}", "unit": unit, "y": {"key": y, "tf": "none"},
            "x": [{"key": x, "tf": tf, "sign": sign}], "c": [{"key": k, "tf": t} for k, t in c], "model": "ols",
            "se": se, "fe": fe, "exposure": None, "weights": "contig", "k": 6, "perms": 2000, "mperms": 999,
            "seed": 20261030, "places": None, "composite": None}


def entry(i, who, p, s, b=0.1):
    """A logged test as a student's log holds it (its numbers made up: the debrief reads them, the curve refits)."""
    x = s["x"][0]
    return {"type": "test", "id": f"{who}-{i}", "by": who, "ts": f"2027-10-01T10:{i:02d}:00Z", "unit": s["unit"],
            "spec": s, "statement": s["statement"], "model": "ols",
            "terms": [{"role": "const", "key": None, "b": 1.0, "pH": 0.5, "sign": None, "tf": "none"},
                      {"role": "x", "key": x["key"], "tf": x["tf"], "b": b, "pH": p, "sign": x["sign"]}]}


# Each student's tries in order: (p, specification, hidden afterwards).
CLASS = {
    "ann": [(0.41, spec("clinics_per_10k"), False), (0.22, spec("population", "log1p"), True),
            (0.31, spec("welfare"), False), (0.03, spec("clinics_per_10k", c=[("population", "log1p")]), False),
            (0.20, spec("welfare", c=[("population", "log1p")]), False)],
    "ben": [(0.04, spec("welfare"), False)],
    "cat": [(0.6, spec("clinics_per_10k"), False), (0.5, spec("welfare", y="welfare_other"), False),
            (0.7, spec("population", "log1p", fe="province", se="cl_province"), False)],
}


def log_of(who: str) -> list[dict]:
    """A student's log as read_log gives it: the tests in order, hidden ones marked, one on another outcome."""
    out = []
    for i, (p, s, hidden) in enumerate(CLASS[who], 1):
        e = entry(i, who, p, s)
        if hidden:
            e["cleared"] = True
        out.append(e)
    return out


def test_tries_before_the_first_p_below_005():
    r = cs.tries(log_of("ann"), Y)
    assert (r["tries"], r["hidden"]) == (5, 1)
    f = r["first"]
    assert (f["id"], f["before"], f["p"], f["term"]) == ("ann-4", 3, 0.03, "clinics_per_10k")   # a hidden try counted
    log = log_of("ann")
    fam = bh(log)
    assert f["p_bh"] == fam["adjusted"][hyp_key(log[3], log[3]["terms"][1])] and f["m"] == fam["m"] == 5
    assert f["p_bh"] > 0.05                       # 0.03 among five: BH's own adjustment, as the log view shows it
    assert cs.tries(log_of("ben"), Y)["first"]["before"] == 0
    c = cs.tries(log_of("cat"), Y)
    assert c["tries"] == 2 and c["first"] is None          # the try on another outcome is not one of the lab's
    err = log_of("ben") + [{"type": "test", "id": "ben-2", "unit": "district", "spec": spec("welfare"), "error": "x",
                            "terms": []}]
    assert cs.tries(err, Y)["tries"] == 1                  # a test that did not run has no p: not a try


def test_the_null_is_generated_apart_and_marked(tmp_path):
    c = cty.make_country()
    a, b = cty.make_lab(c), cty.make_lab(c)
    assert np.array_equal(a, b) and len(a) == len(c.district_ids)
    d = cty.make_data(c)
    assert np.array_equal(d.welfare, cty.make_data(c).welfare)          # the sample's own values are as they were
    path = cty.write_lab_file(tmp_path)
    rows = list(csv.DictReader(path.open(encoding="utf-8")))
    assert [r["district"] for r in rows] == list(c.district_names) and float(rows[0][Y]) == float(a[0])
    assert cty.MADE_UP in cty.codebook(Y)["label"] and cty.codebook(Y)["caveat"] == cty.MADE_UP
    said = (tmp_path / "README.md").read_text(encoding="utf-8")
    assert cty.MADE_UP in said and cty.LAB_FILE in said
    assert "null" not in said and "chance" not in said            # the students' copy does not give the lab away
    assert set(rows[0]) == {"district", "province", Y, *CANDIDATES}
    for name in CANDIDATES:                                         # every candidate marked as the rest of the sample
        cb = cty.codebook(name)
        assert cty.MADE_UP in cb["label"] and cb["caveat"] == cty.MADE_UP and cb["unit"]
        assert not any(w in json.dumps(cb).lower() for w in GIVES_AWAY)
    assert not any(w in said.lower() for w in GIVES_AWAY)


def test_each_candidate_has_a_stream_of_its_own_and_never_reads_the_outcome(monkeypatch):
    """By construction: one numpy stream per column, [seed, LAB_STREAM, k], none of them the outcome's [seed, 4] or the
    sample's ([seed] and [seed, 1..3]); make_lab_candidates works with make_lab gone, so it cannot read civic_index."""
    assert 18 <= len(CANDIDATES) <= 22 and len(set(CANDIDATES)) == len(CANDIDATES)
    assert not set(CANDIDATES) & {"welfare", "clinics_per_10k", "population", "literacy_pct", "rainfall_mm",
                                  "n_clinics", "health_budget_pp", Y}
    c = cty.make_country()
    seeds, real = [], np.random.default_rng
    monkeypatch.setattr(np.random, "default_rng", lambda s=None: seeds.append(s) or real(s))
    monkeypatch.setattr(cty, "make_lab", lambda *a, **k: pytest.fail("the candidates read the outcome"))
    got = cty.make_lab_candidates(c)
    monkeypatch.undo()
    assert seeds == [[cty.SEED, cty.LAB_STREAM, k] for k in range(len(CANDIDATES))]
    assert cty.LAB_STREAM not in (1, 2, 3, 4)
    assert list(got) == CANDIDATES and all(len(v) == len(c.district_ids) for v in got.values())
    again = cty.make_lab_candidates(c)                               # deterministic
    assert all(np.array_equal(got[k], again[k]) for k in CANDIDATES)
    assert np.array_equal(cty.make_lab(c), cty.make_lab(cty.make_country()))   # the outcome as it was
    for name, _label, _unit, mean, sd, dec, lo, hi in cty.LAB_CANDIDATES:      # plausible values, the clip unused
        v = got[name]
        assert lo < v.min() and v.max() < hi and np.array_equal(v, np.round(v, dec)) and lo <= mean - 4 * sd
        assert mean + 4 * sd <= hi


def package(dest: Path, who: str, log: list[dict], tamper: bool = False) -> Path:
    """A minimal package holding a student's log, chained and hidden tries as hide events; zipped."""
    pkg = dest / who
    (pkg / "results").mkdir(parents=True)
    (pkg / "README.md").write_text(f"# {who}\n", encoding="utf-8")
    objs = [{"format": "anora-log", "v": 2, "created": "2027-10-01T10:00:00Z", "by": who}]
    for e in log:
        objs.append({k: v for k, v in e.items() if k != "cleared"})
        if e.get("cleared"):
            objs.append({"type": "event", "event": "hide", "of": e["id"], "hidden": True, "ts": e["ts"], "by": who})
    prev, lines = ZERO, []
    for o in objs:
        line = seal(o | {"prev": prev})
        prev = json.loads(line)["hash"]
        lines.append(line)
    if tamper:
        lines[1] = lines[1].replace('"b":0.1', '"b":0.2')
    (pkg / "results" / "log.jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8")
    vf.write_manifest(pkg)
    zp = dest / f"{who}.zip"
    with zipfile.ZipFile(zp, "w") as z:
        for p in sorted(pkg.rglob("*")):
            if p.is_file():
                z.write(p, f"{who}/{p.relative_to(pkg).as_posix()}")
    shutil.rmtree(pkg)
    return zp


@pytest.fixture(scope="module")
def lab(tmp_path_factory):
    folder = tmp_path_factory.mktemp("lab") / "lab"
    assert cli.main(["course", "lab", str(folder)]) == 0
    subs = folder.parent / "subs"
    subs.mkdir()
    for who in CLASS:
        package(subs, who, log_of(who))
    package(subs, "dan", log_of("ben"), tamper=True)
    return folder, subs


def test_anora_course_lab(lab):
    folder, _ = lab
    c = cs.load(folder / cs.FOLDER)
    assert c["course"]["lab"] == Y and c["task"] == []
    sheet = cs.readme(c)
    assert sheet.index(cs.SEES) < sheet.index("## The lab") and "civic_index" in sheet
    keys = {r.key: r for r in proj.read_sources(proj.load(folder))}
    lab_row = keys[proj.DATASET_SOURCE_PREFIX + "lab"]
    assert lab_row.licence == cty.LICENCE and "generated by anora demo" in lab_row.note
    assert all(e["by"] == "sample" for e in read_log(folder))
    from anora.api import Project
    v = Project(folder).variables()
    assert any(x["key"] == Y for x in v)
    keys = {x["key"] for x in v}
    assert set(CANDIDATES) <= keys


def test_a_sweep_of_single_regressor_specifications(lab):
    """civic_index on each candidate alone at districts (robust SEs, the lab's default), fitted by Anora: with 20
    independent nulls the share of p below 0.05 is about 1 in 20 in expectation. The headline p (the debrief's) and
    the robust p (the class curve's) recorded (printed, and in
    docs/TEACHING.md section 6), never asserted to a value; only a loose check that the 20 p-values look uniform
    (Kolmogorov-Smirnov, level 0.001)."""
    from scipy.stats import kstest

    from anora.analysis.context import project_context_for
    from anora.stats.run import run_spec
    folder, _ = lab
    ctx = project_context_for(folder)
    ps, robust = [], []
    for name in CANDIDATES:
        res = run_spec(ctx, spec(name), "district", False)
        assert not res.get("error"), res.get("error")
        (x,) = [t for t in res["terms"] if t.get("role") == "x"]
        ps.append(cs._x_p(x))
        robust.append(x["pR"])
    hits = sum(p < 0.05 for p in ps)
    print(f"\nlab sweep: {hits} of {len(ps)} single-regressor headline p below 0.05, {sum(p < 0.05 for p in robust)} robust "
          f"(expected about {len(ps) / 20:g}); "
          f"headline p = {', '.join(f'{p:.3f}' for p in ps)}; robust p = {', '.join(f'{p:.3f}' for p in robust)}")
    assert all(0 <= p <= 1 for p in ps)
    assert kstest(ps, "uniform").pvalue > 0.001


def test_the_debrief(lab):
    folder, subs = lab
    d = cs.debrief(folder / cs.FOLDER, subs, folder)
    assert d["outcome"] == Y
    rows = {r["submission"]: r for r in d["rows"]}
    assert rows["ann.zip"]["read"] and rows["ann.zip"]["first"]["before"] == 3 and rows["ann.zip"]["hidden"] == 1
    assert rows["ann.zip"]["first"]["p_bh"] == cs.tries(log_of("ann"), Y)["first"]["p_bh"]
    assert rows["ben.zip"]["first"]["before"] == 0 and rows["cat.zip"]["first"] is None
    assert not rows["dan.zip"]["read"] and "hash chain" in rows["dan.zip"]["why"]
    cur = d["curve"]
    # the class's distinct specifications at the lab's outcome (ann 5, ben's is ann's third, cat 2: one is ann's first)
    assert cur["summary"]["n"] + cur["summary"]["failed"] == 6 == cur["n_specs"]
    assert all(isinstance(x["std"], float) and not x["as_tested"] for x in cur["items"])
    assert {x["spec"]["x"][0]["key"] for x in cur["items"]} == {"clinics_per_10k", "population", "welfare"}
    assert d["entry"]["spec"]["c"] == [{"key": "population", "tf": "log1p"}] and cur["dims"]["c"]
    # Each try states its own variable's sign (the test form asks for one): the class's curve compares none, and says so
    # rather than "No sign was predicted" (the audit's finding).
    assert "No sign was predicted" not in cur["summary"]["text"]
    assert "Signs are not compared across the class's tries, each of its own variable;" in cur["summary"]["text"]
    words = json.dumps(d).lower()
    assert not any(w in words for w in (" cause", "effect of", "leads to", "impact"))


def test_a_class_curve_of_one_specification_says_one(lab):
    from anora.analysis.context import project_context_for
    folder, _ = lab
    cur, _ = cs.class_curve(project_context_for(folder), Y, [spec("festival_days")])
    assert cur["summary"]["text"].startswith("1 specification estimated, in "), cur["summary"]["text"]


def test_the_debrief_route_and_cli(lab, tmp_path, capsys):
    folder, subs = lab
    root = tmp_path / "lab"
    shutil.copytree(folder, root)
    with TestClient(create_app(root, web_dist=tmp_path), base_url=BASE) as c:
        assert c.get("/api/course").json()["course"]["lab"] == Y
        r = c.post("/api/course/debrief", headers=W, json={"folder": str(subs)})
        assert r.status_code == 200, r.text
        assert len(r.json()["rows"]) == 4 and r.json()["curve"]["n_specs"] == 6
    assert cli.main(["course", "debrief", str(folder / cs.FOLDER), str(subs), "--project", str(folder)]) == 0
    said = capsys.readouterr().out
    assert "ann.zip: 5 tries at civic_index (1 hidden); the first p below 0.05 after 3 tries" in said
    assert "cat.zip: 2 tries at civic_index; no p below 0.05" in said
    assert "dan.zip: not read" in said and "specifications estimated" in said
    with pytest.raises(cs.CourseError, match="not a lab"):
        cs.debrief(_plain_course(tmp_path), subs)


def test_a_lab_students_project_shows_the_lab_and_does_not_give_it_away(lab, tmp_path):
    folder, _ = lab
    out = tmp_path / "student"
    cs.pack(folder / cs.FOLDER, folder, out)
    s = cs.student(out)
    assert s["course"]["lab"] == Y and "civic_index" in s["course"]["prompt"]
    with TestClient(create_app(out, web_dist=tmp_path), base_url=BASE) as c:
        r = c.get("/api/course").json()
    assert r["role"] == "student" and r["tasks"] == [] and "civic_index" in r["lab"]
    assert "## The lab" in r["sheet"] and "No task yet" not in r["sheet"]
    told = [p.relative_to(out).as_posix() for p in out.rglob("*")
            if p.is_file() and b"planted null" in p.read_bytes().lower()]
    assert told == []
    # The candidates: in the students' data, labelled and codebooked as made up, and nothing they read calls them
    # noise or the outcome a null (their README, the lab's recipe, its sources.tsv row).
    data = list(csv.DictReader((out / "made_up" / "data" / cty.LAB_FILE).open(encoding="utf-8")))
    assert set(CANDIDATES) <= set(data[0])
    recipe = (out / "recipes" / "lab.toml").read_text(encoding="utf-8")
    assert all(f'"{n}"' in recipe for n in CANDIDATES) and recipe.count(cty.MADE_UP) >= 2 * len(CANDIDATES)
    lab_row = next(r for r in proj.read_sources(proj.load(out)) if r.key == proj.DATASET_SOURCE_PREFIX + "lab")
    assert "generated by anora demo" in lab_row.note
    for text in ((out / "made_up" / "README.md").read_text(encoding="utf-8"), recipe, lab_row.note, s["course"]["prompt"]):
        assert not any(w in text.lower() for w in GIVES_AWAY), text


def _corrupt(src: Path, dest: Path) -> Path:
    """A copy of a zip with 8 bytes of its first member's data flipped: still a zip (is_zipfile), not extractable."""
    data = bytearray(src.read_bytes())
    with zipfile.ZipFile(src) as z:
        m = z.infolist()[0]
    at = m.header_offset + 30 + len(m.filename.encode()) + len(m.extra)
    for i in range(at, at + 8):
        data[i] ^= 0xFF
    dest.write_bytes(bytes(data))
    assert zipfile.is_zipfile(dest)
    return dest


def test_a_damaged_zip_does_not_stop_the_class(lab, tmp_path):
    folder, subs = lab
    two = tmp_path / "two"
    two.mkdir()
    shutil.copy(subs / "ann.zip", two / "ann.zip")
    big = package(tmp_path, "eve", log_of("ann") * 40)           # its log first, large enough to be compressed
    with zipfile.ZipFile(big) as z, zipfile.ZipFile(two / "big.zip", "w", zipfile.ZIP_DEFLATED) as w:
        for m in sorted(z.infolist(), key=lambda m: not m.filename.endswith("log.jsonl")):
            w.writestr(m.filename, z.read(m))
    _corrupt(two / "big.zip", two / "bad.zip")
    (two / "big.zip").unlink()
    d = cs.debrief(folder / cs.FOLDER, two)
    rows = {r["submission"]: r for r in d["rows"]}
    assert rows["ann.zip"]["read"] and not rows["bad.zip"]["read"] and "could not be opened" in rows["bad.zip"]["why"]
    g = cs.grade_folder(_plain_course(tmp_path), two)
    by = {r["submission"]: r for r in g["results"]}
    assert len(g["results"]) == 2
    assert not by["bad.zip"]["verified"] and by["bad.zip"]["failed"][0]["check"] == "open"


def _plain_course(tmp_path) -> Path:
    d = tmp_path / "plain"
    cs.new(d, "Week 1")
    return d
