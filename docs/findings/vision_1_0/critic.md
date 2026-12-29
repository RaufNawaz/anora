Critique of /tmp/claude-0/s/728011816468/scratchpad/vision/VISION_1_0.md, checked against /home/user/anora at commit 953658c, the demo project, and the fixed constraints. I wrote nothing in the repo. Findings run from most to least severe. Each one gives the quote, the problem and the fix.

**Severity A: false facts in central examples, broken constraints, plans that cannot work as written**

1. **The parent-mapping example is wrong.**
   - Quote: "Five names at similarity 1.00 go to "To confirm" because the file spells the parent "West" and the frame "Westprovinz". That is one undecided parent value, not five keys … the five names then match exactly." The data-desk mock repeats it.
   - Problem: I ran `match_one` on the demo's nt_survey.csv. Four names score 1.00: West Lower, EAST LOWER, East Upper and Island. "West Uppr" scores 0.947. The file uses three parent spellings, "West", "East" and "Island". The frame has two provinces, Westprovinz (P1) and Østprovins (P2), and Island sits in P2.
     - Mapping "West" makes only West Lower exact. West Uppr is still a misspelling.
     - The mock's "Nadirabad" is not in the demo.
   - Fix:
     - Restate the example: three parent values to map (West→Westprovinz, East→Østprovins, Island→Østprovins), then one fuzzy name (West Uppr→West Upper, 0.947) that still needs its own keystroke.
     - Before Enter, the screen lists every row the mapping would turn exact. That keeps PLAN_PHASE_2_3 decision 8 ("no bulk accept; one keystroke per row").
     - Use the demo's real names in the mock.

2. **Git as the lab's transport ignores PLAN_PHASE_2_3 decision 7.**
   - Quote: "No accounts and no server; git is the transport." Also: "The RA adds survey and grid files … The co-author pulls."
   - Problem: decision 7 copies uploaded datasets into `build/sources/`, which is gitignored (`.gitignore` line 19: `build/`), pinned in sources.tsv and never committed. A co-author who pulls gets recipes and verdicts but not the data, so she cannot rebuild. This also means a researcher's original files are in no remote.
   - Fix:
     - Add a stated way for data to travel to a co-author: a hand-carried "data bundle" checked against sources.tsv SHA-256s, or a decision to commit data whose licence allows it.
     - Add a backup statement: git holds the recipes, not the data.
     - Make this a decision for Rauf ahead of Move 7.

3. **Goldens are both frozen and changed.**
   - Quotes: Decision 17, "Call: leverage 1 before 0.1 … (moves four goldens)". "What to cut": "Freeze until 1.0 … the 25 goldens". Move 3: "no golden moves".
   - Problem: the document freezes the goldens and also proposes changing four of them before 0.1. The VISION.md open item names them: ols_district_fe_province, ols_tehsil_fe_province_cl_district, ols_tehsil_fe_district, poisson_district_fe_province.
   - Fix: say once that the only golden change before 1.0 is the leverage-1 ruling, if Rauf makes it. Record it as a new GOLDEN.sha256 and a PARITY.md entry. Exempt it from the freeze by name.

4. **Goldens are kept private, but CI and the parity receipt need them.**
   - Quotes: Move 9, "Apache-2.0 from a new public repository made from a clean tree, goldens kept private". Move 1: "the goldens guard behind branch protection, with a CODEOWNERS line". Move 9: "PARITY.md: every golden and fixture".
   - Problem: if the goldens are not in the public repository, public CI cannot run them, and a stranger cannot check the parity receipt. tests/parity/pakistan/README.md says "this folder must not be made public as it is".
   - Fix:
     - Name where the golden run happens (a private mirror or Rauf's machine) and who can see it.
     - Have PARITY.md state which rows a stranger can reproduce: the tests/unit fixtures, if their licences allow. That still needs measuring.
     - Or replace the Pakistan goldens in public CI with synthetic-data goldens recorded the same way.

5. **Outside-user polish arrives before the audience decision.**
   - Quotes: "The alpha keeps the fixed audience". Build order: decision 1 is listed under P4. "Everything after the alpha depends on this".
   - Problem: PLAN.md decision 2 says "Installers, onboarding and outside-user polish come later". Yet P1–P3 build that polish before decision 1 is placed: the launcher, start screen, New study, the mark, Sheet identity and voice.
   - Fix: move decision 1 to "Needs from Rauf" for P1/P2. Or mark the start screen, identity and voice work as conditional on it.

6. **The alpha gate needs a log merge that is only built in P4.**
   - Quote: alpha gate, "Rauf and the collaborator each log a test on separate branches and continue from the merged project (needs decision 6, or the gate says one branch only)".
   - Problem: the merge line and merge driver are Move 7, built in P4 (June 2027). The alpha is February 2027.
   - Fix: make the alpha gate "one branch only", or move the merge driver (M) into P1 and say what that displaces.

7. **The showcase plate contradicts itself and the engine.**
   - Quote: "48 districts · OLS, HC1", then "robust .004 …", then "Read with care · Clustered by province: 4 clusters".
   - Problem:
     - A test is either HC1 or clustered.
     - In `stats/run.py`, a clustered OLS uses df = G−1 (here 3) for its p, and the ladder's first cell is the cluster p, not "robust".
     - The headline withholds p by n−k (`few = n - k < ctx.min_df`), not by G−1. So the sample's "43 residual df, far above the headline's 10" is beside the point: its inference rests on t(3).
     - The wild bootstrap with Rademacher weights at G=4 has only 16 sign patterns (`wildboot_of` reports `enumerated`), so its p is coarse.
   - Fix:
     - Make the plate say "clustered by province (4)" and label the first cell "clustered".
     - State in the sample's lesson that the headline prints p at G−1=3. Either add "few clusters" to the p rule (decision 2) or say why not.
     - Say what the bootstrap can and cannot show at 4 clusters.

8. **The Next-checks table mixes in logged re-runs and an open decision.**
   - Quotes: "p withheld → The same test at a finer level". "The every-unit run changes sign across levels → The MAUP curve". "picked by fixed rules … never by an AI".
   - Problem:
     - A test at a finer level is a new logged try, counted in BH.
     - Every-unit is not part of the logged run. `server/analysis_more.py`: "each logged as a re-run (maupOf = id) and counted in Benjamini-Hochberg".
     - Re-running across H3 resolutions is ROADMAP #13, "open decision (Rauf)".
     - Suggesting another try right after a withheld p nudges the forking paths the product exists to count.
   - Fix: keep Layer 2 to on-demand checks only. Show logged re-runs apart, labelled "a new test: counts in BH". Drop the MAUP row until #13 is decided.

9. **The pre-made sample log is invented history.**
   - Quotes: "It opens complete (a sealed plan, six tests with one hidden, a table, a verified package, one referee round)". "`anora demo FOLDER` builds it offline in under 5 s."
   - Problem:
     - A generated hash chain whose lines say a person stated a conjecture before a run, sealed a plan and answered a referee strains "nothing invented".
     - "Verified package" needs the Stata and R reruns, which an offline machine without them cannot produce, and 5 s is unmeasured.
   - Fix:
     - The sample's log carries `by: "sample"`, generation-time timestamps and a header line "generated by anora demo; no person did these steps".
     - Receipts on it read "R not run here" unless run.
     - Mark 5 s as a target.

10. **The chosen Windows installer may not suit a user without admin rights.**
    - Quote: "Tauri 2 shell … `.dmg` (arm64, x64) and `.msi`". Nadia has "a managed Windows laptop without admin rights", and the beta gate requires "one without admin rights".
    - Problem: as far as I know (not checked in this session), Tauri's WiX `.msi` installs per machine and needs admin by default. Tauri's NSIS `.exe` can install per user.
    - Fix: name a per-user installer (NSIS currentUser) as the Windows door. Test it on a non-admin account on the clean VM.

11. **The network ledger cannot see every outbound request.**
    - Quote: "every outbound request of the session"; and the CI test "contacts no host but 127.0.0.1".
    - Problem:
      - In door A the browser, not the server, fetches tiles and other assets, so the server cannot record them.
      - Subprocesses bypass it: generated R code installs packages from the network (`codegen/r.py:32`, `install.packages(p)` for sandwich and lmtest).
      - The CI test passes only where those R packages already exist.
    - Fix:
      - Add a Content-Security-Policy (`connect-src 'self'` plus the opted-in hosts) and enforce it in the shell.
      - Say the ledger covers requests Anora makes or permits, and lists Stata/R reruns as "may use the network".
      - Remove the `install.packages` line from code Anora runs itself, or make it ask first.
      - Run the privacy test with R present and the packages absent.

12. **The university proxy has no plan beyond an error message.**
    - Quote: Nadia is "behind a university proxy". The only measures are a one-sentence network error and boundary packs.
    - Problem: no plan for system proxy settings, PAC files, or TLS-inspecting proxies with an institutional CA. I believe `requests` uses certifi, not the OS certificate store, so fetches can fail even when a browser works.
    - Fix: add an S item: read the OS proxy settings and trust the OS certificate store (for example `truststore`). Include the proxy machine in the beta gate's fetch step.

13. **No budget for software WebGL.**
    - Quote: the lecturer has students "some on software WebGL". The budgets table lists only real-GPU rows.
    - Problem: docs/findings/windows_first_run.md measures SwiftShader at 1,500 ms per frame (p90 1,567) for an India pan, 7,810–8,446 ms for a Pakistan hover, and 6,576 ms for a phone tap to select.
    - Fix: add a software-WebGL budget row on the sample (1,200 hexagons). Add a fallback (hexagons off, or units drawn as outlines) when no GPU is reported. State it in the troubleshooting page.

14. **The budgets table mixes machines and projects.**
    - Quote: "Server ready | 1.47 s (Linux, Testland)", then "First idle map 1.59 s", "Click to selection 64 ms".
    - Problem: 1.59 s and 64 ms are India on Rauf's Windows laptop with a D3D11 GPU (windows_first_run.md lines 137–143), not Linux Testland.
    - Fix: add a "machine, project" column to every row.

15. **Formats are frozen while the plan adds new log events and files.**
    - Quote: "Freeze until 1.0 … Formats (format_version = 1, log v2; the v3 merge line appears only in a merged log)".
    - Problem: the same plan adds:
      - log events `rerun`, `anchored`, "opened by Anora X", merge aliases and `check-viewed`;
      - new files `paper/labels.toml` and `catalog/*.toml`.
      Writing "opened by" on open dirties a tracked file. In a lab on mixed versions every open makes a merge conflict, and an older build may not open the project.
      Also, `verify_log.py` refuses any header other than v 2 (line 62), so every checker copy shipped before the merge line exists rejects a merged log.
    - Fix:
      - List the additions as a format-change table with versions.
      - Record "opened by" outside the chain (or only on the first write by a new version).
      - State the downgrade rule.
      - Say that packages from merged projects ship a v3 checker.

16. **Packages break when upstream sources move.**
    - Quote: "A weekly CI canary checks every pinned URL", for the catalog only. The stranger test relies on "GADM fetched by the package".
    - Problem: GADM and OCHA files that may not travel are re-fetched by clones and packages. HDX records are revised often. A changed or missing file makes a package unverifiable years later.
    - Fix: extend the canary to the boundary sources Anora offers. Have the package README say what to do when the pinned SHA no longer matches. Consider asking OCHA and geoBoundaries for archived URLs.

17. **The stranger test is not defined tightly enough.**
    - Quote: "verifies the package of Rauf's own study … with the referee kit alone, every script matched to 1e-6".
    - Problem:
      - `anora verify` skips a language whose program is absent, and a stranger may have no Stata licence.
      - If the study draws on the Pakistan data, tests/parity/pakistan/README.md records 128 PBS indicators, DHS terms and others that forbid redistribution.
    - Fix: state which languages are required (Python and R; Stata if the volunteer has it). Choose a study whose sources a stranger can fetch, or say the test needs data access first.

**Severity B: false or unverifiable numbers, internal contradictions**

18. **There are 24 Pakistan specifications, not 25.**
    - Quotes: "25 Pakistan specifications matching at rel 1e-9" and "the 25 goldens".
    - Correct fact: `specs/index.json` lists 24, and BUILD_GUIDE.md §2 says "The 24 specifications". The 25 files include `index.json`. BUILD_GUIDE counts 13 OLS, 5 Poisson and 6 refusals; `index.json` marks 4 as refused.
    - Fix: write "24 Pakistan specifications (18 estimates, 6 refusals) at rel 1e-9".

19. **Anora has lockfiles, just not a Python one.**
    - Quote: "No CI, licence, changelog or lockfile".
    - Correct fact: `web/package-lock.json` and `tools/goldens/package-lock.json` are tracked. There is no Python lockfile and no `uv.lock`.
    - Fix: write "no Python lockfile".

20. **There are 10 browser check scripts, not 13.**
    - Quote: "none of the 13 check scripts has run there".
    - Correct fact: `web/scripts/verify*.cjs` is 10 files, 4,337 lines. There are also 2 `*.check.ts` files, which are not browser checks.
    - Fix: write "the 10 browser check scripts".

21. **The workbench views have been opened in a browser.**
    - Quote: "four views never opened in a browser".
    - Problem: true per ROADMAP as of 11 December, but on 26 December the Code and AI views were opened for screenshots (shots/desk_code.png, desk_ai.png).
    - Fix: write "never exercised by a check script".

22. **The result card does contain `<details>` in code.**
    - Quote: "no `<details>` anywhere".
    - Correct fact: ResultCard.tsx line 332 has `<details className="cj-more">` (Conley SEs) and line 565 another.
    - Fix: write "none on the five-unit card as rendered", if that was measured; otherwise "two, both at the bottom".

23. **A serif is bundled, for maths.**
    - Quote: "only Geist is bundled".
    - Correct fact: KaTeX's fonts, including the serif KaTeX_Main, are in web/dist/assets.
    - Fix: write "no text serif is bundled; KaTeX's maths fonts are".

24. **The worked examples disagree with each other.**
    - Hypothesis counts:
      - "across 7 hypotheses (9 tests, 2 without a p)";
      - the receipt's "1 of 6 distinct hypotheses … 14 tests tried, 2 hidden";
      - the sample's "six tests with one hidden";
      - the plate's "BH 0.048 across 6 hypotheses";
      - Paper's "(14 tests tried)".
    - Check counts: "All checks (12 apply of 37)" against "(14 apply of 37)".
    - Keys: the receipt says "214 of 216 keys exact" for a 48-district test. 216 is Testland's hexagon count.
    - Reruns for the same rn-3:
      - the receipt says R 4.6.1 agrees;
      - the plate says "R not run [Run]";
      - Paper says "R not found".
    - Dates: rn-3 is "Stated … 26 Dec 2026 10:02", but the plate says "plan sealed 14 Jan 2027" and the run is planned.
    - Fix: use one worked study (the sample) and one set of numbers everywhere.

25. **The timeline contradicts itself.**
    - The 0.5 beta is "judged December 2027", but 1.0 rc1 is 16 November 2027. P5 (Jul–Dec) overlaps P6 (Nov–Jan).
    - The slip rule moves 1.0 to August 2028, the same month as 1.1.
    - The mark is listed in both P1 and P3.
    - "map follows and refits" is in the alpha (February), while Move 5 is dated Apr–Jun.
    - Move 4 puts "three sources" in Mar–Aug; the build order puts them in P5.
    - Door C (the referee kit) is in no phase.
    - Fix: pick one ordering, judge the beta before rc1, and give 1.1 a slipped date.

26. **The effort estimate is not honest about the critical path.**
    - Quote: "About a year of part-time work … not counting the Tauri, WebKit and signing unknowns (L each)".
    - Problem: the phase sizes alone sum to about 6.5–12.5 months. The three unknowns (up to 6 months) sit on the beta's critical path.
    - Fix: give the range (12–18 months) and say which gate moves first.

27. **The rail details are not all Rauf's decisions.**
    - Quote, under "Fixed constraints": "The rail in study order and the column docked beside the map (11 December)."
    - Problem: SPEC_NAVIGATION.md records only "Rauf chose a left rail (option A)". The order, and one section open at a time, are §7 "Calls for Rauf to check". The docked panel is in the spec's design, not recorded as his choice. Move 8's "the column snaps to 420 px or 720 px" also replaces the spec's drag-resize.
    - Fix: move this line out of "Fixed constraints" and mark the snap as a Call.

28. **The GADM constraint drops "and data".**
    - Quote: "GADM geometry fetched on each machine, never committed or redistributed."
    - Problem: VISION.md of 2 December says "GADM geometry and data never redistributed". That covers unit names, which decision 16 is about.
    - Fix: restore "geometry and data".

29. **The launcher needs front-end changes too.**
    - Quote: "mounts one project app at a time under `/p/<id>/`, so no route module changes".
    - Problem: the front end calls absolute `/api/...` paths 127 times in 8 files (97 in api.ts). It needs a base path, and so does Vite.
    - Fix: say so and size it.

30. **"Two commands" for referees is unclear.**
    - Quote: "Never installing … Verify a package with two commands".
    - Problem: `anora verify` needs Anora installed. The Python re-run needs pandas, numpy and statsmodels (package.py line 701); R and Stata need their programs.
    - Fix: name the two commands and what each needs.

31. **The cap on caveats needs a stated order.**
    - Quote: "at most three "Read with care" sentences".
    - Problem: PLAN.md principle 5 says "the caveats sit under the result". The document does not say which three win.
    - Fix: publish a fixed priority order, and add "and N more" linking the rest.

32. **The 2029 vignette contradicts itself.**
    - Quote: "opens Anora on a train with no network … Her co-author's push merged on pull."
    - Problem: she cannot pull with no network.
    - Fix: "merged when she pulled that morning".

33. **The token table measures the wrong pairs.**
    - The `--seal` row's 5.14:1 is ink on ochre, not on #FBFAF6.
    - The `--primary` row's 14.99:1 is ink against the surface. A button's label is white on ink, 15.65:1.
    - All the other ratios recompute correctly.
    - Fix: name the pair in each cell.

34. **The estimator-module count is loose.**
    - Quote: "37 on-demand checks over 40 estimator modules".
    - Correct fact: 37 `*_of` functions is right. stats/ has 40 modules, but several are not estimators (context, rng, linalg, dist, design, run), and spatial/ adds 9.
    - Fix: "37 on-demand checks; 49 modules in stats/ and spatial/".

35. **Two small facts.**
    - The "Who" table lists "crosswalks" for 1.x–2.0, but `anora crosswalk add` and the crosswalk screens exist. Write "a crosswalk library".
    - "Testland's only dataset": the demo now holds two (nt_survey was added at 09:49 on 26 December by an audit). Write "the seeded demo's one dataset".

**Severity C: missing pieces a usable 1.0 needs**

36. **Uninstall and where state lives.** The document has no uninstall section. It should list every place Anora writes outside the project:
    - settings (today localStorage; later a file);
    - ai_grants.json and the keychain key;
    - the app log file and the ledger;
    - fetched boundary caches;
    - the Tauri app data folder.
    For each, give how it is removed on macOS and Windows.

37. **Backups and recovery.**
    - Nothing on a torn or conflicted `analyses/log.jsonl`: a crash mid-write, CRLF damage, or git conflict markers. Say what the user does when `anora log verify` fails.
    - No undo for "Discard".
    - No statement that originals in `build/sources/` are not in git.
    - Add an "If the chain breaks" troubleshooting page and a "back up these folders" line.

38. **Windows specifics.** Add checks on the clean VMs for:
    - non-ASCII user folders (C:\Users\Müller);
    - OneDrive-synced Documents folders with a git repository inside;
    - paths over 260 characters;
    - Defender or SmartScreen on the unsigned or new sidecar python.exe;
    - Stata on Windows (detection today is only `StataNow19/StataMP-64.exe`, external.py line 26).

39. **Accessibility beyond axe.**
    - The gate is "axe finds nothing serious", and axe catches only part of WCAG.
    - Add a manual screen-reader pass (VoiceOver, NVDA) on the plate and the matching review.
    - Keep Browse as the map's text alternative.
    - Add Windows High Contrast and prefers-reduced-motion. The design draft had these; the merge dropped them.

40. **Data entry details.** Nothing on CSVs with a decimal comma or a semicolon separator, or on text encodings (Latin-1, UTF-16 from Excel). These are common in the field. State what the importer does, or that it refuses with a reason.

41. **Licence deliverables.**
    - Add a THIRD_PARTY_NOTICES file or an SBOM for the installer: GDAL and PROJ, python-build-standalone, Monaco, deck.gl, KaTeX fonts, Geist and the proposed Source Serif under OFL.
    - "Copy citation" is cut outright, yet data editors ask for software citations with a version. Add a CITATION.cff and the version in the methods paragraph.

42. **Problem reports could leak.**
    - Quote: "Save a problem report (versions, platform, GPU, the ledger, recent log lines, no project data)".
    - Problem: app log lines can carry absolute paths (the same /Users/<login>/ leak Move 1 fixes), dataset and variable names.
    - Fix: list the redaction, show the report before saving, and say the public tracker should get no project details.

43. **Students' hidden tests.** The forking-paths debrief shows each student's tries, hidden ones included, to the lecturer. Say that students are told this before the exercise; this is the decision 7 tension applied to students.

44. **The AI Preview gate.**
    - Quote: "frozen at its nine grant kinds and 23 tools".
    - Problem: kinds 6 and 7 (edit and run code) let the AI write and run code and read its output (grants.py KINDS).
    - Fix: the Preview exit test should show that no output of kind 7 enters a result, the log or Paper without a logged test.

**Severity D: voice that drifts into hype or vagueness**

45. "**What is excellent.**" and "The trust machinery has no equal in the field". These are a marketing heading and an unverifiable superlative; the field audit ran about 40 searches. Write "What to protect" and state the specific features.

46. "Every tool non-programmers use in this field has an installer." and "a course is the largest group of first-time users in 2027". Both are sweeping and unsourced. Cite or cut.

47. "Without them Anora is GeoDa with a log." and "Today's "Modern" tokens are close to generic SaaS". Rhetoric. Replace with the measured facts (azure doing five jobs, the 20 px scale ceiling).

48. "curation of the depth that exists", "a release process a stranger can trust", "It states a fact about the product". Vague. Say what is curated (the result card's 73 buttons and 28 selects), what the process guarantees (signed, rebuilt from its tag, parity receipt), and what fact the mark states (H3 aperture 7).

49. An unattributed quotation: ""more statistics are no longer what the product lacks"". Attribute it (an audit, 26 December) or drop the quotation marks.

50. A quote presented as verbatim: "Rauf, 26 November: "Rauf and one collaborator first. Installers, onboarding and outside-user polish come later."" PLAN.md decision 2 records this in the "Rauf's answer" column; only the bold first sentence is clearly his. Write "PLAN.md decision 2 (26 November)".

The contrast ratios were checked with /tmp/claude-0/s/728011816468/scratchpad/vision/contrast.py. I also left one stray file there, /tmp/claude-0/s/728011816468/scratchpad/vision/pw_check_details.cjs, a Playwright script I wrote and never ran; it can be deleted.