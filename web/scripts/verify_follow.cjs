// Browser check that the map follows the open column and refits to the space left (PLAN_1_0 0.2; Move 5 of
// docs/VISION_1_0.md; web/src/Follow.tsx), against a running Anora server serving a THROWAWAY COPY of a project: it
// imports the fixture's datasets (web/scripts/fixture.cjs; VERIFY_FIXTURE, e.g. fixtures/testland.json), logs one test
// through the API (the outcome against the values, at the fixture's level) and, at the end, turns the plan's outcome
// blinding on. Not part of the build.
//
//   VERIFY_FIXTURE=web/scripts/fixtures/testland.json node web/scripts/verify_follow.cjs <server url> <screenshot folder>
//
// At 1400 x 900, light: the map opens fitted to the frame; with Data open at 420 px and at 720 px, and closed again,
// every unit's box lies inside the visible map (window.__anoraMapDebug.unitBoxes) and the frame fills it (a refit, not
// a zoom out); Explore draws its level and its variable ("Following: Explore / <variable>", the address's layer the
// variable) and follows a second variable; pinned, the map keeps its layer while Explore changes, and unpinned it
// follows again; the Result of the logged test, opened from another level, draws the test's level and its outcome
// ("Following: <id> / <outcome>"); its Residuals toggle draws the residuals (the diverging classes, one unit per fitted
// unit) and, pressed again, the outcome; a unit clicked is an outline (the selection's line layers shown, the fill's
// classes unchanged); with the outcome blinded by the plan, the Result draws no layer, says the outcome is not drawn
// and the Residuals toggle is disabled. No console error, no sideways scroll. Exits 1 on any failure.
const launch = require("./launch.cjs");
const fs = require("fs");
const path = require("path");
const FX = require("./fixture.cjs");

const [url, outDir] = process.argv.slice(2);
if (!url || !outDir) {
  console.error("usage: VERIFY_FIXTURE=<fixture.json> node verify_follow.cjs <server url> <screenshot folder>");
  process.exit(2);
}
fs.mkdirSync(outDir, { recursive: true });
const failures = [];
const ok = (m) => console.log(`  ok  ${m}`);
const fail = (m) => { failures.push(m); console.log(`  FAIL ${m}`); };

async function api(method, p, body, raw) {
  const r = await fetch(new URL(p, url), { method, body: raw ?? (body === undefined ? undefined : JSON.stringify(body)),
    headers: { "X-Anora": "1", ...(raw || body === undefined ? {} : { "Content-Type": "application/json" }) } });
  const text = await r.text();
  if (!r.ok) throw new Error(`${method} ${p}: ${r.status} ${text}`);
  return JSON.parse(text);
}
const pause = (ms) => new Promise((r) => setTimeout(r, ms));

/** The fixture's datasets, imported as fixture.cjs imports them (the values with its verdicts). */
async function importFixture() {
  for (const [d, verdicts] of [[FX.values, FX.verdicts], [FX.outcome, []], ...FX.extra.map((e) => [e, []])]) {
    const have = await api("GET", "/api/datasets");
    if (have.some((x) => x.key === d.key && x.layer)) continue;
    const pre = await api("POST", `/api/datasets?filename=${encodeURIComponent(path.basename(d.file))}`, undefined, fs.readFileSync(d.file));
    await api("POST", `/api/datasets/${d.key}/match`, { sha256: pre.sha256, filename: pre.filename, level: FX.level, key_column: FX.key_column, by: "name" });
    if (verdicts.length) await api("PUT", `/api/datasets/${d.key}/verdicts`, { verdicts });
    const t = await api("POST", `/api/datasets/${d.key}/import`);
    if (!t.layer || t.failed) throw new Error(`${d.key}: not imported: ${JSON.stringify(t.checks)}`);
  }
  ok("the fixture's datasets imported");
}

const SPEC = { statement: "Districts with higher test_value have higher test_outcome (follow)", unit: FX.unit,
  y: { key: "test_outcome", tf: "none" }, x: [{ key: "test_value", tf: "none", sign: "+" }], c: [], model: "ols", se: "hc1",
  fe: null, exposure: null, weights: "contig", k: 6, perms: 199, mperms: 199, seed: 11, places: null, composite: null };

async function logTest() {
  const { job } = await api("POST", "/api/conjectures", SPEC);
  for (let i = 0; i < 600; i++) {
    const j = await api("GET", `/api/jobs/${job}`);
    if (j.state === "failed") throw new Error(`the test failed: ${j.error}`);
    if (j.state === "done") return j.result.id;
    await pause(300);
  }
  throw new Error("the test did not finish");
}

async function idle(page) {
  await page.waitForFunction(() => document.querySelector(".stage") && window.__anoraMapIdle, null, { timeout: 60000 });
  await page.waitForFunction(() => !document.querySelector(".stage[data-waiting]"), null, { timeout: 60000 }).catch(() => {});
  const drawn = await page.evaluate(() => Promise.race([window.__anoraMapIdle(), new Promise((r) => setTimeout(() => r("not idle in 30 s"), 30000))]));
  if (drawn !== true) fail(`map not idle: ${drawn}`);
}

/** Every unit's box inside the map (1 px slack), and the frame's span as a share of the map's width and height. */
async function boxes(page) {
  const b = await page.evaluate(() => window.__anoraMapDebug.unitBoxes());
  const out = b.boxes.filter(({ box: [l, t, r, bo] }) => l < -1 || t < -1 || r > b.width + 1 || bo > b.height + 1).map((x) => x.id);
  const u = b.boxes.reduce((a, { box }) => [Math.min(a[0], box[0]), Math.min(a[1], box[1]), Math.max(a[2], box[2]), Math.max(a[3], box[3])], [Infinity, Infinity, -Infinity, -Infinity]);
  return { n: b.boxes.length, level: b.level, width: b.width, out, fill: Math.max((u[2] - u[0]) / b.width, (u[3] - u[1]) / b.height) };
}

/** Wait (up to 6 s) until every unit is inside the map after a change of its room; then say so, or fail. */
async function inside(page, what) {
  let b = null;
  for (let i = 0; i < 12; i++) {
    await pause(250);
    await idle(page);
    b = await boxes(page);
    if (b.n && !b.out.length && b.fill > 0.6) break;
  }
  if (!b.n) fail(`${what}: no unit boxes`);
  else if (b.out.length || b.fill <= 0.6) fail(`${what}: ${b.out.length} of ${b.n} units outside the ${b.width} px map (${b.out.slice(0, 5).join(", ")}), the frame spans ${(100 * b.fill).toFixed(0)}%`);
  else ok(`${what}: all ${b.n} units inside the ${b.width} px map, the frame spanning ${(100 * b.fill).toFixed(0)}% of it`);
}

/** The column the address says is drawn (layer=<key>:<column>), or null. */
const drawnColumn = (page) => page.evaluate(() => {
  const m = location.hash.match(/[#&]layer=([^&]+)/);
  return m && m[1] !== "none" ? decodeURIComponent(m[1].split(":")[1] ?? "") : null;
});
const followText = (page) => page.evaluate(() => document.querySelector(".following-text")?.textContent?.replace(/\s+/g, " ").trim() ?? null);
const mapState = (page) => page.evaluate(() => {
  const s = window.__anoraMapDebug.state();
  return { level: s.level, units: window.__anoraMapDebug.visibleLevel().units, choropleth: s.choropleth };
});
async function waitFor(page, what, fn, arg, ms = 15000) {
  return page.waitForFunction(fn, arg, { timeout: ms }).then(() => true, () => { fail(what); return false; });
}

(async () => {
  await importFixture();
  const id = await logTest();
  ok(`test ${id} logged`);
  const browser = await launch({ gpu: process.env.VERIFY_SOFTWARE_GL !== "1" });
  const errors = [];
  try {
    const context = await browser.newContext({ viewport: { width: 1400, height: 900 }, colorScheme: "light", deviceScaleFactor: 1 });
    const page = await context.newPage();
    page.on("console", (m) => { if (m.type() === "error") errors.push(m.text()); });
    page.on("pageerror", (e) => errors.push(String(e)));
    await page.goto(url, { waitUntil: "domcontentloaded" });
    await page.waitForSelector(".level-btn");
    await idle(page);

    // Refit to the space left: Data at 420 px, at 720 px, then closed.
    await inside(page, "the frame at opening");
    await page.locator('.rail-item[data-section="data"]').click();
    await page.waitForSelector('#section-panel[data-section="data"]:not([hidden])');
    await inside(page, "Data open at 420 px");
    await page.locator(".section-resize").focus();
    await page.keyboard.press("ArrowRight");
    await waitFor(page, "Data did not take 720 px", () => Math.round(document.querySelector("#section-panel").getBoundingClientRect().width) === 720);
    await inside(page, "Data open at 720 px");
    await page.screenshot({ path: path.join(outDir, "data-720.png") });
    await page.keyboard.press("ArrowLeft");
    await page.locator('.rail-item[data-section="data"]').click();
    await waitFor(page, "Data did not close", () => document.querySelector("#section-panel")?.hidden === true);
    await inside(page, "Data closed");

    // Explore draws its level and its variable.
    await page.locator('.rail-item[data-section="explore"]').click();
    await waitFor(page, "Explore: no Following line", () => /^Following: Explore \//.test(document.querySelector(".following-text")?.textContent ?? ""), null, 30000);
    const x1 = await page.locator("#ex-x").inputValue();
    await waitFor(page, `Explore: the address never drew ${x1}`, (c) => decodeURIComponent(location.hash).includes(`:${c}`), x1);
    await idle(page);
    let s = await mapState(page);
    if (s.level !== FX.level || !s.units.includes(FX.level) || s.choropleth?.level !== FX.level || await drawnColumn(page) !== x1) {
      fail(`Explore at ${FX.unit}: drawn level ${s.level}, units ${s.units}, choropleth ${s.choropleth?.level}, layer ${await drawnColumn(page)}; want ${FX.level}, ${x1}`);
    } else ok(`Explore draws level ${s.level} and ${x1}: "${await followText(page)}"`);
    // Another variable the plan does not blind: the fixture's second, else the first other one offered.
    const x2 = await page.evaluate((pref) => {
      const opts = [...document.querySelectorAll("#ex-x option")].filter((o) => !o.disabled && o.value !== document.querySelector("#ex-x").value);
      return (opts.find((o) => o.value === pref) ?? opts[0])?.value ?? null;
    }, FX.explore_x2);
    await page.locator("#ex-x").selectOption(x2);
    if (await waitFor(page, `Explore: ${x2} not followed`, (c) => decodeURIComponent(location.hash).includes(`:${c}`), x2)) ok(`Explore's second variable followed: "${await followText(page)}"`);

    // The pin: the map stays while Explore changes; unpinned, it follows again.
    await page.locator(".following-pin").click();
    const pinned = await page.evaluate(() => ({ pressed: document.querySelector(".following-pin")?.getAttribute("aria-pressed"), text: document.querySelector(".following-text")?.textContent ?? "" }));
    await page.locator("#ex-x").selectOption(x1);
    await pause(1500);
    const kept = await drawnColumn(page);
    if (pinned.pressed !== "true" || !pinned.text.startsWith("Pinned:") || kept !== x2) fail(`pinned: ${JSON.stringify(pinned)}, the layer ${kept} (want ${x2})`);
    else ok(`pinned, the map keeps ${x2} while Explore shows ${x1}`);
    await page.locator(".following-pin").click();
    if (await waitFor(page, "unpinned, the map does not follow Explore again", (c) => decodeURIComponent(location.hash).includes(`:${c}`), x1)) ok(`unpinned, the map follows Explore's ${x1} again`);

    // A result, opened from another level, draws its test's level and its outcome.
    const other = await page.locator(".level-btn").nth(FX.level === 1 ? 0 : 1);
    await other.click();
    await idle(page);
    await page.evaluate(() => { location.hash = "#view=result"; });
    const want = new RegExp(`^Following: (#)?${String(id).replace(/[-]/g, "\\-")} /`);
    await waitFor(page, `the Result: no "Following: ${id}" line`, (re) => new RegExp(re).test(document.querySelector(".following-text")?.textContent ?? ""), want.source, 30000);
    await waitFor(page, "the Result: the outcome never drawn", () => decodeURIComponent(location.hash).includes(":test_outcome"));
    await idle(page);
    s = await mapState(page);
    if (s.level !== FX.level || s.choropleth?.level !== FX.level || await drawnColumn(page) !== "test_outcome") {
      fail(`the Result: drawn level ${s.level}, choropleth ${s.choropleth?.level}, layer ${await drawnColumn(page)}; want ${FX.level}, test_outcome`);
    } else ok(`the Result draws level ${s.level} and its outcome: "${await followText(page)}"`);

    // At the test's level, with Data open at 720 px, the units still inside the map.
    await page.locator('.rail-item[data-section="data"]').click();
    await page.waitForSelector('#section-panel[data-section="data"]:not([hidden])');
    await page.locator(".section-resize").focus();
    await page.keyboard.press("ArrowRight");
    await inside(page, `Data open at 720 px, at level ${FX.level}`);
    await page.keyboard.press("ArrowLeft");
    await page.locator('.rail-item[data-section="data"]').click();

    // The residuals toggle.
    const before = s.choropleth;
    const units = await api("GET", `/api/analyses/${id}/units`);
    await page.locator(".following-resid").click();
    await waitFor(page, "Residuals: the diverging classes never drawn", () => window.__anoraMapDebug.state().choropleth?.palette === "div");
    s = await mapState(page);
    const n = s.choropleth ? s.choropleth.counts.reduce((a, b) => a + b, 0) : 0;
    const pressed = await page.locator(".following-resid").getAttribute("aria-pressed");
    if (pressed !== "true" || n !== units.ids.length || !/residuals of/.test(await followText(page))) fail(`Residuals: pressed ${pressed}, ${n} units classed (want ${units.ids.length}), "${await followText(page)}"`);
    else ok(`Residuals drawn: ${n} units in the diverging classes, "${await followText(page)}"`);
    await page.screenshot({ path: path.join(outDir, "residuals.png") });
    await page.locator(".following-resid").click();
    await waitFor(page, "Residuals off: the outcome not drawn again", () => window.__anoraMapDebug.state().choropleth?.palette === "data");
    s = await mapState(page);
    if (JSON.stringify(s.choropleth?.counts) !== JSON.stringify(before?.counts) || await drawnColumn(page) !== "test_outcome") fail(`Residuals off: ${JSON.stringify(s.choropleth?.counts)} vs ${JSON.stringify(before?.counts)}`);
    else ok("Residuals off: the outcome drawn again, the same classes");
    // A selection is an outline: the selection's line layers, the fill's classes unchanged.
    const target = await page.evaluate(() => {
      const b = window.__anoraMapDebug.unitBoxes();
      const c = document.querySelector(".stage canvas.maplibregl-canvas").getBoundingClientRect();
      for (const { id, box } of b.boxes) {
        const x = (box[0] + box[2]) / 2, y = (box[1] + box[3]) / 2;
        if (window.__anoraMapDebug.unitAt([x, y]) === id) return { id, x: c.left + x, y: c.top + y };
      }
      return null;
    });
    if (!target) fail("no unit to click");
    else {
      const colours = JSON.stringify(s.choropleth?.colours);
      await page.mouse.click(target.x, target.y);
      await page.waitForSelector(".dock-right .card, .dock-right", { timeout: 10000 }).catch(() => {});
      await idle(page);
      const sel = await page.evaluate((lv) => window.__anoraMapDebug.state().layers.filter((l) => l.id === `anora-sel-${lv}` || l.id === `anora-sel-casing-${lv}`), FX.level);
      const after = await mapState(page);
      if (sel.length !== 2 || sel.some((l) => l.type !== "line" || !l.visible) || JSON.stringify(after.choropleth?.colours) !== colours) {
        fail(`the selection of ${target.id}: layers ${JSON.stringify(sel)}, fill classes ${JSON.stringify(after.choropleth?.colours) === colours ? "unchanged" : "changed"}`);
      } else ok(`the selection of ${target.id} is an outline (casing and line), the fill's classes unchanged`);
      await page.keyboard.press("Escape");
    }
    await page.screenshot({ path: path.join(outDir, "result.png") });

    // A blinded outcome is never drawn.
    await api("PUT", "/api/plan", { title: "Follow check", blind: true, tests: [{ statement: "Blinded", spec: SPEC }] });
    await page.goto("about:blank");
    await page.goto(`${url}#view=result`, { waitUntil: "domcontentloaded" });
    await waitFor(page, "blinded: no Following line", (re) => new RegExp(re).test(document.querySelector(".following-text")?.textContent ?? ""), want.source, 30000);
    await idle(page);
    await pause(800);
    s = await mapState(page);
    const blind = await page.evaluate(() => ({ text: document.querySelector(".following-text")?.textContent ?? "", disabled: document.querySelector(".following-resid")?.disabled }));
    if (s.choropleth || await drawnColumn(page) === "test_outcome" || !/not drawn: .*blinded/.test(blind.text) || blind.disabled !== true) {
      fail(`blinded: choropleth ${JSON.stringify(s.choropleth?.counts ?? null)}, layer ${await drawnColumn(page)}, ${JSON.stringify(blind)}`);
    } else ok(`blinded: nothing drawn, the line says why ("${blind.text.replace(/\s+/g, " ").trim()}"), Residuals disabled`);

    const wide = await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth);
    if (wide) fail("sideways scroll");
    // (The result card's own requests the plan refuses while the outcome is blinded are its errors, not this check's.)
    const real = errors.filter((e) => !/Failed to load resource|403: outcome blinding is on/.test(e));
    if (real.length) fail(`console errors: ${real.slice(0, 3).join(" | ")}`);
    else ok("no console error");
  } catch (e) {
    fail(e.message.split("\n")[0]);
  } finally {
    await browser.close();
  }
  console.log(`\n${failures.length ? `${failures.length} FAILURE(S)` : "all passed"}; screenshots in ${outDir}`);
  for (const f of failures) console.log(`  ${f}`);
  process.exit(failures.length ? 1 : 0);
})().catch((e) => { console.error(e); process.exit(1); });
