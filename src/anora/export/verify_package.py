"""Check this replication package with any Python 3 and nothing installed. Anora wrote this file, the same in every
package (anora.export.verify_package, docs/VISION_1_0.md "Referee kit"); it needs only Python's standard library.

    python verify_package.py [PACKAGE] [--anchor HASH] [--source FILE ...] [--timeout SECONDS]

PACKAGE is the package's folder or its .zip; without it, the folder this file is in. Each check prints one line,
PASS, FAIL or SKIP, then the check's name and what was found:

    manifest   every file against MANIFEST.sha256: a changed, missing or unlisted file FAILs, with both SHA-256
    chain      results/log.jsonl's hash chain, checked by results/verify_log.py (run with this Python, and only when
               the manifest says it is unchanged); --anchor HASH checks the log against a hash recorded elsewhere
    python     each code/python/test_<id>.py run with this Python in a temporary folder, its printed N, estimates and
               standard errors compared with the log's: each agrees within a relative 1e-6 or, for a value near
               zero, an absolute 1e-12; SKIP when pandas, numpy or statsmodels is not installed here (pip install
               pandas numpy statsmodels)
    source     each FILE given with --source (a raw source file downloaded again) against the SHA-256 the README
               pins for a file of that name

Exit 0 when nothing FAILs, 1 when something does, 2 when PACKAGE cannot be opened. Nothing is written into the
package and nothing is fetched. `anora verify PACKAGE` (it needs Anora) also runs the Stata and R scripts.
"""
import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from importlib.util import find_spec

MANIFEST = "MANIFEST.sha256"
REL = 1e-6                        # as anora.codegen.runlocal compares a run with the log: relative 1e-6,
ABS = 1e-12                       # or else absolute 1e-12 (a value near zero has no relative digits to agree in)
RULE = "relative 1e-6 or absolute 1e-12"
TIMEOUT = 300.0                   # seconds per script
MAX_UNZIPPED = 4 * 2**30          # bytes a package .zip may unpack to
NEEDS = ("pandas", "numpy", "statsmodels")
_LINE = re.compile(r"([0-9a-f]{64}) [ *](.+)")          # sha256sum's line: digest, space, " " or "*", path
_PY_N = re.compile(r"^N = (\d+)$")                       # what the generated Python prints (anora.codegen.python)
_PY_TERM = re.compile(r"^(constant|[xc]\d+) (\S+) (\S+)$")
_NONFINITE = {"NaN": float("nan"), "Infinity": float("inf"), "-Infinity": float("-inf")}
MISMATCH = (
    "If a SHA-256 does not match: the file is not the one Anora wrote when the package was exported. It was changed "
    "afterwards, or damaged when it was copied or downloaded. Get the package again from where the authors "
    "published it and check that copy; if it fails too, write to the authors, naming the files above. Do not "
    "correct a file by hand: the manifest, the log's hash chain and the hash printed in the paper vouch only for "
    "the files as they were exported.")
SOURCE_MISMATCH = (
    "A source file whose SHA-256 differs from the one the README pins is a different file: the publisher has "
    "changed it since the authors downloaded it, or it is another file of the same name. The scripts carry their "
    "data and do not need it; to rebuild the data from it, ask the authors for the file they pinned.")


class PackageError(Exception):
    """The package cannot be opened."""


def sha256(path):
    """The file's SHA-256 in hex."""
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def _files(root):
    """Every file under root, as sorted forward-slash paths relative to it."""
    out = []
    for d, _, names in os.walk(root):
        for n in names:
            out.append(os.path.relpath(os.path.join(d, n), root).replace(os.sep, "/"))
    return sorted(out)


def _root(folder):
    """The package's own folder: the one holding MANIFEST.sha256 or README.md (a .zip holds one folder)."""
    def looks(d):
        return os.path.isfile(os.path.join(d, MANIFEST)) or os.path.isfile(os.path.join(d, "README.md"))
    if looks(folder):
        return folder
    subs = [os.path.join(folder, d) for d in os.listdir(folder) if os.path.isdir(os.path.join(folder, d))]
    if len(subs) == 1 and looks(subs[0]):
        return subs[0]
    raise PackageError(f"{folder} does not look like a replication package: no {MANIFEST} or README.md")


def _extract(zp, into):
    """Every member of the .zip, refusing a path outside it, a link, and more than MAX_UNZIPPED bytes."""
    with zipfile.ZipFile(zp) as z:
        if sum(m.file_size for m in z.infolist()) > MAX_UNZIPPED:
            raise PackageError(f"{os.path.basename(zp)} would unpack to more than 4 GiB; not opened")
        for m in z.infolist():
            name = m.filename.replace("\\", "/")
            if name.startswith("/") or ".." in name.split("/") or re.match(r"^[A-Za-z]:", name) or \
                    (m.external_attr >> 28) == 0xA:
                raise PackageError(f"{os.path.basename(zp)} holds {m.filename!r}: a path outside the package or a "
                                   "link; not opened")
        z.extractall(into)


# ---- the checks ------------------------------------------------------------------------------------------------

def check_manifest(root):
    """(result, detail, the paths that are not as listed)."""
    path = os.path.join(root, MANIFEST)
    if not os.path.isfile(path):
        return "FAIL", f"no {MANIFEST}: nothing can be checked", set()
    listed, bad, problems = {}, set(), []
    with open(path, encoding="utf-8") as f:
        for i, line in enumerate(f.read().splitlines(), start=1):
            m = _LINE.fullmatch(line.rstrip("\r"))       # a manifest that gained CRLF on Windows still reads
            if m is None:
                problems.append(f"line {i} of {MANIFEST} is not `<sha256>  <path>`")
            else:
                listed[m.group(2)] = m.group(1)
    for rel in sorted(listed):
        f = os.path.join(root, *rel.split("/"))
        if ".." in rel.split("/") or not os.path.isfile(f):
            problems.append(f"{rel}: missing")
            bad.add(rel)
            continue
        got = sha256(f)
        if got != listed[rel]:
            problems.append(f"{rel}: changed (SHA-256 now {got}, listed {listed[rel]})")
            bad.add(rel)
    for rel in _files(root):
        if rel != MANIFEST and rel not in listed:
            problems.append(f"{rel}: not in {MANIFEST}")
            bad.add(rel)
    if problems:
        return "FAIL", "; ".join(problems), bad
    return "PASS", f"{len(listed)} files match {MANIFEST}", bad


def _python(*args):
    """This Python with the flags it was started with (-I, -S), writing no bytecode."""
    flags = (["-I"] if sys.flags.isolated else []) + (["-S"] if sys.flags.no_site else [])
    return [sys.executable, *flags, "-B", *args]


def check_chain(root, anchor, bad, timeout):
    """(result, detail): results/log.jsonl through results/verify_log.py."""
    log = os.path.join(root, "results", "log.jsonl")
    checker = os.path.join(root, "results", "verify_log.py")
    if not os.path.isfile(log):
        return "SKIP", "no results/log.jsonl (the package was exported without results)"
    if not os.path.isfile(checker) or "results/verify_log.py" in bad:
        return "FAIL", "results/verify_log.py is missing or not as exported, so it was not run"
    args = _python(checker, log) + (["--anchor", anchor] if anchor else [])
    try:
        p = subprocess.run(args, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=timeout, cwd=root,
                           check=False)
    except subprocess.TimeoutExpired:
        return "FAIL", f"results/verify_log.py did not finish within {timeout:g} s"
    text = " ".join(p.stdout.decode("utf-8", "replace").split())
    return ("PASS" if p.returncode == 0 else "FAIL"), text


def _decode(v):
    """The log's names of non-finite numbers back to floats, at any depth."""
    if isinstance(v, str):
        return _NONFINITE.get(v, v)
    if isinstance(v, list):
        return [_decode(x) for x in v]
    if isinstance(v, dict):
        return {k: _decode(x) for k, x in v.items()}
    return v


def _entries(log):
    """The log's tests that ran, in log order (a v2 log's test lines; every line of a v1 log)."""
    with open(log, encoding="utf-8") as f:
        raw = [json.loads(s) for s in f if s.strip()]
    v2 = bool(raw) and raw[0].get("format") == "anora-log"
    out = []
    for o in raw[1:] if v2 else raw:
        if (not v2 or o.get("type") == "test") and not o.get("error") and o.get("terms"):
            out.append(_decode(o))
    return out


def want(entry):
    """The entry's N and {term name: (b, se)}, the terms named as the generated code prints them."""
    se = "seC" if entry["spec"]["se"] == "classical" else "seR"
    seen, out = {}, {}
    for t in entry["terms"]:
        if t["role"] == "const":
            name = "constant"
        else:
            seen[t["role"]] = seen.get(t["role"], 0) + 1
            name = f"{t['role']}{seen[t['role']]}"
        out[name] = (t["b"], t[se])
    return entry["n"], out


def rel(a, b):
    """|a - b| relative to the larger magnitude; 0 when both are 0."""
    m = max(abs(a), abs(b))
    return 0.0 if m == 0 else abs(a - b) / m


def agree(a, b):
    """"relative" when a is within a relative REL of b, else "absolute" when within ABS, else None (a NaN: None)."""
    if rel(a, b) <= REL:
        return "relative"
    return "absolute" if abs(a - b) <= ABS else None


def compare(entry, stdout):
    """(problems, floor): the problems of one run's printed N and terms against the entry (none: it reproduces the
    log), and the numbers ("constant b") that agreed by the absolute floor only."""
    n, got = None, {}
    for line in stdout.splitlines():
        m = _PY_N.match(line.strip())
        if m:
            n = int(m.group(1))
        m = _PY_TERM.match(line.strip())
        if m:
            try:
                got[m.group(1)] = (float(m.group(2)), float(m.group(3)))
            except ValueError:
                return [f"could not read a number from {line.strip()!r}"], []
    want_n, w = want(entry)
    problems = []
    if n != want_n:
        problems.append(f"N = {n}, the log has {want_n}")
    if set(got) != set(w):
        problems.append(f"printed terms {sorted(got)}, the log has {sorted(w)}")
    floor = []
    for name in sorted(w):
        if name not in got:
            continue
        for what, a, x in (("b", got[name][0], w[name][0]), ("se", got[name][1], w[name][1])):
            how = agree(a, x)
            if how == "absolute":
                floor.append(f"{name} {what}")
            elif how is None:
                problems.append(f"{name} {what} {a!r}, the log has {x!r} (relative difference {rel(a, x):.3g}, "
                                f"absolute difference {abs(a - x):.3g}; agreeing needs {RULE})")
    return problems, floor


def check_python(root, timeout):
    """(result, detail): every logged test's Python script run and compared with the log."""
    log = os.path.join(root, "results", "log.jsonl")
    code = os.path.join(root, "code", "python")
    if not os.path.isfile(log):
        return "SKIP", "no results/log.jsonl: nothing to compare the scripts with"
    if not os.path.isdir(code):
        return "SKIP", "no code/python/ (the package was exported without code)"
    missing = [m for m in NEEDS if find_spec(m) is None]
    if missing:
        return "SKIP", (f"{', '.join(missing)} not installed in this Python ({sys.executable}): the scripts were not "
                        "run (pip install pandas numpy statsmodels, then run this again)")
    try:
        entries = _entries(log)
    except (ValueError, AttributeError) as e:           # a damaged line (JSON or UTF-8): said here, not a crash
        return "FAIL", f"results/log.jsonl cannot be read ({e}): the scripts were not run"
    ran, failed, absent, floors = [], [], [], []
    for e in entries:
        name = f"test_{e['id']}.py"
        script = os.path.join(code, name)
        if not os.path.isfile(script):
            absent.append(str(e["id"]))
            continue
        tmp = tempfile.mkdtemp(prefix="verify-package-")
        try:
            shutil.copyfile(script, os.path.join(tmp, name))
            p = subprocess.run(_python(name), cwd=tmp, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                               stdin=subprocess.DEVNULL, timeout=timeout, check=False)
            out = p.stdout.decode("utf-8", "replace")
            if p.returncode != 0:
                tail = " ".join(out.strip().splitlines()[-1:])
                problems = [f"exit code {p.returncode}" + (f" ({tail})" if tail else "")]
            else:
                problems, floor = compare(e, out)
                if floor and not problems:
                    floors.append(f"test_{e['id']}: {', '.join(floor)} agree{'s' if len(floor) == 1 else ''} within "
                                  f"{ABS:g} absolute")
        except subprocess.TimeoutExpired:
            problems = [f"did not finish within {timeout:g} s"]
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
        ran.append(str(e["id"]))
        if problems:
            failed.append(f"test_{e['id']}: " + "; ".join(problems))
    note = (f"; {len(absent)} logged test(s) have no script in the package ({', '.join(absent)}; the README says "
            "why)") if absent else ""
    if not ran:
        return "SKIP", "no logged test has a script in code/python/" + note
    if failed:
        return "FAIL", f"{len(ran) - len(failed)} of {len(ran)} reproduce the log; " + "; ".join(failed) + note
    return "PASS", (f"{len(ran)} of {len(ran)} tests reproduce the log's N, estimates and standard errors to a "
                    f"{RULE} (Python {sys.version.split()[0]})" + "".join("; " + f for f in floors) + note)


def pinned(root):
    """[(heading, file name, SHA-256)] from the README's source tables (#### headings, | file | and | SHA-256 |)."""
    path = os.path.join(root, "README.md")
    if not os.path.isfile(path):
        return []
    out, head, name = [], None, None
    with open(path, encoding="utf-8") as f:
        for line in f.read().splitlines():
            if line.startswith("#### "):
                head, name = line[5:].strip(), None
            cells = [c.strip() for c in line.strip().strip("|").split("|")]
            if head and len(cells) == 2 and cells[0] == "file":
                name = cells[1]
            elif head and name and len(cells) == 2 and cells[0] == "SHA-256":
                out.append((head, name, cells[1].lower()))
    return out


def check_source(root, path):
    """(result, detail) for one raw source file given with --source."""
    base = os.path.basename(path)
    if not os.path.isfile(path):
        return "FAIL", f"{path}: no such file"
    pins = [p for p in pinned(root) if p[1] == base]
    if not pins:
        names = sorted({p[1] for p in pinned(root)})
        return "FAIL", f"{base}: the README pins no file of this name (it pins {', '.join(names) or 'none'})"
    got = sha256(path)
    for head, _, sha in pins:
        if sha == got:
            return "PASS", f"{base}: SHA-256 {got}, the file the README pins ({head})"
    known = [p for p in pins if re.fullmatch(r"[0-9a-f]{64}", p[2])]
    if not known:
        return "SKIP", f"{base}: the README does not record its SHA-256 ({pins[0][0]}); found {got}"
    return "FAIL", (f"{base}: SHA-256 {got}, but the README pins {known[0][2]} ({known[0][0]}): a different file; "
                    "ask the authors for the file they pinned")


# ---- the whole check -------------------------------------------------------------------------------------------

def main(argv=None):
    ap = argparse.ArgumentParser(description="Check this replication package (Python's standard library only).")
    ap.add_argument("package", nargs="?", default=os.path.dirname(os.path.abspath(__file__)),
                    help="the package's folder or .zip (default: the folder this file is in)")
    ap.add_argument("--anchor", help="a hash of the log recorded elsewhere (the paper, a commit, a registry)")
    ap.add_argument("--source", action="append", default=[], metavar="FILE",
                    help="a raw source file to check against the SHA-256 the README pins (repeatable)")
    ap.add_argument("--timeout", type=float, default=TIMEOUT, help="seconds each script may run")
    args = ap.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")
    tmp = None
    try:
        src = os.path.abspath(args.package)
        if os.path.isdir(src):
            root = _root(src)
        elif os.path.isfile(src) and zipfile.is_zipfile(src):
            tmp = tempfile.mkdtemp(prefix="verify-package-")
            _extract(src, tmp)
            root = _root(tmp)
        else:
            raise PackageError(f"{args.package} is neither a package folder nor a .zip")
        print(f"verify_package.py: {os.path.basename(src)} (Python {sys.version.split()[0]})")
        rows = []
        result, detail, bad = check_manifest(root)
        rows.append((result, "manifest", detail))
        result, detail = check_chain(root, args.anchor, bad, args.timeout)
        rows.append((result, "chain", detail))
        result, detail = check_python(root, args.timeout)
        rows.append((result, "python", detail))
        for path in args.source:
            result, detail = check_source(root, path)
            rows.append((result, "source", detail))
    except (PackageError, OSError, zipfile.BadZipFile, ValueError) as e:
        print(f"verify_package.py: {e}")
        return 2
    finally:
        if tmp:
            shutil.rmtree(tmp, ignore_errors=True)
    for result, check, detail in rows:
        print(f"{result}  {check}  {detail}")
    failed = [r for r in rows if r[0] == "FAIL"]
    print()
    print("Nothing failed." if not failed else f"Something failed: {', '.join(sorted({r[1] for r in failed}))}.")
    if any(r[1] == "manifest" for r in failed):
        print(MISMATCH)
    if any(r[1] == "source" for r in failed):
        print(SOURCE_MISMATCH)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
