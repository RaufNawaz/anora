// Browser check of the table composer and the paper's figures (PLAN_1_0 0.4, "Table composer and paper/labels.toml"),
// against a running Anora server serving a THROWAWAY COPY of a project (VERIFY_FIXTURE names its fixture,
// web/scripts/fixture.cjs; tools/ci/browser_checks.sh gives it a bare copy of the CI project). Not part of the build.
//
//   node web/scripts/verify_paper.cjs <server url> <screenshot folder>
//
// Playwright is not a dependency of web/: point NODE_PATH at a node_modules that has it.
//
// Setup, through the API: imports the fixture's values, outcome and first extra dataset, runs test A (outcome on
// values, the extra as a control) and test B (outcome on log values). Then at 1400 x 900, light and dark, in Paper
// outputs:
//   every output offered has one Export and one Copy, each with an aria-label;
//   with A and B ticked, Summary statistics is not offered and "Not offered" names it; with A alone it is offered;
//   the composer lists the table's rows; a label typed for the explanatory variable is in the live LaTeX preview and
//   in paper/labels.toml (GET /api/paper/labels); the control moved up comes before it; the constant unticked is
//   gone from the preview and named in its note; the explanatory variable's box cannot be unticked;
//   Copy puts the LaTeX on the clipboard; Export's "LaTeX document" compiles alone as far as a machine without LaTeX
//   can tell: \documentclass, booktabs declared, environments balanced, every tabular row as wide as its column spec;
//   the coefficient plot's SVG names both tests' log ids in its <metadata>;
//   the map's figure sheet previews the figure at its true size and its PNG carries the log's last hash in a tEXt
//   chunk, its SVG in <metadata>; with a test's residuals on the map, the PNG names that test's log id as well;
//   a row moved in the composer with B alone ticked leaves A's table in the order saved for it;
//   paper/labels.toml changed through the API behind the open composer (another tab), then a row renamed in the page:
//   the save is refused (409), the composer says the labels changed elsewhere and were reloaded, shows the other
//   tab's label, and the file keeps the other tab's change, the page's rename not written; the same with B unticked
//   while that save waits (the PUT held): the composer ends on A's rows, not on A and B's.
//   the chain badge in the header says the log's lines and "not anchored" (or "anchored" after the first pass);
//   "Commit and record" commits the log (the copy is a git repository: browser_checks.sh makes it one) and the
//   badge then reads "anchored", the anchored event's commit the repository's HEAD; the e-mail link is a mailto: to
//   nobody naming the log's last hash, and opening it appends a "mail" anchor (the navigation itself is stopped).
// The labels are written back empty at the end of each pass. No console error, no sideways scroll. Exits 1 on any
// failure.
const launch = require("./launch.cjs");
const token = require("./token.cjs");
const fs = require("fs");
const path = require("path");

const [url, outDir] = process.argv.slice(2);
if (!url || !outDir) {
  console.error("usage: node verify_paper.cjs <server url> <screenshot folder>");
  process.exit(2);
}
fs.mkdirSync(outDir, { recursive: true });
const FX = require("./fixture.cjs");
const LEVEL = FX.level;
const BASEMAP_HOST = "tiles.openfreemap.org";
const THEMES = ["light", "dark"];
const failures = [];

function fail(ctx, msg) {
  failures.push(`${ctx}: ${msg}`);
  console.log(`  FAIL ${msg}`);
}
const ok = (msg) => console.log(`  ok   ${msg}`);

async function api(method, p, body, raw) {
  const r = await fetch(new URL(p, url), {
    method, body: raw ?? (body === undefined ? undefined : JSON.stringify(body)),
    headers: { ...(await token(url)), ...(raw || body === undefined ? {} : { "Content-Type": "application/json" }) },
  });
  const text = await r.text();
  if (!r.ok) throw new Error(`${method} ${p}: ${r.status} ${text}`);
  return text.startsWith("{") || text.startsWith("[") ? JSON.parse(text) : text;
}

async function importFixture(file, key, verdicts) {
  const have = await api("GET", "/api/datasets");
  if (have.some((d) => d.key === key && d.layer)) return;
  const pre = await api("POST", `/api/datasets?filename=${encodeURIComponent(path.basename(file))}`, undefined, fs.readFileSync(file));
  await api("POST", `/api/datasets/${key}/match`, { sha256: pre.sha256, filename: pre.filename, level: LEVEL, key_column: FX.key_column, by: "name" });
  if (verdicts.length) await api("PUT", `/api/datasets/${key}/verdicts`, { verdicts });
  const t = await api("POST", `/api/datasets/${key}/import`);
  if (!t.layer || t.failed) throw new Error(`${key}: not imported: ${JSON.stringify(t.checks)}`);
}

async function runTest(unit, statement, tf, c) {
  const spec = {
    statement, unit, y: { key: "test_outcome", tf: "none" }, x: [{ key: "test_value", tf, sign: "+" }], c, model: "ols",
    se: "hc1", fe: null, exposure: null, weights: "contig", k: 6, perms: 199, mperms: 199, seed: 20261226, places: null, composite: null,
  };
  const { job } = await api("POST", "/api/conjectures", spec);
  for (;;) {
    const j = await api("GET", `/api/jobs/${job}`);
    if (j.state === "failed") throw new Error(`test not run: ${j.error}`);
    if (j.state === "done") return String(j.result.id);
    await new Promise((r) => setTimeout(r, 500));
  }
}

let tests = [];
let control = null;
async function setup() {
  await importFixture(FX.values.file, FX.values.key, FX.verdicts ?? []);
  await importFixture(FX.outcome.file, FX.outcome.key, []);
  await importFixture(FX.extra[0].file, FX.extra[0].key, []);
  const v = await api("GET", "/api/variables");
  const unit = v.units.find((u) => u.level === LEVEL)?.key;
  control = FX.explore_x2;
  tests = [await runTest(unit, "Districts with higher test values have higher test outcomes", "none", [{ key: control, tf: "none" }]),
    await runTest(unit, "The same, on log test values", "log1p", [])];
  ok(`tests #${tests[0]} (with ${control} as a control) and #${tests[1]} run`);
}

/** The checks a LaTeX compiler would trip on, for a machine without one (tests/unit/test_paper_composer.py's). */
function latexProblems(tex) {
  const out = [];
  const body = tex.split("\n").filter((l) => !l.startsWith("%")).map((l) => l.split(" % ")[0]);
  const stack = [];
  for (const l of body) {
    for (const m of l.matchAll(/\\(begin|end)\{([a-z*]+)\}/g)) {
      if (m[1] === "begin") stack.push(m[2]);
      else if (stack.pop() !== m[2]) out.push(`\\end{${m[2]}} closes nothing open`);
    }
  }
  if (stack.length) out.push(`unclosed: ${stack.join(", ")}`);
  const spec = /\\begin\{tabular\}\{([lcr]+)\}/.exec(tex);
  if (!spec) return [...out, "no tabular"];
  const a = body.findIndex((l) => l.startsWith("\\begin{tabular}"));
  const b = body.indexOf("\\end{tabular}");
  for (const l of body.slice(a + 1, b)) {
    if (["\\toprule", "\\midrule", "\\bottomrule"].includes(l)) continue;
    const cells = l.replace(/ \\\\$/, "").split(/(?<!\\)&/);
    if (!l.endsWith(" \\\\") || cells.length !== spec[1].length) out.push(`row of ${cells.length} cells, ${spec[1].length} columns: ${l}`);
  }
  if (!tex.includes("\\documentclass") || !tex.includes("\\usepackage{booktabs}") || !tex.trimEnd().endsWith("\\end{document}")) out.push("not a whole document with booktabs");
  if (/siunitx|\\(num|SI)\{/.test(tex)) out.push("siunitx used");
  return out;
}

/** The tEXt chunks of a PNG, keyword to text. */
function pngText(buf) {
  const out = {};
  for (let i = 8; i + 8 <= buf.length;) {
    const n = buf.readUInt32BE(i);
    const type = buf.toString("latin1", i + 4, i + 8);
    if (type === "tEXt") {
      const s = buf.toString("latin1", i + 8, i + 8 + n);
      out[s.slice(0, s.indexOf("\0"))] = s.slice(s.indexOf("\0") + 1);
    }
    i += 12 + n;
  }
  return out;
}

async function download(page, click) {
  const [d] = await Promise.all([page.waitForEvent("download", { timeout: 60000 }), click()]);
  return { name: d.suggestedFilename(), bytes: fs.readFileSync(await d.path()) };
}

async function runOne(browser, theme) {
  const ctx = `desktop-${theme}`;
  console.log(`\n${ctx}`);
  const context = await browser.newContext({ viewport: { width: 1400, height: 900 }, colorScheme: theme, acceptDownloads: true });
  await context.grantPermissions(launch.clipboard, { origin: new URL(url).origin });   // the engine's (launch.cjs)
  const page = await context.newPage();
  const errors = [];
  page.on("console", (m) => { if (m.type() === "error" && !m.text().includes(BASEMAP_HOST)) errors.push(m.text()); });
  page.on("pageerror", (e) => errors.push(`pageerror: ${e.message}`));
  page.on("response", (r) => { if (r.status() >= 400 && !r.url().includes(BASEMAP_HOST)) errors.push(`HTTP ${r.status()} ${r.url()}`); });
  const [A, B] = tests;
  try {
    await page.goto(url, { waitUntil: "domcontentloaded" });
    await page.waitForSelector(".rail-item[data-section=paper]", { timeout: 60000 });
    if (!(await page.locator("#section-panel[data-section=paper]:not([hidden])").count())) await page.locator(".rail-item[data-section=paper]").click();
    await page.locator("[data-host=cj] .cj-views .cj-view", { hasText: /^Paper outputs$/ }).click();
    await page.waitForSelector("[data-host=cj] .paper");
    const part = (what) => page.locator(`[data-host=cj] .paper-${what}`);
    const tick = async (id, on) => {
      const box = page.locator(`[data-host=cj] .paper-tests input[value="${id}"]`);
      if ((await box.isChecked()) !== on) await box.click();
    };
    // Only this check's two tests ticked: a project may hold others, ticked for its own paper (the sample's).
    for (const id of await page.locator("[data-host=cj] .paper-tests input").evaluateAll((xs) => xs.map((x) => x.value))) {
      if (id !== A && id !== B) await tick(id, false);
    }
    await tick(A, true);
    await tick(B, true);

    // One Export and one Copy for each output offered, each named.
    const parts = await page.evaluate(() => [...document.querySelectorAll("[data-host=cj] section.paper-part")].filter((s) => s.querySelector(".paper-export")).map((s) => ({
      title: s.querySelector("h3")?.textContent,
      exports: s.querySelectorAll(".paper-export > summary").length, copies: s.querySelectorAll(".paper-copy").length,
      named: [...s.querySelectorAll(".paper-export > summary, .paper-copy")].every((b) => (b.getAttribute("aria-label") ?? "").length > 8),
    })));
    const bad = parts.filter((p) => p.exports !== 1 || p.copies !== 1 || !p.named);
    if (!parts.length || bad.length) fail(ctx, `Export and Copy: ${JSON.stringify(bad.length ? bad : parts)}`);
    else ok(`${parts.length} outputs, each with one Export and one Copy, each with an aria-label`);

    // Only what the ticked tests allow.
    const more = async () => {
      const d = page.locator("[data-host=cj] details.paper-more");
      if (!(await d.evaluate((x) => x.open).catch(() => true))) await d.locator("summary").click();
      return d.innerText().catch(() => "");
    };
    if (await part("sumstats").count()) fail(ctx, "Summary statistics offered with two tests ticked");
    else if (!/Summary statistics: tick exactly one test/.test(await more())) fail(ctx, `"Not offered" does not name Summary statistics: ${await more()}`);
    else ok("with two tests ticked, Summary statistics is not offered, and \"Not offered\" says what it needs");
    await tick(B, false);
    await part("sumstats").waitFor({ timeout: 10000 }).then(() => ok("with one test ticked, Summary statistics is offered"))
      .catch(() => fail(ctx, "Summary statistics not offered for one OLS test"));
    await tick(B, true);
    await page.waitForFunction((n) => document.querySelectorAll("[data-host=cj] .composer-row").length === n, 4, { timeout: 15000 }).catch(() => {});

    // The composer and its live preview.
    const pre = part("table").locator("pre");
    const preview = async (want) => {
      await page.waitForFunction(([w]) => (document.querySelector("[data-host=cj] .paper-table pre")?.textContent ?? "").includes(w), [want], { timeout: 15000 }).catch(() => {});
      return pre.innerText();
    };
    const rows = () => page.evaluate(() => [...document.querySelectorAll("[data-host=cj] .composer-row")].map((r) => r.dataset.term));
    const got = await rows();
    if (!got.includes("test_value") || !got.includes(control) || !got.includes("constant")) fail(ctx, `composer rows: ${JSON.stringify(got)}`);
    else ok(`the composer lists ${got.length} rows: ${got.join(", ")}`);
    const label = "Test value (made up & 100%)";
    const input = part("table").locator(".composer-row[data-term=test_value] input.composer-label");
    await input.fill(label);
    await input.press("Enter");
    let tex = await preview("Test value (made up \\& 100\\%)");
    const file = await api("GET", "/api/paper/labels");
    if (!tex.includes("Test value (made up \\& 100\\%)")) fail(ctx, `the label is not in the preview: ${tex.slice(0, 400)}`);
    else if (file.labels?.test_value !== label) fail(ctx, `paper/labels.toml: ${JSON.stringify(file)}`);
    else ok("a label typed is in the live LaTeX preview, escaped, and in paper/labels.toml");
    const xBox = part("table").locator(".composer-row[data-term=test_value] input[type=checkbox]");
    if (!(await xBox.isDisabled())) fail(ctx, "the explanatory variable's row can be left out");
    else ok("the explanatory variable's row cannot be left out");
    // Up one row at a time, to the top (the explanatory variables come first until moved).
    for (let k = 0; k < 4 && (await rows())[0] !== control; k++) {
      await part("table").locator(`.composer-row[data-term="${control}"] button[aria-label^="Move"][aria-label$="up"]`).click();
      await page.waitForTimeout(300);
    }
    await page.waitForFunction(() => !document.querySelector("[data-host=cj] .paper-table .paper-out[aria-busy=true]"), null, { timeout: 15000 }).catch(() => {});
    await page.waitForTimeout(500);
    tex = await pre.innerText();
    const at = (s) => tex.split("\n").findIndex((l) => l.startsWith(s));
    if (!((await rows())[0] === control && at(control) > 0 && at(control) < at("Test value"))) fail(ctx, `the control moved up: ${JSON.stringify(await rows())}; ${tex.slice(0, 600)}`);
    // One paper/labels.toml serves every table: a row moved with B alone ticked keeps A's order.
    await tick(A, false);
    await page.waitForFunction(() => document.querySelectorAll("[data-host=cj] .composer-row").length === 2, null, { timeout: 15000 }).catch(() => {});
    await part("table").locator(`.composer-row[data-term=constant] button[aria-label^="Move"][aria-label$="up"]`).click();
    for (let k = 0; k < 30 && (await rows())[0] !== "constant"; k++) await page.waitForTimeout(200);
    await page.waitForTimeout(500);
    const amd = String(await api("GET", `/api/paper/table?ids=${A}&format=md`)).split("\n");
    const line = (s) => amd.findIndex((l) => l.startsWith(`| ${s}`));
    if ((await rows())[0] !== "constant") fail(ctx, `B's constant moved up: ${JSON.stringify(await rows())}`);
    else if (!(line(control) > 0 && line(control) < line("Test value") && line("Test value") < line("Constant"))) fail(ctx, `A's table after B's row moved: ${amd.join(" / ").slice(0, 600)}`);
    else ok("a row moved with B alone ticked leaves A's table in the order saved for it");
    await tick(A, true);
    await page.waitForFunction((n) => document.querySelectorAll("[data-host=cj] .composer-row").length === n, 4, { timeout: 15000 }).catch(() => {});
    await part("table").locator(".composer-row[data-term=constant] input[type=checkbox]").uncheck();
    tex = await preview("Rows left out of this table: Constant");
    if (tex.split("\n").some((l) => l.startsWith("Constant &"))) fail(ctx, "the constant is still in the preview");
    else if (!tex.includes("Rows left out of this table: Constant")) fail(ctx, "no note naming the constant left out");
    else ok("the control moved up, the constant left out of the table and named in its note");

    // Copy and Export.
    await part("table").locator(".paper-copy").click();
    const clip = await page.evaluate(() => navigator.clipboard.readText()).catch((e) => `unreadable: ${e.message}`);
    if (!clip.includes("\\toprule") || !clip.includes("Test value")) fail(ctx, `the clipboard: ${clip.slice(0, 200)}`);
    else ok("Copy puts the table's LaTeX on the clipboard");
    await part("table").locator("details.paper-export > summary").click();
    const doc = await download(page, () => part("table").locator(".paper-download[data-format=texdoc]").click());
    const problems = latexProblems(doc.bytes.toString("utf8"));
    if (problems.length) fail(ctx, `${doc.name}: ${problems.join("; ")}`);
    else ok(`${doc.name}: a whole document, booktabs declared, environments balanced, rows as wide as the columns`);
    await page.screenshot({ path: path.join(outDir, `paper-${ctx}-composer.png`) });

    await part("coefplot").locator("details.paper-export > summary").click();
    const svg = (await download(page, () => part("coefplot").locator(".paper-download[data-format=svg]").click())).bytes.toString("utf8");
    const meta = /<metadata id="anora-log">([^<]*)<\/metadata>/.exec(svg)?.[1] ?? "";
    if (!meta.includes(`test ${A}, log line SHA-256 `) || !meta.includes(`test ${B}, log line SHA-256 `)) fail(ctx, `coefficient plot metadata: ${meta || svg.slice(0, 300)}`);
    else ok("the coefficient plot's SVG names both tests' log ids and hashes in its metadata");
    const noSide = await page.evaluate(() => document.scrollingElement.scrollWidth <= document.scrollingElement.clientWidth);
    if (!noSide) fail(ctx, "the page scrolls sideways");

    // Changed elsewhere: another tab's save behind the open composer is not undone by the composer's next change.
    const seen = await api("GET", "/api/paper/labels");
    const elsewhere = "Changed in another tab";
    await api("PUT", "/api/paper/labels", { labels: { ...seen.labels, [control]: elsewhere }, order: seen.order, omit: seen.omit, base_sha256: seen.file_sha256 });
    const outside = await api("GET", "/api/paper/labels");
    const nErr = errors.length;
    await input.fill("Renamed in the page");
    await input.press("Enter");
    const said409 = await part("table").locator(".composer .failure").innerText({ timeout: 15000 }).catch(() => "");
    const shown = await part("table").locator(`.composer-row[data-term="${control}"] input.composer-label`).inputValue().catch(() => "");
    const now = await api("GET", "/api/paper/labels");
    errors.push(...errors.splice(nErr).filter((e) => !/\b409\b/.test(e)));   // the refused save's 409 is expected
    if (!/labels changed elsewhere.*reloaded; your last change was not saved/.test(said409)) fail(ctx, `no conflict message: "${said409}"`);
    else if (now.file_sha256 !== outside.file_sha256 || now.labels[control] !== elsewhere || now.labels.test_value !== label) fail(ctx, `the other tab's change: ${JSON.stringify(now)}`);
    else if (shown !== elsewhere) fail(ctx, `the composer was not reloaded: ${control}'s label box reads "${shown}"`);
    else ok(`a rename over labels changed elsewhere is refused: "${said409}"; the other tab's label kept and shown`);
    // The same refusal while B is unticked under the held save: the composer ends on A's rows, not on A and B's.
    await api("PUT", "/api/paper/labels", { labels: { ...now.labels, [control]: `${elsewhere} again` }, order: now.order, omit: now.omit, base_sha256: now.file_sha256 });
    let release, held;
    const reached = new Promise((r) => { held = r; });
    const go = new Promise((r) => { release = r; });
    await page.route("**/api/paper/labels**", async (r) => {
      if (r.request().method() === "PUT") { held(); await go; }
      await r.continue();
    });
    const nErr2 = errors.length;
    await input.fill("Renamed while unticking");
    await input.press("Enter");
    await reached;
    await tick(B, false);
    release();
    const aRows = (await api("GET", `/api/paper/labels?ids=${A}`)).terms.map((t) => t.term);
    await page.waitForFunction((w) => JSON.stringify([...document.querySelectorAll("[data-host=cj] .composer-row")].map((r) => r.dataset.term)) === w,
      JSON.stringify(aRows), { timeout: 15000 }).catch(() => {});
    const said2 = await part("table").locator(".composer .failure").innerText({ timeout: 15000 }).catch(() => "");
    await page.unroute("**/api/paper/labels**");
    errors.push(...errors.splice(nErr2).filter((e) => !/\b409\b/.test(e)));
    const after2 = await api("GET", "/api/paper/labels");
    if (!/labels changed elsewhere/.test(said2)) fail(ctx, `no conflict message with B unticked: "${said2}"`);
    else if (JSON.stringify(await rows()) !== JSON.stringify(aRows)) fail(ctx, `the composer's rows after B was unticked under a refused save: ${JSON.stringify(await rows())}, A's: ${JSON.stringify(aRows)}`);
    else if (after2.labels[control] !== `${elsewhere} again`) fail(ctx, `the other tab's second change: ${JSON.stringify(after2)}`);
    else ok("a test unticked while a refused save waits: the composer shows the rows of the tests ticked now");
    await tick(B, true);
    await page.waitForFunction((n) => document.querySelectorAll("[data-host=cj] .composer-row").length === n, 4, { timeout: 15000 }).catch(() => {});
    await api("PUT", "/api/paper/labels", { labels: {}, order: [], omit: [], base_sha256: after2.file_sha256 });

    // The chain badge: Commit and record, and the e-mail link.
    await page.locator("[data-host=cj] .sheet-head button[aria-label='Close this section']").click().catch(() => {});
    const badge = page.locator(".actions details.chain-badge");
    const before = await api("GET", "/api/paper/anchor");
    const name = await badge.locator("summary").getAttribute("aria-label");
    if (!name?.includes(`${before.lines} lines`) || !name.includes(before.anchors.length ? "anchored to line" : "not anchored")) fail(ctx, `the chain badge: ${name}`);
    else ok(`the chain badge: "${name}"`);
    await badge.locator("summary").click();
    await badge.locator(".chain-commit").click();
    await badge.locator(".chain-said").waitFor({ timeout: 30000 });
    const said = await badge.locator(".chain-said").innerText();
    const after = await api("GET", "/api/paper/anchor");
    const ev = after.anchors.at(-1);
    if (!ev || ev.how !== "git" || ev.anchor !== before.last || ev.lines !== before.lines || !/^Recorded: /.test(said)) fail(ctx, `Commit and record: ${said}; ${JSON.stringify(ev)}`);
    else ok(`Commit and record: ${said}`);
    if (!/anchored/.test((await badge.locator("summary").getAttribute("aria-label")) ?? "")) fail(ctx, "the badge does not read anchored");
    const href = await badge.locator(".chain-mail").getAttribute("href");
    const q = new URL(href).searchParams;
    if (!href.startsWith("mailto:?") || !q.get("body")?.includes(after.last)) fail(ctx, `the e-mail link: ${href.slice(0, 200)}`);
    else ok("the e-mail link is a mailto: to nobody, its body naming the log's last hash");
    await badge.locator(".chain-mail").evaluate((a) => a.addEventListener("click", (e) => e.preventDefault(), { capture: true }));
    await badge.locator(".chain-mail").click();
    await page.waitForFunction(() => /e-mail draft/.test(document.querySelector(".chain-said")?.textContent ?? ""), null, { timeout: 15000 }).catch(() => {});
    const mailed = (await api("GET", "/api/paper/anchor")).anchors.at(-1);
    if (!mailed || mailed.how !== "mail" || mailed.anchor !== after.last) fail(ctx, `the e-mail anchor: ${JSON.stringify(mailed)}`);
    else ok("opening the e-mail link appended a mail anchor of the log's last hash");
    await page.screenshot({ path: path.join(outDir, `paper-${ctx}-chain.png`) });
    await badge.locator("summary").click();

    // The map's figure: true size, and the log's last hash in its metadata.
    const last = (await api("GET", "/api/analyses")).chain?.last;
    await page.locator(`.level-btn:has-text("${FX.unit_label}"), .level-btn:has-text("${FX.unit}")`).first().click().catch(() => {});
    await page.locator(".map-tool", { hasText: "Figure" }).click();
    await page.waitForSelector(".figure-sheet");
    await page.locator(".figure-sheet .figure-preview").click();
    const img = page.locator(".figure-true img");
    await img.waitFor({ timeout: 60000 }).catch(() => {});
    const w = await img.evaluate((i) => i.getBoundingClientRect().width).catch(() => 0);
    const size = await page.locator(".figure-size").innerText();
    const inches = Number(/([\d.]+) in wide/.exec(size)?.[1]);
    if (!inches || Math.abs(w - inches * 96) > 1) fail(ctx, `the preview is ${w} px wide; the figure is ${inches} in (${inches * 96} px)`);
    else ok(`the figure previewed at its true size: ${inches} in, ${Math.round(w)} CSS px`);
    const png = await download(page, () => page.locator(".figure-sheet .figure-go").click());
    const text = pngText(png.bytes);
    if (!last || !(text.Comment ?? "").includes(`last line SHA-256 ${last}`)) fail(ctx, `${png.name} tEXt: ${JSON.stringify(text)}; log's last hash ${last}`);
    else ok(`${png.name} names the log's last hash in its tEXt Comment`);
    const svgChoice = page.locator(".figure-sheet input[name=fig-format][value=svg]");
    if (await svgChoice.isEnabled()) {
      await svgChoice.check();
      const fsvg = (await download(page, () => page.locator(".figure-sheet .figure-go").click())).bytes.toString("utf8");
      if (!fsvg.includes(`<metadata id="anora-log">`) || !fsvg.includes(last)) fail(ctx, `the map's SVG metadata: ${fsvg.slice(0, 300)}`);
      else ok("the map's SVG names the log's last hash in its metadata");
    } else ok("the map shows hexagons: its SVG is not offered (PNG only)");
    // With a test's residuals on the map, its figure names that test's log id too.
    await page.locator(".figure-sheet button[aria-label='Close the figure sheet']").click();
    await page.keyboard.press("Control+k");
    await page.waitForSelector("dialog.palette[open]");
    await page.keyboard.type("Residual map");
    await page.keyboard.press("Enter");
    await page.waitForFunction(() => window.__anoraMapDebug?.state().choropleth?.palette === "div", null, { timeout: 30000 })
      .catch(() => fail(ctx, "the residual map never reached the map"));
    await page.locator("[data-host=cj] .sheet-head button[aria-label='Close this section']").click().catch(() => {});
    await page.locator(".map-tool", { hasText: "Figure" }).click();
    await page.waitForSelector(".figure-sheet");
    await page.locator(".figure-sheet input[name=fig-format][value=png]").check().catch(() => {});
    const rtext = pngText((await download(page, () => page.locator(".figure-sheet .figure-go").click())).bytes).Comment ?? "";
    if (!rtext.includes(`test ${B}; `) && !rtext.includes(`test ${A}; `)) fail(ctx, `the residual map's PNG tEXt: ${rtext}`);
    else ok(`the residual map's figure names its test's log id: ${rtext}`);
  } finally {
    // The browser's own line for the refused save's 409 names no address and may come after the step; any other
    // 409 is still in errors as "HTTP 409 <address>".
    errors.splice(0, errors.length, ...errors.filter((e) => !/^Failed to load resource: .* 409 \(Conflict\)$/.test(e)));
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
  try {
    for (const theme of THEMES) {
      try {
        await runOne(browser, theme);
      } catch (e) {
        fail(`desktop-${theme}`, e.message.split("\n")[0]);
      }
    }
  } finally {
    await browser.close();
  }
  console.log(`\n${failures.length ? `${failures.length} FAILURE(S)` : "all passed"}; screenshots in ${outDir}`);
  for (const f of failures) console.log(`  ${f}`);
  process.exit(failures.length ? 1 : 0);
})();
