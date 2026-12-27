#!/usr/bin/env bash
# CIV-25 2a: the stop-the-line rule, as a script that lane-merge calls before each merge.
#
# Usage: stop_the_line.sh <pr number>
#
# WHY. One red pin on main hits every open PR (test_projects_chat_x_pin was red on
# 15 branches). When main's newest completed batch run is red, lane-merge merges
# only the PR that repairs main, and the line stops for the rest.
#
# RULE. Read the newest COMPLETED push run of deploy.yml on main (the batch run, CIV-4)
# that has a unit batch verdict (CIV-30b). The verdict is the unit batch JOB, not the
# run: a run that is red only because `mark-green` failed is a green batch. The rule
# lives in scripts/batch_verdict.py, and scripts/home_server/batch_verdict.sh is its
# shell helper, as in bisect_poll.sh.
#   success              -> GO       (exit 0)
#   failure              -> STOP     (exit 10), unless the PR title carries "[fixes-main]" (GO)
#   no verdict, run red  -> STOP too. The suite did not judge, and main is broken
#                           another way: a failed `release-commit` skips `test`. The rule of
#                           batch_verdict.py reads a cancelled aggregate (a timeout)
#                           as red already. The bisect poller looks past such a run,
#                           because it names no failed test. The merge line must stop.
#   suite green, a gate red -> STOP. A gate is a job that every release needs
#                           (GATE_JOBS in batch_verdict.py, task 6303: the
#                           workbench type check). A slot cannot ship past it.
#   no verdict, run green-> the next older run. A run with no verdict is never green.
#   a fold               -> completed_runs drops it before any jobs read (run
#                           conclusion `cancelled`). So the list holds 50 runs.
#   no run / gh error    -> UNKNOWN  (exit 0 with a warning: a blind gh must not freeze the queue)
# FAIL CLOSED, the merge line's way. A jobs read that fails is a gh error: UNKNOWN, never
# "GO main is green". lane-merge calls this script before each merge, so the next merge
# reads again. A STOP on a blind read would freeze every lane on a GitHub outage, and
# pr-check still gates each PR.
# On STOP the stdout line is `STOP <run id> <sha> <failed jobs>`. The caller opens the
# red-on-main task, and bisect_poll.sh (CIV-5) names the PR that broke main.
# A STOP from a red "Workbench type check" alone names no culprit. bisect_poll.sh
# follows only the unit verdict. Find the breaking PR by hand from the merges since
# the last green type check.
# Test hooks: STL_RUNS_JSON replaces the run list, and STL_FAILED_JOBS the failed job
# names. The jobs read goes through gh. Fence: tests/unit/test_stop_the_line.py.
set -euo pipefail
PR="${1:-}"
case "$PR" in ''|*[!0-9]*) echo "usage: $0 <pr number>" >&2; exit 2;; esac
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
WORKFLOW="${STL_WORKFLOW:-deploy.yml}"
gh_cmd() { gh "$@"; }
# shellcheck source=scripts/home_server/batch_verdict.sh
. "$ROOT/scripts/home_server/batch_verdict.sh"
if [ -n "${STL_RUNS_JSON:-}" ]; then
  runs="$STL_RUNS_JSON"
else
  runs="$(gh run list --workflow "$WORKFLOW" --branch main --event push --status completed --limit 50 \
    --json databaseId,conclusion,headSha,status 2>/dev/null)" || { echo "UNKNOWN gh cannot list runs" >&2; exit 0; }
fi
id="" sha="" verdict="" jobs_json=""
while read -r rid rsha rconclusion; do
  [ -n "$rid" ] || continue
  rjobs="$(run_jobs "$rid" 2>/dev/null)" || { echo "UNKNOWN gh cannot read the jobs of run $rid" >&2; exit 0; }
  v="$(printf '%s' "$rjobs" | verdict_of_jobs)" || { echo "UNKNOWN the jobs of run $rid do not parse" >&2; exit 0; }
  # A run that failed with no suite verdict is red for the merge line (CIV-30b).
  if [ "$v" = unknown ] && [ "$rconclusion" != success ]; then
    v=failure
  fi
  # Task 6303: a red gate job (the workbench type check) is red for the
  # merge line too. Every slot needs it, so a red gate ships nothing.
  if [ "$v" = success ]; then
    rgates="$(printf '%s' "$rjobs" | red_gates_of_jobs)" || { echo "UNKNOWN the jobs of run $rid do not parse" >&2; exit 0; }
    [ -z "$rgates" ] || v=failure
  fi
  case "$v" in
    success | failure) id="$rid"; sha="${rsha:0:9}"; verdict="$v"; jobs_json="$rjobs"; break ;;
  esac
done <<< "$(printf '%s' "$runs" | completed_runs)"
[ -n "$id" ] || { echo "UNKNOWN no completed batch run of main has a unit batch verdict" >&2; exit 0; }
if [ "$verdict" = success ]; then echo "GO main is green at $sha (run $id)"; exit 0; fi
title="${STL_PR_TITLE:-$(gh pr view "$PR" --json title -q .title 2>/dev/null || true)}"
case "$title" in
  *"[fixes-main]"*) echo "GO PR $PR is marked [fixes-main], and main is red at $sha (run $id)"; exit 0;;
esac
jobs="${STL_FAILED_JOBS:-$(printf '%s' "$jobs_json" | failed_jobs_of_jobs 2>/dev/null || true)}"
# A cancelled gate is red, and failed_jobs_of_jobs does not list it.
[ -n "$jobs" ] || jobs="$(printf '%s' "$jobs_json" | red_gates_of_jobs 2>/dev/null || true)"
echo "STOP $id $sha ${jobs:-unknown jobs}"
exit 10
