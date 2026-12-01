# CIV-30b: the shell side of scripts/batch_verdict.py, for the readers of the
# push batch on the home box. bisect_poll.sh and stop_the_line.sh source it.
#
# The verdict of a push run of deploy.yml is its unit batch JOB, not the run.
# A run is red when only `mark-green` failed, and that red says nothing about
# the tests. scripts/batch_verdict.py holds the rule.
#
# The caller defines `gh_cmd` (a gh call, with its own -R or test stub)
# before it calls run_jobs or batch_verdict. Source this file. Do not run it.
# Fence: tests/unit/test_batch_verdict.py.

BATCH_VERDICT_PY="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)/batch_verdict.py"

# completed_runs [older than id]: reads a run list (gh run list --json
# databaseId,headSha,status) on stdin. It prints "<id> <sha>" for each
# completed run, newest first. With an id, it prints only the older runs.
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

# run_jobs <run id>: prints the jobs JSON of the run. It fails when gh fails.
# stdin is /dev/null, so a call in a `while read` loop cannot eat the list.
run_jobs() {
  gh_cmd run view "$1" --json jobs < /dev/null
}

# verdict_of_jobs: reads the jobs JSON on stdin. It prints success, failure
# or unknown. It fails on JSON that does not parse.
verdict_of_jobs() {
  python3 -I "$BATCH_VERDICT_PY" -
}

# failed_jobs_of_jobs: reads the jobs JSON on stdin. It prints the names of
# the failed jobs, joined by ", ".
failed_jobs_of_jobs() {
  python3 -I "$BATCH_VERDICT_PY" --failed -
}

# batch_verdict <run id>: prints success, failure or unknown. It fails when
# gh cannot read the jobs, so a caller never takes a failed read as a verdict.
batch_verdict() {
  local jobs
  jobs="$(run_jobs "$1")" || return 1
  printf '%s' "$jobs" | verdict_of_jobs
}
