"""A launch's token (PLAN_1_0 0.4 LAUNCH-TOKEN), in place of the fixed X-Anora: 1: each server start makes one
(`anora open`'s create_app, and `anora start`'s launcher, whose mounted project takes the launcher's: one token per
process, since the start screen and the project it opens share one origin and a page there could read the other's);
the served index.html carries it in `<meta name="anora-token">`, which web/src/api.ts reads and sends as the X-Anora
header of every change; the write guard (anora.server.app.WriteGuard) refuses a change without it. A meta tag, not a
script: the page's Content-Security-Policy allows no inline script but index.html's own, by hash, and a per-launch
script would change its hash. A page on another site cannot read it (the same-origin rule) nor send the header without
a CORS preflight, which the server never grants. It does NOT keep out another user of the same machine: any program
there, another OS user's on a shared lab or course machine included, gets the token with one plain GET of the page and
can then write, as with X-Anora: 1. The shared-machine item (the shipping audit's 2.1) is open: it needs the token
delivered out of band, never to an unauthenticated GET (the address `anora open` opens carrying it once, say, setting
a cookie), which waits on Rauf. The token is never written to a file, the log or the problem report."""
from __future__ import annotations

import hmac
import secrets

META = '<meta name="anora-token" content="{}">'


def new() -> str:
    """A new launch's token: 32 random bytes as URL-safe base64 (43 characters)."""
    return secrets.token_urlsafe(32)


def matches(sent: str | None, token: str) -> bool:
    """True when the header sent is the token (compared in constant time)."""
    return sent is not None and hmac.compare_digest(sent.encode("latin-1"), token.encode("ascii"))


def into_page(html: str, token: str) -> str:
    """index.html with the token's meta tag first in its <head>."""
    return html.replace("<head>", "<head>\n    " + META.format(token), 1)
