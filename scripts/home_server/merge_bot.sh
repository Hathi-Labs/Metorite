#!/usr/bin/env bash
# CIV-28 (D218 point 2): the merge bot. ONE pass of it merges each queued PR
# that is green on GitHub and whose trial merge with today's main is clean.
# A timer calls it every 2 minutes (systemd/metorite-merge-bot.timer).
#
# It uses no model and holds no Metorite credential of its own. SW-116b: when a
# queue line carries a run (below), it reports the end of that job through
# scripts/report_job.mjs, with the MCP header helper of the box user. That is
# display data, best effort, and it never changes a result. It pushes only two things: the
# merge commit of a resolved conflict (CIV-34a), and the commit of a migration
# renumber (CIV-RN, the --renumber sub-command that lane-merge runs). Both go
# through push_head, with no force, to the head branch of a PR of this repo
# whose base is main. It never touches main, never
# passes --admin or --auto, and never dispatches or reruns deploy.yml. It does
# not test a PR again after main moves (D218, D176): the gate is the trial
# merge plus scripts/premerge.sh.
#
# The queue is ~/lanes/merge-bot-queue.tsv, and only lane_handover.sh writes it.
# One line per hand-over, tabs between the fields, under a "#" header line:
#   PR  task  worktree  lane  head_sha  tier  note
# The bot does not read the worktree field. A hand-over by PR number
# (lane_handover.sh --pr, CIV-28c) writes "-" there.
# SW-116b (task 4223): the lane field may end in " run=<run id> job=<job id>"
# (scripts/hand_over.sh puts it there). Then the DONE line of that hand-over
# reports the merge_queue job `passed`, and its BACK line reports it `failed`.
# The reason stays in the log line and the PR comment. A line with no run=
# reports nothing. With no job=, the job id is merge_queue:<pr>:<n>.
# The bot NEVER reads ~/lanes/merge-queue.tsv. That file holds the history of
# the lane-merge session, with HOLD, RED and NOTE lines that people wrote.
# It is also the HIGH queue: the merger lane reads its REQUEUE lines (section 7b.5).
# The bot writes one result line per hand-over to ~/lanes/merge-bot.log, and
# nothing else writes that file. Each BACK line, except "BACK <pr> closed",
# also goes to the PR as a comment (CIV-28c, tell_back below).
#
# Per pending hand-over (the nth hand-over of a PR gets the nth result):
#   merged -> DONE <pr> <sha>     closed -> BACK <pr> closed
#   tier HIGH                     -> BACK, a person or lane-merge merges it (D218)
#   a fork, a base that is not main, or a head branch with a protected name
#   (PROTECTED_HEAD_RE below)     -> BACK, before any merge work
#   the PR head is not the queued SHA -> BACK, the lane hands it over again
#   no line of the PR body starts with "VERIFY: PASS" -> BACK
#   a required check red (its newest row) -> BACK <pr> red: <names>
#   a required check missing or pending   -> skip, the next pass looks again
#   a required check cancelled    -> gh run rerun --failed ONCE, then skip.
#                                    A new attempt that is cancelled too -> BACK <pr> cancelled twice
#   the diff touches a HIGH path (HIGH_PATHS_RE below) and the tier is lower -> BACK
#   the trial merge conflicts     -> CIV-34a: merge main into the PR branch and try the
#                                    conflict rules (scripts/merge_conflict_rules.py).
#                                    Every file fits a rule, the checks pass on the merged
#                                    tree, the head branch did not move, and the push
#                                    works -> RESOLVED <pr> <rules>. The bot commits the
#                                    merge only after the checks pass.
#                                    The next pass waits for the new pr-check, as usual.
#                                    Else -> BACK <pr> conflict: no rule fits <files>
#                                    A conflict in a HIGH path, a workflow file, or
#                                    infra/postgres/ is always a BACK.
#   premerge.sh exits 1           -> BACK <pr> premerge: <tail>
#   the release freeze (task 3415) -> skip, no BACK. The bot runs scripts/release_freeze.sh
#                                    of its OWN checkout before the gate and again right
#                                    before the merge, so a PR head with no freeze step
#                                    waits too. premerge.sh exits 75 -> skip as well.
#   an auto-revert PR (head auto-revert/...) when the auto-revert pass did not
#   test the tip of main now      -> skip, before the checks and the gate, and
#                                    again before the merge. The next auto-revert
#                                    pass tests it (CIV-31b). No state file -> BACK
#   an auto-revert PR while AUTO_REVERT_MODE of metorite-auto-revert.service is
#   not on                        -> skip, and one HOLD <pr> <reason> line (CIV-31c).
#                                    auto_revert_mode.sh reads the mode (CIV-31d)
#   gh pr merge says "Base branch was modified" -> retry twice, 20 s apart, then skip.
#                                    An auto-revert PR gets no retry: it skips.
#   else gh pr ready (if draft), gh pr merge --squash --match-head-commit <sha>,
#   then DONE <pr> <sha>.
# A transient error is a skip, never a BACK: a failed git fetch, a gh network
# error, or a view that fails after the merge call.
# A lane session reads the log, closes each DONE task, and returns each BACK.
#
# Environment (defaults in brackets):
#   MERGE_QUEUE [~/lanes/merge-bot-queue.tsv]   MERGE_LOG [~/lanes/merge-bot.log]
#   MERGE_BOT_STATE [~/.cache/metorite-merge-bot]  lock file and rerun marks
#   MERGE_BOT_WORKDIR [~/lanes/merge-bot-wt]  a checkout of the repo, bot-owned.
#     The bot resets and cleans it before each gate. It refuses its own checkout.
#   MERGE_BOT_LOCK [auto]  "mkdir" forces the mkdir lock (a test, or no flock)
#   PREMERGE_CMD [PREMERGE_HEAVY=0 timeout 900 bash scripts/premerge.sh]
#     PREMERGE_HEAVY=0: no wait in the queue of heavy.sh (task 6664). The bot runs one
#     premerge at a time. A wait would use up the 900 s, and main would move meanwhile: a BACK.
#   GH_CMD [gh]   MERGE_BOT_DRY_RUN=1: print actions, call no write command
#   MERGE_BOT_BACK_COMMENT [1]  0 turns the PR comment of a BACK off
#   MERGE_BOT_SECRET_SHAPES [$ROOT/packages/acb_common/acb_common/secret_shapes.py]
#     the one credential list. The BACK comment drops each shape of it.
#   MERGE_BASE_RETRY_WAIT [20]  seconds between the in-pass merge retries
#   REPORT_JOB_CMD, REPORT_JOB_TIMEOUT [8], REPORT_JOB=off  read by
#     scripts/report_job_lib.sh, the end report of a merge_queue job (SW-116b)
#   CONFLICT_RULES [1]  0 turns the CIV-34a conflict rules off: a conflict is a BACK
#   CONFLICT_TEST_CMD [uv run --no-sync pytest -q -p no:cacheprovider]  gets the test
#     files that the resolution reaches (merge_conflict_rules.py tests). The full
#     gate is not here: pr-check runs it on the new head.
#   CONFLICT_TEST_TIMEOUT [900]  seconds for those tests. A selection whose
#     .test_durations time is over it goes BACK with no run.
#   AUTO_REVERT_STATE [~/.cache/metorite-auto-revert]  read only: open/<pr>.json,
#     the last tip of main that the auto-revert pass tested for a revert PR.
#   PREMERGE_NOW, PREMERGE_RUNS_CMD, PREMERGE_FREEZE_OK  read by scripts/release_freeze.sh
#   MERGE_BOT_RESERVE [~/lanes/reserve_migration.sh]  the ledger script that --renumber
#     books each new number with. RENUMBER_BOOK_CMD replaces the whole command (a test).
#   MERGE_BOT_RENUMBER_WAIT [600]  seconds that --renumber waits for a pass to end,
#     with either lock. Then it exits 75.
# It reads gh JSON with python3, not with gh --jq.
# Fence: tests/unit/test_merge_bot.py.
set -uo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
QUEUE="${MERGE_QUEUE:-$HOME/lanes/merge-bot-queue.tsv}"
LOG="${MERGE_LOG:-$HOME/lanes/merge-bot.log}"
STATE="${MERGE_BOT_STATE:-$HOME/.cache/metorite-merge-bot}"
WORKDIR="${MERGE_BOT_WORKDIR:-$HOME/lanes/merge-bot-wt}"
PREMERGE_CMD="${PREMERGE_CMD:-PREMERGE_HEAVY=0 timeout 900 bash scripts/premerge.sh}"
GH_CMD="${GH_CMD:-gh}"
DRY="${MERGE_BOT_DRY_RUN:-0}"
LOCK_KIND="${MERGE_BOT_LOCK:-auto}"
MERGE_RETRY_WAIT="${MERGE_BASE_RETRY_WAIT:-20}"
CONFLICT_RULES="${CONFLICT_RULES:-1}"
CONFLICT_TEST_CMD="${CONFLICT_TEST_CMD:-uv run --no-sync pytest -q -p no:cacheprovider}"
CONFLICT_TEST_TIMEOUT="${CONFLICT_TEST_TIMEOUT:-900}"
BACK_COMMENT="${MERGE_BOT_BACK_COMMENT:-1}"
CUR_TASK=""; CUR_SHA=""; CUR_TIER=""  # the queue line in work, for the BACK comment
CUR_RUN=""; CUR_JOB=""  # SW-116b: the run and the job of the queue line in work
# shellcheck source=../report_job_lib.sh
. "$ROOT/scripts/report_job_lib.sh" 2>/dev/null || report_job() { :; }
# CIV-31b: the state of the auto-revert pass. open/<pr>.json holds the last tip
# of main on which the pass tested the failed tests of that revert PR.
AUTO_REVERT_STATE="${AUTO_REVERT_STATE:-$HOME/.cache/metorite-auto-revert}"
HEADREF=""  # the PR head branch name, set by handle
QUEUED=""   # the head SHA of the hand-over, set by handle
# The bot pushes a resolved merge to the PR head branch. A head branch with one
# of these names is never a PR branch, so the PR goes BACK before any merge work.
PROTECTED_HEAD_RE='^(main|master|release|release/.*|green/.*|HEAD)$'
# CIV-28b: the tier floor. The tier in the queue is the claim of a lane, not
# proof. A diff that touches one of these paths is HIGH, whatever the lane says.
# This is the ONE place for the list. Add a path here and nowhere else.
# Test files are in on purpose: a weakened auth test needs full review too.
HIGH_PATHS_RE='^('
# The schema and every migration.
HIGH_PATHS_RE+='infra/(postgres|customer_console)/'
# The deploy path.
HIGH_PATHS_RE+='|deploy/|\.github/workflows/deploy\.yml$'
# The scripts that apply migrations or generate tenant migrations.
HIGH_PATHS_RE+='|scripts/(apply_[a-z_]*migrations\.sh|gen_tenant_migration\.py)$'
# Identity, roles and permissions: the whole auth package.
HIGH_PATHS_RE+='|packages/acb_auth/'
# The tenancy and RLS seams: the DB seams, the Redis key wrapper, the memory
# tenant guard, the provisioning of an org, and org_settings (it binds a tenant).
HIGH_PATHS_RE+='|packages/acb_common/acb_common/(db|tenant_redis|provisioning|org_settings)\.py$'
HIGH_PATHS_RE+='|packages/acb_graph/acb_graph/db\.py$'
# The operator console: its DB, the store that writes members, identities, seats
# and credits (store, main), the money path (payments), the keys that resolve a
# tenant or a deployment, the provider credentials, the app seats, the operators.
# CIV-31c: lifecycle.py too. Its capabilities_of decides sign-in, AI use, seat
# writes and provisioning for each state of an org.
HIGH_PATHS_RE+='|apps/services/customer_console/customer_console/(db|seats|store|main|payments|keys|deployment_keys|provider_keys|apps|operators|operator_[^/]*|lifecycle)\.py$'
# The agent edge: POST /oauth/token and the bearer check of /mcp. CIV-31c: mcp.py
# (the read-only narrowing and the insufficient_scope check) and app.py (EdgeGate).
HIGH_PATHS_RE+='|apps/services/agent_edge/agent_edge/(token_endpoint|bearer|mcp|app)\.py$'
# CIV-31c: the identity door of the BFF. It sends the member's identity to the gateway.
HIGH_PATHS_RE+='|workbench/control_plane/src/lib/gateway\.ts$'
HIGH_PATHS_RE+='|packages/acb_memory/acb_memory/tenant_guard[^/]*$'
# The members, roles and groups of an org, and the admin API of the UI.
HIGH_PATHS_RE+='|apps/services/gateway/gateway/routes/admin/(_common|members|roles|groups)\.py$'
HIGH_PATHS_RE+='|workbench/[^/]+/src/app/api/admin/'
# The row rules of AI Studio: the stores that apply them on each write.
HIGH_PATHS_RE+='|apps/services/gateway/gateway/studio/(batch_store|objects_store)\.py$'
# The readers of a Knowledge document: who a provider reader proves.
HIGH_PATHS_RE+='|apps/services/gateway/gateway/kb_access/'
# App routes and settings pages for auth, billing and credits, matched by folder.
HIGH_PATHS_RE+='|workbench/[^/]+/src/app/.*/(auth|billing|credits)/'
HIGH_PATHS_RE+=')'
# Any file named for auth, billing, credits, RLS, entitlements, permissions or
# grants, in any folder.
HIGH_PATHS_RE+='|(^|/)(auth|billing|credits|rls|entitle|permission|grant)[^/]*\.(py|ts|tsx|sql)$'
# Any code file with a tenancy or visibility part in its name.
HIGH_PATHS_RE+='|(^|/)([^/]*_)?(tenancy|visibility)[^/]*\.(py|ts|tsx|sql)$'
# Any server file with an access part in its name: studio_access, mailbox_access,
# access_requests. A UI file such as access.ts is out: the server decides access.
HIGH_PATHS_RE+='|(^|/)([^/]*_)?access(_[^/]*)?\.(py|sql)$'
# Any server file for sign-in, sign-up, OAuth or seats, or for the sharing of a
# note, a token, an install or a report. The "(_...)?" tail keeps signing.py out.
HIGH_PATHS_RE+='|(^|/)([^/]*_)?(signin|signup|oauth|seats|share|sharing|shared_token|report_scope)(_[^/]*)?\.(py|sql)$'
# Any file named tenant* (the tenancy seams: tenant_redis, tenant_guard,
# tenant_file_store, tenantDoor), or with an rls or row_rules part in its name.
HIGH_PATHS_RE+='|(^|/)(tenant|[^/]*_(rls|row_rules))[^/]*$'
STALE_LOCK_MIN=180  # The service stops a pass at 2 hours, so a 3-hour lock is dead.

say() { echo "merge_bot: $*" >&2; }
gh_() { $GH_CMD "$@"; }
one_line() { tr '\t\r\n' '   ' | sed 's/  */ /g; s/^ //; s/ $//'; }
json_() { python3 -c "$1"; }  # json_ <program>: the program reads JSON on stdin

# CIV-RN: the one sub-command. lane-merge runs it right before premerge (lane-merge.md
# step d). With no argument, the script runs one pass of the queue, as before.
#   merge_bot.sh --renumber <pr> <sha> [--lane <lane>] [--task <task>]
# Exit 0: nothing to renumber, or the new head was pushed (its SHA is the last line).
# Exit 1: refused, and the PR is as it was. Exit 75: a pass holds the lock, run it again.
RN_PR=""; RN_SHA=""; RN_LANE="lane-merge"; RN_TASK=""
if [ "$#" -gt 0 ]; then
  [ "$1" = --renumber ] || { say "unknown argument $1. The one sub-command is --renumber <pr> <sha>"; exit 1; }
  RN_PR="${2:-}"; RN_SHA="${3:-}"; shift 3 2>/dev/null || shift "$#"
  while [ "$#" -gt 0 ]; do
    case "$1" in
      --lane) RN_LANE="${2:-}"; shift 2 2>/dev/null || shift ;;
      --task) RN_TASK="${2:-}"; shift 2 2>/dev/null || shift ;;
      *) say "unknown argument $1 for --renumber"; exit 1 ;;
    esac
  done
  if [[ ! "$RN_PR" =~ ^[0-9]+$ ]] || [[ ! "$RN_SHA" =~ ^[0-9a-f]{40}$ ]]; then
    say "usage: merge_bot.sh --renumber <pr> <40-character head sha> [--lane <lane>] [--task <task>]"; exit 1
  fi
fi

mkdir -p "$STATE" "$(dirname "$LOG")"
# One pass at a time. flock where it exists, else an atomic mkdir. A renumber waits
# for a pass to end (MERGE_BOT_RENUMBER_WAIT seconds), because both use the workdir.
if [ "$LOCK_KIND" != mkdir ] && command -v flock >/dev/null 2>&1; then
  exec 9>"$STATE/lock"
  if [ -n "$RN_PR" ]; then
    flock -w "${MERGE_BOT_RENUMBER_WAIT:-600}" 9 || { say "a pass of the bot holds the lock: run --renumber again"; exit 75; }
  else
    flock -n 9 || { say "another pass runs"; exit 0; }
  fi
else
  if [ -d "$STATE/lock.d" ] && [ -n "$(find "$STATE/lock.d" -maxdepth 0 -mmin +"$STALE_LOCK_MIN" 2>/dev/null)" ]; then
    say "cleared a stale lock: $STATE/lock.d is older than 3 hours"
    rmdir "$STATE/lock.d" 2>/dev/null || rm -rf "$STATE/lock.d"
  fi
  if ! mkdir "$STATE/lock.d" 2>/dev/null; then
    [ -n "$RN_PR" ] || { say "another pass runs"; exit 0; }
    waited=0
    until mkdir "$STATE/lock.d" 2>/dev/null; do
      if [ "$waited" -ge "${MERGE_BOT_RENUMBER_WAIT:-600}" ]; then
        say "a pass of the bot holds the lock: run --renumber again"; exit 75
      fi
      sleep 1; waited=$((waited + 1))
    done
  fi
  trap 'rmdir "$STATE/lock.d" 2>/dev/null' EXIT
fi
[ -n "$RN_PR" ] || [ -f "$QUEUE" ] || { say "no queue at $QUEUE"; exit 0; }

record() {  # record <line>: one result line in the log. A dry run only prints it.
  if [ "$DRY" = 1 ]; then say "DRY RUN would log: $*"; else printf '%s\n' "$*" >> "$LOG"; fi
  case "$*" in "BACK "*) tell_back "$*" ;; esac
  end_job "$*"
}
# end_job <result line>: SW-116b. The end of the merge_queue job of the queue
# line in work, after its log line. Best effort: no output, no exit code, a
# short time limit, and the lock fd stays closed for it. A dry run reports nothing.
end_job() {
  [ -n "$CUR_RUN" ] && [ -n "$CUR_JOB" ] && [ "$DRY" != 1 ] || return 0
  case "$1" in
    "DONE "*) report_job --run "$CUR_RUN" merge_queue "$CUR_JOB" passed "merge queue" 9>&- ;;
    "BACK "*) report_job --run "$CUR_RUN" merge_queue "$CUR_JOB" failed "merge queue" 9>&- ;;
  esac
  CUR_RUN=""; CUR_JOB=""  # one end per hand-over
  return 0
}
# line_job <lane field> <pr> <n>: SW-116b. Sets CUR_RUN and CUR_JOB from
# " run=<uuid> job=<id>" in the lane field, or clears both.
line_job() {
  local w run="" job="" words=()
  read -ra words <<< "$1"  # split on spaces, with no glob
  for w in "${words[@]}"; do
    case "$w" in
      run=*) [[ "${w#run=}" =~ ^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$ ]] && run="${w#run=}" ;;
      job=*) [[ "${w#job=}" =~ ^[A-Za-z0-9._:-]{1,64}$ ]] && job="${w#job=}" ;;
    esac
  done
  CUR_RUN="$run"; CUR_JOB=""
  [ -n "$run" ] && CUR_JOB="${job:-merge_queue:$2:$3}"
  return 0
}
# tell_back <BACK line>: CIV-28c. The session that handed over reads the log line
# (hand_over.sh --wait). The reason also goes to the PR as a comment, so a person
# sees it on GitHub. The log line comes first, and a failed comment changes no
# log line. A closed PR gets no comment. The reason is in a code block, so an
# @name in a tool's output tags nobody. CUR_TASK, CUR_SHA and CUR_TIER come from
# the queue line. Fix round 1: the comment drops each credential shape of the one
# list, acb_common/secret_shapes.py. When that scrub fails, the comment holds no reason.
SECRET_SHAPES_PY="${MERGE_BOT_SECRET_SHAPES:-$ROOT/packages/acb_common/acb_common/secret_shapes.py}"
PY_REDACT='
import importlib.util, sys
spec = importlib.util.spec_from_file_location("secret_shapes", sys.argv[1])
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
text = sys.stdin.buffer.read().decode("utf-8", "replace")
for rx in (mod.REDACTION_BEARER, *mod.REDACTION_SHAPES, *(rx for _, rx in mod.SECRET_SHAPES)):
    text = rx.sub("[redacted]", text)
sys.stdout.buffer.write(text.encode("utf-8"))
'
tell_back() {
  local rest="${1#BACK }" pr reason body fence='```' plain="'''" clean
  pr="${rest%% *}"; reason="${rest#* }"
  [ "$BACK_COMMENT" = 1 ] || return 0
  [ "$reason" = closed ] && return 0
  if [ "$DRY" = 1 ]; then say "DRY RUN would comment the BACK on PR $pr"; return 0; fi
  if clean="$(printf '%s' "$reason" | python3 -c "$PY_REDACT" "$SECRET_SHAPES_PY" 2>/dev/null)"; then
    reason="$clean"
  else
    reason="(no reason here: the credential scrub failed. Read the BACK line in ~/lanes/merge-bot.log on the box.)"
  fi
  reason=${reason//"$fence"/"$plain"}
  body="$(printf '%s\n' \
    "Merge bot: BACK. The bot did not merge this PR at \`${CUR_SHA:0:9}\` (task ${CUR_TASK:-unknown})." \
    "" "${fence}text" "$reason" "$fence" "" \
    "Fix the cause and push. Then hand it over again: \`bash scripts/hand_over.sh $pr ${CUR_TASK:-<task>} ${CUR_TIER:-<tier>} \"<note>\"\`." \
    "When the reason names HIGH or a person, merge it with the full loop of \`next-ticket.md\` step 7.")"
  gh_ pr comment "$pr" --body-file - <<< "$body" 9>&- >/dev/null 2>&1 || say "PR $pr: the BACK comment failed. The log line stands"
}
results() {  # results <pr>: how many DONE or BACK lines the log holds for it
  if [ -f "$LOG" ]; then grep -cE "^(DONE|BACK) $1( |$)" "$LOG"; else echo 0; fi
}
is_done() { [ -f "$LOG" ] && grep -qE "^DONE $1( |$)" "$LOG"; }

# gh JSON readers. Each prints TSV. The PR body never leaves Python.
PY_REQUIRED='
import json, sys
d = json.loads(sys.stdin.buffer.read().decode("utf-8"))
names = list(d.get("contexts") or []) + [c.get("context", "") for c in d.get("checks") or []]
seen = []
for n in names:
    if n and n not in seen:
        seen.append(n)
sys.stdout.buffer.write("".join(n + "\n" for n in seen).encode("utf-8"))
'
PY_VIEW='
import json, sys
d = json.loads(sys.stdin.buffer.read().decode("utf-8"))
body = d.get("body") or ""
verified = any(line.startswith("VERIFY: PASS") for line in body.splitlines())
merged = (d.get("mergeCommit") or {}).get("oid") or ""
# A missing isCrossRepository reads "unknown", and the bot then goes BACK.
cross = {True: "true", False: "false"}.get(d.get("isCrossRepository"), "unknown")
clean = lambda v: (v or "").replace("\t", " ").replace("\n", " ").replace("\r", " ")
row = [d.get("state") or "", "true" if d.get("isDraft") else "false", merged,
       d.get("headRefOid") or "", "1" if verified else "0", clean(d.get("headRefName")),
       cross, clean(d.get("baseRefName"))]
sys.stdout.buffer.write(("\t".join(row) + "\n").encode("utf-8"))
'
# A re-run adds a second row with the same name. Only the newest row counts.
# A queued row has no start time yet, so it is the newest.
PY_CHECKS='
import json, sys
raw = sys.stdin.buffer.read().decode("utf-8").strip()
rows = json.loads(raw) if raw else []
def when(r):
    start = r.get("startedAt") or ""
    start = "" if start.startswith("0001-") else start
    if not start and r.get("bucket") == "pending":
        return "9999"
    end = r.get("completedAt") or ""
    return start or ("" if end.startswith("0001-") else end)
best = {}
for r in rows:
    name = r.get("name") or ""
    if name not in best or when(r) >= when(best[name]):
        best[name] = r
out = "".join("%s\t%s\t%s\t%s\n" % (n, r.get("bucket") or "", r.get("link") or "", when(r)) for n, r in best.items())
sys.stdout.buffer.write(out.encode("utf-8"))
'

required=""
load_required() {
  [ -n "$required" ] && return 0
  required="$(gh_ api 'repos/{owner}/{repo}/branches/main/protection/required_status_checks' 2>/dev/null \
    | json_ "$PY_REQUIRED" 2>/dev/null | tr -d '\r')" || required=""
  [ -n "$required" ]
}

# view <pr>: prints "STATE<TAB>isDraft<TAB>merge sha<TAB>head sha<TAB>verified 1|0<TAB>head branch
# <TAB>cross-repo true|false|unknown<TAB>base branch"
view() {
  gh_ pr view "$1" --json state,isDraft,mergeCommit,headRefOid,body,headRefName,isCrossRepository,baseRefName 2>/dev/null \
    | json_ "$PY_VIEW" 2>/dev/null | tr -d '\r'
}
field() { cut -f"$1" <<< "$2"; }

# check_status <pr>: prints "ready", "wait", "red: <names>", or "rerun <run id> <start>".
# A required name with no row is not ready. "skipping" counts as a pass.
# gh pr checks exits 8 (pending) or 1 (failed) and still prints the rows, so its
# exit code is not read. A gh error prints no rows, and that reads as "wait".
check_status() {
  local pr="$1" rows name bucket link ts bad="" pending=0 rerun=""
  rows="$(gh_ pr checks "$pr" --json name,bucket,link,startedAt,completedAt 2>/dev/null \
    | json_ "$PY_CHECKS" 2>/dev/null | tr -d '\r')"
  while IFS= read -r name; do
    [ -n "$name" ] || continue
    bucket="$(awk -F'\t' -v n="$name" '$1==n {print $2; exit}' <<< "$rows")"
    link="$(awk -F'\t' -v n="$name" '$1==n {print $3; exit}' <<< "$rows")"
    ts="$(awk -F'\t' -v n="$name" '$1==n {print $4; exit}' <<< "$rows")"
    case "$bucket" in
      pass|skipping) ;;
      fail) bad="$bad${bad:+, }$name" ;;
      cancel)
        [ -n "$rerun" ] || rerun="$(sed -nE 's#.*/runs/([0-9]+).*#\1#p' <<< "$link") ${ts:-none}"
        pending=1 ;;
      *) pending=1 ;;
    esac
  done <<< "$required"
  if [ -n "$bad" ]; then echo "red: $bad"
  elif [ -n "$rerun" ]; then echo "rerun $rerun"
  elif [ "$pending" = 1 ]; then echo wait
  else echo ready; fi
}

# reset_to <sha>: drop a merge in progress and any merge commit, back to the PR head.
reset_to() { git -c rerere.enabled=false merge --abort 2>/dev/null; git reset -q --hard "$1" 2>/dev/null; }

# resolve_conflict <pr> <sha> <branch>: CIV-34a. The trial merge of <sha> with main
# conflicts. Merge main into the PR branch here and apply the rules of
# scripts/merge_conflict_rules.py. Check and test the merged tree. Commit the merge
# only when every check passed, and push it only when the head branch on GitHub is
# still <sha>. QUEUED (set by handle) is the SHA of the hand-over. The state file
# pairs it with the pushed head, so the next pass accepts the new head.
# Prints the rules (return 0), or a BACK reason (return 1), or a note (return 2).
# It never force-pushes. A failed check leaves no commit and nothing on GitHub.
# rerere stays off on every merge: the bot workdir shares the .git of ~/Metorite,
# and an rr-cache folder there turns rerere on for every worktree by itself.
resolve_conflict() {
  local pr="$1" sha="$2" branch="$3" unmerged bad="" out rules trailers="" line f changed sel rc est="" full=0 remote
  local -a picked=() resolved=()
  git checkout -q -B "$branch" "$sha" 2>/dev/null || { echo "conflict: checkout of ${sha:0:9} failed"; return 1; }
  git -c rerere.enabled=false -c merge.conflictstyle=diff3 merge --no-commit --no-ff -q origin/main >/dev/null 2>&1
  unmerged="$(git diff --name-only --diff-filter=U 2>/dev/null)"
  if [ -z "$unmerged" ]; then
    reset_to "$sha"; echo "conflict: no rule fits (the merge shows no conflicted file)"; return 1
  fi
  # A HIGH path, a workflow file and infra/postgres/ always go BACK.
  while IFS= read -r f; do
    [ -n "$f" ] || continue
    case "$f" in
      .github/workflows/*|infra/postgres/*) bad="$bad$f " ;;
      *) if grep -qE "$HIGH_PATHS_RE" <<< "$f"; then bad="$bad$f "; fi ;;
    esac
  done <<< "$unmerged"
  if [ -n "$bad" ]; then
    reset_to "$sha"
    echo "conflict: no rule fits ${bad}(a HIGH, workflow or schema path never gets a rule)"; return 1
  fi
  out="$(python3 "$ROOT/scripts/merge_conflict_rules.py" resolve --high-re "$HIGH_PATHS_RE" 2>/dev/null)"; rc=$?
  if [ "$rc" != 0 ] || [ -n "$(git diff --name-only --diff-filter=U 2>/dev/null)" ]; then
    bad="$(sed -n 's/^UNRESOLVED //p' <<< "$out" | tr '\n' ' ')"
    reset_to "$sha"; echo "conflict: no rule fits ${bad:-$(tr '\n' ' ' <<< "$unmerged")}"; return 1
  fi
  rules="$(sed -n 's/^RULE \([^ ]*\) .*/\1/p' <<< "$out" | sort -u | tr '\n' ' ')"; rules="${rules% }"
  while IFS= read -r line; do
    [ -n "$line" ] || continue
    trailers="$trailers${trailers:+$'\n'}Conflict-Rule: ${line#RULE }"
    line="${line#RULE }"; resolved+=("${line#* }")
  done < <(grep '^RULE ' <<< "$out")
  # The checks run on the merged tree, before the commit.
  changed="$(git diff --cached --name-only --diff-filter=AM origin/main 2>/dev/null)"
  while IFS= read -r f; do
    case "$f" in
      *.py) python3 -m py_compile "$f" >/dev/null 2>&1 || bad="$bad$f " ;;
      .github/workflows/*.yml|.github/workflows/*.yaml)
        python3 -c 'import sys
try:
    import yaml
except ImportError:
    sys.exit(0)
yaml.safe_load(open(sys.argv[1], encoding="utf-8"))' "$f" >/dev/null 2>&1 || bad="$bad$f " ;;
    esac
  done <<< "$changed"
  if [ -n "$bad" ]; then
    reset_to "$sha"; echo "conflict: resolved by $rules but ${bad}does not parse"; return 1
  fi
  # The tests that the resolution reaches: the conflicted test files and their
  # importers, with no scanners and no safety floor. pr-check runs the full gate
  # on the new head.
  sel="$(python3 "$ROOT/scripts/merge_conflict_rules.py" tests "${resolved[@]}" 9>&- 2>/dev/null | tr -d '\r')"
  while IFS= read -r line; do
    case "$line" in
      FULL*) full=1 ;;
      "SECONDS "*) est="${line#SECONDS }" ;;
      "TEST "*) picked+=("${line#TEST }") ;;
    esac
  done <<< "$sel"
  if [ "$full" = 1 ]; then
    reset_to "$sha"; echo "conflict: resolved by $rules but the resolution reaches every test (FULL), too many to run here"; return 1
  fi
  if ! [[ "$est" =~ ^[0-9]+$ ]]; then
    reset_to "$sha"; echo "conflict: resolved by $rules but the test selection failed"; return 1
  fi
  if [ "$est" -gt "$CONFLICT_TEST_TIMEOUT" ]; then
    reset_to "$sha"
    echo "conflict: resolved by $rules but the tests need ${est} s, over the cap of ${CONFLICT_TEST_TIMEOUT} s"; return 1
  fi
  if [ "${#picked[@]}" -gt 0 ]; then
    if ! out="$(timeout "$CONFLICT_TEST_TIMEOUT" bash -c "$CONFLICT_TEST_CMD \"\$@\"" _ "${picked[@]}" 9>&- 2>&1)"; then
      reset_to "$sha"; echo "conflict: resolved by $rules but the tests failed: $(tail -n 3 <<< "$out" | one_line)"; return 1
    fi
  fi
  if [ "$DRY" = 1 ]; then
    reset_to "$sha"
    say "DRY RUN would push the merge commit of PR $pr (rules: $rules) to $HEADREF"; echo "dry run: resolved by $rules"; return 2
  fi
  # handle refuses these before any merge work. This is the second look, right before a write.
  if [ -z "$HEADREF" ] || grep -qE "$PROTECTED_HEAD_RE" <<< "$HEADREF"; then
    reset_to "$sha"; echo "conflict: resolved by $rules but the head branch '$HEADREF' is protected or unknown"; return 1
  fi
  git -c user.name="${MERGE_BOT_GIT_NAME:-metorite-merge-bot}" -c user.email="${MERGE_BOT_GIT_EMAIL:-merge-bot@metorite.invalid}" \
    -c rerere.enabled=false commit -q -m "Merge main into the branch of PR $pr (merge bot conflict rules)" -m "$trailers" >/dev/null 2>&1 \
    || { reset_to "$sha"; echo "conflict: the merge commit failed after the rules ($rules)"; return 1; }
  out="$(push_head "$sha" resolution)"; rc=$?
  [ "$rc" = 0 ] || { echo "conflict: resolved by $rules but $out"; return "$rc"; }
  printf '%s %s\n' "${QUEUED:-$sha}" "$(git rev-parse HEAD)" > "$STATE/resolved-$pr"
  echo "$rules"; return 0
}

# push_head <sha> <what>: the ONE push of the bot (CIV-34a). The commit on HEAD goes
# to the head branch HEADREF of the PR, only when that branch on GitHub is still <sha>.
# A conflict resolution and a migration renumber (CIV-RN) both push through here.
# Returns 0 when the push worked. Else it resets to <sha>, prints the reason, and
# returns 1, or 2 for a transient error. It never force-pushes.
push_head() {
  local sha="$1" what="$2" remote out
  if [ -z "$HEADREF" ] || grep -qE "$PROTECTED_HEAD_RE" <<< "$HEADREF"; then
    reset_to "$sha"; echo "the head branch '$HEADREF' is protected or unknown"; return 1
  fi
  # A plain push is a fast-forward only. It still overwrites a branch that the author
  # moved BACK (a reset), so the branch on GitHub must still be <sha>.
  if ! remote="$(git ls-remote origin "refs/heads/$HEADREF" 9>&- 2>/dev/null)"; then
    reset_to "$sha"; echo "git ls-remote failed"; return 2
  fi
  # ls-remote matches a pattern by its tail, so take only the line of the exact ref.
  remote="$(awk -F'\t' -v r="refs/heads/$HEADREF" '$2 == r {print $1; exit}' <<< "$remote")"
  if [ "$remote" != "$sha" ]; then
    reset_to "$sha"
    echo "the head branch moved during the $what (${remote:0:9}, not ${sha:0:9}): hand over again"; return 1
  fi
  # A plain push, never --force. A rejected push means the head moved or the bot has no write reach.
  if ! out="$(git push -q origin "HEAD:refs/heads/$HEADREF" 9>&- 2>&1)"; then
    reset_to "$sha"; echo "the push failed: $(tail -n 2 <<< "$out" | one_line)"; return 1
  fi
  return 0
}

# gate <pr> <sha>: trial merge of exactly <sha>, then premerge on a bot branch.
# Returns 0 to merge. Returns 1 with the BACK reason printed. Returns 2 with a
# note printed for a transient error: the next pass tries again.
# Returns 3 with the rules printed: a conflict was resolved and pushed (CIV-34a).
# A 4th argument "conflict-only" stops after the trial merge and returns 4 when
# it is clean. A PR with a conflict gets no GitHub checks, so the bot looks early.
gate() {
  local mode="${4:-}" rules rc changed pr="$1" sha="$2" tier="$3" branch="merge-bot/pr-$1" out files try main_before main_after tail_ top own
  ensure_workdir || { echo "no workdir at $WORKDIR"; return 2; }
  cd "$WORKDIR" || { echo "cannot enter $WORKDIR"; return 2; }
  # The reset and the clean below are for the bot's own checkout only.
  top="$(git rev-parse --show-toplevel 2>/dev/null)"
  own="$(git -C "$ROOT" rev-parse --show-toplevel 2>/dev/null)"
  if [ -z "$top" ] || [ "$top" = "$own" ]; then
    echo "the workdir is the bot's own checkout (${top:-not a repo}). Set MERGE_BOT_WORKDIR to a checkout of its own"
    return 2
  fi
  # A pass that died left a merge, a change or a stray file here. Remove them.
  git -c rerere.enabled=false merge --abort 2>/dev/null; git reset --hard -q 2>/dev/null; git clean -fdq 2>/dev/null
  git fetch -q origin "+refs/heads/main:refs/remotes/origin/main" "+refs/pull/$pr/head:refs/merge-bot-pull/$pr" 2>/dev/null \
    || { echo "git fetch failed"; return 2; }
  if ! git cat-file -e "$sha^{commit}" 2>/dev/null; then
    git fetch -q origin "$sha" 2>/dev/null && git cat-file -e "$sha^{commit}" 2>/dev/null \
      || { echo "the queued head ${sha:0:9} is not on GitHub: hand over again"; return 1; }
  fi
  # The floor reads the diff the trial merge would land: main to the pinned SHA.
  if [ "$tier" != HIGH ]; then
    # --no-renames lists both sides of a rename, so a move out of a HIGH path shows.
    # A failed diff is not "no HIGH path": the gate fails closed.
    changed="$(git diff --no-renames --name-only origin/main..."$sha" 2>/dev/null)" \
      || { echo "tier floor unknown: git diff failed"; return 1; }
    files="$(grep -E "$HIGH_PATHS_RE" <<< "$changed" | head -n 3 | tr '\n' ' ')"
    if [ -n "$files" ]; then echo "tier floor HIGH, queued as $tier: ${files}- lane-merge or a person merges it"; return 1; fi
  fi
  if ! out="$(git merge-tree --write-tree --name-only origin/main "$sha" 2>&1)"; then
    files="$(sed -n '2,$p' <<< "$out" | sed '/^$/,$d' | tr '\n' ' ')"
    if [ "$CONFLICT_RULES" = 0 ]; then echo "conflict: ${files:-see git merge-tree}"; return 1; fi
    rules="$(resolve_conflict "$pr" "$sha" "merge-bot/pr-$pr")"; rc=$?
    echo "$rules"
    [ "$rc" = 0 ] && return 3
    return "$rc"
  fi
  [ "$mode" = conflict-only ] && return 4
  for try in 1 2 3; do
    # premerge.sh refuses a detached HEAD, so the SHA gets a bot-owned branch.
    git checkout -q -B "$branch" "$sha" 2>/dev/null || { echo "premerge: checkout of ${sha:0:9} failed"; return 1; }
    main_before="$(git rev-parse origin/main)"
    # 9>&-: premerge and its children do not hold the lock of this pass.
    out="$(bash -c "$PREMERGE_CMD" 9>&- 2>&1)"; prc=$?
    if [ "$prc" = 75 ]; then
      # The release freeze (task 3415): a wait, never a BACK. The next pass tries again.
      echo "release freeze: premerge waits for the release run"; return 2
    fi
    if [ "$prc" != 0 ]; then
      tail_="$(tail -n 3 <<< "$out" | one_line)"
      echo "premerge: ${tail_:-exit 1}"; return 1
    fi
    git fetch -q origin "+refs/heads/main:refs/remotes/origin/main" 2>/dev/null || { echo "git fetch after premerge failed"; return 2; }
    main_after="$(git rev-parse origin/main)"
    [ "$main_before" = "$main_after" ] && return 0
    say "PR $pr: main moved during premerge (try $try)"
  done
  echo "main moved during premerge"; return 1
}

# auto_revert_mode: AUTO_REVERT_MODE of the auto-revert unit. CIV-31d (H1): the
# bot, the auto-revert pass and lane-merge.md step g all run the ONE reader
# auto_revert_mode.sh, so they cannot see two modes. Empty when systemctl fails
# or the unit sets no mode.
auto_revert_mode() {
  bash "$ROOT/scripts/home_server/auto_revert_mode.sh" 9>&- 2>/dev/null
}

# ensure_workdir: the bot's own checkout. The first gate makes it.
ensure_workdir() {
  [ -e "$WORKDIR/.git" ] || git -C "$ROOT" worktree add -q --detach "$WORKDIR" >/dev/null 2>&1
}

# revert_tested <pr>: CIV-31b. A revert PR of the auto-revert pass (head branch
# auto-revert/...) merges only when the pass tested the failed tests on the tip
# of main now. A newer tip can hold a fix, and then the pass closes the PR.
# handle calls it before the gate (a held PR costs no trial merge and no
# premerge) and again right before the merge (main can move during premerge).
# Returns 0 to merge. Returns 1 with a BACK reason (no state file). Returns 2
# with a note: the PR waits in the queue, and the next auto-revert pass tests
# the new tip. A state file that does not parse waits too: the auto-revert pass
# writes a PERSON line for it.
# CIV-31c: it reads the tip with ls-remote in the bot's own checkout ($ROOT), so
# it needs no workdir. A held PR makes no workdir and runs no git fetch.
# CIV-31c fix round 1: it holds the PR while the mode of the auto-revert unit is
# not on, because only mode on opens the culprit's task again after the merge.
# The bot writes one HOLD line for the PR, and one more after the mode was on.
revert_tested() {
  local file="$AUTO_REVERT_STATE/open/$1.json" tested tip mode mark="$STATE/held-mode-$1"
  [ -f "$file" ] || { echo "auto-revert PR with no state file $file: a person merges it"; return 1; }
  if ! tested="$(python3 -c 'import json, sys; print(json.load(open(sys.argv[1], encoding="utf-8"))["tip"])' "$file" 2>/dev/null | tr -d '\r')" \
    || [ -z "$tested" ]; then
    echo "auto-revert PR: the state file $file does not parse. The auto-revert pass tells a person"
    return 2
  fi
  mode="$(auto_revert_mode)"
  if [ "$mode" != on ]; then
    if [ ! -e "$mark" ]; then
      record "HOLD $1 the auto-revert mode is '${mode:-unknown}', not on: nobody opens the culprit's task after a merge, so the bot holds the PR"
      [ "$DRY" = 1 ] || : > "$mark"
    fi
    echo "auto-revert PR: the auto-revert mode is '${mode:-unknown}', not on. The bot holds it"
    return 2
  fi
  rm -f "$mark"
  tip="$(git -C "$ROOT" ls-remote origin refs/heads/main 9>&- 2>/dev/null | awk -F'\t' '$2 == "refs/heads/main" {print $1; exit}')"
  [ -n "$tip" ] || { echo "git ls-remote of main failed before the auto-revert check"; return 2; }
  if [ "$tested" != "$tip" ]; then
    echo "auto-revert PR: the pass has not tested main at ${tip:0:9} (last ${tested:0:9}). It waits for the next auto-revert pass"
    return 2
  fi
  return 0
}

# freeze_open: task 3415. The release freeze of the bot's OWN checkout ($ROOT), never
# the copy of the PR head: a PR cut before the freeze has no step 00 in its
# premerge.sh. handle runs it before the gate and again right before the merge, so a
# gate that passed before 20:20 does not merge at 20:34. Returns 0 when a merge is
# allowed (an override prints its task). Otherwise it prints the reason and returns 2:
# the PR waits, and the next pass tries again. Every exit but 0 is a wait (fail closed).
freeze_open() {
  local out rc
  out="$(bash "$ROOT/scripts/release_freeze.sh" 9>&- 2>&1)"; rc=$?
  if [ "$rc" = 0 ]; then
    [ -z "$out" ] || say "$(one_line <<< "$out")"
    return 0
  fi
  if [ "$rc" = 75 ]; then echo "$out"; else echo "release freeze: the check failed (exit $rc): $out"; fi
  return 2
}

# A gh error that a later pass can get past. "unexpected EOF" is here too: when
# the re-read shows the PR still open, the merge did not land, so try again.
transient() { grep -qiE 'error connecting|timed? ?out|unexpected EOF|connection (reset|refused)|HTTP 5[0-9][0-9]|TLS handshake|could not resolve' <<< "$1"; }

handle() {
  local pr="$1" sha="$2" tier="$3" v state st out run ts mark rc reason try
  v="$(view "$pr")" || { say "PR $pr: gh cannot read it, next pass"; return; }
  [ -n "$v" ] || { say "PR $pr: gh cannot read it, next pass"; return; }
  state="$(field 1 "$v")"
  case "$state" in
    MERGED) record "DONE $pr $(field 3 "$v")"; return ;;
    CLOSED) record "BACK $pr closed"; return ;;
    OPEN) ;;
    *) say "PR $pr: state '$state', next pass"; return ;;
  esac
  if [ "$tier" = HIGH ]; then record "BACK $pr HIGH tier: lane-merge or a person merges it"; return; fi
  # The bot gates against main and can push to the head branch. So it takes only a
  # PR of this repo, with base main, from a branch that is not a protected name.
  HEADREF="$(field 6 "$v")"
  if [ "$(field 7 "$v")" != false ]; then
    record "BACK $pr the head branch is in a fork (cross-repo: $(field 7 "$v")): the bot takes only a branch of this repo"; return
  fi
  if [ "$(field 8 "$v")" != main ]; then record "BACK $pr the base is '$(field 8 "$v")', not main"; return; fi
  if [ -z "$HEADREF" ] || grep -qE "$PROTECTED_HEAD_RE" <<< "$HEADREF"; then
    record "BACK $pr the head branch '$HEADREF' is protected or empty: the bot pushes only to a PR branch"; return
  fi
  # CIV-34a: after a pushed resolution the head is the merge commit, and the hand-over
  # holds the old SHA. The state file pairs the queued SHA with the pushed head.
  QUEUED="$sha"
  if [ "$(field 4 "$v")" != "$sha" ] && [ -f "$STATE/resolved-$pr" ] \
    && [ "$(cat "$STATE/resolved-$pr")" = "$sha $(field 4 "$v")" ]; then
    sha="$(field 4 "$v")"
  fi
  if [ "$(field 4 "$v")" != "$sha" ]; then record "BACK $pr head moved after the hand-over: hand over again"; return; fi
  if [ "$(field 5 "$v")" != 1 ]; then record "BACK $pr no VERIFY: PASS line in the PR body"; return; fi
  # CIV-31b: a held auto-revert PR stops here, before the checks and the gate.
  if [[ "$HEADREF" == auto-revert/* ]]; then
    reason="$(revert_tested "$pr")"; rc=$?
    case "$rc" in
      0) ;;
      2) say "PR $pr: $(one_line <<< "$reason"), next pass"; return ;;
      *) record "BACK $pr $(one_line <<< "$reason")"; return ;;
    esac
  fi
  load_required || { say "PR $pr: cannot read the required checks, next pass"; return; }
  st="$(check_status "$pr")"
  case "$st" in
    wait)
      # A PR with a conflict gets no checks from GitHub, so look for a conflict now.
      reason="$(gate "$pr" "$sha" "$tier" conflict-only)"; rc=$?
      case "$rc" in
        3) record "RESOLVED $pr $(one_line <<< "$reason")" ;;
        1) record "BACK $pr $(one_line <<< "$reason")" ;;
        2) say "PR $pr: $(one_line <<< "$reason"), next pass" ;;
        *) say "PR $pr: required checks not ready" ;;
      esac
      return ;;
    red:*) record "BACK $pr $st"; return ;;
    rerun*)
      # --failed keeps the run id, so the mark holds the start time of the cancelled
      # attempt. The same time means the rerun has not started. A new time means
      # the new attempt was cancelled too.
      set -- $st; run="$2"; ts="${3:-none}"; mark="$STATE/rerun-$pr-$run"
      if [ ! -e "$mark" ]; then
        if [ "$DRY" = 1 ]; then say "DRY RUN would: gh run rerun $run --failed"
        else printf '%s\n' "$ts" > "$mark"; gh_ run rerun "$run" --failed >/dev/null 2>&1 || say "PR $pr: rerun of $run failed"; fi
      elif [ -s "$mark" ] && [ "$(cat "$mark")" != "$ts" ]; then
        record "BACK $pr cancelled twice: run $run"
      fi
      return ;;
  esac
  # Task 3415: the freeze of the bot's own checkout, before the gate costs a premerge.
  reason="$(freeze_open)" || { say "PR $pr: $(one_line <<< "$reason"), next pass"; return; }
  reason="$(gate "$pr" "$sha" "$tier")"; rc=$?
  case "$rc" in
    0) ;;
    3) record "RESOLVED $pr $(one_line <<< "$reason")"; return ;;
    2) say "PR $pr: $(one_line <<< "$reason"), next pass"; return ;;
    *) record "BACK $pr $(one_line <<< "$reason")"; return ;;
  esac
  if [[ "$HEADREF" == auto-revert/* ]]; then
    # Main can move during premerge. Read it again right before the merge.
    reason="$(revert_tested "$pr")"; rc=$?
    case "$rc" in
      0) ;;
      2) say "PR $pr: $(one_line <<< "$reason"), next pass"; return ;;
      *) record "BACK $pr $(one_line <<< "$reason")"; return ;;
    esac
  fi
  # Task 3415: the clock moved during the gate. Read the freeze again right before the merge.
  reason="$(freeze_open)" || { say "PR $pr: $(one_line <<< "$reason"), next pass"; return; }
  if [ "$DRY" = 1 ]; then
    say "DRY RUN would: gh pr ready $pr (if draft), gh pr merge $pr --squash --match-head-commit $sha"; return
  fi
  if [ "$(field 2 "$v")" = true ]; then gh_ pr ready "$pr" >/dev/null 2>&1; fi
  # --match-head-commit: GitHub refuses the merge when the head moved after the gate.
  # "Base branch was modified": main moved during the call. A retry works.
  for try in 1 2 3; do
    out="$(gh_ pr merge "$pr" --squash --match-head-commit "$sha" 2>&1)" && break
    grep -qi 'base branch was modified' <<< "$out" || break
    # CIV-31b: main moved, and the auto-revert pass has not tested the new tip.
    # No retry: the PR waits, and the next pass runs revert_tested again.
    [[ "$HEADREF" == auto-revert/* ]] && break
    [ "$try" -lt 3 ] && sleep "$MERGE_RETRY_WAIT"
  done
  # A gh error can hide a merge that landed, so read the state again.
  v="$(view "$pr")"
  if [ -z "$v" ]; then say "PR $pr: cannot read it after the merge call, next pass"; return; fi
  if [ "$(field 1 "$v")" = MERGED ]; then record "DONE $pr $(field 3 "$v")"
  elif transient "$out" || grep -qi 'base branch was modified' <<< "$out"; then say "PR $pr: the merge call failed ($(one_line <<< "$out")), next pass"
  else record "BACK $pr merge failed: $(one_line <<< "$out")"; fi
}

# renumber <pr> <sha>: CIV-RN, the merge gate sets the migration number (R1). It checks
# out <sha> on the bot branch. It reads the migrations that the PR adds at the top level
# of infra/postgres/, the same files that make main's highest number. A subfolder
# (infra/postgres/generated/) never counts. When one of them is at or below main's
# highest, every added migration at or above the lowest such number moves, so the PR
# keeps its own order (R6: an ALTER never lands before its CREATE). Each moves first to
# a free work number (900000 and up), and then, lowest first, to a number that the box
# ledger books: reserve_migration.sh (lane RN_LANE, task RN_TASK, this PR). The tool is
# MAIN's scripts/renumber_migration.py, never the copy of the PR branch, so a PR cannot
# change what runs with the push reach of the bot. One commit holds all the moves, and
# push_head pushes it (CIV-34a, no force). Then one log line goes out:
#   RENUMBERED <pr> <old>-><new>[, ...][ check by hand: <file>:<line>[, ...]]
# The check-by-hand list names the prose lines that still say "migration <old>".
# It prints the new head SHA, or "nothing to renumber". Any failure resets to <sha> and
# pushes nothing. A number that the ledger booked before a failure stays booked: only
# reserve_migration.sh writes the ledger.
RESERVE_CMD="${MERGE_BOT_RESERVE:-$HOME/lanes/reserve_migration.sh}"
RN_WORK_BASE=900000
renumber() {
  local pr="$1" sha="$2" branch="merge-bot/pr-$1" v now added main_top n f i out new moved="" pairs="" top own
  local py tmpf min_low="" review="" book
  local -a nums=() files=() temps=()
  v="$(view "$pr")"
  [ -n "$v" ] || { echo "gh cannot read PR $pr"; return 1; }
  [ "$(field 1 "$v")" = OPEN ] || { echo "PR $pr is $(field 1 "$v"), not open"; return 1; }
  [ "$(field 7 "$v")" = false ] || { echo "the head branch of PR $pr is in a fork: the bot pushes only to a branch of this repo"; return 1; }
  [ "$(field 8 "$v")" = main ] || { echo "the base of PR $pr is '$(field 8 "$v")', not main"; return 1; }
  HEADREF="$(field 6 "$v")"
  if [ -z "$HEADREF" ] || grep -qE "$PROTECTED_HEAD_RE" <<< "$HEADREF"; then
    echo "the head branch '$HEADREF' is protected or empty"; return 1
  fi
  now="$(field 4 "$v")"
  [ "$now" = "$sha" ] || { echo "the head of PR $pr is ${now:0:9}, not ${sha:0:9}: use the head now"; return 1; }
  [[ "$RN_LANE" =~ ^[A-Za-z0-9_.-]+$ ]] || { echo "--lane may hold letters, digits, dot, dash and underscore only"; return 1; }
  [ -n "$RN_TASK" ] || RN_TASK="pr$pr"
  [[ "$RN_TASK" =~ ^[A-Za-z0-9_.-]+$ ]] || { echo "--task may hold letters, digits, dot, dash and underscore only"; return 1; }
  ensure_workdir || { echo "no workdir at $WORKDIR"; return 1; }
  cd "$WORKDIR" || { echo "cannot enter $WORKDIR"; return 1; }
  top="$(git rev-parse --show-toplevel 2>/dev/null)"
  own="$(git -C "$ROOT" rev-parse --show-toplevel 2>/dev/null)"
  if [ -z "$top" ] || [ "$top" = "$own" ]; then
    echo "the workdir is the bot's own checkout (${top:-not a repo}). Set MERGE_BOT_WORKDIR to a checkout of its own"; return 1
  fi
  git -c rerere.enabled=false merge --abort 2>/dev/null; git reset --hard -q 2>/dev/null; git clean -fdq 2>/dev/null
  git fetch -q origin "+refs/heads/main:refs/remotes/origin/main" "+refs/pull/$pr/head:refs/merge-bot-pull/$pr" 2>/dev/null \
    || { echo "git fetch failed"; return 1; }
  git cat-file -e "$sha^{commit}" 2>/dev/null || { echo "the head ${sha:0:9} is not on GitHub"; return 1; }
  # Top level only, as main_top reads it. Each line: <number><TAB><path>, lowest first.
  added="$(git diff --name-only --diff-filter=A origin/main..."$sha" -- infra/postgres/ 2>/dev/null \
    | sed -nE 's#^infra/postgres/0*([0-9]+)_[^/]*\.sql$#\1\t&#p' | sort -n)" || { echo "git diff failed"; return 1; }
  main_top="$(git ls-tree --name-only origin/main infra/postgres/ \
    | sed -nE 's#^infra/postgres/0*([0-9]+)_[^/]*\.sql$#\1#p' | sort -n | tail -1)"
  main_top="${main_top:-0}"
  while IFS=$'\t' read -r n f; do
    [ -n "$n" ] && [ -z "$min_low" ] && [ "$n" -le "$main_top" ] && min_low="$n"
  done <<< "$added"
  if [ -z "$min_low" ]; then echo "nothing to renumber"; return 0; fi
  while IFS=$'\t' read -r n f; do
    [ -n "$n" ] && [ "$n" -ge "$min_low" ] && { nums+=("$n"); files+=("$f"); }
  done <<< "$added"
  if [ "$DRY" = 1 ]; then
    echo "dry run: would renumber ${nums[*]} above main's $main_top on PR $pr"; return 0
  fi
  book="${RENUMBER_BOOK_CMD:-}"
  if [ -z "$book" ]; then
    [ -x "$RESERVE_CMD" ] || { echo "no ledger script at $RESERVE_CMD: run this on the home box"; return 1; }
    book="$(printf '%q ' "$RESERVE_CMD" "$RN_LANE" "$RN_TASK" "$pr")"
  fi
  # Main's copy of the tool, outside the workdir.
  tmpf="$(mktemp "$STATE/renumber_migration.XXXXXX")" || { echo "mktemp failed"; return 1; }
  py="$tmpf.py"; mv "$tmpf" "$py"
  if ! git show origin/main:scripts/renumber_migration.py > "$py" 2>/dev/null; then
    rm -f "$py"; echo "cannot read origin/main:scripts/renumber_migration.py"; return 1
  fi
  git checkout -q -B "$branch" "$sha" 2>/dev/null || { rm -f "$py"; echo "checkout of ${sha:0:9} failed"; return 1; }
  # Step 1: each file to a work number, so no booked number meets a file of the PR.
  for i in "${!nums[@]}"; do
    n="${nums[$i]}"; f="${files[$i]}"
    if ! out="$(python3 "$py" "$n" "$((RN_WORK_BASE + i))" --file "$f" --repo "$WORKDIR" --no-test 9>&- 2>&1)"; then
      rm -f "$py"; reset_to "$sha"; echo "the renumber of $n failed: $(tail -n 2 <<< "$out" | one_line)"; return 1
    fi
    review="$review$(sed -nE '/^CHECK BY HAND/,$ s#^  ([^ ]+:[0-9]+):.*#\1#p' <<< "$out" | tr '\n' ' ')"
    temps+=("$(sed -nE 's#^moved .* -> (.*)$#\1#p' <<< "$out" | head -n 1)")
  done
  # Step 2: lowest first, each to the next number of the ledger.
  for i in "${!nums[@]}"; do
    n="${nums[$i]}"; f="$(basename "${files[$i]}")"; f="${f%%_*}"
    if ! out="$(RENUMBER_BOOK_CMD="$book" python3 "$py" "$((RN_WORK_BASE + i))" --file "${temps[$i]}" --width "${#f}" \
      --repo "$WORKDIR" --no-test 9>&- 2>&1)"; then
      rm -f "$py"; reset_to "$sha"; echo "the renumber of $n failed: $(tail -n 2 <<< "$out" | one_line)"; return 1
    fi
    new="$(sed -nE 's#^moved .* -> (.*/)?0*([0-9]+)_[^/]*$#\2#p' <<< "$out" | head -n 1)"
    [[ "$new" =~ ^[0-9]+$ ]] || { rm -f "$py"; reset_to "$sha"; echo "the renumber of $n printed no new number"; return 1; }
    moved="$moved${moved:+, }$n to $new"; pairs="$pairs${pairs:+, }$n->$new"
  done
  rm -f "$py"
  git add -u 2>/dev/null
  if [ -n "$(git status --porcelain --untracked-files=all | grep -v '^[MRADC] ' || true)" ]; then
    reset_to "$sha"; git clean -fdq 2>/dev/null; echo "the tree is dirty after the renumber: nothing pushed"; return 1
  fi
  git -c user.name="${MERGE_BOT_GIT_NAME:-metorite-merge-bot}" -c user.email="${MERGE_BOT_GIT_EMAIL:-merge-bot@metorite.invalid}" \
    commit -q -m "merge gate: renumber migration $moved above main's $main_top (R1)" >/dev/null 2>&1 \
    || { reset_to "$sha"; echo "the renumber commit failed"; return 1; }
  out="$(push_head "$sha" renumber)" || { echo "renumbered $pairs but $out"; return 1; }
  review="$(sort -u <<< "$(tr ' ' '\n' <<< "$review")" | sed '/^$/d' | paste -sd, - | sed 's/,/, /g')"
  [ -z "$review" ] || say "PR $pr: these lines still say the old number. Check them by hand: $review"
  record "RENUMBERED $pr $pairs${review:+ check by hand: $review}"
  git rev-parse HEAD
  return 0
}

if [ -n "$RN_PR" ]; then
  CUR_SHA="$RN_SHA"; CUR_TASK="$RN_TASK"
  out="$(renumber "$RN_PR" "$RN_SHA")"; rc=$?
  if [ "$rc" != 0 ]; then say "renumber of PR $RN_PR refused: $(one_line <<< "$out")"; exit 1; fi
  printf '%s\n' "$out"
  exit 0
fi

# The nth hand-over of a PR waits for the nth result line, so a lane can hand a
# PR over again after a BACK. A DONE ends the PR for good: a stray later
# hand-over of a merged PR is skipped, and it never gets a second merge.
declare -A nth=()
seen=""
while IFS= read -r line <&3; do
  line="${line%$'\r'}"
  case "$line" in ''|'#'*) continue ;; esac
  pr="$(cut -f1 <<< "$line")"; task="$(cut -f2 <<< "$line")"; lane="$(cut -f4 <<< "$line")"
  sha="$(cut -f5 <<< "$line")"; tier="$(cut -f6 <<< "$line")"
  if [ "$(awk -F'\t' '{print NF}' <<< "$line")" != 7 ] \
    || [[ ! "$pr" =~ ^[0-9]+$ ]] || [[ ! "$sha" =~ ^[0-9a-f]{40}$ ]] \
    || [[ ! "$tier" =~ ^(LOW|STANDARD|HIGH)$ ]]; then
    say "bad queue line (7 fields: PR task worktree lane head_sha tier note): $(one_line <<< "$line")"
    continue
  fi
  nth[$pr]=$(( ${nth[$pr]:-0} + 1 ))
  case " $seen " in *" $pr "*) continue ;; esac
  if is_done "$pr"; then seen="$seen $pr"; continue; fi
  [ "${nth[$pr]}" -eq "$(( $(results "$pr") + 1 ))" ] || continue
  seen="$seen $pr"
  CUR_TASK="$task"; CUR_SHA="$sha"; CUR_TIER="$tier"
  line_job "$lane" "$pr" "${nth[$pr]}"
  say "PR $pr at ${sha:0:9} (task $task, $lane, $tier)"
  handle "$pr" "$sha" "$tier"
done 3< "$QUEUE"
exit 0
