// What the user sees during a theme switch, at load, and on cached level switches (real GPU).
// node gaps.cjs <url> <outprefix>
const { chromium } = require("playwright");
const [url, out] = process.argv.slice(2);
const HARD = setTimeout(() => { console.log("HARD TIMEOUT"); process.exit(3); }, 200000);

(async () => {
  const browser = await chromium.launch({ args: ["--use-angle=metal", "--enable-gpu", "--ignore-gpu-blocklist"] });
  const ctx = await browser.newContext({ viewport: { width: 1400, height: 900 }, colorScheme: "light" });
  const page = await ctx.newPage();
  await page.addInitScript(() => {
    window.__lt = [];
    new PerformanceObserver((l) => { for (const e of l.getEntries()) window.__lt.push(Math.round(e.duration)); }).observe({ type: "longtask", buffered: true });
    // record every Loading pill: when it appeared and for how long
    window.__pills = [];
    const seen = new Map();
    new MutationObserver(() => {
      const el = document.querySelector(".pill-loading");
      const now = performance.now();
      if (el && !seen.has("p")) seen.set("p", now);
      if (!el && seen.has("p")) { window.__pills.push(Math.round(now - seen.get("p"))); seen.delete("p"); }
    }).observe(document, { subtree: true, childList: true });
  });
  // Load filmstrip: is the frame's outline layer present and is there a frame feature at the centre?
  const t0 = Date.now();
  await page.goto(url, { waitUntil: "domcontentloaded" });
  const strip = [];
  for (let i = 0; i < 40; i++) {
    const s = await page.evaluate(() => {
      const d = window.__anoraMapDebug;
      if (!d) return "no map";
      const st = d.state();
      const ids = st.layers.map((l) => l.id);
      const base = ids.filter((x) => !x.startsWith("anora") && x !== "plain").length;
      const c = document.querySelector(".map").getBoundingClientRect();
      const hit = d.inside([[c.width / 2, c.height / 2]])[0];
      return `base layers ${base}, frame layers ${ids.filter((x) => x.startsWith("anora-")).length}, frame under centre ${hit}, pill ${!!document.querySelector(".pill-loading")}`;
    }).catch((e) => "err " + e.message);
    const t = Date.now() - t0;
    if (!strip.length || strip[strip.length - 1][1] !== s) strip.push([t, s]);
    if (i === 3 || i === 8) await page.screenshot({ path: `${out}-load-${t}ms.png` });
    await page.waitForTimeout(60);
  }
  console.log("load filmstrip (first time each state was seen):");
  for (const [t, s] of strip) console.log(`  ${String(t).padStart(5)} ms  ${s}`);
  await page.evaluate(() => window.__anoraMapIdle());

  // Theme switch at the finest level: how long is the frame missing?
  const btns = page.locator(".level-btn");
  const n = await btns.count();
  await btns.nth(n - 2).click();
  await page.waitForFunction(() => !document.querySelector(".pill-loading"), null, { timeout: 60000 });
  await page.evaluate(() => window.__anoraMapIdle());
  for (const which of ["first switch to dark (style fetched)", "back to light (cached)", "dark again (cached)"]) {
    const res = await page.evaluate(async () => {
      const d = window.__anoraMapDebug;
      const c = document.querySelector(".map").getBoundingClientRect();
      const probe = [[c.width / 2, c.height / 2]];
      const t0 = performance.now();
      document.querySelector(".icon-btn").click();
      let gone = null, back = null, chromeFlip = null;
      const theme0 = getComputedStyle(document.body).backgroundColor;
      while (performance.now() - t0 < 8000) {
        await new Promise((r) => requestAnimationFrame(r));
        const t = performance.now() - t0;
        if (chromeFlip === null && getComputedStyle(document.body).backgroundColor !== theme0) chromeFlip = t;
        const hit = d.inside(probe)[0];
        if (!hit && gone === null) gone = t;
        if (hit && gone !== null) { back = t; break; }
        if (gone === null && t > 3000) break;
      }
      return { chromeFlip: chromeFlip && Math.round(chromeFlip), gone: gone && Math.round(gone), back: back && Math.round(back) };
    });
    console.log(`theme ${which}: chrome changed at ${res.chromeFlip} ms; frame gone at ${res.gone} ms, back at ${res.back} ms`);
    await page.evaluate(() => window.__anoraMapIdle());
  }

  // Cached level switches: does the Loading pill flash?
  await page.evaluate(() => { window.__pills = []; window.__lt = []; });
  for (let i = 0; i < n - 1; i++) {
    await btns.nth(i).click();
    await page.waitForTimeout(250);
  }
  console.log("cached level switches: Loading pill shown for (ms):", JSON.stringify(await page.evaluate(() => window.__pills)));

  // Hexagons: first open and return
  for (const which of ["hexagons first open", "level 1", "hexagons again"]) {
    await page.evaluate(() => { window.__lt = []; });
    const a = Date.now();
    await (which === "level 1" ? btns.nth(1) : btns.nth(n - 1)).click();
    await page.waitForFunction(() => !document.querySelector(".pill-loading"), null, { timeout: 60000 });
    const r = Date.now() - a;
    await page.evaluate(() => window.__anoraMapIdle());
    console.log(`${which}: data ready ${r} ms, idle ${Date.now() - a} ms, long tasks ${JSON.stringify(await page.evaluate(() => window.__lt))}`);
  }
  const st = await page.evaluate(() => window.__anoraMapDebug.state());
  console.log("cells drawn at zoom", st.zoom.toFixed(2), "cell px", st.cellWidthPx.toFixed(1));
  await browser.close();
  clearTimeout(HARD);
})().catch((e) => { console.error(e); process.exit(1); });
