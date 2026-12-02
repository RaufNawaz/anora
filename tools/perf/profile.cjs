// CPU-profile the page load and the first Hexagons open, with a real GPU (ANGLE: Metal on macOS, Direct3D 11 on Windows).
// node profile.cjs <url> <outprefix>
const { chromium } = require("playwright");
const fs = require("fs");
const [url, out] = process.argv.slice(2);
setTimeout(() => { console.log("HARD TIMEOUT"); process.exit(3); }, 200000);

function summarise(profile, label) {
  const byId = new Map(profile.nodes.map((n) => [n.id, n]));
  const self = new Map();
  const dt = profile.timeDeltas;
  for (let i = 0; i < profile.samples.length; i++) {
    const n = byId.get(profile.samples[i]);
    const cf = n.callFrame;
    const file = (cf.url || "").split("/").pop();
    const key = `${cf.functionName || "(anon)"} @ ${file}:${cf.lineNumber}`;
    self.set(key, (self.get(key) || 0) + (dt[i] || 0) / 1000);
  }
  // group by file too
  const byFile = new Map();
  for (const [k, v] of self) { const f = k.split(" @ ")[1].split(":")[0] || "(native)"; byFile.set(f, (byFile.get(f) || 0) + v); }
  const total = [...self.values()].reduce((a, b) => a + b, 0);
  console.log(`\n== ${label}: sampled ${Math.round(total)} ms`);
  console.log("by file:", [...byFile].sort((a, b) => b[1] - a[1]).slice(0, 8).map(([f, v]) => `${f}=${Math.round(v)}`).join("  "));
  for (const [k, v] of [...self].sort((a, b) => b[1] - a[1]).slice(0, 18)) console.log(`  ${Math.round(v).toString().padStart(5)} ms  ${k}`);
}

(async () => {
  const browser = await chromium.launch({ args: require("./gpu_args.cjs") });
  const ctx = await browser.newContext({ viewport: { width: 1400, height: 900 }, colorScheme: "light" });
  const page = await ctx.newPage();
  await page.addInitScript(() => {
    window.__lt = [];
    new PerformanceObserver((l) => { for (const e of l.getEntries()) window.__lt.push(Math.round(e.duration)); }).observe({ type: "longtask", buffered: true });
  });
  const cdp = await ctx.newCDPSession(page);
  await cdp.send("Profiler.enable");
  await cdp.send("Profiler.setSamplingInterval", { interval: 200 });
  await cdp.send("Profiler.start");
  const t0 = Date.now();
  await page.goto(url, { waitUntil: "domcontentloaded" });
  await page.waitForFunction(() => typeof window.__anoraMapIdle === "function", null, { timeout: 60000 });
  await page.waitForFunction(() => !document.querySelector(".pill-loading"), null, { timeout: 60000 });
  const tData = Date.now() - t0;
  await page.evaluate(() => window.__anoraMapIdle());
  const tIdle = Date.now() - t0;
  let { profile } = await cdp.send("Profiler.stop");
  console.log(`load: first level's data in ${tData} ms, idle ${tIdle} ms, long tasks ${JSON.stringify(await page.evaluate(() => window.__lt))}`);
  summarise(profile, "load");
  fs.writeFileSync(out + "-load.cpuprofile", JSON.stringify(profile));

  await page.evaluate(() => { window.__lt = []; });
  await cdp.send("Profiler.start");
  const a = Date.now();
  await page.locator(".level-btn").last().click();
  await page.waitForFunction(() => !document.querySelector(".pill-loading"), null, { timeout: 60000 });
  const r1 = Date.now() - a;
  await page.evaluate(() => window.__anoraMapIdle());
  const r2 = Date.now() - a;
  ({ profile } = await cdp.send("Profiler.stop"));
  console.log(`\nhexagons first open: grid data in ${r1} ms, idle ${r2} ms, long tasks ${JSON.stringify(await page.evaluate(() => window.__lt))}`);
  summarise(profile, "hexagons open");
  fs.writeFileSync(out + "-hex.cpuprofile", JSON.stringify(profile));

  // zoom until outlines switch on: measure each zoom step's long tasks
  const box = await page.locator(".map canvas").first().boundingBox();
  await page.mouse.move(box.x + box.width / 2, box.y + box.height / 2);
  for (let k = 0; k < 4; k++) {
    await page.evaluate(() => { window.__lt = []; });
    if (k === 0) await cdp.send("Profiler.start");             // the first step draws the cells
    await page.mouse.wheel(0, -300);
    await page.waitForTimeout(700);
    await page.evaluate(() => window.__anoraMapIdle());
    const st = await page.evaluate(() => window.__anoraMapDebug.state());
    console.log(`zoom ${st.zoom.toFixed(2)} cell ${st.cellWidthPx.toFixed(1)} px: long tasks ${JSON.stringify(await page.evaluate(() => window.__lt))}`);
    if (k === 0) summarise((await cdp.send("Profiler.stop")).profile, "first zoom-in");
  }
  // theme toggle on hexagons: filmstrip-ish check — is the frame on screen 50/150/300 ms after?
  await page.evaluate(() => { window.__lt = []; });
  await cdp.send("Profiler.start");
  const b = Date.now();
  await page.locator(".icon-btn").click();
  for (const ms of [60, 200, 400]) {
    await page.waitForTimeout(Math.max(0, ms - (Date.now() - b)));
    await page.screenshot({ path: `${out}-theme-${ms}ms.png` });
  }
  await page.evaluate(() => window.__anoraMapIdle());
  ({ profile } = await cdp.send("Profiler.stop"));
  console.log(`\ntheme toggle on hexagons: idle ${Date.now() - b} ms, long tasks ${JSON.stringify(await page.evaluate(() => window.__lt))}`);
  summarise(profile, "theme toggle");
  await browser.close();
})().catch((e) => { console.error(e); process.exit(1); });
