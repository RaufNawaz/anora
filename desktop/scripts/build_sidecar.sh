#!/usr/bin/env bash
# Door B's sidecar (PLAN_1_0 0.3 spike; docs/findings/door_b_spike.md): python-build-standalone 3.12 with Anora's
# locked environment installed into it, staged in desktop/build/sidecar/ for the Tauri shell to bundle as a resource:
#   sidecar/python/            the interpreter (fetch_python.sh), Anora and its locked dependencies in its site-packages
#   sidecar/anora_sidecar.py   the entry the shell runs (desktop/sidecar/anora_sidecar.py)
# The wheel is the repository's own (hatch_build.py: web/dist and manual/site inside, so both must be built, as
# tools/check_wheel.sh asks); the dependencies are uv.lock's pins with their hashes (uv export --frozen --extra geo
# --extra server), installed with --require-hashes for the target's platform, so a Windows or macOS sidecar can be
# staged on Linux. Every .py is compiled ahead (unchecked-hash .pyc files), since an installed app's folder may not be
# writable and the interpreter would otherwise compile the standard library and every package at each start.
# Usage: desktop/scripts/build_sidecar.sh [TARGET]   (default: this machine's; PBS_FLAVOR as fetch_python.sh takes it)
set -euo pipefail
here=$(cd "$(dirname "$0")/.." && pwd)
root=$(cd "$here/.." && pwd)
target=${1:-}
if [ -z "$target" ]; then
  case "$(uname -s)-$(uname -m)" in
    Linux-x86_64) target=x86_64-unknown-linux-gnu ;; Darwin-arm64) target=aarch64-apple-darwin ;;
    Darwin-x86_64) target=x86_64-apple-darwin ;; *) target=x86_64-pc-windows-msvc ;;
  esac
fi
command -v uv >/dev/null || { echo "uv is needed (https://docs.astral.sh/uv/)" >&2; exit 1; }
[ -f "$root/web/dist/index.html" ] || { echo "web/dist is not built: run npm ci and npm run build in web/" >&2; exit 1; }
[ -f "$root/manual/site/index.html" ] || {
  echo "the manual is not built: uv run --only-group docs mkdocs build --strict -f manual/mkdocs.yml" >&2; exit 1; }

# the interpreter without its debug symbols (install_only_stripped; PBS_FLAVOR=install_only for the full one)
export PBS_FLAVOR=${PBS_FLAVOR:-install_only_stripped}
"$here/scripts/fetch_python.sh" "$target"
stage="$here/build/sidecar"
rm -rf "$stage" && mkdir -p "$stage"
cp -a "$here/build/$target/python" "$stage/python"
case "$target" in
  *windows*) site="$stage/python/Lib/site-packages" ;;
  *) site="$stage/python/lib/python3.12/site-packages" ;;
esac
# Tauri copies a resource folder with its symbolic links followed, so each link became a second copy: bin/python
# and bin/python3 (links to the 49 MB python3.12) and lib/libpython3.12.so. On macOS and Linux the interpreter is
# kept as bin/python3 alone (the shell runs it), without the scripts beside it (pip, idle, 2to3, pydoc: their first
# lines name the build machine's path). On Linux, python3.12 is linked statically (ldd lists no libpython), so the
# shared libraries, for programs that embed Python, are left out (libpython3.12.so, 87.6 MB, and libpython3.so, which
# needs it); on macOS this is not checked, so they stay.
case "$target" in
  *windows*) ;;
  *) (cd "$stage/python/bin" && rm -f python python3 2to3* idle3* pip* pydoc3* python3*-config && mv python3.12 python3)
     case "$target" in *linux*) rm -f "$stage"/python/lib/libpython3*.so* ;; esac ;;
esac
# _dbm links Berkeley DB under the Sleepycat licence, a copyleft (PYTHON.json, Linux only); neither Anora nor its locked
# dependencies import dbm.ndbm or shelve, and dbm falls back to dbm.dumb (docs/findings/licences.md; LEFT_OUT in
# tools/release/licences.py)
find "$stage/python" -path "*lib-dynload*" -name "_dbm.*" -delete

rm -rf "$here/build/wheel" && mkdir -p "$here/build/wheel"
(cd "$root" && uv build --wheel -q -o "$here/build/wheel")
wheel=$(ls "$here"/build/wheel/anora-*-py3-none-any.whl)
(cd "$root" && uv export --frozen --format requirements-txt --extra geo --extra server --no-emit-project \
  --no-header -q -o "$here/build/requirements.txt")

pip=(uv pip install -q --target "$site" --python-platform "$target" --python-version 3.12 --no-config)
"${pip[@]}" --require-hashes -r "$here/build/requirements.txt"
"${pip[@]}" --no-deps "$wheel"
rm -rf "$site/bin"                  # console scripts written for --target: the shell runs anora_sidecar.py instead
cp "$here/sidecar/anora_sidecar.py" "$stage/anora_sidecar.py"

# What the app never runs is left out, so the Linux .deb fits the plan's 300 MB (PLAN_1_0 0.5 DOORB-05; what each part
# saved is in docs/findings/door_b_spike.md, "Sizes"); SIDECAR_KEEP_ALL=1 keeps everything. drive.py on the built app
# (the start screen, the sample, a test logged and its code downloaded) and the import check below cover what stays.
case "$target" in *windows*) lib="$stage/python/Lib" ;; *) lib="$stage/python/lib/python3.12" ;; esac
if [ -z "${SIDECAR_KEEP_ALL:-}" ]; then
  # the interpreter's Tk (and Tcl), IDLE, turtle, 2to3, pydoc's topics, its test suite, ensurepip and pip (the app
  # installs nothing), and its C headers and manual pages
  rm -rf "$lib"/{idlelib,tkinter,turtledemo,turtle.py,ensurepip,lib2to3,pydoc_data,test} "$lib"/lib-dynload/_tkinter.* \
    "$stage"/python/{include,share,tcl} "$stage"/python/lib/{tcl,tk,itcl,thread}[0-9]* "$stage"/python/lib/lib{tcl,tk}* \
    "$stage"/python/DLLs/{_tkinter.*,tcl*.dll,tk*.dll} "$site"/pip "$site"/pip-*.dist-info
  # every package's own tests
  find "$site" -depth -type d \( -name tests -o -name test \) -exec rm -rf {} +
  # pyarrow's Flight RPC and its S3, GCS, Azure and HDFS filesystems, which Anora never uses (local Parquet only;
  # pyarrow.fs imports each only if it can), its C++ tests' module, and, on Linux, the two extra copies of each of its
  # Python libraries under names nothing loads (its modules load libarrow_python*.so.<version>)
  rm -f "$site"/pyarrow/{_flight,_s3fs,_gcsfs,_azurefs,_hdfs,_pyarrow_cpp_tests}.* \
    "$site"/pyarrow/{lib,}arrow_{flight,s3,gcs,azure,python_flight}[.-]*
  case "$target" in *linux*) rm -f "$site"/pyarrow/libarrow_python*.so "$site"/pyarrow/libarrow_python*.so.*.*.* ;; esac
  # C and C++ headers, Cython sources and type stubs: for building against a package, never for running it
  find "$site" -depth -type d -name include -exec rm -rf {} +
  find "$site" -type f \( -name '*.pxd' -o -name '*.pyx' -o -name '*.pyi' -o -name '*.h' -o -name '*.hpp' \) -delete
fi

# compile ahead with an interpreter of the same version (a .pyc depends on the version, not the platform): this
# machine's, as fetch_python.sh unpacks it
case "$(uname -s)" in
  MINGW*|MSYS*|CYGWIN*) py="$here/build/x86_64-pc-windows-msvc/python/python.exe" ;;
  *) py="$here/build/$(uname -m | sed 's/arm64/aarch64/')-$(uname -s | sed 's/Linux/unknown-linux-gnu/;s/Darwin/apple-darwin/')/python/bin/python3" ;;
esac
[ -x "$py" ] || { "$here/scripts/fetch_python.sh" >/dev/null; }
"$py" -I -m compileall -q -j 0 --invalidation-mode unchecked-hash "$lib" >/dev/null || true   # a few test files
                                                                     # in the standard library do not compile; fine
# the import check: built for this machine, the staged interpreter imports every module of Anora's and the packages it
# loads only when asked (pyarrow's Parquet, dataset and filesystem modules, rasterio, pyogrio)
case "$(uname -s)" in MINGW*|MSYS*|CYGWIN*) staged="$stage/python/python.exe" ;; *) staged="$stage/python/bin/python3" ;; esac
if [ "$("$py" -I -c 'import sysconfig; print(sysconfig.get_platform())')" = \
     "$("$staged" -I -c 'import sysconfig; print(sysconfig.get_platform())' 2>/dev/null || true)" ]; then
  "$staged" -I -X utf8 -c '
import importlib, pkgutil, anora
bad = []
for m in [i.name for i in pkgutil.walk_packages(anora.__path__, "anora.")] + ["pyarrow.parquet", "pyarrow.dataset",
          "pyarrow.fs", "pyarrow.csv", "rasterio", "pyogrio", "geopandas", "scipy.stats", "statsmodels.api"]:
    try:
        importlib.import_module(m)
    except Exception as e:
        bad.append(f"{m}: {type(e).__name__}: {e}")
print("import check:", "every module imports" if not bad else "FAILED\n" + "\n".join(bad))
raise SystemExit(1 if bad else 0)'
fi
# the third-party notices and the SBOM of what this sidecar holds (decision 9; tools/release/licences.py), read from its
# own site-packages now that its packages are installed and trimmed; tauri.conf.json puts both at the top of every
# installer's resource folder, beside sidecar/ (desktop/scripts/check_notices.sh checks the installers)
"$py" -I -X utf8 "$root/tools/release/licences.py" notices desktop --site "$site" --out "$root/build/licences/desktop"
echo "sidecar for $target staged in $stage: $(du -sh "$stage" | cut -f1); $(basename "$wheel")"
