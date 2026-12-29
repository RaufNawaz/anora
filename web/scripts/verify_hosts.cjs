// A hosts check over every request Anora makes or permits (docs/PLAN_1_0.md, F15), and the privacy test of the
// network ledger and the Content-Security-Policy (PLAN_1_0 0.3, decision 11): the requests the page makes
// (Playwright's request event, so the tiles the browser fetches count) and the requests the server makes (the server
// started with its proxy variables pointing at tools/ci/record_proxy.py, which records each attempt and refuses it).
// With the bundled basemap (the default), no OpenFreeMap grant and no AI connected, loading the page, opening every
// section of the rail and every level, running a test and exporting a package may reach no host but 127.0.0.1
// (localhost). The served page's policy names no other host in connect-src or img-src, and a fetch to another host
// from the page (https://example.org) is refused by it: the fetch rejects, the page sees a securitypolicyviolation
// for connect-src, and the ledger (GET /api/ledger) gains a "blocked" line for the host, which Settings' Network group
// (Network.tsx) then shows as a row, one row for each of the route's lines. With R's packages absent,
// installed after a yes and present (VERIFY_FAKE_R=1 and the server's ANORA_RSCRIPT at tools/ci/fake_rscript.py, which
// browser_checks.sh sets; skipped, saying so, without it): the test's R rerun is refused with the ask and nothing is
// installed until the yes (POST /api/tools/r/install), which is an "install" line naming R's repository; then the
// rerun runs and is a "may use the network" line; and none of it reaches a host but 127.0.0.1. The stand-in R contacts
// no host, so this checks Anora's side of R, not R's own requests.
//
//   python tools/ci/record_proxy.py 8790 /tmp/ci/hosts.txt &
//   P=http://127.0.0.1:8790; HTTP_PROXY=$P HTTPS_PROXY=$P http_proxy=$P https_proxy=$P \
//     NO_PROXY=127.0.0.1,localhost no_proxy=127.0.0.1,localhost ANORA_SETTINGS_DIR=/tmp/ci/settings \
//     anora open --project /tmp/ci/hosts --port 8750 --no-browser &
//   VERIFY_LINK=<the one-time link it printed> \
//     node web/scripts/verify_hosts.cjs http://127.0.0.1:8750/ /tmp/shots /tmp/ci/hosts.txt
//
// All four proxy variables, because Python reads the lower-case ones first, and NO_PROXY no wider than this machine,
// or a host it names never reaches the proxy. The record is read whole: record_proxy.py starts it empty, so what the
// server tried while it started counts. Last, a canary proves the proxy is in the server's path: an AI connected at
// https://hosts-canary.invalid/v1 is asked for its models (the one request the server makes on its own), then
// disconnected; the check fails unless that host is in the record, and leaves it out of the tally. A THROWAWAY COPY of a
// project with the fixture's two datasets imported (node web/scripts/fixture.cjs <server url>): the test is logged and
// the package written into it. Exits 1 on any other host, naming each and what asked for it.
const launch = require("./launch.cjs");
const token = require("./token.cjs");
const fs = require("fs");
const path = require("path");

const [url, outDir, record] = process.argv.slice(2);
if (!url || !outDir || !record) {
  console.error("usage: node verify_hosts.cjs <server url> <screenshot folder> <record_proxy's record file>");
  process.exit(2);
}
fs.mkdirSync(outDir, { recursive: true });
// The project's names come from VERIFY_FIXTURE (fixture.cjs; Pakistan's by default).
const FX = require("./fixture.cjs");
const ALLOWED = new Set(["127.0.0.1", "localhost"]);
const ELSEWHERE = "example.org";    // the host the page is made to fetch, which its policy must refuse
const CANARY = "hosts-canary.invalid";   // reserved (RFC 2606): it resolves nowhere, and only the canary asks for it
const SECTIONS = ["data", "explore", "plan", "test", "code", "paper", "ai", "settings"];
const failures = [];
const fail = (ctx, msg) => { failures.push(`${ctx}: ${msg}`); console.log(`  FAIL ${msg}`); };
const ok = (msg) => console.log(`  ok   ${msg}`);

async function api(method, p, body) {
  const r = await fetch(new URL(p, url), {
    method, body: body === undefined ? undefined : JSON.stringify(body),
    headers: { ...(await token(url)), ...(body === undefined ? {} : { "Content-Type": "application/json" }) },
  });
  const text = await r.text();
  if (r.status >= 400) throw new Error(`${method} ${p}: ${r.status} ${text}`);
  return text ? JSON.parse(text) : null;
}

/** A test's rerun in R, waited for: the job's state and result. */
async function rerunR(id) {
  const { job } = await api("POST", `/api/analyses/${id}/run/r`);
  for (let i = 0; i < 240; i++) {
    const j = await api("GET", `/api/jobs/${job}`);
    if (j.state === "done" || j.state === "failed") return j;
    await new Promise((r) => setTimeout(r, 500));
  }
  throw new Error("the R rerun did not finish in 120 s");
}

/** R's packages absent, installed after a yes, then present (the header): Anora asks first and installs after a yes. */
async function rSteps(ctx, id) {
  const kinds = async (kind) => (await api("GET", "/api/ledger")).lines.filter((l) => l.kind === kind);
  const tools = await api("GET", "/api/tools");
  if (!tools.r.found || JSON.stringify(tools.r.missing) !== JSON.stringify(["sandwich", "lmtest"])) {
    fail(ctx, `R's packages absent: /api/tools says ${JSON.stringify(tools.r)}`);
    return;
  }
  const absent = await rerunR(id);
  const asked = `${absent.error ?? ""} ${absent.result?.error ?? ""}`;
  if (!/R is missing sandwich, lmtest/.test(asked)) fail(ctx, `R's packages absent: the rerun did not ask first (${asked.trim()})`);
  else if ((await kinds("install")).length || (await kinds("may")).length) fail(ctx, "R's packages absent: an install or a run before any yes");
  else ok("R's packages absent: the rerun asks first, and nothing is installed or run");
  const got = await api("POST", "/api/tools/r/install", { packages: ["sandwich", "lmtest"] });
  const installs = await kinds("install");
  if (got.missing.length || installs.length !== 1) fail(ctx, `after a yes: ${JSON.stringify(got)}, install lines ${JSON.stringify(installs)}`);
  else ok(`after a yes: sandwich and lmtest installed, one ledger line (${installs[0].host}: ${installs[0].action})`);
  const present = await rerunR(id);
  const ran = `${present.error ?? ""} ${present.result?.error ?? ""}`;
  const may = (await kinds("may")).filter((l) => l.action === "R: a rerun of a logged test");
  if (/is missing/.test(ran) || may.length !== 1) fail(ctx, `R's packages present: the rerun (${ran.trim()}), may lines ${JSON.stringify(may)}`);
  else ok("R's packages present: the rerun ran, one \"may use the network\" line naming no test");
}

/** Open a section from the rail unless it is open already. */
async function openSection(page, id) {
  await page.waitForSelector(`.rail-item[data-section=${id}]`, { timeout: 60000 });
  if (!(await page.locator(`#section-panel[data-section=${id}]:not([hidden])`).count())) await page.locator(`.rail-item[data-section=${id}]`).click();
  await page.waitForSelector(`#section-panel[data-section=${id}]:not([hidden])`, { timeout: 30000 });
}

/** The map drawn and still (the test hooks verify.cjs waits on), or 60 s. */
async function idle(page) {
  await page.waitForFunction(() => window.__anoraMapIdle, null, { timeout: 60000 }).catch(() => {});
  await page.evaluate(() => Promise.race([window.__anoraMapIdle?.(), new Promise((r) => setTimeout(r, 60000))])).catch(() => {});
}

(async () => {
  const ctx = "hosts";
  const seen = new Map();          // host -> { n, what: first request }
  const note = (host, what) => {
    const s = seen.get(host) ?? { n: 0, what };
    s.n += 1;
    seen.set(host, s);
  };
  const browser = await launch();
  try {
    const ai = await api("GET", "/api/ai");
    if (ai.connection) throw new Error(`an AI is connected (${ai.connection.base_url}): the check is of a project with no AI grant`);
    ok("no AI connected");
    const net = await api("GET", "/api/network");
    if (net.grants.openfreemap) throw new Error("OpenFreeMap is permitted: the check is of the bundled basemap with no grant");
    ok("OpenFreeMap not permitted (the bundled basemap)");
    const context = await browser.newContext({ viewport: { width: 1400, height: 900 } });
    // The hexagons on, as Settings' "Hexagons: Always on" keeps them (PLAN_1_0 0.3): on software WebGL, as here, they
    // start off, and their requests are this check's too. In the settings file, and in the browser's first-paint copy.
    await api("PUT", "/api/settings", { hexagons: "on" });
    await context.addInitScript(() => {
      const o = JSON.parse(localStorage.getItem("anora.settings") || "{}");
      if (o.hexagons !== "on") localStorage.setItem("anora.settings", JSON.stringify({ v: 1, ...o, hexagons: "on" }));
    });
    const page = await context.newPage();
    let probing = false;              // the refused fetch below is the policy's test, counted apart
    page.on("request", (r) => {
      const u = new URL(r.url());
      if (u.protocol === "data:" || u.protocol === "blob:") return;
      if (probing && u.hostname === ELSEWHERE) return;
      note(u.hostname, `page ${r.method()} ${r.url().slice(0, 120)}`);
    });
    const violations = [];
    await page.exposeFunction("__anoraViolation", (v) => violations.push(v));
    await page.addInitScript(() => document.addEventListener("securitypolicyviolation",
      (e) => window.__anoraViolation({ uri: e.blockedURI, directive: e.effectiveDirective })));
    const served = await page.request.get(url);
    const policy = Object.fromEntries((served.headers()["content-security-policy"] ?? "").split(";").map((d) => d.trim().split(/\s+/))
      .filter((d) => d[0]).map(([k, ...v]) => [k, v]));
    if (!policy["default-src"]) fail(ctx, "the served page carries no Content-Security-Policy");
    else {
      const hosts = ["connect-src", "img-src"].flatMap((d) => (policy[d] ?? ["(none)"]).filter((v) => /^https?:|\*/.test(v) || v === "(none)"));
      if (policy["default-src"].join(" ") !== "'self'" || hosts.length) fail(ctx, `the policy allows more than this server: ${JSON.stringify(policy)}`);
      else ok(`the served page's policy: default-src 'self', connect-src ${policy["connect-src"].join(" ")}, img-src ${policy["img-src"].join(" ")}`);
    }
    await page.goto(url, { waitUntil: "domcontentloaded" });
    await idle(page);
    ok("the page loaded and the map is still");
    for (const b of await page.locator(".level-btn").all()) {
      await b.click();
      await idle(page);
    }
    if (!(await page.locator(".level-btn", { hasText: "Hexagons" }).count())) fail(ctx, "no Hexagons button: the hexagons were not drawn");
    else ok(`every level and the hexagons drawn (${await page.locator(".level-btn").count()} buttons)`);
    for (const id of SECTIONS) await openSection(page, id).catch((e) => fail(ctx, `section ${id}: ${e.message.split("\n")[0]}`));
    ok(`every section of the rail opened (${SECTIONS.join(", ")})`);
    if (violations.length) fail(ctx, `the policy refused the app's own requests: ${JSON.stringify(violations.slice(0, 5))}`);
    else ok("the policy refused nothing the app asked for");

    // The policy's own test: a fetch to another host from the page is refused, seen by the page and the ledger.
    probing = true;
    const got = await page.evaluate((h) => fetch(`https://${h}/`).then(() => "fetched", (e) => `rejected: ${e.message}`), ELSEWHERE);
    await page.waitForTimeout(500);
    probing = false;
    const v = violations.find((x) => x.uri.includes(ELSEWHERE));
    if (!got.startsWith("rejected")) fail(ctx, `a fetch to ${ELSEWHERE} from the page was not refused (${got})`);
    else if (!v || v.directive !== "connect-src") fail(ctx, `no securitypolicyviolation for ${ELSEWHERE} in connect-src: ${JSON.stringify(violations)}`);
    else ok(`a fetch to ${ELSEWHERE} from the page ${got}, a securitypolicyviolation (${v.directive}, ${v.uri})`);
    let blocked = null;
    for (let i = 0; i < 20 && !blocked; i++) {
      blocked = (await api("GET", "/api/ledger")).lines.find((l) => l.kind === "blocked" && l.host === ELSEWHERE);
      if (!blocked) await new Promise((r) => setTimeout(r, 250));
    }
    if (!blocked) fail(ctx, `the ledger has no "blocked" line for ${ELSEWHERE}`);
    else ok(`the ledger lists it: ${JSON.stringify(blocked)}`);
    // Settings' Network group (Network.tsx) shows the ledger as the route gives it: read again, the blocked line is a
    // row naming the host, and there is a row for each line (up to the 50 it shows before "Show all").
    await openSection(page, "settings");
    const group = page.locator(".settings-sheet section[aria-labelledby=settings-network]");
    const was = (await api("GET", "/api/ledger")).lines.length;
    await group.locator("button", { hasText: "Read it again" }).click();
    const row = group.locator(".settings-ledger tbody tr", { hasText: ELSEWHERE });
    await row.first().waitFor({ timeout: 15000 }).catch(() => {});
    const cells = (await row.count()) ? await row.first().locator("td").allInnerTexts() : [];
    const rows = await group.locator(".settings-ledger tbody tr").count();
    const lines = (await api("GET", "/api/ledger")).lines.length;      // a line may come between the two reads
    if (cells[1] !== "Blocked" || cells[2] !== ELSEWHERE || rows < Math.min(was, 50) || rows > Math.min(lines, 50)) {
      fail(ctx, `Settings' ledger: the row for ${ELSEWHERE} ${JSON.stringify(cells)}, ${rows} rows for the route's ${lines} lines`);
    } else ok(`Settings' ledger shows it: "${cells.join(" | ")}", ${rows} rows for the route's ${lines} lines`);
    await page.screenshot({ path: path.join(outDir, "hosts-sections.png") });

    // A test, run and shown; a package exported and downloaded.
    const spec = {
      statement: "Hosts check", unit: FX.unit, y: { key: "test_outcome", tf: "none" }, x: [{ key: "test_value", tf: "none", sign: "+" }],
      c: [], model: "ols", se: "hc1", fe: null, exposure: null, weights: "contig", k: 6, perms: 199, mperms: 199, seed: 5,
      places: null, composite: null,
    };
    const { job } = await api("POST", "/api/conjectures", spec);
    let id = null;
    for (let i = 0; i < 300 && id === null; i++) {
      const j = await api("GET", `/api/jobs/${job}`);
      if (j.state === "failed") throw new Error(`the test was not run: ${j.error}`);
      if (j.state === "done") id = j.result.id;
      else await new Promise((r) => setTimeout(r, 500));
    }
    if (id === null) throw new Error("the test did not finish in 150 s");
    await page.reload({ waitUntil: "domcontentloaded" });
    await openSection(page, "test");
    await page.locator("[data-host=cj] .cj-view", { hasText: /^Log/ }).click();
    await page.locator("[data-host=cj]", { hasText: "Hosts check" }).first().waitFor({ timeout: 60000 })
      .then(() => ok(`test #${id} run and listed in the log`), () => fail(ctx, `test #${id} is not in the log`));
    if (process.env.VERIFY_FAKE_R) await rSteps(ctx, id);
    else ok("R's steps skipped: VERIFY_FAKE_R is not set (browser_checks.sh sets it, with its stand-in R)");
    const ex = await api("POST", "/api/export");
    const zip = await page.evaluate(async (d) => (await fetch(d)).ok, ex.download);
    if (!zip) fail(ctx, `the package's zip ${ex.download} did not download`);
    else ok(`a package exported (${ex.name}) and its zip downloaded`);
    await page.screenshot({ path: path.join(outDir, "hosts-result.png") });
    await context.close();
    // The canary: one request the server must send through the recording proxy (refused there, so a 502 here).
    await api("POST", "/api/ai/connect", { provider: "openai", model: "canary", base_url: `https://${CANARY}/v1`, key: null });
    await api("POST", "/api/ai/models").then(() => fail(ctx, `the canary's models came back from ${CANARY}`), () => {});
    await api("POST", "/api/ai/disconnect");
    // The ledger saw what the proxy saw: the canary's request is a line, and no other request left the server.
    const asked = (await api("GET", "/api/ledger")).lines.filter((l) => l.kind === "request");
    if (!asked.some((l) => l.host === CANARY)) fail(ctx, `the ledger has no line for the canary's request to ${CANARY}`);
    else ok(`the ledger lists the canary's request (${asked.find((l) => l.host === CANARY).action})`);
    const others = asked.filter((l) => l.host !== CANARY);
    if (others.length) fail(ctx, `the ledger lists requests to ${others.map((l) => `${l.host} (${l.action})`).join("; ")}`);
    else ok("the ledger lists no other request");
  } catch (e) {
    fail(ctx, e.message.split("\n")[0]);
  } finally {
    await browser.close();
  }
  // What the server tried, through the recording proxy.
  const all = fs.existsSync(record) ? fs.readFileSync(record, "utf8").split("\n").filter(Boolean) : [];
  if (!fs.existsSync(record)) fail(ctx, `no record at ${record}: is tools/ci/record_proxy.py running?`);
  const host = (l) => l.split(" ")[1].replace(/:\d+$/, "");
  if (!all.some((l) => host(l) === CANARY)) {
    fail(ctx, `the canary's request to ${CANARY} is not in the record: the server's requests do not reach the recording `
      + "proxy (set HTTP_PROXY, HTTPS_PROXY and their lower-case twins, and a NO_PROXY of 127.0.0.1,localhost only)");
  } else ok(`the canary's request to ${CANARY} reached the recording proxy`);
  const lines = all.filter((l) => host(l) !== CANARY);
  for (const l of lines) {
    const [method, , target] = l.split(" ");
    note(host(l), `server ${method} ${target}`);
  }
  console.log(`\nhosts reached or tried (page and server; the server's ${lines.length} through the recording proxy, the canary's left out):`);
  for (const [host, s] of [...seen].sort()) console.log(`  ${ALLOWED.has(host) ? "allowed" : "NOT ALLOWED"} ${host} x${s.n}, first: ${s.what}`);
  const bad = [...seen.keys()].filter((h) => !ALLOWED.has(h));
  if (bad.length) fail(ctx, `hosts besides ${[...ALLOWED].join(", ")}: ${bad.map((h) => `${h} (${seen.get(h).what})`).join("; ")}`);
  else ok(`no host but ${[...ALLOWED].join(", ")}`);
  console.log(failures.length ? `\n${failures.length} failed:\n${failures.join("\n")}` : `\nall passed; screenshots in ${outDir}`);
  process.exit(failures.length ? 1 : 0);
})();
