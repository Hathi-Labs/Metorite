#!/usr/bin/env bash
# CIV-5: name the first PR that broke main.
#
# Usage: scripts/bisect_main.sh <good_sha> <bad_sha> <test id>...
#
# main uses squash merges. Each commit on its first-parent line is one PR,
# and its subject ends with "(#1234)". The script binary-searches the commits
# in (good, bad], and it runs only the test ids you give (pytest node ids).
# It does not call `git bisect`, because that moves the HEAD of the caller.
# Each probe uses its own detached worktree in a temp dir. The EXIT trap
# removes it, also after a signal. The checkout of the caller stays as it was.
#
# Environment:
#   BISECT_TEST_CMD    The probe command. The script runs it with `bash -c`
#                      in the probe worktree, and the test ids are "$@".
#                      Default (CIV-31e): bash <this dir>/probe_present_tests.sh "$@",
#                      by the absolute path of the running checkout, because the
#                      probed commit can be older than the helper. The helper
#                      runs uv run --no-sync python -m pytest -x -q -p no:cacheprovider -- <ids>,
#                      and it leaves out each id that is not in the probed tree.
#                      When no id is in the tree, the commit is good.
#                      CIV-31g: the helper runs pytest in a private network
#                      namespace with lo up, and with Python 3.12, as CI does.
#                      There a closed loopback port refuses at once. When the
#                      namespace does not start, the helper exits 3 (skip).
#                      Exit 0 = good, 1 = bad. Any other code = the commit
#                      cannot be judged. The search skips it, as `git bisect skip` does.
#   BISECT_TIMEOUT_S   Limit of one probe in seconds. Default 1800.
#   BISECT_MAX_PROBES  Limit of probes, the two checks included. Default 12.
#
# The ci_local.sh lanes are not called here. To reuse a prepared lane or venv,
# set BISECT_TEST_CMD to a command that does.
#
# Stdout: one answer line and nothing else. Exit 0 prints
# `FIRST_BAD <sha> <subject> PR=<number or none>`, exit 4 prints
# `UNJUDGEABLE_RANGE <first> <last>`, and exits 3 and 5 print the reason
# (`ASSUMPTION FAILED: ...`, `PROBE CAP: ...`). bisect_poll.sh reads that line.
# Stderr: one PROBE line per probe, the output of each probe, and the reasons.
# Exit codes:
#   0  the first bad commit is found
#   2  the arguments are wrong
#   3  an assumption failed: the good commit fails, the bad commit passes,
#      or the range is empty. The script does not bisect.
#   4  adjacent commits cannot be judged. The script prints the range.
#   5  the probe cap stopped the search.
set -euo pipefail

if [ "$#" -lt 3 ]; then
  echo "usage: $0 <good_sha> <bad_sha> <test id>..." >&2
  exit 2
fi
good_arg="$1"
bad_arg="$2"
shift 2
test_ids=("$@")

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" >/dev/null && pwd)"
DEFAULT_TEST_CMD="bash $(printf '%q' "$SCRIPT_DIR/probe_present_tests.sh") \"\$@\""
TEST_CMD="${BISECT_TEST_CMD:-$DEFAULT_TEST_CMD}"
TIMEOUT_S="${BISECT_TIMEOUT_S:-1800}"
MAX_PROBES="${BISECT_MAX_PROBES:-12}"

repo="$(git rev-parse --show-toplevel)"
good="$(git -C "$repo" rev-parse --verify --quiet "${good_arg}^{commit}")" || { echo "bisect_main: unknown revision: $good_arg" >&2; exit 2; }
bad="$(git -C "$repo" rev-parse --verify --quiet "${bad_arg}^{commit}")" || { echo "bisect_main: unknown revision: $bad_arg" >&2; exit 2; }

probes=0
probe_dir=""
probe_pid=""
VERDICT=""

say() { echo "$*" >&2; }

# give_up <exit code> <reason>: the reason goes to stderr, and to stdout as the
# one answer line.
give_up() {
  local code="$1"
  shift
  say "$*"
  echo "$*"
  exit "$code"
}

cleanup() {
  local code=$?
  trap - EXIT
  if [ -n "$probe_pid" ]; then
    kill -TERM "$probe_pid" 2>/dev/null || true
    wait "$probe_pid" 2>/dev/null || true
    probe_pid=""
  fi
  if [ -n "$probe_dir" ]; then
    git -C "$repo" worktree remove --force "$probe_dir/wt" >/dev/null 2>&1 || true
    rm -rf "$probe_dir"
    git -C "$repo" worktree prune >/dev/null 2>&1 || true
    probe_dir=""
  fi
  exit "$code"
}
trap cleanup EXIT
trap 'exit 143' TERM
trap 'exit 130' INT
trap 'exit 129' HUP

# probe <sha>: sets VERDICT to good, bad or skip.
probe() {
  local sha="$1" rc=0
  probes=$((probes + 1))
  if [ "$probes" -gt "$MAX_PROBES" ]; then
    give_up 5 "PROBE CAP: ${MAX_PROBES} probes used."
  fi
  say "PROBE ${probes} ${sha:0:12} $(git -C "$repo" log -1 --format=%s "$sha")"
  probe_dir="$(mktemp -d "${TMPDIR:-/tmp}/bisect.XXXXXX")"
  git -C "$repo" worktree add --detach -q "$probe_dir/wt" "$sha" >&2
  # CIV-31e: the probe writes to stderr, so stdout holds only the answer line.
  (
    cd "$probe_dir/wt"
    exec timeout "$TIMEOUT_S" bash -c "$TEST_CMD" bisect "${test_ids[@]}"
  ) >&2 &
  probe_pid=$!
  wait "$probe_pid" || rc=$?
  probe_pid=""
  git -C "$repo" worktree remove --force "$probe_dir/wt" >/dev/null 2>&1 || true
  rm -rf "$probe_dir"
  probe_dir=""
  case "$rc" in
    0) VERDICT=good ;;
    1) VERDICT=bad ;;
    *) VERDICT=skip; say "  ${sha:0:12} cannot be judged (exit ${rc}). The search skips it." ;;
  esac
  say "  ${sha:0:12} is ${VERDICT}"
}

mapfile -t commits < <(git -C "$repo" rev-list --first-parent --reverse "${good}..${bad}")
n=${#commits[@]}
if [ "$n" -eq 0 ]; then
  give_up 3 "ASSUMPTION FAILED: the range (${good:0:12}, ${bad:0:12}] holds no first-parent commit."
fi
if [ "${commits[$((n - 1))]}" != "$bad" ]; then
  give_up 3 "ASSUMPTION FAILED: the bad commit is not on the first-parent line above the good commit."
fi

# Check the two assumptions first.
probe "$good"
if [ "$VERDICT" != "good" ]; then
  give_up 3 "ASSUMPTION FAILED: the good commit ${good:0:12} does not pass (${VERDICT})."
fi
probe "$bad"
if [ "$VERDICT" != "bad" ]; then
  give_up 3 "ASSUMPTION FAILED: the bad commit ${bad:0:12} does not fail (${VERDICT})."
fi

# commits[hi] is known bad. Every index below lo is known good or irrelevant.
lo=0
hi=$((n - 1))
declare -A skipped=()
while [ "$lo" -lt "$hi" ]; do
  mid=$(((lo + hi) / 2))
  # Try the middle. When it cannot be judged, try the neighbours in turn.
  cand=-1
  for off in 0 1 -1 2 -2 3 -3 4 -4 5 -5 6 -6 7 -7 8 -8 9 -9; do
    i=$((mid + off))
    if [ "$i" -ge "$lo" ] && [ "$i" -lt "$hi" ] && [ -z "${skipped[$i]:-}" ]; then
      probe "${commits[$i]}"
      if [ "$VERDICT" = "skip" ]; then
        skipped[$i]=1
        continue
      fi
      cand=$i
      break
    fi
  done
  if [ "$cand" -lt 0 ]; then
    say "The first bad commit is in this range. No commit in it can be judged:"
    for ((k = lo; k <= hi; k++)); do
      say "  ${commits[$k]:0:12} $(git -C "$repo" log -1 --format=%s "${commits[$k]}")"
    done
    echo "UNJUDGEABLE_RANGE ${commits[$lo]} ${commits[$hi]}"
    exit 4
  fi
  if [ "$VERDICT" = "good" ]; then
    lo=$((cand + 1))
  else
    hi=$cand
  fi
done

sha="${commits[$hi]}"
subject="$(git -C "$repo" log -1 --format=%s "$sha")"
pr=none
if [[ "$subject" =~ \(#([0-9]+)\)$ ]]; then
  pr="${BASH_REMATCH[1]}"
fi
echo "FIRST_BAD ${sha} ${subject} PR=${pr}"
