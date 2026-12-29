"""Downloading source files: once, verified by SHA-256, and replaceable by a file placed by hand.

The rules (docs/BUILD_GUIDE.md, "Two machines"; docs/BUILD_GUIDE_PHASE_1.md, P1):

- A download streams into `<dest>.part` in the destination's own folder, is hashed as it is written, and is moved
  into place with one `os.replace`, so `dest` is either absent or whole. When the server named the file's version (an
  ETag or Last-Modified, kept in `<dest>.part.json`), a download that broke off keeps its `.part`, and the next call
  asks for the rest (`Range`, `If-Range`): a 206 continues it, a 200 (the file changed) starts again from byte 0, and
  the whole file is hashed at the end (PLAN_1_0 RESUME). A cancelled download, a refusal and a wrong hash keep none.
  One download of a file at a time: `<dest>.lock` is held while it checks dest and writes the part, so a second one
  (another thread or process) waits, then finds the file whole.
- A 429 or 408 answer (to a download, an API lookup or a size check), a download that broke off and a host that
  could not be reached after the retries (not a proxy that refused it: a FetchError at once) raise
  `Limited`, a FetchError carrying `limit` (anora.resume): why ("rate" or "network"), how long to wait (Retry-After,
  else resume.NETWORK_WAIT_S for the network, else None) and the status; a job may wait and resume by itself.
- Beside it, `<dest>.sha256` records the hash in the format `sha256sum` writes
  (`<64 hex>  <file name>`, LF). A later call finds the file and the sidecar, re-hashes the file
  and reuses it when the two agree. When they disagree it stops: the file was changed after it
  was recorded, and it is not overwritten silently.
- A file at `dest` with no sidecar is a file the user placed by hand (for example after a
  certificate failure that a browser or `curl` did not have). It is accepted, hashed, and a
  sidecar is written; when an expected hash was given, it must match.
- A certificate or network failure raises `FetchError`, whose first line says in one sentence what
  happened and names the host, whose next says the file may be placed at `dest` by hand, and whose
  `details` keep the library's own text (printed by `anora new --verbose`). A connection error or timeout is retried at most twice, each
  retry logged; a certificate failure or an HTTP error status is not retried.
- Every request, an attempt that got no answer too, is a line of the network ledger (anora.ledger): its method, host,
  status or error, body bytes and the action that caused it (the caller's `ledger.because` block, else what the call
  is); never its path or query. A file reused from disk asks no host and writes no line.
- Requests go through the OS's proxy, a PAC file's choice included, and trust the OS's certificate store
  (anora.netsettings).
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import tempfile
import time
from contextlib import contextmanager, suppress
from contextvars import ContextVar
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlparse

import requests

from anora import ledger, netsettings, resume
from anora.frame.model import SourceFile

log = logging.getLogger(__name__)

CONNECT_TIMEOUT_S = 15
READ_TIMEOUT_S = 120
MAX_RETRIES = 2          # retries after the first attempt, for connection errors and timeouts only
CHUNK = 1 << 20
READ_CHUNK = 1 << 16     # a download is read 64 KiB at a time: what broke off loses at most that much of its .part
FILE_MODE = 0o644        # mkstemp creates 0600; a finished download gets ordinary permissions
# Called as hook(file name, bytes written, Content-Length or None) after each chunk a download writes, when a job has
# set it (anora.server.launcher): its progress, and a way to stop mid-file by raising (the .part file is removed).
on_chunk: ContextVar = ContextVar("anora_fetch_on_chunk", default=None)


class FetchError(Exception):
    """A download or API call failed, or a file on disk does not match its recorded hash."""

    def __init__(self, message: str, *, host: str = "", dest: Path | None = None,
                 status: int | None = None, details: str = ""):
        """The message, with the host, destination file, HTTP status and the library's text kept for the caller."""
        super().__init__(message)
        self.host = host
        self.dest = dest
        self.status = status          # the HTTP status, when the server answered
        self.details = details        # what requests and urllib3 said, for --verbose (PLAN_1_0 A6)


class Limited(FetchError):
    """A download or request stopped by a limit, not refused (anora.resume): a 429 or 408, the network dropping."""

    def __init__(self, message: str, *, why: str, wait: float | None, **kw):
        """The FetchError, with limit = {"why", "wait", "status"} for the job that may wait and resume."""
        super().__init__(message, **kw)
        self.limit = {"why": why, "wait": wait, "status": self.status}


@dataclass
class Download:
    """What `download` found or fetched: the SourceFile fields a downloader knows."""

    url: str
    path: Path
    sha256: str
    fetched: str          # ISO date-time, UTC
    size: int
    reused: bool          # True when the file was already at `path` (cached or placed by hand)

    def source_file(self, key: str, publisher: str, licence: str, licence_url: str = "",
                    note: str = "") -> SourceFile:
        """This download as a SourceFile record, with the publisher and licence the caller gives."""
        return SourceFile(key=key, url=self.url, path=self.path, sha256=self.sha256,
                          fetched=self.fetched, publisher=publisher, licence=licence,
                          licence_url=licence_url, note=note)


def _now() -> str:
    """The current UTC time to the second, in ISO 8601."""
    return datetime.now(UTC).replace(microsecond=0).isoformat()


def sha256_file(path: Path) -> str:
    """Full hex SHA-256 of a file, read in chunks."""
    h = hashlib.sha256()
    with Path(path).open("rb") as f:
        for block in iter(lambda: f.read(CHUNK), b""):
            h.update(block)
    return h.hexdigest()


def sidecar_path(dest: Path) -> Path:
    """The path of the .sha256 file kept beside dest."""
    dest = Path(dest)
    return dest.with_name(dest.name + ".sha256")


def read_sidecar(dest: Path) -> str | None:
    """The hash recorded beside `dest`, or None when there is no sidecar."""
    side = sidecar_path(dest)
    if not side.is_file():
        return None
    text = side.read_text(encoding="utf-8").strip()
    digest = text.split()[0].lower() if text else ""
    if len(digest) != 64 or any(c not in "0123456789abcdef" for c in digest):
        raise FetchError(f"{side} does not hold a SHA-256 digest (it reads {text[:80]!r}). "
                         f"Delete it to have {dest.name} re-hashed.", dest=Path(dest))
    return digest


def write_sidecar(dest: Path, digest: str) -> Path:
    """Write `<dest>.sha256` atomically, LF line ending, in sha256sum's format."""
    dest = Path(dest)
    side = sidecar_path(dest)
    fd, tmp = tempfile.mkstemp(dir=side.parent, prefix=side.name + ".", suffix=".part")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
            f.write(f"{digest}  {dest.name}\n")
        os.chmod(tmp, FILE_MODE)
        os.replace(tmp, side)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise
    return side


def _host(url: str) -> str:
    """The URL's host name, or the whole URL when it has none."""
    return urlparse(url).hostname or url


def _by_hand(url: str, dest: Path) -> str:
    """The hint to save the file at dest by hand when it cannot be downloaded."""
    return (f"If you can get the file another way (a browser, or curl), save it as {dest} and run "
            f"again: a file placed there by hand is accepted and checked by its SHA-256. "
            f"The address was {url}")


def _http_request(method: str, url: str, *, stream: bool = False,
                  params: dict | None = None, headers: dict | None = None) -> requests.Response:
    """The single place this package makes an HTTP request (tests replace it).

    It sends requests' default User-Agent. Measured 26 November 2026: HDX's firewall answered a
    custom User-Agent ("anora (boundary fetch)") with an AWS WAF challenge (HTTP 202, empty body,
    `x-amzn-waf-action: challenge`) after a few requests, while the default one got HTTP 200.
    The proxy is the OS's (PAC included) and certificates are checked against the OS's store (anora.netsettings).
    """
    proxy = netsettings.proxy_for(url)
    with netsettings.session() as s:
        return s.request(method, url, stream=stream, params=params, headers=headers, allow_redirects=True,
                         proxies={"http": proxy, "https": proxy}, timeout=(CONNECT_TIMEOUT_S, READ_TIMEOUT_S))


def _note(method: str, url: str, action: str, resp=None, error: Exception | None = None,
          received: int | None = None) -> None:
    """The ledger's line for one request (anora.ledger): the status, or the error's type when no answer came, or both
    when the answer broke off."""
    ledger.request(method, url, action, status=getattr(resp, "status_code", None),
                   error=type(error).__name__ if error is not None else None,
                   sent=0 if error is None or resp is not None else None, received=received)


def _body_size(resp) -> int | None:
    """The bytes of a response's body that was read whole, or its Content-Length; None when neither is known."""
    try:
        return len(resp.content)
    except (AttributeError, TypeError, requests.exceptions.RequestException):
        size = resp.headers.get("Content-Length")
        return int(size) if size and size.isdigit() else None


def _request_with_retries(method: str, url: str, dest: Path | None, *, stream: bool = False,
                          params: dict | None = None, action: str = "", headers: dict | None = None
                          ) -> requests.Response:
    """The response to one HTTP request, retried on connection errors and timeouts; FetchError on a firewall
    answer, a bad certificate, another request error or when every retry fails. Each attempt that got no answer, and
    a firewall's answer, is written to the ledger here; the caller writes an answered one once its body is read."""
    host = _host(url)
    hint = _by_hand(url, dest) if dest is not None else f"The address was {url}"
    last: Exception | None = None
    for attempt in range(MAX_RETRIES + 1):
        try:
            resp = _http_request(method, url, stream=stream, params=params, **({"headers": headers} if headers else {}))
            waf = resp.headers.get("x-amzn-waf-action")
            if waf:
                _note(method, url, action, resp, received=0)
                resp.close()
                raise FetchError(f"{host} answered with a firewall {waf} (HTTP {resp.status_code}, "
                                 f"x-amzn-waf-action: {waf}) instead of data; a browser may get through "
                                 f"where this program cannot. {hint}", host=host, dest=dest,
                                 status=resp.status_code)
            return resp
        except requests.exceptions.SSLError as e:
            _note(method, url, action, error=e)
            raise FetchError(f"Anora could not check the certificate of {host}: a proxy or security program may be "
                             f"in the way.\n{hint}", host=host, dest=dest, details=str(e)) from e
        except requests.exceptions.ProxyError as e:     # a proxy that refuses the host is a refusal: not retried
            _note(method, url, action, error=e)
            raise FetchError(f"The proxy did not open a connection to {host}: it may block it.\n{hint}", host=host,
                             dest=dest, details=str(e)) from e
        except (requests.exceptions.ConnectionError, requests.exceptions.Timeout) as e:
            last = e
            _note(method, url, action, error=e)
            if attempt < MAX_RETRIES:
                log.warning("could not reach %s; retry %d of %d", host, attempt + 1, MAX_RETRIES)
                log.debug("could not reach %s: %s", host, e)
        except requests.exceptions.RequestException as e:
            _note(method, url, action, error=e)
            raise FetchError(f"The request to {host} failed.\n{hint}", host=host, dest=dest, details=str(e)) from e
    raise Limited(f"Anora could not reach {host}: no network, or a proxy blocks it.\n{hint}", why="network",
                  wait=resume.NETWORK_WAIT_S, host=host, dest=dest, details=str(last)) from last


def _limit(method: str, url: str, action: str, resp, dest: Path | None) -> None:
    """Limited for a 429 or 408 answer (its Retry-After read), written to the ledger; nothing for any other."""
    status = resp.status_code
    if status not in (408, 429):
        return
    _note(method, url, action, resp, received=0)
    resp.close()
    wait = resume.retry_after(resp.headers.get("Retry-After"))
    raise Limited(f"{_host(url)} answered HTTP {status} for {url} "
                  f"({'too many requests' if status == 429 else 'it waited too long for the request'}"
                  f"{f'; it says to wait {wait:g} s' if wait is not None else ''})."
                  f"{f' {_by_hand(url, dest)}' if dest is not None else ''}",
                  why="rate" if status == 429 else "network",
                  wait=wait if wait is not None or status == 429 else resume.NETWORK_WAIT_S,
                  host=_host(url), dest=dest, status=status)


def get_json(url: str, params: dict | None = None) -> dict:
    """GET a JSON document (an API answer). The JSON is returned whatever the HTTP status, because
    an API such as CKAN reports "not found" in a JSON body with status 404, except a 429 or 408,
    which raises Limited; a body that is not JSON raises FetchError naming the host and status."""
    action = ledger.cause("an API lookup (anora.fetch)")
    resp = _request_with_retries("GET", url, None, params=params, action=action)
    _limit("GET", url, action, resp, None)
    _note("GET", url, action, resp, received=_body_size(resp))
    try:
        return resp.json()
    except ValueError as e:
        raise FetchError(f"{_host(url)} answered {url} with HTTP {resp.status_code} and a body that is "
                         f"not JSON.", host=_host(url), status=resp.status_code) from e


def head(url: str) -> tuple[int, int | None]:
    """HTTP HEAD: (status, Content-Length or None). Network failures raise FetchError, a 429 or 408 Limited."""
    action = ledger.cause("a size check (anora.fetch)")
    resp = _request_with_retries("HEAD", url, None, action=action)
    _limit("HEAD", url, action, resp, None)
    _note("HEAD", url, action, resp, received=0)
    size = resp.headers.get("Content-Length")
    return resp.status_code, int(size) if size and size.isdigit() else None


def _check_expected(digest: str, expected: str | None, what: str, dest: Path) -> None:
    """FetchError when an expected SHA-256 is given and digest is not it."""
    if expected is not None and digest != expected.lower():
        raise FetchError(f"{what} {dest} has SHA-256 {digest}, but {expected.lower()} was expected. "
                         f"It was not used.", dest=dest)


def download(url: str, dest: Path, *, expected_sha256: str | None = None) -> Download:
    """Fetch `url` to `dest` unless a verified copy is already there. See the module docstring."""
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    with _only_writer(dest):
        return _download(url, dest, expected_sha256)


def _download(url: str, dest: Path, expected_sha256: str | None) -> Download:
    """download, with `<dest>.lock` held."""
    if dest.is_file():
        recorded = read_sidecar(dest)
        digest = sha256_file(dest)
        if recorded is not None:
            if digest != recorded:
                raise FetchError(
                    f"{dest} has SHA-256 {digest}, but {sidecar_path(dest).name} records {recorded}: "
                    f"the file changed after it was recorded. Delete both to download it again, or "
                    f"delete only the .sha256 file to accept the file as it is now.", dest=dest)
            _check_expected(digest, expected_sha256, "The cached file", dest)
            fetched = datetime.fromtimestamp(sidecar_path(dest).stat().st_mtime, UTC)
            return Download(url, dest, digest, fetched.replace(microsecond=0).isoformat(),
                            dest.stat().st_size, reused=True)
        _check_expected(digest, expected_sha256, "The file placed by hand at", dest)
        write_sidecar(dest, digest)
        log.info("accepted %s, placed by hand (sha256 %s)", dest, digest)
        return Download(url, dest, digest, _now(), dest.stat().st_size, reused=True)

    host = _host(url)
    action = ledger.cause("a download of a source file (anora.fetch)")
    part, meta = dest.with_name(dest.name + ".part"), dest.with_name(dest.name + ".part.json")
    have, version = _partial(part, meta, url)
    asked = {"Range": f"bytes={have}-", "If-Range": version} if have else None
    resp = _request_with_retries("GET", url, dest, stream=True, action=action, headers=asked)
    _limit("GET", url, action, resp, dest)
    status = resp.status_code
    if status == 416 and have:                      # nothing after the part: it is whole, or not this file
        _note("GET", url, action, resp, received=0)
        resp.close()
        if str(resp.headers.get("Content-Range") or "") == f"bytes */{have}":
            digest = sha256_file(part)              # stopped after its last byte, before it was moved into place
            try:
                _check_expected(digest, expected_sha256, "The file downloaded to", dest)
            except FetchError:
                _drop(part, meta)
                raise
            os.chmod(part, FILE_MODE)
            os.replace(part, dest)
            meta.unlink(missing_ok=True)
            write_sidecar(dest, digest)
            return Download(url, dest, digest, _now(), have, reused=False)
        _drop(part, meta)
        return _download(url, dest, expected_sha256)
    resumed = status == 206 and have and _range_start(resp) == have
    if status != 200 and not resumed:
        _note("GET", url, action, resp, received=0)
        resp.close()
        if 400 <= status < 500:
            _drop(part, meta)
        raise FetchError(f"{host} answered HTTP {status} for {url}. {_by_hand(url, dest)}",
                         host=host, dest=dest, status=status)

    h = hashlib.sha256()
    if resumed:
        with part.open("rb") as f:
            for block in iter(lambda: f.read(CHUNK), b""):
                h.update(block)
    else:
        have = 0
        version = _version(resp)
        _drop(part, meta)
        if version is not None:                     # a file the server can name may be continued later
            meta.write_text(json.dumps({"url": url, "version": version}) + "\n", encoding="utf-8")
    size = have
    hook, total = on_chunk.get(), resp.headers.get("Content-Length")
    total = have + int(total) if total and total.isdigit() else None
    try:
        with part.open("ab" if resumed else "wb") as f:
            try:
                for block in resp.iter_content(chunk_size=READ_CHUNK):
                    f.write(block)
                    h.update(block)
                    size += len(block)
                    if hook is not None:
                        hook(dest.name, size, total)
            except requests.exceptions.RequestException as e:
                _note("GET", url, action, resp, error=e, received=size - have)
                f.close()
                if not meta.is_file():              # no version to ask for the rest by: nothing kept
                    _drop(part, meta)
                raise Limited(f"The download from {host} broke off after {size:,} bytes ({e}). "
                              f"{_by_hand(url, dest)}", why="network", wait=resume.NETWORK_WAIT_S,
                              host=host, dest=dest) from e
            finally:
                resp.close()
        _note("GET", url, action, resp, received=size - have)
        digest = h.hexdigest()
        _check_expected(digest, expected_sha256, "The file downloaded to", dest)
        os.chmod(part, FILE_MODE)
        os.replace(part, dest)
        meta.unlink(missing_ok=True)
    except Limited:
        raise
    except BaseException as e:
        if not (getattr(e, "keeps_partial", False) and meta.is_file()):   # stopped, not cancelled: kept
            _drop(part, meta)
        raise
    write_sidecar(dest, digest)
    return Download(url, dest, digest, _now(), size, reused=False)


@contextmanager
def _only_writer(dest: Path):
    """Hold `<dest>.lock` (flock, msvcrt on Windows) while one download checks dest and reads and writes its .part:
    another download of the same file, in this process or another, waits for it (then finds the file whole) and
    never writes to a part this one holds. While it waits, on_chunk's hook is called (0 bytes), so a job may stop."""
    path, hook = dest.with_name(dest.name + ".lock"), on_chunk.get()
    while True:
        f = path.open("a+b")
        if _try_lock(f):
            try:
                if os.path.samestat(os.fstat(f.fileno()), os.stat(path)):
                    break                           # not a file the last holder removed while this one waited
            except OSError:
                pass
            _unlock(f)
        f.close()
        if hook is not None:
            hook(dest.name, 0, None)
        time.sleep(0.2)
    try:
        yield
    finally:
        if os.name != "nt":                         # removed while held: one waiting finds it gone and opens it anew
            path.unlink(missing_ok=True)
        _unlock(f)
        f.close()
        if os.name == "nt":                         # Windows refuses while another holds it open: left for that one
            with suppress(OSError):
                path.unlink(missing_ok=True)


def _try_lock(f) -> bool:
    """Take the whole-file lock on f without waiting; False when another holds it."""
    try:
        if os.name == "nt":
            import msvcrt
            f.seek(0)
            msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        return True
    except OSError:
        return False


def _unlock(f) -> None:
    """Release _try_lock's lock."""
    if os.name == "nt":
        import msvcrt
        f.seek(0)
        msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)
    else:
        import fcntl
        fcntl.flock(f.fileno(), fcntl.LOCK_UN)


def _drop(part: Path, meta: Path) -> None:
    """A partial download and its note removed."""
    part.unlink(missing_ok=True)
    meta.unlink(missing_ok=True)


def _partial(part: Path, meta: Path, url: str) -> tuple[int, str | None]:
    """(bytes kept, the server's version of the file) of an earlier download of url that broke off; (0, None), with
    any stale part removed, when there is none to continue."""
    try:
        note = json.loads(meta.read_text(encoding="utf-8"))
        if note.get("url") == url and note.get("version") and part.is_file():
            return part.stat().st_size, str(note["version"])
    except (OSError, ValueError, AttributeError):
        pass
    _drop(part, meta)
    return 0, None


def _version(resp) -> str | None:
    """What names this version of the file for If-Range: a strong ETag, else Last-Modified; None when neither."""
    etag = resp.headers.get("ETag")
    if etag and not etag.startswith("W/"):
        return etag
    return resp.headers.get("Last-Modified") or None


def _range_start(resp) -> int | None:
    """The first byte a 206 answer's Content-Range says it sends, or None."""
    text = str(resp.headers.get("Content-Range") or "")
    if not text.startswith("bytes ") or "-" not in text:
        return None
    first = text[6:].split("-", 1)[0].strip()
    return int(first) if first.isdigit() else None
