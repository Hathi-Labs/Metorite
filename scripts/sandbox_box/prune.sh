#!/usr/bin/env bash
# Install the hourly prune timer of the sandbox box (task 5057). No owner gate
# covers it: it removes only stopped containers, unused networks, anonymous
# unused volumes and dangling images.
#
# Usage:
#   prune.sh --print   print the unit files (default)
#   prune.sh --check   exit 0 when the timer is enabled and active
#   prune.sh --apply   install, enable and start the timer, run it once (root)
set -euo pipefail
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=common.sh
. "$here/common.sh"

readonly UNITS=(metorite-sandbox-prune.service metorite-sandbox-prune.timer)

case "${1:---print}" in
  --print)
    for u in "${UNITS[@]}"; do echo "# /etc/systemd/system/$u"; cat "$here/units/$u"; done ;;
  --check)
    systemctl is-enabled --quiet metorite-sandbox-prune.timer \
      && systemctl is-active --quiet metorite-sandbox-prune.timer \
      && echo "PASS prune timer: $(systemctl show -p LastTriggerUSec --value metorite-sandbox-prune.timer)" \
      || { echo "FAIL prune timer is not enabled and active" >&2; exit 1; } ;;
  --apply)
    need_root --apply
    for u in "${UNITS[@]}"; do install -m 0644 "$here/units/$u" "/etc/systemd/system/$u"; done
    systemctl daemon-reload
    systemctl enable --now metorite-sandbox-prune.timer
    systemctl start metorite-sandbox-prune.service
    systemctl --no-pager --lines=0 status metorite-sandbox-prune.service | head -3 ;;
  *) echo "usage: $0 [--print|--check|--apply]" >&2; exit 64 ;;
esac
