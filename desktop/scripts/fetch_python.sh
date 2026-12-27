#!/usr/bin/env bash
# Door B's interpreter (PLAN_1_0 0.3 spike; docs/findings/door_b_spike.md): download python-build-standalone 3.12
# (install_only) for one target, check its SHA-256 against the pin below, and unpack it into
# desktop/build/<target>/python. The release tag and every checksum are pinned here; they were read from the
# release's own SHA256SUMS. Usage: desktop/scripts/fetch_python.sh [TARGET] (default: this machine's); PBS_FLAVOR=
# install_only_stripped takes the build without debug symbols (the findings give both sizes). Downloads are kept in
# desktop/build/downloads, so a second run is offline.
set -euo pipefail
TAG=20261215
VERSION=3.12.16
FLAVOR=${PBS_FLAVOR:-install_only}
# key: the target, with -stripped for install_only_stripped (a case, not an associative array: macOS's own bash is 3.2)
pin() {
  case "$1" in
    x86_64-unknown-linux-gnu) echo bcf13b51a5db1de95ae4e72498c0d46f14dd79a7fee55b58cb7f4166687b9093 ;;
    x86_64-pc-windows-msvc) echo b5bd28026facbca690b9bd546d98e638a1fa9351298de0896f0d31073c4e7a81 ;;
    aarch64-apple-darwin) echo 8f49cf65aeaf5f9e412ba809c8fd298bdd062e51995dcbe68fc566d70495ead4 ;;
    x86_64-apple-darwin) echo b97d29d167d50b9e266b853edfcf8a2ff7923fb063cdf72c7e8f62e4ea9fc2f6 ;;
    x86_64-unknown-linux-gnu-stripped) echo 482ab7e324d42b0701f9ae88a8a86e9591b84a9a89d69e91d760796474609aad ;;
    x86_64-pc-windows-msvc-stripped) echo 51ce1061f62891598a63d3adefd55d4e6381ac82f2d2dbc7fe352511789831da ;;
    aarch64-apple-darwin-stripped) echo 608715a9847420a9928bdf8d2fb8138b85fdd688880a5f957c25513160597255 ;;
    x86_64-apple-darwin-stripped) echo c6383b7e07bfda82bde259e716b1a66b57e794601bc883c4a60a14d5685fa995 ;;
  esac
}
here=$(cd "$(dirname "$0")/.." && pwd)
case "$(uname -s)-$(uname -m)" in
  Linux-x86_64) host=x86_64-unknown-linux-gnu ;;
  Darwin-arm64) host=aarch64-apple-darwin ;;
  Darwin-x86_64) host=x86_64-apple-darwin ;;
  MINGW*|MSYS*|CYGWIN*) host=x86_64-pc-windows-msvc ;;
  *) host=unknown ;;
esac
target=${1:-$host}
case "$FLAVOR" in install_only) key=$target ;; install_only_stripped) key=$target-stripped ;;
  *) echo "PBS_FLAVOR is install_only or install_only_stripped" >&2; exit 2 ;; esac
sha=$(pin "$key")
[ -n "$sha" ] || { echo "no pinned python-build-standalone for target '$target'" >&2; exit 2; }
name="cpython-$VERSION+$TAG-$target-$FLAVOR.tar.gz"
mkdir -p "$here/build/downloads"
archive="$here/build/downloads/$name"
if [ ! -f "$archive" ]; then
  curl -fsSL --retry 3 -o "$archive.part" \
    "https://github.com/astral-sh/python-build-standalone/releases/download/$TAG/${name//+/%2B}"
  mv "$archive.part" "$archive"
fi
if command -v sha256sum >/dev/null; then got=$(sha256sum "$archive" | cut -d' ' -f1)
else got=$(shasum -a 256 "$archive" | cut -d' ' -f1); fi        # macOS
if [ "$got" != "$sha" ]; then
  echo "SHA-256 mismatch for $name: got $got, pinned $sha; the download is removed" >&2
  rm -f "$archive"; exit 1
fi
out="$here/build/$target"
rm -rf "$out/python"
mkdir -p "$out"
tar -xzf "$archive" -C "$out"         # the archive's one top folder is python/
echo "python-build-standalone $VERSION ($TAG, $FLAVOR) for $target in $out/python ($(du -sh "$out/python" | cut -f1))"
