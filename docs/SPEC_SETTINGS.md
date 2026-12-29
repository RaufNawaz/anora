# Anora — settings: appearance and your own CSS (design, 11 December 2026)

*From Rauf's request of 11 December 2026: "right now everything is coming as a pop up; there should
be a settings panel you can open to change all the UI styles so people can adjust it accordingly,
and add CSS capability or something in order for people to customize as they want." "Rauf:" marks
what he said; "Call:" marks a choice made for him that he has not yet confirmed. Built after the
left rail (`docs/SPEC_NAVIGATION.md`), which it extends.*

## 1. Intent

Anora is for many researchers, and they will not agree on how it should look. Two layers:

1. **Settings** a person changes with controls, for the common wishes (dark or light, bigger text,
   tighter spacing, panels docked or floating, their own accent colour).
2. **Their own CSS**, for everything else, with the names to write it against documented.

Rauf's "everything is a pop up" is answered by the rail's docked panels as the default; settings
keep the floating cards as a choice for those who want the map behind.

## 2. Goals, non-goals, anti-goals

**Goals**

1. A Settings section at the foot of the rail, under AI.
2. Every control changes the page at once, with no reload, and is remembered.
3. A CSS box whose rules apply as typed.
4. A way back from any mistake: reset, and a safe address that ignores the person's CSS.

**Non-goals**

- Themes shared through a server or a gallery; per-project themes; rearranging the rail; changing
  the map's data palettes (they are checked for colour-blind safety and stay fixed, though a
  person's own CSS can still override a token).

**Anti-goals**

- A person's CSS that hides the Settings section and leaves no way back.
- A setting that makes text fail contrast silently: the accent colour control says when the chosen
  colour is too faint against the surface for text and controls.
- Settings written into the project folder (they are the person's, not the study's; a co-author
  must not inherit them).

## 3. Approaches

| Way | Trade-off |
|---|---|
| **Controls that set the existing design tokens, plus a CSS box (picked)** | The app is already styled through CSS variables in `web/src/tokens.css` (`--accent`, `--fs-*`, `--radius`, `--gap`, `--font`, ...). A setting is a few variables set on the root element, so it costs almost no code and restyles every screen. The CSS box covers the rest. |
| Controls only | Safe, but "customize as they want" is not met: every wish needs a new control. |
| CSS box only | Meets everything for people who write CSS, and nothing for those who do not. |
| Named theme files loaded from a folder | Shareable, but needs file routes and a format; a person can already paste a theme into the box. Later, if asked. |

## 4. The design

**Settings section** (rail foot, a gear, the word "Settings"). Six groups:

| Group | Controls |
|---|---|
| Appearance | Theme: light, dark, match the system. Accent colour: a colour picker with a reset. Text size: small, medium, large. Density: comfortable, compact. Corners: square, rounded. Font: the app's (Geist), the system's, a serif. Motion: on, reduced. |
| Layout | Panels: docked beside the rail (the default) or floating over the map. Rail: labels under icons (the default) or icons only with the word on hover and to screen readers. |
| Basemap | Drawn from: Natural Earth, inside Anora (the default; no network), OpenFreeMap, which contacts tiles.openfreemap.org (tile requests show the area on screen to the tile host), or None: a plain map (a faint graticule, the coast in heavier ink, "Basemap: none" in the map's footer). Not reset by either reset; safe mode uses the bundled one. Added by decision 11 (26 December 2026). Hexagons: Off when the map is drawn in software (the default: on software WebGL they start off and the units are outlines) or Always on; not reset by either reset; safe mode uses the default until it is changed on that page, as the theme (PLAN_1_0 0.3). |
| Network | "What left this machine": the opt-ins (OpenFreeMap, its host, permitted or not by the Basemap choice), Stata and R as programs that "may use the network" when Anora runs them (found here or not), that an R package is installed only after a yes, and the network ledger newest first (time, what, host, size, the action that caused it; 50 shown, all on request), kept in `<settings folder>/logs/ledger.jsonl`, outside every project. Read only. The Basemap choice's grant is also kept by the server (`network.json` in the settings folder), because the page's Content-Security-Policy comes with the page: one grant for every port's page, which a page that loads with another choice follows. Added by decision 11 (26 December 2026). |
| About (updates) | This version; **Check for updates**, which asks the release feed (GitHub's latest release, api.github.com) only when pressed and shows the answer inline: newer or not, the date published, the release page, and how to update (door A: `uv tool uninstall anora`, then the new files as the manual's Install page says; nothing is downloaded or installed; door B, whose sidecar sets `ANORA_DESKTOP=1`, gets the same link and is told to install the new desktop app from it, never the uv command, and no Tauri updater, since signing is not decided, decision 8). **Check by itself**: once a day or off, kept in `updates.json` in the settings folder (not yet asked behaves as off). The one question, Yes or No, shows once in the map's status line on a launch a whole day or more after Anora was first opened, never again after an answer. Each check is a ledger line with its host and answer; each change of the choice a grant line. `ANORA_UPDATE_FEED=off` turns every check off on a computer. Added by decision 15 (27 December 2026; PLAN_1_0 P6). |
| About (licences) | **Show the third-party notices**: this copy's `THIRD_PARTY_NOTICES.txt`, read-only in the page (the desktop app's window has no back button), and **Save the SBOM** (`sbom.cdx.json`); served at `manual/` by anora.server.manual, the desktop app's own copy from its resource folder (`ANORA_NOTICES`, set by its sidecar), else the wheel's; a copy with none says so. PLAN_1_0 0.5, the licence task. |
| Your CSS | A code box (the Monaco editor the Code view already loads, in CSS mode); rules apply as typed, after a short pause. Beside it, a list that can be searched of what to write against: every token with its present value, and the documented class names of the rail, the panels and the sheets. Clicking a name inserts it. |
| Reset and files | Reset appearance; reset layout; clear your CSS; export everything as one file; import such a file. |

- Call: settings are kept in the browser's storage, as the theme and the last layer already are
  (`web/src/theme.ts`, `Data.tsx`); export and import carry them to another computer. (Replaced on 26 December 2026
  by Rauf: Call 6, settings in a file in the settings folder.) The header's
  theme button stays and changes the same setting. (Changed by decision 12: the theme is in Settings and the palette;
  SPEC_NAVIGATION section 8.)
- Call: a setting is applied by writing variables on the root element and one `data-` attribute per
  choice (`data-density="compact"`, `data-panels="floating"`), so a person's CSS can key on them.
- Call: the person's CSS is one `<style>` element placed after the app's own styles, so it wins
  without `!important` for rules of equal weight.

**The way back.**

- Opening the app with `?safe` in the address applies neither the person's CSS nor their settings,
  and shows a line at the top saying so with a link to Settings. The Settings section's own controls
  are styled to stay usable in safe mode.
- The Settings section names that address in words, above the CSS box.
- Each reset asks once, saying what will be lost.

**What is sent nowhere.** CSS can load a picture or a font from another site, which tells that site
the app was opened. Call: the box warns, in one line, when the CSS contains `url(` or `@import`
pointing off the machine; it does not block it (it is the person's own choice on their own machine).

## 5. Constraints

- No change under `src/anora` (until Call 6, which adds the settings file and its route); no new dependency (Monaco is already there; the browser's own colour
  input is the picker).
- The data palettes' tokens (`--data-*`, `--div-*`, `--biv-*`, `--cat-*`) get no control.
- Light and dark each keep their own accent override, or the accent chosen in one fails in the other.
- Keyboard and screen readers as the other sections: labelled controls, changes announced.

## 6. Left to the builder

- The exact sizes behind small / medium / large and compact; the serif stack; the storage key and
  the file's format (versioned, unknown keys ignored).
- Whether the accent's soft and text variants are derived by `color-mix` or computed.
- Checking in a real browser, both themes, at 1440 and 390 px wide: every control changes the page
  and survives a reload; a CSS rule applies; `?safe` ignores both; a CSS rule that hides the rail is
  recoverable through `?safe`; export then import restores the same look.

## 7. Calls for Rauf to check

1. Settings live in the browser, per person, never in the project. **Replaced on 26 December 2026 by Rauf: Call 6.**
2. Docked panels are the default; floating is a setting.
3. The map's data colours get no control (a person's CSS can still change them).
4. Off-machine `url(` and `@import` in a person's CSS are warned about, not blocked.
5. Themes as shareable files in a folder wait.
6. **Settings live in a file, per person, never in the project** (Rauf, 26 December 2026, PLAN_1_0 0.4; replaces
   Call 1). Built as follows.
   - **Where.** `settings.json` in Anora's settings folder (`~/.config/anora`, `~/Library/Application Support/anora`
     or `%APPDATA%\anora`; `ANORA_SETTINGS_DIR` in the tests), beside `user.json`, `recent.json`, `network.json` and
     the logs, outside every project: `{"v": 1, "theme": ..., "accent": {"light", "dark"}, "css": ..., "widths":
     {"<section>": 420 | 720}, "classes": ...}`. One file for every port's page, so the settings survive a port
     change, and a project the launcher opens under `/p/<id>/` shares them with one `anora open` serves.
   - **What.** Everything `web/src/settingsStore.ts` keeps: the Appearance, Layout and Basemap choices (theme,
     accent, text, density, corners, font, motion, panels, rail, basemap source, hexagons), the person's CSS, each
     rail section's panel width (the two snap widths, formerly `anora.panel.<id>`) and how the map's classes are cut
     (formerly `anora.classes`). **Not in the file:** the column drawn on the map (the project's own, in its `build/view.json`: Call 7), the
     view, section, level and camera (in the address), and what a project already keeps in its own folder. The person's other files
     stay as they were: the initials in `user.json`, the network opt-in in `network.json` (the page's
     Content-Security-Policy needs it on the server), the AI connection in `ai.json` and its key in the OS keychain
     (SPEC_WORKBENCH Call 17).
   - **The route.** `GET /api/settings` answers `{"settings": what the file holds, "stored": bool}`; `PUT
     /api/settings` takes the fields to change, merges them into the file (so a page on another port keeps its own
     changes to the other fields), and writes it whole through a temporary file. Each field is checked against the
     values the page offers (`anora.userconf.PAGE_CHOICES`, which a test holds equal to `CHOICES` and
     `CLASS_METHODS`); unknown fields are dropped; a known field with a value it cannot take is a 422 in one sentence;
     a hand-edited file is read for its valid fields. Served by a project's app and the launcher's alike; the write
     guard applies, and a project opened read-only still takes it (it writes the settings folder, never the project).
   - **The browser's copy.** `anora.settings` in the browser's storage is now only the first paint's copy, so
     `index.html` paints the person's look before any request; the file is read as the page loads and is the
     settings of record (a change made before it answers is kept over it). The copy is marked once the file holds
     what it holds. A browser whose copy is unmarked holds settings an older Anora kept (`anora.settings`,
     `anora.theme`, `anora.panel.<id>`, `anora.classes`): at its next load they are moved into the file under the
     file's own fields (a field the file already names, or a panel's width for a section it names, keeps the file's
     value; the others are written), and the old keys are removed only once the file has taken them. On a port the
     browser has not seen, the first paint is the app's own look until the file answers.
   - **A change the file does not take** is said in a toast with the server's sentence (after a restart: "reload the
     page if Anora restarted"). It stays in the browser (`anora.settings.unsent`) and is sent again with the next
     change or at the next load, over the file's value, unless the server refused the value itself (a 422), which is
     not sent again. A `settings.json` that is there but cannot be read as one JSON object is refused a change, never
     overwritten; one saved with a byte-order mark (Notepad) is read. The person's CSS is kept up to 200,000
     characters (`MAX_CSS`, the same on the page and the server): longer CSS typed is neither saved nor applied, and an
     import holding it is refused, each in one sentence.
   - **Safe mode** keeps its meaning: `?safe` shows the app's own settings (the system's theme, hexagons at their
     default); loading it never writes the file (no move from the browser either); a choice made on that page is an
     explicit change and is written, carrying with it the move of an unmarked browser copy, the theme and the
     hexagons then applying to that page as before.
   - **Export and import** carry the same object, now with the widths and the classes.
   - Checked by `tests/unit/test_settings_file.py` and `web/scripts/verify_settings_file.cjs` (an older browser's
     settings moved into the file, at a normal load and with the first choice under `?safe`, under the file's fields
     when it is there; a refused change said and sent again; a refused move keeping the old keys; an import with CSS
     over the limit refused; a theme set on one port shown on another, on the launcher's start screen and in a
     project it mounts; `?safe`).
7. **The column drawn on the map is the project's** (Rauf, 26 and 27 December 2026). Asked on 26 December whether
   it should go into the settings file keyed by project, into the project's own unshared state, or stay as it was
   (one key per origin, `anora.layer`, lost on a port change under `anora open` and shared by every project under the
   launcher, where a column another project named was not found and none was drawn), Rauf ruled on 27 December: kept
   per project. Built as follows.
   - **Where.** `build/view.json` in the project, `{"v": 1, "layer": {"key", "column"} or null}`: `build/` is never
     tracked (the project's `.gitignore`), so it is the project's unshared state, never the log and never git; a
     co-author's copy opens on its own column. Not in `settings.json`, which is the person's for every project.
   - **The route** (`src/anora/server/view_routes.py`). `GET /api/view` answers `{"layer", "stored"}`: the column
     the file names when the project still has it (a dataset with a layer and that column), else null. `PUT /api/view`
     takes `{"layer": ...}`, drops a column the project does not have (null is stored) and any other field, and writes
     the file whole through a temporary file; behind the write guard, and refused (409) in a project a newer Anora
     saved. A bare frame folder keeps none (404).
   - **The page** (`useDataLayer` in `web/src/Data.tsx`). A project opens on the column it keeps, on any port and
     under the launcher; a link that names a column (or none) wins, as does a choice made before the answer. Choosing
     a column writes it. The browser's old `anora.layer` is moved once: the first project opened that keeps no view
     takes it when it has that column, and the key is then removed; a project without the column keeps none from it
     (its file then says none, so it is asked once) and the key stays for the project it was set on.
   - Checked by `tests/unit/test_view_route.py` and the last step of `web/scripts/verify_settings_file.cjs` (a column
     drawn on one port drawn by the same project under the launcher; two projects there keeping their own; the old
     key moved into a project that has its column and removed, left alone by one that has not).
