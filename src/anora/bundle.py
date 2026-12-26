"""The data bundle (PLAN_1_0 BUNDLE; Rauf's decision 19 of 26 December 2026): how datasets travel to a co-author.

Git carries the recipes, the verdicts, the log and sources.tsv, not the data: datasets live in the gitignored
build/sources/datasets/ (PLAN_PHASE_2_3 decision 7), so a co-author who pulls cannot rebuild. A bundle is a zip the
researcher carries by their own means:

    anora bundle [OUT.zip]      the files under build/sources/datasets/ that sources.tsv records, each at its path
                                in the project, with anora-bundle.json naming each one's sources.tsv row
    anora bundle add BUNDLE     on the co-author's machine: every file checked against the SHA-256 their own
                                sources.tsv records for that path, then put in place; nothing is written unless
                                every file passes

Refused on arrival, the whole bundle with every reason named: a file whose bytes are not the ones sources.tsv
records (one changed byte is enough), a file sources.tsv does not record, a path outside build/sources/datasets/,
and any boundary file. Boundary files never enter a bundle, by either side: the project's own boundary files
(sources.tsv's rows without "dataset:", fetched again by each co-author), a file with the same SHA-256, a file from
GADM (whose licence forbids redistribution), and a dataset's own polygons (an "other polygons" import's geometry, a
crosswalk's old boundaries). Restricted data travel only under the researcher's own data agreement: `anora bundle`
names each file's licence as sources.tsv records it, and says so when none is recorded.
"""
from __future__ import annotations

import hashlib
import json
import os
import zipfile
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath

from anora import project as proj

MANIFEST = "anora-bundle.json"
FORMAT = "anora-bundle"
ROOT = PurePosixPath("build") / "sources" / "datasets"
# A dataset's second file that is geometry (anora.ingest: interpolate's polygons, crosswalk's old boundaries).
BOUNDARY_ROLES = ("polygons", "crosswalk")
TABLE_SUFFIXES = (".csv", ".tsv", ".txt", ".xlsx", ".xls", ".dta")


class BundleError(proj.ProjectError):
    """A bundle cannot be made or taken in (the message says why)."""


def _boundary(row: proj.SourceFile, project: proj.Project, boundary_sha: set[str]) -> str | None:
    """Why the file of a sources.tsv row is a boundary file, which never enters a bundle, or None."""
    if not proj.is_dataset_source(row):
        return "it is one of the project's boundary files (each co-author fetches those: `anora frame build`)"
    if row.sha256 in boundary_sha:
        return "it is the same file as one of the project's boundary files"
    if any("gadm" in x.lower() for x in (row.publisher, row.url, row.licence_url, row.note)):
        return "it is a GADM file, and GADM's licence forbids redistribution"
    parts = row.key[len(proj.DATASET_SOURCE_PREFIX):].split(":")
    if len(parts) > 1 and parts[1] in BOUNDARY_ROLES:
        return f"it is the {parts[1]} geometry of dataset {parts[0]}, a boundary file"
    from anora.ingest import recipe as rc
    try:
        kind = rc.read_recipe(project, parts[0]).kind if (project.folder / "recipes" / f"{parts[0]}.toml").is_file() \
            else None
    except (ValueError, OSError, proj.ProjectError):
        kind = None
    if kind == "polygons" and len(parts) == 1 and row.path.suffix.lower() not in TABLE_SUFFIXES:
        return f"it is the polygons of dataset {parts[0]}, a boundary file"
    return None


def _rel(project: proj.Project, row: proj.SourceFile) -> PurePosixPath:
    """The row's path in the project, with "/"."""
    return PurePosixPath(project.relative(row.path))


def _sha(data_or_path) -> str:
    """SHA-256 of bytes or of a file, streamed."""
    h = hashlib.sha256()
    if isinstance(data_or_path, (bytes, bytearray)):
        h.update(data_or_path)
    else:
        with open(data_or_path, "rb") as f:
            for chunk in iter(lambda: f.read(1 << 20), b""):
                h.update(chunk)
    return h.hexdigest()


def plan(project: proj.Project) -> tuple[list[proj.SourceFile], list[dict]]:
    """(the rows whose files go into a bundle, [{key, path, why}] for every dataset row left out)."""
    rows = proj.read_sources(project)
    boundary_sha = {r.sha256 for r in rows if not proj.is_dataset_source(r)}
    take, left = [], []
    for r in rows:
        if not proj.is_dataset_source(r):
            continue                    # the boundaries: never bundled, and not datasets to report
        rel = _rel(project, r)
        why = _boundary(r, project, boundary_sha)
        if why is None and not rel.is_relative_to(ROOT):
            why = f"it is not under {ROOT}"
        if why is None and not r.path.is_file():
            why = "the file is not on this machine"
        if why is None and _sha(r.path) != r.sha256:
            why = "the file no longer has the SHA-256 sources.tsv records (re-import it, or restore it)"
        if why is not None:
            left.append({"key": r.key, "path": str(rel), "why": why})
        else:
            take.append(r)
    return take, left


def make(project: proj.Project, out=None) -> dict:
    """Write the bundle: {path, files: [{key, path, sha256, licence}], left_out: [{key, path, why}]}. BundleError
    when there is nothing to bundle or out is inside the project (outside build/), where git could commit it."""
    take, left = plan(project)
    if not take:
        raise BundleError("no dataset file can go into a bundle" + (": " + "; ".join(f"{x['key']}: {x['why']}"
                                                                                   for x in left) if left else ""))
    day = datetime.now(UTC).strftime("%Y-%m-%d")
    out = Path(out) if out is not None else project.folder.parent / f"{project.folder.name}-datasets-{day}.zip"
    try:
        inside = out.resolve().relative_to(project.folder.resolve())
    except ValueError:
        inside = None
    if inside is not None and inside.parts[:1] != ("build",):
        raise BundleError(f"{out} is inside the project, where git could commit the data: write the bundle "
                          "outside it (or under build/)")
    files = [{"key": r.key, "path": str(_rel(project, r)), "sha256": r.sha256, "publisher": r.publisher,
              "licence": r.licence, "licence_url": r.licence_url} for r in take]
    manifest = {"format": FORMAT, "v": 1, "made": datetime.now(UTC).isoformat(timespec="seconds"),
                "country": project.country, "files": files, "left_out": left,
                "note": "Carry this only under the data agreement each file's licence allows; boundary files never "
                        "travel in a bundle."}
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_name(out.name + ".tmp")
    with zipfile.ZipFile(tmp, "w", compression=zipfile.ZIP_DEFLATED) as z:
        z.writestr(MANIFEST, json.dumps(manifest, indent=1, ensure_ascii=False) + "\n")
        for r in take:
            z.write(r.path, str(_rel(project, r)))
    os.replace(tmp, out)
    return {"path": out, "files": files, "left_out": left}


def _member_path(name: str) -> PurePosixPath | None:
    """A zip member's path when it is a plain relative path under build/sources/datasets/, else None."""
    p = PurePosixPath(name)
    if "\\" in name or p.is_absolute() or ".." in p.parts or ":" in name or not p.is_relative_to(ROOT):
        return None
    return p


def add(project: proj.Project, bundle) -> dict:
    """Take in a bundle: every file checked against this project's sources.tsv, then written to its path.
    {added: [paths], present: [paths already there with the right bytes]}. BundleError, with nothing written, when
    any file is refused (each named with why)."""
    bundle = Path(bundle)
    if not bundle.is_file():
        raise BundleError(f"{bundle} does not exist")
    rows = proj.read_sources(project)
    by_path = {str(_rel(project, r)): r for r in rows}
    boundary_sha = {r.sha256 for r in rows if not proj.is_dataset_source(r)}
    refused, ok = [], []
    try:
        z = zipfile.ZipFile(bundle)
    except (zipfile.BadZipFile, OSError) as e:
        raise BundleError(f"{bundle} is not a zip file: {e}") from None
    with z:
        for info in z.infolist():
            if info.is_dir() or info.filename == MANIFEST:
                continue
            name = info.filename
            row = by_path.get(name)
            why = None
            if row is not None:
                why = _boundary(row, project, boundary_sha)
            if why is None and _member_path(name) is None:
                why = f"it is not under {ROOT}"
            if why is None and row is None:
                why = "sources.tsv does not record it (pull the recipes first: the bundle fills in what they name)"
            if why is None:
                data = z.read(info)
                got = _sha(data)
                if got in boundary_sha:
                    why = "it is the same file as one of the project's boundary files"
                elif got != row.sha256:
                    why = (f"its SHA-256 is {got}, not the {row.sha256} sources.tsv records: a byte changed on the way, "
                           "or it is another version of the file")
                else:
                    ok.append((name, row, data))
            if why is not None:
                refused.append(f"{name}: {why}")
    if refused:
        raise BundleError(f"the bundle was refused, nothing written ({len(refused)} file"
                          f"{'' if len(refused) == 1 else 's'}): " + "; ".join(refused))
    added, present = [], []
    for name, row, data in ok:
        if row.path.is_file() and _sha(row.path) == row.sha256:
            present.append(name)
            continue
        row.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = row.path.with_name(row.path.name + ".tmp")
        tmp.write_bytes(data)
        os.replace(tmp, row.path)
        added.append(name)
    return {"added": added, "present": present}


def cli(project: proj.Project, items: list[str], say) -> int:
    """`anora bundle [OUT]` and `anora bundle add BUNDLE`; returns 0."""
    if items[:1] == ["add"]:
        if len(items) != 2:
            raise BundleError("say which bundle: anora bundle add BUNDLE.zip")
        r = add(project, items[1])
        say(f"{len(r['added'])} file(s) added, {len(r['present'])} already present; every SHA-256 equal to "
            "sources.tsv's. Next: anora rebuild")
        return 0
    if len(items) > 1:
        raise BundleError("anora bundle [OUT.zip], or anora bundle add BUNDLE.zip")
    r = make(project, items[0] if items else None)
    say(f"Bundle written to {r['path']} ({len(r['files'])} file(s)):")
    for f in r["files"]:
        say(f"  {f['path']}  licence: {f['licence'] or 'none recorded: you carry it under your own data agreement'}")
    for x in r["left_out"]:
        say(f"  left out {x['path']}: {x['why']}")
    say("Carry it by your own means; the co-author runs `anora bundle add` on it, which checks every file against "
        "sources.tsv.")
    return 0
