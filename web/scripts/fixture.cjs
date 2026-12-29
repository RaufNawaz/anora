// The project a browser check runs on (docs/PLAN_1_0.md, F5): VERIFY_FIXTURE names a JSON file that says what the
// write-type check scripts need to know about it. Without VERIFY_FIXTURE it is fixtures/pak-ocha.json, a throwaway
// copy of the laptop's Pakistan project, which holds exactly what the scripts hard-coded before; fixtures/testland.json
// is the offline project fixtures/make_testland.py builds, fixtures/sample.json `anora demo`'s sample (CI's project,
// its files in fixtures/sample/ from fixtures/make_sample.py). Files are relative to the JSON. Its fields:
//   level, unit, unit_label, fe, fe_label, key_column: the level the checks work at, its unit-of-analysis key and the
//     start of its name in the Test form's menu, the coarser level's key and name for fixed effects, and the key
//     column of the CSVs;
//   values, outcome, extra: the made-up datasets ({ key, file }): test_value, test_outcome, and any the project needs
//     beside them (Testland: literacy, which as on Pakistan sorts before test_outcome, and is explore_x2);
//   few: a dataset with values at a few units of the level ({ key, file, x, y }), for a test with too few residual
//     degrees of freedom for a p (verify_conjecture.cjs, whose step fails on a fixture with none);
//   map_values: verify_maps.cjs's CSV (test_a, test_b, test_c); figure_min: the fewest paths and closed rings its SVG
//     and PDF figures hold (one per unit at least);
//   misspelt, meant ({ id, name, value, parent, ratio }), unknown, no_value: the values CSV's misspelt key, the unit it
//     means with its value, its parent's name and the match ratio shown, the key that matches nothing, and a unit
//     with no value;
//   map_unit: a unit verify_maps.cjs reads the card of; explore_x2: a second variable verify_explore.cjs plots on a
//     phone after the outcome is blinded;
//   lines: three made-up lines across the districts; old: the boundary-years check's old units, the ids it keeps (a
//     regular expression), the two it merges and the merged unit's code and name, the old-values CSV with its
//     misspelt key and the name it means, and how many units the bridged column lands on;
//   parents: verify_parent_map.cjs's dataset ({ key, file, column }), whose parent column spells the coarser
//     level's names as the frame does not: each offer it makes ({ parent, unit, name, turns }: the parent value, the
//     unit and name it maps to, the keys it turns exact), its fuzzy key, and an orphan ({ parent, key }) whose parent
//     is in no unit of the frame.
//   drops (optional): the files verify_data.cjs drops in the one drop zone ({ xlsx, xlsx_rows, raster, points,
//     points_rows }, paths relative to the JSON); without it that step is skipped.
//
// As a program it prepares a copy for the scripts that expect the two made-up datasets already imported
// (verify_explore.cjs, verify_review.cjs, verify_rounds.cjs), with the fixture's verdicts, and the fixture's extra ones:
//   VERIFY_FIXTURE=web/scripts/fixtures/testland.json node web/scripts/fixture.cjs <server url>
const fs = require("fs");
const token = require("./token.cjs");
const path = require("path");

const FILE = path.resolve(process.env.VERIFY_FIXTURE || path.join(__dirname, "fixtures", "pak-ocha.json"));
const fx = JSON.parse(fs.readFileSync(FILE, "utf8"));
const at = (rel) => path.resolve(path.dirname(FILE), rel);
for (const d of [fx.values, fx.outcome, ...fx.extra]) d.file = at(d.file);
fx.map_values = at(fx.map_values);
if (fx.few) fx.few.file = at(fx.few.file);
if (fx.parents) fx.parents.file = at(fx.parents.file);
fx.lines = at(fx.lines);
fx.old.values = at(fx.old.values);
fx.path = FILE;
/** The verdicts on the values dataset: the misspelt key confirmed as the unit it means, the unknown one left out. */
fx.verdicts = [
  { source_key: fx.misspelt, source_parent: "", unit_id: fx.meant.id },
  { source_key: fx.unknown, source_parent: "", unit_id: null },
];
/** The data rows of a CSV fixture (its lines but the header). */
fx.rows = (file) => fs.readFileSync(file, "utf8").trim().split(/\r?\n/).length - 1;

module.exports = fx;

if (require.main === module) {
  const url = process.argv[2];
  if (!url) {
    console.error("usage: VERIFY_FIXTURE=<fixture.json> node web/scripts/fixture.cjs <server url>");
    process.exit(2);
  }
  const api = async (method, p, body, raw) => {
    const r = await fetch(new URL(p, url), {
      method, body: raw ?? (body === undefined ? undefined : JSON.stringify(body)),
      headers: { ...(await token(url)), ...(raw || body === undefined ? {} : { "Content-Type": "application/json" }) },
    });
    const text = await r.text();
    if (!r.ok) throw new Error(`${method} ${p}: ${r.status} ${text}`);
    return JSON.parse(text);
  };
  (async () => {
    console.log(`fixture: ${FILE}`);
    for (const [d, verdicts] of [[fx.values, fx.verdicts], [fx.outcome, []], ...fx.extra.map((e) => [e, []])]) {
      const have = await api("GET", "/api/datasets");
      if (have.some((x) => x.key === d.key && x.layer)) { console.log(`${d.key}: already imported`); continue; }
      const pre = await api("POST", `/api/datasets?filename=${encodeURIComponent(path.basename(d.file))}`, undefined, fs.readFileSync(d.file));
      await api("POST", `/api/datasets/${d.key}/match`, { sha256: pre.sha256, filename: pre.filename, level: fx.level, key_column: fx.key_column, by: "name" });
      if (verdicts.length) await api("PUT", `/api/datasets/${d.key}/verdicts`, { verdicts });
      const t = await api("POST", `/api/datasets/${d.key}/import`);
      if (!t.layer || t.failed) throw new Error(`${d.key}: not imported: ${JSON.stringify(t.checks)}`);
      console.log(`${d.key}: imported (${t.rows.length} keys)`);
    }
  })().catch((e) => { console.error(e.message); process.exit(1); });
}
