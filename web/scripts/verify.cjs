// Browser check of the built map against a running Anora server. Not part of the build.
//
//   node web/scripts/verify.cjs <server url> <screenshot folder> [label]
//
// Playwright is not a dependency of web/: point NODE_PATH at a node_modules that has it, e.g.
//   NODE_PATH=tools/goldens/node_modules node web/scripts/verify.cjs http://127.0.0.1:8750/ /tmp/shots [label] [offline]
// Start the server first (it serves web/dist, so run `npm run build` in web/ before):
//   .venv/bin/anora open --project projects/<name> --port 8750 --no-browser
// Each screen size and theme must finish within VERIFY_CONTEXT_LIMIT_MS (default 6 minutes) and
// each wait for the map to go idle within 60 s; either limit fails the run, naming the step.
//
// At 1400x900 and 390x844, in the light and the dark theme: loads the page, switches to every
// level and to hexagons, hovers and clicks a unit and reads its card, follows a link in the
// card, closes it with Esc (focus must return to the map), clicks a hexagon and reads its card,
// opens the checks panel and reads every row, reloads from the address hash, and checks that
// there is no horizontal scroll, that controls are at least 44 px tall on the narrow screen,
// and that no console error occurred. Failed requests to the basemap's host are ignored (the
// map must work without it) but whether the basemap loaded is reported. Exits 1 on any failure.
//
// Map checks (through the test hooks MapView puts on window: __anoraMapIdle, __anoraMapDebug):
// every screenshot waits until the level's geometry is drawn and the map is idle; the attribution
// control exists exactly once (also after a theme switch); at the finest level, levels 0 and 1 are
// drawn as context layers above the fine outlines; over the hexagons the parents sit above the
// cells and the cells under the basemap's first place label; a hexagon selected at country zoom
// gets the ring; and the hexagons at country zoom are not a mesh: see hexagonTone().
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

// The last thing reported, named in a timeout.
let lastStep = "start";
function fail(ctx, msg) {
  failures.push(`${ctx}: ${msg}`);
  console.log(`  FAIL ${msg}`);
  lastStep = `FAIL ${msg}`.slice(0, 200);
}
function ok(msg) {
  console.log(`  ok   ${msg}`);
  lastStep = msg.slice(0, 200);
}

// No run may hang: each screen size and theme gets CONTEXT_LIMIT_MS, after which the run stops
// with a failure naming what it was doing. Override with VERIFY_CONTEXT_LIMIT_MS.
const CONTEXT_LIMIT_MS = Number(process.env.VERIFY_CONTEXT_LIMIT_MS) || 6 * 60 * 1000;
const IDLE_LIMIT_MS = 60000;

/** Rejects after `ms`, naming `what` (a string, or a function read at that moment), whatever the
 * promise does (a frozen page never answers). */
function within(promise, ms, what) {
  let timer;
  return Promise.race([
    promise,
    new Promise((_, reject) => { timer = setTimeout(() => reject(new Error(`timed out after ${ms / 1000} s: ${typeof what === "function" ? what() : what}`)), ms); }),
  ]).finally(() => clearTimeout(timer));
}

async function idle(page, ctx = "?") {
  const level = await page.evaluate(() =>
    document.querySelector('.level-btn[aria-pressed="true"]')?.textContent?.replace(/\s+/g, " ").trim() ?? "no level")
    .catch(() => "unknown level");
  // The "Loading" pill disappears when a level's geometry or the grid has arrived ...
  const loaded = await page.waitForFunction(() => ![...document.querySelectorAll(".pill")].some((p) => p.textContent === "Loading"),
    null, { timeout: 120000 }).then(() => true, () => false);
  if (!loaded) {
    fail(ctx, `level "${level}" still loading after 120 s`);
    return;
  }
  // ... but the map draws it later: wait until the level's data is in the map and the map is idle.
  const drawn = await within(page.evaluate((ms) => Promise.race([
    window.__anoraMapIdle ? window.__anoraMapIdle() : Promise.resolve("no test hook"),
    new Promise((r) => setTimeout(() => r(`not idle within ${ms / 1000} s`), ms)),
  ]), IDLE_LIMIT_MS), IDLE_LIMIT_MS + 5000, "the page did not answer").catch((e) => e.message);
  if (drawn !== true) fail(ctx, `level "${level}": map not idle with the level drawn: ${drawn}`);
  await page.waitForTimeout(400);
}

/** The tone at each [x, y] page point of the screenshot `png`: the mean luminance (0-255, Rec. 709
 * weights) of the 5 x 5 pixels around it, so a mesh of thin lines counts as the grey it reads as.
 * Decoded in the page. */
async function luminance(page, png, points) {
  return page.evaluate(async ({ b64, points }) => {
    const img = new Image();
    img.src = `data:image/png;base64,${b64}`;
    await img.decode();
    const c = new OffscreenCanvas(img.width, img.height);
    const g = c.getContext("2d");
    g.drawImage(img, 0, 0);
    const d = g.getImageData(0, 0, img.width, img.height).data;
    return points.map(([x, y]) => {
      let sum = 0, n = 0;
      for (let dy = -2; dy <= 2; dy++) {
        for (let dx = -2; dx <= 2; dx++) {
          const px = Math.round(x) + dx, py = Math.round(y) + dy;
          if (px < 0 || py < 0 || px >= img.width || py >= img.height) continue;
          const i = (py * img.width + px) * 4;
          sum += 0.2126 * d[i] + 0.7152 * d[i + 1] + 0.0722 * d[i + 2];
          n++;
        }
      }
      return sum / n;
    });
  }, { b64: png.toString("base64"), points });
}

/** Points on a 48 x 32 grid over the map, kept clear of its edges and controls, that fall inside
 * the study area (asked of the map while the level-0 fill is shown), as longitude and latitude. */
async function insideLngLats(page) {
  const box = await page.locator(".maplibregl-canvas").boundingBox();
  const grid = [];
  for (let j = 1; j < 32; j++) {
    for (let i = 1; i < 48; i++) {
      const x = (box.width * i) / 48, y = (box.height * j) / 32;
      if (y < 12 || y > box.height - 72) continue;
      grid.push([x, y]);
    }
  }
  return page.evaluate((pts) => {
    const d = window.__anoraMapDebug;
    const inside = d.inside(pts);
    return d.toLngLat(pts.filter((_, k) => inside[k]));
  }, grid);
}

/** Page coordinates of these places on the map as it is now (the map can change size between
 * levels on a phone, when the find box comes and goes). */
async function pagePoints(page, lngLats) {
  const box = await page.locator(".maplibregl-canvas").boundingBox();
  const pts = await page.evaluate((ll) => window.__anoraMapDebug.toPoint(ll), lngLats);
  return pts.map(([x, y]) => [box.x + x, box.y + y]);
}

function inPage(pts, size) {
  return pts.every(([x, y]) => x >= 0 && y >= 0 && x < size.width && y < size.height);
}

/** The hexagon view at country zoom must read as a tint, not as a grey (or, in the dark theme,
 * pale) mesh. Method: the same camera is screenshotted at level 0 (one unit: the basemap plus the
 * unit fill) and over the hexagons; at ~200-300 grid points inside the study area (the same
 * places in both, re-projected in case the map changed size) the change in tone (5 x 5 mean
 * luminance, see luminance()) is taken, and its median must not exceed HEX_TONE_MAX. The parent
 * lines drawn over the cells change the tone of a minority of points, which the median ignores.
 * Measured 29 November 2026 on Pakistan (OCHA) and India (GADM), 1400 x 900 and 390 x 844, light
 * and dark: the cells as drawn now, median 7.6-15.3; the old drawing (instanced cells outlined at
 * a constant 0.6 px, alpha 110, fill alpha max(2.5 x fill opacity, 0.15)), median 51.6-107.5. */
const HEX_TONE_MAX = 30;
async function hexagonTone(page, ctx, size, level0, hexPng) {
  const after = await pagePoints(page, level0.lngLats);
  if (!inPage(after, size)) return fail(ctx, "the study area moved off the screen between level 0 and the hexagons");
  const a = await luminance(page, level0.png, level0.points);
  const b = await luminance(page, hexPng, after);
  const diffs = a.map((v, k) => Math.abs(v - b[k])).sort((x, y) => x - y);
  const med = diffs[Math.floor(diffs.length / 2)];
  const p90 = diffs[Math.floor(diffs.length * 0.9)];
  const msg = `hexagon tone at country zoom: median change ${med?.toFixed(1)} (max ${HEX_TONE_MAX}), p90 ${p90?.toFixed(1)}, over ${diffs.length} points inside the study area`;
  if (diffs.length < 50) fail(ctx, `too few points inside the study area to judge the hexagons (${diffs.length})`);
  else if (!(med <= HEX_TONE_MAX)) fail(ctx, msg);
  else ok(msg);
}

async function mapState(page) {
  return page.evaluate(() => window.__anoraMapDebug?.state() ?? null);
}

/** Layer ids in drawing order (bottom first), visible ones only. */
function visibleOrder(state) {
  return state.layers.filter((l) => l.visible).map((l) => l.id);
}

/** Hover a grid of points over the visible map until the tooltip shows; returns the hits. */
async function scan(page, want, limit = 40, settleMs = 0) {
  const box = await page.locator(".stage").boundingBox();
  // (Counted first: boundingBox() on a missing element waits out Playwright's 30 s timeout.)
  const sheet = (await page.locator(".dock").count()) ? await page.locator(".dock").first().boundingBox() : null;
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
  await idle(page, ctx);
  await page.waitForFunction(() => ["loaded", "unavailable"].includes(document.documentElement.dataset.basemap ?? ""),
    null, { timeout: 20000 }).catch(() => {});
  const basemap = await page.evaluate(() => document.documentElement.dataset.basemap);
  const attribution = await page.locator(".maplibregl-ctrl-attrib").textContent().catch(() => null);
  ok(`basemap: ${basemap}; attribution: ${attribution ? JSON.stringify(attribution.trim()) : "none"}`);
  const REQUIRED = "OpenFreeMap © OpenMapTiles Data from OpenStreetMap";
  if (basemap === "loaded" && (attribution ?? "").split(REQUIRED).length - 1 !== 1) {
    fail(ctx, `the basemap attribution should read "${REQUIRED}" once; got ${JSON.stringify(attribution)}`);
  }
  const attribControls = await page.locator(".maplibregl-ctrl-attrib").count();
  if (basemap === "loaded" && attribControls !== 1) fail(ctx, `${attribControls} attribution controls; want exactly 1`);
  else ok(`${attribControls} attribution control(s)`);
  const first = await mapState(page);
  if (!first) fail(ctx, "the map's test hook is missing");
  else if (first.hiddenBasemapLayers.length) ok(`basemap layers hidden: ${first.hiddenBasemapLayers.join(", ")}`);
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
  let level0 = null;
  for (let i = 0; i < n; i++) {
    const b = buttons.nth(i);
    const name = (await b.innerText()).replace(/\s+/g, " ").trim();
    levelNames.push(name);
    await b.click();
    await idle(page, ctx);
    if ((await b.getAttribute("aria-pressed")) !== "true") fail(ctx, `level ${name} not pressed after click`);
    const hash = await page.evaluate(() => location.hash);
    shots.push(await shot(page, ctx, `level-${i}`));
    ok(`level "${name}" shown; hash ${hash}`);
    await noSideScroll(page, ctx);
    const st = await mapState(page);
    const order = visibleOrder(st);
    const at = (id) => order.indexOf(id);
    if (i === 0) {
      // Level 0 is one outline and a fill: keep its pixels as the reference for the hexagons.
      const lngLats = await insideLngLats(page);
      level0 = { png: await page.screenshot(), lngLats, points: await pagePoints(page, lngLats) };
    }
    if (st.unitFeatures === 0 && i < n - 1) fail(ctx, `level "${name}" drew no units`);
    if (i >= 2 && i < n - 1) {
      // A level finer than 1: levels 0 and 1 are drawn above it as context.
      const ctxOk = at("anora-context-1") > at("anora-line") && at("anora-context-0") > at("anora-context-1")
        && at("anora-line") >= 0 && st.contextLevels.some((c) => c.level === 0 && c.features > 0)
        && st.contextLevels.some((c) => c.level === 1 && c.features > 0);
      if (!ctxOk) fail(ctx, `level "${name}": parents not drawn above it: ${JSON.stringify({ order: order.filter((x) => x.startsWith("anora")), context: st.contextLevels })}`);
      else ok(`level "${name}": levels 1 and 0 drawn above it (${st.contextLevels.map((c) => `${c.level}: ${c.features}`).join(", ")})`);
    }
    if (i === n - 1) {
      // Hexagons: cells under the first place label, parents above the cells.
      const cells = order.findIndex((x) => x.startsWith("deck-layer-group-before"));
      const anchor = st.layers.findIndex((l) => l.id === "anora-label-anchor");
      const parents = at("anora-context-1") >= 0 ? at("anora-context-1") : at("anora-context-0");
      const cellsIdx = st.layers.findIndex((l) => l.id.startsWith("deck-layer-group-before"));
      if (cells < 0 || parents < cells || cellsIdx !== anchor - 1) {
        fail(ctx, `hexagon layer order wrong: ${JSON.stringify(st.layers.map((l) => l.id))}`);
      } else {
        const label = st.layers[anchor + 1]?.id ?? "(none: the cells are last)";
        ok(`hexagons drawn under "${label}"; parents above (${st.contextLevels.map((c) => `level ${c.level}: ${c.features}`).join(", ")}); cell ${st.cellWidthPx.toFixed(1)} px wide`);
      }
      if (level0) await hexagonTone(page, ctx, size, level0, await page.screenshot());
    }
  }

  // A unit at the finest admin level: hover, click, read the card.
  await buttons.nth(n - 2).click();
  await idle(page, ctx);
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
    await idle(page, ctx);
    ok(`selected unit ring: ${(await mapState(page)).ring ? "shown (the unit is under 20 px)" : "not shown"}`);
    shots.push(await shot(page, ctx, "card"));
    await noSideScroll(page, ctx);
    const hash = await page.evaluate(() => location.hash);
    if (!hash.includes("unit=")) fail(ctx, `hash lacks the unit: ${hash}`);

    // Reload from the hash: same level, same unit.
    await page.reload({ waitUntil: "domcontentloaded" });
    await page.waitForFunction((t) => document.querySelector(".card h2")?.textContent === t, card.title, { timeout: 15000 })
      .then(() => ok(`reload from ${hash} reopened "${card.title}"`))
      .catch(() => fail(ctx, `reload from ${hash} did not reopen the card`));
    await idle(page, ctx);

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
      await idle(page, ctx);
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
    await idle(page, ctx);
    const target = hits[0].title;
    await page.locator("#find-input").fill(target);
    await page.keyboard.press("Enter");
    await page.waitForFunction((t) => document.querySelector(".card h2")?.textContent === t, target, { timeout: 10000 })
      .then(() => ok(`find "${target}" + Enter opened its card`))
      .catch(() => fail(ctx, `find "${target}" did not open its card`));
    await idle(page, ctx);
    await page.keyboard.press("Escape");
  }

  // A hexagon.
  await buttons.nth(n - 1).click();
  await idle(page, ctx);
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
    await idle(page, ctx);
    const hs = await mapState(page);
    if (hs.cellWidthPx < 20 && !hs.ring) fail(ctx, `a ${hs.cellWidthPx.toFixed(1)} px hexagon is selected but has no ring`);
    else ok(`selected hexagon ${hs.cellWidthPx.toFixed(1)} px wide; ring ${hs.ring ? "shown" : "not needed"}`);
    if (!hc.facts.some((f) => f.startsWith("Assigned"))) fail(ctx, "hexagon card does not say how it was assigned");
    if (hc.lineage.length < 2) fail(ctx, `hexagon card lists ${hc.lineage.length} containing units`);
    ok(`hexagon card: ${JSON.stringify(hc)}`);
    shots.push(await shot(page, ctx, "hexagon-card"));
    await noSideScroll(page, ctx);
    // Zoomed out until the selected cell is a few pixels wide, it must be marked by the ring.
    // (By keyboard: on a phone the card's sheet covers the zoom buttons.)
    await page.locator(".maplibregl-canvas").focus();
    for (let k = 0; k < 4; k++) {
      await page.keyboard.press("Minus");
      await page.waitForTimeout(350);
    }
    await idle(page, ctx);
    const small = await mapState(page);
    if (small.cellWidthPx < 20 && !small.ring) fail(ctx, `zoomed out, the selected ${small.cellWidthPx.toFixed(1)} px hexagon has no ring`);
    else if (small.cellWidthPx >= 20) fail(ctx, `zooming out left the cell ${small.cellWidthPx.toFixed(1)} px wide; the ring was not tested`);
    else ok(`zoomed out: the selected hexagon is ${small.cellWidthPx.toFixed(1)} px wide and ringed`);
    shots.push(await shot(page, ctx, "hexagon-ring"));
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
    if (basemap === "loaded") {
      await page.waitForFunction(() => document.documentElement.dataset.basemap !== "loading", null, { timeout: 20000 }).catch(() => {});
      await idle(page, ctx);
      const c = await page.locator(".maplibregl-ctrl-attrib").count();
      if (c !== 1) fail(ctx, `${c} attribution controls after switching the theme; want exactly 1`);
      else ok("1 attribution control after switching the theme");
      shots.push(await shot(page, ctx, "theme-switched"));
    }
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
    contexts: for (const size of SIZES) {
      for (const theme of THEMES) {
        const ctx = `${size.name}-${theme}`;
        try {
          await within(runOne(browser, size, theme), CONTEXT_LIMIT_MS, () => `${ctx}, last step: ${lastStep}`);
        } catch (e) {
          fail(ctx, e.message.split("\n")[0]);
          if (e.message.startsWith("timed out")) break contexts;
        }
      }
    }
  } finally {
    await within(browser.close(), 15000, "closing the browser").catch((e) => console.log(`  ${e.message}`));
  }
  fs.writeFileSync(path.join(outDir, `${label}-report.json`), JSON.stringify({ failures, report }, null, 2));
  console.log(`\n${failures.length ? `${failures.length} FAILURE(S)` : "all passed"}; screenshots in ${outDir}`);
  for (const f of failures) console.log(`  ${f}`);
  process.exit(failures.length ? 1 : 0);
})();
