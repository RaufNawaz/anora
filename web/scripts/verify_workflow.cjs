// Browser check of a whole study, section by section, against a running Anora server serving a THROWAWAY
// project with at least one dataset imported: it runs a test (the log grows), writes and runs a code file
// and changes the browser's settings. Works on any country, so it needs no download: the release pipeline
// runs it on "Testland", a project made from local files by tools/ci/testland.py. Not part of the build.
//
//   NODE_PATH=<node_modules with playwright> node web/scripts/verify_workflow.cjs <server url> <shot folder> <y> <x>
//
// <y> and <x> are two variables of the project at its finest level (e.g. schools lights). At 1400x900 light,
// then at 390x844 (touch) dark:
//   every section of the rail opens, and the page never scrolls sideways;
//   Test: a conjecture typed by keyboard (the finest level, y, x with sign +) is refused before its sign and runs
//     after it; the card shows the hypothesis before the numbers and no causal word; Result, Curve and Log open,
//     and the log lists the test;
//   Paper: the outputs list the test; with it picked, the LaTeX table previews;
//   Code (desktop): a new file on the finest level opens in the editor, runs, and its output is shown;
//   Settings: the dark theme applied from Settings sets the page's data-theme;
//   AI: the connect form is shown (no key is sent);
// and no console error and no failed request other than the basemap's. Exits 1 on any failure.
const { chromium } = require("playwright");
const fs = require("fs");
const path = require("path");

const [url, outDir, Y, X] = process.argv.slice(2);
if (!url || !outDir || !Y || !X) {
  console.error("usage: node verify_workflow.cjs <server url> <screenshot folder> <y variable> <x variable>");
  process.exit(2);
}
fs.mkdirSync(outDir, { recursive: true });
const BASEMAP_HOSTS = ["openfreemap.org", "tiles."];
const CAUSAL = /\b(effects?|impacts?|leads? to|led to|drives?|driven|driving|causes?|caused|causal|affects?|affected)\b/i;
const failures = [];
const fail = (ctx, msg) => { failures.push(`${ctx}: ${msg}`); console.log(`  FAIL ${msg}`); };
const ok = (msg) => console.log(`  ok   ${msg}`);
const basemap = (s) => BASEMAP_HOSTS.some((h) => s.includes(h)) || /ERR_TUNNEL_CONNECTION_FAILED|ERR_NAME_NOT_RESOLVED|ERR_INTERNET_DISCONNECTED/.test(s);

async function api(method, p, body) {
  const r = await fetch(new URL(p, url), {
    method, body: body === undefined ? undefined : JSON.stringify(body),
    headers: { "X-Anora": "1", ...(body === undefined ? {} : { "Content-Type": "application/json" }) },
  });
  const text = await r.text();
  if (!r.ok) throw new Error(`${method} ${p}: ${r.status} ${text}`);
  return text ? JSON.parse(text) : null;
}

async function openSection(page, act, id) {
  await page.waitForSelector(`.rail-item[data-section=${id}]`, { timeout: 60000 });
  if (!(await page.locator(`#section-panel[data-section=${id}]:not([hidden])`).count())) await act(page.locator(`.rail-item[data-section=${id}]`));
  await page.waitForSelector(`#section-panel[data-section=${id}]:not([hidden])`, { timeout: 30000 });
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
const shot = (page, ctx, name) => page.screenshot({ path: path.join(outDir, `workflow-${ctx}-${name}.png`) });

async function run(browser, ctx, opts) {
  console.log(`\n${ctx}`);
  const phone = !!opts.isMobile;
  const context = await browser.newContext({ deviceScaleFactor: 1, ...opts });
  const page = await context.newPage();
  const errors = [];
  page.on("console", (m) => { if (m.type() === "error" && !basemap(`${m.text()} ${m.location()?.url ?? ""}`)) errors.push(m.text()); });
  page.on("pageerror", (e) => errors.push(`pageerror: ${e.message}`));
  page.on("response", (r) => { if (r.status() >= 400 && !basemap(r.url())) errors.push(`HTTP ${r.status()} ${r.url()}`); });
  const act = (l) => (phone ? l.tap() : l.click());
  const before = (await api("GET", "/api/analyses")).entries.length;
  try {
    await page.goto(url, { waitUntil: "domcontentloaded" });
    await page.waitForSelector(".rail-item", { timeout: 60000 });

    // --- every section opens ------------------------------------------------------------------------
    const sections = await page.$$eval(".rail-item", (els) => els.map((e) => e.dataset.section));
    for (const s of sections) {
      await openSection(page, act, s);
      await page.waitForTimeout(400);
      await noSideways(page, ctx, `section ${s}`);
    }
    ok(`every section opens: ${sections.join(", ")}`);

    // --- a test, by keyboard --------------------------------------------------------------------------
    await openSection(page, act, "test");
    await page.waitForSelector("#cj-statement", { timeout: 60000 });
    const statement = `Places with more ${X} have more ${Y} (${ctx})`;
    await page.locator("#cj-statement").fill(statement);
    const finest = await page.$$eval("#cj-unit option", (os) => os.filter((o) => o.value && o.value !== "hex").map((o) => o.textContent.trim()));
    await page.locator("#cj-unit").selectOption({ label: finest[0] });
    await typeSelect(page, "#cj-y", Y);
    await typeSelect(page, "#cj-add-x", X);
    if ((await page.locator("#cj-x-sign-0").count()) !== 1) fail(ctx, `${X} was not added by keyboard`);
    await page.waitForFunction(() => /an expected sign is missing/.test(document.querySelector("#cj-validity")?.textContent ?? ""), null, { timeout: 15000 })
      .then(() => ok("refused before the expected sign"), () => fail(ctx, "no refusal before the sign"));
    await page.locator("#cj-x-sign-0").selectOption("+");
    await page.waitForFunction(() => !document.querySelector(".cj-form button[type=submit]")?.disabled, null, { timeout: 15000 })
      .then(() => ok("the form is ready"), () => fail(ctx, "Record and test still disabled"));
    await shot(page, ctx, "form");
    await act(page.locator(".cj-form button[type=submit]"));
    await page.waitForSelector("[data-host=cj] .offprint", { timeout: 180000 });
    const card = await page.evaluate(() => {
      const art = document.querySelector("[data-host=cj] .offprint");
      const clone = art.cloneNode(true);
      clone.querySelectorAll("pre").forEach((p) => p.remove());
      const hyp = art.querySelector(".cj-hypothesis"), table = art.querySelector(".cj-table");
      return { order: !!(hyp && table && hyp.compareDocumentPosition(table) & Node.DOCUMENT_POSITION_FOLLOWING), text: clone.innerText };
    });
    if (!card.order) fail(ctx, "the hypothesis is not above the results table");
    else ok("the hypothesis comes before the numbers");
    const word = card.text.replace(/fixed[ -]effects?/gi, "").match(CAUSAL)?.[0];
    if (word) fail(ctx, `a causal word on the card: "${word}"`);
    const after = (await api("GET", "/api/analyses")).entries;
    if (after.length !== before + 1 || after.at(-1).error) fail(ctx, `the log has ${after.length} tests (was ${before}); last error ${after.at(-1)?.error}`);
    else ok(`test #${after.at(-1).id} run and logged`);
    await shot(page, ctx, "result");
    for (const [name, sel] of [["Curve", ".sc"], ["Log", ".cj-log-table"]]) {
      await act(page.locator("[data-host=cj] .cj-views .cj-view", { hasText: new RegExp(`^${name}`) }));
      await page.locator(sel).filter({ visible: true }).first().waitFor({ timeout: 120000 }).then(() => ok(`${name} shown`), () => fail(ctx, `${name} not shown`));
      await noSideways(page, ctx, name);
    }
    const logText = await page.locator(".cj-log-table").filter({ visible: true }).first().innerText();
    if (!logText.includes(statement.slice(0, 30))) fail(ctx, "the log does not list the test's statement");
    await shot(page, ctx, "log");

    // --- paper outputs --------------------------------------------------------------------------------
    await openSection(page, act, "paper");
    await page.locator(".paper-tests").filter({ visible: true }).first().waitFor({ timeout: 60000 })
      .then(() => ok("Paper outputs list the tests"), () => fail(ctx, "no tests listed under Paper outputs"));
    // No test is picked at first: pick the latest, then preview its table.
    await act(page.locator(".paper-tests input[type=checkbox]").last());
    await act(page.locator(".paper-part .btn", { hasText: "LaTeX" }).filter({ visible: true }).first());
    await page.waitForFunction(() => (document.querySelector(".paper-out")?.textContent ?? "").trim().length > 40, null, { timeout: 60000 })
      .then(() => ok("a paper output is previewed"), () => fail(ctx, "no paper output previewed"));
    await noSideways(page, ctx, "Paper");
    await shot(page, ctx, "paper");

    // --- code (the editor is a desktop tool) --------------------------------------------------------
    if (!phone) {
      await openSection(page, act, "code");
      await page.waitForSelector(".code-sheet .code-tree", { timeout: 60000 });
      if (await page.locator(".code-choose .btn", { hasText: "Python" }).count()) await act(page.locator(".code-choose .btn", { hasText: "Python" }));
      const name = `probe_${Date.now()}`;
      await page.waitForFunction(() => ![...document.querySelectorAll(".code-file-actions .btn")][0]?.disabled, null, { timeout: 30000 })
        .catch(async () => fail(ctx, `New file is disabled: ${await page.locator(".code-sheet .error").allInnerTexts()}`));
      await act(page.locator(".code-file-actions .btn", { hasText: "New file" }));
      await page.locator(".code-form input[type=text]").fill(name);
      await act(page.locator(".code-form button[type=submit]"));
      await page.waitForSelector(".code-tab", { timeout: 30000 });
      // Monaco writes spaces as U+00A0.
      await page.waitForFunction(() => (document.querySelector("#code-editor .view-lines")?.textContent ?? "").replace(/\u00a0/g, " ").includes("anora: table"), null, { timeout: 60000 })
        .then(() => ok("a new file opens in the editor with its table lines"), () => fail(ctx, "the new file's text is not in the editor"));
      const unit = await page.locator("#code-editor .view-lines").innerText();
      if (/table hex/.test(unit.replace(/\u00a0/g, " "))) fail(ctx, "a new file works on hexagons by default, not the finest level");
      await act(page.locator(".code-tools button", { hasText: "Run" }).first());
      await page.waitForFunction(() => /ran in/.test(document.querySelector(".code-out")?.textContent ?? ""), null, { timeout: 120000 })
        .then(() => ok("the file ran"), async () => fail(ctx, `the run: ${await page.locator(".code-out").innerText()}`));
      await shot(page, ctx, "code");
    }

    // --- settings and AI ------------------------------------------------------------------------------
    await openSection(page, act, "settings");
    const dark = page.locator(".settings-sheet input[type=radio][value=dark]");
    if (await dark.count()) {
      await act(dark);
      await page.waitForFunction(() => document.documentElement.dataset.theme === "dark", null, { timeout: 5000 })
        .then(() => ok("the dark theme applies from Settings"), () => fail(ctx, "Settings' dark theme did not apply"));
      await act(page.locator(".settings-sheet input[type=radio][value=light]"));
    } else fail(ctx, "no theme choice in Settings");
    await openSection(page, act, "ai");
    await page.waitForSelector(".ai-sheet .ai-form, .ai-sheet .ai-send", { timeout: 30000 })
      .then(() => ok("the AI section shows its form"), () => fail(ctx, "the AI section shows no form"));
    await noSideways(page, ctx, "AI");
    await shot(page, ctx, "ai");
  } catch (e) {
    fail(ctx, e.message.split("\n")[0]);
    await shot(page, ctx, "failure").catch(() => {});
  } finally {
    if (errors.length) fail(ctx, `console errors: ${JSON.stringify(errors.slice(0, 10))}`);
    else ok("no console errors");
    await context.close();
  }
}

(async () => {
  const browser = await chromium.launch();
  try {
    await run(browser, "desktop-light", { viewport: { width: 1400, height: 900 }, colorScheme: "light" });
    await run(browser, "phone-dark", { viewport: { width: 390, height: 844 }, colorScheme: "dark", hasTouch: true, isMobile: true });
  } finally {
    await browser.close();
  }
  console.log(`\n${failures.length ? `${failures.length} FAILURE(S)` : "all passed"}; screenshots in ${outDir}`);
  process.exit(failures.length ? 1 : 0);
})();
