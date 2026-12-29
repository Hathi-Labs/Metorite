#!/usr/bin/env bash
# clean_pytest_tmp.sh — remove the old pytest run folders of this user (task 4672).
#
#   bash scripts/home_server/clean_pytest_tmp.sh [seconds]     (default 30)
#
# Each pytest run writes a folder pytest-<N> below <tmp>/pytest-of-<user>. pytest
# keeps the newest 3. A run that was killed leaves its `.lock`, and pytest then keeps
# that folder for 3 days. On 2026-12-25 such folders filled the disk of aroh-dev-1.
# heavy.sh starts this script beside each job, so no person does it by hand.
#
# It removes a folder only when ALL of these are true:
#   - the name is pytest-<number>, it is a real folder of this user, and
#     `pytest-current` does not point at it;
#   - it has no `.lock`, or the process in the `.lock` is gone. A `.lock` that it cannot
#     read, or that holds no number, keeps the folder;
#   - no running program names the folder or stands in it;
#   - nothing in it changed in the last 6 hours. A date in the future does not count,
#     because some tests fake the clock. So a finished run stays for 6 quiet hours.
# It works on one exact path at a time, and two never run at once. It starts nothing new
# after the given seconds. Each folder that it removes gets one line in CLEAN_PYTEST_LOG
# (~/lanes/clean_pytest_tmp.log), when that file can open. It always exits 0: a full disk must not stop a test run.
# PYTEST_TMP_BASE is for the fence only: tests/unit/test_clean_pytest_tmp.py.
set -u

# A background job keeps each descriptor of its caller, and a caller can hold a lock on one.
for fd in /proc/self/fd/*; do
  fd="${fd##*/}"
  case "$fd" in 0|1|2|255|*[!0-9]*) ;; *) exec {fd}<&- ;; esac
done

limit="${1:-30}"
case "$limit" in ''|*[!0-9]*) limit=30 ;; esac
base="${PYTEST_TMP_BASE:-${TMPDIR:-/tmp}/pytest-of-$(id -un)}"
log="${CLEAN_PYTEST_LOG:-${HOME:-/nonexistent}/lanes/clean_pytest_tmp.log}"
{ [ -d "$base" ] && [ ! -L "$base" ] && [ -O "$base" ]; } || exit 0
# /proc shows real paths only, so the search in in_use needs the real path too.
base="$(readlink -f -- "$base")" && [ -n "$base" ] || exit 0
exec 9<"$base" && flock -n 9 || exit 0

in_use() { # <folder>: a program names it, or stands in it
  local all
  # `find`, not `readlink /proc/[0-9]*/cwd`: the readlink of Ubuntu 26.04 stops at the first
  # program that it cannot read, so it missed the ones after it (task 6958).
  all="$({ cat /proc/[0-9]*/cmdline | tr '\0' '\n'
           find /proc/[0-9]*/cwd -maxdepth 0 -printf '%l\n'; } 2>/dev/null)"$'\n'
  case "$all" in *"$1"[!0-9]*) return 0 ;; esac
  return 1
}

# in_time <command...>: run it for the seconds that are left. `timeout 0` has no limit.
in_time() {
  local left=$((limit - SECONDS))
  [ "$left" -gt 0 ] || return 124
  timeout "$left" "$@" 9<&-
}

# Rights on folders only. A file can be a hard link to a file outside, as in a git clone.
remove() {
  in_time find "$1" -xdev -type d ! -perm -700 -exec chmod u+rwx {} + 2>/dev/null
  in_time rm -rf --one-file-system -- "$1" 2>/dev/null
}

for d in "$base"/garbage-clean-*; do
  { [ -d "$d" ] && [ ! -L "$d" ] && [ -O "$d" ]; } && remove "$d"
done
current="$(readlink -f "$base/pytest-current" 2>/dev/null)"
for d in "$base"/pytest-*; do
  [ "$SECONDS" -lt "$limit" ] || break
  n="${d##*/pytest-}"
  case "$n" in ''|*[!0-9]*) continue ;; esac
  { [ -d "$d" ] && [ ! -L "$d" ] && [ -O "$d" ]; } || continue
  [ "$d" != "$current" ] || continue
  # The cheap look first: most new folders end here.
  [ -z "$(find "$d" -maxdepth 0 -mmin -360 ! -newermt '+1 minute' 2>/dev/null)" ] || continue
  if [ -e "$d/.lock" ] || [ -L "$d/.lock" ]; then
    pid="$(head -c 20 "$d/.lock" 2>/dev/null)"
    case "$pid" in ''|*[!0-9]*) continue ;; esac
    # Not `kill -0`: it fails too for a live process of another user.
    [ ! -d "/proc/$pid" ] || continue
  fi
  # A folder that find cannot read in full stays.
  recent="$(in_time find "$d" -mmin -360 ! -newermt '+1 minute' -print -quit 2>/dev/null)" || continue
  [ -z "$recent" ] || continue
  ! in_use "$d" || continue
  # A cut `rm` leaves a rest that looks new. With this name the next run ends the work.
  gone="$base/garbage-clean-$$-$n"
  mv -T -n -- "$d" "$gone" 2>/dev/null || continue
  { echo "$(date -u +%Y-%m-%dT%H:%M:%SZ) removed $d" >> "$log"; } 2>/dev/null
  remove "$gone"
done
exit 0
