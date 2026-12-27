// Browser check that opening a check is recorded (decision 7, Rauf, 27 December 2026: as called; src/anora/analysis/
// checkview.py), against a running Anora server serving a THROWAWAY COPY of a project that is a git repository with one
// commit and the fixture's datasets imported (`node web/scripts/fixture.cjs <server url>`; VERIFY_FIXTURE, e.g.
// fixtures/testland.json). The copy's folder is given, so its analyses/log.jsonl can be read. Not part of the build.
//
//   VERIFY_FIXTURE=web/scripts/fixtures/testland.json node web/scripts/verify_check_viewed.cjs <server url> <screenshot folder> <project folder>
//
// A test is run through the API (after the commit). At 1400x900, light: Test, Log, Open the test, "All checks" says
// that opening a check writes one line to the log; the diagnostics check is asked and answers; the log then holds
// exactly one check-viewed line, naming the check (diagnostics), the test and the SHA-256 of a result, with no
// statistic in it, and the log's tests and the BH family are as they were. The page is loaded again and the same check
// asked again: the same result in the same server session writes no second line. Log, "What co-authors added since a
// commit", HEAD, Show: the sheet's By person table has the column "checks opened", the person's row counts 1 new test
// and 1 check opened, and the sheet lists "opened check diagnostics of #<id>". No console error, no sideways scroll.
// Exits 1 on any failure.
const launch = require("./launch.cjs");
const token = require("./token.cjs");
const fs = require("fs");
const path = require("path");
const FX = require("./fixture.cjs");

const [url, outDir, project] = process.argv.slice(2);
if (!url || !outDir || !project) {
  console.error("usage: VERIFY_FIXTURE=<fixture.json> node verify_check_viewed.cjs <server url> <screenshot folder> <project folder>");
  process.exit(2);
}
fs.mkdirSync(outDir, { recursive: true });
const BASEMAP_HOST = "tiles.openfreemap.org";
const failures = [];
const ok = (m) => console.log(`  ok   ${m}`);
const fail = (c, m) => { failures.push(`${c}: ${m}`); console.log(`  FAIL ${c}: ${m}`); };

async function api(method, p, body) {
  const r = await fetch(new URL(p, url), { method, body: body === undefined ? undefined : JSON.stringify(body),
    headers: { ...(await token(url)), ...(body === undefined ? {} : { "Content-Type": "application/json" }) } });
  const text = await r.text();
  if (!r.ok) throw new Error(`${method} ${p}: ${r.status} ${text}`);
  return JSON.parse(text);
}

/** The log's lines as stored, and its check-viewed lines. */
function logLines() {
  const lines = fs.readFileSync(path.join(project, "analyses", "log.jsonl"), "utf8").split("\n").filter((s) => s.trim()).map((s) => JSON.parse(s));
  return { lines, viewed: lines.filter((o) => o.type === "event" && o.event === "check-viewed") };
}

async function runTest() {
  const spec = { statement: "Check-viewed check", unit: FX.unit, y: { key: "test_outcome", tf: "none" },
    x: [{ key: "test_value", tf: "none", sign: "+" }], c: [], model: "ols", se: "classical", fe: null, exposure: null,
    weights: "contig", k: 6, perms: 199, mperms: 199, seed: 3, places: null, composite: null };
  const { job } = await api("POST", "/api/conjectures", spec);
  for (let i = 0; i < 600; i++) {
    const j = await api("GET", `/api/jobs/${job}`);
    if (j.state === "failed") throw new Error(j.error);
    if (j.state === "done") return (await api("GET", "/api/analyses")).entries.find((e) => e.id === j.result.id);
    await new Promise((r) => setTimeout(r, 400));
  }
  throw new Error("the test did not finish");
}

async function openSection(page, id) {
  await page.waitForSelector(`.rail-item[data-section=${id}]`, { timeout: 60000 });
  if (!(await page.locator(`#section-panel[data-section=${id}]:not([hidden])`).count())) await page.locator(`.rail-item[data-section=${id}]`).click();
}

async function openCard(page, e) {
  await page.goto(url, { waitUntil: "domcontentloaded" });
  await openSection(page, "test");
  await page.locator("[data-host=cj] .cj-view", { hasText: /^Log/ }).click();
  await page.locator("[data-host=cj] .cj-log-table tr", { hasText: e.statement }).locator("button.link", { hasText: "Open" }).click();
  await page.waitForFunction((id) => new RegExp(`Test #${id}\\b`).test(document.querySelector("#cj-title")?.textContent ?? ""), String(e.id), { timeout: 30000 });
}

/** Open "All checks" and ask the diagnostics check; true once its tables are there. */
async function askDiagnostics(page) {
  const all = page.locator("[data-host=cj] .plate-all");
  if ((await all.getAttribute("open")) === null) await all.locator("summary").click();
  const diag = page.locator("[data-host=cj] [data-check=diagnostics]");
  await diag.getByRole("button", { name: "VIF, heteroskedasticity, normality and RESET" }).click();
  return diag.locator("table.cj-table", { hasText: "Breusch–Pagan" }).waitFor({ timeout: 60000 }).then(() => true, () => false);
}

(async () => {
  const browser = await launch();
  const ctx = "1400-light";
  try {
    const e = await runTest();
    ok(`test #${e.id} run after the commit`);
    const before = await api("GET", "/api/analyses");
    if (logLines().viewed.length) fail(ctx, "a check-viewed line before any check was opened");
    const context = await browser.newContext({ viewport: { width: 1400, height: 900 }, colorScheme: "light" });
    const page = await context.newPage();
    const errors = [];
    page.on("console", (m) => {
      if (m.type() === "error" && !m.text().includes(BASEMAP_HOST) && !(m.location()?.url ?? "").includes(BASEMAP_HOST)) errors.push(m.text());
    });
    page.on("pageerror", (x) => errors.push(`pageerror: ${x.message}`));

    await openCard(page, e);
    const all = page.locator("[data-host=cj] .plate-all");
    await all.locator("summary").click();
    const note = (await all.locator(".plate-all-note").innerText().catch(() => "")).replace(/\s+/g, " ");
    if (!/Opening a check writes one line to the analysis log/.test(note) || !/never a test/.test(note)) fail(ctx, `All checks' note: "${note}"`);
    else ok(`All checks says: "${note}"`);
    if (!(await askDiagnostics(page))) fail(ctx, "the diagnostics check did not answer");
    else ok("the diagnostics check answered");
    await page.waitForTimeout(300);
    let { viewed } = logLines();
    const v = viewed[0];
    if (viewed.length !== 1) fail(ctx, `${viewed.length} check-viewed lines after one opening`);
    else if (v.check !== "diagnostics" || String(v.of) !== String(e.id) || !/^[0-9a-f]{64}$/.test(v.sha256 ?? "")) fail(ctx, `the line: ${JSON.stringify(v)}`);
    else ok(`one check-viewed line: ${v.check} of #${v.of}, SHA-256 ${v.sha256.slice(0, 12)}…`);
    const keys = v ? Object.keys(v).sort().join(",") : "";
    if (keys !== "by,check,event,hash,of,params,prev,sha256,ts,type") fail(ctx, `the line holds ${keys}`);
    else ok("the line holds no statistic: the check, the test, its parameters and the result's SHA-256");
    const after = await api("GET", "/api/analyses");
    const same = ["m", "runs", "hidden", "n"].every((k) => after[k] === before[k])
      && JSON.stringify(after.entries.map((x) => x.bh)) === JSON.stringify(before.entries.map((x) => x.bh));
    if (!same) fail(ctx, `the log's tests or BH family changed: m ${before.m} -> ${after.m}, n ${before.n} -> ${after.n}`);
    else ok(`the tests and the BH family are as they were (${after.n} test(s), m = ${after.m})`);

    // the same result again, in the same server session: no second line
    await openCard(page, e);
    if (!(await askDiagnostics(page))) fail(ctx, "the diagnostics check did not answer the second time");
    await page.waitForTimeout(300);
    ({ viewed } = logLines());
    if (viewed.length !== 1) fail(ctx, `${viewed.length} check-viewed lines after the same result was opened again`);
    else ok("the same result opened again: still one line");
    await page.screenshot({ path: path.join(outDir, "check-viewed-card.png") });

    // Review: the checks opened, apart from the tests
    await page.locator("[data-host=cj] .cj-view", { hasText: /^Log/ }).click();
    const box = page.locator("[data-host=cj] .cj-review");
    await box.locator("summary").click();
    await box.locator("#cj-review-ref").fill("HEAD");
    await box.locator(".cj-review-show").click();
    await box.locator(".cj-review-out").waitFor({ timeout: 30000 });
    const text = await box.locator(".cj-review-out").innerText();
    const head = await box.locator(".cj-review-out table", { hasText: "checks opened" }).locator("th").allInnerTexts().catch(() => []);
    const row = await box.locator(".cj-review-out table", { hasText: "checks opened" }).locator("tbody tr", { hasText: e.by }).locator("td").allInnerTexts().catch(() => []);
    const col = (name) => row[head.findIndex((h) => h.trim() === name)];
    if (!head.length) fail(ctx, `no By person table with "checks opened": ${text.slice(0, 400)}`);
    else if (col("new tests") !== "1" || col("checks opened") !== "1") fail(ctx, `By person: ${JSON.stringify(head)} ${JSON.stringify(row)}`);
    else ok(`Review, By person: ${e.by} 1 new test, 1 check opened`);
    if (!text.includes(`opened check diagnostics of #${e.id}`)) fail(ctx, "the sheet does not list the check opened");
    else ok(`the sheet lists "opened check diagnostics of #${e.id}"`);
    await box.locator(".cj-review-out").scrollIntoViewIfNeeded();
    await page.screenshot({ path: path.join(outDir, "check-viewed-review.png") });
    const s = await page.evaluate(() => ({ sw: document.scrollingElement.scrollWidth, cw: document.scrollingElement.clientWidth }));
    if (s.sw > s.cw) fail(ctx, `the page scrolls sideways (${s.sw} > ${s.cw})`);
    if (errors.length) fail(ctx, `console errors: ${errors.join(" | ")}`);
    else ok("no console errors");
    await context.close();
  } catch (x) {
    fail("run", x.stack ?? String(x));
  } finally {
    await browser.close();
  }
  console.log(failures.length ? `\n${failures.length} failed:\n${failures.join("\n")}` : `\nall passed; screenshots in ${outDir}`);
  process.exit(failures.length ? 1 : 0);
})();
