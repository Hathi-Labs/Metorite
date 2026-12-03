#!/usr/bin/env bash
# lane_release.sh <lane> [--dry-run] — give back the resources of one lane.
#
# LANE-LIFE-2 (task 4630). Spec: docs/home_box.md §3.11.4. The logic is in
# lane_release.py, beside this file. It holds ~/lanes/release-<lane>.lock,
# stops the dev stacks and the unused slot sets of the lane's worktrees, stops
# the left processes of the lane, removes the merged worktrees through
# `worktree.sh remove` (never --force), releases the runs of a lane with no
# live session, and writes one line to ~/lanes/release.log.
#
# KEEPER_LIFE_MODE: `on` acts, `dry` (the default when unset) prints each act,
# and `off` refuses with exit 2. Moving the mode is an enforcement-flip (§3.11.9).
#
# Exit: 0 freed all, 1 some items stay, 2 usage or mode off, 3 cannot read and
# changed nothing, 4 the lane works now and nothing changed.
# Fence: tests/unit/test_lane_release.py.
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
exec python3 "$HERE/lane_release.py" "$@"
