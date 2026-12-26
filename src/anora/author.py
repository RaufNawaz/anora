"""Who is working: a short slug from `git config user.name` in the project folder, else the OS user
name. It namespaces log ids ("<author>-<n>", so two co-authors on two branches never make the same
test id) and is recorded as `by` on log lines and match verdicts. Inside `with fixed("sample"):` every
author() is that name instead (the sample's lines and matches carry `by: "sample"`, never a person)."""
from __future__ import annotations

import getpass
import re
import subprocess
import unicodedata
from contextlib import contextmanager
from contextvars import ContextVar
from functools import cache
from pathlib import Path


def slug(name: str) -> str:
    """'Rauf Nawaz' -> 'rauf-nawaz': ASCII lower case, digits and single hyphens, at most 20 characters."""
    t = "".join(c for c in unicodedata.normalize("NFKD", name) if not unicodedata.combining(c)).lower()
    return re.sub(r"[^a-z0-9]+", "-", t).strip("-")[:20].strip("-")


_FIXED: ContextVar[str | None] = ContextVar("anora_fixed_author", default=None)


@contextmanager
def fixed(name: str):
    """Within the block, author() is slug(name) whatever git or the OS say; outside it, as before."""
    token = _FIXED.set(slug(name))
    try:
        yield
    finally:
        _FIXED.reset(token)


@cache
def _author(folder: str) -> str:
    """The folder's git user.name as a slug, else the login name, else "anon"; cached per folder."""
    try:
        name = subprocess.run(["git", "config", "user.name"], check=False, cwd=folder, capture_output=True, encoding="utf-8",
                              errors="replace", timeout=10).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        name = ""
    if not slug(name):
        try:
            name = getpass.getuser()
        except Exception:  # noqa: BLE001 - no user name at all is not an error, only an anonymous author
            name = ""
    return slug(name) or "anon"


def author(folder) -> str:
    """The author slug for work in `folder` (cached per folder: one git call per process)."""
    if (name := _FIXED.get()) is not None:
        return name
    p = Path(folder)
    return _author(str(p.resolve() if p.is_dir() else Path.cwd()))
