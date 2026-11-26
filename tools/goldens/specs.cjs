// The specifications whose results are recorded as goldens. Each is a "Test a conjecture" spec in
// the viewer's own format (see validSpec() in viewer_index.html). Together they cover every model,
// standard-error kind, fixed-effect level, neighbour definition, transform and unit, and the
// refusals. Adding one: add it here, run make_goldens.cjs, commit the new file.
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
    y: v('literacy'), x: [v('n_mus_pre1857', 'log1p', '+')], c: [v('ntl_2023_popw')],
  }),
  ols_district_classical: S({
    unit: 'district', model: 'ols', se: 'classical',
    y: v('literacy'), x: [v('n_mus_pre1857', 'log1p', '+')], c: [v('ntl_2023_popw')],
  }),
  ols_district_cl_province: S({
    unit: 'district', model: 'ols', se: 'cl_province',
    y: v('literacy'), x: [v('rwi_popw', 'none', '+')], c: [v('travel_city_min_popw', 'log1p')],
  }),
  ols_district_fe_province: S({
    unit: 'district', model: 'ols', se: 'hc1', fe: 'province',
    y: v('literacy'), x: [v('rwi_popw', 'z', '+')], c: [],
  }),
  ols_district_asinh: S({
    unit: 'district', model: 'ols', se: 'hc1',
    y: v('rwi_popw', 'asinh'), x: [v('n_site', 'asinh_z', '0')], c: [v('literacy', 'z')],
  }),
  ols_tehsil_knn: S({
    unit: 'tehsil', model: 'ols', se: 'hc1', weights: 'knn', k: 6,
    y: v('literacy', 'z'), x: [v('rwi_popw', 'z', '+')], c: [v('travel_city_min_popw')],
  }),
  ols_tehsil_two_x: S({
    unit: 'tehsil', model: 'ols', se: 'hc1',
    y: v('literacy'), x: [v('rwi_popw', 'none', '+'), v('n_mus', 'log1p', '-')],
    c: [v('ntl_2023_popw'), v('travel_city_min_popw', 'log1p')],
  }),
  ols_tehsil_fe_province_cl_district: S({
    unit: 'tehsil', model: 'ols', se: 'cl_district', fe: 'province',
    y: v('literacy'), x: [v('rwi_popw', 'none', '+')], c: [v('ntl_2023_popw')],
  }),
  ols_tehsil_fe_district: S({
    unit: 'tehsil', model: 'ols', se: 'hc1', fe: 'district',
    y: v('literacy'), x: [v('rwi_popw', 'none', '+')], c: [],
  }),
  ols_province_few_df: S({
    unit: 'province', model: 'ols', se: 'hc1',
    y: v('rwi_popw'), x: [v('ntl_2023_popw', 'none', '+')], c: [],
  }),
  ols_hex_h3: S({
    unit: 'hex', model: 'ols', se: 'hc1', weights: 'h3',
    y: v('rwi_popw', 'z'), x: [v('ntl_2023_popw', 'z', '+')], c: [v('travel_city_min_popw')],
  }),
  ols_hex_fe_province_cl_district: S({
    unit: 'hex', model: 'ols', se: 'cl_district', fe: 'province', weights: 'h3',
    y: v('rwi_popw'), x: [v('ntl_2023_popw', 'log1p', '+')], c: [],
  }),
  ols_district_composite: S({
    unit: 'district', model: 'ols', se: 'hc1', composite: ['literacy', 'rwi_popw'],
    y: v('composite'), x: [v('n_site', 'log1p', '+')], c: [],
  }),
  // ---- Poisson --------------------------------------------------------------------------------
  poisson_district_exposure: S({
    unit: 'district', model: 'poisson', se: 'robust', exposure: 'pop2023',
    y: v('n_site'), x: [v('literacy', 'none', '+')], c: [v('ntl_2023_popw')],
  }),
  poisson_district_no_exposure: S({
    unit: 'district', model: 'poisson', se: 'robust',
    y: v('n_site'), x: [v('literacy', 'z', '+')], c: [],
  }),
  poisson_district_fe_province: S({
    unit: 'district', model: 'poisson', se: 'robust', fe: 'province', exposure: 'pop_kontur_2023',
    y: v('n_mus'), x: [v('rwi_popw', 'none', '+')], c: [],
  }),
  poisson_tehsil_cl_district: S({
    unit: 'tehsil', model: 'poisson', se: 'cl_district', exposure: 'pop2023',
    y: v('n_site'), x: [v('literacy', 'none', '+')], c: [v('rwi_popw')],
  }),
  poisson_hex_exposure: S({
    unit: 'hex', model: 'poisson', se: 'robust', exposure: 'pop_kontur_2023', weights: 'h3',
    y: v('n_site'), x: [v('rwi_popw', 'none', '+')], c: [],
  }),
  // ---- refusals -------------------------------------------------------------------------------
  // rwi_popw falls to -1.246 at hexagon level, where log(1+x) is undefined.
  refuse_log1p_negative: S({
    unit: 'hex', model: 'ols', se: 'hc1', weights: 'h3',
    y: v('ntl_2023_popw'), x: [v('rwi_popw', 'log1p', '+')], c: [],
  }),
  refuse_not_at_unit: S({
    unit: 'hex', model: 'ols', se: 'hc1', weights: 'h3',
    y: v('literacy'), x: [v('rwi_popw', 'none', '+')], c: [],
  }),
  refuse_fe_district_at_hex: S({
    unit: 'hex', model: 'ols', se: 'hc1', fe: 'district', weights: 'h3',
    y: v('rwi_popw'), x: [v('ntl_2023_popw', 'none', '+')], c: [],
  }),
  refuse_poisson_non_count: S({
    unit: 'district', model: 'poisson', se: 'robust',
    y: v('literacy'), x: [v('rwi_popw', 'none', '+')], c: [],
  }),
  refuse_no_sign: S({
    unit: 'district', model: 'ols', se: 'hc1',
    y: v('literacy'), x: [v('rwi_popw')], c: [],
  }),
  refuse_duplicate_variable: S({
    unit: 'district', model: 'ols', se: 'hc1',
    y: v('literacy'), x: [v('rwi_popw', 'none', '+')], c: [v('rwi_popw', 'z')],
  }),
};
