"""The server's port (PLAN_1_0 A5): bind 127.0.0.1 on the asked port, else the next free one up to LAST_PORT, and
listen at once, so the ready line `serve` prints names a port that already answers and two `anora open` at once each
get their own."""
from __future__ import annotations

import socket

LAST_PORT = 8799


class PortsInUse(OSError):
    """Every port bind_port may take is taken."""


def bind_port(port: int, last: int = LAST_PORT) -> socket.socket:
    """A socket bound to 127.0.0.1 and listening, on port or the first free one after it up to last (only port when
    it is above last). OSError naming the range when every one is taken."""
    for p in range(port, max(port, last) + 1):
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        # As uvicorn binds: a port left in TIME_WAIT by the last Anora is free again (a listening one never is);
        # on Windows, where SO_REUSEADDR would let two servers share a port, the port is held exclusively instead.
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            s.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        else:
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            s.bind(("127.0.0.1", p))
            s.listen(128)
        except OSError:
            s.close()
            continue
        return s
    raise PortsInUse(f"no free port on 127.0.0.1 from {port} to {max(port, last)}; stop another Anora or pass --port")
