# Anora as a newcomer meets it (UI audit, 26 December 2026)

*An economics PhD student who knows Stata and some QGIS. The live demo was driven with Playwright at
1440 x 900 and 390 x 844 (light, dark, phone); code read: App.tsx, Rail.tsx, tokens.css, Explore.tsx,
ResultCard.tsx, ResultExtras.tsx, Data.tsx, Palette.tsx; docs: README, SETUP, ROADMAP, VISION.
Screenshots: /tmp/claude-0/s/728011816468/scratchpad/vision/ui_shots/. Side effects left in the demo
project: test `#claude-1` (welfare on clinics, districts, robust), one Python re-run of it, and a
half-matched dataset `nt_survey` (6 keys undecided), which the UI cannot remove.*

## 1. The journey: "a question and some CSVs" to "a table for my paper"

| # | Step | Where | What the newcomer meets |
|---|---|---|---|
| 0 | Install | Outside the app | `git clone`; Python 3.12 venv; `pip install -e ".[geo,server,dev]"`; Node 22 or newer; `npm ci && npm run build` (SETUP.md). No installer; phase 14 (Tauri) not built. |
| 1 | Create a project | **CLI only** | `anora new FOLDER --country ISO3`, then `anora frame build` (SETUP.md runs both). Own boundaries need `--level PATH:ID:NAME[:PARENT]`, repeated, coarsest first. No start screen, no project list, no "New study" form. |
| 2 | Open it | **CLI only** | `anora open --project ...`: one server, one project. Switching projects means stopping it and starting another. |
| 3 | Check the frame | App | The checks chip ("7 checks: all pass"). |
| 4 | Load a CSV or .dta | App | Data, then Add data: preview, name, level, key column, code or name, parent column, value columns, "rate or share". Then Match, confirm keys one by one, Import. |
| 4b | Load Excel, points (lat/lon, DHS displacement), a raster, values on other polygons | **CLI only** | `anora data add`. The sheet refuses .xlsx with "those are the formats this sheet reads for now"; a .tif gets "rasters are added with anora data add for now". |
| 4c | Remove or rename a dataset; edit a variable's label, unit or caveat | **Nowhere in the app** | No delete button. The codebook's label and caveat are written from files only. |
| 5 | New variables | App | The Formula box (Data) or a script in the Code view. |
| 6 | Explore | App | Distributions, scatters, clusters, inequality and more; descriptive only. |
| 7 | Pre-register (optional) | App | Plan: draft, seal, run. |
| 8 | Test | App | Test form, then the result card. Re-running the generated code in Stata, R or Python also works in the app. |
| 9 | Table for the paper | App | Paper: tick tests, preview or download LaTeX, Markdown, Word, CSV. |
| 10 | Replication package | App | Log tab, "Replication package", then "Build the package" (zip under build/exports/). |
| 11 | Verify a package, verify the log, co-author review, teaching packs | **CLI only** | `anora verify`, `anora log verify --anchor`, `anora review --git`, `anora course`. |

Steps 3 to 10 take about ten minutes in the app once a project exists. Steps 0 to 2 are a developer's
setup and stop most newcomers before they start. The demo also cannot give a first result that means
anything (problem 2).

## 2. The twenty sharpest usability problems

1. **There is no way in without a terminal.** Install, `anora new`, `anora frame build` and `anora open`
   are command-line steps. The app has no start screen, no project picker and no "new study". `anora
   --help` describes the product as "Anora: a checked frame for any country"; the README calls it "a
   local-first research workbench". (cli.py; docs/SETUP.md; App.tsx has no project route.)
2. **The first test returns dashes.** The demo's only dataset is at districts (5 units). Welfare on
   clinics gives "No p-value: 5 districts leave 3 residual degrees of freedom, fewer than 10", with
   every p column "—". At Hexagons (216) and Provinces (2) the form says "No variable has values at
   this level". The first thing a newcomer learns is that nothing can be tested. A first-run project
   needs enough units for a full result card.
3. **The result card is a 4,408-px wall.** One five-unit OLS: 73 buttons, 28 selects, about 1,190 words,
   about five screens at 900 px. Around thirty on-demand checks are laid out flat under seven headings
   ("The fit, drawn", "The coefficients, tested further", "Influence and prediction", "Specification
   checks"...). Nothing is collapsed: ResultCard.tsx and ResultExtras.tsx (2,748 lines) hold no
   `<details>` element.
4. **Checks that cannot apply are offered anyway and refused only after the click.** For welfare (an
   index from 61 to 68) the card offers Logit, Probit, Complementary log-log, Ordered and Multinomial
   logit, Beta regression, Firth's logit and Tobit. "Refit as logit" answers "a logit is of an outcome
   that is 0 or 1, or a share from 0 to 1, in every unit". The data already settles the question before
   the click.
5. **The honesty threshold changes within one card.** The headline withholds p at 3 residual df. A
   few rows down, the specification checks print Breusch–Pagan p 0.3186, White 0.4878 and Jarque–Bera
   0.8258 on the same 5 units, and the correlations table gives permutation p 0.7711. The checks
   follow a different rule from the headline, and the card does not say so.
6. **"0 distinct hypotheses" next to "1 test".** The Log says "1 test in the log; 0 distinct hypotheses
   in the Benjamini–Hochberg family". The paper table's note says "Benjamini-Hochberg across all 0
   distinct hypotheses in the analysis log (1 test...)", and the result's Caveats repeat "covers the 0
   distinct hypotheses". The count is probably right (a test without a p joins no family), but nothing
   on screen says that, so it reads as a bug.
7. **Test ids look like AI authorship.** Here the test is "Test #claude-1", because author.py turns
   `git config user.name` into a slug. In an app with an AI section, "claude-1" reads as "the AI ran
   this". For Rauf every id would be "#rauf-nawaz-1", and it is the column head of every paper table.
8. **The paper table is not paper-ready.** The Markdown preview: column "(1)", row "Test claude-1",
   raw names "clinics" and "welfare", then rows "Expected sign positive", "Headline p —", "BH-adjusted p
   —", "Model OLS", "Unit district", "Conley cutoffs (km) 50, 100, 200, 500". Labels, the row order and
   which rows appear cannot be changed in the app, so every table gets edited by hand after export.
9. **The command palette cannot find the depth.** It holds 39 items, all navigation and exports.
   Searches for "moran", "hot spot", "regression" and "new project" all return "Nothing matches". The
   seventy-odd checks and Explore tools cannot be found by search.
10. **Look-alike buttons in Paper.** Every output section shows "LaTeX Markdown LaTeX Markdown Word
    CSV". The first pair previews (eye icon) and the second downloads (arrow icon). The two are told
    apart only by the icon, with no aria-label. The Paper tab has 71 buttons with one test, and all ten
    output kinds show before any test is chosen.
11. **The map ignores the panel.** Explore at Districts, or a district-level test, leaves the map at
    Provinces with "Data None". Running a test does not draw its variables; the residual map is a button
    far down the card. Half the screen shows empty provinces while the reader works in a 720-px panel.
12. **Map framing.** At 1440 x 900 the first load fits the provinces edge to edge, and the Island
    district sits under the zoom buttons (home_fresh.png). Opening the 420-px Data panel pushes Island off
    the screen; the map does not refit to the space left (map_welfare.png).
13. **A local-first app with an online basemap.** Offline (or here) a permanent "Basemap unavailable:
    the frame is shown on a plain background." pill sits over the map with no dismiss. Phase 11's
    pinned offline basemap is not built. For a product whose premise is "on your machine", this is the
    default state on a plane or behind a university proxy.
14. **Add data reads three formats.** CSV, .dta and line files only (`accept=".csv,.dta,.geojson,.gpkg,.zip"`,
    Data.tsx). Economists' data arrives as .xlsx; DHS clusters arrive as lat/lon; night lights arrive
    as .tif. Each of these is sent to the command line.
15. **An abandoned import stays forever.** Pressing "Match" writes the dataset. Undecided, it still sits
    in "In this project 2" as "nt_survey ... 6 keys to decide", the Data rail keeps a dot ("a dataset
    has keys to decide or failed a check"), and the UI has no remove.
16. **Matching friction where nothing is uncertain.** With a parent column spelt "West" where the frame
    has "Westprovinz", five names with similarity 1.00 all went to "To confirm", each needing its own
    Confirm. Enter on a row helps. A person-confirmed "confirm the 5 identical names, parent ignored"
    would keep the rule that nothing is guessed and cost one press instead of five.
17. **The header shows internals and not the product.** The second line reads "XXX · Boundaries: local
    files · Hexagons: H3 resolution 5 · Study area: the whole boundary file"; the footer reads
    "Boundaries: local files , not for redistribution" (stray space before the comma). The word "Anora"
    appears only in the browser tab.
18. **Sheet titles look like text fields.** On opening, focus moves to the sheet's h2 (Rail.tsx), and the
    title gets a blue outline box: "Explore the data", "Paper outputs", "Test #claude-1" all look
    editable. Moving focus is right for accessibility; drawing the ring when the mouse opened the sheet
    is not.
19. **The phone is a reading device for a desktop card.** The header, level switcher, find box and Data
    row take about 230 of 844 px. The Test sheet's tabs clip ("st" for "New test"). The 4,400-px result
    card fills the whole phone experience.
20. **Preamble before the first field.** The Test form opens with 60 words on Benjamini–Hochberg and
    exploratory logs, ending "Treat a result as exploratory unless the specification was written down
    elsewhere before you looked at the data". The Code view's first screen asks "Which language is this
    project's code in?" with one button (Python), keeps "New file" disabled until it is answered, and
    lists `.gitattributes`, `anora.toml`, `checks/` and `matches/` marked "read only". Explore, Plan and
    Paper all carry the eyebrow "The analysis log: 0 tests". Disabled tabs are explained by the sentence
    "Result: run a test first. Curve: run a test first."

Smaller: Settings lists more than 120 raw CSS tokens ("--biv-1 #dadada", "--lightningcss-dark") to a
researcher; Explore's histogram is drawn in the azure selection colour while the map's data palette is
amber; the Figure sheet has no preview, and its "Save the PNG" button is black where every other
primary button is azure; the fragility table reads "Østprovins (province, 73.0% of the total...)" for
a welfare index, where "share of the total" means nothing unless the column was ticked as a rate.

## 3. What is excellent and must be protected

- **The matching review.** Its count table (Keys in the file 6, Exact 0, To confirm 5, Ambiguous 0,
  Unmatched 1, Still to decide 6). Its per-row reasons: "the name is 'West Lower' under 'Westprovinz',
  not under 'West'". Similarity scores ("1 is identical"); keyboard review ("Enter confirms its first
  suggestion; Delete or x leaves the key out"); "a dataset with undecided keys writes no layer"; and a
  download of every key without an exact match. No comparable tool does this.
- **The Test form makes the researcher state the sign first.** "Cannot run: an expected sign is
  missing."; "Still to do: write the conjecture in words; choose the outcome; add an explanatory
  variable." The hypothesis block on the result reads "Hypothesis, stated before the run".
- **The result tells the truth in plain words.** "One district, West Upper, decides it: without it the
  estimate changes sign." "West Upper has leverage 0.95, against an average of 0.400: the fit leans on
  it." The headline p is the largest of the robust, every Conley and the placebo p. The closing line:
  "These are associations among districts, not among people".
- **Code per test.** A self-contained Stata, R or Python file with the data inline, ending with Anora's
  estimates. "Run in Python" answered "Python agrees to 1e-6 (largest relative difference 2.1e−14; N =
  5; 1.4 s)". When Stata is missing, the card lists every place it looked.
- **The log's candour.** "Hash chain intact. Its last hash ... proves nothing until it is recorded
  outside this computer".
- **The checks chip.** Each check shows its measured value against its reference: "gaps 0.0 km²
  (0.0000%)", "1 island: Island (district, 'D2f')", "worst linear scale error 0.03%".
- **The figure presets.** Journal single column (3.5 in), double column (7 in), slide (1920 x 1080), 300
  dpi; legend, scale bar, projection, source and licence line composed in. The map legend gives counts
  per class and hatches "No data".
- **The replication package sheet** lists its 27 files, each with its purpose, before it is built.
- **Stata anchors in the wording.** "Clustered by province (CR1, as Stata's vce(cluster))", "as Stata's
  estat vif, hettest". This is the target user's language.
- **The structure.** The rail runs in study order (Data, Explore, Plan, Test, Code, Paper). Sheets keep
  their state, the address carries the view, every control is reachable by keyboard, and the contrast
  of each colour pair is measured and recorded in tokens.css. The dark theme is complete.

## 4. Visual identity as it stands

- **Tokens.** "Modern" (tokens.css, 1 December 2026, replacing direction B): cool neutrals (#e9ecf0 to
  #ffffff), one azure accent #0b62d6 (dark #66a3ff) for selection, focus, links and the level pill;
  Geist Variable for everything. The data palette is amber to umber (#dc9f4c to #4a2507), the diverging
  one teal and brown, the bivariate one validated for colour blindness. Radii 6, 8 and 14; 14 px body
  text, 20 px sheet titles.
- **The mark.** A filled black hexagon beside the project name in the header; the favicon (index.html)
  is a teal #2F6F73 hexagon, taken from the unapproved Gemini "survey sheet" palette. That makes two
  marks, and no wordmark.
- **The unapproved alternative.** design/gemini: "survey sheet" (paper #F6F3EC, ink #1B2430, ochre
  #C8862A, teal #2F6F73), "instrument", "cut paper". Status: "drafted, none run" (26 November 2026); no
  image exists.
- **Does it read as finished?** It reads as a careful, well-built developer tool, not a finished
  product. It is clean and consistent, and close to a generic SaaS look (Linear, Vercel). The
  following count against it:
  - There is no start screen, wordmark, illustration or empty-state art.
  - Without a basemap the map is a grey field with pale-blue rectangles, and that field is most of the
    screen.
  - The type hierarchy is flat: 13–14 px grey text in long sheets, so a 4,000-px card has no visual
    landmarks beyond small bold h3s.
  - Azure means selection, the primary action and histogram bars all at once.

  The real deliverables (tables, figures, a methods paragraph, a package) are print artefacts. A
  paper-and-ink direction would match them better than azure SaaS. But the identity matters less than
  structure: a survey-sheet skin on today's density would still overwhelm a newcomer.

## 5. Information density

| Screen (one 5-unit test in the log) | Height | Buttons | Selects | Notes |
|---|---|---|---|---|
| Result card | 4,408 px | 73 | 28 | about 1,190 words |
| Paper outputs | 1,559 px | 71 | — | 10 output kinds, 4–6 format buttons each |
| Explore | 1,784 px | 33 | 11 | 7 local statistics x 5 neighbour rules |
| Test form | about 1,100 px | — | 7 | 60-word preamble; 3 SE choices, FE, Moran neighbours |
| Settings | long | — | — | 11 appearance and layout groups, then every CSS token |

Examples of option text a newcomer meets cold: "Getis-Ord Gi: hot and cold spots, each unit left out
of its own"; "Centroids within the least distance that gives each a neighbour"; "Poisson pseudo-likelihood
(the outcome untransformed, its 0s kept)"; "logit of a 0/1 outcome, 30 quadrature points"; "Benjamini–Yekutieli
(false discoveries, any dependence)"; "Composite (needs two columns with a direction at one level)" as
an option in the header's Data menu. Each sentence is precise, honest and free of marketing. The
problem is volume and order: the expert's whole instrument panel comes at once, before the newcomer
knows which three things matter for this result. The README's status line is one paragraph of about
1,900 words listing estimators.

What depth should look like, within the constraints: the headline, "Read with care", and two or
three next checks picked by rules on the logged test, never by an AI:
- few clusters: the wild bootstrap;
- residual Moran's I significant: the LM tests;
- a 0/1 outcome: logit;
- one unit deciding the sign: DFBETAS.

Then "All checks (31)" collapsed, grouped by the question each answers, each one searchable from the
palette, and those that cannot apply shown disabled with their reason (welfare is not 0/1). Paper
should show only what the ticked tests allow. The Test form's preamble belongs in a one-line link
("Why every run is logged").
