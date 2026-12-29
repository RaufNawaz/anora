"""What belongs to the person, not to a project: user.json in Anora's settings folder (anora.ai.settings.folder():
~/.config/anora, ~/Library/Application Support/anora or %APPDATA%\\anora; ANORA_SETTINGS_DIR in the tests), outside
every project, so nothing of it is committed or packaged.

    {"initials": "rn"}          the prefix of new test ids (Rauf's decision 4: "rn-4"), asked once;
                                "" when the person was asked and chose none (ids keep the author slug)

`anora config initials RN` (anora.cli), PUT /api/user (anora.server.user_routes) and the app's one-field prompt
before the first test is logged write it; anora.author.prefix reads it. Logged ids never change.

recent.json beside it lists the projects the start screen opened (anora.server.launcher), the latest first:

    [{"path": "/home/rn/shrines", "opened": "2027-03-01T09:12:00Z"}, ...]     at most MAX_RECENT

settings.json beside them holds the page's settings (web/src/settingsStore.ts; docs/SPEC_SETTINGS.md Call 6), one
file for every port's page, `anora open`'s and the launcher's alike, read and written through GET and PUT
/api/settings (anora.server.user_routes):

    {"v": 1, "theme": "dark", "text": "large", "accent": {"light": "#1f6feb", "dark": null}, "css": "...",
     "widths": {"data": 720}, "classes": "jenks", ...}

Only the fields of PAGE_CHOICES, accent, css and widths, each with a value it can take; the others the page's defaults.
"""
from __future__ import annotations

import json
import os
import re
import tempfile
import threading
from pathlib import Path

FILE = "user.json"
RECENT_FILE = "recent.json"
MAX_RECENT = 12
RESERVED = {"sample"}               # the sample's ids ("sample-3", decision 21) name no person
_INITIALS = re.compile(r"[a-z]{1,6}")


def path() -> Path:
    """user.json in the settings folder (not created here)."""
    from anora.ai.settings import folder
    return folder() / FILE


def read() -> dict:
    """user.json as a dict; {} when it is missing or unreadable (a broken file is not worth failing a test for)."""
    try:
        got = json.loads(path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return got if isinstance(got, dict) else {}


def initials() -> str | None:
    """The initials new ids take, or None (none set, or the person chose none)."""
    v = read().get("initials")
    return v if isinstance(v, str) and _INITIALS.fullmatch(v) and v not in RESERVED else None


def asked() -> bool:
    """True once the person has been asked (they set initials, or chose none), so the app asks only once."""
    return isinstance(read().get("initials"), str)


def check_initials(text) -> str:
    """The initials as stored (lower case, spaces and dots dropped: "R. N." -> "rn"), "" for none; ValueError with
    the reason otherwise."""
    if not isinstance(text, str):
        raise ValueError("initials are text: 1 to 6 letters, such as RN")  # noqa: TRY004 - one error, its reason said
    t = re.sub(r"[\s.]", "", text).lower()
    if t and not _INITIALS.fullmatch(t):
        raise ValueError(f"{text!r}: initials are 1 to 6 letters a to z, such as RN")
    if t in RESERVED:
        raise ValueError(f"{text!r} is kept for the sample's ids, which name no person; choose your own initials")
    return t


def set_initials(text) -> str:
    """Store the initials (checked by check_initials; "" records that the person chose none) and return them."""
    t = check_initials(text)
    p = path()
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps({**read(), "initials": t}, indent=1, sort_keys=True) + "\n", encoding="utf-8",
                   newline="\n")
    os.replace(tmp, p)              # whole or not at all
    return t


_RECENT_LOCK = threading.Lock()     # add_recent runs on the job worker and on request threads at once
_SETTINGS_LOCK = threading.Lock()   # two pages' changes, each merged into the file as it is


def _write(p: Path, obj) -> None:
    """obj as JSON at p, whole or not at all, through a temporary file of its own."""
    p.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=p.parent, prefix=p.name + ".", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
            f.write(json.dumps(obj, indent=1, sort_keys=True) + "\n")
        os.replace(tmp, p)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def recent_path() -> Path:
    """recent.json in the settings folder (not created here)."""
    return path().with_name(RECENT_FILE)


def recent() -> list[dict]:
    """The projects the start screen opened, the latest first: [{"path", "opened"}]; [] when none or unreadable."""
    try:
        got = json.loads(recent_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return [r for r in got if isinstance(r, dict) and isinstance(r.get("path"), str)] if isinstance(got, list) else []


def add_recent(folder) -> list[dict]:
    """Put the folder (resolved) first in recent.json, once, keeping MAX_RECENT; the list as written."""
    from datetime import UTC, datetime
    key = str(Path(folder).expanduser().resolve())
    when = datetime.now(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")
    with _RECENT_LOCK:
        rows = [{"path": key, "opened": when}, *[r for r in recent() if r["path"] != key]][:MAX_RECENT]
        _write(recent_path(), rows)
    return rows


def forget_recent(folder) -> list[dict]:
    """Take the folder off recent.json (the folder itself is not touched); the list as written."""
    key = str(Path(folder).expanduser().resolve())
    with _RECENT_LOCK:
        rows = [r for r in recent() if r["path"] not in (key, str(folder))]
        _write(recent_path(), rows)
    return rows


# ---- the page's settings -------------------------------------------------------------------------------------------

SETTINGS_FILE = "settings.json"
SETTINGS_VERSION = 1
# Each choice and the values it takes: settingsStore.ts's CHOICES, and classes.ts's CLASS_METHODS for how the map's
# classes are cut (test_settings_file checks they agree).
PAGE_CHOICES = {
    "theme": ("light", "dark", "system"),
    "text": ("small", "medium", "large"),
    "density": ("comfortable", "compact"),
    "corners": ("square", "rounded"),
    "font": ("app", "system", "serif"),
    "motion": ("on", "reduced"),
    "panels": ("docked", "floating"),
    "rail": ("labels", "icons"),
    "basemapSource": ("bundled", "openfreemap", "none"),
    "hexagons": ("auto", "on"),
    "classes": ("quantile", "equal", "jenks", "sd", "box", "percentile"),
}
WIDTHS = (420, 720)                 # Rail.tsx's SNAP_WIDTHS: a section's panel takes one of the two
MAX_CSS = 200_000                   # characters of the person's own CSS
_HEX = re.compile(r"#[0-9a-fA-F]{6}")
_SECTION = re.compile(r"[a-z][a-z0-9-]{0,39}")


def settings_path() -> Path:
    """settings.json in the settings folder (not created here)."""
    return path().with_name(SETTINGS_FILE)


def check_settings(body) -> dict:
    """The known fields of body, each checked; ValueError with the one sentence the page shows for a value a known
    field cannot take. Unknown fields (and "v") are dropped."""
    if not isinstance(body, dict):
        raise ValueError("the settings are one JSON object, such as {\"theme\": \"dark\"}")  # noqa: TRY004
    out: dict = {}
    for k, values in PAGE_CHOICES.items():
        if k in body:
            if body[k] not in values:
                raise ValueError(f"{k} is one of {', '.join(values)}, not {body[k]!r}")
            out[k] = body[k]
    if "accent" in body:
        a = body["accent"]
        if not isinstance(a, dict) or any(a.get(t) is not None and not (isinstance(a.get(t), str)
                                                                         and _HEX.fullmatch(a[t]))
                                          for t in ("light", "dark")):
            raise ValueError('accent is {"light": "#rrggbb" or null, "dark": "#rrggbb" or null}')
        out["accent"] = {t: a.get(t) for t in ("light", "dark")}
    if "css" in body:
        if not isinstance(body["css"], str) or len(body["css"]) > MAX_CSS:
            raise ValueError(f"css is text of at most {MAX_CSS:,} characters")
        out["css"] = body["css"]
    if "widths" in body:
        w = body["widths"]
        if (not isinstance(w, dict) or len(w) > 40
                or any(not _SECTION.fullmatch(str(s)) or v not in WIDTHS or isinstance(v, bool) for s, v in w.items())):
            raise ValueError(f"widths names each section's panel width, {WIDTHS[0]} or {WIDTHS[1]}, such as "
                             f'{{"data": {WIDTHS[1]}}}')
        out["widths"] = dict(w)
    return out


def _held() -> dict | None:
    """settings.json as it is, None when there is none; ValueError, in one sentence, when it is there but cannot be read
    as one JSON object (a change must not overwrite a hand-edited file it could not read). utf-8-sig: Notepad's BOM."""
    p = settings_path()
    try:
        got = json.loads(p.read_text(encoding="utf-8-sig"))
    except FileNotFoundError:
        return None
    except (OSError, ValueError):
        got = None
    if not isinstance(got, dict):
        raise ValueError(f"{p} cannot be read as one JSON object, so it is left as it is: "  # noqa: TRY004
                         "correct or remove it, then change the setting again")
    return got


def _valid(got: dict) -> dict:
    """The fields of a file's object that hold a value the page can take; a hand-edited one it cannot is left out."""
    out = {}
    for k, v in got.items():
        try:
            out.update(check_settings({k: v}))
        except ValueError:
            pass
    return out


def page_settings() -> tuple[dict, bool]:
    """(the settings settings.json holds, each field that is valid; whether the file is there and readable)."""
    try:
        got = _held()
    except ValueError:
        return {}, False
    return ({}, False) if got is None else (_valid(got), True)


def set_page_settings(body) -> dict:
    """Merge the fields body names (checked by check_settings) into settings.json, written whole; what it then holds.
    ValueError for a file there that cannot be read (_held): refused, never overwritten."""
    new = check_settings(body)
    with _SETTINGS_LOCK:
        merged = {**_valid(_held() or {}), **new}
        _write(settings_path(), {"v": SETTINGS_VERSION, **merged})
    return merged
