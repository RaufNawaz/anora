"""The AI's settings (anora.ai.settings): kept in the user's settings folder, the key from that file or from the
provider's environment variable, never shown back, the file readable by its owner only where the system allows."""
from __future__ import annotations

import os
import stat
import sys

import pytest

from anora.ai import settings as st


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv(st.ENV_DIR, str(tmp_path / "settings"))
    for v in st.ENV_KEYS.values():
        monkeypatch.delenv(v, raising=False)
    return tmp_path / "settings"


def test_nothing_until_connected(home):
    assert st.load() is None and st.public(None) is None


def test_save_load_forget(home):
    cfg = st.save("anthropic", "some-model", None, "sk-secret")
    assert cfg["base_url"] == st.DEFAULT_URL["anthropic"] and st.load()["key"] == "sk-secret"
    pub = st.public(st.load())
    assert "sk-secret" not in repr(pub) and pub["key_from"] == "file" and pub["model"] == "some-model"
    assert (home / st.FILE).is_file()
    if sys.platform != "win32":                  # Windows: the user's own AppData folder is already private
        assert stat.S_IMODE(os.stat(home / st.FILE).st_mode) == 0o600
    st.forget()
    assert st.load() is None and not (home / st.FILE).exists()


def test_key_from_the_environment(home, monkeypatch):
    st.save("openai", "m", "http://localhost:11434/v1", None)
    assert st.load()["key"] is None and st.public(st.load())["key_from"] is None
    monkeypatch.setenv("OPENAI_API_KEY", "env-key")
    assert st.load()["key"] == "env-key" and st.public(st.load())["key_from"] == "environment"
    assert "env-key" not in (home / st.FILE).read_text(encoding="utf-8")


def test_a_new_provider_asks_for_the_notice_again(home):
    cfg = st.save("anthropic", "m", None, "k")
    assert st.public(cfg)["noticed"] is False
    st.acknowledge()
    assert st.public(st.load())["noticed"] is True
    st.save("anthropic", "other-model", None, None)           # same provider: the key and notice stay
    assert st.load()["key"] == "k" and st.public(st.load())["noticed"] is True
    st.save("openai", "m", None, "k2")
    assert st.public(st.load())["noticed"] is False


@pytest.mark.parametrize("args", [("nope", "m", None, "k"), ("openai", "", None, "k"), ("openai", "m", "ftp://x", "k"),
                                  ("openai", "m", None, "a\nb")])
def test_refused(home, args):
    with pytest.raises(ValueError):
        st.save(*args)


def test_never_inside_a_project(home, tmp_path, monkeypatch):
    (tmp_path / "p").mkdir()
    assert st.inside(tmp_path / "p") is False
    monkeypatch.setenv(st.ENV_DIR, str(tmp_path / "p" / "cfg"))
    assert st.inside(tmp_path / "p") is True
