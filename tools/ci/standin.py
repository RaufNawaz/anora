"""A stand-in for a download host, on this machine only, for the resume tests and web/scripts/verify_resume.cjs
(PLAN_1_0 RESUME): no outside host is reached. It serves files with an ETag and `Accept-Ranges: bytes`, answers a
`Range` (with `If-Range`) with 206, and can be told to answer 429 (with or without `Retry-After`), to drop the
connection after some bytes, or to send slowly, so a job can be stopped mid-file.

    python tools/ci/standin.py PORT FILE...        each FILE served at /<its name>; Ctrl+C stops it
    python tools/ci/standin.py anora PORT FILE ARGS...
                                 `anora ARGS...` in this process, with GADM's address on the stand-in at PORT serving
                                 FILE as gadm41_XYZ.gpkg (a GADM-shaped file written there first, as the unit tests
                                 write it, unless FILE exists: the same bytes after a restart); POST /_control
                                 {"die": true} ends the process at once, as a kill does (web/scripts/verify_resume.cjs)

    srv = Standin({"/a.gpkg": data}); srv.start(); srv.url("/a.gpkg"); srv.rate(2, retry_after=1); srv.close()

Control (JSON POST, for a script in another process):
    POST /_control {"rate": n, "retry_after": s|null, "drop_after": bytes, "drops": n, "delay": seconds per chunk,
                    "die": true (only under `anora`: the process ends at once)}
    GET  /_requests  [[method, path, range header or null, status], ...]
"""
from __future__ import annotations

import hashlib
import json
import os
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

CHUNK = 64 * 1024


class Standin:
    """The stand-in host: files by path, and what the next requests meet (a 429, a drop, a slow body)."""

    def __init__(self, files: dict[str, bytes], port: int = 0):
        """Serve files ({"/name": bytes}) on 127.0.0.1:port (0: a free port)."""
        self.files = dict(files)
        self.lock = threading.Lock()
        self.requests: list[list] = []
        self.left_429, self.retry_after = 0, None
        self.drop_after, self.drops = None, 0
        self.delay = 0.0
        self.may_die = False
        owner = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *a):          # quiet
                return

            def _note(self, status: int) -> None:
                with owner.lock:
                    owner.requests.append([self.command, self.path, self.headers.get("Range"), status])

            def do_POST(self):
                if self.path != "/_control":
                    self.send_error(404)
                    return
                body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
                owner.control(**body)
                self.send_response(204)
                self.send_header("Content-Length", "0")
                self.end_headers()

            def do_HEAD(self):
                self._answer(head=True)

            def do_GET(self):
                if self.path == "/_requests":
                    with owner.lock:
                        data = json.dumps(owner.requests).encode()
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(data)))
                    self.end_headers()
                    self.wfile.write(data)
                    return
                self._answer(head=False)

            def _answer(self, head: bool) -> None:
                data = owner.files.get(self.path)
                if data is None:
                    self._note(404)
                    self.send_response(404)
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                with owner.lock:
                    limited = owner.left_429 > 0
                    if limited:
                        owner.left_429 -= 1
                    wait = owner.retry_after
                    drop = owner.drop_after if owner.drops > 0 and not head else None
                    if drop is not None:
                        owner.drops -= 1
                    delay = owner.delay
                if limited:
                    self._note(429)
                    self.send_response(429)
                    if wait is not None:
                        self.send_header("Retry-After", str(wait))
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                etag = '"' + hashlib.sha256(data).hexdigest()[:16] + '"'
                start, status = 0, 200
                rng, if_range = self.headers.get("Range"), self.headers.get("If-Range")
                if rng and rng.startswith("bytes=") and rng.endswith("-") and (if_range in (None, etag)):
                    start = int(rng[6:-1])
                    if start >= len(data):
                        self._note(416)
                        self.send_response(416)
                        self.send_header("Content-Range", f"bytes */{len(data)}")
                        self.send_header("Content-Length", "0")
                        self.end_headers()
                        return
                    status = 206
                self._note(status)
                body = data[start:]
                self.send_response(status)
                self.send_header("ETag", etag)
                self.send_header("Accept-Ranges", "bytes")
                self.send_header("Content-Length", str(len(body)))
                if status == 206:
                    self.send_header("Content-Range", f"bytes {start}-{len(data) - 1}/{len(data)}")
                self.end_headers()
                if head:
                    return
                sent = 0
                try:
                    for i in range(0, len(body), CHUNK):
                        piece = body[i:i + CHUNK]
                        if drop is not None and sent + len(piece) > drop:
                            self.wfile.write(piece[:max(0, drop - sent)])
                            self.wfile.flush()
                            self.close_connection = True
                            self.connection.shutdown(2)      # the network drops mid-file
                            return
                        self.wfile.write(piece)
                        sent += len(piece)
                        if delay:
                            self.wfile.flush()
                            time.sleep(delay)
                except (BrokenPipeError, ConnectionResetError, OSError):
                    return

        self.server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
        self.server.daemon_threads = True
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)

    def control(self, rate: int | None = None, retry_after=None, drop_after: int | None = None,
                drops: int | None = None, delay: float | None = None, die: bool = False) -> None:
        """What the next requests meet: `rate` 429s (with Retry-After `retry_after` seconds, or none), `drops`
        downloads cut after `drop_after` bytes, `delay` seconds after each chunk; `die`, when the stand-in serves
        inside Anora's process (serve_anora), ends that process at once, nothing cleaned up."""
        if die and self.may_die:
            os._exit(137)
        with self.lock:
            if rate is not None:
                self.left_429, self.retry_after = int(rate), retry_after
            if drops is not None:
                self.drops, self.drop_after = int(drops), drop_after
            if delay is not None:
                self.delay = float(delay)

    def rate(self, n: int, retry_after=None) -> None:
        """The next n requests answer 429 (with Retry-After when given)."""
        self.control(rate=n, retry_after=retry_after)

    def drop(self, after: int, n: int = 1) -> None:
        """The next n downloads drop the connection after `after` bytes."""
        self.control(drop_after=after, drops=n)

    def url(self, path: str) -> str:
        """The address of a served path."""
        return f"http://127.0.0.1:{self.port}{path}"

    def start(self) -> Standin:
        """Serve in a thread."""
        self.thread.start()
        return self

    def close(self) -> None:
        """Stop serving."""
        self.server.shutdown()
        self.server.server_close()


def serve_anora(port: int, file: Path, argv: list[str]) -> int:
    """`anora argv...` with GADM's address on a stand-in at 127.0.0.1:port serving file as gadm41_XYZ.gpkg (written
    first when absent: Xyzland, two level-0 rows, three states, four districts; tests/unit/test_providers.write_gadm),
    which may end the process."""
    from anora import cli
    from anora.frame.providers import gadm
    if not file.is_file():
        sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tests" / "unit"))
        from test_providers import write_gadm
        write_gadm(file)
    srv = Standin({"/gadm41_XYZ.gpkg": file.read_bytes()}, port)
    srv.may_die = True
    srv.start()
    gadm.URL = srv.url("/gadm41_{iso3}.gpkg")
    return cli.main(argv)


if __name__ == "__main__":
    if sys.argv[1:2] == ["anora"]:
        sys.exit(serve_anora(int(sys.argv[2]), Path(sys.argv[3]), sys.argv[4:]))
    port, *paths = sys.argv[1:]
    srv = Standin({"/" + Path(p).name: Path(p).read_bytes() for p in paths}, int(port))
    print(f"stand-in on http://127.0.0.1:{srv.port}/", flush=True)
    try:
        srv.server.serve_forever()
    except KeyboardInterrupt:
        pass
