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


@pytest.fixture(autouse=True, scope="session")
def _launch_token_is_one():
    """Every server a test makes takes each request as holding its launch's cookie (anora.server.token.Session.holds,
    which the one-time link gives a browser), so a test's X-Anora: 1 is what its page would send, with the cookie its
    page would carry; tests/unit/test_launch_token.py puts the real check back and checks it. For the whole session, so
    a module's fixture that makes a server has it too."""
    try:
        from anora.server import token
    except ImportError:          # no server extra installed: no server is made
        yield
        return
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(token.Session, "holds", lambda self, cookie, port: True)
        yield


@pytest.fixture(autouse=True)
def _no_keychain():
    """No test reads or writes the person's own keychain (the AI's key, anora.ai.settings): each starts with keyring's
    "no backend", as on headless Linux; tests/unit/test_ai_keychain.py sets an in-memory one."""
    try:
        import keyring
        from keyring.backends import fail
    except ImportError:          # keyring not installed: ai.json holds the key, as with no backend
        yield
        return
    was = keyring.get_keyring()
    keyring.set_keyring(fail.Keyring())
    yield
    keyring.set_keyring(was)
