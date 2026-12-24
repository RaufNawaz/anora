# Anora

A local-first research workbench: bring up any country's boundaries, join datasets to them,
analyse on a map, and export the code that reproduces every step.

Status (2 December 2026): phases 1 to 9 of [docs/VISION.md](docs/VISION.md) are built. Boundaries
for any country, checked and browsed on a map; datasets joined by code or name (tables, Excel,
points, rasters, other polygons, lines, tables on old boundaries through a crosswalk); conjectures
tested with Stata, R and Python code that reproduces each estimate to 1e-6; a tamper-evident
analysis log; paper outputs; map figures (quantile, equal-interval or natural-breaks classes); pre-registration; referee rounds; a co-author review
sheet; replication packages that a referee can check with one command; an Explore view (distributions,
scatters with a binned scatter adjusted for controls, local Moran's I clusters and Getis-Ord Gi* or Gi hot spots
on the map, the outcome blinded); LM tests for a spatial lag or error after OLS and for the neighbours' averages of its variables (Koley and Bera 2024, as spreg), with an exact p for Moran's I of the residuals (as lm.morantest.exact), and the test refitted as spatial lag and error models (as spreg's GM_Lag and GM_Error or GM_Error_Het, or by maximum likelihood as GeoDa and ML_Lag and ML_Error) and as SLX, Spatial Durbin, Spatial Durbin error and SAC models (by GMM as GM_Combo or GM_Combo_Het, or maximum likelihood as sacsarlm), with Moran's I of each model's residuals, downloadable as a PySAL spreg script that carries its data and neighbours; VIF, Breusch-Pagan, White, Jarque-Bera and RESET checks of an OLS test; the log likelihood, AIC and BIC (as estat ic); overdispersion checks of a Poisson test, with its zeros against the predicted number, and its refit as negative binomial (as nbreg) or zero-inflated Poisson or negative binomial (as zip and zinb, the inflation a constant or on the test's variables) or a hurdle model (as pscl's hurdle, its count part Poisson or negative binomial as tnbreg); a 0/1 outcome's OLS test refitted as a logit, probit or complementary log-log model, with odds ratios and average slopes of the probability (as logit and margins) and its fit: the ROC area, the classification table and the Hosmer-Lemeshow test (as lroc, estat classification and estat gof), or as Firth's penalized logit where a variable separates it (as logistf), or with fixed effects as a conditional logit (as clogit), and a share's as a fractional logit (as fracreg logit) or a beta regression (as betareg), or an outcome with a few ordered values as an ordered logit or probit (as ologit and oprobit, with Brant's test of parallel lines) or a few unordered values as a multinomial logit (as mlogit, with relative-risk ratios and the average slope of each value's chance); an OLS test refitted by Huber's M-estimator (as rlm), or as a gamma GLM with a log link for an outcome above 0 whose spread grows with its mean (as glm, family(gamma) link(log)), or by Poisson pseudo-maximum likelihood on the untransformed outcome, its 0s as they are with no 1 added before a log (as poisson, vce(robust) and ppmlhdfe), or weighted by a variable such as population (as regress [aweight=]), or as a Tobit model censored at the outcome's lowest or highest value (as tobit and survreg), with the units it downweights; each variable's Shapley share of an OLS test's R² and its standardized (beta) coefficient; an OLS test as a quantile (median) regression, as qreg; the Box-Cox power of its outcome with LR tests of the log and of none (as boxcox); the difference or sum of two coefficients under the test's own standard errors (as lincom), a formal comparison of a coefficient across two specifications (their joint covariance, as suest, with an equivalence test), a restricted cubic spline test of whether a relation is linear, an equivalence test (TOST) that a coefficient is too small to matter, DFBETAS (the units that move a coefficient most when left out), out-of-sample R² (leave one out, and leaving each province out: spatial block cross-validation), Holm or Benjamini–Yekutieli across the log beside its Benjamini–Hochberg, and a joint test that several are all 0 (as test); a test refitted with the product of two terms, with one's slope across the other's range (as c.x##c.m and margins); an OLS test by two-stage least squares with instruments from the data, with the first-stage F, endogeneity and Sargan tests (as ivregress 2sls and fixest); a geographically weighted regression of an OLS test (as PySAL's mgwr: adaptive bisquare kernel, bandwidth by AICc); Chow tests of whether an OLS test's coefficients differ across provinces or districts (spatial regimes, in OLS and in the spatial lag and error models, as spreg's OLS_Regimes, GM_Lag_Regimes and GM_Error_Regimes); a random intercept by province or district with its ICC and LR test (as Stata's mixed, melogit for a 0/1 outcome, or mepoisson and menbreg for a Poisson test), a random slope, and Hausman's and Mundlak's tests of whether a random intercept is enough (as hausman fe re); Moran's I of a test's residuals by distance band, and local Moran clusters of them; how strong an omitted variable would have to be (Cinelli and Hazlett 2020) and coefficient stability (Oster 2019, as psacalc); jackknife (CV3) standard errors for few or unequal clusters (as summclust), with CR2 and its Bell-McCaffrey degrees of freedom (as clubSandwich), or HC3 without; a wild cluster bootstrap p for few clusters, with its interval by test inversion (as boottest); a Freedman-Lane permutation p (as R's permuco), shuffled across all units or within each province or district; an added-variable plot; local Geary clusters; local spatial heteroskedasticity (LOSH); local neighbour match tests (GeoDa's, k nearest on the map against k nearest in value); local join counts of a 0/1 variable (Anselin and Li 2019, with exact p); bivariate local Moran and multivariate local Geary clusters of two variables; Empirical Bayes rates for clusters of a count per population; Moran's I by distance band up to each Conley cutoff (a correlogram); the share of a variable's variance between provinces or districts; how unequal a variable is across the units (Gini, Theil T and L, CV, weighted by population if wanted, the Theil indices split within and between provinces or districts, as ineqdec0); how unevenly two counts such as two groups' populations are spread over the units (dissimilarity, isolation, exposure and Theil's H, overall and within provinces or districts, as seg); a summary of every variable at a unit; Cronbach's alpha and the principal components of several variables, to see whether they make one index (as alpha and pca); the gap in a variable between two sets of units split by Oaxaca-Blinder into the part from their different levels of other variables and the part from different coefficients (as oaxaca); Ward's clusters of the units on several variables, with the pseudo-F for how many, drawn on the map (as cluster wardslinkage and cluster stop), or regions of neighbouring units alike on them (SKATER, as spdep's skater), or clusters around typical units (k-medoids, as R's pam), or Ward's clusters refined by k-means (as cluster kmeans, start(group())), with silhouette widths; a kernel density over a histogram and a lowess line on a scatter (as kdensity and lowess); a Lorenz curve beside the inequality measures; a count's rate per population smoothed by Empirical Bayes, towards the overall rate or each unit's neighbourhood, with the spatial rate and excess risk (as spdep's EBest and EBlocal and GeoDa's rate maps); standard-deviation, box and percentile maps (as mapclassify); the smallest association a planned test could detect (no outcome read, so it works while blinded); the predicted outcome across an explanatory variable with a 95% band (as margins); summary statistics of a test's sample; teaching packs graded by referee mode.

To set up on a machine, macOS or Windows: [docs/SETUP.md](docs/SETUP.md). Teaching a course: [docs/TEACHING.md](docs/TEACHING.md). The Python scripting API:
[docs/API.md](docs/API.md). The plan and its decisions: [PLAN.md](PLAN.md).

## Install

Python 3.12 or newer. With [pipx](https://pipx.pypa.io) (each release carries the built map, so Node is
not needed):

```bash
pipx install "anora-workbench[all]"
anora --version
```

Or download the wheel from the [latest release](https://github.com/RaufNawaz/anora/releases) and
`pipx install "anora_workbench-<version>-py3-none-any.whl[all]"`. Then, for any country:

```bash
anora new myproject --country KEN
anora frame build --project myproject
anora open --project myproject
```

Without network access, or to try Anora on made-up data first: `python tools/ci/testland.py demo` makes
a small country from local files (`anora new --provider local`), then `anora open --project demo/project`.
Developing Anora itself: [docs/SETUP.md](docs/SETUP.md). Making a release: [docs/RELEASING.md](docs/RELEASING.md).
How the code fits together: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md); working on it: [CONTRIBUTING.md](CONTRIBUTING.md).

## Commands

`anora --help` lists them all, with every option. In the order a study uses them:

| Command | What it does |
|---|---|
| `anora new FOLDER --country ISO3` | a project: fetch the boundaries, build the frame and hexagons, run the checks |
| `anora open` | the app in the browser, on this machine only |
| `anora data add FILE ...` | load a dataset onto the frame; every key matched or listed, never guessed |
| `anora crosswalk add FILE ...` | old boundaries against the frame, to bridge tables keyed to them |
| `anora plan new / add / seal / run / report` | pre-registration, sealed into the log's hash chain |
| `anora run ID --lang stata\|r\|python` | run a test's generated code here and compare it with the log |
| `anora check ID CHECK [name=value ...]` | an on-demand check of a logged test as JSON, not logged: diagnostics, dispersion, lm, dominance, lincom w=1,-1, joint pick=0,1, interaction x=0 m=1, quantile q=0.25, wildboot, gwr and more (`anora check --help`); refused while the plan blinds it |
| `anora paper table / coefplot / sumstats / quantiles / spatial / checks / appendix / methods / numbers` | tables (`--eform`: Poisson columns as rate ratios), a coefficient plot (SVG), a test's summary statistics or correlations (`--corr`), an OLS test as quantile regressions (q = 0.1 to 0.9, beside its OLS), an OLS test beside its spatial lag, error, SLX and Spatial Durbin refits, OLS tests' specification checks, the "what was tried" appendix, a methods paragraph, `numbers.tex` |
| `anora round open / request / answer / close / report` | referee rounds and the response table |
| `anora review --git REF` | what co-authors added since a commit, and whether the log was rewritten |
| `anora log verify [--anchor HASH]` | the analysis log's hash chain |
| `anora export FOLDER [--zip]` | the replication package (AEA/REStud README, data, code, results); refused while the plan blinds an outcome |
| `anora verify PACKAGE` | referee mode: check a package without its project, re-running every script |
| `anora course new / task / grade` | teaching packs: tasks made from logged tests; students' packages checked (manifest, hash chain) and each answering test fitted again on the course data, no submitted code run |
| `anora rebuild [--plan] [--all]` | rebuild what changed since the last build, and say why |
