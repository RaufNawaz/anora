// Hexagon tap on a phone (390x844, touch): each tap's time until the map is idle and whether it
// zoomed in or opened the card; then a desktop click on a hexagon to its card.
// node tap.cjs <url>          (GPU=1 for the real GPU, else Chromium's default, SwiftShader headless)
const { chromium } = require("playwright");
const [url] = process.argv.slice(2);
const HARD = setTimeout(() => { console.log("HARD TIMEOUT"); process.exit(3); }, 300000);

const settle = (page) => page.waitForFunction(() => !document.querySelector(".pill-loading") && !document.querySelector(".stage[data-waiting]"), null, { timeout: 120000 })
  .then(() => page.evaluate(() => window.__anoraMapIdle()));

async function run(browser, phone) {
  const ctx = await browser.newContext({ viewport: phone ? { width: 390, height: 844 } : { width: 1400, height: 900 },
    deviceScaleFactor: 1, ...(phone ? { hasTouch: true, isMobile: true } : {}) });
  const page = await ctx.newPage();
  await page.goto(url, { waitUntil: "domcontentloaded" });
  await page.waitForFunction(() => typeof window.__anoraMapIdle === "function", null, { timeout: 60000 });
  await settle(page);
  const btn = page.locator(".level-btn").last();
  await (phone ? btn.tap() : btn.click());
  await settle(page);
  const box = await page.locator(".maplibregl-canvas").boundingBox();
  const x = box.x + box.width / 2, y = box.y + box.height / 2;
  const card = () => page.evaluate(() => /^Hexagon/.test(document.querySelector(".dock-right .card .kicker")?.textContent ?? "")
    || !!new URLSearchParams(location.hash.slice(1)).get("cell"));
  for (let k = 1; k <= 5; k++) {
    const z0 = await page.evaluate(() => window.__anoraMapDebug.state().zoom);
    const t0 = Date.now();
    if (phone) await page.touchscreen.tap(x, y); else await page.mouse.click(x, y);
    // the card (a selection) or a zoom of more than 1.5 levels, whichever comes first
    await page.waitForFunction((z) => !!new URLSearchParams(location.hash.slice(1)).get("cell")
      || window.__anoraMapDebug.state().zoom > z + 1.5, z0, { timeout: 60000 }).catch(() => {});
    const tSeen = Date.now() - t0;
    await settle(page);
    const tIdle = Date.now() - t0;
    const z1 = await page.evaluate(() => window.__anoraMapDebug.state().zoom);
    const selected = await card();
    console.log(`${phone ? "phone tap" : "desktop click"} ${k} at the hexagons: ${selected ? "selected" : `zoomed ${z0.toFixed(2)} -> ${z1.toFixed(2)}`} after ${tSeen} ms, map idle after ${tIdle} ms`);
    if (selected) break;
  }
  await ctx.close();
}

(async () => {
  const browser = await chromium.launch({ args: process.env.GPU ? require("./gpu_args.cjs") : [] });
  const p = await browser.newPage();
  console.log("renderer:", await p.evaluate(() => {
    const gl = document.createElement("canvas").getContext("webgl2");
    const ext = gl && gl.getExtension("WEBGL_debug_renderer_info");
    return gl ? gl.getParameter(ext ? ext.UNMASKED_RENDERER_WEBGL : gl.RENDERER) : "no webgl2";
  }));
  await p.close();
  await run(browser, true);
  await run(browser, false);
  await browser.close();
  clearTimeout(HARD);
})().catch((e) => { console.error(e); process.exit(1); });
