#!/usr/bin/env bash
# Metorite on-box health watchdog.
#
# Runs from a systemd timer (acb-health-watchdog.timer). Checks every service
# that has to be up for the app to serve, restarts whatever is down, and
# records a forensic snapshot of network/firewall state on every run.
#
# WHY ON-BOX AND NOT JUST CI: the outages this was written for are ones where
# the VPS is alive but unreachable from the internet. A GitHub Actions health
# check cannot log in to fix that — it is blocked by the very failure it is
# meant to repair. This script keeps working because it never leaves the box.
# The CI workflow (.github/workflows/vps-health.yml) is the external alarm for
# the case this script cannot fix: box healthy locally, still unreachable.
#
# acb-health-watchdog.service runs the ROOT COPY (WS-49 BH-6), never this
# checkout file. Safe to run by hand, as the unit does:
#   sudo BH2_ROLLBACK_SCRIPT=/usr/local/lib/acb/bh2_rollback.sh bash /usr/local/lib/acb/health-watchdog.sh
# Check mode (no restarts):  ... health-watchdog.sh --dry-run

set -uo pipefail

DRY_RUN=0
[ "${1:-}" = "--dry-run" ] && DRY_RUN=1

# WATCHDOG_LOG_DIR exists for tests/unit/test_bh2_strict_check.py. The unit
# sets no such name, so the box always logs to /var/log/acb.
LOG_DIR="${WATCHDOG_LOG_DIR:-/var/log/acb}"
LOG=$LOG_DIR/health-watchdog.log
FORENSICS=$LOG_DIR/net-forensics.log
mkdir -p "$LOG_DIR"

# Gateway hostname as served by Caddy — see deploy/hostinger/caddy/Caddyfile.
# WS-38 S-4: read it from the Caddyfile THIS box serves, so a staging box
# (Caddyfile.staging, api.dev.metorite.com) probes its own host. A probe of a
# host the box does not serve fails every run, and this script would then
# restart Caddy every run. The first `api.` site wins. Without the file, the
# production name stays the default.
watchdog_vhost() {
  awk '/^api\.[A-Za-z0-9.-]+ *\{/ { print $1; exit }' "${1:-/etc/caddy/Caddyfile}" 2>/dev/null
}
CADDY_VHOST="${CADDY_VHOST:-$(watchdog_vhost "${WATCHDOG_CADDYFILE:-/etc/caddy/Caddyfile}")}"
CADDY_VHOST="${CADDY_VHOST:-api.metorite.com}"

ts() { date -u '+%Y-%m-%dT%H:%M:%SZ'; }
log() { echo "$(ts) $*" | tee -a "$LOG"; }

ACTIONS=0
FAILED=0

# ── Startup grace (H-13c) ─────────────────────────────────────────────────
#
# ⚠️ WITHOUT THIS THE WATCHDOG IS A KILL LOOP, and it was one on the box.
#
# The gateway cold-starts in roughly 90–105 seconds — awaited warm-clone
# timeouts, not a hang. The watchdog probes far sooner, gets no answer because
# the service is still starting, restarts it, and the clock goes back to zero.
# The next run does the same. The service never reaches "startup complete", and
# every restart looks like the watchdog working.
#
# So a unit that only RECENTLY entered its current state is left alone. 180s is
# comfortably past the observed cold start with room for a slow boot; below
# ~120s the loop can still close.
#
# This lived only on the box until 2026-08-31, which meant every git-reset
# deploy re-armed the loop until somebody noticed and re-patched by hand.
GRACE_SECONDS="${WATCHDOG_GRACE_SECONDS:-180}"

# Seconds since a unit last entered the active state. Prints a huge number when
# systemd has no timestamp for it (never started, or the property is empty), so
# an unparseable answer NEVER reads as "just started" and never suppresses a
# restart that is genuinely needed. Failing towards acting is the safe
# direction for a watchdog.
unit_age_seconds() {
  local stamp epoch
  stamp="$(systemctl show -p ActiveEnterTimestamp --value "$1" 2>/dev/null || true)"
  [ -z "$stamp" ] && { echo 999999; return; }
  epoch="$(date -d "$stamp" +%s 2>/dev/null || true)"
  [ -z "$epoch" ] && { echo 999999; return; }
  echo $(( $(date +%s) - epoch ))
}

# True while a unit is inside its startup grace.
starting_up() {
  local age
  age="$(unit_age_seconds "$1")"
  [ "$age" -lt "$GRACE_SECONDS" ]
}

# ── Task 5675: memory pressure and the memory alert ───────────────────────
#
# On 2026-12 acb-customer-console grew to 5.8 GB on a 7.9 GB box with no swap.
# The gateway then stopped answering its probe, and the probe below restarted
# the GATEWAY (986 MB). The unit that held the memory ran on. So this block
# runs FIRST, and it acts on the unit that holds the memory.
#
# 1. ALERT. A line with the tag MEM_ALERT_TAG, in this log and in journald:
#      journalctl -t acb-mem-alert
#    It goes out for each acb-* unit that:
#    a. holds MEM_ALERT_PCT % of RAM or more;
#    b. holds MEM_LIMIT_ALERT_PCT % or more of its own finite MemoryMax. The
#       capped Console (2G, about 25 % of RAM) can never reach (a);
#    c. lost a process to an OOM kill: Result=oom-kill, or the line
#       "Failed with result 'oom-kill'", or "A process of this unit has been
#       killed by the OOM killer", in its
#       journal since the last tick (MEM_OOM_WINDOW). Restart=always resets
#       Result at the next start, so the journal line is what sees a kill that
#       systemd already repaired. The gateway has OOMPolicy=continue (task
#       6040), so a kill there never gives Result=oom-kill: only the second
#       line tells it.
#    The alert never restarts anything.
# 2. RESTART. Only under pressure: MemAvailable is under MEM_PRESSURE_PCT % of
#    MemTotal. Then the acb-* unit with the largest MemoryCurrent restarts, and
#    the log names the unit and its MemoryCurrent. A box with no pressure gets
#    no restart. A largest unit under MEM_RESTART_MIN_PCT % of RAM gets no
#    restart either: the memory is elsewhere (Docker, an agent session), and a
#    restart would only cut its users. A unit inside its startup grace waits.
#    Task 6076: one low reading is not enough. The children of a scan read
#    (OCR, 28 s at most) count in the cgroup of acb-gateway, and they make
#    a short dip. The alert goes out at the first reading. Then the watchdog
#    waits MEM_RECHECK_SECONDS (35, past the 28 s) and reads MemAvailable
#    again. It restarts only when both readings are under the floor. The
#    service has TimeoutStartSec=600 and the timer runs every 10 min, so the
#    35 s fits in both.
#
# The probes below keep their gateway behaviour. A unit that this block
# restarted is inside its grace for them.
# Fence: tests/unit/test_bh2_strict_check.py (the task 5675 section).
MEMINFO="${WATCHDOG_MEMINFO:-/proc/meminfo}"
MEM_PRESSURE_PCT="${WATCHDOG_MEM_PRESSURE_PCT:-10}"
MEM_ALERT_PCT="${WATCHDOG_MEM_ALERT_PCT:-60}"
MEM_RESTART_MIN_PCT="${WATCHDOG_MEM_RESTART_MIN_PCT:-20}"
MEM_LIMIT_ALERT_PCT="${WATCHDOG_MEM_LIMIT_ALERT_PCT:-80}"
# The same span as the timer (acb-health-watchdog.timer, OnUnitActiveSec=10min).
# A longer window overlaps the last tick, and one kill then alerts twice. The
# timer's AccuracySec=30s can leave a gap of a few seconds. A kill in that gap
# still shows as Result=oom-kill until the unit starts again.
MEM_OOM_WINDOW="${WATCHDOG_MEM_OOM_WINDOW:-10min}"
MEM_ALERT_TAG="acb-mem-alert"
# Task 6076: the wait between the two readings. It must stay above the 28 s
# that a scan read (OCR) can run.
MEM_RECHECK_SECONDS="${WATCHDOG_MEM_RECHECK_SECONDS:-35}"

# One field of /proc/meminfo, in kB. Empty when the file or the field is not
# there.
meminfo_kb() {
  awk -v k="$1:" '$1 == k { print $2; exit }' "$MEMINFO" 2>/dev/null
}

# The acb-* service units that systemd knows, in any state, so that a unit
# that an OOM kill stopped is on the list too. A unit that does not run has no
# MemoryCurrent, so it is never a restart candidate. The watchdog itself is
# not on the list.
acb_units() {
  systemctl list-units --type=service --all --plain --no-legend 'acb-*' 2>/dev/null \
    | awk '$1 ~ /^acb-.*\.service$/ && $1 != "acb-health-watchdog.service" { print $1 }'
}

# MemoryCurrent of a unit in bytes. 0 when systemd has no number: an empty
# value, "[not set]", or the max uint64 that means "no accounting".
unit_memory_bytes() {
  local v
  v="$(systemctl show "$1" -p MemoryCurrent --value 2>/dev/null || true)"
  case "$v" in
    ''|*[!0-9]*|18446744073709551615) echo 0 ;;
    *) echo "$v" ;;
  esac
}

# MemoryMax of a unit in bytes. 0 when there is no finite limit: "infinity",
# an empty value, or the max uint64.
unit_memory_max_bytes() {
  local v
  v="$(systemctl show "$1" -p MemoryMax --value 2>/dev/null || true)"
  case "$v" in
    ''|*[!0-9]*|18446744073709551615) echo 0 ;;
    *) echo "$v" ;;
  esac
}

# True when the unit lost a process to an OOM kill.
unit_was_oom_killed() {
  local result
  result="$(systemctl show "$1" -p Result --value 2>/dev/null || true)"
  [ "$result" = "oom-kill" ] && return 0
  # Read the whole journal into a variable first, then match with no pipe.
  # `journalctl | grep -q` under pipefail returns 141 when grep stops early
  # and journalctl gets SIGPIPE, so a busy unit read as "no OOM kill".
  local out
  out="$(journalctl -u "$1" --since "-$MEM_OOM_WINDOW" --no-pager -o cat 2>/dev/null || true)"
  case "$out" in
    *"Failed with result 'oom-kill'"*|*"A process of this unit has been killed by the OOM killer"*) return 0 ;;
  esac
  return 1
}

# A line in this log, and the same line in journald under MEM_ALERT_TAG.
mem_log() {
  log "$*"
  logger -t "$MEM_ALERT_TAG" -p daemon.warning -- "$*" 2>/dev/null || true
}

memory_watch() {
  local total avail unit bytes pct max top="" top_bytes=0 top_pct avail_pct
  total="$(meminfo_kb MemTotal)"
  avail="$(meminfo_kb MemAvailable)"
  case "$total" in
    ''|*[!0-9]*|0) log "WARN    memory: no MemTotal in $MEMINFO, so no memory check"; return 0 ;;
  esac
  for unit in $(acb_units); do
    if unit_was_oom_killed "$unit"; then
      mem_log "MEMALERT unit=$unit lost a process to an OOM kill (in the last $MEM_OOM_WINDOW, or Result=oom-kill)"
    fi
    bytes="$(unit_memory_bytes "$unit")"
    [ "$bytes" -gt 0 ] || continue
    pct=$(( bytes / 1024 * 100 / total ))
    if [ "$pct" -ge "$MEM_ALERT_PCT" ]; then
      mem_log "MEMALERT unit=$unit MemoryCurrent=$bytes ($(( bytes / 1048576 )) MiB) is ${pct}% of RAM, limit ${MEM_ALERT_PCT}%"
    fi
    max="$(unit_memory_max_bytes "$unit")"
    if [ "$max" -gt 0 ] && [ $(( bytes * 100 / max )) -ge "$MEM_LIMIT_ALERT_PCT" ]; then
      mem_log "MEMALERT unit=$unit MemoryCurrent=$bytes ($(( bytes / 1048576 )) MiB) is $(( bytes * 100 / max ))% of its MemoryMax=$max, limit ${MEM_LIMIT_ALERT_PCT}%"
    fi
    if [ "$bytes" -gt "$top_bytes" ]; then
      top="$unit"
      top_bytes="$bytes"
    fi
  done
  case "$avail" in
    ''|*[!0-9]*) log "WARN    memory: no MemAvailable in $MEMINFO, so no pressure check"; return 0 ;;
  esac
  avail_pct=$(( avail * 100 / total ))
  if [ "$avail_pct" -ge "$MEM_PRESSURE_PCT" ]; then
    log "OK      memory available ${avail_pct}% ($(( avail / 1024 )) MiB of $(( total / 1024 )) MiB)"
    return 0
  fi
  mem_log "PRESSURE memory available ${avail_pct}% ($(( avail / 1024 )) MiB of $(( total / 1024 )) MiB), floor ${MEM_PRESSURE_PCT}%"
  # Task 6076: read again after the wait. A dry run restarts nothing, so it
  # skips the wait and shows what the first reading says.
  if [ "$DRY_RUN" != "1" ]; then
    sleep "$MEM_RECHECK_SECONDS"
    avail="$(meminfo_kb MemAvailable)"
    case "$avail" in
      ''|*[!0-9]*) log "WARN    memory: no MemAvailable at the second reading. No restart"; return 0 ;;
    esac
    avail_pct=$(( avail * 100 / total ))
    if [ "$avail_pct" -ge "$MEM_PRESSURE_PCT" ]; then
      log "OK      memory pressure was short: available ${avail_pct}% after ${MEM_RECHECK_SECONDS}s. No restart"
      return 0
    fi
    log "PRESSURE memory still available ${avail_pct}% after ${MEM_RECHECK_SECONDS}s, so the pressure stays"
  fi
  if [ -z "$top" ]; then
    mem_log "WARN    memory pressure, and no acb-* unit reports a MemoryCurrent. No restart"
    return 0
  fi
  top_pct=$(( top_bytes / 1024 * 100 / total ))
  if [ "$top_pct" -lt "$MEM_RESTART_MIN_PCT" ]; then
    mem_log "WARN    memory pressure, but the largest acb-* unit $top holds only ${top_pct}% (MemoryCurrent=$top_bytes), under ${MEM_RESTART_MIN_PCT}%. No restart"
    return 0
  fi
  if starting_up "$top"; then
    log "WAIT    memory pressure, but $top started $(unit_age_seconds "$top")s ago (grace ${GRACE_SECONDS}s)"
    return 0
  fi
  if [ "$DRY_RUN" = "1" ]; then
    log "DRYRUN  would restart $top for memory, MemoryCurrent=$top_bytes ($(( top_bytes / 1048576 )) MiB, ${top_pct}% of RAM)"
    return 0
  fi
  mem_log "ACTION  memory pressure: restarting $top, MemoryCurrent=$top_bytes ($(( top_bytes / 1048576 )) MiB, ${top_pct}% of RAM)"
  if systemctl restart "$top"; then
    ACTIONS=$((ACTIONS+1))
  else
    log "FAIL    could not restart $top"
    FAILED=$((FAILED+1))
  fi
  return 0
}

memory_watch

# ── Units that must be running ────────────────────────────────────────────
# acb.service is the docker compose stack (postgres/redis). The gateway
# Requires= it, so if it is down the gateway cannot come up — check it first
# and in this order.
UNITS="acb.service acb-gateway acb-workbench caddy"

for unit in $UNITS; do
  if systemctl is-active --quiet "$unit"; then
    log "OK      unit $unit active"
    continue
  fi
  state="$(systemctl is-active "$unit" 2>&1)"
  # `is-active --quiet` fails for `activating` too, so a unit part-way through
  # its own startup reads as DOWN here. Restarting it is the same kill loop the
  # HTTP grace prevents, one level up: systemd is already doing the thing we
  # would be asking it to do.
  if [ "$state" = "activating" ]; then
    log "WAIT    unit $unit is activating, leaving it alone"
    continue
  fi
  log "DOWN    unit $unit is $state"
  if [ "$DRY_RUN" = "1" ]; then
    log "DRYRUN  would restart $unit"
    continue
  fi
  log "ACTION  restarting $unit"
  systemctl restart "$unit" && ACTIONS=$((ACTIONS+1)) || true
  sleep 5
  if systemctl is-active --quiet "$unit"; then
    log "FIXED   $unit is active again"
  else
    log "FAIL    $unit STILL not active after restart"
    FAILED=$((FAILED+1))
    journalctl -u "$unit" --no-pager -n 30 >>"$LOG" 2>&1 || true
  fi
done

# Units are not enough: a unit can be "active" while the process inside is
# wedged and answering nothing. Probe the actual listeners.
#   gateway   127.0.0.1:8080/health   (FastAPI)
#   workbench 127.0.0.1:3001          (Next.js — any HTTP status means alive)
#   caddy     127.0.0.1:443           (TLS front door for both hostnames)
# A response counts ONLY if curl reported a real 3-digit HTTP status. Testing
# `!= 000` is not enough: a failed probe can yield an empty or repeated value
# (we observed "000000"), which would sail through and report a false OK — a
# watchdog that lies is worse than no watchdog.
http_ok() { case "$1" in [1-5][0-9][0-9]) return 0 ;; *) return 1 ;; esac; }

probe_http() {
  # $1 unit, $2 url, $3 human label, $4... extra curl args (e.g. --resolve)
  local unit="$1" url="$2" label="$3" code
  shift 3
  code="$(curl -s -k -o /dev/null -m 15 -w '%{http_code}' "$@" "$url" 2>/dev/null || echo 000)"
  if http_ok "$code"; then
    log "OK      $label responding (HTTP $code)"
    return 0
  fi
  # ⚠️ The kill loop lived HERE, not in the unit check above. A cold-starting
  # gateway is `active` to systemd long before it answers /health, so the unit
  # loop passes and this probe is what used to restart it — every run, forever.
  if starting_up "$unit"; then
    log "WAIT    $label not up yet, $unit started $(unit_age_seconds "$unit")s ago (grace ${GRACE_SECONDS}s)"
    return 0
  fi
  log "DOWN    $label not responding at $url"
  if [ "$DRY_RUN" = "1" ]; then
    log "DRYRUN  would restart $unit"
    return 1
  fi
  log "ACTION  restarting $unit (unresponsive listener)"
  systemctl restart "$unit" && ACTIONS=$((ACTIONS+1)) || true
  sleep 8
  code="$(curl -s -k -o /dev/null -m 15 -w '%{http_code}' "$@" "$url" 2>/dev/null || echo 000)"
  if http_ok "$code"; then
    log "FIXED   $label responding again (HTTP $code)"
  else
    log "FAIL    $label STILL not responding after restart"
    FAILED=$((FAILED+1))
    journalctl -u "$unit" --no-pager -n 30 >>"$LOG" 2>&1 || true
  fi
}

probe_http acb-gateway   http://127.0.0.1:8080/health "gateway"
probe_http acb-workbench http://127.0.0.1:3001/       "workbench"
# Caddy must be probed through a hostname it actually serves. A bare
# https://127.0.0.1/ matches no site block in the Caddyfile, so it fails even
# when Caddy is perfectly healthy. --resolve keeps the request local (no DNS,
# no round trip to the public internet) while presenting the right SNI+Host.
#
# 🔴 H-60: the path is one CADDY answers itself, never the gateway. The api
# vhost answers `/internal/*` with 404 from its `@internal` matcher. It used to
# probe `/health`, which Caddy proxies to the gateway. With `lb_try_duration
# 30s`, a cold gateway makes Caddy hold that request past the 15 s curl bound.
# The probe then reads 000 and restarts a healthy Caddy, and that cuts every
# open connection. Fence: test_deploy_serialize.py, the H-60 section.
probe_http caddy "https://${CADDY_VHOST}/internal/watchdog-probe" "caddy TLS" \
  --resolve "${CADDY_VHOST}:443:127.0.0.1"

# ── WS-49 BH-2: a rollback of the gateway sandbox is a WARN on each tick ──
# Spec: project-docs/specs/box_hardening.md §5 BH-2 item 6 (B3).
#
# `scripts/bh2_rollback.sh on` turns the sandbox of acb-gateway off for 72 h.
# A rollback must not become the state, so this tick says so every 10 min.
# The status exit codes are the contract of that script:
#   0  on and valid       -> WARN BH-2 rolled back
#   1  off                -> nothing
#   else (expired, half there, unreadable) -> WARN BH-2 rollback is not valid.
#      An expired 90-bh2-off.conf still keeps the sandbox off until `off`.
# The WARN never counts as a failure, and it never changes the exit code.
# `status` takes no deploy lock, so a tick never waits on a deploy.
# Fence: tests/unit/test_bh2_strict_check.py (the watchdog section).
BH2_ROLLBACK="${BH2_ROLLBACK_SCRIPT:-$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)/scripts/bh2_rollback.sh}"

bh2_rollback_warn() {
  local out rc=0 line
  if [ ! -f "$BH2_ROLLBACK" ]; then
    log "WARN BH-2 rollback is not valid: $BH2_ROLLBACK is missing, so the state is unknown"
    return 0
  fi
  out="$(bash "$BH2_ROLLBACK" status 2>&1)" || rc=$?
  case "$rc" in
    0)
      line="$(printf '%s\n' "$out" | grep -m1 '^WARN BH-2 rolled back' || true)"
      log "${line:-WARN BH-2 rolled back}" ;;
    1) ;;
    *)
      log "WARN BH-2 rollback is not valid (status $rc): $(printf '%s\n' "$out" | head -n 1)" ;;
  esac
  return 0
}

bh2_rollback_warn

# ── Forensic snapshot ─────────────────────────────────────────────────────
# The recurring failure is "box alive, internet cannot reach it". That leaves
# no trace once it clears, so capture the state that would explain it EVERY
# run. When the next outage happens this log is the evidence.
{
  echo "───────── $(ts) ─────────"
  echo "## uptime";           uptime
  echo "## listeners";        ss -lntp 2>/dev/null | head -30
  echo "## default route";    ip route show default
  echo "## ufw";              ufw status verbose 2>/dev/null | head -30 || echo "(ufw absent)"
  echo "## iptables INPUT";   iptables -S INPUT 2>/dev/null | head -40 || echo "(iptables unreadable)"
  echo "## iptables policy";  iptables -L -n 2>/dev/null | head -15 || true
  echo "## fail2ban";         fail2ban-client status 2>/dev/null || echo "(fail2ban absent)"
  echo "## banned IPs";       fail2ban-client status sshd 2>/dev/null || true
  echo "## egress check";     curl -s -o /dev/null -m 10 -w 'api.github.com -> %{http_code}\n' https://api.github.com || echo "egress FAILED"
  echo "## recent kernel net/oom";
  dmesg 2>/dev/null | grep -iE 'oom|killed process|net|eth0|link' | tail -15 || true
} >>"$FORENSICS" 2>&1

# Keep the logs from growing without bound.
for f in "$LOG" "$FORENSICS"; do
  if [ -f "$f" ] && [ "$(stat -c %s "$f" 2>/dev/null || echo 0)" -gt 5242880 ]; then
    tail -c 2097152 "$f" > "$f.tmp" && mv "$f.tmp" "$f"
    log "rotated $f"
  fi
done

log "SUMMARY restarts=$ACTIONS still_failing=$FAILED"
# Non-zero only when something is still broken after we tried to fix it, so a
# successful self-heal does not spam the systemd unit as failed.
[ "$FAILED" -eq 0 ]
