// Seat 1 perf measurements. node measure.cjs <url> <width> <height> <theme>
const { chromium } = require("playwright");
const [url, W = "1400", H = "900", theme = "light", reduced = ""] = process.argv.slice(2);
console.log('GPU', !!process.env.GPU);
const HARD = setTimeout(() => { console.log("HARD TIMEOUT"); process.exit(3); }, 240000);

(async () => {
  const browser = await chromium.launch({ args: process.env.GPU ? require("./gpu_args.cjs") : [] });
  const ctx = await browser.newContext({ viewport: { width: +W, height: +H }, colorScheme: theme, reducedMotion: reduced ? "reduce" : "no-preference" });
  const page = await ctx.newPage();
  await page.addInitScript(() => {
    window.__lt = [];
    try {
      new PerformanceObserver((l) => { for (const e of l.getEntries()) window.__lt.push({ s: e.startTime, d: e.duration }); })
        .observe({ type: "longtask", buffered: true });
    } catch {}
  });
  const reqs = [];
  page.on("request", (r) => reqs.push({ url: r.url(), t: Date.now() }));
  const fin = {};
  page.on("requestfinished", (r) => { fin[r.url()] = Date.now(); });
  const t0 = Date.now();
  await page.goto(url, { waitUntil: "domcontentloaded" });
  const tDcl = Date.now() - t0;
  await page.waitForFunction(() => typeof window.__anoraMapIdle === "function", null, { timeout: 60000 });
  const tHook = Date.now() - t0;
  await page.evaluate(() => window.__anoraMapIdle());
  const tIdle = Date.now() - t0;
  const interesting = reqs.filter((r) => /\/api\/|assets|openfreemap.*styles/.test(r.url))
    .map((r) => `${(r.t - t0).toString().padStart(5)}→${fin[r.url] ? (fin[r.url] - t0).toString().padStart(5) : "  ?  "} ${r.url.replace(/^https?:\/\/[^/]+/, "")}`);
  console.log(`load: DCL ${tDcl} ms, app mounted map ${tHook} ms, first frame idle ${tIdle} ms`);
  console.log(interesting.join("\n"));
  const nav = await page.evaluate(() => {
    const n = performance.getEntriesByType("navigation")[0];
    const fcp = performance.getEntriesByName("first-contentful-paint")[0];
    return { fcp: fcp && Math.round(fcp.startTime), lts: window.__lt.map((x) => Math.round(x.d)) };
  });
  console.log("FCP", nav.fcp, "long tasks during load (ms):", nav.lts.join(","));

  async function step(name, fn) {
    // Only long tasks that start during this step count (one still running from before is not its).
    const since = await page.evaluate(() => { window.__lt = []; return performance.now(); });
    const a = Date.now();
    await fn();
    const clicked = Date.now() - a;
    await page.waitForFunction(() => !document.querySelector(".pill-loading"), null, { timeout: 60000 });
    const ready = Date.now() - a;
    await page.evaluate(() => window.__anoraMapIdle());
    const idle = Date.now() - a;
    const lts = await page.evaluate((t) => window.__lt.filter((x) => x.s >= t).map((x) => Math.round(x.d)), since);
    const sum = lts.reduce((s, x) => s + x, 0);
    console.log(`${name}: data ready ${ready} ms, idle after ${idle} ms (action ${clicked} ms); long tasks n=${lts.length} max=${Math.max(0, ...lts)} sum=${sum} [${lts.join(",")}]`);
  }
  const btns = page.locator(".level-btn");
  const n = await btns.count();
  for (let i = 0; i < n; i++) {
    const label = (await btns.nth(i).innerText()).replace(/\s+/g, " ");
    await step(`switch to "${label}"`, () => btns.nth(i).click());
  }
  // back to hexagons a second time (cached grid): re-tessellation?
  await step("to level 1 again", () => btns.nth(1).click());
  await step("to hexagons again", () => btns.nth(n - 1).click());
  // zoom in steps on hexagons (lineAlpha rebuilds)
  const box = await page.locator(".map canvas").first().boundingBox();
  await page.mouse.move(box.x + box.width / 2, box.y + box.height / 2);
  for (let k = 0; k < 3; k++) {
    await step(`hexagons wheel zoom-in ${k + 1}`, async () => { await page.mouse.wheel(0, -400); await page.waitForTimeout(400); });
  }
  // frame timing during a pan drag on hexagons
  async function panFrames(label) {
    await page.evaluate(() => {
      window.__fr = []; let last = performance.now();
      const loop = (t) => { window.__fr.push(t - last); last = t; if (window.__fr.length < 400) window.__rafId = requestAnimationFrame(loop); };
      window.__rafId = requestAnimationFrame(loop);
    });
    await page.mouse.move(box.x + box.width / 2, box.y + box.height / 2);
    await page.mouse.down();
    for (let k = 0; k < 30; k++) { await page.mouse.move(box.x + box.width / 2 - k * 8, box.y + box.height / 2 - k * 3); }
    await page.mouse.up();
    await page.waitForTimeout(300);
    const fr = await page.evaluate(() => { cancelAnimationFrame(window.__rafId); return window.__fr.slice(1); });
    fr.sort((a, b) => a - b);
    const q = (p) => Math.round(fr[Math.floor(p * (fr.length - 1))]);
    console.log(`${label}: frames=${fr.length} median=${q(0.5)} ms p90=${q(0.9)} ms max=${q(1)} ms`);
    await page.evaluate(() => window.__anoraMapIdle());
  }
  await panFrames("pan drag on hexagons");
  // hover sweep over hexagons
  await page.evaluate(() => { window.__fr = []; let last = performance.now(); const loop = (t) => { window.__fr.push(t - last); last = t; if (window.__fr.length < 400) window.__rafId = requestAnimationFrame(loop); }; window.__rafId = requestAnimationFrame(loop); window.__lt = []; });
  for (let k = 0; k < 60; k++) { await page.mouse.move(box.x + 300 + k * 10, box.y + 300 + (k % 7) * 5); }
  { const fr = await page.evaluate(() => { cancelAnimationFrame(window.__rafId); return window.__fr.slice(1); }); fr.sort((a, b) => a - b); const lts = await page.evaluate(() => window.__lt.map((x) => Math.round(x.d)));
    console.log(`hover sweep on hexagons: frames=${fr.length} median=${Math.round(fr[fr.length >> 1])} p90=${Math.round(fr[Math.floor(0.9 * (fr.length - 1))])} max=${Math.round(fr[fr.length - 1])}; long tasks [${lts.join(",")}]`); }
  await step("theme toggle (on hexagons)", () => page.locator(".icon-btn").click());
  await step("theme toggle back", () => page.locator(".icon-btn").click());
  await step("to finest level", () => btns.nth(n - 2).click());
  await panFrames("pan drag on finest level");
  await step("theme toggle (on finest level)", () => page.locator(".icon-btn").click());
  // click a unit: card latency. The earlier zooms and pans may have left the middle at sea, so the
  // point is the first on a 9 x 9 grid that has a unit under it.
  const spot = await page.evaluate(({ w, h }) => {
    for (let i = 1; i < 10; i++) for (let j = 1; j < 10; j++) {
      const q = [(w * i) / 10, (h * j) / 10];
      if (window.__anoraMapDebug.unitAt(q)) return q;
    }
    return null;
  }, { w: box.width, h: box.height });
  if (!spot) {
    console.log("unit card: no unit on screen to click");
  } else {
    await page.evaluate(() => { window.__lt = []; });
    const a = Date.now();
    await page.mouse.click(box.x + spot[0], box.y + spot[1]);
    const seen = await page.waitForSelector(".dock-right h2", { timeout: 20000 }).then(() => true, () => false);
    console.log(seen ? `unit card visible after ${Date.now() - a} ms` : "unit card: none within 20 s of the click");
  }
  const sizes = await page.evaluate(() => performance.getEntriesByType("resource").filter((e) => /api|assets/.test(e.name)).map((e) => `${e.name.replace(/^https?:\/\/[^/]+/, "")} transfer=${e.transferSize} body=${e.decodedBodySize} dur=${Math.round(e.duration)}`));
  console.log(sizes.join("\n"));
  await browser.close();
  clearTimeout(HARD);
})().catch((e) => { console.error(e); process.exit(1); });
