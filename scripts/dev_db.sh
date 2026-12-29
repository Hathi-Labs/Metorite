#!/usr/bin/env bash
# Bring up the local scratch databases the R8 suites need.
#
# 🔴 **Why this script exists.** `engineering_practice.md` §1 has described the
# "`mt-scratch` pattern (:5433, full ladder applied)" for weeks, and a pattern
# is not a command. Measured 2026-08-30: a local `pytest` over the 26 Console
# suites ran **123 passed, 843 skipped** — every skip reading "R8 requires a
# REAL Postgres". A green run had proven about one test in eight, and nothing
# said so loudly enough to notice.
#
# Usage:
#     bash scripts/dev_db.sh            # start, apply ladders, print the DSNs
#     eval "$(bash scripts/dev_db.sh --export)"   # ...and set them in this shell
#     bash scripts/dev_db.sh --down     # throw both away
#
# Slots (task 4105): several R8 runs at once, each on its own database pair.
#     eval "$(METORITE_SCRATCH_SLOT=2 bash scripts/dev_db.sh --export)"
#     METORITE_SCRATCH_SLOT=2 bash scripts/dev_db.sh --down
# Slot n (1 to 29) names the containers `metorite-scratch-*-s<n>`, and uses the
# ports 5433+10n and 5434+10n. With no slot, nothing changes. One run at a time
# for each slot: the caller holds a lock, this script does not.
#
# ⚠️ **These are THROWAWAY databases and nothing here touches production.** The
# containers are named `metorite-scratch-*`, they bind to loopback only, and
# the credentials are `cc/cc` and `acb/acb` on purpose — a scratch database
# that shares a password with anything real is a scratch database somebody will
# eventually point at the wrong host.
set -euo pipefail

# Where the repo is, resolved from THIS script rather than the caller's cwd:
# `apply_migrations.sh` is reached by path below, and `bash scripts/dev_db.sh`
# from a subdirectory would otherwise not find it.
REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

say() { printf '%s\n' "$*" >&2; }

usage() {
    cat <<'USAGE'
Start the local scratch databases of the R8 tests, or remove them.

  bash scripts/dev_db.sh            start, apply the migrations, print the DSNs
  bash scripts/dev_db.sh --export   the same, as export lines for eval
  bash scripts/dev_db.sh --down     remove both databases
  bash scripts/dev_db.sh --help     this text. It starts nothing.

METORITE_SCRATCH_SLOT=1 to 29 picks a database pair of its own.
USAGE
}

# An unknown word STOPS here, before docker. On 2026-12-25 `--help` started the
# databases, and applied an old schema to the slot of another lane (task 6837).
[ "$#" -le 1 ] || { say "ERROR: dev_db.sh takes one option, not $#: $*"; exit 2; }
# An empty word is unknown too: a caller can pass "$MODE" with no value.
[ "$#" = 0 ] || case "$1" in
    --export|--down) ;;
    -h|--help) usage; exit 0 ;;
    *) say "ERROR: dev_db.sh does not know '$1'. It takes --export, --down or --help. Nothing started."; exit 2 ;;
esac

# A bad slot STOPS here. A silent fall back to the default pair would put two
# runs on one database, which is what a slot exists to prevent.
SLOT="${METORITE_SCRATCH_SLOT:-}"
SUFFIX=""
OFFSET=0
if [ -n "$SLOT" ]; then
    case "$SLOT" in
        [1-9]|[12][0-9]) ;;
        *)
            say "ERROR: METORITE_SCRATCH_SLOT must be a number from 1 to 29, with no leading zero, not '$SLOT'."
            exit 2
            ;;
    esac
    SUFFIX="-s$SLOT"
    OFFSET=$((10 * SLOT))
fi

CC_CONTAINER="metorite-scratch-console$SUFFIX"
TENANT_CONTAINER="metorite-scratch-tenant$SUFFIX"
# An explicit port variable wins over the slot.
CC_PORT="${METORITE_SCRATCH_CONSOLE_PORT:-$((5433 + OFFSET))}"
TENANT_PORT="${METORITE_SCRATCH_TENANT_PORT:-$((5434 + OFFSET))}"

# One pair of log files for each slot, so two runs never read the other's log.
# A slot's log also carries the user id: another user cannot write a file that
# this user left in /tmp (`fs.protected_regular`). No slot keeps the old names.
LOG_SUFFIX="${SLOT:+$SUFFIX-u$(id -u)}"
ERR_LOG="${METORITE_SCRATCH_LOG_DIR:-/tmp}/dev_db_err$LOG_SUFFIX"
TENANT_LOG="${METORITE_SCRATCH_LOG_DIR:-/tmp}/dev_db_tenant$LOG_SUFFIX.log"

CC_DSN="postgresql+psycopg://cc:cc@127.0.0.1:${CC_PORT}/cc_platform"
TENANT_DSN="postgresql+psycopg://acb:acb@127.0.0.1:${TENANT_PORT}/acb_tenant"

# ⚠️ The tenant ladder needs pgvector, and it fails DEEP inside 01_schema.sql
# as a migration error rather than as "the image is wrong". Same trap CI's own
# comment warns about.
CC_IMAGE="postgres:16"
TENANT_IMAGE="pgvector/pgvector:pg16"

if [ "${1:-}" = "--down" ]; then
    # Task 7145: `docker rm -f` alone leaves the anonymous volume of the image
    # behind. -v removes it with the container, and it keeps a named volume.
    docker rm -f -v "$CC_CONTAINER" "$TENANT_CONTAINER" >/dev/null 2>&1 || true
    say "scratch databases removed"
    exit 0
fi

EXPORT_ONLY=""
[ "${1:-}" = "--export" ] && EXPORT_ONLY=1

# LANE-LIFE-2 (task 4630): a slot set has a lease. Each start or --export
# touches it, and lane_release.sh keeps a set whose lease is younger than 60
# minutes. So a set shared between the runs of two lanes does not go between
# them. The default set has no lease, because the release never removes it.
if [ -n "$SLOT" ]; then
    LEASE_DIR="${METORITE_SCRATCH_LEASE_DIR:-$HOME/.cache/metorite}"
    mkdir -p "$LEASE_DIR" 2>/dev/null && touch "$LEASE_DIR/scratch-s$SLOT.lease" 2>/dev/null || true
fi

# The git top level of the CALLER (its cwd), not of this script. Empty
# outside a git tree, and then no label.
STARTER="$(git rev-parse --show-toplevel 2>/dev/null || true)"

if ! docker info >/dev/null 2>&1; then
    say "ERROR: the Docker daemon is not running."
    say "       On Windows, start Docker Desktop and run this again."
    exit 1
fi

# ── Start, or reuse what is already up ──────────────────────────────────────
#
# ⚠️ Reused, never recreated. Re-applying the ladder over an existing database
# is the point: every migration is written to be idempotent, and replaying it
# against a database that already holds rows is a closer rehearsal of the real
# deploy than a fresh one.
start_one() {
    local name="$1" image="$2" port="$3" user="$4" db="$5"
    if [ "$(docker inspect -f '{{.State.Running}}' "$name" 2>/dev/null)" = "true" ]; then
        say "  reusing $name on :$port"
        return
    fi
    docker rm -f -v "$name" >/dev/null 2>&1 || true
    box_set_cap
    # PGDATA on tmpfs: a commit costs ~0.05 ms and not ~2.5 ms on the WSL disk
    # (task 2304). The data is throwaway by design. A container restart loses
    # it, and the next run lays the ladder down again. Set
    # METORITE_SCRATCH_TMPFS=0 to keep the data on disk.
    # On disk, the data volume carries the name of the user (task 7145). Two
    # users share one Docker daemon, and a volume does not show its owner.
    local owner; owner="$(id -un 2>/dev/null)" || owner="$(id -u)"
    local data=(--mount "type=volume,dst=/var/lib/postgresql/data,volume-label=metorite.user=$owner")
    if [ "${METORITE_SCRATCH_TMPFS:-1}" != "0" ]; then
        data=(--tmpfs /var/lib/postgresql/data:size=1g)
    fi
    # LANE-LIFE-2 (task 4630): a HINT of who started the set, never proof of
    # ownership. Another worktree can reuse a running set. lane_release.sh
    # checks the live users of a set before it removes it (home_box.md §3.11.4).
    local label=()
    if [ -n "$STARTER" ]; then
        label=(--label "metorite.scratch_starter=$STARTER")
    fi
    # Git Bash on Windows must not rewrite the path inside the container.
    MSYS_NO_PATHCONV=1 docker run -d --name "$name" --label "metorite.user=$owner" "${data[@]}" "${label[@]}" \
        -e POSTGRES_USER="$user" -e POSTGRES_PASSWORD="$user" -e POSTGRES_DB="$db" \
        -p "127.0.0.1:${port}:5432" "$image" >/dev/null
    say "  started $name on :$port"
}

# BOX-RES (task 4235): at most DEV_DB_MAX_SETS (3) scratch sets run on the
# home box at once. A running set is reused, so only a NEW set counts.
# METORITE_BOX_LIMITS=1 turns the cap on anywhere, 0 turns it off.
box_set_cap() {
    case "${METORITE_BOX_LIMITS:-auto}" in
        0) return 0 ;;
        1) ;;
        *) [ "$(hostname 2>/dev/null)" = metorite-home ] || return 0 ;;
    esac
    local max="${DEV_DB_MAX_SETS:-3}" sets
    sets="$(docker ps --format '{{.Names}}' 2>/dev/null \
        | sed -n 's/^metorite-scratch-\(console\|tenant\)\(-s[1-9]\|-s[12][0-9]\)\{0,1\}$/set\2/p' \
        | sort -u | grep -vx -- "set$SUFFIX" || true)"
    if [ -n "$sets" ] && [ "$(printf '%s\n' "$sets" | wc -l)" -ge "$max" ]; then
        say "ERROR: $max scratch sets run on this box already, and the box keeps RAM for tests (BOX-RES)."
        say "       Running: $(printf '%s ' $sets). Use a running slot, stop one with --down, or set DEV_DB_MAX_SETS."
        exit 1
    fi
}

wait_one() {
    local name="$1" user="$2"
    for _ in $(seq 1 30); do
        if docker exec "$name" pg_isready -U "$user" >/dev/null 2>&1; then return; fi
        sleep 1
    done
    say "ERROR: $name did not become ready"
    exit 1
}

say "Scratch databases:"
start_one "$CC_CONTAINER" "$CC_IMAGE" "$CC_PORT" cc cc_platform
start_one "$TENANT_CONTAINER" "$TENANT_IMAGE" "$TENANT_PORT" acb acb_tenant
wait_one "$CC_CONTAINER" cc
wait_one "$TENANT_CONTAINER" acb

# ── Apply the Console ladder ────────────────────────────────────────────────
#
# ⚠️ **Through the CONTAINER's psql, not the host's.** A Windows dev box has no
# `psql`, which is what `scripts/apply_customer_console_migrations.sh` needs —
# so on the primary development platform that script cannot run at all. Piping
# each file into the container removes the dependency entirely.
#
# ⚠️ **`ON_ERROR_STOP=1`, and the loop breaks.** Without it psql reports success
# after a failed statement, and the ladder "applies" while the schema is half
# built — the same shape as the deploy that reported success while shipping
# nothing.
say "Console ladder:"
applied=0
for f in infra/customer_console/[0-9][0-9][0-9]_*.sql; do
    if ! docker exec -i "$CC_CONTAINER" psql -U cc -d cc_platform \
            -v ON_ERROR_STOP=1 -q < "$f" 2>"$ERR_LOG"; then
        say "  FAILED $(basename "$f")"
        sed 's/^/    /' "$ERR_LOG" >&2
        exit 1
    fi
    applied=$((applied + 1))
done
say "  applied $applied files"

# Every file must have landed, not merely most. The applier keeps no ledger, so
# a file it silently skipped leaves no trace for anyone to find later.
want="$(ls infra/customer_console/[0-9][0-9][0-9]_*.sql | wc -l | tr -d ' ')"
if [ "$applied" != "$want" ]; then
    say "ERROR: applied $applied of $want Console migrations"
    exit 1
fi

# ── Apply the TENANT ladder ─────────────────────────────────────────────────
#
# 🔴 **This script started the tenant database and never built it (H-96).** Its
# own header promised the "mt-scratch pattern (:5433, full ladder applied)",
# and a reader took the printed DSN as proof. Measured 2026-09-02: the Console
# database got every file and the tenant database got ZERO tables. An R8 suite
# needing a tenant table then failed, or skipped, against a database this
# script had just called ready.
#
# ⚠️ **THREE steps, and the ladder alone is only the third.** A replay of
# 02..209 onto a fresh container fails at 03, then again at 95. Both read as a
# broken migration. Neither is one. They are missing prerequisites.
#
# ⚠️ **The ladder goes through scripts/apply_migrations.sh**, the same replayer
# the deploy runs, and never a second loop written here. That script already
# carries the numeric sort, the init-only skips and ON_ERROR_STOP. A plain glob
# puts 100_ before 10_ and the ladder dies at once, so a copy here would be a
# second opinion about the order of 209 files.
#
# ⚠️ **SKIP_PRE_MIGRATION_BACKUP=1 is correct HERE and nowhere else.** A
# scratch container that was empty a minute ago has nothing to restore.
say "Tenant ladder:"

# 1. The extensions. 01_schema.sql creates uuid-ossp and vector itself, but
#    03_pending_commits.sql wants uuid_generate_v4() and this costs nothing
#    when they are already there.
docker exec "$TENANT_CONTAINER" psql -U acb -d acb_tenant -q \
    -c 'CREATE EXTENSION IF NOT EXISTS "uuid-ossp"; CREATE EXTENSION IF NOT EXISTS pgcrypto;' \
    >/dev/null 2>&1 || true

# 2. The base schema — ONLY on an empty database.
#
# ⚠️ 01_schema.sql is what initdb lays down on a fresh volume, and it is NOT
# re-runnable. start_one above REUSES a running container, so replaying it over
# a built database fails on the first CREATE. The table count is the test,
# because it is the one fact that tells the two cases apart.
tenant_tables="$(docker exec "$TENANT_CONTAINER" psql -U acb -d acb_tenant -tAc \
    "SELECT count(*) FROM information_schema.tables WHERE table_schema='public'" \
    2>/dev/null | tr -d '[:space:]')"
if [ "${tenant_tables:-0}" = "0" ]; then
    if ! docker exec -i "$TENANT_CONTAINER" psql -U acb -d acb_tenant \
            -v ON_ERROR_STOP=1 -q < infra/postgres/01_schema.sql 2>"$ERR_LOG"; then
        say "  FAILED 01_schema.sql"
        sed 's/^/    /' "$ERR_LOG" >&2
        say '  !! If that named the "vector" type, the IMAGE is wrong — the'
        say '     tenant container must be pgvector, not stock postgres.'
        exit 1
    fi
    say "  applied 01_schema.sql (the database was empty)"
else
    say "  01_schema.sql skipped — $tenant_tables tables already here"
fi

# 3. The ladder itself. The replayer keeps a ledger, so a re-run costs seconds
#    rather than replaying all 209 files.
if ! APP_DIR="$REPO_ROOT" PG_CONTAINER="$TENANT_CONTAINER" \
        PG_USER=acb PG_DB=acb_tenant SKIP_PRE_MIGRATION_BACKUP=1 \
        bash "$REPO_ROOT/scripts/apply_migrations.sh" \
        >"$TENANT_LOG" 2>&1; then
    say "  FAILED — the last 20 lines of the replay:"
    tail -20 "$TENANT_LOG" | sed 's/^/    /' >&2
    exit 1
fi
tenant_note="$(grep -oE '\([0-9]+ applied, [0-9]+ already recorded\)' \
    "$TENANT_LOG" | tail -1)"
say "  ${tenant_note:-replayed}"

if [ -n "$EXPORT_ONLY" ]; then
    printf 'export CUSTOMER_CONSOLE_DATABASE_URL=%s\n' "$CC_DSN"
    printf 'export TENANT_LADDER_DATABASE_URL=%s\n' "$TENANT_DSN"
    exit 0
fi

say ""
say "Ready. Export these, then run the suite:"
say ""
say "  export CUSTOMER_CONSOLE_DATABASE_URL=$CC_DSN"
say "  export TENANT_LADDER_DATABASE_URL=$TENANT_DSN"
say ""
say "  eval \"\$(${SLOT:+METORITE_SCRATCH_SLOT=$SLOT }bash scripts/dev_db.sh --export)\"    # both, in one line"
say ""
say "⚠️ Without these, 843 R8 tests SKIP and the run still reads green."
say ""
# 📌 Measured 2026-09-21, when the tenant ladder was added. Two suites want
# DATABASE_URL rather than TENANT_LADDER_DATABASE_URL, and this script does
# NOT set it — deliberately.
#
# Setting it does make `test_tenant_coverage.py` run, and it then FAILS: every
# table reports "missing tenant scoping in the live catalog". That is WS-29's
# unfinished RLS retrofit, not a broken setup — but it reads exactly like one,
# and DATABASE_URL is the app's main DSN, so exporting it here would point
# anything else in the shell at this scratch database too.
say "📌 Two suites want DATABASE_URL instead, and this script does not set it."
say "   Setting it surfaces WS-29's unfinished tenant RLS, which reads as a"
say "   broken setup and is not one. Set it by hand if that is what you want:"
say "     export DATABASE_URL=postgresql+asyncpg://acb:acb@127.0.0.1:${TENANT_PORT}/acb_tenant"
