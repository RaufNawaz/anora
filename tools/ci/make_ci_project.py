"""Build Testland offline: CI's project for the browser checks that write a plan (docs/PLAN_1_0.md, F2, F5).

    python tools/ci/make_ci_project.py FOLDER

Testland, as web/scripts/fixtures/make_testland.py builds it: 36 named one-degree districts D<c><r> (60-66 E,
40-46 N, c the column, r the row) in three provinces P0-P2 of two columns each, level 0 their union. The boundaries
are written as two GeoPackages beside FOLDER (FOLDER-sources/, which the project's sources.tsv names) and go
through the real `anora new --provider local` and `anora frame build`, so the checks, the display files and
anora.toml are the ones a person's project has; H3 resolution 5 gives 1,094 hexagons. Nothing is imported: the
browser checks CI gives it (tools/ci/browser_checks.sh's NO_PLAN, which `anora demo`'s sealed plan refuses; every
other check runs on the sample) run on a fresh copy of it with VERIFY_FIXTURE=web/scripts/fixtures/testland.json,
whose CSVs they import themselves (or `node web/scripts/fixture.cjs <server url>` imports for them). Every name and
value is made up. Nothing is fetched.

Exit 0 when built; 2 when FOLDER exists; otherwise the failing anora command's exit code.
"""
from __future__ import annotations

import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "web" / "scripts" / "fixtures"))


def main(argv: list[str] | None = None) -> int:
    import make_testland

    args = sys.argv[1:] if argv is None else argv
    if len(args) != 1:
        print(__doc__.strip().splitlines()[2].strip(), file=sys.stderr)
        return 2
    folder = Path(args[0]).resolve()
    if folder.exists():
        print(f"{folder} already exists; the CI project is built into a new folder", file=sys.stderr)
        return 2
    code = make_testland.build(folder.parent / f"{folder.name}-sources", folder)
    if code != 0:
        print(f"make_ci_project: building Testland exited {code}", file=sys.stderr)
        return code
    print(f"CI project: {folder}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
