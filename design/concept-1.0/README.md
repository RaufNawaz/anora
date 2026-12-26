# Anora 1.0 — design concept board (26 December 2026)

*Made with docs/VISION_1_0.md (Move 8, "Screens"). A picture of the direction the vision proposes, not a
decision: the identity ("Sheet": paper, ink, pencil blue, an ochre seal; Source Serif 4 beside Geist; a
seven-cell mark) is decision 12 in the vision, and Rauf has not ruled on it.*

Open `index.html` in a browser. It is one file with no external requests: inline CSS and SVG, the fonts embedded
as base64 woff2 (Geist, Geist Mono and Source Serif 4, all SIL OFL), and about ten lines of script for the
Light / Dark toggle. Eight artboards at 1440 wide:

| Artboard | Shows |
|---|---|
| 1a First run | three questions once (initials, theme, updates "only when I ask"); the path through the sample |
| 1b The shelf | open the sample, new study, open a folder, verify a package; recent studies drawn from their own outlines; "what left this computer this session" |
| 2 New study | where, the question, boundaries (which files may travel), hexagons, build, with the seven real frame checks |
| 3 Study home | the rail, the map as the canvas, the study's spine (frame, data, plan, test, code, paper, package) |
| 4 Data desk | the catalog, a file's keys, the parent mapping with one Enter per row, unmatched rows listed |
| 5 Result plate | headline, inference ladder, checks as a verdict strip, "Read with care", next checks by published rule, the receipt |
| 6 Paper | table composer, methods paragraph, Ready to submit |
| 7 Identity | the mark, both palettes with measured contrast, type scale, the map's data palettes, voice before and after |

`shots/` holds each artboard in the light theme (and two in dark), rendered at deviceScaleFactor 1.

Everything in it is made up: Varenia, Lowmark, every place name, number, hash, person (nk, sk) and date in 2027
and 2028. Source names (OCHA COD-AB, GADM, WorldPop, VIIRS, geoBoundaries) show where the real product fetches.

## Rebuilding

`build/` has the sources: `gen_geo.py` (the made-up country and its data, written to `geo.json`), `template.html`
(the markup), `build.py` (fills the template with the SVG, the contrast ratios and the fonts, writes
`../index.html`), `shoot.js` (renders `../shots/` with Playwright and reports overflow and outbound requests).

Fonts are not committed. Build the front end first (`npm run build` in `web/`; Geist is read from `web/dist`),
then put the npm packages `@fontsource-variable/geist-mono@6.0.0` and `@fontsource-variable/source-serif-4@6.0.0`
under `design/concept-1.0/fonts/` as `fontsource-variable-geist-mono-6.0.0/package/...` and
`fontsource-variable-source-serif-4-6.0.0/package/...` (`npm pack` and untar). Then:

```
cd design/concept-1.0/build
python build.py      # numpy, scipy and shapely: the .venv with the geo extra has them
node shoot.js        # needs Playwright
```
