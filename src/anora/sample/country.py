"""The sample's made-up country and its datasets, generated from a fixed seed with no network.

The coastline is drawn as a smooth closed curve around a point of open ocean in the South Pacific (no country
is there, so the map never seems to show a real place). Four province seeds split it into Voronoi cells
(shapely.voronoi_polygons); twelve district seeds are placed in each province and spread by a few rounds of
Lloyd's relaxation; the 48 districts are the Voronoi cells of all the district seeds clipped to the coastline,
and each province is the union of its twelve, so neighbouring districts share their edges exactly. The names
are made of syllables, so none is meant to be a real place.

Three datasets, every number drawn from the same seed:
- `districts.xlsx`: one row per district, keyed by the frame's exact names: welfare, clinics per 10,000 people
  and population; and a second sheet, one row per province: a health budget per person (4 rows, so a test at
  provinces has too few degrees of freedom for a p). The tests read this file.
- `district_survey.csv`: literacy and rainfall per district, with one district's name misspelt and one
  district's province spelt differently from the frame, so two keys wait for a person (decision 21: no match
  verdict that no person saw).
- `clinics.csv`: one row per clinic, latitude and longitude, counted into every unit and hexagon.
- `lab_civic.csv`, for the forking-paths lab only (`anora course lab`, anora.course): civic_index per district, a
  planted null drawn from a stream of its own (make_lab), so the files above are as they were, and beside it 20
  made-up candidate regressors (LAB_CANDIDATES, make_lab_candidates), each from a stream of its own that reads
  neither the outcome nor another column, so a hit among them comes by chance at its expected rate.

Welfare is planted to rise with clinics per 10,000 and to carry a province effect and a spatially smooth
part, so that residuals cluster in space; the planted coefficients are in PLANTED. Measured in the Linux sandbox
on 26 December 2026 (illustrative: A4b's numbers are the ones that count): welfare on clinics at districts,
robust, p 0.001 (headline 0.005); with province fixed effects clustered by province, 43 residual df, 4 clusters,
clustered p 0.007 and residual Moran's I 0.10 (p 0.03). Everything here is labelled
"made up for the sample" and released under CC0 1.0.
"""
from __future__ import annotations

import csv
import io
import json
import math
import re
import zipfile
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import shapely
from shapely.geometry import MultiPoint, Point, Polygon
from shapely.geometry.polygon import orient

MADE_UP = "made up for the sample"
SEED = 20270112
ISO3 = "XSM"                  # in ISO 3166-1's user-assigned range (XAA-XZZ): no country has it
COUNTRY_NAME = f"Sample country ({MADE_UP})"
LICENCE = "CC0-1.0"
CENTRE = (-118.0, -33.5)      # lon, lat: open ocean, about 1,000 km from the nearest island
AXES_KM = (395.0, 262.0)      # the coastline's half-widths before its bays and capes
N_PROVINCES, N_PER_PROVINCE = 4, 12
H3_RES = 5                    # about 1,200 hexagons over the country
PLANTED = {"intercept": 52.0, "clinics_per_10k": 6.0, "province_sd": 2.0, "smooth_sd": 1.05, "noise_sd": 1.6,
           "smooth_km": 140.0}

KM_LAT = 110.574


def _km_lon(lat: float) -> float:
    return 111.320 * math.cos(math.radians(lat))


def _to_degrees(xy: np.ndarray) -> np.ndarray:
    """Local kilometres east and north of CENTRE -> lon, lat."""
    lon0, lat0 = CENTRE
    return np.column_stack([lon0 + xy[:, 0] / _km_lon(lat0), lat0 + xy[:, 1] / KM_LAT])


# --------------------------------------------------------------------------- names

ONSETS = ["b", "d", "f", "g", "h", "k", "l", "m", "n", "p", "r", "s", "t", "v", "z", "br", "dr", "kr", "st", "tr"]
VOWELS = ["a", "e", "i", "o", "u", "a", "e", "o"]
CODAS = ["", "", "", "n", "r", "l", "s", "m"]


def _names(rng: np.random.Generator, n: int, syllables: tuple[int, int]) -> list[str]:
    """n distinct pronounceable names, none within two letters' edit of another (so a misspelling of one never
    reads as another)."""
    out: list[str] = []
    while len(out) < n:
        k = int(rng.integers(syllables[0], syllables[1] + 1))
        word = "".join(ONSETS[rng.integers(len(ONSETS))] + VOWELS[rng.integers(len(VOWELS))] for _ in range(k))
        word += CODAS[rng.integers(len(CODAS))]
        word = word.capitalize()
        if 4 <= len(word) <= 10 and all(_distance(word.lower(), w.lower()) > 2 for w in out):
            out.append(word)
    return out


def _distance(a: str, b: str) -> int:
    """Levenshtein distance."""
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


# --------------------------------------------------------------------------- geometry

def _coastline(rng: np.random.Generator) -> Polygon:
    """A closed curve in km around (0, 0): an ellipse with bays and capes from a few seeded harmonics."""
    theta = np.linspace(0, 2 * np.pi, 360, endpoint=False)
    wobble = np.zeros_like(theta)
    for k in range(2, 40):                                  # broad bays and capes, then a ragged shore
        wobble += rng.uniform(0.02, 0.09) / (k - 1) ** 0.85 * np.cos(k * theta + rng.uniform(0, 2 * np.pi))
    a, b = AXES_KM
    r = a * b / np.sqrt((b * np.cos(theta)) ** 2 + (a * np.sin(theta)) ** 2) * (1 + wobble)
    return Polygon(np.column_stack([r * np.cos(theta), r * np.sin(theta)]))


def _cells(points: np.ndarray, clip: Polygon) -> list[Polygon]:
    """The Voronoi cell of each point, clipped to `clip`, in the points' order."""
    regions = shapely.voronoi_polygons(MultiPoint(points), extend_to=clip.buffer(1000))
    by_point = [None] * len(points)
    for cell in shapely.get_parts(regions):
        for i, p in enumerate(points):
            if by_point[i] is None and cell.contains(Point(p)):
                by_point[i] = cell.intersection(clip)
                break
    return by_point


def _inside(rng: np.random.Generator, poly: Polygon, n: int) -> np.ndarray:
    """n points drawn uniformly inside poly (rejection from its bounding box)."""
    x0, y0, x1, y1 = poly.bounds
    pts: list[tuple[float, float]] = []
    while len(pts) < n:
        cand = rng.uniform((x0, y0), (x1, y1), size=(4 * n, 2))
        hit = shapely.contains_xy(poly, cand[:, 0], cand[:, 1])
        pts.extend(map(tuple, cand[hit][: n - len(pts)]))
    return np.array(pts)


def _lloyd(points: np.ndarray, clip: Polygon, rounds: int = 6) -> np.ndarray:
    """Lloyd's relaxation within clip: each point moved to its cell's centroid, `rounds` times."""
    for _ in range(rounds):
        points = np.array([[c.centroid.x, c.centroid.y] for c in _cells(points, clip)])
    return points


@dataclass
class Country:
    """The country in km around CENTRE (geometry) and as it is written (names, ids, parents)."""
    coast: Polygon
    province_ids: list[str]
    province_names: list[str]
    province_geoms: list[Polygon]            # km
    district_ids: list[str]
    district_names: list[str]
    district_parent: list[int]               # index into the provinces
    district_geoms: list[Polygon]            # km
    district_seeds: np.ndarray               # km


def make_country(seed: int = SEED) -> Country:
    """The country from the seed: provinces by Voronoi of 4 seeds, 12 relaxed district seeds in each, the
    districts as Voronoi cells of all 48 clipped to the coast, each province the union of its districts."""
    rng = np.random.default_rng(seed)
    coast = _coastline(rng)
    a, b = AXES_KM
    angles = np.pi / 4 + np.arange(N_PROVINCES) * np.pi / 2 + rng.uniform(-0.3, 0.3, N_PROVINCES)
    pseeds = np.column_stack([0.5 * a * np.cos(angles), 0.5 * b * np.sin(angles)])
    pcells = _cells(pseeds, coast)
    seeds, parent = [], []
    for i, cell in enumerate(pcells):
        seeds.append(_lloyd(_inside(rng, cell, N_PER_PROVINCE), cell))
        parent += [i] * N_PER_PROVINCE
    seeds = np.vstack(seeds)
    dgeoms = _cells(seeds, coast)
    pgeoms = [shapely.union_all([g for g, p in zip(dgeoms, parent, strict=True) if p == i])
              for i in range(N_PROVINCES)]
    names = _names(rng, N_PROVINCES + N_PROVINCES * N_PER_PROVINCE, (2, 3))
    pids = [f"{ISO3}{i + 1}" for i in range(N_PROVINCES)]
    dids, count = [], [0] * N_PROVINCES
    for p in parent:
        count[p] += 1
        dids.append(f"{pids[p]}{count[p]:02d}")
    return Country(coast=coast, province_ids=pids, province_names=names[:N_PROVINCES], province_geoms=pgeoms,
                   district_ids=dids, district_names=names[N_PROVINCES:], district_parent=parent,
                   district_geoms=dgeoms, district_seeds=seeds)


def _ring(coords) -> list[list[float]]:
    xy = _to_degrees(np.asarray(coords))
    return [[float(x), float(y)] for x, y in xy]


def _geojson_polygon(g) -> dict:
    """A km Polygon (or MultiPolygon) as GeoJSON in degrees, exterior counter-clockwise (RFC 7946)."""
    g = orient(g, 1.0) if g.geom_type == "Polygon" else g
    if g.geom_type == "Polygon":
        return {"type": "Polygon", "coordinates": [_ring(g.exterior.coords)] + [_ring(r.coords) for r in g.interiors]}
    return {"type": "MultiPolygon", "coordinates": [_geojson_polygon(p)["coordinates"] for p in g.geoms]}


def _write_geojson(path: Path, features: list[dict]) -> None:
    doc = {"type": "FeatureCollection", "name": path.stem, "features": features}
    path.write_text(json.dumps(doc, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8",
                    newline="\n")                       # LF everywhere: sources.tsv pins these bytes


# --------------------------------------------------------------------------- the data

@dataclass
class Data:
    """Per district (in Country order): the planted values; and the clinics' coordinates."""
    population: np.ndarray
    clinics: np.ndarray
    clinics_per_10k: np.ndarray
    welfare: np.ndarray
    literacy: np.ndarray
    rainfall: np.ndarray
    clinic_lonlat: np.ndarray
    clinic_district: np.ndarray
    health_budget_pp: np.ndarray             # per province


def make_data(c: Country, seed: int = SEED) -> Data:
    """The datasets' values, drawn from their own stream of the seed (PLANTED gives the welfare equation)."""
    rng = np.random.default_rng([seed, 1])
    n = len(c.district_ids)
    centres = np.array([[g.centroid.x, g.centroid.y] for g in c.district_geoms])
    d = np.sqrt(((centres[:, None, :] - centres[None, :, :]) ** 2).sum(-1))
    kernel = np.exp(-((d / PLANTED["smooth_km"]) ** 2))
    smooth = kernel @ rng.normal(size=n)
    smooth = (smooth - smooth.mean()) / smooth.std()
    population = np.round(np.exp(rng.normal(12.5, 0.45, n)), -2).astype(int)
    access = rng.normal(size=n)
    rate = 0.8 * np.exp(0.3 * access)                         # clinics per 10,000, before chance
    clinics = rng.poisson(population / 1e4 * rate)
    per10k = np.round(clinics / population * 1e4, 3)
    province = rng.normal(0, PLANTED["province_sd"], N_PROVINCES)[np.array(c.district_parent)]
    welfare = (PLANTED["intercept"] + PLANTED["clinics_per_10k"] * (per10k - per10k.mean()) + province
               + PLANTED["smooth_sd"] * smooth + rng.normal(0, PLANTED["noise_sd"], n))
    literacy = np.clip(55 + 0.6 * (welfare - welfare.mean()) + rng.normal(0, 6, n), 5, 99)
    rainfall = 600 + 350 * (centres[:, 1] - centres[:, 1].min()) / np.ptp(centres[:, 1]) + rng.normal(0, 60, n)
    lonlat, owner = [], []
    for i, g in enumerate(c.district_geoms):
        inner = g.buffer(-1.0)                              # 1 km in from the border, so no point sits on it
        pts = _inside(rng, inner, int(clinics[i])) if clinics[i] else np.empty((0, 2))
        lonlat.append(_to_degrees(pts) if len(pts) else pts)
        owner += [i] * int(clinics[i])
    # Drawn last, from a stream of its own, so the district values above are as they were before it was added.
    budget = np.round(np.random.default_rng([seed, 3]).normal(40, 8, N_PROVINCES), 1)
    return Data(population=population, clinics=clinics, clinics_per_10k=per10k, welfare=np.round(welfare, 2),
                literacy=np.round(literacy, 1), rainfall=np.round(rainfall).astype(int),
                clinic_lonlat=np.vstack(lonlat), clinic_district=np.array(owner), health_budget_pp=budget)


def _misspell(name: str) -> str:
    """A letter dropped from the middle of the name ("Telisaro" -> "Telsaro")."""
    i = len(name) // 2
    return name[:i] + name[i + 1:]


def _respell(name: str) -> str:
    """The province's name spelt another way: its last vowel doubled, or an "h" added after its first letter."""
    for i in range(len(name) - 1, 0, -1):
        if name[i] in "aeiou":
            return name[:i + 1] + name[i] + name[i + 1:]
    return name[0] + "h" + name[1:]


def _xlsx(path: Path, sheets: dict[str, tuple[list[str], list[list]]]) -> None:
    """One sheet per entry of sheets ({name: (header, rows)}) and an "about" sheet; the zip's dates and the
    document's are fixed, so the same rows give the same bytes."""
    import datetime as dt

    from openpyxl import Workbook
    wb = Workbook()
    wb.remove(wb.active)
    for name, (header, rows) in sheets.items():
        ws = wb.create_sheet(name)
        ws.append(header)
        for r in rows:
            ws.append(r)
    about = wb.create_sheet("about")
    for line in (f"Every name and number in this workbook is {MADE_UP}.",
                 "Generated by `anora demo`; released under CC0 1.0 (no rights reserved)."):
        about.append([line])
    stamp = dt.datetime(2027, 1, 1)
    wb.properties.creator = "anora demo"
    wb.properties.created = wb.properties.modified = stamp
    raw = io.BytesIO()
    wb.save(raw)
    out = io.BytesIO()
    with zipfile.ZipFile(raw) as src, zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as dst:
        for info in src.infolist():
            data = src.read(info.filename)
            if info.filename == "docProps/core.xml":        # openpyxl stamps the save time here
                data = re.sub(rb"<dcterms:modified([^>]*)>[^<]*</dcterms:modified>",
                              rb"<dcterms:modified\1>2027-01-01T00:00:00Z</dcterms:modified>", data)
            dst.writestr(zipfile.ZipInfo(info.filename, date_time=(1980, 1, 1, 0, 0, 0)), data,
                         compress_type=zipfile.ZIP_DEFLATED)
    path.write_bytes(out.getvalue())


def _csv(path: Path, header: list[str], rows: list[list]) -> None:
    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(header)
        w.writerows(rows)


README = f"""# The sample's files ({MADE_UP})

Everything in this folder is {MADE_UP}: the country ({COUNTRY_NAME}, code {ISO3}), its four provinces and
48 districts, their names, their boundaries and every number. No person, place or survey is described. It was
generated by `anora demo` from seed {SEED}, with no network, and is released under CC0 1.0 (no rights
reserved), so the folder may be copied, shared and committed whole.

- `boundaries/provinces.geojson`, `boundaries/districts.geojson`: the boundaries the project's frame is
  built from (the local provider; anora.toml's [local] table names them).
- `data/districts.xlsx`: welfare, clinics per 10,000 people and population, one row per district, keyed by
  the frame's exact names (sheet "districts"); and a health budget per person, one row per province (sheet
  "provinces").
- `data/district_survey.csv`: literacy and rainfall per district. One district's name is misspelt and one
  district's province is spelt differently from the frame: those two keys wait for you to confirm or reject
  them (Data, or `anora data confirm` and `anora data reject`), as every inexact key does in Anora.
- `data/clinics.csv`: one row per clinic with its latitude and longitude.

The welfare values were planted to rise with clinics per 10,000, with a province effect and a part that
varies smoothly over space. An association found here says nothing about any real place.
"""


def write_files(folder: Path, seed: int = SEED) -> dict[str, Path]:
    """Write the boundaries, the three datasets and README.md under folder (made_up/ in the project).
    Returns the paths by role."""
    c = make_country(seed)
    d = make_data(c, seed)
    bdir, ddir = folder / "boundaries", folder / "data"
    bdir.mkdir(parents=True, exist_ok=True)
    ddir.mkdir(parents=True, exist_ok=True)
    note = f"{MADE_UP}; CC0 1.0"
    paths = {"provinces": bdir / "provinces.geojson", "districts": bdir / "districts.geojson",
             "table": ddir / "districts.xlsx", "survey": ddir / "district_survey.csv",
             "clinics": ddir / "clinics.csv", "readme": folder / "README.md"}
    _write_geojson(paths["provinces"], [
        {"type": "Feature", "properties": {"province_id": i, "province": n, "note": note},
         "geometry": _geojson_polygon(g)}
        for i, n, g in zip(c.province_ids, c.province_names, c.province_geoms, strict=True)])
    _write_geojson(paths["districts"], [
        {"type": "Feature", "properties": {"district_id": i, "district": n, "province_id": c.province_ids[p],
                                           "note": note},
         "geometry": _geojson_polygon(g)}
        for i, n, p, g in zip(c.district_ids, c.district_names, c.district_parent, c.district_geoms, strict=True)])
    prov = [c.province_names[p] for p in c.district_parent]
    _xlsx(paths["table"], {
        "districts": (["district", "province", "welfare", "clinics_per_10k", "population"],
                      [[n, pv, float(w), float(k), int(pop)] for n, pv, w, k, pop in
                       zip(c.district_names, prov, d.welfare, d.clinics_per_10k, d.population, strict=True)]),
        "provinces": (["province", "health_budget_pp"],
                      [[n, float(b)] for n, b in zip(c.province_names, d.health_budget_pp, strict=True)])})
    rng = np.random.default_rng([seed, 2])
    order = rng.permutation(len(c.district_ids))         # the survey lists districts in its own order
    wrong_name, wrong_parent = (int(i) for i in rng.choice(len(c.district_ids), 2, replace=False))
    rows = []
    for i in order:
        name = _misspell(c.district_names[i]) if i == wrong_name else c.district_names[i]
        parent = _respell(prov[i]) if i == wrong_parent else prov[i]
        rows.append([name, parent, float(d.literacy[i]), int(d.rainfall[i])])
    _csv(paths["survey"], ["district", "province", "literacy_pct", "rainfall_mm"], rows)
    _csv(paths["clinics"], ["clinic_id", "lat", "lon"],
         [[f"C{j + 1:04d}", round(float(lat), 6), round(float(lon), 6)]
          for j, (lon, lat) in enumerate(d.clinic_lonlat)])
    paths["readme"].write_text(README, encoding="utf-8", newline="\n")
    return paths


# --------------------------------------------------------------------------- the forking-paths lab's null

LAB_OUTCOME = "civic_index"
LAB_FILE = "lab_civic.csv"
# The lab's made-up candidate regressors (Rauf, 27 December 2026): name, label, unit, mean, sd, decimals, lowest,
# highest. Each is mean + sd * a standard normal from its own stream ([seed, LAB_STREAM, k]), rounded, the range a
# guard that 4 sd never reach. Named as a district's characteristics, none implying anything about civic_index.
LAB_STREAM = 5
LAB_CANDIDATES = (
    ("market_days", "Market days a month", "days a month", 8.0, 2.0, 0, 0, 31),
    ("road_km_per_100km2", "Road length per 100 km²", "km per 100 km²", 22.0, 5.0, 1, 0, 100),
    ("under_15_pct", "Population under 15", "percent of people", 38.0, 4.0, 1, 0, 100),
    ("radio_pct", "Households with a radio", "percent of households", 55.0, 9.0, 1, 0, 100),
    ("mobile_phone_pct", "Adults with a mobile phone", "percent of adults", 62.0, 8.0, 1, 0, 100),
    ("town_pct", "Population living in towns", "percent of people", 24.0, 5.0, 1, 0, 100),
    ("teachers_per_1k", "Primary teachers per 1,000 children", "teachers per 1,000 children", 21.0, 4.0, 1, 0, 100),
    ("farm_size_ha", "Mean farm size", "hectares", 2.4, 0.5, 2, 0, 20),
    ("cattle_per_hh", "Cattle per household", "head", 3.1, 0.7, 2, 0, 20),
    ("bank_branches_10k", "Bank branches per 10,000 people", "branches per 10,000 people", 1.6, 0.35, 2, 0, 10),
    ("piped_water_pct", "Households with piped water", "percent of households", 41.0, 9.0, 1, 0, 100),
    ("aid_projects", "Aid projects under way", "projects", 12.0, 2.5, 0, 0, 100),
    ("female_head_pct", "Female-headed households", "percent of households", 27.0, 5.0, 1, 0, 100),
    ("household_size", "Mean household size", "people", 5.2, 0.6, 2, 1, 15),
    ("secondary_school_pct", "Adults with secondary schooling", "percent of adults", 33.0, 7.0, 1, 0, 100),
    ("born_elsewhere_pct", "Residents born in another district", "percent of residents", 18.0, 4.0, 1, 0, 100),
    ("post_offices_10k", "Post offices per 10,000 people", "post offices per 10,000 people", 0.9, 0.2, 2, 0, 10),
    ("electricity_pct", "Households with electricity", "percent of households", 48.0, 10.0, 1, 0, 100),
    ("festival_days", "Public festival days a year", "days a year", 14.0, 3.0, 0, 0, 365),
    ("newspaper_pct", "Adults who read a weekly newspaper", "percent of adults", 21.0, 5.0, 1, 0, 100),
)
LAB_NAMES = tuple(c[0] for c in LAB_CANDIDATES)
LAB_README = f"""
## The forking-paths lab

`data/{LAB_FILE}` (written by `anora course lab` only, not by `anora demo`): a civic participation index per
district, keyed as `districts.xlsx` is, drawn by the sample's generator (seed {SEED}), and beside it
{len(LAB_CANDIDATES)} other district characteristics, each in the codebook with its unit. It is {MADE_UP}.
"""
# How it was drawn (a planted null) is the lecturer's to tell, after the lab: this paragraph travels to the students'
# project (anora.course.pack), so it does not say; docs/TEACHING.md section 6 does.


def make_lab(c: Country, seed: int = SEED) -> np.ndarray:
    """The forking-paths lab's planted null (PLAN_1_0 0.4 FORKING-LAB): civic_index per district (in Country order),
    drawn from a stream of its own ([seed, 4]), so the sample's other values are as they were and none of them is
    associated with it except by chance."""
    rng = np.random.default_rng([seed, 4])
    return np.round(50 + 10 * rng.normal(size=len(c.district_ids)), 2)


def make_lab_candidates(c: Country, seed: int = SEED) -> dict[str, np.ndarray]:
    """The lab's candidate regressors per district (in Country order), {name: values} in LAB_CANDIDATES's order.
    Each column is drawn from a stream of its own, [seed, LAB_STREAM, k], and never reads civic_index or another
    column, so each is independent of the outcome and of the others by construction; no seed is chosen for a hit."""
    out = {}
    for k, (name, _label, _unit, mean, sd, dec, lo, hi) in enumerate(LAB_CANDIDATES):
        z = np.random.default_rng([seed, LAB_STREAM, k]).normal(size=len(c.district_ids))
        out[name] = np.round(np.clip(mean + sd * z, lo, hi), dec)
    return out


def write_lab_file(folder: Path, seed: int = SEED) -> Path:
    """Write data/lab_civic.csv under folder (made_up/ in the project) and add the lab's paragraph to its README.md;
    returns the file's path."""
    c = make_country(seed)
    v = make_lab(c, seed)
    xs = make_lab_candidates(c, seed)
    dec = {name: d for name, _l, _u, _m, _s, d, _lo, _hi in LAB_CANDIDATES}
    prov = [c.province_names[p] for p in c.district_parent]
    path = folder / "data" / LAB_FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    _csv(path, ["district", "province", LAB_OUTCOME, *xs],
         [[n, pv, float(x), *(float(xs[k][i]) if dec[k] else int(xs[k][i]) for k in xs)]
          for i, (n, pv, x) in enumerate(zip(c.district_names, prov, v, strict=True))])
    readme = folder / "README.md"
    text = readme.read_text(encoding="utf-8") if readme.is_file() else ""
    if LAB_README not in text:
        readme.write_text(text + LAB_README, encoding="utf-8", newline="\n")
    return path


# The codebook of each dataset's columns: label, unit, direction; every one carries MADE_UP as its caveat.
CODEBOOK = {
    "welfare": {"label": f"Welfare index ({MADE_UP})", "unit": "index points", "direction": "higher is better"},
    "clinics_per_10k": {"label": f"Clinics per 10,000 people ({MADE_UP})", "unit": "clinics per 10,000 people",
                        "rate": True},
    "population": {"label": f"Population ({MADE_UP})", "unit": "people", "count": True, "population": True},
    "literacy_pct": {"label": f"Literacy ({MADE_UP})", "unit": "percent of adults", "direction": "higher is better",
                     "rate": True},
    "rainfall_mm": {"label": f"Rainfall ({MADE_UP})", "unit": "mm a year"},
    "n_clinics": {"label": f"Clinics (count, {MADE_UP})", "unit": "clinics"},
    "health_budget_pp": {"label": f"Health budget per person ({MADE_UP})", "unit": "currency units a year",
                         "rate": True},
    LAB_OUTCOME: {"label": f"Civic participation index ({MADE_UP})", "unit": "index points"},
    **{name: {"label": f"{label} ({MADE_UP})", "unit": unit,       # a percent or a "per" unit is a rate or share
              **({"rate": True} if unit.startswith("percent") or " per " in unit else {})}
       for name, label, unit, *_ in LAB_CANDIDATES},
}


def codebook(name: str) -> dict:
    """The column's codebook fields as the import takes them, with the caveat."""
    return {"name": name, **CODEBOOK[name], "caveat": MADE_UP}
