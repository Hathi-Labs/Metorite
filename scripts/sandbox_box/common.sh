#!/usr/bin/env bash
# Shared helpers of scripts/sandbox_box (task 5057, agent_sandbox.md §4.6).
# Source it, do not run it.
#
# The gate guard. Each step that changes the box under an owner gate
# (work_plan.md §6.1, agent_sandbox.md §13, maf_coding_engine.md §12) runs
# only when SANDBOX_BOX_GATE_OK names that gate, for example
#   SANDBOX_BOX_GATE_OK=WS43-G2 bash build_image.sh --apply
# An agent sets it only after the owner said yes to that gate on the task.
# No grant of .claude/OWNER_GRANTS.md opens these gates. The read-only
# modes (--print, --check) never need it.
# Fence: tests/unit/test_sandbox_box_scripts.py.

# shellcheck disable=SC2034  # used by the scripts that source this file
SANDBOX_BOX_ETC=/etc/metorite-sandbox
# shellcheck disable=SC2034
SANDBOX_BOX_LIB=/opt/metorite-sandbox-box

need_gate() {
  local gate="$1" have=",${SANDBOX_BOX_GATE_OK:-},"
  if [[ "$have" != *",$gate,"* ]]; then
    echo "refused: this step is owner gate $gate." >&2
    echo "Set SANDBOX_BOX_GATE_OK=$gate only after the owner's yes on the task." >&2
    exit 3
  fi
}

need_root() {
  if [[ "$(id -u)" != "0" ]]; then
    echo "$(basename "$0"): $1 needs root" >&2
    exit 2
  fi
}

# The internal IPv4 address of the box (aroh-sandbox-1: 10.40.32.2), on the
# interface of the default route.
# SANDBOX_BOX_ADDR overrides it. A public address refuses.
box_addr() {
  local addr="${SANDBOX_BOX_ADDR:-}"
  if [[ -z "$addr" ]]; then
    # The address of the default-route interface: docker0 and the mtr-eg-*
    # bridges have global addresses too.
    local dev
    dev="$(ip -4 route show default | awk '{for (i = 1; i < NF; i++) if ($i == "dev") print $(i + 1)}' | head -1)"
    addr="$(ip -4 -o addr show dev "$dev" scope global | awk '{print $4}' | cut -d/ -f1 | head -1)"
  fi
  if ! is_private_v4 "$addr"; then
    echo "refused: '$addr' is not a private IPv4 address" >&2
    exit 4
  fi
  printf '%s\n' "$addr"
}

is_private_v4() {
  local a="$1" o1 o2
  [[ "$a" =~ ^([0-9]{1,3})\.([0-9]{1,3})\.[0-9]{1,3}\.[0-9]{1,3}$ ]] || return 1
  o1=$((10#${BASH_REMATCH[1]})); o2=$((10#${BASH_REMATCH[2]}))
  (( o1 == 10 )) && return 0
  (( o1 == 172 && o2 >= 16 && o2 <= 31 )) && return 0
  (( o1 == 192 && o2 == 168 )) && return 0
  (( o1 == 100 && o2 >= 64 && o2 <= 127 )) && return 0
  return 1
}

# A routable public IPv4 address: not private, not loopback, link-local,
# CGNAT, "this network", multicast or reserved.
is_public_v4() {
  local a="$1" o1 o2 o3 o4
  [[ "$a" =~ ^([0-9]{1,3})\.([0-9]{1,3})\.([0-9]{1,3})\.([0-9]{1,3})$ ]] || return 1
  o1=$((10#${BASH_REMATCH[1]})); o2=$((10#${BASH_REMATCH[2]}))
  o3=$((10#${BASH_REMATCH[3]})); o4=$((10#${BASH_REMATCH[4]}))
  (( o1 <= 255 && o2 <= 255 && o3 <= 255 && o4 <= 255 )) || return 1
  is_private_v4 "$a" && return 1
  (( o1 == 0 || o1 == 127 || o1 >= 224 )) && return 1
  (( o1 == 169 && o2 == 254 )) && return 1
  return 0
}

# A WireGuard key in base64: 32 bytes, so 43 characters and one '='.
is_wg_key() {
  [[ "$1" =~ ^[A-Za-z0-9+/]{42}[AEIMQUYcgkosw048]=$ ]]
}
