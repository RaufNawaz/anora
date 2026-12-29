"""Reading a dataset's table (anora.ingest.table): encodings, separators and decimal marks (a test per choice, a
file that fits none, and a rebuild from the recipe giving the same layer), line endings, .dta, bad cells, names."""
from __future__ import annotations

import pandas as pd
import pytest
from test_cli import run
from test_cli_data import built_template, folder  # noqa: F401 - fixtures

from anora import project as proj
from anora.ingest import points
from anora.ingest import recipe as rc
from anora.ingest.table import (
    DEFAULT_DIALECT,
    Dialect,
    IngestError,
    dataset_key,
    dialect_of,
    numeric_column,
    read_table,
    register_source,
    safe_filename,
    sniff,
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


def test_a_trailing_comma_on_the_rows_shifts_nothing(tmp_path):
    df = read_table(write(tmp_path / "t.csv", b"id,val\n007,5,\n008,6,\n"))
    assert list(df["id"]) == ["007", "008"] and list(df["val"]) == ["5", "6"]
    with pytest.raises(IngestError, match="row 2 has 3 fields, the header 2"):
        read_table(write(tmp_path / "u.csv", b"id,val\n007,5,9\n"))


# --------------------------------------------------------------------------- separators, decimal marks, encodings
# One test per named choice: each reads its file only when chosen, and `sniff` names it for the preview.

def test_semicolons(tmp_path):
    path = write(tmp_path / "s.csv", b"code;name;pop\n001;Lahore, City;10\n002;Multan;20\n")
    df = read_table(path, dialect=Dialect(delimiter=";"))
    assert list(df.columns) == ["code", "name", "pop"] and list(df["name"]) == ["Lahore, City", "Multan"]
    assert list(df["code"]) == ["001", "002"]
    d, found = sniff(path.read_bytes(), "s.csv")
    assert d == Dialect(delimiter=";") and "separated by semicolons (3 columns in the header)" in found


def test_the_default_reading_of_a_semicolon_file_names_the_choice(tmp_path):
    path = write(tmp_path / "s.csv", b"code;pop\n1;2\n")
    with pytest.raises(IngestError, match=r"header is one column holding semicolons.*--delimiter ;"):
        read_table(path)


def test_tabs(tmp_path):
    path = write(tmp_path / "t.csv", b"code\tname\tpop\r\n001\tS\xc3\xa3o Paulo\t1.5\r\n")
    df = read_table(path, dialect=dialect_of(delimiter="tab"))
    assert list(df.columns) == ["code", "name", "pop"] and df["name"].iloc[0] == "São Paulo"
    assert list(df["pop"]) == ["1.5"]                                         # no "\r" left
    d, found = sniff(path.read_bytes(), "t.csv")
    assert d == Dialect(delimiter="\t") and "separated by tabs" in found and "decimal point" in found
    with pytest.raises(IngestError, match="one column holding tabs"):
        read_table(path)


def test_decimal_comma(tmp_path):
    path = write(tmp_path / "d.csv", b"code;pop;rate\n1;3,5;12\n2;-0,25;7,0\n3;NA;\n")
    dialect = dialect_of(delimiter=";", decimal="comma")
    df = read_table(path, dialect=dialect)
    values, bad = numeric_column(df["pop"], decimal=dialect.decimal)
    assert bad == [] and values.iloc[0] == 3.5 and values.iloc[1] == -0.25 and pd.isna(values.iloc[2])
    assert list(numeric_column(df["rate"], decimal=",")[0].iloc[:2]) == [12.0, 7.0]
    # Under a decimal comma a point is not a decimal mark ("1.500" could be a thousand and a half): reported.
    _, bad = numeric_column(pd.Series(["1.5", "1.234,5", "1,2,3", "2,5"], dtype=object), decimal=",")
    assert bad == [(1, "1.5"), (2, "1.234,5"), (3, "1,2,3")]
    _, bad = numeric_column(df["pop"])                                       # read with a point, "3,5" is no number
    assert bad == [(1, "3,5"), (2, "-0,25")]
    d, found = sniff(path.read_bytes(), "d.csv")
    assert d == dialect and "decimal comma (3 cells such as '3,5'" in found
    with pytest.raises(IngestError, match="commas cannot be both the separator and the decimal mark"):
        dialect_of(decimal=",")


def test_latin1(tmp_path):
    text = "code,name\n1,São Paulo\n2,Zürich\n"
    path = write(tmp_path / "l.csv", text.encode("latin-1"))
    with pytest.raises(IngestError, match=r"is not UTF-8: byte 0xE3 on line 2.*it reads as Latin-1: choose that "
                                          r"encoding \(--encoding latin-1\)"):
        read_table(path)                                                      # the default is UTF-8: never guessed
    df = read_table(path, dialect=dialect_of(encoding="latin-1"))
    assert list(df["name"]) == ["São Paulo", "Zürich"]
    d, found = sniff(path.read_bytes(), "l.csv")
    assert d == Dialect(encoding="latin-1") and "Latin-1 and Windows-1252 read it the same" in found


def test_windows_1252(tmp_path):
    text = "code,name\n1,“Ville” Saint-Étienne – 5 €\n"
    path = write(tmp_path / "w.csv", text.encode("cp1252"))
    df = read_table(path, dialect=dialect_of(encoding="cp1252"))
    assert df["name"].iloc[0] == "“Ville” Saint-Étienne – 5 €"
    d, found = sniff(path.read_bytes(), "w.csv")
    assert d == Dialect(encoding="windows-1252") and "byte 0x93 on line 2 is '“' in Windows-1252" in found
    # Read as Latin-1, 0x93 would be a control character: refused, naming it, never read as one.
    with pytest.raises(IngestError, match=r"not Latin-1 text: byte 0x93 on line 2 .* Windows-1252 reads it as '“'"):
        read_table(path, dialect=dialect_of(encoding="latin-1"))


def test_utf16(tmp_path):
    text = "code,name\n1,São Paulo\n"
    path = write(tmp_path / "u.csv", text.encode("utf-16"))                  # with its byte-order mark
    with pytest.raises(IngestError, match="UTF-16"):
        read_table(path)
    df = read_table(path, dialect=dialect_of(encoding="utf-16"))
    assert list(df.columns) == ["code", "name"] and df["name"].iloc[0] == "São Paulo"
    assert sniff(path.read_bytes(), "u.csv")[0] == Dialect(encoding="utf-16")
    bare = write(tmp_path / "v.csv", text.encode("utf-16-le"))               # no mark: the byte order is a guess
    with pytest.raises(IngestError, match="has no UTF-16 byte-order mark"):
        read_table(bare, dialect=dialect_of(encoding="utf-16"))
    with pytest.raises(IngestError, match="NUL byte on line 1"):
        sniff(bare.read_bytes(), "v.csv")


def test_a_file_that_fits_no_encoding_is_refused_with_the_reason(tmp_path):
    data = b"code,name\n1,caf\xe9 \x81\n"                                 # 0x81: unused in Windows-1252
    with pytest.raises(IngestError, match=r"fits none of the encodings Anora reads .* byte 0x81 on line 2"):
        sniff(data, "x.csv")
    path = write(tmp_path / "x.csv", data)
    with pytest.raises(IngestError, match="fits none of the encodings"):
        read_table(path)                                                      # the default's refusal says so too
    with pytest.raises(IngestError, match=r"not Windows-1252: byte 0x81 on line 2"):
        read_table(path, dialect=dialect_of(encoding="windows-1252"))
    with pytest.raises(IngestError, match="control character in Latin-1"):
        read_table(path, dialect=dialect_of(encoding="latin-1"))
    with pytest.raises(IngestError, match="the encoding 'utf-7' is not one Anora reads"):
        dialect_of(encoding="utf-7")


def test_the_default_dialect_and_its_recipe_fields():
    assert dialect_of() == DEFAULT_DIALECT and DEFAULT_DIALECT.is_default
    assert DEFAULT_DIALECT.recipe_fields() == {"encoding": None, "delimiter": None, "decimal": None}
    d = dialect_of("windows-1252", "semicolon", ",")
    assert d.recipe_fields() == {"encoding": "windows-1252", "delimiter": ";", "decimal": ","}
    assert d.words() == "Windows-1252, separated by semicolons, decimal comma"


# --------------------------------------------------------------------------- the reading in the recipe, and a rebuild
# test_cli_data's country: districts West Lower (D1a), West Upper (D1c), East Lower (D2b), East Upper (D2d), Island (D2f).
NAMES = {"West Lower": "D1a", "West Upper": "D1c", "East Lower": "D2b", "East Upper": "D2d", "Island": "D2f"}


def _rebuilt_same(p, key):
    """The layer's bytes before and after a rebuild from the recipe (the layer removed first)."""
    layer = rc.layer_path(p, key)
    before = layer.read_bytes()
    layer.unlink()
    res = rc.replay(p, key) if rc.read_recipe(p, key).kind == "table" else points.replay(p, rc.read_recipe(p, key))
    assert not res.failed, res.checks
    return before, layer.read_bytes()


@pytest.mark.parametrize(("encoding", "delimiter", "decimal", "codec"), [
    ("windows-1252", ";", ",", "cp1252"), ("latin-1", "\t", ",", "latin-1"), ("utf-16", ";", ".", "utf-16")])
def test_each_reading_is_recorded_and_a_rebuild_gives_the_same_layer(folder, tmp_path, encoding, delimiter,  # noqa: F811
                                                                    decimal, codec):
    p = proj.load(folder)
    rows = [("West Lower", "1,5"), ("West Upper", "2,25"), ("East Lower", "3"), ("East Upper", "4,75"), ("Island", "5")]
    if decimal == ".":
        rows = [(k, v.replace(",", ".")) for k, v in rows]
    text = f"district{delimiter}note{delimiter}pop\n" + "".join(f"{k}{delimiter}é “x”{delimiter}{v}\n" if codec == "cp1252"
                                                              else f"{k}{delimiter}é{delimiter}{v}\n" for k, v in rows)
    path = write(tmp_path / "pop.csv", text.encode(codec))
    with pytest.raises(IngestError):                                         # the default reading does not fit
        rc.add_dataset(p, path, key="pop", level=2, key_column="district", by="name", columns=["pop"])
    res = rc.add_dataset(p, path, key="pop", level=2, key_column="district", by="name", columns=["pop"],
                         encoding=encoding, delimiter=delimiter, decimal=decimal)
    assert not res.failed, res.checks
    layer = pd.read_parquet(rc.layer_path(p, "pop"))
    assert dict(zip(layer["unit_id"], layer["pop"], strict=True)) == \
        {NAMES[k]: float(v.replace(",", ".")) for k, v in rows}
    toml = rc.recipe_path(p, "pop").read_text(encoding="utf-8")
    assert f'encoding = "{encoding}"' in toml and ('delimiter = "\\t"' if delimiter == "\t" else f'delimiter = "{delimiter}"') in toml
    assert (f'decimal = "{decimal}"' in toml) == (decimal == ",")
    r = rc.read_recipe(p, "pop")
    assert (r.dialect.encoding, r.dialect.delimiter, r.dialect.decimal) == (encoding, delimiter, decimal)
    before, after = _rebuilt_same(p, "pop")
    assert before == after
    # A review of its own file (no reading given) keeps the recorded one.
    again = rc.add_dataset(p, rc.source_path(p, r), key="pop", level=2, key_column="district", by="name", columns=["pop"])
    assert not again.failed and rc.recipe_path(p, "pop").read_text(encoding="utf-8") == toml


def test_an_old_recipe_rebuilds_byte_identically(folder, tmp_path):  # noqa: F811
    """A recipe read in the default reading (every recipe written before 0.2) gains no field and rebuilds the same."""
    p = proj.load(folder)
    path = write(tmp_path / "pop.csv", b"district,pop\nWest Lower,1.5\nWest Upper,2\nIsland,3\n")
    rc.add_dataset(p, path, key="pop", level=2, key_column="district", by="name")
    toml = rc.recipe_path(p, "pop").read_text(encoding="utf-8")
    assert "encoding" not in toml and "delimiter" not in toml and "decimal" not in toml
    assert rc.read_recipe(p, "pop").dialect == DEFAULT_DIALECT
    rc.write_recipe(p, rc.read_recipe(p, "pop"))                             # read and written back: the same bytes
    assert rc.recipe_path(p, "pop").read_text(encoding="utf-8") == toml
    before, after = _rebuilt_same(p, "pop")
    assert before == after


def test_points_in_a_semicolon_file_with_decimal_commas(folder, tmp_path):  # noqa: F811
    p = proj.load(folder)
    frame = gpd_centroids(folder)
    text = "id;lat;lon\n" + "".join(f"{i};{y:.4f};{x:.4f}\n".replace(".", ",") for i, (x, y) in enumerate(frame))
    path = write(tmp_path / "pts.csv", text.encode())
    res = points.add_points(p, path, key="pts", lat="lat", lon="lon", delimiter=";", decimal=",")
    assert not res.failed, res.checks
    r = rc.read_recipe(p, "pts")
    assert r.dialect == Dialect(delimiter=";", decimal=",")
    before, after = _rebuilt_same(p, "pts")
    assert before == after


def gpd_centroids(project_folder):
    """(lon, lat) of a point inside each district of the frame."""
    from anora.frame.io import read_frame
    f = read_frame(project_folder / "build" / "frame")
    u = f.units[f.units.level == 2]
    pts = u.geometry.to_crs(4326).representative_point() if u.crs is not None else u.geometry.representative_point()
    return [(pt.x, pt.y) for pt in pts]


def test_cli_states_the_reading(folder, capsys, tmp_path):  # noqa: F811
    path = write(tmp_path / "pop.csv", "district;pop\nWest Lower;1,5\nÎsland;3,25\n".encode("cp1252"))
    args = ("data", "add", str(path), "--project", str(folder), "--level", "2", "--key", "district", "--columns", "pop")
    code, _, err = run(capsys, *args)
    assert code == 2 and "is not UTF-8" in err and "--encoding windows-1252" not in err and "--encoding latin-1" in err
    code, out, err = run(capsys, *args, "--encoding", "latin-1", "--delimiter", "semicolon", "--decimal", "comma")
    assert "Dataset pop: pop.csv (csv, 2 rows" in out and "Îsland" in out, out + err       # its name read right
    assert code == 0 and pd.read_parquet(folder / "build" / "layers" / "pop.parquet")["pop"].tolist() == [1.5, 3.25]
    r = rc.read_recipe(proj.load(folder), "pop")
    assert r.dialect == Dialect("latin-1", ";", ",")
    code, _, err = run(capsys, *args, "--encoding", "ebcdic")
    assert code == 2 and "the encoding 'ebcdic' is not one Anora reads" in err


# --------------------------------------------------------------------------- review findings on 0.2 SEPARATORS

def test_sniff_reads_past_a_trailing_separator_as_read_table_does(tmp_path):
    """Excel's exports end each row in a separator: read_table drops the empty field, so sniff must not count it."""
    for data, d in ((b"code;val\nA;3,5;\nB;4,5;\n", Dialect(delimiter=";", decimal=",")),
                    (b"code\tval\nA\t3,5\t\nB\t4,5\t\n", Dialect(delimiter="\t", decimal=","))):
        assert sniff(data, "t.csv")[0] == d
        df = read_table(write(tmp_path / "t.csv", data), dialect=d)
        assert list(df.columns) == ["code", "val"] and list(df["val"]) == ["3,5", "4,5"]
    assert sniff(b"code;val\nA;3;9\n", "t.csv")[0].delimiter == ","     # a value past the header still rules it out


def test_sniff_keeps_the_point_when_a_comma_could_group_thousands():
    """ "1,234" is a thousand and some under a point, 1.234 under a decimal comma: never proposed, the doubt named."""
    d, found = sniff(b"code;val\nA;1,234\nB;2,500\n", "t.csv")
    assert d == Dialect(delimiter=";") and "could be a decimal comma or a thousands separator" in found
    assert "'1,234'" in found
    d, found = sniff(b"code;val\nA;1,234\nB;2,5\n", "t.csv")                  # one cell reads only as a decimal comma
    assert d == Dialect(delimiter=";", decimal=",") and "decimal comma (2 cells" in found


def test_a_reading_is_refused_for_a_file_that_is_not_a_csv(folder, tmp_path):  # noqa: F811
    p = proj.load(folder)
    assert rc.reading(p, "x", tmp_path / "x.xlsx", "xlsx") == DEFAULT_DIALECT
    with pytest.raises(IngestError, match=r"x\.xlsx is xlsx, not a CSV: an encoding, separator or decimal mark is "
                                          r"read only for a CSV"):
        rc.reading(p, "x", tmp_path / "x.xlsx", "xlsx", "latin-1", None, None)


def test_cli_refuses_a_reading_for_a_kind_that_reads_none(folder, capsys, tmp_path):  # noqa: F811
    tif = write(tmp_path / "grid.tif", b"not read")
    code, _, err = run(capsys, "data", "add", str(tif), "--project", str(folder), "--delimiter", ";")
    assert code == 2 and "grid.tif is read as raster; --delimiter belong to another kind of import" in err
