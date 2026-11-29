#!/usr/bin/env bash
# SW-72 — post the release record of one release (task 4251).
#
# Spec: project-docs/specs/agent_coordination.md row SW-72. The job
# `release-record` of .github/workflows/deploy.yml runs this file after the
# release is live. It posts ONE signed record to `POST /releases`
# (apps/services/gateway/gateway/routes/releases.py). The gateway only stores
# it, and `work_stage.release_records` derives the stages `release` and
# `live` of each task whose merged pull request the record lists.
#
# ⚠️ IT NEVER FAILS A RELEASE. Every fault prints a ::warning and exits 0. The
# EXIT trap at the end turns any other exit into 0, so `set -e`, `set -u` and
# a broken pipe all end green. The job also has `continue-on-error: true`, and
# no job needs it.
#
# What it does, in order:
#   1. With no METORITE_RELEASE_KEY or no METORITE_RELEASE_ORG, a ::notice and
#      exit 0. The owner sets both (row SW-72, the owner half).
#   2. It reads GET /version, the way the deploy job does (`json_field` of
#      scripts/ci_deploy_reach.sh). It posts only when `sha` AND `applied_sha`
#      both contain RELEASE_SHA (`commit_contains`, the rule of the pull path).
#      Else the release is not proved live, and it posts nothing.
#   3. The pull request numbers come from the first-parent subjects of
#      BEFORE_SHA..<served sha>, each subject that ends in "(#N)". With no
#      BEFORE_SHA, or one that is not an ancestor, the window is the last
#      RELEASE_SINCE (72 hours). At most 500, each `<repo>#N` in lower case:
#      the key of pm_task_refs.ref.
#   4. jq builds the body, `openssl dgst -sha256 -hmac` signs the exact bytes,
#      and curl posts them, 3 tries, 15 s each.
#
# Env:
#   METORITE_RELEASE_KEY   the HMAC key (secrets.METORITE_RELEASE_KEY)
#   METORITE_RELEASE_ORG   the org of the box (vars.METORITE_RELEASE_ORG)
#   RELEASE_SHA            the release commit (needs.release-commit.outputs.sha)
#   BEFORE_SHA             what /version served before the apply, or empty
#   GATEWAY_URL            default https://api.metorite.com
#   RELEASE_RECORD_URL     default $GATEWAY_URL/releases (tests point it at a stub)
#   GITHUB_REPOSITORY      owner/repo, default hathi-labs/metorite
#   RUN_URL                the URL of this workflow run, or empty
# Fence: tests/unit/test_deploy_release_record.py.
set -euo pipefail

: "${GATEWAY_URL:=https://api.metorite.com}"
: "${RELEASE_RECORD_URL:=${GATEWAY_URL}/releases}"
: "${RELEASE_SINCE:=72.hours}"
: "${RELEASE_POST_TRIES:=3}"
: "${RELEASE_POST_NAP:=10}"
: "${RELEASE_VERSION_TRIES:=3}"
: "${RELEASE_VERSION_NAP:=10}"
: "${METORITE_RELEASE_KEY:=}"
: "${METORITE_RELEASE_ORG:=}"
: "${RELEASE_SHA:=}"
: "${BEFORE_SHA:=}"
: "${RUN_URL:=}"
MAX_PRS=500

warn() { echo "::warning title=Release record::$*"; }

is_sha() { [[ "${1:-}" =~ ^[0-9a-f]{40}$ ]]; }

# The PR numbers of a list of commit subjects on stdin, one per line: only a
# subject that ENDS in "(#N)". Unique, in the order of the log, at most
# MAX_PRS.
pr_numbers() {
  # awk reads ALL its input, so no writer gets SIGPIPE under pipefail.
  sed -nE 's/.*\(#([1-9][0-9]{0,9})\)[[:space:]]*$/\1/p' \
    | awk -v max="$MAX_PRS" '!seen[$0]++ && n < max { print; n++ }'
}

# The first-parent subjects of the release: BEFORE_SHA..$1, or the last
# RELEASE_SINCE when BEFORE_SHA is empty or not an ancestor of $1.
release_subjects() {
  local served="$1"
  if is_sha "$BEFORE_SHA" && git merge-base --is-ancestor "$BEFORE_SHA" "$served" 2>/dev/null; then
    git log --first-parent --format=%s "${BEFORE_SHA}..${served}"
  else
    git log --first-parent --format=%s --since="$RELEASE_SINCE" "$served"
  fi
}

main() {
  if [ -z "$METORITE_RELEASE_KEY" ] || [ -z "$METORITE_RELEASE_ORG" ]; then
    echo "::notice title=Release record::METORITE_RELEASE_KEY or METORITE_RELEASE_ORG is not set, so no record is posted."
    return 0
  fi
  if ! is_sha "$RELEASE_SHA"; then
    warn "RELEASE_SHA '${RELEASE_SHA}' is not a full commit sha. No record is posted."
    return 0
  fi
  local repo
  repo=$(printf '%s' "${GITHUB_REPOSITORY:-hathi-labs/metorite}" | tr '[:upper:]' '[:lower:]')

  # The rule of the pull path: commit_contains and json_field are the ONE copy.
  # shellcheck source=scripts/ci_deploy_reach.sh
  . "$(dirname "${BASH_SOURCE[0]}")/ci_deploy_reach.sh"

  local body="" served="" applied="" i
  for ((i = 1; i <= RELEASE_VERSION_TRIES; i++)); do
    body=$(curl -fsS --max-time 10 "$GATEWAY_URL/version" 2>/dev/null) || body=""
    served=$(printf '%s' "$body" | json_field sha)
    applied=$(printf '%s' "$body" | json_field applied_sha)
    if commit_contains "$served" "$RELEASE_SHA" && commit_contains "$applied" "$RELEASE_SHA"; then
      break
    fi
    served=""
    if [ "$i" -lt "$RELEASE_VERSION_TRIES" ]; then sleep "$RELEASE_VERSION_NAP"; fi
  done
  if [ -z "$served" ] || ! is_sha "$served" || ! is_sha "$applied"; then
    warn "/version does not show ${RELEASE_SHA:0:12} live in both sha and applied_sha. No record is posted."
    return 0
  fi
  if ! git cat-file -e "${served}^{commit}" 2>/dev/null; then
    warn "The served commit ${served:0:12} is not in this checkout. No record is posted."
    return 0
  fi

  local base=""
  if is_sha "$BEFORE_SHA" && git merge-base --is-ancestor "$BEFORE_SHA" "$served" 2>/dev/null; then
    base="$BEFORE_SHA"
  fi
  local refs
  refs=$(release_subjects "$served" | pr_numbers | sed "s|^|${repo}#|")

  local now released
  now=$(date -u +%Y-%m-%dT%H:%M:%SZ)
  released=$(printf '%s' "$body" | json_field applied_at)
  [[ "$released" =~ ^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(\.[0-9]+)?(Z|[+-][0-9]{2}:?[0-9]{2})$ ]] || released="$now"
  local run_url=""
  if [[ "$RUN_URL" =~ ^https://github\.com/ ]] && [ "${#RUN_URL}" -le 300 ]; then
    run_url="$RUN_URL"
  fi

  local payload
  payload=$(jq -cn \
    --arg organization_id "$METORITE_RELEASE_ORG" \
    --arg repository "$repo" \
    --arg release_sha "$RELEASE_SHA" \
    --arg served_sha "$served" \
    --arg applied_sha "$applied" \
    --arg base_sha "$base" \
    --arg refs "$refs" \
    --argjson version_line "$body" \
    --arg run_url "$run_url" \
    --arg released_at "$released" \
    --arg live_at "$now" \
    '{organization_id: $organization_id, repository: $repository,
      release_sha: $release_sha, served_sha: $served_sha, applied_sha: $applied_sha,
      base_sha: (if $base_sha == "" then null else $base_sha end),
      pr_refs: ($refs | split("\n") | map(select(length > 0))),
      version_line: (if ($version_line | type) == "object" then $version_line
                     else error("the version line is not an object") end),
      run_url: (if $run_url == "" then null else $run_url end),
      released_at: $released_at, live_at: $live_at}')

  local signature
  signature=$(printf '%s' "$payload" | openssl dgst -sha256 -hmac "$METORITE_RELEASE_KEY" -r | cut -d' ' -f1)
  if ! [[ "$signature" =~ ^[0-9a-f]{64}$ ]]; then
    warn "openssl gave no signature. No record is posted."
    return 0
  fi

  local code="000" answer
  answer=$(mktemp)
  for ((i = 1; i <= RELEASE_POST_TRIES; i++)); do
    code=$(printf '%s' "$payload" | curl -sS -o "$answer" -w '%{http_code}' --max-time 15 \
      -X POST -H 'Content-Type: application/json' \
      -H "X-Metorite-Signature: sha256=${signature}" \
      --data-binary @- "$RELEASE_RECORD_URL" 2>/dev/null) || code="000"
    [ -n "$code" ] || code="000"
    case "$code" in
      2??|4??) break ;;
    esac
    if [ "$i" -lt "$RELEASE_POST_TRIES" ]; then sleep "$RELEASE_POST_NAP"; fi
  done
  local n
  n=$(printf '%s' "$refs" | grep -c . || true)
  case "$code" in
    2??)
      echo "Release record posted: ${served:0:12}, ${n} pull requests, HTTP ${code}: $(head -c 200 "$answer")"
      ;;
    404)
      warn "POST /releases answered 404: the box has no RELEASE_RECORD_SECRET or RELEASE_RECORD_ORG. No record is stored."
      ;;
    401)
      warn "POST /releases answered 401: the key or the org does not match the box. No record is stored."
      ;;
    *)
      warn "POST /releases answered HTTP ${code} after ${RELEASE_POST_TRIES} tries. No record is stored."
      ;;
  esac
  rm -f "$answer"
  return 0
}

# Run only when executed. A test sources the file for `pr_numbers`.
if [[ "${BASH_SOURCE[0]}" == "$0" ]]; then
  trap 'rc=$?; if [ "$rc" != 0 ]; then echo "::warning title=Release record::The script stopped on a fault (exit ${rc}). No record was posted. The release is not affected."; fi; exit 0' EXIT
  main "$@"
fi
