"""Finding Stata 16-19 and Rscript (anora.external) on fake install trees in a temporary folder: macOS's
/Applications/Stata and /Applications/StataNow, MP then SE then BE; Windows' C:\\Program Files\\Stata16-Stata19 and
StataNow*, the newest first; R's folders sorted by version, not as text; ANORA_STATA and ANORA_RSCRIPT the only places
looked when set (PLAN_1_0 A7). No real Stata or R is needed."""
from __future__ import annotations

import pytest

from anora import external as ex


def exe(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("fake\n")
    return path


@pytest.fixture
def trees(tmp_path, monkeypatch):
    """Empty fake /Applications and Program Files; nothing on PATH, no variable set."""
    mac, win = tmp_path / "Applications", tmp_path / "Program Files"
    mac.mkdir()
    win.mkdir()
    monkeypatch.setattr(ex, "MAC_APPLICATIONS", mac)
    monkeypatch.setenv("ProgramFiles", str(win))
    monkeypatch.setenv("PATH", str(tmp_path / "empty"))
    monkeypatch.delenv(ex.STATA_ENV, raising=False)
    monkeypatch.delenv(ex.RSCRIPT_ENV, raising=False)
    return mac, win


def test_macos_stata_and_statanow_mp_then_se_then_be(trees):
    mac, _ = trees
    assert ex.find_stata() is None
    be = exe(mac / "Stata" / "StataBE.app" / "Contents" / "MacOS" / "stata-be")
    assert ex.find_stata() == be
    se = exe(mac / "Stata" / "StataSE.app" / "Contents" / "MacOS" / "stata-se")
    assert ex.find_stata() == se
    mp = exe(mac / "StataNow" / "StataMP.app" / "Contents" / "MacOS" / "stata-mp")
    assert ex.find_stata() == mp
    assert str(mac / "Stata" / "StataMP|SE|BE|IC.app") in ex.stata_places()


def test_windows_stata_16_to_19_and_statanow_newest_first(trees):
    _, win = trees
    s16 = exe(win / "Stata16" / "StataIC-64.exe")
    assert ex.find_stata() == s16
    s18 = exe(win / "Stata18" / "StataSE-64.exe")
    assert ex.find_stata() == s18
    exe(win / "Stata18" / "StataMP-64.exe")
    assert ex.find_stata() == win / "Stata18" / "StataMP-64.exe"          # MP before SE in one version
    now = exe(win / "StataNow19" / "StataBE-64.exe")
    assert ex.find_stata() == now                                         # 19 before 18, whatever the edition
    exe(win / "Stata9" / "StataMP-64.exe")                                # before 16: not looked for
    exe(win / "Stata20" / "StataMP-64.exe")                               # after 19 too, until it is checked
    assert ex.find_stata() == now
    assert any("Stata16" in p and "StataNow19" in p for p in ex.stata_places())


def test_anora_stata_is_the_only_place_looked_when_set(trees, tmp_path, monkeypatch):
    mac, _ = trees
    exe(mac / "Stata" / "StataMP.app" / "Contents" / "MacOS" / "stata-mp")
    monkeypatch.setenv(ex.STATA_ENV, str(tmp_path / "nowhere" / "stata-mp"))
    assert ex.find_stata() is None
    assert len(ex.stata_places()) == 1 and "set, so nothing else is looked for" in ex.stata_places()[0]
    mine = exe(tmp_path / "mine" / "stata-se")
    monkeypatch.setenv(ex.STATA_ENV, str(mine))
    assert ex.find_stata() == mine


def test_r_folders_sorted_by_version_not_as_text(trees, monkeypatch):
    _, win = trees
    monkeypatch.setattr(ex, "_is_windows", lambda: True)
    for v in ("R-4.9.0", "R-4.10.0", "R-4.2.3", "R-devel"):
        exe(win / "R" / v / "bin" / "Rscript.exe")
    assert ex.find_rscript() == win / "R" / "R-4.10.0" / "bin" / "Rscript.exe"
    assert max(["R-4.9.0", "R-4.10.0", "R-devel"], key=ex._version_key) == "R-4.10.0"


def test_anora_rscript_is_the_only_place_looked_when_set(trees, tmp_path, monkeypatch):
    _, win = trees
    monkeypatch.setattr(ex, "_is_windows", lambda: True)
    exe(win / "R" / "R-4.4.1" / "bin" / "Rscript.exe")
    monkeypatch.setenv(ex.RSCRIPT_ENV, str(tmp_path / "no-rscript"))
    assert ex.find_rscript() is None
    assert "set, so nothing else is looked for" in ex.rscript_places()[0]
