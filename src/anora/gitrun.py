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
    -c log.showSignature=false          no signature checked on git log or show, and gpg.program, gpg.openpgp.program,
                                        gpg.x509.program and gpg.ssh.program point at the empty folder, which no
                                        system runs
    -c diff.ignoreSubmodules=all        a submodule's own configuration (its filters) is never read, so git status
    -c submodule.recurse=false          and the rest leave submodules out (the backup line's status also says
                                        --ignore-submodules=all, which a submodule.<name>.ignore cannot override)
    filter.<name>.<clean|smudge|process>=  for each filter the repository's own configuration (scope local or
    filter.<name>.required=false        worktree, includes followed) defines: an empty command, so git reads the file
                                        as it is, and not required, so git does not fail for want of it; given in
                                        GIT_CONFIG_COUNT, GIT_CONFIG_KEY_n and GIT_CONFIG_VALUE_n (git 2.31 and later),
                                        where a name with '=' is not cut, and as -c too for older git when the name has
                                        no '=' (-c cuts its argument at the first '=')

and a command that only reads (write=False) runs with GIT_OPTIONAL_LOCKS=0, so git status does not take
.git/index.lock or write a refreshed index: reading the backup line writes nothing in .git.
"""
from __future__ import annotations

import os
import subprocess
import tempfile
from pathlib import Path

SAFE = ("-c", "core.fsmonitor=false", "-c", "commit.gpgSign=false", "-c", "log.showSignature=false",
        "-c", "diff.ignoreSubmodules=all", "-c", "submodule.recurse=false")
SIGNERS = ("gpg.program", "gpg.openpgp.program", "gpg.x509.program", "gpg.ssh.program")


def _filters(folder: Path) -> list[tuple[str, str]]:
    """(key, value) overrides emptying each filter command the repository's own configuration defines, each such
    filter not required; none when git cannot say (the command itself then says why)."""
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
            out += [(name, ""), (name.rsplit(".", 1)[0] + ".required", "false")]
    return out


def run(folder, *args: str, write: bool = False, timeout: float = 60) -> subprocess.CompletedProcess:
    """git ARGS in folder, its output as UTF-8 text, never raising for git's own exit code (OSError and
    subprocess.SubprocessError when git cannot be run or does not finish, as subprocess.run raises them)."""
    folder = Path(folder)
    env = dict(os.environ) if write else {**os.environ, "GIT_OPTIONAL_LOCKS": "0"}
    filters = _filters(folder)
    n = int(env["GIT_CONFIG_COUNT"]) if env.get("GIT_CONFIG_COUNT", "").isdigit() else 0
    for i, (key, value) in enumerate(filters, n):
        env[f"GIT_CONFIG_KEY_{i}"], env[f"GIT_CONFIG_VALUE_{i}"] = key, value
    env["GIT_CONFIG_COUNT"] = str(n + len(filters))
    old = [a for key, value in filters if "=" not in key for a in ("-c", f"{key}={value}")]
    with tempfile.TemporaryDirectory(prefix="anora-no-hooks-") as hooks:
        signers = [a for key in SIGNERS for a in ("-c", f"{key}={hooks}")]
        return subprocess.run(["git", *SAFE, "-c", f"core.hooksPath={hooks}", *signers, *old, *args], cwd=folder,
                              env=env, capture_output=True, encoding="utf-8", errors="replace", timeout=timeout,
                              check=False)
