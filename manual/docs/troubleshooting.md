# Troubleshooting

## Port 8750 is in use

`anora open` and `anora start` take port 8750, or the next free one up to 8799 when it is taken, and say so in the
line they print ("port 8750 is in use"): open the address that line gives. `--port 8760` asks for another port. When
every port to 8799 is taken, stop another Anora or pass `--port`.

## "This one-time link was used", or a change "can only read"

The address `anora open` and `anora start` print is a one-time link: it works once, in one browser, within two minutes
([Start here](index.md#the-commands-in-short)). Opened again, in another browser, or later, it says it was used. A page
in a browser that did not open the link (or opened one of an earlier run of Anora) shows the project but refuses every
change with "this page can only read". Press Enter in the terminal where Anora runs: it prints a new link; open it in
the browser you want to work in. Or stop Anora with Ctrl+C and start it again.

## The page says the map is not built

A copy of Anora installed from a release carries its map. If the page says "The map is not built yet", this copy came
without it: install it again from the release's files ([Install](install.md)). The same holds for this manual: a copy
without it answers `/manual/` with a page saying so.

## The map says it is drawn in software

The browser is drawing the map without the graphics card (SwiftShader, llvmpipe or Microsoft Basic Render), where each
frame at the hexagons takes seconds. Anora then starts with the hexagons off and draws the units as outlines, and one
line over the map says so. Browse, in Data, lists the units' values as text.

To get the graphics card back, turn on the browser's graphics acceleration (in Chrome and Edge: Settings, System, "Use
graphics acceleration when available") and restart it; its `chrome://gpu` (or `edge://gpu`) page shows what it uses
and why. To have the hexagons anyway, slow as they are, choose "Turn hexagons on" in that line, or Settings, Basemap,
Hexagons: Always on.

## A job stopped: too many requests, the network, or Anora stopped

A download host (or the AI's provider) may answer "too many requests" (HTTP 429), the network may drop, or Anora may
stop while a job runs: Ctrl+C, the window closed, the computer switched off. None of these means anything is wrong
with the job, and Anora keeps what it had finished.

- When the host says how long to wait (its `Retry-After`), or the network dropped, the job's line counts down
  ("trying again in 12 s (try 1 of 3)") and tries again by itself, at most three times; Stop ends the wait. A network
  that dropped is tried again after 30 seconds. A host that does not say how long, or asks for more than ten minutes,
  is not waited for.
- Then, or after Stop, the line shows **Resume** and **Discard**. Resume goes on from what was finished: files already
  fetched are not fetched again, and a file broken off goes on from where it stopped when the host allows it, checked
  against its SHA-256 at the end. Discard forgets the job.
- After Anora starts again, a job left unfinished is listed with Resume and Discard: under Unfinished on the start
  screen (reading a study's boundaries, building a frame), and at the head of Test in a project (a test, or a run in
  Stata, R or Python). A test or a run cannot be split: Resume runs it again from its beginning, on the data as it is
  then, and it is logged once, never twice.
- A refusal (any other error from the host), a file whose hash is not the one recorded, or a failed check is not
  resumed: the job fails and says why.

What Anora keeps for Resume sits in `jobs/` in its settings folder (the start screen's jobs) and in the project's
`build/jobs/` (its tests and runs), one folder a job. Anora never removes one by itself; Discard removes that folder
and nothing else. Deleting such a folder by hand is the same as Discard.

## Stata or R is not found

The result says where Anora looked. Set `ANORA_STATA` or `ANORA_RSCRIPT` to the program's full path, then start Anora
again ([Install](install.md#stata-and-r-optional)). If R lacks sandwich or lmtest, Anora names them and runs nothing
until they are installed.

## Check for updates gives no answer

| What it says | What to do |
|---|---|
| "Anora could not reach api.github.com: no network, or a proxy blocks it" | connect to the internet, or see [behind a proxy](first-study.md#behind-a-proxy); nothing else in Anora needs it |
| "api.github.com refused the check (HTTP 403)" or "(HTTP 429)" | GitHub limits how often one address may ask; try again later |
| "api.github.com has no published release to show (HTTP 404)" | no release is published where this Anora looks yet; the release page you installed from is the place to look |
| "did not answer within 10 seconds" | try again later |
| "update checks are turned off on this computer (ANORA_UPDATE_FEED=off)" | someone set `ANORA_UPDATE_FEED` to `off` for this computer; unset it and start Anora again to check |

Each attempt is a line in the [network ledger](network.md#updates), with what came back.

## A setting or your CSS hides something

Open the page's address with `?safe` after the path: there neither your settings nor your CSS apply, and Settings
still works, so you can change them back ([Settings](sections.md#settings-at-the-foot)).

## The analysis log does not verify

`anora log verify` names the first line that does not verify and why.

| What it says | What happened | What to do |
|---|---|---|
| broken at the **last** line: "it does not end with its hash" or "it is not a JSON object" | Anora, or the computer, stopped while writing that line. It was never chained, so nothing in the chain is lost. | `anora log repair` |
| "its content does not match its hash (the line was edited)" | a line was changed by hand, an editor, or a tool | restore the log from the last commit |
| "its prev is not the previous line's hash" | a line was removed, added or reordered, or the log was merged by hand or by git without Anora's merge driver | restore the log from the last commit, then merge again with the driver |
| a line holding `<<<<<<<`, `=======` or `>>>>>>>` | git's conflict markers: a merge without the driver | `git merge --abort`, or restore the log; install the driver (`anora log merge-driver --install`) and merge again |
| "this is not a v2 log" | a log from before 3 December 2026 | `anora log upgrade` |

`anora log repair` moves only the torn last line to `analyses/log.torn-<date>.jsonl` and cuts it from the log; every
line before it stays as it was. The test that line was writing did not finish: run it again. It refuses, and moves
nothing, when the damage is anywhere else.

To restore the log from git:

```
git checkout -- analyses/log.jsonl            the log as last committed
git checkout <commit> -- analyses/log.jsonl   the log as at an earlier commit
```

Tests logged after that commit are lost from the log (their per-unit files in `analyses/units/` stay); run them again.
Then `anora log verify`.

## A co-author's bundle is refused

`anora bundle add` names each file it refused and why:

| Refusal | What to do |
|---|---|
| "its SHA-256 is ..., not the ... sources.tsv records" | a byte changed on the way, or the file is another version: make the bundle again from the commit you both have |
| "sources.tsv does not record it" | the recipes that name it have not been pulled yet: `git pull`, then add again |
| "it is one of the project's boundary files", "a GADM file", "the polygons of dataset ..." | boundary files never travel in a bundle; each co-author fetches the boundaries (`anora frame build`) |

## A file is over the 200 MB limit

Data and Boundary years take a file of up to 200 MB. A larger file is not sent: the page says its size and the limit,
and names the command that adds it from where it is on disk:

```
anora data add <the file> --project <the project folder>        a table also needs --level and --key
anora crosswalk add <the old boundaries> --project <the project folder> --id <the id column>
```

`anora data add --help` lists every option (points, rasters, values on other polygons, a table keyed by old units). The
command has no size limit: it copies the file into the project (`build/sources/datasets/`) and reads a table, or old
boundaries, whole into memory. The limit stays in the page because the page's preview also reads the whole file into
memory.

The desktop app has no `anora` command. There, make the file smaller than 200 MB: only the rows and columns the study
needs, or a raster cropped to the study area.

## Reporting a problem

Make a problem report and attach it to your message:

- in the app: Settings, About, **Save a problem report**. The whole text is shown in a box first; **Save** downloads it
  as `anora-problem-report.txt`, **Copy** puts it on the clipboard;
- from a terminal: `anora report` prints it (run it in the project folder, or give `--project`), and
  `anora report --out report.txt` writes it to a file.

Anora sends it nowhere: you read it and attach it yourself. It says which Anora, Python and system you run, the page's
renderer and settings (never the AI key or your CSS), the project's counts, whether Stata and R were found, the hosts
in the [network ledger](network.md) and the last lines of Anora's own log (`logs/anora.log` in the settings folder). No
name from the project is in it: the home folder is written as `~`, the project folder as `<project>`, and every
dataset, variable, unit, file and label name as a numbered placeholder (`<dataset 1>`). A folder outside your home and
the project is written as it is, so read the paths before you send it.

Where to send it, what to add and which reports come first is in the support statement, `docs/SUPPORT.md` in Anora's
repository (a draft until its terms are set).

If something went wrong in a terminal, copy the whole window's text, from the command you typed to the end, and send
it with the version (`uv tool list` shows it).
