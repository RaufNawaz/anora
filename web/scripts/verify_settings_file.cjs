// Browser check of the settings in a file (PLAN_1_0 0.4; docs/SPEC_SETTINGS.md Call 6), against `anora open` on a
// THROWAWAY COPY of a project with a THROWAWAY settings folder holding no settings.json yet; it starts `anora start` on a
// second port itself, on the same settings folder, and opens the same project there (under /p/<id>/). Not part of the
// build.
//
//   export PYTHON_KEYRING_BACKEND=keyring.backends.fail.Keyring   # so the servers never reach your own keychain
//   ANORA_SETTINGS_DIR=$(mktemp -d) anora open --project COPY --port 8850 --no-browser &
//   VERIFY_LINK=<the one-time link it printed> VERIFY_ANORA=anora VERIFY_AUX_PORT=8790 \
//     node web/scripts/verify_settings_file.cjs http://127.0.0.1:8850/ <settings folder> COPY <screenshot folder>
//
// Sees: a first page with nothing in this browser writes no settings.json; the settings an older Anora left in the
// browser's storage (anora.settings, a panel's width under anora.panel.data, the classes under anora.classes) written
// by no ?safe load but moved into settings.json with the first choice made there, the old keys gone; another browser's
// old settings moved under the file's own fields at its next load; a change the server refuses said in a toast and
// sent again at the next load; an import with CSS over 200,000 characters refused; a move the server refuses said, the
// old keys kept until the next load moves them; a theme chosen on the first port is in the file, and the start screen
// on the second port, a fresh browser, shows it, as does the project opened there under /p/<id>/ (with Data at the
// width moved from the old key); a theme chosen there is the first port's after a reload; ?safe shows the system's
// theme and leaves the file as it is until a theme is picked on that page. The launcher's printed one-time link,
// opened in a browser with ?safe and a hash, lands on the same address without the code, holding the cookie, and its
// page can write; a second browser opening it is told the link was used, and its page's changes are refused. Then the
// column drawn on the map, the
// project's own (build/view.json; SPEC_SETTINGS Call 7): it imports the fixture's datasets (fixture.cjs), copies the
// project beside itself as a second one, draws a column on the first port and sees the same project under the launcher
// (another port) draw it, a column drawn in the second project there kept apart from the first's, and the browser's
// old anora.layer moved once into a project that has its column (the key then removed), left alone by one that has
// not. Last, Remove Anora's settings in About (PLAN_1_0 0.5): asked first, "Keep them" removes nothing; "Remove them"
// empties the settings folder of Anora's files (a file it did not write stays) and this browser's copy, and the page
// shows the app's own settings, also after a reload. The removal takes the AI key from the server's keychain, so this
// step runs only with PYTHON_KEYRING_BACKEND=keyring.backends.fail.Keyring exported for the servers and this script
// (tools/ci/browser_checks.sh exports it), and fails otherwise. No page error.
const fs = require("node:fs");
const token = require("./token.cjs");
const path = require("node:path");
const { spawn, execFileSync } = require("node:child_process");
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
/** The headers of a change from this script to the server at `base` (X-Anora and its cookie, token.cjs). */
const W = async (base) => ({ ...(await token(base)), "Content-Type": "application/json" });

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

    // What an Anora from before the file left in this browser, met first by ?safe: loading it writes nothing, and the
    // first choice made there moves the old settings into the file with it (it once wrote that one choice alone, and
    // the next normal load put the file's sparse object over the browser's, losing the text size, the CSS and the rest).
    await pa.evaluate(() => {
      localStorage.setItem("anora.settings", JSON.stringify({ v: 1, theme: "light", text: "large", css: ".x-old { color: red }" }));
      localStorage.setItem("anora.panel.data", "700");
      localStorage.setItem("anora.classes", "jenks");
    });
    await pa.goto(`${url}?safe`, { waitUntil: "domcontentloaded" });
    await pa.waitForSelector(".level-btn");
    await pause(1500);
    if (file() !== null) fail(`?safe wrote settings.json by loading: ${JSON.stringify(file())}`);
    await pick(pa, "theme", "dark");
    if (await until("the browser's old settings were not moved into settings.json", () => file() !== null)) {
      const f = file();
      if (f.theme !== "dark" || f.text !== "large" || f.css !== ".x-old { color: red }" || f.classes !== "jenks" || f.widths?.data !== 720) fail(`settings.json after the first choice under ?safe: ${JSON.stringify(f)}`);
      else ok(`the first choice under ?safe moved the old settings with it: theme ${f.theme}, text ${f.text}, the CSS, classes ${f.classes}, Data's width ${f.widths.data} (700 snapped)`);
    }
    await pa.goto(url, { waitUntil: "domcontentloaded" });
    await pa.waitForSelector(".level-btn");
    await pause(1000);
    const shownNow = await pa.evaluate(() => ({ text: document.documentElement.dataset.text, css: document.getElementById("anora-user-css")?.textContent }));
    if (shownNow.text !== "large" || shownNow.css !== ".x-old { color: red }") fail(`the normal page after ?safe shows ${JSON.stringify(shownNow)}`);
    else ok("the normal page after ?safe shows the moved text size and CSS");
    const left = await pa.evaluate(() => ["anora.panel.data", "anora.classes"].filter((k) => localStorage.getItem(k) !== null));
    if (left.length) fail(`the old keys are still in the browser: ${left.join(", ")}`);
    else ok("the old keys are gone from the browser (anora.settings stays as the first paint's copy)");
    if (await theme(pa) !== "dark") fail(`the page after the move shows ${await theme(pa)}, not dark`);

    // Another browser's old settings, the file already there: moved under the file's own fields at its next load.
    {
      const c = await browser.newContext({ viewport: { width: 1400, height: 900 }, colorScheme: "light" });
      const pc = await c.newPage();
      watch(pc);
      await pc.goto(url, { waitUntil: "domcontentloaded" });
      await pc.waitForSelector(".level-btn");
      await pc.evaluate(() => localStorage.setItem("anora.settings", JSON.stringify({ v: 1, text: "small", density: "compact" })));
      await pc.reload({ waitUntil: "domcontentloaded" });
      await pc.waitForSelector(".level-btn");
      if (await until("another browser's old settings were not moved under the file's", () => file()?.density === "compact")) {
        const f = file();
        const d = await pc.evaluate(() => ({ ...document.documentElement.dataset }));
        if (f.text !== "large" || d.text !== "large" || d.density !== "compact") fail(`after another browser's move: file ${JSON.stringify(f)}, page ${d.text} ${d.density}`);
        else ok("another browser's old settings moved under the file's: its density (compact) added, the file's text size (large) kept");
      }
      await c.close();
    }

    // A change the server refuses (a 403, as after Anora restarted with the tab open): said, kept, and sent again at the
    // next load (it was dropped without a word, the file then putting the old value back at the reload).
    await pa.route("**/api/settings", (route) => (route.request().method() === "PUT"
      ? route.fulfill({ status: 403, contentType: "application/json",
        body: JSON.stringify({ detail: "refused: this page can only read, since this browser holds no key for this Anora; open the one-time link printed by `anora open` or `anora start` in its terminal (Enter there prints a new one)" }) })
      : route.continue()));
    await pick(pa, "text", "small");
    if (await until("a refused change of settings is not said", async () => (await pa.locator(".toast", { hasText: "can only read" }).count()) > 0, 5000)) {
      ok("a refused change of settings is said in a toast with the server's sentence");
    }
    if (file()?.text !== "large") fail(`the refused change reached settings.json: ${JSON.stringify(file())}`);
    await pa.unroute("**/api/settings");
    await pa.reload({ waitUntil: "domcontentloaded" });
    await pa.waitForSelector(".level-btn");
    if (await until("a refused change was not sent again at the next load", () => file()?.text === "small")) {
      const t = await pa.evaluate(() => document.documentElement.dataset.text);
      if (t !== "small") fail(`after the reload the page shows text ${t}, not the change made (small)`);
      else ok("a refused change is sent again at the next load and kept (text small)");
    }

    // Import refuses a file whose CSS is over the most the settings file keeps, in one sentence, changing nothing.
    {
      if (await pa.locator('input[name="settings-theme"]').count() === 0) await pa.locator('.rail-item[data-section="settings"]').click();
      const big = JSON.stringify({ anora: "settings", v: 1, theme: "light", css: "/*" + "x".repeat(200001) + "*/" });
      const was = JSON.stringify(file());
      await pa.locator('.settings-sheet input[type="file"]').setInputFiles({ name: "big.json", mimeType: "application/json", buffer: Buffer.from(big) });
      await pause(800);
      const said = await pa.locator(".settings-sheet").innerText();
      if (!/200,000/.test(said) || JSON.stringify(file()) !== was || await theme(pa) !== "dark") fail(`an import with CSS over 200,000 characters: ${JSON.stringify(file())}, theme ${await theme(pa)}`);
      else ok("an import whose CSS is over 200,000 characters is refused in one sentence, nothing changed");
    }

    // A move the server refuses (a 500, a full disk) keeps the old keys and says why; the next load moves them.
    {
      const d = await browser.newContext({ viewport: { width: 1400, height: 900 }, colorScheme: "light" });
      const pd = await d.newPage();
      watch(pd);
      await pd.goto(url, { waitUntil: "domcontentloaded" });
      await pd.waitForSelector(".level-btn");
      await pd.evaluate(() => {
        localStorage.clear();
        localStorage.setItem("anora.classes", "box");
        localStorage.setItem("anora.panel.code", "720");
      });
      await pd.route("**/api/settings", (route) => (route.request().method() === "PUT"
        ? route.fulfill({ status: 500, contentType: "application/json", body: JSON.stringify({ detail: "the disk is full" }) })
        : route.continue()));
      await pd.reload({ waitUntil: "domcontentloaded" });
      await pd.waitForSelector(".level-btn");
      await until("a refused move is not said", async () => (await pd.locator(".toast", { hasText: "the disk is full" }).count()) > 0, 5000);
      const kept = await pd.evaluate(() => ["anora.classes", "anora.panel.code"].filter((k) => localStorage.getItem(k) !== null));
      if (kept.length !== 2 || file()?.widths?.code) fail(`after a refused move: old keys ${kept.join(", ")}, file ${JSON.stringify(file())}`);
      else ok("a move the server refuses is said, and the old keys stay in the browser");
      await pd.unroute("**/api/settings");
      await pd.reload({ waitUntil: "domcontentloaded" });
      await pd.waitForSelector(".level-btn");
      if (await until("the move was not made at the load after a refusal", () => file()?.widths?.code === 720 && file()?.widths?.data === 720)) {
        const left2 = await pd.evaluate(() => ["anora.classes", "anora.panel.code"].filter((k) => localStorage.getItem(k) !== null));
        if (left2.length) fail(`the old keys stay after the move: ${left2.join(", ")}`);
        else if (file()?.classes !== "jenks") fail(`the move put the browser's classes over the file's: ${JSON.stringify(file())}`);
        else ok("the next load moves them under the file's (Code's width 720 added, Data's and the classes the file's) and removes the old keys");
      }
      await d.close();
    }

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
      // The one-time link it printed, opened in a browser as a person does: the cookie set on the 303 (SameSite=Strict)
      // is kept, the rest of the query and the hash too, and the page can then write; a second browser opening the
      // same link is told it was used, and its page can only read. The cookie the first got is this check's.
      const m = /http:\/\/\S+\?once=[A-Za-z0-9_-]+/.exec(said);
      if (!m) throw new Error(`anora start printed no one-time link: ${said}`);
      const link = m[0].replace("?once=", "?safe&once=") + "#level=2";
      const put = (page) => page.evaluate(async () => (await fetch("api/settings", { method: "PUT",
        headers: { "X-Anora": "1", "Content-Type": "application/json" }, body: JSON.stringify({ theme: "light" }) })).status);
      const l1 = await browser.newContext(), p1 = await l1.newPage();
      await p1.goto(link, { waitUntil: "domcontentloaded" });
      const held = (await l1.cookies(second)).find((c) => c.name === `anora_${AUX}`);
      if (p1.url() !== `${second}?safe#level=2` || !held) fail(`the printed link opened in a browser: at ${p1.url()}, cookie ${held ? "set" : "not set"}`);
      else if (await put(p1) !== 200) fail("the page the printed link opened cannot write");
      else ok(`the printed link opened in a browser lands on ${p1.url()} holding the cookie, and its page can write`);
      const l2 = await browser.newContext(), p2 = await l2.newPage();
      await p2.goto(link, { waitUntil: "domcontentloaded" });
      const used = await p2.locator("h1").innerText().catch(() => "");
      if (!/This one-time link was used/.test(used) || await put(p2) !== 403) fail(`a second browser opening the same link: "${used}"`);
      else ok("a second browser opening the same link is told it was used, and its page's changes are refused");
      await l2.close();
      await l1.close();
      if (held) await token.keep(second, `${held.name}=${held.value}`);    // for this check's own contexts and fetches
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
    const textBefore = file()?.text;
    await pa.goto(`${url}?safe`, { waitUntil: "domcontentloaded" });
    await pa.waitForSelector(".level-btn");
    await pause(1500);
    if (await theme(pa) !== "light") fail(`?safe shows ${await theme(pa)}, not the system's (light)`);
    else if (fs.readFileSync(FILE, "utf-8") !== before) fail("?safe changed settings.json by loading");
    else ok("?safe shows the system's theme and leaves settings.json as it was");
    await pick(pa, "theme", "light");
    if (!await until("a theme picked under ?safe is not in settings.json", () => file()?.theme === "light")) { /* said */ }
    else if (file()?.text !== textBefore) fail(`picking a theme under ?safe changed more than the theme: ${JSON.stringify(file())}`);
    else ok("a theme picked under ?safe is kept (light), and nothing else of the file changed");
    await pa.screenshot({ path: path.join(shots, "safe.png") });

    // The column drawn on the map is the project's (build/view.json), on any port and under the launcher.
    execFileSync(process.execPath, [path.join(__dirname, "fixture.cjs"), url],
      { stdio: "inherit", env: { ...process.env, VERIFY_SESSION: await token.session(url) } });
    const fx = require("./fixture.cjs");
    const X = `${fx.values.key}\u0000test_value`, Y = `${fx.outcome.key}\u0000test_outcome`;
    const two = `${project.replace(/[\\/]+$/, "")}-two`;
    fs.rmSync(two, { recursive: true, force: true });
    fs.cpSync(project, two, { recursive: true });
    const viewOf = (folder) => { try { return JSON.parse(fs.readFileSync(path.join(folder, "build", "view.json"), "utf-8")); } catch { return null; } };
    fs.rmSync(path.join(two, "build", "view.json"), { force: true });
    const drawn = (page) => page.locator(".data-pick select").inputValue();
    const choose = async (page, v) => {
      await page.waitForSelector(".data-pick select", { timeout: 60000 });
      await page.locator(".data-pick select").selectOption(v);
    };
    const openThere = async (folder) => {
      await pv.goto("about:blank");          // off the project open there first: opening another unmounts it
      const r = await fetch(new URL("api/start/open", second), { method: "POST", headers: await W(second), body: JSON.stringify({ path: folder }) });
      if (!r.ok) throw new Error(`the launcher did not open ${folder}: ${r.status} ${await r.text()}`);
      return new URL((await r.json()).url, second).href;
    };
    const shows = async (page, address, want, what) => {
      await page.goto(address, { waitUntil: "domcontentloaded" });
      await page.waitForSelector(".data-pick select", { timeout: 60000 });
      return until(what, async () => await drawn(page) === want);
    };
    await pa.goto(url, { waitUntil: "domcontentloaded" });
    await choose(pa, X);
    if (await until("the column drawn on the first port is not in the project's build/view.json", () => viewOf(project)?.layer?.column === "test_value")) {
      ok(`a column drawn on the first port is kept in the project's build/view.json (${JSON.stringify(viewOf(project).layer)})`);
    }
    const v = await browser.newContext({ viewport: { width: 1400, height: 900 }, colorScheme: "light" });
    const pv = await v.newPage();
    watch(pv);
    if (await shows(pv, await openThere(project), X, "the project under the launcher does not draw the column drawn on the first port")) {
      ok("the same project under the launcher (another port, a fresh browser) draws the column drawn on the first port");
    }
    await pv.goto(await openThere(two), { waitUntil: "domcontentloaded" });
    await choose(pv, Y);
    await until("the column drawn in the second project is not in its build/view.json", () => viewOf(two)?.layer?.column === "test_outcome");
    const firstAgain = await shows(pv, await openThere(project), X, "the first project under the launcher lost its column to the second's");
    const twoAgain = await shows(pv, await openThere(two), Y, "the second project under the launcher does not draw its own column");
    if (firstAgain && twoAgain && viewOf(project)?.layer?.column === "test_value") {
      ok("two projects under the launcher keep their own columns (test_value and test_outcome), each in its build/view.json");
    }
    // The browser's old key: moved once into a project that has its column, then removed; kept by one that has not.
    await pv.evaluate(() => localStorage.setItem("anora.layer", JSON.stringify({ key: "nope", column: "nothing" })));
    fs.rmSync(path.join(two, "build", "view.json"), { force: true });
    await pv.goto(pv.url().split("#")[0], { waitUntil: "domcontentloaded" });    // the address, without the column it names
    await pv.waitForSelector(".data-pick select", { timeout: 60000 });
    if (await until("a project without the old key's column did not answer it", () => viewOf(two) !== null)) {
      const left = await pv.evaluate(() => localStorage.getItem("anora.layer"));
      if (viewOf(two).layer !== null || left === null || await drawn(pv) !== "") fail(`an old key naming a column the project has not: ${JSON.stringify(viewOf(two))}, key ${left}, drawn ${JSON.stringify(await drawn(pv))}`);
      else ok("the browser's old anora.layer naming a column the project has not is not moved there, and stays in the browser");
    }
    fs.rmSync(path.join(project, "build", "view.json"), { force: true });
    await pa.evaluate((k) => localStorage.setItem("anora.layer", JSON.stringify({ key: k, column: "test_outcome" })), fx.outcome.key);
    await pa.goto(url, { waitUntil: "domcontentloaded" });
    await pa.waitForSelector(".data-pick select", { timeout: 60000 });
    if (await until("the browser's old anora.layer was not moved into the project", () => viewOf(project)?.layer?.column === "test_outcome")) {
      const left = await pa.evaluate(() => localStorage.getItem("anora.layer"));
      await until("the moved column is not drawn", async () => await drawn(pa) === Y);
      if (left !== null) fail(`the old key stays after the move: ${left}`);
      else ok("the browser's old anora.layer naming a column the project has is moved into its build/view.json, drawn, and the key removed");
    }
    await pv.screenshot({ path: path.join(shots, "launcher-column.png") });
    await v.close();

    // Remove Anora's settings (PLAN_1_0 0.5, State and uninstall): About's button asks first; kept, nothing goes; then
    // settings.json and the other files Anora wrote leave the settings folder and this browser's copy goes, the page
    // shows the app's own settings, and a file Anora did not write stays, as does the project.
    if (process.env.PYTHON_KEYRING_BACKEND !== "keyring.backends.fail.Keyring") {
      fail("Remove Anora's settings not checked: it would take the AI key from this machine's own keychain; export "
           + "PYTHON_KEYRING_BACKEND=keyring.backends.fail.Keyring for the server and this script (the header)");
    } else {
      const mine = path.join(settingsDir, "notes.txt");
      fs.writeFileSync(mine, "mine");
      const projectBefore = fs.readdirSync(project).sort().join(",");
      await pa.goto(url, { waitUntil: "domcontentloaded" });
      await pa.waitForSelector(".level-btn");
      await pick(pa, "theme", "dark");
      await until("the theme picked before the removal is not in settings.json", () => file()?.theme === "dark");
      const remove = pa.getByRole("button", { name: "Remove Anora's settings" });
      await remove.scrollIntoViewIfNeeded();
      await remove.click();
      await pa.locator(".settings-ask").filter({ hasText: "AI key" }).getByRole("button", { name: "Keep them" }).click();
      await pause(500);
      if (file()?.theme !== "dark") fail(`"Keep them" removed the settings: ${JSON.stringify(file())}`);
      else ok("Remove Anora's settings asks first, and \"Keep them\" removes nothing");
      await remove.click();
      await pa.getByRole("button", { name: "Remove them" }).click();
      if (await until("Remove them did not remove settings.json", () => !fs.existsSync(FILE))) {
        const said = await pa.locator(".settings-sheet [role=status]").innerText().catch(() => "");
        const copy = await pa.evaluate(() => localStorage.getItem("anora.settings"));
        const left = fs.readdirSync(settingsDir).sort();
        if (!/Anora's settings are removed/.test(said) || copy !== null || await theme(pa) !== "light"
            || left.join(",") !== "notes.txt" || fs.readFileSync(mine, "utf-8") !== "mine"
            || fs.readdirSync(project).sort().join(",") !== projectBefore) {
          fail(`after the removal: said ${JSON.stringify(said)}, browser copy ${copy}, theme ${await theme(pa)}, left ${left}`);
        } else {
          ok(`Remove them: settings.json, user.json and the logs leave the settings folder (left: ${left}), this browser's copy goes, the page shows the app's theme, the project is as it was`);
        }
        await pa.locator(".settings-sheet [role=status]").scrollIntoViewIfNeeded().catch(() => {});
        await pa.screenshot({ path: path.join(shots, "removed.png") });
        await pa.reload({ waitUntil: "domcontentloaded" });
        await pa.waitForSelector(".level-btn");
        await pause(1500);
        if (await theme(pa) !== "light" || fs.existsSync(FILE)) fail(`after a reload: theme ${await theme(pa)}, settings.json ${fs.existsSync(FILE)}`);
        else ok("after a reload the page still shows the app's own settings and writes no settings.json");
      }
    }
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
