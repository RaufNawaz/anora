"""The project folder as the Code view sees it: text files anywhere in it open read-only; only files under code/ are
created, written, renamed or deleted.

    tree(project_dir)                                   [{path, kind: "file"|"dir", writable, size}]
    read(project_dir, rel)                              {path, text, sha256, writable, unit}
    write(project_dir, rel, text, base_sha256)          {path, sha256}; refused when base_sha256 is not the file's now
    create(project_dir, rel, unit) / rename(...) / delete(...)

`rel` is a POSIX path relative to the project folder; anything that resolves outside it (`..`, an absolute path, a
drive, a link that leads out) is refused. Not listed, so never opened: build/ (large or binary, and the layers hold
blinded values), dot-folders, analyses/units/ (each test's per-unit values) and data tables (.csv) outside code/ and
checks/, which may hold blinded values too; nor, while the plan blinds a variable of its test, a conjecture file
holding the test's data inline. What is listed is decided on the path as the file system spells it. A file's bytes are kept as written (no line-ending change), so its
SHA-256 is that of the text read back.

Every write names the version it read: base_sha256 is the file's SHA-256 as read (None: there was no file), and
Conflict, nothing written, when the file differs now (another tab, an edit on disk, a run's table lines). The check
is made again with the write under a lock, as a rename's and a delete's are, so two of the server's threads writing
from one base cannot both write (as analysis.prereg.replace_plan and paper/labels.replace do).
"""
from __future__ import annotations

import hashlib
import os
import re
import threading
from pathlib import Path, PurePosixPath

from anora import project as proj
from anora.workbench import EXT, Blinded, Conflict, NotFound, WorkbenchError, need_language

TEXT = {".do", ".ado", ".r", ".py", ".md", ".tex", ".bib", ".txt", ".toml", ".tsv", ".csv", ".json", ".jsonl", ".yml",
        ".yaml", ".log", ".rmd", ".ipynb", ".sh", ".bat"}
DOTFILES = {".gitignore", ".gitattributes"}
SKIP = {"build", "node_modules", "__pycache__"}
MAX_BYTES = 2_000_000          # a larger file is not opened in the editor
_UNIT = re.compile(r"^\s*(?:\*|#)\s*anora: table (\S+)\s*$", re.MULTILINE)
# A check of what is on disk and the change it guards, as one step for this process (the server's threads).
_WRITING = threading.Lock()


def sha256(data: bytes) -> str:
    """The SHA-256 of bytes, as hex."""
    return hashlib.sha256(data).hexdigest()


def resolve(project_dir, rel) -> Path:
    """The path of rel inside the project folder; WorkbenchError for anything that is not a plain relative POSIX
    path or that resolves outside the folder (a link included)."""
    if not isinstance(rel, str) or not rel or rel.startswith("/") or "\\" in rel or ":" in rel:
        raise WorkbenchError(f"{rel!r}: give a path relative to the project folder, with / between folders")
    parts = PurePosixPath(rel).parts
    if any(p in ("", ".", "..") for p in parts) or "/".join(parts) != rel.rstrip("/"):
        raise WorkbenchError(f"{rel!r}: a path inside the project folder, without . or ..")
    root = Path(project_dir).resolve()
    path = root.joinpath(*parts)
    try:
        path.resolve().relative_to(root)
    except ValueError:
        raise WorkbenchError(f"{rel!r} leads outside the project folder") from None
    return path


def listed(rel: str) -> bool:
    """Whether the editor lists and opens the file rel (see the module's docstring)."""
    parts = PurePosixPath(rel).parts
    name = parts[-1]
    if parts[0] in SKIP or any(p.startswith(".") for p in parts[:-1]) or parts[:2] == ("analyses", "units"):
        return False
    if name in DOTFILES:
        return True
    ext = PurePosixPath(name).suffix.lower()
    return not name.startswith(".") and ext in TEXT and (ext != ".csv" or parts[0] in ("code", "checks"))


def writable(rel: str) -> bool:
    """A path under code/, the only folder the editor changes."""
    parts = PurePosixPath(rel).parts
    return len(parts) >= 2 and parts[0] == "code"


def unit_of(text: str) -> str | None:
    """The unit level named by the file's `anora: table <unit>` line, or None (a note, a helper script)."""
    m = _UNIT.search(text[:4000])
    return m.group(1) if m else None


def tree(project_dir) -> list[dict]:
    """Every listed file and every folder holding one, with code/ and its folders always, sorted by path."""
    root = Path(project_dir).resolve()
    files, dirs = [], {"code"}
    for d, subs, names in os.walk(root):
        here = Path(d).relative_to(root).as_posix()
        here = "" if here == "." else here + "/"
        subs[:] = sorted(s for s in subs if s not in SKIP and not s.startswith("."))
        if here.startswith("code/"):
            dirs.add(here.rstrip("/"))
        for n in sorted(names):
            rel, f = here + n, Path(d) / n
            if listed(rel) and f.resolve().is_relative_to(root):     # a link leading out is not listed
                files.append({"path": rel, "kind": "file", "writable": writable(rel), "size": f.stat().st_size})
                dirs.update(x.as_posix() for x in PurePosixPath(rel).parents if x.as_posix() != ".")
    return sorted([*files, *({"path": x, "kind": "dir", "writable": x.split("/")[0] == "code", "size": 0}
                             for x in dirs)], key=lambda e: e["path"])


def read(project_dir, rel: str) -> dict:
    """A listed text file: {path, text, sha256, writable, unit}. NotFound when absent; WorkbenchError when it is
    not listed, too large or not UTF-8."""
    path = resolve(project_dir, rel)
    if not path.is_file():
        raise NotFound(f"no file {rel}")
    real = on_disk(project_dir, path)
    if not (listed(rel) and listed(real)):
        raise WorkbenchError(f"{rel} is not opened in the editor (build/, data tables and per-unit values are not)")
    data = path.read_bytes()
    if len(data) > MAX_BYTES:
        raise WorkbenchError(f"{rel} is {len(data):,} bytes; the editor opens files up to {MAX_BYTES:,}")
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        raise WorkbenchError(f"{rel} is not UTF-8 text") from None
    _not_blinded(project_dir, real, text)
    return {"path": rel, "text": text, "sha256": sha256(data), "writable": writable(rel), "unit": unit_of(text)}


def on_disk(project_dir, path: Path) -> str:
    """path as the file system spells it, relative to the project folder: Windows and macOS open
    Analyses/units/..., build./... or an 8.3 short name as analyses/units/... and build/..., so what is listed and
    writable is decided on this spelling, not the one asked for."""
    return path.resolve().relative_to(Path(project_dir).resolve()).as_posix()


def _not_blinded(project_dir, real: str, text: str) -> None:
    """Blinded when real is a conjecture file holding its test's data inline (written before the plan) and the plan
    now blinds a variable of that test, as anora.workbench.conjecture.write_for would not write it now."""
    from anora.workbench import conjecture
    test = conjecture.test_of(real)
    if test is None or "anora: table " in text:
        return
    from anora.analysis.log import read_log
    e = next((x for x in read_log(project_dir) if x.get("id") == test), None)
    hit = conjecture.blinded_in(project_dir, e["spec"]) if e and e.get("spec") else []
    if hit:
        raise Blinded(f"{real} holds the data of test {test}, and outcome blinding is on until the plan is sealed: "
                      f"{', '.join(hit)} {'is' if len(hit) == 1 else 'are'} blinded (`anora plan seal` lifts it)")


def _code_file(project_dir, rel: str) -> Path:
    """The path of rel, refused unless it is a listed text file under code/."""
    path = resolve(project_dir, rel)
    real = on_disk(project_dir, path)
    if not (writable(rel) and listed(rel) and writable(real) and listed(real)):
        raise WorkbenchError(f"{rel}: only text files under code/ can be changed in the editor")
    return path


def write(project_dir, rel: str, text: str, base_sha256: str | None) -> dict:
    """Write a file under code/ (folders made as needed) over the version read: {path, sha256}. base_sha256 is the
    file's SHA-256 as read, None when there was no file; Conflict, nothing written, when the file on disk is not
    that version now."""
    path = _code_file(project_dir, rel)
    if not isinstance(text, str):
        raise WorkbenchError("text must be a string")
    if base_sha256 is not None and not isinstance(base_sha256, str):
        raise WorkbenchError("base_sha256 is the file's sha256 as text, or null")
    data = text.encode("utf-8")
    with _WRITING:
        now = sha256(path.read_bytes()) if path.is_file() else None
        if now != base_sha256:
            raise Conflict(f"{rel} is no longer on disk (renamed or deleted since it was opened)" if now is None else
                           f"{rel} is on disk now (made since it was opened here); open it to see it" if base_sha256
                           is None else f"{rel} changed on disk since it was opened; open it again to see the change")
        proj.write_bytes(path, data)        # whole or not at all: a full disk never leaves the script cut short
    return {"path": rel, "sha256": sha256(data)}


def create(project_dir, rel: str, unit: str | None) -> dict:
    """A new file under code/ (Conflict when it exists): with a unit, a code file in the project's language whose
    first lines load that level's table; without, an empty note. Returns it as read() does."""
    from anora.workbench import table
    path = _code_file(project_dir, rel)
    if path.exists():
        raise Conflict(f"{rel} exists")
    text = ""
    if unit is not None:
        lang = need_language(project_dir)
        if not rel.endswith(EXT[lang]):
            raise WorkbenchError(f"{rel}: a {lang} file ends in {EXT[lang]}")
        text = table.block(project_dir, rel, unit, lang) + "\n"
    write(project_dir, rel, text, None)
    return read(project_dir, rel)


def rename(project_dir, src: str, dst: str) -> dict:
    """Move a file under code/ to dst (Conflict when dst exists); the variables it owns follow it. {path}."""
    from anora.workbench import variables
    a, b = _code_file(project_dir, src), _code_file(project_dir, dst)
    with _WRITING:                          # os.replace would write over a dst made after the check
        if not a.is_file():
            raise NotFound(f"no file {src}")
        if b.exists():
            raise Conflict(f"{dst} exists")
        b.parent.mkdir(parents=True, exist_ok=True)
        os.replace(a, b)
        variables.moved(project_dir, src, dst)
    return {"path": dst}


def delete(project_dir, rel: str) -> None:
    """Delete a file under code/; Conflict while it owns kept variables (they would lose what makes them)."""
    from anora.workbench import variables
    path = _code_file(project_dir, rel)
    with _WRITING:
        if not path.is_file():
            raise NotFound(f"no file {rel}")
        owned = variables.owned_by(project_dir, rel)
        if owned:
            raise Conflict(f"{rel} makes the kept variable(s) {', '.join(owned)}; it is what rebuilds them")
        path.unlink()
