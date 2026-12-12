# Paper section: one flow, a LaTeX main file, an export for submission (12 December 2026)

Rauf's items #1 "streamline paper tab, useful nhi", #2 "latex long form text", #9 "some submission pipeline".

## Audit: why the Paper section is not useful (pak-ocha, three logged tests)

- Nothing is on screen until a button is pressed: the table and the methods paragraph, the two things a paper needs, are hidden behind eye buttons.
- Nine parts of equal weight (table, plot, sumstats, correlations, quantiles, spatial, checks, appendix, methods, numbers) and about 35 buttons, with no order and no first step.
- The preview and download buttons share labels ("LaTeX", "Markdown"), told apart only by their icons.
- Four table options (SE or CI, stars, exp(b)) come before the reader has seen a table.
- With the default choice (every test) four parts are disabled ("choose exactly one test"): dead weight in the main path.
- There is nowhere to write the paper. Each output is a fragment to download and paste into an editor somewhere else, so nothing checks that the text's numbers are still the log's.
- numbers.tex, the part that keeps the text and the log in step, is download-only: its macro names are never shown.
- No PDF: nothing shows how the pieces look together.
- The replication package is a separate sheet (palette, or the log's button) and its paper/ folder holds no table.

## Intent

The section answers "what do I hand a journal?" top to bottom, and every output stays one fold away.

## The flow

1. **Tests to report**: the checklist as before. The table options are folded under "Table options".
2. **Table and methods**: the regression table and the methods paragraph rendered on screen at once (Markdown reader already in Paper.tsx), with their downloads.
3. **Write the paper**: `code/paper/main.tex`, started from a template (title, abstract, sections, `\input{numbers}`, `\input{methods}`, `\input{table}`, `\input{appendix}`, bibliography stub) and edited in the Code view (its Monaco editor, save and conflict check, `anora.workbench.files`). code/ is the only folder the Code view writes, and where notes already live. The macros of the chosen tests are listed here to copy. "Build the PDF" writes main.tex and the generated inputs into build/paper/ and runs latexmk, else pdflatex (twice), else tectonic, found on the PATH (`anora.external.find_tex`, like find_stata). The PDF shows in the section. Without TeX it says so and names what was looked for; the export still holds every .tex file.
4. **Export for submission**: one button, POST /api/export with the chosen tests. It builds the replication package (anora.export, unchanged otherwise) whose paper/ now also holds main.tex and the other files of code/paper/, table.tex and coefplot.svg of the chosen tests, beside numbers.tex/.csv, methods.tex and appendix.tex. Then code/ (Stata, R, Python), MANIFEST.sha256 and a README section "Rebuilding the paper". It is offered as a zip.

"More outputs" (one fold): coefficient plot, summary statistics, correlations, quantile and spatial models, checks, appendix, numbers, as before.

## Blinding

Paper outputs are read from the log, and a test of a blinded outcome is refused once blinding is on. A test logged before `blind = true` was set still reaches table.tex, methods and numbers.tex, which are its logged numbers. So everything that can carry more than the log is refused while the plan blinds anything (`prereg.state(root)["blinded"]`):
- The package: data/layers/*.csv holds every column, each generated script carries its data inline, and the workbench tables hold everything at the unit. `anora.export.plan` refuses it for the page (400 with the reason), the CLI and `p.export` alike, as data.csv is refused already. GET /api/export/<name>.zip refuses (403) a zip made before blinding was switched on.
- The PDF: main.tex can `\input` any file of the project (../exports/<ts>/data/layers/<outcome>.csv). `manuscript.build_pdf` raises Blinded and both PDF routes answer 403. TeX also runs without shell escape and with openin_any/openout_any = p.

## Against the submission guidance (AEA Data Editor, DIME, Gentzkow-Shapiro, Banerjee et al. 2020)

- Tables and numbers are files that main.tex reads by relative `\input`, written again on every build and export, so a git sync (Overleaf) picks up a rerun.
- The package README already follows the AEA template: each source with its publisher, URL, licence and SHA-256, software versions, relative paths. A dataset or boundary file whose licence forbids redistribution is described, not shipped, with how to fetch and check it.
- The populated pre-analysis plan already exists: plan_report.tex (each planned test beside what was run, the deviations, BH within the plan and across the log) goes into paper/ with a plan, and the template has a commented `\input{plan_report}`.

## Left out

- Journal-specific formatting, class files and submission portals.
- SVG to PDF conversion of the coefficient plot (pdflatex cannot read SVG; the template says so).
- An in-page LaTeX editor of its own, and live preview while typing.
- Remembering the chosen tests across reloads; the CLI and `p.export` still use every test shown.
- A download script for sources that may not be redistributed (the README gives the URL and the hash), and a BibTeX file of the data citations.
- Marking each planned test "done / modified / dropped" in those words; plan_report gives "run as planned" and "deviating runs".
