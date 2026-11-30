# Real frames: India (GADM) and Pakistan (OCHA, GADM), built with the `anora` command

*Measured 26–29 November 2026 for task P3 (`docs/BUILD_GUIDE_PHASE_1.md`). Every number below comes
from a completed run of the command or script named beside it; the scripts are in the appendix.
Projects were built in `projects/` (gitignored: `git check-ignore -v projects/ind-gadm/anora.toml`
→ `.gitignore:17:projects/`), never in tracked folders. Nothing under `build/` or `projects/` is
committed.*

## 0. How the runs were made

- Machine: Apple Silicon MacBook, 10 cores, 16 GB; Python 3.12, geopandas 1.2.0, shapely 2.2.0,
  h3 4.5.1, pyogrio 0.13.0, pandas 3.1.1.
- Downloads came from the providers' cache (`build/cache/providers`, filled by task P1) through
  `ANORA_CACHE_DIR`, which the CLI copies into each project's `build/sources/`. The SHA-256 of
  every file equals the one in `docs/findings/boundary_sources.md` §1.
- Each command was run as `/usr/bin/time -l .venv/bin/python -m anora.cli <args>` from the
  repository root (the runner script is in appendix A). "real", "user" and "max RSS" are
  `/usr/bin/time`'s; the step times inside a run are the CLI's own (`time.perf_counter`).
- **Timing caveat.** The laptop was on battery (18 % on 26 November, 15–16 % on 29 November) and
  went into clamshell / maintenance sleep several times on 26 November from 16:15 (`pmset -g log`).
  Runs that finished before 16:15 have real ≈ user time and are clean. The resolution-7 build ran
  through the sleeps: its wall time is meaningless and only its CPU time is quoted. Step timings
  taken on 29 November (battery 15 %) ran about 1.7× slower than the same steps on 26 November
  (India resolution 6: grid 112.6 s on the 29th vs a whole frame build of 65.5 s on the 26th), so
  numbers from different days are not compared with each other.

## 1. Summary

| Project | Command | Units per level (0 / 1 / 2 / 3) | Outline km² | Projection | H3 res | Cells | By nearest | Islands | Checks |
|---|---|---|---|---|---|---|---|---|---|
| `ind-gadm` | `anora new projects/ind-gadm --country IND` | 6 / 41 / 676 / 2,347 | 3,151,382.1 | `+proj=laea +lat_0=23 +lon_0=80` | 5 (default) | 12,285 | 0 | 45 | 6 pass, distortion warn |
| `ind-gadm-indonly` | `anora new projects/ind-gadm-indonly --country IND --level0 IND` | 1 / 35 / 634 / 2,302 | 2,978,361.0 | `+proj=laea +lat_0=22 +lon_0=79` | 5 (default) | 11,652 | 0 | 45 | 6 pass, distortion warn |
| `ind-gadm-r6` | `… --country IND --h3 6` | 6 / 41 / 676 / 2,347 | 3,151,382.1 | `+lat_0=23 +lon_0=80` | 6 | 85,897 | 1 | 45 | 6 pass, distortion warn |
| `ind-gadm-r7` | `… --country IND --h3 7` | 6 / 41 / 676 / 2,347 | 3,151,382.1 | `+lat_0=23 +lon_0=80` | 7 | 601,187 | 0 | 45 | 6 pass, distortion warn |
| `pak-ocha` | `anora new projects/pak-ocha --country PAK` | 1 / 7 / 160 / 577 | 876,134.0 | `+proj=laea +lat_0=30 +lon_0=69` | 6 (default) | 22,977 | 0 | 0 | 7 pass |
| `pak-gadm` | `anora new projects/pak-gadm --country PAK --provider gadm` | 2 / 8 / 32 / 141 | 874,186.2 | `+proj=laea +lat_0=30 +lon_0=69` | 6 (default) | 22,927 | 0 | 0 | 7 pass |

Every project was then built with `anora frame build --project projects/<name>`: exit 0 for all
six. On 29 November, after an interruption, every project was re-verified from disk:
`anora status` exit 0 for all six (counts as above, sources present with SHA-256 equal to
`sources.tsv`), and `anora frame check` exit 0 for all six with the same results (pass, and the
distortion warning for the four India frames). (Projection strings all end `+datum=WGS84 +units=m +no_defs`.) Level names, as the providers
derive them: GADM India country / state / district / taluk; GADM Pakistan country / province /
division / district; OCHA Pakistan country / province or territory / district / tehsil.

The default resolution comes from `default_resolution(area, 60,000)`: India's 3,151,382 km² gives
an expected 12,461 cells at resolution 5 and 87,226 at 6, so 5; Pakistan's 876,134 km² gives
24,250 at 6, so 6 (the "about N cells" line `anora new` prints).

## 2. India from GADM, all six level-0 rows (the default)

`anora new` listed the providers (OCHA: "HDX has no dataset with the id cod-ab-ind … Not found";
GADM 4.1: levels 0 country 6, 1 state 41, 2 district 676, 3 taluk 2,347) and chose GADM with the
sentence "GADM 4.1 is used because OCHA has no COD-AB for IND: …". It then printed the level-0
rows as the file has them:

| id | level-1 units under it | area km² | name |
|---|---|---|---|
| IND | 35 | 2,978,361 | India |
| Z01 | 1 | 104,242 | India |
| Z04 | 1 | 308 | India |
| Z05 | 1 | 258 | India |
| Z07 | 1 | 67,128 | India |
| Z09 | 2 | 1,085 | India |

(areas in the projection of all six rows together; they equal `boundary_sources.md` §5.)

`anora new`: 15.70 s real, 14.15 s user, max RSS 492 MB. `anora frame build` (26 Nov, before the
sleeps): **139.80 s real, 132.84 s user, max RSS 1.28 GB**, of which the CLI reported:
boundaries read 1.2 s; frame built 28.1 s; written 0.4 s; checks parents 9.8 s, coverage 94.5 s,
ids_and_geometry 0.9 s, grid_mapping 0.0 s, neighbours 0.1 s, area_sums 0.0 s, distortion 4.0 s.

Time per step (`frame_steps.py`, appendix B, which runs `build_frame`'s steps in its order and
asserts that the result equals the frame the CLI wrote), 26 November:

| Step | ind-gadm (res 5) | ind-gadm-indonly (res 5) | pak-ocha (res 6) | pak-gadm (res 6) |
|---|---|---|---|---|
| fetch/read boundaries | 0.8 s | 0.6 s | 0.1 s | 0.2 s |
| outline (union of level 0) | 2.4 s | 2.2 s | 0.0 s | 0.3 s |
| projection (`laea_for`) | 0.2 s | 0.2 s | 0.0 s | 0.0 s |
| units table | 0.8 s | 0.7 s | 0.1 s | 0.1 s |
| grid | 13.9 s | 11.5 s | 0.5 s | 2.9 s |
| crosswalk | 0.2 s | 0.2 s | 0.1 s | 0.1 s |
| neighbours | 0.7 s | 0.7 s | 0.1 s | 0.1 s |
| check parents | 5.5 s | 5.5 s | 0.5 s | 1.0 s |
| check coverage | 52.0 s | 40.6 s | 1.4 s | 9.2 s |
| check ids_and_geometry | 0.5 s | 0.6 s | 0.0 s | 0.1 s |
| check grid_mapping | 0.0 s | 0.0 s | 0.0 s | 0.1 s |
| check neighbours | 0.0 s | 0.0 s | 0.0 s | 0.0 s |
| check area_sums | 0.0 s | 0.0 s | 0.0 s | 0.0 s |
| check distortion | 2.3 s | 2.7 s | 0.0 s | 0.4 s |

The coverage check is the slowest single step for India at resolution 5 (52.0 s here, 94.5 s in
the CLI run of the same frame; other programs were running on the machine during both, so the
spread is the measurement's noise). The grid is the slowest build step.

## 3. India from GADM, `--level0 IND` alone

`anora new projects/ind-gadm-indonly --country IND --level0 IND` printed "Study area: level-0 rows
IND included; Z01, Z04, Z05, Z07, Z09 excluded, with every unit under them." and the reminder that
the choice is recorded without a stated reason. `anora.toml` holds:

```toml
[study_area]
level0_included = ["IND"]
level0_excluded = ["Z01", "Z04", "Z05", "Z07", "Z09"]
note = ""

[study_area.level0_names]
IND = "India"
Z01 = "India"
…
```

and `build/frame/study_area.json` lists the same rows with their names and `"all_level0_included":
false`.

| | all six rows | IND only | difference |
|---|---|---|---|
| units 0 / 1 / 2 / 3 | 6 / 41 / 676 / 2,347 | 1 / 35 / 634 / 2,302 | 5 / 6 / 42 / 45 |
| outline area | 3,151,382.1 km² | 2,978,361.0 km² | 173,021.1 km² |
| projection | lat 23, lon 80 | lat 22, lon 79 | the centre moves with the outline |
| cells at res 5 | 12,285 | 11,652 | 633 |
| neighbour rows | 16,980 | 16,484 | 496 |
| `frame build` | 139.80 s real / 132.84 s user | 63.61 s real / 59.98 s user | |
| max RSS | 1.28 GB | 1.32 GB | |

The 633 cells equal the number of resolution-5 cells the all-rows crosswalk assigns to level-1
units under a Z row (Z01.14_1 368, Z07.3_1 259, Z09.35_1 3, Z04.13_1 1, Z09.13_1 1, Z05.35_1 1).
The differences 6 / 42 / 45 at levels 1–3 equal the counts GADM's notes give for units under a
GID_0 other than IND. The 45 islands are the same 45 ids in both builds (all lie under IND).

## 4. India at resolutions 5, 6 and 7

| | res 5 | res 6 | res 7 |
|---|---|---|---|
| expected cells (area / mean cell area) | 12,461 | 87,226 | 610,580 |
| cells built | 12,285 | 85,897 | 601,187 |
| assigned by nearest | 0 | 1 | 0 |
| `frame build`, real / user | 139.80 s / 132.84 s | 126.37 s / 122.20 s | (wall time void: sleeps) / 801.39 s user, 5.03 s sys |
| "frame built in" (CLI) | 28.1 s | 65.5 s | 710.8 s |
| checks (CLI): parents / coverage / grid_mapping / distortion | 9.8 / 94.5 / 0.0 / 4.0 s | 5.3 / 51.3 / 0.2 / 2.1 s | 9.9 / 87.6 / 2.4 / 4.1 s |
| max RSS | 1.28 GB | 1.33 GB | 2.02 GB |
| grid.parquet | 1,121,134 B | 7,679,233 B | 49,913,326 B |
| crosswalk.parquet | 132,556 B | 677,711 B | 3,608,055 B |

Resolution 7: the first attempt was stopped by hand after 1,052.97 s wall time and 395.48 s user
time, inside the frame build (no step after "boundaries read" had reported); max RSS 800 MB at the
time, so memory was not the limit: the process was not running while the machine slept. The second attempt completed with exit 0 and
all checks as above; its `/usr/bin/time` real time (39,236.63 s) spans the night's sleep and
means nothing. The CLI's "frame built in 710.8 s" is less than the run's CPU time, so that timer
did not count the sleep. In CPU terms the whole command took 801 s user, about 13.4 minutes, at the edge of
the brief's ~15-minute limit. Per-step times at resolution 7 were **not measured** (a second
13-minute run on a battery at 15 % was not made).

Resolution 6, per step, 29 November (`frame_steps.py`; slower day, see §0): read 1.2 s, outline
3.7 s, projection 0.3 s, units table 1.2 s, **grid 112.6 s**, crosswalk 1.1 s, neighbours 1.8 s;
checks parents 10.5 s, coverage 90.3 s, ids 1.2 s, grid_mapping 0.4 s, neighbours 0.1 s,
area_sums 0.0 s, distortion 4.1 s. The grid step (`h3.geo_to_cells` on the outline, then one
shapely polygon per cell, projected) grows with the cell count and dominates the build from
resolution 6 on.

**The cell assigned by nearest at resolution 6**: `8642512f7ffffff`, assigned to Jaisalmer
(Rajasthan). `h3.geo_to_cells` selected it because H3's own cell centre is inside the outline,
but the crosswalk tests the centroid of the cell polygon in the frame's projection, and that point
lies outside every level-0 row, 0.0 m from the nearest taluk (distance rounded to 0.1 m). It is
an artefact of the two definitions of a cell's centre on the border, not a defect in the data.

## 5. Output files (bytes, from `ls -l build/frame`)

| file | ind-gadm (r5) | ind-gadm-indonly (r5) | ind-gadm-r6 | ind-gadm-r7 | pak-ocha (r6) | pak-gadm (r6) |
|---|---|---|---|---|---|---|
| units.parquet | 36,308,465 | 36,040,616 | 36,308,465 | 36,308,465 | 11,921,535 | 3,711,638 |
| grid.parquet | 1,121,134 | 1,068,964 | 7,679,233 | 49,913,326 | 2,074,143 | 2,067,714 |
| crosswalk.parquet | 132,556 | 126,549 | 677,711 | 3,608,055 | 189,588 | 174,313 |
| neighbours.parquet | 71,783 | 69,746 | 71,783 | 71,783 | 17,066 | 6,114 |
| frame.json | 669 | 669 | 669 | 671 | 708 | 675 |
| study_area.json | 424 | 427 | 424 | 424 | 156 | 214 |

`build/sources/` per project: 50 MB for India (the 51,994,624-byte GeoPackage and its sidecar),
27 MB for OCHA Pakistan (zip plus the extracted geodatabase), 7.3 MB for GADM Pakistan (`du -sh`).
The units table, not the grid, is the large file for India up to resolution 6: GADM's full-detail
geometry for 3,070 units.

## 6. The checks, measured values

All six projects: **parents pass** ("0 unit(s) without exactly one parent; 0 unit(s) more than
0.1% outside their parent"), **coverage pass** (gaps and overlaps "0.0 km2 (0.0000%)" at every
level), **ids_and_geometry pass** (0 problems), **grid_mapping pass** (counts as in §1),
**neighbours pass** (islands as in §1), **area_sums pass** (every level's sum equals the outline
to "±0.0 km2 (0.0000%)").

The coverage and parents checks print one decimal of km², so `slivers.py` (appendix E) measured
the same quantities in m² for `ind-gadm`, `pak-ocha` and `pak-gadm`: at every level, gaps 0.0 m²,
overlaps 0.0 m² (0 pairs of units whose interiors meet), area of the level outside the outline
0.0 m², largest area of a unit outside its parent 0.0 m². These three files are topologically
consistent between levels to the last vertex, so **the real data never exercised the coverage,
area-sum or parent tolerances** in `checks.py`; nothing here says whether those tolerances are
right.

**distortion**: India warns, Pakistan passes.

| Project | check's value (bounding box) | worst at a grid point inside the outline | worst at a cell centre |
|---|---|---|---|
| ind-gadm | 2.0879 % at (97.42, 6.75): **warn** | 0.9837 % at (96.68, 28.31) (534 of 1,681 points inside) | 1.6641 % at (93.80, 6.86) (12,285 cells) |
| ind-gadm-indonly | 2.0712 % at (97.17, 6.75): **warn** | 1.4846 % at (93.55, 8.08) (549 inside) | 1.6520 % at (93.80, 6.86) (11,652 cells) |
| pak-ocha | 0.4112 % at (77.83, 37.09): pass | 0.3126 % at (77.41, 35.42) (582 inside) | 0.3294 % at (77.74, 35.45) (22,977 cells) |
| pak-gadm | 0.4120 % at (77.84, 37.10): pass | not measured | not measured |

(areal scale error 6.26e-11 India, 6.49e-11 / 6.37e-11 Pakistan: the projection is equal-area as
it should be.) India's warning comes from the bounding box's south-east corner, in the sea; inside
India the worst linear error found is 1.66 % (Great Nicobar). `distortion_inside.py`, appendix F.
See the proposal in §10.

## 7. Islands

India: 45 islands at every resolution (2 states, 4 districts, 39 taluks); Pakistan, OCHA and
GADM: none. `islands.py` (appendix C) measured, for each, the distance in the projection to the
nearest other unit of its level, i.e. the buffer at which it would connect:

- level 1: Lakshadweep (`IND.18_1`, 209,152 m from Kerala), Andaman and Nicobar (`IND.1_1`,
  782,719 m from Mizoram);
- level 2: North and Middle Andaman and South Andaman (`IND.1.2_1`, `IND.1.3_1`, 75.5 m apart),
  Nicobar Islands (140,879 m), Lakshadweep (209,152 m);
- level 3: 39 taluks, most of them named by GADM as "n.a. (<number>)", in Jamnagar and Kachchh,
  Surat, Bhavnagar and Amreli (Gujarat), Raigarh and Mumbai Suburban (Maharashtra), Nellore
  (Andhra Pradesh), Thiruvallur (Tamil Nadu), Alappuzha (Kerala), and Rameswaram (1,584 m),
  Amini, Kavaratti, Androth and Minicoy Islands and the Andaman and Nicobar taluks.

Islands within a given distance of another unit: 0 within 0.01, 0.1, 1 or 10 m; 18 within 100 m;
34 within 1,000 m. The closest is 28.1 m (`IND.11.14.11_1` and `IND.11.14.12_1`, Jamnagar).

**Are any false?** None looks false by the measure the brief gives ("units that visibly touch …
but were not detected because boundaries do not meet exactly"): no island is within 10 m of any
other unit, so none is a near-miss of the kind a digitising error leaves (sub-metre to a few
metres). For the 34 within 1 km, `island_edges.py` (appendix D) measured how much of each island's
boundary lies within (its gap + 5 m) of the nearest unit: between 11 m and 237 m of boundary, out
of perimeters from 902 m to 1,673 km. They approach their neighbour at a point, not along a
parallel strip, which is what separate land masses across a channel look like and not what two
units whose shared edge fails to coincide look like. Also, the coverage check found no gap inside
the outline at any level, so the space between an island and its neighbour is outside GADM's own
level-0 outline too. Whether each channel is real water was **not** checked against imagery.

## 8. Pakistan from OCHA, and the Shrines foundation's counts

`anora new projects/pak-ocha --country PAK` listed OCHA (version 2026-08-14, CC BY-IGO; levels
1 province or territory 7, 2 district 160, 3 tehsil 577 "as the HDX record states them") and GADM
(0 country 2, 1 province 8, 2 division 32, 3 district 141), and chose OCHA ("OCHA COD-AB is used
because HDX has it for PAK (https://data.humdata.org/dataset/cod-ab-pak); OCHA is preferred where
it exists …"). One level-0 row: `PK` Pakistan, 7 level-1 units, 876,134 km².

- **Units: 1 / 7 / 160 / 577, the foundation's 7 / 160 / 577.**
- **Projection: `+proj=laea +lat_0=30 +lon_0=69`, the string the Shrines pipeline set by hand.**
- `anora new` 1.57 s real; `anora frame build` **3.21 s real, 3.10 s user**, max RSS 392 MB; frame
  built 0.7 s; checks parents 0.5 s, coverage 1.4 s, the rest 0.0 s.
- **Cells at resolution 6: 22,977, five fewer than the foundation's 22,982.** 0 by nearest.

Why they differ, as far as can be measured here. The foundation's grid (`build_h3_grid`,
`docs/findings/shrines_build_foundation.py.txt` lines 76–89) is the cells whose centre is inside
`pk_country.gpkg` (pkmapr 1.4.0) **plus** every cell holding an archive site. Neither
`pk_country.gpkg` nor the site list is in this repository, and the Shrines repository was not
reachable at `~/shrines-repo` on this machine, so 22,982 cannot be decomposed exactly. What the
parity fixtures allow (`pak_compare.py`, appendix G):

- cells whose centre is in the union of the atlas's 7 province polygons
  (`tests/parity/pakistan/golden/geometry/province_polygons.json.gz`, coordinates stored to four
  decimals): 22,990. Of these, 22,913 are in the OCHA frame; 64 frame cells are not among them and
  77 of them are not in the frame. So the OCHA release's outline and the atlas's province polygons
  select different border cells, in both directions, even though their codes and names are
  identical (`boundary_sources.md` §8);
- the viewer's hexagon table (`golden/tables/hex.json.gz`, 19,197 ids at resolution 6, the cells
  the viewer kept): 19,149 are in the OCHA frame, 48 are not; 24 of those 48 are not among the
  atlas-province cells either, consistent with cells added because they hold a site (or lost to
  the four-decimal rounding of the golden polygons; the two cannot be told apart here).

So the difference of 5 is a net figure: different outline geometry (the OCHA 2026-08-14 polygons
against pkmapr 1.4.0's) plus the site cells the foundation added. A frame with the foundation's
exact cell set needs the pkmapr files through the `local` provider and the site cells as
`extra_cells` (the parity project, spec section 8).

Also run on `pak-ocha` on 26 November, after its build:
`anora status` → exit 0; `anora rebuild` with the sources present → exit 0 ("1 file(s) present,
SHA-256 equal to sources.tsv"; the saved HDX record was used, so no API call); after
`rm -rf projects/pak-ocha/build/sources`, `anora rebuild` without `ANORA_CACHE_DIR` → exit 0: it
re-downloaded the 13,273,442-byte zip from HDX ("boundaries read in 3.4 s"), its SHA-256 equalled
the one in `sources.tsv`, and the frame was identical in counts; `anora frame check` → exit 0.

## 9. Pakistan from GADM

`anora new projects/pak-gadm --country PAK --provider gadm` ("GADM 4.1 is used because it was
requested"). Level-0 rows: `PAK` Pakistan, 6 level-1 units, 792,381 km²; `Z06` Pakistan, 2 level-1
units, 81,805 km². Units 2 / 8 / 32 / 141; outline 874,186.2 km²; projection lat 30, lon 69;
resolution 6; **22,927 cells**, 0 by nearest; 926 neighbour rows; 0 islands. `frame build`
13.63 s real, 13.30 s user, max RSS 474 MB (coverage check 8.3 s). All seven checks pass;
distortion 0.4120 %. 50 cells fewer than OCHA: the outlines differ by 3,463 km² one way and
1,515 km² the other (`boundary_sources.md` §5).

## 10. GADM's Z-coded level-0 rows: how the frame treats them

They are kept exactly as the file has them: separate level-0 units with their own ids (`Z01`,
`Z04`, `Z05`, `Z07`, `Z09` for India, `Z06` for Pakistan) and the file's name ("India",
"Pakistan"), nothing dropped, merged or renamed. Their descendants are ordinary units: at level 1
GADM has, for example, both `IND.3_1` and `Z07.3_1` named Arunachal Pradesh, and both stay. The
country outline is the union of all level-0 rows. Neighbours are computed across rows like any
other units (for instance `Z07.3_1` neighbours `IND.3_1` and `IND.4_1`; `Z01.14_1` neighbours
`IND.13_1` and `IND.28_1`). The coverage check found no overlap between any two level-1 units,
Z-coded or not. The frame takes no position on what the rows mean; the user can include or exclude
rows by id with `anora new --level0`, and the project records the choice (`[study_area]` in
`anora.toml`, `build/frame/study_area.json`) with an optional note.

## 11. Surprising, and proposals not acted on

1. **The distortion check measures over the bounding box, the spec says "over the country"**
   (spec 4.5). For India the bounding box's corner in the Bay of Bengal gives 2.09 % and a warning;
   over the cells of the frame the worst is 1.66 %, under the 2 % threshold. *Proposal:* measure at
   the grid points inside the outline, or at the cell centres, and say which in the message. Not
   done: it would turn India's warning into a pass, and the brief forbids weakening a check to make
   a real build pass; the threshold itself (2 %) is not shown to be wrong by these numbers.
2. **The coverage check is the slowest part of a frame build** for India (40–95 s at resolution 5,
   more than the whole frame build at that resolution). It unions every level and intersects
   candidate pairs. A faster formulation (e.g. comparing summed areas first and only searching
   for gaps when they differ) is a possible later change; not touched.
3. **The tolerances in `checks.py` were not exercised**: all three real files are exactly
   consistent between levels (0.0 m² of gap, overlap or outside-parent area). No change proposed.
4. **The grid step dominates the build from resolution 6** (112.6 s of about 122 s on 29 November)
   and resolution 7 needs about 13 minutes of CPU for India. With the 60,000 cap the default
   stays at 5 for India, so `anora new` never picks 7 for a country this size.
5. A cell can be selected by `h3.geo_to_cells` (H3's centre inside) and still be assigned by
   nearest (projected centroid outside): one such cell in India at resolution 6 (§4).
6. **OCHA's 22,977 cells against the foundation's 22,982** cannot be reconciled exactly without
   `pk_country.gpkg` and the site cells (§8).

---

## Appendix: the scripts

Run from the repository root with the project folder as argument, e.g.
`.venv/bin/python frame_steps.py projects/ind-gadm`. They were kept outside the repository while
measuring; their full text follows.

### A. `run_builds.sh` (the runner; zsh, used only to record the runs)

```bash
#!/bin/zsh
# Sequential real builds through the CLI; one log per command.
cd /Users/rauf/code/anora
export ANORA_CACHE_DIR=/Users/rauf/code/anora/build/cache/providers
S=$1
run() {
  name=$1; shift
  echo "\$ anora $*" > $S/$name.log
  /usr/bin/time -l .venv/bin/python -m anora.cli "$@" >> $S/$name.log 2>&1
  echo "exit $?" >> $S/$name.log
}
run ind_new new projects/ind-gadm --country IND
run ind_build frame build --project projects/ind-gadm
run indonly_new new projects/ind-gadm-indonly --country IND --level0 IND
run indonly_build frame build --project projects/ind-gadm-indonly
run pako_new new projects/pak-ocha --country PAK
run pako_build frame build --project projects/pak-ocha
run pakg_new new projects/pak-gadm --country PAK --provider gadm
run pakg_build frame build --project projects/pak-gadm
run ind6_new new projects/ind-gadm-r6 --country IND --h3 6
run ind6_build frame build --project projects/ind-gadm-r6
run ind7_new new projects/ind-gadm-r7 --country IND --h3 7
run ind7_build frame build --project projects/ind-gadm-r7
echo done > $S/builds_done
```

### B. `frame_steps.py`

```python
"""Time each step of a frame build for an Anora project, the steps of anora.frame.build.build_frame
in the same order, and confirm the result equals the frame the CLI wrote.

Usage: .venv/bin/python frame_steps.py <project folder>
"""
import sys
import time

import numpy as np
import shapely

from anora import project as proj
from anora.frame import build as B
from anora.frame.checks import CHECKS
from anora.frame.grid import build_grid
from anora.frame.io import read_frame
from anora.frame.model import Frame
from anora.frame.neighbours import contiguity
from anora.frame.projection import distortion, laea_for

p = proj.load(sys.argv[1])
T = {}


def step(name, fn, *a, **k):
    t, c = time.perf_counter(), time.process_time()
    out = fn(*a, **k)
    T[name] = time.perf_counter() - t
    print(f"{name:<28} {T[name]:8.1f} s elapsed {time.process_time() - c:8.1f} s CPU", flush=True)
    return out


bs = step("fetch/read boundaries", proj.obtain_boundaries, p, log=lambda m: None)
B._validate_shape(bs)
g0 = np.asarray(bs.levels[0].units.geometry.values, dtype=object)
outline = step("outline (union of level 0)", lambda: shapely.union_all(B._repair(g0)))
crs = step("projection (laea_for)", laea_for, outline)
assert crs == p.crs, (crs, p.crs)
units = step("units table", B.units_table, bs, crs)
grid = step("grid", build_grid, outline, p.h3_res, p.h3_parent_res, crs)
cw = step("crosswalk", B.build_crosswalk, grid, units, crs)
nb, isl = step("neighbours", contiguity, units)
frame = Frame(country=bs.country, provider=bs.provider, version=bs.version, crs=crs, h3_res=p.h3_res,
              h3_parent_res=p.h3_parent_res, level_names={lv.level: lv.name for lv in bs.levels},
              level_names_plural={lv.level: lv.name_plural for lv in bs.levels}, units=units, grid=grid,
              crosswalk=cw, neighbours=nb)
for c in CHECKS:
    step(f"check {c.__name__[6:]}", c, frame)
d = distortion(outline, crs)
print("distortion:", d)

disk = read_frame(p.frame_dir)
assert list(disk.units["unit_id"]) == list(units["unit_id"])
assert list(disk.grid["h3_id"]) == list(grid["h3_id"])
assert disk.crosswalk.equals(cw.reset_index(drop=True)), "crosswalk differs from the CLI's"
assert len(disk.neighbours) == len(nb)
print(f"same as the CLI's frame: units {len(units)}, cells {len(grid)}, neighbour rows {len(nb)}, "
      f"islands {len(isl)}, nearest {int(cw['assigned_by_nearest'].sum())}")
print("units by level:", units.groupby("level").size().to_dict())
print("level-0 area km2 (sum of rows):", round(float(units.loc[units.level == 0, 'area_km2'].sum()), 1))
```

### C. `islands.py`

```python
"""For every island the frame lists, how far it is from the nearest other unit of its level, and the
distance at which it would connect (in the frame's equal-area projection, metres).

Usage: .venv/bin/python islands.py <project folder>
"""
import sys

import numpy as np
import shapely

from anora import project as proj
from anora.frame.io import read_frame
from anora.frame.neighbours import islands

p = proj.load(sys.argv[1])
f = read_frame(p.frame_dir)
u = f.units.to_crs(f.crs)
isl = islands(f.units, f.neighbours)
print(f"{len(isl)} islands")
rows = []
for level, grp in isl.groupby("level"):
    lv = u[u["level"] == level].reset_index(drop=True)
    geoms = shapely.make_valid(np.asarray(lv.geometry.values, dtype=object))
    tree = shapely.STRtree(geoms)
    ids = lv["unit_id"].to_numpy()
    for uid in grp["unit_id"]:
        i = int(np.flatnonzero(ids == uid)[0])
        others = np.setdiff1d(np.arange(len(geoms)), [i])
        # nearest other unit: query a growing window
        dists = shapely.distance(geoms[i], geoms[others])
        j = others[int(np.argmin(dists))]
        dmin = float(dists.min())
        parts = len(shapely.get_parts(geoms[i]))
        rows.append((level, uid, lv.loc[i, "name"], lv.loc[i, "parent_id"], round(lv.loc[i, "area_km2"], 2),
                     parts, ids[j], lv.loc[j, "name"], dmin))
for r in sorted(rows, key=lambda r: (r[0], r[-1])):
    lvl, uid, nm, par, area, parts, nid, nname, d = r
    print(f"level {lvl} {uid:<16} {nm[:28]:<28} parent {str(par):<12} {area:>10} km2 parts {parts:>4}  "
          f"nearest {nid:<16} {nname[:24]:<24} {d:>12.3f} m")
ds = np.array([r[-1] for r in rows])
for t in (0.01, 0.1, 1, 10, 100, 1000):
    print(f"islands within {t} m of another unit: {int((ds <= t).sum())}")
```

### D. `island_edges.py`

```python
"""For islands within 1 km of another unit: the parents' names, and how much of the island's
boundary lies within (gap + 5 m) of the nearest unit (a long stretch means the two run side by side
across a narrow strip; a short one means they approach at a point).

Usage: .venv/bin/python island_edges.py <project folder>
"""
import sys

import numpy as np
import shapely

from anora import project as proj
from anora.frame.io import read_frame
from anora.frame.neighbours import islands

p = proj.load(sys.argv[1])
f = read_frame(p.frame_dir)
u = f.units.to_crs(f.crs)
names = dict(zip(u["unit_id"], u["name"]))
isl = islands(f.units, f.neighbours)
for level, grp in isl.groupby("level"):
    lv = u[u["level"] == level].reset_index(drop=True)
    geoms = shapely.make_valid(np.asarray(lv.geometry.values, dtype=object))
    ids = lv["unit_id"].to_numpy()
    for uid in grp["unit_id"]:
        i = int(np.flatnonzero(ids == uid)[0])
        others = np.setdiff1d(np.arange(len(geoms)), [i])
        d = shapely.distance(geoms[i], geoms[others])
        j = others[int(np.argmin(d))]
        gap = float(d.min())
        if gap > 1000:
            continue
        near = shapely.intersection(geoms[i].boundary, shapely.buffer(geoms[j], gap + 5))
        perim = geoms[i].boundary.length
        up = lv.loc[i, "parent_id"]
        gp = u.loc[u["unit_id"] == up, "parent_id"]
        gpn = names.get(gp.iloc[0], "") if len(gp) else ""
        print(f"{uid:<16} in {names.get(up, '')} / {gpn}: gap {gap:7.1f} m to {ids[j]}; "
              f"boundary within gap+5 m: {near.length:8.0f} m of {perim:8.0f} m perimeter; "
              f"islands bridged by buffering {gap / 2 + 0.5:.1f} m each side")
```

### E. `slivers.py`

```python
"""The coverage check's gap and overlap areas in m2 (the check prints km2 to one decimal), and the
largest area of a unit outside its parent, per level.

Usage: .venv/bin/python slivers.py <project folder>
"""
import sys

import numpy as np
import shapely

from anora.frame.io import read_frame

f = read_frame(sys.argv[1] + "/build/frame")
u = f.units.to_crs(f.crs)
g = shapely.make_valid(np.asarray(u.geometry.values, dtype=object))
u = u.set_geometry(g, crs=f.crs)
outline = shapely.union_all(np.asarray(u[u.level == 0].geometry.values))
for level in sorted(set(u.level)):
    if level == 0:
        continue
    lv = u[u.level == level]
    geoms = np.asarray(lv.geometry.values)
    tree = shapely.STRtree(geoms)
    a, b = tree.query(geoms, predicate="intersects")
    k = a < b
    a, b = a[k], b[k]
    inner = shapely.relate_pattern(geoms[a], geoms[b], "T********")
    ov = shapely.area(shapely.intersection(geoms[a[inner]], geoms[b[inner]]))
    gap = shapely.difference(outline, shapely.union_all(geoms)).area
    extra = shapely.difference(shapely.union_all(geoms), outline).area
    up = u[u.level == level - 1].set_index("unit_id").geometry
    pg = np.asarray(up.loc[lv.parent_id.to_numpy()].values)
    outside = shapely.area(shapely.difference(geoms, pg))
    share = outside / shapely.area(geoms)
    print(f"level {level}: gaps {gap:,.1f} m2; overlaps {ov.sum():,.1f} m2 over {int(inner.sum())} pairs with "
          f"interiors meeting; area outside the outline {extra:,.1f} m2; outside parent: max {outside.max():,.1f} m2 "
          f"(share {share.max():.2e})")
```

### F. `distortion_inside.py`

```python
"""Worst linear scale error of the frame's projection over the bounding box (as the check measures
it) and over only the grid points that fall inside the outline, and at the centre of every H3 cell.

Usage: .venv/bin/python distortion_inside.py <project folder>
"""
import sys

import numpy as np
import shapely
from pyproj import Proj

from anora.frame.io import read_frame
from anora.frame.projection import DISTORTION_GRID

f = read_frame(sys.argv[1] + "/build/frame")
outline = shapely.union_all(shapely.make_valid(np.asarray(f.units[f.units.level == 0].geometry.values)))
minx, miny, maxx, maxy = outline.bounds
lons, lats = np.meshgrid(np.linspace(minx, maxx, DISTORTION_GRID), np.linspace(miny, maxy, DISTORTION_GRID))
lons, lats = lons.ravel(), lats.ravel()
P = Proj(f.crs)


def err(lo, la):
    fa = P.get_factors(lo, la)
    return np.maximum(np.asarray(fa.tissot_semimajor) - 1, 1 - np.asarray(fa.tissot_semiminor))


e = err(lons, lats)
inside = shapely.contains_xy(outline, lons, lats)
i = int(np.argmax(np.where(inside, e, -1)))
print(f"bbox grid: worst {e.max():.4%}; inside the outline ({int(inside.sum())} of {len(e)} points): "
      f"worst {e[inside].max():.4%} at ({lons[i]:.2f}, {lats[i]:.2f})")
c = f.grid.geometry.centroid
ec = err(c.x.to_numpy(), c.y.to_numpy())
j = int(np.argmax(ec))
print(f"at every cell centre ({len(ec)} cells): worst {ec.max():.4%} at ({c.x.iloc[j]:.2f}, {c.y.iloc[j]:.2f})")
```

### G. `pak_compare.py`

```python
"""Compare the Pakistan (OCHA) frame's grid with the Shrines foundation's.

The Shrines grid (22,982 cells at resolution 6) was the cells whose centre is in pk_country.gpkg
(pkmapr 1.4.0) plus the cells holding an archive site. Neither file is in this repository; the
parity goldens hold the pkmapr province polygons and the 19,197 hexagon ids the viewer kept.

Usage: .venv/bin/python pak_compare.py <project folder> <tests/parity/pakistan/golden>
"""
import gzip
import json
import sys
from pathlib import Path

import h3
import shapely
from shapely.geometry import shape

from anora.frame.grid import cells_in_outline
from anora.frame.io import read_frame

f = read_frame(Path(sys.argv[1]) / "build" / "frame")
gold = Path(sys.argv[2])
ours = set(f.grid["h3_id"])
print(f"OCHA frame: {len(ours)} cells at resolution {f.h3_res}")

with gzip.open(gold / "geometry" / "province_polygons.json.gz", "rt", encoding="utf-8") as fh:
    gj = json.load(fh)
geoms = [shape(g) for g in gj["geometry"]]      # coordinates as the golden stores them
pk = shapely.union_all(shapely.make_valid(geoms))
pk_cells = cells_in_outline(pk, f.h3_res)
print(f"cells whose centre is in the union of the atlas's 7 province polygons: {len(pk_cells)}")
print(f"  in both: {len(ours & pk_cells)}; only OCHA frame: {len(ours - pk_cells)}; "
      f"only atlas provinces: {len(pk_cells - ours)}")

with gzip.open(gold / "tables" / "hex.json.gz", "rt", encoding="utf-8") as fh:
    hexes = set(json.load(fh)["ids"])
res = {h3.get_resolution(c) for c in hexes}
print(f"viewer's hexagon table: {len(hexes)} ids at resolution(s) {sorted(res)}")
print(f"  in the OCHA frame: {len(hexes & ours)}; not in it: {len(hexes - ours)}; "
      f"not in the atlas-province cells: {len(hexes - pk_cells)}")
nearest = f.crosswalk.set_index("h3_id")["assigned_by_nearest"]
print(f"OCHA frame cells assigned by nearest: {int(nearest.sum())}")
```

The resolution-7 re-run and the pak-ocha re-download were single commands:
`/usr/bin/time -l .venv/bin/python -m anora.cli frame build --project projects/ind-gadm-r7` and
`rm -rf projects/pak-ocha/build/sources && .venv/bin/python -m anora.cli rebuild --project projects/pak-ocha`
(with `ANORA_CACHE_DIR` unset).
