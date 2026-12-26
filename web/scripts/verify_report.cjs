// Browser check of Settings > About's "Save a problem report" (PLAN_1_0 0.5; src/anora/report.py, POST /api/report),
// against a running Anora server on a copy of the CI project with the fixture's datasets imported (tools/ci/
// browser_checks.sh prepares it; `node web/scripts/fixture.cjs <url>` by hand). It writes nothing to the project: the
// route only reads, and the download goes to Playwright's own folder.
//
//   node web/scripts/verify_report.cjs http://127.0.0.1:8850/ <screenshot folder>
//
// Sees: About in Settings with the button; the whole report in a read-only box, made from this page's renderer and
// settings (theme, basemap, hexagons) and the project's counts; a dataset key and a unit's name the browser's user
// agent carries replaced by placeholders; no dataset key, column, file or label, no unit name
// or id and no variable of the project in it (each read from the server's own /api/datasets, /api/variables and
// /api/levels/<n>/units), and placeholders where they were; Save downloads exactly the text shown, Copy puts it on
// the clipboard; nothing of the AI settings; no page error.
const fs = require("fs");
const { chromium } = require("playwright");
const url = process.argv[2], shots = process.argv[3];
const get = async (p) => (await fetch(new URL(p, url))).json();
const out = [];
const ok = (c, m) => { out.push(`${c ? "ok  " : "FAIL"} ${m}`); if (!c) process.exitCode = 1; };
const escape = (s) => s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
// A name is in the text when it stands whole (not inside a longer word), in any letter case: as the report replaces it.
const holds = (text, name) => new RegExp(`(?<![\\p{L}\\p{N}])${escape(name)}(?![\\p{L}\\p{N}])`, "iu").test(text);

(async () => {
  fs.mkdirSync(shots, { recursive: true });
  // The project's names, from the server.
  const names = new Set();
  const datasets = await get("/api/datasets");
  for (const d of datasets) {
    for (const n of [d.key, d.file, d.file.replace(/\.[^.]+$/, ""), d.key_column, d.parent_column]) names.add(n);
    for (const c of d.columns ?? []) { names.add(c.name); names.add(c.label); }
  }
  for (const v of (await get("/api/variables")).variables ?? []) { names.add(v.key); names.add(v.label); }
  const project = await get("/api/project");
  for (const lv of project.levels) {
    for (const u of await get(`/api/levels/${lv.level}/units`)) { names.add(u.unit_id); names.add(u.name); names.add(u.name_alt); }
  }
  const all = [...names].filter((n) => typeof n === "string" && n.trim().length >= 2);
  ok(datasets.length > 0 && all.length > 40, `the project has names to hide: ${datasets.length} datasets, ${all.length} names`);

  const browser = await chromium.launch();
  // The browser's own words carry a dataset key and a unit's name, so the page's part of the report is redacted too.
  const finest = await get(`/api/levels/${project.levels[project.levels.length - 1].level}/units`);
  const planted = [datasets[0].key, finest[0].name];
  const context = await browser.newContext({ viewport: { width: 1400, height: 900 }, acceptDownloads: true,
    userAgent: `Mozilla/5.0 (verify_report; ${planted.join("; ")})` });
  await context.grantPermissions(["clipboard-read", "clipboard-write"], { origin: new URL(url).origin });
  const page = await context.newPage();
  const errors = [];
  page.on("pageerror", (e) => errors.push(e.message));
  const posted = [];
  page.on("request", (r) => { if (r.url().endsWith("/api/report")) posted.push(r.postData() ?? ""); });
  await page.goto(url, { waitUntil: "domcontentloaded" });
  await page.waitForSelector(".rail-item", { timeout: 60000 });
  await page.locator(".rail-item[data-section=settings]").click();
  const about = page.locator(".settings-sheet section[aria-labelledby=settings-about]");
  ok(await about.waitFor({ timeout: 10000 }).then(() => true, () => false), "Settings has About");
  const button = about.locator("button", { hasText: "Save a problem report" });
  ok(await button.count() === 1, "About has the Save a problem report button");
  await button.click();
  const box = page.locator("#settings-report");
  ok(await box.waitFor({ timeout: 30000 }).then(() => true, () => false), "the report is shown");
  const text = await box.inputValue();
  ok(await box.evaluate((e) => e.readOnly), "the box is read-only");
  ok(text.startsWith("Anora problem report") && /\n## Anora's log/.test(text), "the whole report is in the box, to its last section");
  ok(/^renderer: \S/m.test(text) && /^theme: /m.test(text) && /^basemap: /m.test(text) && /^hexagons: /m.test(text),
    "it holds the page's renderer, theme, basemap and hexagons");
  ok(new RegExp(`^datasets: ${datasets.length}$`, "m").test(text) && /^(chain: |analysis log: none$)/m.test(text) && /^format_version: /m.test(text),
    "it holds the project's counts");
  ok(/^browser: Mozilla\/5\.0 \(verify_report; <dataset \d+>; <unit \d+>\)$/m.test(text),
    `the browser's words keep their shape, ${planted.join(" and ")} replaced: ${/^browser: .*$/m.exec(text)?.[0]}`);
  const left = all.filter((n) => holds(text, n));
  ok(left.length === 0, `no name of the project is in it${left.length ? ": " + left.slice(0, 10).join(", ") : ""}`);
  ok(posted.length === 1 && !/key|css|token/i.test(Object.keys(JSON.parse(posted[0] || "{}")).join(" ")),
    `the page sent its settings only (${Object.keys(JSON.parse(posted[0] || "{}")).join(", ")})`);
  await box.scrollIntoViewIfNeeded();
  await page.screenshot({ path: `${shots}/report.png` });
  // Save: the same text, as a file.
  const [download] = await Promise.all([page.waitForEvent("download"), about.locator("button", { hasText: /^Save$/ }).click()]);
  const saved = fs.readFileSync(await download.path(), "utf8");
  ok(download.suggestedFilename() === "anora-problem-report.txt", `Save names the file ${download.suggestedFilename()}`);
  ok(saved === text, `Save downloads exactly the text shown (${saved.length} and ${text.length} characters)`);
  await about.locator("button", { hasText: /^Copy$/ }).click();
  await page.waitForTimeout(300);
  ok(await page.evaluate(() => navigator.clipboard.readText()) === text, "Copy puts the same text on the clipboard");
  ok(errors.length === 0, `no page error ${errors.join("; ")}`);
  console.log(out.join("\n"));
  const failed = out.filter((l) => l.startsWith("FAIL")).length;
  console.log(failed ? `${failed} failed` : "all passed");       // the line tools/ci/browser_checks.sh reports
  await browser.close();
})().catch((e) => { console.log(out.join("\n")); console.error(e); process.exit(1); });
