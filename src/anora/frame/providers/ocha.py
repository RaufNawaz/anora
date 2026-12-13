"""OCHA Common Operational Datasets, administrative boundaries (COD-AB), from HDX.

The dataset for a country is the HDX record `cod-ab-<iso3 lower case>`, read with the CKAN API
(`package_show`). Measured on 26 November 2026 for Pakistan (docs/findings/boundary_sources.md):

- resources: a zipped file geodatabase (format "Geodatabase"), a zipped shapefile set ("SHP"),
  zipped GeoJSON and an XLSX gazetteer;
- the geodatabase holds `pak_admin0` ... `pak_admin3` and the same four with the suffix `_em`
  (edge-matched, per the global COD-AB record), plus lines, points and capitals; EPSG:4326;
- level n has `adm<n>_pcode`, `adm<n>_name`, `adm<n>_name1..3` (other languages; empty for
  Pakistan) and the P-code and names of every level above it;
- the record's `notes` say "- Admin 1: 7 Province or Territory", ... which gives each level's
  name and stated count.

Mapping: unit_id = adm<n>_pcode; name = adm<n>_name; name_alt = adm<n>_name1; parent_id =
adm<n-1>_pcode. Licence, source and dates come from the record. The original layers are read
unless `edge_matched=True`.

A country with no record: `describe` returns available False with the API's answer, and `fetch`
raises ProviderUnavailable. It never falls back to another provider.
"""
from __future__ import annotations

import json
import re
import shutil
import tempfile
import zipfile
from pathlib import Path, PurePosixPath

import geopandas as gpd
import pyogrio

from anora import fetch
from anora.frame.model import BoundaryLevel, BoundarySet, ProviderUnavailable
from anora.frame.providers import (
    BoundaryValidationError,
    make_units,
    pluralise,
    validate_boundary_set,
)

API = "https://data.humdata.org/api/3/action/package_show"
DATASET_PAGE = "https://data.humdata.org/dataset/{id}"
# Licences whose terms allow redistribution with attribution (CKAN licence ids). Any other
# licence is treated as not redistributable, and the notes say so.
OPEN_LICENCES = {"cc-by", "cc-by-igo", "cc-by-sa", "cc-zero", "cc0", "odc-by", "odc-odbl", "odc-pddl"}
# [ \t], not \s: a line with no level name ("- Admin 2: 77", NPL in December 2026) must not take the next line's text.
NOTES_LEVEL_RE = re.compile(r"^[ \t]*-[ \t]*Admin[ \t]+(\d+)[ \t]*:[ \t]*(\d+)[ \t]*(.*?)[ \t]*$",
                            re.MULTILINE | re.IGNORECASE)
FORMAT_PREFERENCE = (("geodatabase", "gdb", "file geodatabase"), ("shp", "shapefile", "zipped shapefile"))


def dataset_id(country: str) -> str:
    """The HDX dataset id of a country's COD-AB: "cod-ab-pak"."""
    return f"cod-ab-{country.strip().lower()}"


def levels_from_notes(notes: str) -> dict[int, tuple[str, int]]:
    """{level: (name, stated count)} from lines such as "- Admin 2: 160 District"; the name is "" when the
    line gives only the count."""
    out = {}
    for m in NOTES_LEVEL_RE.finditer(notes or ""):
        out[int(m.group(1))] = (m.group(3).strip(), int(m.group(2)))
    return out


def _safe_extract(zip_path: Path, dest: Path) -> None:
    """Extract a zip into `dest` (created via a temporary folder beside it, then renamed), refusing
    members with absolute paths, '..' or links (fetch.unsafe_member)."""
    tmp = Path(tempfile.mkdtemp(dir=dest.parent, prefix=dest.name + ".", suffix=".part"))
    try:
        with zipfile.ZipFile(zip_path) as z:
            bad = fetch.unsafe_member(z)
            if bad is not None:
                raise fetch.FetchError(f"{zip_path} holds an unsafe path {bad!r}; not extracted")
            z.extractall(tmp)
        tmp.chmod(0o755)          # mkdtemp creates 0700
        tmp.replace(dest)
    except BaseException:
        shutil.rmtree(tmp, ignore_errors=True)
        raise


def _dataset_in(folder: Path) -> Path:
    """The vector dataset inside an extracted folder: a .gdb directory, else the folder holding the
    shapefiles, else a single .gpkg."""
    gdbs = sorted(p for p in folder.rglob("*.gdb") if p.is_dir())
    if gdbs:
        return gdbs[0]
    shps = sorted(folder.rglob("*.shp"))
    if shps:
        return shps[0].parent
    gpkgs = sorted(folder.rglob("*.gpkg"))
    if gpkgs:
        return gpkgs[0]
    raise BoundaryValidationError(f"{folder} holds no .gdb, .shp or .gpkg")


def admin_layers(dataset: Path, iso3: str, edge_matched: bool = False) -> list[tuple[int, str]]:
    """[(level, layer)] for the layers `<iso3>_admin<n>` (or `<iso3>_admin<n>_em`), by level."""
    suffix = "_em" if edge_matched else ""
    pat = re.compile(rf"^{iso3.lower()}_admin(\d+){suffix}$", re.IGNORECASE)
    names = [str(n) for n, _ in pyogrio.list_layers(dataset)]
    found = sorted((int(m.group(1)), n) for n in names if (m := pat.match(n)))
    if not found:
        raise BoundaryValidationError(
            f"{dataset} has no layer named {iso3.lower()}_admin<n>{suffix}; its layers are {names}. The "
            f"layer names were measured only for Pakistan's release: this country's file may be laid out "
            f"differently. The local provider can read it with an explicit mapping.")
    if [n for n, _ in found] != list(range(len(found))):
        raise BoundaryValidationError(f"{dataset}: the admin layers are not 0, 1, 2, ... ({found})")
    return found


class OchaProvider:
    """OCHA COD-AB through HDX."""

    name = "ocha"

    def __init__(self, edge_matched: bool = False):
        """`edge_matched`: read the `_em` layers instead of the original ones."""
        self.edge_matched = edge_matched
        # One API call per country per provider: describe and fetch both need the record.
        self._records: dict[str, tuple[dict | None, str]] = {}

    # ---- the HDX record

    def use_record(self, country: str, rec: dict) -> None:
        """Take rec as the country's HDX record instead of asking the API (a record saved beside the download)."""
        self._records[country.strip().upper()] = (rec, "")

    def record(self, country: str) -> tuple[dict | None, str]:
        """(the dataset record, "") or (None, what the API answered). Network failures raise FetchError."""
        iso3 = country.strip().upper()
        if iso3 not in self._records:
            did = dataset_id(iso3)
            answer = fetch.get_json(API, params={"id": did})
            if answer.get("success") and answer.get("result"):
                self._records[iso3] = (answer["result"], "")
            else:
                err = answer.get("error") or {}
                msg = err.get("message") or json.dumps(err)[:200] or "no result"
                why = f"HDX has no dataset with the id {did} (the API at {API} answered: {msg})"
                self._records[iso3] = (None, why)
        return self._records[iso3]

    def describe(self, country: str) -> dict:
        """As `Provider.describe`, from the HDX record alone; unit counts are those its notes state."""
        iso3 = country.strip().upper()
        rec, why = self.record(iso3)
        if rec is None:
            return {"available": False, "version": None, "licence": None, "levels": [], "url": "", "note": why}
        stated = levels_from_notes(rec.get("notes", ""))
        levels = [{"level": 0, "name": "country", "n_units": None}]
        levels += [{"level": n, "name": nm.lower() or f"admin {n}", "n_units": c}
                   for n, (nm, c) in sorted(stated.items())]
        return {
            "available": True,
            "version": (rec.get("last_modified") or "")[:10],
            "licence": rec.get("license_title") or rec.get("license_id") or "",
            "levels": levels,
            "url": DATASET_PAGE.format(id=rec.get("name") or dataset_id(iso3)),
            "note": (f"{rec.get('title', '')}; source {rec.get('dataset_source', '')}; dataset date "
                     f"{rec.get('dataset_date', '')}; counts as the HDX record states them"),
        }

    def _resource(self, rec: dict) -> dict:
        """The record's resource to download: a geodatabase if any, else a shapefile (FORMAT_PREFERENCE)."""
        resources = rec.get("resources") or []
        for wanted in FORMAT_PREFERENCE:
            for r in resources:
                if str(r.get("format", "")).strip().lower() in wanted:
                    return r
        raise ProviderUnavailable(f"HDX dataset {rec.get('name')} has no geodatabase or shapefile resource; "
                                  f"its formats are {[r.get('format') for r in resources]}")

    # ---- fetching

    def fetch(self, country: str, cache_dir: Path) -> BoundarySet:
        """Download (or reuse) the COD-AB, extract it if zipped and return the validated BoundarySet.
        The HDX record is saved beside the download so the build can be traced to it."""
        iso3 = country.strip().upper()
        rec, why = self.record(iso3)
        if rec is None:
            raise ProviderUnavailable(why)
        res = self._resource(rec)
        folder = Path(cache_dir) / "ocha"
        folder.mkdir(parents=True, exist_ok=True)
        rec_path = folder / f"{rec['name']}.package_show.json"
        with rec_path.open("w", encoding="utf-8", newline="\n") as f:
            json.dump(rec, f, ensure_ascii=False, indent=1, sort_keys=True)
            f.write("\n")
        fname = Path(str(res.get("name") or PurePosixPath(res["url"]).name)).name
        dl = fetch.download(res["url"], folder / fname)
        if zipfile.is_zipfile(dl.path):
            stem = dl.path.name[:-4] if dl.path.name.lower().endswith(".zip") else dl.path.name
            # The folder name carries the zip's hash, so a new release never reuses an old extraction.
            out = folder / f"{stem}-{dl.sha256[:12]}"
            if not out.is_dir():
                _safe_extract(dl.path, out)
            dataset = _dataset_in(out)
        else:
            dataset = dl.path
        return self.read(dataset, iso3, rec, dl)

    def read(self, dataset: Path, iso3: str, rec: dict, dl: fetch.Download | None = None) -> BoundarySet:
        """Build the BoundarySet from an opened COD-AB dataset and its HDX record."""
        stated = levels_from_notes(rec.get("notes", ""))
        levels: list[BoundaryLevel] = []
        notes: list[str] = []
        country_name = iso3
        layers = admin_layers(dataset, iso3, self.edge_matched)
        for n, layer in layers:
            df = gpd.read_file(dataset, layer=layer)
            pc, nm, alt = f"adm{n}_pcode", f"adm{n}_name", f"adm{n}_name1"
            need = [pc, nm] + ([f"adm{n-1}_pcode"] if n else [])
            missing = [c for c in need if c not in df.columns]
            if missing:
                raise BoundaryValidationError(f"{dataset} layer {layer} lacks {missing}; its columns are "
                                              f"{list(df.columns)}")
            units = make_units(df, pc, nm, alt if alt in df.columns else None, f"adm{n-1}_pcode" if n else None)
            if n == 0:
                country_name = str(df[nm].iloc[0])
                name = "country"
            else:
                name = stated.get(n, ("",))[0].lower() or f"admin {n}"
                if name == f"admin {n}":
                    notes.append(f"level {n}: the HDX record does not name this level, so it is called \"{name}\"")
                if n in stated and stated[n][1] != len(df):
                    notes.append(f"level {n} ({name}): the HDX record states {stated[n][1]} units; the file "
                                 f"has {len(df)}")
            plural = "countries" if n == 0 else (f"admin {n} units" if name == f"admin {n}" else pluralise(name))
            levels.append(BoundaryLevel(level=n, name=name, name_plural=plural, units=units))
        if levels and "version" in df.columns:
            notes.append(f"COD-AB version attribute of the finest layer: {sorted(set(map(str, df['version'])))}")
        notes.append(f"layers read: {', '.join(lay for _, lay in layers)}"
                     + ("" if self.edge_matched else " (the original, not the edge-matched _em layers)"))
        notes.append(f"HDX dataset {rec.get('name')}: dataset date {rec.get('dataset_date')}; record last "
                     f"modified {rec.get('last_modified')}; source {rec.get('dataset_source')}")
        lic_id = str(rec.get("license_id") or "")
        licence = str(rec.get("license_title") or lic_id)
        redistributable = lic_id in OPEN_LICENCES
        if not redistributable:
            notes.append(f"licence {licence!r} (id {lic_id!r}) is not one this program knows to allow "
                         f"redistribution, so the geometry is treated as not redistributable")
        org = (rec.get("organization") or {}).get("title", "")
        publisher = "; ".join(x for x in (org, f"source: {rec.get('dataset_source')}"
                                          if rec.get("dataset_source") else "") if x)
        sources = []
        if dl is not None:
            sources.append(dl.source_file(
                key=f"cod-ab-{iso3.lower()}", publisher=publisher, licence=licence,
                licence_url=str(rec.get("license_url") or ""),
                note=f"HDX {DATASET_PAGE.format(id=rec.get('name'))}; dataset date {rec.get('dataset_date')}"))
        bs = BoundarySet(
            country=iso3, country_name=country_name, provider=self.name,
            version=(rec.get("last_modified") or "")[:10], licence=licence,
            redistributable=redistributable, levels=levels, sources=sources, notes=notes,
        )
        return validate_boundary_set(bs)
