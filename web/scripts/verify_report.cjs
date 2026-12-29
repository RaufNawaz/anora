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
// the clipboard; nothing of the AI settings; no page error. The third-party notices (PLAN_1_0 0.5, the licence task):
// About's "Show the third-party notices" shows, read-only and in the page, exactly the text the server serves at
// manual/THIRD_PARTY_NOTICES.txt, and "Save the SBOM" downloads its sbom.cdx.json; where this copy carries none (a
// checkout, as CI's), About shows the server's sentence saying so. Then the manual (PLAN_1_0 0.5 MANUAL; anora.server.manual):
// About's "The manual" opens manual/ under the page's own address in a new tab, which finds the manual's heading, carries
// the page's security policy, searches offline (the search box finds the network ledger's page), goes to a second page,
// and asks no other host and no inline script of the policy; the palette (Ctrl+K) finds "The manual" and opens it too.
// The manual must be built (manual/mkdocs.yml; CI builds it before this runs).
const fs = require("fs");
const launch = require("./launch.cjs");   // VERIFY_ENGINE: chromium (default) or webkit
const url = process.argv[2], shots = process.argv[3];
const token = require("./token.cjs");   // the server's session: its cookie for this check's pages (token.browser)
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

  const browser = await launch();   // the server's session for this check's pages (token.browser, token.session)
  // The browser's own words carry a dataset key and a unit's name, so the page's part of the report is redacted too.
  const finest = await get(`/api/levels/${project.levels[project.levels.length - 1].level}/units`);
  const planted = [datasets[0].key, finest[0].name];
  const context = await browser.newContext({ viewport: { width: 1400, height: 900 }, acceptDownloads: true,
    userAgent: `Mozilla/5.0 (verify_report; ${planted.join("; ")})` });
  await context.grantPermissions(launch.clipboard, { origin: new URL(url).origin });   // the engine's (launch.cjs)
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
  // The third-party notices: what the server serves for this copy, shown in the page (or its sentence when it has none).
  const served = await fetch(new URL("manual/THIRD_PARTY_NOTICES.txt", url));
  const servedText = await served.text();
  const before = page.url();
  await about.locator("button", { hasText: "Show the third-party notices" }).click();
  if (served.ok) {
    const notices = page.locator("#settings-notices");
    ok(await notices.waitFor({ timeout: 10000 }).then(() => true, () => false) && await notices.inputValue() === servedText
      && await notices.evaluate((e) => e.readOnly), `About shows this copy's third-party notices in full, read-only (${servedText.length} characters)`);
    const [sbomDownload] = await Promise.all([page.waitForEvent("download"), about.locator("a", { hasText: "Save the SBOM" }).click()]);
    const sbom = JSON.parse(fs.readFileSync(await sbomDownload.path(), "utf8"));
    ok(sbomDownload.suggestedFilename() === "sbom.cdx.json" && sbom.bomFormat === "CycloneDX",
      `Save the SBOM downloads ${sbomDownload.suggestedFilename()}, CycloneDX ${sbom.specVersion}, ${sbom.components?.length} components`);
  } else {
    const said = about.locator(".notices-about [role=alert]");
    ok(served.status === 404 && await said.waitFor({ timeout: 10000 }).then(() => true, () => false)
      && (await said.textContent()).trim() === servedText.trim(), `this copy carries no notices, and About says so: ${servedText.trim()}`);
  }
  ok(page.url() === before, "the page stays where it was");
  ok(errors.length === 0, `no page error ${errors.join("; ")}`);

  // The manual, from About: a new tab at manual/ under this page's address.
  const origin = new URL(url).origin;
  const manualUrl = new URL("manual/", url).href;
  const elsewhere = [], refused = [], manualErrors = [];
  const watch = (p) => {
    p.on("request", (r) => { const u = new URL(r.url()); if (/^https?:$/.test(u.protocol) && u.origin !== origin) elsewhere.push(r.url()); });
    p.on("console", (m) => { if (/Content Security Policy|Refused to/i.test(m.text())) refused.push(m.text()); });
    p.on("pageerror", (e) => manualErrors.push(e.message));
  };
  const link = about.locator("a", { hasText: "The manual" });
  ok(await link.count() === 1 && new URL(await link.getAttribute("href"), page.url()).href === manualUrl,
    `About links to the manual at ${manualUrl}`);
  const [tab] = await Promise.all([context.waitForEvent("page"), link.click()]);
  watch(tab);
  const res = await tab.waitForEvent("load").then(() => fetch(manualUrl), () => null);
  ok(tab.url() === manualUrl, `the manual opens in a new tab at ${tab.url()}`);
  const h1 = tab.locator("h1", { hasText: "Anora's manual" });
  ok(await h1.waitFor({ timeout: 10000 }).then(() => true, () => false), "the manual's first page has its heading");
  ok(res !== null && /default-src 'self'/.test(res.headers.get("content-security-policy") ?? ""),
    "the manual carries the page's security policy");
  // Search, offline: the index and its worker come from this server.
  await tab.locator("a[data-bs-target='#mkdocs_search_modal']").first().click();
  const hit = tab.locator("#mkdocs-search-results a", { hasText: "What leaves this computer" });
  let found = false;      // the search reads key presses, and its index is built a moment after the page loads
  for (let i = 0; i < 10 && !found; i++) {
    await tab.locator("#mkdocs-search-query").fill("");
    await tab.locator("#mkdocs-search-query").pressSequentially("ledger");
    found = await hit.first().waitFor({ timeout: 1000 }).then(() => true, () => false);
  }
  ok(found, "the manual's search finds the ledger's page");
  await hit.first().click();
  ok(await tab.locator("h1", { hasText: "What leaves this computer" }).waitFor({ timeout: 10000 }).then(() => true, () => false),
    `a search result opens its page (${tab.url()})`);
  await tab.screenshot({ path: `${shots}/manual.png` });
  // The palette finds it too.
  await page.bringToFront();
  await page.keyboard.press("Escape");
  await page.keyboard.press("Control+k");
  await page.locator(".palette input").fill("manual");
  const entry = page.locator(".palette-item", { hasText: "The manual" });
  ok(await entry.count() === 1, "the palette finds The manual");
  const [tab2] = await Promise.all([context.waitForEvent("page"), entry.click()]);
  watch(tab2);
  await tab2.waitForLoadState("load");
  ok(tab2.url() === manualUrl && await tab2.locator("h1", { hasText: "Anora's manual" }).count() === 1,
    `the palette opens the manual (${tab2.url()})`);
  ok(elsewhere.length === 0, `the manual asks no other host${elsewhere.length ? ": " + elsewhere.slice(0, 5).join(", ") : ""}`);
  ok(refused.length === 0, `the policy refuses nothing on the manual's pages${refused.length ? ": " + refused[0] : ""}`);
  ok(manualErrors.length === 0, `no page error on the manual's pages ${manualErrors.join("; ")}`);
  console.log(out.join("\n"));
  const failed = out.filter((l) => l.startsWith("FAIL")).length;
  console.log(failed ? `${failed} failed` : "all passed");       // the line tools/ci/browser_checks.sh reports
  await browser.close();
})().catch((e) => { console.log(out.join("\n")); console.error(e); process.exit(1); });
