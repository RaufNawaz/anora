// Browser check of the exploration view (web/src/Explore.tsx) against a running Anora server serving a
// THROWAWAY COPY of a project that has the two made-up datasets imported (test_value, test_outcome at districts) and no
// plan yet. VERIFY_FIXTURE names its fixture (web/scripts/fixture.cjs; by default a copy of Pakistan (OCHA),
// fixtures/pak-ocha.json); `node web/scripts/fixture.cjs <server url>` imports the fixture's datasets into a copy. Not part of the build.
//
//   NODE_PATH=tools/goldens/node_modules node web/scripts/verify_explore.cjs <server url> <screenshot folder>
//
// At 1400x900, light: opens Explore from the rail; districts, test_value: a histogram with bars, a hover
// tip, the stats table; against test_outcome: a scatter with a dot per district, r and rho, a hover tip and the
// CSV link; Compare the two on the map draws the compare-two map at districts. Then a blinded plan is saved through the API: after a reload test_outcome is disabled in the lists.
// Then at 390x844 (touch), dark: the scatter of test_value against literacy_0 renders. No console error, no
// sideways scroll.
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
  console.error("usage: node verify_explore.cjs <server url> <screenshot folder>");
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
    headers: { "X-Anora": "1", ...(body === undefined ? {} : { "Content-Type": "application/json" }) },
  });
  const text = await r.text();
  if (r.status >= 400) throw new Error(`${method} ${p}: ${r.status} ${text}`);
  return JSON.parse(text);
}

async function openExplore(browser, size, theme) {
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
    await openSection(page, act, "explore");
    await page.waitForSelector("[data-host=cj] .ex", { timeout: 30000 });
  };
  await page.goto(url, { waitUntil: "domcontentloaded" });
  await go();
  return { context, page, errors, act, go };
}

async function sideways(page, ctx) {
  const s = await page.evaluate(() => {
    const b = document.querySelector("[data-host=cj] .sheet-body") ?? document.scrollingElement;
    return { sw: document.scrollingElement.scrollWidth, cw: document.scrollingElement.clientWidth, bsw: b.scrollWidth, bcw: b.clientWidth };
  });
  if (s.sw > s.cw || s.bsw > s.bcw) fail(ctx, `something scrolls sideways (${JSON.stringify(s)})`);
}

async function shot(page, name) {
  const f = path.join(outDir, `explore-${name}.png`);
  await page.locator("[data-host=cj] .ex-result").scrollIntoViewIfNeeded();
  await page.screenshot({ path: f });
  console.log(`  shot ${f}`);
}

async function pick(page, x, y) {
  const ex = page.locator("[data-host=cj] .ex");
  await ex.locator("#ex-unit").selectOption(FX.unit);
  await ex.locator("#ex-x").selectOption(x);
  await ex.locator("#ex-y").selectOption(y);
}

async function hoverTip(page, sel, ctx, what) {
  const box = await page.locator(sel).first().boundingBox();
  await page.mouse.move(box.x + box.width / 2, box.y + box.height / 2);
  const tip = page.locator("[data-host=cj] .ex-tip");
  if (!(await tip.count())) return fail(ctx, `no tip over ${what}`);
  ok(`tip over ${what}: ${(await tip.innerText()).replace(/\n/g, " / ")}`);
}

async function flow(browser) {
  const ctx = "desktop-light";
  console.log(`\n${ctx}`);
  if ((await must("GET", "/api/plan")).state.exists) throw new Error("this project already has a plan: give the check a fresh copy");
  const { context, page, errors, go } = await openExplore(browser, { width: 1400, height: 900 }, "light");
  const ex = page.locator("[data-host=cj] .ex");
  await pick(page, "test_value", "");
  await ex.locator(".ex-plot svg path.ex-bar").first().waitFor({ timeout: 30000 });
  ok(`histogram: ${await ex.locator(".ex-bar").count()} bars`);
  await hoverTip(page, "[data-host=cj] .ex-bar", ctx, "a bar");
  const stats = await ex.locator(".ex-stats").innerText();
  if (!/median/.test(stats) || !/units with a value/.test(stats)) fail(ctx, `stats table: ${stats.slice(0, 200)}`);
  else ok("stats table");
  await shot(page, `${ctx}-histogram`);
  await ex.locator("#ex-y").selectOption("test_outcome");
  await ex.locator(".ex-dots circle").first().waitFor({ timeout: 30000 });
  const want = (await must("GET", `/api/explore?unit=${FX.unit}&x=test_value&y=test_outcome`)).n_pairs;
  const dots = await ex.locator(".ex-dots circle").count();
  if (dots !== want) fail(ctx, `${dots} dots, the server has ${want} pairs`);
  else ok(`scatter: ${dots} dots, one per pair`);
  const sum = await ex.locator(".ex-summary").innerText();
  if (!/Pearson’s r = .*Spearman’s ρ = /.test(sum)) fail(ctx, `summary: ${sum}`);
  else ok(sum);
  await hoverTip(page, "[data-host=cj] .ex-dots circle", ctx, "a dot");
  if (!(await ex.locator(".ex-csv").count())) fail(ctx, "no CSV link");
  else ok("CSV link");
  await sideways(page, ctx);
  await shot(page, `${ctx}-scatter`);
  await ex.locator(".ex-map").click();
  await page.locator(".biv-grid").first().waitFor({ timeout: 30000 })
    .then(() => ok("compare-two map drawn"), () => fail(ctx, "no compare-two legend after Compare the two on the map"));
  const lv = await page.locator('.level-btn[aria-pressed="true"]').innerText();
  if (!/District/.test(lv)) fail(ctx, `the map is at ${lv}, not districts`);
  else ok("the map switched to districts");
  await page.screenshot({ path: path.join(outDir, `explore-${ctx}-map.png`) });

  const v = await must("GET", "/api/variables");
  const spec = {
    statement: "Blinded", unit: FX.unit, y: { key: "test_outcome", tf: "none" }, x: [{ key: "test_value", tf: "none", sign: "+" }],
    c: [], model: "ols", se: "hc1", fe: null, exposure: null, weights: "contig", k: 6, perms: 199, mperms: 199, seed: 1,
    places: null, composite: null,
  };
  if (!v.variables.some((z) => z.key === "test_outcome")) throw new Error("no test_outcome in this project");
  await must("PUT", "/api/plan", { title: "Blinded check", blind: true, tests: [{ statement: "Blinded", spec }] });
  // A reload cuts the page's requests still in flight ("Failed to fetch"): report what came before, then start afresh.
  if (errors.length) fail(ctx, `console errors: ${errors.join(" | ")}`);
  await page.reload({ waitUntil: "domcontentloaded" });
  await go();
  errors.length = 0;
  await ex.locator("#ex-unit").selectOption(FX.unit);
  const opt = ex.locator('#ex-y option[value="test_outcome"]');
  await opt.waitFor({ state: "attached", timeout: 30000 });
  await page.waitForFunction(() => document.querySelector('#ex-y option[value="test_outcome"]')?.disabled === true, null, { timeout: 15000 })
    .then(() => ok("test_outcome disabled while blinded"), () => fail(ctx, "test_outcome is not disabled while blinded"));
  if (errors.length) fail(ctx, `console errors: ${errors.join(" | ")}`);
  else ok("no console errors");
  await context.close();
}

async function look(browser, size, theme) {
  const ctx = `${size.width}-${theme}`;
  console.log(`\n${ctx}`);
  const { context, page, errors } = await openExplore(browser, size, theme);
  await pick(page, "test_value", FX.explore_x2);
  await page.locator("[data-host=cj] .ex-dots circle").first().waitFor({ timeout: 30000 });
  ok(`scatter: ${await page.locator("[data-host=cj] .ex-dots circle").count()} dots`);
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
