# Third-party licences, read for every route (decision 9, LICPREP)

*Read on 27 December 2026 from `tools/release/licences.json`, which `tools/release/licences.py inventory` wrote from
the four lockfiles, the wheels installed from `uv.lock` (Linux x86_64), `cargo metadata`, python-build-standalone's
`PYTHON.json` for Linux, Windows and macOS on Apple silicon and Intel (release 20261215, CPython 3.12.16, the four
targets `desktop/scripts/fetch_python.sh` pins) and the bundled data and fonts. It is an engineering reading of what
each component's licence asks of whoever ships it, not legal advice; a paid edition in particular should be read by a
lawyer before it is sold.*

**The ruling.** Rauf, 27 December 2026 (docs/PLAN_1_0.md, decision 9): private now; open source on GitHub later, and
perhaps a paid edition after that; the licence is chosen when the repository opens, so until then the copyright stays
whole: no outside contribution without a signed agreement, and no dependency whose licence would forbid either route.
Nothing here chooses Anora's licence. Three routes are read:

- **(a) a permissive release**: Anora's own code under Apache-2.0 or MIT (the vision's Call is Apache-2.0);
- **(b) a copyleft release**: Anora's own code under GPL-3.0 or AGPL-3.0;
- **(c) a paid edition**: closed, or the same code dual-licensed (an open licence and a commercial one).

## What was found

| | Inside the wheel (`web/dist`, the manual) | Inside the desktop bundle | Build only (not distributed) |
|---|---:|---:|---:|
| Permissive | 159 | 573 | 150 |
| Weak copyleft (LGPL, MPL, OFL, GPL with a linking exception) | 4 | 15 | 15 |
| Strong copyleft | 0 | 0 | 1 (Berkeley DB, now left out: below) |
| Unknown | 0 | 34 | 0 |

The desktop bundle holds what the wheel holds. 788 components in all: 62 Python packages shipped and 18 build-only;
158 npm packages shipped (web/package-lock.json's production entries, a superset of what Vite keeps in `web/dist`) and
80 build-only (web's dev entries and desktop/package-lock.json's Tauri CLI); 299 crates reached by the shell's normal
dependencies on some target and 66 build-only (build scripts, proc macros); 40 shared libraries inside the Linux
wheels; 59 entries of python-build-standalone across the four targets; 6 data, theme and font assets.

**Nothing found blocks any of the three routes once the one strong-copyleft component is left out, which this change
does.** What remains to be done before any release is to confirm the 33 libraries whose wheels state no licence
(below), to ship each licence text and source offer the weak-copyleft components ask for (the notices do the texts),
and, for route (c) only, to own the copyright in all of Anora's own code (CONTRIBUTING.md).

## The ones that would block a route, and the alternative

| Component | What it is; how Anora carries it | (a) permissive | (b) copyleft | (c) paid | Alternative |
|---|---|---|---|---|---|
| Berkeley DB 6.0.19 (Sleepycat), in python-build-standalone's Linux `_dbm` | `dbm.ndbm`'s C library, statically linked into `lib-dynload/_dbm.*.so` (PYTHON.json: links `db`, licence `Sleepycat`; the library's strings say 6.0.19); not on Windows or macOS | Sleepycat clause 3 asks that any redistribution say how to get the complete source "of the DB software and any accompanying software that uses the DB software": workable for open source, but it reaches past the library | compatible (FSF lists Sleepycat as GPL-compatible) | **blocks**: the source of software that uses it must be offered | **Done here**: `desktop/scripts/build_sidecar.sh` deletes `_dbm.*`. Neither Anora nor any package in its locked environment imports `dbm.ndbm` or `shelve` (grep of `src/` and the venv's site-packages); without it `dbm` falls back to `dbm.dumb`, checked on the pinned interpreter (`dbm.open`, `shelve.open` both work). `LEFT_OUT` in `licences.py` records it; a test holds the script to it |
| The 33 libraries whose wheels state no licence (rasterio 28, pyproj 4 once libproj is read, pyogrio's `libgdal`) | shared libraries auditwheel copied into `rasterio.libs/`, `pyproj.libs/`, `pyogrio.libs/`; the wheels' licence files name no licence for them | not known to block; each must be confirmed before a release | not known to block | not known to block; two are LGPL by their upstream (below) | Confirm each from the wheel projects' build recipes (rasterio's wheel builder, pyproj's and pyogrio's vcpkg manifests) and record it in the allowlist; or ask the projects to add auditwheel's SBOM or "Name/Files/License" blocks, as numpy, scipy and shapely do |

No component makes route (b) impossible, but one choice inside it matters: Apache-2.0 components (pyarrow, requests,
h3, tzdata, opentelemetry-api, OpenSSL 3 in python-build-standalone and the wheels, many crates) are compatible with
GPL-3.0 and AGPL-3.0 and not with GPL-2.0-only, so a copyleft route means GPL-3.0 or AGPL-3.0.

## Every component that is not permissive

"Links" says how Anora's own code reaches it: Anora is Python and imports a package (no linking in the C sense); the
desktop shell is one Rust binary with every crate statically compiled in; the wheels' shared libraries are loaded at
run time by the package that bundles them.

| Component | Licence | What it is; links or bundles | (a) permissive | (b) copyleft | (c) paid |
|---|---|---|---|---|---|
| certifi 2026.11.20 | MPL-2.0 | Mozilla's CA bundle as a Python package (requests, httpx, pyproj, rasterio, pyogrio use it); bundled unmodified in the desktop sidecar, imported | allowed: keep its files unmodified with their notice and say where its source is (MPL 3.2) | allowed (MPL-2.0 is GPL-compatible) | allowed on the same terms; MPL is per file and does not reach Anora's own code |
| publicsuffixlist 1.1.2.20261224 | MPL-2.0 | the public suffix list, brought by pypac (the OS proxy's PAC files); bundled, imported | as certifi | as certifi | as certifi |
| cssparser 0.38.0, selectors 0.41.0, dtoa-short 0.3.5 | MPL-2.0 | Servo's CSS parsing, brought by dom_query (tauri-utils and wry); compiled into the shell | allowed: say where the source of these crates is (MPL 3.2(a)); the shell may carry any licence (3.3) | allowed | allowed; keep them unmodified, or publish the changed files |
| option-ext 0.2.0 | MPL-2.0 | brought by dirs-sys (Tauri's app folders); compiled into the shell | as cssparser | as cssparser | as cssparser |
| Geist, Geist Mono, Source Serif 4 (`@fontsource-variable/*`) | OFL-1.1 | the app's fonts, bundled in `web/dist` | allowed: ship the OFL text with them; they may not be sold on their own | allowed (fonts are aggregated, not linked) | allowed: OFL fonts may be bundled with sold software |
| Font Awesome Free 6.5.1 (the manual) | CC-BY-4.0 AND OFL-1.1 AND MIT | icons, fonts and CSS that `mkdocs build` copies into `manual/site` | allowed with attribution (THIRD_PARTY_NOTICES.md) | allowed | allowed |
| Geist, Geist Mono, Source Serif 4 in `design/concept-1.0/index.html` | OFL-1.1 | embedded as base64 woff2 in the design board; not in the app | the public repository must carry the OFL text beside it, or leave the file out | same | same |
| shapely 2.2.0's `libgeos`, `libgeos_c` | LGPL-2.1 (shapely's LICENSE_GEOS block) | GEOS 3.14.1 as separate shared libraries in `shapely.libs/`, loaded by shapely | allowed: the LGPL text, a pointer to GEOS's source, the library replaceable (it is a separate file) | allowed | allowed on the same terms, and the paid licence must not forbid modifying the library for the user's own use or reverse engineering to debug that (LGPL-2.1 section 6) |
| scipy 1.18.1's `libquadmath` | LGPL-2.1-or-later | GCC's quad-precision library, a separate shared library in `scipy.libs/` | as GEOS | as GEOS | as GEOS |
| scipy 1.18.1's `libgfortran`; numpy 2.5.5's `libscipy_openblas64_` (which carries libgfortran) | GPL-3.0-or-later WITH GCC-exception-3.1 | the Fortran runtime | allowed: the GCC Runtime Library Exception lets code compiled with GCC go under any terms | allowed | allowed |
| r-efi 5.3.0, 7.2.0 | MIT OR Apache-2.0 OR LGPL-2.1-or-later | getrandom's UEFI support, in the lock; taken as MIT | permissive by choice | — | — |
| jszip 3.10.2 | MIT OR GPL-3.0-or-later | zip reading in loaders.gl (deck.gl); taken as MIT | permissive by choice | — | — |
| dompurify 3.4.17 | MPL-2.0 OR Apache-2.0 | HTML sanitising in Monaco; taken as Apache-2.0 | permissive by choice | — | — |
| lightningcss 1.33.0 (and its 11 platform packages), pathspec 1.1.1, cssparser-macros 0.7.1 | MPL-2.0 | build tools only (Vite's CSS; mkdocs; a proc macro); never distributed | nothing to do | nothing | nothing |

### Unknown: what was checked

**33 shared libraries in the Linux wheels.** For each, the owning wheel's `.dist-info` licence files were read for a
"Name/Files/License" block naming the file (numpy, scipy and shapely give one) and for a licence file named after the
library (pyproj's `LICENSE_proj` gives libproj's: MIT); none was found. What each upstream project publishes as its
licence is given below for the confirmation, but it was not read from the wheel, so the inventory keeps them unknown:

| Wheel | Libraries (upstream's published licence, to be confirmed) |
|---|---|
| rasterio 1.5.2 | libgdal (MIT; the wheel's `rasterio/gdal_data/LICENSE.TXT` is GDAL's own licence file), **libgeos and libgeos_c (LGPL-2.1, as in shapely)**, libproj (MIT), libcurl (curl), libnghttp2 (MIT), libcrypto and libssl (OpenSSL 3: Apache-2.0), libsqlite3 (public domain), libtiff (libtiff), libjpeg (libjpeg-turbo: IJG, BSD-3-Clause, Zlib), libpng16 (libpng-2.0), libgif (MIT), libwebp and libsharpyuv (BSD-3-Clause), libopenjp2 (BSD-2-Clause), libLerc (Apache-2.0), libdeflate (MIT), libzstd (BSD-3-Clause OR GPL-2.0), liblzma (xz: 0BSD), libblosc (BSD-3-Clause), libaec and libsz (BSD-2-Clause), libhdf5 and libhdf5_hl (HDF5's BSD-style licence), libnetcdf (BSD-3-Clause), libjson-c (MIT), libpcre2-8 (BSD-3-Clause with PCRE2's exception) |
| pyproj 3.8.0 | libcurl, libnghttp2, libsqlite3, libtiff (as above) |
| pyogrio 0.13.0 | libgdal, one file built with vcpkg that has its dependencies compiled in: its exported symbols include GEOS (`GEOSversion`, **LGPL-2.1, statically linked**), PROJ, OpenSSL, curl, SQLite and libxml2, and its strings name libkml, libjpeg-turbo and libtiff; the full list is not in the wheel |

GEOS compiled into pyogrio's `libgdal` is the one case of LGPL code statically linked. Shipping that unmodified
upstream binary asks for the LGPL text, GEOS's source, and the means to relink `libgdal` with a changed GEOS; GDAL
and pyogrio's build are public, so a pointer to them meets it on every route, and for (c) the same section 6 clause as
above applies. If confirmation shows otherwise, the alternative is to stop shipping pyogrio's own GDAL: geopandas can
read through `fiona` or rasterio's GDAL instead (not measured here).

**vcruntime140.dll and vcruntime140_1.dll** in python-build-standalone's Windows archive (seen in its file list;
PYTHON.json gives no licence): Microsoft's Visual C++ runtime, redistributable under the Visual Studio licence's
terms for distributable code, as python.org's own installer ships it. Not open source; it belongs to the interpreter,
not to Anora's code, so it does not touch Anora's own licence on any route; its terms are to be read and named in the
notices before a Windows release.

## What the notices and SBOM hold, and what is still missing

`python tools/release/licences.py notices wheel|desktop --site <the site-packages that ships>` writes
`build/licences/<target>/THIRD_PARTY_NOTICES.txt` and `sbom.cdx.json` (CycloneDX 1.5; both targets' files pass
cyclonedx-python-lib's strict schema validation). Call: they are build artefacts, not committed, because their
texts come from the very files an installer carries, which differ by platform. Run here (Linux, the venv): the
wheel's file names 24 components whose licence asks for its text and none was found, the desktop's 59 (with the
python-build-standalone licence folder given):

- npm packages that ship no licence file (the `@loaders.gl/*` and `@math.gl/*` subpackages, brotli, draco3d, isarray,
  lz4js, murmurhash-js, zstd-codec, `@nodable/entities`): their licence is in `package.json` only; the text is in
  each project's repository, to be added to the notices by hand or fetched by the release job;
- crates whose package carries no licence file (the `objc2-*` family, block2, dispatch2, dlopen2, `ndk*`,
  webview2-com, r-efi, the winapi gnu shims, selectors, alloc-stdlib, libappindicator-sys);
- pyobjc and pywin32-ctypes, which are not installed on Linux: their texts come when the notices are made from the
  macOS or Windows sidecar.

The desktop notices list every crate and every python-build-standalone target, a superset of one installer.

## Left for later

- The wheels for Windows and macOS were not inspected: delvewheel's DLLs and delocate's dylibs may differ from Linux's.
  Run `inventory` against each staged sidecar (`--site desktop/build/sidecar/python/...`) on those machines, or on
  the release runners.
- The wheel carries them since 27 December 2026: `release.yml` and `wheel.yml` run `notices wheel` (in the locked
  environment with the geo and server extras) before the build, `hatch_build.py` puts the two files in as
  `anora/THIRD_PARTY_NOTICES.txt` and `anora/sbom.cdx.json`, and `tools/check_wheel.sh` refuses a wheel without them
  or with another version's. Not `--strict`: the wheel's 24 missing texts above would stop every build until they
  are supplied. Since 28 December 2026 the desktop build makes a pair for each installer too:
  `desktop/scripts/build_sidecar.sh` runs `notices desktop` on the staged sidecar, `tauri.conf.json` bundles both and
  `desktop.yml` checks each installer for them (desktop/README.md says where they land; the `.deb`, the AppImage and
  the cross-built NSIS `.exe` were built with them on 28 December 2026 and `check_notices.sh` passed on each:
  docs/findings/door_b_spike.md); not `--strict` and without `--pbs-licences` (the sidecar uses the stripped archive, which has no
  licence folder), so python-build-standalone's texts are listed as not found. The 24 texts are still to do (the 0.5
  licence task in docs/PLAN_1_0.md).
- The 33 libraries above: confirm and record. The allowlist carries each with its reason until then.
- Data licences (GADM, OCHA, the Pakistan fixtures) are not dependencies: `tools/release/public_tree.py` keeps the
  restricted ones out of a public tree (from this commit: 49 files of `tests/parity/pakistan/` left out, the check
  clean), and the manual's licences page covers what a project downloads. The public tree still holds the code that
  reads those fixtures (`tests/parity/*.py`, `tests/goldens.py`, `tests/unit/test_guard.py`) and CI's step that runs
  the Pakistan goldens, which would fail there: the synthetic goldens and the public CI are the plan's goldens task
  (A14, decision 9's second half). `design/concept-1.0/index.html` embeds OFL fonts, so the public tree needs the OFL
  text beside it, or the file left out.
- Route (c) needs the copyright in Anora's own code to be whole: Rauf's commits, the AI-assisted builds he directs,
  the code ported from the Shrines viewer (Rauf's repository: confirm he is its only author) and, from now on, any
  contribution under a signed agreement (CONTRIBUTING.md). Whether AI-written code carries copyright is unsettled law;
  that is a question for the lawyer reading route (c), not a finding here.

## How to read it again

```
python tools/release/licences.py inventory --network \
  --pbs-json <full archive>/python/PYTHON.json   # once per target; without it the old entries are kept
python tools/release/licences.py check            # what CI runs, offline (tests/unit/test_licences.py)
python tools/release/licences.py notices desktop --site <site-packages> --pbs-licences <full archive>/python/licenses
```

python-build-standalone's `install_only` archives carry no PYTHON.json and no licence folder; the `full` archive of
the same release and target does (`cpython-3.12.16+20261215-<target>-pgo+lto-full.tar.zst`, `-pgo-full` on Windows).
