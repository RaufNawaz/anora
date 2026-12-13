"""Excel (.xlsx) tables (anora.ingest.table): sheets, text keys keeping their leading zeros, numbers
as numbers, the same checks as a CSV; and `anora data add` on a workbook (test_cli_data's country)."""
from __future__ import annotations

import datetime as dt

import openpyxl
import pandas as pd
import pytest
from test_cli import run
from test_cli_data import built_template, folder  # noqa: F401 - fixtures

from anora.ingest.table import FormatError, IngestError, key_strings, numeric_column, read_table, sheet_names


def workbook(path, sheets: dict[str, list[list]]):
    wb = openpyxl.Workbook()
    wb.remove(wb.active)
    for name, rows in sheets.items():
        ws = wb.create_sheet(name)
        for r in rows:
            ws.append(r)
    wb.save(path)
    return path


def test_first_sheet_by_default_text_keys_and_numbers(tmp_path):
    path = workbook(tmp_path / "t.xlsx", {
        "Notes": [["code", "name", "pop"], ["001", "São Paulo", 10], [None, None, None], ["002", "Zürich", 2.5],
                  [12, "twelve", None]],
        "Other": [["x"], [1]]})
    assert sheet_names(path) == ["Notes", "Other"]
    df = read_table(path)
    assert list(df.columns) == ["code", "name", "pop"] and len(df) == 3        # the empty row is skipped
    assert key_strings(df["code"]) == ["001", "002", "12"]                      # leading zeros kept; 12 not "12.0"
    values, bad = numeric_column(df["pop"])
    assert bad == [] and values.iloc[0] == 10.0 and values.iloc[1] == 2.5 and pd.isna(values.iloc[2])
    assert list(read_table(path, sheet="Other").columns) == ["x"]


def test_cells_that_are_not_numbers_and_bad_headers(tmp_path):
    path = workbook(tmp_path / "t.xlsx", {"S": [["code", "v", None], ["a", dt.datetime(2020, 1, 2), None],
                                                ["b", "n/a", None], ["c", True, None]]})
    df = read_table(path)
    assert list(df.columns) == ["code", "v"]                    # a column with no header and no value is skipped
    _, bad = numeric_column(df["v"])
    assert [r for r, _ in bad] == [1, 2, 3]                     # a date, text and true/false: reported by row
    with pytest.raises(IngestError, match=r"sheet 'S'\): the column name 'v' appears more than once"):
        read_table(workbook(tmp_path / "d.xlsx", {"S": [["code", "v", "v"], ["a", 1, 2]]}))
    with pytest.raises(IngestError, match="column 2 has no name"):
        read_table(workbook(tmp_path / "e.xlsx", {"S": [["code", None], ["a", 1]]}))
    with pytest.raises(IngestError, match=r"has no sheet 'Nope'; its sheets are 'S'"):
        read_table(path, sheet="Nope")
    with pytest.raises(IngestError, match="is empty"):
        read_table(workbook(tmp_path / "f.xlsx", {"S": []}))


def test_a_file_that_is_not_a_workbook(tmp_path):
    (tmp_path / "x.xlsx").write_bytes(b"code,pop\n1,2\n")
    with pytest.raises(FormatError, match=r"x\.xlsx is not an Excel workbook"):
        read_table(tmp_path / "x.xlsx")


def test_cli_adds_a_sheet_and_rebuild_replays_it(folder, capsys, tmp_path):  # noqa: F811
    path = workbook(tmp_path / "pop.xlsx", {
        "readme": [["this sheet is notes"]],
        "data": [["district", "pop"], ["West Lower", 10], ["West Upper", 20], ["East Lower", 30],
                 ["East Upper", 40], ["Island", "5"]]})
    code, out, err = run(capsys, "data", "add", str(path), "--project", str(folder), "--level", "2", "--key", "district",
                         "--sheet", "data")
    assert code == 0, out + err
    assert "Dataset pop: pop.xlsx (xlsx, sheet 'data', 5 rows" in out
    expected = {"D1a": 10.0, "D1c": 20.0, "D2b": 30.0, "D2d": 40.0, "D2f": 5.0}
    layer = pd.read_parquet(folder / "build" / "layers" / "pop.parquet")
    assert dict(zip(layer["unit_id"], layer["pop"], strict=True)) == expected
    assert 'sheet = "data"' in (folder / "recipes" / "pop.toml").read_text(encoding="utf-8")
    (folder / "build" / "layers" / "pop.parquet").unlink()
    code, out, err = run(capsys, "rebuild", "--project", str(folder))
    assert code == 0, out + err
    layer = pd.read_parquet(folder / "build" / "layers" / "pop.parquet")
    assert dict(zip(layer["unit_id"], layer["pop"], strict=True)) == expected
    code, out, err = run(capsys, "data", "add", str(path), "--project", str(folder), "--level", "2", "--key", "district")
    assert code == 0 and "sheet 'data'" in out, out + err              # the same workbook again keeps its sheet
    workbook(path, {"readme": [["notes, changed"]], "data": [["district", "pop"], ["West Lower", 11]]})
    code, out, err = run(capsys, "data", "add", str(path), "--project", str(folder), "--level", "2", "--key", "district")
    assert code == 2 and "has no key column 'district'" in err          # a new workbook: the first sheet
