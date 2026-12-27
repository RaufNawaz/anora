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

## Stata or R is not found

The result says where Anora looked. Set `ANORA_STATA` or `ANORA_RSCRIPT` to the program's full path, then start Anora
again ([Install](install.md#stata-and-r-optional)). If R lacks sandwich or lmtest, Anora names them and runs nothing
until they are installed.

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

If something went wrong in a terminal, copy the whole window's text, from the command you typed to the end, and send
it with the version (`uv tool list` shows it).
