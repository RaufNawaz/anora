"""`anora data` and `anora rebuild` with datasets, on test_cli.py's synthetic country (local provider):

    level 1  P1 Westprovinz, P2 Østprovins
    level 2  D1a West Lower, D1c West Upper, D2b East Lower, D2d East Upper, D2f Island
"""
from __future__ import annotations

import shutil

import pandas as pd
import pytest
from test_cli import new_args, run, write_country

from anora import cli

ROWS = [("West Lower", 10), ("west upper", 20), ("East Lowr", 30), ("EAST UPPER", 40), ("Island", 5)]


@pytest.fixture(scope="module")
def built_template(tmp_path_factory):
    """A project with its frame built, made once and copied for each test."""
    tmp = tmp_path_factory.mktemp("tpl")
    p, d = write_country(tmp / "data")
    assert cli.main(new_args(tmp / "proj", p, d)) == 0
    assert cli.main(["frame", "build", "--project", str(tmp / "proj")]) == 0
    return tmp


@pytest.fixture
def folder(built_template, tmp_path):
    shutil.copytree(built_template, tmp_path / "t")
    # sources.tsv records the local GeoPackages by absolute path; point it at the copies.
    src = tmp_path / "t" / "proj" / "sources.tsv"
    src.write_text(src.read_text(encoding="utf-8").replace(str(built_template.resolve()),
                                                           str((tmp_path / "t").resolve())),
                   encoding="utf-8", newline="\n")
    toml = tmp_path / "t" / "proj" / "anora.toml"
    toml.write_text(toml.read_text(encoding="utf-8").replace(str(built_template.resolve()).replace("\\", "\\\\"),
                                                             str((tmp_path / "t").resolve()).replace("\\", "\\\\")),
                    encoding="utf-8", newline="\n")
    return tmp_path / "t" / "proj"


def pop_csv(path, rows=ROWS):
    path.write_text("district,pop\n" + "".join(f"{k},{v}\n" for k, v in rows), encoding="utf-8", newline="\n")
    return path


def add(capsys, folder, path, *extra):
    return run(capsys, "data", "add", str(path), "--project", str(folder), "--level", "2", "--key", "district",
               "--by", "name", *extra)


def test_add_with_an_unresolved_key_exits_1_and_writes_no_layer(folder, capsys, tmp_path):
    code, out, err = add(capsys, folder, pop_csv(tmp_path / "pop.csv"))
    assert code == 1, out + err
    assert "Dataset pop: pop.csv (csv, 5 rows" in out and "copied to build/sources/datasets/pop/pop.csv" in out
    assert "West Lower" in out and "exact_name" in out and "D1a West Lower" in out
    assert "Unresolved (1)" in out and "'East Lowr': unmatched; suggestions: D2b East Lower in Østprovins" in out
    assert 'anora data confirm pop "East Lowr" UNIT_ID' in out
    assert "FAIL: unmatched. Nothing was written to build/layers for pop." in out
    assert not (folder / "build" / "layers").exists()
    for rel in ("recipes/pop.toml", "matches/pop.tsv", "checks/pop.csv"):
        assert (folder / rel).is_file(), rel


def test_confirm_then_add_and_rebuild_write_the_expected_layer(folder, capsys, tmp_path):
    path = pop_csv(tmp_path / "pop.csv")
    assert add(capsys, folder, path)[0] == 1
    code, out, err = run(capsys, "data", "confirm", "pop", "East Lowr", "D2b", "--project", str(folder))
    assert code == 0, out + err
    assert "'East Lowr' confirmed as D2b East Lower" in out and "No key is unresolved: importing." in out
    assert "Layer written: build/layers/pop.parquet" in out
    code, out, err = add(capsys, folder, path)
    assert code == 0, out + err
    assert "confirmed" in out and "Unresolved" not in out
    expected = {"D1a": 10.0, "D1c": 20.0, "D2b": 30.0, "D2d": 40.0, "D2f": 5.0}
    layer = pd.read_parquet(folder / "build" / "layers" / "pop.parquet")
    assert dict(zip(layer["unit_id"], layer["pop"], strict=True)) == expected

    (folder / "build" / "layers" / "pop.parquet").unlink()
    code, out, err = run(capsys, "rebuild", "--project", str(folder))
    assert code == 0, out + err
    assert "All 7 checks passed" in out and "2 steps rebuilt, 0 up to date." in out
    layer = pd.read_parquet(folder / "build" / "layers" / "pop.parquet")
    assert dict(zip(layer["unit_id"], layer["pop"], strict=True)) == expected

    code, out, _ = run(capsys, "data", "list", "--project", str(folder))
    assert code == 0 and "pop: pop.csv (csv, 5 rows), level 2 by name; 1 confirmed, 4 exact_name; checks pass; " \
                          "layer written" in out
    code, out, _ = run(capsys, "status", "--project", str(folder))
    assert code == 0 and "dataset:pop: build/sources/datasets/pop/pop.csv: present, SHA-256 matches" in out


def test_rebuild_with_a_new_key_fails(folder, capsys, tmp_path):
    assert add(capsys, folder, pop_csv(tmp_path / "pop.csv"))[0] == 1
    assert run(capsys, "data", "reject", "pop", "East Lowr", "--project", str(folder))[0] == 0
    path = folder / "matches" / "pop.tsv"
    lines = path.read_text(encoding="utf-8").splitlines(keepends=True)
    path.write_text("".join(x for x in lines if not x.startswith("Island")), encoding="utf-8", newline="\n")
    code, out, err = run(capsys, "rebuild", "--project", str(folder))
    assert code == 1, out + err
    assert "new_keys" in out and "1 key not in the saved matches: 'Island'" in out
    assert not (folder / "build" / "layers" / "pop.parquet").exists()


def test_bad_verdicts_and_arguments_exit_2(folder, capsys, tmp_path):
    path = pop_csv(tmp_path / "pop.csv")
    assert add(capsys, folder, path)[0] == 1
    for argv, message in ((["data", "confirm", "pop", "East Lowr", "D9z"], "no unit 'D9z' at level 2"),
                          (["data", "confirm", "pop", "Nowhere", "D2b"], "no source key 'Nowhere'"),
                          (["data", "confirm", "nope", "x", "D2b"], "no dataset 'nope'"),
                          (["data", "add", str(path), "--level", "2", "--key", "missing"], "no key column 'missing'"),
                          (["data", "add", str(path), "--level", "7", "--key", "district"], "no level 7")):
        code, out, err = run(capsys, *argv, "--project", str(folder))
        assert code == 2 and message in err and "Traceback" not in out + err, (argv, out, err)


def test_data_list_without_datasets(folder, capsys):
    code, out, _ = run(capsys, "data", "list", "--project", str(folder))
    assert code == 0 and "No datasets yet" in out


def _files(root):
    return {f.relative_to(root).as_posix(): f.read_bytes() for f in sorted(root.rglob("*"))
            if f.is_file() and f.name != "log.lock"}


def test_discard_restore_and_retire(folder, capsys, tmp_path):
    # Decision 5: `anora data discard` moves an unused import to build/discarded/<date>/ (sources.tsv's line and the
    # build record with it), `anora data restore` puts every file back byte-identical; once a logged test used it,
    # discard is refused naming the test and `anora data retire` keeps it, the log still verifying.
    from anora.analysis.log import append, data_id_full
    rows = [r for r in ROWS if r[0] != "East Lowr"]
    assert add(capsys, folder, pop_csv(tmp_path / "pop.csv", rows))[0] == 0
    before = _files(folder)
    assert '"dataset:pop"' in before["build/graph.json"].decode() and b"dataset:pop\t" in before["sources.tsv"]
    code, out, err = run(capsys, "data", "discard", "pop", "--project", str(folder))
    assert code == 0, out + err
    assert "Discarded pop: 5 files moved to build/discarded/" in out and "anora data restore pop" in out
    assert not (folder / "recipes" / "pop.toml").exists() and b"dataset:pop" not in (folder / "sources.tsv").read_bytes()
    assert '"dataset:pop"' not in (folder / "build" / "graph.json").read_text(encoding="utf-8")
    code, out, _ = run(capsys, "rebuild", "--plan", "--project", str(folder))
    assert code == 0 and "dataset:pop" not in out
    code, out, _ = run(capsys, "data", "list", "--project", str(folder))
    assert "Discarded (`anora data restore KEY` puts one back): pop" in out
    kept = next((folder / "build" / "discarded").glob("*/pop/manifest.json")).parent.relative_to(folder).as_posix()
    code, out, err = run(capsys, "data", "restore", "pop", "--folder", "build/discarded/x/pop", "--project", str(folder))
    assert code == 2 and "no discarded dataset pop in build/discarded/x/pop" in err
    code, out, err = run(capsys, "data", "restore", "pop", "--folder", kept, "--project", str(folder))
    assert code == 0 and "Put back pop: 5 files" in out, out + err
    assert _files(folder) == before
    code, _, err = run(capsys, "data", "retire", "pop", "--project", str(folder))
    assert code == 2 and "discard it instead" in err

    full = data_id_full(folder, ["pop"])
    append(folder, {"id": "t-1", "spec": {"y": {"key": "pop", "tf": "none"}, "x": [], "c": []},
                    "dataId": full[:14], "dataIdFull": full})
    code, out, err = run(capsys, "data", "discard", "pop", "--project", str(folder))
    assert code == 2 and "logged test t-1 used it" in err and "anora data retire pop" in err
    code, out, err = run(capsys, "data", "retire", "pop", "--project", str(folder))
    assert code == 0 and "Retired pop: hidden from the pickers" in out, out + err
    code, out, _ = run(capsys, "data", "list", "--project", str(folder))
    assert "layer written; retired" in out
    assert run(capsys, "log", "verify", "--project", str(folder))[0] == 0
    code, out, _ = run(capsys, "data", "restore", "pop", "--project", str(folder))
    assert code == 0 and "Un-retired pop" in out
    assert not (folder / "recipes" / "retired.tsv").exists()
