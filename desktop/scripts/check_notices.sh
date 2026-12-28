#!/usr/bin/env bash
# Every installer carries the third-party notices and the SBOM (PLAN_1_0 0.5, the licence task; decision 9): in each
# bundle under DIR (default desktop/src-tauri/target), THIRD_PARTY_NOTICES.txt and sbom.cdx.json must sit at the top
# of the app's resource folder, beside sidecar/, where tauri.conf.json puts them and the sidecar looks for them
# (ANORA_NOTICES, desktop/sidecar/anora_sidecar.py). Each installer is looked into, not its build folder: the .deb
# (dpkg-deb), the AppImage (extracted; not Tauri's own linuxdeploy AppImages in appimage/tools/), the NSIS .exe
# (7-Zip's listing), the macOS .app and the .dmg (mounted). Exits 1 when one lacks either file, or when no installer
# is found. .github/workflows/desktop.yml runs it before the upload. Usage: desktop/scripts/check_notices.sh [DIR]
set -euo pipefail
dir=$(cd "${1:-$(dirname "$0")/../src-tauri/target}" && pwd)       # absolute: the AppImage is run from elsewhere
bad=0 seen=0

# $1: the installer's files, one path a line; $2: its name
holds() {
  local side top f where
  side=$(grep -m1 '/sidecar/anora_sidecar\.py$' <<<"$1") || { echo "$2: no sidecar/anora_sidecar.py inside" >&2; return 1; }
  top=${side%/sidecar/anora_sidecar.py}
  where=${top#/} && where=${where:-"the installer's top folder"}     # an NSIS .exe lists $INSTDIR's files at its top
  for f in THIRD_PARTY_NOTICES.txt sbom.cdx.json; do
    grep -qxF "$top/$f" <<<"$1" || { echo "$2: no $f beside its sidecar/ folder ($where)" >&2; return 1; }
  done
  echo "$2: THIRD_PARTY_NOTICES.txt and sbom.cdx.json beside sidecar/ in $where"
}

# each path with a leading slash and forward slashes, so a listing's top level and Windows' separators compare alike
# (and without the carriage return 7-Zip ends each line with on Windows)
paths() { tr '\\' '/' | tr -d '\r' | sed 's|^\./|/|; s|^\([^/]\)|/\1|'; }

while IFS= read -r -d '' f; do
  seen=$((seen + 1))
  case "$f" in
    *.deb) list=$(dpkg-deb -c "$f" | awk '{print $NF}' | paths) ;;
    *.AppImage)
      tmp=$(mktemp -d)
      chmod +x "$f"
      (cd "$tmp" && "$f" --appimage-extract >/dev/null)
      list=$(cd "$tmp/squashfs-root" && find . | paths)
      rm -rf "$tmp" ;;
    *.exe) list=$(7z l -slt "$f" | sed -n 's/^Path = //p' | paths) ;;
    *.app) list=$(cd "$f" && find . | paths) ;;
    *.dmg)
      mnt=$(mktemp -d)
      hdiutil attach -nobrowse -readonly -mountpoint "$mnt" "$f" >/dev/null
      list=$(cd "$mnt" && find . | paths)
      hdiutil detach "$mnt" >/dev/null ;;
  esac
  holds "$list" "$(basename "$f")" || bad=1
done < <(find "$dir" -path '*/release/bundle/*' \( \( -type f \( -name '*.deb' -o -name '*.AppImage' \
  -o -name '*-setup.exe' -o -name '*.dmg' \) -not -name 'rw.*' -not -path '*/appimage/tools/*' \) \
  -o \( -type d -name '*.app' -prune \) \) -print0)

[ "$seen" -gt 0 ] || { echo "no installer found under $dir" >&2; exit 1; }
exit "$bad"
