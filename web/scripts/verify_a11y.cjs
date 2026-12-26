// An accessibility baseline (docs/PLAN_1_0.md, F14): axe-core (a devDependency of web/) on the page as it opens and on
// each section of the rail, at 1440x900 and 390x844 (a touch screen), light and dark. Each page's violations are
// counted by impact (axe's rules that fail, and the elements each names) and compared with
// web/scripts/fixtures/axe_baseline.json: the check fails when a page's serious plus critical rules exceed the
// baseline's, naming the rules that are new. With --write, or when there is no baseline yet, it writes the baseline
// instead (once; a change to it is reviewed like any other). Read-only: it opens sections and changes nothing.
//
//   node web/scripts/verify_a11y.cjs <server url> <screenshot folder> [--write]
//
// Run it on the project CI uses (the baseline's counts are that project's): Testland, built by
// web/scripts/fixtures/make_testland.py, with its datasets imported (node web/scripts/fixture.cjs <server url>).
const launch = require("./launch.cjs");
const fs = require("fs");
const path = require("path");

const args = process.argv.slice(2);
const write = args.includes("--write");
const [url, outDir] = args.filter((a) => a !== "--write");
if (!url || !outDir) {
  console.error("usage: node verify_a11y.cjs <server url> <screenshot folder> [--write]");
  process.exit(2);
}
fs.mkdirSync(outDir, { recursive: true });
const AXE = require.resolve("axe-core/axe.min.js");
const AXE_VERSION = require("axe-core/package.json").version;
const BASELINE = path.join(__dirname, "fixtures", "axe_baseline.json");
const SECTIONS = ["none", "data", "explore", "plan", "test", "code", "paper", "ai", "settings"];
const SIZES = [{ name: "desktop", width: 1440, height: 900 }, { name: "phone", width: 390, height: 844 }];
const THEMES = ["light", "dark"];
const IMPACTS = ["critical", "serious", "moderate", "minor"];
const failures = [];
const fail = (ctx, msg) => { failures.push(`${ctx}: ${msg}`); console.log(`  FAIL ${msg}`); };
const ok = (msg) => console.log(`  ok   ${msg}`);

/** Open a section from the rail unless it is open already. */
async function openSection(page, act, id) {
  await page.waitForSelector(`.rail-item[data-section=${id}]`, { timeout: 60000 });
  if (!(await page.locator(`#section-panel[data-section=${id}]:not([hidden])`).count())) await act(page.locator(`.rail-item[data-section=${id}]`));
  await page.waitForSelector(`#section-panel[data-section=${id}]:not([hidden])`, { timeout: 30000 });
}

/** axe on the page as it is: {impact: {rules, nodes}} and the failing rules by impact. */
async function audit(page) {
  if (!(await page.evaluate(() => typeof window.axe === "object"))) await page.addScriptTag({ path: AXE });
  const v = await page.evaluate(async () => (await window.axe.run(document, { resultTypes: ["violations"] })).violations
    .map((x) => ({ id: x.id, impact: x.impact ?? "minor", nodes: x.nodes.length })));
  const counts = {};
  for (const i of ["critical", "serious", "moderate", "minor"]) {
    const of = v.filter((x) => x.impact === i);
    counts[i] = { rules: of.length, nodes: of.reduce((a, x) => a + x.nodes, 0), ids: of.map((x) => x.id).sort() };
  }
  return counts;
}

const grave = (c) => (c?.critical?.rules ?? 0) + (c?.serious?.rules ?? 0);

(async () => {
  const baseline = fs.existsSync(BASELINE) ? JSON.parse(fs.readFileSync(BASELINE, "utf8")) : null;
  const pages = {};
  const browser = await launch();
  try {
    for (const size of SIZES) {
      for (const theme of THEMES) {
        const phone = size.name === "phone";
        const context = await browser.newContext({ viewport: { width: size.width, height: size.height }, colorScheme: theme,
          ...(phone ? { hasTouch: true, isMobile: true } : {}) });
        const page = await context.newPage();
        const act = (l) => (phone ? l.tap() : l.click());
        for (const section of SECTIONS) {
          const ctx = `${size.name}-${theme}-${section}`;
          try {
            await page.goto(url, { waitUntil: "domcontentloaded" });
            await page.waitForSelector(".rail-item", { timeout: 60000 });
            // A project with no dataset opens on Data; "none" is the page with no section open.
            await page.waitForTimeout(1000);
            if (section === "none") {
              const close = page.locator("#section-panel:not([hidden]) .sheet-head button[aria-label^='Close']");
              if (await close.count()) await act(close.first());
            } else {
              await openSection(page, act, section);
            }
            await page.waitForFunction(() => !document.querySelector("[aria-busy=true] .skeleton, .skeleton"), null, { timeout: 15000 }).catch(() => {});
            await page.waitForTimeout(500);
            const counts = await audit(page);
            pages[ctx] = counts;
            const line = IMPACTS.map((i) => `${counts[i].rules} ${i}`).join(", ");
            const was = baseline?.pages?.[ctx];
            if (!write && baseline) {
              if (!was) fail(ctx, `not in the baseline (${line}); write it with --write`);
              else if (grave(counts) > grave(was)) {
                const fresh = [...counts.critical.ids, ...counts.serious.ids].filter((id) => ![...was.critical.ids, ...was.serious.ids].includes(id));
                fail(ctx, `${grave(counts)} serious or critical rules fail, the baseline has ${grave(was)}: new ${JSON.stringify(fresh)}`);
              } else ok(`${ctx}: ${line} (serious plus critical ${grave(counts)}, baseline ${grave(was)})`);
            } else ok(`${ctx}: ${line}`);
            if (section === "none" || !phone) await page.screenshot({ path: path.join(outDir, `a11y-${ctx}.png`) });
          } catch (e) {
            fail(ctx, e.message.split("\n")[0]);
          }
        }
        await context.close();
      }
    }
  } finally {
    await browser.close();
  }
  const total = (impact) => Object.values(pages).reduce((a, c) => a + c[impact].rules, 0);
  console.log(`\ntotals over ${Object.keys(pages).length} pages: ${IMPACTS.map((i) => `${total(i)} ${i}`).join(", ")} (axe-core ${AXE_VERSION})`);
  if (write || !baseline) {
    if (failures.length) console.log("not written: a page could not be audited");
    else {
      fs.writeFileSync(BASELINE, `${JSON.stringify({ axe: AXE_VERSION, url_project: "Testland (web/scripts/fixtures/make_testland.py) with its datasets imported", pages }, null, 1)}\n`);
      console.log(`baseline written to ${BASELINE}`);
    }
  }
  console.log(failures.length ? `\n${failures.length} failed:\n${failures.join("\n")}` : `\nall passed; screenshots in ${outDir}`);
  process.exit(failures.length ? 1 : 0);
})();
