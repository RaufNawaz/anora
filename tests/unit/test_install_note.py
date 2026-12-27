"""docs/INSTALL.md (PLAN_1_0 A3) says where Anora's own log file is (A8), at the paths anora.applog writes it on the
two systems the alpha is for, and holds no placeholder for it."""
from __future__ import annotations

import sys
from pathlib import Path

from anora import applog
from anora.ai import settings

NOTE = (Path(__file__).resolve().parents[2] / "docs" / "INSTALL.md").read_text(encoding="utf-8")


def test_the_note_names_the_log_file_where_applog_writes_it(monkeypatch):
    monkeypatch.delenv(settings.ENV_DIR, raising=False)
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: Path("~")))
    monkeypatch.setattr(sys, "platform", "darwin")
    assert f"`{applog.path().as_posix()}`" in NOTE
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setenv("APPDATA", "%APPDATA%")
    assert "`" + applog.path().as_posix().replace("/", "\\") + "`" in NOTE
    assert "`<settings folder>/logs/anora.log`" in NOTE


def test_no_placeholder_is_left_for_the_log_file():
    assert "<!-- A8" not in NOTE
