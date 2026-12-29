#!/usr/bin/env bash
# Door A's check (docs/PLAN_1_0.md A1): build the wheel with the map inside, install it as a uv tool into a fresh
# folder with the constraints file, write the sample (`anora demo`), serve it (`anora open`) and fetch the page.
# A3 and the 1.0 gate's "a fresh machine to the sample's first result": before serving, the installed anora alone
# (PYTHONPATH unset, in WORK_DIR, which must be outside the checkout) reruns the sample's first logged test in Python,
# exports the package as a zip and verifies it with Python; a copy with one logged estimate changed and sealed again
# (tools/release/change_estimate.py) must fail. Prints each step's seconds and those from the install to the first pass.
# Usage: tools/check_wheel.sh [WORK_DIR]; ANORA_CHECK_PORT picks the port (default 8750); ANORA_WHEEL and
# ANORA_CONSTRAINTS check files already built (the release's) instead of building them. Needs uv, curl, a built
# web/dist and a built manual (manual/site), whose first page /manual/ must serve. Leaves the checkout unchanged:
# without uv.lock, a copy of pyproject.toml is locked in WORK_DIR, and the src/anora/_build.py it writes is removed.
set -euo pipefail
root=$(cd "$(dirname "$0")/.." && pwd)
work=${1:-$(mktemp -d)}
mkdir -p "$work" && work=$(cd "$work" && pwd)
case "$work/" in "$root/"*) echo "WORK_DIR must be outside the checkout ($root), so only the installed wheel runs" >&2; exit 1;; esac
now() { if [ -n "${EPOCHREALTIME:-}" ]; then echo "${EPOCHREALTIME/,/.}"; else python3 -c 'import time; print(time.time())'; fi; }
since() { awk -v a="$1" -v b="$(now)" 'BEGIN { printf "%.1f", b - a }'; }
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
t0=$(now)
uv tool install --python 3.12 "anora[geo,server] @ $whl" --constraints "$constraints"
times="install $(since "$t0")"
unset PYTHONPATH   # from here only the installed wheel: nothing of a checkout's src/ is on the path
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
t=$(now)
"$work/bin/anora" demo "$work/sample"
times="$times, demo $(since "$t")"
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
# A3, the 1.0 gate: the sample's first logged test rerun in Python, by the installed anora alone
where=$("$py" -c 'import anora; print(anora.__file__)')
case "$where" in "$work/tools/"*) ;; *) echo "anora is imported from $where, not from the wheel in $work/tools" >&2; exit 1;; esac
first=$("$py" -c 'import json, sys
print(next(e["id"] for e in map(json.loads, open(sys.argv[1], encoding="utf-8")) if e.get("id") and e.get("terms")))' \
  "$work/sample/analyses/log.jsonl")
t=$(now)
if ! "$work/bin/anora" run "$first" --lang python --project "$work/sample" 2>&1 | tee "$work/run.log" ||
    ! grep -q '^pass  *Python agrees' "$work/run.log"; then
  echo "the installed anora did not rerun the sample's test $first in Python with a pass line (above)" >&2; exit 1
fi
to_pass=$(since "$t0") && times="$times, run $(since "$t")"
# the replication package as a zip, and `anora verify` on it with Python: every test's script rerun and compared
t=$(now)
"$work/bin/anora" export "$work/package" --zip --project "$work/sample"
[ -f "$work/package.zip" ] || { echo "anora export --zip wrote no $work/package.zip" >&2; exit 1; }
times="$times, export $(since "$t")" && t=$(now)
if ! "$work/bin/anora" verify "$work/package.zip" --lang python 2>&1 | tee "$work/verify.log" ||
    [ "$(tail -n 1 "$work/verify.log")" != "Nothing failed." ] || ! grep -q "^pass  *run python #$first:" "$work/verify.log"; then
  echo "anora verify did not pass the sample's package with Python, its test $first rerun (above)" >&2; exit 1
fi
times="$times, verify $(since "$t")" && t=$(now)
# the negative control: a copy with test $first's estimate changed, its log sealed again and its MANIFEST.sha256
# written again, so the files and the chain pass and only the rerun can tell; it must fail, on that rerun
mkdir "$work/changed" && unzip -q "$work/package.zip" -d "$work/changed"
forged=$(dirname "$(ls "$work"/changed/*/MANIFEST.sha256)")
"$py" -I "$root/tools/release/change_estimate.py" "$forged" "$first"
if "$work/bin/anora" verify "$forged" --lang python > "$work/changed.log" 2>&1 ||
    ! grep -q "^FAIL  *run python #$first:" "$work/changed.log" || ! grep -q '^pass  *files:' "$work/changed.log" ||
    ! grep -q '^pass  *chain:' "$work/changed.log"; then
  echo "anora verify did not fail the copy with test $first's estimate changed on its rerun alone:" >&2
  cat "$work/changed.log" >&2; exit 1
fi
grep '^FAIL' "$work/changed.log"
times="$times, verify of the changed copy (exit 1, as it must) $(since "$t")"
if curl -s -o /dev/null "http://127.0.0.1:$port/"; then   # else another server's page could pass for this one's
  echo "port $port is in use: stop what serves it, or set ANORA_CHECK_PORT" >&2; exit 1
fi
t=$(now)
"$work/bin/anora" open --project "$work/sample" --port "$port" --no-browser > "$work/open.log" 2>&1 &
pid=$!
trap 'kill $pid 2>/dev/null && wait $pid 2>/dev/null || true' EXIT
for _ in $(seq 1 60); do curl -sf "http://127.0.0.1:$port/" -o "$work/index.html" && break; sleep 1; done
if ! grep -q '<div id="root">' "$work/index.html" 2>/dev/null; then
  echo "anora open did not serve the map:" >&2; cat "$work/open.log" >&2; exit 1
fi
times="$times, open to the page $(since "$t")"
# the page came from this process: it still runs, and it serves the sample's project
if ! kill -0 "$pid" 2>/dev/null || ! curl -sf "http://127.0.0.1:$port/api/project" | grep -q 'Sample country (made up for the sample)'; then
  echo "the page did not come from this anora open:" >&2; cat "$work/open.log" >&2; exit 1
fi
# the manual, from the wheel's anora/manual: its first page, as built
if ! curl -sf "http://127.0.0.1:$port/manual/" | grep -q "<h1 id=\"anoras-manual\">Anora's manual</h1>"; then
  echo "anora open did not serve the manual at /manual/:" >&2; cat "$work/open.log" >&2; exit 1
fi
echo "seconds: $times; from the start of the install to the first pass line $to_pass"
echo "$(basename "$whl"): $(wc -c < "$whl") bytes, $(unzip -l "$whl" | grep -c ' anora/web/') files of the map and" \
  "$(unzip -l "$whl" | grep -c ' anora/manual/') of the manual inside; anora open served both from the installed wheel"
