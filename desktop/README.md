# desktop/: door B

PLAN_1_0 0.3's door B spike, made usable in 0.5 (DOORB-05): a Tauri 2 shell around python-build-standalone 3.12 with
Anora's locked environment as a sidecar. Decision 8 (27 December 2026): built and released on GitHub, unsigned until
signing is decided. What it measured and what failed is in `docs/findings/door_b_spike.md`. It has no updater: Tauri's
needs signed builds, so until signing is decided Settings, About's Check for updates shows the release page's link, as
for door A, and says to install the new desktop app from it (the sidecar sets `ANORA_DESKTOP=1` so the page knows;
`src/anora/updates.py`, PLAN_1_0 P6).

| Path | What |
|---|---|
| `sidecar/anora_sidecar.py` | the entry the shell runs: `anora start --no-browser --port 8750` (the next free port when taken); stops when its input closes; `--remove-settings` for the Windows uninstaller |
| `src-tauri/` | the shell (`src/main.rs`): starts the sidecar, opens its one-time link in its own webview, stops it when the window closes; asks where each download goes (a save dialog), opens outside links in the system's browser, lets a second launch focus the first window |
| `src-tauri/src/rules.rs` | the webview's rules, tested without a window: the addresses it may show (the start page, the sidecar's origin), the ones the system opens, where a download waits |
| `src-tauri/windows/` | the Windows uninstaller's box, "Remove Anora's settings (never your projects)": `hooks.nsh` runs the sidecar's `--remove-settings` and removes the same files by hand; `English.nsh` is Tauri's English strings with that label |
| `src/index.html` | the shell's own "Starting Anora" page, shown until the start screen is ready |
| `scripts/fetch_python.sh` | python-build-standalone, its release tag and SHA-256 pinned |
| `scripts/build_sidecar.sh` | the sidecar staged in `build/sidecar/`: the interpreter, the repository's wheel and uv.lock's pins (with hashes), less what the app never runs (`SIDECAR_KEEP_ALL=1` keeps it), then an import check |
| `scripts/build.sh` | the bundles: `linux` (.deb written with xz, AppImage), `windows` (NSIS .exe, with MSVC on Windows or cross-built on Linux), `macos` (.app, .dmg, on a Mac); `.github/workflows/desktop.yml` runs it on each system, by hand |
| `scripts/drive.py` | drives the built shell through its webview (tauri-driver, Linux): start screen, the sample, a test; the save dialog (xdotool), outside and new-window links, a second launch, the start page's CSP |
| `scripts/measure.py` | sizes, start time, memory at idle, the close leaving no process |
| `icon.svg` | Anora's mark (web/src/Mark.tsx) for the bundles' icons, which build.sh makes |

Build on Linux (Ubuntu 24.04): Tauri 2's prerequisites (`libwebkit2gtk-4.1-dev build-essential curl wget file
libxdo-dev libssl-dev libayatana-appindicator3-dev librsvg2-dev`), Rust (rustup), Node, uv; then build web/dist
(`npm ci && npm run build` in web/) and the manual (`uv run --only-group docs mkdocs build --strict -f
manual/mkdocs.yml`), and run `desktop/scripts/build.sh linux`. Nothing under `build/`, `node_modules/` or
`src-tauri/{target,gen,icons}/` is committed.

On Linux the `.deb` is the installer (about 156 MB); the AppImage is the portable copy and the larger download
(about 334 MB, over the 300 MB budget; Rauf, 27 December 2026: it ships all the same).
