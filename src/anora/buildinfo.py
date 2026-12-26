"""Which Anora this is: the version, and for a release build the commit and uv.lock it was built from.

The release job (PLAN_1_0 A3) writes src/anora/_build.py before it builds the wheel, with two strings:
COMMIT (the commit's 40 hex) and LOCK (the SHA-256 of uv.lock, 64 hex). A checkout has no _build.py
(.gitignore keeps it out of git), so its commit and lock are None and `anora --version` says
"from a checkout".
"""
from __future__ import annotations

import importlib

from anora import __version__


def build_info() -> dict:
    """{"version", "commit", "lock"}: commit and lock from anora._build, None in a checkout."""
    try:
        b = importlib.import_module("anora._build")
    except ImportError:
        return {"version": __version__, "commit": None, "lock": None}
    return {"version": __version__, "commit": b.COMMIT, "lock": b.LOCK}


def version_line() -> str:
    """What `anora --version` prints: "anora 0.1.0 (commit 0123456789ab, lock abababababab)"."""
    b = build_info()
    if b["commit"] is None:
        return f"anora {b['version']} (from a checkout)"
    return f"anora {b['version']} (commit {b['commit'][:12]}, lock {b['lock'][:12]})"
