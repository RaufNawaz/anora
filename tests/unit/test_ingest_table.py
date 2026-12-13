"""Reading a dataset's table (anora.ingest.table): encodings, line endings, .dta, bad cells, names."""
from __future__ import annotations

import pandas as pd
import pytest

from anora import project as proj
from anora.ingest.table import (
    IngestError,
    dataset_key,
    numeric_column,
    read_table,
    register_source,
    safe_filename,
)


def write(path, data: bytes):
    path.write_bytes(data)
    return path


def test_utf8_with_and_without_bom_and_crlf(tmp_path):
    text = "code,name,pop\n001,São Paulo,10\n002,Zürich,20\n"
    plain = read_table(write(tmp_path / "a.csv", text.encode("utf-8")))
    bom = read_table(write(tmp_path / "b.csv", b"\xef\xbb\xbf" + text.encode("utf-8")))
    crlf = read_table(write(tmp_path / "c.csv", b"\xef\xbb\xbf" + text.replace("\n", "\r\n").encode("utf-8")))
    for df in (plain, bom, crlf):
        assert list(df.columns) == ["code", "name", "pop"]          # no BOM left in the first name
        assert list(df["code"]) == ["001", "002"]                   # codes keep their leading zeros
        assert list(df["name"]) == ["São Paulo", "Zürich"]
        assert list(df["pop"]) == ["10", "20"]                      # no "\r" left on the last column


def test_a_file_that_is_not_utf8_is_refused_naming_the_byte(tmp_path):
    path = write(tmp_path / "latin.csv", "code,name\n1,São Paulo\n".encode("cp1252"))
    with pytest.raises(IngestError, match=r"latin\.csv is not UTF-8: byte 0xE3 on line 2.*Latin-1"):
        read_table(path)
    path = write(tmp_path / "wide.csv", "code,name\n1,x\n".encode("utf-16"))
    with pytest.raises(IngestError, match="UTF-16"):
        read_table(path)


def test_dta_round_trip(tmp_path):
    src = pd.DataFrame({"code": ["01", "02", "03"], "name": ["São Paulo", "b", "c"],
                        "pop": [1.5, None, 3.0], "n": [3, 4, 5]})
    path = tmp_path / "t.dta"
    src.to_stata(path, write_index=False)
    df = read_table(path)
    assert list(df.columns) == ["code", "name", "pop", "n"]
    assert list(df["code"]) == ["01", "02", "03"] and df["name"].iloc[0] == "São Paulo"
    values, bad = numeric_column(df["pop"])
    assert bad == [] and values.iloc[0] == 1.5 and pd.isna(values.iloc[1])
    assert list(numeric_column(df["n"])[0]) == [3.0, 4.0, 5.0]


def test_non_numeric_cells_reported_with_their_row():
    values, bad = numeric_column(pd.Series(["1", " 2.5 ", "", "NA", ".", "n/a", "1,234", "1e3", "inf"],
                                           dtype=object))
    assert bad == [(6, "n/a"), (7, "1,234"), (9, "inf")]            # rows from 1, the header not counted
    assert values.iloc[0] == 1.0 and values.iloc[1] == 2.5 and values.iloc[7] == 1000.0
    assert values.iloc[2:6].isna().all()                            # missing stays missing, never 0


def test_duplicate_and_empty_column_names(tmp_path):
    with pytest.raises(IngestError, match="'pop' appears more than once"):
        read_table(write(tmp_path / "d.csv", b"code,pop,pop\n1,2,3\n"))
    with pytest.raises(IngestError, match="column 2 has no name"):
        read_table(write(tmp_path / "e.csv", b"code,,pop\n1,2,3\n"))


def test_formats_and_names():
    with pytest.raises(IngestError, match="'.sav' is not read yet"):     # .xlsx is read since 2 December 2026
        read_table("x.sav")
    assert safe_filename("../../etc/pop.csv") == "pop.csv"
    assert safe_filename("C:\\Users\\x\\pop.csv") == "pop.csv"
    for bad in ("..", "", "C:"):
        with pytest.raises(IngestError):
            safe_filename(bad)
    assert dataset_key("Census 2017 (final).CSV") == "census_2017_final"


def test_register_source_copies_and_pins(tmp_path):
    p = proj.Project(folder=tmp_path / "p", country="XXX", country_name="Testland", provider="local",
                     provider_version="test", licence="none", redistributable=True, crs="EPSG:4326", h3_res=5,
                     h3_parent_res=4, cell_cap=1000, level_names={0: "country"}, level_names_plural={0: "countries"})
    p.save()
    src = write(tmp_path / "pop.csv", b"code,v\n1,2\n")
    row = register_source(p, "pop", src)
    assert row.path == p.datasets_dir / "pop" / "pop.csv" and row.path.read_bytes() == src.read_bytes()
    (back,) = proj.read_sources(p)
    assert back.key == "dataset:pop" and back.sha256 == row.sha256 and proj.is_dataset_source(back)
    assert (p.folder / "sources.tsv").read_text(encoding="utf-8").splitlines()[1].split("\t")[2] == \
        "build/sources/datasets/pop/pop.csv"                        # relative, "/" on every system
    write(src, b"code,v\n1,3\n")
    again = register_source(p, "pop", src)                          # a new version replaces the row
    assert [s.sha256 for s in proj.read_sources(p)] == [again.sha256] != [row.sha256]


def test_register_source_from_many_threads_loses_no_row(tmp_path):
    """sources.tsv is read, changed and rewritten: eight threads at once each keep their row."""
    import threading
    p = proj.Project(folder=tmp_path / "p", country="XXX", country_name="Testland", provider="local",
                     provider_version="test", licence="none", redistributable=True, crs="EPSG:4326", h3_res=5,
                     h3_parent_res=4, cell_cap=1000, level_names={0: "country"}, level_names_plural={0: "countries"})
    p.save()
    src = write(tmp_path / "x.csv", b"a,b\n1,2\n")
    errors = []

    def go(k):
        try:
            register_source(p, k, src, "x.csv")
        except Exception as e:      # noqa: BLE001 - a torn read is a failure too
            errors.append(repr(e))

    keys = [f"k{t}_{i}" for t in range(5) for i in range(8)]
    for t in range(5):
        threads = [threading.Thread(target=go, args=(k,)) for k in keys[t * 8:(t + 1) * 8]]
        [th.start() for th in threads]
        [th.join() for th in threads]
    assert errors == []
    assert {s.key for s in proj.read_sources(p)} == {f"dataset:{k}" for k in keys}


def test_a_trailing_comma_on_the_rows_shifts_nothing(tmp_path):
    df = read_table(write(tmp_path / "t.csv", b"id,val\n007,5,\n008,6,\n"))
    assert list(df["id"]) == ["007", "008"] and list(df["val"]) == ["5", "6"]
    with pytest.raises(IngestError, match="row 2 has 3 fields, the header 2"):
        read_table(write(tmp_path / "u.csv", b"id,val\n007,5,9\n"))
