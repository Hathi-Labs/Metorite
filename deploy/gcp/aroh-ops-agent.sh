#!/usr/bin/env bash
# ════════════════════════════════════════════════════════════════════════════
# The ops agent of an Aroh VM (AROH-ZDT, task 6362).
#
# The ops channel of aroh-prod-1 needs NO SSH and no OS Login role, only
# project rights. `infra.sh release`, `rollback` and `status` with
# AROH_RELEASE_VIA=metadata write a request into the instance metadata, and
# this agent runs it as root. That adds no privilege: a person who may write
# the instance metadata already has root through `startup-script` and a reset.
#
# The channel:
#   in   instance/attributes/aroh-release-request, JSON:
#        {"id", "cmd", "sha", "backup", "at" (epoch s), "by" (no @)}.
#        release_request.py holds the allow-list and the patterns.
#   out  guest attributes: aroh-release/agent (ready, the version),
#        aroh-release/state ("<id> running -" or "<id> done <rc>"),
#        aroh-release/live (the sha that serves), aroh-release/lines (the
#        AROH-* lines of the last release, newest 3500 bytes), and
#        aroh-ops/status (cmd status). Each output line also goes to serial
#        port 1 as "aroh-release[<id>]: ...". Each command writes an AROH-OPS
#        line (id, cmd, by, phase, rc, at) to the journal and the console.
#        logs and sql (task 6365) write their rows to serial port 2 as
#        "aroh-ops[<id>]: ...", and the count to aroh-ops/result:
#          logs SINCE UNIT  the journal of one unit, only the allow-listed
#                           events and their numeric fields (ops_logs.py)
#          sql TEMPLATE     one fixed read-only template of ops_sql/, as acb
#                           (ops_sql.sh)
#          report NAME      one fixed read-only report of the live release, as
#                           acb: counts and org ids only (ops_report.sh)
#
# ⚠️ Project VIEWERS read the serial port and the guest attributes. So every
# byte goes through redact(): no e-mail address, no token, no secret value.
# The agent reads no .env file and prints no environment.
#
# It refuses a request with a bad field, a stale request (older than 15 min),
# and an id that it ran before. It takes no request while the boot deploy
# runs. It runs a COPY of remote_release.sh, because that script moves the
# root clone. bootstrap.sh installs this file, remote_release.sh,
# release_request.py and the unit.
# Fence: tests/unit/test_aroh_release_agent.py.
# ════════════════════════════════════════════════════════════════════════════
set -uo pipefail

MD="${AROH_AGENT_MD:-http://metadata.google.internal/computeMetadata/v1}"
H='Metadata-Flavor: Google'
STATE="${AROH_AGENT_STATE:-/var/lib/aroh/ops-agent}"
RUN="${AROH_AGENT_RUN:-/run/aroh}"
LIB="${AROH_AGENT_LIB:-/usr/local/lib/aroh}"
SERIAL="${AROH_AGENT_SERIAL:-/dev/ttyS0}"
SERIAL2="${AROH_AGENT_SERIAL2:-/dev/ttyS1}"
JOURNALCTL="${AROH_AGENT_JOURNALCTL:-journalctl}"
SYSTEMCTL="${AROH_AGENT_SYSTEMCTL:-systemctl}"
# flags: ops_flags.py owns the path of the app file; a test sets another.
APP_ENV="${AROH_AGENT_APP_ENV:-}"
# The same for ops_console_flags.py: the Console file, and the operator app file.
CONSOLE_ENV="${AROH_AGENT_CONSOLE_ENV:-}"
OPERATOR_ENV="${AROH_AGENT_OPERATOR_ENV:-}"
# The longest that one logs or sql request may hold the agent (task 6366).
OPS_TIMEOUT="${AROH_AGENT_OPS_TIMEOUT:-300}"
# restart waits up to TRIES x 2 s for the unit and its health URL.
RESTART_TRIES="${AROH_AGENT_RESTART_TRIES:-60}"
CURL="${AROH_AGENT_CURL:-curl}"
LIVE_LINK="${AROH_AGENT_LIVE_LINK:-/opt/acb/app}"
MAX_AGE=900
# The units of `status`. The WhatsApp link service (task 6398) is on this
# list only: `logs` and `restart` do not take it (release_request.py).
UNITS="acb-gateway acb-workbench acb-operator-console acb-customer-console acb acb-agent-edge caddy aroh-ops-agent acb-wa-group-trial"

install -d -m 0700 "$STATE" "$RUN"
{ exec 3>>"$SERIAL"; } 2>/dev/null || exec 3>/dev/null
# Port 2 carries the rows of logs and sql. A fast line, so 3000 rows take
# seconds, not minutes.
[ -c "$SERIAL2" ] && timeout 5 stty -F "$SERIAL2" 115200 raw -echo clocal 2>/dev/null
{ exec 4>>"$SERIAL2"; } 2>/dev/null || exec 4>/dev/null
touch "$STATE/done"
me="$(sha256sum "$LIB/ops-agent.sh" 2>/dev/null | cut -c1-12)"

# redact: the one filter in front of the serial port and the guest attributes.
redact() {
  sed -u -E \
    -e 's#(://[^:/@ ]+:)[^@ ]+@#\1<redacted>@#g' \
    -e 's/[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}/<email>/g' \
    -e 's/(Bearer|Basic) [A-Za-z0-9._~+\/=-]+/\1 <redacted>/g' \
    -e 's/(mbt_|sk-|ghp_|gho_|ghs_|github_pat_|xox[abp]-|ya29\.|AIza)[A-Za-z0-9._-]+/<token>/g' \
    -e 's/(-----BEGIN [A-Z ]*PRIVATE KEY-----).*/\1 <redacted>/g' \
    -e 's/\x1f//g' \
    -e 's/\b([A-Za-z0-9_]*(tokens|token_ms)[A-Za-z0-9_]*)=([0-9]+([.][0-9]+)?)([ ,;]|$)/\1\x1f=\3\5/g' \
    -e 's/([A-Za-z0-9_]*(SECRET|TOKEN|PASSWORD|PASSWD|API_KEY|PRIVATE_KEY|CLIENT_KEY|DSN)[A-Za-z0-9_]*["]?[=:] *)[^ ,;]+/\1<redacted>/gI' \
    -e 's/\x1f=/=/g'
}
# The two \x1f lines (task 6365): a count of tokens (tokens=, total_tokens=,
# first_token_ms=) with a plain number stays, so the numbers of logs survive.
# A singular token=, and every SECRET, PASSWORD or KEY value, still goes.
say() { printf 'aroh-release[agent]: %s\n' "$*" | redact >&3; }
# ga NS/KEY VALUE: one guest attribute, through redact. A failure is logged.
ga() {
  local v; v="$(printf '%s' "$2" | redact)"
  curl -fsS -m 10 -X PUT -H "$H" --data-binary "$v" "$MD/instance/guest-attributes/$1" >/dev/null 2>&1 \
    || say "!! could not write the guest attribute $1"
}
ops() {  # ID CMD PHASE RC
  local l; l="AROH-OPS id=$1 cmd=$2 by=$by phase=$3 rc=$4 at=$(date -u +%Y-%m-%dT%H:%M:%SZ)"
  logger -t aroh-ops "$l" 2>/dev/null || true
  printf 'aroh-release[%s]: %s\n' "$1" "$l" | redact >&3
}
publish_live() {
  local live
  live="$(basename "$(readlink "$LIVE_LINK" 2>/dev/null)" 2>/dev/null || true)"
  [[ "$live" =~ ^[0-9a-f]{40}$ ]] && ga aroh-release/live "$live"
  return 0
}

# do_restart UNIT: restart one live acb-* unit (release_request.py checked
# the name), then wait for its health URL, as release.sh zdr_live_start and
# deploy.sh step 9 do. It refuses while a release runs: it takes the same
# lock as release.sh, and it refuses while an aroh-release-* or aroh-cand-*
# unit runs. A restart of acb-customer-console restarts acb-operator-console
# too (Requires=), so it waits for both. Prints one AROH-RESTART line.
do_restart() {
  local u="$1" url url2="" want='^[23][0-9][0-9]$' code="-" code2="-" s="" t0 rc=0 busy
  case "$u" in
    acb-gateway)           url=http://127.0.0.1:8080/health; want='^200$' ;;
    acb-customer-console)  url=http://127.0.0.1:8090/health; want='^200$'; url2=http://127.0.0.1:3002/ ;;
    acb-workbench)         url=http://127.0.0.1:3001/; want='^([234][0-9][0-9]|503)$' ;;
    acb-operator-console)  url=http://127.0.0.1:3002/ ;;
    acb-agent-edge)        url=http://127.0.0.1:8091/.well-known/oauth-authorization-server; want='^[234][0-9][0-9]$' ;;
    *) printf 'AROH-RESTART unit=%s state=refused reason=not-on-the-list rc=2\n' "$u"; return 2 ;;
  esac
  exec 8>"$RUN/release.lock"
  if ! flock -n 8; then
    exec 8>&-
    printf 'AROH-RESTART unit=%s state=refused reason=a-release-holds-the-lock rc=2\n' "$u"; return 2
  fi
  busy="$("$SYSTEMCTL" list-units --plain --no-legend --state=active,activating 'aroh-release-[0-9]*' 'aroh-cand-*' 2>/dev/null)"
  if [ -n "$busy" ]; then
    exec 8>&-
    printf 'AROH-RESTART unit=%s state=refused reason=a-release-or-candidate-runs rc=2\n' "$u"; return 2
  fi
  t0="$(date +%s)"
  timeout 150 "$SYSTEMCTL" restart "$u.service" >/dev/null 2>&1 || rc=1
  for _ in $(seq 1 "$RESTART_TRIES"); do
    s="$("$SYSTEMCTL" is-active "$u.service" 2>/dev/null)"
    if [ "$s" = active ]; then
      code="$("$CURL" -s -o /dev/null -m 3 -w '%{http_code}' "$url" 2>/dev/null)"
      [ -z "$url2" ] || code2="$("$CURL" -s -o /dev/null -m 3 -w '%{http_code}' "$url2" 2>/dev/null)"
      [[ "$code" =~ $want ]] && { [ -z "$url2" ] || [[ "$code2" =~ ^[23][0-9][0-9]$ ]]; } && break
    fi
    sleep 2
  done
  exec 8>&-
  [ "$s" = active ] || rc=1
  [[ "$code" =~ $want ]] || rc=1
  [ -z "$url2" ] || [[ "$code2" =~ ^[23][0-9][0-9]$ ]] || rc=1
  printf 'AROH-RESTART unit=%s state=%s http=%s http2=%s seconds=%s rc=%s\n' \
    "$u" "${s:-unknown}" "${code:--}" "${code2:--}" "$(( $(date +%s) - t0 ))" "$rc"
  return "$rc"
}

# do_status: what serves and how the box is. No file content, no environment.
do_status() {
  local u s
  printf 'live %s\n' "$(basename "$(readlink "$LIVE_LINK" 2>/dev/null)" 2>/dev/null || echo none)"
  for u in $UNITS; do
    s="$(systemctl is-active "$u.service" 2>/dev/null)"; printf 'unit %s %s\n' "$u" "${s:-unknown}"
  done
  df -P / 2>/dev/null | awk 'NR==2{printf "disk / %d MB free of %d MB\n", $4/1024, $2/1024}'
  free -m 2>/dev/null | awk '/^Mem:/{printf "memory %d MB available of %d MB\n", $7, $2}'
  printf 'uptime %s\n' "$(cut -d' ' -f1 /proc/uptime 2>/dev/null)"
  tail -n 20 "$STATE/lines" 2>/dev/null
}

run_req() {  # ID CMD SHA BACKUP
  local id="$1" cmd="$2" rc copy="$RUN/remote_release.$1.sh"
  printf '%s\n' "$id" > "$STATE/current"
  ga aroh-release/state "$id running -"
  ops "$id" "$cmd" start -
  case "$cmd" in
    release|rollback)
      : > "$STATE/lines"
      install -m 0700 "$LIB/remote_release.sh" "$copy"
      bash "$copy" "$cmd" "$3" "$4" 2>&1 | redact | while IFS= read -r line; do
        printf 'aroh-release[%s]: %s\n' "$id" "$line" >&3
        case "$line" in
          AROH-*) printf '%s\n' "$line" >> "$STATE/lines"; ga aroh-release/lines "$(tail -c 3500 "$STATE/lines")" ;;
        esac
      done
      rc="${PIPESTATUS[0]}"
      rm -f "$copy" ;;
    logs|sql|restart|flags|report)
      # $3 and $4 are the checked slots of release_request.py: the seconds
      # and the unit for logs, the template for sql, the name for report, the unit for restart.
      # Rows go to port 2 only. logs, sql and report end after OPS_TIMEOUT (rc 124).
      case "$cmd" in
        logs)
          timeout "$OPS_TIMEOUT" "$JOURNALCTL" -u "$4.service" --since "@$(( $(date +%s) - $3 ))" -o cat --no-pager 2>/dev/null \
            | python3 -I "$LIB/ops_logs.py" 4000 > "$RUN/ops.out"
          ps=("${PIPESTATUS[@]}"); rc=$(( ps[0] | ps[1] )) ;;
        sql)
          timeout "$OPS_TIMEOUT" bash "$LIB/ops_sql.sh" "$3" > "$RUN/ops.out"
          rc=$? ;;
        report)
          timeout "$OPS_TIMEOUT" bash "$LIB/ops_report.sh" "$3" > "$RUN/ops.out"
          rc=$? ;;
        restart)
          do_restart "$3" > "$RUN/ops.out" 2>&1
          rc=$? ;;
        flags)
          # Names and on/off only: ops_flags.py never prints a value.
          python3 -I "$LIB/ops_flags.py" ${APP_ENV:+"$APP_ENV"} > "$RUN/ops.out" 2>/dev/null
          rc=$?
          # Then the fixed Console settings (task 7073), also with no value.
          python3 -I "$LIB/ops_console_flags.py" ${CONSOLE_ENV:+"$CONSOLE_ENV" "$OPERATOR_ENV"} >> "$RUN/ops.out" 2>/dev/null
          crc=$?; rc=$(( rc | crc ))
          [ -f "$LIB/ops_console_flags.py" ] || echo "AROH-CONSOLE-FLAGS not installed on this machine" >> "$RUN/ops.out" ;;
      esac
      redact < "$RUN/ops.out" | while IFS= read -r line; do
        printf 'aroh-ops[%s]: %s\n' "$id" "$line" >&4
      done
      printf 'aroh-ops[%s]: AROH-OPS-END rc=%s\n' "$id" "$rc" >&4
      ga aroh-ops/result "$id lines=$(wc -l < "$RUN/ops.out") rc=$rc"
      rm -f "$RUN/ops.out" ;;
    status)
      do_status | redact > "$RUN/status.txt"
      while IFS= read -r line; do printf 'aroh-release[%s]: %s\n' "$id" "$line" >&3; done < "$RUN/status.txt"
      ga aroh-ops/status "$(tail -c 3500 "$RUN/status.txt")"
      rc=0 ;;
    *) rc=2 ;;
  esac
  publish_live
  printf '%s\n' "$id" >> "$STATE/done"
  rm -f "$STATE/current"
  ops "$id" "$cmd" "done" "$rc"
  ga aroh-release/state "$id done $rc"
}

by=agent
# No request while the boot deploy runs: it builds the same folder. startup.sh
# holds $RUN/boot-running while it runs. A runner that died (a kill) leaves
# the mark, so the mark counts only while google_metadata_script_runner lives.
boot_runs() {
  [ -e "$RUN/boot-running" ] && pgrep -f "google_metadata_script_runner.* startup" >/dev/null 2>&1 && return 0
  # On an image that runs the boot script in this unit: a oneshot reads
  # "activating" while it runs, and is-active says no to that.
  case "$(systemctl show -p ActiveState --value google-startup-scripts.service 2>/dev/null)" in
    active|activating) return 0 ;;
  esac
  return 1
}
if boot_runs; then
  ga aroh-release/agent "boot-wait $me $(date +%s)"
  while boot_runs; do sleep 5; done
fi
# A run that the agent did not finish (a stop, a crash) ends as rc 98.
if [ -s "$STATE/current" ]; then
  old="$(cat "$STATE/current")"
  printf '%s\n' "$old" >> "$STATE/done"; rm -f "$STATE/current"
  ga aroh-release/state "$old done 98"
  say "$old: the agent stopped during this run. Read journalctl -u 'aroh-release-*'."
fi
publish_live
ga aroh-release/agent "ready $me $(date +%s)"
say "ready $me"

etag=NONE
while true; do
  hdr="$RUN/agent.hdr"; body="$RUN/agent.req"
  code="$(curl -sS -m 330 -D "$hdr" -o "$body" -w '%{http_code}' -H "$H" \
    "$MD/instance/attributes/aroh-release-request?wait_for_change=true&timeout_sec=300&last_etag=$etag" 2>/dev/null || true)"
  case "$code" in
    200) ;;
    404) etag=NONE; sleep 15; continue ;;
    *) sleep 5; continue ;;
  esac
  etag="$(tr -d '\r' < "$hdr" | sed -nE 's/^[Ee][Tt][Aa][Gg]: *([A-Za-z0-9]+)$/\1/p' | tail -1)"
  [ -n "$etag" ] || etag=NONE
  IFS=$'\t' read -r ok f2 f3 f4 f5 f6 < <(python3 -I "$LIB/release_request.py" "$body" "$MAX_AGE")
  if [ "$ok" = ok ]; then
    grep -qxF -e "$f2" "$STATE/done" && continue
    # At a reboot the agent can start before the boot runner, so check again
    # right before each run, not only at the start (review round 2).
    while boot_runs; do sleep 5; done
    by="$f6"
    run_req "$f2" "$f3" "$f4" "$f5"
    by=agent
    # A release installs a new copy of this file. Restart on it, between runs.
    [ "$(sha256sum "$LIB/ops-agent.sh" 2>/dev/null | cut -c1-12)" = "$me" ] || { say "a new agent is installed. Restarting."; exit 0; }
  elif [ -n "${f3:-}" ] && ! grep -qxF -e "$f3" "$STATE/done"; then
    printf '%s\n' "$f3" >> "$STATE/done"
    ops "$f3" refused "${f2// /_}" 2
    ga aroh-release/state "$f3 done 2"
  fi
done
