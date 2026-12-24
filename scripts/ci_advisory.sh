#!/usr/bin/env bash
# Run a check that is ADVISORY while a feature is in build, and BLOCKING in
# the hardening pass (two-speed CI, owner directive 2026-10-19).
#
#   bash scripts/ci_advisory.sh "<what>" -- <command...>
#   bash scripts/ci_advisory.sh --ratchet <base> "<what>" -- <command...>
#
# The command passes: exit 0.
# The command fails, and the PR carries the `harden` label: exit 1.
# The command fails, and there is no such label: a warning, and exit 0.
#
# --ratchet (D260, task 5640) adds one rule for a pytest command. A failed
# test that PASSES on <base> is NEW, and a NEW failure blocks: exit 1. A
# failed test that fails on <base> too is OLD, and stays a warning.
# scripts/process_fence_ratchet.py reads the output and runs <base>. It FAILS
# OPEN: no PR, an empty <base>, no failed id in the output, or a base run with
# no verdict gives a warning and exit 0. A wrong NEW would block every PR.
# CI_PF_BASE_CMD replaces the base run in a test (process_fence_ratchet.py --base-cmd).
#
# The label is read LIVE through `gh`, because a rerun replays the event of
# the first run. Outside a PR (no $PR), a failure is advisory.
# Needs GH_TOKEN and PR in the environment, and `pull-requests: read`.
# Fence: tests/unit/test_fence_lists.py and tests/unit/test_process_fence_ratchet.py.
set -u
ratchet=0
base=""
if [ "${1:-}" = "--ratchet" ]; then
  ratchet=1
  base="${2:-}"
  shift 2
fi
what="$1"; shift
[ "${1:-}" = "--" ] && shift

if [ "$ratchet" = 0 ]; then
  if "$@"; then exit 0; fi
else
  log="$(mktemp)"
  trap 'rm -f "$log"' EXIT
  # The output goes to the job log as before, and to $log for the classifier.
  "$@" 2>&1 | tee "$log"
  rc="${PIPESTATUS[0]}"
  if [ "$rc" = 0 ]; then exit 0; fi
fi

if [ -n "${PR:-}" ] && gh pr view "$PR" --repo "${GITHUB_REPOSITORY:-}" --json labels -q '.labels[].name' 2>/dev/null | grep -qx harden; then
  echo "::error::A ${what} failed, and this PR carries the harden label, so it blocks."
  exit 1
fi

advise() {
  echo "::warning::A ${what} failed. It is advisory while the feature is in build. Fix it in the hardening pass (label the PR harden)."
}

if [ "$ratchet" = 0 ]; then
  advise
  exit 0
fi

if [ -z "${PR:-}" ] || [ -z "$base" ]; then
  echo "::warning::The ${what} ratchet has no pull request base, so it cannot tell a NEW failure from an OLD one. It stays advisory."
  advise
  exit 0
fi

lines="$(python3 "$(dirname "${BASH_SOURCE[0]}")/process_fence_ratchet.py" classify --log "$log" --base "$base" \
  ${CI_PF_BASE_CMD:+--base-cmd "$CI_PF_BASE_CMD"} 2>/dev/null || true)"
if [ -z "$lines" ]; then
  echo "::warning::The ${what} run failed, and its output names no failed test of the list. The ratchet cannot judge it, so it stays advisory."
  advise
  exit 0
fi

new=0
while IFS=$'\t' read -r v t; do
  [ -n "$t" ] || continue
  case "$v" in
    NEW) new=1; echo "::error::NEW ${what} failure: ${t} passes on the base ${base} and fails on this PR. Fix it before the merge (D260)." ;;
    OLD) echo "::warning::OLD ${what} failure: ${t} fails on the base ${base} too. It stays advisory." ;;
    *)   echo "::warning::${what}: ${t} failed, and the run on the base ${base} gave no verdict. The ratchet fails open, so it stays advisory." ;;
  esac
done <<< "$lines"

if [ "$new" = 1 ]; then exit 1; fi
advise
exit 0
