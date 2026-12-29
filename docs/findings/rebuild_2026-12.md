# The wheel rebuilt from one commit (PLAN_1_0 P6, 29 December 2026)

The 1.0 gate asks for "every artefact signed and rebuilt from its tag". This is the rebuild half, for the wheel only.
Signing is not ruled yet and is left out. The desktop installers are left out too: they take about 7 minutes each to
build (docs/findings/door_b_spike.md).

`tools/release/rebuild_check.py [COMMIT]` checks the commit out twice, as two fresh git worktrees at two different
paths, and builds the wheel in each with release.yml's steps: `npm ci` and `npm run build` in web/, the strict MkDocs
build of the manual, `write_build.py`, `licences.py notices wheel` and `uv build --wheel`. It compares the two
SHA-256s and, on a mismatch, lists every member whose bytes or zip metadata (date_time, external_attr, compress_type,
order) differ. release.yml now runs it after its own build, with `--against` the wheel it publishes, so the job fails
unless all three wheels are the same bytes.

## What differed, and what was fixed

1. **The manual's home page.** First run, at dd684d0 (the build steps as release.yml had them, with
   `SOURCE_DATE_EPOCH` set only for `uv build`): the two wheels differed in `anora/manual/index.html` and so in
   `RECORD`, nothing else. MkDocs's theme writes a comment into the home page with the build's time to the
   microsecond (`Build Date UTC : 2026-12-29 00:23:21.600315+00:00` against `00:23:35.274120`). MkDocs 1.6.1 also
   writes the build's day into `sitemap.xml.gz`'s gzip header (read in its code, not seen: both builds ran on the same
   day; the manual's `sitemap.xml` lists no pages, as it has no `site_url`). Both follow `SOURCE_DATE_EPOCH` when it
   is set. Fix: release.yml sets `SOURCE_DATE_EPOCH` to the commit's time (`git log -1 --format=%ct`) for the whole
   job, straight after the checkout, and the check sets the same value for every step. The comment stays, with the
   commit's time in it. Test: `test_the_manual_built_twice_with_the_checks_environment_is_the_same_bytes` (red
   before: the two `index.html` differ).
2. **The wheel's zip dates.** Not a difference between two builds: hatchling already writes one fixed date into every
   zip entry (2 February 2020) when `SOURCE_DATE_EPOCH` is not set. With the job-wide value, the entries now carry the
   commit's time, and the check, which builds with the same value, matches release.yml's wheel.
3. **hatchling's version.** pyproject's `[build-system]` asked for any hatchling, so `uv build` takes the newest one
   on PyPI at the time. Built from the same tree with hatchling 1.33.0 (today's) and 1.27.0, the wheels differ in
   `WHEEL` (`Generator: hatchling 1.33.0` against `1.27.0`), `METADATA` (`Metadata-Version: 2.5` and
   `Version: 0.1.0-dev` against `2.4` and `0.1.0.dev0`) and `RECORD`. A rebuild from a tag months later would differ
   the same way. Fix: `requires = ["hatchling==1.33.0"]`, the version today's wheel is built with, so today's wheel is
   unchanged. Test: `test_the_wheels_build_backend_is_pinned_to_one_version` (red before). hatchling's own
   dependencies (packaging, pathspec, pluggy, trove-classifiers) are not pinned; no difference from them was seen.

What did not differ: web/dist (Vite's hashed file names came out the same in both worktrees), the SBOM and the
notices (`licences.py` already derives the SBOM's serial number from its content), `_build.py`, file modes, member
order, and any path: the two worktrees sat at different paths and nothing from either reached the wheel.

## A shortcut that gives another wheel

`--node-modules DIR` links an existing `web/node_modules` instead of running `npm ci`. Linked to the main checkout's
tree (installed from the same lockfile; only optional platform packages are missing from it), both builds agreed with
each other, but 19 of web/dist's chunks got other hashed names than with `npm ci`, and `index.html` changed with
them. Set aside the names, every chunk's content was the same. So Vite's hashes take in where the modules sit, and a
link to a tree outside the worktree moves them. The option is for a quick look; the check's default and release.yml
run `npm ci`.

## The check, at the commit that adds it

On the sandbox (Linux, Node 22.24.0, npm 10.9.9), with `npm ci`:

    rebuilding <commit> twice (SOURCE_DATE_EPOCH=<commit time>)
    build a: /tmp/anora-rebuild-.../a/anora
      npm ci: 7 s
      npm run build: 4 s
      the manual: 1 s
      write_build.py: 0 s
      notices wheel: 1 s
      uv build --wheel: 1 s
    build b: ... (the same steps, the same times)
    <sha256>  a: anora-0.1.0.dev0-py3-none-any.whl, 6717161 bytes
    <sha256>  b: anora-0.1.0.dev0-py3-none-any.whl, 6717161 bytes
    the same SHA-256

release.yml's own steps, run by hand in a third worktree (the run without a tag: format tests, no fixture check)
and then its new step with `--against` that wheel, gave three equal SHA-256s. Not run: on GitHub Actions, where the
check adds two `npm ci` runs (about a minute in all, with the npm cache) to the release job.
