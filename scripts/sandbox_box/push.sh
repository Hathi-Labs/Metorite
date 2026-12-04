#!/usr/bin/env bash
# Run one step of scripts/sandbox_box on the sandbox box, from a dev machine
# (task 5057). It sends this dir, host_firewall.sh and the image context of
# the current commit to /opt/metorite-sandbox-box over SSH, then runs the step
# there with sudo. Nothing else reaches the box: no key, no .env, no token.
#
#   push.sh <step> [--print|--check|--apply|--remove|--rotate]
#   push.sh check
#
# Steps: egress_firewall, docker_daemon, build_image, prune, docker_tls.
# SANDBOX_BOX_SSH (default aroh-sandbox-1-iap) names the SSH host. The env
# SANDBOX_BOX_GATE_OK, SANDBOX_DOOR_UPSTREAM, SANDBOX_DOCKER_CLIENT_CIDR and
# SANDBOX_BOX_ADDR pass through. The box refuses a gated step without its
# gate, so this script adds no check of its own.
set -euo pipefail
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
repo="$(git -C "$here" rev-parse --show-toplevel)"
host="${SANDBOX_BOX_SSH:-aroh-sandbox-1-iap}"
step="${1:?usage: push.sh <step> [mode] | push.sh check}"
mode="${2:---print}"

case "$step" in
  egress_firewall|docker_daemon|build_image|prune|docker_tls|check) ;;
  *) echo "unknown step '$step'" >&2; exit 64 ;;
esac
case "$mode" in
  --print|--check|--apply|--remove|--rotate) ;;
  *) echo "unknown mode '$mode'" >&2; exit 64 ;;
esac

sha="$(git -C "$repo" rev-parse HEAD)"
if [[ "$step" == build_image && "$mode" == --apply ]] \
   && [[ -n "$(git -C "$repo" status --porcelain -- apps/services/orchestrator/Dockerfile.coding-sandbox apps/services/orchestrator/sandbox)" ]]; then
  echo "refused: the image context has uncommitted changes; the tag must name a commit" >&2
  exit 4
fi

envs=()
for v in SANDBOX_BOX_GATE_OK SANDBOX_DOOR_UPSTREAM SANDBOX_DOCKER_CLIENT_CIDR SANDBOX_BOX_ADDR; do
  [[ -n "${!v:-}" ]] && envs+=("$v=$(printf '%q' "${!v}")")
done

stage="$(mktemp -d)"
trap 'rm -rf "$stage"' EXIT
mkdir -p "$stage/box/context"
cp -r "$here"/. "$stage/box/"
rm -f "$stage/box/push.sh"
cp "$repo/apps/services/orchestrator/sandbox/host_firewall.sh" "$stage/box/host_firewall.sh"
git -C "$repo" archive "$sha" apps/services/orchestrator/Dockerfile.coding-sandbox \
  apps/services/orchestrator/sandbox | tar -x -C "$stage/box/context" --strip-components=3
printf '%s\n' "$sha" >"$stage/box/context/SOURCE_SHA"

target=check.sh
[[ "$step" != check ]] && target="$step.sh"
# shellcheck disable=SC2029
tar -C "$stage/box" -czf - . | ssh "$host" \
  "sudo rm -rf /opt/metorite-sandbox-box.new && sudo install -d -m 0755 /opt/metorite-sandbox-box.new \
   && sudo tar -xzf - -C /opt/metorite-sandbox-box.new --no-same-owner \
   && sudo rm -rf /opt/metorite-sandbox-box && sudo mv /opt/metorite-sandbox-box.new /opt/metorite-sandbox-box \
   && sudo env ${envs[*]:-} bash /opt/metorite-sandbox-box/$target $( [[ $step != check ]] && echo "$mode")"
