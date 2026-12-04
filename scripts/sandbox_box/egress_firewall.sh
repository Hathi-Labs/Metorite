#!/usr/bin/env bash
# The egress firewall of the sandbox box (task 5057, agent_sandbox.md §4.6,
# maf_coding_engine.md §7.3). It adds three layers to the broker's own rules:
#
# 1. INPUT: the rule of apps/services/orchestrator/sandbox/host_firewall.sh.
#    A packet from a sandbox egress bridge (mtr-eg-*) to an address of this
#    box drops. This script runs that file, it keeps no copy of the rule.
# 2. INPUT: a packet from the default bridge (docker0, where the broker puts
#    the proxy mtr-egress-proxy) to the SSH port or the Docker port drops.
# 3. FORWARD, chain METORITE-SBX, jumped from DOCKER-USER:
#    - a sandbox egress bridge forwards to nothing but its own bridge,
#    - from docker0, only DNS to the metadata resolver, the door upstream
#      (SANDBOX_DOOR_UPSTREAM=<ip>:<port>, optional), and public addresses
#      go out. Private ranges, CGNAT and link-local drop. So the proxy can
#      reach the allow-listed hosts and the door, and nothing inside the VPC.
#
# The allow-list of host names is the broker setting
# sandbox_egress_allow_hosts. The proxy enforces it, and this firewall
# enforces the address classes under it.
#
# Usage:
#   egress_firewall.sh --print    print the rules, change nothing (default)
#   egress_firewall.sh --check    exit 0 when every rule is in place
#   egress_firewall.sh --apply    add the rules (root, gates WS43-G1 and WS43-G4)
#   egress_firewall.sh --remove   remove the rules (root, gate WS43-G1)
#
# metorite-sandbox-firewall.service runs --apply after each Docker start,
# because dockerd rebuilds its own chains at start.
set -euo pipefail
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=common.sh
. "$here/common.sh"

readonly CHAIN=METORITE-SBX
readonly COMMENT=metorite-sandbox-box
readonly BRIDGE=docker0
readonly EGRESS_IFACE='mtr-eg-+'
readonly METADATA=169.254.169.254
readonly PRIVATE_NETS=(10.0.0.0/8 172.16.0.0/12 192.168.0.0/16 100.64.0.0/10 169.254.0.0/16)
readonly HOST_PORTS=22,2375,2376

host_firewall() {
  local f
  for f in "$here/host_firewall.sh" \
           "$here/../../apps/services/orchestrator/sandbox/host_firewall.sh"; do
    if [[ -f "$f" ]]; then printf '%s\n' "$f"; return; fi
  done
  echo "host_firewall.sh not found next to this script or in the repo" >&2
  exit 5
}

door() {
  local raw="${SANDBOX_DOOR_UPSTREAM:-}"
  [[ -z "$raw" ]] && return 0
  local ip="" port=""
  if [[ "$raw" =~ ^([0-9.]+):([0-9]{1,5})$ ]]; then
    ip="${BASH_REMATCH[1]}"; port="${BASH_REMATCH[2]}"
  fi
  if [[ -z "$ip" ]] || ! is_private_v4 "$ip" || (( 10#$port < 1 || 10#$port > 65535 )); then
    echo "refused: SANDBOX_DOOR_UPSTREAM must be <private ip>:<port>, got '$raw'" >&2
    exit 4
  fi
  printf '%s %s\n' "$ip" "$((10#$port))"
}

# One rule per line, as iptables arguments after the chain name.
chain_rules() {
  local d ip port net
  d="$(door)"
  echo "-i $EGRESS_IFACE ! -o $EGRESS_IFACE -m comment --comment $COMMENT -j DROP"
  echo "-i $BRIDGE -m conntrack --ctstate RELATED,ESTABLISHED -m comment --comment $COMMENT -j RETURN"
  echo "-i $BRIDGE -d $METADATA/32 -p udp --dport 53 -m comment --comment $COMMENT -j RETURN"
  echo "-i $BRIDGE -d $METADATA/32 -p tcp --dport 53 -m comment --comment $COMMENT -j RETURN"
  if [[ -n "$d" ]]; then
    read -r ip port <<<"$d"
    echo "-i $BRIDGE -d $ip/32 -p tcp --dport $port -m comment --comment $COMMENT -j RETURN"
  fi
  for net in "${PRIVATE_NETS[@]}"; do
    echo "-i $BRIDGE -d $net -m comment --comment $COMMENT -j DROP"
  done
  echo "-m comment --comment $COMMENT -j RETURN"
}

input_rule() {
  echo "INPUT -i $BRIDGE -p tcp -m multiport --dports $HOST_PORTS -m comment --comment $COMMENT -j DROP"
}

jump_rule() {
  echo "DOCKER-USER -m comment --comment $COMMENT -j $CHAIN"
}

print_rules() {
  echo "iptables -N $CHAIN"
  chain_rules | sed "s/^/iptables -A $CHAIN /"
  echo "iptables -I $(jump_rule)"
  echo "iptables -I $(input_rule)"
  bash "$(host_firewall)" --print
}

apply() {
  need_gate WS43-G1
  need_gate WS43-G4
  need_root --apply
  iptables -S DOCKER-USER >/dev/null 2>&1 || {
    echo "DOCKER-USER chain missing: start Docker first" >&2; exit 6; }
  iptables -N "$CHAIN" 2>/dev/null || iptables -F "$CHAIN"
  local line
  while IFS= read -r line; do
    # shellcheck disable=SC2086
    iptables -A "$CHAIN" $line
  done < <(chain_rules)
  # shellcheck disable=SC2046
  iptables -C $(jump_rule) 2>/dev/null || iptables -I $(jump_rule)
  # shellcheck disable=SC2046
  iptables -C $(input_rule) 2>/dev/null || iptables -I $(input_rule)
  bash "$(host_firewall)" --apply
  # Outside the unit, install the unit and its env once, so a Docker restart
  # puts the rules back. systemd sets INVOCATION_ID inside the unit.
  if [[ -z "${INVOCATION_ID:-}" && -f "$here/units/metorite-sandbox-firewall.service" ]]; then
    install -d -m 0755 "$SANDBOX_BOX_ETC"
    printf 'SANDBOX_DOOR_UPSTREAM=%s\n' "${SANDBOX_DOOR_UPSTREAM:-}" >"$SANDBOX_BOX_ETC/firewall.env"
    install -m 0644 "$here/units/metorite-sandbox-firewall.service" \
      /etc/systemd/system/metorite-sandbox-firewall.service
    systemctl daemon-reload
    systemctl enable metorite-sandbox-firewall.service >/dev/null
  fi
}

remove() {
  need_gate WS43-G1
  need_root --remove
  # shellcheck disable=SC2046
  while iptables -C $(jump_rule) 2>/dev/null; do iptables -D $(jump_rule); done
  # shellcheck disable=SC2046
  while iptables -C $(input_rule) 2>/dev/null; do iptables -D $(input_rule); done
  iptables -F "$CHAIN" 2>/dev/null || true
  iptables -X "$CHAIN" 2>/dev/null || true
  bash "$(host_firewall)" --remove
}

check() {
  local line want have fail=0
  want="$(chain_rules | wc -l)"
  have="$(iptables -S "$CHAIN" 2>/dev/null | grep -c "^-A $CHAIN " || true)"
  if [[ "$want" != "$have" ]]; then
    echo "FAIL chain $CHAIN holds $have rules, the script makes $want" >&2; fail=1
  fi
  while IFS= read -r line; do
    # shellcheck disable=SC2086
    iptables -C "$CHAIN" $line 2>/dev/null || { echo "FAIL missing: $line" >&2; fail=1; }
  done < <(chain_rules)
  # shellcheck disable=SC2046
  iptables -C $(jump_rule) 2>/dev/null || { echo "FAIL no DOCKER-USER jump" >&2; fail=1; }
  # shellcheck disable=SC2046
  iptables -C $(input_rule) 2>/dev/null || { echo "FAIL no docker0 INPUT rule" >&2; fail=1; }
  bash "$(host_firewall)" --check || fail=1
  (( fail == 0 )) && echo "PASS egress firewall"
  return "$fail"
}

door >/dev/null
case "${1:---print}" in
  --print) print_rules ;;
  --check) check ;;
  --apply) apply ;;
  --remove) remove ;;
  *) echo "usage: $0 [--print|--check|--apply|--remove]" >&2; exit 64 ;;
esac
