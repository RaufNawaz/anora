"""The goldens' recording tools (docs/PLAN_1_0.md A14): make_goldens.cjs keeps its defaults when PAGE, OUT, SPECS and
CURVE are unset, and compare_goldens.py says how a re-recorded folder differs from the recorded one."""
from __future__ import annotations

import gzip
import hashlib
import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
GOLDENS = ROOT / "tools" / "goldens"


def _tool(name):
    spec = importlib.util.spec_from_file_location(name, GOLDENS / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_make_goldens_defaults_are_the_pakistan_goldens():
    s = (GOLDENS / "make_goldens.cjs").read_text(encoding="utf-8")
    assert "env('PAGE', path.join(ROOT, 'tests/parity/pakistan/source/viewer_index.html'))" in s
    assert "env('OUT', path.join(ROOT, 'tests/parity/pakistan/golden'))" in s
    assert "require(env('SPECS', './specs.cjs'))" in s
    assert "(process.env.CURVE || 'ols_tehsil_two_x')" in s


def _write(folder: Path, name: str, obj, gz_os: int = 3) -> str:
    p = folder / "golden" / name if (folder / "golden").exists() else folder / name
    p.parent.mkdir(parents=True, exist_ok=True)
    text = (json.dumps(obj) + "\n").encode()
    b = bytearray(gzip.compress(text, mtime=0)) if name.endswith(".gz") else bytearray(text)
    if name.endswith(".gz"):
        b[9] = gz_os                                          # the gzip header's operating system
    p.write_bytes(bytes(b))
    return hashlib.sha256(bytes(b)).hexdigest()


def test_compare_says_how_each_file_differs(tmp_path):
    cg = _tool("compare_goldens")
    rec, out = tmp_path / "rec", tmp_path / "out"
    (rec / "golden").mkdir(parents=True)
    out.mkdir()
    files = {
        "same.json": ({"a": 1.5}, {"a": 1.5}),
        "text.json.gz": ({"a": [1, 2]}, {"a": [1, 2]}),
        "lastbit.json": ({"b": 0.1 + 0.2}, {"b": 0.3}),
        "differs.json": ({"name": "Islamabad", "D": 5.0}, {"name": "Hyderabad", "D": 0.05}),
        "missing.json": ({"x": 1}, None),
    }
    rows = []
    for name, (want, got) in files.items():
        rows.append(f"{_write(rec, name, want, 19)}  {name}\n")
        if got is not None:
            _write(out, name, got, 3)
    (rec / "GOLDEN.sha256").write_text("".join(rows), encoding="utf-8")
    counts, lines = cg.compare(rec / "GOLDEN.sha256", out)
    status = dict(x.split(": ", 1) for x in lines if not x.startswith(" "))
    assert status == {"same.json": "byte for byte", "text.json.gz": "same JSON text, other bytes",
                      "lastbit.json": "last-bit differences only", "differs.json": "differs",
                      "missing.json": "missing"}
    assert counts == {"byte for byte": 1, "same JSON text, other bytes": 1, "last-bit differences only": 1,
                      "differs": 1, "missing": 1}
    assert any(".name: 'Islamabad' recorded, 'Hyderabad' now" in x for x in lines)
    assert cg.main([str(rec / "GOLDEN.sha256"), str(out)]) == 1


# ---- the A14 rule (Rauf, 27 December 2026: compare the text; PARITY.md's 26 and 27 December entries) ----------------
K1_FILE = "specs/ols_district_fe_province.json.gz"           # one of the four files K1 spliced


def _a14(tmp_path, pairs, monkeypatch):
    """Hand-made (recorded, re-recorded) pairs written as a manifest and a folder; compare_goldens' rule a14 on them."""
    cg = _tool("compare_goldens")
    rec, out = tmp_path / "rec", tmp_path / "out"
    (rec / "golden").mkdir(parents=True)
    out.mkdir()
    rows = []
    for name, (want, got) in pairs.items():
        rows.append(f"{_write(rec, name, want, 19)}  {name}\n")
        if got is not None:
            _write(out, name, got, 3)
    (rec / "GOLDEN.sha256").write_text("".join(rows), encoding="utf-8")
    monkeypatch.setattr(cg, "PAKISTAN", rec / "GOLDEN.sha256")
    counts, lines = cg.compare_a14(rec / "GOLDEN.sha256", out)
    status = {x.split(": ", 1)[0]: x.split(": ", 1)[1] for x in lines if not x.startswith(" ")}
    return cg, counts, lines, status, [str(rec / "GOLDEN.sha256"), str(out), "--rule", "a14"]


def test_a14_same_within_tolerance_and_left_out_pass(tmp_path, monkeypatch, capsys):
    frag = {"lev": {"id": "A", "h": 1.0}, "top": {"id": "B", "D": 5.1}, "lopo": [1.5]}
    moved = {"lev": {"id": "C", "h": 0.9}, "top": {"id": "D", "D": 0.08}, "lopo": [1.5]}
    cg, counts, _, status, argv = _a14(tmp_path, {
        "same.json": ({"a": 1.5, "s": "NaN"}, {"a": 1.5, "s": "NaN"}),
        "text.json.gz": ({"a": [1, 2]}, {"a": [1, 2]}),
        "specs/est.json.gz": ({"b": [7, 1000.0]}, {"b": [7, 1000.0 * (1 + 3e-12)]}),
        "specs/floor.json.gz": ({"b": 0.1 + 0.2}, {"b": 0.3}),                  # below the estimate rule's floor
        "specs/dist.json.gz": ({"wald": {"p": 2e-9}}, {"wald": {"p": 3e-9}}),    # 1e-6 absolute: a distribution's p
        "specs/index.json": ([{"name": "a", "n": 9, "seconds": 0.1}], [{"name": "a", "n": 9, "seconds": 0.4}]),
        K1_FILE: ({"runSpec": {"frag": frag, "b": [2.0]}, "entry": {"frag": frag}},
                  {"runSpec": {"frag": moved, "b": [2.0 * (1 + 1e-12)]}, "entry": {"frag": moved}}),
    }, monkeypatch)
    assert status["same.json"] == status["text.json.gz"] == "same"
    assert status["specs/est.json.gz"] == ("within tolerance (largest relative difference 3e-12 at .b[1]; test_run's record: "
                                  "an estimate's 3e-12 relative at .b[1])")
    assert status["specs/floor.json.gz"] == ("within tolerance (largest relative difference 1.85e-16 at .b; test_run's record: "
                                    "none, every difference inside the estimate rule's absolute floor)")
    assert status["specs/dist.json.gz"] == ("within tolerance (largest relative difference 0.333 at .wald.p; test_run's "
                                      "record: a distribution-derived value's 1e-09 absolute at .wald.p)")
    assert status["specs/index.json"] == "left out by the rule: [*].seconds (1 leaf)"
    assert status[K1_FILE].startswith("left out by the rule: .entry.frag.lev (2 leaves), .entry.frag.top (2 leaves), "
                                      ".runSpec.frag.lev (2 leaves), .runSpec.frag.top (2 leaves); the rest within "
                                      "tolerance (largest relative difference 1e-12 at .runSpec.b[0]; test_run's "
                                      "record: an estimate's 1e-12 relative at .runSpec.b[0])")
    assert counts == {"same": 2, "within tolerance": 3, "left out by the rule": 2}
    assert cg.main(argv) == 0
    assert "compare goldens, rule a14: 2 same, 3 within tolerance, 2 left out by the rule" in capsys.readouterr().out


def test_a14_any_difference_outside_the_rule_is_red(tmp_path, monkeypatch):
    frag = {"top": {"id": "B", "D": 5.1}, "lopo": [1.5]}
    cg, counts, lines, status, argv = _a14(tmp_path, {
        "specs/est.json.gz": ({"b": 1.0}, {"b": 1.0 + 1e-8}),                     # an estimate beyond relative 1e-9
        "specs/count.json.gz": ({"n": 135}, {"n": 136}),
        "specs/placebo.json.gz": ({"placebo": {"pN": 0.05}}, {"placebo": {"pN": 0.0500001}}),   # exact, not 1e-6
        "specs/text.json.gz": ({"name": "Islamabad"}, {"name": "Hyderabad"}),
        "specs/keys.json.gz": ({"a": 1}, {"a": 1, "b": 2}),
        "specs/index.json": ([{"name": "a", "seconds": 0.1}], [{"name": "b", "seconds": 0.1}]),
        K1_FILE: ({"runSpec": {"frag": frag}}, {"runSpec": {"frag": {**frag, "lopo": [1.6]}}}),   # not top or lev
        "specs/other.json.gz": ({"runSpec": {"frag": frag}}, {"runSpec": {"frag": {**frag, "top": {"id": "C",
                                                                                                    "D": 5.1}}}}),
        "missing.json": ({"x": 1}, None),
    }, monkeypatch)
    assert all(s.startswith("differs") for s in status.values()), status
    assert status["missing.json"] == "differs (missing)"
    assert counts == {"differs": 9}
    assert any(".b: 1.00000001 != 1.0 (relative 1e-9)" in x for x in lines)
    assert any(".placebo.pN: 0.0500001 != 0.05 (exact)" in x for x in lines)
    assert any(".runSpec.frag.lopo[0]" in x for x in lines) and any(".runSpec.frag.top.id" in x for x in lines)
    assert cg.main(argv) == 1


def test_a14_judges_the_other_files_by_their_own_tests_rules(tmp_path, monkeypatch):
    """Outside specs/, each leaf is held by the parity test that reads it, not by test_run's rules: exact where that
    test is exact or reads it as data (test_conley's KM, test_rng's draws, test_project_context's centroids, inputs),
    test_dist's ABS, test_curve's and test_models' tolerances where they compare with one (review of A14)."""
    prim = {"mulberry32_seed_20261030_first50": [0.5, 0.25], "pval_t": [{"t": 1.5, "df": 10, "p": 0.16}],
            "f_sf": [{"x": 1.0, "d1": 2, "d2": 3, "p": 0.4956475}], "crit_normal": 1.96,
            "fitOLS": {"X": [[1.0, 1.0]], "y": [1.0, 2.0], "output": {"b": [1.5], "df": 1}},
            "pctRanks": {"input": [3.0, 1.0], "output": [1.0, 0.0]}}
    curve = {"entry": "golden-a", "curveSpecs": [{"x": 0.5}],
             "quickFit": [{"b": 41.9, "se": 2.6, "p": 4.7e-41, "n": 298, "std": 0.7, "lo": 0.61, "hi": 0.78}]}
    bh = {"m": 1, "adjusted": [{"entry": "golden-a", "pH": 0.5, "bh": 0.65}]}
    cent = {"centroids": [[71.5, 30.25]], "contiguity": [[]]}

    def moved(obj, **at):
        o = json.loads(json.dumps(obj))
        for path, f in at.items():
            *head, last = [int(k) if k.isdigit() else k for k in path.split("__")]
            node = o
            for k in head:
                node = node[k]
            node[last] = f(node[last])
        return o

    _, counts, lines, status, _ = _a14(tmp_path / "green", {
        "primitives.json": (prim, moved(prim, pval_t__0__p=lambda v: v + 5e-8, f_sf__0__p=lambda v: v + 1e-8,
                                        crit_normal=lambda v: v + 5e-7, fitOLS__output__b__0=lambda v: v * (1 + 3e-12),
                                        pctRanks__output__0=lambda v: v * (1 + 3e-12))),
        "curve.json": (curve, moved(curve, quickFit__0__p=lambda v: v + 1e-8, quickFit__0__b=lambda v: v * (1 + 3e-12))),
        "bh.json": (bh, moved(bh, adjusted__0__bh=lambda v: v * (1 + 3e-12))),
        "geometry/hex.json.gz": (cent, moved(cent, centroids__0__0=lambda v: v * (1 + 1e-12))),
    }, monkeypatch)
    assert counts == {"within tolerance": 4}, lines
    assert "held by test_corr.test_pct_ranks, test_dist.ABS, test_models.check" in status["primitives.json"]
    assert status["curve.json"].endswith("held by test_curve.test_quick_fit)")
    assert status["bh.json"].endswith("held by test_run.test_bh)")
    assert status["geometry/hex.json.gz"].endswith("held by test_geometry.test_centroid_hex)")

    tables = {"ids": ["A", "B"], "columns": {"pf": [0.0322594706347118, None]}}
    _, counts, lines, status, _ = _a14(tmp_path / "red", {
        "meta.json": ({"KM": 111.32, "CUTS": [50]}, {"KM": 111.32 * (1 + 1e-11), "CUTS": [50]}),
        "primitives.json": (prim, moved(prim, mulberry32_seed_20261030_first50__0=lambda v: v + 1e-11,
                                        pval_t__0__p=lambda v: v + 2e-6, pval_t__0__t=lambda v: v * (1 + 1e-12),
                                        fitOLS__output__df=lambda v: v + 1)),
        "curve.json": (curve, moved(curve, curveSpecs__0__x=lambda v: v * (1 + 1e-12),
                                    quickFit__0__p=lambda v: v + 2e-6)),
        "bh.json": (bh, moved(bh, adjusted__0__pH=lambda v: v * (1 + 1e-12))),
        "geometry/district.json.gz": (cent, moved(cent, centroids__0__0=lambda v: v * (1 + 1e-10))),
        "tables/district.json.gz": (tables, moved(tables, columns__pf__0=lambda v: v * (1 + 1e-15))),
    }, monkeypatch)
    assert counts == {"differs": 6}, lines
    for leaf in (".KM", ".mulberry32_seed_20261030_first50[0]", ".pval_t[0].t", ".fitOLS.output.df",
                 ".curveSpecs[0].x", ".adjusted[0].pH", ".centroids[0][0]", ".columns.pf[0]"):
        assert any(x.startswith(f"    {leaf}: ") and x.endswith("(must be the same)") for x in lines), leaf
    assert any(x.startswith("    .pval_t[0].p: ") and x.endswith("(test_dist.ABS: relative 0, absolute 1e-06)")
               for x in lines)
    assert any(x.startswith("    .quickFit[0].p: ") and "(test_curve.test_quick_fit: relative 1e-06" in x for x in lines)


def test_a14_reads_each_files_tolerance_from_its_test():
    """The tolerances the other files are held to are those tests' own, as TOLERANCES.json lists them."""
    cg = _tool("compare_goldens")
    goldens = cg.judging_rules().__globals__["goldens"]
    rule = cg.file_rules(goldens)
    tols = {f: {float(x.split("=")[1]) for x in v}
            for f, v in json.loads((ROOT / "tests" / "parity" / "TOLERANCES.json").read_text(encoding="utf-8")).items()}
    defaults = tols["goldens.py"]
    for name, path, test, needs in [
            ("primitives.json", ["pval_t", 0, "p"], "test_dist.py", "abs"),
            ("primitives.json", ["crit_normal"], "test_dist.py", "abs"),
            ("curve.json", ["quickFit", 0, "lo"], "test_curve.py", "both"),
            ("curve.json", ["quickFit", 0, "se"], "test_curve.py", "rel"),
            ("bh.json", ["adjusted", 0, "bh"], "test_run.py", "rel")]:
        where, r, a = rule(name, path)
        assert where.startswith(test.removesuffix(".py"))
        assert (r in tols[test]) if needs in ("rel", "both") else r == 0
        assert (a in tols[test]) if needs in ("abs", "both") else a in defaults
    for name, path in [("primitives.json", ["fitOLS", "output", "b", 0]), ("primitives.json", ["lsq", "output", "b"]),
                       ("geometry/hex.json.gz", ["centroids", 0, 0])]:
        assert rule(name, path)[1:] == (max(defaults), min(defaults))              # goldens.assert_close's defaults
    for name, path in [("meta.json", ["KM"]), ("primitives.json", ["mulberry32_seed_20261030_first50", 0]),
                       ("primitives.json", ["fitOLS", "output", "G"]), ("primitives.json", ["pval_t", 0, "t"]),
                       ("curve.json", ["quickFit", 0, "n"]), ("curve.json", ["curveSpecs", 0, "x"]),
                       ("geometry/district.json.gz", ["centroids", 0, 0]), ("tables/hex.json.gz", ["columns", "a", 0])]:
        assert rule(name, path) is None, (name, path)


def test_a14_judges_with_test_run_rules_and_the_guarded_tolerances():
    """The rule's judge is test_run._judge itself, read from tests/parity/test_run.py (no rule or tolerance restated in
    the tool), and it is refused when a tolerance there differs from TOLERANCES.json."""
    cg = _tool("compare_goldens")
    src = (GOLDENS / "compare_goldens.py").read_text(encoding="utf-8")
    assert not any(t in src for t in ("1e-9", "1e-6", "1e-12")), "a tolerance restated in compare_goldens.py"
    judge = cg.judging_rules()
    assert judge.__code__.co_filename == str(ROOT / "tests" / "parity" / "test_run.py")
    guard = cg._module("_cg_guard", ROOT / "tests" / "unit" / "test_guard.py")
    assert guard.tolerances() == json.loads(guard.TOLS.read_text(encoding="utf-8"))


def test_a14_refuses_another_manifest(tmp_path):
    cg = _tool("compare_goldens")
    (tmp_path / "GOLDEN.sha256").write_text("", encoding="utf-8")
    try:
        cg.main([str(tmp_path / "GOLDEN.sha256"), str(tmp_path), "--rule", "a14"])
    except SystemExit as e:
        assert "Pakistan" in str(e)
    else:
        raise AssertionError("rule a14 ran on a manifest that is not Pakistan's")


def test_a14_on_the_pakistan_goldens(tmp_path):
    """The recorded goldens pass against themselves, and moving one recorded number by more than its tolerance in a
    copy turns the rule red. Skipped where tests/parity/pakistan/ is absent (a public tree)."""
    import pytest
    cg = _tool("compare_goldens")
    if not (cg.PAKISTAN.is_file() and (cg.PAKISTAN.parent / "golden").is_dir()):
        pytest.skip("the Pakistan goldens are absent (a public tree)")
    golden = cg.PAKISTAN.parent / "golden"
    names = [x.split("  ", 1)[1] for x in cg.PAKISTAN.read_text(encoding="utf-8").splitlines() if x.strip()]
    for n in names:
        (tmp_path / n).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / n).symlink_to(golden / n)
    counts, _ = cg.compare_a14(cg.PAKISTAN, tmp_path)
    assert counts == {"same": len(names)}
    name = "specs/ols_district_hc1.json.gz"
    obj = json.loads(gzip.decompress((golden / name).read_bytes()))
    obj["runSpec"]["terms"][1]["b"] *= 1 + 2e-9                # an estimate, judged to relative 1e-9
    (tmp_path / name).unlink()
    (tmp_path / name).write_bytes(gzip.compress((json.dumps(obj) + "\n").encode()))
    counts, lines = cg.compare_a14(cg.PAKISTAN, tmp_path)
    assert counts == {"same": len(names) - 1, "differs": 1}
    assert f"{name}: differs" in lines and any(".runSpec.terms[1].b:" in x for x in lines)
    meta = json.loads((golden / "meta.json").read_text(encoding="utf-8"))
    meta["KM"] *= 1 + 1e-11                                    # exact in test_conley: rel=0, abs_=0
    (tmp_path / "meta.json").unlink()
    (tmp_path / "meta.json").write_text(json.dumps(meta) + "\n", encoding="utf-8")
    counts, lines = cg.compare_a14(cg.PAKISTAN, tmp_path)
    assert counts == {"same": len(names) - 2, "differs": 2}
    assert "meta.json: differs" in lines and any(x.startswith("    .KM: ") for x in lines)
