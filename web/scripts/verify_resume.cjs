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
// a second such read discarded, its checkpoint folder gone and nothing else; then, in the sample written from the start
// screen, six tests queued at once and the server killed as soon as they are: after the restart the study's New test lists
// those it left (at least two, or the check fails) under Unfinished (Unfinished.tsx) with Resume and Discard, Resume runs
// one again and logs it once, Discard forgets the others and logs nothing; no page error.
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

    // 6. Tests the server died under, in a study (Unfinished.tsx): the sample written from the start screen, six tests
    // queued there together and the server killed as soon as all six are queued; after the restart the study's New test
    // lists those not done under Unfinished with Resume and Discard; Resume logs one once, Discard forgets the rest. The
    // tests queue runs one at a time (analysis/jobs.py), so at most one or two finish before the kill; at least two must
    // be left, or Discard would never be pressed, and the check fails rather than pass without it.
    await startScreen();
    await page.getByRole("button", { name: "Open the sample" }).click();
    const sample = path.join(work, "sample");
    await page.locator("#start-sample").fill(sample);
    await page.getByRole("button", { name: "Write the sample" }).click();
    const inStudy = (u) => new URL(u).pathname.startsWith("/p/");
    await page.waitForURL(inStudy, { timeout: 180000 });
    await page.waitForSelector(".rail-item", { timeout: 60000 });
    /** A call to the study's API from its page (its base, /p/<id>/, and its session). */
    const studyApi = (method, p, body) => page.evaluate(async ([m, p, b]) => {
      const r = await fetch(p, { method: m, body: b === null ? undefined : JSON.stringify(b),
        headers: { "X-Anora": "1", ...(b === null ? {} : { "Content-Type": "application/json" }) } });
      if (!r.ok) throw new Error(`${m} ${p}: ${r.status} ${await r.text()}`);
      return r.json();
    }, [method, p, body ?? null]);
    const unit = (await studyApi("GET", "api/variables")).units.find((u) => u.level === 2)?.key;
    const spec = (n) => ({ statement: `Districts with more clinics have higher welfare (resume check ${n})`, unit,
      y: { key: "welfare", tf: "none" }, x: [{ key: "clinics_per_10k", tf: "none", sign: "+" }], c: [], model: "ols",
      se: "hc1", fe: null, exposure: null, weights: "contig", k: 6, perms: 20000, mperms: 9999, seed: n, places: null, composite: null });
    const studyJobs = path.join(sample, "build", "jobs");
    const queued = (await Promise.all([1, 2, 3, 4, 5, 6].map((n) => studyApi("POST", "api/conjectures", spec(n))))).map((r) => r.job);
    await die();
    server?.kill();
    const left = queued.filter((j) => fs.existsSync(path.join(studyJobs, j)));
    ok(left.length >= 2, `killed with tests queued or running: ${left.length} of 6 checkpoints kept in the study's build/jobs (at least 2, so one is resumed and one discarded)`);
    await restart();
    await startScreen();
    await page.locator(".start-card", { hasText: "Sample country" }).first().locator(".start-card-open").click();
    await page.waitForURL(inStudy, { timeout: 60000 });
    const logged = async () => (await studyApi("GET", "api/analyses")).entries;
    const before3 = await logged();
    await page.goto(page.url().replace(/#.*$/, "") + "#view=test", { waitUntil: "domcontentloaded" });
    const listed = page.locator(".cj-unfinished li[data-job]");
    await listed.first().waitFor({ timeout: 30000 }).catch(() => {});
    const rows = await listed.evaluateAll((ls) => ls.map((l) => [l.dataset.job, l.dataset.kind, l.innerText.replace(/\s+/g, " ")]));
    ok(rows.length === left.length && rows.every(([j, k, t]) => left.includes(j) && k === "test" && /resume check \d/.test(t)
      && /Anora stopped before it finished/.test(t) && /Resume/.test(t) && /Discard/.test(t)),
    `after the restart, New test lists them under Unfinished with Resume and Discard: ${JSON.stringify(rows.map(([j, , t]) => [j, t.slice(0, 90)]))}`);
    await page.screenshot({ path: path.join(shots, "unfinished-tests.png") });
    if (rows.length >= 2) {
      const [jobId, , text] = rows[0];
      const statement = /Districts with more clinics have higher welfare \(resume check \d\)/.exec(text)?.[0];
      await page.locator(`.cj-unfinished li[data-job="${jobId}"]`).getByRole("button", { name: "Resume" }).click();
      await page.locator(`.cj-unfinished li[data-job="${jobId}"]`).waitFor({ state: "detached", timeout: 180000 }).catch(() => {});
      const after = await logged();
      const added = after.filter((e) => !before3.some((b) => b.id === e.id));
      ok(added.length === 1 && added[0].statement === statement && !fs.existsSync(path.join(studyJobs, jobId)),
        `Resume ran it again and logged it once (${JSON.stringify(added.map((e) => [e.id, e.statement]))}), its checkpoint gone`);
      // A test resumed opens its result, as one run from the form does: back to New test for the rest.
      await page.locator("[data-host=cj] .cj-view", { hasText: /^New test$/ }).click();
      for (const [j] of rows.slice(1)) {
        await page.locator(`.cj-unfinished li[data-job="${j}"]`).getByRole("button", { name: "Discard" }).click();
        await page.locator(`.cj-unfinished li[data-job="${j}"]`).waitFor({ state: "detached", timeout: 10000 }).catch(() => {});
      }
      ok(!(await page.locator(".cj-unfinished").count()) && rows.slice(1).every(([j]) => !fs.existsSync(path.join(studyJobs, j)))
        && (await logged()).length === after.length, `Discard forgot the other ${rows.length - 1}, logging nothing; Unfinished is gone`);
    } else ok(false, `Resume and Discard not pressed: ${rows.length} under Unfinished, fewer than two`);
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
