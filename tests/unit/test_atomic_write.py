"""Project writes are whole or not at all (PLAN_1_0's alpha gate: no open bug loses or rewrites project data): a
write that fails partway (a full disk, a failed fsync or rename, an exception) leaves the old file byte for byte, and
no temporary file beside it; LF endings, the file's mode and a symbolic link are kept; a temporary file left by a
crash is not listed in the Code view and is ignored by git."""
from __future__ import annotations

import errno
import io
import os
import shutil
import stat
import subprocess
import sys

import pytest
from test_project import bset

from anora import project as proj
from anora.analysis import merge
from anora.workbench import Conflict, files

OLD_CODE = b"x = 1\n# a person's own script, typed by hand\n" * 50


@pytest.fixture
def p(tmp_path):
    return proj.create(tmp_path / "p", bset())


@pytest.fixture
def code(tmp_path):
    root = tmp_path / "c"
    (root / "code").mkdir(parents=True)
    (root / "code" / "a.py").write_bytes(OLD_CODE)
    return root


def _full_disk(monkeypatch, binary_only=False):
    """io.open (behind Path.open, Path.write_bytes and os.fdopen) gives files whose write writes half and then
    raises ENOSPC, as a full disk does; with binary_only, only files opened in binary mode."""
    real = io.open

    class Half:
        def __init__(self, f):
            self.f = f

        def write(self, data):
            self.f.write(data[:len(data) // 2])
            self.f.flush()
            raise OSError(errno.ENOSPC, "No space left on device")

        def __getattr__(self, name):
            return getattr(self.f, name)

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            self.f.close()

    def opener(file, mode="r", *a, **k):
        f = real(file, mode, *a, **k)
        return Half(f) if any(c in mode for c in "wa") and (not binary_only or "b" in mode) else f

    monkeypatch.setattr(io, "open", opener)


def _raises(name, err):
    """A replacement for os.<name> that raises err."""
    def boom(*a, **k):
        raise err
    return name, boom


FAILURES = {
    "full disk": _full_disk,
    "fsync": lambda m: m.setattr(os, *_raises("fsync", OSError(errno.EIO, "Input/output error"))),
    "fsync ENOSPC": lambda m: m.setattr(os, *_raises("fsync", OSError(errno.ENOSPC, "No space left on device"))),
    "replace": lambda m: m.setattr(os, *_raises("replace", OSError(errno.EXDEV, "Invalid cross-device link"))),
    "interrupt": lambda m: m.setattr(os, *_raises("fsync", KeyboardInterrupt())),
}


def _listing(folder):
    return sorted(str(f.relative_to(folder)) for f in folder.rglob("*"))


@pytest.mark.parametrize("how", FAILURES)
def test_a_failed_save_leaves_anora_toml_whole(p, monkeypatch, how):
    old, before = p.toml_path.read_bytes(), _listing(p.folder)
    p.country_name = "Changed " * 1000
    FAILURES[how](monkeypatch)
    with pytest.raises((OSError, KeyboardInterrupt)):
        p.save()
    monkeypatch.undo()
    assert p.toml_path.read_bytes() == old
    assert _listing(p.folder) == before


@pytest.mark.parametrize("how", FAILURES)
def test_a_failed_write_leaves_the_code_file_whole(code, monkeypatch, how):
    before = _listing(code)
    FAILURES[how](monkeypatch)
    with pytest.raises((OSError, KeyboardInterrupt)):
        files.write(code, "code/a.py", "y = 2\n" * 5000, files.sha256(OLD_CODE))
    monkeypatch.undo()
    assert (code / "code" / "a.py").read_bytes() == OLD_CODE
    assert _listing(code) == before


def test_other_user_files_survive_a_full_disk(p, monkeypatch):
    sources, attrs = p.sources_path.read_bytes(), (p.folder / ".gitattributes").read_bytes()
    toml1 = p.toml_path.read_bytes()
    assert b"format_version = 1\n" in toml1                           # a new project: raise_format would change it
    before = _listing(p.folder)
    _full_disk(monkeypatch)
    with pytest.raises(OSError):
        proj.write_sources(p, proj.read_sources(p) * 50)
    with pytest.raises(OSError):
        merge.raise_format(p.folder)
    monkeypatch.undo()
    assert p.sources_path.read_bytes() == sources and p.toml_path.read_bytes() == toml1
    assert (p.folder / ".gitattributes").read_bytes() == attrs
    assert _listing(p.folder) == before


def test_text_keeps_lf_and_the_return_values(tmp_path):
    f = tmp_path / "sub" / "a.txt"
    assert proj.write_text(f, "a\nb\r\nc") == f                      # the folder made; the text as given, no CRLF added
    assert f.read_bytes() == b"a\nb\r\nc"
    assert proj.write_text(str(f), "ā\n") == f and f.read_bytes() == "ā\n".encode()
    assert proj.write_bytes(f, b"\x00\x01") == f and f.read_bytes() == b"\x00\x01"
    assert sorted(os.listdir(f.parent)) == ["a.txt"]


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX mode bits")
def test_the_mode_is_kept_and_a_new_file_gets_the_usual_one(tmp_path):
    f = tmp_path / "a.toml"
    f.write_text("old\n")
    os.chmod(f, 0o640)
    proj.write_text(f, "new\n")
    assert stat.S_IMODE(f.stat().st_mode) == 0o640 and f.read_text() == "new\n"
    ref = tmp_path / "ref"
    ref.write_text("")                                                 # what open() gives under this umask
    proj.write_text(tmp_path / "b.toml", "x\n")
    assert stat.S_IMODE((tmp_path / "b.toml").stat().st_mode) == stat.S_IMODE(ref.stat().st_mode)


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX permissions")
def test_a_read_only_file_is_still_refused(tmp_path, monkeypatch):
    f = tmp_path / "a.toml"
    f.write_text("old\n")
    os.chmod(f, 0o444)
    if os.geteuid() == 0:                                              # root may write it: say what a person is told
        monkeypatch.setattr(os, "access", lambda path, how: False)
    with pytest.raises(PermissionError):
        proj.write_text(f, "new\n")
    assert f.read_text() == "old\n" and os.listdir(tmp_path) == ["a.toml"]


@pytest.mark.skipif(sys.platform == "win32", reason="symbolic links need a privilege on Windows")
def test_a_symlinked_file_keeps_its_link(tmp_path, code):
    real = tmp_path / "elsewhere" / "anora.toml"
    real.parent.mkdir()
    real.write_text("old\n")
    link = tmp_path / "link.toml"
    link.symlink_to(real)
    proj.write_text(link, "new\n")
    assert link.is_symlink() and os.readlink(link) == str(real) and real.read_text() == "new\n"
    assert sorted(os.listdir(tmp_path / "elsewhere")) == ["anora.toml"]
    (code / "code" / "b.py").write_bytes(b"old\n")
    (code / "code" / "l.py").symlink_to("b.py")                       # a link inside code/, relative
    files.write(code, "code/l.py", "new\n", files.sha256(b"old\n"))
    assert (code / "code" / "l.py").is_symlink() and (code / "code" / "b.py").read_bytes() == b"new\n"


def test_the_base_sha256_conflict_still_fires(code):
    with pytest.raises(Conflict):
        files.write(code, "code/a.py", "z\n", base_sha256="0" * 64)
    assert (code / "code" / "a.py").read_bytes() == OLD_CODE
    w = files.write(code, "code/a.py", "z\n", base_sha256=files.sha256(OLD_CODE))
    assert w == {"path": "code/a.py", "sha256": files.sha256(b"z\n")}


def test_windows_retries_a_held_file_then_gives_up(tmp_path, monkeypatch):
    f = tmp_path / "a.toml"
    f.write_text("old\n")
    real, calls = os.replace, []

    def held(a, b):
        calls.append(b)
        if len(calls) < 3:
            raise PermissionError(errno.EACCES, "held by another process")
        real(a, b)

    monkeypatch.setattr(proj, "_WINDOWS", True)
    monkeypatch.setattr(proj.time, "sleep", lambda s: None)
    monkeypatch.setattr(os, "replace", held)
    proj.write_text(f, "new\n")
    assert len(calls) == 3 and f.read_text() == "new\n" and os.listdir(tmp_path) == ["a.toml"]
    monkeypatch.setattr(os, "replace", _raises("replace", PermissionError(errno.EACCES, "held"))[1])
    with pytest.raises(PermissionError):
        proj.write_text(f, "newer\n")
    assert f.read_text() == "new\n" and os.listdir(tmp_path) == ["a.toml"]
    calls.clear()
    monkeypatch.setattr(proj, "_WINDOWS", False)                      # elsewhere a PermissionError is not retried
    monkeypatch.setattr(os, "replace", held)
    with pytest.raises(PermissionError):
        proj.write_text(f, "newer\n")
    assert len(calls) == 1 and f.read_text() == "new\n"


def test_a_temporary_file_left_by_a_crash_is_not_listed_nor_tracked(p, code):
    for root, name in ((code / "code", "a.py"), (p.folder, "anora.toml")):
        (root / f".{name}.1a2b3c4d{proj.TMP_SUFFIX}").write_bytes(b"half")
    assert [e["path"] for e in files.tree(code) if e["kind"] == "file"] == ["code/a.py"]
    with pytest.raises(Exception, match="not opened"):
        files.read(code, f"code/.a.py.1a2b3c4d{proj.TMP_SUFFIX}")
    assert f".anora.toml.1a2b3c4d{proj.TMP_SUFFIX}" not in [e["path"] for e in files.tree(p.folder)]
    if shutil.which("git") is None:
        pytest.skip("git is not installed")
    subprocess.run(["git", "init", "-q"], cwd=p.folder, check=True)
    out = subprocess.run(["git", "status", "--porcelain", "--untracked-files=all"], cwd=p.folder, check=True,
                         capture_output=True, text=True).stdout
    assert "anora.toml" in out and proj.TMP_SUFFIX not in out


def test_the_log_is_started_and_upgraded_whole(p, monkeypatch):
    from anora.analysis import log as lg
    path = p.folder / lg.LOG
    _full_disk(monkeypatch)
    with pytest.raises(OSError):
        lg.begin(p.folder)
    monkeypatch.undo()
    assert not path.exists() and _listing(path.parent) == []           # absent, so starting again works
    assert lg.begin(p.folder) == path and lg.log_format(p.folder) == 2
    v1 = b'{"id":1,"ts":"2026-12-01T00:00:00.000Z","spec":{}}\n{"id":2,"ts":"2026-12-01T00:01:00.000Z","cleared":true}\n'
    path.write_bytes(v1)
    assert lg.log_format(p.folder) == 1
    FAILURES["fsync"](monkeypatch)
    with pytest.raises(OSError):
        lg.upgrade(p.folder)
    monkeypatch.undo()
    assert path.read_bytes() == v1 and sorted(os.listdir(path.parent)) == ["log.jsonl", "log.v1.jsonl"]
    assert lg.upgrade(p.folder)["upgraded"] is True and lg.log_format(p.folder) == 2


def test_the_match_verdicts_survive_a_full_disk(p, monkeypatch):
    from anora.ingest import recipe as rc
    rows = [{"source_key": f"K{i:03d}", "source_parent": "East", "unit_id": f"D{i}", "unit_name": f"Unit {i}",
             "how": "confirmed", "decided": "2026-12-01T00:00:00+00:00", "by": "someone"} for i in range(200)]
    path = rc.write_matches(p, "survey", rows)
    old, before = path.read_bytes(), _listing(p.folder)
    _full_disk(monkeypatch)
    with pytest.raises(OSError):
        rc.write_matches(p, "survey", [*rows, {**rows[0], "source_key": "NEW"}])
    monkeypatch.undo()
    assert path.read_bytes() == old and _listing(p.folder) == before   # a person's verdicts, which nothing rebuilds
    assert len(rc.read_matches(p, "survey")) == 200


@pytest.mark.skipif(not hasattr(os, "mkfifo"), reason="no FIFOs here")
def test_a_fifo_is_written_in_place(tmp_path):
    import threading
    fifo, got = tmp_path / "fifo", []
    os.mkfifo(fifo)
    reader = threading.Thread(target=lambda: got.append(fifo.read_bytes()), daemon=True)
    reader.start()
    proj.write_text(fifo, "hello\n")
    reader.join(5)
    assert got == [b"hello\n"] and stat.S_ISFIFO(os.stat(fifo).st_mode)
    assert _listing(tmp_path) == ["fifo"]


def test_a_device_is_written_in_place(tmp_path):
    dev = tmp_path / "null"
    try:
        os.mknod(dev, stat.S_IFCHR | 0o666, os.makedev(1, 3))          # the device /dev/null is
    except (AttributeError, OSError):
        pytest.skip("cannot make a device node here")
    proj.write_text(dev, "gone\n")
    proj.write_bytes(dev, b"gone\n")
    assert stat.S_ISCHR(os.stat(dev).st_mode) and _listing(tmp_path) == ["null"]


@pytest.mark.skipif(not os.path.exists("/dev/stdout"), reason="no /dev/stdout here")
def test_dev_stdout_into_a_pipe_is_written(tmp_path):
    code = "from anora import project as proj; proj.write_text('/dev/stdout', 'through the pipe\\n')"
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, check=False)
    assert out.returncode == 0, out.stderr.decode()
    assert out.stdout == b"through the pipe\n"


@pytest.mark.skipif(not hasattr(os, "mkfifo"), reason="no FIFOs here")
def test_an_error_writing_a_fifo_is_raised(tmp_path):
    import threading
    fifo = tmp_path / "fifo"
    os.mkfifo(fifo)
    threading.Thread(target=fifo.read_bytes, daemon=True).start()
    with pytest.raises(ValueError, match="the caller's"), proj.atomic(fifo) as f:
        f.write("x")
        raise ValueError("the caller's")


# The other files a person keeps or a package carries (PLAN_1_0 0.1 Alpha gate, "no data-loss bug"): each writer under
# a full disk leaves the old file byte for byte and no temporary file.

def _kept(path, old: bytes, write, binary_only=False, raises=OSError):
    """write() under a full disk raises (or returns, when raises is None) and leaves path as old, and its folder as
    it was. Returns what write returned."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(old)
    before = _listing(path.parent)
    with pytest.MonkeyPatch.context() as m:
        _full_disk(m, binary_only)
        if raises is None:
            got = write()
        else:
            with pytest.raises(raises):
                write()
            got = None
    assert path.read_bytes() == old
    assert _listing(path.parent) == before
    return got


def test_a_saved_run_survives_a_full_disk(p, monkeypatch):
    from anora.analysis import jobs
    from anora.codegen import runlocal

    def fails(*a, **k):
        raise runlocal.RunError("python: exit code 1", "Traceback\n" * 500)
    monkeypatch.setattr(runlocal, "run_python", fails)
    path = p.folder / jobs.RUNS / "sample-1_python.json"
    _kept(path, b'{"id": "sample-1", "ok": true}\n' * 20,
          lambda: jobs.run_local(p.folder, None, {"id": "sample-1", "spec": {}}, "python"))


def test_the_crosswalk_rows_survive_a_full_disk(tmp_path):
    from anora.ingest import crosswalk as cw
    rows = [{"old_id": f"O{i}", "old_name": f"Old {i}", "unit_id": f"D{i}", "unit_name": f"Unit {i}", "level": 2,
             "share_of_old": 1 / 3, "share_of_new": 0.5, "kind": "split"} for i in range(200)]
    path = tmp_path / "crosswalks" / "old.tsv"
    cw._write_rows(path, rows)
    old = path.read_bytes()
    assert old.startswith(b"old_id\told_name\t") and b"0.333333333333\t" in old and b"\r" not in old
    _kept(path, old, lambda: cw._write_rows(path, rows[:10]))


def test_the_checks_survive_a_full_disk(p):
    from anora.frame import checks
    rows = [{"check": f"c{i}", "measured": "1.0", "reference": "below 2", "result": checks.PASS,
             "detail": "a, b\nc" if i % 2 else None} for i in range(100)]
    path = checks.write_checks(rows, p.checks_path)
    old = path.read_bytes()
    assert old.startswith(b"check,measured,reference,result,detail\n") and b'"a, b\nc"' in old and b"\r\n" not in old
    assert checks.read_checks(path) == [{**r, "detail": r["detail"] or ""} for r in rows]
    _kept(path, old, lambda: checks.write_checks(rows[:3], path))


def test_the_merge_driver_leaves_ours_whole_on_a_full_disk(tmp_path, capsys):
    from test_log_merge import add

    from anora.analysis import log as lg
    base, ours, theirs = (tmp_path / n for n in ("base", "ours", "theirs"))
    add(base, "sample", 2)
    shutil.copytree(base, ours)
    shutil.copytree(base, theirs)
    add(ours, "rn", 30)
    add(theirs, "sk", 30)
    path = ours / lg.LOG
    code = _kept(path, path.read_bytes(), lambda: merge.driver(str(base / lg.LOG), str(path), str(theirs / lg.LOG)),
                 raises=None)
    assert code == 1                                   # git's "not merged": it reports a conflict
    err = capsys.readouterr().err.strip()
    assert err.startswith("anora: the analysis log was not merged: ") and "No space left on device" in err
    assert merge.driver(str(base / lg.LOG), str(path), str(theirs / lg.LOG)) == 0    # and with room, written
    assert len(lg.read_log(ours)) == 62


def test_the_appendix_docx_survives_a_full_disk(tmp_path, monkeypatch):
    from anora import paper
    for mod in (paper.appendix, paper.methods, paper.numbers):
        monkeypatch.setattr(mod, "render", lambda pp, fmt, *a, **k: b"PK new" * 1000 if fmt == "docx" else "text\n")
    monkeypatch.setattr(paper, "read_plan", lambda root: None)
    pp = type("Pp", (), {"root": tmp_path})()
    for name in paper.FILES:                           # the text files, written (atomically) before the .docx
        proj.write_text(tmp_path / "paper" / name, "text\n")
    _kept(tmp_path / "paper" / "appendix.docx", b"PK old" * 1000, lambda: paper.write_all(pp, tmp_path / "paper"),
          binary_only=True)


def test_a_docx_written_with_out_survives_a_full_disk(p, monkeypatch):
    from anora import cli, paper
    monkeypatch.setattr(paper, "load", lambda folder: None)
    monkeypatch.setattr(paper.appendix, "render", lambda pp, fmt, **k: b"PK new" * 1000)
    out = p.folder.parent / "out" / "appendix.docx"
    _kept(out, b"PK old" * 1000, binary_only=True,
          write=lambda: cli.main(["paper", "appendix", "--format", "docx", "--out", str(out), "--project",
                                  str(p.folder)]))


def test_the_problem_report_survives_a_full_disk(tmp_path, monkeypatch):
    from anora import report
    monkeypatch.setattr(report, "build", lambda folder: "# Anora problem report\n" * 500)
    out = tmp_path / "report.md"
    _kept(out, b"the report I attached last week\n", lambda: report.cli(str(tmp_path), out, say=lambda m: None))
    assert report.cli(str(tmp_path), out, say=lambda m: None) == 0
    assert out.read_bytes() == b"# Anora problem report\n" * 500


def test_a_runs_units_and_a_curve_survive_a_full_disk(p):
    from types import SimpleNamespace

    from anora.analysis import log as lg
    from anora.analysis import more
    ctx = SimpleNamespace(tables={"district": SimpleNamespace(ids=[f"D{i}" for i in range(300)])})
    hidden = {"idx": list(range(300)), "y": [1.5] * 300, "fitted": [1.0] * 300, "resid": [0.5] * 300}
    lg.write_units(p.folder, "sample-1", ctx, "district", hidden)
    path = lg.units_path(p.folder, "sample-1")
    old = path.read_bytes()
    assert old.startswith(b'{"id":"sample-1","unit":"district","ids":["D0",') and old.endswith(b"]}\n")
    _kept(path, old, lambda: lg.write_units(p.folder, "sample-1", ctx, "district", {**hidden, "y": [2.5] * 300}))
    c = {"id": "sample-1", "items": [{"rank": k, "b": 0.25, "note": "ā"} for k in range(300)]}
    path = more.save_curve(p.folder, c)
    old = path.read_bytes()
    assert old.startswith('{"id":"sample-1","items":[{"rank":0,"b":0.25,"note":"ā"}'.encode()) and old.endswith(b"]}\n")
    _kept(path, old, lambda: more.save_curve(p.folder, {**c, "items": c["items"][:5]}))
    assert more.read_curve(p.folder, "sample-1") == c
