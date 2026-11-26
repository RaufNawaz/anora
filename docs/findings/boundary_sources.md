# Boundary sources: what GADM 4.1 and OCHA COD-AB contain for India and Pakistan

*Measured 26 November 2026 for task P1 (`docs/BUILD_GUIDE_PHASE_1.md`). Every number below was
read from the files or the publishers' pages by the command or script named beside it; the scripts
are reproduced in full in the appendix. Downloads were kept in `build/cache/` (gitignored), never
in tracked folders. Where something could not be determined, the text says "not determined" and
why.*

## 1. The files

| File | URL | Bytes | SHA-256 |
|---|---|---|---|
| `gadm41_IND.gpkg` | `https://geodata.ucdavis.edu/gadm/gadm4.1/gpkg/gadm41_IND.gpkg` | 51,994,624 | `da586d57875ca7326498a87aeb37bb1573b7842f24217b00bc459a878dd1f0ca` |
| `gadm41_PAK.gpkg` | `https://geodata.ucdavis.edu/gadm/gadm4.1/gpkg/gadm41_PAK.gpkg` | 7,692,288 | `c30bae7893499f78aad9a48eee9b622add39b664750f1991be46f1dd9b383a4d` |
| `pak_admin_boundaries.gdb.zip` (OCHA, HDX `cod-ab-pak`) | `https://data.humdata.org/dataset/a64d1ff2-7158-48c7-887d-6af69ce21906/resource/fb374327-a40f-435e-b634-92e9518ab345/download/pak_admin_boundaries.gdb.zip` | 13,273,442 | `bd5ca6d478e944979e5c31e0f6a45d643d42f8e312e139e48db68feadd83d232` |

How: downloaded once with `curl -sS -o … <url>` and again by `anora.fetch.download` (through the
providers, in the network tests); `shasum -a 256` of the curl copies equals the `.sha256`
sidecars `download` wrote, for all three files.

The GADM GeoPackages carry no licence or description metadata: `gpkg_contents.description` is
empty for every layer and there is no `gpkg_metadata` table (`sqlite3 gadm41_PAK.gpkg "select
table_name, identifier, description, last_change from gpkg_contents"`; layers last changed
2022-07-18T23:00).

## 2. Layers and columns (confirms and corrects the guide)

Command: `python -I inspect_layers.py <files>` (appendix A).

**GADM 4.1, both countries — the guide's names are confirmed.** Four layers, `ADM_ADM_0` to
`ADM_ADM_3`, MultiPolygon, EPSG:4326.

| Layer | Columns |
|---|---|
| `ADM_ADM_0` | `GID_0, COUNTRY` |
| `ADM_ADM_1` | `GID_1, GID_0, COUNTRY, NAME_1, VARNAME_1, NL_NAME_1, TYPE_1, ENGTYPE_1, CC_1, HASC_1, ISO_1` |
| `ADM_ADM_2` | `GID_2, GID_0, COUNTRY, GID_1, NAME_1, NL_NAME_1, NAME_2, VARNAME_2, NL_NAME_2, TYPE_2, ENGTYPE_2, CC_2, HASC_2` |
| `ADM_ADM_3` | `GID_3, GID_0, COUNTRY, GID_1, NAME_1, NL_NAME_1, GID_2, NAME_2, NL_NAME_2, NAME_3, VARNAME_3, NL_NAME_3, TYPE_3, ENGTYPE_3, CC_3, HASC_3` |

Differences from gadm.org's own metadata page (`https://gadm.org/metadata.html`, read
2026-11-26): the page names the level-0 name `NAME_0`, the file has `COUNTRY`; the page lists
`UID`, `ID_i`, `VALIDFR_i`, `VALIDTO_i`, `REMARKS_i`, which these files do not have. Missing text
is the literal string `"NA"`, not null (for example 2,155 of 2,347 `VARNAME_3` values in India;
the `python -c` command at the end of appendix A). `TYPE_1` in India is truncated (`"Union Territor"`);
`ENGTYPE_1` is not.

**OCHA COD-AB Pakistan — the guide's "`adm<n>` layer" is, in fact, `pak_admin<n>`.** The
geodatabase `pak_admin_boundaries.gdb` holds 14 layers:

| Layer | Rows | Notes |
|---|---|---|
| `pak_admin0`, `pak_admin1`, `pak_admin2`, `pak_admin3` | 1, 7, 160, 577 | MultiPolygon, EPSG:4326 |
| `pak_admin0_em` … `pak_admin3_em` | 1, 7, 160, 577 | same columns (`adm<n>_ref_name` absent at levels 1 and 2) |
| `pak_admincapitals` | 7 | Point |
| `pak_adminlines`, `pak_adminlines_em` | 1,764, 1,835 | MultiLineString |
| `pak_adminpoints` | 745 | Point |

The `_em` suffix is not explained in the `cod-ab-pak` record. The global COD-AB record
(`cod-ab-global`, `package_show`) describes two geometries, "Edge-Matched: Subnational boundaries
are aligned to fit international boundaries … gaps and overlaps are eliminated" and "Original:
… unmodified from their original source"; reading `_em` as edge-matched is an inference from
that. The `ocha` provider reads the original layers unless `OchaProvider(edge_matched=True)`.

Columns of `pak_admin3` (levels above have the same pattern, minus the finer levels):
`adm3_name, adm3_name1, adm3_name2, adm3_name3, adm3_pcode, adm2_name, adm2_name1, adm2_name2,
adm2_name3, adm2_pcode, adm1_name, adm1_name1, adm1_name2, adm1_name3, adm1_pcode, adm0_name,
adm0_name1, adm0_name2, adm0_name3, adm0_pcode, valid_on, valid_to, area_sqkm, version, lang,
lang1, lang2, lang3, adm3_ref_name, center_lat, center_lon`. `adm<n>_name1..3` are empty for
Pakistan (`lang` is `en` in every row, `lang1`, `lang2` null). `version` is `v01` and `valid_on`
2022-09-09 in every row of every admin layer (appendix B).

Mapping used by the providers: GADM `unit_id = GID_<n>`, `name = NAME_<n>` (level 0 `COUNTRY`),
`name_alt = VARNAME_<n>` (`"NA"` → none), `parent_id = GID_<n-1>`. OCHA `unit_id =
adm<n>_pcode`, `name = adm<n>_name`, `name_alt = adm<n>_name1`, `parent_id = adm<n-1>_pcode`.

## 3. Units per level

Commands: `python -I gadm_profile.py build/cache/gadm/gadm41_{IND,PAK}.gpkg` and
`python -I ocha_profile.py …/pak_admin_boundaries.gdb` (appendices C, B); the same counts again
from the providers' own output (`run_providers.py`, appendix G, and the network tests).

| Source | Level 0 | Level 1 | Level 2 | Level 3 |
|---|---|---|---|---|
| GADM India | 6 country rows | 41 state (31 State, 10 Union Territory) | 676 district | 2,347 taluk |
| GADM Pakistan | 2 country rows | 8 province (4 Province, 2 Centrally Administered Area, 1 Territory, 1 Capital Territory) | 32 division | 141 district |
| OCHA Pakistan | 1 | 7 province or territory | 160 district | 577 tehsil |

Level names are what the providers derive: GADM from the most common `ENGTYPE_<n>` (lower-cased,
pluralised by `anora.frame.providers.pluralise`), with the mix recorded in `BoundarySet.notes`;
OCHA from the record's notes ("- Admin 1: 7 Province or Territory", "- Admin 2: 160 District",
"- Admin 3: 577 Tehsil"), which the global COD-AB metadata CSV repeats (`admin_1_name` …
`admin_3_count` for PAK: Province or Territory / District / Tehsil, 7 / 160 / 577).

GADM's level 0 is not one row: India's file has six (`IND`, `Z01`, `Z04`, `Z05`, `Z07`, `Z09`),
Pakistan's two (`PAK`, `Z06`), each row with COUNTRY "India" or "Pakistan". The provider keeps
them as separate level-0 units and says so in the notes (section 5 describes what they hold).

In GADM India, `ENGTYPE_1` is "Union Territory" for Himachal Pradesh (all three of its rows:
`IND.13_1`, `Z04.13_1`, `Z09.13_1`). That is what the file says; the provider does not correct it.
Level 1 names shared by more than one GID: Arunachal Pradesh (2), Himachal Pradesh (3),
Uttarakhand (3).

Unique ids and parents, measured by the same scripts: no duplicate `GID_<n>` or P-code at any
level; no null id, name or parent; every parent present one level up, in all three sources.

## 4. Invalid geometries

Command: the `invalid=` column of `gadm_profile.py` and `ocha_profile.py` (shapely 2.2
`is_valid`), confirmed by the providers' validation, which repairs with `shapely.make_valid` and
reports any repair in `BoundarySet.notes` (it reported "every unit at every level was valid; none
was repaired" for all three).

| Source | Level 0 | Level 1 | Level 2 | Level 3 | Repaired |
|---|---|---|---|---|---|
| GADM India | 0 of 6 | 0 of 41 | 0 of 676 | 0 of 2,347 | 0 |
| GADM Pakistan | 0 of 2 | 0 of 8 | 0 of 32 | 0 of 141 | 0 |
| OCHA Pakistan (original) | 0 of 1 | 0 of 7 | 0 of 160 | 0 of 577 | 0 |
| OCHA Pakistan (`_em`) | 0 of 1 | 0 of 7 | 0 of 160 | 0 of 577 | 0 |

No empty geometries either. All geometries are MultiPolygon.

## 5. Kashmir and other disputed areas: what each file contains

This section describes the files. It takes no position on any boundary.

Commands: `gadm_profile.py` (rows by `GID_0`), `kashmir_overlap.py` (appendix D) and
`level1_and_areas.py` (appendix F). Areas are km² in a Lambert azimuthal equal-area projection
centred at 34°N 74°E.

**GADM, India's file.** Level 0 has six rows, all COUNTRY "India": `IND` 2,978,361 km²; `Z01`
104,242; `Z07` 67,128; `Z09` 1,085; `Z04` 308; `Z05` 258. Under them, at level 1:

- `Z01.14_1` "Jammu and Kashmir" (ENGTYPE State), 104,242 km², with 22 districts (Anantnag,
  Badgam, Bandipore, Baramulla, Doda, Ganderbal, Jammu, Kargil, Kathua, Kishtwar, Kulgam,
  Kupwara, Leh (Ladakh), Poonch, Pulwama, Rajouri, Ramban, Reasi, Samba, Shupiyan, Srinagar,
  Udhampur) and 24 taluks, every one of them named "n.a. (<number>)" (for example "n.a. ( 6)"). There is no level-1 unit called
  Ladakh and no Jammu and Kashmir row under `IND`.
- `Z07.3_1` "Arunachal Pradesh" (14 districts), beside `IND.3_1` Arunachal Pradesh (14,867 km²).
- `Z04.13_1` and `Z09.13_1` "Himachal Pradesh" (parts of Kinnaur and Lahul & Spiti), and
  `Z05.35_1`, `Z09.35_1` "Uttarakhand" (parts of Chamoli, Pithoragarh, Uttarkashi), beside the
  `IND` rows of the same names.

**GADM, Pakistan's file.** Level 0 has two rows, both COUNTRY "Pakistan": `PAK` 792,381 km² and
`Z06` 81,805 km². Under `Z06`: `Z06.1_1` "Azad Kashmir" (13,898 km²) and `Z06.6_1`
"Gilgit-Baltistan" (67,907 km²), both ENGTYPE "Centrally Administered Area"; at level 2 the
divisions "Azad Kashmir" and "Northern Areas"; at level 3, 14 districts: Bagh, Bhimber, Kotli,
Mirpur, Muzaffarabad, Neelum, Poonch, Sudhnati (Azad Kashmir) and Chilas, Gilgit, Gilgit
(Tribal Territory), Kargil, Kupwara (Gilgit Wazarat), Ladakh (Leh) (Gilgit-Baltistan). The names
Kargil, Poonch and Ladakh/Leh occur in both GADM files for different polygons. Pakistan's file
also has "Federally Administered Tribal Areas" (`PAK.3_1`, ENGTYPE Territory, 25,036 km²) as a
level-1 unit.

**What GADM's Z codes mean: not determined.** gadm.org's metadata, data, licence, about and
formats pages (read 2026-11-26) do not explain them; the GID_0 note on the metadata page says
only that the GID "starts with the three letter ISO 3166-1 alpha-3 country code".

**Do the two GADM files overlap?** Measured overlap of the union of India's file with the union
of Pakistan's file: 0 km² (rounded to whole km²), and no pair of level-0 rows overlaps by 1 km²
or more. No GADM India district overlaps GADM Pakistan by 1 km² or more, and no GADM Pakistan
district overlaps GADM India by 1 km² or more.

**OCHA Pakistan.** Azad Kashmir (`PK1`, 11,422 km², 10 districts, 32 tehsils) and Gilgit
Baltistan (`PK3`, 69,760 km², 14 districts, 24 tehsils) are ordinary admin-1 units with P-codes
like the other five; no attribute marks them differently. The HDX record has `caveats` null and
the word "disput" appears nowhere in it (`grep -c disput package_show_cod-ab-pak.json` → 0).
Overlap of OCHA Pakistan with GADM India: 378 km² in all, of which 274 km² against OCHA Punjab
and 102 km² against OCHA Sindh along the shared border, and 2 km² between GADM `Z01` and OCHA
Gilgit Baltistan (the GADM district Leh (Ladakh) against the OCHA district Ghanche). No GADM
India district loses more than 77 km² (Tarn Taran) to OCHA Pakistan.

**OCHA against GADM for Pakistan's outline**: OCHA admin0 876,134 km²; GADM `PAK` + `Z06`
874,186 km²; OCHA minus GADM 3,463 km², GADM minus OCHA 1,515 km².

**Not determined:** how either source draws areas also claimed with China (no GADM or OCHA file
for China was downloaded); whether OCHA India exists under another name (section 7).

## 6. Licences, sources and dates

**GADM.** Quoted exactly from `https://gadm.org/license.html`, read 2026-11-26 at 23:35 UTC (the
page's `Last-Modified` header: Thu, 22 Oct 2026 00:42:17 GMT), command
`curl -sSL -D license.headers -o gadm_license.html https://gadm.org/license.html`, text extracted
by stripping tags:

> The data are freely available for academic use and other non-commercial use. Redistribution or
> commercial use is not allowed without prior permission.
> Using the data to create maps for publishing of academic research articles is allowed.
> Thus you can use the maps you made with GADM data for figures in articles published by PLoS,
> Springer Nature, Elsevier, MDPI, etc.
> You are allowed (but not required) to publish these articles (and the maps they contain) under
> an open license such as CC-BY as is the case with PLoS journals and may be the case with other
> open access articles.
> Data for the following countries is covered by a different license.
> Austria:
> Creative Commons Attribution-ShareAlike 2.0
> (source: Government of Austria).

`https://gadm.org/data.html` (same date) words it with commas: "The data are freely available
for academic use and other non-commercial use. Redistribution, or commercial use, is not allowed
without prior permission." It also says: "The current version is 4.1. It delimits 400,276
administrative areas. Version 5 will be released in January 2027." The provider records the
first two sentences of the licence page as `BoundarySet.licence` and sets
`redistributable=False`.

**OCHA COD-AB Pakistan**, from `https://data.humdata.org/api/3/action/package_show?id=cod-ab-pak`
(read 2026-11-26):

| Field | Value |
|---|---|
| title | Pakistan - Subnational Administrative Boundaries |
| license_id / license_title | `cc-by-igo` / Creative Commons Attribution for Intergovernmental Organisations (CC BY-IGO) |
| license_url | `http://creativecommons.org/licenses/by/3.0/igo/legalcode` |
| dataset_source | World Food Programme SDI |
| organization | OCHA Field Information Services Section (FISS) (`ocha-fiss`) |
| methodology_other | Dataset: Obtained from the World Food Programme |
| dataset_date | `[2022-09-09T00:00:00 TO 2024-09-27T23:59:59]` |
| last_modified | 2026-08-14T07:22:37.185366 (the provider's `version`: 2026-08-14) |
| metadata_modified | 2026-11-23T09:38:42.285361 |
| metadata_created | 2017-11-23T08:21:10.594205 |
| data_update_frequency | 365 |
| caveats | null |
| resources | `pak_admin_boundaries.gdb.zip` (Geodatabase, 13,273,442 bytes), `.shp.zip` (SHP, 25,496,398), `.geojson.zip` (GeoJSON, 29,097,223), `.xlsx` (XLSX, 222,186), all last modified 2026-08-14 |

The record's notes list the dates: "27 September 2024: dataset reviewed for accuracy and
completeness; 09 September 2022: valid for use by the humanitarian community; 02 September 2022:
last edit to the dataset before publishing; 02 September 2022: boundaries created by the source",
and call it "dataset version 01". The provider treats CC BY-IGO as redistributable (it allows
sharing with attribution); any licence outside a short list of CC BY / open-data licences is
treated as not redistributable, with a note.

## 7. OCHA for India

- `package_show?id=cod-ab-ind` → `{"success": false, "error": {"__type": "Not Found Error",
  "message": "Not found"}}`.
- `package_search?fq=groups:ind AND cod_level:cod-ab` → 0 results.
- The global COD-AB metadata table (`global_admin_boundaries_metadata_latest.csv` from the
  `cod-ab-global` record, SHA-256 `164a9f2449eed9b318cdfe12ddf814d531c2908c0df2de93ba8abfbba4dc9821`)
  has 114 rows, 114 distinct ISO3 codes, and no `IND`.

So HDX has no COD-AB for India by any of these three routes, and `choose_provider("IND")` picks
GADM (network test). `package_search?fq=groups:ind&q=administrative boundaries` lists other
publishers' India boundaries (geoBoundaries, Kontur, Who's On First), which are not COD-AB.

## 8. OCHA Pakistan against the Shrines atlas (7 provinces / 160 districts / 577 tehsils)

Command: `python -I ocha_vs_atlas.py …/pak_admin_boundaries.gdb tests/parity/pakistan/golden/tables`
(appendix E), comparing OCHA's P-codes and English names with the ids and names in the atlas
goldens.

| Level | Atlas | OCHA (2026-08-14 release) | Codes in both | Only one side | Same code, different name |
|---|---|---|---|---|---|
| province / admin 1 | 7 | 7 | 7 | 0 | 0 |
| district / admin 2 | 160 | 160 | 160 | 0 | 0 |
| tehsil / admin 3 | 577 | 577 | 577 | 0 | 0 |

The counts, P-codes and names are identical. **Geometry was not compared** here: whether OCHA's
current polygons equal the `pkmapr` 1.4.0 polygons the atlas used is not determined by this task
(spec 4.4, point 2 gives that comparison to the parity project).

GADM Pakistan is a different set: 8 / 32 / 141 at levels 1 / 2 / 3, with a division level OCHA
does not have and Federally Administered Tribal Areas as its own level-1 unit.

## 9. A finding about HDX's firewall

During the network test runs, after several earlier requests that had succeeded, `data.humdata.org` answered the CKAN API with HTTP 202, an
empty body and the header `x-amzn-waf-action: challenge` when the request carried the
User-Agent `anora (boundary fetch)`; the same request with requests' default User-Agent, and with
curl, got HTTP 200 and the JSON (measured with `requests.get(…, headers={'User-Agent': ua})` for
both agents in one script). `anora.fetch` now sends the default User-Agent and turns any
`x-amzn-waf-action` answer into a `FetchError` naming the host, rather than a JSON decode error.

## 10. The test runs

From `/Users/rauf/code/anora`:

- `.venv/bin/python -m pytest tests/unit/test_fetch.py tests/unit/test_providers.py -q -rs` →
  exit 0, 90 passed, 4 skipped (the four network tests, "runs only when ANORA_NETWORK=1 is set").
- `ANORA_NETWORK=1 ANORA_CACHE_DIR=/Users/rauf/code/anora/build/cache/providers .venv/bin/python
  -m pytest tests/unit/test_fetch.py tests/unit/test_providers.py -q -rs -p no:cacheprovider`,
  first run into an empty cache (real downloads) → exit 0, 94 passed in 19.65 s; second run
  (cache reused) → exit 0, 94 passed in 4.39 s.

---

## Appendix: the scripts

Run with the repository's virtual environment, from a folder outside the downloads (the scripts
take the file paths as arguments). Paths below are under `build/cache/`.

### A. `inspect_layers.py`

```python
"""List layers, columns, row counts, CRS of a vector file. Usage: python -I inspect_layers.py <path>..."""
import sys

import pyogrio

for path in sys.argv[1:]:
    print("==", path)
    for name, gtype in pyogrio.list_layers(path):
        info = pyogrio.read_info(path, layer=name)
        print(f"layer={name!r} geom={gtype} n={info['features']} crs={info['crs']}")
        print("   fields:", list(info["fields"]))
```

The `"NA"` counts in section 2 came from:

```bash
.venv/bin/python -I -c "
import pyogrio
for lv in (1,2,3):
  for f in ('PAK','IND'):
    df=pyogrio.read_dataframe(f'build/cache/gadm/gadm41_{f}.gpkg', layer=f'ADM_ADM_{lv}', read_geometry=False)
    print(f, lv, int((df[f'VARNAME_{lv}']=='NA').sum()), int(df[f'VARNAME_{lv}'].isna().sum()), len(df))"
```

### B. `ocha_profile.py`

```python
"""Profile the OCHA COD-AB Pakistan geodatabase. Usage: python -I ocha_profile.py <gdb>"""
import sys
from collections import Counter

import geopandas as gpd
from shapely.validation import explain_validity

path = sys.argv[1]
for suffix in ("", "_em"):
    print(f"==== layers pak_admin<n>{suffix}")
    prev = None
    for n in range(4):
        df = gpd.read_file(path, layer=f"pak_admin{n}{suffix}")
        pc = f"adm{n}_pcode"
        bad = df[~df.geometry.is_valid]
        print(f"pak_admin{n}{suffix}: rows={len(df)} invalid={len(bad)} empty={int(df.geometry.is_empty.sum())} "
              f"dup_pcode={int(df[pc].duplicated().sum())} null_pcode={int(df[pc].isna().sum())} "
              f"null_name={int(df[f'adm{n}_name'].isna().sum())} crs={df.crs.to_string()}")
        print("   geom types:", dict(Counter(df.geom_type)))
        for _, r in bad.iterrows():
            print(f"   invalid: {r[pc]} {r[f'adm{n}_name']}: {explain_validity(r.geometry)}")
        print("   version:", dict(Counter(df["version"])), "valid_on:", dict(Counter(map(str, df["valid_on"]))))
        if n >= 1:
            missing = set(df[f"adm{n-1}_pcode"]) - set(prev[f"adm{n-1}_pcode"])
            print("   parents missing one level up:", sorted(missing))
        if n == 1:
            print(df[["adm1_pcode", "adm1_name", "adm1_name1", "adm1_name2", "adm1_ref_name"
                      ] if "adm1_ref_name" in df else ["adm1_pcode", "adm1_name"]].to_string(index=False))
            print("   langs:", dict(Counter(df["lang"])), dict(Counter(df["lang1"])), dict(Counter(df["lang2"])))
        if n == 2:
            print("   districts per province:", dict(Counter(df["adm1_name"])))
        if n == 3:
            print("   tehsils per province:", dict(Counter(df["adm1_name"])))
        prev = df
```

### C. `gadm_profile.py`

```python
"""Profile a GADM 4.1 GeoPackage: level-0 rows, GID_0 values, ENGTYPE mix, validity, non-ISO GIDs.

Usage: python -I gadm_profile.py <gpkg>
"""
import sys
from collections import Counter

import geopandas as gpd
import pyogrio

path = sys.argv[1]
print("==", path)
for layer, _ in pyogrio.list_layers(path):
    n = int(layer.rsplit("_", 1)[1])
    df = gpd.read_file(path, layer=layer)
    invalid = int((~df.geometry.is_valid).sum())
    empty = int(df.geometry.is_empty.sum())
    gid = f"GID_{n}"
    dup = int(df[gid].duplicated().sum())
    print(f"{layer}: rows={len(df)} invalid={invalid} empty={empty} dup_{gid}={dup}")
    print("   GID_0 counts:", dict(Counter(df["GID_0"])))
    if n == 0:
        print("   rows:", df[["GID_0", "COUNTRY"]].to_dict("records"))
    else:
        print(f"   ENGTYPE_{n}:", dict(Counter(df[f"ENGTYPE_{n}"])))
        print(f"   TYPE_{n}:", dict(Counter(df[f"TYPE_{n}"])))
        parent = f"GID_{n-1}"
        par = gpd.read_file(path, layer=f"ADM_ADM_{n-1}", columns=[f"GID_{n-1}"], read_geometry=False)
        missing = set(df[parent]) - set(par[parent])
        print(f"   parents missing one level up: {sorted(missing)}")
        nulls = {c: int(df[c].isna().sum()) for c in (gid, f"NAME_{n}", parent)}
        print("   nulls:", nulls)
    if n >= 1:
        odd = df[df["GID_0"] != df["GID_0"].mode()[0]]
        if len(odd):
            cols = [c for c in ["GID_0", "COUNTRY", "GID_1", "NAME_1", f"GID_{n}", f"NAME_{n}", f"ENGTYPE_{n}"] if c in df]
            print("   rows whose GID_0 is not the commonest:")
            print(odd[cols].to_string(index=False))
```

### D. `kashmir_overlap.py`

```python
"""Measure where GADM India, GADM Pakistan and OCHA Pakistan claim the same ground.

Usage: python -I kashmir_overlap.py <gadm41_IND.gpkg> <gadm41_PAK.gpkg> <pak_admin_boundaries.gdb>
Areas in km² in a Lambert azimuthal equal-area projection centred at 34N 74E (equal-area, so the
centre only affects shape, not area).
"""
import sys

import geopandas as gpd

ind_path, pak_path, ocha_path = sys.argv[1:4]
EA = "+proj=laea +lat_0=34 +lon_0=74 +datum=WGS84 +units=m +no_defs"
MIN_KM2 = 1.0


def load(path, layer):
    return gpd.read_file(path, layer=layer).to_crs(EA)


ind0 = load(ind_path, "ADM_ADM_0")
pak0 = load(pak_path, "ADM_ADM_0")
ocha0 = load(ocha_path, "pak_admin0")
ind2 = load(ind_path, "ADM_ADM_2")
pak3 = load(pak_path, "ADM_ADM_3")
ocha1 = load(ocha_path, "pak_admin1")
ocha2 = load(ocha_path, "pak_admin2")

print("Level-0 areas (km2):")
for label, df in (("GADM IND", ind0), ("GADM PAK", pak0)):
    for _, r in df.iterrows():
        print(f"  {label} {r.GID_0}: {r.geometry.area / 1e6:,.0f}")
print(f"  OCHA PAK admin0: {ocha0.geometry.iloc[0].area / 1e6:,.0f}")

ind_u = ind0.union_all()
pak_u = pak0.union_all()
ocha_u = ocha0.union_all()
print(f"GADM IND (all GID_0) ∩ GADM PAK (all GID_0): {ind_u.intersection(pak_u).area / 1e6:,.0f} km2")
print(f"GADM IND (all GID_0) ∩ OCHA PAK admin0: {ind_u.intersection(ocha_u).area / 1e6:,.0f} km2")
print(f"OCHA PAK admin0 minus GADM PAK: {ocha_u.difference(pak_u).area / 1e6:,.0f} km2;"
      f" GADM PAK minus OCHA PAK: {pak_u.difference(ocha_u).area / 1e6:,.0f} km2")

print("GADM IND level-0 rows x GADM PAK level-0 rows, overlap km2 (>= 1):")
for _, a in ind0.iterrows():
    for _, b in pak0.iterrows():
        x = a.geometry.intersection(b.geometry).area / 1e6
        if x >= MIN_KM2:
            print(f"  IND {a.GID_0} x PAK {b.GID_0}: {x:,.0f}")

print("GADM IND level-0 rows x OCHA PAK admin1, overlap km2 (>= 1):")
for _, a in ind0.iterrows():
    for _, b in ocha1.iterrows():
        x = a.geometry.intersection(b.geometry).area / 1e6
        if x >= MIN_KM2:
            print(f"  IND {a.GID_0} x OCHA {b.adm1_pcode} {b.adm1_name}: {x:,.0f}")

print("GADM IND districts overlapping GADM PAK (>= 1 km2):")
for _, a in ind2.iterrows():
    x = a.geometry.intersection(pak_u).area / 1e6
    if x >= MIN_KM2:
        print(f"  {a.GID_2} {a.NAME_1} / {a.NAME_2}: {x:,.0f} of {a.geometry.area / 1e6:,.0f}")

print("GADM IND districts overlapping OCHA PAK (>= 1 km2):")
for _, a in ind2.iterrows():
    x = a.geometry.intersection(ocha_u).area / 1e6
    if x >= MIN_KM2:
        print(f"  {a.GID_2} {a.NAME_1} / {a.NAME_2}: {x:,.0f} of {a.geometry.area / 1e6:,.0f}")

print("GADM PAK level-3 units overlapping GADM IND (>= 1 km2):")
for _, a in pak3.iterrows():
    x = a.geometry.intersection(ind_u).area / 1e6
    if x >= MIN_KM2:
        print(f"  {a.GID_3} {a.NAME_1} / {a.NAME_3}: {x:,.0f} of {a.geometry.area / 1e6:,.0f}")

print("OCHA PAK districts overlapping GADM IND (>= 1 km2):")
for _, a in ocha2.iterrows():
    x = a.geometry.intersection(ind_u).area / 1e6
    if x >= MIN_KM2:
        print(f"  {a.adm2_pcode} {a.adm1_name} / {a.adm2_name}: {x:,.0f} of {a.geometry.area / 1e6:,.0f}")
```

### E. `ocha_vs_atlas.py`

```python
"""Compare OCHA COD-AB Pakistan P-codes and names with the Shrines atlas goldens.

Usage: python -I ocha_vs_atlas.py <pak_admin_boundaries.gdb> <tests/parity/pakistan/golden/tables>
"""
import gzip
import json
import sys
from pathlib import Path

import pyogrio

gdb, tables = sys.argv[1], Path(sys.argv[2])
for n, unit in ((1, "province"), (2, "district"), (3, "tehsil")):
    with gzip.open(tables / f"{unit}.json.gz", "rt", encoding="utf-8") as f:
        g = json.load(f)
    atlas = dict(zip(g["ids"], g["names"]))
    df = pyogrio.read_dataframe(gdb, layer=f"pak_admin{n}", read_geometry=False)
    ocha = dict(zip(df[f"adm{n}_pcode"], df[f"adm{n}_name"]))
    only_o = sorted(set(ocha) - set(atlas))
    only_a = sorted(set(atlas) - set(ocha))
    renamed = sorted((k, atlas[k], ocha[k]) for k in set(ocha) & set(atlas) if atlas[k] != ocha[k])
    print(f"{unit}: atlas={len(atlas)} ocha={len(ocha)} shared_codes={len(set(ocha) & set(atlas))} "
          f"only_ocha={only_o} only_atlas={only_a} same_code_different_name={len(renamed)}")
    for r in renamed:
        print("   ", r)
```

### F. `level1_and_areas.py`

```python
"""Level-1 names, types and areas (km², equal-area) in GADM IND, GADM PAK and OCHA PAK.

Usage: python -I level1_and_areas.py <gadm41_IND.gpkg> <gadm41_PAK.gpkg> <pak_admin_boundaries.gdb>
"""
import sys

import geopandas as gpd

EA = "+proj=laea +lat_0=34 +lon_0=74 +datum=WGS84 +units=m +no_defs"
ind, pak, ocha = sys.argv[1:4]
for label, path in (("GADM IND", ind), ("GADM PAK", pak)):
    df = gpd.read_file(path, layer="ADM_ADM_1").to_crs(EA)
    print(f"== {label} level 1 ({len(df)})")
    for _, r in df.sort_values("GID_1").iterrows():
        print(f"  {r.GID_1:10} {r.NAME_1:28} {r.ENGTYPE_1:28} {r.geometry.area / 1e6:>12,.0f} km2")
df = gpd.read_file(ocha, layer="pak_admin1").to_crs(EA)
print(f"== OCHA PAK level 1 ({len(df)})")
for _, r in df.iterrows():
    print(f"  {r.adm1_pcode:5} {r.adm1_name:22} {r.geometry.area / 1e6:>12,.0f} km2 (area_sqkm attribute {r.area_sqkm:,.0f})")
```

### G. `run_providers.py`

```python
"""Run the providers on the cached real files and print levels, counts and notes.

Usage: python run_providers.py <cache_dir>   (cache_dir holds gadm/gadm41_*.gpkg and ocha/...)
"""
import json
import sys
import time
from pathlib import Path

from anora.frame.providers.gadm import GadmProvider
from anora.frame.providers.ocha import OchaProvider

cache = Path(sys.argv[1])


def show(bs, secs):
    print(f"== {bs.provider} {bs.country} {bs.country_name} version={bs.version} "
          f"redistributable={bs.redistributable} ({secs:.1f}s)")
    print("   licence:", bs.licence)
    for lv in bs.levels:
        print(f"   level {lv.level} {lv.name}/{lv.name_plural}: {len(lv.units)} units; "
              f"columns={list(lv.units.columns)}; crs={lv.units.crs.to_epsg()}")
    for s in bs.sources:
        print(f"   source {s.key} {s.url} sha256={s.sha256} fetched={s.fetched}")
    for n in bs.notes:
        print("   note:", n)


for iso in ("PAK", "IND"):
    t = time.time()
    bs = GadmProvider().fetch(iso, cache)
    show(bs, time.time() - t)

rec = json.loads((cache / "ocha" / "package_show_cod-ab-pak.json").read_text(encoding="utf-8"))["result"]
t = time.time()
bs = OchaProvider().read(cache / "ocha" / "gdb" / "pak_admin_boundaries.gdb", "PAK", rec)
show(bs, time.time() - t)
```
