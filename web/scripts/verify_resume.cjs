// Browser check of Checkpoints and Resume (PLAN_1_0 RESUME; docs/SPEC_LAUNCHER.md, "Checkpoints and Resume"), on the
// start screen's New study, step 1 (reading the boundaries), against `anora start` run through tools/ci/standin.py, so
// GADM's address is a stand-in host on this machine (no outside host is reached) that the check can tell to answer 429
// with Retry-After, to send slowly, and to end the server's process at once, as a kill does. The check then starts the
// server again itself (VERIFY_RESTART: the command, split at spaces) and takes its new one-time link.
//
//   ANORA_SETTINGS_DIR=$S python tools/ci/standin.py anora 9961 $F start --port 9960 --no-browser &
//   VERIFY_LINK=<its one-time link> VERIFY_RESTART="python tools/ci/standin.py anora 9961 $F start --port 9960 --no-browser" \
//     node web/scripts/verify_resume.cjs http://127.0.0.1:9960/ <empty work folder> $S http://127.0.0.1:9961/ <shots>
//
// (tools/ci/browser_checks.sh runs it so.) Sees: an uninterrupted read and the study built from it (the reference);
// a 429 with Retry-After shown as a countdown with Stop ("trying again in N s (try 1 of 3)"), the count going down,
// and the read resumed by itself to the same parts and hexagons; a 429 waited out stopped with Stop, then Resume
// finishing it; a read the server died under mid-file (a .part kept in its checkpoint folder), listed after the
// restart under Unfinished with Resume and Discard, resumed by Range (the stand-in's last request "bytes=N-", 206),
// to the same parts, hexagons and file, and the study built from it the same frame, byte for byte, as the reference;
// a second such read discarded, its checkpoint folder gone and nothing else; no page error.
const fs = require("node:fs");
const path = require("node:path");
const crypto = require("node:crypto");
const { spawn } = require("node:child_process");
const launch = require("./launch.cjs");
const token = require("./token.cjs");

const [url, work, settings, standin, shots] = process.argv.slice(2);
if (!url || !work || !settings || !standin || !shots) {
  console.error("usage: node verify_resume.cjs URL WORK_FOLDER SETTINGS_FOLDER STANDIN_URL SCREENSHOT_FOLDER");
  process.exit(2);
}
const RESTART = (process.env.VERIFY_RESTART || "").split(" ").filter(Boolean);
if (!RESTART.length) { console.error("set VERIFY_RESTART to the command that starts the server again"); process.exit(2); }
fs.mkdirSync(work, { recursive: true });
fs.mkdirSync(shots, { recursive: true });
const out = [];
const ok = (c, m) => { out.push(`${c ? "ok  " : "FAIL"} ${m}`); if (!c) process.exitCode = 1; };
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const jobs = path.join(settings, "jobs");
const sha = (p) => crypto.createHash("sha256").update(fs.readFileSync(p)).digest("hex");
/** Every file under the folder and its SHA-256. */
const sums = (dir) => Object.fromEntries(fs.readdirSync(dir, { recursive: true }).map(String).sort()
  .filter((f) => fs.statSync(path.join(dir, f)).isFile()).map((f) => [f, sha(path.join(dir, f))]));
const control = (body) => fetch(new URL("_control", standin), { method: "POST", body: JSON.stringify(body) }).catch(() => null);
const requests = async () => (await fetch(new URL("_requests", standin))).json();
const up = async (u) => fetch(u).then(() => true, () => false);

let server = null;          // the server this check started again (the first is tools/ci/browser_checks.sh's)
async function die() {
  await control({ die: true });
  for (let i = 0; i < 100 && await up(url); i++) await sleep(100);
}
async function restart() {
  server = spawn(RESTART[0], RESTART.slice(1), { env: { ...process.env, ANORA_SETTINGS_DIR: settings }, stdio: ["ignore", "pipe", "pipe"] });
  let said = "";
  server.stdout.on("data", (d) => { said += d; });
  server.stderr.on("data", (d) => { said += d; });
  for (let i = 0; i < 240 && !/\?once=/.test(said); i++) await sleep(250);
  await token.link(said);
}

(async () => {
  const browser = await launch();
  const page = await browser.newPage();
  const errors = [];
  page.on("pageerror", (e) => errors.push(e.message));
  try {
    const startScreen = async () => { await page.goto(url); await page.waitForSelector(".start-actions"); };
    /** New study on GADM for XYZ, step 1 asked. */
    const ask = async () => {
      await page.getByRole("button", { name: "New study" }).click();
      await page.fill("#start-country", "XYZ");
      await page.check('input[name="provider"][value="gadm"]');
      await page.getByRole("button", { name: "Read the boundaries" }).click();
    };
    /** What step 2 and step 3 show once the boundaries are read. */
    const readOut = async () => {
      await page.waitForSelector(".start-parts", { timeout: 60000 });
      await page.waitForSelector(".start-hex", { timeout: 60000 });
      return { parts: await page.locator(".start-parts .start-choice").allInnerTexts(), hex: await page.locator(".start-hex tbody").innerText() };
    };
    /** Step 4: the study built into folder and opened; its frame's files. */
    const build = async (folder) => {
      await page.fill("#start-to", folder);
      await page.getByRole("button", { name: "Build the study" }).click();
      await page.waitForURL((u) => new URL(u).pathname.startsWith("/p/"), { timeout: 120000 });
      return sums(path.join(folder, "build", "frame"));
    };
    const held = () => (fs.existsSync(jobs) ? fs.readdirSync(jobs) : []);

    // 1. The reference: read and built with nothing in the way.
    await startScreen();
    await ask();
    const ref = await readOut();
    ok(ref.parts.length === 2 && /Xyzland/.test(ref.parts.join(" ")), `uninterrupted: step 2 lists the two level-0 parts (${ref.parts.length})`);
    const refFrame = await build(path.join(work, "a"));
    ok(Object.keys(refFrame).length > 0, `uninterrupted: the study built (${Object.keys(refFrame).length} frame files)`);

    // 2. A 429 with Retry-After: the countdown with Stop, then resumed by itself.
    await startScreen();
    await control({ rate: 1, retry_after: 4 });
    await ask();
    const line = page.locator('.start-job-limited[data-state="waiting"]');
    await line.waitFor({ timeout: 30000 });
    const first = await line.innerText();
    await sleep(1300);
    const later = await line.innerText().catch(() => "");
    const secs = (t) => Number((/trying again in (\d+) s/.exec(t) || [])[1]);
    ok(/too many requests/.test(first) && /\(try 1 of 3\)/.test(first), `429: the countdown says why and the try ("${first.split("\n")[0]}")`);
    ok(await line.getByRole("button", { name: "Stop" }).isVisible(), "429: Stop is offered while it waits");
    ok(secs(later) < secs(first), `429: the countdown goes down (${secs(first)} s, then ${secs(later)} s)`);
    await page.screenshot({ path: path.join(shots, "countdown.png") });
    const auto = await readOut();
    ok(JSON.stringify(auto) === JSON.stringify(ref), "429: resumed by itself, the same parts and hexagons as the uninterrupted read");

    // 3. Stop during the wait, then Resume.
    await startScreen();
    await control({ rate: 1, retry_after: 60 });
    await ask();
    await line.waitFor({ timeout: 30000 });
    await line.getByRole("button", { name: "Stop" }).click();
    const stopped = page.locator('.start-job-limited[data-state="stopped"]');
    await stopped.waitFor({ timeout: 10000 });
    const said = await stopped.innerText();
    ok(/Stopped while waiting/.test(said) && !/Stopped: Stopped|\.\./.test(said) && await stopped.getByRole("button", { name: "Resume" }).isVisible()
      && await stopped.getByRole("button", { name: "Discard" }).isVisible(), "Stop: the job stopped, with Resume and Discard");
    await stopped.getByRole("button", { name: "Resume" }).click();
    ok(JSON.stringify(await readOut()) === JSON.stringify(ref), "Stop then Resume: the same parts and hexagons");

    // 4. The server dies mid-file; after the restart the read is listed, resumed by Range, and builds the same frame.
    await startScreen();
    await control({ delay: 1.5 });
    const before = new Set(held());
    await ask();
    await page.waitForFunction(() => /MB/.test(document.querySelector(".start-job-text")?.textContent || ""), null, { timeout: 30000 });
    await sleep(300);
    const id = held().find((d) => !before.has(d));
    await die();
    const part = id && path.join(jobs, id, "files", "gadm", "gadm41_XYZ.gpkg.part");
    const kept = part && fs.existsSync(part) ? fs.statSync(part).size : 0;
    ok(kept > 0, `killed mid-file: its .part kept in the checkpoint folder (${kept} bytes)`);
    await restart();
    await startScreen();
    const row = page.locator(`.start-unfinished li[data-job="${id}"]`);
    await row.waitFor({ timeout: 15000 });
    ok(/Anora stopped before it finished/.test(await row.innerText()) && await row.getByRole("button", { name: "Discard" }).isVisible(),
      "after the restart: listed under Unfinished with Resume and Discard");
    await page.screenshot({ path: path.join(shots, "unfinished.png") });
    await row.getByRole("button", { name: "Resume" }).click();
    const resumed = await readOut();
    const last = (await requests()).filter((r) => r[0] === "GET" && r[1] === "/gadm41_XYZ.gpkg").pop() || [];
    ok(last[2] === `bytes=${kept}-` && last[3] === 206, `resumed by Range from byte ${kept} (${JSON.stringify(last)})`);
    ok(JSON.stringify(resumed) === JSON.stringify(ref), "resumed: the same parts and hexagons as the uninterrupted read");
    const file = path.join(jobs, id, "files", "gadm", "gadm41_XYZ.gpkg");
    ok(fs.existsSync(file) && fs.readFileSync(`${file}.sha256`, "utf8").startsWith(sha(file)), "resumed: the file whole, its .sha256 its hash");
    const again = await build(path.join(work, "b"));
    ok(JSON.stringify(again) === JSON.stringify(refFrame), "resumed: the study's frame byte for byte the uninterrupted one's");

    // 5. Killed again, then discarded: its checkpoint folder goes, nothing else.
    await startScreen();
    await control({ delay: 1.5 });
    const before2 = new Set(held());
    await ask();
    await page.waitForFunction(() => /MB/.test(document.querySelector(".start-job-text")?.textContent || ""), null, { timeout: 30000 });
    const id2 = held().find((d) => !before2.has(d));
    await die();
    server?.kill();
    await restart();
    await startScreen();
    const row2 = page.locator(`.start-unfinished li[data-job="${id2}"]`);
    await row2.waitFor({ timeout: 15000 });
    const others = held().filter((d) => d !== id2).sort();
    await row2.getByRole("button", { name: "Discard" }).click();
    await row2.waitFor({ state: "detached", timeout: 10000 });
    ok(!fs.existsSync(path.join(jobs, id2)) && JSON.stringify(held().sort()) === JSON.stringify(others),
      "Discard: its checkpoint folder removed, nothing else");
    ok(errors.length === 0, `no page error${errors.length ? `: ${errors.join("; ")}` : ""}`);
  } catch (e) {
    ok(false, `the check stopped: ${e.message.split("\n")[0]}`);
    await page.screenshot({ path: path.join(shots, "stopped.png") }).catch(() => {});
  } finally {
    await browser.close();
    if (server) { server.kill(); await sleep(500); }
    console.log(out.join("\n"));
    const failed = out.filter((l) => l.startsWith("FAIL")).length;
    console.log(failed ? `${failed} failed` : "all passed");
  }
})();
