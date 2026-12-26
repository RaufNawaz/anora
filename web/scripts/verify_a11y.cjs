// An accessibility baseline (docs/PLAN_1_0.md, F14): axe-core on the page as it opens and on each section of the rail
// at 1440x900, and at 390x844 (a touch screen, a reader since decision 12) on the page, each of its bar's views (the
// result, the log, Review with the review sheet open, Settings) and one view that opens on a larger screen (Data, as a
// link opens it), light and dark. Each page's violations are counted by impact (axe's rules
// that fail, and the elements each names, rule by rule) and compared with web/scripts/fixtures/axe_baseline.json: the
// check fails when a page has a serious or critical rule its baseline does not, or a baseline's serious or critical
// rule names more elements than it did, naming each; and when serious plus critical rules exceed the baseline's. With
// --write, or when there is no baseline yet, it writes the baseline instead (once; a change to it is reviewed like any
// other). Read-only: it opens sections and changes nothing.
//
//   NODE_PATH=tools/browser/node_modules node web/scripts/verify_a11y.cjs <server url> <screenshot folder> [--write]
//
// axe-core comes from tools/browser (F2: @axe-core/playwright, which brings axe-core 4.14.1), found through NODE_PATH
// as CI's browser job sets it. Run it on the project CI uses (the baseline's counts are that project's): the one
// tools/ci/make_ci_project.py builds (F2, until A4's sample), with nothing else imported.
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
let AXE;
try {
  AXE = require.resolve("axe-core/axe.min.js");
} catch {
  console.error("axe-core not found: npm ci --prefix tools/browser, then NODE_PATH=tools/browser/node_modules");
  process.exit(2);
}
const AXE_VERSION = require("axe-core/package.json").version;
const BASELINE = path.join(__dirname, "fixtures", "axe_baseline.json");
const SECTIONS = ["none", "data", "explore", "plan", "test", "code", "paper", "ai", "settings"];
/** A phone's pages: the reader's bar's items (Review with its sheet open), and Data, which opens on a larger screen. */
const PHONE_PAGES = ["none", "result", "log", "review", "data", "settings"];
const PHONE_BAR = ["result", "log", "review", "settings"];
const SIZES = [{ name: "desktop", width: 1440, height: 900 }, { name: "phone", width: 390, height: 844 }];
const THEMES = ["light", "dark"];
const IMPACTS = ["critical", "serious", "moderate", "minor"];
const failures = [];
const fail = (ctx, msg) => { failures.push(`${ctx}: ${msg}`); console.log(`  FAIL ${msg}`); };
const ok = (msg) => console.log(`  ok   ${msg}`);

/** Open a section from the rail unless it is open already. A phone is a reader (decision 12): its bar's items are its
 * views (Review opens the log's review sheet), and any other section is opened as a link opens it, showing what a phone
 * shows for it. */
async function openSection(page, act, id, phone) {
  if (phone && PHONE_BAR.includes(id)) {
    const item = page.locator(`.rail-item[data-section=${id}]`);
    await item.waitFor({ timeout: 60000 });
    if ((await item.getAttribute("aria-current")) !== "true") await act(item);
    await page.waitForSelector("#section-panel:not([hidden])", { timeout: 30000 });
    if (id === "review") await page.waitForSelector("[data-host=cj] .cj-review[open]", { timeout: 30000 });
    return;
  }
  if (phone) await page.evaluate((v) => { location.hash = `view=${v}`; }, id);
  else {
    await page.waitForSelector(`.rail-item[data-section=${id}]`, { timeout: 60000 });
    if (!(await page.locator(`#section-panel[data-section=${id}]:not([hidden])`).count())) await act(page.locator(`.rail-item[data-section=${id}]`));
  }
  await page.waitForSelector(`#section-panel[data-section=${id}]:not([hidden])`, { timeout: 30000 });
}

/** axe on the page as it is: {impact: {rules, nodes, ids, by_rule: {id: nodes}}}, the failing rules by impact. */
async function audit(page) {
  if (!(await page.evaluate(() => typeof window.axe === "object"))) await page.addScriptTag({ path: AXE });
  const v = await page.evaluate(async () => (await window.axe.run(document, { resultTypes: ["violations"] })).violations
    .map((x) => ({ id: x.id, impact: x.impact ?? "minor", nodes: x.nodes.length })));
  const counts = {};
  for (const i of ["critical", "serious", "moderate", "minor"]) {
    const of = v.filter((x) => x.impact === i);
    counts[i] = { rules: of.length, nodes: of.reduce((a, x) => a + x.nodes, 0), ids: of.map((x) => x.id).sort(),
      by_rule: Object.fromEntries(of.map((x) => [x.id, x.nodes]).sort()) };
  }
  return counts;
}

const grave = (c) => (c?.critical?.rules ?? 0) + (c?.serious?.rules ?? 0);
const GRAVE = ["critical", "serious"];

/** How a page is worse than its baseline in serious and critical rules: [] when it is not. A rule counts as the
 * baseline's at either impact; its elements are compared with the baseline's count of that rule. */
function worse(counts, was) {
  const before = {};
  for (const i of GRAVE) for (const id of was[i].ids) before[id] = was[i].by_rule?.[id] ?? was[i].nodes;
  const out = [];
  for (const i of GRAVE) {
    for (const id of counts[i].ids) {
      const n = counts[i].by_rule[id];
      if (!(id in before)) out.push(`new ${i} rule ${id} (${n} elements)`);
      else if (n > before[id]) out.push(`${id} names ${n} elements, the baseline ${before[id]}`);
    }
  }
  if (grave(counts) > grave(was)) out.push(`${grave(counts)} serious or critical rules fail, the baseline has ${grave(was)}`);
  return out;
}

(async () => {
  const baseline = fs.existsSync(BASELINE) ? JSON.parse(fs.readFileSync(BASELINE, "utf8")) : null;
  const pages = {};
  const browser = await launch();
  try {
    for (const size of SIZES) {
      for (const theme of THEMES) {
        const phone = size.name === "phone";
        // bypassCSP: axe is injected as a script of the check's own, which the served page's policy (script-src 'self'
        // and the settings script's hash) rightly refuses; the policy itself is verify_hosts.cjs's to check.
        const context = await browser.newContext({ viewport: { width: size.width, height: size.height }, colorScheme: theme,
          bypassCSP: true, ...(phone ? { hasTouch: true, isMobile: true } : {}) });
        const page = await context.newPage();
        const act = (l) => (phone ? l.tap() : l.click());
        for (const section of phone ? PHONE_PAGES : SECTIONS) {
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
              await openSection(page, act, section, phone);
            }
            await page.waitForFunction(() => !document.querySelector("[aria-busy=true] .skeleton, .skeleton"), null, { timeout: 15000 }).catch(() => {});
            await page.waitForTimeout(500);
            const counts = await audit(page);
            pages[ctx] = counts;
            const line = IMPACTS.map((i) => `${counts[i].rules} ${i}`).join(", ");
            const was = baseline?.pages?.[ctx];
            if (!write && baseline) {
              if (!was) fail(ctx, `not in the baseline (${line}); write it with --write`);
              else if (worse(counts, was).length) fail(ctx, `worse than the baseline: ${worse(counts, was).join("; ")}`);
              else ok(`${ctx}: ${line} (serious plus critical ${grave(counts)}, baseline ${grave(was)}; no new rule, none on more elements)`);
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
      fs.writeFileSync(BASELINE, `${JSON.stringify({ axe: AXE_VERSION, url_project: "the CI project (tools/ci/make_ci_project.py, F2), nothing else imported", pages }, null, 1)}\n`);
      console.log(`baseline written to ${BASELINE}`);
    }
  }
  console.log(failures.length ? `\n${failures.length} failed:\n${failures.join("\n")}` : `\nall passed; screenshots in ${outDir}`);
  process.exit(failures.length ? 1 : 0);
})();
