# Anora

A local-first research workbench: bring up any country's boundaries, join datasets to them,
analyse on a map, and export the code that reproduces every step.

Status (29 December 2026): pre-alpha, not released. Phases 1 to 9 of [docs/VISION.md](docs/VISION.md) are built,
with the workbench (a Code view, a data browser, a formula box, an optional AI panel), a left rail and Settings
added on 11 December. CI has run green on GitHub on pull request #1 (newest green: head 2ae8dc4, run 52481079768),
and its browser job runs the 32 checks of `tools/ci/browser_checks.sh`, which pass there on Chromium;
`web/scripts/views.json` maps every view to the check that opens it, and `tests/unit/test_view_inventory.py` fails
when one has none. A project's files are written whole or not at all; a save of the plan, the paper's labels or a
Code view file is refused (409) when the file has changed since it was read; keeping a variable waits for other
keeps and renames; a file over the 200 MB upload limit is refused before it is sent, with the command that adds it
from disk. The release workflow checks that the wheel rebuilt from its commit is the same bytes
(`tools/release/rebuild_check.py`) and fills the parity receipt's largest-difference column
(`tools/release/parity_receipt.py`, `tools/release/largest_diff.py`); it runs on a tag, and none has been made. Not
yet true: no CI run on `main` (it gets one when the pull request merges); the nightly and WebKit have never run; the
last recorded full pass of the test suite predates 2 December (CI runs the fast set), and the full suite on Rauf's
machines, with Stata and R on the Mac and on Windows (F6), has no results. Built: boundaries
for any country, checked and browsed on a map; datasets joined by code or name (tables, Excel,
points, rasters, other polygons, lines, tables on old boundaries through a crosswalk); conjectures
tested with Stata, R and Python code that reproduces each estimate to 1e-6; a tamper-evident
analysis log; paper outputs; map figures (quantile, equal-interval or natural-breaks classes); pre-registration; referee rounds; a co-author review
sheet; replication packages that a referee can check with one command; an Explore view (distributions,
scatters with a binned scatter adjusted for controls, local Moran's I clusters and Getis-Ord Gi* or Gi hot spots
on the map, the outcome blinded); and the checks of a logged test and the estimators every logged test reports, each with the command its numbers are compared with and the tests that compare them, or "none yet": [docs/CHECKS.md](docs/CHECKS.md) (the Explore view's descriptive tools are in [docs/API.md](docs/API.md)).

To set up on a machine, macOS or Windows: [docs/SETUP.md](docs/SETUP.md). Teaching a course: [docs/TEACHING.md](docs/TEACHING.md). The Python scripting API:
[docs/API.md](docs/API.md). The plan and its decisions: [PLAN.md](PLAN.md). The vision for a usable 1.0 (26 December 2026), its alpha plan and a design concept board:
[docs/VISION_1_0.md](docs/VISION_1_0.md), [docs/PLAN_1_0.md](docs/PLAN_1_0.md), [design/concept-1.0/](design/concept-1.0/).
What is supported and how to report a problem (a draft until its terms are set): [docs/SUPPORT.md](docs/SUPPORT.md).

## Commands

`anora --help` lists them all, with every option. In the order a study uses them:

| Command | What it does |
|---|---|
| `anora new FOLDER --country ISO3` | a project: fetch the boundaries and write anora.toml and sources.tsv |
| `anora frame build --project FOLDER` | build the frame and hexagons, run the checks |
| `anora open` | the app in the browser, on this machine only |
| `anora data add FILE ...` | load a dataset onto the frame; every key matched or listed, never guessed |
| `anora crosswalk add FILE ...` | old boundaries against the frame, to bridge tables keyed to them |
| `anora plan new / add / seal / run / report` | pre-registration, sealed into the log's hash chain |
| `anora run ID --lang stata\|r\|python` | run a test's generated code here and compare it with the log |
| `anora check ID CHECK [name=value ...]` | an on-demand check of a logged test as JSON, not logged: diagnostics, dispersion, lm, dominance, lincom w=1,-1, joint pick=0,1, interaction x=0 m=1, quantile q=0.25, wildboot, gwr and more (`anora check --help`); refused while the plan blinds it |
| `anora paper table / coefplot / sumstats / quantiles / spatial / checks / appendix / methods / numbers` | tables (`--eform`: Poisson columns as rate ratios), a coefficient plot (SVG), a test's summary statistics or correlations (`--corr`), an OLS test as quantile regressions (q = 0.1 to 0.9, beside its OLS), an OLS test beside its spatial lag, error, SLX and Spatial Durbin refits, OLS tests' specification checks, the "what was tried" appendix, a methods paragraph, `numbers.tex` |
| `anora round open / request / answer / close / report` | referee rounds and the response table |
| `anora review --git REF` | what co-authors added since a commit, and whether the log was rewritten |
| `anora log verify [--anchor HASH]` | the analysis log's hash chain (`anora log repair` moves a torn last line aside; docs/TROUBLESHOOTING.md) |
| `anora log merge-driver --install` | lets git merge two branches' analysis logs, every line kept and a merge line added (docs/TROUBLESHOOTING.md) |
| `anora bundle [OUT.zip]`, `anora bundle add ZIP` | the datasets in a zip carried to a co-author, each file checked against sources.tsv's SHA-256 on arrival; boundary files never enter |
| `anora export FOLDER [--zip]` | the replication package (AEA/REStud README, data, code, results) |
| `anora verify PACKAGE` | referee mode: check a package without its project, re-running every script |
| `anora course new / task / grade` | teaching packs: tasks made from logged tests; students' packages checked (manifest, hash chain) and each answering test fitted again on the course data, no submitted code run |
| `anora rebuild [--plan] [--all]` | rebuild what changed since the last build, and say why |
