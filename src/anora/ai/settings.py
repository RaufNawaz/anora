"""The AI's connection: provider, model, address and key, kept in the user's own settings folder, outside every
project, so the key never reaches a project folder, the log, a recipe, the output of a run or an export.

    Windows   %APPDATA%\\anora\\ai.json
    macOS     ~/Library/Application Support/anora/ai.json
    others    $XDG_CONFIG_HOME/anora/ai.json (~/.config/anora/ai.json)
    ANORA_SETTINGS_DIR overrides the folder (the tests use it).

The key may instead come from the provider's own environment variable (ANTHROPIC_API_KEY, OPENAI_API_KEY); then
the file holds none. The file is created readable and writable by its owner only (0600) where the system has such
permissions; on Windows the user's AppData folder is already private to them.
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


def load() -> dict | None:
    """{provider, model, base_url, key, noticed}: the key from the file, else the provider's environment
    variable, else None (a model on this machine needs none). None when no AI is connected."""
    cfg = _stored()
    if cfg is None or cfg.get("provider") not in PROVIDERS:
        return None
    return {**cfg, "key": cfg.get("key") or os.environ.get(ENV_KEYS[cfg["provider"]]) or None,
            "key_in_file": bool(cfg.get("key"))}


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
    cfg = {"provider": provider, "model": model.strip(), "base_url": url,
           "key": key.strip() if key else (old.get("key") if same else None),
           "noticed": old.get("noticed") if same else None}
    write_private(folder() / FILE, json.dumps(cfg, indent=1))
    return load()


def acknowledge() -> None:
    """Record that the researcher has read the notice for the connected provider and address."""
    cfg = _stored()
    if cfg is not None:
        write_private(folder() / FILE, json.dumps({**cfg, "noticed": f"{cfg['provider']} {cfg['base_url']}"}, indent=1))


def forget() -> None:
    """Disconnect: delete ai.json, the key with it."""
    (folder() / FILE).unlink(missing_ok=True)


def notice(cfg: dict) -> str:
    """The one sentence the panel shows the first time and on every change of provider."""
    return (f"What you grant the AI is sent to {LABEL[cfg['provider']]} at {cfg['base_url']}, and nothing else is; "
            "a model running on this computer keeps it here.")


def public(cfg: dict | None) -> dict | None:
    """The connection as the page may see it: never the key, only where it comes from."""
    if cfg is None:
        return None
    key_from = None if not cfg.get("key") else "file" if cfg.get("key_in_file") else "environment"
    return {"provider": cfg["provider"], "model": cfg["model"], "base_url": cfg["base_url"], "key_from": key_from,
            "env": ENV_KEYS[cfg["provider"]], "noticed": cfg.get("noticed") == f"{cfg['provider']} {cfg['base_url']}",
            "notice": notice(cfg)}
