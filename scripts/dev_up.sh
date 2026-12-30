#!/usr/bin/env bash
# ════════════════════════════════════════════════════════════════════════════
# dev_up.sh: the whole Metorite app on THIS machine, in one command (LD-1).
#
#   bash scripts/dev_up.sh                  start. The first run builds and seeds.
#   bash scripts/dev_up.sh --status         what runs, on which port
#   bash scripts/dev_up.sh --check          health, then the tenant-isolation check
#   bash scripts/dev_up.sh --logs [gateway|web|migrate|seed|restore|console|operator]
#   bash scripts/dev_up.sh --env            the URLs and DSNs, as export lines
#   bash scripts/dev_up.sh --psql [args]    open psql on the local database (owner role)
#   bash scripts/dev_up.sh --stop           stop the gateway and the web app
#   bash scripts/dev_up.sh --down           stop, then remove the containers and the data
#   bash scripts/dev_up.sh --reset          --down, then a fresh start (the same data)
#   bash scripts/dev_up.sh --operator       the operator console ONLY: its database, the
#                                           Customer Console API, the app and a mail file.
#                                           DEV_UP_BRAND=aroh gives the Aroh look.
#   bash scripts/dev_up.sh --refresh-flags  retired with the staging box (D144). Exits 2, unless DEV_UP_FLAGS_HOST names a host.
#   DEV_UP_ORGS_ON="GUIDE_ORGS" bash scripts/dev_up.sh   a per-org dark switch on, for a preview
#   DEV_UP_TOOL_PACKS="studio" bash scripts/dev_up.sh    chat tool packs on, for every org of the stack
#   DEV_UP_TOOL_BUILD=1 bash scripts/dev_up.sh            the build_tool demo, for the demo org only
#   DEV_UP_MY_DAY_PROVIDERS="chat" bash scripts/dev_up.sh  the gated sources of My Day on, by id
#   DEV_UP_DURABLE_ASKS=1 bash scripts/dev_up.sh          a chat question that nobody answered stays, and
#                                           DEV_UP_ASK_PARK_SECONDS=20 parks its run after 20 s, not 600 s
#
#   LOCAL FIRST (task 5594, docs/local_first.md). Both options stay on for the
#   stack until you turn them off:
#     --model            a real AI model: the local router on the model port, with
#                        YOUR key from ~/.metorite/secrets/llm.env (DEV_MODEL_KEY_FILE).
#                        --no-model turns it off. The key never goes on argv or in a log.
#                        Each model call adds one line to .dev_up/model-spend.jsonl: the
#                        model, the tokens and the time (evals/studio_builds/spend.py).
#                        DEV_MODEL_MAX_BUDGET_USD=10 caps the router at USD 10 (in memory,
#                        from 0 at each start). A running router keeps its cap: --restart model.
#     --profile <name>   the switches of a feature for the orgs of this stack, from
#                        scripts/dev_up/profiles/<name>.env (studio). --profile none clears.
#     --files            a local object store (MinIO) on port 6500 + the slot, and the
#                        Studio file upload on (STU-FILE). --no-files turns it off.
#   bash scripts/dev_up.sh --restart gateway|web|model   one process again, fast.
#     On Windows the gateway starts with no auto-reload (the reload hangs there),
#     so a Python edit needs --restart gateway. DEV_UP_RELOAD=1 keeps the reload.
#
#   bash scripts/dev_up.sh --data prod --as <email>   production's copy (LD-8b)
#     --data demo|prod  the data of the stack. demo is the default. A switch needs --reset.
#     --copy DIR        the copy to restore. The default is the newest folder in
#                       $PROD_COPY_DIR (~/.metorite/prod-copy), from scripts/prod_copy.sh.
#     --as <email>      the member to sign in as: an active member in the copy.
#                       With no --as, it lists the active members and stops.
#     --db-only         build the database, then stop. No gateway and no web app.
#
# WHAT YOU GET, per worktree, on 127.0.0.1 only:
#   * Postgres (pgvector) with the whole ladder AND the RLS promotion, so FORCE
#     ROW LEVEL SECURITY binds as it binds in production;
#   * a Redis of its own, so two stacks never share a cache;
#   * the gateway as the NON-superuser role acb_app, with --reload;
#   * the web app (next dev), signed in as dev@fracktal.in;
#   * two made-up organizations from scripts/demo_seed/seed_demo.py: Kite & Co.
#     (yours) and Northwind (the other tenant, so a leak shows).
#
# WITH --data prod (engineering_practice.md §1.3.1):
#   * Postgres 17, because the copy is pg_dump 17 output (archive format 1.16);
#   * the restore of scripts/staging_refresh.sh steps 4 to 6, inside the container;
#   * the pg17 container runs with -c maintenance_work_mem=256MB. An IVFFlat
#     index on the embeddings of a large mailbox needs more than the 64 MB
#     default. That stopped production's nightly verify on 2026-10-31;
#   * DELETE FROM push_subscriptions on each start, before the gateway starts;
#   * no demo seed and no RLS promotion replay, because the copy holds both;
#   * production's switches from the copy's flags.env, with the outbound ones OFF;
#   * the web app signed in as the --as member.
#
# WHY THE LADDER RUNS INSIDE THE CONTAINER. Measured 2026-10-30 on the Windows
# PC: scripts/apply_migrations.sh from Git Bash took 515 s for 310 files, and
# 89 s with nothing to apply. Process start-up under Git Bash is the cost. The
# same script inside the Linux container took 38 s and 6 s.
#
# NOTHING LEAVES THIS MACHINE:
#   * each process starts with a CLEAN environment (env -i), so a key in your
#     shell never reaches the stack;
#   * the script refuses a checkout with a .env, because the gateway and
#     Next.js read .env files themselves;
#   * production's switches come across with the outbound ones held OFF, by
#     the same pattern as scripts/staging_refresh.sh.
#
# Fences: tests/unit/test_dev_up.py, and tests/unit/test_dev_up_prod_r8.py (R8).
# ════════════════════════════════════════════════════════════════════════════
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO="${DEV_UP_REPO:-$(cd "$SCRIPT_DIR/.." && pwd)}"
# In the dev container (docs/local_first.md section 7), Postgres and Redis run as
# SIBLING containers on the host Docker. The app reaches them at DEV_UP_DB_HOST
# (host.docker.internal there), and not at 127.0.0.1. DEV_UP_BIND is the host
# address that the two ports bind to. Both keep their old value on a plain host.
DB_HOST="${DEV_UP_DB_HOST:-127.0.0.1}"
DB_BIND="${DEV_UP_BIND:-127.0.0.1}"
IN_CONTAINER="${DEV_UP_IN_CONTAINER:-0}"
STATE_DIR="$REPO/.dev_up"
STATE="$STATE_DIR/state"
FLAGS_FILE="${DEV_UP_FLAGS_FILE:-$SCRIPT_DIR/dev_up/prod_flags.env}"
# The member the stack signs in as. --data prod replaces it with --as.
ME="dev@fracktal.in"
PG_IMAGE_DEMO="pgvector/pgvector:pg16"
# pg_dump 17 writes archive format 1.16, and pg_restore 16 cannot read it.
PG_IMAGE_PROD="pgvector/pgvector:pg17"
# Set per mode by set_mode.
PG_IMAGE="$PG_IMAGE_DEMO"
REDIS_IMAGE="redis:7-alpine"
# --files (STU-FILE slice 10, task 5778): the local object store. MinIO no longer
# publishes its own image, so this is the community build that backup_and_restore.md
# §6.2 uses, pinned by its digest (RELEASE.2026-08-04T00-00-00Z). The image holds mc.
FILES_IMAGE="pgsty/minio@sha256:b6bfe7239bfc83fb90d31612d9704d86039dd714f7904b3f1ad68f211e602372"
FILES_BUCKET="metorite-dev-files"
FILES_USER="metorite-dev"
# The folder of copies that scripts/prod_copy.sh writes (LD-8a). One folder for
# each copy, named by its UTC time, with these five files.
PROD_COPY_BASE="${PROD_COPY_DIR:-${HOME:-}/.metorite/prod-copy}"
COPY_FILES=(staging.dump roles.txt extensions.txt flags.env SHA256SUMS)
# The local model router (task 5594). The version carries the Gemini 4 patch of
# task 5552 (scripts/dev_up/run_model_router.py). LiteLLM has no wheels for
# Python 3.14, so the router runs on 3.12.
LITELLM_VERSION="1.103.0"
MODEL_PYTHON="3.12"
PROFILE_DIR="${DEV_UP_PROFILE_DIR:-$SCRIPT_DIR/dev_up/profiles}"
# A profile never turns these on: they run work with no person watching, reach
# the web, or spend credits. HELD covers the outbound ones.
PROFILE_DENY='(WORKFLOW_UNATTENDED|WEB_RESEARCH|USER_TOOL|SANDBOX|SKILL_TESTS|RESIDENCY|CREDIT|BILLING)'

case "$(uname -s)" in MINGW*|MSYS*|CYGWIN*) WIN=1 ;; *) WIN=0 ;; esac

# The SAME pattern as scripts/staging_refresh.sh step 6. A switch whose name
# matches it reaches a person or a third party, so it stays OFF here.
# tests/unit/test_dev_up.py fails when the two copies differ. MAIL holds
# CRM_FORMS_MAIL_ORGS, which has no EMAIL in its name (CRM-FORMS S13a).
# FILE_SWEEP reaches no person. It deletes each stored file that its own database
# does not name, so a copy of production must never run it (STU-FILE slice 5).
HELD='(WHATSAPP|MEETING_BOT|EMAIL|MAIL|REACH_|INVITE|CUSTOMER_CONSOLE|SELF_SERVE|SIGNUP|GMAIL|MSFT|SYNC|SEND|OUTBOUND|NOTIFY|PUSH|DIGEST|WEBHOOK|SMS|SCHEDULER|FILE_SWEEP)'
SWITCH='^(NEXT_PUBLIC_[A-Z0-9_]+|[A-Z0-9_]+_ENABLED|[A-Z0-9_]+_LENS|IDENTITY_CUTOVER|ACB_GRAPH_TENANT_BIND)$'
# Also OFF here: the Console bootstrap needs the Console database, and the
# local stack does not run one.
LOCAL_OFF='^(CONSOLE_BOOTSTRAP_ENABLED)$'
# Two loops start unless told not to (tests/unit/test_launch_defang_kill_switches.py).
# They stay off even when the flags file does not name them.
FORCED_OFF=(EMAIL_SYNC_ENABLED=false EMAIL_BACKGROUND_SYNC_ENABLED=false WORKFLOW_SCHEDULER_ENABLED=false)

say()  { printf '%s\n' "$*"; }
fail() { printf 'dev_up: %s\n' "$*" >&2; exit 1; }
dk()   { MSYS_NO_PATHCONV=1 docker "$@"; }
val()  { { grep -E "^$1=" "$STATE" 2>/dev/null || true; } | tail -1 | cut -d= -f2-; }
# set_state <KEY> <value>: replace one line of the state file.
set_state() {
  { grep -vE "^$1=" "$STATE" 2>/dev/null || true; printf '%s=%s\n' "$1" "$2"; } > "$STATE.tmp"
  mv -f "$STATE.tmp" "$STATE"
}

# ── The environment each process gets ──────────────────────────────────────

base_env() {
  local v names
  if [ "$WIN" = 1 ]; then
    names="PATH SYSTEMROOT WINDIR COMSPEC PATHEXT TEMP TMP USERPROFILE HOME APPDATA LOCALAPPDATA PROGRAMDATA USERNAME NUMBER_OF_PROCESSORS PROCESSOR_ARCHITECTURE"
  else
    names="PATH HOME USER LANG TMPDIR"
  fi
  for v in $names; do
    [ -n "${!v:-}" ] && printf '%s=%s\n' "$v" "${!v}"
  done
  printf 'PYTHONUTF8=1\nPYTHONIOENCODING=utf-8\n'
}

# flag_env <root|workbench>: production's switches for one scope, held ones off.
flag_env() {
  local scope="$1" line name value
  declare -A out=()
  if [ -f "$FLAGS_FILE" ]; then
    while IFS= read -r line; do
      # A Windows checkout can give the file CRLF endings. With the CR left on,
      # the strict test below dropped every line, and no switch reached the stack.
      line="${line%$'\r'}"
      case "$line" in "$scope":*) ;; *) continue ;; esac
      line="${line#"$scope":}"
      [[ "$line" =~ ^[A-Z0-9_]+=[A-Za-z0-9_.:-]{0,64}$ ]] || continue
      name="${line%%=*}"
      value="${line#*=}"
      [[ "$name" =~ $SWITCH ]] || continue
      [[ "$name" =~ (KEY|SECRET|TOKEN|PASSWORD|PASSWD|DSN|URL|PASS) ]] && continue
      if [[ "$name" =~ $HELD ]] || [[ "$name" =~ $LOCAL_OFF ]]; then
        case "$value" in 0|1) value=0 ;; *) value=false ;; esac
      fi
      out["$name"]="$value"
    done < "$FLAGS_FILE"
  fi
  if [ "$scope" = root ]; then
    for line in "${FORCED_OFF[@]}"; do out["${line%%=*}"]="${line#*=}"; done
  fi
  for name in "${!out[@]}"; do printf '%s=%s\n' "$name" "${out[$name]}"; done | sort
}

# orgs_on: the per-org switches that DEV_UP_ORGS_ON names, on for every org of
# THIS stack ("*"), so a dark feature behind a *_ORGS list can show in a local
# preview (D145). A held switch and a name that is not *_ORGS stay out.
#   DEV_UP_ORGS_ON="GUIDE_ORGS" bash scripts/dev_up.sh
orgs_on() {
  local name
  for name in ${DEV_UP_ORGS_ON:-}; do
    if [[ ! "$name" =~ ^[A-Z0-9_]+_ORGS$ ]] || [[ "$name" =~ $HELD ]]; then
      printf 'dev_up: DEV_UP_ORGS_ON skips %s (a *_ORGS name that is not held)\n' "$name" >&2
      continue
    fi
    printf '%s=*\n' "$name"
  done
}

# STUDIO_ORGS=* is the AI Studio skill switch (STU-F2b). It is not a name of the
# SWITCH pattern, so production's flags cannot carry it. The stack on this PC holds
# two made-up orgs, so a fixed line here flips no box. APP_REQUESTS_ORGS=* is the
# same for the list "Waiting for you" of MCP-P1b-1, so the owner can preview it.
# CALENDAR_EVENTS=true (gateway) and NEXT_PUBLIC_CALENDAR_EVENTS=1 (web app) turn on the
# calendar EVENT STORE only. CALENDAR_EVENTS is not in the SWITCH pattern, so the flags file
# cannot carry it. The flags file has no NEXT_PUBLIC_CALENDAR_EVENTS line, so the fixed line
# sets it. Production sets the web half in deploy/gcp/env/workbench.env.local.template.
# Without them a local stack made no calendar event, and the demo seed printed "CALENDAR_EVENTS
# is off". Calendar sync to Google and Outlook stays off: every CALENDAR_SYNC_* name is an org
# list that defaults to empty, and no line here sets one. This stack holds made-up orgs, so
# the fixed lines flip no box. Fence: tests/unit/test_dev_up.py (TestCalendarEvents).
# The direct-write key of AI Studio (STU-D2b). Both halves need the same key: the web app
# signs the proof, and the gateway checks it. The key is NOT in this repo and NOT in the
# flags file. The operator sets DEV_UP_STUDIO_DIRECT_KEY in the shell that starts the
# stack (a value of 32 bytes or more, and not the gateway token). With no value, no
# write is direct and the Studio blocks only read.
studio_key_env() {
  if [ -n "${DEV_UP_STUDIO_DIRECT_KEY:-}" ]; then
    printf 'STUDIO_DIRECT_KEY=%s\n' "$DEV_UP_STUDIO_DIRECT_KEY"
  fi
}

# GATEWAY_URL (task 2455): the skill tools of packages/acb_skills, the agents
# in apps/agents and the skills in apps/skills call the gateway at GATEWAY_URL,
# and they default to :8080. On a dev machine the local model router listens there, so each tool
# call went to the router. The gateway of the stack names its own port.
#
# tool_packs_env (task 2455): the chat tool packs that DEV_UP_TOOL_PACKS names,
# on for every org of THIS stack. TOOL_PACKS is not a name of the SWITCH
# pattern, so production's flags cannot carry it, and on a box it is
# owner-only (work_plan.md section 6 D4). This stack holds two made-up orgs, so
# a line here turns on no pack on a box. Empty (the default) gives no pack.
#   DEV_UP_TOOL_PACKS="studio" bash scripts/dev_up.sh
tool_packs_env() {
  local packs="${DEV_UP_TOOL_PACKS:-}"
  packs="${packs// /}"
  [ -n "$packs" ] || return 0
  if [[ ! "$packs" =~ ^(\*|[a-z0-9_-]+(,[a-z0-9_-]+)*)$ ]]; then
    printf 'dev_up: DEV_UP_TOOL_PACKS skips %s (a comma list of pack slugs, or *)\n' "$packs" >&2
    return 0
  fi
  printf '%s\n' "TOOL_PACKS=$packs" "TOOL_PACKS_ORGS=*"
}

# my_day_env (WAIT-1a, chat_run_continuity.md section 8): the settings that show
# a chat question on My Day. Their names are not in the SWITCH pattern, so
# production's flags cannot carry them. Each one is off by default, and then it
# prints nothing. The org switch itself goes through DEV_UP_ORGS_ON. Fence:
# tests/unit/test_dev_up.py (TestMyDayChat).
#   DEV_UP_DURABLE_ASKS=1 DEV_UP_ASK_PARK_SECONDS=20 DEV_UP_MY_DAY_PROVIDERS="chat" \
#     DEV_UP_ORGS_ON="MY_DAY_CHAT_ORGS" bash scripts/dev_up.sh
my_day_env() {
  local list="${DEV_UP_MY_DAY_PROVIDERS:-}" park="${DEV_UP_ASK_PARK_SECONDS:-}"
  list="${list// /}"
  if [ -n "$list" ]; then
    if [[ "$list" =~ ^[a-z_]+(,[a-z_]+)*$ ]]; then
      printf 'MY_DAY_PROVIDERS=%s\n' "$list"
    else
      printf 'dev_up: DEV_UP_MY_DAY_PROVIDERS skips %s (a comma list of source ids)\n' "$list" >&2
    fi
  fi
  if [ "${DEV_UP_DURABLE_ASKS:-}" = 1 ]; then printf 'CHAT_DURABLE_ASKS=true\n'; fi
  if [ -n "$park" ]; then
    if [[ "$park" =~ ^[1-9][0-9]{0,4}$ ]]; then
      printf 'CHAT_ASK_PARK_SECONDS=%s\n' "$park"
    else
      printf 'dev_up: DEV_UP_ASK_PARK_SECONDS skips %s (whole seconds, 1 to 99999)\n' "$park" >&2
    fi
  fi
}

# tool_build_env (SBX-4b2, agent_sandbox.md §12.4 decision 16): the settings
# of the rung 6b demo, for the seeded demo org of THIS stack only. Off by
# default, and then it prints nothing. DEV_UP_TOOL_BUILD=1 turns it on. The
# org is the 'default' org that the ladder makes and the demo seed fills.
# DEV_UP_DEMO_ORG_ID names it for --print-env, where no database runs.
# DEV_UP_DOOR_UPSTREAM is the <ip>:<port> where the egress proxy reaches the
# gateway. Its default is the docker bridge address and the gateway port.
# With --data prod there is no seeded org, so the start refuses
# (check_tool_build). SBX-20b (agent_sandbox.md §12.8 decision 9) adds
# USER_TOOL_INLINE_ORGS, the inline build, for the same org only.
# Fence: tests/unit/test_dev_up.py.
#   DEV_UP_TOOL_BUILD=1 bash scripts/dev_up.sh
demo_org_id() {
  local org="${DEV_UP_DEMO_ORG_ID:-}"
  if [ -z "$org" ]; then
    org="$(dk exec -i "$NAME-pg" psql -X -q -U acb -d acb_dev -tA \
      -c "SELECT id FROM organization WHERE slug = 'default'" < /dev/null 2>/dev/null | tr -d '\r ')" || org=""
  fi
  [[ "$org" =~ ^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$ ]] || return 1
  printf '%s' "$org"
}

door_upstream() {
  local up="${DEV_UP_DOOR_UPSTREAM:-}" ip
  if [ -z "$up" ]; then
    ip="$(dk network inspect -f '{{(index .IPAM.Config 0).Gateway}}' bridge 2>/dev/null | tr -d '\r ')" || ip=""
    up="${ip:-172.17.0.1}:$GW_PORT"
  fi
  [[ "$up" =~ ^[0-9]{1,3}(\.[0-9]{1,3}){3}:[0-9]{1,5}$ ]] || return 1
  printf '%s' "$up"
}

check_tool_build() {
  [ "${DEV_UP_TOOL_BUILD:-}" = 1 ] || return 0
  [ "$DATA" = demo ] || fail "DEV_UP_TOOL_BUILD needs the demo data. --data prod has no seeded demo org."
}

tool_build_env() {
  [ "${DEV_UP_TOOL_BUILD:-}" = 1 ] || return 0
  [ "$DATA" = demo ] || fail "DEV_UP_TOOL_BUILD needs the demo data. --data prod has no seeded demo org."
  local org up
  org="$(demo_org_id)" || fail "DEV_UP_TOOL_BUILD found no seeded demo org. Start the stack once, then start it again."
  up="$(door_upstream)" || fail "DEV_UP_DOOR_UPSTREAM must be <ip>:<port>."
  printf '%s\n' \
    "MAF_CODING_SCOPE=tools:$org" \
    "SANDBOX_DOOR_ORGS=$org" \
    "SANDBOX_EGRESS_ENABLED=true" \
    "SANDBOX_EGRESS_DOOR_UPSTREAM=$up" \
    "USER_TOOL_FIND_ENABLED=true" \
    "TOOL_SEARCH_ORGS=$org" \
    "SEAMLESS_TOOLS_ORGS=$org" \
    "USER_TOOL_INLINE_ORGS=$org"
  if [ -z "${DEV_UP_TOOL_PACKS:-}" ]; then
    printf '%s\n' "TOOL_PACKS=*" "TOOL_PACKS_ORGS=$org"
  fi
}

# CRM-M10 S5 A (task 4938). The local gateway serves the public forms itself,
# so FORMS_PUBLIC_BASE_URL is its own loopback origin. GATEWAY_SESSION_SECRET
# comes from the random TOKEN of this stack (new_state), and the repo holds no
# value. Without it, the gateway reads the public default secret, the fill
# token of a form has no key, and every local form post answers too_fast.
# Fence: tests/unit/test_forms_host.py.
gateway_env() {
  base_env
  flag_env root
  orgs_on
  printf '%s\n' \
    "ACB_ENV=dev" \
    "DATABASE_URL=postgresql+psycopg://acb_app:acb_app@$DB_HOST:$DB_PORT/acb_dev" \
    "REDIS_URL=redis://$DB_HOST:$REDIS_PORT/0" \
    "GATEWAY_INTERNAL_TOKEN=$TOKEN" \
    "EXECUTIVE_EMAILS=$ME" \
    "STUDIO_ORGS=*" \
    "APP_REQUESTS_ORGS=*" \
    "CALENDAR_EVENTS=true" \
    "GATEWAY_URL=http://127.0.0.1:$GW_PORT" \
    "FORMS_PUBLIC_BASE_URL=http://localhost:$GW_PORT" \
    "GATEWAY_SESSION_SECRET=dev-session-$TOKEN"
  tool_packs_env
  my_day_env
  studio_key_env
  tool_build_env
  profile_env root
  model_url_env
  maps_env
  files_env
}

# files_password: the password of the object store of THIS stack. It comes from the
# random TOKEN of the stack, as model_master_key does, so another user or lane on a
# shared box cannot read the files of this stack through its port.
files_password() { printf 'files-%s' "${TOKEN#dev-}"; }

# files_env: with --files, the gateway reaches the MinIO of this stack with a key
# pair (the local mode of acb_common/object_store.py), and the Studio file upload is
# on for every org of the stack. It sets no Supabase name, so the seam never takes
# the Supabase sign-in. The stack holds two made-up orgs, so the line flips no box.
# It comes last, so a switch of the flags file or a profile cannot turn the store
# off under it. Fence: tests/unit/test_dev_up.py (TestFiles).
files_env() {
  [ "$FILES" = 1 ] || return 0
  printf '%s\n' \
    "OBJECT_STORE_ENABLED=true" \
    "OBJECT_STORE_BACKEND=s3" \
    "OBJECT_STORE_ENDPOINT=http://$DB_HOST:$FILES_PORT" \
    "OBJECT_STORE_REGION=us-east-1" \
    "OBJECT_STORE_BUCKET=$FILES_BUCKET" \
    "OBJECT_STORE_ACCESS_KEY_ID=$FILES_USER" \
    "OBJECT_STORE_SECRET_ACCESS_KEY=$(files_password)" \
    "STUDIO_FILE_UPLOAD_ORGS=*"
}

# maps_env: the street map file of the stack (STU-MAPS MAPS-1a D6, task 6249).
# The default is the fixture of 11c (8 tiles), so a map draws with no build.
# DEV_UP_MAPS_PMTILES names another file, such as the 22 MB `local` build:
#   bash scripts/maps/build_street_map.sh local C:/maps-data/street_map_local.pmtiles
#   DEV_UP_MAPS_PMTILES=C:/maps-data/street_map_local.pmtiles bash scripts/dev_up.sh --restart gateway
# The map routes stay dark until MAPS_ORGS or CRM_MAP_ORGS holds the org
# (DEV_UP_ORGS_ON="MAPS_ORGS").
maps_env() {
  local f="${DEV_UP_MAPS_PMTILES:-$REPO/tests/fixtures/maps/street_map_fixture.pmtiles}"
  [ "$WIN" = 1 ] && f="$(cygpath -m "$f" 2>/dev/null || printf '%s' "$f")"
  printf 'MAPS_PMTILES_PATH=%s\n' "$f"
}

# DEV_SIGNED_IN_EMAIL: the member that src/lib/gateway.ts signs in as when the
# web app has no sign-in provider. A production build ignores it.
web_env() {
  base_env
  flag_env workbench
  printf '%s\n' \
    "GATEWAY_BASE_URL=http://127.0.0.1:$GW_PORT" \
    "GATEWAY_INTERNAL_TOKEN=$TOKEN" \
    "EXECUTIVE_EMAILS=$ME" \
    "DEV_SIGNED_IN_EMAIL=$ME" \
    "NEXT_PUBLIC_CALENDAR_EVENTS=1" \
    "NEXT_TELEMETRY_DISABLED=1"
  studio_key_env
  profile_env workbench
  web_model_env
}

# ── Local first: the profiles and the model router (task 5594) ─────────────
# Fence: tests/unit/test_dev_model.py.

# check_profiles: each name of PROFILES has a file in scripts/dev_up/profiles.
check_profiles() {
  local p
  for p in ${PROFILES//,/ }; do
    [[ "$p" =~ ^[a-z0-9_-]+$ ]] || fail "--profile takes a name such as studio, not '$p'"
    [ -f "$PROFILE_DIR/$p.env" ] || fail "no profile '$p'. The profiles: $(cd "$PROFILE_DIR" && ls ./*.env 2>/dev/null | sed 's|^\./||; s|\.env$||' | tr '\n' ' ')"
  done
}

# profile_env <root|workbench>: the switches of the profiles in PROFILES for
# one scope. Only three shapes pass: a *_ORGS name set to *, TOOL_PACKS (and
# then TOOL_PACKS_ORGS=*), and a NEXT_PUBLIC_ name set to 1. A held name, or a
# name with KEY, SECRET, TOKEN or PASSWORD, is refused, so a profile can never
# turn on an outbound path or carry a secret.
profile_env() {
  local scope="$1" p line name value
  for p in ${PROFILES//,/ }; do
    [ -f "$PROFILE_DIR/$p.env" ] || continue
    while IFS= read -r line || [ -n "$line" ]; do
      line="${line%$'\r'}"
      case "$line" in "$scope":*) ;; *) continue ;; esac
      line="${line#"$scope":}"
      name="${line%%=*}"; value="${line#*=}"
      if [[ "$name" =~ $HELD ]] || [[ "$name" =~ $PROFILE_DENY ]] \
         || [[ "$name" =~ (KEY|SECRET|TOKEN|PASSWORD|PASSWD|DSN|URL) ]]; then
        printf 'dev_up: profile %s skips %s (a held or secret name)\n' "$p" "$name" >&2
        continue
      fi
      if [ "$scope" = root ] && [[ "$name" =~ ^[A-Z0-9_]+_ORGS$ ]] && [ "$value" = "*" ]; then
        printf '%s=*\n' "$name"
      elif [ "$scope" = root ] && [ "$name" = TOOL_PACKS ] && [[ "$value" =~ ^[a-z0-9_-]+(,[a-z0-9_-]+)*$ ]]; then
        printf '%s\n' "TOOL_PACKS=$value" "TOOL_PACKS_ORGS=*"
      elif [ "$scope" = workbench ] && [[ "$name" =~ ^NEXT_PUBLIC_[A-Z0-9_]+$ ]] && [ "$value" = 1 ]; then
        printf '%s=1\n' "$name"
      else
        printf 'dev_up: profile %s skips %s (not a shape that a profile may set)\n' "$p" "$line" >&2
      fi
    done < "$PROFILE_DIR/$p.env"
  done
}

# The key file of the developer. Only its PATH reaches the router. The router
# reads the key itself, so the key is never on argv and never in this script.
key_file() { printf '%s' "${DEV_MODEL_KEY_FILE:-${HOME:-}/.metorite/secrets/llm.env}"; }

check_model_key() {
  local f
  f="$(key_file)"
  [ -f "$f" ] || fail "--model needs your key file $f. Copy the example there, with: cp $SCRIPT_DIR/dev_up/llm.env.example $f
         Then put your own key in the file with an editor, and run: chmod 600 $f. Never paste the key on a command line."
  grep -qE "^[[:space:]]*(export[[:space:]]+)?(GEMINI|ANTHROPIC)_API_KEY=[\"']?[^[:space:]\"']" "$f" \
    || fail "$f holds no GEMINI_API_KEY= line and no ANTHROPIC_API_KEY= line"
}

# model_master_key: the key that the router of THIS stack asks for. It comes
# from the random TOKEN of the stack, so no other user or lane on a shared box
# can spend the developer's model key through the port. It is not the model key.
model_master_key() { printf 'sk-dev-%s' "${TOKEN#dev-}"; }

# model_url_env: the gateway and its agents reach the router of THIS stack,
# with its master key (LITELLM_MASTER_KEY is the name that they send).
model_url_env() {
  [ "$MODEL" = 1 ] || return 0
  printf '%s\n' "LITELLM_BASE_URL=http://127.0.0.1:$MODEL_PORT" "LITELLM_MASTER_KEY=$(model_master_key)"
}

# web_model_env: the model routes of the web app (chat suggestions, compact,
# the litellm mode of /api/agent/chat) call the router direct, at a base that
# ends in /v1. Without it they fall back to :8080 and fail with no message.
web_model_env() {
  [ "$MODEL" = 1 ] || return 0
  printf '%s\n' "LITELLM_BASE_URL=http://127.0.0.1:$MODEL_PORT/v1" "LITELLM_MASTER_KEY=$(model_master_key)"
}

model_env() {
  local f spend="$STATE_DIR/model-spend.jsonl"
  f="$(key_file)"
  [ "$WIN" = 1 ] && f="$(cygpath -w "$f" 2>/dev/null || printf '%s' "$f")"
  [ "$WIN" = 1 ] && spend="$(cygpath -w "$spend" 2>/dev/null || printf '%s' "$spend")"
  base_env
  printf '%s\n' \
    "DEV_MODEL_KEY_FILE=$f" \
    "DEV_MODEL_SPEND_LOG=$spend" \
    "DEV_MODEL_MAX_BUDGET_USD=${DEV_MODEL_MAX_BUDGET_USD:-}" \
    "DEV_MODEL_PORT=$MODEL_PORT" \
    "LITELLM_MASTER_KEY=$(model_master_key)" \
    "LITELLM_LOCAL_MODEL_COST_MAP=True" \
    "LITELLM_TELEMETRY=False"
}

start_model() {
  if wait_http "http://127.0.0.1:$MODEL_PORT/health/liveliness" 0 2>/dev/null; then
    say "  model router already running"
    return 0
  fi
  port_busy "$MODEL_PORT" && fail "port $MODEL_PORT (the model router) is in use by another process"
  check_model_key
  say "  starting the model router on :$MODEL_PORT (the first start installs LiteLLM, about 60 s)"
  launch model "$REPO" model_env uv run --no-project --python "$MODEL_PYTHON" \
    --with "litellm[proxy]==$LITELLM_VERSION" python scripts/dev_up/run_model_router.py
  # The first start downloads Python 3.12 and LiteLLM, so the limit is 600 s.
  # A router that exits early (a bad key file, no download) fails at once.
  local pid waited=0
  read -r pid _ < "$STATE_DIR/model.pid" || true
  until wait_http "http://127.0.0.1:$MODEL_PORT/health/liveliness" 0; do
    if [ -n "$pid" ] && ! kill -0 "$pid" 2>/dev/null; then
      tail -30 "$STATE_DIR/model.log" >&2
      rm -f "$STATE_DIR/model.pid"
      fail "the model router stopped. Log: $STATE_DIR/model.log"
    fi
    [ "$waited" -ge 600 ] && { tail -30 "$STATE_DIR/model.log" >&2; fail "the model router did not answer. Log: $STATE_DIR/model.log"; }
    sleep 2
    waited=$((waited + 2))
  done
}

# files_run: a new MinIO container for --files. The password reaches docker by
# NAME only (-e MINIO_ROOT_PASSWORD), so it is never on the argv of a process.
files_run() {
  local owner; owner="$(id -un 2>/dev/null)" || owner="$(id -u)"
  port_busy "$FILES_PORT" && fail "port $FILES_PORT (the object store) is in use by another process"
  say "  starting the object store (MinIO) on :$FILES_PORT"
  MINIO_ROOT_USER="$FILES_USER" MINIO_ROOT_PASSWORD="$(files_password)" \
    dk run -d --name "$NAME-files" --label "metorite.dev_up=$REPO" --label "metorite.user=$owner" \
    -e MINIO_ROOT_USER -e MINIO_ROOT_PASSWORD \
    -p "$DB_BIND:$FILES_PORT:9000" "$FILES_IMAGE" server /data >/dev/null
}

# files_ready: 0 when the server in the container answers, within 30 s.
files_ready() {
  local i
  for i in $(seq 1 30); do
    dk exec "$NAME-files" curl -fsS -o /dev/null http://127.0.0.1:9000/minio/health/live >/dev/null 2>&1 && return 0
    sleep 1
  done
  return 1
}

# files_bucket: make the bucket with the password of THIS stack, so a container
# that holds another password fails here (task 6463). mc reads the address and
# the password from MC_HOST_local, which reaches docker by NAME only: no argv of
# the host or of the container holds the password.
files_bucket() {
  local i
  for i in 1 2 3; do
    MC_HOST_local="http://$FILES_USER:$(files_password)@127.0.0.1:9000" \
      dk exec -e MC_HOST_local "$NAME-files" mc mb --ignore-existing "local/$FILES_BUCKET" >/dev/null 2>&1 && return 0
    sleep 1
  done
  return 1
}

# start_files: the MinIO of --files, and its bucket. The data stays in the
# container until --down. A container of an older stack with the same name (a
# worktree made again, so a new TOKEN) answers, but its password is not this
# stack's: the gateway would get SignatureDoesNotMatch on each put. Its files
# belong to no stack here, so it is made again, empty (task 6463, review P2 of
# PR 4754). Fence: tests/unit/test_dev_up.py (TestFiles).
start_files() {
  if [ "$(dk inspect -f '{{.State.Running}}' "$NAME-files" 2>/dev/null || true)" != true ]; then
    if dk inspect "$NAME-files" >/dev/null 2>&1; then
      dk start "$NAME-files" >/dev/null
    else
      files_run
    fi
  fi
  files_ready || fail "the object store in $NAME-files did not become ready. Its log: docker logs $NAME-files"
  files_bucket && return 0
  say "  the object store of an older stack holds another password, so it starts again, empty"
  dk rm -f -v "$NAME-files" >/dev/null 2>&1 || true
  files_run
  files_ready && files_bucket && return 0
  fail "the object store in $NAME-files does not take the password of this stack. Its log: docker logs $NAME-files"
}

# sync_files: the object store runs when FILES is 1. With --no-files it stops,
# and its data stays until --down.
sync_files() {
  if [ "$FILES" = 1 ]; then
    start_files
  elif [ "$(dk inspect -f '{{.State.Running}}' "$NAME-files" 2>/dev/null || true)" = true ]; then
    dk stop "$NAME-files" >/dev/null 2>&1 || true
  fi
}

# sync_model: the router runs when MODEL is 1, and stops when it is not. A
# router of this stack (its pid file) stops even when the state says no model,
# so a start that failed after the router came up leaves no orphan.
sync_model() {
  if [ "$MODEL" = 1 ]; then
    start_model
  elif [ -f "$STATE_DIR/model.pid" ]; then
    stop_one model "$MODEL_PORT"
  fi
}

# resolve_opts: --model, --profile and --files stay with the stack (the state
# file) until --no-model, --profile none or --no-files.
resolve_opts() {
  if [ -n "$MODEL_ARG" ]; then MODEL="$MODEL_ARG"; else MODEL="$(val MODEL)"; MODEL="${MODEL:-0}"; fi
  if [ -n "$PROFILE_ARG" ]; then PROFILES="$PROFILE_ARG"; else PROFILES="$(val PROFILE)"; fi
  if [ -n "$FILES_ARG" ]; then FILES="$FILES_ARG"; else FILES="$(val FILES)"; FILES="${FILES:-0}"; fi
  [ "$PROFILES" = none ] && PROFILES=""
  check_profiles
}

save_opts() { set_state MODEL "$MODEL"; set_state PROFILE "${PROFILES:-none}"; set_state FILES "$FILES"; }

# The settings that a running process took when it started. A change of
# --model, --profile or --files restarts the process that it touches. Only the
# gateway reads the store, so the web app keeps its signature. The files part
# shows only when it is on, so a stack from before --files does not restart.
gw_sig() {
  printf 'model=%s profile=%s' "$MODEL" "$PROFILES"
  if [ "$FILES" = 1 ]; then printf ' files=1'; fi
}
web_sig() { printf 'model=%s profile=%s' "$MODEL" "$PROFILES"; }

# The gateway. On Windows, uvicorn's reload sends CTRL_C_EVENT to the worker
# and then waits on it with no time limit. A worker that Git Bash started in
# the background has no console, so the event never comes and the reload
# hangs ("Reloading..." and no new worker). So Windows starts with no reload,
# and --restart gateway is the fast path. Elsewhere the reload stays, and
# --timeout-graceful-shutdown ends a worker that an open stream holds.
gateway_reload_args() {
  if [ "$WIN" = 1 ] && [ "${DEV_UP_RELOAD:-0}" != 1 ]; then return 0; fi
  printf '%s\n' --reload --reload-dir apps/services --reload-dir packages --timeout-graceful-shutdown 5
}

start_gateway() {
  port_busy "$GW_PORT" && fail "port $GW_PORT is in use by another process"
  local -a reload
  mapfile -t reload < <(gateway_reload_args)
  say "  starting the gateway"
  launch gateway "$REPO" gateway_env uv run uvicorn gateway.main:app \
    --host 127.0.0.1 --port "$GW_PORT" "${reload[@]}"
  # The first start in the dev container builds the Python environment, so it waits longer (task 5638).
  local gw_wait=240
  [ "$IN_CONTAINER" = 1 ] && gw_wait=600
  wait_http "http://127.0.0.1:$GW_PORT/health" "$gw_wait" \
    || { tail -30 "$STATE_DIR/gateway.log" >&2; fail "the gateway did not answer /health. Log: $STATE_DIR/gateway.log"; }
  set_state GW_SIG "$(gw_sig)"
}

start_web() {
  local web_dir="$REPO/workbench/control_plane"
  port_busy "$WEB_PORT" && fail "port $WEB_PORT is in use by another process"
  if [ ! -f "$web_dir/node_modules/next/dist/bin/next" ]; then
    # npm ci, not npm install: it never rewrites package-lock.json.
    say "  installing the web app's packages (npm ci, about 90 s)"
    ( cd "$web_dir" && npm ci --no-audit --no-fund --loglevel=error ) > "$STATE_DIR/npm.log" 2>&1 \
      || { tail -20 "$STATE_DIR/npm.log" >&2; fail "npm ci failed. Log: $STATE_DIR/npm.log"; }
  fi
  build_screen_runtime "$web_dir"
  say "  starting the web app"
  launch web "$web_dir" web_env node node_modules/next/dist/bin/next dev -H 127.0.0.1 -p "$WEB_PORT"
  wait_http "http://127.0.0.1:$WEB_PORT/api/health" 240 \
    || { tail -30 "$STATE_DIR/web.log" >&2; fail "the web app did not answer. Log: $STATE_DIR/web.log"; }
  set_state WEB_SIG "$(web_sig)"
}

# ── The operator console (--operator, OPC-PK-2b, task 7081) ─────────────────
# Its own three processes and its own database, with none of the customer app. It
# is opt-in: a plain start never starts it, and a plain start holds MAIL and
# CUSTOMER_CONSOLE off. It reads no flags file, so no switch of production comes.
# Fence: tests/unit/test_dev_operator_stack.py.

# A passkey belongs to a host NAME, and a browser takes no IP address for it.
operator_origin() { printf 'http://localhost:%s' "$OPERATOR_PORT"; }
operator_mail_file() { printf '%s/mail.jsonl' "$STATE_DIR"; }

console_env() {
  base_env
  printf '%s\n' \
    "CUSTOMER_CONSOLE_DATABASE_URL=postgresql+psycopg://acb:acb@$DB_HOST:$DB_PORT/console_dev" \
    "CUSTOMER_CONSOLE_OPERATOR_TOKEN=$TOKEN" \
    "OPERATOR_ADMISSION_MODE=registry" \
    "OPERATOR_BOOTSTRAP_EMAIL=admin@example.com" \
    "OPERATOR_PASSKEY_SIGNIN=on" \
    "OPERATOR_CONSOLE_ORIGIN=$(operator_origin)" \
    "OPERATOR_SIGNIN_BRAND_NAME=Local console" \
    "OPERATOR_CODE_SECRET=local-stack-only-code-secret-$TOKEN" \
    "OPERATOR_MAIL_TRANSPORT=smtp" \
    "OPERATOR_MAIL_FROM=signin@example.com" \
    "OPERATOR_MAIL_SMTP_HOST=127.0.0.1" \
    "OPERATOR_MAIL_SMTP_PORT=$MAIL_PORT"
}

operator_env() {
  base_env
  printf '%s\n' \
    "CUSTOMER_CONSOLE_URL=http://127.0.0.1:$CONSOLE_PORT" \
    "CUSTOMER_CONSOLE_OPERATOR_TOKEN=$TOKEN" \
    "OPERATOR_IDENTITY_ENABLED=1" \
    "OPERATOR_PASSKEY_SIGNIN=on" \
    "OPERATOR_CONSOLE_ORIGIN=$(operator_origin)" \
    "OPERATOR_CONSOLE_STAFF_SECRET=$TOKEN" \
    "OPERATOR_PASSPHRASE_FALLBACK=${DEV_UP_PASSPHRASE:-0}" \
    "NEXT_PUBLIC_BRAND=${DEV_UP_BRAND:-metorite}" \
    "NEXT_TELEMETRY_DISABLED=1"
}

build_console_database() {
  local have
  have="$(dk exec "$NAME-pg" psql -X -U acb -d acb_dev -tAc "SELECT 1 FROM pg_database WHERE datname = 'console_dev'" | tr -d '[:space:]')"
  [ "$have" = 1 ] || pg_sql -c "CREATE DATABASE console_dev" >/dev/null
  # The ladder script of the deploy. Each of its files is safe to run again.
  dk exec -e CUSTOMER_CONSOLE_DATABASE_URL=postgresql://acb:acb@127.0.0.1:5432/console_dev "$NAME-pg" \
    bash /app/scripts/apply_customer_console_migrations.sh > "$STATE_DIR/console-migrate.log" 2>&1 \
    || { tail -20 "$STATE_DIR/console-migrate.log" >&2; fail "the Console ladder failed. Log: $STATE_DIR/console-migrate.log"; }
}

# Only what --operator started. On Windows, stop_one cannot tell whose process
# listens on a port, so with no pid file it must not look there.
stop_operator() {
  if [ -f "$STATE_DIR/operator.pid" ]; then stop_one operator "$OPERATOR_PORT"; fi
  if [ -f "$STATE_DIR/console.pid" ]; then stop_one console "$CONSOLE_PORT"; fi
  if [ -f "$STATE_DIR/mail.pid" ]; then stop_one mail "$MAIL_PORT"; fi
}

cmd_operator() {
  local app="$REPO/workbench/operator_console" p i
  [ "$DATA_ARG" != prod ] || fail "--operator has its own empty database. It takes no --data prod."
  # A stack that runs can hold the copy of production already.
  [ ! -f "$STATE" ] || [ "$(val DATA)" != prod ] || fail "this stack holds the prod data. Use --operator in another worktree."
  refuse_dotenv
  for p in .env .env.local .env.development .env.development.local; do
    [ ! -f "$app/$p" ] || fail "$app/$p exists, and Next.js reads it. Move it away first."
  done
  case "${DEV_UP_BRAND:-metorite}" in metorite|aroh) ;; *) fail "DEV_UP_BRAND takes metorite or aroh" ;; esac
  load_state && set_mode
  need_tools
  [ -f "$STATE" ] || { DATA="${DATA_ARG:-demo}"; new_state; }
  start_containers
  build_console_database
  stop_operator
  for p in "$OPERATOR_PORT" "$CONSOLE_PORT" "$MAIL_PORT"; do
    port_busy "$p" && fail "port $p is in use by another process"
  done
  if [ ! -f "$app/node_modules/next/dist/bin/next" ]; then
    say "  installing the operator app's packages (npm ci)"
    ( cd "$app" && npm ci --no-audit --no-fund --loglevel=error ) > "$STATE_DIR/npm.log" 2>&1 \
      || { tail -20 "$STATE_DIR/npm.log" >&2; fail "npm ci failed. Log: $STATE_DIR/npm.log"; }
  fi
  : > "$(operator_mail_file)"; chmod 600 "$(operator_mail_file)"
  launch mail "$REPO" base_env uv run --no-sync python scripts/dev_mail_sink.py "$MAIL_PORT" "$(operator_mail_file)"
  launch console "$REPO" console_env uv run uvicorn customer_console.main:app --host 127.0.0.1 --port "$CONSOLE_PORT"
  launch operator "$app" operator_env node node_modules/next/dist/bin/next dev -H 127.0.0.1 -p "$OPERATOR_PORT"
  wait_http "http://127.0.0.1:$CONSOLE_PORT/health" 120 \
    || { tail -30 "$STATE_DIR/console.log" >&2; fail "the Console did not answer. Log: $STATE_DIR/console.log"; }
  wait_http "http://localhost:$OPERATOR_PORT/login" 120 \
    || { tail -30 "$STATE_DIR/operator.log" >&2; fail "the operator app did not answer. Log: $STATE_DIR/operator.log"; }
  for i in 1 2 3 4 5; do port_busy "$MAIL_PORT" && break; sleep 1; done
  port_busy "$MAIL_PORT" || fail "the mail file did not start. Log: $STATE_DIR/mail.log"
  say "Ready. The operator console, with a local database. No mail leaves this machine."
  say "  App       $(operator_origin)   (use this name. A passkey does not work on 127.0.0.1)"
  say "  First in  admin@example.com, while the staff list is empty"
  say "  Mail      $(operator_mail_file)"
  say "  Logs      bash scripts/dev_up.sh --logs console|operator"
  say "  Stop      bash scripts/dev_up.sh --stop    (--down also removes the data)"
}

# cmd_restart <gateway|web|model>: one process down and up again, with the
# settings of the stack. A Python edit on Windows needs --restart gateway.
cmd_restart() {
  load_state || fail "no dev stack in this worktree. Start one: bash scripts/dev_up.sh"
  # The settings of the stack, as cmd_up and cmd_print_env read them: the data
  # mode, and on --data prod the member and the switches of the copy.
  set_mode
  check_tool_build
  resolve_opts
  if [ "$DATA" = prod ]; then
    AS="$(val AS)"
    [ -n "$AS" ] || fail "this --data prod stack names no member. Start it again: bash scripts/dev_up.sh --data prod --as <email>"
    ME="$AS"
    pick_copy
  fi
  local which="$1" t0=$SECONDS
  case "$which" in
    gateway) sync_model; sync_files; stop_one gateway "$GW_PORT"; start_gateway ;;
    web)     stop_one web "$WEB_PORT"; start_web ;;
    model)   [ "$MODEL" = 1 ] || fail "this stack runs no model router. Start one: bash scripts/dev_up.sh --model"
             stop_one model "$MODEL_PORT"; start_model ;;
    *) fail "--restart takes gateway, web or model, not '$which'" ;;
  esac
  save_opts
  say "restarted the $which in $((SECONDS - t0)) s"
}

# The demo seed only. --data prod never calls it, because the seed does not run.
seed_env() {
  base_env
  printf '%s\n' \
    "DEMO_DATABASE_URL=postgresql://acb:acb@$DB_HOST:$DB_PORT/acb_dev" \
    "DEMO_APP_DATABASE_URL=postgresql://acb_app:acb_app@$DB_HOST:$DB_PORT/acb_dev" \
    "DEMO_GATEWAY_URL=http://127.0.0.1:$GW_PORT" \
    "DEMO_GATEWAY_TOKEN=$TOKEN" \
    "DEMO_SIGNED_IN_EMAIL=$ME"
}

# ── Ports and state ─────────────────────────────────────────────────────────
# A slot from 0 to 49 comes from the worktree path. Each slot owns four ports,
# clear of the ones this repo already uses (5432-5436, 3001-3002, 3101, 8000,
# 8010-8011, 8080). The model router of --model takes 8450 + slot, and the object
# store of --files takes 6500 + slot.

ports_for() { DB_PORT=$((6400 + $1)); REDIS_PORT=$((6450 + $1)); GW_PORT=$((8400 + $1)); WEB_PORT=$((3400 + $1)); MODEL_PORT=$((8450 + $1)); FILES_PORT=$((6500 + $1)); CONSOLE_PORT=$((8500 + $1)); OPERATOR_PORT=$((3450 + $1)); MAIL_PORT=$((8550 + $1)); }

# listener_pid <port>: the PID that listens on it, or nothing. awk reads ALL
# its input: an early `exit` breaks the pipe, and under pipefail the broken
# pipe ends the whole script.
listener_pid() {
  if [ "$WIN" = 1 ]; then
    { netstat -ano 2>/dev/null || true; } | tr -d '\r' \
      | awk -v p=":$1" '$4 == "LISTENING" && !hit && substr($2, length($2) - length(p) + 1) == p { hit = $5 } END { if (hit) print hit }'
  else
    { ss -ltnpH "sport = :$1" 2>/dev/null || true; } \
      | awk 'match($0, /pid=[0-9]+/) && !hit { hit = substr($0, RSTART + 4, RLENGTH - 4) } END { if (hit) print hit }'
  fi
}
port_busy() {
  if [ "$WIN" = 1 ]; then [ -n "$(listener_pid "$1")" ]
  else { ss -ltnH "sport = :$1" 2>/dev/null || true; } | grep -q .
  fi
}

load_state() {
  if [ -f "$STATE" ]; then
    SLOT="$(val SLOT)"; TOKEN="$(val TOKEN)"; NAME="$(val NAME)"
    ports_for "$SLOT"
    return 0
  fi
  return 1
}

new_state() {
  local slot tries=0
  slot=$(( $(printf '%s' "$REPO" | cksum | cut -d' ' -f1) % 50 ))
  # The dev container pins the first slot, so its forwarded ports are known.
  case "${DEV_UP_SLOT:-}" in ""|*[!0-9]*) ;; *) slot=$(( DEV_UP_SLOT % 50 )) ;; esac
  while :; do
    ports_for "$slot"
    if ! port_busy "$DB_PORT" && ! port_busy "$REDIS_PORT" \
       && ! port_busy "$GW_PORT" && ! port_busy "$WEB_PORT" \
       && { [ "$FILES" != 1 ] || ! port_busy "$FILES_PORT"; }; then break; fi
    tries=$((tries + 1)); [ "$tries" -lt 50 ] || fail "no free port slot (6400-6499, 8400-8449, 3400-3449)"
    slot=$(( (slot + 1) % 50 ))
  done
  SLOT="$slot"
  NAME="metorite-dev-$(basename "$REPO" | tr 'A-Z' 'a-z' | tr -c 'a-z0-9-\n' '-' | cut -c1-40)"
  TOKEN="dev-$(head -c 16 /dev/urandom | od -An -tx1 | tr -d ' \n')"
  mkdir -p "$STATE_DIR"
  printf 'SLOT=%s\nNAME=%s\nTOKEN=%s\nDATA=%s\n' "$SLOT" "$NAME" "$TOKEN" "$DATA" > "$STATE"
}

# ── The data mode ───────────────────────────────────────────────────────────
# A stack keeps the data it was built with. A state file from before LD-8b has
# no DATA line, and it holds the demo seed.

set_mode() {
  local have=""
  if [ -f "$STATE" ]; then have="$(val DATA)"; have="${have:-demo}"; fi
  DATA="${DATA_ARG:-${have:-demo}}"
  if [ -n "$have" ] && [ "$DATA" != "$have" ]; then
    local as_hint=""
    [ "$DATA" = prod ] && as_hint=" --as <email>"
    fail "this stack holds the $have data, not $DATA. A switch needs a fresh database:
         bash scripts/dev_up.sh --reset --data $DATA$as_hint"
  fi
  if [ "$DATA" = prod ]; then PG_IMAGE="$PG_IMAGE_PROD"; else PG_IMAGE="$PG_IMAGE_DEMO"; fi
}

# check_as_format: --as must look like an email before anything starts. The
# membership check comes after the restore, in check_as.
check_as_format() {
  [ -z "$AS" ] && return 0
  [[ "$AS" =~ ^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+$ ]] || fail "--as '$AS' is not an email address"
  AS="$(printf '%s' "$AS" | tr 'A-Z' 'a-z')"
}

# ── The production copy (--data prod) ───────────────────────────────────────

# newest_copy: the name of the newest copy folder. A name that starts with "."
# is a pull that did not finish, and the glob never matches it.
newest_copy() {
  [ -d "$PROD_COPY_BASE" ] || return 0
  ( cd "$PROD_COPY_BASE" && for d in *; do [ -d "$d" ] && printf '%s\n' "$d"; done; true ) \
    | LC_ALL=C sort | tail -1
}

# check_copy: all five files are there, SHA256SUMS names the four data files,
# and each checksum matches. It runs before each restore.
check_copy() {
  local f
  for f in "${COPY_FILES[@]}"; do
    [ -f "$COPY/$f" ] || fail "$COPY has no $f. Pull the copy again: bash scripts/prod_copy.sh"
  done
  for f in staging.dump roles.txt extensions.txt flags.env; do
    tr -d '\r' < "$COPY/SHA256SUMS" | grep -qE "^[0-9a-f]{64} [ *]$f\$" \
      || fail "$COPY/SHA256SUMS has no line for $f. Pull the copy again: bash scripts/prod_copy.sh"
  done
  ( cd "$COPY" && sha256sum --quiet -c SHA256SUMS ) >&2 \
    || fail "the checksums of $COPY do not match. Pull the copy again: bash scripts/prod_copy.sh"
  COPY_CHECKED=1
}

# pick_copy: the copy of this run. --copy wins, then the copy that this stack
# restored, then the newest copy. The switches come from the same copy.
pick_copy() {
  local restored name
  restored="$(val COPY)"
  if [ -n "$COPY_ARG" ]; then
    [ -d "$COPY_ARG" ] || fail "--copy $COPY_ARG is not a folder"
    COPY="$(cd "$COPY_ARG" && pwd)"
  elif [ -n "$restored" ]; then
    COPY="$restored"
  else
    name="$(newest_copy)"
    [ -n "$name" ] || fail "no production copy in $PROD_COPY_BASE. Run \`bash scripts/prod_copy.sh\` first."
    COPY="$(cd "$PROD_COPY_BASE/$name" && pwd)"
  fi
  [[ "$(basename "$COPY")" =~ ^[A-Za-z0-9_-][A-Za-z0-9._-]*$ ]] \
    || fail "the copy folder name '$(basename "$COPY")' must be letters, digits, '.', '_' or '-'"
  if [ -n "$restored" ] && [ "$COPY" != "$restored" ]; then
    fail "this stack holds the copy $restored. Another copy needs a fresh database:
         bash scripts/dev_up.sh --reset --data prod --copy <DIR> --as <email>"
  fi
  if [ -n "$restored" ]; then
    [ -f "$COPY/flags.env" ] || fail "the copy that this stack restored is gone ($COPY).
         Restore the newest copy: bash scripts/dev_up.sh --reset --data prod --as <email>"
  else
    check_copy
  fi
  FLAGS_FILE="$COPY/flags.env"
}

# The restore of scripts/staging_refresh.sh steps 4 to 6, as ONE run inside
# the container: the roles from roles.txt, the schemas and extensions from
# extensions.txt, then pg_restore with the `SCHEMA - public` entry left out.
# The container's superuser is acb and its database is acb_dev, not postgres.
# Each name is checked by the same pattern as there, so no line of a copy
# becomes SQL.
IFS= read -r -d '' RESTORE_SH <<'SH' || true
set -euo pipefail
d=/tmp/prod-copy
trap 'rm -rf "$d"' EXIT
q() { psql -X -q -v ON_ERROR_STOP=1 -U acb -d acb_dev "$@"; }
while IFS= read -r role; do
  role="${role%$'\r'}"
  [[ "$role" =~ ^[A-Za-z0-9_]+$ ]] || continue
  q -c "DO \$\$ BEGIN IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = '$role') THEN CREATE ROLE \"$role\" NOLOGIN; END IF; END \$\$" < /dev/null
done < "$d/roles.txt"
available="$(q -tA -c "select name from pg_available_extensions" < /dev/null)"
while IFS='|' read -r ext nsp; do
  nsp="${nsp%$'\r'}"
  # A name may hold a hyphen: uuid-ossp. The SQL below quotes the name.
  [[ "$ext" =~ ^[a-z0-9_-]+$ && "$nsp" =~ ^[a-z0-9_]+$ ]] || continue
  # No pipe here (task 6088). grep -q stops at the first match, printf can then
  # die of SIGPIPE, and pipefail reads that as "not in the image".
  if grep -qxF "$ext" <<<"$available"; then
    q -c "CREATE SCHEMA IF NOT EXISTS \"$nsp\"; CREATE EXTENSION IF NOT EXISTS \"$ext\" WITH SCHEMA \"$nsp\" CASCADE" < /dev/null
  else
    echo "extension $ext is not in the image, so it is skipped"
  fi
done < "$d/extensions.txt"
# A dump of --schema=public creates the schema public, and the database has it
# already. Restore from a list without that one entry, so the restore has no error.
pg_restore -l "$d/staging.dump" | grep -vE "^[0-9]+; [0-9]+ [0-9]+ SCHEMA - public " > "$d/staging.list"
rc=0
# The server runs with maintenance_work_mem=256MB (start_containers), for the
# IVFFlat indexes that this restore builds.
pg_restore -U acb -d acb_dev --no-owner --no-acl -L "$d/staging.list" "$d/staging.dump" > "$d/restore.log" 2>&1 || rc=$?
cat "$d/restore.log"
if [ "$rc" != "0" ] || grep -qE '^pg_restore: error' "$d/restore.log"; then
  grep -E '^pg_restore: error' "$d/restore.log" | head -20 >&2 || true
  echo "pg_restore failed (exit $rc)" >&2
  exit 1
fi
SH

restore_copy() {
  local host_copy="$COPY" f
  [ "$WIN" = 1 ] && host_copy="$(cd "$COPY" && pwd -W)"
  dk exec "$NAME-pg" rm -rf /tmp/prod-copy
  dk exec "$NAME-pg" mkdir -p /tmp/prod-copy
  for f in staging.dump roles.txt extensions.txt; do
    # docker cp, not a pipe: pg_restore -L needs a file it can seek in.
    dk cp "$host_copy/$f" "$NAME-pg:/tmp/prod-copy/$f" >/dev/null \
      || fail "docker cp of $f into $NAME-pg failed"
  done
  dk exec "$NAME-pg" bash -c "$RESTORE_SH" > "$STATE_DIR/restore.log" 2>&1 \
    || { tail -20 "$STATE_DIR/restore.log" >&2; fail "the restore failed. Run --reset for a clean start. Log: $STATE_DIR/restore.log"; }
}

# The member to sign in as is live in the copy: an app_user with an active
# org_membership, the two rows that the gateway reads (acb_auth.access). Read
# as the superuser acb, before the gateway starts. The email never goes into
# the SQL: the list comes back, and the match happens here.
MEMBERS_SQL="SELECT DISTINCT lower(u.email) || '  ' || o.slug
  FROM app_user u
  JOIN user_identity ui ON lower(ui.email) = lower(u.email)
  JOIN org_membership m ON m.user_id = ui.id AND m.organization_id = u.organization_id
  JOIN organization o ON o.id = m.organization_id
 WHERE u.status = 'active' AND m.status = 'active'
 ORDER BY 1"

check_as() {
  local members
  members="$(dk exec -i "$NAME-pg" psql -X -q -v ON_ERROR_STOP=1 -U acb -d acb_dev -tA -c "$MEMBERS_SQL" < /dev/null | tr -d '\r')" \
    || fail "the member list of the copy could not be read"
  if [ -n "$AS" ] && printf '%s\n' "$members" | cut -d' ' -f1 | grep -qxF -- "$AS"; then
    ME="$AS"
    return 0
  fi
  {
    if [ -z "$AS" ]; then
      printf 'dev_up: --data prod needs --as <email>, the member to sign in as.\n'
    else
      printf 'dev_up: %s is not an active member in this copy.\n' "$AS"
    fi
    if [ -n "$members" ]; then
      printf 'The active members (email, then organization):\n'
      printf '%s\n' "$members" | sed 's/^/  /'
    else
      printf 'The copy has no active member.\n'
    fi
  } >&2
  exit 1
}

# ── Guards ──────────────────────────────────────────────────────────────────

refuse_dotenv() {
  local f
  for f in "$REPO/.env" "$REPO/workbench/control_plane/.env" \
           "$REPO/workbench/control_plane/.env.local" \
           "$REPO/workbench/control_plane/.env.development" \
           "$REPO/workbench/control_plane/.env.development.local"; do
    if [ -f "$f" ]; then
      fail "$f exists. The gateway and Next.js read it themselves, so its keys
         would reach this stack. Run dev_up in a worktree instead:
           bash scripts/worktree.sh new <slug>"
    fi
  done
}

need_tools() {
  local t
  for t in docker uv node curl; do command -v "$t" >/dev/null || fail "$t is not on PATH"; done
  docker info >/dev/null 2>&1 || fail "the Docker daemon is not running. Start Docker Desktop, then run this again."
}

# ── Processes ───────────────────────────────────────────────────────────────

# launch <name> <dir> <env-lines-fn> <cmd...>: start a process in the
# background with ONLY the environment that <env-lines-fn> prints.
launch() {
  local name="$1" dir="$2" envfn="$3"; shift 3
  local -a envs
  local out
  # A fail inside the env function (DEV_UP_TOOL_BUILD with no demo org) ends
  # its subshell only. The status stops the start here, so no process starts
  # without the settings that the operator asked for.
  out="$("$envfn")" || fail "the environment of $name did not build, so $name did not start."
  mapfile -t envs <<< "$out"
  if [ "$WIN" = 1 ]; then
    ( cd "$dir" && exec env -i "${envs[@]}" "$@" ) > "$STATE_DIR/$name.log" 2>&1 &
  else
    ( cd "$dir" && exec setsid env -i "${envs[@]}" "$@" ) > "$STATE_DIR/$name.log" 2>&1 &
  fi
  local pid=$! winpid=""
  [ "$WIN" = 1 ] && winpid="$(cat "/proc/$pid/winpid" 2>/dev/null || true)"
  printf '%s %s\n' "$pid" "$winpid" > "$STATE_DIR/$name.pid"
}

# build_screen_runtime <web dir>: STU-L1a (task 4785). The stack starts
# `next dev` direct, so the `predev` step of package.json never runs. When the
# web app gets NEXT_PUBLIC_STUDIO_CODE_SCREENS=1, this builds the custom screen
# runtime once first, in about 30 s. A failure only warns: the preview page then
# says that the runtime is missing. Fence: tests/unit/test_dev_up.py.
build_screen_runtime() {
  local dir="$1" out
  local -a envs
  out="$(web_env)" || return 0
  grep -qx 'NEXT_PUBLIC_STUDIO_CODE_SCREENS=1' <<< "$out" || return 0
  mapfile -t envs <<< "$out"
  say "  building the custom screen runtime (NEXT_PUBLIC_STUDIO_CODE_SCREENS is on, about 30 s)"
  ( cd "$dir" && env -i "${envs[@]}" npm run build:screen ) > "$STATE_DIR/screen.log" 2>&1 \
    || { tail -20 "$STATE_DIR/screen.log" >&2; say "  ! the screen runtime did not build. Log: $STATE_DIR/screen.log"; }
}

# ours_pid <pid>: true when the cwd of <pid> is inside this worktree ($REPO).
# LANE-LIFE-2 (task 4630): a pid file can be stale, and the pid can now name a
# process of another worktree. A port can have a listener of another tree too.
# lane_release.sh runs --down with no person watching, so a pid or a listener
# whose cwd is elsewhere, or cannot be read, is "not ours" and stays. Windows
# has no /proc cwd, so the check passes there, as before.
ours_pid() {
  local cwd
  [ "$WIN" = 1 ] && return 0
  cwd="$(readlink "${DEV_UP_PROC:-/proc}/$1/cwd" 2>/dev/null)" || return 1
  local root
  for root in "$REPO" "$(cd "$REPO" 2>/dev/null && pwd -P)"; do
    [ -n "$root" ] || continue
    if [ "$cwd" = "$root" ] || [ "${cwd#"$root"/}" != "$cwd" ]; then return 0; fi
  done
  return 1
}

# pid_cwd <pid>: the cwd of <pid> for a log line ("unreadable" when it cannot
# be read). A deleted worktree reads as "<path> (deleted)", and that is not ours.
pid_cwd() { readlink "${DEV_UP_PROC:-/proc}/$1/cwd" 2>/dev/null || echo unreadable; }

# stop_one <name> <port>: end the process tree, then whatever still listens on
# the port. uvicorn --reload runs a parent and a worker, and a kill of the
# wrapper does not always reach both, so the port is the final test. Each
# signal goes only to a process of this worktree (ours_pid).
stop_one() {
  local name="$1" port="$2" pid="" winpid="" lp i
  if [ -f "$STATE_DIR/$name.pid" ]; then
    read -r pid winpid < "$STATE_DIR/$name.pid" || true
    if [ "$WIN" = 1 ]; then
      [ -n "$winpid" ] && taskkill //F //T //PID "$winpid" >/dev/null 2>&1 || true
    elif [ -n "$pid" ] && ours_pid "$pid"; then
      kill -TERM -- "-$pid" 2>/dev/null || kill -TERM "$pid" 2>/dev/null || true
    elif [ -n "$pid" ] && kill -0 "$pid" 2>/dev/null; then
      say "  $name: pid $pid is not ours, left (cwd $(pid_cwd "$pid"))"
    fi
  fi
  for i in 1 2 3 4 5 6 7 8 9 10; do
    lp="$(listener_pid "$port")"
    [ -z "$lp" ] && break
    if ! ours_pid "$lp"; then
      say "  $name: the listener $lp on port $port is not ours, left (cwd $(pid_cwd "$lp"))"
      rm -f "$STATE_DIR/$name.pid"
      return 0
    fi
    if [ "$WIN" = 1 ]; then taskkill //F //T //PID "$lp" >/dev/null 2>&1 || true
    else kill -TERM "$lp" 2>/dev/null || true
    fi
    sleep 1
  done
  rm -f "$STATE_DIR/$name.pid"
  [ -z "$(listener_pid "$port")" ] || fail "port $port still has a listener after the $name stop"
}

# wait_http <url> <seconds>: one try at once, then every 2 s until <seconds>.
wait_http() {
  local url="$1" secs="$2" waited=0
  while :; do
    [ "$(curl -s -o /dev/null -w '%{http_code}' "$url" 2>/dev/null || true)" = 200 ] && return 0
    [ "$waited" -ge "$secs" ] && return 1
    sleep 2
    waited=$((waited + 2))
  done
}

# ── The database ────────────────────────────────────────────────────────────

pg_sql() { dk exec -i "$NAME-pg" psql -X -q -v ON_ERROR_STOP=1 -U acb -d acb_dev "$@"; }

# BOX-RES (task 4235): the limits of the home box. METORITE_BOX_LIMITS=1 turns
# them on anywhere, 0 turns them off, and auto (the default) means the box.
box_limits() {
  case "${METORITE_BOX_LIMITS:-auto}" in
    1) return 0 ;;
    0) return 1 ;;
    *) [ "$(hostname 2>/dev/null)" = metorite-home ] ;;
  esac
}

# At most DEV_UP_MAX_STACKS (2) dev stacks run on the box at once. A stack
# that exists already starts again. Only a NEW stack waits for a free place.
box_stack_cap() {
  box_limits || return 0
  local max="${DEV_UP_MAX_STACKS:-2}" others
  others="$(dk ps --filter label=metorite.dev_up --format '{{.Names}}' 2>/dev/null \
    | grep -- '-pg$' | grep -vx -- "$NAME-pg" || true)"
  if [ -n "$others" ] && [ "$(printf '%s\n' "$others" | wc -l)" -ge "$max" ]; then
    fail "$max dev stacks run on this box already, and the box keeps RAM for tests (BOX-RES):
$(printf '%s\n' "$others" | sed 's/^/           /')
         Wait for one to stop (bash scripts/dev_up.sh --down in its worktree), or set DEV_UP_MAX_STACKS."
  fi
}

# copy_into_pg: the dev container has no host path to mount, so the schema files
# and the migration scripts go into the database container with docker cp.
copy_into_pg() {
  [ "$IN_CONTAINER" = 1 ] || return 0
  dk exec "$NAME-pg" mkdir -p /app >/dev/null
  dk cp "$REPO/infra" "$NAME-pg:/app/" >/dev/null
  dk cp "$REPO/scripts" "$NAME-pg:/app/" >/dev/null
}

start_containers() {
  local mount_root="$REPO" image
  local -a pg_args=() mounts=()
  # In the dev container the host path of the repo is not a path here, so the
  # files go in with docker cp (copy_into_pg) and not with a bind mount.
  [ "$IN_CONTAINER" = 1 ] || mounts=(-v "$mount_root/infra:/app/infra:ro" -v "$mount_root/scripts:/app/scripts:ro")
  [ "$WIN" = 1 ] && mount_root="$(cd "$REPO" && pwd -W)"
  # --data prod: an IVFFlat index (lists = 100) on about 9,500 vector(1536)
  # rows needs 65 MB, and the default is 64 MB. Production's nightly verify
  # failed that way on 2026-10-31, and the copy keeps the largest mailboxes.
  # The flag goes AFTER the image: before it, -c is docker's --cpu-shares.
  if [ "$DATA" = prod ]; then pg_args=(-c maintenance_work_mem=256MB); fi
  # BOX-RES (task 4235): on the home box the data lives in RAM and no commit
  # waits on the disk, which is a VHDX on a hard drive. These are test data,
  # so a container restart lays them down again (build_database starts from
  # an empty database). It applies to a NEW container. Move an old one with
  # --down, then start again. DEV_UP_PG_TMPFS=0 keeps the data on disk.
  # On disk, the volume carries the name of the user (task 7145): two users
  # share one Docker daemon, and a volume does not show its owner.
  local owner; owner="$(id -un 2>/dev/null)" || owner="$(id -u)"
  local -a data=(--mount "type=volume,dst=/var/lib/postgresql/data,volume-label=metorite.user=$owner")
  if box_limits && [ "${DEV_UP_PG_TMPFS:-1}" != 0 ]; then
    local size="${DEV_UP_PG_TMPFS_SIZE:-2g}"
    [ "$DATA" = prod ] && size="${DEV_UP_PG_TMPFS_SIZE:-6g}"
    data=(--tmpfs "/var/lib/postgresql/data:size=$size")
    pg_args+=(-c fsync=off -c synchronous_commit=off -c full_page_writes=off)
  fi
  # A container of the other mode holds the other data. Never build on it.
  image="$(dk inspect -f '{{.Config.Image}}' "$NAME-pg" 2>/dev/null || true)"
  if [ -n "$image" ] && [ "$image" != "$PG_IMAGE" ]; then
    fail "$NAME-pg runs $image, and the $DATA data needs $PG_IMAGE. Start again with a fresh database:
         bash scripts/dev_up.sh --reset --data $DATA"
  fi
  if [ "$(dk inspect -f '{{.State.Running}}' "$NAME-pg" 2>/dev/null || true)" != true ]; then
    if dk inspect "$NAME-pg" >/dev/null 2>&1; then
      dk start "$NAME-pg" >/dev/null
    else
      box_stack_cap
      dk run -d --name "$NAME-pg" --label "metorite.dev_up=$REPO" --label "metorite.user=$owner" "${data[@]}" \
        -e POSTGRES_USER=acb -e POSTGRES_PASSWORD=acb -e POSTGRES_DB=acb_dev \
        "${mounts[@]}" \
        -p "$DB_BIND:$DB_PORT:5432" "$PG_IMAGE" "${pg_args[@]}" >/dev/null
    fi
  fi
  if [ "$(dk inspect -f '{{.State.Running}}' "$NAME-redis" 2>/dev/null || true)" != true ]; then
    if dk inspect "$NAME-redis" >/dev/null 2>&1; then
      dk start "$NAME-redis" >/dev/null
    else
      dk run -d --name "$NAME-redis" --label "metorite.dev_up=$REPO" --label "metorite.user=$owner" \
        --mount "type=volume,dst=/data,volume-label=metorite.user=$owner" \
        -p "$DB_BIND:$REDIS_PORT:6379" "$REDIS_IMAGE" >/dev/null
    fi
  fi
  local i
  # Over TCP: the image's first-start server listens on the socket only, and
  # it stops again before the real server starts.
  for i in $(seq 1 60); do
    if dk exec "$NAME-pg" pg_isready -h 127.0.0.1 -U acb -d acb_dev >/dev/null 2>&1; then
      copy_into_pg
      return 0
    fi
    sleep 1
  done
  fail "Postgres in $NAME-pg did not become ready"
}

# The app role comes FIRST, before any migration. Some migrations grant to
# acb_app only when the role exists (222, 230), as on staging and production.
ensure_app_role() {
  pg_sql >/dev/null <<'SQL'
DO $$ BEGIN
  IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'acb_app') THEN CREATE ROLE acb_app; END IF;
END $$;
ALTER ROLE acb_app WITH LOGIN PASSWORD 'acb_app' NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS INHERIT;
GRANT CONNECT ON DATABASE acb_dev TO acb_app;
GRANT USAGE ON SCHEMA public TO acb_app;
SQL
}

# The same grants staging gives the app role (scripts/staging_refresh.sh step 5).
grant_app_role() {
  pg_sql >/dev/null <<'SQL'
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO acb_app;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO acb_app;
ALTER DEFAULT PRIVILEGES FOR ROLE acb IN SCHEMA public GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO acb_app;
ALTER DEFAULT PRIVILEGES FOR ROLE acb IN SCHEMA public GRANT USAGE, SELECT ON SEQUENCES TO acb_app;
SQL
}

build_database() {
  local tables marker started
  started=$(date +%s)
  ensure_app_role
  tables="$(dk exec "$NAME-pg" psql -X -U acb -d acb_dev -tAc \
    "SELECT count(*) FROM information_schema.tables WHERE table_schema = 'public'" | tr -d '[:space:]')"
  if [ "${tables:-0}" = 0 ]; then
    say "  empty database: base schema, then the whole ladder (about 40 s)"
    dk exec "$NAME-pg" bash -c 'set -e
      psql -X -q -U acb -d acb_dev -c "CREATE EXTENSION IF NOT EXISTS \"uuid-ossp\"; CREATE EXTENSION IF NOT EXISTS pgcrypto;" >/dev/null
      psql -X -q -v ON_ERROR_STOP=1 -U acb -d acb_dev -f /app/infra/postgres/01_schema.sql >/dev/null' \
      > "$STATE_DIR/migrate.log" 2>&1 || { tail -20 "$STATE_DIR/migrate.log" >&2; fail "01_schema.sql failed"; }
  fi
  run_migrations

  # The RLS promotion, once. The ladder does not carry it, and production
  # applied it once (tests/unit/test_h3_rls_promotion_rehearsal.py does the same).
  marker="$(dk exec "$NAME-pg" psql -X -U acb -d acb_dev -tAc \
    "SELECT shobj_description(oid, 'pg_database') FROM pg_database WHERE datname = 'acb_dev'" | tr -d '\r')"
  if [ "$marker" != "dev_up: rls promoted" ]; then
    dk exec "$NAME-pg" bash -c 'set -e
      for p in 01_add_columns 02_backfill 03_constraints 04_policies; do
        psql -X -q -v ON_ERROR_STOP=1 -U acb -d acb_dev -f /app/infra/postgres/generated/$p.sql
      done' >> "$STATE_DIR/migrate.log" 2>&1 || { tail -20 "$STATE_DIR/migrate.log" >&2; fail "the RLS promotion failed"; }
    pg_sql -c "COMMENT ON DATABASE acb_dev IS 'dev_up: rls promoted'" >/dev/null
    say "  RLS promoted: $(dk exec "$NAME-pg" psql -X -U acb -d acb_dev -tAc \
      "SELECT count(*) FILTER (WHERE relforcerowsecurity) || ' of ' || count(*) || ' tables force RLS' FROM pg_class WHERE relkind = 'r' AND relnamespace = 'public'::regnamespace" | tr -d '\r')"
  fi
  grant_app_role
  say "  database ready in $(( $(date +%s) - started )) s"
}

# The deploy's own replayer, never a second loop (see scripts/dev_db.sh).
run_migrations() {
  if ! dk exec "$NAME-pg" bash -c 'APP_DIR=/app PG_MODE=local PG_USER=acb PG_DB=acb_dev SKIP_PRE_MIGRATION_BACKUP=1 bash /app/scripts/apply_migrations.sh' \
       >> "$STATE_DIR/migrate.log" 2>&1; then
    tail -20 "$STATE_DIR/migrate.log" >&2
    fail "a migration failed. The whole log: $STATE_DIR/migrate.log"
  fi
  say "  migrations: $(grep -oE '\([0-9]+ applied, [0-9]+ already recorded\)' "$STATE_DIR/migrate.log" | tail -1)"
}

# --data prod: the copy, restored once. It holds the ladder AND the RLS
# promotion of production, so neither the demo seed nor the promotion runs.
build_prod_database() {
  local tables marker started
  started=$(date +%s)
  tables="$(dk exec "$NAME-pg" psql -X -U acb -d acb_dev -tAc \
    "SELECT count(*) FROM information_schema.tables WHERE table_schema = 'public'" | tr -d '[:space:]')"
  marker="$(dk exec "$NAME-pg" psql -X -U acb -d acb_dev -tAc \
    "SELECT shobj_description(oid, 'pg_database') FROM pg_database WHERE datname = 'acb_dev'" | tr -d '\r')"
  if [ "${tables:-0}" = 0 ]; then
    [ "${COPY_CHECKED:-0}" = 1 ] || check_copy
    say "  empty database: restoring the copy $(basename "$COPY") (about a minute)"
    restore_copy
    set_state COPY "$COPY"
    pg_sql -c "COMMENT ON DATABASE acb_dev IS 'dev_up: prod copy $(basename "$COPY")'" >/dev/null
    say "  restored: $(dk exec "$NAME-pg" psql -X -U acb -d acb_dev -tAc \
      "SELECT count(*) FILTER (WHERE relforcerowsecurity) || ' of ' || count(*) || ' tables force RLS' FROM pg_class WHERE relkind = 'r' AND relnamespace = 'public'::regnamespace" | tr -d '\r')"
  elif [ "${marker#dev_up: prod copy }" = "$marker" ]; then
    fail "this database has tables, but no restore of a copy finished. Start again with a fresh one:
         bash scripts/dev_up.sh --reset --data prod --as <email>"
  fi
  # A second defence after LD-8c: the live push keys of real devices never
  # reach a running stack. On each start, before the gateway starts.
  pg_sql -c "DELETE FROM push_subscriptions" >/dev/null
  # The same grants as the demo stack (NOSUPERUSER NOBYPASSRLS), then the
  # branch's pending migrations, then the grants again for their new tables.
  ensure_app_role
  grant_app_role
  run_migrations
  grant_app_role
  say "  database ready in $(( $(date +%s) - started )) s"
}

# The LAST thing the seed writes, so a seed that failed half-way reads as not seeded.
seeded() {
  [ "$(dk exec "$NAME-pg" psql -X -U acb -d acb_dev -tAc \
    "SELECT count(*) FROM pm_projects WHERE name = 'Northwind Warehouse Move'" 2>/dev/null | tr -d '[:space:]')" != 0 ]
}

# ── Commands ────────────────────────────────────────────────────────────────

cmd_up() {
  refuse_dotenv
  local had_state=0
  load_state && had_state=1
  set_mode
  check_tool_build
  resolve_opts
  [ "$MODEL" = 1 ] && check_model_key
  if [ "$DATA" = prod ]; then
    check_as_format
    pick_copy
  fi
  need_tools
  [ "$had_state" = 1 ] || new_state
  say "Metorite dev stack, slot $SLOT ($NAME), $DATA data"
  start_containers
  sync_files
  if [ "$DATA" = prod ]; then
    build_prod_database
    check_as
  else
    build_database
  fi

  if [ "$DB_ONLY" = 1 ]; then
    say ""
    say "Database only. No gateway and no web app started."
    say "  Database  postgresql://acb:acb@$DB_HOST:$DB_PORT/acb_dev   (owner. The app role is acb_app.)"
    return 0
  fi

  if [ "$DATA" = prod ]; then
    # The gateway and the web app take the member when they start. Another
    # member needs a restart of both.
    local running_as
    running_as="$(val AS)"
    if [ -n "$running_as" ] && [ "$running_as" != "$ME" ] \
       && { wait_http "http://127.0.0.1:$GW_PORT/health" 0 || wait_http "http://127.0.0.1:$WEB_PORT/api/health" 0; }; then
      fail "the stack runs as $running_as. Run --stop, then start again with --as $ME."
    fi
    set_state AS "$ME"
  fi

  sync_model

  if wait_http "http://127.0.0.1:$GW_PORT/health" 0 2>/dev/null; then
    if [ "$(val GW_SIG)" != "$(gw_sig)" ]; then
      say "  the gateway runs with other settings ($(val GW_SIG)), so it starts again"
      stop_one gateway "$GW_PORT"
      start_gateway
    else
      say "  gateway already running"
    fi
  else
    start_gateway
  fi

  # The demo seed only: a copy holds real organizations.
  if [ "$DATA" = demo ] && ! seeded; then
    say "  seeding Kite & Co. and Northwind (about 30 s)"
    local -a envs
    mapfile -t envs < <(seed_env)
    ( cd "$REPO" && env -i "${envs[@]}" uv run python scripts/demo_seed/seed_demo.py ) \
      > "$STATE_DIR/seed.log" 2>&1 \
      || { tail -20 "$STATE_DIR/seed.log" >&2; fail "the seed failed. Run --reset for a clean start. Log: $STATE_DIR/seed.log"; }
    { grep -E "isolation" "$STATE_DIR/seed.log" || true; } | sed 's/^ */  /'
  fi

  if wait_http "http://127.0.0.1:$WEB_PORT/api/health" 0 2>/dev/null; then
    if [ "$(val WEB_SIG)" != "$(web_sig)" ]; then
      say "  the web app runs with another profile ($(val WEB_SIG)), so it starts again"
      stop_one web "$WEB_PORT"
      start_web
    else
      say "  web app already running"
    fi
  else
    start_web
  fi
  save_opts

  say ""
  say "Ready."
  if [ "$DATA" = prod ]; then
    say "  App       http://127.0.0.1:$WEB_PORT   signed in as $ME (the production copy $(basename "$COPY"))"
  else
    say "  App       http://127.0.0.1:$WEB_PORT   signed in as $ME (Kite & Co. Interiors)"
  fi
  if [ "$WIN" = 1 ] && [ "${DEV_UP_RELOAD:-0}" != 1 ]; then
    say "  Gateway   http://127.0.0.1:$GW_PORT    after a Python edit: bash scripts/dev_up.sh --restart gateway"
  else
    say "  Gateway   http://127.0.0.1:$GW_PORT    Python edits reload by themselves"
  fi
  if [ "$MODEL" = 1 ]; then
    say "  Model     http://127.0.0.1:$MODEL_PORT    your key, from $(key_file)"
  fi
  [ -n "$PROFILES" ] && say "  Profile   $PROFILES"
  if [ "$FILES" = 1 ]; then
    # The upload also needs code first, which the studio profile turns on (task 6463).
    local upload="The Studio file upload needs --profile studio too."
    case ",$PROFILES," in *,studio,*) upload="Studio file upload is on." ;; esac
    say "  Files     http://$DB_HOST:$FILES_PORT   a local MinIO, bucket $FILES_BUCKET. $upload"
  fi
  say "  Database  postgresql://acb:acb@$DB_HOST:$DB_PORT/acb_dev   (owner. The gateway connects as acb_app.)"
  say "  Logs      bash scripts/dev_up.sh --logs gateway|web"
  say "  Stop      bash scripts/dev_up.sh --stop    (--down also removes the data)"
  say ""
  if [ "$MODEL" = 1 ]; then
    say "Mira answers with your own key. Mail sync, sending, WhatsApp and CRM sync do not work here."
  else
    say "This stack has no keys. Mail sync, sending, WhatsApp, CRM sync and model calls do not"
    say "work here. For a real model: bash scripts/dev_up.sh --model (docs/local_first.md)."
  fi
  say "A change to uv.lock or package.json needs --stop, then start."
  if [ "$DATA" = prod ]; then
    local newest
    newest="$(newest_copy)"
    say ""
    say "This is a copy of production with real people's data. It stays on this PC: never put"
    say "it in git, a log, a PR or a chat message."
    if [ -n "$newest" ] && [ "$newest" != "$(basename "$COPY")" ]; then
      say "A newer copy exists ($newest). To use it: bash scripts/dev_up.sh --reset --data prod --as $ME"
    fi
  fi
}

cmd_stop() {
  load_state || { say "no dev stack in this worktree"; return 0; }
  stop_one web "$WEB_PORT"
  stop_one gateway "$GW_PORT"
  stop_one model "$MODEL_PORT"
  stop_operator
  say "stopped the gateway, the web app and the model router (slot $SLOT). The database and Redis keep running."
}

cmd_down() {
  load_state || { say "no dev stack in this worktree"; return 0; }
  stop_one web "$WEB_PORT"
  stop_one gateway "$GW_PORT"
  stop_one model "$MODEL_PORT"
  stop_operator
  # -v: the volumes hold the database, the Redis data and the stored files, and
  # --down removes the data. Without -v each volume stays on the disk (task 7145).
  dk rm -f -v "$NAME-pg" "$NAME-redis" >/dev/null 2>&1 || true
  dk rm -f -v "$NAME-files" >/dev/null 2>&1 || true
  rm -rf "$STATE_DIR"
  say "removed the dev stack of this worktree (slot $SLOT), data included"
}

cmd_status() {
  load_state || { say "no dev stack in this worktree. Start one: bash scripts/dev_up.sh"; return 0; }
  local s data
  data="$(val DATA)"
  say "slot $SLOT ($NAME), ${data:-demo} data"
  for s in pg redis; do
    say "  $s: $(dk inspect -f '{{.State.Status}}' "$NAME-$s" 2>/dev/null || echo absent)"
  done
  if [ "$(val FILES)" = 1 ]; then
    say "  files: $(dk inspect -f '{{.State.Status}}' "$NAME-files" 2>/dev/null || echo absent)   http://127.0.0.1:$FILES_PORT"
  fi
  wait_http "http://127.0.0.1:$GW_PORT/health" 0 && s=up || s=down
  say "  gateway: $s   http://127.0.0.1:$GW_PORT"
  wait_http "http://127.0.0.1:$WEB_PORT/api/health" 0 && s=up || s=down
  say "  web:     $s   http://127.0.0.1:$WEB_PORT"
  if [ "$(val MODEL)" = 1 ]; then
    wait_http "http://127.0.0.1:$MODEL_PORT/health/liveliness" 0 && s=up || s=down
    say "  model:   $s   http://127.0.0.1:$MODEL_PORT"
  fi
  if [ -f "$STATE_DIR/operator.pid" ]; then
    wait_http "http://localhost:$OPERATOR_PORT/login" 0 && s=up || s=down
    say "  operator: $s   $(operator_origin)"
  fi
  local prof
  prof="$(val PROFILE)"
  [ -n "$prof" ] && [ "$prof" != none ] && say "  profile: $prof"
  return 0
}

cmd_check() {
  load_state || fail "no dev stack in this worktree"
  wait_http "http://127.0.0.1:$GW_PORT/health" 0 || fail "the gateway is down"
  wait_http "http://127.0.0.1:$WEB_PORT/api/health" 0 || fail "the web app is down"
  local code
  code="$(curl -s -o /dev/null -w '%{http_code}' "http://127.0.0.1:$WEB_PORT/api/projects/nodes")"
  [ "$code" = 200 ] || fail "GET /api/projects/nodes through the web app answered $code"
  say "  gateway, web app and the projects API answer"
  if [ "$(val DATA)" = prod ]; then
    say "  the tenant-isolation check reads the demo seed, so a stack with --data prod skips it"
    return 0
  fi
  local -a envs
  mapfile -t envs < <(seed_env)
  ( cd "$REPO" && env -i "${envs[@]}" uv run python scripts/demo_seed/seed_demo.py --check )
}

# cmd_psql: open psql on the local database, as the owner (acb). Extra words
# after --psql go to psql, for example -c "select 1". It reads the local seeded
# database only. No production data and no production credential is here.
cmd_psql() {
  load_state || fail "no stack yet. Start one: bash scripts/dev_up.sh"
  need_tools
  [ "$(dk inspect -f '{{.State.Running}}' "$NAME-pg" 2>/dev/null || true)" = true ]     || fail "the database container $NAME-pg is not running. Start it: bash scripts/dev_up.sh"
  if [ -t 0 ] && [ -t 1 ]; then
    dk exec -it "$NAME-pg" psql -U acb -d acb_dev "$@"
  else
    dk exec -i "$NAME-pg" psql -U acb -d acb_dev "$@"
  fi
}

cmd_env() {
  load_state || fail "no dev stack in this worktree"
  # Not DATABASE_URL: tests/conftest.py reads that name, and a suite that
  # resets its database must never reach this one (see engineering_practice.md §1.1).
  printf 'export DEV_UP_APP_URL=http://127.0.0.1:%s\n' "$WEB_PORT"
  printf 'export DEV_UP_GATEWAY_URL=http://127.0.0.1:%s\n' "$GW_PORT"
  printf 'export DEV_UP_GATEWAY_TOKEN=%s\n' "$TOKEN"
  printf 'export DEV_UP_DB_URL=postgresql://acb:acb@%s:%s/acb_dev\n' "$DB_HOST" "$DB_PORT"
  printf 'export DEV_UP_APP_DB_URL=postgresql://acb_app:acb_app@%s:%s/acb_dev\n' "$DB_HOST" "$DB_PORT"
  printf 'export DEV_UP_MODEL_URL=http://127.0.0.1:%s\n' "$MODEL_PORT"
}

cmd_logs() {
  load_state || fail "no dev stack in this worktree"
  local which="${1:-gateway}"
  [ -f "$STATE_DIR/$which.log" ] || fail "no $which log in $STATE_DIR"
  tail -n 50 -f "$STATE_DIR/$which.log"
}

# For tests and for a look before a start: what each process would get.
cmd_print_env() {
  load_state 2>/dev/null || { SLOT=0; ports_for 0; TOKEN=dev-preview; NAME=metorite-dev-preview; }
  set_mode
  check_tool_build
  resolve_opts
  if [ "$DATA" = prod ]; then
    [ -n "$AS" ] || AS="$(val AS)"
    [ -n "$AS" ] || fail "--data prod needs --as <email>, the member to sign in as"
    check_as_format
    ME="$AS"
    pick_copy
  fi
  say "[gateway]"; gateway_env | grep -vE '^(PATH|SYSTEMROOT|WINDIR|COMSPEC|PATHEXT|TEMP|TMP|USERPROFILE|HOME|APPDATA|LOCALAPPDATA|PROGRAMDATA|USERNAME|NUMBER_OF_PROCESSORS|PROCESSOR_ARCHITECTURE|USER|LANG|TMPDIR)='
  say "[console]";  console_env | grep -E '^(CUSTOMER_CONSOLE_|OPERATOR_)'
  say "[operator]"; operator_env | grep -E '^(CUSTOMER_CONSOLE_|OPERATOR_|NEXT_)'
  say "[model]";   [ "$MODEL" = 1 ] && model_env | grep -E '^(DEV_MODEL_|LITELLM_)'
  say "[web]";     web_env | grep -vE '^(PATH|SYSTEMROOT|WINDIR|COMSPEC|PATHEXT|TEMP|TMP|USERPROFILE|HOME|APPDATA|LOCALAPPDATA|PROGRAMDATA|USERNAME|NUMBER_OF_PROCESSORS|PROCESSOR_ARCHITECTURE|USER|LANG|TMPDIR)='
}

flags_header() {
  cat <<EOF
# Production's feature switches, for the local stack (scripts/dev_up.sh).
#
# Source: the flags.env that the nightly staging export carries
# (scripts/staging_export.sh). It holds switch values only, never a key, a
# token or a URL. Read from the staging box on $1.
#
# Refresh it with:  bash scripts/dev_up.sh --refresh-flags
#
# dev_up.sh does NOT apply this file as it is. It applies the same two rules
# that scripts/staging_refresh.sh applies, so a switch that reaches a person or
# a third party (mail, WhatsApp, push, invites, sign-up, sync) is held OFF.
# Format: <scope>:<NAME>=<value>. Scope \`root\` goes to the gateway, scope
# \`workbench\` goes to the web app.
EOF
}

# The staging box is retired (D144), so its default source is gone. The copy
# of --data prod carries production's switches instead.
cmd_refresh_flags() {
  local host="${DEV_UP_FLAGS_HOST:-metorite-dev}" tmp
  if [ "$host" = metorite-dev ]; then
    printf '%s\n' \
      "dev_up: the staging box metorite-dev is retired (D144), so --refresh-flags has no source." \
      "  Use --data prod. It reads production's switches from the copy that scripts/prod_copy.sh pulls." >&2
    exit 2
  fi
  tmp="$(mktemp)"
  ssh -o ConnectTimeout=10 "$host" "sudo cat /var/lib/acb/staging-import/flags.env" \
    | grep -E '^(root|workbench):[A-Z0-9_]+=[A-Za-z0-9_.:-]{0,64}$' > "$tmp" || true
  [ -s "$tmp" ] || { rm -f "$tmp"; fail "no switches came back from $host"; }
  { flags_header "$(date -u +%F)"; cat "$tmp"; } > "$FLAGS_FILE"
  say "wrote $(wc -l < "$tmp" | tr -d ' ') switches to $FLAGS_FILE. Review the diff, then commit it."
  rm -f "$tmp"
}

# ── Arguments ───────────────────────────────────────────────────────────────
# One command, and the options of the data mode in any position.

CMD=""; LOGS_WHICH=""; DATA_ARG=""; COPY_ARG=""; AS=""; DB_ONLY=0; DATA=demo; COPY=""; COPY_CHECKED=0
PSQL_ARGS=(); MODEL_ARG=""; PROFILE_ARG=""; MODEL=0; PROFILES=""; RESTART_WHICH=""; FILES_ARG=""; FILES=0
while [ $# -gt 0 ]; do
  case "$1" in
    --data)    [ $# -ge 2 ] || fail "--data needs demo or prod"; DATA_ARG="$2"; shift 2 ;;
    --copy)    [ $# -ge 2 ] || fail "--copy needs a folder"; COPY_ARG="$2"; shift 2 ;;
    --as)      [ $# -ge 2 ] || fail "--as needs an email address"; AS="$2"; shift 2 ;;
    --db-only) DB_ONLY=1; shift ;;
    --model)   MODEL_ARG=1; shift ;;
    --no-model) MODEL_ARG=0; shift ;;
    --files)   FILES_ARG=1; shift ;;
    --no-files) FILES_ARG=0; shift ;;
    --profile) [ $# -ge 2 ] || fail "--profile needs a name, such as studio, or none"; PROFILE_ARG="$2"; shift 2 ;;
    *)
      [ -z "$CMD" ] || fail "unknown option '$1'. Try --help."
      CMD="$1"; shift
      if { [ "$CMD" = --logs ] || [ "$CMD" = logs ]; } && [ $# -gt 0 ] && [ "${1#--}" = "$1" ]; then
        LOGS_WHICH="$1"; shift
      fi
      if [ "$CMD" = --psql ] || [ "$CMD" = psql ]; then PSQL_ARGS=("$@"); shift $#; fi
      if { [ "$CMD" = --restart ] || [ "$CMD" = restart ]; }; then
        [ $# -gt 0 ] || fail "--restart needs gateway, web or model"
        RESTART_WHICH="$1"; shift
      fi
      ;;
  esac
done
case "$DATA_ARG" in ""|demo|prod) ;; *) fail "--data takes demo or prod, not '$DATA_ARG'" ;; esac

case "${CMD:-up}" in
  up|--up|start)    cmd_up ;;
  --stop|stop)      cmd_stop ;;
  --down|down)      cmd_down ;;
  # A reset keeps the data mode of the stack, unless --data names another.
  # A reset also keeps --model, --profile and --files, unless the command names others.
  --reset|reset)    [ -n "$DATA_ARG" ] || DATA_ARG="$(val DATA)"
                    [ -n "$MODEL_ARG" ] || MODEL_ARG="$(val MODEL)"
                    [ -n "$PROFILE_ARG" ] || PROFILE_ARG="$(val PROFILE)"
                    [ -n "$FILES_ARG" ] || FILES_ARG="$(val FILES)"
                    cmd_down; cmd_up ;;
  --status|status)  cmd_status ;;
  --check|check)    cmd_check ;;
  --env|env)        cmd_env ;;
  --psql|psql)      cmd_psql "${PSQL_ARGS[@]}" ;;
  --logs|logs)      cmd_logs "${LOGS_WHICH:-gateway}" ;;
  --restart|restart) cmd_restart "$RESTART_WHICH" ;;
  --operator|operator) cmd_operator ;;
  --print-env)      cmd_print_env ;;
  --refresh-flags)  cmd_refresh_flags ;;
  -h|--help|help)   sed -n '2,41p' "$0" | sed 's/^# \{0,1\}//' ;;
  *) fail "unknown option '$CMD'. Try --help." ;;
esac
