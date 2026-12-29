"""Remove Anora's settings (PLAN_1_0 0.5, State and uninstall; the vision's table of where Anora keeps state): what
Anora keeps outside every project, in its settings folder (anora.ai.settings.folder(): %APPDATA%\\anora,
~/Library/Application Support/anora, ~/.config/anora), and the AI key in the OS keychain.

    ai.json, ai_grants.json         the AI's connection and grants (anora.ai.settings, anora.ai.grants)
    user.json, recent.json          the initials, the start screen's recent projects (anora.userconf)
    settings.json                   the page's settings (anora.userconf)
    network.json                    the hosts opted into (anora.ledger)
    updates.json                    the automatic update check's answer (anora.updates)
    logs/anora.log*, logs/ledger.jsonl*    the app log and the network ledger (anora.applog, anora.ledger)
    the temporary files their writes leave if stopped half-way (<stem>.tmp, <name>.<random>.tmp)

Only those names: a file Anora did not write stays, and then so does the folder (it is removed only when empty), so a
project, or anything else, put in the settings folder is never touched; the settings folder lying inside the served
project is refused outright. Settings' About ("Remove Anora's settings", POST /api/settings/remove,
anora.server.user_routes) and the Windows uninstaller (its "delete the application data" box runs the sidecar with
--remove-settings, desktop/sidecar/anora_sidecar.py) call remove(). The app log is closed first, so its file can be
removed where an open file cannot be (Windows); in a running server it starts again, making its folder and file only
at the next warning (the uninstaller's run never started it).
"""
from __future__ import annotations

from pathlib import Path

from anora import applog, ledger, updates, userconf
from anora.ai import grants, settings

LOG_STEMS = (applog.FILE, ledger.FILE)


def _names() -> tuple[str, ...]:
    return (settings.FILE, grants.FILE, userconf.FILE, userconf.RECENT_FILE, userconf.SETTINGS_FILE, ledger.GRANTS,
            updates.FILE)


def written(folder: Path) -> list[Path]:
    """The files in `folder` Anora wrote, by name (above); nothing else."""
    found: set[Path] = set()
    for name in _names():
        found.update(p for p in (folder / name, (folder / name).with_suffix(".tmp")) if p.is_file())
        found.update(p for p in folder.glob(f"{name}.*.tmp") if p.is_file())
    logs = folder / applog.LOGS
    for stem in LOG_STEMS:
        found.update(p for p in (logs / stem, *logs.glob(f"{stem}.*")) if p.is_file()
                     and (p.name == stem or p.name[len(stem) + 1:].isdigit()))
    return sorted(found)


def remove(project_dir=None) -> dict:
    """Remove Anora's settings: {"removed": the files removed, relative to the folder, "key": whether the keychain gave
    up a key, "folder": the settings folder}. ValueError, nothing removed, when the folder is inside project_dir."""
    folder = settings.folder()
    if project_dir is not None and settings.inside(project_dir):
        raise ValueError(f"the settings folder {folder} is inside the project; nothing was removed")
    key = False
    kr = settings.keychain()
    if kr is not None:
        try:
            key = kr.get_password(settings.SERVICE, settings.ACCOUNT) is not None
        except Exception:  # noqa: BLE001 - a locked keychain: _drop still tries
            key = False
        settings._drop(kr)
    running, project = applog._state["handler"] is not None, applog._state["project"]
    applog.stop()
    removed = []
    for p in written(folder) if folder.is_dir() else []:
        try:
            p.unlink()
            removed.append(p.relative_to(folder).as_posix())
        except OSError:
            continue
    for d in (folder / applog.LOGS, folder):
        try:
            d.rmdir()                       # only when empty
        except OSError:
            pass
    if running:                             # the server goes on: its log starts again at its next warning
        applog.start(project, lazy=True)
    return {"removed": removed, "key": key, "folder": str(folder)}
