// Browser check of the built map against a running Anora server. Not part of the build.
//
//   node web/scripts/verify.cjs <server url> <screenshot folder> [label]
//
// Playwright is not a dependency of web/: point NODE_PATH at a node_modules that has it, e.g.
//   NODE_PATH=tools/goldens/node_modules node web/scripts/verify.cjs http://127.0.0.1:8750/ /tmp/shots [label] [offline]
// Start the server first (it serves web/dist, so run `npm run build` in web/ before):
//   .venv/bin/python -c "from anora.server import serve; serve('<frame folder>', port=8750, open_browser=False)"
//
// At 1400x900 and 390x844, in the light and the dark theme: loads the page, switches to every
// level and to hexagons, hovers and clicks a unit and reads its card, follows a link in the
// card, closes it with Esc (focus must return to the map), clicks a hexagon and reads its card,
// opens the checks panel and reads every row, reloads from the address hash, and checks that
// there is no horizontal scroll, that controls are at least 44 px tall on the narrow screen,
// and that no console error occurred. Failed requests to the basemap's host are ignored (the
// map must work without it) but whether the basemap loaded is reported. Exits 1 on any failure.
const { chromium } = require("playwright");
const fs = require("fs");
const path = require("path");

const [url, outDir, label = "run", mode = ""] = process.argv.slice(2);
// "offline": every request to the basemap's host is refused, as on a machine with no network.
const OFFLINE = mode === "offline";
if (!url || !outDir) {
  console.error("usage: node verify.cjs <server url> <screenshot folder> [label]");
  process.exit(2);
}
fs.mkdirSync(outDir, { recursive: true });

const BASEMAP_HOST = "tiles.openfreemap.org";
const SIZES = [{ name: "desktop", width: 1400, height: 900 }, { name: "phone", width: 390, height: 844 }];
const THEMES = ["light", "dark"];
const failures = [];
const report = [];

function fail(ctx, msg) {
  failures.push(`${ctx}: ${msg}`);
  console.log(`  FAIL ${msg}`);
}
function ok(msg) {
  console.log(`  ok   ${msg}`);
}

async function idle(page) {
  // The "Loading" pill disappears when a level's geometry or the grid has arrived.
  await page.waitForFunction(() => ![...document.querySelectorAll(".pill")].some((p) => p.textContent === "Loading"),
    null, { timeout: 30000 });
  await page.waitForTimeout(400);
}

/** Hover a grid of points over the visible map until the tooltip shows; returns the hits. */
async function scan(page, want, limit = 40, settleMs = 0) {
  const box = await page.locator(".stage").boundingBox();
  const sheet = await page.locator(".dock").first().boundingBox().catch(() => null);
  const hits = [];
  const seen = new Set();
  const nx = 20, ny = 14;
  for (let j = 1; j < ny; j++) {
    for (let i = 1; i < nx; i++) {
      const x = box.x + (box.width * i) / nx;
      const y = box.y + (box.height * j) / ny;
      if (sheet && x >= sheet.x - 8 && x <= sheet.x + sheet.width + 8 && y >= sheet.y - 8) continue;
      await page.mouse.move(x, y);
      if (settleMs) await page.waitForTimeout(settleMs);
      const read = () => page.evaluate(() => {
        const el = document.querySelector(".tooltip");
        return el ? [el.querySelector(".tt-title")?.textContent ?? "", el.querySelector(".tt-sub")?.textContent ?? ""] : null;
      });
      let t = await read();
      if (t && settleMs) {
        // deck.gl picks on a later frame: wait until the tooltip stops changing at this point.
        for (let k = 0; k < 10; k++) {
          await page.waitForTimeout(settleMs);
          const again = await read();
          if (again && again[0] === t[0]) break;
          t = again;
        }
      }
      if (t && want(t[0], t[1]) && !seen.has(t[0])) {
        seen.add(t[0]);
        hits.push({ x, y, title: t[0], sub: t[1] });
        if (hits.length >= limit) return hits;
      }
    }
  }
  return hits;
}

async function noSideScroll(page, ctx) {
  const m = await page.evaluate(() => ({
    sw: document.documentElement.scrollWidth, cw: document.documentElement.clientWidth,
    bsw: document.body.scrollWidth, bcw: document.body.clientWidth,
  }));
  if (m.sw > m.cw || m.bsw > m.bcw) fail(ctx, `horizontal scroll: ${JSON.stringify(m)}`);
  else ok(`no horizontal scroll (${m.sw} <= ${m.cw})`);
}

async function shot(page, ctx, name) {
  const file = path.join(outDir, `${label}-${ctx}-${name}.png`);
  await page.screenshot({ path: file });
  return file;
}

async function runOne(browser, size, theme) {
  const ctx = `${size.name}-${theme}`;
  console.log(`\n${ctx}`);
  const context = await browser.newContext({
    viewport: { width: size.width, height: size.height }, colorScheme: theme, deviceScaleFactor: 1,
    // The dark runs also emulate prefers-reduced-motion: reduce.
    reducedMotion: theme === "dark" ? "reduce" : "no-preference",
  });
  if (OFFLINE) await context.route((u) => u.hostname === BASEMAP_HOST, (route) => route.abort("internetdisconnected"));
  const page = await context.newPage();
  const errors = [];
  const basemapFailures = [];
  page.on("console", (m) => {
    if (m.type() !== "error") return;
    const where = m.location()?.url ?? "";
    if (where.includes(BASEMAP_HOST) || m.text().includes(BASEMAP_HOST)) return;
    errors.push(m.text());
  });
  page.on("pageerror", (e) => errors.push(`pageerror: ${e.message}`));
  page.on("requestfailed", (r) => {
    if (r.url().includes(BASEMAP_HOST)) basemapFailures.push(r.url());
    else errors.push(`request failed: ${r.url()} ${r.failure()?.errorText}`);
  });
  page.on("response", (r) => {
    if (r.status() >= 400 && !r.url().includes(BASEMAP_HOST)) errors.push(`HTTP ${r.status()} ${r.url()}`);
  });

  const shots = [];
  await page.goto(url, { waitUntil: "domcontentloaded" });
  await page.waitForSelector(".level-btn", { timeout: 30000 });
  await page.waitForSelector(".maplibregl-canvas");
  await idle(page);
  await page.waitForFunction(() => ["loaded", "unavailable"].includes(document.documentElement.dataset.basemap ?? ""),
    null, { timeout: 20000 }).catch(() => {});
  const basemap = await page.evaluate(() => document.documentElement.dataset.basemap);
  const attribution = await page.locator(".maplibregl-ctrl-attrib").textContent().catch(() => null);
  ok(`basemap: ${basemap}; attribution: ${attribution ? JSON.stringify(attribution.trim()) : "none"}`);
  const REQUIRED = "OpenFreeMap © OpenMapTiles Data from OpenStreetMap";
  if (basemap === "loaded" && (attribution ?? "").split(REQUIRED).length - 1 !== 1) {
    fail(ctx, `the basemap attribution should read "${REQUIRED}" once; got ${JSON.stringify(attribution)}`);
  }
  if (basemap === "loaded") {
    // The credit must be readable: inside the window and not under the zoom buttons.
    const geo = await page.evaluate(() => {
      const a = document.querySelector(".maplibregl-ctrl-attrib-inner")?.getBoundingClientRect();
      const n = document.querySelector(".maplibregl-ctrl-group")?.getBoundingClientRect();
      return a && n ? { aRight: a.right, aTop: a.top, aBottom: a.bottom, nLeft: n.left, nTop: n.top, nBottom: n.bottom, w: innerWidth } : null;
    });
    const overlaps = geo && geo.aRight > geo.nLeft && geo.aBottom > geo.nTop && geo.aTop < geo.nBottom;
    if (!geo || overlaps || geo.aRight > geo.w) fail(ctx, `attribution clipped or under the zoom buttons: ${JSON.stringify(geo)}`);
    else ok("attribution clear of the zoom buttons");
  }
  if (basemap === "unavailable" && !(await page.locator(".pill", { hasText: "Basemap unavailable" }).count())) {
    fail(ctx, "the basemap is unavailable but the page does not say so");
  }
  const effectiveDark = await page.evaluate(() => getComputedStyle(document.body).backgroundColor);
  ok(`body background ${effectiveDark}`);

  const header = (await page.locator(".top").innerText()).replace(/\s+/g, " ");
  ok(`header: ${header}`);
  if (!/H3 resolution \d+/.test(header)) fail(ctx, "header lacks the hexagon resolution");

  // Every level, then hexagons.
  const buttons = page.locator(".level-btn");
  const n = await buttons.count();
  const levelNames = [];
  for (let i = 0; i < n; i++) {
    const b = buttons.nth(i);
    const name = (await b.innerText()).replace(/\s+/g, " ").trim();
    levelNames.push(name);
    await b.click();
    await idle(page);
    if ((await b.getAttribute("aria-pressed")) !== "true") fail(ctx, `level ${name} not pressed after click`);
    const hash = await page.evaluate(() => location.hash);
    shots.push(await shot(page, ctx, `level-${i}`));
    ok(`level "${name}" shown; hash ${hash}`);
    await noSideScroll(page, ctx);
  }

  // A unit at the finest admin level: hover, click, read the card.
  await buttons.nth(n - 2).click();
  await idle(page);
  const hits = await scan(page, (t, s) => !s.startsWith("Hexagon"), 3);
  if (!hits.length) {
    fail(ctx, "no unit found under the pointer");
  } else {
    const h = hits[hits.length - 1];
    ok(`tooltip over a unit: "${h.title}" (${h.sub})`);
    await page.mouse.click(h.x, h.y);
    await page.waitForFunction(() => {
      const t = document.querySelector(".card h2")?.textContent;
      return t && t !== "Loading";
    }, null, { timeout: 10000 });
    const card = await page.evaluate(() => ({
      title: document.querySelector(".card h2")?.textContent,
      kicker: document.querySelector(".card .kicker")?.textContent,
      lineage: [...document.querySelectorAll(".card .lineage li")].map((li) => li.innerText.replace(/\s+/g, " ")),
      facts: [...document.querySelectorAll(".card .facts > div")].map((d) => d.innerText.replace(/\s+/g, " ")),
      neighbours: [...document.querySelectorAll(".card .card-section .unit-list .link")].map((b) => b.textContent),
    }));
    if (card.title !== h.title) fail(ctx, `card title ${card.title} != hovered ${h.title}`);
    if (!card.facts.some((f) => /^Area [\d,]+(\.\d+)? km²$/.test(f))) fail(ctx, `no area fact: ${card.facts}`);
    if (!card.facts.some((f) => /^Hexagon cells [\d,]+$/.test(f))) fail(ctx, `no hexagon count: ${card.facts}`);
    ok(`card: ${JSON.stringify(card)}`);
    shots.push(await shot(page, ctx, "card"));
    await noSideScroll(page, ctx);
    const hash = await page.evaluate(() => location.hash);
    if (!hash.includes("unit=")) fail(ctx, `hash lacks the unit: ${hash}`);

    // Reload from the hash: same level, same unit.
    await page.reload({ waitUntil: "domcontentloaded" });
    await page.waitForFunction((t) => document.querySelector(".card h2")?.textContent === t, card.title, { timeout: 15000 })
      .then(() => ok(`reload from ${hash} reopened "${card.title}"`))
      .catch(() => fail(ctx, `reload from ${hash} did not reopen the card`));
    await idle(page);

    // Follow the parent in the hierarchy.
    const anc = page.locator(".card .lineage .link");
    if (await anc.count()) {
      const parent = anc.last();
      const pname = await parent.textContent();
      await parent.click();
      await page.waitForFunction((t) => document.querySelector(".card h2")?.textContent === t, pname, { timeout: 10000 })
        .then(() => ok(`ancestor link opened "${pname}"`))
        .catch(() => fail(ctx, `ancestor link ${pname} did not open its card`));
      const focused = await page.evaluate(() => document.activeElement?.id);
      if (focused !== "card-title") fail(ctx, `focus after following a link is on #${focused}, not the card title`);
      await idle(page);
      shots.push(await shot(page, ctx, "card-parent"));
    }

    // Esc closes the card and returns focus to the map.
    await page.keyboard.press("Escape");
    await page.waitForTimeout(200);
    const after = await page.evaluate(() => ({
      card: !!document.querySelector(".card"),
      focus: document.activeElement?.className ?? "",
    }));
    if (after.card) fail(ctx, "Esc did not close the card");
    else if (!String(after.focus).includes("maplibregl-canvas")) fail(ctx, `focus after Esc on "${after.focus}"`);
    else ok("Esc closed the card; focus is on the map");

    // The find box, by keyboard: back at the unit's level, type its name, press Enter.
    await buttons.nth(n - 2).click();
    await idle(page);
    const target = hits[0].title;
    await page.locator("#find-input").fill(target);
    await page.keyboard.press("Enter");
    await page.waitForFunction((t) => document.querySelector(".card h2")?.textContent === t, target, { timeout: 10000 })
      .then(() => ok(`find "${target}" + Enter opened its card`))
      .catch(() => fail(ctx, `find "${target}" did not open its card`));
    await idle(page);
    await page.keyboard.press("Escape");
  }

  // A hexagon.
  await buttons.nth(n - 1).click();
  await idle(page);
  const hex = await scan(page, (t, s) => s.startsWith("Hexagon"), 1, 40);
  if (!hex.length) {
    fail(ctx, "no hexagon under the pointer");
  } else {
    await page.mouse.click(hex[0].x, hex[0].y);
    await page.waitForSelector(".card .lineage", { timeout: 10000 }).catch(() => {});
    const hc = await page.evaluate(() => ({
      kicker: document.querySelector(".card .kicker")?.textContent,
      title: document.querySelector(".card h2")?.textContent,
      lineage: [...document.querySelectorAll(".card .lineage li")].map((li) => li.innerText.replace(/\s+/g, " ")),
      facts: [...document.querySelectorAll(".card .facts > div")].map((d) => d.innerText.replace(/\s+/g, " ")),
    }));
    if (hc.title !== hex[0].title) fail(ctx, `hexagon card ${hc.title} != hovered ${hex[0].title}`);
    if (!hc.facts.some((f) => f.startsWith("Assigned"))) fail(ctx, "hexagon card does not say how it was assigned");
    if (hc.lineage.length < 2) fail(ctx, `hexagon card lists ${hc.lineage.length} containing units`);
    ok(`hexagon card: ${JSON.stringify(hc)}`);
    shots.push(await shot(page, ctx, "hexagon-card"));
    await noSideScroll(page, ctx);
    await page.keyboard.press("Escape");
  }

  // Checks panel.
  await page.locator(".chip").click();
  await page.waitForSelector(".check", { timeout: 60000 });
  const rows = await page.evaluate(() => [...document.querySelectorAll(".check")].map((li) => ({
    name: li.querySelector("h3")?.textContent,
    result: li.querySelector(".status span:last-child")?.textContent,
    hasIcon: !!li.querySelector(".status svg"),
    measured: (li.querySelector(".measured")?.textContent ?? "").length,
    reference: (li.querySelector(".reference")?.textContent ?? "").length,
  })));
  const chip = (await page.locator(".chip").innerText()).replace(/\s+/g, " ");
  if (rows.length !== 7) fail(ctx, `checks panel lists ${rows.length} rows`);
  for (const r of rows) {
    if (!["pass", "warn", "FAIL"].includes(r.result) || !r.hasIcon || !r.measured || !r.reference) {
      fail(ctx, `check row incomplete: ${JSON.stringify(r)}`);
    }
  }
  ok(`chip "${chip}"; checks ${rows.map((r) => `${r.name}=${r.result}`).join(", ")}`);
  // The study area, when the frame has one: every included and excluded id is listed.
  const sa = await page.evaluate(async () => (await (await fetch("/api/project")).json()).study_area);
  const saText = await page.locator(".study-area").innerText().catch(() => null);
  if (sa) {
    const ids = [...(sa.level0_included ?? []), ...(sa.level0_excluded ?? [])].map((r) => r.id);
    const missing = ids.filter((id) => !(saText ?? "").includes(id));
    if (!saText || missing.length) fail(ctx, `study area not listed in the checks panel (missing ${missing})`);
    else ok(`study area listed: ${JSON.stringify(saText.replace(/\s+/g, " "))}`);
    const header = await page.locator(".top .meta").innerText();
    if (!/Study area: /.test(header)) fail(ctx, "the header does not mention the study area");
  } else if (saText) {
    fail(ctx, "a study area is shown but the server reports none");
  } else {
    ok("no study area recorded; none shown");
  }
  shots.push(await shot(page, ctx, "checks"));
  await noSideScroll(page, ctx);
  await page.keyboard.press("Escape");

  // Keyboard: the first control takes focus with a visible ring.
  await page.locator("body").click({ position: { x: 1, y: 1 } });
  await page.keyboard.press("Tab");
  const ring = await page.evaluate(() => {
    const a = document.activeElement;
    if (!a || a === document.body) return null;
    const s = getComputedStyle(a);
    return { tag: a.tagName, cls: a.className, outline: `${s.outlineStyle} ${s.outlineWidth}` };
  });
  if (!ring || ring.outline.startsWith("none")) fail(ctx, `no focus ring on the first control: ${JSON.stringify(ring)}`);
  else ok(`focus ring on first Tab: ${JSON.stringify(ring)}`);

  if (size.width < 720) {
    const small = await page.evaluate(() => [...document.querySelectorAll(".level-btn, .icon-btn, .chip, .maplibregl-ctrl-group button, .find input")]
      .map((e) => ({ cls: e.className, h: Math.round(e.getBoundingClientRect().height), w: Math.round(e.getBoundingClientRect().width) }))
      .filter((r) => r.h > 0 && (r.h < 44 || r.w < 44)));
    if (small.length) fail(ctx, `controls under 44 px: ${JSON.stringify(small)}`);
    else ok("every control at least 44 px");
  }

  // The theme toggle: flips the theme and is remembered across a reload.
  if (size.name === "desktop") {
    const before = await page.evaluate(() => getComputedStyle(document.body).backgroundColor);
    await page.locator(".actions .icon-btn").click();
    await page.waitForTimeout(300);
    const flipped = await page.evaluate(() => ({ t: document.documentElement.dataset.theme, bg: getComputedStyle(document.body).backgroundColor }));
    await page.reload({ waitUntil: "domcontentloaded" });
    await page.waitForSelector(".level-btn");
    const kept = await page.evaluate(() => document.documentElement.dataset.theme);
    if (flipped.bg === before || kept !== flipped.t) fail(ctx, `theme toggle: ${before} -> ${JSON.stringify(flipped)}, after reload ${kept}`);
    else ok(`theme toggle: ${before} -> ${flipped.bg} (${flipped.t}), kept after reload`);
    await page.evaluate(() => { try { localStorage.clear(); } catch { /* */ } });
  }

  if (errors.length) fail(ctx, `console errors: ${JSON.stringify(errors.slice(0, 10))}`);
  else ok("no console errors");
  if (OFFLINE && basemap !== "unavailable") fail(ctx, `offline, but the basemap status is ${basemap}`);
  report.push({ ctx, basemap, basemapRequestFailures: basemapFailures.length, levels: levelNames, shots });
  await context.close();
}

(async () => {
  const browser = await chromium.launch();
  try {
    for (const size of SIZES) for (const theme of THEMES) await runOne(browser, size, theme);
  } finally {
    await browser.close();
  }
  fs.writeFileSync(path.join(outDir, `${label}-report.json`), JSON.stringify({ failures, report }, null, 2));
  console.log(`\n${failures.length ? `${failures.length} FAILURE(S)` : "all passed"}; screenshots in ${outDir}`);
  for (const f of failures) console.log(`  ${f}`);
  process.exit(failures.length ? 1 : 0);
})();
