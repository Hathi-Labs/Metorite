#!/usr/bin/env bash
# heavy.sh — run one HEAVY job in a slot of the box's test pool (BOX-RES, task 4235).
#
#   bash scripts/home_server/heavy.sh -- <command> [args...]
#
# A heavy job is an R8 suite, `affected_tests.py --run`, a full vitest or tsc,
# a next build, a dev_up start, or a `ci_local.sh` run. Lane rule 19
# (`lanes/lane-rules.md`) requires this wrapper for each one.
#
# What it does:
#   1. It waits for one of HEAVY_SLOTS slots (default 3). A slot is a flock on
#      a file in HEAVY_DIR, so it is shared by every user of the box (dev, ci).
#   2. Holding the slot, it waits while MemAvailable is under HEAVY_MEM_FLOOR_MB
#      (default 4096). So a job never starts into swap on the hard drive.
#   3. It runs the command in the systemd user slice HEAVY_SLICE
#      (metorite-tests.slice: CPUWeight 1000, MemoryLow 8G) with
#      `systemd-run --user --scope`. With no user manager it runs the command
#      as it is, still in its slot.
#   4. It appends one line to HEAVY_LOG (~/lanes/heavy.tsv):
#      <UTC start>\t<user>\t<slot>\t<wait s>\t<run s>\t<rc>\t<cwd>\t<command>
#
# The command never inherits the slot's file descriptor, so a background
# process that it leaves does not hold the slot. The exit code is the
# command's. Fence: tests/unit/test_heavy_sh.py.
set -u

SLOTS="${HEAVY_SLOTS:-3}"
FLOOR_MB="${HEAVY_MEM_FLOOR_MB:-4096}"
DIR="${HEAVY_DIR:-/tmp/metorite-heavy}"
LOG="${HEAVY_LOG:-$HOME/lanes/heavy.tsv}"
MEMINFO="${HEAVY_MEMINFO:-/proc/meminfo}"
POLL="${HEAVY_POLL_S:-3}"
SLICE="${HEAVY_SLICE:-metorite-tests.slice}"
USE_SYSTEMD="${HEAVY_SYSTEMD_RUN:-1}"

[ "${1:-}" = "--" ] && shift
if [ $# -eq 0 ]; then
  echo "usage: heavy.sh -- <command> [args...]" >&2
  exit 2
fi
case "$SLOTS" in ''|*[!0-9]*|0) echo "heavy.sh: HEAVY_SLOTS must be a whole number above 0" >&2; exit 2 ;; esac

# The directory is shared by every user: sticky and world-writable, like /tmp.
mkdir -p "$DIR" 2>/dev/null && chmod 1777 "$DIR" 2>/dev/null
mkdir -p "$(dirname "$LOG")" 2>/dev/null

mem_avail_mb() {
  awk '/^MemAvailable:/ { printf "%d", $2 / 1024; found = 1 } END { if (!found) print 0 }' "$MEMINFO" 2>/dev/null || echo 0
}

# Open a slot file read-only. flock works on a read-only descriptor, and a
# read-only open of another user's file in a sticky directory is allowed
# (an O_CREAT open is not: fs.protected_regular).
open_slot() {
  local f="$DIR/slot.$1"
  [ -e "$f" ] || { : > "$f" && chmod 0644 "$f"; } 2>/dev/null
  exec {fd}<"$f" || return 1
  if flock -n "$fd"; then
    SLOT_FD=$fd
    return 0
  fi
  exec {fd}<&-
  return 1
}

start=$(date +%s)
waiter="$DIR/wait.$(id -un).$$"
: > "$waiter" 2>/dev/null
trap 'rm -f "$waiter"' EXIT
SLOT=""
SLOT_FD=""
told=0
while :; do
  for i in $(seq 1 "$SLOTS"); do
    if open_slot "$i"; then SLOT=$i; break; fi
  done
  [ -n "$SLOT" ] && break
  if [ "$told" = 0 ]; then
    echo "heavy.sh: all $SLOTS slots are busy. Waiting for one." >&2
    told=1
  fi
  sleep "$POLL"
done
told=0
while [ "$(mem_avail_mb)" -lt "$FLOOR_MB" ]; do
  if [ "$told" = 0 ]; then
    echo "heavy.sh: MemAvailable is $(mem_avail_mb) MB, under the floor of $FLOOR_MB MB. Waiting." >&2
    told=1
  fi
  sleep "$POLL"
done
rm -f "$waiter"
began=$(date +%s)
wait_s=$((began - start))

runner=()
# A reachable user manager (it may read "degraded"): run in the tests slice.
if [ "$USE_SYSTEMD" = 1 ] && command -v systemd-run >/dev/null 2>&1 \
   && systemctl --user show-environment >/dev/null 2>&1; then
  runner=(systemd-run --user --scope --quiet --collect "--slice=$SLICE" --)
fi

# The child must not hold the slot: close its descriptor for the command.
"${runner[@]}" "$@" {SLOT_FD}<&-
rc=$?
ended=$(date +%s)

clean() { printf '%s' "$1" | tr '\t\r\n' '   ' | cut -c1-300; }
printf '%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\n' \
  "$(date -u -d "@$start" +%Y-%m-%dT%H:%M:%SZ 2>/dev/null || date -u +%Y-%m-%dT%H:%M:%SZ)" \
  "$(id -un)" "$SLOT" "$wait_s" "$((ended - began))" "$rc" "$(clean "$PWD")" "$(clean "$*")" >> "$LOG" 2>/dev/null
exit "$rc"
