# The on-demand checks (methods reference)

Generated from `src/anora/analysis/registry.py` by `python -m anora.analysis.registry --write`; do not edit by hand (tests/unit/test_registry.py compares them). Every check refits a logged test and logs nothing; each withholds its p below 10 residual degrees of freedom of the fit it rests on (decision 2), except those whose p is a rank among permutations or sign patterns (Where the residuals cluster (local Moran), Residual correlogram, Wild cluster bootstrap, Permutation p), which show it with a note saying so; each is refused while the plan blinds a variable it reads. The full description of each is its row in docs/API.md.

## Does one place decide it?

| Check | Applies to | Reports | Route | `anora check` | Python |
|---|---|---|---|---|---|
| DFBETAS and the leverage plot | OLS | DFBETAS: units that move x's coefficient most (x=) | `GET /api/analyses/{id}/dfbeta?x=0` | `dfbeta` | `.dfbeta(id, x=0)` |
| Jackknife standard errors | OLS, or clustered | jackknife SEs (CV3 and CR2 over clusters, else HC3) | `GET /api/analyses/{id}/jackknife` | `jackknife` | `.jackknife(id)` |
| Where the residuals cluster (local Moran) | any test | local Moran clusters of the residuals (perms=) | `GET /api/analyses/{id}/residual-lisa?perms=999` | `residual-lisa` | `.residual_lisa(id, perms=999)` |
| Prediction out of sample | OLS | out-of-sample R² with and without x: leave one out, leave each group out (group=) | `GET /api/analyses/{id}/predictive?group=` | `predictive` | `.predictive(id, group=None)` |

## Is space doing the work?

| Check | Applies to | Reports | Route | `anora check` | Python |
|---|---|---|---|---|---|
| LM tests for lag and error | OLS | LM tests for a spatial lag or error | `GET /api/analyses/{id}/lm` | `lm` | `.lm(id)` |
| Spatial lag and error models | OLS | an OLS test refitted as spatial lag and error models (method=gm or ml) and SLX | `GET /api/analyses/{id}/lag?method=gm` | `lag` | `.lag(id, method='gm')` |
| Residual correlogram | any test | Moran's I of the residuals by distance band (perms=) | `GET /api/analyses/{id}/correlogram?perms=999` | `residual-correlogram` | `.residual_correlogram(id, perms=999)` |
| Geographically weighted regression | OLS | geographically weighted regression | `GET /api/analyses/{id}/gwr` | `gwr` | `.gwr(id)` |
| Coefficients free across groups (regimes) | OLS | Chow tests across regimes (group=, vc=) | `GET /api/analyses/{id}/regimes?group=&vc=classical` | `regimes` | `.regimes(id, group, vc='classical')` |

## Is the inference right?

| Check | Applies to | Reports | Route | `anora check` | Python |
|---|---|---|---|---|---|
| Wild cluster bootstrap | OLS and clustered | wild cluster bootstrap p (x=, B=, seed=) | `GET /api/analyses/{id}/wildboot?x=0` | `wildboot` | `.wildboot(id, x=0, B=9999, seed=1)` |
| Permutation p | OLS | Freedman-Lane permutation p (x=, B=, seed=, within=province) | `GET /api/analyses/{id}/permutation?x=0&B=9999&seed=1&within=` | `permutation` | `.permutation(id, x=0, B=9999, seed=1, within=None)` |
| VIF, heteroskedasticity, normality and RESET | OLS | VIF, Breusch-Pagan, White, Jarque-Bera, RESET, condition number, AIC/BIC of an OLS test | `GET /api/analyses/{id}/diagnostics` | `diagnostics` | `.diagnostics(id)` |
| Mixed model (random intercepts) | any test | a random intercept by group: ICC, LR, Hausman and Mundlak tests (group=, method=reml, ml or logit for OLS, aghq, laplace or nb for Poisson, vc=model or robust, x= for a random slope) | `GET /api/analyses/{id}/mixed?group=&method=&vc=model&x=` | `mixed` | `.mixed(id, group, method=None, vc='model', x=None)` |

## Is the outcome's form right?

| Check | Applies to | Reports | Route | `anora check` | Python |
|---|---|---|---|---|---|
| Logit refit | OLS | an OLS test of a 0/1 outcome refitted as a logit (link=probit for a probit, cloglog for a complementary log-log model; ologit or oprobit for 3 to 10 ordered values; firth for Firth's penalized logit; mlogit for 3 to 10 unordered values; clogit for the conditional logit of a test with fixed effects; beta for a beta regression of shares) | `GET /api/analyses/{id}/logit?link=logit` | `logit` | `.logit(id, link='logit')` |
| Poisson refit (PPML) | OLS | an OLS test refitted by Poisson pseudo-maximum likelihood on its outcome untransformed (its 0s as they are, no 1 added before a log) | `GET /api/analyses/{id}/ppml` | `ppml` | `.ppml(id)` |
| Gamma GLM | OLS | an OLS test of an outcome above 0 refitted as a gamma GLM (log link) | `GET /api/analyses/{id}/gamma` | `gamma` | `.gamma(id)` |
| Tobit | OLS | an OLS test refitted as Tobit (limits=lower, upper or both) | `GET /api/analyses/{id}/tobit?limits=lower` | `tobit` | `.tobit(id, limits='lower')` |
| Box-Cox | OLS | the Box-Cox power of the outcome, with LR tests of -1, 0 (log) and 1 | `GET /api/analyses/{id}/boxcox` | `boxcox` | `.boxcox(id)` |
| Dispersion test | Poisson | overdispersion and zero counts of a Poisson test | `GET /api/analyses/{id}/dispersion` | `dispersion` | `.dispersion(id)` |
| Negative binomial | Poisson | a Poisson test refitted as NB2 | `GET /api/analyses/{id}/negbin` | `negbin` | `.negbin(id)` |
| Zero-inflated counts | Poisson | a Poisson test refitted as zero-inflated Poisson (inflate=cons or vars; dist=negbin for zinb) | `GET /api/analyses/{id}/zip?inflate=cons&dist=poisson` | `zip` | `.zip(id, inflate='cons', dist='poisson')` |
| Hurdle model | Poisson | a Poisson test refitted as a hurdle model (dist=negbin for negative binomial counts) | `GET /api/analyses/{id}/hurdle?dist=poisson` | `hurdle` | `.hurdle(id, dist='poisson')` |

## Is the line the right shape?

| Check | Applies to | Reports | Route | `anora check` | Python |
|---|---|---|---|---|---|
| Predictions | any test | predicted outcome across x (x=, points=) | `GET /api/analyses/{id}/predictions?x=0&points=25` | `predictions` | `.predictions(id, x=0, points=25)` |
| Spline | any test | is x's relation linear? a restricted cubic spline (x=, knots=4) | `GET /api/analyses/{id}/spline?x=0&knots=4` | `spline` | `.spline(id, x=0, knots=4)` |
| Added-variable plot | OLS | added-variable plot (x=) | `GET /api/analyses/{id}/avplot?x=0` | `avplot` | `.avplot(id, x=0)` |
| Quantile regression | OLS | quantile regression (q=) | `GET /api/analyses/{id}/quantile?q=0.5` | `quantile` | `.quantile(id, q=0.5)` |
| Interaction | any test | refit with x times m (x=, m=) | `GET /api/analyses/{id}/interaction?x=&m=` | `interaction` | `.interaction(id, x, m)` |
| Huber's robust regression | OLS | an OLS test refitted by Huber's M-estimator | `GET /api/analyses/{id}/huber` | `huber` | `.huber(id)` |

## What if something was left out?

| Check | Applies to | Reports | Route | `anora check` | Python |
|---|---|---|---|---|---|
| An omitted variable (sensitivity) | OLS | omitted-variable bounds | `GET /api/analyses/{id}/sensitivity` | `sensitivity` | `.sensitivity(id)` |
| Each variable's share of R² (dominance) | OLS | Shapley shares of R² and beta coefficients | `GET /api/analyses/{id}/dominance` | `dominance` | `.dominance(id)` |
| Instrumental variables (2SLS) | any test | 2SLS, x instrumented by z (x=, z=key1,key2) | `GET /api/analyses/{id}/iv?x=&z=` | `iv` | `.iv(id, x, z)` |
| Weighted least squares | any test | an OLS test by weighted least squares (by=key) | `GET /api/analyses/{id}/weighted?by=` | `weighted` | `.weighted(id, by)` |

## Do the coefficients hold under other tests?

| Check | Applies to | Reports | Route | `anora check` | Python |
|---|---|---|---|---|---|
| A weighted sum of coefficients | any test | a weighted sum of coefficients (w=1,-1) | `GET /api/analyses/{id}/lincom?w=` | `lincom` | `.lincom(id, w)` |
| Equivalence (two one-sided tests) | any test | TOST that x's coefficient is near 0 (x=, std=0.1 or bound=) | `GET /api/analyses/{id}/equivalence?x=0&std=0.1&bound=` | `equivalence` | `.equivalence(id, x=0, std=0.1, bound=None)` |
| Compare with another test | any test | x's coefficient against another test's, as suest (other=ID, x=, std=) | `GET /api/analyses/{id}/compare?with=&x=0&std=0.1` | `compare` | `.compare(id, other, x=0, std=0.1)` |
| Joint test of several terms | any test | joint Wald test (pick=0,1) | `GET /api/analyses/{id}/joint?pick=` | `joint` | `.joint(id, pick)` |
