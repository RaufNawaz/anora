# Uninstall

Removing Anora never touches a project folder: your projects are folders of files and stay where they are.

## Remove the program

```
uv tool uninstall anora
```

This removes Anora and the Python packages uv installed for it. This manual goes with it.

The desktop app (door B) is removed as its system removes programs: on Windows from Settings, Apps (its uninstaller
offers a box, unticked, "Remove Anora's settings (never your projects)": ticked, it removes the settings folder's files
and the AI key below, and the app's webview data); on macOS by dragging Anora from Applications to the Bin; on Linux
with `sudo apt remove anora` (the `.deb`) or by deleting the AppImage.

## Remove Anora's settings

Settings, About, **Remove Anora's settings** removes, after asking, what Anora keeps outside your projects: the
settings folder's files (below) and the AI's key in the keychain, and this page's copy of its settings. A file Anora
did not write stays, and so does the folder then. Do it before removing the program if you want nothing of Anora's
left; your projects are never touched.

## What stays on the computer, and where

| What | Where | To remove it |
|---|---|---|
| Your projects | wherever you made them | delete a folder yourself, if you mean to |
| Anora's settings folder: your initials (`user.json`), the page's settings (`settings.json`: theme, text size, layout, your CSS), the AI's grants (`ai_grants.json`) and its key where the system has no keychain (`ai.json`), the basemap opt-in (`network.json`), your answer about checking for updates (`updates.json`), the recent projects (`recent.json`), and `logs/` (Anora's own log and the network ledger) | macOS `~/Library/Application Support/anora/`; Windows `%APPDATA%\anora\`; Linux `~/.config/anora/` | Remove Anora's settings (above), or delete the folder |
| The AI's key, where the system has a keychain | the macOS Keychain or Windows Credential Manager, under `anora` | Remove Anora's settings, or the AI section's Disconnect; or delete the `anora` entry in the keychain |
| A copy of the page's settings for a fast first paint | your browser's storage for Anora's address | clear the site's data in the browser |
| A shared download cache | the folder `ANORA_CACHE_DIR` names, only if you set it | delete that folder |
| The desktop app's webview data (its page's storage and cache; a download waiting for its save dialog) | Windows `%LOCALAPPDATA%\org.anora.desktop\` and `%APPDATA%\org.anora.desktop\`; macOS `~/Library/WebKit/org.anora.desktop/`, `~/Library/Caches/org.anora.desktop/` and `~/Library/Application Support/org.anora.desktop/`; Linux `~/.local/share/org.anora.desktop/` and `~/.cache/org.anora.desktop/` | the Windows uninstaller's box; elsewhere delete the folders |
| uv itself, and the Python it downloaded | uv's own folders | uv's own documentation says how; other programs may use uv |

Each project's downloaded boundaries live inside the project, in `build/sources/`, and go with it.
