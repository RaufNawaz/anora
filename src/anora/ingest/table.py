"""Reading a dataset's table, and pinning the file in the project.

Formats: CSV in UTF-8 (with or without a byte-order mark; CRLF or LF line endings) and Stata .dta
(pandas.read_stata, value labels converted). A CSV in any other encoding is refused with the byte
that is not UTF-8 named: guessing an encoding could silently turn names into other names.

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
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath

import pandas as pd

from anora import fetch
from anora import project as proj
from anora.frame.model import SourceFile
from anora.frame.providers import as_id_strings

FORMATS = {".csv": "csv", ".dta": "dta"}
MISSING_TOKENS = ("", "NA", ".")
KEY_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")


class IngestError(proj.ProjectError):
    """A dataset cannot be read or imported as asked (reported as one line, exit code 2)."""


def safe_filename(name: str) -> str:
    """The base name of an uploaded or given file name: any folder part ("../", "C:\\x\\") removed."""
    base = PurePosixPath(str(name).replace("\\", "/")).name.strip()
    if base in ("", ".", "..") or ":" in base:
        raise IngestError(f"{name!r} is not a usable file name")
    return base


def detect_format(name: str) -> str:
    ext = Path(name).suffix.lower()
    if ext not in FORMATS:
        raise IngestError(f"{Path(name).name}: the format {ext or '(no extension)'!r} is not read yet; "
                          f"Anora reads {', '.join(FORMATS)}")
    return FORMATS[ext]


def dataset_key(name: str) -> str:
    """A key for file paths and URLs from a file name: lower case, letters, digits, "_" and "-"."""
    stem = Path(safe_filename(name)).stem.lower()
    key = re.sub(r"[^a-z0-9_-]+", "_", stem).strip("_-")[:64]
    return key or "dataset"


def check_key(key: str) -> str:
    if not KEY_RE.match(key or ""):
        raise IngestError(f"dataset key {key!r}: use 1 to 64 lower-case letters, digits, '_' or '-', "
                          f"starting with a letter or digit")
    return key


# --------------------------------------------------------------------------- reading

def _decode_utf8(data: bytes, name: str) -> str:
    if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
        raise IngestError(f"{name} is UTF-16 (it starts with a UTF-16 byte-order mark); save it as UTF-8 CSV")
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError as e:
        line = data[:e.start].count(b"\n") + 1
        raise IngestError(f"{name} is not UTF-8: byte 0x{data[e.start]:02X} on line {line} (offset {e.start}) "
                          f"is not valid UTF-8; the file may be Latin-1 or Windows-1252. Save it as "
                          f"UTF-8 (in Excel: 'CSV UTF-8') and add it again") from None


def read_table(path, fmt: str | None = None, name: str | None = None) -> pd.DataFrame:
    """The table in `path`, every column as the file has it (CSV: all text). Raises IngestError for
    an unreadable file, a non-UTF-8 CSV, or duplicate or empty column names."""
    path = Path(path)
    name = name or path.name
    fmt = fmt or detect_format(path.name)
    if fmt == "csv":
        text = _decode_utf8(path.read_bytes(), name)
        header = next(csv.reader(io.StringIO(text)), None)
        if not header:
            raise IngestError(f"{name} is empty: no header row")
        names = [h.strip() for h in header]
        _check_names(names, name)
        try:
            df = pd.read_csv(io.StringIO(text), dtype=str, keep_default_na=False, na_filter=False)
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


def _check_names(names: list[str], file: str) -> None:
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
    finite = values.map(math.isfinite)
    bad = [(i + 1, text[i]) for i in range(len(text)) if not missing[i] and not finite[i]]
    return values.where(finite), bad


def preview(df: pd.DataFrame, n: int = 20) -> list[list]:
    """The first `n` rows as JSON-ready lists (missing cells None)."""
    out = []
    for row in df.head(n).itertuples(index=False):
        out.append([None if v is None or (isinstance(v, float) and math.isnan(v)) or v is pd.NA
                    else (v if isinstance(v, int | float | str) else str(v)) for v in row])
    return out


# --------------------------------------------------------------------------- pinning the file

def source_key(key: str) -> str:
    return proj.DATASET_SOURCE_PREFIX + key


def register_source(project: proj.Project, key: str, path, filename: str | None = None) -> SourceFile:
    """Copy `path` into build/sources/datasets/<key>/<file name> and record it in sources.tsv as
    "dataset:<key>" with its SHA-256 (replacing that key's earlier row). Returns the row."""
    src = Path(path)
    if not src.is_file():
        raise IngestError(f"{src} does not exist")
    filename = safe_filename(filename or src.name)
    folder = project.datasets_dir / check_key(key)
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
    prev = next((s for s in rows if s.key == source_key(key)), None)
    row = SourceFile(key=source_key(key), url="", path=dest, sha256=digest,
                     fetched=prev.fetched if prev is not None and prev.sha256 == digest
                     else datetime.now(UTC).replace(microsecond=0).isoformat(),
                     publisher="", licence="", note=f"dataset {key}: {filename}, supplied by the user")
    rows = [s for s in rows if s.key != row.key] + [row]
    proj.write_sources(project, rows)
    return row
