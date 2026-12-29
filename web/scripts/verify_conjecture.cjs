// Browser check of "Test a conjecture", against a running Anora server serving a THROWAWAY COPY of a
// project: it imports two made-up datasets, runs tests (the log grows) and runs their code in R. VERIFY_FIXTURE names
// the project's fixture (web/scripts/fixture.cjs; by default a copy of Pakistan (OCHA), fixtures/pak-ocha.json).
// Never point it at projects/pak-ocha itself. Not part of the build.
//
//   node web/scripts/verify_conjecture.cjs <server url> <screenshot folder> [label]
//
// Playwright is not a dependency of web/: point NODE_PATH at a node_modules that has it, e.g.
//   NODE_PATH=tools/goldens/node_modules node web/scripts/verify_conjecture.cjs http://127.0.0.1:8801/ /tmp/shots
// The browser uses the real GPU (tools/perf/gpu_args.cjs), as verify.cjs does.
//
// Setup, through the API (as a program on this machine): imports the fixture's values CSV
// (made-up test values for its districts; the misspelt name confirmed, the unknown one left out)
// and its outcome CSV (a made-up outcome for the same districts), unless the copy
// has them already. Then at 1400x900, light and dark: opens
// Test from the rail, fills the form by keyboard (the statement, the outcome, the
// explanatory variable and its expected sign; the preamble one sentence, "Every run is logged and counted.", with the
// rest behind "Why"), sees the server's refusal while the sign is missing with what would make it possible,
// runs the test (answering the initials prompt first when this server's person was
// never asked, PLAN_1_0 A9), and reads the card: the hypothesis and the expected sign shown before the numbers,
// the booktabs table with its nine columns, the BH-adjusted p equal to the server's, the caveats
// section, and no causal word anywhere but the code; the code's tabs in the person's order (GET /api/user's langs, R
// first for an R-using co-author) with the first shown; opens the Stata, R and Python tabs (each
// starts "Test #<id> from Anora"); runs the test in R and sees "R agrees to 1e-6" (a skip, named in the last line, where
// /api/tools finds no Rscript; a failure where R is found but cannot run it); opens the log and
// finds every visible test with its BH-adjusted p equal to the server's. No console error, no
// sideways scroll. At 390x844 (a touch screen), light and dark, the phone is a reader (decision 12): a link to New test
// says it opens on a larger screen (reader.cjs), and Result on its bar shows the latest test's card, the hypothesis
// before the numbers, no causal word, no sideways scroll. Then (desktop, light) a test on the fixture's few units, too few for a p, run through the API: its card says that a test without a p joins no Benjamini-Hochberg family, and the log, beside its count of
// distinct hypotheses, how many tests join none. Exits 1 on any failure.
const launch = require("./launch.cjs");
const token = require("./token.cjs");
const { phoneReader } = require("./reader.cjs");
const fs = require("fs");
const path = require("path");

/** Open a section from the rail unless it is open already (an address with view= opens it on load, and a click
 * on the open section's item would close it). */
async function openSection(page, act, id) {
  await page.waitForSelector(`.rail-item[data-section=${id}]`, { timeout: 60000 });
  if (!(await page.locator(`#section-panel[data-section=${id}]:not([hidden])`).count())) await act(page.locator(`.rail-item[data-section=${id}]`));
}

const [url, outDir, label = "cj"] = process.argv.slice(2);
if (!url || !outDir) {
  console.error("usage: node verify_conjecture.cjs <server url> <screenshot folder> [label]");
  process.exit(2);
}
fs.mkdirSync(outDir, { recursive: true });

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
// A step left out, with its reason, only where this machine lacks what it needs (as the Python tests skip R): counted
// and named in the last line, never an ok.
const skipped = [];
function skip(ctx, msg) {
  skipped.push(`${ctx}: ${msg}`);
  console.log(`  skip ${msg}`);
}
function within(promise, ms, what) {
  let timer;
  return Promise.race([
    promise,
    new Promise((_, reject) => { timer = setTimeout(() => reject(new Error(`timed out after ${ms / 1000} s: ${typeof what === "function" ? what() : what}`)), ms); }),
  ]).finally(() => clearTimeout(timer));
}
const causal = (text) => text.replace(/fixed[ -]effects?/gi, "").match(CAUSAL)?.[0] ?? null;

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

async function setup() {
  await importFixture(FIX1, FX.values.key, FX.verdicts);
  await importFixture(FIX2, FX.outcome.key, []);
  const v = await api("GET", "/api/variables");
  for (const k of [X, Y]) if (!v.variables.some((x) => x.key === k)) throw new Error(`variable ${k} not in /api/variables`);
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

/** Rauf's decision 4 (PLAN_1_0 A9): a person never asked sees one field before the first test is logged, and nothing
 * is logged until it is answered: with VERIFY_INITIALS typed and Enter when that is set (start the server with
 * ANORA_SETTINGS_DIR on a throwaway folder, since the answer is written to user.json there), else "No initials",
 * which keeps the ids as they were. A person already asked sees no prompt. */
async function initials(page, ctx, user, logged) {
  const prompt = page.locator(".initials-prompt");
  if (user.asked) {
    await page.waitForTimeout(500);
    if (await prompt.count()) fail(ctx, "the initials prompt shown again, though the person was asked before");
    return;
  }
  if (!(await prompt.waitFor({ timeout: 15000 }).then(() => true, () => false))) return fail(ctx, "no initials prompt before the first test");
  ok("asked for initials before the first test is logged");
  if ((await api("GET", "/api/analyses")).entries.length !== logged) fail(ctx, "a test was logged before the initials were answered");
  const typed = process.env.VERIFY_INITIALS;
  if (typed) {
    await prompt.locator("input").fill(typed);
    await prompt.locator("input").press("Enter");
  } else await prompt.getByRole("button", { name: /No initials/ }).click();
  await prompt.waitFor({ state: "detached", timeout: 15000 }).catch(() => fail(ctx, "the initials prompt stayed after the answer"));
  const now = await api("GET", "/api/user");
  if (!now.asked || (typed && now.initials !== typed.toLowerCase())) fail(ctx, `/api/user after the answer: ${JSON.stringify(now)}`);
  else ok(`answered: ${now.initials ? `new ids take ${now.initials}` : "no initials"}`);
}

/** Choose an option of a focused <select> by keyboard: type the start of its text. */
async function typeSelect(page, selector, text) {
  await page.locator(selector).focus();
  await page.keyboard.type(text, { delay: 30 });
  await page.waitForTimeout(150);
}

async function runOne(browser, size, theme, n) {
  const ctx = `${size.name}-${theme}`;
  console.log(`\n${ctx}`);
  const phone = size.name === "phone";
  const context = await browser.newContext({
    viewport: { width: size.width, height: size.height }, colorScheme: theme, deviceScaleFactor: 1,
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
  const statement = `Districts with higher test values have higher test outcomes (${ctx})`;
  // Each context states another transform, so the log holds several distinct hypotheses.
  const tf = ["none", "log1p", "z", "log1p_z"][n % 4];

  try {
    await page.goto(url, { waitUntil: "domcontentloaded" });
    await page.waitForSelector(".rail-item", { timeout: 60000 });
    await noSideways(page, ctx, "on load");

    // --- the form, by keyboard -------------------------------------------------------------------
    await openSection(page, act, "test");
    await page.waitForSelector("[data-host=cj] .cj-form", { timeout: 60000 });
    const focus = await page.evaluate(() => document.activeElement?.id);
    if (focus !== "cj-title") fail(ctx, `opening Conjectures put focus on ${focus}, not the sheet's title`);
    else ok("Conjectures open; focus on its title");
    // The voice (VISION_1_0): one sentence before the first control, the rest behind "Why" (aria-expanded).
    const lead = async () => page.evaluate(() => {
      const p = document.querySelector("#cj-about");
      const b = p?.querySelector("button.why");
      const rest = b && document.getElementById(b.getAttribute("aria-controls"));
      return { text: p?.textContent.trim(), expanded: b?.getAttribute("aria-expanded"), shown: !!rest && !rest.hidden && rest.textContent };
    });
    const lead0 = await lead();
    await page.locator("#cj-about button.why").click();
    const lead1 = await lead();
    if (lead0.text !== "Every run is logged and counted. Why" || lead0.expanded !== "false" || lead0.shown) fail(ctx, `the preamble before Why: ${JSON.stringify(lead0)}`);
    else if (lead1.expanded !== "true" || !/Benjamini–Hochberg/.test(lead1.shown || "")) fail(ctx, `Why did not show the rest: ${JSON.stringify(lead1)}`);
    else ok(`the preamble: "${lead0.text}"; Why (aria-expanded) shows the rest`);
    await page.locator("#cj-statement").focus();
    await page.keyboard.type(statement);
    await typeSelect(page, "#cj-unit", FX.unit_label);
    await typeSelect(page, "#cj-y", Y);
    if ((await page.locator("[data-host=cj] .cj-row .cj-lab", { hasText: Y }).count()) !== 1) fail(ctx, "the outcome was not chosen by keyboard");
    await typeSelect(page, "#cj-add-x", X);
    if ((await page.locator("#cj-x-sign-0").count()) !== 1) fail(ctx, "the explanatory variable was not added by keyboard");
    // Before the sign: the server refuses, in the viewer's words, and nothing can be run.
    await page.waitForFunction(() => /an expected sign is missing\. Choose the expected sign of each explanatory variable\./.test(document.querySelector("#cj-validity")?.textContent ?? ""), null, { timeout: 15000 })
      .then(() => ok("the server's refusal shown with what would make it possible: an expected sign is missing. Choose the expected sign..."), () => fail(ctx, `no refusal before the sign: ${lastStep}`));
    if (!(await page.locator(".cj-form button[type=submit]").isDisabled())) fail(ctx, "Record and test enabled with no expected sign");
    await page.locator("#cj-x-sign-0").focus();
    await page.keyboard.press("ArrowDown");          // the first sign after the placeholder: "+ positive"
    const sign = await page.locator("#cj-x-sign-0").inputValue();
    if (sign !== "+") fail(ctx, `the sign is ${JSON.stringify(sign)}, want "+"`);
    if (tf !== "none") await typeSelect(page, "#cj-x-tf-0", { log1p: "log", z: "z-score", log1p_z: "z-score of log" }[tf]);
    const gotTf = await page.locator("#cj-x-tf-0").inputValue();
    if (gotTf !== tf) fail(ctx, `the transform is ${gotTf}, want ${tf}`);
    const submit = page.locator(".cj-form button[type=submit]");
    await page.waitForFunction(() => !document.querySelector(".cj-form button[type=submit]")?.disabled, null, { timeout: 15000 })
      .then(() => ok("the form is ready"), () => fail(ctx, `Record and test still disabled: ${lastStep}`));
    await noSideways(page, ctx, "the form");
    await shot(page, ctx, "form");

    // --- the run and the card ----------------------------------------------------------------------
    const user = await api("GET", "/api/user");
    const logged = (await api("GET", "/api/analyses")).entries.length;
    await submit.focus();
    await page.keyboard.press("Enter");
    await initials(page, ctx, user, logged);
    await page.waitForSelector("[data-host=cj] .offprint", { timeout: 180000 });
    const id = await page.evaluate(() => /Test #([a-z0-9]+-\d+|\d+)/i.exec(document.querySelector("#cj-title")?.textContent ?? "")?.[1] ?? null);
    ok(`test #${id} run and shown`);
    const who = await api("GET", "/api/user");
    if (!String(id).startsWith(`${who.initials ?? who.author}`)) fail(ctx, `test #${id} does not take ${who.initials ?? who.author}`);
    const server = (await api("GET", "/api/analyses")).entries.find((e) => String(e.id) === String(id));
    if (!server || server.error) return fail(ctx, `test #${id} not in the log, or not estimated: ${server?.error}`);
    const card = await page.evaluate(() => {
      const art = document.querySelector("[data-host=cj] .offprint");
      const hyp = art.querySelector(".cj-hypothesis");
      const table = art.querySelector(".cj-table");
      const clone = art.cloneNode(true);
      clone.querySelectorAll("pre").forEach((p) => p.remove());
      return {
        before: !!(hyp && table && hyp.compareDocumentPosition(table) & Node.DOCUMENT_POSITION_FOLLOWING),
        hyp: hyp?.innerText ?? "",
        heads: [...(table?.querySelectorAll("thead th") ?? [])].map((t) => t.textContent.trim()),
        rows: [...(table?.querySelectorAll("tbody th") ?? [])].map((t) => t.textContent.trim()),
        bh: table?.querySelector("tr.cj-x td:last-child")?.textContent.trim(),
        caveats: !!art.querySelector(".cj-caveats"),
        text: clone.innerText,
      };
    });
    if (!card.before) fail(ctx, "the hypothesis is not above the results table");
    else if (!card.hyp.includes(statement) || !/Expected sign[^\n]*test_value/.test(card.hyp) || !card.hyp.includes("+ (positive)")) fail(ctx, `hypothesis: ${card.hyp}`);
    else ok("the hypothesis and its expected sign come before the numbers");
    const want = ["Term", "Coef.", "SE", "95% CI", "p, robust", "Conley p", "Placebo p", "Headline p", "BH-adjusted"];
    if (JSON.stringify(card.heads) !== JSON.stringify(want)) fail(ctx, `table head ${JSON.stringify(card.heads)}`);
    else ok(`table: ${card.rows.join(" | ")}`);
    const bhWant = server.bh[1] === null ? "—" : server.bh[1] < 0.0001 ? "< 0.0001" : server.bh[1].toFixed(4);
    if (card.bh !== bhWant) fail(ctx, `BH-adjusted ${card.bh}, the server's ${bhWant}`);
    else ok(`BH-adjusted p ${card.bh}, as the server's`);
    if (!card.caveats) fail(ctx, "no caveats section under the result");
    const word = causal(card.text);
    if (word) fail(ctx, `a causal word on the card: "${word}"`);
    else ok("no causal word on the card");
    await noSideways(page, ctx, "the card");
    await shot(page, ctx, "card");

    // --- the code ----------------------------------------------------------------------------------
    // The languages in the person's order (GET /api/user's langs: R first for an R-using co-author), the first shown.
    const order = ((await api("GET", "/api/user")).langs ?? ["stata", "r", "python"]).map((l) => ({ stata: "Stata", r: "R", python: "Python" })[l]);
    await page.waitForFunction((n) => new RegExp(`Test #${n} from Anora`).test(document.querySelector("[data-host=cj] .cj-code pre")?.textContent ?? ""), id, { timeout: 30000 }).catch(() => undefined);
    const tabs = await page.locator("[data-host=cj] .cj-langs .cj-view").allInnerTexts();
    const first = await page.locator("[data-host=cj] .cj-langs .cj-view[aria-pressed=true]").innerText().catch(() => "none");
    if (tabs.join() !== order.join() || first !== order[0]) fail(ctx, `code tabs ${tabs.join(", ")} (${first} shown), the person's order ${order.join(", ")}`);
    else ok(`code tabs in the person's order: ${tabs.join(", ")}, ${first} shown first`);
    for (const name of ["Stata", "R", "Python"]) {
      const tab = page.locator("[data-host=cj] .cj-langs .cj-view", { hasText: new RegExp(`^${name}$`) });
      await tab.focus();
      await page.keyboard.press("Enter");
      await page.waitForFunction((n) => new RegExp(`Test #${n} from Anora`).test(document.querySelector("[data-host=cj] .cj-code pre")?.textContent ?? ""), id, { timeout: 30000 })
        .then(() => ok(`${name} code shown`), () => fail(ctx, `${name} code not shown`));
      if (name === "R") {
        await page.locator("[data-host=cj] .cj-code").scrollIntoViewIfNeeded();
        await shot(page, ctx, "code-r");
      }
    }
    const dl = await page.locator("[data-host=cj] .cj-code a[download]").getAttribute("href");
    if (dl !== `/api/analyses/${id}/code/python?download=1`) fail(ctx, `download link ${dl}`);

    // --- run it in R -------------------------------------------------------------------------------
    const runR = page.locator("[data-host=cj] .cj-run .btn", { hasText: /^Run in R$/ });
    const r = (await api("GET", "/api/tools")).r;
    if (!r.found) {
      skip(ctx, `R: Rscript not found: looked for ${r.looked.join(", ")}`);
    } else if (await runR.isDisabled()) {
      fail(ctx, `Run in R is disabled: ${await page.locator("[data-host=cj] .cj-run").nth(1).innerText()}`);
    } else {
      await act(runR);
      await page.waitForFunction(() => /R agrees to 1e-6/.test(document.querySelector("[data-host=cj] .cj-runs")?.textContent ?? ""), null, { timeout: 200000 })
        .then(() => ok("R agrees to 1e-6"), async () => fail(ctx, `R: ${await page.locator("[data-host=cj] .cj-runs").innerText()}`));
      await page.locator("[data-host=cj] .cj-agrees").first().scrollIntoViewIfNeeded();
      await shot(page, ctx, "run-r");
    }

    // --- the log -----------------------------------------------------------------------------------
    await act(page.locator("[data-host=cj] .cj-views .cj-view", { hasText: /^Log/ }));
    await page.waitForSelector("[data-host=cj] .cj-log-table");
    const all = await api("GET", "/api/analyses");
    const shown = await page.evaluate(() => [...document.querySelectorAll("[data-host=cj] .cj-log-table tbody")].map((b) => ({
      id: b.querySelector("th")?.textContent.match(/[a-z0-9]+-\d+|\d+/i)?.[0] ?? null,
      bh: [...b.querySelectorAll("td.cj-bh")].map((t) => t.textContent.trim()),
    })));
    const visible = all.entries.filter((e) => !e.cleared);
    let bad = 0;
    for (const e of visible) {
      const row = shown.find((r) => String(r.id) === String(e.id));
      const xs = e.error ? [] : e.terms.map((t, j) => [t, j]).filter(([t]) => t.role === "x");
      const wantBh = xs.map(([, j]) => (e.bh[j] === null ? "—" : e.bh[j] < 0.0001 ? "< 0.0001" : e.bh[j].toFixed(4)));
      if (!row || JSON.stringify(row.bh) !== JSON.stringify(wantBh)) bad++;
    }
    const m = await page.locator("[data-host=cj] .cj-m").innerText();
    if (bad || shown.length !== visible.length) fail(ctx, `log: ${shown.length} rows for ${visible.length} tests; ${bad} with a BH column unlike the server's`);
    else if (!m.startsWith(`${all.m} distinct`)) fail(ctx, `log says "${m}", the server ${all.m} hypotheses`);
    else ok(`log: ${shown.length} tests, BH over ${all.m} distinct hypotheses, as the server's`);
    if (size.name === "desktop" && theme === "dark") {
      // Hiding a test takes it off the list only: the family keeps it, and the list says so. The project may hold
      // hidden tests already (the sample hides one), so the list's count of hidden tests is what must move.
      const first = all.entries.find((e) => !e.cleared);
      const hidden0 = all.hidden;
      const hiddenIs = (n) => page.waitForFunction((n) => Number((document.querySelector("[data-host=cj] .cj-log-sum")?.textContent ?? "")
        .match(/(\d+) hidden, still counted/)?.[1] ?? 0) === n, n, { timeout: 15000 });
      await act(page.locator("[data-host=cj] .cj-log-actions .link", { hasText: /^Hide/ }).first());
      await hiddenIs(hidden0 + 1)
        .then(() => ok("a hidden test is said to be still counted"), () => fail(ctx, "no 'hidden, still counted' after Hide"));
      const after = await api("GET", "/api/analyses");
      if (after.m !== all.m || !after.entries.find((e) => String(e.id) === String(first.id))?.cleared) fail(ctx, `after hiding: m ${after.m} (was ${all.m})`);
      else ok(`test #${first.id} hidden; still ${after.m} hypotheses in the family`);
      await shot(page, ctx, "log-hidden");
      await act(page.locator("[data-host=cj] .cj-show-hidden input"));
      await act(page.locator("[data-host=cj] .cj-log-actions").getByRole("button", { name: `Show test #${first.id}`, exact: true }));
      await hiddenIs(hidden0)
        .then(() => ok("shown again"), () => fail(ctx, "Show did not bring the test back"));
    }
    const logWord = causal(await page.locator("[data-host=cj] .cj-log").innerText());
    if (logWord) fail(ctx, `a causal word in the log: "${logWord}"`);
    await noSideways(page, ctx, "the log");
    await shot(page, ctx, "log");

    // Esc closes the sheet and gives focus back to its button.
    await page.locator("[data-host=cj] .cj-views .cj-view").first().focus();
    await page.keyboard.press("Escape");
    const after = await page.evaluate(() => ({ open: !document.querySelector("#section-panel").hidden, focus: document.activeElement?.closest(".rail-item")?.dataset.section }));
    if (after.open || after.focus !== "test") fail(ctx, `Esc in the conjectures sheet: ${JSON.stringify(after)}`);
    else ok("Esc closes the conjectures sheet and returns focus to its button");
  } finally {
    if (errors.length) fail(ctx, `console errors: ${JSON.stringify(errors.slice(0, 10))}`);
    else ok("no console errors");
    await context.close();
  }
}

/** A test on a few units, too few for a p (PLAN_1_0 A10): its card and the log say that a test without a p joins no
 * Benjamini-Hochberg family, beside the count of distinct hypotheses. Desktop, light. */
/** The phone as a reader (decision 12): New test opens on a larger screen; Result on the bar shows the latest card. */
async function phoneLook(browser, size, theme) {
  const ctx = `${size.name}-${theme}`;
  await phoneReader(browser, url, size, theme, ["test"], { ok, fail, outDir });
  const context = await browser.newContext({ viewport: { width: size.width, height: size.height }, colorScheme: theme, hasTouch: true, isMobile: true });
  const page = await context.newPage();
  try {
    await page.goto(url, { waitUntil: "domcontentloaded" });
    await page.locator(".rail-item[data-section=result]").tap();
    await page.waitForSelector("[data-host=cj] .offprint", { timeout: 60000 });
    const card = await page.evaluate(() => {
      const art = document.querySelector("[data-host=cj] .offprint");
      const hyp = art.querySelector(".cj-hypothesis"), table = art.querySelector(".cj-table");
      const clone = art.cloneNode(true);
      clone.querySelectorAll("pre").forEach((p) => p.remove());
      return { before: !!(hyp && table && hyp.compareDocumentPosition(table) & Node.DOCUMENT_POSITION_FOLLOWING), text: clone.innerText };
    });
    if (!card.before) fail(ctx, "Result on the phone: the hypothesis is not above the results table");
    else if (CAUSAL.test(card.text)) fail(ctx, `Result on the phone: a causal word: ${card.text.match(CAUSAL)[0]}`);
    else ok("Result on the phone's bar shows the latest card, its hypothesis before the numbers");
    await noSideways(page, ctx, "the result");
    await shot(page, ctx, "result");
  } finally {
    await context.close();
  }
}

async function withoutP(browser) {
  const ctx = "no-p";
  console.log(`\n${ctx}`);
  const F = FX.few;
  if (!F) return fail(ctx, `the fixture (${path.basename(FX.path)}) names no dataset with values at a few units (few), so the sentences of A10 go unread`);
  await importFixture(F.file, F.key, []);
  const v = await api("GET", "/api/variables");
  const unit = v.units.find((u) => u.level === LEVEL)?.key;
  const spec = {
    statement: `Districts with higher few_value have higher few_outcome (${ctx})`, unit, y: { key: F.y, tf: "none" },
    x: [{ key: F.x, tf: "none", sign: "+" }], c: [], model: "ols", se: "hc1", fe: null, exposure: null, weights: "contig",
    k: 6, perms: 199, mperms: 199, seed: 11, places: null, composite: null,
  };
  const { job } = await api("POST", "/api/conjectures", spec);
  let entry = null;
  for (let i = 0; i < 300 && !entry; i++) {
    const j = await api("GET", `/api/jobs/${job}`);
    if (j.state === "failed") return fail(ctx, `the ${unit} test was not run: ${j.error}`);
    if (j.state === "done") entry = j.result;
    else await new Promise((r) => setTimeout(r, 500));
  }
  const logged = (await api("GET", "/api/analyses")).entries.find((e) => String(e.id) === String(entry?.id));
  if (!logged?.few || logged.error) return fail(ctx, `test #${entry?.id}: n ${logged?.n}, few ${logged?.few}, ${logged?.error ?? "no error"}: the check needs one estimated without a p`);
  const context = await browser.newContext({ viewport: { width: 1400, height: 900 }, colorScheme: "light" });
  const page = await context.newPage();
  try {
    await page.goto(url, { waitUntil: "domcontentloaded" });
    await openSection(page, (l) => l.click(), "test");
    await page.locator("[data-host=cj] .cj-view", { hasText: /^Log/ }).click();
    const sum = (await page.locator("[data-host=cj] .cj-log-sum").innerText()).replace(/\s+/g, " ");
    const log = await api("GET", "/api/analyses");
    const noP = log.entries.filter((e) => e.few && !e.error).length;
    const want = `in the Benjamini–Hochberg family (a test without a p joins none: ${noP === 1 ? "1 test" : `${noP} tests`} here)`;
    if (!sum.includes(want)) fail(ctx, `the log's sum: "${sum}"; want "${want}"`);
    else ok(`the log: "${sum}"`);
    await shot(page, ctx, "log");
    // Opened from the log: the card.
    await page.locator("[data-host=cj] .cj-log-table tr", { hasText: spec.statement }).locator("button.link", { hasText: "Open" }).click();
    await page.waitForFunction((id) => new RegExp(`Test #${id}\\b`).test(document.querySelector("#cj-title")?.textContent ?? ""), String(entry.id), { timeout: 30000 });
    const verdict = (await page.locator("[data-host=cj] .cj-verdicts li").first().innerText()).replace(/\s+/g, " ");
    if (!/No p-value: .*A test without a p joins no Benjamini–Hochberg family\./.test(verdict)) fail(ctx, `the card's verdict: "${verdict}"`);
    else ok(`test #${entry.id} on ${logged.n} ${unit}s: "${verdict}"`);
    const caveat = (await page.locator("[data-host=cj] .cj-caveats").innerText()).replace(/\s+/g, " ");
    if (!/distinct hypothes[ie]s in the log \(this test, without a p, joins none\)/.test(caveat)) fail(ctx, `the card's caveats: "${caveat}"`);
    else ok("the caveats say this test, without a p, joins none");
    await shot(page, ctx, "card");
  } finally {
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
          await within(size.name === "phone" ? phoneLook(browser, size, theme) : runOne(browser, size, theme, n++), CONTEXT_LIMIT_MS, () => `${ctx}, last step: ${lastStep}`);
        } catch (e) {
          fail(ctx, e.message.split("\n")[0]);
          if (e.message.startsWith("timed out")) break contexts;
        }
      }
    }
    await within(withoutP(browser), CONTEXT_LIMIT_MS, () => `no-p, last step: ${lastStep}`).catch((e) => fail("no-p", e.message.split("\n")[0]));
  } finally {
    await within(browser.close(), 15000, "closing the browser").catch((e) => console.log(`  ${e.message}`));
  }
  const left = skipped.length ? ` (${skipped.length} skipped)` : "";
  console.log(`\n${failures.length ? `${failures.length} FAILURE(S)` : "all passed"}${left}; screenshots in ${outDir}`);
  for (const f of failures) console.log(`  ${f}`);
  for (const f of skipped) console.log(`  skipped ${f}`);
  process.exit(failures.length ? 1 : 0);
})();
