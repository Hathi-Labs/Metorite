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
# the box. The broker runs on this host (acb-gateway.service), so its packets
# to the box leave wg-sbx with the source 10.77.0.1.
# The names below are lower case on purpose: they are script constants, not
# env reads (tests/unit/test_integrations_env_hardening.py scans this dir).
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
#   sandbox_wireguard.sh --preflight  exit 0 when no address or route on this
#                                   host clashes with the link (read-only)
# It sources scripts/sandbox_box/common.sh: copy both, keeping the two paths.
# Fence: tests/unit/test_sandbox_box_scripts.py (SBX-F34).
set -euo pipefail
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=../../scripts/sandbox_box/common.sh
. "$here/../../scripts/sandbox_box/common.sh"

readonly wg_iface=wg-sbx
readonly wg_port=51820
readonly gw_tun=10.77.0.1
readonly box_tun=10.77.0.2
readonly box_ip=10.40.32.2
readonly ufw_note=metorite-sandbox-wg
# A live link renews its handshake every 120 to 205 s, so 300 s leaves room.
readonly stale_after=300
# The dir can move for the fence test only (stub tools, no root).
readonly wg_dir="${SANDBOX_BOX_WG_DIR:-/etc/wireguard}"
readonly key_file="$wg_dir/$wg_iface.key"
readonly conf_file="$wg_dir/$wg_iface.conf"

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
# The private key is in $key_file (0600). PostUp loads it, so this file holds none.
[Interface]
Address = $gw_tun/32
ListenPort = $wg_port
PostUp = wg set %i private-key $key_file

[Peer]
PublicKey = $1
AllowedIPs = $box_tun/32, $box_ip/32
CONF
}

print_plan() {
  cat <<PLAN
key: $key_file (0600 root), made here once, never printed
config: $conf_file (0600 root), interface $wg_iface, address $gw_tun/32, listen UDP $wg_port
peer: aroh-sandbox-1, AllowedIPs $box_tun/32 and $box_ip/32, no endpoint (the box dials)
ufw: allow in UDP $wg_port from \$SANDBOX_WG_BOX_NAT_IP only, comment $ufw_note
service: wg-quick@$wg_iface, enabled
PLAN
}

keygen() {
  local old_umask
  need_gate SBX-G10
  need_root --keygen
  if [[ ! -s "$key_file" ]]; then
    command -v wg >/dev/null || { apt-get update -qq && apt-get install -y -qq wireguard-tools >/dev/null; }
    old_umask="$(umask)"; umask 077
    install -d -m 0700 "$wg_dir"
    install -m 0600 -o root -g root /dev/null "$key_file"
    wg genkey >"$key_file"
    umask "$old_umask"
    chmod 0600 "$key_file"; chown root:root "$key_file"
    echo "key made on the gateway (not printed)"
  fi
  local pub
  pub="$(wg pubkey <"$key_file")"
  is_wg_key "$pub" || { echo "cannot read the public key" >&2; exit 1; }
  printf 'gateway public key: %s\n' "$pub"
}

# Refuse when a tunnel address or the box address is on this host, or a
# route (exact or covering, such as a Docker network) holds it outside wg-sbx.
no_clash() {
  local a hit
  for a in "$gw_tun" "$box_tun" "$box_ip"; do
    hit="$(ip -4 -o addr show | awk -v a="$a" -v w="$wg_iface" '{split($4, p, "/"); if (p[1] == a && $2 != w) print $2}' | head -1)"
    if [[ -n "$hit" ]]; then
      echo "refused: $a is an address of this host already, on $hit" >&2; exit 4
    fi
    hit="$(ip -4 route show match "$a" | grep -v '^default' | grep -vE " dev ${wg_iface}( |$)" | head -1 || true)"
    if [[ -n "$hit" ]]; then
      echo "refused: the route '$hit' holds $a outside $wg_iface" >&2; exit 4
    fi
  done
}

drop_ufw_rules() {
  local n
  while n="$(ufw status numbered | grep -F "# $ufw_note" | head -1 | sed -E 's/^\[ *([0-9]+)\].*/\1/')" && [[ -n "$n" ]]; do
    [[ "$n" =~ ^[0-9]+$ ]] || { echo "cannot read the ufw rule number from: $n" >&2; return 1; }
    ufw --force delete "$n" >/dev/null
  done
}

apply() {
  local pub nat tmp old_umask
  need_gate SBX-G10
  pub="$(box_pubkey)"; nat="$(nat_ip)"
  need_root --apply
  [[ -s "$key_file" ]] || { echo "no key yet: run --keygen first" >&2; exit 4; }
  no_clash
  old_umask="$(umask)"; umask 077
  tmp="$(mktemp)"
  render_conf "$pub" >"$tmp"
  umask "$old_umask"
  install -m 0600 -o root -g root "$tmp" "$conf_file"
  rm -f "$tmp"
  drop_ufw_rules
  ufw allow in proto udp from "$nat" to any port "$wg_port" comment "$ufw_note" >/dev/null
  systemctl enable "wg-quick@$wg_iface" >/dev/null 2>&1
  systemctl restart "wg-quick@$wg_iface"
  check
}

remove() {
  need_gate SBX-G10
  need_root --remove
  systemctl disable --now "wg-quick@$wg_iface" >/dev/null 2>&1 || true
  rm -f "$conf_file"
  drop_ufw_rules
  echo "removed $wg_iface and its ufw rule (the key stays in $key_file)"
}

check() {
  local fail=0 f mode hs rules
  for f in "$key_file" "$conf_file"; do
    if [[ ! -f "$f" ]]; then echo "FAIL missing $f" >&2; fail=1; continue; fi
    mode="$(stat -c '%a %U' "$f")"
    [[ "$mode" == "600 root" ]] || { echo "FAIL $f is $mode, want 600 root" >&2; fail=1; }
  done
  if [[ -f "$conf_file" ]] && grep -qi '^ *PrivateKey' "$conf_file"; then
    echo "FAIL $conf_file holds a private key" >&2; fail=1
  fi
  ip -4 -o addr show dev "$wg_iface" 2>/dev/null | grep -q " $gw_tun/32" \
    || { echo "FAIL $wg_iface is not up with $gw_tun/32" >&2; fail=1; }
  if [[ "$(wg show "$wg_iface" peers 2>/dev/null | wc -l)" != 1 ]]; then
    echo "FAIL $wg_iface must have exactly one peer" >&2; fail=1
  elif [[ "$(wg show "$wg_iface" allowed-ips 2>/dev/null | awk '{$1 = ""; sub(/^ /, ""); print}' | tr ' ' '\n' | sort | xargs)" != "$box_ip/32 $box_tun/32" ]]; then
    echo "FAIL the peer of $wg_iface must allow only $box_tun/32 and $box_ip/32" >&2; fail=1
  fi
  [[ "$(wg show "$wg_iface" listen-port 2>/dev/null)" == "$wg_port" ]] \
    || { echo "FAIL $wg_iface does not listen on UDP $wg_port" >&2; fail=1; }
  rules="$(ufw status | grep -F "$ufw_note" || true)"
  if [[ "$(grep -c . <<<"$rules")" != 1 ]] || grep -q "Anywhere" <<<"$rules"; then
    echo "FAIL want exactly one ufw rule $ufw_note, from one address" >&2; fail=1
  fi
  hs="$(wg show "$wg_iface" latest-handshakes 2>/dev/null | awk '{print $2}' | head -1)"
  if [[ -z "$hs" || "$hs" == 0 ]]; then
    echo "INFO no handshake yet: the box has not dialed in"
  elif (( $(date +%s) - hs > stale_after )); then
    echo "FAIL last handshake $(( $(date +%s) - hs )) s ago: the box stopped dialing in (a new NAT address?)" >&2; fail=1
  else
    echo "INFO last handshake $(( $(date +%s) - hs )) s ago"
  fi
  (( fail == 0 )) && echo "PASS wireguard $wg_iface on the gateway ($gw_tun, UDP $wg_port from one source)"
  return "$fail"
}

case "${1:---print}" in
  --print) print_plan ;;
  --check) check ;;
  --keygen) keygen ;;
  --apply) apply ;;
  --remove) remove ;;
  --preflight) no_clash; echo "PASS no clash with $gw_tun, $box_tun or $box_ip" ;;
  --render) pub="$(box_pubkey)"; render_conf "$pub" ;;
  *) echo "usage: $0 [--print|--check|--keygen|--apply|--remove|--render|--preflight]" >&2; exit 64 ;;
esac
