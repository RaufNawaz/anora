# Uninstall

Removing Anora never touches a project folder: your projects are folders of files and stay where they are.

## Remove the program

```
uv tool uninstall anora
```

This removes Anora and the Python packages uv installed for it. This manual goes with it.

## What stays on the computer, and where

| What | Where | To remove it |
|---|---|---|
| Your projects | wherever you made them | delete a folder yourself, if you mean to |
| Anora's settings folder: your initials (`user.json`), the page's settings (`settings.json`: theme, text size, layout, your CSS), the AI's grants (`ai_grants.json`) and its key where the system has no keychain (`ai.json`), the basemap opt-in (`network.json`), the recent projects (`recent.json`), and `logs/` (Anora's own log and the network ledger) | macOS `~/Library/Application Support/anora/`; Windows `%APPDATA%\anora\`; Linux `~/.config/anora/` | delete the folder |
| The AI's key, where the system has a keychain | the macOS Keychain or Windows Credential Manager, under `anora` | the AI section's Disconnect removes it; or delete the `anora` entry in the keychain |
| A copy of the page's settings for a fast first paint | your browser's storage for Anora's address | clear the site's data in the browser |
| A shared download cache | the folder `ANORA_CACHE_DIR` names, only if you set it | delete that folder |
| uv itself, and the Python it downloaded | uv's own folders | uv's own documentation says how; other programs may use uv |

Each project's downloaded boundaries live inside the project, in `build/sources/`, and go with it.
