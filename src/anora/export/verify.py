"""Referee mode (docs/VISION.md, phase 7): check a replication package (anora.export.package) as a referee would,
without the project it came from.

    anora verify PACKAGE [--lang stata|r|python ...] [--anchor HASH] [--timeout S] [--out REPORT.md]

PACKAGE is the package's folder or its .zip. The checks, each PASS, FAIL, WARN or SKIP with what was found:

    files      every file against MANIFEST.sha256 (sha256sum's format: `sha256sum -c MANIFEST.sha256` checks the
               same without Anora); a changed, missing or unlisted file FAILs
    readme     README.md has the AEA template's sections; what it says is "not recorded" is listed (WARN)
    sources    each raw source file the README says is not included, named (WARN: the scripts carry their data
               inline, so a run does not need them; the README gives each one's URL and SHA-256)
    chain      results/log.jsonl's hash chain (anora.analysis.verify_log), and --anchor, a hash recorded elsewhere
    plan       results/plan.toml against the plan sealed (or last amended) in the log, when there is a plan
    run        each test's script in code/<lang>/ run as shipped, its printed N and estimates compared with the
               log's, each within a relative 1e-6 or absolute 1e-12 (anora.codegen.runlocal.agree); a language whose
               program is not found is SKIPped

Nothing is fetched and nothing is uploaded. Stata and R may use the network on their own, so each run in either is a
"may" line of the network ledger (anora.ledger), naming no test. Exit 0 when nothing FAILs.
"""
from __future__ import annotations

import hashlib
import json
import re
import shutil
import subprocess
import sys
import tempfile
import time
import tomllib
import zipfile
from contextlib import contextmanager
from pathlib import Path

from anora import ledger
from anora.analysis import prereg
from anora.analysis.log import read_log_file
from anora.analysis.verify_log import verify as verify_chain
from anora.codegen import runlocal as rl
from anora.external import find_rscript, find_stata, rscript_places, stata_places
from anora.external import run_stata as stata_batch

MANIFEST = "MANIFEST.sha256"
MAX_UNZIPPED = 4 * 2**30          # bytes a package .zip may unpack to
LANGS = ("stata", "r", "python")
EXT = {"stata": "do", "r": "R", "python": "py"}
NAME = {"stata": "Stata", "r": "R", "python": "Python"}
SECTIONS = ("Data availability and provenance statements", "Computational requirements", "Description of programs",
            "Instructions to replicators", "List of tables and results")
# A sha256sum line: digest, a space, then " " (text mode) or "*" (binary mode), then the path.
_LINE = re.compile(r"([0-9a-f]{64}) [ *](.+)")


class VerifyError(Exception):
    """The package cannot be opened (the message says why)."""


def _row(check: str, result: str, detail: str) -> dict:
    """One line of the report: the check's name, PASS/FAIL/WARN/SKIP, and what was found."""
    return {"check": check, "result": result, "detail": detail}


# ---- the manifest (written by build_package) -------------------------------------------------------

def sha256(path: Path) -> str:
    """The file's SHA-256 in hex, read 1 MiB at a time."""
    h = hashlib.sha256()
    with path.open("rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def write_manifest(folder) -> Path:
    """MANIFEST.sha256: every other file's SHA-256 and path, sorted, in sha256sum's format."""
    root = Path(folder)
    files = sorted(f.relative_to(root).as_posix() for f in root.rglob("*") if f.is_file() and f.name != MANIFEST)
    path = root / MANIFEST
    path.write_text("".join(f"{sha256(root / f)}  {f}\n" for f in files), encoding="utf-8", newline="\n")
    return path


def check_files(root: Path) -> dict:
    """The files check: every listed file present and unchanged, and no file the manifest does not list."""
    path = root / MANIFEST
    if not path.is_file():
        return _row("files", "WARN", f"no {MANIFEST}: a package written before it existed; no file is checked")
    listed, bad = {}, []
    for i, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        m = _LINE.fullmatch(line.rstrip("\r"))   # a manifest edited on Windows may have gained CRLF
        if m is None:
            bad.append(f"line {i} of {MANIFEST} is not `<sha256>  <path>`")
        else:
            listed[m.group(2)] = m.group(1)
    for rel, want in sorted(listed.items()):
        f = root / rel
        if ".." in Path(rel).parts or not f.is_file():   # a listed path never reaches outside the package
            bad.append(f"{rel}: missing")
        elif sha256(f) != want:
            bad.append(f"{rel}: changed (SHA-256 {sha256(f)[:12]}…, listed {want[:12]}…)")
    extra = sorted(f.relative_to(root).as_posix() for f in root.rglob("*")
                   if f.is_file() and f.name != MANIFEST and f.relative_to(root).as_posix() not in listed)
    bad += [f"{x}: not in {MANIFEST}" for x in extra]
    if bad:
        return _row("files", "FAIL", "; ".join(bad))
    return _row("files", "PASS", f"{len(listed)} files match {MANIFEST}")


# ---- README, sources, chain, plan -------------------------------------------------------------------

def _section(text: str, heading: str) -> list[str]:
    """The non-blank lines under the Markdown heading `heading` (any level), up to the next heading."""
    out, on = [], False
    for line in text.splitlines():
        if line.startswith("#"):
            on = line.lstrip("#").strip() == heading
        elif on and line.strip():
            out.append(line.strip())
    return out


def check_readme(root: Path) -> list[dict]:
    """The readme check (its sections) and, read from the README itself, the not-recorded and sources rows."""
    path = root / "README.md"
    if not path.is_file():
        return [_row("readme", "FAIL", "no README.md")]
    text = path.read_text(encoding="utf-8")
    heads = {ln.lstrip("#").strip() for ln in text.splitlines() if ln.startswith("#")}
    missing = [s for s in SECTIONS if s not in heads]
    rows = [_row("readme", "FAIL" if missing else "PASS",
                 f"missing sections: {', '.join(missing)}" if missing else "the AEA template's sections are there")]
    nr = [ln.lstrip("-* ").strip() for ln in _section(text, "Not recorded") if ln.startswith(("-", "*"))]
    if nr:
        rows.append(_row("readme", "WARN", "the README says these are not recorded: " + "; ".join(nr)))
    out = [ln.lstrip("- ").split(":")[0] for ln in _section(text, "Summary of availability")
           if ln.startswith("- ") and "not included" in ln.lower()]
    if out:
        rows.append(_row("sources", "WARN", f"not in the package, as the README says: {', '.join(out)}; it gives each "
                         "one's URL and SHA-256 to fetch and check it (the scripts carry their data and do not need them)"))
    return rows


def check_chain(root: Path, anchor: str | None) -> dict:
    """The chain check: results/log.jsonl's hash chain, and its last hash against `anchor` when given."""
    path = root / "results" / "log.jsonl"
    if not path.is_file():
        return _row("chain", "SKIP", "no results/log.jsonl (the package was written without results)")
    ok, lines = verify_chain(path, anchor)
    return _row("chain", "PASS" if ok else "FAIL", " ".join(lines))


def check_plan(root: Path) -> dict | None:
    """The plan check: results/plan.toml hashes to the last sealed or amended plan in the log; None
    when the package has no plan."""
    path = root / "results" / "plan.toml"
    if not path.is_file():
        return None
    try:
        plan = prereg._normal(tomllib.loads(path.read_text(encoding="utf-8")))
    except (tomllib.TOMLDecodeError, prereg.PlanError) as e:
        return _row("plan", "FAIL", f"results/plan.toml cannot be read: {e}")
    log = root / "results" / "log.jsonl"
    ev = [json.loads(s) for s in log.read_text(encoding="utf-8").splitlines() if s.strip()] if log.is_file() else []
    ev = [o for o in ev if o.get("type") == "event" and o.get("event") in prereg.SEALS]
    if not ev:
        return _row("plan", "WARN", "results/plan.toml is a draft: the log holds no seal")
    h = prereg.plan_sha256(plan)   # of the normalised plan, as sealing hashed it, so formatting does not count
    if h != ev[-1]["plan_sha256"]:
        return _row("plan", "FAIL", f"results/plan.toml (SHA-256 {h}) is not the plan the log last sealed or amended "
                    f"({ev[-1]['plan_sha256']})")
    return _row("plan", "PASS", f"results/plan.toml is the plan sealed {ev[0]['ts']} by {ev[0]['by']}"
                + (f", amended {len(ev) - 1} time(s)" if len(ev) > 1 else ""))


# ---- running the shipped scripts --------------------------------------------------------------------

def _program(lang: str):
    """(path, None) or (None, why not)."""
    if lang == "python":
        return sys.executable, None
    if lang == "stata":
        p = find_stata()
        return (p, None) if p else (None, "Stata not found: looked for " + ", ".join(stata_places()))
    p = find_rscript()
    return (p, None) if p else (None, "Rscript not found: looked for " + ", ".join(rscript_places()))


def run_script(script: Path, entry: dict, lang: str, exe, timeout: float) -> dict:
    """Run one shipped script (a copy, with runlocal's lines that print the estimates at full precision appended),
    and compare. {ok, worst, problems, seconds} or {error}."""
    with tempfile.TemporaryDirectory(prefix="anora-verify-", ignore_cleanup_errors=True) as tmp:
        code = script.read_text(encoding="utf-8")
        t0 = time.perf_counter()
        try:
            if lang == "python":
                f = rl._write(Path(tmp) / script.name, code)
                n, got = rl.parse_python(rl._run([str(exe), f.name], f.parent, timeout, "python"))
            elif lang == "stata":
                f = rl._write(Path(tmp) / script.name, code + "\n" + rl.stata_tail(entry))
                ledger.record("may", "Stata: a script run by anora verify")     # the network ledger, naming no test
                try:
                    log = stata_batch(f, timeout, exe)
                except (TimeoutError, RuntimeError) as e:
                    raise rl.RunError(f"stata: {e}") from None
                n, got = rl.parse_stata(log.read_text(encoding="utf-8", errors="replace"))
            else:
                try:
                    missing = rl.r_missing(str(exe), tuple(rl.r_packages(code)))
                except (RuntimeError, OSError, subprocess.SubprocessError) as e:
                    raise rl.RunError(f"R: {e}") from None
                if missing:
                    raise rl.RunError(rl.r_refusal(missing))
                f = rl._write(Path(tmp) / script.name, code + "\n" + rl.R_TAIL)
                ledger.record("may", "R: a script run by anora verify")
                n, got = rl.parse_r(rl._run([str(exe), f.name], f.parent, timeout, "R"))
        except rl.RunError as e:
            return {"error": str(e).splitlines()[0]}
        cmp = rl.compare(entry, {"n": n, "terms": got}, floor=rl.ABS)
        return {**cmp, "seconds": round(time.perf_counter() - t0, 1)}


def check_runs(root: Path, langs, timeout: float) -> list[dict]:
    """The run checks: one row per language and test that ran, or one SKIP for a language not installed."""
    log = root / "results" / "log.jsonl"
    if not log.is_file():
        return [_row("run", "SKIP", "no results/log.jsonl: nothing to compare the scripts with")]
    entries = [e for e in read_log_file(log) if not e.get("error")]
    rows = []
    for lang in langs:
        exe, why = _program(lang)
        if exe is None:
            rows.append(_row(f"run {lang}", "SKIP", why))
            continue
        for e in entries:
            script = root / "code" / lang / f"test_{e['id']}.{EXT[lang]}"
            what = f"run {lang} #{e['id']}"
            if not script.is_file():
                rows.append(_row(what, "SKIP", f"{script.relative_to(root).as_posix()} is not in the package"))
                continue
            r = run_script(script, e, lang, exe, timeout)
            if "error" in r:
                rows.append(_row(what, "FAIL", r["error"]))
            elif not r["ok"]:
                rows.append(_row(what, "FAIL", "; ".join(r["problems"])))
            else:
                floor = rl.floor_note(r["floor"])
                rows.append(_row(what, "PASS", f"N = {e['n']} and every estimate within a {rl.RULE} of the log "
                                 f"(worst relative {r['worst']:.2g}{'; ' + floor if floor else ''}), {r['seconds']} s")
                            | ({"floor": r["floor"]} if floor else {}))
    return rows


# ---- the whole check ----------------------------------------------------------------------------------

def _root(folder: Path) -> Path:
    """The package's own folder: the one holding README.md (a zip holds one folder)."""
    if (folder / "README.md").is_file() or (folder / MANIFEST).is_file():
        return folder
    subs = [d for d in folder.iterdir() if d.is_dir()]
    if len(subs) == 1 and ((subs[0] / "README.md").is_file() or (subs[0] / MANIFEST).is_file()):
        return subs[0]
    raise VerifyError(f"{folder} does not look like a replication package: no README.md or {MANIFEST}")


def _extract(zp: Path, into: Path) -> None:
    """Every member, refusing absolute paths, .. and links (a package never has them), and a zip that would unpack
    to more than MAX_UNZIPPED bytes (zipfile reads no more of a member than the size its header gives)."""
    with zipfile.ZipFile(zp) as z:
        total = sum(m.file_size for m in z.infolist())
        if total > MAX_UNZIPPED:
            raise VerifyError(f"{zp.name} would unpack to {total / 2**30:.1f} GiB, more than {MAX_UNZIPPED / 2**30:g} "
                              "GiB; not opened")
        for m in z.infolist():
            p = Path(m.filename)
            # external_attr's top 4 bits are the Unix file type; 0xA is a symbolic link.
            if p.is_absolute() or ".." in p.parts or m.filename.startswith(("/", "\\")) or (m.external_attr >> 28) == 0xA:
                raise VerifyError(f"{zp.name} holds {m.filename!r}: a path outside the package or a link; not opened")
        z.extractall(into)


@contextmanager
def opened(package):
    """The package's root folder: the folder itself, or a .zip extracted to a temporary folder removed afterwards."""
    src = Path(package)
    if not src.exists():
        raise VerifyError(f"{src} does not exist")
    if src.is_dir():
        yield _root(src)
        return
    if not zipfile.is_zipfile(src):
        raise VerifyError(f"{src} is neither a folder nor a .zip")
    tmp = Path(tempfile.mkdtemp(prefix="anora-verify-"))
    try:
        _extract(src, tmp)
        yield _root(tmp)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def checks(root: Path, langs=LANGS, anchor: str | None = None, timeout: float = rl.TIMEOUT) -> list[dict]:
    """Every check above on an opened package."""
    rows = [check_files(root), *check_readme(root), check_chain(root, anchor)]
    p = check_plan(root)
    return rows + ([p] if p else []) + check_runs(root, langs, timeout)


def verify(package, langs=LANGS, anchor: str | None = None, timeout: float = rl.TIMEOUT) -> dict:
    """{package, rows, ok}: every check above on the package folder or .zip."""
    with opened(package) as root:
        rows = checks(root, langs, anchor, timeout)
    return {"package": str(package), "rows": rows, "ok": not any(r["result"] == "FAIL" for r in rows)}


def to_md(res: dict) -> str:
    """The report `anora verify --out` writes: counts by result, then one table row per check."""
    n = {k: sum(1 for r in res["rows"] if r["result"] == k) for k in ("PASS", "FAIL", "WARN", "SKIP")}
    L = [f"# Verification of {Path(res['package']).name}", "",
         f"{n['PASS']} passed, {n['FAIL']} failed, {n['WARN']} warnings, {n['SKIP']} skipped. "
         + ("Nothing failed." if res["ok"] else "**Something failed: see below.**"), "",
         "| check | result | what was found |", "|---|---|---|"]
    # chr(92) is a backslash: a "|" in a detail is escaped so it does not split the Markdown table's cell.
    L += [f"| {r['check']} | {r['result']} | {r['detail'].replace('|', chr(92) + '|')} |" for r in res["rows"]]
    L += ["", ("Written by `anora verify`. It checks the package as it is; it fetches nothing and uploads nothing. An "
              "intact hash chain proves nothing until its last hash matches one recorded outside the package "
              "(`--anchor`)."), ""]
    return "\n".join(L)
