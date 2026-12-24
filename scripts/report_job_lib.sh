# shellcheck shell=bash
# SW-116b (task 4223, agent_coordination.md §3.12.11): the one bash call of
# scripts/report_job.mjs. Source this file, then call
#
#   report_job [--run <run_id>] <kind> <job_id> <state> <name> [link]
#
# Used by scripts/ci_local.sh, scripts/gh_checks.sh, scripts/hand_over.sh and
# scripts/home_server/merge_bot.sh. A lane sets METORITE_RUN_ID when it claims
# a task. With no --run and no METORITE_RUN_ID, the call does nothing.
#
# ⚠️ NEVER CHANGES THE WRAPPED WORK. The call prints nothing, reads no stdin,
# always returns 0, and stops after REPORT_JOB_TIMEOUT seconds (default 8).
# With no node or no timeout command, it does nothing.
# REPORT_JOB_CMD replaces the node command (a test). REPORT_JOB=off turns it off.
# Fence: tests/unit/test_report_job_wrappers.py.

REPORT_JOB_MJS="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/report_job.mjs"

report_job() {
  # Each line ends in a list or `|| true`, so `set -e` in the caller never stops on it.
  [ "${REPORT_JOB:-}" = off ] && return 0
  [ "${1:-}" = --run ] || [ -n "${METORITE_RUN_ID:-}" ] || return 0
  command -v timeout >/dev/null 2>&1 || return 0
  if [ -n "${REPORT_JOB_CMD:-}" ]; then
    # shellcheck disable=SC2086  # the command is a word list on purpose
    timeout "${REPORT_JOB_TIMEOUT:-8}" $REPORT_JOB_CMD "$@" </dev/null >/dev/null 2>&1 || true
  else
    command -v node >/dev/null 2>&1 || return 0
    timeout "${REPORT_JOB_TIMEOUT:-8}" node "$REPORT_JOB_MJS" "$@" </dev/null >/dev/null 2>&1 || true
  fi
  return 0
}
