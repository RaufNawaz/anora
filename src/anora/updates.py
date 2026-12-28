"""Update checks (PLAN_1_0 P6; decision 15, Rauf, 27 Dec 2026: "Never unasked; asked once, off by default").

A check asks one host one question, and only when called: the release feed's latest release, compared with this
Anora's version. Two things call it:

- "Check for updates" in Settings, About (POST /api/updates/check, anora.server.update_routes), each time it is
  pressed;
- the automatic check, only once the person said yes to it: at most once a day, when the page opens. Until they
  answer, the setting is "ask", which behaves as off. The page asks once, on a launch a whole day or more after
  Anora was first opened here (never in the first session, never over a dialog), and after either answer never
  again; Settings changes it.

What is sent: a GET of the feed's address with the User-Agent "anora-update-check" and nothing of this computer, the
person or a project (no query, cookie or version). What is written: one network-ledger line a check (anora.ledger),
its host, status or error, bytes, and in its action what the answer was. A check never downloads or installs
anything: the answer is the latest version, whether it is newer, its release page and the date it was published.
Door A updates as the manual's Install page says (uv tool uninstall anora, then the new files); door B (the desktop
app, whose sidecar sets ANORA_DESKTOP=1, so state() says "door": "desktop") is shown the same link and told to install
the new release's desktop app from it, never the uv command. There is no Tauri updater: it needs signed builds, and signing is not decided (decision
8), so the desktop app never updates itself.

The feed. GitHub's REST "latest release" for the repository pyproject.toml names under [project.urls] (Repository),
read from the installed package's metadata (a source checkout's pyproject.toml when the metadata names none), so the
address is written once. ANORA_UPDATE_FEED overrides it: another address (https, or http on this machine only, for
the tests' stub feed), or "off", which turns every check off on this computer and asks nothing. Anora has no other
setting that turns the network off.

    <settings folder>/updates.json     {"auto": "on" | "off" (absent: not yet asked), "first_seen": the first time
                                        the page asked this module anything, "last_auto": the last automatic check}

In the settings folder (anora.ai.settings.folder()), beside network.json, outside every project, so nothing of it is
committed or packaged; Remove Anora's settings takes it (anora.userstate).
"""
from __future__ import annotations

import contextlib
import json
import os
import re
import tempfile
import threading
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from urllib.parse import urlsplit

from anora import ledger

FILE = "updates.json"
FEED_ENV = "ANORA_UPDATE_FEED"
DESKTOP_ENV = "ANORA_DESKTOP"     # "1": served by the desktop app's sidecar (desktop/sidecar/anora_sidecar.py)
STATES = ("ask", "on", "off")
DAY = timedelta(hours=24)
TIMEOUT_S = 10.0                  # seconds for the whole answer (_ask); the connection gets 5 of them
USER_AGENT = "anora-update-check"
MAX_BYTES = 1 << 20
ACTIONS = {False: "Check for updates, in Settings: About", True: "the daily automatic update check you turned on"}
_GITHUB = re.compile(r"^https://github\.com/([A-Za-z0-9-]+)/([A-Za-z0-9._-]+?)(?:\.git)?/?$")
_lock = threading.Lock()


class UpdateError(Exception):
    """A check that asked and got no answer it could use: the message says why, in one sentence."""


class NotAllowed(UpdateError):
    """A check that may not ask: the automatic check is not on, or ANORA_UPDATE_FEED is off. Nothing was sent."""


def _now() -> datetime:
    return datetime.now(UTC)


def _iso(t: datetime) -> str:
    return t.astimezone(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _parse(text) -> datetime | None:
    try:
        return datetime.fromisoformat(str(text)).astimezone(UTC)
    except ValueError:
        return None


# ---- the feed --------------------------------------------------------------------------------------------------

def _urls_from_metadata() -> list[str]:
    from importlib import metadata
    try:
        return metadata.metadata("anora").get_all("Project-URL") or []
    except metadata.PackageNotFoundError:
        return []


def _urls_from_checkout() -> list[str]:
    """[project.urls] of the pyproject.toml beside this source tree (src/anora/../../), when it is Anora's."""
    import tomllib
    p = Path(__file__).resolve().parents[2] / "pyproject.toml"
    try:
        project = tomllib.loads(p.read_text(encoding="utf-8")).get("project", {})
    except (OSError, ValueError):
        return []
    return [f"{k}, {v}" for k, v in project.get("urls", {}).items()] if project.get("name") == "anora" else []


def repository() -> str | None:
    """"owner/name" of the GitHub repository pyproject names as Repository, or None."""
    for urls in (_urls_from_metadata(), _urls_from_checkout()):
        for entry in urls:
            label, _, url = entry.partition(",")
            m = _GITHUB.match(url.strip())
            if label.strip().lower() == "repository" and m:
                return f"{m.group(1)}/{m.group(2)}"
    return None


def _local(host: str) -> bool:
    return host in ("localhost", "127.0.0.1", "::1")


def feed_url() -> str | None:
    """The address a check asks; None when ANORA_UPDATE_FEED is "off" or no repository is named. UpdateError for an
    override that is not https (or http on this machine)."""
    env = os.environ.get(FEED_ENV, "").strip()
    if env.lower() == "off":
        return None
    if env:
        parts = urlsplit(env)
        if not (parts.scheme == "https" or (parts.scheme == "http" and _local(parts.hostname or ""))):
            raise UpdateError(f"{FEED_ENV} must be an https address (or http on this computer), not {env!r}")
        return env
    repo = repository()
    return f"https://api.github.com/repos/{repo}/releases/latest" if repo else None


def _off_reason() -> str | None:
    """Why no check may ask, or None."""
    if os.environ.get(FEED_ENV, "").strip().lower() == "off":
        return f"update checks are turned off on this computer ({FEED_ENV}=off)"
    try:
        if feed_url() is None:
            return "this Anora names no repository to check for releases"
    except UpdateError as e:
        return str(e)
    return None


# ---- versions --------------------------------------------------------------------------------------------------

def _version(text: str):
    from packaging.version import InvalidVersion, Version  # packaging comes with statsmodels, a dependency
    try:
        return Version(text)
    except InvalidVersion:
        raise UpdateError(f"{text!r} is not a version number") from None


def is_newer(current: str, tag: str) -> bool:
    """True when the release tagged `tag` ("v0.2.0") is newer than `current` in PEP 440's order (0.1.0.dev0 < 0.1.0rc1
    < 0.1.0; this build's "0.1.0-dev" is 0.1.0.dev0). UpdateError when the tag is not a version."""
    t = tag.strip()
    t = t[1:] if t[:1] in ("v", "V") else t
    try:
        latest = _version(t)
    except UpdateError:
        raise UpdateError(f"the latest release's tag, {tag!r}, is not a version number") from None
    return latest > _version(current)


# ---- the setting -----------------------------------------------------------------------------------------------

def path() -> Path:
    """updates.json in the settings folder (not created here)."""
    return ledger.folder() / FILE


def _read() -> dict:
    try:
        got = json.loads(path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return got if isinstance(got, dict) else {}


def _write(obj: dict) -> None:
    p = path()
    p.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=FILE + ".", suffix=".tmp", dir=p.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
            f.write(json.dumps(obj, indent=1, sort_keys=True) + "\n")
        os.replace(tmp, p)
    except BaseException:
        with contextlib.suppress(OSError):
            os.unlink(tmp)
        raise


def _auto(held: dict) -> str:
    return held["auto"] if held.get("auto") in ("on", "off") else "ask"


def state(now: datetime | None = None) -> dict:
    """What the page needs when it opens: {"auto": "ask" | "on" | "off", "ask": whether to ask the one question now (a
    whole day after first_seen, so never in the first session, whatever the time zone), "due": whether an automatic
    check would ask now, "current": this version, "host": the feed's host or None, "off": why no check may ask, or
    None, "door": "desktop" (the desktop app) or "package" (installed with uv)}. The first call records first_seen (a
    file that cannot be written is let be)."""
    import anora
    now = now or _now()
    with _lock:
        held = _read()
        first = _parse(held.get("first_seen"))
        if first is None:
            first = now
            with contextlib.suppress(OSError):
                _write({**held, "first_seen": _iso(now)})
    off = _off_reason()
    auto = _auto(held)
    last = _parse(held.get("last_auto"))
    return {"auto": auto, "ask": auto == "ask" and off is None and now - first >= DAY,
            "due": auto == "on" and off is None and not (last is not None and timedelta(0) <= now - last < DAY),
            "current": anora.__version__, "host": None if off else ledger.host_of(feed_url() or ""), "off": off,
            "door": "desktop" if os.environ.get(DESKTOP_ENV) == "1" else "package"}


def set_auto(value: str, action: str) -> str:
    """Turn the automatic check on or off (the person's answer); a ledger grant line, naming the feed's host, when it
    changes. ValueError for any other value: once answered, never "not asked" again. OSError when it cannot be kept."""
    if value not in ("on", "off"):
        raise ValueError('the automatic check is "on" or "off"')
    with _lock:
        held = _read()
        if held.get("auto") == value:
            return value
        _write({**held, "auto": value})
    try:
        host = ledger.host_of(feed_url() or "") or None
    except UpdateError:
        host = None
    ledger.record("grant", f"{ACTIONS[True]}: {'turned on' if value == 'on' else 'turned off'} ({action})",
                  host=host, on=value == "on")
    return value


# ---- a check ---------------------------------------------------------------------------------------------------

def _ask(url: str) -> tuple[int, str, bytes]:
    """The feed's status, final address and body, through the OS's proxy and trust store, as the AI connector asks.
    TIMEOUT_S bounds the whole answer, not each read: the request runs in its own thread, which stops reading at the
    deadline, and the check stops waiting for it then (httpx.ReadTimeout), so a feed that sends a little at a time, or
    its headers slowly, cannot hold a check longer. The body is read up to MAX_BYTES and one chunk more, no further."""
    import httpx

    from anora import netsettings
    deadline = time.monotonic() + TIMEOUT_S
    got: dict = {}

    def run() -> None:
        timeout = httpx.Timeout(TIMEOUT_S, connect=min(5.0, TIMEOUT_S))
        headers = {"User-Agent": USER_AGENT, "Accept": "application/vnd.github+json"}
        try:
            with httpx.Client(timeout=timeout, trust_env=False, follow_redirects=True,
                              proxy=netsettings.proxy_for(url), verify=netsettings.ssl_context()) as client, \
                    client.stream("GET", url, headers=headers) as r:
                body = bytearray()
                for chunk in r.iter_bytes():
                    body += chunk
                    if time.monotonic() > deadline:
                        return                                          # the check has stopped waiting
                    if len(body) > MAX_BYTES:
                        break
                got["answer"] = (r.status_code, str(r.url), bytes(body))
        except Exception as e:  # noqa: BLE001 - raised again in the check's own thread, as it would be there
            got["error"] = e

    worker = threading.Thread(target=run, daemon=True, name="anora-update-check")
    worker.start()
    worker.join(TIMEOUT_S)
    if "error" in got:
        raise got["error"]
    if "answer" not in got:                                             # still reading, or stopped at the deadline
        raise httpx.ReadTimeout(f"no whole answer within {TIMEOUT_S:g} seconds")
    return got["answer"]


def _release(final: str, body: bytes) -> dict:
    """The tag, page and date of a feed's answer; UpdateError when it is not a release (or longer than MAX_BYTES)."""
    try:
        data = json.loads(body) if len(body) <= MAX_BYTES else None
    except ValueError:
        data = None
    page = data.get("html_url") if isinstance(data, dict) else None
    if (not isinstance(data, dict) or not isinstance(data.get("tag_name"), str)
            or not isinstance(page, str) or urlsplit(page).scheme not in ("https", "http")):
        raise UpdateError(f"{ledger.host_of(final)}'s answer is not a release Anora can read")
    published = _parse(data.get("published_at"))
    return {"tag": data["tag_name"], "url": page, "published": published.date().isoformat() if published else None}


def check(auto: bool = False, now: datetime | None = None) -> dict:
    """Ask the feed for its latest release (see the module's docstring): {"checked": True, "current", "latest",
    "newer", "url", "published", "host", "t"}. auto: the automatic check, which asks only when on and at most once a
    day ({"checked": False, "next": when it may} when it asked within the day). NotAllowed when it may not ask;
    UpdateError, the reason in one sentence, when the feed gave no answer it could use. One ledger line a request."""
    import httpx

    import anora
    now = now or _now()
    off = _off_reason()
    if off:
        raise NotAllowed(f"{off}: nothing was asked")
    url = feed_url()
    host = ledger.host_of(url)
    if auto:
        with _lock:
            held = _read()
            if _auto(held) != "on":
                raise NotAllowed("the automatic update check is off until you turn it on: nothing was asked")
            last = _parse(held.get("last_auto"))
            if last is not None and timedelta(0) <= now - last < DAY:
                return {"checked": False, "next": _iso(last + DAY)}
            _write({**held, "last_auto": _iso(now)})       # before asking: a failure also waits a day
    action = ACTIONS[auto]
    current = anora.__version__
    try:
        status, final, body = _ask(url)
    except httpx.TimeoutException as e:
        ledger.request("GET", url, f"{action}; no answer", error=type(e).__name__)
        raise UpdateError(f"{host} did not answer within {TIMEOUT_S:g} seconds; try again later") from None
    except httpx.ProxyError as e:
        ledger.request("GET", url, f"{action}; no answer", error=type(e).__name__)
        raise UpdateError(f"a proxy refused the connection to {host}") from None
    except (httpx.HTTPError, httpx.InvalidURL, ValueError) as e:      # ValueError: a proxy httpx cannot use
        ledger.request("GET", url, f"{action}; no answer", error=type(e).__name__)
        raise UpdateError(f"Anora could not reach {host}: no network, or a proxy blocks it") from None
    note = {"status": status, "sent": 0, "received": len(body)}
    if status >= 400:
        ledger.request("GET", url, f"{action}; refused (HTTP {status})", **note)
        if status == 404:
            raise UpdateError(f"{host} has no published release to show (HTTP 404)")
        if status in (403, 429):
            raise UpdateError(f"{host} refused the check (HTTP {status}); try again later")
        raise UpdateError(f"{host} answered HTTP {status}; try again later")
    try:
        rel = _release(final, body)
        newer = is_newer(current, rel["tag"])
    except UpdateError:
        ledger.request("GET", url, f"{action}; the answer is not a release Anora can read", **note)
        raise
    latest = rel["tag"][1:] if rel["tag"][:1] in ("v", "V") else rel["tag"]
    said = f"{latest} is newer than this {current}" if newer else f"no newer version (latest {latest}, this {current})"
    ledger.request("GET", url, f"{action}; the answer: {said}", **note)
    return {"checked": True, "current": current, "latest": latest, "newer": newer, "url": rel["url"],
            "published": rel["published"], "host": host, "t": _iso(now)}
