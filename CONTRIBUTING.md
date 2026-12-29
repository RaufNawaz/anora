# Contributing to Anora

Anora's repository is private, and its licence is not chosen yet. Decision 9 (Rauf, 27 December 2026; docs/PLAN_1_0.md):
private now; open source on GitHub later, and perhaps a paid edition after that; the licence is chosen when the
repository opens. Until then the copyright in Anora's own code stays whole with Rauf Nawaz, so that any of those routes
stays open: a permissive licence, a copyleft one, or a paid edition beside an open one. There is no LICENSE file and no
licence line in `pyproject.toml` or `CITATION.cff`, on purpose (`tests/unit/test_licences.py` holds that).

To report a problem or suggest something rather than change the code: [docs/SUPPORT.md](docs/SUPPORT.md) (a draft).

## Outside contributions need a signed agreement first

**Call (decision 9): outside contributions are not accepted without a signed contributor agreement that lets Rauf
relicense them.** A contributor agreement will be required before any change from anyone other than Rauf is merged:
code, tests, documentation, translations, data or designs. It will let Rauf publish the contribution under any licence
he chooses for Anora, open source or paid, now or later (whether by a licence grant or an assignment is his to rule);
it is not written yet, and until it exists such changes wait in their pull request. The collaborator's changes are
contributions in this sense. Changes made by the AI-assisted lanes that Rauf or the collaborator start and review
(docs/PLAN_1_0.md, "Who does what") come in under that person's name and are covered as theirs.

## What every change keeps to

- The rules for every task in docs/PLAN_1_0.md ("Rules for every task"), and the set-up in docs/SETUP.md.
- **Dependencies.** A new package, or a new version of one, in `uv.lock`, `web/package-lock.json`,
  `desktop/package-lock.json` or `desktop/src-tauri/Cargo.lock` needs its licence read: `python
  tools/release/licences.py inventory --network`, then `check` (CI runs it). A strong-copyleft (GPL, AGPL,
  Sleepycat) or unknown licence goes into `tools/release/licence_allowlist.toml` only with a reason and Rauf's ruling,
  since one could close a route (docs/findings/licences.md).
- **Data.** GADM's boundaries may not be redistributed, and the Pakistan fixtures under `tests/parity/pakistan/` embed
  data that must never be made public. Never commit a downloaded boundary file or data whose licence does not allow
  publication; `tools/release/public_tree.py` builds the future public tree without them and checks it.
