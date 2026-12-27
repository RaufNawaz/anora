"""The AI's connection: provider, model and address kept in the user's own settings folder, outside every project,
and the key in the OS keychain (PLAN_1_0 0.4 KEYCHAIN; SPEC_WORKBENCH Call 17), so the key never reaches a project
folder, the log, a recipe, the output of a run or an export.

    Windows   %APPDATA%\\anora\\ai.json
    macOS     ~/Library/Application Support/anora/ai.json
    others    $XDG_CONFIG_HOME/anora/ai.json (~/.config/anora/ai.json)
    ANORA_SETTINGS_DIR overrides the folder (the tests use it).

The key goes into the OS keychain through the `keyring` package (the macOS Keychain, Windows Credential Manager, the
Secret Service of GNOME Keyring or KWallet), under service SERVICE and account ACCOUNT; ai.json then says only
"key_store": "keychain". Only when no keychain backend exists (headless Linux, or `keyring` not installed) does ai.json
hold the key itself, as before. A key an older Anora wrote into ai.json moves into the keychain the first time it is
read where a keychain exists, and the file's copy is removed only once the keychain's read-back matches. The key may
instead come from the provider's own environment variable (ANTHROPIC_API_KEY, OPENAI_API_KEY); then neither holds one.
The file is created readable and writable by its owner only (0600) where the system has such permissions; on Windows
the user's AppData folder is already private to them.
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

ENV_DIR = "ANORA_SETTINGS_DIR"
FILE = "ai.json"
PROVIDERS = ("anthropic", "openai")
LABEL = {"anthropic": "Anthropic", "openai": "an OpenAI-compatible server"}
ENV_KEYS = {"anthropic": "ANTHROPIC_API_KEY", "openai": "OPENAI_API_KEY"}
DEFAULT_URL = {"anthropic": "https://api.anthropic.com", "openai": "https://api.openai.com/v1"}
SERVICE = "anora"
ACCOUNT = "ai-key"
# What the page calls each keychain backend, by the module keyring's backend comes from.
KEYCHAINS = {"macOS": "the macOS Keychain", "Windows": "Windows Credential Manager",
             "SecretService": "the system keyring (Secret Service)", "libsecret": "the system keyring (Secret Service)",
             "kwallet": "KWallet"}


def folder() -> Path:
    """The user's settings folder for Anora (not created here)."""
    if os.environ.get(ENV_DIR):
        return Path(os.environ[ENV_DIR])
    if sys.platform == "win32":
        return Path(os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming") / "anora"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "anora"
    return Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "anora"


def inside(project_dir) -> bool:
    """True when the settings folder lies inside project_dir: the key must never be written there."""
    return folder().resolve().is_relative_to(Path(project_dir).resolve())


def write_private(path: Path, text: str) -> None:
    """Write text to path, created with owner-only permissions (0600 where the system has them)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    os.replace(tmp, path)          # whole or not at all: a half-written key file would lose the connection


def _stored() -> dict | None:
    """ai.json as stored, or None when there is none (or it is unreadable)."""
    p = folder() / FILE
    try:
        return json.loads(p.read_text(encoding="utf-8")) if p.is_file() else None
    except (OSError, ValueError):
        return None


def keychain():
    """The keyring backend holding keys on this system, or None when there is none (headless Linux, or the
    `keyring` package missing): then ai.json holds the key."""
    try:
        import keyring
        from keyring.backends import fail
        kr = keyring.get_keyring()
    except Exception:  # noqa: BLE001 - a broken keyring install is no keychain, never a failure to connect
        return None
    if isinstance(kr, fail.Keyring) or type(kr).__module__ == "keyring.backends.null":
        return None
    return kr


def keychain_name(kr) -> str:
    """What the page calls the backend."""
    mod = type(kr).__module__.rsplit(".", 1)[-1]
    return KEYCHAINS.get(mod, f"the system keychain ({getattr(kr, 'name', type(kr).__name__)})")


def keychain_label() -> str | None:
    """What the page calls this system's keychain, or None when ai.json must hold a key."""
    kr = keychain()
    return keychain_name(kr) if kr is not None else None


def _first(e: BaseException) -> str:
    return (str(e).strip().splitlines() or [type(e).__name__])[0]


def _put(kr, key: str) -> None:
    """Write the key into the keychain and read it back; ValueError in one sentence when it is refused or differs."""
    try:
        kr.set_password(SERVICE, ACCOUNT, key)
        back = kr.get_password(SERVICE, ACCOUNT)
    except Exception as e:  # noqa: BLE001 - locked, refused, no D-Bus: the person's answer is one sentence
        raise ValueError(f"{keychain_name(kr)} refused the key ({_first(e)}); nothing was saved") from None
    if back != key:
        _drop(kr)
        raise ValueError(f"{keychain_name(kr)} gave back another key than the one saved; nothing was saved")


def _drop(kr) -> None:
    """Take the key out of the keychain, if it is there."""
    if kr is None:
        return
    try:
        kr.delete_password(SERVICE, ACCOUNT)
    except Exception:  # noqa: BLE001, S110 - not there, or the keychain refuses: nothing more to take out
        pass


def _moved(cfg: dict) -> dict:
    """cfg with a key an older Anora left in the file moved into the keychain, when there is one and its read-back
    matches (the file then rewritten without it); cfg as it was otherwise."""
    kr = keychain() if cfg.get("key") else None
    if kr is None:
        return cfg
    try:
        _put(kr, cfg["key"])
    except ValueError:
        return cfg                  # the file keeps it, and the page says the file holds it
    cfg = {**cfg, "key": None, "key_store": "keychain"}
    write_private(folder() / FILE, json.dumps(cfg, indent=1))
    return cfg


def load() -> dict | None:
    """{provider, model, base_url, key, key_from, noticed}: the key from the keychain (key_from "keychain"), else the
    file ("file"), else the provider's environment variable ("environment"), else None (a model on this machine needs
    none). None when no AI is connected."""
    cfg = _stored()
    if cfg is None or cfg.get("provider") not in PROVIDERS:
        return None
    cfg = _moved(cfg)
    key, src = cfg.get("key") or None, "file"
    if key is None and cfg.get("key_store") == "keychain":
        kr = keychain()
        try:
            key, src = (kr.get_password(SERVICE, ACCOUNT) if kr is not None else None), "keychain"
        except Exception:  # noqa: BLE001 - a locked keychain reads as no key; the page says none
            key = None
    if key is None:
        key, src = os.environ.get(ENV_KEYS[cfg["provider"]]) or None, "environment"
    return {**cfg, "key": key, "key_from": src if key else None}


def save(provider: str, model: str, base_url: str | None, key: str | None) -> dict:
    """Connect: write ai.json. A key of None keeps the stored one for the same provider (or uses the environment
    variable). The notice is asked for again when the provider or its address changes. Returns load()."""
    if provider not in PROVIDERS:
        raise ValueError(f"no provider {provider!r}; the providers are {', '.join(PROVIDERS)}")
    if not isinstance(model, str) or not model.strip() or len(model) > 200:
        raise ValueError("type the model's name, as the provider lists it")
    url = (base_url or DEFAULT_URL[provider]).strip().rstrip("/")
    if not url.startswith(("http://", "https://")) or any(c.isspace() for c in url):
        raise ValueError(f"the address {url!r} must start with http:// or https://")
    if key is not None and (not isinstance(key, str) or not key.strip() or any(c.isspace() for c in key.strip())):
        raise ValueError("the key is one line with no spaces")
    old = _stored() or {}
    same = old.get("provider") == provider and old.get("base_url") == url
    kr = keychain()
    cfg = {"provider": provider, "model": model.strip(), "base_url": url,
           "key": old.get("key") if same else None, "key_store": old.get("key_store") if same else None,
           "noticed": old.get("noticed") if same else None}
    if key:
        if kr is not None:
            _put(kr, key.strip())                   # refused or not read back: ValueError, the file left as it was
            cfg.update(key=None, key_store="keychain")
        else:
            cfg.update(key=key.strip(), key_store=None)
    elif not same and old.get("key_store") == "keychain":
        _drop(kr)                                   # another provider: the old one's key goes
    write_private(folder() / FILE, json.dumps(cfg, indent=1))
    return load()


def acknowledge() -> None:
    """Record that the researcher has read the notice for the connected provider and address."""
    cfg = _stored()
    if cfg is not None:
        write_private(folder() / FILE, json.dumps({**cfg, "noticed": f"{cfg['provider']} {cfg['base_url']}"}, indent=1))


def forget() -> None:
    """Disconnect: delete ai.json and take the key out of the keychain."""
    _drop(keychain())
    (folder() / FILE).unlink(missing_ok=True)


def notice(cfg: dict) -> str:
    """The one sentence the panel shows the first time and on every change of provider."""
    return (f"What you grant the AI is sent to {LABEL[cfg['provider']]} at {cfg['base_url']}, and nothing else is; "
            "a model running on this computer keeps it here.")


def public(cfg: dict | None) -> dict | None:
    """The connection as the page may see it: never the key, only where it comes from (key_from: "keychain", "file"
    or "environment") and the keychain this system has (its name, or None when ai.json must hold a key)."""
    if cfg is None:
        return None
    return {"provider": cfg["provider"], "model": cfg["model"], "base_url": cfg["base_url"],
            "key_from": cfg.get("key_from"), "keychain": keychain_label(),
            "env": ENV_KEYS[cfg["provider"]], "noticed": cfg.get("noticed") == f"{cfg['provider']} {cfg['base_url']}",
            "notice": notice(cfg)}
