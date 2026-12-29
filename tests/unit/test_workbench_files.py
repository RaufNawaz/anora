"""anora.workbench.files and the [code] language (docs/PLAN_WORKBENCH_CONTRACT.md): what the editor lists, reads and
writes, every path kept inside the project folder, only code/ changed; the language written into anora.toml without
touching its other lines."""
from __future__ import annotations

import os
import shutil
import tomllib

import pytest
from test_server_analysis import make

from anora import workbench as wb
from anora.workbench import Conflict, NotFound, WorkbenchError, files


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    return make(tmp_path_factory.mktemp("wbf") / "p")


@pytest.fixture
def root(built, tmp_path):
    r = tmp_path / "p"
    shutil.copytree(built, r)
    (r / "code" / "notes").mkdir(parents=True)
    (r / "code" / "notes" / "a.md").write_bytes(b"# notes\n")
    (r / "analyses" / "units").mkdir(parents=True)
    (r / "analyses" / "units" / "x-1.json").write_text("{}", encoding="utf-8")
    (r / "raw.csv").write_text("id,welfare\nD00,1\n", encoding="utf-8")
    (r / "checks").mkdir()
    (r / "checks" / "frame.csv").write_text("check\n", encoding="utf-8")
    (r / ".git").mkdir()
    (r / ".git" / "config").write_text("x", encoding="utf-8")
    return r


def test_the_tree_lists_text_files_but_not_build_data_or_per_unit_values(root):
    t = {e["path"]: e for e in files.tree(root)}
    assert {"anora.toml", "recipes/welfare.toml", "code/notes/a.md", "checks/frame.csv"} <= set(t)
    assert t["code/notes/a.md"] == {"path": "code/notes/a.md", "kind": "file", "writable": True, "size": 8}
    assert t["code"]["kind"] == "dir" and t["code/notes"]["writable"] is True and t["recipes"]["writable"] is False
    assert t["recipes/welfare.toml"]["writable"] is False
    assert not [p for p in t if p.startswith(("build", ".git", "analyses/units")) or p == "raw.csv"]


def test_read_and_write_keep_inside_the_folder_and_change_only_code(root):
    r = files.read(root, "anora.toml")
    assert r["writable"] is False and r["unit"] is None and r["text"].startswith("# Anora project")
    for bad in ("../x.do", "/etc/passwd", "C:/x.do", "code/../anora.toml", "code\\a.do", "code//a.do", ""):
        with pytest.raises(WorkbenchError):
            files.read(root, bad)
    for bad in ("raw.csv", "build/layers/welfare.parquet", "analyses/units/x-1.json"):
        with pytest.raises(WorkbenchError):
            files.read(root, bad)
    with pytest.raises(NotFound):
        files.read(root, "code/none.do")
    for bad in ("anora.toml", "recipes/x.do", "code", "code/x.parquet"):
        with pytest.raises(WorkbenchError):
            files.write(root, bad, "x", None)
    w = files.write(root, "code/sub/b.py", "x = 1\r\n", None)       # bytes kept as given: CRLF stays
    assert files.read(root, "code/sub/b.py")["sha256"] == w["sha256"]
    assert (root / "code" / "sub" / "b.py").read_bytes() == b"x = 1\r\n"
    with pytest.raises(Conflict):
        files.write(root, "code/sub/b.py", "x = 2\n", base_sha256="0" * 64)
    assert files.write(root, "code/sub/b.py", "x = 2\n", base_sha256=w["sha256"])["sha256"] != w["sha256"]


def test_another_spelling_of_a_hidden_file_is_refused_too(root):
    # Windows and macOS map these to analyses/units/x-1.json and build/...: the check is on the path on disk.
    (root / "build" / "code" / "runs").mkdir(parents=True, exist_ok=True)
    (root / "build" / "code" / "runs" / "abc.json").write_text("{}", encoding="utf-8")
    for bad in ("Analyses/units/x-1.json", "analyses/Units/x-1.json", "analyses./units/x-1.json",
                "Build/code/runs/abc.json", "build./code/runs/abc.json"):
        with pytest.raises(WorkbenchError):
            files.read(root, bad)


def test_a_link_out_of_the_folder_is_refused(root, tmp_path):
    outside = tmp_path / "secret.md"
    outside.write_text("secret", encoding="utf-8")
    try:
        os.symlink(outside, root / "code" / "link.md")
    except OSError:
        pytest.skip("this system does not let a test make a symbolic link")
    with pytest.raises(WorkbenchError, match="outside"):
        files.read(root, "code/link.md")
    assert "code/link.md" not in {e["path"] for e in files.tree(root)}


def test_the_language_create_rename_and_delete(root):
    toml = root / "anora.toml"
    toml.write_text(toml.read_text(encoding="utf-8") + '\n[analysis]\nfragility_unit = "x"\n', encoding="utf-8")
    assert wb.language(root) is None and wb.state(root)["language"] is None
    with pytest.raises(WorkbenchError, match="choose the project's code language"):
        files.create(root, "code/a.do", "province_or_territory")
    with pytest.raises(WorkbenchError):
        wb.set_language(root, "julia")
    wb.set_language(root, "r")
    wb.set_language(root, "stata")
    data = tomllib.loads(toml.read_text(encoding="utf-8"))
    assert data["code"] == {"language": "stata"} and data["analysis"] == {"fragility_unit": "x"}
    st = wb.state(root)
    assert st["language"] == "stata" and st["ext"] == ".do" and "python" in st["available"]
    assert [u["key"] for u in st["units"]][1:] == ["first_level_administrative_sub", "province_or_territory"]
    assert st["units"][2] == {"key": "province_or_territory", "name": "province or territory",
                              "plural": "provinces or territories", "main": "code/main_province_or_territory.do",
                              "main_exists": False}
    with pytest.raises(WorkbenchError, match="ends in .do"):
        files.create(root, "code/a.R", "province_or_territory")
    with pytest.raises(WorkbenchError, match="no unit level"):
        files.create(root, "code/a.do", "nowhere")
    f = files.create(root, "code/main_province_or_territory.do", "province_or_territory")
    assert f["unit"] == "province_or_territory" and "import delimited" in f["text"]
    assert "build/code/main_province_or_territory.csv" in f["text"] and "stringcols(1 2)" in f["text"]
    assert wb.state(root)["units"][2]["main_exists"] is True
    assert files.create(root, "code/notes/b.md", None)["text"] == ""
    with pytest.raises(Conflict):
        files.create(root, "code/notes/b.md", None)
    assert files.rename(root, "code/notes/b.md", "code/notes/c.md") == {"path": "code/notes/c.md"}
    with pytest.raises(Conflict):
        files.rename(root, "code/notes/a.md", "code/notes/c.md")
    files.delete(root, "code/notes/c.md")
    with pytest.raises(NotFound):
        files.delete(root, "code/notes/c.md")
