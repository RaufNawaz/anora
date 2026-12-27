// Browser check of the lecturer's course (PLAN_1_0 0.4 COURSE-RAIL and FORKING-LAB; docs/SPEC_NAVIGATION.md section 9;
// web/src/Course.tsx) against a running Anora server serving a THROWAWAY copy of the forking-paths lab's project
// (`anora course lab`), with a folder of zips tools/ci/course_zips.py handed in from students' projects packed from it
// (tools/ci/browser_checks.sh makes both). The project's folder is the third argument: the check moves its course/
// aside and back, and writes the students' project beside it (<project>-students). Not part of the build.
//
//   NODE_PATH=tools/goldens/node_modules node web/scripts/verify_course_lecturer.cjs <server url> <screenshot folder> <project folder> <zips folder>
//
// At 1400x900, light: Paper has Course and no Hand in, Test has no Tasks; with course/ moved aside, Course offers
// "Make a course", makes one, adds a task from sample-1 (its answer in the table), shows the students' sheet (the
// sentence that the lecturer sees every try first), writes the students' project (the log and the course folder left
// out) and grades the folder of zips (ann's task met, ben's missing, cat's not verified with the hash chain in "Why
// not", and the CSV offered); with the lab's course/ back, Course is the lab's and its debrief reads the zips (ann 2
// tries, ben 1, cat not read: the hash chain) and draws the class's specification curve. No console error.
const launch = require("./launch.cjs");
const fs = require("fs");
const path = require("path");

const [url, outDir, folder, zips] = process.argv.slice(2);
if (!url || !outDir || !folder || !zips) {
  console.error("usage: node verify_course_lecturer.cjs <server url> <screenshot folder> <project folder> <zips folder>");
  process.exit(2);
}
fs.mkdirSync(outDir, { recursive: true });
const SEES = "Your lecturer sees every test you run, hidden tests included";
const BASEMAP_HOST = "tiles.openfreemap.org";
const failures = [];
const fail = (msg) => { failures.push(msg); console.log(`  FAIL ${msg}`); };
const ok = (msg) => console.log(`  ok   ${msg}`);
const check = (cond, yes, no) => (cond ? ok(yes) : fail(no));

async function openSection(page, id) {
  await page.waitForSelector(`.rail-item[data-section=${id}]`, { timeout: 60000 });
  if (!(await page.locator(`#section-panel[data-section=${id}]:not([hidden])`).count())) await page.locator(`.rail-item[data-section=${id}]`).click();
}
const tabs = async (page) => (await page.locator("[data-host=cj] .cj-view").allInnerTexts()).map((t) => t.trim());
async function openCourse(page) {
  await openSection(page, "paper");
  const tab = page.locator("[data-host=cj] .cj-view", { hasText: /^Course/ });
  await tab.waitFor({ timeout: 30000 });
  await tab.click();
  await page.locator("[data-host=cj] .course-view").first().waitFor({ timeout: 30000 });
}
/** The table's rows as {column header: cell text}, keyed by the row's first cell. */
async function rowsOf(table) {
  const heads = (await table.locator("thead th").allInnerTexts()).map((t) => t.trim());
  const out = {};
  for (const tr of await table.locator("tbody tr").all()) {
    const cells = (await tr.locator("th, td").allInnerTexts()).map((t) => t.trim());
    out[cells[0]] = Object.fromEntries(cells.map((c, i) => [heads[i] ?? i, c]));
  }
  return out;
}

(async () => {
  const browser = await launch();
  const course = path.join(folder, "course");
  const aside = path.join(folder, "course.lab");
  try {
    const context = await browser.newContext({ viewport: { width: 1400, height: 900 }, colorScheme: "light" });
    const page = await context.newPage();
    const errors = [];
    page.on("console", (m) => {
      if (m.type() === "error" && !m.text().includes(BASEMAP_HOST) && !(m.location()?.url ?? "").includes(BASEMAP_HOST)) errors.push(m.text());
    });
    page.on("pageerror", (e) => errors.push(`pageerror: ${e.message}`));

    // The lab's course aside: the project has no course yet.
    fs.renameSync(course, aside);
    await page.goto(url, { waitUntil: "domcontentloaded" });

    // The rail: Course under Paper, no Hand in; no Tasks under Test.
    await openSection(page, "paper");
    await page.locator("[data-host=cj] .cj-view", { hasText: /^Course/ }).waitFor({ timeout: 30000 });
    const p = await tabs(page);
    check(p.includes("Course") && !p.includes("Hand in"), `Paper's tabs: ${p.join(", ")}`, `Paper's tabs: ${p.join(", ")}`);
    await openSection(page, "test");
    await page.locator("[data-host=cj] .cj-view", { hasText: /^Log/ }).waitFor({ timeout: 30000 });
    const t = await tabs(page);
    check(!t.includes("Tasks"), `Test's tabs: ${t.join(", ")}`, `Test's tabs show a student's Tasks: ${t.join(", ")}`);

    // Make a course.
    await openCourse(page);
    const make = page.locator("[data-host=cj] section[aria-labelledby=course-new-title]");
    check(await make.count() === 1, "Course offers Make a course", "no Make a course form");
    await make.getByLabel("Title").fill("Week 3");
    await make.locator("button[type=submit]").click();
    await page.locator("#course-tasks-h", { hasText: "Week 3: tasks" }).waitFor({ timeout: 30000 });
    ok("the course Week 3 is made");

    // A task from sample-1.
    const add = page.locator("[data-host=cj] form.course-add");
    await add.locator("select").selectOption("sample-1");
    await add.getByLabel("What the students are asked").fill("Regress welfare on clinics per 10,000 people at the district level; state the sign first.");
    await add.getByLabel("Points").fill("2");
    await add.locator("button[type=submit]").click();
    const key = page.locator("[data-host=cj] table.course-key");
    await key.waitFor({ timeout: 30000 });
    const k = (await rowsOf(key)).t1;
    check(k && k["From test"] === "#sample-1" && k.Outcome === "welfare" && k["Graded term"] === "clinics_per_10k" && k.Points === "2",
      `task t1 from #sample-1: ${JSON.stringify(k)}`, `the task's row: ${JSON.stringify(k)}`);
    const sheet = (await page.locator("[data-host=cj] .course-sheet").innerText()).trim();
    check(sheet.includes(SEES) && sheet.indexOf(SEES) < sheet.indexOf("Task t1"), "the sheet says first that the lecturer sees every try",
      `the sheet: ${sheet.slice(0, 300)}`);
    await page.screenshot({ path: path.join(outDir, "course-lecturer-task.png") });

    // The students' project.
    const students = `${folder}-students`;
    fs.rmSync(students, { recursive: true, force: true });
    const pack = page.locator("[data-host=cj] section[aria-labelledby=course-pack-h]");
    await pack.getByLabel("A new or empty folder").fill(students);
    await pack.locator("button[type=submit]").click();
    await pack.locator("[role=status], .failure").first().waitFor({ timeout: 120000 });
    const said = await pack.innerText();
    check(/Written:/.test(said) && said.includes("analyses/") && said.includes("course/"), `packed: ${said.split("Written:")[1]?.slice(0, 200)}`,
      `the pack: ${said.slice(-400)}`);
    check(fs.existsSync(path.join(students, "course_sheet.toml")) && !fs.existsSync(path.join(students, "analyses", "log.jsonl"))
      && !fs.existsSync(path.join(students, "course")), "the students' project holds the sheet, no log and no course folder",
      "the students' project on disk is not as written");

    // Grade the folder of zips.
    const grade = page.locator("[data-host=cj] section[aria-labelledby=course-grade-h]");
    await grade.getByLabel("The folder of zips").fill(zips);
    await grade.locator(".course-grade-go").click();
    await grade.locator("table.course-grades, .failure").first().waitFor({ timeout: 180000 });
    const g = await grade.locator("table.course-grades").count() ? await rowsOf(grade.locator("table.course-grades")) : {};
    check(Object.keys(g).length === 3, `graded: ${Object.keys(g).join(", ")}`, `the grades: ${(await grade.innerText()).slice(-400)}`);
    check(g.ann?.Verified === "yes" && /^met/.test(g.ann?.["Task t1"] ?? "") && g.ann?.Points === "2 of 2", `ann: ${g.ann?.["Task t1"]}`,
      `ann's row: ${JSON.stringify(g.ann)}`);
    check(g.ben?.Verified === "yes" && /^missing/.test(g.ben?.["Task t1"] ?? ""), `ben: ${g.ben?.["Task t1"]}`, `ben's row: ${JSON.stringify(g.ben)}`);
    check(g.cat?.Verified === "no" && /hash chain/.test(g.cat?.["Why not"] ?? ""), `cat, why not: ${g.cat?.["Why not"]?.slice(0, 120)}`,
      `cat's row: ${JSON.stringify(g.cat)}`);
    check(await grade.locator("a[download='grades.csv']").count() === 1, "the grades are offered as CSV", "no CSV link");
    await page.screenshot({ path: path.join(outDir, "course-lecturer-grade.png") });

    // The lab's course back: its debrief.
    fs.rmSync(course, { recursive: true, force: true });
    fs.renameSync(aside, course);
    await page.reload({ waitUntil: "domcontentloaded" });
    await openCourse(page);
    await page.locator("#course-tasks-h", { hasText: "The forking-paths lab: tasks" }).waitFor({ timeout: 30000 });
    const deb = page.locator("[data-host=cj] section.course-debrief");
    check(await deb.count() === 1, "the lab's course shows its debrief", "no debrief in the lab's course");
    await deb.getByLabel("The folder of zips").fill(zips);
    await deb.locator(".course-debrief-go").click();
    await deb.locator("table.course-lab, .failure").first().waitFor({ timeout: 180000 });
    const d = await deb.locator("table.course-lab").count() ? await rowsOf(deb.locator("table.course-lab")) : {};
    check(d.ann?.Tries === "2" && d.ben?.Tries === "1", `tries at civic_index: ann ${d.ann?.Tries}, ben ${d.ben?.Tries}`,
      `the debrief: ${JSON.stringify(d)}`);
    check(/not read/.test(d.cat?.Tries ?? "") && /hash chain/.test(d.cat?.Tries ?? ""), `cat: ${d.cat?.Tries?.slice(0, 120)}`,
      `cat's row: ${JSON.stringify(d.cat)}`);
    const curve = deb.locator(".course-class-curve");
    await curve.waitFor({ timeout: 60000 }).catch(() => {});
    check(await curve.count() === 1 && await curve.locator("svg").count() > 0, "the class's specification curve is drawn",
      `no class curve: ${(await deb.innerText()).slice(-300)}`);
    await curve.scrollIntoViewIfNeeded().catch(() => {});
    await page.screenshot({ path: path.join(outDir, "course-lecturer-debrief.png") });

    check(errors.length === 0, "no console errors", `console errors: ${errors.join(" | ")}`);
    await context.close();
  } catch (e) {
    fail(e.stack ?? String(e));
  } finally {
    if (fs.existsSync(aside)) {                     // put the lab's course back, whatever failed
      fs.rmSync(course, { recursive: true, force: true });
      fs.renameSync(aside, course);
    }
    await browser.close();
  }
  console.log(failures.length ? `\n${failures.length} failed:\n${failures.join("\n")}` : `\nall passed; screenshots in ${outDir}`);
  process.exit(failures.length ? 1 : 0);
})();
