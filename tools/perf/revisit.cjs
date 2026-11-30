// A revisit of a level whose data is already in the page: what is on screen 0-600 ms after the click?
const { chromium } = require("playwright");
const [url, out] = process.argv.slice(2);
const HARD = setTimeout(() => { console.log("HARD TIMEOUT"); process.exit(3); }, 150000);
(async () => {
  const browser = await chromium.launch({ args: ["--use-angle=metal", "--enable-gpu", "--ignore-gpu-blocklist"] });
  const page = await (await browser.newContext({ viewport: { width: 1400, height: 900 }, colorScheme: "light" })).newPage();
  await page.goto(url, { waitUntil: "domcontentloaded" });
  await page.waitForFunction(() => typeof window.__anoraMapIdle === "function", null, { timeout: 60000 });
  const btns = page.locator(".level-btn");
  const n = await btns.count();
  const settle = async () => { await page.waitForFunction(() => !document.querySelector(".pill-loading"), null, { timeout: 60000 }); await page.evaluate(() => window.__anoraMapIdle()); };
  await settle();
  // load districts and taluks once
  await btns.nth(n - 3).click(); await settle();
  await btns.nth(n - 2).click(); await settle();
  // revisit districts, then taluks, shooting as we go
  for (const [i, name] of [[n - 3, "districts"], [n - 2, "taluks"]]) {
    const t0 = Date.now();
    await btns.nth(i).click();
    for (const ms of [120, 300]) {
      await page.waitForTimeout(Math.max(0, ms - (Date.now() - t0)));
      await page.screenshot({ path: `${out}-revisit-${name}-${ms}ms.png`, clip: { x: 0, y: 0, width: 1400, height: 520 } });
    }
    await page.evaluate(() => window.__anoraMapIdle());
    console.log(`revisit ${name}: idle after ${Date.now() - t0} ms; pill now ${!!(await page.$(".pill-loading"))}`);
  }
  await browser.close();
  clearTimeout(HARD);
})().catch((e) => { console.error(e); process.exit(1); });
