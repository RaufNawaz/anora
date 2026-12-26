"""The `anora` command (spec section 9).

    anora new <folder> --country ISO3 [--provider gadm|ocha|local] [--h3 N] [--cap N]
              [--level0 ID [ID ...]] [--study-area-note TEXT]
              [--level path:id_column:name_column[:parent_column]] ...   (local only, coarsest first)
    anora demo <folder>                   the sample, offline: a made-up country of 4 provinces and 48
                                          districts and its datasets (anora.sample), in a new or empty folder
    anora frame build [--project DIR]     fetch what is missing, build the frame and the map's display
                                          geometry, run the checks
    anora frame check [--project DIR]     run the checks on the frame already built
    anora rebuild     [--project DIR] [--plan] [--all]
                                          the build graph (anora.graph): each step (frame with its sources
                                          and checks, each crosswalk, each dataset replayed from its recipe
                                          and saved verdicts) whose inputs or needed steps changed since
                                          build/graph.json recorded it; --plan says what and why, builds
                                          nothing; --all rebuilds every step
    anora data add FILE --level N --key COL [--by code|name] [--parent-col COL] [--columns a,b]
                   [--name KEY] [--sheet NAME]
                                          import a CSV, .xlsx or .dta table: exact matches only; every
                                          other key is listed with its suggestions and the layer is not
                                          written
    anora data add FILE --lat COL --lon COL [--urban-col COL --displacement dhs] [--max-outside N]
                   [--value COL --stat sum|mean]
                                          points (a CSV, .xlsx or .dta table) counted into every unit and
                                          hexagon (anora.ingest.points)
    anora data add FILE.tif [--raster-stat mean|sum] [--weights RASTER] [--band N] [--negatives-valid]
                                          a raster's zonal statistic for every unit and hexagon
    anora data add FILE --polygons POLYGONS --id COL --extensive a,b --intensive c,d [--layer NAME]
    anora data add POLYGONS --id COL --extensive a,b --intensive c,d
                                          values on other polygons moved onto every unit and hexagon by
                                          area (anora.ingest.interpolate); flagged as modelled
    anora data add FILE --old-boundaries CROSSWALK --key COL [--by code|name] --extensive a,b
                   --intensive c [--weights area|population:COLUMN]
                                          a table keyed to a crosswalk's old units, matched to them and
                                          bridged onto the frame's units (anora.ingest.crosswalk);
                                          flagged as modelled
    anora data add LINES --lines [--filter COL=v1,v2] [--measures density,distance,buffer:B]
                   [--population DATASET.COLUMN] [--layer NAME]
                                          roads, rivers, borders (.gpkg, .geojson, .zip): km and km per
                                          km², distance to the nearest line, share within B km
                                          (anora.ingest.lines)
    anora crosswalk add POLYGONS --id COL [--name COL] [--level N] [--key KEY] [--tolerance SHARE]
                                          an older (or newer) boundary set compared with the frame:
                                          each old unit unchanged, renamed, split, merged, redrawn or
                                          no-match, and the frame's units no old unit covers (new)
    anora crosswalk show KEY              a crosswalk's counts by kind, its split and merged units
    anora data confirm KEY SOURCE_KEY UNIT_ID [--parent TEXT]   a person's match for one key
    anora data reject KEY SOURCE_KEY [--parent TEXT]            one key left out, explicitly
    anora data list                       the datasets, their matches and checks
    anora data discard|retire|restore KEY an unused import moved to build/discarded/<date>/; one a logged test
                                          used hidden from the pickers, kept; restore [--folder F] undoes either
    anora status      [--project DIR]     what exists: configuration, sources, frame, checks
    anora open        [--project DIR]     start the local server on the project (its built frame)
    anora start       [--port N]          the start screen (anora.server.launcher): recent projects, open a
                                          folder, the sample, New study; each project opens on its own server
    anora run ID --lang stata|r|python [--project DIR]
                                          run logged test ID's generated code on this machine (300 s
                                          limit) and compare it with the test's estimates to 1e-6; the
                                          result is saved in analyses/runs/<ID>_<lang>.json
    anora export [--project DIR] OUT_DIR [--zip]
                                          write a replication package (README, data, code, results; see
                                          anora.export) into OUT_DIR, new or empty; --zip also OUT_DIR.zip
    anora log verify [--anchor HASH] [--project DIR]
                                          recompute the analysis log's hash chain: the first broken line,
                                          or "intact: N lines, last hash ..."; with --anchor, whether that
                                          hash is in the chain and how many lines came after it
    anora log upgrade [--project DIR]     convert a v1 log (written before the hash chain) to v2 in place,
                                          keeping it as analyses/log.v1.jsonl
    anora paper table ID [ID ...] [--format tex|md|docx|csv] [--out FILE] [--ci] [--stars] [--eform] [--standalone]
    anora paper appendix [--format tex|md|docx] [--out FILE] [--standalone]
    anora paper methods [ID ...] [--format md|tex] [--out FILE] [--standalone]
    anora paper numbers [ID ...] [--out numbers.tex]
                                          paper outputs from the log (anora.paper): a regression table, the
                                          "what was tried" appendix, a methods paragraph from recorded
                                          choices, one LaTeX macro per reported number (and numbers.csv)
    anora plan new [--title T] [--authors A] [--known TEXT] [--blind | --no-blind]
    anora plan add SPEC.json | --from-test ID [--statement TEXT] [--id ID]
    anora plan remove ID | show | seal | amend --reason TEXT | run
    anora plan report [--format md|tex] [--out FILE]
    anora plan export --format osf|json [--out FILE]
                                          pre-registration (anora.analysis.prereg): draft analyses/plan.toml,
                                          seal it into the log's hash chain, record amendments, run the
                                          planned tests, report planned against run (BH within the plan and
                                          across all tests), export for OSF or as JSON (nothing is uploaded)
    anora round open --title T | request TEXT [--round R1] | answer R1.1 ID [ID ...] [--note TEXT] | close
    anora round show | report [--format md|tex] [--out FILE]
                                          referee rounds (anora.analysis.rounds): a round, its requests and
                                          the tests that answer each, kept in the log's hash chain; the
                                          response table with BH within the round and across all tests
    anora review (--git REF | --since HASH) [--out FILE]
                                          the co-author review sheet (anora.analysis.review): log lines and
                                          match verdicts added since a commit or a log line, by author; the log
                                          checked to still begin with what was seen then
    anora config initials [XX]            the initials new test ids take ("rn-4"; anora.userconf, user.json in
                                          the settings folder); logged ids never change
    anora verify PACKAGE [--lang stata|r|python ...] [--anchor HASH] [--timeout S] [--out REPORT.md]
                                          referee mode (anora.export.verify): a replication package folder or
                                          .zip checked without its project: files against MANIFEST.sha256, the
                                          README's sections, the log's hash chain, the sealed plan, and every
                                          shipped script run and compared with the log to a relative 1e-6

Exit codes: 0 done; 1 a frame check FAILed (the frame is still written, to be inspected), or a
dataset check FAILed (an unresolved key, two rows on one unit, a cell that is not a number: its
layer is not written), or `anora run` did not reproduce the test (or could not run the program),
or `anora log verify` found the chain broken (or the anchor not in it, or a v1 log), or `anora verify`
found something that FAILs;
2 the command could not do its work (no project, a provider or download error, invalid
boundaries, a source whose hash differs from sources.tsv, a bad argument).

`anora new` lists every level-0 row of the boundary file (id, name, level-1 units under it, area)
and, with --level0, records a subset of them as the study area; the frame is built from those rows
and everything under them. With no --level0 every row is kept as the file has it.

ANORA_CACHE_DIR, when set, is a download cache shared between projects: providers download there
and the files are copied into the project's build/sources/ (anora.project).
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import sys
import textwrap
import time
from pathlib import Path

from anora import project as proj
from anora.buildinfo import version_line
from anora.fetch import FetchError
from anora.frame.model import ProviderUnavailable
from anora.frame.providers import PROVIDER_NAMES, BoundaryValidationError, provider_label

EXIT_OK, EXIT_FAIL, EXIT_ERROR = 0, 1, 2
ISO3_RE = re.compile(r"^[A-Za-z]{3}$")


class UsageError(Exception):
    """A bad argument, reported as one line with exit code 2."""


# --------------------------------------------------------------------------- output

def _colour_on(stream) -> bool:
    """Colour only on a terminal, and never with NO_COLOR set (no-color.org)."""
    return hasattr(stream, "isatty") and stream.isatty() and not os.environ.get("NO_COLOR")


_COLOURS = {"pass": "32", "warn": "33", "FAIL": "1;31"}


def _result(r: str) -> str:
    """A check's result padded to 6 columns, coloured on a terminal."""
    code = _COLOURS.get(r)
    if code and _colour_on(sys.stdout):
        return f"\033[{code}m{r:<6}\033[0m"
    return f"{r:<6}"


def say(msg: str = "") -> None:
    """Print one line, flushed so progress shows while a long step runs."""
    print(msg, flush=True)


def _width() -> int:
    """The terminal's width held to 60-140 columns, for wrapping."""
    return max(60, min(shutil.get_terminal_size((100, 24)).columns, 140))


def checks_table(rows: list[dict]) -> str:
    """The checks as a table: name, result, then the measured sentence wrapped beneath."""
    w = _width()
    name_w = max(len("check"), *(len(r["check"]) for r in rows)) if rows else 5
    lines = [f"  {'check':<{name_w}}  {'result':<6}  measured"]
    indent = " " * (2 + name_w + 2 + 6 + 2)
    for r in rows:
        wrapped = textwrap.wrap(str(r["measured"]), width=max(30, w - len(indent))) or [""]
        lines.append(f"  {r['check']:<{name_w}}  {_result(r['result'])}  {wrapped[0]}")
        lines += [indent + x for x in wrapped[1:]]
    return "\n".join(lines)


def _size(n: int) -> str:
    """A file size in bytes, KB, MB or GB (1024 each)."""
    for unit in ("bytes", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:,} bytes" if unit == "bytes" else f"{n:,.1f} {unit}"
        n /= 1024
    return str(n)


def _count(n: int, singular: str) -> str:
    """"1 file", "2 files": n with the noun in the right number."""
    return f"{n:,} {singular if n == 1 else singular + 's'}"


def _named(provider: str, version: str) -> str:
    """The provider as the map names it, with its version: "GADM 4.1", "OCHA COD-AB 2026-08-14"."""
    return f"{provider_label(provider)} {version}".strip()


def _secs(t: float) -> str:
    """Seconds to one decimal."""
    return f"{t:.1f} s"


# --------------------------------------------------------------------------- arguments

def parse_level_spec(text: str):
    """`path:id_column:name_column[:parent_column]` -> LocalLevel. A Windows drive letter
    (`C:\\data\\x.gpkg:...`) stays part of the path. parent_column `<containment>` derives the
    parent by containment."""
    from anora.frame.providers.local import LocalLevel
    parts = text.split(":")
    if len(parts) >= 2 and len(parts[0]) == 1 and parts[0].isalpha() and parts[1][:1] in ("\\", "/"):
        parts = [parts[0] + ":" + parts[1], *parts[2:]]
    if len(parts) not in (3, 4) or not all(parts):
        raise UsageError(f"--level {text!r}: expected path:id_column:name_column[:parent_column]")
    path, id_col, name_col = parts[:3]
    parent = parts[3] if len(parts) == 4 else None
    return LocalLevel(path=Path(path), id_column=id_col, name_column=name_col, parent_column=parent)


def _iso3(text: str) -> str:
    """The --country code upper-cased; UsageError unless it is three letters."""
    if not ISO3_RE.match(text.strip()):
        raise UsageError(f"--country {text!r} is not an ISO 3166-1 alpha-3 code (three letters, e.g. IND)")
    return text.strip().upper()


def _project(args) -> proj.Project:
    """The --project folder, else the nearest one at or above the working directory; a project a newer Anora saved
    is refused except by the commands that only read (PLAN_1_0 A15)."""
    p = proj.load(Path(args.project)) if args.project is not None else proj.find(Path.cwd())
    if p.read_only and getattr(args, "func", None) not in (cmd_status, cmd_open, cmd_log_verify, cmd_log_adjust,
                                                            cmd_data_list, cmd_crosswalk_show, cmd_review):
        raise proj.ProjectError(p.read_only)
    return p


# --------------------------------------------------------------------------- anora new

def _describe_line(name: str, d: dict) -> list[str]:
    """One provider's answer, named as the map names it, with the --provider value that picks it."""
    head = f"  {provider_label(name)} (--provider {name})"
    if not d.get("available"):
        return [f"{head}: not available: {d.get('note', '')}"]
    out = [(f"{head}: available; version {d.get('version') or 'not stated'}; "
            f"licence: {d.get('licence') or 'not stated'}")]
    levels = d.get("levels") or []
    if levels:
        out.append("      levels: " + "; ".join(
            f"{lv['level']} {lv['name']} ({lv['n_units']:,} units)" if lv.get("n_units") is not None
            else f"{lv['level']} {lv['name']} (count not known before download)" for lv in levels))
    if d.get("note"):
        out.append(f"      {d['note']}")
    return out


def _list_providers(country: str, cache: Path) -> None:
    """Print what OCHA and GADM offer for the country; a failed request is said, not raised."""
    from anora.frame.providers import get_provider
    say(f"Boundary sources for {country}:")
    for name in ("ocha", "gadm"):
        # GADM can read its levels and counts from a file already downloaded there, not the network.
        p = get_provider(name, cache_dir=cache) if name == "gadm" else get_provider(name)
        try:
            d = p.describe(country)
        except FetchError as e:
            say(f"  {provider_label(name)} (--provider {name}): could not be asked: {str(e).splitlines()[0]}")
            continue
        for line in _describe_line(name, d):
            say(line)


def cmd_new(args) -> int:
    """`anora new`: choose and fetch the boundaries, list the level-0 rows, write the project files."""
    country = _iso3(args.country)
    folder = Path(args.folder)
    if (folder / proj.TOML_NAME).exists():
        raise proj.ProjectError(f"{folder} already holds a project ({proj.TOML_NAME}); nothing was changed")
    if args.h3 is not None and not 1 <= args.h3 <= 15:
        raise UsageError(f"--h3 {args.h3}: the resolution must be between 1 and 15")
    if args.cap is not None and args.cap <= 0:
        raise UsageError(f"--cap {args.cap}: must be positive")
    cap = args.cap if args.cap is not None else proj.DEFAULT_CELL_CAP
    sources_dir = folder / "build" / "sources"
    cache = proj.cache_dir_from_env()
    local = None

    if args.provider == "local":
        from anora.frame.providers.local import LocalProvider
        if not args.level:
            raise UsageError("--provider local needs at least one --level path:id_column:name_column[:parent]")
        levels = [parse_level_spec(t) for t in args.level]
        names = [x.strip() for x in args.level_names.split(",")] if args.level_names else []
        if names and len(names) != len(levels):
            raise UsageError(f"--level-names gives {len(names)} names for {len(levels)} --level mappings")
        for lv, nm in zip(levels, names, strict=False):
            lv.name = nm
        provider = LocalProvider(levels, add_country_level=args.add_country_level,
                                 country_name=args.country_name or "", licence=args.licence or "",
                                 publisher=args.publisher or "")
        d = provider.describe(country)
        say(f"Boundary sources for {country}:")
        for line in _describe_line("local", d):
            say(line)
        why = "The local files are used because --provider local was given."
        local = proj.local_levels_to_toml(levels, add_country_level=args.add_country_level,
                                          country_name=args.country_name or "", licence=args.licence or "",
                                          publisher=args.publisher or "")
    else:
        if args.level:
            raise UsageError("--level is only for --provider local")
        from anora.frame.providers import choose_provider
        _list_providers(country, cache if cache is not None else sources_dir)
        provider, why = choose_provider(country, args.provider)
    say(f"Chosen: {provider_label(provider.name)}. {why}")

    say(f"Fetching boundaries into {sources_dir}" + (f" (download cache {cache})" if cache and local is None
                                                     else "") + " ...")
    t = time.perf_counter()
    bs = proj.fetch_boundaries(provider.name, country, sources_dir, provider=provider,
                               cache_dir=None if local is not None else cache)
    say(f"  read {len(bs.levels)} levels in {_secs(time.perf_counter() - t)}: " + "; ".join(
        f"{lv.level} {lv.name} {len(lv.units):,}" for lv in bs.levels))
    for s in bs.sources:
        say(f"  source {s.key}: {s.path} (sha256 {s.sha256[:12]}...)")

    rows0 = proj.level0_rows(bs)
    say(f"Level-0 rows in the boundary file ({len(rows0)}), as the source names them:")
    say(f"  {'id':<12} {'level-1 units':>13} {'area km²':>14}  name")
    for r in rows0:
        say(f"  {r['id']:<12} {r['n_level1']:>13,} {r['area_km2']:>14,.0f}  {r['name']}")

    p = proj.create(folder, bs, h3_res=args.h3, cap=cap, local=local, level0=args.level0,
                    study_area_note=args.study_area_note or "",
                    study_area_label=args.study_area_label or "")
    if p.level0_excluded:
        say(f"Study area: level-0 {'row' if len(p.level0_included) == 1 else 'rows'} "
            f"{', '.join(p.level0_included)} included; {', '.join(p.level0_excluded)} excluded, "
            f"with every unit under them.")
        if not p.study_area_note:
            say("  Reminder: this choice is recorded in anora.toml without a stated reason; "
                "--study-area-note \"...\" records one (or edit [study_area] note).")
    else:
        n = len(p.level0_included)
        say(f"Study area: {'the one level-0 row' if n == 1 else f'all {n:,} level-0 rows'} included, "
            f"as the file has {'it' if n == 1 else 'them'}.")
    if p.study_area_note:
        say(f"  Note recorded: {p.study_area_note}")
    if p.study_area_label:
        say(f"  Label recorded: {p.study_area_label}")
    elif len(p.level0_included) > 1:
        say("  The study area is made of several level-0 rows and has no label; "
            "--study-area-label \"...\" records what you call it (or edit [study_area] label).")
    from anora.frame.grid import expected_cells
    _, area = proj.outline_crs_and_area(proj.filter_study_area(bs, p.level0_included))
    how = "as given by --h3" if args.h3 is not None else f"the finest from 3 to 7 expected under {cap:,} hexagons"
    say(f"Created the project {p.folder}:")
    say(f"  {proj.TOML_NAME}: {bs.country_name} ({country}), {_named(bs.provider, bs.version)}, "
        f"{'redistributable' if bs.redistributable else 'not redistributable'}")
    say(f"  projection: {p.crs}")
    say(f"  H3 resolution {p.h3_res} ({how}; about {expected_cells(area, p.h3_res):,.0f} hexagons over "
        f"{area:,.0f} km²), parent resolution {p.h3_parent_res}")
    say(f"  {proj.SOURCES_NAME}: {_count(len(bs.sources), 'file')}; .gitignore: build/")
    say(f"  {_count(len(bs.notes), 'note')} about the boundaries {'is' if len(bs.notes) == 1 else 'are'} "
        f"in {proj.TOML_NAME}")
    if not bs.redistributable:
        say("  These boundaries may not be redistributed: build/ stays out of git (it is in .gitignore).")
    say(f"Next: anora frame build --project {p.folder}")
    return EXIT_OK


# --------------------------------------------------------------------------- frame build / check

def _run_checks_timed(frame, step=None) -> list[dict]:
    """Every frame check in order, each printed with its time."""
    from anora.frame.checks import CHECKS
    rows = []
    for i, c in enumerate(CHECKS):
        step and step(f"Running check {i + 1} of {len(CHECKS)}")
        t = time.perf_counter()
        rows.append(c(frame))
        say(f"  {rows[-1]['check']}: {rows[-1]['result']} ({_secs(time.perf_counter() - t)})")
    return rows


def _report_checks(p: proj.Project, rows: list[dict], frame_written: bool) -> int:
    """Write checks/frame.csv and print the table; EXIT_FAIL on any FAIL."""
    from anora.frame.checks import any_failed, write_checks
    path = write_checks(rows, p.checks_path)
    say(f"Checks (written to {path}):")
    say(checks_table(rows))
    failed = [r["check"] for r in rows if r["result"] == "FAIL"]
    warned = [r["check"] for r in rows if r["result"] == "warn"]
    if any_failed(rows):
        tail = (f" The frame was still written to {p.frame_dir}, so it can be inspected; do not use it "
                f"until the check passes.") if frame_written else ""
        say(f"FAIL: {', '.join(failed)}.{tail}")
        return EXIT_FAIL
    say(f"All {len(rows)} checks passed" + (f" ({len(warned)} with a warning: {', '.join(warned)})"
                                             if warned else "") + ".")
    return EXIT_OK


def build_project(p: proj.Project, step=None) -> int:
    """Fetch what is missing, build and write the frame and display geometry, run the checks; step(text), when
    given, is called before each step (the start screen's job shows it and may stop there, anora.server.launcher)."""
    from anora.frame.build import build_frame
    from anora.frame.io import FILES, META_FILE, write_frame
    say(f"Project {p.folder}: {p.country_name} ({p.country}), {_named(p.provider, p.provider_version)}, "
        f"H3 resolution {p.h3_res}")
    step and step("Reading the boundaries")
    t = time.perf_counter()
    bs = proj.obtain_boundaries(p, log=lambda m: say("  " + m))
    say(f"  boundaries read in {_secs(time.perf_counter() - t)}: " + "; ".join(
        f"{lv.level} {lv.name} {len(lv.units):,}" for lv in bs.levels))
    if p.h3_parent_res != p.h3_res - 1:              # anora.toml is editable; the builder assumes one coarser
        raise proj.ProjectError(f"{p.toml_path}: h3_parent_res is {p.h3_parent_res}; the frame builder uses "
                                f"one coarser than h3_res ({p.h3_res - 1})")
    step and step(f"Building the frame at H3 resolution {p.h3_res}")
    t = time.perf_counter()
    frame = build_frame(bs, h3_res=p.h3_res, cap=p.cell_cap)
    say(f"  frame built in {_secs(time.perf_counter() - t)}: {len(frame.units):,} units, "
        f"{_count(len(frame.grid), 'hexagon')}, {_count(len(frame.neighbours), 'neighbour row')}, "
        f"{int(frame.crosswalk['assigned_by_nearest'].sum()):,} assigned to the nearest unit")
    if frame.crs != p.crs:                           # not the project's boundaries: refuse before writing
        raise proj.ProjectError(f"the projection derived from the boundaries is {frame.crs!r}, but "
                                f"{proj.TOML_NAME} records {p.crs!r}; the boundaries are not the ones the "
                                f"project was created from. Nothing was written.")
    step and step("Writing the frame")
    t = time.perf_counter()
    write_frame(frame, p.frame_dir)
    say(f"  written to {p.frame_dir} in {_secs(time.perf_counter() - t)}:")
    if p.level0_included is not None:
        proj.write_study_area(p)
    for name in [*FILES.values(), META_FILE, proj.STUDY_AREA_FILE]:
        f = p.frame_dir / name
        if f.is_file():
            say(f"    {name}: {_size(f.stat().st_size)}")
    step and step("Writing the map's geometry")
    _write_display(frame, p)
    say("Running the checks:")
    rows = _run_checks_timed(frame, step)
    return _report_checks(p, rows, frame_written=True)


def _write_display(frame, p: proj.Project) -> None:
    """The map's simplified geometry, one file per level (anora.frame.display)."""
    from anora.frame.display import write_display
    t = time.perf_counter()
    written = write_display(frame, p.frame_dir)
    say(f"  display geometry written in {_secs(time.perf_counter() - t)}:")
    for path, info in written:
        say(f"    {path.parent.name}/{path.name}: {_size(path.stat().st_size)}; tolerance "
            f"{info['tolerance_m']:,} m; {_count(info['parts_dropped'], 'small part')} not drawn")


def cmd_frame_build(args) -> int:
    """`anora frame build`."""
    return build_project(_project(args))


def cmd_frame_check(args) -> int:
    """`anora frame check`: the checks again on the frame on disk, nothing rebuilt."""
    from anora.frame.io import META_FILE, read_frame
    p = _project(args)
    if not (p.frame_dir / META_FILE).is_file():
        raise proj.ProjectError(f"no frame has been built in {p.frame_dir}; run `anora frame build` first")
    t = time.perf_counter()
    frame = read_frame(p.frame_dir)
    say(f"Read the frame in {p.frame_dir} ({_secs(time.perf_counter() - t)}): "
        f"{_count(len(frame.units), 'unit')}, {_count(len(frame.grid), 'hexagon')}")
    say("Running the checks:")
    rows = _run_checks_timed(frame)
    return _report_checks(p, rows, frame_written=False)


def cmd_rebuild(args) -> int:
    """`anora rebuild [--plan] [--all]`: the stale steps of anora.graph, in build order."""
    from anora import graph
    from anora.ingest import crosswalk as cw
    from anora.ingest import recipe as rc
    p = _project(args)
    try:
        ns = graph.nodes(p)
    except ValueError as e:
        raise UsageError(str(e)) from None
    if args.plan:
        rows = graph.plan(p, args.all)
        for r in rows:
            say(f"{'rebuild' if r['stale'] else 'ok':<8} {r['name']}" + (f": {r['why']}" if r["why"] else "")
                + (f" (needs {', '.join(r['unknown'])}, which no step makes)" if r["unknown"] else ""))
        n = sum(r["stale"] for r in rows)
        say(f"{_count(n, 'step')} of {len(rows)} would be rebuilt; nothing was done (build/graph.json).")
        _say_stale_tests(p)
        return EXIT_OK
    rec = graph.read_record(p)
    # graph.record() updates outs, so a later step is stale only if a step it needs came out different.
    outs = {n: (rec.get(n) or {}).get("out") for n in ns}
    code, failed, done, up = EXIT_OK, set(), 0, 0
    reran: dict = {}                    # code files run in this rebuild, so a file making two variables runs once
    say("Rebuild: each step whose inputs or needed steps changed since build/graph.json recorded it"
        + (" (--all: every step)" if args.all else "") + ".")
    for name, node in ns.items():
        # Not built on a step that FAILed; it counts as failed in turn, so its own dependants skip too.
        blocked = [x for x in node.needs if x in failed]
        if blocked:
            say(f"{name}: not rebuilt: {', '.join(blocked)} failed")
            failed.add(name)
            continue
        why = "asked for (--all)" if args.all else graph.why_stale(p, node, rec.get(name), outs, set())
        if why is None:
            say(f"{name}: up to date")
            up += 1
            continue
        say(f"{name}: {why}")
        kind, _, key = name.partition(":")
        if kind == "frame":
            step = build_project(p)
        elif kind == "crosswalk":
            say(f"  rebuilding crosswalks/{key}.tsv from crosswalks/{key}.toml")
            step = _report_crosswalk(p, cw.replay_crosswalk(p, key))
        elif rc.read_recipe(p, key).kind == "code":
            from anora.workbench.variables import rebuild_step
            step = rebuild_step(p, key, reran, say)
        else:
            say(f"  replaying recipes/{key}.toml with matches/{key}.tsv")
            step = _report_import(p, rc.replay(p, key))
        done += 1
        code = max(code, step)
        if step == EXIT_OK:
            graph.record(p, name, node, outs)
        else:
            failed.add(name)
    say(f"{_count(done, 'step')} rebuilt, {up} up to date" + (f", {len(failed)} failed or blocked." if failed else "."))
    _say_stale_tests(p)
    return code


def _say_stale_tests(p: proj.Project) -> None:
    """The logged tests whose data changed since they ran, if any (a re-run from the Log view is a new test)."""
    from anora import graph
    try:
        ids = graph.stale_tests(p)
    except (proj.ProjectError, OSError, ValueError, KeyError):
        return                                  # no frame or no readable log yet: nothing to say
    if ids:
        say(f"{_count(len(ids), 'logged test')} ran on data that has changed since: "
            + ", ".join(f"#{i}" for i in ids) + ". Re-run them to compare; the log keeps both.")


# --------------------------------------------------------------------------- data

KIND_TEXT = {"points": "points counted into every unit and hexagon",
             "raster": "raster summarised over every unit and hexagon",
             "polygons": "other polygons' values interpolated onto every unit and hexagon by area",
             "bridged": "a table on old boundaries, bridged onto the frame's units through a crosswalk",
             "lines": "lines measured on every unit and hexagon",
             "code": "a variable kept from a run of a code file (anora.workbench)"}


def _noted(p: proj.Project, name: str, code: int) -> int:
    """An import's exit code, after recording the step in build/graph.json when it succeeded (anora.graph)."""
    if code == EXIT_OK:
        from anora import graph
        graph.note_built(p, name)
    return code


def _report_import(p: proj.Project, res, max_shown: int = 50) -> int:
    """Print an import (kind, matches, unresolved keys), then its checks and layer; the exit code."""
    from anora.ingest import recipe as rc
    r = res.recipe
    if r.kind != "table":
        say(f"  {KIND_TEXT[r.kind]}" + (" (no matching step)" if r.kind != "bridged" else
                                        f": crosswalk {r.options['crosswalk']}, weights {r.options['weights']}"))
        for c in r.columns:
            say(f"  {c['name']}: " + ("modelled; " if c.get("modelled") else "") + str(c.get("method", "")))
    if r.kind not in ("table", "bridged"):
        return _report_checks_and_layer(p, res)
    if r.kind == "table":
        level = f"{p.level_names.get(r.level, '')} (level {r.level})".strip()
        say(f"  matched at {level} by {r.by}, key column {r.key_column!r}"
            + (f", parent column {r.parent_column!r}" if r.parent_column else "") + ":")
    else:
        say(f"  matched to the old units of crosswalk {r.options['crosswalk']} by {r.by}, key column {r.key_column!r}:")
    say(f"  {'source key':<32} {'how':<11} unit")
    for x in res.rows[:max_shown]:
        key = x["source_key"] + (f" ({x['source_parent']})" if x["source_parent"] else "")
        unit = f"{x['unit_id']} {x['unit_name']}" if x["unit_id"] else "-"
        say(f"  {key:<32} {x['how']:<11} {unit}")
    if len(res.rows) > max_shown:
        say(f"  ... and {len(res.rows) - max_shown:,} more in {p.relative(rc.matches_path(p, r.key))}")
    if res.unresolved:
        say(f"Unresolved ({len(res.unresolved):,}); confirm or reject each, one by one:")
        for x in res.unresolved:
            sug = "; ".join(f"{s['unit_id']} {s['name']}" + (f" in {s['parent_name']}" if s["parent_name"] else "")
                            + f" ({s['ratio']:.2f})" for s in x["suggestions"]) or "none"
            say(f"  {x['source_key']!r}" + (f" (parent {x['source_parent']!r})" if x["source_parent"] else "")
                + f": {x['how']}" + (f", {x['note']}" if x["note"] else "") + f"; suggestions: {sug}")
        x = res.unresolved[0]
        par = f' --parent "{x["source_parent"]}"' if x["source_parent"] else ""
        say(f'  e.g. anora data confirm {r.key} "{x["source_key"]}" UNIT_ID{par}   or   '
            f'anora data reject {r.key} "{x["source_key"]}"{par}')
    for v in res.dropped:
        say(f"  note: {v['source_key']!r} is no longer in the file; its verdict ({v['how']}) was dropped")
    return _report_checks_and_layer(p, res)


def _report_checks_and_layer(p: proj.Project, res) -> int:
    """Print the dataset's checks; EXIT_FAIL (no layer written) on a FAIL."""
    from anora.ingest import recipe as rc
    r = res.recipe
    say(f"Checks (written to {p.relative(rc.checks_path(p, r.key))}):")
    say(checks_table(res.checks))
    if res.failed:
        failed = [c["check"] for c in res.checks if c["result"] == "FAIL"]
        say(f"FAIL: {', '.join(failed)}. Nothing was written to build/layers for {r.key}.")
        return EXIT_FAIL
    say(f"Layer written: {p.relative(res.layer)} ({_count(len(r.columns), 'column')}: "
        f"{', '.join(r.column_names)})")
    return EXIT_OK


# Which kind of import each `data add` option belongs to (the file's extension and --lat or --polygons
# decide the kind; an option of another kind is refused rather than ignored).
READING = ("encoding", "delimiter", "decimal")      # a CSV's reading: only the kinds that read a table take it
KIND_OPTIONS = {
    "table": ("level", "key", "by", "parent_col", "columns", *READING),
    "points": ("lat", "lon", "urban_col", "displacement", "max_outside", "value", "stat", *READING),
    "raster": ("raster_stat", "weights", "band", "negatives_valid"),
    "polygons": ("polygons", "id", "extensive", "intensive", "layer", *READING),
    "bridged": ("old_boundaries", "key", "by", "extensive", "intensive", "weights", *READING),
    "lines": ("lines", "filter", "measures", "population", "layer"),
}
OPTION_DEFAULTS = {"by": "name", "displacement": "none", "max_outside": 0, "stat": "sum", "raster_stat": "mean",
                   "band": 1, "negatives_valid": False, "lines": False}


def _names(text: str | None) -> list[str]:
    """"a, b," -> ["a", "b"]; None or "" -> []."""
    return [c.strip() for c in text.split(",") if c.strip()] if text else []


def _data_kind(args) -> str:
    """The import kind from the file and options; UsageError for another kind's option or a missing one."""
    from anora.ingest.table import detect_kind
    kind = detect_kind(Path(args.file).name)[0]
    if args.old_boundaries:
        kind = "bridged"
    elif args.lines:
        kind = "lines"
    elif args.polygons or kind == "polygons":
        kind = "polygons"
    elif kind == "table" and (args.lat or args.lon):
        kind = "points"
    # Options of other kinds set away from their defaults; dict.fromkeys drops repeats, keeping order.
    given = list(dict.fromkeys(o for k, opts in KIND_OPTIONS.items() if k != kind for o in opts
                               if o not in KIND_OPTIONS[kind] and getattr(args, o) not in (None, OPTION_DEFAULTS.get(o))))
    if given:
        raise UsageError(f"{Path(args.file).name} is read as {kind}; "
                         + ", ".join("--" + o.replace("_", "-") for o in given) + " belong to another kind of import")
    need = {"table": ("level", "key"), "points": ("lat", "lon"), "polygons": ("id",), "raster": (),
            "bridged": ("key",), "lines": ()}[kind]
    missing = ["--" + o for o in need if getattr(args, o) is None]
    if missing:
        raise UsageError(f"{Path(args.file).name} is read as {kind}: give {' and '.join(missing)}")
    return kind


def cmd_data_add(args) -> int:
    """`anora data add FILE ...`: one import of whichever kind _data_kind finds."""
    from anora.ingest import crosswalk, interpolate, lines, points, raster
    from anora.ingest import recipe as rc
    from anora.ingest.table import dataset_key
    p = _project(args)
    path = Path(args.file)
    if not path.is_file():
        raise UsageError(f"{path} does not exist")
    kind = _data_kind(args)
    # Only a raster's --weights is a file; bridging's is "area" or "population:COL".
    for extra in (args.weights if kind == "raster" else None, args.polygons):
        if extra and not Path(extra).is_file():
            raise UsageError(f"{extra} does not exist")
    key = args.name or dataset_key(path.name)
    if kind == "points":
        res = points.add_points(p, path, key=key, lat=args.lat, lon=args.lon, sheet=args.sheet,
                                urban_column=args.urban_col or "", displacement=args.displacement,
                                max_outside=args.max_outside, value_column=args.value or "", value_stat=args.stat,
                                encoding=args.encoding, delimiter=args.delimiter, decimal=args.decimal)
    elif kind == "raster":
        res = raster.add_raster(p, path, key=key, stat=args.raster_stat, band=args.band, weights=args.weights,
                                negatives_valid=args.negatives_valid)
    elif kind == "bridged":
        res = crosswalk.add_bridged(p, path, key=key, crosswalk=args.old_boundaries, key_column=args.key, by=args.by,
                                    extensive=_names(args.extensive), intensive=_names(args.intensive),
                                    weights=args.weights or "area", sheet=args.sheet, encoding=args.encoding,
                                    delimiter=args.delimiter, decimal=args.decimal)
    elif kind == "lines":
        res = lines.add_lines(p, path, key=key, measures=_names(args.measures) or None, filter=args.filter or "",
                              population=args.population or "", layer=args.layer)
    elif kind == "polygons":
        res = interpolate.add_polygons(p, path, key=key, id_column=args.id, extensive=_names(args.extensive),
                                       intensive=_names(args.intensive), polygons=args.polygons, layer=args.layer,
                                       sheet=args.sheet, encoding=args.encoding, delimiter=args.delimiter,
                                       decimal=args.decimal)
    else:
        res = rc.add_dataset(p, path, key=key, level=args.level, key_column=args.key, by=args.by,
                             parent_column=args.parent_col or "", columns=_names(args.columns) or None, sheet=args.sheet,
                             encoding=args.encoding, delimiter=args.delimiter, decimal=args.decimal)
    r = res.recipe
    sheet = f", sheet {r.sheet!r}" if r.sheet else ""
    rows = f", {_count(r.rows, 'row')}" if kind != "raster" else ""
    say(f"Dataset {key}: {r.file} ({r.format}{sheet}{rows}, sha256 {r.sha256[:12]}...), "
        f"copied to {p.relative(rc.source_path(p, r))}")
    for role in ("weights", "polygons"):
        if r.options.get(f"{role}_file"):
            say(f"  {role}: {r.options[f'{role}_file']} (sha256 {r.options[f'{role}_sha256'][:12]}...), copied to "
                f"{p.relative(rc.role_path(p, r, role))}")
    if kind not in ("table", "bridged"):
        say(f"  recipe: {p.relative(rc.recipe_path(p, key))}")
        return _noted(p, f"dataset:{res.recipe.key}", _report_import(p, res))
    say(f"  recipe: {p.relative(rc.recipe_path(p, key))}; matches: {p.relative(rc.matches_path(p, key))}")
    if res.left_out:
        say(f"  columns left out (no number in them): {', '.join(res.left_out)}")
    return _noted(p, f"dataset:{res.recipe.key}", _report_import(p, res))


def _verdict(args, unit_id: str | None) -> int:
    """Save one confirm (unit_id) or reject (None); replay the import once no key is unresolved."""
    from anora.ingest import recipe as rc
    p = _project(args)
    row, left = rc.set_verdict(p, args.dataset, args.source_key, unit_id, args.parent)
    what = f"confirmed as {row['unit_id']} {row['unit_name']}" if unit_id else "rejected (left out)"
    par = f" (parent {row['source_parent']!r})" if row["source_parent"] else ""
    say(f"{args.dataset}: {row['source_key']!r}{par} {what}; saved in {p.relative(rc.matches_path(p, args.dataset))}")
    if left:
        say(f"{_count(left, 'key')} still unresolved; the layer is written when none is.")
        return EXIT_OK
    say("No key is unresolved: importing.")
    return _noted(p, f"dataset:{args.dataset}", _report_import(p, rc.replay(p, args.dataset)))


def cmd_data_confirm(args) -> int:
    """`anora data confirm`."""
    return _verdict(args, args.unit_id)


def cmd_data_reject(args) -> int:
    """`anora data reject`."""
    return _verdict(args, None)


def cmd_data_list(args) -> int:
    """`anora data list`: each dataset, its matches, checks and layer."""
    from anora.ingest import recipe as rc
    from anora.ingest.remove import discarded
    p = _project(args)
    keys = rc.list_keys(p)
    if gone := discarded(p):
        say(f"Discarded (`anora data restore KEY` puts one back): {', '.join(d['key'] for d in gone)}")
    if not keys:
        say("No datasets yet (anora data add FILE --level N --key COLUMN).")
        return EXIT_OK
    for key in keys:
        d = rc.describe(p, key)
        counts = ", ".join(f"{n:,} {h}" for h, n in sorted(d["matches"].items())) or "not matched"
        state = "not imported" if d["checks"] is None else "FAIL" if d["failed"] else "checks pass"
        how = (f"level {d['level']} by {d['by']}; {counts}" if d["kind"] == "table" else KIND_TEXT[d["kind"]]
               + (f" ({d['options']['crosswalk']}); {counts}" if d["kind"] == "bridged" else ""))
        rows = f", {_count(d['rows'], 'row')}" if d["kind"] != "raster" else ""
        say(f"{key}: {d['file']} ({d['format']}{rows}), {how}; {state}; "
            f"layer {'written' if d['layer'] else 'not written'}{'; retired' if d['retired'] else ''}")
        say(f"  columns: {', '.join(c['name'] for c in d['columns'])}")
    return EXIT_OK


def cmd_data_remove(args) -> int:
    """`anora data discard|retire|restore KEY` (decision 5; anora.ingest.remove)."""
    from anora.ingest import remove as rm
    p, key, what = _project(args), args.dataset, args.data_command
    m = rm.restore(p, key, args.folder) if what == "restore" else {"discard": rm.discard, "retire": rm.retire}[what](p, key)
    if what == "retire":
        say(f"Retired {key}: hidden from the pickers; every file kept, so the log verifies and its tests re-run "
            f"(`anora data restore {key}` un-retires it).")
    elif m.get("restored") == "retired":
        say(f"Un-retired {key}: offered in the pickers again.")
    elif what == "restore":
        say(f"Put back {key}: {_count(len(m['files']), 'file')} moved back from {m['folder']}/, as they were.")
    else:
        say(f"Discarded {key}: {_count(len(m['files']), 'file')} moved to {m['folder']}/ (nothing deleted); "
            f"`anora data restore {key}` puts them back.")
    return EXIT_OK


# --------------------------------------------------------------------------- crosswalks

def _report_crosswalk(p: proj.Project, xw, max_shown: int = 50) -> int:
    """Print a crosswalk's counts, split and merged units and checks; EXIT_FAIL (no .tsv) on a FAIL."""
    from anora.ingest import crosswalk as cw
    m = xw.meta
    level = f"{p.level_names.get(m['level'], '')} (level {m['level']})".strip()
    say(f"  compared with {level}; slivers below {m['sliver_tolerance']:.2%} of both units' area are not weights")
    if xw.rows:
        say("  " + ", ".join(f"{n:,} {k}" for k, n in xw.counts.items()) + " (old units; new: frame units no old "
            "unit covers; sliver: pieces)")
        for kind, arrow in (("split", "->"), ("merged", "<-")):
            by: dict[str, tuple[str, list[dict]]] = {}
            for r in xw.rows:
                if r["kind"] == kind:
                    head = r["old_id"] if kind == "split" else r["unit_id"]
                    by.setdefault(head, (r["old_name"] if kind == "split" else r["unit_name"], []))[1].append(r)
            if by:
                say(f"  {kind} ({len(by):,}):")
            for head, (name, rs) in list(by.items())[:max_shown]:
                parts = [f"{r['unit_id']} {r['unit_name']} ({r['share_of_old']:.1%})" if kind == "split" else
                         f"{r['old_id']} {r['old_name']}".strip() for r in rs]
                say(f"    {head} {name}".rstrip() + f" {arrow} " + ", ".join(parts))
            if len(by) > max_shown:
                say(f"    ... and {len(by) - max_shown:,} more in crosswalks/{xw.key}.tsv")
    say(f"Checks (written to crosswalks/{xw.key}.checks.csv):")
    say(checks_table(xw.checks))
    if xw.failed:
        say(f"FAIL: {', '.join(c['check'] for c in xw.checks if c['result'] == 'FAIL')}. "
            f"crosswalks/{xw.key}.tsv was not written.")
        return EXIT_FAIL
    say(f"Written: {p.relative(cw.crosswalks_dir(p) / (xw.key + '.tsv'))} ({_count(len(xw.rows), 'row')})")
    return EXIT_OK


def cmd_crosswalk_add(args) -> int:
    """`anora crosswalk add`."""
    from anora.ingest import crosswalk as cw
    p = _project(args)
    path = Path(args.file)
    if not path.is_file():
        raise UsageError(f"{path} does not exist")
    xw = cw.build_crosswalk(p, path, args.id, args.name, args.level, key=args.key, tolerance=args.tolerance)
    m = xw.meta
    say(f"Crosswalk {xw.key}: {m['file']} ({m['format']}, sha256 {m['sha256'][:12]}...), copied to "
        f"{p.relative(cw.source_file(p, xw.key, m))}; recipe crosswalks/{xw.key}.toml")
    return _noted(p, f"crosswalk:{xw.key}", _report_crosswalk(p, xw))


def cmd_crosswalk_show(args) -> int:
    """`anora crosswalk show`: EXIT_FAIL while it has never been built."""
    from anora.ingest import crosswalk as cw
    p = _project(args)
    xw = cw.read_crosswalk(p, args.key)
    m = xw.meta
    say(f"Crosswalk {xw.key}: {m['file']} (sha256 {m['sha256'][:12]}...), id column {m['id_column']!r}"
        + (f", name column {m['name_column']!r}" if m["name_column"] else ""))
    if not xw.checks:
        say("  not built yet (anora rebuild)")
        return EXIT_FAIL
    return _report_crosswalk(p, xw)


# --------------------------------------------------------------------------- status

def cmd_status(args) -> int:
    """`anora status`: configuration, sources, frame files and checks; reads only."""
    import json

    from anora.frame.io import FILES, META_FILE
    p = _project(args)
    say(f"Project {p.folder}")
    say(f"  {p.country_name} ({p.country}); boundaries {_named(p.provider, p.provider_version)}; "
        f"{'redistributable' if p.redistributable else 'not redistributable'}")
    say(f"  licence: {p.licence}")
    say(f"  projection: {p.crs}")
    say(f"  H3 resolution {p.h3_res}, parent {p.h3_parent_res} (at most {p.cell_cap:,} hexagons by default)")
    say("  levels: " + "; ".join(f"{n} {p.level_names[n]} / {p.level_names_plural.get(n, '')}"
                                  for n in sorted(p.level_names)))
    if p.level0_included is None:
        say("  study area: not recorded (every level-0 row of the file is used)")
    else:
        def named(ids):
            """The ids, each with its level-0 name, comma-separated; "none" when there is none."""
            return ", ".join(f"{i} ({p.level0_names.get(i, '')})" for i in ids) or "none"
        say(f"  study area: level-0 rows included: {named(p.level0_included)}; excluded: "
            f"{named(p.level0_excluded)}")
        say(f"  study area note: {p.study_area_note or '(none stated)'}")
        say(f"  study area label: {p.study_area_label or '(none stated)'}")
    say("Sources (sources.tsv):")
    try:
        states = proj.source_states(p)
    except proj.ProjectError as e:
        say(f"  {e}")
        states = []
    for st in states:
        state = ("present, SHA-256 matches" if st.ok else "present, SHA-256 DIFFERS from sources.tsv"
                 if st.present else "missing (anora data add the file again)" if proj.is_dataset_source(st.source)
                 else "missing (anora rebuild fetches it)")
        say(f"  {st.source.key}: {p.relative(st.source.path)}: {state}")
    meta_path = p.frame_dir / META_FILE
    if meta_path.is_file():
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        c = meta.get("counts", {})
        names = meta.get("level_names", {})
        say(f"Frame ({p.frame_dir}):")
        say("  units by level: " + "; ".join(f"{k} {names.get(k, '?')} {v:,}"
                                               for k, v in sorted(c.get("units_by_level", {}).items())))
        say(f"  hexagons {c.get('grid', 0):,} at H3 resolution {meta.get('h3_res')}; "
            f"{c.get('assigned_by_nearest', 0):,} assigned to the nearest unit; "
            f"neighbour rows {c.get('neighbours', 0):,}")
        for name in [*FILES.values(), META_FILE, proj.STUDY_AREA_FILE]:
            f = p.frame_dir / name
            say(f"  {name}: {_size(f.stat().st_size) if f.is_file() else 'missing'}")
        from anora.frame.display import DISPLAY_DIR
        shown = sorted((p.frame_dir / DISPLAY_DIR).glob("level_*.geojson"))
        say(f"  {DISPLAY_DIR}/: " + ("; ".join(f"{f.name} {_size(f.stat().st_size)}" for f in shown)
                                    if shown else "missing (anora frame build writes it)"))
    else:
        say("Frame: not built (anora frame build)")
    if p.checks_path.is_file():
        from anora.frame.checks import read_checks
        try:
            rows = read_checks(p.checks_path)
        except ValueError as e:                     # a hand-edited checks file: exit 2, not a traceback
            raise proj.ProjectError(str(e)) from e
        say(f"Checks ({p.checks_path}):")
        say(checks_table(rows))
    else:
        say("Checks: none recorded yet")
    return EXIT_OK


# --------------------------------------------------------------------------- open

def _test_id(text: str):
    """argparse type for a test id: an int (v1) or "author-n"; a usage error otherwise."""
    from anora.analysis.log import parse_id
    i = parse_id(text)
    if i is None:
        raise argparse.ArgumentTypeError(f"{text!r} is not a test id (a number, or author-number such as rauf-3)")
    return i


# The on-demand checks of a logged test (anora.api.Project's methods of the same names), with their options.
# CHECKS feeds `anora check`'s choices and its --help; "-" becomes "_" to find the method. A new check also
# goes in anora/api.py, anora/analysis/more.py, anora/server/analysis_more.py, anora/server/plan_routes.py
# (its blinding list), web/src/api.ts, web/src/ResultExtras.tsx and docs/API.md.
CHECKS = {
    "diagnostics": "VIF, Breusch-Pagan, White, Jarque-Bera, RESET, condition number, AIC/BIC of an OLS test",
    "dispersion": "overdispersion and zero counts of a Poisson test", "negbin": "a Poisson test refitted as NB2", "zip": "a Poisson test refitted as zero-inflated Poisson (inflate=cons or vars; dist=negbin for zinb)",
    "hurdle": "a Poisson test refitted as a hurdle model (dist=negbin for negative binomial counts)",
    "huber": "an OLS test refitted by Huber's M-estimator", "gamma": "an OLS test of an outcome above 0 refitted as a gamma GLM (log link)", "ppml": "an OLS test refitted by Poisson pseudo-maximum likelihood on its outcome untransformed (its 0s as they are, no 1 added before a log)", "jackknife": "jackknife SEs (CV3 and CR2 over clusters, else HC3)", "tobit": "an OLS test refitted as Tobit (limits=lower, upper or both)", "lag": "an OLS test refitted as spatial lag and error models (method=gm or ml) and SLX",
    "logit": "an OLS test of a 0/1 outcome refitted as a logit (link=probit for a probit, cloglog for a complementary log-log model; ologit or oprobit for 3 to 10 ordered values; firth for Firth's penalized logit; mlogit for 3 to 10 unordered values; clogit for the conditional logit of a test with fixed effects; beta for a beta regression of shares)", "lm": "LM tests for a spatial lag or error",
    "dominance": "Shapley shares of R² and beta coefficients", "sensitivity": "omitted-variable bounds", "boxcox": "the Box-Cox power of the outcome, with LR tests of -1, 0 (log) and 1",
    "residual-correlogram": "Moran's I of the residuals by distance band (perms=)",
    "residual-lisa": "local Moran clusters of the residuals (perms=)", "regimes": "Chow tests across regimes (group=, vc=)",
    "mixed": "a random intercept by group: ICC, LR, Hausman and Mundlak tests (group=, method=reml, ml or logit for OLS, aghq, laplace or nb for Poisson, vc=model or robust, x= for a random slope)",
    "avplot": "added-variable plot (x=)", "predictive": "out-of-sample R² with and without x: leave one out, leave each group out (group=)", "dfbeta": "DFBETAS: units that move x's coefficient most (x=)", "wildboot": "wild cluster bootstrap p (x=, B=, seed=)",
    "permutation": "Freedman-Lane permutation p (x=, B=, seed=, within=province)",
    "predictions": "predicted outcome across x (x=, points=)", "gwr": "geographically weighted regression",
    "quantile": "quantile regression (q=)", "lincom": "a weighted sum of coefficients (w=1,-1)", "compare": "x's coefficient against another test's, as suest (other=ID, x=, std=)", "spline": "is x's relation linear? a restricted cubic spline (x=, knots=4)", "equivalence": "TOST that x's coefficient is near 0 (x=, std=0.1 or bound=)",
    "joint": "joint Wald test (pick=0,1)", "interaction": "refit with x times m (x=, m=)", "iv": "2SLS, x instrumented by z (x=, z=key1,key2)", "weighted": "an OLS test by weighted least squares (by=key)", "flags": "the test's warnings",
}


def _check_value(text: str):
    """An option's value: a list when it holds commas, else an int, a float or the text as given."""
    if "," in text:
        return [_check_value(t) for t in text.split(",")]
    for kind in (int, float):
        try:
            return kind(text)
        except ValueError:
            pass
    return text


def cmd_check(args) -> int:
    """`anora check ID NAME k=v ...`: the anora.api.Project method of that name, its result as JSON."""
    from anora.analysis.log import _plain
    from anora.api import Refused, open_project
    opts = {}
    for kv in args.options:
        key, sep, val = kv.partition("=")
        if not sep or not key.isidentifier():
            raise UsageError(f"{kv!r}: options are name=value, such as x=0 or w=1,-1")
        opts[key] = _check_value(val)
    for key in ("w", "pick"):                       # a list even when one value is given
        if key in opts and not isinstance(opts[key], list):
            opts[key] = [opts[key]]
    if args.show_p:                                 # the p rule's "Show anyway" (decision 2; anora.api.P_RULE)
        opts["show_p"] = True
    # Through anora.api, so the CLI, a notebook and the page refuse the same tests (blinding, changed data).
    p = open_project(_project(args).folder)
    try:
        out = getattr(p, args.name.replace("-", "_"))(args.analysis_id, **opts)
    except TypeError as e:
        if "argument" not in str(e):                 # a bug, not a wrong option: let it surface
            raise
        raise UsageError(f"{args.name}: {e}") from None
    except Refused as e:
        raise UsageError(f"test {args.analysis_id}: {e}") from None
    print(json.dumps(_plain(out), indent=None if args.compact else 2, ensure_ascii=False))
    return 0


def cmd_run(args) -> int:
    """`anora run ID --lang`: the test's code run here and compared to 1e-6; EXIT_FAIL when it differs."""
    from anora.analysis import jobs as jb
    from anora.analysis.log import read_log
    p = _project(args)
    e = next((x for x in read_log(p.folder) if x.get("id") == args.analysis_id), None)
    if e is None:
        raise UsageError(f"no test #{args.analysis_id} in {p.relative(p.folder / 'analyses' / 'log.jsonl')}")
    if e.get("error"):
        raise UsageError(f"test #{args.analysis_id} did not run ({e['error']}), so it has no code")
    ctx, _ = jb.ContextCache(p.folder).get()
    if jb.current_data_id(p.folder, ctx, e["spec"]) != e.get("dataId"):
        raise UsageError(f"the data changed since test #{args.analysis_id} was run; run it again first")
    from anora.api import Refused, open_project
    name = jb.LANG_NAME[args.lang]
    api = open_project(p.folder)
    try:                            # through anora.api, so the CLI is refused as the page is (blinding)
        api._blind_spec(e["spec"])
    except Refused as err:
        raise UsageError(f"test {args.analysis_id}: {err}") from None
    say(f"Test #{args.analysis_id} in {name} ({jb.program(args.lang) or 'not found'}); at most {jb.TIMEOUT:g} s.")
    res = jb.run_local(p.folder, ctx, e, args.lang)
    if res.get("error"):
        say(f"{_result('FAIL')} {res['error']}")
        if res.get("log_tail"):
            say(textwrap.indent(res["log_tail"], "    "))
        return EXIT_FAIL
    w = max(len(r["label"]) for r in res["terms"])
    say(f"  {'term'.ljust(w)}  relative difference: b, SE")
    for r in res["terms"]:
        rel = [("missing" if v is None else f"{v:.1e}") for v in (r["rel_b"], r["rel_se"])]
        say(f"  {r['label'].ljust(w)}  {rel[0]}, {rel[1]}")
    if res["ok"]:
        say(f"{_result('pass')} {name} agrees to {res['tolerance']:g} (largest relative difference "
            f"{res['worst']:.1e}; N = {res['n']}; {res['seconds']:g} s)")
        return EXIT_OK
    say(f"{_result('FAIL')} {name} differs: " + "; ".join(res["problems"]))
    return EXIT_FAIL


def cmd_export(args) -> int:
    """`anora export`: the replication package, then what was left out and why."""
    from anora.export import build_package, manifest, plan
    p = _project(args)
    pl = plan(p.folder)          # once: building the project's Context can take a while
    out = build_package(p.folder, Path(args.out_dir), make_zip=args.zip, _plan=pl)
    m = manifest(p.folder, _plan=pl)
    say(f"Replication package written to {out} ({_count(len(m['included']), 'file')})"
        + (f" and {out.with_name(out.name + '.zip')}" if args.zip else ""))
    if m["excluded"]:
        say("Left out:")
        for x in m["excluded"]:
            say(f"  {x['what']}: {x['why']}")
    return EXIT_OK


def cmd_log_verify(args) -> int:
    """`anora log verify`: EXIT_FAIL when the chain is broken or the anchor is not in it."""
    from anora.analysis.log import LOG
    from anora.analysis.verify_log import verify
    p = _project(args)
    path = p.folder / LOG
    if not path.is_file():
        raise UsageError(f"no analysis log at {p.relative(path)}")
    ok, out = verify(path, args.anchor)
    say(f"{p.relative(path)}:")
    for line in out:
        say(textwrap.fill(line, _width(), initial_indent="  ", subsequent_indent="  ", break_long_words=False,
                          break_on_hyphens=False))         # a hash stays whole, to be copied
    return EXIT_OK if ok else EXIT_FAIL


def cmd_log_adjust(args) -> int:
    """`anora log adjust`: Holm, Bonferroni or BY beside BH for each explanatory term; printed, not logged."""
    from anora.analysis.log import log_adjust, read_log
    from anora.stats.run import bh, head_p, hyp_key
    p = _project(args)
    log = read_log(p.folder)
    a, b = log_adjust(p.folder, args.method), bh(log)["adjusted"]

    def _p(v):
        """A p-value as the table prints it."""
        return "-" if v is None else "< 0.0001" if v < 1e-4 else f"{v:.4f}"

    say(f"{a['name']} over the Benjamini-Hochberg family of {a['m']:,} distinct hypotheses (not logged):")
    for e in log:
        got = a["adjusted"].get(str(e["id"]))
        if got is None:
            continue
        for t, q in zip(e["terms"], got, strict=True):
            if t["role"] == "x":
                say(f"  #{e['id']}  {t['key']}{'' if t['tf'] == 'none' else ':' + t['tf']}  p {_p(head_p(t))}  "
                    f"BH {_p(b.get(hyp_key(e, t)))}  {args.method} {_p(q)}")
    return EXIT_OK


def cmd_log_upgrade(args) -> int:
    """`anora log upgrade`: a v1 log to v2 in place, the v1 file kept beside it."""
    from anora.analysis.log import LOG, upgrade
    p = _project(args)
    path = p.folder / LOG
    if not path.is_file():
        raise UsageError(f"no analysis log at {p.relative(path)}")
    r = upgrade(p.folder)
    if not r["upgraded"]:
        say(f"{p.relative(path)} is already v2 ({_count(r['tests'], 'test')}); nothing to do.")
        return EXIT_OK
    say(f"{p.relative(path)} upgraded to v2: {_count(r['tests'], 'test')}, {r['hidden']} hidden, ids unchanged. "
        f"The v1 log is kept as {p.relative(r['backup'])}.")
    return EXIT_OK


def cmd_log_repair(args) -> int:
    """`anora log repair`: a torn last line moved to analyses/log.torn-<date>.jsonl, nothing chained rewritten."""
    from anora.analysis.log import RepairRefused, repair
    p = _project(args)
    try:
        r = repair(p.folder)
    except RepairRefused as e:
        raise UsageError(str(e)) from None
    say(f"Moved the torn last line ({r['torn']} bytes) to {p.relative(r['moved'])}; the {r['lines']} lines before it "
        "are as they were." if r["moved"] else f"The analysis log is intact ({r['lines']} lines); nothing to repair.")
    return EXIT_OK


def cmd_log_merge_driver(args) -> int:
    """`anora log merge-driver %O %A %B %P` (git runs it) or `--install` (anora.analysis.merge)."""
    from anora.analysis import merge
    if args.install:
        done = merge.install(_project(args).folder)
        say("\n".join(done) or "The merge driver was already set up; nothing written.")
        return EXIT_OK
    if len(args.files) not in (3, 4):
        raise UsageError("give the three files git passes (%O %A %B, and %P), or --install")
    return merge.driver(*args.files, say=say)


def cmd_bundle(args) -> int:
    """`anora bundle [OUT]` and `anora bundle add BUNDLE`: datasets carried to a co-author (anora.bundle)."""
    from anora import bundle
    return bundle.cli(_project(args), args.items, say)


def cmd_paper(args) -> int:
    """`anora paper ...`: one paper output, to stdout or --out."""
    from anora import paper
    p = _project(args)
    pp = paper.load(p.folder)
    what, fmt, ids, tex = args.paper_command, getattr(args, "format", "tex"), args.ids or None, getattr(args, "standalone", False)
    if what == "table":
        out = paper.tables.render(pp, ids, fmt, ci=args.ci, stars=args.stars, standalone=tex, eform=args.eform)
    elif what == "coefplot":
        out = paper.coefplot.render(pp, ids, fmt)
    elif what in ("sumstats", "quantiles", "spatial", "checks"):
        # These print the data's values: a blinded outcome is refused, as the server's paper routes do.
        from anora.analysis import prereg as pr
        from anora.server.plan_routes import _keys
        hit = sorted({k for e in pp.log if e.get("id") in (ids or []) for k in _keys(e["spec"])}
                     & set(pr.state(p.folder)["blinded"]))
        if hit:
            raise UsageError(f"{', '.join(hit)} is blinded by the plan until it is sealed: no {what} of it before "
                             "then")
        out = (paper.sumstats.render(pp, ids, fmt, standalone=tex, corr=args.corr) if what == "sumstats"
               else paper.quantiles.render(pp, ids, fmt, standalone=tex) if what == "quantiles"
               else paper.spatial.render(pp, ids, fmt, standalone=tex) if what == "spatial"
               else paper.checks.render(pp, ids, fmt, standalone=tex))
    elif what == "appendix":
        out = paper.appendix.render(pp, fmt, standalone=tex)
    elif what == "methods":
        out = paper.methods.render(pp, fmt, ids, standalone=tex)
    else:
        out = paper.numbers.render(pp, "tex", ids)
    if args.out is None:
        if isinstance(out, bytes):
            raise UsageError("a .docx is written to a file: give --out FILE")
        sys.stdout.write(out)
        return EXIT_OK
    path = Path(args.out)
    if isinstance(out, bytes):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(out)
    else:
        proj.write_text(path, out)
    written = [path]
    if what == "numbers":
        written.append(proj.write_text(path.with_suffix(".csv"), paper.numbers.render(pp, "csv", ids)))
    say("Written: " + ", ".join(str(x) for x in written))
    return EXIT_OK


def _plan_ctx(p):
    """The project's Context, which plan add, seal, amend and run check specifications against."""
    from anora.analysis import jobs as jb
    return jb.ContextCache(p.folder).get()[0]


def _plan_spec(args, p) -> dict:
    """The specification for `plan add`: from --from-test, else from the SPEC.json file."""
    from anora.analysis.log import read_log
    if args.from_test is not None:
        e = next((x for x in read_log(p.folder) if x.get("id") == args.from_test), None)
        if e is None:
            raise UsageError(f"no test #{args.from_test} in the analysis log")
        return e["spec"]
    if args.spec is None:
        raise UsageError("give a specification: SPEC.json, or --from-test ID")
    try:
        obj = json.loads(Path(args.spec).read_text(encoding="utf-8-sig"))
    except json.JSONDecodeError as e:
        raise UsageError(f"{args.spec} is not JSON: {e}") from None
    return obj.get("spec", obj) if isinstance(obj, dict) else obj      # a spec, or a logged entry holding one


def _say_event(ev: dict) -> None:
    """Print a seal or amendment: the plan's hash, the log line to anchor, the blinding."""
    from anora.analysis import prereg as pr
    say(f"  plan SHA-256 {ev['plan_sha256']} ({_count(ev['n_planned'], 'planned test')})")
    say(f"  log line {ev['hash']}: record it outside this machine (a commit, an e-mail, the registry); "
        "`anora log verify --anchor HASH` checks it")
    say("  datasets loaded: " + (", ".join(d["key"] for d in ev["datasets_loaded"]) or "none"))
    say(f"  outcome blinding before the seal: {'on' if ev['blinding']['on'] else 'off'}")
    for t in (pr.SEES, pr.CANNOT):
        say(textwrap.fill(t, _width(), initial_indent="  ", subsequent_indent="  "))


def cmd_plan(args) -> int:
    """`anora plan ...`: pre-registration (anora.analysis.prereg)."""
    from anora.analysis import prereg as pr
    from anora.paper import prereg_report
    p = _project(args)
    what = args.plan_command
    if what == "new":
        plan = pr.draft(p.folder, args.title, args.authors, args.known, args.blind)
        say(f"{pr.PLAN.as_posix()}: {plan['title'] or 'untitled'}, {_count(len(plan['tests']), 'planned test')}, "
            f"blinding {'on' if plan['blind'] else 'off'} (a draft until `anora plan seal`).")
    elif what == "add":
        t = pr.add_test(p.folder, _plan_ctx(p), _plan_spec(args, p), args.statement, args.id)
        say(f"Planned test {t['id']} added: {t['statement']}")
        say(textwrap.fill(pr.spec_text(t), _width(), initial_indent="  ", subsequent_indent="  "))
    elif what == "remove":
        pr.remove_test(p.folder, args.plan_id)
        say(f"Planned test {args.plan_id} removed.")
    elif what == "show":
        plan, st = pr.read_plan(p.folder), pr.state(p.folder)
        if plan is None:
            raise UsageError(f"no plan: {pr.PLAN.as_posix()} does not exist (`anora plan new`)")
        say(f"{plan['title'] or 'Untitled plan'} ({plan['authors'] or 'authors not recorded'})")
        say(f"  {'sealed ' + st['sealed_at'] if st['sealed'] else 'draft, not sealed'}; SHA-256 {st['sha256']}"
            + (f"; {_count(st['amendments'], 'amendment')}" if st["amendments"] else ""))
        if st["modified"]:
            say(f"  {_result('FAIL')} plan.toml no longer matches the sealed plan ({st['sealed_sha256']}): it was "
                "edited by hand; `anora plan amend --reason ...` records the change")
        if st["blinded"]:
            say(f"  outcome blinding on: {', '.join(st['blinded'])}")
        for t in plan["tests"]:
            say(f"  {t['id']}: {t['statement']}")
            say(textwrap.fill(pr.spec_text(t), _width(), initial_indent="      ", subsequent_indent="      "))
        return EXIT_FAIL if st["modified"] else EXIT_OK
    elif what == "seal":
        ev = pr.seal(p.folder, _plan_ctx(p))
        tb = ev["tests_before_seal"]
        say(f"Plan sealed {ev['ts']} by {ev['by']}.")
        _say_event(ev)
        say(f"  before the seal the log held {_count(tb['count'], 'test')}: {tb['with_planned_outcome']} with a "
            f"planned outcome, {tb['identical_to_planned']} identical to a planned test")
    elif what == "amend":
        ev = pr.amend(p.folder, args.reason, _plan_ctx(p))
        ch = ev["changes"]
        say(f"Plan amended {ev['ts']} by {ev['by']}: was {ev['previous_sha256']}.")
        _say_event(ev)
        say(f"  changes: {len(ch['fields'])} field(s); added {', '.join(ch['added']) or 'none'}; removed "
            f"{', '.join(ch['removed']) or 'none'}; changed {', '.join(x['id'] for x in ch['changed']) or 'none'}")
    elif what == "run":
        todo, done = pr.pending(p.folder)
        if not todo:
            say(f"Every planned test has run as planned ({', '.join(done)}).")
            return EXIT_OK
        ctx, bad = _plan_ctx(p), 0
        for t in todo:
            e = pr.run_one(p.folder, ctx, t)
            why = e.get("refused") or e.get("error")
            bad += why is not None
            say(f"  {t['id']} -> " + (f"{_result('FAIL')} {why}" if why else f"test #{e['id']}"))
        return EXIT_FAIL if bad else EXIT_OK
    else:
        if what == "report":
            out = prereg_report.render(p.folder, args.format)
        else:
            out = pr.export_osf(p.folder) if args.format == "osf" else pr.export_json(p.folder)
        if args.out is None:
            sys.stdout.write(out)
        else:
            say(f"Written: {proj.write_text(Path(args.out), out)}")
    return EXIT_OK


def cmd_round(args) -> int:
    """`anora round ...`: referee rounds (anora.analysis.rounds)."""
    from anora.analysis import rounds as rd
    from anora.paper import rounds_report
    p = _project(args)
    what = args.round_command
    if what == "open":
        ev = rd.open_round(p.folder, args.title)
        say(f"Round {ev['round']} opened: {ev['title']}. Every test run until `anora round close` belongs to it.")
    elif what == "request":
        ev = rd.add_request(p.folder, args.text, args.round)
        say(f"Request {ev['request']}: {ev['text']}")
    elif what == "answer":
        ev = rd.answer(p.folder, args.request, args.tests, args.note or "")
        say(f"Request {ev['request']} answered by " + (", ".join(f"#{t}" for t in ev["tests"]) or "a note"))
    elif what == "close":
        ev = rd.close_round(p.folder)
        say(f"Round {ev['round']} closed.")
    elif what == "show":
        st = rd.state(p.folder)
        if not st["rounds"]:
            say("No round has been opened.")
        for r in st["rounds"]:
            say(f"{r['id']}: {r['title']} ({'open' if r['closed'] is None else 'closed ' + r['closed']}); "
                f"{_count(len(r['tests']), 'test')} run during it")
            for q in r["requests"]:
                tests = [f"#{t}" for a in q["answers"] for t in a["tests"]]
                say(f"  {q['id']}: {q['text']} -> "
                    + (", ".join(tests) or ("answered by a note" if q["answers"] else "not answered yet")))
    else:
        out = rounds_report.render(p.folder, args.format)
        if args.out is None:
            sys.stdout.write(out)
        else:
            say(f"Written: {proj.write_text(Path(args.out), out)}")
    return EXIT_OK


def cmd_review(args) -> int:
    """`anora review`: the co-author sheet since a commit or a log line."""
    from anora.analysis import review as rv
    p = _project(args)
    r = rv.review(p.folder, ref=args.git, since=args.since)
    text = rv.to_md(r)
    if args.out is None:
        sys.stdout.write(text + "\n")
    else:
        say(f"Written: {proj.write_text(Path(args.out), text)}")
        say(f"{len(r['added'])} log line(s) and {len(r['verdicts'])} verdict(s) since {r['since']}"
            + (f"; the log was rewritten at line {r['diverged']}." if r["diverged"] else "."))
    # Exit 1 when the log was rewritten since that point or its hash chain is broken.
    return EXIT_FAIL if r["diverged"] is not None or not r["chain"][0] else EXIT_OK


def cmd_verify(args) -> int:
    """`anora verify PACKAGE`: referee mode; EXIT_FAIL when any row FAILs."""
    from anora.export import verify as vf
    try:
        res = vf.verify(args.package, tuple(args.lang or vf.LANGS), args.anchor, args.timeout)
    except vf.VerifyError as e:
        raise UsageError(str(e)) from None
    for r in res["rows"]:
        tag = {"PASS": "pass", "WARN": "warn", "FAIL": "FAIL", "SKIP": "skip"}[r["result"]]
        say(f"{_result(tag)} {r['check']}: {r['detail']}")
    if args.out:
        say(f"Written: {proj.write_text(Path(args.out), vf.to_md(res))}")
    say("Nothing failed." if res["ok"] else "Something failed: see the FAIL lines above.")
    return EXIT_OK if res["ok"] else EXIT_FAIL


def cmd_course(args) -> int:
    """`anora course new | task | grade` (anora.course)."""
    from anora import course as cs
    what = args.course_command
    if what == "new":
        say(f"Written: {cs.new(args.course, args.title)} and README.md beside it. Add tasks with `anora course task`.")
    elif what == "task":
        t = cs.task_from_test(args.course, _project(args).folder, args.from_test, args.prompt, args.points, args.tol)
        say(f"Task {t['id']}: {t['term']} on {t['y']} at the {t['unit']} level, b = {t['b']:.6g} "
            f"(within a relative {t['tol']:g}){', sign ' + t['sign'] if t['sign'] else ''}. README.md rewritten.")
    else:
        from anora.analysis.context import project_context_for
        c = cs.load(args.course)
        ctx = project_context_for(_project(args).folder)      # every submission's tests are fitted again on it
        results = []
        for sub_ in args.submissions:
            try:
                r = cs.grade(args.course, sub_, ctx=ctx)
            except proj.ProjectError as e:                      # one unreadable submission does not stop the rest
                r = cs.not_graded(c, sub_, str(e))
            results.append(r)
            say(f"{r['submission']} ({', '.join(r['authors']) or 'no author recorded'}): {r['points']:g} of {r['max']:g}"
                + ("" if r["verified"] else f"; NOT VERIFIED ({len(r['failed'])} check(s) failed), so not graded"))
            for t in r["tasks"]:
                say(f"  {t['task']}: {t['result']}; {t['detail']}")
        for sub_, others in cs.shared(results).items():
            say(f"{sub_} holds logged tests identical, line for line, to {', '.join(others)}'s: one log was copied.")
        if args.out:
            say(f"Written: {proj.write_text(Path(args.out), cs.gradebook(c, results))}")
    return EXIT_OK


def cmd_open(args) -> int:
    """`anora open`: serve the project on localhost until Ctrl+C."""
    from anora.frame.io import META_FILE
    p = _project(args)
    if not (p.frame_dir / META_FILE).is_file():
        raise proj.ProjectError(f"no frame has been built in {p.frame_dir}; run `anora frame build` first")
    try:                                            # the server's packages are an optional extra
        from anora.server.app import serve
    except ModuleNotFoundError as e:
        if (e.name or "").startswith("anora.server"):
            say("The server is not installed in this build of Anora (anora.server.app is missing).")
        else:
            say(f"The server needs the package {e.name!r}, which is not installed "
                f"(pip install -e \".[server]\").")
        return EXIT_ERROR
    kwargs = {"open_browser": not args.no_browser}
    if args.port is not None:
        kwargs["port"] = args.port
    try:
        serve(p.folder, **kwargs)
    except KeyboardInterrupt:
        say("Stopped.")
    except OSError as e:
        if type(e).__name__ != "PortsInUse":       # every port up to 8799 is taken (anora.server.port)
            raise
        raise UsageError(str(e)) from None
    return EXIT_OK


def cmd_start(args) -> int:
    """`anora start`: serve the start screen on localhost until Ctrl+C (anora.server.launcher)."""
    from anora.server.launcher import serve_launcher
    from anora.server.port import PortsInUse
    try:
        serve_launcher(**({"port": args.port} if args.port is not None else {}), open_browser=not args.no_browser)
    except KeyboardInterrupt:
        say("Stopped.")
    except PortsInUse as e:
        raise UsageError(str(e)) from None
    return EXIT_OK


def cmd_config_initials(args) -> int:
    """`anora config initials [XX]`: set the initials new test ids take (anora.userconf), or show them; with none set
    and a terminal, ask once."""
    from anora import userconf
    if args.initials is None and not userconf.asked() and sys.stdin.isatty():
        args.initials = input("Your initials, for the ids of the tests you log (such as RN; Enter for none): ")
    try:
        got = userconf.initials() if args.initials is None else userconf.set_initials(args.initials) or None
    except ValueError as e:
        raise UsageError(str(e)) from None
    say(f"New test ids take {got}-, numbered on from your earlier tests ({userconf.path()}); ids already logged do "
        "not change." if got else
        f"No initials: new test ids take your author name ({userconf.path()}).")
    return EXIT_OK


def cmd_demo(args) -> int:
    """`anora demo`: write the sample into a new or empty folder (anora.sample), with no network."""
    from anora import sample
    sample.build(Path(args.folder), say=say)
    say(f"Next: anora open --project {args.folder}")
    return EXIT_OK


# --------------------------------------------------------------------------- main

def build_parser() -> argparse.ArgumentParser:
    """Every subcommand and option; each parser's func default is the cmd_* that runs it."""
    ap = argparse.ArgumentParser(prog="anora", description="Anora: a checked frame for any country.")
    ap.add_argument("--version", action="version", version=version_line())
    sub = ap.add_subparsers(dest="command", required=True, metavar="command")

    def with_project(sp):
        """Add --project to a subparser and return it."""
        sp.add_argument("--project", default=None,
                        help="the project folder (default: this folder or the nearest above holding anora.toml)")
        return sp

    n = sub.add_parser("new", help="create a project and fetch its boundaries")
    n.add_argument("folder", help="the project folder to create")
    n.add_argument("--country", required=True, help="ISO 3166-1 alpha-3 code, e.g. IND")
    n.add_argument("--provider", choices=list(PROVIDER_NAMES), default=None,
                   help="boundary source (default: OCHA where HDX has a COD-AB for the country, else GADM)")
    n.add_argument("--h3", type=int, default=None, help="H3 resolution (default: from the study area's size and --cap)")
    n.add_argument("--cap", type=int, default=None,
                   help=f"the most hexagons the default resolution may give (default {proj.DEFAULT_CELL_CAP:,})")
    n.add_argument("--level0", nargs="+", default=None, metavar="ID",
                   help="the level-0 rows (by the source's ids) that make up the study area (default: all)")
    n.add_argument("--study-area-note", default=None, help="a reason for the --level0 choice, recorded in anora.toml")
    n.add_argument("--study-area-label", default=None,
                   help="what you call the study area as a whole, shown on the map (your wording; none by default)")
    n.add_argument("--level", action="append", default=[], metavar="PATH:ID:NAME[:PARENT]",
                   help="local only, repeatable, coarsest first; PARENT may be <containment>")
    n.add_argument("--level-names", default=None, help="local only: comma-separated level names, one per --level")
    n.add_argument("--add-country-level", action="store_true",
                   help="local only: level 0 is the union of the first --level, which becomes level 1")
    n.add_argument("--country-name", default=None, help="local only: the country's name")
    n.add_argument("--licence", default=None, help="local only: the files' licence")
    n.add_argument("--publisher", default=None, help="local only: who published the files")
    n.add_argument("--verbose", action="store_true", help="after a network error, also print what the library said")
    n.set_defaults(func=cmd_new)

    dm = sub.add_parser("demo", help="write the sample (a made-up country and its datasets) into a new folder")
    dm.add_argument("folder", help="the folder to write the sample into (new or empty)")
    dm.set_defaults(func=cmd_demo)
    f = sub.add_parser("frame", help="build or check the frame")
    fsub = f.add_subparsers(dest="frame_command", required=True, metavar="action")
    with_project(fsub.add_parser("build", help="build the frame, run the checks")).set_defaults(func=cmd_frame_build)
    with_project(fsub.add_parser("check", help="run the checks on the built frame")).set_defaults(
        func=cmd_frame_check)

    rb = with_project(sub.add_parser("rebuild", help="the steps whose inputs changed: frame, crosswalks, datasets"))
    rb.add_argument("--plan", action="store_true", help="say what would be rebuilt and why; build nothing")
    rb.add_argument("--all", action="store_true", help="rebuild every step, changed or not")
    rb.set_defaults(func=cmd_rebuild)
    with_project(sub.add_parser("status", help="what the project holds")).set_defaults(func=cmd_status)

    d = sub.add_parser("data", help="add datasets and match them to the frame")
    dsub = d.add_subparsers(dest="data_command", required=True, metavar="action")
    a = with_project(dsub.add_parser(
        "add", help="import a table (matched at one level), points, a raster, or values on other polygons",
        description="The kind of import follows from the file and the options: a .tif is a raster; a .gpkg, "
                    ".geojson or .zip (shapefile), or --polygons, is areal interpolation (with --lines: lines "
                    "measured); a table (.csv, .xlsx, .dta) with --lat and --lon is points; any other table is "
                    "matched to units at --level by --key."))
    a.add_argument("file", help="the file: .csv, .xlsx, .dta, .tif, .gpkg, .geojson or .zip (a shapefile)")
    a.add_argument("--level", type=int, default=None, help="table: the level the rows are units of")
    a.add_argument("--key", default=None, help="table: the column holding each row's unit code or name")
    a.add_argument("--by", choices=["code", "name"], default="name", help="the key column holds codes or names")
    a.add_argument("--parent-col", default=None,
                   help="a column naming each row's parent unit (tells apart units with the same name)")
    a.add_argument("--columns", default=None,
                   help="comma-separated value columns (default: every other column holding a number)")
    a.add_argument("--name", default=None, help="the dataset's key (default: from the file name)")
    a.add_argument("--sheet", default=None, help="Excel only: the sheet to read (default: the first)")
    a.add_argument("--encoding", default=None, help="CSV: utf-8 (default), utf-16, windows-1252 or latin-1")
    a.add_argument("--delimiter", default=None, help="CSV: comma (default), semicolon or tab")
    a.add_argument("--decimal", default=None, help="CSV: point (default) or comma (3,5 is 3.5)")
    a.add_argument("--lat", default=None, help="points: the latitude column (degrees)")
    a.add_argument("--lon", default=None, help="points: the longitude column (degrees)")
    a.add_argument("--urban-col", default=None, help="points: the urban/rural column (U, R, urban or rural)")
    a.add_argument("--displacement", choices=["none", "dhs"], default="none",
                   help="points: dhs spreads each point over a 2 km (urban) or 5 km (rural; 1%% 10 km) disc")
    a.add_argument("--max-outside", type=int, default=0,
                   help="points: how many points may lie outside the study area before the import FAILs (default 0)")
    a.add_argument("--value", default=None, help="points: a value column to sum or average per unit")
    a.add_argument("--stat", choices=["sum", "mean"], default="sum", help="points: what --value gives per unit")
    a.add_argument("--raster-stat", choices=["mean", "sum"], default="mean", help="raster: the zonal statistic")
    a.add_argument("--weights", default=None,
                   help="raster: a second raster on the same grid weighting the mean; bridging: area (default) or "
                        "population:COLUMN (a dataset layer's population column, or population:DATASET.COLUMN)")
    a.add_argument("--band", type=int, default=1, help="raster: the band (default 1)")
    a.add_argument("--negatives-valid", action="store_true",
                   help="raster: negative values are valid values (otherwise they FAIL)")
    a.add_argument("--polygons", default=None, help="interpolation: the polygons (.gpkg, .geojson, .zip) FILE's ids key")
    a.add_argument("--id", default=None, help="interpolation: the polygons' id column")
    a.add_argument("--extensive", default=None, help="interpolation: totals, split by area share (a,b)")
    a.add_argument("--intensive", default=None, help="interpolation: rates or means, averaged by area (c,d)")
    a.add_argument("--layer", default=None, help="interpolation or lines: the GeoPackage layer (default: the only one)")
    a.add_argument("--lines", action="store_true",
                   help="lines: FILE (.gpkg, .geojson, .zip) holds lines (roads, rivers, borders) to measure")
    a.add_argument("--filter", default=None, help="lines: only the features with COL one of the values (COL=v1,v2)")
    a.add_argument("--measures", default=None,
                   help="lines: density, distance, buffer:B (km; share within B km), comma-separated "
                        "(default density,distance)")
    a.add_argument("--population", default=None, metavar="DATASET.COLUMN",
                   help="lines: weight the buffer share by a raster dataset's cells or a layer's population")
    a.add_argument("--old-boundaries", default=None, metavar="CROSSWALK",
                   help="bridging: the crosswalk whose old units the --key column names")
    a.set_defaults(func=cmd_data_add)
    c = with_project(dsub.add_parser("confirm", help="match one source key to a unit"))
    c.add_argument("dataset")
    c.add_argument("source_key")
    c.add_argument("unit_id")
    c.add_argument("--parent", default=None, help="the parent column's text, when the key appears under several")
    c.set_defaults(func=cmd_data_confirm)
    rj = with_project(dsub.add_parser("reject", help="leave one source key out, explicitly"))
    rj.add_argument("dataset")
    rj.add_argument("source_key")
    rj.add_argument("--parent", default=None, help="the parent column's text, when the key appears under several")
    rj.set_defaults(func=cmd_data_reject)
    with_project(dsub.add_parser("list", help="the datasets and their checks")).set_defaults(func=cmd_data_list)
    for name, text in (("discard", "move an import no logged test used to build/discarded/ (restore undoes it)"),
                       ("retire", "hide a dataset a logged test used from the pickers, keeping it"),
                       ("restore", "un-retire a dataset, or put its last discard back")):
        rm_ = with_project(dsub.add_parser(name, help=text))
        rm_.add_argument("dataset")
        if name == "restore":
            rm_.add_argument("--folder", default=None, help="the discard to put back (build/discarded/<date>/<key>)")
        rm_.set_defaults(func=cmd_data_remove)
    xc = sub.add_parser("crosswalk", help="compare an older or newer boundary set with the frame")
    xsub = xc.add_subparsers(dest="crosswalk_command", required=True, metavar="action")
    xa = with_project(xsub.add_parser("add", help="build a crosswalk from old polygons"))
    xa.add_argument("file", help="the old polygons: .gpkg, .geojson or .zip (a shapefile)")
    xa.add_argument("--id", required=True, help="the old units' id column")
    xa.add_argument("--name", default=None, help="the old units' name column (to match names and see renames)")
    xa.add_argument("--level", type=int, default=None,
                    help="the frame level to compare with (default: the one whose unit count is closest)")
    xa.add_argument("--key", default=None, help="the crosswalk's key (default: from the file name)")
    xa.add_argument("--tolerance", type=float, default=0.001,
                    help="a piece below this share of both units' area is a sliver, not a weight (default 0.001)")
    xa.set_defaults(func=cmd_crosswalk_add)
    xs = with_project(xsub.add_parser("show", help="a crosswalk's counts by kind and its split and merged units"))
    xs.add_argument("key")
    xs.set_defaults(func=cmd_crosswalk_show)
    r = with_project(sub.add_parser("run", help="run a logged test's code in Stata, R or Python and compare"))
    r.add_argument("analysis_id", type=_test_id, help="the test's id in the analysis log (rauf-3, or 3 in a v1 log)")
    r.add_argument("--lang", required=True, choices=["stata", "r", "python"])
    r.set_defaults(func=cmd_run)
    ck = with_project(sub.add_parser("check", help="an on-demand check of a logged test, printed as JSON (not logged)",
                                     description="; ".join(f"{k}: {v}" for k, v in CHECKS.items())))
    ck.add_argument("analysis_id", type=_test_id, help="the test's id in the analysis log (rauf-3, or 3 in a v1 log)")
    ck.add_argument("name", choices=list(CHECKS), metavar="CHECK", help="one of: " + ", ".join(CHECKS))
    ck.add_argument("options", nargs="*", help="name=value options, such as x=0, q=0.25, w=1,-1 or pick=0,1")
    ck.add_argument("--compact", action="store_true", help="one line of JSON")
    ck.add_argument("--show-p", action="store_true", help="show p-values withheld below 10 residual df of the fit")
    ck.set_defaults(func=cmd_check)
    x = with_project(sub.add_parser("export", help="write a replication package: README, data, code, results"))
    x.add_argument("out_dir", help="the folder to write (new or empty)")
    x.add_argument("--zip", action="store_true", help="also write OUT_DIR.zip holding the folder")
    x.set_defaults(func=cmd_export)
    bd = with_project(sub.add_parser("bundle", help="the datasets in a zip for a co-author, checked against sources.tsv"))
    bd.add_argument("items", nargs="*", metavar="[add] ZIP", help="OUT.zip to write, or: add BUNDLE.zip to take in")
    bd.set_defaults(func=cmd_bundle)
    lg = sub.add_parser("log", help="check or upgrade the analysis log's hash chain")
    lsub = lg.add_subparsers(dest="log_command", required=True, metavar="action")
    lv = with_project(lsub.add_parser("verify", help="recompute the hash chain; report the first broken line"))
    lv.add_argument("--anchor", default=None, help="a hash recorded elsewhere: is it in the chain, what came after")
    lv.set_defaults(func=cmd_log_verify)
    with_project(lsub.add_parser("upgrade", help="convert a v1 log to v2 in place (keeping analyses/log.v1.jsonl)")
                 ).set_defaults(func=cmd_log_upgrade)
    la = with_project(lsub.add_parser("adjust", help="Holm, Bonferroni or Benjamini-Yekutieli beside BH, per test"))
    la.add_argument("--method", choices=("holm", "bonferroni", "by"), default="holm")
    la.set_defaults(func=cmd_log_adjust)
    with_project(lsub.add_parser("repair", help="move a torn last line aside (analyses/log.torn-<date>.jsonl)")
                 ).set_defaults(func=cmd_log_repair)
    lm = with_project(lsub.add_parser("merge-driver", help="merge two analysis logs (git runs it), or --install it"))
    lm.add_argument("files", nargs="*", help="%%O %%A %%B [%%P]: the base, ours (written over), theirs, the path")
    lm.add_argument("--install", action="store_true", help="add the .gitattributes line and this repository's config")
    lm.set_defaults(func=cmd_log_merge_driver)
    pa = sub.add_parser("paper", help="a regression table, the what-was-tried appendix, a methods paragraph, "
                                      "numbers.tex")
    psub = pa.add_subparsers(dest="paper_command", required=True, metavar="action")
    shown = "the tests (default: every test shown that ran)"
    for name, help_, fmts, ids in (
            ("table", "a regression table, one column per test", ("tex", "md", "docx", "csv"), "+"),
            ("sumstats", "summary statistics of one test's sample", ("tex", "md", "docx", "csv"), 1),
            ("quantiles", "one OLS test as quantile regressions at five quantiles", ("tex", "md", "docx", "csv"), 1),
            ("spatial", "one OLS test beside its spatial lag, spatial error, SLX and Spatial Durbin refits", ("tex", "md", "docx", "csv"), 1),
            ("checks", "the specification checks of OLS tests, one column each", ("tex", "md", "docx", "csv"), "+"),
            ("coefplot", "a coefficient plot of the tests: SVG, or its numbers as CSV", ("svg", "csv"), "+"),
            ("appendix", "every test in the log, the disclosure sentence, the specification curves",
             ("tex", "md", "docx"), None),
            ("methods", "a methods paragraph from recorded choices only", ("md", "tex"), "*"),
            ("numbers", "numbers.tex: one macro per reported number (and numbers.csv beside --out)", None, "*")):
        ps = with_project(psub.add_parser(name, help=help_))
        if ids:
            ps.add_argument("ids", nargs=ids, type=_test_id, metavar="ID",
                            help={"+": "the tests", 1: "the test"}.get(ids, shown))
        else:
            ps.set_defaults(ids=None)
        if fmts:
            ps.add_argument("--format", choices=fmts, default=fmts[0])
        ps.add_argument("--out", default=None, help="the file to write (default: print the text)")
        if fmts and "tex" in fmts:
            ps.add_argument("--standalone", action="store_true", help="LaTeX: a whole document, not a fragment")
        if name == "table":
            ps.add_argument("--ci", action="store_true", help="95%% confidence intervals in place of standard errors")
            ps.add_argument("--stars", action="store_true", help="significance stars on the headline p (thresholds "
                                                                 "stated in the notes)")
            ps.add_argument("--eform", action="store_true", help="Poisson columns as rate ratios, exp(b) (esttab's eform)")
        if name == "sumstats":
            ps.add_argument("--corr", action="store_true", help="the Pearson correlations among the test's variables "
                                                                "over its sample, in place of the summary statistics")
        ps.set_defaults(func=cmd_paper)
    pl = sub.add_parser("plan", help="pre-registration: draft, seal, amend, run and report a plan of tests")
    plsub = pl.add_subparsers(dest="plan_command", required=True, metavar="action")
    pn = with_project(plsub.add_parser("new", help="create the plan or change its fields (while unsealed)"))
    pn.add_argument("--title", default=None)
    pn.add_argument("--authors", default=None, help="as they should appear, free text")
    pn.add_argument("--known", default=None, help="what you already know about the data (OSF asks)")
    pn.add_argument("--blind", action=argparse.BooleanOptionalAction, default=None,
                    help="withhold the planned outcomes' values in the app until the seal")
    pad = with_project(plsub.add_parser("add", help="add a planned test (checked as a conjecture is)"))
    pad.add_argument("spec", nargs="?", default=None, help="a JSON file: a specification, or a logged entry")
    pad.add_argument("--from-test", type=_test_id, default=None, metavar="ID",
                     help="the specification of logged test ID")
    pad.add_argument("--statement", default=None, help="the conjecture in words (default: the specification's)")
    pad.add_argument("--id", default=None, help="the planned test's id (default: p1, p2, ...)")
    prm = with_project(plsub.add_parser("remove", help="remove a planned test (while unsealed)"))
    prm.add_argument("plan_id", metavar="ID")
    for name, help_ in (("show", "the plan, its state, and whether plan.toml still matches the seal"),
                        ("seal", "seal the plan into the analysis log's hash chain"),
                        ("run", "run every planned test not yet run as planned")):
        with_project(plsub.add_parser(name, help=help_)).set_defaults(func=cmd_plan)
    pam = with_project(plsub.add_parser("amend", help="record plan.toml as edited since the seal, with a reason"))
    pam.add_argument("--reason", required=True)
    prp = with_project(plsub.add_parser("report", help="planned against run, deviations, BH within the plan and all"))
    prp.add_argument("--format", choices=("md", "tex"), default="md")
    pex = with_project(plsub.add_parser("export", help="the plan for a registry (nothing is uploaded)"))
    pex.add_argument("--format", choices=("osf", "json"), required=True)
    for sp_ in (prp, pex):
        sp_.add_argument("--out", default=None, help="the file to write (default: print the text)")
    for sp_ in (pn, pad, prm, pam, prp, pex):
        sp_.set_defaults(func=cmd_plan)
    ro = sub.add_parser("round", help="referee rounds: open, requests, answers, close, the response table")
    rosub = ro.add_subparsers(dest="round_command", required=True, metavar="action")
    roo = with_project(rosub.add_parser("open", help="open a round (one at a time)"))
    roo.add_argument("--title", required=True, help='e.g. "Referee 2, first round"')
    roq = with_project(rosub.add_parser("request", help="write down a request of the open round"))
    roq.add_argument("text")
    roq.add_argument("--round", default=None, help="a round other than the open one (R1, R2, ...)")
    roa = with_project(rosub.add_parser("answer", help="link logged tests to a request"))
    roa.add_argument("request", help="R1.1, R1.2, ...")
    roa.add_argument("tests", nargs="*", type=_test_id, help="the test ids that answer it")
    roa.add_argument("--note", default=None)
    for name, help_ in (("close", "close the open round"), ("show", "the rounds, requests and answers")):
        with_project(rosub.add_parser(name, help=help_)).set_defaults(func=cmd_round)
    rorp = with_project(rosub.add_parser("report", help="the response table, BH within each round and across all"))
    rorp.add_argument("--format", choices=("md", "tex"), default="md")
    rorp.add_argument("--out", default=None, help="the file to write (default: print the text)")
    for sp_ in (roo, roq, roa, rorp):
        sp_.set_defaults(func=cmd_round)
    rv_ = with_project(sub.add_parser("review", help="what co-authors added since a commit or a log line"))
    since = rv_.add_mutually_exclusive_group(required=True)
    since.add_argument("--git", default=None, metavar="REF", help="a commit, e.g. ORIG_HEAD after a pull")
    since.add_argument("--since", default=None, metavar="HASH", help="a line hash of the analysis log")
    rv_.add_argument("--out", default=None, help="write the sheet as Markdown to this file (default: print it)")
    rv_.set_defaults(func=cmd_review)
    co = sub.add_parser("course", help="teaching packs: a course folder of tasks, graded from students' packages")
    cosub = co.add_subparsers(dest="course_command", required=True, metavar="action")
    con = cosub.add_parser("new", help="a course folder: course.toml and the students' README.md")
    con.add_argument("course", help="the course folder")
    con.add_argument("--title", required=True)
    cot = with_project(cosub.add_parser("task", help="a task from a test in your project's log"))
    cot.add_argument("course", help="the course folder")
    cot.add_argument("--from-test", required=True, type=_test_id, help="the test id whose estimate is the answer")
    cot.add_argument("--prompt", required=True, help="what the students are asked to do")
    cot.add_argument("--points", type=float, default=1.0)
    cot.add_argument("--tol", type=float, default=1e-6, help="relative tolerance on the coefficient (default 1e-6)")
    cog = with_project(cosub.add_parser("grade", help="check each submitted package and fit its tests again on "
                                                      "the course project (no submitted code is run)"))
    cog.add_argument("course", help="the course folder")
    cog.add_argument("submissions", nargs="+", help="packages: folders or .zip files")
    cog.add_argument("--out", default=None, help="write the gradebook as CSV to this file")
    for sp_ in (con, cot, cog):
        sp_.set_defaults(func=cmd_course)
    vf_ = sub.add_parser("verify", help="referee mode: check a replication package (folder or .zip) without its project")
    vf_.add_argument("package", help="the package's folder or .zip")
    vf_.add_argument("--lang", action="append", choices=("stata", "r", "python"), default=None,
                     help="run only these languages' scripts (repeat it; default: every one installed)")
    vf_.add_argument("--anchor", default=None, help="a log hash recorded elsewhere (a commit, a registry)")
    vf_.add_argument("--timeout", type=float, default=300.0, help="seconds each script may run (default 300)")
    vf_.add_argument("--out", default=None, help="also write the report as Markdown to this file")
    vf_.set_defaults(func=cmd_verify)
    cf = sub.add_parser("config", help="your own settings, outside every project")
    cf = cf.add_subparsers(dest="config_command", required=True)
    ci = cf.add_parser("initials", help="the initials new test ids take (rn-1, rn-2, ...)")
    ci.add_argument("initials", nargs="?", default=None, help="1 to 6 letters; \"\" for none; omit to show them")
    ci.set_defaults(func=cmd_config_initials)
    o = with_project(sub.add_parser("open", help="start the local server on the frame"))
    o.add_argument("--port", type=int, default=None)
    o.add_argument("--no-browser", action="store_true", help="do not open a browser")
    o.set_defaults(func=cmd_open)
    st = sub.add_parser("start", help="the start screen: recent projects, open a folder, the sample, New study")
    st.add_argument("--port", type=int, default=None)
    st.add_argument("--no-browser", action="store_true", help="do not open a browser")
    st.set_defaults(func=cmd_start)
    return ap


def main(argv: list[str] | None = None) -> int:
    """Run one command: an expected error is one stderr line and exit 2; a bug keeps its traceback."""
    # A console on a legacy code page cannot encode every place name; escape them rather than crash.
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(errors="backslashreplace")
        except (AttributeError, ValueError):
            pass
    try:
        args = build_parser().parse_args(argv)
    except SystemExit as e:          # argparse: --help (0) or a usage error (2)
        return int(e.code) if isinstance(e.code, int) else EXIT_ERROR
    try:
        return int(args.func(args))
    except (UsageError, proj.ProjectError, ProviderUnavailable, FetchError, BoundaryValidationError,
            FileNotFoundError) as e:
        kind = {ProviderUnavailable: "provider unavailable", FetchError: "download failed",
                BoundaryValidationError: "invalid boundaries"}.get(type(e), "error")
        print(f"anora: {kind}: {e}", file=sys.stderr, flush=True)
        if getattr(args, "verbose", False) and getattr(e, "details", ""):   # PLAN_1_0 A6
            print(f"Details: {e.details}", file=sys.stderr, flush=True)
        return EXIT_ERROR


if __name__ == "__main__":
    raise SystemExit(main())
