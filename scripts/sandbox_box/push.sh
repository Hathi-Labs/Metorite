#!/usr/bin/env bash
# Run one step of scripts/sandbox_box on the sandbox box, from a dev machine
# (task 5057). It sends scripts/sandbox_box, host_firewall.sh and the image
# context, all from the current COMMIT (git archive, never the working tree),
# to a new dir /opt/metorite-sandbox-box/runs/<commit12>-<time> over SSH, then
# runs the step there with sudo. A push never changes the files that Docker's
# firewall drop-in runs: only the gated `egress_firewall.sh --apply` copies
# them to /opt/metorite-sandbox-box/firewall. Nothing else reaches the box:
# no key, no .env file, no token.
#
#   push.sh <step> [--print|--check|--apply|--remove|--rotate]
#   push.sh check
#
# Steps: egress_firewall, docker_daemon, build_image, prune, docker_tls, wireguard,
# prove_compute.
# SANDBOX_BOX_SSH (default aroh-sandbox-1-iap) names the SSH host. The value
# "gcloud" runs `gcloud compute ssh dev@aroh-sandbox-1 --tunnel-through-iap`
# (project metorite-513907, zone asia-south1-a; SANDBOX_BOX_GCLOUD overrides
# the gcloud path). The env SANDBOX_BOX_GATE_OK, SANDBOX_DOOR_UPSTREAM,
# SANDBOX_DOCKER_CLIENT_CIDR, SANDBOX_DOCKER_CLIENT_IFACE, SANDBOX_BOX_ADDR,
# SANDBOX_WG_PEER_PUBKEY and SANDBOX_WG_PEER_ENDPOINT pass through. None is a
# secret: the WireGuard values are a public key and a public address. The box refuses a gated step without its
# gate, so this script adds no check of its own.
set -euo pipefail
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
repo="$(git -C "$here" rev-parse --show-toplevel)"
host="${SANDBOX_BOX_SSH:-aroh-sandbox-1-iap}"
step="${1:?usage: push.sh <step> [mode] | push.sh check}"
mode="${2:---print}"

case "$step" in
  egress_firewall|docker_daemon|build_image|prune|prove_compute|docker_tls|wireguard|check) ;;
  *) echo "unknown step '$step'" >&2; exit 64 ;;
esac
case "$mode" in
  --print|--check|--apply|--remove|--rotate|--keygen|--pubkey|--render) ;;
  *) echo "unknown mode '$mode'" >&2; exit 64 ;;
esac

sha="$(git -C "$repo" rev-parse HEAD)"
if [[ "$mode" != --print && "$mode" != --check && "$mode" != --pubkey && "$mode" != --render ]] \
   && [[ -n "$(git -C "$repo" status --porcelain -- scripts/sandbox_box apps/services/orchestrator/Dockerfile.coding-sandbox apps/services/orchestrator/sandbox)" ]]; then
  echo "refused: uncommitted changes; a box change runs only committed files" >&2
  exit 4
fi

envs=()
for v in SANDBOX_BOX_GATE_OK SANDBOX_DOCKER_CLIENT_CIDR SANDBOX_BOX_ADDR \
         SANDBOX_WG_PEER_PUBKEY SANDBOX_WG_PEER_ENDPOINT; do
  [[ -n "${!v:-}" ]] && envs+=("$v=$(printf '%q' "${!v}")")
done
# The door goes over when it is set, even empty: an empty value clears the
# recorded door on the box.
[[ -n "${SANDBOX_DOOR_UPSTREAM+set}" ]] && envs+=("SANDBOX_DOOR_UPSTREAM=$(printf '%q' "$SANDBOX_DOOR_UPSTREAM")")
# The TLS interface too: an empty value clears the recorded binding.
[[ -n "${SANDBOX_DOCKER_CLIENT_IFACE+set}" ]] && envs+=("SANDBOX_DOCKER_CLIENT_IFACE=$(printf '%q' "$SANDBOX_DOCKER_CLIENT_IFACE")")

stage="$(mktemp -d)"
trap 'rm -rf "$stage"' EXIT
mkdir -p "$stage/box/context"
git -C "$repo" archive "$sha" scripts/sandbox_box | tar -x -C "$stage/box" --strip-components=2
rm -f "$stage/box/push.sh"
git -C "$repo" archive "$sha" apps/services/orchestrator/sandbox/host_firewall.sh \
  | tar -x -C "$stage/box" --strip-components=4
git -C "$repo" archive "$sha" apps/services/orchestrator/Dockerfile.coding-sandbox \
  apps/services/orchestrator/sandbox | tar -x -C "$stage/box/context" --strip-components=3
printf '%s\n' "$sha" >"$stage/box/context/SOURCE_SHA"

target=check.sh
[[ "$step" != check ]] && target="$step.sh"
run="/opt/metorite-sandbox-box/runs/${sha:0:12}-$(date -u +%Y%m%dT%H%M%SZ)"
# Old run dirs go after one day. The firewall dir is not under runs/.
# shellcheck disable=SC2029
remote() {
  if [[ "$host" == gcloud ]]; then
    "${SANDBOX_BOX_GCLOUD:-/snap/bin/gcloud}" compute ssh dev@aroh-sandbox-1 --project metorite-513907 \
      --zone asia-south1-a --tunnel-through-iap --quiet --command "$1"
  else
    ssh "$host" "$1"
  fi
}
tar -C "$stage/box" -czf - . | remote \
  "sudo install -d -m 0755 /opt/metorite-sandbox-box/runs \
   && sudo find /opt/metorite-sandbox-box/runs -mindepth 1 -maxdepth 1 -mmin +1440 -exec rm -rf {} + \
   && sudo install -d -m 0755 $run && sudo tar -xzf - -C $run --no-same-owner \
   && sudo env ${envs[*]:-} bash $run/$target $( [[ $step != check ]] && echo "$mode")"
