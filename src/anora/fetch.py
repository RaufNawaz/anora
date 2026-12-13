"""Downloading source files: once, verified by SHA-256, and replaceable by a file placed by hand.

The rules (docs/BUILD_GUIDE.md, "Two machines"; docs/BUILD_GUIDE_PHASE_1.md, P1):

- A download streams into a temporary file in the destination's own folder, is hashed as it is
  written, and is moved into place with one `os.replace`, so `dest` is either absent or whole.
- Beside it, `<dest>.sha256` records the hash in the format `sha256sum` writes
  (`<64 hex>  <file name>`, LF). A later call finds the file and the sidecar, re-hashes the file
  and reuses it when the two agree. When they disagree it stops: the file was changed after it
  was recorded, and it is not overwritten silently.
- A file at `dest` with no sidecar is a file the user placed by hand (for example after a
  certificate failure that a browser or `curl` did not have). It is accepted, hashed, and a
  sidecar is written; when an expected hash was given, it must match.
- A certificate or network failure raises `FetchError`, which names the host and says the file
  may be placed at `dest` by hand. A connection error or timeout is retried at most twice, each
  retry logged; a certificate failure or an HTTP error status is not retried.
"""
from __future__ import annotations

import hashlib
import logging
import os
import tempfile
import time
import zipfile
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath, PureWindowsPath
from urllib.parse import urlparse

import requests

from anora.frame.model import SourceFile

log = logging.getLogger(__name__)

CONNECT_TIMEOUT_S = 15
READ_TIMEOUT_S = 120
MAX_RETRIES = 2          # retries after the first attempt, for connection errors and timeouts only
CHUNK = 1 << 20
FILE_MODE = 0o644        # mkstemp creates 0600; a finished download gets ordinary permissions


class FetchError(Exception):
    """A download or API call failed, or a file on disk does not match its recorded hash."""

    def __init__(self, message: str, *, host: str = "", dest: Path | None = None,
                 status: int | None = None):
        """The message, with the host, destination file and HTTP status kept for the caller."""
        super().__init__(message)
        self.host = host
        self.dest = dest
        self.status = status          # the HTTP status, when the server answered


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


def now() -> str:
    """The current UTC time to the second, in ISO 8601 ("2026-12-12T09:30:00+00:00"): the stamp of a download, a
    project's creation, a verdict and a package (the analysis log's has milliseconds: anora.analysis.log)."""
    return datetime.now(UTC).replace(microsecond=0).isoformat()


def unsafe_member(z: zipfile.ZipFile) -> str | None:
    """The first member of z that would land outside the folder it is extracted into, or is a link: an absolute
    path, a drive, a "..", or a symbolic link (the top 4 bits of external_attr are the Unix file type; 0xA is a
    link). None when every member is safe. What a zip from elsewhere is checked with before extractall."""
    for m in z.infolist():
        name = m.filename.replace("\\", "/")
        p = PurePosixPath(name)
        if p.is_absolute() or ".." in p.parts or PureWindowsPath(name).drive or (m.external_attr >> 28) == 0xA:
            return m.filename
    return None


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
                  params: dict | None = None) -> requests.Response:
    """The single place this package makes an HTTP request (tests replace it).

    It sends requests' default User-Agent. Measured 26 November 2026: HDX's firewall answered a
    custom User-Agent ("anora (boundary fetch)") with an AWS WAF challenge (HTTP 202, empty body,
    `x-amzn-waf-action: challenge`) after a few requests, while the default one got HTTP 200.
    """
    return requests.request(method, url, stream=stream, params=params, allow_redirects=True,
                            timeout=(CONNECT_TIMEOUT_S, READ_TIMEOUT_S))


def _request_with_retries(method: str, url: str, dest: Path | None, *, stream: bool = False,
                          params: dict | None = None) -> requests.Response:
    """The response to one HTTP request, retried on connection errors and timeouts; FetchError on a firewall
    answer, a bad certificate, another request error or when every retry fails."""
    host = _host(url)
    hint = _by_hand(url, dest) if dest is not None else f"The address was {url}"
    last: Exception | None = None
    for attempt in range(MAX_RETRIES + 1):
        try:
            resp = _http_request(method, url, stream=stream, params=params)
            waf = resp.headers.get("x-amzn-waf-action")
            if waf:
                resp.close()
                raise FetchError(f"{host} answered with a firewall {waf} (HTTP {resp.status_code}, "
                                 f"x-amzn-waf-action: {waf}) instead of data; a browser may get through "
                                 f"where this program cannot. {hint}", host=host, dest=dest,
                                 status=resp.status_code)
            return resp
        except requests.exceptions.SSLError as e:
            raise FetchError(f"The certificate of {host} could not be verified ({e}). {hint}",
                             host=host, dest=dest) from e
        except (requests.exceptions.ConnectionError, requests.exceptions.Timeout) as e:
            last = e
            if attempt < MAX_RETRIES:
                log.warning("could not reach %s (%s); retry %d of %d", host, e, attempt + 1, MAX_RETRIES)
        except requests.exceptions.RequestException as e:
            raise FetchError(f"The request to {host} failed ({e}). {hint}", host=host, dest=dest) from e
    raise FetchError(f"Could not reach {host} after {MAX_RETRIES + 1} attempts ({last}). {hint}",
                     host=host, dest=dest) from last


def get_json(url: str, params: dict | None = None) -> dict:
    """GET a JSON document (an API answer). The JSON is returned whatever the HTTP status, because
    an API such as CKAN reports "not found" in a JSON body with status 404; a body that is not
    JSON raises FetchError naming the host and status."""
    resp = _request_with_retries("GET", url, None, params=params)
    try:
        return resp.json()
    except ValueError as e:
        raise FetchError(f"{_host(url)} answered {url} with HTTP {resp.status_code} and a body that is "
                         f"not JSON.", host=_host(url), status=resp.status_code) from e


def head(url: str) -> tuple[int, int | None]:
    """HTTP HEAD: (status, Content-Length or None). Network failures raise FetchError."""
    resp = _request_with_retries("HEAD", url, None)
    size = resp.headers.get("Content-Length")
    return resp.status_code, int(size) if size and size.isdigit() else None


def _check_expected(digest: str, expected: str | None, what: str, dest: Path) -> None:
    """FetchError when an expected SHA-256 is given and digest is not it."""
    if expected is not None and digest != expected.lower():
        raise FetchError(f"{what} {dest} has SHA-256 {digest}, but {expected.lower()} was expected. "
                         f"It was not used.", dest=dest)


def download(url: str, dest: Path, *, expected_sha256: str | None = None, max_bytes: int | None = None,
             deadline_s: float | None = None) -> Download:
    """Fetch `url` to `dest` unless a verified copy is already there. See the module docstring.
    `max_bytes`: FetchError, nothing kept, for a larger file; `deadline_s`: the same when the whole
    download takes longer (None: no limit, as for boundary files)."""
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)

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
        return Download(url, dest, digest, now(), dest.stat().st_size, reused=True)

    host = _host(url)
    started = time.monotonic()
    resp = _request_with_retries("GET", url, dest, stream=True)
    if resp.status_code != 200:
        resp.close()
        raise FetchError(f"{host} answered HTTP {resp.status_code} for {url}. {_by_hand(url, dest)}",
                         host=host, dest=dest, status=resp.status_code)
    stated = resp.headers.get("Content-Length", "")
    if max_bytes is not None and stated.isdigit() and int(stated) > max_bytes:
        resp.close()
        raise FetchError(f"{url} is {int(stated):,} bytes, more than the {max_bytes:,} bytes allowed. "
                         f"{_by_hand(url, dest)}", host=host, dest=dest)

    h = hashlib.sha256()
    size = 0
    tmp = None
    try:
        fd, tmp = tempfile.mkstemp(dir=dest.parent, prefix=dest.name + ".", suffix=".part")
        with os.fdopen(fd, "wb") as f:
            try:
                for block in resp.iter_content(chunk_size=CHUNK):
                    f.write(block)
                    h.update(block)
                    size += len(block)
                    # Content-Length may be absent or wrong; READ_TIMEOUT_S bounds one read, not the whole.
                    if max_bytes is not None and size > max_bytes:
                        raise FetchError(f"{url} is more than the {max_bytes:,} bytes allowed. "
                                         f"{_by_hand(url, dest)}", host=host, dest=dest)
                    if deadline_s is not None and time.monotonic() - started > deadline_s:
                        raise FetchError(f"The download from {host} took more than {deadline_s:g} s "
                                         f"({size:,} bytes so far). {_by_hand(url, dest)}", host=host, dest=dest)
            except requests.exceptions.RequestException as e:
                raise FetchError(f"The download from {host} broke off after {size:,} bytes ({e}). "
                                 f"{_by_hand(url, dest)}", host=host, dest=dest) from e
        digest = h.hexdigest()
        _check_expected(digest, expected_sha256, "The file downloaded to", dest)
        os.chmod(tmp, FILE_MODE)
        os.replace(tmp, dest)
    except BaseException:
        if tmp is not None:
            Path(tmp).unlink(missing_ok=True)
        raise
    finally:
        resp.close()
    write_sidecar(dest, digest)
    return Download(url, dest, digest, now(), size, reused=False)
