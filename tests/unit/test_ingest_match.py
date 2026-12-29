"""Matching a dataset's keys to units (anora.ingest.match and recipe), on the synthetic country of
test_frame.py with its level-2 units renamed to exercise accents, alternative names and one name
under two parents:

    level 1  XX1 Westprovinz            XX2 Østprovins
    level 2  XX1a São Paulo (alt Sampa) XX2b Saddar
             XX1c Saddar                XX2d Mount Pleasant (alt Mt. Pleasant|Pleasantville)
             XX2e Enclave               XX2f Isla Bonita
"""
from __future__ import annotations

import shutil

import pandas as pd
import pytest
from test_frame import TEST_RES, boundary_set

from anora import project as proj
from anora.frame.build import build_frame
from anora.frame.io import write_frame
from anora.ingest import match as m
from anora.ingest import recipe as rc

NAMES = {"XX1a": ("São Paulo", "Sampa"), "XX2b": ("Saddar", None), "XX1c": ("Saddar", None),
         "XX2d": ("Mount Pleasant", "Mt. Pleasant|Pleasantville"), "XX2e": ("Enclave", None),
         "XX2f": ("Isla Bonita", None)}
PROVINCES = {"XX1": "Westprovinz", "XX2": "Østprovins"}


def renamed():
    bs = boundary_set("equator")
    l1, l2 = bs.levels[1].units, bs.levels[2].units
    l1["name"] = [PROVINCES[u] for u in l1["unit_id"]]
    l2["name"] = [NAMES[u][0] for u in l2["unit_id"]]
    l2["name_alt"] = pd.Series([NAMES[u][1] for u in l2["unit_id"]], dtype=object)
    return bs


@pytest.fixture(scope="module")
def frame_dir(tmp_path_factory):
    return write_frame(build_frame(renamed(), h3_res=TEST_RES), tmp_path_factory.mktemp("frame"))


@pytest.fixture(scope="module")
def lu(frame_dir):
    units = pd.read_parquet(frame_dir / "units.parquet", columns=["unit_id", "level", "name", "name_alt",
                                                                    "parent_id"])
    return m.level_units(units.astype(object).where(units.notna(), None), 2)


@pytest.fixture
def project(frame_dir, tmp_path):
    p = proj.Project(folder=tmp_path / "p", country="XXX", country_name="Testland", provider="local",
                     provider_version="test", licence="none", redistributable=True, crs="EPSG:4326",
                     h3_res=TEST_RES, h3_parent_res=TEST_RES - 1, cell_cap=60_000,
                     level_names={0: "country", 1: "province", 2: "district"},
                     level_names_plural={0: "countries", 1: "provinces", 2: "districts"})
    p.save()
    shutil.copytree(frame_dir, p.frame_dir)
    return p


def csv(path, rows, header="name,parent,pop"):
    path.write_text(header + "\n" + "".join(",".join(map(str, r)) + "\n" for r in rows),
                    encoding="utf-8", newline="\n")
    return path


def one(lu, key, parent="", by="name", verdict=None):
    return m.match_one(lu, key, parent, by, verdict)


def test_normalise():
    assert m.normalise("  São   PAULO! ") == "sao paulo"
    assert m.normalise("Mt. Pleasant") == m.normalise("MT PLEASANT") == "mt pleasant"
    assert m.normalise("Zürich-Nord") == "zurich nord"


def test_exact_by_name_ignores_accents_case_and_punctuation(lu):
    for key, uid in (("SAO PAULO", "XX1a"), ("sampa", "XX1a"), ("Mt Pleasant", "XX2d"),
                     ("pleasantville", "XX2d"), ("isla-bonita", "XX2f")):
        r = one(lu, key)
        assert (r["how"], r["unit_id"]) == ("exact_name", uid), key
    assert one(lu, "Isla Bonita")["unit_name"] == "Isla Bonita"


def test_exact_by_code(lu):
    assert one(lu, "XX2e", by="code")["how"] == "exact_code"
    assert one(lu, " XX2e ", by="code")["unit_id"] == "XX2e"
    r = one(lu, "xx2e", by="code")                  # a code differing in case is only suggested
    assert r["how"] == "unmatched" and r["suggestions"][0]["unit_id"] == "XX2e"


def test_same_name_under_two_parents_is_ambiguous_until_the_parent_column(lu):
    r = one(lu, "Saddar")
    assert r["how"] == "ambiguous" and r["unit_id"] == ""
    assert sorted(s["unit_id"] for s in r["suggestions"]) == ["XX1c", "XX2b"]
    assert "parent-name column" in r["note"]
    assert (one(lu, "Saddar", "ØSTPROVINS")["how"], one(lu, "Saddar", "ØSTPROVINS")["unit_id"]) == \
        ("exact_name", "XX2b")
    assert one(lu, "saddar", "westprovinz")["unit_id"] == "XX1c"
    assert one(lu, "Saddar", "Nowhere")["how"] == "ambiguous"


def test_a_unique_name_under_the_wrong_parent_is_not_accepted(lu):
    r = one(lu, "Enclave", "Westprovinz")
    assert r["how"] == "unmatched" and "under 'Østprovins'" in r["note"]
    assert r["suggestions"] == [{"unit_id": "XX2e", "name": "Enclave", "parent_name": "Østprovins", "ratio": 1.0}]


def test_fuzzy_is_suggested_never_accepted(lu):
    r = one(lu, "Isla Bonitta")
    assert r["how"] == "unmatched" and r["unit_id"] == ""
    assert r["suggestions"][0]["unit_id"] == "XX2f" and 0.9 < r["suggestions"][0]["ratio"] < 1
    assert len(one(lu, "Mount")["suggestions"]) <= m.SUGGESTIONS
    assert one(lu, "Qwxyz")["suggestions"] == []


def test_verdicts_are_replayed(lu):
    assert one(lu, "Isla Bonitta", verdict={"how": "confirmed", "unit_id": "XX2f"})["how"] == "confirmed"
    r = one(lu, "Enclave", verdict={"how": "rejected", "unit_id": ""})     # a verdict wins over an exact match
    assert r["how"] == "rejected" and r["unit_id"] == ""
    r = one(lu, "Isla Bonitta", verdict={"how": "confirmed", "unit_id": "XX9z"})
    assert r["how"] == "unmatched" and "'XX9z', which is not a unit at level 2" in r["note"]
    assert one(lu, "Enclave", verdict={"how": "unmatched", "unit_id": ""})["how"] == "exact_name"


def test_import_confirm_replay_and_a_changed_file(project, tmp_path):
    first = csv(tmp_path / "pop.csv", [("Sao Paulo", "", 10), ("Saddar", "Westprovinz", 20),
                                       ("Saddar", "Østprovins", 30), ("Isla Bonitta", "", 40)])
    res = rc.add_dataset(project, first, key="pop", level=2, key_column="name", by="name", parent_column="parent")
    assert res.failed and res.layer is None and not rc.layer_path(project, "pop").exists()
    assert [x["source_key"] for x in res.unresolved] == ["Isla Bonitta"]
    assert {c["check"]: c["result"] for c in res.checks}["unmatched"] == "FAIL"
    saved = rc.read_matches(project, "pop")
    assert saved[("Isla Bonitta", "")]["how"] == "unmatched" and saved[("Isla Bonitta", "")]["decided"] == ""
    assert saved[("Saddar", "Østprovins")]["unit_id"] == "XX2b"

    row, left = rc.set_verdict(project, "pop", "Isla Bonitta", "XX2f")
    assert row["how"] == "confirmed" and left == 0
    res = rc.replay(project, "pop")
    assert not res.failed
    layer = pd.read_parquet(res.layer)
    assert dict(zip(layer["unit_id"], layer["pop"], strict=True)) == {"XX1a": 10, "XX1c": 20, "XX2b": 30, "XX2f": 40}

    # A new version: "Isla Bonitta" left the file (its verdict is dropped and reported), "Nuevo" came.
    second = csv(tmp_path / "pop.csv", [("Sao Paulo", "", 11), ("Saddar", "Westprovinz", 21),
                                        ("Saddar", "Østprovins", 31), ("Nuevo", "", 5)])
    res = rc.add_dataset(project, second, key="pop", level=2, key_column="name", by="name", parent_column="parent")
    assert [v["source_key"] for v in res.dropped] == ["Isla Bonitta"]
    assert [x["source_key"] for x in res.unresolved] == ["Nuevo"] and res.failed
    assert not rc.layer_path(project, "pop").exists()             # the old layer is not left standing
    assert ("Isla Bonitta", "") not in rc.read_matches(project, "pop")
    rc.set_verdict(project, "pop", "Nuevo", None)                 # rejected: explicitly left out
    res = rc.replay(project, "pop")
    assert not res.failed and "1 key rejected by a person and left out: 'Nuevo'" in \
        {c["check"]: c["measured"] for c in res.checks}["excluded"]
    assert sorted(pd.read_parquet(res.layer)["unit_id"]) == ["XX1a", "XX1c", "XX2b"]


def test_replay_fails_on_a_key_the_saved_matches_do_not_list(project, tmp_path):
    rc.add_dataset(project, csv(tmp_path / "pop.csv", [("Enclave", "", 1), ("Isla Bonita", "", 2)]),
                   key="pop", level=2, key_column="name", by="name")
    path = rc.matches_path(project, "pop")
    lines = path.read_text(encoding="utf-8").splitlines(keepends=True)
    path.write_text("".join(x for x in lines if not x.startswith("Enclave")), encoding="utf-8", newline="\n")
    res = rc.replay(project, "pop")
    checks = {c["check"]: c for c in res.checks}
    assert checks["new_keys"]["result"] == "FAIL" and "'Enclave'" in checks["new_keys"]["measured"]
    assert res.layer is None


def test_two_rows_on_one_unit_fail_and_are_never_summed(project, tmp_path):
    res = rc.add_dataset(project, csv(tmp_path / "pop.csv", [("São Paulo", "", 1), ("Sampa", "", 2)]),
                         key="pop", level=2, key_column="name", by="name")
    c = {x["check"]: x for x in res.checks}["one_row_per_unit"]
    assert c["result"] == "FAIL" and "São Paulo (XX1a): rows 1, 2" in c["measured"]
    assert res.layer is None


def test_non_numeric_cells_fail_and_text_columns_are_left_out(project, tmp_path):
    path = csv(tmp_path / "pop.csv", [("Enclave", "a", "1"), ("Isla Bonita", "b", "n/a")], header="name,note,pop")
    res = rc.add_dataset(project, path, key="pop", level=2, key_column="name", by="name")
    assert res.left_out == ["note"] and res.recipe.column_names == ["pop"]
    c = {x["check"]: x for x in res.checks}["values"]
    assert c["result"] == "FAIL" and "'pop' row 2 'n/a'" in c["measured"]


def test_recipe_round_trip_keeps_the_codebook_and_invents_nothing(project, tmp_path):
    path = csv(tmp_path / "pop.csv", [("Enclave", "", 1)])
    rc.add_dataset(project, path, key="pop", level=2, key_column="name", by="name",
                   columns=[{"name": "pop", "label": "Population", "count": True, "native_level": 2}])
    text = rc.recipe_path(project, "pop").read_text(encoding="utf-8")
    assert 'unit = ""' in text and 'caveat = ""' in text and "population =" not in text
    rc.add_dataset(project, path, key="pop", level=2, key_column="name", by="name", columns=["pop"])
    (col,) = rc.read_recipe(project, "pop").columns
    assert col == {"name": "pop", "label": "Population", "unit": "", "direction": "", "count": True,
                   "population": None, "year": "", "native_level": 2, "caveat": ""}
    for rel in ("recipes/pop.toml", "matches/pop.tsv", "checks/pop.csv", "sources.tsv"):
        data = (project.folder / rel).read_bytes()
        assert b"\r" not in data and data.endswith(b"\n"), rel


# --------------------------------------------------------------------------- parent mapping (decision 18)
# The demo's districts and its nt_survey.csv: the file spells the provinces "West", "East", "Island" and
# "North", the frame Westprovinz and Østprovins. One keystroke per parent value maps it for this file;
# the rows it turns exact are listed before, recorded with it, and replayed on rebuild.

DEMO = {"XX1a": "West Lower", "XX1c": "West Upper", "XX2b": "East Lower", "XX2d": "East Upper",
        "XX2e": "Enclave", "XX2f": "Island"}
SURVEY = [("West Lower", "West", 0.81), ("West Uppr", "West", 0.77), ("EAST LOWER", "East", 0.85),
          ("East Upper", "East", 0.9), ("Island", "Island", 0.7), ("North Hills", "North", 0.6)]


@pytest.fixture(scope="module")
def demo_frame(tmp_path_factory):
    bs = boundary_set("equator")
    l1, l2 = bs.levels[1].units, bs.levels[2].units
    l1["name"] = [PROVINCES[u] for u in l1["unit_id"]]
    l2["name"] = [DEMO[u] for u in l2["unit_id"]]
    l2["name_alt"] = pd.Series([None] * len(l2), dtype=object)
    return write_frame(build_frame(bs, h3_res=TEST_RES), tmp_path_factory.mktemp("demo_frame"))


@pytest.fixture
def demo(demo_frame, project, tmp_path, monkeypatch):
    monkeypatch.setattr(rc, "author", lambda folder: "rauf")
    shutil.rmtree(project.frame_dir)
    shutil.copytree(demo_frame, project.frame_dir)
    path = csv(tmp_path / "nt_survey.csv", SURVEY, header="District Name,province,school_enrol")
    res = rc.add_dataset(project, path, key="nt", level=2, key_column="District Name", by="name",
                         parent_column="province")
    return project, res


def test_without_a_mapping_the_parent_spelt_differently_leaves_every_key_to_decide(demo):
    _, res = demo
    assert [x["how"] for x in res.rows] == ["unmatched"] * 6
    assert "not under 'West'" in res.rows[0]["note"] and res.rows[0]["suggestions"][0]["ratio"] == 1.0


def test_proposals_list_every_row_a_mapping_turns_exact_before_it_is_made(demo):
    project, _ = demo
    got = {x["source_parent"]: x for x in rc.parent_proposals(project, "nt")}
    assert sorted(got) == ["East", "Island", "North", "West"]
    assert got["West"]["choices"] == [{"unit_id": "XX1", "name": "Westprovinz", "turns_exact": ["West Lower"]}]
    assert got["East"]["choices"] == [{"unit_id": "XX2", "name": "Østprovins",
                                       "turns_exact": ["EAST LOWER", "East Upper"]}]
    assert got["Island"]["choices"][0]["turns_exact"] == ["Island"]
    assert got["North"]["choices"] == []          # no province in the frame to map it to
    assert got["West"]["rows"] == ["West Lower", "West Uppr"] and got["West"]["mapped"] == ""
    assert not rc.parents_path(project, "nt").exists()     # listing records nothing


def test_three_mappings_make_four_exact_fuzzy_still_asks_and_north_stays(demo):
    project, _ = demo
    turned = []
    for parent, unit in (("West", "XX1"), ("East", "XX2"), ("Island", "XX2")):
        verdict, rows, _ = rc.map_parent(project, "nt", parent, unit)
        assert verdict["by"] == "rauf" and verdict["rows"] == sorted(x["source_key"] for x in rows)
        turned += [x["source_key"] for x in rows]
    assert sorted(turned) == ["EAST LOWER", "East Upper", "Island", "West Lower"]
    saved = rc.read_matches(project, "nt")
    assert saved[("East Upper", "East")]["how"] == "exact_name" and saved[("East Upper", "East")]["unit_id"] == "XX2d"
    assert saved[("Island", "Island")]["by"] == "rauf"
    assert saved[("West Uppr", "West")]["how"] == "unmatched"           # fuzzy: still its own keystroke
    assert saved[("North Hills", "North")]["how"] == "unmatched"
    left = {x["source_parent"]: x for x in rc.parent_proposals(project, "nt")}
    assert sorted(left) == ["North", "West"] and left["West"]["mapped"] == "XX1"
    assert left["West"]["choices"] == []                       # West Uppr is not exact even under Westprovinz
    with pytest.raises(rc.IngestError, match="turns no key exact"):
        rc.map_parent(project, "nt", "North", "XX1")


def test_a_mapping_is_saved_with_the_verdicts_and_replayed_on_rebuild(demo):
    project, _ = demo
    for parent, unit in (("West", "XX1"), ("East", "XX2"), ("Island", "XX2")):
        rc.map_parent(project, "nt", parent, unit)
    maps = rc.read_parent_maps(project, "nt")
    assert [(v["source_parent"], v["unit_id"], v["rows"]) for v in maps] == [
        ("East", "XX2", ["EAST LOWER", "East Upper"]), ("Island", "XX2", ["Island"]), ("West", "XX1", ["West Lower"])]
    assert rc.parents_path(project, "nt").parent == project.matches_dir
    rc.set_verdict(project, "nt", "West Uppr", "XX1c")
    rc.set_verdict(project, "nt", "North Hills", None)
    res = rc.replay(project, "nt")
    assert not res.failed, [c for c in res.checks if c["result"] == "FAIL"]
    layer = pd.read_parquet(res.layer)
    assert sorted(layer["unit_id"]) == ["XX1a", "XX1c", "XX2b", "XX2d", "XX2f"]
    exact = {c["check"]: c["measured"] for c in res.checks}["matched_exact"]
    assert "4 by name under a parent mapped by a person" in exact
    # Without the mapping file a rebuild places nothing a person did not decide.
    rc.parents_path(project, "nt").unlink()
    assert rc.replay(project, "nt").failed


def test_a_mapping_decides_only_the_rows_it_listed(demo, tmp_path):
    project, _ = demo
    rc.map_parent(project, "nt", "West", "XX1")
    # A new version of the file brings another district under "West": the mapping does not decide it.
    path = csv(tmp_path / "nt_survey.csv", [*SURVEY, ("West Upper", "West", 0.5)],
               header="District Name,province,school_enrol")
    res = rc.add_dataset(project, path, key="nt", level=2, key_column="District Name", by="name",
                         parent_column="province")
    how = {x["source_key"]: x["how"] for x in res.rows}
    assert how["West Lower"] == "exact_name" and how["West Upper"] == "unmatched"
    (west,) = [x for x in rc.parent_proposals(project, "nt") if x["source_parent"] == "West"]
    assert west["choices"] == [{"unit_id": "XX1", "name": "Westprovinz", "turns_exact": ["West Upper"]}]
    with pytest.raises(rc.IngestError, match="mapped to Westprovinz"):
        rc.map_parent(project, "nt", "West", "XX2")


def test_a_mapping_can_be_undone_and_a_known_parent_is_never_mapped(demo):
    project, _ = demo
    rc.map_parent(project, "nt", "East", "XX2")
    rows = rc.unmap_parent(project, "nt", "East")
    assert sorted(x["source_key"] for x in rows) == ["EAST LOWER", "East Upper"]
    saved = rc.read_matches(project, "nt")
    assert saved[("EAST LOWER", "East")]["how"] == "unmatched" and saved[("EAST LOWER", "East")]["by"] == ""
    assert rc.read_parent_maps(project, "nt") == []
    with pytest.raises(rc.IngestError, match="no unit 'XX9' at level 1"):
        rc.map_parent(project, "nt", "East", "XX9")
    with pytest.raises(rc.IngestError, match="already a province"):
        rc.map_parent(project, "nt", "Westprovinz", "XX2")
