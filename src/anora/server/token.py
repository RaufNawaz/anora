"""A launch's session: the one-time link and its cookie (Rauf's ruling of 27 December 2026; it replaces PLAN_1_0 0.4
LAUNCH-TOKEN's token in the served page, which any program on the machine, another OS user's included, got with one
GET). Each server start makes one Session (`anora open`'s serve, and `anora start`'s launcher, whose mounted project
takes the launcher's: one per process, since the start screen and the project it opens share one origin): a secret and
one-time codes. The address the server opens in the browser and prints is a one-time link, `?once=<code>` after the
page's path; the server answers it (`link_answer`, run by the write guard) by setting a cookie holding the secret and
sending the browser on (303) to the same address without the code (the rest of the query kept; the hash, which never
reaches the server, is kept by the browser across a redirect whose Location has none). A code is single-use and lives
LINK_SECONDS; a second browser or a used or late code gets LINK_USED_PAGE, which says how to get a new link (Enter in
the terminal where Anora runs prints one, `offer_new_links`; or `anora open` again). The cookie is named for the port
(`anora_<port>`: browsers keep cookies per host, not per port, so two Anoras on 127.0.0.1 would otherwise overwrite
each other's), HttpOnly (the page's scripts never read it), SameSite=Strict, Path=/ (so it covers /p/<id>/ under the
launcher), with no Secure flag (the address is http://127.0.0.1) and a Max-Age of 30 days (it is worth nothing once
this launch stops, so reopening the browser while Anora runs keeps a working page). The write guard
(anora.server.app.WriteGuard) refuses a change whose cookie is not this launch's (`holds`, in constant time) and one
without the header `X-Anora: 1` (`matches`): the cookie alone does not show a request came from Anora's own page,
since a browser sends it with requests from every page of the same site, and a page on another port of 127.0.0.1 is
the same site; the custom header cannot be sent by a form, nor by another origin's script without a CORS preflight,
which the server never grants (the Origin check covers the same ground where a browser sends Origin).

What it does not keep out (docs/SPEC_LAUNCHER.md): the one-time link is briefly on the command line of the browser the
server starts, where other users of the machine can read it (`ps`), and one who opens it first takes the session (the
person then sees "link used"); a program listening on another port of 127.0.0.1 that the person's browser visits is
sent the cookie (browsers do not keep cookies apart by port). The secret and the codes are never written to a file,
the log or the problem report."""
from __future__ import annotations

import errno
import hmac
import os
import secrets
import signal
import sys
import threading
import time

PARAM = "once"                    # the one-time link's query parameter (no route of Anora's uses it)
LINK_SECONDS = 120                # how long a code is good for, used or not
COOKIE_AGE = 30 * 24 * 3600
HEADER = "1"                      # X-Anora's value: a custom header, not a secret
READ_ONLY = ("refused: this page can only read, since this browser holds no key for this Anora; open the one-time link "
             "printed by `anora open` or `anora start` in its terminal (Enter there prints a new one)")
LINK_USED_PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><title>Anora: this link was used</title></head>
<body style="font-family: system-ui, sans-serif; max-width: 40rem; margin: 3rem auto; line-height: 1.5">
<h1>This one-time link was used</h1>
<p>Each link Anora prints opens one browser once, within two minutes; this one was used already, or it is older.</p>
<p>For a new link, press Enter in the terminal where Anora runs (it prints one), or stop Anora there with Ctrl+C and run
<code>anora open</code> (or <code>anora start</code>) again.</p></body></html>
"""


def new() -> str:
    """A new launch's secret: 32 random bytes as URL-safe base64 (43 characters)."""
    return secrets.token_urlsafe(32)


def matches(sent: str | None) -> bool:
    """True when the header X-Anora sent is the one Anora's page sends."""
    return sent == HEADER


def cookie_name(port: int | None) -> str:
    """The cookie's name for a server on this port."""
    return f"anora_{port}" if port else "anora"


class Session:
    """One launch's secret and its one-time codes (see the module's docstring)."""

    def __init__(self):
        """A new secret, no code yet."""
        self.secret = new()
        self._codes: dict[str, float] = {}         # code -> when it stops being good (time.monotonic)
        self._lock = threading.Lock()

    def code(self) -> str:
        """A new one-time code, good once within LINK_SECONDS."""
        c = secrets.token_urlsafe(16)
        now = time.monotonic()
        with self._lock:
            self._codes = {k: t for k, t in self._codes.items() if t >= now}
            self._codes[c] = now + LINK_SECONDS
        return c

    def link(self, url: str) -> str:
        """The one-time link to url (a page's address with no query)."""
        return f"{url}?{PARAM}={self.code()}"

    def redeem(self, code: str) -> bool:
        """True, once, for a code this session made that is still good (each compared in constant time)."""
        now = time.monotonic()
        with self._lock:
            hit = next((k for k in list(self._codes) if hmac.compare_digest(k.encode(), code.encode())), None)
            return hit is not None and self._codes.pop(hit) >= now

    def holds(self, cookie_header: str | None, port: int | None) -> bool:
        """True when the request's Cookie header carries this launch's secret under this port's name."""
        name = cookie_name(port)
        sent = [v.strip() for k, _, v in (c.strip().partition("=") for c in (cookie_header or "").split(";")) if k == name]
        return any(hmac.compare_digest(v.encode("latin-1", "replace"), self.secret.encode()) for v in sent)

    def set_cookie(self, port: int | None) -> str:
        """The Set-Cookie header's value giving this launch's secret to the browser."""
        return f"{cookie_name(port)}={self.secret}; Max-Age={COOKIE_AGE}; Path=/; HttpOnly; SameSite=Strict"


def link_answer(session: Session, scope) -> tuple[int, list[tuple[bytes, bytes]], bytes] | None:
    """For a GET or HEAD carrying ?once=: (status, headers, body), a 303 to the same address without the code (setting
    the cookie when the code is good) or 403 with LINK_USED_PAGE; None for every other request."""
    query = scope.get("query_string", b"").decode("latin-1")
    parts = query.split("&") if query else []
    codes = [p.partition("=")[2] for p in parts if p.partition("=")[0] == PARAM]
    if not codes:
        return None
    h = {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in scope.get("headers", [])}
    server = scope.get("server")
    port = server[1] if server else None
    headers = [(b"cache-control", b"no-store"), (b"referrer-policy", b"no-referrer")]
    good = session.redeem(codes[0])
    if not good and not session.holds(h.get("cookie"), port):
        body = LINK_USED_PAGE.encode("utf-8")
        return 403, [*headers, (b"content-type", b"text/html; charset=utf-8"),
                     (b"content-length", str(len(body)).encode())], body
    rest = "&".join(p for p in parts if p.partition("=")[0] != PARAM)
    path = (scope.get("raw_path") or scope["path"].encode("utf-8")).decode("latin-1").partition("?")[0]
    headers.append((b"location", (path + (f"?{rest}" if rest else "")).encode("latin-1")))
    if good:
        headers.append((b"set-cookie", session.set_cookie(port).encode("latin-1")))
    return 303, [*headers, (b"content-length", b"0")], b""


def offer_new_links(session: Session, url: str) -> threading.Thread | None:
    """When the server runs in a terminal: each Enter typed there prints a new one-time link (a person at that terminal
    is the person who started Anora); nothing when its input is not a terminal (a script). The terminal is read only
    while the server is its foreground job: a background job (`anora open &`, or Ctrl+Z then `bg`) keeps the terminal
    as its input, and reading it would stop the whole process, the server with it (SIGTTIN), so it waits instead."""
    if sys.stdin is None or not sys.stdin.isatty():
        return None
    if hasattr(signal, "SIGTTIN") and threading.current_thread() is threading.main_thread():
        signal.signal(signal.SIGTTIN, signal.SIG_IGN)   # a read already waiting when the job is sent to the background
                                                        # then fails (EIO) where it would stop the process

    def loop():
        while True:
            ours = _foreground()
            if ours is None:                            # the terminal is gone
                return
            if not ours:
                time.sleep(1)
                continue
            try:
                line = sys.stdin.readline()
            except OSError as e:
                if e.errno != errno.EIO or _foreground() is None:
                    return
                time.sleep(1)                           # sent to the background while it waited
                continue
            except (ValueError, EOFError):
                return
            if not line:
                return
            print(f"Anora: a new one-time link (good once, for {LINK_SECONDS // 60} minutes): {session.link(url)}",
                  flush=True)

    thread = threading.Thread(target=loop, daemon=True, name="anora-new-link")
    thread.start()
    return thread


def _foreground() -> bool | None:
    """True when this process is its terminal's foreground job (always, where there is no job control: Windows, or an
    input that is no real terminal), False while it is a background job, None when the terminal is gone."""
    try:
        fd = sys.stdin.fileno()
    except (AttributeError, OSError, ValueError):
        return True
    if not hasattr(os, "tcgetpgrp"):
        return True
    try:
        return os.tcgetpgrp(fd) == os.getpgrp()
    except OSError:
        return None
