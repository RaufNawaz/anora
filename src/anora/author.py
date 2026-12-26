"""Who is working: a short slug from `git config user.name` in the project folder, else the OS user
name. It namespaces log ids ("<author>-<n>", so two co-authors on two branches never make the same
test id) and is recorded as `by` on log lines and match verdicts. Inside `with fixed("sample"):` every
author() is that name instead (the sample's lines and matches carry `by: "sample"`, never a person).

With initials set (anora.userconf; Rauf's decision 4), a new id takes them instead of the slug ("rn-4"), while
`by` stays the slug; prefix() grows them when the log already holds ids of that prefix by another author."""
from __future__ import annotations

import getpass
import re
import subprocess
import unicodedata
from contextlib import contextmanager
from contextvars import ContextVar
from functools import cache
from itertools import count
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


def _grown(initials: str, who: str):
    """initials, then initials with each next letter of who after the word its last initial starts ("rn" for
    "rauf-nawaz": "rna", "rnaw", ...; all of who's letters when no word starts so), then initials and 2, 3, ..."""
    words = [w for w in who.split("-") if w]
    hit = next((k for k in range(len(words) - 1, -1, -1) if words[k][0] == initials[-1]), None)
    tail = "".join(words) if hit is None else words[hit][1:] + "".join(words[hit + 1:])
    yield initials
    yield from (initials + tail[:k] for k in range(1, len(tail) + 1))
    yield from (f"{initials}{n}" for n in count(2))


def prefix(log: list[dict], who: str) -> str:
    """The prefix of who's next test id in log (read_log's entries): who itself when no initials are set or inside
    fixed() (today's ids exactly; the sample's "sample"); else the initials, grown (_grown) while the log holds ids of
    that prefix by another author. Ids already logged never change."""
    from anora.userconf import initials
    mine = _FIXED.get() is None and initials()
    if not mine:
        return who
    taken = {i.rsplit("-", 1)[0] for e in log if isinstance(i := e.get("id"), str) and e.get("by") != who
             and i.rsplit("-", 1)[-1].isdigit()}
    return next(p for p in _grown(mine, who) if p not in taken)
