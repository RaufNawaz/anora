# Anora — navigation: a left rail in the order of a study (design, 11 December 2026)

*From Rauf's request of 11 December 2026 ("make the UI more usable; right now everything is hidden
under conjectures") and his choice that day. "Rauf:" marks what he said or chose; "Call:" marks a
choice made for him that he has not yet confirmed. Read from the running app and `web/src/App.tsx`
at commit bb91306. To be planned and built only after the workbench branches are merged
(`docs/PLAN_WORKBENCH_CONTRACT.md`): three of them edit `App.tsx`.*

*Changed by decision 12 (docs/VISION_1_0.md, Move 8; Rauf, 26 December 2026), section 8: the header and the toolbar
are one 44 px line, the title and facts at the rail's head and the theme in Settings and the palette; the panels snap to
420 or 720 px in place of the drag-resize; the phone is a reader; the launcher serves a project under `/p/<id>/` (built
with the launcher, PLAN_1_0 0.2). Where the text below says otherwise, section 8 holds.*

## 1. Intent

A researcher should see every stage of a study and reach each in one click. Today the header has
three buttons (Add data, Conjectures, Checks), and the Conjectures sheet holds eight tabs: Explore,
Test, Result, Curve, Log, Paper, Plan, Rounds. Four of the eight (Explore, Paper, Plan, Rounds) are
not conjectures. "Add data" is also the only way to the list of datasets already there. The
workbench adds Browse, the Code view, the formula box and the AI panel, which need a place too.

## 2. Goals, non-goals, anti-goals

**Goals**

1. Rauf chose a left rail (option A): the sections of a study, top to bottom in the order they are
   done, always on screen.
2. Each of the eight tabs, and each workbench screen, sits under the section it belongs to.
3. A section that cannot be used yet says why and where to go.

**Non-goals**

- Changing what any view does or shows inside. This moves views; it does not redesign them.
- New features, new keyboard shortcuts beyond the command palette, a customisable rail.

**Anti-goals**

- A link copied from today's app that no longer opens the same view.
- Text typed into a form (a conjecture's statement, a plan's title, an open editor tab) lost by
  switching to another section and back.
- A section reachable only through the command palette.

## 3. Approaches

| Way | Trade-off |
|---|---|
| **A. A left rail (Rauf picked)** | Matches the VS Code picture he gave for the editor; one click to every stage; room for Code and AI. Costs about 64 px of width and the largest change to `App.tsx`. |
| B. Tabs across the header | A smaller change, but the header already holds the title, the facts, the checks chip, search and the theme; seven more items crowd a laptop screen. |
| C. More header buttons, same sheets | The cheapest. A patch: Code and AI would still have nowhere to go. |

## 4. The design

```
┌──────┬─ Test ───────────────────────┬─────────────────────────┐
│ Data │ [New test] Result  Curve  Log 3                        │
│Explore│                             │                         │
│ Plan │   the open section,          │          map            │
│ Test•│   one at a time, resizable   │                         │
│ Code │                              │                         │
│ Paper│                              │                         │
│ ──── │                              │                         │
│  AI  │                              │                         │
└──────┴──────────────────────────────┴─────────────────────────┘
```

**The rail.** Seven items, each an icon with its word under it (never an icon alone):

| Section | Holds | From today's |
|---|---|---|
| Data | Datasets (with Browse), Add data, Boundary years | the "Add data" sheet |
| Explore | the Explore view | Conjectures → Explore |
| Plan | the pre-registration plan | Conjectures → Plan |
| Test | New test, Result, Curve, Log | Conjectures → Test, Result, Curve, Log |
| Code | the editor, the formula box, notes | the workbench's Code view |
| Paper | Paper outputs, Referee rounds | Conjectures → Paper, Rounds |
| AI | the AI panel (at the foot of the rail, apart) | the workbench's AI panel |

- Call: the order is the order of a study: Data, Explore, Plan, Test, Code, Paper.
- One section is open at a time. Clicking the open section's item closes it, leaving the map whole.
- The header keeps the title, the facts, the checks chip, search and the theme. Its "Add data" and
  "Conjectures" buttons go. (Changed by decision 12: section 8.)
- Call: marks on the rail, so state is seen without opening: the number of tests on Test; a lock on
  Plan while outcomes are blinded; a dot on Data while a dataset has matches to decide or a check
  FAILed; a dot on AI while one is connected.

**The panel.** The open section docks beside the rail, with the map to its right.

- Its right edge drags to resize; the width is remembered per section. Call: defaults are today's
  420 px for Data and 720 px for the others; Code opens at 60% of the window and has a button that
  gives it the whole width and one that brings the map back. (Changed by decision 12: the edge snaps
  to 420 or 720 px; section 8.)
- A section's own tabs (Test's four, Paper's two, Data's three) sit at the top of its panel, as the
  Conjectures tabs do today.
- A tab that cannot be used yet is still shown, and says why in words beside it, not only by being
  grey: "Result: run a test first." A section with nothing to work on says where to go and links
  there: Explore with no data, "No dataset yet. Add one in Data."
- Call: with no dataset in the project, the app opens on Data.

**Nothing typed is lost.** Switching sections keeps each section's state: the conjecture form, the
plan draft, the open editor tabs and their unsaved text, the AI conversation.

**Links.** The address keeps the open section and its tab. A link made by today's app (its `view=`
values) opens the same view in its new place. (Changed by decision 12: under the launcher the address starts with the
project's `/p/<id>/`; section 8.)

**Command palette.** Every section and tab is an entry; today's "Conjectures" group is regrouped
under the sections' names.

**Narrow screens** (below 720 px, where sheets already rise from the bottom): the rail becomes a
bar of the same seven items along the bottom edge, and a section opens as the bottom sheet does
today, at its three heights. (Changed by decision 12: the bar is a reader's; section 8.)

**Keyboard and screen readers.** The rail is a navigation landmark of buttons with `aria-current`
on the open one; arrow keys move along it; opening a section moves focus to its heading, closing
returns it to the rail item, as the sheets do today.

## 5. Constraints

- No change to any route, to `src/anora`, or to what a view fetches.
- The existing tokens (`web/src/tokens.css`) and the existing sheet behaviour (`web/src/sheet.ts`,
  `Panels.tsx`) are reused; no new dependency.
- macOS and Windows; light and dark themes; the software-rendering fallback keeps working.

## 6. Left to the builder

- Whether sections stay mounted while hidden or lift their state, so long as nothing typed is lost.
- The icons (from `lucide-react`, already a dependency), the exact widths, the drag handle.
- How the address encodes the section and tab, so long as old links still open.
- Checking it in a real browser at 1440, 1024 and 390 px wide, both themes, with Playwright
  (`tools/goldens` has it), clicking every rail item and every tab.

## 7. Calls for Rauf to check

1. The order: Data, Explore, Plan, Test, Code, Paper, with AI apart at the foot.
2. Referee rounds live under Paper; the log lives under Test.
3. The header's "Add data" and "Conjectures" buttons go; the checks chip stays in the header.
4. One section open at a time; Code can take the whole width.
5. The app opens on Data when the project has no dataset.
6. Marks on the rail: the count of tests, the blinding lock, the dots on Data and AI.

## 8. Changes by decision 12 (Rauf, 26 December 2026)

Rauf approved this design on 11 December 2026. On 26 December he ruled on decision 12 of docs/VISION_1_0.md (Move 8,
"Layout"): all four of its layout Calls, each a change to this design. All four are built.

**The one-line header.** The header and PLAN_NAVIGATION's toolbar are one 44 px line: the rail's head, then the
levels, find, the data on the map (the "Following" slot of Move 5 when it exists), the checks chip, the chain badge
(when the paper anchors its log, 0.4), copy link, figure and the palette. The rail's head is the mark over the rail and,
beside it, the study's title (Rauf, 26 December 2026: the title beside the mark; the wordmark "Anora" is drawn on the
start screen only) with its facts on one quiet line under it,
cut at the width the line leaves them (all of them in its tooltip and, at every size, at the top of the checks panel as
"About this frame"). The theme button goes: the theme is in Settings and in the palette ("Use the dark theme"). Copy
link and figure keep their words from 1600 px and are icons below (their names stay for a screen reader). Below 1280 px
the find box is its magnifier until it is focused or holds words (its name stays for a screen reader), the palette's
button its icon, and the name in the chip ends in an ellipsis past 6 em while its verdict stays whole; the levels give
way last, scrolling sideways inside themselves when the line is full, never the page (a long level-0 name ends in an
ellipsis past 12 em first, its full name its tooltip; the pressed level is scrolled into sight, and an edge with levels
past it fades); the find box's and the data
picker's words are never cut. On a phone the line is rows: the head and the chip, the levels, find, the data and the
map's tools. Call: the facts' line, the tooltip and the checks panel in place of the header's second line.

**The column snap.** Data and the other sections snap to 420 or 720 px in place of the drag-resize. The panel's edge
takes it to the other width when pressed (or with Enter or Space), to 420 px with the left arrow and 720 px with the
right, and a drag snaps to the nearer width on release; the width is remembered per section (one remembered from the
drag-resize lands on the nearer). Code keeps its opening width of 60% of the window and its whole-width button, and has
no edge. Settings opens at 420 px, like every section (it opened at 560; Rauf, 26 December 2026).

**The phone as a reader.** On a narrow screen (below 720 px) the bar holds what a phone reads: the result (the plate),
the log, the map and Review, and Settings at its foot (the theme and text size live there). Review opens the log's
co-author review sheet. A link or a button that opens any other view (Data, Explore, Plan, New test, the curve, Code,
Paper, Referee rounds, AI) shows one sentence, that it opens on a larger screen, with Copy link: never a blank and
never a silent redirect, and the address keeps the view, so the link opens it on a computer. A project with no dataset
opens on the map on a phone, not on Data. This goes against the anti-goal "A link copied from today's app that no
longer opens the same view" on a phone only, as the ruling says: "on a phone, a link to an editing view says where to
open it".

**The base path** (with the launcher, PLAN_1_0 0.2; docs/SPEC_LAUNCHER.md): `anora start` mounts the project it opens
under `/p/<id>/` on its own origin, `<id>` the same for a folder every time (a short hash of its path), so a project's
address is `http://127.0.0.1:<launcher port>/p/<id>/` followed by what this design keeps after it: the query
(`?safe`) and the hash (`#level=...&at=...&z=...&layer=...`, the section and its tab, the selected unit, the camera),
written by `web/src/hash.ts`, which keeps the path as it is. A reload, a bookmark or a copied link opens the same view
while the launcher has that project open; with another project open, or the launcher restarted, the address answers a
page saying the project is not open, with a link to the start screen, and never another project's data. `anora open`
is unchanged: it serves one project at the root of its port, so an address it made still opens the same view while it
serves that port. An address from before the launcher names no project, only its port and view, so it cannot redirect
to "the one project it names": where the launcher now holds that port, its view goes with the project chosen on the
start screen, which says so (Call; docs/SPEC_LAUNCHER.md). The front end reaches its server through `apiUrl`
(`web/src/api.ts`, checked by `npm run check:api`) and Vite builds with a relative `base`, so one build serves both.

Checked by `web/scripts/verify.cjs` (the line's height and parts, and at 1024 and 760 px that no control's words are
cut; the snap; the reader and where its focus goes) and `verify_a11y.cjs` (on a phone, the bar's views, Review with its
sheet open, and one view that opens on a larger screen).

## 9. The course in the rail (PLAN_1_0 0.4 COURSE; decision 1, Rauf, 26 December 2026)

Rauf ruled decision 1 ("widen in stages: a lab and a course in the beta"), and the vision's Move 7 puts the course
inside this rail: its sections (the six, with AI and Settings at its foot) always on screen and in their order, no
course layout. The course adds tabs to two
sections, never a section:

- In a student's project (one `anora course pack` made: it holds `course_sheet.toml`), Test gains **Tasks** after
  Analysis log (the course's sheet, its first sentence that the lecturer sees every try, hidden tests included), and
  Paper gains **Hand in** (the zip, verified first). The Log shows the same sentence beside Hide.
- Call: in every other project, the lecturer's **Course** is a tab of Paper, after Referee rounds: tasks from logged
  tests, the students' sheet, the students' project and Grade. The course is written for others from the logged tests,
  as the paper is, so it sits with the paper. A project shows the student's tabs or the lecturer's, never both.

The tabs are addresses like every tab (`view=tasks`, `view=handin`, `view=course`); in a project they do not belong to,
the view says so in one sentence. On a phone they open on a larger screen, as every editing view does (section 8).
Checked by `web/scripts/verify_course.cjs` (a student's tabs) and `web/scripts/verify_course_lecturer.cjs` (Course,
on the lab: make, task, pack, grade, debrief).

## 10. The Study home (docs/VISION_1_0.md, "Study home")

The vision: "Data opens here once a dataset exists: the frame (source, licence, whether it may travel, checks), each
dataset's health line, the log, stale tests, the chain badge, and 'Back up this folder: git holds the recipes, not the
data'." It is built as a tab of Data, never a section:

- Call: Data's tabs are Home, Datasets (with Browse), Add data and Boundary years, Home first; its address is
  `view=home` and the palette names it "Study home". Data opens on Home, as a section opens on its first tab; a project
  with no dataset keeps opening on Add data, the drop zone (a Home asked for there shows Add data). Old `view=datasets`
  links open Datasets as before.
- Call: Home shows, each read from a route that already says it (`web/src/StudyHome.tsx`; no route added): the frame's
  source (the provider, its version, the publishers named in sources.tsv and how many files are pinned), its licence
  (or that anora.toml records none), whether it may travel (anora.toml's `redistributable`: GADM's never), and its
  checks counted; one health line per dataset (Health.tsx's facts joined); the tests that ran on data changed since,
  each with the datasets it reads; the log's count and its three latest tests with "Open the analysis log" (the Log
  is not copied); the chain badge, its words kept at every width and its panel opening in the flow; the backup line,
  moved here from the Datasets list.
- On a phone Home, like the rest of Data, opens on a larger screen (section 8).

Checked by `web/scripts/verify_data.cjs` (each fact against its route; none stale, then the test a codebook edit made
stale; the log's link; at 720 px nothing scrolls sideways) and `verify_a11y.cjs` (Data's page is now Home).
