// Browser check of the p rule for on-demand checks (decision 2; PRule.tsx, more.withhold_p), against a
// running Anora server serving a THROWAWAY COPY of the demo project, whose latest test (claude-1) is an
// OLS on 5 districts with 2 coefficients: 3 residual degrees of freedom, fewer than 10.
//
//   node web/scripts/verify_p_rule.cjs <server url> <screenshot folder>
//
// At 1400x900: opens the latest result (#view=result), runs "VIF, heteroskedasticity, normality and RESET",
// finds the note "p withheld: the fit this check rests on has 3 residual degrees of freedom (5 units less 2
// coefficients), fewer than 10" and every p cell of the checks table a dash while the statistics are shown;
// presses "Show anyway" and finds the p cells as the server computed them (p_rule.values of
// GET /api/analyses/claude-1/diagnostics) and the note saying they are shown anyway; the log has as many
// lines as before. No console error but the blocked basemap. Exits 1 on any failure.
const { chromium } = require("playwright");
const fs = require("fs");
const path = require("path");

const [url, outDir] = process.argv.slice(2);
if (!url || !outDir) {
  console.error("usage: node verify_p_rule.cjs <server url> <screenshot folder>");
  process.exit(2);
}
fs.mkdirSync(outDir, { recursive: true });
const ID = "claude-1";
const failures = [];
const fail = (m) => { failures.push(m); console.log(`  FAIL ${m}`); };
const ok = (m) => console.log(`  ok   ${m}`);
const fp = (x) => (x === null ? "—" : x < 0.0001 ? "< 0.0001" : x.toFixed(4));

(async () => {
  const browser = await chromium.launch();
  const page = await browser.newPage({ viewport: { width: 1400, height: 900 } });
  const errors = [];
  page.on("console", (m) => { if (m.type() === "error" && !/openfreemap|Failed to load resource|ERR_|basemap|style/i.test(m.text())) errors.push(m.text()); });
  page.on("pageerror", (e) => errors.push(String(e)));
  const api = await (await page.request.get(`${url}api/analyses/${ID}/diagnostics`)).json();
  const rule = api.p_rule;
  if (!rule || !rule.withheld || rule.df !== 3 || api.bp.p !== null) fail(`the server's answer: ${JSON.stringify(rule)}, bp.p ${api.bp?.p}`);
  else ok(`the server withholds p: ${rule.why}`);
  const linesBefore = (await (await page.request.get(`${url}api/analyses`)).text()).length;

  await page.goto(`${url}#view=result`);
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

  if (errors.length) fail(`console errors: ${errors.join(" | ")}`);
  await browser.close();
  console.log(failures.length ? `${failures.length} failure(s)` : "verify_p_rule: all passed");
  process.exit(failures.length ? 1 : 0);
})().catch((e) => {
  console.error(e);
  process.exit(1);
});
