"""A project on disk (spec section 3): what is tracked, what is rebuilt, and how they are read.

    <project>/
      anora.toml          country, boundary provider and version, licence, CRS, H3 resolution,
                          level names, the boundary set's notes (tracked; level names are editable)
      sources.tsv         one row per source file: key, url, path, sha256, fetched, publisher,
                          licence, licence_url, note (tracked)
      checks/frame.csv    the frame checks: check, measured, reference, result (tracked)
      checks/<key>.csv    each dataset import's checks (tracked)
      recipes/<key>.toml  each dataset import, replayable (tracked; anora.ingest)
      matches/<key>.tsv   each dataset's source keys and how each was matched (tracked)
      matches/<key>.parents.json  a person's parent mappings for that dataset, when made (tracked)
      .gitignore          "build/"
      .gitattributes      "* text=auto eol=lf": LF in every checkout, Windows too; the log's merge driver
                          ("analyses/log.jsonl merge=anora-log", `anora log merge-driver --install`)
      build/sources/      the downloads themselves, and datasets/<key>/ and uploads/ (not tracked)
      build/layers/       one Parquet table per dataset: unit_id and its value columns (not tracked)
      build/frame/        units, grid, crosswalk, neighbours, frame.json, study_area.json (not tracked)

The study area ([study_area] in anora.toml, and build/frame/study_area.json for the server): which
level-0 rows of the boundary file the frame is built from, the rows left out, each row's name as
the source gives it, and a free-text note. By default every row is included as the file has it
(nothing dropped, merged or renamed); a subset is chosen with `anora new --level0`.

Every file is written as UTF-8 with LF line endings on every system, and every path is built with
pathlib. Paths in sources.tsv are relative to the project, written with "/", when the file is inside
it; otherwise absolute. `anora.toml` is written by the small explicit writer below (`toml_dumps`)
and read back with the standard library's `tomllib`, so there is no new dependency.

Getting the boundaries (`obtain_boundaries`): the provider downloads into `build/sources/`, or,
when the environment variable ANORA_CACHE_DIR names a folder, into that shared download cache, and
the source files are then copied into `build/sources/` so the project is whole on its own. A file
already present with its `.sha256` sidecar is reused (anora.fetch), so a project whose sources are
present builds without the network, OCHA included (its HDX record is kept beside the download).
Every source file's SHA-256 must equal the one in sources.tsv: a project never moves to a changed
source silently (spec 4.4, "Version pinning").
"""
from __future__ import annotations

import csv
import errno
import json
import math
import os
import re
import secrets
import shutil
import stat
import time
import tomllib
from contextlib import contextmanager, suppress
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath

import geopandas as gpd
import shapely

from anora import fetch
from anora.frame.grid import DEFAULT_CELL_CAP, default_resolution
from anora.frame.model import BoundarySet, SourceFile
from anora.frame.projection import laea_for, repaired

FORMAT_VERSION = 2       # the newest format this build reads: 2 is a project whose log holds a merge line
NEW_FORMAT = 1           # what a new project is saved as; the first merge raises it to 2 (PLAN_1_0 MERGE, decision 6)
TOML_NAME = "anora.toml"
SOURCES_NAME = "sources.tsv"
CHECKS_REL = Path("checks") / "frame.csv"
GITIGNORE_TEXT = "build/\n.*.anora-tmp\n"     # the second: a write a crash left half done (atomic, below)
# The project's text files keep LF in every checkout, so co-authors on Windows and macOS hold the same bytes (the
# log's hash chain, the manifests and the data ids are computed on them).
GITATTRIBUTES_TEXT = "* text=auto eol=lf\n" + "analyses/log.jsonl merge=anora-log\n"
SOURCE_COLUMNS = ["key", "url", "path", "sha256", "fetched", "publisher", "licence", "licence_url", "note"]
CACHE_ENV = "ANORA_CACHE_DIR"
# sources.tsv rows for datasets (anora.ingest) carry this prefix; every other row is a boundary file.
DATASET_SOURCE_PREFIX = "dataset:"

TOML_HEADER = (
    "# Anora project: what this project's frame is built from. Tracked in git; build/ is not.\n"
    "# The level names may be edited. Changing the provider, its version, the CRS or the H3\n"
    "# resolution makes a different frame.\n"
)


class ProjectError(Exception):
    """A project folder is missing, malformed, or its sources do not match what it records."""


# --------------------------------------------------------------------------- TOML writer

_BARE_KEY = re.compile(r"^[A-Za-z0-9_-]+$")
_ESCAPES = {"\\": "\\\\", '"': '\\"', "\b": "\\b", "\t": "\\t", "\n": "\\n", "\f": "\\f", "\r": "\\r"}


def _toml_key(k: str) -> str:
    """A TOML key: bare when it can be, else quoted."""
    k = str(k)
    return k if _BARE_KEY.match(k) else _toml_string(k)


def _toml_string(s: str) -> str:
    """A TOML basic string: backslash, quote and control characters escaped; anything else,
    non-ASCII included, written as itself (the file is UTF-8)."""
    out = []
    for ch in str(s):
        if ch in _ESCAPES:
            out.append(_ESCAPES[ch])
        elif ord(ch) < 0x20 or ord(ch) == 0x7F:
            out.append(f"\\u{ord(ch):04X}")
        else:
            out.append(ch)
    return '"' + "".join(out) + '"'


def _toml_value(v) -> str:
    """A TOML value for a bool, int, float, str or list (one item a line when long); TypeError for anything
    else, or for a table inside a list."""
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, int):
        return str(v)
    if isinstance(v, float):
        if math.isnan(v):
            return "nan"
        if math.isinf(v):
            return "inf" if v > 0 else "-inf"
        return repr(v)
    if isinstance(v, str):
        return _toml_string(v)
    if isinstance(v, list | tuple):
        if any(isinstance(x, dict) for x in v):
            raise TypeError("a list of tables is only allowed as a table's value, not inside an array")
        items = [_toml_value(x) for x in v]
        one_line = "[" + ", ".join(items) + "]"
        if len(one_line) <= 80 and "\n" not in one_line:
            return one_line
        return "[\n" + "".join(f"  {x},\n" for x in items) + "]"
    raise TypeError(f"cannot write a {type(v).__name__} to TOML: {v!r}")


def _is_table_array(v) -> bool:
    """True for a non-empty list of dicts, written as an array of tables ([[...]])."""
    return isinstance(v, list | tuple) and len(v) > 0 and all(isinstance(x, dict) for x in v)


def _emit_table(table: dict, path: list[str], out: list[str], header: str | None) -> None:
    """Append a table's lines to out: its scalar keys under the header, then its sub-tables and arrays of
    tables."""
    scalars = [(k, v) for k, v in table.items()
               if v is not None and not isinstance(v, dict) and not _is_table_array(v)]
    if header is not None:
        if out:
            out.append("")
        out.append(header)
    for k, v in scalars:
        out.append(f"{_toml_key(k)} = {_toml_value(v)}")
    for k, v in table.items():
        sub = [*path, str(k)]
        dotted = ".".join(_toml_key(p) for p in sub)
        if isinstance(v, dict):
            _emit_table(v, sub, out, f"[{dotted}]")
        elif _is_table_array(v):
            for item in v:
                _emit_table(item, sub, out, f"[[{dotted}]]")


def toml_dumps(data: dict) -> str:
    """TOML text for nested dicts of str, int, float, bool, lists of those, and lists of tables.

    None values are left out (TOML has no null). Keys keep their order. The result ends with LF.
    """
    out: list[str] = []
    _emit_table(data, [], out, None)
    return "\n".join(out) + "\n"


# --------------------------------------------------------------------------- writing text files

TMP_SUFFIX = ".anora-tmp"   # a write in progress: .<name>.<8 hex>.anora-tmp beside its file (git and the Code view skip it)
_WINDOWS = os.name == "nt"
_HELD = (0.01, 0.02, 0.05, 0.1, 0.2, 0.5)    # seconds between tries while Windows says another process holds the file


@contextmanager
def atomic(path: Path, *, binary: bool = False, newline: str | None = "\n"):
    """A file to write `path` whole or not at all: a temporary file in the same folder, flushed and fsynced, then put
    in place with os.replace, so a crash, an exception or a full disk mid-write leaves the old file as it was and no
    temporary file (one a hard crash leaves is ignored by its name). Text is UTF-8, `newline` as for open(). An
    existing file keeps its mode, a new one gets open()'s; a symbolic link keeps its link, the file it names
    written; a file open() could not write is refused as open() refuses it. A FIFO, a device or /dev/stdout is not a
    file to replace: it is written in place, as open() writes it."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        special = not stat.S_ISREG(os.stat(path).st_mode)                # os.stat follows links: /dev/stdout to a pipe
    except OSError:
        special = False
    if special:
        with (open(path, "wb") if binary else open(path, "w", encoding="utf-8", newline=newline)) as f:
            yield f
        return
    target = Path(os.path.realpath(path)) if path.is_symlink() else path
    mode = stat.S_IMODE(os.stat(target).st_mode) if target.exists() else None
    if mode is not None and not os.access(target, os.W_OK):
        raise PermissionError(errno.EACCES, "Permission denied", str(path))
    tmp = target.with_name(f".{target.name}.{secrets.token_hex(4)}{TMP_SUFFIX}")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0), 0o666)
    try:
        with (os.fdopen(fd, "wb") if binary else os.fdopen(fd, "w", encoding="utf-8", newline=newline)) as f:
            yield f
            f.flush()
            os.fsync(f.fileno())
        if mode is not None:
            os.chmod(tmp, mode)
        for wait in (*_HELD, None):
            try:
                os.replace(tmp, target)
                break
            except PermissionError:
                if not _WINDOWS or wait is None:
                    raise
                time.sleep(wait)
    except BaseException:
        with suppress(OSError):
            os.unlink(tmp)
        raise


def write_text(path: Path, text: str) -> Path:
    """Write UTF-8 text with LF line endings (whatever the system), creating the folder; whole or not at all."""
    path = Path(path)
    with atomic(path) as f:
        f.write(text)
    return path


def write_bytes(path: Path, data: bytes) -> Path:
    """Write bytes as they are, creating the folder; whole or not at all."""
    path = Path(path)
    with atomic(path, binary=True) as f:
        f.write(data)
    return path


def _now() -> str:
    """The current UTC time to the second, in ISO 8601."""
    return datetime.now(UTC).replace(microsecond=0).isoformat()


# --------------------------------------------------------------------------- the project

@dataclass
class Project:
    """A project's settings as anora.toml holds them (country, boundary source and licence, the frame's CRS
    and H3 resolutions, level names, the study area), with the paths of its folders."""
    folder: Path
    country: str
    country_name: str
    provider: str
    provider_version: str
    licence: str
    redistributable: bool
    crs: str
    h3_res: int
    h3_parent_res: int
    cell_cap: int
    level_names: dict[int, str]
    level_names_plural: dict[int, str]
    notes: list[str] = field(default_factory=list)
    created: str = ""
    local: dict | None = None      # for provider "local": {"levels": [...], "add_country_level", ...}
    # The study area: which level-0 rows of the boundary file the frame is built from. None (an
    # anora.toml without [study_area]) means every row. Names are the source's own, for reading.
    level0_included: list[str] | None = None
    level0_excluded: list[str] = field(default_factory=list)
    level0_names: dict[str, str] = field(default_factory=dict)
    study_area_note: str = ""
    # What the user calls the study area as a whole, shown on the map's level-0 tab and in the
    # header when the source has several level-0 rows. The user's own wording: Anora never
    # writes a default that characterises the rows. Empty means "not stated".
    study_area_label: str = ""
    # [code] language: the one language of the project's code files ("stata", "r" or "python"; anora.workbench),
    # "" until chosen, the first time the Code view opens.
    code_language: str = ""
    # The format anora.toml says the project was saved in; above FORMAT_VERSION the project is read-only (PLAN_1_0 A15).
    format_version: int = NEW_FORMAT

    @property
    def read_only(self) -> str | None:
        """The sentence every write refuses with when a newer Anora saved the project, else None."""
        if self.format_version <= FORMAT_VERSION:
            return None
        return (f"This project was saved by a newer Anora (format {self.format_version}); this Anora reads format "
                f"{FORMAT_VERSION}, so it opens the project read-only. To change it, use an Anora that reads format "
                f"{self.format_version}.")

    # ---- paths
    @property
    def toml_path(self) -> Path:
        """The project's anora.toml."""
        return self.folder / TOML_NAME

    @property
    def sources_path(self) -> Path:
        """The project's sources.tsv."""
        return self.folder / SOURCES_NAME

    @property
    def checks_path(self) -> Path:
        """The project's checks/frame.csv."""
        return self.folder / CHECKS_REL

    @property
    def build_dir(self) -> Path:
        """build/, where everything made from the sources is written."""
        return self.folder / "build"

    @property
    def sources_dir(self) -> Path:
        """build/sources, where the source files are kept."""
        return self.build_dir / "sources"

    @property
    def frame_dir(self) -> Path:
        """build/frame, where the frame is written."""
        return self.build_dir / "frame"

    @property
    def recipes_dir(self) -> Path:
        """recipes/, one replayable recipe per dataset import."""
        return self.folder / "recipes"

    @property
    def matches_dir(self) -> Path:
        """matches/, each dataset's source keys and how each was matched."""
        return self.folder / "matches"

    @property
    def layers_dir(self) -> Path:
        """build/layers, each dataset's layer."""
        return self.build_dir / "layers"

    @property
    def datasets_dir(self) -> Path:
        """build/sources/datasets, each dataset's pinned source file."""
        return self.sources_dir / "datasets"

    @property
    def uploads_dir(self) -> Path:
        """build/sources/uploads, files uploaded through the server."""
        return self.sources_dir / "uploads"

    # ---- anora.toml
    def to_toml(self) -> dict:
        """The project as the dict anora.toml is written from; [study_area] and [local] only when set."""
        levels = sorted(self.level_names)
        data: dict = {
            "project": {"format_version": self.format_version, "country": self.country,
                        "country_name": self.country_name, "created": self.created},
            "boundaries": {"provider": self.provider, "version": self.provider_version,
                           "licence": self.licence, "redistributable": self.redistributable,
                           "notes": list(self.notes)},
            "frame": {"crs": self.crs, "h3_res": int(self.h3_res), "h3_parent_res": int(self.h3_parent_res),
                      "cell_cap": int(self.cell_cap)},
            "levels": {"names": [self.level_names[n] for n in levels],
                       "names_plural": [self.level_names_plural[n] for n in levels]},
        }
        if self.level0_included is not None:
            data["study_area"] = {
                "level0_included": list(self.level0_included),
                "level0_excluded": list(self.level0_excluded),
                "note": self.study_area_note,
                "label": self.study_area_label,
                "level0_names": dict(self.level0_names),
            }
        if self.local is not None:
            data["local"] = self.local
        if self.code_language:
            data["code"] = {"language": self.code_language}
        return data

    def study_area(self) -> dict:
        """What study_area.json holds: the included and excluded level-0 rows, each with its id and
        the source's name, and the note."""
        def rows(ids):
            """Each id with the source's name for it."""
            return [{"id": i, "name": self.level0_names.get(i, "")} for i in ids]
        return {"level0_included": rows(self.level0_included or []),
                "level0_excluded": rows(self.level0_excluded),
                "all_level0_included": not self.level0_excluded,
                "note": self.study_area_note,
                "label": self.study_area_label}

    def save(self) -> Path:
        """Write anora.toml with its header; returns its path. ProjectError for a read-only project."""
        if self.read_only:
            raise ProjectError(self.read_only)
        return write_text(self.toml_path, TOML_HEADER + "\n" + toml_dumps(self.to_toml()))

    def relative(self, path: Path) -> str:
        """`path` relative to the project with "/" separators when inside it, else absolute."""
        p = Path(path)
        try:
            rel = p.resolve().relative_to(self.folder.resolve())
        except ValueError:
            return str(p.resolve())
        return PurePosixPath(*rel.parts).as_posix()

    def resolve(self, path: str) -> Path:
        """The inverse of `relative`."""
        p = Path(path)
        return p if p.is_absolute() else self.folder.joinpath(*PurePosixPath(path).parts)


def _require(d: dict, key: str, where: str):
    """d[key]; ProjectError naming `where` when the key is missing."""
    if key not in d:
        raise ProjectError(f"{where} has no {key!r}")
    return d[key]


def load(folder) -> Project:
    """Read a project folder's anora.toml. Raises ProjectError when it is missing or malformed."""
    folder = Path(folder)
    path = folder / TOML_NAME
    if not path.is_file():
        raise ProjectError(f"{folder} is not an Anora project: there is no {TOML_NAME} in it. "
                           f"`anora new <folder> --country ISO3` creates one.")
    try:
        with path.open("rb") as f:
            data = tomllib.load(f)
    except tomllib.TOMLDecodeError as e:
        raise ProjectError(f"{path} is not valid TOML: {e}") from e
    w = str(path)
    p = _require(data, "project", w)
    b = _require(data, "boundaries", w)
    fr = _require(data, "frame", w)
    lv = _require(data, "levels", w)
    version = p.get("format_version")
    # A newer format opens read-only (Project.read_only); anything but a whole number above 0 is refused.
    if not isinstance(version, int) or isinstance(version, bool) or version < 1:
        raise ProjectError(f"{path}: format_version {version!r}; this program reads {FORMAT_VERSION}, and a newer "
                           "one read-only")
    names = list(_require(lv, "names", f"{w} [levels]"))
    plural = list(_require(lv, "names_plural", f"{w} [levels]"))
    if len(names) != len(plural):
        raise ProjectError(f"{path} [levels]: {len(names)} names but {len(plural)} plural names")
    return Project(
        folder=folder,
        country=str(_require(p, "country", f"{w} [project]")),
        country_name=str(p.get("country_name", "")),
        provider=str(_require(b, "provider", f"{w} [boundaries]")),
        provider_version=str(b.get("version", "")),
        licence=str(b.get("licence", "")),
        redistributable=bool(b.get("redistributable", False)),
        crs=str(_require(fr, "crs", f"{w} [frame]")),
        h3_res=int(_require(fr, "h3_res", f"{w} [frame]")),
        h3_parent_res=int(fr.get("h3_parent_res", int(fr["h3_res"]) - 1)),
        cell_cap=int(fr.get("cell_cap", DEFAULT_CELL_CAP)),
        level_names=dict(enumerate(names)),
        level_names_plural=dict(enumerate(plural)),
        notes=[str(x) for x in b.get("notes", [])],
        created=str(p.get("created", "")),
        local=data.get("local"),
        code_language=str((data.get("code") or {}).get("language", "")),
        format_version=max(version, 2) if _merged(folder) else version,
        **_study_area_fields(data.get("study_area"), w),
    )


def _merged(folder: Path) -> bool:
    """The analysis log holds a merge line (anora.analysis.merge), so the project is format 2 even where the merge
    driver's change to anora.toml was not committed."""
    log = folder / "analyses" / "log.jsonl"
    return log.is_file() and b'"event":"merge"' in log.read_bytes()


def _study_area_fields(sa: dict | None, where: str) -> dict:
    """The Project fields of a [study_area] table, none when it is absent; ProjectError when level0_included
    is missing or empty."""
    if sa is None:
        return {}
    inc = [str(x) for x in _require(sa, "level0_included", f"{where} [study_area]")]
    exc = [str(x) for x in sa.get("level0_excluded", [])]
    if not inc:
        raise ProjectError(f"{where} [study_area]: level0_included is empty; at least one level-0 row is needed")
    return {"level0_included": inc, "level0_excluded": exc,
            "level0_names": {str(k): str(v) for k, v in (sa.get("level0_names") or {}).items()},
            "study_area_note": str(sa.get("note", "")),
            "study_area_label": str(sa.get("label", ""))}


def find(start=".") -> Project:
    """The project in `start` or the nearest folder above it holding an anora.toml."""
    here = Path(start).resolve()
    for d in (here, *here.parents):
        if (d / TOML_NAME).is_file():
            return load(d)
    raise ProjectError(f"no {TOML_NAME} in {here} or any folder above it; give --project, or run "
                       f"`anora new <folder> --country ISO3` first")


# --------------------------------------------------------------------------- sources.tsv

def write_sources(project: Project, sources: list[SourceFile]) -> Path:
    """sources.tsv: a header and one row per SourceFile, tab-separated, UTF-8, LF."""
    path = project.sources_path
    path.parent.mkdir(parents=True, exist_ok=True)
    with atomic(path, newline="") as f:
        w = csv.writer(f, delimiter="\t", lineterminator="\n", quoting=csv.QUOTE_MINIMAL)
        w.writerow(SOURCE_COLUMNS)
        for s in sources:
            w.writerow([s.key, s.url, project.relative(s.path), s.sha256, s.fetched, s.publisher,
                        s.licence, s.licence_url, s.note])
    return path


def read_sources(project: Project) -> list[SourceFile]:
    """The rows of sources.tsv as SourceFile, with paths resolved against the project."""
    path = project.sources_path
    if not path.is_file():
        raise ProjectError(f"{path} does not exist")
    with path.open("r", encoding="utf-8", newline="") as f:
        rows = list(csv.reader(f, delimiter="\t"))
    if not rows or rows[0] != SOURCE_COLUMNS:
        raise ProjectError(f"{path}: the header must be {SOURCE_COLUMNS}; it is {rows[0] if rows else []}")
    out = []
    for i, r in enumerate(rows[1:], start=2):
        if len(r) != len(SOURCE_COLUMNS):
            raise ProjectError(f"{path} line {i}: {len(r)} fields, expected {len(SOURCE_COLUMNS)}")
        d = dict(zip(SOURCE_COLUMNS, r, strict=True))
        out.append(SourceFile(key=d["key"], url=d["url"], path=project.resolve(d["path"]), sha256=d["sha256"],
                              fetched=d["fetched"], publisher=d["publisher"], licence=d["licence"],
                              licence_url=d["licence_url"], note=d["note"]))
    return out


def is_dataset_source(s: SourceFile) -> bool:
    """A dataset's row (anora.ingest), not one of the boundary files."""
    return s.key.startswith(DATASET_SOURCE_PREFIX)


@dataclass
class SourceState:
    """A recorded source file as found on disk now: whether it is there, and its SHA-256."""
    source: SourceFile
    present: bool
    sha256: str | None          # measured now; None when absent

    @property
    def ok(self) -> bool:
        """True when the file is present and its SHA-256 is the recorded one."""
        return self.present and self.sha256 == self.source.sha256


def source_states(project: Project) -> list[SourceState]:
    """Each recorded source: is it on disk, and does its SHA-256 equal the recorded one?"""
    out = []
    for s in read_sources(project):
        present = Path(s.path).is_file()
        out.append(SourceState(s, present, fetch.sha256_file(s.path) if present else None))
    return out


# --------------------------------------------------------------------------- local provider mapping

def local_levels_to_toml(levels, *, add_country_level: bool, country_name: str, licence: str,
                         publisher: str) -> dict:
    """The [local] table: one [[local.levels]] per LocalLevel. Paths are written absolute here;
    `create` rewrites those inside the project as relative ones."""
    rows = []
    for lv in levels:
        rows.append({k: v for k, v in {
            "path": str(Path(lv.path).resolve()), "layer": lv.layer, "id_column": lv.id_column,
            "name_column": lv.name_column, "parent_column": lv.parent_column,
            "name_alt_column": lv.name_alt_column, "name": lv.name or None,
            "name_plural": lv.name_plural or None}.items() if v is not None})
    return {"add_country_level": bool(add_country_level), "country_name": country_name, "licence": licence,
            "publisher": publisher, "levels": rows}


def local_provider(project: Project):
    """A LocalProvider from the project's [local] table."""
    from anora.frame.providers.local import LocalLevel, LocalProvider
    loc = project.local or {}
    rows = loc.get("levels") or []
    if not rows:
        raise ProjectError(f"{project.toml_path}: the provider is local but there is no [[local.levels]]")
    levels = [LocalLevel(path=project.resolve(r["path"]), id_column=r["id_column"], name_column=r["name_column"],
                         layer=r.get("layer"), parent_column=r.get("parent_column"),
                         name_alt_column=r.get("name_alt_column"), name=r.get("name", ""),
                         name_plural=r.get("name_plural", "")) for r in rows]
    return LocalProvider(levels, add_country_level=bool(loc.get("add_country_level", False)),
                         country_name=str(loc.get("country_name", "")), version=project.provider_version,
                         licence=str(loc.get("licence", "")), publisher=str(loc.get("publisher", "")))


# --------------------------------------------------------------------------- boundaries

def cache_dir_from_env() -> Path | None:
    """The folder $ANORA_CACHE_DIR names, or None when it is unset or blank."""
    v = os.environ.get(CACHE_ENV, "").strip()
    return Path(v) if v else None


def _copy_with_sidecar(src: Path, dest: Path) -> None:
    """Copy a cached download into the project, with its sidecar. A different file already at
    `dest` is never overwritten."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    digest = fetch.sha256_file(src)
    if dest.is_file():
        have = fetch.sha256_file(dest)
        if have != digest:
            raise ProjectError(f"{dest} exists with SHA-256 {have}; the cached copy {src} has {digest}. "
                               f"Neither was changed.")
    else:
        tmp = dest.with_name(dest.name + ".part")
        shutil.copyfile(src, tmp)
        os.replace(tmp, dest)
    fetch.write_sidecar(dest, digest)


def _ocha_record_name(country: str) -> str:
    """The file name of a country's saved OCHA package_show record."""
    from anora.frame.providers.ocha import dataset_id
    return f"{dataset_id(country)}.package_show.json"


def fetch_boundaries(provider_name: str, country: str, sources_dir: Path, *, provider=None,
                     cache_dir: Path | None = None) -> BoundarySet:
    """Fetch with the named provider into `sources_dir` (or into `cache_dir`, then copy the source
    files into `sources_dir`). Provider errors propagate."""
    from anora.frame.providers import get_provider
    p = provider if provider is not None else get_provider(provider_name)
    sources_dir = Path(sources_dir)
    sources_dir.mkdir(parents=True, exist_ok=True)
    if provider_name == "local" or cache_dir is None or Path(cache_dir).resolve() == sources_dir.resolve():
        return p.fetch(country, sources_dir)
    cache_dir = Path(cache_dir)
    bs = p.fetch(country, cache_dir)
    copy_sources(bs, cache_dir, sources_dir, provider_name, country)
    return bs


def copy_sources(bs: BoundarySet, cache_dir: Path, sources_dir: Path, provider_name: str, country: str) -> None:
    """Copy the source files `bs` fetched into `cache_dir` into `sources_dir` (each with its sidecar, OCHA's saved
    record beside its download), pointing each SourceFile at its copy; a file outside `cache_dir` is left where it is."""
    cache_dir, sources_dir = Path(cache_dir), Path(sources_dir)
    for s in bs.sources:
        src = Path(s.path)
        try:
            rel = src.resolve().relative_to(cache_dir.resolve())
        except ValueError:
            continue
        dest = sources_dir / rel
        _copy_with_sidecar(src, dest)
        s.path = dest
        if provider_name == "ocha":
            rec = src.parent / _ocha_record_name(country)
            if rec.is_file():
                shutil.copyfile(rec, dest.parent / rec.name)


def _offline_ocha(project: Project):
    """An OchaProvider that uses the HDX record saved beside the download, so a project whose
    files are present builds without asking HDX again (and with the record it was created from)."""
    from anora.frame.providers.ocha import OchaProvider
    p = OchaProvider()
    rec_path = project.sources_dir / "ocha" / _ocha_record_name(project.country)
    if rec_path.is_file():
        rec = json.loads(rec_path.read_text(encoding="utf-8"))
        # OchaProvider caches records per country in _records; seeding it is how the saved record
        # is used in place of a new API call.
        p._records[project.country.upper()] = (rec, "")
    return p


def apply_level_names(bs: BoundarySet, project: Project) -> BoundarySet:
    """Use the (editable) level names of anora.toml in place of the provider's."""
    for lv in bs.levels:
        if lv.level in project.level_names:
            lv.name = project.level_names[lv.level]
            lv.name_plural = project.level_names_plural.get(lv.level, lv.name_plural)
    return bs


def obtain_boundaries(project: Project, *, log=print) -> BoundarySet:
    """The project's BoundarySet: fetched if any recorded source is missing, every source checked
    against the SHA-256 in sources.tsv, and the level names of anora.toml applied.

    Raises ProjectError on a missing local file or a hash that differs from the record; provider
    errors (ProviderUnavailable, FetchError, BoundaryValidationError) propagate.
    """
    states = [st for st in source_states(project) if not is_dataset_source(st.source)]
    missing = [st for st in states if not st.present]
    changed = [st for st in states if st.present and not st.ok]
    if changed:
        raise ProjectError(f"{'a source file differs' if len(changed) == 1 else 'source files differ'} "
                           "from sources.tsv: " + "; ".join(
            f"{st.source.key} ({project.relative(st.source.path)}) has SHA-256 {st.sha256}, sources.tsv "
            f"records {st.source.sha256}" for st in changed)
            + ". The project is pinned to the recorded files; restore them, or create a new project to "
              "move to the changed source.")
    if missing and project.provider == "local":
        raise ProjectError(f"{'a local source file is' if len(missing) == 1 else 'local source files are'} "
                           "missing: " + ", ".join(
            str(st.source.path) for st in missing))
    if missing:
        log(f"fetching: {len(missing)} of {len(states)} source {'file' if len(states) == 1 else 'files'} "
            f"missing from build/sources "
            f"({', '.join(st.source.key for st in missing)})")
    else:
        log(f"sources: {len(states)} {'file' if len(states) == 1 else 'files'} present, SHA-256 equal to "
            f"sources.tsv")
    if project.provider == "local":
        provider = local_provider(project)
    elif project.provider == "ocha" and not missing:
        provider = _offline_ocha(project)
    else:
        provider = None
    # The shared cache is only used to fill in missing files; present files are read where they are.
    bs = fetch_boundaries(project.provider, project.country, project.sources_dir, provider=provider,
                          cache_dir=cache_dir_from_env() if missing and project.provider != "local" else None)
    recorded = {st.source.key: st.source for st in states}
    for s in bs.sources:
        r = recorded.get(s.key)
        if r is None:
            raise ProjectError(f"the provider returned a source {s.key!r} that sources.tsv does not list")
        if s.sha256 != r.sha256:
            raise ProjectError(f"{s.key}: the file now fetched has SHA-256 {s.sha256}, but sources.tsv records "
                               f"{r.sha256}. The source changed since the project was created; it is not "
                               f"used. Create a new project to move to it.")
    if bs.version != project.provider_version:
        # Every file is byte-identical to the recorded one (checked above), so only the publisher's
        # record changed (HDX's last_modified, for OCHA). The project keeps its version.
        log(f"note: the provider now reports version {bs.version!r}; the files are identical to the ones "
            f"recorded, so the project keeps version {project.provider_version!r}")
        bs.notes.append(f"the provider reported version {bs.version!r} when re-fetched; the files equal the "
                        f"recorded ones, so the project keeps {project.provider_version!r}")
        bs.version = project.provider_version
    if project.level0_included is not None:
        recorded0 = set(project.level0_included) | set(project.level0_excluded)
        now0 = set(map(str, bs.levels[0].units["unit_id"]))
        if recorded0 != now0:
            raise ProjectError(f"the boundary file's level-0 rows are {', '.join(sorted(now0))}, but "
                               f"{TOML_NAME} [study_area] records {', '.join(sorted(recorded0))}")
        bs = filter_study_area(bs, project.level0_included)
    return apply_level_names(bs, project)


# --------------------------------------------------------------------------- the study area

STUDY_AREA_FILE = "study_area.json"


def level0_rows(bs: BoundarySet) -> list[dict]:
    """Every level-0 row of a BoundarySet as the source has it: id, name, the number of level-1
    units under it, and its area in km2 (in the equal-area projection of all the rows together)."""
    from collections import Counter
    l0 = bs.levels[0].units
    under = Counter(bs.levels[1].units["parent_id"]) if len(bs.levels) > 1 else Counter()
    crs, _ = outline_crs_and_area(bs)
    areas = gpd.GeoSeries(repaired(l0.geometry.values), crs=4326).to_crs(crs).area.to_numpy() / 1e6
    return [{"id": str(u), "name": str(n), "n_level1": int(under.get(u, 0)), "area_km2": float(a)}
            for u, n, a in zip(l0["unit_id"], l0["name"], areas, strict=True)]


def filter_study_area(bs: BoundarySet, included) -> BoundarySet:
    """A copy of `bs` holding only the level-0 rows in `included` and their descendants at every
    level. Nothing else is changed: rows are kept, never merged or renamed.

    Raises ProjectError for an id that is not a level-0 row (naming the valid ids) and for an empty
    selection. With every row included, the BoundarySet is returned unchanged.
    """
    from anora.frame.model import BoundaryLevel
    ids = [str(x) for x in included]
    valid = [str(x) for x in bs.levels[0].units["unit_id"]]
    unknown = [x for x in ids if x not in valid]
    if unknown:
        raise ProjectError(f"level-0 {'id' if len(unknown) == 1 else 'ids'} {', '.join(unknown)} "
                           f"{'is' if len(unknown) == 1 else 'are'} not in the boundary file; its level-0 "
                           f"rows are {', '.join(valid)}")
    if not ids:
        raise ProjectError(f"the study area includes no level-0 row; the rows are {', '.join(valid)}")
    if set(ids) == set(valid):
        return bs
    keep = set(ids)
    levels = []
    for lv in bs.levels:
        u = lv.units
        mask = u["unit_id"].isin(keep) if lv.level == 0 else u["parent_id"].isin(keep)
        sub = u[mask.to_numpy()].reset_index(drop=True)
        levels.append(BoundaryLevel(level=lv.level, name=lv.name, name_plural=lv.name_plural, units=sub))
        keep = set(sub["unit_id"])
    excluded = [x for x in valid if x not in set(ids)]
    note = (f"study area: level-0 rows {', '.join(ids)} included; {', '.join(excluded)} excluded with all "
            f"the units under them")
    notes = [*bs.notes, note]
    return BoundarySet(country=bs.country, country_name=bs.country_name, provider=bs.provider,
                       version=bs.version, licence=bs.licence, redistributable=bs.redistributable,
                       levels=levels, sources=list(bs.sources), notes=notes)


def write_study_area(project: Project) -> Path:
    """build/frame/study_area.json, UTF-8, LF, sorted keys."""
    text = json.dumps(project.study_area(), ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    return write_text(project.frame_dir / STUDY_AREA_FILE, text)


# --------------------------------------------------------------------------- creating

def outline_crs_and_area(bs: BoundarySet) -> tuple[str, float]:
    """The frame's projection (laea_for of the union of level 0) and the outline's area in it."""
    outline = shapely.union_all(repaired(bs.levels[0].units.geometry.values))
    crs = laea_for(outline)
    area = float(gpd.GeoSeries([outline], crs=4326).to_crs(crs).area.iloc[0]) / 1e6
    return crs, area


def create(folder, boundaries: BoundarySet, *, h3_res: int | None = None, cap: int = DEFAULT_CELL_CAP,
           local: dict | None = None, level0: list[str] | None = None, study_area_note: str = "",
           study_area_label: str = "") -> Project:
    """Write a new project for `boundaries` (already fetched into `<folder>/build/sources`):
    anora.toml, sources.tsv, .gitignore, checks/, build/sources/, build/frame/.

    `level0` names the level-0 rows that make up the study area (None: every row); the others are
    recorded as excluded, and the frame is built from the included rows and their descendants.
    The CRS is derived from the study area's outline (the union of its level-0 rows) now and written
    down, so it never changes between builds; the H3 resolution is `h3_res` or the default for the
    outline's area and `cap`. Raises ProjectError when the folder already holds a project.
    """
    folder = Path(folder)
    if (folder / TOML_NAME).exists():
        raise ProjectError(f"{folder} already holds a project ({TOML_NAME}); not overwritten")
    all0 = [str(x) for x in boundaries.levels[0].units["unit_id"]]
    names0 = {str(u): str(n) for u, n in zip(boundaries.levels[0].units["unit_id"],
                                              boundaries.levels[0].units["name"], strict=True)}
    included = all0 if level0 is None else [str(x) for x in level0]
    study = filter_study_area(boundaries, included)
    included = [x for x in all0 if x in set(included)]       # in the file's order, once each
    crs, area = outline_crs_and_area(study)
    res = int(h3_res) if h3_res is not None else default_resolution(area, cap)
    if not 1 <= res <= 15:
        raise ProjectError(f"the H3 resolution must be between 1 and 15, got {res}")
    proj = Project(
        folder=folder, country=boundaries.country, country_name=boundaries.country_name,
        provider=boundaries.provider, provider_version=boundaries.version, licence=boundaries.licence,
        redistributable=boundaries.redistributable, crs=crs, h3_res=res, h3_parent_res=res - 1,
        cell_cap=int(cap), level_names={lv.level: lv.name for lv in boundaries.levels},
        level_names_plural={lv.level: lv.name_plural for lv in boundaries.levels},
        notes=list(boundaries.notes), created=_now(), local=local,
        level0_included=included, level0_excluded=[x for x in all0 if x not in set(included)],
        level0_names=names0, study_area_note=str(study_area_note or ""),
        study_area_label=str(study_area_label or "").strip(),
    )
    if local is not None:
        for row in local.get("levels", []):
            row["path"] = proj.relative(Path(row["path"]))
    for d in (proj.sources_dir, proj.frame_dir, proj.checks_path.parent):
        d.mkdir(parents=True, exist_ok=True)
    write_text(folder / ".gitignore", GITIGNORE_TEXT)
    write_text(folder / ".gitattributes", GITATTRIBUTES_TEXT)
    write_sources(proj, boundaries.sources)
    proj.save()
    return proj
