#!/usr/bin/env bash
# Door A's check (docs/PLAN_1_0.md A1): build the wheel with the map inside, install it as a uv tool into a fresh
# folder with the constraints file, write the sample (`anora demo`), serve it (`anora open`) and fetch the page.
# Usage: tools/check_wheel.sh [WORK_DIR]; ANORA_CHECK_PORT picks the port (default 8750); ANORA_WHEEL and
# ANORA_CONSTRAINTS check files already built (the release's) instead of building them. Needs uv, curl, a built
# web/dist and a built manual (manual/site), whose first page /manual/ must serve. Leaves the checkout unchanged:
# without uv.lock, a copy of pyproject.toml is locked in WORK_DIR, and the src/anora/_build.py it writes is removed.
set -euo pipefail
root=$(cd "$(dirname "$0")/.." && pwd)
work=${1:-$(mktemp -d)}
mkdir -p "$work" && work=$(cd "$work" && pwd)
port=${ANORA_CHECK_PORT:-8750}
cd "$root"
[ -f web/dist/index.html ] || { echo "web/dist is not built: run npm ci and npm run build in web/" >&2; exit 1; }
[ -f manual/site/index.html ] || { echo "the manual is not built: uv run --only-group docs mkdocs build -f manual/mkdocs.yml" >&2; exit 1; }
if [ -n "${ANORA_WHEEL:-}" ]; then
  whl=$(cd "$(dirname "$ANORA_WHEEL")" && pwd)/$(basename "$ANORA_WHEEL")
else
  written=""   # A2: else the wheel says "from a checkout". One written here is removed after, or this checkout
  if [ ! -f src/anora/_build.py ]; then   # would report itself as that build; one already there (CI's) stays
    written="$root/src/anora/_build.py" && trap 'rm -f "$written"' EXIT && python3 tools/release/write_build.py
  fi
  uv build --wheel -o "$work/dist"
  if [ -n "$written" ]; then rm -f "$written" && trap - EXIT; fi
  whl=$(ls "$work"/dist/anora-*-py3-none-any.whl)
fi
constraints=${ANORA_CONSTRAINTS:-$work/dist/constraints.txt}
if [ -z "${ANORA_CONSTRAINTS:-}" ]; then
  lockdir="$root"
  if [ ! -f uv.lock ]; then
    lockdir="$work/lock" && mkdir -p "$lockdir" && cp pyproject.toml "$lockdir/" && (cd "$lockdir" && uv lock --python 3.12)
  fi
  mkdir -p "$work/dist"
  (cd "$lockdir" && uv export --locked --format requirements-txt --no-hashes --extra geo --extra server --no-emit-project \
    -o "$constraints")
fi
export UV_TOOL_DIR="$work/tools" UV_TOOL_BIN_DIR="$work/bin"
uv tool install --python 3.12 "anora[geo,server] @ $whl" --constraints "$constraints"
# A2: the installed anora names this checkout's version (as web/package.json and the wheel's metadata do), its commit
# and its uv.lock, 12 hex each
py="$work/tools/anora/bin/python"
version=$(sed -n 's/^__version__ = "\(.*\)"$/\1/p' src/anora/__init__.py)
lock=$("$py" -c 'import hashlib, sys; print(hashlib.sha256(open(sys.argv[1], "rb").read()).hexdigest())' uv.lock)
commit=$(git rev-parse HEAD)
want="anora $version (commit ${commit:0:12}, lock ${lock:0:12})"
got=$("$work/bin/anora" --version)
if [ "$got" != "$want" ] || ! grep -q "^  \"version\": \"$version\",$" web/package.json || ! "$py" -c \
    'import anora, importlib.metadata as m; from packaging.version import Version as V; assert V(m.version("anora")) == V(anora.__version__)'; then
  echo "the installed wheel says '$got' (metadata $("$py" -c 'import importlib.metadata as m; print(m.version("anora"))')); this checkout is '$want'" >&2
  exit 1
fi
# decision 9: the wheel carries this version's third-party notices and SBOM (tools/release/licences.py notices wheel)
if [ "$(unzip -p "$whl" anora/THIRD_PARTY_NOTICES.txt | head -n 1)" != "Third-party software in Anora $version (wheel)" ] ||
    ! unzip -p "$whl" anora/sbom.cdx.json | "$py" -c 'import json, sys; b = json.load(sys.stdin)
sys.exit(b["bomFormat"] != "CycloneDX" or b["metadata"]["component"]["version"] != sys.argv[1])' "$version"; then
  echo "the wheel lacks this version's anora/THIRD_PARTY_NOTICES.txt or anora/sbom.cdx.json: run" \
    "tools/release/licences.py notices wheel before the build" >&2; exit 1
fi
cd "$work"
"$work/bin/anora" demo "$work/sample"
# A12: the demo's first append to its fresh log is preceded by an "opened-by" event naming this build, whole
if ! "$py" - "$work/sample/analyses/log.jsonl" "$version" "$commit" "$lock" <<'PY'
import json, sys
log, *want = sys.argv[1:]
lines = [json.loads(x) for x in open(log, encoding="utf-8")]
ev = lines[1] if len(lines) > 1 else {}
sys.exit(0 if ev.get("event") == "opened-by" and [ev.get(k) for k in ("version", "commit", "lock")] == want else 1)
PY
then
  echo "the sample's log does not begin with an opened-by event naming $version, commit $commit, lock $lock:" >&2
  head -n 2 "$work/sample/analyses/log.jsonl" >&2; exit 1
fi
if curl -s -o /dev/null "http://127.0.0.1:$port/"; then   # else another server's page could pass for this one's
  echo "port $port is in use: stop what serves it, or set ANORA_CHECK_PORT" >&2; exit 1
fi
"$work/bin/anora" open --project "$work/sample" --port "$port" --no-browser > "$work/open.log" 2>&1 &
pid=$!
trap 'kill $pid 2>/dev/null && wait $pid 2>/dev/null || true' EXIT
for _ in $(seq 1 60); do curl -sf "http://127.0.0.1:$port/" -o "$work/index.html" && break; sleep 1; done
if ! grep -q '<div id="root">' "$work/index.html" 2>/dev/null; then
  echo "anora open did not serve the map:" >&2; cat "$work/open.log" >&2; exit 1
fi
# the page came from this process: it still runs, and it serves the sample's project
if ! kill -0 "$pid" 2>/dev/null || ! curl -sf "http://127.0.0.1:$port/api/project" | grep -q 'Sample country (made up for the sample)'; then
  echo "the page did not come from this anora open:" >&2; cat "$work/open.log" >&2; exit 1
fi
# the manual, from the wheel's anora/manual: its first page, as built
if ! curl -sf "http://127.0.0.1:$port/manual/" | grep -q "<h1 id=\"anoras-manual\">Anora's manual</h1>"; then
  echo "anora open did not serve the manual at /manual/:" >&2; cat "$work/open.log" >&2; exit 1
fi
echo "$(basename "$whl"): $(wc -c < "$whl") bytes, $(unzip -l "$whl" | grep -c ' anora/web/') files of the map and" \
  "$(unzip -l "$whl" | grep -c ' anora/manual/') of the manual inside; anora open served both from the installed wheel"
