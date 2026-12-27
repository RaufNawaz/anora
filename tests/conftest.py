import sys
from pathlib import Path

import pytest

# Make `import goldens` work from every test file.
HERE = Path(__file__).resolve().parent
for p in (HERE, HERE / "parity"):
    sys.path.insert(0, str(p))


@pytest.fixture(scope="session", autouse=True)
def _own_settings_folder_for_the_session(tmp_path_factory):
    """No test, nor a module's fixture, reads or writes the person's own settings (ai.json, user.json's initials)."""
    with pytest.MonkeyPatch.context() as mp:
        mp.setenv("ANORA_SETTINGS_DIR", str(tmp_path_factory.mktemp("anora-settings")))
        yield


@pytest.fixture(autouse=True)
def _own_settings_folder(tmp_path, monkeypatch):
    """Each test an empty settings folder of its own, so what one test writes there no other reads."""
    monkeypatch.setenv("ANORA_SETTINGS_DIR", str(tmp_path / "anora-settings"))


@pytest.fixture(autouse=True)
def _launch_token_is_one(monkeypatch):
    """Every server a test makes takes "1" as its launch's token (anora.server.token.new; a real one is 43 random
    characters, so never "1"), so a test's X-Anora: 1 is what its page would send; tests/unit/test_launch_token.py
    puts the real one back and checks it."""
    try:
        from anora.server import token
    except ImportError:          # no server extra installed: no server is made
        return
    monkeypatch.setattr(token, "new", lambda: "1")
