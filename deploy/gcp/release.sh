#!/usr/bin/env bash
# ════════════════════════════════════════════════════════════════════════════
# A release of the Aroh VM with no downtime (AROH-REL, task 6345).
#
#   release.sh release <sha>   build <sha> beside the live release, then switch
#   release.sh rollback        switch back to the previous release
#
# `infra.sh release` and `infra.sh rollback` run it as root on the VM, over
# IAP SSH, as a transient unit, so a dropped SSH session does not stop it.
# The root clone (lib.sh SRC) is at <sha> first. It never restarts the VM.
#
# release <sha>, in order:
#   1. release_dir.sh: the folder /opt/aroh/releases/<sha>. The first run
#      adopts the old layout (release_dir.sh, ADOPT),
#   2. bootstrap.sh: the units, Caddy and the packages, as at a boot. Caddy
#      restarts only when its file changed (the side ports on the first
#      release, then each change of caddy/Caddyfile.template),
#   3. render_env.sh: the env files of the NEW folder (render one),
#   4. deploy.sh, phase build, in the NEW folder: uv sync, the migrations
#      (db_init.sh), the deployment key (step 5b, render two), the two
#      Next.js builds. The live release serves the whole time. A failure
#      stops here: AROH-SWITCH state=refused, and nothing switched,
#   5. switch.sh: the candidates on the side ports (18090, 18080, 13001,
#      13002), their health check, the switch of /opt/acb/app, the restart
#      of the live units while Caddy sends to the candidates, and the stop
#      of the candidates. AROH-SWITCH is the evidence,
#   6. deploy.sh, phase after: step 7b and steps 8 to 9 (AROH-CC-KEY retire,
#      AROH-DEMO, AROH-ORG, AROH-CONSOLE, AROH-DEPLOYED, AROH-PROBE).
#
# A MIGRATION RUNS IN STEP 4, before the switch, while the OLD code serves.
# R6 (expand/contract) makes that safe. infra.sh takes the Cloud SQL backup
# first and prints AROH-BACKUP. Step 4 refuses to start without the line
# that infra.sh passes as AROH_BACKUP_ID.
#
# rollback: switch.sh with the previous folder, by the same order and the
# same health check. No build, no render and no migration. It prints
# AROH-SWITCH and AROH-DEPLOYED. The folder that leaves becomes the previous
# one, so a second rollback goes forward again.
#
# Fence: tests/unit/test_gcp_release.py.
# ════════════════════════════════════════════════════════════════════════════
set -euo pipefail
# shellcheck source=deploy/gcp/lib.sh
. "$(dirname "${BASH_SOURCE[0]}")/lib.sh"
# shellcheck source=deploy/gcp/switch.sh
. "$GCP_DIR/switch.sh"
# shellcheck source=deploy/gcp/units.sh
. "$GCP_DIR/units.sh"
require_aroh_vm

cmd="${1:-}"
case "$cmd" in release|rollback) ;; *) fail "usage: release.sh release <sha> | rollback" ;; esac

# One release at a time on this VM.
exec 9>"$AROH_RUN/release.lock"
flock -n 9 || fail "another release runs on this VM ($AROH_RUN/release.lock)"

# shellcheck disable=SC2034  # switch.sh reads the ZDR_* names
{
  ZDR_LINK="$APP_LINK"
  ZDR_RELEASES="$AROH_RELEASES"
  ZDR_PREVIOUS=/opt/aroh/previous
  ZDR_AS=as_acb
}
CAND="$AROH_RUN/cand"
CAND_UNITS=(aroh-cand-op aroh-cand-wb aroh-cand-gw aroh-cand-cc)
CAND_PROPS=()

# ── The hooks of switch.sh, on this VM ──────────────────────────────────────

# code URL: the HTTP code of URL, or 000.
code() { curl -s -o /dev/null -w '%{http_code}' -m 5 "$1" 2>/dev/null || true; }

# wait_code NAME URL SECONDS PATTERN: wait until URL answers a code that
# matches PATTERN (a bash regex). Not 0 when the time ends.
wait_code() {
  local _ c=""
  for _ in $(seq 1 "$3"); do
    c="$(code "$2")"
    if [[ "$c" =~ $4 ]]; then note "$1 answers $c on $2"; return 0; fi
    sleep 1
  done
  note "$1 did not answer on $2 in $3 s (last code ${c:-none})"
  return 1
}

# cand_env SRC DEST [SED...]: the env file of a candidate. acb reads the
# file of the release, so a symlink there gives root nothing that acb could
# not read. Each SED moves a port to its side port.
cand_env() {
  local src="$1" dest="$2"
  shift 2
  # shellcheck disable=SC2016  # $1 expands in the acb shell
  as_acb sh -c 'cat "$1"' sh "$src" | sed "$@" > "$dest" || return 1
  chmod 0600 "$dest"
}

# cand_unit NAME DIR ENVFILE CMD...: a transient unit as acb. It has NO time
# limit: when the candidates are all that serves, a limit would take the
# site down (systemd 255 cannot lift RuntimeMaxSec of a running unit). The
# check at the start of release.sh refuses while a candidate runs.
cand_unit() {
  local name="$1" dir="$2" envf="$3"
  shift 3
  systemd-run --quiet --unit="$name" --collect \
    -p User=acb -p WorkingDirectory="$dir" -p EnvironmentFile="$envf" \
    -p NoNewPrivileges=yes -p PrivateTmp=yes -p RestrictSUIDSGID=yes \
    -p "IPAddressDeny=169.254.169.254/32 fd20:ce::254/128" \
    "${CAND_PROPS[@]}" -- "$@"
}

# The sandbox of the live gateway (deploy/hostinger/acb-gateway.service.d/
# 40-agent-site.conf and 50-hardening.conf), for the candidate of folder $1.
# The candidate serves real requests for a minute, agent tools included.
cand_gw_props() {
  local d="$1"
  CAND_PROPS=(
    -p "Environment=PATH=$d/.venv/bin:/home/acb/.local/bin:/usr/local/bin:/usr/bin:/bin VIRTUAL_ENV=$d/.venv PYTHONUTF8=1"
    -p "Environment=MEM0_DIR=/var/lib/acb-gateway/mem0 UV_CACHE_DIR=/var/cache/acb-gateway/uv"
    -p "Environment=npm_config_cache=/var/cache/acb-gateway/npm CUSTOM_APPS_T2_VENDOR_DIR=/opt/acb/t2-vendor"
    -p ProtectSystem=strict -p ProtectHome=read-only
    -p "ReadWritePaths=$d/.env $d/data $d/infra/provider_models_cache.json $d/apps/services/gateway/agents.json"
    -p "ReadWritePaths=-/home/acb/.acb -/home/acb/.copilot -/home/acb/.cache/copilot -/home/acb/.cache/github-copilot-sdk"
    -p "ReadWritePaths=-/var/lib/acb-gateway -/var/cache/acb-gateway"
    -p "InaccessiblePaths=-/run/user -/run/docker.sock -/var/run/docker.sock -/etc/acb -/etc/sudoers.d"
    -p ProtectProc=invisible -p CapabilityBoundingSet= -p AmbientCapabilities= -p LockPersonality=yes
    -p ProtectKernelTunables=yes -p ProtectKernelModules=yes -p ProtectKernelLogs=yes
    -p ProtectControlGroups=yes -p ProtectClock=yes -p ProtectHostname=yes -p RestrictRealtime=yes
    # The drain of the live unit: a run that started on the candidate ends
    # there before the stop (gateway-drain.sh, GATEWAY_DRAIN_URL in gw.env).
    -p "ExecStop=/bin/bash $d/deploy/hostinger/gateway-drain.sh" -p TimeoutStopSec=75
  )
}

zdr_cand_start() {
  local d="$1" p
  zdr_cand_stop
  install -d -m 0700 -o root -g root "$CAND"
  for p in 18090 18080 13001 13002; do
    ! ss -Hltn "sport = :$p" | grep -q . || { note "the side port $p is in use. Stop and look."; return 1; }
  done
  # Four loops of the gateway have an off flag (gateway/main.py, WS-29), and
  # the candidate turns them off: the live gateway runs them. Its other loops
  # (the job worker, reminders, send-later, form mail) claim each row with
  # FOR UPDATE SKIP LOCKED, so two gateways do not send twice.
  # Its agents call the gateway back for LLM calls (LITELLM_BASE_URL, default
  # 127.0.0.1:8080) and for tools (GATEWAY_URL, default localhost:8080).
  # Port 8080 is closed while the live gateway restarts, so the candidate
  # names itself. A value that names another host stays.
  cand_env "$d/.env" "$CAND/gw.env" -e 's#127\.0\.0\.1:8090#127.0.0.1:18090#g' \
    -e 's#127\.0\.0\.1:8080#127.0.0.1:18080#g' -e 's#localhost:8080#127.0.0.1:18080#g' \
    -e 's#^GATEWAY_PORT=.*#GATEWAY_PORT=18080#' || return 1
  grep -q '^LITELLM_BASE_URL=' "$CAND/gw.env" || printf 'LITELLM_BASE_URL=http://127.0.0.1:18080\n' >> "$CAND/gw.env"
  grep -q '^GATEWAY_URL=' "$CAND/gw.env" || printf 'GATEWAY_URL=http://127.0.0.1:18080\n' >> "$CAND/gw.env"
  printf '%s\n' EMAIL_SYNC_ENABLED=false WORKFLOW_SCHEDULER_ENABLED=false CONSOLE_BOOTSTRAP_ENABLED=false \
    MY_DAY_LOOP_ENABLED=false GATEWAY_DRAIN_URL=http://127.0.0.1:18080/internal/drain >> "$CAND/gw.env"
  cand_env "$d/apps/services/customer_console/.env" "$CAND/cc.env" -e 's#127\.0\.0\.1:8090#127.0.0.1:18090#g' || return 1
  # The chat routes of the app default to the gateway's /v1 on 8080
  # (COPILOT_LLM_BASE_URL, LITELLM_BASE_URL), so the candidate names 18080.
  cand_env "$d/workbench/control_plane/.env.local" "$CAND/wb.env" \
    -e 's#127\.0\.0\.1:8080#127.0.0.1:18080#g' -e 's#127\.0\.0\.1:8090#127.0.0.1:18090#g' || return 1
  grep -q '^COPILOT_LLM_BASE_URL=' "$CAND/wb.env" || grep -q '^LITELLM_BASE_URL=' "$CAND/wb.env" \
    || printf 'LITELLM_BASE_URL=http://127.0.0.1:18080/v1\n' >> "$CAND/wb.env"
  cand_env "$d/workbench/operator_console/.env.local" "$CAND/op.env" -e 's#127\.0\.0\.1:8090#127.0.0.1:18090#g' || return 1
  CAND_PROPS=(-p "Environment=PATH=$d/.venv/bin:/home/acb/.local/bin:/usr/local/bin:/usr/bin:/bin VIRTUAL_ENV=$d/.venv PYTHONUTF8=1")
  cand_unit aroh-cand-cc "$d" "$CAND/cc.env" \
    "$d/.venv/bin/uvicorn" customer_console.main:app --host 127.0.0.1 --port 18090 --timeout-graceful-shutdown 80 || return 1
  cand_gw_props "$d"
  cand_unit aroh-cand-gw "$d" "$CAND/gw.env" \
    "$d/.venv/bin/uvicorn" gateway.main:app --host 127.0.0.1 --port 18080 --timeout-graceful-shutdown 5 || return 1
  CAND_PROPS=(-p "Environment=PATH=/usr/local/bin:/usr/bin:/bin NODE_ENV=production")
  cand_unit aroh-cand-wb "$d/workbench/control_plane" "$CAND/wb.env" \
    /usr/local/bin/node "$d/workbench/control_plane/node_modules/next/dist/bin/next" start -p 13001 || return 1
  cand_unit aroh-cand-op "$d/workbench/operator_console" "$CAND/op.env" \
    /usr/local/bin/node "$d/workbench/operator_console/node_modules/next/dist/bin/next" start -p 13002 || return 1
}

zdr_cand_health() {
  local d="$1" want live_signin v
  wait_code "candidate customer console" http://127.0.0.1:18090/health 90 '^200$' || return 1
  wait_code "candidate gateway" http://127.0.0.1:18080/health 120 '^200$' || return 1
  # The gateway names its build. When it names a sha, it must be the new one.
  v="$(curl -fsS -m 5 http://127.0.0.1:18080/version 2>/dev/null | tr -d '\n' | cut -c1-400 || true)"
  if [[ "$v" =~ [0-9a-f]{40} ]] && [[ "$v" != *"$(zdr_sha_of "$d")"* ]]; then
    note "the candidate gateway reports another build: $v"; return 1
  fi
  # The app answers 503 on each path while it has no sign-in provider. That
  # is a well app only when the live app answers 503 too (deploy.sh wait_up).
  want='^[23][0-9][0-9]$'
  live_signin="$(code http://127.0.0.1:3001/signin)"
  [ "$live_signin" != 503 ] || want='^([23][0-9][0-9]|503)$'
  wait_code "candidate app" http://127.0.0.1:13001/signin 90 "$want" || return 1
  wait_code "candidate operator console" http://127.0.0.1:13002/ 90 '^[23][0-9][0-9]$' || return 1
}

# The front ends stop first, then the gateway, which drains (its ExecStop).
zdr_cand_stop() {
  local u
  [ ! -f "$CAND/gw.env" ] || tell_stop "$CAND/gw.env" 18080
  # In one call, so the two waits run together and stay inside the free time.
  systemctl stop aroh-cand-op.service aroh-cand-wb.service 2>/dev/null || true
  for u in "${CAND_UNITS[@]}"; do
    systemctl stop "$u.service" 2>/dev/null || true
    systemctl reset-failed "$u.service" 2>/dev/null || true
  done
  rm -rf "$CAND"
}

# Nothing else serves: the candidates have no time limit (cand_unit), so
# they serve until a person looks. A next release refuses while one runs.
zdr_cand_keep() {
  printf '!! [aroh] ONLY THE CANDIDATES SERVE: %s. Read the journal of the acb-* units.\n' "${CAND_UNITS[*]}" >&2
  printf 'AROH-CANDIDATES-SERVE units=%s\n' "${CAND_UNITS[*]// /,}"
}

# The live units stop while /opt/acb/app still names the OLD folder, so no
# process of the old release loads a file of the new one. The two front ends
# stop first: Caddy sends app and operator to the candidates, which call the
# candidate gateway. Then the gateway drains and stops (its ExecStop), and
# Caddy sends api to the candidate gateway. The customer console stops last.
zdr_live_stop() {
  tell_stop "$APP_LINK/.env" 8080
  systemctl stop acb-workbench.service acb-operator-console.service || return 1
  systemctl stop acb-gateway.service || return 1
  systemctl stop acb-customer-console.service || return 1
}

# The live units start on the folder that /opt/acb/app names now, back
# ends first, each one waited for. They start with the unit set of that
# folder (units.sh), so a step that goes back, or a rollback, never starts
# old code with the unit files of a newer release (task 6378).
zdr_live_start() {
  local live_sha rc=0
  live_sha="$(zdr_sha_of "$(zdr_live_dir)")"
  units_install "$live_sha" || rc=$?
  case "$rc" in
    0) ;;
    1) note "no unit set for ${live_sha:0:12}: the units installed now stay" ;;
    *) printf '!! [aroh] the unit set of %s did not install. No live unit starts.\n' "${live_sha:0:12}" >&2; return 1 ;;
  esac
  systemctl daemon-reload
  systemctl start acb-customer-console.service
  wait_code acb-customer-console http://127.0.0.1:8090/health 90 '^200$' || return 1
  systemctl start acb-gateway.service
  wait_code acb-gateway http://127.0.0.1:8080/health 120 '^200$' || return 1
  systemctl start acb-workbench.service
  wait_code acb-workbench http://127.0.0.1:3001/ 90 '^([234][0-9][0-9]|503)$' || return 1
  systemctl start acb-operator-console.service
  wait_code acb-operator-console http://127.0.0.1:3002/ 90 '^[23][0-9][0-9]$' || return 1
}

# Caddy marks a down upstream for 2 s (fail_duration). Then it sends to the
# live units again, and the candidates may stop.
zdr_settle() { sleep 3; }

# A candidate that still runs is a failed-candidates-serve state, or a
# release that runs now. Either way, a person looks first.
for u in "${CAND_UNITS[@]}"; do
  ! systemctl is-active --quiet "$u.service" \
    || fail "$u runs: a release left its candidates serving. Read the journal, then stop them by hand."
done

# ── The evidence after a rollback ───────────────────────────────────────────
# The same check as deploy.sh step 9, through Caddy on this VM.
public_codes() {
  local codes="" u h c insecure=()
  export_names "$AROH_ETC/stack.conf" APP_URL API_URL OPERATOR_URL
  [ "$(tls_mode)" = internal ] && insecure=(-k)
  for u in "$APP_URL/" "$OPERATOR_URL/" "$API_URL/health"; do
    h="${u#https://}"; h="${h%%/*}"
    c="$(curl -s "${insecure[@]}" -o /dev/null -w '%{http_code}' -m 20 --resolve "$h:443:127.0.0.1" "$u" || true)"
    codes="$codes $u=$c"
  done
  printf '%s' "$codes"
}

# shellcheck source=deploy/gcp/envfile.sh
. "$GCP_DIR/envfile.sh"

if [ "$cmd" = rollback ]; then
  say "Rollback to the previous release"
  rc=0
  zdr_rollback || rc=$?
  live="$(zdr_live_dir)"
  printf 'AROH-DEPLOYED sha=%s rollback=1%s\n' "$(zdr_sha_of "$live")" "$(public_codes)"
  exit "$rc"
fi

# ── release <sha> ───────────────────────────────────────────────────────────
sha="${2:-}"
[[ "$sha" =~ ^[0-9a-f]{40}$ ]] || fail "release needs a full commit sha"
[ "$(src_sha)" = "$sha" ] || fail "the root clone is at $(src_sha | cut -c1-12), not ${sha:0:12}. infra.sh moves it first."
# The backup before a migration (CLAUDE.md §3a rule 1). infra.sh took it.
[[ "${AROH_BACKUP_ID:-}" =~ ^[A-Za-z0-9._-]+$ ]] \
  || fail "no AROH_BACKUP_ID: infra.sh takes the Cloud SQL backup before a release, and passes its id"
printf 'AROH-RELEASE sha=%s backup=%s\n' "$sha" "$AROH_BACKUP_ID"

say "1. The release folder"
dir="$(zdr_release_dir "$sha")"
bash "$GCP_DIR/release_dir.sh" prepare "$sha" || fail "release_dir.sh failed. Nothing switched."
{ [ -d "$dir" ] && [ "$(as_acb git -C "$dir" rev-parse HEAD)" = "$sha" ]; } || fail "$dir is not at ${sha:0:12}"
old="$(zdr_live_dir)"
[ -n "$old" ] || fail "$APP_LINK is not a symlink to a release folder after release_dir.sh"

refuse() {  # WHY
  printf '!! [aroh] %s. The live release stays at %s.\n' "$1" "$(zdr_sha_of "$old" | cut -c1-12)" >&2
  zdr_line "$(zdr_sha_of "$old")" "$sha" refused 0
  exit 1
}
if [ "$old" = "$dir" ]; then
  note "${sha:0:12} is live already"
  zdr_line "$(zdr_sha_of "$old")" "$sha" unchanged 0
  exit 0
fi

say "2. bootstrap.sh (it stores the unit set of ${sha:0:12}, and installs no unit)"
# The units installed now are the ones the old release runs with. A release
# from before task 6378 has no set, so it gets one here.
units_save_installed "$(zdr_sha_of "$old")" || refuse "the unit set of the live release could not be saved"
AROH_UNITS_STAGE_ONLY=1 bash "$GCP_DIR/bootstrap.sh" || refuse "bootstrap.sh failed"
say "3. The env files of the new folder"
AROH_APP_DIR="$dir" bash "$GCP_DIR/render_env.sh" || refuse "render_env.sh failed"
say "4. The build phase in the new folder (the migrations run here)"
AROH_APP_DIR="$dir" AROH_DEPLOY_PHASE=build bash "$GCP_DIR/deploy.sh" || refuse "the build phase failed"

say "5. The switch"
zdr_switch "$dir" || exit 1

say "6. The after phase on the live path"
AROH_DEPLOY_PHASE=after bash "$GCP_DIR/deploy.sh" || fail "the after phase failed. The switch stands: ${sha:0:12} serves."
units_prune "$sha" "$(zdr_sha_of "$old")"
say "Released ${sha:0:12}. The previous release is $(zdr_sha_of "$old" | cut -c1-12): bash deploy/gcp/infra.sh rollback"
