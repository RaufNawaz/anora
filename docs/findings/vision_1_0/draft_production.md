# Anora — from a developer checkout to a 1.0 (production draft, 26 December 2026)

*One of four drafts for the next blue-sky vision. Lens: production and shipping. Read from the
repository at commit 953658c (11 December 2026) and the five audits of 26 December 2026
(scratchpad/vision/audit_*.md). Sizes: S days, M 1–3 weeks, L 1–2 months, XL a quarter or more;
judgement, not measurement. Dates assume Rauf and one collaborator part time with AI-assisted
builds. "Rauf:" marks his decisions; "Call:" marks a choice made for him, unconfirmed.*

## 1. The product in one paragraph

Anora 1.0 is a signed desktop app for macOS and Windows, about 250 MB, that a researcher downloads,
opens without a terminal, and uses to take a country's boundaries to a regression table and a
replication package a referee can verify. It opens on a start screen with a sample study that gives
a full result card in under three minutes with no network. It contacts no host until the researcher
asks it to, and lists every host it contacted and why. Every release is built from its tag in CI,
ships a parity receipt, and opens every earlier 1.x project. A thesis can stay on one release line
for three years and still get every fix that changes a number. This draft adds no statistic: the
engine is broad enough. What Anora lacks is a way in, a verified whole, and a release process a
stranger can trust.

## 2. Who it is for

| Release | Target date | Audience | What they must do alone |
|---|---|---|---|
| Green floor (no tag) | 24 Jan 2027 | Rauf | Run the full suite and every browser check on the locked environment, on both machines |
| 0.1 alpha | 28 Feb 2027 | Rauf and the collaborator (2) | Install from a one-page note, open the sample, run a study, exchange it through git |
| 0.5 beta | tag 30 Jun 2027; in a course Sep–Dec 2027 | One lab or course (5–30) | Download, open, finish the first course task in under 30 minutes, no terminal |
| 1.0 | 18 Jan 2028 | Strangers: applied economists and political scientists, PhD students first, Stata users, countries whose boundaries change | Start a study from their own files; export a package that passes `anora verify` elsewhere |
| Referees | from 0.5 | Anyone sent a package | Verify it without learning the app |
| 1.x–2.0 | 2028–2029 | The same, plus courses at scale and panel studies | Panels and event studies (2.0) |

The fixed decision (PLAN.md §6 #2, 26 November: "Rauf and one collaborator first") holds through
the alpha. The 11 December intent ("an app other researchers use") starts at the beta, which is a
change of audience and needs Rauf's word (D1).

The 1.0 user is defined by one test: **a Stata user on a managed Windows laptop without admin
rights, behind a university proxy, with an .xlsx of district data, gets from download to a logged
test with p-values in under 30 minutes.** The gates below measure that.

## 3. The big moves

### Move 1. A green floor before any new surface (M, January 2027)

**What changes.** No feature work until the existing whole is verified:
- `uv.lock` committed; the full suite (1,992 tests) run on it on both of Rauf's machines, failures
  fixed, times recorded in `docs/findings/`.
- Every view opened by a script, including the four never opened in a browser (Code view, Browse,
  formula box, AI panel against a fake provider) and the 2–3 December Explore charts.
- Linux CI: ruff, `tsc`, `vite build`, `npm run check:classes`, `pytest -m "not slow"`, the browser
  checks on Testland under SwiftShader, `tests/unit/test_guard.py`. Branch protection and a
  CODEOWNERS line so only Rauf merges a change to `GOLDEN.sha256` or `TOLERANCES.json`.
- `npm audit` triaged (13 findings on 26 December, in deck.gl's glTF and mesh loaders): each
  upgraded away or recorded as unreachable.

**Why.** 52 commits landed on 11 December from five parallel builds with verification postponed
"until the laptop is on a charger"; the last recorded full pass predates 2 December (audit_engine
§3.8, §3.11; audit_decisions §3). An installer on an unverified workbench turns verification debt
into support load one owner cannot carry. CI also ends the battery problem.

**Exit.** CI green on `main` for 7 consecutive days; the browser checks pass 3 runs in 3 under
SwiftShader (the 8 s hover wait that failed 1 Pakistan run in 3 becomes an event wait).

### Move 2. One engine, three doors (L, February–June 2027)

| Door | Artefact | For | Size |
|---|---|---|---|
| A. Command line | A wheel with `web/dist` inside (`force-include` into `anora/web/`), installed by `uv tool install` | Alpha; developers; Linux best effort | S |
| B. Desktop | Tauri 2 shell + python-build-standalone 3.12 + the locked environment as sidecar; `.dmg` (arm64, x64) and `.msi` (x64) | Beta and 1.0 | L |
| C. Referee kit | The wheel's `anora verify` plus the stdlib `verify_log.py`, documented as a two-command check | Referees, data editors, graders | S |

The sidecar is a real interpreter, so the five `sys.executable` sites (`codegen/runlocal.py:239`,
`analysis/jobs.py:260`, `workbench/run.py:105`, `export/verify.py:179`, the exported `run_all`) stay
valid; PyInstaller is rejected for that reason. pandas and statsmodels move from `[dev]` to the
runtime set, because generated Python needs them.

**The launcher.** `create_app` loads one built project and reads its frame once (`server/app.py`,
`FrameIndex`). Call: a thin launcher (`server/launcher.py`) serves the start screen and mounts one
project app at a time under `/p/<id>/`. The project app stays single-project, so no route module
changes. M.

**Fixes the shell forces, known in advance (audit_ship §2.1):** settings moved from `localStorage`
to the user's settings folder (a new port or origin wipes them today), S–M; a per-launch token
replacing the constant `X-Anora: 1`, so another OS user on a lab machine cannot write through the
port, S–M; save dialogs for the 17 download, blob and clipboard sites and an `anora://` link
scheme, M; port fallback with the ready line after the bind, and the sidecar and its Stata and R
children (`_kill_tree`) dying with the window, S.

**WebKit first.** All 13 browser-check scripts run on Playwright's WebKit as well as Chromium from
the first week of this move, before any Tauri code, so a macOS-only failure surfaces in February,
not in the beta. Monaco ships only its editor worker (the 6.7 MB `ts.worker` goes). M, unknowns.

**Why.** Every competitor non-programmers use has an installer (audit_field §3). Install is steps 0
to 2 of the newcomer's journey and stops most newcomers (audit_ui §1).

### Move 3. A start screen and a sample shelf (M, March–April 2027)

The app opens on **Open the sample**, **New study**, **Open a folder**, **Recent**.
- **New study** is a form for `anora new` plus `anora frame build`: country, provider (OCHA where it
  exists, GADM, own files; geoBoundaries from 1.1), level-0 rows, resolution. Fetch and build run as
  cancellable jobs with progress. Own files get a picker per level instead of
  `--level PATH:ID:NAME[:PARENT]`.
- **Network errors in one sentence**: "Anora could not reach data.humdata.org: there is no network,
  or a proxy blocks it. To work offline, use a download pack." The urllib3 text sits behind a
  details line.
- **Download packs**: per country, the expected OCHA or GADM file and its SHA-256. A course hands
  files out on a USB stick; Anora checks the hash and proceeds offline. Anora never publishes the
  GADM file itself; the page links to GADM and names the hash.

| Sample | Contents | Licence | Size |
|---|---|---|---|
| Testland, rebuilt | 3 provinces, 24 districts, about 1,200 hexagons; 4 datasets (a districts CSV with a misspelt name, an .xlsx, a points file, a small raster); a planted spatial pattern | CC0, generated | S–M |
| One real country | Redistributable boundaries (an OCHA COD-AB release under CC BY, or geoBoundaries CC BY 4.0) and WorldPop | per source, pinned | M (licence reading) |
| A replication package | The Testland package, to try `anora verify` in two minutes | CC0 | S |

Today's Testland has 5 districts, so the first test gives "No p-value: 5 districts leave 3 residual
degrees of freedom" (audit_ui problem 2). The rebuilt sample gives a full result card and walks the
newcomer through the matching review, the strongest screen in the app. Its README and every result
in it say "Testland is a made-up country; its data are generated". It must open offline in under
5 s (today: new 0.6 s, frame build 1.1 s, open 1.47 s, Linux).

### Move 4. Offline by default, and a ledger of what left (M, April–May 2027)

- A bundled Natural Earth basemap (public domain, a few MB) served by the local server. Settings:
  "Basemap: bundled (default) / none / OpenFreeMap (online)"; the online choice says tile requests
  tell the host which area is on screen.
- **The network ledger.** Settings, "What left this machine": every outbound request this session
  made, with host, time, bytes, and the action that caused it (a fetch from New study, a catalog
  download, an AI call under grant X, an update check). The server owns the only HTTP client, so
  the ledger is a wrapper on it plus the Tauri updater. It records nothing of the project's content
  and is kept in memory and the log file, never in the project.
- A CI test: with the bundled basemap and no grant, opening the sample, running a test and
  exporting makes no request to any host but 127.0.0.1.

**Why.** OpenFreeMap is fetched on every page load and tells a third party the study area
(audit_ship finding 5). A plane, a proxy or an IRB protocol for GPS data (audit_field §2.6) makes an
online default wrong. The ledger is something a researcher can show an IRB or a data provider.

### Move 5. Curate the surface through one registry (M, March–May 2027)

One declaration per on-demand check generates its route, CLI entry, `api.py` method, blinding
entry, docs row, palette entry and question group, and carries an **applicability rule** evaluated
on the logged test ("the outcome is 0/1 or a share in [0,1] in every unit"). The eight wiring points
listed at the top of `analysis/more.py` become one, which removes the class of leak where a check
misses the blinding list. On it:
- The result card shows the headline, "Read with care", and at most three next checks chosen by
  fixed rules (few clusters: wild bootstrap; residual Moran's I significant: LM tests; 0/1 outcome:
  logit; one unit decides the sign: DFBETAS). Rules, never an AI.
- "All checks (N)" collapsed and grouped by question; a check that cannot apply is shown disabled
  with its reason before the click; every check found by the palette.
- One stated rule for printing a p-value at few residual degrees of freedom, shared by the headline
  and the checks, or a line saying why a check differs (audit_ui problem 5).

The 4,408-px card will be the first thing a beta tester reports; fixing it once in a registry is
cheaper than by hand in the 2,748-line `ResultExtras.tsx`. The registry also generates the methods
reference (Move 7). Also here, each S: test ids from the person's initials, set at first run (an id
like `#claude-1` reads as AI authorship; old ids untouched); "0 distinct hypotheses" explained in
place; removing a dataset never imported; focus rings only for keyboard focus; the 120 CSS tokens
behind "Advanced"; the map refitting when a panel opens.

### Move 6. A release train with a promise per line (S to set up, then ongoing)

**Versioning.** SemVer; 0.x while formats may change. `anora --version` and an About box give the
version, commit, the lock's SHA-256 and the parity receipt's date.

| Channel | Cadence | Promise |
|---|---|---|
| beta | as built, at most weekly | none |
| stable | a minor in January and August (before each semester); patches as needed | every earlier 1.x project opens |
| thesis | each January stable, supported 3 years | fixes that change a number or lose data, nothing else |

Manifests are signed with the Tauri updater key (separate from the OS certificates; backed up in
two places Rauf controls). Call: the automatic update check is off by default and asked about once,
because a check sends an IP address and the version to a server; when on, the ledger lists it.

**The format promise.** Tested in CI on fixture projects saved by each release under
`tests/formats/`. Today `anora.toml` and `frame.json` refuse any `format_version` but 1
(`project.py:361`, `frame/io.py:67`) and the log has a v1-to-v2 converter. Panels need format 2,
which is why they wait for Anora 2.0; the converter keeps the old copy, as the log converter does.

**The catalog's cadence.** With no Anora server, a pin changes only with a release (VISION's named
tension). `catalog/*.toml` ships inside the app, versioned with it. A weekly CI job, the **catalog
canary**, sends a HEAD request to every pinned URL and compares size and `Last-Modified`; a full
download and SHA-256 check of files over 1 GB runs monthly on a self-hosted machine. A changed
upstream file opens an issue; the new hash ships in the next patch; the old pin stays, marked
"superseded on DATE", so a project that recorded it still verifies. `fetch.py` already refuses a
changed file, so nothing updates silently. First three: WorldPop, VIIRS annual, geoBoundaries (D6).

### Move 7. Quality gates that double as proof (M, then every release)

| Gate | Where | When | Today |
|---|---|---|---|
| Lint, types, build, fast tests, guard; browser checks (Chromium and WebKit) with axe-core; privacy | Linux runner | every push | local, Chromium only, no axe or privacy test |
| Full suite with slow tests and R | macOS arm64, Windows x64 runners | nightly, each tag | by hand |
| Stata parity | Rauf's machine (licence) | each tag | unrecorded |
| Pakistan and India browser runs; performance budgets | self-hosted machine with a GPU | nightly | numbers printed, nothing fails |
| Clean machine: install, sample, test, export, `anora verify` | fresh macOS and Windows VMs | each beta and stable tag | none |
| Format promise; `pip-audit`, `npm audit --omit=dev`, SBOM | Linux runner | push; weekly | none |

| Budget (fails the nightly) | Measured today | Budget |
|---|---|---|
| Server ready | 1.47 s (Linux, Testland) | 3 s |
| First idle map | 1.59 s | 2 s |
| Click to selection | 64 ms | 100 ms |
| Pan p90, real GPU, India res 5 | 17 ms | 20 ms |
| Sample open offline from the start screen | not measured | 5 s |
| Fresh machine to first map, with network | not measured | 10 min |
| Installer | not measured (228 MB gzipped Linux site-packages) | 300 MB |

**The parity receipt.** Each tag carries `PARITY.md`: every golden and fixture, its tolerance from
`TOLERANCES.json`, the largest relative difference this build produced, the numpy, scipy and BLAS
builds in the lock, and the Stata and R versions on Rauf's machine. The About box links it; each
result's method line ("Clustered by province (CR1, as Stata's vce(cluster))") links to its row.
This is the plainest proof that Anora's numbers are right, and today it is invisible.

**The methods reference** is generated from the registry, docstrings and fixtures: each estimator,
the program and command it is checked against, the tolerance. Never maintained by hand.

### Move 8. Docs, support and licence for a one-owner product (M, May–December 2027)

**Docs.** A user manual apart from `docs/` (which stays the build record): install per system; the
first study with and without network; the six sections; the methods reference; boundary licences
and GADM; what leaves this machine; troubleshooting (Stata path, software WebGL, OneDrive,
proxies). Call: MkDocs as a dev-only dependency; the HTML ships inside the app at `/docs` and as a
static site. Screenshots come from the browser checks on the sample, so they are regenerated each
release.

**Support.** A public issue tracker with three templates ("a number looks wrong", "it will not
install or start", "something else"). "Save a problem report" writes versions, platform, GPU
renderer, the ledger and the last 500 log lines, no project data, to a file the researcher sends
herself; a log file exists from 0.1 (none today). A published support statement: Rauf and the
collaborator answer; a wrong-number report is acknowledged in 2 working days, others in 7, best
effort; statistics questions and Stata or R installation are not answered. Wrong-number bugs go
into `ERRATA.toml` (idea 2).

**Licence (D8).** Apache-2.0 (adoption, patent grant), GPL-3.0 (changes stay open), or
source-available such as PolyForm Noncommercial (not open source, which some universities and
journals treat differently). Call: Apache-2.0, published from a new public repository made from a
clean tree, the Pakistan goldens and other restricted fixtures staying in the private repository,
read by a private CI job. `git filter-repo` is rejected: every hash changes and the collaborator's
`anora review --git REF` refs stop resolving. Third-party notices (GDAL, PROJ, GEOS, Arrow, deck.gl,
MapLibre, Monaco, KaTeX, Geist under OFL) come from the SBOM each release; each `tests/unit/*.json`
fixture gets a licence line before it moves.

**Signing (D10).** Apple Developer Program (US$99 a year), Developer ID, hardened runtime, every
native library in the sidecar signed, notarised and stapled in CI. Windows: a cloud signing service
if Rauf is eligible, otherwise an OV certificate on a cloud HSM; the SmartScreen step documented for
the beta. Prices and eligibility not checked.

## 4. What to cut, freeze or hide

**Freeze until 1.0.** New statistics (none added, on-demand or otherwise; the 37 checks stay). The
logged core: `stats/run.py`, the spec's shape and the 25 goldens; no logged logit, IV or spatial
model before 1.0. Formats: `format_version = 1` and log v2; any change ships a converter and a
fixture.

**Cut from the 1.0 promise.**
| Item | At 1.0 | When |
|---|---|---|
| Panels, two-way FE, DiD, event studies | absent | 2.0 (Aug 2029) |
| Spatial RD, survey microdata | absent | 1.3 earliest, as on-demand checks |
| Absorbed FE; India at resolution 6 | limit stated: 60,000-cell cap | 1.2 |
| Per-project PMTiles basemap | Natural Earth only | 1.1 |
| Catalog beyond 3 sources | 3 | one or two per minor |
| DuckDB read layer | dropped from PLAN.md | not planned |
| Windows on ARM; Linux desktop | wheel only, best effort | on demand |
| Phone layout | as is, smoke-tested, no promise | — |
| Teaching packs, referee rounds, co-author review | command line, documented | UI if a course asks |
| MCP server; one-file HTML sharing | absent | later, decisions |

**Hide.** All checks behind "All checks (N)"; Paper's output kinds until a test is ticked, one
preview and one download control per format, each with an aria-label; the Test form's 60-word
preamble behind "Why every run is logged". The AI section ships off by default as **Preview**; it
loses the label only after a recorded session against both providers on the sample, exercising
every grant kind and refusal, filed in `docs/findings/`. Anora works fully without it, so a Preview
label costs 1.0 nothing.

**Not cut, though tempting.** The matching review, the hash chain, the plan seal and blinding,
three-language code with local re-runs, referee mode. No other tool does these (audit_field §3);
without them Anora is GeoDa with a log.

## 5. Build order, dated

| Phase | Dates | What | Size | Needs from Rauf |
|---|---|---|---|---|
| **P0 Green floor** | 4–24 Jan 2027 | Move 1; PLAN.md and README status brought up to date | M | D2 Actions minutes on the private repo |
| **P1 0.1 alpha** | to 28 Feb 2027 | Door A; `anora --version`, CHANGELOG, tags; `anora demo` with rebuilt Testland; port fallback; one-sentence network errors; Stata 16–19 (MP/SE/BE, `/Applications/Stata/`, `C:\Program Files\Stata*\`) and R sorted by version; log file; initials in test ids; a lock file so two processes cannot fork the log | M | D3 collaborator's username, Stata/R versions; D4 log merging |
| **P2 0.2–0.3** | Mar–Apr 2027 | Launcher and start screen in the browser; download packs; the registry and curated card; WebKit in CI; cancellable imports and checks with progress; a notarisation dry run of the bare sidecar | L | D5 icon and visual direction |
| **P3 0.4** | May 2027 | Basemap and ledger; settings to the settings folder; per-launch token; the AI key in the OS keychain (`keyring`) | M | D7 basemap default |
| **P4 0.5 beta** | tag 30 Jun 2027 | Door B, save dialogs, `anora://`; signing; clean-VM script; nightly macOS/Windows matrix; manual v1; public repository, licence, notices, issue tracker | L | D1 audience; D8 licence; D9 public repo route; D10 signing costs; D11 Tauri |
| **P5 Beta in use** | Jul–Dec 2027 | A lab in summer, a course Sep–Dec. Fixes; WorldPop, VIIRS, geoBoundaries in 0.6–0.7; methods reference; format fixtures; budgets enforced; WCAG 2.1 AA (axe clean) on the app's controls | L | D6 first sources; a course |
| **P6 1.0** | rc1 16 Nov 2027; 1.0 18 Jan 2028 | Updater; support statement; ERRATA.toml and `anora doctor`; parity receipt on every tag; the stranger test | M | D12 unasked update checks |
| **1.1** | Aug 2028 | geoBoundaries in New study; per-project PMTiles basemap; two catalog sources; a "Verify a package" screen | L | — |
| **1.2** | Jan 2029 | Absorbed FE held equal to the dummy path on every golden; the cell cap applied; the first promoted logged model with Stata, R and Python goldens | L | D13 cell cap; D14 which model |
| **2.0** | Aug 2029 | Panels: a (unit, period) layer, format 2 with converter, a period in spec and log, new goldens; two-way FE; event studies as on-demand checks held to `did`, `fixest`, `csdid` | XL | — |

**Exit criteria.**

*0.1 alpha.* The collaborator installs from the one-page note alone, times recorded. The full suite
passes on the lock on both of Rauf's machines; a parity receipt is attached. Rauf and the
collaborator each log a test on separate branches and both can continue from the merged project:
this needs D4. Call: a merge line with two parents, `verify_log.py` following both and staying
stdlib-only, the review sheet naming the BH-adjusted p-values the merge changed. Without D4 the
alpha works on one branch and the gate says so. No open bug that loses or rewrites project data.

*0.5 beta (tagged June, judged December).* At least 10 people on at least 5 machines (both systems;
one without admin rights, one on software WebGL, one behind a proxy) install and finish the first
course task in under 30 minutes each, no terminal, times recorded. Privacy test and clean-VM install
pass on the tag. Every report triaged within its stated time.

*1.0.* Eight weeks from rc1 with no open bug that gives a wrong number, loses data or blocks
install. Every budget met on both reference machines; fresh machine to first map under 10 minutes
with network, sample under 3 minutes offline. Every artefact signed and rebuilt from its tag in CI,
its SHA-256 published. The stranger test passed. Code freeze is rc1: what is not done moves to 1.1;
the date moves for a gate, never for a feature.

Each decision (D1–D14) goes to Rauf as two or three options with a recommendation, the way he has
decided so far.

## 6. Risks and named tensions

| Risk | Handling |
|---|---|
| The calendar is optimistic for a part-time team | The course is the gate, not the date: if 0.5 is not tagged by 31 July 2027, the course runs on door A with an install session, the desktop beta moves to spring 2028 and 1.0 to August 2028 |
| WebKit differs from Chromium (M–L, unknown) | WebKit in the checks from P2, months before Tauri |
| Notarising a bundled Python (M) | Dry run of the bare sidecar in P2 |
| Unpinned numerics move a golden | Releases only from the lock; a lock update reviewed as a parity change; never loosen |
| Upstream hosts change (HDX, GADM, catalog URLs) | The canary, download packs, a patch release |
| Installer size, est. 200–300 MB, where bandwidth is low | One GDAL instead of two (rasterio and pyogrio each bring one), the `ts.worker` removed; accept the rest |
| Support load on one owner | Problem report, troubleshooting docs, a statement of what is not answered |
| Fixture licences block a public repository | Clean-tree route in P4 |

**Tensions, named.**
1. **Audience.** The fixed decision is one collaborator first; this draft reaches strangers in 13
   months. The alpha keeps the fixed audience; the beta needs D1.
2. **Stability against breadth.** Rauf's habit is breadth, then pruning by complaint (audit_decisions
   §5.7). A year without new statistics runs against it. The registry and the curated card are the
   pruning, done once.
3. **The catalog and "no Anora server".** Two stable minors a year plus patches is the fastest honest
   cadence for pins.
4. **The update check and local-first.** Off by default, asked once, listed in the ledger.
5. **Identity is a production dependency.** Two marks exist (the black header hexagon, the teal
   favicon from an unapproved palette) and no wordmark. An installer needs an icon from 16 to 1,024
   px, a `.dmg` background, a start screen. The direction belongs to the design draft; if D5 is not
   decided by May 2027, the beta ships the header hexagon and a plain start screen.
6. **Three release lines on a small team.** The thesis line takes only fixes listed in ERRATA.toml.
7. **GADM names in exports** (open since 2 December) must be decided before 1.0: a 1.0 package is
   shared by definition.

## 7. The three most ambitious ideas (flagged)

**Idea 1 (ambitious). A thesis line.** A dissertation takes three to five years, and its replication
must reproduce on the software it ran on. Each January stable becomes a thesis line, supported for
three years with every fix that changes a number or loses data and nothing else. A project can pin
its line in `anora.toml`; a newer release warns before opening a pinned project, and desktop builds
install side by side by version. The package records the exact build: version, commit, lock SHA-256,
installer SHA-256. With the format promise, a referee in 2031 installs the 2028 line and gets the
same numbers to the bit. QGIS's LTR is the nearest thing in the field, and it makes no promise about
statistical results.

**Idea 2 (surprising). Errata that reach the projects they touch.** Each wrong-number bug gets a
dated `ERRATA.toml` entry: affected versions, the function, and a machine-readable condition (for
example "a logged test with fixed effects where a unit has leverage 1"). `anora doctor` and a line in
the Test section list the logged tests the condition matches, with the corrected value computed on
demand beside the logged one. The logged line is never edited; an "erratum noted" event is appended,
as hiding already is. Log lines do not record the Anora version today, so the chain gains an
appended "opened by Anora X (commit, lock hash)" event whenever the version changes; no golden line
changes shape. A researcher learns before a referee does that a result came from a build with a
known bug. If Rauf rules to fix fragility's leverage-1 case (open since 2 December), it is entry 1.

**Idea 3 (ambitious). The stranger test as the 1.0 gate.** 1.0 ships when someone who has never seen
Anora, on a clean machine running the other operating system from the author's, receives the
replication package of one real study (Rauf's own, carried in Anora from boundaries to tables during
the beta) and verifies it with the referee kit alone: every script matched to 1e-6, nobody helping,
the session timed and filed in `docs/findings/`. If Anora cannot carry Rauf's own paper to a package
a stranger verifies, it is not 1.0. The gate measures the whole chain the product claims
(audit_field §4, statement 1) in one pass, and no amount of feature work passes it.
