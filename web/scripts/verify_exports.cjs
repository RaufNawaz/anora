// Browser check that no export carries the page's styling (PLAN_1_0 0.4, the design gate: "No export contains
// --accent"; VISION_1_0: "exports ignore user CSS"), against a running Anora server serving a THROWAWAY COPY of a
// project (VERIFY_FIXTURE names its fixture, web/scripts/fixture.cjs; tools/ci/browser_checks.sh gives it a bare copy
// of the CI project, with a throwaway settings folder). Not part of the build.
//
//   node web/scripts/verify_exports.cjs <server url> <screenshot folder>
//
// Playwright is not a dependency of web/: point NODE_PATH at a node_modules that has it.
//
// Setup, through the API: imports the fixture's values and outcome and runs one test; then writes the person's settings
// (PUT /api/settings, the settings folder, never the project) with an accent, the hexagons on, and a CSS that turns
// every token a figure reads (the page, the text, the land, the lines, the frame, the no-data grey, the plain fill, the
// residual map's five classes) to a magenta of its own (SENTINELS, one of them the named colour deeppink, which two
// tokens share), and checks the page shows it. Then at 1400 x 900, light and dark, with the test's residual map drawn
// at the fixture's level, every export kind is made and its bytes read:
//   the map's figure as PNG, SVG and PDF, as the figure sheet saves them; the PNG also drawn into a canvas, where no
//     pixel may lean to magenta (red and blue both well above green: the anti-aliased edges of a line in the person's
//     colour too, which no colour of the app's palette does), each class the map draws must be there in the app's
//     own colour, and the figure must be the one drawn with the person's CSS set aside; the same PNG of the hexagons;
//   every format of every Paper output the test allows (results table, coefficient plot, summary statistics,
//     correlations, quantile regressions, spatial models, specification checks, appendix, methods paragraph, numbers:
//     LaTeX, LaTeX document, Markdown, Word, CSV, SVG), from the links the Export menus give;
//   the analysis log as CSV, Markdown and JSON, and the replication package (POST /api/export, its zip);
//   in the light pass, Ready to submit (Submit.tsx): Build and verify, every check's chip and none FAIL, Python's rerun
//     passing, then its package and the referee's view as its links download them.
// A Word file or a zip is read entry by entry (stored or deflated). Each fails if "--accent", "var(--" or a sentinel
// (as #rrggbb or a name, or as a PDF's three fractions) is in it. The settings are put back at the end. No console error.
// Exits 1 on any failure.
const launch = require("./launch.cjs");
const token = require("./token.cjs");
const fs = require("fs");
const path = require("path");
const zlib = require("zlib");

const [url, outDir] = process.argv.slice(2);
if (!url || !outDir) {
  console.error("usage: node verify_exports.cjs <server url> <screenshot folder>");
  process.exit(2);
}
fs.mkdirSync(outDir, { recursive: true });
const FX = require("./fixture.cjs");
const BASEMAP_HOST = "tiles.openfreemap.org";
const THEMES = ["light", "dark"];
const TOKENS = ["--surface", "--text", "--text-muted", "--map-plain", "--map-line", "--map-fill", "--border-strong",
  "--data-none", "--div-1", "--div-2", "--div-3", "--div-4", "--div-5"];
// A magenta per token (no colour of the app's palette leans to magenta), and the named colour deeppink for two: a CSS
// colour need not be #rrggbb, and two tokens may share one.
const NAMED = { "--map-line": "deeppink", "--div-3": "deeppink" };
const SENTINELS = Object.fromEntries(TOKENS.map((t, i) => [t, NAMED[t]
  ?? `#f0${(0x10 + 2 * i).toString(16).padStart(2, "0")}${(0x9e + 3 * i).toString(16)}`]));
const SENTINEL = SENTINELS["--surface"];          // the accent too (Settings takes only #rrggbb for it)
const rgbOf = (c) => (c === "deeppink" ? [255, 20, 147] : [1, 3, 5].map((i) => parseInt(c.slice(i, i + 2), 16)));
const f2 = (c) => rgbOf(c).map((v) => String(Math.round((v / 255) * 100) / 100)).join(" ");     // figure.ts's f2
const BAD = [...new Set(Object.values(SENTINELS).flatMap((c) => [c, f2(c)]))];
// After the app's styles and more specific than :root[data-theme="dark"], so it wins in both themes.
const CSS = `html:root[data-theme] { ${TOKENS.map((t) => `${t}: ${SENTINELS[t]};`).join(" ")} }`;
const failures = [];

function fail(ctx, msg) {
  failures.push(`${ctx}: ${msg}`);
  console.log(`  FAIL ${msg}`);
}
const ok = (msg) => console.log(`  ok   ${msg}`);

async function api(method, p, body, raw) {
  const r = await fetch(new URL(p, url), {
    method, body: raw ?? (body === undefined ? undefined : JSON.stringify(body)),
    headers: { ...(await token(url)), ...(raw || body === undefined ? {} : { "Content-Type": "application/json" }) },
  });
  const text = await r.text();
  if (!r.ok) throw new Error(`${method} ${p}: ${r.status} ${text}`);
  return text.startsWith("{") || text.startsWith("[") ? JSON.parse(text) : text;
}

async function bytesOf(href) {
  const r = await fetch(new URL(href, url), { headers: await token(url) });
  if (!r.ok) throw new Error(`${r.status} ${(await r.text()).slice(0, 200)}`);
  return Buffer.from(await r.arrayBuffer());
}

async function importFixture(file, key, verdicts) {
  const have = await api("GET", "/api/datasets");
  if (have.some((d) => d.key === key && d.layer)) return;
  const pre = await api("POST", `/api/datasets?filename=${encodeURIComponent(path.basename(file))}`, undefined, fs.readFileSync(file));
  await api("POST", `/api/datasets/${key}/match`, { sha256: pre.sha256, filename: pre.filename, level: FX.level, key_column: FX.key_column, by: "name" });
  if (verdicts.length) await api("PUT", `/api/datasets/${key}/verdicts`, { verdicts });
  const t = await api("POST", `/api/datasets/${key}/import`);
  if (!t.layer || t.failed) throw new Error(`${key}: not imported: ${JSON.stringify(t.checks)}`);
}

let test = null;
let before = null;
async function setup() {
  await importFixture(FX.values.file, FX.values.key, FX.verdicts ?? []);
  await importFixture(FX.outcome.file, FX.outcome.key, []);
  const v = await api("GET", "/api/variables");
  const unit = v.units.find((u) => u.level === FX.level)?.key;
  const spec = {
    statement: "Districts with higher test values have higher test outcomes", unit, y: { key: "test_outcome", tf: "none" },
    x: [{ key: "test_value", tf: "none", sign: "+" }], c: [], model: "ols", se: "hc1", fe: null, exposure: null,
    weights: "contig", k: 6, perms: 199, mperms: 199, seed: 20261227, places: null, composite: null,
  };
  const { job } = await api("POST", "/api/conjectures", spec);
  for (;;) {
    const j = await api("GET", `/api/jobs/${job}`);
    if (j.state === "failed") throw new Error(`test not run: ${j.error}`);
    if (j.state === "done") { test = String(j.result.id); break; }
    await new Promise((r) => setTimeout(r, 500));
  }
  before = (await api("GET", "/api/settings")).settings;
  await api("PUT", "/api/settings", { css: CSS, accent: { light: SENTINEL, dark: SENTINEL }, hexagons: "on" });
  ok(`test #${test} run; the person's CSS turns ${TOKENS.length} tokens to magentas (${Object.values(SENTINELS).join(", ")}), and the accent to ${SENTINEL}`);
}

/** The entries of a zip (a Word file is one), each inflated: [name, bytes]. */
function unzip(buf) {
  const out = [];
  let end = buf.length - 22;
  while (end >= 0 && buf.readUInt32LE(end) !== 0x06054b50) end--;
  if (end < 0) throw new Error("not a zip");
  let at = buf.readUInt32LE(end + 16);
  for (let i = 0, n = buf.readUInt16LE(end + 10); i < n; i++) {
    const method = buf.readUInt16LE(at + 10);
    const size = buf.readUInt32LE(at + 20);
    const nameLen = buf.readUInt16LE(at + 28);
    const local = buf.readUInt32LE(at + 42);
    const name = buf.toString("utf8", at + 46, at + 46 + nameLen);
    at += 46 + nameLen + buf.readUInt16LE(at + 30) + buf.readUInt16LE(at + 32);
    const start = local + 30 + buf.readUInt16LE(local + 26) + buf.readUInt16LE(local + 28);
    const data = buf.subarray(start, start + size);
    out.push([name, method === 8 ? zlib.inflateRawSync(data) : data]);
  }
  return out;
}

/** What of the page's styling is in an export's bytes (a zip's, entry by entry): [] when nothing. */
function styling(name, buf) {
  const parts = buf.subarray(0, 4).toString("latin1") === "PK\u0003\u0004" ? unzip(buf).map(([n, b]) => [`${name}:${n}`, b]) : [[name, buf]];
  const found = [];
  for (const [n, b] of parts) {
    const s = b.toString("latin1").toLowerCase();
    for (const bad of ["--accent", "var(--", ...BAD]) if (s.includes(bad)) found.push(`${n} holds "${bad}"`);
  }
  return found;
}

async function download(page, click) {
  const [d] = await Promise.all([page.waitForEvent("download", { timeout: 60000 }), click()]);
  return { name: d.suggestedFilename(), bytes: fs.readFileSync(await d.path()) };
}

/** The figure sheet's PNG previewed and drawn into a canvas, in the page: [pixels leaning to magenta, of how many, and
 * per token in `classes` the pixels within 48 of its colour as the app has it]. `off` draws it with the person's CSS and
 * accent set aside (put back after); `keep` keeps the pixels to compare the next call's with (how many differ by more
 * than 12 in a channel). */
async function pngPixels(page, classes, off, keep) {
  // The person's CSS and accent set aside (true) or put back (false): what withoutUserCss does, from outside.
  const was = await page.evaluate((o) => {
    window.__exportsAside = (on) => {
      const style = document.getElementById("anora-user-css");
      const root = document.documentElement;
      if (style) style.disabled = on;
      if (on) {
        window.__exportsAccent = root.style.getPropertyValue("--accent");
        root.style.removeProperty("--accent");
      } else if (window.__exportsAccent) root.style.setProperty("--accent", window.__exportsAccent);
    };
    if (o) window.__exportsAside(true);
    return document.querySelector(".figure-true img")?.src ?? null;
  }, off);
  await page.locator(".figure-sheet .figure-preview").click();
  await page.waitForFunction((w) => {
    const img = document.querySelector(".figure-true img");
    return img && img.src !== w && img.complete && img.naturalWidth > 0;
  }, was, { timeout: 60000 });
  return page.locator(".figure-true img").evaluate(async (img, a) => {
    await img.decode();
    const root = document.documentElement;
    if (!a.off) window.__exportsAside(true);
    const want = a.classes.map((t) => {
      const h = getComputedStyle(root).getPropertyValue(t).trim().replace("#", "");
      return [0, 2, 4].map((i) => parseInt(h.slice(i, i + 2), 16));
    });
    window.__exportsAside(false);
    const c = document.createElement("canvas");
    c.width = img.naturalWidth;
    c.height = img.naturalHeight;
    const g = c.getContext("2d");
    g.drawImage(img, 0, 0);
    const d = g.getImageData(0, 0, c.width, c.height).data;
    let magenta = 0, differ = 0;
    const near = want.map(() => 0);
    const ref = window.__exportsRef;
    for (let i = 0; i < d.length; i += 4) {
      const r = d[i], gr = d[i + 1], b = d[i + 2];
      if (r - gr >= 60 && b - gr >= 40) magenta++;
      want.forEach((w, k) => { if (Math.hypot(r - w[0], gr - w[1], b - w[2]) <= 48) near[k]++; });
      if (ref && (Math.abs(r - ref[i]) > 12 || Math.abs(gr - ref[i + 1]) > 12 || Math.abs(b - ref[i + 2]) > 12)) differ++;
    }
    window.__exportsRef = a.keep ? d : null;
    return { magenta, of: d.length / 4, near, differ: ref && ref.length === d.length ? differ : ref ? d.length / 4 : null };
  }, { classes, off, keep });
}

/** The PNG in the figure sheet judged: none of it leaning to magenta, each class there, and the same as drawn without the
 * person's CSS. */
async function judgePng(page, ctx, what, classes) {
  const on = await pngPixels(page, classes, false, true);
  if (on.magenta) fail(ctx, `${what} has ${on.magenta} of ${on.of} pixels leaning to magenta, the person's colours`);
  else ok(`${what}: none of its ${on.of} pixels leaning to magenta`);
  const missing = classes.filter((_, k) => on.near[k] < 200);
  if (missing.length) fail(ctx, `${what}: the classes ${missing.join(", ")} are not there in the app's colours (${JSON.stringify(on.near)} pixels)`);
  else if (classes.length) ok(`${what}: each of its ${classes.length} classes in the app's colour (${on.near.join(", ")} pixels)`);
  const off = await pngPixels(page, [], true, false);
  if (off.differ === null || off.differ > on.of / 200) fail(ctx, `${what}: ${off.differ} of its pixels differ from the figure drawn with the person's CSS set aside`);
  else ok(`${what}: the same as drawn with the person's CSS set aside (${off.differ} pixels differ by more than 12)`);
}

async function runOne(browser, theme) {
  const ctx = `desktop-${theme}`;
  console.log(`\n${ctx}`);
  const context = await browser.newContext({ viewport: { width: 1400, height: 900 }, colorScheme: theme, acceptDownloads: true });
  const page = await context.newPage();
  const errors = [];
  page.on("console", (m) => { if (m.type() === "error" && !m.text().includes(BASEMAP_HOST)) errors.push(m.text()); });
  page.on("pageerror", (e) => errors.push(`pageerror: ${e.message}`));
  let n = 0;
  const judge = (name, bytes) => {
    n++;
    const found = styling(name, bytes);
    if (found.length) fail(ctx, found.join("; "));
  };
  try {
    await page.goto(url, { waitUntil: "domcontentloaded" });
    await page.waitForSelector(".rail-item[data-section=paper]", { timeout: 60000 });
    const shown = await page.evaluate(() => getComputedStyle(document.documentElement).getPropertyValue("--surface").trim());
    if (shown !== SENTINEL) fail(ctx, `the person's CSS is not on the page (--surface is ${shown}): the check would prove nothing`);
    else ok(`the page shows the person's CSS (--surface ${shown})`);

    // The map's figure, of the test's residual map at the fixture's level.
    await page.locator(`.level-btn:has-text("${FX.unit_label}")`).first().click().catch(() => {});
    await page.keyboard.press("Control+k");
    await page.waitForSelector("dialog.palette[open]");
    await page.keyboard.type("Residual map");
    await page.keyboard.press("Enter");
    await page.waitForFunction(() => window.__anoraMapDebug?.state().choropleth?.palette === "div", null, { timeout: 30000 })
      .catch(() => fail(ctx, "the residual map never reached the map"));
    await page.locator("[data-host=cj] .sheet-head button[aria-label='Close this section']").click().catch(() => {});
    await page.locator(".map-tool", { hasText: "Figure" }).click();
    await page.waitForSelector(".figure-sheet");
    for (const format of ["png", "svg", "pdf"]) {
      const choice = page.locator(`.figure-sheet input[name=fig-format][value=${format}]`);
      if (!(await choice.isEnabled())) { fail(ctx, `the figure's ${format} is not offered`); continue; }
      await choice.check();
      const f = await download(page, () => page.locator(".figure-sheet .figure-go").click());
      judge(f.name, f.bytes);
    }
    // The PNG drawn: no pixel leaning to magenta (the map's land, lines, hatch and classes, the page around it), each
    // class the map draws there in the app's own colour, and the same figure as with the person's CSS set aside.
    const ch = await page.evaluate(() => window.__anoraMapDebug?.state().choropleth);
    const classes = ch ? ch.steps.filter((_, i) => ch.counts[i] > 0).map((st) => `--${ch.palette}-${st}`) : [];
    await page.locator(".figure-sheet input[name=fig-format][value=png]").check();
    await judgePng(page, ctx, "the PNG figure", classes);
    await page.screenshot({ path: path.join(outDir, `exports-${ctx}-figure.png`) });
    // The hexagons' PNG (deck.gl draws them, not MapLibre).
    await page.locator(".figure-sheet button[aria-label='Close the figure sheet']").click();
    await page.locator(".level-btn", { hasText: "Hexagons" }).first().click();
    await page.waitForFunction(() => window.__anoraMapDebug?.state().cells?.visible, null, { timeout: 30000 })
      .catch(() => fail(ctx, "the hexagons were never drawn"));
    await page.locator(".map-tool", { hasText: "Figure" }).click();
    await page.waitForSelector(".figure-sheet");
    await page.locator(".figure-sheet input[name=fig-format][value=png]").check();
    judge("hexagons.png", (await download(page, () => page.locator(".figure-sheet .figure-go").click())).bytes);
    await judgePng(page, ctx, "the hexagons' PNG figure", []);
    await page.screenshot({ path: path.join(outDir, `exports-${ctx}-hexagons.png`) });
    await page.locator(".figure-sheet button[aria-label='Close the figure sheet']").click();
    await page.locator(`.level-btn:has-text("${FX.unit_label}")`).first().click().catch(() => {});

    // Every Paper output's every format, from its Export menu's links.
    await page.locator(".rail-item[data-section=paper]").click();
    await page.locator("[data-host=cj] .cj-views .cj-view", { hasText: /^Paper outputs$/ }).click();
    await page.waitForSelector("[data-host=cj] .paper");
    // Only this check's test ticked: a project may hold others, ticked for its own paper (the sample's), and tests on
    // other variables leave out the outputs that need one dataset (summary statistics, correlations, ...).
    for (const box of await page.locator("[data-host=cj] .paper-tests input").all()) {
      if ((await box.isChecked()) !== ((await box.getAttribute("value")) === test)) await box.click();
    }
    await page.locator("[data-host=cj] .paper-sumstats").waitFor({ timeout: 15000 }).catch(() => {});
    const links = await page.evaluate(() => [...document.querySelectorAll("[data-host=cj] a.paper-download")].map((a) => ({
      part: a.closest("section.paper-part")?.querySelector("h3")?.textContent, format: a.dataset.format, href: a.getAttribute("href"),
    })));
    const parts = new Set(links.map((l) => l.part));
    if (parts.size < 8) fail(ctx, `only ${parts.size} Paper outputs offered: ${[...parts].join(", ")}`);
    for (const l of links) {
      try {
        judge(`${l.part} (${l.format})`, await bytesOf(new URL(l.href, page.url()).href));
      } catch (e) {
        fail(ctx, `${l.part} (${l.format}): ${e.message}`);
      }
    }
    ok(`${links.length} Paper exports read, of ${parts.size} outputs: ${[...parts].join(", ")}`);

    // Ready to submit (Submit.tsx), once: the package built and checked in a clean folder, the chips each check's result,
    // Python's rerun among them; the package and the referee's view, as its two links download them, are exports too.
    if (theme === "light") {
      const box = page.locator("[data-host=cj] .paper-submit");
      await box.locator(".paper-submit-go").click();
      await box.locator(".paper-out").waitFor({ timeout: 600000 });
      const chips = await box.locator(".paper-submit-line .tag").evaluateAll((ts) => ts.map((t) => [t.textContent.trim(), t.dataset.result]));
      const said = (await box.locator(".paper-out").innerText()).replace(/\s+/g, " ");
      if (!chips.length || chips.some(([, r]) => r === "FAIL") || !chips.some(([t, r]) => /Python$/.test(t) && r === "PASS")
        || !/verify_package\.py/.test(said)) fail(ctx, `Ready to submit: chips ${JSON.stringify(chips)}; "${said.slice(0, 300)}"`);
      else ok(`Ready to submit: built and verified in a clean folder, chips ${chips.map(([t]) => t).join(", ")}`);
      for (const name of ["Package (.zip)", "Referee’s view (.md)"]) {
        const f = await download(page, () => box.locator("a", { hasText: name }).click());
        judge(f.name, f.bytes);
      }
      ok("Ready to submit's package and referee's view downloaded and read");
    }

    // The log's exports and the replication package.
    for (const f of ["csv", "md", "json"]) judge(`log.${f}`, await bytesOf(`api/analyses/export.${f}`));
    const pkg = await api("POST", "/api/export");
    judge(`${pkg.name}.zip`, await bytesOf(pkg.download.replace(/^\//, "")));
    ok(`the analysis log as CSV, Markdown and JSON and the replication package ${pkg.name}.zip read`);
    if (!failures.some((f) => f.startsWith(ctx))) ok(`none of the ${n} exports holds --accent, var(-- or the person's colour`);
  } finally {
    if (errors.length) fail(ctx, `console errors: ${JSON.stringify(errors.slice(0, 10))}`);
    else ok("no console errors");
    await context.close();
  }
}

(async () => {
  try {
    await setup();
  } catch (e) {
    console.log(`setup failed: ${e.message}`);
    process.exit(1);
  }
  const browser = await launch({ gpu: true });
  try {
    for (const theme of THEMES) {
      try {
        await runOne(browser, theme);
      } catch (e) {
        fail(`desktop-${theme}`, e.message.split("\n")[0]);
      }
    }
  } finally {
    await browser.close();
    await api("PUT", "/api/settings", { css: before?.css ?? "", accent: before?.accent ?? { light: null, dark: null }, hexagons: before?.hexagons ?? "auto" }).catch(() => {});
  }
  console.log(`\n${failures.length ? `${failures.length} FAILURE(S)` : "all passed"}; screenshots in ${outDir}`);
  for (const f of failures) console.log(`  ${f}`);
  process.exit(failures.length ? 1 : 0);
})();
