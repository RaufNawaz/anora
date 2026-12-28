// Browser check of removing data (Rauf's ruling on decision 5, Remove.tsx), against a running Anora server serving a
// THROWAWAY COPY of the fixture's project (VERIFY_FIXTURE, fixture.cjs; the sample in CI) with the fixture's datasets
// imported (`node web/scripts/fixture.cjs <url>`, as tools/ci/browser_checks.sh does). It logs a test of the outcome
// on the values dataset's column (so a logged test used both) and adds the values file again under PENDING, its
// column renamed, matched with keys still to decide (the rail's dot); it moves files and writes recipes/retired.tsv in that copy, and puts
// everything back.
//
//   node web/scripts/verify_remove.cjs <server url> <screenshot folder> <the copy's folder>
//
// At 1400x900: opens Data, then its Datasets tab (Data opens on the Study home); PENDING's card offers "Discard
// PENDING" and says Retire is not offered (no logged test used it); the values dataset's offers "Retire <it>" and says Discard is not offered, naming the test. Discards
// PENDING: its card goes, the rail's dot clears, its files are in build/discarded/<date>/ and "Discarded" lists it;
// Undo puts every file back byte-identical and the dot returns. Retires the values dataset: its card says retired,
// its columns leave the map's Data picker, Browse all variables (decision 5, PLAN_1_0 LEFT-2), the Test form's
// outcome picker and Explore's (both opened before the retire, so their sheet is mounted already and must ask for
// the variables again), the log's chain still verifies and the test's specification re-runs on it (POST
// /api/analyses/rerun); Un-retire offers it again. No console error but the blocked basemap. Exits 1 on any failure.
const launch = require("./launch.cjs");   // VERIFY_ENGINE: chromium (default) or webkit
const token = require("./token.cjs");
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
/** A change's headers: the launch's token, read from the page once the check starts. */
const W = { headers: { "X-Anora": "" } };
const FX = require("./fixture.cjs");
const PENDING = `${FX.values.key}_pending`;
const VALUES = FX.values.key;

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
  Object.assign(W.headers, await token(url));
  const browser = await launch();   // the server's session for this check's pages (token.browser, token.session)
  const page = await browser.newPage({ viewport: { width: 1400, height: 900 } });
  const errors = [];
  page.on("console", (m) => { if (m.type() === "error" && !/openfreemap|Failed to load resource|ERR_|basemap|style/i.test(m.text())) errors.push(m.text()); });
  page.on("pageerror", (e) => errors.push(String(e)));
  // The test that uses the values dataset, and the pending dataset, through the API.
  const call = async (method, p, data) => {
    const r = await page.request.fetch(`${url}${p}`, { method, ...W, ...(data === undefined ? {} : { data }) });
    if (!r.ok()) throw new Error(`${method} ${p}: ${r.status()} ${await r.text()}`);
    return r.json();
  };
  const sets = await call("GET", "api/datasets");
  // Datasets of the project's own with keys to decide keep the rail's dot after PENDING goes (the sample's survey).
  const waitingKeys = (list) => list.filter((d) => !d.retired && (d.unresolved > 0 || d.failed)).map((d) => d.key).sort();
  const waiting = waitingKeys(sets);
  const columns = (k) => sets.find((d) => d.key === k)?.columns.map((c) => c.name) ?? [];
  const RETIRED = columns(VALUES);
  const [x, y] = [RETIRED[0], columns(FX.outcome.key)[0]];
  if (!x || !y) throw new Error(`import the fixture's datasets first (node web/scripts/fixture.cjs ${url})`);
  const unit = (await call("GET", "api/variables")).units.find((u) => u.level === FX.level)?.key;
  const { job: logJob } = await call("POST", "api/conjectures", {
    statement: `${FX.unit_label}s with higher ${x} have higher ${y} (removing data)`, unit, y: { key: y, tf: "none" },
    x: [{ key: x, tf: "none", sign: "+" }], c: [], model: "ols", se: "hc1", fe: null, exposure: null, weights: "contig",
    k: 6, perms: 199, mperms: 199, seed: 11, places: null, composite: null });
  let ID = null;
  for (let i = 0; i < 300 && !ID; i++) {
    const j = await call("GET", `api/jobs/${logJob}`);
    if (j.state === "failed") throw new Error(`the test was not run: ${j.error}`);
    if (j.state === "done") ID = j.result.id;
    else await page.waitForTimeout(500);
  }
  // The values file under a column name of its own (a variable key names one dataset's column), its keys as they are.
  const [head, ...rows] = fs.readFileSync(FX.values.file, "utf8").split("\n");
  const csv = [head.split(",").map((c) => (c === FX.key_column ? c : `${c}_pending`)).join(","), ...rows].join("\n");
  const pre = await call("POST", `api/datasets?filename=${PENDING}.csv`, Buffer.from(csv, "utf8"));
  await call("POST", `api/datasets/${PENDING}/match`, { sha256: pre.sha256, filename: pre.filename, level: FX.level, key_column: FX.key_column, by: "name" });
  ok(`test ${ID} logged on ${x} and ${y}; ${PENDING} added with keys to decide`);

  await page.goto(url);
  await page.waitForSelector(".rail-item[data-section=data]", { timeout: 60000 });
  const dot = () => page.locator(".rail-item[data-section=data] .rail-mark-dot").count();
  const card = (k) => page.locator("[data-host=data] article.dataset", { has: page.locator("h4", { hasText: new RegExp(`^${k} `) }) });
  if (!(await page.locator("#section-panel[data-section=data]:not([hidden])").count())) await page.locator(".rail-item[data-section=data]").click();
  await page.locator("[data-host=data] .cj-view", { hasText: "Datasets" }).click();     // Data opens on the Study home
  await card(PENDING).locator(".removal").waitFor({ timeout: 60000 });

  // --- each card offers the button that fits, and says why the other is not offered --------------------
  const nt = await text(card(PENDING).locator(".removal"));
  if (!nt.startsWith(`Discard ${PENDING} Retire is not offered: no logged test used it`)) fail(`${PENDING}: "${nt}"`);
  else ok(`${PENDING}: ${nt}`);
  const dv = await text(card(VALUES).locator(".removal"));
  if (!dv.startsWith(`Retire ${VALUES} Discard is not offered: logged test ${ID} used it`)) fail(`${VALUES}: "${dv}"`);
  else ok(`${VALUES}: ${dv}`);
  if (!(await dot())) fail(`the rail's dot is not there before (${PENDING} has keys to decide)`);
  await page.screenshot({ path: path.join(outDir, "remove-before.png") });

  // --- discard, then Undo -------------------------------------------------------------------------------
  const before = files(folder);
  await card(PENDING).getByRole("button", { name: `Discard ${PENDING}` }).click();
  await page.locator("[data-host=data] .discarded li", { hasText: PENDING }).waitFor({ timeout: 30000 });
  if (await card(PENDING).count()) fail(`${PENDING}'s card is still listed after the discard`);
  // PENDING's own share of the dot: the server counts it no more (on the sample the dot stays for its own survey).
  const left = waitingKeys(await call("GET", "api/datasets"));
  if (left.includes(PENDING)) fail(`${PENDING} still counts toward the keys to decide after the discard: ${left.join(", ")}`);
  else if (left.join() !== waiting.join()) fail(`keys to decide after the discard in ${left.join(", ") || "none"}, before ${PENDING} came in ${waiting.join(", ") || "none"}`);
  else if (Boolean(await dot()) !== waiting.length > 0) fail(waiting.length ? `the rail's dot went, ${waiting.join(", ")} still to decide` : "the rail's dot is still there after the discard");
  else ok(`discarded: the card is gone, ${PENDING} no longer counts toward the keys to decide, and the rail's dot ${waiting.length ? `stays for ${waiting.join(", ")}` : "cleared"}`);
  const after = files(folder);
  const moved = Object.keys(before).filter((k) => !(k in after));
  const kept = moved.filter((k) => Object.keys(after).some((a) => a.startsWith("build/discarded/") && a.endsWith(k) && after[a] === before[k]));
  if (!moved.includes(`recipes/${PENDING}.toml`) || kept.length !== moved.length) fail(`moved ${JSON.stringify(moved)}; kept ${JSON.stringify(kept)}`);
  else ok(`${moved.length} files moved to build/discarded/, every byte kept: ${moved.join(", ")}`);
  await page.screenshot({ path: path.join(outDir, "remove-discarded.png") });
  await page.locator("[data-host=data] .discarded").getByRole("button", { name: `Undo: put ${PENDING} back` }).click();
  await card(PENDING).locator(".removal").waitFor({ timeout: 30000 });
  const back = files(folder);
  const differ = [...new Set([...Object.keys(before), ...Object.keys(back)])].filter((k) => before[k] !== back[k]);
  if (differ.length) fail(`after Undo these differ: ${differ.join(", ")}`);
  else ok("Undo: every file back byte-identical");
  if (!(await dot())) fail(`the rail's dot did not come back with ${PENDING}`);
  if (await page.locator("[data-host=data] .discarded").count()) fail("the Discarded list still shows after Undo");

  // --- retire, then un-retire ----------------------------------------------------------------------------
  // Test and Explore first: the sheet they share stays mounted once opened, so the retire must reach it.
  await page.locator(".rail-item[data-section=test]").click();
  await page.waitForSelector(`#cj-y option[value="${x}"]`, { state: "attached", timeout: 60000 })
    .then(() => ok(`before the retire the outcome picker offers ${x}`), () => fail(`before the retire the outcome picker does not offer ${x}`));
  await page.locator(".rail-item[data-section=explore]").click();
  await page.waitForSelector(`#ex-x option[value="${x}"]`, { state: "attached", timeout: 60000 })
    .then(() => ok("and Explore offers it"), () => fail(`before the retire Explore does not offer ${x}`));
  await page.locator(".rail-item[data-section=data]").click();
  const browsed = async () => {
    await page.locator("[data-host=data] .browse-all").click();
    await page.waitForSelector("[data-host=data] .browse-table th[title]", { timeout: 30000 });
    const keys = await page.locator("[data-host=data] .browse-table th[title]").evaluateAll((ts) => ts.map((t) => t.title));
    await page.locator("[data-host=data] .cj-view", { hasText: "Datasets" }).click();
    return keys;
  };
  const before2 = await browsed();
  if (!before2.includes(x)) fail(`before the retire Browse all variables shows ${before2.join(", ")}`);
  await card(VALUES).getByRole("button", { name: `Retire ${VALUES}` }).click();
  await card(VALUES).getByRole("button", { name: `Un-retire ${VALUES}` }).waitFor({ timeout: 30000 });
  const rt = await text(card(VALUES).locator(".removal"));
  if (!new RegExp(`^Retired \\d{4}-\\d\\d-\\d\\d.*hidden from the pickers.*the test that used it \\(${ID}\\) can be re-run`).test(rt)) fail(`retired card: "${rt}"`);
  else ok(`retired: ${rt}`);
  if (await card(VALUES).locator(".column-list").count()) fail("the retired dataset still offers its columns for the map");
  const picker = await page.locator("label.data-pick select option").evaluateAll((os) => os.map((o) => o.value)).catch(() => []);
  if (picker.some((v) => v.startsWith(VALUES))) fail(`the map's Data picker still offers ${picker.join(", ")}`);
  else ok("the map's Data picker offers none of its columns");
  if (!fs.readFileSync(path.join(folder, "recipes", "retired.tsv"), "utf8").startsWith(`key\tretired\tby\n${VALUES}\t`)) fail("recipes/retired.tsv");
  await page.screenshot({ path: path.join(outDir, "remove-retired.png") });
  const after2 = await browsed();
  if (after2.some((k) => RETIRED.includes(k)) || !after2.includes(y)) fail(`Browse all variables after the retire: ${after2.join(", ")}`);
  else ok(`Browse all variables leaves out ${RETIRED.join(", ")} (${after2.length} columns shown)`);

  const gone = (sel) => page.waitForFunction(([s, keys]) => ![...document.querySelectorAll(`${s} option`)].some((o) => keys.includes(o.value)),
    [sel, RETIRED], { timeout: 15000 }).catch(() => {});
  await page.locator(".rail-item[data-section=test]").click();
  await page.waitForSelector("#cj-y", { timeout: 60000 });
  await gone("#cj-y");
  const outcomes = await page.locator("#cj-y option").evaluateAll((os) => os.map((o) => o.value));
  if (outcomes.some((v) => RETIRED.includes(v))) fail(`the outcome picker offers ${outcomes.join(", ")}`);
  else ok(`the outcome picker leaves out ${RETIRED.join(", ")} (${outcomes.filter(Boolean).length} offered)`);
  await page.locator(".rail-item[data-section=explore]").click();
  await page.waitForSelector("#ex-x", { timeout: 60000 });
  await gone("#ex-x");
  const ex = await page.locator("#ex-x option").evaluateAll((os) => os.map((o) => o.value));
  if (ex.some((v) => RETIRED.includes(v))) fail(`Explore offers ${ex.join(", ")}`);
  else ok("Explore leaves them out too");

  const a = await (await page.request.get(`${url}api/analyses`)).json();
  if (!a.chain?.ok) fail(`the log's chain: ${JSON.stringify(a.chain)}`);
  else ok("the log's chain still verifies");
  const old = a.entries.find((e) => e.id === ID);
  const job = await (await page.request.post(`${url}api/analyses/rerun`, { ...W, data: old.spec })).json();
  let res = null;
  for (let i = 0; i < 300 && !res; i++) {
    const j = await (await page.request.get(`${url}api/jobs/${job.job}`)).json();
    if (j.state === "done" || j.state === "failed") res = j;
    else await page.waitForTimeout(500);
  }
  if (!res || res.state !== "done" || res.result.ran !== 1) fail(`the re-run of ${ID}: ${JSON.stringify(res)}`);
  else {
    const a2 = await (await page.request.get(`${url}api/analyses`)).json();
    const e2 = a2.entries.find((e) => e.id === res.result.ids[0]);
    if (!a2.chain.ok || e2.dataId !== old.dataId) fail(`re-run ${res.result.ids[0]}: data id ${e2?.dataId}, chain ${a2.chain.ok}`);
    else ok(`${ID} re-runs on the retired dataset as ${res.result.ids[0]}, same data id, chain intact`);
  }

  await page.locator(".rail-item[data-section=data]").click();
  await card(VALUES).getByRole("button", { name: `Un-retire ${VALUES}` }).click();
  await card(VALUES).getByRole("button", { name: `Retire ${VALUES}` }).waitFor({ timeout: 30000 });
  if (fs.existsSync(path.join(folder, "recipes", "retired.tsv"))) fail("recipes/retired.tsv is still there after un-retiring");
  const cols = await card(VALUES).locator(".column-list").waitFor({ timeout: 10000 }).then(() => true, () => false);
  await page.screenshot({ path: path.join(outDir, "remove-unretired.png") });
  if (!cols) fail("un-retired, its columns are not offered for the map");
  else ok("un-retired: its columns are offered again");

  if (errors.length) fail(`console errors: ${errors.join(" | ")}`);
  await browser.close();
  console.log(failures.length ? `${failures.length} FAIL` : "all ok");
  process.exit(failures.length ? 1 : 0);
})().catch((e) => { console.error(e); process.exit(1); });
