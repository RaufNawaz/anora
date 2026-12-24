# Contributing to Anora

Start with [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md), the map of the code. Setting a machine up in
full (Stata, R, real projects): [docs/SETUP.md](docs/SETUP.md).

## Set up

```bash
python3.12 -m venv .venv
```

```bash
.venv/bin/pip install -e ".[geo,server,dev,replicate]"
```

```bash
cd web && npm ci && npm run build
```

## Check a change

```bash
.venv/bin/ruff check src tests tools/ci
```

```bash
.venv/bin/python -m pytest -q -n auto
```

```bash
cd web && npm run build
```

For a change to the page, also drive it in a browser on the made-up country (no download needed):

```bash
.venv/bin/python tools/ci/testland.py /tmp/testland
```

```bash
.venv/bin/anora open --project /tmp/testland/project --port 8761 --no-browser
```

and, in another terminal, with Playwright installed (`cd tools/goldens && npm ci && npx playwright install chromium`):

```bash
NODE_PATH=tools/goldens/node_modules:web/node_modules node web/scripts/verify_workflow.cjs http://127.0.0.1:8761/ /tmp/shots schools lights
```

CI runs all of this on every push (`.github/workflows/ci.yml`), with R on Linux. To run the R tests
yourself on Debian or Ubuntu: `sudo apt-get install r-base-core r-cran-sandwich r-cran-lmtest`; elsewhere,
R and `install.packages(c("sandwich", "lmtest"))`. The Stata tests need a licensed Stata
(`pytest -m stata`; see docs/SETUP.md).

## How the code is written

- **A docstring on every module and function**, saying what it returns and the decision behind it. A
  number that matches Stata or R says which command it matches (`as reghdfe`, `as spreg's GM_Lag`).
- **Words a person reads are plain and specific**: an error names the file, the row and what to do next.
  Never word a result causally (*effect*, *impact*, *leads to*): the browser checks look for it.
- **Nothing is guessed.** A failed match is listed; a missing value stays missing.
- **A new estimate needs a reference**: values from Stata, R or PySAL in `tests/unit/<name>.json`, with
  the command that made them, and a test holding the estimate to them.
- **The goldens in `tests/parity/pakistan` are never edited**: they are the earlier viewer's output,
  checksummed (`tests/unit/test_guard.py`). Where the viewer was wrong, the test checks Anora against an
  independent fit at that point and holds the rest to the recording (`tests/parity/recording.py`).
- **Tolerances are argued, not loosened.** If a test fails by a hair on one platform, find why (a
  numerical Hessian's step, an argmin's precision) and say it in a comment beside the tolerance.
- Python: ruff's rules in `pyproject.toml`, lines up to 110. TypeScript: `npm run typecheck`.

## Commits

One change per commit, its subject in the form the log already uses: `fix(web): ...`, `feat(paper): ...`,
`docs(...)`, `test(...)`, `build: ...`, saying what changed for the person using Anora.
