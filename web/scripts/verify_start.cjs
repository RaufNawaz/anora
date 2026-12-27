// Browser check of the start screen (PLAN_1_0 0.2, decision 1), against `anora start` started with a THROWAWAY
// settings folder (it writes recent.json there) and an empty THROWAWAY work folder (the sample and two studies are
// written into it). No network: the sample is built offline, and New study uses the sample's own boundary files
// (made_up/boundaries) through the local provider. The projects it opens are mounted by the launcher under /p/<id>/,
// on its own origin (docs/SPEC_LAUNCHER.md).
//
//   ANORA_SETTINGS_DIR=$(mktemp -d) anora start --port 8921 --no-browser &
//   VERIFY_LINK=<the one-time link it printed> \
//     node web/scripts/verify_start.cjs http://127.0.0.1:8921/ <empty work folder> <screenshot folder>
//
// Sees: the start screen (the mark, the serif wordmark, no recent project); a folder that holds no project refused in
// one sentence; the sample cancelled while it is written leaving no folder; the sample written with its progress and
// opened at <launcher origin>/p/<id>/ with its map drawn (the bundled basemap's files found under the prefix), Data
// open on its Study home, a test run from the page and counted on the rail, the address (#level=...) kept through a reload, and Export's
// download link (an address the server sends) under the prefix and answering; back
// on the start screen, the sample listed as a recent project with its outline, and its card opening the same address;
// the start screen opened with a view in its address (one from before the launcher) saying so, and the sample opening
// at that view; New study on local files in its steps (docs/VISION_1_0.md): step 1 read, collapsing to a line; step 2
// listing the file's level-0 parts (the provinces), every one ticked; step 3 showing each resolution's hexagons before
// choosing, as the job counted them and as h3-js counts them here, with the map data marked as an estimate and how;
// a part unticked, the hexagons counted again over the three left; steps 2 and 3 each collapsing to a line with
// Change; a resolution offered for three parts only dropped when the fourth is ticked again; New study refused in one sentence for a folder that
// is not empty; at H3 7 showing its progress and cancelled, leaving no folder; built from the three parts at H3 5 with
// a label, its study area those parts and its frame the hexagons step 3 showed, and opened at an address of its own,
// after which the sample's address serves none of its data (the page says it is not open and links to the start screen);
// the recent cards each naming their folder whole and in their buttons' names, and the study, given a course folder,
// saying "A course's project: Week 3";
// Verify a package on the sample's package folder and on Export's .zip passing, and on a copy with one changed byte
// failing its manifest naming the file, nothing opened or written; no page error, no host but 127.0.0.1; the start page and /api/start carry the Content-Security-Policy and nothing
// on the start screen is refused by it.
const fs = require("node:fs");
const path = require("node:path");
const crypto = require("node:crypto");
const launch = require("./launch.cjs");

const [url, work, shots] = process.argv.slice(2);
if (!url || !work || !shots) { console.error("usage: node verify_start.cjs URL WORK_FOLDER SCREENSHOT_FOLDER"); process.exit(2); }
if (fs.existsSync(work) && fs.readdirSync(work).length) { console.error(`${work} is not empty: give an empty work folder`); process.exit(2); }
fs.mkdirSync(work, { recursive: true });
fs.mkdirSync(shots, { recursive: true });
const out = [];
const ok = (c, m) => { out.push(`${c ? "ok  " : "FAIL"} ${m}`); if (!c) process.exitCode = 1; };
const home = new URL(url);
const away = (u) => new URL(u).pathname.startsWith("/p/");
const mountedAt = (u) => new URL(u).origin === home.origin && /^\/p\/[0-9a-f]{12}\/$/.test(new URL(u).pathname);
const pageBase = (u) => u.split(/[?#]/)[0];
/** Every file under the folder and its SHA-256. */
const sums = (dir) => Object.fromEntries(fs.readdirSync(dir, { recursive: true }).map(String).sort()
  .filter((f) => fs.statSync(path.join(dir, f)).isFile())
  .map((f) => [f, crypto.createHash("sha256").update(fs.readFileSync(path.join(dir, f))).digest("hex")]));
const oneSentence = (t) => !!t && !t.includes("\n") && (t.match(/\. /g) || []).length === 0 && /\.$/.test(t.trim());

/** The map drawn (the app's own idle signal), and the basemap it says it drew. */
async function mapDrawn(page) {
  await page.waitForFunction(() => document.querySelector(".stage") && window.__anoraMapIdle, null, { timeout: 60000 });
  const drawn = await page.evaluate(() => Promise.race([window.__anoraMapIdle(), new Promise((r) => setTimeout(() => r("not idle in 30 s"), 30000))]));
  await page.waitForFunction(() => document.documentElement.dataset.basemap && document.documentElement.dataset.basemap !== "loading", null, { timeout: 30000 }).catch(() => {});
  return { drawn, basemap: await page.evaluate(() => document.documentElement.dataset.basemap) };
}

/** A test logged from the page itself (its own origin, with the launch's cookie), on two of the project's variables; its job's end. */
async function runTest(page) {
  return page.evaluate(async () => {
    const get = async (p) => (await fetch(p)).json();
    const vars = await get("api/variables");
    const at = (u) => vars.variables.filter((v) => !v.retired && v.layer && !v.count && v.units.includes(u.key));
    const u = vars.units.find((z) => z.key !== "hex" && z.level !== null && at(z).length >= 2);
    if (!u) return { state: "failed", error: "no unit with two variables" };
    const [y, x] = at(u);
    const spec = { statement: `Units with higher ${x.key} have higher ${y.key} (start)`, unit: u.key, y: { key: y.key, tf: "none" },
      x: [{ key: x.key, tf: "none", sign: "+" }], c: [], model: "ols", se: "hc1", fe: null, exposure: null, weights: "contig", k: 6,
      perms: 99, mperms: 99, seed: 11, places: null, composite: null };
    const r = await fetch("api/conjectures", { method: "POST", headers: { "Content-Type": "application/json", "X-Anora": "1" }, body: JSON.stringify(spec) });
    if (!r.ok) return { state: "failed", error: `${r.status} ${await r.text()}` };
    const { job } = await r.json();
    for (let i = 0; i < 400; i++) {
      const j = await get(`api/jobs/${job}`);
      if (j.state === "done" || j.state === "failed") return j;
      await new Promise((ok) => setTimeout(ok, 300));
    }
    return { state: "failed", error: "not finished" };
  });
}

/** Every progress text a running job shows until it ends or `stop` holds. */
async function watch(page, stop, ms = 180000) {
  const seen = new Set();
  const t = Date.now();
  while (Date.now() - t < ms) {
    const text = await page.locator(".start-job-text").textContent({ timeout: 200 }).catch(() => null);
    if (text) seen.add(text.trim());
    if (await stop()) break;
    await page.waitForTimeout(100);
  }
  return [...seen];
}

/** New study's step 1 on the sample's own boundary files, then Read the boundaries: the parts (step 2) once read.
 * `country`: the provinces under a country level built from them (one level-0 part); else the provinces as level 0. */
async function readStudy(page, { country = true } = {}) {
  const b = path.join(work, "sample", "made_up", "boundaries");
  const where = page.locator('.start-done[data-step="1"]');
  if (await where.count()) await where.getByRole("button", { name: "Change" }).click();
  await page.locator("#start-country").fill("XXX");
  await page.locator("input[name=provider][value=local]").check();
  await page.locator("#start-cname").fill("Checkland");
  await page.locator(".start-files > .start-choice input[type=checkbox]").setChecked(country);
  for (const [i, file, cols] of [[0, "provinces.geojson", ["province_id", "province", ""]], [1, "districts.geojson", ["district_id", "district", "province_id"]]]) {
    if (await page.locator(".start-level").count() <= i) await page.getByRole("button", { name: "Add a level" }).click();
    const lv = page.locator(".start-level").nth(i);
    if (await lv.locator("input[type=text]").first().inputValue() !== path.join(b, file)) {
      await lv.locator("input[type=text]").first().fill(path.join(b, file));
      await lv.locator("input[type=text]").first().press("Tab");
      await lv.locator("select").first().waitFor({ timeout: 20000 });
    }
    for (let k = 0; k < 3; k++) await lv.locator("select").nth(k).selectOption(cols[k]);
    await lv.locator(".start-cols input[type=text]").fill(i ? "district" : "province");
  }
  await page.getByRole("button", { name: "Read the boundaries" }).click();
  await page.locator(".start-parts").waitFor({ timeout: 120000 });
  await page.locator(".start-hex").waitFor({ timeout: 60000 });
}

/** Steps 3 and 4: a resolution chosen ("" for none: the default) and the folder. */
async function chooseAndPlace(page, { h3, to }) {
  await page.locator(`.start-hexagons input[name=h3][value="${h3}"]`).check();
  await page.locator("#start-to").fill(to);
}

/** The hexagons' table as shown: {res: cells}. */
async function shownCells(page) {
  return Object.fromEntries(await page.locator(".start-hex tbody tr[data-res]").evaluateAll((rows) => rows.map((r) => [
    Number(r.dataset.res), r.querySelector(".start-hex-cells").textContent])));
}

/** H3's own count (h3-js, independent of the server) of the cells whose centre is in the named provinces of the
 * sample's boundary file. */
function h3Cells(res, ids) {
  const h3 = require("h3-js");
  const gj = JSON.parse(fs.readFileSync(path.join(work, "sample", "made_up", "boundaries", "provinces.geojson"), "utf8"));
  const cells = new Set();
  for (const f of gj.features.filter((x) => ids.includes(String(x.properties.province_id)))) {
    const polys = f.geometry.type === "Polygon" ? [f.geometry.coordinates] : f.geometry.coordinates;
    for (const p of polys) for (const c of h3.polygonToCells(p, res, true)) cells.add(c);
  }
  return cells.size;
}

(async () => {
  const browser = await launch();
  const page = await (await browser.newContext({ viewport: { width: 1400, height: 900 } })).newPage();
  const errors = [], hosts = new Set();
  page.on("pageerror", (e) => errors.push(e.message));
  page.on("console", (m) => { if (/Content Security Policy/.test(m.text())) errors.push(m.text()); });   // a refused inline script or request
  page.on("request", (r) => { if (!r.url().startsWith("data:")) hosts.add(new URL(r.url()).hostname); });
  try {
    const startPage = await page.goto(url, { waitUntil: "domcontentloaded" });
    await page.waitForSelector(".start", { timeout: 30000 });
    // The start screen carries the policy project pages do (ledger_routes): 'self' and only the hosts opted into.
    const csp = startPage.headers()["content-security-policy"] || "";
    const api = (await page.request.get(new URL("api/start", url).href)).headers()["content-security-policy"] || "";
    ok(/(^|; )connect-src 'self'(;| https:)/.test(csp) && /(^|; )img-src 'self' data: blob:(;| https:)/.test(csp) && /default-src 'self'/.test(csp) && api === csp,
      `the start page and /api/start carry the Content-Security-Policy (${csp.split("; ").filter((d) => /^(connect|img)-src/.test(d)).join("; ") || "none"})`);
    ok(await page.locator(".start-head .mark").count() === 1, "the start screen draws the mark");
    const serif = await page.locator(".start-word h1").evaluate((h) => `${h.textContent}|${getComputedStyle(h).fontFamily}`);
    ok(/^Anora\|.*Source Serif/.test(serif), `the wordmark "Anora" is set in the serif (${serif})`);
    ok(await page.getByText("No project opened from here yet.").waitFor({ timeout: 10000 }).then(() => true, () => false), "no recent project yet");

    // A folder that holds no project: one sentence.
    await page.getByRole("button", { name: "Open a folder" }).click();
    await page.locator("#start-folder").fill(work);
    await page.getByRole("button", { name: "Open", exact: true }).click();
    const refused = await page.locator(".start-status [role=alert]").textContent({ timeout: 10000 });
    ok(refused === `${work} holds no Anora project (no anora.toml).` && oneSentence(refused), `a folder with no project refused in one sentence: ${refused}`);

    // The sample, cancelled while it is written: no folder.
    await page.getByRole("button", { name: "Open the sample" }).click();
    const cancelled = path.join(work, "sample-cancelled");
    await page.locator("#start-sample").fill(cancelled);
    await page.getByRole("button", { name: "Write the sample" }).click();
    await page.locator(".start-job").waitFor({ timeout: 10000 });
    await page.locator(".start-job").getByRole("button", { name: "Cancel" }).click();
    await page.getByText("Cancelled; nothing was kept.").waitFor({ timeout: 60000 });
    ok(!fs.existsSync(cancelled), "the sample cancelled while written leaves no folder");

    // The sample written (offline) and opened on its own server.
    await page.locator("#start-sample").fill(path.join(work, "sample"));
    await page.getByRole("button", { name: "Write the sample" }).click();
    const said = await watch(page, async () => away(page.url()) || await page.locator(".start-status [role=alert]").count() > 0);
    ok(said.some((t) => /made-up country/.test(t)), `the sample's progress shown (${said.length} lines, e.g. "${said[1] ?? said[0]}")`);
    await page.waitForURL(away, { timeout: 180000 });
    const sampleUrl = pageBase(page.url());
    await page.waitForSelector(".rail-item", { timeout: 60000 });
    ok(mountedAt(sampleUrl), `the sample opens on the launcher's origin under /p/<id>/ (${sampleUrl})`);
    const proj = await (await fetch(new URL("api/project", sampleUrl))).json();
    ok(/^Sample country/.test(proj.country_name), `its API answers under the prefix (${proj.country_name})`);
    const map = await mapDrawn(page);
    ok(map.drawn === true && map.basemap === "loaded", `its map is drawn under the prefix (idle: ${map.drawn}, basemap: ${map.basemap})`);
    await page.screenshot({ path: path.join(shots, "start-sample-opened.png") });
    await page.locator('.rail-item[data-section="data"]').click();
    const firstKey = (await (await fetch(new URL("api/datasets", sampleUrl))).json())[0]?.key;
    const listed = await page.locator('#section-panel[data-section="data"]:not([hidden]) .study-home .study-health > li').first()
      .getAttribute("data-key", { timeout: 20000 }).catch(() => null);
    ok(!!firstKey && listed === firstKey, `Data opens on the Study home, a health line per dataset (${listed})`);
    await page.keyboard.press("Escape");
    const before = Number(await page.locator('.rail-item[data-section="test"] .rail-mark-count, .rail-item[data-section="log"] .rail-mark-count').first().textContent({ timeout: 5000 }).catch(() => "0")) || 0;
    const ran = await runTest(page);
    ok(ran.state === "done", `a test runs from the page under the prefix (${ran.state}${ran.error ? `: ${ran.error}` : `, ${ran.result?.id}`})`);
    // The address: a level and a view written by the app, kept through a reload.
    await page.locator(".level-btn").nth(1).click();
    await page.waitForFunction(() => /[?&]level=/.test(location.search) || /level=/.test(location.hash), null, { timeout: 10000 }).catch(() => {});
    await page.waitForTimeout(500);
    const kept = page.url();
    const pressed = await page.locator('.level-btn[aria-pressed="true"]').textContent();
    await page.reload({ waitUntil: "domcontentloaded" });
    await page.waitForSelector('.level-btn[aria-pressed="true"]', { timeout: 60000 });
    await page.waitForTimeout(500);
    ok(page.url() === kept && pageBase(kept) === sampleUrl && kept !== sampleUrl
      && await page.locator('.level-btn[aria-pressed="true"]').textContent() === pressed, `the address survives a reload (${kept.slice(sampleUrl.length - 1)}, ${pressed})`);
    const after = Number(await page.locator('.rail-item[data-section="test"] .rail-mark-count, .rail-item[data-section="log"] .rail-mark-count').first().textContent({ timeout: 10000 }).catch(() => "0")) || 0;
    ok(after === before + 1, `the rail counts the test (${before} then ${after})`);
    // Export's download link, an address the server sends ("/api/export/<name>.zip"), reaches the project under the prefix.
    await page.keyboard.press("Control+k");
    await page.waitForSelector("dialog.palette[open]");
    await page.keyboard.type("Export a replication");
    await page.keyboard.press("Enter");
    await page.locator("#export-panel .export-build").click({ timeout: 60000 });
    const link = await page.locator("#export-panel .export-download").evaluate((a) => a.href, null, { timeout: 300000 });
    const zip = await fetch(link);
    const zipBytes = Buffer.from(await zip.arrayBuffer());
    ok(link.startsWith(`${sampleUrl}api/export/`) && zip.status === 200 && zipBytes.byteLength > 0,
      `Export's download link is under the prefix and answers (${new URL(link).pathname}, ${zip.status})`);
    await page.keyboard.press("Escape");

    // Back on the start screen: the sample is a recent project, its card draws the study area and opens it again.
    await page.goto(url, { waitUntil: "domcontentloaded" });
    const card = page.locator(".start-card").first();
    await card.waitFor({ timeout: 30000 });
    ok(/^Sample country/.test(await card.locator(".start-card-name").textContent()), "the start screen lists the sample as a recent project");
    ok((await card.locator(".start-outline path").getAttribute("d") || "").length > 50, "its card draws the study area's outline");
    await page.screenshot({ path: path.join(shots, "start-recent.png") });
    await card.locator(".start-card-open").click();
    await page.waitForURL(away, { timeout: 60000 });
    // The same address (the page writes its view after it loads, so the hash may not be there yet).
    ok(pageBase(page.url()) === sampleUrl, `its card opens the same address (${page.url()})`);

    // An address from before the launcher (`anora open`'s port, now the start screen's) names no project, only a view:
    // the start screen says so, and the project chosen opens at that view.
    await page.goto(`${url}#level=0`, { waitUntil: "domcontentloaded" });
    ok(await page.locator(".start-view").waitFor({ timeout: 30000 }).then(() => true, () => false), "the start screen says its address held a view");
    await page.locator(".start-card-open").first().click();
    await page.waitForURL(away, { timeout: 60000 });
    await page.waitForSelector('.level-btn[aria-pressed="true"]', { timeout: 60000 });
    const first = await page.locator(".level-btn").first().getAttribute("aria-pressed");
    ok(pageBase(page.url()) === sampleUrl && /#level=0\b/.test(page.url()) && first === "true", `the sample opens at that view, level 0 shown (${page.url()})`);

    // Verify a package (PLAN_1_0 VERIFY-ON-START): the package the sample builds (its folder) and the one Export
    // downloaded (its .zip) pass; a copy with one changed byte fails its manifest, naming the file; nothing is opened
    // or written (the page stays on the start screen, the recent list and the package's files as they were).
    await page.goto(url, { waitUntil: "domcontentloaded" });
    await page.locator(".start-card").first().waitFor({ timeout: 30000 });
    const recentBefore = await page.locator(".start-card-name").allTextContents();
    const built = path.join(work, "sample", "package");
    const packages = path.join(work, "packages");
    const changed = path.join(packages, "changed");
    fs.cpSync(built, changed, { recursive: true });
    const readme = fs.readFileSync(path.join(changed, "README.md"));
    readme[10] ^= 1;
    fs.writeFileSync(path.join(changed, "README.md"), readme);
    const exported = path.join(packages, path.basename(new URL(link).pathname));
    fs.writeFileSync(exported, zipBytes);
    const builtSums = sums(built);
    await page.getByRole("button", { name: "Verify a package" }).click();
    // The voice (VISION_1_0): one sentence before the form's first control, the rest behind "Why" (aria-expanded).
    const lead = async () => page.evaluate(() => {
      const p = document.querySelector("form[aria-label='Verify a package'] p.lead");
      const b = p?.querySelector("button.why");
      const rest = b && document.getElementById(b.getAttribute("aria-controls"));
      return { text: p?.textContent.trim(), expanded: b?.getAttribute("aria-expanded"), shown: !!rest && !rest.hidden && rest.textContent };
    });
    const lead0 = await lead();
    await page.locator("form[aria-label='Verify a package'] button.why").click();
    const lead1 = await lead();
    ok(lead0.text === "Checks a replication package as a referee would. Why" && lead0.expanded === "false" && !lead0.shown
      && lead1.expanded === "true" && /Nothing is opened and nothing is written/.test(lead1.shown || ""),
      `Verify a package: "${lead0.text}" before the first control, the rest behind Why (${JSON.stringify([lead0.expanded, lead1.expanded])})`);
    const verifyOne = async (p) => {
      await page.locator("#start-verify").fill(p);
      await page.getByRole("button", { name: "Verify", exact: true }).click();
      await page.locator(".start-verified, .start-status [role=alert]").first().waitFor({ timeout: 600000 });
      const rows = await page.locator(".start-checks li").evaluateAll((ls) => ls.map((l) => ({
        check: l.dataset.check, result: l.dataset.result, word: l.querySelector(".start-result").textContent,
        detail: l.querySelector(".start-reason").textContent })));
      const verdict = await page.locator(".start-verdict").textContent().catch(() => null);
      return { rows, verdict, line: rows.map((r) => `${r.check} ${r.result}`).join(", ") };
    };
    const asShown = (v) => v.rows.every((r) => r.word === r.result && r.detail.length > 0);
    const folder = await verifyOne(built);
    const by = (v, c) => v.rows.find((r) => r.check === c) ?? {};
    ok(folder.rows.map((r) => r.check).join() === "manifest,chain,python" && by(folder, "manifest").result === "PASS"
      && /^\d+ files match MANIFEST\.sha256$/.test(by(folder, "manifest").detail) && by(folder, "chain").result === "PASS"
      && ["PASS", "SKIP"].includes(by(folder, "python").result) && folder.verdict === "Nothing failed." && asShown(folder),
      `Verify a package: the sample's package folder passes (${folder.line}; "${by(folder, "manifest").detail}"; python: "${(by(folder, "python").detail ?? "").slice(0, 60)}...")`);
    await page.screenshot({ path: path.join(shots, "start-verify-pass.png"), fullPage: true });
    const zipped = await verifyOne(exported);
    ok(zipped.rows.length === 3 && zipped.rows.every((r) => r.result !== "FAIL") && zipped.verdict === "Nothing failed.",
      `the .zip Export downloaded passes (${path.basename(exported)}: ${zipped.line})`);
    const bad = await verifyOne(changed);
    ok(by(bad, "manifest").result === "FAIL" && /^README\.md: changed \(SHA-256 now [0-9a-f]{64}, listed [0-9a-f]{64}\)$/.test(by(bad, "manifest").detail)
      && bad.verdict === "Something failed: manifest." && asShown(bad),
      `a copy with one changed byte fails, naming the file (${bad.line}; "${by(bad, "manifest").detail.slice(0, 40)}...")`);
    await page.screenshot({ path: path.join(shots, "start-verify-fail.png"), fullPage: true });
    await page.setViewportSize({ width: 390, height: 844 });
    const wide = await page.evaluate(() => [document.documentElement.scrollWidth, document.querySelector(".start").scrollWidth, window.innerWidth]);
    ok(wide[0] <= wide[2] && wide[1] <= wide[2], `the checks fit a phone's width, nothing scrolls sideways (${wide.join(", ")})`);
    await page.screenshot({ path: path.join(shots, "start-verify-phone.png"), fullPage: true });
    await page.setViewportSize({ width: 1400, height: 900 });
    ok(new URL(page.url()).pathname === "/" && JSON.stringify(await page.locator(".start-card-name").allTextContents()) === JSON.stringify(recentBefore)
      && JSON.stringify(sums(built)) === JSON.stringify(builtSums) && JSON.stringify(fs.readdirSync(packages).sort()) === JSON.stringify(["changed", path.basename(exported)].sort()),
      "nothing opened or written: still on the start screen, the recent list, the package's files and its folder as they were");

    // New study, step 1 then 2: the boundaries read, their level-0 parts listed, each ticked.
    await page.goto(url, { waitUntil: "domcontentloaded" });
    await page.getByRole("button", { name: "New study" }).click();
    const jobs = [];
    const onJob = async (r) => { if (/\/api\/start\/(jobs\/|hexagons$)/.test(new URL(r.url()).pathname)) jobs.push(await r.json().catch(() => null)); };
    page.on("response", onJob);
    await readStudy(page, { country: false });
    const provinces = JSON.parse(fs.readFileSync(path.join(work, "sample", "made_up", "boundaries", "provinces.geojson"), "utf8"))
      .features.map((f) => ({ id: String(f.properties.province_id), name: f.properties.province }));
    const parts = await page.locator(".start-parts input[name=part]").evaluateAll((bs) => bs.map((b) => ({ id: b.value, on: b.checked, text: b.closest("label").textContent })));
    ok(parts.length === provinces.length && parts.every((p, i) => p.on && p.id === provinces[i].id && p.text.includes(provinces[i].name)),
      `step 2 lists the ${parts.length} level-0 parts of the file, every one ticked (${parts.map((p) => p.text.replace(/\s+/g, " ").trim()).join("; ")})`);
    ok(await page.locator('.start-done[data-step="1"]').textContent().then((t) => /1 Where\s*Checkland \(XXX\) · local files · 4 level-0 parts read/.test(t)), "step 1 collapses to a line with Change");
    // Step 3: each resolution's hexagons over every part, as the job counted them and as h3 counts them.
    const read = jobs.filter((j) => j?.result?.study).at(-1)?.result;
    const all = await shownCells(page);
    const fmt = (n) => new Intl.NumberFormat("en-US").format(n);
    ok(!!read && read.hexagons.rows.every((r) => all[r.res] === (r.counted ? fmt(r.cells) : `about ${fmt(r.cells)}`))
      && read.hexagons.rows.every((r) => !r.counted || r.cells === h3Cells(r.res, provinces.map((p) => p.id))),
    `step 3 shows each resolution's hexagons before choosing, h3's own count (${Object.entries(all).map(([r, n]) => `${r}: ${n}`).join(", ")})`);
    const rule = await page.locator(".start-hex-rule").textContent();
    ok(/Map data is an estimate, not a measurement: \d+ bytes a hexagon/.test(rule) && /not measured here/.test(rule), `the draw cost says it is estimated, and how: "${rule.replace(/\s+/g, " ").slice(0, 140)}…"`);
    await page.screenshot({ path: path.join(shots, "start-new-study-parts.png"), fullPage: true });
    // Untick one part: the hexagons are counted again over the three left.
    const dropped = provinces[provinces.length - 1].id, rest = provinces.slice(0, -1).map((p) => p.id);
    const recount = page.waitForResponse((r) => new URL(r.url()).pathname.endsWith("/api/start/hexagons"), { timeout: 60000 });
    await page.locator(`.start-parts input[name=part][value="${dropped}"]`).uncheck();
    const three = await (await recount).json();
    await page.locator(".start-hex").waitFor({ timeout: 60000 });
    const after3 = await shownCells(page);
    ok(three.rows.every((r) => after3[r.res] === (r.counted ? fmt(r.cells) : `about ${fmt(r.cells)}`) && (!r.counted || r.cells === h3Cells(r.res, rest)))
      && three.rows.every((r) => r.cells < read.hexagons.rows.find((x) => x.res === r.res).cells),
    `unticking ${dropped} counts again over the three left, fewer at each resolution (${Object.entries(after3).map(([r, n]) => `${r}: ${n}`).join(", ")})`);
    page.off("response", onJob);
    // Step 2 done: one line with Change, which opens it again.
    await page.locator(".start-parts").getByRole("button", { name: "Done" }).click();
    const line2 = (await page.locator('.start-done[data-step="2"] p').textContent()).replace(/\s+/g, " ");
    ok(line2 === "2 Parts 3 of 4 ticked · label: Checkland", `step 2 collapses to a line with Change: "${line2}"`);
    await page.locator('.start-done[data-step="2"]').getByRole("button", { name: "Change" }).click();
    await page.locator(".start-parts").waitFor({ timeout: 10000 });
    // Step 3 done at resolution 5: one line with the hexagons shown for it, and Change.
    await page.locator('.start-hexagons input[name=h3][value="5"]').check();
    await page.locator(".start-hexagons").getByRole("button", { name: "Done" }).click();
    const line3 = (await page.locator('.start-done[data-step="3"] p').textContent()).replace(/\s+/g, " ");
    ok(new RegExp(`^3 Hexagons resolution 5 · ${after3[5]} hexagons · [\\d,.]+ km² a cell$`).test(line3), `step 3 collapses to a line with Change: "${line3}"`);
    await page.locator('.start-done[data-step="3"]').getByRole("button", { name: "Change" }).click();
    await page.locator(".start-hex").waitFor({ timeout: 10000 });
    // A finer resolution offered for the three parts only: ticking the fourth again drops the choice, not kept unseen.
    const finer = Object.keys(after3).map(Number).filter((r) => !(r in all));
    if (finer.length) {
      const f = Math.max(...finer);
      await page.locator(`.start-hexagons input[name=h3][value="${f}"]`).check();
      await page.locator(`.start-parts input[name=part][value="${dropped}"]`).check();
      await page.locator('.start-hexagons input[name=h3][value=""]:checked').waitFor({ timeout: 60000 });
      ok(await page.locator(`.start-hexagons input[name=h3][value="${f}"]`).count() === 0,
        `resolution ${f}, offered for three parts only, is no longer chosen once the fourth is ticked again ("None chosen" is)`);
      const back = page.waitForResponse((r) => new URL(r.url()).pathname.endsWith("/api/start/hexagons"), { timeout: 60000 });
      await page.locator(`.start-parts input[name=part][value="${dropped}"]`).uncheck();
      await back;
      await page.locator(".start-hex").waitFor({ timeout: 60000 });
    } else out.push("note no resolution here is offered for three parts and not for four: the drop of a choice was not exercised");

    // New study: refused in one sentence for a folder that is not empty.
    await chooseAndPlace(page, { h3: "", to: path.join(work, "sample") });
    await page.getByRole("button", { name: "Build the study" }).click();
    const full = await page.locator(".start-status [role=alert]").textContent({ timeout: 10000 });
    ok(/is not empty; the study goes into a new or empty folder, so nothing of yours is changed\.$/.test(full) && !full.includes("\n"), `a folder that is not empty refused in one sentence: ${full}`);

    // New study at H3 7 (its finest offered): its progress shown, then cancelled, leaving no folder.
    const gone = path.join(work, "study-cancelled");
    await chooseAndPlace(page, { h3: "7", to: gone });
    await page.getByRole("button", { name: "Build the study" }).click();
    const steps = await watch(page, async () => /Building the frame/.test(await page.locator(".start-job-text").textContent({ timeout: 200 }).catch(() => "")), 60000);
    ok(steps.some((t) => /Building the frame at H3 resolution 7/.test(t)), `New study shows its progress (${steps.join(" / ")})`);
    ok(await page.locator(".start-job [role=progressbar]").count() === 1, "with a progress bar");
    await page.screenshot({ path: path.join(shots, "start-new-study-progress.png") });
    await page.locator(".start-job").getByRole("button", { name: "Cancel" }).click();
    await page.getByText("Cancelled; nothing was kept.").waitFor({ timeout: 120000 });
    ok(!fs.existsSync(gone), "New study cancelled leaves no folder");

    // New study built from the three parts ticked, at resolution 5, with a label, and opened.
    await page.locator("#start-label").fill("Three provinces");
    await chooseAndPlace(page, { h3: "5", to: path.join(work, "study") });
    await page.getByRole("button", { name: "Build the study" }).click();
    await page.waitForURL(away, { timeout: 180000 });
    await page.waitForSelector(".rail-item", { timeout: 60000 });
    const studyUrl = pageBase(page.url());
    const made = await (await fetch(new URL("api/project", studyUrl))).json();
    ok(mountedAt(studyUrl) && studyUrl !== sampleUrl && made.country_name === "Checkland" && made.provider === "local",
      `New study opens its project at ${studyUrl} (${made.country_name}, ${made.provider})`);
    const sa = made.study_area ?? {};
    ok(JSON.stringify(sa.level0_included?.map((r) => r.id)) === JSON.stringify(rest) && JSON.stringify(sa.level0_excluded?.map((r) => r.id)) === JSON.stringify([dropped])
      && sa.label === "Three provinces", `built from the parts ticked only: ${rest.join(", ")} in, ${dropped} out, labelled "${sa.label}"`);
    ok(made.grid.h3_res === 5 && fmt(made.grid.n_cells) === after3[5], `its frame has the hexagons step 3 showed at resolution 5 (${fmt(made.grid.n_cells)})`);
    // The sample's address, with another project open: none of its data, a page that says so and leads to the start screen.
    const left = await fetch(new URL("api/project", sampleUrl));
    ok(left.status === 404 && !(await left.text()).includes("Sample country"), `the sample's address no longer serves its data (${left.status})`);
    await page.goto(sampleUrl, { waitUntil: "domcontentloaded" });
    ok(/This project is not open/.test(await page.locator("h1").textContent({ timeout: 10000 })), "its page says the project is not open");
    await page.getByRole("link", { name: "Go to the start screen" }).click();
    await page.waitForSelector(".start", { timeout: 30000 });
    ok(new URL(page.url()).pathname === "/", "and leads to the start screen");
    await page.goto(url, { waitUntil: "domcontentloaded" });
    await page.locator(".start-card").nth(1).waitFor({ timeout: 30000 });
    ok((await page.locator(".start-card-name").allTextContents()).join("|").startsWith("Three provinces|Sample country"), "the new study heads the recent list, by its label");
    // Each card names its folder whole (the path after it may be cut) and a screen reader hears it; a course's project
    // says so with the course's title, read from its course folder (made here as `anora course new` makes it).
    fs.mkdirSync(path.join(work, "study", "course"));
    fs.writeFileSync(path.join(work, "study", "course", "course.toml"), '[course]\ntitle = "Week 3"\n');
    await page.reload({ waitUntil: "domcontentloaded" });
    await page.locator(".start-card").nth(1).waitFor({ timeout: 30000 });
    const cards = await page.evaluate(() => [...document.querySelectorAll(".start-card-open")].slice(0, 2).map((b) => {
      const f = b.querySelector(".start-card-folder"), r = f?.getBoundingClientRect(), p = b.querySelector(".start-card-path").getBoundingClientRect();
      return { folder: f?.textContent, whole: !!r && r.right <= p.right + 0.5, label: b.getAttribute("aria-label"), kind: b.querySelector(".start-card-kind")?.textContent ?? null };
    }));
    ok(cards[0]?.folder === "study" && cards[1]?.folder === "sample" && cards.every((c) => c.whole && c.label.endsWith(`in the folder ${c.folder}`)),
      `each card names its folder whole, and in its name for a screen reader: ${JSON.stringify(cards.map((c) => c.label))}`);
    ok(cards[0]?.kind === "A course's project: Week 3" && cards[1]?.kind === null, `a course's project says so with its title, the sample nothing: ${JSON.stringify(cards.map((c) => c.kind))}`);
    await page.screenshot({ path: path.join(shots, "start-cards.png") });
  } catch (e) {
    ok(false, `stopped: ${e.message.split("\n")[0]}`);
    await page.screenshot({ path: path.join(shots, "start-stopped.png") }).catch(() => {});
  }
  ok(errors.length === 0, `no page error${errors.length ? ": " + errors.join("; ") : ""}`);
  ok([...hosts].every((h) => h === "127.0.0.1"), `no host but 127.0.0.1 (${[...hosts].join(", ")})`);
  await browser.close();
  console.log(out.join("\n"));
  console.log(process.exitCode ? "verify_start: FAILED" : "verify_start: all passed");
})();
