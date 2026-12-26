# Anora 1.0 — the blue-sky vision for a usable product (26 December 2026)

*Requested by Rauf on 26 December 2026: "Work on a blue sky vision for next steps and making this a usable
final product, take creative and design and production lead". Drawn from five audits written that day (the
newcomer's product in the live demo; the engine at commit 953658c; open decisions; shipping, on a wheel in a
clean venv; the field, about 40 searches) and four drafts, with the researcher's draft as the spine. Revised the
same day after an adversarial review (last section). Sizes: S days, M 1–3 weeks, L 1–2 months, XL a quarter or
more; judgement, not measurement. "Rauf:" marks his decisions; "Call:" a choice made for him, not yet confirmed.
Dates are targets; the gates are the commitment. Numbers about the sample study are illustrative until it is
generated.*

## In one paragraph

Anora 1.0 is a signed desktop app for macOS and Windows. A researcher opens it and, without a terminal, reads
the sample's first result in under ten minutes, or has a checked map of her own OCHA country with a matched
dataset in under thirty (the 1.0 gate's two clocks). She drops in her files,
decides every key that does not match exactly, states a conjecture and its sign, and gets a result whose
headline, caveats and provenance fit on one screen, with up to three on-demand checks offered by published
rules and the rest one click away. She leaves with a table she does not edit by hand and a replication package
Anora has verified the way a referee will, in every language installed. The work: a verified whole (CI, a
Python lockfile, every view driven by a script), a way in (an installer, a finished sample), the result card's
73 buttons and 28 selects reduced to a three-layer plate, and signed releases rebuilt from their tags with a
parity receipt. Nothing is added to the logged run, nothing leaves her machine unasked, nothing is guessed or
worded causally, and the AI stays optional and off.

## Where Anora stands

**What to protect.** The engine: 161 Python files, 34,104 lines; 1,992 tests collected; 24 Pakistan
specifications (18 estimates, 6 refusals) matching at rel 1e-9; 58 reference fixtures from Stata, R, PySAL,
fixest and spatialreg; 37 on-demand checks; 49 modules in `stats/` and `spatial/`. The trust features: a
hash-chained log with hiding as an appended event; BH across every test tried, hidden ones included; a sealed
plan with blinding enforced server-side; match verdicts that carry `by`; a package with a stdlib-only
`verify_log.py`; `anora verify` re-running every script at 1e-6. The field audit's 40 searches found no other
tool combining these. On screen: the matching review ("a dataset with undecided keys writes no layer"); the Test
form refusing to run without an expected sign; plain result sentences ("These are associations among districts,
not among people"); code per test with "Python agrees to 1e-6"; the checks chip; the figure presets; the Stata
anchors ("as Stata's vce(cluster)").

**What blocks a stranger.**

| Block | Evidence (26 December 2026) |
|---|---|
| No way in without a terminal | Install is `git clone`, a venv, `pip install -e ".[geo,server,dev]"`, Node 22, `npm ci && npm run build`. Projects come only from the CLI; one server serves one project. |
| A pip install has no map | The wheel holds no front end: "The map is not built yet". |
| The demo gives no result | The seeded demo's one dataset has 5 districts: "No p-value: 5 districts leave 3 residual degrees of freedom, fewer than 10". |
| The result card is a wall | One five-unit OLS: 4,408 px, 73 buttons, 28 selects, about 1,190 words. `ResultCard.tsx`'s two `<details>` (lines 332, 565) collapse no check. Checks that cannot apply refuse only after the click. |
| Unverified surface | 52 commits on 11 December from five parallel builds; the full suite not run since; four views exercised by no check script. |
| No release process | No CI, licence or changelog; no Python lockfile (the two npm lockfiles are tracked); lower-bound pins; version 0.0.1; no `anora --version`. |
| A routine leak | The basemap host receives the area on screen on every load; offline, a permanent "Basemap unavailable" pill. |
| A path leak in packages | `analyses/runs/<id>_<lang>.json` records the program's absolute path, and the package ships it (`/Users/<login>/`). Reruns of generated code sit outside the chain. |
| Misleading ids | `author.py` slugs `git config user.name`: the demo's test is "#claude-1", which reads as AI authorship. |
| Tables need hand edits | Raw names; rows cannot be relabelled, reordered or dropped. |
| No identity | Two marks, no wordmark. `main.tsx` promises a bundled serif "for a figure's words"; no text serif is bundled (KaTeX's maths fonts are) and `figure.ts` sets figures in Helvetica. |

Judgement: a Python and git user reaches a map in 20–40 minutes; a Stata user on a managed Windows laptop most
likely does not. Once a project exists, a CSV reaches a paper table in about ten minutes.

## Fixed constraints

Local-first: data never leaves the machine unless the researcher exports it or grants it to an AI. AI optional and
off by default, on her own key, a grant per kind of access; Anora works fully without it; the AI calls the app's
tools and never computes a result. Deterministic code generation. No causal wording. Nothing invented; fuzzy matches
have no bulk accept, one keystroke per row (PLAN_PHASE_2_3 decision 8). Uploaded datasets stay in gitignored
`build/sources/`, pinned in sources.tsv, never committed (PLAN_PHASE_2_3 decision 7). Every source pinned (URL,
licence, SHA-256). GADM geometry and data never redistributed (VISION.md); whether unit names count is open there
since 2 December (decision 16). macOS and Windows. Parity with the goldens and with Stata and R never loosened. New
statistics only in on-demand checks, never in the logged run (`stats/run.py`). Audience: Rauf and one collaborator
first; installers, onboarding and outside-user polish later (PLAN.md decision 2).

Also fixed: Rauf approved SPEC_NAVIGATION on 11 December 2026 (left rail, option A; the section order; one section
open at a time; a docked column beside the map; a right edge that drags to resize; on narrow screens a bar of the
same seven items). The panel widths were left open (PLAN_NAVIGATION, "Choices the spec left open").

## Who 1.0 is for, and after

| Release | Target | Who | Must manage without help |
|---|---|---|---|
| 0.1 alpha | 28 Feb 2027 | Rauf and the collaborator | Install from a one-page note; run the sample and a study to a package on one branch |
| 0.5 beta | tag 30 Sep 2027; in use Oct 2027–Jan 2028 | One lab (PI, RA, co-author) and one course of up to 30 | Install with no terminal; two people on one project; set and grade a task |
| 1.0 | rc1 15 Feb 2028; release April 2028 (range Jan–Jul 2028) | Applied researchers Rauf does not know | All of the above, plus updates, a manual, a support statement |
| Referee kit | from 0.4 (Aug 2027) | Referees, data editors | `python verify_package.py` (any Python 3, stdlib only, nothing installed); `anora verify` for the reruns, which needs Anora |
| 1.x–2.0 | 2028–2029 | The same, on panel and microdata studies | Panel layers, survey aggregation, a crosswalk library (single crosswalks exist: `anora crosswalk add`) |

PLAN.md decision 2 (26 November) records Rauf's answer as "Rauf and one collaborator first", with installers,
onboarding and outside-user polish later; the specs of 11 December say "an app other researchers use". The alpha
stays inside decision 2. What serves other people (launcher, start screen, New study, Sheet, voice, door B, the
lab and the course) waits on decision 1, asked before P2.

The gates are timed on three people. **Nadia**, a third-year PhD student starting a chapter on a country new to
her: Stata, some QGIS, a managed Windows laptop without admin rights, behind a university proxy. **A PI, her RA
and an R-using co-author** in another time zone, submitting to a journal with an AEA-style data editor. **A
lecturer** with 30 masters students on mixed laptops, some on software WebGL, who today uses GeoDa, then R.

| Moment | Nadia | Lab | Lecturer |
|---|---|---|---|
| First ten minutes | One signed per-user download; reads the sample's result on one screen | PI fills in New study; RA opens it from Recent | Reads the student's view of task 1 |
| First day | Fetches OCHA boundaries through the proxy; drops a census .xlsx; decides each key | RA adds survey and grid files; each verdict carries her `by` | Turns three logged tests into tasks |
| First week | Seals four conjectures, runs the plan, opens the next checks | Co-author pulls the recipes, adds the RA's data bundle; Review shows what moved | Students, told the lecturer sees every try, find their tasks under Test and Hand in under Paper |
| Submission | Relabels rows once; Ready to submit verifies and shows the referee's view | GADM fetched by the package, never shipped | Grades 30 zips by refitting |

## The big moves

### Move 1. A green floor before any new surface (M, January 2027)

**What changes.** `uv.lock` committed (the first Python lockfile) and the full suite run on it on both of Rauf's
machines. uv replaces the plain venv of SPEC_PHASE_0_1 section 2 ("there is no `uv` on Rauf's machine") and the
`pipx install anora` of PLAN.md section 3, so uv must first be installed on both machines. Every view opened by a
script, the four no check script exercises included, on Chromium and on Playwright's WebKit (the macOS webview's
engine; none of the 10 browser check scripts has run there). Linux CI: ruff, `tsc`, `vite build`, `check:classes`,
fast tests, browser checks under SwiftShader on a synthetic project (`tests/synthetic_project.py`) until the sample
exists, then on the sample, and the non-hexagon Pakistan goldens (in the fast set; the hexagon ones carry the `slow`
mark and run with the full suite, on Rauf's machines before each tag and nightly from 0.5) in the private
repository, behind branch protection; the synthetic goldens (Move 9) join when they are recorded, tried in
P1 and due in P4, since they need the sample. A CODEOWNERS line lets only Rauf merge a change to `GOLDEN.sha256` or
`TOLERANCES.json`, if branch protection is available on the private repository (a paid plan, not checked);
otherwise CI turns a parity change red but cannot stop the merge. `npm audit` triaged (13 findings on 26 December). Four S fixes: runs of generated code record the
program's version, not its path, and append a `rerun` event, as workbench runs append `code-run`; a lock file so the
server and a notebook cannot fork the log (`_WRITE` is a thread lock); PLAN.md and the README status updated; the
flaky 8 s hover wait replaced by an event wait.

**Why.** Two rounds of work have no recorded full-suite or browser pass; an installer on unverified surface turns
debt into support load. **Exit:** CI green 7 consecutive days; browser checks 3 of 3 on both engines.

### Move 2. A front door: three doors, a launcher, a finished sample (L, Feb–Sep 2027)

**What changes.** Three doors on one engine. **A**, a wheel with `web/dist` inside, installed by `uv tool install`
(alpha, S). **B**, a Tauri 2 shell with python-build-standalone 3.12 and the locked environment as a sidecar: a
`.dmg` (arm64, x64) and a per-user NSIS `.exe` for Windows (Call: `installMode` currentUser), since a WiX `.msi`
installs per machine and needs admin by default (as far as known; not checked in this session), tested on a
non-admin account on the clean VM (beta, L; a spike starts in P2). **C**, a referee kit: a stdlib
`verify_package.py` in every package (manifest and chain, no Anora needed) and `anora verify` (needs Anora; its
Python rerun needs pandas, numpy and statsmodels, R and Stata reruns their programs; an absent one is SKIP) (0.4,
S–M). The sidecar is a real interpreter, so the five `sys.executable` sites (three run generated Python, one runs
workbench code, one records the interpreter's path) stay valid; PyInstaller is rejected for that reason.

Call, if decision 1 allows: a thin `server/launcher.py` mounts one project app at a time under `/p/<id>/`, so
no route module changes. The base path is a change to SPEC_NAVIGATION, approved on 11 December 2026 (decision 12):
an address copied from today's app (one server, one project, at the root) no longer opens the same view, against
its anti-goal "A link copied from today's app that no longer opens the same view". The front end does change: it calls absolute `/api/...` 127 times in 8 files (97 in
`api.ts`), so it needs one base path, and Vite a `base` (S–M on top of the launcher's M). Fetch and frame build
become cancellable jobs with progress. The shell forces known fixes: settings out of `localStorage` (a Call
replacing SPEC_SETTINGS Call 1, "Settings live in the browser"); a per-launch token instead of the constant
`X-Anora: 1`; save dialogs for 17 download and clipboard sites; port fallback; Monaco's 6.96 MB `ts.worker`
(6,963,120 bytes as built) dropped.

**The sample is a finished study.** Call: a generated made-up country of 4 provinces, 48 districts and about 1,200
hexagons, with a district CSV carrying one misspelt name and one parent spelt differently from the frame, an .xlsx
and a points file, every column labelled "made up for the sample". Call (decision 21): the CSV's inexact keys ship
undecided, so the newcomer's first act is to decide them, and the tests read the .xlsx, whose 48 keys match exactly;
the sample holds no match verdict that no person saw. Parent mapping enters the sample only after P2 and decision
18. Its lesson is few clusters. One regressor with province fixed effects leaves 48 − 2 − 3 = 43 residual df, so the
headline's rule (`few = n - k < ctx.min_df`, 10) prints p; but clustered by province there are 4 clusters, a
clustered OLS takes G − 1 = 3 df (`stats/models.py`, `dfP`), and every t-based p on the plate (clustered and Conley)
rests on t(3). The placebo p is a simulation rank, (1 + #{|t*| ≥ |t|}) / (1 + R) over spatial-noise draws
(`stats/robust.py`, `placebo`), with no t reference. The wild cluster bootstrap has 2⁴ = 16 sign patterns,
enumerated; the all-plus pattern reproduces the data's own t and patterns come in mirror pairs, so its p moves in
steps of 0.125 and never falls below it. It can say the result fails that standard; it cannot give a fine p. The log
says it is generated: every line carries `by: "sample"` and the time `anora demo` ran, under a header "generated by
anora demo; no person did these steps". It holds a sealed plan, six tests (one hidden, one without a p), a table and
a package whose chain verifies; reruns read "not run here" for a language the machine lacks. Course task 1 is
"reproduce Table 1 of the sample"; the same project drives the browser checks. Target, not measured: `anora demo
FOLDER` in 5 s.

**Offline and behind a proxy.** Network errors in one sentence ("Anora could not reach data.humdata.org: no
network, or a proxy blocks it"). `requests` and `httpx` read proxy environment variables but no PAC file, and
trust certifi's bundle, not the OS store, so a TLS-inspecting proxy with an institutional CA fails where the
browser works (as far as known; not tested here). An S item: read the OS proxy settings, PAC included, and trust
the OS store (for example `truststore`). Boundary packs **only for redistributable sources**: OCHA countries whose
HDX record states a licence allowing redistribution, checked per country from `sources.tsv` (each COD-AB dataset
"carries its own licence", SPEC_PHASE_0_1 4.4), and geoBoundaries where `boundaryLicense` allows, if decision 10
admits it as a provider; a GADM project is never packed.

**Why.** Nadia, the RA and the students cannot reach a map without a terminal today, and the first ten minutes
need a result that prints p and teaches a caveat.

### Move 3. The result in three layers, over a check registry (M + M, Mar–May 2027)

**What changes.** The result becomes one object, the plate (see "Screens"), in three layers.

*Layer 1, the headline and its receipt: the logged run, unchanged.* The hypothesis as stated; the estimate with
its interval across a zero hairline; the inference ladder, its first cell named by the logged SE ("clustered",
"robust" or "classical"), then each Conley cutoff, the placebo, the headline p labelled "the largest of these",
and the BH-adjusted p "across 5 distinct hypotheses (6 tests tried, 1 without a p)"; up to three "Read with
care" sentences in a fixed order (decision 20), with "and N more"; the closing line; and a six-line receipt:

```
Receipt  sample-3                      generated by anora demo           log line 9 of 15
  Stated   sign + in p2 of the plan sealed at line 5, before the run at line 9   or: in line 9, with the run
  Plan     planned: p2 of the plan sealed at line 5 (41c0…)              or: exploratory
  Family   1 of 5 distinct hypotheses; BH-adjusted p 0.118               6 tried, 1 hidden, 1 without a p
  Rerun    Python 3.12.3 agrees to 1e-6 · Stata not run here · R not run here   [Run]
  Anchor   not anchored                                                  [Commit and record]
  Data     dataId e342…; 48 of 48 keys exact; 0 confirmed, 0 guessed
  Not shown: that the design identifies anything beyond association; that the source data are right;
  that the hypothesis was not formed after looking at other data.
```

Each line is met, not yet (with the action that meets it), or cannot be met (with the reason). "Verified" is
used only for the chain and reruns, never for a result. A withheld p reads "No p-value · 3 residual degrees of
freedom (needs 10)", not dashes. An unplanned test has no earlier line: its sign and conjecture are in the run's
own line, which the Test form refuses to write without a sign.

*Layer 2, Next checks: up to three on-demand checks, picked by fixed rules on the logged test, never by an
AI.* One table in the code and the methods reference; the first three that fire, in table order.

| Rule on the logged result | Check offered |
|---|---|
| One unit changes the sign | DFBETAS and the leverage plot |
| Clustered, fewer than 30 clusters (Call: 30) | Wild cluster bootstrap, with its resolution ("4 clusters: p in steps of 0.125") |
| Residual Moran's I, p < 0.05 | LM tests for lag and error |
| Outcome 0 or 1 in every unit | Logit refit |
| Counts with variance above twice the mean (Call: 2) | Dispersion test, then negative binomial |

A new logged test is never a next check: the same conjecture at a finer level, or an every-unit run
(`server/analysis_more.py` logs it as a re-run, `maupOf`, counted in BH), sits apart under "New test",
labelled "a new test: counts in BH". Re-running across H3 resolutions waits on ROADMAP #13, Rauf's open decision.

*Layer 3, "All checks (12 apply of 37)", collapsed*, grouped by seven questions as on-screen copy ("Does one
place decide it?", "Is space doing the work?", "Is the inference right?" and four more). A check that cannot
apply is disabled with its reason before the click ("welfare is not 0 or 1 in every district"). Each row carries
its reference ("checked against Stata `logit`, rel 1e-6"). A setting keeps today's flat panel.

**One p rule for checks.** The headline withholds p at 3 residual df while Breusch–Pagan and White print p on the
same five units. Call: a check withholds p below 10 residual degrees of freedom of the fit the check rests on
(n − k, or G − 1 when clustered), with "show anyway"; permutation checks say why theirs differs. Checks are on-demand, so the log and parity are
untouched (decision 2). The headline's n − k rule stays, since changing it would move the logged run and the
goldens clustered by province; a logged test with G − 1 under 10 says so in its first "Read with care" line.

**The registry.** Each check declared once (function, `applies_when`, `suggest_when`, question group, reference
and tolerance, blinding inputs, palette words) generates its route, CLI entry, API method, blinding entry, card
part and methods-reference row. Today each check touches eight places, and a missed blinding entry leaks blinded
data. The palette, fed by it, finds every check ("moran" finds nothing today).

**Why.** One five-unit OLS gives a 4,408-px card; the audits judged that the product lacks selection, not
statistics. **Size:** registry M; plate and drawer M; palette S.

### Move 4. Data in without a terminal (L, Mar–May 2027; two sources Oct 2027–Jan 2028)

**What changes.**
- **One drop zone** on the map and in Data routes each file to the importer in `ingest/` that already exists:
  tables (.csv, .xlsx, .dta), lat/lon points with the DHS displacement choice, rasters, polygons for
  area-weighted interpolation, lines. Today the drop zone refuses .xlsx and sends .tif to the command line.
- **Encodings and separators.** `ingest/table.py` reads UTF-8, refuses UTF-16 and non-UTF-8 bytes with the line
  and the fix, and splits on commas only: a semicolon file reads as one column; decimal-comma cells ("0,81")
  are listed as non-numbers. Call: the preview names the separator and encoding found and offers semicolon,
  tab, decimal comma, Latin-1, Windows-1252 and UTF-16 as named choices, each recorded in the recipe; a file
  that fits none is refused with a reason.
- **Parent mapping, waiting on decision 18.** Measured with `match_one` on the demo's `nt_survey.csv` (added by
  an audit on 26 December): the file spells four parents "West", "East", "Island" and "North"; the frame has
  Westprovinz (P1) and Østprovins (P2), Island in P2, and no province for "North". Four names have no match
  (`how` unmatched), each with one suggestion at 1.00 because the parent contradicts the frame, so the screen
  lists them under "To confirm"; West Uppr's best is West Upper at 0.947; North Hills has none. Mapping the three
  values that have a province makes the four exact by the existing exact-name rule; West Uppr still needs its own
  keystroke, and "North" has nothing to map to. The screen lists every row a mapping turns exact before Enter.
- **Discard and retire.** An import no test used is discarded with one button (today it stays and keeps a dot on
  the rail); its files move to `build/discarded/<date>/`, with Undo. Call: a dataset a logged test used is
  retired, never deleted: hidden from pickers, kept in the recipes (decision 5).
- **The codebook edited in the app** (label, unit, caveat, rate or share); a kept variable records its formula.
- **Dataset health**: keys exact, confirmed, rejected, unmatched; modelled flags; checks; tests made stale by a
  data change (`anora rebuild --plan` already names them).
- **A starter catalog** of two: Call: WorldPop and a second keyless source from VISION.md phase 12's list, named
  once its host, licence and need for a key are checked, each a `catalog/*.toml` with URL, licence and SHA-256,
  fetched through `fetch.py` (decision 10). VIIRS annual night lights wait with ACLED and EOG on keys: they are
  published by the Earth Observation Group, whose downloads need a registered login (VISION.md phase 12: "ACLED/EOG
  need keys"; the login as far as known, not checked in this session). geoBoundaries is not a catalog layer: fetched into an OCHA or
  GADM project it would put a second boundary set beside the first, against PLAN.md decision 8 ("A project uses
  one, never a mix"). A weekly CI canary checks every pinned
  URL, New study's boundary sources included (HDX records are often revised); a changed file ships a new pin and
  the old one stays, "superseded on DATE". Call: ask OCHA and geoBoundaries for archived URLs.

**Why.** Data arrives as .xlsx, lat/lon, .tif and CSVs with semicolons and decimal commas; the importers exist,
the door does not. **Size:** L; drop zone, discard, retire M; encodings S; parent mapping S; sources M.

### Move 5. The map follows the work and works offline (M, Mar–May 2027)

**What changes.** Four rules, each a check in `verify*.cjs`: the map shows the open column's subject (Explore at
districts draws districts and the variable in focus; a result draws its outcome, with a residuals toggle; the
header reads "Following: sample-3 / welfare", with a pin to stop); it refits to the space the column leaves; a plain
map is designed (a faint graticule, the coast in heavier ink, "Basemap: none" in the footer, no pill);
selection is an outline, never a fill. Call: a bundled Natural Earth basemap is the default; OpenFreeMap is an
opt-in that says "Tile requests show the area on screen to the tile host" (decision 11).

**The network ledger.** Settings, "What left this machine": every request Anora makes or permits, with host,
time, bytes and the action that caused it. In door A the browser, not the server, fetches tiles, so every
served page carries a Content-Security-Policy (`connect-src` and `img-src` `'self'` plus opted-in hosts); door B
enforces it in the shell. Stata and R reruns are listed as "may use the network". The generated R script
installs sandwich and lmtest when absent (`codegen/r.py`, line 32); the line stays, since generated code must
equal the viewer's text (`tests/parity/test_codegen_text.py`), but when Anora runs R itself it checks for both
and asks first. No project content in the ledger. A CI test: with the bundled basemap and no grant, opening the
sample, running a test and exporting contacts no host but 127.0.0.1, with R's packages present and absent.

**Software WebGL.** Under SwiftShader on Rauf's Windows laptop (`docs/findings/windows_first_run.md`): India pan
1,500 ms per frame (p90 1,567); Pakistan hover 7,810–8,446 ms; a phone tap to select 6,576 ms. Call: when the
renderer reports a software device, hexagons start off and units are drawn as outlines, with one line saying
why; Browse stays the text alternative. A budget row (Move 9) and a troubleshooting entry.

**Why.** Today the map shows provinces with "Data None" while the reader works at districts, and the study area
goes to a tile host on every load. **Size:** M.

### Move 6. Paper that is ready for the paper, and Ready to submit (M, Jun–Aug 2027)

**What changes.**
- **A table composer** (see "Screens"): rename, reorder and omit rows; labels in tracked `paper/labels.toml`;
  one Export and one Copy, each with an aria-label; only outputs the ticked tests allow.
- **Initials in new ids** ("rn-4"), asked once, before the first test is logged if none is set,
  longer if the slug is taken under another `by`; logged ids never change (decision 4).
- **Counts that explain themselves**: "a test without a p joins no BH family" beside "0 distinct hypotheses".
- **The paper anchors its log.** The methods paragraph ends "Analysed with Anora 1.0.2. The analysis log has 15
  lines; its last hash is d63895f9…; the replication package verifies it", and `numbers.tex` gains
  `\anoraLogHash`, `\anoraLogLines` and `\anoraVersion`. A chain badge ("15 lines · not anchored") offers
  "Commit and record" and a `mailto:` link through her own mail program; each anchor is an appended `anchored`
  event. Only the hash leaves, by her hand. A `CITATION.cff` gives the software citation data editors ask for.
- **Ready to submit**: build the package, run `verify_package.py` and `anora verify` on it in a clean folder in
  every language installed, then write a deterministic referee's report from the next-check rules and the
  README's "not recorded" sections ("Table 1, column (2) is exploratory; the methods paragraph says so"; "R was
  not run here"). No AI writes it. The package README says what to do when a pinned source no longer matches
  upstream: the check prints both hashes, and the reader asks the authors for the pinned file.
- **Figures** previewed at true size, with their log id in the file metadata.

**Why.** Every table is edited by hand after export today, which breaks the log-to-paper link that is the product's
claim. **Size:** M; Ready to submit M after the registry.

### Move 7. Three people, one project, and a course (M + M, Jun–Aug 2027; in use from October; the course if decision 1 allows)

**What changes for the lab.** No accounts and no server. Git carries recipes, verdicts, log and paper, not data:
datasets live in gitignored `build/sources/` (PLAN_PHASE_2_3 decision 7), so a co-author who pulls cannot rebuild.
Call: a **data bundle** (decision 19): `anora bundle` zips the files under `build/sources/datasets/` with their
sources.tsv rows, carried by the researcher's own means; `anora bundle add` checks each SHA-256 against sources.tsv
and refuses a mismatch. Boundary files never enter a bundle. Restricted data travel only under the researcher's own
data agreement.

Call: logs merge by **a merge line with two parents** (decision 6). Re-chaining one side changes every hash on
it, so any anchor from that branch stops verifying; two parents keep every hash ever written. Both sides are
appended unchanged after the common prefix; the merge line names both heads and records BH family sizes before
and after. A git merge driver refuses, in one sentence, a rewritten prefix or two plan seals, and records an
alias, never a rename, when one author wrote the same id on two machines. **Review** becomes the page after a
pull: new verdicts by person, new tests, hidden tests struck through, every adjusted p the merge moved ("sample-3:
0.118 before, 0.141 after; 1 test by sk joined the family"). An R-using co-author sees R first in code views.

**Backups, and if the chain breaks.** The Study home says: back up the project folder, `build/sources/`
included; git holds the recipes, not the data. `anora log verify` names the first broken line and why. A crash
mid-write leaves a torn last line with no hash: Call: `anora log repair` moves only that line to
`analyses/log.torn-<date>.jsonl`. Conflict markers or an edited line: restore from the last commit and merge
again with the driver. New projects already carry `.gitattributes` `* text=auto eol=lf`, so git does not add
CRLF. Nothing in Anora rewrites a chained line. A troubleshooting page covers each case.

**What changes for the course, if decision 1 allows** (it serves people beyond Rauf and the collaborator, PLAN.md
decision 2). A Course tab: tasks from logged tests, the students' sheet, and Grade, which
refits each zip's answer on the course data, running no student code (as `course.py` does). Call: students work
in the rail as SPEC_NAVIGATION approved it, its seven sections always on screen and in their order: their tasks
sit under Test and Hand in under Paper; Hand in verifies the zip first. **The forking-paths lab**: an exercise on the
sample with a planted null; the debrief shows, per student, the tries before the first p below 0.05, what BH
made of it, and the class's spec curve, from the students' chained logs. The task sheet tells students before
they start that the lecturer sees every try, hidden ones included; the same sentence sits beside Hide.

**Why.** The co-author story has waited on the merge decision since 2 December; a course puts up to 30
first-time users through install in one week. **Size:** merge M; bundle S; course M; lab S–M.

### Move 8. Design direction: a research sheet, measured (M, Jun–Aug 2027, if decision 1 allows)

The deliverables are print artefacts; the chrome should look like them. Today one azure does five jobs,
including Explore's histogram beside an amber map palette, and the type scale stops at 20 px.

**Identity and tokens.** Call: "Sheet", the survey-sheet palette of `design/gemini/00_style_block.md` over the
measured Modern structure; token
names, radii, motion, data palettes and status colours stay. The survey sheet as drafted fails: ochre #C8862A is
2.75:1 on paper #F6F3EC, too low for text, and 1.32:1 from `--data-1` #dc9f4c, so it vanishes into amber data.

| Token | Modern | Sheet | Measured pair (WCAG 2.x) |
|---|---|---|---|
| `--surface` | #ffffff | #FBFAF6 | — |
| `--bg` (desk) | #e9ecf0 | #EFEBE2 | — |
| `--text` (ink) | #0f1216 | #1B2430 | on #FBFAF6: 14.99:1 |
| `--text-muted` | #5b6372 | kept | on #FBFAF6: 5.79:1 |
| `--border-control` | #8a93a2 | #7D8594 | on #FBFAF6: 3.56:1 |
| `--accent` (pencil blue: selection, focus, links) | #0b62d6 | kept | on #FBFAF6: 5.39:1 |
| `--primary` (new: primary button) | the accent | ink | white label on ink: 15.65:1 |
| `--seal` (new: recorded) | — | #C8862A fill with ink text; #8A5A12 as text | ink on #C8862A: 5.14:1; #8A5A12 on #FBFAF6: 5.66:1 |

Three colour rules, each a test. **Pencil blue never prints**: a unit test renders every export kind and fails if
`--accent` appears. **Ochre means recorded**: a sealed plan, a logged id, an anchored chain, a pinned SHA-256, a
confirmed verdict; never on the map. **The map's colours belong to the data**, except the selection outline.

**The mark.** A hexagon divided in the H3 aperture-7 pattern (a centre cell and six around it), ink outlines, the
centre ochre: the grid the frame is built on, each parent covering about seven children. At 16 px it is a
hexagon with an ochre centre. Drawn as SVG code, so no image-licence question; icons are rendered from it. The
wordmark "Anora" heads the rail and the start screen.

**Type.** Geist for every control, label, table head and count, with tabular figures; mono for code and hashes.
Call: bundle Source Serif 4 (SIL OFL) for what is read and cited: the hypothesis (italic), verdict sentences,
the methods paragraph, sheet titles, exported figures; size unmeasured (estimated 400 KB): decision 12. The scale
gains 24 px sheet titles and a 32 px headline number.

**Layout.** The ruled three zones stay. Call (decision 12), a change to an approved design: SPEC_NAVIGATION's
header ("the title, the facts, the checks chip, search and the theme") and PLAN_NAVIGATION's full-width toolbar
(levels, find, data on the map, copy link, figure) become one 44 px line: level, find, the data on the map as
"Following" (Move 5), checks chip, chain badge, copy link, figure, palette (the header's search today, ⌘K). The study's title
and facts move to the head of the rail, under the wordmark; the theme moves to Settings and the palette. Call
(decision 12), also a change to an approved design: Data and the other sections snap to 420 or 720 px, replacing
the drag-resize of SPEC_NAVIGATION, approved on 11 December (PLAN_NAVIGATION's defaults are 420 px for Data, 720 px
for the others and 60vw for Code); Code keeps its opening width of 60% of the window and its whole-width button.
Focus rings on `:focus-visible` only.

**Voice: the fact first, the reason one click away.** At most one sentence before a form's first control, the rest
behind an inline "Why"; every refusal says what would make it possible ("Cannot run: state the expected sign of
clinics"); Stata's words where Stata users look; counts agree or say why; disabled tabs drawn disabled. The Test
form's 60-word preamble becomes "Every run is logged and counted. Why".

**Progressive disclosure.** Explore becomes six questions (distribution, association, clustering, inequality,
groups, summary scales), the 7 local statistics x 5 neighbour rules inside clustering with one default. Settings'
120 raw tokens move under "Advanced: your CSS"; exports ignore user CSS (Call). Empty states draw the study's
outline with one sentence and one button. Call (decision 12), a change to an approved design: the phone is a reader
(plate, log, map, Review), in place of SPEC_NAVIGATION's bar of the same seven items on narrow screens.

**Gate.** Plate parts A–E fit the first screen at 1440 x 900; axe finds nothing serious, light and dark, phone and
desktop; a manual pass with VoiceOver and NVDA on the plate and the matching review; Browse one key away as the
map's text alternative; Windows High Contrast (`forced-colors`) on the clean VM; motion instant under
`prefers-reduced-motion`; no export contains `--accent`; every pair recorded in `tokens.css`; `--div-3` (1.15:1)
decided (ROADMAP open decision 1). The skin must not ship alone: on today's density it would still overwhelm.
**Size:** M.

### Move 9. Releases: signed, rebuilt from their tags, with a parity receipt (S to set up, then every release)

**What changes.** SemVer, 0.x while formats may change; `anora --version` and an About box with version, commit,
lock hash and parity-receipt date; a CHANGELOG and tags. Two channels: beta and stable (a minor in January and
August, before each semester). Every 1.x opens every earlier 1.x project, tested on fixture projects saved by
each release; a format change ships a converter that keeps the old copy.

**Format changes before 1.0**, the only exceptions to the freeze. `read_log` folds only `hide` events and
`verify_log.py` checks every line's hash and `prev` whatever its kind, so new events in a linear log stay
readable and verifiable by older builds.

| Addition | Where | Phase | An older build | Checker |
|---|---|---|---|---|
| `rerun` event | `analyses/log.jsonl` | P0 | ignores it | v2 verifies |
| "opened by Anora X (commit, lock hash)", written with the first line a new version appends, never on open | log | P1 | ignores it | v2 verifies |
| `anchored` event | log | P3 | ignores it | v2 verifies |
| merge line with two parents; id aliases | log | P3 | opens read-only | v3 only (`verify_log.py` v3, PLAN_1_0 MERGE: a v2 checker takes only a linear `prev`); a merge raises `format_version` to 2 |
| separator and encoding choices in `[source]` | `recipes/<key>.toml` | P2 | drops the fields (`read_recipe` keeps only the keys it knows), so its rebuild reads comma and UTF-8 and refuses the file or lists decimal-comma cells as non-numbers | — |
| a retired dataset's flag | `recipes/retired.tsv` (Rauf, 26 December 2026: a separate list, so the recipe's bytes, the data id, do not change) | P2 | ignores it: the dataset shows in pickers again | — |
| a kept variable's formula in its codebook | `[[columns]]` of `recipes/<key>.toml` | P2 | drops it (`codebook_entry` keeps only known fields); the values are unchanged | — |
| `paper/labels.toml` | project | P3 | ignores it | — |
| `catalog/*.toml` | project | P5 | ignores it | — |
| `check-viewed` event (decision 7) | log | P5, during the beta | ignores it | v2 verifies |

Downgrade rule: the first merge raises `format_version` from 1 to 2, and panels (1.x–2.0) take 3; a build that
knows only 1 opens the project read-only and names the version needed. Today's code cannot: `project.py` line 361
raises `ProjectError` on any other `format_version`, so read-only open of a newer format is built in P1 and every
shipped build has it. Each package ships its own checker, so a merged project's carries v3.

**Gates.** Every push: the Move 1 set, axe and the privacy test. Nightly: the full suite with R on macOS and Windows
runners; the Pakistan and India runs and budgets on a self-hosted GPU machine; the Pakistan goldens on the private
mirror. Each tag: Stata parity on Rauf's machine and an install on fresh macOS and Windows VMs. The Windows VM also
checks a non-admin account, a non-ASCII user folder (`C:\Users\Müller`), a git project in a OneDrive-synced
Documents folder, a path over 260 characters, Defender and SmartScreen on the installer and the sidecar
`python.exe`, a fetch through the proxy, and Stata detection, which today checks `$ANORA_STATA`, one fixed macOS
StataNow path, one fixed Windows path (`StataNow19/StataMP-64.exe`, `external.py` line 26) and `stata-mp` or
`StataMP-64` on PATH, and widens to Stata 16–19, MP, SE and BE.

| Budget (fails the nightly) | Machine, project | Measured today | Budget |
|---|---|---|---|
| Server ready (`anora open` to first answer) | Linux, warm disk, Testland | 1.47 s | 3 s |
| First idle map | Rauf's Windows laptop, D3D11 GPU, India | 1.59 s | 2 s |
| Click to selection | same, India | 64 ms | 100 ms |
| Pan p90, res 5 | same, India | 17 ms | 20 ms |
| First idle map; click, software WebGL | same laptop, SwiftShader, India: 3,951 ms; 762 ms; sample not measured | — | Call: 5 s; 1 s on the sample, with the fallback |
| Sample built offline (`anora demo`); fresh machine to first map | clean VMs, sample | not measured | 5 s; 10 min |
| Installer | Linux site-packages gzipped: 228 MB | not measured | 300 MB |

**Where the goldens run, and the parity receipt.** The Pakistan goldens embed data from many publishers, 21
indicators non-commercial and most of the rest with no open licence stated (`tests/parity/pakistan/README.md`:
"this folder must not be made public as it is"). Call: they run on a private
mirror's CI and on Rauf's machine, visible to Rauf and the collaborator. The public repository carries
synthetic-data goldens, and public CI runs those. They need a recorder that does not exist yet (S–M):
`tools/goldens/make_goldens.cjs` today opens only the Shrines viewer page
(`tests/parity/pakistan/source/viewer_index.html`) on its embedded Pakistan data and writes only to
`tests/parity/pakistan/golden/`. The reference implementation stays the Shrines viewer, on a private copy of the
page with the sample's tables embedded, never Anora's own output; the Stata and R reruns run on Rauf's machine, as
for Pakistan. Whether the page takes a made-up country of three levels is not measured; if it does not, Call: public
CI runs the `tests/unit` reference fixtures whose licences allow publication and no goldens, and Rauf rules on the
route (decision 9). `PARITY.md` is committed, the running record of every parity change, and each tag's parity
receipt adds a row to it (Rauf's ruling of 26 December 2026). The receipt holds every golden and fixture, its
tolerance, numpy and scipy and the BLAS build, the Stata and R versions, and whether a stranger can reproduce the
row (synthetic goldens yes; `tests/unit` fixtures where licences allow, unmeasured; Pakistan goldens no). The
largest difference this build produced joins the receipt at 1.0, since it needs a recording hook in
`tests/goldens.py`; earlier receipts omit it. The **methods
reference** is generated from the registry and fixtures and replaces the README's 1,250-word estimator paragraph.

**Docs and support.** A user manual apart from `docs/` (install, first study with and without network or behind a
proxy, the six sections, licences and GADM, what leaves this machine, backups, uninstall, troubleshooting); Call:
MkDocs, shipped in the app. A log file from 0.1. "Save a problem report" holds versions, platform, GPU, the
ledger and recent log lines, redacted: the home folder becomes `~`, the project folder `<project>`, and dataset,
variable, unit and file names are removed; it is shown in full before saving, and the public tracker asks for
no project details. Wrong-number reports acknowledged in 2 working days, others in 7, best effort.

**Where Anora keeps state, and uninstall.** Uninstall never touches a project folder.

| State | Where | Removed by |
|---|---|---|
| AI settings and key (`ai.json`, 0600), grants (`ai_grants.json`) | `%APPDATA%\anora\`; `~/Library/Application Support/anora/` | About, "Remove Anora's settings", also offered by the Windows uninstaller |
| Settings | today `localStorage`, per origin (so per port); Call, replacing SPEC_SETTINGS Call 1 ("Settings live in the browser"): from P3 a file in the same folder | the same button |
| Key from P3; app log and ledger | Call, replacing SPEC_WORKBENCH Call 10 (the settings folder or an environment variable): Keychain or Credential Manager; Call: `logs/` in the same folder | the same button |
| Boundary downloads | each project's `build/sources/`; a shared cache only where `ANORA_CACHE_DIR` is set | deleting the folder |
| Webview data | Tauri's app data folders; paths confirmed on the first build | the Windows uninstaller; on macOS, the manual |

**Licences, repository, signing.** The Pakistan fixtures embed restricted data and are in the history. Call:
Apache-2.0 from a new public repository made from a clean tree (decision 9); `git filter-repo` is rejected because
it changes every hash. Each installer carries `THIRD_PARTY_NOTICES` and an SBOM: GDAL, PROJ,
python-build-standalone, Monaco, deck.gl, KaTeX and its fonts, Geist and, if bundled, Source Serif 4 (both OFL).
Apple notarisation in CI (a paid Apple developer membership); Windows cloud signing or an OV certificate; prices not
checked.

**The AI ships as Preview**, off and frozen at its nine grant kinds and 23 tools. Kinds 6 and 7 let it write and
run code under `code/`, the output sent to the provider (`ai/grants.py`). Exit test: a recorded session against
both providers exercises every grant and refusal and shows that no kind-7 output enters a result, the log as a
test, or Paper without a logged test; its runs appear only as `code-run` events, disclosed outside BH.

## Screens

The screens show the sample, its numbers illustrative, except the data desk, which shows the demo as measured.

**Start screen ("the shelf").**

```
┌────────────────────────────────────────────────────────────────────────────┐
│ ⬡ Anora                                          1.0.2 · Check for updates │
│  Open the sample        ┌─────────────┐ ┌─────────────┐ ┌─────────────┐    │
│  New study              │ (outline of │ │ (outline of │ │ Not found   │    │
│  Open a folder          │  Pakistan)  │ │  the sample)│ │ at D:\old\… │    │
│  Verify a package       │ Shrines PK  │ │ Sample      │ │ [Locate]    │    │
│                         │ OCHA · not  │ │ made up · 6 │ │ Thesis ch.2 │    │
│                         │ anchored    │ │ tests       │ │             │    │
│                         └─────────────┘ └─────────────┘ └─────────────┘    │
└────────────────────────────────────────────────────────────────────────────┘
```

Each card draws its own study area. First run asks once for the theme and whether updates may be checked;
initials are asked before the first test is logged, if none is set; nothing about AI appears until AI is opened.

**New study.** Four steps on one page, each collapsing to a line when done:

```
 1 Where     Pakistan (PAK) · OCHA COD-AB (HDX record kept)              [change]
 2 Parts     ☑ all rows · label: "Pakistan" (your label)                 [change]
 3 Hexagons  resolution 5 · cell count and draw cost shown before choosing
 4 Build     ███████████░░ 41.2 of 52.0 MB · SHA-256 · 7 checks appear as measured
```

Step 1 offers OCHA, GADM ("fetched on this computer, never shared"), geoBoundaries (1.1, if decision 10) or own
files, which come first offline, with a picker per level for the id, name and parent columns. Nothing is dropped by
default.

**Study home.** Data opens here once a dataset exists: the frame (source, licence, whether it may travel, checks),
each dataset's health line, the log, stale tests ("sample-3 ran on data changed since"), the chain badge, and "Back
up this folder: git holds the recipes, not the data".

**The data desk.** The importer, separator and encoding the drop zone used; the existing preview and columns;
then Match, with the parent-mapping rows if decision 18 allows:

```
 Keys in the file 6 · Exact 0 · To confirm 5 · Unmatched 1 · To decide 6
 The parent column has 4 values the frame does not: "West", "East", "Island", "North".
 Map "West" → "Westprovinz"?    turns exact: West Lower           [Enter: map, recorded as yours] [x: no]
 Map "East" → "Østprovins"?     turns exact: EAST LOWER, East Upper
 Map "Island" → "Østprovins"?   turns exact: Island
 "North": no province in the frame to map it to
 West Uppr → West Upper (Westprovinz)  0.947                       [Enter confirms]  [x leaves it out]
 North Hills: no unit near this name                                [x leaves it out]
```

**A result (the plate).**

```
┌─ Test sample-3 ───────────────────────────────────────── [sample-3 · 9f3e…c1]┐
│ A  Districts with more clinics have higher welfare.           (serif italic) │
│    stated before the run · sign of clinics + · 48 districts · OLS,           │
│    province fixed effects, clustered by province (4) · made up for the sample│
│    Planned (p2 of the plan sealed at log line 5, 41c0…)                      │
│ B  0.214   ├───────●───────┤ 95% 0.03 to 0.40         +, as expected         │
│ C  clustered .035 │ Conley 50 km .038 │ 100 .041 │ 200 .046 │ 500 .047 │     │
│    placebo .012 · headline p 0.047 (the largest of these)                    │
│    BH 0.118 across 5 distinct hypotheses                                     │
│ D  Read with care · 4 clusters: the clustered and Conley p-values use t      │
│                     with 3 degrees of freedom; the placebo p is a rank       │
│                   · Residual Moran's I 0.18 (p 0.03).                        │
│ E  Next checks  [Wild cluster bootstrap: 4 clusters, p in steps of 0.125]    │
│                 [LM tests: Moran's I]                                        │
│    These are associations among districts, not among people.                 │
│    Receipt (six lines)                                  [Map: outcome|resid.]│
│ ▸ All checks (12 apply of 37)                                                │
│   Code: Python ✓ 1e-6 · Stata not run here · R not run here [Run] [Save plate]│
└──────────────────────────────────────────────────────────────────────────────┘
```

"Save the plate" writes a one-page PDF or PNG of A–D, a map inset and the receipt. The hypothesis above the
number, the caveats, "Exploratory" where it applies and the closing line cannot be removed.

**The paper and replication view.**

```
┌─ Paper ─────────────────────────────────────────────────────────────────────┐
│ Tables [Main results ▾]  ☑ sample-3 ☑ sample-4 ☐ sample-5  [Export ▾][Copy]  │
│  Clinics per 10,000 ✎      0.214     0.151      ← live booktabs preview      │
│                           (0.058)   (0.095)       drag to reorder, untick    │
│  Province fixed effects    Yes       Yes          to omit                    │
│  Note: (1) sample-3, (2) sample-4. BH across 5 distinct hypotheses (6 tried).│
│ Figures · numbers.tex · Methods paragraph · What was tried                   │
│ Ready to submit [Build and verify]                                           │
│  ✓ manifest ✓ chain 15 lines ✓ plan seal ✓ Python 2/2 – Stata, R not found   │
│  Referee's view: Table 1 col (2) is exploratory; the methods paragraph says so│
└─────────────────────────────────────────────────────────────────────────────┘
```

## What to cut, freeze or hide

**Freeze until 1.0.** New statistics, logged or on-demand; afterwards a check enters only through the registry with
a fixture. The logged core: `stats/run.py`, the spec's shape (one FE level, one cluster, OLS or Poisson), the 24
Pakistan specifications and their goldens. One exemption by name: if Rauf rules on leverage 1 (decision 17), the
four goldens it moves (ols_district_fe_province, ols_tehsil_fe_province_cl_district, ols_tehsil_fe_district,
poisson_district_fe_province) are re-recorded once, with a new `GOLDEN.sha256` and a `PARITY.md` entry naming
the ruling; no other golden changes before 1.0. Formats (`format_version = 1`, log v2), except Move 9's table.
The rail's order. The AI's grants and tools.

**Hide, one click away.** Checks that cannot apply (disabled, with reason); the flat panel (a setting); raw tokens;
read-only project files; header internals; Paper outputs the ticked tests do not allow.

**Cut.** Paper's duplicate button rows; "Composite" from the header (to Explore as "Combine two columns"); the
basemap pill; one of two marks; the README's estimator paragraph; DuckDB from PLAN.md.

**Dropped from the drafts because they broke a fixed decision.** A one-press "confirm the 5 identical names"
(bulk accept, against PLAN_PHASE_2_3 decision 8; parent mapping is decision 18, not a way round it). Download
and course packs holding GADM files. A logged logit, IV or spatial model and two-way FE "in the spec and log"
for 1.x and 2.0 (now decision 13). Anora's version in each logged test line (replaced by the appended event).

**Deferred past 1.0.** A thesis line (each January stable supported three years, so a 2031 referee reproduces a
2028 thesis to the bit; decide at 1.1); ERRATA.toml with `anora doctor`; a self-checking `index.html` in each
package; referee request files; `anora trace paper.tex`; generators for cited checks; `anora selftest`; pinned
notes; per-project PMTiles; catalog sources beyond two; a public time-stamp authority. Cut outright: a reveal
animation. "Copy citation" becomes `CITATION.cff` and the version in the methods paragraph.

**Not cut, though tempting.** The matching review, the chain, the seal and blinding, three-language code with
re-runs, referee mode. A referee's check of a package rests on each of them.

## The release train

**Green floor, 4–29 January 2027.** Move 1. *Gate:* CI green 7 days; browser checks 3 of 3 on both engines; the
suite passes on the lock on both machines; the path fix and lock file merged.

**0.1 alpha, by 28 February 2027.** Door A; version, changelog, tags; `anora demo` with the finished sample; port
fallback; one-sentence network errors; Stata and R detection; log file; initials; the BH-count reason;
`:focus-visible`; read-only open of a newer project format. *Gate:* the collaborator installs from a one-page note
alone and reads the sample's result card (today's; the plate is 0.3) within 10 minutes, times in `docs/findings/`; a
parity receipt; Rauf and the collaborator each carry a study to a package on one branch only (the merge driver
arrives in 0.4); no open bug that loses or rewrites project data.

**0.2–0.3, March–May 2027.** Move 3, Move 4 without the catalog, Move 5; the launcher, start screen and New study
if decision 1 allows; the door B spike. *Gate:* every view checked on both engines.

**0.4, June–August 2027.** Move 6; Move 7's merge, Review and bundle; door C; Move 7's course, tasks in the rail
and forking-paths lab, and Move 8, if decision 1 allows; settings file, per-launch token,
keychain. *Gate:* a CI test merges two branches of the sample with every old hash still verifying.

**0.5 beta, tagged 30 September 2027, judged 31 January 2028.** Door B with the per-user installer, signing, the
manual, the nightly matrix, the licence and public repository; then a lab from October and an autumn course.
*Gate:* at least 10 people on at least 5 machines (both systems; one without admin rights, one on software
WebGL, one behind a proxy) finish course task 1 in under 30 minutes each with no terminal; a three-person lab
merges two logs with the chain intact; the privacy and clean-VM tests pass on the tag; every report triaged in
its stated time.

**Slip rule.** The course is the gate, not the date. If 0.5 is not tagged by 31 October 2027, the autumn course
runs on door A with an install session and does not count; the beta is judged on a January–March 2028 course;
rc1 moves to May 2028, 1.0 to July 2028, 1.1 to January 2029 and 1.2 to August 2029. The date moves for a gate,
never for a feature; what is not done at rc1 moves to 1.1.

**1.0, rc1 15 February 2028, release April 2028 (Call).** Updater (manual; automatic opt-in), support statement,
parity receipt on every tag, the design gate. *Gate:* eight weeks from rc1 with no open bug that gives a wrong
number, loses data or blocks install; budgets met; fresh machine to the sample's first result under 10 minutes
online from the download page and 3 offline from opening an installer already on the machine, to one's own OCHA
country with a matched dataset under 30; a table into Overleaf with no hand edit; every artefact signed and rebuilt
from its tag; and **the stranger test**: someone who has never seen Anora, on a clean machine running the other
system, verifies a real study's package with the referee kit alone, Python and R matched to 1e-6 (Stata if the
volunteer has it), nobody helping, the session filed. Call: a study whose every source a stranger can fetch; Rauf's
Pakistan data include sources with no open licence stated (128 PBS indicators) or their own terms of use (46 DHS),
so with it the volunteer
first obtains access under each source's terms. If Anora cannot carry a real study to a package a stranger verifies,
it is not 1.0.

## Build order

| Phase | Target | What | Size | Needs from Rauf |
|---|---|---|---|---|
| P0 Green floor | Jan 2027 | Move 1 | M | Actions minutes; the laptop on a charger once |
| P1 0.1 alpha | Feb 2027 | Door A, sample, first-run fixes, initials, version, read-only open of a newer format; a first try at synthetic goldens | M | Decisions 1, 4, 16, 17, 18, 21; the collaborator's username and Stata/R versions |
| P2 0.2–0.3 | Mar–May 2027 | Registry, plate, p rule, palette; drop zone, encodings, parent mapping (if 18), discard, retire, codebook; map follows, basemap, ledger and CSP, WebGL fallback, proxy; door B spike; launcher, start screen, New study (if 1) | L + M | Decisions 2, 3, 5, 11, 20 |
| P3 0.4 | Jun–Aug 2027 | Composer, anchors, Ready to submit, door C; merge, Review, bundle; course, tasks in the rail, lab (if 1); Sheet, mark, serif, voice (if 1); settings file, token, keychain | L + L | Decisions 6, 12, 19 |
| P4 0.5 beta | Sep 2027 | Door B, signing, manual, nightly matrix, licence, public repository, synthetic goldens | L | Decisions 8, 9 |
| P5 Beta in use | Oct 2027–Jan 2028 | Fixes, two sources, methods reference, format fixtures, budgets, screen-reader and High Contrast passes | L | Decisions 7, 10; a course |
| P6 1.0 | Feb–Apr 2028 | Updater, support statement, parity receipts, the stranger test | M | Decision 15 |
| 1.1 | Aug 2028 (Jan 2029 if 1.0 slips) | geoBoundaries in New study (if decision 10); per-project PMTiles; two more catalog sources; pinned notes | L | — |
| 1.2 | Jan 2029 (Aug 2029 if 1.0 slips) | Absorbed FE held bit for bit to the dummy path on every golden; the cell cap applied | L | Cell cap |
| 1.x–2.0 | 2028–2029 | (unit, period) data layers with a converter to format 3 (format 2 is the first merge's); two-way FE and event studies as on-demand checks held to `did`, `fixest`, `csdid`; spatial RD as a check held to `rdrobust`; survey aggregation; a crosswalk library | XL | Decision 13 |

**Effort.** The phase sizes (five L and four M, P0–P6) sum to about 6–13 months of part-time work for two people (Rauf and the
collaborator) with AI-assisted
builds, the beta's months in use being calendar time. The Tauri, WebKit and signing unknowns (L each, up to about
6 months together) sit on the beta's critical path. 1.0 lands 12–18 months from January 2027, between January
and July 2028; this train targets April 2028. The 0.5 tag moves first, because door B depends on all three.

## Decisions for Rauf

Each goes to him as two or three options with a recommendation, as he has decided so far.

1. **Audience for 2027.** PLAN.md decision 2 stands until he rules. Call: one collaborator through the alpha, a
   lab and a course in the beta, strangers at 1.0. The alternative keeps 2027 to the two of them and moves P4–P6
   a year. Asked before P2, where outside-user polish starts.
   **Rauf (26 December 2026): widen in stages: the collaborator through the alpha, a lab and a course in the beta, strangers at 1.0; outside-user polish starts in 0.2.**
   **Rauf (26 December 2026): the launcher, start screen and New study start in 0.2.**
2. **p rule for on-demand checks at few df.** Call: withhold below 10 residual degrees of freedom of the fit the
   check rests on (n − k, or G − 1 when clustered), with "show anyway". The headline rule stays; a clustered test with
   G − 1 under 10 says so first under "Read with care".
   **Rauf (26 December 2026): withhold below 10 residual df of the fit the check rests on, with "show anyway".**
3. **Next-check thresholds.** Call: fewer than 30 clusters; variance above twice the mean; no logged re-run.
   **Rauf (26 December 2026): as called: fewer than 30 clusters; variance above twice the mean; no logged rerun; on-demand checks only, a new logged test apart under "New test, counts in BH".**
4. **Initials in new ids.** Call: yes, asked once, before the first test is logged; logged ids never change.
   **Rauf (26 December 2026): initials, asked once; logged ids never change.**
5. **Removing data.** Call: discard an unused import, with Undo; retire, never delete, a dataset a test used.
   **Rauf (26 December 2026): discard an unused import with Undo; retire, never delete, a dataset a test used.**
6. **Merging logs** (open since 2 December). Call: a merge line with two parents; the driver refuses rewritten
   prefixes and double seals. Built in P3, so the alpha gate is one branch.
   **Rauf (26 December 2026): as called: a merge line with two parents; the driver refuses a rewritten prefix or two plan seals and records aliases; `format_version` 1 to 2 at the first merge, a build that knows only 1 opening read-only.**
7. **Whether opening a check is recorded.** A `check-viewed` event (name, test, parameters, the result's SHA-256; no
   statistic, no BH change), counted under "Checks", not "Tries". Call: yes, in P5, during the beta. It changes what
   researchers feel watched doing; decide it knowingly.
8. **Tauri with python-build-standalone, a per-user Windows installer, and paying for signing.** Call: yes to all
   three before the beta.
9. **Licence, public repository and goldens.** Call: Apache-2.0 from a clean-tree public repository; Pakistan
   goldens on a private mirror and Rauf's machine; public CI on synthetic goldens.
10. **First catalog sources, and geoBoundaries.** Call: WorldPop and a second keyless source from VISION.md phase
    12's list, named once its host, licence and need for a key are checked; ACLED and EOG, VIIRS annual with it,
    wait on keys.
    geoBoundaries as a third boundary provider in New study (1.1) changes PLAN.md decision 8 ("GADM and OCHA
    COD-AB, both built in ... A project uses one, never a mix"); Call: a provider a project is built on, never a
    catalog layer in another provider's project.
11. **Basemap default.** Call: bundled Natural Earth; OpenFreeMap opt-in, in the ledger and the CSP.
   **Rauf (26 December 2026): a bundled offline basemap by default; OpenFreeMap opt-in, in the ledger.**
12. **Identity and layout.** Call: Sheet and the seven-cell mark, chosen from three screenshots of one result
    (Modern, Sheet, survey sheet as drafted); and Source Serif 4 as a new dependency for text that is read and
    cited. Four Calls change SPEC_NAVIGATION, which he approved on 11 December: its header and PLAN_NAVIGATION's
    toolbar become one 44 px line (level, find, "Following", checks chip, chain badge, copy link, figure,
    palette), the study's title and facts moving to the head of the rail and the theme to Settings and the
    palette; Data and the other sections snap to 420 or 720 px in place of its drag-resize, while Code keeps its
    60% opening width and its whole-width button; the phone is a reader (plate, log, map, Review) in place of its
    narrow-screen bar of seven items, so on a phone a link to Data, Explore, Plan or Code no longer opens that
    view; and, if decision 1 allows, the launcher serves each project under `/p/<id>/`, so an address copied from
    today's app no longer opens the same view. The last two go against its anti-goal "A link copied from today's
    app that no longer opens the same view".
   **Rauf (26 December 2026): choose from three screenshots of one result (Modern, Sheet, survey sheet) before any identity work.**
   **Rauf (26 December 2026), from the three screenshots: Sheet, with the survey sheet's flat edges (hairlines in place of shadows, smaller radii); Source Serif 4 and Geist Mono as new dependencies; tokens `--font-serif`, `--pill`, `--seal`.**
   **Rauf (26 December 2026): all four layout Calls: the one-line header (title and facts to the rail's head, theme to Settings), the column snap (Code keeps 60% and its whole-width button), the phone as a reader, and `/p/<id>/` once the launcher exists. An old address should still lead somewhere: on a phone, a link to an editing view says where to open it; after the launcher, a pre-launcher address redirects to the one project it names.**
13. **Panels and the logged spec.** Call: 1.0 is cross-sectional, with the long-difference bridge documented;
    panels arrive after it as data layers, with two-way FE and event studies as on-demand checks. Whether the
    logged spec ever gains a period, a second FE or another model is his ruling against the rule that new
    statistics go only into checks; this document plans none.
14. **A third-party anchor host** (RFC 3161 or OpenTimestamps; only a hash, its own grant, off by default). Call: not
    before 1.0.
15. **Update checks.** Call: never unasked; asked once, off by default.
16. **GADM unit names in exports** (open since 2 December). Call: decide before 0.1, while the logs that matter are
    few, because the chain makes later redaction impossible; units by id where boundaries may not travel.
   **Rauf (26 December 2026): ids where boundaries cannot travel; names stay on screen; OCHA projects unchanged.**
17. **Older open items**: fragility's most influential unit at leverage 1 (moves the four goldens named under
    "Freeze"), the cell cap (60,000 or about 130,000), the five ROADMAP items of 3 December. Call: leverage 1
    before 0.1, for the reason in 16, as the one golden change before 1.0; the rest by 1.0.
   **Rauf (26 December 2026): fix leverage 1 before 0.1, as the one golden change before 1.0.**
18. **Parent mapping and PLAN_PHASE_2_3 decision 8** ("no bulk accept; one keystroke per row"). Call: one
    keystroke per parent value, every row it turns exact listed before Enter, fuzzy names still one each. The
    alternative keeps PLAN_PHASE_2_3 decision 8 literally: the mapping is the stated reason on each row, each row
    its own Enter. Until he rules, PLAN_PHASE_2_3 decision 8 applies as written.
   **Rauf (26 December 2026): one keystroke per parent value, every row it turns exact listed first; fuzzy names one each.**
19. **How data travels to a co-author.** PLAN_PHASE_2_3 decision 7 keeps datasets out of git. Call: a
    hand-carried bundle checked against sources.tsv SHA-256s, before Move 7. Committing data whose licence allows
    would change PLAN_PHASE_2_3 decision 7.
    **Rauf (26 December 2026): as called: `anora bundle`, checked against sources.tsv SHA-256s; boundary files never enter.**
20. **The order of "Read with care"** (PLAN.md principle 5). Call: few df or few clusters; one unit decides the
    sign; residual spatial autocorrelation; units dropped by unmatched keys or missing values; modelled data;
    then today's order. Three show, "and N more" opens the rest; "Exploratory" always shows.
   **Rauf (26 December 2026): severity order as above; three show, "and N more"; "Exploratory" always shows.**
21. **What the sample may hold that no person saw.** SPEC_WORKBENCH's anti-goal: "Anything entering the project
    silently: a variable, a test, a file edit or a match verdict that no person saw and accepted"; PLAN.md: every
    fuzzy match is confirmed by a person. Call: the sample's match verdicts ship undecided, so its first act is
    hers; its plan, tests and table are generated, every line `by: "sample"` under the header "no person did these
    steps", and its ids name no person ("sample-3"), because the sample is a made-up study opened knowingly, not
    her project. The alternative ships the sample with no tests, and the alpha gate reads a test the collaborator
    runs on it.
   **Rauf (26 December 2026): generated and clearly marked; verdicts ship undecided; ids "sample-N".**

## Tensions, named

1. **Audience.** The fixed decision is one collaborator first; this train reaches strangers in 12–18 months. Only
   the alpha is inside the fixed decision until decision 1.
2. **Verification against surface.** Rauf's pattern is breadth, then pruning by complaint, with verification
   postponed. A month without new surface runs against it; CI runs the checks on every push without Rauf's time
   (its cost in Actions minutes not measured).
3. **A year without new statistics.** The registry and the plate are the pruning, done once; depth can grow after.
4. **Hidden must not become buried.** Everything hidden stays one click away and is found by the palette.
5. **Rules that suggest checks shape what is looked at.** They are fixed, published, the same for everyone,
   suggest only on-demand diagnostics, never a new logged try, and never rank. Logging looks may chill looking
   (decision 7); so may a lecturer seeing every try, which is why students are told first.
6. **The one-keystroke rule at scale.** If friction stays heavy after decision 18, the answer is a better upstream
   decision, never bulk accept.
7. **A chain freezes mistakes** (decisions 16, 17). Merges move adjusted p-values after the fact; Review lists each.
8. **An anchor is only as public as where it went.** A force-push rewrites a commit; the paper anchor is printed
   in a published PDF, which no push can rewrite, and it arrives last.
9. **Identity against customisation.** Users restyle the app; exports ignore their CSS, and pencil blue never prints.
10. **1.0 is cross-sectional while much applied work uses panels** (decision 13).
11. **Two people part time (Rauf and the collaborator), two web engines, 200–300 MB installers.** WebKit in CI from
    January; the problem report and troubleshooting page against support load; one GDAL instead of two.
12. **Data outside git.** PLAN_PHASE_2_3 decision 7 keeps restricted data off remotes, so a lost laptop loses the
    originals; the backup line and the bundle answer it, not a commit.

## A day in 2029

Nadia, now a postdoc, opens Anora on a train with no network. The shelf shows four studies, each drawn as its own
outline. She opens the district panel she began in 2028, nightlights by year from the catalog, each pinned. Her
co-author's push merged when she pulled that morning; Review lists two tests by "sk" and the adjusted p-values
the merge moved. She states a conjecture with its sign, runs it, and reads the plate: the headline, a
clustering caveat, two next checks. She opens the wild bootstrap. In Paper she relabels one row; Ready to submit
lists one line she had missed: "Table 3, column 2 is exploratory; the methods paragraph says so." The ledger
reads "Nothing left this machine." At the journal, the data editor runs `python verify_package.py` on the zip
and finds the log's last hash printed in the PDF's methods paragraph.

## What this document does not decide

- Any of the twenty-one decisions; every "Call:" stands until Rauf rules.
- Whether the logged run ever changes shape (decision 13).
- The exact sample, which is generated and checked to print p before it is written in; its numbers here are
  illustrative.
- Hosting, the public repository's name, the PyPI name, signing prices and Actions minutes; none was checked.
- Anything not yet measured: installer size, WebKit behaviour, notarisation, Tauri's Windows installer modes,
  proxy behaviour, the sample's build time and software-WebGL frame times, the serif's size, the dark Sheet
  pairs, the webview data paths, and the licences of native libraries, `tests/unit` fixtures and each OCHA
  country; whether the Shrines viewer page can record goldens on the sample (fallback under Move 9).
- Whether the AI leaves Preview by 1.0.
- Features after 1.x; each waits on its own design, its sources' licences and parity in Stata, R and Python.

## Changes after review (26 December 2026)

- 1: Parent mapping restated from `match_one` on the demo's `nt_survey.csv` (three parent values; West Uppr 0.947; North Hills unmatched); mock uses the demo's names and lists rows before Enter; now decision 18.
- 2: Git carries recipes, not data; data bundle as decision 19; backup line.
- 3: The freeze names its one exemption, the leverage-1 ruling, with a new GOLDEN.sha256 and PARITY.md entry.
- 4: Pakistan goldens on a private mirror and Rauf's machine; public CI on synthetic goldens; PARITY.md marks what a stranger can reproduce.
- 5: PLAN.md decision 2 in fixed constraints; decision 1 asked before P2; outside-user polish conditional on it.
- 6: Alpha gate one branch only; merge driver in P3.
- 7: Plate reads "clustered by province (4)"; first ladder cell "clustered"; t(3) and the bootstrap's 0.125 steps explained; few-cluster caveat; decision 2 updated.
- 8: Next checks are on-demand checks only; logged re-runs apart, "counts in BH"; MAUP row dropped pending ROADMAP #13.
- 9: Sample log `by: "sample"` with a header line; reruns "not run here"; 5 s a target.
- 10: Windows door is a per-user NSIS installer, tested without admin.
- 11: Ledger covers requests Anora makes or permits; CSP; R package installs asked first; privacy test with packages absent.
- 12: OS proxy, PAC and trust store; proxy fetch in the beta gate and VM checks.
- 13: Software-WebGL measurements, fallback, budget row.
- 14: Budget table has a machine and project column.
- 15: Format-change table; "opened by" only on first write; downgrade rule; v3 checker in merged packages.
- 16: Canary covers boundary sources; README on SHA mismatch; archived URLs to be asked for.
- 17: Stranger test needs Python and R (Stata if present) and fetchable sources or prior access.
- 18–23: 24 specifications (18 estimates, 6 refusals); no Python lockfile; 10 browser check scripts; "exercised by no check script"; two `<details>` named; KaTeX maths fonts noted.
- 24: One worked study, the sample, with one set of numbers in receipt, plate, Review, Paper and badge.
- 25: One ordering: beta tagged 30 Sep 2027, judged before rc1 (15 Feb 2028); mark only in P3; map follows in P2; sources in P5; door C in 0.4; slipped dates for 1.1 and 1.2.
- 26: Effort 12–18 months, with the first gate to move.
- 27: Rail details out of fixed constraints; column snap a Call.
- 28: "GADM geometry and data never redistributed" restored.
- 29: Front-end base path (127 `/api/` calls, 8 files) and Vite `base` sized.
- 30: The referee's two commands and their needs named.
- 31: Caveat order is decision 20, with "and N more".
- 32: Vignette's pull happens before the train.
- 33: Token table names each pair; `--primary` 15.65:1; `--seal` ink on ochre.
- 34: "37 on-demand checks; 49 modules in stats/ and spatial/".
- 35: "a crosswalk library"; "the seeded demo's one dataset".
- 36: State and uninstall table.
- 37: Backups, `anora log repair` for a torn last line, restore from git, Discard with Undo.
- 38: Windows VM checks: non-ASCII folders, OneDrive, long paths, Defender and SmartScreen, Stata detection.
- 39: VoiceOver and NVDA passes, Browse, High Contrast, reduced motion in the design gate.
- 40: CSV separators, decimal commas and encodings, with choices recorded in the recipe.
- 41: THIRD_PARTY_NOTICES, SBOM, CITATION.cff; "Copy citation" replaced.
- 42: Problem-report redaction listed; report shown before saving.
- 43: Students told first that the lecturer sees every try.
- 44: AI Preview exit test covers kind-7 output.
- 45–50: "What to protect" replaces "What is excellent" and the superlative; unsourced lines cut; rhetoric replaced by measured facts; vague phrases made specific; audit judgement unquoted; PLAN.md decision 2 attributed as recorded.
- 51: Fixed constraints quote VISION.md as written; GADM unit names left to decision 16.
- 52: Rauf's approval of SPEC_NAVIGATION (11 December) recorded; widths the one item left open; column snap and the phone marked as changes to an approved design, in decision 12.
- 53: Plate line D, Move 2 and the plan: only clustered and Conley p-values use t(3); the placebo p is a simulation rank (`stats/robust.py`).
- 54: Synthetic goldens need a new recorder (S–M) from the Shrines viewer, never Anora's output; out of Move 1's CI until recorded (P1 try, P4 due); the viewer's fit to the sample added to what is unmeasured, with a public-CI fallback.
- 55: `ts.worker` is 6.96 MB (6,963,120 bytes).
- 56: Stata detection described as `external.py` does it; the five `sys.executable` sites described by what each does.
- 57: The 0.1 gate reads the sample's result card; the plate is 0.3.
- 58: The sample's match verdicts ship undecided and its tests read an exactly matched .xlsx; no parent mapping in the sample before P2 and decision 18; new decision 21 on generated sample content; sample ids "sample-3", never initials.
- 59: Parent values are four ("North" has no province); the four names are `how` unmatched, shown under "To confirm".
- 60: Boundary packs only for OCHA countries whose HDX record allows redistribution, checked per country.
- 61: Receipt's "Stated" line cites the plan seal or the run's own line; no new log event; "Not shown" reworded so `test_conjecture_wording.py` passes.
- 62: Format table adds recipe and codebook fields with how an older build treats them; panels take format 3; read-only open of a newer format in P1; `check-viewed` in P5, during the beta.
- 63: geoBoundaries out of the starter catalog (now two sources); as a third boundary provider it is in decision 10, naming PLAN.md decision 8.
- 64: Settings file and keychain marked as Calls replacing SPEC_SETTINGS Call 1 and SPEC_WORKBENCH Call 10.
- 65: "PLAN_PHASE_2_3 decision 7/8" written wherever the older plan is meant.
- 66: One staffing assumption: two people part time, in the effort estimate and tension 11.
- 67: "Gemini" replaced by the palette's source file; the US$99 figure dropped; uv named as replacing the plain venv and pipx; `--div-3` "decided (ROADMAP open decision 1)".
- 68: Referee row relabelled; only `verify_package.py` needs no install.
- 69: "200 simulated draws" cut; "strongest" and "cheap" replaced by stated properties.
- 70: Initials asked before the first test is logged, in both documents.
- 71: The opening paragraph tied to the 1.0 gate's clocks; the offline clock starts from an installer on the machine; budget row reads "Sample built offline (`anora demo`)".
- 72: Move 1's CI runs the non-hexagon Pakistan goldens in the fast set; the hexagon ones carry `slow` and run with the full suite (before each tag, nightly from 0.5).
- 73: The Pakistan goldens' licences stated as the README records them (21 indicators non-commercial, most of the rest with no open licence stated); the stranger test reads "no open licence stated (128 PBS indicators) or their own terms of use (46 DHS)".
- 74: Move 7 split in its heading, the 0.4 train and P3: merge, Review and bundle unconditional; course, tasks and the forking-paths lab if decision 1 allows, as Move 8.
- 75: The one-line header marked a Call changing SPEC_NAVIGATION, with the title and facts at the rail's head, the theme in Settings and the palette, copy link and figure on the line; added to decision 12.
- 76: The course shown inside the approved rail (tasks under Test, Hand in under Paper) instead of a task layout; "in the course layout" dropped from "Hide".
- 77: The launcher's `/p/<id>/` base path named as a change to SPEC_NAVIGATION against its link anti-goal; added to decision 12, which now lists four Calls.
- 78: PLAN_NAVIGATION's defaults given as 420 px, 720 px and 60vw for Code; under the snap Code keeps 60% and its whole-width button.
- 79: VIIRS annual waits with ACLED and EOG on keys (EOG's downloads need a login, as far as known); the second starter source is a keyless one from VISION.md phase 12's list, named once checked (Move 4, decision 10).
- 80: The p rule for checks restated as 10 residual degrees of freedom of the fit the check rests on (n − k, or G − 1 when clustered), in Move 3 and decision 2.
- 81: Effort range corrected to about 6–13 months (five L and four M).
- 82: CODEOWNERS stops a merge only if branch protection is available on the private repository (a paid plan, not checked); otherwise CI turns red.
- 83: Move 1's browser checks run on `tests/synthetic_project.py` until the sample exists, not on the seeded demo, which no script builds.
- 84: PARITY.md's largest-difference column arrives at 1.0; earlier receipts omit it.
- 85: 1.1 lists "two more catalog sources".
