# Changelog

Anora's versions follow SemVer, and stay 0.x while the project and log formats may change. The version is
`__version__` in `src/anora/__init__.py`; the wheel takes it from there, `web/package.json` repeats it, and
`tests/unit/test_version.py` checks that they and the newest heading below agree. A version ending in `-dev`
is a checkout between releases; a release is tagged `v` and the version, by Rauf, after its gate
(docs/PLAN_1_0.md). Each entry says what changed for someone using Anora; a change to a project or log format
says so first.

## 0.1.0-dev

Not released. The alpha's green floor and its plumbing (docs/PLAN_1_0.md), so far:

- `uv.lock` pins every Python package for macOS, Windows and Linux; docs/SETUP.md installs with
  `uv sync --locked` (F1).
- CI on Linux for every pull request and push to `main`: the lock, lint, the fast tests with the non-hexagon
  Pakistan goldens, the goldens guard, the map's typecheck, classes and build, `npm audit` against its recorded
  triage, and every browser check in `tools/ci/browser_checks.sh` on Chromium, each on a fresh copy of `anora demo`'s
  sample with `web/scripts/fixtures/sample.json` (Testland, with `testland.json`, for the four that write a plan),
  but the start screen's two, on `anora start` with an empty work folder, and the course's two, on the projects
  `anora course pack` and `anora course lab` make, as the script's header says; `web/scripts/views.json` names
  the check that opens each view, held to the tree by `tests/unit/test_view_inventory.py` (F2, F5, F9).
- `anora --version` prints the version, and for a release build the commit and the first 12 hex of `uv.lock`'s
  SHA-256 ("from a checkout" otherwise) (A2).
- The map's basemap is Natural Earth, bundled with Anora, so opening a project asks no other computer for
  anything; OpenFreeMap, the old default, is a choice in Settings that says it contacts tiles.openfreemap.org
  (decision 11). "None" draws a plain map (a faint graticule, the coast in heavier ink); the map's footer says
  "Basemap: none", or that OpenFreeMap could not be reached, and the basemap pills are gone.
- A project's own files (anora.toml, sources.tsv, the recipes, the match verdicts, the plan, the paper's labels, the
  Code view's scripts, the log when it is started or upgraded, and the rest written through `write_text`) are written
  whole or not at all: a crash, an error or a full disk mid-write leaves the old file as it was, where it could leave
  it empty or cut short. A new project's .gitignore also ignores `.*.anora-tmp`, the name of such a write in progress.
  So are the saved reruns (analyses/runs/, which a package carries), a test's per-unit values (analyses/units/) and
  its specification curve (analyses/curves/), crosswalks/*.tsv, the checks CSVs, the log git's merge driver writes
  (a write that fails leaves it as it was and exits 1 with one sentence, so git reports a conflict), the appendix's
  .docx, and a paper output or problem report written with `--out`.
- A Plan view opened earlier (in this tab or another) can no longer overwrite a newer plan: Save after "Add to plan"
  on the Test form used to drop the added test. `GET /api/plan` gives `file_sha256` (of plan.toml's bytes); `PUT
  /api/plan`, and an amendment that sends a plan, need it back as `base_sha256` and answer 409, writing nothing, when
  plan.toml has changed since; a seal that sends it seals only the plan that was read. The view then reads the plan
  again and keeps the unsaved edits below to copy. Two new planned tests saved at once are numbered, where they were
  refused as "two planned tests are called None".
- The table composer can no longer undo row labels, order or rows left out changed elsewhere (another tab, or
  paper/labels.toml edited by hand while the composer is open). `GET /api/paper/labels` gives `file_sha256`; `PUT`
  needs it back as `base_sha256` and answers 409, writing nothing, when the file has changed since. The composer
  then reads the file again and says the last change was not saved.
- The Code view's Save, "Save over it", Add to main file, a run's refresh of its file's table lines, a rename and
  a course's new task can no longer lose a change made at the same moment. `PUT /api/code/file`, and `POST
  /api/code/add-to-main` when it writes, need `base_sha256` (422 without it; null: there was no file) and answer 409,
  writing nothing, when the file is not that version now; null over a file that exists is a conflict too, where it
  wrote over it. "Save over it" replaces the version on disk now, not one it never saw. Two course tasks added at
  once are both kept, with their own ids, where one could be lost and both called the same.
- Keeping a variable from a run (`POST /api/code/keep`) asks whether the name exists, with which values and which
  file owns it, when it keeps, not as the run saw it: a variable kept from another file since the run now needs
  "replace" (409 without it), where its values were replaced unasked, and a file renamed since stays its owner,
  where the recipe went back to the old name. Two keeps at once, or a keep and a rename, are one at a time, so two
  new variables no longer get the same number. A keep from a run whose file was renamed or deleted since is refused
  (409, "run it again"), where the variable was kept as owned by a file that is gone; a keep and a delete of its file
  are one at a time too. A variable kept from a file after Add to main put that file's code in a main file is now
  left out of the main file's table, which loaded it while the main file's code made it again.
- A file over the upload limit (200 MB), chosen or dropped in Data, dropped on the map or chosen in Boundary years,
  is no longer sent: the page says its size and the limit in MB and names the command that adds it from disk
  (`anora data add`, or `anora crosswalk add` for old boundaries), and that in the desktop app, which has no `anora`
  command, the file has to be made smaller. The server's 413 for such an upload says the same, where it gave the
  sizes in bytes and the browser could show only that the connection failed (docs/TROUBLESHOOTING.md).
- Formats: unchanged (project `format_version` 1, log v2).

## 0.0.1

Never released: the version every build carried from the first commit to 26 December 2026, through phases 1 to 9
of docs/VISION.md, the workbench, the left rail and Settings (README.md, docs/ROADMAP.md).
