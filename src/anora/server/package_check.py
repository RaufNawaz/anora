"""Verify a package on the start screen (docs/SPEC_LAUNCHER.md, PLAN_1_0 VERIFY-ON-START): a replication package's
folder or .zip checked by Anora's own copy of the stdlib script every package carries (anora.export.verify_package:
the manifest, the log's hash chain, each logged test's Python script rerun where pandas is), the rule `python
verify_package.py` applies and `anora verify` (anora.export.verify) applies too. Anora's copy is run, never the
package's, so a package cannot vouch for itself: a changed verify_package.py in it fails its manifest like any file.

Route, added to the launcher (anora.server.launcher) by add_routes:

    POST /api/start/verify   {path}: a job running the script on the folder or .zip -> {package, rows: [{check,
                             result: PASS | FAIL | SKIP, detail}], summary: the lines it prints after them, code: its
                             exit code}; a folder that is not a package fails with the script's sentence

Nothing is opened and nothing is written: no project is mounted, the recent list is not touched, the script runs in a
temporary folder of its own (removed afterwards) and writes nothing in the package (a .zip is unpacked in a temporary
folder of the script's own); a cancel stops it.
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path
from typing import Annotated

from fastapi import Body

from anora.analysis.jobs import Handle
from anora.export import verify_package as vp

SCRIPT = Path(vp.__file__)
ROW = re.compile(r"^(PASS|FAIL|SKIP)  (\S+)  (.*)$")
HEAD = "verify_package.py: "
ASK = "Give the package's folder or its .zip."


def package(text) -> Path:
    """The folder or .zip named, or a ValueError saying why it cannot be checked."""
    if not isinstance(text, str) or not text.strip():
        raise ValueError(ASK)
    p = Path(text.strip()).expanduser()
    if not p.exists():
        raise ValueError(f"{p}: there is no such folder or file.")
    if not (p.is_dir() or zipfile.is_zipfile(p)):
        raise ValueError(f"{p} is neither a folder nor a .zip.")
    return p.resolve()


def read(stdout: str) -> tuple[list[dict], list[str]]:
    """The script's rows, as it prints them, and the lines it prints after them."""
    rows, summary = [], []
    for line in stdout.splitlines():
        m = ROW.match(line)
        if m:
            rows.append({"check": m.group(2), "result": m.group(1), "detail": m.group(3)})
        elif rows and line.strip():
            summary.append(line.strip())
    return rows, summary


def verify_job(h: Handle, path: Path) -> dict:
    """The script run on the package with this Python (its packages, so the Python reruns are made where pandas is),
    isolated from the user's site and PYTHON* settings, writing no bytecode."""
    h.progress("verify", f"Checking {path.name} with verify_package.py: its manifest, its log's chain, its Python "
                         "scripts rerun (a minute or two)")
    env = {k: v for k, v in os.environ.items() if not k.startswith("PYTHON")}
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    tmp = tempfile.mkdtemp(prefix="anora-verify-start-")
    p = subprocess.Popen([sys.executable, "-I", "-B", str(SCRIPT), str(path)], cwd=tmp, env=env,
                         stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    try:
        while True:
            try:
                out, _ = p.communicate(timeout=0.25)
                break
            except subprocess.TimeoutExpired:
                h.check()
    finally:
        if p.poll() is None:
            p.kill()
            p.communicate()
        shutil.rmtree(tmp, ignore_errors=True)
    text = out.decode("utf-8", "replace")
    rows, summary = read(text)
    if not rows:
        last = (text.strip().splitlines() or [f"verify_package.py stopped (exit code {p.returncode})"])[-1]
        raise ValueError(last.removeprefix(HEAD))
    return {"package": str(path), "rows": rows, "summary": summary, "code": p.returncode}


def add_routes(app, jobs, checked) -> None:
    """POST /api/start/verify on the launcher's app; `checked` turns a ValueError into its 422."""

    @app.post("/api/start/verify")
    def verify(body: Annotated[dict | None, Body()] = None):
        """A job checking a replication package with Anora's verify_package.py."""
        path = checked(package, (body or {}).get("path"))
        return {"job": jobs.submit("verify-package", verify_job, path, handle=True)}
