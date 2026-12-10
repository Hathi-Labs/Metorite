#!/usr/bin/env bash
# BO-23 — restore a Postgres backup taken by scripts/backup_db.sh.
#
# The default is deliberately the SAFE one
# ----------------------------------------
# With no flags this restores into a scratch database named acb_restored_<ts>
# and touches nothing live. That is the operation you actually want during an
# incident: get the old data somewhere you can query it, compare, and copy out
# the rows you need. Overwriting the live database is a much rarer and much
# more destructive act, so it requires saying so explicitly (--target acb
# --force) and it takes a safety dump first.
#
# Usage:
#   scripts/restore_db.sh --list
#   scripts/restore_db.sh                             # newest -> scratch DB
#   scripts/restore_db.sh --from 2026-08-03T151500Z   # a specific backup
#   scripts/restore_db.sh --db litellm_proxy          # a different database
#   scripts/restore_db.sh --table pm_tasks            # one table only
#   scripts/restore_db.sh --target acb --force        # DESTRUCTIVE, see below
#
# 🔴 Before a restore of the LIVE database, switch the sweep of Studio files off
# (STUDIO_FILE_SWEEP_ENABLED). It deletes each stored file that the database does
# not name, and an older database names fewer files. The live path below prints
# it. Runbook: project-docs/specs/backup_and_restore.md section 3b.
#
# Env: BACKUP_DIR (default /opt/acb/backups), PG_CONTAINER (default acb-postgres)
set -euo pipefail

BACKUP_DIR="${BACKUP_DIR:-/opt/acb/backups}"
PG_CONTAINER="${PG_CONTAINER:-acb-postgres}"
APP_DIR="${APP_DIR:-/opt/acb/app}"
FROM=""; DB="acb"; TARGET=""; FORCE=0; TABLE=""; LIST=0

while [ $# -gt 0 ]; do
  case "$1" in
    --list)   LIST=1; shift ;;
    --from)   FROM="$2"; shift 2 ;;
    --db)     DB="$2"; shift 2 ;;
    --table)  TABLE="$2"; shift 2 ;;
    --target) TARGET="$2"; shift 2 ;;
    --force)  FORCE=1; shift ;;
    *) echo "unknown argument: $1" >&2; exit 2 ;;
  esac
done

say()  { printf "\n==> %s\n" "$*"; }
die()  { echo "ERROR: $*" >&2; exit 1; }

ENV_FILE="$APP_DIR/.env"
PG_USER="acb"
if [ -f "$ENV_FILE" ]; then
  PG_USER="$(grep -E '^POSTGRES_USER=' "$ENV_FILE" | tail -1 | cut -d= -f2- || true)"
  PG_USER="${PG_USER:-acb}"
fi

# ── How we reach Postgres ────────────────────────────────────────────────────
#
# On the VPS the cluster lives in a container, so every command goes through
# `docker exec`. That coupling is also why this script had never been run
# anywhere else — and therefore why, per this ticket's own rule, it was not yet
# a backup. `PG_MODE=local` runs the identical logic against a Postgres reached
# through libpq (PGHOST/PGPORT/PGUSER), which is what makes the restore
# rehearsal in scripts/rehearse_restore.sh possible on any machine.
#
# The seam is two functions rather than a variable prefix on purpose: `docker
# exec -i` and a bare local command differ in more than a prefix, and a string
# that is sometimes empty splits badly under `set -u`.
PG_MODE="${PG_MODE:-docker}"
# ⚠️ Same seam, same rule as backup_db.sh: the docker branch must invoke
# `docker exec`, never the function's own name (that recursion segfaulted every
# deploy's pre-migration gate, 2026-08-07). Covered by the executing guard in
# tests/unit/test_backup_deploy_wiring.py.
pg()  { if [ "$PG_MODE" = "local" ]; then "$@"; else docker exec "$PG_CONTAINER" "$@"; fi; }
pgi() { if [ "$PG_MODE" = "local" ]; then "$@"; else docker exec -i "$PG_CONTAINER" "$@"; fi; }

# restore_256 <pg_restore args> — the one way this script restores a dump.
#
# 🔴 LD-8c, incident 2026-10-31 02:37 UTC. The nightly verify failed with
# "memory required is 65 MB, maintenance_work_mem is 64 MB", in the build of
# an IVFFlat vector index. 64 MB is the server default, and every restore of
# these dumps builds that index. So each restore here sends
# maintenance_work_mem=256MB to the server, through libpq's PGOPTIONS.
#
# `env` sets PGOPTIONS for pg_restore alone, and it does that in both modes.
# Through `docker exec` it runs INSIDE the container, so the libpq of the
# container reads it. A plain PGOPTIONS=... before pgi would stay on the host.
# The setting is a limit for one session, and it changes no server setting.
#
# ⚠️ MEASURED 2026-10-31: production restores through the Supabase session
# pooler (PG_MODE=local, /etc/acb/root.env). That pooler takes the connection
# and IGNORES the option: `show maintenance_work_mem` still reads 64MB. So
# there this line changes nothing, and a large IVFFlat index still fails to
# build. It works in docker mode and on a direct connection. H-441 holds the
# fix for the pooler.
# Fence: tests/unit/test_backup_deploy_wiring.py.
restore_256() { pgi env "PGOPTIONS=-c maintenance_work_mem=256MB" pg_restore "$@"; }

# warn_file_sweep — the live path prints this before it changes a thing, and again
# at its end. Fence: tests/unit/test_backup_deploy_wiring.py.
warn_file_sweep() {
  say "SWITCH THE SWEEP OF STUDIO FILES OFF FIRST: STUDIO_FILE_SWEEP_ENABLED=false in $ENV_FILE"
  echo "    The sweep deletes each stored file that the database does not name."
  echo "    A restored database names fewer files than the bucket holds."
  echo "    Runbook: project-docs/specs/backup_and_restore.md section 3b."
  if grep -qiE '^STUDIO_FILE_SWEEP_ENABLED=["'"'"']?(1|true|yes|on)' "$ENV_FILE" 2>/dev/null; then
    echo "    🔴 IT IS ON IN $ENV_FILE NOW. The gateway reads it when this script restarts it."
  fi
}

require_postgres() {
  if [ "$PG_MODE" = "local" ]; then
    command -v psql >/dev/null || { echo "ERROR: PG_MODE=local but psql is not on PATH." >&2; exit 1; }
    psql -U "$PG_USER" -d postgres -tAc 'select 1' >/dev/null 2>&1 || {
      echo "ERROR: PG_MODE=local but no Postgres answers as '$PG_USER' (check PGHOST/PGPORT/PGPASSWORD)." >&2
      exit 1
    }
  elif ! docker ps --format '{{.Names}}' | grep -qx "$PG_CONTAINER"; then
    echo "ERROR: Postgres container '$PG_CONTAINER' is not running." >&2
    exit 1
  fi
}

require_postgres

# Copy-pasteable follow-ups, phrased for whichever way we reached the cluster —
# a docker command is useless advice on a box where Postgres is a local service.
if [ "$PG_MODE" = "local" ]; then
  INSPECT_CMD="psql -U $PG_USER -d \$SCRATCH"
  DROP_CMD="dropdb -U $PG_USER \$SCRATCH"
else
  INSPECT_CMD="docker exec -it $PG_CONTAINER psql -U $PG_USER -d \$SCRATCH"
  DROP_CMD="docker exec $PG_CONTAINER dropdb -U $PG_USER \$SCRATCH"
fi

if [ "$LIST" = "1" ]; then
  say "Backups in $BACKUP_DIR"
  for d in "$BACKUP_DIR"/[0-9]*Z; do
    [ -d "$d" ] || continue
    printf "  %s  (%s)\n" "$(basename "$d")" "$(du -sh "$d" | cut -f1)"
    grep -E '^(app_commit|migration_files|app_user|email_messages|pm_tasks):' \
      "$d/MANIFEST.txt" 2>/dev/null | sed 's/^/      /'
  done
  exit 0
fi

# Newest backup unless one was named. Lexical == chronological (ISO-8601 UTC).
if [ -z "$FROM" ]; then
  FROM="$(ls -1d "$BACKUP_DIR"/[0-9]*Z 2>/dev/null | tail -1 | xargs -r basename)"
  [ -n "$FROM" ] || die "no backups found in $BACKUP_DIR"
fi
SRC="$BACKUP_DIR/$FROM/$DB.dump"
[ -f "$SRC" ] || die "no dump for database '$DB' in $BACKUP_DIR/$FROM"

# Re-check integrity before doing anything. The backup script checked this when
# it was written; disks rot, and a restore is exactly when you find out.
pgi pg_restore --list > /dev/null < "$SRC" 2>/dev/null \
  || die "$SRC is unreadable — pick an older backup"

say "Source: $SRC"
sed -n '1,8p' "$BACKUP_DIR/$FROM/MANIFEST.txt" 2>/dev/null | sed 's/^/    /'

# --- Destructive path --------------------------------------------------------
if [ -n "$TARGET" ] && [ "$TARGET" = "$DB" ]; then
  [ "$FORCE" = "1" ] || die "refusing to overwrite live database '$TARGET' without --force"

  warn_file_sweep

  # A restore over a live database is itself a chance to lose data — if the
  # dump turns out to be older or thinner than you thought, the current state
  # is already gone. Take a safety dump FIRST, unconditionally.
  say "Safety dump of CURRENT '$TARGET' before overwriting"
  PRE="$BACKUP_DIR/pre-restore-$(date -u '+%Y-%m-%dT%H%M%SZ')"
  mkdir -p "$PRE"
  pg pg_dump -U "$PG_USER" -d "$TARGET" -Fc > "$PRE/$TARGET.dump"
  echo "    saved -> $PRE/$TARGET.dump"

  # Stop the app before swapping the database under it. Left running, the
  # gateway holds connections (blocking the drop) and serves half-restored
  # state to users while the restore is in flight.
  say "Stopping gateway + workbench"
  systemctl stop acb-gateway acb-workbench || true

  say "Restoring into '$TARGET' (clean)"
  # --clean --if-exists drops each object before recreating it, so this is a
  # true replacement rather than a merge into whatever is already there.
  # ⚠️ KNOWN GAP (LD-8c, H-441): `| tail -20 || true` hides the exit code of
  # pg_restore. A failed index build prints an error, `tail` keeps only the
  # last 20 lines, and the script goes on as if the restore worked. The two
  # restores of the scratch path have the same gap.
  restore_256 -U "$PG_USER" -d "$TARGET" \
      --clean --if-exists --no-owner --no-acl < "$SRC" 2>&1 | tail -20 || true

  say "Restarting gateway + workbench"
  systemctl start acb-gateway acb-workbench
  echo "    if anything looks wrong, the pre-restore state is at $PRE"
  warn_file_sweep
  exit 0
fi

# --- Safe path (default) -----------------------------------------------------
SCRATCH="${TARGET:-acb_restored_$(date -u +%Y%m%d%H%M%S)}"
say "Restoring into SCRATCH database '$SCRATCH' — nothing live is touched"
pg createdb -U "$PG_USER" "$SCRATCH" 2>/dev/null || true

if [ -n "$TABLE" ]; then
  # Single-table extraction is the whole reason for the -Fc custom format.
  say "Restoring only table '$TABLE'"
  # ⚠️ KNOWN GAP (LD-8c, H-441): `|| true` hides a failed restore. See above.
  restore_256 -U "$PG_USER" -d "$SCRATCH" \
      --no-owner --no-acl --table "$TABLE" < "$SRC" 2>&1 | tail -20 || true
else
  # ⚠️ KNOWN GAP (LD-8c, H-441): `|| true` hides a failed restore. See above.
  restore_256 -U "$PG_USER" -d "$SCRATCH" \
      --no-owner --no-acl < "$SRC" 2>&1 | tail -20 || true
fi

say "Done — '$SCRATCH' is populated and the live database is untouched."
cat <<EOF
    Inspect it:
      $INSPECT_CMD

    Copy rows back into live (example):
      INSERT INTO pm_tasks SELECT * FROM ${SCRATCH}.public.pm_tasks WHERE ...
      -- cross-database SELECT needs postgres_fdw or dblink; the usual route is
      -- pg_dump -t <table> the scratch DB and psql it into live.

    Drop it when finished:
      $DROP_CMD
EOF
