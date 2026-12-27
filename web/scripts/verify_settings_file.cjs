// Browser check of the settings in a file (PLAN_1_0 0.4; docs/SPEC_SETTINGS.md Call 6), against `anora open` on a
// THROWAWAY COPY of a project with a THROWAWAY settings folder holding no settings.json yet; it starts `anora start` on a
// second port itself, on the same settings folder, and opens the same project there (under /p/<id>/). Not part of the
// build.
//
//   ANORA_SETTINGS_DIR=$(mktemp -d) anora open --project COPY --port 8850 --no-browser &
//   VERIFY_ANORA=anora VERIFY_AUX_PORT=8790 \
//     node web/scripts/verify_settings_file.cjs http://127.0.0.1:8850/ <settings folder> COPY <screenshot folder>
//
// Sees: a first page with nothing in this browser writes no settings.json; the settings an older Anora left in the
// browser's storage (anora.settings, a panel's width under anora.panel.data, the classes under anora.classes) moved into
// settings.json at the next load, the old keys gone; a theme chosen on the first port is in the file, and the start
// screen on the second port, a fresh browser, shows it, as does the project opened there under /p/<id>/ (with Data at
// the width moved from the old key); a theme chosen there is the first port's after a reload; ?safe shows the
// system's theme and leaves the file as it is until a theme is picked on that page. No page error.
const fs = require("node:fs");
const token = require("./token.cjs");
const path = require("node:path");
const { spawn } = require("node:child_process");
const launch = require("./launch.cjs");

const [url, settingsDir, project, shots] = process.argv.slice(2);
if (!url || !settingsDir || !project || !shots) {
  console.error("usage: node verify_settings_file.cjs URL SETTINGS_FOLDER PROJECT SCREENSHOT_FOLDER");
  process.exit(2);
}
const FILE = path.join(settingsDir, "settings.json");
if (fs.existsSync(FILE)) { console.error(`${FILE} exists: give a settings folder without one`); process.exit(2); }
fs.mkdirSync(shots, { recursive: true });
const ANORA = process.env.VERIFY_ANORA || ".venv/bin/anora";
const AUX = Number(process.env.VERIFY_AUX_PORT || 8790);
const second = `http://127.0.0.1:${AUX}/`;
const failures = [];
const ok = (m) => console.log(`  ok  ${m}`);
const fail = (m) => { failures.push(m); console.log(`  FAIL ${m}`); };
const pause = (ms) => new Promise((r) => setTimeout(r, ms));
const file = () => { try { return JSON.parse(fs.readFileSync(FILE, "utf-8")); } catch { return null; } };
/** The headers of a change from this script to the server at `base` (its launch's token, read from its page). */
const W = async (base) => ({ "X-Anora": await token(base), "Content-Type": "application/json" });

async function until(what, fn, ms = 15000) {
  for (const t0 = Date.now(); Date.now() - t0 < ms; await pause(100)) if (await fn()) return true;
  fail(what);
  return false;
}
const theme = (page) => page.evaluate(() => document.documentElement.dataset.theme);
async function pick(page, k, v) {
  if (await page.locator(`input[name="settings-${k}"]`).count() === 0) {
    await page.locator('.rail-item[data-section="settings"]').click();
  }
  await page.locator(`input[name="settings-${k}"][value="${v}"]`).check();
}

(async () => {
  const browser = await launch();
  const errors = [];
  let start = null;
  const watch = (page) => {
    page.on("pageerror", (e) => errors.push(String(e)));
    page.on("console", (m) => { if (m.type() === "error" && !/Failed to load resource/.test(m.text())) errors.push(m.text()); });
  };
  try {
    const a = await browser.newContext({ viewport: { width: 1400, height: 900 }, colorScheme: "light" });
    const pa = await a.newPage();
    watch(pa);
    await pa.goto(url, { waitUntil: "domcontentloaded" });
    await pa.waitForSelector(".level-btn");
    await pause(1500);
    if (file() !== null) fail(`a first page with nothing in the browser wrote settings.json: ${JSON.stringify(file())}`);
    else ok("a first page with nothing in this browser writes no settings.json");

    // What an Anora from before the file left in this browser: moved into the file at the next load, the old keys gone.
    await pa.evaluate(() => {
      localStorage.setItem("anora.settings", JSON.stringify({ v: 1, theme: "dark", text: "large" }));
      localStorage.setItem("anora.panel.data", "700");
      localStorage.setItem("anora.classes", "jenks");
    });
    await pa.reload({ waitUntil: "domcontentloaded" });
    await pa.waitForSelector(".level-btn");
    if (await until("the browser's old settings were not moved into settings.json", () => file() !== null)) {
      const f = file();
      if (f.theme !== "dark" || f.text !== "large" || f.classes !== "jenks" || f.widths?.data !== 720) fail(`settings.json after the move: ${JSON.stringify(f)}`);
      else ok(`moved into settings.json: theme ${f.theme}, text ${f.text}, classes ${f.classes}, Data's width ${f.widths.data} (700 snapped)`);
    }
    const left = await pa.evaluate(() => ["anora.panel.data", "anora.classes"].filter((k) => localStorage.getItem(k) !== null));
    if (left.length) fail(`the old keys are still in the browser: ${left.join(", ")}`);
    else ok("the old keys are gone from the browser (anora.settings stays as the first paint's copy)");
    if (await theme(pa) !== "dark") fail(`the page after the move shows ${await theme(pa)}, not dark`);

    // A theme chosen on this port goes into the file.
    await pick(pa, "theme", "light");
    if (await until("the theme chosen on the first port is not in settings.json", () => file()?.theme === "light")) {
      ok("the theme chosen on the first port is in settings.json (light)");
    }

    // The second port: the launcher, a fresh browser; its start screen and the project it mounts show the file's theme.
    start = spawn(ANORA, ["start", "--port", String(AUX), "--no-browser"], {
      env: { ...process.env, ANORA_SETTINGS_DIR: settingsDir }, stdio: ["ignore", "pipe", "pipe"] });
    let said = "";
    start.stdout.on("data", (d) => { said += d; });
    start.stderr.on("data", (d) => { said += d; });
    const up = await until(`anora start did not answer on ${second}: ${said}`, async () => {
      try { return (await fetch(new URL("api/start", second))).ok; } catch { return false; }
    }, 60000);
    if (up) {
      const b = await browser.newContext({ viewport: { width: 1400, height: 900 }, colorScheme: "dark" });
      const pb = await b.newPage();
      watch(pb);
      await pb.goto(second, { waitUntil: "domcontentloaded" });
      if (await until("the start screen on the second port does not show the file's theme (light)", async () => await theme(pb) === "light")) {
        ok("the start screen on another port, in a fresh browser set to dark, shows the file's theme (light)");
      }
      const r = await fetch(new URL("api/start/open", second), { method: "POST", headers: await W(second), body: JSON.stringify({ path: project }) });
      const opened = r.ok ? await r.json() : null;
      if (!opened) fail(`the launcher did not open the project: ${r.status} ${await r.text()}`);
      else {
        await pb.goto(new URL(opened.url, second).href, { waitUntil: "domcontentloaded" });
        await pb.waitForSelector(".level-btn");
        await until("the project under the launcher does not show the file's theme (light)", async () => await theme(pb) === "light");
        // Data open (a project with no dataset opens on it; else its rail item opens it).
        const dataOpen = '#section-panel[data-section="data"]:not([hidden])';
        await pause(500);
        if (!await pb.locator(dataOpen).count()) await pb.locator('.rail-item[data-section="data"]').click();
        await pb.waitForSelector(dataOpen);
        const w = await pb.evaluate(() => Math.round(document.querySelector("#section-panel").getBoundingClientRect().width));
        if (Math.abs(w - 720) > 2) fail(`Data under the launcher is ${w} px wide, not the file's 720`);
        else ok(`the project under the launcher (${opened.url}) shows the file's theme and Data at the file's width (${w} px)`);
        await pick(pb, "theme", "dark");
        await until("the theme chosen under the launcher is not in settings.json", () => file()?.theme === "dark");
        await pb.screenshot({ path: path.join(shots, "launcher-project.png") });
        await pa.reload({ waitUntil: "domcontentloaded" });
        await pa.waitForSelector(".level-btn");
        if (await until("the first port does not show the theme chosen under the launcher (dark)", async () => await theme(pa) === "dark")) {
          ok("a theme chosen under the launcher is the first port's after a reload (dark)");
        }
      }
      await b.close();
    }

    // Safe mode: the system's theme, the file untouched by loading; a theme picked there is an explicit change.
    const before = fs.readFileSync(FILE, "utf-8");
    await pa.goto(`${url}?safe`, { waitUntil: "domcontentloaded" });
    await pa.waitForSelector(".level-btn");
    await pause(1500);
    if (await theme(pa) !== "light") fail(`?safe shows ${await theme(pa)}, not the system's (light)`);
    else if (fs.readFileSync(FILE, "utf-8") !== before) fail("?safe changed settings.json by loading");
    else ok("?safe shows the system's theme and leaves settings.json as it was");
    await pick(pa, "theme", "light");
    if (!await until("a theme picked under ?safe is not in settings.json", () => file()?.theme === "light")) { /* said */ }
    else if (file()?.text !== "large") fail(`picking a theme under ?safe changed more than the theme: ${JSON.stringify(file())}`);
    else ok("a theme picked under ?safe is kept (light), and nothing else of the file changed");
    await pa.screenshot({ path: path.join(shots, "safe.png") });
  } catch (e) {
    fail(`threw: ${e && e.stack || e}`);
  } finally {
    if (start) start.kill();
    await browser.close();
  }
  if (errors.length) fail(`page errors: ${errors.slice(0, 5).join(" | ")}`);
  console.log(failures.length ? `${failures.length} FAILURE(S)` : "all passed");
  for (const f of failures) console.log(`  - ${f}`);
  process.exit(failures.length ? 1 : 0);
})();
