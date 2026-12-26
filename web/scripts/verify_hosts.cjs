// A hosts check over every request Anora makes or permits (docs/PLAN_1_0.md, F15), before the ledger exists: the
// requests the page makes (Playwright's request event, so the tiles the browser fetches count) and the requests the
// server makes (the server started with its proxy variables pointing at tools/ci/record_proxy.py, which records each
// attempt and refuses it). With no AI connected, loading the page, opening every section of the rail and every level,
// running a test and exporting a package may reach no host but 127.0.0.1 (localhost) and tiles.openfreemap.org, the
// basemap's (the one known routine leak, until the bundled basemap of 0.3 takes it off this list).
//
//   python tools/ci/record_proxy.py 8790 /tmp/ci/hosts.txt &
//   P=http://127.0.0.1:8790; HTTP_PROXY=$P HTTPS_PROXY=$P http_proxy=$P https_proxy=$P \
//     NO_PROXY=127.0.0.1,localhost no_proxy=127.0.0.1,localhost ANORA_SETTINGS_DIR=/tmp/ci/settings \
//     anora open --project /tmp/ci/hosts --port 8750 --no-browser &
//   node web/scripts/verify_hosts.cjs http://127.0.0.1:8750/ /tmp/shots /tmp/ci/hosts.txt
//
// All four proxy variables, because Python reads the lower-case ones first, and NO_PROXY no wider than this machine,
// or a host it names never reaches the proxy. The record is read whole: record_proxy.py starts it empty, so what the
// server tried while it started counts. Last, a canary proves the proxy is in the server's path: an AI connected at
// https://hosts-canary.invalid/v1 is asked for its models (the one request the server makes on its own), then
// disconnected; the check fails unless that host is in the record, and leaves it out of the tally. A THROWAWAY COPY of a
// project with the fixture's two datasets imported (node web/scripts/fixture.cjs <server url>): the test is logged and
// the package written into it. Exits 1 on any other host, naming each and what asked for it.
const launch = require("./launch.cjs");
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
const ALLOWED = new Set(["127.0.0.1", "localhost", "tiles.openfreemap.org"]);
const CANARY = "hosts-canary.invalid";   // reserved (RFC 2606): it resolves nowhere, and only the canary asks for it
const SECTIONS = ["data", "explore", "plan", "test", "code", "paper", "ai", "settings"];
const failures = [];
const fail = (ctx, msg) => { failures.push(`${ctx}: ${msg}`); console.log(`  FAIL ${msg}`); };
const ok = (msg) => console.log(`  ok   ${msg}`);

async function api(method, p, body) {
  const r = await fetch(new URL(p, url), {
    method, body: body === undefined ? undefined : JSON.stringify(body),
    headers: { "X-Anora": "1", ...(body === undefined ? {} : { "Content-Type": "application/json" }) },
  });
  const text = await r.text();
  if (r.status >= 400) throw new Error(`${method} ${p}: ${r.status} ${text}`);
  return text ? JSON.parse(text) : null;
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
    const context = await browser.newContext({ viewport: { width: 1400, height: 900 } });
    const page = await context.newPage();
    page.on("request", (r) => {
      const u = new URL(r.url());
      if (u.protocol === "data:" || u.protocol === "blob:") return;
      note(u.hostname, `page ${r.method()} ${r.url().slice(0, 120)}`);
    });
    await page.goto(url, { waitUntil: "domcontentloaded" });
    await idle(page);
    ok("the page loaded and the map is still");
    for (const b of await page.locator(".level-btn").all()) {
      await b.click();
      await idle(page);
    }
    ok(`every level and the hexagons drawn (${await page.locator(".level-btn").count()} buttons)`);
    for (const id of SECTIONS) await openSection(page, id).catch((e) => fail(ctx, `section ${id}: ${e.message.split("\n")[0]}`));
    ok(`every section of the rail opened (${SECTIONS.join(", ")})`);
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
