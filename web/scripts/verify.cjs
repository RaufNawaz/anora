// Browser check of the built map against a running Anora server. Not part of the build.
//
//   node web/scripts/verify.cjs <server url> <screenshot folder> [label]
//
// Playwright is not a dependency of web/: point NODE_PATH at a node_modules that has it, e.g.
//   NODE_PATH=tools/goldens/node_modules node web/scripts/verify.cjs http://127.0.0.1:8750/ /tmp/shots [label] [offline]
// Start the server first (it serves web/dist, so run `npm run build` in web/ before):
//   .venv/bin/anora open --project projects/<name> --port 8750 --no-browser
// and give the check the one-time link it printed, within two minutes (web/scripts/token.cjs opens it once for the
// cookie a change needs): VERIFY_LINK='http://127.0.0.1:8750/?once=...' node web/scripts/verify.cjs ...
// The browser uses the real GPU (tools/perf/gpu_args.cjs); VERIFY_SOFTWARE_GL=1 runs it on
// SwiftShader instead. VERIFY_ENGINE=webkit runs WebKit (web/scripts/launch.cjs; default chromium).
// The engine and the renderer are printed first.
// Each screen size and theme must finish within VERIFY_CONTEXT_LIMIT_MS (default 6 minutes) and
// each wait for the map to go idle within 60 s; either limit fails the run, naming the step.
//
// At 1400x900 and 390x844, in the light and the dark theme: loads the page, switches to every
// level and to hexagons, hovers and clicks a unit and reads its card, follows a link in the
// card, closes it with Esc (focus must return to the map), clicks a hexagon and reads its card,
// opens the checks panel and reads every row, reloads from the address hash, and checks that
// there is no horizontal scroll, that controls are at least 44 px tall on the narrow screen,
// and that no console error occurred. With the default settings the page asks no host but
// 127.0.0.1 (decision 11: the basemap is Natural Earth, bundled with Anora, drawn in the --map-*
// tokens, credited "Natural Earth" once); failed requests to OpenFreeMap's host, an opt-in, are
// ignored but whether the basemap loaded is reported. Exits 1 on any failure.
//
// Council 1 (docs/COUNCIL_2026-11-29.md), app shell: the header and level-0 tab show the
// project's own study-area label, else the country name (and how many parts, in words), never
// "level-0", and the country code once; the find box is there at Hexagons and finds a cell by
// its H3 id, and the map keeps its size between levels; Esc in the find box clears it and never
// closes a sheet; Esc closes the sheet that has focus; Back and Forward step through levels; a
// link with a unit but no view opens and fits it; focus after find lands on a loaded title; find
// ignores case and accents and works for the unit already selected; a name with no match is
// announced; the tooltip stays inside the map; a clicked unit is not left under its card;
// clicking empty map clears the selection; checks are listed FAIL, warn, pass and the chip names
// the one needing attention (also against a made-up response, desktop light only); alternative
// names are labelled and split; and, desktop light only, the two sheets do not overlap at 760 px
// and a 320 x 200 window (1280 x 800 at 400 %) scrolls instead of crushing the map.
//
// Map checks (through the test hooks MapView puts on window: __anoraMapIdle, __anoraMapDebug):
// every screenshot waits until the level's geometry is drawn and the map is idle; the attribution
// control exists exactly once (also after a theme switch), and neither it nor the header's facts has a stray space
// (a boundary version left empty, as local files leave it); at the finest level, levels 0 and 1 are
// drawn as context layers above the fine outlines; over the hexagons the parents sit above the
// cells and the cells under the basemap's first place label; a hexagon selected at country zoom
// gets the ring; and the hexagons at country zoom are not a mesh: see hexagonTone().
//
// Council 2 (docs/COUNCIL_2026-11-30.md), map: the phone context is a touch screen (hasTouch,
// isMobile) and its presses are taps; a tap on a crowded place zooms in and selects nothing, and
// the phone's unit and hexagon selections tap until the card opens (at most 5 taps). Each level
// shows only its own units; revisiting a level shows its units from the first frame its tab is
// pressed (every animation frame recorded); the hexagons stay built while away and come back as
// the same deck.gl layer; at the opening view a level's outlines are invisible when its median
// unit is under 8 px and levels 0 and 1 keep theirs; on desktop a theme switch there and back
// never renders a frame without the units (see probeStart in MapView), and the hexagons still
// answer the pointer after a switch; in the dark theme every place and sea name takes the label
// tokens and no land cover is darker than the sea (on load, and after a switch to dark).
//
// Council 2, app shell: the Loading pill is tied to "the pressed level is drawn" (the stage's
// data-waiting attribute, which idle() also waits for; the pill itself only after 150 ms) and
// never shows for the idle-time prefetch; after the prefetch, every level and the hexagons
// switch without a geometry or grid request, and none was asked for twice; on a phone the
// header's meta line is hidden and the same facts open the checks panel as "About this frame"
// (hidden on the desktop); the "/" hint shows only with a fine pointer; controls take
// --border-control; the attribution box takes the theme's surface and border, its "i" is
// inverted in the dark theme only, and MapLibre's focus glow is gone; nothing a person reads
// says "cell"; level names take "a" or "an" as said; on a phone the card's sheet grows by its
// button and by a touch drag on its handle between three heights, and the selection is centred
// in the map left uncovered when it grows; sheets fade in, except under reduced motion; a phone
// held sideways (844 x 390, touch) keeps the tabs and the find box on one row with no page
// scroll. Desktop light only: below 1024 px one sheet at a time and from 1024 px both side by
// side; check text shown exactly as the server wrote it (made-up rows with "n.a. ( 2304)", a bare
// 12345 and the server's own separators), "IDs and geometry", the checks announcement worded
// with one sentence break; and a network failure reads "the Anora server did not answer" with no
// request path.
//
// Decision 12 (Rauf, 26 December 2026), layout: on the desktop the header is one 44 px line (the
// rail's head with the mark over the rail, the levels, find, the data, the chip, copy link, figure
// and the palette; no theme button: the theme is switched from the palette, and About this frame
// heads the checks panel at every size); Data snaps to 420 or 720 px by its edge (pressed, an
// arrow key, a drag) and Code opens at 60% of the window with no edge; on the phone the bar is
// the reader's (result, log, map, Review, Settings), a link to Data, Explore, Plan or Code says
// it opens on a larger screen with Copy link and keeps its address, and Review opens the log's
// review sheet.
const launch = require("./launch.cjs");
const token = require("./token.cjs");
// From web/node_modules (this script sits in web/scripts): the hexagon under a tapped point.
const h3 = require("h3-js");
const fs = require("fs");
const path = require("path");

/** The rail's section panel (#section-panel, a .dock) stays in the page, hidden, once opened, and keeps its sheet; the
 * sheets checked here are those over the map, so selectors of a .dock or a sheet's parts leave it out.
 * A project with no dataset opens on the Data section (docs/SPEC_NAVIGATION.md). These checks are of the map, its card
 * and the small sheets as a page opens without a section, so a section opened on load is closed, as a reader would:
 * after the page has the datasets, wait briefly for it, and press its close button. */
async function closeOpenedSection(p, loading) {
  const datasets = p.waitForResponse((r) => new URL(r.url()).pathname === "/api/datasets", { timeout: 60000 }).catch(() => null);
  await loading;
  if (!(await datasets)) return;
  const opened = await p.waitForFunction(() => document.querySelector("#section-panel")?.hidden === false, null, { timeout: 2000 }).then(() => true, () => false);
  if (opened) await p.locator('#section-panel .section-host:not([hidden]) .sheet-head button[aria-label^="Close"]').click();
}

/** Switch the theme as a reader does now the header has no button for it (decision 12): the palette's command. */
async function flipTheme(p) {
  const other = (await p.evaluate(() => document.documentElement.dataset.theme)) === "dark" ? "light" : "dark";
  await p.keyboard.press("Control+k");
  await p.locator(".palette-search input").fill(`Use the ${other} theme`);
  await p.locator(".palette-item", { hasText: `Use the ${other} theme` }).first().waitFor({ timeout: 5000 });
  await p.keyboard.press("Enter");
}

/** Put settings back for the next run: the settings file keeps them for every page (SPEC_SETTINGS Call 6), and this
 * browser's copy is cleared. */
async function resetSettings(p, patch) {
  await p.evaluate(async (body) => {
    await fetch("api/settings", { method: "PUT", headers: { "X-Anora": "1", "Content-Type": "application/json" }, body: JSON.stringify(body) });
    try { localStorage.clear(); } catch { /* */ }
  }, patch);
}

const [url, outDir, label = "run", mode = ""] = process.argv.slice(2);
// "offline": every request to OpenFreeMap's host is refused, as on a machine with no network (the
// bundled basemap must still load).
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
  // The stage stops waiting (and the "Loading" pill, shown after 150 ms of waiting, goes) when the
  // map reports the pressed level drawn ...
  const loaded = await page.waitForFunction(() => !document.querySelector(".pill-loading") && !document.querySelector(".stage[data-waiting]"),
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
  const sheet = (await page.locator(".dock:not(.section-panel)").count()) ? await page.locator(".dock:not(.section-panel)").first().boundingBox() : null;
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
      if (t && !seen.has(t[0]) && await want(t[0], t[1])) {
        seen.add(t[0]);
        hits.push({ x, y, title: t[0], sub: t[1] });
        if (hits.length >= limit) return hits;
      }
    }
  }
  return hits;
}

/** When nothing changes the map stops drawing (council 2, fault 1): after the map is idle,
 * MapLibre renders at most 2 frames in 2 s (deck.gl draws only inside MapLibre's frames). */
async function stillness(page, ctx, where) {
  await idle(page, ctx);
  await page.waitForTimeout(500);
  const a = await page.evaluate(() => window.__anoraMapDebug.renderCount());
  await page.waitForTimeout(2000);
  const b = await page.evaluate(() => window.__anoraMapDebug.renderCount());
  if (b - a > 2) fail(ctx, `${where}: the map drew ${b - a} frames in 2 s with nothing changing`);
  else ok(`${where}: the map is still when idle (${b - a} frames in 2 s)`);
}

/** Tap at a page point until a card opens (at most `attempts` taps): on a phone a tap on a crowded
 * place zooms in about it instead of selecting. The selection must be what is under the point. */
async function tapUntil(page, ctx, x, y, what, kind, res, attempts = 5) {
  const box = await page.locator(".maplibregl-canvas").boundingBox();
  const at = [x - box.x, y - box.y];
  for (let k = 1; k <= attempts; k++) {
    // What is under the finger before the tap: the place (for the hexagon's id) and the unit.
    const before = await page.evaluate((q) => {
      const d = window.__anoraMapDebug;
      return { zoom: d.state().zoom, lngLat: d.toLngLat([q])[0], unit: d.unitAt(q) };
    }, at);
    await page.touchscreen.tap(x, y);
    // Not a fixed wait: on software WebGL one tap at the hexagons can take seconds. The map
    // settles (a zoom done, a selection drawn), then the tap is judged.
    let after = null;
    for (let w = 0; w < 3 && !after; w++) {
      await page.waitForTimeout(300);
      await idle(page, ctx);
      const r = await page.evaluate(() => ({
        card: !!document.querySelector(".dock-right .card"),
        zoom: window.__anoraMapDebug.state().zoom,
      }));
      if (r.card || r.zoom > before.zoom + 1.5) after = r;
    }
    if (!after) {
      fail(ctx, `${what}: tap ${k} neither selected anything nor zoomed in (zoom ${before.zoom.toFixed(2)})`);
      return false;
    }
    if (!after.card) continue;
    // The selection is what is under the tapped point.
    await page.waitForFunction(() => {
      const t = document.querySelector(".dock-right .card h2")?.textContent;
      return t && t !== "Loading";
    }, null, { timeout: 15000 }).catch(() => {});
    const got = await page.evaluate(() => {
      const h = new URLSearchParams(location.hash.slice(1));
      return { unit: h.get("unit"), cell: h.get("cell"), title: document.querySelector(".dock-right .card h2")?.textContent };
    });
    if (kind === "cell") {
      const want = h3.latLngToCell(before.lngLat[1], before.lngLat[0], res);
      if (got.cell !== want) fail(ctx, `${what}: tap ${k} selected hexagon ${got.cell}; the hexagon under the tapped point is ${want}`);
      else ok(`${what} selected by tap ${k}${k > 1 ? ` (the ${k - 1} before zoomed in)` : ""}: ${got.cell}, the hexagon under the tapped point`);
    } else {
      // (A unit selected by the box rule, with nothing under the centre itself, is not compared.)
      if (before.unit && got.unit !== before.unit) fail(ctx, `${what}: tap ${k} selected unit ${got.unit}; the unit under the tapped point is ${before.unit}`);
      else ok(`${what} selected by tap ${k}${k > 1 ? ` (the ${k - 1} before zoomed in)` : ""}: ${got.unit}${before.unit ? ", the unit under the tapped point" : ""}`);
    }
    return true;
  }
  fail(ctx, `${what}: ${attempts} taps did not select it`);
  return false;
}

/** The dark basemap's labels take the label tokens, and no land cover is darker than the sea
 * (council 2, items 3 and 5). Colours are parsed by the page's own canvas. */
/** Council 3: the basemap draws no border of its own in either theme (the frame draws its outline,
 * and which lines are countries' borders is the basemap's position, not the app's). */
async function noBasemapBorders(page, ctx, when) {
  const all = await page.evaluate(() => window.__anoraMapDebug.state().layers.filter((l) => l.sourceLayer === "boundary"));
  const shown = all.filter((l) => l.visible).map((l) => l.id);
  if (!all.length) fail(ctx, `${when}: the basemap style has no border layers to check; the test hook may have changed`);
  else if (shown.length) fail(ctx, `${when}: the basemap draws its own borders: ${shown.join(", ")}`);
  else ok(`${when}: none of the basemap's ${all.length} border layers is visible`);
}

/** Decision 11: the bundled basemap's water, land, ice and lakes take the theme's --map-* tokens. */
async function bundledTokens(page, ctx, when) {
  const r = await page.evaluate(() => {
    const css = (n) => getComputedStyle(document.documentElement).getPropertyValue(n).trim();
    const want = { "anora-ne-water": css("--map-water"), "anora-ne-land": css("--map-plain"), "anora-ne-ice": css("--map-ice"), "anora-ne-lakes": css("--map-water") };
    const got = window.__anoraMapDebug.state().bundledPaint ?? {};
    return { got, bad: Object.keys(want).filter((id) => got[id] !== want[id]) };
  });
  if (r.bad.length) fail(ctx, `${when}: the bundled basemap's colours are not the tokens: ${JSON.stringify(r.got)}`);
  else ok(`${when}: the bundled basemap in the --map-* tokens (${Object.values(r.got).join(", ")})`);
}

async function darkBasemap(page, ctx, when) {
  const r = await page.evaluate(() => {
    const css = (n) => getComputedStyle(document.documentElement).getPropertyValue(n).trim();
    const g = new OffscreenCanvas(1, 1).getContext("2d");
    const lum = (c) => {
      g.clearRect(0, 0, 1, 1);
      g.fillStyle = "#000";
      g.fillStyle = c;
      g.fillRect(0, 0, 1, 1);
      const [r, gg, b] = g.getImageData(0, 0, 1, 1).data;
      const f = (v) => { v /= 255; return v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4; };
      return 0.2126 * f(r) + 0.7152 * f(gg) + 0.0722 * f(b);
    };
    const colours = (v) => (typeof v === "string" ? [v] : Array.isArray(v) ? v.flatMap(colours) : [])
      .filter((s) => /^(#|rgb|hsl)/.test(s));
    const st = window.__anoraMapDebug.state();
    const label = css("--map-label"), halo = css("--map-label-halo"), water = css("--map-water");
    const labels = st.basemapPaint.filter((l) => l.type === "symbol" && l.visible);
    const fills = st.basemapPaint.filter((l) => l.type === "fill");
    return {
      theme: st.basemap?.theme,
      labels: labels.map((l) => ({ id: l.id, color: l.color, halo: l.halo, transform: l.transform })),
      badLabels: labels.filter((l) => l.color !== label || l.halo !== halo
        || (/city|town|village/.test(l.id) && l.sourceLayer === "place" && l.transform !== "none")).map((l) => l.id),
      sea: labels.some((l) => l.sourceLayer === "water_name"),
      fills: fills.map((l) => ({ id: l.id, min: Math.min(...colours(l.color).map(lum)) })),
      waterLum: lum(water),
    };
  });
  const darkFills = r.fills.filter((f) => !(f.min >= r.waterLum));
  if (r.theme !== "dark") fail(ctx, `${when}: the basemap is ${r.theme}, want dark`);
  else if (r.badLabels.length || !r.labels.length || !r.sea) fail(ctx, `${when}: dark labels not in the label tokens: ${JSON.stringify(r.badLabels)}; sea names ${r.sea}`);
  else ok(`${when}: ${r.labels.length} dark label layers in the label colour (sea names included)`);
  if (darkFills.length || !r.fills.length) fail(ctx, `${when}: land cover darker than the sea (luminance ${r.waterLum.toFixed(4)}): ${JSON.stringify(darkFills)}`);
  else ok(`${when}: no land cover darker than the sea (${r.fills.map((f) => `${f.id} ${f.min.toFixed(4)}`).join(", ")})`);
}

async function noSideScroll(page, ctx) {
  const m = await page.evaluate(() => ({
    sw: document.documentElement.scrollWidth, cw: document.documentElement.clientWidth,
    bsw: document.body.scrollWidth, bcw: document.body.clientWidth,
  }));
  if (m.sw > m.cw || m.bsw > m.bcw) fail(ctx, `horizontal scroll: ${JSON.stringify(m)}`);
  else ok(`no horizontal scroll (${m.sw} <= ${m.cw})`);
}

/** The page rectangle of the first element matching `sel`, or null. */
async function rect(page, sel) {
  return page.evaluate((s) => {
    const r = document.querySelector(s)?.getBoundingClientRect();
    return r ? { x: r.x, y: r.y, w: r.width, h: r.height, right: r.right, bottom: r.bottom } : null;
  }, sel);
}

/** Text of the polite live region. */
async function said(page) {
  return page.evaluate(() => document.querySelector('[role="status"][aria-live="polite"]')?.textContent ?? "");
}

/** Nothing a person reads says "cell": the page's text, the live region, and placeholders, labels
 * and titles (council 2, items 8 and 18). */
async function noCellWord(page, ctx, where) {
  const t = await page.evaluate(() => {
    const attrs = [...document.querySelectorAll("[placeholder], [aria-label], [title]")]
      .flatMap((e) => [e.getAttribute("placeholder"), e.getAttribute("aria-label"), e.getAttribute("title")]).filter(Boolean);
    return [document.body.innerText, document.querySelector('[role="status"]')?.textContent ?? "", ...attrs].join("\n");
  });
  const m = t.match(/.{0,40}\bcells?\b.{0,40}/i);
  if (m) fail(ctx, `${where}: "cell" in visible text: ${JSON.stringify(m[0])}`);
  else ok(`${where}: no "cell" in visible text`);
}

/** A touch drag (real touch events, through the DevTools protocol) from (x, y0) to (x, y1). The protocol is Chromium's
 * and Playwright moves no finger elsewhere (its touchscreen only taps), so on WebKit the drag is the mouse's: the same
 * pointer handlers (Panels.tsx's useSheetDrag), pointerType "mouse", not a finger. */
async function touchDrag(page, x, y0, y1) {
  if (launch.ENGINE !== "chromium") {
    await page.mouse.move(x, y0);
    await page.mouse.down();
    for (let k = 1; k <= 10; k++) await page.mouse.move(x, y0 + ((y1 - y0) * k) / 10);
    await page.waitForTimeout(150);
    await page.mouse.up();
    return;
  }
  const cdp = await page.context().newCDPSession(page);
  try {
    await cdp.send("Input.dispatchTouchEvent", { type: "touchStart", touchPoints: [{ x, y: y0 }] });
    for (let k = 1; k <= 10; k++) {
      await cdp.send("Input.dispatchTouchEvent", { type: "touchMove", touchPoints: [{ x, y: y0 + ((y1 - y0) * k) / 10 }] });
      await page.waitForTimeout(16);
    }
    // The finger rests before it lifts. Lifted mid-motion, Chromium (seen on Windows) starts a
    // fling, and the next tap anywhere on the page only stops it: no click (15 of 22 taps after such
    // a drag, on the Windows laptop; 0 of 12 after a rest). The sheet rests by position, not speed.
    await page.waitForTimeout(150);
    await cdp.send("Input.dispatchTouchEvent", { type: "touchMove", touchPoints: [{ x, y: y1 }] });
    await page.waitForTimeout(150);
    await cdp.send("Input.dispatchTouchEvent", { type: "touchEnd", touchPoints: [] });
  } finally {
    await cdp.detach();
  }
}

/** The bottom sheet's height class (dock-peek, dock-half, dock-full) and its geometry. */
async function sheetState(page) {
  return page.evaluate(() => {
    const dock = document.querySelector(".dock:not(.section-panel)");
    const sheet = dock?.querySelector(".sheet")?.getBoundingClientRect();
    const st = document.querySelector(".stage").getBoundingClientRect();
    const snap = dock ? ([...dock.classList].find((c) => /^dock-(peek|half|full)$/.test(c)) ?? "").slice(5) : null;
    return { snap, top: sheet?.top ?? null, height: sheet?.height ?? null, stageTop: st.top, stageH: st.height, stageBottom: st.bottom };
  });
}

/** A colour as the page computes it, for comparing with an element's computed colour. */
async function tokenColour(page, name) {
  return page.evaluate((n) => {
    const d = document.createElement("div");
    d.style.color = `var(${n})`;
    document.body.appendChild(d);
    const c = getComputedStyle(d).color;
    d.remove();
    return c;
  }, name);
}

/** The tooltip at this page point must lie inside the stage and keep a readable width. */
async function tooltipInside(page, ctx, x, y) {
  await page.mouse.move(x, y);
  await page.waitForTimeout(120);
  const t = await rect(page, ".tooltip");
  const st = await rect(page, ".stage");
  if (!t) return false;
  const inside = t.x >= st.x - 0.5 && t.y >= st.y - 0.5 && t.right <= st.right + 0.5 && t.bottom <= st.bottom + 0.5;
  if (!inside || t.w < 60) fail(ctx, `tooltip at (${Math.round(x)}, ${Math.round(y)}) not inside the map or squeezed: ${JSON.stringify({ t, st })}`);
  else ok(`tooltip at (${Math.round(x)}, ${Math.round(y)}) inside the map (${Math.round(t.w)} px wide)`);
  return true;
}

/** The wording the header and the level-0 tab must use (the owner's rule, council 1). */
function expectedArea(project) {
  const label = (project.study_area?.label ?? "").trim();
  const n = project.level0_rows ?? project.levels.find((l) => l.level === 0)?.n_units ?? 1;
  return { name: label || project.country_name || project.country, parts: !label && n > 1 ? `${n.toLocaleString("en-US")} parts` : null };
}

async function shot(page, ctx, name) {
  const file = path.join(outDir, `${label}-${ctx}-${name}.png`);
  await page.screenshot({ path: file });
  return file;
}

async function runOne(browser, size, theme) {
  const ctx = `${size.name}-${theme}`;
  console.log(`\n${ctx}`);
  const phone = size.name === "phone";
  const context = await browser.newContext({
    viewport: { width: size.width, height: size.height }, colorScheme: theme, deviceScaleFactor: 1,
    // The dark runs also emulate prefers-reduced-motion: reduce.
    reducedMotion: theme === "dark" ? "reduce" : "no-preference",
    // The phone is a touch screen: its interactions below are taps (council 2, item 24).
    ...(phone ? { hasTouch: true, isMobile: true } : {}),
  });
  if (OFFLINE) await context.route((u) => u.hostname === BASEMAP_HOST, (route) => route.abort("internetdisconnected"));
  // The hexagons on, as Settings' "Hexagons: Always on" keeps them (PLAN_1_0 0.3): on software WebGL, as in CI, they
  // start off; this check walks them. Merged into the stored settings before each page's scripts, so it outlives a clear.
  await context.addInitScript(() => {
    try {
      const o = JSON.parse(localStorage.getItem("anora.settings") || "{}");
      if (o.hexagons !== "on") localStorage.setItem("anora.settings", JSON.stringify({ v: 1, ...o, hexagons: "on" }));
    } catch { /* storage refused: the hexagons stay as the renderer decides */ }
  });
  // When the Loading pill appears, and when the stage first stops waiting (the first level drawn).
  await context.addInitScript(() => {
    window.__pillLog = [];
    window.__firstDrawnAt = null;
    let pill = false;
    new MutationObserver(() => {
      const now = !!document.querySelector(".pill-loading");
      if (now && !pill) window.__pillLog.push(performance.now());
      pill = now;
      const st = document.querySelector(".stage");
      if (st && !st.hasAttribute("data-waiting") && window.__firstDrawnAt === null) window.__firstDrawnAt = performance.now();
    }).observe(document, { subtree: true, childList: true, attributes: true, attributeFilter: ["data-waiting", "class"] });
  });
  const page = await context.newPage();
  // Requests for geometry and the grid, and which have finished.
  const dataRequests = [];
  const dataDone = new Set();
  const isData = (u) => /\/api\/(levels\/\d+\/geometry|grid)(\?|$)/.test(new URL(u).pathname);
  page.on("request", (r) => { if (isData(r.url())) dataRequests.push(new URL(r.url()).pathname); });
  page.on("requestfinished", (r) => { if (isData(r.url())) dataDone.add(new URL(r.url()).pathname); });
  const errors = [];
  const basemapFailures = [];
  // Every request to a host but 127.0.0.1 (data: and blob: addresses are the page's own).
  const elsewhere = [];
  page.on("request", (r) => {
    const u = new URL(r.url());
    if (/^(https?|wss?):$/.test(u.protocol) && u.hostname !== "127.0.0.1") elsewhere.push(r.url());
  });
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

  /** A press on a control: a tap on the phone, a click elsewhere. */
  const act = (locator) => (phone ? locator.tap() : locator.click());

  const shots = [];
  // Each pass opens on no column: the column drawn is the project's (build/view.json, SPEC_SETTINGS Call 7), and a pass
  // before may have drawn one (a result draws its outcome).
  await fetch(new URL("api/view", url), { method: "PUT", headers: { ...(await token(url)), "Content-Type": "application/json" }, body: JSON.stringify({ layer: null }) });
  await closeOpenedSection(page, page.goto(url, { waitUntil: "domcontentloaded" }));
  await page.waitForSelector(".level-btn", { timeout: 30000 });
  await page.waitForSelector(".maplibregl-canvas");
  await idle(page, ctx);
  await page.waitForFunction(() => ["loaded", "unavailable", "fallback"].includes(document.documentElement.dataset.basemap ?? ""),
    null, { timeout: 20000 }).catch(() => {});
  const basemap = await page.evaluate(() => document.documentElement.dataset.basemap);
  const attribution = await page.locator(".maplibregl-ctrl-attrib").textContent().catch(() => null);
  ok(`basemap: ${basemap}; attribution: ${attribution ? JSON.stringify(attribution.trim()) : "none"}`);
  // A project with no boundary version (local files) leaves no stray space in the credit or the header's facts.
  const facts = await page.evaluate(() => [...document.querySelectorAll(".rail-head .meta span")].map((s) => s.textContent));
  const stray = [(attribution ?? "").trim(), ...facts].filter((t) => / ,| {2}| $/.test(t));
  if (stray.length) fail(ctx, `a stray space in the credit or the facts: ${JSON.stringify(stray)}`);
  const kind = await page.evaluate(() => window.__anoraMapDebug?.state().basemap?.kind ?? null);
  if (kind !== "bundled") fail(ctx, `the default basemap is ${kind}, want the bundled one`);
  const REQUIRED = kind === "style" ? "OpenFreeMap © OpenMapTiles Data from OpenStreetMap" : "Natural Earth";
  if (basemap === "loaded" && (attribution ?? "").split(REQUIRED).length - 1 !== 1) {
    fail(ctx, `the basemap attribution should read "${REQUIRED}" once; got ${JSON.stringify(attribution)}`);
  }
  const attribControls = await page.locator(".maplibregl-ctrl-attrib").count();
  if (basemap === "loaded" && attribControls !== 1) fail(ctx, `${attribControls} attribution controls; want exactly 1`);
  else ok(`${attribControls} attribution control(s)`);
  const first = await mapState(page);
  if (!first) fail(ctx, "the map's test hook is missing");
  else if (first.hiddenBasemapLayers.length) ok(`basemap layers hidden: ${first.hiddenBasemapLayers.join(", ")}`);
  if (theme === "dark" && basemap === "loaded" && kind === "style") await darkBasemap(page, ctx, "on load");
  if (basemap === "loaded" && kind === "style") await noBasemapBorders(page, ctx, "on load");
  if (basemap === "loaded" && kind === "bundled") await bundledTokens(page, ctx, "on load");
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
  // No basemap pill (decision 11): the plain map says "Basemap: none" in the footer, the attribution strip.
  if (basemap === "unavailable" && !(attribution ?? "").includes("Basemap: none")) {
    fail(ctx, "the basemap is unavailable but the footer does not say \"Basemap: none\"");
  }
  if (await page.locator(".pill", { hasText: /basemap|openfreemap/i }).count()) fail(ctx, "a basemap pill is shown");
  const effectiveDark = await page.evaluate(() => getComputedStyle(document.body).backgroundColor);
  ok(`body background ${effectiveDark}`);

  const header = (await page.locator(".top").innerText()).replace(/\s+/g, " ");
  ok(`header: ${header}`);
  // On a phone the meta line is hidden (its facts are in the checks panel: see below).
  const metaShown = await page.locator(".top .meta").isVisible();
  if (phone) {
    if (metaShown) fail(ctx, "the header's meta line is shown on a phone");
    else ok("phone: the header's meta line is hidden");
  } else if (!/H3 resolution \d+/.test(header)) fail(ctx, "header lacks the hexagon resolution");
  // The study area's name: the project's own label, else the country name; never "level-0".
  const project = await page.evaluate(async () => (await fetch("/api/project")).json());
  const want = expectedArea(project);
  const title = (await page.locator(".top h1").innerText()).trim();
  const tab0 = (await page.locator(".level-btn").first().innerText()).replace(/\s+/g, " ").trim();
  const codes = header.split(project.country).length - 1;
  if (title !== want.name) fail(ctx, `header title "${title}", want "${want.name}"`);
  else if (tab0 !== [want.name, want.parts].filter(Boolean).join(" ")) fail(ctx, `level-0 tab "${tab0}", want "${want.name}${want.parts ? ` ${want.parts}` : ""}"`);
  else if (/level-0/i.test(header) || /level-0/i.test(tab0)) fail(ctx, `"level-0" shown: ${header} / ${tab0}`);
  else if (phone ? codes > 1 : codes !== 1) fail(ctx, `country code ${project.country} shown ${codes} times in the header`);
  else ok(`header title and level-0 tab read "${title}" / "${tab0}"; country code ${codes} time(s)`);
  // Decision 12: one 44 px line, every part inside it and the window, the mark over the rail, no theme button.
  if (!phone) {
    const line = await page.evaluate(() => {
      const top = document.querySelector(".top").getBoundingClientRect();
      const r = (s) => document.querySelector(s)?.getBoundingClientRect();
      const out = [".rail-head", ".levels", ".find", ".data-pick", ".chip", ".map-tools", ".palette-open"]
        .filter((s) => !r(s) || r(s).top < top.top - 0.5 || r(s).bottom > top.bottom + 0.5 || r(s).right > innerWidth + 0.5);
      const mark = r(".rail-head-mark"), rail = r(".rail");
      return { h: Math.round(top.height), out, mark: !!mark && Math.round(mark.width) === Math.round(rail.width), theme: !!document.querySelector(".top .icon-btn") };
    });
    if (line.h !== 44 || line.out.length || !line.mark || line.theme) fail(ctx, `the header is not one 44 px line with the mark over the rail and no theme button: ${JSON.stringify(line)}`);
    else ok("the header is one 44 px line: the rail's head, levels, find, data, chip, copy link, figure, palette");
    // The same line at 1024 and 760 px (SPEC_NAVIGATION section 8): still one 44 px line inside the window, and no word
    // of a control cut: the find box's placeholder whole or (below 1280 px) the box its magnifier, the data picker's
    // choice whole, the chip's verdict whole; the levels may scroll inside themselves.
    for (const width of [1024, 760]) {
      await page.setViewportSize({ width, height: size.height });
      await page.waitForTimeout(300);
      const fit = await page.evaluate(() => {
        const top = document.querySelector(".top").getBoundingClientRect();
        const r = (s) => document.querySelector(s)?.getBoundingClientRect();
        const out = [".rail-head", ".levels", ".find", ".data-pick", ".chip", ".map-tools", ".palette-open"]
          .filter((s) => !r(s) || r(s).top < top.top - 0.5 || r(s).bottom > top.bottom + 0.5 || r(s).right > innerWidth + 0.5);
        const cut = [];
        const input = document.querySelector(".find input");
        const findW = Math.round(r(".find").width);
        if (findW > 60 || getComputedStyle(input, "::placeholder").color !== "rgba(0, 0, 0, 0)") {
          const v = input.value;
          input.value = input.placeholder;
          if (input.scrollWidth > input.clientWidth + 1) cut.push(`find "${input.placeholder}"`);
          input.value = v;
        }
        const sel = document.querySelector(".data-pick select");
        if (sel) {
          const cs = getComputedStyle(sel);
          const span = document.createElement("span");
          span.style.cssText = `position:absolute;white-space:pre;font:${cs.fontWeight} ${cs.fontSize} ${cs.fontFamily}`;
          span.textContent = sel.options[sel.selectedIndex]?.text ?? "";
          document.body.append(span);
          const need = span.getBoundingClientRect().width;
          span.remove();
          if (need > sel.clientWidth - parseFloat(cs.paddingLeft) - parseFloat(cs.paddingRight) + 1) cut.push(`data picker "${span.textContent}"`);
        }
        const words = document.querySelector(".chip .chip-verdict") ?? document.querySelector(".chip > span:last-child");
        if (words && words.scrollWidth > words.clientWidth + 1) cut.push(`chip "${words.textContent}"`);
        return { h: Math.round(top.height), page: document.scrollingElement.scrollWidth, out, cut, findW };
      });
      if (fit.h !== 44 || fit.page > width || fit.out.length || fit.cut.length) fail(ctx, `the header at ${width} px: ${JSON.stringify(fit)}`);
      else ok(`the header at ${width} px: one 44 px line, no control's words cut (find box ${fit.findW} px)`);
    }
    await page.setViewportSize({ width: size.width, height: size.height });
    await page.waitForTimeout(300);
  }

  // Council 2, item 7: once the first level is drawn, the other levels' geometry and the grid are
  // fetched in idle time, one at a time, and the Loading pill never shows for them.
  const wantData = [...project.levels.map((l) => `/api/levels/${l.level}/geometry`), "/api/grid"];
  const prefetched = await (async () => {
    for (let t = 0; t < 600; t++) {
      if (wantData.every((u) => dataDone.has(u))) return true;
      await page.waitForTimeout(100);
    }
    return false;
  })();
  const pills = await page.evaluate(() => ({ log: window.__pillLog, first: window.__firstDrawnAt }));
  const late = pills.log.filter((t) => pills.first !== null && t > pills.first);
  if (!prefetched) fail(ctx, `prefetch incomplete after 60 s: requested ${JSON.stringify(dataRequests)}, finished ${JSON.stringify([...dataDone])}`);
  else if (pills.first === null || late.length) fail(ctx, `the Loading pill showed during the prefetch: ${JSON.stringify(pills)}`);
  else ok(`prefetched ${wantData.length} requests after the first draw with no Loading pill (pill shown ${pills.log.length} time(s) before the first draw)`);
  const requestsBeforeLevels = dataRequests.length;

  // Council 2, item 24: the "/" hint only with a fine pointer; item 15: controls take the control
  // edge; item 11: the attribution box in the theme's colours, MapLibre's focus glow gone.
  {
    const hint = await page.evaluate(() => getComputedStyle(document.querySelector(".find-key")).display);
    if (phone ? hint !== "none" : hint === "none") fail(ctx, `the "/" hint is ${hint} on the ${size.name}`);
    else ok(`the "/" hint: ${hint} on the ${size.name}`);
    const want = await tokenColour(page, "--border-control");
    const edges = await page.evaluate(() => [".find input", ".chip", ".map-tool"].map((sel) => [sel, getComputedStyle(document.querySelector(sel)).borderTopColor]));
    const off = edges.filter(([, c]) => c !== want);
    if (off.length) fail(ctx, `controls without the control edge ${want}: ${JSON.stringify(off)}`);
    else ok(`controls take the control edge (${want}): ${edges.map(([s]) => s).join(", ")}`);
    // The modern design (1 December 2026): the level tabs are a segmented control; their edge is
    // the track's own border, at least 1 px, at 3:1 or more against the track's (opaque) fill.
    {
      const edge = await page.evaluate(() => {
        const c = getComputedStyle(document.querySelector(".levels"));
        const g = new OffscreenCanvas(1, 1).getContext("2d");
        const rgba = (s) => { g.clearRect(0, 0, 1, 1); g.fillStyle = "#000"; g.fillStyle = s; g.fillRect(0, 0, 1, 1); return [...g.getImageData(0, 0, 1, 1).data]; };
        const lum = ([r, gg, b]) => { const f = (v) => { v /= 255; return v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4; }; return 0.2126 * f(r) + 0.7152 * f(gg) + 0.0722 * f(b); };
        const alpha = (s) => { const m = s.match(/rgba?\(([^)]+)\)/); const p = m ? m[1].split(/[ ,/]+/).filter(Boolean) : []; return p.length === 4 ? parseFloat(p[3]) : 1; };
        const b = rgba(c.borderTopColor), f = rgba(c.backgroundColor);
        const [hi, lo] = [lum(b), lum(f)].sort((x, y) => y - x);
        return { w: parseFloat(c.borderTopWidth), style: c.borderTopStyle, c: c.borderTopColor, bg: c.backgroundColor, opaque: alpha(c.backgroundColor) === 1 && alpha(c.borderTopColor) === 1, ratio: (hi + 0.05) / (lo + 0.05) };
      });
      if (!(edge.w >= 1) || edge.style === "none" || !edge.opaque || !(edge.ratio >= 3)) fail(ctx, `the level tabs' edge (the switcher's border) is ${edge.w}px ${edge.style} ${edge.c} on ${edge.bg}, ${edge.ratio.toFixed(2)}:1; want at least 1px, opaque, 3:1`);
      else ok(`the level tabs' edge: the switcher's ${edge.w}px border ${edge.c} on its fill ${edge.bg}, ${edge.ratio.toFixed(2)}:1`);
    }
    if (basemap === "loaded") {
      const surface = await tokenColour(page, "--surface");
      const border = await tokenColour(page, "--border");
      await page.locator(".maplibregl-ctrl-zoom-in").focus();
      const a = await page.evaluate(() => {
        const box = document.querySelector(".maplibregl-ctrl-attrib");
        const btn = document.querySelector(".maplibregl-ctrl-attrib-button");
        const zoom = document.querySelector(".maplibregl-ctrl-zoom-in");
        const cs = getComputedStyle(box);
        return {
          bg: cs.backgroundColor, border: cs.borderTopColor, borderW: cs.borderTopWidth,
          filter: btn ? getComputedStyle(btn).filter : null, btnBg: btn ? getComputedStyle(btn).backgroundColor : null,
          zoomShadow: getComputedStyle(zoom).boxShadow, zoomFocused: document.activeElement === zoom,
        };
      });
      await page.locator(".maplibregl-ctrl-zoom-in").blur();
      const dark = theme === "dark";
      const bad = [];
      if (a.bg !== surface) bad.push(`background ${a.bg}, want ${surface}`);
      if (a.border !== border || a.borderW !== "1px") bad.push(`border ${a.borderW} ${a.border}, want 1px ${border}`);
      if (a.filter !== null && (dark ? a.filter !== "invert(1)" : a.filter !== "none")) bad.push(`"i" filter ${a.filter}`);
      if (a.btnBg !== null && a.btnBg !== "rgba(0, 0, 0, 0)") bad.push(`"i" background ${a.btnBg}`);
      if (!a.zoomFocused || a.zoomShadow !== "none") bad.push(`focused zoom button shadow ${a.zoomShadow}`);
      if (bad.length) fail(ctx, `attribution and controls: ${bad.join("; ")}`);
      else ok(`attribution box ${a.bg} with a 1px ${a.border} edge; "i" filter ${a.filter}; no focus glow on the zoom buttons`);
    }
  }

  // Every level, then hexagons.
  const buttons = page.locator(".level-btn");
  const n = await buttons.count();
  const levelNames = [];
  const stageHeights = [];
  let level0 = null;
  for (let i = 0; i < n; i++) {
    const b = buttons.nth(i);
    const name = (await b.innerText()).replace(/\s+/g, " ").trim();
    levelNames.push(name);
    await act(b);
    await idle(page, ctx);
    if ((await b.getAttribute("aria-pressed")) !== "true") fail(ctx, `level ${name} not pressed after click`);
    const hash = await page.evaluate(() => location.hash);
    shots.push(await shot(page, ctx, `level-${i}`));
    ok(`level "${name}" shown; hash ${hash}`);
    {
      const ph = await page.locator("#find-input").getAttribute("placeholder");
      if (/\b[Aa] [aeiouAEIOU]/.test(ph ?? "")) fail(ctx, `find placeholder "${ph}": "a" before a vowel`);
    }
    await noSideScroll(page, ctx);
    stageHeights.push(Math.round((await rect(page, ".stage")).h));
    const st = await mapState(page);
    const order = visibleOrder(st);
    const at = (id) => order.indexOf(id);
    // Only this level's units are shown (council 2: each level has its own layers).
    {
      const v = await page.evaluate(() => window.__anoraMapDebug.visibleLevel());
      const want = i === n - 1 ? null : project.levels[i].level;
      const right = want === null ? v.cells && v.units.length === 0 : !v.cells && v.units.length === 1 && v.units[0] === want;
      if (!right) fail(ctx, `level "${name}": the map shows ${JSON.stringify(v)}`);
    }
    if (i === 0) {
      // Level 0 is one outline and a fill: keep its pixels as the reference for the hexagons.
      const lngLats = await insideLngLats(page);
      level0 = { png: await page.screenshot(), lngLats, points: await pagePoints(page, lngLats) };
    }
    if (st.unitFeatures === 0 && i < n - 1) fail(ctx, `level "${name}" drew no units`);
    if (i >= 2 && i < n - 1) {
      // A level finer than 1: levels 0 and 1 are drawn above it as context. (Each level has its
      // own outline layer, anora-line-<level>, since council 2; only the shown one is visible.)
      const line = order.find((x) => /^anora-line-\d+$/.test(x)) ?? "anora-line-?";
      const ctxOk = at("anora-context-1") > at(line) && at("anora-context-0") > at("anora-context-1")
        && at(line) >= 0 && st.contextLevels.some((c) => c.level === 0 && c.features > 0)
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
      // The find box stays at Hexagons, saying what it accepts.
      const ph = await page.locator("#find-input").getAttribute("placeholder").catch(() => null);
      if (!ph || !/H3/.test(ph)) fail(ctx, `no find box for hexagons (placeholder ${JSON.stringify(ph)})`);
      else ok(`find box at Hexagons: "${ph}"`);
    }
  }
  if (new Set(stageHeights).size !== 1) fail(ctx, `the map changed height between levels: ${stageHeights}`);
  else ok(`the map kept its height (${stageHeights[0]} px) at every level`);
  {
    const during = dataRequests.slice(requestsBeforeLevels);
    const twice = dataRequests.filter((u, k) => dataRequests.indexOf(u) !== k);
    if (prefetched && during.length) fail(ctx, `switching levels after the prefetch requested ${JSON.stringify(during)}`);
    else if (twice.length) fail(ctx, `requested more than once: ${JSON.stringify(twice)}`);
    else ok(`every level and the hexagons shown without a geometry or grid request; none requested twice (${dataRequests.length} in all)`);
  }

  // Back and Forward step through the levels.
  await page.goBack();
  await idle(page, ctx);
  const back = await page.evaluate(() => [...document.querySelectorAll(".level-btn")].findIndex((b) => b.getAttribute("aria-pressed") === "true"));
  await page.goForward();
  await idle(page, ctx);
  const fwd = await page.evaluate(() => [...document.querySelectorAll(".level-btn")].findIndex((b) => b.getAttribute("aria-pressed") === "true"));
  if (back !== n - 2 || fwd !== n - 1) fail(ctx, `Back/Forward: level ${back} then ${fwd}, want ${n - 2} then ${n - 1}`);
  else ok("Back and Forward step between levels");

  // Council 2, item 4: a level already visited is shown at once, and no frame shows another
  // level's units under its tab. Every animation frame for 1 s after the press is recorded.
  const levelOfTab = (k) => (k === n - 1 ? "hexagons" : project.levels[k].level);
  for (const k of [1, n - 2]) {
    if (k < 0 || k >= n - 1) continue;
    await page.evaluate(() => {
      window.__revisit = [];
      const loop = () => {
        const pressed = [...document.querySelectorAll(".level-btn")].findIndex((b) => b.getAttribute("aria-pressed") === "true");
        const v = window.__anoraMapDebug.visibleLevel();
        window.__revisit.push({ t: performance.now(), pressed, units: v.units, cells: v.cells });
        if (window.__revisit.length < 400) window.__revisitRaf = requestAnimationFrame(loop);
      };
      window.__revisitRaf = requestAnimationFrame(loop);
    });
    await act(buttons.nth(k));
    await page.waitForTimeout(1000);
    const frames = await page.evaluate(() => { cancelAnimationFrame(window.__revisitRaf); return window.__revisit; });
    await idle(page, ctx);
    const want = levelOfTab(k);
    const under = frames.filter((f) => f.pressed === k);
    const wrong = under.filter((f) => f.cells || f.units.length !== 1 || f.units[0] !== want);
    const firstRight = under.findIndex((f) => !f.cells && f.units.length === 1 && f.units[0] === want);
    if (!under.length) fail(ctx, `revisit of "${levelNames[k]}": the tab was never pressed in the recorded frames`);
    else if (wrong.length) fail(ctx, `revisit of "${levelNames[k]}": ${wrong.length} of ${under.length} frames under its tab show ${JSON.stringify(wrong[0])}`);
    else ok(`revisit of "${levelNames[k]}": its units shown from the first frame its tab was pressed (${under.length} frames, first right ${firstRight})`);
  }

  // Council 2, item 12: at the opening view, each level's outlines fade by the size of its median
  // unit on screen: none under 8 px, so a dense level does not draw a mesh; levels 0 and 1 (large
  // units) keep theirs. (Read from MapLibre's own evaluation of the layer at this zoom.)
  {
    const b = project.bounds;
    await page.evaluate(([l, x, y, z]) => { location.hash = `level=${l}&at=${x},${y}&z=${z}`; },
      [levelOfTab(n - 2), first.lng.toFixed(5), first.lat.toFixed(5), first.zoom.toFixed(3)]);
    await idle(page, ctx);
    const st = await mapState(page);
    const rows = Object.keys(st.medianUnitPx).map((l) => ({ l: Number(l), px: st.medianUnitPx[l], op: st.lineOpacity[l] }));
    const bad = rows.filter((r) => r.op === null || (r.px <= 8 && r.op > 0.001) || (r.px >= 20 && r.op < 0.05) || (r.l <= 1 && !(r.op > 0)));
    const msg = `outline opacity at the opening view (zoom ${st.zoom.toFixed(2)}): ${rows.map((r) => `level ${r.l} median unit ${r.px} px -> ${r.op === null ? "?" : r.op.toFixed(3)}`).join("; ")}`;
    if (bad.length || rows.length < n - 1 || !b) fail(ctx, msg);
    else ok(msg);
    await stillness(page, ctx, `"${levelNames[n - 2]}" at the opening view`);

    // A tap on a crowded place zooms in about it and selects nothing. At the opening view of a
    // dense level (Pakistan's districts) there is one; where every unit is wide enough there to tap
    // for sure (Testland's 36 districts, each over 48 px on a phone), the map is first zoomed out a
    // step at a time, at most 3, until one is crowded: the tap is tested all the same.
    if (phone) {
      let sb = null, spot = null, out = 0;
      for (; out <= 3 && !spot; out++) {
        if (out) {
          await page.evaluate(([l, x, y, z]) => { location.hash = `level=${l}&at=${x},${y}&z=${z}`; },
            [levelOfTab(n - 2), first.lng.toFixed(5), first.lat.toFixed(5), (first.zoom - out).toFixed(3)]);
          await idle(page, ctx);
        }
        sb = await page.locator(".maplibregl-canvas").boundingBox();
        for (let j = 2; j < 10 && !spot; j++) {
          for (let i = 2; i < 8 && !spot; i++) {
            const pt = [(sb.width * i) / 10, (sb.height * j) / 12];
            const u = await page.evaluate((q) => window.__anoraMapDebug.underFinger(q), pt);
            if (u.units > 1 && u.zoom) spot = pt;
          }
        }
      }
      out--;
      if (!spot) fail(ctx, `no crowded place found at the opening view, nor ${out} zoom steps out from it, to test a tap`);
      else {
        const z0 = (await mapState(page)).zoom;
        if (out) ok(`no crowded place at the opening view (zoom ${st.zoom.toFixed(2)}); one at zoom ${z0.toFixed(2)}, ${out} step(s) out`);
        await page.touchscreen.tap(sb.x + spot[0], sb.y + spot[1]);
        await page.waitForTimeout(600);
        await idle(page, ctx);
        const z1 = (await mapState(page)).zoom;
        const card = await page.locator(".dock-right").count();
        if (card || !(z1 - z0 > 1.8 && z1 - z0 < 2.2)) fail(ctx, `a crowded tap at (${spot.map(Math.round)}) ${card ? "opened a card" : "did not select"}; zoom ${z0.toFixed(2)} -> ${z1.toFixed(2)}`);
        else ok(`a crowded tap zoomed in (${z0.toFixed(2)} -> ${z1.toFixed(2)}) and selected nothing`);
        shots.push(await shot(page, ctx, "crowded-tap"));
      }
    }
  }

  // Council 2, item 10: the hexagons stay built while another level is shown, and are the same
  // deck.gl layer (no new tessellation) when they come back.
  {
    const away = (await mapState(page)).cells;
    await act(buttons.nth(n - 1));
    await idle(page, ctx);
    const back = (await mapState(page)).cells;
    if (!away.mounted || away.visible || !back.mounted || !back.visible || away.token !== back.token) {
      fail(ctx, `hexagons not kept across leaving and returning: away ${JSON.stringify(away)}, back ${JSON.stringify(back)}`);
    } else ok(`hexagons kept while away (hidden) and shown again as the same layer (${back.token})`);
    await stillness(page, ctx, "the hexagons");
  }

  // A link with a unit and no view, pasted into the open tab: the card opens and the map fits it.
  // (India's level 1 has units with alternative names: one of them is used, to check how those show.)
  const units1 = await page.evaluate(async () => (await fetch("/api/levels/1/units")).json());
  const linked = units1.find((u) => (u.name_alt ?? "").includes("|")) ?? units1[0];
  await page.evaluate((id) => { location.hash = `level=1&unit=${encodeURIComponent(id)}`; }, linked.unit_id);
  const linkedOpen = await page.waitForFunction((t) => document.querySelector(".card h2")?.textContent === t, linked.name ?? linked.unit_id, { timeout: 15000 })
    .then(() => true, () => false);
  await idle(page, ctx);
  if (!linkedOpen) fail(ctx, `a pasted link to ${linked.unit_id} did not open its card`);
  else {
    const hashNow = await page.evaluate(() => location.hash);
    if (!/at=/.test(hashNow)) fail(ctx, `after a link with no view the address has no view: ${hashNow}`);
    else ok(`pasted link opened "${linked.name}" and fitted (${hashNow})`);
    if (linked.name_alt) {
      const alt = await page.evaluate(() => ({
        text: document.querySelector(".card .alt")?.textContent ?? null,
        und: !!document.querySelector('.card [lang="und"]'),
      }));
      if (!alt.text || !/^Also recorded as /.test(alt.text) || alt.text.includes("|") || alt.und) {
        fail(ctx, `alternative names shown as ${JSON.stringify(alt)} for ${JSON.stringify(linked.name_alt)}`);
      } else ok(`alternative names: "${alt.text}"`);
    }
    await page.locator("#card-title").focus();
    await page.keyboard.press("Escape");
  }

  // A unit at the finest admin level: hover, click, read the card.
  await act(buttons.nth(n - 2));
  await idle(page, ctx);
  // The tooltip at the stage's bottom-right corner must flip and stay inside: first the map is
  // moved (through the address) to zoom 9 at the middle of the study area, so units fill it.
  {
    const b = project.bounds;
    const cx = ((b[0] + b[2]) / 2).toFixed(4), cy = ((b[1] + b[3]) / 2).toFixed(4);
    const lvl = n - 2;
    await page.evaluate(([l, x, y]) => { location.hash = `level=${l}&at=${x},${y}&z=9`; }, [lvl, cx, cy]);
    await idle(page, ctx);
    const sb = await rect(page, ".stage");
    const tested = await tooltipInside(page, ctx, sb.right - 70, sb.bottom - 60);
    if (!tested) ok(`no unit under the map's bottom-right corner at (${cx}, ${cy}), zoom 9: the tooltip's flip not tested`);
  }
  const hits = await scan(page, (t, s) => !s.startsWith("Hexagon"), 3);
  if (!hits.length) {
    fail(ctx, "no unit found under the pointer");
  } else {
    let h = hits[hits.length - 1];
    ok(`tooltip over a unit: "${h.title}" (${h.sub})`);
    // Click where the card will open (right on a wide screen, low on a phone), so the card would
    // cover the clicked unit unless the map moves it clear.
    const sbox = await rect(page, ".stage");
    const under = size.width < 720 ? [sbox.x + sbox.w / 2, sbox.bottom - 120] : [sbox.right - 120, sbox.y + sbox.h / 2];
    await page.mouse.move(under[0], under[1]);
    await page.waitForTimeout(150);
    const tt = await page.evaluate(() => [document.querySelector(".tooltip .tt-title")?.textContent, document.querySelector(".tooltip .tt-sub")?.textContent]);
    if (tt[0] && !String(tt[1]).startsWith("Hexagon")) h = { x: under[0], y: under[1], title: tt[0], sub: tt[1] };
    else ok("no unit where the card opens; the clicked unit is elsewhere");
    const clickedLngLat = (await page.evaluate(([x, y]) => window.__anoraMapDebug.toLngLat([[x, y]]), [h.x - sbox.x, h.y - sbox.y]))[0];
    if (phone) {
      // A tap selects only a unit that fills the finger; else it zooms in about the tap, which
      // keeps the unit under the same point, so tapping again comes to it.
      await tapUntil(page, ctx, h.x, h.y, "the unit", "unit");
    } else {
      await page.mouse.move(h.x, h.y);
      await page.mouse.click(h.x, h.y);
    }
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
    if (!card.facts.some((f) => /^Hexagons [\d,]+$/.test(f))) fail(ctx, `no hexagon count: ${card.facts}`);
    ok(`card: ${JSON.stringify(card)}`);
    await idle(page, ctx);
    // The clicked place is not left under the card.
    {
      const [[px, py]] = await page.evaluate((ll) => window.__anoraMapDebug.toPoint([ll]), clickedLngLat);
      const dock = await rect(page, ".dock-right");
      const st = await rect(page, ".stage");
      const under = size.width < 720 ? st.y + py > dock.y : st.x + px > dock.x;
      if (under) fail(ctx, `the clicked unit is under its card: point (${Math.round(px)}, ${Math.round(py)}), card ${JSON.stringify(dock)}`);
      else ok(`the clicked point (${Math.round(px)}, ${Math.round(py)}) is clear of the card`);
    }
    ok(`selected unit ring: ${(await mapState(page)).ring ? "shown (the unit is under 20 px)" : "not shown"}`);
    shots.push(await shot(page, ctx, "card"));
    await noSideScroll(page, ctx);
    await noCellWord(page, ctx, "unit card");
    // Council 2, item 22: the sheet fades in, except under reduced motion (the dark runs).
    {
      const anim = await page.evaluate(() => getComputedStyle(document.querySelector(".dock-right .sheet")).animationName);
      if (theme === "dark" ? anim !== "none" : anim !== "sheet-in") fail(ctx, `sheet animation ${anim} (reduced motion ${theme === "dark"})`);
      else ok(`sheet animation: ${anim}`);
    }
    // Council 2, items 6 and 13, phone: the card's sheet grows by its button and by a drag on its
    // handle, rests at three heights, and the selection is centred in the map left uncovered.
    if (phone) {
      const sel = await page.evaluate(async () => {
        const h = new URLSearchParams(location.hash.slice(1));
        const c = await (await fetch(`/api/units/${encodeURIComponent(h.get("unit"))}?level=${h.get("level")}`)).json();
        const b = c.unit.bbox;
        return [(b[0] + b[2]) / 2, (b[1] + b[3]) / 2];
      });
      const before = await sheetState(page);
      await page.locator(".stage .sheet-grow").tap();
      await page.waitForTimeout(500);
      await idle(page, ctx);
      const grown = await sheetState(page);
      const [[px, py]] = await page.evaluate((ll) => window.__anoraMapDebug.toPoint([ll]), sel);
      const y = grown.stageTop + py;
      const mid = grown.stageTop + 24 + (grown.top - 24 - grown.stageTop - 24) / 2;
      if (before.snap !== "half" || grown.snap !== "full") fail(ctx, `the grow button: ${before.snap} -> ${grown.snap}, want half -> full`);
      else if (!(y > grown.stageTop && y < grown.top) || Math.abs(y - mid) > 30 || Math.abs(px - 390 / 2) > 30) {
        fail(ctx, `after the sheet grew the selection's centre is at (${Math.round(px)}, ${Math.round(y)}); the uncovered map runs ${Math.round(grown.stageTop)}-${Math.round(grown.top)} (middle ${Math.round(mid)})`);
      } else ok(`the sheet grew (half -> full, ${Math.round(before.height)} -> ${Math.round(grown.height)} px) and the selection's centre is at y ${Math.round(y)}, the middle of the uncovered map (${Math.round(mid)})`);
      shots.push(await shot(page, ctx, "card-full"));
      const heights = (st) => ({ peek: Math.round(st.stageH * 0.25), half: Math.round(st.stageH * 0.5), full: Math.max(Math.round(st.stageH * 0.5), Math.round(st.stageH - 120)) });
      const handle = await rect(page, ".stage .sheet-handle");
      if (!handle || handle.h < 16) fail(ctx, `no drag handle on the phone's sheet: ${JSON.stringify(handle)}`);
      else {
        await touchDrag(page, handle.x + handle.w / 2, handle.y + handle.h / 2, grown.stageBottom - 20);
        await page.waitForTimeout(400);
        const down = await sheetState(page);
        const h2 = await rect(page, ".stage .sheet-handle");
        await touchDrag(page, h2.x + h2.w / 2, h2.y + h2.h / 2, down.stageTop + down.stageH * 0.5);
        await page.waitForTimeout(400);
        const up = await sheetState(page);
        const hs = heights(up);
        if (down.snap !== "peek" || up.snap !== "half" || down.height > hs.peek + 2 || up.height > hs.half + 2) {
          fail(ctx, `drag on the handle: down -> ${down.snap} (${Math.round(down.height)} px), up to the middle -> ${up.snap} (${Math.round(up.height)} px); heights ${JSON.stringify(hs)}`);
        } else ok(`drag on the handle${launch.ENGINE === "chromium" ? "" : " (the mouse's)"}: down -> peek (${Math.round(down.height)} px), up to the middle -> half (${Math.round(up.height)} px)`);
        // The button steps through the same heights: half -> full -> peek -> half.
        const steps = [];
        for (let k = 0; k < 3; k++) {
          await page.locator(".stage .sheet-grow").tap();
          await page.waitForTimeout(250);
          steps.push((await sheetState(page)).snap);
        }
        if (steps.join(",") !== "full,peek,half") fail(ctx, `the grow button steps ${steps}, want full,peek,half`);
        else ok(`the grow button steps half -> ${steps.join(" -> ")}`);
        // The content still scrolls inside the sheet.
        const scrolls = await page.evaluate(() => {
          const b = document.querySelector(".stage .sheet-body");
          if (!b || b.scrollHeight <= b.clientHeight) return null;
          b.scrollTop = 40;
          return b.scrollTop;
        });
        if (scrolls === 0) fail(ctx, "the sheet's content does not scroll");
        else ok(`the sheet's content ${scrolls === null ? "fits (no scroll needed)" : "scrolls inside the sheet"}`);
      }
      await idle(page, ctx);
    }
    const hash = await page.evaluate(() => location.hash);
    if (!hash.includes("unit=")) fail(ctx, `hash lacks the unit: ${hash}`);

    // Reload from the hash: same level, same unit.
    await closeOpenedSection(page, page.reload({ waitUntil: "domcontentloaded" }));
    await page.waitForFunction((t) => document.querySelector(".card h2")?.textContent === t, card.title, { timeout: 15000 })
      .then(() => ok(`reload from ${hash} reopened "${card.title}"`))
      .catch(() => fail(ctx, `reload from ${hash} did not reopen the card`));
    await idle(page, ctx);

    // Follow the parent in the hierarchy.
    const anc = page.locator(".card .lineage .link");
    if (await anc.count()) {
      const parent = anc.last();
      const pname = await parent.textContent();
      await act(parent);
      await page.waitForFunction((t) => document.querySelector(".card h2")?.textContent === t, pname, { timeout: 10000 })
        .then(() => ok(`ancestor link opened "${pname}"`))
        .catch(() => fail(ctx, `ancestor link ${pname} did not open its card`));
      const focused = await page.evaluate(() => [document.activeElement?.id, document.activeElement?.textContent]);
      if (focused[0] !== "card-title") fail(ctx, `focus after following a link is on #${focused[0]}, not the card title`);
      else if (focused[1] === "Loading") fail(ctx, "focus landed on a card title that still reads Loading");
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
    await act(buttons.nth(n - 2));
    await idle(page, ctx);
    const target = hits[0].title;
    // Case and accents do not matter.
    const typed = target.normalize("NFD").replace(/\p{M}/gu, "").toLowerCase();
    await page.locator("#find-input").fill(typed);
    await page.keyboard.press("Enter");
    await page.waitForFunction((t) => document.activeElement?.id === "card-title" && document.querySelector(".card h2")?.textContent === t,
      target, { timeout: 10000 })
      .then(() => ok(`find "${typed}" + Enter opened "${target}" and focused its title`))
      .catch(() => fail(ctx, `find "${typed}" did not open "${target}" with focus on its title`));
    await idle(page, ctx);
    // Esc in the find box clears it and leaves the card open, twice.
    await page.locator("#find-input").fill("zz");
    await page.keyboard.press("Escape");
    const e1 = await page.evaluate(() => ({ card: !!document.querySelector(".card"), v: document.querySelector("#find-input").value }));
    await page.keyboard.press("Escape");
    const e2 = await page.evaluate(() => !!document.querySelector(".card"));
    if (!e1.card || e1.v !== "" || !e2) fail(ctx, `Esc in the find box: ${JSON.stringify({ e1, e2 })}`);
    else ok("Esc in the find box cleared it and left the card open");
    // Finding the unit already selected brings focus back to its card.
    await page.locator("#find-input").fill(target);
    await page.keyboard.press("Enter");
    await page.waitForFunction(() => document.activeElement?.id === "card-title", null, { timeout: 5000 })
      .then(() => ok("find on the selected unit returned focus to its card"))
      .catch(() => fail(ctx, "find on the selected unit did nothing"));
    // A name with no match is said in the live region.
    await page.locator("#find-input").fill("qqzzxx");
    await page.keyboard.press("Enter");
    const note = await page.waitForFunction(() => document.querySelector('[role="status"][aria-live="polite"]')?.textContent?.startsWith("No "), null, { timeout: 3000 })
      .then(() => true, () => false);
    if (!note) fail(ctx, `no-match not announced (live region: ${JSON.stringify(await said(page))})`);
    else ok(`no-match announced: ${JSON.stringify(await said(page))}`);
    await page.locator("#find-input").press("Escape");
    // Both sheets open (side by side from 1024 px): Esc closes the one with focus.
    if (size.width >= 1024) {
      await page.locator(".chip").click();
      await page.waitForFunction(() => document.activeElement?.id === "checks-title", null, { timeout: 5000 }).catch(() => {});
      await page.keyboard.press("Escape");
      const both = await page.evaluate(() => ({ checks: !!document.querySelector("#checks-panel"), card: !!document.querySelector(".card") }));
      if (both.checks || !both.card) fail(ctx, `Esc with both sheets open: ${JSON.stringify(both)}`);
      else ok("Esc closed the checks panel (focused) and left the card open");
    }
    await page.locator("#card-title").focus();
    await page.keyboard.press("Escape");
  }

  // A hexagon.
  await act(buttons.nth(n - 1));
  await idle(page, ctx);
  // Software WebGL is named at the hexagons, and only there (no fallback is built).
  {
    const notice = await page.locator(".pill-software").count();
    const want = SOFTWARE_RE.test(RENDERER) ? 1 : 0;
    if (notice !== want) fail(ctx, `software-WebGL notice shown ${notice} time(s) at the hexagons; want ${want} (renderer ${RENDERER})`);
    else ok(`software-WebGL notice at the hexagons: ${want ? "shown" : "not shown"} (renderer ${RENDERER})`);
  }
  // A hexagon whose middle is on the map, under no notice: where the hexagons are large on screen
  // (Testland's 36 districts, fitted to one at a time by the find step, give 110 px hexagons), the
  // first one met near the map's edge can have its middle off the map, or under the software-WebGL
  // notice, where the pointer moved there would reach no hexagon at all.
  const hex = await scan(page, async (t, s) => {
    if (!s.startsWith("Hexagon")) return false;
    const [lat, lng] = h3.cellToLatLng(t);
    const [[x, y]] = await pagePoints(page, [[lng, lat]]);
    return page.evaluate(([x, y]) => !!document.elementFromPoint(x, y)?.classList.contains("maplibregl-canvas"), [x, y]);
  }, 1, 40);
  if (hex.length) {
    // The hexagon is then pointed at in its middle, which the hover must name too: a grid point
    // can fall within a pixel or two of an edge, where the hexagon drawn (straight edges between
    // its corners) and the cell containing the point (H3's curved edges) can differ, and where
    // zooming in (a phone's taps) can tip it to the neighbour. On software WebGL the hover
    // catches up slowly, so the check waits for the hexagons' hover event at that point (the
    // __anoraMapDebug.hexHovers counter), up to the idle limit, and then for the tooltip it drew.
    const [lat, lng] = h3.cellToLatLng(hex[0].title);
    const [[cx, cy]] = await pagePoints(page, [[lng, lat]]);
    const box = await page.locator(".maplibregl-canvas").boundingBox();
    const before = await page.evaluate(() => window.__anoraMapDebug.hexHovers().count);
    await page.mouse.move(cx, cy);
    const event = await page.waitForFunction(([n, x, y]) => {
      const h = window.__anoraMapDebug.hexHovers();
      return h.count > n && Math.abs(h.x - x) <= 1 && Math.abs(h.y - y) <= 1 && h;
    }, [before, cx - box.x, cy - box.y], { timeout: IDLE_LIMIT_MS }).then((h) => h.jsonValue(), () => null);
    const named = event?.title === hex[0].title && await page.waitForFunction((t) => document.querySelector(".tooltip .tt-title")?.textContent === t, hex[0].title, { timeout: 5000 })
      .then(() => true, () => false);
    const now = await page.evaluate(() => document.querySelector(".tooltip .tt-title")?.textContent ?? null);
    if (!event) fail(ctx, `no hover event at the middle of hexagon ${hex[0].title} within ${IDLE_LIMIT_MS / 1000} s`);
    else if (!named) fail(ctx, `the hover at the middle of hexagon ${hex[0].title} names ${event.title}; the tooltip ${now}`);
    else ok(`the hover at the middle of hexagon ${hex[0].title} names it`);
    Object.assign(hex[0], { x: cx, y: cy });
  }
  if (!hex.length) {
    fail(ctx, "no hexagon under the pointer");
  } else {
    if (phone) await tapUntil(page, ctx, hex[0].x, hex[0].y, "the hexagon", "cell", project.grid.h3_res);
    else await page.mouse.click(hex[0].x, hex[0].y);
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
    if (/\bcells?\b/i.test(hex[0].sub)) fail(ctx, `hexagon tooltip says "cell": ${hex[0].sub}`);
    else ok(`hexagon tooltip: "${hex[0].sub}"`);
    shots.push(await shot(page, ctx, "hexagon-card"));
    await noCellWord(page, ctx, "hexagon card");
    await noSideScroll(page, ctx);
    // Zoomed out until the selected cell is a few pixels wide, it must be marked by the ring.
    // (By keyboard: on a phone the card's sheet covers the zoom buttons.)
    await page.locator(".maplibregl-canvas").focus();
    // At least 4 steps, and on until the cell is under 20 px (at most 9): how far in the map
    // was depends on the unit the find step fitted to.
    for (let k = 0; k < 9; k++) {
      await page.keyboard.press("Minus");
      await page.waitForTimeout(350);
      if (k >= 3) {
        await idle(page, ctx);
        if ((await mapState(page)).cellWidthPx < 20) break;
        await page.locator(".maplibregl-canvas").focus();
      }
    }
    await idle(page, ctx);
    const small = await mapState(page);
    if (small.cellWidthPx < 20 && !small.ring) fail(ctx, `zoomed out, the selected ${small.cellWidthPx.toFixed(1)} px hexagon has no ring`);
    else if (small.cellWidthPx >= 20) fail(ctx, `zooming out left the cell ${small.cellWidthPx.toFixed(1)} px wide; the ring was not tested`);
    else ok(`zoomed out: the selected hexagon is ${small.cellWidthPx.toFixed(1)} px wide and ringed`);
    shots.push(await shot(page, ctx, "hexagon-ring"));
    // A click on empty map (outside the project's bounds) clears the selection. The map is first
    // moved, through the address, to zoom 3 over the study area, so its corner is empty.
    {
      const b0 = project.bounds;
      await page.evaluate(([x, y, c]) => { location.hash = `level=hexagons&at=${x},${y}&z=3&cell=${c}`; },
        [((b0[0] + b0[2]) / 2).toFixed(4), ((b0[1] + b0[3]) / 2).toFixed(4), hc.title]);
      await idle(page, ctx);
    }
    const st = await rect(page, ".stage");
    const corner = await page.evaluate(() => window.__anoraMapDebug.toLngLat([[16, 16]])[0]);
    const b = project.bounds;
    if (b && (corner[0] < b[0] || corner[0] > b[2] || corner[1] < b[1] || corner[1] > b[3])) {
      if (phone) await page.touchscreen.tap(st.x + 16, st.y + 16);
      else await page.mouse.click(st.x + 16, st.y + 16);
      await page.waitForTimeout(300);
      if (await page.locator(".card").count()) fail(ctx, "a click on empty map left the card open");
      else ok("a click on empty map cleared the selection");
    } else {
      ok("the map's corner is inside the project's bounds: empty-map click not tested here");
      await page.keyboard.press("Escape");
    }
    // Find a hexagon by its H3 id.
    const cellId = await page.evaluate(async () => {
      const g = await (await fetch("/api/grid")).json();
      return g.cells[Math.floor(g.cells.length / 2)];
    });
    await page.locator("#find-input").fill(cellId.toUpperCase());
    await page.keyboard.press("Enter");
    await page.waitForFunction((t) => document.activeElement?.id === "card-title" && document.querySelector(".card h2")?.textContent === t,
      cellId, { timeout: 10000 })
      .then(() => ok(`find "${cellId.toUpperCase()}" opened hexagon ${cellId}`))
      .catch(() => fail(ctx, `find by H3 id ${cellId} did not open its card`));
    await idle(page, ctx);
    shots.push(await shot(page, ctx, "hexagon-find"));
    await page.locator("#card-title").focus();
    await page.keyboard.press("Escape");
  }

  // Checks panel.
  await act(page.locator(".chip"));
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
  const rank = { FAIL: 0, warn: 1, pass: 2 };
  if (rows.some((r, k) => k > 0 && rank[rows[k - 1].result] > rank[r.result])) fail(ctx, "checks not listed FAIL, warn, pass");
  const firstBad = rows.find((r) => r.result !== "pass");
  if (firstBad && !chip.includes(firstBad.name)) fail(ctx, `chip "${chip}" does not name ${firstBad.name}`);
  const texts = await page.locator(".check-list").innerText();
  if (/-0\.0\b|\bkm2\b/.test(texts)) fail(ctx, `check text shows -0.0 or km2: ${texts.slice(0, 300)}`);
  // The study area, when the frame has one: every included and excluded id is listed.
  const sa = await page.evaluate(async () => (await (await fetch("/api/project")).json()).study_area);
  const saText = await page.locator(".study-area").innerText().catch(() => null);
  if (sa) {
    const ids = [...(sa.level0_included ?? []), ...(sa.level0_excluded ?? [])].map((r) => r.id);
    const missing = ids.filter((id) => !(saText ?? "").includes(id));
    if (!saText || missing.length) fail(ctx, `study area not listed in the checks panel (missing ${missing})`);
    else ok(`study area listed: ${JSON.stringify(saText.replace(/\s+/g, " "))}`);
    const header = await page.locator(phone ? ".about-frame" : ".top .meta").innerText();
    if (!/Study area: /.test(header)) fail(ctx, `the ${phone ? "checks panel's About this frame" : "header"} does not mention the study area`);
  } else if (saText) {
    fail(ctx, "a study area is shown but the server reports none");
  } else {
    ok("no study area recorded; none shown");
  }
  // Council 2, item 14: the header's facts head the checks panel (on the desktop too since decision 12: the rail's head cuts them).
  {
    const about = await page.evaluate(() => {
      const el = document.querySelector(".about-frame");
      if (!el) return null;
      const r = el.getBoundingClientRect();
      const first = document.querySelector("#checks-panel .sheet-body")?.firstElementChild;
      return { shown: r.height > 0, text: el.innerText.replace(/\s+/g, " "), first: first === el };
    });
    const want = ["About this frame", "Boundaries: ", "H3 resolution ", project.country];
    const miss = want.filter((w) => !(about?.text ?? "").includes(w));
    if (!about?.shown || !about.first || miss.length) fail(ctx, `About this frame on the ${size.name}: ${JSON.stringify(about)}; missing ${JSON.stringify(miss)}`);
    else ok(`About this frame at the top of the checks panel: "${about.text}"`);
  }
  shots.push(await shot(page, ctx, "checks"));
  await noSideScroll(page, ctx);
  await noCellWord(page, ctx, "checks panel");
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

  // PLAN_1_0 A11: rings for the keyboard only. A section opened with the mouse (or a tap) focuses
  // its heading without a ring; Tab from there rings the next control; the same section opened
  // with Enter rings its heading.
  const headRing = () => page.evaluate(() => {
    const a = document.activeElement;
    if (!a?.matches(".sheet-title h2")) return null;
    const s = getComputedStyle(a);
    return { style: s.outlineStyle, width: parseFloat(s.outlineWidth) };
  });
  const focusRing = () => page.evaluate(() => {
    const a = document.activeElement;
    if (!a || a === document.body) return null;
    const s = getComputedStyle(a);
    return { tag: a.tagName, cls: String(a.className), style: s.outlineStyle, width: parseFloat(s.outlineWidth) };
  });
  const opener = phone ? "log" : "data";   // the phone's bar is the reader's (decision 12)
  const item = page.locator(`.rail-item[data-section="${opener}"]`);
  await act(item);
  const mouseHead = await page.waitForFunction(() => document.activeElement?.matches(".sheet-title h2"), null, { timeout: 3000 }).then(headRing, () => null);
  if (!mouseHead || mouseHead.style !== "none") fail(ctx, `a ${phone ? "tap" : "click"} on a section rings its heading: ${JSON.stringify(mouseHead)}`);
  else ok(`no ring on the heading after a ${phone ? "tap" : "click"}`);
  await page.keyboard.press("Tab");
  const tabbed = await focusRing();
  if (!tabbed || tabbed.style === "none" || tabbed.width < 2) fail(ctx, `no ring after Tab from the heading: ${JSON.stringify(tabbed)}`);
  else ok(`Tab from the heading rings the next control: ${JSON.stringify(tabbed)}`);
  await page.keyboard.press("Escape");
  const toItem = await page.waitForFunction((f) => document.activeElement?.matches(`.rail-item[data-section="${f}"]`), opener, { timeout: 3000 }).then(() => true, () => false);
  if (!toItem) {
    fail(ctx, `Esc left focus on ${await page.evaluate(() => document.activeElement?.outerHTML.slice(0, 80))}, not the ${opener} item`);
    await item.focus();
  } else ok(`Esc returns focus to the ${opener} item`);
  await page.keyboard.press("Enter");
  const keyHead = await page.waitForFunction(() => document.activeElement?.matches(".sheet-title h2"), null, { timeout: 3000 }).then(headRing, () => null);
  if (!keyHead || keyHead.style === "none" || keyHead.width < 2) fail(ctx, `Enter on a section leaves its heading without a ring: ${JSON.stringify(keyHead)}`);
  else ok(`ring on the heading after Enter: ${JSON.stringify(keyHead)}`);
  await page.keyboard.press("Escape");
  await page.waitForFunction(() => document.querySelector("#section-panel")?.hidden !== false, null, { timeout: 3000 }).catch(() => fail(ctx, "Esc did not close the section"));

  // Decision 12: the phone is a reader. Its bar is the result, the log, the map and Review, and Settings; a link to an
  // editing view says it opens on a larger screen, with Copy link, keeping its address; Review opens the review sheet.
  if (phone) {
    const bar = (await page.locator(".rail-item").evaluateAll((els) => els.map((e) => e.dataset.section))).join(",");
    if (bar !== "result,log,map,review,settings") fail(ctx, `the phone's bar holds ${bar}`);
    else ok(`the phone's bar: ${bar}`);
    for (const view of ["datasets", "explore", "plan", "code"]) {
      await page.evaluate((v) => { location.hash = `level=1&view=${v}`; }, view);
      const got = await page.waitForSelector(".rail-elsewhere", { timeout: 10000 }).then(() => page.evaluate(() => ({
        h: document.querySelector(".rail-elsewhere h2")?.textContent, copy: !!document.querySelector(".rail-elsewhere-copy"),
        hosts: [...document.querySelectorAll("#section-panel .section-host:not([hidden])")].map((e) => e.dataset.host).join(),
        hash: location.hash })), () => null);
      if (!got || !/opens on a larger screen$/.test(got.h ?? "") || !got.copy || got.hosts !== "elsewhere" || !got.hash.includes(`view=${view}`)) fail(ctx, `a link to ${view} on the phone: ${JSON.stringify(got)}`);
      else ok(`a link to ${view} on the phone: "${got.h}" with Copy link, the address kept`);
    }
    shots.push(await shot(page, ctx, "reader-elsewhere"));
    await act(page.locator('.rail-item[data-section="review"]'));
    const review = await page.waitForSelector(".cj-review[open]", { timeout: 10000 }).then(() => true, () => false);
    if (!review) fail(ctx, "Review on the phone's bar did not open the review sheet");
    else ok("Review on the phone's bar opens the log's review sheet");
    await act(page.locator('.rail-item[data-section="map"]'));
    await page.waitForFunction(() => document.querySelector("#section-panel")?.hidden !== false, null, { timeout: 3000 }).catch(() => fail(ctx, "Map on the phone's bar did not close the section"));
    // Focus on the phone's bar: Esc returns it to the item that opened the section (none of Result, Log and Review is
    // named as its section is), and a view opened by its address makes its item the one Tab reaches.
    const active = () => page.evaluate(() => document.activeElement?.dataset?.section ?? document.activeElement?.outerHTML.slice(0, 80));
    for (const id of ["result", "log", "review", "settings"]) {
      await page.locator(`.rail-item[data-section="${id}"]`).focus();
      await page.keyboard.press("Enter");
      await page.waitForFunction(() => document.activeElement?.matches(".sheet-title h2"), null, { timeout: 5000 }).catch(() => {});
      await page.keyboard.press("Escape");
      const back = await page.waitForFunction((f) => document.activeElement?.matches(`.rail-item[data-section="${f}"]`), id, { timeout: 3000 }).then(() => true, () => false);
      if (!back) fail(ctx, `Esc from ${id} on the phone left focus on ${await active()}`);
      else ok(`Esc from ${id} on the phone returns focus to its item`);
    }
    for (const view of ["result", "log"]) {
      const fresh = await page.context().newPage();
      await fresh.goto(`${url}#view=${view}`, { waitUntil: "domcontentloaded" });
      await fresh.waitForSelector(`.rail-item[data-section="${view}"][aria-current="true"]`, { timeout: 60000 }).catch(() => {});
      const tabbable = await fresh.evaluate(() => [...document.querySelectorAll(".rail-item")].filter((e) => e.tabIndex === 0).map((e) => e.dataset.section).join());
      await fresh.close();
      if (tabbable !== view) fail(ctx, `#view=${view} on the phone: the bar's item Tab reaches is "${tabbable}"`);
      else ok(`#view=${view} on the phone: Tab reaches the bar's ${view} item`);
    }
    // The log's own New test tab opens elsewhere: focus goes to that sheet's heading, not to the page.
    await page.evaluate(() => { location.hash = "level=1&view=log"; });
    const newTest = page.locator("[data-host=cj] .cj-view", { hasText: /^New test$/ });
    await newTest.waitFor({ timeout: 10000 });
    await newTest.focus();
    await page.keyboard.press("Enter");
    const toHead = await page.waitForFunction(() => document.activeElement?.matches(".rail-elsewhere h2"), null, { timeout: 3000 }).then(() => true, () => false);
    if (!toHead) fail(ctx, `the log's New test tab on the phone left focus on ${await active()}`);
    else ok("the log's New test tab on the phone takes focus to its sentence's heading");
    // Export opened from the log: closing it returns focus to the bar's Log, which stands for Test on a phone.
    await page.evaluate(() => { location.hash = "level=1&view=log"; });
    await page.locator(".cj-export-open").click();
    await page.locator('#export-panel button[aria-label^="Close"]').first().click();
    const toLog = await page.waitForFunction(() => document.activeElement?.matches('.rail-item[data-section="log"]'), null, { timeout: 3000 }).then(() => true, () => false);
    if (!toLog) fail(ctx, `closing the export sheet on the phone left focus on ${await active()}`);
    else ok("closing the export sheet on the phone returns focus to the bar's Log");
    await act(page.locator('.rail-item[data-section="map"]'));
    await page.waitForFunction(() => document.querySelector("#section-panel")?.hidden !== false, null, { timeout: 3000 }).catch(() => fail(ctx, "Map on the phone's bar did not close the section"));
  }

  if (size.width < 720) {
    const small = await page.evaluate(() => [...document.querySelectorAll(".level-btn, .icon-btn, .chip, .btn, .find-match, .maplibregl-ctrl-group button, .find input")]
      .map((e) => ({ cls: e.className, h: Math.round(e.getBoundingClientRect().height), w: Math.round(e.getBoundingClientRect().width) }))
      .filter((r) => r.h > 0 && (r.h < 44 || r.w < 44)));
    if (small.length) fail(ctx, `controls under 44 px: ${JSON.stringify(small)}`);
    else ok("every control at least 44 px");
  }

  // Council 2, item 9: a theme switch keeps the frame on screen. At the finest level, every frame
  // MapLibre renders while the theme switches there and back must still show the units under a
  // set of points inside the study area (a switch that discarded the sources drew frames
  // without them for 150-250 ms).
  if (size.name === "desktop" && basemap === "loaded") {
    await act(buttons.nth(n - 2));
    await idle(page, ctx);
    const box = await page.locator(".maplibregl-canvas").boundingBox();
    const all = await pagePoints(page, await insideLngLats(page));
    const pts = all.filter((_, k) => k % Math.max(1, Math.floor(all.length / 16)) === 0).slice(0, 16)
      .map(([x, y]) => [x - box.x, y - box.y]);
    for (const step of ["there", "back"]) {
      await page.evaluate((q) => window.__anoraMapDebug.probeStart(q), pts);
      await flipTheme(page);
      await page.waitForTimeout(800);
      await idle(page, ctx);
      const frames = await page.evaluate(() => window.__anoraMapDebug.probeStop());
      const worst = Math.min(...frames);
      const to = await page.evaluate(() => window.__anoraMapDebug.state().basemap?.theme);
      if (pts.length < 4 || frames.length < 2 || worst < pts.length) {
        fail(ctx, `theme switch to ${to}: ${frames.length} frames; the fewest showed the frame at ${worst} of ${pts.length} points: ${JSON.stringify(frames.slice(0, 40))}`);
      } else ok(`theme switch to ${to}: all ${frames.length} rendered frames showed the frame at all ${pts.length} points`);
      if (kind !== "style") await bundledTokens(page, ctx, `after switching to ${to}`);
      else {
        if (to === "dark") await darkBasemap(page, ctx, "after switching to dark");
        await noBasemapBorders(page, ctx, `after switching to ${to}`);
      }
    }
    await act(buttons.nth(n - 1));
    await idle(page, ctx);
  }

  // The theme toggle: flips the theme and is remembered across a reload.
  if (size.name === "desktop") {
    const before = await page.evaluate(() => getComputedStyle(document.body).backgroundColor);
    await flipTheme(page);
    await page.waitForTimeout(300);
    const flipped = await page.evaluate(() => ({ t: document.documentElement.dataset.theme, bg: getComputedStyle(document.body).backgroundColor }));
    if (basemap === "loaded") {
      await page.waitForFunction(() => document.documentElement.dataset.basemap !== "loading", null, { timeout: 20000 }).catch(() => {});
      await idle(page, ctx);
      const c = await page.locator(".maplibregl-ctrl-attrib").count();
      if (c !== 1) fail(ctx, `${c} attribution controls after switching the theme; want exactly 1`);
      else ok("1 attribution control after switching the theme");
      shots.push(await shot(page, ctx, "theme-switched"));
      // The hexagons (deck.gl) still draw and answer the pointer after the switch.
      const pressed = await page.evaluate(() => document.querySelector('.level-btn[aria-pressed="true"]')?.textContent ?? "");
      if (/Hexagons/.test(pressed)) {
        // One hover at the middle of the map, where the hexagon found by its id was fitted (a
        // full scan costs minutes under software WebGL).
        const cb = await page.locator(".maplibregl-canvas").boundingBox();
        const cx = cb.x + cb.width / 2, cy = cb.y + cb.height / 2;
        await page.mouse.move(cx - 3, cy);
        await page.mouse.move(cx, cy);
        const t = await page.waitForFunction(() => {
          const sub = document.querySelector(".tooltip .tt-sub")?.textContent ?? "";
          return sub.startsWith("Hexagon") ? document.querySelector(".tooltip .tt-title")?.textContent : false;
        }, null, { timeout: 8000 }).then((h) => h.jsonValue(), () => null);
        if (!t) fail(ctx, "after a theme switch no hexagon answers the pointer at the middle of the map");
        else ok(`after a theme switch the hexagons still answer the pointer ("${t}")`);
      }
    }
    await closeOpenedSection(page, page.reload({ waitUntil: "domcontentloaded" }));
    await page.waitForSelector(".level-btn");
    const kept = await page.evaluate(() => document.documentElement.dataset.theme);
    if (flipped.bg === before || kept !== flipped.t) fail(ctx, `theme toggle: ${before} -> ${JSON.stringify(flipped)}, after reload ${kept}`);
    else ok(`theme toggle: ${before} -> ${flipped.bg} (${flipped.t}), kept after reload`);
    await resetSettings(page, { theme: "system" });
  }

  // Council 2, item 14: a phone held sideways (844 x 390, touch): no meta line, the level tabs and
  // the find box on one row, the map fills the rest with no page scroll.
  if (phone) {
    await page.setViewportSize({ width: 844, height: 390 });
    await page.waitForTimeout(500);
    await idle(page, ctx);
    const m = await page.evaluate(() => {
      const r = (sel) => document.querySelector(sel).getBoundingClientRect();
      const se = document.scrollingElement;
      return {
        meta: getComputedStyle(document.querySelector(".top .meta")).display,
        levelsTop: r(".levels").top, levelsBottom: r(".levels").bottom, findTop: r(".find").top, findBottom: r(".find").bottom,
        stage: Math.round(r(".stage").height), stageBottom: Math.round(r(".stage").bottom),
        sh: se.scrollHeight, ch: se.clientHeight, sw: se.scrollWidth, cw: se.clientWidth,
      };
    });
    const oneRow = m.findTop < m.levelsBottom && m.levelsTop < m.findBottom;
    if (m.meta !== "none" || !oneRow || m.sh > m.ch || m.sw > m.cw || m.stage < 200 || m.stageBottom > 390) fail(ctx, `at 844 x 390 (touch): ${JSON.stringify(m)}`);
    else ok(`at 844 x 390 (touch): meta hidden, tabs and find on one row, the map ${m.stage} px tall, no page scroll`);
    shots.push(await shot(page, ctx, "landscape"));
  }

  if (size.name === "desktop" && theme === "light") await extraDesktop(context, ctx, project);

  // A page opened straight at the hexagons, zoomed in: once idle, the map stops drawing even
  // while the app fetches the other levels in idle time (council 2, fault 1: each level handed to
  // the map there cost a redraw of every cell, seconds on software WebGL).
  {
    const b = project.bounds;
    const p3 = await context.newPage();
    try {
      await closeOpenedSection(p3, p3.goto(`${url}#level=hexagons&at=${((b[0] + b[2]) / 2).toFixed(4)},${((b[1] + b[3]) / 2).toFixed(4)}&z=8`, { waitUntil: "domcontentloaded" }));
      await p3.waitForSelector(".maplibregl-canvas", { timeout: 30000 });
      await stillness(p3, ctx, "a page opened at the hexagons, zoom 8");
    } finally {
      await p3.close();
    }
  }

  if (errors.length) fail(ctx, `console errors: ${JSON.stringify(errors.slice(0, 10))}`);
  else ok("no console errors");
  if (OFFLINE && basemap !== "loaded") fail(ctx, `offline, but the basemap status is ${basemap}; the bundled one needs no network`);
  if (elsewhere.length) fail(ctx, `the page asked hosts other than 127.0.0.1: ${JSON.stringify([...new Set(elsewhere.map((u) => new URL(u).host))])} (${elsewhere.length} requests, first ${elsewhere[0]})`);
  else ok("the page asked no host but 127.0.0.1");
  report.push({ ctx, basemap, basemapRequestFailures: basemapFailures.length, levels: levelNames, shots });
  await context.close();
}

/** Desktop light only: a made-up checks response (the real projects all pass), the two sheets at
 * 760 px, and a 320 x 200 window. */
async function extraDesktop(context, ctx, project) {
  const made = {
    source: "file", note: null,
    rows: [
      { check: "parents", measured: "0 units without exactly one parent", reference: "r", result: "pass", detail: "" },
      // As the server now writes it: its own separators and km²; a GADM name "n.a. ( 2304)" and a
      // bare 12345 that the page must show unaltered.
      { check: "coverage", measured: "states: gaps 0.0 km² (0.0000%); taluks: gaps 12,345.6 km² (0.0100%); 2 islands: n.a. ( 2304) (taluk, 'IND.1.1.1_1'), n.a. ( 1087) (taluk, 'IND.11.14.10_1'); 12345 rows", reference: "below 0.01% of 876,134.0 km²", result: "FAIL", detail: "" },
      { check: "ids_and_geometry", measured: "745 units; 0 problems", reference: "r", result: "pass", detail: "" },
      { check: "distortion", measured: "worst linear scale error 2.1%", reference: "below 2%", result: "warn", detail: "projection: +proj=laea +lat_0=30 +lon_0=69 +datum=WGS84 +units=m +no_defs" },
    ],
  };
  await context.route("**/api/checks", (route) => route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(made) }));
  const page = await context.newPage();
  try {
    await closeOpenedSection(page, page.goto(url, { waitUntil: "domcontentloaded" }));
    await page.waitForSelector(".level-btn", { timeout: 30000 });
    await idle(page, ctx);
    const chip = (await page.locator(".chip").innerText()).replace(/\s+/g, " ");
    // A FAIL is announced as the checks arrive: one sentence break, no doubled colon.
    const announced = await page.waitForFunction(() => {
      const t = document.querySelector('[role="status"][aria-live="polite"]')?.textContent ?? "";
      return t.startsWith("Frame checks") ? t : false;
    }, null, { timeout: 10000 }).then((h) => h.jsonValue(), () => null);
    if (announced !== "Frame checks finished. Coverage: FAIL, 1 more. 1 FAIL, 1 warn, 2 pass.") fail(ctx, `checks announcement ${JSON.stringify(announced)}`);
    else ok(`checks announced: "${announced}"`);
    await page.locator(".chip").click();
    await page.waitForSelector(".check");
    const got = await page.evaluate(() => ({
      order: [...document.querySelectorAll(".check h3")].map((h) => h.textContent),
      text: document.querySelector(".check-list").innerText,
      code: document.querySelector(".check .detail code")?.textContent ?? null,
    }));
    const bad = [];
    if (chip !== "Coverage: FAIL, 1 more") bad.push(`chip "${chip}"`);
    if (got.order.join(",") !== "Coverage,Distortion,Parents,IDs and geometry") bad.push(`order ${got.order}`);
    for (const w of ["12,345.6 km²", "876,134.0 km²", "n.a. ( 2304) (taluk, 'IND.1.1.1_1')", "n.a. ( 1087)", "12345 rows"]) {
      if (!got.text.includes(w)) bad.push(`"${w}" not shown as the server wrote it`);
    }
    if (!got.code?.startsWith("+proj=laea")) bad.push("PROJ string not set apart");
    if (bad.length) fail(ctx, `made-up checks: ${bad.join("; ")}: ${got.text.slice(0, 400)}`);
    else ok(`made-up checks: chip "${chip}", order ${got.order}, PROJ string in code`);
    await page.keyboard.press("Escape");

    // Decision 12: Data snaps to 420 or 720 px (its edge pressed, ArrowLeft, a drag of 90 px that snaps back, one of
    // 210 px that snaps on); Code opens at 60% of the window, with its whole-width button and no edge.
    {
      const w = () => page.evaluate(() => Math.round(document.querySelector("#section-panel").getBoundingClientRect().width));
      const drag = async (dx) => {
        const b = await page.locator(".section-resize").boundingBox();
        await page.mouse.move(b.x + b.width / 2, b.y + 300);
        await page.mouse.down();
        await page.mouse.move(b.x + b.width / 2 + dx, b.y + 300, { steps: 6 });
        await page.mouse.up();
      };
      await page.locator('.rail-item[data-section="data"]').click();
      await page.waitForSelector('#section-panel[data-section="data"]:not([hidden]) .section-resize');
      const seen = [await w()];
      await page.locator(".section-resize").click();
      seen.push(await w());
      await page.locator(".section-resize").press("ArrowLeft");
      seen.push(await w());
      await drag(90);
      seen.push(await w());
      await drag(210);
      seen.push(await w());
      await page.locator('.rail-item[data-section="code"]').click();
      await page.waitForSelector('#section-panel[data-section="code"]:not([hidden]) .section-whole', { timeout: 30000 });
      const code = await page.evaluate(() => ({ w: Math.round(document.querySelector("#section-panel").getBoundingClientRect().width),
        edge: !!document.querySelector("#section-panel .section-resize"), win: innerWidth }));
      if (seen.join() !== "420,720,420,420,720" || code.edge || Math.abs(code.w - 0.6 * code.win) > 2) fail(ctx, `the column snap: Data ${seen.join(" -> ")} px; Code ${JSON.stringify(code)}`);
      else ok(`Data snaps ${seen.join(" -> ")} px; Code opens at ${code.w} of ${code.win} px with no edge`);
      await page.locator('.rail-item[data-section="code"]').click();
      await resetSettings(page, { widths: {} });
    }

    // Council 2, item 13: below 1024 px one sheet at a time (at 760 px, opening the checks closes
    // the card); from 1024 px a card and the checks panel sit side by side without overlapping.
    // (Council 1 checked the two side by side at 760 px; that width now shows one.)
    await page.setViewportSize({ width: 760, height: 900 });
    const u = (await page.evaluate(async () => (await fetch("/api/levels/1/units")).json()))[0];
    await page.evaluate((id) => { location.hash = `level=1&unit=${encodeURIComponent(id)}`; }, u.unit_id);
    await page.waitForSelector(".card .facts", { timeout: 15000 }).catch(() => {});
    await page.locator(".chip").click();
    await page.waitForSelector("#checks-panel");
    const one = await page.evaluate(() => ({ docks: document.querySelectorAll(".dock:not(.section-panel)").length, card: !!document.querySelector(".card") }));
    if (one.docks !== 1 || one.card) fail(ctx, `at 760 px opening the checks left ${JSON.stringify(one)}; want the checks alone`);
    else ok("at 760 px opening the checks closed the card: one sheet");
    await shot(page, ctx, "760-one-sheet");
    await page.keyboard.press("Escape");
    await page.setViewportSize({ width: 1024, height: 800 });
    await page.evaluate((id) => { location.hash = `level=1&unit=${encodeURIComponent(id)}`; }, u.unit_id);
    await page.waitForSelector(".card .facts", { timeout: 15000 }).catch(() => {});
    await page.locator(".chip").click();
    await page.waitForSelector("#checks-panel");
    const l = await rect(page, ".dock-left");
    const r = await rect(page, ".dock-right");
    if (!l || !r || l.right > r.x) fail(ctx, `at 1024 px the sheets overlap or one is missing: ${JSON.stringify({ l, r })}`);
    else ok(`at 1024 px the sheets sit side by side (${Math.round(l.right)} <= ${Math.round(r.x)})`);
    await shot(page, ctx, "1024-both-sheets");

    // 320 x 200 (1280 x 800 at 400 %): the page scrolls, the map keeps a usable height.
    await page.setViewportSize({ width: 320, height: 200 });
    await page.waitForTimeout(400);
    const m = await page.evaluate(() => ({
      stage: Math.round(document.querySelector(".stage").getBoundingClientRect().height),
      sh: document.scrollingElement.scrollHeight, ch: document.scrollingElement.clientHeight,
      sw: document.scrollingElement.scrollWidth, cw: document.scrollingElement.clientWidth,
      overflowY: getComputedStyle(document.body).overflowY,
    }));
    if (m.stage < 280 || m.sh <= m.ch || m.overflowY === "hidden" || m.sw > m.cw) fail(ctx, `at 320 x 200: ${JSON.stringify(m)}`);
    else ok(`at 320 x 200 the page scrolls and the map is ${m.stage} px tall`);
    await shot(page, ctx, "320x200");
  } finally {
    await page.close();
    await context.unroute("**/api/checks");
  }

  // A level whose geometry fails: the previous level stays drawn, the failure is shown with Try
  // again, and Try again draws the level. (Every request for it fails until Try again is pressed:
  // since council 2 the level is first asked for by the idle-time prefetch, whose failure is
  // dropped, so a single failure would never reach the reader.)
  let failNext = true;
  await context.route("**/api/levels/2/geometry", (route) => {
    if (!failNext) return route.continue();
    return route.fulfill({ status: 500, contentType: "application/json", body: JSON.stringify({ detail: "made-up failure" }) });
  });
  const p2 = await context.newPage();
  try {
    await closeOpenedSection(p2, p2.goto(url, { waitUntil: "domcontentloaded" }));
    await p2.waitForSelector(".level-btn", { timeout: 30000 });
    await idle(p2, ctx);
    await p2.locator(".level-btn").nth(2).click();
    const shown = await p2.waitForSelector(".pill-error .btn", { timeout: 15000 }).then(() => true, () => false);
    const during = await mapState(p2);
    if (!shown) fail(ctx, "a failed level shows no Try again");
    else if (during.level !== 1 || during.unitFeatures === 0) fail(ctx, `while level 2 failed the map shows ${JSON.stringify({ level: during.level, units: during.unitFeatures })}, not level 1`);
    else {
      failNext = false;
      await p2.locator(".pill-error .btn").click();
      await idle(p2, ctx);
      const after = await mapState(p2);
      if (after.level !== 2 || after.unitFeatures === 0 || (await p2.locator(".pill-error").count())) fail(ctx, `Try again did not draw level 2: ${JSON.stringify({ level: after.level, units: after.unitFeatures })}`);
      else ok("a failed level kept level 1 drawn, said so with Try again, and Try again drew it");
    }
  } finally {
    await p2.close();
    await context.unroute("**/api/levels/2/geometry");
  }

  // Council 2, item 17: a request that gets no answer (the server stopped) says so, and what to
  // do, with no request path and no "Failed to fetch".
  await context.route("**/api/units/**", (route) => route.abort("connectionrefused"));
  const p3 = await context.newPage();
  try {
    await closeOpenedSection(p3, p3.goto(url, { waitUntil: "domcontentloaded" }));
    await p3.waitForSelector(".level-btn", { timeout: 30000 });
    const u = (await p3.evaluate(async () => (await fetch("/api/levels/1/units")).json()))[0];
    await p3.evaluate((id) => { location.hash = `level=1&unit=${encodeURIComponent(id)}`; }, u.unit_id);
    const text = await p3.waitForSelector(".card .failure", { timeout: 15000 }).then((h) => h.innerText(), () => null);
    const want = "The card could not be loaded: the Anora server did not answer; check that `anora open` is still running, then try again";
    if (!text || !text.includes(want) || /\/api\/|Failed to fetch/i.test(text)) fail(ctx, `network failure reads ${JSON.stringify(text)}`);
    else ok(`network failure reads "${text.replace(/\s+/g, " ")}"`);
    await shot(p3, ctx, "network-failure");
  } finally {
    await p3.close();
    await context.unroute("**/api/units/**");
  }
}

/** The renderer the page gets (set at start), and whether it is software. */
let RENDERER = "";
const SOFTWARE_RE = /swiftshader|llvmpipe|softpipe|basic render/i;

(async () => {
  // The real GPU where there is one: Rauf, 1 December 2026, decided against a software-WebGL
  // fallback (a notice instead), so software is not a path a reader is meant to take.
  // VERIFY_SOFTWARE_GL=1 runs on SwiftShader, where the hexagons take seconds per frame.
  const software = process.env.VERIFY_SOFTWARE_GL === "1";
  // The engine is VERIFY_ENGINE's (launch.cjs, which prints it and the renderer first); the GPU flags are Chromium's.
  const browser = await launch({ gpu: !software });
  RENDERER = launch.renderer;
  // Each pass changes the project (its column): without a session say how to get one, once, not in every pass.
  try { await token.session(url); } catch (e) { console.log(`FAIL ${e.message}`); await browser.close(); process.exit(1); }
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
