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
#    - a sandbox egress bridge forwards only to an mtr-eg-* bridge. Docker's
#      own isolation of --internal networks keeps one bridge from another,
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
# --apply installs the drop-in docker.service.d/metorite-firewall.conf. It runs
# the copy in /opt/metorite-sandbox-box/firewall as ExecStartPre (so Docker
# does not start when the rules fail) and again as ExecStartPost.
set -euo pipefail
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=common.sh
. "$here/common.sh"

readonly CHAIN=METORITE-SBX
readonly TMP_CHAIN=METORITE-SBX-NEW
readonly DROPIN="${SANDBOX_BOX_DROPIN:-/etc/systemd/system/docker.service.d/metorite-firewall.conf}"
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
  echo "ip6tables -I $(input_rule)"
  bash "$(host_firewall)" --print
}

fill_chain() {
  local chain="$1" line
  iptables -N "$chain" 2>/dev/null || iptables -F "$chain"
  while IFS= read -r line; do
    # shellcheck disable=SC2086
    iptables -A "$chain" $line
  done < <(chain_rules)
}

# The rules change with no open moment: a temporary chain with the new rules
# takes the top of DOCKER-USER first, then METORITE-SBX is refilled, then the
# temporary chain goes. dockerd never flushes DOCKER-USER, so this also runs
# before dockerd starts (ExecStartPre of the drop-in), and makes the chain if
# it is missing.
apply_rules() {
  iptables -N DOCKER-USER 2>/dev/null || true
  fill_chain "$TMP_CHAIN"
  iptables -I DOCKER-USER -m comment --comment "$COMMENT" -j "$TMP_CHAIN"
  fill_chain "$CHAIN"
  # shellcheck disable=SC2046
  iptables -C $(jump_rule) 2>/dev/null || iptables -I DOCKER-USER 2 $(jump_rule | cut -d' ' -f2-)
  while iptables -D DOCKER-USER -m comment --comment "$COMMENT" -j "$TMP_CHAIN" 2>/dev/null; do :; done
  iptables -F "$TMP_CHAIN"
  iptables -X "$TMP_CHAIN"
  local tool
  for tool in iptables ip6tables; do
    # shellcheck disable=SC2046
    "$tool" -C $(input_rule) 2>/dev/null || "$tool" -I $(input_rule)
  done
  bash "$(host_firewall)" --apply
}

apply() {
  need_gate WS43-G1
  need_gate WS43-G4
  need_root --apply
  apply_rules
  # Inside the drop-in (it sets SANDBOX_BOX_IN_DROPIN=1) the rules are all.
  [[ "${SANDBOX_BOX_IN_DROPIN:-}" == 1 ]] && return 0
  # Outside it: copy this script and its parts to a fixed dir that only this
  # gated step writes, and make Docker depend on it. A failed apply in
  # ExecStartPre stops Docker from starting (fail closed).
  local dir="$SANDBOX_BOX_LIB/firewall"
  install -d -m 0755 "$dir" "$SANDBOX_BOX_ETC" /etc/systemd/system/docker.service.d
  install -m 0644 "$here/common.sh" "$dir/common.sh"
  install -m 0755 "$here/egress_firewall.sh" "$dir/egress_firewall.sh"
  install -m 0755 "$(host_firewall)" "$dir/host_firewall.sh"
  printf 'SANDBOX_DOOR_UPSTREAM=%s\n' "${SANDBOX_DOOR_UPSTREAM:-}" >"$SANDBOX_BOX_ETC/firewall.env"
  install -m 0644 "$here/units/docker-firewall.conf" "$DROPIN"
  rm -f /etc/systemd/system/metorite-sandbox-firewall.service
  systemctl daemon-reload
}

remove() {
  need_gate WS43-G1
  need_root --remove
  local tool
  rm -f "$DROPIN"
  systemctl daemon-reload
  # shellcheck disable=SC2046
  while iptables -C $(jump_rule) 2>/dev/null; do iptables -D $(jump_rule); done
  for tool in iptables ip6tables; do
    # shellcheck disable=SC2046
    while "$tool" -C $(input_rule) 2>/dev/null; do "$tool" -D $(input_rule); done
  done
  iptables -F "$CHAIN" 2>/dev/null || true
  iptables -X "$CHAIN" 2>/dev/null || true
  bash "$(host_firewall)" --remove
}

check() {
  local line want have tool fail=0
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
  for tool in iptables ip6tables; do
    # shellcheck disable=SC2046
    "$tool" -C $(input_rule) 2>/dev/null || { echo "FAIL no docker0 $tool INPUT rule" >&2; fail=1; }
  done
  [[ -f "$DROPIN" ]] || { echo "FAIL no $DROPIN: Docker can start with no firewall" >&2; fail=1; }
  bash "$(host_firewall)" --check || fail=1
  (( fail == 0 )) && echo "PASS egress firewall"
  return "$fail"
}

# The recorded door (firewall.env, written by --apply) holds when the caller
# does not set SANDBOX_DOOR_UPSTREAM. So a later push keeps the door, and
# --check compares with what is on the box. The file is read as data, never
# sourced. To clear the door, set SANDBOX_DOOR_UPSTREAM to an empty value.
if [[ -z "${SANDBOX_DOOR_UPSTREAM+set}" && -f "$SANDBOX_BOX_ETC/firewall.env" ]]; then
  SANDBOX_DOOR_UPSTREAM="$(sed -n 's/^SANDBOX_DOOR_UPSTREAM=//p' "$SANDBOX_BOX_ETC/firewall.env" | head -1)"
fi
door >/dev/null
case "${1:---print}" in
  --print) print_rules ;;
  --check) check ;;
  --apply) apply ;;
  --remove) remove ;;
  *) echo "usage: $0 [--print|--check|--apply|--remove]" >&2; exit 64 ;;
esac
