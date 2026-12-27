// Browser check of the co-author review sheet in the Log view (web/src/Log.tsx, ReviewSince) against a running
// Anora server serving a THROWAWAY COPY of a project that is a git repository with one commit and the two made-up datasets
// imported (test_value, test_outcome at districts). VERIFY_FIXTURE names its fixture (web/scripts/fixture.cjs; by default
// a copy of Pakistan (OCHA), fixtures/pak-ocha.json); `node web/scripts/fixture.cjs <server url>` imports its datasets. Not part of the build.
//
//   NODE_PATH=tools/goldens/node_modules node web/scripts/verify_review.cjs <server url> <screenshot folder>
//
// A test is run through the API; then, at 1400x900 light and 390x844 dark: Test on the rail, Log, "What co-authors added
// since a commit" (on the phone, a reader since decision 12: Review on its bar, which opens it), HEAD, Show: the sheet
// lists that test and says it joined the BH family (PLAN_1_0 REVIEW-AFTER-PULL). A bad ref shows the server's message. On the phone, the sheet closed by hand stays closed when the
// log comes back by the sheet's own tab. No console error, no sideways scroll.
const launch = require("./launch.cjs");
const token = require("./token.cjs");
const fs = require("fs");
const path = require("path");

/** Open a section from the rail unless it is open already (an address with view= opens it on load, and a click
 * on the open section's item would close it). */
async function openSection(page, act, id) {
  await page.waitForSelector(`.rail-item[data-section=${id}]`, { timeout: 60000 });
  if (!(await page.locator(`#section-panel[data-section=${id}]:not([hidden])`).count())) await act(page.locator(`.rail-item[data-section=${id}]`));
}

const [url, outDir] = process.argv.slice(2);
if (!url || !outDir) {
  console.error("usage: node verify_review.cjs <server url> <screenshot folder>");
  process.exit(2);
}
fs.mkdirSync(outDir, { recursive: true });
// The project's names come from VERIFY_FIXTURE (fixture.cjs; Pakistan's by default).
const FX = require("./fixture.cjs");
const BASEMAP_HOST = "tiles.openfreemap.org";
const failures = [];
const fail = (ctx, msg) => { failures.push(`${ctx}: ${msg}`); console.log(`  FAIL ${msg}`); };
const ok = (msg) => console.log(`  ok   ${msg}`);

async function must(method, p, body) {
  const r = await fetch(new URL(p, url), {
    method, body: body === undefined ? undefined : JSON.stringify(body),
    headers: { "X-Anora": await token(url), ...(body === undefined ? {} : { "Content-Type": "application/json" }) },
  });
  const text = await r.text();
  if (r.status >= 400) throw new Error(`${method} ${p}: ${r.status} ${text}`);
  return JSON.parse(text);
}

async function runTest() {
  const spec = {
    statement: "Review check", unit: FX.unit, y: { key: "test_outcome", tf: "none" },
    x: [{ key: "test_value", tf: "none", sign: "+" }], c: [], model: "ols", se: "classical", fe: null, exposure: null,
    weights: "contig", k: 6, perms: 199, mperms: 199, seed: 3, places: null, composite: null,
  };
  const { job } = await must("POST", "/api/conjectures", spec);
  for (;;) {
    const j = await must("GET", `/api/jobs/${job}`);
    if (j.state === "failed") throw new Error(j.error);
    if (j.state === "done") return String(j.result.id);
    await new Promise((r) => setTimeout(r, 500));
  }
}

async function look(browser, size, theme, id) {
  const ctx = `${size.width}-${theme}`;
  console.log(`\n${ctx}`);
  const phone = size.width < 600;
  const context = await browser.newContext({ viewport: size, colorScheme: theme, ...(phone ? { hasTouch: true, isMobile: true } : {}) });
  const page = await context.newPage();
  const errors = [];
  page.on("console", (m) => {
    if (m.type() === "error" && !m.text().includes(BASEMAP_HOST) && !(m.location()?.url ?? "").includes(BASEMAP_HOST)) errors.push(m.text());
  });
  page.on("pageerror", (e) => errors.push(`pageerror: ${e.message}`));
  await page.goto(url, { waitUntil: "domcontentloaded" });
  if (phone) await page.locator(".rail-item[data-section=review]").click();
  else {
    await openSection(page, (l) => l.click(), "test");
    await page.locator("[data-host=cj] .cj-view", { hasText: /^Log/ }).click();
  }
  const box = page.locator("[data-host=cj] .cj-review");
  if (!phone) await box.locator("summary").click();
  await box.locator("#cj-review-ref").fill("--output=x");
  await box.locator(".cj-review-show").click();
  await box.locator(".failure, [role=alert]", { hasText: /not a commit name/ }).first().waitFor({ timeout: 15000 })
    .then(() => ok("a bad ref shows the server's message"), () => fail(ctx, "no message for a bad ref"));
  errors.splice(0, errors.length, ...errors.filter((t) => !t.includes("422")));    // the refusal asked for
  await box.locator("#cj-review-ref").fill("HEAD");
  await box.locator(".cj-review-show").click();
  await box.locator(".cj-review-out").waitFor({ timeout: 30000 });
  const text = await box.locator(".cj-review-out").innerText();
  if (!text.includes(`test #${id}`) || !text.includes("Review since git HEAD")) fail(ctx, `sheet: ${text.slice(0, 300)}`);
  else ok(`the sheet lists test #${id}`);
  if (!/1 test by \S+ joined the family/.test(text)) fail(ctx, "the sheet does not say whose test joined the BH family");
  else ok("the sheet says whose test joined the BH family");
  const s = await page.evaluate(() => ({ sw: document.scrollingElement.scrollWidth, cw: document.scrollingElement.clientWidth }));
  if (s.sw > s.cw) fail(ctx, `the page scrolls sideways (${s.sw} > ${s.cw})`);
  await box.locator(".cj-review-out").scrollIntoViewIfNeeded();
  const f = path.join(outDir, `review-${ctx}.png`);
  await page.screenshot({ path: f });
  console.log(`  shot ${f}`);
  // Review opens the sheet once: closed by hand, it stays closed when the reader opens the test and comes back to the
  // log by the sheet's own tab (the log remounts, and the request that opened it is still the sheet's).
  if (phone) {
    await box.locator("summary").click();
    await page.locator("[data-host=cj] .cj-log-table button", { hasText: /^Open/ }).first().click();
    await page.locator("[data-host=cj] .cj-view", { hasText: /^Log/ }).click();
    await page.locator("[data-host=cj] .cj-review").waitFor({ timeout: 15000 });
    await page.waitForTimeout(500);
    if (await page.locator("[data-host=cj] .cj-review").evaluate((d) => d.open)) fail(ctx, "the review sheet, closed by hand, opened again on coming back to the log");
    else ok("the review sheet, closed by hand, stays closed on coming back to the log");
  }
  if (errors.length) fail(ctx, `console errors: ${errors.join(" | ")}`);
  else ok("no console errors");
  await context.close();
}

(async () => {
  const browser = await launch();
  try {
    const id = await runTest();
    ok(`test #${id} run after the commit`);
    await look(browser, { width: 1400, height: 900 }, "light", id);
    await look(browser, { width: 390, height: 844 }, "dark", id);
  } catch (e) {
    fail("run", e.stack ?? String(e));
  } finally {
    await browser.close();
  }
  console.log(failures.length ? `\n${failures.length} failed:\n${failures.join("\n")}` : `\nall passed; screenshots in ${outDir}`);
  process.exit(failures.length ? 1 : 0);
})();
