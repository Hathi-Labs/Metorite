#!/usr/bin/env bash
# ════════════════════════════════════════════════════════════════════════════
# The VM side of `infra.sh release` and `infra.sh rollback` (AROH-REL, task
# 6345; moved out of infra.sh by AROH-ZDT, task 6362).
#
# It runs as root on the VM, by one of two channels, and the text is the same:
#   - ssh:      infra.sh sends this file over IAP SSH (`sudo bash -s`),
#   - metadata: aroh-ops-agent.sh runs a copy of it, on a request in the
#               instance metadata (no SSH, no OS Login role).
# $1 is release or rollback, $2 the sha, $3 the backup id. It moves the root
# clone to the sha, then starts release.sh as a transient unit and follows its
# journal until it ends. Its last two lines are AROH-LIVE and AROH-REMOTE.
# The caller runs a COPY: the checkout below rewrites this file in the clone.
# Fence: tests/unit/test_gcp_release.py.
# ════════════════════════════════════════════════════════════════════════════
set -euo pipefail
cmd="$1"; sha="${2:-}"; backup="${3:-}"
src=/usr/local/lib/aroh/src
# One release at a time: a second one must not move the root clone under a
# release that runs. The unit takes the lock itself, so this is the early check.
# The glob names only the transient units aroh-release-<epoch>. The ops agent
# (aroh-ops-agent.service) is always active, so a glob that matched it would
# refuse every release (review of PR 4638).
if [ -n "$(systemctl list-units --plain --no-legend --state=active,activating "aroh-release-[0-9]*" 2>/dev/null)" ]; then
  echo "!! a release runs on this VM. Wait for it." >&2; exit 3
fi
src_before="$(git -C "$src" rev-parse HEAD)"
case "$cmd" in
  release)
    [[ "$sha" =~ ^[0-9a-f]{40}$ ]] || { echo "!! not a full sha" >&2; exit 2; }
    [[ "$backup" =~ ^[A-Za-z0-9._-]+$ ]] || { echo "!! no backup id" >&2; exit 2; }
    git -C "$src" fetch -q --prune origin "+refs/heads/*:refs/remotes/origin/*"
    git -C "$src" cat-file -e "$sha^{commit}" 2>/dev/null || git -C "$src" fetch -q origin "$sha"
    git -C "$src" checkout -q --detach --force "$sha"
    git -C "$src" clean -q -fdx
    chown -R root:root "$src" ;;
  rollback) ;;
  *) echo "!! unknown command" >&2; exit 2 ;;
esac
[ -f "$src/deploy/gcp/release.sh" ] || { echo "!! the root clone has no release.sh" >&2; exit 2; }
install -d -m 0700 /run/aroh
unit="aroh-release-$(date +%s)"
rcf="/run/aroh/$unit.rc"
systemd-run --quiet --unit="$unit" --collect -p Type=exec --setenv=AROH_BACKUP_ID="$backup"   /bin/bash -c "bash \"\$1\" \"\$2\" \"\$3\"; echo \$? > \"\$4\"" sh "$src/deploy/gcp/release.sh" "$cmd" "$sha" "$rcf"
journalctl -u "$unit" -n all -f -o cat &
jp=$!
# The unit writes its rc as its last act. A unit that dies first (an OOM
# kill, a stop) writes none: the loop ends when the unit is gone.
# A failed read of the state (D-Bus under load) waits and reads again.
while [ ! -s "$rcf" ]; do
  st="$(systemctl show -p ActiveState --value "$unit" 2>/dev/null)" || { sleep 2; continue; }
  case "$st" in inactive|failed) sleep 2; [ -s "$rcf" ] || echo 99 > "$rcf" ;; *) sleep 2 ;; esac
done
sleep 2; kill "$jp" 2>/dev/null || true
rc="$(cat "$rcf")"; rm -f "$rcf"
# A release that did not switch puts the root clone back where it was, so a
# rollback never runs the scripts of a refused commit. A rollback leaves the
# root clone at the newest scripts: an older commit may have no release.sh.
if [ "$cmd" = release ] && [ "$rc" != 0 ] && [ "$(basename "$(readlink /opt/acb/app)")" != "$sha" ]; then
  git -C "$src" checkout -q --detach --force "$src_before" && git -C "$src" clean -q -fdx
fi
echo "AROH-LIVE sha=$(basename "$(readlink /opt/acb/app)")"
echo "AROH-REMOTE cmd=$cmd rc=$rc"
exit "$rc"
