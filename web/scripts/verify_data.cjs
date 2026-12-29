// Browser check of adding a dataset and drawing it, against a running Anora server serving a
// THROWAWAY COPY of a project: it writes recipes, matches and layers into it. VERIFY_FIXTURE names the project's
// fixture (web/scripts/fixture.cjs; by default a copy of Pakistan (OCHA), fixtures/pak-ocha.json). Never point it at
// projects/pak-ocha itself. Not part of the build.
//
//   node web/scripts/verify_data.cjs <server url> <screenshot folder> [label]
//
// Playwright is not a dependency of web/: point NODE_PATH at a node_modules that has it, e.g.
//   NODE_PATH=tools/goldens/node_modules node web/scripts/verify_data.cjs http://127.0.0.1:8791/ /tmp/shots
// The browser uses the real GPU (tools/perf/gpu_args.cjs), as verify.cjs does.
//
// At 1400x900, light and dark, each under its own dataset name:
// opens the data sheet from the rail (Data, then its Add data tab), uploads the fixture's values CSV (e.g. fixtures/pak_districts_test_values.csv:
// district names, made-up test values: one name misspelt, one that matches nothing), matches it by
// name at the district level, finds the misspelling under "To confirm" and the other under
// "Unmatched" with Import disabled, confirms the misspelling's first suggestion with Enter on its
// row and leaves the other out with x (Delete on the phone), downloads the unmatched keys as CSV,
// imports, reads every check (none FAILs), draws the column, and checks the map's choropleth
// (its classes against quantiles computed here from /api/layers, the colours from the tokens, the
// no-data units hatched), the legend's text, a unit's value, source and caveat on its card; then
// reloads and finds the layer still drawn; on the desktop, switches the theme (the classes take the
// other theme's tokens) and loses and restores the WebGL context (the choropleth and its hatch come
// back). No console error, no sideways scroll.
// Then the one drop zone (docs/PLAN_1_0.md 0.2), once, at 1400x900 light, when the fixture names its files (`drops`
// in testland.json): a file of a kind Anora does not read, dropped on the map, opens Add data and is refused with the
// formats it reads; a file over the server's limit (its size stubbed in the page), dropped on the map, dropped in
// Data and chosen as old boundaries in Boundary years, is refused each time with the limit in MB and the command that
// adds it from disk (`anora data add`; `anora crosswalk add` for old boundaries), and no request reaches POST
// /api/datasets; the fixture's Excel workbook, dropped on the map, opens Add data on its preview (Excel, its
// sheets offered, another sheet read when chosen), is matched by name (every key exact) and imported; its GeoTIFF,
// dropped in Data, shows the raster's facts and is imported as a zonal mean, every check passing, and drawn on the
// map; its points CSV, as points with the DHS displacement, imports with its count recorded as modelled; its polygons
// (four squares over the study area and beyond, in GeoJSON) offer Boundary years for older boundaries and, as values on
// polygons, wait for a value column, then import a total split by area and a rate averaged by area, both modelled, every
// unit's rate within the squares' and the units' totals no more than theirs; its
// Windows-1252 CSV, separated by semicolons with decimal commas, is previewed with that reading named (read as UTF-8
// it is refused with the byte that does not fit), imported, and the reading recorded in the recipe. Then the codebook
// and dataset health (0.3): the check's other imports of test_value discarded, a test logged on the raster and the
// points, each card's health read (checks, modelled, keys, tests), the raster's codebook edited in its card (the form
// names the test it will make stale), recorded in the recipe and shown on the column's button, the test then named
// stale while the log keeps its entries and data id, and the edit undone through the API. Data opens on the Study home
// once a dataset exists (docs/VISION_1_0.md): the frame's source, licence, whether it may travel and checks, a health
// line per dataset, the log's count with a link that opens it, the tests run on data changed since (none, then the test
// the codebook edit made stale), the chain badge and the backup line, each as its route gives it, and at 720 px wide
// nothing in it scrolls sideways; the backup line (GET /api/backup, PLAN_1_0 0.4) is there and no longer on the list,
// with the manual's Backups page linked under it (manual/backups/, relative to the page; never docs/TROUBLESHOOTING.md).
// At 390x844 (a touch screen), light and dark, the phone is a reader (decision 12): a link to each of Data's tabs, the
// Study home's included, says it opens on a larger screen, the page not scrolling sideways (reader.cjs). Exits 1 on
// any failure.
const launch = require("./launch.cjs");
const { phoneReader } = require("./reader.cjs");
const fs = require("fs");
const path = require("path");

/** Open a section from the rail unless it is open already (an address with view= opens it on load, and a click
 * on the open section's item would close it). */
async function openSection(page, act, id) {
  await page.waitForSelector(`.rail-item[data-section=${id}]`, { timeout: 60000 });
  if (!(await page.locator(`#section-panel[data-section=${id}]:not([hidden])`).count())) await act(page.locator(`.rail-item[data-section=${id}]`));
}

const [url, outDir, label = "data"] = process.argv.slice(2);
if (!url || !outDir) {
  console.error("usage: node verify_data.cjs <server url> <screenshot folder> [label]");
  process.exit(2);
}
fs.mkdirSync(outDir, { recursive: true });

// The project's names come from VERIFY_FIXTURE (fixture.cjs; Pakistan's by default).
const FX = require("./fixture.cjs");
const FIXTURE = FX.values.file;
const MISSPELT = FX.misspelt;
const MEANT = FX.meant;
const NOWHERE = FX.unknown;
const NO_VALUE = FX.no_value;
const COLUMN = "test_value";
const LEVEL = FX.level;
const ROWS = FX.rows(FIXTURE);
const BASEMAP_HOST = "tiles.openfreemap.org";
const SIZES = [{ name: "desktop", width: 1400, height: 900 }, { name: "phone", width: 390, height: 844 }];
const THEMES = ["light", "dark"];
const CONTEXT_LIMIT_MS = Number(process.env.VERIFY_CONTEXT_LIMIT_MS) || 6 * 60 * 1000;
const failures = [];
let lastStep = "start";

function fail(ctx, msg) {
  failures.push(`${ctx}: ${msg}`);
  console.log(`  FAIL ${msg}`);
  lastStep = `FAIL ${msg}`.slice(0, 200);
}
function ok(msg) {
  console.log(`  ok   ${msg}`);
  lastStep = msg.slice(0, 200);
}
function within(promise, ms, what) {
  let timer;
  return Promise.race([
    promise,
    new Promise((_, reject) => { timer = setTimeout(() => reject(new Error(`timed out after ${ms / 1000} s: ${typeof what === "function" ? what() : what}`)), ms); }),
  ]).finally(() => clearTimeout(timer));
}

/** The pressed level drawn and the map still (the same test hooks verify.cjs waits on). */
async function idle(page, ctx) {
  // After a load, the stage and the hooks exist only once the frame's description has arrived.
  await page.waitForFunction(() => document.querySelector(".stage") && window.__anoraMapIdle, null, { timeout: 60000 })
    .catch(() => fail(ctx, "the map never appeared"));
  const loaded = await page.waitForFunction(() => !document.querySelector(".pill-loading") && !document.querySelector(".stage[data-waiting]"),
    null, { timeout: 120000 }).then(() => true, () => false);
  if (!loaded) return fail(ctx, "the pressed level still loading after 120 s");
  const drawn = await within(page.evaluate(() => Promise.race([
    window.__anoraMapIdle ? window.__anoraMapIdle() : Promise.resolve("no test hook"),
    new Promise((r) => setTimeout(() => r("not idle within 60 s"), 60000)),
  ])), 65000, "the page did not answer").catch((e) => e.message);
  if (drawn !== true) fail(ctx, `map not idle: ${drawn}`);
  await page.waitForTimeout(300);
}

/** The classes Data.tsx should draw: quantile lower bounds (a fifth of the sorted values each,
 * ties kept together), computed here independently from the layer's values. */
function expectedClasses(values) {
  const have = Object.entries(values).filter(([, v]) => typeof v === "number");
  const sorted = have.map(([, v]) => v).sort((a, b) => a - b);
  const breaks = [];
  for (let i = 0; i < 5; i++) {
    const b = sorted[Math.floor((i * sorted.length) / 5)];
    if (!breaks.length || b > breaks[breaks.length - 1]) breaks.push(b);
  }
  const counts = breaks.map((lo, k) => have.filter(([, v]) => v >= lo && (k === breaks.length - 1 || v < breaks[k + 1])).length);
  const fmt = (v) => new Intl.NumberFormat("en-US", { maximumFractionDigits: 3 }).format(v);
  const max = sorted[sorted.length - 1];
  const text = breaks.map((lo, k) => (k < breaks.length - 1 ? `${fmt(lo)} to under ${fmt(breaks[k + 1])}` : lo === max ? fmt(lo) : `${fmt(lo)} to ${fmt(max)}`));
  return { breaks, counts, text, noData: Object.keys(values).length - have.length };
}

async function shot(page, ctx, name) {
  const file = path.join(outDir, `${label}-${ctx}-${name}.png`);
  await page.screenshot({ path: file });
  console.log(`  shot ${file}`);
  return file;
}

/** Each profile imports the same column under its own key, so from the second on the tests list (asked for by the rail's
 * count) is refused: this check's own doing, and with the browser's two lines about that request left out. */
function realErrors(errors) {
  const own = (e) => /\/api\/analyses$|is in two layers|status of 400/.test(e);
  return errors.some((e) => e.includes("is in two layers")) ? errors.filter((e) => !own(e)) : errors;
}

async function runOne(browser, size, theme) {
  const ctx = `${size.name}-${theme}`;
  console.log(`\n${ctx}`);
  const phone = size.name === "phone";
  const key = `t_${size.name}_${theme}`;
  const context = await browser.newContext({
    viewport: { width: size.width, height: size.height }, colorScheme: theme, deviceScaleFactor: 1,
    ...(phone ? { hasTouch: true, isMobile: true } : {}),
    acceptDownloads: true,
  });
  const page = await context.newPage();
  const errors = [];
  page.on("console", (m) => {
    if (m.type() !== "error") return;
    const where = m.location()?.url ?? "";
    if (where.includes(BASEMAP_HOST) || m.text().includes(BASEMAP_HOST)) return;
    errors.push(m.text());
  });
  page.on("pageerror", (e) => errors.push(`pageerror: ${e.message}`));
  page.on("requestfailed", (r) => { if (!r.url().includes(BASEMAP_HOST)) errors.push(`request failed: ${r.url()} ${r.failure()?.errorText}`); });
  page.on("response", (r) => { if (r.status() >= 400 && !r.url().includes(BASEMAP_HOST)) errors.push(`HTTP ${r.status()} ${r.url()}`); });
  const act = (locator) => (phone ? locator.tap() : locator.click());

  try {
    await page.goto(url, { waitUntil: "domcontentloaded" });
    await idle(page, ctx);

    // --- the sheet, the upload, the preview ----------------------------------------------------
    await openSection(page, act, "data");
    await page.waitForSelector("[data-host=data] .data-sheet");
    const focused = await page.evaluate(() => document.activeElement?.id);
    if (focused !== "data-title") fail(ctx, `opening the data sheet left focus on #${focused}, not its title`);
    else ok("the data sheet opens from the rail with focus on its title");
    await act(page.locator("[data-host=data] .cj-view", { hasText: "Add data" }));
    await page.locator("[data-host=data] input[type=file]").setInputFiles(FIXTURE);
    await page.waitForSelector("#data-key", { timeout: 30000 });
    const facts = (await page.locator("[data-host=data] .data-form .facts").innerText()).replace(/\s+/g, " ");
    const head = await page.locator("[data-host=data] .preview thead").innerText();
    if (!new RegExp(`Rows ${ROWS}\\b`).test(facts) || !/Columns 2\b/.test(facts) || !head.includes(FX.key_column) || !/test_value/.test(head)) fail(ctx, `preview: "${facts}" / "${head}"`);
    else ok(`preview: ${facts}; columns ${head.replace(/\s+/g, ", ")}`);
    if (!(await page.locator("[data-host=data] button[type=submit]").isDisabled())) fail(ctx, "Match is enabled before the level, key column and code-or-name are chosen");
    await page.locator("#data-key").fill(key);
    await page.locator("#data-level").selectOption(String(LEVEL));
    await page.locator("#data-keycol").selectOption(FX.key_column);
    await act(page.locator("[data-host=data] input[name=data-by][value=name]"));
    await act(page.locator("[data-host=data] .choice", { hasText: COLUMN }).locator("input"));
    await act(page.locator("[data-host=data] button[type=submit]"));
    await page.waitForSelector("[data-host=data] .match", { timeout: 60000 });

    // --- the match screen ----------------------------------------------------------------------
    const groups = await page.evaluate(() => Object.fromEntries([...document.querySelectorAll("[data-host=data] .match-group")].map((g) => [
      g.querySelector("h3")?.firstChild?.textContent?.trim(),
      [...g.querySelectorAll(".match-row .match-key bdi:first-child")].map((b) => b.textContent),
    ])));
    const exactN = await page.locator("[data-host=data] details.match-group tbody tr").count();
    if (JSON.stringify(groups["To confirm"]) !== JSON.stringify([MISSPELT]) || JSON.stringify(groups.Unmatched) !== JSON.stringify([NOWHERE]) || exactN !== ROWS - 2) {
      fail(ctx, `match groups ${JSON.stringify(groups)}, ${exactN} exact; want ${MISSPELT} to confirm, ${NOWHERE} unmatched, ${ROWS - 2} exact`);
    } else ok(`match screen: ${exactN} exact, "${MISSPELT}" to confirm, "${NOWHERE}" unmatched`);
    const first = (await page.locator(`[data-host=data] .match-row[data-id^="${MISSPELT}"] .suggestion`).first().innerText()).replace(/\s+/g, " ");
    if (!first.includes(MEANT.name) || !first.includes(MEANT.parent) || !first.includes(MEANT.ratio)) fail(ctx, `first suggestion "${first}"`);
    else ok(`first suggestion "${first}" (name, parent, ratio)`);
    const importBtn = page.locator("[data-host=data] .match .btn-primary", { hasText: "Import" });
    if (!(await importBtn.isDisabled())) fail(ctx, "Import is enabled with two keys undecided");
    else ok("Import disabled while keys are undecided");
    if (await page.locator("[data-host=data]").getByText(/accept all|confirm all/i).count()) fail(ctx, "a bulk accept is offered");
    await shot(page, ctx, "match");

    // --- one row at a time, by keyboard --------------------------------------------------------
    await page.locator(`[data-host=data] .match-row[data-id^="${MISSPELT}"]`).focus();
    await page.keyboard.press("Enter");
    await page.waitForFunction((k) => /Confirmed/.test(document.querySelector(`[data-host=data] .match-row[data-id^="${k}"] .match-state`)?.textContent ?? ""), MISSPELT, { timeout: 30000 });
    const state1 = (await page.locator(`[data-host=data] .match-row[data-id^="${MISSPELT}"] .match-state`).innerText()).replace(/\s+/g, " ");
    if (!state1.includes(MEANT.name) || !state1.includes(MEANT.id)) fail(ctx, `after Enter the row reads "${state1}"`);
    else ok(`Enter on the row confirmed it: "${state1}"`);
    await page.waitForFunction((k) => document.activeElement?.dataset?.id?.startsWith(k), NOWHERE, { timeout: 5000 })
      .then(() => ok("focus moved to the next undecided row"), () => fail(ctx, "focus did not move to the next undecided row"));
    if (!(await importBtn.isDisabled())) fail(ctx, "Import enabled with one key undecided");
    await page.keyboard.press(phone ? "Delete" : "x");
    await page.waitForFunction((k) => /Left out/.test(document.querySelector(`[data-host=data] .match-row[data-id^="${k}"] .match-state`)?.textContent ?? ""), NOWHERE, { timeout: 30000 })
      .then(() => ok(`${phone ? "Delete" : "x"} on the row left "${NOWHERE}" out`), () => fail(ctx, `"${NOWHERE}" not left out`));
    await page.keyboard.press("ArrowUp");
    // focus moves once the row has taken the key; read at once, it was the row below under load (1 run of 3 here)
    await page.waitForFunction((k) => document.activeElement?.dataset?.id?.startsWith(k), MISSPELT, { timeout: 5000 }).catch(() => {});
    const up = await page.evaluate(() => document.activeElement?.dataset?.id ?? "");
    if (!up.startsWith(MISSPELT)) fail(ctx, `ArrowUp moved focus to "${up}"`);
    else ok("ArrowUp moves to the row above");
    const saved = await page.evaluate(async (k) => (await fetch("/api/datasets")).json().then((ds) => ds.find((d) => d.key === k)), key);
    if (saved?.unresolved !== 0 || saved.matches.confirmed !== 1 || saved.matches.rejected !== 1) fail(ctx, `saved verdicts ${JSON.stringify(saved?.matches)}, unresolved ${saved?.unresolved}`);
    else ok(`verdicts saved: ${JSON.stringify(saved.matches)}`);

    const [download] = await Promise.all([
      page.waitForEvent("download", { timeout: 10000 }),
      act(page.locator("[data-host=data] .btn", { hasText: "Download" })),
    ]);
    const csv = fs.readFileSync(await download.path(), "utf8");
    if (!csv.startsWith("source_key,") || !csv.includes(`${MISSPELT},,confirmed,${MEANT.id}`) || !csv.includes(`${NOWHERE},,rejected`)) fail(ctx, `downloaded CSV: ${JSON.stringify(csv.slice(0, 300))}`);
    else ok(`downloaded ${download.suggestedFilename()}: ${csv.trim().split(/\r?\n/).length - 1} keys without an exact match`);

    // --- import and its checks -----------------------------------------------------------------
    if (await importBtn.isDisabled()) fail(ctx, "Import still disabled with every key decided");
    await act(importBtn);
    await page.waitForSelector("[data-host=data] .imported", { timeout: 60000 });
    const checks = await page.evaluate(() => [...document.querySelectorAll("[data-host=data] .check")].map((c) => ({
      name: c.querySelector("h3")?.textContent, result: c.querySelector(".status span:last-child")?.textContent, measured: c.querySelector(".measured")?.textContent,
    })));
    const bad = checks.filter((c) => c.result !== "pass");
    const excluded = checks.find((c) => c.name === "Excluded");
    if (checks.length < 8 || bad.length) fail(ctx, `dataset checks: ${JSON.stringify(checks)}`);
    else if (!excluded?.measured.includes(NOWHERE)) fail(ctx, `the Excluded check does not name "${NOWHERE}": ${excluded?.measured}`);
    else ok(`${checks.length} dataset checks, all pass: ${checks.map((c) => c.name).join(", ")}`);
    if (!(await page.locator("[data-host=data] .check-list").count())) fail(ctx, "the checks are not set as the frame checks' table");
    await shot(page, ctx, "imported");

    // --- the choropleth ------------------------------------------------------------------------
    await act(page.locator("[data-host=data] .imported .btn-primary", { hasText: COLUMN }));
    // The sheet covers the legend's corner: closed, focus goes back to Data on the rail.
    await act(page.locator("[data-host=data] .sheet-head button[aria-label='Close the data sheet']"));
    if ((await page.evaluate(() => document.activeElement?.closest(".rail-item")?.dataset.section)) !== "data") fail(ctx, "closing the data sheet did not return focus to Data on the rail");
    await idle(page, ctx);
    const values = await page.evaluate(async ([k, c, l]) => (await fetch(`/api/layers/${k}/${c}?level=${l}`)).json(), [key, COLUMN, LEVEL]);
    const want = expectedClasses(values);
    const checkMap = async (when) => {
      const st = await page.evaluate(() => window.__anoraMapDebug.state().choropleth);
      const shown = await page.evaluate(() => window.__anoraMapDebug.visibleLevel());
      const tokens = await page.evaluate(() => [1, 2, 3, 4, 5].map((i) => getComputedStyle(document.documentElement).getPropertyValue(`--data-${i}`).trim()));
      const colours = st?.steps.map((s) => tokens[s - 1]);
      if (!st || st.level !== LEVEL || JSON.stringify(st.counts) !== JSON.stringify(want.counts) || st.noData !== want.noData) {
        fail(ctx, `${when}: choropleth ${JSON.stringify(st)}; want counts ${JSON.stringify(want.counts)}, ${want.noData} without data`);
      } else if (JSON.stringify(st.colours) !== JSON.stringify(colours) || st.fallback !== "rgba(0,0,0,0)") {
        fail(ctx, `${when}: fill colours ${JSON.stringify(st.colours)} (fallback ${st.fallback}); the tokens give ${JSON.stringify(colours)}`);
      } else if (!st.hatch.visible || st.hatch.pattern !== "anora-hatch" || !st.hatch.image) {
        fail(ctx, `${when}: no-data hatch ${JSON.stringify(st.hatch)}`);
      } else if (JSON.stringify(shown.units) !== JSON.stringify([LEVEL])) {
        fail(ctx, `${when}: levels shown ${JSON.stringify(shown.units)}`);
      } else ok(`${when}: ${st.counts.length} quantile classes ${JSON.stringify(st.counts)} in ${JSON.stringify(st.colours)}; ${st.noData} units hatched`);
      const cls = await page.evaluate((id) => window.__anoraMapDebug.choroplethClassOf(id), MEANT.id);
      const k = want.breaks.findLastIndex((b) => MEANT.value >= b);
      if (cls !== k) fail(ctx, `${when}: ${MEANT.name} drawn in class ${cls}; its value ${MEANT.value} is in class ${k}`);
      const legend = (await page.locator(".legend").innerText()).replace(/\s+/g, " ");
      const missing = [COLUMN, "Quantiles", "No data", `${want.noData}`, path.basename(FIXTURE), ...want.text].filter((t) => !legend.includes(t));
      if (missing.length) fail(ctx, `${when}: legend "${legend}" lacks ${JSON.stringify(missing)}`);
      else ok(`${when}: legend "${legend}"`);
      // The legend is set in the app's own face (the modern design: one family throughout).
      const font = await page.evaluate(() => [getComputedStyle(document.querySelector(".legend")).fontFamily, getComputedStyle(document.body).fontFamily]);
      if (font[0] !== font[1]) fail(ctx, `legend set in ${font[0]}; the page in ${font[1]}`);
      const swatch = await page.evaluate(() => getComputedStyle(document.querySelector(".legend .swatch-none")).backgroundImage);
      if (!/repeating-linear-gradient/.test(swatch)) fail(ctx, `the legend's no-data swatch is not hatched: ${swatch}`);
    };
    await checkMap("drawn");
    const scroll = await page.evaluate(() => ({ sw: document.scrollingElement.scrollWidth, cw: document.scrollingElement.clientWidth }));
    if (scroll.sw > scroll.cw) fail(ctx, `the page scrolls sideways: ${JSON.stringify(scroll)}`);
    await shot(page, ctx, "choropleth");

    // --- a unit's card -------------------------------------------------------------------------
    for (const [name, wantValue] of [[MEANT.name, String(MEANT.value)], [NO_VALUE, "no data"]]) {
      await page.locator("#find-input").fill(name);
      await page.locator("#find-input").press("Enter");
      await page.waitForFunction((n) => document.querySelector(".dock-right .card h2")?.textContent === n, name, { timeout: 30000 });
      await page.waitForSelector(".dock-right .data-value", { timeout: 10000 });
      const card = (await page.locator(".dock-right .data-value").innerText()).replace(/\s+/g, " ");
      const value = (await page.locator(".dock-right .data-value dd").first().innerText()).trim();
      if (value !== wantValue || !card.includes(`Source ${path.basename(FIXTURE)}, column ${COLUMN}`) || !card.includes("The codebook records no caveat")) {
        fail(ctx, `card of ${name}: "${card}"`);
      } else ok(`card of ${name}: "${card}"`);
    }
    await idle(page, ctx);
    await shot(page, ctx, "card");

    // --- reload --------------------------------------------------------------------------------
    await page.reload({ waitUntil: "domcontentloaded" });
    await idle(page, ctx);
    await page.waitForSelector(".legend", { timeout: 30000 });
    await idle(page, ctx);
    await checkMap("after a reload");
    const pick = await page.locator(".data-pick select").inputValue();
    if (pick !== `${key}\u0000${COLUMN}`) fail(ctx, `after a reload the data picker reads ${JSON.stringify(pick)}`);
    else ok("after a reload the data picker names the column drawn");
    await shot(page, ctx, "reloaded");

    if (!phone) {
      // A theme switch repaints the classes and the hatch in the other theme's tokens, and back.
      // (From the palette: the header has no theme button since decision 12.)
      const flip = async (to) => {
        await page.keyboard.press("Control+k");
        await page.locator(".palette-search input").fill(`Use the ${to} theme`);
        await page.locator(".palette-item", { hasText: `Use the ${to} theme` }).first().waitFor({ timeout: 5000 });
        await page.keyboard.press("Enter");
      };
      await flip(theme === "dark" ? "light" : "dark");
      await idle(page, ctx);
      await checkMap("after a theme switch");
      await flip(theme);
      await idle(page, ctx);
      // The theme back to the system's: the settings file keeps a choice for every later page (SPEC_SETTINGS Call 6).
      await page.evaluate(() => fetch("api/settings", { method: "PUT", body: JSON.stringify({ theme: "system" }),
        headers: { "X-Anora": "1", "Content-Type": "application/json" } }));
      // A lost WebGL context: MapLibre rebuilds its style; the choropleth and the hatch come back.
      const lost = await page.evaluate(async () => {
        const ext = document.querySelector(".maplibregl-canvas")?.getContext("webgl2")?.getExtension("WEBGL_lose_context");
        if (!ext) return false;
        ext.loseContext();
        await new Promise((r) => setTimeout(r, 500));
        ext.restoreContext();
        return true;
      });
      if (!lost) fail(ctx, "WEBGL_lose_context unavailable; context loss not tested");
      else {
        await page.waitForTimeout(1000);
        await idle(page, ctx);
        await checkMap("after a lost and restored WebGL context");
        await shot(page, ctx, "restored");
      }
      // Esc inside the data sheet closes it and gives focus back to Data on the rail.
      await openSection(page, (l) => l.click(), "data");
      await page.waitForSelector("[data-host=data] .study-home");
      // The Study home's backup line (GET /api/backup): back up the folder, git holds the recipes, not the data.
      const backup = await page.evaluate(async () => (await (await fetch("/api/backup")).json()).text);
      const line = await page.locator("[data-host=data] .study-home .backup-line").innerText({ timeout: 10000 }).catch(() => null);
      if (line !== backup || !/git holds the recipes, not the data/.test(line ?? "")) fail(ctx, `backup line ${JSON.stringify(line)}, the server's ${JSON.stringify(backup)}`);
      else ok(`the backup line, on the Study home: ${line}`);
      await page.locator("[data-host=data] .study-home button").first().focus();
      await page.keyboard.press("Escape");
      const after = await page.evaluate(() => ({ open: !document.querySelector("#section-panel").hidden, focus: document.activeElement?.closest(".rail-item")?.dataset.section }));
      if (after.open || after.focus !== "data") fail(ctx, `Esc in the data sheet: ${JSON.stringify(after)}`);
      else ok("Esc closes the data sheet and returns focus to Data on the rail");
    }
  } finally {
    const real = realErrors(errors);
    if (real.length) fail(ctx, `console errors: ${JSON.stringify(real.slice(0, 10))}`);
    else ok("no console errors");
    await context.close();
  }
}

/** Drop `file` on the element `selector` as a person dragging it from their desktop would (dragenter, dragover, then
 * drop, each carrying it); the drop overlay must show between the two. */
async function dropFile(page, ctx, file, selector) {
  const args = [selector, path.basename(file), fs.readFileSync(file).toString("base64")];
  await page.evaluate(([sel, name, b64]) => {
    const dt = new DataTransfer();
    dt.items.add(new File([Uint8Array.from(atob(b64), (c) => c.charCodeAt(0))], name));
    window.__verifyDrop = dt;
    const el = document.querySelector(sel);
    for (const type of ["dragenter", "dragover"]) el.dispatchEvent(new DragEvent(type, { bubbles: true, cancelable: true, dataTransfer: dt }));
  }, args);
  if (selector === ".stage") {
    const shown = await page.waitForSelector(".map-drop.is-over", { timeout: 5000 }).then(() => true, () => false);
    if (!shown) fail(ctx, `dragging ${args[1]} over the map shows no drop zone`);
    else ok(`dragging ${args[1]} over the map shows the drop zone: "${(await page.locator(".map-drop").innerText()).replace(/\s+/g, " ")}"`);
    await shot(page, ctx, `over-the-map-${args[1].replace(/\W+/g, "-")}`);
  }
  await page.evaluate((sel) => {
    const el = document.querySelector(sel === ".stage" ? ".map-drop" : sel) ?? document.querySelector(sel);
    el.dispatchEvent(new DragEvent("drop", { bubbles: true, cancelable: true, dataTransfer: window.__verifyDrop }));
  }, selector);
}

const PROVIDER_LABEL = { gadm: "GADM", ocha: "OCHA COD-AB", local: "local files" };

/** The Study home (docs/VISION_1_0.md, "Study home"), where Data opens once a dataset exists: the frame (its source,
 * licence, whether it may travel, its checks), a health line per dataset, the log (a link to it), the tests run on data
 * changed since, the chain badge and the backup line, each compared with the route it is read from. `staleId`: the
 * test that must be named as run on data changed since (null: none may be). The first time, the log's link is followed
 * and Data opened again; each time, at 720 px wide (the narrowest that shows Data: a phone shows that it opens on a
 * larger screen, reader.cjs) the Study home fits its panel, nothing scrolling sideways. */
async function studyHome(page, ctx, api, staleId) {
  const home = page.locator("[data-host=data] .study-home");
  if (!(await home.waitFor({ timeout: 30000 }).then(() => true, () => false))) return fail(ctx, "Data did not open on the Study home, with datasets in the project");
  const [project, health, anchor, backup, checks, log] = await Promise.all(["/api/project", "/api/datasets/health",
    "/api/paper/anchor", "/api/backup", "/api/checks", "/api/analyses"].map((p) => api("GET", p)));
  await page.waitForFunction((n) => document.querySelectorAll("[data-host=data] .study-health > li").length === n
    && document.querySelector("[data-host=data] .study-frame .study-checks") && document.querySelector("[data-host=data] .study-home .backup-line"),
  health.datasets.length, { timeout: 30000 }).catch(() => {});
  const text = async (sel) => (await home.locator(sel).first().innerText({ timeout: 10000 }).catch(() => "")).replace(/\s+/g, " ").trim();
  // The frame: the provider, each publisher named, the licence (or that none is recorded), whether it may travel, checks.
  const b = project.boundaries;
  const frame = await text(".study-frame");
  const rows = Array.isArray(checks) ? checks : checks.rows;
  const n = (r) => rows.filter((x) => x.result === r).length;
  const wants = [PROVIDER_LABEL[project.provider] ?? project.provider, ...new Set(b.sources.map((s) => s.publisher).filter(Boolean)),
    b.licence || "Not recorded in anora.toml", b.redistributable ? "may be shared" : "may not be shared",
    `${n("pass")} pass, ${n("warn")} warn, ${n("FAIL")} FAIL`];
  const missing = wants.filter((w) => !frame.includes(w));
  if (missing.length) fail(ctx, `the Study home's frame "${frame}" lacks ${JSON.stringify(missing)}`);
  else ok(`the Study home's frame: "${frame.slice(0, 220)}${frame.length > 220 ? "…" : ""}"`);
  // A health line per dataset, each naming its dataset and its checks as GET /api/datasets/health counts them.
  const lines = await home.locator(".study-health > li").evaluateAll((ls) => ls.map((l) => ({ key: l.dataset.key, text: l.textContent.replace(/\s+/g, " ") })));
  const bad = health.datasets.filter((h) => {
    const l = lines.find((x) => x.key === h.key);
    return !l || !l.text.includes(h.key) || (h.checks && !l.text.includes(`${h.checks.pass} pass, ${h.checks.warn} warn, ${h.checks.fail} FAIL`));
  });
  if (lines.length !== health.datasets.length || bad.length) fail(ctx, `health lines ${JSON.stringify(lines)} for ${health.datasets.map((h) => h.key)}`);
  else ok(`a health line per dataset (${lines.length}): "${lines[0].text.slice(0, 120)}…"`);
  // The tests run on data changed since.
  const stale = await text(".study-stale");
  if (staleId === null ? !/none ran on data changed since|No logged test/.test(stale) : !(stale.includes(String(staleId)) && /ran on data changed since/.test(stale))) {
    fail(ctx, `the stale tests' line "${stale}" (want ${staleId === null ? "none" : staleId})`);
  } else ok(`the stale tests' line: "${stale}"`);
  // The log: how many tests, and a link to it (followed once).
  const logText = await text(".study-log");
  const nTests = log.entries.length;
  if (!logText.includes(nTests === 1 ? "1 test" : `${nTests} tests`)) fail(ctx, `the log's line "${logText}" for ${nTests} tests`);
  else ok(`the log's line: "${logText.slice(0, 160)}"`);
  if (staleId === null) {
    await home.locator(".study-log button", { hasText: "Open the analysis log" }).click();
    const opened = await page.waitForSelector("#section-panel[data-section=test]:not([hidden]) [data-host=cj] .cj-log, [data-host=cj]:not([hidden]) .cj-log", { timeout: 30000 }).then(() => true, () => false);
    if (!opened) fail(ctx, "the Study home's link did not open the analysis log");
    else ok("the Study home's link opens the analysis log (Test, Analysis log)");
    await openSection(page, (l) => l.click(), "data");
    await home.waitFor({ timeout: 30000 }).catch(() => fail(ctx, "Data, opened again, is not on the Study home"));
  }
  // The chain badge, as GET /api/paper/anchor counts the log's lines.
  const chain = await text(".chain-badge .chain-text");
  if (anchor.lines ? !chain.includes(`${anchor.lines} lines`) : chain) fail(ctx, `the chain badge "${chain}" for a log of ${anchor.lines} lines`);
  else ok(`the chain badge on the Study home: "${chain}"`);
  // The backup line, moved here from the datasets' list.
  const line = await text(".backup-line");
  if (line !== backup.text) fail(ctx, `the Study home's backup line "${line}", the server's "${backup.text}"`);
  else ok(`the Study home's backup line: "${line}"`);
  if (await page.locator("[data-host=data] .datasets .backup-line").count()) fail(ctx, "the backup line is still on the datasets' list");
  // Under it, the manual's Backups page Anora serves (relative to the page), not docs/, which an installed Anora lacks.
  const manual = await page.evaluate(() => {
    const a = document.querySelector("[data-host=data] .study-home a.backup-manual");
    return a && { href: a.href, base: new URL("manual/backups/", document.baseURI).href };
  });
  if (!manual || manual.href !== manual.base || /TROUBLESHOOTING/.test(line)) fail(ctx, `the manual's Backups link ${JSON.stringify(manual)}, the line "${line}"`);
  else ok(`the manual's Backups page linked under the line: ${manual.href}`);
  // At 720 px wide nothing in it scrolls sideways.
  const was = page.viewportSize();
  await page.setViewportSize({ width: 720, height: 900 });
  await page.waitForTimeout(300);
  const wide = await page.evaluate(() => {
    const h = document.querySelector("[data-host=data] .study-home");
    const box = h?.getBoundingClientRect();
    const over = box ? [...h.querySelectorAll("*")].filter((e) => e.getBoundingClientRect().right > box.right + 1).map((e) => e.className || e.tagName).slice(0, 5) : ["no study home"];
    return { over, page: document.scrollingElement.scrollWidth > document.scrollingElement.clientWidth, self: h ? h.scrollWidth > h.clientWidth : true };
  });
  if (wide.over.length || wide.page || wide.self) fail(ctx, `at 720 px the Study home scrolls sideways: ${JSON.stringify(wide)}`);
  else ok("at 720 px wide the Study home fits its panel; nothing scrolls sideways");
  await shot(page, ctx, `study-home-720-${staleId === null ? "current" : "stale"}`);
  await page.setViewportSize(was);
  await shot(page, ctx, `study-home-${staleId === null ? "current" : "stale"}`);
}

/** The imported step's checks: none FAILs, and how many there are. */
async function importedChecks(page, ctx, what) {
  await page.waitForSelector("[data-host=data] .imported", { timeout: 120000 });
  const checks = await page.evaluate(() => [...document.querySelectorAll("[data-host=data] .check")].map((c) => ({
    name: c.querySelector("h3")?.textContent, result: c.querySelector(".status span:last-child")?.textContent,
  })));
  const bad = checks.filter((c) => c.result === "FAIL" || c.result === "fail");
  if (!checks.length || bad.length) fail(ctx, `${what}: checks ${JSON.stringify(checks)}`);
  else ok(`${what}: ${checks.length} checks, none FAILs`);
  return checks;
}

async function runDrops(browser) {
  const ctx = "drop-zone";
  console.log(`\n${ctx}`);
  const D = Object.fromEntries(Object.entries(FX.drops).map(([k, v]) => [k, typeof v === "string" ? path.resolve(path.dirname(FX.path), v) : v]));
  const context = await browser.newContext({ viewport: { width: 1400, height: 900 }, colorScheme: "light", deviceScaleFactor: 1 });
  const page = await context.newPage();
  const errors = [];
  page.on("pageerror", (e) => errors.push(`pageerror: ${e.message}`));
  page.on("console", (m) => { if (m.type() === "error" && !m.text().includes(BASEMAP_HOST) && !(m.location()?.url ?? "").includes(BASEMAP_HOST)) errors.push(m.text()); });
  const dataset = async (k) => page.evaluate(async (key) => (await (await fetch("/api/datasets")).json()).find((d) => d.key === key), k);
  try {
    await page.goto(url, { waitUntil: "domcontentloaded" });
    await idle(page, ctx);

    // --- a kind Anora does not read, refused with what it reads ---------------------------------
    const txt = path.join(outDir, "notes.txt");
    fs.writeFileSync(txt, "not a table\n");
    await dropFile(page, ctx, txt, ".stage");
    await page.waitForSelector("[data-host=data] .data-sheet", { timeout: 10000 });
    const refused = await page.locator("[data-host=data] .failure, [data-host=data] [role=alert]").first().innerText({ timeout: 10000 }).catch(() => "");
    if (!/notes\.txt/.test(refused) || !/\.xlsx/.test(refused) || !/\.tif/.test(refused)) fail(ctx, `a .txt dropped on the map: "${refused}"`);
    else ok(`a .txt dropped on the map is refused: "${refused.replace(/\s+/g, " ")}"`);
    await page.locator("[data-host=data] .sheet-head button[aria-label='Close the data sheet']").click();

    // --- a file over the server's limit (api.ts, MAX_UPLOAD_BYTES), refused in the page and never sent --------------
    {
      const posts = [];
      const onRequest = (r) => { if (r.method() === "POST" && /\/api\/datasets(\?|$)/.test(r.url())) posts.push(r.url()); };
      page.on("request", onRequest);
      // Small files whose size reads as 300 MB in the page (the limit is 200 MB), so nothing large is made.
      await page.evaluate(() => {
        const size = Object.getOwnPropertyDescriptor(Blob.prototype, "size");
        window.__verifySize = size;
        Object.defineProperty(Blob.prototype, "size", { configurable: true, get() { return /^too_large\./.test(this.name ?? "") ? 300 * 2 ** 20 : size.get.call(this); } });
      });
      const said = async () => (await page.locator("[data-host=data] .failure").first().innerText({ timeout: 10000 }).catch(() => "")).replace(/\s+/g, " ");
      const wants = (name, text, command = "anora data add") => text.startsWith(`${name} is 300 MB, over the 200 MB limit for a file added in the page.`)
        && text.includes(`${command} <path to ${name}> --project <the project folder>`) && /The desktop app has no anora command/.test(text);
      const big = path.join(outDir, "too_large.csv");
      fs.writeFileSync(big, "code,value\nx,1\n");
      await dropFile(page, ctx, big, ".stage");
      await page.waitForSelector("[data-host=data] .data-sheet", { timeout: 10000 });
      const onMap = await said();
      if (!wants("too_large.csv", onMap)) fail(ctx, `a file over the limit dropped on the map: "${onMap}"`);
      else ok(`a file over the limit dropped on the map is refused with the way forward: "${onMap}"`);
      await page.locator("[data-host=data] .cj-view", { hasText: "Add data" }).click();
      await dropFile(page, ctx, big, "[data-host=data] .drop");
      const inData = await said();
      if (!wants("too_large.csv", inData)) fail(ctx, `a file over the limit dropped in Data: "${inData}"`);
      else ok("a file over the limit dropped in Data is refused the same way");
      await shot(page, ctx, "too-large");
      await page.locator("[data-host=data] .cj-view", { hasText: "Boundary years" }).click();
      const oldBig = path.join(outDir, "too_large.geojson");
      fs.writeFileSync(oldBig, '{"type": "FeatureCollection", "features": []}\n');
      await page.locator("[data-host=data] input[type=file][aria-label^='The old boundaries']").setInputFiles(oldBig);
      const inXw = await said();
      if (!wants("too_large.geojson", inXw, "anora crosswalk add")) fail(ctx, `old boundaries over the limit in Boundary years: "${inXw}"`);
      else ok(`old boundaries over the limit, chosen in Boundary years, are refused with anora crosswalk add: "${inXw}"`);
      await page.waitForTimeout(500);
      page.off("request", onRequest);
      await page.evaluate(() => Object.defineProperty(Blob.prototype, "size", window.__verifySize));
      if (posts.length) fail(ctx, `a file over the limit was sent: ${JSON.stringify(posts)}`);
      else ok("none of the three was sent to POST /api/datasets");
      await page.locator("[data-host=data] .sheet-head button[aria-label='Close the data sheet']").click();
    }

    // --- Excel, dropped on the map ------------------------------------------------------------
    await dropFile(page, ctx, D.xlsx, ".stage");
    await page.waitForSelector("#data-key", { timeout: 30000 });
    const tab = await page.locator("[data-host=data] .cj-view[aria-pressed=true]").innerText();
    const facts = (await page.locator("[data-host=data] .data-form .facts").innerText()).replace(/\s+/g, " ");
    const sheets = await page.locator("#data-sheet option").allInnerTexts();
    if (tab !== "Add data" || !/Format Excel/.test(facts) || !new RegExp(`Rows ${D.xlsx_rows}\\b`).test(facts) || JSON.stringify(sheets) !== '["values","about"]') {
      fail(ctx, `the workbook dropped on the map: tab "${tab}", facts "${facts}", sheets ${JSON.stringify(sheets)}`);
    } else ok(`the workbook dropped on the map opens Add data on its preview: "${facts}"; sheets ${sheets.join(", ")}`);
    await page.locator("#data-sheet").selectOption("about");
    await page.waitForFunction(() => /Rows 0\b/.test(document.querySelector("[data-host=data] .data-form .facts")?.innerText?.replace(/\s+/g, " ") ?? ""), null, { timeout: 30000 })
      .then(() => ok("choosing the sheet \"about\" reads that sheet"), () => fail(ctx, "choosing another sheet did not read it"));
    await page.locator("#data-sheet").selectOption("values");
    await page.waitForFunction((n) => new RegExp(`Rows ${n}\\b`).test(document.querySelector("[data-host=data] .data-form .facts")?.innerText?.replace(/\s+/g, " ") ?? ""), D.xlsx_rows, { timeout: 30000 });
    await page.locator("#data-key").fill("t_xlsx");
    await page.locator("#data-level").selectOption(String(LEVEL));
    await page.locator("#data-keycol").selectOption(FX.key_column);
    await page.locator("[data-host=data] input[name=data-by][value=name]").click();
    await page.locator("[data-host=data] button[type=submit]").click();
    await page.waitForSelector("[data-host=data] .match", { timeout: 60000 });
    const importBtn = page.locator("[data-host=data] .match .btn-primary", { hasText: "Import" });
    if (await importBtn.isDisabled()) fail(ctx, "the workbook's keys are not all exact: Import is disabled");
    else {
      await importBtn.click();
      await importedChecks(page, ctx, "the workbook imported");
      const d = await dataset("t_xlsx");
      if (d?.format !== "xlsx" || d.sheet !== "values" || !d.layer) fail(ctx, `the workbook's recipe: ${JSON.stringify(d && { format: d.format, sheet: d.sheet, layer: d.layer })}`);
      else ok(`recipe: format ${d.format}, sheet ${d.sheet}, layer written`);
    }

    // --- a GeoTIFF, dropped in Data -----------------------------------------------------------
    await page.locator("[data-host=data] .cj-view", { hasText: "Add data" }).click();
    await dropFile(page, ctx, D.raster, "[data-host=data] .drop");
    await page.waitForSelector("#raster-key", { timeout: 30000 });
    const rfacts = (await page.locator("[data-host=data] .data-form .facts").innerText()).replace(/\s+/g, " ");
    if (!/14 x 14/.test(rfacts) || !/EPSG:4326/.test(rfacts) || !/Bands 1\b/.test(rfacts)) fail(ctx, `the raster's facts: "${rfacts}"`);
    else ok(`the raster dropped in Data: "${rfacts}"`);
    await page.locator("#raster-key").fill("t_grid");
    await page.locator("[data-host=data] input[name=raster-stat][value=mean]").check();
    await page.locator("[data-host=data] button[type=submit]").click();
    const rchecks = await importedChecks(page, ctx, "the raster imported");
    if (rchecks.some((c) => c.result !== "pass")) fail(ctx, `a raster check is not a pass: ${JSON.stringify(rchecks)}`);
    const g = await dataset("t_grid");
    if (g?.kind !== "raster" || g.format !== "geotiff" || !g.layer || g.columns[0]?.name !== "t_grid_mean") fail(ctx, `the raster's recipe: ${JSON.stringify(g)}`);
    else ok(`recipe: kind ${g.kind}, format ${g.format}, column ${g.columns[0].name}`);
    await page.locator("[data-host=data] .imported .btn-primary", { hasText: "t_grid_mean" }).click();
    await page.locator("[data-host=data] .sheet-head button[aria-label='Close the data sheet']").click();
    await idle(page, ctx);
    const st = await page.evaluate(() => window.__anoraMapDebug.state().choropleth);
    const legend = await page.locator(".legend").innerText().catch(() => "");
    if (!st || st.noData !== 0 || !/t_grid_mean/.test(legend)) fail(ctx, `the raster on the map: ${JSON.stringify(st)}, legend "${legend}"`);
    else ok(`the raster's mean drawn: classes ${JSON.stringify(st.counts)}, none without data`);
    await shot(page, ctx, "raster");

    // --- points with the DHS displacement -------------------------------------------------------
    await openSection(page, (l) => l.click(), "data");
    await page.locator("[data-host=data] .cj-view", { hasText: "Add data" }).click();
    await page.locator("[data-host=data] input[type=file]").setInputFiles(D.points);
    await page.waitForSelector("#data-key", { timeout: 30000 });
    await page.locator("[data-host=data] input[name=data-rows][value=points]").check();
    await page.locator("#data-key").fill("t_points");
    await page.locator("#pts-lat").selectOption("lat");
    await page.locator("#pts-lon").selectOption("lon");
    await page.locator("[data-host=data] input[name=pts-displacement][value=dhs]").check();
    await page.locator("#pts-urban").selectOption("urban");
    await page.locator("[data-host=data] button[type=submit]").click();
    await importedChecks(page, ctx, "the DHS points imported");
    const pts = await dataset("t_points");
    const n = pts?.columns.find((c) => c.name === "n_t_points");
    if (pts?.kind !== "points" || pts.options?.displacement !== "dhs" || pts.options?.urban_column !== "urban" || n?.modelled !== true || !pts.layer) {
      fail(ctx, `the points' recipe: ${JSON.stringify(pts && { kind: pts.kind, options: pts.options, n })}`);
    } else ok(`recipe: points, displacement ${pts.options.displacement} on ${pts.options.urban_column}; n_t_points modelled`);
    await shot(page, ctx, "points");

    // --- values on polygons, placed on the frame's units by area (AddSteps.tsx, PolygonsStep) ---------------------
    if (D.polygons) {
      await page.locator("[data-host=data] .cj-view", { hasText: "Add data" }).click();
      await page.locator("[data-host=data] input[type=file]").setInputFiles(D.polygons);
      await page.waitForSelector("[data-host=data] input[name=poly-use]", { timeout: 30000 });
      const pfacts = (await page.locator("[data-host=data] .data-form .facts").innerText()).replace(/\s+/g, " ");
      if (!new RegExp(`Polygons ${D.polygons_rows}\\b`).test(pfacts) || !/Attributes 3\b/.test(pfacts) || !/Format GeoJSON/.test(pfacts)) {
        fail(ctx, `the polygons' facts: "${pfacts}"`);
      } else ok(`the polygons read: "${pfacts}"`);
      await page.locator("[data-host=data] input[name=poly-use][value=boundary]").check();
      const onward = await page.locator("[data-host=data] .data-form button", { hasText: "Continue in Boundary years" }).count();
      await page.locator("[data-host=data] input[name=poly-use][value=values]").check();
      await page.locator("#poly-key").fill("t_zones");
      await page.locator("#poly-id").selectOption("zone");
      const submit = page.locator("[data-host=data] .data-form button[type=submit]");
      const still = (await page.locator("#poly-missing").innerText().catch(() => "")).replace(/\s+/g, " ");
      if (onward !== 1 || !(await submit.isDisabled()) || !/a value column/.test(still)) {
        fail(ctx, `before a value column is chosen: Continue in Boundary years ${onward}, Import disabled ${await submit.isDisabled()}, "${still}"`);
      } else ok(`older boundaries offer "Continue in Boundary years"; with no value column Import waits: "${still}"`);
      await page.locator("[data-host=data] select[aria-label='How zone_people is placed']").selectOption("extensive");
      await page.locator("[data-host=data] select[aria-label='How zone_rate is placed']").selectOption("intensive");
      await submit.click();
      await importedChecks(page, ctx, "the polygons' values imported");
      const z = await dataset("t_zones");
      const col = (name) => z?.columns.find((c) => c.name === name);
      if (z?.kind !== "polygons" || z.format !== "geojson" || !z.layer || z.options?.id_column !== "zone"
        || JSON.stringify(z.options?.extensive) !== '["zone_people"]' || JSON.stringify(z.options?.intensive) !== '["zone_rate"]'
        || col("zone_people")?.modelled !== true || col("zone_rate")?.modelled !== true) {
        fail(ctx, `the polygons' recipe: ${JSON.stringify(z && { kind: z.kind, format: z.format, options: z.options, columns: z.columns })}`);
      } else ok("recipe: polygons from GeoJSON by zone; zone_people a total split by area, zone_rate a rate averaged by area; both modelled");
      // The squares cover the study area and beyond: every unit has a rate, each within the squares' rates, and the
      // units' totals add to no more than the squares' (what lies outside the study area goes to no unit).
      const placed = await page.evaluate(async (l) => {
        const units = await (await fetch(`/api/levels/${l}/units`)).json();
        const get = async (c) => (await (await fetch(`/api/datasets/t_zones/layer/${c}?level=${l}`)).json());
        const [rate, people] = [await get("zone_rate"), await get("zone_people")];
        return { n: units.length, rates: units.map((u) => rate[u.unit_id]), total: units.reduce((s, u) => s + (people[u.unit_id] ?? 0), 0) };
      }, LEVEL);
      const [lo, hi] = D.polygons_rate;
      const off = placed.rates.filter((v) => typeof v !== "number" || v < lo - 1e-9 || v > hi + 1e-9);     // sums of floats
      if (!placed.n || off.length || !(placed.total > 0 && placed.total <= 10000)) {
        fail(ctx, `placed on level ${LEVEL}: ${placed.n} units, rates outside [${lo}, ${hi}] or missing ${JSON.stringify(off.slice(0, 5))}, total ${placed.total}`);
      } else ok(`placed on level ${LEVEL}: all ${placed.n} units have a rate within [${lo}, ${hi}]; their totals add to ${placed.total.toFixed(1)} of the squares' 10000`);
      await shot(page, ctx, "polygons");
    }

    // --- a CSV in Windows-1252, separated by semicolons, with decimal commas (PLAN_1_0 0.2, separators) ---------
    if (D.dialect) {
      await page.locator("[data-host=data] .cj-view", { hasText: "Add data" }).click();
      await page.locator("[data-host=data] input[type=file]").setInputFiles(D.dialect);
      await page.waitForSelector("#data-key", { timeout: 30000 });
      const found = (await page.locator("[data-host=data] .reading-found").innerText().catch(() => "")).replace(/\s+/g, " ");
      const choice = await page.evaluate(() => ["encoding", "delimiter", "decimal"].map((k) => document.querySelector(`#data-${k}`)?.value));
      const head = await page.locator("[data-host=data] .preview thead").innerText();
      const cell = await page.locator("[data-host=data] .preview tbody tr td").nth(1).innerText();
      if (!/^Read as Windows-1252, separated by semicolons, decimal comma/.test(found) || JSON.stringify(choice) !== '["windows-1252",";",","]'
        || !/test_value/.test(head) || cell !== "“made up” é") fail(ctx, `the reading: "${found}", ${JSON.stringify(choice)}, header "${head}", cell "${cell}"`);
      else ok(`the preview names its reading: "${found}"; the note reads "${cell}"`);
      await shot(page, ctx, "reading-preview");
      await page.locator("#data-encoding").selectOption("utf-8");
      const why = await page.locator("[data-host=data] .failure").innerText({ timeout: 30000 }).catch(() => "");
      if (!/is not UTF-8: byte 0x93 on line 2/.test(why)) fail(ctx, `read as UTF-8 it is not refused with the byte: "${why}"`);
      else ok(`read as UTF-8 it is refused with the reason: "${why.replace(/\s+/g, " ").slice(0, 120)}…"`);
      await page.locator("#data-key").fill("t_1252");
      await page.locator("#data-level").selectOption(String(LEVEL));
      await page.locator("#data-keycol").selectOption(FX.key_column);
      await page.locator("[data-host=data] input[name=data-by][value=name]").click();
      await page.locator("[data-host=data] .choice", { hasText: "test_value" }).locator("input").check();
      await page.locator("[data-host=data] button[type=submit]").click();
      await page.waitForSelector("[data-host=data] .match", { timeout: 60000 });
      await page.locator("[data-host=data] .match .btn-primary", { hasText: "Import" }).click();
      await importedChecks(page, ctx, "the Windows-1252 file imported");
      const t = await dataset("t_1252");
      const v = await page.evaluate(async ([l, name]) => {
        const units = await (await fetch(`/api/levels/${l}/units`)).json();
        const id = units.find((u) => u.name === name)?.unit_id;
        return (await (await fetch(`/api/datasets/t_1252/layer/test_value?level=${l}`)).json())[id];
      }, [LEVEL, D.dialect_value.name]);
      if (t?.encoding !== "windows-1252" || t.delimiter !== ";" || t.decimal !== "," || v !== D.dialect_value.value) {
        fail(ctx, `the reading recorded: ${JSON.stringify(t && { encoding: t.encoding, delimiter: t.delimiter, decimal: t.decimal })}, ${D.dialect_value.name} = ${v}`);
      } else ok(`recorded in the recipe: windows-1252, ";", ","; ${D.dialect_value.name} = ${v}`);
      await shot(page, ctx, "reading");
    }

    // --- the codebook edited in the app, and dataset health (PLAN_1_0 0.3) --------------------------------------
    const api = (method, p, body) => page.evaluate(async ([m, p, b]) => {
      const r = await fetch(p, { method: m, body: b === null ? undefined : JSON.stringify(b),
        headers: { "X-Anora": "1", ...(b === null ? {} : { "Content-Type": "application/json" }) } });
      const t = await r.text();
      if (!r.ok) throw new Error(`${m} ${p}: ${r.status} ${t}`);
      return JSON.parse(t);
    }, [method, p, body ?? null]);
    // This check's own imports put test_value in several layers, so no Context and no test could be read: every one
    // but the workbook's is discarded (no logged test used them; each could be put back with Undo).
    for (const d of await api("GET", "/api/datasets")) {
      if (d.key !== "t_xlsx" && d.columns.some((c) => c.name === "test_value")) await api("DELETE", `/api/datasets/${d.key}`);
    }
    const spec = { statement: "Districts with more made-up points have a higher made-up grid mean (codebook check)", unit: FX.unit,
      y: { key: "t_grid_mean", tf: "none" }, x: [{ key: "n_t_points", tf: "none", sign: "+" }], c: [], model: "ols", se: "hc1",
      fe: null, exposure: null, weights: "contig", k: 6, perms: 199, mperms: 199, seed: 5, places: null, composite: null };
    const { job } = await api("POST", "/api/conjectures", spec);
    let logged = null;
    for (let i = 0; i < 600 && !logged; i++) {
      const j = await api("GET", `/api/jobs/${job}`);
      if (j.state === "failed") throw new Error(`the codebook check's test: ${j.error}`);
      if (j.state === "done") logged = j.result.id;
      else await new Promise((r) => setTimeout(r, 300));
    }
    const logBefore = (await api("GET", "/api/analyses")).entries;
    await page.goto(url, { waitUntil: "domcontentloaded" });
    await idle(page, ctx);
    await openSection(page, (l) => l.click(), "data");
    // Data opens on the Study home now that the project has datasets; the cards are under Datasets.
    await studyHome(page, ctx, api, null);
    await page.locator("[data-host=data] .cj-view", { hasText: "Datasets" }).click();
    const card = (k) => page.locator("[data-host=data] article.dataset").filter({ has: page.locator("h4", { hasText: new RegExp(`^${k}\\s`) }) });
    const healthOf = async (k) => (await card(k).locator(".health").innerText({ timeout: 30000 }).catch(() => "")).replace(/[ \t]+/g, " ");
    await page.waitForFunction(() => document.querySelectorAll("[data-host=data] .health").length >= 3, null, { timeout: 30000 }).catch(() => {});
    const hg = await healthOf("t_grid"), hp = await healthOf("t_points"), hx = await healthOf("t_xlsx");
    if (!/Checks: \d+ pass, 0 warn, 0 FAIL/.test(hg) || !/Measured, not modelled: t_grid_mean/.test(hg) || !/1 logged test read it; none ran on data changed since/.test(hg)
      || !/Modelled: n_t_points \(/.test(hp) || !new RegExp(`Keys: ${D.xlsx_rows} exact, 0 confirmed, 0 left out, 0 to decide`).test(hx)) {
      fail(ctx, `dataset health: t_grid "${hg}"; t_points "${hp}"; t_xlsx "${hx}"`);
    } else ok(`dataset health: t_grid "${hg.replace(/\n/g, "; ")}"; t_points "${hp.split("\n").find((l) => l.startsWith("Modelled"))?.slice(0, 60)}…"; t_xlsx "${hx.split("\n")[0]}"`);
    await card("t_grid").locator(".codebook summary").click();
    const f = (name) => page.locator(`#cb-t_grid-t_grid_mean-${name}`);
    await f("label").fill("Made-up grid mean");
    await f("unit").fill("index");
    await f("caveat").fill("made up for this check");
    await f("direction").selectOption("higher is better");
    await f("rate").selectOption("false");
    const warning = (await card("t_grid").locator(".codebook-warning").innerText().catch(() => "")).replace(/\s+/g, " ");
    if (!warning.includes(`(${logged})`) || !/will show as run on data changed since/.test(warning)) fail(ctx, `the warning before saving: "${warning}"`);
    else ok(`before saving, the form names the test it will make stale: "${warning.slice(0, 110)}…"`);
    await shot(page, ctx, "codebook-edit");
    await card("t_grid").locator("button", { hasText: "Save t_grid_mean" }).click();
    await page.waitForFunction((id) => [...document.querySelectorAll("[data-host=data] .health-tests")].some((l) => l.innerText.includes(`ran on data changed since: ${id}`)), logged, { timeout: 30000 })
      .then(() => ok(`after the edit, t_grid's health names test ${logged} as run on data changed since`), async () => fail(ctx, `the stale test after the edit: "${await healthOf("t_grid")}"`));
    const g2 = (await dataset("t_grid")).columns[0];
    const shown = await card("t_grid").locator(".column-list button").first().innerText();
    if (g2.label !== "Made-up grid mean" || g2.unit !== "index" || g2.caveat !== "made up for this check" || g2.direction !== "higher is better" || g2.rate !== false || !/^(Show|On the map:) Made-up grid mean \(index\)$/.test(shown)) {
      fail(ctx, `the codebook recorded: ${JSON.stringify(g2)}; the column's button "${shown}"`);
    } else ok(`recorded in recipes/t_grid.toml: ${JSON.stringify({ label: g2.label, unit: g2.unit, direction: g2.direction, rate: g2.rate })}; the button reads "${shown}"`);
    const logAfter = (await api("GET", "/api/analyses")).entries;
    const was = logBefore.find((e) => e.id === logged), now = logAfter.find((e) => e.id === logged);
    if (logAfter.length !== logBefore.length || !now?.stale || was?.stale || now.dataId !== was.dataId) {
      fail(ctx, `the log after the edit: ${logBefore.length} -> ${logAfter.length} entries, stale ${was?.stale} -> ${now?.stale}`);
    } else ok(`the log is not rewritten (${logAfter.length} entries, the test's data id ${now.dataId} kept); the Log marks it stale`);
    await shot(page, ctx, "codebook-health");
    await page.locator("[data-host=data] .cj-view", { hasText: "Home" }).click();
    await studyHome(page, ctx, api, logged);
    const back = await api("PUT", "/api/datasets/t_grid/codebook", { column: "t_grid_mean", fields: { label: "", unit: "", caveat: "", direction: "", rate: null } });
    if (!back.changed || back.stale?.length) fail(ctx, `the edit undone: ${JSON.stringify(back)}`);
    else ok("the edit undone: the recipe's bytes as before, so the test is current again");
  } finally {
    // As in runOne: the column test_value imported under several keys (the profiles', the workbook's) makes the tests
    // list refuse, which is this check's own doing.
    const own = (e) => /\/api\/analyses$|is in two layers|status of 400/.test(e);
    // The Windows-1252 file read as UTF-8 is refused (422) on purpose, as asked above.
    const asked = (e) => /status of 422|encoding=utf-8&.*: 422: .*is not UTF-8/.test(e);
    const real = (errors.some((e) => e.includes("is in two layers")) ? errors.filter((e) => !own(e)) : errors).filter((e) => !asked(e));
    if (real.length) fail(ctx, `console errors: ${JSON.stringify(real.slice(0, 10))}`);
    else ok("no console errors");
    await context.close();
  }
}

(async () => {
  const browser = await launch({ gpu: true });
  try {
    if (process.env.VERIFY_DROPS_ONLY !== "1") contexts: for (const size of SIZES) {
      for (const theme of THEMES) {
        const ctx = `${size.name}-${theme}`;
        try {
          await within(size.name === "phone" ? phoneReader(browser, url, size, theme, ["home", "datasets", "add", "boundary"], { ok, fail, outDir, real: realErrors })
            : runOne(browser, size, theme), CONTEXT_LIMIT_MS, () => `${ctx}, last step: ${lastStep}`);
        } catch (e) {
          fail(ctx, e.message.split("\n")[0]);
          if (e.message.startsWith("timed out")) break contexts;
        }
      }
    }
    if (FX.drops) {
      await within(runDrops(browser), CONTEXT_LIMIT_MS, () => `drop-zone, last step: ${lastStep}`).catch((e) => fail("drop-zone", e.message.split("\n")[0]));
    } else console.log("\ndrop-zone: skipped, the fixture names no drops (testland.json does)");
  } finally {
    await within(browser.close(), 15000, "closing the browser").catch((e) => console.log(`  ${e.message}`));
  }
  console.log(`\n${failures.length ? `${failures.length} FAILURE(S)` : "all passed"}; screenshots in ${outDir}`);
  for (const f of failures) console.log(`  ${f}`);
  process.exit(failures.length ? 1 : 0);
})();
