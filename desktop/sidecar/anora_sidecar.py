"""Door B's sidecar entry (PLAN_1_0 0.3, the door B spike; docs/findings/door_b_spike.md). The desktop shell runs it
with the bundled python-build-standalone interpreter, `python -I -X utf8 anora_sidecar.py [--port N]` (UTF-8 output,
also on Windows), its input and output piped. It runs `anora start --no-browser --port N` (anora.server.launcher),
which prints one line holding the start screen's one-time link (anora.server.token); the shell reads that line and
opens the link in its own webview, never in a browser, so the launch's cookie lands in the webview.

The port: N, else 8750 as `anora start` asks for, taking the next free one up to 8799 when it is taken (anora.server
.port). Call: a fixed first port rather than any free one, since the page's settings live in localStorage, which a
webview keeps per origin, so a new port at each start would lose them (the vision's state table).

Stopping: the shell never writes to the sidecar's input, and its end of the pipe closes when the shell goes away,
whether its window was closed or it crashed or was killed. On that end of input the sidecar stops as Ctrl+C stops
`anora start` (SIGINT, which uvicorn takes as a clean stop), and exits outright GRACE_SECONDS later if that has not
finished, so no Python is left running without its window. This works the same on Windows, macOS and Linux, where a
child is not stopped with its parent by default. Run from a terminal (input a terminal), it does not watch.

`anora_sidecar.py --remove-settings` removes Anora's settings instead (anora.userstate: the settings folder's files and
the AI key in the keychain) and prints what it removed: the Windows uninstaller runs it when its "delete the
application data" box is ticked (desktop/src-tauri/windows/hooks.nsh), before the sidecar itself is removed.

The third-party notices and the SBOM of the installed app sit one folder up from this file (RESOURCES); the sidecar
names that folder in ANORA_NOTICES, so Settings, About shows the desktop app's own copy, not the wheel's."""
from __future__ import annotations

import os
import signal
import sys
import threading
from pathlib import Path

DEFAULT_PORT = 8750
# the app's resource folder, one up from this file's sidecar/: tauri.conf.json bundles THIRD_PARTY_NOTICES.txt and
# sbom.cdx.json there (made by tools/release/licences.py notices desktop in desktop/scripts/build_sidecar.sh)
RESOURCES = Path(__file__).resolve().parent.parent
GRACE_SECONDS = 5.0


def _stop_when_input_closes() -> None:
    """Read the input to its end, then stop the server; exit outright if it has not stopped GRACE_SECONDS later."""
    try:
        while sys.stdin.buffer.read1(65536):
            pass
    except (OSError, ValueError):
        pass
    timer = threading.Timer(GRACE_SECONDS, os._exit, args=(0,))
    timer.daemon = True
    timer.start()
    signal.raise_signal(signal.SIGINT)


def main(argv: list[str]) -> int:
    """Serve the start screen until the input closes (or Ctrl+C); argv: [--port N]."""
    port = DEFAULT_PORT
    if argv == ["--remove-settings"]:
        from anora.userstate import remove
        got = remove()
        print(f"Anora's settings removed from {got['folder']}: {len(got['removed'])} files"
              f"{', and the AI key from the keychain' if got['key'] else ''}")
        return 0
    if argv[:1] == ["--port"] and len(argv) == 2 and argv[1].isdigit():
        port = int(argv[1])
    elif argv:
        print("usage: anora_sidecar.py [--port N | --remove-settings]", file=sys.stderr)
        return 2
    if sys.stdin is not None and not sys.stdin.isatty():
        threading.Thread(target=_stop_when_input_closes, daemon=True, name="anora-sidecar-parent").start()
    os.environ["ANORA_DESKTOP"] = "1"       # so Check for updates gives the desktop app's way to update (anora.updates)
    os.environ["ANORA_NOTICES"] = str(RESOURCES)    # so About shows this app's own notices (anora.server.manual)
    from anora.cli import main as anora
    return anora(["start", "--no-browser", "--port", str(port)])


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
