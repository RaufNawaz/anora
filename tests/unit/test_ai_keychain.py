"""The AI's key in the OS keychain (PLAN_1_0 0.4 KEYCHAIN; SPEC_WORKBENCH Call 17, replacing Call 10): through the
`keyring` package, service "anora"; ai.json keeps the key only when no keychain backend exists (headless Linux); a key
an older Anora left in ai.json moves into the keychain once, its file copy removed after the keychain's read-back
matches. Run on an in-memory backend: the real macOS Keychain and Windows Credential Manager cannot be reached here."""
from __future__ import annotations

import json

import pytest

keyring = pytest.importorskip("keyring")
from keyring.backend import KeyringBackend
from keyring.errors import PasswordDeleteError, PasswordSetError

from anora.ai import settings as st


class Memory(KeyringBackend):
    """A keychain in a dict, counting its writes."""
    priority = 1

    def __init__(self):
        super().__init__()
        self.store: dict[tuple[str, str], str] = {}
        self.sets = 0

    def get_password(self, service, username):
        return self.store.get((service, username))

    def set_password(self, service, username, password):
        self.sets += 1
        self.store[(service, username)] = password

    def delete_password(self, service, username):
        if (service, username) not in self.store:
            raise PasswordDeleteError("not there")
        del self.store[(service, username)]


class Garbles(Memory):
    """A keychain whose read-back is not what was written."""

    def get_password(self, service, username):
        got = super().get_password(service, username)
        return got and got[::-1]


class Refuses(Memory):
    """A keychain that is locked."""

    def set_password(self, service, username, password):
        raise PasswordSetError("the keychain is locked\nsecond line")


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv(st.ENV_DIR, str(tmp_path / "settings"))
    for v in st.ENV_KEYS.values():
        monkeypatch.delenv(v, raising=False)
    return tmp_path / "settings"


def use(backend):
    keyring.set_keyring(backend)          # tests/conftest.py puts "no keychain" back after each test
    return backend


def file_text(home) -> str:
    return (home / st.FILE).read_text(encoding="utf-8")


def test_a_key_goes_into_the_keychain_and_not_the_file(home):
    kc = use(Memory())
    st.save("anthropic", "some-model", None, "sk-secret")
    assert kc.store == {(st.SERVICE, st.ACCOUNT): "sk-secret"}
    assert "sk-secret" not in file_text(home)
    assert st.load()["key"] == "sk-secret"
    pub = st.public(st.load())
    assert pub["key_from"] == "keychain" and pub["keychain"] and "sk-secret" not in repr(pub)


def test_with_no_keychain_the_key_stays_in_the_file(home):
    st.save("anthropic", "some-model", None, "sk-secret")     # conftest's default: no backend, as on headless Linux
    assert json.loads(file_text(home))["key"] == "sk-secret"
    pub = st.public(st.load())
    assert pub["key_from"] == "file" and pub["keychain"] is None


def test_a_key_in_the_file_moves_into_the_keychain_once(home):
    st.save("openai", "m", "http://localhost:11434/v1", "sk-old")          # an older Anora: the key in ai.json
    kc = use(Memory())
    assert st.load()["key"] == "sk-old"
    assert kc.store == {(st.SERVICE, st.ACCOUNT): "sk-old"} and "sk-old" not in file_text(home)
    assert st.public(st.load())["key_from"] == "keychain"
    st.load()
    assert kc.sets == 1


def test_the_file_copy_stays_when_the_keychains_read_back_differs(home):
    st.save("openai", "m", None, "sk-old")
    use(Garbles())
    assert st.load()["key"] == "sk-old" and json.loads(file_text(home))["key"] == "sk-old"
    assert st.public(st.load())["key_from"] == "file"
    with pytest.raises(ValueError, match="keychain"):
        st.save("openai", "m", None, "sk-new")
    assert json.loads(file_text(home))["key"] == "sk-old"


def test_a_keychain_that_refuses_is_said_in_one_sentence_and_nothing_is_written(home):
    use(Refuses())
    with pytest.raises(ValueError) as e:
        st.save("anthropic", "m", None, "sk-secret")
    assert "\n" not in str(e.value) and "keychain" in str(e.value)
    assert not (home / st.FILE).exists()


def test_the_same_provider_keeps_its_key_and_another_drops_it(home):
    kc = use(Memory())
    st.save("anthropic", "m", None, "sk-a")
    st.save("anthropic", "other-model", None, None)
    assert st.load()["key"] == "sk-a"
    st.save("openai", "m", None, None)
    assert st.load()["key"] is None and kc.store == {}


def test_forget_takes_the_key_out_of_the_keychain(home):
    kc = use(Memory())
    st.save("anthropic", "m", None, "sk-a")
    st.forget()
    assert st.load() is None and kc.store == {} and not (home / st.FILE).exists()
    st.forget()                                                     # nothing there: no error


def test_the_ai_route_says_where_the_key_is(home, tmp_path):
    from fastapi.testclient import TestClient

    from anora import sample
    from anora.server.app import create_app
    use(Memory())
    folder = tmp_path / "s"
    sample.build(folder, say=lambda m: None)
    st.save("openai", "m", "http://localhost:9/v1", "sk-route")
    with TestClient(create_app(folder, web_dist=tmp_path), base_url="http://127.0.0.1:8750") as c:
        body = c.get("/api/ai").json()
    con = body["connection"]
    assert con["key_from"] == "keychain" and con["keychain"] == body["keychain"] and "sk-route" not in json.dumps(body)
