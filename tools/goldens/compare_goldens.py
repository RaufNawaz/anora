"""Compares a folder of re-recorded goldens with the recorded ones, file by file, and says how each differs
(docs/PLAN_1_0.md A14's check of make_goldens.cjs; docs/findings/synthetic_goldens_2026-12.md).

For every file the manifest lists (sha256sum's format, as tests/parity/pakistan/GOLDEN.sha256): whether the
re-recorded file has the manifest's SHA-256 (byte for byte); if not, whether its JSON text is the same (a .gz file
holds the same text in other bytes: the gzip header names the operating system and zlib builds deflate differently);
if not, the leaves that differ: how many, the largest relative difference among numbers, and every leaf that differs
by more than --last-bit (default relative 1e-11, well above a last-bit move) or is not a number. In this mode nothing
is judged: a difference is reported, never fixed. Standard library only, in both modes.

With --rule a14, the check Rauf ruled for A14 on 27 December 2026 ("compare the text": docs/PLAN_1_0.md A14,
PARITY.md's 27 December entry), on tests/parity/pakistan/GOLDEN.sha256 only: every file it lists is compared as
decompressed JSON within the existing tolerances, each leaf judged by the rule of the parity test that reads it, none
restated here (each is read from the test's own file, and nothing is judged when a tolerance in tests/parity differs
from tests/parity/TOLERANCES.json). specs/*.json.gz: test_run._judge, the rules test_run holds runSpec and hidden to,
on every leaf of the file. The 15 other files: a leaf a test compares with a tolerance is held to that tolerance
(primitives.json's distribution values to test_dist's ABS; its fits, least squares, inverse, percentile ranks and
Spearman outputs to the assert_close of test_models, test_linalg and test_corr, test_models' EXACT keys exactly;
curve.json's quickFit to test_curve's two tolerances; bh.json's bh to test_bh's; the hexagon centroids to
test_centroid_hex's); every other leaf must be the same, as the tests that read it with == require or as the data
the tests start from (meta.json, the rng and shuffle draws, curveSpecs, the polygon units' centroids, which
test_project_context compares exactly, contiguity, the tables, the polygons, every input). Left out, and only these:
specs/index.json's `seconds` column (the recording's timing) and the `frag.top` and `frag.lev` leaves (at
runSpec.frag and entry.frag) of the four files K1 spliced (PARITY.md's 26 December entry). Each file is: same (the
same JSON text), within tolerance (the largest relative difference among the numbers that moved, then, in specs/,
test_run's own record of the largest differences, as its test_report_max_diff prints them: relative in an estimate
where the relative rule governs, absolute in a distribution-derived value; elsewhere the tests whose tolerances
held them), left out by the rule (which leaves), or differs (the reason for each leaf, up to 20). The exit status is
1 on any file that differs or is missing.

Usage, from the repository root:
    python tools/goldens/compare_goldens.py tests/parity/pakistan/GOLDEN.sha256 OUT
    python tools/goldens/compare_goldens.py tests/parity/pakistan/GOLDEN.sha256 OUT --rule a14
"""
from __future__ import annotations

import argparse
import ast
import gzip
import hashlib
import importlib.util
import inspect
import json
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TESTS = ROOT / "tests"
PAKISTAN = TESTS / "parity" / "pakistan" / "GOLDEN.sha256"
# Rule a14's left-out leaves (PARITY.md, 26 and 27 December 2026): a path's prefix, None standing for any list index.
K1_SPLICED = ("ols_district_fe_province", "ols_tehsil_fe_province_cl_district", "ols_tehsil_fe_district",
              "poisson_district_fe_province")
A14_LEFT_OUT = {"specs/index.json": [(None, "seconds")],
                **{f"specs/{n}.json.gz": [(at, "frag", row) for at in ("runSpec", "entry") for row in ("top", "lev")]
                   for n in K1_SPLICED}}


def _text(p: Path) -> bytes:
    b = p.read_bytes()
    return gzip.decompress(b) if p.suffix == ".gz" else b.replace(b"\r\n", b"\n")


def leaves(a, b, path: str = "", out: list | None = None) -> list[tuple[str, object, object]]:
    """Every (path, recorded, re-recorded) leaf that differs."""
    out = [] if out is None else out
    if isinstance(a, dict) and isinstance(b, dict):
        for k in sorted(set(a) | set(b)):
            if k not in a or k not in b:
                out.append((f"{path}.{k}", a.get(k, "<absent>"), b.get(k, "<absent>")))
            else:
                leaves(a[k], b[k], f"{path}.{k}", out)
    elif isinstance(a, list) and isinstance(b, list) and len(a) == len(b):
        for i, (x, y) in enumerate(zip(a, b)):
            leaves(x, y, f"{path}[{i}]", out)
    elif a != b or type(a) is not type(b):
        out.append((path, a, b))
    return out


def rel(a, b) -> float | None:
    """The relative difference of two numbers, or None when either is not a number."""
    num = (int, float)
    if isinstance(a, bool) or isinstance(b, bool) or not isinstance(a, num) or not isinstance(b, num):
        return None
    m = max(abs(a), abs(b))
    return abs(a - b) / m if m else 0.0


def _short(v, n: int = 100) -> str:
    r = repr(v)
    return r if len(r) <= n else r[:n] + f"... ({len(r)} characters)"


def compare(manifest: Path, out: Path, last_bit: float = 1e-11) -> tuple[dict[str, int], list[str]]:
    """({status: count}, report lines) for the files the manifest lists, recorded beside it under golden/."""
    golden = manifest.parent / "golden"
    rows = (x.split("  ", 1) for x in manifest.read_text(encoding="utf-8").splitlines() if x.strip())
    counts: dict[str, int] = {}
    lines = []
    for want, name in rows:
        p = out / name
        if not p.is_file():
            status, detail = "missing", []
        elif hashlib.sha256(p.read_bytes()).hexdigest() == want:
            status, detail = "byte for byte", []
        elif _text(p) == _text(golden / name):
            status, detail = "same JSON text, other bytes", []
        else:
            diff = leaves(json.loads(_text(golden / name)), json.loads(_text(p)))
            rs = [r for _, a, b in diff if (r := rel(a, b)) is not None]
            big = [(k, a, b) for k, a, b in diff if (r := rel(a, b)) is None or r > last_bit]
            status = "last-bit differences only" if not big else "differs"
            detail = [(f"    {len(diff)} leaves differ; largest relative difference among numbers "
                      f"{max(rs) if rs else 0:.3g}; {len(big)} beyond relative {last_bit:g} or not numbers")]
            detail += [f"      {k}: {_short(a)} recorded, {_short(b)} now" for k, a, b in big[:20]]
            if len(big) > 20:
                detail.append(f"      ... and {len(big) - 20} more")
        counts[status] = counts.get(status, 0) + 1
        lines += [f"{name}: {status}", *detail]
    return counts, lines


def _module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def judging_rules():
    """test_run._judge, run from tests/parity/test_run.py itself, once the guard's tolerances match TOLERANCES.json.

    test_run.py is not imported whole: at import it loads the Pakistan goldens and Anora's engine, which a public tree
    or a machine without Anora lacks. Only its judging functions and the two names they read are run, from the file,
    with tests/goldens.py's close(); so no rule or tolerance is copied here, and a change there is a change here."""
    guard = _module("_cg_guard", TESTS / "unit" / "test_guard.py")
    if guard.tolerances() != json.loads(guard.TOLS.read_text(encoding="utf-8")):
        raise SystemExit("a tolerance in tests/parity differs from TOLERANCES.json (test_guard is red): nothing judged")
    path = TESTS / "parity" / "test_run.py"
    want = {"_rule", "_fmt", "_judge", "_DIST", "_SEEN"}
    keep = [n for n in ast.parse(path.read_text(encoding="utf-8")).body
            if isinstance(n, ast.FunctionDef) and n.name in want
            or isinstance(n, ast.Assign) and any(getattr(t, "id", None) in want for t in n.targets)]
    found = {getattr(n, "name", None) or n.targets[0].id for n in keep}
    if found != want:
        raise SystemExit(f"tests/parity/test_run.py no longer defines {sorted(want - found)}: nothing judged")
    ns = {"math": math, "goldens": _module("_cg_goldens", TESTS / "goldens.py")}
    exec(compile(ast.Module(keep, type_ignores=[]), str(path), "exec"), ns)    # noqa: S102 (the repository's own file)
    return ns["_judge"]


def _test_file(test: str):
    return ast.parse((TESTS / "parity" / test).read_text(encoding="utf-8"))


def _constant(test: str, name: str):
    """A module-level constant of tests/parity/<test>, as written there."""
    for n in _test_file(test).body:
        if isinstance(n, ast.Assign) and any(getattr(t, "id", None) == name for t in n.targets):
            return ast.literal_eval(n.value)
    raise SystemExit(f"tests/parity/{test} no longer defines {name}: nothing judged")


def _tolerance(goldens, test: str, func: str, key: str | None = None) -> tuple[str, float, float]:
    """(where, rel, abs_) of the one goldens.close or goldens.assert_close call in tests/parity/<test>'s <func>, inside
    the loop over a tuple holding `key` when one is given; the callee's defaults fill what the call leaves out."""
    fn = [n for n in ast.walk(_test_file(test)) if isinstance(n, ast.FunctionDef) and n.name == func]
    scope = [f for n in fn for f in ast.walk(n) if isinstance(f, ast.For) and isinstance(f.iter, ast.Tuple)
             and key in [getattr(e, "value", None) for e in f.iter.elts]] if key else fn
    calls = [c for n in scope for c in ast.walk(n) if isinstance(c, ast.Call) and isinstance(c.func, ast.Attribute)
             and c.func.attr in ("close", "assert_close") and getattr(c.func.value, "id", None) == "goldens"]
    if len(calls) != 1:
        raise SystemExit(f"tests/parity/{test}'s {func} no longer holds {key or 'its values'} with one goldens.close "
                         "or assert_close call: nothing judged")
    tol = {k: p.default for k, p in inspect.signature(getattr(goldens, calls[0].func.attr)).parameters.items()
           if k in ("rel", "abs_")}
    tol.update({k.arg: ast.literal_eval(k.value) for k in calls[0].keywords if k.arg in tol})
    return f"{test.removesuffix('.py')}.{func}", tol["rel"], tol["abs_"]


def file_rules(goldens):
    """rule(name, path) for a leaf of a file outside specs/: (where, rel, abs_) when a parity test compares it with a
    tolerance, read from that test; None when it must be the same (the module's docstring)."""
    dist = ("test_dist.ABS", 0.0, _constant("test_dist.py", "ABS"))
    out = {"pctRanks": _tolerance(goldens, "test_corr.py", "test_pct_ranks"),
           "spearman": _tolerance(goldens, "test_corr.py", "test_spearman"),
           "lsq": _tolerance(goldens, "test_linalg.py", "test_lsq_primitive"),
           "invSmall": _tolerance(goldens, "test_linalg.py", "test_inv_small_primitive"),
           **dict.fromkeys(("fitOLS", "fitOLS_clustered", "fitPoisson", "fitPoisson_offset"),
                           _tolerance(goldens, "test_models.py", "check"))}
    exact = _constant("test_models.py", "EXACT")
    quick = {k: _tolerance(goldens, "test_curve.py", "test_quick_fit", k) for k in ("b", "se", "std", "p", "lo", "hi")}
    bh = _tolerance(goldens, "test_run.py", "test_bh")
    hex_centroids = _tolerance(goldens, "test_geometry.py", "test_centroid_hex")

    def rule(name: str, path: list):
        top, last = (path[0] if path else None), (path[-1] if path else None)
        if name == "primitives.json":
            if (top in ("pval_t", "pval_normal", "chisq_sf", "f_sf") and last == "p" or top == "crit_t" and last == "q"
                    or path == ["crit_normal"]):
                return dist
            if top in out and path[1:2] == ["output"] and not (top.startswith("fit") and path[2:3] and path[2] in exact):
                return out[top]
        if name == "curve.json" and top == "quickFit" and len(path) == 3:
            return quick.get(last)
        if name == "bh.json" and top == "adjusted" and last == "bh":
            return bh
        if name == "geometry/hex.json.gz" and top == "centroids":
            return hex_centroids
        return None
    return rule


def _walk(want, got, path: list, parents: list):
    """(path, parents, recorded, re-recorded) for every leaf, or node of another shape, whose JSON differs."""
    if isinstance(want, dict) and isinstance(got, dict) and set(want) == set(got):
        for k in want:
            yield from _walk(want[k], got[k], path + [k], parents + [want])
    elif isinstance(want, list) and isinstance(got, list) and len(want) == len(got):
        for i, (w, g) in enumerate(zip(want, got)):
            yield from _walk(w, g, path + [i], parents + [want])
    elif want != got or type(want) is not type(got):
        yield path, parents, want, got


def _left_out(name: str, path: list) -> str | None:
    """The rule's pattern a leaf falls under in this file, written as a path, or None."""
    for pat in A14_LEFT_OUT.get(name, ()):
        if len(path) >= len(pat) and all(q == k if q is not None else isinstance(k, int) for q, k in zip(pat, path)):
            return "".join(f".{q}" if q is not None else "[*]" for q in pat)
    return None


def compare_a14(manifest: Path, out: Path) -> tuple[dict[str, int], list[str]]:
    """({status: count}, report lines) under rule a14 (the module's docstring)."""
    judge = judging_rules()
    seen = judge.__globals__["_SEEN"]                   # test_run's own record of the largest differences it judged
    fresh = dict(seen)
    goldens = judge.__globals__["goldens"]
    decode = goldens._decode                            # "NaN" and "Infinity" back to numbers, as the tests read them
    rule = file_rules(goldens)
    golden = manifest.parent / "golden"
    rows = (x.split("  ", 1) for x in manifest.read_text(encoding="utf-8").splitlines() if x.strip())
    counts: dict[str, int] = {}
    lines = []
    for want_hash, name in rows:
        p, detail = out / name, []
        spec = name.startswith("specs/") and name.endswith(".json.gz")
        if not p.is_file():
            status = "differs (missing)"
        elif hashlib.sha256(p.read_bytes()).hexdigest() == want_hash or _text(p) == _text(golden / name):
            status = "same"
        else:
            left: dict[str, int] = {}
            bad, moved, held = [], [], set()
            seen.update(fresh)
            for path, parents, w, g in _walk(json.loads(_text(golden / name)), json.loads(_text(p)), [], []):
                if (pat := _left_out(name, path)) is not None:
                    left[pat] = left.get(pat, 0) + 1
                    continue
                where = "".join(f"[{k}]" if isinstance(k, int) else f".{k}" for k in path)
                if spec:
                    try:
                        judge(decode(g), decode(w), path, parents)
                    except AssertionError as e:
                        bad.append(str(e))
                else:
                    r, gd, wd = rule(name, path), decode(g), decode(w)
                    if r is None or rel(gd, wd) is None:
                        bad.append(f"{where}: {g!r} != {w!r} (must be the same)")
                    elif not goldens.close(gd, wd, r[1], r[2]):
                        bad.append(f"{where}: {g!r} != {w!r} ({r[0]}: relative {r[1]:g}, absolute {r[2]:g})")
                    else:
                        held.add(r[0])
                moved.append((rel(w, g) or 0.0, where))
            if spec:
                rec = [f"an estimate's {seen['rel']:.3g} relative at {seen['rel_at']}"] * bool(seen["rel"]) + \
                      [f"a distribution-derived value's {seen['abs']:.3g} absolute at {seen['abs_at']}"] * bool(seen["abs"])
                rec_text = "test_run's record: " + (", ".join(rec) or
                                                    "none, every difference inside the estimate rule's absolute floor")
            else:
                rec_text = "held by " + ", ".join(sorted(held))
            big = f"largest relative difference {max(moved)[0]:.3g} at {max(moved)[1]}; {rec_text}" if moved else ""
            if bad:
                status = "differs"
                detail = [f"    {x}" for x in bad[:20]]
                detail += [f"    ... and {len(bad) - 20} more"] if len(bad) > 20 else []
            elif left:
                status = "left out by the rule: " + ", ".join(
                    f"{k} ({n} leaf)" if n == 1 else f"{k} ({n} leaves)" for k, n in sorted(left.items()))
                status += f"; the rest within tolerance ({big})" if moved else ""
            else:
                status = f"within tolerance ({big})"
        key = status.split(" (")[0].split(":")[0]
        counts[key] = counts.get(key, 0) + 1
        lines += [f"{name}: {status}", *detail]
    return counts, lines


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("manifest", type=Path, help="a GOLDEN.sha256, beside the golden/ folder it lists")
    ap.add_argument("out", type=Path, help="the folder make_goldens.cjs wrote (its OUT)")
    ap.add_argument("--last-bit", type=float, default=1e-11)
    ap.add_argument("--rule", choices=["a14"], help="a14: Rauf's ruling of 27 December 2026 (the docstring)")
    a = ap.parse_args(argv)
    if a.rule == "a14":
        if a.manifest.resolve() != PAKISTAN.resolve():
            raise SystemExit(f"rule a14 is the check of the Pakistan goldens ({PAKISTAN.relative_to(ROOT)}): its "
                             "left-out leaves name the files K1 spliced there")
        counts, lines = compare_a14(a.manifest, a.out)
        print("\n".join(lines))
        print("compare goldens, rule a14: " + ", ".join(f"{counts[s]} {s}" for s in
                                                       ("same", "within tolerance", "left out by the rule", "differs")
                                                       if s in counts))
        return 1 if "differs" in counts else 0
    counts, lines = compare(a.manifest, a.out, a.last_bit)
    print("\n".join(lines))
    print("compare goldens: " + ", ".join(f"{n} {s}" for s, n in sorted(counts.items(), key=lambda x: -x[1])))
    return 0 if set(counts) == {"byte for byte"} else 1


if __name__ == "__main__":
    sys.exit(main())
