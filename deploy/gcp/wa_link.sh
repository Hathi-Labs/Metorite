#!/usr/bin/env bash
# ════════════════════════════════════════════════════════════════════════════
# The WhatsApp link service on an Aroh VM (AROH-WA, task 6398).
#
# The service is apps/services/wa_group_trial: one linked device for each org,
# and it posts only the answer to a tag (project-docs/specs/team_chats.md section 7.12). The
# shared script deploy/hostinger/wa_group_trial.sh builds it and makes its
# user, its store key, its env file and its unit. This file is the Aroh part
# only: the switch, the start, the stop and the evidence. Root runs it from
# the root clone, and it gives the shared script the root clone as APP_DIR.
#
# The switch is the metadata key aroh-wa-link (AROH_WA_LINK of the conf file,
# written by `infra.sh configure`). A missing key is `off`. This file is the
# ONE Aroh script that enables or starts the unit, and only after the switch
# reads `on` (the TR10 act on Aroh, team_chats.md section 7.12).
#
#   wa_link.sh secret   render_env.sh: make the key and the env file when they
#                       do not exist, then print the secret on stdout, and
#                       nothing else. The render writes it into the gateway
#                       env when the env opens the door (render_env.sh).
#   wa_link.sh apply    deploy.sh, after the gateway is up. With `on`: build
#                       when the source changed, install, check the metadata
#                       deny, enable, and restart only when the binary, a
#                       unit file or the env file changed, or when the unit
#                       started before a unit file. With `off`: stop and
#                       disable a unit. It never stops the deploy. It prints
#                       one line:
#     AROH-WA state=active sha=<sha> action=<kept|restarted|started> devices=<n> connected=<n> door=open egress=<ok|fail> metadata=denied
#     AROH-WA state=degraded reason=door-<closed|missing|differs> sha=<sha> action=... door=<...> ...
#     AROH-WA state=off
#     AROH-WA state=failed reason=<step> [rc=<code>|exit=<code>] sha=<sha>
#
# `door` names the door of the gateway: open (the gateway holds the secret of
# the service), closed (a connect flag of the env opens no org, so the
# render wrote no secret), missing (the flags open an org and the secret is
# not there) or differs. While the door is not open, the gateway answers a plain 404, and
# the service holds each message. No field name holds the word "secret": the
# redact filter of aroh-ops-agent.sh would blank its value.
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
WA_BIN="${AROH_WA_BIN:-/usr/local/lib/acb-wa-group-trial/wa_group_trial}"
WA_SYSTEMD="${AROH_WA_SYSTEMD:-/etc/systemd/system}"
# The fingerprint of the binary and the unit files that the running unit
# started with. Root only, and hidden from the unit (60-aroh-wa-link.conf).
WA_APPLIED="${AROH_WA_APPLIED:-/usr/local/lib/aroh/wa-link.applied}"
WA_SHARED="$HOSTINGER_DIR/wa_group_trial.sh"
WA_DROPINS="$GCP_DIR/units/acb-wa-group-trial.service.d"
# The Go image of the build, by digest: a tag can move, and the build then
# changes with no code change (task 6404). Keep the tag the same as go_image
# of the shared script. To bump it, read the index digest with
#   docker buildx imagetools inspect golang:<version>
WA_GO_IMAGE="golang:1.26.12@sha256:32e4116251cf38ec753a68834050bf4c973d3fd6678ffc02a0d932d1bcd4b0f3"
WA_DENY="169.254.169.254/32 fd20:ce::254/128"
# The host that whatsmeow opens a socket to.
WA_PROBE_URL=https://web.whatsapp.com/

# shared CMD: the shared script, with the root clone as its source. It builds
# only when the git tree of the service changed. The app env gets no line
# from it: the render writes the line. The unit gets the Aroh drop-ins. A
# build that hangs ends after 25 minutes.
shared() {
  APP_DIR="$SRC" WA_APP_ENV=none WA_UNIT_DROPINS="$WA_DROPINS" WA_BUILD=if-changed \
    WA_GO_IMAGE="$WA_GO_IMAGE" \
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

# door: open, closed, missing or differs (the header). It never prints a value.
door() {
  local mine theirs
  mine="$(val WA_GROUP_TRIAL_SECRET "$WA_ETC/env")"
  theirs="$(val WA_GROUP_TRIAL_SECRET "$APP/.env")"
  if [ -n "$theirs" ]; then
    if [ "$theirs" = "$mine" ]; then printf open; else printf differs; fi
  elif ! opens_an_org "$(val TEAM_CHATS_CONNECT_ORGS "$APP/.env")" || ! opens_an_org "$(val TEAM_CHATS_ORGS "$APP/.env")"; then
    printf closed
  else
    printf missing
  fi
}

# fingerprint: one sha-256 over the binary, the unit file, its drop-ins and
# the env file of the service, with the name of each file. A file that is not
# there adds nothing. The env file is in it, so a new secret restarts the unit.
fingerprint() {
  local f
  for f in "$WA_BIN" "$WA_SYSTEMD/$WA_UNIT.service" "$WA_SYSTEMD/$WA_UNIT.service.d"/*.conf "$WA_ETC/env"; do
    [ -f "$f" ] || continue
    printf '%s\n' "${f##*/}"
    cat "$f"
  done | sha256sum | cut -c1-64
}

# started_before_files: 0 when the running unit started before one of its
# unit files took its place. A write and a rename each set the ctime of a
# file, and the shared script leaves a file that did not change as it is. So
# a unit that a boot started while a drop-in was away restarts here, even
# when its fingerprint is the same. 1 when systemd gives no start time.
started_before_files() {
  local started f c
  started="$(systemctl show -p ActiveEnterTimestamp --timestamp=unix --value "$WA_UNIT" 2>/dev/null || true)"
  started="${started#@}"
  started="${started%%.*}"
  [[ "$started" =~ ^[0-9]+$ ]] || return 1
  for f in "$WA_SYSTEMD/$WA_UNIT.service" "$WA_SYSTEMD/$WA_UNIT.service.d"/*.conf; do
    [ -f "$f" ] || continue
    c="$(stat -c %Z "$f" 2>/dev/null)" || continue
    [[ "$c" =~ ^[0-9]+$ ]] || continue
    [ "$c" -le "$started" ] || return 0
  done
  return 1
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
  local sw rc=0 sha code exit_code deny egress=fail metadata=open install_rc=0 fp action d state reason=""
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
  shared install >&2 || install_rc=$?
  # The deny check runs on EVERY path, a failed install too. The reload makes
  # systemd read the files on the disk, as a boot does.
  systemctl daemon-reload >/dev/null 2>&1 || true
  if [ -f "$WA_SYSTEMD/$WA_UNIT.service" ]; then
    deny="$(systemctl show -p IPAddressDeny --value "$WA_UNIT" 2>/dev/null || true)"
    if [[ "$deny" != *169.254.169.254/32* || "$deny" != *fd20:ce::254/128* ]]; then
      # A unit with no deny must not run, and must not start at the next boot.
      systemctl disable --now "$WA_UNIT" >/dev/null 2>&1 || true
      note "$WA_UNIT has no metadata deny. It is stopped and disabled."
      printf 'AROH-WA state=failed reason=metadata-deny sha=%s\n' "$sha"
      return 0
    fi
  fi
  if [ "$install_rc" != 0 ]; then
    # The unit keeps its deny and its old binary, as systemd left it.
    note "the install of $WA_UNIT failed (rc $install_rc). The deploy goes on."
    printf 'AROH-WA state=failed reason=install rc=%s sha=%s\n' "$install_rc" "$sha"
    return 0
  fi
  rc=0
  systemctl enable "$WA_UNIT" >/dev/null 2>&1 || rc=$?
  if [ "$rc" != 0 ]; then
    printf 'AROH-WA state=failed reason=enable rc=%s sha=%s\n' "$rc" "$sha"
    return 0
  fi

  # Each restart makes every paired device connect to WhatsApp again (TR8),
  # and the unit allows five starts in one hour. So a deploy restarts the unit
  # only when the binary, a unit file or the env file changed, or when the
  # running unit is older than a unit file.
  fp="$(fingerprint)"
  if systemctl is-active --quiet "$WA_UNIT"; then
    if [ "$fp" = "$(cat "$WA_APPLIED" 2>/dev/null || true)" ] && ! started_before_files; then
      action=kept
    else
      action=restarted
      systemctl restart "$WA_UNIT" || rc=$?
    fi
  else
    action=started
    systemctl start "$WA_UNIT" || rc=$?
  fi
  if [ "$action" != kept ]; then
    # Type=simple: the start returns at once. A failed start shows as
    # `activating` (the wait of RestartSec) or `failed`.
    [ "$rc" != 0 ] || sleep 5
    if [ "$rc" != 0 ] || ! systemctl is-active --quiet "$WA_UNIT"; then
      exit_code="$(systemctl show -p ExecMainStatus --value "$WA_UNIT" 2>/dev/null || true)"
      note "$WA_UNIT did not come up. The deploy goes on. Exit 78 is a missing or unsafe setting."
      printf 'AROH-WA state=failed reason=start exit=%s sha=%s\n' "${exit_code:-none}" "$sha"
      return 0
    fi
    install -d -m 0755 "$(dirname "$WA_APPLIED")"
    (umask 077 && printf '%s\n' "$fp" > "$WA_APPLIED")
  fi

  # The proof of the egress: a DynamicUser with the same deny reaches
  # WhatsApp through the external IP of the VM, and gets no answer from the
  # metadata server.
  code="$(probe "$WA_PROBE_URL")" || true
  [[ "$code" =~ ^[23][0-9][0-9]$ ]] && egress=ok
  rc=0
  probe -H 'Metadata-Flavor: Google' http://169.254.169.254/ >/dev/null || rc=$?
  case "$rc" in 7|28) metadata=denied ;; esac
  if [ "$metadata" != denied ]; then
    systemctl disable --now "$WA_UNIT" >/dev/null 2>&1 || true
    note "a DynamicUser with the deny still reaches the metadata server (curl exit $rc). $WA_UNIT is stopped and disabled."
    printf 'AROH-WA state=failed reason=metadata-open sha=%s\n' "$sha"
    return 0
  fi
  [ "$egress" = ok ] || note "the probe got no answer from $WA_PROBE_URL (HTTP ${code:-000}). The service runs, and it cannot reach WhatsApp."
  d="$(door)"
  state=active
  if [ "$d" != open ]; then
    state=degraded
    reason=" reason=door-$d"
    note "the door of the gateway is $d: the gateway answers a plain 404, and the service holds each message."
  fi
  printf 'AROH-WA state=%s%s sha=%s action=%s %s door=%s egress=%s metadata=%s\n' \
    "$state" "$reason" "$sha" "$action" "$(count_devices)" "$d" "$egress" "$metadata"
  return 0
}

case "${1:-}" in
  secret) cmd_secret ;;
  apply) cmd_apply ;;
  *) fail "usage: wa_link.sh secret | apply" ;;
esac
