# Teaching with Anora

A course is a folder of tasks. Each task is a test the students run in their own copy of the
course project. They hand in a replication package, and `anora course grade` grades it.

Everything below can be done in the app as well as with `anora` (section 5). The students' sheet
starts with one sentence, before any task: **your lecturer sees every test you run, hidden tests
included**. The log you grade is the whole log, so the students are told so before they start.

## 1. Make the course project

1. `anora new COURSE-PROJECT --country ISO3`, then add the datasets: `anora data add ...`.
2. Commit it to a git repository the students can clone. `build/` stays out of git.
3. Give the students the dataset files, if their licences allow it. Two ways:
   - The folder `build/sources/datasets/` as it is. The students copy it to the same place in their
     clone; `anora rebuild` checks each file's SHA-256 against `sources.tsv`.
   - The original files, which the students add again with the same `anora data add` command.

After cloning, the students run `anora rebuild`. It fetches the boundaries again (pinned by SHA-256)
and rebuilds the frame and every layer.

## 2. Write the tasks

1. Run each task's test yourself in the course project, in the app or with `anora`.
2. Make the course folder: `anora course new COURSE --title "Week 3"`.
3. Turn each test into a task:
   `anora course task COURSE --from-test g16-4 --prompt "..." --points 2 --project COURSE-PROJECT`.
   - The task records the unit, the outcome (and its transform), the coefficient graded and its
     value. It also records the sign the test stated.
   - `--tol` is the relative tolerance, measured against your answer (default 1e-6). A value within
     1e-12 absolute also counts, as it does when Anora compares a rerun with a log: a value near zero
     has no relative digits.
4. `COURSE/README.md` is rewritten with every task. It is the students' sheet.

### The students' project

`anora course pack COURSE STUDENTS --project COURSE-PROJECT` writes a copy of the course project
for the students into the new or empty folder STUDENTS: `course_sheet.toml` (the title and each
task's prompt and points, never the answers) and `README.md` (the sheet). It leaves out your
analysis log, plan, runs, paper, package and the course folder. Where the boundaries' licence does
not allow passing them on (GADM), it leaves out `build/` too; each student then copies the dataset
files in and runs `anora rebuild`. Give the students that folder, or commit it for them.

## 3. What the students do

1. Run each task as a conjecture, writing the statement and the expected sign before running it.
2. Hand in, under Paper in the app (or `anora course handin`). It builds the package and its zip
   under `build/handin/`, then checks the zip first, in a clean folder, with the package's own
   `verify_package.py`: every file against `MANIFEST.sha256`, the log's hash chain, and the Python
   scripts against the log. A zip that does not verify is not handed in, and the reason is shown
   (an edited log line names the line).
3. Hand in the zip.

Every test stays in their log, hidden ones included. That is not penalised.

## 4. Grade

```
anora course grade COURSE submissions/*.zip --project COURSE-PROJECT --out grades.csv
```

### What a package must pass

- **Its files match its `MANIFEST.sha256`.** A package without a manifest is not graded.
- **Its analysis log's hash chain is intact.**

A package that fails either check scores 0. The gradebook names the check that failed.

### When a task is met

A visible test in the log at the task's unit, with its outcome and term, meets a task when:

- its coefficient is within `tol` of yours;
- **its specification, fitted again by Anora on the course project, gives that coefficient.**

So a log's numbers are never taken on trust: a hand-made log still has to name a specification that
reproduces on the course data.

A task that names a sign also needs the **first** test of that term, hidden ones included, to have
stated it. A sign added only after seeing a result does not count.

### What grading never does

**No code from a submission is run.** The package's Stata, R and Python scripts are not executed.
`anora verify` runs them; use it on one package at a time, when you choose to.

### Copied logs

Two students' logs start from different headers, so no test line can appear in both. A test line
that does appear in both means one log was copied from the other. The gradebook's last column, and
a line printed by the command, name the submissions that share one.

### Bad submissions

A submission that cannot be opened (not a zip, not a package, an unreadable log) gets a row with 0
points and the reason. The other submissions are still graded.

## 5. In the app

The rail keeps its sections, the six with AI and Settings at its foot (docs/SPEC_NAVIGATION.md, section 9).

- **In your project** (any project that is not a student's), Paper has a **Course** tab. It makes
  the course folder (`course/` in the project), a task from any test of the log that ran, shows the
  students' sheet, writes the students' project (as `anora course pack`), and grades a folder of
  zips: a table with each student (the zip's name), verified or not and why, the points, and each
  task's result against your answer, refitted on the project's data. Grades (.csv) downloads the
  gradebook `anora course grade --out` writes.
- **In a student's project** (it holds `course_sheet.toml`), Test has a **Tasks** tab (the sheet,
  the sentence first) and Paper has **Hand in**. The Log says the same sentence beside Hide.

## 6. The forking-paths lab

A lab on the sample about how many tries it takes to find a p below 0.05 where there is nothing to find.

1. `anora course lab LAB` writes the lab's course project into the new or empty folder LAB: the sample
   (`anora demo`), and its planted null `civic_index`, a civic participation index per district that the
   sample's generator draws from a stream of its own, apart from every other column (made up for the
   sample, as `made_up/README.md` says, which does not say it is a null: the students get that file),
   imported at districts. Beside it, in the same file, are 20 candidate regressors with ordinary names
   (market days a month, households with a radio, mean farm size, ...). They are made up too, and each
   is drawn from a stream of its own, independent of `civic_index` and of the other 19 by construction:
   the code never reads the outcome to draw them, and no seed was picked to make one of them hit. The
   students' README and codebook call them district characteristics, made up for the sample, and say
   nothing more. Every line is by "sample". The course
   folder is `LAB/course`; its sheet asks the students to find a variable whose association with
   `civic_index` has a p below 0.05, trying as many specifications as they like. It has no task to grade.

   What to expect: with 20 independent columns and no association, about 1 in 20 simple regressions
   gives a p below 0.05, and none at all happens about a third of the time (0.95^20 is 0.36). With the
   sample's seed, `civic_index` on each candidate alone at districts (robust standard errors, the lab's
   default) gives one robust p below 0.05: `festival_days`, 0.038 (the next is `electricity_pct`,
   0.070). No headline p is below 0.05: the headline p, the largest of the robust p, each Conley
   cutoff's p and the spatial placebo's, is the one the debrief's tries count, and its smallest is
   `festival_days`'s 0.080 (`tests/unit/test_course_lab.py` prints both sets of 20 p-values and checks
   only that the headline p look uniform). So the class's specification curve, which reads the robust p, shows
   `festival_days` alone below 0.05, and the debrief's tries do not count it. The first hits by the
   headline p come from the forks: controls, transforms, provinces, fixed effects, and the sample's
   other columns.
2. `anora course pack LAB/course STUDENTS --project LAB` makes the students' project (section 2), and
   the students hand in as usual (section 3). Their sheet says first that you see every try.
3. The debrief: Paper, Course, "The lab's debrief" in the app, or
   `anora course debrief LAB/course SUBMISSIONS --project LAB`. From each zip whose log's hash chain
   verifies, it shows:
   - the tries at `civic_index`, hidden ones included, before the first p below 0.05 (the headline p of
     an explanatory variable, as the log records it);
   - what Benjamini-Hochberg made of that test: its adjusted p over every hypothesis in that student's
     log, as the student's own log view shows it (read from the log, not computed another way);
   - the class's specification curve: every distinct specification the class tried at `civic_index`,
     fitted on the lab's project by the specification curve's own code (its first explanatory variable's
     standardised coefficient), with which variable, unit, transform, fixed effects and controls each
     one used.

A zip whose chain does not verify is listed as not read, with the reason.

## Limits

- The hash chain is not anchored. A student could rebuild a whole log by hand with a valid chain.
  They would still need specifications that reproduce your answers on the course data, which
  amounts to doing the task.
- The sign rule trusts the order of the log, which an unanchored chain cannot prove. To make it
  provable, ask the students to send you their log's last hash (shown in the Log view) when they
  start. `anora log verify --anchor HASH` then checks the log against it.
