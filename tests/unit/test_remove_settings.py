"""Remove Anora's settings (PLAN_1_0 0.5, State and uninstall; the vision's table of state): About's button, and the
Windows uninstaller through the sidecar, remove what Anora keeps in its settings folder (the AI's settings and grants,
the initials, the recent projects, the page's settings, the network opt-ins, the app log and the network ledger) and
the AI key in the OS keychain, and nothing else: a file Anora did not write stays, and so does the folder then; never a
project folder (anora.userstate, POST /api/settings/remove)."""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from anora import applog, userconf, userstate
from anora.ai import settings as st
from anora.server import launcher

keyring = pytest.importorskip("keyring")
from keyring.backend import KeyringBackend
from keyring.errors import PasswordDeleteError

ROOT = Path(__file__).resolve().parents[2]
WRITTEN = ["ai.json", "ai_grants.json", "user.json", "recent.json", "settings.json", "network.json",
           "ai.tmp", "settings.json.k2j1x.tmp", "logs/anora.log", "logs/anora.log.1", "logs/anora.log.4",
           "logs/ledger.jsonl", "logs/ledger.jsonl.1"]


class Memory(KeyringBackend):
    priority = 1

    def __init__(self):
        super().__init__()
        self.store: dict[tuple[str, str], str] = {}

    def get_password(self, service, username):
        return self.store.get((service, username))

    def set_password(self, service, username, password):
        self.store[(service, username)] = password

    def delete_password(self, service, username):
        if (service, username) not in self.store:
            raise PasswordDeleteError("not there")
        del self.store[(service, username)]


@pytest.fixture
def folder(tmp_path, monkeypatch):
    f = tmp_path / "settings"
    monkeypatch.setenv(st.ENV_DIR, str(f))
    for name in WRITTEN:
        (f / name).parent.mkdir(parents=True, exist_ok=True)
        (f / name).write_text("{}", encoding="utf-8")
    return f


@pytest.fixture
def chain(monkeypatch):
    kr = Memory()
    kr.set_password(st.SERVICE, st.ACCOUNT, "sk-secret")
    kr.set_password("other-app", "token", "theirs")
    monkeypatch.setattr(keyring, "get_keyring", lambda: kr)
    return kr


def test_everything_anora_wrote_goes_with_the_key_and_the_folder(folder, chain):
    got = userstate.remove()
    assert not folder.exists()
    assert sorted(got["removed"]) == sorted(WRITTEN)
    assert got["key"] is True and (st.SERVICE, st.ACCOUNT) not in chain.store
    assert chain.store == {("other-app", "token"): "theirs"}       # another program's entry stays


def test_a_file_anora_did_not_write_stays_and_so_does_its_folder(folder, chain):
    (folder / "notes.txt").write_text("mine", encoding="utf-8")
    study = folder / "logs" / "my study"
    study.mkdir()
    (study / "anora.toml").write_text("[project]\n", encoding="utf-8")
    (folder / "logs" / "anora.log.backup").write_text("kept", encoding="utf-8")
    got = userstate.remove()
    assert (folder / "notes.txt").read_text(encoding="utf-8") == "mine"
    assert (study / "anora.toml").is_file() and (folder / "logs" / "anora.log.backup").is_file()
    assert not (folder / "settings.json").exists() and not (folder / "logs" / "ledger.jsonl").exists()
    assert "notes.txt" not in got["removed"]


def test_nothing_is_removed_when_the_settings_folder_is_inside_the_project(tmp_path, monkeypatch, chain):
    project = tmp_path / "study"
    monkeypatch.setenv(st.ENV_DIR, str(project / ".anora-settings"))
    (project / ".anora-settings").mkdir(parents=True)
    (project / ".anora-settings" / "settings.json").write_text("{}", encoding="utf-8")
    with pytest.raises(ValueError, match="inside the project"):
        userstate.remove(project)
    assert (project / ".anora-settings" / "settings.json").is_file()
    assert (st.SERVICE, st.ACCOUNT) in chain.store


def test_no_keychain_and_no_folder_is_nothing_to_remove(tmp_path, monkeypatch):
    monkeypatch.setenv(st.ENV_DIR, str(tmp_path / "none"))
    monkeypatch.setattr(st, "keychain", lambda: None)
    assert userstate.remove() == {"removed": [], "key": False, "folder": str(tmp_path / "none")}


def test_the_app_log_is_closed_first_so_its_file_can_go(folder, monkeypatch):
    monkeypatch.setattr(st, "keychain", lambda: None)
    (folder / "logs" / "anora.log").unlink()
    try:
        assert applog.start() == folder / "logs" / "anora.log"
        assert (folder / "logs" / "anora.log").is_file()
        userstate.remove()
        assert not folder.exists()
    finally:
        applog.stop()


def test_the_running_server_logs_again_after_the_removal_but_writes_nothing_until_then(folder, monkeypatch):
    monkeypatch.setattr(st, "keychain", lambda: None)
    project = folder.parent / "study"
    try:
        applog.start(project)
        userstate.remove()
        assert not folder.exists()                     # no folder, no file, no versions line until something fails
        try:
            raise RuntimeError("a value from the data")
        except RuntimeError as e:
            applog.route_error("GET", "/api/x", e)
        text = (folder / "logs" / "anora.log").read_text(encoding="utf-8")
        assert "started: Anora" in text.splitlines()[0] and "GET /api/x failed: RuntimeError" in text
        assert applog._state["project"] == project.resolve()
    finally:
        applog.stop()


def test_the_uninstaller_s_removal_starts_no_log(folder, monkeypatch):
    monkeypatch.setattr(st, "keychain", lambda: None)
    userstate.remove()
    assert applog._state["handler"] is None and not folder.exists()


def test_the_route_is_a_guarded_write_and_removes(folder, chain, tmp_path):
    dist = tmp_path / "dist"
    dist.mkdir()
    (dist / "index.html").write_text("<!doctype html><html><head></head><body></body></html>", encoding="utf-8")
    with TestClient(launcher.create_launcher(dist), base_url="http://127.0.0.1:8750") as c:
        assert c.post("/api/settings/remove").status_code == 403
        assert (folder / "settings.json").is_file()
        r = c.post("/api/settings/remove", headers={"X-Anora": "1"})
        assert r.status_code == 200, r.text
        assert r.json()["key"] is True and "settings.json" in r.json()["removed"]
        assert c.get("/api/settings").json() == {"settings": {}, "stored": False}
    assert not folder.exists() and not userconf.settings_path().exists()


KEYCHAIN_FILE = """
import json, os
from keyring.backend import KeyringBackend
from keyring.errors import PasswordDeleteError


class Keyring(KeyringBackend):
    priority = 1

    def _all(self):
        with open(os.environ["FAKE_KEYCHAIN"], encoding="utf-8") as f:
            return json.load(f)

    def get_password(self, service, username):
        return self._all().get(f"{service}/{username}")

    def set_password(self, service, username, password):
        raise NotImplementedError

    def delete_password(self, service, username):
        held = self._all()
        if held.pop(f"{service}/{username}", None) is None:
            raise PasswordDeleteError("not there")
        with open(os.environ["FAKE_KEYCHAIN"], "w", encoding="utf-8") as f:
            json.dump(held, f)
"""


def test_the_sidecar_removes_them_for_the_windows_uninstaller(folder, tmp_path):
    # The child process is out of conftest's reach: it is given a stand-in keychain (a file) through keyring's own
    # PYTHON_KEYRING_BACKEND, so it never touches the keychain of the machine running the tests
    (tmp_path / "fake_keychain.py").write_text(KEYCHAIN_FILE, encoding="utf-8")
    held = tmp_path / "keychain.json"
    held.write_text(json.dumps({f"{st.SERVICE}/{st.ACCOUNT}": "sk-secret", "other-app/token": "theirs"}),
                    encoding="utf-8")
    env = {**os.environ, "PYTHONPATH": os.pathsep.join([str(ROOT / "src"), str(tmp_path)]), st.ENV_DIR: str(folder),
           "PYTHON_KEYRING_BACKEND": "fake_keychain.Keyring", "FAKE_KEYCHAIN": str(held)}
    # -I as the shell runs it would drop PYTHONPATH, which the test needs to find this checkout's anora
    r = subprocess.run([sys.executable, "-X", "utf8", str(ROOT / "desktop" / "sidecar" / "anora_sidecar.py"),
                        "--remove-settings"], env=env, capture_output=True, text=True, timeout=120, check=False)
    assert r.returncode == 0, r.stderr
    assert "Anora's settings removed" in r.stdout and "and the AI key from the keychain" in r.stdout
    assert not folder.exists()
    assert json.loads(held.read_text(encoding="utf-8")) == {"other-app/token": "theirs"}
