# Anora from Python (`anora.api`)

The scripting API does what `anora` on the command line and the page do, from a notebook or a
script, and writes the same files: the same recipes, matches, checks, layers and log lines. A project
can be moved between the three at any step. Nothing in the API computes a number of its own; every
method calls the function the CLI command or the server endpoint calls (`src/anora/api.py` names
which). `import anora` loads no data library; `anora.open` imports the API on first use.

## A worked example

The synthetic country of the tests (`tests/synthetic_project.py`: 36 one-degree squares D00-D55 in
three provinces) as a project with no datasets (`tests/unit/test_ingest_points.py: synthetic`):

```python
import anora

p = anora.open("testland")                 # a folder holding anora.toml
p.levels                                   # {0: 'country', 1: 'province or territory', 2: 'first-level ...'}
p.units(2).head()                          # GeoDataFrame: unit_id, name, parent_id, geometry

# A table matched at level 2 by name: exact matches only, as `anora data add`.
res = p.add_table("welfare.csv", level=2, key="district")
res.failed                                 # True: one key is unresolved, so no layer was written
[(x["source_key"], [s["unit_id"] for s in x["suggestions"]]) for x in res.unresolved]
                                           # [('Distrct 02', ['D02', 'D00', 'D01'])]
v = p.confirm("welfare", "Distrct 02", "D02")   # matches/welfare.tsv; none left, so re-imported
v.unresolved, v.result.failed              # (0, False)

p.add_points("shrines.csv", lat="lat", lon="lon")   # counted into every unit and hexagon
p.layer("shrines", "n_shrines", 2)         # Series by unit id, NaN where a unit has no value

e = p.test("Districts with more shrines have higher welfare", "welfare", ("n_shrines", "log1p"), "+")
i = e["id"]                                # "<author>-1": appended to analyses/log.jsonl
p.flags(i)                                 # the warnings the page shows under the result
p.code(i, "r")                             # the generated R; p.run_local(i, "r") runs and compares it
p.curve(i)["summary"]["text"]              # the specification curve (exploratory, not logged)
p.export("package", zip=True)              # the replication package, as `anora export`
```

A specification the page would refuse raises `anora.api.Refused` with the page's message, and
nothing is logged:

```python
p.test("no sign", "welfare", "n_shrines", "0", model="poisson")
# Refused: Poisson needs an untransformed count outcome
```

## What there is

| Method | Does what | Writes |
|---|---|---|
| `anora.new(path, country, provider=None, h3=, cap=, level0=, ..., levels=)` | `anora new` (the network is used here only) | anora.toml, sources.tsv, .gitignore, build/sources/ |
| `anora.open(path)` | reads anora.toml | nothing |
| `.frame_build()` | `anora frame build`; returns the checks | build/frame/, checks/frame.csv |
| `.rebuild()` | `anora rebuild`; True when no check FAILed | build/, checks/, crosswalk and dataset outputs |
| `.status()`, `.checks()`, `.levels`, `.units(level)`, `.datasets()` | what `anora status` and `anora data list` show | nothing |
| `.add_table(path, level=, key=, by="name", parent_col=, columns=, name=, sheet=)` | `anora data add` for a table | recipes/, matches/, checks/, build/layers/ (no FAIL), build/sources/datasets/, sources.tsv |
| `.confirm(key, source_key, unit_id, parent=None)`, `.reject(key, source_key, parent=None)` | `anora data confirm` / `reject`; re-imports once nothing is unresolved | matches/ (then as add_table) |
| `.add_points(...)`, `.add_raster(...)`, `.add_polygons(...)` | `anora data add` for points, a raster, other polygons | as add_table, without matches/ |
| `.add_crosswalk(path, id=, name_col=, level=, tolerance=, name=)` | `anora crosswalk add` | crosswalks/, build/sources/ |
| `.add_bridged(path, crosswalk=, key=, by=, extensive=, intensive=, weights=)` | `anora data add --old-boundaries` | as add_table, flagged as modelled |
| `.layer(key, column, level)` | one layer column at a level (or `"hex"`), as the map reads it | nothing |
| `.variables()` | what a test can use (GET /api/variables) | nothing |
| `.test(statement, outcome, x, signs, ...)` or `.test(spec)` | POST /api/conjectures, run at once | analyses/log.jsonl, analyses/units/ |
| `.explore(x, y=None, unit=, controls=())` | the Explore view: a distribution (its histogram and a kernel density as Stata's kdensity at its defaults), or two variables with r, rho, Lee's L (as spdep's lee: r of the two once each is averaged over its neighbours) and a binned scatter (adjusted for controls as Cattaneo et al. 2024), with a lowess line as Stata's lowess at its defaults (unadjusted); no p-value; refused for an outcome the plan blinds | nothing |
| `.segregation(a, b, group=, unit=)` | how unevenly two counts (two separate groups' populations: each unit's total is a + b, so not a group and a population that holds it) are spread over the units: Duncan's dissimilarity D, each one's isolation and exposure to the other (Bell's P*), Theil's entropy index H (as Stata's seg and dissim), and with a grouping each index within each group; units with neither count left out; refused for a blinded count | nothing |
| `.neighbours(weights="contig", k=6, unit=)` | how the units' neighbours look before a spatial statistic uses them: links per unit (mean, median, range, a histogram), the islands with none, the connected pieces and the largest, the asymmetric links of k nearest (spdep's summary.nb and n.comp.nb); reads no variable | nothing |
| `.oaxaca(y, by, x, tf=, unit=)` | the gap in y's mean between the units where the 0/1 variable by is 1 and where it is 0, split by Oaxaca-Blinder into the part from different levels of the variables x (keys or (key, tf) pairs; 1 to 10), each variable's share, and the part from different coefficients: twofold with pooled coefficients (one OLS on both with by, as oaxaca, by() swap pooled) and threefold with the 0s' as reference (oaxaca, by() swap threefold); no p-values; refused for a blinded variable | nothing |
| `.clusters(keys, k=None, method="ward", min_size=1, unit=)` (method also "medoids": PAM, as R cluster's pam, up to 2,500 units, each cluster's typical unit named; "kmeans": Ward's clusters moved to the nearest mean until none moves, as Stata's cluster kmeans, start(group()); every method reports silhouette widths) | which units are alike on 2 to 10 variables at once: Ward's clusters on them standardized (Stata's cluster wardslinkage and cluster generate; up to 5,000 units), k from 2 to 8 or, by default, the one with the highest Calinski-Harabasz pseudo-F (cluster stop), each cluster's means and every unit's cluster, drawn on the map (ties flagged: with equal distances, as integer variables give, Stata may break them otherwise and cut other clusters; a k the tree cannot be cut at is left out); `method="skater"`: regions instead, units next to each other on the map (R spdep's skater over contiguity, none under min_size units; refused when the units with every variable are not one connected piece); refused for a blinded variable | nothing |
| `.rates(x, per, weights="contig", k=6, unit=)` | the count x's rate per the population column per at each unit: raw, Empirical Bayes towards the overall rate (spdep's EBest) and towards the unit and its neighbours (EBlocal, geoda = TRUE), the spatial rate, expected counts and excess risk (probmap's relRisk / 100); refused for a blinded variable, a non-count or a non-population | nothing |
| `.scale(keys, unit=)` | how well 2 to 30 variables hang together as one index (a composite's parts): Cronbach's alpha (and standardized), each item's correlation with the rest and the alpha without it (Stata's alpha, asis item), the principal components of their correlations (pca: eigenvalues, shares, loadings); a variable where lower is better reversed first, as the composite; listwise; refused for a blinded variable | nothing |
| `.by_group(x, group, unit=)` | one variable summarised within each province or district (n, mean, sd, quartiles; Stata's tabstat, by()); refused for a blinded variable | nothing |
| `.inequality(x, weight=, group=, unit=)` | how unequal one variable (0 or above) is across the units: Gini, Theil T, Theil L (mean log deviation, none with a 0) and CV with the Lorenz curve, each unit weighted by weight (say population) when given, and with a grouping both Theil indices split exactly within and between the groups (Stata's ineqdec0, R's ineq; a weight of 0 leaves the unit out); refused for a blinded variable or weight | nothing |
| `.describe(keys, unit=)` | each variable's n, missing, mean, sd, min, quartiles and max (Stata's summarize), and how the gaps fall together: the units with every variable and the 10 commonest sets missing together (misstable patterns); refused for a blinded outcome | nothing |
| `.rows(unit=, dataset=, sort=, desc=False, q="", offset=0, limit=100)` | a page of the joined table at a unit, as the Data sheet's Browse shows it: one row per unit (id, name, values), one column per variable there (or one dataset's), sorted by a column, `"name"` or `"id"` with missing values last, filtered by part of a name or id, at most 500 rows; a blinded column's values are None and sorting by it is refused | nothing |
| `.power(x, controls=(), unit=, fe=, alpha=0.05, power=0.8)` | the smallest association each explanatory variable of a planned OLS test could detect, in SD per SD; reads no outcome; optimistic for neighbouring units | nothing |
| `.correlations(keys, unit=, method="pearson" or "spearman")` | Pearson's r or Spearman's rho of every pair of 2 to 30 variables, with each pair's count; no p-value; refused for a blinded outcome | nothing |
| `.correlogram(x, unit=, perms=, seed=)` | Moran's I of one variable in each distance band up to each Conley cutoff, with a permutation p, and each band's semivariance (gstat's variogram) beside the variance; shows how far the dependence reaches; refused for a blinded variable | nothing |
| `.lisa(x, y=None, unit=, stat="moran", "gi", "g", "geary", "join", "match" or "losh", weights=, k=, perms=, seed=, alpha=, adjust=)` | local Moran's I clusters (conditional-permutation pseudo p), Getis-Ord Gi* hot spots (with the global General G; "g": Gi, the unit itself left out, as GeoDa's Local G; both as spdep's localG) local Geary c (Anselin 2019) local spatial heteroskedasticity (Ord and Getis 2012, as esda's LOSH with chi-square p), local neighbour match of one or two variables (Anselin and Li 2020; k nearest on the map against k nearest in value, GeoDa's probability and the exact tail p) or local join counts of a 0/1 variable (Anselin and Li 2019; exact hypergeometric p, the limit of esda's permutation p), adjusted across units (BH by default); with y the bivariate local Moran's I (x at a unit against y among its neighbours, as GeoDa and esda's Moran_Local_BV) or, with stat="geary", the multivariate local Geary c of the two (esda's Geary_Local_MV); with per= a population, a count's Empirical Bayes standardised rate (GeoDa's EB Moran); descriptive | nothing |
| `.hide(id, hidden=True)` | hide a test or show it again (an appended event; still counted) | analyses/log.jsonl |
| `.log()`, `.bh()`, `.flags(id)` (an id is "author-n", or a number in a log from before v2) | the log, Benjamini-Hochberg over it, a test's warnings | nothing |
| `.code(id, lang)`, `.run_local(id, lang)` | the generated Stata, R or Python; `anora run` | analyses/runs/ (run_local) |
| `.curve(id, x=0, c=, u=, tf=, fe=)` | the specification curve | analyses/curves/ |
| `.every_unit(id)` | the test at every unit, each logged as a re-run | analyses/log.jsonl |
| `.lm(id)` | LM tests for a spatial lag or error after an OLS test, Koley and Bera's LM tests for the neighbours' averages of its variables (WX, robust WX, robust lag given WX, the joint Spatial Durbin and SLX-error tests, as spreg's LMtests), and Moran's I of its residuals with the exact p (as spdep's lm.morantest.exact; up to 3,000 units) | nothing |
| `.diagnostics(id)` | VIF, Breusch-Pagan (Koenker), Jarque-Bera and RESET of an OLS test, and the normal Q-Q points of its standardised residuals | nothing |
| `.residual_correlogram(id, perms=999)` | Moran's I of a test's residuals (Pearson residuals for Poisson) by distance band up to its own Conley cutoffs | nothing |
| `.quantile(id, q=0.5)` | an OLS test refitted as a quantile regression at q, beside its OLS coefficients (R's rq with summary.rq se="ker", Stata's qreg; heteroskedasticity-robust, not clustered) | nothing |
| `.logit(id, link="logit")` | an OLS test of a 0/1 outcome (a linear probability model) refitted as a logit (link "probit": a probit, as Stata's probit, no odds ratios; link "cloglog": a complementary log-log model, as Stata's cloglog, asymmetric for a rare 1, no odds ratios; for a 0/1 outcome fit: the ROC area, the shares classified right at 0.5 and the Hosmer-Lemeshow test over deciles of the predicted probability, as lroc, estat classification and estat gof, group(10)) with its variables, fixed effects and kind of standard errors: each term's LPM coefficient beside the logit's coefficient, odds ratio and average slope of the probability with its delta-method SE (Stata's logit and margins, dydx(*)); an outcome of shares from 0 to 1 as a fractional logit (Papke and Wooldridge 1996, fracreg logit, always the sandwich); link "ologit" or "oprobit": an outcome with 3 to 10 ordered values as an ordered logit or probit (Stata's ologit and oprobit, R's MASS::polr), coefficients beside OLS's, odds ratios for the logit, the cutpoints with their SEs, the average slope of the chance of each value with its SE (margins, dydx(*) predict(outcome(#))), for the ordered logit Brant's parallel-lines test (Stata's brant) jointly and per term, groups all at the lowest or all at the highest value left out, separation refused; link "firth": Firth's penalized logit (R's logistf), finite where a variable separates the outcome, every unit kept, logistf's model-based SEs, penalized likelihood-ratio p's and profile 95% intervals, odds ratios; link "mlogit": an outcome with 3 to 10 unordered values as a multinomial logit (Stata's mlogit, R's nnet::multinom), the base the most frequent value (the lowest of a tie): per other value each term's coefficient, SE, p and relative-risk ratio, the Wald test that the term is 0 in every equation (Stata's test), the average slope of each value's chance with its SE (margins, dydx(x) predict(outcome(#))), with fixed effects refused unless every group has units at every value; link "clogit": a 0/1 outcome of a test with fixed effects as a conditional logit (Stata's clogit and xtlogit, fe; R's survival::clogit): each group's likelihood conditioned on its number of 1s, so the groups' intercepts drop out (no incidental-parameter bias when groups are small), groups all 0 or all 1 left out, robust SEs the sandwich over groups (as clogit, vce(robust)), clustered SEs over clusters that nest the groups, odds ratios, no average slopes; link "beta": shares strictly between 0 and 1 as a beta regression (Stata's betareg, R's betareg: the mean share expit(Xb), one precision phi), each term's linear coefficient beside the beta's, the odds ratio of the mean share and its average slope with its delta-method SE (margins, dydx), phi; refused for a share of exactly 0 or 1 (the fractional logit takes those) | nothing |
| `.lag_code(id, method="gm")` | that spatial refit as a PySAL spreg script with its data and neighbours (GM_Lag, GM_Error or GM_Error_Het, the Durbin model by TSLS on [X, W x]; or ML_Lag and ML_Error), Anora's estimates as comments | nothing |
| `.jackknife(id)` | an OLS test's jackknife standard errors beside its own: CV3 over its clusters when clustered (MacKinnon, Nielsen and Webb 2023; Stata's summclust, sandwich::vcovJK), with each coefficient's lowest and highest value with one cluster left out, else HC3 (vce(hc3)); p from t with G - 1 or n - k df; a clustered OLS test also gets CR2 with each coefficient's Bell-McCaffrey degrees of freedom and p (clubSandwich's vcovCR "CR2" and coef_test "Satterthwaite"); a clustered Poisson test's CV3 by refits of the Poisson fit (vcovJK of a glm) | nothing |
| `.tobit(id, limits="lower")` | an OLS test refitted as a Tobit model (Stata's tobit ... ll() ul(), R's survival::survreg), the outcome censored at its lowest value in the sample, its highest (`"upper"`) or both, same variables, fixed effects (as dummies) and kind of SEs: each term's OLS coefficient beside the latent coefficient and its average slope of E[y \| x] (margins, predict(ystar())), sigma, the units at each limit | nothing |
| `.ppml(id)` | an OLS test refitted by Poisson pseudo-maximum likelihood on its outcome untransformed (Santos Silva and Tenreyro 2006; Stata's poisson, vce(robust), ppmlhdfe): E[y] = exp(Xb) with the test's variables and fixed effects, the 0s as they are (no 1 added before a log), always the sandwich (clustered as the test); units whose 0 the variables predict exactly left out first, as ppmlhdfe; each term's OLS coefficient beside the PPML's, exp(b) and the average slope (margins, dydx) | nothing |
| `.gamma(id)` | an OLS test of an outcome above 0 refitted as a gamma GLM with a log link (Stata's glm, family(gamma) link(log); R's glm(family = Gamma("log"))) with its variables, fixed effects and kind of standard errors (classical: the observed information times Pearson's dispersion, Stata's default): each term's OLS coefficient beside the gamma's, exp(b) (the ratio of the expected outcome per unit) and the average slope of the expected outcome with its delta-method SE (margins, dydx); Pearson's dispersion phi | nothing |
| `.huber(id)` | an OLS test refitted by Huber's M-estimator (statsmodels' RLM, MASS::rlm: tuning 1.345, MAD scale): each term's OLS coefficient and the test's own SE beside the robust coefficient with Huber's H1 SE (independent errors), how many units got a weight under 1, and the 5 lowest | nothing |
| `.weighted(id, by)` | an OLS test refitted by weighted least squares, each unit weighted by the variable `by` (positive, not in the test; Stata's regress [aweight=], R's lm(weights=)), under the test's own kind of SEs: each term's coefficient beside the unweighted one, the largest weight over the smallest and Kish's effective number of units; units missing the weight are left out | nothing |
| `.lag(id, method="gm")` | an OLS test refitted as a spatial lag model, y = ρWy + Xb + e, by S2SLS under its own neighbours (PySAL spreg's GM_Lag: WX as instruments, homoskedastic or White SEs, z-tests): ρ, each coefficient beside OLS's, and b / (1 − ρ); beside it the spatial error model (GM_Error: λ from Kelejian and Prucha's moments, homoskedastic SEs; for a robust test GM_Error_Het, heteroskedasticity-robust with an SE for λ) and SLX (OLS with each variable's neighbour average added, the test's own SEs); method "ml" fits lag and error by maximum likelihood instead (spreg's ML_Lag and ML_Error, GeoDa's; at most 3,000 units), with log likelihoods and AIC and Pace and LeSage's spatial Hausman test that OLS and the error model estimate the same b (spatialreg's Hausman.test); the SAC model, lag and error together (by GMM spreg's GM_Combo, λ without an SE, or for a robust test GM_Combo_Het, ρ capped at ±0.9 as spreg does; with "ml" spatialreg's sacsarlm), its totals split as the lag model's; the Spatial Durbin model (the lag model with W x added, as spreg's slx_lags=1 when there are no fixed effects) with (b + θ) / (1 − ρ) and the common factor test that θ = −ρb (spreg's cfh_test; none with fixed effects); the Spatial Durbin error model (the error model with W x added, as R spatialreg's errorsarlm with Durbin = TRUE: b and θ read directly, no feedback); each total (the average of (I − ρW)⁻¹ b, below b / (1 − ρ) when units have no neighbours) split into the unit's own and through its neighbours (LeSage and Pace's direct and indirect, spreg's "full", each with a delta-method standard error by Stata's formula after spregress (on this fit's estimates, which follow spreg); up to 3,000 units); and Moran's I of each model's residuals with a 999-permutation p (folded, as esda's), and for GM Anselin and Kelejian's test of the lag model's (spreg's ak_test) and the lag model's Kelejian-Prucha HAC standard errors at each Conley cutoff (spreg's robust="hac", Bartlett kernel) | nothing |
| `.negbin(id)` | a Poisson test refitted as negative binomial (NB2, Stata's nbreg, R's MASS::glm.nb) with its variables, exposure, fixed effects and kind of standard errors: each term's Poisson and NB2 coefficient, alpha, the LR test of alpha = 0 (half the chi2(1) tail) and both AICs | nothing |
| `.hurdle(id, dist="poisson")` | a Poisson test refitted as a hurdle model (R's pscl::hurdle, zero.dist "binomial"): a logit of whether a unit has any count and a zero-truncated Poisson of the positive counts (`dist="negbin"`: a zero-truncated negative binomial, as Stata's tnbreg, with alpha), same variables, exposure (count part), fixed effects and kind of SEs: each term's Poisson coefficient beside both parts', AIC beside Poisson's when no fixed-effect group is left out | nothing |
| `.zip(id, inflate="cons", dist="poisson")` | a Poisson test refitted as zero-inflated Poisson (or, `dist="negbin"`, zero-inflated negative binomial, as Stata's zinb, with alpha and nbreg's AIC), the inflation a constant (Stata's zip ... inflate(_cons)) or on the test's variables (`inflate="vars"`, inflate(varlist)), same variables, exposure, fixed effects and kind of SEs: the average share of excess zeros π (with its 95% interval when constant; each variable's inflation coefficient when not), the coefficients beside Poisson's, zeros observed and predicted by each model, both AICs | nothing |
| `.iv(id, x, z)` | an OLS test by two-stage least squares (Stata's ivregress 2sls ..., small; R's fixest), its explanatory variable x (an index) instrumented by the variables z (keys, untransformed, not in the test), the other terms and fixed effects exogenous, the test's own kind of SEs: each term's OLS coefficient beside the 2SLS one, the first stage's F of the instruments (Wald under the same covariance), the endogeneity test (control function), Sargan's test when overidentified, the Anderson-Rubin test of 0 with its 95% set when just identified (valid with weak instruments); units missing an instrument left out | nothing |
| `.interaction(id, x, m)` | a test refitted with the product of two of its terms (indices over its explanatory variables then its controls): the product's coefficient and test, and x's slope at m's 10th to 90th percentiles under the test's own covariance (Stata's c.x##c.m and margins, dydx(x) at(m)) | nothing |
| `.permutation(id, x=0, B=9999, seed=1, within=None)` | Freedman and Lane's permutation p of an OLS test's explanatory variable x, its t studentised by the test's own standard errors (R's permuco, lmperm method freedman_lane); within a grouping ("province"), shuffled only inside each group | nothing |
| `.joint(id, pick)` | a joint Wald test that a test's coefficients at pick (indices over its explanatory variables then its controls) are all 0, under the test's own covariance: F after OLS, chi2 after Poisson (Stata's test) | nothing |
| `.compare(id, other, x=0, std=0.1)` | the difference of the x-th explanatory variable's coefficient between a test and another of the same unit, model and outcome (a robustness specification), under both fits' joint covariance (stacked scores, as Stata's suest): z, p, 95% interval, and two one-sided tests that it lies inside ±std SDs of the outcome per SD of x | nothing |
| `.spline(id, x=0, knots=4)` | the test refitted with its x-th explanatory variable as a restricted cubic spline (Harrell's; rms's rcs, Stata's mkspline, cubic) with 3 to 5 knots where rms's rcs puts them (Harrell's quantiles; in samples under 100 the outer two 5 values in from each end; a heavily tied end its own knot): Wald tests that the relation is linear and that there is none, under the test's own covariance, and the fitted curve relative to the median with a 95% band | nothing |
| `.equivalence(id, x=0, std=0.1, bound=None)` | two one-sided tests (TOST; Schuirmann 1987, Lakens 2017) that the x-th explanatory variable's coefficient lies inside (-bound, bound), by default std SDs of the outcome per SD of x (Poisson: on the log mean), under the test's own covariance: both one-sided p, their maximum, the 90% interval | nothing |
| `.lincom(id, w)` | a weighted sum of a test's coefficients (w over its explanatory variables then its controls; 1, -1 is a difference) with its standard error under the test's own covariance and a two-sided test that it is 0 (Stata's lincom) | nothing |
| `.gwr(id)` | an OLS test as a geographically weighted regression (matches PySAL's mgwr: adaptive bisquare kernel, great-circle distances, bandwidth by golden-section search on AICc), each unit's local coefficients and standard errors, beside the global fit's AICc; 50 to 2,000 units; fixed effects left out | nothing |
| `.residual_lisa(id, perms=999)` | local Moran's I of a test's residuals (Pearson for Poisson) under its own neighbours, BH-adjusted: where the fit runs high or low in clusters | nothing |
| `.regimes(id, group, vc="classical")` | an OLS test with the intercept and every variable free across the provinces or districts, and Chow's Wald tests that they do not differ (spreg's OLS_Regimes; classical or White errors; the test's fixed effects left out); beside it the same regimes in the spatial lag model with one ρ and in the spatial error model with one λ, each with its Chow tests (spreg's GM_Lag_Regimes and GM_Error_Regimes, GM_Error_Het_Regimes with White errors) | nothing |
| `.mixed(id, group, method=None, vc="model", x=None)` | a test with a random intercept by province or district, its fixed effects left out. A Poisson test: Stata's mepoisson (method "aghq", 30 adapted quadrature points, or "laplace", as glmer) or menbreg ("nb": negative binomial counts, with alpha), b beside Poisson's or nbreg's, sd_u on the log scale and the LR test against Poisson. An OLS test of a 0/1 outcome with method "logit": Stata's melogit (30 points), b beside logit's, sd_u on the log-odds scale and the latent ICC. An OLS test: Stata's mixed (method "reml" or "ml"): b with model-based standard errors (vc="robust": clustered by group, as vce(robust), ML only) beside OLS's on the same units, the standard deviations between and within, the ICC, and the LR test against OLS (chibar2(01)); x: that explanatory variable's slope random too (cov(unstructured)), with each group's slope and the LR test against the random intercept alone; beside it the within-group (fixed effects) b and Hausman's and Mundlak's tests of whether a random intercept is enough (as xtreg, fe / re, hausman fe re, and xtreg ... re vce(cluster) with test of the group means) (GET /api/analyses/{id}/mixed) | nothing |
| `.dominance(id)` | each explanatory variable's and control's Shapley share of an OLS test's R² (relaimpo's lmg, Stata's domin), fixed effects always in | nothing |
| `.dispersion(id)` | Pearson and deviance goodness of fit and Cameron-Trivedi overdispersion tests (NB1, NB2) of a Poisson test, as Stata's estat gof and AER::dispersiontest | nothing |
| `.boxcox(id)` | the Box-Cox power of an OLS test's outcome as recorded (as Stata's boxcox, model(lhsonly)): theta by maximum likelihood with its standard error and interval, b at theta, and LR tests that theta is -1, 0 (log) or 1 (GET /api/analyses/{id}/boxcox) | nothing |
| `.sensitivity(id)` | how strong an omitted variable would have to be (Cinelli and Hazlett 2020, as sensemakr): partial R², robustness values, bounds on 1 to 3 times each control; Oster's (2019) δ and β* (as psacalc, robomit; R²max 1.3 times the test's) | nothing |
| `.predictive(id, group=None)` | an OLS test's fit out of sample, with and without its explanatory variables: R² and RMSE in the sample, leaving each unit out (predicted R², PRESS), and with group, predicting each province or district from the others (spatial block cross-validation; not with fixed effects) | nothing |
| `.dfbeta(id, x=0)` | DFBETAS of an OLS test's x-th explanatory variable (Belsley, Kuh and Welsch 1980; Stata's dfbeta, R's dfbetas): the 10 units that move its coefficient most when left out, in standard errors, with the coefficient each leaves behind, and how many pass 2/sqrt(n) | nothing |
| `.adjust(method="holm")` | Holm, Bonferroni ("bonferroni") or Benjamini–Yekutieli ("by", any dependence) over the log's Benjamini–Hochberg family, as R's p.adjust: each test's adjusted p per term | nothing |
| `.avplot(id, x=0)` | the added-variable plot's points (outcome and variable, the other regressors partialled out); the slope is the coefficient | nothing |
| `.wildboot(id, x=0, B=9999, seed=1)` | the wild cluster bootstrap p of a clustered OLS test (WCR, Rademacher, as boottest; exact when 2^G <= B) and its 95% interval by test inversion | nothing |
| `.predictions(id, x=0, points=25)` | the average prediction across explanatory variable x with a 95% band (margins, at()); for Poisson also the average slope (margins, dydx()) | nothing |
| `.export(out_dir, zip=False)` | `anora export` | out_dir (and out_dir.zip) |

Every per-test check above (`curve`, `every_unit`, `lm`, `diagnostics`, `predictions`, `compare` and the rest) is refused while the plan blinds a variable of the test, as the page's are; `compare` also when it blinds one of the other test's, and `iv` one of the instruments named.
`layer`, `test`, `code` and `run_local` refuse a blinded variable too (a composite while anything is blinded), so a script and `anora run` are refused as the page is.

`test` with keywords fills in the page's blank form (OLS, HC1, contiguity weights, 2,000
permutations, 999 for Moran's I, seed 20261030, the finest unit that is not hexagons). Each variable
is a key or `(key, transform)`; `signs` gives one of `+`, `-`, `0` per explanatory variable.
`test(spec)` takes the dict the page sends, as it is.

`frame_build`, `rebuild`, `new` and `export` run the CLI command in-process and print its report.
Errors are the CLI's: `anora.project.ProjectError` (an `IngestError` for a dataset), `FileNotFoundError`
for a missing file.

Every import is recorded in build/graph.json, as from the command line and the app, so `.rebuild()`
knows it is up to date.

The optional AI (`anora.ai`, the panel's routes under `/api/ai`, docs/SPEC_WORKBENCH.md section 7 D) works through
these same methods: each of its tools is one method here (`anora.ai.tools.TOOLS`, with its kind of access), so it
is refused where a script is. A test it runs is `.test(..., via="ai:<provider>/<model>")`, which the log entry keeps
as `via`; each tool call it asks for is a line of analyses/ai.jsonl. It has no tool for `confirm`, `reject`, `hide` or
`export`.

Not in the API yet: re-running an exported log; plans, rounds, the review sheet and courses (use
`anora plan`, `anora round`, `anora review`, `anora course`).

The code workbench is `anora.workbench` (docs/SPEC_WORKBENCH.md; the app's Code view, `/api/code`):
`set_language(path, "stata" | "r" | "python")`; `files.tree`, `read`, `write(path, rel, text, base_sha256=None)`,
`create(path, rel, unit)`, `rename`, `delete` (only under code/); `run.run_file(path, rel)`, which runs a file on
its level's table and returns what came back; `variables.keep(path, run, [{"name", "label", "replace"}])`;
`conjecture.add_to_main(path, rel, write=False)`. `anora rebuild` re-runs the files whose variables were kept.

## Errors from the app's server (`/api/...`)

Every error is JSON, `{"detail": "why, in words"}`, never a traceback. The status says what kind of error it is
(`anora.server.common`, whose `answering` and `status_of` every router uses to turn a domain error into one):

| Status | When |
|---|---|
| 400 | a well-formed request the project refuses: an import whose key column is not in the file, a verdict naming no unit, a package that cannot be made, an upload that is not what its name says (a CSV named .xlsx); also the host guard's refusal of a foreign Host header and data that cannot be read |
| 403 | blinding: the plan blinds a variable the request would show (`anora plan seal` lifts it); also the write guard's refusal (a foreign Origin, no `X-Anora: 1`) |
| 404 | nothing there: a bare frame folder is served (no project), no such dataset, column, level, test, plan, file, upload or job |
| 409 | the project is in a state that refuses it: a round already open, a sealed plan, a file changed on disk since it was read, a test that did not run or whose data changed since it ran |
| 411, 413 | the write guard: a body without a length, or over 200 MB |
| 422 | the request itself is malformed: a field missing or of the wrong type, a value outside its choices (an unknown format or method), a spec `valid_spec` refuses, an upload that is what its name says but cannot be used (a CSV that is not UTF-8) |
| 502 | a download (`POST /api/datasets/fetch`) or the AI's provider failed |

The page reads only whether a request succeeded and shows `detail`; a script can rely on the statuses above.

## Formulas (`anora.formula`)

The formula box's language, for scripts too: `parse("lit_gap = male_lit - female_lit")` (a `FormulaError` with
`.at`, the character position, when it cannot be read), `evaluate(f, table)` over an `anora.stats.context.UnitTable`
(None where missing), `emit(f, "stata" | "r" | "python")` (the line that makes the variable; Stata's `egen` steps for
`z`, `mean`, `sd`, `rank`, `share`) and `to_latex(f)`. Numbers, keys, `+ - * / ^`, brackets, comparisons (0 or 1),
`if(c, a, b)`, `log log1p asinh exp sqrt abs min max z mean sd rank share missing`. Division by zero, the log of 0 or
less and a missing input give missing in all four; `z`, `mean`, `sd`, `rank` and `share` leave missing values out as
Stata's `egen` does. The app: `POST /api/formula/check` and `POST /api/formula/preview` (refused for a blinded
outcome); the module docstring of `anora.server.formula_routes` gives their bodies.
