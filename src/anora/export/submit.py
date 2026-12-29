"""Ready to submit (PLAN_1_0 0.4; docs/VISION_1_0.md Move 6): build the replication package, check a copy of it in a
clean folder as a referee or data editor would, and write the referee's view.

    ready(project_dir, exports_dir, name) -> {name, zip, ok, checks, care, report, report_path}

1. The package and its zip are written as `POST /api/export` writes them (anora.export.package), to
   <exports_dir>/<name>/ and <name>.zip.
2. The zip is unpacked into a new temporary folder and its own verify_package.py is run there with this Python
   (`python -I`, PYTHONPATH and the other PYTHON variables unset): the manifest, the chain, the Python scripts.
3. `anora verify` (anora.export.verify) checks the zip, unpacked into a temporary folder of its own, in every
   language installed: Stata and R when they are found, Python always; one not found is "not run here".
4. The referee's view, <exports_dir>/<name>.referee.md: the checks, then what a referee reads with care, each line
   by a fixed rule, never by an AI: tests the sealed plan does not name (exploratory) or that deviate from it, hidden
   tests, each test's Next checks (anora.analysis.nextchecks, the plate's table), what the package leaves out and
   why, what the README calls "not recorded", and the log's last hash to record elsewhere. It holds no time, path or
   run time, so the same project gives the same report.

Nothing is fetched and nothing leaves the machine (Stata and R are "may" lines of the network ledger, as anora verify
writes them). A boundary file whose licence forbids redistribution (GADM) is never in the package: package.py
leaves it out, and the report lists it with the reason.
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from anora import project as proj
from anora.analysis import jobs as jb
from anora.analysis import nextchecks, prereg
from anora.codegen import runlocal as rl
from anora.export import verify as vf
from anora.export.package import NR, build_package, manifest, plan
from anora.paper.prereg_report import differs_text

REPORT = ".referee.md"           # beside the zip: <name>.referee.md
_ROW = re.compile(r"^(PASS|FAIL|WARN|SKIP)  (\S+)  (.*)$")
LANG = {"python": "Python", "r": "R", "stata": "Stata"}


def run_verify_package(zp: Path, timeout: float = rl.TIMEOUT) -> dict:
    """verify_package.py of the zip, run in a clean temporary folder: {code, rows: [{check, result, detail}]}."""
    tmp = Path(tempfile.mkdtemp(prefix="anora-submit-"))
    try:
        vf._extract(zp, tmp)
        root = vf._root(tmp)
        env = {k: v for k, v in os.environ.items() if not k.startswith("PYTHON")}
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        p = subprocess.run([sys.executable, "-I", str(root / "verify_package.py"), str(root)], cwd=tmp, env=env,
                           capture_output=True, encoding="utf-8", errors="replace",
                           timeout=timeout * 50, check=False)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    rows = [{"check": m.group(2), "result": m.group(1), "detail": m.group(3)}
            for m in map(_ROW.match, p.stdout.splitlines()) if m]
    if not rows:
        rows = [{"check": "verify_package.py", "result": "FAIL",
                 "detail": (p.stdout.strip() or p.stderr.strip() or f"exit code {p.returncode}").splitlines()[-1]}]
    return {"code": p.returncode, "rows": rows}


def _verify_rows(rows: list[dict]) -> list[dict]:
    """anora verify's rows, the runs summed up by language and without run times or the paths a program was looked
    for in (so the report reads the same on a second run); the readme and sources warnings are read below instead."""
    out, runs = [], {}
    for r in rows:
        if r["check"].startswith("run "):
            lang = r["check"].split()[1]
            runs.setdefault(lang, []).append(r)
        elif r["check"] not in ("sources",) and not (r["check"] == "readme" and r["result"] == "WARN"):
            out.append(r)
    for lang in sorted(runs, key=list(vf.LANGS).index):
        rs = runs[lang]
        if len(rs) == 1 and rs[0]["result"] == "SKIP" and rs[0]["check"] == f"run {lang}":
            out.append({"check": f"run {lang}", "result": "SKIP",
                        "detail": f"{LANG[lang]} was not run here: it was not found on this computer"})
            continue
        fails = [r for r in rs if r["result"] == "FAIL"]
        done = [r for r in rs if r["result"] in ("PASS", "FAIL")]
        detail = f"{len(done) - len(fails)} of {len(done)} tests reproduce the log's N and estimates to a {rl.RULE}"
        detail += "".join(f"; #{r['check'].split('#', 1)[1]}: {rl.floor_note(r['floor'])}"
                          for r in rs if r.get("floor"))
        if fails:
            detail += "; " + "; ".join(f"#{r['check'].split('#', 1)[1]}: {r['detail']}" for r in fails)
        skipped = [r for r in rs if r["result"] == "SKIP"]
        if skipped:
            detail += f"; {len(skipped)} without a script in the package"
        out.append({"check": f"run {lang}", "result": "FAIL" if fails else "PASS" if done else "SKIP",
                    "detail": detail})
    return out


def _care(pl, man: dict, readme: str) -> list[str]:
    """What a referee reads with care, one line each, by fixed rules (see the module's docstring)."""
    p, log = pl.p, pl.log
    out = []
    st = prereg.state(p.folder)
    views = prereg.annotate(p.folder, [dict(e) for e in log])
    if not st["sealed"]:
        out.append("No plan was sealed: every test in the log is exploratory.")
    else:
        for v in views:
            if v["plan_status"] == "exploratory":
                out.append(f"Test #{v['id']} is exploratory: the sealed plan does not name it.")
            elif v["plan_status"] == "deviation":
                differs = differs_text(v["plan"]["differs"]) or NR
                out.append(f"Test #{v['id']} deviates from planned test {v['plan']['plan_id']} ({differs}).")
            elif v["plan_status"] == "pre-seal":
                out.append(f"Test #{v['id']} was run before the plan was sealed.")
    hidden = [str(e["id"]) for e in log if e.get("cleared")]
    if hidden:
        out.append(f"Hidden from the paper, counted in Benjamini-Hochberg and listed in results/: test(s) "
                   f"#{', #'.join(hidden)}.")
    if st["blinded"]:
        out.append("Outcome blinding is on until the plan is sealed, so no test's Next checks are read.")
    elif pl.ctx is not None:
        fired: dict[tuple, list[str]] = {}          # (rule's words, why, check) -> the tests it fired on, in log order
        for e in log:
            if e.get("error"):
                continue
            stale = jb.current_data_id(p.folder, pl.ctx, e["spec"]) != e.get("dataId")
            for r in nextchecks.plate(p.folder, pl.ctx, e, stale=stale, blinded=set())["next"]:
                fired.setdefault((r["when"], r["why"], r["label"]), []).append(str(e["id"]))
        for (when, why, label), ids in fired.items():
            out.append(f"{'Test' if len(ids) == 1 else 'Tests'} #{', #'.join(ids)}: {when} ({why}); the next check "
                       f"is {label}.")
    for x in man["excluded"]:
        out.append(f"Not in the package: {x['what']}: {x['why'].rstrip('.')}.")
    nr = [x.lstrip("-* ").strip() for x in vf._section(readme, "Not recorded") if x.startswith(("-", "*"))]
    if nr:
        out.append(f"The README names {len(nr)} field(s) as not recorded: {'; '.join(nr)}.")
    return out


def _md(text: str) -> str:
    """A Markdown table cell."""
    return text.replace("|", "\\|").replace("\n", " ")


def report(pl, checks: list[dict], care: list[str]) -> str:
    """The referee's view as Markdown (deterministic: no time, path or run time)."""
    p = pl.p
    last = _last_hash(p.folder)
    fails = [c for c in checks if c["result"] == "FAIL"]
    L = [f"# Referee's view: {p.country_name or p.country} ({p.country})", "",
         ("Ready to submit built the replication package and checked a copy of it in a clean folder, as a referee or "
          "a data editor would: its own `python verify_package.py`, then `anora verify` in every language installed. "
          "Each line below is written by a fixed rule from those checks, the analysis log and the package's README; "
          "no AI writes it."), "",
         "## The checks", "",
         ("Nothing failed." if not fails else f"**{len(fails)} check(s) failed: see below.**"), "",
         "| by | check | result | what was found |", "|---|---|---|---|"]
    L += [f"| {c['by']} | {c['check']} | {c['result']} | {_md(c['detail'])} |" for c in checks]
    L += ["", "## What a referee reads with care", ""]
    L += [f"- {_md(x)}" for x in care] or ["- Nothing by these rules."]
    L += ["", "## The log's last hash", "",
          (f"The analysis log ends with hash `{last}`. An intact chain proves nothing until that hash is recorded "
           "outside this computer (the paper's methods paragraph, a commit, a registry); `python verify_package.py "
           "--anchor HASH` then checks the package against it.") if last else "The analysis log is empty.", ""]
    return "\n".join(L)


def _last_hash(folder: Path) -> str | None:
    """The last line's hash of the project's log, or None."""
    log = folder / "analyses" / "log.jsonl"
    if not log.is_file():
        return None
    lines = [s for s in log.read_text(encoding="utf-8").splitlines() if s.strip()]
    m = re.search(r'"hash":"([0-9a-f]{64})"\}\s*$', lines[-1]) if lines else None
    return m.group(1) if m else None


def ready(project_dir, exports_dir, name: str, langs=vf.LANGS, timeout: float = rl.TIMEOUT) -> dict:
    """Build, verify and report (see the module's docstring). ExportError when the package cannot be built; a
    package half written is removed."""
    pl = plan(project_dir)
    out = Path(exports_dir) / name
    zp = out.with_name(name + ".zip")
    try:
        build_package(pl.p.folder, out, make_zip=True, _plan=pl)
    except BaseException:
        if out.exists() and not (out / vf.MANIFEST).is_file():
            shutil.rmtree(out, ignore_errors=True)
            zp.unlink(missing_ok=True)
        raise
    vp = run_verify_package(zp, timeout)
    av = vf.verify(zp, langs, None, timeout)
    checks = [{"by": "verify_package.py", **r} for r in vp["rows"]]
    checks += [{"by": "anora verify", **r} for r in _verify_rows(av["rows"])]
    care = _care(pl, manifest(pl.p.folder, _plan=pl), (out / "README.md").read_text(encoding="utf-8"))
    text = report(pl, checks, care)
    path = out.with_name(name + REPORT)
    proj.write_text(path, text)
    return {"name": name, "zip": str(zp), "ok": not any(c["result"] == "FAIL" for c in checks), "checks": checks,
            "care": care, "report": text, "report_path": str(path)}
