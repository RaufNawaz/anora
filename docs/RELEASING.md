# Releasing Anora

*24 December 2026.* How a version gets from `main` to researchers' machines, and what checks it on the way.

## The pipeline

| Workflow | When | What it does |
|---|---|---|
| `.github/workflows/ci.yml` | every push to `main` or a `claude/**` branch, every pull request | ruff; the whole test suite on Linux (Python 3.12 and 3.13) and the unit tests on Windows and macOS; `npm ci && npm run build` of the map; the wheel and sdist built with the map inside (`ANORA_REQUIRE_WEB=1`), installed alone into a fresh venv; then, on that installed wheel, **Testland** (`tools/ci/testland.py`, a made-up country from local files, so no download) served and driven in Chromium by `web/scripts/verify.cjs` (the map, both themes, desktop and phone) and `web/scripts/verify_workflow.cjs` (a whole study: every section, a test typed by keyboard, Result, Curve, Log, Paper, a Code run, Settings, AI); a test re-run in Python and a replication package exported and checked with `anora verify`. Screenshots are kept as the `e2e-screenshots` artifact for a week. |
| `.github/workflows/release.yml` | a pushed tag `vX.Y.Z` | refuses a tag that does not match `src/anora/__init__.py`; runs all of `ci.yml`; makes a GitHub release with the wheel and sdist attached; publishes to PyPI (below). |

The Linux job (Python 3.12) installs R from Ubuntu's archive (`r-base-core`, `r-cran-sandwich`,
`r-cran-lmtest`), so the tests that run generated `.R` files run in CI. Windows runners have R without
those two packages, and macOS none, so the R tests skip there, saying so. Stata cannot be installed on a
runner: run its tests on a licensed machine before a release, `python -m pytest -q -m stata`.

## Making a release

1. On `main`, with CI green: set the version in `src/anora/__init__.py` (the only place it is written;
   `pyproject.toml` reads it).
2. Run the Stata tests on a machine that has Stata (above): `python -m pytest -q -m stata`.
3. Commit, then tag and push:

```bash
git tag v0.1.0
```

```bash
git push origin v0.1.0
```

4. Watch the Release workflow in the Actions tab. The GitHub release appears when every check has passed.

## PyPI, once

The name `anora` on PyPI belongs to an unrelated package, so Anora is published as **`anora-workbench`**
(the command and the import stay `anora`). Publishing uses PyPI's trusted publishing: no token is stored.

1. On pypi.org, under your account: Publishing, "Add a new pending publisher": project `anora-workbench`,
   owner `RaufNawaz`, repository `anora`, workflow `release.yml`, environment `pypi`.
2. On GitHub: Settings, Environments, New environment `pypi` (optionally with yourself as a required
   reviewer, so every upload waits for a click).

Until both exist the `pypi` job fails and the GitHub release (with the wheel) still stands.

## What a user gets

`pipx install "anora-workbench[all]"` installs the engine, the geo libraries, the server and the built
map; `anora open` serves the map from the package (`src/anora/server/app.py`, `default_web_dist`). A
checkout with a built `web/dist` serves that instead, so a developer's latest build wins.

## Not settled

- **Licence.** The repository has no LICENSE file, so the package states none. Choose one before the first
  public release; it decides whether anyone may use or redistribute Anora at all.
- **Desktop app.** PLAN.md section 3 leaves a Tauri wrapper for later; the pipeline ships the Python package only.
