# The field: what researchers use and where Anora can win (26 December 2026)

*Desk research for the vision drafters, 26 December 2026. Method: about 40 web searches (standard mode). WebFetch could not
reach aeaweb.org or social-science-data-editors.github.io from this sandbox (DNS refused), so claims about those two sites rest
on search snippets, not the pages read in full. The Anora facts come from the repository at commit 953658c (docs/VISION.md,
docs/ROADMAP.md, README.md, src/anora/frame/providers/) and the screenshots in scratchpad/shots/. Where a figure could not be
confirmed it says so.*

The researcher in question needs four things in one chain: a country's boundaries, data joined to them, a regression that
knows about space, and a package someone else can re-run. No tool in the field does all four. Each does one or two well.

## 1. The tools, one by one

### Desktop GIS

| Tool | Best at | Gap for this researcher |
|---|---|---|
| **QGIS** (4.0 "Norrköping", 6 March 2026, now on Qt6; 4.2 will be the first 4.x LTR) | Free, full GIS on macOS, Windows, Linux; cartography (4.0 adds full CMYK); every format | No econometrics; a GUI session leaves no script unless the user writes PyQGIS; 4.0 broke plugins written for Qt5 |
| **ArcGIS Pro** | Spatial Statistics toolbox (GLR: OLS, logistic, Poisson; residual Moran check; AICc comparison) | Windows only; licensed per institution, tiered by enrolment; no Conley SEs, clustering or fixed effects in GLR; results not exportable as Stata/R code |

Sources: https://blog.qgis.org/2026/03/09/qgis-4-0-norrkoping-is-released/ ; https://blog.qgis.org/2025/10/07/update-on-qgis-4-0-release-schedule-and-ltr-plans/ ; https://oslandia.com/en/2026/03/11/sortie-de-qgis-4-norrkoping/ ;
https://pro.arcgis.com/en/pro-app/3.5/tool-reference/spatial-statistics/how-glr-works.htm ; https://www.esri.com/en-us/industries/higher-education/licensing ; https://webstore.illinois.edu/shop/product.aspx?zpid=3668 (Windows only).

### Spatial statistics environments

| Tool | Best at | Gap |
|---|---|---|
| **GeoDa 1.22** (desktop) and **GeoDa.AI** (browser: libgeoda in WebAssembly, DuckDB, Arrow, Kepler.gl) | Brushing and linking; LISA, local Geary, join counts, SKATER, REDCAP, max-p; free; the teaching standard | Anselin's own book: the desktop "does not lend itself to scripting" and keeps only "the limited record in the project file"; regression is basic OLS/lag/error; no fixed effects, clustering or Conley; no data joining or boundary fetch |
| **R**: sf, spdep, fixest (`vcov_conley`), tmap 4 (Jan 2025, rewritten), Quarto | The most complete stack; fixest is fast with many fixed effects and has Conley SEs; tmap and Quarto make figures and papers in one script | Every step is code; fixest's Conley is spatial only (fastconley added space-time); the user assembles boundaries, matching and package by hand |
| **Python**: geopandas 1.x (shapely 2 only, pyogrio default), PySAL (spreg 1.9 added a panels module, March 2026; mgwr; tobler) | Open, scriptable; spreg is the reference for GM/ML spatial models | Same as R: no matching screen, no log of tries, no package; spatial panels only arrived in 2026 |
| **Stata**: `sp*` (spregress, spxtregress fe/re), `geoplot` (Jann, SSC, revised 6 Aug 2025, replaces spmap), `acreg` (Conley, network, HAC), `scpc` (Müller–Watson) | What most applied economists already write; acreg and scpc cover spatial inference; geoplot gives publication maps | Official Stata has "limited support for drawing maps" (Jann); no boundary fetch or fuzzy matching UI; licence cost |

Sources: https://geodacenter.github.io ; https://lanselin.github.io/introbook_vol1/appendix-c-scripting-with-geoda-via-the-geodalib-library.html ; https://openjsf.org/blog/introducing-geoda-ai ; https://geodaai.netlify.app ;
https://search.r-project.org/CRAN/refmans/fixest/html/vcov_conley.html ; https://cran.r-project.org/web/packages/fastconley/index.html ; https://cran.r-project.org/web/packages/tmap/news/news.html ;
https://docs.geopandas.org/en/latest/docs/changelog.html ; https://github.com/pysal/spreg/releases ; https://zenodo.org/records/19208389 ;
https://www.stata.com/manuals/spspxtregress.pdf ; https://ideas.repec.org/c/boc/bocode/s459211.html ; https://www.stata.com/meeting/us25/slides/US25_Jann.pdf ; https://boris.unibe.ch/188248/1/geoplot-intro.pdf ;
https://ideas.repec.org/a/tsj/stataj/v23y2023i1p119-147.html (acreg) ; https://www.econometricsociety.org/publications/econometrica/2022/11/01/spatial-correlation-robust-inference ; https://ideas.repec.org/a/taf/jnlbes/v41y2023i4p1050-1064.html ; https://docs.iza.org/dp17651.pdf (scpc in Stata).

### Web maps

| Tool | Best at | Gap |
|---|---|---|
| **Felt** | Drag in any file (Shapefile, GeoJSON, CSV, Excel, GeoTIFF; 5 GB a file); a table view linked to the map; comments on the map, exportable as CSV; real-time co-editing; Felt AI builds maps from prompts and has an MCP server | Cloud only: the data is uploaded; AI on credits (250 a month on Team); no regression; sensitive GPS cannot go there under most IRB protocols |
| **Kepler.gl 3.1+** (Foursquare; DuckDB in the browser; an AI assistant that edits layers and writes SQL) | Large point and hexagon layers in the browser; SQL on the map's data | Visual exploration only; no inference; no provenance of a result |

Sources: https://help.felt.com/upload-anything ; https://help.felt.com/upload-anything/spreadsheets ; https://help.felt.com/getting-started/managing-data ; https://felt.com/blog/comments-public-feedback-and-grouping ; https://felt.com/blog/felts-new-pricing ; https://felt.com/ai-information ;
https://foursquare.com/resources/blog/products/foursquare-brings-enterprise-grade-spatial-analytics-to-your-browser-with-kepler-gl-3-1/ ; https://docs.kepler.gl/release-notes .

### Notebooks, IDEs and publishing

| Tool | Best at | Gap |
|---|---|---|
| **Jupyter** (JupyterLab 4.4: collaboration without the "RTC:" drive) | The default notebook; real-time collaboration | Hidden state and run order: Pimentel et al.'s 1.4 million GitHub notebooks; a follow-up reports that re-running in other cell orders raised the share that reproduced from 4.90% to 15.04% (secondary figure, not checked against the paper) |
| **Observable** (Framework, open source, static data apps; Notebooks 2.0 and Observable Desktop, macOS 15+ on Apple Silicon only, account required; Observable Cloud hosting of data apps ended 15 Oct 2025) | Reactive cells; data loaders that run at build time and cache their output; plots that read well by default | JavaScript, not Stata/R; no econometrics; desktop is Mac only |
| **Positron** (stable since July 2025; GA September 2025) | Data Explorer with "Convert to Code": the filters and sorts set by clicking become R or Python code; Posit Assistant (replaced Databot in 2026.07) | A general IDE: boundaries, matching, spatial inference and packages are still the user's code |
| **Posit Connect / Connect Cloud**, **Quarto manuscripts** | Publishing; Quarto manuscripts render notebooks as part of the record and can emit a MECA bundle (JATS) for journal submission | Cloud publishing; the paper and the analysis are joined only if the author writes them that way |

Sources: https://discourse.jupyter.org/t/jupyterlab-4-4-and-notebook-7-4-are-now-available/35471 ; https://leomurta.github.io/papers/pimentel2019a.pdf ; https://link.springer.com/10.1007/s10664-021-09961-9 ;
https://observablehq.com/framework/what-is-framework ; https://observablehq.com/notebook-kit/desktop ; https://simonwillison.net/2024/Mar/3/interesting-ideas-in-observable-framework/ ;
https://positron.posit.co/release-notes/release-2025-07.html ; https://positron.posit.co/release-notes/release-2025-09.html ; https://positron.posit.co/assistant ; https://positron.posit.co/databot ;
https://quarto.org/docs/manuscripts/components.html ; https://quarto.org/docs/publishing/posit-connect-cloud.html .

### Data services

| Service | Best at | Gap |
|---|---|---|
| **Google Earth Engine** | Petabytes of rasters, server-side zonal statistics | Since 27 April 2026, noncommercial projects are on quota tiers (Community 150 EECU-hours a month; Contributor 1,000 with a billing account; yearly re-verification); data and code run on Google's servers; the script is JavaScript/Python against a moving catalogue |
| **AidData GeoQuery** | Free, no code: rasters aggregated to geoBoundaries ADM units for almost every country; the boundary file is shipped with the result | Only the datasets already in GeoQuery, "even if you provide us with a custom shape file"; 25 MB upload limit; output is a CSV, not a pinned recipe |
| **SHRUG** (Development Data Lab) | 600,000 Indian villages and towns on constant units (the shrid) across 1991, 2001, 2011 censuses and four economic censuses; polygons CC BY-NC-SA | India only; the harmonisation is fixed, not re-doable for another country |
| **IPUMS International** (GEOLEV1, GEOLEV2) and **NHGIS** crosswalks | Stable units across censuses by merging changed units; NHGIS gives interpolation weights by variable (population, adults, families, housing tenure, June 2024) | IPUMS maps "facilitate visual illustrations ... rather than precise geographical calculation"; merging loses detail; NHGIS is US only |

Sources: https://developers.google.com/earth-engine/guides/noncommercial_tiers ; https://aiddata.org/geoquery ; https://aiddata.org/geoquery/custom-requests ; https://www.aiddata.org/geoquery/geoboundaries ;
https://www.ideasforindia.in/topics/miscellany/the-shrug-a-new-high-resolution-data-platform-for-research-on-india2.html ; https://aikosh.indiaai.gov.in/home/datasets/details/shrug_village_level_polygon_geometries.html ;
https://international.ipums.org/international/gis_harmonized_2nd.shtml ; https://international.ipums.org/international/gis.shtml ; https://nhgis.ipums.org/geographic-crosswalks ; https://github.com/ipums/nhgisxwalk .

### Replication, registration and AI

- **AEA Data Editor.** Packages must reproduce tables and figures by running code with no manual step. The guidance notes that
  "many economists prefer to use GUI-based GIS software, and manually construct maps"; confidential data needs a partial package
  and a Data Availability Statement. A new AEA Data and Code Availability Policy took effect in February 2026; its changes were not
  read (site unreachable). https://aeadataeditor.github.io/aea-de-guidance/preparing-for-data-deposit ; https://swlb1.aeaweb.org/journals/data/archive/2024-2026 ; https://benny.aeaweb.org/journals/data/archive
- **Social Science Data Editors.** The template README (Vilhuber et al. 2022, v1.1, from over 2,500 packages reviewed, endorsed by
  journals) and a GIS guidance page recommending GeoPackage over shapefiles. https://social-science-data-editors.github.io/template_README ; https://social-science-data-editors.github.io/guidance/guidance-reproducible-gis-analysis.html ; https://zenodo.org/record/4319999
- **Institute for Replication.** A mega-reproduction of 2022–2023 economics and political science papers: about 85% computationally
  reproducible; robustness uncorrelated with data availability. https://docs.iza.org/dp16912.pdf ; https://ueaeprints.uea.ac.uk/102994/1/Replication_games_-_Nature.pdf
- **Registration.** The AEA RCT Registry is for trials; for observational work researchers use OSF or AsPredicted. The OSF
  Secondary Data Preregistration template (van den Akker et al., 25 questions) asks for "prior knowledge ... about the dataset".
  Over 90% of economics RCTs do not register; 42% of registered ones report each pre-registered hypothesis. https://nber.org/system/files/working_papers/w27250/w27250.pdf ; https://www.cos.io/blog/preregistering-secondary-data-analyses-yes-you-can ; https://osf.io/djgvw ; https://docs.iza.org/dp17821.pdf
- **Code Ocean.** Runnable capsules embedded on article pages (Cambridge 2018; Genome Biology 2021); cited study: 29 of 109
  development economics papers "push button replicable". No 2025–26 economics journal deal found. https://www.ncbi.nlm.nih.gov/pmc/articles/PMC7893895/ ; https://conferences.lnu.se/index.php/metapsychology/article/view/892/2088
- **AI for empirical economics.** Research prototypes, not products: Schwartz, Andrews and Shapiro (NBER w35782, 2026) ran an LLM
  workflow over 4,452 replication packages and flagged discrepancies in 3,460 articles or appendices; Xu and Yang (arXiv 2602.16733)
  separate "scientific judgment from code execution" with fixed diagnostic templates (87% end-to-end on 92 IV studies); Korinek
  (NBER w34202, 2025) shows agents for literature, econometric code and data retrieval and says they work best supervised. Posit
  Assistant and Felt AI are the shipped tools nearest this field. https://www.nber.org/papers/w35782 ; https://arxiv.org/abs/2602.16733 ; https://www.nber.org/papers/w34202 ; https://www.nber.org/papers/w35188

## 2. The unmet needs that recur

1. **Reproducibility of the GIS step.** The AEA guidance names GUI-made maps as a problem; GeoDa's author says the desktop keeps
   no script; Jupyter's run order defeats re-running. The pain is the step between raw boundaries and the regression table, which
   is where hand work hides (links above).
2. **Boundaries that change between censuses.** Indian districts went from 339 to 593 between 1961 and 2001; only 136 of 356 1971
   districts (38%) were unchanged to 2001 (Kumar and Somanathan). IPUMS warns boundary changes "risk polluting" analyses with
   artifacts. Fixed solutions exist country by country (SHRUG, IPUMS, NHGIS, LTDB) but no general tool for a researcher's own
   country. https://ideas.repec.org/p/cde/cdewps/176.html ; https://econpapers.repec.org/paper/cdecdewps/248.htm ; https://assets.ipums.org/_files/mpc/wp2016-03.pdf ; https://s4.ad.brown.edu/Projects/Diversity/researcher/Bridging.htm
3. **MAUP.** Lee, Rogers and Soifer (Political Analysis 2025): changing scale and borders moves correlations and regression output
   "in unpredictable ways"; the standard advice is sensitivity analysis across unit definitions; Duque et al. give a test (S-maup).
   https://resolve.cambridge.org/core/services/aop-cambridge-core/content/view/00960110D72C627020C8C7CD42B054E5/S1047198725000026a.pdf/the-modifiable-areal-unit-problem-in-political-science.pdf ; https://export.arxiv.org/pdf/1806.08433
4. **Spatial inference.** Conley and Kelly (2024) re-ran 30 persistence studies: with HC SEs 38% of spatial-noise placebos were
   significant; under their preferred correction the median rejection rate is still 27%; in 11 studies the main slope is no longer
   significant. Kelly notes there is no data-driven Conley kernel choice; a 2026 paper finds SEs follow an inverse-U in the cutoff.
   Müller–Watson SCPC is the newer alternative. Researchers need the cutoff ladder shown, not one silent number.
   https://www.ucd.ie/economics/t4media/WP2024_17.pdf ; https://cepr.org/article/standard-errors-persistence ; https://arxiv.org/pdf/2603.03997 ; https://www.econometricsociety.org/doi/10.3982/ECTA19465
5. **Replication packages with restricted geometry.** GADM is free for non-commercial use but "redistribution ... needs prior
   permission"; geoBoundaries is mostly CC BY 4.0 but each boundary's `boundaryLicense` governs (some UN SALB parts are
   non-commercial). Authors must ship code that refetches what they may not ship. https://gadm.org/license.html ; https://ftp.fau.de/cran/web/packages/geobounds/COPYRIGHTS ; https://github.com/wmgeolab/geoboundaries
6. **Sensitive GPS.** IPA's protocol counts GPS as PII, wants it encrypted at every stage and separated from research data early;
   DHS displaces clusters up to 2 km urban, 5 km rural (1% to 10 km), and buffers are the common response. Cloud map tools are
   out for such data. https://data.poverty-action.org/data-security/data-security-protocol.html ; https://dimewiki.worldbank.org/Data_Security ; https://dhsprogram.com/Methodology/GPS-Data.cfm ; https://pmc.ncbi.nlm.nih.gov/articles/PMC5993452
7. **Teaching.** Courses use GeoDa as the entry point and R for anything beyond; in-person spatial econometrics short courses cost
   about $3,000 plus travel (Burkey). No source measures the software barrier directly. https://mpra.ub.uni-muenchen.de/88575/2/MPRA_paper_88575.pdf ; https://summer.uchicago.edu/courses/introduction-to-spatial-data-science
8. **Registration of observational studies.** Templates exist (OSF secondary data) but no tool ties a sealed plan to the runs
   that follow it; disclosure of what was tried is manual.

## 3. Where Anora stands

### Already unique (no tool above does it)

- **The whole chain in one local app**: boundaries fetched and checked (OCHA COD-AB, GADM, local files), datasets joined with
  every key matched or listed, tests with Conley SEs at user-chosen cutoffs, and a package (`anora export`) a referee checks with
  `anora verify`. Nearest rivals cover two links each (GeoQuery: boundaries + rasters; GeoDa: maps + exploratory statistics;
  fixest/acreg: inference).
- **Match verdicts reviewed one by one**, unmatched listed, never guessed (ROADMAP #1). Felt geocodes an address column automatically;
  GeoQuery joins only its own datasets to the boundaries.
- **Stata, R and Python code for every logged estimate, checked to 1e-6.** Positron's "Convert to Code" is the only comparable
  idea and covers filters and sorts, not estimates.
- **A tamper-evident log of every try with BH across it, and a "what was tried" appendix.** Nothing in the field counts tries.
- **Spatial-noise placebo, Conley ladder, Moran of residuals, every-unit re-run (MAUP) in the default result**, matching what
  Conley and Kelly ask for.
- **A sealed plan for observational data**, with outcome blinding and a deviations report, exported for OSF by the researcher.
- **Licence-aware packages**: GADM refetched, not shipped.
- **Teaching packs graded by referee mode** (`anora course`).
- **Optional AI that calls the app's tools and computes nothing**: the design Xu and Yang argue for (judgement and execution
  separated), with a grant per kind of access. Posit Assistant's context includes the loaded data, plots and console history, and
  the model provider's own terms then apply (https://positron.posit.co/assistant); Felt AI runs on Felt's cloud. Neither has a
  grant per kind of access.

### Behind

| Gap | Who is ahead | Note |
|---|---|---|
| No installer: `pipx install` and a browser tab; Tauri app not built (phase 14) | QGIS, GeoDa, Positron, Stata | The largest barrier for a non-programmer; also the teaching barrier |
| No source catalog (phase 12) | GeoQuery, GEE | Rasters must be found and downloaded by hand |
| No geoBoundaries provider (only `gadm.py`, `ocha.py`, `local.py`) | GeoQuery (geoBoundaries by default) | geoBoundaries is mostly redistributable, so packages could ship it |
| No shipped crosswalks; crosswalk screens build one from the user's file | SHRUG, IPUMS, NHGIS | A crosswalk library (IPUMS GEOLEV, Kumar–Somanathan) would answer need 2 |
| No panels, event studies, two-way FE (phase 13) | fixest, spxtregress, spreg panels (2026) | Most applied work is panel |
| No SCPC (Müller–Watson); no space-time Conley | Stata `scpc`; fastconley | Both fit as on-demand checks without touching the log |
| Scale: no absorbed fixed effects; no vector tiles (phases 10–11) | fixest; Kepler.gl, Felt | India-sized hexagons at resolution 6 cost a 2.2 s first draw |
| Cartography: one figure sheet | QGIS, geoplot, tmap | Insets, labels, small multiples |
| Collaboration is git plus `anora review`; two branches' logs cannot merge | Felt, Figma, Jupyter RTC | Local-first rules out a server; comments in the project folder do not |
| No manuscript link beyond `numbers.tex` | Quarto manuscripts (MECA) | A Quarto/LaTeX template that reads `numbers.tex` and the figures is S–M |
| Much of the workbench (Code view, Browse, AI panel) not yet opened in a browser (ROADMAP, known limits) | — | Polish and trust before reach |

## 4. Positioning statements Anora could own

1. Anora takes a country's boundaries to a referee-checkable regression on one machine, and writes the Stata, R and Python code for every number.
2. Every test is counted: Anora keeps a hash-chained record of what was tried, so the paper can say how many tries stand behind a result.
3. Spatial inference is shown, not chosen silently: every result carries its Conley ladder, a spatial-noise placebo and Moran's I of the residuals.
4. Anora never guesses a join: each unmatched name is listed and each fuzzy match is decided by a person and recorded.
5. Sensitive coordinates stay on the researcher's computer; the only data that leaves is what she exports or grants.

## 5. Design references and what to borrow

| Reference | The idea | In Anora |
|---|---|---|
| **Linear**: command menu as a core component, opened next to the element that invoked it | Contextual commands | Ctrl K exists; open it on a map unit or log row with that object's actions first ("test at every unit", "open its code") |
| **Observable Framework**: data loaders run at build time and cache output; reactive cells | Cache keyed to inputs, recompute what changed | Matches the build graph (phase 9); show "stale since" on any figure or table whose inputs changed |
| **Felt**: "Upload Anything"; a table view linked to the map; comments on the map, exported as CSV | One drop target; linked table | A drop zone on the map that routes to the right importer (table, points, raster, polygons); comments stored as a file in the project, pinned to a unit or a log id |
| **Figma**: comments pinned to frames, merging into clusters as you zoom | Annotations attached to objects | Co-author notes pinned to units, tests or paper numbers; clustered at country zoom |
| **Things 3**: colour used sparingly, for meaning; about 95% of the interface neutral | Calm by default | The screenshots already lean this way; keep colour for data and verdicts (pass, refused, blinded) only |
| **Stripe docs**: three columns, prose beside code that scrolls with it; samples pre-filled with your own key; hovering prose highlights the related code | Prose and code in step | Result sheet beside its Stata/R/Python: hover a coefficient row to highlight the line that makes it, with the project's own variable names |
| **Our World in Data grapher**: chart / map / table tabs on one dataset; two maps of different years side by side; embeds of archived versions | One indicator, three views; time compare | The same tabs on every variable; boundary years side by side; a figure link that names the data id and log id it was made from |
| **Datawrapper**: colour-blindness check in the preview; source and "Get the data" under each chart; direct labels | Accessibility and provenance at the point of export | Figure sheet warns on palettes that fail the three simulations; every exported figure carries source, licence and log id |
| **Positron Data Explorer**: "Convert to Code" for clicked filters | Clicks become code | Explore's filters and Browse's sorts copied as Stata/R/Python, like the tests already are |
| **Quarto manuscripts**: notebooks as part of the record; MECA bundle | Paper and computation bundled | A paper template that reads `numbers.tex` and figures, bundled in the package |

## 6. What this suggests for the vision (for the drafters; sizes are judgement)

- **Installer and start screen** (phase 14), because every competitor that non-programmers use has one. L. Needs Rauf: Tauri, code signing.
- **geoBoundaries as a third boundary provider**, with each boundary's licence read from its metadata, so more packages can ship geometry. S–M.
- **A crosswalk library**: IPUMS GEOLEV and published district lineages (e.g. Kumar–Somanathan for India) as pinned sources. M. Licence check per source.
- **Source catalog, first five** (phase 12): WorldPop, VIIRS, geoBoundaries, travel time, UCDP, each pinned with SHA-256. L. Needs Rauf: which first.
- **SCPC and space-time Conley as on-demand checks**, parity with Stata `scpc` and fastconley. M each.
- **Panels** (phase 13), once Stata, R and Python agree. XL.
- **Comments and contextual commands**, both stored in the project folder. M.
- **A browser pass on every view before reach work**, since the workbench parts have not been opened in a browser (ROADMAP). S–M.
