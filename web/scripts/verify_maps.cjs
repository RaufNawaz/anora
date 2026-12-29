// Browser check of maps for papers, against a running Anora server serving a THROWAWAY COPY of a
// project: it imports a dataset into it. VERIFY_FIXTURE names the project's fixture (web/scripts/fixture.cjs; by default
// a copy of Pakistan (OCHA), fixtures/pak-ocha.json). Never point it at projects/pak-ocha itself. Not part of the build.
//
//   node web/scripts/verify_maps.cjs <server url> <screenshot folder> [label]
//
// Playwright is not a dependency of web/: point NODE_PATH at a node_modules that has it, e.g.
//   NODE_PATH=tools/goldens/node_modules node web/scripts/verify_maps.cjs http://127.0.0.1:8791/ /tmp/shots
// The browser uses the real GPU (tools/perf/gpu_args.cjs), as verify.cjs does.
//
// Imports the fixture's map values (fixtures/test_map_values.csv for Pakistan) once through the server's API (made-up values: test_a with
// the codebook direction "higher is better", test_b "lower is better", test_c none) at the district
// level. Then at 1400x900 and 390x844 (a touch screen), light and dark: draws compare two from the
// data picker and checks its 9 classes against tertiles computed here from /api/layers (counts,
// colours from the tokens, the 3 x 3 key's counts, a unit's tertiles on its card and in the
// tooltip); copies the link (the button says "Copied") and opens it in a new page, which shows the
// same mode and columns; draws a composite and checks every unit's class against mean percentile
// ranks computed here independently, and that test_c (no direction) cannot join it; steps Back to
// compare two and Forward again; exports the figure as a PNG at 300 dpi (double column: 2100 px
// wide, a pHYs of 300 dpi, not blank, the key's nine colours below the map); on the desktop in
// light, an SVG and a PDF too (the key, the projection and the source line in them). No console
// error, no sideways scroll. Exits 1 on any failure.
const launch = require("./launch.cjs");
const token = require("./token.cjs");
//
// With "offline" as a fourth argument it checks the basemap instead (PLAN_1_0 0.3 BASEMAP, decision
// 11), on any project (it imports nothing), in light and dark, with every host but 127.0.0.1 refused:
// the default map is the bundled Natural Earth, credited in the footer (the attribution strip), and
// asks no other host; "None" in Settings draws the plain map (a faint graticule, the coast in heavier
// ink, "Basemap: none" in the footer); OpenFreeMap chosen but unreachable keeps the bundled basemap
// and says so in the footer; once its host answers (a stand-in style), choosing it again fetches it;
// with the bundled files missing the map is the plain one, "Basemap: none". Never a basemap pill. The page's
// Content-Security-Policy follows the choice (PLAN_1_0 0.3 LEDGER): no host but 127.0.0.1 in connect-src until
// OpenFreeMap is chosen, which reloads the page once with tiles.openfreemap.org allowed; Natural Earth chosen again
// takes it out of the next page's policy.
const fs = require("fs");
const path = require("path");

const [url, outDir, label = "maps", mode = ""] = process.argv.slice(2);
if (!url || !outDir) {
  console.error("usage: node verify_maps.cjs <server url> <screenshot folder> [label] [offline]");
  process.exit(2);
}
fs.mkdirSync(outDir, { recursive: true });

// The project's names come from VERIFY_FIXTURE (fixture.cjs; Pakistan's by default).
const FX = require("./fixture.cjs");
const FIXTURE = FX.map_values;
const KEY = "t_maps";
const LEVEL = FX.level;
const A = "test_a", B = "test_b", C = "test_c";
const GOOD = { [A]: true, [B]: false };
const UNIT = { name: FX.map_unit };
const BASEMAP_HOST = "tiles.openfreemap.org";
const SIZES = [{ name: "desktop", width: 1400, height: 900 }, { name: "phone", width: 390, height: 844 }];
const THEMES = ["light", "dark"];
const CONTEXT_LIMIT_MS = Number(process.env.VERIFY_CONTEXT_LIMIT_MS) || 6 * 60 * 1000;
const MODE = "\u0001";
const failures = [];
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
function within(promise, ms, what) {
  let timer;
  return Promise.race([
    promise,
    new Promise((_, reject) => { timer = setTimeout(() => reject(new Error(`timed out after ${ms / 1000} s: ${typeof what === "function" ? what() : what}`)), ms); }),
  ]).finally(() => clearTimeout(timer));
}

async function idle(page, ctx) {
  await page.waitForFunction(() => document.querySelector(".stage") && window.__anoraMapIdle, null, { timeout: 60000 })
    .catch(() => fail(ctx, "the map never appeared"));
  const loaded = await page.waitForFunction(() => !document.querySelector(".pill-loading") && !document.querySelector(".stage[data-waiting]"),
    null, { timeout: 120000 }).then(() => true, () => false);
  if (!loaded) return fail(ctx, "the pressed level still loading after 120 s");
  const drawn = await within(page.evaluate(() => Promise.race([
    window.__anoraMapIdle ? window.__anoraMapIdle() : Promise.resolve("no test hook"),
    new Promise((r) => setTimeout(() => r("not idle within 60 s"), 60000)),
  ])), 65000, "the page did not answer").catch((e) => e.message);
  if (drawn !== true) fail(ctx, `map not idle: ${drawn}`);
  await page.waitForTimeout(300);
}

// --- the statistics, computed here independently of Maps.tsx --------------------------------------

const isNum = (v) => typeof v === "number" && Number.isFinite(v);

/** The viewer's tertile cuts (a third or more zeros: zero is the low class). */
function cuts(vals) {
  const v = vals.filter(isNum).sort((a, b) => a - b);
  const pos = v.filter((x) => x > 0);
  if (v[0] === 0 && pos.length && (v.length - pos.length) / v.length >= 1 / 3) return [pos[0], pos[Math.floor(pos.length / 2)]];
  return [v[Math.floor(v.length / 3)], v[Math.floor((2 * v.length) / 3)]];
}
const third = (v, c) => (v >= c[1] ? 2 : v >= c[0] ? 1 : 0);

function expectCompare(a, b) {
  const ca = cuts(Object.values(a)), cb = cuts(Object.values(b));
  const counts = new Array(9).fill(0);
  const cls = {};
  let noData = 0;
  for (const id of Object.keys(a)) {
    if (!isNum(a[id]) || !isNum(b[id])) { noData++; continue; }
    const k = third(b[id], cb) * 3 + third(a[id], ca);
    counts[k]++;
    cls[id] = [third(a[id], ca), third(b[id], cb)];
  }
  return { counts, noData, cls, ca, cb };
}

/** Mid-rank percentile among the units with every part, turned by direction, averaged, x 100. */
function expectComposite(parts) {
  const ids = Object.keys(parts[0].vals).filter((id) => parts.every((p) => isNum(p.vals[id])));
  const score = {};
  for (const id of ids) score[id] = 0;
  for (const p of parts) {
    const sorted = ids.map((id) => p.vals[id]).sort((x, y) => x - y);
    for (const id of ids) {
      const v = p.vals[id];
      const below = sorted.filter((x) => x < v).length, same = sorted.filter((x) => x === v).length;
      const pr = ids.length > 1 ? (below + (same - 1) / 2) / (ids.length - 1) : 0.5;
      score[id] += (p.good ? pr : 1 - pr) / parts.length;
    }
  }
  for (const id of ids) score[id] *= 100;
  // Quantile classes as the single-column map draws them (a fifth each, ties kept together).
  const sorted = Object.values(score).sort((x, y) => x - y);
  const breaks = [];
  for (let i = 0; i < 5; i++) {
    const b = sorted[Math.floor((i * sorted.length) / 5)];
    if (!breaks.length || b > breaks[breaks.length - 1]) breaks.push(b);
  }
  const classOf = (v) => breaks.reduce((k, b, i) => (v >= b ? i : k), 0);
  const counts = breaks.map(() => 0);
  const cls = {};
  for (const id of ids) { cls[id] = classOf(score[id]); counts[cls[id]]++; }
  return { score, counts, cls, noData: Object.keys(parts[0].vals).length - ids.length };
}

const fmt = (v) => new Intl.NumberFormat("en-US", { maximumFractionDigits: 3 }).format(v);

// --- the dataset ---------------------------------------------------------------------------------

/** Through the server's API, from Node, before any page is open (so no page is reloaded under it). */
async function ensureDataset() {
  const text = fs.readFileSync(FIXTURE, "utf8"), key = KEY, level = LEVEL;
  const at = (p) => new URL(p, url).href;
  const H = { ...(await token(url)) };
  {
    const have = await (await fetch(at("/api/datasets"))).json();
    if (have.some((d) => d.key === key && d.layer)) return "already imported";
    const up = await (await fetch(at(`/api/datasets?filename=${encodeURIComponent(path.basename(FIXTURE))}`), { method: "POST", headers: H, body: text })).json();
    const match = await fetch(at(`/api/datasets/${key}/match`), {
      method: "POST", headers: { ...H, "Content-Type": "application/json" },
      body: JSON.stringify({ sha256: up.sha256, filename: up.filename, level, key_column: FX.key_column, by: "name",
        columns: [{ name: "test_a", direction: "higher is better" }, { name: "test_b", direction: "lower is better" }, { name: "test_c" }] }),
    }).then((r) => r.json());
    if (match.unresolved) return `match left ${match.unresolved} keys unresolved`;
    const imp = await (await fetch(at(`/api/datasets/${key}/import`), { method: "POST", headers: H })).json();
    return imp.layer ? "imported" : `import wrote no layer: ${JSON.stringify(imp.checks?.filter((c) => c.result !== "pass"))}`;
  }
}

async function shot(page, ctx, name) {
  const file = path.join(outDir, `${label}-${ctx}-${name}.png`);
  await page.screenshot({ path: file });
  console.log(`  shot ${file}`);
  return file;
}

/** The PNG's size and resolution from its bytes, and (in the page) whether it is blank and which
 * of `colours` appear below the map. */
async function readPng(page, file, colours, frameColour) {
  const b = fs.readFileSync(file);
  const sig = b.subarray(0, 8).toString("hex") === "89504e470d0a1a0a";
  const w = b.readUInt32BE(16), h = b.readUInt32BE(20);
  let dpi = null;
  for (let at = 8; at < b.length - 12;) {
    const len = b.readUInt32BE(at), type = b.toString("latin1", at + 4, at + 8);
    if (type === "pHYs") dpi = Math.round((b.readUInt32BE(at + 8) * 0.0254));
    if (type === "IDAT") break;
    at += 12 + len;
  }
  const px = await page.evaluate(async ([data, colours, frame]) => {
    const img = new Image();
    img.src = `data:image/png;base64,${data}`;
    await img.decode();
    const c = document.createElement("canvas");
    c.width = img.width;
    c.height = img.height;
    const g = c.getContext("2d");
    g.drawImage(img, 0, 0);
    const d = g.getImageData(0, 0, c.width, c.height).data;
    const at = (x, y) => (y * c.width + x) * 4;
    const bg = [d[0], d[1], d[2]];
    // The map's frame: the first row from the top, at the middle column, that is not the page.
    let distinct = new Set();
    for (let i = 0; i < d.length; i += 4 * 97) distinct.add(`${d[i] >> 3},${d[i + 1] >> 3},${d[i + 2] >> 3}`);
    const hex = (s) => [1, 3, 5].map((k) => parseInt(s.slice(k, k + 2), 16));
    // The map's bottom edge: the last row drawn across in the frame's colour (--border-strong).
    const fr = hex(frame);
    let mapBottom = 0;
    for (let y = 0; y < c.height; y++) {
      let n = 0, all = 0;
      for (let x = Math.floor(c.width / 3); x < (2 * c.width) / 3; x += 2) {
        const i = at(x, y);
        all++;
        if (Math.abs(d[i] - fr[0]) + Math.abs(d[i + 1] - fr[1]) + Math.abs(d[i + 2] - fr[2]) <= 30) n++;
      }
      if (n > all * 0.9) mapBottom = y;
    }
    const found = colours.map((col) => {
      const [r, gg, bb] = hex(col);
      for (let y = mapBottom + 1; y < c.height; y++) for (let x = 0; x < c.width; x++) {
        const i = at(x, y);
        if (Math.abs(d[i] - r) <= 2 && Math.abs(d[i + 1] - gg) <= 2 && Math.abs(d[i + 2] - bb) <= 2) return true;
      }
      return false;
    });
    let ink = 0;
    for (let y = mapBottom + 1; y < c.height; y++) for (let x = 0; x < c.width; x += 2) {
      const i = at(x, y);
      if (Math.abs(d[i] - bg[0]) + Math.abs(d[i + 1] - bg[1]) + Math.abs(d[i + 2] - bg[2]) > 60) ink++;
    }
    return { distinct: distinct.size, mapBottom, below: c.height - mapBottom, found, ink };
  }, [b.toString("base64"), colours, frameColour]);
  return { sig, w, h, dpi, ...px };
}

async function runOne(browser, size, theme) {
  const ctx = `${size.name}-${theme}`;
  console.log(`\n${ctx}`);
  const phone = size.name === "phone";
  const context = await browser.newContext({
    viewport: { width: size.width, height: size.height }, colorScheme: theme, deviceScaleFactor: 1,
    ...(phone ? { hasTouch: true, isMobile: true } : {}),
    acceptDownloads: true,
  });
  await context.grantPermissions(launch.clipboard, { origin: new URL(url).origin });   // the engine's (launch.cjs)
  const page = await context.newPage();
  const errors = [];
  const watch = (p) => {
    p.on("console", (m) => {
      if (m.type() !== "error") return;
      const where = m.location()?.url ?? "";
      if (where.includes(BASEMAP_HOST) || m.text().includes(BASEMAP_HOST)) return;
      errors.push(m.text());
    });
    p.on("pageerror", (e) => errors.push(`pageerror: ${e.message}`));
    p.on("requestfailed", (r) => { if (!r.url().includes(BASEMAP_HOST)) errors.push(`request failed: ${r.url()} ${r.failure()?.errorText}`); });
    p.on("response", (r) => { if (r.status() >= 400 && !r.url().includes(BASEMAP_HOST)) errors.push(`HTTP ${r.status()} ${r.url()}`); });
  };
  watch(page);
  const act = (locator) => (phone ? locator.tap() : locator.click());
  const state = (p = page) => p.evaluate(() => window.__anoraMapDebug.state().choropleth);
  const tokens = (prefix, n) => page.evaluate(([p, k]) => Array.from({ length: k }, (_, i) => getComputedStyle(document.documentElement).getPropertyValue(`--${p}-${i + 1}`).trim()), [prefix, n]);

  try {
    const imported = await ensureDataset();
    if (!/imported/.test(imported)) return fail(ctx, `the fixture: ${imported}`);
    ok(`fixture: ${imported}`);
    // At the fixture's level: compare two offers the columns of the level shown, and a project with columns at its
    // first level (the sample's) opens there.
    await page.goto(`${url}#level=${LEVEL}`, { waitUntil: "domcontentloaded" });
    await idle(page, ctx);
    const layer = (c) => page.evaluate(async ([k, c, l]) => (await fetch(`/api/layers/${k}/${c}?level=${l}`)).json(), [KEY, c, LEVEL]);
    const va = await layer(A), vb = await layer(B);

    // --- compare two ---------------------------------------------------------------------------
    const pick = page.locator(".data-pick select");
    await pick.selectOption(`${MODE}compare`);
    await page.waitForSelector(".legend-multi .biv-grid", { timeout: 30000 });
    // The columns chosen in the key: across test_a, up test_b.
    const axes = page.locator(".legend-multi .multi-axis select");
    await axes.nth(0).selectOption(`${KEY}\u0000${A}`);
    await axes.nth(1).selectOption(`${KEY}\u0000${B}`);
    await idle(page, ctx);
    const want = expectCompare(va, vb);
    const biv = await tokens("biv", 9);
    const checkCompare = async (p, when) => {
      const st = await state(p);
      const colours = want.counts.flatMap((n, k) => (n ? [biv[k]] : []));
      if (!st || st.palette !== "biv" || st.level !== LEVEL || JSON.stringify(st.counts) !== JSON.stringify(want.counts) || st.noData !== want.noData) {
        fail(ctx, `${when}: compare two drew ${JSON.stringify(st && { palette: st.palette, level: st.level, counts: st.counts, noData: st.noData })}; want counts ${JSON.stringify(want.counts)}, ${want.noData} without data`);
      } else if (JSON.stringify(st.colours) !== JSON.stringify(colours)) {
        fail(ctx, `${when}: compare two's colours ${JSON.stringify(st.colours)}; the tokens give ${JSON.stringify(colours)}`);
      } else ok(`${when}: compare two, 9 classes ${JSON.stringify(st.counts)} (tertiles cut at ${want.ca} and ${want.cb}), ${st.noData} hatched`);
      const cells = await p.evaluate(() => [...document.querySelectorAll(".legend-multi .biv-cell")].map((c) => [Number(c.dataset.step), Number(c.textContent.replace(/,/g, ""))]));
      const legendCounts = new Array(9).fill(null);
      for (const [s, n] of cells) legendCounts[s - 1] = n;
      if (cells.length !== 9 || JSON.stringify(legendCounts) !== JSON.stringify(want.counts)) fail(ctx, `${when}: the 3 x 3 key reads ${JSON.stringify(legendCounts)}`);
      else ok(`${when}: the 3 x 3 key's counts match`);
      const sel = await p.locator(".data-pick select").inputValue();
      if (sel !== `${MODE}compare`) fail(ctx, `${when}: the data picker reads ${JSON.stringify(sel)}`);
    };
    await checkCompare(page, "compare two");
    const hash = await page.evaluate(() => location.hash);
    if (!hash.includes(`mode=compare&cols=${KEY}:${A},${KEY}:${B}`) || !new RegExp(`(^#|&)level=${LEVEL}(&|$)`).test(hash)) fail(ctx, `the address does not keep compare two: ${hash}`);
    else ok(`the address keeps it: ${hash}`);
    const legendText = (await page.locator(".legend-multi").innerText()).replace(/\s+/g, " ");
    if (!legendText.includes("Tertiles") || !legendText.includes("test_map_values.csv") || !legendText.includes("No data")) fail(ctx, `compare key "${legendText}"`);

    // A unit's card: both values, each with its tertile.
    await page.locator("#find-input").fill(UNIT.name);
    await page.locator("#find-input").press("Enter");
    await page.waitForFunction((n) => document.querySelector(".dock-right .card h2")?.textContent === n, UNIT.name, { timeout: 30000 });
    await page.waitForSelector(".dock-right .data-value", { timeout: 10000 });
    const card = (await page.locator(".dock-right .data-value").innerText()).replace(/\s+/g, " ");
    const id = await page.evaluate(([n, l]) => fetch(`/api/levels/${l}/units`).then((r) => r.json()).then((rs) => rs.find((r) => r.name === n)?.unit_id), [UNIT.name, LEVEL]);
    const [ta, tb] = want.cls[id] ?? [];
    const words = ["low", "middle", "high"];
    const wantCard = [`${A} ${fmt(va[id])}, ${words[ta]} third`, `${B} ${fmt(vb[id])}, ${words[tb]} third`];
    if (wantCard.some((w) => !card.includes(w))) fail(ctx, `card of ${UNIT.name}: "${card}"; want ${JSON.stringify(wantCard)}`);
    else ok(`card of ${UNIT.name}: "${card}"`);
    await idle(page, ctx);
    if (!phone) {
      // The tooltip over the selected unit (the map has fitted it): both values and tertiles.
      const box = await page.locator(".stage").boundingBox();
      const dock = await page.locator(".dock-right").boundingBox();
      let tip = null;
      for (let j = 2; j < 9 && !tip; j++) {
        for (let i = 2; i < 12 && !tip; i++) {
          const x = box.x + ((dock ? dock.x - box.x : box.width) * i) / 13, y = box.y + (box.height * j) / 10;
          await page.mouse.move(x, y);
          await page.waitForTimeout(30);
          tip = await page.evaluate((n) => {
            const t = document.querySelector(".tooltip");
            return t?.querySelector(".tt-title")?.textContent === n ? t.querySelector(".tt-detail")?.textContent ?? "" : null;
          }, UNIT.name);
        }
      }
      const wantTip = `${A} ${fmt(va[id])} (${words[ta]}); ${B} ${fmt(vb[id])} (${words[tb]})`;
      if (tip !== wantTip) fail(ctx, `tooltip over ${UNIT.name}: ${JSON.stringify(tip)}; want ${JSON.stringify(wantTip)}`);
      else ok(`tooltip over ${UNIT.name}: "${tip}"`);
    }
    await act(page.locator(".dock-right .sheet-head button[aria-label^='Close']").first());
    await idle(page, ctx);
    await shot(page, ctx, "compare");

    // --- copy link, and the link reopens the same map --------------------------------------------
    await act(page.locator(".map-tool", { hasText: "Copy link" }));
    await page.waitForFunction(() => [...document.querySelectorAll(".map-tool")].some((b) => b.textContent.includes("Copied")), null, { timeout: 5000 })
      .then(() => ok("Copy link says Copied"), () => fail(ctx, "Copy link never said Copied"));
    const copied = await page.evaluate(() => navigator.clipboard.readText()).catch((e) => `clipboard: ${e.message}`);
    const here = await page.evaluate(() => location.href);
    if (copied !== here) fail(ctx, `copied ${JSON.stringify(copied)}; the address is ${here}`);
    else ok("the copied link is the address");
    const p2 = await context.newPage();
    watch(p2);
    await p2.goto(copied, { waitUntil: "domcontentloaded" });
    await idle(p2, ctx);
    await p2.waitForSelector(".legend-multi .biv-grid", { timeout: 30000 }).catch(() => {});
    await idle(p2, ctx);
    await checkCompare(p2, "the copied link opened");
    // Its requests (the other levels, fetched in idle time) finished, so none is cut off by closing.
    await p2.waitForLoadState("networkidle", { timeout: 60000 }).catch(() => {});
    await p2.close();

    // --- composite -----------------------------------------------------------------------------
    await pick.selectOption(`${MODE}composite`);
    await page.waitForSelector(".legend-multi .multi-parts", { timeout: 30000 });
    // A and B alone: a project may hold other columns with a direction at the level (the sample's welfare), which
    // the composite takes in by default.
    for (const part of await page.locator(".legend-multi .multi-part").all()) {
      const box = part.locator("input");
      const t = (await part.textContent()).trim();
      if (!t.startsWith(A) && !t.startsWith(B) && (await box.isChecked()) && (await box.isEnabled())) await act(box);
    }
    await idle(page, ctx);
    const comp = expectComposite([{ vals: va, good: GOOD[A] }, { vals: vb, good: GOOD[B] }]);
    const st = await state();
    if (!st || st.palette !== "data" || JSON.stringify(st.counts) !== JSON.stringify(comp.counts) || st.noData !== comp.noData) {
      fail(ctx, `composite drew ${JSON.stringify(st && { palette: st.palette, counts: st.counts, noData: st.noData })}; want ${JSON.stringify(comp.counts)}, ${comp.noData} without data`);
    } else ok(`composite of ${A} (higher is better) and ${B} (lower is better): classes ${JSON.stringify(st.counts)}, ${st.noData} hatched`);
    const wrong = [];
    for (const [uid, k] of Object.entries(comp.cls)) {
      const got = await page.evaluate((u) => window.__anoraMapDebug.choroplethClassOf(u), uid);
      if (got !== k) wrong.push(`${uid}: ${got} not ${k}`);
    }
    if (wrong.length) fail(ctx, `composite classes differ from the mean percentile ranks: ${wrong.join("; ")}`);
    else ok(`every unit's composite class matches the mean percentile ranks computed here (${Object.keys(comp.cls).length} units)`);
    const parts = await page.evaluate(() => [...document.querySelectorAll(".legend-multi .multi-part")].map((l) => ({ text: l.textContent.replace(/\s+/g, " ").trim(), on: l.querySelector("input").checked, off: l.querySelector("input").disabled })));
    const pc = parts.find((x) => x.text.startsWith(C));
    const pa = parts.find((x) => x.text.startsWith(A));
    if (!pc || pc.on || !pc.off || !pc.text.includes("no direction in the codebook") || !pa?.on || !pa.text.includes("higher is better")) fail(ctx, `composite parts ${JSON.stringify(parts)}`);
    else ok(`composite parts: ${parts.map((x) => `${x.text}${x.on ? " [in]" : ""}${x.off ? " [disabled]" : ""}`).join("; ")}`);
    const note = (await page.locator(".legend-multi").innerText()).replace(/\s+/g, " ");
    if (!/cannot join a composite/.test(note)) fail(ctx, "the composite's key does not say why test_c cannot join");
    // The composite of a unit on its card.
    await page.locator("#find-input").fill(UNIT.name);
    await page.locator("#find-input").press("Enter");
    await page.waitForSelector(".dock-right .data-value", { timeout: 30000 });
    const ccard = (await page.locator(".dock-right .data-value").innerText()).replace(/\s+/g, " ");
    if (!ccard.includes(`Composite ${fmt(comp.score[id])}`)) fail(ctx, `composite card "${ccard}"; want ${fmt(comp.score[id])}`);
    else ok(`composite card of ${UNIT.name}: "${ccard}"`);
    await act(page.locator(".dock-right .sheet-head button[aria-label^='Close']").first());
    await idle(page, ctx);
    const chash = await page.evaluate(() => location.hash);
    if (!chash.includes(`mode=composite&cols=${KEY}:${A},${KEY}:${B}`)) fail(ctx, `the address does not keep the composite: ${chash}`);
    await shot(page, ctx, "composite");

    // --- Back and Forward step through the modes -------------------------------------------------
    const backTo = async (dir, wantMode) => {
      for (let i = 0; i < 6; i++) {
        const h = await page.evaluate(() => location.hash);
        if (h.includes(`mode=${wantMode}`)) break;
        if (dir === "back") await page.goBack(); else await page.goForward();
        await page.waitForTimeout(400);
      }
      await idle(page, ctx);
      const s = await state();
      const h = await page.evaluate(() => location.hash);
      const palette = wantMode === "compare" ? "biv" : "data";
      if (!h.includes(`mode=${wantMode}`) || s?.palette !== palette) fail(ctx, `${dir}: address ${h}, palette ${s?.palette}`);
      else ok(`${dir === "back" ? "Back" : "Forward"} shows ${wantMode === "compare" ? "compare two" : "the composite"} again`);
    };
    await backTo("back", "compare");
    await backTo("forward", "composite");

    const scroll = await page.evaluate(() => ({ sw: document.scrollingElement.scrollWidth, cw: document.scrollingElement.clientWidth }));
    if (scroll.sw > scroll.cw) fail(ctx, `the page scrolls sideways: ${JSON.stringify(scroll)}`);

    // --- the figure ----------------------------------------------------------------------------
    await pick.selectOption(`${MODE}compare`);
    await page.waitForSelector(".legend-multi .biv-grid", { timeout: 30000 });
    await axes.nth(0).selectOption(`${KEY}\u0000${A}`);     // compare two's first two columns may be another's
    await axes.nth(1).selectOption(`${KEY}\u0000${B}`);
    await idle(page, ctx);
    // The whole study area in view (the figure is drawn from the view's bounds); an address without the map's fields
    // keeps compare two drawn.
    const whole = await studyView(page);
    await page.evaluate((h) => { location.hash = h; }, whole);
    console.log(`  (the figure's view: ${whole})`);
    await idle(page, ctx);
    if ((await state())?.palette !== "biv") fail(ctx, "a link without the map's fields dropped compare two");
    const save = async (format) => {
      if (!(await page.locator("#figure-panel").count())) await act(page.locator(".map-tool", { hasText: "Figure" }));
      await page.waitForSelector("#figure-panel .figure-form");
      await act(page.locator(`#figure-panel input[name=fig-format][value=${format}]`));
      await act(page.locator("#figure-panel input[name=fig-size][value=double]"));
      if (format === "png") await act(page.locator("#figure-panel input[name=fig-dpi][value='300']"));
      const [dl] = await Promise.all([page.waitForEvent("download", { timeout: 90000 }), act(page.locator("#figure-panel .figure-go"))]);
      const file = path.join(outDir, `${label}-${ctx}-figure.${format}`);
      await dl.saveAs(file);
      return file;
    };
    const png = await save("png");
    const pi = await readPng(page, png, biv, (await page.evaluate(() => getComputedStyle(document.documentElement).getPropertyValue("--border-strong").trim())));
    if (!pi.sig || pi.w !== 2100 || pi.dpi !== 300) fail(ctx, `PNG ${pi.w} x ${pi.h}, ${pi.dpi} dpi; want 2100 px wide at 300 dpi`);
    else ok(`PNG ${pi.w} x ${pi.h} px, pHYs ${pi.dpi} dpi: ${png}`);
    if (!pi.mapBottom || pi.below < 100) fail(ctx, `the PNG's map frame not found (bottom row ${pi.mapBottom})`);
    else if (pi.distinct < 40) fail(ctx, `the PNG looks blank: ${pi.distinct} distinct colours`);
    else if (pi.found.some((f) => !f) || pi.ink < 2000) fail(ctx, `the PNG's key: colours found below the map ${JSON.stringify(pi.found)}, ${pi.ink} ink pixels (map ends at row ${pi.mapBottom})`);
    else ok(`the PNG is not blank (${pi.distinct} colours) and its key below the map (${pi.below} rows) holds all nine classes' colours`);
    await shot(page, ctx, "figure-sheet");
    if (!phone && theme === "light") {
      const svg = fs.readFileSync(await save("svg"), "utf8");
      const paths = (svg.match(/<path /g) ?? []).length;
      const need = ["Web Mercator", "Boundaries:", path.basename(FIXTURE), A, B, "Tertiles"];
      if (!svg.startsWith("<?xml") || paths < FX.figure_min || need.some((t) => !svg.includes(t))) fail(ctx, `SVG: ${paths} paths; lacks ${JSON.stringify(need.filter((t) => !svg.includes(t)))}`);
      else ok(`SVG: ${paths} paths, the key, the projection and the source line`);
      const pdf = fs.readFileSync(await save("pdf")).toString("latin1");
      const pneed = ["%PDF-1.4", "/Helvetica", "Web Mercator", "Boundaries:", path.basename(FIXTURE), "%%EOF"];
      // Closed rings (" h"): the units' outlines and fills, the key's swatches.
      const rings = (pdf.match(/ h\n/g) ?? []).length;
      if (pneed.some((t) => !pdf.includes(t)) || rings < FX.figure_min) fail(ctx, `PDF: ${rings} closed rings; lacks ${JSON.stringify(pneed.filter((t) => !pdf.includes(t)))}`);
      else ok(`PDF: ${(pdf.length / 1024).toFixed(0)} KB, ${rings} closed rings, the key, the projection and the source line`);
    }
  } finally {
    if (errors.length) fail(ctx, `console errors: ${JSON.stringify(errors.slice(0, 10))}`);
    else ok("no console errors");
    await context.close();
  }
}

/** The address that puts the fixture's whole level in the map's view: the centre and the zoom that fit the level's
 * outline (its geometry's bounds, Web Mercator, 512-px tiles) into the map's canvas with a tenth to spare. */
async function studyView(page) {
  return page.evaluate(async (level) => {
    const g = await (await fetch(`/api/levels/${level}/geometry`)).json();
    let [w, s, e, n] = [180, 90, -180, -90];
    const walk = (c) => {
      if (typeof c[0] === "number") { w = Math.min(w, c[0]); e = Math.max(e, c[0]); s = Math.min(s, c[1]); n = Math.max(n, c[1]); } else c.forEach(walk);
    };
    for (const f of g.features) if (f.geometry) walk(f.geometry.coordinates);
    const y = (lat) => Math.log(Math.tan(Math.PI / 4 + (lat * Math.PI) / 360));     // Mercator, radians
    const lat = (v) => (Math.atan(Math.exp(v)) * 360) / Math.PI - 90;
    const box = document.querySelector(".maplibregl-canvas").getBoundingClientRect();
    const zx = Math.log2((box.width * 360) / (512 * (e - w) * 1.1));
    const zy = Math.log2((box.height * 2 * Math.PI) / (512 * (y(n) - y(s)) * 1.1));
    const z = Math.min(zx, zy);
    return `level=${level}&at=${((w + e) / 2).toFixed(4)},${lat((y(s) + y(n)) / 2).toFixed(4)}&z=${(Math.floor(z * 100) / 100).toFixed(2)}`;
  }, LEVEL);
}

// --- offline: the basemap (PLAN_1_0 0.3 BASEMAP) ---------------------------------------------------

/** A stand-in for OpenFreeMap's style, served in place of its host once it "answers". */
const STAND_IN_STYLE = {
  version: 8,
  sources: { openmaptiles: { type: "geojson", attribution: "OpenFreeMap © OpenMapTiles Data from OpenStreetMap",
    data: { type: "Feature", properties: {}, geometry: { type: "Polygon", coordinates: [[[-180, -80], [180, -80], [180, 80], [-180, 80], [-180, -80]]] } } } },
  layers: [{ id: "background", type: "background", paint: { "background-color": "#ffffff" } },
    { id: "water", type: "fill", source: "openmaptiles", paint: { "fill-color": "#0000ff" } }],
};

async function offlineOne(browser, theme) {
  const ctx = `offline-${theme}`;
  console.log(`\n${ctx}`);
  const context = await browser.newContext({ viewport: { width: 1400, height: 900 }, colorScheme: theme, deviceScaleFactor: 1 });
  const elsewhere = [];
  const errors = [];
  let hostAnswers = false;
  let missingFiles = false;
  context.on("request", (r) => {
    const u = new URL(r.url());
    if (/^(https?|wss?):$/.test(u.protocol) && u.hostname !== "127.0.0.1") elsewhere.push(r.url());
  });
  // No network: every host but 127.0.0.1 is refused; OpenFreeMap's answers with a stand-in only once allowed.
  await context.route((u) => u.hostname !== "127.0.0.1" && /^https?:$/.test(u.protocol), (route) => (
    hostAnswers && new URL(route.request().url()).hostname === BASEMAP_HOST ? route.fulfill({ json: STAND_IN_STYLE }) : route.abort("internetdisconnected")));
  await context.route((u) => u.hostname === "127.0.0.1" && u.pathname.includes("/basemap/"), (route) => (
    missingFiles ? route.fulfill({ status: 404, body: "not here" }) : route.continue()));
  const page = await context.newPage();
  page.on("console", (m) => {
    if (m.type() !== "error") return;
    const t = m.text();
    if (/internetdisconnected|ERR_INTERNET_DISCONNECTED|Failed to fetch|404/.test(t) || t.includes(BASEMAP_HOST)) return;
    errors.push(t);
  });
  page.on("pageerror", (e) => errors.push(`pageerror: ${e.message}`));
  const read = () => page.evaluate(() => {
    const st = window.__anoraMapDebug?.state();
    return {
      status: document.documentElement.dataset.basemap ?? null,
      kind: st?.basemap?.kind ?? null,
      footer: document.querySelector(".maplibregl-ctrl-attrib-inner")?.textContent ?? null,
      pills: [...document.querySelectorAll(".pill")].map((e) => e.textContent).filter((t) => /basemap|openfreemap/i.test(t)),
      plain: st?.plainPaint ?? null,
      line: getComputedStyle(document.documentElement).getPropertyValue("--map-line").trim(),
    };
  });
  /** Waits until the basemap is `kind` with status `status`, then checks the footer and that no pill speaks of it. */
  const expect = async (when, kind, status, footer) => {
    const got = await page.waitForFunction(([k, s]) => {
      const st = window.__anoraMapDebug?.state();
      return st?.basemap?.kind === k && document.documentElement.dataset.basemap === s;
    }, [kind, status], { timeout: 20000 }).then(() => true, () => false);
    await page.waitForTimeout(300);
    const r = await read();
    if (!got) fail(ctx, `${when}: the basemap is ${r.kind}, ${r.status}; want ${kind}, ${status}`);
    else ok(`${when}: the basemap is ${kind}, ${status}`);
    if (!(r.footer ?? "").includes(footer)) fail(ctx, `${when}: the footer should read "${footer}"; it reads ${JSON.stringify(r.footer)}`);
    else ok(`${when}: the footer reads ${JSON.stringify(r.footer)}`);
    if (r.pills.length) fail(ctx, `${when}: a basemap pill: ${JSON.stringify(r.pills)}`);
    else ok(`${when}: no basemap pill`);
    return r;
  };
  const choose = async (words) => {
    if (!(await page.getByRole("radio", { name: words }).count())) await page.locator(".rail button, .rail a", { hasText: "Settings" }).first().click();
    await page.getByRole("radio", { name: words }).check();
  };
  /** The plain map: a faint graticule and the coast in heavier ink, both in --map-line; with the
   * bundled files missing, no coast drawn and none credited. */
  const plainDesigned = (when, r) => {
    const g = r.plain?.["anora-graticule"], c = r.plain?.["anora-coast"];
    if (!g || (!missingFiles && !c)) return fail(ctx, `${when}: the plain map lacks its graticule or coast: ${JSON.stringify(r.plain)}`);
    if (missingFiles && (c || /Natural Earth/.test(r.footer ?? ""))) return fail(ctx, `${when}: a coast drawn or credited from files that could not be read`);
    if (g.color !== r.line || g.opacity > 0.25 || (c && (c.color !== r.line || !(c.width > g.width) || !(c.opacity > g.opacity)))) {
      return fail(ctx, `${when}: the graticule should be faint and the coast heavier, both in --map-line (${r.line}): ${JSON.stringify(r.plain)}`);
    }
    ok(`${when}: a faint graticule (${g.width} px at ${g.opacity})${c ? ` and the coast in heavier ink (${c.width} px at ${c.opacity})` : ", no coast to draw"}`);
  };

  try {
    await page.goto(url, { waitUntil: "domcontentloaded" });
    await idle(page, ctx);
    await expect("on load", "bundled", "loaded", "Natural Earth");
    if (elsewhere.length) fail(ctx, `on load the page asked other hosts: ${JSON.stringify(elsewhere.slice(0, 5))}`);
    else ok("on load the page asked no host but 127.0.0.1");
    await shot(page, ctx, "bundled");

    await choose(/^None/);
    plainDesigned("None chosen", await expect("None chosen", "plain", "loaded", "Basemap: none"));
    await shot(page, ctx, "plain");
    if (elsewhere.length) fail(ctx, `before OpenFreeMap was chosen the page asked other hosts: ${JSON.stringify(elsewhere.slice(0, 5))}`);
    else ok("before OpenFreeMap was chosen the page asked no host but 127.0.0.1");

    const policy = async () => (await page.request.get(url)).headers()["content-security-policy"] ?? "";
    const allows = (p) => / connect-src [^;]*https:\/\/tiles\.openfreemap\.org/.test(` ${p}`) && /img-src [^;]*https:\/\/tiles\.openfreemap\.org/.test(p);
    if (!(await policy()).includes("connect-src 'self';") || allows(await policy())) fail(ctx, `before OpenFreeMap was chosen the policy allows another host: ${await policy()}`);
    else ok("before OpenFreeMap was chosen the policy's connect-src is 'self' alone");
    const reloaded = page.waitForEvent("load", { timeout: 15000 }).then(() => true, () => false);
    await choose(/^OpenFreeMap/);
    if (!(await reloaded)) fail(ctx, "choosing OpenFreeMap did not reload the page, so its policy cannot allow the host");
    else ok("choosing OpenFreeMap reloaded the page once");
    await idle(page, ctx);
    if (!allows(await policy())) fail(ctx, `OpenFreeMap chosen, but the policy does not allow its host: ${await policy()}`);
    else ok("OpenFreeMap chosen: the policy allows tiles.openfreemap.org in connect-src and img-src");
    await expect("OpenFreeMap chosen, its host refused", "bundled", "fallback", "OpenFreeMap could not be reached");
    const other = elsewhere.filter((u) => new URL(u).hostname !== BASEMAP_HOST);
    if (other.length) fail(ctx, `hosts other than the chosen ${BASEMAP_HOST}: ${JSON.stringify(other.slice(0, 5))}`);
    else ok(`OpenFreeMap chosen: only ${BASEMAP_HOST} was asked`);

    // Its host answers now: choosing it again must ask again (not keep the failure).
    hostAnswers = true;
    await choose(/^Natural Earth/);
    await expect("Natural Earth chosen again", "bundled", "loaded", "Natural Earth");
    const before = elsewhere.length;
    await choose(/^OpenFreeMap/);
    await expect("OpenFreeMap chosen again, its host answering", "style", "loaded", "OpenFreeMap");
    if (elsewhere.length === before) fail(ctx, "choosing OpenFreeMap again did not ask its host again");
    else ok(`choosing OpenFreeMap again asked its host again (${elsewhere.length - before} request(s))`);

    // The bundled files missing: the plain map, not a pill.
    hostAnswers = false;
    missingFiles = true;
    await choose(/^Natural Earth/);
    await page.waitForTimeout(500);              // the choice reaches the server before the page is asked again
    await page.reload({ waitUntil: "domcontentloaded" });
    await idle(page, ctx);
    if (allows(await policy()) || !(await policy()).includes("connect-src 'self';")) fail(ctx, `Natural Earth chosen again, but the policy still allows another host: ${await policy()}`);
    else ok("Natural Earth chosen again: the next page's policy allows no host but 127.0.0.1");
    plainDesigned("the bundled files missing", await expect("the bundled files missing", "plain", "unavailable", "Basemap: none"));
  } finally {
    if (errors.length) fail(ctx, `console errors: ${JSON.stringify(errors.slice(0, 10))}`);
    else ok("no console errors");
    await context.close();
  }
}

(async () => {
  const browser = await launch({ gpu: true });
  try {
    if (mode === "offline") {
      for (const theme of THEMES) {
        await within(offlineOne(browser, theme), CONTEXT_LIMIT_MS, () => `offline-${theme}, last step: ${lastStep}`).catch((e) => fail(`offline-${theme}`, e.message.split("\n")[0]));
      }
    }
    contexts: for (const size of mode === "offline" ? [] : SIZES) {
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
  console.log(`\n${failures.length ? `${failures.length} FAILURE(S)` : "all passed"}; screenshots in ${outDir}`);
  for (const f of failures) console.log(`  ${f}`);
  process.exit(failures.length ? 1 : 0);
})();
