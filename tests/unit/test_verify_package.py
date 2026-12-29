"""Door C (PLAN_1_0 0.4, docs/VISION_1_0.md "Referee kit"): verify_package.py, written into every replication package,
checks the package with any Python 3 and nothing installed: its files against MANIFEST.sha256, the log's hash chain,
and the shipped Python scripts' estimates against the log where pandas, numpy and statsmodels are installed.

Each run is a subprocess in a clean environment (PYTHONPATH and PYTHONHOME unset, the package copied to a folder of its
own). `python -I -S` has no site-packages, so neither Anora nor pandas can be imported: what a data editor's bare
Python has.
"""
from __future__ import annotations

import hashlib
import os
import re
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

from anora import sample
from anora.export import verify as vf

TIMEOUT = 600


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    folder = tmp_path_factory.mktemp("door-c") / "sample"
    sample.build(folder, say=lambda m: None)
    return folder


@pytest.fixture
def pkg(built, tmp_path):
    out = tmp_path / "package"
    shutil.copytree(built / sample.study.PACKAGE, out)
    return out


def clean_env() -> dict:
    env = {k: v for k, v in os.environ.items() if not k.startswith("PYTHON") and not k.startswith("ANORA")}
    env["PYTHONDONTWRITEBYTECODE"] = "1"         # a run leaves no __pycache__ in the package
    return env


def run(pkg: Path, *args: str, bare: bool = True, cwd: Path | None = None) -> subprocess.CompletedProcess:
    """python -I [-S] verify_package.py ARGS, from a folder outside the package unless cwd is given."""
    flags = ["-I", "-S"] if bare else ["-I"]
    return subprocess.run([sys.executable, *flags, str(pkg / "verify_package.py"), *args], capture_output=True,
                          text=True, encoding="utf-8", env=clean_env(), cwd=cwd or pkg.parent, timeout=TIMEOUT,
                          check=False)


def lines(p: subprocess.CompletedProcess, word: str) -> list[str]:
    return [ln for ln in p.stdout.splitlines() if ln.startswith(word)]


def rewrite_manifest(pkg: Path) -> None:
    vf.write_manifest(pkg)


def test_every_package_carries_it_and_its_manifest_lists_it(pkg):
    assert (pkg / "verify_package.py").is_file()
    assert "verify_package.py" in (pkg / "MANIFEST.sha256").read_text(encoding="utf-8")
    readme = (pkg / "README.md").read_text(encoding="utf-8")
    assert "python verify_package.py" in readme
    assert "If a SHA-256 does not match" in readme


def test_the_bare_python_has_neither_anora_nor_pandas():
    for mod in ("anora", "pandas"):
        p = subprocess.run([sys.executable, "-I", "-S", "-c", f"import {mod}"], capture_output=True, env=clean_env(),
                           check=False)
        assert p.returncode != 0, f"{mod} is importable under -I -S: the bare-Python test proves nothing"


def test_a_clean_package_passes_with_nothing_installed(pkg):
    p = run(pkg)
    assert p.returncode == 0, p.stdout + p.stderr
    out = p.stdout
    assert lines(p, "PASS  manifest") and lines(p, "PASS  chain")
    assert lines(p, "SKIP  python"), out                     # no pandas under -S: said, not failed
    assert "pandas" in "".join(lines(p, "SKIP  python"))
    assert "Nothing failed." in out
    assert not list(pkg.rglob("__pycache__"))
    assert run(pkg).stdout == out, "the same package gives the same report"


def test_it_runs_from_inside_the_package_and_on_another_folder(pkg, tmp_path):
    assert run(pkg, cwd=pkg).returncode == 0
    elsewhere = tmp_path / "copy"
    shutil.copytree(pkg, elsewhere)
    p = subprocess.run([sys.executable, "-I", "-S", str(pkg / "verify_package.py"), str(elsewhere)],
                       capture_output=True, text=True, env=clean_env(), cwd=tmp_path, check=False)
    assert p.returncode == 0 and str(elsewhere.name) in p.stdout


def test_the_zip_passes(pkg, tmp_path):
    zp = tmp_path / "package.zip"
    with zipfile.ZipFile(zp, "w") as z:
        for f in sorted(pkg.rglob("*")):
            if f.is_file():
                z.write(f, (Path("package") / f.relative_to(pkg)).as_posix())
    p = run(pkg, str(zp))
    assert p.returncode == 0, p.stdout


def test_a_changed_byte_is_found_with_both_hashes(pkg):
    f = pkg / "data" / "layers" / "clinics.csv"
    data = bytearray(f.read_bytes())
    before = hashlib.sha256(data).hexdigest()
    data[-2] = ord("9") if data[-2] != ord("9") else ord("8")
    f.write_bytes(bytes(data))
    p = run(pkg)
    assert p.returncode == 1
    (fail,) = lines(p, "FAIL  manifest")
    assert "data/layers/clinics.csv" in fail
    assert before in p.stdout and hashlib.sha256(data).hexdigest() in p.stdout
    assert "If a SHA-256 does not match" in p.stdout         # what to do, printed where it is needed


def test_a_missing_and_an_unlisted_file_fail(pkg):
    (pkg / "data" / "codebook.csv").unlink()
    (pkg / "extra.txt").write_text("added\n", encoding="utf-8")
    p = run(pkg)
    assert p.returncode == 1
    (fail,) = lines(p, "FAIL  manifest")
    assert "data/codebook.csv: missing" in fail and "extra.txt: not in MANIFEST.sha256" in fail


def test_a_rewritten_log_line_breaks_the_chain_even_with_a_new_manifest(pkg):
    log = pkg / "results" / "log.jsonl"
    text = log.read_text(encoding="utf-8").splitlines(keepends=True)
    text[2] = text[2].replace('"by":"sample"', '"by":"someone"', 1)
    log.write_text("".join(text), encoding="utf-8", newline="")
    rewrite_manifest(pkg)                               # the manifest agrees: only the chain can tell
    p = run(pkg)
    assert p.returncode == 1
    assert lines(p, "PASS  manifest") and lines(p, "FAIL  chain")
    assert "line 3" in "".join(lines(p, "FAIL  chain"))


def test_the_anchor_is_checked(pkg):
    last = (pkg / "results" / "log.jsonl").read_text(encoding="utf-8").splitlines()[-1][-66:-2]
    assert run(pkg, "--anchor", last).returncode == 0
    p = run(pkg, "--anchor", "0" * 64)
    assert p.returncode == 1 and lines(p, "FAIL  chain")


def test_python_is_rerun_where_pandas_is_installed(pkg):
    pytest.importorskip("statsmodels")
    p = run(pkg, bare=False)
    assert p.returncode == 0, p.stdout + p.stderr
    (row,) = lines(p, "PASS  python")
    n = len(list((pkg / "code" / "python").glob("test_*.py")))
    assert n and f"{n} of {n}" in row
    assert not list(pkg.rglob("__pycache__")) and not (pkg / "code" / "python" / "run_all_output.log").exists()


def test_an_edited_estimate_in_a_script_fails_its_rerun(pkg):
    pytest.importorskip("statsmodels")
    script = min((pkg / "code" / "python").glob("test_*.py"))
    code = script.read_text(encoding="utf-8")
    # The script's data inline: the first row's first number (the outcome) made far larger, so the fit moves.
    edited = re.sub(r"^(    \((?:'[^']*', )+)(-?[0-9.]+)", r"\g<1>1000\2", code, count=1, flags=re.MULTILINE)
    assert edited != code
    script.write_text(edited, encoding="utf-8", newline="\n")
    rewrite_manifest(pkg)
    p = run(pkg, bare=False)
    assert p.returncode == 1
    assert lines(p, "FAIL  python") and script.stem in "".join(lines(p, "FAIL  python"))


def test_a_damaged_log_line_is_reported_where_pandas_is_installed(pkg):
    # A log line no longer JSON: the python check must not end the run before the manifest's FAIL is printed.
    pytest.importorskip("statsmodels")
    log = pkg / "results" / "log.jsonl"
    log.write_bytes(b"X" + log.read_bytes())
    p = run(pkg, bare=False)
    assert p.returncode == 1, p.stdout + p.stderr
    assert "results/log.jsonl" in "".join(lines(p, "FAIL  manifest")) and lines(p, "FAIL  chain")
    assert "results/log.jsonl cannot be read" in "".join(lines(p, "FAIL  python"))
    assert "If a SHA-256 does not match" in p.stdout


def test_a_source_file_is_checked_against_its_pinned_hash(built, pkg, tmp_path):
    readme = (pkg / "README.md").read_text(encoding="utf-8")
    # the first raw file the README pins (the boundaries'), found in the sample's folder by its name
    name = next(ln.split("|")[2].strip() for ln in readme.splitlines() if ln.startswith("| file |"))
    found = next(f for f in built.rglob(name) if sample.study.PACKAGE not in f.parts)
    assert run(pkg, "--source", str(found)).returncode == 0
    changed = tmp_path / name
    changed.write_bytes(found.read_bytes() + b"\n")
    p = run(pkg, "--source", str(changed))
    assert p.returncode == 1
    (fail,) = lines(p, "FAIL  source")
    assert hashlib.sha256(found.read_bytes()).hexdigest() in fail
    assert hashlib.sha256(changed.read_bytes()).hexdigest() in fail
    assert "ask the authors" in p.stdout
    unknown = tmp_path / "unknown.csv"
    unknown.write_text("x\n", encoding="utf-8")
    p = run(pkg, "--source", str(unknown))
    assert p.returncode == 1 and "unknown.csv" in "".join(lines(p, "FAIL  source"))


def test_not_a_package_exits_2(tmp_path):
    shutil.copy(Path(vf.__file__).with_name("verify_package.py"), tmp_path / "verify_package.py")
    p = subprocess.run([sys.executable, "-I", "-S", str(tmp_path / "verify_package.py"), str(tmp_path / "nothing")],
                       capture_output=True, text=True, env=clean_env(), check=False)
    assert p.returncode == 2


def test_it_compares_as_runlocal_does_and_reads_as_old_python():
    import ast

    from anora.codegen import runlocal as rl
    from anora.export import verify_package as vp
    assert vp.REL == rl.REL
    assert vp._PY_N.pattern == rl._PY_N.pattern and vp._PY_TERM.pattern == rl._PY_TERM.pattern
    ast.parse(Path(vp.__file__).read_text(encoding="utf-8"), feature_version=(3, 7))


def test_the_composers_labels_go_in_and_are_checked_like_every_file(built, tmp_path):
    """paper/labels.toml (anora.paper.labels) is copied byte for byte, listed in the manifest, and a changed byte in it
    FAILs verify_package.py's manifest check as any other file's does."""
    from anora.export import package as pk
    from anora.paper import labels as lb
    root = tmp_path / "sample"
    shutil.copytree(built, root)
    shutil.rmtree(root / sample.study.PACKAGE)
    lb.write(root, {"labels": {"constant": "Intercept"}, "order": [], "omit": []})
    man = pk.manifest(root)
    assert [x for x in man["included"] if x["path"] == "paper/labels.toml"]
    out = pk.build_package(root, tmp_path / "package")
    assert (out / "paper" / "labels.toml").read_bytes() == (root / lb.PATH).read_bytes()
    assert " paper/labels.toml" in (out / "MANIFEST.sha256").read_text(encoding="utf-8")
    assert run(out).returncode == 0
    f = out / "paper" / "labels.toml"
    f.write_text(f.read_text(encoding="utf-8").replace("Intercept", "Constant"), encoding="utf-8", newline="")
    p = run(out)
    assert p.returncode == 1
    (fail,) = lines(p, "FAIL  manifest")
    assert "paper/labels.toml: changed" in fail
    # without the file nothing is listed or written
    (root / lb.PATH).unlink()
    assert not [x for x in pk.manifest(root)["included"] if x["path"] == "paper/labels.toml"]
