"""Variables made by code and kept: each a dataset like any other, with a recipe, a layer, a codebook entry and a node
in the build graph, so it shows on the map, in Browse and in every picker, the outcome's included.

    recipes/code-<name lower-cased>.toml    [source] kind = "code" (file: the owning file's name, sha256: its text
                                            at the run kept), [code] path, unit, level, number, language, and one
                                            [[columns]] entry, the codebook (label, method = the file)
    build/layers/code-<name>.parquet        unit_id and the column, the units with a value

Nothing is kept unasked: keep() takes the person's picks, each with a label. One file owns each variable: the file it
was kept from, until a main file makes the same name, and from then the main file. Another file making a name that
exists: the same values (to 1e-12) change nothing; other values are kept only with replace. A variable's number is
given when it is first kept, counting up (anora.workbench.table orders the tables by it). build/code/made.json holds
the names each file made on its last run, which its table then leaves out.

Blinding: a code-made variable is blinded while the text of the file that owns it names a blinded variable as a whole
word (blinded_with_code; anora.analysis.prereg.state adds them), failing closed when the file is gone.
"""
from __future__ import annotations

import json
import re
import threading
from pathlib import Path, PurePosixPath

from anora import project as proj
from anora.workbench import Conflict, WorkbenchError

MADE = Path("build") / "code" / "made.json"
SAME = 1e-12                    # relative difference under which two columns are the same variable
_NAME = re.compile(r"^[A-Za-z][A-Za-z0-9_]{0,29}$")
_MADE = threading.Lock()        # each change to made.json, and to a kept variable's recipe (keep, a rename), is one
                                # read-modify-write; taken last (after files._WRITING, by keep and a rename)


def dataset_key(name: str) -> str:
    """The dataset key of a code-made variable: "code-" and its name lower-cased (a valid recipe key)."""
    return "code-" + name.lower()


def name_problem(name: str) -> str | None:
    """Why name cannot be a variable (as a level key's rules: a Stata and R name the generated code does not use
    itself, g_<group> included), or None."""
    from anora.analysis.context import _key_problem
    if not _NAME.match(name):
        return "a name starts with a letter and holds at most 30 letters, digits and _"
    return "the generated code uses this name itself" if name == "value" or name.startswith("g_") \
        or _key_problem(name) else None


def code_variables(project_dir) -> dict:
    """{variable name: its Recipe} for every kept variable (recipes of kind "code")."""
    from anora.ingest import recipe as rc
    p = proj.load(project_dir)
    out = {}
    for k in rc.list_keys(p):
        if k.startswith("code-"):
            r = rc.read_recipe(p, k)
            if r.kind == "code":
                out[r.column_names[0]] = r
    return out


def owned_by(project_dir, rel: str) -> list[str]:
    """The kept variables the file rel owns, by name."""
    return sorted(n for n, r in code_variables(project_dir).items() if r.options.get("path") == rel)


def made(project_dir) -> dict[str, list[str]]:
    """build/code/made.json: {file: the names it made on its last run}."""
    f = Path(project_dir) / MADE
    return json.loads(f.read_text(encoding="utf-8")) if f.is_file() else {}


def set_made(project_dir, rel: str, names, add: bool = False) -> None:
    """Record the names the file rel made (or will make: add-to-main, add True: with those it has) on top of none or
    what it made before."""
    with _MADE:
        m = made(project_dir)
        m[rel] = sorted(set(names) | set(m.get(rel, []) if add else []))
        proj.write_text(Path(project_dir) / MADE, json.dumps(m, indent=1, sort_keys=True) + "\n")


def moved(project_dir, src: str, dst: str) -> None:
    """A file renamed: its kept variables and its made names follow it."""
    from anora.ingest import recipe as rc
    p = proj.load(project_dir)
    with _MADE:
        for r in code_variables(project_dir).values():
            if r.options.get("path") == src:
                r.options["path"], r.file = dst, PurePosixPath(dst).name
                rc.write_recipe(p, r)
        m = made(project_dir)
        if src in m:                    # src's made names are dst's now: a new file at src may make them again
            m[dst] = m.pop(src)
            proj.write_text(Path(project_dir) / MADE, json.dumps(m, indent=1, sort_keys=True) + "\n")


def blinded_with_code(project_dir, blinded) -> set:
    """blinded and every code-made variable whose owning file names one of them as a whole word, repeated until
    nothing is added (a variable made from a blinded one blinds the next). A missing file blinds its variables."""
    out = set(blinded)
    if not out:
        return out
    texts = {}
    for name, r in code_variables(project_dir).items():
        f = Path(project_dir) / r.options.get("path", "")
        texts[name] = f.read_text(encoding="utf-8", errors="replace") if f.is_file() else None
    grew = True
    while grew:
        pat = re.compile(r"\b(?:" + "|".join(re.escape(b) for b in sorted(out)) + r")\b")
        new = {n for n, t in texts.items() if n not in out and (t is None or pat.search(t))}
        out |= new
        grew = bool(new)
    return out


def _values(project_dir, run: dict, name: str):
    """The column name as the run saved it, by unit id (build/code/runs/<id>.csv), non-finite values missing."""
    import numpy as np
    import pandas as pd

    from anora.workbench.run import saved_table
    df = saved_table(project_dir, run["id"])
    s = pd.to_numeric(df[name], errors="coerce").astype("float64")
    return pd.Series(np.where(np.isfinite(s), s, np.nan), index=df["id"].astype(str))


def same_values(a, b) -> bool:
    """Two columns by unit id hold the same values to SAME (relative) and the same missing units."""
    import pandas as pd
    ids = a.index.union(b.index)
    x, y = a.reindex(ids), b.reindex(ids)
    if not (x.isna() == y.isna()).all():
        return False
    d = (x - y).abs() <= SAME * pd.concat([x.abs(), y.abs()], axis=1).max(axis=1).clip(lower=1.0)
    return bool(d[x.notna()].all())


def layer_values(project_dir, name: str):
    """A kept variable's values by unit id, from its layer (an empty Series when the layer is missing)."""
    import pandas as pd
    f = Path(project_dir) / "build" / "layers" / f"{dataset_key(name)}.parquet"
    if not f.is_file():
        return pd.Series(dtype="float64")
    df = pd.read_parquet(f)
    return pd.Series(df[name].to_numpy(dtype="float64"), index=df["unit_id"].astype(str))


def _level(project_dir, unit: str):
    """The frame level of a unit key, None for hexagons (they have none)."""
    from anora.analysis.jobs import ContextCache
    return ContextCache(project_dir).get()[0].level_of.get(unit)


def _store(project_dir, run: dict, name: str, label: str | None, owner: str, level) -> None:
    """Write the layer and recipe of name from the run at level (_level of its unit; the number and codebook fields
    of a recipe kept before are kept), and record the step in build/graph.json."""
    import pandas as pd

    from anora import graph
    from anora.ingest import recipe as rc
    p = proj.load(project_dir)
    key = dataset_key(name)
    code = code_variables(project_dir)
    old = code.get(name)
    s = _values(project_dir, run, name).dropna()
    number = old.options["number"] if old else 1 + max((r.options["number"] for r in code.values()), default=0)
    cb = {**(old.columns[0] if old else {}), "label": label or (old.columns[0]["label"] if old else name),
          "method": f"made by {owner}"}
    # The level puts the layer on its level's table only (anora.analysis.context.load_layers).
    opts = {"path": owner, "unit": run["unit"], "level": level, "number": number, "language": run["language"]}
    lp = rc.layer_path(p, key)
    lp.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame({"unit_id": pd.Series(list(s.index), dtype=object), name: s.to_numpy()}).to_parquet(lp, index=False)
    rc.write_recipe(p, rc.Recipe(key=key, file=PurePosixPath(owner).name, sha256=run["sha256"], format=run["language"],
                                 rows=len(s), level=None, key_column="", by="", kind="code",
                                 options={k: v for k, v in opts.items() if v is not None},
                                 columns=[rc.codebook_entry(name, cb)]))
    graph.note_built(p, f"dataset:{key}")


def is_main(rel: str) -> bool:
    """code/main_<unit>.<ext>: a level's main file."""
    return PurePosixPath(rel).parent.as_posix() == "code" and PurePosixPath(rel).name.startswith("main_")


def _mains_holding(project_dir, rel: str) -> list[str]:
    """The main files holding rel's code (Add to main's "---- from <rel>" block)."""
    head = re.compile(r"---- from " + re.escape(rel) + r"(?:, test [^\n]*)? ----")
    return [m for f in sorted(Path(project_dir).glob("code/main_*")) if f.is_file()
            and is_main(m := f.relative_to(project_dir).as_posix())
            and head.search(f.read_text(encoding="utf-8", errors="replace"))]


def keep(project_dir, run: dict, picks: list[dict]) -> list[str]:
    """Keep the picked new variables of a finished run, each {"name", "label", "replace"}: a label is required, a
    refused name is refused, and a name that exists with other values needs replace; Conflict when the run's file
    was renamed or deleted since. A name a file owns whose code a main file holds (Add to main) is made by that main
    file too. Returns the names kept."""
    from anora.workbench import files
    if run.get("state") != "done" or not run.get("ok"):
        raise WorkbenchError("only a run that finished can give variables")
    new = {x["name"]: x for x in run.get("new") or []}
    refused = {x["name"]: x["why"] for x in run.get("refused") or []}
    asked = []
    for pk in picks:
        name, label = pk.get("name"), str(pk.get("label") or "").strip()
        if name in refused:
            raise WorkbenchError(f"{name}: {refused[name]}")
        if name not in new:
            raise WorkbenchError(f"{name!r} is not a new variable of this run")
        if not label:
            raise WorkbenchError(f"{name}: give it a label to keep it")
        asked.append((name, label, pk.get("replace")))
    kept = []
    # Looked up once: each _store changes the layers, so a Context asked for after it is built again. Outside the
    # locks below (the context cache has its own).
    level = _level(project_dir, run["unit"]) if asked else None
    with files._WRITING, _MADE:        # a rename's order; no rename or delete lands between the checks and the write
        if not (Path(project_dir) / run["path"]).is_file():
            raise Conflict(f"{run['path']} was renamed or deleted since this run; run it again")
        # Whether the name exists, with which values and owner, is asked now, not as the run saw it: a keep or a
        # rename since (or at once, from another thread) would otherwise be written over.
        code, todo, mains = code_variables(project_dir), [], {}
        for name, label, replace in asked:
            r = code.get(name)
            owner = r.options.get("path") if r else None
            same = r is not None and same_values(_values(project_dir, run, name), layer_values(project_dir, name))
            if r is not None and not same and not replace:
                since = "" if new[name]["exists"] else " (kept since this run: run the file again to choose replace)"
                raise Conflict(f"{name} exists with other values (made by {owner}); keep it with replace to replace "
                               f"them{since}")
            todo.append((name, label, owner, same))
        for name, label, owner, same in todo:
            # A main file takes a name over for good; otherwise the file kept from owns it, unless only the same values
            # were made again.
            if owner is None or is_main(run["path"]) or (not same and not is_main(owner)):
                owner = run["path"]
            _store(project_dir, run, name, label, owner, level)
            kept.append(name)
            for main in [] if is_main(owner) else _mains_holding(project_dir, owner):
                mains.setdefault(main, set()).add(name)
        if mains:                       # their tables leave the name out (Stata's gen would fail)
            m = made(project_dir)
            for k, names in mains.items():
                m[k] = sorted(names | set(m.get(k, [])))
            proj.write_text(Path(project_dir) / MADE, json.dumps(m, indent=1, sort_keys=True) + "\n")
    return kept


def refresh(project_dir, run: dict) -> list[str]:
    """Rebuild: the kept variables run's file owns, from that run, without asking again. Returns them."""
    new = {x["name"] for x in run.get("new") or []}
    names = [n for n in owned_by(project_dir, run["path"]) if n in new]
    level = _level(project_dir, run["unit"]) if names else None
    with _MADE:
        for n in names:
            _store(project_dir, run, n, None, run["path"], level)
    return names


def rebuild_step(p: proj.Project, key: str, reran: dict, say) -> int:
    """`anora rebuild`'s step for dataset:code-<name>: run the owning file (once per rebuild; reran holds the runs),
    logged with "via": "rebuild", and refresh its kept variables. Returns the CLI's exit code; a step that fails
    (the program missing, an error, the name no longer made) leaves the layer as it was, so the step stays stale."""
    from anora import cli
    from anora.ingest import recipe as rc
    from anora.workbench.run import run_file
    r = rc.read_recipe(p, key)
    name, rel = r.column_names[0], r.options["path"]
    if rel not in reran:
        say(f"  running {rel}")
        try:
            reran[rel] = run_file(p.folder, rel, by="rebuild")
        except WorkbenchError as e:
            reran[rel] = {"ok": False, "error": str(e), "new": [], "refused": []}
        run = reran[rel]
        if run["ok"] and not run.get("error"):
            fresh = refresh(p.folder, run)
            other = sorted({x["name"] for x in run["new"]} - set(fresh))
            say(f"  refreshed {', '.join(fresh) or 'nothing'}" + (f"; new, not kept: {', '.join(other)}" if other else ""))
    run = reran[rel]
    if not run["ok"] or run.get("error"):
        say(f"  {name} is stale: {run.get('error') or 'the run failed'}")
        return cli.EXIT_FAIL
    if name not in {x["name"] for x in run["new"]}:
        say(f"  {name} is stale: {rel} no longer makes it")
        return cli.EXIT_FAIL
    return cli.EXIT_OK
