// Browser check of the conjecture extras (ResultExtras.tsx, Curve.tsx, Log.tsx's exports, Export.tsx),
// against a running Anora server serving a THROWAWAY COPY of a project: it imports two made-up datasets, runs tests
// (the log grows), and writes replication packages into the copy's build/exports/. VERIFY_FIXTURE names the project's
// fixture (web/scripts/fixture.cjs; by default a copy of Pakistan (OCHA), fixtures/pak-ocha.json). Never point it at
// projects/pak-ocha itself. Not part of the build.
//
//   node web/scripts/verify_extras.cjs <server url> <screenshot folder> [label]
//
// Playwright is not a dependency of web/: point NODE_PATH at a node_modules that has it, e.g.
//   NODE_PATH=tools/goldens/node_modules node web/scripts/verify_extras.cjs http://127.0.0.1:8801/ /tmp/shots
// The browser uses the real GPU (tools/perf/gpu_args.cjs), as verify.cjs does.
//
// Setup, through the API, as verify_conjecture.cjs: imports the fixture's values and
// outcome CSVs unless the copy has them. Then at 1400x900, light and dark: draws a dataset column on the map, runs a test with province fixed effects
// by keyboard (too few degrees of freedom left, so the server warns, and notes a leverage), and on its card sees "Read with care" in
// the plate's part D, above the results table, with the server's first three warnings exactly as worded, in its order, and the
// correlations table with the server's figures and note; downloads the data CSV; turns the residual
// map on (the map's choropleth, through window.__anoraMapDebug: the diverging tokens, symmetric classes
// of the server's standardised residuals, the units outside the fit hatched; the legend "Residual
// (SD)") and off again (the dataset column back as it was); sees the residuals-vs-fitted plot; runs
// the test at every unit and sees the table with the test's own row marked; draws a small
// specification curve (the plot, a point per specification, the one as tested marked, the summary as
// the server's, nothing logged) and downloads its CSV; exports the log as CSV; re-runs the JSON export
// (desktop, light); opens Export (from the command palette), sees the manifest as the server's, builds the package and
// downloads the zip, which holds a README.md; types "moran" in the palette (the check registry's three checks found by
// their words) and asks the residual correlogram from it. No causal word, no console error, no sideways scroll. At 390x844 (a touch
// screen), light and dark, the phone is a reader (decision 12): a link to New test and one to the specification curve
// each say they open on a larger screen (reader.cjs). Exits 1 on any failure.
const launch = require("./launch.cjs");
const token = require("./token.cjs");
const { phoneReader } = require("./reader.cjs");
const fs = require("fs");
const os = require("os");
const path = require("path");

/** Open a section from the rail unless it is open already (an address with view= opens it on load, and a click
 * on the open section's item would close it). */
async function openSection(page, act, id) {
  await page.waitForSelector(`.rail-item[data-section=${id}]`, { timeout: 60000 });
  if (!(await page.locator(`#section-panel[data-section=${id}]:not([hidden])`).count())) await act(page.locator(`.rail-item[data-section=${id}]`));
}

const [url, outDir, label = "extras"] = process.argv.slice(2);
if (!url || !outDir) {
  console.error("usage: node verify_extras.cjs <server url> <screenshot folder> [label]");
  process.exit(2);
}
fs.mkdirSync(outDir, { recursive: true });
const downloads = fs.mkdtempSync(path.join(os.tmpdir(), "anora-extras-"));

// The project's names come from VERIFY_FIXTURE (fixture.cjs; Pakistan's by default).
const FX = require("./fixture.cjs");
const FIX1 = FX.values.file;
const FIX2 = FX.outcome.file;
const LEVEL = FX.level;
const Y = "test_outcome";
const X = "test_value";
const BASEMAP_HOST = "tiles.openfreemap.org";
const SIZES = [{ name: "desktop", width: 1400, height: 900 }, { name: "phone", width: 390, height: 844 }];
const THEMES = ["light", "dark"];
const CONTEXT_LIMIT_MS = Number(process.env.VERIFY_CONTEXT_LIMIT_MS) || 6 * 60 * 1000;
// The owner's rule: results are never worded causally. "fixed effects" is the estimator's name.
const CAUSAL = /\b(effects?|impacts?|leads? to|led to|drives?|driven|driving|causes?|caused|causal|affects?|affected)\b/i;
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
const causal = (text) => text.replace(/fixed[ -]effects?/gi, "").match(CAUSAL)?.[0] ?? null;
const fp = (p) => (p === null || typeof p !== "number" ? "—" : p < 0.0001 ? "< 0.0001" : p.toFixed(4));
const fn = (v, d = 3) => {
  if (typeof v !== "number" || !Number.isFinite(v)) return "—";
  const s = Math.abs(v) >= 1e5 || (Math.abs(v) < 1e-3 && v !== 0) ? v.toExponential(2) : v.toFixed(d);
  return s.replace(/^-/, "−").replace(/e-/, "e−");
};

// --- the data, through the API --------------------------------------------------------------------

async function api(method, p, body, raw) {
  const r = await fetch(new URL(p, url), {
    method, body: raw ?? (body === undefined ? undefined : JSON.stringify(body)),
    headers: { ...(await token(url)), ...(raw || body === undefined ? {} : { "Content-Type": "application/json" }) },
  });
  const text = await r.text();
  if (!r.ok) throw new Error(`${method} ${p}: ${r.status} ${text}`);
  return JSON.parse(text);
}

async function importFixture(file, key, verdicts) {
  const have = await api("GET", "/api/datasets");
  if (have.some((d) => d.key === key && d.layer)) return ok(`${key}: already imported`);
  const pre = await api("POST", `/api/datasets?filename=${encodeURIComponent(path.basename(file))}`, undefined, fs.readFileSync(file));
  await api("POST", `/api/datasets/${key}/match`, { sha256: pre.sha256, filename: pre.filename, level: LEVEL, key_column: FX.key_column, by: "name" });
  if (verdicts.length) await api("PUT", `/api/datasets/${key}/verdicts`, { verdicts });
  const t = await api("POST", `/api/datasets/${key}/import`);
  if (!t.layer || t.failed) throw new Error(`${key}: not imported: ${JSON.stringify(t.checks)}`);
  ok(`${key}: imported (${t.rows.length} keys)`);
}

let column = null;
async function setup() {
  await importFixture(FIX1, FX.values.key, FX.verdicts);
  await importFixture(FIX2, FX.outcome.key, []);
  const v = await api("GET", "/api/variables");
  for (const k of [X, Y]) if (!v.variables.some((x) => x.key === k)) throw new Error(`variable ${k} not in /api/variables`);
  const d = (await api("GET", "/api/datasets")).find((x) => x.key === FX.values.key);
  column = { key: d.key, name: d.columns[0].name };
}

/** The names in a zip's central directory. */
function zipNames(buf) {
  let e = buf.length - 22;
  while (e >= 0 && buf.readUInt32LE(e) !== 0x06054b50) e--;
  if (e < 0) return null;
  const count = buf.readUInt16LE(e + 10);
  let at = buf.readUInt32LE(e + 16);
  const names = [];
  for (let i = 0; i < count && buf.readUInt32LE(at) === 0x02014b50; i++) {
    const n = buf.readUInt16LE(at + 28), x = buf.readUInt16LE(at + 30), c = buf.readUInt16LE(at + 32);
    names.push(buf.toString("utf8", at + 46, at + 46 + n));
    at += 46 + n + x + c;
  }
  return names;
}

// --- one size and theme ---------------------------------------------------------------------------

async function shot(page, ctx, name) {
  const file = path.join(outDir, `${label}-${ctx}-${name}.png`);
  await page.screenshot({ path: file });
  console.log(`  shot ${file}`);
  return file;
}

async function noSideways(page, ctx, where) {
  const s = await page.evaluate(() => ({ sw: document.scrollingElement.scrollWidth, cw: document.scrollingElement.clientWidth }));
  if (s.sw > s.cw) fail(ctx, `${where}: the page scrolls sideways (${s.sw} > ${s.cw})`);
}

async function typeSelect(page, selector, text) {
  await page.locator(selector).focus();
  await page.keyboard.type(text, { delay: 30 });
  await page.waitForTimeout(150);
}

async function idle(page, ctx) {
  const drawn = await within(page.evaluate(() => Promise.race([
    window.__anoraMapIdle ? window.__anoraMapIdle() : Promise.resolve("no test hook"),
    new Promise((r) => setTimeout(() => r("not idle within 60 s"), 60000)),
  ])), 65000, "the page did not answer").catch((e) => e.message);
  if (drawn !== true) fail(ctx, `map not idle: ${drawn}`);
  await page.waitForTimeout(300);
}

/** A download started by `click`, saved; its path. */
async function download(page, click, name) {
  const [dl] = await Promise.all([page.waitForEvent("download", { timeout: 120000 }), click()]);
  const file = path.join(downloads, `${Date.now()}-${name}`);
  await dl.saveAs(file);
  return { file, suggested: dl.suggestedFilename() };
}

async function runOne(browser, size, theme, n) {
  const ctx = `${size.name}-${theme}`;
  console.log(`\n${ctx}`);
  const phone = size.name === "phone";
  const context = await browser.newContext({
    viewport: { width: size.width, height: size.height }, colorScheme: theme, deviceScaleFactor: 1, acceptDownloads: true,
    ...(phone ? { hasTouch: true, isMobile: true } : {}),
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
  const statement = `Districts with higher test values have higher test outcomes within provinces (${ctx})`;
  const choropleth = () => page.evaluate(() => window.__anoraMapDebug?.state().choropleth ?? null);

  try {
    await page.goto(url, { waitUntil: "domcontentloaded" });
    await page.waitForFunction(() => document.querySelector(".stage") && window.__anoraMapIdle, null, { timeout: 60000 });

    // --- a dataset column on the map first: the residual map must give it back -------------------
    await page.waitForSelector(".data-pick select", { timeout: 60000 });
    await page.locator(".data-pick select").selectOption(`${column.key}\u0000${column.name}`);
    await page.waitForFunction((l) => window.__anoraMapDebug?.state().choropleth?.level === l, LEVEL, { timeout: 60000 });
    await idle(page, ctx);
    const before = await choropleth();
    if (before?.palette !== "data") fail(ctx, `the dataset column: ${JSON.stringify(before)}`);
    else ok(`the dataset column drawn: ${JSON.stringify(before.counts)} in the data palette`);

    // --- a test with few clusters, by keyboard ------------------------------------------------------
    await openSection(page, act, "test");
    await page.waitForSelector("[data-host=cj] .cj-form", { timeout: 60000 });
    await page.locator("#cj-statement").focus();
    await page.keyboard.type(statement);
    await typeSelect(page, "#cj-unit", FX.unit_label);
    await typeSelect(page, "#cj-y", Y);
    await typeSelect(page, "#cj-add-x", X);
    await page.locator("#cj-x-sign-0").focus();
    await page.keyboard.press("ArrowDown");
    await typeSelect(page, "#cj-x-tf-0", "log");
    await typeSelect(page, "#cj-fe", FX.fe_label);
    const fe = await page.locator("#cj-fe").inputValue();
    if (fe !== FX.fe) fail(ctx, `fixed effects ${fe}, want ${FX.fe}`);
    await page.waitForFunction(() => !document.querySelector(".cj-form button[type=submit]")?.disabled, null, { timeout: 15000 })
      .catch(() => fail(ctx, `Record and test still disabled: ${lastStep}`));
    const asked = (await api("GET", "/api/user")).asked;
    await page.locator(".cj-form button[type=submit]").focus();
    await page.keyboard.press("Enter");
    // A person never asked answers the initials prompt first (PLAN_1_0 A9); "No initials" keeps the ids as they were.
    if (!asked) await page.locator(".initials-prompt").getByRole("button", { name: /No initials/ }).click({ timeout: 15000 });
    await page.waitForSelector("[data-host=cj] .offprint", { timeout: 180000 });
    const id = await page.evaluate(() => /Test #([a-z0-9]+-\d+|\d+)/i.exec(document.querySelector("#cj-title")?.textContent ?? "")?.[1] ?? null);
    const server = (await api("GET", "/api/analyses")).entries.find((e) => String(e.id) === String(id));
    if (!server || server.error) return fail(ctx, `test #${id} not in the log, or not estimated: ${server?.error}`);
    ok(`test #${id} run with ${fe} fixed effects`);

    // --- read with care, the correlations, the data ----------------------------------------------------
    await page.waitForSelector("[data-host=cj] .cj-care", { timeout: 15000 });
    const card = await page.evaluate(() => {
      const art = document.querySelector("[data-host=cj] .offprint");
      const table = art.querySelector(".cj-table");
      const care = art.querySelector(".cj-care");
      const corr = art.querySelector(".cj-corr");
      return {
        // in the plate's part D, above the result in full (PLAN_1_0 0.3)
        under: !!(table && care && care.compareDocumentPosition(table) & Node.DOCUMENT_POSITION_FOLLOWING) && !!care.closest(".plate .plate-d"),
        title: care?.querySelector("h4")?.textContent,
        // the server's flags; the uncounted Exploratory line (a project with a sealed plan, as the sample) is not one
        flags: [...(care?.querySelectorAll(".cj-flag:not(.cj-flag-exploratory)") ?? [])].map((li) => ({
          severity: li.classList.contains("cj-flag-warning") ? "warning" : "note",
          icon: !!li.querySelector("svg.cj-flag-icon"), text: li.textContent,
        })),
        corrHead: [...(corr?.querySelectorAll("thead th") ?? [])].map((t) => t.textContent.trim()),
        corrRows: [...(corr?.querySelectorAll("tbody tr") ?? [])].map((tr) => [...tr.children].map((c) => c.textContent.trim())),
        corrNote: corr?.closest("section")?.querySelector(".note")?.textContent ?? "",
        csv: art.querySelector(".cj-data-csv")?.getAttribute("href"),
      };
    });
    const sorted = server.flags.slice(0, 3);   // the server's order (decision 20), the first three shown
    if (!card.under) fail(ctx, "Read with care is not in the plate's part D, above the results table");
    else if (card.title !== "Read with care") fail(ctx, `the list's title: ${card.title}`);
    else if (!server.flags.some((f) => f.severity === "warning") || !server.flags.some((f) => f.severity === "note")) fail(ctx, `the server gave not both a warning and a note: ${JSON.stringify(server.flags)}`);
    else if (card.flags.length !== sorted.length || card.flags.some((f, i) => f.severity !== sorted[i].severity || !f.icon || !f.text.endsWith(sorted[i].text)
      || !f.text.includes(server.names[server.terms.findIndex((t) => t.role === "x" && t.key === sorted[i].term)]))) {
      fail(ctx, `flags ${JSON.stringify(card.flags)}; the server's ${JSON.stringify(sorted)}`);
    } else ok(`Read with care in the plate: ${card.flags.map((f) => f.severity).join(", ")}, each as the server words it`);
    const corrWant = server.corr.map((c) => [c.name, fn(c.r), fp(c.pr), fn(c.rho), fp(c.ps)]);
    if (JSON.stringify(card.corrHead) !== JSON.stringify(["Term", "Pearson r", "p", "Spearman ρ", "p"])) fail(ctx, `correlations head ${JSON.stringify(card.corrHead)}`);
    else if (JSON.stringify(card.corrRows) !== JSON.stringify(corrWant)) fail(ctx, `correlations ${JSON.stringify(card.corrRows)}; the server's ${JSON.stringify(corrWant)}`);
    else if (card.corrNote !== server.corr_note) fail(ctx, `correlations note "${card.corrNote}"`);
    else ok(`correlations as the server's: ${JSON.stringify(card.corrRows)}`);
    if (card.csv !== `/api/analyses/${id}/data.csv`) fail(ctx, `data link ${card.csv}`);
    else {
      const { file } = await download(page, () => act(page.locator("[data-host=cj] .cj-data-csv")), "data.csv");
      const head = fs.readFileSync(file, "utf8").split(/\r?\n/)[0];
      if (!/^id,name,/.test(head)) fail(ctx, `the data CSV begins ${head.slice(0, 80)}`);
      else ok(`the data CSV downloaded: ${head.slice(0, 60)}…`);
    }
    await page.locator("[data-host=cj] .cj-care").scrollIntoViewIfNeeded();
    await noSideways(page, ctx, "the card");
    await shot(page, ctx, "card-flags");

    // --- the residuals -------------------------------------------------------------------------------
    const units = await api("GET", `/api/analyses/${id}/units`);
    const cls = (v) => (v < -1.5 ? 0 : v < -0.5 ? 1 : v <= 0.5 ? 2 : v <= 1.5 ? 3 : 4);
    const counts = [0, 0, 0, 0, 0];
    for (const v of units.std) counts[cls(v)]++;
    const nLevel = (await api("GET", `/api/levels/${LEVEL}/units`)).length;
    const toggle = page.locator("[data-host=cj] .cj-resid-toggle");
    await toggle.scrollIntoViewIfNeeded();
    await act(toggle);
    await page.waitForFunction(() => window.__anoraMapDebug?.state().choropleth?.palette === "div", null, { timeout: 30000 })
      .catch(() => fail(ctx, "the residual map never reached the map"));
    await idle(page, ctx);
    const res = await choropleth();
    const tokens = await page.evaluate(() => [1, 2, 3, 4, 5].map((i) => getComputedStyle(document.documentElement).getPropertyValue(`--div-${i}`).trim()));
    const wantColours = counts.map((c, i) => (c ? tokens[i] : null)).filter(Boolean);
    if (!res || res.level !== units.level || JSON.stringify(res.counts) !== JSON.stringify(counts) || res.noData !== nLevel - units.n) {
      fail(ctx, `residual map ${JSON.stringify(res)}; want level ${units.level}, counts ${JSON.stringify(counts)}, ${nLevel - units.n} hatched`);
    } else if (JSON.stringify(res.colours) !== JSON.stringify(wantColours) || !res.hatch.visible) {
      fail(ctx, `residual colours ${JSON.stringify(res.colours)}, want ${JSON.stringify(wantColours)}; hatch ${JSON.stringify(res.hatch)}`);
    } else ok(`residual map: classes ${JSON.stringify(counts)} in ${JSON.stringify(res.colours)}, ${res.noData} units hatched`);
    if (tokens.some((t) => { const [r, g, b] = [1, 3, 5].map((i) => parseInt(t.slice(i, i + 2), 16)); return r > g + 30 && b > g + 30; })) fail(ctx, `a violet in the diverging palette: ${tokens}`);
    const legend = (await page.locator(".legend").innerText()).replace(/\s+/g, " ");
    const lmiss = ["Residual (SD)", "below −1.5", "−0.5 to 0.5", "above 1.5", "Not in the test", `Test #${id}: ${units.what ?? "(no what from GET /units)"}, over the residuals' standard deviation`].filter((t) => !legend.includes(t));
    if (lmiss.length) fail(ctx, `legend "${legend}" lacks ${JSON.stringify(lmiss)}`);
    else ok(`legend "${legend}"`);
    if (!(await toggle.getAttribute("aria-pressed") === "true")) fail(ctx, "the toggle is not pressed with the map on");
    await noSideways(page, ctx, "the residual map");
    await shot(page, ctx, "residual-map");
    if (phone) await page.locator("[data-host=cj] .sheet-grow").tap().then(() => page.locator("[data-host=cj] .sheet-grow").tap()).catch(() => {});
    await toggle.scrollIntoViewIfNeeded();
    await act(toggle);
    await page.waitForFunction(() => window.__anoraMapDebug?.state().choropleth?.palette === "data", null, { timeout: 30000 })
      .catch(() => {});
    await idle(page, ctx);
    const after = await choropleth();
    if (JSON.stringify(after?.counts) !== JSON.stringify(before?.counts) || after?.level !== before?.level || after?.palette !== "data") {
      fail(ctx, `after the residual map: ${JSON.stringify(after)}; before it ${JSON.stringify(before)}`);
    } else ok("residual map off: the dataset column is back as it was");
    const legendBack = await page.locator(".legend h2").innerText();
    if (legendBack === "Residual (SD)") fail(ctx, "the residual legend stayed");
    const plot = await page.evaluate(() => {
      const svg = document.querySelector("[data-host=cj] .cj-plot svg");
      return svg ? { title: svg.querySelector("title")?.textContent, desc: svg.querySelector("desc")?.textContent, dots: (svg.querySelector(".plot-dots")?.getAttribute("d")?.match(/M/g) ?? []).length } : null;
    });
    if (!plot || plot.title !== "Residuals against fitted values" || !plot.desc || plot.dots !== units.n) fail(ctx, `residuals-vs-fitted ${JSON.stringify(plot)}; ${units.n} units`);
    else ok(`residuals-vs-fitted: ${plot.dots} points, titled and described`);

    // --- the same test at every unit -------------------------------------------------------------------
    const nBefore = (await api("GET", "/api/analyses")).n;
    const every = page.locator("[data-host=cj] .cj-every-run");
    await every.scrollIntoViewIfNeeded();
    await act(every);
    await page.waitForSelector("[data-host=cj] .cj-every-table", { timeout: 180000 });
    const rows = await page.evaluate(() => [...document.querySelectorAll("[data-host=cj] .cj-every-table tbody tr")].map((tr) => ({
      tested: tr.classList.contains("cj-as-tested"), head: tr.querySelector("th").textContent, cells: [...tr.querySelectorAll("td")].map((t) => t.textContent),
      open: tr.querySelector("th button")?.textContent ?? null,
    })));
    const heads = await page.evaluate(() => [...document.querySelectorAll("[data-host=cj] .cj-every-table thead th")].map((t) => t.textContent));
    const vars = await api("GET", "/api/variables");
    const afterEvery = await api("GET", "/api/analyses");
    const tested = rows.filter((r) => r.tested);
    const re = afterEvery.entries.filter((e) => String(e.maupOf) === String(id));
    if (rows.length !== vars.units.length || tested.length !== 1 || !/as tested/.test(tested[0].head) || tested[0].cells[0] !== String(server.n)) {
      fail(ctx, `every unit: ${JSON.stringify(rows)}`);
    } else if (heads[0] !== "Unit" || heads[1] !== "n" || !heads.includes("R²") || !heads.includes("Moran's I")) fail(ctx, `every unit head ${JSON.stringify(heads)}`);
    else if (afterEvery.n !== nBefore + re.length || rows.filter((r) => r.open).length !== re.length) fail(ctx, `every unit logged ${afterEvery.n - nBefore}, ${re.length} re-runs, ${rows.filter((r) => r.open).length} to open`);
    else ok(`every unit: ${rows.length} rows, the test's own marked (n ${tested[0].cells[0]}); ${re.length} re-runs logged, each to open`);
    await page.locator("[data-host=cj] .cj-every-table").scrollIntoViewIfNeeded();
    await page.waitForTimeout(700);
    const everyText = await page.locator("[data-host=cj] .cj-every").innerText();
    const cardText = await page.evaluate(() => {
      const clone = document.querySelector("[data-host=cj] .offprint").cloneNode(true);
      clone.querySelectorAll("pre").forEach((p) => p.remove());
      return clone.innerText;
    });
    await shot(page, ctx, "every-unit");
    if (rows.some((r) => r.open)) {
      // A re-run at another unit opens from its row; then the test itself again, from the log.
      const reId = rows.find((r) => r.open).open.match(/[a-z0-9]+-\d+|\d+/i)[0];
      await act(page.locator("[data-host=cj] .cj-every-table th button").first());
      await page.waitForFunction((n) => document.querySelector("#cj-title")?.textContent === `Test #${n}`, reId, { timeout: 15000 })
        .then(() => ok(`a row opens its re-run, test #${reId}`), () => fail(ctx, `the row did not open test #${reId}`));
      await act(page.locator("[data-host=cj] .cj-views .cj-view", { hasText: /^Log/ }));
      await act(page.locator("[data-host=cj] .cj-log-actions .link", { hasText: new RegExp(`^Open test #${id}$`) }));
      await page.waitForFunction((n) => document.querySelector("#cj-title")?.textContent === `Test #${n}`, id, { timeout: 15000 });
    }

    // --- the specification curve ---------------------------------------------------------------------
    const nCurve = (await api("GET", "/api/analyses")).n;
    await act(page.locator("[data-host=cj] .cj-views .cj-view", { hasText: /^Curve$/ }));
    await page.waitForSelector("[data-host=cj] .sc-run", { timeout: 15000 });
    if (!(await page.locator("#cj-title").innerText()).includes("Specification curve")) fail(ctx, "the curve view's title");
    await act(page.locator("[data-host=cj] .sc-run"));
    await page.waitForSelector("[data-host=cj] .sc-plot svg .sc-pt", { timeout: 180000 });
    await page.waitForTimeout(1200);
    const sc = await page.evaluate(() => ({
      pts: document.querySelectorAll("[data-host=cj] .sc-pt").length,
      tested: document.querySelectorAll("[data-host=cj] .sc-pt.sc-tested").length,
      marks: document.querySelectorAll("[data-host=cj] .sc-mark").length,
      rows: [...document.querySelectorAll("[data-host=cj] .sc-row-label")].map((t) => [...t.childNodes].filter((c) => c.nodeType === 3).map((c) => c.textContent).join("")),
      summary: document.querySelector("[data-host=cj] .sc-summary")?.textContent,
      title: document.querySelector("[data-host=cj] .sc-plot svg > title")?.textContent,
      note: document.querySelector("[data-host=cj] .sc-note")?.textContent ?? "",
      kicker: document.querySelector("[data-host=cj] .sc .kicker")?.textContent ?? "",
    }));
    const { file: curveCsv } = await download(page, () => act(page.locator("[data-host=cj] .sc-csv")), "curve.csv");
    const csvRows = fs.readFileSync(curveCsv, "utf8").replace(/^﻿/, "").split(/\r\n/).filter(Boolean);
    const csvTested = csvRows.slice(1).filter((r) => r.endsWith('"yes"')).length;
    if (sc.pts !== csvRows.length - 1 || sc.pts < 2) fail(ctx, `curve: ${sc.pts} points, the CSV ${csvRows.length - 1} rows`);
    else if (sc.tested !== csvTested || sc.tested !== 1) fail(ctx, `curve: ${sc.tested} marked as tested, the CSV ${csvTested}`);
    else if (!sc.rows.length || sc.marks < sc.pts) fail(ctx, `curve: indicator rows ${JSON.stringify(sc.rows)}, ${sc.marks} marks`);
    else if (!/specifications estimated/.test(sc.summary ?? "") || !sc.title) fail(ctx, `curve summary "${sc.summary}", title "${sc.title}"`);
    else if (!/not logged/.test(sc.note) || !/Exploratory, not logged/.test(sc.kicker)) fail(ctx, `curve note "${sc.note}" / "${sc.kicker}"`);
    else ok(`curve: ${sc.pts} specifications, the one as tested marked, rows ${JSON.stringify(sc.rows)}; "${sc.summary}"`);
    if ((await api("GET", "/api/analyses")).n !== nCurve) fail(ctx, "the curve was logged");
    await page.locator("[data-host=cj] .sc-plot").scrollIntoViewIfNeeded();
    const curveText = await page.locator("[data-host=cj] .sc").innerText();
    await noSideways(page, ctx, "the curve");
    await shot(page, ctx, "curve");

    // --- the log: export and re-run -------------------------------------------------------------------
    await act(page.locator("[data-host=cj] .cj-views .cj-view", { hasText: /^Log/ }));
    await page.waitForSelector("[data-host=cj] .cj-log-export");
    const { file: logCsv, suggested } = await download(page, () => act(page.locator("[data-host=cj] .cj-log-export a", { hasText: "CSV" })), "log.csv");
    const logHead = fs.readFileSync(logCsv, "utf8").split(/\r?\n/)[0];
    if (!logHead.startsWith("id,timestamp,statement") || suggested !== "conjectures.csv") fail(ctx, `log CSV ${suggested}: ${logHead.slice(0, 60)}`);
    else ok(`log exported as ${suggested}`);
    if (size.name === "desktop" && theme === "light") {
      const exported = await (await fetch(new URL("/api/analyses/export.json", url))).text();
      const jf = path.join(downloads, "rerun.json");
      fs.writeFileSync(jf, exported);
      const n0 = (await api("GET", "/api/analyses")).n;
      await page.locator("[data-host=cj] .cj-log-export input[type=file]").setInputFiles(jf);
      await page.waitForFunction(() => [...document.querySelectorAll(".toast")].some((t) => /specs? re-run/.test(t.textContent)), null, { timeout: 180000 })
        .then(async () => ok(`re-run: "${await page.locator(".toast", { hasText: /specs? re-run/ }).first().innerText()}"`), () => fail(ctx, "no toast after re-running the JSON file"));
      const n1 = (await api("GET", "/api/analyses")).n;
      if (n1 <= n0) fail(ctx, `the re-run logged nothing (${n0} → ${n1})`);
    }
    const logText = await page.locator("[data-host=cj] .cj-log").innerText();

    // --- export ---------------------------------------------------------------------------------------
    if (phone) {
      await act(page.locator("[data-host=cj] .cj-export-open"));
    } else {
      await page.keyboard.press("Control+k");
      await page.waitForSelector("dialog.palette[open]");
      const items = await page.evaluate(() => [...document.querySelectorAll(".palette-item .palette-label")].map((x) => x.textContent));
      const want = ["Export a replication package", "Specification curve", "Run the test at every unit", "Residual map", "Export the log as CSV",
        "Export the log as Markdown", "Export the log as JSON", "Re-run a JSON file"];
      const missing = want.filter((w) => !items.includes(w));
      if (missing.length) fail(ctx, `the palette lacks ${JSON.stringify(missing)}`);
      else ok("the palette offers every new action");
      await page.keyboard.type("Export a replication");
      await page.keyboard.press("Enter");
    }
    await page.waitForSelector("#export-panel .export-list", { timeout: 60000 });
    const man = await api("GET", "/api/export/manifest");
    const shown = await page.evaluate(() => ({
      focus: document.activeElement?.id,
      inc: [...document.querySelectorAll("#export-panel .export-list:not(.export-out) code")].map((c) => c.textContent),
      exc: [...document.querySelectorAll("#export-panel .export-out li")].map((li) => li.textContent),
    }));
    if (shown.focus !== "export-title") fail(ctx, `the export sheet opened with focus on ${shown.focus}`);
    if (JSON.stringify(shown.inc) !== JSON.stringify(man.included.map((x) => x.path))) fail(ctx, `included ${JSON.stringify(shown.inc)}`);
    else if (shown.exc.length !== man.excluded.length || shown.exc.some((t, i) => !t.endsWith(man.excluded[i].why))) fail(ctx, `excluded ${JSON.stringify(shown.exc)}`);
    else ok(`manifest as the server's: ${shown.inc.length} files in, ${shown.exc.length} left out with the reason`);
    await shot(page, ctx, "export");
    await act(page.locator("#export-panel .export-build"));
    await page.waitForSelector("#export-panel .export-download", { timeout: 300000 });
    const { file: zip, suggested: zipName } = await download(page, () => act(page.locator("#export-panel .export-download")), "export.zip");
    const names = zipNames(fs.readFileSync(zip));
    if (!names?.some((x) => /^[^/]+\/README\.md$/.test(x))) fail(ctx, `the zip ${zipName} holds no README.md: ${JSON.stringify(names?.slice(0, 10))}`);
    else ok(`the zip ${zipName} holds README.md and ${names.length - 1} other files`);
    const toastText = await page.locator(".toast").last().innerText().catch(() => "");
    if (!/Replication package built/.test(toastText)) fail(ctx, `toast "${toastText}"`);
    await page.locator("#export-panel .export-download").scrollIntoViewIfNeeded();
    await noSideways(page, ctx, "the export sheet");
    await shot(page, ctx, "export-built");
    const exportText = await page.locator("#export-panel").innerText();

    // --- no causal word anywhere new ---------------------------------------------------------------------
    for (const [where, text] of [["card", cardText], ["every unit", everyText],
      ["curve", curveText], ["log", logText], ["export sheet", exportText], ["legend", legend]]) {
      const word = causal(text);
      if (word) fail(ctx, `a causal word in the ${where}: "${word}"`);
    }
    ok("no causal word in the new screens");

    // Esc closes the export sheet.
    await page.locator("#export-panel .export-build").focus();
    await page.keyboard.press("Escape");
    if (await page.locator("#export-panel").count()) fail(ctx, "Esc did not close the export sheet");

    // Every check in the registry is found by its words (PLAN_1_0 0.2): "moran" finds three; one chosen is asked.
    if (!phone) {
      await page.keyboard.press("Control+k");
      const input = page.locator("dialog.palette[open] .palette-search input");
      await input.fill("moran");
      const moran = await page.locator(".palette-item", { hasText: "Residual correlogram" }).first().waitFor({ timeout: 10000 })
        .then(() => page.locator(".palette-item .palette-label").allTextContents(), () => []);
      if (!["LM tests for lag and error", "Residual correlogram", "Where the residuals cluster (local Moran)"].every((w) => moran.includes(w))) fail(ctx, `"moran" finds ${JSON.stringify(moran)}`);
      else ok(`"moran" finds ${JSON.stringify(moran)}`);
      await input.fill("residual correlogram");
      await page.keyboard.press("Enter");
      await page.waitForFunction(() => document.querySelector("[data-host=cj] .plate-all[open] [data-check=correlogram] .cj-table"), null, { timeout: 60000 })
        .then(() => ok("the palette's Residual correlogram opened All checks and asked it"), () => fail(ctx, "the palette's check asked nothing"));
    }
  } finally {
    if (errors.length) fail(ctx, `console errors: ${JSON.stringify(errors.slice(0, 10))}`);
    else ok("no console errors");
    await context.close();
  }
}

(async () => {
  try {
    await setup();
  } catch (e) {
    console.log(`setup failed: ${e.message}`);
    process.exit(1);
  }
  const browser = await launch({ gpu: true });
  let n = 0;
  try {
    contexts: for (const size of SIZES) {
      for (const theme of THEMES) {
        const ctx = `${size.name}-${theme}`;
        try {
          await within(size.name === "phone" ? phoneReader(browser, url, size, theme, ["test", "curve"], { ok, fail, outDir })
            : runOne(browser, size, theme, n++), CONTEXT_LIMIT_MS, () => `${ctx}, last step: ${lastStep}`);
        } catch (e) {
          fail(ctx, e.message.split("\n")[0]);
          if (e.message.startsWith("timed out")) break contexts;
        }
      }
    }
  } finally {
    await within(browser.close(), 15000, "closing the browser").catch((e) => console.log(`  ${e.message}`));
    fs.rmSync(downloads, { recursive: true, force: true });
  }
  console.log(`\n${failures.length ? `${failures.length} FAILURE(S)` : "all passed"}; screenshots in ${outDir}`);
  for (const f of failures) console.log(`  ${f}`);
  process.exit(failures.length ? 1 : 0);
})();
