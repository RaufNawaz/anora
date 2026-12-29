// The specifications recorded as the synthetic goldens (PLAN_1_0 A14; docs/findings/synthetic_goldens_2026-12.md),
// on the sample (`anora demo`) through the viewer page tools/goldens/sample_page.py writes. Each is the counterpart of
// one in specs.cjs, in the viewer's own format, with the sample's variables: welfare, clinics_per_10k and population
// at districts, health_budget_pp at provinces, n_clinics (a count) at every level and hexagon.
//
// Left out, and why (24 in specs.cjs, 20 here):
// - the five tehsil specifications: the sample has no tehsils. ols_tehsil_knn, ols_tehsil_two_x,
//   ols_tehsil_fe_province_cl_district and poisson_tehsil_cl_district are moved to districts (clustered by province,
//   the only level above), ols_tehsil_fe_district has no counterpart (district fixed effects need a level below
//   districts);
// - the three hexagon estimates (ols_hex_h3, ols_hex_fe_province_cl_district, poisson_hex_exposure): the sample has
//   one variable at hexagons (n_clinics), so no regression can be run there; refusals at hexagons are kept;
// - refuse_log1p_negative: no variable of the sample takes a value at or below -1;
// - ols_district_composite: a composite needs two indicators with a direction and only welfare has one, so it is
//   kept as the refusal it becomes (refuse_composite_one_direction).
// Added: poisson_province_few_df, the sample's own test at provinces (4 units).
const base = {
  format: 'shrines-viewer-conjecture',
  v: 1,
  statement: 'golden',
  fe: null,
  exposure: null,
  weights: 'contig',
  k: 6,
  perms: 2000,
  mperms: 999,
  seed: 20261030,
  places: null,
  composite: null,
};
const v = (key, tf = 'none', sign) => (sign === undefined ? { key, tf } : { key, tf, sign });
const S = (o) => ({ ...base, ...o });

module.exports = {
  // ---- OLS ------------------------------------------------------------------------------------
  ols_district_hc1: S({
    unit: 'district', model: 'ols', se: 'hc1',
    y: v('welfare'), x: [v('clinics_per_10k', 'log1p', '+')], c: [v('population')],
  }),
  ols_district_classical: S({
    unit: 'district', model: 'ols', se: 'classical',
    y: v('welfare'), x: [v('clinics_per_10k', 'log1p', '+')], c: [v('population')],
  }),
  ols_district_cl_province: S({
    unit: 'district', model: 'ols', se: 'cl_province',
    y: v('welfare'), x: [v('clinics_per_10k', 'none', '+')], c: [v('population', 'log1p')],
  }),
  ols_district_fe_province: S({
    unit: 'district', model: 'ols', se: 'hc1', fe: 'province',
    y: v('welfare'), x: [v('clinics_per_10k', 'z', '+')], c: [],
  }),
  ols_district_asinh: S({
    unit: 'district', model: 'ols', se: 'hc1',
    y: v('welfare', 'asinh'), x: [v('n_clinics', 'asinh_z', '0')], c: [v('clinics_per_10k', 'z')],
  }),
  ols_district_knn: S({
    unit: 'district', model: 'ols', se: 'hc1', weights: 'knn', k: 6,
    y: v('welfare', 'z'), x: [v('clinics_per_10k', 'z', '+')], c: [v('population')],
  }),
  ols_district_two_x: S({
    unit: 'district', model: 'ols', se: 'hc1',
    y: v('welfare'), x: [v('clinics_per_10k', 'none', '+'), v('n_clinics', 'log1p', '-')],
    c: [v('population', 'log1p')],
  }),
  ols_district_fe_province_cl_province: S({
    unit: 'district', model: 'ols', se: 'cl_province', fe: 'province',
    y: v('welfare'), x: [v('clinics_per_10k', 'none', '+')], c: [v('population', 'log1p')],
  }),
  ols_province_few_df: S({
    unit: 'province', model: 'ols', se: 'hc1',
    y: v('health_budget_pp'), x: [v('n_clinics', 'none', '+')], c: [],
  }),
  // ---- Poisson --------------------------------------------------------------------------------
  poisson_district_exposure: S({
    unit: 'district', model: 'poisson', se: 'robust', exposure: 'population',
    y: v('n_clinics'), x: [v('welfare', 'none', '+')], c: [],
  }),
  poisson_district_no_exposure: S({
    unit: 'district', model: 'poisson', se: 'robust',
    y: v('n_clinics'), x: [v('welfare', 'z', '+')], c: [],
  }),
  poisson_district_fe_province: S({
    unit: 'district', model: 'poisson', se: 'robust', fe: 'province', exposure: 'population',
    y: v('n_clinics'), x: [v('welfare', 'none', '+')], c: [],
  }),
  poisson_district_cl_province: S({
    unit: 'district', model: 'poisson', se: 'cl_province', exposure: 'population',
    y: v('n_clinics'), x: [v('welfare', 'none', '+')], c: [v('clinics_per_10k', 'log1p')],
  }),
  poisson_province_few_df: S({
    unit: 'province', model: 'poisson', se: 'robust',
    y: v('n_clinics'), x: [v('health_budget_pp', 'none', '+')], c: [],
  }),
  // ---- refusals -------------------------------------------------------------------------------
  refuse_not_at_unit: S({
    unit: 'hex', model: 'ols', se: 'hc1', weights: 'h3',
    y: v('welfare'), x: [v('n_clinics', 'none', '+')], c: [],
  }),
  refuse_fe_district_at_hex: S({
    unit: 'hex', model: 'ols', se: 'hc1', fe: 'district', weights: 'h3',
    y: v('n_clinics'), x: [v('welfare', 'none', '+')], c: [],
  }),
  refuse_poisson_non_count: S({
    unit: 'district', model: 'poisson', se: 'robust',
    y: v('welfare'), x: [v('clinics_per_10k', 'none', '+')], c: [],
  }),
  refuse_no_sign: S({
    unit: 'district', model: 'ols', se: 'hc1',
    y: v('welfare'), x: [v('clinics_per_10k')], c: [],
  }),
  refuse_duplicate_variable: S({
    unit: 'district', model: 'ols', se: 'hc1',
    y: v('welfare'), x: [v('clinics_per_10k', 'none', '+')], c: [v('clinics_per_10k', 'z')],
  }),
  refuse_composite_one_direction: S({
    unit: 'district', model: 'ols', se: 'hc1', composite: ['welfare', 'clinics_per_10k'],
    y: v('composite'), x: [v('n_clinics', 'log1p', '+')], c: [],
  }),
};
