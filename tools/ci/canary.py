"""The weekly canary over every pinned URL (PLAN_1_0 P5; docs/VISION_1_0.md: "A weekly CI canary checks every pinned
URL, New study's boundary sources included").

    uv run --locked python tools/ci/canary.py [--json PATH] [--max-bytes N] [--timeout S] [--list]

The URLs are collected from where they are kept, never copied here (`collect`):

- New study's boundary sources: the providers' own addresses (`anora.frame.providers.gadm.URL` and `LICENCE_URL`,
  `anora.frame.providers.ocha.API`, `DATASET_PAGE` and `dataset_id`), for the files measured in
  docs/findings/boundary_sources.md, section 1, whose table holds their sizes and SHA-256 (the providers pin no
  file: a project hashes what it downloads); a row whose address the provider would no longer ask for stops the run.
- The offline basemap's Natural Earth files: `BASE` and `SOURCES` of tools/basemap/build_basemap.py, by import.
- The desktop build's python-build-standalone archives: TAG, VERSION, the name and address templates and the pins of
  desktop/scripts/fetch_python.sh, by parsing.

Left out: the catalog (`catalog/*.toml` does not exist; PLAN_1_0 decision 10 is not ruled); the AI providers'
addresses and R's CRAN mirror (services, not pinned files); addresses quoted in docstrings and documents.

Each URL is asked with HEAD (a GET of its first byte where HEAD is refused: 403, 405 or 501), and, when a SHA-256 is
pinned and the file is no larger than --max-bytes, downloaded and hashed. One line each:

    ok           answered 2xx; every pin it has that could be checked matches
    skipped      answered, but its SHA-256 was not checked (larger than --max-bytes); a pinned size is still compared
    moved        a permanent redirect (301 or 308), with its new address; temporary ones are followed
    gone         404 or 410
    changed      its size or SHA-256 is not the pinned one
    unreachable  no answer after two retries (a timeout, a refused connection), another status, or endless redirects

Exit 0 when every URL is ok or skipped, else 1. --json writes the same as a report. A connection error or timeout is
retried at most twice; nothing else is. The proxy is the environment's (HTTPS_PROXY, NO_PROXY), and the User-Agent
is requests' own ("python-requests/<version>"), the one HDX's firewall lets through (anora.fetch._http_request), with
nothing about the person or machine running it.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import re
import sys
from collections import Counter
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urljoin

import requests

ROOT = Path(__file__).resolve().parents[2]
FINDINGS = ROOT / "docs" / "findings" / "boundary_sources.md"
BASEMAP = ROOT / "tools" / "basemap" / "build_basemap.py"
FETCH_PYTHON = ROOT / "desktop" / "scripts" / "fetch_python.sh"
MAX_RETRIES = 2
MAX_REDIRECTS = 10
MAX_BYTES = 64_000_000           # fits the largest pin: gadm41_IND.gpkg 52 MB, the Linux python build 60 MB
TIMEOUT_S = 30.0
CHUNK = 1 << 16
HEAD_REFUSED = (403, 405, 501)
PERMANENT = (301, 308)
PASSING = ("ok", "skipped")


class Drift(Exception):
    """A source of truth no longer reads as this script expects: the list cannot be trusted."""


class Unreachable(Exception):
    """No usable answer: retries spent, or endless redirects."""


@dataclass(frozen=True)
class Entry:
    """One pinned URL and where it is kept."""

    url: str
    source: str
    name: str
    sha256: str | None = None
    size: int | None = None


@dataclass
class Result:
    """What the canary found at one URL."""

    url: str
    source: str
    name: str
    status: str
    why: str
    http_status: int | None = None
    location: str | None = None
    bytes: int | None = None
    sha256: str | None = None
    pinned_sha256: str | None = None
    pinned_bytes: int | None = None


# ---- the list ------------------------------------------------------------------------------------------------------

ROW = re.compile(r"^\| `([^`]+)`([^|]*)\| `(https://[^`]+)` \| ([\d,]+) \| `([0-9a-f]{64})` \|$", re.MULTILINE)


def boundary_sources() -> list[Entry]:
    """New study's providers' addresses, for the files the findings measured, with those files' sizes and hashes."""
    from anora.frame.providers import gadm, ocha
    rows = ROW.findall(FINDINGS.read_text(encoding="utf-8"))
    if not rows:
        raise Drift(f"{FINDINGS.name} has no table row of a file, its URL, bytes and SHA-256")
    out: list[Entry] = []
    for file, rest, url, size, sha in rows:
        pinned = {"sha256": sha, "size": int(size.replace(",", ""))}
        if m := re.fullmatch(r"gadm41_([A-Z]{3})\.gpkg", file):
            if url != gadm.URL.format(iso3=m.group(1)):
                raise Drift(f"{file}: the findings' {url} is not the address gadm.URL gives")
            out.append(Entry(url, "src/anora/frame/providers/gadm.py, pinned in docs/findings", file, **pinned))
        elif m := re.search(r"HDX `(cod-ab-([a-z]{3}))`", rest):
            did = m.group(1)
            if did != ocha.dataset_id(m.group(2)):
                raise Drift(f"{file}: {did} is not ocha.dataset_id({m.group(2)!r})")
            src = "src/anora/frame/providers/ocha.py"
            out += [Entry(url, f"{src}, pinned in docs/findings", file, **pinned),
                    Entry(f"{ocha.API}?id={did}", src, f"{did} record"),
                    Entry(ocha.DATASET_PAGE.format(id=did), src, f"{did} page")]
        else:
            raise Drift(f"{FINDINGS.name}: {file} is neither a GADM file nor an HDX record's")
    out.append(Entry(gadm.LICENCE_URL, "src/anora/frame/providers/gadm.py", "GADM licence"))
    return out


def basemap_sources() -> list[Entry]:
    """The Natural Earth files tools/basemap/build_basemap.py builds the basemap from, with their SHA-256."""
    spec = importlib.util.spec_from_file_location("build_basemap", BASEMAP)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return [Entry(mod.BASE + name, "tools/basemap/build_basemap.py", name, sha256=sha)
            for name, (sha, _) in mod.SOURCES.items()]


def python_builds() -> list[Entry]:
    """Every python-build-standalone archive desktop/scripts/fetch_python.sh pins, as its curl line asks for it."""
    text = FETCH_PYTHON.read_text(encoding="utf-8")

    def one(pattern: str) -> str:
        m = re.search(pattern, text, re.MULTILINE)
        if not m:
            raise Drift(f"desktop/scripts/fetch_python.sh no longer has {pattern!r}")
        return m.group(1)
    tag, version = one(r"^TAG=(\S+)$"), one(r"^VERSION=(\S+)$")
    name_t, url_t = one(r'^name="(cpython-[^"]+)"$'), one(r'"(https://[^"]+)"')
    pins = re.findall(r"^\s+([\w-]+)\) echo ([0-9a-f]{64}) ;;$", text, re.MULTILINE)
    if not pins:
        raise Drift("desktop/scripts/fetch_python.sh no longer pins any target")
    out = []
    for key, sha in pins:
        # the script's FLAVOR case: install_only's key is the target, install_only_stripped's the target-stripped
        target, flavor = ((key.removesuffix("-stripped"), "install_only_stripped") if key.endswith("-stripped")
                          else (key, "install_only"))
        name = (name_t.replace("$VERSION", version).replace("$TAG", tag).replace("$target", target)
                .replace("$FLAVOR", flavor))
        url = url_t.replace("$TAG", tag).replace("${name//+/%2B}", name.replace("+", "%2B"))
        if "$" in url:
            raise Drift(f"desktop/scripts/fetch_python.sh: {url} keeps a variable this script does not fill")
        out.append(Entry(url, "desktop/scripts/fetch_python.sh", name, sha256=sha))
    return out


def collect() -> list[Entry]:
    """Every pinned URL, once each, in the order of their sources."""
    seen: dict[str, Entry] = {}
    for e in boundary_sources() + basemap_sources() + python_builds():
        seen.setdefault(e.url, e)
    return list(seen.values())


# ---- the requests --------------------------------------------------------------------------------------------------

def _session() -> requests.Session:
    """A session with the environment's proxy and certificates and requests' own User-Agent, nothing about the person."""
    s = requests.Session()
    s.headers["User-Agent"] = requests.utils.default_user_agent()
    s.headers["Accept-Encoding"] = "identity"     # the bytes as served, as the pins were taken, not decompressed
    return s


def _ask(s, method: str, url: str, timeout: float, retries: int, headers=None, stream=False):
    """(final response, the redirect's status and new address when one was permanent, else None). Temporary
    redirects are followed; a connection error or timeout is retried at most `retries` times."""
    for _ in range(MAX_REDIRECTS + 1):
        for attempt in range(retries + 1):
            try:
                resp = s.request(method, url, headers=headers, stream=stream, allow_redirects=False,
                                 timeout=(timeout, timeout))
                break
            except (requests.ConnectionError, requests.Timeout) as exc:
                if attempt == retries:
                    raise Unreachable(f"no answer after {retries} retries ({_why(exc)})") from exc
        if resp.is_redirect and resp.headers.get("Location"):
            nxt = urljoin(url, resp.headers["Location"])
            resp.close()
            if resp.status_code in PERMANENT:
                return resp, (resp.status_code, nxt)
            url = nxt
            continue
        return resp, None
    raise Unreachable(f"more than {MAX_REDIRECTS} redirects")


def _why(exc: Exception) -> str:
    """A failed request in a few words: timed out, or the exception's type."""
    return f"timed out, {type(exc).__name__}" if isinstance(exc, requests.Timeout) else type(exc).__name__


def _size(resp) -> int | None:
    """The file's size: a 206's Content-Range total, else Content-Length."""
    if resp.status_code == 206:
        m = re.search(r"/(\d+)$", resp.headers.get("Content-Range", ""))
        return int(m.group(1)) if m else None
    n = resp.headers.get("Content-Length", "")
    return int(n) if n.isdigit() else None


def _download(s, url: str, timeout: float, retries: int, max_bytes: int):
    """(SHA-256, bytes) of the whole file, or (None, bytes read) once it passes max_bytes. A download that broke off
    starts again, within the same retries."""
    for attempt in range(retries + 1):
        try:
            resp, moved = _ask(s, "GET", url, timeout, 0, stream=True)    # retried by this loop, not twice over
        except Unreachable as exc:
            if attempt == retries:
                why = _why(exc.__cause__) if exc.__cause__ else str(exc)
                raise Unreachable(f"the download got no answer {retries + 1} times ({why})") from exc
            continue
        if moved or not 200 <= resp.status_code < 300:
            resp.close()
            raise Unreachable(f"the download answered HTTP {moved[0] if moved else resp.status_code}")
        h, n = hashlib.sha256(), 0
        try:
            with resp:
                for block in resp.iter_content(CHUNK):
                    n += len(block)
                    if n > max_bytes:
                        return None, n
                    h.update(block)
            return h.hexdigest(), n
        except requests.RequestException as exc:      # ChunkedEncodingError too: a body cut short of its length
            if attempt == retries:
                raise Unreachable(f"the download broke off {retries + 1} times ({_why(exc)})") from exc
    raise AssertionError("unreachable")


def check(e: Entry, *, timeout: float = TIMEOUT_S, max_bytes: int = MAX_BYTES, retries: int = MAX_RETRIES,
          session=None) -> Result:
    """Ask for one URL and judge it against its pins."""
    s = session or _session()
    r = Result(e.url, e.source, e.name, "unreachable", "", pinned_sha256=e.sha256, pinned_bytes=e.size)

    def done(status, why):
        r.status, r.why = status, why
        return r
    try:
        resp, moved = _ask(s, "HEAD", e.url, timeout, retries)
        if not moved and resp.status_code in HEAD_REFUSED:
            resp, moved = _ask(s, "GET", e.url, timeout, retries, headers={"Range": "bytes=0-0"}, stream=True)
        resp.close()
        r.http_status = moved[0] if moved else resp.status_code
        if moved:
            r.location = moved[1]
            return done("moved", f"HTTP {moved[0]} to {moved[1]}")
        if resp.status_code in (404, 410):
            return done("gone", f"HTTP {resp.status_code}")
        if not 200 <= resp.status_code < 300:
            return done("unreachable", f"HTTP {resp.status_code}")
        r.bytes = size = _size(resp)
        if e.size is not None and size is not None and size != e.size:
            return done("changed", f"{size} bytes, pinned {e.size}")
        size_note = "; size matches" if e.size is not None and size is not None else ""
        if e.sha256 is None:
            return done("ok", f"HTTP {resp.status_code}{size_note}")
        if size is not None and size > max_bytes:
            return done("skipped", f"SHA-256 not checked: {size} bytes, over --max-bytes {max_bytes}{size_note}")
        got, n = _download(s, e.url, timeout, retries, max_bytes)
        r.bytes = n
        if got is None:
            return done("skipped", f"SHA-256 not checked: over --max-bytes {max_bytes} while downloading")
        r.sha256 = got
        if e.size is not None and n != e.size:
            return done("changed", f"{n} bytes downloaded, pinned {e.size}")
        if got != e.sha256:
            return done("changed", f"SHA-256 {got}, pinned {e.sha256}")
        return done("ok", "SHA-256 and size match" if e.size is not None else "SHA-256 matches")
    except Unreachable as exc:
        return done("unreachable", str(exc))
    except (requests.RequestException, ValueError) as exc:     # e.g. a Location that does not parse: one URL, not the run
        return done("unreachable", _why(exc))


# ---- the command ---------------------------------------------------------------------------------------------------

def main(argv=None) -> int:
    """Check every pinned URL; 0 when all are ok or skipped, else 1."""
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--json", type=Path, help="write the report here")
    ap.add_argument("--max-bytes", type=int, default=MAX_BYTES, help=f"largest file to hash (default {MAX_BYTES})")
    ap.add_argument("--timeout", type=float, default=TIMEOUT_S, help=f"seconds to connect or read (default {TIMEOUT_S})")
    ap.add_argument("--list", action="store_true", help="print the collected URLs and ask none")
    a = ap.parse_args(argv)
    entries = collect()
    if a.list:
        for e in entries:
            print(f"{e.url}  ({e.source}{', SHA-256 pinned' if e.sha256 else ''}{', size pinned' if e.size else ''})")
        return 0
    results = []
    with _session() as s:
        for e in entries:
            r = check(e, timeout=a.timeout, max_bytes=a.max_bytes, session=s)
            print(f"{r.status:<12} {r.url}  ({r.why})", flush=True)
            results.append(r)
    counts = dict(Counter(r.status for r in results))
    passed = all(r.status in PASSING for r in results)
    print(f"{len(results)} URLs: " + ", ".join(f"{n} {k}" for k, n in counts.items()))
    if a.json:
        a.json.parent.mkdir(parents=True, exist_ok=True)
        a.json.write_text(json.dumps({"checked_at": datetime.now(UTC).replace(microsecond=0).isoformat(),
                                      "max_bytes": a.max_bytes, "passed": passed, "counts": counts,
                                      "results": [asdict(r) for r in results]}, indent=1) + "\n", encoding="utf-8")
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
