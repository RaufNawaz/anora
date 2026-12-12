# Figures: one place to see and export what the project shows (12 Dec 2026)

Rauf's items #10-#14: something to visualize things in the site, a correlation table figure, a
visualization tab, regression tables on screen, more chart types.

**Intent.** Most of the numbers already exist: Explore draws histograms, scatters, Lorenz curves,
box plots by province or district and a shaded correlation matrix; Paper writes regression tables,
a coefficient plot and per-test correlation tables as LaTeX, Markdown, Word and CSV. What is missing
is a place that shows them as figures, a journal-style table on screen, and a correlation table of
any chosen variables that exports like the paper's tables.

**Where it sits.** A new rail section, **Figures**, after Test and before Code: Data, Explore,
Plan, Test, Figures, Code, Paper. Its tables and plots are made from the tests the reader has run
(and from the data), so it follows Test; it comes before Paper because a reader looks at a table
before writing it up. "Figures" rather than "Visualize": a short noun like its neighbours, and the
word a paper uses for what it holds (its tooltip says "visualize": tables and charts). It shares the
conjectures sheet (host "cj") like Explore, Plan, Test and Paper, so it reads the same log.

**What each piece shows.**
- Regression table: the chosen tests through `anora.paper.tables.build` (the Paper table, unchanged),
  fetched as JSON (`/api/paper/table?format=json`) and drawn as a booktabs table: coefficients, SEs in
  parentheses (or 95% intervals), the expected sign, headline and BH p, N, R², the model rows and the
  notes. Stars only when ticked, off by default, as in Paper. Downloads: LaTeX, Markdown, Word, CSV.
- Coefficient plot: Paper's SVG of the same tests, shown inline; SVG and CSV downloads.
- Correlation table: several variables at one level, Pearson's r or Spearman's rho
  (`anora.analysis.explore.correlations`, unchanged), as a lower-triangle table with cells shaded on
  Explore's diverging palette; above the diagonal each pair's N when the counts differ, else one N in
  the notes. Explore's wording: descriptive only, no p-values, because neighbouring units are not
  independent. `/api/explore/correlations?format=md|tex|docx|csv|json` writes it with the paper's
  writers (`anora.paper.corrtable`); blinding already guards that path by its keys.
- Explore gains a ranking: the top and bottom N units of the variable shown, as horizontal bars
  (from `/api/explore/rows`, sorted, so no new route). The box plot by province or district already
  exists (Explore's "Within each group") and is left as it is.

**From what modelsummary, fixest and GeoDa users ask for.** A bare LaTeX `tabular` (`bare=1`) to
`\input` inside one's own float, no preamble to clash, title and notes as comments. "Controls: Yes/No"
(`brief=1`) in place of the controls' coefficients, named in the notes (fixed effects already have a
row). Decimals are already fixed: 3 for estimates and R², 4 for p, exponent form only below 0.001 or
from 1e5. Spatial lag and Durbin impacts (total, direct, indirect, delta-method SEs) are computed by
`anora.analysis.more.lag_of` but not printed in Paper's spatial table: a follow-up, no new estimator.
Everything shown here downloads; Explore's ranking and by-group summary get a CSV too.

**Left out.** No change to how tests are run or logged. No new chart library. No p-values or stars
on correlations. No saved figure gallery or figure captions kept between visits; no maps here (the
map has its own figure sheet). Sumstats, quantile, spatial and checks tables stay in Paper only.
