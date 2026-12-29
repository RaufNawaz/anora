// Browser check of "Read with care" (PLAN_1_0 decision 20, Rauf, 26 December 2026), against a running Anora server
// serving a THROWAWAY COPY of a project: it imports the fixture's datasets (web/scripts/fixture.cjs; VERIFY_FIXTURE,
// e.g. fixtures/testland.json), logs three tests and SEALS A PLAN, which cannot be undone. Not part of the build.
//
//   VERIFY_FIXTURE=web/scripts/fixtures/testland.json node web/scripts/verify_care.cjs <server url> <screenshot folder>
//
// Through the API: test A (the values and the extra variable, clustered by the coarser level: few clusters, no p, one
// unit deciding it, units left out) and test B (the same, robust, no sign predicted); then a plan holding one other
// test is sealed and test C, not in it, is logged. On each card (1400 x 900, light): the server's warnings come in
// decision 20's order (few df or few clusters; one unit decides the sign; residual spatial autocorrelation; units left
// out; modelled data; then the rest, warnings before notes); the card shows the first three of them, in that order,
// and "and N more", which opens the rest and closes them again; "Exploratory" shows on B (no sign predicted) and C
// (logged after the seal, not in the plan), last and outside the three, and not on A; a test opened after another
// shows its own first three. No causal word, no console error. Exits 1 on any failure.
const launch = require("./launch.cjs");
const token = require("./token.cjs");
const fs = require("fs");
const path = require("path");
const { execFileSync } = require("child_process");
const FX = require("./fixture.cjs");

const [url, outDir] = process.argv.slice(2);
if (!url || !outDir) {
  console.error("usage: VERIFY_FIXTURE=<fixture.json> node verify_care.cjs <server url> <screenshot folder>");
  process.exit(2);
}
fs.mkdirSync(outDir, { recursive: true });
const CARE = [["few_clusters", "no_p"], ["drop", "lopo_sign", "lopo_p", "one_unit"], ["moran"], ["dropped"], ["coarse_support", "modelled"]];
/** A warning's place: its group in CARE (the rest after them), then warnings before notes. */
const rank = (f) => [((i) => (i < 0 ? CARE.length : i))(CARE.findIndex((ks) => ks.includes(f.key))), f.severity === "warning" ? 0 : 1];
const CAUSAL = /\b(effects?|impacts?|leads? to|led to|drives?|driven|causes?|caused|causal|affects?|affected)\b/i;
const failures = [];
const ok = (m) => console.log(`  ok  ${m}`);
const fail = (c, m) => { failures.push(`${c}: ${m}`); console.log(`  FAIL ${c}: ${m}`); };

async function api(method, p, body) {
  const r = await fetch(new URL(p, url), { method, body: body === undefined ? undefined : JSON.stringify(body),
    headers: { ...(await token(url)), ...(body === undefined ? {} : { "Content-Type": "application/json" }) } });
  const text = await r.text();
  if (!r.ok) throw new Error(`${method} ${p}: ${r.status} ${text}`);
  return JSON.parse(text);
}

const X2 = FX.explore_x2;
const spec = (tag, se, sign, xs) => ({ statement: `Districts with higher test_value have higher test_outcome (care ${tag})`, unit: FX.unit,
  y: { key: "test_outcome", tf: "none" }, x: xs.map((key) => ({ key, tf: "none", sign })), c: [], model: "ols", se, fe: null,
  exposure: null, weights: "contig", k: 6, perms: 199, mperms: 199, seed: 11, places: null, composite: null });

async function logTest(s) {
  const { job } = await api("POST", "/api/conjectures", s);
  for (let i = 0; i < 600; i++) {
    const j = await api("GET", `/api/jobs/${job}`);
    if (j.state === "failed") throw new Error(`${s.statement}: ${j.error}`);
    if (j.state === "done") return (await api("GET", "/api/analyses")).entries.find((e) => e.id === j.result.id);
    await new Promise((r) => setTimeout(r, 300));
  }
  throw new Error(`${s.statement}: not done`);
}

async function card(page, tag, e, exploratory) {
  const ctx = `test ${tag} (#${e.id})`;
  console.log(`\n${ctx}: ${e.flags.length} warnings: ${e.flags.map((f) => f.key).join(", ")}`);
  const r = e.flags.map(rank);
  const sorted = r.every((x, i) => i === 0 || r[i - 1][0] < x[0] || (r[i - 1][0] === x[0] && r[i - 1][1] <= x[1]));
  if (!sorted) fail(ctx, `the server's order is not decision 20's: ${e.flags.map((f) => `${f.key}/${f.severity}`).join(", ")}`);
  else ok("the server's warnings are in decision 20's order");
  const twice = e.flags.filter((f, i) => ["few_clusters", "no_p", "moran"].includes(f.key) && e.flags.findIndex((g) => g.key === f.key && g.text === f.text) < i);
  if (twice.length) fail(ctx, `a whole-fit warning repeated: ${twice.map((f) => f.key).join(", ")}`);
  else ok("each whole-fit warning once");
  if (e.spec.se.startsWith("cl_") && e.flags[0]?.key !== "few_clusters") fail(ctx, `a clustered test on ${e.G} clusters starts with ${e.flags[0]?.key}`);
  await page.locator("[data-host=cj] .cj-view", { hasText: /^Log/ }).click();
  await page.locator("[data-host=cj] .cj-log-table tr", { hasText: e.statement }).locator("button.link", { hasText: "Open" }).click();
  await page.waitForFunction((id) => new RegExp(`Test #${id}\\b`).test(document.querySelector("#cj-title")?.textContent ?? ""), String(e.id), { timeout: 30000 });
  const care = page.locator("[data-host=cj] .cj-care");
  const items = async () => care.locator(".cj-flags > li").evaluateAll((ls) => ls.map((l) => ({
    key: l.getAttribute("data-key"), exp: l.classList.contains("cj-flag-exploratory"), text: l.textContent.replace(/\s+/g, " ").trim() })));
  const same = (got, want) => got.length === want.length && got.every((g, i) => g.key === want[i].key && g.text.endsWith(want[i].text.replace(/\s+/g, " ").trim()));
  const read = async (n, when) => {
    const got = await items();
    const flags = got.filter((g) => !g.exp), exp = got.filter((g) => g.exp);
    if (!same(flags, e.flags.slice(0, n))) fail(ctx, `${when}: shown ${JSON.stringify(flags.map((g) => g.key))}, want the server's first ${n}`);
    else ok(`${when}: ${flags.length} shown, the server's first ${n} in its order`);
    if (exploratory === null ? exp.length : !(exp.length === 1 && got.at(-1).exp && got.at(-1).text === `Exploratory: ${exploratory}`))
      fail(ctx, `${when}: the Exploratory line: ${JSON.stringify(exp)}`);
    else ok(`${when}: ${exploratory === null ? "no Exploratory line" : `last, uncounted: "${got.at(-1).text}"`}`);
  };
  await read(Math.min(3, e.flags.length), "closed");
  const more = care.locator(".cj-care-more");
  if (e.flags.length > 3) {
    const t = (await more.innerText()).trim();
    if (t !== `and ${e.flags.length - 3} more` || (await more.getAttribute("aria-expanded")) !== "false") fail(ctx, `the button: "${t}"`);
    else ok(`"${t}"`);
    await page.screenshot({ path: path.join(outDir, `care-${tag}-closed.png`) });
    await more.click();
    await read(e.flags.length, "opened");
    if ((await more.getAttribute("aria-expanded")) !== "true") fail(ctx, "aria-expanded not true when open");
    await page.waitForTimeout(800);   // the rows fade in one after another
    await care.screenshot({ path: path.join(outDir, `care-${tag}-open.png`) });
    const text = (await care.innerText()).replace(/fixed[ -]effects?/gi, "");
    if (CAUSAL.test(text)) fail(ctx, `a causal word: ${text.match(CAUSAL)[0]}`);
    else ok("no causal word");
    if (tag === "A") return;   // left open: the next test must show its own first three
    await more.click();
    await read(Math.min(3, e.flags.length), "closed again");
  } else if (await more.count()) fail(ctx, "\"and N more\" with three warnings or fewer");
  await care.screenshot({ path: path.join(outDir, `care-${tag}.png`) });
}

(async () => {
  execFileSync(process.execPath, [path.join(__dirname, "fixture.cjs"), url], { stdio: "inherit" });
  const cl = `cl_${FX.fe}`;
  const A = await logTest(spec("A", cl, "+", ["test_value", X2]));
  const B = await logTest(spec("B", "hc1", "0", ["test_value", X2]));
  await api("PUT", "/api/plan", { title: "care check", authors: "", known: "", blind: false, base_sha256: (await api("GET", "/api/plan")).file_sha256,
    tests: [{ statement: "planned (care)", spec: spec("planned", "hc1", "+", [X2]) }] });   // 409 on a copy sealed before
  await api("POST", "/api/plan/seal");
  const C = await logTest(spec("C", "hc1", "+", ["test_value"]));
  if (C.plan_status !== "exploratory") throw new Error(`test C is ${C.plan_status}, not exploratory`);
  const browser = await launch();
  const context = await browser.newContext({ viewport: { width: 1400, height: 900 }, colorScheme: "light" });
  const page = await context.newPage();
  const errors = [];
  page.on("console", (m) => m.type() === "error" && !/tiles\.openfreemap|ERR_TUNNEL|net::ERR/.test(m.text()) && errors.push(m.text()));
  page.on("pageerror", (e) => errors.push(e.message));
  try {
    await page.goto(url, { waitUntil: "domcontentloaded" });
    await page.waitForSelector(".rail-item[data-section=test]", { timeout: 60000 });
    if (!(await page.locator("#section-panel[data-section=test]:not([hidden])").count())) await page.locator(".rail-item[data-section=test]").click();
    await card(page, "A", A, null);
    await card(page, "B", B, "no sign was predicted.");
    await card(page, "C", C, "logged after the plan was sealed, and not in it.");
  } catch (e) {
    fail("browser", e.message.split("\n")[0]);
  } finally {
    if (errors.length) fail("console", JSON.stringify(errors.slice(0, 5)));
    else ok("no console errors");
    await browser.close();
  }
  console.log(`\n${failures.length ? `${failures.length} FAILURE(S)` : "all passed"}; screenshots in ${outDir}`);
  for (const f of failures) console.log(`  ${f}`);
  process.exit(failures.length ? 1 : 0);
})().catch((e) => { console.log(`setup failed: ${e.message}`); process.exit(1); });
