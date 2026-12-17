#!/usr/bin/env bash
# ════════════════════════════════════════════════════════════════════════════
# The WhatsApp link service on an Aroh VM (AROH-WA, task 6398).
#
# The service is apps/services/wa_group_trial: one linked device for each org,
# and it only listens (project-docs/specs/team_chats.md section 7.12). The
# shared script deploy/hostinger/wa_group_trial.sh builds it and makes its
# user, its store key, its env file and its unit. This file is the Aroh part
# only: the switch, the start, the stop and the evidence. Root runs it from
# the root clone, and it gives the shared script the root clone as APP_DIR.
#
# The switch is the metadata key aroh-wa-link (AROH_WA_LINK of the conf file,
# written by `infra.sh configure`). A missing key is `off`.
#
#   wa_link.sh secret   render_env.sh: make the key and the env file when they
#                       are missing, then print the secret on stdout, and
#                       nothing else. The render writes it into the gateway
#                       env, so the two halves hold the same secret.
#   wa_link.sh apply    deploy.sh, after the gateway is up: with `on`, build,
#                       install, enable and restart the unit. With `off`, stop
#                       and disable a unit that runs. It never stops the
#                       deploy. It prints one line:
#     AROH-WA state=active sha=<sha> devices=<n> connected=<n> gateway_secret=<match|missing|differs> egress=<ok|fail> metadata=<denied|open>
#     AROH-WA state=off
#     AROH-WA state=failed reason=<step> [exit=<code>]
#
# The secret and the store key live in /etc/acb-wa-group-trial (root, 0600)
# on the disk of the VM. A boot and a release keep them, so a paired number
# stays paired. A new disk loses them, and each admin scans again.
# No line prints a secret, a key, a phone, a name or a message.
# Fence: tests/unit/test_aroh_wa_link.py.
# ════════════════════════════════════════════════════════════════════════════
set -euo pipefail
# shellcheck source=deploy/gcp/lib.sh
. "$(dirname "${BASH_SOURCE[0]}")/lib.sh"
require_aroh_vm

# The paths of the shared script and of its unit. A test sets them.
WA_UNIT="${AROH_WA_UNIT:-acb-wa-group-trial}"
WA_ETC="${AROH_WA_ETC:-/etc/acb-wa-group-trial}"
WA_STATE="${AROH_WA_STATE:-/var/lib/acb-wa-group-trial}"
WA_SHARED="$HOSTINGER_DIR/wa_group_trial.sh"
WA_DROPINS="$GCP_DIR/units/acb-wa-group-trial.service.d"
WA_DENY="169.254.169.254/32 fd20:ce::254/128"
# The host that whatsmeow opens a socket to.
WA_PROBE_URL=https://web.whatsapp.com/

# shared CMD: the shared script, with the root clone as its source. The app
# env gets no line from it: the render writes the line at each render. The
# unit gets the Aroh drop-ins. A build that hangs ends after 25 minutes.
shared() {
  APP_DIR="$SRC" WA_APP_ENV=none WA_UNIT_DROPINS="$WA_DROPINS" \
    timeout -k 30 1500 bash "$WA_SHARED" "$1"
}

# switch: `on` or `off`. 1 when the metadata gives no clear answer, 2 when
# the key holds another value.
switch() {
  local v
  v="$(md_key instance/attributes/aroh-wa-link)" || return 1
  case "${v:-off}" in on|off) printf '%s' "${v:-off}" ;; *) return 2 ;; esac
}

# count_devices: the folders of the devices, and how many say connected. The
# state files hold counts and short codes only (state.go).
count_devices() {
  local f n=0 c=0
  for f in "$WA_STATE"/devices/*/state.json; do
    [ -f "$f" ] || continue
    n=$((n + 1))
    if grep -qE '"connected": *true' "$f"; then c=$((c + 1)); fi
  done
  printf 'devices=%s connected=%s' "$n" "$c"
}

# gateway_secret: does the env of the live gateway hold the secret of the
# service? It prints match, missing or differs, and never a value.
gateway_secret() {
  local mine theirs
  mine="$(val WA_GROUP_TRIAL_SECRET "$WA_ETC/env")"
  theirs="$(val WA_GROUP_TRIAL_SECRET "$APP/.env")"
  if [ -z "$theirs" ]; then printf missing
  elif [ "$theirs" = "$mine" ]; then printf match
  else printf differs
  fi
}

# probe ARGS: curl as a fresh DynamicUser with the deny of the unit. It
# prints the HTTP code, or 000. It returns the exit code of curl.
probe() {
  systemd-run --wait --pipe --quiet -p DynamicUser=yes -p "IPAddressDeny=$WA_DENY" \
    "$(command -v curl)" -sS -o /dev/null -w '%{http_code}' -m 10 "$@" </dev/null 2>/dev/null
}

cmd_secret() {
  local v
  # The shared script prints its notes on stdout. Only the secret goes there.
  shared files >&2 || fail "wa_link: the key and the env file could not be made"
  v="$(val WA_GROUP_TRIAL_SECRET "$WA_ETC/env")"
  [[ "$v" =~ ^[0-9a-f]{64}$ ]] || fail "wa_link: $WA_ETC/env holds no valid secret"
  printf '%s' "$v"
}

# cmd_apply: each step checks its own result, and the command ends with 0.
cmd_apply() {
  local sw rc=0 sha reason="" code exit_code deny egress=fail metadata=open
  sha="$(src_sha | cut -c1-12)"
  sw="$(switch)" || rc=$?
  if [ "$rc" != 0 ]; then
    # No change: a unit that runs keeps running, and one that is off stays off.
    note "aroh-wa-link gave no clear value (rc $rc). Nothing changed."
    printf 'AROH-WA state=failed reason=switch\n'
    return 0
  fi

  if [ "$sw" = off ]; then
    if systemctl is-enabled --quiet "$WA_UNIT" 2>/dev/null || systemctl is-active --quiet "$WA_UNIT" 2>/dev/null; then
      systemctl disable --now "$WA_UNIT" >/dev/null 2>&1 || true
      note "aroh-wa-link is off: $WA_UNIT is stopped and disabled. Its key, its secret and its devices stay."
    fi
    if systemctl is-active --quiet "$WA_UNIT" 2>/dev/null; then
      printf 'AROH-WA state=failed reason=stop\n'
    else
      printf 'AROH-WA state=off\n'
    fi
    return 0
  fi

  say "The WhatsApp link service (aroh-wa-link is on)"
  if ! shared install >&2; then
    reason=install
  else
    deny="$(systemctl show -p IPAddressDeny --value "$WA_UNIT" 2>/dev/null || true)"
    if [[ "$deny" != *169.254.169.254/32* || "$deny" != *fd20:ce::254/128* ]]; then
      reason="metadata-deny"
    elif ! systemctl enable "$WA_UNIT" >/dev/null 2>&1; then
      reason=enable
    elif ! systemctl restart "$WA_UNIT"; then
      reason=start
    else
      # Type=simple: the restart returns at once. A failed start shows as
      # `activating` (the wait of RestartSec) or `failed`.
      sleep 5
      systemctl is-active --quiet "$WA_UNIT" || reason=start
    fi
  fi
  if [ -n "$reason" ]; then
    # A unit with no deny must not run. Any other failure leaves the unit as
    # systemd left it: Restart= and the start limit decide.
    [ "$reason" != metadata-deny ] || systemctl stop "$WA_UNIT" >/dev/null 2>&1 || true
    exit_code="$(systemctl show -p ExecMainStatus --value "$WA_UNIT" 2>/dev/null || true)"
    note "$WA_UNIT did not come up (step $reason). The deploy goes on. Exit 78 is a missing or unsafe setting."
    printf 'AROH-WA state=failed reason=%s exit=%s sha=%s\n' "$reason" "${exit_code:-none}" "$sha"
    return 0
  fi

  # The proof of the egress: a DynamicUser with the same deny reaches
  # WhatsApp through Cloud NAT, and gets no answer from the metadata server.
  code="$(probe "$WA_PROBE_URL")" || true
  [[ "$code" =~ ^[23][0-9][0-9]$ ]] && egress=ok
  rc=0
  probe -H 'Metadata-Flavor: Google' http://169.254.169.254/ >/dev/null || rc=$?
  case "$rc" in 7|28) metadata=denied ;; esac
  if [ "$metadata" != denied ]; then
    systemctl stop "$WA_UNIT" >/dev/null 2>&1 || true
    note "a DynamicUser with the deny still reaches the metadata server (curl exit $rc). $WA_UNIT is stopped."
    printf 'AROH-WA state=failed reason=metadata-open sha=%s\n' "$sha"
    return 0
  fi
  [ "$egress" = ok ] || note "the probe got no answer from $WA_PROBE_URL (HTTP ${code:-000}). The service runs, and it cannot reach WhatsApp."
  printf 'AROH-WA state=active sha=%s %s gateway_secret=%s egress=%s metadata=%s\n' \
    "$sha" "$(count_devices)" "$(gateway_secret)" "$egress" "$metadata"
  return 0
}

case "${1:-}" in
  secret) cmd_secret ;;
  apply) cmd_apply ;;
  *) fail "usage: wa_link.sh secret | apply" ;;
esac
