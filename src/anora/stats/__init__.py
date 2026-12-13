"""Anora's statistics: the estimators every test and check runs.

Two kinds of module live here, held to different standards.

Viewer ports reproduce the Shrines viewer's JavaScript (tests/parity/pakistan/source/viewer_index.html), and
tests/parity compares their numbers with the viewer's recorded ones bit for bit: linalg (least squares, sandwiches),
models (fit_ols, fit_poisson), design (cj_data, the sample and its columns), run (run_spec, valid_spec, bh), robust
(fragility, the spatial-noise placebo), corr, curve (the specification curve's fits), dist, rng (mulberry32),
context, and the JavaScript arithmetic and number formatting they share (jsmath, jsnum). In them sums run left to
right (linalg._seqsum, not np.sum, which adds pairwise), k x k products are loops, and random numbers come from
mulberry32: do not replace these by np.sum, @ or numpy's generators, however equivalent they look, because the
last bits move and parity fails. Only above linalg.EXACT_K columns, wider than any viewer golden, do they use
LAPACK and numpy's order.

The other modules are numpy/scipy estimators checked against Stata, R or Python references to a tolerance (the
goldens beside their tests in tests/unit): iv, cr2, jackknife, wildboot, permtest, oster, dominance, sensitivity,
diagnostics, regimes, quantreg, huber, boxcox, gwr, mixed, logit, ordered, mlogit, clogit, tobit, betareg, gamma,
ppml, negbin, zeroinfl, hurdle, spline, classify, multiplicity. They may be rewritten freely so long as those pass.
mle holds what they share: rank and least squares on unit-length columns (rank, full_rank, lstsq, resid, xtx_pinv),
the searches for a maximum (newton, fit_ml), and the covariances (cluster_meat, score_sandwich).

A test runs as: a spec (what a conjecture saves) -> run.valid_spec, which refuses what the viewer refuses ->
design.cj_data, the sample and the columns [constant, x terms, c terms, fixed-effect dummies] -> models.fit_ols or
fit_poisson -> run.run_spec, which adds the Conley, Moran, fragility and placebo checks and the headline p ->
anora.analysis.log, which appends it to the hash-chained log. The on-demand checks (anora.analysis.more) refit the
same spec through cj_data and hand the design to an estimator here.
"""
