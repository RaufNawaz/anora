# Backups

A project is a folder of files on your computer. Anora keeps no copy of it anywhere else, so back it up as you back up
your other work.

## Back up the whole project folder, `build/sources/` included

A project folder holds:

| Part | What it is | Kept by git, if the folder is a git repository |
|---|---|---|
| `anora.toml`, `sources.tsv`, `recipes/`, `matches/` | the project's settings, where every file came from, how each dataset is read, your match decisions | yes |
| `analyses/` | the analysis log (`analyses/log.jsonl`), the plan, each test's per-unit results | yes |
| `checks/`, `paper/`, `code/` | the frame checks' results, paper outputs and labels, your code | yes |
| `build/` | the boundaries, the built frame, your datasets in `build/sources/datasets/`, and the column the map shows (`build/view.json`) | **no**: it is in the project's `.gitignore` |

Anora does not make a project a git repository; you may. Git then holds the recipes, the match decisions, the log, the plan and the paper, not the data. Back up the whole folder
with your usual backup, `build/sources/` included. Data, in its Datasets tab, says whether the folder is under version
control and repeats this.

What is not in a project, and not in its backup: Anora's settings folder (your initials, the page's settings such as
theme, text size and your CSS, the network ledger and Anora's own log; see [Uninstall](uninstall.md)), and the AI's
key, which is in your system's keychain where it has one. Settings, Reset and files, **Export** makes one file of the page's settings and your CSS, to
keep or to import on another computer.

## A co-author's copy

Git carries a project's recipes and log to a co-author, not its data. The data go in a bundle, a zip you carry by your
own means:

```
anora bundle [OUT.zip]          on the computer that has the data
anora bundle add BUNDLE.zip     on the co-author's, after pulling the recipes
```

`anora bundle add` checks every file against the SHA-256 the co-author's own `sources.tsv` records, and writes nothing
unless every file passes. Boundary files never travel in a bundle: each co-author fetches the boundaries
(`anora frame build`). See [Licences and GADM](licences.md).

## The analysis log

Every test is a line in `analyses/log.jsonl`, chained by hashes so that a change to any line shows. `anora log verify`
checks the chain. Nothing in Anora rewrites a line that carries a hash. If the chain breaks, restore the log from git
or move a torn last line aside: [Troubleshooting](troubleshooting.md#the-analysis-log-does-not-verify) says which.
