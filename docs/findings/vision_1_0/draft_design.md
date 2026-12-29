# Anora 1.0: design direction (draft, 26 December 2026)

*One of four blue-sky drafts; lens: creative and design direction. Grounded in the five audits of 26 December 2026, in `web/src/tokens.css`, `settings.css`, `Rail.tsx`, `ResultCard.tsx`, `ResultExtras.tsx`, `main.tsx`, `index.html`, `design/gemini/*.md`, and in the screenshots in `scratchpad/shots/` and `scratchpad/vision/ui_shots/`. Contrast ratios were computed here with the WCAG 2.x formula (`scratchpad/vision/contrast.py`). Nothing in the repository was changed. Sizes: S days, M 1-3 weeks, L 1-2 months, XL a quarter or more.*

## 1. The product in one paragraph

Anora 1.0 is a desktop workbench where a researcher opens a study, sees her country on a map, brings data onto its units, and leaves with results she can cite and a referee can re-run. The interface has one job beyond the engine: to put the three things that matter for this step in front of her and keep the other three hundred one click away, findable by name, never deleted. Its look is a printed research sheet: paper, ink, one pencil blue for what she is pointing at, and one ochre seal for what has been recorded and cannot change. The map is the canvas and always shows what the open column is about. A result is a plate: the hypothesis above, the number in the middle, the plain-words verdict and its caveats below, and a provenance line at the foot (log id, hash, BH family, Stata/R/Python parity) that makes it citable.

## 2. Who it is for

| When | Who | What the design must do |
|---|---|---|
| 0.1 alpha (early 2027) | Rauf and one collaborator | Remove what they already named: "everything is hidden", "everything is coming as a pop up" (11 December) |
| 0.5 beta (mid 2027) | A lab or course, 5-30 Stata users | A start screen, a sample that gives a full result, a result readable in one screen, no terminal |
| 1.0 (late 2027) | Researchers who did not choose Anora; referees sent a package | A methods reference in the app, a verify screen, a result object they can paste into an e-mail or slide |
| 2028-2029 | Co-authors in parallel, teachers, readers of a published paper | Notes pinned to units and results; a read-only study file that opens offline; time on the map |

The audience conflict (PLAN.md §6 #2 against SPEC_SETTINGS §1) is real. This draft designs for the beta's Stata user; where a proposal would slow Rauf down, his path wins and the newcomer gets a disclosure, not a wizard.

## 3. The big moves

### Move 1. One identity: survey-sheet chrome on Modern structure

**Call:** a synthesis, named **Sheet**. Keep everything measured in `tokens.css`: the token names, radii, motion durations, every data palette, the status colours and their icons. Replace the chrome's values with the survey-sheet palette of `design/gemini/00_style_block.md`, with three corrections. The mark is drawn as SVG code (the route `design/gemini/06_svg_as_code.md` proposes), so the Gemini prompts need not be run and no image-licence question arises.

**Why not Modern as it is.** It reads as generic SaaS (UI audit §4). Azure means selection, the primary button, the level pill, the rail marks and Explore's histogram bars at once (`dark_explore.png`: azure bars beside an amber map palette). Anora's deliverables are print artefacts: booktabs tables, journal-width figures, a methods paragraph, an AEA README. The chrome should look like what it produces.

**Why not survey sheet as drafted.** Ochre #C8862A is 2.75:1 on paper #F6F3EC, so it cannot carry text. It is 1.32:1 from `--data-1` #dc9f4c, so as a selection colour it would vanish into the amber data palette. Teal #2F6F73 is the low end of the diverging and bivariate palettes (`--div-1` #01665e, `--biv-3` #1c9083), so as an accent it would collide with residual maps.

**The Sheet palette (light):**

| Token | Modern | Sheet | Measured |
|---|---|---|---|
| `--bg` (desk behind panels) | #e9ecf0 | #EFEBE2 | — |
| `--surface` (a sheet) | #ffffff | #FBFAF6 | ink on it 14.99:1 |
| `--surface-sunk` | #f4f5f7 | #F3F0E8 | muted on it 5.31:1 |
| `--text` (ink) | #0f1216 | #1B2430 | 14.99:1 |
| `--text-muted` | #5b6372 | kept | 5.79:1 |
| `--border-control` | #8a93a2 | #7D8594 | 3.56:1 (the old value falls to 2.97:1 on paper) |
| `--accent` (pencil blue: selection, focus, links) | #0b62d6 | kept | 5.39:1 on surface, 4.94:1 on sunk; white on it 5.63:1 |
| `--primary` (new: primary button) | the accent | ink, paper text | 14.99:1 |
| `--seal` (new: recorded, pinned, sealed) | — | #C8862A as fill with ink text; #8A5A12 as text | 5.14:1; 5.66:1 |
| `--map-plain` | #f3f4f6 | #F1EEE6 | — |

Dark: ink is the surface (#1B2430 on `--bg` #141A22), text paper #ECE8DF (12.8:1), muted #9AA3B0 (6.14:1), pencil blue #6FA6FF (6.39:1), seal #E0A63A (ink on it 7.22:1). The data palettes keep their dark variants.

**Three colour rules, enforced by tests:**
1. **Pencil blue never prints.** The accent is the colour of the reader's attention: selection, focus, links, the current rail item. A unit test renders every export kind (`figure.ts`, `paper/*.py`) and fails if `--accent` appears. Explore's histogram moves to `--data-3`.
2. **Ochre means recorded.** The seal appears only on what is fixed: a sealed plan, a logged test's id, an anchored chain, a pinned source's SHA-256, a confirmed match verdict. Nothing provisional is ochre.
3. **The map's colours belong to the data.** No chrome colour is drawn on the map except the selection outline (`--map-select`).

**The mark.** Today there are two marks and no wordmark: a black hexagon in the header and a teal favicon in `index.html`; "Anora" appears only in the browser tab. Proposed: **the seven-cell hexagon**, a hexagon divided in the H3 aperture-7 pattern (one centre cell, six around it), ink outlines of constant weight, the centre cell ochre. It states a fact about the product (each H3 cell has seven children; the frame nests units and hexagons) and carries the seal. At 16 px it reduces to a hexagon with an ochre centre. The wordmark is "Anora" in the serif below at its display optical size. Both live as SVG; macOS and Windows icons are rendered from them in the build.

Size: M (tokens a week; mark and icons days; then a pass over every `*.css` for literal colours).

### Move 2. Two faces: a serif for what is read and cited, Geist for what is operated

`main.tsx` says the app bundles "Geist for everything, and the serif (optical sizes, with its italic for a conjecture as stated) for a figure's words". Only Geist is bundled; `figure.ts` uses `Helvetica, Arial, sans-serif`; the "A serif" setting in `settings.css` falls back to whatever Iowan, Charter or Georgia the system has. The intent is right and unbuilt.

**Call:** bundle **Source Serif 4** (SIL OFL, variable, optical sizes, true italic).
- **Serif:** the hypothesis as stated (italic), a result's verdict sentence, the methods paragraph, sheet titles, the wordmark, every exported figure's words, the plate. What ends up in a paper is set as a paper sets it.
- **Geist:** every control, label, table head, menu, chip and count, with tabular figures (already in `app.css` line 33).
- **Mono:** code and hashes only.

**Scale.** Today it stops at 20 px (`--fs-xl`), which is why a 4,408-px card has no landmarks beyond 14-px bold h3s. Add `--fs-2xl` 24 px (sheet titles, serif) and `--fs-3xl` 32 px (a result's headline number); h3 at 15 px semibold with 24 px above; reading text in the serif at 15 px with a 66-character measure.

Size: S-M (about 400 KB in `dist`, not measured; SVG and PDF export must embed or outline the face).

### Move 3. The map is the canvas, and it follows the work

UI audit problems 11-13: Explore at Districts leaves the map at Provinces with "Data None"; a test does not draw its variables; opening Data pushes the Island district off screen; offline, a permanent "Basemap unavailable" pill sits over the map.

Four rules, each a check in `verify*.cjs`:
1. **The map shows the open column's subject.** Explore sets the level and variable; a result draws its outcome, with a toggle to standardised residuals (`--div-*`); Data draws the selected dataset. The header's Data menu reads "Following: rauf-1 / welfare" with a pin to stop following.
2. **The map refits to the space left** when a column opens, closes or resizes (`fitBounds` with left padding equal to rail plus panel). The zoom buttons sit in that rectangle's corner.
3. **A plain map is designed, not failed.** With no basemap, a faint graticule and the frame's coast in heavier ink; the footer says "Basemap: none (offline)"; the pill goes. The bundled Natural Earth basemap (ship audit §2.5) is styled in Sheet. An online basemap is opt-in, with "Tile requests show the area on screen to the tile host."
4. **Selection is a pencil outline**, never a fill.

Size: M; per-project tiles are VISION phase 11 (L).

### Move 4. A result is a plate

The result card is one flat column: 4,408 px, 73 buttons, 28 selects, about 1,190 words for a five-unit OLS, with no `<details>` in `ResultCard.tsx` or `ResultExtras.tsx`. Its content is excellent; its form puts "One district, West Upper, decides it" on screen two.

**Screen: Result plate.** 640-720 px wide. Parts A-E fill the first screen at 1440 x 900.
- **A. Hypothesis band.** Serif italic 20 px: "Districts with more clinics have higher welfare." Below, Geist 12 px muted: "Stated before the run · expected sign of clinics: + · welfare · 5 districts · OLS, robust (HC1)". At right an ochre seal: "rauf-1" and the first 8 characters of its hash. "Planned (plan sealed 14 Jan 2027, a1b2c3d4)" or "Exploratory", from `plan_status`, which `/api/analyses` already returns.
- **B. The number.** The coefficient at 32 px, its 95% interval as an ink bar across a zero hairline, the sign check in words: "+, as expected". When p is withheld: "No p-value · 3 residual degrees of freedom (needs 10)" in muted text, not a row of dashes.
- **C. The inference ladder.** A strip of cells: robust p; Conley p at 50, 100, 200, 500 km; placebo p; the headline p heavier, labelled "the largest of these"; BH-adjusted p with "across 7 hypotheses (9 tests, 2 without a p)". This shows that the headline is the maximum and answers problem 6 ("0 distinct hypotheses" beside "1 test") by saying why the counts differ.
- **D. Read with care.** At most three one-sentence lines in a fixed order (p withheld, one unit decides the sign, leverage, residual Moran's I, few clusters), each linked to its check; then "and 2 more".
- **E. Next checks.** Two or three, chosen by published rules on the logged test, never by an AI: few clusters → wild bootstrap; residual Moran's I significant → LM tests; 0/1 outcome → logit; one unit decides the sign → DFBETAS. Each gives its reason: "Because one district decides the sign".
- **F. Map toggle and inset.** Outcome or residuals on the main map; a 160-px inset for export.
- **G. All checks (31).** Collapsed (Move 5).
- **H. Provenance foot.** "Anora 1.0.2 · testland · log rauf-1 · sha256 9f3e…c1 · data id 4b7a… · 26 Dec 2026 09:50 UTC". Chips: "Stata · matches to 1e-6 on this computer, 26 Dec", "R · not run", "Python · matches to 1e-6". "Copy citation" gives: `Anora log rauf-1 (sha256 9f3e…c1), project testland, 26 December 2026.` The line "These are associations among districts, not among people" stays above the foot, in the serif.

**The plate as an object.** "Save the plate" writes a one-page PDF and PNG (A4, Letter, or 1920 x 1080) through the `figure.ts` composer: parts A-D, the inset and H, in ink and data colours only. A co-author receives a page that says what was claimed, what came out, what to distrust, and where it sits in the chain. Every number on it is already in the log entry.

Size: M; the export S-M on top of `figure.ts`.

### Move 5. Hundreds of checks, three at a time

37 check functions over 40 estimator modules, each wired through eight files (engine audit risk 5). The design answer and the engineering answer are one object: **a check registry** (engine audit, M) in which each check declares its question group, applicability rule, the sentence given when it cannot apply, its reference implementation and tolerance, keywords and blinding inputs. The UI is generated from it.

**Screen: All checks drawer.** Grouped by the question each check answers:

| Group, as written on screen | Examples |
|---|---|
| Does one place decide it? | dominance, dfbeta, jackknife, avplot |
| Is space doing the work? | lm, lag, residual_lisa, correlogram, regimes, gwr |
| Is the inference right? | wildboot, permutation, equivalence |
| Is the outcome's form right? | logit, tobit, ppml, negbin, zip, hurdle, gamma, boxcox |
| Is the line the right shape? | spline, interaction, quantile, predictions |
| Is something left out? | sensitivity, iv, mixed |
| Does it hold at other units? | units, predictive |
| Comparing and combining | joint, lincom, compare, weighted |

Each row: a plain name ("Refit with the outcome as 0 or 1 (logit)"), its reference in muted text ("checked against Stata `logit`"), and a state: available; run, with a one-line result; or **not applicable, with the reason before the click** ("welfare is not 0 or 1 in every district"). Problem 4 goes away.

**One threshold, stated.** The headline withholds p at 3 residual df while Breusch-Pagan prints p 0.3186 on the same five units (problem 5). Each such check carries: "The headline withholds p below 10 residual degrees of freedom; this check uses its own reference distribution." Rauf: whether checks should follow the headline's threshold (on-demand output only; the log is untouched).

**The palette finds depth.** `Palette.tsx` has 39 navigation items; "moran", "hot spot" and "regression" find nothing. Fed by the registry, it finds every check, Explore tool, export kind and Settings group by keyword. Opened over a map unit or a log row, it lists that object's actions first (Linear's pattern): "Test at every unit", "Open its code", "Show in Browse".

Size: registry M (engineering); drawer and palette M.

### Move 6. A way in: shelf, new study, a sample that gives a result

No route creates a project (engine audit §1). The demo's only dataset has five districts, so the first test returns dashes (problem 2): the first lesson is that nothing can be tested.

**Screen: Start ("the shelf").** Paper, the wordmark at 28 px top left, version and a manual "Check for updates" top right. Left third: Open a study, New study, Open the sample, Verify a package. Right: recent projects as 240 x 180 cards, each drawing its own study-area outline from its display geometry in ink with a faint hexagon grid, then the name (serif), the study-area label with its "your label" tag, the boundary source, and "12 tests · opened 3 days ago · chain not anchored". A moved folder shows "Not found at …" with Locate.

**Screen: New study.** Four steps on one page, each collapsing to a summary line when done: *Where* (country by name or ISO3; OCHA COD-AB, GADM "fetched on this computer, never shared", or your own files; offline, own files come first); *Which parts* (level-0 rows with small outlines, all ticked; the label field with its "your label" tag); *Hexagons* (resolution, with the cell count and draw cost shown before choosing); *Build* (download bytes against expected size, SHA-256, then the seven frame checks appearing with their measured values). Errors in one sentence, raw text behind Details.

**The sample.** A larger made-up country generated as Testland is (`tests/synthetic_project.py`): proposed 4 provinces, 48 districts, about 1,200 hexagons, three datasets, one point layer, labelled "Made-up data" on every panel. It opens on a guided first test with the hypothesis written and the expected sign blank: the one thing the newcomer must do is state the sign, the habit Anora exists to teach.

**First run, once.** One screen: initials for test ids (problem 7: `author.py` slugs `git config user.name`, so the demo's test is "#claude-1" and Rauf's would be "#rauf-nawaz-1", the column head of every paper table; Call: ask once, default to the git name's initials, ids already logged never change); theme; whether updates may be checked (off by default). Nothing about AI until the researcher opens AI.

Size: sample S; shelf and new study M, with the launcher (ship audit, 0.5 beta).

### Move 7. The voice: lead with the fact, keep the reason one click away

The voice is precise and honest, the house style's best asset in the UI. Its fault is placement: 60 words of BH preamble before the Test form's first field; "The analysis log: 0 tests" as the eyebrow of Explore, Plan and Paper; "Result: run a test first. Curve: run a test first." as body text (problem 20).

Rules for interface text, written as a page in `docs/` and checked in review:
1. No more than one sentence before a form's first control; the rest behind a "Why" link that opens inline, never as a popup.
2. A label is a noun phrase; a sentence is a fact or a reason.
3. Every refusal says what would make it possible: "Cannot run: state the expected sign of clinics."
4. Stata's words where Stata users look for them (the "as Stata's `vce(cluster)`" anchors stay).
5. Terms of art (Conley, BH, LISA, leverage) carry a dotted underline that opens their methods-reference entry, with the reference program and tolerance from the registry.
6. Counts agree, or the line says why they differ.
7. Disabled tabs are drawn disabled, the reason in a tooltip and `aria-describedby`.

Examples: the Test preamble becomes "Every run is logged and counted. Why"; "Composite (needs two columns with a direction at one level)" moves from the header to Explore as "Combine two columns"; the header's internals line becomes the study's name and label.

Size: S-M, spread across phases.

### Move 8. Paper that is paper-ready, and a screen for the referee

The paper table reads "Test claude-1", "clinics", "Headline p —", "Conley cutoffs (km) 50, 100, 200, 500", with no relabelling or reordering in the app (problem 8). Each output shows "LaTeX Markdown LaTeX Markdown Word CSV", the pairs told apart only by icon (problem 10).

**Screen: Table composer.** Ticked tests as columns; a live booktabs preview in the serif at journal width. Click a row label to rename it ("clinics" → "Clinics per 10,000"), drag to reorder, untick to omit (omitted rows are named in the note). Column heads "(1)", "(2)" with log ids in the note. Labels are stored in `paper/labels.toml`, tracked, so they travel with the package and fill the codebook's label field. One Export button with a format menu, one Copy. Outputs the ticked tests cannot make are not shown.

**Screen: Figure composer.** A live preview at true size (3.5 in, 7 in, 1920 x 1080), words in the serif, a colour-blindness preview (Datawrapper's idea), the primary button in `--primary` ink.

**Screen: Verify a package.** Drop a zip: each AEA README section, the manifest, the chain and each script's re-run as a row with pass or fail and the measured difference. Run on the researcher's own export before she sends it: "This is what a referee running `anora verify` will see." The engine is A (`export/verify.py`); the screen is M.

## 4. Layout, the other screens, motion, access

**Three zones, kept** (11 December: rail in study order; the open section docked beside the map, "not a card over it"):
- **Rail** 72 px, order unchanged. The mark and the study name move to its top; the header becomes one 44-px line: level switcher, find, checks chip, chain badge, palette.
- **Chain badge** (engine audit §4): an ochre seal reading "9 lines · anchored in commit 4e1a" or "not anchored"; click for the hash, "Copy as anchor", and the existing `NOT_ANCHORED` sentence.
- **Column** with two snap widths, 420 (working) and 720 (reading); title row pinned.
- **Map** takes the rest, at least `--map-min-w` 320 px.
- **Focus ring on `:focus-visible` only** (problem 18); the sheet's h2 still receives focus on open.

**Screen: Study overview** (Data's landing once data exists): the frame (source, licence, redistributable, levels and counts, resolution, checks); datasets as health rows (matched, confirmed, rejected, unmatched, modelled, failed checks); the log (planned, exploratory, hidden struck through); stale tests from the build graph ("rauf-3 ran on data that has changed since"); the chain.

**Screen: Add data.** A drop zone on the map and in Data routes CSV, Excel, Stata, raster, point and boundary files to their importers, which all exist (problem 14). An abandoned import gets "Discard this dataset" (problem 15). For identical names under a misspelt parent, one press: "Confirm the 5 identical names (parent column ignored)", recorded as five verdicts with `by` (problem 16). Rauf: both touch fixed decisions (PLAN_PHASE_2_3 #8, no bulk accept; append-only spirit); the proposal is that a dataset a logged test used is hidden, never deleted.

**Empty states.** No stock art. Each empty section draws the study's own outline in ink linework at 240 px, with one sentence and one button: "No data yet. Add a file."

**Settings.** The 120-odd raw tokens move to an "Advanced: your CSS" text area with a link to the token reference; SPEC_SETTINGS' CSS capability stays.

**Phone. Call:** a reader, not a workbench: the plate, the log and the map; Test and Code read-only with "Open on a computer to run".

**Motion.** Three uses: the map's refit and level travel (`--dur-3`), the column opening (`--dur-2`), and **the reveal**: when a run finishes, the hypothesis band shows first and the number 240 ms later, Rauf's "you posit a hypothesis and run it and only see the results after" made visible. All instant under `prefers-reduced-motion`, as `app.css` does today.

**Accessibility.** WCAG 2.1 AA on all controls; `@axe-core/playwright` in the browser checks, per section, light and dark, phone and desktop; every Sheet pair recomputed into the `tokens.css` header; a text summary of each plate for screen readers; Browse as the map's alternative, one key away; `--div-3` (open decision 1, 1.15:1) re-chosen against the new land colour with `validate_palette.js`; Windows High Contrast tested before beta.

## 5. Cut, freeze, hide

| Item | Action | Reason |
|---|---|---|
| New statistics and Explore tools | Freeze until the registry lands | Hand wiring through eight files; the blinding-leak class |
| Test preamble; "The analysis log: N tests" eyebrows | Cut to one line; cut | Move 7 |
| Duplicate preview and download buttons | One Export, one Copy | Problem 10 |
| Output kinds the ticked tests cannot make | Hide | 71 buttons with one test |
| Checks that cannot apply | Disabled, with reason | Problem 4 |
| Raw token list in Settings | Move to "Advanced: your CSS" | UI audit |
| Basemap-unavailable pill | Cut; the footer says it | Move 3 |
| Teaching, referee rounds, review | CLI-only for 1.0; Verify alone gets a screen | Scope |
| Phone editing | Hide | Phone call |
| Black header hexagon, teal favicon | Seven-cell mark | One identity |

Nothing is removed from the engine; nothing in the log changes.

## 6. Build order

| Phase | What | Size | Needs from Rauf |
|---|---|---|---|
| **D0 Look first** (Jan 2027) | Open every view in a browser, including the workbench, Browse, Code, formula box and AI panel (never opened, ROADMAP). Fix in place: focus-visible, header line, duplicate Paper buttons, map refit, histogram colour, the stray space in the Sources footer. Screenshot every section as the "before" set. | S-M | The laptop on a charger once |
| **D1 Identity** | Sheet tokens, both themes, every pair measured; Source Serif 4; the mark, wordmark and icons as SVG; the three colour rules as tests; empty states from the study's outline. | M | Sheet, Modern or survey sheet as drafted, chosen from three screenshots of the same result; the mark |
| **D2 The plate** | Parts A-H, next-check rules, ladder, Copy citation, plate export, map follows the column. | M | Checks and the df threshold; initials for ids |
| **D3 Registry and drawer** | Registry, drawer by question, applicability reasons, palette over the registry, methods reference generated from it. | M + M engineering | — |
| **D4 The way in** | Shelf, New study, 48-district sample, first run, drop zone, discard, Study overview, chain badge. Needs the launcher (ship audit 0.5). | M-L | Hide vs delete for datasets; one-press confirm |
| **D5 Paper and verify** | Table composer with `paper/labels.toml`, figure preview, verify screen. | M | Where labels live |
| **D6 Canvas and finish** | Graticule plain map; Natural Earth styled in Sheet; voice pass; axe in CI; High Contrast; phone as reader. | M (L with per-project tiles) | Basemap default |
| **1.0 design gate** | A Stata user new to Anora opens the sample and explains her plate within 10 minutes, unaided, on both systems; parts A-E fit the first screen at 1440 x 900; axe finds nothing serious; no export contains `--accent`. | — | — |
| **2028** | Notes pinned to units, tests and table cells, stored as a project file, clustered at country zoom; a time scrubber and small multiples once panels exist (phase 13); an atlas sheet with insets and labels. | L each | Log merging first |
| **2029** | The study dossier: a read-only single HTML file (PLAN.md "Later") with the frame, chosen plates, the methods paragraph and the chain's last hash, opening offline. | L | What it may hold; Call: units by id where boundaries may not travel |

D0 comes first because two audits find a layer never opened in a browser; designing over unverified screens repeats the 11 December pattern.

## 7. Risks and tensions

- **Skin over density.** A survey-sheet skin on today's density still overwhelms (UI audit §4). D1 must not ship alone as "the redesign"; D2 and D3 carry the value.
- **Paper and the data palette.** `--data-1` is 1.99:1 on #F1EEE6. Every data palette is re-validated against the new land before D1 merges; if one fails, the land moves cooler, not the palette.
- **Ochre beside amber** (1.32:1). Safe only while "ochre never on the map" holds.
- **Next-check rules can read as advice.** They stay few, rule-based, listed with reasons, published in the methods reference, and never rank results.
- **The plate invites over-reading.** The hypothesis stays above the number, caveats on the first screen, "Exploratory" in the band, the non-causal line in the export; none can be switched off.
- **A serif is a dependency.** PLAN's frugality argues against; print output argues for. Rauf's to weigh.
- **Customisation against identity.** Exports ignore user CSS (Call), so a paper's figures never depend on a reader's theme.
- **Discard and one-press confirm touch fixed decisions;** proposed, not built until ruled.
- **Not measured:** Sheet pairs beyond those listed; the serif's size; WebKit rendering of the plate; whether the 48-district sample gives p-values on the first tests a newcomer tries (generate and run it before D4).

## 8. Three flagged ideas

1. **Pencil blue never prints (surprising).** The accent is defined as the colour of the person's attention and is barred, by a test, from every export. The identity gets a reason from the craft (the editor's non-photo-blue pencil), working marks are separated from published ones, and a style choice becomes a checkable property.
2. **The result plate as a citable object (ambitious).** Every logged test can leave the app as a one-page plate naming its log id, hash, data id and parity status. Anyone holding the package can find that hash in the chain with the stdlib `verify_log.py` already shipped. No new statistic; a new unit of communication, and the building block of the 2029 dossier.
3. **The researcher's own country is the only illustration (surprising).** Shelf cards, empty states and first run draw the study's own boundary and hexagons in ink. No stock art, no generated image, no licence question, nothing invented: the picture on every screen is the data she brought.
