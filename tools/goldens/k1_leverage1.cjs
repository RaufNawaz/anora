// Re-records fragility's most influential unit ("frag.top") in the four goldens Rauf's ruling of
// 26 December 2026 moves (decision 17, PLAN_1_0 K1; PARITY.md): a unit at leverage 1 - 1e-9 or above
// is given no Cook's D, as Stata's cooksd, where the viewer gave it D = Infinity (h >= 1) or rounding
// over rounding (h just below 1).
//
// It opens a copy of tests/parity/pakistan/source/viewer_index.html with that one line of fragility()
// changed (the source file itself is never edited), calls the page's runSpec for each of the four
// specifications, and writes its frag.top in place of the recorded one, at runSpec.frag.top and
// entry.frag.top. Every other byte of each golden's JSON text is kept as recorded on 26 November 2026:
// a whole re-recording would move other rows in the last bit (a newer Chromium's Math), which this
// ruling does not cover. Then run `python tests/unit/test_guard.py --write`.
//
// Usage, from the repository root:   node tools/goldens/k1_leverage1.cjs
const { chromium } = require('playwright');
const path = require('path');
const fs = require('fs');
const os = require('os');
const zlib = require('zlib');

const ROOT = path.resolve(__dirname, '..', '..');
const SOURCE = path.join(ROOT, 'tests/parity/pakistan/source/viewer_index.html');
const OUT = path.join(ROOT, 'tests/parity/pakistan/golden/specs');
const SPECS = require('./specs.cjs');
const NAMES = ['ols_district_fe_province', 'ols_tehsil_fe_province_cl_district', 'ols_tehsil_fe_district',
  'poisson_district_fe_province'];
const OLD = 'D = h < 1 ? (e2 * h) / (k * (pois ? 1 : s2) * (1 - h) ** 2) : Infinity;';
const NEW = 'D = h < 1 - 1e-9 ? (e2 * h) / (k * (pois ? 1 : s2) * (1 - h) ** 2) : -Infinity;';

// The end of the JSON value starting at text[i] ('{' or '['), strings skipped.
const valueEnd = (text, i) => {
  let depth = 0;
  for (let j = i; j < text.length; j++) {
    const c = text[j];
    if (c === '"') {
      for (j++; text[j] !== '"'; j++) if (text[j] === '\\') j++;
    } else if (c === '{' || c === '[') depth++;
    else if (c === '}' || c === ']') if (--depth === 0) return j + 1;
  }
  throw new Error('unbalanced JSON');
};

// The text with every frag's "top" value replaced by top (a JSON string); the count replaced.
const splice = (text, top) => {
  let out = '', at = 0, n = 0;
  for (let i = text.indexOf('"frag":{"lev":'); i >= 0; i = text.indexOf('"frag":{"lev":', i + 1)) {
    const lev = i + '"frag":{"lev":'.length;
    const key = valueEnd(text, lev);
    if (text.slice(key, key + 7) !== ',"top":') throw new Error('frag.top does not follow frag.lev');
    const start = key + 7, end = valueEnd(text, start);
    out += text.slice(at, start) + top;
    at = end;
    n++;
  }
  return [out + text.slice(at), n];
};

(async () => {
  const html = fs.readFileSync(SOURCE, 'utf8');
  if (html.split(OLD).length !== 2) throw new Error("the viewer's Cook's D line is not where it was");
  const page_ = path.join(fs.mkdtempSync(path.join(os.tmpdir(), 'anora-k1-')), 'viewer_index.html');
  fs.writeFileSync(page_, html.replace(OLD, NEW));
  const browser = await chromium.launch();
  const page = await browser.newPage();
  await page.goto(require('url').pathToFileURL(page_).href);
  await page.waitForFunction(() => typeof V !== 'undefined' && V && V.kind);
  for (const name of NAMES) {
    // make_goldens.cjs's encoding: a non-finite number as its string (none is expected here).
    const top = await page.evaluate((spec) => {
      const enc = (v) => (typeof v === 'number' ? (Number.isFinite(v) ? v : String(v))
        : Array.isArray(v) || ArrayBuffer.isView(v) ? Array.from(v, enc)
        : v && typeof v === 'object' ? Object.fromEntries(Object.keys(v).map((k) => [k, enc(v[k])])) : v ?? null);
      return JSON.stringify(enc(runSpec(spec, spec.unit, true).frag.top));
    }, SPECS[name]);
    const file = path.join(OUT, `${name}.json.gz`);
    const [text, n] = splice(zlib.gunzipSync(fs.readFileSync(file)).toString('utf8'), top);
    if (n !== 2) throw new Error(`${name}: ${n} frag rows, expected 2 (runSpec and entry)`);
    fs.writeFileSync(file, zlib.gzipSync(Buffer.from(text), { level: 9 }));
    const t = JSON.parse(top);
    console.log(`${name}: frag.top is now ${t.name} (D = ${t.D})`);
  }
  await browser.close();
})().catch((e) => {
  console.error(e);
  process.exit(1);
});
