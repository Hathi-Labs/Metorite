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
#   - its `.lock` is missing, or the process in it is gone;
#   - no running program names the folder or stands in it;
#   - nothing in it changed in the last 6 hours. A date in the future does not count,
#     because some tests fake the clock.
# It works on one exact path at a time, and it stops after the given seconds. Two never
# run at once. It always exits 0, because a full disk must not stop a test run here.
# PYTEST_TMP_BASE is for the fence only: tests/unit/test_clean_pytest_tmp.py.
set -u

limit="${1:-30}"
case "$limit" in ''|*[!0-9]*) limit=30 ;; esac
base="${PYTEST_TMP_BASE:-${TMPDIR:-/tmp}/pytest-of-$(id -un)}"
{ [ -d "$base" ] && [ ! -L "$base" ] && [ -O "$base" ]; } || exit 0
exec 9<"$base" && flock -n 9 || exit 0

in_use() { # <folder>: a program names it, or stands in it
  local all
  all="$({ cat /proc/[0-9]*/cmdline | tr '\0' '\n'; readlink /proc/[0-9]*/cwd; } 2>/dev/null)"$'\n'
  case "$all" in *"$1"[!0-9]*) return 0 ;; esac
  return 1
}

current="$(readlink -f "$base/pytest-current" 2>/dev/null)"
count=0
for d in "$base"/pytest-*; do
  [ "$SECONDS" -lt "$limit" ] || break
  n="${d##*/pytest-}"
  case "$n" in ''|*[!0-9]*) continue ;; esac
  { [ -d "$d" ] && [ ! -L "$d" ] && [ -O "$d" ]; } || continue
  [ "$(readlink -f "$d")" != "$current" ] || continue
  # The cheap look first: most new folders end here.
  [ -z "$(find "$d" -maxdepth 0 -mmin -360 ! -newermt '+1 minute' 2>/dev/null)" ] || continue
  pid="$(head -c 20 "$d/.lock" 2>/dev/null)"
  case "$pid" in ''|*[!0-9]*) ;; *) ! kill -0 "$pid" 2>/dev/null || continue ;; esac
  # A folder that find cannot read in full stays.
  recent="$(timeout "$limit" find "$d" -mmin -360 ! -newermt '+1 minute' -print -quit 2>/dev/null)" || continue
  [ -z "$recent" ] || continue
  ! in_use "$d" || continue
  timeout "$limit" chmod -R u+rwX -- "$d" 2>/dev/null
  timeout "$limit" rm -rf --one-file-system -- "$d" 2>/dev/null && count=$((count + 1))
done
[ "$count" = 0 ] || echo "clean_pytest_tmp.sh: removed $count old pytest folders below $base" >&2
exit 0
