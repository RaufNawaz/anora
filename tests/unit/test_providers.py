"""Boundary providers: validation, level names, GADM / OCHA column mapping, local files, choosing.

Unit tests write small synthetic files in tmp_path and replace HTTP; nothing here downloads unless
it is marked `network`, and those tests run only with ANORA_NETWORK=1.
"""
from __future__ import annotations

import io
import os
import zipfile
from pathlib import Path
from types import SimpleNamespace

import geopandas as gpd
import pandas as pd
import pytest
from shapely.geometry import Point, Polygon, box

from anora import fetch
from anora.frame.model import BoundaryLevel, BoundarySet, ProviderUnavailable
from anora.frame.providers import (
    LEVEL_COLUMNS,
    BoundaryValidationError,
    choose_provider,
    get_provider,
    level_name_from_types,
    pluralise,
    pluralise_word,
    validate_boundary_set,
    validate_level,
)
from anora.frame.providers import gadm as gadm_mod
from anora.frame.providers import ocha as ocha_mod
from anora.frame.providers.gadm import GadmProvider
from anora.frame.providers.local import PARENT_BY_CONTAINMENT, LocalLevel, LocalProvider
from anora.frame.providers.ocha import OchaProvider, levels_from_notes

BOWTIE = Polygon([(0, 0), (1, 1), (1, 0), (0, 1), (0, 0)])       # self-intersecting: invalid
FLAT = Polygon([(0, 0), (1, 1), (2, 2), (0, 0)])                  # zero area: make_valid gives a line


# --------------------------------------------------------------------------- helpers

def units(rows, crs="EPSG:4326"):
    """rows: (unit_id, name, parent_id, geometry)."""
    return gpd.GeoDataFrame(
        {"unit_id": [r[0] for r in rows], "name": [r[1] for r in rows], "name_alt": [None] * len(rows),
         "parent_id": [r[2] for r in rows]},
        geometry=[r[3] for r in rows], crs=crs)[LEVEL_COLUMNS]


def two_levels():
    l0 = units([("X", "Xland", None, box(0, 0, 2, 1))])
    l1 = units([("X.1", "West", "X", box(0, 0, 1, 1)), ("X.2", "East", "X", box(1, 0, 2, 1))])
    return l0, l1


def bset(*levels_units):
    lv = [BoundaryLevel(level=i, name=f"l{i}", name_plural=f"l{i}s", units=u) for i, u in enumerate(levels_units)]
    return BoundarySet(country="XXX", country_name="Xland", provider="test", version="1", licence="",
                       redistributable=False, levels=lv)


@pytest.fixture
def http(monkeypatch):
    """Replace anora.fetch's HTTP seam. Set `http.routes[url] = response` (callable or FakeResponse)."""
    Http = SimpleNamespace(routes={}, log=[])

    def fake(method, url, *, stream=False, params=None):
        Http.log.append((method, url, params))
        key = url + ("?" + "&".join(f"{k}={v}" for k, v in sorted(params.items())) if params else "")
        if key not in Http.routes:
            raise AssertionError(f"unexpected HTTP {method} {key}")
        r = Http.routes[key]
        return r(method) if callable(r) else r

    monkeypatch.setattr(fetch, "_http_request", fake)
    return Http


class FakeResponse:
    def __init__(self, status=200, body=b"", json_body=None):
        self.status_code = status
        self._body = body
        self._json = json_body
        self.headers = {"Content-Length": str(len(body))}

    def iter_content(self, chunk_size=1024):
        for i in range(0, len(self._body), chunk_size):
            yield self._body[i:i + chunk_size]

    def json(self):
        if self._json is None:
            raise ValueError("not JSON")
        return self._json

    def close(self):
        pass


# --------------------------------------------------------------------------- level names

@pytest.mark.parametrize(("word", "plural"), [
    ("district", "districts"), ("taluk", "taluks"), ("territory", "territories"), ("county", "counties"),
    ("parish", "parishes"), ("canton", "cantons"), ("valley", "valleys"), ("box", "boxes"),
    ("branch", "branches"), ("area", "areas"), ("", ""),
])
def test_pluralise_word(word, plural):
    assert pluralise_word(word) == plural


@pytest.mark.parametrize(("name", "plural"), [
    ("union territory", "union territories"),
    ("province or territory", "provinces or territories"),
    ("centrally administered area", "centrally administered areas"),
    ("tehsil", "tehsils"),
    ("first-level administrative subdivision of the country", "first-level administrative subdivisions of the country"),
    ("district or division of a province", "districts or divisions of a province"),
])
def test_pluralise_phrase(name, plural):
    assert pluralise(name) == plural


def test_level_name_single_type():
    assert level_name_from_types(["District"] * 5, 2) == ("district", "districts", None)


def test_level_name_mixed_types_uses_most_common_and_notes_the_mix():
    name, plural, note = level_name_from_types(["State"] * 31 + ["Union Territory"] * 10, 1)
    assert (name, plural) == ("state", "states")
    assert note is not None and "State 31" in note and "Union Territory 10" in note and "level 1" in note


def test_level_name_tie_goes_to_alphabetically_first():
    assert level_name_from_types(["Region", "County"], 1)[0] == "county"


def test_level_name_with_no_types():
    name, plural, note = level_name_from_types([None, "NA", "", float("nan")], 3)
    assert (name, plural) == ("admin 3", "admin 3 units") and "no unit type" in note


# --------------------------------------------------------------------------- validation

def test_valid_set_passes_and_says_nothing_was_repaired():
    bs = validate_boundary_set(bset(*two_levels()))
    assert [len(lv.units) for lv in bs.levels] == [1, 2]
    assert any("none was repaired" in n for n in bs.notes)


def test_invalid_geometry_is_repaired_and_reported():
    l0, l1 = two_levels()
    l1.loc[1, "geometry"] = BOWTIE
    bs = validate_boundary_set(bset(l0, l1))
    assert bs.levels[1].units.geometry.is_valid.all()
    repairs = [n for n in bs.notes if "make_valid" in n]
    assert len(repairs) == 1 and "1 of 2" in repairs[0] and "X.2" in repairs[0] and "level 1" in repairs[0]
    assert not any("none was repaired" in n for n in bs.notes)


def test_validate_level_returns_notes_without_touching_valid_input():
    l0, _ = two_levels()
    out, notes = validate_level(l0, 0, None)
    assert notes == [] and out is l0


REJECTIONS = {
    "extra_column": "must be exactly", "missing_column": "must be exactly", "column_order": "must be exactly",
    "duplicate_id": "not unique", "blank_id": "no unit_id", "numeric_id": "must be a string", "no_name": "no name",
    "orphan_parent": "not a unit one level up", "missing_parent": "no parent_id",
    "parent_at_level_0": "must have no parent_id", "wrong_crs": "EPSG:3857", "no_crs": "no CRS",
    "empty_geometry": "no geometry", "null_geometry": "no geometry", "point_geometry": "Polygon or MultiPolygon",
    "unrepairable": "leaves no polygon", "not_geodataframe": "not a GeoDataFrame", "no_units": "no units",
}


@pytest.mark.parametrize("breakage", sorted(REJECTIONS))
def test_validation_rejects(breakage):
    l0, l1 = two_levels()
    if breakage == "extra_column":
        l1["extra"] = 1
    elif breakage == "missing_column":
        l1 = l1.drop(columns=["name_alt"])
    elif breakage == "column_order":
        l1 = l1[["name", "unit_id", "name_alt", "parent_id", "geometry"]]
    elif breakage == "duplicate_id":
        l1.loc[1, "unit_id"] = "X.1"
    elif breakage == "blank_id":
        l1.loc[1, "unit_id"] = " "
    elif breakage == "numeric_id":
        l1["unit_id"] = [1, 2]
    elif breakage == "no_name":
        l1.loc[0, "name"] = None
    elif breakage == "orphan_parent":
        l1.loc[0, "parent_id"] = "Y"
    elif breakage == "missing_parent":
        l1.loc[0, "parent_id"] = None
    elif breakage == "parent_at_level_0":
        l0.loc[0, "parent_id"] = "Z"
    elif breakage == "wrong_crs":
        l1 = l1.set_crs(3857, allow_override=True)
    elif breakage == "no_crs":
        l1 = l1.set_crs(None, allow_override=True)
    elif breakage == "empty_geometry":
        l1.loc[0, "geometry"] = Polygon()
    elif breakage == "null_geometry":
        l1.loc[0, "geometry"] = None
    elif breakage == "point_geometry":
        l1.loc[0, "geometry"] = Point(0.5, 0.5)
    elif breakage == "unrepairable":
        l1.loc[0, "geometry"] = FLAT
    elif breakage == "not_geodataframe":
        l1 = pd.DataFrame(l1)
    elif breakage == "no_units":
        l1 = l1.iloc[0:0]
    with pytest.raises(BoundaryValidationError, match=REJECTIONS[breakage]):
        validate_boundary_set(bset(l0, l1))


def test_validation_rejects_levels_out_of_order():
    l0, l1 = two_levels()
    bs = bset(l0, l1)
    bs.levels[1].level = 2
    with pytest.raises(BoundaryValidationError, match="0, 1, 2"):
        validate_boundary_set(bs)


def test_validation_rejects_unnamed_level():
    bs = bset(*two_levels())
    bs.levels[1].name = ""
    with pytest.raises(BoundaryValidationError, match="no name"):
        validate_boundary_set(bs)


def test_validation_message_names_the_offending_ids():
    l0, l1 = two_levels()
    l1.loc[0, "parent_id"] = "NOPE"
    with pytest.raises(BoundaryValidationError, match=r"X\.1 -> NOPE"):
        validate_boundary_set(bset(l0, l1))


# --------------------------------------------------------------------------- GADM-shaped file

GADM_L1_COLS = ["GID_1", "GID_0", "COUNTRY", "NAME_1", "VARNAME_1", "NL_NAME_1", "TYPE_1", "ENGTYPE_1",
                "CC_1", "HASC_1", "ISO_1"]
GADM_L2_COLS = ["GID_2", "GID_0", "COUNTRY", "GID_1", "NAME_1", "NL_NAME_1", "NAME_2", "VARNAME_2",
                "NL_NAME_2", "TYPE_2", "ENGTYPE_2", "CC_2", "HASC_2"]


def write_gadm(path: Path, invalid_l2: bool = False) -> Path:
    """A GADM 4.1-shaped GeoPackage for 'XYZ': layers ADM_ADM_0..2 with the columns measured in
    gadm41_IND.gpkg and gadm41_PAK.gpkg, a second level-0 row under a Z code, and missing text
    written as "NA" the way GADM writes it."""
    path.parent.mkdir(parents=True, exist_ok=True)
    l0 = gpd.GeoDataFrame({"GID_0": ["XYZ", "Z99"], "COUNTRY": ["Xyzland", "Xyzland"]},
                          geometry=[box(0, 0, 3, 1), box(3, 0, 4, 1)], crs=4326)
    l1 = gpd.GeoDataFrame({
        "GID_1": ["XYZ.1_1", "XYZ.2_1", "Z99.3_1"], "GID_0": ["XYZ", "XYZ", "Z99"], "COUNTRY": ["Xyzland"] * 3,
        "NAME_1": ["Alpha", "Beta", "Gamma"], "VARNAME_1": ["Alfa|Alpha Province", "NA", "NA"],
        "NL_NAME_1": ["NA"] * 3, "TYPE_1": ["State", "State", "Union Territor"],
        "ENGTYPE_1": ["State", "State", "Union Territory"], "CC_1": ["NA"] * 3, "HASC_1": ["NA"] * 3,
        "ISO_1": ["NA"] * 3,
    }, geometry=[box(0, 0, 2, 1), box(2, 0, 3, 1), box(3, 0, 4, 1)], crs=4326)[GADM_L1_COLS + ["geometry"]]
    l2_geoms = [box(0, 0, 1, 1), box(1, 0, 2, 1), box(2, 0, 3, 1), box(3, 0, 4, 1)]
    if invalid_l2:
        l2_geoms[1] = Polygon([(1, 0), (2, 1), (2, 0), (1, 1), (1, 0)])     # bow-tie
    l2 = gpd.GeoDataFrame({
        "GID_2": ["XYZ.1.1_1", "XYZ.1.2_1", "XYZ.2.1_1", "Z99.3.1_1"], "GID_0": ["XYZ", "XYZ", "XYZ", "Z99"],
        "COUNTRY": ["Xyzland"] * 4, "GID_1": ["XYZ.1_1", "XYZ.1_1", "XYZ.2_1", "Z99.3_1"],
        "NAME_1": ["Alpha", "Alpha", "Beta", "Gamma"], "NL_NAME_1": ["NA"] * 4,
        "NAME_2": ["A1", "A2", "B1", "G1"], "VARNAME_2": ["NA"] * 4, "NL_NAME_2": ["NA"] * 4,
        "TYPE_2": ["District"] * 4, "ENGTYPE_2": ["District"] * 4, "CC_2": ["NA"] * 4, "HASC_2": ["NA"] * 4,
    }, geometry=l2_geoms, crs=4326)[GADM_L2_COLS + ["geometry"]]
    for i, df in enumerate((l0, l1, l2)):
        df.to_file(path, layer=f"ADM_ADM_{i}", driver="GPKG")
    return path


def test_gadm_mapping_from_a_gadm_shaped_file(tmp_path, http):
    cache = tmp_path / "cache"
    write_gadm(cache / "gadm" / "gadm41_XYZ.gpkg")     # placed by hand: no HTTP call is allowed
    bs = GadmProvider().fetch("xyz", cache)
    assert http.log == []
    assert (bs.country, bs.country_name, bs.provider, bs.version) == ("XYZ", "Xyzland", "gadm", "4.1")
    assert bs.redistributable is False and bs.licence == gadm_mod.LICENCE
    assert [(lv.level, lv.name, lv.name_plural, len(lv.units)) for lv in bs.levels] == [
        (0, "country", "countries", 2), (1, "state", "states", 3), (2, "district", "districts", 4)]
    l0, l1, l2 = (lv.units for lv in bs.levels)
    assert list(l0["unit_id"]) == ["XYZ", "Z99"] and list(l0["name"]) == ["Xyzland", "Xyzland"]
    assert l0["parent_id"].isna().all()
    assert list(l1["parent_id"]) == ["XYZ", "XYZ", "Z99"]
    assert list(l1["name_alt"]) == ["Alfa|Alpha Province", None, None]     # "NA" read as none
    assert list(l2["unit_id"]) == ["XYZ.1.1_1", "XYZ.1.2_1", "XYZ.2.1_1", "Z99.3.1_1"]
    assert list(l2["parent_id"]) == ["XYZ.1_1", "XYZ.1_1", "XYZ.2_1", "Z99.3_1"]
    assert all(list(lv.units.columns) == LEVEL_COLUMNS and lv.units.crs.to_epsg() == 4326 for lv in bs.levels)
    notes = " | ".join(bs.notes)
    assert "Z99" in notes and "State 2" in notes and "Union Territory 1" in notes
    assert "none was repaired" in notes
    (src,) = bs.sources
    assert src.key == "gadm41_XYZ" and src.url == gadm_mod.URL.format(iso3="XYZ")
    assert src.licence_url == gadm_mod.LICENCE_URL and len(src.sha256) == 64


def test_gadm_repairs_are_reported(tmp_path, http):
    cache = tmp_path / "cache"
    write_gadm(cache / "gadm" / "gadm41_XYZ.gpkg", invalid_l2=True)
    bs = GadmProvider().fetch("XYZ", cache)
    assert bs.levels[2].units.geometry.is_valid.all()
    assert any("make_valid" in n and "XYZ.1.2_1" in n and "1 of 4" in n for n in bs.notes)


def test_gadm_missing_column_is_named(tmp_path, http):
    path = write_gadm(tmp_path / "cache" / "gadm" / "gadm41_XYZ.gpkg")
    l1 = gpd.read_file(path, layer="ADM_ADM_1").drop(columns=["ENGTYPE_1"])
    l1.to_file(path, layer="ADM_ADM_1", driver="GPKG")
    with pytest.raises(BoundaryValidationError, match="ENGTYPE_1"):
        GadmProvider().fetch("XYZ", tmp_path / "cache")


def test_gadm_404_is_unavailable(tmp_path, http):
    http.routes[gadm_mod.URL.format(iso3="QQQ")] = FakeResponse(404, b"")
    with pytest.raises(ProviderUnavailable, match="QQQ"):
        GadmProvider().fetch("QQQ", tmp_path)


def test_gadm_describe(tmp_path, http):
    http.routes[gadm_mod.URL.format(iso3="XYZ")] = FakeResponse(200, b"x" * 10)
    http.routes[gadm_mod.URL.format(iso3="QQQ")] = FakeResponse(404, b"")
    d = GadmProvider().describe("XYZ")
    assert d["available"] is True and d["levels"] == [] and d["version"] == "4.1"
    assert GadmProvider().describe("QQQ")["available"] is False
    assert GadmProvider().describe("not a code")["available"] is False
    # with the file already downloaded, levels and counts come from it, without HTTP
    cache = tmp_path / "cache"
    path = write_gadm(cache / "gadm" / "gadm41_XYZ.gpkg")
    fetch.write_sidecar(path, fetch.sha256_file(path))
    http.log.clear()
    d = GadmProvider(cache_dir=cache).describe("XYZ")
    assert http.log == []
    assert d["levels"] == [{"level": 0, "name": "country", "n_units": 2},
                           {"level": 1, "name": "state", "n_units": 3},
                           {"level": 2, "name": "district", "n_units": 4}]


# --------------------------------------------------------------------------- OCHA-shaped file

OCHA_NOTES = ("Xyzland administrative level 0-2 boundaries (COD-AB) dataset version 01.  \n  \n"
              "This dataset is structured into 2 levels:  \n- Admin 1: 2 Province or Territory  \n"
              "- Admin 2: 3 District  \n  \n")
RES_URL = "https://data.example.org/download/xyz_admin_boundaries.gdb.zip"


def ocha_record(notes=OCHA_NOTES, resources=None):
    return {
        "name": "cod-ab-xyz", "title": "Xyzland - Subnational Administrative Boundaries",
        "license_id": "cc-by-igo",
        "license_title": "Creative Commons Attribution for Intergovernmental Organisations (CC BY-IGO)",
        "license_url": "http://creativecommons.org/licenses/by/3.0/igo/legalcode",
        "dataset_source": "Test Source", "organization": {"title": "OCHA FISS"},
        "dataset_date": "[2022-09-09T00:00:00 TO 2024-09-27T23:59:59]",
        "last_modified": "2026-08-14T07:22:37.185366", "notes": notes,
        "resources": resources if resources is not None else [
            {"name": "xyz_admin_boundaries.xlsx", "format": "XLSX", "url": "https://data.example.org/x.xlsx"},
            {"name": "xyz_admin_boundaries.gdb.zip", "format": "Geodatabase", "url": RES_URL},
        ],
    }


def write_ocha_gdb(folder: Path) -> Path:
    """An OCHA COD-AB-shaped file geodatabase for 'XYZ' (layer and column names as measured in
    pak_admin_boundaries.gdb), zipped as HDX serves it. Returns the zip's path."""
    folder.mkdir(parents=True, exist_ok=True)
    gdb = folder / "xyz_admin_boundaries.gdb"
    common = {"valid_on": "2022-09-09", "version": "v01", "lang": "en"}
    l0 = gpd.GeoDataFrame({"adm0_name": ["Xyzland"], "adm0_name1": [None], "adm0_pcode": ["XY"], **{
        k: [v] for k, v in common.items()}}, geometry=[box(0, 0, 3, 1)], crs=4326)
    l1 = gpd.GeoDataFrame({"adm1_name": ["North", "South"], "adm1_name1": ["Nord", None],
                           "adm1_pcode": ["XY1", "XY2"], "adm0_name": ["Xyzland"] * 2, "adm0_pcode": ["XY"] * 2,
                           **{k: [v] * 2 for k, v in common.items()}},
                          geometry=[box(0, 0, 2, 1), box(2, 0, 3, 1)], crs=4326)
    l2 = gpd.GeoDataFrame({"adm2_name": ["N1", "N2", "S1"], "adm2_name1": [None] * 3,
                           "adm2_pcode": ["XY101", "XY102", "XY201"], "adm1_name": ["North", "North", "South"],
                           "adm1_pcode": ["XY1", "XY1", "XY2"], "adm0_pcode": ["XY"] * 3,
                           **{k: [v] * 3 for k, v in common.items()}},
                          geometry=[box(0, 0, 1, 1), box(1, 0, 2, 1), box(2, 0, 3, 1)], crs=4326)
    for n, df in enumerate((l0, l1, l2)):
        df.to_file(gdb, layer=f"xyz_admin{n}", driver="OpenFileGDB")
        df.to_file(gdb, layer=f"xyz_admin{n}_em", driver="OpenFileGDB")   # edge-matched copies
    zpath = folder / "xyz_admin_boundaries.gdb.zip"
    with zipfile.ZipFile(zpath, "w") as z:
        for f in sorted(gdb.rglob("*")):
            z.write(f, f.relative_to(folder).as_posix())
    return zpath


def route_ocha(http, iso3, record, zip_bytes=b""):
    key = f"{ocha_mod.API}?id=cod-ab-{iso3.lower()}"
    if record is None:
        http.routes[key] = FakeResponse(404, json_body={"success": False, "error": {
            "__type": "Not Found Error", "message": "Not found"}})
    else:
        http.routes[key] = FakeResponse(200, json_body={"success": True, "result": record})
        http.routes[RES_URL] = FakeResponse(200, zip_bytes)


def test_levels_from_notes():
    assert levels_from_notes(OCHA_NOTES) == {1: ("Province or Territory", 2), 2: ("District", 3)}
    assert levels_from_notes("") == {}


def test_ocha_fetch_from_an_ocha_shaped_geodatabase(tmp_path, http):
    zpath = write_ocha_gdb(tmp_path / "src")
    route_ocha(http, "XYZ", ocha_record(), zpath.read_bytes())
    cache = tmp_path / "cache"
    bs = OchaProvider().fetch("XYZ", cache)
    assert (bs.country, bs.country_name, bs.provider, bs.version) == ("XYZ", "Xyzland", "ocha", "2026-08-14")
    assert bs.redistributable is True and "CC BY-IGO" in bs.licence
    assert [(lv.level, lv.name, lv.name_plural, len(lv.units)) for lv in bs.levels] == [
        (0, "country", "countries", 1), (1, "province or territory", "provinces or territories", 2),
        (2, "district", "districts", 3)]
    l0, l1, l2 = (lv.units for lv in bs.levels)
    assert list(l0["unit_id"]) == ["XY"]
    assert list(l1["unit_id"]) == ["XY1", "XY2"] and list(l1["parent_id"]) == ["XY", "XY"]
    assert list(l1["name_alt"]) == ["Nord", None]
    assert list(l2["parent_id"]) == ["XY1", "XY1", "XY2"]
    notes = " | ".join(bs.notes)
    assert "xyz_admin2" in notes and "_em" in notes and "2022-09-09" in notes
    (src,) = bs.sources
    assert src.url == RES_URL and src.key == "cod-ab-xyz" and src.licence_url.startswith("http://creativecommons")
    assert (cache / "ocha" / "cod-ab-xyz.package_show.json").is_file()
    # a second fetch reuses the cached zip and its extraction
    http.routes[RES_URL] = lambda method: (_ for _ in ()).throw(AssertionError("downloaded twice"))
    assert len(OchaProvider().fetch("XYZ", cache).levels[2].units) == 3


def test_ocha_edge_matched_layers_on_request(tmp_path):
    zpath = write_ocha_gdb(tmp_path / "src")
    with zipfile.ZipFile(zpath) as z:
        z.extractall(tmp_path / "x")
    bs = OchaProvider(edge_matched=True).read(tmp_path / "x" / "xyz_admin_boundaries.gdb", "XYZ", ocha_record())
    assert any("xyz_admin2_em" in n for n in bs.notes)
    assert not any("not the edge-matched" in n for n in bs.notes)


def test_ocha_layers_not_found_lists_what_is_there(tmp_path):
    path = write_gadm(tmp_path / "g.gpkg")
    with pytest.raises(BoundaryValidationError, match=r"xyz_admin<n>.*ADM_ADM_0"):
        OchaProvider().read(path, "XYZ", ocha_record())


def test_ocha_stated_count_mismatch_is_noted(tmp_path):
    zpath = write_ocha_gdb(tmp_path / "src")
    with zipfile.ZipFile(zpath) as z:
        z.extractall(tmp_path / "x")
    notes = OCHA_NOTES.replace("3 District", "4 District")
    bs = OchaProvider().read(tmp_path / "x" / "xyz_admin_boundaries.gdb", "XYZ", ocha_record(notes=notes))
    assert any("states 4 units; the file has 3" in n for n in bs.notes)


def test_ocha_unavailable(tmp_path, http):
    route_ocha(http, "QQQ", None)
    d = OchaProvider().describe("QQQ")
    assert d["available"] is False and "cod-ab-qqq" in d["note"] and "Not found" in d["note"]
    with pytest.raises(ProviderUnavailable, match="cod-ab-qqq"):
        OchaProvider().fetch("QQQ", tmp_path)


def test_ocha_describe(http):
    route_ocha(http, "XYZ", ocha_record())
    d = OchaProvider().describe("XYZ")
    assert d["available"] is True and d["version"] == "2026-08-14"
    assert d["url"] == "https://data.humdata.org/dataset/cod-ab-xyz"
    assert d["levels"] == [{"level": 0, "name": "country", "n_units": None},
                           {"level": 1, "name": "province or territory", "n_units": 2},
                           {"level": 2, "name": "district", "n_units": 3}]


def test_ocha_without_a_vector_resource(tmp_path, http):
    route_ocha(http, "XYZ", ocha_record(resources=[{"name": "a.xlsx", "format": "XLSX", "url": "u"}]))
    with pytest.raises(ProviderUnavailable, match="XLSX"):
        OchaProvider().fetch("XYZ", tmp_path)


def test_ocha_refuses_unsafe_zip(tmp_path, http):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("../evil.txt", "x")
    route_ocha(http, "XYZ", ocha_record(), buf.getvalue())
    with pytest.raises(fetch.FetchError, match="unsafe path"):
        OchaProvider().fetch("XYZ", tmp_path)
    assert not (tmp_path / "evil.txt").exists()


# --------------------------------------------------------------------------- choosing

def test_choose_ocha_when_available(http):
    route_ocha(http, "XYZ", ocha_record())
    p, why = choose_provider("xyz")
    assert p.name == "ocha" and "OCHA" in why and "cod-ab-xyz" in why and "--provider gadm" in why


def test_choose_gadm_when_ocha_has_none(http):
    route_ocha(http, "QQQ", None)
    p, why = choose_provider("QQQ")
    assert p.name == "gadm" and "GADM 4.1" in why and "no COD-AB" in why and "Not found" in why


def test_explicit_ocha_never_falls_back(http):
    route_ocha(http, "QQQ", None)
    with pytest.raises(ProviderUnavailable, match="does not fall back"):
        choose_provider("QQQ", requested="ocha")


def test_explicit_gadm(http):
    p, why = choose_provider("XYZ", requested="gadm")
    assert p.name == "gadm" and "requested" in why and http.log == []


def test_choose_propagates_network_failure(monkeypatch):
    def down(method, url, *, stream=False, params=None):
        import requests
        raise requests.exceptions.ConnectionError("offline")

    monkeypatch.setattr(fetch, "_http_request", down)
    with pytest.raises(fetch.FetchError, match="data.humdata.org"):
        choose_provider("PAK")


def test_get_provider():
    assert get_provider("GADM").name == "gadm"
    assert get_provider("ocha").name == "ocha"
    assert get_provider("local", levels=[LocalLevel(Path("x.gpkg"), "id", "name")]).name == "local"
    with pytest.raises(ValueError, match="unknown"):
        get_provider("osm")
    with pytest.raises(ValueError, match="mapping"):
        choose_provider("XYZ", requested="local")


# --------------------------------------------------------------------------- local files

def plain_levels(crs=4326):
    prov = gpd.GeoDataFrame({"code": ["P1", "P2"], "label": ["West", "East"]},
                            geometry=[box(0, 0, 2, 2), box(2, 0, 4, 2)], crs=4326)
    dist = gpd.GeoDataFrame({"dcode": [11, 12, 21], "dname": ["W-a", "W-b", "E-a"], "pcode": ["P1", "P1", "P2"],
                             "alt": ["Wa", None, ""]},
                            geometry=[box(0, 0, 1, 2), box(1, 0, 2, 2), box(2, 0, 4, 2)], crs=4326)
    if crs != 4326:
        prov, dist = prov.to_crs(crs), dist.to_crs(crs)
    return prov, dist


def test_local_reads_a_two_level_geopackage(tmp_path):
    prov, dist = plain_levels()
    gpkg = tmp_path / "country.gpkg"
    prov.to_file(gpkg, layer="provinces", driver="GPKG")
    dist.to_file(gpkg, layer="districts", driver="GPKG")
    p = LocalProvider(levels=[
        LocalLevel(gpkg, "code", "label", layer="provinces", name="province"),
        LocalLevel(gpkg, "dcode", "dname", layer="districts", parent_column="pcode", name_alt_column="alt",
                   name="district"),
    ], add_country_level=True, country_name="Twoland", licence="CC0", version="v1")
    bs = p.fetch("tWo", tmp_path / "unused")
    assert [(lv.level, lv.name, lv.name_plural, len(lv.units)) for lv in bs.levels] == [
        (0, "country", "countries", 1), (1, "province", "provinces", 2), (2, "district", "districts", 3)]
    assert list(bs.levels[0].units["unit_id"]) == ["TWO"] and bs.country_name == "Twoland"
    assert list(bs.levels[1].units["parent_id"]) == ["TWO", "TWO"]
    assert list(bs.levels[2].units["unit_id"]) == ["11", "12", "21"]          # integer codes as strings
    assert list(bs.levels[2].units["name_alt"]) == ["Wa", None, None]
    assert bs.levels[0].units.geometry.iloc[0].area == pytest.approx(8.0)
    assert {s.path for s in bs.sources} == {gpkg} and all(len(s.sha256) == 64 for s in bs.sources)
    d = p.describe("TWO")
    assert d["available"] and [lv["n_units"] for lv in d["levels"]] == [1, 2, 3]


def test_local_reads_shapefiles_with_parent_by_containment_and_reprojection(tmp_path):
    prov, dist = plain_levels(crs=3857)
    world = gpd.GeoDataFrame({"iso": ["TWO"], "nm": ["Twoland"]}, geometry=[box(0, 0, 4, 2)], crs=4326)
    world.to_file(tmp_path / "country.shp")
    prov.to_file(tmp_path / "prov.shp")
    dist.drop(columns=["pcode"]).to_file(tmp_path / "dist.shp")
    bs = LocalProvider(levels=[
        LocalLevel(tmp_path / "country.shp", "iso", "nm", name="country", name_plural="countries"),
        LocalLevel(tmp_path / "prov.shp", "code", "label", parent_column=PARENT_BY_CONTAINMENT, name="province"),
        LocalLevel(tmp_path / "dist.shp", "dcode", "dname", parent_column=PARENT_BY_CONTAINMENT, name="district"),
    ]).fetch("TWO")
    assert list(bs.levels[1].units["parent_id"]) == ["TWO", "TWO"]
    assert list(bs.levels[2].units["parent_id"]) == ["P1", "P1", "P2"]
    assert all(lv.units.crs.to_epsg() == 4326 for lv in bs.levels)
    assert sum("reprojected" in n for n in bs.notes) == 2
    assert sum("containment" in n for n in bs.notes) == 2
    assert {p.suffix for p in (s.path for s in bs.sources)} >= {".shp", ".shx", ".dbf", ".prj"}


def test_local_names_the_study_after_no_single_row(tmp_path):
    """No country name given: a level 0 of one row gives its name; a level 0 of several rows (provinces) gives the
    code the study was asked for, never the first row's name (the audit's "Dehepal" for provinces XSM1 and XSM3)."""
    prov, dist = plain_levels()
    prov.to_file(tmp_path / "prov.gpkg")
    dist.to_file(tmp_path / "dist.gpkg")
    levels = [LocalLevel(tmp_path / "prov.gpkg", "code", "label", name="province"),
              LocalLevel(tmp_path / "dist.gpkg", "dcode", "dname", parent_column="pcode", name="district")]
    assert LocalProvider(levels=levels).fetch("TWO").country_name == "TWO"
    assert LocalProvider(levels=levels, country_name="Twoland").fetch("TWO").country_name == "Twoland"
    one = gpd.GeoDataFrame({"iso": ["TWO"], "nm": ["Twoland"]}, geometry=[box(0, 0, 4, 2)], crs=4326)
    one.to_file(tmp_path / "country.gpkg")
    assert LocalProvider(levels=[LocalLevel(tmp_path / "country.gpkg", "iso", "nm", name="country"),
                                 LocalLevel(tmp_path / "prov.gpkg", "code", "label",
                                            parent_column=PARENT_BY_CONTAINMENT, name="province")]
                         ).fetch("TWO").country_name == "Twoland"


def test_local_containment_with_no_parent_is_an_error(tmp_path):
    prov, dist = plain_levels()
    dist.loc[2, "geometry"] = box(10, 10, 11, 11)          # outside every province
    prov.to_file(tmp_path / "p.gpkg")
    dist.to_file(tmp_path / "d.gpkg")
    with pytest.raises(BoundaryValidationError, match="21"):
        LocalProvider(levels=[
            LocalLevel(tmp_path / "p.gpkg", "code", "label", name="province"),
            LocalLevel(tmp_path / "d.gpkg", "dcode", "dname", parent_column=PARENT_BY_CONTAINMENT, name="district"),
        ], add_country_level=True).fetch("TWO")


@pytest.mark.parametrize("problem", ["no_crs", "missing_column", "missing_file", "no_parent_mapping",
                                     "parent_at_level_0", "bad_parent_id"])
def test_local_refuses(tmp_path, problem):
    prov, dist = plain_levels()
    if problem == "no_crs":
        dist = dist.set_crs(None, allow_override=True)
    if problem == "bad_parent_id":
        dist.loc[0, "pcode"] = "P9"
    prov.to_file(tmp_path / "p.gpkg")
    dist.to_file(tmp_path / "d.gpkg")
    lv0 = LocalLevel(tmp_path / "p.gpkg", "code", "label", name="province")
    lv1 = LocalLevel(tmp_path / "d.gpkg", "dcode", "dname", parent_column="pcode", name="district")
    if problem == "missing_column":
        lv1.name_column = "nope"
    if problem == "missing_file":
        lv1.path = tmp_path / "absent.gpkg"
    if problem == "no_parent_mapping":
        lv1.parent_column = None
    if problem == "parent_at_level_0":
        lv0.parent_column = "code"
    with pytest.raises((BoundaryValidationError, FileNotFoundError)):
        LocalProvider(levels=[lv0, lv1], add_country_level=True).fetch("TWO")


def test_local_describe_reports_unreadable_files(tmp_path):
    d = LocalProvider(levels=[LocalLevel(tmp_path / "absent.gpkg", "id", "name")]).describe("TWO")
    assert d["available"] is False and "could not read" in d["note"]


# --------------------------------------------------------------------------- network (ANORA_NETWORK=1)

network = [
    pytest.mark.network,
    pytest.mark.skipif(os.environ.get("ANORA_NETWORK") != "1",
                       reason="downloads real boundary files; runs only when ANORA_NETWORK=1 is set"),
]


def apply(marks):
    def wrap(f):
        for m in reversed(marks):
            f = m(f)
        return f
    return wrap


@pytest.fixture(scope="module")
def real_cache(tmp_path_factory):
    """ANORA_CACHE_DIR when set (so a second run reuses the downloads), else a temporary folder."""
    env = os.environ.get("ANORA_CACHE_DIR")
    return Path(env) if env else tmp_path_factory.mktemp("anora-cache")


def counts(bs):
    return [len(lv.units) for lv in bs.levels]


@apply(network)
def test_network_gadm_india(real_cache):
    bs = GadmProvider().fetch("IND", real_cache)
    assert bs.country_name == "India" and bs.levels[1].name == "state"
    # measured 26 November 2026 (docs/findings/boundary_sources.md)
    assert counts(bs) == [6, 41, 676, 2347]
    assert bs.sources[0].sha256 == fetch.read_sidecar(bs.sources[0].path)


@apply(network)
def test_network_gadm_pakistan(real_cache):
    bs = GadmProvider().fetch("PAK", real_cache)
    assert counts(bs) == [2, 8, 32, 141]
    assert [lv.name for lv in bs.levels] == ["country", "province", "division", "district"]


@apply(network)
def test_network_ocha_pakistan(real_cache):
    bs = OchaProvider().fetch("PAK", real_cache)
    assert counts(bs) == [1, 7, 160, 577]
    assert [lv.name for lv in bs.levels] == ["country", "province or territory", "district", "tehsil"]
    assert bs.redistributable is True


@apply(network)
def test_network_choose():
    p, why = choose_provider("PAK")
    assert p.name == "ocha", why
    p, why = choose_provider("IND")
    assert p.name == "gadm" and "cod-ab-ind" in why, why
    with pytest.raises(ProviderUnavailable):
        choose_provider("IND", requested="ocha")
