#!/usr/bin/env bash
# box_health.sh — append one health line for the box to ~/lanes/box-health.tsv
# (BOX-RES, task 4235). The timer metorite-box-health.timer runs it each minute.
# SW-110 (machine health) and AMR-10 (task 4228) read the file.
#
# Line (TAB separated):
#   utc  cpu_some60  mem_some60  mem_full60  io_some60  io_full60  memavail_mb
#   swap_used_mb  load1  slots_busy  slots  queue  lanes_live  lanes_working  quota
#
# - The pressure fields are the avg60 values of /proc/pressure (percent).
# - slots_busy and queue come from heavy.sh: a held flock is a busy slot, and
#   each wait.* file is one job in the queue.
# - lanes_live counts `claude agents --json` entries. lanes_working counts
#   the ones whose state is working.
# - quota is "ok", or "limited:<n>" when the last keeper pass skipped <n>
#   lanes for a usage limit.
#
# It reads only. It never names an account or a token. Fence:
# tests/unit/test_heavy_sh.py (the box_health tests).
set -u

OUT="${BOX_HEALTH_OUT:-$HOME/lanes/box-health.tsv}"
PRESSURE="${BOX_HEALTH_PRESSURE:-/proc/pressure}"
MEMINFO="${HEAVY_MEMINFO:-/proc/meminfo}"
DIR="${HEAVY_DIR:-/tmp/metorite-heavy}"
SLOTS="${HEAVY_SLOTS:-3}"
KEEPER_LOG="${BOX_HEALTH_KEEPER_LOG:-$HOME/lanes/keeper.log}"
CLAUDE="${BOX_HEALTH_CLAUDE:-claude}"

avg60() { # <file> <some|full>
  awk -v k="$2" '$1 == k { for (i = 2; i <= NF; i++) if ($i ~ /^avg60=/) { sub("avg60=", "", $i); print $i } }' \
    "$PRESSURE/$1" 2>/dev/null | head -1
}
mem() { awk -v k="$1:" '$1 == k { printf "%d", $2 / 1024 }' "$MEMINFO" 2>/dev/null; }

busy=0
for i in $(seq 1 "$SLOTS"); do
  f="$DIR/slot.$i"
  [ -e "$f" ] || continue
  # A read-only descriptor: flock(1) on a path opens with O_CREAT, which a
  # sticky directory refuses for another user's file (fs.protected_regular).
  exec {fd}<"$f" 2>/dev/null || continue
  if ! flock -n "$fd"; then busy=$((busy + 1)); else flock -u "$fd"; fi
  exec {fd}<&-
done
queue=$(find "$DIR" -maxdepth 1 -name 'wait.*' 2>/dev/null | wc -l)

lanes=$(timeout 30 "$CLAUDE" agents --json 2>/dev/null | python3 -c '
import json, sys
try:
    d = json.load(sys.stdin)
except Exception:
    print("-\t-"); raise SystemExit
work = sum(1 for a in d if a.get("state") == "working")
print("%d\t%d" % (len(d), work))' 2>/dev/null)
[ -n "$lanes" ] || lanes=$'-\t-'

# The last keeper pass: the lines that share the newest minute stamp.
quota=ok
if [ -r "$KEEPER_LOG" ]; then
  last=$(tail -200 "$KEEPER_LOG" | awk '{ print $1 " " substr($2, 1, 5) }' | tail -1)
  n=$(tail -200 "$KEEPER_LOG" | grep -F "$last" | grep -c -E "usage limit|no API credits")
  [ "${n:-0}" -gt 0 ] && quota="limited:$n"
fi

swap_used=$(( $(mem SwapTotal || echo 0) - $(mem SwapFree || echo 0) ))
mkdir -p "$(dirname "$OUT")" 2>/dev/null
printf '%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\n' \
  "$(date -u +%Y-%m-%dT%H:%M:%SZ)" \
  "$(avg60 cpu some)" "$(avg60 memory some)" "$(avg60 memory full)" \
  "$(avg60 io some)" "$(avg60 io full)" \
  "$(mem MemAvailable)" "$swap_used" "$(cut -d' ' -f1 /proc/loadavg 2>/dev/null)" \
  "$busy" "$SLOTS" "$queue" "$lanes" "$quota" >> "$OUT"
