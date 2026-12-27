#!/usr/bin/env bash
# Door B's bundles, unsigned (PLAN_1_0 0.3 spike; docs/findings/door_b_spike.md; decision 8, signing, is not ruled):
#   desktop/scripts/build.sh linux     on Linux: the .deb and the AppImage
#   desktop/scripts/build.sh windows   on Linux, cross-built: the per-user NSIS .exe (installMode currentUser)
#   desktop/scripts/build.sh macos     on a Mac: the .app and the .dmg for this Mac's architecture
# Needs: web/dist and manual/site built (build_sidecar.sh says how), uv, Node (npm ci here installs the Tauri CLI),
# Rust (rustup) and Tauri's prerequisites for the platform; for windows also mingw-w64 and nsis (apt) and the
# x86_64-pc-windows-gnu target (rustup target add), since the MSVC route (cargo-xwin) downloads Microsoft's CRT and
# SDK from aka.ms at its first build. The bundles land in desktop/src-tauri/target/**/release/bundle/.
set -euo pipefail
here=$(cd "$(dirname "$0")/.." && pwd)
what=${1:-}
cd "$here"
[ -d node_modules/@tauri-apps/cli ] || npm ci --no-audit --no-fund
case "$what" in
  linux)
    scripts/build_sidecar.sh x86_64-unknown-linux-gnu
    npx tauri icon icon.svg -o src-tauri/icons >/dev/null
    npx tauri build --bundles deb,appimage ;;
  windows)
    scripts/build_sidecar.sh x86_64-pc-windows-msvc
    npx tauri icon icon.svg -o src-tauri/icons >/dev/null
    npx tauri build --target x86_64-pc-windows-gnu --bundles nsis ;;
  macos)
    scripts/build_sidecar.sh
    npx tauri icon icon.svg -o src-tauri/icons >/dev/null
    npx tauri build --bundles app,dmg ;;
  *) echo "usage: desktop/scripts/build.sh linux|windows|macos" >&2; exit 2 ;;
esac
