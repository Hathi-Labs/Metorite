#!/usr/bin/env bash
# SW-116b (task 4223): `gh pr checks`, and the job on the Agents map.
#
#   bash scripts/gh_checks.sh [<PR>] [gh pr checks options, such as --watch --required]
#
# It runs `gh pr checks` with the same options, and prints its output as it is.
# The exit code is the exit code of gh: 0 passed, 8 pending, another code failed.
# Around it, it reports a `github_action` job under the run of the session
# (agent_coordination.md §3.12.11). Before gh runs: `running`, with the link of
# the pr-check run. After gh ends: `passed` on 0, `failed` on another code,
# and no report on 8 (still pending, with no --watch).
# The job id is gh:<PR>:<head sha>, so a second call on the same head moves the
# same job. A new push makes a new job.
# The run comes from METORITE_RUN_ID (a lane sets it when it claims a task).
# With none, it reports nothing. A failed report never changes the output or
# the exit code of gh (scripts/report_job_lib.sh).
# GH_CMD [gh] replaces gh (a test).
# Fence: tests/unit/test_report_job_wrappers.py.
set -uo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=report_job_lib.sh
. "$HERE/report_job_lib.sh" 2>/dev/null || report_job() { :; }
GH="${GH_CMD:-gh}"

pr_arg=()
case "${1:-}" in ''|-*|*[!0-9]*) ;; *) pr_arg=("$1"); shift ;; esac

# gh_link: the link of the pr-check run, or else of the first check, as a run link.
gh_link() {
  # shellcheck disable=SC2086
  timeout 20 $GH pr checks "${pr_arg[@]}" --json link,workflow \
    -q '([.[] | select(.workflow == "pr-check")] + .)[0].link // empty' 2>/dev/null </dev/null \
    | head -n 1 | sed -E 's#/job/[0-9]+$##' | grep -E '^https://' || true
}

job="" link=""
if [ -n "${METORITE_RUN_ID:-}" ] && [ "${REPORT_JOB:-}" != off ]; then
  # shellcheck disable=SC2086
  view="$(timeout 20 $GH pr view "${pr_arg[@]}" --json number,headRefOid,url \
    -q '"\(.number) \(.headRefOid) \(.url)"' 2>/dev/null </dev/null | tr -d '\r' | head -n 1)"
  read -r num sha url <<< "$view"
  if [[ "${num:-}" =~ ^[0-9]+$ ]] && [[ "${sha:-}" =~ ^[0-9a-f]{40}$ ]]; then
    job="gh:$num:$sha"
    link="$(gh_link)"
    [ -n "$link" ] || { [[ "${url:-}" =~ ^https:// ]] && link="$url/checks"; }
    report_job github_action "$job" running "GitHub checks" $link
  fi
fi

# shellcheck disable=SC2086
$GH pr checks "${pr_arg[@]}" "$@"
rc=$?

if [ -n "$job" ]; then
  case "$rc" in
    0) state=passed ;;
    8) state="" ;;
    *) state=failed ;;
  esac
  if [ -n "$state" ]; then
    final="$(gh_link)"
    report_job github_action "$job" "$state" "GitHub checks" ${final:-$link}
  fi
fi
exit "$rc"
