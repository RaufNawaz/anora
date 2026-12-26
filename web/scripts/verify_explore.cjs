// Browser check of the exploration view (web/src/Explore.tsx) against a running Anora server serving a
// THROWAWAY COPY of a project that has the two made-up datasets imported (test_value, test_outcome at districts) and no
// plan yet. VERIFY_FIXTURE names its fixture (web/scripts/fixture.cjs; by default a copy of Pakistan (OCHA),
// fixtures/pak-ocha.json); `node web/scripts/fixture.cjs <server url>` imports the fixture's datasets into a copy. Not part of the build.
//
//   NODE_PATH=tools/goldens/node_modules node web/scripts/verify_explore.cjs <server url> <screenshot folder>
//
// At 1400x900, light: opens Explore from the rail; districts, test_value: a histogram with bars, a hover
// tip, the stats table; against test_outcome: a scatter with a dot per district, r and rho, a hover tip and the
// CSV link; Compare the two on the map draws the compare-two map at districts. Then a plan is saved through the API
// and its blinding turned on in the Plan view: the compare legend says test_outcome is blinded and draws nothing;
// after a reload test_outcome is disabled in the lists.
// Then at 390x844 (touch), dark: the scatter of test_value against literacy_0 renders. No console error, no
// sideways scroll.
// Before those, the Explore charts of 2-3 December (F7), at 1400x900, light: the map classes (test_value drawn from
// Explore, its legend cut as standard deviations, a box map and percentiles: each class's words, and every unit of
// the level in a class or in No data); the clusters' profile (Group alike units on test_value and the fixture's
// explore_x2: one dot per cluster and variable, the clusters drawn on the map); and the smoothed rates (a made-up
// count and population at the outcome's units, written beside the screenshots and imported as explore_rates:
// the ten highest raw rates over as many units as the server smooths, the EB rate drawn on the map).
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
  await must("PUT", "/api/plan", { title: "Blinded check", blind: false, tests: [{ statement: "Blinded", spec }] });
  // Blinding turned on and saved in the Plan view: the compare map, its columns already read, says test_outcome is
  // blinded and draws neither column (before, its legend said "Reading the values…" until a reload).
  await page.locator(".rail-item[data-section=plan]").click();
  const plan = page.locator("[data-host=cj] .plan");
  await plan.locator("label.choice", { hasText: "Withhold" }).locator("input").check({ timeout: 30000 });
  await plan.locator(".plan-save").click();
  await page.waitForFunction(() => /test_outcome is a planned outcome, blinded/.test(document.querySelector(".legend-multi")?.textContent ?? ""),
    null, { timeout: 15000 })
    .then(() => ok("the compare map says test_outcome is blinded, without a reload"),
      async () => fail(ctx, `the compare legend after the plan blinds: ${(await page.locator(".legend-multi").innerText().catch(() => "?")).replace(/\s+/g, " ")}`));
  if (await page.locator(".biv-grid").count()) fail(ctx, "the compare map still draws the blinded column");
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

/** The made-up count and population at the outcome's units, as a CSV in the screenshot folder; imported once. */
async function importRates() {
  const have = await must("GET", "/api/datasets");
  if (have.some((x) => x.key === "explore_rates" && x.layer)) return;
  const keys = fs.readFileSync(FX.outcome.file, "utf8").trim().split(/\r?\n/).slice(1).map((l) => l.split(",")[0]);
  const csv = [`${FX.key_column},explore_events,explore_population`,
    ...keys.map((k, i) => `${k},${(i * 7) % 13 + 1},${1000 + ((i * 997) % 5000)}`)].join("\n") + "\n";
  const file = path.join(outDir, "explore_rates.csv");
  fs.writeFileSync(file, csv);
  const pre = await fetch(new URL(`/api/datasets?filename=explore_rates.csv`, url), { method: "POST", body: csv, headers: { "X-Anora": "1" } })
    .then((r) => r.json());
  await must("POST", "/api/datasets/explore_rates/match", { sha256: pre.sha256, filename: pre.filename, level: FX.level, key_column: FX.key_column,
    by: "name", columns: [{ name: "explore_events", count: true }, { name: "explore_population", population: true }] });
  const t = await must("POST", "/api/datasets/explore_rates/import");
  if (!t.layer || t.failed) throw new Error(`explore_rates not imported: ${JSON.stringify(t.checks)}`);
}

async function charts(browser) {
  const ctx = "charts";
  console.log(`\n${ctx}`);
  if ((await must("GET", "/api/plan")).state.exists) throw new Error("this project already has a plan: give the check a fresh copy");
  await importRates();
  const units = (await must("GET", `/api/levels/${FX.level}/units`)).length;
  const { context, page, errors } = await openExplore(browser, { width: 1400, height: 900 }, "light");
  const ex = page.locator("[data-host=cj] .ex");

  // The map classes: test_value drawn from Explore, the legend's cut changed three times.
  await pick(page, "test_value", "");
  await ex.locator(".ex-plot svg path.ex-bar").first().waitFor({ timeout: 30000 });
  await ex.locator(".ex-map").click();
  const cut = page.locator("section.legend:not(.legend-kinds) select[aria-label='How the classes are cut']");
  await cut.waitFor({ timeout: 30000 });
  for (const [m, words] of [["sd", "Within 1 sd of the mean"], ["box", "Lowest quarter"], ["percentile", "10% to 50%"]]) {
    await cut.selectOption(m);
    await page.waitForFunction((w) => document.querySelector("section.legend:not(.legend-kinds) .legend-rows")?.textContent.includes(w), words, { timeout: 15000 })
      .catch(() => {});
    const rows = await page.locator("section.legend:not(.legend-kinds) .legend-rows li").evaluateAll((ls) => ls.map((l) => ({
      text: l.querySelector(".legend-bounds")?.textContent ?? "", n: Number((l.querySelector(".legend-n")?.textContent ?? "").replace(/,/g, "")) })));
    const total = rows.reduce((a, r) => a + r.n, 0);
    if (!rows.some((r) => r.text.includes(words))) fail(ctx, `${m}: no "${words}" class in ${JSON.stringify(rows.map((r) => r.text))}`);
    else if (total !== units) fail(ctx, `${m}: the classes and No data hold ${total} units; the level has ${units}`);
    else ok(`map classes, ${m}: ${rows.length} rows (${rows.map((r) => `${r.text} ${r.n}`).join("; ")})`);
  }
  await page.screenshot({ path: path.join(outDir, `explore-${ctx}-classes.png`) });

  // The clusters' profile: Group alike units on two variables.
  const corr = page.locator("[data-host=cj] section[aria-labelledby=ex-corr-title]");
  await corr.scrollIntoViewIfNeeded();
  const boxes = corr.locator(".ex-corr-pick label.choice");
  for (let i = 0; i < await boxes.count(); i++) {
    const b = boxes.nth(i);
    const label = (await b.innerText()).trim();
    const on = label === "test_value" || label === FX.explore_x2 || label.startsWith(`${FX.explore_x2} `);
    if ((await b.locator("input").isChecked()) !== on) await b.locator("input").click();
  }
  await corr.locator("button", { hasText: "Group alike units" }).click();
  const dots = corr.locator(".ex-prof-dot");
  await dots.first().waitFor({ timeout: 60000 }).catch(() => {});
  const k = await corr.locator("#ex-ward-k").inputValue().then(Number).catch(() => NaN);
  const vars = await corr.locator(".ex-plot .plot-tick").count();
  const nd = await dots.count();
  if (!(k >= 2) || vars !== 2 || nd !== k * 2) fail(ctx, `clusters' profile: ${nd} dots for ${k} clusters and ${vars} variables`);
  else ok(`clusters' profile: ${k} clusters, ${vars} variables, ${nd} dots`);
  await corr.locator("button", { hasText: "Show them on the map" }).click();
  await page.locator("section.legend-kinds").waitFor({ timeout: 30000 })
    .then(async () => ok(`the clusters on the map: "${await page.locator("section.legend-kinds h2").innerText()}"`), () => fail(ctx, "no key after Show them on the map"));
  await corr.screenshot({ path: path.join(outDir, `explore-${ctx}-profile.png`) });

  // The smoothed rates: the made-up count per the made-up population.
  await pick(page, "explore_events", "");
  const rt = page.locator("[data-host=cj] section[aria-labelledby=ex-rt-title]");
  await rt.waitFor({ timeout: 30000 });
  await rt.locator("#ex-rt-per").selectOption("explore_population");
  await rt.locator("button", { hasText: "Smooth the rate" }).click();
  await rt.locator(".cj-table tbody tr").first().waitFor({ timeout: 60000 }).catch(() => {});
  const want = await must("GET", `/api/explore/rates?unit=${FX.unit}&x=explore_events&per=explore_population`);
  const trs = await rt.locator(".cj-table tbody tr").count();
  const cap = (await rt.locator(".cj-table caption").innerText().catch(() => "")).replace(/\s+/g, " ");
  if (trs !== Math.min(10, want.n) || !cap.includes(`over ${want.n} `)) fail(ctx, `rates: ${trs} rows; the server smooths ${want.n} units; caption "${cap.slice(0, 160)}"`);
  else ok(`rates: the ${trs} highest raw rates over ${want.n} units`);
  await rt.locator("button", { hasText: "Map the EB rate" }).click();
  await page.waitForFunction(() => /EB rate/.test(document.querySelector("section.legend-kinds h2")?.textContent ?? ""), null, { timeout: 30000 })
    .then(async () => ok(`the EB rate on the map: "${await page.locator("section.legend-kinds h2").innerText()}"`), () => fail(ctx, "the EB rate is not on the map"));
  await rt.screenshot({ path: path.join(outDir, `explore-${ctx}-rates.png`) });
  await sideways(page, ctx);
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
    await charts(browser).catch((e) => fail("charts", e.stack ?? String(e)));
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
