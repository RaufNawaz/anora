# Troubleshooting: backups, a broken chain, merging, the data bundle, a file over the upload limit and reporting a problem

What to do when the analysis log (`analyses/log.jsonl`) will not verify, a merge is refused, or a co-author's data
will not go in. Nothing in Anora rewrites a line of the log that carries a hash: every case below either moves an
unfinished line aside or restores the log from git.

## Back up the project folder, `build/sources/` included

Git holds the recipes, the match verdicts, the log, the plan and the paper, not the data: `build/` is in the
project's `.gitignore`, and the datasets live in `build/sources/datasets/`. Back up the whole project folder with
your usual backup, `build/sources/` included. A co-author gets the data by a bundle (below), not by git.

## `anora log verify` says the chain is broken

`anora log verify` names the first line that does not verify and why. Which case it is:

| What it says | What happened | What to do |
|---|---|---|
| broken at the **last** line: "it does not end with its hash" or "it is not a JSON object" | Anora (or the machine) stopped while writing that line: a torn last line. It was never chained, so nothing in the chain is lost. | `anora log repair` |
| broken at a line: "its content does not match its hash (the line was edited)" | a line was changed by hand, an editor, or a tool | restore the log from the last commit (below) |
| broken at a line: "its prev is not the previous line's hash" | a line was removed, added or reordered, or the log was merged by hand or by git without the driver | restore the log from the last commit, then merge again with the driver |
| broken at line 1 or a line holding `<<<<<<<`, `=======` or `>>>>>>>` | git's conflict markers: a merge without the driver | `git merge --abort`, or restore the log from the last commit; install the driver and merge again |
| "this is not a v2 log" | a log from before 3 December 2026 | `anora log upgrade` |

### `anora log repair`: a torn last line

    anora log repair

moves only the torn last line to `analyses/log.torn-<date>.jsonl` (`-2`, `-3`, ... if that file exists) and cuts it
from the log; every line before it stays byte for byte, so every anchor you recorded still verifies. The test or
event that line was writing did not finish: run it again. `anora log repair` refuses, and moves nothing, when a line
before the last does not verify or when the last line is whole but does not verify (it was edited, not torn): restore
those from git. On an intact log it says so and does nothing.

### Restore the log from the last commit

    git checkout -- analyses/log.jsonl            the log as last committed
    git checkout <commit> -- analyses/log.jsonl   the log as at an earlier commit

Tests logged after that commit are lost from the log (their per-unit files in `analyses/units/` stay); run them
again. Then `anora log verify`.

### Line endings

New projects carry `.gitattributes` with `* text=auto eol=lf`, so git does not turn LF into CRLF on Windows. The
checker ignores a CR at the end of a line anyway, so a CRLF checkout still verifies.

## Merging two branches' logs

Two co-authors who each log tests on their own branch can merge: the merge keeps every line both wrote, unchanged,
and adds one merge line naming both branches' last lines (decision 6). Every hash either branch wrote still verifies.

**Set it up once per clone, when you choose to:**

    anora log merge-driver --install

adds `analyses/log.jsonl merge=anora-log` to the project's `.gitattributes` (new projects already have it; commit it)
and two `merge.anora-log` entries to this repository's own `.git/config` (never your global git config). Each co-author
runs it in their own clone. Without it, git merges the log as text and leaves conflict markers.

**What a merge prints:** "analysis log merged: N line(s) of theirs after M of ours, joined by a merge line; BH family
a and b before, c after". `anora review --git ORIG_HEAD` then lists what the pull brought: tests and verdicts by
person, hidden tests struck through, and every adjusted p the merge moved.

**When git says the log has a conflict**, the driver refused, with one of these sentences:

| Refusal | What to do |
|---|---|
| "the analysis log on ours (or theirs) does not verify" | that side's log was damaged: on that branch, `anora log verify`, then repair or restore it as above, commit, and merge again |
| "... rewrote or removed line N, which both sides held at the merge base" | a line both branches had was changed on one: restore that branch's log from a commit that held it, commit, merge again |
| "both sides sealed or amended the plan" | a log holds one sealed plan: agree the plan on one branch (merge the other's tests without its seal: redo them on top of the sealed plan) and merge again |

In each case `git merge --abort` puts both branches back as they were.

**The same test id on both branches** (the same initials on two machines: "rn-3" twice) is no conflict in the
log: the merge line records an alias, and the other branch's test is read as a fresh id ("rn-5"), its logged id kept
beside it; the driver prints "1 id alias(es) recorded". No line is renamed. But each test also wrote
`analyses/units/<id>.json`, so git stops the merge on that file ("CONFLICT (add/add): Merge conflict in
analyses/units/rn-3.json"). `anora review --git ORIG_HEAD` names the alias ("test #rn-5 (logged as rn-3)"). Keep
your own test's file under its id and save the other branch's under the alias:

    git checkout --ours analyses/units/rn-3.json
    git show MERGE_HEAD:analyses/units/rn-3.json > analyses/units/rn-5.json
    git add analyses/units/rn-3.json analyses/units/rn-5.json
    git commit --no-edit

A project with a code language does the same for `code/conjectures/rn-3.*` when git names it.

**format_version 2.** A merged log makes the project format 2, but git's merge commit cannot carry a change to
`anora.toml` made during the merge, so the driver says to run, once the merge is done,

    anora log merge-driver --install

which writes `format_version = 2` into `anora.toml` (keeping any change the other branch made to it); then commit
`anora.toml`. An Anora that reads only format 1 opens a merged project read-only and names the version it needs once
that commit is pulled; this Anora reads a project whose log holds a merge line as format 2 even before it.

## The data bundle

    anora bundle [OUT.zip]          on the machine that has the data
    anora bundle add BUNDLE.zip     on the co-author's, after pulling the recipes

`anora bundle add` checks every file against the SHA-256 that the co-author's own `sources.tsv` records, and writes
nothing unless every file passes. It refuses, naming each file:

| Refusal | Why, and what to do |
|---|---|
| "its SHA-256 is ..., not the ... sources.tsv records" | a byte changed on the way, or the file is another version: make the bundle again from the commit you both have |
| "sources.tsv does not record it" | the recipes that name it have not been pulled yet: `git pull`, then add again |
| "it is one of the project's boundary files", "a GADM file", "the polygons of dataset ..." | boundary files never travel in a bundle; each co-author fetches the boundaries (`anora frame build`), and GADM's licence forbids passing its files on |

Restricted data travel only under your own data agreement: `anora bundle` prints each file's licence as
`sources.tsv` records it.

## A file over the upload limit (200 MB)

The page adds a file by sending it to the server (`POST /api/datasets`), which takes a body of up to 200 MB
(`MAX_BODY_BYTES` in `src/anora/server/app.py`; `web/src/api.ts` repeats it as `MAX_UPLOAD_BYTES`, and
`tests/unit/test_server_data.py` checks that they agree). The page checks a file's size before it sends it, so a larger
file, chosen or dropped in Data, dropped on the map or chosen in Boundary years, is never sent; the page says its size,
the limit and the command that adds it from disk. A request sent anyway is refused with 413 and the same sentence
(naming `anora data add`), before the body is read, so a browser may show only that the connection failed.

    anora data add FILE --project FOLDER [--level N --key COL | ...]   anora data add --help lists every kind
    anora crosswalk add POLYGONS --project FOLDER --id COL              old boundaries, for Boundary years

The commands read the file where it is, so no limit applies; they copy it into `build/sources/` and read a table, or
old polygons, whole into memory. The limit is kept because the upload's preview (`describe_file` in
`src/anora/server/ingest_routes.py`) also reads the whole file into memory: without it a large upload would end in the
server running out of memory instead of a 413. The desktop app runs Anora without an `anora` command
(`desktop/scripts/build_sidecar.sh` removes the console scripts), so there the file has to be made smaller than 200 MB.

## Reporting a problem

When something goes wrong and you want help, make a problem report and attach it to an issue:

    anora report                    prints it; run it in the project folder, or give --project
    anora report --out report.txt   writes it to a file

or, in the app, Settings > About > "Save a problem report", which shows the whole text in a box first; Save downloads
it as `anora-problem-report.txt`, Copy puts it on the clipboard. Anora sends it nowhere: you read it and attach it
yourself. Where to send it and which reports come first: [SUPPORT.md](SUPPORT.md) (a draft).

It says which Anora, Python and system you run, the extras and key packages installed, the page's renderer and
settings (theme, basemap, hexagons; never the AI key or your CSS), the project's `format_version` and counts
(datasets, levels, units, log lines, tests, whether the chain verifies), whether Stata and R were found, the hosts in
the network ledger with a count of lines each, and the last lines of Anora's own log (`logs/anora.log` in the
settings folder). No name of the project is in it: the home folder is written as `~`, the project folder as
`<project>`, and every dataset, variable, unit name and id, file name, label and test id as a numbered placeholder
(`<dataset 1>`, `<variable 3>`; one placeholder stands for one name throughout). The names are read from the project
itself (`src/anora/report.py` lists where); if a source of names cannot be read, the report says so at its top, so
look for names before you send it. Anora's own log is one file for every project you open, so in its lines each
route's dataset key, test id, column or unit and each file and folder name under `<project>/` is a placeholder whether
or not this project holds it (`<other dataset 1>` when it does not); Anora's own words (times, module paths, line
numbers, a route's fixed parts) stay. A folder outside your home and the project (another drive, say) is written as
it is: read the paths too.
