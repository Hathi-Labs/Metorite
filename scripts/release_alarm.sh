#!/usr/bin/env bash
# Tell a person that a release does not reach production (task 6921).
#
#   release_alarm.sh <alarm file> <clean: true|other>
#
# The job `delivery` of .github/workflows/vps-health.yml finds the fault and
# writes one line for each: <key> TAB <text>. This script keeps ONE open issue
# with the label `release-stuck`. A red run alone reached nobody: from
# 2026-12-25 to 12-27 the job named each lost slot, and no person saw it.
#
# The key names the slot or the commit. The issue holds each key that it told,
# so a slot sends one message and not one for each run of the job.
#
# GitHub tells only the watchers, the assignees and the people in an issue, and
# nobody watches this repository. So ALARM_TO names the person, and the issue is
# assigned to them. It comes from the repository variable RELEASE_ALARM_TO. With
# no name the issue still opens, and the run warns that it told nobody.
#
# `clean` is true only when the job SAW that production serves `release` and
# that no slot left an old commit behind. Then the issue closes. With no alarm
# line and no proof (a crash, /version silent, RELEASE_HOLD) it does nothing.
#
# Fence: tests/unit/test_release_alarm.py.
set -euo pipefail

file="${1:?the alarm file}"
clean="${2:-}"
repo="${GITHUB_REPOSITORY:?}"
run_url="${RUN_URL:-}"
label="release-stuck"
to="${ALARM_TO:-}"
at="$(date -u '+%Y-%m-%d %H:%M') UTC"

open="$(gh issue list --repo "$repo" --label "$label" --state open --limit 1 \
  --json number --jq '.[0].number // empty')"

if [ ! -s "$file" ]; then
  if [ "$clean" = "true" ] && [ -n "$open" ]; then
    gh issue close "$open" --repo "$repo" \
      --comment "Production serves \`release\` again, and no release slot left an old commit behind (${at}). Closing."
  else
    echo "No alarm. Open issue: ${open:-none}. Clean: ${clean:-not proven}."
  fi
  exit 0
fi

# Assign the person. A wrong name must not stop the message.
assign() {
  if [ -z "$to" ]; then
    echo "::warning::RELEASE_ALARM_TO is empty, so issue #$1 tells no person. Set the repository variable to a GitHub user name."
  elif ! gh issue edit "$1" --repo "$repo" --add-assignee "$to" > /dev/null; then
    echo "::warning::GitHub did not assign ${to} to issue #$1. Check the repository variable RELEASE_ALARM_TO."
  fi
}

# The repository is public, so only the marks of this job count.
told=""
if [ -n "$open" ]; then
  told="$(gh issue view "$open" --repo "$repo" --json body,comments \
    --jq '.body, (.comments[] | select(.author.login == "github-actions") | .body)')"
fi

body="$(mktemp)"
trap 'rm -f "$body"' EXIT
new=0
{
  echo "**A release did not reach production.** Merged work waits, and members still use the old version."
  echo
  while IFS=$'\t' read -r key text; do
    [ -n "$key" ] || continue
    mark="<!-- release-alarm: ${key} -->"
    if ! grep -qF -- "$mark" <<< "$told"; then new=1; fi
    echo "- ${text}"
    echo "$mark"
  done < "$file"
  echo
  echo "**Where to look**"
  echo "- \`gh run list --workflow deploy.yml --event workflow_dispatch\` shows the run of each slot. No run at the slot means that its timer did not start it."
  echo "- A warning \"Release waits for the next slot\" in a run means that it waited too long for a GitHub machine, and its window closed."
  echo "- Do not dispatch a release by hand without a yes of the owner."
  echo
  echo "Checked at ${at}. Run: ${run_url}"
} > "$body"

# On each run, and not only for a new slot. The name can be set after the issue
# opened. It comes before the comment, because the comment tells the assignees.
if [ -n "$open" ]; then assign "$open"; fi
if [ "$new" = 0 ]; then
  echo "Issue #${open} already tells this."
  exit 0
fi
if [ -n "$open" ]; then
  gh issue comment "$open" --repo "$repo" --body-file "$body"
else
  gh label create "$label" --repo "$repo" \
    --description "A release does not reach production" --color "B60205" 2>/dev/null || true
  url="$(gh issue create --repo "$repo" --title "A release did not reach production" \
    --label "$label" --body-file "$body")"
  echo "$url"
  assign "${url##*/}"
fi
