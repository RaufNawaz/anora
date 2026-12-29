"""A pytest plugin: the largest difference among the parity comparisons that passed, per test file and per test
(docs/PLAN_1_0.md P6, the receipt's largest-difference column; tools/release/parity_receipt.py loads it).

    PYTHONPATH=tools/release pytest -p largest_diff --largest-diff=diffs.json tests/parity

It edits no test, golden or tolerance and changes no result: it replaces two functions, in their modules, by wrappers
that call them with the same arguments and return what they return (raising what they raise), and notes each number
they judged on the way:

  - goldens.close (tests/goldens.py), from pytest_configure on (tests/conftest.py, loaded first, puts tests/ on the
    path). goldens.assert_close calls close from its module's globals and test_run._judge calls goldens.close, so both
    are seen through it, as are test_synthetic and test_project_context (which use test_run's _judge) and the tests
    that assert goldens.close(...) themselves. In a public tree test_run's rules come from
    tools/goldens/compare_goldens.py with a goldens module of their own; that module's close is wrapped too.
  - anora.codegen.runlocal.compare, which test_codegen_run calls on each generated script's terms: each b and se it
    judged, by runlocal.agree with runlocal.REL and the absolute floor it was given (the parity test gives none).

A comparison passed when close returned True (or agree did not return None). For each that passed: the absolute
difference |a - b|; the relative difference |a - b| / max(|a|, |b|), only where the relative bound decided (|a - b|
above the comparison's absolute floor; below it a relative difference means nothing, as test_run's own record says);
and the share of its tolerance used, |a - b| / max(abs_, rel * max(|a|, |b|)). A pair of None, of NaN or of equal
infinities passes with no difference and is counted as not numeric. A comparison that failed is counted, never
measured. Comparisons made otherwise (==, pytest.approx, math.isclose, abs(a - b) <= tol) are not seen: each file's
`unwatched` lists the tolerance forms found in its source, and a file with no comparison seen is "not covered".
test_run's own record of the largest differences its _judge saw (_SEEN) is copied into the report as a cross-check.
"""
from __future__ import annotations

import ast
import functools
import inspect
import json
import math
import sys
from pathlib import Path

import pytest

OUTSIDE = "(outside a test)"
_now: dict[str, str | None] = {"test": None}
_by_test: dict[str, dict] = {}
_items: dict[str, int] = {}        # file -> tests collected
_ran: dict[str, int] = {}          # file -> tests whose body ran (not skipped)
_paths: dict[str, Path] = {}


def _stats() -> dict:
    # failed_expected: those of the failed ones made inside a test that ended as an expected failure (xfail)
    return {"passed": 0, "failed": 0, "failed_expected": 0, "not_numeric": 0, "abs": None, "rel": None, "share": None}


def _keep(s: dict, key: str, value: float, a: float, b: float, rel: float, abs_: float) -> None:
    if s[key] is None or value > s[key]["value"]:
        s[key] = {"value": value, "test": _now["test"] or OUTSIDE, "a": a, "b": b, "rel_tol": rel, "abs_tol": abs_}


def observe(a, b, rel, abs_, ok: bool) -> None:
    """Note one judged number (a against b, by rel and abs_) for the test running now."""
    s = _by_test.setdefault(_now["test"] or OUTSIDE, _stats())
    if not ok:
        s["failed"] += 1
        return
    s["passed"] += 1
    if a is None or b is None:
        s["not_numeric"] += 1
        return
    a, b, rel, abs_ = float(a), float(b), float(rel or 0.0), float(abs_ or 0.0)
    if not (math.isfinite(a) and math.isfinite(b)):
        s["not_numeric"] += 1
        return
    d, m = abs(a - b), max(abs(a), abs(b))
    allowed = max(abs_, rel * m)
    _keep(s, "abs", d, a, b, rel, abs_)
    if d > abs_ and m > 0:
        _keep(s, "rel", d / m, a, b, rel, abs_)
    _keep(s, "share", d / allowed if allowed > 0 else 0.0, a, b, rel, abs_)


def _wrap_close(mod) -> None:
    orig = getattr(mod, "close", None)
    if orig is None or getattr(orig, "_largest_diff", False):
        return
    sig = inspect.signature(orig)
    params = list(sig.parameters)
    defaults = {k: p.default for k, p in sig.parameters.items() if p.default is not inspect.Parameter.empty}

    @functools.wraps(orig)
    def close(*args, **kw):
        ok = orig(*args, **kw)
        try:
            v = {**defaults, **dict(zip(params, args)), **kw}
            observe(v[params[0]], v[params[1]], v.get("rel", 0.0), v.get("abs_", 0.0), bool(ok))
        except Exception:        # noqa: BLE001, S110 (noting never changes a result)
            pass
        return ok
    close._largest_diff = True
    mod.close = close


def _wrap_compare(mod) -> None:
    orig = getattr(mod, "compare", None)
    if orig is None or getattr(orig, "_largest_diff", False):
        return
    sig = inspect.signature(orig)

    @functools.wraps(orig)
    def compare(*args, **kw):
        res = orig(*args, **kw)
        try:
            b = sig.bind(*args, **kw)
            b.apply_defaults()
            entry, got, floor = b.arguments["entry"], b.arguments["got"], b.arguments.get("floor", 0.0)
            for nm, want in mod.want(entry)[1].items():
                if nm in got["terms"]:
                    for a, x in zip(got["terms"][nm], want):
                        observe(a, x, mod.REL, floor, mod.agree(a, x, floor=floor) is not None)
        except Exception:        # noqa: BLE001, S110 (as above)
            pass
        return res
    compare._largest_diff = True
    mod.compare = compare


def wrap_all() -> None:
    """Wrap whatever of goldens, test_run's judging copy of it and runlocal is imported now (idempotent)."""
    if "goldens" in sys.modules:
        _wrap_close(sys.modules["goldens"])
    judge = getattr(sys.modules.get("test_run"), "_judge", None)
    if judge is not None and hasattr(judge, "__globals__") and judge.__globals__.get("goldens") is not None:
        _wrap_close(judge.__globals__["goldens"])
    if "anora.codegen.runlocal" in sys.modules:
        _wrap_compare(sys.modules["anora.codegen.runlocal"])


def unwatched(path: Path) -> list[dict]:
    """The comparisons with a tolerance in a test file that the wrappers do not see, with their lines: numpy's
    assert_allclose and its kin anywhere; pytest.approx, isclose, allclose and abs(a - b) <= tol inside an assert (so
    test_run's own bookkeeping, `abs(g - w) <= 1e-12` outside one, is not taken for a comparison)."""
    try:
        tree = ast.parse(path.read_text(encoding="utf-8"))
    except (OSError, SyntaxError, UnicodeDecodeError):
        return []
    asserted = {id(n) for a in ast.walk(tree) if isinstance(a, ast.Assert) for n in ast.walk(a.test)}
    out = []
    for n in ast.walk(tree):
        if isinstance(n, ast.Call):
            name = getattr(n.func, "attr", None) or getattr(n.func, "id", None)
            if name in ("assert_allclose", "assert_almost_equal", "assert_array_almost_equal") or (
                    name in ("approx", "isclose", "allclose") and id(n) in asserted):
                out.append({"form": name, "line": n.lineno})
        elif (id(n) in asserted and isinstance(n, ast.Compare) and isinstance(n.left, ast.Call)
              and getattr(n.left.func, "id", None) == "abs" and n.left.args and isinstance(n.left.args[0], ast.BinOp)
              and isinstance(n.left.args[0].op, ast.Sub) and all(isinstance(o, (ast.Lt, ast.LtE)) for o in n.ops)):
            out.append({"form": "abs(a - b) <= tol", "line": n.lineno})
    return sorted(out, key=lambda x: x["line"])


def merge(parts) -> dict:
    """The stats of several tests (or files) together."""
    s = _stats()
    for p in parts:
        for k in ("passed", "failed", "failed_expected", "not_numeric"):
            s[k] += p.get(k, 0)
        for k in ("abs", "rel", "share"):
            if p[k] is not None and (s[k] is None or p[k]["value"] > s[k]["value"]):
                s[k] = p[k]
    return s


def coverage(f: dict) -> str:
    if not f["ran"]:
        return "no test ran"
    if not f["passed"] + f["failed"]:
        return "not covered"
    return "partly covered" if f["unwatched"] else "covered"


def report() -> dict:
    files = {}
    for f in sorted(set(_items) | {t.split("::")[0] for t in _by_test if t != OUTSIDE}):
        tests = {t: s for t, s in sorted(_by_test.items()) if t.split("::")[0] == f}
        files[f] = {"tests": _items.get(f, 0), "ran": _ran.get(f, 0), **merge(tests.values()),
                    "unwatched": unwatched(_paths[f]) if f in _paths else []}
        files[f]["coverage"] = coverage(files[f])
        files[f]["by_test"] = tests
    # test_run._SEEN, or, in a public tree, where tests/conftest.py's stand-in test_run holds only _judge (run by
    # compare_goldens.judging_rules in its own namespace), the _SEEN in that _judge's globals
    tr = sys.modules.get("test_run")
    seen = getattr(tr, "_SEEN", None) or getattr(getattr(tr, "_judge", None), "__globals__", {}).get("_SEEN")
    return {"about": "tools/release/largest_diff.py: the largest difference among the comparisons that passed "
                     "through goldens.close and runlocal.compare (that module's docstring)",
            "overall": merge(_by_test.values()), "files": files, "outside_tests": _by_test.get(OUTSIDE),
            "test_run_seen": dict(seen) if isinstance(seen, dict) else None}


def pytest_addoption(parser):
    parser.addoption("--largest-diff", metavar="PATH", help="write the largest differences seen to this JSON file")


def pytest_configure(config):
    try:
        import goldens  # noqa: F401 (tests/conftest.py put tests/ on the path)
    except ImportError:
        pass
    wrap_all()


def pytest_collection_finish(session):
    wrap_all()
    for item in session.items:
        f = item.nodeid.split("::")[0]
        _items[f] = _items.get(f, 0) + 1
        _paths.setdefault(f, Path(item.path))


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_protocol(item, nextitem):
    wrap_all()
    _now["test"] = item.nodeid
    try:
        yield
    finally:
        _now["test"] = None


def pytest_runtest_logreport(report):
    if report.when == "call" and not (report.skipped and not hasattr(report, "wasxfail")):
        f = report.nodeid.split("::")[0]
        _ran[f] = _ran.get(f, 0) + 1
        s = _by_test.get(report.nodeid)
        if s is not None and report.skipped and hasattr(report, "wasxfail"):   # the test ended as an expected failure
            s["failed_expected"] = s["failed"]


def pytest_sessionfinish(session):
    path = session.config.getoption("--largest-diff")
    if path:
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        Path(path).write_text(json.dumps(report(), indent=1) + "\n", encoding="utf-8")
