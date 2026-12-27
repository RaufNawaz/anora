// Records reference outputs ("goldens") from the Shrines research viewer, for Anora's parity tests.
//
// It opens tests/parity/pakistan/source/viewer_index.html in headless Chromium and calls the page's
// own functions (runSpec, cjData, fitOLS, contiguity, stataCode, ...) on fixed inputs, then writes
// what they return to tests/parity/pakistan/golden/. Anora's Python must reproduce these files.
//
// Usage, from the repository root:
//   cd tools/goldens && npm install && npx playwright install chromium   (once)
//   node tools/goldens/make_goldens.cjs
//
// PAGE, OUT, SPECS and CURVE may be set in the environment (paths relative to the current folder; SPECS a module
// like specs.cjs; CURVE the specification whose curve.json is recorded); unset, they are the defaults below, so the
// command above records the Pakistan goldens. The synthetic goldens (PLAN_1_0 A14) set all four:
//   PAGE=build/goldens/sample_page.html OUT=tests/parity/synthetic/golden \
//     SPECS=tools/goldens/specs_sample.cjs CURVE=ols_district_two_x node tools/goldens/make_goldens.cjs
//
// Number encoding in every golden file: JSON has no NaN or Infinity, so a non-finite number is
// written as the string "NaN", "Infinity" or "-Infinity". undefined is written as null.
// Typed arrays are written as plain arrays. Every other value is as the page returned it.
const { chromium } = require('playwright');
const path = require('path');
const fs = require('fs');
const zlib = require('zlib');

const ROOT = path.resolve(__dirname, '..', '..');
const env = (k, d) => (process.env[k] ? path.resolve(process.env[k]) : d);
const PAGE = env('PAGE', path.join(ROOT, 'tests/parity/pakistan/source/viewer_index.html'));
const OUT = env('OUT', path.join(ROOT, 'tests/parity/pakistan/golden'));
const SPECS = require(env('SPECS', './specs.cjs'));
const CURVE = 'golden-' + (process.env.CURVE || 'ols_tehsil_two_x');

const write = (name, obj) => {
  const file = path.join(OUT, name);
  fs.mkdirSync(path.dirname(file), { recursive: true });
  const text = JSON.stringify(obj) + '\n';
  if (name.endsWith('.gz')) fs.writeFileSync(file, zlib.gzipSync(Buffer.from(text), { level: 9 }));
  else fs.writeFileSync(file, text);
  console.log(`wrote ${name} (${(fs.statSync(file).size / 1024).toFixed(0)} KB)`);
};

(async () => {
  const browser = await chromium.launch();
  const page = await browser.newPage();
  const errors = [];
  page.on('pageerror', (e) => errors.push(String(e)));
  await page.goto(require('url').pathToFileURL(PAGE).href);
  await page.waitForFunction(() => typeof V !== 'undefined' && V && V.kind);

  // enc(): the encoding described at the top of this file. Defined in the page so that every
  // evaluate() below can use it.
  await page.evaluate(() => {
    window.enc = (v) => {
      if (v === undefined || v === null) return null;
      if (typeof v === 'number') return Number.isFinite(v) ? v : String(v);
      if (typeof v === 'string' || typeof v === 'boolean') return v;
      if (ArrayBuffer.isView(v)) return Array.from(v, window.enc);
      if (Array.isArray(v)) return v.map(window.enc);
      if (v instanceof Map) return [...v.entries()].map(window.enc);
      if (v instanceof Set) return [...v].map(window.enc);
      if (typeof v === 'function') return null;
      const o = {};
      for (const k of Object.keys(v)) o[k] = window.enc(v[k]);
      return o;
    };
  });

  // ---- 1. meta -------------------------------------------------------------------------------
  write(
    'meta.json',
    await page.evaluate(() =>
      enc({
        VIEWER_VERSION,
        DATA_ID,
        units: UNITS.map((u) => u[0]),
        n: Object.fromEntries(UNITS.map((u) => [u[0], feats(u[0]).length])),
        MIN_DF,
        CUTS,
        cutsFor: Object.fromEntries(UNITS.map((u) => [u[0], cutsFor(u[0])])),
        KM,
        LAHORE,
        EXPO,
        GROUPS,
        FE_AT,
        PLACEBO_R,
        SC_MAX_C,
        TF: Object.keys(TF),
        // The variables "Test a conjecture" accepts, and the units each exists at.
        variables: Object.values(CJV).map((v) => ({
          key: v.key,
          label: v.label,
          group: v.group,
          units: v.units,
          good: IND[v.key] ? IND[v.key].good : null,
        })),
      }),
    ),
  );

  // ---- 2. the tables, as the page holds them after loading -----------------------------------
  // One file per unit: ids, names and every property column. This is what cjData() reads.
  for (const u of ['province', 'district', 'tehsil', 'hex']) {
    const t = await page.evaluate((u) => {
      const fsU = feats(u);
      const cols = u === 'hex' ? D.hex.cols : [...new Set(fsU.flatMap((f) => Object.keys(f.p)))];
      const keep = cols.filter((c) => c !== 'id' && c !== 'name');
      return enc({
        unit: u,
        ids: fsU.map((f) => f.id),
        names: fsU.map((f) => f.name),
        columns: Object.fromEntries(keep.map((c) => [c, fsU.map((f) => (f.p[c] === undefined ? null : f.p[c]))])),
      });
    }, u);
    write(`tables/${u}.json.gz`, t);
  }

  // ---- 3. geometry-derived structures --------------------------------------------------------
  // contiguity: neighbour indices per unit. centroids: [lon, lat]. admin: district and province id.
  for (const u of ['province', 'district', 'tehsil', 'hex']) {
    const g = await page.evaluate((u) => {
      const a = adminOf(u);
      return enc({ unit: u, contiguity: contiguity(u), centroids: coordsOf(u), dist: a.dist, prov: a.prov });
    }, u);
    write(`geometry/${u}.json.gz`, g);
  }
  // The polygons themselves (rounded to 4 decimals in the page), for porting contiguity and centroids.
  for (const u of ['province', 'district', 'tehsil']) {
    const g = await page.evaluate((u) => enc({ unit: u, ids: feats(u).map((f) => f.id), geometry: feats(u).map((f) => f.geom) }), u);
    write(`geometry/${u}_polygons.json.gz`, g);
  }

  // ---- 4. primitives -------------------------------------------------------------------------
  write(
    'primitives.json',
    await page.evaluate(() => {
      const rnd = mulberry32(20261030);
      const first = Array.from({ length: 50 }, () => rnd());
      const perm = Array.from({ length: 20 }, (_, i) => i);
      shuffle(perm, mulberry32(20261030));
      const a = [3, 1, 4, 1, 5, 9, 2, 6, 5, 3, 5],
        b = [2, 7, 1, 8, 2, 8, 1, 8, 2, 8, 4];
      const X = [[1, 1, 1, 1, 1, 1], [1, 2, 3, 4, 5, 7], [2, 1, 4, 3, 6, 5]].map((c) => Float64Array.from(c));
      const y = Float64Array.from([1.1, 1.9, 3.2, 3.9, 5.1, 6.8]);
      const yc = Float64Array.from([0, 1, 3, 2, 6, 9]);
      const tGrid = [0.1, 0.5, 1, 1.96, 2, 2.5, 3, 5, 10],
        dfGrid = [1, 2, 5, 10, 30, 100, 1000];
      return enc({
        mulberry32_seed_20261030_first50: first,
        shuffle_0to19_seed_20261030: perm,
        ranks: { input: a, output: ranks(a) },
        pctRanks: { input: a, output: pctRanks(a) },
        spearman: { x: a, y: b, output: spearman(a, b) },
        lsq: { X, y, output: lsq(X, y, 6) },
        fitOLS: { X, y, output: fitOLS(X, y, 6, null) },
        fitOLS_clustered: { X, y, cl: [0, 0, 1, 1, 2, 2], output: fitOLS(X, y, 6, Int32Array.from([0, 0, 1, 1, 2, 2])) },
        fitPoisson: { X, y: yc, output: fitPoisson(X, yc, null, 6, null) },
        fitPoisson_offset: {
          X,
          y: yc,
          off: [0, 0.1, 0.2, 0.3, 0.4, 0.5],
          output: fitPoisson(X, yc, Float64Array.from([0, 0.1, 0.2, 0.3, 0.4, 0.5]), 6, null),
        },
        invSmall: { input: [[4, 1, 0], [1, 3, 1], [0, 1, 2]], output: invSmall([[4, 1, 0], [1, 3, 1], [0, 1, 2]]) },
        // jStat's distribution functions as the page calls them: two-sided p and 0.975 critical value.
        pval_t: tGrid.flatMap((t) => dfGrid.map((df) => ({ t, df, p: pval(t, df) }))),
        pval_normal: tGrid.map((t) => ({ t, p: pval(t, Infinity) })),
        crit_t: dfGrid.map((df) => ({ df, q: crit(df) })),
        crit_normal: crit(Infinity),
        chisq_sf: [0.5, 1, 3.84, 10, 30].flatMap((x) => [1, 2, 5].map((k) => ({ x, k, p: 1 - jStat.chisquare.cdf(x, k) }))),
        f_sf: [0.5, 1, 4, 10].flatMap((x) => [[1, 10], [2, 30], [5, 100]].map(([d1, d2]) => ({ x, d1, d2, p: 1 - jStat.centralF.cdf(x, d1, d2) }))),
        stataName: ['literacy', 'a'.repeat(32), 'b'.repeat(33), 'share_pop_within_60min_city_2024_extra'].map((k, i) => ({ k, i, output: stataName(k, i) })),
      });
    }),
  );

  // ---- 5. one file per specification ---------------------------------------------------------
  const index = [];
  const entries = [];
  for (const [name, spec] of Object.entries(SPECS)) {
    const t0 = Date.now();
    const g = await page.evaluate(
      ({ name, spec }) => {
        const out = { name, spec };
        out.validSpec = validSpec(spec);
        if (out.validSpec) return enc(out); // refused before any estimate
        const u = spec.unit;
        const d = cjData(spec, u);
        if (d.error) {
          out.cjData = { error: d.error };
          out.runSpec = runSpec(spec, u, true);
          return enc(out);
        }
        const fsU = d.fs;
        out.cjData = {
          n: d.n,
          k: d.k,
          nMiss: d.nMiss,
          nBad: d.nBad,
          nFe: d.nFe,
          nFeG: d.nFeG,
          nZeroFe: d.nZeroFe,
          idx: d.idx,
          ids: d.idx.map((i) => fsU[i].id),
          y: d.y,
          X: d.X,
          off: d.off,
          cl: d.cl,
          distinct: d.distinct,
        };
        const pois = spec.model === 'poisson';
        const F = pois ? fitPoisson(d.X, d.y, d.off, d.n, d.cl) : fitOLS(d.X, d.y, d.n, d.cl);
        out.fit = F;
        const res = runSpec(spec, u, true);
        out.runSpec = res;
        if (!res.error) {
          out.hidden = { idx: res._.idx, resid: res._.resid, fitted: res._.fitted, y: res._.y };
          // The neighbour lists Moran's I used, among the units in the fit (positions 0..n-1).
          out.neighbours = neighbours(spec, u, d.idx);
          // A log entry with a fixed id and time, so the generated code is reproducible.
          const { _, ...r } = res;
          const e = { id: 'golden-' + name, ts: '2026-11-26T00:00:00.000Z', dataId: DATA_ID, statement: spec.statement, spec, maupOf: null, ctx: null, ...r };
          out.entry = e;
          out.stataCode = stataCode(e);
          out.rCode = rCode(e);
          const q = stataRequest(e, false);
          out.stataRequest = { ...q, rows: u === 'hex' ? null : q.rows };
          out.stataDataCsv_length = stataDataCsv(q).length;
          out.hypKeys = e.terms.filter((t) => t.role === 'x').map((t) => hypKey(e, t));
        }
        return enc(out);
      },
      { name, spec },
    );
    write(`specs/${name}.json.gz`, g);
    const r = g.runSpec || {};
    index.push({
      name,
      unit: spec.unit,
      model: spec.model,
      se: spec.se,
      fe: spec.fe,
      refused: g.validSpec || null,
      error: r.error || (g.cjData && g.cjData.error) || null,
      n: r.n ?? null,
      k: r.k ?? null,
      seconds: +((Date.now() - t0) / 1000).toFixed(1),
    });
    if (g.entry) entries.push(g.entry);
  }
  write('specs/index.json', index);

  // ---- 6. Benjamini-Hochberg across all the entries above, in order --------------------------
  write(
    'bh.json',
    await page.evaluate((entries) => {
      const dec = (v) =>
        v === 'Infinity' ? Infinity : v === '-Infinity' ? -Infinity : v === 'NaN' ? NaN : Array.isArray(v) ? v.map(dec) : v && typeof v === 'object' ? Object.fromEntries(Object.entries(v).map(([k, x]) => [k, dec(x)])) : v;
      LOG.length = 0;
      for (const e of entries) LOG.push(dec(e));
      const B = bh();
      return enc({
        m: B.m,
        runs: B.runs,
        hidden: B.hidden,
        adjusted: LOG.flatMap((e) => e.terms.filter((t) => t.role === 'x').map((t) => ({ entry: e.id, key: t.key, pH: t.pH, hypKey: hypKey(e, t), bh: B.of(e, t) }))),
      });
    }, entries),
  );

  // ---- 7. specification curve for one test ---------------------------------------------------
  write(
    'curve.json',
    await page.evaluate(({ entries, CURVE }) => {
      const e = entries.find((x) => x.id === CURVE);
      const dims = { c: true, u: true, tf: true, fe: true };
      const L = curveSpecs(e, dims);
      return enc({ entry: e.id, dims, curveSpecs: L, quickFit: L.map((s) => quickFit(s, 1)) });
    }, { entries, CURVE }),
  );

  if (errors.length) {
    console.error('page errors:\n' + errors.join('\n'));
    process.exitCode = 1;
  }
  await browser.close();
  console.table(index);
})().catch((e) => {
  console.error(e);
  process.exit(1);
});
