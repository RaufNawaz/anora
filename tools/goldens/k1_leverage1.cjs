// Re-records fragility's most influential unit ("frag.top") and largest leverage ("frag.lev") in the four
// goldens Rauf's rulings of 26 December 2026 move (decision 17, PLAN_1_0 K1 and K1b; PARITY.md): a unit at
// leverage 1 - 1e-9 or above is given no Cook's D, as Stata's cooksd, where the viewer gave it D = Infinity
// (h >= 1) or rounding over rounding (h just below 1); and among units at leverage 1 - 1e-9 or above the
// largest-leverage row names the first by unit id, where the viewer named whichever rounding put highest.
//
// It opens a copy of tests/parity/pakistan/source/viewer_index.html with those two lines of fragility()
// changed (the source file itself is never edited), calls the page's runSpec for each of the four
// specifications, and writes its frag.top in place of the recorded one, at runSpec.frag and entry.frag; its
// frag.lev only where the second rule names another unit than the unchanged page does (a tie at leverage 1),
// else the recorded frag.lev is kept. Every other byte of each golden's JSON text is kept as recorded on
// 26 November 2026:
// a whole re-recording would move other rows in the last bit (a newer Chromium's Math), which this
// ruling does not cover. Running it again gives the same files. Then run
// `python tests/unit/test_guard.py --write`.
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
const LEV_OLD = 'if (h > hmax) {';
const LEV_NEW = 'if (h >= 1 - 1e-9 && hmax >= 1 - 1e-9 ? d.fs[d.idx[i]].id < d.fs[d.idx[ih]].id : h > hmax) {';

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

// The text with every frag's "top" value replaced by top and, unless lev is null, its "lev" by lev (JSON
// strings); the count replaced.
const splice = (text, lev, top) => {
  let out = '', at = 0, n = 0;
  for (let i = text.indexOf('"frag":{"lev":'); i >= 0; i = text.indexOf('"frag":{"lev":', i + 1)) {
    const start = i + '"frag":{"lev":'.length;
    const key = valueEnd(text, start);
    if (text.slice(key, key + 7) !== ',"top":') throw new Error('frag.top does not follow frag.lev');
    out += text.slice(at, start) + (lev ?? text.slice(start, key)) + ',"top":' + top;
    at = valueEnd(text, key + 7);
    n++;
  }
  return [out + text.slice(at), n];
};

(async () => {
  const html = fs.readFileSync(SOURCE, 'utf8');
  if (html.split(OLD).length !== 2) throw new Error("the viewer's Cook's D line is not where it was");
  if (html.split(LEV_OLD).length !== 2) throw new Error("the viewer's largest-leverage line is not where it was");
  const page_ = path.join(fs.mkdtempSync(path.join(os.tmpdir(), 'anora-k1-')), 'viewer_index.html');
  fs.writeFileSync(page_, html.replace(OLD, NEW).replace(LEV_OLD, LEV_NEW));
  const browser = await chromium.launch();
  const open = async (file) => {
    const p = await browser.newPage();
    await p.goto(require('url').pathToFileURL(file).href);
    await p.waitForFunction(() => typeof V !== 'undefined' && V && V.kind);
    return p;
  };
  const page = await open(page_), unchanged = await open(SOURCE);
  for (const name of NAMES) {
    // make_goldens.cjs's encoding: a non-finite number as its string (none is expected here).
    const frag = (p) => p.evaluate((spec) => {
      const enc = (v) => (typeof v === 'number' ? (Number.isFinite(v) ? v : String(v))
        : Array.isArray(v) || ArrayBuffer.isView(v) ? Array.from(v, enc)
        : v && typeof v === 'object' ? Object.fromEntries(Object.keys(v).map((k) => [k, enc(v[k])])) : v ?? null);
      const frag = runSpec(spec, spec.unit, true).frag;
      return [JSON.stringify(enc(frag.lev)), JSON.stringify(enc(frag.top))];
    }, SPECS[name]);
    const [lev, top] = await frag(page), [lev0] = await frag(unchanged);
    // Without a tie the two pages agree and the recorded row stays: this Chromium moves some last bits.
    const tie = JSON.parse(lev).name !== JSON.parse(lev0).name;
    const file = path.join(OUT, `${name}.json.gz`);
    const [text, n] = splice(zlib.gunzipSync(fs.readFileSync(file)).toString('utf8'), tie ? lev : null, top);
    if (n !== 2) throw new Error(`${name}: ${n} frag rows, expected 2 (runSpec and entry)`);
    fs.writeFileSync(file, zlib.gzipSync(Buffer.from(text), { level: 9 }));
    const l = JSON.parse(lev), t = JSON.parse(top);
    console.log(`${name}: frag.top is now ${t.name} (D = ${t.D}); frag.lev ` +
      (tie ? `is now ${l.name} (h = ${l.h}), was ${JSON.parse(lev0).name}` : 'kept as recorded (no tie at leverage 1)'));
  }
  await browser.close();
})().catch((e) => {
  console.error(e);
  process.exit(1);
});
