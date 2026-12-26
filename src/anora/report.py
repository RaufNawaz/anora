"""The problem report (PLAN_1_0 0.5, "Save a problem report"): a plain text a person reads in full and then attaches to
an issue themselves. Anora sends it nowhere: `anora report [--out FILE]` prints or writes it, POST /api/report
(anora.server.report_routes) returns it to Settings > About, which shows the whole text before Save or Copy.

What it holds, in this order: which Anora, Python and system, the extras installed and the key packages' versions;
the page's renderer and the settings it sends (PAGE_FIELDS only: theme, basemap, hexagons, ...; never the AI key,
the person's CSS or anything else, whatever the page puts in the body); the project's format_version and counts
(datasets, levels, units, log lines, tests, whether the chain verifies), never a name; Stata and R, found or not;
the network ledger's hosts with a count of lines by kind (anora.ledger; never an action's words or a time); the
last LOG_LINES lines of Anora's own log (anora.applog).

Redaction (Redactor). Every value after a label, and every line of the log, passes through one replacement: the
project folder becomes <project>, the home folder ~, the home folder's last part (the user's name) <user>, and every
name of the project a typed, numbered placeholder: <dataset 1>, <variable 3>, <unit 12>, <test 2>, <file 4>,
<label 1>. The names are read from the project itself (project_names): the recipes (dataset keys, column and key
column names, labels, source files), the match tables (the keys as the datasets spell them), build/frame/units.parquet
(unit ids and names), anora.toml (the boundary files and their columns, the level-0 names), sources.tsv, the analysis
log (test ids, the variables and files its lines name), the plan, the crosswalks and every other file the person
keeps in the folder. A path is matched with either slash, doubled backslashes (a repr) and any letter case (a Windows
path), and under ~ as well; a name is matched whole (not inside a longer word; an underscore or a dot ends a word, so
build/layers/<dataset 1>.parquet keeps its shape), in any letter case. The placeholders are numbered by kind in
sorted order, so the same project gives the same text; a number of fewer than four digits is never taken for a unit
id (it would eat line numbers and versions). When a source of names cannot be read the report says so at its top,
so the person looks harder before sending it.

Deterministic: the same inputs give the same text, but for the one "Made at" line.
"""
from __future__ import annotations

import csv
import json
import os
import platform
import re
import tomllib
from collections import Counter, defaultdict
from collections.abc import Iterable
from datetime import UTC, datetime
from importlib import metadata
from pathlib import Path

KINDS = ("dataset", "variable", "unit", "test", "file", "label")      # a name of two kinds takes the first's
PAGE_FIELDS = ("browser", "renderer", "theme", "basemap", "hexagons", "panels", "safe")
MAX_FIELD = 200
LOG_LINES = 60
PACKAGES = ("numpy", "scipy", "pandas", "statsmodels", "h3", "geopandas", "shapely", "pyproj", "pyarrow", "rasterio",
            "openpyxl", "requests", "truststore", "pypac", "fastapi", "uvicorn", "httpx")
# Folders not walked for the person's own files (Anora's own, or holding only names read elsewhere), and Anora's
# own file names, which are no one's names.
NOT_WALKED = {"build", "package", ".git", "node_modules", "__pycache__", "analyses", "recipes", "checks", "matches"}
OWN_FILES = {"anora.toml", "sources.tsv", "readme.md", ".gitignore", ".gitattributes", "plan.toml", "log.jsonl",
             "labels.toml", "frame.csv"}
MAX_WALKED = 20_000
_ALNUM = r"[^\W_]"
_CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")
_WORD = re.compile(r"\w")


# ---- the names of a project -----------------------------------------------------------------------------------

def _toml(p: Path) -> dict:
    return tomllib.loads(p.read_text(encoding="utf-8"))


def _file_names(value) -> list[str]:
    """A file name and its stem from a path or URL written with either slash."""
    if not isinstance(value, str) or not value.strip():
        return []
    name = re.split(r"[\\/]", value.strip().rstrip("/\\"))[-1].split("?")[0]
    stem = name.rsplit(".", 1)[0] if "." in name.strip(".") else name
    return [n for n in {name, stem} if n]


def _keys(obj, out: list[str]) -> None:
    """Every value under a "key" anywhere in obj (a log line's spec and terms name their variables so)."""
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k == "key" and isinstance(v, str):
                out.append(v)
            else:
                _keys(v, out)
    elif isinstance(obj, list):
        for v in obj:
            _keys(v, out)


def _from_recipes(folder: Path, names: dict) -> None:
    for r in sorted((folder / "recipes").glob("*.toml")):
        names["dataset"].append(r.stem)
        t = _toml(r)
        names["file"] += _file_names(t.get("source", {}).get("file"))
        for part in ("match", "points", "lines", "raster"):
            sec = t.get(part)
            if isinstance(sec, dict):
                names["variable"] += [v for k, v in sec.items() if k.endswith("column") and isinstance(v, str)]
        for c in t.get("columns", []):
            names["variable"].append(c.get("name"))
            names["label"].append(c.get("label"))


def _from_matches(folder: Path, names: dict) -> None:
    for m in sorted((folder / "matches").glob("*.tsv")):
        names["dataset"].append(m.stem)
        with m.open(encoding="utf-8", newline="") as fh:
            for row in csv.DictReader(fh, delimiter="\t"):
                names["unit"] += [row.get(k) for k in ("source_key", "source_parent", "unit_id", "unit_name")]


def _from_units(folder: Path, names: dict) -> None:
    for p in (folder / "build" / "frame" / "units.parquet", folder / "units.parquet"):
        if p.is_file():
            import pyarrow.parquet as pq
            f = pq.ParquetFile(p)
            cols = [c for c in ("unit_id", "name", "name_alt", "parent_id") if c in f.schema_arrow.names]
            for col in f.read(columns=cols).columns:
                names["unit"] += [str(v) for v in col.to_pylist() if v is not None]
            return


def _from_toml(folder: Path, names: dict) -> None:
    p = folder / "anora.toml"
    if not p.is_file():
        return
    t = _toml(p)
    names["unit"].append(t.get("project", {}).get("country_name"))
    sa = t.get("study_area", {})
    for k in ("level0_included", "level0_excluded"):
        names["unit"] += [v for v in sa.get(k, []) if isinstance(v, str)]
    for k, v in (sa.get("level0_names") or {}).items():
        names["unit"] += [k, v]
    names["label"].append(sa.get("label"))
    local = t.get("local", {})
    names["unit"].append(local.get("country_name"))
    for lv in local.get("levels", []):
        names["file"] += _file_names(lv.get("path"))
        names["variable"] += [v for k, v in lv.items() if k.endswith("column") and isinstance(v, str)]


def _from_sources(folder: Path, names: dict) -> None:
    p = folder / "sources.tsv"
    if not p.is_file():
        return
    with p.open(encoding="utf-8", newline="") as fh:
        for row in csv.DictReader(fh, delimiter="\t"):
            key = row.get("key") or ""
            if key.startswith("dataset:"):
                names["dataset"].append(key.split(":", 1)[1])
            else:
                names["file"] += _file_names(key)
            names["file"] += _file_names(row.get("path")) + _file_names(row.get("url"))


def _from_log(folder: Path, names: dict) -> None:
    p = folder / "analyses" / "log.jsonl"
    if not p.is_file():
        return
    for raw in p.read_text(encoding="utf-8").splitlines():
        try:
            e = json.loads(raw)
        except ValueError:
            continue
        if not isinstance(e, dict):
            continue
        if e.get("type") == "test":
            names["test"].append(str(e.get("id")))
            spec = e.get("spec") or {}
            for k in ("fe", "exposure"):
                if isinstance(spec.get(k), str):
                    names["variable"].append(spec[k])
            se = spec.get("se")
            if isinstance(se, str) and se.startswith("cl_"):
                names["variable"].append(se[3:])
        for d in e.get("datasets_loaded") or []:
            if isinstance(d, dict):
                names["dataset"].append(d.get("key"))
        _keys({k: v for k, v in e.items() if k != "datasets_loaded"}, names["variable"])
        for k in ("file", "path", "files"):
            for v in (e.get(k) if isinstance(e.get(k), list) else [e.get(k)]):
                names["file"] += _file_names(v)
        if e.get("type") == "event" and isinstance(e.get("of"), str):
            names["test"].append(e["of"])


def _from_plan(folder: Path, names: dict) -> None:
    p = folder / "analyses" / "plan.toml"
    if p.is_file():
        for t in _toml(p).get("test", []):
            names["test"].append(t.get("id"))
            _keys(t.get("spec") or {}, names["variable"])


def _from_files(folder: Path, names: dict) -> None:
    """The crosswalks, and every file the person keeps in the folder outside Anora's own folders."""
    names["dataset"] += [p.stem for p in sorted((folder / "crosswalks").glob("*.tsv"))]
    n = 0
    for root, dirs, files in os.walk(folder):
        dirs[:] = sorted(d for d in dirs if d not in NOT_WALKED)
        for f in sorted(files):
            if f.lower() not in OWN_FILES:
                names["file"] += _file_names(f)
            n += 1
        if n > MAX_WALKED:
            raise OSError(f"more than {MAX_WALKED:,} files")


SOURCES = (("recipes", _from_recipes), ("match tables", _from_matches), ("units", _from_units),
           ("anora.toml", _from_toml), ("sources.tsv", _from_sources), ("analysis log", _from_log),
           ("plan", _from_plan), ("files", _from_files))


def project_names(folder) -> tuple[dict[str, list[str]], list[str]]:
    """({kind: names}, [the sources that could not be read, each with its error's type]) for a project or frame
    folder; see the module docstring."""
    names: dict[str, list[str]] = defaultdict(list)
    problems = []
    folder = Path(folder)
    for what, read in SOURCES:
        try:
            read(folder, names)
        except Exception as e:  # noqa: BLE001 - a report is made even of a broken project: say what was missed
            problems.append(f"{what} ({type(e).__name__})")
    return {k: [n for n in v if isinstance(n, str)] for k, v in names.items()}, problems


# ---- redaction --------------------------------------------------------------------------------------------------

def _trie(words: Iterable[str]) -> str:
    """One regular expression matching any of the (lower-case) words, the longest first: a trie, so a project of
    many thousand names is matched in one pass."""
    root: dict = {}
    for w in words:
        node = root
        for ch in w:
            node = node.setdefault(ch, {})
        node[""] = {}

    def rx(node: dict) -> str:
        end = "" in node
        alts = [re.escape(ch) + rx(child) for ch, child in sorted(node.items()) if ch]
        if not alts:
            return ""
        if len(alts) == 1 and not end:
            return alts[0]
        return "(?:" + "|".join(alts) + ")" + ("?" if end else "")
    return rx(root)


def _variants(path: str) -> set[str]:
    """A folder as it may be written: either slash, doubled backslashes; none for a root ("/", "C:\\")."""
    p = path.rstrip("/\\")
    if len(p) < 3 or re.fullmatch(r"[A-Za-z]:", p):
        return set()
    forms = {p, p.replace("\\", "/"), p.replace("/", "\\")}
    return forms | {f.replace("\\", "\\\\") for f in forms if "\\" in f}


def _under(path: str, home: str) -> str | None:
    """path relative to home (with its leading separator), or None when it is not inside it."""
    h = home.rstrip("/\\")
    if len(path) > len(h) and path[:len(h)].lower() == h.lower() and path[len(h)] in "/\\":
        return path[len(h):]
    return None


class Redactor:
    """The replacement every value of the report passes through (see the module docstring). home and project: a
    folder, or several spellings of one (as given, resolved); names: {kind: names}, kind one of KINDS."""

    def __init__(self, home: str | Iterable[str] | None, project: str | Iterable[str] | None,
                 names: dict[str, Iterable[str]]):
        homes = [home] if isinstance(home, str) else list(home or [])
        projects = [project] if isinstance(project, str) else list(project or [])
        self.table: dict[str, str] = {}
        self.user: str | None = None
        for p in projects:
            for v in _variants(p):
                self.table.setdefault(v.lower(), "<project>")
            for h in homes:
                rel = _under(p, h)
                if rel is not None:
                    for v in _variants("~" + rel):
                        self.table.setdefault(v.lower(), "<project>")
        for h in homes:
            for v in _variants(h):
                self.table.setdefault(v.lower(), "~")
        for kind in KINDS:
            n = 0
            for name in sorted({x.strip() for x in names.get(kind, []) if x and x.strip()}, key=lambda s: (s.lower(), s)):
                if name.lower() in self.table or (name.isdigit() and len(name) < 4):
                    continue
                n += 1
                self.table[name.lower()] = f"<{kind} {n}>"
        for p in projects:
            base = re.split(r"[\\/]", p.rstrip("/\\"))[-1]
            if len(base) >= 3:
                self.table.setdefault(base.lower(), "<project>")
        if homes:
            user = re.split(r"[\\/]", homes[0].rstrip("/\\"))[-1]
            if len(user) >= 2 and user.lower() not in self.table:
                self.user = user.lower()
                self.table[self.user] = "<user>"
        body = _trie(self.table)
        self.rx = re.compile(rf"(?<!{_ALNUM})(?:{body})(?!{_ALNUM})", re.IGNORECASE) if body else None

    def _sub(self, m: re.Match) -> str:
        """The placeholder of a match; the user's name only as a whole word (user_routes.py is not a name)."""
        got = m.group(0).lower()
        if got == self.user:
            s, a, b = m.string, m.start(), m.end()
            if (a > 0 and _WORD.match(s[a - 1])) or (b < len(s) and _WORD.match(s[b])):
                return m.group(0)
        return self.table.get(got, "<name>")

    def __call__(self, text: str) -> str:
        """text with each line ending as \\n, no control character but tab and newline, and every name replaced."""
        text = _CONTROL.sub("", text.replace("\r\n", "\n").replace("\r", "\n"))
        return self.rx.sub(self._sub, text) if self.rx else text


# ---- the report -------------------------------------------------------------------------------------------------

def page_fields(body) -> dict[str, str]:
    """What of a page's body enters the report: PAGE_FIELDS only, each as one line of at most MAX_FIELD characters."""
    out: dict[str, str] = {}
    if not isinstance(body, dict):
        return out
    for k in PAGE_FIELDS:
        v = body.get(k)
        if isinstance(v, bool):
            v = "true" if v else "false"
        elif isinstance(v, int | float):
            v = str(v)
        elif not isinstance(v, str):
            continue
        out[k] = " ".join(_CONTROL.sub(" ", v).split())[:MAX_FIELD]
    return out


def _version(name: str) -> str | None:
    try:
        return metadata.version(name)
    except metadata.PackageNotFoundError:
        return None


def _extras() -> str:
    """The extras of Anora whose every package is installed, e.g. "geo, server"."""
    try:
        md = metadata.metadata("anora")
        reqs = metadata.requires("anora") or []
    except metadata.PackageNotFoundError:
        return "unknown (Anora is not installed as a package)"
    got = []
    for extra in sorted(md.get_all("Provides-Extra") or []):
        pkgs = [re.match(r"[A-Za-z0-9._-]+", r).group(0) for r in reqs
                if re.search(rf"extra\s*==\s*['\"]{re.escape(extra)}['\"]", r)]
        if pkgs and all(_version(p) for p in pkgs):
            got.append(extra)
    return ", ".join(got) or "none"


def _anora_lines() -> list[tuple[str, str]]:
    from anora.buildinfo import version_line
    pk = [f"{n} {v}" for n in PACKAGES if (v := _version(n))]
    return [("Anora", version_line().removeprefix("anora ")),
            ("Python", f"{platform.python_version()} ({platform.python_implementation()})"),
            ("system", f"{platform.system()} {platform.release()} {platform.machine()}".strip()),
            ("extras installed", _extras()), ("packages", ", ".join(pk))]


def _page_lines(page: dict | None) -> list[tuple[str, str]]:
    if page is None:
        return [("page", "none (made with `anora report`)")]
    got = page_fields(page)
    return [(k, got[k]) for k in PAGE_FIELDS if k in got] or [("page", "sent nothing")]


def _project_lines(folder: Path | None) -> list[tuple[str, str]]:
    if folder is None or not (folder / "anora.toml").is_file():
        return [("project", "none" if folder is None else "none (a frame folder)")]
    out = []
    t = _toml(folder / "anora.toml")
    out.append(("format_version", str(t.get("project", {}).get("format_version", "not written"))))
    out.append(("datasets", str(len(list((folder / "recipes").glob("*.toml"))))))
    out.append(("levels", str(len(t.get("levels", {}).get("names", [])))))
    units = folder / "build" / "frame" / "units.parquet"
    if units.is_file():
        try:
            import pyarrow.parquet as pq
            out.append(("units", f"{pq.ParquetFile(units).metadata.num_rows:,}"))
        except Exception as e:  # noqa: BLE001 - said in the report, which goes on
            out.append(("units", f"could not be read ({type(e).__name__})"))
    else:
        out.append(("frame", "not built"))
    log = folder / "analyses" / "log.jsonl"
    if not log.is_file():
        out.append(("analysis log", "none"))
        return out
    from anora.analysis.log import read_log
    from anora.analysis.verify_log import verify
    lines = [x for x in log.read_text(encoding="utf-8").split("\n") if x.strip()]
    out.append(("log lines", f"{len(lines):,}"))
    try:
        tests = read_log(folder)
        hidden = sum(bool(e.get("cleared")) for e in tests)
        out.append(("tests", f"{len(tests):,}" + (f" ({hidden} hidden)" if hidden else "")))
    except Exception as e:  # noqa: BLE001 - said in the report, which goes on
        out.append(("tests", f"could not be read ({type(e).__name__})"))
    try:
        ok, said = verify(log)
        out.append(("chain", "verifies" if ok else "does not verify: " + " ".join(said[:2])))
    except Exception as e:  # noqa: BLE001 - said in the report, which goes on
        out.append(("chain", f"could not be checked ({type(e).__name__})"))
    return out


def _program_lines() -> list[tuple[str, str]]:
    from anora import external
    out = []
    for name, find, env in (("Stata", external.find_stata, external.STATA_ENV),
                            ("R", external.find_rscript, external.RSCRIPT_ENV)):
        got = find()
        out.append((name, (str(got) if got else "not found") + (f" (${env} is set)" if os.environ.get(env) else "")))
    return out


def _ledger_lines() -> list[tuple[str, str]]:
    from anora import ledger
    lines = ledger.read(limit=10**7)
    if not lines:
        return [("network ledger", "nothing recorded")]
    by: dict[str, Counter] = defaultdict(Counter)
    asked: Counter = Counter()
    may = 0
    for x in lines:
        host = x.get("host")
        if not isinstance(host, str) or not host:
            may += x.get("kind") == "may"
            continue
        by[host][str(x.get("kind"))] += 1
        if x.get("kind") == "page" and isinstance(x.get("n"), int):
            asked[host] += x["n"]
    out = [("network ledger", f"{len(lines):,} lines")]
    for host in sorted(by):
        out.append((host, ", ".join(f"{k} {n}" + (f" ({asked[host]:,} requests)" if k == "page" and asked[host] else "")
                                     for k, n in sorted(by[host].items()))))
    if may:
        out.append(("programs that may use the network on their own", str(may)))
    return out


def _log_tail(n: int) -> tuple[str, list[str]]:
    """(the log file's path, its last n lines, the file before it read first when the current one is short)."""
    from anora import applog
    p = applog.path()
    lines: list[str] = []
    for f in (p.with_name(p.name + ".1"), p):
        try:
            lines += f.read_bytes().decode("utf-8", "replace").replace("\r\n", "\n").replace("\r", "\n").split("\n")
        except OSError:
            continue
        if lines and lines[-1] == "":
            lines.pop()
    return str(p), lines[-n:]


def _section(fn, *args) -> list[tuple[str, str]]:
    try:
        return fn(*args)
    except Exception as e:  # noqa: BLE001 - one part that fails leaves the rest of the report
        return [("could not be read", type(e).__name__)]


def build(project=None, page: dict | None = None, *, now: str | None = None, log_lines: int = LOG_LINES) -> str:
    """The report's text (see the module docstring) for the project or frame folder (None: no project); page: what
    the page sent (filtered by page_fields here); now: the "Made at" time (default the current UTC time)."""
    folder = Path(project).resolve() if project is not None else None
    names, problems = project_names(folder) if folder is not None else ({}, [])
    home = str(Path.home())
    homes = list(dict.fromkeys([home, os.path.realpath(home)]))
    projects = list(dict.fromkeys([str(project), str(folder), os.path.realpath(folder)])) if folder else []
    red = Redactor(homes, projects, names)
    made = now or datetime.now(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")
    from anora import ledger
    out = ["Anora problem report", f"Made at {made}.",
           ("Anora sends this nowhere: read all of it, then attach it to an issue yourself. The home folder is written "
            "as ~, the project folder as <project>, and each dataset, variable, unit, test, file and label of the "
            "project as a numbered placeholder (<dataset 1>, <variable 3>, ...): one placeholder, one name.")]
    if problems:
        out.append("Some names could not be read, so they may be left in the text: " + ", ".join(problems)
                   + ". Look for them before you send it.")
    try:
        log_path, tail = _log_tail(log_lines)
    except Exception as e:  # noqa: BLE001 - said in the report, which goes on
        log_path, tail = "", [f"could not be read ({type(e).__name__})"]
    parts = [("Anora", _section(_anora_lines) + [("settings folder", str(ledger.folder()))]),
             ("Page", _page_lines(page)), ("Project", _section(_project_lines, folder)),
             ("Stata and R", _section(_program_lines)), ("Network", _section(_ledger_lines))]
    for head, rows in parts:
        out += ["", f"## {head}"] + [f"{k}: {red(v)}" if k in PAGE_FIELDS or k in _LABELS else f"{red(k)}: {red(v)}"
                                     for k, v in rows]
    out += ["", f"## Anora's log: the last {f'{len(tail)} lines' if len(tail) > 1 else 'line'} of {red(log_path)}" if tail
            else f"## Anora's log: nothing at {red(log_path)}"]
    out += [red(x) for x in tail]
    return "\n".join(out) + "\n"


_LABELS = {"Anora", "Python", "system", "extras installed", "packages", "settings folder", "page", "project",
           "format_version", "datasets", "levels", "units", "frame", "analysis log", "log lines", "tests", "chain",
           "Stata", "R", "network ledger", "programs that may use the network on their own", "could not be read"}


def cli(project, out, say) -> int:
    """`anora report [--project DIR] [--out FILE]`: the report printed, or written to FILE (UTF-8, LF)."""
    from anora.project import ProjectError
    if project is not None:
        folder = Path(project)
        if not folder.is_dir():
            raise ProjectError(f"{project} is not a folder")
    else:
        here = Path.cwd().resolve()
        folder = next((d for d in (here, *here.parents) if (d / "anora.toml").is_file()), None)
    text = build(folder)
    if out is None:
        say(text.rstrip("\n"))
        return 0
    Path(out).write_text(text, encoding="utf-8", newline="\n")
    say(f"Wrote the problem report to {out}. Nothing was sent: read it, then attach it to an issue yourself.")
    return 0
