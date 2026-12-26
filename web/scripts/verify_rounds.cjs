// Browser check of the referee rounds view (web/src/Rounds.tsx) against a running Anora server serving a
// THROWAWAY COPY of a project (VERIFY_FIXTURE names its fixture, web/scripts/fixture.cjs; by default a copy of Pakistan
// (OCHA), fixtures/pak-ocha.json; `node web/scripts/fixture.cjs <server url>` imports its datasets) that has the two
// made-up datasets imported (verify_plan.cjs leaves
// one so) and no round yet. Not part of the build.
//
//   NODE_PATH=tools/goldens/node_modules node web/scripts/verify_rounds.cjs <server url> <screenshot folder>
//
// At 1400x900, light: opens Paper from the rail, then Referee rounds; opens "Referee 1"; records a request; a test is run through
// the API while the round is open; after a reload the request is answered with that test and a note; the log tags
// the test "round R1"; the response table previews with the request and the note; the round is closed. Then at
// 390x844 (touch), dark: the closed round renders. No console error, no sideways scroll.
const launch = require("./launch.cjs");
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
  console.error("usage: node verify_rounds.cjs <server url> <screenshot folder>");
  process.exit(2);
}
fs.mkdirSync(outDir, { recursive: true });
// The project's names come from VERIFY_FIXTURE (fixture.cjs; Pakistan's by default).
const FX = require("./fixture.cjs");
const LEVEL = FX.level;
const BASEMAP_HOST = "tiles.openfreemap.org";
const failures = [];

const fail = (ctx, msg) => { failures.push(`${ctx}: ${msg}`); console.log(`  FAIL ${msg}`); };
const ok = (msg) => console.log(`  ok   ${msg}`);

async function api(method, p, body, raw) {
  const r = await fetch(new URL(p, url), {
    method, body: raw ?? (body === undefined ? undefined : JSON.stringify(body)),
    headers: { "X-Anora": "1", ...(raw || body === undefined ? {} : { "Content-Type": "application/json" }) },
  });
  const text = await r.text();
  return { status: r.status, body: text.startsWith("{") || text.startsWith("[") ? JSON.parse(text) : text };
}
async function must(method, p, body, raw) {
  const r = await api(method, p, body, raw);
  if (r.status >= 400) throw new Error(`${method} ${p}: ${r.status} ${JSON.stringify(r.body)}`);
  return r.body;
}

async function openRounds(browser, size, theme) {
  const phone = size.width < 600;
  const context = await browser.newContext({ viewport: size, colorScheme: theme, ...(phone ? { hasTouch: true, isMobile: true } : {}) });
  const page = await context.newPage();
  const errors = [];
  page.on("console", (m) => {
    if (m.type() === "error" && !m.text().includes(BASEMAP_HOST) && !(m.location()?.url ?? "").includes(BASEMAP_HOST)) errors.push(m.text());
  });
  page.on("pageerror", (e) => errors.push(`pageerror: ${e.message}`));
  const act = (l) => (phone ? l.tap() : l.click());
  const go = async () => {
    await openSection(page, act, "paper");
    await act(page.locator("[data-host=cj] .cj-views .cj-view", { hasText: /^Referee rounds$/ }));
    await page.waitForSelector("[data-host=cj] .rounds", { timeout: 30000 });
  };
  await page.goto(url, { waitUntil: "domcontentloaded" });
  await go();
  return { context, page, errors, act, go };
}

async function sideways(page, ctx) {
  const s = await page.evaluate(() => ({ sw: document.scrollingElement.scrollWidth, cw: document.scrollingElement.clientWidth }));
  if (s.sw > s.cw) fail(ctx, `the page scrolls sideways (${s.sw} > ${s.cw})`);
}

async function shot(page, name) {
  const f = path.join(outDir, `rounds-${name}.png`);
  await page.screenshot({ path: f });
  console.log(`  shot ${f}`);
}

async function runTest() {
  const v = await must("GET", "/api/variables");
  const unit = v.units.find((u) => u.level === LEVEL).key;
  const spec = {
    statement: "Test outcomes and test values, classical errors", unit, y: { key: "test_outcome", tf: "none" },
    x: [{ key: "test_value", tf: "none", sign: "+" }], c: [], model: "ols", se: "classical", fe: null, exposure: null,
    weights: "contig", k: 6, perms: 199, mperms: 199, seed: 11, places: null, composite: null,
  };
  const { job } = await must("POST", "/api/conjectures", spec);
  for (;;) {
    const j = await must("GET", `/api/jobs/${job}`);
    if (j.state === "failed") throw new Error(j.error);
    if (j.state === "done") return String(j.result.id);
    await new Promise((r) => setTimeout(r, 500));
  }
}

async function flow(browser) {
  const ctx = "desktop-light";
  console.log(`\n${ctx}`);
  if ((await must("GET", "/api/rounds")).rounds.length) throw new Error("this project already has rounds: give the check a fresh copy");
  const { context, page, errors, act, go } = await openRounds(browser, { width: 1400, height: 900 }, "light");
  const panel = page.locator("[data-host=cj] .rounds");
  await panel.locator("#round-title").fill("Referee 1");
  await act(panel.locator(".round-open"));
  await panel.locator("#round-open", { hasText: "R1: Referee 1" }).waitFor({ timeout: 30000 });
  ok("round R1 opened");
  await panel.locator("#round-request").fill("Use classical standard errors");
  await act(panel.locator(".round-add"));
  await panel.locator(".round-request", { hasText: "R1.1" }).waitFor({ timeout: 30000 });
  ok("request R1.1 recorded");
  const id = await runTest();
  ok(`test #${id} run while the round is open`);
  await page.reload({ waitUntil: "domcontentloaded" });
  await go();
  await act(panel.locator(".round-request", { hasText: "R1.1" }).locator(".round-answer"));
  await panel.locator(`.round-pick input[value="${id}"]`).check();
  await panel.locator(".round-pick textarea").fill("Smaller errors; the sign holds.");
  await act(panel.locator(".round-save"));
  await panel.locator(".round-request", { hasText: `Answered by #${id}` }).first().waitFor({ timeout: 30000 });
  ok(`R1.1 answered by #${id}`);
  await act(panel.locator(".rounds-preview"));
  await panel.locator(".paper-out .md").waitFor({ timeout: 30000 });
  const rep = await panel.locator(".paper-out .md").innerText();
  if (!rep.includes("Use classical standard errors") || !rep.includes("Smaller errors")) fail(ctx, `report: ${rep.slice(0, 300)}`);
  else ok("response table previewed with the request and the note");
  await act(panel.locator(".round-close"));
  await panel.locator("#round-new").waitFor({ timeout: 30000 });
  ok("round closed");
  await openSection(page, act, "test");
  await act(page.locator("[data-host=cj] .cj-views .cj-view", { hasText: /^Log/ }));
  await page.locator("[data-host=cj] .cj-round").first().waitFor({ timeout: 30000 });
  const tags = await page.locator("[data-host=cj] .cj-round").allInnerTexts();
  if (!tags.includes("round R1")) fail(ctx, `log round tags: ${JSON.stringify(tags)}`);
  else ok("the log tags the test round R1");
  await openSection(page, act, "paper");
  await sideways(page, ctx);
  await shot(page, ctx);
  if (errors.length) fail(ctx, `console errors: ${errors.join(" | ")}`);
  else ok("no console errors");
  await context.close();
}

async function look(browser, size, theme) {
  const ctx = `${size.width}-${theme}`;
  console.log(`\n${ctx}`);
  const { context, page, errors } = await openRounds(browser, size, theme);
  if (!(await page.locator("[data-host=cj] .round", { hasText: "R1: Referee 1" }).count())) fail(ctx, "the closed round is not shown");
  else ok("closed round shown");
  await sideways(page, ctx);
  await shot(page, ctx);
  if (errors.length) fail(ctx, `console errors: ${errors.join(" | ")}`);
  else ok("no console errors");
  await context.close();
}

(async () => {
  const browser = await launch();
  try {
    await flow(browser);
    await look(browser, { width: 390, height: 844 }, "dark");
  } catch (e) {
    fail("run", e.stack ?? String(e));
  } finally {
    await browser.close();
  }
  console.log(failures.length ? `\n${failures.length} failed:\n${failures.join("\n")}` : `\nall passed; screenshots in ${outDir}`);
  process.exit(failures.length ? 1 : 0);
})();
