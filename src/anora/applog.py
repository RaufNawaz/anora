"""Anora's own log file (PLAN_1_0 A8): what went wrong, kept where a person can send it to whoever helps them.

    <settings folder>/logs/anora.log     the folder of anora.ai.settings.folder(): %APPDATA%\\anora on Windows,
                                         ~/Library/Application Support/anora on macOS, ~/.config/anora elsewhere

Five files of 1 MB (anora.log, anora.log.1 ... anora.log.4). start() writes one line of versions (Anora, Python, the
system, the numerical packages) and from then on every warning and error logged in this process. A failing server
route is written by route_error, and a failing queued job (anora.analysis.jobs) by job_error with its kind: the method and path (no query string), the error's type and where it was raised,
file and line. Its message is not written, nor any local variable, because either may hold a value of the data the
route read; paths are written relative to the project, to Anora's package or to the Python installation, and the
home folder as ~. Nothing here is a statistic or part of a project: the file lives outside every project folder.
"""
from __future__ import annotations

import logging
import platform
import sys
import traceback
from importlib import metadata
from logging.handlers import RotatingFileHandler
from pathlib import Path

LOGS = "logs"
FILE = "anora.log"
MAX_BYTES = 1_000_000
BACKUPS = 4                          # with the current file, five
PACKAGES = ("numpy", "scipy", "pandas", "statsmodels", "geopandas", "fastapi", "uvicorn")

_state: dict = {"handler": None, "project": None}
log = logging.getLogger(__name__)


def path() -> Path:
    """<settings folder>/logs/anora.log (not created here)."""
    from anora.ai.settings import folder
    return folder() / LOGS / FILE


def _versions() -> str:
    """"Anora 0.0.1; Python 3.13.1 (CPython); Linux 6.1 x86_64; numpy 2.5.5; ..." for the installed packages."""
    import anora
    out = [f"Anora {anora.__version__}", f"Python {platform.python_version()} ({platform.python_implementation()})",
           f"{platform.system()} {platform.release()} {platform.machine()}".strip()]
    for name in PACKAGES:
        try:
            out.append(f"{name} {metadata.version(name)}")
        except metadata.PackageNotFoundError:
            continue
    return "; ".join(out)


def _started() -> logging.LogRecord:
    return logging.LogRecord(__name__, logging.INFO, __file__, 0, "started: %s", (_versions(),), None)


class _File(RotatingFileHandler):
    """The log file, which makes its folder when it opens it; with `head`, the versions line goes before its first."""
    head = False

    def _open(self):
        Path(self.baseFilename).parent.mkdir(parents=True, exist_ok=True)
        return super()._open()

    def emit(self, record):
        if self.head:
            self.head = False
            super().emit(_started())
        super().emit(record)


def start(project_dir=None, *, lazy: bool = False) -> Path | None:
    """Write warnings and errors of this process to the log file, beginning with the versions; once per process
    (a later call only changes the project paths are written relative to). None when the folder cannot be made.
    lazy: no folder, file or versions line until the first warning (the running server, after Anora's settings are
    removed, anora.userstate)."""
    if project_dir is not None:
        _state["project"] = Path(project_dir).resolve()
    h = _state["handler"]
    if h is not None:
        return Path(h.baseFilename)
    p = path()
    try:
        if not lazy:
            p.parent.mkdir(parents=True, exist_ok=True)
        h = _File(p, maxBytes=MAX_BYTES, backupCount=BACKUPS, encoding="utf-8", delay=True)
    except OSError:
        return None                       # a log file is a help, never a reason not to start
    h.setLevel(logging.WARNING)
    h.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    root = logging.getLogger()
    root.addHandler(h)
    if root.level > logging.WARNING:
        root.setLevel(logging.WARNING)
    _state["handler"] = h
    if lazy:
        h.head = True
    else:
        h.emit(_started())
    return p


def stop() -> None:
    """Stop writing the log file (the tests use it)."""
    h = _state["handler"]
    if h is not None:
        logging.getLogger().removeHandler(h)
        h.close()
    _state.update(handler=None, project=None)


def portable(filename: str) -> str:
    """A source file's path relative to the project, to the folder holding Anora's package, to a site-packages
    folder or to the Python installation; else with the home folder as ~."""
    import anora
    p = Path(filename)
    roots = [(_state["project"], "<project>/"), (Path(anora.__file__).resolve().parent.parent, ""),
             *((Path(x), "") for x in sys.path if x.endswith("site-packages")),
             (Path(sys.prefix), "<python>/"), (Path(sys.base_prefix), "<python>/"), (Path.home(), "~/")]
    for root, mark in roots:
        if root is None:
            continue
        try:
            return mark + p.resolve().relative_to(root.resolve()).as_posix()
        except (ValueError, OSError):
            continue
    return p.as_posix()


def route_error(method: str, route: str, exc: BaseException) -> None:
    """Write a failed request: method, path, the error's type and its frames (file and line), never its message."""
    _error(f"{method} {route}", exc)


def job_error(kind: str, exc: BaseException) -> None:
    """Write a failed queued job (a test run, a local run, a workbench code run) as route_error writes a request."""
    _error(f"job {kind}", exc)


def _error(what: str, exc: BaseException) -> None:
    """"<what> failed: <type> (raised while handling ...)" and the frames, file and line; never the message."""
    frames = traceback.extract_tb(exc.__traceback__)
    where = "\n".join(f"  {portable(f.filename)}:{f.lineno} in {f.name}" for f in frames)
    chain = []
    cause = exc.__cause__ or exc.__context__
    while cause is not None and len(chain) < 5:
        chain.append(type(cause).__qualname__)
        cause = cause.__cause__ or cause.__context__
    after = f" (raised while handling {', '.join(chain)})" if chain else ""
    log.error("%s failed: %s%s; its message is not written, as it may hold data\n%s", what,
              type(exc).__qualname__, after, where)


class LogErrors:
    """ASGI middleware: a request whose handler raises is written by route_error, then the error goes on as before."""

    def __init__(self, app):
        """Wrap the ASGI app."""
        self.app = app

    async def __call__(self, scope, receive, send):
        """Pass the request on; on an exception, log it and re-raise."""
        try:
            await self.app(scope, receive, send)
        except Exception as e:
            if scope.get("type") == "http":
                route_error(scope.get("method", ""), scope.get("path", ""), e)
            raise
