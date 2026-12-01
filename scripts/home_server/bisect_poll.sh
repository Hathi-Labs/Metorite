#!/usr/bin/env bash
# CIV-5: the poller of the bisect timer (user unit of `dev` on the home box).
#
# One pass: it looks at the newest completed batch run of main. When that run
# is red and new, it reads the failed test ids, bisects the range since the
# last green batch, and prints one `BISECT_RESULT <json>` line on stdout.
# It does not post to Metorite. It has no Metorite credentials, by design.
# A lane session reads the line and posts it on a task.
# It reads runs only. It never reruns or cancels one.
#
# The batch run (CIV-4) is a `push` run of .github/workflows/deploy.yml on
# main. The job "Unit tests (a signal on a push, a gate on a release)" is its
# suite. Since CIV-4d it calls unit-batch.yml, which runs the suite in 8
# shards. The jobs API names them "<that name> / Unit batch (shard N/8)".
#
# The JUnit report: each shard writes junit/shard-N.xml. The job "Unit batch
# (every shard)" uploads the 8 reports as ONE artifact `unit-junit`, also on
# a red run (CIV-5b, CIV-4d, unit-batch.yml). junit_failed_ids.py reads each
# report in the folder.
# This script downloads the artifact named in BISECT_ARTIFACT (default
# `unit-junit`). When a run has no such artifact, or the report names no
# failed test, the run is recorded with the message "no failed test id".
#
# CIV-30b: the verdict of a run is its unit batch JOB, not the run. A run is
# red when `mark-green` fails after a green batch, and that red says nothing
# about the tests. scripts/batch_verdict.py holds the rule: the job "Unit
# batch (every shard)", or the single suite job of a run from before CIV-4d.
# A run with no such verdict (a fold, a missing job) is not red and not
# green. The poller skips it. When gh cannot read the jobs of a run, the
# pass stops with an error and records nothing, so the next pass tries again.
#
# CIV-31: scripts/home_server/auto_revert.py runs this poller and acts on
# its BISECT_RESULT line. Install metorite-auto-revert OR this unit, not both.
#
# ⚠️ The bad sha is the head sha of the run. A batch tests the tip of main,
# which can be newer. Then the check "the bad commit fails" can exit 3.
#
# Environment:
#   BISECT_STATE_DIR  Default ~/.cache/metorite-bisect. `handled` holds one
#                     run id per line. A run is recorded after the bisect
#                     ends with the exit code 0, 3, 4 or 5. A crash is retried.
#   BISECT_ARTIFACT   The JUnit artifact name. Default unit-junit.
#   BISECT_REPO       The `owner/name` for gh. Default: the repo of the checkout.
#
# Install by hand (the owner does this, see scripts/home_server/systemd/):
#   metorite-bisect-poll.service and metorite-bisect-poll.timer.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
STATE_DIR="${BISECT_STATE_DIR:-$HOME/.cache/metorite-bisect}"
ARTIFACT="${BISECT_ARTIFACT:-unit-junit}"

# Every gh call goes through here. Tests replace this function.
gh_cmd() {
  if [ -n "${BISECT_REPO:-}" ]; then
    gh "$@" -R "$BISECT_REPO"
  else
    gh "$@"
  fi
}

# The bisect itself. Tests replace this function.
run_bisect_script() {
  # Fetch first, so the shas of the runs are local. A fetch moves no checkout.
  git -C "$ROOT" fetch -q --no-tags origin main >&2 || log "fetch of main failed. The bisect uses the shas it has."
  (cd "$ROOT" && bash scripts/bisect_main.sh "$@")
}

log() { echo "bisect_poll: $*" >&2; }

# completed_runs [older than id]: reads a run list on stdin. It prints
# "<id> <sha>" for each completed run, newest first. With an id, it prints
# only the runs older than that run.
completed_runs() {
  python3 -I -c '
import json, sys
below = int(sys.argv[1]) if len(sys.argv) > 1 else None
runs = [r for r in json.load(sys.stdin) if r.get("status") == "completed"
        and (below is None or r["databaseId"] < below)]
runs.sort(key=lambda r: r["databaseId"], reverse=True)
for r in runs:
    print(r["databaseId"], r["headSha"])
' "$@"
}

# batch_verdict <run id>: prints success, failure or unknown, the verdict of
# the unit batch job of the run (CIV-30b). It fails when gh cannot read the
# jobs, so a caller never takes a failed read as a verdict.
batch_verdict() {
  local jobs
  jobs="$(gh_cmd run view "$1" --json jobs < /dev/null)" || return 1
  printf '%s' "$jobs" | python3 -I "$ROOT/scripts/batch_verdict.py" -
}

record() {
  mkdir -p "$STATE_DIR"
  echo "$1" >> "$STATE_DIR/handled"
}

emit() {
  # emit <run id> <good> <bad> <exit code> <result line> <ids...>
  python3 -I -c '
import json, sys
run, good, bad, code, result = sys.argv[1:6]
print("BISECT_RESULT " + json.dumps({
    "run_id": int(run), "good_sha": good, "bad_sha": bad,
    "exit_code": int(code), "result": result, "test_ids": sys.argv[6:]}))
' "$@"
}

main() {
  mkdir -p "$STATE_DIR"
  touch "$STATE_DIR/handled"

  local list runs older id sha verdict run_id="" bad="" good="" tmp ids_text result code
  list="$(gh_cmd run list --workflow deploy.yml --branch main --event push --limit 5 \
    --json databaseId,conclusion,headSha,status)"
  runs="$(printf '%s' "$list" | completed_runs)"
  # The newest completed run with a batch verdict decides. A handled run was
  # red when the poller recorded it, so it needs no second read.
  while read -r id sha; do
    [ -n "$id" ] || continue
    if grep -qxF "$id" "$STATE_DIR/handled"; then
      break
    fi
    verdict="$(batch_verdict "$id")" || {
      log "gh cannot read the jobs of run ${id}. This pass stops, and the next one reads it again."
      return 1
    }
    case "$verdict" in
      success) break ;;
      failure) run_id="$id"; bad="$sha"; break ;;
      *) log "run ${id} has no unit batch verdict (a fold, or no suite job). It says nothing about main." ;;
    esac
  done <<<"$runs"
  if [ -z "$run_id" ]; then
    log "no new red batch run."
    return 0
  fi
  log "red batch run ${run_id} at ${bad:0:12}."

  # The newest run older than the red one whose unit batch passed. Its run
  # can be red, for example when only `mark-green` failed (CIV-30b).
  older="$(gh_cmd run list --workflow deploy.yml --branch main --event push --status completed \
    --limit 20 --json databaseId,conclusion,headSha,status | completed_runs "$run_id")"
  while read -r id sha; do
    [ -n "$id" ] || continue
    verdict="$(batch_verdict "$id")" || {
      log "gh cannot read the jobs of run ${id}. This pass stops, and the next one reads it again."
      return 1
    }
    if [ "$verdict" = success ]; then
      good="$sha"
      break
    fi
  done <<<"$older"
  if [ -z "$good" ]; then
    log "no earlier green batch run is known, so there is no range."
    emit "$run_id" "" "$bad" 3 "no earlier green batch run"
    record "$run_id"
    return 0
  fi

  tmp="$(mktemp -d "${TMPDIR:-/tmp}/bisect-poll.XXXXXX")"
  trap 'rm -rf "$tmp"' RETURN
  mkdir "$tmp/junit"
  if ! gh_cmd run download "$run_id" -n "$ARTIFACT" -D "$tmp/junit" >/dev/null 2>&1; then
    log "the artifact ${ARTIFACT} of run ${run_id} is not there, or gh cannot download it."
  fi
  ids_text="$(python3 -I "$ROOT/scripts/junit_failed_ids.py" "$tmp/junit")"
  if [ -z "$ids_text" ]; then
    log "run ${run_id}: no failed test id in the JUnit artifact. The bisect does not run."
    emit "$run_id" "$good" "$bad" 3 "no failed test id"
    record "$run_id"
    return 0
  fi
  local -a ids
  mapfile -t ids <<<"$ids_text"

  code=0
  result="$(run_bisect_script "$good" "$bad" "${ids[@]}")" || code=$?
  case "$code" in
    0 | 3 | 4 | 5) ;;
    *)
      log "the bisect crashed (exit ${code}). The run stays unhandled."
      return "$code"
      ;;
  esac
  emit "$run_id" "$good" "$bad" "$code" "$(printf '%s\n' "$result" | tail -n 1)" "${ids[@]}"
  record "$run_id"
}

if [ "${BASH_SOURCE[0]}" = "$0" ]; then
  main "$@"
fi
