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
   - `--tol` is the relative tolerance (default 1e-6).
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

The rail keeps its seven sections (docs/SPEC_NAVIGATION.md, section 9).

- **In your project** (any project that is not a student's), Paper has a **Course** tab. It makes
  the course folder (`course/` in the project), a task from any test of the log that ran, shows the
  students' sheet, writes the students' project (as `anora course pack`), and grades a folder of
  zips: a table with each student (the zip's name), verified or not and why, the points, and each
  task's result against your answer, refitted on the project's data. Grades (.csv) downloads the
  gradebook `anora course grade --out` writes.
- **In a student's project** (it holds `course_sheet.toml`), Test has a **Tasks** tab (the sheet,
  the sentence first) and Paper has **Hand in**. The Log says the same sentence beside Hide.

## Limits

- The hash chain is not anchored. A student could rebuild a whole log by hand with a valid chain.
  They would still need specifications that reproduce your answers on the course data, which
  amounts to doing the task.
- The sign rule trusts the order of the log, which an unanchored chain cannot prove. To make it
  provable, ask the students to send you their log's last hash (shown in the Log view) when they
  start. `anora log verify --anchor HASH` then checks the log against it.
