# Anora 1.0: the researcher's product (draft, 26 December 2026)

*One of four drafts for the next vision. Lens: the jobs of three people (a PhD student; a PI with an RA and a co-author; a lecturer) through the first ten minutes, the first week, the submission and the referee round. Read from the code at commit 953658c, the five audits of 26 December 2026 (UI, engine, decisions, shipping, field) and the screenshots in scratchpad/shots/. Sizes: S days, M 1-3 weeks, L 1-2 months, XL a quarter or more; judgement, not measurement. "Call:" marks a choice made for Rauf that he has not confirmed.*

## 1. The product in one paragraph

Anora 1.0 is a desktop app on macOS and Windows. A researcher opens it, picks a country or opens the sample, and has a checked map of the country's units in under ten minutes without a terminal. She drops in her files, decides every key that does not match exactly, states a conjecture and its sign, and gets a result that fits on one screen. The result has three layers: the headline, the two or three checks the data calls for, and the rest of the checks, collapsed. She leaves with a table she does not edit by hand, figures for the journal, and a replication package Anora has already verified the way a referee will. The engine is the one built between 26 November and 11 December 2026. The work to 1.0 is curation, a way in, and verification, not a new statistic in the logged run. Everything stays on her machine, nothing is guessed, no result is worded causally, and the AI stays optional and off.

## 2. Who it is for

| Release | Who | What they must manage without help |
|---|---|---|
| 0.1 alpha (Feb 2027) | Rauf and the collaborator | Install from a one-page note; open the sample; run a study end to end |
| 0.5 beta (Aug 2027) | One lab (PI, RA, co-author) and one course of up to 30 students | Install with no terminal; two people on one project through git; set and grade a task from the app |
| 1.0 (Dec 2027) | Applied researchers Rauf does not know | All of the above, plus updates, a user manual, a support statement |
| 1.x to 2029 | The same people, on panel and microdata studies | Panels, more logged models, survey aggregation, shipped crosswalks |

Rauf, 26 November 2026: "Rauf and one collaborator first. Installers, onboarding and outside-user polish come later." The specs of 11 December say "an app other researchers use". The train above serves both: the alpha is for two people, and the beta is where "later" arrives. **Rauf: restate the audience for 2027.**

**The three people.**
- **Nadia**, third-year PhD student, starting a chapter on a country new to her: district schooling and distance to the grid. Fluent in Stata, a little QGIS, a managed Windows laptop without admin rights, a draft due in eight weeks.
- **A PI, her RA and a co-author.** The RA does the data work; the co-author is in another time zone and uses R; the paper goes to a journal with an AEA-style data editor.
- **A lecturer** with a masters course in spatial methods: 30 students on mixed laptops, some on lab machines with software WebGL. Today she uses GeoDa, then R.

**Their days at 1.0.**

| Moment | Nadia | PI, RA, co-author | Lecturer |
|---|---|---|---|
| **First ten minutes** | One signed download. The start screen offers New study, Open, Recent, Open the sample. The sample is a finished study (section 7, idea 3); she opens its first test and reads a result card that fits on one screen. | The PI fills in the New study form and commits the folder. The RA clones it and opens it from Recent. | She opens the sample and the start screen's Course tab, and reads the student's view of task 1. |
| **First day** | New study: country, OCHA boundaries fetched and pinned with progress, checks chip read. She drops a census .xlsx on the map; Anora sends it to the table importer. She maps one parent name ("West" to "Westprovinz") and five keys become exact. | The RA adds the survey file and the grid lines; each verdict carries the RA's name (`by`). | She builds the course project and turns three of her logged tests into tasks from the Log. |
| **First week** | Explores with the outcome blinded, seals four conjectures, runs the plan. Two results show "Next checks"; she opens the wild bootstrap on one and the LM tests on the other. | The co-author pulls. Anora opens on the Review sheet: 3 new verdicts by the RA, 4 new tests by the PI, the BH p-values that moved, two notes pinned to districts. | Students open the course project and see Data, Test and Hand in. Each hands in a zip from one button. |
| **Submission** | Paper: she ticks tests, sets row labels once (from the codebook), copies `numbers.tex` and the table into Overleaf. Ready to submit builds the package, verifies it and lists what a referee will find. | The package's AEA README is complete; GADM is fetched again, never shipped. | She drops 30 zips on the Grade screen; each failed check is named in the gradebook. |
| **Referee round** | Two requests (cluster by province; the result at hexagons) typed into Round 1, each answered by a test, in its own BH family; the response table exported. | The co-author's R re-run of each logged test is one button ("R agrees to 1e-6"). | Next year she reopens the course, updates the data, re-records each task's value. |

Most of this exists in the engine. What is missing is the way in, the curation of the result, data in without a terminal, a table that needs no hand edit, and the co-author's merge.

## 3. The big moves

### Move 1. A front door: install, start screen, a finished sample

- `anora open` with no project serves a start screen: New study, Open, Recent, Open the sample, Course. In the browser at 0.1, inside the desktop shell at 0.5. Switching projects needs no restart.
- New study is a form for `anora new` plus `anora frame build`: country, provider (OCHA where it exists, GADM, local files), the level-0 rows (nothing dropped by default), the user's own label, resolution. Fetch and build are jobs with progress. A network failure is one sentence ("Anora could not reach data.humdata.org: no network, or a proxy blocks it") with the raw text behind a details line. Local files: pick the files, then the id, name and parent column per level.
- The header carries the wordmark and the project name; provider, resolution and study area move to a project-details popover.
- The sample: Testland's only dataset is at 5 districts, so a newcomer's first test withholds p and prints dashes (UI audit, problem 2). The sample adds a synthetic dataset at 216 hexagons (each column labelled "synthetic: made up for the sample") and keeps the 5-district one, which shows withholding honestly. `anora demo FOLDER` builds it offline in under 5 s.

Why: install, create and open are command-line only and "stop most newcomers before they start" (UI audit, section 1); every tool non-programmers use has an installer (field audit). Size: start screen and form M (engine audit: "Project creation from the UI, M"); sample S-M; desktop shell with python-build-standalone L (shipping audit, option B).

### Move 2. The result card in three layers, over a check registry

This is where the depth of statistics lives.

**Layer 1, the headline: the logged run, unchanged.** The estimate, CI and N; the p ladder (robust, each Conley cutoff, the placebo, the headline p as the largest); BH across the log with the number of tests tried, hidden ones included, beside it; "Read with care" in today's plain sentences ("One district, West Upper, decides it"); and "These are associations among districts, not among people". It fits in 900 px. No golden changes.

**Layer 2, "Next checks": at most three, picked by fixed rules on the logged test, never by an AI.** The rules are one table in the code and the methods reference; when more fire, the first three in table order show.

| Rule on the logged result | Check offered |
|---|---|
| Clustered SEs, fewer than 30 clusters (Call: 30) | Wild cluster bootstrap |
| Residual Moran's I, p < 0.05 | LM tests for lag and error |
| Outcome 0 or 1 in every unit | Logit refit |
| Count outcome, variance above twice the mean (Call: 2) | Dispersion test, then negative binomial |
| One unit changes the sign | DFBETAS and the leverage plot |
| Residual df under 10 | The same test at a finer level, if a variable has values there |
| The every-unit run changes sign across levels | The MAUP curve |

**Layer 3, "All checks (12 apply of 37)", collapsed**, grouped by the question each answers: is the fit sound; does one unit decide it; is space left in the residuals; would another model say otherwise; how sensitive is it to omitted variables. A check that cannot apply is disabled with its reason before the click ("welfare is not 0 or 1 in every unit"); today it refuses after (UI audit, problem 4). Each check carries one provenance line, for example "Checked against Stata `ivregress 2sls`, fixest_iv.json, rel 1e-6", from facts already in each module's docstring. A setting "Open every check group" keeps today's flat panel for those who want it.

**One honesty rule across the card.** The headline withholds p at 3 residual df while Breusch-Pagan, White and Jarque-Bera print p on the same 5 units (UI audit, problem 5). A: the checks follow the headline and withhold p below 10 residual df, with "show anyway" per check. B: they print p under a banner saying the headline withholds it. Call: A; the check still computes the number, so parity is untouched. **Rauf: A or B.**

**The registry.** Each check is declared once: function, parameters, `applies_when(spec, data)`, `suggest_when(result)`, question group, reference implementation and tolerance, blinding entry, palette words, docs row. Route, CLI entry, API method, card part and palette entry are generated. Today a check touches eight places, and a missed blinding entry leaks blinded data (engine audit, risk 5).

Why: the card is 4,408 px with 73 buttons, 28 selects and about 1,190 words for one five-unit OLS, and nothing in it collapses (UI audit, problem 3). "More statistics are no longer what the product lacks" (decisions audit). Size: registry M; card M; palette search over every check and Explore tool S after the registry.

### Move 3. Data in without a terminal, and out again

- **One drop zone on the map** routes each file to the importer that exists in `ingest/`: .csv, .xlsx, .dta to the table sheet; lat/lon tables to points, with the DHS displacement choice; .tif to zonal statistics; polygons to area-weighted interpolation; lines to the lines sheet. Today .xlsx is refused and .tif sent to the CLI (UI audit, problem 14).
- **Parent mapping.** Rauf ruled "no bulk accept, one keystroke per row" (PLAN_PHASE_2_3, decision 8); that stays. The audit's case (five names at similarity 1.00 sent to "To confirm" because the parent is spelt "West", not "Westprovinz") is one undecided key, not five. The match screen offers to map the parent value once: one person-confirmed verdict with `by`, after which the five names are exact. Nothing is bulk-accepted or guessed.
- **Retire, do not delete.** A dataset no logged test used can be removed; an abandoned import (UI audit, problem 15) goes with one button. A dataset a logged test used is retired: hidden from pickers, kept on disk and in the recipes, so the test still verifies. **Call: retire once a test has used the data.**
- **The codebook edited in the app**: label, unit, caveat, rate or share. A kept variable's entry records its formula (a known limit today).
- **A starter catalog**: three sources at 0.5, five at 1.0, each a `catalog/*.toml` with URL template, years, licence and expected SHA-256, fetched through `fetch.py`, global rasters clipped to the study area first. Call: WorldPop, VIIRS annual, and geoBoundaries as a third boundary provider (mostly redistributable, so packages can ship geometry). **Rauf: which sources first.**

Size: L in total; drop zone and retire M; the first three catalog sources M.

### Move 4. The map follows the work

- The map draws what the panel is about: Explore at districts switches the map to districts and draws the variable in focus; a test draws its outcome, with the residual map as a tab on the result. Today the map stays at provinces with "Data None" (UI audit, problem 11). The map refits to the space the panel leaves (problem 12).
- A bundled Natural Earth basemap (public domain) is the default. OpenFreeMap is an opt-in that states what it reveals: tile requests show the area on screen to the tile host (shipping audit, finding 5). The "Basemap unavailable" pill goes.
- Amber is data; azure is selection and action, never histogram bars.

Size: follow and refit S-M; bundled basemap M; per-project PMTiles L, after 1.0.

### Move 5. Paper that is ready for the paper

- **A table editor**: row labels from the codebook (no more "clinics", "welfare"); row order and visible rows set once and saved in `paper/tables.toml`; column heads "(1)", "(2)" with an optional label and the test id in a footnote; "Model", "Unit", "Conley cutoffs" as a block switched on or off.
- **Ids.** Log ids stay author-namespaced and nothing logged changes. The author part of new ids comes from initials set at first run ("rn-1"), not `git config user.name`: the demo's "#claude-1" reads as "the AI ran this" (UI audit, problem 7). **Rauf: initials for new ids.**
- "0 distinct hypotheses" beside "1 test" gets its reason: "a test with no p joins no family".
- One button per format with a preview pane, replacing "LaTeX Markdown LaTeX Markdown Word CSV"; only the output kinds the ticked tests allow.
- A LaTeX and a Quarto template reading `numbers.tex` and the figures. Tables and figures whose data changed since their tests ran are marked stale (`anora rebuild --plan` already names them).
- **Ready to submit**: build the package, run `anora verify` on it in a clean folder, show the referee's view first (idea 1).

Why: "every table gets edited by hand after export" (UI audit, problem 8), which breaks the link between log and paper that is the product's claim. Size M.

### Move 6. Three people, one project

- No accounts and no server. The RA's verdicts carry `by`, the PI's tests carry the PI's slug, and git is the transport.
- The Review sheet is the landing page after a pull: new verdicts by person, new tests, hidden tests struck through, BH p-values that moved and by how much, stale data. `anora review` computes all of it today.
- Notes pinned to a unit, a test or a table cell, in `analyses/notes.jsonl`, merged by git, shown as pins clustered at country zoom.
- **Merging logs** waits on Rauf's decision of 2 December. Call: a merge line with two parents, so no recorded hash changes; then a `git merge` driver for `analyses/log.jsonl`, `verify_log` following both parents, and a Review line for each BH p the merge moved.
- A co-author who uses R sees R first in every code view (a per-user setting).
- A lock file so the app and a notebook on `anora.open` cannot fork the chain (engine audit, risk 3).

Size: M after the decision; the lock file S.

### Move 7. The course, from the app

- **Lecturer**: the Course tab offers new course, a task from any logged test (points, prompt, tolerance), the students' sheet, and a Grade screen that takes a folder of zips and writes the gradebook.
- **Students**: the course project opens in a task layout. The rail shows Data, Test and Hand in, with the prompt above the Test form; Explore, Plan, Code and Paper sit one click away under More. Hand in runs `anora export --zip` and then `anora verify`, so no student hands in a package that scores 0 for a broken manifest.
- A course pack for a room without network: boundary file, datasets and their SHA-256 on a USB stick.
- A per-launch token on the local server, because lab machines have other users (shipping audit, 2.1).

Why: teaching packs are built but CLI only, and a course is the largest group of first-time users in 2027; no tool in the field grades by refitting (field audit). Size M, after Move 1's installer.

### Move 8. A calm surface that reads as print

- The Test form's 60-word preamble becomes a link, "Why every run is logged". The eyebrow "The analysis log: 0 tests" leaves Explore, Plan and Paper. Disabled tabs are hidden until there is a result. Code's read-only files go behind "Show project files"; the language question moves to New study.
- Focus rings only for keyboard focus (`:focus-visible`), so sheet titles stop looking editable (problem 18).
- Explore as six questions: how it is distributed; what goes with what; where it clusters; how unequal it is; which groups and how separated; whether it can be summarised. The 7 local statistics x 5 neighbour rules sit inside "where it clusters", with one default rule.
- Settings keeps its eleven groups; the 120 raw tokens move under Advanced.
- The phone is designed for reading and review (log, headlines, notes); its forms still work. Call: a full client, reading first.
- **Identity**: one mark (today a black hexagon in the header and a teal favicon), a wordmark, and a direction that matches print deliverables. Call: run the Gemini "survey sheet" prompts (paper #F6F3EC, ink #1B2430), darken the ochre until it passes 4.5:1 on paper (2.75:1 today), keep Geist and the data palettes. **Rauf: A, B or C after seeing images.**

Why: "the expert's whole instrument panel comes at once" (UI audit, section 5); Rauf, 11 December: "everything is hidden under conjectures"; 1 December: "professional, academic". Size: M; identity S to run, M to apply.

## 4. Cut, freeze, hide

**Freeze.** New statistics, in the run or in checks, from January to the beta; after it, new checks enter only through the registry with a fixture and a provenance line. New rail sections: the order Data, Explore, Plan, Test, Code, Paper is Rauf's. The logged run's shape (one FE, one cluster, OLS or Poisson) until a model is promoted with goldens in three languages, after 1.0.

**Hide, one click away, never removed.** Checks that cannot apply (disabled, with reason); the flat check panel (a setting); raw CSS tokens; read-only project files; header internals; Paper output kinds the ticked tests do not allow; in the course layout, Explore, Plan, Code and Paper.

**Cut.** The duplicated button rows in Paper; "Composite" from the header's Data menu (it belongs in Explore); the basemap pill; one of the two marks; the 1,250-word README status paragraph, which becomes the generated methods reference (estimator, reference implementation, tolerance, fixture).

**Protect.** The match review and its reasons; the sign stated before the run; the plain-word result sentences; code per test with "Python agrees to 1e-6"; the log's candour about anchoring; the checks chip; the figure presets; the package's file list; the Stata anchors in the wording (UI audit, section 3).

## 5. Build order

| Phase | When | What | Size | Needs from Rauf |
|---|---|---|---|---|
| **A. Pay the debt** | Jan 2027 | Full suite on both machines; every view opened in a browser (workbench, Browse, formula, AI, the 2-3 Dec charts); Linux CI with lint, types, build, fast tests and the goldens guard behind branch protection; Playwright WebKit in the browser checks; `uv.lock`; front end inside the wheel; `anora --version`. Small fixes: initials for new ids, the BH reason, `:focus-visible`, map follows panel, wordmark, remove an abandoned import, the colour rule. | M | Actions minutes; initials rule |
| **B. 0.1 alpha** | Feb 2027 | Start screen and New study in the browser; the finished sample and `anora demo`; check registry; three-layer card with next-check rules and disabled checks; one honesty rule; preamble cut. | M + M | Honesty rule A or B; next-check thresholds |
| **C. Data and paper** | Mar-Apr 2027 | Drop zone; parent mapping; retire; codebook editing; table editor; one button per format; manuscript templates; stale marks; Ready to submit; Explore as six questions. | L | Retire, not delete |
| **D. 0.5 beta** | May-Aug 2027, ready for a September course | Desktop shell, bundled Python, signed builds; settings out of `localStorage`; per-launch token; bundled basemap; catalog first three; course screens; Review as post-pull page; pinned notes; log merge; lock file; identity applied; manual v1 and "what leaves this machine"; problem report. | L + L | Tauri; signing paid; code licence; log-merge rule; first sources; identity; basemap default |
| **E. 1.0** | Sep-Dec 2027 | Updater (manual; automatic opt-in); project-format promise tested on fixture projects from 0.1 on; methods reference from the registry; catalog to five; WCAG 2.1 AA with axe; macOS and Windows nightly; a parity receipt per release; issue tracker and support statement. | L | Public repository and route; whether an update check may run unasked |
| **1.x** | 2028 | Panels: (unit, period) layers, two-way FE as a check, then event studies held to `did`, `fixest`, `csdid` (XL); the first logged model beyond OLS/Poisson, logit (M); absorbed FE held bit-for-bit to the dummy path (L); survey microdata aggregated by a recorded design-weighted recipe (L). | XL | Panels in the log or in checks first; which model first |
| **2.0** | 2029 | Spatial RD as a check, held to `rdrobust` (L); a crosswalk library (IPUMS GEOLEV, published district lineages) (M); SCPC and space-time Conley as checks (M each); a read-only project as one HTML file (M); PMTiles per project (L). | — | Each source's licence |

**Gates, timed on the three people's tasks, recorded in `docs/findings/`.**
- 0.1: the collaborator installs from the note alone, reads the sample's full result card within 10 minutes, and runs their own study to a package.
- 0.5: ten people on five machines (both systems, one without admin rights, one on software WebGL) finish course task 1 in under 30 minutes with no terminal; a three-person lab merges two logs with the chain intact.
- 1.0: fresh machine to the sample's first result in under 10 minutes online and 3 offline; to one's own OCHA country with a matched dataset in under 30; a paper table into Overleaf with no hand edit; four weeks of beta with no open bug that gives a wrong number, loses data or blocks install.

## 6. Risks and named tensions

- **Audience.** If Rauf keeps "one collaborator first" for 2027, phases D and E move a year and the course waits.
- **Verification before surface.** Two rounds of work have no recorded full-suite or browser pass. Phase A is not optional.
- **1.0 is cross-sectional.** Most applied work is panel (field audit). Nadia can use the long-difference bridge (years as columns, a difference in the formula box, a cross-sectional test), documented as a recipe. Panels touch the logged core and need new goldens (XL); before 1.0 they push 1.0 into 2028. Call: after 1.0. **Rauf: confirm, or make panels the 1.0 feature and accept the date.**
- **Rules that suggest checks shape what is looked at.** They are fixed, published, the same for everyone, and suggest diagnostics, not alternative specifications. What is opened is still invisible to a reader (idea 2).
- **Hidden must not become buried.** Every hidden thing stays one click from the full instrument; Rauf's complaint was burial.
- **The one-keystroke rule.** If parent mapping leaves large friction (300 identical names under a renamed province), the answer is a better upstream decision, never bulk accept.
- **Initials can collide.** The app asks for longer initials when the project already holds the slug under another `by`.
- **Two web engines.** WKWebView is untested with deck.gl, Monaco and 17 download and clipboard sites; WebKit runs in CI from phase A.
- **Fixture licences** block a public repository until the route is chosen (shipping audit Call: a new public repository from a clean tree).
- **Support on one developer.** A course of 30 means 30 Stata paths, proxies and OneDrive folders; the problem report is in phase D.

## 7. Three ideas flagged as surprising or ambitious

**1 (ambitious). The referee's report before the referee, written by rules.** Ready to submit verifies the package in a clean folder, then applies the next-check rules to every test the paper cites and writes a deterministic report: "Table 2, column 3 rests on 5 districts; the headline gives no p." "Test rn-4: residual Moran's I p = 0.01; the LM tests were not opened." "Figure 1 uses GADM; the package fetches it again (verified)." "Three tests in the paper are exploratory; the methods paragraph says so." No AI writes it and nothing is worded causally; each line is a recorded fact plus a published rule. Size M, after the registry.

**2 (surprising; needs Rauf). Count the checks that were opened.** A check is never logged, so thirty refits can be opened and the agreeing one reported, and the appendix will not show it. Proposal: opening a check appends a "looked" event (test id, check name, parameters, no statistic) outside BH, and the disclosure gains a clause: "and 14 on-demand checks were opened on these tests". Nothing new is computed and no golden changes; it extends "every try is counted" to the depth layer. Size S-M. **Rauf: is opening a check a try?**

**3 (ambitious). Newcomers start from a finished study and walk backwards.** The sample is a complete Testland study: a sealed plan, six tests (one hidden, shown struck through), a table, a figure, a verified package, one referee round. The first ten minutes are reading a result, opening its code, re-running it in Python, and opening the package README; the next ten are New study. Course task 1 is "reproduce Table 1 of the sample". The same project drives the browser checks and the clean-machine install test. Size S-M.

**Decisions asked of Rauf.** (1) the audience for 2027; (2) honesty rule A or B; (3) next-check thresholds; (4) initials for new ids; (5) retire, not delete; (6) log-merge rule; (7) Tauri and signing; (8) code licence; (9) first catalog sources; (10) basemap default; (11) identity direction; (12) panels after 1.0; (13) whether opening a check is a try.
