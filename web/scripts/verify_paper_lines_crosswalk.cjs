// Browser check of the paper outputs, lines and boundary years, against a running Anora server
// serving a THROWAWAY COPY of a Pakistan (OCHA) project: it imports made-up datasets, runs tests,
// builds a crosswalk and bridges a table. Never point it at projects/pak-ocha itself. Not part of the build.
//
//   node web/scripts/verify_paper_lines_crosswalk.cjs <server url> <screenshot folder> [label]
//
// Playwright is not a dependency of web/: point NODE_PATH at a node_modules that has it, e.g.
//   NODE_PATH=tools/goldens/node_modules node web/scripts/verify_paper_lines_crosswalk.cjs http://127.0.0.1:8801/ /tmp/shots
//
// Setup, through the API (as verify_conjecture.cjs): imports its two made-up fixtures, runs two tests
// and hides the second. Writes "old districts" derived at run time from /api/levels/2/geometry (the
// districts of Azad Kashmir, Bagh and Haveli merged into one). Then at 1400x900 and 390x844 (a touch
// screen), light and dark:
//   Paper: opens Paper from the rail (Paper outputs); the tests listed with the hidden one marked; stars off and
//     said so (under "Table options"); the table and the methods paragraph shown at once (Markdown, rendered);
//     previews the table as LaTeX (\toprule) and Markdown (rendered, the test id in it); the write step offers
//     main.tex and says whether TeX is installed; the export for submission is offered; under "More outputs"
//     downloads it as LaTeX, Markdown and Word (a zip holding word/document.xml); the appendix has
//     the disclosure sentence; the methods paragraph names the boundary source and lists where each
//     sentence comes from; numbers.tex and .csv download.
//   Lines: adds fixtures/test_lines.geojson (three made-up lines across Pakistani districts) with
//     density, distance and a 2 km buffer; every check passes (conservation, length scale, outside);
//     its column is in the Data picker and is drawn on the map.
//   Boundary years (from the command palette on a desktop, the data sheet's Boundary years tab on a phone): builds the
//     crosswalk, sees the counts by kind as the server's, the changed units, the checks, the kinds on
//     the map with their legend; bridges fixtures/test_old_values.csv (by name, one misspelt key
//     confirmed one by one), imports it, sees the landed share, and draws a bridged column.
// No console error, no sideways scroll. Exits 1 on any failure.
const { chromium } = require("playwright");
const fs = require("fs");
const path = require("path");

/** Open a section from the rail unless it is open already (an address with view= opens it on load, and a click
 * on the open section's item would close it). */
async function openSection(page, act, id) {
  await page.waitForSelector(`.rail-item[data-section=${id}]`, { timeout: 60000 });
  if (!(await page.locator(`#section-panel[data-section=${id}]:not([hidden])`).count())) await act(page.locator(`.rail-item[data-section=${id}]`));
}

const [url, outDir, label = "plc"] = process.argv.slice(2);
if (!url || !outDir) {
  console.error("usage: node verify_paper_lines_crosswalk.cjs <server url> <screenshot folder> [label]");
  process.exit(2);
}
fs.mkdirSync(outDir, { recursive: true });

const FIX1 = path.join(__dirname, "fixtures", "pak_districts_test_values.csv");
const FIX2 = path.join(__dirname, "fixtures", "test_conjecture_values.csv");
const LINES = path.join(__dirname, "fixtures", "test_lines.geojson");
const OLD_VALUES = path.join(__dirname, "fixtures", "test_old_values.csv");
const OLD = path.join(outDir, "old_districts.geojson");
const LEVEL = 2;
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

// --- setup, through the API ---------------------------------------------------------------------

async function api(method, p, body, raw) {
  const r = await fetch(new URL(p, url), {
    method, body: raw ?? (body === undefined ? undefined : JSON.stringify(body)),
    headers: { "X-Anora": "1", ...(raw || body === undefined ? {} : { "Content-Type": "application/json" }) },
  });
  const text = await r.text();
  if (!r.ok) throw new Error(`${method} ${p}: ${r.status} ${text}`);
  return JSON.parse(text);
}

async function importFixture(file, key, verdicts) {
  const have = await api("GET", "/api/datasets");
  if (have.some((d) => d.key === key && d.layer)) return ok(`${key}: already imported`);
  const pre = await api("POST", `/api/datasets?filename=${encodeURIComponent(path.basename(file))}`, undefined, fs.readFileSync(file));
  await api("POST", `/api/datasets/${key}/match`, { sha256: pre.sha256, filename: pre.filename, level: LEVEL, key_column: "district", by: "name" });
  if (verdicts.length) await api("PUT", `/api/datasets/${key}/verdicts`, { verdicts });
  const t = await api("POST", `/api/datasets/${key}/import`);
  if (!t.layer || t.failed) throw new Error(`${key}: not imported: ${JSON.stringify(t.checks)}`);
  ok(`${key}: imported (${t.rows.length} keys)`);
}

async function runTest(unit, statement, tf) {
  const spec = {
    statement, unit, y: { key: "test_outcome", tf: "none" }, x: [{ key: "test_value", tf, sign: "+" }], c: [], model: "ols",
    se: "hc1", fe: null, exposure: null, weights: "contig", k: 6, perms: 2000, mperms: 999, seed: 20261030, places: null, composite: null,
  };
  const { job } = await api("POST", "/api/conjectures", spec);
  for (;;) {
    const j = await api("GET", `/api/jobs/${job}`);
    if (j.state === "failed") throw new Error(`test not run: ${j.error}`);
    if (j.state === "done") return j.result.id;
    await new Promise((r) => setTimeout(r, 600));
  }
}

let tests = [];
async function setup() {
  await importFixture(FIX1, "pak_districts_test_values", [
    { source_key: "Muzafarabad", source_parent: "", unit_id: "PK107" },
    { source_key: "Nowhere Test Place", source_parent: "", unit_id: null },
  ]);
  await importFixture(FIX2, "test_conjecture_values", []);
  const v = await api("GET", "/api/variables");
  const unit = v.units.find((u) => u.level === LEVEL)?.key;
  if (!unit) throw new Error(`no unit of analysis at level ${LEVEL}`);
  const a = await runTest(unit, "Districts with higher test values have higher test outcomes", "none");
  const b = await runTest(unit, "The same, on log test values", "log1p");
  await api("POST", `/api/analyses/${b}/hide`, { hidden: true });
  tests = [String(a), String(b)];
  ok(`tests #${a} and #${b} run; #${b} hidden`);
  // The old districts: Azad Kashmir's, Bagh and Haveli merged, the others as they are.
  const fc = await api("GET", `/api/levels/${LEVEL}/geometry`);
  const keep = fc.features.filter((f) => f.properties.unit_id.startsWith("PK1"));
  const polys = (g) => (g.type === "Polygon" ? [g.coordinates] : g.coordinates);
  const merged = keep.filter((f) => ["PK101", "PK104"].includes(f.properties.unit_id));
  if (merged.length !== 2) throw new Error("no districts PK101 and PK104 in the frame");
  const features = [
    { type: "Feature", properties: { old_code: "OLD-BH", old_name: "Bagh-Haveli" }, geometry: { type: "MultiPolygon", coordinates: merged.flatMap((f) => polys(f.geometry)) } },
    ...keep.filter((f) => !merged.includes(f)).map((f) => ({ type: "Feature", properties: { old_code: `OLD-${f.properties.unit_id}`, old_name: f.properties.name }, geometry: f.geometry })),
  ];
  fs.writeFileSync(OLD, JSON.stringify({ type: "FeatureCollection", features }));
  ok(`${features.length} old districts written to ${OLD}`);
}

// --- helpers --------------------------------------------------------------------------------------

async function shot(page, ctx, name) {
  const file = path.join(outDir, `${label}-${ctx}-${name}.png`);
  await page.screenshot({ path: file });
  console.log(`  shot ${file}`);
}

async function noSideways(page, ctx, where) {
  const s = await page.evaluate(() => ({ sw: document.scrollingElement.scrollWidth, cw: document.scrollingElement.clientWidth }));
  if (s.sw > s.cw) fail(ctx, `${where}: the page scrolls sideways (${s.sw} > ${s.cw})`);
}

async function idle(page, ctx) {
  await page.waitForFunction(() => document.querySelector(".stage") && window.__anoraMapIdle, null, { timeout: 60000 })
    .catch(() => fail(ctx, "the map never appeared"));
  await page.waitForFunction(() => !document.querySelector(".pill-loading") && !document.querySelector(".stage[data-waiting]"), null, { timeout: 120000 })
    .catch(() => fail(ctx, "the pressed level still loading after 120 s"));
  const drawn = await within(page.evaluate(() => Promise.race([
    window.__anoraMapIdle(), new Promise((r) => setTimeout(() => r("not idle within 60 s"), 60000)),
  ])), 65000, "the page did not answer").catch((e) => e.message);
  if (drawn !== true) fail(ctx, `map not idle: ${drawn}`);
  await page.waitForTimeout(300);
}

/** A download started by `click`, read back as bytes. */
async function download(page, click) {
  const [d] = await Promise.all([page.waitForEvent("download", { timeout: 30000 }), click()]);
  return { name: d.suggestedFilename(), bytes: fs.readFileSync(await d.path()) };
}

const choropleth = (page) => page.evaluate(() => window.__anoraMapDebug?.state().choropleth ?? null);

async function checks(page) {
  return page.evaluate(() => [...document.querySelectorAll("[data-host=data] .imported .check")].map((c) => ({
    name: c.querySelector("h3")?.textContent, result: c.querySelector(".status span:last-child")?.textContent ?? "",
    measured: c.querySelector(".measured")?.textContent ?? "",
  })));
}

// --- one size and theme -----------------------------------------------------------------------------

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
    if ((m.location()?.url ?? "").includes(BASEMAP_HOST) || m.text().includes(BASEMAP_HOST)) return;
    errors.push(m.text());
  });
  page.on("pageerror", (e) => errors.push(`pageerror: ${e.message}`));
  page.on("requestfailed", (r) => { if (!r.url().includes(BASEMAP_HOST)) errors.push(`request failed: ${r.url()} ${r.failure()?.errorText}`); });
  page.on("response", (r) => { if (r.status() >= 400 && !r.url().includes(BASEMAP_HOST)) errors.push(`HTTP ${r.status()} ${r.url()}`); });
  const act = (locator) => (phone ? locator.tap() : locator.click());
  const [shown, hidden] = tests;

  try {
    await page.goto(url, { waitUntil: "domcontentloaded" });
    await page.waitForSelector(".rail-item", { timeout: 60000 });
    await idle(page, ctx);

    // --- paper ------------------------------------------------------------------------------------
    await openSection(page, act, "paper");
    await act(page.locator("[data-host=cj] .cj-views .cj-view", { hasText: /^Paper outputs$/ }));
    await page.waitForSelector("[data-host=cj] .paper");
    const part0 = (what) => page.locator(`[data-host=cj] .paper-${what}`);
    const list = await page.evaluate(() => [...document.querySelectorAll("[data-host=cj] .paper-tests li")].map((li) => ({
      id: li.querySelector("input")?.value, checked: li.querySelector("input")?.checked, hidden: !!li.querySelector(".tag"),
    })));
    const row = (id) => list.find((x) => x.id === id);
    if (!row(shown)?.checked || row(shown)?.hidden) fail(ctx, `test #${shown}: ${JSON.stringify(row(shown))}`);
    else if (!row(hidden)?.hidden || row(hidden)?.checked) fail(ctx, `hidden test #${hidden}: ${JSON.stringify(row(hidden))}; want marked hidden, not ticked`);
    else ok(`tests listed (${list.length}); #${hidden} marked hidden`);
    await part0("table").locator(".md table").waitFor({ timeout: 30000 });
    await part0("methods").locator(".md").waitFor({ timeout: 30000 });
    ok("the table and the methods paragraph are shown without a click");
    const mainTex = page.locator("[data-host=cj] .paper-start, [data-host=cj] .paper-open");
    await mainTex.first().waitFor({ timeout: 30000 }).catch(() => {});
    if (!(await mainTex.count())) fail(ctx, "no main.tex button");
    else if (!(await page.locator("[data-host=cj] .paper-export").count())) fail(ctx, "no export for submission");
    else ok("write (main.tex) and export for submission are offered");
    await act(page.locator("[data-host=cj] .paper-fold:not(.paper-more) > summary"));
    const stars = page.locator("[data-host=cj] input[name=paper-stars]");
    if (await stars.isChecked()) fail(ctx, "stars on by default");
    else if (!/Stars are off by default/.test(await page.locator("[data-host=cj] .paper-options").innerText())) fail(ctx, "no note that stars are off");
    else ok("stars off, and said so");

    const part = part0;
    await act(part("table").locator(".paper-preview", { hasText: "LaTeX" }));
    await part("table").locator("pre").waitFor({ timeout: 30000 });
    const tex = await part("table").locator("pre").innerText();
    if (!tex.includes("\\toprule")) fail(ctx, `table LaTeX preview: ${tex.slice(0, 200)}`);
    else ok("table previewed as LaTeX (\\toprule)");
    await act(part("table").locator(".paper-preview", { hasText: "Markdown" }));
    await part("table").locator(".md table").waitFor({ timeout: 30000 });
    const md = await part("table").locator(".md").innerText();
    if (!md.includes(shown)) fail(ctx, `table Markdown preview lacks #${shown}: ${md.slice(0, 300)}`);
    else ok("table previewed as Markdown, rendered as a table, with the test id");
    const files = {};
    for (const f of ["tex", "md", "docx"]) files[f] = await download(page, () => act(part("table").locator(`.paper-download[data-format=${f}]`)));
    const docx = files.docx.bytes;
    if (docx.subarray(0, 2).toString() !== "PK" || !docx.includes(Buffer.from("word/document.xml"))) fail(ctx, `${files.docx.name} is not a Word file`);
    else if (!files.tex.bytes.toString("utf8").includes("\\toprule")) fail(ctx, `${files.tex.name} has no \\toprule`);
    else if (!files.md.bytes.toString("utf8").includes(shown)) fail(ctx, `${files.md.name} lacks test #${shown}`);
    else ok(`table downloaded: ${Object.values(files).map((x) => `${x.name} (${x.bytes.length} bytes)`).join(", ")}`);

    await act(page.locator("[data-host=cj] .paper-more > summary"));
    await act(part("appendix").locator(".paper-preview", { hasText: "Markdown" }));
    await part("appendix").locator(".md").waitFor({ timeout: 30000 });
    const app = await part("appendix").locator(".md").innerText();
    if (!/We ran \d+ tests? of \d+ distinct/.test(app) || !app.includes(hidden)) fail(ctx, `appendix: ${app.slice(0, 300)}`);
    else ok("appendix: the disclosure sentence, the hidden test listed");
    const appx = await download(page, () => act(part("appendix").locator(".paper-download[data-format=docx]")));
    if (appx.bytes.subarray(0, 2).toString() !== "PK") fail(ctx, "the appendix .docx is not a zip");

    await part("methods").locator(".md").waitFor({ timeout: 30000 });
    const meth = await part("methods").locator(".md").innerText();
    const sources = await part("methods").locator(".md-list li").allInnerTexts();
    if (!/boundary file .* SHA-256/.test(meth) || !sources.includes("sources.tsv")) fail(ctx, `methods: ${meth.slice(0, 300)}; sources ${JSON.stringify(sources)}`);
    else ok(`methods: the boundary source, and where each of ${sources.length} sentences comes from`);
    if (!(await part("methods").locator(".paper-copy").count())) fail(ctx, "no copy button for the methods");
    for (const f of ["tex", "csv"]) {
      const d = await download(page, () => act(part("numbers").locator(`.paper-download[data-format=${f}]`)));
      if (!d.bytes.length || (f === "csv" && !d.bytes.toString("utf8").startsWith("macro,test"))) fail(ctx, `${d.name}: ${d.bytes.toString("utf8").slice(0, 100)}`);
      else ok(`${d.name} downloaded (${d.bytes.length} bytes)`);
    }
    await noSideways(page, ctx, "the paper view");
    await page.locator("[data-host=cj] .sheet-body").evaluate((b) => b.scrollTo({ top: 0 }));
    await shot(page, ctx, "paper-top");
    await part("table").scrollIntoViewIfNeeded();
    await shot(page, ctx, "paper");
    await part("methods").scrollIntoViewIfNeeded();
    await shot(page, ctx, "paper-methods");
    await act(page.locator("[data-host=cj] .sheet-head button[aria-label='Close this section']"));

    // --- lines --------------------------------------------------------------------------------------
    await openSection(page, act, "data");
    await act(page.locator("[data-host=data] .cj-view", { hasText: "Add data" }));
    await page.locator("[data-host=data] input[type=file]").first().setInputFiles(LINES);
    await page.waitForSelector("#lines-key", { timeout: 30000 });
    for (const [name, want] of [["lines-density", true], ["lines-distance", true], ["lines-buffer", false]]) {
      if ((await page.locator(`[data-host=data] input[name=${name}]`).isChecked()) !== want) fail(ctx, `${name} ticked: ${!want}`);
    }
    await act(page.locator("[data-host=data] input[name=lines-buffer]"));
    await page.locator("#lines-km").fill("2");
    await noSideways(page, ctx, "the lines form");
    await shot(page, ctx, "lines-form");
    await act(page.locator("[data-host=data] .data-form .btn-primary", { hasText: "Import" }));
    await page.waitForSelector("[data-host=data] .imported", { timeout: 120000 });
    const lc = await checks(page);
    const names = lc.map((c) => c.name.toLowerCase());
    const bad = lc.filter((c) => c.result !== "pass");
    if (bad.length || !names.some((x) => x.startsWith("conservation")) || !names.some((x) => x.includes("length scale")) || !names.includes("outside")) {
      fail(ctx, `lines checks: ${JSON.stringify(lc)}`);
    } else ok(`${lc.length} lines checks, all pass: ${lc.map((c) => c.name).join(", ")}`);
    await shot(page, ctx, "lines-checks");
    const option = await page.locator(".data-pick select option", { hasText: /test_lines_within_2km/ }).count();
    if (!option) fail(ctx, "test_lines_within_2km is not in the Data picker");
    await act(page.locator("[data-host=data] .imported .btn-primary", { hasText: "test_lines_km" }).first());
    await page.waitForFunction(() => window.__anoraMapDebug?.state().choropleth?.palette === "data", null, { timeout: 30000 }).catch(() => {});
    const lch = await choropleth(page);
    const level = await page.evaluate(() => document.querySelector(".level-btn[aria-pressed=true] .level-name")?.textContent);
    if (!lch || lch.palette !== "data" || !lch.counts.reduce((a, b) => a + b, 0)) fail(ctx, `the lines column not drawn: ${JSON.stringify(lch)}`);
    else ok(`test_lines_km drawn at level ${lch.level} (${level}): classes ${JSON.stringify(lch.counts)}`);

    // --- boundary years -----------------------------------------------------------------------------
    if (phone) {
      await act(page.locator("[data-host=data] .cj-view", { hasText: "Boundary years" }));
    } else {
      await page.keyboard.press("Control+k");
      await page.waitForSelector("dialog.palette[open]");
      const items = await page.evaluate(() => [...document.querySelectorAll(".palette-item .palette-label")].map((x) => x.textContent));
      const missing = ["Paper outputs", "Add lines", "Boundary years"].filter((x) => !items.includes(x));
      if (missing.length) fail(ctx, `the palette lacks ${JSON.stringify(missing)}`);
      else ok("the palette offers Paper outputs, Add lines and Boundary years");
      await page.keyboard.type("Boundary years");
      await page.keyboard.press("Enter");
    }
    await page.waitForSelector("[data-host=data] .xw", { timeout: 15000 });
    await page.locator("[data-host=data] .xw input[type=file][accept*=geojson]").setInputFiles(OLD);
    await page.waitForSelector("#xw-id", { timeout: 30000 });
    await page.locator("#xw-key").fill("old_districts");
    await page.locator("#xw-id").selectOption("old_code");
    await page.locator("#xw-name").selectOption("old_name");
    await page.locator("#xw-level").selectOption(String(LEVEL));
    await act(page.locator("[data-host=data] .xw .btn-primary", { hasText: "Build the crosswalk" }));
    await page.waitForSelector("[data-host=data] .kind-chips", { timeout: 120000 });
    const server = await api("GET", "/api/crosswalks/old_districts");
    const chips = await page.evaluate(() => Object.fromEntries([...document.querySelectorAll("[data-host=data] .kind-chip")].map((c) => [c.dataset.kind, Number(c.querySelector(".num").textContent.replace(/,/g, ""))])));
    if (JSON.stringify(chips) !== JSON.stringify(server.counts)) fail(ctx, `kinds ${JSON.stringify(chips)}; the server's ${JSON.stringify(server.counts)}`);
    else ok(`counts by kind, as the server's: ${JSON.stringify(chips)}`);
    const changed = await page.locator("[data-host=data] .xw-changed tbody").count();
    const wantChanged = new Set(server.rows.filter((r) => ["split", "merged", "redrawn"].includes(r.kind)).map((r) => r.old_id)).size;
    if (changed !== wantChanged) fail(ctx, `${changed} changed old units listed; the server has ${wantChanged}`);
    else ok(`${changed} split, merged or redrawn old units listed with their shares`);
    if (!(await page.locator("[data-host=data] .xw-summary .check").count())) fail(ctx, "the crosswalk's checks are not shown");
    await noSideways(page, ctx, "the crosswalk summary");
    await shot(page, ctx, "crosswalk");
    await act(page.locator("[data-host=data] .xw-summary .btn", { hasText: "Show the kinds on the map" }));
    await page.waitForFunction(() => window.__anoraMapDebug?.state().choropleth?.palette === "biv", null, { timeout: 30000 }).catch(() => {});
    const kch = await choropleth(page);
    const legend = await page.locator(".legend-kinds").count();
    if (!kch || kch.palette !== "biv" || kch.level !== LEVEL || !legend) fail(ctx, `the kinds on the map: ${JSON.stringify(kch)}, legend ${legend}`);
    else ok(`the kinds drawn at level ${LEVEL}: ${JSON.stringify(kch.counts)}, with a legend`);
    await idle(page, ctx);
    if (phone) {
      await act(page.locator("[data-host=data] .sheet-head button[aria-label='Close the data sheet']"));
      await page.waitForSelector("#section-panel", { state: "hidden" });
    }
    await shot(page, ctx, "crosswalk-map");
    if (phone) {
      await openSection(page, act, "data");
      await act(page.locator("[data-host=data] .cj-view", { hasText: "Boundary years" }));
      // A closed section keeps its place: the crosswalk is still open unless the section was started afresh.
      if (!(await page.locator("[data-host=data] .kind-chips").count())) await page.locator("[data-host=data] .xw-list .btn", { hasText: "old_districts" }).first().click();
      await page.waitForSelector("[data-host=data] .kind-chips", { timeout: 30000 });
    }

    // --- bridging ---------------------------------------------------------------------------------
    // Each context bridges its own copy, its columns renamed: two layers with one column name would
    // leave the project's variables ambiguous.
    const key = `old_values_${n}`;
    const table = path.join(outDir, `${key}.csv`);
    fs.writeFileSync(table, fs.readFileSync(OLD_VALUES, "utf8").replace("people,literacy", `people_${n},literacy_${n}`));
    await page.locator("[data-host=data] .xw input[type=file][accept='.csv,.dta']").setInputFiles(table);
    await page.waitForSelector("#br-keycol", { timeout: 30000 });
    await page.locator("#br-key").fill(key);
    await page.locator("#br-keycol").selectOption("old_district");
    await page.locator(`#br-role-people_${n}`).selectOption("extensive");
    await page.locator(`#br-role-literacy_${n}`).selectOption("intensive");
    await shot(page, ctx, "bridge-form");
    await act(page.locator("[data-host=data] .data-form .btn-primary", { hasText: "Match" }));
    await page.waitForSelector("[data-host=data] .match", { timeout: 60000 });
    if (await page.locator("[data-host=data]").getByText(/accept all|confirm all/i).count()) fail(ctx, "a bulk accept is offered");
    const importBtn = page.locator("[data-host=data] .match .btn-primary", { hasText: "Import" });
    if (!(await importBtn.isDisabled())) fail(ctx, "Import enabled with a key undecided");
    const pending = page.locator("[data-host=data] .match-row.is-pending", { hasText: "Jhelum Valey" });
    await act(pending.locator(".suggestion", { hasText: "Jhelum Valley" }));
    await page.waitForFunction(() => !document.querySelector("[data-host=data] .match .btn-primary")?.disabled, null, { timeout: 15000 })
      .then(() => ok("the misspelt old unit confirmed, one by one; Import enabled"), () => fail(ctx, "Import still disabled after the confirmation"));
    await shot(page, ctx, "bridge-match");
    await act(importBtn);
    await page.waitForSelector("[data-host=data] .imported", { timeout: 60000 });
    const bc = await checks(page);
    const landed = bc.find((c) => c.name.toLowerCase() === "landed");
    if (!landed || !/people_\d: [\d.]+% of the table's total lands/.test(landed.measured) || bc.some((c) => c.result === "FAIL")) fail(ctx, `bridged checks: ${JSON.stringify(bc)}`);
    else ok(`bridged: ${bc.length} checks, none FAIL; landed: ${landed.measured} (${landed.result})`);
    await shot(page, ctx, "bridge-checks");
    await act(page.locator("[data-host=data] .imported .btn-primary", { hasText: `people_${n}` }));
    await page.waitForFunction(() => window.__anoraMapDebug?.state().choropleth?.palette === "data", null, { timeout: 30000 }).catch(() => {});
    const bch = await choropleth(page);
    if (!bch || bch.level !== LEVEL || bch.counts.reduce((a, b) => a + b, 0) !== 5) fail(ctx, `the bridged column on the map: ${JSON.stringify(bch)}`);
    else ok(`the bridged column drawn at level ${LEVEL}: ${JSON.stringify(bch.counts)}`);
    await noSideways(page, ctx, "after bridging");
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
  const browser = await chromium.launch({ args: require("../../tools/perf/gpu_args.cjs") });
  let n = 0;
  try {
    contexts: for (const size of SIZES) {
      for (const theme of THEMES) {
        const ctx = `${size.name}-${theme}`;
        try {
          await within(runOne(browser, size, theme, n++), CONTEXT_LIMIT_MS, () => `${ctx}, last step: ${lastStep}`);
        } catch (e) {
          fail(ctx, e.message.split("\n")[0]);
          if (e.message.startsWith("timed out")) break contexts;
        }
      }
    }
  } finally {
    await within(browser.close(), 15000, "closing the browser").catch((e) => console.log(`  ${e.message}`));
  }
  console.log(`\n${failures.length ? `${failures.length} FAILURE(S)` : "all passed"}; screenshots in ${outDir}`);
  for (const f of failures) console.log(`  ${f}`);
  process.exit(failures.length ? 1 : 0);
})();
