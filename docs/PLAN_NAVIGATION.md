# Anora — navigation: the plan for building the left rail (11 December 2026)

*Builds `docs/SPEC_NAVIGATION.md` (approved by Rauf on 11 December 2026), with two later rulings of his
that day: the open section is a docked column beside the map, not a card over it; and the rail is one
data-driven list on the tokens, with stable class names, so a Settings section (built by someone else
next) is one entry plus its component and a user's CSS can restyle the rail.*

## Layout

```
header.top        title, facts, checks chip, search, theme  (Add data, Conjectures, Code buttons gone)
div.toolbar       levels, find, data on the map, copy link, figure  (full width, as today)
div.workspace     nav.rail | div.section-panel (one open, resizable) | main.stage (the map)
```

The toolbar stays full width above the rail: tried first inside the map's column, it wrapped to three
rows at 1440 px with a panel open and took the map's height. (Changed by decision 12: the header and the toolbar are
one 44 px line whose start is the rail's head, and the theme button is gone; SPEC_NAVIGATION section 8.)

- Wide (720 px and up): three columns side by side. The map's container shrinks when the panel opens,
  closes or is dragged; MapLibre's own ResizeObserver (`trackResize`, on by default) resizes the map and
  keeps its centre, so no explicit `resize()` call is needed (checked in the browser, not assumed).
- Code's "Whole width" lays the panel over the map (the map is kept, `visibility: hidden`, so it is
  never resized to nothing); "Show the map" brings the three columns back.
- Narrow (below 720 px): the rail is a bar along the bottom edge; the panel is the bottom sheet of today
  (`.dock` with `.dock-peek/half/full`, the drag in Panels.tsx), above the bar.
- The checks, export and figure sheets stay small transient overlays over the map's left edge (inside
  `.stage`, as today); opening a section closes them, as opening a sheet did. The unit card stays on
  the right.

## Files

| File | Responsibility |
|---|---|
| `web/src/Rail.tsx` (new) | `Rail`: the nav (roving focus, arrow keys, marks) and the panel shell (one host per mounted section, kept mounted while hidden; the resize handle; width per section in localStorage; focus to the heading on open, back to the item on close). Types `RailSection`, `RailTab`. |
| `web/src/rail.css` (new) | The rail, its items and marks, the docked panel and its handle, the narrow bar. Tokens only; the class names users may write CSS against are listed at its top. |
| `web/src/tokens.css` | New tokens: `--rail-*`, `--panel-*`, `--map-min-w`. |
| `web/src/App.tsx` | One `section` state and a tab per section in place of `dataOpen`, `cjOpen`, `codeOpen`, `aiOpen`; the sections list (the one place a section is added); marks (tests, blinding, dataset to decide, AI connected); address `view=`; palette entries per section and tab; header buttons removed. |
| `web/src/hash.ts` | `view=` field: the open section's tab (or the section, where it has no tabs). |
| `web/src/Conjecture.tsx` | The view is App's (props `view`, `views`, `tabs`, `onView`); one kept-mounted pane per section, so Explore's choices and the plan draft survive; "says why" beside a disabled tab; "No dataset yet. Add one in Data." in Explore and New test. |
| `web/src/Data.tsx` | Three tabs (Datasets, Add data, Boundary years): the start step split into the list and the file drop; reports its tab for the address. |
| `web/src/Code.tsx`, `Ai.tsx` | Code: a head slot for the whole-width button. AI: reports whether one is connected (the rail's dot). |
| `app.css`, `conjecture.css`, `code.css`, `data.css` | The old header buttons' and the old docks' widths removed. |

## Choices the spec left open

- Sections stay mounted once first opened, hidden while another is open (nothing typed is lost, nothing
  fetched before it is wanted). Explore, Plan, Test and Paper share one ConjectureSheet (one fetch of the
  variables and the log), with one pane per section kept mounted.
- Address: `view=<tab>`; tabs: `datasets`, `add`, `boundary`, `explore`, `plan`, `test`, `result`,
  `curve`, `log`, `code`, `paper`, `rounds`, `ai`. Today's app writes no `view=`; a link without it
  opens the map as before, with no section open (or Data when the project has no dataset). Opening and
  closing a section rewrites the current history entry; it is not a step of Back.
- Widths: Data 420 px, Code 60vw, others 720 px; clamped between `--panel-min-w` and what leaves
  `--map-min-w` of map; the handle drags or takes the arrow keys (16 px a press).
- Marks: Test the log's count (`GET /api/analyses`), Plan a lock while `state.blinded` is non-empty
  (`GET /api/plan`), Data a dot while a dataset has keys to decide or FAILed a check, AI a dot while
  connected (`GET /api/ai`). Read once at load, then from the views as they change.

## Tasks, in order, each checked before the next

1. Tokens, `rail.css`, `Rail.tsx`. Check: `npm run typecheck`.
2. App: the sections list, state, address, palette, Esc; header buttons and their CSS removed.
   Conjecture, Data, Code, AI props. Check: typecheck, `check:classes`, `build`.
3. Browser (Playwright MCP, http://127.0.0.1:8751/, `web/dist` rebuilt), at 1440, 1024 and 390 px, light
   and dark: every item opens and closes its section; every tab opens; marks; the statement and an
   unsaved Code edit survive a switch; a link in today's format and one with `view=`; the "why" and the
   empty-section wording; Tab, arrows, focus on open and close; the map resizes; no console errors.
4. `docs/ROADMAP.md` ("Where things live"). Commits in the repository's style.

## Not done here

- The Settings section (another engineer, next).
- `web/scripts/verify_*.cjs` clicked the old `.data-open` / `.cj-open` buttons and the eight `.cj-view`
  tabs. Since 11 December they reach each view through the rail (`.rail-item[data-section=…]`, an
  `openSection` helper that does not close a section the address already opened) and the section's own
  tabs, and name the sheets by their host (`[data-host=cj]`, `[data-host=data]`); `verify.cjs` closes the
  Data section a project with no dataset opens on, and leaves the hidden section panel out of its `.dock`
  and sheet selectors. The scripts that write into a project need a throwaway copy and its own server.
