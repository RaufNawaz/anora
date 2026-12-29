"""Conjecture files: when a test is logged, code/conjectures/<test id><ext> holds its generated code in the project's
language with the inline data block replaced by the lines that load the test's unit's table (anora.workbench.table).

The generators (anora.codegen) do not change; this is a separate step after them, which cuts out the block they
write between their "Data:" comment and the line that builds the data (Stata's `end`, R's `")`, Python's
`d = pd.DataFrame.from_records(...)`). The code is kept as generated, data inline, when the test has a composite
(built for that test, not a column of the table), when a key is longer than Stata's 32 characters (the do-file
names it otherwise) or when the block is not where it is expected. Unedited, the file fits the logged estimates to
1e-6, as anora.codegen.runlocal.compare checks the generated code (tests/unit/test_workbench_run.py).
"""
from __future__ import annotations

import sys
from pathlib import Path

from anora import project as proj
from anora.workbench import EXT, LANGS, language
from anora.workbench import table as tb

CONJECTURES = "code/conjectures"
# The generated code's last line of its data block, per language.
_END = {"stata": lambda x: x == "end", "r": lambda x: x == '")',
        "python": lambda x: x.startswith("d = pd.DataFrame.from_records(")}


def path_of(test_id, lang: str) -> str:
    """code/conjectures/<test id><ext>."""
    return f"{CONJECTURES}/{test_id}{EXT[lang]}"


def test_of(rel: str):
    """The logged test's id a conjecture file is named after, or None for any other file."""
    from anora.analysis.log import parse_id
    head, _, name = rel.rpartition("/")
    return parse_id(name.rsplit(".", 1)[0]) if head == CONJECTURES else None


def blinded_in(project_dir, spec: dict) -> list[str]:
    """The variables of a test's specification the plan blinds now (anora.server.plan_routes.spec_keys)."""
    from anora.analysis import prereg as pr
    from anora.server.plan_routes import spec_keys
    return sorted(spec_keys(spec) & set(pr.state(project_dir)["blinded"]))


def text(project_dir, ctx, e: dict, lang: str) -> str:
    """The conjecture file of logged entry e in lang (see the module's docstring)."""
    from anora.codegen.python import python_code
    from anora.codegen.r import r_code
    from anora.codegen.stata import stata_code
    from anora.stats.design import ensure_composite
    s = e["spec"]
    if s.get("composite"):              # the generators read "composite" from ctx; register it first
        ensure_composite(ctx, s["composite"], s["unit"])
    code = {"stata": stata_code, "r": r_code, "python": python_code}[lang](ctx, e)
    long_key = any(len(v["key"]) > 32 for v in [s["y"], *s["x"], *s["c"]])
    lines = code.split("\n")
    start = next((i for i, x in enumerate(lines) if x.startswith(("* Data:", "# Data:"))), None)
    end = None if start is None else next((i for i in range(start, len(lines)) if _END[lang](lines[i])), None)
    if s.get("composite") or long_key or end is None:
        return code
    return tb.block(project_dir, path_of(e["id"], lang), s["unit"], lang, ctx) + "\n" + \
        "\n".join([*lines[:start], *lines[end + 1:]])


def write_for(project_dir, ctx, e: dict) -> str | None:
    """Write e's conjecture file when the project has a language, e ran, and the file is not there yet (a person
    may have edited it). Returns its path, or None when nothing was written."""
    lang = language(project_dir)
    if lang not in LANGS or e.get("error") or not e.get("spec"):
        return None
    rel = path_of(e["id"], lang)
    f = Path(project_dir) / rel
    if f.exists():
        return None
    body = text(project_dir, ctx, e, lang)
    if "anora: table " not in body and blinded_in(project_dir, e["spec"]):    # data inline: not while blinded
        return None
    proj.write_bytes(f, body.encode("utf-8"))     # whole or absent: a cut-short file would never be written again
    return rel


def logged(project_dir, ctx, e: dict) -> None:
    """run_and_log's hook: write_for, never failing the logging (the test is logged already)."""
    from anora.analysis import jobs as jb
    if not (Path(project_dir) / "anora.toml").is_file():       # a log in a folder that is not a project
        return
    try:
        write_for(project_dir, jb.copy_context(ctx), e)
    except Exception as err:  # noqa: BLE001 - a conjecture file is a convenience; the log is what counts
        print(f"anora: the conjecture file of test {e.get('id')} was not written: {err}", file=sys.stderr)


def add_to_main(project_dir, rel: str, write: bool = False, base_sha256: str | None = None) -> dict:
    """The level's main file with rel's body (its table lines left out) appended under a comment naming the file
    and its test; a main file not there yet starts with the table lines, loaded once at its top. With write False
    nothing is written and sha256 is the main file's now (None when absent), to pass back as base_sha256; with write
    True the main file is written (Conflict unless base_sha256 is its version now, None: there was none, checked
    again with the write under files.write's lock) and sha256 is the new one. The
    main file then counts the names rel owns as made by it (and those kept from rel later: variables.keep), so its
    table leaves them out (Stata's gen would fail).
    Returns {main, before, after, sha256}."""
    from anora.workbench import COMMENT, Conflict, WorkbenchError, files, main_path, need_language
    from anora.workbench import variables as wv
    lang = need_language(project_dir)
    f = files.read(project_dir, rel)
    if f["unit"] is None:
        raise WorkbenchError(f"{rel} loads no table (no `anora: table` line), so it has no level's main file")
    main = main_path(f["unit"], lang)
    if rel == main:
        raise WorkbenchError(f"{rel} is the main file")
    mp = Path(project_dir) / main
    before = mp.read_bytes().decode("utf-8") if mp.is_file() else ""
    now = files.sha256(before.encode()) if mp.is_file() else None
    test = test_of(rel)
    head = f"{COMMENT[lang]} ---- from {rel}" + (f", test {test}" if test is not None else "") + " ----"
    top = tb.with_block(before, tb.block(project_dir, main, f["unit"], lang)) if "anora: table " not in before \
        else before
    after = top.rstrip("\n") + "\n\n" + head + "\n" + tb.without_block(f["text"]).rstrip("\n") + "\n"
    if not write:
        return {"main": main, "before": before, "after": after, "sha256": now}
    if base_sha256 != now:
        raise Conflict(f"{main} changed since it was shown; look at the change again")
    try:
        sha = files.write(project_dir, main, after, now)["sha256"]      # after was made from the bytes read as now
    except Conflict:
        raise Conflict(f"{main} changed since it was shown; look at the change again") from None
    wv.set_made(project_dir, main, wv.owned_by(project_dir, rel), add=True)
    return {"main": main, "before": before, "after": after, "sha256": sha}


def main_files(project_dir) -> list[str]:
    """The main files there are, the one owning the earliest-kept variable first (run-all's order), then by path."""
    import math

    from anora.workbench import need_language
    from anora.workbench import variables as wv
    code = wv.code_variables(project_dir)
    ext = EXT[need_language(project_dir)]
    mains = sorted(p.relative_to(project_dir).as_posix() for p in Path(project_dir).glob(f"code/main_*{ext}"))
    first = {m: min((r.options["number"] for r in code.values() if r.options.get("path") == m), default=math.inf)
             for m in mains}
    return sorted(mains, key=lambda m: (first[m], m))


def write_missing(project_dir) -> list[str]:
    """The conjecture file of every logged test that ran on the data as it is now and has none (after the
    language is first chosen). Returns the paths written."""
    from anora.analysis import jobs as jb
    from anora.analysis.log import read_log
    log = [e for e in read_log(project_dir) if not e.get("error") and e.get("spec")]
    if not log:
        return []
    ctx, _ = jb.ContextCache(project_dir).get()
    out = []
    for e in log:
        if jb.current_data_id(project_dir, ctx, e["spec"]) == e.get("dataId"):
            rel = write_for(project_dir, jb.copy_context(ctx), e)
            out += [rel] if rel else []
    return out
