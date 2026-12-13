"""The rest of the viewer's "Test a conjecture" (tests/parity/pakistan/source/viewer_index.html), for
any project; anora.server.analysis_more serves it, through the names re-exported here (more.<name>).

    units_of(project_dir, ctx, e)        per-unit y, fitted, residual of a test (residMap 5933, rvf 5895)
    every_unit(project_dir, ctx, e)      the same test at every unit, each logged as a re-run (maup 5967)
    curve(ctx, e, dims, xi)              the specification curve (curveUI 6109, curveShow 6205); not logged
    curve_csv(c)                         its CSV (6299)
    log_csv / log_md / log_json(...)     the log exported (logCSV 6717, logMD 6725, logJSON 6750)
    rerun(project_dir, ctx, obj)         a spec, a list of specs or an export run and logged again (6766)
    unit_csv(ctx, u)                     every value at one unit, with its ids and centroid (unitCSV 6800)

and the on-demand checks, *_of(ctx, e, ...), each refitting a logged test e from its spec, by family:

    common    what every refit shares: _data / _refit / _plus (the test's sample and fit again), _terms, _design,
              the fixed-effect dummies' groups (_live_fe, _fe_group, ...), _beside (two fits side by side)
    spatial   units_of, the LM tests, the spatial lag/error/SAC/Durbin refits, correlogram, residual LISA, GWR
    checks    diagnostics, dispersion, dominance, quantiles, regimes, the random intercept, prediction, Box-Cox,
              sensitivity, the added-variable plot, DFBETAs, the wild bootstrap, permutations, predictions
    models    the same outcome by another model: hurdle, logit and its kin, tobit, jackknife, Huber, gamma, PPML,
              zero-inflated, negative binomial
    terms     the terms changed or tested together: IV, weights, interaction, spline, joint, lincom, equivalence,
              two tests compared
    curves    every_unit and the specification curve
    export    the log exported, rerun, unit_csv
"""
# How one on-demand check (the *_of(ctx, e, ...) functions, e.g. models.huber_of) is wired end to end; a new one
# needs every step, or it is missing from a surface or leaks blinded data:
#   1. here: name_of(ctx, e, ...) -> dict in its family's module, refitting test e from its spec; ValueError for
#      anything it refuses; and its name in the imports below
#   2. server/analysis_more.py: GET /api/analyses/{id}/<name> -> refit(id_, e, ctx, more.name_of, ...) (409 on ValueError)
#   3. server/plan_routes.py: <name> in the per-test route list, so a sealed plan's blinded variables stay unseen
#   4. api.py: Project.<name>(id_) -> self._check(id_, "name_of", ...) (blinding and data checks, Refused on ValueError)
#   5. cli.py: CHECKS["<name>"], the help line `anora check` lists
#   6. web/src/api.ts: api.<name>(id) and its response type
#   7. web/src/results/<section>.tsx: the Part that fetches and draws it, placed on the result card by ResultCard.tsx
#   8. docs/API.md: the `.<name>(id)` row
# The design X from cj_data (via _data / _refit) is a list of columns [const, x terms, c terms, FE dummies], so the
# j-th explanatory variable is column 1 + j, the terms are 1..nt, and columns from extra(d) come after the dummies.

from anora.analysis.more.checks import (  # noqa: F401
    BENCH_K,
    DFBETA_TOP,
    PRED_POINTS,
    WILD_B,
    _block,
    _classical,
    _loo,
    avplot_of,
    boxcox_of,
    dfbeta_of,
    diagnostics_of,
    dispersion_of,
    dominance_of,
    mixed_of,
    permutation_of,
    predictions_of,
    predictive_of,
    quantile_of,
    regimes_of,
    sensitivity_of,
    wildboot_of,
)
from anora.analysis.more.common import (  # noqa: F401
    _beside,
    _cj,
    _data,
    _design,
    _fe_group,
    _flat_groups_out,
    _live_fe,
    _plus,
    _refit,
    _terms,
    _whole_groups,
)
from anora.analysis.more.curves import (  # noqa: F401
    CURVE_NOTE,
    CURVE_P_NOTE,
    CURVES,
    EVERY_UNIT_NOTE,
    _js,
    _row,
    curve,
    curve_csv,
    default_dims,
    every_unit,
    read_curve,
    save_curve,
)
from anora.analysis.more.export import (  # noqa: F401
    RERUN_MAX,
    _now,
    _signof,
    csv_cell,
    csv_cols,
    log_csv,
    log_json,
    log_md,
    log_rows,
    rerun,
    unit_csv,
)
from anora.analysis.more.models import (  # noqa: F401
    HUBER_LOW,
    ORDERED_MAX,
    _beta,
    _clogit,
    _firth,
    _mlogit,
    _ordered,
    gamma_of,
    huber_of,
    hurdle_of,
    jackknife_of,
    logit_of,
    negbin_of,
    ppml_of,
    tobit_of,
    zip_of,
)
from anora.analysis.more.spatial import (  # noqa: F401
    ALT_WEIGHTS,
    SPLIT_KEYS,
    _residuals,
    correlogram_of,
    gwr_of,
    lag_of,
    lm_of,
    residual_lisa_of,
    std_resid,
    units_of,
)
from anora.analysis.more.terms import (  # noqa: F401
    INTERACTION_AT,
    IV_MAX,
    SPLINE_POINTS,
    _scores,
    compare_of,
    equivalence_of,
    interaction_of,
    iv_of,
    joint_of,
    lincom_of,
    spline_of,
    weighted_of,
)
from anora.stats.curve import SC_MAX  # noqa: F401  (anora.server.analysis_more reads more.SC_MAX)
from anora.stats.permtest import PERM_B  # noqa: F401  (and more.PERM_B)
