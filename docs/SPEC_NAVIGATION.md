# Anora — navigation: a left rail in the order of a study (design, 11 December 2026)

*From Rauf's request of 11 December 2026 ("make the UI more usable; right now everything is hidden
under conjectures") and his choice that day. "Rauf:" marks what he said or chose; "Call:" marks a
choice made for him that he has not yet confirmed. Read from the running app and `web/src/App.tsx`
at commit bb91306. To be planned and built only after the workbench branches are merged
(`docs/PLAN_WORKBENCH_CONTRACT.md`): three of them edit `App.tsx`.*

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
| Figures | the tests' regression table and coefficient plot, a correlation table (added 12 Dec) | new |
| Code | the editor, the formula box, notes | the workbench's Code view |
| Paper | Paper outputs, Referee rounds | Conjectures → Paper, Rounds |
| AI | the AI panel (at the foot of the rail, apart) | the workbench's AI panel |

- Call: the order is the order of a study: Data, Explore, Plan, Test, Code, Paper.
- Rauf, 12 December 2026, asked for "a visualization tab to view things" (with a correlation table
  figure and regression tables on screen). It is a section of its own, **Figures**, after Test and
  before Code: its tables and plots are made from the tests run under Test, and a reader looks at them
  before writing the paper. It shares the conjectures sheet like Explore, Plan, Test and Paper. Design:
  `docs/superpowers/specs/2026-12-12-visualize-design.md`. The order is now Data, Explore, Plan, Test,
  Figures, Code, Paper.
- One section is open at a time. Clicking the open section's item closes it, leaving the map whole.
- The header keeps the title, the facts, the checks chip, search and the theme. Its "Add data" and
  "Conjectures" buttons go.
- Call: marks on the rail, so state is seen without opening: the number of tests on Test; a lock on
  Plan while outcomes are blinded; a dot on Data while a dataset has matches to decide or a check
  FAILed; a dot on AI while one is connected.

**The panel.** The open section docks beside the rail, with the map to its right.

- Its right edge drags to resize; the width is remembered per section. Call: defaults are today's
  420 px for Data and 720 px for the others; Code opens at 60% of the window and has a button that
  gives it the whole width and one that brings the map back.
- A section's own tabs (Test's four, Paper's two, Data's three) sit at the top of its panel, as the
  Conjectures tabs do today.
- A tab that cannot be used yet is still shown, and says why in words beside it, not only by being
  grey: "Result: run a test first." A section with nothing to work on says where to go and links
  there: Explore with no data, "No dataset yet. Add one in Data."
- Call: with no dataset in the project, the app opens on Data.

**Nothing typed is lost.** Switching sections keeps each section's state: the conjecture form, the
plan draft, the open editor tabs and their unsaved text, the AI conversation.

**Links.** The address keeps the open section and its tab. A link made by today's app (its `view=`
values) opens the same view in its new place.

**Command palette.** Every section and tab is an entry; today's "Conjectures" group is regrouped
under the sections' names.

**Narrow screens** (below 720 px, where sheets already rise from the bottom): the rail becomes a
bar of the same seven items along the bottom edge, and a section opens as the bottom sheet does
today, at its three heights.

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

1. The order: Data, Explore, Plan, Test, Code, Paper, with AI apart at the foot (Figures added after
   Test on Rauf's request of 12 December).
2. Referee rounds live under Paper; the log lives under Test.
3. The header's "Add data" and "Conjectures" buttons go; the checks chip stays in the header.
4. One section open at a time; Code can take the whole width.
5. The app opens on Data when the project has no dataset.
6. Marks on the rail: the count of tests, the blinding lock, the dots on Data and AI.
