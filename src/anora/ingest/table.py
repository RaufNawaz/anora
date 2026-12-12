"""Reading a dataset's table, and pinning the file in the project.

Formats: CSV in UTF-8 (with or without a byte-order mark; CRLF or LF line endings), Stata .dta
(pandas.read_stata, value labels converted) and Excel .xlsx (one sheet, the first unless one is
named; pandas.read_excel with openpyxl). A CSV in any other encoding is refused with the byte that
is not UTF-8 named: guessing an encoding could silently turn names into other names.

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
import hashlib
import io
import json
import math
import os
import re
import shutil
import struct
import tempfile
import warnings
import zipfile
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath
from urllib.parse import unquote, urlparse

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
URL_MAX_BYTES = 2 << 30          # `anora data add URL`: 2 GiB, a large raster; the server passes its own body cap
URL_DEADLINE_S = 30 * 60
WINDOWS_RESERVED = {"CON", "PRN", "AUX", "NUL", *(f"{p}{i}" for p in ("COM", "LPT") for i in range(1, 10))}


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


# --------------------------------------------------------------------------- reading

def _decode_utf8(data: bytes, name: str) -> str:
    """The bytes as UTF-8 text (a UTF-8 BOM dropped); IngestError naming the first bad byte and its line."""
    if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
        raise IngestError(f"{name} is UTF-16 (it starts with a UTF-16 byte-order mark); save it as UTF-8 CSV")
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError as e:
        line = data[:e.start].count(b"\n") + 1
        raise IngestError(f"{name} is not UTF-8: byte 0x{data[e.start]:02X} on line {line} (offset {e.start}) "
                          f"is not valid UTF-8; the file may be Latin-1 or Windows-1252. Save it as "
                          f"UTF-8 (in Excel: 'CSV UTF-8') and add it again") from None


def read_table(path, fmt: str | None = None, name: str | None = None, sheet: str | None = None) -> pd.DataFrame:
    """The table in `path`, every column as the file has it (CSV: all text). `sheet`: an Excel
    sheet's name (None: the first). Raises IngestError for an unreadable file, a non-UTF-8 CSV, an
    absent sheet, or duplicate or empty column names (FormatError: not the format named)."""
    path = Path(path)
    name = name or path.name
    fmt = fmt or detect_format(path.name)
    if fmt == "xlsx":
        return _read_xlsx(path, name, sheet)
    if fmt == "csv":
        text = _decode_utf8(path.read_bytes(), name)
        header = next(csv.reader(io.StringIO(text)), None)
        if not header:
            raise IngestError(f"{name} is empty: no header row")
        names = [h.strip() for h in header]
        _check_names(names, name)
        # A row longer than the header: pandas would make the first column the index and shift every value one
        # column left. Empty extra fields (a trailing comma) are dropped; a value in one is refused.
        for i, row in enumerate(csv.reader(io.StringIO(text))):
            if len(row) > len(names) and any(c.strip() for c in row[len(names):]):
                raise IngestError(f"{name}: row {i + 1} has {len(row)} fields, the header {len(names)}; "
                                  "a value beyond the last named column has no column")
        try:
            with warnings.catch_warnings():                 # pandas warns of the empty extra fields dropped
                warnings.simplefilter("ignore", pd.errors.ParserWarning)
                df = pd.read_csv(io.StringIO(text), dtype=str, keep_default_na=False, na_filter=False,
                                 index_col=False)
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


def numeric_column(series: pd.Series) -> tuple[pd.Series, list[tuple[int, str]]]:
    """(the values as floats, missing as NaN; [(row, cell text)] for every cell that is not a
    number). Rows are numbered from 1, the header not counted."""
    s = series.reset_index(drop=True)
    if pd.api.types.is_numeric_dtype(s) and not pd.api.types.is_bool_dtype(s):
        values = s.astype(float)
        bad = [(i + 1, str(v)) for i, v in enumerate(values) if math.isinf(v)]
        return values.where(~values.isin([math.inf, -math.inf])), bad
    text = pd.Series(["" if v is None or (isinstance(v, float) and math.isnan(v)) else str(v).strip()
                      for v in s], dtype=object)
    missing = text.isin(MISSING_TOKENS)
    values = pd.to_numeric(text.where(~missing, None), errors="coerce").astype(float)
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

def is_url(text: str) -> bool:
    """True for an http(s) address (`anora data add URL`)."""
    return str(text).lower().startswith(("http://", "https://"))


def origin_path(project: proj.Project, sha256: str) -> Path:
    """build/sources/uploads/<sha256>.source.json: where the bytes with this hash were downloaded from."""
    return project.uploads_dir / f"{sha256}.source.json"


def fetch_url(project: proj.Project, url: str, *, publisher: str = "", licence: str = "",
              licence_url: str = "", max_bytes: int = URL_MAX_BYTES, deadline_s: float = URL_DEADLINE_S) -> Path:
    """Download `url` (anora.fetch.download: cached, SHA-256 sidecar, at most `max_bytes` within
    `deadline_s`) into build/sources/uploads/web/<sha1 of the URL>/<its file name>, record where the
    bytes came from in origin_path (a publisher or licence recorded earlier is kept unless another is
    given), and return the file. IngestError for an address that is not http(s) or does not end in a
    usable file name; fetch.FetchError when it cannot be downloaded."""
    if not is_url(url):
        raise IngestError(f"{url!r} is not an http or https address")
    name = unquote(urlparse(url).path.rsplit("/", 1)[-1])
    if not Path(name).suffix:
        raise IngestError(f"{url} does not end in a file name with an extension (.csv, .xlsx, ...); "
                          f"download it and add the file")
    name = safe_filename(name)            # an encoded "%2F" or "..%5C" cannot reach outside the folder
    # Names Windows refuses would fail only at the download, after a request and a folder were made.
    if (len(name) > 200 or any(c in '<>:"|?*' or ord(c) < 32 for c in name) or name[-1] in ". "
            or name.split(".")[0].upper() in WINDOWS_RESERVED):
        raise IngestError(f"{url}: the file name {name[:60]!r} cannot be used on every system; "
                          f"download it, rename it and add the file")
    detect_kind(name)                     # refuse an unknown extension before downloading
    # Folder by URL so two addresses ending in the same file name do not share a cache entry.
    dest = project.uploads_dir / "web" / hashlib.sha1(url.encode()).hexdigest()[:16] / name
    dl = fetch.download(url, dest, max_bytes=max_bytes, deadline_s=deadline_s)
    side = origin_path(project, dl.sha256)
    old = json.loads(side.read_text(encoding="utf-8")) if side.is_file() else {}
    if not licence:
        licence, licence_url = old.get("licence", ""), licence_url or old.get("licence_url", "")
    text = json.dumps({"url": url, "publisher": publisher or old.get("publisher", ""), "licence": licence,
                       "licence_url": licence_url, "fetched": dl.fetched}, indent=1) + "\n"
    fd, tmp = tempfile.mkstemp(dir=side.parent, prefix=side.name + ".", suffix=".part")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(text)
    os.replace(tmp, side)                 # register_source never reads half a file
    return dl.path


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
    side = origin_path(project, digest)
    web = json.loads(side.read_text(encoding="utf-8")) if side.is_file() else {}
    row = SourceFile(key=source_key(key, role), url=web.get("url", ""), path=dest, sha256=digest,
                     fetched=prev.fetched if prev is not None and prev.sha256 == digest
                     else web.get("fetched") or datetime.now(UTC).replace(microsecond=0).isoformat(),
                     publisher=web.get("publisher", ""), licence=web.get("licence", ""),
                     licence_url=web.get("licence_url", ""),
                     note=f"dataset {key}{f' ({role})' if role else ''}: {filename}, "
                          + ("downloaded" if web else "supplied by the user"))
    rows = [s for s in rows if s.key != row.key] + [row]
    proj.write_sources(project, rows)
    return row
