"""Verify a package on the start screen (docs/SPEC_LAUNCHER.md, PLAN_1_0 VERIFY-ON-START): a replication package's
folder or .zip checked by Anora's own copy of the stdlib script every package carries (anora.export.verify_package:
the manifest, the log's hash chain, each logged test's Python script rerun where pandas is), the rule `python
verify_package.py` applies and `anora verify` (anora.export.verify) applies too. Anora's copy is run, never the
package's, so a changed verify_package.py in it fails its manifest like any file. The chain row is Anora's own check
of results/log.jsonl (anora.analysis.verify_log), never the package's results/verify_log.py, which the script runs
whenever the package's own MANIFEST.sha256 lists it as unchanged: anyone can write that manifest again, so a package
could otherwise vouch for its own chain. With no anchor (a hash recorded outside the package) an intact chain shows
only that the lines agree with one another, as the row says.

Route, added to the launcher (anora.server.launcher) by add_routes:

    POST /api/start/verify   {path}: a job running the script on the folder or .zip -> {package, rows: [{check,
                             result: PASS | FAIL | SKIP, detail}], summary: the lines it prints after them, code: its
                             exit code}; a folder that is not a package fails with the script's sentence

Nothing is opened and nothing is written: no project is mounted, the recent list is not touched, and nothing is
written in the package. Everything goes in one temporary folder of the job's own, removed afterwards, a cancel
included: a .zip is unpacked there (with the script's own rules) and the script is given the folder, and the script's
temporary folders (TMPDIR, TEMP, TMP) are made there; a cancel kills the script and the reruns it started.
"""
from __future__ import annotations

import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path
from typing import Annotated

from fastapi import Body

from anora.analysis import verify_log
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


def chain_row(root: str) -> dict | None:
    """Anora's own check of results/log.jsonl's chain, worded as the package's checker prints it; None when there is
    no log (the script's SKIP stands)."""
    log = Path(root) / "results" / "log.jsonl"
    if not log.is_file():
        return None
    try:
        ok, lines = verify_log.verify(log)
    except (OSError, UnicodeDecodeError) as e:
        return {"check": "chain", "result": "FAIL", "detail": f"results/log.jsonl cannot be read: {e}"}
    return {"check": "chain", "result": "PASS" if ok else "FAIL", "detail": " ".join(" ".join(lines).split())}


def _kill(p: subprocess.Popen) -> None:
    """The script and every rerun it started."""
    if os.name == "nt":
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(p.pid)], capture_output=True, check=False)
    else:
        try:
            os.killpg(p.pid, signal.SIGKILL)
        except OSError:
            pass
    p.kill()


def verify_job(h: Handle, path: Path) -> dict:
    """The script run on the package with this Python (its packages, so the Python reruns are made where pandas is),
    isolated from the user's site and PYTHON* settings, writing no bytecode; then the chain row is Anora's own."""
    h.progress("verify", f"Checking {path.name} with verify_package.py: its manifest, its log's chain, its Python "
                         "scripts rerun (a minute or two)")
    tmp = tempfile.mkdtemp(prefix="anora-verify-start-")
    env = {k: v for k, v in os.environ.items() if not k.startswith("PYTHON")}
    env.update(PYTHONDONTWRITEBYTECODE="1", TMPDIR=tmp, TEMP=tmp, TMP=tmp)
    p = None
    try:
        try:
            if path.is_dir():
                root = vp._root(str(path))
            else:
                vp._extract(str(path), os.path.join(tmp, "unpacked"))
                root = vp._root(os.path.join(tmp, "unpacked"))
        except (vp.PackageError, OSError, zipfile.BadZipFile) as e:
            raise ValueError(str(e)) from e
        h.check()
        p = subprocess.Popen([sys.executable, "-I", "-B", str(SCRIPT), root], cwd=tmp, env=env,
                             stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                             start_new_session=os.name != "nt")
        while True:
            try:
                out, _ = p.communicate(timeout=0.25)
                break
            except subprocess.TimeoutExpired:
                h.check()
    finally:
        if p is not None and p.poll() is None:
            _kill(p)
            p.communicate()
        shutil.rmtree(tmp, ignore_errors=True)
    text = out.decode("utf-8", "replace")
    rows, summary = read(text)
    if not rows:
        last = (text.strip().splitlines() or [f"verify_package.py stopped (exit code {p.returncode})"])[-1]
        raise ValueError(last.removeprefix(HEAD))
    chain = chain_row(root)
    rows = [chain if chain and r["check"] == "chain" else r for r in rows]
    failed = sorted({r["check"] for r in rows if r["result"] == "FAIL"})
    if summary and summary[0].startswith(("Nothing failed.", "Something failed: ")):
        summary[0] = f"Something failed: {', '.join(failed)}." if failed else "Nothing failed."
    return {"package": str(path), "rows": rows, "summary": summary, "code": 1 if failed else 0}


def add_routes(app, jobs, checked) -> None:
    """POST /api/start/verify on the launcher's app; `checked` turns a ValueError into its 422."""

    @app.post("/api/start/verify")
    def verify(body: Annotated[dict | None, Body()] = None):
        """A job checking a replication package with Anora's verify_package.py."""
        path = checked(package, (body or {}).get("path"))
        return {"job": jobs.submit("verify-package", verify_job, path, handle=True)}
