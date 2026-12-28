# Support (DRAFT: the terms are Rauf's to set)

<!-- support-status: DRAFT -->
<!-- The line above is what tests/unit/test_support_docs.py reads. While it says DRAFT, the test expects the heading to
say DRAFT and each term in "Terms" to keep its bold placeholder; when Rauf has set the terms, he replaces every bold
placeholder (the four terms and the one in the next paragraph), takes DRAFT out of the heading and changes the line to
FINAL, and the test then expects no placeholder outside this comment. -->

This is a draft of Anora's support statement, which docs/PLAN_1_0.md lists for 1.0 (P6, "the support statement and
public tracker"). What Anora is and how it installs is read from this repository, with where from. The terms (how fast
a report is answered, where reports go, how long a version is supported) are not set: each is marked **TO BE SET BY
RAUF**, and nothing here promises more than the repository already says. The public tracker waits on decision 9: the
repository is private now and opens on GitHub later (Rauf, 27 December 2026; [PLAN_1_0.md](PLAN_1_0.md), decision 9).
Until then the alpha is for Rauf and one collaborator ([docs/INSTALL.md](INSTALL.md)), and where a report goes is one
of the terms below.

## What is supported

Anora is pre-alpha and not released ([README.md](../README.md), "Status"). It installs through two doors:

| Door | What it is | Where it is described |
|---|---|---|
| A: the Python package | the release's wheel, installed with `uv tool install --python 3.12 "anora[geo,server] @ ./anora-<version>-py3-none-any.whl" --constraints anora-<version>-constraints.txt`, which pins every package to the versions the release was tested with | the manual's [Install](../manual/docs/install.md) page; [docs/INSTALL.md](INSTALL.md) |
| B: the desktop app | a Tauri 2 window around python-build-standalone 3.12 with Anora's locked packages: a `.dmg` for macOS (Apple silicon and Intel), a per-user NSIS `.exe` for Windows, a `.deb` and an AppImage for Linux; all unsigned until signing is decided (decision 8, 27 December 2026) | [desktop/README.md](../desktop/README.md); the manual's [Uninstall](../manual/docs/uninstall.md) page |

### Systems and Python

What the repository declares, tests on or builds on, and nothing more. A system or version not in this table may work;
it is not tested here.

| | What the repository says | Where |
|---|---|---|
| Python | 3.12 or newer is required (`requires-python = ">=3.12"`); every test run installs 3.12 (`uv sync --python 3.12`), and the manual installs 3.12; the desktop app carries CPython 3.12.16. pyproject.toml declares no trove classifiers. | [pyproject.toml](../pyproject.toml); [ci.yml](../.github/workflows/ci.yml), [nightly.yml](../.github/workflows/nightly.yml); [desktop/scripts/fetch_python.sh](../desktop/scripts/fetch_python.sh) |
| Systems for door A | the alpha (0.1) is for macOS or Windows, with no administrator rights needed | the manual's [Install](../manual/docs/install.md) page; [docs/SETUP.md](SETUP.md) |
| Tests on every pull request and push to main | Ubuntu 24.04 (`ubuntu-24.04`): lint, the manual, the fast tests, the web build and the browser checks on Chromium | [ci.yml](../.github/workflows/ci.yml) |
| The nightly | Ubuntu 24.04 (the whole suite but Stata, R and network; the browser checks on Chromium, then WebKit); macOS 15 (`macos-15`) and Windows Server 2025 (`windows-2025`), the whole suite with R 4.5.2. The README's status line (28 December 2026) says the nightly and WebKit have never run. | [nightly.yml](../.github/workflows/nightly.yml); [README.md](../README.md) |
| Door B's builds | Linux on `ubuntu-22.04`, Windows on `windows-latest`, macOS Apple silicon on `macos-14`, macOS Intel on `macos-15-intel`; on a `v*` tag and by hand | [desktop.yml](../.github/workflows/desktop.yml) |
| Stata and R (optional) | Anora looks for Stata 16 to 19 and for `Rscript`; R's code needs sandwich and lmtest | the manual's [Install](../manual/docs/install.md#stata-and-r-optional) page |

docs/PLAN_1_0.md ("Not done here, not measured") says that nothing in that plan was run on macOS or Windows. Door B's
check is a clean-machine script on fresh macOS and Windows (docs/PLAN_1_0.md, 0.5, the door B row); no result of it is
recorded in the repository.

## How to report a problem

Make a problem report and attach it to your message. Anora makes it on your computer and sends it nowhere: you read
it, then attach it yourself (`src/anora/report.py`; the manual's [Troubleshooting](../manual/docs/troubleshooting.md#reporting-a-problem)
page).

- In the app: Settings, About, **Save a problem report**. The whole text is shown in a box first; **Save** downloads it
  as `anora-problem-report.txt`, **Copy** puts it on the clipboard.
- From a terminal: `anora report` prints it (run it in the project folder, or give `--project`); `anora report --out
  report.txt` writes it to a file.

What it holds: which Anora (the version, and the commit and lock it was built from), Python and system; the extras and
key packages installed; the page's renderer and its settings (theme, basemap, hexagons, panels, safe mode), and never
the AI key or your CSS; the project's `format_version` and counts (datasets, levels, units, log lines, tests, whether
the analysis log's chain verifies); whether Stata and R were found; the hosts in the network ledger with a count of
lines by kind, never an action's words or a time; and the last 60 lines of Anora's own log.

What it leaves out: every name from the project. The home folder is written as `~`, its last part (your user name) as
`<user>`, the project folder as `<project>`, and each dataset, variable, unit, test, file and label name as a numbered
placeholder (`<dataset 1>`, `<variable 3>`): one placeholder, one name. If a source of names cannot be read, the report
says so at its top. A folder outside your home and the project (another drive, say) is written as it is, so read the
paths before you send it. No dataset is in it.

What to include with it:

1. The version: Settings, About ("This is Anora ...") or `anora --version`.
2. The door: the Python package (door A), the desktop app (door B), or a source checkout.
3. The system and its version (the report's `system` line says it).
4. What you did, what you expected, and what happened, in that order.
5. If something went wrong in a terminal, the whole window's text, from the command you typed to the end.

Send no dataset, no project folder and no boundary file. GADM's boundaries may not be redistributed (PLAN.md decision
8; [CONTRIBUTING.md](../CONTRIBUTING.md)), and data under your own agreement travel only as that agreement allows.

## Which reports come first

The 1.0 gate counts three kinds of bug: one that gives a **wrong number**, one that **loses data**, and one that
**blocks install** ([PLAN_1_0.md](PLAN_1_0.md), the 1.0 row: "no open bug that gives a wrong number, loses data or
blocks install"). This draft triages those three before any other report, and a wrong number first, as the vision
answers wrong-number reports sooner than others (docs/VISION_1_0.md, "Docs and support").

A wrong number is a number Anora shows that differs from what it should be: from the test's own generated Stata, R or
Python code beyond what `anora run` accepts (a relative difference of 1e-6 or an absolute one of 1e-12, whichever
passes: `runlocal.compare`), or from the reference command a check is compared with ([docs/CHECKS.md](CHECKS.md))
beyond its tolerance ([tests/parity/TOLERANCES.json](../tests/parity/TOLERANCES.json); [PARITY.md](../PARITY.md)). To
report one:

1. The test: its id in the analysis log (the log line's `id`), its kind and its standard errors.
2. The reference: the command you compared with, in Stata, R or Python, and its output; or the output of `anora run
   <id> --lang stata|r|python`, which runs the test's generated code on this computer and prints each term's relative
   difference.
3. The numbers that differ, as Anora shows them and as the reference gives them.
4. The problem report.

If the variable names are private, replace them in what you send. A wrong number reproduced on the made-up sample
(`anora demo`) or on made-up data needs none of your data.

A report of lost data says what was lost (a dataset, a log line, a file), what you did just before, and what `anora
log verify` says. A report of an install that fails says the door, the command or installer, and its whole output.

## The terms

| Term | Status |
|---|---|
| How soon a report is acknowledged, by kind | **TO BE SET BY RAUF.** docs/VISION_1_0.md ("Docs and support") proposes wrong-number reports acknowledged in 2 working days and others in 7, best effort; that is a proposal, not a term. |
| How soon a report is triaged, and what triage decides | **TO BE SET BY RAUF.** |
| Where reports go (the support channel and the public tracker) | **TO BE SET BY RAUF.** The tracker opens with the public repository (decision 9); the issue forms are drafted in `.github/ISSUE_TEMPLATE/`. |
| How long a version is supported, and what end of support means | **TO BE SET BY RAUF.** docs/VISION_1_0.md defers a thesis line (each January's stable version supported for three years) past 1.0, to be decided at 1.1. |

No other term is offered: no guarantee of a fix, of a date, or of support for a system or version not in the tables
above.
