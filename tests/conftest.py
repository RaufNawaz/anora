import ast
import importlib.util
import subprocess
import sys
import types
from pathlib import Path

import pytest

# Make `import goldens` work from every test file.
HERE = Path(__file__).resolve().parent
for p in (HERE, HERE / "parity"):
    sys.path.insert(0, str(p))

# The Pakistan goldens are in the private repository only; a public tree (tools/release/public_tree.py) has no
# tests/parity/pakistan/ (docs/PLAN_1_0.md 0.5, "Goldens in two places"). There the parity modules that read them are
# not collected, and test_synthetic, which imports test_run's rules, gets them read from test_run.py itself, as
# tools/goldens/compare_goldens.py reads them. No file under tests/parity/ changes; tests/unit/test_public_tree_suite.py.
PAKISTAN = (HERE / "parity" / "pakistan").is_dir()


def pakistan_modules() -> list[str]:
    """The modules under tests/parity/ that import goldens or pk (both read tests/parity/pakistan/golden/)."""
    out = []
    for f in sorted((HERE / "parity").glob("*.py")):
        body = ast.parse(f.read_text(encoding="utf-8")).body
        names = {a.name.split(".")[0] for n in body if isinstance(n, ast.Import) for a in n.names}
        names |= {n.module.split(".")[0] for n in body if isinstance(n, ast.ImportFrom) and n.module}
        if names & {"goldens", "pk"}:
            out.append(f"parity/{f.name}")
    return out


def test_run_rules() -> types.ModuleType:
    """A stand-in test_run holding only its judging functions (compare_goldens.judging_rules: run from test_run.py,
    after test_guard's tolerances are checked against TOLERANCES.json), for a tree without the Pakistan goldens."""
    spec = importlib.util.spec_from_file_location("_compare_goldens", HERE.parent / "tools/goldens/compare_goldens.py")
    cg = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(cg)
    try:
        judge = cg.judging_rules()
    except SystemExit as e:
        raise pytest.UsageError(str(e)) from None
    mod = types.ModuleType("test_run", "test_run's judging rules only (tests/conftest.py, no Pakistan goldens)")
    mod._judge = judge
    return mod


collect_ignore = []
if not PAKISTAN:
    tracked = subprocess.run(["git", "-C", str(HERE.parent), "ls-files", "tests/parity/pakistan"],
                             capture_output=True, text=True, check=False).stdout if (HERE.parent / ".git").exists() else ""
    if tracked.strip():          # the private repository with the folder deleted: never a silent skip of the guard
        raise pytest.UsageError("tests/parity/pakistan/ is tracked in this repository but missing from the checkout")
    collect_ignore = pakistan_modules()
    sys.modules.setdefault("test_run", test_run_rules())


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
