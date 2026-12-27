// Browser check of the course in a student's project (PLAN_1_0 0.4 COURSE; docs/VISION_1_0.md Move 7; web/src/Course.tsx)
// against a running Anora server serving a THROWAWAY student's project: `anora course pack` of `anora demo`'s sample with
// one task made from sample-1 (tools/ci/browser_checks.sh makes it). The project's folder is the third argument: the
// check edits its analysis log. Not part of the build.
//
//   NODE_PATH=tools/goldens/node_modules node web/scripts/verify_course.cjs <server url> <screenshot folder> <project folder>
//
// At 1400x900, light: the rail's Test has Tasks among its tabs and its sheet says first, before the tasks, that the
// lecturer sees every try, hidden tests included; Paper has Hand in, and no Course (the lecturer's); the task's test is
// run through the API, and Hand in builds the zip, verifies it (the chain passes) and offers it; then one number in a
// log line is changed on disk, and Hand in refuses with the reason (the hash chain) and offers no zip; the Log's Hide
// has the same sentence beside it. No console error but the refusal's 409.
const launch = require("./launch.cjs");
const token = require("./token.cjs");   // the server's launch token, which a change must carry
const fs = require("fs");
const path = require("path");

const [url, outDir, folder] = process.argv.slice(2);
if (!url || !outDir || !folder) {
  console.error("usage: node verify_course.cjs <server url> <screenshot folder> <project folder>");
  process.exit(2);
}
fs.mkdirSync(outDir, { recursive: true });
const SEES = "Your lecturer sees every test you run, hidden tests included";
const BASEMAP_HOST = "tiles.openfreemap.org";
const failures = [];
const fail = (msg) => { failures.push(msg); console.log(`  FAIL ${msg}`); };
const ok = (msg) => console.log(`  ok   ${msg}`);
const check = (cond, yes, no) => (cond ? ok(yes) : fail(no));

async function must(method, p, body) {
  const r = await fetch(new URL(p, url), {
    method, body: body === undefined ? undefined : JSON.stringify(body),
    headers: { ...(await token(url)), ...(body === undefined ? {} : { "Content-Type": "application/json" }) },
  });
  const text = await r.text();
  if (r.status >= 400) throw new Error(`${method} ${p}: ${r.status} ${text}`);
  return JSON.parse(text);
}

/** The task's test (sample-1's specification), run as the student, through the API. */
async function runTest() {
  const spec = {
    statement: "More clinics, higher welfare.", unit: "district", y: { key: "welfare", tf: "none" },
    x: [{ key: "clinics_per_10k", tf: "none", sign: "+" }], c: [], model: "ols", se: "hc1", fe: null, exposure: null,
    weights: "contig", k: 6, perms: 2000, mperms: 999, seed: 20261030, places: null, composite: null,
  };
  const { job } = await must("POST", "/api/conjectures", spec);
  for (;;) {
    const j = await must("GET", `/api/jobs/${job}`);
    if (j.state === "failed") throw new Error(j.error);
    if (j.state === "done") return String(j.result.id);
    await new Promise((r) => setTimeout(r, 500));
  }
}

async function openSection(page, id) {
  await page.waitForSelector(`.rail-item[data-section=${id}]`, { timeout: 60000 });
  if (!(await page.locator(`#section-panel[data-section=${id}]:not([hidden])`).count())) await page.locator(`.rail-item[data-section=${id}]`).click();
}
const tabs = async (page) => (await page.locator("[data-host=cj] .cj-view").allInnerTexts()).map((t) => t.trim());

(async () => {
  const browser = await launch();
  try {
    const context = await browser.newContext({ viewport: { width: 1400, height: 900 }, colorScheme: "light" });
    const page = await context.newPage();
    const errors = [];
    page.on("console", (m) => {
      if (m.type() === "error" && !m.text().includes(BASEMAP_HOST) && !(m.location()?.url ?? "").includes(BASEMAP_HOST)) errors.push(m.text());
    });
    page.on("pageerror", (e) => errors.push(`pageerror: ${e.message}`));
    await page.goto(url, { waitUntil: "domcontentloaded" });

    // Test: the tasks, the sentence first.
    await openSection(page, "test");
    await page.locator("[data-host=cj] .cj-view", { hasText: /^Tasks/ }).waitFor({ timeout: 30000 });
    const t = await tabs(page);
    check(t.includes("Tasks"), `Test's tabs: ${t.join(", ")}`, `Test's tabs lack Tasks: ${t.join(", ")}`);
    await page.locator("[data-host=cj] .cj-view", { hasText: /^Tasks/ }).click();
    const sheet = page.locator("[data-host=cj] .course-tasks");
    await sheet.waitFor({ timeout: 30000 });
    const first = (await sheet.locator(":scope > p").first().innerText()).trim();
    check(first.startsWith(SEES), "the tasks' sheet says first that the lecturer sees every try", `the sheet's first line: ${first}`);
    const items = await sheet.locator(".course-task").count();
    const sheetText = await sheet.innerText();
    check(items === 1 && sheetText.indexOf(SEES) < sheetText.indexOf("Task t1"), "one task, after the sentence", `tasks: ${items}; ${sheetText.slice(0, 200)}`);
    await page.screenshot({ path: path.join(outDir, "course-tasks.png") });

    // Paper: Hand in, no Course.
    await openSection(page, "paper");
    await page.locator("[data-host=cj] .cj-view", { hasText: /^Hand in/ }).waitFor({ timeout: 30000 });
    const p = await tabs(page);
    check(p.includes("Hand in") && !p.includes("Course"), `Paper's tabs: ${p.join(", ")}`, `Paper's tabs: ${p.join(", ")}`);
    await page.locator("[data-host=cj] .cj-view", { hasText: /^Hand in/ }).click();
    const box = page.locator("[data-host=cj] .course-handin");
    await box.waitFor({ timeout: 30000 });
    check((await box.innerText()).includes(SEES), "Hand in repeats the sentence", "Hand in does not say the lecturer sees every try");
    // The voice (VISION_1_0): one sentence before the button, the rest behind "Why" (aria-expanded).
    const lead = async () => box.evaluate((el) => {
      const p = el.querySelector("p.lead");
      const b = p?.querySelector("button.why");
      const rest = b && document.getElementById(b.getAttribute("aria-controls"));
      return { text: p?.textContent.trim(), expanded: b?.getAttribute("aria-expanded"), shown: !!rest && !rest.hidden && rest.textContent };
    });
    const lead0 = await lead();
    await box.locator("p.lead button.why").click();
    const lead1 = await lead();
    check(lead0.text === "Hand in builds this project's replication package and its zip, then checks the zip. Why" && lead0.expanded === "false"
      && !lead0.shown && lead1.expanded === "true" && /not handed in, and the reason is shown/.test(lead1.shown || ""),
    `Hand in: "${lead0.text}" before the button, the rest behind Why`, `Hand in's preamble and Why: ${JSON.stringify([lead0, lead1])}`);

    const id = await runTest();
    ok(`test #${id} run`);
    await box.locator(".course-handin-go").click();
    await box.locator(".course-handin-ok, .failure").first().waitFor({ timeout: 180000 });
    const good = await box.locator(".course-handin-ok").count();
    check(good === 1, "Hand in verified the zip and offers it", `Hand in: ${(await box.innerText()).slice(0, 400)}`);
    if (good) {
      const chips = await box.locator(".course-handin-ok .tag").allInnerTexts();
      check(chips.some((c) => /chain/.test(c) && c.includes("✓")), `checks: ${chips.join(" ")}`, `no passing chain check: ${chips.join(" ")}`);
      check(await box.locator("a[download]").count() === 1, "the zip is offered for download", "no download link");
    }
    await page.screenshot({ path: path.join(outDir, "course-handin.png") });

    // One number in a log line changed on disk: refused, with the reason, and no zip offered.
    const log = path.join(folder, "analyses", "log.jsonl");
    const lines = fs.readFileSync(log, "utf8").split("\n");
    const i = lines.findIndex((l) => l.includes('"type":"test"'));
    lines[i] = lines[i].replace(/"b":(-?[0-9.]+)/, (_, b) => `"b":${Number(b) + 1}`);
    fs.writeFileSync(log, lines.join("\n"));
    await box.locator(".course-handin-go").click();
    await box.locator(".failure").waitFor({ timeout: 60000 }).catch(() => {});
    const refused = (await box.locator(".failure").count()) ? await box.locator(".failure").innerText() : "";
    check(/hash chain/.test(refused) && /not handed in/.test(refused), `refused: ${refused.slice(0, 160)}`, `no refusal with the reason: ${(await box.innerText()).slice(0, 300)}`);
    check(await box.locator("a[download]").count() === 0, "no zip offered after the refusal", "a zip is still offered after the refusal");
    errors.splice(0, errors.length, ...errors.filter((e) => !e.includes("409")));
    await page.screenshot({ path: path.join(outDir, "course-refused.png") });

    // The Log (read again: the test was run through the API): the same sentence beside Hide.
    await page.reload({ waitUntil: "domcontentloaded" });
    await openSection(page, "test");
    await page.locator("[data-host=cj] .cj-view", { hasText: /^Log/ }).click();
    const hide = page.locator("[data-host=cj] .cj-log-table button", { hasText: /^Hide/ }).first();
    await hide.waitFor({ timeout: 30000 });
    const beside = page.locator("[data-host=cj] .cj-log .course-sees");
    check(await beside.count() === 1 && (await beside.innerText()).startsWith(SEES), "the sentence sits beside Hide", "no sentence beside Hide");
    check(((await hide.getAttribute("title")) ?? "").startsWith(SEES), "Hide's own title says it", `Hide's title: ${await hide.getAttribute("title")}`);
    await page.screenshot({ path: path.join(outDir, "course-log.png") });

    check(errors.length === 0, "no console errors", `console errors: ${errors.join(" | ")}`);
    await context.close();
  } catch (e) {
    fail(e.stack ?? String(e));
  } finally {
    await browser.close();
  }
  console.log(failures.length ? `\n${failures.length} failed:\n${failures.join("\n")}` : `\nall passed; screenshots in ${outDir}`);
  process.exit(failures.length ? 1 : 0);
})();
