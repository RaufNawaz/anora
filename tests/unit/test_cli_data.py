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


def _all_matched_csv(path, col="pop"):
    rows = [("West Lower", 10), ("West Upper", 20), ("East Lower", 30), ("East Upper", 40), ("Island", 5)]
    path.write_text(f"district,{col}\n" + "".join(f"{k},{v}\n" for k, v in rows), encoding="utf-8", newline="\n")
    return path


def test_level_is_taken_by_name_or_plural(folder, capsys, tmp_path):
    for i, level in enumerate(("district", "Districts")):
        code, out, err = run(capsys, "data", "add", str(_all_matched_csv(tmp_path / f"a{i}.csv", f"v{i}")),
                             "--project", str(folder), "--level", level, "--key", "district", "--by", "name")
        assert code == 0, out + err
        assert (folder / "build" / "layers" / f"a{i}.parquet").is_file()
    code, out, err = run(capsys, "data", "add", str(tmp_path / "a0.csv"), "--project", str(folder),
                         "--level", "tehsil", "--key", "district")
    assert code == 2 and "not a level of this project" in err and "2 district" in err


def test_a_variable_name_held_by_another_dataset_fails_the_import(folder, capsys, tmp_path):
    first = _all_matched_csv(tmp_path / "first.csv")
    assert add(capsys, folder, first)[0] == 0
    code, out, err = add(capsys, folder, _all_matched_csv(tmp_path / "second.csv"))
    assert code == 1, out + err
    assert "FAIL: variable_names." in out
    checks = pd.read_csv(folder / "checks" / "second.csv").set_index("check")
    assert checks.loc["variable_names", "result"] == "FAIL" and "pop (in first)" in checks.loc["variable_names", "detail"]
    assert not (folder / "build" / "layers" / "second.parquet").exists()
    # The same dataset added again is not a clash with itself.
    assert add(capsys, folder, first)[0] == 0


def test_codes_matched_by_name_get_a_hint(folder, capsys, tmp_path):
    path = tmp_path / "codes.csv"
    path.write_text("district,pop\nD1a,1\nD1c,2\nD2b,3\n", encoding="utf-8", newline="\n")
    code, out, err = add(capsys, folder, path)
    assert code == 1 and "add the file again with --by code" in out, out + err
    code, out, err = run(capsys, "data", "add", str(path), "--project", str(folder), "--level", "2",
                         "--key", "district", "--by", "code")
    assert code == 0, out + err
