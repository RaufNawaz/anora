// Browser check of the map on software WebGL (PLAN_1_0 0.3; Move 5 of docs/VISION_1_0.md), against a running Anora
// server serving a THROWAWAY COPY of a project (it saves a setting in the browser, nothing in the project). Not part of
// the build.
//
//   NODE_PATH=tools/browser/node_modules node web/scripts/verify_software_gl.cjs <server url> <screenshot folder>
//
// When the renderer is a software device (SwiftShader, llvmpipe, softpipe, Microsoft Basic Render; VERIFY_SOFTWARE_GL=1
// asks for SwiftShader, and CI's browser has no other): one line over the map says why the hexagons are off; there is no
// Hexagons button; the units are outlines (the plain fill's opacity 0 but for the hover); a link to the hexagons opens
// at a unit level; the line's Browse opens Data; its "Turn hexagons on" saves Settings' "Hexagons: Always on" (kept in
// the browser's settings), after which the line goes, the Hexagons button is back, the plain fill is back and the
// hexagons draw, with the old notice that they are slow; Settings' Hexagons back to "Off when the map is drawn in
// software" leaves the hexagons and brings the line back; the line's hide button hides it for the page; under ?safe the
// line shows and its "Turn hexagons on" turns them on for that page (the line gone, the Hexagons button back); on a phone
// (390 x 844) the line is within the screen, without Browse. On a hardware renderer: no line, the Hexagons button, the plain fill. No
// console error, no sideways scroll. Exits 1 on any failure.
const launch = require("./launch.cjs");
const fs = require("fs");
const path = require("path");

const [url, outDir] = process.argv.slice(2);
if (!url || !outDir) {
  console.error("usage: node verify_software_gl.cjs <server url> <screenshot folder>");
  process.exit(2);
}
fs.mkdirSync(outDir, { recursive: true });
const failures = [];
const ok = (m) => console.log(`  ok  ${m}`);
const fail = (m) => { failures.push(m); console.log(`  FAIL ${m}`); };
/** The app's own test of the renderer (App.tsx, SOFTWARE_GL). */
const SOFTWARE = /swiftshader|llvmpipe|softpipe|basic render/i;

async function idle(page) {
  await page.waitForFunction(() => document.querySelector(".stage") && window.__anoraMapIdle, null, { timeout: 60000 });
  await page.waitForFunction(() => !document.querySelector(".stage[data-waiting]"), null, { timeout: 60000 }).catch(() => {});
  const drawn = await page.evaluate(() => Promise.race([window.__anoraMapIdle(), new Promise((r) => setTimeout(() => r("not idle in 60 s"), 60000))]));
  if (drawn !== true) fail(`map not idle: ${drawn}`);
}
/** The level drawn, whether the hexagons are shown, and the shown level's plain fill opacity (not hovered). */
async function mapState(page) {
  return page.evaluate(() => {
    const d = window.__anoraMapDebug;
    const s = d.state();
    const v = d.visibleLevel();
    return { level: s.level, cells: v.cells, units: v.units, fill: v.units.length ? s.plainFill[v.units[0]] : null };
  });
}
const line = (page) => page.locator(".software-line");
const hexButton = (page) => page.locator(".level-btn", { hasText: "Hexagons" });
async function waitFor(page, what, fn, arg, ms = 15000) {
  return page.waitForFunction(fn, arg, { timeout: ms }).then(() => true, () => { fail(what); return false; });
}

(async () => {
  const browser = await launch({ gpu: process.env.VERIFY_SOFTWARE_GL !== "1" });
  const software = SOFTWARE.test(launch.renderer);
  if (process.env.VERIFY_SOFTWARE_GL === "1" && !software) fail(`VERIFY_SOFTWARE_GL=1 but the renderer is not a software device: ${launch.renderer}`);
  const errors = [];
  try {
    const context = await browser.newContext({ viewport: { width: 1400, height: 900 }, colorScheme: "light", deviceScaleFactor: 1 });
    const page = await context.newPage();
    page.on("console", (m) => { if (m.type() === "error" && !/Failed to load resource/.test(m.text())) errors.push(m.text()); });
    page.on("pageerror", (e) => errors.push(String(e)));
    await page.goto(url, { waitUntil: "domcontentloaded" });
    await page.waitForSelector(".level-btn");
    await idle(page);
    let s = await mapState(page);

    if (!software) {
      const shown = await line(page).count();
      if (shown || !(await hexButton(page).count()) || !(s.fill > 0)) fail(`hardware renderer: line ${shown}, Hexagons button ${await hexButton(page).count()}, plain fill ${s.fill}`);
      else ok(`hardware renderer (${launch.renderer}): no line, the Hexagons button, the plain fill at ${s.fill}; the software path is not exercised here`);
    } else {
      // The line, no Hexagons button, the units as outlines.
      const text = (await line(page).count()) ? (await line(page).innerText()).replace(/\s+/g, " ") : "";
      if (!/draws the map in software/.test(text)) fail(`no line saying the map is drawn in software (renderer ${launch.renderer})`);
      else ok(`the line: "${text}"`);
      if (await hexButton(page).count()) fail("the Hexagons button is shown on software WebGL");
      else ok(`no Hexagons button (${await page.locator(".level-btn").count()} levels)`);
      if (s.fill !== 0 || s.cells) fail(`the units are not outlines: plain fill ${s.fill}, hexagons ${s.cells}`);
      else ok(`level ${s.level}: the units are outlines (plain fill opacity 0)`);
      await page.screenshot({ path: path.join(outDir, "software-line.png") });

      // A link to the hexagons opens at a unit level.
      await page.goto("about:blank");
      await page.goto(`${url}#level=hexagons`, { waitUntil: "domcontentloaded" });
      await page.waitForSelector(".level-btn");
      await idle(page);
      s = await mapState(page);
      if (s.level === "hexagons" || s.cells) fail(`a link to the hexagons drew them: ${JSON.stringify(s)}`);
      else ok(`a link to the hexagons opens at level ${s.level}, with the line`);

      // Browse: the Data section, where Browse lists every unit's values as text.
      await line(page).getByRole("button", { name: "Browse" }).click();
      if (await waitFor(page, "the line's Browse did not open Data", () => !!document.querySelector('#section-panel[data-section="data"]:not([hidden])'))) {
        ok("the line's Browse opens Data");
      }
      await page.locator('.rail-item[data-section="data"]').click();
      await waitFor(page, "Data did not close", () => document.querySelector("#section-panel")?.hidden === true);

      // Turned on: saved as a setting, the line gone, the Hexagons button and the plain fill back, the hexagons drawn.
      await line(page).getByRole("button", { name: "Turn hexagons on" }).click();
      await waitFor(page, "the line stayed after the hexagons were turned on", () => !document.querySelector(".software-line"));
      await new Promise((r) => setTimeout(r, 500));      // the file's write
      const saved = await page.evaluate(async () => (await (await fetch("api/settings")).json()).settings.hexagons);
      s = await mapState(page);
      if (saved !== "on" || !(await hexButton(page).count()) || !(s.fill > 0)) fail(`turned on: saved ${saved}, Hexagons button ${await hexButton(page).count()}, plain fill ${s.fill}`);
      else ok(`"Turn hexagons on" saves hexagons: "on"; the Hexagons button is back and the plain fill at ${s.fill}`);
      await hexButton(page).click();
      await idle(page);
      s = await mapState(page);
      const slow = await page.locator(".pill-software").count();
      if (s.level !== "hexagons" || !s.cells || slow !== 1) fail(`the hexagons turned on: ${JSON.stringify(s)}, the slow notice ${slow}`);
      else ok("the hexagons draw, with the notice that they are slow here");

      // Settings back to auto: the map leaves the hexagons and the line returns.
      await page.locator('.rail-item[data-section="settings"]').click();
      const radio = page.locator('input[name="settings-hexagons"][value="auto"]');
      await radio.check();
      await waitFor(page, "Settings' Hexagons back to auto did not bring the line back", () => !!document.querySelector(".software-line"));
      await idle(page);
      s = await mapState(page);
      if (s.level === "hexagons" || s.cells || s.fill !== 0 || await hexButton(page).count()) fail(`back to auto: ${JSON.stringify(s)}, Hexagons button ${await hexButton(page).count()}`);
      else ok(`Settings' Hexagons back to auto: level ${s.level}, outlines, the line again, no Hexagons button`);
      await page.locator('.rail-item[data-section="settings"]').click();

      // The line's hide button: gone for the page.
      await line(page).getByRole("button", { name: "Hide this line" }).click();
      if (await line(page).count()) fail("the hide button left the line");
      else ok("the line's hide button hides it");

      // Safe mode (?safe) keeps the default, until "Turn hexagons on" is chosen on that page (as the theme).
      const safePage = await (await browser.newContext({ viewport: { width: 1400, height: 900 } })).newPage();
      await safePage.goto(new URL("?safe", url).href, { waitUntil: "domcontentloaded" });
      await safePage.waitForSelector(".software-line", { timeout: 60000 }).catch(() => {});
      const safeBefore = { line: await line(safePage).count(), hex: await hexButton(safePage).count() };
      if (safeBefore.line) await line(safePage).getByRole("button", { name: "Turn hexagons on" }).click();
      await safePage.waitForFunction(() => !document.querySelector(".software-line"), null, { timeout: 15000 }).catch(() => {});
      const safeAfter = { line: await line(safePage).count(), hex: await hexButton(safePage).count() };
      if (safeBefore.line !== 1 || safeBefore.hex || safeAfter.line || safeAfter.hex !== 1) fail(`safe mode: before ${JSON.stringify(safeBefore)}, after "Turn hexagons on" ${JSON.stringify(safeAfter)}`);
      else ok("safe mode: the line, and \"Turn hexagons on\" turns them on for the page (the line gone, the Hexagons button back)");
      // An explicit change on the safe page is kept in the settings file (SPEC_SETTINGS Call 6); put back for the phone.
      const kept = await safePage.evaluate(async () => (await (await fetch("api/settings")).json()).settings.hexagons);
      if (kept !== "on") fail(`safe mode: "Turn hexagons on" left the settings file at ${kept}`);
      else ok("safe mode: \"Turn hexagons on\" is kept in the settings file (an explicit change on that page)");
      await safePage.evaluate(() => fetch("api/settings", { method: "PUT", body: JSON.stringify({ hexagons: "auto" }),
        headers: { "X-Anora": document.querySelector('meta[name="anora-token"]')?.getAttribute("content") ?? "1", "Content-Type": "application/json" } }));

      // A phone: the line within the screen, without Browse (the phone's bar has no Data), no sideways scroll.
      const phone = await (await browser.newContext({ viewport: { width: 390, height: 844 }, hasTouch: true, isMobile: true })).newPage();
      await phone.goto(url, { waitUntil: "domcontentloaded" });
      await phone.waitForSelector(".software-line", { timeout: 60000 }).catch(() => {});
      const fit = await phone.evaluate(() => {
        const b = document.querySelector(".software-line")?.getBoundingClientRect();
        const btn = [...document.querySelectorAll(".software-line button")].filter((x) => x.offsetParent).map((x) => Math.round(x.getBoundingClientRect().height));
        return b ? { l: b.left, r: b.right, t: b.top, b: b.bottom, btn, wide: document.documentElement.scrollWidth - innerWidth } : null;
      });
      await phone.screenshot({ path: path.join(outDir, "software-line-phone.png") });
      if (!fit || fit.l < 0 || fit.r > 390 || fit.b > 844 || fit.wide > 0 || fit.btn.length !== 2) fail(`phone: the line ${JSON.stringify(fit)}`);
      else ok(`phone: the line within the screen (${Math.round(fit.l)} to ${Math.round(fit.r)} px, buttons ${fit.btn.join(", ")} px high)`);
    }

    const wide = await page.evaluate(() => document.documentElement.scrollWidth - innerWidth);
    if (wide > 0) fail(`sideways scroll of ${wide} px`);
    else ok("no sideways scroll");
    if (errors.length) fail(`console errors: ${errors.slice(0, 5).join(" | ")}`);
    else ok("no console error");
  } catch (e) {
    fail(`stopped: ${e.message.split("\n")[0]}`);
  } finally {
    await browser.close();
  }
  console.log(`\n${failures.length ? `${failures.length} FAILURE(S)` : "all passed"}; screenshots in ${outDir}`);
  for (const f of failures) console.log(`  ${f}`);
  process.exit(failures.length ? 1 : 0);
})().catch((e) => { console.error(e); process.exit(1); });
