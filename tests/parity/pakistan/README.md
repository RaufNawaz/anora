# Pakistan parity fixtures

The files in `source/` are byte-for-byte copies from the Shrines repository
(`Sufi-Shrines`, commit `c62afe9517f140ab14fb0846996c27a8f2362238`), copied on 26 November 2026
with Rauf's permission ("yes copy the data"). None was modified in the working tree at that
commit. Anora's Phase 0 tests are held to them; see `docs/SPEC_PHASE_0_1.md` section 8.

| File here | Path in the Shrines repository | SHA-256 |
|---|---|---|
| `viewer_index.html` | `pipeline/gis/viewer/index.html` | `1b003f808efe151c7647c1be193315151766e44cee946ed5c0980c2fb5ed7cf3` |
| `check_conjecture_reference.py` | `pipeline/gis/viewer/tests/check_conjecture_reference.py` | `049e16cd433f80cc4e4e6cae7dfdae10d6e4babe6067dac72c8d85056f1b863d` |
| `indicator_catalog.tsv` | `pipeline/gis/atlas/indicator_catalog.tsv` | `e0def0e67ee65649c4de5718b65212a9c2728c29bc9e7b61e0c6dc775db001f1` |
| `atlas_codebook.csv` | `pipeline/gis/atlas/atlas_codebook.csv` | `32fdfaaaace3331ae88a02f19017b3cbe888c477175b8308489d061dc538f191` |
| `native_support.tsv` | `pipeline/gis/atlas/native_support.tsv` | `17cd7366f57fd889ae9a42d4fce705ca4f87401632d7c0aaa72a758b392f9603` |

`viewer_index.html` is the research viewer as built on 31 October 2026. Its data (every
indicator at district, tehsil, province and hexagon) is embedded gzipped and base64-encoded;
`check_conjecture_reference.py` shows how to read it out. Do not edit these files: re-copy from
the Shrines repository and update the hashes and the commit.

## Added 26 November 2026

- **`source/cj_results.json`**: the viewer's exported log of its reference tests. It is not a
  file in the Shrines repository; it was produced here by running the Shrines browser test
  (`pipeline/gis/viewer/tests/test_conjecture.cjs`, unchanged) against `viewer_index.html` in
  headless Chromium (Playwright 1.61.1). 41 checks passed, none failed; the run's output is
  `source/cj_results.run.log`. `check_conjecture_reference.py` run against it reports MATCH.
  SHA-256 `ddc4832ea163963560310ac8cc6b041533837cce5c9c4a3553ee63de983e3e8e`.
- **`golden/`**: reference outputs recorded from the same page by
  `tools/goldens/make_goldens.cjs`, for the 24 specifications in `tools/goldens/specs.cjs`.
  `docs/BUILD_GUIDE.md` section 2 lists the files. They carry the same data as the viewer, so
  the licence note below covers them too.

## Not here yet

- **The OCHA boundary files** the atlas was built from (`pkmapr` 1.4.0). They are a download in
  the Shrines repository, not committed there.

## Licences: this folder must not be made public as it is

The data embedded in the viewer comes from many publishers. By the `licence` column of
`atlas_codebook.csv` (338 indicators, counted 26 November 2026):

| Licence as recorded | Indicators |
|---|---:|
| PBS | 128 |
| DHS terms of use (free, cite) | 46 |
| Government of Pakistan provinces / UNICEF publication | 40 |
| CC BY 4.0 | 36 |
| CC BY-NC-SA 4.0 | 19 |
| Government of Pakistan / UNICEF publication | 17 |
| CC0 | 12 |
| UNDP publication | 8 |
| CC BY-SA 4.0 | 7 |
| Government of Pakistan publication | 6 |
| CC BY 3.0 IGO | 6 |
| CC BY-SA (HDX) | 3 |
| Government of Pakistan publication (no licence stated) | 3 |
| (blank) | 3 |
| CC0 1.0 (GRIP4) | 2 |
| CC BY-NC 4.0 | 2 |

Twenty-one indicators are non-commercial, and most of the rest are government or agency
publications with no open licence stated. The repository is private, so this copy is not a
publication. **Before the repository is made public, these files must be removed from the git
history, not only deleted**, or replaced with a fixture built from openly licensed sources.
