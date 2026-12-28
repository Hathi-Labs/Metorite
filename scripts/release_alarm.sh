#!/usr/bin/env bash
# Tell a person that a release does not reach production (task 6921).
#
#   release_alarm.sh <alarm file> <clean: true|other>
#
# The job `delivery` of .github/workflows/vps-health.yml finds the fault and
# writes one line for each: <key> TAB <text>. A third field `past` marks a lost
# slot of before, which a later slot can have repaired. This script sends that
# line one time, and it reads the closed issues too, so a slot that an old issue
# named stays silent. A `past` line that is new opens an issue, and the next
# clean run closes it (task 6943). This script keeps ONE open issue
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
# that no old commit waits for a release now. A new `past` line still goes out
# first, and the next clean run closes the issue. With no alarm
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

# The repository is public, so only the marks of this job count.
texts='.body, (.comments[] | select(.author.login == "github-actions") | .body)'

# Drop each `past` line that an issue already told, open or closed.
lines="$(mktemp)"
body="$(mktemp)"
trap 'rm -f "$lines" "$body"' EXIT
told=""
if [ -s "$file" ] && [ -n "$open" ]; then
  told="$(gh issue view "$open" --repo "$repo" --json body,comments --jq "$texts")"
fi
now_faults=0
if [ -s "$file" ]; then
  before=""
  skip_past=0
  if grep -q $'\tpast$' "$file"; then
    # A fault of now must go out also when this call fails. The job names a past
    # slot for 48 h, so the next run tries it again. `told` is here too, because
    # the list gives only the first 100 comments of an issue.
    if before="$(gh issue list --repo "$repo" --label "$label" --state all --limit 20 \
      --json body,comments --jq ".[] | ${texts}")"; then
      before="${before}"$'\n'"${told}"
    else
      skip_past=1
      echo "::warning::GitHub did not list the old issues, so this run sends no message for an earlier slot."
    fi
  fi
  while IFS=$'\t' read -r key text past; do
    [ -n "$key" ] || continue
    if [ "$past" = "past" ]; then
      if [ "$skip_past" = 1 ]; then continue; fi
      if grep -qF -- "<!-- release-alarm: ${key} -->" <<< "$before"; then continue; fi
    else
      now_faults=1
    fi
    printf '%s\t%s\n' "$key" "$text" >> "$lines"
  done < "$file"
fi

if [ ! -s "$lines" ]; then
  if [ "$clean" = "true" ] && [ -n "$open" ]; then
    gh issue close "$open" --repo "$repo" \
      --comment "Production serves \`release\` again, and no old commit waits for a release (${at}). Closing."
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

new=0
{
  if [ "$now_faults" = 1 ]; then
    echo "**A release did not reach production.** Merged work waits, and members still use the old version."
  else
    echo "**An earlier release slot left merged work behind.** The line below says when \`release\` moved next. This issue closes by itself when production is up to date."
  fi
  echo
  while IFS=$'\t' read -r key text; do
    [ -n "$key" ] || continue
    mark="<!-- release-alarm: ${key} -->"
    if ! grep -qF -- "$mark" <<< "$told"; then new=1; fi
    echo "- ${text}"
    echo "$mark"
  done < "$lines"
  echo
  echo "**Where to look**"
  echo "- \`gh run list --workflow deploy.yml --event workflow_dispatch\` shows the run of each slot. No run at the slot means that its timer did not start it."
  echo "- A warning \"Release waits for the next slot\" in a run means that it waited too long for a GitHub machine, and its window closed."
  echo "- \`gh run list --workflow deploy.yml --event push --branch main\` shows if main was red. A slot ships only a commit that passed its tests."
  echo "- A slot under RELEASE_HOLD=1 ships nothing, and that is no fault. After a hold ends, its slots can show here."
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
  url="$(gh issue create --repo "$repo" --title "Merged work did not reach production on time" \
    --label "$label" --body-file "$body")"
  echo "$url"
  assign "${url##*/}"
fi
