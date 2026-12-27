# Anora — the workbench: data browser, code editor, maths, AI (design, 11 December 2026)

*From Rauf's request of 11 December 2026 and the conversation that day. "Rauf:" marks what he said or
chose; "Call:" marks a choice made for him that he has not yet confirmed. Facts about the code were
read from commit dec012e.*

## 1. Intent

Anora is becoming an app other researchers use, not only Rauf. Today a researcher works through
forms: add data, state a conjecture, read the result. Rauf wants the same study to be workable as
code, in the app, the way a Stata or R user already works:

- Rauf: "I open a folder on my computer with files ... like VS Code." Every conjecture "creates a new
  file for that conjecture and I can open it, edit the code and run it and then put it back into my
  original file", "creating new variables along the way", and "at the end I can merge it into the
  file and run."
- Rauf: researchers "should have the ability to connect AI to it if they want to"; the AI "should be
  able to interact with everything but the person should be granting permissions."
- Rauf: "the ability to add multiple datasets and also browse them", "create new variables", "create
  new outcome variables", "a math feature where you can work out the math of creating new
  variables", and "some LaTeX capability to write the math."
- Rauf on blinding: it stays: "you posit a hypothesis and run it and only see the results after."
- Rauf on replication: "you take the lead."

## 2. What exists today (so nothing is built twice)

- **Several datasets**: built. `anora data add`, `Project.add_table / add_points / add_raster /
  add_polygons / add_bridged` (`src/anora/api.py`), the Data sheet (`web/src/Data.tsx`). Each dataset
  has a recipe (`recipes/<key>.toml`), a layer (`build/layers/<key>.parquet`) and a node in the build
  graph (`src/anora/graph.py`, `dataset:<key>`).
- **Browsing**: not built. The Data sheet shows 6 rows at import (`PREVIEW_ROWS`) and nothing after.
- **New variables**: only the transforms `log1p` and `asinh`, z-scores and one composite index
  (`src/anora/stats/design.py`). No variable made from a formula or from code.
- **Code per test**: built, read-only. `Project.code(id, lang)` returns Stata, R or Python for a
  logged test; the code carries its own data inline (`src/anora/codegen/data.py`), and
  `Project.run_local` runs it in a subprocess with a time limit and compares to 1e-6
  (`src/anora/codegen/runlocal.py`; results in `analyses/runs/`).
- **Blinding**: built, but in two places that do not cover each other. The `Blind` middleware
  (`src/anora/server/plan_routes.py`) refuses HTTP requests that would show a blinded variable. Of
  the `Project` methods, the Explore ones raise `Refused`; `Project.layer`, `Project.test`,
  `Project.code` and `Project.run_local` do not check (`src/anora/api.py`), so the scripting API and
  the command line can show a blinded outcome today. Project B closes this first (section 7).
- **The log**: `analyses/log.jsonl`, a hash chain of `test` and `event` lines
  (`src/anora/analysis/log.py`).
- **The server** listens on 127.0.0.1 and checks Host and Origin (`src/anora/server/app.py`).
- **Editor, AI**: nothing. The front end has no editor or maths dependency (`web/package.json`).

## 3. Decisions this reverses

`docs/VISION.md` (fixed constraints) and `PLAN.md` (Phase 4) say: "no AI model or assistant inside
the app" and "data never leaves the machine unless the researcher exports it" (26 November 2026).
Rauf reversed the first on 11 December 2026. The new rule, to be written into both files as part of
project D:

> AI is optional and off by default. The researcher connects their own key. Nothing is sent to a
> provider without a grant from the researcher for that kind of access. Anora works fully with no AI.

## 4. Goals, non-goals, anti-goals

**Goals**

1. Browse any dataset, and the joined table at a unit level, in the app.
2. A code editor on the project folder: a file tree, tabs, run a file, see its output.
3. Each conjecture gets its own code file; its code can be added to one main file; the main file runs
   top to bottom.
4. A variable made by code comes back into the app: on the map, in every picker, usable as an
   outcome (Rauf chose this, "A").
5. A formula box that shows the formula typeset and writes the line of code.
6. Notes with LaTeX maths, typeset live.
7. An optional AI panel using the researcher's own key, able to use what the app can do, each kind of
   access granted by the researcher.

**Non-goals (not in this work)**

- Turning free LaTeX into code. LaTeX is for writing and reading maths; the formula box is what makes
  code.
- Anora as an MCP server for outside AI clients. The tool layer of project D makes this a small
  later addition; it is not built now.
- A terminal, a debugger, git buttons, extensions, or language servers in the editor.
- Translating a researcher's hand-written code between Stata, R and Python.
- Editing recipes, the log, or built files from the editor.

**Anti-goals (a failure even if it works)**

- Anything entering the project silently: a variable, a test, a file edit or a match verdict that no
  person saw and accepted.
- An AI confirming a fuzzy match, sealing or amending a plan, hiding a test, or exporting. These stay
  a person's acts.
- An API key in the project folder, the log, a recipe, or an export package.
- A blinded outcome reaching the researcher or the AI through the table handed to code, the file
  tree, the browser or a tool.
- A run of edited code that leaves no trace in the log.
- Any change to the goldens, to the tolerances, or to the three code generators' output.

## 5. Constraints

- `tests/parity` and the goldens are never edited. The generators in `src/anora/codegen/` are ports
  of the old viewer and are checked byte for byte; they do not change.
- New statistics never go into the logged run (`stats/run.py`).
- macOS and Windows.
- The server stays on 127.0.0.1. Today `HostGuard` covers every request and `WriteGuard` (the Origin
  check) covers only requests that are not GET. So every new route that writes a file, runs code,
  stores the key or calls a provider is a POST, PUT or DELETE, never a GET, and a test shows each is
  refused from another origin (a run route that a web page elsewhere could reach is remote code
  execution). Reading a file is a GET under `HostGuard`, as reading data is today.
- Every file route resolves its path inside the project folder and refuses anything outside it
  (`..`, absolute paths, links that lead out).
- Every new capability is wired as the roadmap says existing ones are: a `Project` method in
  `api.py`, a route, `web/src/api.ts`, `docs/API.md`, and a CLI command where one makes sense.
- No new Python dependency is expected (`httpx` is already in the `server` extra). New front-end
  dependencies: `monaco-editor`, `katex`, and one small Markdown renderer.

## 6. Approaches

**The editor**

| Way | Trade-off |
|---|---|
| **Monaco (picked)** | VS Code's own editor: tabs, find and replace, several cursors, and a side-by-side diff, which "add to main file" and the AI's edits both need. Large bundle; no cost in a local app. No Stata highlighting built in: a small grammar must be written. |
| CodeMirror 6 | Lighter and modular; its diff is a separate, plainer package; feels less like VS Code. |
| Open files in the researcher's own VS Code | Almost no code. But no Run button, no "add to main file", no variables coming back, and the AI cannot show its edits in the app. Does not meet the request. |

**How a variable made by code comes back**

| Way | Trade-off |
|---|---|
| **Read the table back after the run (picked)** | The researcher writes ordinary code (`gen lit_gap = ...`). Anora appends a few lines that save the table, compares it with what it handed in, and lists the new columns for the researcher to keep. Works the same in three languages. Anora must own the convention for the table's name. |
| The researcher declares variables in a comment (`* anora: keep lit_gap`) | Explicit, but one more thing to learn and to forget. |
| Variables only through the formula box | Portable to all three languages, but Rauf asked to make variables in code. |

**The AI**

| Way | Trade-off |
|---|---|
| **A panel in the app; the local server calls the provider (picked)** | Rauf's request: "link your API". Permission prompts are Anora's own, so they can match Anora's rules (blinding, a person confirms matches). Needs two adapters and care with the key. |
| Anora as an MCP server only | Any AI client could connect and no key is handled. But the prompts would be the client's, the researcher would leave the app, and "link your API" is not met. A later addition. |
| The browser calls the provider | No server code, but the key sits in page JavaScript and providers' CORS rules differ. |

**Replication (Rauf: "you take the lead")**

Call: the main file is the study's replication script and ships in the export package as written, in
its one language. The three-language parity promise stays where it is today: every logged test still
exports Stata, R and Python code that carries its own data, so a test on a code-made variable
exports as before (the values travel in the code). What made the variable is recorded as the code
file and its SHA-256.

## 7. Four projects, in order

Each is planned and built on its own, in this order, because each stands on the one before. Sizes
are judgement: S days, M one to three weeks, L one to two months.

**Before A:** run the full test suite and open the Explore charts of 2–3 December in a browser. The
roadmap says neither has been done since those charts were added.

### A. Data browser (S)

- In the Data sheet, each dataset gets **Browse**: a table with one row per unit and one column per
  variable, at a chosen level. Sort by a column, filter rows by text, page through (the server sends
  pages; India has about 125,000 hexagons at resolution 6).
- One more entry, **All variables**, shows the joined table at a level: every dataset's variables side
  by side, as the analysis sees them.
- A column header shows the label and unit from the codebook; clicking a row selects that unit on
  the map.
- A blinded column is shown as a header with its values withheld and the reason.
- Left to the builder: the page size, the route's shape, whether sorting is the server's or the
  page's.

### B. The workbench: editor, conjecture files, variables from code (L)

What the researcher sees:

```
┌ FILES ─────────┬ main.do │ rauf-7.do ✕ │ notes.md ────────────────┐
│ ▾ my-study/    │ * rauf-7: literacy gap rises with road density  │
│   ▾ code/      │ import delimited "build/code/rauf-7.csv", ...   │
│  main_district.do  gen lit_gap = male_lit - female_lit             │
│     ▾ conjectures/                                               │
│       rauf-7.do│ regress lit_gap road_density, vce(cluster prov) │
│     ▾ notes/   │                                                 │
│   recipes/     │ [Run]  [Add to main file]                       │
├────────────────┴─────────────────────────────────────────────────┤
│ OUTPUT  ran in 1.2 s                                             │
│ New variables: lit_gap  label [Literacy gap, M−F]  [Keep] [Drop] │
└──────────────────────────────────────────────────────────────────┘
```

- **First, blinding in one place.** `Project.layer`, `Project.test`, `Project.code` and
  `Project.run_local` refuse a blinded variable themselves (a composite too, while anything is
  blinded), as the Explore methods do, so the app, the command line, the scripting API and later the
  AI's tools are all refused by the same code. The middleware stays.
- **A new view, "Code"**, beside the map's other views. A file tree of the project folder, tabs, a
  Monaco editor, an output pane.
- **What can be opened and changed.** Call: text files anywhere in the project folder open read-only;
  only files under `code/` can be created, edited, renamed or deleted. `build/` and the stored source
  files are not listed (they are large or binary, and they hold blinded values).
- **Language.** Call: a project has one code language, Stata, R or Python, set in `anora.toml`
  (`[code] language`), chosen the first time the Code view opens, from the programs found on the
  machine (`anora.external.find_stata`, `find_rscript`; Python is always there).
- **One file, one unit level.** Call: every code file works on one level's table (districts, say, or
  hexagons). A conjecture file's level is its test's; a new file's level is chosen when it is made
  and written in its first line. A variable a file makes exists at that level only, as a table
  dataset's does.
- **The table code works on.** When a file runs, Anora writes its table to
  `build/code/<file's name>.csv`: one row per unit of the file's level, with the unit's id, its name,
  its groups and the variables. Stata must read it with `asdouble`, or values lose digits. Which
  variables:
  - every imported variable at that level;
  - variables made by code, except those made later than the file's own (below);
  - no blinded variable while blinding is on.
- **Order of code-made variables.** Each variable made by code gets a number when it is first kept,
  counting up. A file's table holds the code-made variables numbered below the lowest number among
  the file's own, or all of them if it has made none. So a file never finds its own variable already
  in its table (Stata's `gen` would fail), a file can build on variables made before its own, and no
  two files can each need the other. `anora rebuild` runs files in the order of these numbers. A
  file that names a later variable fails in its program; the output pane then says that its table
  holds only variables made before its own.
- **Conjecture files.** When a test is logged, Anora writes `code/conjectures/<id>.<ext>`: the test's
  generated code with its inline data block replaced by a line that loads the table. The generators
  do not change; this is a new, separate step after them. A test with a composite keeps the
  generated code as it is, data inline, because the composite is built for that test and is not a
  column of the table. A check, in the test suite: an unedited conjecture file of each kind, run,
  gives the logged estimates to 1e-6 (the comparison `runlocal.compare` already makes).
- **Run.** Runs the open file in the project's language as a subprocess, with the project folder as
  the working folder and the time limit and process-tree stop that `runlocal` already has. The
  output pane shows the program's output.
- **Every run is logged.** Call: a run appends an `event` line to `analyses/log.jsonl`
  (`"event": "code-run"`, the file, its SHA-256, the language, whether it finished, the test id it
  came from if any). Runs of edited code are not in the Benjamini-Hochberg family, because Anora
  cannot know what a hand-written script tested; the "what was tried" appendix states their count in
  its disclosure sentence.
- **Opening a check is logged too** (decision 7, docs/VISION_1_0.md; Rauf, 27 December 2026: as
  called, in the beta). An on-demand check the app shows (in "All checks", from a Next check or the
  palette) appends an `event` line through `append_event`, `"event": "check-viewed"`: the check's
  registry key (`check`), the test's id (`of`), its arguments as asked (`params`) and the SHA-256 of
  the result as shown, as canonical JSON (`sha256`). No statistic is written and nothing a test shows
  changes: no p-value, no Benjamini-Hochberg family, no Tries (`read_log` folds only `hide`). Why: so
  the log says which checks a result was looked at with, not only which tests were run. Call: once per
  result, i.e. the same check, test, arguments and SHA-256 are written once per server session (the
  launch's, kept per project folder, so `anora start` mounting a project again writes nothing new); a
  refused check, a request that would not pass the write guard as a change (no cookie of this launch's,
  another site's Origin or Sec-Fetch-Site: served, not recorded), a read-only project and a v1 log get
  no line; checks asked through `anora check` or the Python API are not recorded in the beta. Review counts them per person as "checks opened"; the
  replication package's README and the appendix's disclosure name them when there are any
  (`src/anora/analysis/checkview.py`). The verifier needs no change: it checks every line's hash and
  `prev` whatever its kind, so the log format stays as it is.
- **Variables come back.** After a run that finished, Anora reads the table back and compares it
  with what it handed in. Lines Anora appends to the run save the table (`runlocal` appends printing
  lines to Stata and R code today; Python has no such tail yet and gets one here):
  - the units must be the same, one row each; if not, nothing comes back and the pane says why;
  - each new numeric column is listed in the output pane; the researcher gives it a label and
    presses Keep, or drops it. Nothing is kept unasked;
  - a kept variable becomes a dataset like any other: a recipe (`kind = "code"`, the file, its
    SHA-256, the columns), a layer, a codebook entry, a node in the build graph. It then shows on
    the map, in Browse, and in every picker, the outcome's included;
  - a name that an imported variable already has is refused;
  - one file owns each variable: the file it was kept from, until the main file makes the same name,
    and from then the main file. When another file makes a name that exists: with the same values
    (to 1e-12) nothing is asked; with other values the researcher is asked whether to replace it.
    Each file remembers the names it made on its last run, and its table leaves those out.
- **Add to main file.** Shows a side-by-side diff of the level's main file with the conjecture
  file's body appended under a comment naming the test, and writes it when the researcher accepts.
  The main file loads its table once at its top.
- **One main file per level.** Call: `code/main_<level>.<ext>`. A study at one level, the usual case,
  has one main file, as Rauf pictured. **Run main** runs it from the top; with several, **Run all**
  runs each in turn. Variables they make come back the same way.
- **Rebuild.** `anora rebuild` re-runs a file when it or the data in its table changed, in the order
  above. Variables already kept are refreshed without asking again (the person kept them once, as a
  dataset's saved match verdicts are replayed today); a column that is new is not kept, only named.
  Each such run is logged as a `code-run` with `"by": "rebuild"`. If the file's program is not on
  the machine, that step fails with a message naming the program, its variables are marked stale,
  and the other steps go on. As today, rebuild names the logged tests whose data changed.
- **Export.** `anora export` adds the project's `code/` folder to the package as `workbench/` (the
  package's own `code/stata`, `code/r`, `code/python` keep their meaning) and each main file's table
  at `build/code/`, the path the file loads, so a main file runs from the package's top folder as
  written. The README names the main files as the scripts that make the variables and re-run the
  edited analyses. Unit names in the table follow what the export already does for boundaries that
  may not be redistributed.
- **Blinding and code.** A file's table leaves blinded columns out. A variable made by code is
  blinded too while the text of the file that owns it names a blinded variable as a whole word:
  Anora cannot read hand-written code for what it uses, so it fails closed on the name. A script
  runs as the researcher and could read other files on the disk; blinding guards against seeing by
  accident, as it does today, and the README of the plan says so.
- `tests/unit/test_paper.py` pins the appendix's disclosure sentence; it changes with this project
  and again with project D.
- Left to the builder: the Stata grammar for Monaco; the name of the table inside R and Python
  scripts (use what the generated code already uses); how unsaved tabs are kept; how the file tree
  learns of changes on disk; the exact fields of the `code-run` line (check `verify_log` and the
  export's manifest accept a new event).

### C. Maths: the formula box and LaTeX notes (M)

- **Formula box**, opened from the Code view and from the Data sheet. The researcher types, for
  example, `lit_gap = male_lit - female_lit` or `log_dens = log(pop / area_km2)`.
  - It is shown typeset as it is typed (KaTeX), with variable names set upright.
  - A small language, parsed by Anora (never `eval`): numbers, variable keys, `+ - * / ^`, brackets,
    comparisons (giving 0 or 1), `if(condition, a, b)`, and the functions `log`, `log1p`, `asinh`,
    `exp`, `sqrt`, `abs`, `min`, `max`, `z` (standardise), `mean`, `sd`, `rank`, `share` (x over its
    total), `missing`.
  - A preview on the data: units with a value, units missing, minimum, mean, maximum, a small
    histogram. Refused when the formula names a blinded variable.
  - **Insert** writes the line of code in the project's language at the cursor of the open file
    (`gen ...` in Stata; the matching line in R or Python). The variable then exists by the one path
    of project B: run the file, keep the variable. Call: there is no second path that makes a
    variable without code, so a variable's origin is always a file.
  - **Copy as LaTeX** copies the typeset formula's source.
  - A variable kept from a file that holds a formula-box line records the formula and its LaTeX in
    the codebook entry.
  - Checks, in the test suite: for each function, the line each of the three emitters writes, run in
    its program, equals Anora's own evaluation (the existing `stata` and `rlang` test markers skip
    where the program is absent). Division by zero, the log of zero or less, and missing values give
    missing in all four.
- **Notes with maths.** A `.md` file under `code/notes/` opens with a preview beside it: Markdown,
  with `$...$` and `$$...$$` typeset by KaTeX. A `.tex` file opens with LaTeX highlighting and no
  preview.
- Left to the builder: the grammar's exact precedence and error messages; which Markdown renderer;
  how `z`, `mean`, `sd`, `rank` treat missing values (match Stata's `egen` and say so in the help).

### D. AI, connected by the researcher (L)

- **Off by default.** A Settings entry, "Connect an AI": provider, key, model.
  - Two adapters: **Anthropic**, and **OpenAI-compatible** (an address, a key, a model name), which
    covers OpenAI, other hosted providers that offer that format, and a model running on the same
    machine. With a local model, nothing leaves the machine.
  - The builder reads each provider's current API documentation before writing an adapter; model
    names are typed or listed from the provider, never hard-coded.
- **The key.** Call: kept in a file in the user's own settings folder (outside every project), or
  read from an environment variable. (Replaced on 26 December 2026 by Rauf: Call 17, the key in the OS keychain.) It is never written to the project folder, the log, a recipe,
  the output of a run, or an export. The page sends it once to the local server and does not keep
  it.
- **Where calls are made.** The local server calls the provider (`httpx`). The first time, and on
  every change of provider, the panel says in one sentence that what is granted will be sent to that
  provider.
- **A panel** in the app: the conversation, and under each of the AI's steps what it asked to do and
  what was sent back to it.
- **Tools.** One registry maps each tool to a `Project` method, so the AI can do what the scripting
  API can do and is refused where it is refused (blinding comes with it). Each tool belongs to one
  kind of access:

  | Kind | Examples | What leaves the machine |
  |---|---|---|
  | 1 Structure | datasets, variables, labels, levels, checks | names and labels |
  | 2 Summaries | describe, correlations, the Explore views | aggregates |
  | 3 Results | the log, the on-demand checks of a test | estimates |
  | 4 Rows | Browse; unit-level values of one dataset | the data itself, unit names included |
  | 5 Read code | files under `code/` and read-only project text | the files' text |
  | 6 Edit code | write a file under `code/` | — (shown as a diff; the researcher accepts each) |
  | 7 Run code | run a file | its output |
  | 8 Run a test | `Project.test` | the result; **the test is logged and counts** |
  | 9 Add data | add a dataset from a file already on the machine | its checks |

- **Grants.** The first time the AI asks for a kind, the researcher chooses: once, for this
  session, or always for this project (kind 4 is granted per dataset; kinds 6, 8 and 9 can be
  granted for a session at most, never always). Grants are kept with the user's settings, not in the
  project. A list of what is granted, with a switch for each, is in the panel.
- **Running code is the widest grant.** A script can print any row of any dataset, so kind 7 lets the
  AI see whatever a script can read, whatever kind 4 says. Call: this is accepted and said, not
  walled off (Stata and R cannot be usefully sandboxed here). The grant's text says so in one
  sentence; kind 7 is asked for every run, never granted for a session; and each run shows the file,
  with what changed since the researcher last saw it, before it starts. The key file is outside the
  project and the working folder; the output sent back is cut to a fixed length.
- **A person's acts stay a person's.** No tool confirms or rejects a match, seals or amends a plan,
  hides a test, deletes a dataset, or exports. The AI may say what it would do; the researcher does
  it. Variables a run makes are kept by the researcher, as in project B.
- **A record.** `analyses/ai.jsonl`: for each tool call, the time, the provider and model, the tool,
  its arguments, and whether it was granted. A test the AI ran carries `"via": "ai:<provider>/<model>"`
  in its log entry. The "what was tried" appendix states how many tests an AI ran. Call: prompts and
  replies are not stored in the project (they may hold data the researcher granted once).
- **Blinding.** Tools go through `Project` methods, which refuse blinded variables once project B has
  closed the gap named in section 2, and through the file routes; the table for code leaves them
  out. A test must show that every tool, asked for a blinded variable, is refused.
- **Docs.** `docs/VISION.md` and `PLAN.md` take the new rule of section 3; the "no assistant" line
  under "Tensions" goes.
- Left to the builder: how the conversation streams to the page (the existing jobs polling or a
  stream); the schemas of the tools (generate them from the `Project` methods' signatures where
  that works); limits on how much a tool returns; the settings folder's place on each system; file
  permissions on the key file.

## 8. Calls for Rauf to check

1. The editor opens every text file in the project but changes only files under `code/`.
2. One code language per project.
3. A run of edited code is logged and counted in the disclosure sentence, but is outside the
   Benjamini-Hochberg family.
4. A variable from code is kept only when the researcher presses Keep and gives it a label.
5. The formula box writes code; it does not make a variable by itself.
6. The main file ships as the replication script in its one language; three-language code stays for
   logged tests.
7. The AI can never confirm matches, seal a plan, hide a test, delete data or export.
8. The AI's access to rows is granted dataset by dataset; editing code, running tests and adding
   data are granted for a session at most; running code is asked for every time, because a script
   can print any data.
12. One main file per unit level, not one for the whole study.
13. A file sees only the code-made variables made before its own.
14. `anora rebuild` re-runs code files and refreshes kept variables without asking again.
15. A code-made variable is blinded when its file's text names a blinded variable.
16. The scripting API and command line start refusing blinded variables (they do not today).
9. Prompts and replies are not stored; tool calls are.
10. The key lives in the user's settings folder or an environment variable. **Replaced on 26 December 2026 by Rauf:
    Call 17.**
11. Anora as an MCP server waits.
17. **The key lives in the OS keychain** (Rauf, 26 December 2026, PLAN_1_0 0.4; replaces Call 10). Built as follows.
    - Through the `keyring` package (in the `ai` extra, which the `server` extra brings, so every install that can
      serve the AI panel has it): the macOS Keychain, Windows Credential Manager, or the Secret Service (GNOME Keyring,
      KWallet) on Linux, under service `anora`, account `ai-key`. `ai.json` in the settings folder keeps the provider,
      model, address and notice, and says `"key_store": "keychain"`.
    - **The fallback.** Only when no keychain backend exists (headless Linux without a Secret Service, or `keyring`
      not installed) does `ai.json` hold the key, as before (owner-only, 0600). A keychain that exists but refuses
      (locked, no D-Bus session) is said in one sentence and nothing is saved; the key is never put in the file
      instead.
    - **The move.** A key an older Anora wrote into `ai.json` is written into the keychain the first time the
      connection is read where a keychain exists, read back, and only when the read-back matches is the file
      rewritten without it. A read-back that differs leaves the file as it was (and takes the keychain's copy out).
    - The provider's environment variable still stands in for a key when neither holds one. Disconnect deletes
      `ai.json` and the keychain's entry; connecting another provider or address without a key drops the old one's.
    - **What the page says.** The AI panel (Settings › AI) names the place: "The key is in the macOS Keychain." (or
      Windows Credential Manager, the system keyring), or "The key is in ai.json in your settings folder (this system
      has no keychain Anora can use)."; the connect form says where a key typed now will go (`keychain` in
      `GET /api/ai`). The key is never sent back to the page, written to the log, or put in a problem report.
    - Checked by `tests/unit/test_ai_keychain.py` on an in-memory keyring backend (the key in the keychain and not
      the file, the move and its read-back, a refusing keychain, disconnect) and `tests/unit/test_report.py` (the key
      in neither the file's nor the keychain's case appears in a report). **Not checked:** the real macOS Keychain
      and Windows Credential Manager, and the Secret Service on a Linux desktop, cannot be reached in the sandbox the
      build ran in (headless Linux, where keyring finds no backend and the file is used); they are to be tried on
      Rauf's Mac and the Windows laptop.
