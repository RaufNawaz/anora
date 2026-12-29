// Browser check of the workbench views no other check opens (docs/PLAN_1_0.md, F7): the Code view (web/src/Code.tsx),
// the formula box (Formula.tsx) and a note's preview (Notes.tsx), Browse (Browse.tsx), the Settings section
// (Settings.tsx, ?safe) and the AI panel (Ai.tsx) against tools/ci/fake_ai.py. Against a running Anora server serving a
// THROWAWAY COPY of a project that has the two made-up datasets imported and no plan (`node web/scripts/fixture.cjs
// <server url>` imports them; VERIFY_FIXTURE names the project's fixture, Pakistan's by default): it writes code files
// and a note into the copy, keeps a variable, connects an AI and saves a blinded plan. Start the server with
// ANORA_SETTINGS_DIR set to a throwaway folder (the AI's connection is written there) and the stub beside it:
//
//   python tools/ci/fake_ai.py 8790 &
//   ANORA_SETTINGS_DIR=/tmp/ci/settings anora open --project /tmp/ci/workbench --port 8750 --no-browser &
//   VERIFY_LINK=<the one-time link it printed> \
//     VERIFY_FAKE_AI=http://127.0.0.1:8790/v1 node web/scripts/verify_workbench.cjs http://127.0.0.1:8750/ /tmp/shots
//
// At 1400x900, light: Code: chooses Python if no language is set, makes a code file working on the fixture's level,
// types a line into the editor, saves (the unsaved mark goes, the server has the line), runs it and reads what it
// printed; opens the formula box, types a formula, sees it typeset, its preview's histogram and the line of code,
// inserts the line, saves and runs, and keeps the new variable with a label (the server lists it); with the file changed
// through the API behind an unsaved edit, Save is refused and asks (the file on disk unchanged) and "Save over it"
// writes the page's text; Add to main file shows its diff, is refused when the main file changed under it (the main
// file unchanged) and, shown again, writes the file's body under the main file's text; makes a note and sees
// its Markdown and its $...$ typeset in the preview, and with the note deleted through the API behind an edit, Save
// asks and "Save over it" writes it again. Browse: every variable at the fixture's level, sorted by test_value
// (ascending, and the values in order), filtered by a unit's name (one row); "b" from the map opens it at the map's
// level, "b" in the find box is a letter, and Go to anything lists it with its key. Settings: a text size applies at once; the
// tokens and the CSS box are behind "Advanced: your CSS" (aria-expanded), shut until opened; a CSS rule applies at once; with ?safe neither does and the safe-mode notice shows; without it both apply again. AI: connects to the stub
// (no key), reads the notice, sends a message; the stub's call of the variables tool is asked for and allowed once; the
// stub's reply names the characters sent back; disconnects. Then a blinded plan is saved through the API and Browse
// withholds test_outcome (no values, no sort). At 390x844 (touch), dark: a link to the Code view and one to the AI panel
// each say they open on a larger screen (decision 12: the phone is a reader; reader.cjs), without sideways scroll. No
// console error. Exits 1 on any failure.
const launch = require("./launch.cjs");
const token = require("./token.cjs");
const { phoneReader } = require("./reader.cjs");
const fs = require("fs");
const path = require("path");

const [url, outDir] = process.argv.slice(2);
if (!url || !outDir) {
  console.error("usage: node verify_workbench.cjs <server url> <screenshot folder>");
  process.exit(2);
}
fs.mkdirSync(outDir, { recursive: true });
// The project's names come from VERIFY_FIXTURE (fixture.cjs; Pakistan's by default).
const FX = require("./fixture.cjs");
const FAKE_AI = process.env.VERIFY_FAKE_AI || "http://127.0.0.1:8790/v1";
const BASEMAP_HOST = "tiles.openfreemap.org";
const STAMP = Date.now().toString(36);
const FILE = `wb_${STAMP}`;
const VAR = `wb_twice_${STAMP}`;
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

/** Open a section from the rail unless it is open already. */
async function openSection(page, act, id) {
  await page.waitForSelector(`.rail-item[data-section=${id}]`, { timeout: 60000 });
  if (!(await page.locator(`#section-panel[data-section=${id}]:not([hidden])`).count())) await act(page.locator(`.rail-item[data-section=${id}]`));
}

async function shot(page, name) {
  const f = path.join(outDir, `workbench-${name}.png`);
  await page.screenshot({ path: f });
  console.log(`  shot ${f}`);
}

async function sideways(page, ctx, where) {
  const s = await page.evaluate(() => ({ sw: document.scrollingElement.scrollWidth, cw: document.scrollingElement.clientWidth }));
  if (s.sw > s.cw) fail(ctx, `${where}: the page scrolls sideways (${s.sw} > ${s.cw})`);
}

async function newContext(browser, size, theme) {
  const phone = size.width < 600;
  const context = await browser.newContext({ viewport: size, colorScheme: theme, ...(phone ? { hasTouch: true, isMobile: true } : {}) });
  const page = await context.newPage();
  const errors = [];
  page.on("console", (m) => {
    if (m.type() === "error" && !m.text().includes(BASEMAP_HOST) && !(m.location()?.url ?? "").includes(BASEMAP_HOST)
      && !/ERR_TUNNEL_CONNECTION_FAILED|ERR_NAME_NOT_RESOLVED|ERR_INTERNET_DISCONNECTED/.test(m.text()))
      errors.push(m.text().startsWith("Failed to load resource") ? `${m.text()} ${m.location()?.url ?? ""}` : m.text());   // the browser's line names no address
  });
  page.on("pageerror", (e) => errors.push(`pageerror: ${e.message}`));
  return { context, page, errors, act: (l) => (phone ? l.tap() : l.click()) };
}

/** Put text into the Monaco editor at its end, as typed (insertText: no auto-closed brackets). */
async function typeAtEnd(page, text) {
  await page.locator(".code-editor .view-lines").click();
  await page.keyboard.press("Control+End");
  await page.keyboard.insertText(text);
}

async function save(page) {
  await page.locator(".code-tools .btn", { hasText: "Save" }).click();
  await page.waitForFunction(() => !document.querySelector(".code-tab .code-dirty"), null, { timeout: 15000 });
}

/** Run the open file; the newest run's block once it has finished. */
async function run(page) {
  // A run clears the blocks before it: the ones shown now are marked, and the new one is the unmarked one.
  await page.evaluate(() => document.querySelectorAll(".code-run").forEach((r) => { r.dataset.seen = "1"; }));
  await page.locator(".code-tools .btn-primary", { hasText: "Run" }).click();
  await page.waitForFunction(() => document.querySelector(".code-run:not([data-seen])") && !/running/.test(document.querySelector("#code-out-title")?.textContent ?? ""),
    null, { timeout: 120000 });
  return page.locator(".code-run").first();
}

async function code(page, act, ctx) {
  await openSection(page, act, "code");
  await page.waitForSelector(".code-sheet .code-body", { timeout: 30000 });
  await page.waitForFunction(() => document.querySelector(".code-choose") || !document.querySelector(".code-file-actions .btn")?.disabled, null, { timeout: 30000 });
  if (await page.locator(".code-choose").count()) {
    await page.locator(".code-choose .btn", { hasText: "Python" }).click();
    await page.waitForSelector(".code-choose", { state: "detached", timeout: 15000 });
  }
  const st = await api("GET", "/api/code/state");
  if (st.language !== "python") return fail(ctx, `the project's code is in ${st.language}; this check writes Python`);
  ok("the project's code is in Python");

  // A new file, an edit, saved, run.
  await page.locator(".code-file-actions .btn", { hasText: "New file" }).click();
  await page.locator(".code-form input[type=text]").fill(FILE);
  await page.locator(".code-form select").selectOption(FX.unit);
  await page.locator(".code-form .btn-primary").click();
  const file = `code/${FILE}.py`;
  await page.waitForFunction((f) => [...document.querySelectorAll(".code-tab")].some((t) => t.textContent.includes(f)), `${FILE}.py`, { timeout: 15000 });
  await page.waitForFunction(() => /anora: end table/.test((document.querySelector(".code-editor .view-lines")?.textContent ?? "").replace(/\u00a0/g, " ")), null, { timeout: 15000 })
    .then(() => ok(`${file} made and open, its table loaded in its first lines`), () => fail(ctx, `${file} did not open with its table lines`));
  await typeAtEnd(page, `\nprint("workbench ${STAMP}", len(d))\n`);
  if (!(await page.locator(".code-tab .code-dirty").count())) fail(ctx, "an edit left no unsaved mark on the tab");
  await save(page).catch(() => fail(ctx, "the unsaved mark stayed after Save"));
  const saved = await api("GET", `/api/code/file?path=${encodeURIComponent(file)}`);
  if (!saved.text?.includes(`print("workbench ${STAMP}", len(d))`)) fail(ctx, `the server's ${file} lacks the line typed: ${JSON.stringify(saved.text?.slice(-200))}`);
  else ok(`edited and saved: the server's ${file} has the line typed`);
  const units = (await api("GET", `/api/levels/${FX.level}/units`)).length;
  const r1 = await run(page);
  const out = await r1.locator(".code-log").innerText().catch(() => "");
  if (!out.includes(`workbench ${STAMP} ${units}`)) fail(ctx, `the run printed ${JSON.stringify(out.slice(0, 300))}; want "workbench ${STAMP} ${units}"`);
  else ok(`run: it printed "workbench ${STAMP} ${units}" (the table has a row per unit)`);

  // The formula box: typeset, previewed, its line inserted, run, the variable kept.
  await page.locator(".code-tools .btn", { hasText: "Formula" }).click();
  await page.locator(".fx-input").fill(`${VAR} = test_value * 2`);
  await page.waitForSelector(".fx-typeset .katex", { timeout: 15000 })
    .then(() => ok("the formula typeset"), () => fail(ctx, "the formula was not typeset"));
  await page.waitForSelector(".fx-preview .fx-hist .ex-bar", { timeout: 15000 }).catch(() => {});
  const stats = await page.locator(".fx-preview .fx-stats").innerText().catch(() => "");
  const values = await api("GET", `/api/layers/${FX.values.key}/test_value?level=${FX.level}`);
  const n = Object.values(values).filter((v) => typeof v === "number").length;
  if (!stats.startsWith(`${n} with a value`) || !(await page.locator(".fx-preview .fx-hist .ex-bar").count())) fail(ctx, `formula preview "${stats}"; want ${n} with a value and a histogram`);
  else ok(`formula preview: "${stats.replace(/\s+/g, " ")}", with a histogram`);
  const line = await page.locator(".fx-code").innerText().catch(() => "");
  if (!line.includes(VAR) || !line.includes("test_value")) fail(ctx, `the formula's line of code: ${JSON.stringify(line)}`);
  await page.locator(".fx-actions .btn-primary").click();
  await page.waitForFunction((v) => (document.querySelector(".code-editor .view-lines")?.textContent ?? "").replace(/\u00a0/g, " ").includes(v), VAR, { timeout: 15000 })
    .then(() => ok(`the formula's line inserted: ${line.trim()}`), () => fail(ctx, "the formula's line is not in the editor"));
  await save(page).catch(() => fail(ctx, "the unsaved mark stayed after Save"));
  const r2 = await run(page);
  const newVar = r2.locator(".code-var", { has: page.locator(".code-var-name", { hasText: new RegExp(`^${VAR}$`) }) });
  if (!(await newVar.count())) {
    fail(ctx, `the run offers no new variable ${VAR}: ${(await r2.innerText()).slice(0, 300)}`);
  } else {
    const facts = await newVar.locator(".num").innerText();
    if (!facts.startsWith(`${n} with a value`)) fail(ctx, `${VAR}: "${facts}"; want ${n} with a value`);
    await newVar.locator("input[type=text]").fill("Twice the made-up test value");
    await newVar.locator(".btn-primary", { hasText: "Keep" }).click();
    await newVar.locator(".note", { hasText: "Kept." }).waitFor({ timeout: 30000 })
      .then(() => ok(`${VAR} kept: ${facts}`), () => fail(ctx, `${VAR} not kept`));
    const v = await api("GET", "/api/variables");
    const kept = v.variables.find((x) => x.key === VAR);
    if (!kept || kept.label !== "Twice the made-up test value") fail(ctx, `the server's variables: ${JSON.stringify(kept)}`);
    else ok(`the server lists ${VAR}, labelled "${kept.label}"`);
  }

  // A change on disk behind the open editor (another tab): Save is refused (409) and asks; "Save over it" replaces
  // the version there now, sending that version's hash (the server needs base_sha256), and nothing else.
  await typeAtEnd(page, `# mine ${STAMP}\n`);
  const disk = await api("GET", `/api/code/file?path=${encodeURIComponent(file)}`);
  await api("PUT", "/api/code/file", { path: file, text: `${disk.text}# theirs ${STAMP}\n`, base_sha256: disk.sha256 });
  await page.locator(".code-tools .btn", { hasText: "Save" }).click();
  const asked = page.locator(".code-ask[role=alert]", { hasText: "changed on disk since it was opened here" });
  await asked.waitFor({ timeout: 15000 }).then(() => ok("a save over a change made on disk is refused, and the page asks"),
    () => fail(ctx, "no conflict question after saving over a change made on disk"));
  const onDisk = (await api("GET", `/api/code/file?path=${encodeURIComponent(file)}`)).text;
  if (!onDisk.includes(`# theirs ${STAMP}`) || onDisk.includes(`# mine ${STAMP}`)) fail(ctx, `the refused save changed ${file}: ${JSON.stringify(onDisk.slice(-120))}`);
  else ok("the refused save left the other tab's change on disk");
  await asked.locator(".btn", { hasText: "Save over it" }).click();
  await page.waitForFunction(() => !document.querySelector(".code-tab .code-dirty"), null, { timeout: 15000 }).catch(() => {});
  const over = (await api("GET", `/api/code/file?path=${encodeURIComponent(file)}`)).text;
  if (!over.includes(`# mine ${STAMP}`) || over.includes(`# theirs ${STAMP}`) || await asked.count()) fail(ctx, `Save over it: ${JSON.stringify(over.slice(-120))}, question still shown: ${await asked.count()}`);
  else ok("Save over it wrote the page's text over the change on disk");

  // Add to main file: a diff, written on accept only over the main file the diff was made from.
  const mainRel = (await api("GET", "/api/code/state")).units.find((u) => u.key === FX.unit)?.main;
  const readMain = () => api("GET", `/api/code/file?path=${encodeURIComponent(mainRel)}`).catch(() => null);
  const m0 = await readMain();
  const addToMain = async () => {
    await page.locator(".code-tools .btn", { hasText: "Add to main file" }).click();
    await page.waitForSelector(".code-diff", { timeout: 15000 });
  };
  await addToMain();
  const elsewhere = `${m0?.text ?? ""}# main changed elsewhere ${STAMP}\n`;
  await api("PUT", "/api/code/file", { path: mainRel, text: elsewhere, base_sha256: m0?.sha256 ?? null });
  await page.locator(".code-diff .btn-primary", { hasText: "Accept and write it" }).click();
  await page.locator(".code-sheet .failure .error", { hasText: "was not changed" }).waitFor({ timeout: 15000 })
    .then(() => ok("Add to main over a main file changed since the diff is refused, and says so"), () => fail(ctx, "no refusal when the main file changed under the diff"));
  if ((await readMain())?.text !== elsewhere) fail(ctx, `the refused Add to main changed ${mainRel}`);
  await page.locator(".code-diff .btn", { hasText: "Cancel" }).click();
  await addToMain();
  await page.locator(".code-diff .btn-primary", { hasText: "Accept and write it" }).click();
  await page.waitForSelector(".code-diff", { state: "detached", timeout: 15000 }).catch(() => {});
  const m2 = (await readMain())?.text ?? "";
  if (!m2.includes(`# main changed elsewhere ${STAMP}`) || !m2.includes(`print("workbench ${STAMP}", len(d))`) || !m2.includes(`from ${file}`)) fail(ctx, `${mainRel} after Add to main: ${JSON.stringify(m2.slice(-300))}`);
  else ok(`Add to main wrote ${file}'s body under the main file's text as it was shown`);
  await sideways(page, ctx, "the Code view");
  await shot(page, "code");

  // A note: Markdown and $...$ in the preview.
  await page.locator(".code-file-actions .btn", { hasText: "New note" }).click();
  await page.locator(".code-form input[type=text]").fill(`note_${STAMP}`);
  await page.locator(".code-form .btn-primary").click();
  await page.waitForFunction((f) => [...document.querySelectorAll(".code-tab")].some((t) => t.textContent.includes(f)), `note_${STAMP}.md`, { timeout: 15000 });
  await typeAtEnd(page, "\n# Derivation\n\nTwice the value, $2x$.\n");
  await page.waitForFunction(() => document.querySelector(".code-preview .notes-preview h1")?.textContent === "Derivation"
    && document.querySelector(".code-preview .notes-preview .katex"), null, { timeout: 15000 })
    .then(() => ok("the note's preview: its heading, and $2x$ typeset"), async () => fail(ctx, `the note's preview: ${await page.locator(".code-preview").innerHTML().catch(() => "none")}`));
  await save(page).catch(() => fail(ctx, "the note's unsaved mark stayed after Save"));
  // The note deleted elsewhere while open with an edit: Save is refused and asks; "Save over it" writes it again.
  const note = `code/notes/note_${STAMP}.md`;
  await typeAtEnd(page, `Kept ${STAMP}.\n`);
  await api("DELETE", `/api/code/file?path=${encodeURIComponent(note)}`);
  await page.locator(".code-tools .btn", { hasText: "Save" }).click();
  const gone = page.locator(".code-ask[role=alert]", { hasText: "changed on disk since it was opened here" });
  await gone.waitFor({ timeout: 15000 }).then(() => gone.locator(".btn", { hasText: "Save over it" }).click(),
    () => fail(ctx, "no conflict question after saving a note deleted elsewhere"));
  await page.waitForFunction(() => !document.querySelector(".code-tab .code-dirty"), null, { timeout: 15000 }).catch(() => {});
  const back = await api("GET", `/api/code/file?path=${encodeURIComponent(note)}`).catch(() => null);
  if (!back?.text.includes(`Kept ${STAMP}.`)) fail(ctx, `the note deleted elsewhere, after Save over it: ${JSON.stringify(back?.text ?? null)}`);
  else ok("a note deleted elsewhere: Save asks, and Save over it writes it again with the page's text");
  await shot(page, "note");
}

async function browse(page, act, ctx, blinded) {
  await openSection(page, act, "data");
  await act(page.locator("[data-host=data] .cj-view", { hasText: "Datasets" }));     // Data opens on the Study home
  await page.waitForSelector("[data-host=data] .browse-all", { timeout: 30000 });
  await page.locator("[data-host=data] .browse-all").click();
  const sel = page.locator("[data-host=data] .browse-picks select");
  await page.waitForFunction(() => !document.querySelector("[data-host=data] .browse-picks select")?.disabled, null, { timeout: 30000 });
  await sel.selectOption(FX.unit);
  await page.waitForSelector("[data-host=data] .browse-table tbody tr", { timeout: 30000 });
  const head = async (key) => page.locator(`[data-host=data] .browse-table th[title="${key}"]`);
  if (blinded) {
    const th = await head("test_outcome");
    const why = await th.locator(".browse-why").innerText().catch(() => "");
    const sortable = await th.locator(".browse-sort").count();
    const col = await page.evaluate(() => [...document.querySelectorAll("[data-host=data] .browse-table thead th")].findIndex((t) => t.title === "test_outcome"));
    const cells = await page.evaluate((i) => [...document.querySelectorAll("[data-host=data] .browse-table tbody tr")].map((r) => r.children[i]?.textContent ?? ""), col);
    if (!/blinded until the plan is sealed/.test(why) || sortable || cells.some((c) => c !== "")) fail(ctx, `blinded test_outcome: "${why}", sortable ${sortable}, cells ${JSON.stringify(cells.slice(0, 5))}`);
    else ok("Browse withholds test_outcome while the plan blinds it: no values, no sort, the reason said");
    await shot(page, "browse-blinded");
    return;
  }
  // Sorted by test_value, ascending: the column's values in order (empty cells last or first, as the server sends).
  await (await head("test_value")).locator(".browse-sort").click();
  await page.waitForFunction(() => document.querySelector('[data-host=data] .browse-table th[title="test_value"]')?.getAttribute("aria-sort") === "ascending", null, { timeout: 15000 })
    .catch(() => {});
  const sort = await (await head("test_value")).getAttribute("aria-sort");
  const col = await page.evaluate(() => [...document.querySelectorAll("[data-host=data] .browse-table thead th")].findIndex((t) => t.title === "test_value"));
  const nums = (await page.evaluate((i) => [...document.querySelectorAll("[data-host=data] .browse-table tbody tr")].map((r) => r.children[i]?.textContent ?? ""), col))
    .filter((t) => t !== "").map((t) => Number(t.replace(/,/g, "")));
  const inOrder = nums.every((x, i) => i === 0 || nums[i - 1] <= x);
  if (sort !== "ascending" || !nums.length || !inOrder) fail(ctx, `sorted by test_value: aria-sort ${sort}, values ${JSON.stringify(nums)}`);
  else ok(`Browse sorted by test_value, ascending: ${nums.length} values in order (${nums[0]} to ${nums[nums.length - 1]})`);
  await page.locator("[data-host=data] .browse-picks input[type=search]").fill(FX.meant.name);
  await page.waitForFunction((n) => {
    const rows = [...document.querySelectorAll("[data-host=data] .browse-table tbody tr")];
    return rows.length === 1 && rows[0].textContent.includes(n);
  }, FX.meant.name, { timeout: 15000 })
    .then(() => ok(`Browse filtered by "${FX.meant.name}": one row`), async () => fail(ctx, `filtered by "${FX.meant.name}": ${await page.locator("[data-host=data] .browse-table tbody").innerText().catch(() => "no table")}`));
  await sideways(page, ctx, "Browse");
  await shot(page, "browse");
}

/** Browse one key away (PLAN_1_0, Accessibility): "b" from the map opens Browse at the map's level, the coarser one
 * (FX.fe: Browse's own start is the finest) and then, after Esc and another level, that one; typed in the find box it
 * is a letter; Go to anything lists it with its key. */
async function browseKey(browser, ctx) {
  const { context, page, errors } = await newContext(browser, { width: 1400, height: 900 }, "light");
  await page.goto(url, { waitUntil: "domcontentloaded" });
  await page.waitForSelector(".rail-item[data-section=data]", { timeout: 60000 });
  await page.locator(`.level-btn:has-text("${FX.fe_label}")`).first().click();
  await page.keyboard.press("/");
  await page.keyboard.type("b");
  const typed = { value: await page.locator(".find input").inputValue(), open: await page.locator("[data-host=data] .browse-table").count() };
  await page.keyboard.press("Escape");
  /** "b" pressed with the map's level `label`: the rows Browse shows and the unit it is at. */
  const browseAt = async (label, unit) => {
    await page.locator(`.level-btn:has-text("${label}")`).first().click();
    await page.evaluate(() => document.activeElement?.blur());
    await page.keyboard.press("b");
    await page.waitForFunction((u) => document.querySelector("[data-host=data] .browse-picks select")?.value === u
      && document.querySelector("[data-host=data] .browse-table tbody tr"), unit, { timeout: 30000 }).catch(() => {});
    return { rows: await page.locator("[data-host=data] .browse-table tbody tr").count(), unit: await page.locator("[data-host=data] .browse-picks select").inputValue().catch(() => "") };
  };
  const coarse = await browseAt(FX.fe_label, FX.fe);
  await page.keyboard.press("Escape");
  const fine = await browseAt(FX.unit_label, FX.unit);
  if (typed.value !== "b" || typed.open) fail(ctx, `"b" typed in the find box: ${JSON.stringify(typed)}`);
  else if (!coarse.rows || coarse.unit !== FX.fe) fail(ctx, `"b" from the map at ${FX.fe_label}: ${JSON.stringify(coarse)}, want Browse at ${FX.fe}`);
  else if (!fine.rows || fine.unit !== FX.unit) fail(ctx, `"b" again, after Esc, at ${FX.unit_label}: ${JSON.stringify(fine)}, want Browse at ${FX.unit}`);
  else ok(`"b" from the map opens Browse at the map's level (${coarse.rows} rows of ${coarse.unit}; after Esc, ${fine.rows} rows of ${fine.unit}); in the find box it is a letter`);
  await page.keyboard.press("Control+k");
  await page.waitForSelector("dialog.palette[open]");
  await page.keyboard.type("Browse the values");
  const item = await page.locator("dialog.palette .palette-item").first().innerText().catch(() => "");
  if (!/Browse the values as a table/.test(item) || !/key B/.test(item)) fail(ctx, `Go to anything's Browse: ${JSON.stringify(item)}`);
  else ok(`Go to anything lists it: ${item.replace(/\s+/g, " ")}`);
  await page.keyboard.press("Escape");
  if (errors.length) fail(ctx, `console errors with the Browse key: ${errors.join(" | ")}`);
  await context.close();
}

async function settings(browser, ctx) {
  const { context, page, errors, act } = await newContext(browser, { width: 1400, height: 900 }, "light");
  const RULE = ".rail { outline: 3px solid rgb(1, 2, 3); }";
  const outline = () => page.evaluate(() => getComputedStyle(document.querySelector(".rail")).outlineColor);
  await page.goto(url, { waitUntil: "domcontentloaded" });
  await openSection(page, act, "settings");
  await page.waitForSelector(".settings-sheet", { timeout: 30000 });
  await page.locator("input[name=settings-text][value=large]").check();
  const text = await page.evaluate(() => document.documentElement.dataset.text);
  if (text !== "large") fail(ctx, `the text size "Large" set data-text=${text}`);
  else ok("Settings: Large text applies at once (data-text=large)");
  // The tokens (and the CSS box) behind "Advanced: your CSS" (PLAN_1_0 0.4), shut until asked.
  const advanced = page.locator(".settings-sheet button.settings-disclose", { hasText: "Advanced: your CSS" });
  const shut = { expanded: await advanced.getAttribute("aria-expanded"), names: await page.locator(".settings-sheet .settings-names").count() };
  await advanced.click();
  await page.locator(".settings-sheet .settings-names li").first().waitFor({ timeout: 30000 }).catch(() => {});
  const open = { expanded: await advanced.getAttribute("aria-expanded"), names: await page.locator(".settings-sheet .settings-names li").count() };
  if (shut.expanded !== "false" || shut.names || open.expanded !== "true" || open.names < 100) fail(ctx, `Advanced: your CSS: shut ${JSON.stringify(shut)}, open ${JSON.stringify(open)}`);
  else ok(`Settings: the ${open.names} tokens and class names are behind "Advanced: your CSS" (aria-expanded), shut until asked`);
  await page.locator(".settings-sheet .settings-css .view-lines").click();
  await page.keyboard.insertText(RULE);
  await page.waitForFunction(() => /rgb\(1, 2, 3\)/.test(getComputedStyle(document.querySelector(".rail")).outlineColor), null, { timeout: 10000 })
    .then(() => ok("Settings: a CSS rule typed applies after a short pause"), async () => fail(ctx, `the CSS rule did not apply: ${await outline()}`));
  await shot(page, "settings");
  const plain = page.url().split("#")[0].split("?")[0];
  await page.goto(`${plain}?safe`, { waitUntil: "domcontentloaded" });
  await openSection(page, act, "settings");
  await page.waitForSelector(".settings-sheet", { timeout: 30000 });
  const safe = { text: await page.evaluate(() => document.documentElement.dataset.text), outline: await outline(),
    notice: await page.locator(".settings-ask", { hasText: "Safe mode" }).count() };
  if (safe.text === "large" || /rgb\(1, 2, 3\)/.test(safe.outline) || !safe.notice) fail(ctx, `with ?safe: ${JSON.stringify(safe)}`);
  else ok("with ?safe neither the text size nor the CSS applies, and the safe-mode notice shows");
  await shot(page, "settings-safe");
  await page.goto(plain, { waitUntil: "domcontentloaded" });
  await page.waitForSelector(".rail-item", { timeout: 60000 });
  await page.waitForFunction(() => document.documentElement.dataset.text === "large" && /rgb\(1, 2, 3\)/.test(getComputedStyle(document.querySelector(".rail")).outlineColor), null, { timeout: 10000 })
    .then(() => ok("without ?safe both apply again"), () => fail(ctx, "without ?safe the settings did not apply again"));
  if (errors.length) fail(ctx, `console errors in Settings: ${errors.join(" | ")}`);
  await context.close();
}

async function ai(page, act, ctx) {
  const state = await api("GET", "/api/ai");
  if (state.connection && !/^http:\/\/127\.0\.0\.1[:/]/.test(state.connection.base_url ?? "")) {
    throw new Error(`an AI is connected to ${state.connection.base_url}: give the check a server with ANORA_SETTINGS_DIR set to a throwaway folder`);
  }
  await openSection(page, act, "ai");
  await page.waitForSelector(".ai-sheet .ai-body", { timeout: 30000 });
  if (await page.locator(".ai-conn").count()) await page.locator(".ai-conn .btn", { hasText: "Disconnect" }).click();
  await page.waitForSelector(".ai-form", { timeout: 15000 });
  await page.locator(".ai-form select").selectOption("openai");
  await page.locator(".ai-form label", { hasText: "Address" }).locator("input").fill(FAKE_AI);
  await page.locator(".ai-form label", { hasText: "Model" }).locator("input").fill("fake");
  await page.locator(".ai-form .btn-primary", { hasText: "Connect" }).click();
  await page.locator(".ai-notice .btn-primary", { hasText: "I understand" }).click({ timeout: 15000 })
    .then(() => ok(`connected to the stub at ${FAKE_AI} (no key); the notice read`), () => fail(ctx, "no notice after connecting"));
  await page.locator("#ai-text").fill("Which variables does this project have?");
  await page.locator(".ai-send .btn-primary", { hasText: "Send" }).click();
  const ask = page.locator(".ai-ask");
  await ask.waitFor({ timeout: 30000 });
  const title = await ask.locator("h3").innerText();
  if (!/asks to use variables/.test(title)) fail(ctx, `the AI's request: "${title}"`);
  else ok(`the stub's tool call is asked for: "${title}"`);
  if (!(await page.locator(".ai-send textarea").isDisabled())) fail(ctx, "the message box is open while the AI's request waits");
  await ask.locator(".btn", { hasText: "Allow once" }).click();
  await page.waitForFunction(() => /Fake AI: the variables tool sent back \d+ characters\./.test(document.querySelector(".ai-steps")?.textContent ?? ""), null, { timeout: 30000 })
    .then(() => ok("allowed once: the stub's reply shown, the call and what was sent back listed"), async () => fail(ctx, `no reply: ${await page.locator(".ai-steps").innerText()}`));
  const calls = await page.locator(".ai-steps .ai-call").count();
  if (calls !== 1) fail(ctx, `${calls} calls listed; want 1`);
  if (await page.locator(".ai-grants li").count()) fail(ctx, "a grant was kept after Allow once");
  await shot(page, "ai");
  await page.locator(".ai-conn .btn", { hasText: "Disconnect" }).click();
  await page.waitForSelector(".ai-form", { timeout: 15000 })
    .then(() => ok("disconnected"), () => fail(ctx, "Disconnect did not bring the form back"));
}

async function desktop(browser) {
  const ctx = "desktop-light";
  console.log(`\n${ctx}`);
  if ((await api("GET", "/api/plan")).state.exists) throw new Error("this project already has a plan: give the check a fresh copy");
  for (const k of [FX.values.key, FX.outcome.key]) {
    if (!(await api("GET", "/api/datasets")).some((d) => d.key === k && d.layer)) throw new Error(`no dataset ${k}: run node web/scripts/fixture.cjs ${url} first`);
  }
  const { context, page, errors, act } = await newContext(browser, { width: 1400, height: 900 }, "light");
  await page.goto(url, { waitUntil: "domcontentloaded" });
  await code(page, act, ctx);
  await browse(page, act, ctx, false);
  await ai(page, act, ctx);
  // The refused saves' and the refused Add to main's 409s, and the reads of the note deleted elsewhere (404), are
  // expected: the page's own lines, and the browser's for those addresses only.
  const unexpected = errors.filter((e) => !/\/api\/code\/(file|add-to-main): 409:|\/api\/code\/file\?path=code%2Fnotes%2Fnote_[a-z0-9]+\.md: 404:|^Failed to load resource: .* (409 \(Conflict\) \S+\/api\/code\/(file|add-to-main)(\?\S*)?|404 \(Not Found\) \S+\/api\/code\/file\?path=code%2Fnotes%2Fnote_[a-z0-9]+\.md)$/.test(e));
  if (unexpected.length) fail(ctx, `console errors: ${unexpected.join(" | ")}`);
  await context.close();
  await browseKey(browser, ctx);
  await settings(browser, ctx);

  // A blinded plan: Browse withholds the planned outcome.
  const spec = {
    statement: "Blinded", unit: FX.unit, y: { key: "test_outcome", tf: "none" }, x: [{ key: "test_value", tf: "none", sign: "+" }],
    c: [], model: "ols", se: "hc1", fe: null, exposure: null, weights: "contig", k: 6, perms: 199, mperms: 199, seed: 1,
    places: null, composite: null,
  };
  await api("PUT", "/api/plan", { title: "Blinded workbench check", blind: true, tests: [{ statement: "Blinded", spec }], base_sha256: null });   // no plan (checked above)
  const b = await newContext(browser, { width: 1400, height: 900 }, "light");
  await b.page.goto(url, { waitUntil: "domcontentloaded" });
  await browse(b.page, b.act, ctx, true);
  if (b.errors.length) fail(ctx, `console errors: ${b.errors.join(" | ")}`);
  else ok("no console errors");
  await b.context.close();
}

async function phone(browser) {
  await phoneReader(browser, url, { width: 390, height: 844 }, "dark", ["code", "ai"], { ok, fail, outDir });
}

(async () => {
  const browser = await launch();
  try {
    await desktop(browser);
    await phone(browser);
  } catch (e) {
    fail("run", e.stack ?? String(e));
  } finally {
    await browser.close();
  }
  console.log(failures.length ? `\n${failures.length} failed:\n${failures.join("\n")}` : `\nall passed; screenshots in ${outDir}`);
  process.exit(failures.length ? 1 : 0);
})();
