"""Every git command Anora runs in a project's folder (anora.analysis.anchor's commit and backup line,
anora.analysis.review, anora.analysis.merge's install, anora.author's name), run so that nothing the folder's own git
configuration names is run with it. A project folder can arrive with its .git (a co-author's zip, a synced folder),
and git runs programs that configuration names: core.fsmonitor on any command that reads the work tree (git status,
add, diff), the repository's hooks (a commit's; post-index-change whenever the index is written), a filter's clean
command on a file git hashes, a signing program on a commit. So each command gets:

    -c core.fsmonitor=false             no file-system monitor
    -c core.hooksPath=<an empty folder> no hook runs (a commit holds the log alone; the folder's hooks are not
                                        Anora's to run)
    -c commit.gpgSign=false             no signing program
    -c filter.<name>.<clean|smudge|process>=   for each filter the repository's own configuration (scope local or
                                        worktree, includes followed) defines: an empty command, so git reads the file
                                        as it is

and a command that only reads (write=False) runs with GIT_OPTIONAL_LOCKS=0, so git status does not take
.git/index.lock or write a refreshed index: reading the backup line writes nothing in .git.
"""
from __future__ import annotations

import os
import subprocess
import tempfile
from pathlib import Path

SAFE = ("-c", "core.fsmonitor=false", "-c", "commit.gpgSign=false")


def _filters(folder: Path) -> list[str]:
    """-c overrides emptying each filter command the repository's own configuration defines; none when git cannot
    say (the command itself then says why)."""
    try:
        p = subprocess.run(["git", *SAFE, "config", "--show-scope", "--includes", "--name-only", "--get-regexp",
                            r"^filter\..*\.(clean|smudge|process)$"], cwd=folder, capture_output=True,
                           encoding="utf-8", errors="replace", timeout=60, check=False)
    except (OSError, subprocess.SubprocessError):
        return []
    out = []
    for line in p.stdout.splitlines():
        scope, _, name = line.partition("\t")
        if scope in ("local", "worktree") and name:
            out += ["-c", f"{name}="]
    return out


def run(folder, *args: str, write: bool = False, timeout: float = 60) -> subprocess.CompletedProcess:
    """git ARGS in folder, its output as UTF-8 text, never raising for git's own exit code (OSError and
    subprocess.SubprocessError when git cannot be run or does not finish, as subprocess.run raises them)."""
    folder = Path(folder)
    env = dict(os.environ) if write else {**os.environ, "GIT_OPTIONAL_LOCKS": "0"}
    with tempfile.TemporaryDirectory(prefix="anora-no-hooks-") as hooks:
        return subprocess.run(["git", *SAFE, "-c", f"core.hooksPath={hooks}", *_filters(folder), *args], cwd=folder,
                              env=env, capture_output=True, encoding="utf-8", errors="replace", timeout=timeout,
                              check=False)
