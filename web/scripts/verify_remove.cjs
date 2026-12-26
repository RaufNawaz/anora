// Browser check of removing data (Rauf's ruling on decision 5, Remove.tsx), against a running Anora server serving a
// THROWAWAY COPY of the demo project (Testland): district_values imported and used by logged test claude-1
// (welfare on clinics), nt_survey added with keys still to decide (the rail's dot). It moves files and writes
// recipes/retired.tsv in that copy, and puts everything back.
//
//   node web/scripts/verify_remove.cjs <server url> <screenshot folder> <the copy's folder>
//
// At 1400x900: opens Data; nt_survey's card offers "Discard nt_survey" and says Retire is not offered (no logged
// test used it); district_values's offers "Retire district_values" and says Discard is not offered, naming
// claude-1. Discards nt_survey: its card goes, the rail's dot clears, its files are in build/discarded/<date>/ and
// "Discarded" lists it; Undo puts every file back byte-identical and the dot returns. Retires district_values: its
// card says retired, its columns leave the map's Data picker, the Test form's outcome picker and Explore's (both
// opened before the retire, so their sheet is mounted already and must ask for the variables again), the log's
// chain still verifies and claude-1's specification re-runs on it (POST /api/analyses/rerun); Un-retire
// offers it again. No console error but the blocked basemap. Exits 1 on any failure.
const { chromium } = require("playwright");
const crypto = require("crypto");
const fs = require("fs");
const path = require("path");

const [url, outDir, folder] = process.argv.slice(2);
if (!url || !outDir || !folder) {
  console.error("usage: node verify_remove.cjs <server url> <screenshot folder> <the copy's folder>");
  process.exit(2);
}
fs.mkdirSync(outDir, { recursive: true });
const failures = [];
const fail = (m) => { failures.push(m); console.log(`  FAIL ${m}`); };
const ok = (m) => console.log(`  ok   ${m}`);
const text = async (loc) => (await loc.innerText()).replace(/\s+/g, " ").trim();
const W = { headers: { "X-Anora": "1" } };

/** Every file of the project with its SHA-256 (the log's lock file aside: it holds nothing). */
function files(root) {
  const out = {};
  const walk = (d) => {
    for (const e of fs.readdirSync(d, { withFileTypes: true })) {
      const p = path.join(d, e.name);
      if (e.isDirectory()) walk(p);
      else if (e.name !== "log.lock") out[path.relative(root, p)] = crypto.createHash("sha256").update(fs.readFileSync(p)).digest("hex");
    }
  };
  walk(root);
  return out;
}

(async () => {
  const browser = await chromium.launch();
  const page = await browser.newPage({ viewport: { width: 1400, height: 900 } });
  const errors = [];
  page.on("console", (m) => { if (m.type() === "error" && !/openfreemap|Failed to load resource|ERR_|basemap|style/i.test(m.text())) errors.push(m.text()); });
  page.on("pageerror", (e) => errors.push(String(e)));
  await page.goto(url);
  await page.waitForSelector(".rail-item[data-section=data]", { timeout: 60000 });
  const dot = () => page.locator(".rail-item[data-section=data] .rail-mark-dot").count();
  const card = (k) => page.locator("[data-host=data] article.dataset", { has: page.locator("h4", { hasText: new RegExp(`^${k} `) }) });
  if (!(await page.locator("#section-panel[data-section=data]:not([hidden])").count())) await page.locator(".rail-item[data-section=data]").click();
  await card("nt_survey").locator(".removal").waitFor({ timeout: 60000 });

  // --- each card offers the button that fits, and says why the other is not offered --------------------
  const nt = await text(card("nt_survey").locator(".removal"));
  if (!/^Discard nt_survey Retire is not offered: no logged test used it/.test(nt)) fail(`nt_survey: "${nt}"`);
  else ok(`nt_survey: ${nt}`);
  const dv = await text(card("district_values").locator(".removal"));
  if (!/^Retire district_values Discard is not offered: logged test claude-1 used it/.test(dv)) fail(`district_values: "${dv}"`);
  else ok(`district_values: ${dv}`);
  if (!(await dot())) fail("the rail's dot is not there before (nt_survey has keys to decide)");
  await page.screenshot({ path: path.join(outDir, "remove-before.png") });

  // --- discard, then Undo -------------------------------------------------------------------------------
  const before = files(folder);
  await card("nt_survey").getByRole("button", { name: "Discard nt_survey" }).click();
  await page.locator("[data-host=data] .discarded li", { hasText: "nt_survey" }).waitFor({ timeout: 30000 });
  if (await card("nt_survey").count()) fail("nt_survey's card is still listed after the discard");
  if (await dot()) fail("the rail's dot is still there after the discard");
  else ok("discarded: the card is gone and the rail's dot cleared");
  const after = files(folder);
  const moved = Object.keys(before).filter((k) => !(k in after));
  const kept = moved.filter((k) => Object.keys(after).some((a) => a.startsWith("build/discarded/") && a.endsWith(k) && after[a] === before[k]));
  if (!moved.includes("recipes/nt_survey.toml") || kept.length !== moved.length) fail(`moved ${JSON.stringify(moved)}; kept ${JSON.stringify(kept)}`);
  else ok(`${moved.length} files moved to build/discarded/, every byte kept: ${moved.join(", ")}`);
  await page.screenshot({ path: path.join(outDir, "remove-discarded.png") });
  await page.locator("[data-host=data] .discarded").getByRole("button", { name: "Undo: put nt_survey back" }).click();
  await card("nt_survey").locator(".removal").waitFor({ timeout: 30000 });
  const back = files(folder);
  const differ = [...new Set([...Object.keys(before), ...Object.keys(back)])].filter((k) => before[k] !== back[k]);
  if (differ.length) fail(`after Undo these differ: ${differ.join(", ")}`);
  else ok("Undo: every file back byte-identical");
  if (!(await dot())) fail("the rail's dot did not come back with nt_survey");
  if (await page.locator("[data-host=data] .discarded").count()) fail("the Discarded list still shows after Undo");

  // --- retire, then un-retire ----------------------------------------------------------------------------
  // Test and Explore first: the sheet they share stays mounted once opened, so the retire must reach it.
  const RETIRED = ["welfare", "clinics", "lights", "population"];
  await page.locator(".rail-item[data-section=test]").click();
  await page.waitForSelector("#cj-y option[value=welfare]", { state: "attached", timeout: 60000 })
    .then(() => ok("before the retire the outcome picker offers welfare"), () => fail("before the retire the outcome picker does not offer welfare"));
  await page.locator(".rail-item[data-section=explore]").click();
  await page.waitForSelector("#ex-x option[value=welfare]", { state: "attached", timeout: 60000 })
    .then(() => ok("and Explore offers it"), () => fail("before the retire Explore does not offer welfare"));
  await page.locator(".rail-item[data-section=data]").click();
  await card("district_values").getByRole("button", { name: "Retire district_values" }).click();
  await card("district_values").getByRole("button", { name: "Un-retire district_values" }).waitFor({ timeout: 30000 });
  const rt = await text(card("district_values").locator(".removal"));
  if (!/^Retired \d{4}-\d\d-\d\d.*hidden from the pickers.*the test that used it \(claude-1\) can be re-run/.test(rt)) fail(`retired card: "${rt}"`);
  else ok(`retired: ${rt}`);
  if (await card("district_values").locator(".column-list").count()) fail("the retired dataset still offers its columns for the map");
  const picker = await page.locator("label.data-pick select option").evaluateAll((os) => os.map((o) => o.value)).catch(() => []);
  if (picker.some((v) => v.startsWith("district_values"))) fail(`the map's Data picker still offers ${picker.join(", ")}`);
  else ok("the map's Data picker offers none of its columns");
  if (!fs.readFileSync(path.join(folder, "recipes", "retired.tsv"), "utf8").startsWith("key\tretired\tby\ndistrict_values\t")) fail("recipes/retired.tsv");
  await page.screenshot({ path: path.join(outDir, "remove-retired.png") });

  const gone = (sel) => page.waitForFunction(([s, keys]) => ![...document.querySelectorAll(`${s} option`)].some((o) => keys.includes(o.value)),
    [sel, RETIRED], { timeout: 15000 }).catch(() => {});
  await page.locator(".rail-item[data-section=test]").click();
  await page.waitForSelector("#cj-y", { timeout: 60000 });
  await gone("#cj-y");
  const outcomes = await page.locator("#cj-y option").evaluateAll((os) => os.map((o) => o.value));
  if (outcomes.some((v) => RETIRED.includes(v))) fail(`the outcome picker offers ${outcomes.join(", ")}`);
  else ok(`the outcome picker leaves out welfare, clinics, lights and population (${outcomes.filter(Boolean).length} offered)`);
  await page.locator(".rail-item[data-section=explore]").click();
  await page.waitForSelector("#ex-x", { timeout: 60000 });
  await gone("#ex-x");
  const ex = await page.locator("#ex-x option").evaluateAll((os) => os.map((o) => o.value));
  if (ex.some((v) => RETIRED.includes(v))) fail(`Explore offers ${ex.join(", ")}`);
  else ok("Explore leaves them out too");

  const a = await (await page.request.get(`${url}api/analyses`)).json();
  if (!a.chain?.ok) fail(`the log's chain: ${JSON.stringify(a.chain)}`);
  else ok("the log's chain still verifies");
  const old = a.entries.find((e) => e.id === "claude-1");
  const job = await (await page.request.post(`${url}api/analyses/rerun`, { ...W, data: old.spec })).json();
  let res = null;
  for (let i = 0; i < 300 && !res; i++) {
    const j = await (await page.request.get(`${url}api/jobs/${job.job}`)).json();
    if (j.state === "done" || j.state === "failed") res = j;
    else await page.waitForTimeout(500);
  }
  if (!res || res.state !== "done" || res.result.ran !== 1) fail(`the re-run of claude-1: ${JSON.stringify(res)}`);
  else {
    const a2 = await (await page.request.get(`${url}api/analyses`)).json();
    const e2 = a2.entries.find((e) => e.id === res.result.ids[0]);
    if (!a2.chain.ok || e2.dataId !== old.dataId) fail(`re-run ${res.result.ids[0]}: data id ${e2?.dataId}, chain ${a2.chain.ok}`);
    else ok(`claude-1 re-runs on the retired dataset as ${res.result.ids[0]}, same data id, chain intact`);
  }

  await page.locator(".rail-item[data-section=data]").click();
  await card("district_values").getByRole("button", { name: "Un-retire district_values" }).click();
  await card("district_values").getByRole("button", { name: "Retire district_values" }).waitFor({ timeout: 30000 });
  if (fs.existsSync(path.join(folder, "recipes", "retired.tsv"))) fail("recipes/retired.tsv is still there after un-retiring");
  const cols = await card("district_values").locator(".column-list").waitFor({ timeout: 10000 }).then(() => true, () => false);
  await page.screenshot({ path: path.join(outDir, "remove-unretired.png") });
  if (!cols) fail("un-retired, its columns are not offered for the map");
  else ok("un-retired: its columns are offered again");

  if (errors.length) fail(`console errors: ${errors.join(" | ")}`);
  await browser.close();
  console.log(failures.length ? `${failures.length} FAIL` : "all ok");
  process.exit(failures.length ? 1 : 0);
})().catch((e) => { console.error(e); process.exit(1); });
