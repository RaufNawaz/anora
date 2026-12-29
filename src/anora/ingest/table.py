"""Reading a dataset's table, and pinning the file in the project.

Formats: CSV (CRLF or LF line endings), Stata .dta (pandas.read_stata, value labels converted) and
Excel .xlsx (one sheet, the first unless one is named; pandas.read_excel with openpyxl).

A CSV is read in a `Dialect`: its encoding (UTF-8, with or without a byte-order mark; UTF-16 with
its byte-order mark; Windows-1252; Latin-1), its separator (comma, semicolon, tab) and its decimal
mark (point, or comma: "3,5" is 3.5, and a value cell holding a point is then not a number, since
"1.500" could be a thousand and a half). The default is UTF-8, commas and the decimal point; any
other reading is a named choice, stated by the person and recorded in the recipe (`sniff` proposes
one from the file and says what it found, for the preview; it never decides). A file the reading
asked for does not fit is refused with the byte or line that does not fit, and so is a file that
fits none: guessing an encoding could silently turn names into other names. Latin-1 and
Windows-1252 differ only in bytes 0x80-0x9F, control characters in Latin-1, so a Latin-1 file with
one is refused (it is Windows-1252, or another encoding).

An Excel sheet's first row is its header; a row with every cell empty is skipped (as a blank CSV
line is), and so is a column with neither a header nor a value. Text cells stay text (a code typed
as text keeps its leading zeros), number cells stay numbers. Dates and true/false cells are not
numbers: as values they are reported by row like any other cell that is not one.

The other kinds of file (`detect_kind`): GeoTIFF rasters (anora.ingest.raster) and polygons in a
GeoPackage, GeoJSON or zipped shapefile (anora.ingest.interpolate).

CSV cells are read as text, so a code keeps its leading zeros. A value cell is missing when it is
empty, "NA" or "." (Stata's missing); any other cell that is not a finite number is reported by its
row (rows numbered from 1, the header not counted), never dropped or coerced.

The file is copied into build/sources/datasets/<key>/<file name> (build/ is not tracked) and pinned
in sources.tsv under the key "dataset:<key>" with its SHA-256.
"""
from __future__ import annotations

import csv
import io
import math
import os
import re
import shutil
import struct
import warnings
import zipfile
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath

import numpy as np
import pandas as pd

from anora import fetch
from anora import project as proj
from anora.frame.model import SourceFile
from anora.frame.providers import as_id_strings

FORMATS = {".csv": "csv", ".dta": "dta", ".xlsx": "xlsx"}
RASTER_FORMATS = {".tif": "geotiff", ".tiff": "geotiff"}
POLYGON_FORMATS = {".gpkg": "gpkg", ".geojson": "geojson", ".zip": "shapefile_zip"}
MISSING_TOKENS = ("", "NA", ".")
KEY_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")
# A CSV's readings, each as the preview names it; the first of each is the default.
ENCODINGS = {"utf-8": "UTF-8", "utf-16": "UTF-16", "windows-1252": "Windows-1252", "latin-1": "Latin-1"}
DELIMITERS = {",": "commas", ";": "semicolons", "\t": "tabs"}
DECIMALS = {".": "decimal point", ",": "decimal comma"}
# Other spellings a person may type (the CLI): mapped to the names above.
ALIASES = {"utf8": "utf-8", "utf-8-sig": "utf-8", "utf16": "utf-16", "cp1252": "windows-1252", "1252": "windows-1252",
           "latin1": "latin-1", "iso-8859-1": "latin-1", "iso8859-1": "latin-1", "comma": ",", "semicolon": ";",
           "tab": "\t", "point": ".", "dot": ".", "period": "."}
UTF16_BOMS = (b"\xff\xfe", b"\xfe\xff")
SNIFF_LINES = 200                       # lines `sniff` reads to propose a separator and a decimal mark


class IngestError(proj.ProjectError):
    """A dataset cannot be read or imported as asked (reported as one line, exit code 2)."""


class FormatError(IngestError):
    """The file is not of the format its name says (a CSV named .xlsx, a damaged GeoTIFF)."""


def safe_filename(name: str) -> str:
    """The base name of an uploaded or given file name: any folder part ("../", "C:\\x\\") removed."""
    base = PurePosixPath(str(name).replace("\\", "/")).name.strip()
    if base in ("", ".", "..") or ":" in base:
        raise IngestError(f"{name!r} is not a usable file name")
    return base


def detect_format(name: str) -> str:
    """The table format ("csv", "dta", "xlsx") from the file name; IngestError for anything else."""
    ext = Path(name).suffix.lower()
    if ext not in FORMATS:
        raise IngestError(f"{Path(name).name}: the format {ext or '(no extension)'!r} is not read yet; "
                          f"Anora reads {', '.join(FORMATS)}")
    return FORMATS[ext]


def detect_kind(name: str) -> tuple[str, str]:
    """(kind, format) from the file name's extension: kind "table" (CSV, .dta, .xlsx; points are
    a table with coordinate columns), "raster" or "polygons"."""
    ext = Path(name).suffix.lower()
    for kind, formats in (("table", FORMATS), ("raster", RASTER_FORMATS), ("polygons", POLYGON_FORMATS)):
        if ext in formats:
            return kind, formats[ext]
    if ext == ".shp":
        raise IngestError(f"{Path(name).name}: a shapefile is several files; zip the .shp with its .shx, .dbf "
                          f"and .prj and give the .zip")
    every = [*FORMATS, *RASTER_FORMATS, *POLYGON_FORMATS]
    raise IngestError(f"{Path(name).name}: the format {ext or '(no extension)'!r} is not read yet; "
                      f"Anora reads {', '.join(every)}")


def dataset_key(name: str) -> str:
    """A key for file paths and URLs from a file name: lower case, letters, digits, "_" and "-"."""
    stem = Path(safe_filename(name)).stem.lower()
    key = re.sub(r"[^a-z0-9_-]+", "_", stem).strip("_-")[:64]
    return key or "dataset"


def check_key(key: str) -> str:
    """The key, unchanged, when it matches KEY_RE; IngestError otherwise. Keys become file and
    folder names, so this is what keeps them from reaching outside the project."""
    if not KEY_RE.match(key or ""):
        raise IngestError(f"dataset key {key!r}: use 1 to 64 lower-case letters, digits, '_' or '-', "
                          f"starting with a letter or digit")
    return key


# --------------------------------------------------------------------------- a CSV's dialect

@dataclass(frozen=True)
class Dialect:
    """How a CSV is read: encoding, separator, decimal mark (each a key of ENCODINGS, DELIMITERS, DECIMALS)."""

    encoding: str = "utf-8"
    delimiter: str = ","
    decimal: str = "."

    @property
    def is_default(self) -> bool:
        """True for UTF-8, commas and the decimal point: what every recipe before 0.2 was read in."""
        return self == DEFAULT_DIALECT

    def words(self) -> str:
        """The reading as the preview names it: "Windows-1252, separated by semicolons, decimal comma"."""
        return f"{ENCODINGS[self.encoding]}, separated by {DELIMITERS[self.delimiter]}, {DECIMALS[self.decimal]}"

    def recipe_fields(self) -> dict:
        """The recipe's [source] fields: each None (left out of the file) at its default, so a recipe read in the
        default dialect is written exactly as before these choices existed."""
        return {"encoding": None if self.encoding == "utf-8" else self.encoding,
                "delimiter": None if self.delimiter == "," else self.delimiter,
                "decimal": None if self.decimal == "." else self.decimal}


DEFAULT_DIALECT = Dialect()


def _choice(value, choices: dict, what: str):
    """`value` as a key of `choices` (an alias mapped), its default when None or ""; IngestError otherwise."""
    if value is None or value == "":
        return next(iter(choices))
    v = str(value)
    v = ALIASES.get(v.lower(), v.lower()) if v.strip() else v
    if v not in choices:
        named = ", ".join("tab" if k == "\t" else repr(k) for k in choices)
        raise IngestError(f"{what} {value!r} is not one Anora reads; it reads {named}")
    return v


def dialect_of(encoding=None, delimiter=None, decimal=None) -> Dialect:
    """A Dialect from a person's choices (None: the default of each); IngestError for one not offered, or for
    commas as both the separator and the decimal mark."""
    d = Dialect(_choice(encoding, ENCODINGS, "the encoding"), _choice(delimiter, DELIMITERS, "the separator"),
                _choice(decimal, DECIMALS, "the decimal mark"))
    if d.delimiter == "," and d.decimal == ",":
        raise IngestError("commas cannot be both the separator and the decimal mark; a file with a decimal comma is "
                          "separated by semicolons or tabs")
    return d


def _line_of(data: bytes, offset: int) -> int:
    """The line (from 1) holding byte `offset`."""
    return data[:offset].count(b"\n") + 1


def decode(data: bytes, name: str, encoding: str = "utf-8") -> str:
    """The bytes as text in `encoding` (a byte-order mark dropped); IngestError naming the first byte that does
    not fit, its line, and (for the default, UTF-8) the reading `sniff` finds, as a choice to state."""
    if encoding == "utf-16":
        if data[:2] not in UTF16_BOMS:
            raise IngestError(f"{name} has no UTF-16 byte-order mark, so it is not read as UTF-16 (without the mark "
                              f"its byte order is a guess)")
        try:
            return data.decode("utf-16")
        except UnicodeDecodeError as e:
            raise IngestError(f"{name} is not UTF-16: the bytes at offset {e.start} are not a character") from None
    if data[:2] in UTF16_BOMS:
        raise IngestError(f"{name} is UTF-16 (it starts with a UTF-16 byte-order mark); read it as UTF-16 "
                          f"(--encoding utf-16) or save it as UTF-8 CSV")
    nul = data.find(b"\x00")
    if nul >= 0:
        raise IngestError(f"{name} has a NUL byte on line {_line_of(data, nul)} (offset {nul}): it is not a text "
                          f"table, or it is UTF-16 without a byte-order mark")
    if encoding == "latin-1":
        c1 = next((i for i, b in enumerate(data) if 0x80 <= b <= 0x9F), None)
        if c1 is not None:
            raise IngestError(f"{name} is not Latin-1 text: byte 0x{data[c1]:02X} on line {_line_of(data, c1)} "
                              f"(offset {c1}) is a control character in Latin-1; Windows-1252 reads it as "
                              f"{_cp1252_char(data[c1])}")
        return data.decode("latin-1")
    codec = {"utf-8": "utf-8-sig", "windows-1252": "cp1252"}[encoding]
    try:
        return data.decode(codec)
    except UnicodeDecodeError as e:
        at = f"byte 0x{data[e.start]:02X} on line {_line_of(data, e.start)} (offset {e.start})"
        if encoding == "windows-1252":
            raise IngestError(f"{name} is not Windows-1252: {at} is not a character in Windows-1252") from None
        try:
            found = sniff(data, name)[0].encoding
            hint = (f"it reads as {ENCODINGS[found]}: choose that encoding (--encoding {found}) once its names in "
                    f"the preview read right, or save it as UTF-8 (in Excel: 'CSV UTF-8') and add it again")
        except IngestError as why:
            hint = str(why)
        raise IngestError(f"{name} is not UTF-8: {at} is not valid UTF-8; the file may be Latin-1 or "
                          f"Windows-1252: {hint}") from None


def _cp1252_char(b: int) -> str:
    """Byte `b` as Windows-1252 reads it, quoted, or "nothing" for its five unused bytes."""
    try:
        return repr(bytes([b]).decode("cp1252"))
    except UnicodeDecodeError:
        return "nothing (the byte is unused there too)"


def _fields(text: str, delimiter: str) -> list[list[str]]:
    """The first SNIFF_LINES rows of `text` split by `delimiter` (quotes honoured)."""
    rows = []
    for i, row in enumerate(csv.reader(io.StringIO(text), delimiter=delimiter)):
        if i >= SNIFF_LINES:
            break
        rows.append(row)
    return rows


_COMMA_NUMBER = re.compile(r"^\s*[+-]?\d+,\d+\s*$")
_GROUPED = re.compile(r"^[+-]?\d{1,3},\d{3}$")    # "1,234": a decimal comma, or a thousand and some
_POINT_NUMBER = re.compile(r"^\s*[+-]?\d*\.\d+\s*$")


def _filled(row: list[str]) -> int:
    """The row's length without its empty trailing fields, which read_table drops (a separator ending the row)."""
    n = len(row)
    while n and not row[n - 1].strip():
        n -= 1
    return n


def sniff(data: bytes, name: str) -> tuple[Dialect, str]:
    """(a proposed reading, the sentence saying what was found): for the preview, never applied unasked.

    Encoding: UTF-16 when the file starts with its byte-order mark; UTF-8 when every byte fits it;
    otherwise Windows-1252 when a byte 0x80-0x9F is one of its characters, else Latin-1 (the two read
    the file the same). IngestError, naming the byte, when none fits. Separator: of comma, semicolon
    and tab, the one that gives the header the most fields with every row (of the first SNIFF_LINES)
    no longer than it (empty trailing fields not counted, as read_table drops them); a comma when none
    gives two. Decimal mark: a comma when the separator is not and the value cells hold numbers such as
    "3,5" and none such as "3.5", unless every one could be a thousands separator ("1,234", named);
    otherwise a point."""
    if data[:2] in UTF16_BOMS:
        encoding, why = "utf-16", "a UTF-16 byte-order mark"
    else:
        if b"\x00" in data:
            decode(data, name)                           # refused, naming the NUL's line
        try:
            data.decode("utf-8-sig")
            encoding, why = "utf-8", "every byte valid UTF-8"
        except UnicodeDecodeError:
            c1 = [i for i, b in enumerate(data) if 0x80 <= b <= 0x9F]
            unused = [i for i in c1 if data[i] in (0x81, 0x8D, 0x8F, 0x90, 0x9D)]
            if unused:
                i = unused[0]
                raise IngestError(f"{name} fits none of the encodings Anora reads (UTF-8, UTF-16 with its byte-order "
                                  f"mark, Windows-1252, Latin-1): byte 0x{data[i]:02X} on line {_line_of(data, i)} "
                                  f"(offset {i}) is not valid UTF-8, is unused in Windows-1252 and is a control "
                                  f"character in Latin-1. Save it as UTF-8 and add it again") from None
            if c1:
                i = c1[0]
                encoding = "windows-1252"
                why = (f"not UTF-8; byte 0x{data[i]:02X} on line {_line_of(data, i)} is "
                       f"{_cp1252_char(data[i])} in Windows-1252 and a control character in Latin-1")
            else:
                encoding = "latin-1"
                why = "not UTF-8; no byte 0x80-0x9F, so Latin-1 and Windows-1252 read it the same"
    text = decode(data, name, encoding)
    best, most = ",", 1
    for d in DELIMITERS:
        rows = [r for r in _fields(text, d) if any(c.strip() for c in r)]
        if rows and len(rows[0]) > most and all(_filled(r) <= len(rows[0]) for r in rows):
            best, most = d, len(rows[0])
    decimal, seen = ".", ""
    if best != ",":
        cells = [c for r in _fields(text, best)[1:] for c in r]
        comma = [c.strip() for c in cells if _COMMA_NUMBER.match(c)]
        point = [c for c in cells if _POINT_NUMBER.match(c)]
        if comma and not point and all(_GROUPED.match(c) for c in comma):
            seen = (f" ({_n(len(comma), 'cell')} such as {comma[0]!r} could be a decimal comma or a thousands "
                    f"separator, so the decimal point is kept: choose the decimal comma if they are decimals)")
        elif comma and not point:
            decimal, seen = ",", f" ({_n(len(comma), 'cell')} such as {comma[0]!r} in the first {SNIFF_LINES} lines)"
    d = Dialect(encoding, best, decimal)
    sep = f"separated by {DELIMITERS[best]}" + (f" ({most} columns in the header)" if most > 1 else "")
    return d, (f"Read as {d.words()}: {ENCODINGS[encoding]} ({why}); {sep}; {DECIMALS[decimal]}{seen}.")


def _n(n: int, word: str) -> str:
    """ "1 cell", "3 cells"."""
    return f"{n:,} {word}{'' if n == 1 else 's'}"


# --------------------------------------------------------------------------- reading

def read_table(path, fmt: str | None = None, name: str | None = None, sheet: str | None = None,
               dialect: Dialect = DEFAULT_DIALECT) -> pd.DataFrame:
    """The table in `path`, every column as the file has it (CSV: all text, read in `dialect`). `sheet`:
    an Excel sheet's name (None: the first). Raises IngestError for an unreadable file, a CSV the
    dialect does not fit, an absent sheet, or duplicate or empty column names (FormatError: not the
    format named)."""
    path = Path(path)
    name = name or path.name
    fmt = fmt or detect_format(path.name)
    if fmt == "xlsx":
        return _read_xlsx(path, name, sheet)
    if fmt == "csv":
        text = decode(path.read_bytes(), name, dialect.encoding)
        sep = dialect.delimiter
        header = next(csv.reader(io.StringIO(text), delimiter=sep), None)
        if not header:
            raise IngestError(f"{name} is empty: no header row")
        if len(header) == 1:                                 # one column: the file may be separated otherwise
            other = [d for d in DELIMITERS if d != sep and d in header[0]]
            if other:
                raise IngestError(f"{name}: its header is one column holding {DELIMITERS[other[0]]}; it may be "
                                  f"separated by {DELIMITERS[other[0]]}: choose that separator "
                                  f"(--delimiter {'tab' if other[0] == chr(9) else other[0]})")
        names = [h.strip() for h in header]
        _check_names(names, name)
        # A row longer than the header: pandas would make the first column the index and shift every value one
        # column left. Empty extra fields (a trailing separator) are dropped; a value in one is refused.
        for i, row in enumerate(csv.reader(io.StringIO(text), delimiter=sep)):
            if len(row) > len(names) and any(c.strip() for c in row[len(names):]):
                raise IngestError(f"{name}: row {i + 1} has {len(row)} fields, the header {len(names)}; "
                                  "a value beyond the last named column has no column")
        try:
            with warnings.catch_warnings():                 # pandas warns of the empty extra fields dropped
                warnings.simplefilter("ignore", pd.errors.ParserWarning)
                df = pd.read_csv(io.StringIO(text), dtype=str, keep_default_na=False, na_filter=False,
                                 index_col=False, sep=sep)
        except (pd.errors.ParserError, pd.errors.EmptyDataError) as e:
            raise IngestError(f"{name} could not be read as CSV: {e}") from None
        df.columns = names
        return df.astype(object)
    if fmt == "dta":
        try:
            df = pd.read_stata(path)
        except (ValueError, KeyError, OSError, EOFError, struct.error) as e:  # what pandas raises for a malformed .dta
            raise IngestError(f"{name} could not be read as a Stata .dta file: {e}") from None
        _check_names([str(c) for c in df.columns], name)
        return df
    raise IngestError(f"{name}: unknown format {fmt!r}")


def sheet_names(path, name: str | None = None) -> list[str]:
    """An Excel workbook's sheets, in the workbook's order."""
    import openpyxl
    from openpyxl.utils.exceptions import InvalidFileException
    name = name or Path(path).name
    try:
        wb = openpyxl.load_workbook(path, read_only=True)
    except (zipfile.BadZipFile, InvalidFileException, KeyError, OSError, ValueError) as e:
        raise FormatError(f"{name} is not an Excel workbook (.xlsx): {e}") from None
    try:
        return list(wb.sheetnames)
    finally:
        wb.close()


def _blank_cell(v) -> bool:
    """True for None, NaN or a string of only whitespace."""
    return v is None or (isinstance(v, float) and math.isnan(v)) or (isinstance(v, str) and v.strip() == "")


def _header_text(v) -> str:
    """An Excel header cell as a column name; a number header 2020.0 reads "2020", as typed."""
    if _blank_cell(v):
        return ""
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return str(v).strip()


def _read_xlsx(path: Path, name: str, sheet: str | None) -> pd.DataFrame:
    """One sheet as a table (the module docstring's Excel rules); missing cells None."""
    sheets = sheet_names(path, name)
    if not sheets:
        raise IngestError(f"{name} has no sheet")
    if sheet is not None and sheet not in sheets:
        raise IngestError(f"{name} has no sheet {sheet!r}; its sheets are {', '.join(map(repr, sheets))}")
    try:
        raw = pd.read_excel(path, sheet_name=sheet or sheets[0], header=None, dtype=object, engine="openpyxl",
                            keep_default_na=False)   # "n/a", "NULL" stay text, as in a CSV
    except (ValueError, KeyError, OSError, zipfile.BadZipFile) as e:
        raise FormatError(f"{name} could not be read as an Excel workbook: {e}") from None
    raw = raw[[not all(_blank_cell(v) for v in row) for row in raw.itertuples(index=False)]]
    if raw.empty:
        raise IngestError(f"{name}, sheet {sheet or sheets[0]!r}, is empty: no header row")
    names = [_header_text(v) for v in raw.iloc[0]]
    body = raw.iloc[1:].reset_index(drop=True)
    keep = [i for i, n in enumerate(names) if n or not all(_blank_cell(v) for v in body.iloc[:, i])]
    names = [names[i] for i in keep]
    _check_names(names, f"{name} (sheet {sheet or sheets[0]!r})")
    df = body.iloc[:, keep].copy()
    df.columns = names
    return df.astype(object).where(df.notna(), None)


def _check_names(names: list[str], file: str) -> None:
    """IngestError for an empty column name or a name used twice (either would make a key ambiguous)."""
    if any(n == "" for n in names):
        raise IngestError(f"{file}: column {names.index('') + 1} has no name")
    seen, dup = set(), []
    for n in names:
        if n in seen and n not in dup:
            dup.append(n)
        seen.add(n)
    if dup:
        raise IngestError(f"{file}: the column {'name' if len(dup) == 1 else 'names'} "
                          f"{', '.join(repr(d) for d in dup)} appear{'s' if len(dup) == 1 else ''} more than "
                          f"once; every column needs its own name")


def key_strings(series: pd.Series) -> list[str | None]:
    """Key cells as text: whole numbers stay whole ("12", not "12.0"); blank cells are None."""
    return list(as_id_strings(series.reset_index(drop=True)))


def numeric_column(series: pd.Series, decimal: str = ".") -> tuple[pd.Series, list[tuple[int, str]]]:
    """(the values as floats, missing as NaN; [(row, cell text)] for every cell that is not a
    number). Rows are numbered from 1, the header not counted. `decimal` ",": a text cell's comma is
    its decimal mark ("3,5" is 3.5) and a cell holding a point is not a number (the module's docstring)."""
    s = series.reset_index(drop=True)
    if pd.api.types.is_numeric_dtype(s) and not pd.api.types.is_bool_dtype(s):
        values = s.astype(float)
        bad = [(i + 1, str(v)) for i, v in enumerate(values) if math.isinf(v)]
        return values.where(~values.isin([math.inf, -math.inf])), bad
    text = pd.Series(["" if v is None or (isinstance(v, float) and math.isnan(v)) else str(v).strip()
                      for v in s], dtype=object)
    missing = text.isin(MISSING_TOKENS)
    asked = text
    if decimal == ",":
        asked = pd.Series([None if "." in t else t.replace(",", ".", 1) if t.count(",") == 1 else t for t in text],
                          dtype=object)
    values = pd.to_numeric(asked.where(~missing, None), errors="coerce").astype(float)
    finite = np.isfinite(values)
    bad = [(int(i) + 1, text.iat[i]) for i in np.flatnonzero(~missing.to_numpy() & ~finite.to_numpy())]
    return values.where(finite), bad


def preview(df: pd.DataFrame, n: int = 20) -> list[list]:
    """The first `n` rows as JSON-ready lists (missing cells None)."""
    out = []
    for row in df.head(n).itertuples(index=False):
        out.append([None if v is None or (isinstance(v, float) and math.isnan(v)) or v is pd.NA
                    else (v if isinstance(v, int | float | str) else str(v)) for v in row])
    return out


# --------------------------------------------------------------------------- pinning the file

def source_key(key: str, role: str = "") -> str:
    """The dataset file's key in sources.tsv: "dataset:<key>", or "dataset:<key>:<role>"."""
    return proj.DATASET_SOURCE_PREFIX + key + (f":{role}" if role else "")


def register_source(project: proj.Project, key: str, path, filename: str | None = None,
                    role: str = "") -> SourceFile:
    """Copy `path` into build/sources/datasets/<key>/<file name> and record it in sources.tsv as
    "dataset:<key>" with its SHA-256 (replacing that key's earlier row). Returns the row.

    `role`: a second file of the same dataset ("polygons", "weights"), kept in
    datasets/<key>/<role>/ and recorded as "dataset:<key>:<role>"."""
    src = Path(path)
    if not src.is_file():
        raise IngestError(f"{src} does not exist")
    filename = safe_filename(filename or src.name)
    folder = project.datasets_dir / check_key(key) / (check_key(role) if role else "")
    dest = folder / filename
    digest = fetch.sha256_file(src)
    folder.mkdir(parents=True, exist_ok=True)
    if src.resolve() != dest.resolve() and not (dest.is_file() and fetch.sha256_file(dest) == digest):
        tmp = dest.with_name(dest.name + ".part")
        shutil.copyfile(src, tmp)
        os.replace(tmp, dest)
    for other in folder.iterdir():       # an earlier version of this dataset under another name
        if other.is_file() and other.name != dest.name:
            other.unlink()
    rows = proj.read_sources(project) if project.sources_path.is_file() else []
    # The same bytes added again keep their first `fetched` date, so sources.tsv only changes when the file does.
    prev = next((s for s in rows if s.key == source_key(key, role)), None)
    row = SourceFile(key=source_key(key, role), url="", path=dest, sha256=digest,
                     fetched=prev.fetched if prev is not None and prev.sha256 == digest
                     else datetime.now(UTC).replace(microsecond=0).isoformat(),
                     publisher="", licence="", note=f"dataset {key}{f' ({role})' if role else ''}: {filename}, "
                                                    f"supplied by the user")
    rows = [s for s in rows if s.key != row.key] + [row]
    proj.write_sources(project, rows)
    return row
