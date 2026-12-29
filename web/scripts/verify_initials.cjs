// Browser check of the initials prompt (PLAN_1_0 A9; Rauf's decision 4), against a running Anora server serving a
// THROWAWAY COPY of the sample (`anora demo FOLDER`) started with a THROWAWAY settings folder whose user.json does not
// exist yet: it logs two tests in the copy and writes user.json there. Never point it at your own settings folder.
// It stands in for A9's named check (verify_conjecture.cjs with the prompt), which waits on F5's move to the sample.
//
//   ANORA_SETTINGS_DIR=$(mktemp -d) anora open --project COPY --port 8831 --no-browser
//   VERIFY_LINK=<the one-time link it printed> \
//     node web/scripts/verify_initials.cjs http://127.0.0.1:8831/ <screenshot folder>
//
// Sees: the one-field prompt when the first test is submitted, with nothing logged while it asks and focus in it;
// "Z. Q." typed gives zq-1, whose `by` is the author slug (GET /api/user); no prompt for the second test (zq-2); the
// sample's six ids unchanged; Settings' Test ids field showing zq; no page error.
const launch = require("./launch.cjs");   // VERIFY_ENGINE: chromium (default) or webkit
const token = require("./token.cjs");
const url = process.argv[2], shots = process.argv[3];
const api = async (m, p, b) => (await fetch(new URL(p, url), { method: m, headers: { ...(await token(url)), "Content-Type": "application/json" }, body: b && JSON.stringify(b) })).json();
const out = [];
const ok = (c, m) => { out.push(`${c ? "ok  " : "FAIL"} ${m}`); if (!c) process.exitCode = 1; };
async function fill(page) {
  if (!(await page.locator("#section-panel[data-section=test]:not([hidden])").count())) await page.locator(".rail-item[data-section=test]").click();
  await page.waitForSelector("[data-host=cj] .cj-form", { timeout: 60000 });
  await page.locator("#cj-statement").fill("Districts with more clinics per 10,000 people have higher welfare.");
  if (await page.locator("#cj-y").count()) {           // a second visit keeps the draft
    await page.selectOption("#cj-unit", "district");
    await page.selectOption("#cj-y", "welfare");
    await page.waitForTimeout(200);
    await page.selectOption("#cj-add-x", "clinics_per_10k");
    await page.waitForTimeout(200);
    await page.locator("#cj-x-sign-0").focus(); await page.keyboard.press("ArrowDown");
  }
  await page.waitForFunction(() => !document.querySelector(".cj-form button[type=submit]")?.disabled, null, { timeout: 20000 }).catch(async () => { await page.screenshot({ path: shots + "/form.png" }); throw new Error("form: " + await page.locator("#cj-validity").textContent() + " y=" + await page.locator("#cj-y").inputValue() + " x=" + await page.locator("[data-host=cj]").textContent().then(t => t.slice(0, 600))); });
}
(async () => {
  const browser = await launch();   // the server's session for this check's pages (token.browser, token.session)
  const page = await (await browser.newContext({ viewport: { width: 1400, height: 900 } })).newPage();
  const errors = [];
  page.on("pageerror", (e) => errors.push(e.message));
  const me = await api("GET", "/api/user");
  if (me.asked) throw new Error("the settings folder already holds initials: start the server with a new one");
  await page.goto(url + "#view=test", { waitUntil: "domcontentloaded" });
  await page.waitForSelector(".rail-item", { timeout: 60000 });
  await fill(page);
  const before = (await api("GET", "/api/analyses")).entries.length;
  await page.locator(".cj-form button[type=submit]").click();
  const prompt = page.locator(".initials-prompt");
  ok(await prompt.waitFor({ timeout: 10000 }).then(() => true, () => false), "the prompt shows before the first test is logged");
  await page.screenshot({ path: `${shots}/initials-prompt.png` });
  ok((await api("GET", "/api/analyses")).entries.length === before, `nothing logged while asking (${before} tests)`);
  ok(await page.evaluate(() => document.activeElement?.closest(".initials-prompt") !== null), "focus is in the prompt");
  await prompt.locator("input").fill("Z. Q.");
  await prompt.locator("input").press("Enter");
  await page.waitForSelector("[data-host=cj] .offprint", { timeout: 120000 });
  const id = await page.evaluate(() => /Test #([a-z0-9]+-\d+|\d+)/i.exec(document.querySelector("#cj-title")?.textContent ?? "")?.[1]);
  ok(id === "zq-1", `the test is logged as ${id} (want zq-1)`);
  const e = (await api("GET", "/api/analyses")).entries.find((x) => x.id === id);
  ok(e && e.by === me.author, `its by is ${e && e.by}, the author slug`);
  const u = await api("GET", "/api/user");   // also the code views' language order (langs), which is not user.json's
  ok(JSON.stringify({ initials: u.initials, asked: u.asked, author: u.author }) === JSON.stringify({ initials: "zq", asked: true, author: me.author }), "user.json holds zq");
  // A second test: no prompt.
  await page.locator("[data-host=cj] button", { hasText: /^New test$/ }).first().click();
  await fill(page);
  await page.locator(".cj-form button[type=submit]").click();
  await page.waitForTimeout(800);
  ok((await prompt.count()) === 0, "asked once: no prompt for the second test");
  await page.waitForSelector("[data-host=cj] .offprint", { timeout: 120000 });
  const id2 = await page.evaluate(() => /Test #([a-z0-9]+-\d+|\d+)/i.exec(document.querySelector("#cj-title")?.textContent ?? "")?.[1]);
  ok(id2 === "zq-2", `the second is ${id2}`);
  const sample = (await api("GET", "/api/analyses")).entries.filter((x) => x.id.startsWith("sample-")).length;
  ok(sample === 6, `the sample's six ids unchanged (${sample})`);
  // Settings shows the field with zq.
  await page.locator(".rail-item[data-section=settings]").click();
  const field = page.locator(".settings-sheet .initials input");
  ok(await field.waitFor({ timeout: 10000 }).then(() => true, () => false), "Settings has the initials field");
  ok((await field.inputValue()) === "zq", `Settings shows ${await field.inputValue()}`);
  await page.locator(".settings-sheet .initials").scrollIntoViewIfNeeded();
  await page.screenshot({ path: `${shots}/initials-settings.png` });
  ok(errors.length === 0, `no page error ${errors.join("; ")}`);
  console.log(out.join("\n"));
  const failed = out.filter((l) => l.startsWith("FAIL")).length;
  console.log(failed ? `${failed} failed` : "all passed");       // the line tools/ci/browser_checks.sh reports
  await browser.close();
})().catch((e) => { console.log(out.join("\n")); console.error(e); process.exit(1); });
