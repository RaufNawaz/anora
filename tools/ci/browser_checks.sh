#!/usr/bin/env bash
# Every browser check that runs on the CI project, each on a fresh copy of it with its own server, one after another
# (docs/PLAN_1_0.md F2, F5; ci.yml's and nightly.yml's browser jobs run this):
#
#   tools/ci/browser_checks.sh BASE OUT [SCRIPT ...]
#
# BASE is the CI project, `anora demo`'s sample (never written to: each check gets `cp -r` of it, as the write-type
# scripts' headers require); OUT holds the copies, the server logs and the screenshots, one folder per script.
# Without SCRIPT, every one in CHECKS. Each script's own summary line is printed at the end; the exit is 1
# naming every script that failed (or whose server did not start), else 0.
#
# How each copy is prepared, from the scripts' headers:
#   bare (nothing imported): the thirteen that import their own datasets: verify_care, verify_conjecture (with a
#     throwaway settings folder, so it meets the initials prompt and answers VERIFY_INITIALS, default zq), verify_data,
#     verify_extras, verify_maps, verify_paper (whose copy is also a git repository with one commit and its own
#     committer, for "Commit and record"), verify_paper_lines_crosswalk, verify_plan, verify_plate, verify_p_rule
#     (the fixture's few units), verify_parent_map (the fixture's parents file), verify_follow and verify_exports
#     (which writes the person's CSS into its throwaway settings folder, and puts it back);
#   the fixture's datasets imported first (`node web/scripts/fixture.cjs <url>`): verify.cjs and verify_a11y (so the
#     toolbar's Data picker and the datasets' pages are on what they measure and scan; axe_baseline.json was recorded
#     on a project with datasets), verify_forced_colors (the same views in High Contrast), verify_explore, verify_rounds, verify_review (whose copy is also a git
#     repository with one commit), verify_workbench (with tools/ci/fake_ai.py on AUX_PORT and a throwaway settings
#     folder), verify_hosts (the server's four proxy variables pointing at tools/ci/record_proxy.py on AUX_PORT,
#     and its R the stand-in tools/ci/fake_rscript.py, its packages absent until the check says yes) and
#     verify_remove (given the copy's folder, whose files it compares) and verify_report (whose report must hold none of
#     their names), and verify_check_viewed (whose copy is also a git repository with one commit, and which is given
#     the copy's folder, whose log it reads);
#   no project at all: verify_start, against `anora start` on PORT (its projects under its /p/<id>/) with a throwaway settings
#     folder and an empty work folder, where it writes the sample and two studies from the sample's own boundaries;
#     verify_resume, against `anora start` run through tools/ci/standin.py with GADM's address on its stand-in host on
#     AUX_PORT, which the check tells to answer 429 and to end the server, then starts the server again itself.
# verify_initials.cjs runs on `anora demo`'s sample (written in place of the copy, offline) with a throwaway settings
# folder whose user.json does not exist yet, as its header asks.
# verify_software_gl.cjs runs on the bare copy and imports nothing: what it saves is a setting.
# verify_updates.cjs runs on the bare copy with a throwaway settings folder, which it reads and writes, and the
#   server's ANORA_UPDATE_FEED pointing at the stub release feed the check serves itself on AUX_PORT.
# verify_course.cjs runs on a student's project in place of the copy: `anora demo`'s sample (offline), a course with
# one task from sample-1 and `anora course pack` of it; it is given the project's folder, whose log it edits.
# verify_course_lecturer.cjs runs on the forking-paths lab's project in place of the copy (`anora course lab`, offline)
# and a folder of zips tools/ci/course_zips.py hands in from it; it is given both folders.
# verify_settings_file.cjs runs on the bare copy with the server's throwaway settings folder, which it reads, and starts
#   `anora start` ($ANORA) on AUX_PORT itself, on the same folder, to open the copy there too; its last step imports
#   the fixture's datasets itself and copies the copy beside it (project-two), a second project for the launcher.
#
# NO_PLAN_BASE, when set, is a project with no plan (Testland, which tools/ci/make_ci_project.py builds): the four
# checks in NO_PLAN write a plan of their own, which the sample's sealed plan refuses for good, so they get a
# copy of it, with NO_PLAN_FIXTURE (default web/scripts/fixtures/testland.json; docs/findings/green_floor_2027-01.md).
# A NO_PLAN_BASE that cannot be entered exits 2; with none and a BASE that has a plan, the four are skipped, named.
#
# VERIFY_ENGINES (default VERIFY_ENGINE, else chromium) names the engines to run every script on, one after another
# ("chromium webkit": every script on Chromium, then every one on WebKit; web/scripts/launch.cjs reads VERIFY_ENGINE);
# an engine but Chromium writes its folders as <script>.<engine> and names itself in the summary.
#
# Environment: VERIFY_FIXTURE (default web/scripts/fixtures/sample.json), ANORA and PYTHON (default .venv/bin/anora
# and .venv/bin/python, which `uv sync --locked` makes), PORT and AUX_PORT (default 8850, above the ports `anora open`
# moves on to when its own is taken, and 8790), and the checks' own (NODE_PATH, VERIFY_SOFTWARE_GL, VERIFY_ENGINE).
# Run from the repository's root.
set -u

CHECKS="verify.cjs verify_a11y.cjs verify_forced_colors.cjs verify_hosts.cjs verify_workbench.cjs verify_explore.cjs verify_review.cjs
verify_rounds.cjs verify_conjecture.cjs verify_data.cjs verify_extras.cjs verify_maps.cjs
verify_paper.cjs verify_paper_lines_crosswalk.cjs verify_plan.cjs verify_care.cjs verify_start.cjs verify_plate.cjs verify_p_rule.cjs
verify_parent_map.cjs verify_remove.cjs verify_initials.cjs verify_follow.cjs verify_software_gl.cjs verify_report.cjs
verify_course.cjs verify_course_lecturer.cjs verify_settings_file.cjs verify_check_viewed.cjs verify_exports.cjs
verify_resume.cjs verify_updates.cjs"
NO_PLAN="verify_explore.cjs verify_plan.cjs verify_care.cjs verify_workbench.cjs"

if [ $# -lt 2 ]; then
  sed -n '4,6p' "$0" >&2
  exit 2
fi
BASE=$(cd "$1" && pwd) || exit 2
mkdir -p "$2" && OUT=$(cd "$2" && pwd) || exit 2
shift 2
SCRIPTS=${*:-$CHECKS}
FIXTURE=${VERIFY_FIXTURE:-web/scripts/fixtures/sample.json}
NO_PLAN_BASE=${NO_PLAN_BASE:-}
if [ -n "$NO_PLAN_BASE" ]; then NO_PLAN_BASE=$(cd "$NO_PLAN_BASE" && pwd) || exit 2; fi
skip=""
if [ -z "$NO_PLAN_BASE" ] && [ -f "$BASE/analyses/plan.toml" ]; then
  for s in $SCRIPTS; do [[ " $NO_PLAN " == *" $s "* ]] && skip="$skip $s"; done
  [ -z "$skip" ] || echo "skipped, as BASE has a plan and NO_PLAN_BASE is not set:$skip" >&2
fi
RUNS=""
for engine in ${VERIFY_ENGINES:-${VERIFY_ENGINE:-chromium}}; do for s in $SCRIPTS; do RUNS="$RUNS $engine:$s"; done; done
ANORA=${ANORA:-.venv/bin/anora}
PYTHON=${PYTHON:-.venv/bin/python}
PORT=${PORT:-8850}
AUX_PORT=${AUX_PORT:-8790}
URL="http://127.0.0.1:$PORT/"

server=""
aux=""
stop() {
  for p in $server $aux; do kill "$p" 2>/dev/null; wait "$p" 2>/dev/null; done
  server=""
  aux=""
}
trap stop EXIT

# session LOG: the one-time link the server printed in LOG opened once (web/scripts/token.cjs), its cookie exported as
# VERIFY_SESSION for fixture.cjs and the check, whose browser contexts take it (launch.cjs, token.browser): a check
# gets its session as a person does, from the printed link, and from nothing else (src/anora/server/token.py).
session() {
  local link
  link=$(grep -o "http://127.0.0.1:$PORT/?once=[A-Za-z0-9_-]*" "$1" | head -1)
  VERIFY_SESSION=$(node web/scripts/token.cjs "$link") && export VERIFY_SESSION
}

# start COPY LOG [env ...]: anora open on COPY (or what serve names) at PORT, its output to LOG; 0 once it answers
# within 60 s and its one-time link gave a session. A server already on PORT (a person's own Anora) is refused, and the
# copy's must say it serves at PORT itself, so no check ever writes to a project that is not the copy.
start() {
  local copy=$1 log=$2
  shift 2
  if curl -s --noproxy 127.0.0.1 -o /dev/null "$URL"; then
    echo "port $PORT is in use: stop what serves it or set PORT" >&2
    return 1
  fi
  env "$@" "${prog[@]}" "${serve[@]}" --port "$PORT" --no-browser > "$log" 2>&1 &
  server=$!
  for _ in $(seq 1 120); do
    kill -0 "$server" 2>/dev/null || break
    grep -qF " at ${URL}?once=" "$log" && curl -sf --noproxy 127.0.0.1 "${URL}$probe" > /dev/null && session "$log" &&
      return 0
    sleep 0.5
  done
  echo "the server for $copy did not start:" >&2
  cat "$log" >&2
  return 1
}

failed=""
summary=""
for run in $RUNS; do
  engine=${run%%:*} s=${run#*:}
  export VERIFY_ENGINE=$engine
  name=${s%.cjs}
  label=$s
  [ "$engine" = chromium ] || { name="$name.$engine"; label="$s ($engine)"; }
  if [[ " $skip " == *" $s "* ]]; then summary="$summary$label: skipped (no NO_PLAN_BASE)"$'\n'; continue; fi
  dir="$OUT/$name"
  rm -rf "$dir"
  mkdir -p "$dir"
  copy="$dir/project"
  base=$BASE
  export VERIFY_FIXTURE=$FIXTURE
  if [ -n "$NO_PLAN_BASE" ] && [[ " $NO_PLAN " == *" $s "* ]]; then
    base=$NO_PLAN_BASE
    export VERIFY_FIXTURE=${NO_PLAN_FIXTURE:-web/scripts/fixtures/testland.json}
  fi
  cp -r "$base" "$copy"
  echo "::group::$label"
  # Every server a throwaway settings folder: the page writes there (the basemap's grant, the network ledger).
  mkdir -p "$dir/settings"
  env=(ANORA_SETTINGS_DIR="$dir/settings")
  args=("$URL" "$dir/shots")
  serve=(open --project "$copy")
  prog=("$ANORA")
  probe=api/project
  case $s in
    verify_review.cjs | verify_check_viewed.cjs)
      git -C "$copy" init -q && git -C "$copy" add -A &&
        git -C "$copy" -c user.name=ci -c user.email=ci@invalid commit -qm "the CI project"
      [ "$s" = verify_check_viewed.cjs ] && args+=("$copy") ;;
    verify_paper.cjs)
      git -C "$copy" init -q && git -C "$copy" config user.name ci && git -C "$copy" config user.email ci@invalid &&
        git -C "$copy" add -A && git -C "$copy" commit -qm "the CI project" ;;
    verify_workbench.cjs)
      mkdir -p "$dir/settings"
      "$PYTHON" tools/ci/fake_ai.py "$AUX_PORT" > "$dir/fake_ai.log" 2>&1 &
      aux=$!
      env=(ANORA_SETTINGS_DIR="$dir/settings")
      export VERIFY_FAKE_AI="http://127.0.0.1:$AUX_PORT/v1" ;;
    verify_hosts.cjs)
      mkdir -p "$dir/settings"
      "$PYTHON" tools/ci/record_proxy.py "$AUX_PORT" "$dir/hosts.txt" > "$dir/proxy.log" 2>&1 &
      aux=$!
      for _ in $(seq 1 40); do [ -f "$dir/hosts.txt" ] && break; sleep 0.25; done
      P="http://127.0.0.1:$AUX_PORT"
      env=(HTTP_PROXY="$P" HTTPS_PROXY="$P" http_proxy="$P" https_proxy="$P" NO_PROXY=127.0.0.1,localhost
        no_proxy=127.0.0.1,localhost ANORA_SETTINGS_DIR="$dir/settings"
        ANORA_RSCRIPT="$PWD/tools/ci/fake_rscript.py" FAKE_R_STATE="$dir/r-installed")
      export VERIFY_FAKE_R=1
      args+=("$dir/hosts.txt") ;;
    verify_start.cjs)
      mkdir -p "$dir/settings"
      env=(ANORA_SETTINGS_DIR="$dir/settings")
      serve=(start)
      probe=api/start
      args=("$URL" "$dir/work" "$dir/shots") ;;
    verify_remove.cjs) args+=("$copy") ;;
    verify_resume.cjs)
      mkdir -p "$dir/settings"
      env=(ANORA_SETTINGS_DIR="$dir/settings")
      prog=("$PYTHON" tools/ci/standin.py anora "$AUX_PORT" "$dir/gadm41_XYZ.gpkg")
      serve=(start)
      probe=api/start
      export VERIFY_RESTART="$PYTHON tools/ci/standin.py anora $AUX_PORT $dir/gadm41_XYZ.gpkg start --port $PORT --no-browser"
      args=("$URL" "$dir/work" "$dir/settings" "http://127.0.0.1:$AUX_PORT/" "$dir/shots") ;;
    verify_settings_file.cjs)
      args=("$URL" "$dir/settings" "$copy" "$dir/shots")
      # its last step removes Anora's settings, the AI key too: keyring's "no backend" keeps the machine's own keychain
      export VERIFY_ANORA="$ANORA" VERIFY_AUX_PORT="$AUX_PORT" PYTHON_KEYRING_BACKEND=keyring.backends.fail.Keyring ;;
    verify_initials.cjs)
      mkdir -p "$dir/settings"
      rm -rf "$copy"
      env=(ANORA_SETTINGS_DIR="$dir/settings")
      env "${env[@]}" "$ANORA" demo "$copy" > "$dir/demo.log" 2>&1 || echo "anora demo failed: see $dir/demo.log" >&2 ;;
    verify_course.cjs)
      rm -rf "$copy"
      { "$ANORA" demo "$dir/sample" && "$ANORA" course new "$dir/course" --title "Week 3" &&
        "$ANORA" course task "$dir/course" --from-test sample-1 --points 2 --project "$dir/sample" \
          --prompt "Regress welfare on clinics per 10,000 people at the district level; state the sign first." &&
        "$ANORA" course pack "$dir/course" "$copy" --project "$dir/sample"; } > "$dir/course.log" 2>&1 ||
        echo "the student's project could not be made: see $dir/course.log" >&2
      args+=("$copy") ;;
    verify_course_lecturer.cjs)
      rm -rf "$copy"
      { "$ANORA" course lab "$copy" && "$PYTHON" tools/ci/course_zips.py "$copy" "$dir/zips"; } > "$dir/course.log" 2>&1 ||
        echo "the lab or its zips could not be made: see $dir/course.log" >&2
      args+=("$copy" "$dir/zips") ;;
    verify_updates.cjs)
      env=(ANORA_SETTINGS_DIR="$dir/settings" ANORA_UPDATE_FEED="http://127.0.0.1:$AUX_PORT/releases/latest")
      args=("$URL" "$dir/settings" "$AUX_PORT" "$dir/shots") ;;
    verify_conjecture.cjs)
      mkdir -p "$dir/settings"
      env=(ANORA_SETTINGS_DIR="$dir/settings")
      export VERIFY_INITIALS=${VERIFY_INITIALS:-zq} ;;
  esac
  ok=1
  if ! start "$copy" "$dir/server.log" "${env[@]}"; then
    ok=0
    line="the server did not start"
  else
    case $s in
      verify.cjs | verify_a11y.cjs | verify_forced_colors.cjs | verify_explore.cjs | verify_rounds.cjs | verify_review.cjs | verify_workbench.cjs | verify_hosts.cjs | verify_remove.cjs | verify_report.cjs | verify_check_viewed.cjs)
        node web/scripts/fixture.cjs "$URL" || { ok=0; line="fixture.cjs could not import the fixture's datasets"; } ;;
    esac
    if [ $ok = 1 ]; then
      node "web/scripts/$s" "${args[@]}" 2>&1 | tee "$dir/out.txt"
      [ "${PIPESTATUS[0]}" = 0 ] || ok=0
      # The script's last line of account and the failures it lists after it.
      line=$(awk '/^(all passed|[0-9]+ (FAILURE|failed))/ { n = NR; s = "" } n { s = s (NR > n ? "\n    " : "") $0 } END { print s }' "$dir/out.txt")
      line=${line:-$(tail -1 "$dir/out.txt")}
    fi
  fi
  stop
  unset VERIFY_FAKE_AI VERIFY_FAKE_R VERIFY_ANORA VERIFY_AUX_PORT VERIFY_SESSION PYTHON_KEYRING_BACKEND VERIFY_RESTART
  [ "$s" = verify_conjecture.cjs ] && unset VERIFY_INITIALS
  echo "::endgroup::"
  [ $ok = 1 ] || failed="$failed $label"
  summary="$summary$label: $line"$'\n'
done

printf '\n%s' "$summary"
if [ -n "$failed" ]; then
  echo "red:$failed" >&2
  exit 1
fi
echo "every browser check passed"
