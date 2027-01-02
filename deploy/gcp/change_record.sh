# The on and off switch of the change record of Projects, on Aroh only
# (task 7485). db_init.sh sources this file. Metorite does not use it.
# Runbook: deploy/gcp/CHANGE_RECORD.md. The setting: change_record.conf beside
# this file, one line for both Aroh stacks.
# shellcheck shell=bash
#
# A step of infra/postgres makes the table pm_change_log and triggers that fill
# it. The old version serves members while the steps run, so a switch AFTER the
# steps comes too late. So the switch has two parts:
#
#   change_record_before  before the steps. Off: it makes the empty table, and
#                         on it the STOP, one trigger that drops each new row.
#                         The step then finds the table and keeps it.
#   change_record_after   after the steps. Off: the stop is there, and the
#                         triggers that fill the table are off too, so that
#                         code does not run on a save. On: they are on, and then
#                         the stop goes. It reads the state back, tries two
#                         times, and then a wrong state stops the run. Off: an
#                         entry that must not be there stops a release, and a
#                         plain restart only says it.
#
# No part deletes a row. The caller gives q, qv, say, note and fail, sets
# AROH_DEPLOY_PHASE, and runs in the checkout of the release.
# Fences: tests/unit/test_aroh_change_record.py (the source) and
# tests/unit/test_aroh_change_record_r8.py (R8).

CHANGE_RECORD_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
CHANGE_RECORD=""        # on or off
CHANGE_RECORD_TABLE=""  # the CREATE TABLE text of the step
CHANGE_RECORD_LAST=0    # an entry above this number stops a release that is off
CHANGE_RECORD_RETRY_S="${CHANGE_RECORD_RETRY_S:-5}"

# The triggers that fill the table, from the catalog: a trigger on another table
# whose function writes into pm_change_log. So a later one counts too.
CHANGE_RECORD_WRITERS="
  SELECT t.tgrelid, t.tgname, t.tgenabled
    FROM pg_trigger t JOIN pg_proc p ON p.oid = t.tgfoid
   WHERE NOT t.tgisinternal AND t.tgrelid <> to_regclass('public.pm_change_log')
     AND p.prosrc ~* 'insert[[:space:]]+into[[:space:]]+(public\.)?pm_change_log[^a-z0-9_]'"

# Each stop names the runbook.
_change_record_fail() { fail "change record: $1 Read deploy/gcp/CHANGE_RECORD.md."; }

# Read the setting and the text of the table. It touches no database, so
# db_init.sh calls it first, and a fault stops the release before any step.
change_record_read() {
  local conf="$CHANGE_RECORD_DIR/change_record.conf" files f
  [ "$(grep -cE '^[[:space:]]*CHANGE_RECORD[[:space:]]*=' "$conf" 2>/dev/null)" = 1 ] \
    || _change_record_fail "$conf must hold one line CHANGE_RECORD=on or CHANGE_RECORD=off."
  CHANGE_RECORD="$(sed -nE 's/^CHANGE_RECORD=(on|off)$/\1/p' "$conf")"
  [ -n "$CHANGE_RECORD" ] \
    || _change_record_fail "the value in $conf is not on and not off."
  CHANGE_RECORD_TABLE=""
  files="$(grep -lE 'pm_change_log([^a-z0-9_]|$)' infra/postgres/[0-9]*_*.sql || true)"
  # A version from before the record: nothing to switch.
  [ -n "$files" ] || return 0
  f="$(grep -lxF 'CREATE TABLE IF NOT EXISTS pm_change_log (' infra/postgres/[0-9]*_*.sql || true)"
  if [ -n "$f" ] && [ "$(printf '%s\n' "$f" | wc -l)" -eq 1 ] \
     && [ "$(grep -cE '^[[:space:]]*CREATE TABLE.*[^a-z0-9_]pm_change_log([^a-z0-9_]|$)' "$f")" = 1 ]; then
    CHANGE_RECORD_TABLE="$(awk '$0 == "CREATE TABLE IF NOT EXISTS pm_change_log (" {on = 1}
      on {print} on && $0 == ");" {done = 1; exit} END {exit !done}' "$f")" || CHANGE_RECORD_TABLE=""
  fi
  [ -n "$CHANGE_RECORD_TABLE" ] \
    || _change_record_fail "the table pm_change_log is not in infra/postgres exactly once, in the form that this script reads. No step ran."
}

# Run the SQL of stdin. A busy lock gives up after 5 seconds and tries again, as
# scripts/apply_migrations.sh does, so it never holds up the members.
_change_record_sql() {
  local sql err try=1
  sql="$(cat)"
  while :; do
    if err="$(printf '%s\n' "$sql" | q 2>&1)"; then return 0; fi
    case "$err" in
      *"lock timeout"*) [ "$try" -lt 5 ] || { printf '%s\n' "$err" >&2; return 1; } ;;
      *) printf '%s\n' "$err" >&2; return 1 ;;
    esac
    note "change record: a lock is busy, try $try of 5"
    sleep $((try * CHANGE_RECORD_RETRY_S)); try=$((try + 1))
  done
}

# A database that does not answer stops the release. It never reads as "no table".
_change_record_has() {
  local got
  got="$(qv -c "SELECT to_regclass('public.$1') IS NOT NULL")" || got=""
  case "$got" in t) return 0 ;; f) return 1 ;; *) _change_record_fail "the database does not answer." ;; esac
}

_change_record_stop_is_on() {
  [ "$(qv -c "SELECT count(*) FROM pg_trigger WHERE tgrelid = to_regclass('public.pm_change_log')
               AND tgname = 'aroh_change_record_stop' AND tgenabled IN ('O', 'A')
               AND tgfoid = to_regproc('public.aroh_change_record_stop')")" = 1 ]
}

# The last number that the table gave out. A dropped row uses a number too, so
# this is only the line between old and new, and never a proof of an entry.
_change_record_last() {
  qv -c "SELECT coalesce(pg_sequence_last_value(
           pg_get_serial_sequence('public.pm_change_log', 'seq')::regclass), 0)"
}

# Is there an entry above the line $1? It answers new, none or nothing, and it
# reads no text. The row rules bind the owner too, so it asks as each company, with
# the private entries open. Both settings end with the transaction of the block.
_change_record_new() {
  local out
  [[ "$1" =~ ^[0-9]+$ ]] || return 0  # no line, so no answer
  out="$(q 2>&1 <<SQL
DO \$do\$
DECLARE
    org uuid;
BEGIN
    PERFORM set_config('app.change_log_all', 'on', true);
    FOR org IN SELECT id FROM public.organization LOOP
        PERFORM set_config('app.tenant_id', org::text, true);
        IF EXISTS (SELECT 1 FROM public.pm_change_log WHERE seq > $1) THEN
            RAISE EXCEPTION 'aroh-change-record-new-entry';
        END IF;
    END LOOP;
END
\$do\$;
SQL
)" && { echo none; return 0; }
  case "$out" in
    *aroh-change-record-new-entry*) echo new ;;
    *) printf '%s\n' "$out" >&2 ;;
  esac
}

# The size on disk, for the words "old entries" of the log line only.
_change_record_size() { qv -c "SELECT coalesce(pg_relation_size(to_regclass('public.pm_change_log')), 0)"; }

# The function of the stop. It stays when the stop goes, and its comment is the
# mark that the record was on here once.
CHANGE_RECORD_FUNCTION="
CREATE OR REPLACE FUNCTION public.aroh_change_record_stop() RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog, pg_temp AS \$fn\$
BEGIN
    RETURN NULL;  -- the row is not saved (task 7485, deploy/gcp/CHANGE_RECORD.md)
END
\$fn\$;"

_change_record_mark() {
  printf '%s\n' "$CHANGE_RECORD_FUNCTION" \
    "COMMENT ON FUNCTION public.aroh_change_record_stop() IS 'The change record was on';" \
    | _change_record_sql
}

_change_record_was_on() {
  qv -c "SELECT coalesce(obj_description(to_regprocedure('public.aroh_change_record_stop()'),
                                         'pg_proc') = 'The change record was on', false)"
}

# The stop. With $1, the text of the table, in the same transaction: the table
# never exists without the stop.
_change_record_put_stop() {
  _change_record_sql <<SQL
BEGIN;
SET LOCAL lock_timeout = '5s';
SET LOCAL search_path = public;
${1:-}
$CHANGE_RECORD_FUNCTION
CREATE OR REPLACE TRIGGER aroh_change_record_stop
    BEFORE INSERT ON public.pm_change_log
    FOR EACH ROW EXECUTE FUNCTION public.aroh_change_record_stop();
ALTER TABLE public.pm_change_log ENABLE TRIGGER aroh_change_record_stop;
COMMIT;
SQL
}

# Turn the writers on or off: $1 is the order, $2 the states that it changes. One
# statement for each table, so no transaction holds the locks of two tables.
_change_record_writers() {
  local order="$1" has="$2" list line
  list="$(qv -c "SELECT format('ALTER TABLE %s %s;', tgrelid::regclass,
                   string_agg(format('$order %I', tgname), ', ' ORDER BY tgname))
                   FROM ($CHANGE_RECORD_WRITERS) w WHERE tgenabled $has GROUP BY tgrelid
                  ORDER BY tgrelid::regclass::text")" || return 1
  while IFS= read -r line; do
    [ -n "$line" ] || continue
    printf "SET lock_timeout = '5s';\n%s\n" "$line" | _change_record_sql || return 1
  done <<< "$list"
}

change_record_before() {
  CHANGE_RECORD_LAST=0
  [ -n "$CHANGE_RECORD_TABLE" ] || { note "change record: this version has none"; return 0; }
  if [ "$CHANGE_RECORD" = off ]; then
    if _change_record_has pm_change_log; then
      _change_record_stop_is_on || _change_record_put_stop || _change_record_put_stop \
        || _change_record_fail "the stop is not in place."
    elif _change_record_has organization; then
      _change_record_put_stop "$CHANGE_RECORD_TABLE" || _change_record_put_stop "$CHANGE_RECORD_TABLE" \
        || _change_record_fail "the stop is not in place."
    else
      # The table names `organization`, and a step makes that one. There is no
      # member on an empty database.
      note "change record: an empty database, so the stop comes after the steps"
    fi
  else
    # Before the first entry can come, so an entry with no mark is never right.
    _change_record_mark || _change_record_fail "the mark is not in place."
  fi
  # Never on: the number stays 0, so any entry stops each release. On before: its
  # entries stay, so the line is the last number. It is read after the stop, which
  # waited for each open save, so each later entry has a higher number. With no
  # number, change_record_after has no answer to give, and it says so.
  case "$(_change_record_was_on)" in
    f) ;;
    t)
      if _change_record_has pm_change_log; then
        CHANGE_RECORD_LAST="$(_change_record_last)" || CHANGE_RECORD_LAST=""
      fi ;;
    *) CHANGE_RECORD_LAST="" ;;
  esac
  note "change record: $CHANGE_RECORD, before the steps"
}

# Put the state of the word in place. A failure is an answer, not the end.
_change_record_apply() {
  if [ "$CHANGE_RECORD" = off ]; then
    _change_record_stop_is_on || _change_record_put_stop || return 1
    _change_record_writers "DISABLE TRIGGER" "<> 'D'"
  else
    # The stop goes last, so the record starts at one moment.
    _change_record_writers "ENABLE TRIGGER" "= 'D'" || return 1
    printf '%s\n' "SET lock_timeout = '5s';" \
      "DROP TRIGGER IF EXISTS aroh_change_record_stop ON public.pm_change_log;" \
      | _change_record_sql
  fi
}

# Read the state back from the database, and say if it is the state of the word.
_change_record_proven() {
  local stop=absent size
  ! _change_record_stop_is_on || stop=present
  on="$(qv -c "SELECT count(*) FROM ($CHANGE_RECORD_WRITERS) w WHERE tgenabled <> 'D'")" || return 1
  off="$(qv -c "SELECT count(*) FROM ($CHANGE_RECORD_WRITERS) w WHERE tgenabled = 'D'")" || return 1
  size="$(_change_record_size)" || return 1
  [[ "$on/$off/$size" =~ ^[0-9]+/[0-9]+/[0-9]+$ ]] || return 1
  note "change record: $CHANGE_RECORD. Stop $stop, triggers on $on, triggers off $off, old entries $([ "$size" -gt 0 ] && echo yes || echo no)"
  if [ "$CHANGE_RECORD" = off ]; then [ "$stop/$on" = present/0 ]; else [ "$stop/$off" = absent/0 ]; fi
}

# A finding while the record is proven off. A release stops, and the old version
# serves on. A plain restart (phase all) says it and goes on: no new entry can come,
# and a site that is down protects nothing. No phase counts as a release.
_change_record_alarm() {
  [ "${AROH_DEPLOY_PHASE:-}" = all ] || _change_record_fail "$1"
  printf 'AROH-CHANGE-RECORD state=alarm change record: %s The restart goes on, because the record is off. Read deploy/gcp/CHANGE_RECORD.md.\n' "$1" >&2
}

change_record_after() {
  local on=0 off=0 try
  [ -n "$CHANGE_RECORD_TABLE" ] || return 0
  _change_record_has pm_change_log || _change_record_fail "the steps made no table pm_change_log."
  for try in 1 2; do
    if _change_record_apply && _change_record_proven; then break; fi
    [ "$try" = 1 ] || _change_record_fail "it is not $CHANGE_RECORD, after two tries."
    note "change record: it is not $CHANGE_RECORD yet, so the script tries again"
  done
  if [ "$CHANGE_RECORD" = on ]; then
    [ "$on" -gt 0 ] || _change_record_fail "no trigger fills the table, so this script does not know the record any more."
    return 0
  fi
  [ "$off" -gt 0 ] || _change_record_alarm "no trigger fills the table, so this script does not know the record any more."
  # The stop is back, so no open save can bring a late entry.
  case "$(_change_record_new "$CHANGE_RECORD_LAST")" in
    none) ;;
    new) _change_record_alarm "there is an entry that must not be there. Nobody removes an entry by hand." ;;
    *) _change_record_alarm "the check for a new entry gave no answer." ;;
  esac
}
