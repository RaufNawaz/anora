"""The export of the workbench (docs/SPEC_WORKBENCH.md section 7 B): code/ goes out as workbench/, each main file's
table at build/code/ (the path it loads), the README names the main file, and the manifest lists all of it."""
from __future__ import annotations

import subprocess
import sys

import pandas as pd
import pytest
import synthetic_project as sp
from test_server_analysis import make

from anora import project as proj
from anora.export import build_package
from anora.export.verify import check_files
from anora.workbench import conjecture, files, set_language
from anora.workbench import variables as wv
from anora.workbench.run import run_file

FINE = sp.FINE_KEY


@pytest.fixture
def root(tmp_path):
    r = make(tmp_path / "p")
    (r / "recipes" / "census.toml").unlink()        # no level: anora.graph cannot read it (as test_workbench_run)
    return r


def test_code_and_the_main_files_table_go_out_and_the_main_file_runs_there(root, tmp_path):
    set_language(root, "python")
    gap = "code/gap.py"
    files.create(root, gap, FINE)
    t = files.read(root, gap)
    files.write(root, gap, t["text"] + 'd["gap"] = d["welfare"] - d["lights"]\n', t["sha256"])
    made = run_file(root, gap)
    wv.keep(root, made, [{"name": "gap", "label": "Welfare less lights"}])
    conjecture.add_to_main(root, gap, write=True)
    main = f"main_{FINE}.py"

    out = build_package(root, tmp_path / "pkg")
    assert (out / "workbench" / "gap.py").read_bytes() == (root / gap).read_bytes()
    table = pd.read_csv(out / "build" / "code" / f"main_{FINE}.csv", dtype=str, keep_default_na=False)
    assert len(table) == 36 and (table["name"] == "").all() != proj.load(root).redistributable
    readme = (out / "README.md").read_text(encoding="utf-8")
    assert f"| workbench/{main} | a main file" in readme and "made by the code file workbench/" in readme
    assert check_files(out)["result"] == "PASS"

    # Run from the package's top folder, the main file makes gap again from the shipped table alone.
    # (the file carries no save lines, which run_file adds at run time, so the test saves d itself)
    save = f"import runpy; runpy.run_path('workbench/{main}')['d'].to_csv('gap.csv', index=False)"
    run = subprocess.run([sys.executable, "-c", save], check=False, cwd=out, capture_output=True, text=True, timeout=120)
    assert run.returncode == 0, run.stderr
    got = pd.read_csv(out / "gap.csv", dtype={"id": str}).set_index("id")["gap"]
    want = pd.read_csv(root / "build/code/runs" / f"{made['id']}.csv", dtype={"id": str}).set_index("id")["gap"]
    assert got.equals(want)
