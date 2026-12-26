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
#   0. A heavy.sh that runs inside another heavy.sh runs its command at once. Its
#      parent holds a slot already, and a wait for a second one can wait for itself.
#   1. It waits for one of HEAVY_SLOTS slots (default 3). A slot is a flock on
#      a file in HEAVY_DIR, so it is shared by every user of the box (dev, ci).
#      The jobs of one user get the slots in the order that they came (task 6827). A slot
#      that stays free for 10 looks goes to any job, so a stuck first job stops nobody.
#      A job that waits for its turn says so after 10 s.
#   2. Holding the slot, it waits while the free memory is under HEAVY_MEM_FLOOR_MB
#      (default 4096). So a job never starts into swap on the hard drive.
#      Free memory is the lower of MemAvailable and the room under the cgroup
#      limit of this user (task 6664). On aroh-dev-1 all lanes of one user share
#      a limit of 28 GB. The box had 20 GB free while the kernel killed their jobs
#      at that limit. Room counts the page cache and the slab that the kernel can
#      reclaim.
#      With such a limit the defaults are 2 slots and a floor of 6144 MB, the
#      heap that premerge gives to tsc (less under a limit below 24 GB). With no limit nothing changes.
#      A third job runs beside two others only while HEAVY_EXTRA_ROOM_MB (14336) are free
#      (task 6889). On 2026-12-26 13 jobs waited for hours. One merge check held 5.2 GB at
#      most, and the other programs of the user 12.6 GB at most. With 14 GB free, two jobs
#      at 1 GB each and a new one can all grow to that peak and stay under 28 GB.
#      HEAVY_SLOTS sets a fixed count, with no such job.
#   3. It runs the command in the systemd user slice HEAVY_SLICE
#      (metorite-tests.slice: CPUWeight 1000, MemoryLow 8G) with
#      `systemd-run --user --scope`. With no user manager at the end of the wait it
#      runs the command as it is, still in its slot.
#      While it waits, it says so at the start and then every 5 minutes.
#   4. It appends one line to HEAVY_LOG (~/lanes/heavy.tsv):
#      <UTC start>\t<user>\t<slot>\t<wait s>\t<run s>\t<rc>\t<cwd>\t<command>
#
# The command never inherits the slot's file descriptor, so a background
# process that it leaves does not hold the slot. A TERM, INT or HUP goes on to the
# command as TERM, and heavy.sh ends (and frees the slot) only when the command has ended.
# premerge.sh puts the worktree back in that time. The exit code is the
# command's. Fence: tests/unit/test_heavy_sh.py.
set -u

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

# Is a heavy.sh above this one? Read the command lines of the ancestors and not a
# variable: a heavy.sh from before task 6664 sets no variable, and a variable
# stays in the environment after the slot is free. An ancestor counts only when it is a
# shell whose SCRIPT is heavy.sh. `timeout 60 bash heavy.sh -- x` is the parent of this
# very run, names it too, and holds no slot. `bash -c "..."` has no script.
in_a_slot() {
  local p=$PPID argv i
  while [ "${p:-0}" -gt 1 ] 2>/dev/null; do
    argv=()
    mapfile -d '' -t argv 2>/dev/null < "/proc/$p/cmdline"
    case "${argv[0]:-}" in
      bash|*/bash|sh|*/sh)
        i=1
        while :; do
          case "${argv[i]:-}" in
            --rcfile|--init-file) i=$((i + 2)) ;;
            --*) i=$((i + 1)) ;;
            -*c*) break ;;
            [-+]*[oO]*) i=$((i + 2)) ;;
            [-+]?*) i=$((i + 1)) ;;
            *) break ;;
          esac
        done
        case "${argv[i]:-}" in heavy.sh|*/heavy.sh) return 0 ;; esac ;;
    esac
    p="$(awk '/^PPid:/ { print $2 }' "/proc/$p/status" 2>/dev/null)"
  done
  return 1
}
# HEAVY_NESTED=0 is for the fence only: its cases run inside a heavy.sh on the box.
if [ "${HEAVY_NESTED:-1}" != 0 ] && in_a_slot; then
  exec "$@"
fi

# HEAVY_CGROUP_ROOT and HEAVY_CGROUP_PATH: a test.
CG_ROOT="${HEAVY_CGROUP_ROOT:-/sys/fs/cgroup}"
# pick_runner: sets runner, and CG_PATH, the cgroup that the job will run under. With
# systemd-run it is the user manager and not the cgroup of this shell. It runs again at
# the end of the wait: on 2026-12-25 the kernel killed the user manager, and each job
# that waited then ended with exit 1 and no run (task 6806).
pick_runner() {
  local uid
  runner=()
  # A reachable user manager (it may read "degraded"): run in the tests slice.
  # --foreground: without it, Ctrl-C does not reach a check that hangs.
  # gnutimeout: Ubuntu 26.04 has another `timeout` (uutils 0.10), which swallows Ctrl-C. Then
  # heavy.sh went on and ran the job that a person had stopped (task 6877).
  if [ "$USE_SYSTEMD" = 1 ] && command -v systemd-run >/dev/null 2>&1 \
     && "$(command -v gnutimeout || echo timeout)" --foreground 10 systemctl --user show-environment >/dev/null 2>&1; then
    runner=(systemd-run --user --scope --quiet --collect "--slice=$SLICE" --)
  fi
  CG_PATH="${HEAVY_CGROUP_PATH:-}"
  [ -z "$CG_PATH" ] || return 0
  uid="$(id -u)"
  [ "${#runner[@]}" -gt 0 ] && CG_PATH="/user.slice/user-$uid.slice/user@$uid.service"
  [ -n "$CG_PATH" ] && [ -d "$CG_ROOT$CG_PATH" ] \
    || CG_PATH="$(sed -n 's/^0:://p' /proc/self/cgroup 2>/dev/null | head -1)"
}
pick_runner
had_manager=${#runner[@]}

# cgroup_room: sets ROOM_MB, the least room in MB under a memory.max from CG_PATH up to
# the root, and LIMIT_MB, the lowest memory.max. Both stay empty when no level has a limit
# (or the box has no cgroup v2). In a container the root of the tree holds the limit.
cgroup_room() {
  local at="${CG_PATH%/}" max cur cache key val room
  ROOM_MB=""; LIMIT_MB=""
  while :; do
    max="$(cat "$CG_ROOT$at/memory.max" 2>/dev/null)"
    cur="$(cat "$CG_ROOT$at/memory.current" 2>/dev/null)"
    case "${max:-x}${cur:-x}" in
      *[!0-9]*) ;;
      *)
        # The kernel can take back the page cache and the reclaimable slab.
        # MemAvailable counts both too.
        cache=0
        while read -r key val; do
          case "$key" in active_file|inactive_file|slab_reclaimable) cache=$((cache + val)) ;; esac
        done 2>/dev/null < "$CG_ROOT$at/memory.stat"
        room=$(( (max - cur + cache) / 1048576 ))
        [ "$room" -lt 0 ] && room=0
        if [ -z "$ROOM_MB" ] || [ "$room" -lt "$ROOM_MB" ]; then ROOM_MB=$room; fi
        max=$((max / 1048576))
        if [ -z "$LIMIT_MB" ] || [ "$max" -lt "$LIMIT_MB" ]; then LIMIT_MB=$max; fi ;;
    esac
    [ -n "$at" ] || break
    at="${at%/*}"
  done
}

# set_floor: sets FLOOR_MB from LIMIT_MB. pick_runner can change the limit during the wait.
set_floor() {
  FLOOR_MB="${HEAVY_MEM_FLOOR_MB:-4096}"
  [ -n "$LIMIT_MB" ] || return 0
  # A small limit (a 6 GB container) can never show 6 GB of room. The default floor is then
  # a quarter of the limit, and no floor is over half of it: a wait must be able to end.
  FLOOR_MB=$((LIMIT_MB / 4)); [ "$FLOOR_MB" -gt 6144 ] && FLOOR_MB=6144
  FLOOR_MB="${HEAVY_MEM_FLOOR_MB:-$FLOOR_MB}"
  [ "$FLOOR_MB" -gt $((LIMIT_MB / 2)) ] && FLOOR_MB=$((LIMIT_MB / 2))
  return 0
}

cgroup_room
SLOTS="${HEAVY_SLOTS:-3}"
# The jobs that need no extra room. All of them, but for a third one under a memory limit.
BASE_SLOTS="${HEAVY_SLOTS:-$([ -n "$LIMIT_MB" ] && echo 2 || echo 3)}"
EXTRA_ROOM_MB="${HEAVY_EXTRA_ROOM_MB:-14336}"
case "$SLOTS" in ''|*[!0-9]*|0) echo "heavy.sh: HEAVY_SLOTS must be a whole number above 0" >&2; exit 2 ;; esac
case "$EXTRA_ROOM_MB" in ''|*[!0-9]*) echo "heavy.sh: HEAVY_EXTRA_ROOM_MB must be a whole number" >&2; exit 2 ;; esac

# The directory is shared by every user: sticky and world-writable, like /tmp.
mkdir -p "$DIR" 2>/dev/null && chmod 1777 "$DIR" 2>/dev/null
mkdir -p "$(dirname "$LOG")" 2>/dev/null

mem_avail_mb() {
  awk '/^MemAvailable:/ { printf "%d", $2 / 1024; found = 1 } END { if (!found) print 0 }' "$MEMINFO" 2>/dev/null || echo 0
}

# free_mem: sets FREE_MB, the lower of MemAvailable and the cgroup room, and FREE_SRC.
free_mem() {
  FREE_MB="$(mem_avail_mb)"; FREE_SRC="MemAvailable"
  cgroup_room
  if [ -n "$ROOM_MB" ] && [ "$ROOM_MB" -lt "$FREE_MB" ]; then
    FREE_MB=$ROOM_MB; FREE_SRC="the room under the memory limit of this user"
  fi
}

# tell <words>: print at the first call of a wait, and then every 5 minutes.
told=""
tell() {
  if [ -z "$told" ] || [ $((SECONDS - told)) -ge 300 ]; then
    echo "heavy.sh: $*" >&2
    told=$SECONDS
  fi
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

# my_turn: no job of this user came earlier and still waits.
# AHEAD is the pid of one that does. Only one user counts, because
# another user can have another slot count, and then a slot that is free for this job is
# none for that one. A wait file with text holds a slot already and waits for memory. A file
# of a process that is gone, that is stopped (T), or that is no heavy.sh counts for nothing.
my_turn() {
  local f p stat
  for f in "$DIR/wait.$(id -un)."*; do
    { [ "$f" -ot "$waiter" ] && [ ! -s "$f" ]; } || continue
    p="${f##*.}"
    kill -0 "$p" 2>/dev/null || { rm -f "$f" 2>/dev/null; continue; }
    if [ -r "/proc/$p/stat" ]; then
      tr '\0' ' ' 2>/dev/null < "/proc/$p/cmdline" | grep -q 'heavy\.sh' || continue
      stat="$(cat "/proc/$p/stat" 2>/dev/null)"
      case "${stat##*) }" in [TtZX]*|'') continue ;; esac
    fi
    AHEAD=$p
    return 1
  done
  return 0
}
# take_slot: sets SLOT when a slot is free, and OPEN, the number of jobs that may run now.
# With little room it counts the BUSY slots, because the third slot can be busy while the
# first one gets free, and a job there is a third job too.
take_slot() {
  local i mine="" mine_fd="" busy=0
  OPEN=$SLOTS
  if [ "$SLOTS" -gt "$BASE_SLOTS" ]; then
    free_mem
    [ "$FREE_MB" -ge "$EXTRA_ROOM_MB" ] || OPEN=$BASE_SLOTS
  fi
  for i in $(seq 1 "$SLOTS"); do
    if ! open_slot "$i"; then
      busy=$((busy + 1))
    elif [ -n "$mine" ]; then
      exec {SLOT_FD}<&-
    else
      mine=$i; mine_fd=$SLOT_FD
      [ "$OPEN" -lt "$SLOTS" ] || break
    fi
  done
  SLOT_FD=$mine_fd
  [ -n "$mine" ] || return 1
  if [ "$busy" -ge "$OPEN" ]; then
    exec {SLOT_FD}<&-
    return 1
  fi
  SLOT=$mine
}

start=$(date +%s)
waiter="$DIR/wait.$(id -un).$$"
: > "$waiter" 2>/dev/null
trap 'rm -f "$waiter"' EXIT
SLOT=""
SLOT_FD=""
unused=0
while :; do
  if my_turn; then
    take_slot && break
    tell "all $OPEN slots are busy. Waiting for one."
  else
    if take_slot; then
      unused=$((unused + 1))
      [ "$unused" -ge 10 ] && break
      exec {SLOT_FD}<&-
      SLOT=""
    else
      unused=0
    fi
    # Jobs that start together need no message.
    [ $(($(date +%s) - start)) -lt 10 ] || tell "an earlier job (pid $AHEAD) waits for a slot too. Waiting for my turn."
  fi
  sleep "$POLL"
done
{ echo "$SLOT" > "$waiter"; } 2>/dev/null
told=""
while pick_runner; free_mem; set_floor; [ "$FREE_MB" -lt "$FLOOR_MB" ]; do
  tell "$FREE_SRC is $FREE_MB MB, under the floor of $FLOOR_MB MB. Waiting."
  sleep "$POLL"
done
rm -f "$waiter"
[ "$had_manager" = 0 ] || [ "${#runner[@]}" -gt 0 ] \
  || echo "heavy.sh: the systemd manager of this user answered before the wait and does not answer now. The command runs with no slice." >&2
began=$(date +%s)
wait_s=$((began - start))

# The child must not hold the slot: close its descriptor for the command.
# It runs beside this shell, because bash runs a trap only when a command in front ends.
# `<&0` keeps the stdin, which bash takes from a background command.
# bash also makes such a command ignore INT and QUIT, and each process below it inherits
# that. `env --default-signal` (GNU coreutils 8.31) undoes it, so Ctrl-C works as before.
# A full memory limit must kill a test first. On 2026-12-24 the kernel took the systemd
# manager of the user, and the lane keeper with it (task 6763). To raise the score needs no
# root, and each process below the command inherits it. A higher score of the caller stays.
# tests/conftest.py gives 500 to a pytest run outside this queue, which it knows by the
# missing HEAVY_JOB. So the kernel takes that run before a job that waited for its slot.
OOM_ADJ="${HEAVY_OOM_ADJ:-300}"
oom_first() {
  local now
  read -r now 2>/dev/null < /proc/self/oom_score_adj || return 0
  { [ "$now" -ge "$OOM_ADJ" ] || echo "$OOM_ADJ" > /proc/self/oom_score_adj; } 2>/dev/null || true
}
signals=()
env --default-signal=INT,QUIT true 2>/dev/null && signals=(env "--default-signal=INT,QUIT")
# The short sleep: an outer `timeout` signals the whole group, so the command often has the
# signal already. A second one at once can cut its own EXIT trap short.
stopped=0
trap 'stopped=1; sleep 0.3; [ -z "${child:-}" ] || kill -TERM "$child" 2>/dev/null' TERM INT HUP
(oom_first; export HEAVY_JOB=1; exec "${signals[@]}" "${runner[@]}" "$@") {SLOT_FD}<&- <&0 &
child=$!
[ "$stopped" = 0 ] || kill -TERM "$child" 2>/dev/null  # a signal before the line above
wait "$child"; rc=$?
# After a trap, the first code is of the signal. The second read gives the one of the command.
# bash keeps the code of a command that is already gone.
[ "$stopped" = 0 ] || { wait "$child"; rc=$?; }
# A trap ends `wait` early. Wait again until the command is gone, and keep its own code.
while kill -0 "$child" 2>/dev/null; do wait "$child"; rc=$?; done
# When the signal interrupts `wait` in the instant that the command ends, bash 5.2 loses the
# code for good and gives -1. Report 143, the code of a job that a signal stopped.
[ "$rc" != -1 ] || rc=143
ended=$(date +%s)
# When the kernel kills one process of a scope, systemd stops the whole scope with TERM.
if [ "$stopped" = 0 ] && { [ "$rc" = 143 ] || [ "$rc" = 137 ]; }; then
  echo "heavy.sh: the system stopped this job (exit $rc), most often for lack of memory. A 'timeout -k' in the command gives 137 too. It gave no verdict." >&2
fi

clean() { printf '%s' "$1" | tr '\t\r\n' '   ' | cut -c1-300; }
printf '%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\n' \
  "$(date -u -d "@$start" +%Y-%m-%dT%H:%M:%SZ 2>/dev/null || date -u +%Y-%m-%dT%H:%M:%SZ)" \
  "$(id -un)" "$SLOT" "$wait_s" "$((ended - began))" "$rc" "$(clean "$PWD")" "$(clean "$*")" >> "$LOG" 2>/dev/null
exit "$rc"
