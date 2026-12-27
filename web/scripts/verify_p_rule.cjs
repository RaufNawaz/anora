// Browser check of the p rule for on-demand checks (decision 2; PRule.tsx, more.withhold_p), against a
// running Anora server serving a THROWAWAY COPY of the fixture's project (VERIFY_FIXTURE, fixture.cjs; the sample in
// CI: tools/ci/browser_checks.sh). It imports the fixture's few dataset itself (Testland: few_values.csv, 5
// districts) and logs an OLS of its y on its x there: 5 units less 2 coefficients, 3 residual degrees of freedom,
// fewer than 10. That test is the latest.
//
//   node web/scripts/verify_p_rule.cjs <server url> <screenshot folder>
//
// At 1400x900: opens the latest result (#view=result) and its "All checks", runs "VIF, heteroskedasticity, normality and RESET",
// finds the note "p withheld: the fit this check rests on has 3 residual degrees of freedom (5 units less 2
// coefficients), fewer than 10" and every p cell of the checks table a dash while the statistics are shown;
// presses "Show anyway" and finds the p cells as the server computed them (p_rule.values of
// GET /api/analyses/<id>/diagnostics) and the note saying they are shown anyway; the log has as many
// lines as before. Then, on a second page, the joint test's sentence when its p is withheld on G - 1 while the
// fit's n - k is enough (few false): the few units cannot give that case, so this page's answers are
// MOCKED in the browser (a control added to the test's spec so the joint test is offered, and the review's
// clustered answer, F(2, 2) = 2965.39 with p withheld, few false); the sentence must say "p withheld", never
// "their covariance is singular", and Show anyway must put the p back. No console error but the blocked
// basemap. Exits 1 on any failure.
const launch = require("./launch.cjs");   // VERIFY_ENGINE: chromium (default) or webkit
const token = require("./token.cjs");
const fs = require("fs");
const path = require("path");

const [url, outDir] = process.argv.slice(2);
if (!url || !outDir) {
  console.error("usage: node verify_p_rule.cjs <server url> <screenshot folder>");
  process.exit(2);
}
fs.mkdirSync(outDir, { recursive: true });
const FX = require("./fixture.cjs");
let ID = null;
const failures = [];
const fail = (m) => { failures.push(m); console.log(`  FAIL ${m}`); };
const ok = (m) => console.log(`  ok   ${m}`);
const fp = (x) => (x === null ? "—" : x < 0.0001 ? "< 0.0001" : x.toFixed(4));

(async () => {
  const browser = await launch();   // the server's session for this check's pages (token.browser, token.session)
  const page = await browser.newPage({ viewport: { width: 1400, height: 900 } });
  const errors = [];
  page.on("console", (m) => { if (m.type() === "error" && !/openfreemap|Failed to load resource|ERR_|basemap|style/i.test(m.text())) errors.push(m.text()); });
  page.on("pageerror", (e) => errors.push(String(e)));
  // The few dataset and the test on it, through the API.
  const F = FX.few;
  if (!F) throw new Error(`the fixture (${path.basename(FX.path)}) names no dataset with values at a few units (few)`);
  const W = { headers: { ...(await token(url)) } };
  const call = async (method, p, data) => {
    const r = await page.request.fetch(`${url}${p}`, { method, ...W, ...(data === undefined ? {} : { data }) });
    if (!r.ok()) throw new Error(`${method} ${p}: ${r.status()} ${await r.text()}`);
    return r.json();
  };
  const pre = await call("POST", `api/datasets?filename=${encodeURIComponent(path.basename(F.file))}`, fs.readFileSync(F.file));
  await call("POST", `api/datasets/${F.key}/match`, { sha256: pre.sha256, filename: pre.filename, level: FX.level, key_column: FX.key_column, by: "name" });
  const imp = await call("POST", `api/datasets/${F.key}/import`);
  if (!imp.layer || imp.failed) throw new Error(`${F.key}: not imported: ${JSON.stringify(imp.checks)}`);
  const unit = (await call("GET", "api/variables")).units.find((u) => u.level === FX.level)?.key;
  const { job } = await call("POST", "api/conjectures", {
    statement: `${FX.unit_label}s with higher ${F.x} have higher ${F.y} (the p rule)`, unit, y: { key: F.y, tf: "none" },
    x: [{ key: F.x, tf: "none", sign: "+" }], c: [], model: "ols", se: "hc1", fe: null, exposure: null, weights: "contig",
    k: 6, perms: 199, mperms: 199, seed: 11, places: null, composite: null });
  for (let i = 0; i < 300 && !ID; i++) {
    const j = await call("GET", `api/jobs/${job}`);
    if (j.state === "failed") throw new Error(`the test was not run: ${j.error}`);
    if (j.state === "done") ID = j.result.id;
    else await page.waitForTimeout(500);
  }
  ok(`test ${ID} logged on the ${imp.rows.length} units of ${F.key}`);
  const api = await (await page.request.get(`${url}api/analyses/${ID}/diagnostics`)).json();
  const rule = api.p_rule;
  if (!rule || !rule.withheld || rule.df !== 3 || api.bp.p !== null) fail(`the server's answer: ${JSON.stringify(rule)}, bp.p ${api.bp?.p}`);
  else ok(`the server withholds p: ${rule.why}`);
  const linesBefore = (await (await page.request.get(`${url}api/analyses`)).text()).length;

  await page.goto(`${url}#view=result`);
  await page.locator(".plate-all > summary").click({ timeout: 60000 });   // the checks sit under "All checks" (PLAN_1_0 0.3)
  const button = page.getByRole("button", { name: "VIF, heteroskedasticity, normality and RESET" });
  await button.waitFor({ timeout: 60000 });
  await button.click();
  const note = page.locator(".p-rule.is-withheld");
  await note.waitFor({ timeout: 60000 });
  const text = (await note.innerText()).replace(/\s+/g, " ");
  if (!text.startsWith("p withheld: the fit this check rests on has 3 residual degrees of freedom (5 units less 2 coefficients), fewer than 10")) fail(`note "${text}"`);
  else ok(`note: ${text}`);
  const table = page.locator("table.cj-table", { hasText: "Breusch–Pagan" });
  const cells = async () => table.locator("tbody tr").evaluateAll((rows) => rows.map((r) => [...r.querySelectorAll("td")].map((c) => c.textContent.trim())));
  const before = await cells();
  if (!before.length || !before.every((r) => r[r.length - 1] === "—" && r[0] !== "—")) fail(`withheld rows ${JSON.stringify(before)}`);
  else ok(`${before.length} checks: statistics shown, every p a dash`);
  await page.screenshot({ path: path.join(outDir, "p-rule-withheld.png") });

  await note.getByRole("button", { name: "Show anyway" }).click();
  await page.locator(".p-rule:not(.is-withheld)").waitFor({ timeout: 10000 });
  const after = await cells();
  const want = new Map(rule.values.map(([p, v]) => [p.join("."), v]));
  const bp = after.find((r) => r[0] !== undefined) && after[0];
  if (!bp || bp[bp.length - 1] !== fp(want.get("bp.p"))) fail(`after Show anyway ${JSON.stringify(after)}; bp.p ${want.get("bp.p")}`);
  else ok(`Show anyway: Breusch–Pagan p ${bp[bp.length - 1]}, as the server computed it`);
  if (after.some((r) => r[r.length - 1] === "—")) fail(`a p still a dash: ${JSON.stringify(after)}`);
  const shown = (await page.locator(".p-rule").innerText()).replace(/\s+/g, " ");
  if (!/^p shown anyway: the fit this check rests on has 3 residual degrees of freedom/.test(shown)) fail(`shown note "${shown}"`);
  else ok(`note: ${shown}`);
  await page.screenshot({ path: path.join(outDir, "p-rule-shown.png") });
  const linesAfter = (await (await page.request.get(`${url}api/analyses`)).text()).length;
  if (linesAfter !== linesBefore) fail("the log changed");
  else ok("nothing logged");

  // The joint test, its p withheld on G - 1 with few false (mocked: see the header).
  const mock = await browser.newPage({ viewport: { width: 1400, height: 900 } });
  mock.on("pageerror", (e) => errors.push(String(e)));
  await mock.route(/\/api\/analyses$/, async (route) => {
    const res = await route.fetch();
    const body = await res.json();
    for (const e of body.entries) if (e.id === ID) e.spec = { ...e.spec, c: [...(e.spec.c || []), { key: e.spec.x[0].key, tf: "log" }] };
    await route.fulfill({ response: res, json: body });
  });
  await mock.route(/\/api\/analyses\/[^/]+\/joint\?/, (route) => route.fulfill({ json: {
    id: ID, unit: "district", n: 36, model: "ols", terms: [], pick: [0, 1], stat: 2965.39, df: [2, 2], p: null, few: false,
    p_rule: { df: 2, min_df: 10, withheld: true, values: [[["p"], 0.0003]],
      why: "the fit this check rests on has 2 residual degrees of freedom (3 clusters, G \u2212 1), fewer than 10",
      text: "p withheld: the fit this check rests on has 2 residual degrees of freedom (3 clusters, G \u2212 1), fewer than 10. "
        + "The test\u2019s own p is shown, flagged as resting on few clusters: read it with care. The statistics are shown." } } }));
  await mock.goto(`${url}#view=result`);
  await mock.locator(".plate-all > summary").click({ timeout: 60000 });
  const jointButton = mock.getByRole("button", { name: "Test them jointly" });
  await jointButton.waitFor({ timeout: 60000 });
  await jointButton.click();
  const jointNote = mock.locator("p.note", { hasText: "joint Wald test" });
  await jointNote.waitFor({ timeout: 20000 });
  const jt = (await jointNote.innerText()).replace(/\s+/g, " ");
  if (!/= 2,?965\.390, p withheld\./.test(jt) || /singular|too few/.test(jt)) fail(`joint sentence "${jt}"`);
  else ok(`joint, p withheld on G \u2212 1: ${jt.slice(0, 90)}`);
  await mock.locator(".p-rule.is-withheld").getByRole("button", { name: "Show anyway" }).click();
  const jt2 = (await jointNote.innerText()).replace(/\s+/g, " ");
  if (!/p 0\.0003\./.test(jt2)) fail(`joint after Show anyway "${jt2}"`);
  else ok("joint, Show anyway: p 0.0003");
  await mock.screenshot({ path: path.join(outDir, "p-rule-joint.png") });

  if (errors.length) fail(`console errors: ${errors.join(" | ")}`);
  await browser.close();
  console.log(failures.length ? `${failures.length} failure(s)` : "verify_p_rule: all passed");
  process.exit(failures.length ? 1 : 0);
})().catch((e) => {
  console.error(e);
  process.exit(1);
});
