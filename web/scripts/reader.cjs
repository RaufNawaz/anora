// The phone as a reader (decision 12, Rauf, 26 December 2026; docs/SPEC_NAVIGATION.md section 8), for the check
// scripts whose phone pass opened a view a phone no longer opens: the result, the log, the map and Review are a phone's;
// a link to any other view shows one sentence, that it opens on a larger screen, with Copy link, and keeps its address.
//
//   const { phoneReader } = require("./reader.cjs");
//   await phoneReader(browser, url, { width: 390, height: 844 }, "dark", ["plan"], { ok, fail, outDir });
//
// Each view is opened as a link opens it (`#view=<id>`) on a touch screen of that size; for each, ok(message) or
// fail(ctx, message), then the same for sideways scroll and console errors (those `real` keeps: by default all; a check
// whose own setup causes some passes its filter). A screenshot of each goes to outDir.
const path = require("path");

async function phoneReader(browser, url, size, theme, views, { ok, fail, outDir, real = (errors) => errors }) {
  const ctx = `${size.width}-${theme}`;
  console.log(`\n${ctx} (the phone as a reader)`);
  const context = await browser.newContext({ viewport: { width: size.width, height: size.height }, colorScheme: theme, hasTouch: true, isMobile: true });
  const page = await context.newPage();
  const errors = [];
  page.on("console", (m) => {
    if (m.type() === "error" && !/openfreemap/i.test(`${m.text()} ${m.location()?.url ?? ""}`)) errors.push(m.text());
  });
  page.on("pageerror", (e) => errors.push(`pageerror: ${e.message}`));
  try {
    for (const view of views) {
      await page.goto(`${url}#view=${view}`, { waitUntil: "domcontentloaded" });
      const got = await page.waitForSelector(".rail-elsewhere h2", { timeout: 60000 }).then(() => page.evaluate(() => ({
        h: document.querySelector(".rail-elsewhere h2")?.textContent ?? "",
        copy: !!document.querySelector(".rail-elsewhere-copy"),
        shown: [...document.querySelectorAll("#section-panel .section-host:not([hidden])")].map((e) => e.dataset.host).join(),
        hash: location.hash,
        sideways: document.scrollingElement.scrollWidth > document.scrollingElement.clientWidth,
      })), () => null);
      if (!got || !/opens on a larger screen$/.test(got.h) || !got.copy || got.shown !== "elsewhere" || !got.hash.includes(`view=${view}`)) {
        fail(ctx, `a link to ${view} on a phone: ${JSON.stringify(got)}`);
      } else ok(`a link to ${view} on a phone: "${got.h}", with Copy link; the address kept`);
      if (got?.sideways) fail(ctx, `${view}: the page scrolls sideways on a phone`);
      if (outDir) await page.screenshot({ path: path.join(outDir, `reader-${ctx}-${view}.png`) });
    }
    if (real(errors).length) fail(ctx, `console errors: ${real(errors).join(" | ")}`);
    else ok("no console errors");
  } finally {
    await context.close();
  }
}

module.exports = { phoneReader };
