"""The data bundle (anora.bundle, `anora bundle` and `anora bundle add`; PLAN_1_0 BUNDLE, Rauf's decision 19 of 26
December 2026): the sample's datasets carried to a co-author's clone, each checked against sources.tsv's SHA-256 on
arrival; a changed byte refused, a GADM file refused, every boundary file kept out, nothing written when anything is
refused."""
from __future__ import annotations

import shutil
import zipfile

import pytest

from anora import bundle as bd
from anora import cli
from anora import project as proj


@pytest.fixture(scope="module")
def sample_folder(tmp_path_factory):
    from anora import sample
    folder = tmp_path_factory.mktemp("bundle") / "sample"
    sample.build(folder, say=lambda m: None)
    return folder


@pytest.fixture
def two(sample_folder, tmp_path):
    """(the sender's project, the co-author's clone: the same tracked files, no build/sources/datasets/)."""
    me, them = tmp_path / "me", tmp_path / "them"
    shutil.copytree(sample_folder, me)
    shutil.copytree(sample_folder, them, ignore=shutil.ignore_patterns("datasets"))
    return proj.load(me), proj.load(them)


def files(p: proj.Project) -> dict[str, bytes]:
    root = p.datasets_dir
    return {f.relative_to(root).as_posix(): f.read_bytes() for f in sorted(root.rglob("*")) if f.is_file()} \
        if root.is_dir() else {}


def rewrite(src, dst, change: dict[str, bytes | None]):
    """A copy of the zip src at dst, each member in change given new bytes (or added)."""
    with zipfile.ZipFile(src) as a, zipfile.ZipFile(dst, "w") as b:
        for info in a.infolist():
            b.writestr(info.filename, change.pop(info.filename, None) or a.read(info))
        for name, data in change.items():
            b.writestr(name, data)
    return dst


def test_the_datasets_travel_and_arrive_checked(two, tmp_path, capsys):
    me, them = two
    out = tmp_path / "carry.zip"
    assert cli.main(["bundle", str(out), "--project", str(me.folder)]) == 0
    said = capsys.readouterr().out
    assert "4 file(s)" in said and "licence: CC0-1.0" in said
    with zipfile.ZipFile(out) as z:
        names = sorted(z.namelist())
    assert names == [bd.MANIFEST, *sorted(f"build/sources/datasets/{k}" for k in files(me))]
    assert not any("boundaries" in n for n in names)                 # the sample's boundary files stay home
    assert files(them) == {}
    assert cli.main(["bundle", "add", str(out), "--project", str(them.folder)]) == 0
    assert "4 file(s) added, 0 already present" in capsys.readouterr().out
    assert files(them) == files(me)
    assert cli.main(["bundle", "add", str(out), "--project", str(them.folder)]) == 0
    assert "0 file(s) added, 4 already present" in capsys.readouterr().out


def test_a_changed_byte_is_refused_and_nothing_is_written(two, tmp_path):
    me, them = two
    out = bd.make(me, tmp_path / "carry.zip")["path"]
    name = "build/sources/datasets/clinics/clinics.csv"
    data = bytearray((me.folder / name).read_bytes())
    data[-2] ^= 1                                                         # one bit of one byte
    bad = rewrite(out, tmp_path / "bad.zip", {name: bytes(data)})
    with pytest.raises(bd.BundleError, match=r"refused, nothing written \(1 file\): build/sources/datasets/clinics/"
                                             r"clinics.csv: its SHA-256 is [0-9a-f]{64}, not the"):
        bd.add(them, bad)
    assert files(them) == {}


GADM_ROW = ("dataset:gadm_polys\t\tbuild/sources/datasets/gadm_polys/gadm41_XSM_2.json\t{sha}\t2026-12-26T00:00:00+00:00\t"
            "GADM\tacademic and other non-commercial use; no redistribution\thttps://gadm.org/license.html\t"
            "dataset gadm_polys: gadm41_XSM_2.json\n")


def _with_gadm(p: proj.Project) -> str:
    """Record a GADM polygons file among p's datasets, as an "other polygons" import would; its path."""
    rel = "build/sources/datasets/gadm_polys/gadm41_XSM_2.json"
    f = p.folder / rel
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text('{"type": "FeatureCollection", "features": []}\n', encoding="utf-8")
    with p.sources_path.open("a", encoding="utf-8", newline="") as s:
        s.write(GADM_ROW.format(sha=bd._sha(f)))
    return rel


def test_a_gadm_file_never_enters_and_is_refused_on_arrival(two, tmp_path, capsys):
    me, them = two
    rel = _with_gadm(me)
    data = (me.folder / rel).read_bytes()
    shutil.copy(me.sources_path, them.sources_path)                       # sources.tsv travels by git
    r = bd.make(me, tmp_path / "carry.zip")
    assert [x["path"] for x in r["left_out"]] == [rel] and "GADM's licence forbids" in r["left_out"][0]["why"]
    with zipfile.ZipFile(r["path"]) as z:
        assert rel not in z.namelist()
    bad = rewrite(r["path"], tmp_path / "gadm.zip", {rel: data})         # put in by hand, bytes as recorded
    with pytest.raises(bd.BundleError, match="gadm41_XSM_2.json: it is a GADM file, and GADM's licence forbids"):
        bd.add(them, bad)
    assert files(them) == {}
    assert cli.main(["bundle", "add", str(bad), "--project", str(them.folder)]) == cli.EXIT_ERROR
    assert "GADM" in capsys.readouterr().err


def test_the_projects_own_boundary_files_and_strays_are_refused(two, tmp_path):
    me, them = two
    out = bd.make(me, tmp_path / "carry.zip")["path"]
    boundary = (me.folder / "made_up" / "boundaries" / "districts.geojson").read_bytes()
    for name, data, why in (
            ("made_up/boundaries/districts.geojson", boundary, "one of the project's boundary files"),
            ("build/sources/datasets/x/districts.geojson", boundary, "sources.tsv does not record it"),
            ("build/sources/datasets/../../anora.toml", b"x", "not under build/sources/datasets"),
            ("build/sources/datasets/extra/new.csv", b"a,b\n", "sources.tsv does not record it")):
        bad = rewrite(out, tmp_path / "bad.zip", {name: data})
        with pytest.raises(bd.BundleError, match=why):
            bd.add(them, bad)
        assert files(them) == {}


def test_a_dataset_that_is_a_boundary_file_stays_out(two, tmp_path):
    me, _ = two
    copy = me.datasets_dir / "old_districts" / "districts.geojson"
    copy.parent.mkdir(parents=True)
    shutil.copy(me.folder / "made_up" / "boundaries" / "districts.geojson", copy)
    with me.sources_path.open("a", encoding="utf-8", newline="") as s:
        s.write(f"dataset:old_districts\t\t{me.relative(copy)}\t{bd._sha(copy)}\t\tme\t\t\tdataset old_districts\n")
    left = bd.make(me, tmp_path / "carry.zip")["left_out"]
    assert [(x["key"], x["why"]) for x in left] == [("dataset:old_districts",
                                                     "it is the same file as one of the project's boundary files")]


def test_the_bundle_is_written_outside_the_repository(two):
    me, _ = two
    with pytest.raises(bd.BundleError, match="inside the project, where git could commit the data"):
        bd.make(me, me.folder / "carry.zip")
    assert bd.make(me)["path"].parent == me.folder.parent                # the default: beside the project
