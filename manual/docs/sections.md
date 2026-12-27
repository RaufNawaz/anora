# The six sections

A project opens on the map. Down its left edge, the rail holds the six sections of a study in the order they are done:
**Data**, **Explore**, **Plan**, **Test**, **Code** and **Paper**. **AI** and **Settings** sit apart at its foot. One
section is open at a time, in a panel between the rail and the map; pressing the open section's item again closes it
and leaves the map whole. Switching sections keeps what you typed in each.

A tab that cannot be used yet is still shown and says why in words ("Result: open a test from the Log"). The address
in the browser keeps the open section and tab, so a copied link opens the same view.

## The line across the top

From left to right: the study's title with its facts under it, the levels (the country, then each level of units,
then the hexagons), the find box (press `/` to reach it), **Data** (which column the map shows; each project keeps its own,
in `build/view.json`, and opens showing it), the checks chip (the
frame checks and their verdict), the analysis log's chain, copy link, export the map as a figure, and **Go to
anything** (Ctrl+K, or Cmd+K on a Mac), which finds a level, a place, a column or an action by typing, this manual
among them ("The manual").

## Data

Four tabs: **Home** (the Study home), **Datasets** (the project's datasets, each with its matches, checks and
codebook; Browse shows the table, and `B` opens it from the map), **Add data** (a CSV or Stata file, or lines: roads,
rivers, rail) and **Boundary years** (old boundaries, a crosswalk, a table bridged). Every key in a dataset is
matched to a unit exactly, or waits for you to confirm or leave it out: nothing is guessed. A dot on the rail's Data
item means a dataset has keys to decide or failed a check.

Data opens on Home once the project has a dataset (on Add data until then). Home shows the frame (its source, its
licence, whether it may be passed on, its checks), one health line per dataset, the tests run on data changed since,
the analysis log's count and latest tests with its chain, and the backup line: whether the project folder is under
version control and what to back up (see [Backups](backups.md)).

## Explore

"Look at a variable, or two against each other, before writing a conjecture. Nothing here is logged or tested."
A distribution or a scatter at the level you choose, with the share of the variance between provinces; below it, on
request, clusters and hot spots, Moran's I by distance, each group's spread, inequality, smoothed rates, a correlation
matrix, every variable summarised, a gap split by Oaxaca-Blinder and how unevenly two counts are spread. The spatial
checks give p-values (permutation, or pseudo, p for Moran's I and the local clusters; a normal p for Getis-Ord's G),
but nothing here is a test of the plan or enters the analysis log.

## Plan

The pre-registration plan: "a plan of tests written before the outcomes are examined, sealed into the analysis log's
hash chain." While it is a draft you add, change and remove tests freely; once sealed, every test is labelled planned,
deviation or exploratory, and the plan changes only with a reason. A plan can withhold the planned outcomes' values
until the seal, and can be exported for a registry such as OSF (nothing is uploaded).

## Test

Four tabs: **New test**, **Result**, **Curve** and **Log**.

- **New test**: write the conjecture in words, choose the unit of analysis, the outcome, and each explanatory
  variable with the sign you expect, then run it. Every run is kept in the analysis log, earlier versions included,
  and counted in the Benjamini–Hochberg adjustment, hidden ones too.
- **Result**: the test shown, with its estimates and the code that reproduces them in Stata, R and Python. Opening one
  of its checks writes one line to the analysis log (the check, its settings and the SHA-256 of what it showed), so the
  log says what a result was looked at with as well as what was tested. It is counted under "checks opened" in Review,
  never as a test, and changes no p-value.
- **Curve**: the specification curve of the test shown.
- **Log**: every test run, in order. The number on the rail's Test item is the count of tests in the log.

A result describes an association in these data; it does not say what causes what.

## Code

The project's files, with an editor. Code asks once which language the project's code is in (one language for the
whole project, from the programs found on this computer); each test's own code stays available in Stata, R and Python.
Run a file to see what its program prints and the variables it made. The formula box (a new variable from others) is
in Data.

## Paper

**Paper outputs** (tables and text for a paper, written from the analysis log and the project's recorded choices only:
a results table, the "what was tried" appendix, a methods paragraph, numbers; LaTeX, Markdown or Word) and **Referee
rounds** (requests, the tests that answer them, the response table). Paper also has **Course**, where a course is
made from logged tests and graded; in a student's project it has **Hand in** instead, and Test gains **Tasks**.

## AI, at the foot

"Anora works fully without an AI." The AI is optional and off by default: connect one with your own key (Anthropic, or
an OpenAI-compatible server, including a model on this computer). Nothing is sent to it without your grant for that
kind of access. The key is kept in your system's keychain, or in your own settings folder where the system has none, outside every
project. What it sends is in the
[network ledger](network.md).

## Settings, at the foot

Appearance (theme, accent colour, text size, density, corners, font, motion), Layout, Test ids (your initials, which
new test ids take), Basemap, Network (the [ledger](network.md)), **Advanced: your CSS** (shut until you open it: a box
for your own CSS and the names of the app's tokens and classes to write it against; exports ignore it, so a figure
is drawn in the app's own colours), Reset and files (export your settings to
another computer, or import them), and About, which has this manual and **Save a problem report** (see
[Troubleshooting](troubleshooting.md#reporting-a-problem)).

If a setting or your own CSS hides something you need, open the page's address with `?safe` added after the path
(`http://127.0.0.1:8750/?safe` under `anora open`; Advanced: your CSS shows the exact address): there neither your settings nor
your CSS apply, and Settings still works.

## Keys

| Key | Does |
|---|---|
| Ctrl+K (Cmd+K on a Mac) | **Go to anything**: a level, a place, a column or an action, by typing |
| `/` | The find box |
| `B` | **Browse**: every variable at the level on the map as a table, one row per unit, so the map can be read as text. Not while typing in a field, nor inside an open section |
| Esc | Closes what has focus: a section, the unit's card, the frame checks, the figure or export sheet; in the find box it clears the box |
| Arrow keys, Home, End | Move along the rail; on the map, pan it |
| Enter or Space, on the map | Selects the unit under the cross in the middle of the map |
| Enter, on a key waiting in Data | Confirms that key's first suggestion; Delete or X leaves it out; the arrow keys move between keys |

Go to anything lists Browse too ("Browse the values as a table").

## On a phone

Below 720 pixels wide the rail becomes a bar for reading: the result, the log, the map, Review (the co-author review
sheet) and Settings. A link to any other view says that it opens on a larger screen, with Copy link.
