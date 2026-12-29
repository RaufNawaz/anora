# The door B spike (PLAN_1_0 0.3)

*A Tauri 2 shell around python-build-standalone 3.12 with Anora's locked environment as a sidecar, in `desktop/`.
It is a spike, not a product: every bundle is unsigned and every choice below is a Call, since decision 8 (Tauri,
a per-user installer, paying for signing) is not ruled. Everything was measured in the Linux sandbox on 27 December
2026 unless a line says otherwise. Nothing was run on macOS or Windows: the plan's check (the `.exe` installed and run
on a non-admin account on the Windows laptop) and the `.dmg` are Rauf's, with the steps at the end.*

**Status: open, waiting on Rauf (track R).** This is the Linux half and the build tooling, not the task done: the
task's check has not passed. 0.5's work on the shell (DOORB-05, the next section) is done on Linux and waits on the
same machines. Before it is marked done, on the Windows laptop on a non-admin account, steps 1 to 9
below, and on the Mac the `.dmg` built and opened; the Windows installed size, the start times there and the `.dmg`'s
size written into this page. The bundles measured here were built before the review's two fixes to the shell (below);
build the `.exe` again from this branch before running it.

## 0.5: door B made usable (DOORB-05, 27 December 2026)

Decision 8 is ruled (27 December): build it, released on GitHub, unsigned until signing is decided. What 0.5's two
rows ("Door B", "State and uninstall") ask that a Linux sandbox can do is done here and checked on Linux; nothing was
run on Windows or macOS (the steps for Rauf's machines are below and in the spike's lists).

### The webview's rules (the shell, `desktop/src-tauri/src/main.rs` and `rules.rs`)

| Rule | How | Checked (Linux, `drive.py` under Xvfb) |
|---|---|---|
| A download lands where the person picks, never silently in the working folder | `on_download`: the webview's download goes to a waiting place in the app's cache (`<app cache>/downloads/<n>/<the page's file name>`, emptied at each start); when it finishes, the shell opens a save dialog (`tauri-plugin-dialog`, from Rust, after the callback has returned) proposing the page's file name, in the folder last picked (at first the system's Downloads); the file is moved there, or removed when the dialog is cancelled. One mechanism for both kinds of site: a blob (`a[download]` of an object URL: Data, Report, Settings, ResultExtras, Course, `figure.ts`) and a server URL sent as an attachment (Export, Rounds, ResultExtras, the code downloads of `api.ts`). The page is unchanged and has no shell command; door A (the browser) is unchanged | a blob, a blob the page revokes at once (as Settings' export and the Report do), and the test's Python code from the server each opened the real GTK save dialog titled "Save <the page's name>"; the name typed into it (xdotool) is where the file landed, byte for byte; a cancelled dialog left the file nowhere; nothing in the working folder, nothing left waiting |
| `target="_blank"` and `window.open` | `on_new_window`: Anora's own pages (the manual) open in the same window, and since the shell has no back button each manual page has a "Back to Anora" link to the address it is served under (`manual/theme/main.html`; `/p/<id>/` for the launcher's open project); an `http(s)` address elsewhere in the system's browser (`tauri-plugin-opener`, from Rust); anything else nowhere. The opener plugin's own script for the page, which catches every `target="_blank"` click and asks the shell over IPC (which Anora's page may not use, so the click did nothing), is turned off (`open_js_links_on_click(false)`) | the manual from a `target="_blank"` link and from `window.open` opened in the same window, with no second window, and its "Back to Anora" link (a WebDriver click) led back to the project each time; an outside link, an outside `target="_blank"` link and an outside `window.open` each reached the system's browser (a stand-in `$BROWSER` that writes what it is given) and the webview stayed |
| The navigation rule | `on_navigation`: the webview shows only the shell's start page (`tauri://localhost`, `http://tauri.localhost` on Windows) and the sidecar's origin (`http://127.0.0.1:<port>`, known once its one-time link is read, and that origin's `blob:` addresses); an `http`, `https` or `mailto` address elsewhere goes to the system (the chain badge's "E-mail the hash", a `mailto:` link, opens a draft in the mail program: ruled by Rauf on 27 December 2026: mailto allowed; so the opener's scope is `http`, `https` and `mailto`, set by `rules.rs` alone, as the shell calls the opener from Rust and no plugin scope applies. Refused, the badge would record its `anchored` event while nothing opened), every other address is refused | a plain link to an outside page: the system's browser, the webview stayed; a `file:` link: refused, nothing opened; `cargo test` (the rule's cases: another port, `localhost` for `127.0.0.1`, `data:`, `javascript:`, `about:blank`, a foreign `blob:`) |
| The start page's CSP | `tauri.conf.json`'s `app.security.csp`, which Tauri sends with its own page only: `default-src 'none'; script-src 'self'; style-src 'unsafe-inline'; img-src 'self'; connect-src ipc: http://ipc.localhost; base-uri 'none'; form-action 'none'` (the page needs its inline styles and nothing else; the shell's messages are written by the shell, which a CSP does not govern). Anora's page keeps the policy its server sends | `drive.py` navigates to the start page and an inline script is refused; `cargo test` reads the policy |
| One instance | `tauri-plugin-single-instance` (D-Bus on Linux), registered first: a second launch exits before it starts a sidecar and the first window is brought forward | a second launch exited 0; one sidecar ran; the first window still showed the project |

Found on the way: WebKitGTK's save dialog adds the saved file to GTK's recently used list
(`~/.local/share/recently-used.xbel`), as every GTK application's does; the clipboard (`navigator.clipboard.writeText`)
still works. Not checked: WebView2 and WKWebView. `cargo check --target x86_64-pc-windows-gnu` compiles the shell for
Windows; on Windows and macOS the same Tauri events carry downloads (WebView2's `DownloadStarting`, WKWebView's download
delegate) and new windows, but whether each behaves as on Linux (the waiting place, the name proposed, `target="_blank"`
reaching `on_new_window`) is Rauf's to see: step 5 below.

### State and uninstall

| What | How | Checked |
|---|---|---|
| "Remove Anora's settings" in Settings, About | `POST /api/settings/remove` (`src/anora/server/user_routes.py`) runs `anora.userstate.remove`: the AI key out of the keychain, then the files Anora wrote in its settings folder, by name (`ai.json`, `ai_grants.json`, `user.json`, `recent.json`, `settings.json`, `network.json`, their half-written temporary files, `logs/anora.log` and its four rotations, `logs/ledger.jsonl` and its one), the app log closed first so its file can go on Windows; the folder is removed only when empty, so a file Anora did not write, or a project put there, stays; a settings folder inside the served project is refused. The page then drops its own copy (`settingsStore.forgetSettings`: `anora.settings`, the unsent changes, an older Anora's keys) and shows the app's own settings. Both doors | `test_remove_settings.py` 7 passed (red before the module and the route existed): everything named goes with the key and the folder, another program's keychain entry stays; a file Anora did not write and a folder in `logs/` stay; nothing removed when the folder is inside the project; the app log closed and its file removed; the route is a guarded write; the sidecar's `--remove-settings`. `verify_settings_file.cjs` (its last step): "Keep them" removes nothing, "Remove them" leaves only the planted `notes.txt` in the settings folder, this browser's copy is gone, the page and a reload show the app's theme, the project folder unchanged |
| The Windows uninstaller offers it | Tauri's NSIS uninstall page has one box, unticked by default; `windows/English.nsh` (Tauri's English strings, copied) relabels it "Remove Anora's settings (never your projects)", and `windows/hooks.nsh` (`installerHooks`) runs, when it is ticked and before the files are deleted, Tauri's own check that Anora is not running (Anora's window, then the sidecar's `python.exe`, which holds `logs\anora.log` open; Tauri runs it only after this hook, and its Cancel ends the uninstall, so the hook checks first and nothing is removed from an Anora that stays), then the sidecar with `--remove-settings` (the same `anora.userstate`, so the Credential Manager entry goes too), then deletes the same file names in `%APPDATA%\anora` by hand in case the sidecar could not run, and `RMDir` (never `/r`) the folder. Ticked, Tauri itself removes `%APPDATA%\org.anora.desktop` and `%LOCALAPPDATA%\org.anora.desktop` (the webview data). The uninstaller never names a project folder | cross-built (`build.sh windows`, x86_64-pc-windows-gnu): the generated `installer.nsi` includes `hooks.nsh` and its English strings carry the new label; makensis compiled it (`Anora_0.1.0_x64-setup.exe`, 175.5 MB, its sidecar not yet trimmed). Found on the way: Tauri writes a byte-order mark in front of a custom language file, so one saved with its own mark has two, and makensis stops at line 1 ("Invalid command"); `English.nsh` is saved without one. Not run: no Windows here |
| The webview data paths | Linux, seen: `~/.local/share/org.anora.desktop/` (`storage/`, `cookies`, `WebKitCache/`, `CacheStorage/`, `mediakeys/`, `hsts-storage.sqlite`) and `~/.cache/org.anora.desktop/downloads/` (a download waiting for its dialog); Anora's settings in `~/.config/anora/`. Windows and macOS, as Tauri's path documentation gives the app's folders (not seen): Windows `%LOCALAPPDATA%\org.anora.desktop\` (WebView2's `EBWebView`, the cache) and `%APPDATA%\org.anora.desktop\`; macOS `~/Library/WebKit/org.anora.desktop/`, `~/Library/Caches/org.anora.desktop/` and `~/Library/Application Support/org.anora.desktop/` | the Linux paths after `drive.py`'s run; the others are for Rauf's step 8 |

The manual's Uninstall page says all of this to the person (`manual/docs/uninstall.md`). On macOS and Linux nothing
removes Anora's settings at uninstall (no uninstaller runs): About's button does, before.

### The Linux `.deb` under 300 MB (`build_sidecar.sh`, `build.sh`)

The plan's budget is 300 MB for the installer; this branch's `.deb`, built before any change here, was 339.4 MB
(339,408,676 bytes). Each step below was measured on its own on the staged sidecar (a gzip -6 tar of
`desktop/build/sidecar/`, which is close to what Tauri's gzip `.deb` carries), one after the other, so each line
includes the ones above it:

| Step (each one cumulative) | Sidecar unpacked | gzip tar | Saved |
|---|---|---|---|
| none (python-build-standalone `install_only`) | 1,041.8 MB, 20,313 files | 329.8 MB | |
| the interpreter without its debug symbols (`install_only_stripped`, now `fetch_python.sh`'s default through `build_sidecar.sh`; `PBS_FLAVOR=install_only` for the full one) | 998.6 MB | 316.7 MB | 13.1 MB |
| the interpreter's parts the app never runs: Tk and Tcl, IDLE, turtle, 2to3, pydoc's topics, its test suite, ensurepip, pip, the C headers and manual pages | 965.0 MB, 16,727 files | 304.1 MB | 12.6 MB |
| every package's own `tests/` and `test/` folders | 845 MB, 10,763 files | 269.6 MB | 34.5 MB |
| pyarrow's Flight RPC and its S3, GCS, Azure and HDFS filesystems (Anora reads local Parquet only; `pyarrow.fs` imports each only if it is there), its C++ tests' module, and on Linux the two extra copies of each of its Python libraries under names nothing loads | 759 MB | 239.5 MB | 30.1 MB |
| C and C++ headers, Cython sources (`.pxd`, `.pyx`) and type stubs (`.pyi`) | 750.1 MB, 9,778 files | 237.8 MB | 1.7 MB |

Then the bundles, built with every step (`build.sh linux`):

| Bundle | Before | After |
|---|---|---|
| `.deb`, as Tauri writes it (gzip) | 339.4 MB | 245.9 MB |
| `.deb`, written again by `build.sh` with xz at level 9 (`dpkg-deb -Zxz -z9`; dpkg reads xz since 1.15.6) | | **155.8 MB** (155,821,784 bytes) |
| `.deb` Installed-Size | 1,032,614 KiB | 745,728 KiB (763.6 MB) |
| AppImage (squashfs, not repacked) | 416.7 MB (the spike's) | 333.7 MB |

Each step is a Call (what the app never runs is decided by reading the code, not by a rule in the plan). What covers
it: `build_sidecar.sh` now ends with an import check when the sidecar is built for the machine it runs on (every
module of Anora's, and pyarrow's Parquet, dataset, filesystem and CSV modules, rasterio, pyogrio, geopandas,
scipy.stats, statsmodels.api): "import check: every module imports"; `drive.py` on the release binary with the
trimmed sidecar: 39 ok, 0 failed, 2 seen; the `.deb` installed with `dpkg -i` (package `anora`), `drive.py` on
`/usr/bin/anora-desktop`: 39 ok, 0 failed, 2 seen (the start screen at 2.1 s), then `dpkg -r anora` left nothing.
`SIDECAR_KEEP_ALL=1` keeps everything. The AppImage is above the budget (333.7 MB), and the plan's budget names the
installer: on Linux the `.deb` is the installer, the AppImage the portable copy (Rauf, 27 December 2026: both ship, the AppImage over the budget and named as the larger download). The `.pyc` files are now
70.0 MB of the sidecar; not dropping them, since the start time depends on them. The Windows installer with the same
steps (cross-built here, `build.sh windows`): **122.5 MB** (122,505,598 bytes) against 175.5 MB, its sidecar 583.7 MB
and 9,927 files against 858.2 MB and 19,680; the import check cannot run there (a Windows sidecar on Linux), so the
Windows steps below are what check it.

Found on the way: `drive.py`'s outside links (`https://example.org/...`) reached the stand-in browser and the webview
stayed, but the sandbox's proxy saw two connections to `example.org` during the run: WebKitGTK seems to open a
connection to a link's host before the navigation rule refuses it (its preconnect); no page was loaded in the
webview. Not looked into further.

### The release workflow (`.github/workflows/desktop.yml`)

Built by hand only (`workflow_dispatch`: Run workflow), since each run is four long builds: the Linux `.deb` and
AppImage on ubuntu-22.04 (the oldest supported runner, so the `.deb` asks for the oldest glibc), the Windows NSIS
`.exe` on windows-latest with MSVC (`build.sh windows` builds natively there, not with mingw), and the macOS `.dmg` on
macos-14 (Apple silicon) and macos-15-intel (the plan names macos-13, which GitHub has retired). Each job builds the
map and the manual, runs `build.sh`, and keeps the installers with a `SHA256SUMS-<name>` file as the run's artifacts.
Run from a `v*` tag ("Use workflow from" the tag), it also attaches them to that tag's draft release, which it waits for
(up to 30 minutes) and never makes, since `release.yml`'s own `gh release create` on the tag's push would fail on a
release already there and leave the wheel off it; it refuses a tag other than `v` + `__version__` or `v` + the
installers' version in `tauri.conf.json` (which names their files and what they install; bump both at a release), and
a release that is already published.
Every installer is unsigned. Not run: the sandbox cannot run GitHub Actions; `actionlint` passes (exit 0, without
shellcheck). For macOS on the bash 3.2 that comes with it, `fetch_python.sh` no longer uses an associative array (its
pins unchanged) and checks with `shasum -a 256` where `sha256sum` is missing. A push of a tag does not start it (the
lane's rule for workflows added here: pull requests, pushes to main and by hand only); to build on each tag, add
`push: tags: ["v*"]` (Call).

## The installers built again at 576ce82 (28 December 2026)

Built from commit 576ce82 in a fresh worktree in this sandbox (Ubuntu 24.04, the tools listed under "What was
built"), the way desktop.yml's steps do it: web/dist (`npm run build`) and manual/site (`mkdocs build --strict`)
first, `npm ci` in `desktop/`, then `desktop/scripts/build.sh linux` (which stages the sidecar with
`build_sidecar.sh x86_64-unknown-linux-gnu`), then `build.sh windows`. desktop.yml itself has still never run.

| | `.deb` | AppImage | NSIS `.exe` (cross-built) |
|---|---|---|---|
| Size | **155,265,408 bytes** (after build.sh's xz pass; Tauri's gzip one: 234.04 MiB) | 333,220,344 bytes | **122,675,177 bytes** |
| SHA-256 (not kept) | `32acf25b79991bca…` | `bff66eb497f12661…` | `1d7af56730b46fb5…` |
| The sidecar staged | 741 MB (`du -sh`) | the same | 583,949,108 bytes |
| `build.sh`, wall clock | 7 min 18 s for both (`target/` empty; Cargo's crates already downloaded) | | 7 min 6 s |
| Other | Installed-Size 745,653 KiB; 11,051 entries; Depends `libwebkit2gtk-4.1-0, libgtk-3-0` | | the shell built for `x86_64-pc-windows-gnu` with mingw-w64 (build.sh's route on Linux) |

The sidecar's import check printed "import check: every module imports" (Linux; it cannot run on the Windows
sidecar). The Windows shell was not built with MSVC through `cargo-xwin`, as desktop.yml's Windows job would build it
natively: its first build downloads Microsoft's CRT and SDK from aka.ms, which the sandbox's proxy refused (403).
The shell built here asks for glibc 2.39 (its newest versioned symbol, `objdump -T`), this sandbox's; desktop.yml
builds on ubuntu-22.04 so that its `.deb` asks for the oldest. The `.deb`'s Depends names no libc6 version, so
nothing but where it is built keeps it off an older system (not tried on one).

`drive.py` on the AppImage, run as before (Xvfb, openbox as window manager, `dbus-run-session`): FUSE mounted it
this time, so it ran as built, without `APPIMAGE_EXTRACT_AND_RUN`. **41 ok, 0 failed, 2 seen**; the start screen at
4.1 s from the WebDriver session's start; the whole run 35.7 s. The save dialogs: a blob, a blob the page revokes at
once and the test's Python code from the server each opened the real GTK dialog titled "Save <the page's name>", and
each file landed where the name typed into it said (8, 8 and 3,627 characters); Escape in a fourth left the file
nowhere and nothing waiting in the app's cache; nothing landed in the working folder. The clipboard: "resolved; the
system clipboard holds 'anora door B'" (`xclip`). Also passed: the outside links reached the stand-in browser with
the webview staying, a `file:` link refused, the manual in the same window and back each way, a second launch exited
0 with one sidecar running, the start page's CSP refused an inline script. As before, the proxy saw two connections to
example.org during the run (the preconnect noted above); no page loaded.

`desktop/scripts/check_notices.sh` on the three real installers (the first time it met any; Tauri's own linuxdeploy
AppImages in `appimage/tools/` skipped), exit 0 in 6.7 s:

```
Anora_0.1.0_x64-setup.exe: THIRD_PARTY_NOTICES.txt and sbom.cdx.json beside sidecar/ in the installer's top folder
Anora_0.1.0_amd64.deb: THIRD_PARTY_NOTICES.txt and sbom.cdx.json beside sidecar/ in usr/lib/Anora
Anora_0.1.0_amd64.AppImage: THIRD_PARTY_NOTICES.txt and sbom.cdx.json beside sidecar/ in usr/lib/Anora
```

7-Zip lists the NSIS installer's files at its top (`$INSTDIR`), so the first run printed the `.exe`'s line ending in
"in " with no place; it now names the top folder (`test_desktop_notices.py`). The real `.deb` unpacked, its
`sbom.cdx.json` deleted and packed again: "no sbom.cdx.json beside its sidecar/ folder (usr/lib/Anora)", exit 1. The
AppImage's own sidecar (extracted, run on port 9988) served `manual/THIRD_PARTY_NOTICES.txt` and `manual/sbom.cdx.json`
byte for byte as bundled (the files Settings, About reads). The notices step wrote "111 required texts
not found" for the Linux sidecar (51 python-build-standalone, 32 crates, 24 npm, 4 PyPI packages not installed on
Linux), as docs/findings/licences.md lists them, and 118 for the Windows one (the 4 PyPI become 7: cryptography,
jeepney, pycparser, secretstorage and the three pyobjc packages are not installed on Windows; and 4 native libraries
that only Linux wheels carry). Not run: check_notices.sh on Windows (7-Zip's own listing there) and on macOS (the
`.app` and `hdiutil` for the `.dmg`).

Not tested at this head: the `.deb` installed with `dpkg -i` (done at the earlier head, above); the `.exe` run on
Windows, or the MSVC shell desktop.yml builds there; macOS (the `.app` and `.dmg`); signing (every bundle is
unsigned); desktop.yml on GitHub's runners.

## What was built

| Piece | What it does |
|---|---|
| `desktop/scripts/fetch_python.sh` | python-build-standalone 3.12.16, release `20261215`, `install_only`; the SHA-256 of each target's archive pinned from the release's `SHA256SUMS` (Linux x64, Windows x64, macOS arm64 and x64; the `install_only_stripped` builds too) |
| `desktop/scripts/build_sidecar.sh` | the sidecar in `desktop/build/sidecar/`: the interpreter; the repository's own wheel (`uv build --wheel`, with web/dist and manual/site inside, as `hatch_build.py` puts them); `uv export --frozen --extra geo --extra server` to a requirements file with hashes, installed with `uv pip install --require-hashes --target <site-packages> --python-platform <target>` (so the Windows and macOS sidecars are staged on Linux); every `.py` compiled ahead as unchecked-hash `.pyc` |
| `desktop/sidecar/anora_sidecar.py` | the entry the shell runs: `anora start --no-browser --port 8750` (the next free port up to 8799 when taken), which prints the start screen's one-time link; it stops when its input closes |
| `desktop/src-tauri/src/main.rs` | the shell: shows its own "Starting Anora" page, starts the sidecar (`python -I -X utf8 anora_sidecar.py`, input and output piped), reads its output to the one-time link and navigates its own webview there (never a browser, so the cookie `anora_<port>` lands in the webview); on the window's close it closes the sidecar's input, waits 8 s, then kills it; if the sidecar ends first, its page says so with the end of the error output |
| `desktop/scripts/build.sh` | `linux` (.deb, AppImage), `windows` (NSIS `.exe`, cross-built on Linux), `macos` (.app, .dmg, on a Mac); since 0.5 the `.deb` is written again with xz, and `windows` on Windows builds with MSVC |
| `desktop/scripts/drive.py` | drives the built app through its webview with tauri-driver and WebKitWebDriver |
| `desktop/scripts/measure.py` | sizes, start time, memory at idle, the close and the crash leaving no process |
| `tests/unit/test_door_b_sidecar.py` | the sidecar entry prints a one-time link that sets the cookie, stops when its input closes, and moves up a port when 8750 is taken |

Tools: Ubuntu 24.04.5, Rust 1.100.1, Tauri 2.13.1 (`@tauri-apps/cli` 2.13.1, wry 0.58.2), WebKitGTK 2.52.6
(`libwebkit2gtk-4.1-0`), uv 0.11.32, Node 22.24.0, tauri-driver 2.2.0; for Windows, mingw-w64 GCC 13 and NSIS 3.09
from apt.

## Checks and results

| Check | Result |
|---|---|
| `pytest tests/unit/test_door_b_sidecar.py -q` | 2 passed |
| `cargo test` in `desktop/src-tauri` (after review) | 4 passed: a line of output that is not UTF-8 neither ends the reading nor is dropped; the slow-start notice never replaces the message that the server ended; the one-time link found in its line |
| `build.sh linux` | built: `Anora_0.1.0_amd64.deb` and `Anora_0.1.0_amd64.AppImage`, unsigned |
| `drive.py` on the built app under Xvfb (openbox as window manager), the release binary and then the AppImage | 10 ok, 0 failed, each time: the start screen loaded in the webview from the sidecar at `http://127.0.0.1:8750/` with the one-time code gone from the address; Open the sample wrote the sample and opened it at `/p/2d81f2981997/` with its map idle and the bundled basemap loaded; a test posted from the page (OLS, two of the sample's variables) finished `done`, is in `GET api/analyses` as `#root-1`, and the Test section's Log, opened from the rail, shows it. Screenshots at each step (WebDriver's) |
| the `.deb` installed (`dpkg -i`) and started from `/usr/bin/anora-desktop` | starts (3 + 2 + 2 runs below); `dpkg -r` removes `/usr/lib/Anora` and leaves the user's state (below) |
| the shell killed outright (SIGKILL, as a crash) with the start screen open, 3 times | 0 processes left each time, 0.46 to 0.51 s after the kill (the sidecar sees its input close) |
| the window closed as a person closes it (`wmctrl -c`, the window manager's close), 13 times | 12 times 0 processes left after 0.51 to 0.56 s; **once** (the first start of the installed `.deb`) nothing closed in 30 s (shell, sidecar and both WebKit processes still running; `measure.py` killed them). Not reproduced in the next 12; cause not found |
| the sidecar killed (SIGKILL) under a running shell | the window shows "Anora's server stopped / Close this window and open Anora again."; closing it leaves no process |
| `build.sh windows` (cross-built on Linux) | see Windows below |
| `.dmg` | not built: it needs macOS (steps below) |

## Sizes

| | Linux x64 | Windows x64 (staged on Linux) |
|---|---|---|
| Installer | `.deb` 338.3 MB (gzip); AppImage 416.7 MB | NSIS `.exe` **175.3 MB** (solid LZMA), unsigned |
| Installed | 1,057 MB (`.deb` Installed-Size 1,032,614 KiB; `/usr/lib/Anora` 1,043 MB) | not installed |
| Shell binary | 5.7 MB (`anora-desktop`, release, LTO, stripped) | 5.4 MB `anora-desktop.exe` + 0.16 MB `WebView2Loader.dll` |
| Sidecar, unpacked | 1,041.7 MB, 21,353 files | 858.2 MB, 19,680 files |
| the interpreter without site-packages | 117.9 MB | 148.0 MB (86.9 MB of it `.pdb` debug files) |
| site-packages | 923.8 MB | 710.2 MB |
| largest packages (with their bundled `.libs`) | pyarrow 196.8; scipy 139.0; rasterio 122.4; pyogrio 106.3; pandas 77.1; numpy 64.8; statsmodels 59.6; pyproj 35.4; anora 22.8; dukpy 17.4; cryptography 16.0; pip 11.6 (MB) | scipy 135.1; rasterio 99.1; pyarrow 96.8; pandas 72.6; pyogrio 71.2; statsmodels 57.7; numpy 54.0; pyproj 27.6; anora 22.8; dukpy 12.1; pip 11.6; shapely 6.7 (MB) |
| the map (`anora/web`, web/dist) | 14.8 MB | the same |
| the manual (`anora/manual`, manual/site) | 2.2 MB | the same |
| compiled `.pyc` (all) | 137.5 MB | 136.0 MB |

The plan's installer budget is 300 MB (the performance table, "Installer (door B)"); the `.deb` is 338 MB, over it.
Where the size is, measured, not tried: rasterio and pyogrio each carry their own GDAL and PROJ (228 MB together on
Linux); pyarrow is 197 MB on Linux; the `.pyc` files are 138 MB; pip (11.6 MB) ships with python-build-standalone and
the app never runs it; the `install_only_stripped` interpreter unpacks to 91.6 MB against 199.4 MB (its
`python3.12` is 21.2 MB against 49.4 MB), and on Windows the `.pdb` files are 86.9 MB. Which to drop is 0.5's: done
in 0.5 (above, "The Linux `.deb` under 300 MB"); this table is the spike's.

## Start time and memory (Linux, Xvfb, software rendering)

The time is the shell's own line, from its `main` to the start screen's page loaded in the webview (the one-time
link redeemed and `/` loaded), on a throwaway HOME.

| | Median of 5 | Runs (ms) |
|---|---|---|
| Cold (the file cache dropped before each start, `echo 3 > /proc/sys/vm/drop_caches`) | **2,671 ms** | 2,702, 2,671, 2,485, 2,553, 2,697 |
| Warm (the release binary) | 1,506 ms | 1,600, 1,500, 1,527, 1,506, 1,496 |
| Warm (the installed `.deb`) | 1,585 ms (7 runs) | 1,668, 1,597, 1,584, 1,610, 1,549, 1,596, 1,575 |
| The AppImage, warm | 1,711 ms (one run) | — |

Two starts were much slower and are not in the table. The very first start of the freshly built release binary under
tauri-driver took 14.7 s to the sidecar's ready line (16.6 s to the page); it was not reproduced in any of the 22
starts after it, cold or warm, and its cause was not found. The AppImage in this sandbox has no FUSE, so it ran with
`APPIMAGE_EXTRACT_AND_RUN=1`, which unpacks all 1.7 GB to `/tmp` before each start: about 15 s before the shell's
`main` runs (16.5 s from the WebDriver session's start to the start screen, 1.7 s of it the shell's).

Memory at idle, 10 s after the start screen loaded (proportional set size, PSS, of every process of the app):
**621 MB** with the release binary (WebKitWebProcess 298, the sidecar's python 202, the shell 93, WebKitNetworkProcess
28 MB); 610 to 634 MB with the installed `.deb`.

## The webview: downloads, the clipboard and new windows (WebKitGTK)

`web/src` has 17 elements or calls that download a file (`a[download]` of an object URL in Data, Report, Settings,
ResultExtras, Course and `figure.ts`; `a[download]` of a server URL sent as an attachment in Export, Rounds,
ResultExtras and the code downloads of `api.ts`), 7 `navigator.clipboard.writeText` calls (ResultCard, Paper, App,
Report, Formula, Log, Plan), one `window.open` (the command palette's The manual) and four `target="_blank"` links
(the manual from Report and StudyHome; a source's file and licence in Panels). `drive.py` clicked one of each kind:

| Site | In the shell's webview |
|---|---|
| a blob download (`a[download]` of an object URL) | **no dialog, no notice**: WebKitGTK saved `door_b.csv` into the app's working folder. Run from a terminal that is wherever the terminal was; for the AppImage it was the AppImage's own temporary unpacked folder (`/tmp/appimage_extracted_…/usr/`), deleted when the app stops, so the file is lost; from a desktop launcher, the launcher's working folder (not tried) |
| a server download (sent as an attachment) | the same: `anora_test_root-1.py` saved silently into the working folder |
| `navigator.clipboard.writeText` from a click | works: the promise resolved and the system clipboard held the text (`xclip`) |
| `window.open` of the manual | **blocked silently**: `window.open` returned `null`, no window opened, the page stayed |
| an `a[target=_blank]` link | **nothing**: no window, the page stayed |

So every download and every new-window link needs the shell's help in 0.5 (the save dialogs of the plan's Door B
row; the manual and the sources' links opened in a window of the shell or in the system browser). Done in 0.5: the
section above. The clipboard
works on WebKitGTK; on WebView2 and WKWebView it was not tried. Also not done in the spike: the webview navigates to
any address a plain link names (no `on_navigation` rule), so a link to an outside page in the same window would
leave Anora with no way back but a restart (0.5's navigation rule, above).

The page keeps its own Content-Security-Policy (the server sends it); the shell's `app.security.csp` in
`tauri.conf.json` applies only to the shell's own "Starting Anora" page. The vision's "door B enforces it in the
shell" is not done (in 0.5 the shell's policy is strict for its own page and checked; Anora's page keeps the server's). Anora's page is given no access to the shell's commands (`capabilities/default.json` grants
nothing, and no remote origin is listed).

## Where the state goes (Linux, measured; Windows, read from the generated installer)

| State | Linux | Windows |
|---|---|---|
| the app | `/usr/bin/anora-desktop`, `/usr/lib/Anora/` (`.deb`) | `%LOCALAPPDATA%\Anora` (the installer script: `StrCpy $INSTDIR "$LOCALAPPDATA\${PRODUCTNAME}"`, `RequestExecutionLevel user`) |
| webview data (cookies, localStorage, cache) | `~/.local/share/org.anora.desktop/` (`storage/`, `cookies`, `WebKitCache/`, `CacheStorage/`, `hsts-storage.sqlite`; 3.4 MB after one start) | `%LOCALAPPDATA%\org.anora.desktop\` as far as known (WebView2's `EBWebView`), not seen |
| Anora's settings folder (`anora.ai.settings.folder()`) | `~/.config/anora/` (`logs/` after one start) | `%APPDATA%\anora\` |
| on uninstall | `dpkg -r` removed `/usr/lib/Anora` and `/usr/bin/anora-desktop`, and left both folders above | the uninstaller's "delete the application data" box removes `$APPDATA\org.anora.desktop` and `$LOCALAPPDATA\org.anora.desktop` (the identifier's folders), **not** `%APPDATA%\anora`, so the plan's "Remove Anora's settings, offered by the Windows uninstaller" needs its own uninstaller step (0.5, State and uninstall: done, above) |

localStorage is kept per origin, so per port: the sidecar asks for 8750 first so settings survive a restart. When
door A's `anora start` already holds 8750, door B gets 8751 and a second, empty set of settings (not tried: two
copies of the shell at once, which would also start two sidecars; a single-instance rule is 0.5's, done above).

## Windows (cross-built on Linux; not run)

(Since 0.5 the installer is 122.5 MB, the sidecar trimmed: above.) `desktop/scripts/build.sh windows` built
`Anora_0.1.0_x64-setup.exe`, **175.3 MB** (SHA-256
`4e982f37e0ca0044917402a28b507c14d96ec9fbd711fa6efb2ca7eea7eabe55`, not kept: no binary is committed), in 10 min 34 s
(makensis compressing 858 MB with solid LZMA took about 8 of them). The installer script Tauri generated says
`INSTALLMODE "currentUser"`, `RequestExecutionLevel user`, installs to `$LOCALAPPDATA\Anora`, and fetches the
WebView2 bootstrapper only if WebView2 is absent. The shell is `anora-desktop.exe` (5.4 MB) with `WebView2Loader.dll`;
the sidecar is python-build-standalone's `x86_64-pc-windows-msvc` build with the Windows wheels of uv.lock's pins,
installed on Linux by `uv pip install --python-platform x86_64-pc-windows-msvc`. Tauri warns that cross-platform
bundling is experimental. The installer is below the plan's 300 MB budget where the Linux `.deb` (gzip) is above it:
the Windows site-packages is 214 MB smaller (pyarrow's Windows wheel alone is 100 MB smaller) and NSIS compresses
harder.

Not done here, and why: the `.exe` cannot be run (no Windows); the MSVC route Tauri documents for cross-compiling
(`cargo-xwin`, target `x86_64-pc-windows-msvc`) downloads Microsoft's CRT and SDK at its first build, and the sandbox
cannot reach that host, so the shell was built for `x86_64-pc-windows-gnu` with mingw-w64 (Call), which needs
`WebView2Loader.dll` beside the `.exe` (the installer carries it). The sidecar's `python.exe` is python-build-standalone's
MSVC build either way.

What the plan's check must look at on the Windows laptop, on a non-admin account (Rauf):

1. Copy `Anora_0.1.0_x64-setup.exe` to the laptop; sign in as a standard (non-admin) user.
2. Run it. SmartScreen will say "Windows protected your PC" (unsigned): More info, Run anyway; note the exact text
   and whether Defender scans or quarantines anything (the sidecar's `python.exe`, `pythonw.exe` and the 19,680
   files). The installer must not ask for an administrator (it requests user level); time it.
3. Confirm it installed to `%LOCALAPPDATA%\Anora` and note its size (`Get-ChildItem -Recurse | Measure-Object
   -Sum Length`).
4. Start Anora from the Start menu, five times; each time note the seconds to the start screen (a stopwatch is
   enough), and whether a console window flashes (the shell starts `python.exe` with `CREATE_NO_WINDOW`).
   The WebView2 runtime: the installer downloads its bootstrapper if WebView2 is absent (`downloadBootstrapper`);
   note whether it was needed and whether it asked for an administrator.
5. Open the sample, run a test from New test, open the Log; try Export (a download: since 0.5, a save dialog
   proposing `<name>.zip`; the file lands where you pick, and Cancel leaves it nowhere), copy a link (the clipboard),
   The manual from the command palette and from Settings, About (both open the manual in the same window), a source's
   licence link in Data's panel (the system's browser opens it); start Anora a second time (the first window comes
   forward, no second `python.exe`).
6. Close the window; in Task Manager, no `python.exe` may be left. Then start Anora and end `anora-desktop.exe` with
   End task: `python.exe` must be gone within a few seconds.
7. Task Manager's memory for `anora-desktop.exe`, `msedgewebview2.exe` and `python.exe` at idle.
8. Note the folders in the state table above (`%LOCALAPPDATA%\org.anora.desktop`, `%APPDATA%\anora`); uninstall
   from Settings, Apps, with and without the box (since 0.5 "Remove Anora's settings (never your projects)"); note
   which folders remain, whether the `anora` entry is gone from Credential Manager (with the box), and that a project
   folder (the sample) is byte-identical before and after (`Get-FileHash -Algorithm SHA256` over its files). Once
   more with the box ticked and Anora open: "Anora is running! Click OK to kill it" comes before anything is removed;
   Cancel must leave Anora installed with its settings, the `anora` Credential Manager entry and `%APPDATA%\anora`
   all still there; OK must leave no `python.exe` and remove `%APPDATA%\anora\logs\anora.log` and the folder.
9. If time allows: the sample under `C:\Users\Müller` and in a OneDrive-synced Documents folder (the 0.5 row).

## macOS (not built: it needs a Mac)

On Rauf's Mac, in a clone with this branch:

```
xcode-select --install                                   # the compilers, if not there
curl --proto '=https' --tlsv1.2 -sSf https://sh.rustup.rs | sh   # Rust; then a new terminal
(cd web && npm ci && npm run build)                      # web/dist
uv run --only-group docs mkdocs build --strict -f manual/mkdocs.yml   # manual/site
desktop/scripts/build.sh macos                           # the .app and the .dmg for this Mac (arm64)
ls -l desktop/src-tauri/target/release/bundle/dmg/       # Anora_0.1.0_aarch64.dmg: note its size
```

For the Intel (x64) build on the same Mac: `rustup target add x86_64-apple-darwin`, then
`desktop/scripts/build_sidecar.sh x86_64-apple-darwin` and, in `desktop/`, `npx tauri build --target
x86_64-apple-darwin --bundles app,dmg` (build.sh does not do this one).

Then: open the `.dmg`, drag Anora to Applications, open it. It is unsigned and not notarised, so Gatekeeper refuses
it the first time: System Settings, Privacy & Security, Open Anyway (note the exact words; on older macOS, Control-
click, Open). If it is killed at once ("killed: 9" when run from a terminal), the binaries need at least an ad-hoc
signature: set `"bundle": {"macOS": {"signingIdentity": "-"}}` in `tauri.conf.json` and build again (not tried).
Measure five starts with
`/Applications/Anora.app/Contents/MacOS/anora-desktop 2>&1 | grep 'start screen loaded'` (Cmd-Q between runs);
memory in Activity Monitor (anora-desktop, its WebContent process and python3); after Cmd-Q and after
`kill -9` of `anora-desktop`, `pgrep -fl anora_sidecar` must print nothing. The webview data should be in
`~/Library/WebKit/org.anora.desktop` and `~/Library/Caches/org.anora.desktop` (not seen); Anora's settings in
`~/Library/Application Support/anora`. On macOS `build_sidecar.sh` keeps the interpreter's shared libraries, which it
drops on Linux, since it did not check whether macOS's `python3.12` needs them.

## What failed, or surprised, on the way

- Tauri copies a resource folder with its symbolic links followed, so `bin/python`, `bin/python3` and
  `lib/libpython3.12.so` each became a second copy (49 MB and 88 MB); `build_sidecar.sh` keeps the interpreter as
  `bin/python3` alone and, on Linux, where `python3.12` is linked statically, leaves out `libpython3.12.so` and
  `libpython3.so`.
- One `build.sh linux` failed in the AppImage step ("failed to run linuxdeploy") while the sidecar still held those
  shared libraries; with them left out it bundled. The cause was not isolated.
- The AppImage is 78 MB larger than the `.deb` and, without FUSE, unpacks 1.7 GB on each start.
- Downloads and new windows in the webview (above).
- Cross-building Windows' MSVC shell needs Microsoft's SDK download (above); the gnu shell built.
- Found in review, fixed, and checked on the Linux release binary with stand-in sidecars under Xvfb: (1) the shell
  read the sidecar's output with Rust's `lines()`, which stops at the first line that is not UTF-8, so the page said
  "Anora's server stopped" over a running server and the pipe was no longer drained. On Windows, Python writes a piped
  stdout in the ANSI code page when `-I` is set (it ignores `PYTHONUTF8`), so a folder under `C:\Users\Müller` or
  "Côte d'Ivoire" in `build_project`'s line would have done it, and a name outside the code page would have failed the
  build. The interpreter now runs with `-X utf8` (kept in isolated mode) and the shell decodes each line lossily
  (`each_line`). (2) The 120 s slow-start notice replaced "Anora could not start" and its error when the sidecar had
  already ended; the notice now shows only while it is still starting (`Phase`). Not checked on Windows.

## Calls (decision 8 is not ruled)

- Tauri 2; python-build-standalone 3.12.16 `install_only` (release 20261215), unstripped; the sidecar a plain resource
  folder run by the shell, not Tauri's `externalBin` (which wants one binary, not an interpreter with its library).
- The sidecar stops when its input closes (on every platform, no job object or process group needed); the shell
  waits 8 s after closing it, then kills.
- The first port 8750, so settings in localStorage survive a restart.
- NSIS with `installMode` `currentUser`; the Windows shell built for `x86_64-pc-windows-gnu` (above).
- Unsigned everywhere; the bundles' icons made from Anora's mark (`desktop/icon.svg`) at build time, not committed.
- Every `.py` compiled ahead as unchecked-hash `.pyc`, since an installed app's folder may not be writable.
