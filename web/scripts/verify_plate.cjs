// Browser check of the result plate (PLAN_1_0 0.3; Plate.tsx; decisions 2, 3 and 20, Rauf, 26 December 2026), against
// a running Anora server serving a THROWAWAY COPY of a project: it imports the fixture's datasets (web/scripts/
// fixture.cjs; VERIFY_FIXTURE, e.g. fixtures/testland.json) and one made-up dataset of its own (plate_values, every unit
// of the fixture's level, written into the screenshot folder), logs eight tests through the API and runs one in Python,
// one in Stata where Stata is not found (a rerun that did not finish) and, where Rscript is found, one in R (the log
// grows). Not part of the build.
//
//   VERIFY_FIXTURE=web/scripts/fixtures/testland.json node web/scripts/verify_plate.cjs <server url> <screenshot folder>
//
// The tests: A the fixture's values clustered by the coarser level (few clusters; its fit has under 10 residual df,
// so a check's p is withheld), B a spatially smooth outcome (residual Moran's I), C a count whose variance is well
// above twice its mean, D a count whose variance is below it, E a 0-or-1 outcome, F an outcome one unit's leaving out
// turns over, G C's count as a Poisson test, H B's outcome clustered (few clusters, residual Moran's I, its LM tests'
// p withheld). At 1440 x 900, light: on each card, parts A to E (hypothesis, estimate,
// ladder and BH line, "Read with care", Next checks) lie inside the first 900 px; the Next checks are exactly the first
// three rules of the fixed table whose condition holds, as this script reads each condition from the logged entry, its
// per-unit values (GET /api/analyses/{id}/units), the codebook's count flag and its saved reruns that finished, in
// table order, and every rule whose condition does not hold is absent; across the eight each rule is shown at least
// once and absent at least once (the rerun rule's absent case needs a finished Stata or R rerun: a named skip where
// neither is found; a Python rerun, or a Stata one whose program is missing, leaves the rule shown); the ladder's
// first cell is named by the logged SE ("clustered", "robust") and line A says "clustered
// by <level> (G)"; the BH-adjusted p is the server's; the receipt's head carries the id on .seal and the recorded
// time, its log line is the server's, and it has the six lines Stated, Plan, Family, Rerun, Anchor, Data and "Not
// shown", the Rerun line saying each language's latest logged rerun event, the Anchor line "not yet" with the log's
// last hash and `anora log verify --anchor`; the new test sits apart under "New test", "a new test: counts in BH", outside the Next checks. On A: the
// wild bootstrap's Next check opens "All checks" and runs it; a check that cannot apply (negative binomial on an OLS
// test) is disabled with its reason, and "N apply of M" counts the enabled; the p rule withholds the diagnostics' p
// with "Show anyway", which puts the server's values back. On H: pressing the Moran Next check twice leaves the LM
// tests' p withheld (the Next check asks a check once and never presses "Show anyway"). On each card, the Code view
// (PLAN_1_0 CONLEYNOTE): beside the Stata and the R code, outside it, a note says the Conley centroids cent_lat and
// cent_lon its comment names are in this level's unit data and names the card's own "Download the data (CSV)"; the
// Python code has none; and with the test's Conley cutoffs taken out of the page's /api/analyses (every run has them
// today), neither has one. Screenshots of the plate light and dark. No causal word, no
// console error, no sideways scroll. Exits 1 on any failure.
const launch = require("./launch.cjs");
const token = require("./token.cjs");
const fs = require("fs");
const path = require("path");
const { execFileSync } = require("child_process");
const FX = require("./fixture.cjs");

const [url, outDir] = process.argv.slice(2);
if (!url || !outDir) {
  console.error("usage: VERIFY_FIXTURE=<fixture.json> node verify_plate.cjs <server url> <screenshot folder>");
  process.exit(2);
}
fs.mkdirSync(outDir, { recursive: true });
const CAUSAL = /\b(effects?|impacts?|leads? to|led to|drives?|driven|driving|causes?|caused|causal|affects?|affected)\b/i;
const TABLE = ["one_unit", "few_clusters", "moran", "binary", "counts", "rerun"];
const failures = [];
const skips = [];
const ok = (m) => console.log(`  ok  ${m}`);
const fail = (c, m) => { failures.push(`${c}: ${m}`); console.log(`  FAIL ${c}: ${m}`); };

async function api(method, p, body, raw) {
  const r = await fetch(new URL(p, url), { method, body: raw ?? (body === undefined ? undefined : JSON.stringify(body)),
    headers: { ...(await token(url)), ...(raw || body === undefined ? {} : { "Content-Type": "application/json" }) } });
  const text = await r.text();
  if (!r.ok) throw new Error(`${method} ${p}: ${r.status} ${text}`);
  return JSON.parse(text);
}
const pause = (ms) => new Promise((r) => setTimeout(r, ms));
async function job(id, what) {
  for (let i = 0; i < 1200; i++) {
    const j = await api("GET", `/api/jobs/${id}`);
    if (j.state === "failed") throw new Error(`${what}: ${j.error}`);
    if (j.state === "done") return j.result;
    await pause(300);
  }
  throw new Error(`${what}: not done`);
}

/** A seeded uniform in [0, 1) (mulberry32), so the made-up values are the same on every run. */
function rng(seed) {
  return () => {
    seed = (seed + 0x6d2b79f5) | 0;
    let t = Math.imul(seed ^ (seed >>> 15), 1 | seed);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

/** plate_values.csv: made-up columns at every unit of the fixture's level, by name. Units are ordered by id; the
 * smooth outcome rises with the unit's place in that order (Testland's ids run column by column), so it is
 * spatially smooth whatever x is. */
async function importValues() {
  const have = await api("GET", "/api/datasets");
  if (have.some((d) => d.key === "plate_values" && d.layer)) return console.log("plate_values: already imported");
  const units = (await api("GET", `/api/levels/${FX.level}/units`)).filter((u) => u.name).sort((a, b) => a.unit_id.localeCompare(b.unit_id));
  const r = rng(20261226);
  const dispersed = [0, 0, 1, 1, 2, 3, 5, 8, 13, 21, 34, 55];
  const rows = units.map((u, i) => {
    const x = +(10 * r()).toFixed(3);
    const xf = i === 0 ? 40 : +(10 * r()).toFixed(3);
    const flip = i === 0 ? 80 : +(10 - 0.5 * xf + 0.6 * (r() - 0.5)).toFixed(3);
    return [u.name, x, +(i / 2 + 0.8 * r()).toFixed(3), dispersed[i % dispersed.length], 4 + (i % 3), (i * 7) % 5 < 2 ? 1 : 0, xf, flip];
  });
  const csv = ["district,plate_x,plate_smooth,n_plate,n_calm,plate_binary,plate_xf,plate_flip"]
    .concat(rows.map((row) => row.map((v) => (typeof v === "string" && /[",]/.test(v) ? `"${v.replace(/"/g, '""')}"` : v)).join(","))).join("\n") + "\n";
  const file = path.join(outDir, "plate_values.csv");
  fs.writeFileSync(file, csv);
  const pre = await api("POST", `/api/datasets?filename=${encodeURIComponent(path.basename(file))}`, undefined, fs.readFileSync(file));
  const columns = csv.split("\n")[0].split(",").slice(1).map((name) => ({ name, count: name.startsWith("n_") }));   // the counts marked so
  await api("POST", "/api/datasets/plate_values/match", { sha256: pre.sha256, filename: pre.filename, level: FX.level, key_column: FX.key_column, by: "name", columns });
  const t = await api("POST", "/api/datasets/plate_values/import");
  if (!t.layer || t.failed) throw new Error(`plate_values: not imported: ${JSON.stringify(t.checks)}`);
  console.log(`plate_values: imported (${t.rows.length} keys)`);
}

const spec = (tag, y, x, more = {}) => ({ statement: `Districts with higher ${x} have higher ${y} (plate ${tag})`, unit: FX.unit,
  y: { key: y, tf: "none" }, x: [{ key: x, tf: "none", sign: "+" }], c: [], model: "ols", se: "hc1", fe: null,
  exposure: null, weights: "contig", k: 6, perms: 199, mperms: 199, seed: 11, places: null, composite: null, ...more });

async function logTest(s) {
  const { job: id } = await api("POST", "/api/conjectures", s);
  const res = await job(id, s.statement);
  return (await api("GET", "/api/analyses")).entries.find((e) => e.id === res.id);
}

/** The wild bootstrap's resolution as anora.stats.wildboot enumerates it (every pattern when 2^G <= 9,999). */
function resolution(G) {
  if (2 ** G <= 9999) {
    const step = 2 / 2 ** G;
    return `${G} clusters: p in steps of ${step >= 0.001 ? step.toFixed(3).replace(/0+$/, "") : step.toPrecision(2)}`;
  }
  return `${G} clusters: 9,999 random sign patterns`;
}

/** Each rule of the table as this script reads it, independently of the server's nextchecks. */
async function expected(e, vars) {
  const ols = e.spec.model === "ols";
  const raw = e.spec.y.tf === "none";
  const y = (await api("GET", `/api/analyses/${e.id}/units`)).y.filter((v) => typeof v === "number");
  const mean = y.reduce((a, b) => a + b, 0) / y.length;
  const variance = y.reduce((a, b) => a + (b - mean) ** 2, 0) / (y.length - 1);
  const countFlag = vars.variables.find((v) => v.key === e.spec.y.key)?.count;
  const top = e.frag?.top?.fit;
  const flips = e.terms.some((t, j) => t.role === "x" && top && typeof top.b[j] === "number" && typeof t.b === "number" && t.b !== 0 && (t.b > 0) !== (top.b[j] > 0));
  const hold = {
    one_unit: ols && flips,
    few_clusters: ols && e.spec.se.startsWith("cl_") && e.G !== null && e.G < 30,
    moran: ols && typeof e.moran?.p === "number" && e.moran.p < 0.05,
    binary: ols && raw && y.every((v) => v === 0 || v === 1),
    counts: raw && !!countFlag && Math.min(...y) >= 0 && y.every((v) => Number.isInteger(v)) && variance > 2 * mean,
    // a saved run that finished: one whose program was missing or that stopped carries its error
    rerun: !["stata", "r"].some((l) => e.runs[l] && !e.runs[l].error),
  };
  return { hold, first: TABLE.filter((k) => hold[k]).slice(0, 3), mean, variance };
}

async function openCard(page, e) {
  await page.locator("[data-host=cj] .cj-view", { hasText: /^Log/ }).click();
  await page.locator("[data-host=cj] .cj-log-table tr", { hasText: e.statement }).locator("button.link", { hasText: "Open" }).click();
  await page.waitForFunction((id) => new RegExp(`Test #${id}\\b`).test(document.querySelector("#cj-title")?.textContent ?? ""), String(e.id), { timeout: 30000 });
  await page.waitForFunction((id) => !document.querySelector("[data-host=cj] .plate-e [aria-busy=true]"), String(e.id), { timeout: 30000 });
  await page.evaluate(() => document.querySelector("[data-host=cj] .offprint")?.closest(".sheet-body")?.scrollTo(0, 0));
  await page.waitForTimeout(300);
}

/** The Code view's note on the Conley centroids (PLAN_1_0 CONLEYNOTE): beside the Stata and R code when the test has
 * Conley SEs, never in the code; none beside the Python code, whose comment names no centroid. */
async function conleyNote(page, ctx, e, want = (e.cuts ?? []).length > 0) {
  const code = page.locator("[data-host=cj] .cj-code");
  const button = (await page.locator("[data-host=cj] .cj-data-csv").innerText().catch(() => "")).trim();
  const got = {};
  for (const name of ["Stata", "R", "Python"]) {
    await code.locator(".cj-langs button", { hasText: new RegExp(`^${name}$`) }).click();
    await code.locator("pre.cj-codeblock[aria-busy=false]").waitFor({ timeout: 60000 });
    const note = code.locator(".cj-conley-note");
    got[name] = { note: (await note.count()) ? (await note.innerText()).replace(/\s+/g, " ") : null,
      inPre: await code.locator("pre .cj-conley-note").count(), pre: await code.locator("pre").innerText() };
  }
  const bad = [];
  for (const name of ["Stata", "R"]) {
    const { note, inPre, pre } = got[name];
    if (!pre.includes("cent_lat")) bad.push(`the ${name} code's comment does not name cent_lat`);
    if (!want) { if (note !== null) bad.push(`a note beside the ${name} code of a test without Conley cutoffs: "${note}"`); continue; }
    if (!note) { bad.push(`no note beside the ${name} code`); continue; }
    if (inPre || pre.includes(note.slice(0, 40))) bad.push(`the ${name} note is inside the code`);
    if (!/cent_lat and cent_lon/.test(note) || !/this level’s unit data/.test(note)) bad.push(`the ${name} note: "${note}"`);
    if (button !== "Download the data (CSV)" || !note.includes(`“${button}” under “The result in full”`)) bad.push(`the ${name} note names "${note}", the card's button is "${button}"`);
  }
  if (got.Python.note !== null) bad.push(`a note beside the Python code: "${got.Python.note}"`);
  await code.locator(".cj-langs button", { hasText: /^Stata$/ }).click();
  if (bad.length) bad.forEach((b) => fail(ctx, b));
  else ok(want ? `Code view: beside the Stata and R code, "${got.Stata.note}"; none beside Python` : "Code view: no Conley note without Conley cutoffs");
}

const seen = Object.fromEntries(TABLE.map((k) => [k, { shown: 0, absent: 0 }]));

async function card(page, tag, e, vars, extra) {
  const ctx = `test ${tag} (#${e.id})`;
  console.log(`\n${ctx}: ${e.statement}`);
  await openCard(page, e);
  const want = await expected(e, vars);
  const facts = await api("GET", `/api/analyses/${e.id}/plate`);
  // A to E inside the first screen
  const boxes = await page.evaluate(() => {
    const q = (sel) => [...document.querySelectorAll(`[data-host=cj] .plate ${sel}`)].map((el) => { const r = el.getBoundingClientRect(); return { top: r.top, bottom: r.bottom, h: r.height }; });
    return { A: q(".plate-a"), B: q(".plate-b"), C: q(".plate-c, .plate-nop, .plate-bh"), D: q(".plate-d"), E: q(".plate-e") };
  });
  const out = Object.entries(boxes).filter(([, bs]) => !bs.length || bs.some((b) => b.top < 0 || b.bottom > 900 || b.h === 0));
  if (out.length) fail(ctx, `parts outside the first 900 px: ${out.map(([k, bs]) => `${k} ${JSON.stringify(bs)}`).join("; ")}`);
  else ok(`parts A–E inside 900 px (E ends at ${Math.round(Math.max(...boxes.E.map((b) => b.bottom)))} px)`);
  // the Next checks: the first three that hold, in table order; the rest absent
  const shown = await page.locator("[data-host=cj] .plate-next .plate-nc").evaluateAll((bs) => bs.map((b) => ({ rule: b.dataset.rule, text: b.textContent.trim() })));
  const rules = shown.map((s) => s.rule);
  if (JSON.stringify(rules) !== JSON.stringify(want.first)) fail(ctx, `Next checks ${JSON.stringify(rules)}; the table's first three that hold ${JSON.stringify(want.first)} (${JSON.stringify(want.hold)}; mean ${want.mean.toFixed(2)}, variance ${want.variance.toFixed(2)})`);
  else ok(`Next checks ${JSON.stringify(rules)}: the first three that hold of ${JSON.stringify(TABLE.filter((k) => want.hold[k]))}`);
  for (const k of TABLE) {
    if (rules.includes(k)) seen[k].shown++;
    else if (!want.hold[k]) seen[k].absent++;
  }
  const serverFired = facts.rules.filter((r) => r.fired).map((r) => r.rule);
  const mine = TABLE.filter((k) => want.hold[k]);
  if (JSON.stringify(serverFired) !== JSON.stringify(mine)) fail(ctx, `the server's rules ${JSON.stringify(serverFired)}, this script's ${JSON.stringify(mine)}`);
  const one = shown.find((s) => s.rule === "one_unit");
  if (one && !one.text.includes(`without ${e.frag.top.name} the estimate changes sign`)) fail(ctx, `one unit: "${one.text}", not named as the log's view names it (${e.frag.top.name})`);
  else if (one) ok(`"${one.text}"`);
  const wb = shown.find((s) => s.rule === "few_clusters");
  if (wb && !wb.text.includes(resolution(e.G))) fail(ctx, `the bootstrap's resolution: "${wb.text}", want "${resolution(e.G)}"`);
  else if (wb) ok(`"${wb.text}"`);
  // the ladder, line A, the BH line
  const first = (await page.locator("[data-host=cj] .plate-ladder li").first().locator("span").innerText().catch(() => "")).trim();
  const wantFirst = e.spec.se.startsWith("cl_") ? "clustered" : e.spec.se === "classical" ? "classical" : "robust";
  if (!e.few && first !== wantFirst) fail(ctx, `the ladder's first cell "${first}", want "${wantFirst}"`);
  else if (!e.few) ok(`the ladder's first cell: "${first}"`);
  const meta = (await page.locator("[data-host=cj] .plate-meta").innerText()).replace(/\s+/g, " ");
  if (e.spec.se.startsWith("cl_")) {
    const lv = vars.units.find((u) => u.key === e.spec.se.slice(3))?.name;
    if (!meta.includes(`clustered by ${lv} (${e.G})`)) fail(ctx, `line A "${meta}" lacks "clustered by ${lv} (${e.G})"`);
    else ok(`line A: "…clustered by ${lv} (${e.G})"`);
  }
  const j = e.terms.findIndex((t) => t.role === "x");
  const bh = (await page.locator("[data-host=cj] .plate-bh-p").first().innerText().catch(() => "")).replace(/^, /, "");
  const bhWant = e.bh[j] === null ? "—" : e.bh[j] < 0.0001 ? "< 0.0001" : e.bh[j].toFixed(4);
  if (!e.few && bh !== bhWant) fail(ctx, `BH-adjusted ${bh}, the server's ${bhWant}`);
  // the receipt
  const rc = await page.evaluate(() => {
    const r = document.querySelector("[data-host=cj] .plate-receipt");
    return { dts: [...r.querySelectorAll("dt")].map((d) => d.textContent.trim()), head: r.querySelector(".plate-r-head dd")?.textContent.replace(/\s+/g, " ") ?? "",
      seal: r.querySelector(".plate-r-head .seal")?.textContent ?? "", when: r.querySelector(".plate-r-head .seal-soft")?.textContent ?? "",
      not: r.querySelector(".plate-not")?.textContent ?? "" };
  });
  const six = ["Receipt", "Stated", "Plan", "Family", "Rerun", "Anchor", "Data"];
  if (JSON.stringify(rc.dts) !== JSON.stringify(six)) fail(ctx, `the receipt's lines ${JSON.stringify(rc.dts)}`);
  else if (!rc.seal.startsWith(`${e.id} · `) || !rc.when.startsWith(String(e.ts).replace("T", " ").slice(0, 16))) fail(ctx, `the receipt's head: seal "${rc.seal}", time "${rc.when}"`);
  else if (!rc.head.includes(`log line ${facts.line} of ${facts.lines}`)) fail(ctx, `the receipt's head "${rc.head}" lacks log line ${facts.line} of ${facts.lines}`);
  else if (!rc.not.startsWith("Not shown:")) fail(ctx, `no "Not shown" line: ${rc.not}`);
  else ok(`receipt: ${rc.head}; ${rc.dts.slice(1).join(", ")}; Not shown`);
  // the Rerun line says the log's rerun events (the rule's source), the Anchor line is "not yet" with its action
  const line = (dt) => page.locator("[data-host=cj] .plate-receipt dl > div", { has: page.locator(`dt:text-is("${dt}")`) }).locator("dd").innerText().then((t) => t.replace(/\s+/g, " "));
  const rerunLine = await line("Rerun");
  const said = [["stata", "Stata"], ["r", "R"], ["python", "Python"]].map(([l, name]) => {
    const r = facts.reruns.filter((x) => x.lang === l).at(-1);
    const prog = [name, r?.version].filter(Boolean).join(" ");
    return !r ? `${name} not rerun` : typeof r.worst !== "number" ? `${prog} ${r.ok ? "agrees" : "did not finish"} (line ${r.line})`
      : `${prog} ${r.ok ? "agrees" : "differs"}, largest relative difference ${r.worst.toExponential(0)} (line ${r.line})`;
  });
  if (!e.error && !e.stale && said.some((w) => !rerunLine.includes(w))) fail(ctx, `the Rerun line "${rerunLine}" does not say the log's reruns: ${JSON.stringify(said)}`);
  else if (!e.error && !e.stale) ok(`Rerun: "${rerunLine}"`);
  const anchor = await line("Anchor");
  if (!anchor.startsWith("not yet anchored") || !anchor.includes(facts.last) || !anchor.includes("anora log verify --anchor")) fail(ctx, `the Anchor line "${anchor}"`);
  // the new test, apart
  const nt = await page.evaluate(() => {
    const n = document.querySelector("[data-host=cj] .plate-new");
    return n ? { text: n.textContent, inside: !!n.closest(".plate-next") } : null;
  });
  if (!e.stale && (!nt || nt.inside || !/New test/.test(nt.text) || !/a new test: counts in BH/.test(nt.text))) fail(ctx, `the new test: ${JSON.stringify(nt)}`);
  // no causal word, no sideways scroll
  const text = (await page.evaluate(() => {
    const c = document.querySelector("[data-host=cj] .offprint").cloneNode(true);
    c.querySelectorAll("pre").forEach((p) => p.remove());
    return c.innerText;
  })).replace(/fixed[ -]effects?/gi, "");
  if (CAUSAL.test(text)) fail(ctx, `a causal word: "${text.match(CAUSAL)[0]}"`);
  const sw = await page.evaluate(() => document.scrollingElement.scrollWidth - document.scrollingElement.clientWidth);
  if (sw > 0) fail(ctx, `the page scrolls sideways by ${sw} px`);
  if (!e.stale && !e.error) await conleyNote(page, ctx, e);
  if (extra) await extra(ctx);
}

(async () => {
  execFileSync(process.execPath, [path.join(__dirname, "fixture.cjs"), url], { stdio: "inherit" });
  await importValues();
  const vars = await api("GET", "/api/variables");
  const cl = `cl_${FX.fe}`;
  const T = {};
  T.A = await logTest(spec("A", "test_outcome", "test_value", { se: cl }));
  T.B = await logTest(spec("B", "plate_smooth", "plate_x"));
  T.C = await logTest(spec("C", "n_plate", "plate_x"));
  T.D = await logTest(spec("D", "n_calm", "plate_x"));
  T.E = await logTest(spec("E", "plate_binary", "plate_x"));
  T.F = await logTest(spec("F", "plate_flip", "plate_xf"));
  T.G = await logTest(spec("G", "n_plate", "plate_x", { model: "poisson", se: "robust" }));
  T.H = await logTest(spec("H", "plate_smooth", "plate_x", { se: cl }));
  // a Python rerun of D leaves the rule shown; so does a Stata rerun of E where Stata is missing (logged, not
  // finished); an R rerun of B, where Rscript is found, takes it away
  await job((await api("POST", `/api/analyses/${T.D.id}/run/python`)).job, "the Python rerun");
  const tools = await api("GET", "/api/tools");
  if (!tools.stata?.found) await job((await api("POST", `/api/analyses/${T.E.id}/run/stata`)).job, "the Stata rerun");
  if (tools.r.found && !tools.r.missing?.length) await job((await api("POST", `/api/analyses/${T.B.id}/run/r`)).job, "the R rerun");
  else skips.push("the rerun rule's absent case: no Rscript (with sandwich and lmtest) here, so no Stata or R rerun can be logged");
  const entries = (await api("GET", "/api/analyses")).entries;
  for (const k of Object.keys(T)) T[k] = entries.find((e) => e.id === T[k].id);

  const browser = await launch();
  const errors = [];
  const watch = (page) => {
    page.on("console", (m) => m.type() === "error" && !/tiles\.openfreemap|ERR_TUNNEL|net::ERR/.test(m.text()) && errors.push(m.text()));
    page.on("pageerror", (err) => errors.push(err.message));
  };
  try {
    const context = await browser.newContext({ viewport: { width: 1440, height: 900 }, colorScheme: "light" });
    const page = await context.newPage();
    watch(page);
    await page.goto(url, { waitUntil: "domcontentloaded" });
    await page.waitForSelector(".rail-item[data-section=test]", { timeout: 60000 });
    if (!(await page.locator("#section-panel[data-section=test]:not([hidden])").count())) await page.locator(".rail-item[data-section=test]").click();
    await card(page, "A", T.A, vars, async (ctx) => {
      await page.screenshot({ path: path.join(outDir, "plate-light.png") });
      // a check that cannot apply, disabled with its reason; the count of those that apply
      const sum = (await page.locator("[data-host=cj] .plate-all > summary").innerText()).replace(/\s+/g, " ");
      const rows = await page.locator("[data-host=cj] .plate-check").evaluateAll((ls) => ls.map((l) => ({ id: l.dataset.check, off: l.classList.contains("is-off"), why: l.querySelector(".plate-check-why")?.textContent ?? null })));
      const nb = rows.find((r) => r.id === "negbin");
      const apply = rows.filter((r) => !r.off).length;
      if (!nb?.off || nb.why !== "for a Poisson test; this test is OLS") fail(ctx, `negative binomial on an OLS test: ${JSON.stringify(nb)}`);
      else if (sum !== `All checks (${apply} apply of ${rows.length})`) fail(ctx, `"${sum}"; ${apply} enabled of ${rows.length}`);
      else ok(`"${sum}"; negative binomial disabled: "${nb.why}"`);
      if (await page.locator("[data-host=cj] .plate-all").getAttribute("open") !== null) fail(ctx, "All checks open before any click");
      // the wild bootstrap's Next check opens All checks and runs it
      await page.locator("[data-host=cj] .plate-nc[data-rule=few_clusters]").click();
      await page.locator("[data-host=cj] [data-check=wildboot] table").waitFor({ timeout: 120000 })
        .then(() => ok("the Next check opened All checks and ran the wild cluster bootstrap"), () => fail(ctx, "the wild bootstrap's Next check ran nothing"));
      if (await page.locator("[data-host=cj] .plate-all").getAttribute("open") === null) fail(ctx, "All checks still closed");
      const moved = await page.evaluate(() => document.querySelector("[data-host=cj] .plate-card")?.closest(".sheet")?.scrollTop ?? 0);
      if (moved) fail(ctx, `going to the check moved the sheet itself by ${moved} px, not its body`);
      // the p rule: the diagnostics' p withheld on this fit's df, with Show anyway
      const d = await api("GET", `/api/analyses/${T.A.id}/diagnostics`);
      const diag = page.locator("[data-host=cj] [data-check=diagnostics]");
      await diag.getByRole("button", { name: "VIF, heteroskedasticity, normality and RESET" }).click();
      const note = diag.locator(".p-rule.is-withheld");
      await note.waitFor({ timeout: 60000 }).catch(() => {});
      const nt = (await note.innerText().catch(() => "")).replace(/\s+/g, " ");
      if (!d.p_rule?.withheld || !nt.startsWith(d.p_rule.text.replace(/\s+/g, " ").slice(0, 40))) fail(ctx, `the p rule: "${nt}"; the server's ${JSON.stringify(d.p_rule)}`);
      else ok(`the p rule withholds: "${nt.slice(0, 110)}…"`);
      const bpCell = async () => diag.locator("table.cj-table", { hasText: "Breusch–Pagan" }).locator("tbody tr", { hasText: "Breusch–Pagan" }).locator("td").last().innerText().catch(() => "?");
      const before = await bpCell();
      await page.screenshot({ path: path.join(outDir, "plate-p-rule.png") });
      await note.getByRole("button", { name: "Show anyway" }).click().catch(() => fail(ctx, "no Show anyway"));
      await diag.locator(".p-rule:not(.is-withheld)").waitFor({ timeout: 10000 }).catch(() => {});
      const after = await bpCell();
      const bpWant = d.p_rule?.values?.find(([at]) => at.join(".") === "bp.p")?.[1];
      const fpw = (p) => (p < 0.0001 ? "< 0.0001" : p.toFixed(4));
      if (before !== "—" || typeof bpWant !== "number" || after !== fpw(bpWant)) fail(ctx, `Breusch–Pagan p ${before} then ${after}; the server's ${bpWant}`);
      else ok(`Show anyway: Breusch–Pagan p — then ${after}, as the server computed it`);
    });
    for (const k of ["B", "C", "D", "E", "F", "G"]) await card(page, k, T[k], vars);
    await card(page, "H", T.H, vars, async (ctx) => {
      // the Moran Next check twice: the LM tests are asked once, and their withheld p stays withheld
      const nc = page.locator("[data-host=cj] .plate-nc[data-rule=moran]");
      if (!(await nc.count())) return fail(ctx, "no Moran Next check to press twice");
      const lm = page.locator("[data-host=cj] [data-check=lm]");
      const first = async () => lm.locator("table.cj-table tbody tr").first().locator("td").last().innerText().catch(() => "?");
      await nc.click();
      await lm.locator(".p-rule.is-withheld").waitFor({ timeout: 60000 }).catch(() => {});
      const once = await first();
      await nc.click();
      await page.waitForTimeout(800);
      const twice = await first();
      const shownAnyway = await lm.locator(".p-rule:not(.is-withheld)").count();
      if (once !== "—" || twice !== "—" || shownAnyway) fail(ctx, `the LM tests' p after one press "${once}", after two "${twice}"${shownAnyway ? ", shown anyway" : ""}`);
      else ok("the Moran Next check pressed twice: the LM tests' p still withheld");
    });
    console.log("");
    for (const k of TABLE) {
      if (!seen[k].shown) fail("coverage", `the rule ${k} was never shown`);
      if (!seen[k].absent && !(k === "rerun" && skips.length)) fail("coverage", `the rule ${k} was never absent`);
    }
    ok(`each rule shown and absent: ${TABLE.map((k) => `${k} ${seen[k].shown}/${seen[k].absent}`).join(", ")}`);
    await context.close();
    // dark: the same plate
    const dark = await browser.newContext({ viewport: { width: 1440, height: 900 }, colorScheme: "dark" });
    const dp = await dark.newPage();
    watch(dp);
    await dp.goto(url, { waitUntil: "domcontentloaded" });
    await dp.waitForSelector(".rail-item[data-section=test]", { timeout: 60000 });
    if (!(await dp.locator("#section-panel[data-section=test]:not([hidden])").count())) await dp.locator(".rail-item[data-section=test]").click();
    await openCard(dp, T.B);
    await dp.screenshot({ path: path.join(outDir, "plate-dark.png") });
    await openCard(dp, T.A);
    await dp.screenshot({ path: path.join(outDir, "plate-dark-clustered.png") });
    ok("dark screenshots");
    await dark.close();
    // a test without Conley cutoffs: none is logged today, so the page's /api/analyses has B's taken out
    const bare = await browser.newContext({ viewport: { width: 1440, height: 900 }, colorScheme: "light" });
    const bp = await bare.newPage();
    watch(bp);
    await bp.route((u) => u.pathname.endsWith("/api/analyses"), async (route) => {
      const r = await route.fetch();
      const body = await r.json();
      for (const x of body.entries ?? []) if (x.id === T.B.id) x.cuts = [];
      await route.fulfill({ response: r, json: body });
    });
    await bp.goto(url, { waitUntil: "domcontentloaded" });
    await bp.waitForSelector(".rail-item[data-section=test]", { timeout: 60000 });
    if (!(await bp.locator("#section-panel[data-section=test]:not([hidden])").count())) await bp.locator(".rail-item[data-section=test]").click();
    await openCard(bp, T.B);
    await conleyNote(bp, `test B (#${T.B.id}) without its cutoffs`, T.B, false);
    await bare.close();
  } catch (err) {
    fail("browser", err.message.split("\n")[0]);
  } finally {
    if (errors.length) fail("console", JSON.stringify(errors.slice(0, 5)));
    else ok("no console errors");
    await browser.close();
  }
  for (const s of skips) console.log(`  skip ${s}`);
  console.log(`\n${failures.length ? `${failures.length} FAILURE(S)` : "all passed"}${skips.length ? ` (${skips.length} skipped)` : ""}; screenshots in ${outDir}`);
  for (const f of failures) console.log(`  ${f}`);
  process.exit(failures.length ? 1 : 0);
})().catch((e) => { console.log(`setup failed: ${e.message}`); process.exit(1); });
