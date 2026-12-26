"""Finding and running the external programs Anora compares itself with: Stata and Rscript.

External programs are found, not assumed (docs/BUILD_GUIDE.md, "Two machines"):

1. an environment variable (ANORA_STATA, ANORA_RSCRIPT), which, when set, is the only place looked;
2. the known install places on this system: Stata 16 to 19 in /Applications/StataNow and /Applications/Stata on
   macOS and C:/Program Files/StataNow19 ... Stata16 on Windows, the newest version first and MP, SE, BE, IC
   within one; R in C:/Program Files/R/R-<version>, the highest version (4.10.0 after 4.9.0);
3. the PATH.

Stata runs in batch mode, which differs by system: `stata-mp -b do file.do` on macOS and Linux,
`StataMP-64.exe /e do file.do` on Windows. Either writes `file.log` into its working directory, so
run_stata runs in the do-file's own directory: keep do-files in a temporary directory.
"""
from __future__ import annotations

import os
import re
import shutil
import signal
import subprocess
import sys
from pathlib import Path

STATA_ENV = "ANORA_STATA"
RSCRIPT_ENV = "ANORA_RSCRIPT"

MAC_APPLICATIONS = Path("/Applications")
STATA_MAC_FOLDERS = ("StataNow", "Stata")       # /Applications/<folder>/Stata<ED>.app (PLAN_1_0 A7)
STATA_EDITIONS = ("MP", "SE", "BE", "IC")       # the best first; BE from Stata 17, IC up to 16
STATA_VERSIONS = range(16, 20)                  # Stata 16 to 19; C:\Program Files\Stata<v> or StataNow<v>
STATA_ON_PATH = ("stata-mp", "StataMP-64")
_STATA_WIN_FOLDER = re.compile(r"Stata(Now)?(\d+)", re.IGNORECASE)
RSCRIPT_ON_PATH = ("Rscript",)


def _is_windows() -> bool:
    """True when running on Windows."""
    return sys.platform == "win32"


def _from_env(var: str) -> Path | None:
    """The file the environment variable names, or None when it is unset or not a file."""
    v = os.environ.get(var)
    if not v:
        return None
    p = Path(v).expanduser()
    return p if p.is_file() else None


def _env_only(var: str) -> list[str] | None:
    """When the variable is set, a one-line list naming it as the only place looked; else None."""
    v = os.environ.get(var)
    return [f"${var} = {v} (set, so nothing else is looked for; it is not a file)"] if v else None


def _program_files() -> Path:
    """Windows' Program Files folder (%ProgramFiles%)."""
    return Path(os.environ.get("ProgramFiles", "C:/Program Files"))


def _stata_mac() -> list[Path]:
    """Stata's macOS executables in the order looked: each folder, MP to IC."""
    return [MAC_APPLICATIONS / f / f"Stata{ed}.app" / "Contents" / "MacOS" / f"stata-{ed.lower()}"
            for f in STATA_MAC_FOLDERS for ed in STATA_EDITIONS]


def _stata_windows() -> list[Path]:
    """Stata's Windows executables that may exist, in the order looked: the installed Stata 16 to 19 folders, the newest
    first (StataNow before Stata of the same version), MP to IC within one."""
    root = _program_files()
    folders = []
    for d in (root.iterdir() if root.is_dir() else []):
        m = _STATA_WIN_FOLDER.fullmatch(d.name)
        if m and int(m.group(2)) in STATA_VERSIONS:
            folders.append(((int(m.group(2)), bool(m.group(1))), d))
    return [d / f"Stata{ed}-64.exe" for _, d in sorted(folders, reverse=True) for ed in STATA_EDITIONS]


def stata_places() -> list[str]:
    """Where find_stata looks, in order, as text (for a skip or error message)."""
    if _env_only(STATA_ENV):
        return _env_only(STATA_ENV)
    mac = [str(MAC_APPLICATIONS / f / f"Stata{'|'.join(STATA_EDITIONS)}.app") for f in STATA_MAC_FOLDERS]
    win = str(_program_files() / f"StataNow{STATA_VERSIONS[-1]}..Stata{STATA_VERSIONS[0]}"
              / f"Stata{'|'.join(STATA_EDITIONS)}-64.exe")
    return [f"${STATA_ENV}", *mac, win, *(f"{n} on PATH" for n in STATA_ON_PATH)]


def find_stata() -> Path | None:
    """The Stata executable: $ANORA_STATA, else the known install places, else PATH; None if absent.

    When ANORA_STATA is set it is the only place looked (None if it names no file), so a wrong
    setting is noticed rather than silently replaced by another Stata.
    """
    if os.environ.get(STATA_ENV):
        return _from_env(STATA_ENV)
    for p in (*_stata_mac(), *_stata_windows()):
        if p.is_file():
            return p
    for name in STATA_ON_PATH:
        w = shutil.which(name)
        if w:
            return Path(w)
    return None


def rscript_places() -> list[str]:
    """Where find_rscript looks, in order, as text (for a skip or error message)."""
    if _env_only(RSCRIPT_ENV):
        return _env_only(RSCRIPT_ENV)
    out = [f"${RSCRIPT_ENV}", *(f"{n} on PATH" for n in RSCRIPT_ON_PATH)]
    if _is_windows():
        out.append(r"C:\Program Files\R\R-*\bin\Rscript.exe")
    elif sys.platform == "darwin":
        out.append("/Library/Frameworks/R.framework/Resources/bin/Rscript")
    return out


def find_rscript() -> Path | None:
    """Rscript: $ANORA_RSCRIPT (the only place looked when set), else PATH, else the standard install
    place (Windows: the newest C:\\Program Files\\R\\R-*\\bin\\Rscript.exe; macOS: the R framework).
    None if absent."""
    if os.environ.get(RSCRIPT_ENV):
        return _from_env(RSCRIPT_ENV)
    for name in RSCRIPT_ON_PATH:
        w = shutil.which(name)
        if w:
            return Path(w)
    if _is_windows():
        root = _program_files() / "R"
        found = sorted(root.glob("R-*/bin/Rscript.exe"), key=lambda p: _version_key(p.parts[-3])) if root.is_dir() else []
        if found:
            return found[-1]
    elif sys.platform == "darwin":
        p = Path("/Library/Frameworks/R.framework/Resources/bin/Rscript")
        if p.is_file():
            return p
    return None


def _version_key(name: str) -> tuple:
    """"R-4.10.0" -> (1, 4, 10, 0): R's folders by version, a name without one ("R-devel") first."""
    m = re.fullmatch(r"R-(\d+(?:\.\d+)*)", name)
    return (1, *map(int, m.group(1).split("."))) if m else (0, name)


def _kill_tree(proc: subprocess.Popen) -> None:
    """Stop a process and everything it started."""
    if _is_windows():
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(proc.pid)], capture_output=True, check=False)
    else:
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            pass
    try:
        proc.kill()
    except OSError:
        pass
    proc.wait()


def run_stata(do_file: Path, timeout: float, stata: Path | None = None, env: dict | None = None) -> Path:
    """Run a do-file in Stata's batch mode and return the path of the log it wrote.

    Runs in do_file's directory (Stata writes `<stem>.log` there) as a direct subprocess, never
    through a shell, with env as its environment (None: this process's). After `timeout` seconds
    the process tree is killed and TimeoutError raised.
    Raises FileNotFoundError when Stata is not found (pass `stata` to choose one) and RuntimeError
    when Stata wrote no log. Errors inside the do-file do not raise: Stata reports them in the log
    as `r(<code>);`, which the caller reads.
    """
    do_file = Path(do_file).resolve()
    exe = stata or find_stata()
    if exe is None:
        raise FileNotFoundError("Stata not found: looked for " + ", ".join(stata_places()))
    cwd = do_file.parent
    log = cwd / (do_file.stem + ".log")
    if log.exists():
        log.unlink()
    windows = _is_windows() or Path(exe).suffix.lower() == ".exe"
    args = [str(exe), "/e" if windows else "-b", "do", do_file.name]
    kw: dict = {
        "cwd": str(cwd), "stdin": subprocess.DEVNULL, "stdout": subprocess.PIPE, "stderr": subprocess.STDOUT,
        "env": env,
    }
    if _is_windows():
        kw["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP
    else:
        kw["start_new_session"] = True
    proc = subprocess.Popen(args, **kw)
    try:
        out, _ = proc.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        _kill_tree(proc)
        raise TimeoutError(f"Stata did not finish {do_file.name} within {timeout:g} s; stopped it") from None
    if not log.is_file():
        text = out.decode("utf-8", "replace").strip() if out else ""
        raise RuntimeError(
            f"Stata wrote no log for {do_file.name} (exit code {proc.returncode})"
            + (f": {text}" if text else "")
        )
    return log
