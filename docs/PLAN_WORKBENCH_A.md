# Workbench A: the data browser — implementation plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Browse any dataset, and every variable joined at a unit level, as a table in the Data sheet.

**Architecture:** The analysis `Context` already holds the joined table of every level (`ctx.tables[unit]`:
ids, names, one column per variable). One function pages, sorts and filters it; a `Project` method, one
route and one React component show it. Blinded columns are withheld inside that function, so the app,
the scripting API and (later) the AI's tools get the same answer.

**Tech stack:** Python 3.12, FastAPI, pytest; React 19, TypeScript. No new dependency.

**Spec:** `docs/SPEC_WORKBENCH.md`, section 7 A.

## Global constraints

- `tests/parity` and the goldens are never edited; nothing in `src/anora/codegen/` or `stats/run.py` changes.
- A blinded variable's values never leave `browse.rows`: its column comes back with `blinded: true` and
  every value `None`; sorting by it is refused.
- A read is a GET under `HostGuard`; this project adds no route that writes.
- Wired as the roadmap says: a `Project` method in `api.py`, a route, `web/src/api.ts`, `docs/API.md`.
- The full test suite and the browser check are postponed (Rauf, 11 December 2026: until the laptop is on
  a charger). Each task runs only its own test file; the front end is checked by `npm run typecheck`.

## Review focus

1. A level with about 125,000 hexagons: a page must not send or sort more than it shows (the server pages;
   `limit` is capped at 500). Test in task 1 (`limit=10**6` gives 500 rows at most).
2. Missing values when sorting: they come last in both directions, not first or mixed in. Test in task 1.
3. A filter that matches nothing: an empty page with `matched: 0`, not an error. Test in task 1.
4. An offset past the end (the filter changed while on page 9): an empty page, not an error. Test in task 1.
5. A dataset with no variable at the chosen level (a table at level 2, browsed at level 1): zero columns
   and the units still listed, not an error. Test in task 1.

---

### Task 1: `browse.rows`, `Project.rows`, the route

**Files:**
- Create: `src/anora/analysis/browse.py`
- Modify: `src/anora/api.py` (after `describe`), `src/anora/server/explore_routes.py` (docstring and a route),
  `docs/API.md` (one row after `.describe`)
- Test: `tests/unit/test_browse.py`

**Interfaces:**
- Produces:
  - `browse.rows(ctx, unit, *, dataset=None, blinded=frozenset(), sort=None, desc=False, q="", offset=0, limit=100) -> dict`
    returning `{"unit", "total", "matched", "offset", "limit", "columns": [{"key", "label", "dataset",
    "blinded"}], "rows": [{"id", "name", "values": [...]}]}`; `values` is aligned with `columns`.
    `PAGE_MAX = 500`. Raises `explore.ExploreError` for an unknown unit, an unknown `sort`, a sort by a
    blinded column, or a negative offset.
  - `Project.rows(*, unit=None, dataset=None, sort=None, desc=False, q="", offset=0, limit=100) -> dict`
    (`Refused` on `ExploreError`).
  - `GET /api/explore/rows?unit=U[&dataset=K][&sort=K|name|id][&desc=1][&q=TEXT][&offset=0][&limit=100]`
    (422 on `ExploreError`).

Rules the tests pin:
- columns: every variable with `unit in v.units` (only those with `v.layer == dataset` when a dataset is
  named), ordered by label then key, as `Project.variables` orders them;
- row order without `sort`: the table's own; with `sort`: by that column (or `name`, `id`), missing last
  whichever way, ties in the table's order;
- `q`: case-insensitive, part of the name or the id;
- `limit` is clamped to 1..`PAGE_MAX`.

- [ ] **Step 1: Write the failing tests** in `tests/unit/test_browse.py`, on the fixture `make()` from
  `test_server_analysis` (as `test_explore.py` builds it):
  - `test_page_and_columns`: `total == len(ctx.tables[FINE])`; default 100 rows; column keys equal the
    variables at the unit ordered by (label.lower(), key); `rows[0]["values"][j]` equals
    `ctx.tables[FINE].columns[key][0]`.
  - `test_sort_puts_missing_last`: with two values of one column set to `None`, `sort=key` ascending and
    descending both end with the missing rows; the rest are ordered.
  - `test_filter_offset_and_cap`: `q` of one unit's name in another case gives that unit; `q="zzzz"` gives
    `matched == 0` and `rows == []`; `offset=10**6` gives `rows == []`; `limit=10**6` gives at most 500;
    `limit=0` gives 1.
  - `test_dataset_and_no_columns`: `dataset=<a layer key>` keeps only its variables; a dataset with none at
    the unit gives `columns == []` and the units still listed.
  - `test_blinded_withheld`: `blinded={"welfare"}`: the column has `blinded: True`, every value `None`;
    `sort="welfare"` raises `ExploreError` matching "blinded".
  - `test_refusals`: unknown unit, unknown sort key, `offset=-1` raise `ExploreError`.
  - `test_route_and_project`: through `TestClient`, `/api/explore/rows?unit=FINE&limit=5` is 200 with 5 rows
    and equals `anora.open(root).rows(unit=FINE, limit=5)`; after `PUT /api/plan` with `blind: true`, the
    `welfare` column is blinded and all `None`, and `sort=welfare` is 422.
- [ ] **Step 2:** `pytest tests/unit/test_browse.py -q` fails (no module `browse`).
- [ ] **Step 3:** Implement the three pieces. The route reads `prereg.state(project_dir)["blinded"]` and
  calls `browse.rows` through the module's `answer`.
- [ ] **Step 4:** `pytest tests/unit/test_browse.py -q` passes; `ruff check src/anora/analysis/browse.py
  src/anora/api.py src/anora/server/explore_routes.py tests/unit/test_browse.py` is clean.

### Task 2: the Browse table in the Data sheet

**Files:**
- Create: `web/src/Browse.tsx`
- Modify: `web/src/api.ts` (`api.rows`, type `BrowsePage`), `web/src/Data.tsx` (a `browse` step; a
  "Browse" button on each imported dataset and "Browse all variables" above the list),
  `web/src/data.css` (the table), `web/src/App.tsx` (pass the map's select-a-unit to the sheet)

**Interfaces:**
- Consumes: `GET /api/explore/rows` (task 1).
- Produces: `<BrowseTable dataset={string | null} units={...} onSelect={(unitId) => void} announce={...} />`.

What it shows (spec 7 A): a level picker (the unit levels, as the Explore view lists them); a filter box
(sent 250 ms after typing stops); a table with a sticky first column of names; a header per variable with
its label, and the key as its title, that sorts on click (ascending, then descending, then the table's
order), with `aria-sort`; "blinded until the plan is sealed" in a blinded column's header, its cells
empty; a row click selects the unit on the map; "1–100 of 131" with Previous and Next; an empty filter
result says so in words.

- [ ] **Step 1:** `api.rows` and the type.
- [ ] **Step 2:** `Browse.tsx`, using the sheet's existing `Failure`, `Skeleton`, `count` and number
  formatting.
- [ ] **Step 3:** The `browse` step, its two entry buttons and Back in `Data.tsx`; the select prop from
  `App.tsx`.
- [ ] **Step 4:** `npm run typecheck` and `npm run check:classes` in `web/` are clean.

### Task 3: review

- [ ] A fresh read-only reviewer reads the diff against this plan and the spec's section 7 A: correctness,
  the fewest lines that stay fully functional, and comments a human can pick the code up from. Fix what it
  finds; re-run task 1's tests and the typecheck.
- [ ] `docs/ROADMAP.md`: one line under "Where things live" naming `analysis/browse.py`, and under "Known
  limits" that the Browse table has not been opened in a browser.
