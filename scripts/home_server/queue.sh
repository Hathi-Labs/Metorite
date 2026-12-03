#!/usr/bin/env bash
# queue.sh add — append one row to ~/lanes/queue.tsv, the queue of this machine.
#
# LANE-LIFE-3 (task 4631). Spec: docs/home_box.md §3.11.5. The logic is in
# lane_queue.py, beside this file. It is the ONE writer of queue.tsv. It holds
# flock ~/lanes/queue.lock, the lock of the keeper's take. lane-orch and
# metorite-78 call it, on the box or over ssh.
#
#   bash scripts/home_server/queue.sh add --task <n> --tier LOW|STANDARD|HIGH \
#     --model <model> [--lane <lane>|'*'] [--dispatched-by <run id>] --brief <text>|-
#
# Exit: 0 added (it prints the row id), 2 a bad input, 3 the lock did not come.
# Nothing is written on exit 2 or 3. Fence: tests/unit/test_lane_queue.py.
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
exec python3 "$HERE/lane_queue.py" "$@"
