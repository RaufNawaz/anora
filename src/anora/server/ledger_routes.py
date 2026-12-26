"""The network ledger's routes and the Content-Security-Policy (PLAN_1_0 0.3, decision 11; anora.ledger):

    GET  /api/ledger            {"lines": the last 500, newest first; "grants": {"openfreemap": bool}; "opt_ins":
                                {name: {hosts, label, why, on}}; "may": Stata and R, found or not, which may use the
                                network when Anora reruns a test in them; "path": the ledger's file, the home folder as ~}
    GET  /api/network           {"grants": {"openfreemap": bool}, "hosts": [the hosts those permit]}: what the
                                policy of a page served now permits
    PUT  /api/network           {"openfreemap": true | false}: the person's choice in Settings > Basemap, kept in the
                                settings folder (network.json) so the policy below follows it; a grant line when it
                                changes. The page sends it only when the person changes the choice; a page that loads
                                with another choice than the server's follows the server's (one file for every port's
                                page, where the browser keeps a choice per port)
    POST /api/ledger            {"kind": "page", "host", "n", "received"}: requests the page made to a permitted host
                                (the basemap's tiles, which the browser fetches, not the server), counted by the page;
                                {"kind": "blocked", "host", "directive"}: a request its policy refused. No words of the
                                page's own reach the file: the action is written here
    POST /api/tools/r/install   {"packages": ["sandwich", "lmtest"]}: after the person said yes, install those (and only
                                those) with R (anora.codegen.runlocal.r_install): {"installed", "missing", "log_tail"}

The policy. ContentSecurityPolicy puts anora.ledger.csp() on every response: default-src 'self', and connect-src and
img-src 'self' plus only the hosts the person opted into, read from network.json when it changes. Why the server
holds the choice and not the page alone: the policy comes with the page, before any of its code runs, so the server
must know the choice when it serves the page; a choice the page makes widens the policy from the next load, which is
why the page reloads once when OpenFreeMap is chosen and was not yet permitted. The served index.html's inline script
(the settings applied before the first paint) is allowed by its SHA-256, read from the file, so a page revalidated with
304 keeps it.
"""
from __future__ import annotations

import base64
import hashlib
import re
import subprocess
from pathlib import Path
from typing import Annotated, Any

from fastapi import Body, FastAPI, HTTPException

from anora import ledger

_INLINE = re.compile(rb"<script(?![^>]*\bsrc=)[^>]*>(.*?)</script>", re.DOTALL | re.IGNORECASE)
_DIRECTIVE = re.compile(r"[a-z-]{1,40}")
MAX_COUNT = 1_000_000_000


def inline_hashes(html: bytes) -> tuple[str, ...]:
    """The 'sha256-...' CSP sources of each inline <script> of a page."""
    return tuple("sha256-" + base64.b64encode(hashlib.sha256(m.group(1)).digest()).decode()
                 for m in _INLINE.finditer(html))


class ContentSecurityPolicy:
    """Sets Content-Security-Policy on every HTTP response (see the module's docstring). index: the served
    index.html, whose inline scripts' hashes the policy allows."""

    def __init__(self, app, index: Path | None = None):
        """Wrap the ASGI app."""
        self.app = app
        self.index = index
        self._seen: tuple = (None, None, "")          # (index mtime, network.json mtime, policy)

    def policy(self) -> str:
        """The policy now: built again only when index.html or network.json changed."""
        def mtime(p: Path | None):
            try:
                return p.stat().st_mtime_ns if p is not None else None
            except OSError:
                return None
        key = (mtime(self.index), mtime(ledger.folder() / ledger.GRANTS))
        if key != self._seen[:2] or not self._seen[2]:
            hashes = inline_hashes(self.index.read_bytes()) if key[0] is not None else ()
            self._seen = (*key, ledger.csp(hashes))
        return self._seen[2]

    async def __call__(self, scope, receive, send):
        """Pass the request on, adding the policy to the response."""
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        async def send_with_policy(message):
            """Send the message, with the policy added to a response start."""
            if message["type"] == "http.response.start":
                headers = [(k, v) for k, v in message.get("headers", []) if k.lower() != b"content-security-policy"]
                headers.append((b"content-security-policy", self.policy().encode("latin-1")))
                message = {**message, "headers": headers}
            await send(message)

        await self.app(scope, receive, send_with_policy)


def _home(p: Path) -> str:
    """p with the home folder written as ~."""
    try:
        return "~/" + p.resolve().relative_to(Path.home().resolve()).as_posix()
    except ValueError:
        return p.as_posix()


def add_ledger_routes(app: FastAPI) -> None:
    """Register the endpoints above."""

    @app.get("/api/ledger")
    def get_ledger():
        """The ledger's last lines, the opt-ins, and the programs that may use the network."""
        from anora.analysis import jobs as jb
        g = ledger.grants()
        may = []
        for name, lang in (("Stata", "stata"), ("R", "r")):
            exe = jb.program(lang)
            may.append({"program": name, "found": exe is not None})
        return {"lines": ledger.read(500), "grants": g,
                "opt_ins": {k: {"hosts": list(v["hosts"]), "label": v["label"], "why": v["why"], "on": g[k]}
                            for k, v in ledger.OPT_INS.items()},
                "may": may, "path": _home(ledger.path())}

    @app.get("/api/network")
    def get_network():
        """The opt-ins permitted now (what the policy of a page served now allows)."""
        return {"grants": ledger.grants(), "hosts": ledger.permitted_hosts()}

    @app.put("/api/network")
    def put_network(body: Annotated[Any, Body()] = None):
        """Permit or withdraw an opt-in (the basemap's choice)."""
        if (not isinstance(body, dict) or not body or set(body) - set(ledger.OPT_INS)
                or not all(isinstance(v, bool) for v in body.values())):
            raise HTTPException(422, detail=f"the body is {{name: true or false}}, a name one of {', '.join(ledger.OPT_INS)}")
        try:
            for name, on in body.items():
                ledger.grant(name, on, f"Settings: Basemap, {'OpenFreeMap' if name == 'openfreemap' else name}")
        except OSError as e:
            raise HTTPException(500, detail=f"could not write {ledger.GRANTS} in the settings folder: "
                                            f"{type(e).__name__}") from None
        return {"grants": ledger.grants()}

    @app.post("/api/ledger")
    def post_ledger(body: Annotated[Any, Body()] = None):
        """A line the page reports: requests it made to a permitted host, or one its policy blocked."""
        if not isinstance(body, dict) or body.get("kind") not in ("page", "blocked") or not ledger.is_host(body.get("host")):
            raise HTTPException(422, detail='the body is {"kind": "page" or "blocked", "host": a host name, ...}')
        kind, host = body["kind"], body["host"].lower()
        allowed = {"kind", "host"} | ({"n", "received"} if kind == "page" else {"directive"})
        if set(body) - allowed:
            raise HTTPException(422, detail=f"a {kind} line takes only {', '.join(sorted(allowed))}")
        if kind == "page":
            n, received = body.get("n", 1), body.get("received")
            for v in (n, received):
                if v is not None and (not isinstance(v, int) or isinstance(v, bool) or not 0 <= v <= MAX_COUNT):
                    raise HTTPException(422, detail="n and received are counts")
            line = ledger.record("page", "requests the page made (counted by the page)", host=host, n=n,
                                 received=received)
        else:
            d = body.get("directive", "")
            if not isinstance(d, str) or not _DIRECTIVE.fullmatch(d):
                raise HTTPException(422, detail="directive is a CSP directive's name, such as connect-src")
            line = ledger.record("blocked", f"refused by the page's Content-Security-Policy ({d})", host=host)
        return {"line": line}

    @app.post("/api/tools/r/install")
    def r_install(body: Annotated[Any, Body()] = None):
        """Install sandwich and lmtest with R, after the person said yes in the app."""
        from anora.analysis import jobs as jb
        from anora.codegen.runlocal import r_install as install
        pk = body.get("packages") if isinstance(body, dict) else None
        if not isinstance(pk, list) or not pk or not all(isinstance(p, str) for p in pk):
            raise HTTPException(422, detail='the body is {"packages": ["sandwich", "lmtest"]}')
        exe = jb.program("r")
        if exe is None:
            raise HTTPException(409, detail="Rscript not found")
        try:
            return install(exe, pk)
        except ValueError as e:
            raise HTTPException(422, detail=str(e)) from None
        except (OSError, RuntimeError, subprocess.SubprocessError) as e:
            raise HTTPException(500, detail=f"R could not install them: {type(e).__name__}") from None
