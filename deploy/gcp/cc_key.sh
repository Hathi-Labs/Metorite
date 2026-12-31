#!/usr/bin/env bash
# ════════════════════════════════════════════════════════════════════════════
# The deployment key of the Console on an Aroh box (task 5999).
#
# deploy.sh step 5b runs it as root, after the databases (step 5) and before
# the services (step 7). It does nothing unless the metadata key
# aroh-cc-deployment-key is exactly `on`. infra.sh writes that key from
# AROH_CC_DEPLOYMENT_KEY (gcp.prod.conf).
#
# Why: with the org key (cc_live_) every tenant of the box bills ONE Console
# organization, Dewin's. The deployment key (cc_depl_) names the box, and the
# Console derives the organization from placement and membership. So:
#
#   1. The key. /etc/aroh/cc-deployment-key holds the token, root 0600. When
#      the file is missing, or its key is no longer live on this box with the
#      capabilities below, the box mints a new key with
#      customer_console.deployment_keys mint. The token goes from the stdout of
#      that command straight into the root-only file. It is never printed, and
#      it is never on a command line. Ishaan approved this mint (D270, task
#      5999, 2026-12-14).
#   2. The members. scripts/aroh_console_ai_arm.py mirrors the members of
#      each tenant org into its OWN Console org, as on Metorite (task 6350).
#      Dewin (aroh-cc-key-org) keeps the org of the org key. The Kaveri demo
#      (when aroh-demo-playground-prod is on) maps to the Console org with its
#      slug, and the Console's provision door makes it when it is missing.
#      The tool deletes the old Kaveri rows in Dewin's org. It proves that
#      the members resolve to exactly one org with AI. A member who also has a
#      second org is counted as skipped (task 7300). Dewin may have such a
#      member only when aroh-operator-org-aliases names its Console org. Only Dewin decides about the key. When
#      Kaveri does not pass, a `not-proven` line names it. A key that a new
#      key replaces is revoked.
#   3. The state. Only when that proof passes does it write
#      /run/aroh/cc-ai-arm with the word `armed`. render_env.sh renders the
#      deployment key and CUSTOMER_CONSOLE_ROUTER_USES_DEPLOYMENT_KEY=true only
#      then, and then it stops rendering the org key. In every other case the
#      org key stays, so chat never breaks on a blank or unproven key.
#
# A failure here never stops the deploy: the box keeps the org key and the
# line AROH-CC-KEY says why.
#
# Fence: tests/unit/test_aroh_console_ai_arm.py.
# ════════════════════════════════════════════════════════════════════════════
set -euo pipefail
# shellcheck source=deploy/gcp/lib.sh
. "$(dirname "${BASH_SOURCE[0]}")/lib.sh"
require_aroh_vm
# shellcheck source=deploy/gcp/envfile.sh
. "$GCP_DIR/envfile.sh"
umask 077

#: The capabilities of the key: resolve, serve for the Router,
#: member_admin so that an invite mirrors the new member onto the Console
#: (acb_auth.console_resolve.invite_member_on_console), and seat_admin so
#: that an admin's Seats tab in the app reads and moves seats (the
#: seat_*_on_console calls). Without seat_admin the Console answers 403, and
#: the tab shows "Seats are managed by this organization's founder" to every
#: owner (task 6417). check-key counts the old key as absent, so the next
#: release mints a key with this set.
#: `provision` (task 6336) is added below ONLY while the key aroh-self-signup
#: is on: the self-serve signup mirrors the new org onto the Console with this
#: key, as on Metorite. With sign-up off the key holds no provision. check-key
#: counts a key with an unasked provision as absent, so a flip either way
#: makes step 5b mint a key with exactly the asked set.
CC_KEY_BASE_CAPS="resolve,serve,member_admin,seat_admin"
key_file="$AROH_ETC/cc-deployment-key"
state_file="$AROH_RUN/cc-ai-arm"
org_key_file="$AROH_RUN/cc-org-key"
#: A key that a new key replaced. It is revoked only by `cc_key.sh retire`,
#: which deploy.sh runs after step 7 started the services on the new env.
#: Before that, the running gateway may still present it (review of task 5999).
old_key="$AROH_ETC/cc-deployment-key.old"
mode="${1:-arm}"
case "$mode" in
  arm) rm -f "$state_file" ;;
  retire) ;;
  *) fail "usage: cc_key.sh [retire]" ;;
esac

report() {  # STATE MINTED
  printf 'AROH-CC-KEY deployment=%s state=%s minted=%s\n' "${label:-unknown}" "$1" "$2"
}

switch="$(md_key instance/attributes/aroh-cc-deployment-key)" || exit 1
case "${switch:-off}" in
  off) [ "$mode" = retire ] && exit 0
       rm -f "$org_key_file"; label=""; report off 0; exit 0 ;;
  on) ;;
  *) fail "aroh-cc-deployment-key must be on or off" ;;
esac
signup="$(md_key instance/attributes/aroh-self-signup)" || exit 1
case "${signup:-off}" in
  on) CC_KEY_CAPS="${CC_KEY_CAPS:-$CC_KEY_BASE_CAPS,provision}" ;;
  off) CC_KEY_CAPS="${CC_KEY_CAPS:-$CC_KEY_BASE_CAPS}" ;;
  *) fail "aroh-self-signup must be on or off" ;;
esac
# `door_redeem` (OPC-ID-6, task 6975) lets the gateway use the ticket of an
# operator act. The key has it ONLY while aroh-operator-ticket is not off, so a
# release never widens the key by itself. check-key counts a key with an unasked
# door_redeem as absent, as it does for provision.
ticket="$(md_key instance/attributes/aroh-operator-ticket)" || exit 1
case "${ticket:-off}" in
  report|require) CC_KEY_CAPS="$CC_KEY_CAPS,door_redeem" ;;
  # Any other word gives nothing. A stop here would drop the AI arm of the box,
  # and render_env.sh already stops the release for a wrong word.
  *) ;;
esac
label="$(deployment_label)" || exit 1
key_org="$(md_key instance/attributes/aroh-cc-key-org)" || exit 1
case "${key_org:-none}" in
  none) key_org="" ;;
  *) [[ "$key_org" =~ ^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$ ]] \
       || fail "aroh-cc-key-org is not an org id" ;;
esac

# The Kaveri demo, by the same test as render_env.sh: the production key only.
slug_args=()
playground="$(md_key instance/attributes/aroh-demo-playground-prod && printf x)" || exit 1
if [ "${playground%x}" = on ]; then
  # The org id of world.py, from the test settings, in a subshell.
  # shellcheck source=deploy/gcp/gcp.conf
  demo_org="$(. "$GCP_DIR/gcp.conf"; printf '%s' "$AROH_DEMO_ORG_ID")"
  [[ "$demo_org" =~ ^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$ ]] \
    || fail "AROH_DEMO_ORG_ID is not an org id"
  slug_args=(--slug-org "$demo_org")
fi
api_url="$(val API_URL "$AROH_ETC/stack.conf")"
[[ "$api_url" =~ ^https://[A-Za-z0-9.-]+$ ]] || fail "stack.conf holds no API_URL. Run render_env.sh."

# tool ARGS...: run the arm tool as acb, with the two database URLs from the
# env files. Its stdin is the caller's stdin, and only the caller's.
tool() {
  # shellcheck disable=SC2016  # $1, $2 and the names expand in the acb shell
  as_acb timeout -k 10 300 bash -c '. "$2"
    export_names "$1/apps/services/customer_console/.env" CUSTOMER_CONSOLE_DATABASE_URL PGSSLROOTCERT CUSTOMER_CONSOLE_REMOVED_ROW_YIELDS
    export_names "$1/.env" PGHOST PGPORT PGUSER PGPASSWORD PGSSLMODE PGSSLROOTCERT POSTGRES_DB GATEWAY_OPERATOR_ORG_ALIASES
    export PGCONNECT_TIMEOUT=10
    app="$1"; shift 2
    cd "$app" && exec /home/acb/.local/bin/uv run python scripts/aroh_console_ai_arm.py "$@"' \
    sh "$APP" "$GCP_DIR/envfile.sh" "$@"
}

err="$AROH_RUN/cc-key.err"
: > "$err"

if [ "$mode" = retire ]; then
  # Revoke the replaced key once the services run on the new one. A pending
  # key stays when the new key is not live, or when the two are one key.
  if [ -s "$old_key" ] && [ ! -L "$old_key" ] && ! cmp -s "$old_key" "$key_file"; then
    now_live=absent
    if [ -s "$key_file" ] && [ ! -L "$key_file" ]; then
      now_live="$(tool check-key --deployment-label "$label" --capabilities "$CC_KEY_CAPS" \
        < "$key_file" 2>>"$err" | tr -d '\r' | tail -1)" || now_live=absent
    fi
    if [ "$now_live" = live ]; then
      retired="$(tool retire --deployment-label "$label" < "$old_key" 2>>"$err" \
        | tr -d '\r' | tail -1)" || retired=failed
      if [ "$retired" = retired ] || [ "$retired" = kept ]; then rm -f "$old_key"; fi
      printf 'AROH-CC-KEY deployment=%s retire=%s\n' "$label" "${retired:-failed}"
    else
      printf 'AROH-CC-KEY deployment=%s retire=pending\n' "$label"
    fi
  elif [ -e "$old_key" ]; then
    rm -f "$old_key"
  fi
  exit 0
fi
# 1. The key.
live=absent
if [ -s "$key_file" ] && [ ! -L "$key_file" ]; then
  live="$(tool check-key --deployment-label "$label" --capabilities "$CC_KEY_CAPS" \
    < "$key_file" 2>>"$err" | tr -d '\r' | tail -1)" || live=absent
fi
minted=0
made_old=0
if [ "$live" != live ]; then
  # Keep the key that the new one replaces, for `cc_key.sh retire` after step
  # 7: nobody holds a replaced secret, so its live row is only sprawl. A key
  # that still waits for its retire stays the one kept, because the running
  # gateway may present it.
  if [ -s "$key_file" ] && [ ! -L "$key_file" ] && [ ! -e "$old_key" ]; then
    ( umask 077; cp "$key_file" "$old_key" )
    made_old=1
  fi
  tmp="$(mktemp -p "$AROH_ETC")"
  # The token goes to $tmp (root, 0600) and nowhere else. stderr holds the
  # prefix and the capabilities, which are not secret.
  # shellcheck disable=SC2016  # $1 to $5 expand in the acb shell
  if as_acb timeout -k 10 300 bash -c '. "$2"
      export_names "$1/apps/services/customer_console/.env" CUSTOMER_CONSOLE_DATABASE_URL PGSSLROOTCERT
      export PGCONNECT_TIMEOUT=10
      cd "$1" && exec /home/acb/.local/bin/uv run python -m customer_console.deployment_keys mint \
        --deployment-label "$3" --base-url "$4" --capabilities "$5" \
        --label "aroh box router (task 5999)" --created-by "deploy/gcp/cc_key.sh"' \
      sh "$APP" "$GCP_DIR/envfile.sh" "$label" "$api_url" "$CC_KEY_CAPS" \
      > "$tmp" 2>>"$err" </dev/null; then
    token="$(tr -d '\r' < "$tmp" | grep -E '^cc_depl_[A-Za-z0-9_-]+$' | tail -1 || true)"
    if [ -n "$token" ]; then
      printf '%s' "$token" > "$tmp"
      chmod 0600 "$tmp"
      mv -f "$tmp" "$key_file"
      minted=1
      live=live
      note "minted a deployment key for $label ($(grep -a '^prefix:' "$err" | tail -1 || true))"
    fi
    unset token
  fi
  rm -f "$tmp"
fi
# No new key: the copy is the key of the box, so it is not a replaced key.
if [ "$minted" = 0 ] && [ "$made_old" = 1 ]; then rm -f "$old_key"; fi
if [ "$live" != live ]; then
  why="$(grep -a -E '^(refused|[A-Za-z_.]*(Error|Exception)):' "$err" | tail -1 | sed -E 's#://[^@[:space:]]*@#://***@#g' | cut -c1-200 || true)"
  note "no live deployment key, so the org key stays: ${why:-no error text}"
  rm -f "$org_key_file"
  report failed "$minted"
  exit 0
fi

# 2. The members, and the proof.
mirror_out="$AROH_RUN/cc-mirror.out"
args=(mirror --deployment-label "$label")
[ -z "$key_org" ] || args+=(--key-org "$key_org")
args+=("${slug_args[@]}")
if [ -s "$org_key_file" ]; then
  tool "${args[@]}" < "$org_key_file" > "$mirror_out" 2>>"$err" || true
else
  tool "${args[@]}" < /dev/null > "$mirror_out" 2>>"$err" || true
fi
rm -f "$org_key_file"
grep -a '^AROH-CC-AI ' "$mirror_out" || true
verdict="$(grep -a -E '^(armed|held: .*)$' "$mirror_out" | tail -1 || true)"
rm -f "$mirror_out"

# 3. The state.
if [ "$verdict" = armed ]; then
  printf 'armed\n' > "$state_file"
  chmod 0600 "$state_file"
  report armed "$minted"
else
  why="${verdict:-$(grep -a -E '^[A-Za-z_.]*(Error|Exception):' "$err" | tail -1 | sed -E 's#://[^@[:space:]]*@#://***@#g' | cut -c1-200 || true)}"
  note "the deployment arm is held, so the org key stays: ${why:-no answer from the arm tool}"
  report held "$minted"
fi
