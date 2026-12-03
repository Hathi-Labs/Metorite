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
#   3. It asks the gateway for the BASE: a signed `POST /releases/last`
#      answers the served_sha of the newest STORED record of the repository,
#      other than the commit served now. The base is the last release that
#      GOT a record, and never what the box served before this apply. So a
#      release that stored no record (a red job, a time-out, three 5xx
#      answers, no key yet) still has its pull requests in the next record.
#   4. The pull request numbers come from the first-parent subjects of
#      <base>..<served sha>, each subject that ends in "(#N)". With no base,
#      no answer, or a base that is not an ancestor of the served commit, the
#      window is the last RELEASE_SINCE (72 hours). An empty range never
#      happens: a base equal to the served commit is no base. At most 500,
#      each `<repo>#N` in lower case: the key of pm_task_refs.ref.
#   5. jq builds the body, `hmac_hex` signs the exact bytes, and curl posts
#      them, 3 tries, 15 s each. The gateway merges a second post of one
#      served commit (the union of pr_refs), so a short list never blocks a
#      later, correct post.
#
# ⚠️ The key never goes in an argv, where /proc/<pid>/cmdline shows it to
# every user of the machine. `hmac_hex` reads it from the environment.
#
# Env:
#   METORITE_RELEASE_KEY   the HMAC key (secrets.METORITE_RELEASE_KEY)
#   METORITE_RELEASE_ORG   the org of the box (vars.METORITE_RELEASE_ORG)
#   RELEASE_SHA            the release commit (needs.release-commit.outputs.sha)
#   GATEWAY_URL            default https://api.metorite.com
#   RELEASE_RECORD_URL     default $GATEWAY_URL/releases (tests point it at a stub)
#   RELEASE_LAST_URL       default $RELEASE_RECORD_URL/last
#   GITHUB_REPOSITORY      owner/repo, default hathi-labs/metorite
#   RUN_URL                the URL of this workflow run, or empty
# Fence: tests/unit/test_deploy_release_record.py.
set -euo pipefail

: "${GATEWAY_URL:=https://api.metorite.com}"
: "${RELEASE_RECORD_URL:=${GATEWAY_URL}/releases}"
: "${RELEASE_LAST_URL:=${RELEASE_RECORD_URL}/last}"
: "${RELEASE_SINCE:=72.hours}"
: "${RELEASE_POST_TRIES:=3}"
: "${RELEASE_POST_NAP:=10}"
: "${RELEASE_VERSION_TRIES:=3}"
: "${RELEASE_VERSION_NAP:=10}"
: "${METORITE_RELEASE_KEY:=}"
: "${METORITE_RELEASE_ORG:=}"
: "${RELEASE_SHA:=}"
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

# The first-parent subjects of the release: $2..$1, or the last
# RELEASE_SINCE when $2 is empty. main() passes a base only when it is an
# ancestor of $1 and not $1 itself, so the range is never empty.
release_subjects() {
  local served="$1" base="${2:-}"
  if [ -n "$base" ]; then
    git log --first-parent --format=%s "${base}..${served}"
  else
    git log --first-parent --format=%s --since="$RELEASE_SINCE" "$served"
  fi
}

# The hex HMAC-SHA256 of stdin with METORITE_RELEASE_KEY. The key comes from
# the environment of python3, never from its argv. The signed bytes are the
# bytes on stdin, exactly.
hmac_hex() {
  METORITE_RELEASE_KEY="$METORITE_RELEASE_KEY" python3 -I -c '
import hashlib, hmac, os, sys
key = os.environ["METORITE_RELEASE_KEY"].encode("utf-8")
print(hmac.new(key, sys.stdin.buffer.read(), hashlib.sha256).hexdigest())
'
}

# POST the signed body $2 to $1, RELEASE_POST_TRIES tries, the answer in $3.
# It prints the last HTTP code, or 000 with no answer. It stops on a 2xx or
# a 4xx. With no signature it prints "sig".
signed_post() {
  local url="$1" payload="$2" answer="$3" signature code="000" i
  signature=$(printf '%s' "$payload" | hmac_hex 2>/dev/null) || signature=""
  if ! [[ "$signature" =~ ^[0-9a-f]{64}$ ]]; then
    echo "sig"
    return 0
  fi
  for ((i = 1; i <= RELEASE_POST_TRIES; i++)); do
    code=$(printf '%s' "$payload" | curl -sS -o "$answer" -w '%{http_code}' --max-time 15 \
      -X POST -H 'Content-Type: application/json' \
      -H "X-Metorite-Signature: sha256=${signature}" \
      --data-binary @- "$url" 2>/dev/null) || code="000"
    [ -n "$code" ] || code="000"
    case "$code" in
      2??|4??) break ;;
    esac
    if [ "$i" -lt "$RELEASE_POST_TRIES" ]; then sleep "$RELEASE_POST_NAP"; fi
  done
  echo "$code"
}

# The served_sha of the newest stored record of repository $1, other than
# the served commit $2. Empty when the gateway has none or gives no answer.
last_stored() {
  local repo="$1" served="$2" probe answer code stored=""
  probe=$(jq -cn --arg organization_id "$METORITE_RELEASE_ORG" --arg repository "$repo" \
    --arg served_sha "$served" --arg at "$(date -u +%Y-%m-%dT%H:%M:%SZ)" \
    '{organization_id: $organization_id, repository: $repository,
      served_sha: $served_sha, at: $at}') || return 0
  answer=$(mktemp)
  code=$(signed_post "$RELEASE_LAST_URL" "$probe" "$answer")
  if [ "$code" = "200" ]; then
    stored=$(jq -r '.served_sha // empty' "$answer" 2>/dev/null) || stored=""
  fi
  rm -f "$answer"
  if is_sha "$stored"; then echo "$stored"; fi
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

  # The base is the newest STORED record. A base equal to the served commit,
  # or one that is not its ancestor, is no base: the last 72 hours.
  local stored base=""
  stored=$(last_stored "$repo" "$served")
  if is_sha "$stored" && [ "$stored" != "$served" ] \
      && git merge-base --is-ancestor "$stored" "$served" 2>/dev/null; then
    base="$stored"
    echo "The window starts at the last stored record ${base:0:12}."
  else
    echo "No usable stored record (${stored:0:12}), so the window is the last ${RELEASE_SINCE}."
  fi
  local refs
  refs=$(release_subjects "$served" "$base" | pr_numbers | sed "s|^|${repo}#|")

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

  local code answer
  answer=$(mktemp)
  code=$(signed_post "$RELEASE_RECORD_URL" "$payload" "$answer")
  if [ "$code" = "sig" ]; then
    warn "python3 gave no signature. No record is posted."
    rm -f "$answer"
    return 0
  fi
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
