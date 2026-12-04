#!/usr/bin/env bash
# The production (Hostinger gateway) end of the WireGuard link to the sandbox
# box aroh-sandbox-1 (SBX-G10, owner answer bc0016e4 on task 5064, task 5057).
# The box end is scripts/sandbox_box/wireguard.sh.
#
# The box has no external IP. It dials this end through Cloud NAT and keeps
# the mapping open, so this end listens on UDP 51820 and allows it from ONE
# source: the Cloud NAT address of the box (SANDBOX_WG_BOX_NAT_IP). The peer
# carries two addresses into the tunnel:
#   10.77.0.2   the box end of the tunnel
#   10.40.32.2  the box address, where dockerd listens with TLS on 2376
# This end has the tunnel address 10.77.0.1, the one ufw source of 2376 on
# the box. A container here reaches the box through the host route, and
# Docker's masquerade gives it the source 10.77.0.1.
#
# The private key is made HERE, in a 0600 root file. It never enters the
# config (PostUp loads it), and this script never prints it.
#
# Usage (as root, or with sudo, on the gateway):
#   sandbox_wireguard.sh --print    the plan, change nothing (default)
#   sandbox_wireguard.sh --check    exit 0 when the key, config, interface and
#                                   ufw rule are in place
#   sandbox_wireguard.sh --keygen   make the key once, print the public key
#                                   (gate SBX-G10)
#   sandbox_wireguard.sh --apply    write the config, start wg-quick@wg-sbx,
#                                   add the ufw rule (gate SBX-G10). Needs
#                                   SANDBOX_WG_BOX_PUBKEY and SANDBOX_WG_BOX_NAT_IP
#   sandbox_wireguard.sh --remove   stop the link, delete the config and the
#                                   ufw rule, keep the key (gate SBX-G10)
#   sandbox_wireguard.sh --render   print the config --apply writes (no secret)
# It sources scripts/sandbox_box/common.sh: copy both, keeping the two paths.
# Fence: tests/unit/test_sandbox_box_scripts.py (SBX-F34).
set -euo pipefail
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=../../scripts/sandbox_box/common.sh
. "$here/../../scripts/sandbox_box/common.sh"

readonly IFACE=wg-sbx
readonly PORT=51820
readonly GW_TUN=10.77.0.1
readonly BOX_TUN=10.77.0.2
readonly BOX_ADDR=10.40.32.2
readonly UFW_COMMENT=metorite-sandbox-wg
readonly WG_DIR="${SANDBOX_BOX_WG_DIR:-/etc/wireguard}"
readonly KEY="$WG_DIR/$IFACE.key"
readonly CONF="$WG_DIR/$IFACE.conf"

box_pubkey() {
  local k="${SANDBOX_WG_BOX_PUBKEY:-}"
  is_wg_key "$k" || { echo "refused: SANDBOX_WG_BOX_PUBKEY must be a WireGuard public key" >&2; exit 4; }
  printf '%s\n' "$k"
}

nat_ip() {
  local a="${SANDBOX_WG_BOX_NAT_IP:-}"
  is_public_v4 "$a" || { echo "refused: SANDBOX_WG_BOX_NAT_IP must be the public Cloud NAT address of the box, got '$a'" >&2; exit 4; }
  printf '%s\n' "$a"
}

render_conf() {
  cat <<CONF
# Written by deploy/hostinger/sandbox_wireguard.sh (task 5057, SBX-G10).
# The private key is in $KEY (0600). PostUp loads it, so this file holds none.
[Interface]
Address = $GW_TUN/32
ListenPort = $PORT
PostUp = wg set %i private-key $KEY

[Peer]
PublicKey = $1
AllowedIPs = $BOX_TUN/32, $BOX_ADDR/32
CONF
}

print_plan() {
  cat <<PLAN
key: $KEY (0600 root), made here once, never printed
config: $CONF (0600 root), interface $IFACE, address $GW_TUN/32, listen UDP $PORT
peer: aroh-sandbox-1, AllowedIPs $BOX_TUN/32 and $BOX_ADDR/32, no endpoint (the box dials)
ufw: allow in UDP $PORT from \$SANDBOX_WG_BOX_NAT_IP only, comment $UFW_COMMENT
service: wg-quick@$IFACE, enabled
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
    wg genkey >"$KEY"
    umask "$old_umask"
    chmod 0600 "$KEY"; chown root:root "$KEY"
    echo "key made on the gateway (not printed)"
  fi
  printf 'gateway public key: %s\n' "$(wg pubkey <"$KEY")"
}

# Refuse when a tunnel address or the box address already routes elsewhere.
no_clash() {
  local a dev
  for a in "$GW_TUN" "$BOX_TUN" "$BOX_ADDR"; do
    dev="$(ip -4 route get "$a" 2>/dev/null | awk '{for (i = 1; i < NF; i++) if ($i == "dev") print $(i + 1)}' | head -1)"
    if ip -4 -o addr show | awk '{print $4}' | cut -d/ -f1 | grep -qx "$a" && [[ "$dev" != "$IFACE" && "$dev" != lo ]]; then
      echo "refused: $a is an address of this host already" >&2; exit 4
    fi
    if ip -4 route show "$a" | grep -v " dev $IFACE" | grep -q .; then
      echo "refused: a route for $a exists outside $IFACE" >&2; exit 4
    fi
  done
}

drop_ufw_rules() {
  local n
  while n="$(ufw status numbered | grep -F "# $UFW_COMMENT" | head -1 | sed -E 's/^\[ *([0-9]+)\].*/\1/')" && [[ -n "$n" ]]; do
    [[ "$n" =~ ^[0-9]+$ ]] || { echo "cannot read the ufw rule number from: $n" >&2; return 1; }
    ufw --force delete "$n" >/dev/null
  done
}

apply() {
  local pub nat tmp old_umask
  need_gate SBX-G10
  pub="$(box_pubkey)"; nat="$(nat_ip)"
  need_root --apply
  [[ -s "$KEY" ]] || { echo "no key yet: run --keygen first" >&2; exit 4; }
  no_clash
  old_umask="$(umask)"; umask 077
  tmp="$(mktemp)"
  render_conf "$pub" >"$tmp"
  umask "$old_umask"
  install -m 0600 -o root -g root "$tmp" "$CONF"
  rm -f "$tmp"
  drop_ufw_rules
  ufw allow in proto udp from "$nat" to any port "$PORT" comment "$UFW_COMMENT" >/dev/null
  systemctl enable "wg-quick@$IFACE" >/dev/null 2>&1
  systemctl restart "wg-quick@$IFACE"
  check
}

remove() {
  need_gate SBX-G10
  need_root --remove
  systemctl disable --now "wg-quick@$IFACE" >/dev/null 2>&1 || true
  rm -f "$CONF"
  drop_ufw_rules
  echo "removed $IFACE and its ufw rule (the key stays in $KEY)"
}

check() {
  local fail=0 f mode hs rules
  for f in "$KEY" "$CONF"; do
    if [[ ! -f "$f" ]]; then echo "FAIL missing $f" >&2; fail=1; continue; fi
    mode="$(stat -c '%a %U' "$f")"
    [[ "$mode" == "600 root" ]] || { echo "FAIL $f is $mode, want 600 root" >&2; fail=1; }
  done
  if [[ -f "$CONF" ]] && grep -qi '^ *PrivateKey' "$CONF"; then
    echo "FAIL $CONF holds a private key" >&2; fail=1
  fi
  ip -4 -o addr show dev "$IFACE" 2>/dev/null | grep -q " $GW_TUN/32" \
    || { echo "FAIL $IFACE is not up with $GW_TUN/32" >&2; fail=1; }
  [[ "$(wg show "$IFACE" peers 2>/dev/null | wc -l)" == 1 ]] \
    || { echo "FAIL $IFACE must have exactly one peer" >&2; fail=1; }
  rules="$(ufw status | grep -F "$UFW_COMMENT" || true)"
  if [[ "$(grep -c . <<<"$rules")" != 1 ]] || grep -q "Anywhere" <<<"$rules"; then
    echo "FAIL want exactly one ufw rule $UFW_COMMENT, from one address" >&2; fail=1
  fi
  hs="$(wg show "$IFACE" latest-handshakes 2>/dev/null | awk '{print $2}' | head -1)"
  if [[ -z "$hs" || "$hs" == 0 ]]; then
    echo "INFO no handshake yet: the box has not dialed in"
  else
    echo "INFO last handshake $(( $(date +%s) - hs )) s ago"
  fi
  (( fail == 0 )) && echo "PASS wireguard $IFACE on the gateway ($GW_TUN, UDP $PORT from one source)"
  return "$fail"
}

case "${1:---print}" in
  --print) print_plan ;;
  --check) check ;;
  --keygen) keygen ;;
  --apply) apply ;;
  --remove) remove ;;
  --render) pub="$(box_pubkey)"; render_conf "$pub" ;;
  *) echo "usage: $0 [--print|--check|--keygen|--apply|--remove|--render]" >&2; exit 64 ;;
esac
