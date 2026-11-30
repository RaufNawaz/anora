// Second visit: what is re-fetched, and how long to the frame?
const { chromium } = require("playwright");
const [url] = process.argv.slice(2);
const HARD = setTimeout(() => { console.log("HARD TIMEOUT"); process.exit(3); }, 120000);
(async () => {
  const browser = await chromium.launch({ args: ["--use-angle=metal", "--enable-gpu", "--ignore-gpu-blocklist"] });
  const ctx = await browser.newContext({ viewport: { width: 1400, height: 900 } });
  const page = await ctx.newPage();
  const go = async (label, how) => {
    const statuses = [];
    const h = (r) => { if (/\/api\/|assets/.test(r.url())) statuses.push(`${r.status()} ${r.url().replace(/^https?:\/\/[^/]+/, "")}${r.fromServiceWorker() ? " sw" : ""}`); };
    page.on("response", h);
    const t0 = Date.now();
    await how();
    await page.waitForFunction(() => typeof window.__anoraMapIdle === "function", null, { timeout: 60000 });
    await page.waitForFunction(() => !document.querySelector(".pill-loading"), null, { timeout: 60000 });
    const ready = Date.now() - t0;
    await page.evaluate(() => window.__anoraMapIdle());
    const idle = Date.now() - t0;
    page.off("response", h);
    const res = await page.evaluate(() => performance.getEntriesByType("resource").filter((e) => /api|assets/.test(e.name)).map((e) => `${e.name.replace(/^https?:\/\/[^/]+/, "")} transfer=${e.transferSize} dur=${Math.round(e.duration)}`));
    console.log(`${label}: data ${ready} ms, idle ${idle} ms\n  ${statuses.join("\n  ")}\n  -- resource timing:\n  ${res.join("\n  ")}`);
  };
  await go("first visit", () => page.goto(url, { waitUntil: "domcontentloaded" }));
  await page.waitForTimeout(500);
  // Navigate fresh (like opening the app again in the same browser), not a reload with revalidation.
  await go("second visit (new navigation, same browser)", () => page.goto(url.replace(/#.*$/, "") + "?again", { waitUntil: "domcontentloaded" }));
  await browser.close();
  clearTimeout(HARD);
})().catch((e) => { console.error(e); process.exit(1); });
