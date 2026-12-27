#!/usr/bin/env bash
# The goldens guard's commit-line check (docs/PLAN_1_0.md F3; ci.yml's python job runs it):
#
#   tools/ci/parity_change.sh BASE
#
# Lists the files `git diff BASE...HEAD` changes (renames under both names, so a golden moved out still counts) and
# picks the guarded ones: any GOLDEN.sha256 under tests/parity/ (Pakistan's and the synthetic one), any file under
# tests/parity/*/golden/, and tests/parity/TOLERANCES.json. If a guarded file changed and no commit in BASE..HEAD has
# a message line starting "parity change:" (at the start of a line: "fix(stats): parity change: ..." is not one),
# the exit is 1, naming the files. Otherwise 0, naming every file checked and, where a guarded file changed, the
# commits that carry the line. Exit 2 when BASE is missing or not a commit here (CI's checkout needs fetch-depth 0).
#
# The check is a red mark, not a stop: only branch protection with a code owner's review (.github/CODEOWNERS) stops
# a merge, and that is a repository setting (docs/findings/green_floor_2027-01.md). The line is the author saying
# "this is a parity change"; PARITY.md records the ruling.
set -euo pipefail

base=${1:-}
if [ -z "$base" ]; then
  echo "usage: tools/ci/parity_change.sh BASE (a commit, branch or tag to compare HEAD with)" >&2
  exit 2
fi
if ! git rev-parse --verify --quiet "$base^{commit}" > /dev/null; then
  echo "parity_change: $base is not a commit in this repository (in CI, actions/checkout needs fetch-depth: 0)" >&2
  exit 2
fi
if ! changed=$(git -c core.quotepath=off diff --no-renames --name-only "$base...HEAD"); then
  echo "parity_change: git diff $base...HEAD failed (no merge base?)" >&2
  exit 2
fi

guarded=$(printf '%s\n' "$changed" \
  | grep -E '^tests/parity/(.+/)?GOLDEN\.sha256$|^tests/parity/[^/]+/golden/|^tests/parity/TOLERANCES\.json$' || true)
n=$(printf '%s' "$changed" | grep -c '' || true)

echo "parity_change: $n file(s) changed in $base...HEAD, checked against tests/parity/**/GOLDEN.sha256," \
  "tests/parity/*/golden/ and tests/parity/TOLERANCES.json:"
[ -n "$changed" ] && printf '%s\n' "$changed" | sed 's/^/  /'

if [ -z "$guarded" ]; then
  echo "parity_change: no golden, manifest or tolerance changed; ok"
  exit 0
fi

carriers=""
for c in $(git rev-list "$base..HEAD"); do
  msg=$(git log -1 --format=%B "$c")  # not piped into grep -q, whose early exit pipefail would count as no line
  if grep -q '^parity change:' <<< "$msg"; then
    carriers="$carriers $(git log -1 --format='%h' "$c")"
  fi
done

echo "parity_change: guarded files changed:"
printf '%s\n' "$guarded" | sed 's/^/  /'
if [ -n "$carriers" ]; then
  echo "parity_change: ok, a 'parity change:' line is in commit(s)$carriers (record the ruling in PARITY.md)"
  exit 0
fi
echo "parity_change: RED: no commit in $base..HEAD has a message line starting 'parity change:'." >&2
echo "  A golden, a manifest or a tolerance changes only by Rauf's ruling, named in the commit message" >&2
echo "  on a line of its own ('parity change: <what and the ruling>') and recorded in PARITY.md." >&2
exit 1
