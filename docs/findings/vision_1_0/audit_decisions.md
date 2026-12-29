# Audit: decisions, open questions and the owner's intent (26 December 2026)

Read: docs/VISION.md, docs/ROADMAP.md, PLAN.md, the three COUNCIL_*.md, every SPEC_* and PLAN_*, SETUP.md, TEACHING.md, API.md, BUILD_GUIDE*.md (headings and rules), docs/findings/*.md (open items and decisions), design/gemini/*.md, README.md, and `git log`. **The clone is shallow** (`git rev-parse --is-shallow-repository` = true): only 75 commits are visible, all dated 3 December (23) or 11 December 2026 (52). The last commit is 953658c, 11 December 2026 21:11 -0500. Nothing has been committed in the 15 days since. History before 3 December is known only from the documents.

## 1. Rauf's fixed decisions (a vision must obey these)

| Date | Decision | Where |
|---|---|---|
| 26 Nov | Form: a local app, Python engine, browser front end. Rust set aside for the engine; allowed only as a Tauri wrapper later. | PLAN.md §6 #1 |
| 26 Nov | Audience: "Rauf and one collaborator first. Installers, onboarding and outside-user polish come later." | PLAN.md §6 #2 |
| 26 Nov | Code is deterministic export only. Stata, R and Python all first-class; an estimator is not added until all three agree. | PLAN.md §6 #3, #4; §5 |
| 26 Nov | A plain local folder, cloned from the private repo `RaufNawaz/anora`; not Google Drive. Name: Anora. | PLAN.md §6 #5, #6 |
| 26 Nov | Copy out of Shrines; never write to it. | PLAN.md §6 #7 |
| 26 Nov | GADM and OCHA COD-AB both built in; OCHA the default where it exists ("use OCHA if it is the better one"); one source per project, never a mix; GADM geometry fetched per machine, never committed or shared. | PLAN.md §6 #8; SPEC_PHASE_0_1 §147-159 |
| 26 Nov | India is the second country and the scale test. | PLAN.md §6 #9 |
| 26 Nov | Disputed rows: keep every row as the file has it; the project chooses its study area; "Anora takes no position on what the rows mean." | PLAN.md §6 #11 |
| 26 Nov | Design before code. Both machines have Stata and R (StataNow 19.5, R 4.6.1). Copy the fixture data. | SPEC_PHASE_0_1 §11 |
| 30 Nov | The level-0 label is the user's wording ("India (incl. disputed territories) or something"), stored as `[study_area] label`, shown with a "your label" tag; never an Anora default. | COUNCIL_2026-11-29 "For Rauf"; COUNCIL_2026-12-01 #10 |
| 1 Dec | "go with your recommendations on all of them" (council 3): checks panel says no outside figure is compared; touch sizes follow `any-pointer: coarse`; MapView split now, test hooks gated behind `?debug` later. | COUNCIL_2026-12-01 |
| 1 Dec | No instanced-hexagon fallback for software WebGL; the app names software rendering instead. | COUNCIL_2026-12-01; findings/windows_first_run.md §8 |
| 1 Dec | Project store: Parquet layers plus text files (no DuckDB). Formats in order CSV/.dta, Excel, rasters, .rds. Projects created from the CLI "for now; a start screen ... later". Local runs: one at a time, 300 s limit. Uploaded data copied to `build/sources/`, never committed. Fuzzy matches: no bulk accept, one keystroke per row. | PLAN_PHASE_2_3 "Decisions" 1-8 |
| 2 Dec | Word tables as a hand-written .docx (no new dependency). Vector (SVG/PDF) or PNG map export allowed. | VISION build order, phases 2-3; "Tensions" |
| 11 Dec | **AI reversal**: "AI is optional and off by default. The researcher connects their own key. Nothing is sent to a provider without a grant from the researcher for that kind of access. Anora works fully with no AI." Replaces "no AI model or assistant" of 26 Nov. The AI calls the app's tools and never computes a result. | SPEC_WORKBENCH §3; VISION fixed constraints; PLAN.md Phase 4 |
| 11 Dec | Blinding stays: "you posit a hypothesis and run it and only see the results after." | SPEC_WORKBENCH §1 |
| 11 Dec | A code-made variable comes back into the app, usable as an outcome (option "A"). | SPEC_WORKBENCH §4 goal 4 |
| 11 Dec | A left rail in study order (option A, "matches the VS Code picture he gave"); spec approved. Later the same day: the open section is a docked column beside the map, "not a card over it"; the rail is one data-driven list on tokens with stable class names. | SPEC_NAVIGATION §2-3; PLAN_NAVIGATION header |
| 11 Dec | Full test suite and browser check postponed "until the laptop is on a charger". | ROADMAP known limits; PLAN_WORKBENCH_A; PLAN_WORKBENCH_CONTRACT |
| standing | Results never worded causally; nothing invented; every source pinned (URL, licence, SHA-256); every importer has hard checks; native support recorded; numbers tested against Stata and R; goldens and tolerances never edited; new statistics only in on-demand checks, never in `stats/run.py`; macOS and Windows; server on 127.0.0.1, every write a POST behind the Origin guard. | PLAN.md §2; VISION; ROADMAP "Where things live"; SPEC_WORKBENCH §5 |

AI anti-goals fixed in the spec (unconfirmed calls but treated as rules in code): the AI never confirms a match, seals or amends a plan, hides a test, deletes data or exports; no API key in the project, log, recipe or export (SPEC_WORKBENCH §4).

## 2. Open decisions still waiting for Rauf

**From VISION.md "Tensions" (2 December 2026), unanswered:**
1. Merging two co-authors' logs: a merge line with two parents (the chain becomes a graph) or re-chaining one side. `anora review` reports divergence; "nothing merges logs yet." This blocks VISION day-step 10 (co-author pulls from git).
2. Fragility's "most influential unit" at leverage 1 (Islamabad, Cook's D about 5 from rounding). Fixing it changes four Pakistan goldens' `frag.top`/`frag.lev`; Anora reproduces the viewer until he rules.
3. The default cell cap (60,000, `grid.DEFAULT_CELL_CAP`) or about 130,000 (India at resolution 6). Measured: 60 fps on a GPU; 2 s a frame on software rendering at 17,877 cells.
4. GADM unit names in exports (`results/log.jsonl`, `results/log.json`, `paper/`): facts a paper states, a README note, or ids when boundaries may not travel.
Also named, not asked: a hash chain proves nothing until anchored outside the machine; merged logs change BH p-values after the fact.

**From VISION build order, "Needs from Rauf" column:** phase 10 DuckDB as a read layer; 11 tile tooling; 12 which sources first, and keys for ACLED/EOG; 14 Tauri and code signing; CI: GitHub Actions minutes on the private repo. A spatial model in the log (lag, error, Durbin) "is a new model in the log, a decision" (they exist only as on-demand refits).

**From ROADMAP.md "Open decisions" (3 December 2026):** (1) light `--div-3` neutral #e7e2d8 (1.15:1) darkened to #d9d1c3?; (2) k-medoids ties, 45 of 17,000 cases differ from R's pam, full parity about 8x the time; (3) distance bands on the sphere or the WGS84 ellipsoid (0.3% apart), and the 100-neighbour cap or a user-set band; (4) Gi* of a unit with no neighbour (left out; spdep computes it); (5) box/percentile ties: mapclassify's rule or GeoDa's. ROADMAP feature table: #13 re-run at several H3 resolutions (MAUP) "open decision (Rauf)"; #10 boundary years "large; to plan" (stale: phase 5 crosswalk screens and Data's "Boundary years" tab are built); #12 spatial RD "later".

**Unconfirmed "Call:" items (choices made for him):**
- SPEC_WORKBENCH §8 (11 calls, 16 items): editor opens all text files, writes only `code/`; one code language per project; edited-code runs logged and counted in the disclosure but outside BH; Keep needs a label; the formula box writes code, never a variable; the main file ships in one language, three-language code only for logged tests; AI never confirms/seals/hides/deletes/exports; row access granted per dataset, edit/test/add-data per session at most, run-code asked every time; one main file per unit level; a file sees only earlier code-made variables; `rebuild` re-runs code files without asking; a code-made variable is blinded if its text names a blinded variable; API and CLI refuse blinded variables (built); prompts and replies not stored, tool calls are; key in the settings folder or an env var; Anora as an MCP server waits.
- SPEC_NAVIGATION §7 (6): study order with AI apart; rounds under Paper, log under Test; header buttons removed, checks chip kept; one section open; opens on Data with no dataset; rail marks. (The spec as a whole was "approved by Rauf on 11 December 2026", PLAN_NAVIGATION, so these are probably settled; not recorded item by item.)
- SPEC_SETTINGS §7 (5): settings in the browser, never the project; docked default, floating a setting; no control over data palettes; off-machine `url(`/`@import` warned not blocked; shareable theme files wait.

**From the councils, still open:** the word "parts" for level-0 rows; India's long label wrapping on a phone tab; whether commas separate GADM's alternative names (asked 30 Nov, listed open again in council 2); warm light basemap "waits for the palette to be approved"; `fill-antialias: false` on fine levels; phone sheet animation; test hooks still in the production bundle.

**Visual identity:** design/gemini README "Status, 26 November 2026: drafted, none run"; `out/LOG.md` has no rows. Direction A (survey sheet), B (instrument) or C (cut paper) not chosen; `00_style_block.md` "a proposal that Rauf has not approved"; ochre #C8862A measures 2.75:1 on paper (findings/phase_1_review.md #8); WCAG check of the brand pairs not done. Licensing of AI-generated images "if the repository becomes public" undecided.

**Housekeeping questions:** the collaborator's GitHub username ("Open: Rauf will send the username when he has it"; the repo "has no collaborator until then") and their Stata/R versions (SPEC_PHASE_0_1 §11). `npm audit` 11 advisories (3 moderate, 8 high) "to resolve before anyone else installs it" (phase_1_review #9; windows_first_run: "not looked at").

## 3. Planned and not built

**VISION phases 10-14 and CI:**
- 10 Scale: partly. Rasters read in bands; LAPACK above 200 columns; 5,000 hexagons with 578 dummies, every check 53 s. Not done: absorbing fixed effects (India 600,000 x 700 = 3.4 GB dense design). DuckDB read layer not decided.
- 11 Vector tiles (PMTiles, feature-state, a pinned offline basemap): nothing. Consequence visible in the sandbox: the basemap host is blocked and the map is a plain background; a local-first app still depends on a remote basemap.
- 12 Source catalog (WorldPop, VIIRS, RWI, travel time, OSM, DHS, UCDP, PM2.5): nothing. PLAN.md Phase 2 promised "a starter catalog of global sources that work for any country out of the box". VISION day-step 2 depends on it.
- 13 Panels (unit x period, two-way FE, event studies): nothing.
- 14 Distribution (lockfiles, `export --verify` in a clean environment, Tauri desktop app with a start screen): nothing. Install today is `git clone`, a venv, `pip install -e ".[geo,server,dev]"`, `npm ci`, `npm run build` (SETUP.md). There is no Python lockfile and no `.github/`.
- CI (macOS + Windows matrix, a guard on goldens and tolerances): nothing.
- VISION day-step 1, "New study from a start screen: a typed question (outcome, exposure, unit, period)": not built; projects are made with `anora new` only (PLAN_PHASE_2_3 decision 4).

**PLAN.md "Later":** panels; DiD and event studies; spatial RD at borders; survey microdata with weights; "sharing a read-only project as a single HTML file (what the current viewer is)". None built. ROADMAP adds spatial RD (#12) and multi-resolution MAUP re-runs (#13).

**Known limits (verification debt):**
- Explore charts of 2-3 December (rates, map classes, cluster profiles): "checked by `tsc` and the build, not yet in a browser"; full suite last run before them.
- The workbench (Browse, Code view, formula box, notes, AI panel), merged from five parallel builds: "none of it has been opened in a browser, and the full test suite has not been run since. Rauf postponed both." SPEC_WORKBENCH §7 had required "Before A: run the full test suite and open the Explore charts ... in a browser"; that step was skipped.
- The last two commits (1857a30, 953658c) adapt the browser checks to the rail, so `verify.cjs` was at least partly run after the rail; no document records a full passing run since 1 December (council 3: 335 checks on India, 331 on Pakistan).
- The formula is not recorded in a kept variable's codebook entry (spec 7 C).
- Not tested ever: a real High Contrast theme, a real screen reader, a real driver reset, a touchscreen laptop, context loss on macOS (council 3).
- Phase 1 review leftovers: distortion measured over the bounding box, not the outline (#1); bundle split (#10, though Monaco and KaTeX are now lazy); antimeridian countries (#11); local provider cannot take a layer name (#7).
- Stale documents: PLAN.md still says "Status: planning only. Nothing is built."; README status is dated 2 December; ROADMAP's title date is 2 December; design/gemini status 26 November.

## 4. Trajectory: what the commits optimized for

From the documents and the 75 visible commits:

| Dates | Work | Optimized for |
|---|---|---|
| 26 Nov | PLAN, SPEC_PHASE_0_1, BUILD_GUIDE, findings | design before code; measured facts |
| 26-29 Nov | Phase 0 port with goldens; Phase 1 frames for India and Pakistan | parity, honesty about sources |
| 29 Nov-1 Dec | Three councils, 72 items, all built | map craft, accessibility, words, Windows |
| 1 Dec | Windows first run; PLAN_PHASE_2_3 | a second machine |
| 2 Dec (one night) | VISION phases 1-9 and 15 built | trust and publication (hash chain, plan sealing, referee mode, paper outputs, teaching) |
| 2-3 Dec | A build loop adding statistics until stopped | **breadth of statistics**: GeoDa/spdep/Stata parity (SKATER, k-medoids, k-means, Gi, EB rates, box maps, silhouettes); `analysis/more.py` holds 37 on-demand check functions |
| 11 Dec | Workbench (5 parallel builds), AI, blinding on every path, left rail, Settings, then browser-check fixes | **a working surface for other people**: code, navigation, customisation |

Read of it:
- The engine is broad and deep. README's status paragraph runs to about 1,250 words (README.md lines 5-13) listing estimators and checks; every one is matched to Stata, R, statsmodels, spdep, spreg or GeoDa. Breadth of statistics is no longer the gap.
- Trust infrastructure is deep and keeps being hardened (15d6a81 closes blinding "on every way in"; 97c393f, 7fcb403 for the AI). This is Rauf's identity for the product and should be kept, not extended for its own sake.
- 11 December marks a pivot from engine to surface, triggered by Rauf's own complaints ("everything is hidden under conjectures"; "everything is coming as a pop up"). Fifty-two commits in one day, merged from parallel builds, with verification postponed.
- What the product lacks, by implication: (a) a first-run and a start screen (no way to make a project in the app); (b) installation for anyone who is not a developer; (c) data getting in without hunting (the catalog); (d) a verified, browser-tested whole (the debt above); (e) a visual identity (none approved, no icon); (f) collaboration that actually merges (the log-merge decision); (g) offline maps (no pinned basemap); (h) a guided path through a study: the rail orders sections, but each section is still a long form (desk_test.png: a long conjecture form with every field, disabled tabs explained in grey text). The surface exposes the engine's breadth; nothing yet curates it.

## 5. Rauf's evident values and taste

Quotes, dated:
- 11 Dec: "make the UI more usable; right now everything is hidden under conjectures" (SPEC_NAVIGATION).
- 11 Dec: "right now everything is coming as a pop up; there should be a settings panel you can open to change all the UI styles so people can adjust it accordingly, and add CSS capability or something in order for people to customize as they want." (SPEC_SETTINGS)
- 11 Dec: "I open a folder on my computer with files ... like VS Code." Every conjecture "creates a new file for that conjecture and I can open it, edit the code and run it and then put it back into my original file", "creating new variables along the way", "at the end I can merge it into the file and run." (SPEC_WORKBENCH)
- 11 Dec: researchers "should have the ability to connect AI to it if they want to"; the AI "should be able to interact with everything but the person should be granting permissions"; "link your API".
- 11 Dec: "the ability to add multiple datasets and also browse them", "create new outcome variables", "a math feature where you can work out the math of creating new variables", "some LaTeX capability to write the math."
- 11 Dec: blinding: "you posit a hypothesis and run it and only see the results after."; replication: "you take the lead."
- 2 Dec: "plan a blue sky vision and then work on implementing that"; "research what features people would want and then add them".
- 1 Dec: "build this as an app that can take in any countries files load them and then work on connecting stata and R and then running conjectures ... a tool that people can load their datasets onto, connect their tools and then work with."
- 1 Dec: a visual-polish pass, "professional, academic".
- 1 Dec: "go with your recommendations on all of them". 26 Nov: "yes follow your recommendation"; "have GADM and OCHA"; "use OCHA if it is the better one". 30 Nov: "it should say India (incl. disputed territories) or something."

What these show:
1. **He thinks as an applied economist who uses Stata and R daily.** His picture of good software is VS Code: a folder, files, tabs, run, merge into a main file. He wants code to stay first-class next to forms, and three languages kept equal.
2. **Research integrity is non-negotiable and he states it in practice terms**: blinding, pre-stated signs, every try counted, nothing guessed. He reversed "no AI" but bounded it with grants and person-only acts; he did not loosen any trust rule.
3. **Usability complaints are concrete and spatial**: things "hidden", things "popping up". He prefers docked columns to floating cards, one click to every stage, the map always visible.
4. **He delegates detail and expects good defaults**: most rulings are "go with your recommendations"; he picks among options shown (rail A, workbench A) rather than specifying. A vision should offer two or three choices with a recommendation.
5. **Customisation as respect for other users** ("so people can adjust it accordingly"): he imagines researchers who will not agree with his taste.
6. **Frugal with dependencies and honest about limits**: hand-written .docx rather than a library; a notice for software WebGL rather than a fallback; no source label invented ("disputed" recorded as his wording).
7. **Breadth-seeking, then pruning by complaint**: he asked for "what people would want ... add them", got dozens of estimators and checks, then found the UI buried. The next stage he will likely want is curation and flow, not more features.
8. **Works on a laptop, often on battery**; verification gets postponed for practical reasons. A product plan should make verification cheap (CI) rather than rely on him plugging in.

## 6. Audience, as stated and as implied

- Stated and never revoked: "Rauf and one collaborator first. Installers, onboarding and outside-user polish come later." (PLAN.md §6 #2, 26 Nov). The collaborator is unnamed and has no access yet (SPEC_PHASE_0_1 §11).
- Drift on 11 December, in specs written from his words: "Anora is becoming an app other researchers use, not only Rauf." (SPEC_WORKBENCH §1); "Anora is for many researchers, and they will not agree on how it should look." (SPEC_SETTINGS §1); 1 Dec: "a tool that people can load their datasets onto". This contradicts "installers later" in spirit: the next audience is other applied researchers, and the product has no installer, start screen or catalog for them.
- Students: teaching packs exist (`anora course new / task / grade`, TEACHING.md); a course project in git, students run `anora rebuild` and hand in `anora export --zip`, graded by refitting each specification. This assumes students can install from a clone, which SETUP.md shows is a developer procedure.
- Referees and co-authors: `anora verify`, `anora review`, referee rounds, AEA/REStud README in the package. Referees are an audience who never install the app's UI.
- Countries: Pakistan (parity), India (scale), "any country" (OCHA/GADM/local). Disputed-territory handling and GADM non-redistribution are designed in, which points at South Asia and other contested regions as the home ground.
- Open hints for "next": public repository (design/gemini README mentions licensing "if the repository becomes public"); `npm audit` "before anyone else installs it"; code signing and Tauri in phase 14; Anora as an MCP server "waits".

## For the drafters: tensions to resolve, not ignore

1. The audience decision (one collaborator first) and the 11 December intent (many researchers) disagree; a vision should ask Rauf to restate the audience, and size distribution (phase 14) accordingly.
2. Verification debt comes before new surface: two rounds of work (2-3 Dec charts; 11 Dec workbench, rail, settings) have never had a recorded full-suite and browser pass.
3. Five product-shaping decisions are blocking whole stories: log merging (co-authors), the catalog's first sources and keys (data in), Tauri and signing (install), the cell cap (India), GADM names in exports (sharing).
4. The visual identity was prepared on 26 November and never run; a "usable final product" needs an icon, a direction and a start screen, and Rauf has a Gemini subscription and prompts ready.
5. No new statistic is needed to make the product usable; constraint: any that are added go only into on-demand checks.
