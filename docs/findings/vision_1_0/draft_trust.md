# Anora 1.0 and after: trust as the product (draft, 26 December 2026)

*One of four drafts for a blue-sky vision after docs/VISION.md (2 December 2026). This one takes verifiability as the lens: what Anora's log, seals, parity and generated code make possible, and how a 1.0 makes them visible to researchers, co-authors, referees, data editors and students. Read from the code at commit 953658c, the five audits of 26 December 2026, and the demo project. Sizes: S days, M 1-3 weeks, L 1-2 months, XL a quarter or more; they are judgement, not measurement. "Rauf:" marks his decisions; "Call:" marks a choice made for him that he has not confirmed.*

## 1. The product in one paragraph

Anora 1.0 is the tool whose results come with their own evidence. Every number it reports carries a receipt: when the hypothesis and its sign were written down, whether it was planned or exploratory, how many other tests share its Benjamini-Hochberg family, whether Stata, R and Python reproduced it on this machine and with which versions, and whether the log line that holds it has been recorded somewhere outside the computer. The receipt also says what it does not show. Co-authors merge their logs without breaking the chain. A replication package is a thing a referee opens in any browser, with nothing installed, and watches check itself. The paper carries the log's last hash, so the published PDF is the anchor. Students learn from their own logs that every try counts. All of this runs on the researcher's machine, with no Anora server; what leaves is what she exports, and a 64-character hash when she chooses to record one.

## 2. Who it is for

| When | Who | What they need from trust |
|---|---|---|
| 0.1 (spring 2027) | Rauf and one collaborator (Rauf, 26 Nov: "one collaborator first") | Two logs that merge; a review sheet after each pull; ids that name them, not "claude" |
| 0.5 (autumn 2027) | A lab or one course, 5-30 people | A package each student hands in and the instructor grades without running their code; shared lab machines that keep one user out of another's project |
| 1.0 (Q1 2028) | Applied researchers who must hand a package to a journal's data editor: spatial development and political economy first, South Asia as home ground | A package that passes the data editor's checks before it is sent; a paper whose every number traces to a log line |
| Never installing Anora | Referees, data editors, replicators (the Institute for Replication's games) | A package that verifies in a browser or with `python verify_package.py`, standard library only |

The 11 December specs speak of "many researchers" (SPEC_WORKBENCH §1); this draft keeps "one collaborator" fixed until 0.1 ships and asks Rauf to rule on the rest.

## 3. The big moves

### Move 1. The receipt: a verified result has a fixed shape

**What changes.** Every logged test gets a receipt: six lines, always in the same order, each a fact with a link to the check that proves it, and one line of what it does not show. It sits under the headline of the result card, as the first column of the Log, in a compact form beside every coefficient in Paper, and in the package.

```
Receipt for rauf-3                                              log line 9 of 14
  Stated   sign + and conjecture written before the run          26 Dec 2026 10:02
  Plan     planned (p2 of plan sealed at line 6, hash 41c0…)     or: exploratory / pre-seal
  Family   1 of 6 distinct hypotheses; BH-adjusted p 0.048       14 tests tried, 2 hidden
  Rerun    Stata 19.5 MP  R 4.6.1  Python 3.12.3: agree to 1e-6  this machine, 26 Dec
  Anchor   line 12 recorded in commit 3f2a9c1 (pushed to origin) 2 lines since
  Data     dataId e34277…; 214 of 216 keys exact, 2 confirmed by rauf, 0 guessed
  Not shown: that the design identifies an effect; that the source data are right; that the
  hypothesis was not formed after looking elsewhere. These are associations among districts.
```

Each line is met (ink), not yet (grey, with the one action that meets it: "Run in Stata", "Record the hash"), or cannot be met (with the reason: "Stata not found; looked in 4 places"). Colour is kept for a failed check: a broken chain, a rerun that disagrees.

Under the receipt, three engine changes:
- **Reruns enter the chain.** Today a rerun is `analyses/runs/<id>_<lang>.json`, outside the hash chain, and it records the program's absolute path (`"program": "/tmp/.../venv/bin/python3"` in the demo). That file ships in the package as `results/runs/`, so a package from Rauf's Mac carries `/Users/<login>/...`. The change: each rerun also appends a `rerun` event (`of`, `lang`, the program's version string from `about` in Stata, `R.version.string` in R and `sys.version` in Python, `worst`, `tol`, the SHA-256 of the script as run, `ok`), and the JSON records the version, not the path. S.
- **Versions in the log.** The header line and each test record Anora's version and the lock's hash, so a receipt can say which build produced a number. S.
- **One rule for when a p-value is shown.** The UI audit found the headline withholding p at 3 residual degrees of freedom while the specification checks on the same five units print Breusch-Pagan p 0.3186 and permutation p 0.7711. The checks are on-demand, so their rule can change without touching the logged run: each check either applies the headline's rule or prints, beside its p, why it does not ("a permutation p needs no residual degrees of freedom"). S.

**Why.** The trust machinery is deep and nearly invisible: the Log (ui_shots/log.png) shows it as one grey sentence ("Hash chain intact. Its last hash d63895f91f5bb41c… proves nothing until…"). The receipt gives it one shape everywhere.

**Two fixes the receipt depends on.**
- **Ids.** `author.py` slugs `git config user.name`, so the demo's test is `#claude-1` and Rauf's would be `#rauf-nawaz-1`; the id heads every paper table column. First run asks once for initials (two to eight letters, stored in the user's settings folder and in the project's `anora.toml` per author), and shows them in every id. Existing ids never change; they are in the chain. S.
- **"0 distinct hypotheses" next to "1 test".** A test without a p joins no BH family. The Log and the table note say so in those words. S.

**Size.** M for the receipt across result card, Log, Paper and package.

### Move 2. Anchors: the hash leaves the machine, nothing else does

**What changes.** `NOT_ANCHORED` already tells the truth: an intact chain "proves nothing until its last hash is recorded outside this machine". 1.0 turns that sentence into a short ladder of ways to record it, each one chosen by the researcher, each one recorded back into the log as an `anchored` event (`at` the line's hash, `where`, `ref`, `ts`). The header carries a chain badge: "Log 14 lines · anchored at line 12 · 2 since".

| Anchor | What leaves the machine | Who does it | Checked later by | Size |
|---|---|---|---|---|
| Git commit, pushed | The commit (the log is a tracked file) to the researcher's own remote | Researcher; Anora offers "Commit and record" when the folder is a git repository | `anora log verify --anchor` against `git show REF:analyses/log.jsonl` | S |
| E-mail | The hash, in a message the researcher's own mail program sends (a `mailto:` link with subject "Anora log anchor, <project>, line 12") | Researcher, to a co-author or herself | The anchor pasted back | S |
| The plan registry | The plan export for OSF, which already prints the seal's hash; the researcher uploads it and pastes the registration URL back | Researcher | OSF's own timestamp | S |
| The paper | The hash printed in the methods paragraph and `numbers.tex` (`\anoraLogHash`, `\anoraLogLines`) | The paper itself, at submission and at publication | Anyone with the PDF and the package | S |
| A public timestamp | The 32-byte hash only, to an RFC 3161 time-stamp authority or an OpenTimestamps calendar; the signed token is kept in `analyses/anchors/` | Researcher, behind its own network grant, off by default | `openssl ts -verify` (RFC 3161), offline once the authority's certificate is kept | M |

Call: the first four ship in 0.1; the public timestamp waits for Rauf (section 5), because it contacts a third-party host. It sends no data, only a hash, but "nothing leaves unless granted" means it is granted, named and disclosed in "what leaves this machine", like the AI providers.

**Why.** "Every test is counted" is only as strong as the anchor, and today the anchor is a CLI flag. An unanchored seal could have been rewritten the same afternoon; the Plan view says so (`prereg.SEES`) and offers no remedy.

**The ambitious part: the paper anchors its own log.** When the methods paragraph is built (`paper/`), it ends with one sentence: "The analysis log has 14 lines; its last hash is d63895f9…; the replication package verifies it." A journal PDF is the most public, durable, independently dated record an economist produces; once it carries the hash, any later edit to the log is detectable by anyone holding both. A revision prints a new hash, and the earlier one still verifies with `--anchor`, so the paper's revisions become a history of anchors.

### Move 3. Co-authors merge: the chain becomes a graph

**What changes.** The open decision since 2 December (VISION "Tensions") gets a recommendation: **a merge line with two parents.** Re-chaining one side changes every hash on that side, so an anchor recorded from that branch (a commit, an e-mail, a hash in a working paper) stops verifying. That defeats move 2. A two-parent merge keeps every hash ever written.

The format (log v3, only when a merge exists):

```
...common prefix...                                   lines 1-8, unchanged
{"type":"test","id":"rauf-4",...,"prev":H8,...}       ours, unchanged
{"type":"test","id":"sara-1",...,"prev":H8,...}       theirs, unchanged (prev still points at H8)
{"type":"merge","parents":[H_ours,H_theirs],"prev":H_theirs,"by":"rauf",
 "bh":{"before":{"ours":4,"theirs":2},"after":6},"aliases":{},"ts":...,"hash":...}
```

- **Verify.** `verify_log.py` v3 accepts a line whose `prev` is any earlier line's hash only when a later merge line names both heads, and requires exactly one head at the end. File order is a topological order, so verification stays one pass and standard library only (about 40 more lines). A log with no merge line is still written with `"v":2` and still verifies with every `verify_log.py` already shipped in old packages.
- **A git merge driver** for `analyses/log.jsonl` (`.gitattributes` line plus `anora log merge %O %A %B`): it keeps the common prefix, appends ours then theirs unchanged, and writes the merge line. It refuses, with one sentence, when either side rewrote the prefix (`review.py` already detects this), or when both sides sealed or amended a plan ("two seals cannot both hold: amend after the merge, with a reason").
- **Same author on two machines.** Ids are `<author>-<n>`, so Rauf on a laptop and a desktop can both write `rauf-7`. The driver does not rename (that would change hashes); the merge line records an alias (`"aliases":{"rauf-7@a1b2c3d4":"rauf-7b"}`), and every view, table and macro shows the alias.
- **BH after the merge.** Merging adds hypotheses to the family, so adjusted p-values move after the fact (VISION names this). The merge line records the family sizes, and the review sheet lists every adjusted p that moved: "rauf-3: BH-adjusted p 0.031 before the merge, 0.048 after; 2 tests by sara joined the family."
- **The review sheet becomes the landing page after a pull.** `anora review --git ORIG_HEAD` exists; the app opens it on the first launch after the log grew from outside, with the receipts of the new tests and the match verdicts others decided (`by` is recorded).
- **A lock file** for log writes (`analyses/.log.lock`), because `_WRITE` is a thread lock and the code's own comment says a script and the server writing at once could fork the chain. A fork is now repairable by the merge driver, but should not happen. S.

**Size.** M after the decision (driver, verifier, alias view, BH note, review landing).

### Move 4. The package is the product's second face

**What changes.** The replication package becomes a first-class object, with its own view inside the app and its own life outside it.

- **Pre-flight on build.** Building the package runs `anora verify` on it before it is offered, in the languages found on this machine, and shows the referee's report first: which AEA README sections say "not recorded", which sources are not included and why (GADM: fetched by the package, never shipped), which tests were rerun and which were not. The researcher sees what the data editor will see before she sends it. S-M.
- **A verifier that needs no Anora.** `verify_log.py` already ships in every package, standard library only. Add `verify_package.py` beside it, same rule: the manifest (as `sha256sum -c` does), the chain, the plan's hash against its seal, and, when `stata`, `Rscript` or `python` with statsmodels is on PATH, each script rerun and compared at 1e-6. It is `export/verify.py` with the Anora imports removed. M.
- **The package opens in a browser and checks itself.** `index.html` at the package root: one offline file, no network request, no framework. It embeds a copy of `results/log.jsonl` and shows each visible test with its receipt (hidden tests struck through, never gone), the plan with planned against run, the "what was tried" appendix, and the chain check computed in the page with the browser's SHA-256 (`crypto.subtle.digest`). Dropping the package folder or zip onto the page checks every file against `MANIFEST.sha256` and checks that the embedded log is byte-equal to `results/log.jsonl`. Whether `crypto.subtle` is available on `file://` in Safari, Firefox and Chromium is to be measured; the fallback is a 150-line SHA-256 in the page. It shows only what the package already contains, so no new data leaves. M.
- **A Verify screen in the app.** Drop a zip, see each check PASS, FAIL, WARN or SKIP with what was found, and each script's estimates beside the log's. `anora verify` exists; it has no screen. S-M.
- **A sample package.** A Testland package built by the release process, bundled, opened from the start screen: "See what a referee sees." Testland needs enough units for a full result card (the UI audit's problem 2: five districts give no p-values), so the sample project gets a 60-unit level. S.
- **Packages carry their paper:** `numbers.tex`, the methods paragraph with the anchor sentence, and figures with their log ids in the file's metadata (PNG text chunk, SVG `<metadata>`, PDF info dictionary). S.

**Why.** The AEA guidance names hand-made GIS maps as a reproducibility problem; a study cited by Code Ocean found 29 of 109 development papers "push button replicable" (field audit). Anora's package already does what data editors ask; today it is a zip to unpack and read. A package that checks itself in a browser reaches the people who will never install Anora, whose judgement is what makes the trust worth having.

### Move 5. Referees and data editors talk back through files

**What changes.** Referee rounds exist (`analysis/rounds.py`: round-opened, round-request, round-answer, round-closed, BH per round, a response table). Today the researcher types the referee's requests in. 1.0 adds a request file the referee writes, offline, from the package's `index.html`: "Request a re-run" on any test, with fields that are a specification (a fixed effect added, another cluster level, a Conley cutoff) and free text. The page saves `requests_R1.toml`; the editor forwards it; the researcher imports it, and each request becomes a `round-request` event that records the file's SHA-256 and the referee's label. The answers come back in the next package, each request with the receipts of the tests that answer it. M.

For data editors, the pre-flight report follows the Social Science Data Editors' template README section by section and adds what they ask for by hand: `run_all`'s wall time per language, program versions, and how the package fetches each source it does not include. S.

**Why.** A round trip with no server: the referee can check that each answer exists, was run after the request, and is not hidden.

### Move 6. Every try counted, including the looks

**What changes.** The log counts logged tests and, since 11 December, code runs (`code-run` events, counted in the disclosure sentence and outside BH). It does not count the 37 on-demand checks. A researcher can refit as negative binomial, Tobit, PPML and a spatial lag until one is significant, and nothing records it. The ambitious change: **each on-demand check, when its result is shown, appends a `check-viewed` event**: the check's name, the test it was run on, its parameters, and the SHA-256 of its result. No statistic is added to the logged run, no BH family changes, and the results themselves are not stored. The "what was tried" appendix then reads: "14 tests were logged (2 hidden), 41 on-demand checks were viewed, 3 edited code files were run." M.

Three further pieces:
- **Tries beside every p.** The receipt's Family line, the Log and the paper table all show "1 of 6 hypotheses; 14 tests tried". S.
- **`anora trace paper.tex`.** It reads the manuscript's source (text, no new dependency), lists every number in it, and sorts them: produced by an Anora macro; typed by hand but equal at printed precision to a logged value ("0.047 equals rauf-3's coefficient: use `\rauf3b`"); and matching nothing in the log (listed, never judged: years, sample sizes and citations will be there). It is deterministic and runs on the researcher's machine. It answers the referee's oldest question, "where does this number come from", before the referee asks it. M.
- **Checks cited in the paper get code.** The checks table goes to the paper today with no Stata, R or Python behind it, so a cited check is the one number in the package that cannot be rerun elsewhere. Each check family whose reference implementation is a Stata or R command (`ivregress`, `ppmlhdfe`, `sensemakr`, `spatialreg`) gets a generator, written only for checks the paper cites. M per family; the first three families are L together.

**Why.** Counting tries is Anora's distinctive claim (field audit: "nothing else in the field counts tries"). Counting looks is the furthest the instrument can honestly take it.

**Tension, named.** Logging looks may make researchers look less, which is the opposite of what the checks are for. The appendix wording must make viewing checks read as diligence: "41 checks were viewed" sits under "Checks", not under "Tries". This is Rauf's call (section 5).

### Move 7. Teaching with honest logs

**What changes.** `anora course new / task / grade` exists and is CLI-only. Grading already refuses to trust a log's numbers: it refits each answering specification on the course data and runs no student code (`course.py`). 1.0 brings it into the app and makes the log the lesson.

- **A Course section** for the instructor (tasks from logged tests, the grade sheet with each student's receipts) and a course banner for the student ("Task 2 of 4: state the sign, then run"). M.
- **The forking-paths lab.** A bundled exercise on Testland with a planted null: students may run as many tests as they like, the class's logs are graded, and the debrief sheet shows, per student, how many tries came before the first p below 0.05, what BH made of it, and the spec curve of the whole class. Every number comes from the students' own chained logs. Built on the existing spec curve and BH; S-M once the Course section exists.
- **Process counts, not only results.** A task can require the sign stated before the first test of its term (built) and the plan sealed before the run (new, S). The grade sheet shows both.
- **Shared lab machines.** A per-launch token replaces the constant `X-Anora: 1` (ship audit 2.1), so another OS user on a course machine cannot write to an open project through the port. S-M.

**Why.** Courses start in GeoDa, which keeps only "the limited record in the project file" (field audit). A student who learns spatial regression in Anora learns that every try is recorded before she learns that it should be.

### Move 8. Trust in the instrument itself

**What changes.** A receipt is only as good as the build that wrote it.
- **Parity receipts per release.** Stata cannot run on hosted CI (licence). Each release carries a receipt from Rauf's machine: the `stata` and `rlang` test marks run on the locked environment, program versions, pass counts, signed into the release notes, and the release's version string is what the log header records. S per release once CI exists.
- **`anora selftest` on the user's machine.** The reference fixtures (Stata, R, PySAL, fixest, spatialreg; 58 files in `tests/unit/`) whose licences allow redistribution ship with the app; the Pakistan goldens cannot (their README: 16 licence labels, 21 indicators non-commercial). `selftest` refits them and reports "this machine reproduces 41 of 41 bundled reference results to their recorded tolerances" or names the one that moved. It catches a broken BLAS on a lab image before a student's results do. M, most of it licence reading.
- **A methods reference, generated** from module docstrings and `TOLERANCES.json`: each estimator, its reference program, fixture and tolerance. Each result and check links to its row. M.
- **The lock and the guard.** `uv.lock`, releases built only from it, the golden guard enforced in CI. A moved golden is fixed by the lock, never by a looser tolerance.

## 4. What to cut, freeze or hide

| Item | Action | Why |
|---|---|---|
| New estimators and checks | Freeze until 1.0, except generators for cited checks (move 6) | 37 checks and 40 estimator modules exist; the audits agree breadth is not what is missing |
| The 37 checks on the result card | Hide behind "All checks (37)", grouped by question; show the receipt and two or three next checks chosen by rules on the logged test (few clusters: wild bootstrap; residual Moran significant: LM tests; one unit decides the sign: DFBETAS); checks that cannot apply disabled with their reason | The card is 4,408 px, 73 buttons (UI audit) and buries the receipt |
| "Beside Benjamini-Hochberg, also adjust by", "Re-run a JSON file" | Move off the Log's first screen into a "More" menu | The Log's first screen becomes receipts and the chain badge |
| The Test form's 60-word preamble | One line, "Why every run is logged" | Trust explained once, shown everywhere |
| The AI | Freeze at its present grants and tools; no MCP server before 1.0 | Every AI tool call is already recorded in `analyses/ai.jsonl`; the receipt shows "run by the AI under a session grant" when a test was. Nothing more is needed for trust |
| Panels, DiD, event studies, spatial RD | After 1.0 (section 5, 2028-2029) | Each touches the logged core or invites causal wording; trust first |
| Hiding a test from tables | Keep, and make the struck-through row visible in every view and the package | Hidden is an event, never a deletion; that is the point |

## 5. Build order

The verification debt comes first: the full suite has not been run since the 11 December merges, and the workbench, Browse, the formula box and the AI panel have not been opened in a browser (ROADMAP, known limits). A trust product cannot ship on unchecked surface.

| Phase | When | What | Size | Needs from Rauf |
|---|---|---|---|---|
| **0 Debt** | Jan 2027 | Full suite on both machines; a browser pass on every section; Linux CI (lint, types, build, fast tests, golden guard); `uv.lock`; the log lock file; initials for ids; front end inside the wheel; `anora demo` with a 60-unit level | M | GitHub Actions minutes on the private repo; the collaborator's GitHub username |
| **1 Receipt and anchors (0.1 alpha)** | Feb-Mar 2027 | Move 1 (receipt, `rerun` events, versions in the log, one p rule for checks); move 2's first four anchors and the chain badge; the anchor sentence in the methods paragraph | M+M | Call to confirm: initials as ids; the receipt's six lines |
| **2 Merge** | Mar-Apr 2027 | Move 3: log v3 merge line, git merge driver, aliases, BH note, review as landing page | M | **The merge decision** (two parents recommended); whether a merge may happen with one side's plan unsealed |
| **3 The package (0.2)** | Apr-Jun 2027 | Move 4: pre-flight, `verify_package.py`, self-checking `index.html`, Verify screen, sample package, figure metadata; move 5's request files | L | Whether the package may embed its log twice (in `index.html` and `results/`); GADM names in exports (open since 2 Dec), because the viewer displays them |
| **4 Every try (0.3)** | Jul 2027 | Move 6: `check-viewed` events, tries beside every p, `anora trace` | M+M | **Whether looks are logged** (`check-viewed`), and where the appendix counts them |
| **5 Course and desktop (0.5 beta)** | Aug-Oct 2027, one course in the autumn term | Move 7 (Course section, forking-paths lab, per-launch token); the Tauri app, start screen, bundled basemap and signing from the ship audit's 0.5 train | L+L | Tauri confirmed; paying for Apple and Windows signing; the course to run it in |
| **6 Instrument and 1.0** | Nov 2027-Feb 2028 | Move 8 (parity receipts, `selftest`, methods reference); public timestamps behind a grant; cited-check generators for three families; the public repository route | L | The code licence; public repository or not; **whether a public time-stamp authority may be contacted**, and which |
| **7 After 1.0** | 2028-2029 | Panels with the period in the spec and new goldens (XL); staggered-adoption estimators as checks held to `did`/`csdid` (L); spatial RD as a check (L); "replicate a replication": open another author's package read-only and rerun its tests on new data, logged in the reader's chain with the source package's hash (M) | XL+ | The panel design; whether a spatial model enters the log |

About a year of one developer's work before 1.0, not counting the Tauri risks.

## 6. Risks and tensions

1. **"Verified" overclaims.** A receipt shows that a number was logged, stated in advance, reproduced and anchored. It does not show that the design is sound, the data are right or the hypothesis was not formed on other data. Every receipt, viewer page and report carries the "Not shown" line, and the word "verified" is used only for the chain and the reruns, never for a result.
2. **An anchor is only as public as where it went.** A force-push rewrites a commit; an e-mail can be deleted. The ladder is ordered by durability and the badge names where each anchor went. The paper anchor is the strongest and arrives last.
3. **Third-party hosts.** A public timestamp contacts a host. It sends a hash, which reveals nothing about the data, but it reveals that this IP has a project at that moment. Off by default, behind a grant, disclosed.
4. **Merges change adjusted p-values after the fact.** The merge line records family sizes and the review sheet lists every moved p. A co-author who anchored a p in a working paper before the merge will see it move; the earlier anchor still verifies against the earlier line.
5. **Old packages and v3.** A v2 `verify_log.py` cannot follow a merge line. Linear logs stay v2; a merged log's package ships the v3 checker; the README says which.
6. **Logging looks may chill looking** (move 6). Mitigation is wording and placement; the decision is Rauf's.
7. **The chain freezes mistakes.** GADM names in fragility rows (`results/log.jsonl`, open since 2 Dec) and a researcher's statement text cannot be redacted later without breaking the chain. Both decisions need to precede 0.1, while the logs that matter are still few.
8. **Concurrent writers.** Until the lock file lands, a notebook using `anora.open` and the server can fork the chain. Phase 0.
9. **The Pakistan goldens cannot be published**, so `selftest` and public CI use only redistributable fixtures; the strongest parity evidence stays in Rauf's per-release receipt.
10. **One developer.** Each move is S-M because it builds on what exists; the risk is the surrounding surface (installer, WebKit, signing), L each in the ship audit.

## 7. The three most ambitious ideas in this draft (flagged)

1. **The paper anchors its own log** (move 2). The methods paragraph prints the log's line count and last hash, so the published PDF, the most public and durable record a researcher makes, is the external anchor. No server, no registry, no new host. Together with `anora trace paper.tex` (move 6), every number in the paper and every try behind it are tied to one hash a reader can check.
2. **The package checks itself in any browser** (move 4). A single offline `index.html` in every package shows each result with its receipt and recomputes the chain and the manifest in the page. A referee or data editor needs nothing installed, and Anora's trust reaches the people who will never use Anora.
3. **Counting looks, not only runs** (move 6). Each on-demand check viewed becomes a chained event, so the disclosure reads "14 tests, 41 checks viewed, 3 code runs": the forking paths measured from inside the instrument, with no statistic added to the logged run. No tool in the field records this, and it is a decision Rauf should make knowingly, because it changes what researchers will feel watched doing.
