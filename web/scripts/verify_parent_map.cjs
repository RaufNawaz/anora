// Browser check of mapping a parent value in the match review (decision 18, ParentMap.tsx), against a
// running Anora server serving a THROWAWAY COPY of the fixture's project (VERIFY_FIXTURE, fixture.cjs; the sample in
// CI: tools/ci/browser_checks.sh). It adds the fixture's parents dataset itself (Testland's parent_survey.csv:
// provinces spelt "Moor", "Marsh", "Fell", "North"; "Fallowfeld" misspelt; "Nowhere Hills" in no province), nothing
// decided, and writes matches/ and a layer into the copy.
//
//   node web/scripts/verify_parent_map.cjs <server url> <screenshot folder>
//
// At 1400x900: opens Data, reviews the dataset, finds an offer for each of the fixture's parent values that lists
// the keys it would turn exact before any key is pressed (Testland: "Fell" -> Eastfell: Ashgrove; "Marsh" ->
// Saltmarsh: MARROW BAY, Nettlecombe; "Moor" -> Highmoor: Alder Cross) and the orphan's parent ("North") with
// nothing to map it to; maps each with Enter on its row (one keystroke each); finds the keys they turn exact in the
// Exact table, each naming the mapped parent, the fuzzy key still to decide and the orphan unmatched, and the
// mappings recorded with the person's name (GET .../parents); confirms the fuzzy key with its own Enter, leaves the
// orphan out with x, imports (no check FAILs, the parent mapping counted in the exact line), undoes nothing. No
// console error but the blocked basemap. Exits 1 on any failure.
const launch = require("./launch.cjs");   // VERIFY_ENGINE: chromium (default) or webkit
const token = require("./token.cjs");
const fs = require("fs");
const path = require("path");

const [url, outDir] = process.argv.slice(2);
if (!url || !outDir) {
  console.error("usage: node verify_parent_map.cjs <server url> <screenshot folder>");
  process.exit(2);
}
fs.mkdirSync(outDir, { recursive: true });
const FX = require("./fixture.cjs");
const P = FX.parents;
if (!P) {
  console.error(`the fixture (${path.basename(FX.path)}) names no parents dataset: set VERIFY_FIXTURE=web/scripts/fixtures/testland.json`);
  process.exit(2);
}
const KEY = P.key;
const OFFERS = [...P.offers].sort((a, b) => (a.parent < b.parent ? -1 : 1));
const TURNED = OFFERS.flatMap((o) => o.turns).sort();
const q = (t) => `\u201c${t}\u201d`;
const failures = [];
const fail = (m) => { failures.push(m); console.log(`  FAIL ${m}`); };
const ok = (m) => console.log(`  ok   ${m}`);
const text = async (loc) => (await loc.innerText()).replace(/\s+/g, " ").trim();

(async () => {
  const browser = await launch();   // the server's session for this check's pages (token.browser, token.session)
  const page = await browser.newPage({ viewport: { width: 1400, height: 900 } });
  const errors = [];
  page.on("console", (m) => { if (m.type() === "error" && !/openfreemap|Failed to load resource|ERR_|basemap|style/i.test(m.text())) errors.push(m.text()); });
  page.on("pageerror", (e) => errors.push(String(e)));
  // The dataset added through the API as a person would by hand, nothing decided.
  const W = { headers: { ...(await token(url)) } };
  const pre = await (await page.request.post(`${url}api/datasets?filename=${encodeURIComponent(path.basename(P.file))}`,
    { ...W, data: fs.readFileSync(P.file) })).json();
  const m = await page.request.post(`${url}api/datasets/${KEY}/match`, { ...W, data: { sha256: pre.sha256, filename: pre.filename,
    level: FX.level, key_column: FX.key_column, by: "name", parent_column: P.column } });
  if (!m.ok()) throw new Error(`adding ${KEY}: ${m.status()} ${await m.text()}`);
  await page.goto(url);
  await page.waitForSelector(".rail-item[data-section=data]", { timeout: 60000 });
  if (!(await page.locator("#section-panel[data-section=data]:not([hidden])").count())) await page.locator(".rail-item[data-section=data]").click();
  await page.locator("[data-host=data] .cj-view", { hasText: "Datasets" }).click();     // Data opens on the Study home
  await page.locator("[data-host=data] article.dataset", { hasText: KEY }).getByRole("button", { name: "Review the matches" }).click();
  await page.waitForSelector("[data-host=data] .parent-map .parent-row", { timeout: 60000 });

  // --- before any key: every row each mapping would turn exact is listed ----------------------------
  const offers = await page.locator("[data-host=data] .parent-row.is-pending").evaluateAll((rows) => rows.map((r) => ({
    parent: r.dataset.parent, head: r.querySelector(".match-key")?.textContent?.replace(/\s+/g, " ").trim(),
    turns: r.querySelector(".turns-exact")?.textContent?.replace(/\s+/g, " ").trim() })));
  const want = OFFERS.map((o) => ({ parent: o.parent, head: `Map ${q(o.parent)} \u2192 ${o.name}?`, turns: `Turns exact: ${o.turns.join(", ")}` }));
  offers.sort((a, b) => (a.parent < b.parent ? -1 : 1));          // the page lists them in its keys' order
  if (JSON.stringify(offers) !== JSON.stringify(want)) fail(`offers ${JSON.stringify(offers)}; want ${JSON.stringify(want)}`);
  else ok(`${want.length} offers, each listing the keys it turns exact before Enter`);
  const orphan = await text(page.locator(`[data-host=data] .parent-row[data-parent="${P.orphan.parent}"]`));
  if (!new RegExp(`no ${FX.fe} in the frame to map it to`).test(orphan)) fail(`${P.orphan.parent} reads "${orphan}"`);
  else ok(`${q(P.orphan.parent)}: ${orphan}`);
  const intro = await text(page.locator("[data-host=data] .parent-map > .note"));
  const values = [...OFFERS.map((o) => o.parent), P.orphan.parent].sort();
  const listed = intro.match(/(\d+) values the frame does not: ([^.]*)\./);
  const named = listed ? [...listed[2].matchAll(/\u201c([^\u201d]*)\u201d/g)].map((x) => x[1]).sort() : [];
  if (!listed || listed[1] !== String(values.length) || JSON.stringify(named) !== JSON.stringify(values)) fail(`intro "${intro}"`);
  else ok(`intro: ${listed[0]}`);
  if (fs.existsSync(outDir)) await page.screenshot({ path: path.join(outDir, "parent-map-before.png"), fullPage: false });
  const before = await (await page.request.get(`${url}api/datasets/${KEY}/parents`)).json();
  if (before.maps.length) fail("a mapping was recorded before any key was pressed");

  // --- one Enter per parent value ---------------------------------------------------------------------
  for (const parent of OFFERS.map((o) => o.parent)) {
    const row = page.locator(`[data-host=data] .parent-row.is-pending[data-parent="${parent}"]`);
    await row.focus();
    await page.keyboard.press("Enter");
    await page.waitForSelector(`[data-host=data] .parent-row.is-decided[data-parent="${parent}"]`, { timeout: 30000 });
  }
  ok(`${OFFERS.length} keystrokes, ${OFFERS.length} mappings`);
  const states = await page.locator("[data-host=data] .match-row[data-id]").evaluateAll((rows) => Object.fromEntries(rows.map((r) => [
    r.dataset.id.split("\u0000")[0], r.querySelector(".match-state")?.textContent?.replace(/\s+/g, " ").trim()])));
  const exactRows = await page.locator("[data-host=data] details.match-group tbody tr").evaluateAll((rows) => rows.map((r) => r.textContent));
  const exact = exactRows.map((t) => t.split(" (")[0]).sort();
  const exactN = await text(page.locator("[data-host=data] .match .facts div", { hasText: /^Exact/ }).locator("dd"));
  if (JSON.stringify(exact) !== JSON.stringify(TURNED) || exactN !== String(TURNED.length)
      || !exactRows.every((t) => /mapped to '.+' by a person/.test(t))) fail(`exact after mapping (${exactN}): ${JSON.stringify(exactRows)}`);
  else ok(`${TURNED.length} keys exact, each saying its parent was mapped by a person: ${exact.join(", ")}`);
  const first = OFFERS[0].parent;
  if (await page.locator(`[data-host=data] .parent-row[data-parent="${first}"]`, { hasText: `no ${FX.fe}` }).count()) fail(`mapped ${first} reads as having no ${FX.fe}`);
  if (states[P.fuzzy] !== "To decide" || states[P.orphan.key] !== "To decide") fail(`${P.fuzzy} "${states[P.fuzzy]}", ${P.orphan.key} "${states[P.orphan.key]}"`);
  else ok(`${P.fuzzy} still asks; ${P.orphan.key} stays to decide`);
  const after = await (await page.request.get(`${url}api/datasets/${KEY}/parents`)).json();
  const rec = after.maps.map((m) => `${m.source_parent}>${m.unit_id}:${m.rows.join("|")}:${m.by ? "by" : ""}`);
  if (JSON.stringify(rec) !== JSON.stringify(OFFERS.map((o) => `${o.parent}>${o.unit}:${o.turns.join("|")}:by`))) fail(`recorded ${JSON.stringify(after.maps)}`);
  else ok(`recorded with the rows and by "${after.maps[0].by}"`);
  const decided = await text(page.locator(`[data-host=data] .parent-row.is-decided[data-parent="${first}"] .match-state`));
  if (!/^Mapped by \S+ on \d{4}-\d\d-\d\d$/.test(decided)) fail(`decided line "${decided}"`);
  await page.screenshot({ path: path.join(outDir, "parent-map-after.png"), fullPage: false });

  // --- the fuzzy name still takes its own Enter; the rest is the old screen ---------------------------
  const row = (k) => `[data-host=data] .match-row[data-id^="${k}"]`;
  await page.locator(row(P.fuzzy)).focus();
  await page.keyboard.press("Enter");
  await page.waitForFunction((s) => /Confirmed/.test(document.querySelector(`${s} .match-state`)?.textContent ?? ""), row(P.fuzzy), { timeout: 30000 });
  await page.locator(row(P.orphan.key)).focus();
  await page.keyboard.press("x");
  await page.waitForFunction((s) => /Left out/.test(document.querySelector(`${s} .match-state`)?.textContent ?? ""), row(P.orphan.key), { timeout: 30000 });
  await page.locator("[data-host=data] .match .data-actions button", { hasText: "Import" }).click();
  await page.waitForSelector("[data-host=data] .imported", { timeout: 60000 });
  const checks = await page.locator("[data-host=data] .imported").innerText();
  if (/FAIL/.test(checks) && !/No check FAILed/.test(checks)) fail("a check FAILed after mapping");
  else ok("imported; no check FAILed");
  if (!new RegExp(`(1|${TURNED.length}) by name under a parent mapped by a person`).test(checks)) fail("the exact line does not count the mapped parent");
  else ok("the checks count the keys matched under a mapped parent");
  await page.screenshot({ path: path.join(outDir, "parent-map-imported.png"), fullPage: false });

  if (errors.length) fail(`console errors: ${errors.join(" | ")}`);
  await browser.close();
  console.log(failures.length ? `${failures.length} failure(s)` : "verify_parent_map: all passed");
  process.exit(failures.length ? 1 : 0);
})().catch((e) => {
  console.error(e);
  process.exit(1);
});
