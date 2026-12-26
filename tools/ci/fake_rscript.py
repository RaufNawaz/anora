#!/usr/bin/env python3
"""A stand-in Rscript for the privacy test (docs/PLAN_1_0.md 0.3, the network ledger; web/scripts/verify_hosts.cjs):
CI has no R, and the check is that Anora itself contacts no host but 127.0.0.1 with R's packages absent, after the
person's yes to install them, and present. It contacts no host, so what it proves is Anora's side of the R path, not
R's own requests (which Anora lists as "may use the network" and cannot see).

    ANORA_RSCRIPT=tools/ci/fake_rscript.py FAKE_R_STATE=/tmp/ci/r-installed anora open ...

sandwich and lmtest are missing until FAKE_R_STATE exists; install.packages (anora.codegen.runlocal.r_install) prints
the repository R would use, as R_INSTALL does, and makes FAKE_R_STATE. `--version` prints a version; a script run
prints nothing (the run's comparison then fails, which the check does not mind: it counts hosts).
"""
from __future__ import annotations

import os
import sys
from pathlib import Path


def main(args: list[str]) -> int:
    """Answer one Rscript call."""
    state = Path(os.environ.get("FAKE_R_STATE") or Path(__file__).with_name(".fake_r_installed"))
    if args[:1] == ["--version"]:
        print("Rscript (R) version 4.4.1 (2024-06-14)")
    elif args[:1] == ["-e"] and "install.packages" in args[1]:
        print("ANORA_REPOS https://cloud.r-project.org")
        state.write_text("installed\n", encoding="utf-8")
    elif args[:1] == ["-e"] and "requireNamespace" in args[1] and not state.exists():
        print("sandwich")
        print("lmtest")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
