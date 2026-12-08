#!/usr/bin/env bash
# The box end of the WireGuard link from production (SBX-G10, owner answer
# bc0016e4 on task 5064, task 5057, agent_sandbox.md §4.6).
#
# aroh-sandbox-1 has no external IP. So the BOX dials out, through Cloud NAT,
# to the peer on the Hostinger gateway, and PersistentKeepalive keeps the NAT
# mapping open. The box has no fixed WireGuard port, and no ufw rule opens
# one (wg-quick binds a random UDP port, behind ufw default deny and with no
# external IP). The tunnel carries
# exactly two addresses:
#   10.77.0.1  the gateway end (the one source of Docker TLS on 2376)
#   10.77.0.2  the box end
# The gateway also routes the box address (10.40.32.2) into the tunnel, so the
# broker reaches tcp://10.40.32.2:2376 and its TLS certificate (SAN IP of
# the box address) stays valid.
#
# The private key is made ON THE BOX, in a 0600 root file. It never enters the
# wg-quick config (PostUp loads it), and this script never prints it. The
# public key is not a secret: --pubkey prints it for the gateway side.
#
# Usage:
#   wireguard.sh --print    print the plan, change nothing (default)
#   wireguard.sh --check    exit 0 when the key, the config and the interface
#                           are in place; a missing handshake is INFO only,
#                           because the gateway side may not be up yet
#   wireguard.sh --keygen   make the box key once, print the public key
#                           (root, gate SBX-G10)
#   wireguard.sh --pubkey   print the public key of the box (root)
#   wireguard.sh --apply    write the config and start wg-quick@wg-sbx
#                           (root, gate SBX-G10). Needs
#                           SANDBOX_WG_PEER_PUBKEY (the gateway public key) and
#                           SANDBOX_WG_PEER_ENDPOINT (public ipv4:port)
#   wireguard.sh --remove   stop the link and delete its config, keep the key
#                           (root, gate SBX-G10)
#   wireguard.sh --render   print the config that --apply writes (it holds no
#                           secret), for a review and the fence test
#   wireguard.sh --preflight  exit 0 when no address or route clashes with the
#                           tunnel (read-only, --apply runs it too)
# Fence: tests/unit/test_sandbox_box_scripts.py (SBX-F34).
set -euo pipefail
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=common.sh
. "$here/common.sh"

readonly IFACE=wg-sbx
readonly BOX_TUN=10.77.0.2
readonly PEER_TUN=10.77.0.1
readonly KEEPALIVE=25
# A live link renews its handshake every 120 to 205 s (205 when the gateway
# started the session), so 300 s leaves room for lost packets.
readonly STALE_AFTER=300
# The dirs can move for the fence test only (stub tools, no root).
readonly WG_DIR="${SANDBOX_BOX_WG_DIR:-/etc/wireguard}"
readonly KEY="$WG_DIR/$IFACE.key"
readonly CONF="$WG_DIR/$IFACE.conf"

peer_pubkey() {
  local k="${SANDBOX_WG_PEER_PUBKEY:-}"
  if ! is_wg_key "$k"; then
    echo "refused: SANDBOX_WG_PEER_PUBKEY must be a WireGuard public key (44 base64 characters)" >&2
    exit 4
  fi
  printf '%s\n' "$k"
}

peer_endpoint() {
  local e="${SANDBOX_WG_PEER_ENDPOINT:-}" ip port
  ip="${e%:*}"; port="${e##*:}"
  if [[ "$e" != *:* || ! "$port" =~ ^[0-9]{1,5}$ ]] || (( 10#$port < 1 || 10#$port > 65535 )) \
     || ! is_public_v4 "$ip"; then
    echo "refused: SANDBOX_WG_PEER_ENDPOINT must be a public ipv4:port, got '$e'" >&2
    exit 4
  fi
  printf '%s:%s\n' "$ip" "$((10#$port))"
}

render_conf() {
  local pub="$1" endpoint="$2"
  cat <<CONF
# Written by scripts/sandbox_box/wireguard.sh (task 5057, SBX-G10).
# The private key is in $KEY (0600). PostUp loads it, so this file holds none.
[Interface]
Address = $BOX_TUN/32
PostUp = wg set %i private-key $KEY

[Peer]
PublicKey = $pub
Endpoint = $endpoint
AllowedIPs = $PEER_TUN/32
PersistentKeepalive = $KEEPALIVE
CONF
}

print_plan() {
  cat <<PLAN
key: $KEY (0600 root), made on the box once, never printed
config: $CONF (0600 root), interface $IFACE, address $BOX_TUN/32
peer: the Hostinger gateway, endpoint \$SANDBOX_WG_PEER_ENDPOINT, AllowedIPs $PEER_TUN/32
keepalive: $KEEPALIVE s, so the Cloud NAT mapping stays open (the box dials out)
service: wg-quick@$IFACE, enabled
inbound: none; ufw stays default deny, and only Docker TLS (docker_tls.sh) opens
  2376 in on $IFACE from $PEER_TUN
PLAN
}

keygen() {
  local old_umask
  need_gate SBX-G10
  need_root --keygen
  if [[ ! -s "$KEY" ]]; then
    command -v wg >/dev/null || { apt-get update -qq && apt-get install -y -qq wireguard-tools >/dev/null; }
    old_umask="$(umask)"; umask 077
    install -d -m 0700 "$WG_DIR"
    install -m 0600 -o root -g root /dev/null "$KEY"
    wg genkey >"$KEY"
    umask "$old_umask"
    chmod 0600 "$KEY"; chown root:root "$KEY"
    echo "key made on the box (not printed)"
  fi
  pubkey
}

pubkey() {
  need_root --pubkey
  [[ -s "$KEY" ]] || { echo "no key yet: run --keygen" >&2; exit 4; }
  local pub
  pub="$(wg pubkey <"$KEY")"
  is_wg_key "$pub" || { echo "cannot read the public key" >&2; exit 1; }
  printf 'box public key: %s\n' "$pub"
}

# Refuse when a tunnel address is on another interface, or a route (exact or
# covering, such as a Docker network) holds it outside wg-sbx.
no_clash() {
  local a hit
  for a in "$BOX_TUN" "$PEER_TUN"; do
    hit="$(ip -4 -o addr show | awk -v a="$a" -v w="$IFACE" '{split($4, p, "/"); if (p[1] == a && $2 != w) print $2}' | head -1)"
    if [[ -n "$hit" ]]; then
      echo "refused: $a is already on $hit" >&2; exit 4
    fi
    hit="$(ip -4 route show match "$a" | grep -v '^default' | grep -vE " dev ${IFACE}( |$)" | head -1 || true)"
    if [[ -n "$hit" ]]; then
      echo "refused: the route '$hit' holds $a outside $IFACE" >&2; exit 4
    fi
  done
}

apply() {
  local pub endpoint tmp old_umask
  need_gate SBX-G10
  pub="$(peer_pubkey)"; endpoint="$(peer_endpoint)"
  need_root --apply
  [[ -s "$KEY" ]] || { echo "no key yet: run --keygen first" >&2; exit 4; }
  no_clash
  old_umask="$(umask)"; umask 077
  tmp="$(mktemp)"
  render_conf "$pub" "$endpoint" >"$tmp"
  umask "$old_umask"
  install -m 0600 -o root -g root "$tmp" "$CONF"
  rm -f "$tmp"
  systemctl enable "wg-quick@$IFACE" >/dev/null 2>&1
  systemctl restart "wg-quick@$IFACE"
  check
}

remove() {
  need_gate SBX-G10
  need_root --remove
  systemctl disable --now "wg-quick@$IFACE" >/dev/null 2>&1 || true
  rm -f "$CONF"
  echo "removed $IFACE (the key stays in $KEY)"
}

check() {
  local fail=0 f mode hs
  for f in "$KEY" "$CONF"; do
    if [[ ! -f "$f" ]]; then echo "FAIL missing $f" >&2; fail=1; continue; fi
    mode="$(stat -c '%a %U' "$f")"
    [[ "$mode" == "600 root" ]] || { echo "FAIL $f is $mode, want 600 root" >&2; fail=1; }
  done
  if [[ -f "$CONF" ]] && grep -qi '^ *PrivateKey' "$CONF"; then
    echo "FAIL $CONF holds a private key" >&2; fail=1
  fi
  if ! ip -4 -o addr show dev "$IFACE" 2>/dev/null | grep -q " $BOX_TUN/32"; then
    echo "FAIL $IFACE is not up with $BOX_TUN/32" >&2; fail=1
  fi
  if [[ "$(wg show "$IFACE" peers 2>/dev/null | wc -l)" != 1 ]]; then
    echo "FAIL $IFACE must have exactly one peer" >&2; fail=1
  elif [[ "$(wg show "$IFACE" allowed-ips 2>/dev/null | awk '{$1 = ""; sub(/^ /, ""); print}')" != "$PEER_TUN/32" ]]; then
    echo "FAIL the peer of $IFACE must allow only $PEER_TUN/32" >&2; fail=1
  fi
  hs="$(wg show "$IFACE" latest-handshakes 2>/dev/null | awk '{print $2}' | head -1)"
  if [[ -z "$hs" || "$hs" == 0 ]]; then
    echo "INFO no handshake yet: the gateway side is not up, or UDP is blocked"
  elif (( $(date +%s) - hs > STALE_AFTER )); then
    echo "FAIL last handshake $(( $(date +%s) - hs )) s ago: the gateway does not answer (a new NAT address?)" >&2; fail=1
  else
    echo "INFO last handshake $(( $(date +%s) - hs )) s ago"
  fi
  (( fail == 0 )) && echo "PASS wireguard $IFACE ($BOX_TUN to $PEER_TUN), key and config 600"
  return "$fail"
}

case "${1:---print}" in
  --print) print_plan ;;
  --check) check ;;
  --keygen) keygen ;;
  --pubkey) pubkey ;;
  --apply) apply ;;
  --remove) remove ;;
  --preflight) no_clash; echo "PASS no clash with $BOX_TUN or $PEER_TUN" ;;
  --render)
    # Assign first: a refusal inside $(...) would only end the subshell.
    pub="$(peer_pubkey)"; endpoint="$(peer_endpoint)"
    render_conf "$pub" "$endpoint" ;;
  *) echo "usage: $0 [--print|--check|--keygen|--pubkey|--apply|--remove|--render|--preflight]" >&2; exit 64 ;;
esac
