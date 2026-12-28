// Browser check of the updater (PLAN_1_0 P6; decision 15, "Never unasked; asked once, off by default";
// src/anora/updates.py, web/src/Updates.tsx), against a running Anora server on a THROWAWAY COPY of a project, started
// with a THROWAWAY settings folder (it writes updates.json there, by hand too) and ANORA_UPDATE_FEED pointing at the
// stub feed this script serves on FEED_PORT (so nothing is asked of GitHub). Never point it at your own settings folder.
//
//   ANORA_SETTINGS_DIR=$(mktemp -d) ANORA_UPDATE_FEED=http://127.0.0.1:8791/releases/latest \
//     anora open --project COPY --port 8850 --no-browser
//   VERIFY_LINK=<the one-time link it printed> \
//     node web/scripts/verify_updates.cjs http://127.0.0.1:8850/ <that settings folder> 8791 <screenshot folder>
//
// Sees: opening the page asks the feed nothing and, on the first day, asks no question; on a later day the one
// question shows in the map's status line, naming the feed's host, and No turns the automatic check off for good (no
// question after a reload, a grant line in the ledger, still nothing asked of the feed); Settings, About's Check for
// updates asks the feed once and shows the newer version and its release page inline, a ledger line naming the host and
// the answer; "Once a day" in Settings makes the next launch check by itself and show the note with the release page,
// and the launch after that, within the day, asks nothing; not yet asked again, the question's Yes turns the check on
// and the question never comes back; not yet asked, Settings shows neither choice picked and its Off turns the check
// off for good; no page error.
const fs = require("fs");
const http = require("http");
const path = require("path");
const launch = require("./launch.cjs");   // VERIFY_ENGINE: chromium (default) or webkit
const token = require("./token.cjs");

const [url, settings, feedPort, shots] = process.argv.slice(2);
if (!url || !settings || !feedPort || !shots) {
  console.error("usage: node verify_updates.cjs URL SETTINGS_FOLDER FEED_PORT SHOTS");
  process.exit(2);
}
fs.mkdirSync(shots, { recursive: true });
const FILE = path.join(settings, "updates.json");
const RELEASE = { tag_name: "v99.0.0", html_url: "https://github.com/example/anora/releases/tag/v99.0.0",
  published_at: "2027-02-27T12:00:00Z", draft: false, prerelease: false };
const out = [];
const ok = (c, m) => { out.push(`${c ? "ok  " : "FAIL"} ${m}`); if (!c) process.exitCode = 1; };
const api = async (m, p, b) => (await fetch(new URL(p, url), { method: m, headers: { ...(await token(url)), "Content-Type": "application/json" }, body: b && JSON.stringify(b) })).json();
const held = () => { try { return JSON.parse(fs.readFileSync(FILE, "utf-8")); } catch { return {}; } };
const yesterday = () => new Date(Date.now() - 36 * 3600 * 1000).toISOString().replace(/\.\d+Z$/, "Z");

let asked = [];
const feed = http.createServer((req, res) => {
  asked.push({ path: req.url, agent: req.headers["user-agent"] });
  const body = JSON.stringify(RELEASE);
  res.writeHead(200, { "Content-Type": "application/json", "Content-Length": Buffer.byteLength(body) });
  res.end(body);
});

async function open(page) {
  await page.goto(url, { waitUntil: "domcontentloaded" });
  await page.waitForSelector(".level-btn", { timeout: 60000 });
  await page.waitForTimeout(1500);          // the page's GET /api/updates and, when due, its automatic check
}

(async () => {
  await new Promise((resolve, reject) => feed.once("error", reject).listen(Number(feedPort), "127.0.0.1", resolve));
  const browser = await launch();
  const page = await (await browser.newContext({ viewport: { width: 1400, height: 900 } })).newPage();
  const errors = [];
  page.on("pageerror", (e) => errors.push(e.message));
  const ask = page.locator(".updates-ask");
  const note = page.locator(".updates-line:not(.updates-ask)");

  if (held().auto) throw new Error(`${FILE} already holds an answer: start the server with a new settings folder`);
  // The first launch: no question, nothing asked.
  await open(page);
  ok(await ask.count() === 0, "the first launch asks no question");
  ok(asked.length === 0, `opening the page asks the feed nothing (${asked.length})`);
  ok(typeof held().first_seen === "string", `the first launch is recorded (${held().first_seen})`);

  // A later day: the one question, naming the host; No turns it off for good.
  fs.writeFileSync(FILE, JSON.stringify({ first_seen: yesterday() }));
  await open(page);
  ok(await ask.isVisible(), "on a later day the question shows in the status line");
  const words = (await ask.innerText().catch(() => "")).replace(/\s+/g, " ");
  ok(/127\.0\.0\.1/.test(words) && /sends nothing of yours/.test(words) && /Off until you say yes/.test(words),
    `it says what is sent and to which host: ${JSON.stringify(words.slice(0, 200))}`);
  await page.screenshot({ path: path.join(shots, "question.png") });
  ok(asked.length === 0, "asking the question asks the feed nothing");
  await ask.getByRole("button", { name: "No" }).click();
  await page.waitForTimeout(500);
  ok(await ask.count() === 0 && held().auto === "off", `No: the question goes and the check is off (${held().auto})`);
  await open(page);
  ok(await ask.count() === 0, "after No the question never comes back");
  ok(asked.length === 0, "and nothing was asked of the feed");
  let lines = (await api("GET", "/api/ledger")).lines;
  ok(lines.some((l) => l.kind === "grant" && l.host === "127.0.0.1" && l.on === false), "the answer is a grant line in the ledger");

  // Settings, About: Check for updates, its answer inline.
  await page.locator(".rail-item[data-section=settings]").click();
  const button = page.getByRole("button", { name: "Check for updates" });
  await button.waitFor({ timeout: 10000 });
  await button.scrollIntoViewIfNeeded();
  await button.click();
  const result = page.locator(".settings-sheet .updates-result");
  await result.waitFor({ timeout: 15000 }).catch(() => {});
  const text = (await result.innerText().catch(() => "")).replace(/\s+/g, " ");
  ok(/Anora 99\.0\.0 is out, published 2027-02-27/.test(text) && /uv tool uninstall anora/.test(text),
    `the answer is shown inline: ${JSON.stringify(text.slice(0, 160))}`);
  ok(await result.getByRole("link", { name: "The release page" }).getAttribute("href") === RELEASE.html_url, "with the release page's link");
  ok(asked.length === 1 && asked[0].path === "/releases/latest" && asked[0].agent === "anora-update-check",
    `one request, no query, a generic User-Agent: ${JSON.stringify(asked)}`);
  lines = (await api("GET", "/api/ledger")).lines;
  ok(lines[0] && lines[0].kind === "request" && lines[0].host === "127.0.0.1" && lines[0].status === 200
    && /Check for updates/.test(lines[0].action) && /99\.0\.0 is newer/.test(lines[0].action),
    `the check is a ledger line naming the host and the answer: ${JSON.stringify(lines[0])}`);
  await page.screenshot({ path: path.join(shots, "about.png") });

  // "Once a day" in Settings: the next launch checks by itself and shows the note; the one after, within the day, not.
  await page.locator(".settings-sheet input[name=settings-updates-auto][value=on]").click();   // checked once the server keeps it
  await page.waitForTimeout(500);
  ok(held().auto === "on", `Settings turns the automatic check on (${held().auto})`);
  await open(page);
  const noted = (await note.innerText().catch(() => "")).replace(/\s+/g, " ");
  ok(await note.isVisible() && /Anora 99\.0\.0 is out/.test(noted) && /uv tool uninstall anora/.test(noted),
    `the next launch shows the note of a newer version and how to update: ${JSON.stringify(noted.slice(0, 200))}`);
  ok(await note.getByRole("link", { name: "The release page" }).getAttribute("href") === RELEASE.html_url, "with the release page's link");
  ok(asked.length === 2, `the automatic check asked once (${asked.length - 1})`);
  await page.screenshot({ path: path.join(shots, "note.png") });
  await note.getByRole("button", { name: "Hide this note" }).click();
  ok(await note.count() === 0, "the note can be hidden");
  await open(page);
  ok(asked.length === 2 && await note.count() === 0, `within the day the next launch asks nothing (${asked.length})`);
  lines = (await api("GET", "/api/ledger")).lines;
  ok(lines.filter((l) => l.kind === "request" && /daily automatic/.test(l.action)).length === 1, "the automatic check is one ledger line");

  // Not yet asked again (as after Remove Anora's settings): Yes turns it on, and the question never comes back.
  fs.writeFileSync(FILE, JSON.stringify({ first_seen: yesterday() }));
  await open(page);
  ok(await ask.isVisible(), "not yet asked, the question shows again");
  await ask.getByRole("button", { name: "Yes, once a day" }).click();
  await page.waitForTimeout(500);
  ok(await ask.count() === 0 && held().auto === "on", `Yes: the question goes and the check is on (${held().auto})`);
  await open(page);
  ok(await ask.count() === 0, "after Yes the question never comes back");

  // Not yet asked, Settings' Off is an answer too: neither choice shows as picked, and Off keeps the question away.
  fs.writeFileSync(FILE, JSON.stringify({ first_seen: yesterday() }));
  await open(page);
  ok(await ask.isVisible(), "not yet asked, the question shows");
  await page.locator(".rail-item[data-section=settings]").click();
  const off = page.locator(".settings-sheet input[name=settings-updates-auto][value=off]");
  await off.waitFor({ timeout: 10000 });
  await off.scrollIntoViewIfNeeded();
  ok(!(await off.isChecked()) && !(await page.locator(".settings-sheet input[name=settings-updates-auto][value=on]").isChecked()),
    "not yet asked, Settings shows neither choice picked");
  await off.click();
  await page.waitForTimeout(500);
  ok(held().auto === "off" && await off.isChecked(), `Settings' Off turns the check off (${held().auto})`);
  await open(page);
  ok(await ask.count() === 0, "after Settings' Off the question never comes back");

  ok(errors.length === 0, `no page error ${errors.join("; ")}`);
  console.log(out.join("\n"));
  const failed = out.filter((l) => l.startsWith("FAIL")).length;
  console.log(failed ? `${failed} failed` : "all passed");       // the line tools/ci/browser_checks.sh reports
  await browser.close();
  feed.close();
})().catch((e) => { console.log(out.join("\n")); console.error(e); process.exit(1); });
