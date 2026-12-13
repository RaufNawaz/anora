"""Running a code file: its table written, the file run in the project's language with the project folder as the
working folder (the time limit and process-tree stop of anora.codegen.runlocal), the table read back, the run logged.

    run_file(project_dir, rel, by=None)     blocking; the Run result (docs/PLAN_WORKBENCH_CONTRACT.md):
        {id, path, unit, language, state: "done"|"failed", ok, seconds, output, error, units, dropped,
         new: [{name, n, missing, min, mean, max, exists, same, owner}], refused: [{name, why}], sha256}

The program runs a copy of the file, build/code/run/<stem><ext>, with lines appended that save the table `d` (the
dataset in memory in Stata) to build/code/<stem>.out.csv at 17 digits; Stata's copy first changes to the project
folder (Stata runs in the do-file's folder). Read back: no unit that is not at the level and none twice, or nothing
comes back (said in "error"); a unit the script dropped gets no value. Each new numeric column is listed with its
counts, or refused with why; the columns the generated code makes for itself (y, x1.., c1.., touse, g_<group>) are
not listed. Every run appends a "code-run" event to analyses/log.jsonl: the file, its SHA-256, the language, whether
it finished, the test it is the conjecture file of, `via` (who asked: "rebuild", an AI) and the run's id. Runs of
edited code are outside Benjamini-Hochberg; the "what was tried" appendix counts them.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import threading
import time
import uuid
from collections import Counter
from pathlib import Path, PurePosixPath

from anora import project as proj
from anora.workbench import EXT, WorkbenchError, files, need_language
from anora.workbench import table as tb

RUNS = Path("build") / "code" / "runs"
OUTPUT_LINES = 200               # the end of the program's output kept in a result
_ONE = threading.Lock()         # run_file's: one run at a time
_GENERATED = re.compile(r"^(y|touse|constant|[xc]\d+|g_.+)$")      # the generated code's own working columns


def out_rel(rel: str) -> str:
    """build/code/<stem>.out.csv, where the appended lines save the table."""
    return tb.csv_rel(rel)[:-4] + ".out.csv"


def tail(lang: str, rel: str) -> str:
    """The lines appended to the run's copy of the file: save the table at full precision."""
    out = out_rel(rel)
    return "\n".join({
        "stata": ["", "* anora: the table saved back (appended to this run only)", "quietly ds, has(type numeric)",
                  "capture format `r(varlist)' %21.17g", f'export delimited using "{out}", replace datafmt'],
        "r": ["", "# anora: the table saved back (appended to this run only)",
              "local({", "  .o <- d",
              ('  for (.n in names(.o)) if (is.numeric(.o[[.n]])) .o[[.n]] <- ifelse(is.na(.o[[.n]]), "", '
              'sprintf("%.17g", as.double(.o[[.n]])))'),
              f'  write.csv(.o, "{out}", row.names = FALSE, na = "", fileEncoding = "UTF-8")', "})"],
        "python": ["", "# anora: the table saved back (appended to this run only)",
                   f'd.to_csv("{out}", index=False, float_format="%.17g", encoding="utf-8")'],
    }[lang]) + "\n"


def _child_env() -> dict:
    """This process's environment without the AI providers' keys (anora.ai.settings.ENV_KEYS), so a script, which
    an AI may be granted to run, cannot print a key the researcher keeps in an environment variable."""
    from anora.ai.settings import ENV_KEYS
    keys = {k.upper() for k in ENV_KEYS.values()}
    return {k: v for k, v in os.environ.items() if k.upper() not in keys}


def _run(args: list[str], cwd: Path, timeout: float, lang: str) -> str:
    """anora.codegen.runlocal._run with _child_env() as the environment: stdout and stderr together; RunError on a
    non-zero exit or the time limit (tree stopped). A copy, as src/anora/codegen is not changed for the workbench."""
    from anora.codegen.runlocal import RunError, _tail
    from anora.external import _kill_tree
    proc = subprocess.Popen(args, cwd=str(cwd), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, env=_child_env())
    try:
        out, _ = proc.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        _kill_tree(proc)
        raise RunError(f"{lang} did not finish within {timeout:g} s; stopped it") from None
    text = out.decode("utf-8", "replace")
    if proc.returncode != 0:
        raise RunError(f"{lang}: exit code {proc.returncode}", _tail(text))
    return text


def _execute(root: Path, lang: str, rel: str, script: str) -> str:
    """Run script (the file's text with its tail) in lang from the project folder; its output, or RunError."""
    from anora.codegen.runlocal import TIMEOUT, RunError
    from anora.external import find_rscript, find_stata, rscript_places, run_stata, stata_places
    copy = root / "build" / "code" / "run" / (PurePosixPath(rel).stem + EXT[lang])
    copy.parent.mkdir(parents=True, exist_ok=True)
    if lang == "stata":
        exe = find_stata()
        if exe is None:
            raise RunError("Stata not found: looked for " + ", ".join(stata_places()))
        copy.write_bytes(f'cd "{root.as_posix()}"\n{script}'.encode())
        try:
            log = run_stata(copy, TIMEOUT, exe, _child_env()).read_text(encoding="utf-8", errors="replace")
        except (TimeoutError, RuntimeError) as e:
            raise RunError(f"stata: {e}") from None
        m = re.search(r"(?m)^r\(\d+\);", log)
        if m:                           # Stata's batch mode exits 0 after an error; the log says r(<code>);
            raise RunError(f"stata: the do-file stopped with {m.group(0)}", _last(log[:m.end()], 40))
        return log
    exe = sys.executable if lang == "python" else find_rscript()
    if exe is None:
        raise RunError("Rscript not found: looked for " + ", ".join(rscript_places()))
    copy.write_bytes(script.encode())
    return _run([str(exe), str(copy)], root, TIMEOUT, "python" if lang == "python" else "R")


def _last(text: str, n: int = OUTPUT_LINES) -> str:
    """The last n lines of text."""
    return "\n".join(text.splitlines()[-n:])


def saved_table(project_dir, run_id: str):
    """The table a run saved back (build/code/runs/<id>.csv) as a DataFrame, ids as text."""
    import pandas as pd
    f = Path(project_dir) / RUNS / f"{run_id}.csv"
    if not f.is_file():
        raise WorkbenchError(f"run {run_id} saved no table")
    return pd.read_csv(f, dtype={"id": str}, keep_default_na=False, na_values=[""],
                       encoding="utf-8")


def _read_back(root: Path, run: dict, handed: dict) -> None:
    """Fill run's units, dropped, new and refused from the table the program saved (or its error)."""
    import numpy as np
    import pandas as pd

    from anora.ingest import recipe as rc
    from anora.workbench import variables as wv
    f = root / out_rel(run["path"])
    if not f.is_file():
        run["error"] = f"the program saved no table ({out_rel(run['path'])}); was `d` removed?"
        return
    df = pd.read_csv(f, dtype=str, keep_default_na=False, na_values=[""], encoding="utf-8")
    level = set(handed["ids"])
    run["units"] = len(level)
    if "id" not in df.columns:
        run["error"] = "the table read back has no id column, so no variable comes back"
        return
    ids = df["id"].astype(str)
    stray, twice = sorted(set(ids) - level), sorted(set(ids[ids.duplicated()]))
    if stray or twice:
        run["error"] = ("the table read back has " + "; ".join(
            ([f"{len(stray)} unit(s) not at the level ({', '.join(stray[:5])})"] if stray else [])
            + ([f"{len(twice)} unit(s) twice ({', '.join(twice[:5])})"] if twice else [])) + ", so no variable comes back")
        return
    run["dropped"] = len(level - set(ids))
    (root / RUNS).mkdir(parents=True, exist_ok=True)
    f.replace(root / RUNS / f"{run['id']}.csv")              # what keep() reads
    df = saved_table(root, run["id"])
    code = wv.code_variables(root)
    imported = set(handed["variables"]) - set(code)        # at any level: a variable key names one column
    datasets = set(rc.list_keys(proj.load(root))) - {wv.dataset_key(n) for n in code}
    cased = {wv.dataset_key(n): n for n in code}           # "Pop" and "pop" would share one recipe
    twins = Counter(wv.dataset_key(c) for c in df.columns)  # ... and so would two columns of this table
    handed_in = {"id", "name", *handed["groups"], *handed["columns"]}
    for c in df.columns:
        if c in handed_in or _GENERATED.match(c) or not pd.api.types.is_numeric_dtype(df[c]) \
                or pd.api.types.is_bool_dtype(df[c]):
            continue
        v = df[c].to_numpy(dtype="float64")
        v = v[np.isfinite(v)]
        why = (wv.name_problem(c) or ("an imported variable has this name" if c in imported else None)
               or (f"a dataset is named {wv.dataset_key(c)}" if wv.dataset_key(c) in datasets else None)
               or (f"the variable {cased[wv.dataset_key(c)]} differs from it only in case"
                   if cased.get(wv.dataset_key(c), c) != c else None)
               or ("another column of the table differs from it only in case"
                   if twins[wv.dataset_key(c)] > 1 and wv.dataset_key(c) not in cased else None)
               or (None if len(v) else "it has no value at any unit"))
        if why:
            run["refused"].append({"name": c, "why": why})
            continue
        r = code.get(c)
        run["new"].append({"name": c, "n": len(v), "missing": run["units"] - len(v),
                           "min": float(v.min()), "mean": float(v.mean()), "max": float(v.max()),
                           "exists": r is not None, "owner": r.options.get("path") if r else None,
                           "same": r is not None and wv.same_values(wv.run_values(root, run, c), wv.layer_values(root, c))})


def _later_note(root: Path, text: str, unit: str, handed: dict, ctx) -> str:
    """For a failed run: the code-made variables at the level its table left out that the file names, said."""
    from anora.workbench import variables as wv
    left = sorted(n for n in wv.code_variables(root) if n in ctx.tables[unit].columns and n not in handed["columns"]
                  and re.search(rf"\b{re.escape(n)}\b", text))
    return (f" Its table holds only the variables made before its own: {', '.join(left)} "
            f"{'is' if len(left) == 1 else 'are'} not in it.") if left else ""


def runnable(project_dir, rel: str) -> tuple[str, dict]:
    """(language, the file as files.read gives it) when rel can run, else WorkbenchError (NotFound when it is not
    there); the routes ask before queueing a run, so a bad path answers at once."""
    lang = need_language(project_dir)
    if not files.writable(rel) or not rel.endswith(EXT[lang]):
        raise WorkbenchError(f"{rel}: a {lang} file under code/ (ending in {EXT[lang]}) runs")
    return lang, files.read(project_dir, rel)


def blinded_in(project_dir, run: dict) -> list[str]:
    """The blinded variables the run's file names as whole words, or its new columns are (all of them when the
    file is gone or changed since the run): a run result showing any is withheld while the plan blinds them, failing closed as
    variables.blinded_with_code does."""
    from anora.analysis import prereg as pr
    blinded = set(pr.state(project_dir)["blinded"])
    if not blinded:
        return []
    f = Path(project_dir) / run["path"]
    if not f.is_file() or files.sha256(f.read_bytes()) != run.get("sha256"):     # gone, or not the text that ran
        return sorted(blinded)
    text = f.read_text(encoding="utf-8", errors="replace")
    return sorted(b for b in blinded if re.search(rf"\b{re.escape(b)}\b", text)
                  or b in {x["name"] for x in run["new"]})


def run_file(project_dir, rel: str, by: str | None = None, *, run_id: str | None = None) -> dict:
    """Run the code file rel (under code/, in the project's language) and return its Run result, saved as
    build/code/runs/<id>.json; `by` is recorded as the code-run event's `via`. WorkbenchError before it starts
    (no language, not a code file of the language, no such unit). One run at a time in this process, whoever
    asks (the page's queue, the AI, a rebuild): runs share build/code/ and made.json."""
    with _ONE:
        return _run_file(project_dir, rel, by, run_id)


def _run_file(project_dir, rel: str, by: str | None, run_id: str | None) -> dict:
    """run_file, holding _ONE."""
    from anora.analysis import jobs as jb
    from anora.analysis.log import append_event
    from anora.codegen.runlocal import RunError
    from anora.workbench import conjecture
    root = Path(project_dir)
    lang, f = runnable(root, rel)
    unit, run = f["unit"], {"id": run_id or uuid.uuid4().hex[:12], "path": rel, "unit": f["unit"], "language": lang,
                            "state": "running", "ok": False, "seconds": 0.0, "output": "", "error": None,
                            "units": None, "dropped": 0, "new": [], "refused": [], "sha256": f["sha256"]}
    ctx = handed = None
    if unit is not None:
        ctx, _ = jb.ContextCache(root).get()
        new = tb.with_block(f["text"], tb.block(root, rel, unit, lang, ctx))
        if new != f["text"]:            # the load lines are Anora's: brought up to date (a rename, another table)
            run["sha256"] = files.write(root, rel, new)["sha256"]
            f["text"] = new
        handed = {**tb.write(root, ctx, rel, unit), "variables": list(ctx.variables)}
        (root / out_rel(rel)).unlink(missing_ok=True)
    t0 = time.perf_counter()
    try:
        out = _execute(root.resolve(), lang, rel, f["text"] + "\n" + (tail(lang, rel) if unit else ""))
        run.update(ok=True, output=_last(out))
    except RunError as e:
        run.update(error=str(e).splitlines()[0], output=e.log_tail)
        if unit is not None:
            run["error"] += _later_note(root, f["text"], unit, handed, ctx)
    run["seconds"] = round(time.perf_counter() - t0, 1)
    if run["ok"] and unit is not None:
        from anora.workbench import variables as wv
        _read_back(root, run, handed)
        wv.set_made(root, rel, [x["name"] for x in run["new"]])
    run["state"] = "done" if run["ok"] else "failed"
    save(root, run)
    append_event(root, {"event": "code-run", "file": rel, "sha256": run["sha256"], "language": lang,
                        "finished": run["ok"], "test": conjecture.test_of(rel), "via": by, "run": run["id"]})
    return run


def save(project_dir, run: dict) -> None:
    """build/code/runs/<id>.json."""
    from anora.analysis.log import plain
    proj.write_text(Path(project_dir) / RUNS / f"{run['id']}.json", json.dumps(plain(run), ensure_ascii=False, indent=1) + "\n")


def load(project_dir, run_id: str) -> dict:
    """A saved Run result; NotFound for an id never run (or not a run id)."""
    from anora.workbench import NotFound
    f = Path(project_dir) / RUNS / f"{run_id}.json"
    if not re.fullmatch(r"[0-9a-f]{12}", run_id or "") or not f.is_file():
        raise NotFound(f"no run {run_id!r}")
    return json.loads(f.read_text(encoding="utf-8"))


def count(project_dir) -> int:
    """How many code-run events the analysis log holds (the appendix's disclosure sentence)."""
    from anora.analysis.log import events
    return len(events(project_dir, "code-run"))

