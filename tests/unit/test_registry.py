"""The check registry (PLAN_1_0 0.2; anora.analysis.registry): one declaration per on-demand check, from which its
route, `anora check` entry, Python API method, blinding entry, card row, methods-reference row and palette words come.
Every *_of in anora.analysis.more is registered (or is a named view, as units_of is) and blinded; each surface lists
exactly the registered checks; the plate's Next checks name registered checks."""
from __future__ import annotations

import inspect
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from anora import cli
from anora.analysis import more, nextchecks, registry
from anora.api import P_RULE, Project
from anora.server import plan_routes
from anora.server.analysis_more import add_more_analysis_routes

ROOT = Path(__file__).resolve().parents[2]


def of_functions() -> list[str]:
    """Every public function more.py itself defines whose name ends in _of (_curve_of is the curve's own helper)."""
    return sorted(n for n, f in vars(more).items() if n.endswith("_of") and not n.startswith("_")
                  and inspect.isfunction(f) and f.__module__ == more.__name__)


def test_every_of_in_more_is_registered_or_a_named_view():
    fns = {c.fn for c in registry.CHECKS}
    assert len(fns) == len(registry.CHECKS) == 36
    missing = [n for n in of_functions() if n not in fns and n not in registry.VIEWS]
    assert not missing, f"not in the registry: {missing}"
    assert all(callable(getattr(more, c.fn)) for c in registry.CHECKS)
    assert all(callable(getattr(more, fn)) for fn in registry.VIEWS)


def test_every_of_in_more_is_blinded(tmp_path, monkeypatch):
    """The Blind middleware refuses each check's route, and each view's, on a test that reads a blinded outcome."""
    spec = {"unit": "district", "model": "ols", "y": {"key": "welfare", "tf": "none"},
            "x": [{"key": "lights", "tf": "none", "sign": "+"}], "c": []}
    monkeypatch.setattr(plan_routes.pr, "state", lambda root: {"blinded": ["welfare"]})
    monkeypatch.setattr(plan_routes, "read_log", lambda root: [{"id": 1, "spec": spec}])
    blind = plan_routes.Blind(None, tmp_path)
    keys = {c.fn: c.key for c in registry.CHECKS} | registry.VIEWS
    for fn in of_functions():
        why = blind.why("GET", ["api", "analyses", "1", keys[fn]], None, {"with": "1"})
        assert why and "welfare" in why, (fn, why)
    # a check whose query names a variable outside the test's spec: that variable is checked too
    spec["y"]["key"] = "lights"
    for c in registry.CHECKS:
        for q in c.query_keys:
            assert blind.why("GET", ["api", "analyses", "1", c.key], None, {q: "welfare"}), c.key
            assert blind.why("GET", ["api", "analyses", "1", c.key], None, {q: "composite"}), c.key
    assert blind.why("GET", ["api", "analyses", "1", "lm"], None, {}) is None


def test_each_surface_lists_exactly_the_registered_checks():
    app = FastAPI()
    add_more_analysis_routes(app, None)
    paths = {r.path for r in app.routes}
    for c in registry.CHECKS:
        assert f"/api/analyses/{{id_}}/{c.key}" in paths, c.key                      # its route
        assert callable(getattr(Project, c.method)), c.method                         # its API method
        assert c.method in P_RULE                                                     # wrapped by the p rule
        assert "show_p" in inspect.signature(getattr(Project, c.method)).parameters
        assert cli.CHECKS[c.cli] == c.help                                            # its `anora check` entry
    assert set(cli.CHECKS) == {c.cli for c in registry.CHECKS} | {"flags"}
    assert len(P_RULE) == len(registry.CHECKS)
    api_md = (ROOT / "docs" / "API.md").read_text(encoding="utf-8")
    assert all(f"| `.{c.method}(id" in api_md for c in registry.CHECKS)              # its row in docs/API.md
    assert all(0 <= c.group < len(registry.QUESTIONS) for c in registry.CHECKS)
    assert all(r in registry.APPLIES for c in registry.CHECKS for r in c.applies)


def test_the_registry_route_feeds_the_card_and_the_palette():
    app = FastAPI()
    add_more_analysis_routes(app, None)                   # no project: the registry is the same everywhere
    with TestClient(app) as t:
        r = t.get("/api/analyses/checks").json()
    assert r["questions"] == list(registry.QUESTIONS) and len(r["questions"]) == 7
    assert [c["key"] for c in r["checks"]] == [c.key for c in registry.CHECKS]
    assert r["applies"]["poisson"] == "for a Poisson test; this test is OLS"
    words = {c["key"]: f"{c['name']} {c['words']}".lower() for c in r["checks"]}
    assert {"lm", "correlogram", "residual-lisa"} <= {k for k, w in words.items() if "moran" in w}


def test_next_checks_name_registered_checks():
    for _, _, check, label in nextchecks.RULES:
        if check == "rerun":                                      # a rerun of the code, not an on-demand check
            continue
        assert label.startswith(registry.by_key(check).name), (check, label)


def test_the_methods_reference_is_generated_from_the_registry():
    """docs/CHECKS.md is `python -m anora.analysis.registry --write`'s output; regenerate it when a declaration
    changes."""
    assert (ROOT / "docs" / "CHECKS.md").read_text(encoding="utf-8") == registry.reference_md()
    head = registry.reference_md().split("\n## ")[0]
    assert all(c.name in head for c in registry.CHECKS if c.rank_p)       # a rank's p is shown, not withheld


def declarations():
    return [*registry.CHECKS, *registry.ESTIMATORS]


def test_each_check_and_logged_estimator_names_its_reference_and_the_test_that_proves_it():
    """Every check and every logged estimator declares the command it is compared with (Stata, R, PySAL, statsmodels
    or the Shrines viewer's goldens) and the tests that compare them, or "none yet" and no test."""
    assert len({e.kind for e in registry.ESTIMATORS}) == len(registry.ESTIMATORS) > 0
    for d in declarations():
        name = getattr(d, "key", None) or d.kind
        assert isinstance(d.reference, str) and d.reference.strip(), name
        assert isinstance(d.proved_by, tuple), name
        assert (d.reference == "none yet") == (d.proved_by == ()), name
        assert len(set(d.proved_by)) == len(d.proved_by), name
        for node in d.proved_by:
            assert re.fullmatch(r"tests/[\w/]+\.py::test_\w+", node), (name, node)
            assert (ROOT / node.split("::")[0]).is_file(), (name, node)
    rows = {}                       # each table row's cells, split on unescaped pipes as GFM (GitHub) splits them
    for table in re.findall(r"(?m)((?:^\|.*\n)+)", registry.reference_md()):
        head, _, *body = [[c.strip().replace("\\|", "|") for c in re.split(r"(?<!\\)\|", line)[1:-1]]
                          for line in table.splitlines()]
        for cells in body:
            assert len(cells) == len(head), cells
            rows[cells[0]] = dict(zip(head, cells))
    for d in declarations():
        row = rows[d.name]
        assert row["Reference"] == d.reference, d.name
        assert all(f"`{n.split('::')[1]}`" in row["Proved by"] for n in d.proved_by), d.name
        assert (row["Proved by"] == "none yet") == (d.proved_by == ()), d.name


def test_each_proving_test_is_collected_by_pytest():
    """Each proved_by names a test pytest collects (in a public tree, the parity modules that read the Pakistan
    goldens are not collected: tests/conftest.py)."""
    import conftest  # tests/ is on sys.path (tests/conftest.py puts it there)
    skip = {f"tests/{m}" for m in conftest.collect_ignore}
    nodes = sorted({n for d in declarations() for n in d.proved_by if n.split("::")[0] not in skip})
    env = {**os.environ, "PYTHONPATH": os.pathsep.join([str(ROOT / "src"), os.environ.get("PYTHONPATH", "")])}
    r = subprocess.run([sys.executable, "-m", "pytest", "--collect-only", "-q", "-p", "no:cacheprovider", *nodes],
                       cwd=ROOT, env=env, capture_output=True, text=True, check=False)
    assert r.returncode == 0, r.stdout[-3000:] + r.stderr[-3000:]
    got = {line.split("[")[0] for line in r.stdout.splitlines() if "::" in line}
    assert set(nodes) <= got, sorted(set(nodes) - got)


def test_the_readme_points_to_the_methods_reference():
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert "[docs/CHECKS.md](docs/CHECKS.md)" in readme
    assert "LM tests for a spatial lag or error after OLS" not in readme     # the paragraph is docs/CHECKS.md now


def test_the_reference_is_written_as_utf8_with_lf_whatever_the_locale(tmp_path):
    """--write writes the file itself (Windows' redirected stdout is cp1252, PowerShell 5.1's `>` UTF-16)."""
    out = tmp_path / "CHECKS.md"
    env = {**os.environ, "PYTHONIOENCODING": "cp1252", "PYTHONPATH": str(ROOT / "src")}
    subprocess.run([sys.executable, "-m", "anora.analysis.registry", "--write", str(out)], check=True, env=env)
    assert out.read_bytes() == registry.reference_md().encode("utf-8") and b"\r\n" not in out.read_bytes()


def test_each_registered_check_has_its_part_and_its_fetch_on_the_page():
    """The two surfaces still written by hand: a check with no Part shows on the card as one "this version of the
    page cannot show it", and nothing else fails."""
    card = (ROOT / "web" / "src" / "ResultCard.tsx").read_text(encoding="utf-8")
    block = card[card.index("const parts: Record<string, ReactNode> = {"):]
    block = block[:block.index("\n  };")]
    parts = set(re.findall(r'^\s+"?([\w-]+)"?: <', block, re.MULTILINE))
    fetches = set(re.findall(r"/api/analyses/\$\{id\}/([\w-]+)", (ROOT / "web" / "src" / "api.ts").read_text(encoding="utf-8")))
    keys = {c.key for c in registry.CHECKS}
    assert keys - parts == set() and parts - keys == set()
    assert keys - fetches == set()


def test_declared_defaults_and_constants_match_more():
    by = {c.key: {p.name: p.default for p in c.params} for c in registry.CHECKS}
    assert by["wildboot"]["B"] == more.WILD_B and by["permutation"]["B"] == more.PERM_B
    assert by["predictions"]["points"] == more.PRED_POINTS
    assert more.RANK_P == {"wildboot_of": "the bootstrap's sign patterns", "permutation_of": "permutations",
                           "correlogram_of": "permutations", "residual_lisa_of": "permutations"}


@pytest.mark.parametrize("name", ["lm", "compare", "iv", "residual_correlogram"])
def test_api_methods_keep_their_signatures(name):
    want = {"lm": ["self", "id_", "show_p"], "compare": ["self", "id_", "other", "x", "std", "show_p"],
            "iv": ["self", "id_", "x", "z", "show_p"], "residual_correlogram": ["self", "id_", "perms", "show_p"]}
    assert list(inspect.signature(getattr(Project, name)).parameters) == want[name]
