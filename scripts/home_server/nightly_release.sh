#!/usr/bin/env bash
# The release slots, started from the home box (CIV-13 D178, CIV-21 D194).
#
# GitHub started the `30 21 * * *` cron of deploy.yml 3.5 to 5.5 h late,
# night after night (run 41949347780 started at 01:33 UTC). The release
# window of deploy.yml was 21:00 to 02:00 UTC, so a late run often found it
# closed and production did not move. The owner decided on 2026-11-05: the
# box starts the release. On 2026-11-07 the owner moved to three slots a
# day: 05:30, 13:30 and 21:30 UTC (11:00, 19:00 and 03:00 IST).
#
# A user timer on the box (metorite-nightly-release.timer) runs this script
# at each slot. It dispatches deploy.yml on main with nightly=true. A
# nightly dispatch is a nightly run: RELEASE_HOLD and the window hold it, it
# cannot skip the tests, and it does not publish when another nightly run
# shipped in that slot. The crons stay in deploy.yml as the backup. The
# names keep "nightly" from the time of one slot.
#
#   nightly_release.sh run              dispatch, then log the URL of the new run
#   nightly_release.sh backup           dispatch only when the slot has no run yet
#   nightly_release.sh install          install the timer for this user (dev)
#   nightly_release.sh install-backup   install the backup timer on a SECOND box
#
# The backup (task 5669). On 2026-12-22 the home box did not start the 13:30
# slot, and production waited 16 h. So a second, always-on box asks GitHub 10
# and 25 min after each slot. When no slot run started, it starts one. Two
# starts in one slot are safe: deploy.yml never moves production back, and a
# run that finds the slot shipped publishes nothing.
#
# `run` refuses outside 21:00 to 01:00, 05:00 to 09:00 and 13:00 to 17:00
# UTC. The tests take about 20 min in 8 shards (CIV-4d, task 4065), and the windows of deploy.yml close at
# 02:00, 10:00 and 18:00. A late start of the timer (Persistent=true after
# the box was down) must not ship a release outside its slot.
#
# ⚠️ `install` copies this file to ~/.local/lib/metorite. After a change to
# this file, run `install` again, or the timer runs the old copy.
#
# ⚠️ It never prints a token. `gh auth status` writes to /dev/null only.
# Fence: tests/unit/test_nightly_release_box.py.
set -Eeuo pipefail

REPO="Hathi-Labs/Metorite"
UNIT="metorite-nightly-release"
REASON="nightly release (home box)"
# The poll for the new run. Tests make it short.
POLL_SECONDS="${NIGHTLY_POLL_SECONDS:-60}"
POLL_INTERVAL="${NIGHTLY_POLL_INTERVAL:-5}"
# GitHub's clock and the box's clock can differ. A run created up to this
# many seconds before the dispatch still counts as this dispatch's run.
CLOCK_SLACK=120

log() { printf '%s nightly-release: %s\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "$*"; }
die() { log "ERROR: $1" >&2; exit "${2:-1}"; }

clock_guard() {
  local hm h
  hm="$(date -u +%H%M)"
  h=$(( 10#${hm:0:2} ))
  # One range for each slot (CIV-21): 21 to 01, 05 to 09 and 13 to 17.
  if [ "$h" -ge 21 ] || [ "$h" -lt 1 ]; then
    return 0
  fi
  if { [ "$h" -ge 5 ] && [ "$h" -lt 9 ]; } || { [ "$h" -ge 13 ] && [ "$h" -lt 17 ]; }; then
    return 0
  fi
  die "it is ${hm} UTC. The slot release starts only from 21:00 to 01:00, 05:00 to 09:00 or 13:00 to 17:00 UTC, so it did not dispatch. The next slot dispatches. To release now, dispatch deploy.yml without nightly." 3
}

auth_guard() {
  command -v gh >/dev/null 2>&1 || die "gh is not installed. scripts/home_server/setup.sh installs it." 4
  # Never show this output: it can hold a part of the token.
  if ! gh auth status >/dev/null 2>&1; then
    die "gh is not signed in for $(id -un). Run: gh auth login --scopes workflow. Then run this script again." 4
  fi
}

# Print the start of the current slot as Unix time. The clock guard ran, so
# the hour is in the window of one slot. Before the slot starts, exit 3: a run
# that picks its commit before the slot publishes nothing (CIV-30c).
slot_start() {
  local now h day slot
  now="$(date -u +%s)"
  day=$(( now - now % 86400 ))
  h=$(( now % 86400 / 3600 ))
  if [ "$h" -ge 21 ]; then slot=$(( day + 77400 ))
  elif [ "$h" -ge 13 ]; then slot=$(( day + 48600 ))
  elif [ "$h" -ge 5 ]; then slot=$(( day + 19800 ))
  else slot=$(( day - 86400 + 77400 )); fi
  [ "$now" -ge "$slot" ] || die "the slot starts at $(date -u -d "@$slot" +%H:%M) UTC. The backup runs after it, so it did not dispatch." 3
  printf '%s' "$slot"
}

# Print the URL of a slot run that started at or after $1, and its result when
# it ended without success. A slot run is a nightly dispatch or a run of
# GitHub's cron. Print nothing when there is none. Fail when GitHub gives no
# list. A failed or cancelled run counts: a person may have stopped the slot,
# and a red test stays red.
slot_run() {
  gh run list -R "$REPO" --workflow deploy.yml --created ">=$1" --limit 100 \
    --json url,createdAt,displayTitle,event,conclusion \
  | python3 -c '
import json, sys
runs = json.load(sys.stdin)
if not isinstance(runs, list):
    sys.exit(1)
for r in runs:
    nightly = r["event"] == "workflow_dispatch" and "nightly" in str(r.get("displayTitle", ""))
    if str(r["createdAt"]) >= sys.argv[1] and (nightly or r["event"] == "schedule"):
        end = r.get("conclusion") or ""
        print(r["url"] + (f" WARNING: it ended with {end}" if end not in ("", "success") else ""))
        break
' "$1"
}

run_backup() {
  clock_guard
  auth_guard
  local slot since url
  slot="$(slot_start)"
  since="$(date -u -d "@$slot" +%Y-%m-%dT%H:%M:%SZ)"
  if url="$(slot_run "$since" 2>/dev/null)"; then
    if [ -n "$url" ]; then
      log "the slot of ${since} has a run, so the backup does nothing: ${url}"
      return 0
    fi
    log "WARNING: no run started for the slot of ${since}. The first box did not start it. The backup starts it now."
  else
    # A second run costs one test run. A lost slot costs 8 h.
    log "WARNING: GitHub gave no list of runs for the slot of ${since}. The backup starts a run. deploy.yml ships a slot once."
  fi
  REASON="slot backup ($(uname -n))"
  run_release
}

# Print the URL of the newest nightly dispatch created at or after $1.
find_run() {
  gh run list -R "$REPO" --workflow deploy.yml --event workflow_dispatch --limit 20 \
    --json url,createdAt,displayTitle \
  | python3 -c '
import json, sys
since = sys.argv[1]
try:
    runs = json.load(sys.stdin)
except ValueError:
    sys.exit(0)
mine = [r for r in runs if isinstance(r, dict)
        and str(r.get("createdAt", "")) >= since
        and "nightly" in str(r.get("displayTitle", ""))]
mine.sort(key=lambda r: r["createdAt"])
if mine:
    print(mine[-1].get("url", ""))
' "$1"
}

run_release() {
  clock_guard
  auth_guard
  local since url deadline
  # Record the time BEFORE the dispatch, so the poll finds this run and no
  # older one. The slack covers a box clock that runs fast.
  since="$(date -u -d "@$(( $(date -u +%s) - CLOCK_SLACK ))" +%Y-%m-%dT%H:%M:%SZ)"
  log "dispatch deploy.yml on main with nightly=true"
  gh workflow run deploy.yml -R "$REPO" --ref main -f nightly=true -f reason="$REASON" \
    || die "gh workflow run failed. Production does not move in this slot unless GitHub's cron runs in the window." 5
  deadline=$(( SECONDS + POLL_SECONDS ))
  while :; do
    url="$(find_run "$since" || true)"
    if [ -n "$url" ]; then
      log "started: ${url}"
      return 0
    fi
    [ "$SECONDS" -lt "$deadline" ] || break
    sleep "$POLL_INTERVAL"
  done
  die "GitHub took the dispatch, but no nightly run showed in ${POLL_SECONDS} s. Check: gh run list -R ${REPO} --workflow deploy.yml --event workflow_dispatch" 6
}

install_timer() {
  local here dest lib user
  here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
  dest="${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user"
  # A copy, not the checkout: a branch switch in ~/Metorite must not change
  # or remove the script that the timer runs.
  lib="$HOME/.local/lib/metorite"
  user="$(id -un)"
  mkdir -p "$dest" "$lib"
  install -m 0755 "$here/nightly_release.sh" "$lib/nightly_release.sh"
  install -m 0644 "$here/${UNIT}.service" "$here/${UNIT}.timer" "$dest/"
  # Linger keeps the user manager up with nobody signed in. In WSL the
  # Windows task "Metorite WSL keep-alive" (wsl_setup.ps1) keeps the distro up.
  if ! loginctl show-user "$user" -p Linger 2>/dev/null | grep -q '^Linger=yes$'; then
    sudo loginctl enable-linger "$user"
  fi
  systemctl --user daemon-reload
  systemctl --user enable --now "${UNIT}.timer"
  systemctl --user list-timers "${UNIT}.timer" --no-pager
  log "installed. Logs: journalctl --user -u ${UNIT}.service"
}

main() {
  case "${1:-}" in
    run) run_release ;;
    backup) run_backup ;;
    install) install_timer ;;
    install-backup) UNIT="metorite-release-backup"; install_timer ;;
    *) echo "usage: $0 run|backup|install|install-backup" >&2; exit 2 ;;
  esac
}

# Sourcing the file defines the functions and runs none.
if [ "${BASH_SOURCE[0]:-$0}" = "$0" ]; then main "$@"; fi
