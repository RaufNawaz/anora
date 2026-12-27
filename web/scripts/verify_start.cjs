// Browser check of the start screen (PLAN_1_0 0.2, decision 1), against `anora start` started with a THROWAWAY
// settings folder (it writes recent.json there) and an empty THROWAWAY work folder (the sample and two studies are
// written into it). No network: the sample is built offline, and New study uses the sample's own boundary files
// (made_up/boundaries) through the local provider. The projects it opens are mounted by the launcher under /p/<id>/,
// on its own origin (docs/SPEC_LAUNCHER.md).
//
//   ANORA_SETTINGS_DIR=$(mktemp -d) anora start --port 8921 --no-browser &
//   node web/scripts/verify_start.cjs http://127.0.0.1:8921/ <empty work folder> <screenshot folder>
//
// Sees: the start screen (the mark, the serif wordmark, no recent project); a folder that holds no project refused in
// one sentence; the sample cancelled while it is written leaving no folder; the sample written with its progress and
// opened at <launcher origin>/p/<id>/ with its map drawn (the bundled basemap's files found under the prefix), Data
// open, a test run from the page and counted on the rail, the address (#level=...) kept through a reload, and Export's
// download link (an address the server sends) under the prefix and answering; back
// on the start screen, the sample listed as a recent project with its outline, and its card opening the same address;
// the start screen opened with a view in its address (one from before the launcher) saying so, and the sample opening
// at that view; New study refused in one sentence for a folder that is not empty; New study on local files at H3 8
// showing its progress and cancelled, leaving no folder; New study built and opened at an address of its own, after
// which the sample's address serves none of its data (the page says it is not open and links to the start screen);
// no page error, no host but 127.0.0.1; the start page and /api/start carry the Content-Security-Policy and nothing
// on the start screen is refused by it.
const fs = require("node:fs");
const path = require("node:path");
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
const oneSentence = (t) => !!t && !t.includes("\n") && (t.match(/\. /g) || []).length === 0 && /\.$/.test(t.trim());

/** The map drawn (the app's own idle signal), and the basemap it says it drew. */
async function mapDrawn(page) {
  await page.waitForFunction(() => document.querySelector(".stage") && window.__anoraMapIdle, null, { timeout: 60000 });
  const drawn = await page.evaluate(() => Promise.race([window.__anoraMapIdle(), new Promise((r) => setTimeout(() => r("not idle in 30 s"), 30000))]));
  await page.waitForFunction(() => document.documentElement.dataset.basemap && document.documentElement.dataset.basemap !== "loading", null, { timeout: 30000 }).catch(() => {});
  return { drawn, basemap: await page.evaluate(() => document.documentElement.dataset.basemap) };
}

/** A test logged from the page itself (its own origin, the launch's token), on two of the project's variables; its job's end. */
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
    const r = await fetch("api/conjectures", { method: "POST", headers: { "Content-Type": "application/json", "X-Anora": document.querySelector('meta[name="anora-token"]').getAttribute("content") }, body: JSON.stringify(spec) });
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

async function fillStudy(page, { h3, to }) {
  const b = path.join(work, "sample", "made_up", "boundaries");
  await page.locator("#start-country").fill("XXX");
  await page.locator("input[name=provider][value=local]").check();
  await page.locator("#start-cname").fill("Checkland");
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
  await page.locator("#start-h3").fill(h3);
  await page.locator("#start-to").fill(to);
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
    const listed = await page.locator('#section-panel[data-section="data"]:not([hidden]) article.dataset h4').first()
      .textContent({ timeout: 20000 }).catch(() => null);
    ok(!!firstKey && !!listed && listed.startsWith(firstKey), `Data opens and lists the project's datasets (${listed})`);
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
    ok(link.startsWith(`${sampleUrl}api/export/`) && zip.status === 200 && (await zip.arrayBuffer()).byteLength > 0,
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

    // New study: refused in one sentence for a folder that is not empty.
    await page.goto(url, { waitUntil: "domcontentloaded" });
    await page.getByRole("button", { name: "New study" }).click();
    await fillStudy(page, { h3: "", to: path.join(work, "sample") });
    await page.getByRole("button", { name: "Build the study" }).click();
    const full = await page.locator(".start-status [role=alert]").textContent({ timeout: 10000 });
    ok(/is not empty; the study goes into a new or empty folder, so nothing of yours is changed\.$/.test(full) && !full.includes("\n"), `a folder that is not empty refused in one sentence: ${full}`);

    // New study on local files at H3 8: its progress shown, then cancelled, leaving no folder.
    const gone = path.join(work, "study-cancelled");
    await fillStudy(page, { h3: "8", to: gone });
    await page.getByRole("button", { name: "Build the study" }).click();
    const steps = await watch(page, async () => /Building the frame/.test(await page.locator(".start-job-text").textContent({ timeout: 200 }).catch(() => "")), 60000);
    ok(steps.some((t) => /Building the frame at H3 resolution 8/.test(t)), `New study shows its progress (${steps.join(" / ")})`);
    ok(await page.locator(".start-job [role=progressbar]").count() === 1, "with a progress bar");
    await page.screenshot({ path: path.join(shots, "start-new-study-progress.png") });
    await page.locator(".start-job").getByRole("button", { name: "Cancel" }).click();
    await page.getByText("Cancelled; nothing was kept.").waitFor({ timeout: 120000 });
    ok(!fs.existsSync(gone), "New study cancelled leaves no folder");

    // New study built and opened.
    await fillStudy(page, { h3: "", to: path.join(work, "study") });
    await page.getByRole("button", { name: "Build the study" }).click();
    await page.waitForURL(away, { timeout: 180000 });
    await page.waitForSelector(".rail-item", { timeout: 60000 });
    const studyUrl = pageBase(page.url());
    const made = await (await fetch(new URL("api/project", studyUrl))).json();
    ok(mountedAt(studyUrl) && studyUrl !== sampleUrl && made.country_name === "Checkland" && made.provider === "local",
      `New study opens its project at ${studyUrl} (${made.country_name}, ${made.provider})`);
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
    ok((await page.locator(".start-card-name").allTextContents()).join("|").startsWith("Checkland|Sample country"), "the new study heads the recent list");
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
