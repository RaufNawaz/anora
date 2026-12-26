"""A proxy that lets nothing through and writes down every attempt (docs/PLAN_1_0.md, F15): the Anora server is
started with HTTP_PROXY and HTTPS_PROXY pointing here, so any request it makes to another host (through `requests`
or `httpx`, which read those variables) arrives here instead, is recorded and refused with 403.
web/scripts/verify_hosts.cjs reads the record.

    python tools/ci/record_proxy.py <port> <record file>
    HTTP_PROXY=http://127.0.0.1:<port> HTTPS_PROXY=http://127.0.0.1:<port> anora open ...

(with http_proxy and https_proxy set the same, since Python reads the lower-case ones first, and NO_PROXY and
no_proxy set to 127.0.0.1,localhost, so no other host bypasses the proxy; verify_hosts.cjs's canary fails otherwise)

Each line of the record is "<method> <host>[:<port>] <target>", appended as it happens; the file is created empty at
start. Requests to 127.0.0.1 itself normally bypass the proxy (NO_PROXY), and are not Anora leaving the machine.
"""
from __future__ import annotations

import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

LOCK = threading.Lock()


def make_handler(record: Path) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        def _refuse(self) -> None:
            if self.command == "CONNECT":
                host = self.path                                   # host:port
            else:
                parts = urlsplit(self.path)
                host = parts.netloc or self.headers.get("Host", "?")
            with LOCK, record.open("a", encoding="utf-8") as f:
                f.write(f"{self.command} {host} {self.path}\n")
            body = b"refused by tools/ci/record_proxy.py: no request may leave this machine in the check\n"
            self.send_response(403)
            self.send_header("Content-Type", "text/plain")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Connection", "close")
            self.end_headers()
            self.wfile.write(body)

        do_CONNECT = do_GET = do_POST = do_PUT = do_DELETE = do_HEAD = do_PATCH = do_OPTIONS = _refuse

        def log_message(self, fmt: str, *args) -> None:
            print(f"record_proxy: {self.command} {self.path}", flush=True)

    return Handler


def main(argv: list[str]) -> int:
    if len(argv) != 2 or not argv[0].isdigit():
        print(__doc__)
        return 2
    record = Path(argv[1])
    record.parent.mkdir(parents=True, exist_ok=True)
    record.write_text("", encoding="utf-8")
    server = ThreadingHTTPServer(("127.0.0.1", int(argv[0])), make_handler(record))
    print(f"record_proxy: refusing and recording at http://127.0.0.1:{argv[0]} into {record}", flush=True)
    server.serve_forever()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
