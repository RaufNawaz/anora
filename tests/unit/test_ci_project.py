"""tools/ci/make_ci_project.py, the project CI's browser job opens until `anora demo` exists (PLAN_1_0 F2):
Testland of tests/synthetic_project.py (36 one-degree districts D<c><r> in three provinces P0-P2) built
offline through the real `anora new --provider local`, `frame build` and `data add`, so the checks, the
display files and the recipes are the ones a person's project has; its datasets carry the synthetic values."""
from __future__ import annotations

import importlib.util
import socket
from pathlib import Path

import pandas as pd
import pytest

from anora import project as proj
from anora.frame.io import read_frame

REPO = Path(__file__).resolve().parents[2]


def _tool():
    spec = importlib.util.spec_from_file_location("make_ci_project", REPO / "tools" / "ci" / "make_ci_project.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    folder = tmp_path_factory.mktemp("ci") / "proj"
    real = socket.socket

    def refuse(*a, **k):
        raise AssertionError("the CI project must be built without the network")
    socket.socket = refuse
    try:
        code = _tool().main([str(folder)])
    finally:
        socket.socket = real
    return folder, code


def test_builds_testland_offline(built):
    folder, code = built
    assert code == 0
    p = proj.load(folder)
    assert (p.country, p.country_name, p.provider) == ("XXX", "Testland", "local")
    f = read_frame(folder / "build" / "frame")
    counts = f.units.groupby("level").size().to_dict()
    assert counts == {0: 1, 1: 3, 2: 36}
    assert 1_000 <= len(f.grid) <= 1_600
    assert sorted(f.units.loc[f.units.level == 2, "unit_id"]) == sorted(f"D{c}{r}" for c in range(6) for r in range(6))


def test_every_check_passes_and_the_datasets_match(built):
    folder, _ = built
    assert set(pd.read_csv(folder / "checks" / "frame.csv")["result"]) <= {"pass", "warn"}
    for key in ("shrines", "welfare", "census", "cases"):
        assert set(pd.read_csv(folder / "checks" / f"{key}.csv")["result"]) <= {"pass", "warn"}
        assert (folder / "recipes" / f"{key}.toml").is_file()
        layer = pd.read_parquet(folder / "build" / "layers" / f"{key}.parquet")
        assert len(layer) == 36


def test_refuses_an_existing_folder(built, capsys):
    folder, _ = built
    assert _tool().main([str(folder)]) == 2
    assert "already exists" in capsys.readouterr().err
