// Browser check of mapping a parent value in the match review (decision 18, ParentMap.tsx), against a
// running Anora server serving a THROWAWAY COPY of the demo project (Testland: Westprovinz P1 with
// West Lower and West Upper, Østprovins P2 with East Lower, East Upper and Island) with its dataset
// nt_survey (nt_survey.csv: provinces spelt "West", "East", "Island", "North"; "West Uppr" misspelt;
// "North Hills" in no province) added and nothing decided. It writes matches/ and a layer into it.
//
//   node web/scripts/verify_parent_map.cjs <server url> <screenshot folder>
//
// At 1400x900: opens Data, reviews nt_survey, finds three offers that list the keys each would turn
// exact before any key is pressed ("West" -> Westprovinz: West Lower; "East" -> Østprovins: EAST LOWER,
// East Upper; "Island" -> Østprovins: Island) and "North" with nothing to map it to; maps each with
// Enter on its row (three keystrokes); finds four keys exact, West Uppr still to decide and North
// Hills unmatched (the four in the Exact table, each naming the mapped parent), and the three mappings recorded with the person's name (GET .../parents); confirms
// West Uppr with its own Enter, leaves North Hills out with x, imports (no check FAILs, the parent
// mapping counted in the exact line), undoes nothing. No console error but the blocked basemap.
// Exits 1 on any failure.
const { chromium } = require("playwright");
const fs = require("fs");
const path = require("path");

const [url, outDir] = process.argv.slice(2);
if (!url || !outDir) {
  console.error("usage: node verify_parent_map.cjs <server url> <screenshot folder>");
  process.exit(2);
}
fs.mkdirSync(outDir, { recursive: true });
const KEY = "nt_survey";
const failures = [];
const fail = (m) => { failures.push(m); console.log(`  FAIL ${m}`); };
const ok = (m) => console.log(`  ok   ${m}`);
const text = async (loc) => (await loc.innerText()).replace(/\s+/g, " ").trim();

(async () => {
  const browser = await chromium.launch();
  const page = await browser.newPage({ viewport: { width: 1400, height: 900 } });
  const errors = [];
  page.on("console", (m) => { if (m.type() === "error" && !/openfreemap|Failed to load resource|ERR_|basemap|style/i.test(m.text())) errors.push(m.text()); });
  page.on("pageerror", (e) => errors.push(String(e)));
  await page.goto(url);
  await page.waitForSelector(".rail-item[data-section=data]", { timeout: 60000 });
  if (!(await page.locator("#section-panel[data-section=data]:not([hidden])").count())) await page.locator(".rail-item[data-section=data]").click();
  await page.locator("[data-host=data] article.dataset", { hasText: KEY }).getByRole("button", { name: "Review the matches" }).click();
  await page.waitForSelector("[data-host=data] .parent-map .parent-row", { timeout: 60000 });

  // --- before any key: every row each mapping would turn exact is listed ----------------------------
  const offers = await page.locator("[data-host=data] .parent-row.is-pending").evaluateAll((rows) => rows.map((r) => ({
    parent: r.dataset.parent, head: r.querySelector(".match-key")?.textContent?.replace(/\s+/g, " ").trim(),
    turns: r.querySelector(".turns-exact")?.textContent?.replace(/\s+/g, " ").trim() })));
  const want = [
    { parent: "East", head: "Map “East” → Østprovins?", turns: "Turns exact: EAST LOWER, East Upper" },
    { parent: "Island", head: "Map “Island” → Østprovins?", turns: "Turns exact: Island" },
    { parent: "West", head: "Map “West” → Westprovinz?", turns: "Turns exact: West Lower" },
  ];
  if (JSON.stringify(offers) !== JSON.stringify(want)) fail(`offers ${JSON.stringify(offers)}; want ${JSON.stringify(want)}`);
  else ok("three offers, each listing the keys it turns exact before Enter");
  const north = await text(page.locator("[data-host=data] .parent-row[data-parent=North]"));
  if (!/no province in the frame to map it to/.test(north)) fail(`North reads "${north}"`);
  else ok(`"North": ${north}`);
  const intro = await text(page.locator("[data-host=data] .parent-map > .note"));
  if (!/4 values the frame does not: “East”, “Island”, “North”, “West”/.test(intro)) fail(`intro "${intro}"`);
  if (fs.existsSync(outDir)) await page.screenshot({ path: path.join(outDir, "parent-map-before.png"), fullPage: false });
  const before = await (await page.request.get(`${url}api/datasets/${KEY}/parents`)).json();
  if (before.maps.length) fail("a mapping was recorded before any key was pressed");

  // --- one Enter per parent value ---------------------------------------------------------------------
  for (const parent of ["West", "East", "Island"]) {
    const row = page.locator(`[data-host=data] .parent-row.is-pending[data-parent="${parent}"]`);
    await row.focus();
    await page.keyboard.press("Enter");
    await page.waitForSelector(`[data-host=data] .parent-row.is-decided[data-parent="${parent}"]`, { timeout: 30000 });
  }
  ok("three keystrokes, three mappings");
  const states = await page.locator("[data-host=data] .match-row[data-id]").evaluateAll((rows) => Object.fromEntries(rows.map((r) => [
    r.dataset.id.split("\u0000")[0], r.querySelector(".match-state")?.textContent?.replace(/\s+/g, " ").trim()])));
  const exactRows = await page.locator("[data-host=data] details.match-group tbody tr").evaluateAll((rows) => rows.map((r) => r.textContent));
  const exact = exactRows.map((t) => t.split(" (")[0]).sort();
  const exactN = await text(page.locator("[data-host=data] .match .facts div", { hasText: /^Exact/ }).locator("dd"));
  if (JSON.stringify(exact) !== JSON.stringify(["EAST LOWER", "East Upper", "Island", "West Lower"]) || exactN !== "4"
      || !exactRows.every((t) => /mapped to '.+' by a person/.test(t))) fail(`exact after mapping (${exactN}): ${JSON.stringify(exactRows)}`);
  else ok(`four keys exact, each saying its parent was mapped by a person: ${exact.join(", ")}`);
  if (await page.locator("[data-host=data] .parent-row[data-parent=West]", { hasText: "no province" }).count()) fail("mapped West reads as having no province");
  if (states["West Uppr"] !== "To decide" || states["North Hills"] !== "To decide") fail(`West Uppr "${states["West Uppr"]}", North Hills "${states["North Hills"]}"`);
  else ok("West Uppr still asks; North Hills stays to decide");
  const after = await (await page.request.get(`${url}api/datasets/${KEY}/parents`)).json();
  const rec = after.maps.map((m) => `${m.source_parent}>${m.unit_id}:${m.rows.join("|")}:${m.by ? "by" : ""}`);
  if (JSON.stringify(rec) !== JSON.stringify(["East>P2:EAST LOWER|East Upper:by", "Island>P2:Island:by", "West>P1:West Lower:by"])) fail(`recorded ${JSON.stringify(after.maps)}`);
  else ok(`recorded with the rows and by "${after.maps[0].by}"`);
  const decided = await text(page.locator("[data-host=data] .parent-row.is-decided[data-parent=West] .match-state"));
  if (!/^Mapped by \S+ on \d{4}-\d\d-\d\d$/.test(decided)) fail(`decided line "${decided}"`);
  await page.screenshot({ path: path.join(outDir, "parent-map-after.png"), fullPage: false });

  // --- the fuzzy name still takes its own Enter; the rest is the old screen ---------------------------
  await page.locator('[data-host=data] .match-row[data-id^="West Uppr"]').focus();
  await page.keyboard.press("Enter");
  await page.waitForFunction(() => /Confirmed/.test(document.querySelector('[data-host=data] .match-row[data-id^="West Uppr"] .match-state')?.textContent ?? ""), null, { timeout: 30000 });
  await page.locator('[data-host=data] .match-row[data-id^="North Hills"]').focus();
  await page.keyboard.press("x");
  await page.waitForFunction(() => /Left out/.test(document.querySelector('[data-host=data] .match-row[data-id^="North Hills"] .match-state')?.textContent ?? ""), null, { timeout: 30000 });
  await page.locator("[data-host=data] .match .data-actions button", { hasText: "Import" }).click();
  await page.waitForSelector("[data-host=data] .imported", { timeout: 60000 });
  const checks = await page.locator("[data-host=data] .imported").innerText();
  if (/FAIL/.test(checks) && !/No check FAILed/.test(checks)) fail("a check FAILed after mapping");
  else ok("imported; no check FAILed");
  if (!/1 by name under a parent mapped by a person|4 by name under a parent mapped by a person/.test(checks)) fail("the exact line does not count the mapped parent");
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
