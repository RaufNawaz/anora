"""The network ledger (PLAN_1_0 0.3, decision 11): every request Anora makes or permits, with its host, time, bytes
and the action that caused it, and never anything of a project (no path, query, body, file, dataset, variable or
prompt: a URL is cut to its host before it reaches this module's file).

    <settings folder>/logs/ledger.jsonl     one JSON object a line, appended; at 2 MB it becomes ledger.jsonl.1
    <settings folder>/network.json          the hosts the person opted into: {"openfreemap": true}

Where, and why there. The settings folder is anora.ai.settings.folder() (%APPDATA%\\anora, ~/Library/Application
Support/anora, ~/.config/anora; ANORA_SETTINGS_DIR in the tests), the folder of ai.json and of the app log
(anora.applog, logs/anora.log), as the vision's table of state puts it ("app log and ledger: logs/ in the same
folder"). Not a project's build/: what left this machine is the person's record, not a study's (`anora new`'s
download and an AI turn made with the person's own key belong to no one project, and one view lists them all), and a
folder outside every project is never committed into a project's git, packaged or exported by accident, whatever a
project's .gitignore says.

A line ("kind" says what it is; a field that does not apply is left out):

    {"t": "2027-03-01T10:00:00Z", "kind": "request", "host": "tiles.example.org", "method": "GET", "status": 200,
     "sent": 0, "received": 5120, "action": "anora new: boundaries from GADM"}
        request   a request Anora's own process made (anora.fetch, the AI connector); "error" instead of "status"
                  when no answer came, both when an answer broke off; sent and received are body bytes
        page      requests the page made to a host it was permitted (the basemap's tiles), counted by the page and
                  reported to the server ("n" requests; "received" when the browser could measure it)
        blocked   a request the page tried and its Content-Security-Policy refused
        grant     a host permitted ("on": true) or withdrawn ("on": false), and by what
        may       a program Anora started that may use the network on its own (a rerun in Stata or R): Anora cannot see
                  its requests, so the line says only that it ran
        install   R packages installed after the person said yes (anora.codegen.runlocal.r_install), from "host"

A ledger that cannot be written never stops what Anora was doing (a warning goes to the app log), as the app log does.
"""
from __future__ import annotations

import contextlib
import contextvars
import json
import logging
import os
import re
import tempfile
import threading
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlparse

LOGS = "logs"
FILE = "ledger.jsonl"
GRANTS = "network.json"
MAX_BYTES = 2_000_000
KINDS = ("request", "page", "blocked", "grant", "may", "install")
FIELDS = ("t", "kind", "host", "method", "status", "error", "sent", "received", "n", "on", "action")
# What a person may opt into, the hosts each lets the page reach, and the sentence Settings shows. OpenFreeMap's style,
# sprites, glyphs and tiles are served from tiles.openfreemap.org: F15's hosts check (web/scripts/verify_hosts.cjs),
# run while OpenFreeMap was the default basemap, allowed it no other host.
OPT_INS = {
    "openfreemap": {"hosts": ("tiles.openfreemap.org",), "label": "OpenFreeMap basemap",
                    "why": "Tile requests show the area on screen to the tile host."},
}
# A label may hold "_" (a Docker or compose service name such as ollama_box); an IDN host is written in its ASCII form.
_HOST = re.compile(r"^[a-z0-9_]([a-z0-9_-]{0,62}[a-z0-9_])?(\.[a-z0-9_]([a-z0-9_-]{0,62}[a-z0-9_])?)*$|^\[?[0-9a-f:.]+\]?$")

_lock = threading.Lock()
_grant_lock = threading.Lock()      # network.json is read, changed and replaced by one thread at a time
_action: contextvars.ContextVar[str | None] = contextvars.ContextVar("anora_ledger_action", default=None)
log = logging.getLogger(__name__)


def folder() -> Path:
    """Anora's settings folder (not created here)."""
    from anora.ai.settings import folder as settings_folder
    return settings_folder()


def path() -> Path:
    """<settings folder>/logs/ledger.jsonl (not created here)."""
    return folder() / LOGS / FILE


def host_of(url: str) -> str:
    """The host of a URL, lower case, and nothing else of it: the path and query may name a project's things. A
    trailing dot is dropped and an IDN host is written in its ASCII (xn--) form."""
    try:
        h = (urlparse(url).hostname or "").lower().rstrip(".")
    except ValueError:
        return ""
    try:
        return h.encode("idna").decode("ascii")
    except UnicodeError:
        return h


def is_host(text) -> bool:
    """True for a plain host name or IP address (what a line's host may be)."""
    return isinstance(text, str) and len(text) <= 253 and bool(_HOST.match(text))


@contextlib.contextmanager
def because(action: str):
    """Within the block, requests that name no action of their own are written as caused by `action`."""
    token = _action.set(action)
    try:
        yield
    finally:
        _action.reset(token)


def cause(default: str) -> str:
    """The action of the innermost `because` block, else default."""
    return _action.get() or default


def _now() -> str:
    """The current UTC time to the second, ISO 8601 with Z."""
    return datetime.now(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def record(kind: str, action: str, **fields) -> dict | None:
    """Append one line (see the module's docstring) and return it; None when it could not be written. `host` must be a
    host, never a URL; fields not in FIELDS are refused, so no caller can put anything else in the ledger."""
    if kind not in KINDS:
        raise ValueError(f"unknown ledger kind {kind!r}")
    extra = set(fields) - set(FIELDS)
    if extra:
        raise ValueError(f"not a ledger field: {', '.join(sorted(extra))}")
    if "host" in fields and fields["host"] and not is_host(fields["host"]):
        raise ValueError(f"not a host: {fields['host']!r}")
    line = {"t": _now(), "kind": kind, **{k: v for k, v in fields.items() if v is not None}, "action": action}
    p = path()
    try:
        with _lock:
            p.parent.mkdir(parents=True, exist_ok=True)
            if p.is_file() and p.stat().st_size > MAX_BYTES:
                os.replace(p, p.with_name(FILE + ".1"))
            with p.open("a", encoding="utf-8", newline="\n") as f:
                f.write(json.dumps({k: line[k] for k in FIELDS if k in line}, ensure_ascii=False) + "\n")
    except OSError as e:
        log.warning("could not write the network ledger at %s: %s", p, type(e).__name__)
        return None
    return line


def request(method: str, url: str, action: str, *, status: int | None = None, error: str | None = None,
            sent: int | None = None, received: int | None = None) -> dict | None:
    """A request Anora's process made to url (only its host is written). It never raises for the host: one the
    request used but this module cannot write as a host name is left out of the line (a warning in the app log)."""
    host = host_of(url)
    if host and not is_host(host):
        log.warning("the network ledger cannot write a request's host as a host name; the line leaves it out")
        host = None
    return record("request", action, host=host, method=method.upper(), status=status, error=error,
                  sent=sent, received=received)


def read(limit: int = 500) -> list[dict]:
    """The last `limit` lines, newest first (the current file, then the one before it); unreadable lines skipped."""
    out: list[dict] = []
    for p in (path(), path().with_name(FILE + ".1")):
        try:
            lines = p.read_text(encoding="utf-8").splitlines()
        except OSError:
            continue
        for raw in reversed(lines):
            try:
                got = json.loads(raw)
            except ValueError:
                continue
            if isinstance(got, dict):
                out.append(got)
            if len(out) >= limit:
                return out
    return out


# ---- what the person opted into ---------------------------------------------------------------------------------

def grants() -> dict[str, bool]:
    """{opt-in name: True or False} for every name in OPT_INS; False when not chosen or network.json is unreadable."""
    try:
        got = json.loads((folder() / GRANTS).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        got = {}
    if not isinstance(got, dict):
        got = {}
    return {name: got.get(name) is True for name in OPT_INS}


def grant(name: str, on: bool, action: str) -> dict[str, bool]:
    """Permit (on) or withdraw an opt-in, written whole to network.json, and a grant line per host when it changed.
    One thread at a time, each through a temporary file of its own; OSError when the file cannot be written."""
    if name not in OPT_INS:
        raise ValueError(f"unknown opt-in {name!r}; one of {', '.join(OPT_INS)}")
    with _grant_lock:
        now = grants()
        if now[name] == bool(on):
            return now
        now[name] = bool(on)
        p = folder() / GRANTS
        p.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(prefix=GRANTS + ".", suffix=".tmp", dir=p.parent)
        try:
            with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
                f.write(json.dumps(now, indent=1, sort_keys=True) + "\n")
            os.replace(tmp, p)
        except BaseException:
            with contextlib.suppress(OSError):
                os.unlink(tmp)
            raise
        for h in OPT_INS[name]["hosts"]:
            record("grant", action, host=h, on=bool(on))
    return now


def permitted_hosts() -> list[str]:
    """The hosts the page may reach besides its own, from the opt-ins granted."""
    g = grants()
    return [h for name, spec in OPT_INS.items() if g[name] for h in spec["hosts"]]


def csp(script_hashes: tuple[str, ...] = ()) -> str:
    """The Content-Security-Policy every served page carries: nothing but this server, plus the hosts opted into for
    connect-src and img-src. blob: workers are MapLibre's and Monaco's; data: and blob: images and data: fonts are made
    in the page and contact no host; 'unsafe-inline' styles because React, MapLibre and Monaco set style attributes
    and the person's own CSS is a <style> element (Settings, "Your CSS"). script_hashes: the 'sha256-...' sources of the
    served index.html's inline script (the settings applied before the first paint)."""
    hosts = " ".join(f"https://{h}" for h in permitted_hosts())
    extra = f" {hosts}" if hosts else ""
    scripts = "".join(f" '{h}'" for h in script_hashes)
    return ("default-src 'self'; "
            f"script-src 'self'{scripts}; "
            "worker-src 'self' blob:; "
            "style-src 'self' 'unsafe-inline'; "
            f"img-src 'self' data: blob:{extra}; "
            "font-src 'self' data:; "
            f"connect-src 'self'{extra}; "
            "object-src 'none'; base-uri 'self'; form-action 'self'; frame-ancestors 'self'")
