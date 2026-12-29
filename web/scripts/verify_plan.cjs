// Browser check of the pre-registration view (web/src/Plan.tsx) against a running Anora server serving a
// FRESH THROWAWAY COPY of a project with no plan (VERIFY_FIXTURE names its fixture, web/scripts/fixture.cjs; by default
// a copy of Pakistan (OCHA), fixtures/pak-ocha.json): sealing cannot be undone, so never point
// it at projects/pak-ocha itself or at a copy used before. Not part of the build.
//
//   NODE_PATH=tools/goldens/node_modules node web/scripts/verify_plan.cjs <server url> <screenshot folder>
//
// Setup through the API: imports the two made-up fixtures verify_conjecture.cjs uses and runs one test (before any plan).
// At 1400x900, light: opens Plan from the rail; a draft; writes the title, authors and what is known,
// turns outcome blinding on, adds the logged test's specification, saves; the blinding notice shows and the
// server refuses a test on the planned outcome (403); the planned outcome drawn alone on the map (an address naming it)
// is not drawn, its pill saying the plan is not sealed and offering no retry; a stale save: with the title edited in the
// view, a planned test is added through the API behind it (as Add to plan does), and Save is refused with the conflict
// message, the view read again with the added test and the unsaved title kept to copy, and GET /api/plan still holds
// the added test (removed again, saved, before the seal); seals (two clicks), and the pill goes; the seal's hash is shown; runs the
// planned test; the log labels it "planned p1"; the report previews with p1; the OSF text downloads; a
// changed title needs a reason and is recorded as an amendment. Then in dark the sealed plan renders, and at 390x844
// (touch) a link to Plan says it opens on a larger screen (decision 12: the phone is a reader; reader.cjs). No console
// error (403 from the blinding probe and 409 from the stale save excepted), no sideways scroll.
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

const [url, outDir] = process.argv.slice(2);
if (!url || !outDir) {
  console.error("usage: node verify_plan.cjs <server url> <screenshot folder>");
  process.exit(2);
}
fs.mkdirSync(outDir, { recursive: true });
// The project's names come from VERIFY_FIXTURE (fixture.cjs; Pakistan's by default).
const FX = require("./fixture.cjs");
const FIXES = [[FX.values.key, FX.verdicts, FX.values.file], [FX.outcome.key, [], FX.outcome.file]];
const LEVEL = FX.level;
const BASEMAP_HOST = "tiles.openfreemap.org";
const failures = [];

const fail = (ctx, msg) => { failures.push(`${ctx}: ${msg}`); console.log(`  FAIL ${msg}`); };
const ok = (msg) => console.log(`  ok   ${msg}`);

async function api(method, p, body, raw) {
  const r = await fetch(new URL(p, url), {
    method, body: raw ?? (body === undefined ? undefined : JSON.stringify(body)),
    headers: { ...(await token(url)), ...(raw || body === undefined ? {} : { "Content-Type": "application/json" }) },
  });
  const text = await r.text();
  return { status: r.status, body: text.startsWith("{") || text.startsWith("[") ? JSON.parse(text) : text };
}
async function must(method, p, body, raw) {
  const r = await api(method, p, body, raw);
  if (r.status >= 400) throw new Error(`${method} ${p}: ${r.status} ${JSON.stringify(r.body)}`);
  return r.body;
}

let spec;
async function setup() {
  const plan = await must("GET", "/api/plan");
  if (plan.plan) throw new Error("this project already has a plan: give the check a fresh copy");
  const have = await must("GET", "/api/datasets");
  for (const [key, verdicts, file] of FIXES) {
    if (have.some((d) => d.key === key && d.layer)) continue;
    const pre = await must("POST", `/api/datasets?filename=${encodeURIComponent(path.basename(file))}`, undefined, fs.readFileSync(file));
    await must("POST", `/api/datasets/${key}/match`, { sha256: pre.sha256, filename: pre.filename, level: LEVEL, key_column: FX.key_column, by: "name" });
    if (verdicts.length) await must("PUT", `/api/datasets/${key}/verdicts`, { verdicts });
    const t = await must("POST", `/api/datasets/${key}/import`);
    if (!t.layer || t.failed) throw new Error(`${key} not imported: ${JSON.stringify(t.checks)}`);
  }
  const v = await must("GET", "/api/variables");
  const unit = v.units.find((u) => u.level === LEVEL).key;
  spec = {
    statement: "Districts with higher test values have higher test outcomes", unit, y: { key: "test_outcome", tf: "none" },
    x: [{ key: "test_value", tf: "none", sign: "+" }], c: [], model: "ols", se: "hc1", fe: null, exposure: null,
    weights: "contig", k: 6, perms: 199, mperms: 199, seed: 7, places: null, composite: null,
  };
  const { job } = await must("POST", "/api/conjectures", spec);
  for (;;) {
    const j = await must("GET", `/api/jobs/${job}`);
    if (j.state === "failed") throw new Error(j.error);
    if (j.state === "done") return ok(`imported; test #${j.result.id} run before any plan`);
    await new Promise((r) => setTimeout(r, 500));
  }
}

async function open(browser, size, theme) {
  const phone = size.width < 600;
  const context = await browser.newContext({
    viewport: size, colorScheme: theme, acceptDownloads: true, ...(phone ? { hasTouch: true, isMobile: true } : {}),
  });
  const page = await context.newPage();
  const errors = [];
  page.on("console", (m) => {
    if (m.type() === "error" && !m.text().includes(BASEMAP_HOST) && !(m.location()?.url ?? "").includes(BASEMAP_HOST)) errors.push(m.text());
  });
  page.on("pageerror", (e) => errors.push(`pageerror: ${e.message}`));
  const act = (l) => (phone ? l.tap() : l.click());
  await page.goto(url, { waitUntil: "domcontentloaded" });
  await openSection(page, act, "plan");
  await page.waitForSelector("[data-host=cj] .plan #plan-state", { timeout: 30000 });
  return { context, page, errors, act };
}

async function sideways(page, ctx) {
  const s = await page.evaluate(() => ({ sw: document.scrollingElement.scrollWidth, cw: document.scrollingElement.clientWidth }));
  if (s.sw > s.cw) fail(ctx, `the page scrolls sideways (${s.sw} > ${s.cw})`);
}

async function shot(page, name) {
  const f = path.join(outDir, `plan-${name}.png`);
  await page.screenshot({ path: f });
  console.log(`  shot ${f}`);
}

async function flow(browser) {
  const ctx = "desktop-light";
  console.log(`\n${ctx}`);
  const { context, page, errors, act } = await open(browser, { width: 1400, height: 900 }, "light");
  const panel = page.locator("[data-host=cj] .plan");
  const state = () => panel.locator("#plan-state").innerText();
  if (!/Draft, not sealed/.test(await state())) fail(ctx, `not a draft: ${await state()}`);
  else ok("a draft, not sealed");
  if (!(await page.locator("[data-host=cj] .plan-seal").isDisabled())) fail(ctx, "Seal enabled with no planned test");

  await panel.locator("#plan-title").fill("Test values and outcomes");
  await panel.locator("#plan-authors").fill("A. Tester");
  await panel.locator("#plan-known").fill("We have looked at the test values, not the outcomes.");
  await act(panel.locator("label.choice", { hasText: "Withhold" }).locator("input"));
  await panel.locator("select[aria-label^='Add a logged test']").selectOption({ index: 1 });
  if (await panel.locator(".plan-test").count() !== 1) fail(ctx, "the logged test's specification was not added");
  await act(panel.locator(".plan-save"));
  await panel.locator(".plan-test .paper-test-id", { hasText: "p1" }).waitFor({ timeout: 30000 });
  ok("draft saved: p1 planned");
  const blindNote = await panel.locator(".cj-refused", { hasText: "Outcome blinding on" }).count();
  const probe = await api("POST", "/api/conjectures", spec);
  if (!blindNote) fail(ctx, "no blinding notice");
  else if (probe.status !== 403) fail(ctx, `a test on the planned outcome was not refused: ${probe.status}`);
  else ok("blinding on: noticed, and the server refuses a test on the outcome (403)");
  await shot(page, "draft");

  // A stale save: the plan changes behind the open view (another tab, or Add to plan on the Test form), then Save.
  await panel.locator("#plan-title").fill("A title edited in a stale view");
  const behind = await must("GET", "/api/plan");
  const keep = behind.plan.tests.map((t) => ({ id: t.id, statement: t.statement, spec: t.spec }));
  await must("PUT", "/api/plan", { title: behind.plan.title, authors: behind.plan.authors, known: behind.plan.known, blind: behind.plan.blind,
    tests: [...keep, { statement: "Added behind the view", spec: { ...spec, se: "classical" } }], base_sha256: behind.file_sha256 });
  await act(panel.locator(".plan-save"));
  const refused = await panel.locator(".plan-failed").innerText({ timeout: 30000 }).catch(() => "");
  const after = await must("GET", "/api/plan");
  const statements = after.plan.tests.map((t) => t.statement);
  if (!/The plan changed since you opened it/.test(refused)) fail(ctx, `no conflict message after a stale save: "${refused}"`);
  else if (!statements.includes("Added behind the view")) fail(ctx, `the test added behind the view is gone: ${JSON.stringify(statements)}`);
  else if (after.plan.title === "A title edited in a stale view") fail(ctx, "the stale view's title was written");
  else ok(`a stale save is refused ("${refused.trim()}"); the added test is still in GET /api/plan`);
  await panel.locator(".plan-test", { hasText: "Added behind the view" }).waitFor({ timeout: 30000 }).then(
    () => ok("the view was read again: the added test shows"), () => fail(ctx, "the view did not show the added test after the conflict"));
  const kept = await panel.locator("#plan-kept").inputValue().catch(() => "");
  if (!kept.includes("A title edited in a stale view")) fail(ctx, `the unsaved edits are not kept to copy: "${kept}"`);
  else ok("the unsaved edits are kept below to copy");
  await act(panel.locator(".plan-test", { hasText: "Added behind the view" }).locator("button", { hasText: "Remove" }));
  // wait for the save's own answer: the removed row leaves the page before the PUT lands, so a GET at that moment can
  // still read the plan from before it
  const saved = page.waitForResponse((r) => r.request().method() === "PUT" && /\/api\/plan(\?|$)/.test(r.url()), { timeout: 30000 });
  await act(panel.locator(".plan-save"));
  const savedStatus = await saved.then((r) => r.status(), () => "no answer");
  if (savedStatus !== 200) fail(ctx, `the save after the conflict answered ${savedStatus}`);
  else if ((await must("GET", "/api/plan")).plan.tests.length !== 1) fail(ctx, "the save after the conflict did not write");
  else ok("saved again over the plan as read: one planned test");

  // The blinded outcome on the map alone (an address naming it): the pill says why and offers no retry, which cannot
  // help until the plan is sealed.
  await page.goto(new URL(`#level=${LEVEL}&layer=${encodeURIComponent(FX.outcome.key)}:test_outcome&view=plan`, url).href);
  await page.reload({ waitUntil: "domcontentloaded" });
  await page.waitForSelector("[data-host=cj] .plan #plan-state", { timeout: 30000 });
  const pill = page.locator(".pill", { hasText: "test_outcome" });
  const said = await pill.innerText({ timeout: 30000 }).catch(() => "");
  const retry = await pill.locator("button").count();
  if (!/the plan is not sealed/.test(said) || !/blinded/.test(said) || retry) fail(ctx, `the blinded layer's pill: "${said}", ${retry} button(s)`);
  else ok(`the blinded layer's pill gives the reason and no retry: "${said.trim()}"`);

  await act(panel.locator(".plan-seal"));
  await act(panel.locator(".plan-seal-confirm"));
  await panel.locator("#plan-state", { hasText: "Sealed" }).waitFor({ timeout: 30000 });
  const anchor = await panel.locator(".plan-anchor").innerText();
  if (!/[0-9a-f]{16}/.test(anchor)) fail(ctx, `no seal hash shown: ${anchor}`);
  else if (await panel.locator(".cj-refused", { hasText: "Outcome blinding on" }).count()) fail(ctx, "blinding still on after the seal");
  else ok(`sealed; anchor ${anchor.trim()}; blinding lifted`);
  if (await page.locator(".pill", { hasText: "test_outcome" }).waitFor({ state: "detached", timeout: 15000 }).then(() => false, () => true)) fail(ctx, "the blinded layer's pill stayed after the seal");
  else ok("the blinded layer's pill gone after the seal");

  await act(panel.locator(".plan-run"));
  await panel.locator(".plan-run", { hasText: "Every planned test has run" }).waitFor({ timeout: 300000 });
  ok("the planned test ran");
  await openSection(page, act, "test");
  await act(page.locator("[data-host=cj] .cj-views .cj-view", { hasText: /^Log/ }));
  await page.locator("[data-host=cj] .cj-plan-status").first().waitFor({ timeout: 30000 });
  const tags = await page.locator("[data-host=cj] .cj-plan-status").allInnerTexts();
  if (!tags.some((t) => t.trim() === "planned p1")) fail(ctx, `log tags: ${JSON.stringify(tags)}`);
  else ok(`log labels: ${JSON.stringify(tags)}`);

  await openSection(page, act, "plan");
  await act(panel.locator(".plan-preview"));
  await panel.locator(".paper-out .md").waitFor({ timeout: 30000 });
  const rep = await panel.locator(".paper-out .md").innerText();
  if (!rep.includes("p1")) fail(ctx, `report: ${rep.slice(0, 300)}`);
  else ok("report previewed, with p1");
  const [d] = await Promise.all([page.waitForEvent("download"), act(panel.locator(".plan-osf"))]);
  const osf = fs.readFileSync(await d.path(), "utf8");
  if (!osf.includes("## Knowledge of data") || !osf.includes("not the outcomes")) fail(ctx, `OSF export: ${osf.slice(0, 200)}`);
  else ok(`${d.suggestedFilename()} downloaded (${osf.length} characters)`);

  await panel.locator("#plan-title").fill("Test values and test outcomes");
  if (!(await panel.locator(".plan-save").isDisabled())) fail(ctx, "an amendment can be recorded without a reason");
  await panel.locator("#plan-reason").fill("A clearer title");
  await act(panel.locator(".plan-save"));
  await panel.locator("section[aria-labelledby=plan-state]", { hasText: "amended 1 time" }).waitFor({ timeout: 30000 });
  ok("amendment recorded with its reason");
  await sideways(page, ctx);
  await shot(page, "sealed");
  if (errors.filter((e) => !/\b(403|409)\b/.test(e)).length) fail(ctx, `console errors: ${errors.join(" | ")}`);
  else ok("no console errors");
  await context.close();
}

async function look(browser, size, theme) {
  const ctx = `${size.width}-${theme}`;
  console.log(`\n${ctx}`);
  const { context, page, errors } = await open(browser, size, theme);
  if (!/Sealed/.test(await page.locator("[data-host=cj] #plan-state").innerText())) fail(ctx, "not shown as sealed");
  else ok("sealed plan shown");
  await sideways(page, ctx);
  await shot(page, ctx);
  if (errors.length) fail(ctx, `console errors: ${errors.join(" | ")}`);
  else ok("no console errors");
  await context.close();
}

(async () => {
  const browser = await launch();
  try {
    await setup();
    await flow(browser);
    await phoneReader(browser, url, { width: 390, height: 844 }, "light", ["plan"], { ok, fail, outDir });
    await look(browser, { width: 1400, height: 900 }, "dark");
    await phoneReader(browser, url, { width: 390, height: 844 }, "dark", ["plan"], { ok, fail, outDir });
  } catch (e) {
    fail("run", e.stack ?? String(e));
  } finally {
    await browser.close();
  }
  console.log(failures.length ? `\n${failures.length} failed:\n${failures.join("\n")}` : `\nall passed; screenshots in ${outDir}`);
  process.exit(failures.length ? 1 : 0);
})();
